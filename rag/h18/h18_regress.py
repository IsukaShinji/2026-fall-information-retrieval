#!/usr/bin/env python3
"""H18 regression: dev gate, ten time cases, and frozen F0 queries."""

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT = PROJECT / 'rag/h18'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    reg = load('h18_h11_2_regress', PROJECT / 'rag/h11_2/h11_2_regress.py')
    reg.OUT_DIR = OUT
    reg.DEV_OUT = OUT / 'h18_dev_eval.json'
    reg.TIME_OUT = OUT / 'h18_time_cases.json'
    reg.F0_OUT = OUT / 'h18_f0_check.json'
    reg.SUMMARY = OUT / 'h18_regress.json'
    reg.main()
    payload = json.loads(reg.SUMMARY.read_text(encoding='utf-8'))
    payload['server_version'] = 'h17-20261125'
    payload['generated_at_utc'] = datetime.now(timezone.utc).isoformat()
    tmp = reg.SUMMARY.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    tmp.replace(reg.SUMMARY)
    print(json.dumps({'pass': payload['pass'], 'dev': payload['dev'],
                      'time': payload['time'], 'f0': payload['f0']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
