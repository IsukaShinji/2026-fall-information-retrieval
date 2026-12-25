#!/usr/bin/env python3
"""Build E2b-3 archives from E2b-1 items and completed human labels."""

import csv
import json
import os
from collections import Counter
from pathlib import Path

import kappa_eval as ke


BASE = Path(__file__).resolve().parent
DISAGREEMENT_FIELDS = [
    "item_id", "task", "qid", "split", "human_label",
    "judge_label", "query", "claim_or_point",
]

TIME_REVIEW = {
    "C-0031": (
        "true_time_sensitivity", "test-007",
        "答案给 2021-09-30，问句未写年份；旧通知被直接当作当前答案。",
    ),
    "C-0032": (
        "true_time_sensitivity", "test-008",
        "答案给 11 月 16 日，未说明年份或适用学期。",
    ),
    "C-0034": (
        "annotation_conflict", "test-010",
        "问句明确写 2013-2014 学年，答案同年份；人工拒答与 gold answerable=True 冲突。",
    ),
    "C-0036": (
        "annotation_conflict", "test-012",
        "问句明确写 2023-2024 学年，答案同年份；人工拒答与 gold answerable=True 冲突。",
    ),
    "C-0015": (
        "pending_review", "dev-015",
        "问 2025 推免方式，top 证据标题为 2015/2021；是否缺少当年文件待核。",
    ),
    "C-0017": (
        "pending_review", "dev-017",
        "流程类问题无年份；人工拒答理由未在样本记录中说明。",
    ),
    "C-0018": (
        "pending_review", "dev-018",
        "政策要求类问题无年份；证据无明显失效标记，需核对拒答口径。",
    ),
    "C-0027": (
        "pending_review", "test-003",
        "问 2026 电话，top 证据含 2026 复试方案；人工拒答与 gold 冲突待核。",
    ),
}


def write_csv(path, fields, rows):
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})
    os.replace(tmp, path)


def write_json(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def md_table(matrix, classes):
    lines = [
        "| 人工 \\ 机器 | " + " | ".join(classes) + " |",
        "|---|" + "|".join("---:" for _ in classes) + "|",
    ]
    for human in classes:
        values = [matrix.get(human, {}).get(judge, 0) for judge in classes]
        lines.append("| " + human + " | " + " | ".join(str(value) for value in values) + " |")
    return "\n".join(lines)


def main():
    items = ke.read_jsonl(BASE / "kappa_items.jsonl")
    item_ids = ke.validate_items(items)
    labels = ke.load_labels(BASE / "kappa_labels.json", item_ids)
    for item in items:
        if labels[item["item_id"]]["label"] not in ke.ALLOWED[item["task"]]:
            raise ValueError(f"invalid human label for {item['item_id']}")

    result = ke.evaluate(items, labels)
    disagreements = ke.disagreement_rows(items, labels)
    by_task = Counter(row["task"] for row in disagreements)
    bd_rows = [row for row in disagreements if row["task"] in {"B", "D"}]
    c_rows = [row for row in disagreements if row["task"] == "C"]

    ke.write_disagreements(BASE / "kappa_disagreements.csv", disagreements)
    write_csv(BASE / "e2b3_disagreements_bd_29.csv", DISAGREEMENT_FIELDS, bd_rows)
    write_csv(BASE / "e2b3_disagreements_c_9.csv", DISAGREEMENT_FIELDS, c_rows)

    by_id = {item["item_id"]: item for item in items}
    time_rows = []
    for item_id in ["C-0031", "C-0032", "C-0034", "C-0036",
                    "C-0015", "C-0017", "C-0018", "C-0027"]:
        item = by_id[item_id]
        classification, qid, note = TIME_REVIEW[item_id]
        time_rows.append({
            "item_id": item_id,
            "qid": qid,
            "query": item.get("query", ""),
            "human_label": labels[item_id]["label"],
            "judge_label": item["judge_label"],
            "system_status": item.get("system_status", ""),
            "classification": classification,
            "note": note,
        })
    write_csv(BASE / "e2b3_time_sensitivity_8.csv",
              ["item_id", "qid", "query", "human_label", "judge_label",
               "system_status", "classification", "note"], time_rows)

    task_kappa = {}
    for task, value in result["tasks"].items():
        task_kappa[task] = {
            "n": value["n"],
            "observed_agreement": value["observed_agreement"],
            "kappa": value["kappa"],
            "human_distribution": value["human_distribution"],
            "judge_distribution": value["judge_distribution"],
            "confusion_matrix": value["confusion_matrix"],
        }

    d_classes = ["support", "partial", "contradict", "unrelated"]
    time_counts = Counter(row["classification"] for row in time_rows)
    b_human = result["tasks"]["B"]["human_distribution"].get("covered", 0)
    c_refuse = result["tasks"]["C"]["human_distribution"].get("should_refuse", 0)
    a_support = result["tasks"]["A"]["human_distribution"].get("support", 0)
    d_support = result["tasks"]["D"]["human_distribution"].get("support", 0)

    metrics = {
        "stage": "E2b-3",
        "n_items": len(items),
        "kappa": task_kappa,
        "disagreements": {
            "total": len(disagreements),
            "by_task": {task: by_task.get(task, 0) for task in "ABCD"},
            "bd_29_file": "e2b3_disagreements_bd_29.csv",
            "c_9_file": "e2b3_disagreements_c_9.csv",
            "note": "总分歧 38 = B19 + C9 + D10；B+D 29 条是 E2b-3 的引用/覆盖口径，C 9 条单列。",
        },
        "human_metrics": {
            "B_key_point_coverage": {
                "covered": b_human,
                "n": result["tasks"]["B"]["n"],
                "rate": round(b_human / result["tasks"]["B"]["n"], 6),
            },
            "C_should_refuse": {
                "should_refuse": c_refuse,
                "n": result["tasks"]["C"]["n"],
                "rate": round(c_refuse / result["tasks"]["C"]["n"], 6),
            },
            "citation_support": {
                "A": {"support": a_support, "n": result["tasks"]["A"]["n"]},
                "D": {"support": d_support, "n": result["tasks"]["D"]["n"]},
                "combined_raw_counts": {
                    "support": a_support + d_support,
                    "n": result["tasks"]["A"]["n"] + result["tasks"]["D"]["n"],
                },
                "combined_rate_not_reported": True,
                "note": "A 是自然正例，D 是错配测试；两者组成不同，不合并成单一支持率。",
            },
        },
        "d_confusion_matrix": {
            "classes": d_classes,
            "matrix": result["tasks"]["D"]["confusion_matrix"],
        },
        "time_sensitivity": {
            "answered_under_refusal": len(time_rows),
            "true_time_sensitivity": time_counts.get("true_time_sensitivity", 0),
            "annotation_conflict": time_counts.get("annotation_conflict", 0),
            "pending_review": time_counts.get("pending_review", 0),
            "items": time_rows,
        },
        "judge_usability": {
            "A": "not_applicable",
            "B": "usable_with_leniency_bias",
            "C": "usable_with_under_refusal_bias",
            "D": "not_usable_for_citation_main_conclusion",
        },
        "a_plus_d_balanced_withdrawn": {
            "used": False,
            "raw_tool_kappa": result["balanced_citation"]["kappa"],
            "reason": "A 全为正例，合并会把 κ 抬高到约 0.95，不能解释引用支持可靠性。",
        },
        "known_defects": [
            "时效性欠拒：旧年份文档可被直接当作当前事实回答。",
            "gold 要点含章节标题或操作提示，B-0044、B-0055 已确认。",
            "test-010、test-012 的人工拒答与 answerable gold 冲突，属于标注口径问题。",
            "A 标注全 support、无方差，不能用于 κ 或引用支持主结论。",
            "D 的 judge κ=0.5169，偏宽，不能单独支撑引用支持主结论。",
        ],
        "minimal_fixes_not_implemented": [
            "F 前端只读 URL 或标题中的年份并显示来源年份标签，不改检索与生成。",
            "后续单独实现查询时间过滤/年份抽取，并重新建立验证集；本轮不修改已验证 test。",
            "后续清洗 gold 要点，过滤纯标题、导航和操作提示。",
            "test 已跑完，本轮冻结 prompt、scorer、judge 与索引，不重跑 test。",
        ],
    }
    write_json(BASE / "e2b3_metrics.json", metrics)

    d_matrix = md_table(result["tasks"]["D"]["confusion_matrix"], d_classes)
    time_table = "\n".join(
        f"| {row['qid']} | {row['item_id']} | {row['classification']} | {row['note']} |"
        for row in time_rows
    )
    report = f"""# E2b-3 κ 收口与人工核验（2026-11-21）

## 结论
- B κ=0.6342、C κ=0.6418，均为中等一致；B 偏严，C 偏欠拒。
- D κ=0.5169，未过 0.60，不能作为引用支持主结论；A 无方差，κ 无定义。
- 总分歧 {len(disagreements)} 条：B=19、C=9、D=10。`e2b3_disagreements_bd_29.csv` 为 B+D 29 条，C 的 9 条单列在 `e2b3_disagreements_c_9.csv`。
- 人工口径：B 要点覆盖 {b_human}/{result['tasks']['B']['n']}（{b_human/result['tasks']['B']['n']:.2%}）；C 应拒 {c_refuse}/{result['tasks']['C']['n']}（{c_refuse/result['tasks']['C']['n']:.1%}）。
- 引用支持只分栏报：A {a_support}/100，D {d_support}/50；不合并成单一支持率。

## κ
| 任务 | n | 一致率 | κ | 可用性 |
|---|---:|---:|---:|---|
| A 自然引用 | 100 | 100.0% | 无定义 | 不可用（全 support、无方差） |
| B 要点覆盖 | 102 | 81.4% | 0.6342 | 可用但偏严 |
| C 三态判定 | 48 | 81.3% | 0.6418 | 可用但偏欠拒 |
| D 错配引用 | 50 | 80.0% | 0.5169 | 不可作引用支持主结论 |

A+D 合并 κ={result['balanced_citation']['kappa']:.6f} 已撤回：A 全为正例，合并值无解释力。

## D 混淆矩阵
{d_matrix}

D 的主要错误是把 10 条错配样本中的 3 条判为 support、3 条判为 partial、4 条判为 contradict；judge 比人工更宽。

## 时效欠拒 8 条
- 2 条真缺陷（test-007、test-008）；2 条标注口径冲突（test-010、test-012）；4 条待核（dev-015、dev-017、dev-018、test-003）。
| qid | item_id | 定性 | 说明 |
|---|---|---|---|
{time_table}

## judge 可用性
- B：可用，但 judge 倾向判 not_covered；19 处均为人判 covered、机器判 not_covered。
- C：可用，但存在欠拒；8 处人判 should_refuse、机器判 should_answer，另有 test-011 人判 should_refuse、机器判 should_degrade。
- D：不可用于引用支持主结论；错配样本上机器明显偏宽。
- A：不适用；全为正例且无方差。

## 已知缺陷与最小修复
- 时效性欠拒是真实缺陷：问题无年份时，旧通知可被当作当前事实。最小且不污染已验证指标的修复是 F 前端增加“来源年份”标签，只读 URL/标题；检索期时间过滤另立机制。
- B-0044 的章节标题、B-0055 的操作提示是噪音 gold 要点；后续清洗 gold，不改本轮结果。
- test-010/test-012 是人工口径与 gold 冲突，不计为系统欠拒。
- 本轮不实现时间过滤、不改 prompt/scorer/judge/索引，不重跑 test。

## 归档
- `kappa_labels.json` 已移入 `rag/e2/`；完整分歧为 `kappa_disagreements.csv`，κ 原始输出为 `kappa_results.json`。
- 本轮仅做归档与报告，未调用模型、未重跑 test、未改检索或生成配置。
"""
    report_path = BASE / "e2b3_report.md"
    tmp = report_path.with_name(report_path.name + ".tmp")
    tmp.write_text(report, encoding="utf-8")
    os.replace(tmp, report_path)

    print(json.dumps({
        "items": len(items),
        "disagreements": len(disagreements),
        "by_task": {task: by_task.get(task, 0) for task in "ABCD"},
        "time_review": dict(time_counts),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
