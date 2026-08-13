#!/usr/bin/env python3
"""Reproduce the core Haidass PIQA/HellaSwag bad-case audit.

The script intentionally uses only Python's standard library.  It reads the
repository's Markdown/JSON exports and prints a machine-readable JSON result.

Usage:
    python3 analyze_badcases.py --repo /path/to/intern
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


DATASETS = {
    "piqa": {
        "table": "PIQA_BAD_CASES_ALL.md",
        "summary": "PIQA_BAD_CASES_ALL.summary.json",
        "headline": {"acc": 0.6708378672, "acc_norm": 0.6741022851},
    },
    "hellaswag": {
        "table": "HELLASWAG_BAD_CASES_ALL.md",
        "summary": "HELLASWAG_BAD_CASES_ALL.summary.json",
        "headline": {"acc": 0.3235411273, "acc_norm": 0.3799044015},
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def split_markdown_row(line: str) -> list[str] | None:
    if not re.match(r"^\| \d+ \|", line):
        return None
    parts = line.rstrip("\n").split(" | ", 4)
    if len(parts) != 5:
        return None
    return [part.strip(" |") for part in parts[:4]]


def parse_candidates(stem: str) -> dict[int, str]:
    tail = stem.split("**候选：**<br>", 1)[-1]
    candidates: dict[int, str] = {}
    for match in re.finditer(r"\[(\d+)\]\s?(.*?)(?=<br>\[\d+\]|$)", tail):
        candidates[int(match.group(1))] = match.group(2)
    return candidates


def selected_index(details: str, label: str) -> int:
    match = re.search(rf"\*\*{re.escape(label)}：\*\* \[(\d+)\]", details)
    if not match:
        raise ValueError(f"Missing selection label {label!r}")
    return int(match.group(1))


def scores(details: str, label: str) -> list[float]:
    match = re.search(rf"\*\*{re.escape(label)}：\*\* `([^`]+)`", details)
    if not match:
        raise ValueError(f"Missing score label {label!r}")
    return [float(value) for value in ast.literal_eval(match.group(1))]


def parse_rows(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            parts = split_markdown_row(line)
            if not parts:
                continue
            row_id, error_type, stem, details = parts
            candidates = parse_candidates(stem)
            gold = selected_index(details, "正确答案")
            raw = selected_index(details, "acc 答案")
            norm = selected_index(details, "acc_norm 答案")
            raw_scores = scores(details, "raw scores")
            norm_scores = scores(details, "normalized scores")
            cause = line.rstrip("\n").rsplit(" | ", 1)[-1].strip(" |")
            rows.append(
                {
                    "id": int(row_id),
                    "type": error_type,
                    "stem": stem,
                    "details": details,
                    "candidates": candidates,
                    "gold": gold,
                    "raw": raw,
                    "norm": norm,
                    "raw_scores": raw_scores,
                    "norm_scores": norm_scores,
                    "cause": cause,
                }
            )
    return rows


def median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def audit_dataset(root: Path, name: str, spec: dict) -> dict:
    folder = root / "haidass_eval" / "results" / "badcase-full"
    table_path = folder / spec["table"]
    summary_path = folder / spec["summary"]
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    rows = parse_rows(table_path)

    status_from_type = {
        "N1": "only_raw_wrong",
        "N2": "only_norm_wrong",
    }
    status_counts = Counter()
    type_counts = Counter()
    causes_by_type: dict[str, set[str]] = defaultdict(set)
    length_stats: dict[str, dict[str, list[int]]] = defaultdict(
        lambda: {"gold": [], "selected_wrong": []}
    )
    both_wrong_different_choice = 0

    for row in rows:
        prefix = row["type"].split()[0]
        status = status_from_type.get(prefix, "both_wrong")
        status_counts[status] += 1
        type_counts[row["type"]] += 1
        causes_by_type[row["type"]].add(row["cause"])
        if status == "both_wrong" and row["raw"] != row["norm"]:
            both_wrong_different_choice += 1
        wrong_choice = row["raw"] if status != "only_norm_wrong" else row["norm"]
        length_stats[status]["gold"].append(len(row["candidates"][row["gold"]]))
        length_stats[status]["selected_wrong"].append(
            len(row["candidates"][wrong_choice])
        )

    expected_union = summary["bad_case_union_count"]
    expected_types = summary["type_counts"]
    assertions = {
        "row_count_matches_summary": len(rows) == expected_union,
        "type_counts_match_summary": dict(type_counts) == expected_types,
        "status_total_matches_union": sum(status_counts.values()) == expected_union,
        "one_template_cause_per_type": all(
            len(values) == 1 for values in causes_by_type.values()
        ),
    }
    if not all(assertions.values()):
        raise AssertionError({"dataset": name, "assertions": assertions})

    return {
        "dataset": name,
        "sample_count": summary["sample_count"],
        "headline": spec["headline"],
        "bad_case_union_count": expected_union,
        "bad_case_union_rate": expected_union / summary["sample_count"],
        "status_counts": dict(status_counts),
        "status_rates": {
            key: value / summary["sample_count"] for key, value in status_counts.items()
        },
        "type_counts": dict(type_counts),
        "template_causes_per_type": {
            key: len(values) for key, values in causes_by_type.items()
        },
        "both_wrong_raw_norm_different_choice": both_wrong_different_choice,
        "both_wrong_raw_norm_different_choice_rate": (
            both_wrong_different_choice / status_counts["both_wrong"]
            if status_counts["both_wrong"]
            else 0.0
        ),
        "median_character_lengths": {
            status: {
                role: median(values) for role, values in role_lengths.items()
            }
            for status, role_lengths in length_stats.items()
        },
        "file_sha256": {
            spec["table"]: sha256(table_path),
            spec["summary"]: sha256(summary_path),
        },
        "assertions": assertions,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True, help="Path to intern repo")
    args = parser.parse_args()
    root = args.repo.resolve()
    result = {
        "source_repo": str(root),
        "datasets": {
            name: audit_dataset(root, name, spec) for name, spec in DATASETS.items()
        },
        "definitions": {
            "bad_case_union": "acc=0 OR acc_norm=0; diagnostic, not benchmark error rate",
            "semantic_core": "acc=0 AND acc_norm=0",
            "acc_norm": "LightEval 0.9.2 character-length normalization in these exports",
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
