#!/usr/bin/env python3
"""把临时写到快速盘（/tmp）的 HTML 合并回仓库 `crawler/data/html/`，并修正 `page.content_path`。

    python3 工具/merge_fast_html.py [--src 目录] [--dry-run]

背景：2026-09-28 为提吞吐，抓取时可用 `RUC_HTML_FAST=/tmp/ruc_crawl_data/html` 让
`config.HTML_DIR` 临时指向 ext4；/tmp 是易失的，**收尾必须跑本脚本把文件搬回仓库**，
否则重启后语料只剩库里的路径、HTML 拿不回来（交付的 CSV 不受影响，但作业 2 的索引会崩）。

只增不删：目标是 sha1 命名，同名即同内容，已存在就跳过；原仓库里的文件一个不动。
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from crawler import config  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=None,
                    help="快速盘上的 HTML 目录（默认 config.FAST_DATA_DIR/html）")
    ap.add_argument("--dry-run", action="store_true", help="只统计，不复制、不改库")
    args = ap.parse_args()

    src = Path(args.src) if args.src else Path(config.FAST_DATA_DIR) / "html"
    dst = Path(config.HTML_DIR)
    if not src.exists():
        print(f"源目录不存在：{src}（没有需要合并的东西）")
        return 0
    print(f"源：{src}\n目标：{dst}")

    files = [p for p in src.glob("*/*") if p.is_file()]
    copied = skipped = 0
    for p in files:
        d = dst / p.parent.name / p.name
        if d.exists():
            skipped += 1
            continue
        if not args.dry_run:
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, d)
        copied += 1
    print(f"待合并 {len(files)} 个文件：新复制 {copied}，已存在跳过 {skipped}")

    if args.dry_run:
        with sqlite3.connect(f"file:{config.CRAWL_DB}?mode=ro", uri=True) as c:
            n = c.execute("SELECT COUNT(*) FROM page WHERE content_path LIKE ?",
                          (str(src) + "/%",)).fetchone()[0]
        print(f"[dry-run] 需要改 content_path 的行数：{n}")
        return 0

    conn = sqlite3.connect(str(config.CRAWL_DB))
    n = conn.execute("UPDATE page SET content_path = replace(content_path, ?, ?) WHERE content_path LIKE ?",
                     (str(src) + "/", str(dst) + "/", str(src) + "/%")).rowcount
    conn.commit()
    conn.close()
    print(f"已把 {n} 行的 content_path 改回仓库路径")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
