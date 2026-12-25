#!/usr/bin/env python3
"""H5c constructed checks for bare ranges, bounds, recency and title years."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h5c" / "h5c_unit.json"
INTENT_KEYS = {"type", "years", "ranges", "is_range", "canonical_year",
               "upper", "lower", "recency"}


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h5c_unit", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h5c_unit"] = module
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
            "intent": intent, "factors": factors,
            "future_guard": bool(meta.get("future_guard")),
            "changed": bool(meta.get("changed")),
            "pass": bool(meta.get("future_guard")) and
                    meta.get("changed") is False,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"upper-2018": 2018, "upper-2022": 2022}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2020年以前")
        factors, _meta = server.time_doc_info(
            intent, [("upper-2018", "2018年规定"),
                     ("upper-2022", "2022年规定")], None)
        required.append({
            "case": "2020年以前→historical_upper",
            "intent": intent, "factors": factors,
            "pass": intent["type"] == "historical_upper" and
                    "upper-2018" not in factors and
                    factors.get("upper-2022") == 0.8,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"recency-2018": 2018, "recency-2015": 2015,
                               "recency-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2018年最新修订")
        factors, _meta = server.time_doc_info(
            intent, [("recency-2018", "2018年修订"),
                     ("recency-2015", "2015年旧闻"),
                     ("recency-2024", "2024年新规")], None)
        required.append({
            "case": "2018年最新修订→recency保护",
            "intent": intent, "factors": factors,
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
            "pass": intent["type"] == "explicit" and
                    intent["years"] == [1999] and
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
            "pass": intent["type"] == "explicit" and
                    intent["canonical_year"] == 2026,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"recent-2026": 2026, "recent-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2026年最新")
        factors, _meta = server.time_doc_info(
            intent, [("recent-2026", "2026年新规"),
                     ("recent-2024", "2024年通知")], None)
        required.append({
            "case": "2026年最新→explicit+recency",
            "intent": intent, "factors": factors,
            "pass": intent["type"] == "explicit" and intent["recency"] and
                    "recent-2026" not in factors,
        })

        intent = server.parse_time_intent("今年报到之前需要准备什么")
        required.append({
            "case": "今年报到之前→current",
            "intent": intent,
            "pass": intent["type"] == "current" and intent["recency"],
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields(None) for sha1 in sha1s}
        intent = server.parse_time_intent("2027-2028学年校历")
        factors, meta = server.time_doc_info(
            intent, [("range-title", "2026—2027学年校历"),
                     ("end-only", "2028年校历")], None)
        required.append({
            "case": "2027-2028学年→future_guard",
            "intent": intent, "factors": factors,
            "future_guard": bool(meta.get("future_guard")),
            "pass": bool(meta.get("future_guard")) and not factors,
        })

        intent = server.parse_time_intent("2020-2023年选课")
        required.append({
            "case": "2020-2023年选课→年份补全",
            "intent": intent,
            "pass": intent["type"] == "explicit" and
                    intent["years"] == [2020, 2021, 2022, 2023],
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"window-title": 2019, "recency-trigger": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2018年最新修订")
        factors, _meta = server.time_doc_info(
            intent, [("window-title", "2018年修订"),
                     ("recency-trigger", "2024年新规")], None)
        required.append({
            "case": "2018标题+2019发布→不降权",
            "intent": intent, "factors": factors,
            "pass": "window-title" not in factors,
        })

        intent = server.parse_time_intent("2020年以前和2023年以后")
        required.append({
            "case": "前后两段→两段都记录",
            "intent": intent,
            "pass": intent["upper"] == 2020 and intent["lower"] == 2023,
        })

        intent = server.parse_time_intent("去年以前")
        required.append({
            "case": "去年以前→historical_upper 2025",
            "intent": intent,
            "pass": intent["type"] == "historical_upper" and
                    intent["upper"] == 2025 and not intent["recency"],
        })
    finally:
        server.page_class_many = original_page_class_many
        server.date_fields_many = original_date_fields_many

    title_cases = []
    for title, expected in [("1901", []), ("1998", []), ("1998年", [1998]),
                            ("2035", [2035]), ("2036", []),
                            ("20240元", []), ("联系电话62512023", [])]:
        got = sorted(server.title_year_info(title)["years"])
        title_cases.append({"title": title, "expected": expected, "got": got,
                            "pass": got == expected})

    key_samples = ["2027年校历", "2020年以前", "2020年以后", "去年以前",
                   "今年报到之前", "历年通知", "普通查询"]
    key_checks = []
    for query in key_samples:
        keys = set(server.parse_time_intent(query))
        key_checks.append({"query": query, "keys": sorted(keys),
                           "pass": keys == INTENT_KEYS})

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_version": server.VERSION,
        "required": required,
        "title_boundary_checks": title_cases,
        "intent_key_checks": key_checks,
        "pass": (len(required) == 13 and
                 all(item["pass"] for item in required) and
                 all(item["pass"] for item in title_cases) and
                 all(item["pass"] for item in key_checks)),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"pass": payload["pass"], "required": len(required),
                      "failed": [item["case"] for item in required
                                 if not item["pass"]],
                      "title_failed": [item["title"] for item in title_cases
                                       if not item["pass"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
