#!/usr/bin/env python3
"""Reproduce the GoldenSwag-to-HellaSwag record-linkage and score audit.

The only non-stdlib dependency is DuckDB, used solely to read Parquet.  The
script first tries the active Python environment and then the already-present
``/tmp/goldenswag-deps`` directory.  A different existing DuckDB installation
can be selected with ``GOLDENSWAG_DUCKDB_PYTHONPATH``.

Exact command used for the August 2026 audit::

    python3 /home/ywj/haidass_badcase_analysis/goldenswag_audit.py \
      --golden /tmp/goldenswag-validation.parquet \
      --details '/tmp/intern-badcase.KQNBca/repo/haidass_eval/results/hellaswag-full/lighteval-artifacts/2026-08-12T09-12-28.302520/details_leaderboard|hellaswag|0_2026-08-12T09-12-28.302520.parquet' \
      --badcase-table /tmp/intern-badcase.KQNBca/repo/haidass_eval/results/badcase-full/HELLASWAG_BAD_CASES_ALL.md \
      --verify-known-result

Record linkage strips the literal GoldenSwag structural markers, lowercases,
tokenizes with ``[a-z0-9]+(?:'[a-z]+)?``, and requires exact equality of the
ordered four-candidate tuple.  This normalization is used only for linkage.
Scores and character lengths always come from the original local LightEval
detail rows; the GoldenSwag text is never rescored by this script.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Sequence


MARKER_RE = re.compile(r"\[(?:header|title|step|substeps)\]", re.IGNORECASE)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?", re.IGNORECASE)
BADCASE_ROW_RE = re.compile(r"^\| (\d+) \| ((?:H[1-6])|(?:N[12]))(?:\s|\|)")


KNOWN_RESULT = {
    "local_rows": 10042,
    "golden_rows": 1525,
    "matched_rows": 1523,
    "unmatched_golden_ind": [15081, 30231],
    "gold_label_exact": 1523,
    "context_token_exact": 1522,
    "full_status_counts": {
        "both_correct": 1936,
        "both_wrong": 4914,
        "raw_correct_norm_wrong": 1313,
        "raw_wrong_norm_correct": 1879,
    },
    "matched_status_counts": {
        "both_correct": 207,
        "both_wrong": 905,
        "raw_correct_norm_wrong": 301,
        "raw_wrong_norm_correct": 110,
    },
    "matched_source_counts": {"activitynet": 27, "wikihow": 1496},
    "matched_split_type_counts": {"indomain": 661, "zeroshot": 862},
    "matched_badcase_type_counts": {
        "H1": 304,
        "H2": 231,
        "H6": 370,
        "N1": 110,
        "N2": 301,
    },
    "raw_selected_shortest": 975,
    "norm_selected_longest": 445,
}


def import_duckdb() -> Any:
    """Import an existing DuckDB installation without installing anything."""

    try:
        return importlib.import_module("duckdb")
    except ModuleNotFoundError:
        candidates = []
        configured = os.environ.get("GOLDENSWAG_DUCKDB_PYTHONPATH")
        if configured:
            candidates.append(Path(configured))
        candidates.append(Path("/tmp/goldenswag-deps"))

        for candidate in candidates:
            if not candidate.is_dir():
                continue
            sys.path.insert(0, str(candidate))
            importlib.invalidate_caches()
            try:
                return importlib.import_module("duckdb")
            except ModuleNotFoundError:
                sys.path.remove(str(candidate))

    raise SystemExit(
        "DuckDB is required to read Parquet but no existing installation was "
        "found. Set GOLDENSWAG_DUCKDB_PYTHONPATH to an existing DuckDB Python "
        "package directory. The script never installs dependencies."
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized_tokens(text: str) -> tuple[str, ...]:
    without_markers = MARKER_RE.sub(" ", text or "")
    return tuple(TOKEN_RE.findall(without_markers.lower()))


def candidate_key(choices: Sequence[str]) -> tuple[tuple[str, ...], ...]:
    if len(choices) != 4:
        raise ValueError(f"Expected four choices, got {len(choices)}")
    return tuple(normalized_tokens(choice) for choice in choices)


def argmax(values: Sequence[float]) -> int:
    if not values:
        raise ValueError("Cannot take argmax of an empty sequence")
    return max(range(len(values)), key=values.__getitem__)


def status(raw_correct: bool, norm_correct: bool) -> str:
    if raw_correct and norm_correct:
        return "both_correct"
    if raw_correct:
        return "raw_correct_norm_wrong"
    if norm_correct:
        return "raw_wrong_norm_correct"
    return "both_wrong"


def mean(values: Sequence[int]) -> float | None:
    return statistics.mean(values) if values else None


def median(values: Sequence[int]) -> float | None:
    return statistics.median(values) if values else None


def accuracy_summary(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    count = len(rows)
    raw_correct = sum(row["raw_correct"] for row in rows)
    norm_correct = sum(row["norm_correct"] for row in rows)
    statuses = Counter(row["status"] for row in rows)
    return {
        "count": count,
        "raw_correct": raw_correct,
        "char_norm_correct": norm_correct,
        "raw_accuracy": raw_correct / count if count else None,
        "char_norm_accuracy": norm_correct / count if count else None,
        "char_norm_minus_raw_percentage_points": (
            100.0 * (norm_correct - raw_correct) / count if count else None
        ),
        "bad_union_count": count - statuses["both_correct"],
        "bad_union_rate": (
            (count - statuses["both_correct"]) / count if count else None
        ),
        "status_counts": dict(sorted(statuses.items())),
    }


def grouped_accuracy(
    rows: Sequence[dict[str, Any]], field: str
) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row[field])].append(row)
    return {
        name: accuracy_summary(group_rows)
        for name, group_rows in sorted(groups.items())
    }


def load_badcase_types(path: Path) -> dict[int, str]:
    result: dict[int, str] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            match = BADCASE_ROW_RE.match(line)
            if match:
                result[int(match.group(1))] = match.group(2)
    return result


def read_parquet_rows(duckdb: Any, path: Path, columns: Iterable[str]) -> list:
    selected = ", ".join(columns)
    connection = duckdb.connect(database=":memory:")
    try:
        return connection.execute(
            f"SELECT {selected} FROM read_parquet(?)", [str(path)]
        ).fetchall()
    finally:
        connection.close()


def build_local_rows(raw_rows: Sequence[tuple]) -> tuple[list[dict[str, Any]], dict]:
    rows: list[dict[str, Any]] = []
    metric_raw_agreement = 0
    metric_norm_agreement = 0

    for local_id, (choices, example, gold_index, predictions, metrics) in enumerate(
        raw_rows
    ):
        gold = int(gold_index[0])
        raw_scores = [float(prediction[0]) for prediction in predictions]
        raw_choice = argmax(raw_scores)
        char_norm_scores = [
            score / len(choice) for score, choice in zip(raw_scores, choices)
        ]
        norm_choice = argmax(char_norm_scores)
        raw_correct = raw_choice == gold
        norm_correct = norm_choice == gold
        metric_raw_agreement += int(bool(metrics["acc"]) == raw_correct)
        metric_norm_agreement += int(bool(metrics["acc_norm"]) == norm_correct)
        rows.append(
            {
                "local_id": local_id,
                "choices": list(choices),
                "example": example,
                "gold": gold,
                "raw_choice": raw_choice,
                "norm_choice": norm_choice,
                "raw_correct": raw_correct,
                "norm_correct": norm_correct,
                "status": status(raw_correct, norm_correct),
                "candidate_key": candidate_key(choices),
            }
        )

    return rows, {
        "raw_decision_matches_exported_metric": metric_raw_agreement,
        "char_norm_decision_matches_exported_metric": metric_norm_agreement,
    }


def build_index(
    local_rows: Sequence[dict[str, Any]],
) -> dict[tuple[tuple[str, ...], ...], list[dict[str, Any]]]:
    index: dict[tuple[tuple[str, ...], ...], list[dict[str, Any]]] = defaultdict(list)
    for row in local_rows:
        index[row["candidate_key"]].append(row)
    return dict(index)


def audit(args: argparse.Namespace) -> dict[str, Any]:
    duckdb = import_duckdb()
    for path in (args.golden, args.details):
        if not path.is_file():
            raise FileNotFoundError(path)
    if args.badcase_table is not None and not args.badcase_table.is_file():
        raise FileNotFoundError(args.badcase_table)

    golden_columns = (
        "ind",
        "activity_label",
        "ctx",
        "endings",
        "source_id",
        "split",
        "split_type",
        "label",
    )
    local_columns = (
        "choices",
        "example",
        "gold_index",
        "predictions",
        "metrics",
    )
    golden_rows = read_parquet_rows(duckdb, args.golden, golden_columns)
    local_raw_rows = read_parquet_rows(duckdb, args.details, local_columns)
    local_rows, metric_agreement = build_local_rows(local_raw_rows)
    local_index = build_index(local_rows)
    duplicate_keys = {
        str(key): [row["local_id"] for row in rows]
        for key, rows in local_index.items()
        if len(rows) != 1
    }

    matched: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    for (
        golden_ind,
        activity_label,
        context,
        endings,
        source_id,
        split,
        split_type,
        golden_label,
    ) in golden_rows:
        candidates = local_index.get(candidate_key(endings), [])
        if not candidates:
            unmatched.append(
                {
                    "ind": int(golden_ind),
                    "source_id": source_id,
                    "split_type": split_type,
                }
            )
            continue
        if len(candidates) != 1:
            ambiguous.append(
                {
                    "ind": int(golden_ind),
                    "candidate_local_ids": [row["local_id"] for row in candidates],
                }
            )
            continue

        local = candidates[0]
        golden_gold = int(golden_label)
        source_group = str(source_id).split("~", 1)[0].lower()
        context_exact = normalized_tokens(
            f"{activity_label}: {context}"
        ) == normalized_tokens(local["example"])
        lengths = [len(choice) for choice in local["choices"]]
        # Reproduce the earlier rank statistic exactly: sort by character
        # length, preserving candidate-index order for equal lengths. Also
        # retain tie-insensitive min/max flags so the convention is explicit.
        length_order = sorted(range(len(lengths)), key=lengths.__getitem__)
        raw_length_rank = length_order.index(local["raw_choice"])
        norm_length_rank = length_order.index(local["norm_choice"])
        result = {
            "golden_ind": int(golden_ind),
            "local_id": local["local_id"],
            "source_group": source_group,
            "split": split,
            "split_type": split_type,
            "gold_label_exact": golden_gold == local["gold"],
            "context_token_exact": context_exact,
            "gold": local["gold"],
            "raw_choice": local["raw_choice"],
            "norm_choice": local["norm_choice"],
            "raw_correct": local["raw_correct"],
            "norm_correct": local["norm_correct"],
            "status": local["status"],
            "choice_lengths": lengths,
            "gold_length": lengths[local["gold"]],
            "raw_length": lengths[local["raw_choice"]],
            "norm_length": lengths[local["norm_choice"]],
            "raw_length_rank": raw_length_rank,
            "norm_length_rank": norm_length_rank,
            "raw_selected_shortest": raw_length_rank == 0,
            "norm_selected_longest": norm_length_rank == len(lengths) - 1,
            "raw_selected_at_min_length": (
                lengths[local["raw_choice"]] == min(lengths)
            ),
            "norm_selected_at_max_length": (
                lengths[local["norm_choice"]] == max(lengths)
            ),
        }
        matched.append(result)

    badcase_counts: dict[str, int] | None = None
    if args.badcase_table is not None:
        badcase_types = load_badcase_types(args.badcase_table)
        badcase_counts = dict(
            sorted(
                Counter(
                    badcase_types[row["local_id"]]
                    for row in matched
                    if row["local_id"] in badcase_types
                ).items()
            )
        )

    raw_lengths = [row["raw_length"] for row in matched]
    norm_lengths = [row["norm_length"] for row in matched]
    gold_lengths = [row["gold_length"] for row in matched]
    matching = {
        "golden_rows": len(golden_rows),
        "local_rows": len(local_rows),
        "local_distinct_candidate_keys": len(local_index),
        "local_duplicate_candidate_key_count": len(duplicate_keys),
        "matched_rows": len(matched),
        "ambiguous_rows": ambiguous,
        "unmatched_rows": unmatched,
        "gold_label_exact": sum(row["gold_label_exact"] for row in matched),
        "context_token_exact": sum(row["context_token_exact"] for row in matched),
        "context_mismatch_golden_ind": [
            row["golden_ind"] for row in matched if not row["context_token_exact"]
        ],
    }
    matched_summary = accuracy_summary(matched)
    matched_summary["by_source"] = grouped_accuracy(matched, "source_group")
    matched_summary["by_split_type"] = grouped_accuracy(matched, "split_type")
    matched_summary["source_counts"] = dict(
        sorted(Counter(row["source_group"] for row in matched).items())
    )
    matched_summary["split_type_counts"] = dict(
        sorted(Counter(row["split_type"] for row in matched).items())
    )
    matched_summary["badcase_type_counts"] = badcase_counts
    matched_summary["lengths"] = {
        "gold": {"mean": mean(gold_lengths), "median": median(gold_lengths)},
        "raw_selected": {"mean": mean(raw_lengths), "median": median(raw_lengths)},
        "char_norm_selected": {
            "mean": mean(norm_lengths),
            "median": median(norm_lengths),
        },
        "raw_selected_shortest": sum(
            row["raw_selected_shortest"] for row in matched
        ),
        "char_norm_selected_longest": sum(
            row["norm_selected_longest"] for row in matched
        ),
        "rank_tie_convention": (
            "Stable ascending character-length sort; candidate index breaks ties"
        ),
        "raw_selected_at_min_length_including_ties": sum(
            row["raw_selected_at_min_length"] for row in matched
        ),
        "char_norm_selected_at_max_length_including_ties": sum(
            row["norm_selected_at_max_length"] for row in matched
        ),
    }

    full_summary = accuracy_summary(local_rows)
    verification = {
        "local_rows": len(local_rows) == KNOWN_RESULT["local_rows"],
        "golden_rows": len(golden_rows) == KNOWN_RESULT["golden_rows"],
        "all_local_candidate_keys_unique": len(local_index) == len(local_rows),
        "no_ambiguous_matches": not ambiguous,
        "matched_rows": len(matched) == KNOWN_RESULT["matched_rows"],
        "unmatched_golden_ind": sorted(row["ind"] for row in unmatched)
        == KNOWN_RESULT["unmatched_golden_ind"],
        "gold_label_exact": matching["gold_label_exact"]
        == KNOWN_RESULT["gold_label_exact"],
        "context_token_exact": matching["context_token_exact"]
        == KNOWN_RESULT["context_token_exact"],
        "all_local_raw_decisions_match_exported_metric": metric_agreement[
            "raw_decision_matches_exported_metric"
        ]
        == len(local_rows),
        "all_local_char_norm_decisions_match_exported_metric": metric_agreement[
            "char_norm_decision_matches_exported_metric"
        ]
        == len(local_rows),
        "full_status_counts": full_summary["status_counts"]
        == KNOWN_RESULT["full_status_counts"],
        "matched_status_counts": matched_summary["status_counts"]
        == KNOWN_RESULT["matched_status_counts"],
        "matched_source_counts": matched_summary["source_counts"]
        == KNOWN_RESULT["matched_source_counts"],
        "matched_split_type_counts": matched_summary["split_type_counts"]
        == KNOWN_RESULT["matched_split_type_counts"],
        "raw_selected_shortest": matched_summary["lengths"][
            "raw_selected_shortest"
        ]
        == KNOWN_RESULT["raw_selected_shortest"],
        "norm_selected_longest": matched_summary["lengths"][
            "char_norm_selected_longest"
        ]
        == KNOWN_RESULT["norm_selected_longest"],
    }
    if badcase_counts is not None:
        verification["matched_badcase_type_counts"] = (
            badcase_counts == KNOWN_RESULT["matched_badcase_type_counts"]
        )

    return {
        "inputs": {
            "golden": str(args.golden.resolve()),
            "details": str(args.details.resolve()),
            "badcase_table": (
                str(args.badcase_table.resolve())
                if args.badcase_table is not None
                else None
            ),
            "sha256": {
                "golden": sha256(args.golden),
                "details": sha256(args.details),
                "badcase_table": (
                    sha256(args.badcase_table)
                    if args.badcase_table is not None
                    else None
                ),
            },
        },
        "dependency": {
            "duckdb_version": duckdb.__version__,
            "duckdb_module": str(Path(duckdb.__file__).resolve()),
        },
        "method": {
            "linkage": (
                "Strip [header]/[title]/[step]/[substeps], lowercase, tokenize "
                "with [a-z0-9]+(?:'[a-z]+)?, exact ordered four-choice tuple"
            ),
            "raw_choice": "argmax of predictions[i][0]",
            "char_norm_choice": (
                "argmax of predictions[i][0] / len(original local choice text)"
            ),
            "important_caveat": (
                "Normalization is linkage-only; this is a post-hoc subset audit "
                "that reuses local scores, not a fresh run on GoldenSwag formatting."
            ),
        },
        "matching": matching,
        "local_full": full_summary,
        "matched_golden": matched_summary,
        "metric_reconstruction": metric_agreement,
        "verification": verification,
        "all_verifications_pass": all(verification.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--golden", type=Path, required=True)
    parser.add_argument("--details", type=Path, required=True)
    parser.add_argument(
        "--badcase-table",
        type=Path,
        help="Optional Markdown export used to reproduce matched H/N type counts",
    )
    parser.add_argument(
        "--verify-known-result",
        action="store_true",
        help="Exit nonzero unless every August 2026 known-result assertion passes",
    )
    args = parser.parse_args()
    result = audit(args)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    if args.verify_known_result and not result["all_verifications_pass"]:
        print("Known-result verification failed", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
