#!/usr/bin/env python3
"""抓取过程中抽检 HTML 落盘质量（不需要网络，边抓边跑）。

    python3 工具/quality_probe.py [--minutes 15] [--sample 300]

抽检对象 = 最近 N 分钟内入库的页面（默认 15 分钟）。逐条核对：
  1. content_path 指向的文件存在、非空、字节数 == DB 记录
  2. 抽样 40 个算 sha1 与 DB content_sha1 是否一致（检测写坏/串页）
  3. 解码（按 DB 记录的 charset 走重解路径）后 U+FFFD 占比、标题是否为空
  4. 是否有出边（link 表里该 src 的行数）、content_path 是否落在仓库 html/ 下
"""
from __future__ import annotations

import argparse
import hashlib
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DB = ROOT / "crawler" / "data" / "crawl.sqlite"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=15.0)
    ap.add_argument("--sample", type=int, default=300)
    ap.add_argument("--sha-check", type=int, default=40)
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    since = int(time.time()) - int(args.minutes * 60)
    rows = conn.execute("""
        SELECT u.canon, p.content_path, p.content_bytes, p.content_sha1, p.charset,
               p.title, p.content_type, p.fetch_seconds,
               (SELECT COUNT(*) FROM link WHERE link.src = u.id)
        FROM page p JOIN url u ON u.id = p.url_id
        WHERE p.fetched_ts >= ? AND u.state = 'done'
        ORDER BY p.fetched_ts DESC LIMIT ?""", (since, args.sample)).fetchall()
    window = conn.execute(
        "SELECT COUNT(*) FROM page WHERE fetched_ts >= ?", (since,)).fetchone()[0]

    if not rows:
        print(f"最近 {args.minutes:g} 分钟没有新页面入库（窗口内 {window} 页）")
        return 0

    from crawler import charset_util

    missing = empty = size_mismatch = 0
    bad_sha = 0
    no_out = 0
    out_tmp = 0
    bad_utf8 = 0
    repl_total = 0
    repl_worst = []
    empty_title = 0
    sizes = []
    for i, (canon, path, nbytes, sha1, cs, title, ctype, fsec, outdeg) in enumerate(rows):
        p = Path(path) if path else None
        if not p or not p.exists():
            missing += 1
            continue
        if str(p).startswith("/tmp/"):
            out_tmp += 1
        data = p.read_bytes()
        if not data:
            empty += 1
        if nbytes is not None and len(data) != nbytes:
            size_mismatch += 1
        if i < args.sha_check and hashlib.sha1(data).hexdigest() != sha1:
            bad_sha += 1
        if outdeg == 0:
            no_out += 1
        if not (title or "").strip():
            empty_title += 1
        try:
            text, _ = charset_util.detect_and_decode(data, cs)
            if text is None:
                bad_utf8 += 1
                continue
        except Exception:
            bad_utf8 += 1
            continue
        repl = text.count("\ufffd")
        repl_total += repl
        if repl:
            repl_worst.append((repl, len(text), canon))
        sizes.append(len(data))

    n = len(rows)
    sizes_sorted = sorted(sizes)
    def pct(q):
        return sizes_sorted[min(len(sizes_sorted) - 1, int(len(sizes_sorted) * q))] if sizes_sorted else 0
    print(f"窗口：最近 {args.minutes:g} 分钟入库 {window} 页；本次抽检 {n} 页")
    print(f"  文件缺失 {missing} | 空文件 {empty} | 字节数与 DB 不符 {size_mismatch} | sha1 抽样不符 {bad_sha}/{min(args.sha_check, n)}")
    print(f"  content_path 落在 /tmp {out_tmp}（应为 0） | 无出边 {no_out} | 解码失败 {bad_utf8}")
    print(f"  空标题 {empty_title} | U+FFFD 合计 {repl_total}（含替换符的页 {len(repl_worst)}）")
    if sizes_sorted:
        print(f"  大小 KB：p10 {pct(.10)/1024:.1f} / p50 {pct(.50)/1024:.1f} / p90 {pct(.90)/1024:.1f} | "
              f"<1KB {sum(1 for s in sizes if s < 1024)} | <5KB {sum(1 for s in sizes if s < 5120)}")
    for r in sorted(repl_worst, reverse=True)[:3]:
        print(f"   ↳ U+FFFD×{r[0]}（正文 {r[1]} 字符）{r[2][:110]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
