#!/usr/bin/env python3
"""将便携式 HTML 报告构建器注入的通用界面文本替换为中文。"""

from __future__ import annotations

import argparse
from pathlib import Path


REPLACEMENTS = (
    ('<html lang="en"', '<html lang="zh-CN"'),
    ("Data Analytics report", "数据分析报告"),
    ("Aug 13, 2026, 1:00 PM UTC", "2026年8月13日 13:00（UTC）"),
    ("Source for ", "来源："),
    ("Source:", "来源："),
    ("Tables:", "数据表："),
    ("Table:", "数据表："),
    ("Sources", "来源"),
    ("SQL query", "SQL 查询"),
    (
        "<caption>两种评分方式下的错误状态 data</caption>",
        "<caption>两种评分方式下的错误状态数据</caption>",
    ),
    (
        "<caption>HellaSwag 全量与 GoldenSwag 匹配子集 data</caption>",
        "<caption>HellaSwag 全量与 GoldenSwag 匹配子集数据</caption>",
    ),
)


def localize(path: Path) -> None:
    html = path.read_text(encoding="utf-8")
    if '<html lang="zh-CN"' in html and "Data Analytics report" not in html:
        print(f"{path} 已是中文界面，无需重复处理")
        return

    missing = [source for source, _ in REPLACEMENTS if source not in html]
    if missing:
        formatted = "、".join(repr(item) for item in missing)
        raise SystemExit(f"报告模板与预期不一致，缺少待替换文本：{formatted}")

    for source, target in REPLACEMENTS:
        html = html.replace(source, target)
    path.write_text(html, encoding="utf-8")
    print(f"已完成 HTML 界面中文化：{path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "report",
        nargs="?",
        type=Path,
        default=Path("report.html"),
        help="待中文化的便携式 HTML 报告（默认：report.html）",
    )
    args = parser.parse_args()
    localize(args.report)


if __name__ == "__main__":
    main()
