#!/usr/bin/env python3
"""H13: re-run H7.3 unit and case checks against current server, writing to h13."""

import importlib.util
import json
import sys
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT_DIR = PROJECT / 'rag/h13'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    unit = load('h13_h7_3_unit', PROJECT / 'rag/h7_3/h7_3_unit.py')
    unit.OUT = OUT_DIR / 'h13_h7_3_unit.json'
    unit.main()
    cases = load('h13_h7_3_cases', PROJECT / 'rag/h7_3/h7_3_cases.py')
    cases.OUT = OUT_DIR / 'h13_h7_3_cases.json'
    cases.main()
    unit_payload = json.loads(unit.OUT.read_text(encoding='utf-8'))
    case_payload = json.loads(cases.OUT.read_text(encoding='utf-8'))
    summary = {
        'unit': {'passed': unit_payload['passed'],
                 'required': unit_payload['required_count'],
                 'pass': unit_payload['pass']},
        'cases': {'n': len(case_payload['cases']), 'pass': case_payload['pass']},
    }
    summary['pass'] = summary['unit']['pass'] and summary['cases']['pass']
    tmp = OUT_DIR / 'h13_h7_3_summary.json.tmp'
    tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    tmp.replace(OUT_DIR / 'h13_h7_3_summary.json')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
