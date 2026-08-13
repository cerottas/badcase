# Haidass 坏例分析包

本分析包审计 `panxy1019/intern` 中的 PIQA 与 HellaSwag 坏例，并将评分方式敏感性与语义错误信号分开。

## 固定输入

- 仓库提交：`6a4e4ac6d5f1888b544cdad9db3e2236390f8464`
- 模型版本：`6f668e57712b756024425dff07c931b55636091f`
- GoldenSwag 验证集 Parquet 文件的 SHA-256：
  `4585fe56a536564ba8ed57ef9a6011789b23b3d09bd404b8595e54ffe0ee0aa3`
- HellaSwag LightEval 明细文件的 SHA-256：
  `d938cce1a8e00d95ec527117e8c2d713af496e7b0edbad9bcee04b171ef6b146`

## 文件说明

- `report.html`：自包含、带来源依据的分析报告，包含原生图表与数据表。
- `artifact.json`：报告清单与已复核数据快照。
- `analysis.ipynb`：已执行的配套分析笔记本；五个代码单元全部通过。
- `analyze_badcases.py`：仅使用 Python 标准库的全量 Markdown/JSON 审计脚本。
- `goldenswag_audit.py`：GoldenSwag 精确记录匹配与评分审计脚本。
- `localize_report.py`：对 HTML 构建器注入的日期、来源提示等通用界面文本做本地化处理。

## 核心坏例审计

```bash
python3 analyze_badcases.py --repo /你的路径/intern
```

## GoldenSwag 稳健性审计

```bash
GOLDENSWAG_DUCKDB_PYTHONPATH=/已有的/duckdb包路径 \
python3 goldenswag_audit.py \
  --golden /你的路径/goldenswag-validation.parquet \
  --details '/你的路径/details_leaderboard|hellaswag|0_<时间戳>.parquet' \
  --badcase-table /你的路径/intern/haidass_eval/results/badcase-full/HELLASWAG_BAD_CASES_ALL.md \
  --verify-known-result
```

## 验证结果

- 验证日期：2026-08-13。
- PIQA 与 HellaSwag 的全量行数、类别计数和状态总数均与仓库汇总一致。
- GoldenSwag 记录匹配、重建指标、来源计数和全部已知结果断言均通过。
- 分析笔记本已从头到尾执行，并通过 `nbformat.validate` 校验。
- 报告已通过产物校验、打包和结构验证，共包含 18 个内容块、2 个图表、3 个指标卡和 2 个数据表。
- 当前环境没有 Chromium 无头浏览器，因此未进行浏览器截图级视觉检查。
