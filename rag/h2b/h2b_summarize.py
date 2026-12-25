#!/usr/bin/env python3
"""Summarize H2b gates into rag/h2b/h2b_eval.json."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
H2 = PROJECT / "rag" / "h2"
OUT = PROJECT / "rag" / "h2b" / "h2b_eval.json"

H2_REF_ASK = {
    1: [2022, 2022, 2024, 2024, 2024],
    2: [2013, 2016, 2013, 2013, 2022],
    3: [2021, 2021, None, None, 2026],
    4: [2020, 2020, 2026, 2026, 2024],
    5: [2021, 2025, 2025, 2023, 2023],
    6: [2026, 2022, 2022, 2026, 2009],
    7: [2023, 2022, 2021, 2019, 2020],
    8: [2024, 2024, 2023, 2023, 2023],
    9: [2024, None, None, 2024, 2012],
    10: [2013, 2014, 2025, 2013, 2013],
}
H2_REF_SEARCH = {
    1: [2022, 2022, 2024, 2024, 2024],
    2: [2013, 2016, 2013, 2022, 2012],
    3: [2021, None, None, 2026, 2021],
    4: [2020, 2026, 2024, 2018, 2018],
    5: [2023, 2025, 2021, 2018, None],
    6: [2026, 2022, 2022, 2009, 2022],
    7: [2023, 2022, 2021, 2019, 2020],
    8: [2024, 2024, 2023, 2023, 2023],
    9: [2024, None, None, 2012, 2015],
    10: [2013, 2013, 2014, 2025, 2024],
}


def load(path):
    return json.load(open(path, encoding="utf-8"))


def main():
    dev = load(H2 / "h2_dev_eval.json")
    cases = load(H2 / "h2_time_cases.json")["cases"]
    api = load(H2 / "h2_api_check.json")
    bench = load(PROJECT / "rag" / "h2b" / "h2b_bench.json")

    case1 = cases[0]
    matches = []
    for rank, row in enumerate(case1["ask"]["top5"], 1):
        if "2023" in (row.get("title") or "") and (row.get("pub_date") or "").startswith("2022-09-19"):
            search_rank = next((pos for pos, item in enumerate(case1["search"]["top5"], 1)
                                if item["sha1"] == row["sha1"]), None)
            matches.append({"sha1": row["sha1"], "title": row["title"],
                            "pub_date": row["pub_date"], "ask_rank": rank,
                            "search_rank": search_rank})

    time_rows = []
    for case in cases:
        number = case["case"]
        ask_years = case["ask"]["top5_years"]
        search_years = case["search"]["top5_years"]
        time_rows.append({
            "case": number,
            "query": case["query"],
            "intent": case["intent"],
            "ask_top5_years": ask_years,
            "search_top5_years": search_years,
            "h2_ref_ask": H2_REF_ASK[number],
            "h2_ref_search": H2_REF_SEARCH[number],
            "ask_same_as_h2": ask_years == H2_REF_ASK[number],
            "search_same_as_h2": search_years == H2_REF_SEARCH[number],
            "time_meta": case["ask"]["time_meta"],
        })

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": "h2-20261124 + h2b title-year priority",
        "rule": {
            "title_years": "explicit：先按 intent.years 精确命中；无精确命中时接受 years±1；命中即 in_window，不降权；否则按 pub_date",
            "downweight_unit": "top-50 文档的全部段落（/ask）与文档 BM25（/search）",
            "future_guard": "目标年全 > 2026 且无该年有效 pub_date 时不重排",
            "unchanged": ["0.8 系数", "recency <2020 阈值", "今年/最新规则", "prompt/judge/scorer 公式"],
        },
        "dev_gate": {
            "c1_frozen": dev["c1_frozen"],
            "baseline": dev["baseline"],
            "h2b": dev["h2"],
            "pass": (dev["h2"]["doc17"]["hit_any"] >= 14
                     and dev["h2"]["doc17"]["mrr"] >= 0.5294),
        },
        "case1": {
            "query": case1["query"],
            "intent": case1["intent"],
            "matches": matches,
            "match_count": len(matches),
            "ranks_not_worse_than_h2": all(item["ask_rank"] <= 2 for item in matches),
            "ask_top5_years": case1["ask"]["top5_years"],
            "search_top5_years": case1["search"]["top5_years"],
            "pass": len(matches) == 2 and all(item["ask_rank"] <= 2 for item in matches),
        },
        "time_cases": time_rows,
        "f0": {
            "non_time_identical": api["f0_non_time_identical"],
            "time_changed_qids": api["f0_time_changed"],
            "checks": [{key: row[key] for key in
                        ("qid", "time_intent", "time_changed", "time_reordered",
                         "identical_to_f0", "diff_count", "score_monotonic",
                         "date_fields_ok")} for row in api["f0_checks"]],
        },
        "latency": {
            "rounds": bench["rounds"],
            "overall": bench["overall"],
            "f0": bench["f0"],
            "time": bench["time"],
            "p95_of_query_p95s": bench["p95_of_query_p95s"],
            "gate_p95_lt_500": bench["gate_p95_lt_500"],
            "source": "rag/h2b/h2b_bench.json",
        },
        "audit_status": {
            "latency": (
                f"fixed: overall p95 {bench['overall']['p95']:.2f}ms / "
                f"p50 {bench['overall']['p50']:.2f}ms; "
                f"{len(bench['queries'])} queries x {bench['rounds']} rounds; "
                f"{sum(q['p95'] > 500 for q in bench['queries'])} single-query p95 >500ms"
            ),
            "score_rank_mismatch": "fixed: /search score = BM25 x time factor; 20/20 monotonic",
            "paragraph_51_overtake": "fixed: factor applied to all paragraphs of top-50 docs",
            "future_year_2027": "fixed: future guard; dev-019 / case 6 no rerank",
            "plus_minus_one_weight": "unchanged: rule-level; H2c candidate",
            "current_relative_weakness": "unchanged by H2b scope; H2c candidate",
            "historical_parse": "unchanged by H2b scope; H2c candidate",
            "page_class_definition": "unchanged: >=2 paragraphs and >=500 chars per spec",
            "ask_llm_end_to_end": "unverified: no LLM key; /ask returns 503",
            "docs_sync": "h2b report + current manifest updated",
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    print(json.dumps({
        "dev_pass": payload["dev_gate"]["pass"],
        "dev_doc17": payload["dev_gate"]["h2b"]["doc17"],
        "case1": payload["case1"],
        "ask_same": [row["case"] for row in time_rows if row["ask_same_as_h2"]],
        "search_changed": [row["case"] for row in time_rows if not row["search_same_as_h2"]],
        "latency": payload["latency"]["overall"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
