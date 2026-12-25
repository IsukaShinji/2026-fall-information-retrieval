#!/usr/bin/env python3
"""Reuse the frozen-query F0 comparison with H5h output paths."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")


def main():
    path = PROJECT / "rag" / "h5c" / "h5c_f0_check.py"
    spec = importlib.util.spec_from_file_location("h5c_f0_for_h5h", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["h5c_f0_for_h5h"] = module
    spec.loader.exec_module(module)
    module.OUT = PROJECT / "rag" / "h5h" / "h5h_f0_check.json"
    module.DEV_EVAL = PROJECT / "rag" / "h5h" / "h5h_dev_eval.json"
    module.main()


if __name__ == "__main__":
    main()
