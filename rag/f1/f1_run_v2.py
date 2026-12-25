#!/usr/bin/env python3
"""F1: rerun the dev split under RAG_PROMPT_VERSION=v2 on a second server port.

Reuses rag/e1/e1b_run.py unchanged (same retrieval, judge, coverage and metric
definitions); only the endpoint and the output paths are overridden so the v1
artifacts stay byte-identical.
"""
import json
import os
import sys
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
PROJECT = Path(__file__).resolve().parent.parent.parent
OUT = PROJECT / 'rag/f1'

sys.path.insert(0, str(WORK / 'rag/e1'))
import e1b_run  # noqa: E402

e1b_run.BASE_URL = os.environ.get('F1_BASE_URL', 'http://127.0.0.1:8766')
e1b_run.OUT_JSONL = OUT / 'f1_v2_answers.jsonl'
e1b_run.OUT_METRICS = OUT / 'f1_v2_metrics.json'


def main():
    sys.argv = ['f1_run_v2.py']
    e1b_run.main()
    metrics = json.loads(e1b_run.OUT_METRICS.read_text(encoding='utf-8'))
    rows = [json.loads(line) for line in open(e1b_run.OUT_JSONL, encoding='utf-8')]
    metrics['prompt_version'] = 'v2'
    metrics['prompt_version_source'] = 'server env RAG_PROMPT_VERSION=v2 (port 8766)'
    metrics['prompt_rules'] = [
        'current date 2026-11-21 injected',
        'evidence older than 2 years and not marked long-term-valid must carry its year',
        'current/future scheduling questions with only stale evidence -> insufficient',
    ]
    metrics['untouched'] = {
        'judge_prompt': True, 'scorer': 'V2 answer-type 0.15 + cap=2',
        'retrieval': True, 'test_split_read': False,
        'v1_artifacts': 'rag/e1/e1b_answers.jsonl, rag/e1/e1b_metrics.json (unchanged)',
    }
    metrics['command'] = (
        'set -a; . ~/.config/rag_llm.env; set +a; '
        'F1_BASE_URL=http://127.0.0.1:8766 '
        '~/search3_venv/bin/python '
        '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/f1/f1_run_v2.py')
    metrics['route_check'] = {
        'rows': len(rows),
        'statuses': {s: sum(row['final_status'] == s for row in rows)
                     for s in ('answered', 'refused', 'degraded')},
        'all_dev': all(row['qid'].startswith('dev-') for row in rows),
    }
    tmp = e1b_run.OUT_METRICS.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, e1b_run.OUT_METRICS)


if __name__ == '__main__':
    main()
