#!/usr/bin/env python3
"""按当前编码判定链重解已抓页面，修掉"用错码表"的标题（本地重解，不重爬）。

    python3 工具/refix_charsets.py [--all] [--dry-run]

背景（笔记 §28）：E: 盘上抓完的正文都存了原始字节（`data/html/<sha1>.html`），
chardet 偶尔会把中文页猜成 macroman/johab（实测全库 26 万个标题里只有 1 个真被解错）。
charset_util 现在加了确定性补判（解出来只剩排版符号 + gb18030 能解出汉字 -> 改按 gb18030），
本脚本把这些页面用**新逻辑**重新解一遍并更新库里的 title/charset/title_source。

默认只处理"当初就不是可信码表"的页面（几百个，几秒）；--all 会重解全部页面（几分钟）。
页面出边不动（标题不影响图），所以不用重跑 PageRank。
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import charset_util, config, extract   # noqa: E402

TRUSTED = {"utf-8", "utf-8-sig", "gb18030", "big5", "big5hkscs", "ascii", "utf-8(replace)"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="重解全部页面（默认只解可疑码表的页面）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(str(config.CRAWL_DB), timeout=60, isolation_level=None)  # autocommit
    where = "" if args.all else (
        " WHERE p.charset IS NULL OR p.charset NOT IN (%s)" % ",".join("?" * len(TRUSTED)))
    rows = list(conn.execute(
        "SELECT p.url_id, u.canon, p.charset, p.title, p.content_sha1, p.content_path"
        " FROM page p JOIN url u ON u.id = p.url_id" + where,
        [] if args.all else list(TRUSTED)))
    print(f"待重解 {len(rows)} 页（--all={args.all}）")

    fixed, missing = 0, 0
    for url_id, canon, old_cs, old_title, sha, cpath in rows:
        path = Path(cpath) if cpath else Path(config.HTML_DIR) / (sha or "")[:2] / f"{sha}.html"
        if not path.exists():
            missing += 1
            continue
        text, charset = charset_util.detect_and_decode(path.read_bytes(), None)
        if charset == old_cs:
            continue
        try:
            title, title_source, _links, _trunc = extract.parse(text, canon)
        except Exception:
            continue
        print(f"  {old_cs:14s} -> {charset:9s} | {(old_title or '')[:26]!r} -> {title[:26]!r} | {canon[:60]}")
        if not args.dry_run:
            conn.execute("UPDATE page SET title=?, title_source=?, charset=? WHERE url_id=?",
                         (title, title_source, charset, url_id))
        fixed += 1
    # 连接是 autocommit（isolation_level=None），UPDATE 即时生效，不需要显式 COMMIT
    conn.close()
    print(f"修正 {fixed} 页，缺 HTML 文件 {missing} 页"
          + ("（--dry-run，未写库）" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
