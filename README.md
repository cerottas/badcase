# Haidass bad-case analysis package

This package audits the PIQA/HellaSwag bad cases in `panxy1019/intern` and
separates scorer sensitivity from semantic error signals.

Pinned inputs:

- Repository commit: `6a4e4ac6d5f1888b544cdad9db3e2236390f8464`
- Model revision: `6f668e57712b756024425dff07c931b55636091f`
- GoldenSwag validation parquet SHA-256:
  `4585fe56a536564ba8ed57ef9a6011789b23b3d09bd404b8595e54ffe0ee0aa3`
- HellaSwag LightEval details SHA-256:
  `d938cce1a8e00d95ec527117e8c2d713af496e7b0edbad9bcee04b171ef6b146`

Files:

- `report.html`: self-contained, source-backed report with native charts/tables.
- `artifact.json`: canonical report manifest and reviewed snapshot.
- `analysis.ipynb`: executed companion notebook; all five code cells passed.
- `analyze_badcases.py`: standard-library full Markdown/JSON audit.
- `goldenswag_audit.py`: exact GoldenSwag record-linkage and score audit.

Core audit:

```bash
python3 analyze_badcases.py --repo /path/to/intern
```

GoldenSwag robustness audit:

```bash
GOLDENSWAG_DUCKDB_PYTHONPATH=/path/to/existing/duckdb-package \
python3 goldenswag_audit.py \
  --golden /path/to/goldenswag-validation.parquet \
  --details '/path/to/details_leaderboard|hellaswag|0_<timestamp>.parquet' \
  --badcase-table /path/to/intern/haidass_eval/results/badcase-full/HELLASWAG_BAD_CASES_ALL.md \
  --verify-known-result
```

Verification completed on 2026-08-13:

- Full PIQA and HellaSwag row counts, type counts, and status totals matched the
  repository summaries.
- GoldenSwag linkage, reconstructed metrics, source counts, and all known-result
  assertions passed.
- The notebook executed top-to-bottom and passed `nbformat.validate`.
- The report passed artifact validation, packaging, and structural verification
  (`18` blocks, `2` charts, `3` metric cards, `2` tables). Browser visual QA was
  unavailable because the environment had no Chromium headless shell.
