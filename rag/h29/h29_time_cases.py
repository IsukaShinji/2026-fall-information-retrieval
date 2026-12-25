#!/usr/bin/env python3
"""H29: reuse the ten time cases with H29 output paths."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SOURCE = PROJECT / 'rag/h26/h26_time_cases.py'


def main():
    spec = importlib.util.spec_from_file_location('h29_time_source', SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h29_time_source'] = module
    spec.loader.exec_module(module)
    module.OUT = PROJECT / 'rag/h29/h29_time_cases.json'
    module.DEV_EVAL = PROJECT / 'rag/h29/h29_dev_eval.json'
    module.main()


if __name__ == '__main__':
    main()
