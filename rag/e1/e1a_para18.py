#!/usr/bin/env python3
"""Evaluate all 18 dev answerable queries with the frozen C1 paragraph scorer.

The retrieval path and scorer are reused from c1_recheck.py through the
existing c0_5_eval module. The only addition is that dev-018 is retained as a
retrieval miss instead of being silently skipped, and metrics are reported on
three explicit denominators: all 18, doc-hit 17, and C1-hit 14.
"""

import csv
import json
import os
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


HOME = Path.home()
WORK = HOME / "search3_work"
sys.path.insert(0, str(WORK / "rag" / "c0_5"))
sys.path.insert(0, str(WORK / "rag" / "c0"))
import c0_5_eval as C  # noqa: E402


DEV = WORK / "rag" / "eval" / "queries_dev.jsonl"
CAND = WORK / "rag" / "eval" / "candidates_20261120.csv"
PARA_DB = WORK / "para_index_v1" / "para.sqlite"
DOC_DB = C.B.DB
OUT = WORK / "rag" / "e1" / "e1a_para_level.json"


def load_dev():
    queries = []
    with open(DEV, encoding="utf-8") as handle:
        for line in handle:
            query = json.loads(line)
            if query["split"] != "dev":
                raise RuntimeError(f"non-dev split in dev file: {query['qid']}")
            if query["answerable"]:
                queries.append(query)
    return queries


def load_candidates():
    with open(CAND, encoding="utf-8", newline="") as handle:
        return {row["candidate_id"]: row for row in csv.DictReader(handle)}


def spans_from_gold(query, candidate):
    page = C.E.get_page(candidate["sha1"], candidate["gold_url"],
                        candidate["title"])
    if not page or "error" in page:
        return [None for _ in query["key_points"]], False
    return [C.E.find_span(page["text"], point)
            for point in query["key_points"]], True


def paragraph_rows(connection, sha1):
    return connection.execute(
        "SELECT para_id,text,char_start,char_end,heading_path "
        "FROM para WHERE sha1=? ORDER BY para_id",
        (sha1,),
    ).fetchall()


def covered_by_top5(span, top5):
    if span is None:
        return False
    return any(paragraph["sha1"] == span[2]
               and paragraph["char_start"] <= span[0]
               and span[1] <= paragraph["char_end"]
               for _, paragraph in top5)


def aggregate(rows):
    n = len(rows)
    point_total = sum(row["point_count"] for row in rows)
    point_hits = sum(row["point_hits"] for row in rows)
    return {
        "n": n,
        "hit_any": sum(row["hit_any"] for row in rows),
        "hit_all": sum(row["hit_all"] for row in rows),
        "mrr": round(sum(row["mrr"] for row in rows) / n, 4) if n else 0.0,
        "point_recall_at_5": {
            "hits": point_hits,
            "total": point_total,
            "value": round(point_hits / point_total, 4) if point_total else None,
        },
        "fail_qids": [row["qid"] for row in rows if not row["hit_any"]],
    }


def main():
    queries = load_dev()
    if len(queries) != 18:
        raise RuntimeError(f"expected 18 dev answerable queries, got {len(queries)}")
    candidates = load_candidates()
    doc_connection = sqlite3.connect(
        "file:" + str(DOC_DB) + "?mode=ro", uri=True)
    para_connection = sqlite3.connect(
        "file:" + str(PARA_DB) + "?mode=ro&immutable=1", uri=True)
    rows = []
    for index, query in enumerate(queries, 1):
        candidate = candidates.get(query["source_candidate_id"])
        if candidate is None:
            raise RuntimeError(f"missing candidate: {query['qid']}")
        base_pool = C.build_pool(doc_connection, query, candidates)
        spans = list(base_pool["spans"])
        gold_page_ok = bool(spans)
        if not spans:
            spans, gold_page_ok = spans_from_gold(query, candidate)
        spans = [span + (candidate["sha1"],) if span is not None else None
                 for span in spans]

        info = {}
        for paragraph in base_pool["pool"]:
            info.setdefault(paragraph["sha1"],
                            (paragraph["url"], paragraph["title"],
                             paragraph["doc_rank"], paragraph["doc_bm25"]))
        pool = []
        for sha1, (url, title, doc_rank, doc_bm25) in info.items():
            for para_id, text, start, end, heading_path in paragraph_rows(
                    para_connection, sha1):
                pool.append({
                    "para_id": para_id,
                    "sha1": sha1,
                    "url": url,
                    "title": title,
                    "text": text,
                    "char_start": start,
                    "char_end": end,
                    "heading_path": heading_path,
                    "doc_rank": doc_rank,
                    "doc_bm25": doc_bm25,
                })

        evaluation = {
            "q": query,
            "gold": candidate["sha1"],
            "used": base_pool["used"],
            "pool": pool,
            "spans": spans,
            "doc_rank": base_pool["doc_rank"],
        }
        if pool:
            base, _ = C.base_scores(evaluation)
            top5 = C.select(C.answer_type_scores(evaluation, base), cap=2)
            hit_any, hit_all, mrr = C.metrics(top5, evaluation)
        else:
            top5 = []
            hit_any, hit_all, mrr = False, False, 0.0

        gold_paragraphs = [paragraph for paragraph in pool
                           if paragraph["sha1"] == candidate["sha1"]]
        point_diagnostics = []
        for point, span in zip(query["key_points"], spans):
            found_in_doc = span is not None
            covered_by_gold_para = bool(found_in_doc and any(
                paragraph["char_start"] <= span[0]
                and span[1] <= paragraph["char_end"]
                for paragraph in gold_paragraphs
            ))
            point_diagnostics.append({
                "point": point,
                "span": None if span is None else [span[0], span[1]],
                "found_in_doc": found_in_doc,
                "covered_by_gold_para": covered_by_gold_para,
                "covered_by_top5": covered_by_top5(span, top5),
            })

        if base_pool["doc_rank"] is None:
            failure = "retrieval_miss"
        elif not hit_any and any(not item["found_in_doc"]
                                 for item in point_diagnostics):
            failure = "extraction_loss"
        elif not hit_any and any(not item["covered_by_gold_para"]
                                 for item in point_diagnostics):
            failure = "chunk_boundary"
        elif not hit_any:
            failure = "ranking"
        else:
            failure = None

        rows.append({
            "qid": query["qid"],
            "category": query["category"],
            "doc_rank": base_pool["doc_rank"],
            "pool": len(pool),
            "gold_paragraphs": len(gold_paragraphs),
            "gold_page_ok": gold_page_ok,
            "hit_any": bool(hit_any),
            "hit_all": bool(hit_all),
            "mrr": round(mrr, 4),
            "point_count": len(spans),
            "point_hits": sum(item["covered_by_top5"]
                              for item in point_diagnostics),
            "point_diagnostics": point_diagnostics,
            "failure": failure,
            "top5": [{
                "para_id": paragraph["para_id"],
                "sha1": paragraph["sha1"],
                "start": paragraph["char_start"],
                "end": paragraph["char_end"],
                "score": round(score, 4),
            } for score, paragraph in top5],
        })
        if index % 3 == 0 or index == len(queries):
            print(f"[{index}/{len(queries)}] {query['qid']} "
                  f"doc_rank={base_pool['doc_rank']} "
                  f"hit_any={bool(hit_any)}", flush=True)

    doc_connection.close()
    para_connection.close()
    all_rows = rows
    doc_hit_rows = [row for row in rows if row["doc_rank"] is not None]
    c1_hit_rows = [row for row in all_rows if row["hit_any"]]
    failure_counts = Counter(row["failure"] for row in rows if row["failure"])
    failure_qids = {
        label: [row["qid"] for row in rows if row["failure"] == label]
        for label in ("retrieval_miss", "ranking", "chunk_boundary",
                      "extraction_loss")
    }
    para_stat = PARA_DB.stat()
    doc_stat = DOC_DB.stat()
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dev_file": str(DEV),
        "dev_queries": len(queries),
        "answerable_queries": len(rows),
        "doc_recall_at_50": {
            "hits": len(doc_hit_rows),
            "n": len(rows),
        },
        "denominators": {
            "all18": aggregate(all_rows),
            "doc_hit17": aggregate(doc_hit_rows),
            "c1_hit14": aggregate(c1_hit_rows),
        },
        "failures": {
            "counts": dict(failure_counts),
            "qids": failure_qids,
        },
        "scorer": "V2 answer-type 0.15 + cap=2; pool-local BM25",
        "span_method": ("NFKC + whitespace-stripped substring match against "
                        "the c0_build extracted doc_text; B1 char_spans not used"),
        "para_db": {
            "path": str(PARA_DB),
            "bytes": para_stat.st_size,
            "mtime_ns": para_stat.st_mtime_ns,
        },
        "doc_db": {
            "path": str(DOC_DB),
            "bytes": doc_stat.st_size,
            "mtime_ns": doc_stat.st_mtime_ns,
        },
        "gate": {
            "doc_recall_at_50_ge_17": len(doc_hit_rows) >= 17,
            "c1_hit_any_ge_14": aggregate(c1_hit_rows)["hit_any"] >= 14,
        },
        "per_query": rows,
        "command": ("~/search3_venv/bin/python "
                    "/mnt/e/大学学习/大三/大三第一学期/"
                    "智能信息检索导论/rag/e1/e1a_para18.py"),
    }
    result["gate"]["pass"] = all(result["gate"].values())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    os.replace(tmp, OUT)
    print(json.dumps({
        "doc_recall_at_50": result["doc_recall_at_50"],
        "all18": result["denominators"]["all18"],
        "doc_hit17": result["denominators"]["doc_hit17"],
        "c1_hit14": result["denominators"]["c1_hit14"],
        "failures": result["failures"],
        "gate": result["gate"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
