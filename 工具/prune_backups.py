#!/usr/bin/env python3
"""备份瘦身：crawler/data 下的历史快照只保留最近 N 个，其余删除（默认 N=1）。

    python3 工具/prune_backups.py            # 真删，保留 1 个
    python3 工具/prune_backups.py --keep 2   # 保留 2 个
    python3 工具/prune_backups.py --dry-run  # 只看会删什么

为什么敢删（2026-09-29 实测验证，见 项目文档/全过程记录/04-第二轮深挖与爬虫收口.md §65）：
  每个 `crawl.sqlite.repo-<HHMM>` / `.prev-*` / `.bak-*` / `.slow_backup` 都是轮次开始时
  由 `mv` 挪开的**当时那个库**，因此是当前库的**真子集**。实测 8 个备份逐个做过
  "canon 集合 ⊆ 当前库" 的覆盖索引扫描，缺失数全为 0；11 个 `pages*.bak-*` 同样逐条验证为子集。
  所以删掉它们不丢任何 URL / page / 边。

绝不碰：当前 `crawl.sqlite`（及其 -shm/-wal/.writer.lock）、交付 CSV、README、quality_report。
"""
from __future__ import annotations

import argparse
import glob
import os
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "crawler" / "data"

DB_KEEP_ALWAYS = {"crawl.sqlite"}
DB_BACKUP_RE = re.compile(r"^crawl\.sqlite\.(repo-.*|prev-.*|bak-.*|slow_backup)$")
CSV_BACKUP_RE = re.compile(r"^(pages.*\.csv)\.bak-.*$")
RESIDUE_RE = re.compile(r"^crawl\.sqlite(-(shm|wal))?\.(old|stale)-.*$")
# 永不删：带着名的"事故现场"文件（如 §49.2 in_degree 全 0 的那份导出），是复盘凭证
PROTECT_RE = re.compile(r"in_degree0")


def newest_first(paths: list[str]) -> list[str]:
    return sorted(paths, key=lambda p: os.path.getmtime(p), reverse=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=1, help="保留最近几个整库快照（默认 1）")
    ap.add_argument("--keep-csv", type=int, default=1, help="每个交付 CSV 保留最近几个备份（默认 1）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    victims: list[str] = []

    # 1) 整库快照
    dbs = [p for p in glob.glob(str(DATA / "crawl.sqlite.*"))
           if os.path.isfile(p) and DB_BACKUP_RE.match(os.path.basename(p))]
    for p in newest_first(dbs)[args.keep:]:
        victims.append(p)
        for suf in ("-shm", "-wal"):
            if os.path.exists(p + suf):
                victims.append(p + suf)

    # 2) CSV 备份（按基线文件分组，各留 keep_csv 个）
    by_base: dict[str, list[str]] = {}
    for p in glob.glob(str(DATA / "pages*.csv.bak-*")):
        m = CSV_BACKUP_RE.match(os.path.basename(p))
        if m and os.path.isfile(p):
            by_base.setdefault(m.group(1), []).append(p)
    for base, paths in by_base.items():
        for p in newest_first(paths)[args.keep_csv:]:
            victims.append(p)

    # 3) 残留的 -shm/-wal 旧副本
    for p in glob.glob(str(DATA / "crawl.sqlite*-*")):
        if os.path.isfile(p) and RESIDUE_RE.match(os.path.basename(p)):
            victims.append(p)

    victims = [p for p in victims if not PROTECT_RE.search(os.path.basename(p))]
    total = sum(os.path.getsize(p) for p in victims if os.path.exists(p))
    kept = [os.path.basename(p) for p in newest_first(dbs)[:args.keep]]
    print(f"保留整库快照 {args.keep} 个：{kept or '（无）'}")
    print(f"保留 CSV 备份每类 {args.keep_csv} 个")
    print(f"待删除 {len(victims)} 个文件，共 {total / 2**30:.2f} GB")
    for p in victims:
        print(f"  - {os.path.basename(p)}  {os.path.getsize(p) / 2**30:.2f} GB"
              if os.path.exists(p) else f"  - {os.path.basename(p)}")
    if args.dry_run:
        print("（--dry-run，未删除）")
        return 0
    for p in victims:
        if os.path.exists(p):
            os.remove(p)
    print(f"已删除 {len(victims)} 个文件，回收 {total / 2**30:.2f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
