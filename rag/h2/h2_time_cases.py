#!/usr/bin/env python3
"""H2 time-intent behaviour check on 10 hand-written queries.

No answer correctness is judged. Each case records the parsed intent, the
top-5 evidence dates from the /ask path and the top-5 document dates from the
/search path. HTML and queries_test.jsonl are not read.
"""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
SERVER = PROJECT / "rag" / "current" / "server.py"
OUT = PROJECT / "rag" / "h2" / "h2_time_cases.json"

QUERIES = [
    "中国人民大学2023年接收推免生的报名方式是什么？",
    "2013-2014学年秋季学期选课时间是怎么安排的？",
    "中国人民大学最新本科招生简章在哪里查看？",
    "今年商学院EMBA复试报到时间是什么时候？",
    "2020年以前同等学力人员申请硕士学位课程考试有什么要求？",
    "2027年秋季学期校历什么时候发布？",
    "中国人民大学高瓴人工智能学院2022年优秀大学生夏令营申请条件是什么？",
    "2019年校级境外交换学习项目面试地点在哪里？",
    "目前在职女职工特殊疾病互助保障活动怎么办理？",
    "历年统计与大数据研究院硕士复试报到安排有什么变化？",
]


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h2_time", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h2_time"] = module
    spec.loader.exec_module(module)
    return module


def date_row(srv, sha1):
    fields = srv.date_fields(sha1)
    pub_date = fields.get("pub_date")
    return {"sha1": sha1, "pub_date": pub_date,
            "year": int(pub_date[:4]) if pub_date else None,
            "validity": fields.get("validity")}


def search_top5(srv, query, intent):
    conn = srv.open_db()
    pconn = srv.open_para()
    try:
        _original, used, expr, semantics, hits = srv.fast_query(conn, query)
        active = intent["type"] in ("explicit", "relative", "current")
        rows = srv.Q.search(conn, expr, srv.TIME_CANDIDATES if active else 5,
                            3.0, 1.0)
        rows = srv.Q.with_final(rows, 0.0)
        baseline = [date_row(srv, row[0]) for row in rows[:5]]
        meta = {"type": intent["type"], "changed": False}
        if active:
            rows, _changed, meta = srv.rerank_search_docs(
                rows, used, query, pconn, intent)
        top = [date_row(srv, row[0]) for row in rows[:5]]
        return top, baseline, semantics, hits, meta
    finally:
        pconn.close()
        conn.close()


def main():
    srv = load_server()
    cases = []
    for index, query in enumerate(QUERIES, 1):
        intent = srv.parse_time_intent(query)
        citations, _used, semantics, nhits, pool_n, ask_meta = srv.retrieve_for_ask(query)
        ask_top5 = []
        for citation in citations[:5]:
            row = date_row(srv, citation["sha1"])
            row.update({"n": citation["n"], "title": citation.get("title")})
            ask_top5.append(row)
        search_top, search_base, search_sem, search_hits, search_meta = search_top5(
            srv, query, intent)
        cases.append({
            "case": index,
            "query": query,
            "intent": intent,
            "ask": {
                "semantics": semantics,
                "hits": nhits,
                "pool": pool_n,
                "time_meta": ask_meta,
                "citations": len(citations),
                "would_refuse_no_evidence": len(citations) == 0,
                "top5": ask_top5,
                "top5_years": [row["year"] for row in ask_top5],
            },
            "search": {
                "semantics": search_sem,
                "hits": search_hits,
                "time_meta": search_meta,
                "baseline_top5": search_base,
                "baseline_years": [row["year"] for row in search_base],
                "top5": search_top,
                "top5_years": [row["year"] for row in search_top],
            },
        })
        print(f"[{index}/10] {intent['type']} changed={ask_meta.get('changed')} "
              f"ask_years={[row['year'] for row in ask_top5]}", flush=True)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": srv.VERSION,
        "note": "行为核验，不评答案正确性；无 LLM key 时仅核验检索证据与拒答分支。",
        "cases": cases,
    }
    tmp = OUT.with_suffix(OUT.suffix + ".tmp")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)
    for case in cases:
        print(case["case"], case["intent"]["type"], case["intent"]["years"],
              case["ask"]["time_meta"].get("changed"),
              case["ask"]["top5_years"], "refuse=", case["ask"]["would_refuse_no_evidence"])


if __name__ == "__main__":
    main()
