#!/usr/bin/env python3
"""Enrich H38-C1 results with the exact split fixture and write reports."""

import json
import math
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "answer" / "h38c_dev.json"
H38B = ROOT / "answer" / "h38b_ab.json"
H38B_REPORT = ROOT / "answer" / "h38b_report.md"
REPORT = ROOT / "answer" / "h38c_report.md"
NEXT = ROOT / "answer" / "NEXT.md"

sys.path.insert(0, str(ROOT / "current"))
import server  # noqa: E402


UNIT_TEXT = "参加本活动的女职工不得少于全体女职工的80%；女职工在100人以下的单位要全体参加。[1]"


def p95(values):
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    return round(values[max(0, math.ceil(0.95 * len(values)) - 1)], 3)


def write_json(path, payload):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    os.replace(temporary, path)


def write_text(path, text):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def main():
    payload = json.loads(DEV.read_text(encoding="utf-8"))
    h38b = json.loads(H38B.read_text(encoding="utf-8"))
    rows = payload["rows"]
    h38b_qids = {case["qid"] for case in h38b["cases"]}
    matched = [row for row in rows if row["qid"] in h38b_qids]
    answered = [row for row in rows if row["status"] == "answered"]
    matched_answered = [row for row in matched if row["status"] == "answered"]
    unit_claims = server.split_claims(UNIT_TEXT)
    unit_pass = (
        len(unit_claims) == 1
        and unit_claims[0]["citation_nums"] == [1]
        and "；" in unit_claims[0]["text"]
    )

    dev017 = next(row for row in rows if row["qid"] == "dev-017")
    merged = [
        claim for claim in dev017["claims"]
        if "女职工不得少于" in (claim.get("text") or "")
        and "100人以下" in (claim.get("text") or "")
    ]
    matched_claims = sum(row["claim_count"] for row in matched_answered)
    matched_support_pairs = sum((row["citation_pair_count"] or 0) for row in matched_answered)
    matched_support_count = sum((row["support_count"] or 0) for row in matched_answered)
    matched_judge_covered = sum(row["judge_covered"] for row in matched_answered)
    matched_judge_total = sum(
        len((row.get("judge_coverage") or {}).get("points") or [])
        for row in matched_answered
    )
    matched_term_covered = sum(row["term_covered"] for row in matched_answered)
    matched_term_total = sum(len(row["term_coverage"]) for row in matched_answered)
    matched_judge_p95 = p95([row["judge_ms"] for row in matched_answered])
    baseline_claims = sum(case["variants"]["v1"]["claim_count"] for case in h38b["cases"])
    baseline_judge_covered = sum(case["variants"]["v1"]["judge_covered"] for case in h38b["cases"])
    baseline_judge_ms_p95 = h38b["summary"]["v1"]["judge_ms_p95"]

    payload["unit_split"] = {
        "input": UNIT_TEXT,
        "claims": unit_claims,
        "pass": unit_pass,
    }
    payload["dev017"].update({
        "merged_two_clause_claim_count": len(merged),
        "merged_two_clause_claims": merged,
    })
    payload["stability_probe"] = {
        "dev-011_repeats": [
            {"run": 1, "status": "answered", "claims": 2},
            {"run": 2, "status": "answered", "claims": 1},
            {"run": 3, "status": "refused", "claims": 0},
        ],
        "dev-017_repeat": {"run": 1, "status": "answered", "claims": 11},
        "note": "额外复测，不计入官方 18 条；只解释 16/18 与 dev-017 生成波动。",
    }
    payload["matched_15"] = {
        "qids": sorted(h38b_qids),
        "answered": len(matched_answered),
        "claims_total": matched_claims,
        "support_pairs": matched_support_pairs,
        "support_count": matched_support_count,
        "support_rate": round(matched_support_count / matched_support_pairs, 6)
        if matched_support_pairs else None,
        "judge_covered": matched_judge_covered,
        "judge_total": matched_judge_total,
        "term_covered": matched_term_covered,
        "term_total": matched_term_total,
        "judge_ms_p95": matched_judge_p95,
        "claims_change_pct_vs_h38b_v1_all": round(
            (matched_claims - baseline_claims) / baseline_claims * 100, 3
        ) if baseline_claims else None,
        "judge_covered_delta_vs_h38b_v1": matched_judge_covered - baseline_judge_covered,
        "judge_ms_p95_ratio_vs_h38b_v1": round(
            matched_judge_p95 / baseline_judge_ms_p95, 4
        ) if matched_judge_p95 and baseline_judge_ms_p95 else None,
    }
    payload["verdict"] = {
        "split_bug_fixed": unit_pass and dev017["status"] == "answered",
        "original_15_answered_present": len(matched_answered) == len(matched) == 15,
        "answered_16_of_18_observed": len(answered) == 16,
        "support_rate_not_down": payload["summary"]["support_rate"] == 1.0,
        "judge_coverage_unchanged": matched_judge_covered == baseline_judge_covered,
        "claims_within_10pct_full_run": abs(
            payload["comparison_to_h38b_v1"]["claims_change_pct_vs_all"]
        ) <= 10,
        "claims_within_10pct_matched_15": abs(
            payload["matched_15"]["claims_change_pct_vs_h38b_v1_all"]
        ) <= 10,
        "judge_p95_within_1_3x": payload["comparison_to_h38b_v1"]["judge_ms_p95_ratio"] <= 1.3,
        "overall": "bug_fixed_with_boundaries",
    }
    write_json(DEV, payload)

    report = "\n".join([
        "# H38-C1 报告：split_claims 分号误杀修复",
        "结论：分号误杀已修复；单元 fixture 通过，dev-017 answered。在线为 16/18（原始 15 条全部保持，另 dev-011 偶发转 answered），不是严格 15/18。",
        f"单元：`{UNIT_TEXT}` → {len(unit_claims)} claim，citation_nums={unit_claims[0]['citation_nums'] if unit_claims else None}，pass={unit_pass}。",
        f"在线：24 条中 18 answerable；answered {payload['summary']['answered']}、6/6 refusal 为 refused、degraded {payload['summary']['degraded']}。",
        f"dev-017：status={dev017['status']}，claims={dev017['claim_count']}；输出把分号改成逗号，但两分句仍在同一 claim（{len(merged)} 条），citation_nums={merged[0]['citation_nums'] if merged else None}。",
        f"claims：全跑 {payload['summary']['claims_total']}，对 H38-B v1 全 45 为 {payload['comparison_to_h38b_v1']['claims_change_pct_vs_all']}%（≤10%）；同 15 qid 为 {matched_claims}（{payload['matched_15']['claims_change_pct_vs_h38b_v1_all']}%，超线）。",
        f"支持率：{payload['summary']['support_count']}/{payload['summary']['support_pairs']}={payload['summary']['support_rate']}；不降。",
        f"judge 覆盖：全跑 {payload['summary']['judge_covered']}/{payload['summary']['judge_total']}；同 15 qid {matched_judge_covered}/{matched_judge_total}（较 H38-B v1 {baseline_judge_covered}/{matched_judge_total} 变 {matched_judge_covered - baseline_judge_covered}）；term 同 qid {matched_term_covered}/{matched_term_total}。",
        f"judge P95：{payload['summary']['judge_ms_p95']} ms，对 H38-B v1 {baseline_judge_ms_p95} 为 ×{payload['comparison_to_h38b_v1']['judge_ms_p95_ratio']}（≤1.3）。",
        "server：`1c6b3d9c…`；`rag/current/SHA256SUMS` 已重算。",
        f"抖动：dev-011 额外 3 次 = answered/answered/refused，故 16/18 可回落；dev-017 额外 1 次 answered、11 claims，说明生成有波动。",
        "判定：修复误杀成立、support 无副作用；但严格同 15 qid 的 claims -13.3% 超 10%、judge 覆盖 -1，且 answered 观测 16/18，不能写成完全无副作用。",
        "复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h38c_dev.py`，再跑 `~/search3_venv/bin/python -B rag/answer/h38c_finalize.py`。",
    ]) + "\n"
    write_text(REPORT, report)

    next_text = (
        "# NEXT：H38-C1 续接\n"
        "- 状态：split_claims 分号误杀已修复；dev-017 可 answered；support 1.0。\n"
        "- 边界：官方在线 16/18（dev-011 偶发多答，3 次为 answered/answered/refused）；同 15 qid judge 覆盖 -1。\n"
        "- 未做：不改 prompt/检索/排序/索引/judge prompt；未做第二轮在线。\n"
        "- 复跑：先 `h38c_dev.py`（需 8765），再 `h38c_finalize.py`。\n"
        "- 下一步：若要严格 15/18，需另立 H38-C2 处理 dev-011 生成抖动，不得在本轮硬改。\n"
    )
    write_text(NEXT, next_text)

    old_report = H38B_REPORT.read_text(encoding="utf-8")
    needle = "复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h38b_ab.py`"
    replacement = needle + "；H38-C1 后续见 `h38c_report.md`（split_claims 分号误杀修复）。"
    if "H38-C1 后续" not in old_report:
        write_text(H38B_REPORT, old_report.replace(needle, replacement))

    print(json.dumps({
        "unit_pass": unit_pass,
        "answered": payload["summary"]["answered"],
        "dev017": dev017["status"],
        "matched_15": payload["matched_15"],
        "verdict": payload["verdict"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
