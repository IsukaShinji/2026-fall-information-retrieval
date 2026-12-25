#!/usr/bin/env python3
"""Verify H5a keeps four non-time queries byte-for-byte aligned with F0."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
BASELINE = PROJECT / "rag" / "d0" / "d0_baseline_top10.json"
OUT = PROJECT / "rag" / "h5a" / "h5a_f0_check.json"
DEV_EVAL = PROJECT / "rag" / "h5a" / "h5a_dev_eval.json"
QIDS = ("dev-001", "dev-006", "dev-008", "dev-024")


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h5a_f0", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h5a_f0"] = module
    spec.loader.exec_module(module)
    return module


def current_results(server, query, top=10):
    connection = server.open_db()
    try:
        _original, _used, expression, _semantics, _hits = server.fast_query(
            connection, query)
        rows = server.Q.search(connection, expression, top, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
    finally:
        connection.close()
    results, seen = [], set()
    for row in rows:
        if row[0] in seen:
            continue
        seen.add(row[0])
        results.append({"rank": len(results) + 1, "sha1": row[0],
                        "score": round(-float(row[7]), 6)})
        if len(results) >= top:
            break
    return results


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def main():
    server = load_server()
    with open(BASELINE, encoding="utf-8") as handle:
        baseline = json.load(handle)
    checks = []
    for qid in QIDS:
        query = baseline[qid]["query"]
        got = current_results(server, query)
        expected = [{"rank": item["rank"], "sha1": item["sha1"],
                     "score": item["score"]}
                    for item in baseline[qid]["results"][:10]]
        checks.append({
            "qid": qid,
            "query": query,
            "time_intent": server.parse_time_intent(query)["type"],
            "got": got,
            "expected": expected,
            "identical": got == expected,
        })
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_version": server.VERSION,
        "checks": checks,
        "pass": all(item["identical"] for item in checks),
    }
    atomic_json(OUT, payload)
    with open(DEV_EVAL, encoding="utf-8") as handle:
        dev = json.load(handle)
    dev["f0_checks"] = checks
    dev["f0_identical"] = payload["pass"]
    atomic_json(DEV_EVAL, dev)
    print(json.dumps({"pass": payload["pass"],
                      "identical": [item["qid"] for item in checks
                                    if item["identical"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
