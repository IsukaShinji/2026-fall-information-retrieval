#!/usr/bin/env python3
"""H2b /search latency benchmark (30 rounds per query, p50/p95)."""

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
BASELINE = Path.home() / "search3_work" / "rag" / "app" / "d0_baseline_top10.json"
TIME_CASES = PROJECT / "rag" / "h2" / "h2_time_cases.json"
OUT = PROJECT / "rag" / "h2b" / "h2b_bench.json"
BASE = "http://127.0.0.1:8765"
ROUNDS = 30
WARMUP = 3


def get_json(path, params, timeout=60):
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with opener.open(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def percentile(values, fraction):
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return round(ordered[lower] + (ordered[upper] - ordered[lower])
                 * (position - lower), 2)


def run_query(group, qid, query):
    for _ in range(WARMUP):
        get_json("/search", {"q": query, "top": 10})
    samples = []
    for _ in range(ROUNDS):
        body = get_json("/search", {"q": query, "top": 10})
        samples.append(float(body.get("took_ms", 0.0)))
    return {"group": group, "qid": qid, "query": query, "n": len(samples),
            "p50": percentile(samples, 0.50), "p95": percentile(samples, 0.95),
            "max": round(max(samples), 2),
            "samples": [round(value, 2) for value in samples]}


def main():
    baseline = json.load(open(BASELINE, encoding="utf-8"))
    cases = json.load(open(TIME_CASES, encoding="utf-8"))["cases"]
    queries = [("f0", qid, item["query"]) for qid, item in baseline.items()]
    queries += [(f"time-{case['case']}", case["query"], case["query"])
                for case in cases]
    rows = []
    for group, qid, query in queries:
        row = run_query(group, qid, query)
        rows.append(row)
        print(f"{group} {row['p50']:7.1f} {row['p95']:7.1f} {row['max']:7.1f}",
              flush=True)
    raw = [value for row in rows for value in row["samples"]]
    query_p95s = [row["p95"] for row in rows]
    f0 = [row for row in rows if row["group"] == "f0"]
    timed = [row for row in rows if row["group"].startswith("time-")]
    f0_raw = [value for row in f0 for value in row["samples"]]
    timed_raw = [value for row in timed for value in row["samples"]]
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "base_url": BASE, "rounds": ROUNDS, "warmup": WARMUP,
        "overall": {"n": len(raw), "p50": percentile(raw, 0.50),
                    "p95": percentile(raw, 0.95), "max": round(max(raw), 2)},
        "f0": {"n": len(f0_raw), "p50": percentile(f0_raw, 0.50),
               "p95": percentile(f0_raw, 0.95), "max": round(max(f0_raw), 2)},
        "time": {"n": len(timed_raw), "p50": percentile(timed_raw, 0.50),
                 "p95": percentile(timed_raw, 0.95), "max": round(max(timed_raw), 2)},
        "p95_of_query_p95s": percentile(query_p95s, 0.95),
        "queries": rows,
        "gate_p95_lt_500": percentile(raw, 0.95) < 500.0,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    tmp.replace(OUT)
    print(json.dumps({key: payload[key] for key in
                      ("overall", "f0", "time", "p95_of_query_p95s",
                       "gate_p95_lt_500")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
