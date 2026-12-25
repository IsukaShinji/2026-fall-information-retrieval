#!/usr/bin/env python3
"""H23: eight demo cases on the phrase-enabled server."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
spec = importlib.util.spec_from_file_location(
    'h23_demo_mod', PROJECT / 'rag/h6/h6_demo_run.py')
mod = importlib.util.module_from_spec(spec)
sys.modules['h23_demo_mod'] = mod
spec.loader.exec_module(mod)
mod.OUT_DIR = PROJECT / 'rag/h23'
mod.main()
