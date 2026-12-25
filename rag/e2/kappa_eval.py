#!/usr/bin/env python3
"""Strict Cohen's kappa evaluation for E2b blind labels.

Usage:
  python kappa_eval.py --items kappa_items.jsonl --labels kappa_labels.json \
      --out kappa_results.json --disagreements kappa_disagreements.csv
"""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path


ALLOWED = {
    "A": {"support", "partial", "contradict", "unrelated"},
    "B": {"covered", "not_covered"},
    "C": {"should_answer", "should_refuse", "should_degrade"},
    "D": {"support", "partial", "contradict", "unrelated"},
}
TASK_NAMES = {
    "A": "citation_support",
    "B": "key_point_coverage",
    "C": "three_state",
    "D": "mismatch_citation",
}


def read_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid item JSONL line {line_no}: {exc}") from exc
    return rows


def validate_items(items):
    if not items:
        raise ValueError("items file is empty")
    seen = set()
    for item in items:
        item_id = item.get("item_id")
        task = item.get("task")
        label = item.get("judge_label")
        if not item_id or item_id in seen:
            raise ValueError(f"missing or duplicate item_id: {item_id!r}")
        seen.add(item_id)
        if task not in ALLOWED:
            raise ValueError(f"unknown task for {item_id}: {task!r}")
        if label not in ALLOWED[task]:
            raise ValueError(f"invalid judge_label for {item_id}: {label!r}")
    return seen


def load_labels(path, item_ids):
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"cannot read labels JSON: {exc}") from exc
    if not isinstance(obj, list):
        raise ValueError("labels JSON must be a list")
    labels = {}
    duplicates = []
    for row in obj:
        if not isinstance(row, dict):
            raise ValueError("each label must be an object")
        item_id = row.get("item_id")
        label = row.get("label")
        if not item_id:
            raise ValueError("label entry missing item_id")
        if item_id not in item_ids:
            raise ValueError(f"unknown item_id in labels: {item_id}")
        if item_id in labels:
            duplicates.append(item_id)
        labels[item_id] = {
            "label": label,
            "ts": row.get("ts"),
        }
    if duplicates:
        raise ValueError("duplicate labels: " + ", ".join(sorted(duplicates)))
    missing = sorted(item_ids - set(labels))
    if missing:
        raise ValueError(f"missing labels for {len(missing)} items: {missing[:12]}")
    return labels


def cohen_kappa(human, judge):
    if len(human) != len(judge) or not human:
        raise ValueError("kappa requires two equal, non-empty label lists")
    n = len(human)
    classes = sorted(set(human) | set(judge))
    observed = sum(a == b for a, b in zip(human, judge)) / n
    human_counts = Counter(human)
    judge_counts = Counter(judge)
    expected = sum(human_counts[c] * judge_counts[c]
                   for c in classes) / (n * n)
    if expected == 1.0:
        return {
            "kappa": None,
            "observed_agreement": round(observed, 6),
            "expected_agreement": 1.0,
            "note": "undefined because expected agreement is 1.0",
        }
    return {
        "kappa": round((observed - expected) / (1.0 - expected), 6),
        "observed_agreement": round(observed, 6),
        "expected_agreement": round(expected, 6),
        "note": None,
    }


def confusion(human, judge, classes):
    matrix = {h: {j: 0 for j in classes} for h in classes}
    for h, j in zip(human, judge):
        matrix.setdefault(h, {c: 0 for c in classes})
        matrix[h][j] = matrix[h].get(j, 0) + 1
    return matrix


def binary_support(label):
    return "positive" if label == "support" else "negative"


def summarize_group(rows, labels, task=None):
    human = [labels[row["item_id"]]["label"] for row in rows]
    judge = [row["judge_label"] for row in rows]
    classes = sorted(set(human) | set(judge))
    result = cohen_kappa(human, judge)
    result.update({
        "n": len(rows),
        "task": task,
        "task_name": TASK_NAMES.get(task, "combined"),
        "human_distribution": dict(sorted(Counter(human).items())),
        "judge_distribution": dict(sorted(Counter(judge).items())),
        "confusion_matrix": confusion(human, judge, classes),
    })
    return result


def balanced_citation(rows, labels):
    selected = [row for row in rows if row["task"] in {"A", "D"}]
    human = [binary_support(labels[row["item_id"]]["label"]) for row in selected]
    judge = [binary_support(row["judge_label"]) for row in selected]
    result = cohen_kappa(human, judge)
    result.update({
        "n": len(selected),
        "task_name": "A_plus_D_binary_support",
        "human_positive": human.count("positive"),
        "human_negative": human.count("negative"),
        "judge_positive": judge.count("positive"),
        "judge_negative": judge.count("negative"),
        "positive_negative_ratio": (
            f"{human.count('positive')}:{human.count('negative')}"
            if human.count("negative") else "positive-only"),
        "confusion_matrix": confusion(human, judge, ["positive", "negative"]),
        "note": "positive=support; partial/contradict/unrelated are negative",
    })
    return result


def disagreement_rows(items, labels):
    out = []
    for item in items:
        human = labels[item["item_id"]]["label"]
        judge = item["judge_label"]
        if human == judge:
            continue
        out.append({
            "item_id": item["item_id"],
            "task": item["task"],
            "qid": item.get("qid"),
            "split": item.get("split"),
            "human_label": human,
            "judge_label": judge,
            "query": item.get("query") or "",
            "claim_or_point": (item.get("claim_text") or item.get("key_point_text")
                               or item.get("query") or ""),
        })
    return out


def evaluate(items, labels):
    grouped = {}
    for task in ("A", "B", "C", "D"):
        rows = [row for row in items if row["task"] == task]
        if rows:
            grouped[task] = summarize_group(rows, labels, task)
    disagreements = disagreement_rows(items, labels)
    return {
        "n_items": len(items),
        "n_labels": len(labels),
        "task_distribution": dict(sorted(Counter(row["task"] for row in items).items())),
        "tasks": grouped,
        "balanced_citation": balanced_citation(items, labels),
        "disagreement_count": len(disagreements),
        "disagreement_rate": round(len(disagreements) / len(items), 6),
        "strict_checks": {
            "missing_labels": 0,
            "duplicate_labels": 0,
            "unknown_items": 0,
            "invalid_labels": 0,
        },
    }


def write_disagreements(path, rows):
    fields = ["item_id", "task", "qid", "split", "human_label",
              "judge_label", "query", "claim_or_point"]
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def write_json(path, obj):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--items", required=True)
    parser.add_argument("--labels", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--disagreements", required=True)
    args = parser.parse_args(argv)
    try:
        items = read_jsonl(args.items)
        item_ids = validate_items(items)
        labels = load_labels(args.labels, item_ids)
        for item in items:
            if labels[item["item_id"]]["label"] not in ALLOWED[item["task"]]:
                raise ValueError(
                    f"invalid human label for {item['item_id']}: "
                    f"{labels[item['item_id']]['label']!r}")
        result = evaluate(items, labels)
        write_disagreements(args.disagreements, disagreement_rows(items, labels))
        write_json(args.out, result)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "items": result["n_items"],
        "disagreements": result["disagreement_count"],
        "tasks": {k: {"n": v["n"], "kappa": v["kappa"],
                       "agreement": v["observed_agreement"]}
                  for k, v in result["tasks"].items()},
        "balanced": {
            "n": result["balanced_citation"]["n"],
            "kappa": result["balanced_citation"]["kappa"],
            "ratio": result["balanced_citation"]["positive_negative_ratio"],
        },
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
