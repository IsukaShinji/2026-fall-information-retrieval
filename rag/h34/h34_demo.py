#!/usr/bin/env python3
"""H34: eight demo cases with H34 output paths."""

import importlib.util
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SOURCE = PROJECT / 'rag/h6/h6_demo_run.py'
OUT_DIR = PROJECT / 'rag/h34'


def main():
    spec = importlib.util.spec_from_file_location('h34_demo_source', SOURCE)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h34_demo_source'] = module
    spec.loader.exec_module(module)
    module.OUT_DIR = OUT_DIR
    module.main()
    markdown = OUT_DIR / 'demo_final.md'
    text = markdown.read_text(encoding='utf-8')
    text = text.replace('# H6 demo final', '# H34 demo final', 1)
    text = text.replace('~/search3_venv/bin/python rag/h6/h6_demo_run.py',
                        '~/search3_venv/bin/python -B rag/h34/h34_demo.py')
    tmp = markdown.with_suffix('.md.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(markdown)


if __name__ == '__main__':
    main()
