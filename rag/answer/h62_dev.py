#!/usr/bin/env python3
"""H62: run dev 24 online + dev/time/F0 regression, write h62_dev.json.

Run in the same shell after: set -a; . ~/.config/rag_llm.env; set +a
"""
import importlib.util
import os
import sys
from pathlib import Path


ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag')


def main():
    required = ['RAG_LLM_API_KEY', 'RAG_LLM_BASE_URL', 'RAG_LLM_MODEL']
    missing = [name for name in required if not os.environ.get(name)]
    if not (os.environ.get('RAG_LLM_JUDGE_BASE_URL') or
            os.environ.get('RAG_LLM_BASE_URL')):
        missing.append('RAG_LLM_JUDGE_BASE_URL|RAG_LLM_BASE_URL')
    if not os.environ.get('RAG_LLM_JUDGE_MODEL'):
        missing.append('RAG_LLM_JUDGE_MODEL')
    if missing:
        raise SystemExit(
            'missing shell env: ' + ', '.join(missing) +
            '; run: set -a; . ~/.config/rag_llm.env; set +a')
    spec = importlib.util.spec_from_file_location(
        'h62_dev_base', ROOT / 'answer/h41_dedupe.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules['h62_dev_base'] = mod
    spec.loader.exec_module(mod)
    mod.OUT = ROOT / 'answer/h62_dev.json'
    mod.main()


if __name__ == '__main__':
    main()
