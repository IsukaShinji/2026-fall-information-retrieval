#!/usr/bin/env python3
"""用交付 CSV 核对助教最终 URL 清单的覆盖（不依赖 SQLite）。

用法：
  python3 工具/audit_ta_coverage.py \
      --json 作业要求/作业1爬虫要求/ruc_urls2026.json \
      --done-csv crawler/data/pages_with_aliases.csv \
      --done-csv crawler/data/backfill_pages_with_aliases.csv \
      --out crawler/data/coverage_ta2026.csv

输出四列 ta_url,canon,match,hit；match 为 strict / scheme / slash / missing。
不依赖 SQLite，适合旧全量库损坏后仍用交付 CSV 做覆盖审计。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import urlnorm  # noqa: E402


def json_urls(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(payload, dict):
        payload = payload.get("urls") or payload.get("data") or []
    return [str(x.get("url") if isinstance(x, dict) else x).strip()
            for x in payload if (x.get("url") if isinstance(x, dict) else x)]


def csv_urls(path: Path) -> list[str]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or "url" not in reader.fieldnames:
            raise ValueError(f"{path} 缺少 url 列")
        return [row["url"].strip() for row in reader if row.get("url")]


def variants(canon: str):
    parts = urlsplit(canon)
    other = "https" if parts.scheme == "http" else "http"
    yield "scheme", urlunsplit((other, parts.netloc, parts.path, parts.query, ""))
    path = parts.path[:-1] if parts.path.endswith("/") and len(parts.path) > 1 else parts.path + "/"
    yield "slash", urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    ap.add_argument("--done-csv", action="append", default=[])
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    ta = json_urls(Path(args.json))
    done = set()
    for name in args.done_csv:
        rows = csv_urls(Path(name))
        done.update(c for c in (urlnorm.normalize(u) for u in rows) if c)
        print(f"{name}: {len(rows)} 行，累计去重 done {len(done)}")

    counts = {"strict": 0, "scheme": 0, "slash": 0, "missing": 0}
    out_rows = []
    for raw in ta:
        canon = urlnorm.normalize(raw)
        match = "missing"
        if canon in done:
            match = "strict"
        elif canon:
            for why, alt in variants(canon):
                if alt in done:
                    match = why
                    break
        counts[match] += 1
        out_rows.append({"ta_url": raw, "canon": canon or "", "match": match,
                         "hit": "1" if match != "missing" else "0"})

    hit = len(ta) - counts["missing"]
    print(f"总数 {len(ta)}；严格 {counts['strict']}；scheme {counts['scheme']}；"
          f"slash {counts['slash']}；宽松合计 {hit}/{len(ta)} = {100*hit/len(ta):.2f}%；"
          f"缺 {counts['missing']}")
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["ta_url", "canon", "match", "hit"])
            writer.writeheader()
            writer.writerows(out_rows)
        print(f"明细：{out}")
    return 0 if counts["missing"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
