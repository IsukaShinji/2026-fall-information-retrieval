#!/usr/bin/env python3
"""H30: eight demo cases with H30 output paths."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SOURCE = PROJECT / 'rag/h6/h6_demo_run.py'


def main():
    spec = importlib.util.spec_from_file_location('h30_demo_source', SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h30_demo_source'] = module
    spec.loader.exec_module(module)
    module.OUT_DIR = PROJECT / 'rag/h30'
    module.main()


if __name__ == '__main__':
    main()
