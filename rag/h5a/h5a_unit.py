#!/usr/bin/env python3
"""H5a constructed checks for time parsing, title years, page class and guards."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h5a" / "h5a_unit.json"


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h5a_unit", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h5a_unit"] = module
    spec.loader.exec_module(module)
    return module


class FakeParaConn:
    def __init__(self, row):
        self.row = row

    def execute(self, *_args, **_kwargs):
        return self

    def fetchone(self):
        return self.row


def field(pub_date, validity="valid"):
    return {"pub_date": pub_date, "date_source": "unit",
            "date_confidence": "high", "validity": validity}


def main():
    srv = load_server()
    query_cases = [
        ("今年报到之前需要准备什么", "current", []),
        ("最新规定以前怎么执行", "current", []),
        ("2026届推免", "explicit", [2026]),
        ("2025-2026年度校历", "explicit", [2025, 2026]),
        ("1999年规定", "explicit", [1999]),
    ]
    cases = []
    for query, expected_type, expected_years in query_cases:
        got = srv.parse_time_intent(query)
        cases.append({"query": query, "expected_type": expected_type,
                      "expected_years": expected_years, "got": got,
                      "pass": got["type"] == expected_type and
                              got["years"] == expected_years})

    title_checks = []
    for title, expected in [
        ("联系电话62512023", []),
        ("2023年推免通知", [2023]),
        ("2026届招聘", [2026]),
        ("编号202301", []),
        ("金额20240元", []),
        ("2025-2026年度校历", [2025, 2026]),
    ]:
        got = sorted(srv.title_years(title))
        title_checks.append({"title": title, "expected": expected,
                             "got": got, "pass": got == expected})

    page_class_checks = []
    for index, (row, expected) in enumerate([
            ((1, 900), "content_page"),
            ((1, 500), "list_page"),
            ((2, 500), "content_page"),
            ((5, 499), "list_page")]):
        sha1 = f"h5a-page-{index}"
        got = srv.page_class(sha1, FakeParaConn(row))
        page_class_checks.append({"sha1": sha1, "row": row,
                                  "expected": expected, "got": got,
                                  "pass": got == expected})

    original_page_class_many = srv.page_class_many
    original_date_fields_many = srv.date_fields_many
    try:
        srv.page_class_many = lambda sha1s, _pconn: {
            sha1: "content_page" for sha1 in sha1s}
        future_docs = [("future-title", "2027年校历"), ("future-old", "旧通知")]
        srv.date_fields_many = lambda _sha1s: {
            "future-title": field(None), "future-old": field("2018-01-01")}
        future_factors, future_meta = srv.time_doc_info(
            {"type": "explicit", "years": [2027], "recency": False},
            future_docs, None)
        future_check = {
            "title_hit_not_downweighted": "future-title" not in future_factors,
            "old_non_title_downweighted": future_factors.get("future-old") == 0.8,
            "title_matched": future_meta.get("title_matched"),
            "pass": ("future-title" not in future_factors and
                     future_factors.get("future-old") == 0.8),
        }

        srv.date_fields_many = lambda sha1s: {
            sha1: field(None) for sha1 in sha1s}
        no_hit_factors, no_hit_meta = srv.time_doc_info(
            {"type": "explicit", "years": [2027], "recency": False},
            [("no-hit", "2026年校历")], None)
        no_hit_check = {
            "factors_empty": no_hit_factors == {},
            "future_guard": bool(no_hit_meta.get("future_guard")),
            "pass": no_hit_factors == {} and bool(no_hit_meta.get("future_guard")),
        }

        date_checks = []
        for value, expected_eligible in [(None, 0), ("20x6-01-01", 0),
                                         (20260101, 0), ("2026-09-30", 1)]:
            srv.date_fields_many = lambda _sha1s, value=value: {
                "date-case": field(value)}
            _factors, meta = srv.time_doc_info(
                {"type": "explicit", "years": [2023], "recency": False},
                [("date-case", "通知")], None)
            got_eligible = meta.get("eligible")
            date_checks.append({"pub_date": value, "eligible": got_eligible,
                                "expected_eligible": expected_eligible,
                                "pass": got_eligible == expected_eligible})
    finally:
        srv.page_class_many = original_page_class_many
        srv.date_fields_many = original_date_fields_many

    required_cases = cases + [title_checks[0]]
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_version": srv.VERSION,
        "cases": cases,
        "required_6": required_cases,
        "title_checks": title_checks,
        "page_class_checks": page_class_checks,
        "future_guard_checks": [future_check, no_hit_check],
        "date_defense_checks": date_checks,
        "pass": (all(item["pass"] for item in cases) and
                 all(item["pass"] for item in title_checks) and
                 all(item["pass"] for item in page_class_checks) and
                 future_check["pass"] and no_hit_check["pass"] and
                 all(item["pass"] for item in date_checks)),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({"pass": payload["pass"], "required_6": len(required_cases),
                      "cases": len(cases), "titles": len(title_checks),
                      "page_class": len(page_class_checks),
                      "date": len(date_checks)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
