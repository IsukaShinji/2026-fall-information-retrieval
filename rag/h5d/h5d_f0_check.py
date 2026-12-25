#!/usr/bin/env python3
"""Reuse the H5c F0 check with H5d output paths."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
MODULE_PATH = PROJECT / "rag" / "h5c" / "h5c_f0_check.py"


def main():
    spec = importlib.util.spec_from_file_location("h5c_f0_for_h5d", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["h5c_f0_for_h5d"] = module
    spec.loader.exec_module(module)
    module.OUT = PROJECT / "rag" / "h5d" / "h5d_f0_check.json"
    module.DEV_EVAL = PROJECT / "rag" / "h5d" / "h5d_dev_eval.json"
    module.main()


if __name__ == "__main__":
    main()
