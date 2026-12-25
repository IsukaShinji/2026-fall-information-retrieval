#!/usr/bin/env python3
"""Run six H5f end-to-end /ask cases against a live server."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
RUNNER = PROJECT / "rag" / "h4" / "h4_run.py"
OUT = PROJECT / "rag" / "h13" / "h13_ask6.json"
CASES = [
    ("dev-001", "中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？"),
    ("dev-003", "中国人民大学高瓴人工智能学院2022年优秀大学生夏令营的申请条件是什么？"),
    ("dev-018", "以同等学力申请硕士学位，课程考试有什么要求？"),
    ("dev-019", "2030年中国人民大学本科招生简章什么时候发布？"),
    ("case1", "中国人民大学2023年接收推免生的报名方式是什么？"),
    ("case6", "2027年秋季学期校历什么时候发布？"),
]


def load_runner():
    spec = importlib.util.spec_from_file_location("h5f_h4_runner", RUNNER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["h5f_h4_runner"] = module
    spec.loader.exec_module(module)
    return module


def compact(result):
    citations = result.get("citation_details") or []
    answer = result.get("answer") or ""
    future_query_answered = (
        result.get("status") == "answered" and "2026" in answer and
        any((item.get("pub_date") or "").startswith("2026") for item in citations))
    return {
        "qid": result["qid"],
        "query": result["query"],
        "http_status": result["http_status"],
        "client_error": result["client_error"],
        "status": result["status"],
        "reason": result["reason"],
        "citations": result["citations"],
        "pub_dates": result["pub_dates"],
        "top5_years": result["top5_years"],
        "citation_details": citations,
        "claims": result["claims"],
        "generation_ms": result["generation_ms"],
        "judge_ms": result["judge_ms"],
        "total_ms": result["total_ms"],
        "time_intent": result["time_intent"],
        "time_changed": result["time_changed"],
        "time_reordered": result["time_reordered"],
        "time_meta": result["time_meta"],
        "future_query_answered": future_query_answered,
    }


def main():
    runner = load_runner()
    rows = []
    for qid, query in CASES:
        result = runner.run_query(query, qid=qid, base_url="http://127.0.0.1:8765",
                                  timeout=180.0)
        row = compact(result)
        rows.append(row)
        print(json.dumps({"qid": qid, "status": row["status"],
                          "citations": row["citations"],
                          "future_query_answered": row["future_query_answered"]},
                         ensure_ascii=False), flush=True)
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cases": rows,
        "all_terminal": all(row["status"] in (
            "answered", "refused", "degraded") for row in rows),
        "case6_ok": (next(row for row in rows if row["qid"] == "case6")["status"]
                     == "refused" or
                     not next(row for row in rows if row["qid"] == "case6")[
                         "future_query_answered"]),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"all_terminal": payload["all_terminal"],
                      "case6_ok": payload["case6_ok"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
