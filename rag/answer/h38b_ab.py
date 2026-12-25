#!/usr/bin/env python3
"""H38-B offline prompt A/B: same queries, same citations, v1 vs v3."""

import argparse
import json
import math
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ANSWERS = ROOT / "e1" / "e1b_answers.jsonl"
OUT = ROOT / "answer" / "h38b_ab.json"
PROMPT = ROOT / "answer" / "prompt_v3.txt"
REPORT = ROOT / "answer" / "h38b_report.md"
NEXT = ROOT / "answer" / "NEXT.md"

sys.path.insert(0, str(ROOT / "current"))
import server  # noqa: E402

sys.path.insert(0, str(ROOT / "e1"))
import e1b_run  # noqa: E402


V1_SYSTEM = server.SYSTEM_PROMPT
ADDED_RULE = "若证据段落中明确写出某要点，必须逐条作答；证据未写的点不得补述、不得推测。"
V3_SYSTEM = V1_SYSTEM + ADDED_RULE

POINTS = [
    ("dev-009", 2),
    ("dev-002", 3),
    ("dev-005", 2),
    ("dev-005", 3),
    ("dev-010", 3),
    ("dev-016", 3),
]


def pct(values, q):
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    index = max(0, math.ceil(q * len(values)) - 1)
    return round(values[index], 3)


def answer_len(answer):
    return len(answer or "")


def run_generation(query, citations, system_prompt, variant):
    messages = server.build_ask_messages(query, citations)
    messages[0]["content"] = system_prompt
    started = time.perf_counter()
    try:
        content, error, attempts = server.call_llm_with_attempts(messages, retries=1)
    except server.LLMConfigError as exc:
        content, error, attempts = None, "llm_not_configured", []
    elapsed = (time.perf_counter() - started) * 1000
    parsed = server.classify_generated_answer(content, len(citations)) if content else {
        "status": "degraded", "answer": None, "reason": error or "empty_output"
    }
    return {
        "variant": variant,
        "raw_response": content,
        "generation_error": error,
        "generation_attempts": attempts,
        "generation_ms": round(elapsed, 3),
        "parsed": parsed,
    }


def measure_variant(row, generation):
    citations = (row.get("response") or {}).get("citations") or []
    key_points = row.get("key_points") or []
    parsed = generation["parsed"]
    answer = parsed.get("answer")
    final_status = parsed.get("status")
    reason = parsed.get("reason")
    verification = None
    support_judge_ms = None
    coverage = None
    coverage_judge_ms = None
    term = []

    if parsed.get("status") == "answered" and answer:
        started = time.perf_counter()
        verification = server.verify_answer(answer, citations)
        support_judge_ms = round((time.perf_counter() - started) * 1000, 3)
        if not verification.get("ok"):
            final_status = "degraded"
            reason = verification.get("reason")
        else:
            final_status = verification.get("status")
            reason = verification.get("reason")

        started = time.perf_counter()
        coverage = e1b_run.coverage_call(row["query"], answer, key_points)
        coverage_judge_ms = round((time.perf_counter() - started) * 1000, 3)
        term = e1b_run.term_coverage(answer, key_points)

    effective_answer = answer if final_status == "answered" else ""
    if final_status != "answered":
        term = e1b_run.term_coverage(effective_answer, key_points)

    verification_data = (verification or {}).get("verification") or {}
    return {
        **generation,
        "final_status": final_status,
        "reason": reason,
        "answer": answer,
        "answer_len": answer_len(answer),
        "claims": verification_data.get("claims") or [],
        "claim_count": len(verification_data.get("claims") or []),
        "citation_count": verification_data.get("citation_count"),
        "support_count": verification_data.get("support_count"),
        "support_rate": verification_data.get("citation_support_rate"),
        "verification_ok": bool(verification and verification.get("ok")),
        "support_judge_ms": support_judge_ms,
        "term_points": term,
        "term_covered": sum(bool(point.get("covered")) for point in term),
        "judge_coverage": coverage,
        "judge_covered": sum(
            1 for flag in ((coverage or {}).get("points") or []) if flag is True
        ),
        "coverage_judge_ms": coverage_judge_ms,
    }


def load_cases(limit):
    rows = [json.loads(line) for line in ANSWERS.open(encoding="utf-8")]
    answered = [row for row in rows if row.get("final_status") == "answered"]
    if len(answered) != 15:
        raise RuntimeError(f"expected 15 answered rows, got {len(answered)}")
    return answered[:limit] if limit else answered


def load_baseline():
    rows = [json.loads(line) for line in ANSWERS.open(encoding="utf-8")]
    answered = [row for row in rows if row.get("final_status") == "answered"]
    term_total = sum(len(row.get("key_points") or []) for row in answered)
    term_covered = sum(
        sum(bool(point.get("covered")) for point in (row.get("term_coverage") or []))
        for row in answered
    )
    judge_covered = sum(
        sum(bool(flag) for flag in ((row.get("judge_coverage") or {}).get("points") or []))
        for row in answered
    )
    claims_total = sum(
        len(((row.get("response") or {}).get("verification") or {}).get("claims") or [])
        for row in answered
    )
    support_pairs = sum(
        ((row.get("response") or {}).get("verification") or {}).get("citation_count") or 0
        for row in answered
    )
    support_count = sum(
        ((row.get("response") or {}).get("verification") or {}).get("support_count") or 0
        for row in answered
    )
    lengths = [len((row.get("response") or {}).get("answer") or "") for row in answered]
    judge_ms = [(row.get("response") or {}).get("judge_ms") for row in answered]
    return {
        "answered": len(answered),
        "claims_total": claims_total,
        "support_pairs": support_pairs,
        "support_count": support_count,
        "support_rate": round(support_count / support_pairs, 6) if support_pairs else None,
        "answer_len_mean": round(statistics.fmean(lengths), 3) if lengths else None,
        "judge_ms_p95": pct(judge_ms, 0.95),
        "term_covered": term_covered,
        "term_total": term_total,
        "judge_covered": judge_covered,
        "judge_total": term_total,
    }


def save(payload):
    temporary = OUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    os.replace(temporary, OUT)


def summarize(cases, baseline):
    totals = {}
    for variant in ("v1", "v3"):
        rows = [case["variants"][variant] for case in cases]
        answered = [row for row in rows if row["final_status"] == "answered"]
        support_pairs = sum((row.get("citation_count") or 0) for row in answered)
        support_count = sum((row.get("support_count") or 0) for row in answered)
        totals[variant] = {
            "answered": len(answered),
            "claims_total": sum(row["claim_count"] for row in answered),
            "claims_p95": pct([row["claim_count"] for row in answered], 0.95),
            "support_pairs": support_pairs,
            "support_count": support_count,
            "support_rate": round(support_count / support_pairs, 6) if support_pairs else None,
            "answer_len_mean": round(statistics.fmean(
                [row["answer_len"] for row in answered]), 3) if answered else None,
            "answer_len_p95": pct([row["answer_len"] for row in answered], 0.95),
            "generation_ms_p50": pct([row["generation_ms"] for row in rows], 0.50),
            "generation_ms_p95": pct([row["generation_ms"] for row in rows], 0.95),
            "judge_ms_p50": pct([row["support_judge_ms"] for row in rows], 0.50),
            "judge_ms_p95": pct([row["support_judge_ms"] for row in rows], 0.95),
            "term_covered": sum(row["term_covered"] for row in rows),
            "term_total": sum(len(row["term_points"]) for row in rows),
            "judge_covered": sum(row["judge_covered"] for row in rows),
            "judge_total": sum(len((row.get("judge_coverage") or {}).get("points") or [])
                               for row in rows),
        }

    v1, v3 = totals["v1"], totals["v3"]
    claim_ratio = (v3["claims_total"] / baseline["claims_total"]
                   if baseline["claims_total"] else None)
    judge_ratio = (v3["judge_ms_p95"] / baseline["judge_ms_p95"]
                   if baseline["judge_ms_p95"] else None)
    gates = {
        "answered_not_dropped": v3["answered"] >= baseline["answered"] == 15,
        "claims_within_1_5x": claim_ratio is not None and claim_ratio <= 1.5,
        "judge_p95_within_1_3x": judge_ratio is not None and judge_ratio <= 1.3,
        "judge_coverage_up_3": v3["judge_covered"] >= baseline["judge_covered"] + 3,
        "support_rate_not_down": (
            v3["support_rate"] is not None and baseline["support_rate"] is not None
            and v3["support_rate"] >= baseline["support_rate"]
        ),
    }
    gates["all_pass"] = all(gates.values())
    return totals, {
        "claim_ratio_vs_original": round(claim_ratio, 4) if claim_ratio is not None else None,
        "judge_p95_ratio_vs_original": round(judge_ratio, 4) if judge_ratio is not None else None,
        **gates,
        "diagnostics": {
            "replay_v1_answered_15": v1["answered"] == 15,
            "term_coverage_up_3": v3["term_covered"] >= baseline["term_covered"] + 3,
        },
    }


def point_rows(cases):
    by_qid = {case["qid"]: case for case in cases}
    result = []
    for qid, index in POINTS:
        if qid not in by_qid:
            continue
        case = by_qid[qid]
        v1 = case["variants"]["v1"]
        v3 = case["variants"]["v3"]
        v1_judge = (v1.get("judge_coverage") or {}).get("points") or []
        v3_judge = (v3.get("judge_coverage") or {}).get("points") or []
        v1_term = v1.get("term_points") or []
        v3_term = v3.get("term_points") or []
        result.append({
            "qid": qid,
            "point_index": index,
            "key_point": case["key_points"][index - 1],
            "v1_written": bool(index - 1 < len(v1_judge) and v1_judge[index - 1]),
            "v3_written": bool(index - 1 < len(v3_judge) and v3_judge[index - 1]),
            "v1_term_written": bool(index - 1 < len(v1_term) and v1_term[index - 1].get("covered")),
            "v3_term_written": bool(index - 1 < len(v3_term) and v3_term[index - 1].get("covered")),
            "v1_answer": v1.get("answer"),
            "v3_answer": v3.get("answer"),
        })
    return result


def write_prompt():
    temporary = PROMPT.with_suffix(".txt.tmp")
    temporary.write_text(V3_SYSTEM, encoding="utf-8")
    os.replace(temporary, PROMPT)


def write_text(path, text):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def write_report(payload):
    summary = payload["summary"]
    gates = payload["gates"]
    v1, v3, base = summary["v1"], summary["v3"], summary["baseline"]
    point_lift = sum(
        1 for point in payload["point_comparison"]
        if point["v3_written"] and not point["v1_written"]
    )
    lines = [
        "# H38-B 报告：prompt v1/v3 离线 A/B",
        f"结论：未通过；同 query、同 citations，仅替换生成 system prompt；不上在线 A/B。",
        f"answered：原始 answered 子集 {base['answered']}/15（全 18 为 15/18），v1 重放 {v1['answered']}/15，v3 {v3['answered']}/15。",
        f"覆盖：term {base['term_covered']}/{base['term_total']}→{v3['term_covered']}/{v3['term_total']}；judge {base['judge_covered']}/{base['judge_total']}→{v3['judge_covered']}/{v3['judge_total']}；6 个真实缺口点改善 {point_lift}/6。",
        f"claims：原始 {base['claims_total']}→v3 {v3['claims_total']}（×{gates['claim_ratio_vs_original']}；v1 重放 {v1['claims_total']}→v3 ×{round(v3['claims_total']/v1['claims_total'],4)}）。",
        f"支持率：{base['support_rate']:.4f}→{v3['support_rate']:.4f}；答案长度均值 {base['answer_len_mean']}→{v3['answer_len_mean']}。",
        f"judge P95：{base['judge_ms_p95']}→{v3['judge_ms_p95']} ms（×{gates['judge_p95_ratio_vs_original']}；v1 重放 {v1['judge_ms_p95']} ms）。",
        "硬门槛：" + "；".join(
            f"{key}={'PASS' if gates[key] else 'FAIL'}"
            for key in ("answered_not_dropped", "claims_within_1_5x",
                        "judge_p95_within_1_3x", "judge_coverage_up_3",
                        "support_rate_not_down", "all_pass")
        ),
    ]
    for point in payload["point_comparison"]:
        lines.append(
            f"{point['qid']} p{point['point_index']}：judge {point['v1_written']}→{point['v3_written']}；"
            f"term {point['v1_term_written']}→{point['v3_term_written']}。"
        )
    lines.append("复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h38b_ab.py`")
    write_text(REPORT, "\n".join(lines) + "\n")


def write_next(payload):
    gates = payload["gates"]
    if gates["all_pass"]:
        status = "离线门槛通过；下一步仅 5 条在线 A/B（dev-009/002/005/010/016），不直接全量。"
        command = "启动 8765 后跑 `~/search3_venv/bin/python -B rag/answer/h38b_online.py`（脚本待建）。"
    else:
        status = "离线门槛未通过；停止，不上在线，server 保持 v1 prompt。"
        command = "若继续，只能另立 H38-C（需授权）；先看 `rag/answer/h38b_ab.json` 的 gates 与 6 点表，不得直接改 server。"
    text = (
        "# NEXT：H38-B 续接\n"
        f"- 状态：{status}\n"
        f"- v3 仅加一句：{ADDED_RULE}\n"
        f"- 复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h38b_ab.py`\n"
        f"- 下一步：{command}\n"
        "- 红线：不改检索/排序/索引/sidecar/judge prompt；不读 test。\n"
    )
    write_text(NEXT, text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args()
    if not (os.environ.get("RAG_LLM_API_KEY") and os.environ.get("RAG_LLM_BASE_URL")
            and os.environ.get("RAG_LLM_MODEL")):
        raise SystemExit("missing RAG_LLM_* environment; source ~/.config/rag_llm.env")

    write_prompt()
    rows = load_cases(args.limit)
    existing = {}
    if OUT.exists() and not args.fresh:
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
            existing = {case["qid"]: case for case in previous.get("cases", [])}
        except Exception:
            existing = {}

    cases = []
    for row in rows:
        qid = row["qid"]
        cached = existing.get(qid)
        if cached and all(
            cached.get("variants", {}).get(name, {}).get("final_status")
            for name in ("v1", "v3")
        ):
            cases.append(cached)
            continue
        citations = (row.get("response") or {}).get("citations") or []
        variants = {}
        for name, prompt in (("v1", V1_SYSTEM), ("v3", V3_SYSTEM)):
            generation = run_generation(row["query"], citations, prompt, name)
            variants[name] = measure_variant(row, generation)
        cases.append({
            "qid": qid,
            "query": row["query"],
            "key_points": row.get("key_points") or [],
            "citations": citations,
            "variants": variants,
        })
        payload = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "source": {
                "answers": "rag/e1/e1b_answers.jsonl",
                "server_sha256": "126a1f57d1228874aa147eb91c7d24eddd1be3d80d38b8b3ee357e779665ea66",
                "v1_prompt": V1_SYSTEM,
                "v3_prompt": V3_SYSTEM,
                "prompt_v3_sha256": __import__("hashlib").sha256(
                    V3_SYSTEM.encode("utf-8")).hexdigest(),
            },
            "cases": cases,
            "complete": len(cases) == 15,
        }
        save(payload)

    baseline = load_baseline()
    totals, gates = summarize(cases, baseline)
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "answers": "rag/e1/e1b_answers.jsonl",
            "server_sha256": "126a1f57d1228874aa147eb91c7d24eddd1be3d80d38b8b3ee357e779665ea66",
            "v1_prompt": V1_SYSTEM,
            "v3_prompt": V3_SYSTEM,
            "prompt_v3_sha256": __import__("hashlib").sha256(
                V3_SYSTEM.encode("utf-8")).hexdigest(),
        },
        "sample": {"answered_rows": len(rows), "seed": "n/a (all 15 answered)"},
        "method": {
            "retrieval": "reuse e1b_answers citations; no retrieval call",
            "generation": "same model/temperature0/server call_llm; only system prompt differs",
            "judge": "server.verify_answer for support; e1b_run.coverage_call for key points",
        },
        "summary": {**totals, "baseline": baseline},
        "gates": gates,
        "point_comparison": point_rows(cases),
        "cases": cases,
        "complete": len(cases) == 15,
        "online_ab": None,
    }
    payload["summary"]["target_points_improved"] = sum(
        1 for point in payload["point_comparison"]
        if point["v3_written"] and not point["v1_written"]
    )
    save(payload)
    write_report(payload)
    write_next(payload)
    print(json.dumps({
        "complete": payload["complete"],
        "gates": gates,
        "v1": totals["v1"],
        "v3": totals["v3"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
