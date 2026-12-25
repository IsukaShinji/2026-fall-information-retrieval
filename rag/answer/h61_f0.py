#!/usr/bin/env python3
"""H61: frozen F0 four-query check on the current server."""
import importlib.util, sys
from pathlib import Path
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
spec = importlib.util.spec_from_file_location('h61_f0_base', PROJECT / 'rag/h5c/h5c_f0_check.py')
mod = importlib.util.module_from_spec(spec); sys.modules['h61_f0_base'] = mod; spec.loader.exec_module(mod)
mod.OUT = PROJECT / 'rag/answer/h61_f0_check.json'
mod.DEV_EVAL = PROJECT / 'rag/answer/h61_dev_eval.json'
mod.main()
