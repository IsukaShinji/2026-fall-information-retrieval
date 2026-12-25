#!/usr/bin/env python3
"""用 `pages_index.csv` 的 URL→HTML 映射离线重建出链。

旧全量库损坏后，当前库只保留了 35 万来源页的边。这个脚本流式读取
`pages_index.csv`，对当前库尚未 done 的页面重新解析本地 HTML，补 `page` 行和
`link` 行；新发现的站内目标是只登记、不抓取的图节点。

    python3 工具/rebuild_links_from_local_html.py --limit 1000 --dry-run
    python3 工具/rebuild_links_from_local_html.py --workers 12

脚本可断点续跑：已 done 的页面会跳过。
"""
from __future__ import annotations

import argparse
import csv
import json
import multiprocessing as mp
import os
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "工具"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(TOOLS))

import io_util  # noqa: E402
from crawler import charset_util, config, extract, urlnorm  # noqa: E402
from crawler.store import Store, acquire_writer_lock  # noqa: E402

DATA = ROOT / "crawler" / "data"
INDEX = DATA / "pages_index.csv"
HTML_DIR = DATA / "html"
DB = DATA / "crawl.sqlite"
OUT = DATA / "local_html_link_rebuild_20261022.json"


def loose_key(url: str) -> str | None:
    canon = urlnorm.normalize(url)
    if not canon:
        return None
    parts = urlsplit(canon)
    host = (parts.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    path = parts.path or "/"
    query = parts.query
    return f"{host}{path}" + (f"?{query}" if query else "")


def parse_one(task: tuple[str, str, str]) -> dict | None:
    raw_url, canon, sha1 = task
    path = HTML_DIR / sha1[:2] / f"{sha1}.html"
    try:
        body = io_util.read_bytes(str(path))
        text, charset = charset_util.detect_and_decode(body)
        title, title_source, raw_links, truncated = extract.parse(text, canon)
    except Exception as exc:
        return {"url": raw_url, "canon": canon, "sha1": sha1, "error": f"{type(exc).__name__}: {exc}"}

    per_dst: dict[str, list[str]] = {}
    external: Counter[str] = Counter()
    for absolute, anchor in raw_links:
        target = urlnorm.normalize(absolute)
        if not target or target == canon:
            continue
        host = urlnorm.host_of(target)
        if urlnorm.in_scope(host):
            per_dst.setdefault(target, []).append(anchor)
        elif host:
            external[host] += 1
    links = []
    for target, anchors in per_dst.items():
        picked, seen = [], set()
        for anchor in anchors:
            anchor = (anchor or "").strip()
            if anchor and anchor not in seen:
                seen.add(anchor)
                picked.append(anchor)
            if len(picked) >= 3:
                break
        links.append((target, len(anchors), "\x1f".join(picked)[:300]))
    return {
        "url": raw_url, "canon": canon, "sha1": sha1, "bytes": len(body),
        "title": title, "title_source": title_source, "charset": charset,
        "links": links, "external": list(external.items()),
        "links_truncated": truncated,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()

    lock = None if args.dry_run else acquire_writer_lock(Path(args.db))
    store = None if args.dry_run else Store(args.db)
    before = after = {}
    if store is not None:
        before = {r["state"]: int(r["n"]) for r in store.conn.execute(
            "SELECT state, COUNT(*) AS n FROM url GROUP BY state")}
        before["page"] = int(store.conn.execute("SELECT COUNT(*) FROM page").fetchone()[0])
        before["link"] = int(store.conn.execute("SELECT COUNT(*) FROM link").fetchone()[0])

    done_keys = set()
    if store is not None:
        for row in store.conn.execute(
                "SELECT u.canon FROM page p JOIN url u ON u.id=p.url_id"):
            key = loose_key(row["canon"])
            if key:
                done_keys.add(key)

    def tasks():
        seen = set()
        count = 0
        with open(INDEX, encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                url = row.get("url", "")
                sha1 = row.get("content_sha1", "")
                canon = urlnorm.normalize(url)
                key = loose_key(url)
                if not canon or not sha1 or not key or key in seen or key in done_keys:
                    continue
                seen.add(key)
                path = HTML_DIR / sha1[:2] / f"{sha1}.html"
                if not path.exists():
                    continue
                yield url, canon, sha1
                count += 1
                if args.limit and count >= args.limit:
                    return

    t0 = time.time()
    processed = ok = errors = skipped = 0
    edges_added = nodes_added = 0
    last_report = t0
    with mp.Pool(args.workers) as pool:
        for rec in pool.imap_unordered(parse_one, tasks(), chunksize=32):
            processed += 1
            if rec is None:
                continue
            if rec.get("error"):
                errors += 1
                if errors <= 20:
                    print(f"  ERROR {rec['canon']}: {rec['error']}", flush=True)
                continue
            if args.dry_run:
                ok += 1
                if ok <= 10:
                    print(f"  {rec['bytes']}B links={len(rec['links'])} {rec['title'][:80]!r}", flush=True)
            else:
                canon = rec["canon"]
                row = store.conn.execute(
                    "SELECT id, state, depth FROM url WHERE canon=?", (canon,)).fetchone()
                if row is not None and row["state"] == "done":
                    skipped += 1
                    continue
                if row is None:
                    url_id, created = store.ensure_url(
                        canon, raw=rec["url"], depth=0, priority=0, state="pending")
                    depth = 0
                    nodes_added += int(created)
                else:
                    url_id, depth = int(row["id"]), int(row["depth"])

                canons = [link[0] for link in rec["links"]]
                registered = store.ensure_urls([
                    (target, None, depth + 1, 0, "skipped") for target in canons
                ])
                links = [
                    (int(dst_id), count, anchor)
                    for (target, count, anchor), (dst_id, _created)
                    in zip(rec["links"], registered)
                ]
                content_path = str(HTML_DIR / rec["sha1"][:2] / f"{rec['sha1']}.html")
                store.persist_page(
                    url_id=url_id, title=rec["title"], title_source=rec["title_source"],
                    charset=rec["charset"], content_type="text/html",
                    content_sha1=rec["sha1"], content_path=content_path,
                    content_bytes=int(rec["bytes"]), fetch_seconds=0.0, http_code=200,
                    ext_out=sum(count for _host, count in rec["external"]),
                    fetcher_version=config.FETCHER_VERSION, links=links,
                    ext_links=rec["external"], note="local_html_rebuild_20261022",
                )
                ok += 1
                edges_added += len(links)
            now = time.time()
            if now - last_report >= 10:
                elapsed = now - t0
                print(f"  {processed} 页 / {elapsed/60:.1f} 分钟 / "
                      f"{processed/elapsed:.1f} 页/s / 错误 {errors}", flush=True)
                last_report = now
                if io_util.mem_available_mb() is not None and io_util.mem_available_mb() < 1800:
                    print("  MemAvailable < 1800MB，停止并保留断点", flush=True)
                    break

    if store is not None:
        store.commit()
        after = {r["state"]: int(r["n"]) for r in store.conn.execute(
            "SELECT state, COUNT(*) AS n FROM url GROUP BY state")}
        after["page"] = int(store.conn.execute("SELECT COUNT(*) FROM page").fetchone()[0])
        after["link"] = int(store.conn.execute("SELECT COUNT(*) FROM link").fetchone()[0])

    elapsed = time.time() - t0
    summary = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S%z"),
        "dry_run": args.dry_run, "workers": args.workers, "seconds": round(elapsed, 2),
        "processed": processed, "ok": ok, "errors": errors, "skipped": skipped,
        "edges_added": edges_added, "nodes_added": nodes_added,
        "before": before, "after": after,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    if store is not None:
        store.close()
    if lock is not None:
        lock.close()
    return 0 if errors == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
