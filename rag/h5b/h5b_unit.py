#!/usr/bin/env python3
"""H5b constructed checks for year ranges, bounds and recency protection."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h5b" / "h5b_unit.json"


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h5b_unit", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h5b_unit"] = module
    spec.loader.exec_module(module)
    return module


def date_fields(year):
    return {"pub_date": f"{year}-01-01" if year else None,
            "date_source": "unit" if year else None,
            "date_confidence": "high" if year else None,
            "validity": "valid" if year else "none"}


def main():
    server = load_server()
    required = []

    original_page_class_many = server.page_class_many
    original_date_fields_many = server.date_fields_many
    try:
        server.page_class_many = lambda sha1s, _pconn: {
            sha1: "content_page" for sha1 in sha1s}

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields(None) for sha1 in sha1s}
        intent = server.parse_time_intent("2027年秋季学期校历")
        factors, meta = server.time_doc_info(
            intent, [("future-range", "2026—2027学年校历"),
                     ("future-nosuffix", "2026-2027秋季学期")], None)
        required.append({
            "case": "2027校历→future_guard",
            "intent": intent,
            "future_guard": bool(meta.get("future_guard")),
            "changed": bool(meta.get("changed")),
            "factors": factors,
            "pass": bool(meta.get("future_guard")) and meta.get("changed") is False,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"upper-2018": 2018, "upper-2022": 2022}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2020年以前")
        factors, meta = server.time_doc_info(
            intent, [("upper-2018", "2018年规定"),
                     ("upper-2022", "2022年规定")], None)
        required.append({
            "case": "2020年以前→historical_upper",
            "intent": intent,
            "factors": factors,
            "pass": intent["type"] == "historical_upper" and
                    "upper-2018" not in factors and factors.get("upper-2022") == 0.8,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"recency-2018": 2018, "recency-2015": 2015,
                               "recency-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2018年最新修订")
        factors, meta = server.time_doc_info(
            intent, [("recency-2018", "2018年修订"),
                     ("recency-2015", "2015年旧闻"),
                     ("recency-2024", "2024年新规")], None)
        required.append({
            "case": "2018年最新修订→recency保护",
            "intent": intent,
            "factors": factors,
            "pass": intent["type"] == "explicit" and intent["recency"] and
                    "recency-2018" not in factors,
        })

        intent = server.parse_time_intent("1999年规定")
        title_info = server.title_year_info("1999年规定")
        required.append({
            "case": "1999年规定→标题命中",
            "intent": intent,
            "title_info": {"years": sorted(title_info["years"]),
                           "ranges": title_info["ranges"]},
            "pass": intent["type"] == "explicit" and intent["years"] == [1999] and
                    server.title_matches(intent, title_info),
        })

        intent = server.parse_time_intent("2020-2023年度校历")
        required.append({
            "case": "2020-2023年度→年份补全",
            "intent": intent,
            "pass": intent["type"] == "explicit" and
                    intent["years"] == [2020, 2021, 2022, 2023],
        })

        intent = server.parse_time_intent("2026—2027学年校历")
        required.append({
            "case": "2026—2027学年→规范名2026",
            "intent": intent,
            "pass": intent["type"] == "explicit" and intent["canonical_year"] == 2026,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"recent-2026": 2026, "recent-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2026年最新")
        factors, meta = server.time_doc_info(
            intent, [("recent-2026", "2026年新规"),
                     ("recent-2024", "2024年通知")], None)
        required.append({
            "case": "2026年最新→explicit+recency",
            "intent": intent,
            "factors": factors,
            "pass": intent["type"] == "explicit" and intent["recency"] and
                    "recent-2026" not in factors,
        })

        intent = server.parse_time_intent("今年报到之前需要准备什么")
        required.append({
            "case": "今年报到之前→current",
            "intent": intent,
            "pass": intent["type"] == "current" and intent["recency"],
        })
    finally:
        server.page_class_many = original_page_class_many
        server.date_fields_many = original_date_fields_many

    supporting = {
        "since": server.parse_time_intent("2020年以后"),
        "range_over_five": server.parse_time_intent("2020-2099年度"),
        "title_range_single_2027": {
            key: sorted(value) if isinstance(value, set) else value
            for key, value in server.title_year_info("2026—2027学年校历").items()},
    }
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_version": server.VERSION,
        "required": required,
        "supporting": supporting,
        "pass": len(required) == 8 and all(item["pass"] for item in required),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"pass": payload["pass"], "required": len(required),
                      "failed": [item["case"] for item in required
                                 if not item["pass"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
