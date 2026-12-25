#!/usr/bin/env python3
"""Compare the rerun doc-level metrics against the frozen Job-3 values."""

import hashlib
import json
import math
import os
from pathlib import Path


WORK = Path.home() / "search3_work"
OUT = WORK / "rag" / "e1" / "e1a_doc_level.json"
BEFORE = WORK / "rag" / "e1" / "eval_map_v3_result_before.json"
AFTER = WORK / "ltr_b_v3_final" / "eval_map_v3_result.json"
TOL = 1e-6
EXPECTED = {
    "dev": {
        "nq": 113,
        "ndcg10": {"A": 0.17707603805313238,
                   "B0": 0.18286541707538484,
                   "p_two_sided": 0.11228877112288771},
        "map10": {"A": 0.1180671832810476,
                  "B0": 0.12223349877479671,
                  "p_two_sided": 0.04989501049895011},
    },
    "val": {
        "nq": 73,
        "ndcg10": {"A": 0.2886236709584361,
                   "B0": 0.2885333143493755,
                   "p_two_sided": 0.9664033596640336},
        "map10": {"A": 0.24943737769080235,
                  "B0": 0.24740650141335074,
                  "p_two_sided": 0.5696430356964304},
    },
}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    after = json.loads(AFTER.read_text(encoding="utf-8"))
    checks = []
    for split, metrics in EXPECTED.items():
        checks.append({
            "field": f"{split}.nq",
            "expected": metrics["nq"],
            "actual": after[split]["nq"],
            "abs_diff": abs(after[split]["nq"] - metrics["nq"]),
            "pass": after[split]["nq"] == metrics["nq"],
        })
        for metric in ("ndcg10", "map10"):
            for field in ("A", "B0"):
                expected_value = metrics[metric][field]
                actual_value = after[split][metric][field]
                checks.append({
                    "field": f"{split}.{metric}.{field}",
                    "expected": expected_value,
                    "actual": actual_value,
                    "abs_diff": abs(actual_value - expected_value),
                    "pass": math.isclose(actual_value, expected_value,
                                         rel_tol=0.0, abs_tol=TOL),
                })
            expected_p = metrics[metric]["p_two_sided"]
            actual_p = after[split][metric]["bootstrap"]["p_two_sided"]
            checks.append({
                "field": f"{split}.{metric}.p_two_sided",
                "expected": expected_p,
                "actual": actual_p,
                "abs_diff": abs(actual_p - expected_p),
                "pass": math.isclose(actual_p, expected_p,
                                     rel_tol=0.0, abs_tol=TOL),
            })

    result = {
        "tolerance": TOL,
        "bootstrap_rounds_expected": 10000,
        "before_path": str(BEFORE),
        "after_path": str(AFTER),
        "before_sha256": sha256(BEFORE),
        "after_sha256": sha256(AFTER),
        "before_equals_after": before == after,
        "checks": checks,
        "all_pass": all(item["pass"] for item in checks) and before == after,
        "canonical_result": after,
        "command": ("cd ~/search3_work/ltr_b_v3_final && "
                    "~/search3_venv/bin/python "
                    "/mnt/e/大学学习/大三/大三第一学期/"
                    "智能信息检索导论/工具/search3/eval_map_v3.py"),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    os.replace(tmp, OUT)
    print(json.dumps({
        "all_pass": result["all_pass"],
        "before_equals_after": result["before_equals_after"],
        "failed_checks": [c for c in checks if not c["pass"]],
        "dev_ndcg10": [after["dev"]["ndcg10"]["A"],
                       after["dev"]["ndcg10"]["B0"],
                       after["dev"]["ndcg10"]["bootstrap"]["p_two_sided"]],
        "val_ndcg10": [after["val"]["ndcg10"]["A"],
                       after["val"]["ndcg10"]["B0"],
                       after["val"]["ndcg10"]["bootstrap"]["p_two_sided"]],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
