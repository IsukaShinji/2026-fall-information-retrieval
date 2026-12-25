#!/usr/bin/env python3
"""P7: paired significance checks for the frozen I0/I1 evaluation records.

Read-only with respect to every baseline artifact. The script writes only the
requested P7 JSON/Markdown outputs, using .tmp + os.replace.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[2]
ANSWER_DIR = ROOT / "rag" / "answer"
I0_PATH = ANSWER_DIR / "i0_baseline.json"
I1_PATH = ANSWER_DIR / "i1_phaseb.json"
P4_PATH = ANSWER_DIR / "p4_citation_layers.json"

Z = 1.959963984540054
ALPHA = 0.05
M = 7
BONFERRONI_ALPHA = ALPHA / M


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)


def fail(message: str) -> None:
    print(f"P7 ASSERTION FAILED: {message}", file=sys.stderr)
    raise SystemExit(1)


def check_equal(label: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        fail(f"{label}: actual={actual!r}, expected={expected!r}")


def mcnemar_exact(n10: int, n01: int) -> float:
    n = n10 + n01
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(n10, n01) + 1))
    return min(1.0, 2.0 * tail / (2**n))


def wilson(k: int, n: int) -> tuple[float, float]:
    p = k / n
    denom = 1.0 + Z * Z / n
    center = (p + Z * Z / (2.0 * n)) / denom
    half = Z * math.sqrt(p * (1.0 - p) / n + Z * Z / (4.0 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def status(row: dict[str, Any]) -> str | None:
    return (row.get("layer3") or {}).get("status")


def result_hit(row: dict[str, Any], gold_sha1: list[str], topk: int) -> bool:
    gold = set(gold_sha1)
    result = list((row.get("layer1") or {}).get("result_shas") or [])[:topk]
    return bool(gold & set(result))


def main() -> None:
    parser = argparse.ArgumentParser(description="P7 paired significance checks")
    parser.add_argument("--out", default=str(ANSWER_DIR / "p7_significance.json"))
    parser.add_argument("--report", default=str(ANSWER_DIR / "p7_significance.md"))
    args = parser.parse_args()

    i0_doc = json.loads(I0_PATH.read_text(encoding="utf-8"))
    i1_doc = json.loads(I1_PATH.read_text(encoding="utf-8"))
    p4_doc = json.loads(P4_PATH.read_text(encoding="utf-8"))

    i0_rows = {r["qid"]: r for r in i0_doc["per_query"] if r.get("answerable") is True}
    p2_rows = {r["qid"]: r for r in i1_doc["stages"]["p2"]["rows"]}
    l3_rows = {r["qid"]: r for r in i1_doc["stages"]["l3"]["rows"] if r["qid"] in p2_rows}
    p4_i0 = {r["qid"]: r for r in p4_doc["versions"]["I0"]["per_query"]}
    p4_i1 = {r["qid"]: r for r in p4_doc["versions"]["I1"]["per_query"]}

    qids = set(i0_rows)
    check_equal("I0 answerable rows", len(i0_rows), 80)
    check_equal("I1 p2 rows", len(p2_rows), 80)
    check_equal("I1 l3 rows filtered by p2 qids", len(l3_rows), 80)
    check_equal("I0/I1 qid sets", qids, set(p2_rows))
    check_equal("I0/I1 l3 qid sets", qids, set(l3_rows))
    check_equal("P4 I0 rows", len(p4_i0), 80)
    check_equal("P4 I1 rows", len(p4_i1), 80)
    check_equal("P4 qid sets", qids, set(p4_i0) & set(p4_i1))

    # Each endpoint is represented as a binary outcome per qid.  n10 means
    # I0=true / I1=false, n01 means I0=false / I1=true.
    endpoints: dict[str, Callable[[str], tuple[bool, bool]]] = {
        "R@10": lambda q: (
            bool(i0_rows[q]["layer1"]["doc_recall_at_10"]),
            result_hit(p2_rows[q], i0_rows[q]["gold_sha1"], 10),
        ),
        "R@50": lambda q: (
            bool(i0_rows[q]["layer1"]["doc_recall_at_50"]),
            result_hit(p2_rows[q], i0_rows[q]["gold_sha1"], 50),
        ),
        "L2 hit_any": lambda q: (
            bool(i0_rows[q]["layer2"]["hit_any"]),
            bool(p2_rows[q]["layer2"]["hit_any"]),
        ),
        "answered": lambda q: (
            status(i0_rows[q]) == "answered",
            status(l3_rows[q]) == "answered",
        ),
        "over_refusal": lambda q: (
            status(i0_rows[q]) == "refused",
            status(l3_rows[q]) == "refused",
        ),
        "P4 para_exact": lambda q: (
            bool(p4_i0[q]["para_exact_hit"]),
            bool(p4_i1[q]["para_exact_hit"]),
        ),
        "P4 doc_hit": lambda q: (
            bool(p4_i0[q]["doc_hit"]),
            bool(p4_i1[q]["doc_hit"]),
        ),
    }

    expected = {
        "R@10": (72, 74, 0, 2, 0.500000),
        "R@50": (79, 80, 0, 1, 1.000000),
        "L2 hit_any": (61, 63, 0, 2, 0.500000),
        "answered": (67, 72, 1, 6, 0.125000),
        "over_refusal": (13, 7, 6, 0, 0.031250),
        "P4 para_exact": (51, 53, 1, 3, 0.625000),
        "P4 doc_hit": (61, 61, 2, 2, 1.000000),
    }

    mcnemar: dict[str, Any] = {}
    for name, fn in endpoints.items():
        pairs = {q: fn(q) for q in sorted(qids)}
        i0_pos = sum(int(a) for a, _ in pairs.values())
        i1_pos = sum(int(b) for _, b in pairs.values())
        lost = [q for q, (a, b) in pairs.items() if a and not b]
        gained = [q for q, (a, b) in pairs.items() if not a and b]
        n10, n01 = len(lost), len(gained)
        p = min(1.0, round(mcnemar_exact(n10, n01), 6))
        exp = expected[name]
        actual = (i0_pos, i1_pos, n10, n01, p)
        if actual != exp:
            fail(f"{name}: actual={actual!r}, expected={exp!r}")
        mcnemar[name] = {
            "i0_positive": i0_pos,
            "i1_positive": i1_pos,
            "n10_i0_true_i1_false": n10,
            "n01_i0_false_i1_true": n01,
            "p_exact_two_sided": p,
            "lost_qids": lost,
            "gained_qids": gained,
        }
        print(f"{name}: {i0_pos}->{i1_pos}, n10={n10}, n01={n01}, p={p:.6f}")

    # Wilson intervals required by the task, with fixed expected values below.
    wilson_specs = [
        ("answered_72_80", 72, 80, 0.814893, 0.948452, "answered / answerable"),
        ("para_exact_53_80", 53, 80, 0.553565, 0.756544, "citation paragraph exact gold"),
        ("doc_hit_61_80", 61, 80, 0.658592, 0.842353, "citation document gold"),
        ("recall_at_10_74_80", 74, 80, 0.845880, 0.965175, "/search document recall@10"),
        ("refusal_accuracy_20_20", 20, 20, 0.838875, 1.000000, "refusal set accuracy"),
        ("support_citation_174_175", 174, 175, 0.968347, 0.998991,
         "citation-level support; clustered by query, not independent queries"),
    ]
    wilson_out: dict[str, Any] = {}
    for name, k, n, exp_lo, exp_hi, note in wilson_specs:
        lo, hi = wilson(k, n)
        if round(lo, 6) != exp_lo or round(hi, 6) != exp_hi:
            fail(f"{name} Wilson: actual=({lo:.12f},{hi:.12f}), expected=({exp_lo:.6f},{exp_hi:.6f})")
        wilson_out[name] = {
            "hits": k,
            "n": n,
            "rate": k / n,
            "ci95": [lo, hi],
            "z": Z,
            "note": note,
        }

    mc_out: dict[str, Any] = {
        "m": M,
        "alpha": ALPHA,
        "bonferroni_alpha": BONFERRONI_ALPHA,
        "endpoints": {},
    }
    for name, item in mcnemar.items():
        mc_out["endpoints"][name] = {
            "p_exact_two_sided": item["p_exact_two_sided"],
            "survives_bonferroni": item["p_exact_two_sided"] < BONFERRONI_ALPHA,
        }
    check_equal("Bonferroni survivors", [n for n, x in mc_out["endpoints"].items() if x["survives_bonferroni"]], [])

    sens = mcnemar["answered"]
    check_equal("answered lost qid", sens["lost_qids"], ["p2-037"])
    check_equal("answered gained count", len(sens["gained_qids"]), 6)
    q37 = l3_rows["p2-037"]
    check_equal("p2-037 first status", status(q37), "degraded")
    check_equal("p2-037 first reason", (q37.get("layer3") or {}).get("reason"), "parse_error")
    check_equal("p2-037 retry status", (q37.get("retry") or {}).get("status"), "answered")
    check_equal("p2-037 retry_recovered", q37.get("retry_recovered"), True)

    out = {
        "meta": {
            "inputs": {
                "i0_baseline.json": {"path": str(I0_PATH), "sha256": sha256(I0_PATH)},
                "i1_phaseb.json": {"path": str(I1_PATH), "sha256": sha256(I1_PATH)},
                "p4_citation_layers.json": {"path": str(P4_PATH), "sha256": sha256(P4_PATH)},
            },
            "constraints": {"http_requests": 0, "llm_calls": 0, "baseline_files_modified": False},
        },
        "mcnemar": mcnemar,
        "wilson_95ci": wilson_out,
        "multiple_comparison": mc_out,
        "sensitivity_note": {
            "qid": "p2-037",
            "i0_status": status(i0_rows["p2-037"]),
            "i1_first_status": status(q37),
            "i1_first_reason": (q37.get("layer3") or {}).get("reason"),
            "retry_status": (q37.get("retry") or {}).get("status"),
            "retry_recovered": q37.get("retry_recovered"),
            "primary_uses_first_round": True,
            "does_not_override_first_round": True,
        },
    }
    write_atomic(Path(args.out), json.dumps(out, ensure_ascii=False, indent=2) + "\n")

    rows = [("端点", "I0", "I1", "n10", "n01", "p", "Bonf.")]
    for name in expected:
        item = mcnemar[name]
        rows.append((name, str(item["i0_positive"]), str(item["i1_positive"]),
                     str(item["n10_i0_true_i1_false"]), str(item["n01_i0_false_i1_true"]),
                     f'{item["p_exact_two_sided"]:.6f}', "否"))
    report = [
        "# P7 配对显著性（纯离线）",
        "结论：over_refusal 13→7 是唯一 p<0.05 项（0.031250），但 7 端点 Bonferroni 阈值为 0.007143，故全部不显著。",
        "| " + " | ".join(rows[0]) + " |",
        "|---|" + "|".join(["---"] * (len(rows[0]) - 1)) + "|",
    ]
    report.extend("| " + " | ".join(r) + " |" for r in rows[1:])
    report.extend([
        "Wilson 95%：72/80 [0.814893,0.948452]；53/80 [0.553565,0.756544]；61/80 [0.658592,0.842353]；74/80 [0.845880,0.965175]；20/20 [0.838875,1.000000]；174/175 [0.968347,0.998991]。",
        "support 为 citation 级微平均（174/175），存在同题聚类，不是独立 query 样本；不能把区间当作独立样本置信区间。",
        "敏感性备注：answered 唯一丢失项为 p2-037（I0 answered；I1 首轮 degraded/parse_error，复跑 answered 且 retry_recovered=true）；主口径仍按首轮，不覆盖。",
        f"复跑：~/search3_venv/bin/python -B rag/answer/p7_significance.py --out {Path(args.out)} --report {Path(args.report)}",
    ])
    write_atomic(Path(args.report), "\n".join(report) + "\n")
    print(f"wrote {args.out}")
    print(f"wrote {args.report}")


if __name__ == "__main__":
    main()
