#!/usr/bin/env python3
"""H29: verify judge has no retry and capture one test-010 run."""

import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h29/h29_judge.json'
QUERY = '2013-2014学年第一学期本科生选课的时间安排是什么？'


def main():
    source = SERVER.read_text(encoding='utf-8')
    match = re.search(r'LLM_TIMEOUT\s*=\s*(\d+)', source)
    timeout = int(match.group(1)) if match else None
    retry_loops = len(re.findall(r'for attempt in \(0, 1\)', source))
    url = 'http://127.0.0.1:8765/ask?' + urllib.parse.urlencode({'q': QUERY})
    started = time.perf_counter()
    with urllib.request.urlopen(url, timeout=120) as response:
        body = json.loads(response.read().decode('utf-8'))
    elapsed = round((time.perf_counter() - started) * 1000, 3)
    claims = (body.get('verification') or {}).get('claims') or []
    payload = {
        'mode': 'read-only', 'query': QUERY,
        'code': {'llm_timeout_s': timeout, 'retry_loops': retry_loops,
                 'max_attempts': 1 if retry_loops == 0 else None},
        'response': {'status': body.get('status'), 'reason': body.get('reason'),
                     'judge_ms': body.get('judge_ms'),
                     'generation_ms': body.get('generation_ms'),
                     'took_ms': body.get('took_ms'), 'client_ms': elapsed,
                     'claims': len(claims), 'citations': len(body.get('citations') or [])},
        'h28_baseline': {'judge_gt_30s_rate': 0.0273,
                         'note': 'Previous retry could rescue a >30s first attempt but worst was 60s; now >30s degrades directly.'},
    }
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps(payload, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
