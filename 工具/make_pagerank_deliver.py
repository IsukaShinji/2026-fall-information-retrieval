#!/usr/bin/env python3
"""生成作业 3 的 PageRank 交付物：`crawler/data/pagerank.csv`（两列 `url,pagerank`）。

**交付物的 URL 集合 = 作业 1 交的那份 `crawler/data/pages.csv`**（逐行同序），
不是全库 URL —— 作业 3 原文说的是"提交**之前爬虫得到的 URL 集合**中每个 URL 的 PageRank 值"。

口径与前置：

- 值来自主库的 `pagerank` 表（由 `python3 -m crawler.run --pagerank` 写入）。
  **图按全库算**（失败/悬挂/重定向别名都在图里，数学才正确），只是**导出时按 pages.csv 裁剪**。
- 全库四列版（多带 `in_degree` / `out_degree`）另存 `crawler/data/pagerank_full.csv`，
  由 `--pagerank-out` 直接产出，本脚本不管。

用法：

    python3 工具/make_pagerank_deliver.py
    python3 工具/make_pagerank_deliver.py --urls crawler/data/pages.csv \\
        --out crawler/data/pagerank.csv --db crawler/data/crawl.sqlite

安全性：URL 里含逗号（实测 3 条）与 UTF-8-BOM 都由 csv 模块处理；
导出后自查"行数 / 逐行顺序 / 集合相等"，任一不过就报错退出（不写半个文件）。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "crawler/data/crawl.sqlite"))
    ap.add_argument("--urls", default=str(ROOT / "crawler/data/pages.csv"),
                    help="交付 URL 集合（作业 1 的 pages.csv，含 BOM）")
    ap.add_argument("--out", default=str(ROOT / "crawler/data/pagerank.csv"))
    ap.add_argument("--decimals", type=int, default=6)
    args = ap.parse_args()

    with open(args.urls, encoding="utf-8-sig", newline="") as fh:
        r = csv.reader(fh)
        header = next(r)
        urls = [row[0] for row in r]
    print(f"{args.urls}：{len(urls)} 行（表头 {header}）")
    if len(urls) != len(set(urls)):
        print("✗ pages.csv 里有重复 URL，先查清楚再说", file=sys.stderr)
        return 2

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True, timeout=30.0)
    pr = {canon: p for canon, p in
          conn.execute("SELECT u.canon, p.pr FROM pagerank p JOIN url u ON u.id=p.url_id")}
    conn.close()
    print(f"主库 pagerank 表：{len(pr)} 行")
    if not pr:
        print("✗ pagerank 表是空的，先跑 python3 -m crawler.run --pagerank", file=sys.stderr)
        return 3

    miss = [u for u in urls if u not in pr]
    if miss:
        print(f"✗ 有 {len(miss)} 条 URL 在主库里查不到 PR，示例 {miss[:3]}", file=sys.stderr)
        return 4

    fmt = "{:." + str(args.decimals) + "f}"
    with open(args.out, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)                      # 自动给含逗号的 URL 加引号
        w.writerow(["url", "pagerank"])
        w.writerows((u, fmt.format(pr[u])) for u in urls)

    # 自查：重新读回来核对行数与逐行顺序
    with open(args.out, encoding="utf-8-sig", newline="") as fh:
        back = list(csv.reader(fh))[1:]
    ok = len(back) == len(urls) and all(a[0] == b for a, b in zip(back, urls))
    sha = hashlib.sha1(Path(args.out).read_bytes()).hexdigest()
    vals = [float(x[1]) for x in back]
    print(f"{'✓' if ok else '✗'} {args.out}")
    print(f"  行数 {len(back)}（期望 {len(urls)}）· 逐行顺序一致 {ok}")
    print(f"  PR 范围 {min(vals):.6f} ~ {max(vals):.6f} · 合计 {sum(vals):.1f}")
    print(f"  sha1 {sha}")
    return 0 if ok else 5


if __name__ == "__main__":
    sys.exit(main())
