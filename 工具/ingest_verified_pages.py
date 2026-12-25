#!/usr/bin/env python3
"""把人工复核确认有正文的页面重新抓取并写入当前爬虫库。

默认只处理 2026-10-22 WorkBuddy 复核过的 6 个 URL。脚本按响应体嗅探 HTML，
不把 `application/octet-stream` 直接当成二进制文件；原始内容写入
`crawler/data/html/<sha1[:2]>/<sha1>.html`，标题和出链用现有解析器重建。

    python3 工具/ingest_verified_pages.py --limit 1 --dry-run
    python3 工具/ingest_verified_pages.py

新发现的站内链接只登记为图节点（state=skipped），不会因此启动新的抓取。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import charset_util, config, extract, urlnorm  # noqa: E402
from crawler.store import Store, acquire_writer_lock  # noqa: E402

DB = ROOT / "crawler" / "data" / "crawl.sqlite"
HTML_DIR = ROOT / "crawler" / "data" / "html"
OUT_JSON = ROOT / "crawler" / "data" / "verified_ingest_20261022.json"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
TIMEOUT = 20
MAX_BYTES = config.MAX_PAGE_BYTES

URLS = [
    "http://en.nads.ruc.edu.cn/ResearchUpdate/The%2017th%20RUC%20Area%20Studies%20Forum%20Space%20and%20Sanctions%20in%20Foreign-related%20Rule%20of%20Law%20was%20held%20successfully.",
    "http://math.ruc.edu.cn/szdw/zgjs/&txiang@ruc.edu.cn",
    "http://math.ruc.edu.cn/szdw/zgjs/8250-0688&huchangying@gmail.com%EF%BC%8C%20hucy@ruc.edu.cn",
    "http://www.imi.ruc.edu.cn/cbw/yjbg/%E3%80%90IMI%20Report%20No.2516%E3%80%912025%E4%BA%BA%E6%B0%91%E5%B8%81%E5%9B%BD%E9%99%85%E5%8C%96%E8%AF%BE%E9%A2%98%E6%88%90%E6%9E%9C%E5%8F%91%E5%B8%83%E7%A8%BF",
    "https://mba.rmbs.ruc.edu.cn/xsfz/zt/dekt/https:/mp.weixin.qq.com/s/g2oFpeyAhrnuO_JyXg-A8g",
    "https://mba.rmbs.ruc.edu.cn/xwzx/dt/https:/mp.weixin.qq.com/s/43FwIbmpYZzXLv6eEZpnqw",
]


def header_charset(content_type: str) -> str | None:
    match = re.search(r"charset\s*=\s*([\w\-]+)", content_type, re.I)
    return match.group(1) if match else None


def looks_html(body: bytes, content_type: str) -> bool:
    ctype = content_type.split(";", 1)[0].strip().lower()
    if ctype in {"text/html", "application/xhtml+xml"}:
        return True
    head = body[:8192].lstrip().lower()
    return any(marker in head for marker in (
        b"<!doctype html", b"<html", b"<head", b"<title", b"<meta",
    ))


def fetch(url: str) -> dict:
    context = ssl._create_unverified_context()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
    )
    request = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",
        "Connection": "close",
    })
    started = time.time()
    try:
        response = opener.open(request, timeout=TIMEOUT)
        status, final_url, content_type = response.status, response.url, response.headers.get("Content-Type", "")
        body = response.read(MAX_BYTES + 1)
        response.close()
    except urllib.error.HTTPError as exc:
        status, final_url, content_type = exc.code, exc.url, exc.headers.get("Content-Type", "")
        body = exc.read(MAX_BYTES + 1)
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
        raise RuntimeError(f"request failed: {type(exc).__name__}: {exc}") from exc
    return {
        "status": status,
        "final_url": final_url,
        "content_type": content_type,
        "body": body,
        "seconds": round(time.time() - started, 3),
    }


def register_links(store: Store, source_id: int, source_depth: int, page_canon: str,
                   raw_links: list[tuple[str, str]]) -> tuple[list[tuple[int, int, str]], list[tuple[str, int]]]:
    per_dst: dict[str, list[str]] = defaultdict(list)
    external: Counter[str] = Counter()
    for absolute, anchor in raw_links:
        canon = urlnorm.normalize(absolute)
        if not canon or canon == page_canon:
            continue
        host = urlnorm.host_of(canon)
        if urlnorm.in_scope(host):
            per_dst[canon].append(anchor)
        elif host:
            external[host] += 1

    canons = list(per_dst)
    registered = store.ensure_urls([
        (canon, None, source_depth + 1, 0, "skipped") for canon in canons
    ])
    links: list[tuple[int, int, str]] = []
    for canon, (dst_id, _created) in zip(canons, registered):
        anchors = []
        seen = set()
        for anchor in per_dst[canon]:
            anchor = (anchor or "").strip()
            if anchor and anchor not in seen:
                seen.add(anchor)
                anchors.append(anchor)
            if len(anchors) >= 3:
                break
        links.append((dst_id, len(per_dst[canon]), "\x1f".join(anchors)[:300]))
    return links, list(external.items())


def save_content(body: bytes) -> tuple[str, str]:
    sha1 = hashlib.sha1(body).hexdigest()
    path = HTML_DIR / sha1[:2] / f"{sha1}.html"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        with open(tmp, "wb") as handle:
            handle.write(body)
        os.replace(tmp, path)
    return sha1, str(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="只处理前 N 条（0=全部）")
    parser.add_argument("--dry-run", action="store_true", help="联网检查并解析，但不写库和 HTML")
    parser.add_argument("--db", default=str(DB))
    parser.add_argument("--out", default=str(OUT_JSON))
    args = parser.parse_args()

    urls = URLS[: args.limit] if args.limit else URLS
    lock = None if args.dry_run else acquire_writer_lock(Path(args.db))
    store = None if args.dry_run else Store(args.db)
    records: list[dict] = []
    before: dict[str, int] = {}
    try:
        if store is not None:
            before = {row["state"]: int(row["n"]) for row in store.conn.execute(
                "SELECT state, COUNT(*) AS n FROM url GROUP BY state"
            )}
            before["page"] = int(store.conn.execute("SELECT COUNT(*) FROM page").fetchone()[0])
            before["link"] = int(store.conn.execute("SELECT COUNT(*) FROM link").fetchone()[0])

        for index, url in enumerate(urls, 1):
            canon = urlnorm.normalize(url)
            print(f"[{index}/{len(urls)}] GET {url}", flush=True)
            rec = {"url": url, "canon": canon, "ok": False}
            try:
                result = fetch(url)
                body = result["body"]
                rec.update({key: result[key] for key in (
                    "status", "final_url", "content_type", "seconds"
                )})
                rec["bytes"] = len(body)
                if result["status"] != 200:
                    raise RuntimeError(f"HTTP {result['status']}")
                if len(body) > MAX_BYTES:
                    raise RuntimeError(f"body too large: {len(body)} bytes")
                if not looks_html(body, result["content_type"]):
                    raise RuntimeError("body does not look like HTML")

                text, used_charset = charset_util.detect_and_decode(body, header_charset(result["content_type"]))
                title, title_source, raw_links, truncated = extract.parse(text, canon or url)
                rec.update({
                    "title": title,
                    "title_source": title_source,
                    "charset": used_charset,
                    "raw_links": len(raw_links),
                    "links_truncated": truncated,
                })
                if args.dry_run:
                    rec["ok"] = True
                    print(f"  -> {result['status']} {len(body)} bytes, title={title!r}, links={len(raw_links)}", flush=True)
                    records.append(rec)
                    continue

                row = store.conn.execute(
                    "SELECT id, depth, state FROM url WHERE canon=?", (canon,)
                ).fetchone()
                if row is None:
                    raise RuntimeError("URL not registered in database")
                links, ext_links = register_links(store, int(row["id"]), int(row["depth"]), canon, raw_links)
                sha1, html_path = save_content(body)
                store.persist_page(
                    url_id=int(row["id"]), title=title, title_source=title_source,
                    charset=used_charset, content_type=result["content_type"],
                    content_sha1=sha1, content_path=html_path, content_bytes=len(body),
                    fetch_seconds=result["seconds"], http_code=200,
                    ext_out=sum(count for _host, count in ext_links),
                    fetcher_version=config.FETCHER_VERSION, links=links,
                    ext_links=ext_links, note="verified_ingest_workbuddy_20261022",
                )
                store.commit()
                rec.update({
                    "ok": True,
                    "url_id": int(row["id"]),
                    "old_state": row["state"],
                    "sha1": sha1,
                    "html_path": html_path,
                    "in_scope_edges": len(links),
                    "external_edges": len(ext_links),
                })
                print(
                    f"  -> done id={row['id']} {len(body)} bytes, title={title!r}, "
                    f"edges={len(links)}, sha1={sha1[:12]}", flush=True
                )
            except Exception as exc:
                rec["error"] = f"{type(exc).__name__}: {exc}"
                print(f"  -> FAILED: {rec['error']}", flush=True)
            records.append(rec)

        after: dict[str, int] = {}
        if store is not None:
            after = {row["state"]: int(row["n"]) for row in store.conn.execute(
                "SELECT state, COUNT(*) AS n FROM url GROUP BY state"
            )}
            after["page"] = int(store.conn.execute("SELECT COUNT(*) FROM page").fetchone()[0])
            after["link"] = int(store.conn.execute("SELECT COUNT(*) FROM link").fetchone()[0])

        summary = {
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S%z"),
            "network": {
                "proxy": "disabled explicitly (ProxyHandler({}))",
                "campus_dns_mapped": config.CAMPUS_DNS_MAPPED,
                "timeout_seconds": TIMEOUT,
                "user_agent": UA,
                "tls_verify": False,
            },
            "dry_run": args.dry_run,
            "before": before,
            "after": after,
            "records": records,
        }
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        ok = sum(1 for rec in records if rec.get("ok"))
        print(f"完成：{ok}/{len(records)} 成功；明细 {out}", flush=True)
        return 0 if ok == len(records) else 2
    finally:
        if store is not None:
            store.close()
        if lock is not None:
            lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
