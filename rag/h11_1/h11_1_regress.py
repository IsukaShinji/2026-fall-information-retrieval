#!/usr/bin/env python3
"""H11.1 regression: dev gate, ten time cases, and frozen F0 queries."""

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT_DIR = PROJECT / 'rag/h11_1'
DEV_OUT = OUT_DIR / 'h11_1_dev_eval.json'
TIME_OUT = OUT_DIR / 'h11_1_time_cases.json'
F0_OUT = OUT_DIR / 'h11_1_f0_check.json'
SUMMARY = OUT_DIR / 'h11_1_regression.json'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    tmp.replace(path)


def main():
    dev_module = load_module('h11_1_dev_eval', PROJECT / 'rag/h7_3/h7_3_dev_eval.py')
    sys.argv = ['h11_1_dev_eval.py', '--out', str(DEV_OUT)]
    dev_module.main()
    dev = json.loads(DEV_OUT.read_text(encoding='utf-8'))

    time_module = load_module('h11_1_time_cases', PROJECT / 'rag/h5f/h5f_time_cases.py')
    time_module.OUT = TIME_OUT
    time_module.DEV_EVAL = DEV_OUT
    time_module.H5E_CASES = PROJECT / 'rag/h5e/h5e_time_cases.json'
    time_module.main()
    times = json.loads(TIME_OUT.read_text(encoding='utf-8'))

    f0_module = load_module('h11_1_f0_check', PROJECT / 'rag/h5c/h5c_f0_check.py')
    f0_module.OUT = F0_OUT
    f0_module.DEV_EVAL = DEV_OUT
    f0_module.main()
    f0 = json.loads(F0_OUT.read_text(encoding='utf-8'))

    doc17 = dev['h7']['doc17']
    result = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'dev': {'all18': dev['h7']['all18'], 'doc17': doc17,
                'pass': doc17['hit_any'] >= 14 and doc17['mrr'] >= 0.5343},
        'time': {'n': len(times['cases']),
                 'all_10_top5_unchanged': times.get(
                     'comparison_to_h5e', {}).get('all_10_top5_unchanged'),
                 'pass': bool(times.get('comparison_to_h5e', {}).get(
                     'all_10_top5_unchanged'))},
        'f0': {'pass': bool(f0.get('pass')),
               'identical': [item['qid'] for item in f0['checks']
                             if item['identical']]},
    }
    result['pass'] = all(item['pass'] for item in
                         (result['dev'], result['time'], result['f0']))
    atomic_json(SUMMARY, result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
