#!/usr/bin/env python3
"""W4.1 提取 IsukaShinji 的 350 条 query-doc 对。"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import openpyxl

HERE = Path(__file__).resolve().parent
XLSX = HERE / "merged_annotation.xlsx"
OUT = HERE / "rows.jsonl"
STUDENT = "IsukaShinji"
EXPECTED_QUERIES = {
    "site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间": 129,
    "中国人民大学 生源地助学贷款 回执码 录入时间 未录入": 84,
    "人大 室外体育场地 借用申请 办理部门": 47,
    "中国人民大学本科生体质健康测试安排及毕业要求": 46,
    "人工智能生成图片 著作权 独创性 作者署名权 信息网络传播权 北京互联网法院": 44,
}
HEADER = ["student_id", "query", "url", "rel"]


def norm_student(value) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    return text


def write_jsonl(path: Path, rows) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def main() -> int:
    parser = argparse.ArgumentParser(description="W4.1 提取指定学号的标注行")
    parser.add_argument("--xlsx", default=str(XLSX))
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()

    wb = openpyxl.load_workbook(args.xlsx, read_only=True, data_only=True)
    if "query_doc" not in wb.sheetnames:
        raise SystemExit(f"缺少 sheet query_doc：{wb.sheetnames}")
    ws = wb["query_doc"]
    rows = []
    header = None
    data_index = 0
    for excel_row, values in enumerate(ws.iter_rows(values_only=True), 1):
        if header is None:
            header = [str(x).strip() if x is not None else "" for x in values]
            if header[:4] != HEADER:
                raise SystemExit(f"表头不符：{header}")
            continue
        if all(v is None for v in values):
            continue
        data_index += 1
        sid = norm_student(values[0])
        if sid != STUDENT:
            continue
        query = values[1] if values[1] is not None else ""
        url = values[2] if values[2] is not None else ""
        rows.append({
            "row_no": len(rows) + 1,
            "excel_row": excel_row,
            "student_id": sid,
            "query": str(query),
            "url": str(url),
            "rel_original": values[3] if len(values) > 3 else None,
        })

    if len(rows) != 350:
        raise SystemExit(f"行数不符：{len(rows)} != 350")
    counts = Counter(row["query"] for row in rows)
    if dict(counts) != EXPECTED_QUERIES:
        raise SystemExit(f"query 分布不符：{dict(counts)}")
    if len(counts) != 5:
        raise SystemExit(f"query 数不符：{len(counts)}")
    write_jsonl(Path(args.out), rows)
    print(f"W4.1 OK: 350 rows, 5 queries, distribution={dict(counts)}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
