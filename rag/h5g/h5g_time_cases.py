#!/usr/bin/env python3
"""Run the 10 time cases for H5g and compare them with the H5f snapshot."""

import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
OUT = PROJECT / "rag" / "h5g" / "h5g_time_cases.json"
H5F = PROJECT / "rag" / "h5f" / "h5f_time_cases.json"


def atomic_json(path, payload):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def main():
    path = PROJECT / "rag" / "h5f" / "h5f_time_cases.py"
    spec = importlib.util.spec_from_file_location("h5f_time_for_h5g", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["h5f_time_for_h5g"] = module
    spec.loader.exec_module(module)
    module.OUT = OUT
    module.DEV_EVAL = PROJECT / "rag" / "h5g" / "h5g_dev_eval.json"
    module.H5E_CASES = PROJECT / "rag" / "h5f" / "_no_h5e_for_h5g_.json"
    with contextlib.redirect_stdout(io.StringIO()):
        module.main()
    current = json.loads(OUT.read_text(encoding="utf-8"))
    old = {case["case"]: case for case in
           json.loads(H5F.read_text(encoding="utf-8"))["cases"]}
    comparisons = []
    for case in current["cases"]:
        before = old[case["case"]]
        comparisons.append({
            "case": case["case"],
            "ask_same": before["ask"]["top5_years"] == case["ask"]["top5_years"],
            "search_same": before["search"]["top5_years"] == case["search"]["top5_years"],
            "ask_before": before["ask"]["top5_years"],
            "ask_after": case["ask"]["top5_years"],
            "search_before": before["search"]["top5_years"],
            "search_after": case["search"]["top5_years"],
        })
    current["comparison_to_h5f"] = {
        "all_10_top5_unchanged": len(comparisons) == 10 and all(
            item["ask_same"] and item["search_same"] for item in comparisons),
        "cases": comparisons,
    }
    atomic_json(OUT, current)
    print(json.dumps({"cases": len(comparisons),
                      "all_10_top5_unchanged": current["comparison_to_h5f"][
                          "all_10_top5_unchanged"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
