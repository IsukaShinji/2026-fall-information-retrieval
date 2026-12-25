#!/usr/bin/env python3
"""现场探测助教清单中未命中的 URL（只读，不写抓取库）。

用法：
  python3 工具/probe_ta_missing.py \
      --coverage crawler/data/coverage_ta2026_final.csv \
      --out 待验证URL清单_342条_20261022.csv

探针绕过系统代理，导入 crawler.config 以启用 工具/campus_hosts.tsv 的校园 DNS 映射；
每个 host 串行限速，正文最多读 256 KiB，不保存 HTML。
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from crawler import config  # noqa: E402  # 导入即安装校园 DNS 映射

HTML_TYPES = {"", "text/html", "application/xhtml+xml"}
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def missing_urls(path: Path) -> list[str]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [row["ta_url"] for row in csv.DictReader(fh) if row["hit"] == "0"]


def make_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    s.proxies = {}
    s.headers.update({
        "User-Agent": config.USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "close",
    })
    s.max_redirects = 10
    return s


def title_of(body: bytes, content_type: str) -> str:
    if content_type not in HTML_TYPES:
        return ""
    enc = "utf-8"
    m = re.search(r"charset=([\w-]+)", content_type, re.I)
    if m:
        enc = m.group(1)
    text = body.decode(enc, errors="replace")
    m = TITLE_RE.search(text)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


class HostLimiter:
    def __init__(self, interval: float):
        self.interval = interval
        self.lock = threading.Lock()
        self.next_at: dict[str, float] = defaultdict(float)

    def wait(self, host: str) -> None:
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next_at[host])
            self.next_at[host] = at + self.interval
        delay = at - now
        if delay > 0:
            time.sleep(delay)


def probe(url: str, limiter: HostLimiter, timeout: float) -> dict[str, str]:
    host = urlsplit(url).netloc.lower()
    limiter.wait(host)
    started = time.monotonic()
    row = {
        "url": url, "host": host, "result": "", "http": "", "final_url": "",
        "content_type": "", "bytes_read": "", "redirects": "", "title": "",
        "seconds": "", "error": "",
    }
    session = make_session()
    try:
        try:
            resp = session.get(url, stream=True, allow_redirects=True,
                               timeout=(5.0, timeout), verify=True)
        except requests.exceptions.SSLError:
            resp = session.get(url, stream=True, allow_redirects=True,
                               timeout=(5.0, timeout), verify=False)
            row["error"] = "tls_verify_fallback"
        with resp:
            code = resp.status_code
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            body = resp.raw.read(256 * 1024 + 1, decode_content=True) or b""
            body = body[:256 * 1024]
            row.update({
                "http": str(code), "final_url": resp.url, "content_type": ctype,
                "bytes_read": str(len(body)), "redirects": str(len(resp.history)),
                "title": title_of(body, ctype),
            })
            if code >= 400:
                row["result"] = "http_error"
            elif ctype not in HTML_TYPES:
                row["result"] = "non_html"
            elif not body.strip():
                row["result"] = "empty_body"
            else:
                row["result"] = "ok_html"
    except requests.TooManyRedirects as exc:
        row["result"] = "redirect_loop"
        row["error"] = type(exc).__name__
    except requests.Timeout as exc:
        row["result"] = "timeout"
        row["error"] = type(exc).__name__
    except requests.RequestException as exc:
        row["result"] = "network_error"
        row["error"] = f"{type(exc).__name__}:{str(exc)[:180]}"
    finally:
        row["seconds"] = f"{time.monotonic() - started:.3f}"
        session.close()
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--coverage", default="crawler/data/coverage_ta2026_final.csv")
    ap.add_argument("--out", default="待验证URL清单_342条_20261022.csv")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--host-interval", type=float, default=0.5)
    ap.add_argument("--timeout", type=float, default=15.0)
    args = ap.parse_args()

    urls = missing_urls(Path(args.coverage))
    limiter = HostLimiter(args.host_interval)
    rows: list[dict[str, str]] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(probe, url, limiter, args.timeout) for url in urls]
        for i, fut in enumerate(as_completed(futures), 1):
            rows.append(fut.result())
            if i % 25 == 0 or i == len(futures):
                print(f"进度 {i}/{len(futures)}", flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else ["url", "host", "result"]
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter(r["result"] for r in rows)
    print(f"结果：{dict(counts)}")
    print(f"明细：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
