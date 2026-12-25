#!/usr/bin/env python3
"""H38-C2 claim-reduction audit; stops before version sync on content loss."""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
H38B = ROOT / "answer" / "h38b_ab.json"
C1 = ROOT / "answer" / "h38c_dev.json"
OUT = ROOT / "answer" / "h38c_audit.json"
REPORT = ROOT / "answer" / "h38c_report.md"
NEXT = ROOT / "answer" / "NEXT.md"

sys.path.insert(0, str(ROOT / "current"))
import server  # noqa: E402


MERGES = [
    {
        "qid": "dev-001",
        "old_claim_id": "c2",
        "new_claim_id": "c1",
        "kind": "semicolon_merge",
        "old_text": "申请者需具备高中及以上学历且年龄为16-24周岁[1]；",
        "new_text": "申请者需遵守国家法律、法规，品德端正，无不良嗜好，容貌端正[1]；需具备高中及以上学历且年龄为16-24周岁[1]；条件优秀者可适当放宽学历要求[1]。",
        "content_preserved": True,
    },
    {
        "qid": "dev-001",
        "old_claim_id": "c3",
        "new_claim_id": "c1",
        "kind": "semicolon_merge",
        "old_text": "条件优秀者可适当放宽学历要求[1]。",
        "new_text": "申请者需遵守国家法律、法规，品德端正，无不良嗜好，容貌端正[1]；需具备高中及以上学历且年龄为16-24周岁[1]；条件优秀者可适当放宽学历要求[1]。",
        "content_preserved": True,
    },
    {
        "qid": "dev-015",
        "old_claim_id": "c2",
        "new_claim_id": "c1",
        "kind": "rewrite_merge_not_semicolon",
        "old_text": "两个平台填报的信息应当一致[4]。",
        "new_text": "2025年艺术学院接收推免生的申请方式为：申请人须按教育部规定，并在学院规定的时间内，在我校推免生信息采集系统和教育部“全国推荐免试攻读研究生信息公开暨管理服务系统”（推免服务系统，网址:http://yz.chsi.com.cn/tm）两个平台填报报考信息，完成网上报名、缴纳复试费，两个平台填报的信息应当一致。",
        "content_preserved": True,
    },
    {
        "qid": "dev-015",
        "old_claim_id": "c4",
        "new_claim_id": "c2",
        "kind": "rewrite_merge_not_semicolon",
        "old_text": "申请人应及时关注我校研究生招生网、微信订阅号以及各院系网站通知[4]。",
        "new_text": "系统开通和填报时间由学院另行通知，申请人应及时关注我校研究生招生网、微信订阅号以及各院系网站通知。",
        "content_preserved": True,
    },
    {
        "qid": "dev-017",
        "old_claim_id": "c4",
        "new_claim_id": "c3",
        "kind": "semicolon_merge",
        "old_text": "参加本活动的女职工不得少于全体女职工的80%；",
        "new_text": "参加本活动的女职工不得少于全体女职工的80%，女职工在100人以下的单位要全体参加 [1]。",
        "content_preserved": True,
    },
    {
        "qid": "dev-017",
        "old_claim_id": "c8",
        "new_claim_id": "c6",
        "kind": "semicolon_merge",
        "old_text": "在互助保障期内会员最多参加两份本活动，超出份数视为无效；",
        "new_text": "在互助保障期内会员最多参加两份本活动，超出份数视为无效 [2]。",
        "content_preserved": True,
    },
]

LOSSES = [
    {
        "qid": "dev-017",
        "old_claim_id": "c10",
        "old_text": "对已参加活动的单位，本保障期内新增人员参加活动原则上将在下一保障期本单位续保时统一办理。",
        "content_preserved": False,
        "judge_point": 1,
    },
    {
        "qid": "dev-017",
        "old_claim_id": "c11",
        "old_text": "本活动保障期为一年，期满续保另办手续。",
        "content_preserved": False,
        "judge_point": None,
    },
]


def write_text(path, text):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def main():
    h38b = json.loads(H38B.read_text(encoding="utf-8"))
    c1 = json.loads(C1.read_text(encoding="utf-8"))
    hmap = {case["qid"]: case["variants"]["v1"] for case in h38b["cases"]}
    cmap = {row["qid"]: row for row in c1["rows"]}
    per_qid = []
    pure_old = pure_new = 0
    for qid in sorted(hmap):
        old = hmap[qid]
        new = cmap[qid]
        old_answer = old.get("answer") or ""
        pure_new_count = len(server.split_claims(old_answer)) if old_answer else 0
        pure_old += old["claim_count"]
        pure_new += pure_new_count
        per_qid.append({
            "qid": qid,
            "h38b_v1_claims": old["claim_count"],
            "h38c1_claims": new["claim_count"],
            "delta": new["claim_count"] - old["claim_count"],
            "old_claim_texts": [claim.get("text") for claim in old.get("claims") or []],
            "new_claim_texts": [claim.get("text") for claim in new.get("claims") or []],
            "h38b_answer_resplit_with_new_splitter": pure_new_count,
        })

    dev017_old = hmap["dev-017"].get("judge_coverage") or {}
    dev017_new = cmap["dev-017"].get("judge_coverage") or {}
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "stopped_content_loss",
        "stop_reason": "dev-017 两条原始 claim 整段消失；按任务红线停止，未同步 VERSION/MANIFEST。",
        "totals": {
            "h38b_v1_all_claims": sum(row["h38b_v1_claims"] for row in per_qid),
            "h38c1_matched_15_claims": sum(row["h38c1_claims"] for row in per_qid),
            "net_delta": sum(row["delta"] for row in per_qid),
            "merge_events": len(MERGES),
            "content_losses": len(LOSSES),
            "additions": {
                "dev-002": 1,
                "dev-014": 1,
            },
        },
        "pure_splitter_isolation": {
            "method": "apply current split_claims to H38-B v1 answer text",
            "old_claims": pure_old,
            "new_claims": pure_new,
            "delta": pure_new - pure_old,
            "content_loss": False,
        },
        "merge_events": MERGES,
        "content_losses": LOSSES,
        "judge_delta": {
            "qid": "dev-017",
            "h38b_points": dev017_old.get("points"),
            "h38c1_points": dev017_new.get("points"),
            "missing_point_index": 1,
            "missing_point_text": "对已参加活动的单位，本保障期内新增人员参加活动原则上将在下一保障期本单位续保时统一办理。",
            "is_real_loss": True,
            "note": "不是 dev-010 抖动；dev-010 两版均为 [true,true,false]。",
        },
        "partial_trim_not_counted_as_loss": {
            "qid": "dev-017",
            "old_claim_id": "c1",
            "detail": "旧 claim 含年龄16-60/身体健康/成为会员等限定，新 claim 缩减为“符合条件的在职女职工”，claim 数未减但内容变短。",
        },
        "regression": {
            "answered": c1["summary"]["answered"],
            "answerable": c1["summary"]["answerable"],
            "support_rate": c1["summary"]["support_rate"],
            "judge_ms_p95": c1["summary"]["judge_ms_p95"],
            "judge_p95_ratio_vs_h38b_v1": c1["comparison_to_h38b_v1"]["judge_ms_p95_ratio"],
        },
        "version_sync": {
            "manifest_updated": False,
            "version_updated": False,
            "reason": "stopped on content loss",
        },
        "boundary_record": "跨引用分号（事实A[1]；事实B[2]）会被整句送两个引用，partial 时仍可能 unsupported；本轮不复杂化。",
        "per_qid": per_qid,
    }
    temporary = OUT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    os.replace(temporary, OUT)

    report = "\n".join([
        "# H38-C1/C2 报告：分号修复与 claims 审计",
        "结论：split_claims 修复成立；C2 审计发现 dev-017 两条整段内容消失，按红线停止，未改 VERSION/MANIFEST。",
        f"C1：单元分号句 → 1 claim [1]；在线 {c1['summary']['answered']}/18 answered，dev-017 answered，support {c1['summary']['support_rate']}，judge P95 ×{c1['comparison_to_h38b_v1']['judge_ms_p95_ratio']}。",
        f"C1 边界：同 15 qid claims 39 vs 45（-13.3%），judge 覆盖 23/45 vs 24/45（-1）；dev-011 偶发 answered。",
        f"C2 净变化：H38-B v1 45 → C1 同 15 qid 39（-6）；6 个合并，2 个整段消失。",
        "合并1 dev-001 c2→c1：申请者需具备高中及以上学历且年龄为16-24周岁[1]；",
        "合并2 dev-001 c3→c1：条件优秀者可适当放宽学历要求[1]。",
        "合并3 dev-015 c2→c1：两个平台填报的信息应当一致[4]。",
        "合并4 dev-015 c4→c2：申请人应及时关注我校研究生招生网、微信订阅号以及各院系网站通知[4]。",
        "合并5 dev-017 c4→c3：参加本活动的女职工不得少于全体女职工的80%；",
        "合并6 dev-017 c8→c6：在互助保障期内会员最多参加两份本活动，超出份数视为无效；",
        "丢失1 dev-017 c10：对已参加活动的单位，本保障期内新增人员参加活动原则上将在下一保障期本单位续保时统一办理。",
        "丢失2 dev-017 c11：本活动保障期为一年，期满续保另办手续。",
        "judge -1：正是 dev-017 p1（c10），不是 dev-010 抖动；dev-010 两版均 [true,true,false]。",
        "边界：跨引用分号（事实A[1]；事实B[2]）整句送两个引用，partial 时仍可能 unsupported，本轮不复杂化；隔离：旧原文改用新 splitter 45→41（-4，仅合并不丢失），线上额外减少来自生成；VERSION/MANIFEST 未改。",
    ]) + "\n"
    write_text(REPORT, report)

    write_text(NEXT, "\n".join([
        "# NEXT：H38-C2 阻断",
        "- 状态：claims 合并审计发现 dev-017 c10/c11 整段消失；按红线停止，未升 VERSION/MANIFEST。",
        "- 证据：`rag/answer/h38c_audit.json`；judge -1 对应 dev-017 p1，不是 dev-010。",
        "- 下一步：先修/重跑 dev-017 生成，确保两条续保事实保留；再从 H38-C2 合并审计重跑。",
        "- 复跑：`~/search3_venv/bin/python -B rag/answer/h38c_audit.py`。",
        "- 未改：检索/排序/prompt/judge prompt/索引/sidecar；未读 test。",
    ]) + "\n")

    print(json.dumps({
        "status": result["status"],
        "net": result["totals"]["net_delta"],
        "pure_splitter": result["pure_splitter_isolation"],
        "losses": LOSSES,
        "judge_delta": result["judge_delta"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
