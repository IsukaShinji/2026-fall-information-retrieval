#!/usr/bin/env python3
"""H33: dev/time/F0 regression with H33 output paths."""

import importlib.util
import json
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
DEV_SOURCE = PROJECT / 'rag/h7_3/h7_3_dev_eval.py'
TIME_SOURCE = PROJECT / 'rag/h5f/h5f_time_cases.py'
F0_SOURCE = PROJECT / 'rag/h5c/h5c_f0_check.py'
TIME_OUT = PROJECT / 'rag/h33/h33_time_cases.json'
DEV_OUT = PROJECT / 'rag/h33/h33_dev_eval.json'
F0_OUT = PROJECT / 'rag/h33/h33_f0_check.json'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    dev_module = load('h33_dev_source', DEV_SOURCE)
    sys.argv = ['h33_dev_eval.py', '--out', str(DEV_OUT)]
    dev_module.main()

    time_module = load('h33_time_source', TIME_SOURCE)
    time_module.OUT = TIME_OUT
    time_module.DEV_EVAL = DEV_OUT
    time_module.main()

    f0_module = load('h33_f0_source', F0_SOURCE)
    f0_module.OUT = F0_OUT
    f0_module.DEV_EVAL = DEV_OUT
    f0_module.main()

    dev = json.loads(DEV_OUT.read_text(encoding='utf-8'))
    print(json.dumps({
        'dev_doc17': dev.get('h7', {}).get('doc17'),
        'f0_identical': dev.get('f0_identical'),
        'time_cases': len(dev.get('time_cases') or []),
        'time_changed': [item['case'] for item in dev.get('time_cases') or []
                         if not (item['ask']['top5_years'] ==
                                 item['search']['top5_years'])],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
