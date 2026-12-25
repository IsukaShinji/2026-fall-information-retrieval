#!/usr/bin/env python3
"""W4.2 为 350 条 query-doc 对取正文：L1 本地索引，L2 在线抓取，L3 不可达。"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from lxml import html as lxml_html

HERE = Path(__file__).resolve().parent
ROWS = HERE / "rows.jsonl"
OUT = HERE / "fetched_pages.jsonl"
FULL_DB = Path.home() / "search3_work/full_index_v2/full_index_544615_simhash.sqlite"
PARA_DB = Path.home() / "search3_work/para_index_v1/para.sqlite"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
BODY_LIMIT = 2500


def read_jsonl(path: Path):
    if not path.exists():
        return []
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def normalize_url(url: str) -> str:
    """小写 host、unquote、去尾部 /、去 index.htm(l)、忽略 http/https。"""
    raw = (url or "").strip()
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        return raw.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    if port and port not in (80, 443):
        host = f"{host}:{port}"
    path = urllib.parse.unquote(parts.path or "")
    path = re.sub(r"/index\.html?$", "/", path, flags=re.I)
    path = path.rstrip("/")
    query = urllib.parse.unquote(parts.query or "")
    return host + path + (("?" + query) if query else "")


def load_rows(path: Path):
    rows = read_jsonl(path)
    if len(rows) != 350:
        raise SystemExit(f"rows.jsonl 行数不符：{len(rows)}")
    return rows


def open_ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    con.execute("PRAGMA query_only=ON")
    return con


def l1_match(rows):
    """一次扫描 doc，精确优先，规范化兜底。返回 row_no -> metadata。"""
    exact_targets = {}
    norm_targets = {}
    for row in rows:
        exact_targets.setdefault(row["url"], []).append(row["row_no"])
        norm_targets.setdefault(normalize_url(row["url"]), []).append(row["row_no"])
    exact_hits, norm_hits = {}, {}
    con = open_ro(FULL_DB)
    try:
        cur = con.execute("SELECT sha1, url, title FROM doc")
        for sha1, url, title in cur:
            url = url or ""
            if url in exact_targets:
                for row_no in exact_targets[url]:
                    exact_hits.setdefault(row_no, (sha1, url, title or "", "L1_exact"))
            norm = normalize_url(url)
            if norm in norm_targets:
                for row_no in norm_targets[norm]:
                    norm_hits.setdefault(row_no, (sha1, url, title or "", "L1_norm"))
    finally:
        con.close()
    hits = {}
    for row_no, value in exact_hits.items():
        hits[row_no] = value
    for row_no, value in norm_hits.items():
        hits.setdefault(row_no, value)
    return hits


def body_for_sha1(con, sha1: str):
    row = con.execute("SELECT text FROM doc_text WHERE sha1=?", (sha1,)).fetchone()
    if row and row[0]:
        return row[0], "doc_text"
    parts = [r[0] for r in con.execute(
        "SELECT text FROM para WHERE sha1=? ORDER BY para_id", (sha1,)) if r[0]]
    if parts:
        return "\n".join(parts), "para"
    return "", "missing"


def fetch_once(url: str, timeout: float = 10.0):
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            status = getattr(resp, "status", None) or 200
            raw = resp.read(2_000_000)
            return raw, status, round((time.perf_counter() - started) * 1000, 1), None
    except urllib.error.HTTPError as exc:
        return b"", exc.code, round((time.perf_counter() - started) * 1000, 1), f"http_{exc.code}"
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        text = str(reason).lower()
        if isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in text:
            code = "timeout"
        elif "certificate" in text or "ssl" in text:
            code = "tls_error"
        elif "name or service" in text or "nodename" in text:
            code = "dns_error"
        elif isinstance(reason, ConnectionRefusedError) or "refused" in text:
            code = "conn_refused"
        else:
            code = "url_error"
        return b"", None, round((time.perf_counter() - started) * 1000, 1), code
    except (TimeoutError, socket.timeout):
        return b"", None, round((time.perf_counter() - started) * 1000, 1), "timeout"
    except Exception:
        return b"", None, round((time.perf_counter() - started) * 1000, 1), "conn_refused"


def toggle_scheme(url: str) -> str:
    if url.startswith("https://"):
        return "http://" + url[len("https://"):]
    if url.startswith("http://"):
        return "https://" + url[len("http://"):]
    return url


def l2_fetch(url: str):
    raw, status, ms, error = fetch_once(url)
    used = url
    first_error, first_status = error, status
    if error:
        alt = toggle_scheme(url)
        if alt != url:
            raw, status, ms, error = fetch_once(alt)
            used = alt
    if error:
        # 互转后仍失败时保留原始 URL 的失败原因，避免 http_502 被 https 的
        # tls_error 覆盖；互转只作为一次重试。
        reason = first_error or error
        return {"accessible": False, "source": "L3", "title": "", "body": "",
                "http_status": first_status, "error": reason, "final_url": used}
    try:
        doc = lxml_html.fromstring(raw)
    except Exception:
        return {"accessible": False, "source": "L3", "title": "", "body": "",
                "http_status": status, "error": "parse_error", "final_url": used}
    for node in doc.xpath("//script|//style|//nav|//footer"):
        node.drop_tree()
    title = " ".join(doc.xpath("//title//text()")).strip()
    text = doc.text_content()
    text = re.sub(r"\s+", " ", text).strip()
    return {"accessible": True, "source": "L2", "title": title,
            "body": text[:BODY_LIMIT], "http_status": status, "error": None,
            "final_url": used, "body_len": len(text)}


def main() -> int:
    parser = argparse.ArgumentParser(description="W4.2 取正文（L1 本地 / L2 在线 / L3 不可达）")
    parser.add_argument("--rows", default=str(ROWS))
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--no-l2", action="store_true", help="只跑 L1，不联网")
    parser.add_argument("--l1-threshold", type=float, default=0.85)
    args = parser.parse_args()

    rows = load_rows(Path(args.rows))
    existing = read_jsonl(Path(args.out))
    done = {row["url"]: row for row in existing if row.get("url")}
    todo = [row for row in rows if row["url"] not in done]
    print(f"W4.2 rows={len(rows)} existing={len(existing)} todo={len(todo)}")

    hits = l1_match(rows)
    para_con = open_ro(PARA_DB)
    results = dict(done)
    try:
        for row in rows:
            if row["url"] in results:
                continue
            hit = hits.get(row["row_no"])
            if not hit:
                continue
            sha1, doc_url, title, source = hit
            body, body_source = body_for_sha1(para_con, sha1)
            results[row["url"]] = {
                "row_no": row["row_no"], "url": row["url"], "accessible": True,
                "source": source, "title": title or "", "body": body[:BODY_LIMIT],
                "body_len": len(body), "body_source": body_source,
                "http_status": None, "error": None if body else "body_missing",
                "sha1": sha1, "doc_url": doc_url,
            }
    finally:
        para_con.close()

    l1_count = sum(1 for row in rows if row["url"] in results and
                  str(results[row["url"]].get("source", "")).startswith("L1_"))
    l1_rate = l1_count / len(rows) if rows else 0
    print(f"L1 hit {l1_count}/{len(rows)} ({l1_rate:.2%})")
    if l1_rate < args.l1_threshold:
        write_jsonl(Path(args.out), [results[r["url"]] for r in rows if r["url"] in results])
        print(f"STOP: L1 命中率 {l1_rate:.2%} < {args.l1_threshold:.0%}；"
              f"未进入 L2。请先复核 URL 规范化映射。", file=sys.stderr)
        return 2

    if not args.no_l2:
        for row in rows:
            if row["url"] in results:
                continue
            fetched = l2_fetch(row["url"])
            record = {
                "row_no": row["row_no"], "url": row["url"],
                "accessible": fetched["accessible"], "source": fetched["source"],
                "title": fetched["title"], "body": fetched["body"][:BODY_LIMIT],
                "body_len": fetched.get("body_len", len(fetched["body"])),
                "body_source": "http", "http_status": fetched["http_status"],
                "error": fetched["error"], "final_url": fetched.get("final_url", row["url"]),
            }
            results[row["url"]] = record
            write_jsonl(Path(args.out), [results[r["url"]] for r in rows if r["url"] in results])
            print(f"L2 {row['row_no']:3d} {row['url'][:70]} "
                  f"{'OK' if record['accessible'] else record['error']}")

    final = [results[row["url"]] for row in rows if row["url"] in results]
    write_jsonl(Path(args.out), final)
    l1 = sum(1 for r in final if str(r.get("source", "")).startswith("L1_"))
    l2 = sum(1 for r in final if r.get("source") == "L2" and r.get("accessible"))
    l3 = sum(1 for r in final if not r.get("accessible"))
    print(f"W4.2 done: L1={l1} L2={l2} L3={l3} total={len(final)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
