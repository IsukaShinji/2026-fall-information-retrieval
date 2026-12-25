#!/usr/bin/env python3
"""H23: frozen F0 four-query check on the phrase-enabled server."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
H5C = PROJECT / 'rag/h5c/h5c_f0_check.py'


def main():
    spec = importlib.util.spec_from_file_location('h23_h5c_f0', H5C)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h23_h5c_f0'] = module
    spec.loader.exec_module(module)
    module.OUT = PROJECT / 'rag/h23/h23_f0_check.json'
    module.DEV_EVAL = PROJECT / 'rag/h23/h23_dev_eval.json'
    module.main()


if __name__ == '__main__':
    main()
