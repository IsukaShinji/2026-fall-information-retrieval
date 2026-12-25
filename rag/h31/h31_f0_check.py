#!/usr/bin/env python3
"""H31: frozen F0 four-query consistency check."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SOURCE = PROJECT / 'rag/h5c/h5c_f0_check.py'


def main():
    spec = importlib.util.spec_from_file_location('h31_f0_source', SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h31_f0_source'] = module
    spec.loader.exec_module(module)
    module.OUT = PROJECT / 'rag/h31/h31_f0_check.json'
    module.DEV_EVAL = PROJECT / 'rag/h31/h31_dev_eval.json'
    module.main()


if __name__ == '__main__':
    main()
