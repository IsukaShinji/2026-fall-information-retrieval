#!/usr/bin/env python3
"""H5f constructed checks for title-hit and disjoint-boundary guards."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h5f" / "h5f_unit.json"
INTENT_KEYS = {"type", "years", "ranges", "is_range", "canonical_year",
               "upper", "lower", "recency"}


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h5f_unit", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h5f_unit"] = module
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
            intent, [("future-range", "2026—2027学年校历")], None)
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
            intent, [("range-title", "2026—2027学年校历")], None)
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

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields(2019) for sha1 in sha1s}
        intent = server.parse_time_intent("2020-2023年度校历")
        title_info = server.title_year_info("2021年校历")
        factors, _meta = server.time_doc_info(
            intent, [("range-query-title", "2021年校历")], None)
        required.append({
            "case": "2020-2023年度→命中标题2021",
            "intent": intent, "title_info": {
                "years": sorted(title_info["years"]),
                "ranges": title_info["ranges"]},
            "factors": factors,
            "pass": server.title_matches(intent, title_info) and
                    "range-query-title" not in factors,
        })

        intent = server.parse_time_intent("2027年校历")
        title_info = server.title_year_info("2026—2027学年校历")
        required.append({
            "case": "2027年→不命中2026—2027学年",
            "intent": intent,
            "title_info": {"years": sorted(title_info["years"]),
                           "ranges": title_info["ranges"]},
            "pass": not server.title_matches(intent, title_info),
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"both-2018": 2018, "both-2021": 2021,
                               "both-2022": 2022, "both-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2020年以前和2023年以后")
        factors, meta = server.time_doc_info(
            intent, [("both-2018", "2018年通知"),
                     ("both-2021", "2021年通知"),
                     ("both-2022", "2022年通知"),
                     ("both-2024", "2024年通知")], None)
        required.append({
            "case": "上下界联合→仅区间内降权",
            "intent": intent, "factors": factors,
            "changed": meta.get("changed"),
            "pass": set(factors) == {"both-2021", "both-2022"},
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"since-old": 2015, "since-new": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2020年以后最新")
        factors, meta = server.time_doc_info(
            intent, [("since-old", "2015年通知"),
                     ("since-new", "2024年通知")], None)
        required.append({
            "case": "2020年以后最新→since+recency",
            "intent": intent, "factors": factors,
            "has_recent": bool(meta.get("has_recent")),
            "pass": intent["type"] == "since" and intent["lower"] == 2020 and
                    intent["recency"] and bool(meta.get("has_recent")) and
                    factors.get("since-old") == 0.8 and
                    "since-new" not in factors,
        })

        intent = server.parse_time_intent("奖学金2000-2025元")
        factors, meta = server.time_doc_info(
            intent, [("money-guard", "2024年奖学金通知")], None)
        range_guards = []
        for query in ("奖学金2000-2025元", "2010-2015名", "文件2020-2021号"):
            parsed = server.parse_time_intent(query)
            range_guards.append({"query": query, "intent": parsed,
                                 "pass": parsed["type"] == "none" and
                                         not parsed["years"]})
        required.append({
            "case": "金额/名次/编号→不触发重排",
            "intent": intent, "factors": factors,
            "range_guards": range_guards,
            "pass": intent["type"] == "none" and not factors and
                    not meta.get("changed") and
                    all(item["pass"] for item in range_guards),
        })

        intent = server.parse_time_intent("今年以前")
        required.append({
            "case": "今年以前→current",
            "intent": intent,
            "pass": intent["type"] == "current" and intent["recency"],
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"closed-2019": 2019, "closed-2020": 2020,
                               "closed-2023": 2023, "closed-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2020年以后至2023年以前")
        factors, _meta = server.time_doc_info(
            intent, [("closed-2019", "2019年通知"),
                     ("closed-2020", "2020年通知"),
                     ("closed-2023", "2023年通知"),
                     ("closed-2024", "2024年通知")], None)
        required.append({
            "case": "2020至2023交集→只降区间外",
            "intent": intent, "factors": factors,
            "pass": intent["upper"] == 2023 and intent["lower"] == 2020 and
                    set(factors) == {"closed-2019", "closed-2024"},
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields(2025) for sha1 in sha1s}
        intent = server.parse_time_intent("2026届推免")
        title_info = server.title_year_info("2026届推免通知")
        factors, _meta = server.time_doc_info(
            intent, [("cohort-title", "2026届推免通知")], None)
        required.append({
            "case": "2026届→标题命中",
            "intent": intent,
            "title_info": {"years": sorted(title_info["years"]),
                           "ranges": title_info["ranges"]},
            "factors": factors,
            "pass": intent["years"] == [2026] and
                    sorted(title_info["years"]) == [2026] and
                    server.title_matches(intent, title_info) and
                    "cohort-title" not in factors,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"since-2019": 2019, "since-2017": 2017,
                               "since-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2018年以后最新")
        factors, meta = server.time_doc_info(
            intent, [("since-2019", "2019年通知"),
                     ("since-2017", "2017年通知"),
                     ("since-2024", "2024年通知")], None)
        required.append({
            "case": "2018年以后最新→2019不降",
            "intent": intent, "factors": factors,
            "has_recent": bool(meta.get("has_recent")),
            "pass": intent["type"] == "since" and intent["lower"] == 2018 and
                    intent["recency"] and "since-2019" not in factors and
                    factors.get("since-2017") == 0.8,
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"explicit-2022": 2022, "before-title-2022": 2014,
                               "outside-2018": 2018}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2015年以前2022年的变化")
        factors, _meta = server.time_doc_info(
            intent, [("explicit-2022", "2022年变化"),
                     ("before-title-2022", "2022年变化"),
                     ("outside-2018", "2018年通知")], None)
        required.append({
            "case": "upper与window无交集→跳过边界二次降权",
            "intent": intent, "factors": factors,
            "pass": intent["type"] == "explicit" and
                    intent["years"] == [2022] and intent["upper"] == 2015 and
                    "explicit-2022" not in factors and
                    "before-title-2022" not in factors and
                    factors.get("outside-2018") == 0.8,
        })

        intent = server.parse_time_intent("2020年—2023年选课")
        title_info = server.title_year_info("2020年—2023年校历")
        required.append({
            "case": "2020年—2023年→四年区间",
            "intent": intent,
            "title_ranges": title_info["ranges"],
            "pass": intent["type"] == "explicit" and intent["is_range"] and
                    intent["ranges"] == [(2020, 2023)] and
                    intent["years"] == [2020, 2021, 2022, 2023] and
                    title_info["ranges"] == [(2020, 2023)],
        })

        server.date_fields_many = lambda sha1s: {
            sha1: date_fields({"title-2021-pub-2023": 2023,
                               "outside-2024": 2024}[sha1])
            for sha1 in sha1s}
        intent = server.parse_time_intent("2022年以前2021年的变化")
        factors, _meta = server.time_doc_info(
            intent, [("title-2021-pub-2023", "2021年变化"),
                     ("outside-2024", "2024年通知")], None)
        required.append({
            "case": "标题2021+发布2023→不被边界二次降权",
            "intent": intent, "factors": factors,
            "pass": intent["type"] == "explicit" and
                    intent["years"] == [2021] and intent["upper"] == 2022 and
                    "title-2021-pub-2023" not in factors and
                    factors.get("outside-2024") == 0.8,
        })
    finally:
        server.page_class_many = original_page_class_many
        server.date_fields_many = original_date_fields_many

    title_cases = []
    for title, expected in [("1901", []), ("1998", []), ("1998年", [1998]),
                            ("2035", [2035]), ("2036", []),
                            ("20240元", []), ("联系电话62512023", []),
                            ("2024元", []), ("2010室", []), ("2025号", []),
                            ("2026届", [2026]), ("2021年通知", [2021])]:
        got = sorted(server.title_year_info(title)["years"])
        title_cases.append({"title": title, "expected": expected, "got": got,
                            "pass": got == expected})

    range_checks = []
    for query, expected in [
            ("2020-2023秋季学期", [2020, 2021, 2022, 2023]),
            ("2020-2023第一学期", [2020, 2021, 2022, 2023]),
            ("2020-2023年度", [2020, 2021, 2022, 2023]),
            ("2020-2023", []),
            ("奖学金2000-2025元", []),
            ("2010-2015名", []),
            ("文件2020-2021号", [])]:
        parsed = server.parse_time_intent(query)
        range_checks.append({"query": query, "expected": expected,
                             "years": parsed["years"],
                             "pass": parsed["years"] == expected})

    key_samples = ["2027年校历", "2020年以前", "2020年以后", "去年以前",
                   "今年报到之前", "今年以前", "历年通知", "普通查询"]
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
        "range_boundary_checks": range_checks,
        "intent_key_checks": key_checks,
        "pass": (len(required) == 25 and
                 all(item["pass"] for item in required) and
                 all(item["pass"] for item in title_cases) and
                 all(item["pass"] for item in range_checks) and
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
                                       if not item["pass"]],
                      "range_failed": [item["query"] for item in range_checks
                                       if not item["pass"]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
