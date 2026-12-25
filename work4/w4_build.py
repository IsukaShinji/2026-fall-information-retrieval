#!/usr/bin/env python3
"""W4.4 生成 IsukaShinji.xlsx 与 review_report.md，并做硬门自检。"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl

HERE = Path(__file__).resolve().parent
XLSX_IN = HERE / "merged_annotation.xlsx"
ROWS = HERE / "rows.jsonl"
FETCHED = HERE / "fetched_pages.jsonl"
VOTES = HERE / "votes.jsonl"
OUT_XLSX = HERE / "IsukaShinji.xlsx"
REPORT = HERE / "review_report.md"
STUDENT = "IsukaShinji"
HEADER = ["student_id", "query", "url", "rel"]


def read_jsonl(path: Path):
    if not path.exists():
        raise SystemExit(f"缺少 {path}")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_text(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def write_xlsx(path: Path, rows) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "query_doc"
    ws.append(HEADER)
    for row in rows:
        ws.append([int(row["student_id"]), row["query"], row["url"], row["rel"]])
    tmp = path.with_name(path.name + ".tmp")
    wb.save(tmp)
    os.replace(tmp, path)


def original_rows():
    wb = openpyxl.load_workbook(XLSX_IN, read_only=True, data_only=True)
    ws = wb["query_doc"]
    out = []
    header = None
    for values in ws.iter_rows(values_only=True):
        if header is None:
            header = [str(x).strip() for x in values]
            continue
        sid = str(values[0]).strip()
        if sid.endswith(".0"):
            sid = sid[:-2]
        if sid != STUDENT:
            continue
        out.append((sid, str(values[1]), str(values[2])))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="W4.4 生成标注 xlsx 与复核报告")
    parser.add_argument("--rows", default=str(ROWS))
    parser.add_argument("--fetched", default=str(FETCHED))
    parser.add_argument("--votes", default=str(VOTES))
    parser.add_argument("--out", default=str(OUT_XLSX))
    parser.add_argument("--report", default=str(REPORT))
    args = parser.parse_args()

    rows = read_jsonl(Path(args.rows))
    fetched = {r["url"]: r for r in read_jsonl(Path(args.fetched))}
    votes = read_jsonl(Path(args.votes))
    if len(rows) != 350:
        raise SystemExit(f"rows 行数不符：{len(rows)}")
    if len(fetched) != 350:
        raise SystemExit(f"fetched 行数不符：{len(fetched)}")
    if len(votes) != 350:
        raise SystemExit(f"votes 行数不符：{len(votes)}")

    vote_by_row = {int(v["row_no"]): v for v in votes}
    output = []
    empty_scores = 0
    inaccessible_zero = 0
    for row in rows:
        row_no = int(row["row_no"])
        page = fetched.get(row["url"]) or {}
        vote = vote_by_row.get(row_no) or {}
        if not page.get("accessible", False):
            rel = 0
            inaccessible_zero += 1
        else:
            value = vote.get("final_score")
            if value is None:
                rel = 0
                empty_scores += 1
            else:
                rel = int(value)
        if isinstance(rel, bool) or not isinstance(rel, int) or not 0 <= rel <= 4:
            raise SystemExit(f"非法 rel: row_no={row_no} rel={rel!r}")
        output.append({
            "row_no": row_no,
            "student_id": row["student_id"],
            "query": row["query"],
            "url": row["url"],
            "rel": rel,
        })

    expected = original_rows()
    actual = [(r["student_id"], r["query"], r["url"]) for r in output]
    if len(expected) != 350 or actual != expected:
        for i, (a, b) in enumerate(zip(actual, expected), 1):
            if a != b:
                raise SystemExit(f"原表逐行不等：row_no={i} actual={a!r} expected={b!r}")
        raise SystemExit(f"原表逐行不等：actual={len(actual)} expected={len(expected)}")

    write_xlsx(Path(args.out), output)

    # 复核报告
    by_query = defaultdict(Counter)
    for row in output:
        by_query[row["query"]][row["rel"]] += 1
    dist = Counter(r["rel"] for r in output)
    zero_ratio = dist.get(0, 0) / len(output)
    model_errors = Counter()
    for vote in votes:
        for model, error in (vote.get("errors") or {}).items():
            model_errors[f"{model}:{error}"] += 1
    high = []
    for vote in votes:
        vals = [vote.get(k) for k in ("s1", "s2", "s3") if vote.get(k) is not None]
        if len(vals) >= 2 and max(vals) - min(vals) >= 2:
            high.append(vote)
    inaccessible = [r for r in rows if not (fetched.get(r["url"]) or {}).get("accessible")]
    l1 = sum(1 for r in fetched.values() if str(r.get("source", "")).startswith("L1_"))
    l2 = sum(1 for r in fetched.values() if r.get("source") == "L2" and r.get("accessible"))
    l3 = sum(1 for r in fetched.values() if not r.get("accessible"))

    lines = ["# W4 相关性标注复核", ""]
    lines.append(f"- 总行数：{len(output)}；rel 分布：" +
                 ", ".join(f"{i}={dist.get(i,0)}" for i in range(5)) +
                 f"；0 分占比 {zero_ratio:.2%}")
    lines.append(f"- L1={l1}（exact {sum(1 for r in fetched.values() if r.get('source')=='L1_exact')} / "
                 f"norm {sum(1 for r in fetched.values() if r.get('source')=='L1_norm')}），"
                 f"L2={l2}，L3={l3}；inaccessible 判 0={inaccessible_zero}")
    lines.append(f"- 空分判 0：{empty_scores}；三票缺失≥2 交人工："
                 f"{sum(1 for v in votes if v.get('needs_human'))}")
    lines.append("- 各 query 分布：")
    for query, counter in by_query.items():
        lines.append(f"  - {query}：" + ", ".join(f"{i}={counter.get(i,0)}" for i in range(5)))
    lines.append("- 各模型 error 计数：" + (", ".join(f"{k}={v}" for k, v in sorted(model_errors.items())) or "无"))
    row_by_no = {int(r["row_no"]): r for r in rows}
    lines.append(f"- |三票极差|≥2 高分歧：{len(high)} 条")
    for vote in high[:60]:
        q_str = (row_by_no.get(int(vote["row_no"])) or {}).get("query", "")
        lines.append(f"  - row_no={vote['row_no']} s1={vote.get('s1')} s2={vote.get('s2')} "
                     f"s3={vote.get('s3')} final={vote.get('final_score')} "
                     f"query={q_str} url={vote['url']}")
        lines.append(f"    理由：r1={vote.get('r1')} | r2={vote.get('r2')} | r3={vote.get('r3')}")
    lines.append(f"- inaccessible 判 0 样本：{len(inaccessible)} 条")
    for row in inaccessible[:40]:
        page = fetched.get(row["url"]) or {}
        lines.append(f"  - row_no={row['row_no']} reason={page.get('error')} url={row['url']}")
    if zero_ratio < 0.40:
        lines.append("- **ALARM：0 分占比 < 40%**；先看下面 20 条非 0 样本，不自动调分。")
        for row in output:
            if row["rel"] > 0:
                lines.append(f"  - row_no={row['row_no']} rel={row['rel']} "
                             f"query={row['query']} url={row['url']}")
                if sum(1 for line in lines if line.startswith("  - row_no=")) >= 20:
                    break
    write_text(Path(args.report), "\n".join(lines) + "\n")

    # 硬门
    assert len(output) == 350
    assert actual == expected
    assert all(isinstance(r["rel"], int) and not isinstance(r["rel"], bool)
               and 0 <= r["rel"] <= 4 for r in output)
    assert all(r["rel"] != -1 for r in output)
    assert all(r["rel"] is not None for r in output)
    print(f"GATE rows: {len(output)} (expect 350) OK")
    print("GATE (student_id,query,url): 350/350 order-equal OK")
    print("GATE rel: all int in 0..4 OK")
    print("GATE rel==-1: 0 OK")
    print("GATE empty rel: 0 OK")
    print(f"W4.4 OK: 350 rows; rel_dist=" +
          ", ".join(f"{i}={dist.get(i,0)}" for i in range(5)) +
          f"; zero_ratio={zero_ratio:.2%}; high_spread={len(high)}; "
          f"L1={l1} L2={l2} L3={l3}")
    print(f"wrote {args.out} and {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
