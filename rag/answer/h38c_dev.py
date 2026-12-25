#!/usr/bin/env python3
"""H38-C1: run dev 18 online and compare with H38-B offline v1."""

import json
import math
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "answer" / "h38c_dev.json"
H38B = ROOT / "answer" / "h38b_ab.json"

sys.path.insert(0, str(ROOT / "e1"))
import e1b_run  # noqa: E402


def p95(values):
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    return round(values[max(0, math.ceil(0.95 * len(values)) - 1)], 3)


def compact_claims(claims):
    return [
        {
            "claim_id": claim.get("claim_id"),
            "text": claim.get("text"),
            "citation_nums": claim.get("citation_nums"),
            "supported": claim.get("supported"),
            "support_count": claim.get("support_count"),
        }
        for claim in claims or []
    ]


def main():
    queries = e1b_run.load_rows()
    h38b = json.loads(H38B.read_text(encoding="utf-8"))
    baseline = h38b["summary"]["v1"]
    baseline_cases = [case["variants"]["v1"] for case in h38b["cases"]]
    baseline_all_claims = sum(row["claim_count"] for row in baseline_cases)
    baseline_all_judge_covered = sum(row["judge_covered"] for row in baseline_cases)
    rows = []
    for index, query in enumerate(queries, 1):
        result = e1b_run.ask_once(query["query"], timeout=180)
        response = result.get("response") or {}
        status = response.get("status") or "degraded"
        reason = response.get("reason")
        answer = response.get("answer")
        citations = response.get("citations") or []
        verification = response.get("verification") or {}
        claims = compact_claims(verification.get("claims"))
        term = e1b_run.term_coverage(answer, query.get("key_points") or []) \
            if status == "answered" else []
        coverage = None
        if status == "answered":
            coverage = e1b_run.coverage_call(
                query["query"], answer, query.get("key_points") or [])
        rows.append({
            "qid": query["qid"],
            "query": query["query"],
            "answerable": bool(query.get("answerable")),
            "should_refuse": bool(query.get("should_refuse")),
            "http_status": result.get("http_status"),
            "client_ms": result.get("client_ms"),
            "client_error": result.get("client_error"),
            "status": status,
            "reason": reason,
            "answer": answer,
            "answer_len": len(answer or ""),
            "citation_count": len(citations),
            "citations": citations,
            "claims": claims,
            "claim_count": len(claims),
            "citation_pair_count": verification.get("citation_count"),
            "support_count": verification.get("support_count"),
            "support_rate": verification.get("citation_support_rate"),
            "judge_ms": response.get("judge_ms"),
            "generation_ms": response.get("generation_ms"),
            "term_coverage": term,
            "term_covered": sum(bool(point.get("covered")) for point in term),
            "judge_coverage": coverage,
            "judge_covered": sum(
                1 for flag in ((coverage or {}).get("points") or []) if flag is True
            ),
        })
        temporary = OUT.with_suffix(".json.tmp")
        temporary.write_text(json.dumps({
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "server_sha256": "1c6b3d9c2e93a633212b84f63c206ac3205c6ebf951940373e677dbd82825744",
            "rows": rows,
            "complete": len(rows) == len(queries),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, OUT)

    answerable = [row for row in rows if row["answerable"]]
    answered = [row for row in rows if row["status"] == "answered"]
    refusals = [row for row in rows if row["should_refuse"]]
    support_pairs = sum((row["citation_pair_count"] or 0) for row in answered)
    support_count = sum((row["support_count"] or 0) for row in answered)
    claims_total = sum(row["claim_count"] for row in answered)
    judge_ms = [row["judge_ms"] for row in answered]
    dev017 = next((row for row in rows if row["qid"] == "dev-017"), None)
    semicolon_claims = [
        claim for claim in ((dev017 or {}).get("claims") or [])
        if "；" in (claim.get("text") or "")
    ]
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "server_sha256": "1c6b3d9c2e93a633212b84f63c206ac3205c6ebf951940373e677dbd82825744",
        "source": "rag/e1/queries_dev.jsonl via 8765; no test split",
        "rows": rows,
        "summary": {
            "dev_total": len(rows),
            "answerable": len(answerable),
            "answered": len(answered),
            "answerable_answered": sum(row["status"] == "answered" for row in answerable),
            "refusals": len(refusals),
            "refusals_refused": sum(row["status"] == "refused" for row in refusals),
            "degraded": sum(row["status"] == "degraded" for row in rows),
            "claims_total": claims_total,
            "claims_p95": p95([row["claim_count"] for row in answered]),
            "support_pairs": support_pairs,
            "support_count": support_count,
            "support_rate": round(support_count / support_pairs, 6) if support_pairs else None,
            "judge_ms_p50": round(statistics.median(judge_ms), 3) if judge_ms else None,
            "judge_ms_p95": p95(judge_ms),
            "judge_ms_max": max(judge_ms) if judge_ms else None,
            "term_covered": sum(row["term_covered"] for row in answered),
            "term_total": sum(len(row["term_coverage"]) for row in answered),
            "judge_covered": sum(row["judge_covered"] for row in answered),
            "judge_total": sum(len((row.get("judge_coverage") or {}).get("points") or [])
                               for row in answered),
        },
        "dev017": {
            "status": (dev017 or {}).get("status"),
            "reason": (dev017 or {}).get("reason"),
            "claim_count": (dev017 or {}).get("claim_count"),
            "semicolon_claim_count": len(semicolon_claims),
            "semicolon_claims": semicolon_claims,
        },
        "comparison_to_h38b_v1": {
            "answered": baseline["answered"],
            "claims_total_answered_only": baseline["claims_total"],
            "claims_total_all_generated": baseline_all_claims,
            "judge_covered_all_generated": baseline_all_judge_covered,
            "judge_ms_p95": baseline["judge_ms_p95"],
            "support_rate": baseline["support_rate"],
            "claims_change_pct_vs_all": round(
                (claims_total - baseline_all_claims) / baseline_all_claims * 100, 3
            ) if baseline_all_claims else None,
            "judge_ms_p95_ratio": round(
                p95(judge_ms) / baseline["judge_ms_p95"], 4
            ) if p95(judge_ms) and baseline["judge_ms_p95"] else None,
        },
        "complete": True,
    }
    temporary = OUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    os.replace(temporary, OUT)
    print(json.dumps(result["summary"], ensure_ascii=False))
    print(json.dumps(result["dev017"], ensure_ascii=False))
    print(json.dumps(result["comparison_to_h38b_v1"], ensure_ascii=False))


if __name__ == "__main__":
    main()
