#!/usr/bin/env python3
"""Run the H2 time-behaviour cases against current/server.py and attach to H5a."""

import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
H2_SCRIPT = PROJECT / "rag" / "h2" / "h2_time_cases.py"
OUT = PROJECT / "rag" / "h5a" / "h5a_time_cases.json"
DEV_EVAL = PROJECT / "rag" / "h5a" / "h5a_dev_eval.json"


def load_module():
    spec = importlib.util.spec_from_file_location("h2_time_cases_for_h5a", H2_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["h2_time_cases_for_h5a"] = module
    spec.loader.exec_module(module)
    return module


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def main():
    module = load_module()
    module.OUT = OUT
    with contextlib.redirect_stdout(io.StringIO()):
        module.main()
    with open(OUT, encoding="utf-8") as handle:
        payload = json.load(handle)
    with open(DEV_EVAL, encoding="utf-8") as handle:
        dev = json.load(handle)
    dev["time_cases"] = payload["cases"]
    dev["time_cases_summary"] = {
        "n": len(payload["cases"]),
        "ask_changed": [case["case"] for case in payload["cases"]
                        if case["ask"]["time_meta"].get("changed")],
        "search_changed": [case["case"] for case in payload["cases"]
                           if case["search"]["time_meta"].get("changed")],
    }
    atomic_json(DEV_EVAL, dev)
    print(json.dumps({"time_cases": len(payload["cases"]),
                      "ask_top5": [case["ask"]["top5_years"]
                                   for case in payload["cases"]],
                      "search_changed": dev["time_cases_summary"]["search_changed"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
