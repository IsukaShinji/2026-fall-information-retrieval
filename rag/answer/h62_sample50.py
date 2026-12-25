#!/usr/bin/env python3
"""H62: rerun the H32 50-query stratified sample."""
import importlib.util, sys
from pathlib import Path
ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag')
spec = importlib.util.spec_from_file_location('h62_sample_base', ROOT / 'h32/h32_sample50.py')
mod = importlib.util.module_from_spec(spec); sys.modules['h62_sample_base'] = mod; spec.loader.exec_module(mod)
mod.OUT = ROOT / 'answer/h62_sample50.json'
mod.main()
