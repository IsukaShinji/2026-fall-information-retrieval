#!/usr/bin/env python3
"""H41: mirror-dedupe A/B on dev 24 plus dev/time/F0 regression."""

import contextlib
import hashlib
import importlib.util
import io
import json
import math
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parent
ANSWER = ROOT / "answer"
BASELINE = ANSWER / "h38c_dev.json"
OUT = ANSWER / "h41_dedupe.json"
TMP_DEV = ANSWER / ".h41_dev_eval.json"
TMP_TIME = ANSWER / ".h41_time_cases.json"
TMP_F0 = ANSWER / ".h41_f0_check.json"

sys.path.insert(0, str(ROOT / "current"))
sys.path.insert(0, str(ROOT / "e1"))
import e1b_run  # noqa: E402
import server  # noqa: E402


def atomic_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_citations(items):
    return [{
        "n": item.get("n"),
        "para_id": item.get("para_id"),
        "sha1": item.get("sha1"),
        "title": item.get("title"),
        "text": item.get("text"),
    } for item in items or []]


def load_body_texts(shas, para_connection):
    cache = {}
    for sha1 in sorted(set(shas)):
        if not sha1:
            continue
        rows = para_connection.execute(
            "SELECT text FROM para WHERE sha1=? ORDER BY para_id", (sha1,)
        ).fetchall()
        cache[sha1] = "\n".join(row[0] or "" for row in rows)
    return cache


def load_simhashes(shas, doc_connection):
    cache = {}
    for sha1 in sorted(set(shas)):
        if not sha1:
            continue
        row = doc_connection.execute(
            "SELECT simhash FROM doc WHERE sha1=?", (sha1,)
        ).fetchone()
        cache[sha1] = int(row[0] or 0) if row else 0
    return cache


def near_duplicate_pairs(citations, body_texts, simhashes):
    pairs = 0
    mask = (1 << 64) - 1
    for left in range(len(citations)):
        for right in range(left + 1, len(citations)):
            a, b = citations[left], citations[right]
            if a.get("sha1") == b.get("sha1"):
                continue
            ha = simhashes.get(a.get("sha1"), 0) & mask
            hb = simhashes.get(b.get("sha1"), 0) & mask
            if (ha ^ hb).bit_count() > server.ASK_DEDUPE_SIMHASH_MAX:
                continue
            if server.Q.jaccard(
                    body_texts.get(a.get("sha1"), ""),
                    body_texts.get(b.get("sha1"), "")) >= server.ASK_DEDUPE_JACCARD:
                pairs += 1
    return pairs


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run_regression():
    paths = [TMP_DEV, TMP_TIME, TMP_F0]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            dev_module = load_module(
                "h41_dev_source", ROOT / "h7_3" / "h7_3_dev_eval.py")
            sys.argv = ["h7_3_dev_eval.py", "--out", str(TMP_DEV)]
            dev_module.main()

            time_module = load_module(
                "h41_time_source", ROOT / "h5f" / "h5f_time_cases.py")
            time_module.OUT = TMP_TIME
            time_module.DEV_EVAL = TMP_DEV
            time_module.main()

            f0_module = load_module(
                "h41_f0_source", ROOT / "h5c" / "h5c_f0_check.py")
            f0_module.OUT = TMP_F0
            f0_module.DEV_EVAL = TMP_DEV
            f0_module.main()

        dev = json.loads(TMP_DEV.read_text(encoding="utf-8"))
        f0 = json.loads(TMP_F0.read_text(encoding="utf-8"))
        return {
            "dev_doc17": dev["h7"]["doc17"],
            "dev_gate": dev["gate"],
            "time_cases": len(dev.get("time_cases") or []),
            "time_summary": dev.get("time_cases_summary"),
            "f0_identical": bool(f0.get("pass")),
            "f0_qids": [item["qid"] for item in f0.get("checks") or []
                        if item.get("identical")],
        }
    finally:
        for path in paths:
            try:
                path.unlink()
            except FileNotFoundError:
                pass


def main():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    baseline_rows = {row["qid"]: row for row in baseline["rows"]}
    queries = e1b_run.load_rows()
    rows = []
    for index, query in enumerate(queries, 1):
        result = e1b_run.ask_once(query["query"], timeout=150)
        response = result.get("response") or {}
        status = response.get("status") or "degraded"
        answer = response.get("answer") or ""
        citations = compact_citations(response.get("citations"))
        verification = response.get("verification") or {}
        claims = verification.get("claims") or []
        coverage = None
        covered = None
        total_points = None
        if status == "answered":
            coverage = e1b_run.coverage_call(
                query["query"], answer, query.get("key_points") or [])
            points = coverage.get("points") or []
            covered = sum(flag is True for flag in points)
            total_points = len(points)
        time_meta = response.get("time_meta") or {}
        rows.append({
            "qid": query["qid"],
            "query": query["query"],
            "answerable": bool(query.get("answerable")),
            "should_refuse": bool(query.get("should_refuse")),
            "http_status": result.get("http_status"),
            "client_ms": result.get("client_ms"),
            "status": status,
            "reason": response.get("reason"),
            "answer": answer,
            "answer_len": len(answer),
            "citations": citations,
            "citation_count": len(citations),
            "claims": [{"claim_id": claim.get("claim_id"),
                        "text": claim.get("text"),
                        "citation_nums": claim.get("citation_nums")}
                       for claim in claims],
            "claim_count": len(claims),
            "citation_pair_count": verification.get("citation_count") or 0,
            "support_count": verification.get("support_count") or 0,
            "support_rate": verification.get("citation_support_rate"),
            "judge_ms": response.get("judge_ms"),
            "generation_ms": response.get("generation_ms"),
            "dedupe_removed": int(time_meta.get("dedupe_removed") or 0),
            "judge_coverage_covered": covered,
            "judge_coverage_total": total_points,
        })
        print(f"[{index}/{len(queries)}] {query['qid']} {status} "
              f"cites={len(citations)} dedupe={int(time_meta.get('dedupe_removed') or 0)}",
              flush=True)

    answerable = [row for row in rows if row["answerable"]]
    answered = [row for row in rows if row["status"] == "answered"]
    support_total = sum(row["citation_pair_count"] for row in answered)
    support_count = sum(row["support_count"] for row in answered)
    judge_total = sum(row["judge_coverage_total"] or 0 for row in answered)
    judge_covered = sum(row["judge_coverage_covered"] or 0 for row in answered)

    doc_connection = sqlite3.connect(
        "file:" + str(server.INDEX) + "?mode=ro", uri=True)
    para_connection = sqlite3.connect(
        "file:" + str(server.PARA_DB) + "?mode=ro&immutable=1", uri=True)
    try:
        baseline_citations = {
            qid: row.get("citations") or [] for qid, row in baseline_rows.items()}
        after_citations = {row["qid"]: row["citations"] for row in rows}
        all_shas = []
        for mapping in (baseline_citations, after_citations):
            for items in mapping.values():
                all_shas.extend(item.get("sha1") for item in items)
        body_texts = load_body_texts(all_shas, para_connection)
        simhashes = load_simhashes(all_shas, doc_connection)
        baseline_pairs = sum(
            near_duplicate_pairs(items, body_texts, simhashes)
            for items in baseline_citations.values())
        after_pairs = sum(
            near_duplicate_pairs(items, body_texts, simhashes)
            for items in after_citations.values())
    finally:
        para_connection.close()
        doc_connection.close()

    regression = run_regression()
    baseline_summary = baseline["summary"]
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_sha256": sha256_file(ROOT / "current" / "server.py"),
        "baseline": {
            "source": "rag/answer/h38c_dev.json",
            "answered": baseline_summary["answered"],
            "answerable": baseline_summary["answerable"],
            "support_rate": baseline_summary["support_rate"],
            "judge_covered": baseline_summary["judge_covered"],
            "judge_total": baseline_summary["judge_total"],
            "near_duplicate_pairs": baseline_pairs,
        },
        "after": {
            "answered": len(answered),
            "answerable": len(answerable),
            "support_rate": round(support_count / support_total, 6)
            if support_total else None,
            "support_pairs": support_total,
            "support_count": support_count,
            "judge_covered": judge_covered,
            "judge_total": judge_total,
            "near_duplicate_pairs": after_pairs,
            "citation_counts": sorted(row["citation_count"] for row in answered),
            "all_answered_5_citations": all(
                row["citation_count"] == 5 for row in answered),
            "dedupe_removed_total": sum(row["dedupe_removed"] for row in rows),
        },
        "gates": {
            "answered_ge_16": len(answered) >= 16,
            "answered_not_down": len(answered) >= baseline_summary["answered"],
            "duplicate_pairs_down_50pct": (
                baseline_pairs == 0 or after_pairs <= baseline_pairs * 0.5),
            "support_not_down": (
                support_total > 0 and
                abs(support_count / support_total - baseline_summary["support_rate"]) < 1e-6),
            "citations_still_5": all(row["citation_count"] == 5 for row in answered),
            "time_10": regression["time_cases"] == 10,
            "f0_4": regression["f0_identical"],
        },
        "regression": regression,
        "rows": rows,
    }
    result["gates"]["pass"] = all(result["gates"].values())
    atomic_json(OUT, result)
    print(json.dumps({
        "answered": result["after"]["answered"],
        "support": result["after"]["support_rate"],
        "pairs": [baseline_pairs, after_pairs],
        "judge": [judge_covered, judge_total],
        "time": regression["time_cases"],
        "f0": regression["f0_identical"],
        "pass": result["gates"]["pass"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
