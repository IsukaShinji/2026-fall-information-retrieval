#!/usr/bin/env python3
"""Synthetic checks for H5g diagnostic clearing and positive-BM25 handling."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h5g" / "h5g_diag_check.json"


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h5g_diag", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h5g_diag"] = module
    spec.loader.exec_module(module)
    return module


def row(sha1, bm25, final):
    return (sha1, "u", "t", 1.0, 100, 0, bm25, final)


def main():
    server = load_server()
    intent = server.make_time_intent("explicit", [2026])
    original = server.time_doc_info
    checks = []
    try:
        rows = [row(f"s{i}", -10.0, -10.0 - i) for i in range(6)]
        server.time_doc_info = lambda *_args, **_kwargs: (
            {"s5": 0.8}, {"type": "explicit", "downweighted": 1, "changed": True})
        _rows, changed, diagnostic = server.rerank_search_docs(
            rows, [], "2026", object(), intent, visible=5)
        checks.append({
            "check": "visible_early_exit_clears_downweighted",
            "pass": (changed is False and diagnostic["downweighted"] == 0 and
                     diagnostic.get("visible_in_window") is True),
            "changed": changed,
            "downweighted": diagnostic.get("downweighted"),
            "visible_in_window": diagnostic.get("visible_in_window"),
        })

        rows = [row("a", 1.0, 1.0), row("b", -1.0, -1.0),
                row("c", -2.0, -2.0)]
        server.time_doc_info = lambda *_args, **_kwargs: (
            {"a": 0.8, "b": 0.8},
            {"type": "explicit", "downweighted": 2, "changed": True})
        adjusted, _changed, _diagnostic = server.rerank_search_docs(
            rows, [], "2026", object(), intent, visible=10)
        scores = {item[0]: item[7] for item in adjusted}
        checks.append({
            "check": "positive_bm25_uses_division",
            "pass": abs(scores["a"] - 1.25) < 1e-9 and abs(scores["b"] + 0.8) < 1e-9,
            "scores": scores,
        })
    finally:
        server.time_doc_info = original
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_version": server.VERSION,
        "checks": checks,
        "pass": all(item["pass"] for item in checks),
    }
    tmp = OUT.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"pass": payload["pass"], "checks": len(checks)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
