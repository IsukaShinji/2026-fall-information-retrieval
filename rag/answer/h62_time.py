#!/usr/bin/env python3
"""H62: replay the ten time-intent queries through live /search."""
import importlib.util, sys
from pathlib import Path
ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag')
spec = importlib.util.spec_from_file_location('h62_time_base', ROOT / 'answer/h61_time.py')
mod = importlib.util.module_from_spec(spec); sys.modules['h62_time_base'] = mod; spec.loader.exec_module(mod)
