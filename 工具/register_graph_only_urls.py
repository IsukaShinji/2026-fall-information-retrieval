#!/usr/bin/env python3
"""把只用于图计算的 URL 登记为 skipped 节点，不联网、不建 page 行。

    python3 工具/register_graph_only_urls.py crawler/data/link_graph_zero_out_nodes_20261022.txt
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import urlnorm  # noqa: E402
from crawler.store import Store, acquire_writer_lock  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--db", default=str(ROOT / "crawler" / "data" / "crawl.sqlite"))
    ap.add_argument("--note", default="graph_only:old_out_degree_0")
    args = ap.parse_args()

    lines = Path(args.path).read_text(encoding="utf-8").splitlines()
    canons = list(dict.fromkeys(
        canon for canon in (urlnorm.normalize(line.strip()) for line in lines if line.strip())
        if canon
    ))
    lock = acquire_writer_lock(Path(args.db))
    store = Store(args.db)
    try:
        before = int(store.conn.execute("SELECT COUNT(*) FROM url").fetchone()[0])
        registered = store.ensure_urls([(canon, None, 0, 0, "skipped") for canon in canons])
        created_ids = [url_id for (url_id, created) in registered if created]
        if created_ids:
            store.mark_skipped_many(created_ids, args.note)
        store.commit()
        after = int(store.conn.execute("SELECT COUNT(*) FROM url").fetchone()[0])
        result = {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S%z"),
            "input": args.path, "unique_urls": len(canons),
            "created": len(created_ids), "before_url_rows": before,
            "after_url_rows": after, "note": args.note,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        store.close()
        lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
