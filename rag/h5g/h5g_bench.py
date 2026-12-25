#!/usr/bin/env python3
"""Benchmark /search: 20 queries x 30 measured rounds after 3 warmups each."""

import argparse
import json
import math
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
BASELINE = Path.home() / "search3_work" / "rag" / "app" / "d0_baseline_top10.json"
TIME_CASES = PROJECT / "rag" / "h2" / "h2_time_cases.json"
OUT = PROJECT / "rag" / "h5g" / "h5g_bench.json"


def percentile(values, fraction):
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def query_rows():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    cases = json.loads(TIME_CASES.read_text(encoding="utf-8"))["cases"]
    rows = [(qid, item["query"]) for qid, item in baseline.items()]
    rows += [(f"time-{case['case']}", case["query"]) for case in cases]
    return rows


def one(port, query, top=10):
    url = (f"http://127.0.0.1:{port}/search?q={quote(query)}&top={top}")
    started = time.perf_counter()
    with urlopen(url, timeout=30) as response:
        body = response.read()
        status = response.status
    elapsed = (time.perf_counter() - started) * 1000
    payload = json.loads(body)
    return elapsed, status, payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--rounds", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args()
    rows = query_rows()
    per_query, all_values, errors = [], [], []
    for qid, query in rows:
        for _ in range(args.warmup):
            one(args.port, query)
        samples, server_ms, last_n = [], [], None
        for _ in range(args.rounds):
            elapsed, status, payload = one(args.port, query)
            if status != 200:
                errors.append({"qid": qid, "status": status})
                break
            samples.append(elapsed)
            server_ms.append(float(payload.get("took_ms") or 0.0))
            last_n = len(payload.get("results") or [])
        if len(samples) != args.rounds:
            continue
        all_values.extend(samples)
        per_query.append({
            "qid": qid,
            "query": query,
            "n": len(samples),
            "results": last_n,
            "p50_ms": round(percentile(samples, 0.50), 2),
            "p95_ms": round(percentile(samples, 0.95), 2),
            "max_ms": round(max(samples), 2),
            "server_p50_ms": round(percentile(server_ms, 0.50), 2),
            "server_p95_ms": round(percentile(server_ms, 0.95), 2),
            "over_500": sum(1 for value in samples if value >= 500.0),
        })
    overall = {
        "n": len(all_values),
        "p50_ms": round(percentile(all_values, 0.50), 2),
        "p95_ms": round(percentile(all_values, 0.95), 2),
        "mean_ms": round(statistics.fmean(all_values), 2),
        "max_ms": round(max(all_values), 2),
        "over_500": sum(1 for value in all_values if value >= 500.0),
    }
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "queries": len(rows),
        "rounds": args.rounds,
        "warmup": args.warmup,
        "overall": overall,
        "per_query": per_query,
        "errors": errors,
        "pass": len(per_query) == len(rows) and not errors and overall["p95_ms"] < 500.0,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, out)
    print(json.dumps({"pass": payload["pass"], "overall": overall,
                      "slowest": max(per_query, key=lambda item: item["p95_ms"])},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
