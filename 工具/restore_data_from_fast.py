#!/usr/bin/env python3
"""收尾：把快速盘（/tmp）上的主库搬回仓库目录。

    python3 工具/restore_data_from_fast.py [--keep-backup] [--disable-fast]

必须在**爬虫停下来之后**跑。背景见 crawler/fastdata.py 与 项目文档/全过程记录/02-爬虫实现与首轮抓取.md §27：
E: 盘（9p）上 SQLite 写延迟是 ext4 的 40 倍，抓取期间主库放 /tmp 才跑得动；
开发票 / 交作业 / 进 git 前用本脚本把库搬回 crawler/data/crawl.sqlite。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import config, fastdata   # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-backup", action="store_true",
                    help="保留 .slow_backup 保险副本（默认搬回后删掉）")
    ap.add_argument("--disable-fast", action="store_true",
                    help="同时删掉 crawler/.fast_data 标记：以后不再自动切到 /tmp")
    args = ap.parse_args()

    print(f"仓库路径：{config.CRAWL_DB}")
    print(f"现在指向：{Path(config.CRAWL_DB).resolve() if config.CRAWL_DB.exists() else '(不存在)'}")
    ok = fastdata.restore_to_repo(keep_backup=args.keep_backup)
    if args.disable_fast and config.FAST_DATA_MARKER.exists():
        config.FAST_DATA_MARKER.unlink()
        print(f"已删除标记 {config.FAST_DATA_MARKER}：以后抓取直接用仓库里的库（慢，但稳）")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
