#!/usr/bin/env python3
"""H2 dev gate: reproduce C1 baseline and apply the time-aware downweight.

Reads only queries_dev.jsonl, candidates CSV, doc index, para index and the
read-only date sidecar. Neither HTML nor queries_test.jsonl is touched.
"""

import argparse
import csv
import importlib.util
import json
import os
import sqlite3
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path


HOME = Path.home()
WORK = HOME / "search3_work"
PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
DEV = WORK / "rag" / "eval" / "queries_dev.jsonl"
CAND = WORK / "rag" / "eval" / "candidates_20261120.csv"
PARA_DB = WORK / "para_index_v1" / "para.sqlite"
DOC_DB = WORK / "full_index_v2" / "full_index_544615_simhash.sqlite"
SERVER = PROJECT / "rag" / "current" / "server.py"

C1_FROZEN = {
    "all18": {"n": 18, "hit_any": 14, "hit_all": 11, "mrr": 0.4861},
    "doc17": {"n": 17, "hit_any": 14, "hit_all": 11, "mrr": 0.5147},
}


def load_server():
    spec = importlib.util.spec_from_file_location("rag_server_h2", SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["rag_server_h2"] = module
    spec.loader.exec_module(module)
    return module


def load_dev():
    queries = []
    with open(DEV, encoding="utf-8") as handle:
        for line in handle:
            item = json.loads(line)
            if item["split"] != "dev":
                raise RuntimeError(f"non-dev split: {item['qid']}")
            if item["answerable"]:
                queries.append(item)
    if len(queries) != 18:
        raise RuntimeError(f"expected 18 answerable dev queries, got {len(queries)}")
    return queries


def paragraph_rows(connection, sha1):
    return connection.execute(
        "SELECT para_id,text,char_start,char_end,heading_path "
        "FROM para WHERE sha1=? ORDER BY para_id", (sha1,)).fetchall()


def norm_map(text):
    chars, index = [], []
    for position, char in enumerate(text):
        if char.isspace() or char in "|｜":
            continue
        for normalized in unicodedata.normalize("NFKC", char):
            chars.append(normalized.lower())
            index.append(position)
    return "".join(chars), index


def find_span_in_paragraphs(text, paragraphs):
    needle, _ = norm_map(text)
    if not needle:
        return None
    for para_id, para_text, start, _end in paragraphs:
        haystack, index = norm_map(para_text)
        position = haystack.find(needle)
        if position < 0:
            continue
        local_start = index[position]
        local_end = index[position + len(needle) - 1] + 1
        return (start + local_start, start + local_end, para_id)
    return None


def spans_from_paragraphs(query, candidate, para_conn):
    rows = para_conn.execute(
        "SELECT para_id,text,char_start,char_end FROM para "
        "WHERE sha1=? ORDER BY para_id", (candidate["sha1"],)).fetchall()
    spans, found = [], 0
    for index, point in enumerate(query["key_points"]):
        hit = find_span_in_paragraphs(point, rows)
        if hit is None and index < len(query.get("evidence_snippets") or []):
            hit = find_span_in_paragraphs(query["evidence_snippets"][index], rows)
        if hit is None:
            spans.append(None)
        else:
            found += 1
            spans.append((hit[0], hit[1], candidate["sha1"]))
    return spans, found


def build_eval(srv, doc_conn, para_conn, query, candidate):
    used, expr, semantics, nhits = srv.E.build_query(doc_conn, query["query"])
    rows = srv.E.search(doc_conn, expr, 50)
    pool = []
    for rank, row in enumerate(rows, 1):
        sha1, url, title, _pagerank, _body_len, _simhash, bm25 = row
        for para_id, text, start, end, heading_path in paragraph_rows(para_conn, sha1):
            pool.append({
                "para_id": para_id, "sha1": sha1, "url": url, "title": title,
                "text": text, "char_start": start, "char_end": end,
                "heading_path": heading_path,
                "doc_rank": rank, "doc_bm25": float(bm25),
            })
    gold = candidate["sha1"]
    spans, _found = spans_from_paragraphs(query, candidate, para_conn)
    doc_rank = next((index + 1 for index, row in enumerate(rows)
                     if row[0] == gold), None)
    evaluation = {"q": query, "gold": gold, "used": used, "pool": pool,
                  "spans": spans, "doc_rank": doc_rank}
    return evaluation, semantics, nhits


def top5_dates(srv, top5):
    out = []
    for _score, para in top5:
        fields = srv.date_fields(para["sha1"])
        pub_date = fields.get("pub_date")
        out.append({
            "sha1": para["sha1"],
            "para_id": para["para_id"],
            "pub_date": pub_date,
            "year": int(pub_date[:4]) if pub_date else None,
            "validity": fields.get("validity"),
        })
    return out


def aggregate(rows, key):
    selected = [row[key] for row in rows]
    n = len(selected)
    return {
        "n": n,
        "hit_any": sum(1 for item in selected if item["hit_any"]),
        "hit_all": sum(1 for item in selected if item["hit_all"]),
        "mrr": round(sum(item["mrr"] for item in selected) / n, 4) if n else 0.0,
        "fail_qids": [row["qid"] for row in rows if not row[key]["hit_any"]],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(PROJECT / "rag" / "h2" / "h2_dev_eval.json"))
    args = parser.parse_args()

    srv = load_server()
    queries = load_dev()
    with open(CAND, encoding="utf-8", newline="") as handle:
        candidates = {row["candidate_id"]: row for row in csv.DictReader(handle)}
    doc_conn = sqlite3.connect("file:" + str(DOC_DB) + "?mode=ro", uri=True)
    para_conn = sqlite3.connect(
        "file:" + str(PARA_DB) + "?mode=ro&immutable=1", uri=True)
    para_conn.execute("PRAGMA query_only=ON")

    per_query = []
    for index, query in enumerate(queries, 1):
        candidate = candidates.get(query["source_candidate_id"])
        if candidate is None:
            raise RuntimeError(f"missing candidate: {query['qid']}")
        evaluation, semantics, nhits = build_eval(
            srv, doc_conn, para_conn, query, candidate)
        intent = srv.parse_time_intent(query["query"])
        if evaluation["pool"]:
            base, _idf = srv.R.base_scores(evaluation)
            scored = srv.R.answer_type_scores(evaluation, base)
            base_top5 = srv.R.select(scored, cap=2)
            reranked, changed, meta = srv.rerank_paragraphs_time(
                scored, intent, para_conn)
            h2_top5 = srv.R.select(reranked, cap=2)
            b_any, b_all, b_mrr = srv.R.metrics(base_top5, evaluation)
            h_any, h_all, h_mrr = srv.R.metrics(h2_top5, evaluation)
        else:
            base_top5, h2_top5 = [], []
            b_any = b_all = h_any = h_all = False
            b_mrr = h_mrr = 0.0
            changed, meta = False, {"type": intent["type"], "changed": False}
        base_keys = [(item["sha1"], item["para_id"]) for _, item in base_top5]
        h2_keys = [(item["sha1"], item["para_id"]) for _, item in h2_top5]
        per_query.append({
            "qid": query["qid"],
            "query": query["query"],
            "doc_rank": evaluation["doc_rank"],
            "semantics": semantics,
            "hits": nhits,
            "pool": len(evaluation["pool"]),
            "intent": intent,
            "time_meta": meta,
            "baseline": {"hit_any": bool(b_any), "hit_all": bool(b_all),
                         "mrr": round(b_mrr, 4), "top5": top5_dates(srv, base_top5)},
            "h2": {"hit_any": bool(h_any), "hit_all": bool(h_all),
                   "mrr": round(h_mrr, 4), "top5": top5_dates(srv, h2_top5)},
            "order_changed": base_keys != h2_keys,
        })
        print(f"[{index}/18] {query['qid']} intent={intent['type']} "
              f"changed={changed} base={bool(b_any)} h2={bool(h_any)}", flush=True)

    doc_rows = [row for row in per_query if row["doc_rank"] is not None]
    base14 = [row for row in per_query if row["baseline"]["hit_any"]]
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "version": srv.VERSION,
        "time_as_of": srv.TIME_AS_OF,
        "time_factor": srv.TIME_FACTOR,
        "time_candidates": srv.TIME_CANDIDATES,
        "c1_frozen": C1_FROZEN,
        "baseline": {
            "all18": aggregate(per_query, "baseline"),
            "doc17": aggregate(doc_rows, "baseline"),
            "c1_hit14": aggregate(base14, "baseline"),
        },
        "h2": {
            "all18": aggregate(per_query, "h2"),
            "doc17": aggregate(doc_rows, "h2"),
            "c1_hit14": aggregate(base14, "h2"),
        },
        "changed_qids": [row["qid"] for row in per_query if row["time_meta"].get("changed")],
        "reordered_qids": [row["qid"] for row in per_query if row["order_changed"]],
        "per_query": per_query,
    }
    base_doc17 = result["baseline"]["doc17"]
    h2_doc17 = result["h2"]["doc17"]
    result["gate"] = {
        "baseline_reproduced": (
            result["baseline"]["all18"]["hit_any"] == 14
            and result["baseline"]["all18"]["hit_all"] == 11
            and result["baseline"]["all18"]["mrr"] == 0.4861
            and base_doc17["hit_any"] == 14
            and base_doc17["hit_all"] == 11
            and base_doc17["mrr"] == 0.5147),
        "h2_hit_any_doc17_ge_14": h2_doc17["hit_any"] >= 14,
        "pass": h2_doc17["hit_any"] >= 14,
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, out)
    doc_conn.close()
    para_conn.close()
    print(json.dumps({"baseline_doc17": base_doc17, "h2_doc17": h2_doc17,
                      "baseline_all18": result["baseline"]["all18"],
                      "h2_all18": result["h2"]["all18"],
                      "gate": result["gate"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
