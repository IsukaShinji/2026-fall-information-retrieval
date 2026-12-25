#!/usr/bin/env python3
"""H19: h14-style regression on server 0eb9227b, outputs isolated under h19."""

import hashlib
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT = PROJECT / 'rag/h19'
SERVER = PROJECT / 'rag/current/server.py'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    reg = load('h19_h11_2_regress', PROJECT / 'rag/h11_2/h11_2_regress.py')
    reg.OUT_DIR = OUT
    reg.DEV_OUT = OUT / 'h19_dev_eval.json'
    reg.TIME_OUT = OUT / 'h19_time_cases.json'
    reg.F0_OUT = OUT / 'h19_f0_check.json'
    reg.SUMMARY = OUT / 'h19_regress_inner.json'
    reg.main()

    checks = load('h19_h13_h7_3_checks', PROJECT / 'rag/h13/h13_h7_3_checks.py')
    checks.OUT_DIR = OUT
    checks.main()
    for old, new in [('h13_h7_3_unit.json', 'h19_h7_3_unit.json'),
                     ('h13_h7_3_cases.json', 'h19_h7_3_cases.json'),
                     ('h13_h7_3_summary.json', 'h19_h7_3_summary.json')]:
        (OUT / old).replace(OUT / new)

    inner = json.loads((OUT / 'h19_regress_inner.json').read_text(encoding='utf-8'))
    h7 = json.loads((OUT / 'h19_h7_3_summary.json').read_text(encoding='utf-8'))
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_sha256': hashlib.sha256(SERVER.read_bytes()).hexdigest(),
        'server_version': 'h17-20261125',
        'dev': inner['dev'],
        'time': inner['time'],
        'f0': inner['f0'],
        'h7_3': h7,
        'pass': bool(inner['pass'] and h7['pass']),
    }
    tmp = OUT / 'h19_regress.json.tmp'
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    tmp.replace(OUT / 'h19_regress.json')
    (OUT / 'h19_regress_inner.json').unlink()
    print(json.dumps({'pass': payload['pass'], 'server': payload['server_sha256'],
                      'dev': payload['dev']['doc17'], 'time': payload['time'],
                      'f0': payload['f0'], 'h7_3': payload['h7_3']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
