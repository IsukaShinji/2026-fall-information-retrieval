#!/usr/bin/env python3
"""Run the 10 time-behaviour cases against current/server.py for H5b."""

import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
H2_SCRIPT = PROJECT / "rag" / "h2" / "h2_time_cases.py"
OUT = PROJECT / "rag" / "h5b" / "h5b_time_cases.json"
DEV_EVAL = PROJECT / "rag" / "h5b" / "h5b_dev_eval.json"
H5A_CASES = PROJECT / "rag" / "h5a" / "h5a_time_cases.json"


def load_module():
    spec = importlib.util.spec_from_file_location("h2_time_cases_for_h5b", H2_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["h2_time_cases_for_h5b"] = module
    spec.loader.exec_module(module)
    return module


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def date_row(server, sha1):
    fields = server.date_fields(sha1)
    pub_date = fields.get("pub_date")
    return {"sha1": sha1, "pub_date": pub_date,
            "year": int(pub_date[:4]) if pub_date else None,
            "validity": fields.get("validity")}


def search_top5(server, query, intent):
    connection = server.open_db()
    paragraph_connection = server.open_para()
    try:
        _original, used, expression, semantics, hits = server.fast_query(
            connection, query)
        active = intent["type"] in (
            "explicit", "relative", "current", "historical_upper", "since")
        rows = server.Q.search(connection, expression,
                               server.TIME_CANDIDATES if active else 5, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
        baseline = [date_row(server, row[0]) for row in rows[:5]]
        meta = {"type": intent["type"], "changed": False}
        if active:
            rows, _changed, meta = server.rerank_search_docs(
                rows, used, query, paragraph_connection, intent)
        top = [date_row(server, row[0]) for row in rows[:5]]
        return top, baseline, semantics, hits, meta
    finally:
        paragraph_connection.close()
        connection.close()


def main():
    module = load_module()
    module.OUT = OUT
    module.search_top5 = search_top5
    with contextlib.redirect_stdout(io.StringIO()):
        module.main()
    with open(OUT, encoding="utf-8") as handle:
        payload = json.load(handle)
    if H5A_CASES.exists():
        with open(H5A_CASES, encoding="utf-8") as handle:
            old_cases = {case["case"]: case for case in json.load(handle)["cases"]}
        unchanged = []
        for case in payload["cases"]:
            old_case = old_cases.get(case["case"])
            if old_case is None or case["case"] in (5, 6):
                continue
            unchanged.append({
                "case": case["case"],
                "ask_same": old_case["ask"]["top5_years"] == case["ask"]["top5_years"],
                "search_same": (old_case["search"]["top5_years"] ==
                                case["search"]["top5_years"]),
            })
        payload["comparison_to_h5a"] = {
            "other_8_unchanged": len(unchanged) == 8 and all(
                item["ask_same"] and item["search_same"] for item in unchanged),
            "other_8": unchanged,
            "case5": {
                "intent": [old_cases[5]["intent"]["type"],
                           payload["cases"][4]["intent"]["type"]],
                "ask_top5": [old_cases[5]["ask"]["top5_years"],
                             payload["cases"][4]["ask"]["top5_years"]],
                "search_top5": [old_cases[5]["search"]["top5_years"],
                                payload["cases"][4]["search"]["top5_years"]],
            },
            "case6": {
                "future_guard": payload["cases"][5]["ask"]["time_meta"].get(
                    "future_guard"),
                "changed": payload["cases"][5]["ask"]["time_meta"].get("changed"),
                "ask_top5": payload["cases"][5]["ask"]["top5_years"],
                "search_top5": payload["cases"][5]["search"]["top5_years"],
            },
        }
        atomic_json(OUT, payload)
    with open(DEV_EVAL, encoding="utf-8") as handle:
        dev = json.load(handle)
    dev["time_cases"] = payload["cases"]
    dev["time_comparison_to_h5a"] = payload.get("comparison_to_h5a")
    dev["time_cases_summary"] = {
        "n": len(payload["cases"]),
        "ask_changed": [case["case"] for case in payload["cases"]
                        if case["ask"]["time_meta"].get("changed")],
        "search_changed": [case["case"] for case in payload["cases"]
                           if case["search"]["time_meta"].get("changed")],
    }
    atomic_json(DEV_EVAL, dev)
    print(json.dumps({"time_cases": len(payload["cases"]),
                      "ask_top5": [case["ask"]["top5_years"]
                                   for case in payload["cases"]],
                      "search_top5": [case["search"]["top5_years"]
                                      for case in payload["cases"]],
                      "future_guard": [case["ask"]["time_meta"].get("future_guard")
                                       for case in payload["cases"]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
