#!/usr/bin/env python3
"""H14: same-hash regression on server 9fca8b2b (before version bump)."""

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT = PROJECT / 'rag/h14'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    reg = load('h14_h11_2_regress', PROJECT / 'rag/h11_2/h11_2_regress.py')
    reg.OUT_DIR = OUT
    reg.DEV_OUT = OUT / 'h14_dev_eval.json'
    reg.TIME_OUT = OUT / 'h14_time_cases.json'
    reg.F0_OUT = OUT / 'h14_f0_check.json'
    reg.SUMMARY = OUT / 'h14_h11_2_regression.json'
    reg.main()
    regression = json.loads(reg.SUMMARY.read_text(encoding='utf-8'))

    checks = load('h14_h13_h7_3_checks', PROJECT / 'rag/h13/h13_h7_3_checks.py')
    checks.OUT_DIR = OUT
    checks.main()
    h7 = json.loads((OUT / 'h13_h7_3_summary.json').read_text(encoding='utf-8'))

    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_sha256': '9fca8b2bdc7f8cde382486984e7118e309513222f685eb7f938542bd8c30c426',
        'server_version': 'h11_2-20261125',
        'dev': regression['dev'],
        'time': regression['time'],
        'f0': regression['f0'],
        'h7_3': h7,
        'pass': bool(regression['pass'] and h7['pass']),
    }
    tmp = OUT / 'h14_regress.json.tmp'
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(OUT / 'h14_regress.json')
    print(json.dumps({'pass': payload['pass'], 'dev': payload['dev']['doc17'],
                      'time': payload['time'], 'f0': payload['f0'],
                      'h7_3': payload['h7_3']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
