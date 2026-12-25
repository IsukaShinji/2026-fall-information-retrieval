#!/usr/bin/env python3
"""Capture H5f /ask top-50 and verify the H5g fast path against it."""

import argparse
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
BASELINE = PROJECT / "rag" / "h5g" / "h5g_top50_h5f.json"
CHECK = PROJECT / "rag" / "h5g" / "h5g_top50_check.json"
QUERY_BASELINE = Path.home() / "search3_work" / "rag" / "app" / "d0_baseline_top10.json"
TIME_CASES = PROJECT / "rag" / "h2" / "h2_time_cases.json"


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h5g_top50", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h5g_top50"] = module
    spec.loader.exec_module(module)
    return module


def queries():
    baseline = json.loads(QUERY_BASELINE.read_text(encoding="utf-8"))
    cases = json.loads(TIME_CASES.read_text(encoding="utf-8"))["cases"]
    rows = [(qid, item["query"]) for qid, item in baseline.items()]
    rows += [(f"time-{case['case']}", case["query"]) for case in cases]
    return rows


def old_ask_top50(server, query):
    connection = server.open_db()
    try:
        _used, expression, _semantics, _hits = server.E.build_query(connection, query)
        return [row[0] for row in server.E.search(connection, expression, 50)]
    finally:
        connection.close()


def new_ask_top50(server, query):
    connection = server.open_db()
    try:
        _original, _used, expression, _semantics, _hits = server.fast_query(
            connection, query)
        rows = server.Q.search(connection, expression, server.TIME_CANDIDATES, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
        return [row[0] for row in rows[:50]]
    finally:
        connection.close()


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("capture", "verify"), required=True)
    args = parser.parse_args()
    server = load_server()
    rows = queries()
    if args.mode == "capture":
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_version": server.VERSION,
            "query_count": len(rows),
            "cases": [{"qid": qid, "query": query,
                       "top50": old_ask_top50(server, query)}
                      for qid, query in rows],
        }
        atomic_json(BASELINE, payload)
        print(json.dumps({"captured": len(rows), "version": server.VERSION},
                         ensure_ascii=False))
        return
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    expected = {item["qid"]: item for item in baseline["cases"]}
    checks = []
    for qid, query in rows:
        got = new_ask_top50(server, query)
        want = expected[qid]["top50"]
        first_diff = next((index for index, (left, right) in enumerate(zip(want, got))
                           if left != right), None)
        checks.append({
            "qid": qid,
            "query": query,
            "n_expected": len(want),
            "n_got": len(got),
            "first_diff": first_diff,
            "identical": want == got,
        })
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_version": server.VERSION,
        "baseline_version": baseline["source_version"],
        "query_count": len(checks),
        "failed": [item for item in checks if not item["identical"]],
        "pass": all(item["identical"] for item in checks),
        "checks": checks,
    }
    atomic_json(CHECK, payload)
    print(json.dumps({"pass": payload["pass"], "queries": len(checks),
                      "failed": [item["qid"] for item in payload["failed"]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
