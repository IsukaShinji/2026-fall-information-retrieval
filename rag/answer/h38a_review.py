import json
import os
import random
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ANSWERS = ROOT / "e1" / "e1b_answers.jsonl"
H37 = ROOT / "answer" / "h37_gap.json"
PARA_DB = Path.home() / "search3_work" / "para_index_v1" / "para.sqlite"
OUT_JSON = ROOT / "answer" / "h38a_review.json"
OUT_MD = ROOT / "answer" / "h38a_report.md"
OUT_NEXT = ROOT / "answer" / "NEXT.md"

FIXED = ["dev-009", "dev-018", "dev-007"]
SEED = 20261127

# Manual review decisions. Each missing point is classified only after reading
# the complete citation text and, where needed, the full para row.
REVIEW = {
    "dev-009": {
        "overall": "slice_gap",
        "mixed": True,
        "points": {
            2: {
                "category": "generation_gap",
                "citation_n": 1,
                "rationale": "C1 全文含“三、候场地点：立德楼 910”，答案只写了面试地点 912。",
            },
            3: {
                "category": "slice_gap",
                "citation_n": 1,
                "rationale": "C1 在“四、面试名单及具体面试时间：”处结束；名单主体是相邻 para 614497（740 字），未进入 citation。",
                "next_para_id": 614497,
            },
        },
    },
    "dev-018": {
        "overall": "retrieval_gap",
        "points": {
            2: {
                "category": "retrieval_gap",
                "rationale": "5 条 citation 均不含“考试应在学位授予单位严格按相同专业在校研究生的考试要求和评卷标准进行”；原文在 para 342289/766870/3820723。",
                "gold_para_ids": [342289, 766870, 3820723],
            }
        },
    },
    "dev-007": {
        "overall": "evaluation_noise",
        "points": {
            2: {
                "category": "evaluation_noise",
                "citation_n": 1,
                "rationale": "“祝全体考生考试顺利！”是公告结束语，不是问题要求；电话答案正确。",
            },
            3: {
                "category": "evaluation_noise",
                "citation_n": 2,
                "rationale": "附件、分享、版权与联系地址是页脚模板，不是答案要点；电话答案正确。",
            },
        },
    },
    "dev-002": {
        "overall": "generation_gap",
        "points": {
            3: {
                "category": "generation_gap",
                "citation_n": 1,
                "rationale": "C1 全文含复试过程与迟到 15 分钟规则，答案只写报到时间和抽签。",
            }
        },
    },
    "dev-010": {
        "overall": "generation_gap",
        "points": {
            3: {
                "category": "generation_gap",
                "citation_n": 2,
                "rationale": "C2 全文含专题训练与交传能力描述，答案只写公共课 3 学分、必修课 23 学分；该 KP 偏宽，但按四分类仍属证据已给而未写。",
            }
        },
    },
    "dev-016": {
        "overall": "generation_gap",
        "points": {
            3: {
                "category": "generation_gap",
                "citation_n": 1,
                "rationale": "C1 全文含编程/思维训练与创新要求，答案只写选拔对象与专业调整限制。",
            }
        },
    },
    "dev-015": {
        "overall": "evaluation_noise",
        "points": {
            3: {
                "category": "evaluation_noise",
                "citation_n": 4,
                "rationale": "KP 仅为一个章节标题“（二）复试办法及要求”，query 只问报名方式；属标题残片噪声。",
            }
        },
    },
    "dev-005": {
        "overall": "generation_gap",
        "points": {
            2: {
                "category": "generation_gap",
                "citation_n": 2,
                "rationale": "C2 全文含抽签与分组顺序，答案只写 3 月 27 日 9:00-10:00 报到。",
            },
            3: {
                "category": "generation_gap",
                "citation_n": 2,
                "rationale": "C2 全文含复试过程与迟到规则（仅空白差异），答案只写报到时间。",
            },
        },
    },
}


def norm(text):
    return re.sub(r"\s+", "", text or "")


def load_answers():
    return {
        row["qid"]: row
        for row in (json.loads(line) for line in ANSWERS.open(encoding="utf-8"))
    }


def choose_random(per_query):
    candidates = [
        row["qid"]
        for row in per_query
        if row["band"] in ("partial", "low")
        and row["missing_count"] > 0
        and row["qid"] not in FIXED
    ]
    return random.Random(SEED).sample(candidates, 5)


def citation_rows(row):
    result = []
    for citation in (row.get("response") or {}).get("citations") or []:
        text = citation.get("text") or ""
        result.append(
            {
                "n": citation.get("n"),
                "para_id": citation.get("para_id"),
                "sha1": citation.get("sha1"),
                "title": citation.get("title"),
                "length": len(text),
                "text": text,
            }
        )
    return result


def h37_missing(h37):
    return {(item["qid"], item["point_index"]): item for item in h37["missing_points"]}


def para_rows(conn, para_ids):
    if not para_ids:
        return {}
    marks = ",".join("?" for _ in para_ids)
    rows = conn.execute(
        f"SELECT para_id,sha1,title,char_start,char_end,length(text),text "
        f"FROM para WHERE para_id IN ({marks})",
        tuple(para_ids),
    ).fetchall()
    return {
        row[0]: {
            "para_id": row[0],
            "sha1": row[1],
            "title": row[2],
            "char_start": row[3],
            "char_end": row[4],
            "length": row[5],
            "text": row[6],
        }
        for row in rows
    }


def build_case(qid, row, h37_by_key, h37_queries, conn):
    citations = citation_rows(row)
    review = REVIEW[qid]
    points = []
    for index, key_point in enumerate(row.get("key_points") or [], 1):
        judge_points = (row.get("judge_coverage") or {}).get("points") or []
        if index - 1 < len(judge_points) and judge_points[index - 1]:
            continue
        decision = review["points"].get(index)
        if decision is None:
            raise RuntimeError(f"缺少人工判定: {qid} p{index}")

        evidence = None
        if decision.get("citation_n"):
            evidence = next(
                (item for item in citations if item["n"] == decision["citation_n"]),
                None,
            )
        point = {
            "point_index": index,
            "key_point_full": key_point,
            "h37_cause": h37_by_key[(qid, index)]["cause"],
            "category": decision["category"],
            "rationale": decision["rationale"],
            "exact_in_best_citation": bool(
                evidence and key_point in evidence["text"]
            ),
            "normalized_in_best_citation": bool(
                evidence and norm(key_point) in norm(evidence["text"])
            ),
            "best_citation": evidence,
        }
        if decision.get("gold_para_ids"):
            point["gold_paras"] = para_rows(conn, decision["gold_para_ids"])
        if decision.get("next_para_id"):
            point["adjacent_para"] = para_rows(conn, [decision["next_para_id"]])
        points.append(point)

    return {
        "qid": qid,
        "query": row["query"],
        "band": "partial"
        if sum((row.get("judge_coverage") or {}).get("points") or [])
        / max(1, len(row.get("key_points") or []))
        >= 0.4
        else "low",
        "h37_query_attribution": h37_queries.get(qid),
        "overall_category": review["overall"],
        "mixed_categories": sorted({point["category"] for point in points}),
        "key_points_full": row.get("key_points") or [],
        "judge_points": (row.get("judge_coverage") or {}).get("points") or [],
        "answer": (row.get("response") or {}).get("answer"),
        "citations_full": citations,
        "missing_points_review": points,
    }


def pct(count, total):
    return round(count / total * 100, 2) if total else 0.0


def main():
    answers = load_answers()
    h37 = json.loads(H37.read_text(encoding="utf-8"))
    random_five = choose_random(h37["per_query"])
    selected = FIXED + random_five
    h37_by_key = h37_missing(h37)
    h37_queries = {row["qid"]: row["query_attribution"] for row in h37["per_query"]}
    conn = sqlite3.connect(f"file:{PARA_DB}?mode=ro", uri=True)
    try:
        cases = [
            build_case(qid, answers[qid], h37_by_key, h37_queries, conn)
            for qid in selected
        ]
    finally:
        conn.close()

    query_counts = Counter(case["overall_category"] for case in cases)
    point_counts = Counter(
        point["category"]
        for case in cases
        for point in case["missing_points_review"]
    )
    query_total = len(cases)
    point_total = sum(point_counts.values())
    categories = [
        "generation_gap",
        "slice_gap",
        "retrieval_gap",
        "evaluation_noise",
    ]
    query_pct = {key: pct(query_counts[key], query_total) for key in categories}
    point_pct = {key: pct(point_counts[key], point_total) for key in categories}
    changed = sum(
        1
        for case in cases
        for point in case["missing_points_review"]
        if point["category"] != point["h37_cause"]
    )

    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "answers": "rag/e1/e1b_answers.jsonl",
            "h37": "rag/answer/h37_gap.json",
            "para_db": "~/search3_work/para_index_v1/para.sqlite",
        },
        "sample": {
            "fixed": FIXED,
            "random_seed": SEED,
            "random": random_five,
            "selected": selected,
        },
        "method": {
            "scope": "H37 的 3 条重点 + 剩余 partial/low 随机 5 条；不是 13 条全量",
            "citation_rule": "完整 citation 文本逐字比对，不使用前 200 字摘要",
            "classification": {
                "generation_gap": "证据完整在 citation 内，答案未写",
                "slice_gap": "citation 在关键处结束/截断，内容落在相邻段",
                "retrieval_gap": "citation 不含 gold 内容",
                "evaluation_noise": "模板、页脚、结束语、标题残片等非答案要求",
            },
        },
        "summary": {
            "by_query": {key: query_counts[key] for key in categories},
            "by_query_pct": query_pct,
            "by_point": {key: point_counts[key] for key in categories},
            "by_point_pct": point_pct,
            "query_total": query_total,
            "point_total": point_total,
            "changed_from_h37_points": changed,
            "h37_100pct_generation_claim_valid": False,
            "threshold_met": (
                query_counts["slice_gap"]
                + query_counts["retrieval_gap"]
                + query_counts["evaluation_noise"]
                >= 3
            ),
        },
        "cases": cases,
    }

    temporary = OUT_JSON.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary, OUT_JSON)

    report = """# H38-A 报告：H37 归因复核（8 条）
结论：H37“100% 生成缺口”不成立。8 条抽检 query 级：生成 4/8（50.0%）、切片 1/8（12.5%）、检索 1/8（12.5%）、噪声 2/8（25.0%）。
点级：11 个缺失点中生成 6（54.55%）、切片 1（9.09%）、检索 1（9.09%）、噪声 3（27.27%）；非生成合计 5 点、4 条，达到 ≥3 条阈值。
dev-009：p2 候场地点原文在 C1，答案漏写=生成；p3 名单在 C1 的 161 字处断开，后续 para 614497（740 字）未进 citation=切片；该条 overall 记切片（混合）。
dev-018：p2“评卷标准”原文在 para 342289/766870/3820723，5 条 citation 均无=检索缺口，不是生成。
dev-007：p2“祝全体考生…”与 p3 附件/版权页脚均非答案要求=2 点噪声；电话答案本身正确。
dev-002：p3 复试过程/迟到规则原文在 C1，答案未写=生成。
dev-010：p3 课程训练描述原文在 C2，答案只写 3/23 学分=生成（KP 偏宽，但仍按四分类计入生成）。
dev-016：p3 训练/创新要求原文在 C1，答案只写选拔对象与限制=生成。
dev-015：p3 仅为“（二）复试办法及要求”标题残片，且 query 只问报名方式=噪声。
dev-005：p2 抽签、p3 复试过程/迟到规则原文在 C2，答案只写报到时间=2 点生成。
失败：无。H37 中本批 11 点有 6 点维持生成、5 点改判（切片 1、检索 1、噪声 3）。
复跑：`~/search3_venv/bin/python -B rag/answer/h38a_review.py`；证据全文见 `rag/answer/h38a_review.json`。
"""
    temporary = OUT_MD.with_suffix(".md.tmp")
    temporary.write_text(report, encoding="utf-8")
    os.replace(temporary, OUT_MD)

    next_md = """# NEXT：H38-B 续接
- H38-A 已完成：H37 的 100% 生成缺口结论撤回。8 条 query 级为生成 50.0%、切片 12.5%、检索 12.5%、噪声 25.0%；点级生成 54.55%。
- H38-B prompt 只针对 6 个真实生成点：dev-009 p2、dev-002 p3、dev-005 p2/p3、dev-010 p3、dev-016 p3。
- 不要把切片的 dev-009 p3、检索的 dev-018 p2、噪声的 dev-007 p2/p3 与 dev-015 p3 当作生成缺口。
- A/B 输入：`rag/e1/e1b_answers.jsonl`、`rag/answer/h38a_review.json`；基线为 H38-A 的 8 条。
- 先复核：`~/search3_venv/bin/python -B rag/answer/h38a_review.py`
- 续跑 H38-B（脚本待建）：`~/search3_venv/bin/python -B rag/answer/h38b_prompt_ab.py`；未建前不要改 prompt。
- 验收：只改逐点作答 prompt；生成点覆盖上升，切片/检索/噪声三类不得变化。
"""
    temporary = OUT_NEXT.with_suffix(".md.tmp")
    temporary.write_text(next_md, encoding="utf-8")
    os.replace(temporary, OUT_NEXT)

    print(
        json.dumps(
            {
                "selected": selected,
                "by_query": result["summary"]["by_query"],
                "by_point": result["summary"]["by_point"],
                "changed": changed,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
