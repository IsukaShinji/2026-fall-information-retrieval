#!/usr/bin/env python3
"""G2: run the 8 demo cases from rag/demo.md and compare expected status."""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path.home() / 'search3_work'
OUT = PROJECT / 'rag/g2'
QUERIES = {}


def load_queries():
    for name in ('queries_dev.jsonl', 'queries_test.jsonl'):
        for line in open(WORK / 'rag/eval' / name, encoding='utf-8'):
            row = json.loads(line)
            QUERIES[row['qid']] = row['query']


CASES = [
    (1, 'dev-001', 8765, 'answered', '多引用'),
    (2, 'dev-018', 8765, 'answered', 'gold doc miss 但答对'),
    (3, 'test-007', 8765, 'answered', '2021 截止 + 过期 badge'),
    (4, 'test-010', 8765, 'answered', '历史学年同年份'),
    (5, 'dev-019', 8765, 'refused', 'time_sensitive'),
    (6, 'dev-024', 8765, 'refused', 'corpus_gap'),
    (7, 'dev-004', 8765, 'refused', '已知排序失败 over-refusal'),
    (8, 'dev-001', 8766, 'degraded', '坏 base_url 降级'),
]


def get_json(url, timeout):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={'Accept': 'application/json'})
    t0 = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8')
            return resp.status, json.loads(raw), round((time.perf_counter() - t0) * 1000, 1)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8')
        try:
            body = json.loads(raw)
        except Exception:
            body = {'raw': raw[:500]}
        return exc.code, body, round((time.perf_counter() - t0) * 1000, 1)


def main():
    load_queries()
    items = []
    verdict = 'PASS'
    for index, qid, port, expected, note in CASES:
        query = QUERIES[qid]
        url = f'http://127.0.0.1:{port}/ask?' + urllib.parse.urlencode({'q': query})
        http_status, body, client_ms = get_json(url, 120 if port == 8765 else 45)
        status = body.get('status')
        reason = body.get('reason')
        citations = len(body.get('citations') or [])
        took_ms = body.get('took_ms')
        match = http_status == 200 and status == expected
        items.append({
            'index': index, 'qid': qid, 'port': port, 'query': query,
            'http_status': http_status, 'status': status, 'reason': reason,
            'citations': citations, 'took_ms': took_ms, 'client_ms': client_ms,
            'expected_status': expected, 'note': note, 'match': match,
        })
        print(f"[{index}/8] {qid} {status} reason={reason} cites={citations} "
              f"took={took_ms}ms match={match}", flush=True)
        if not match:
            verdict = 'MISMATCH'
            print(f'MISMATCH at {qid}: expected {expected}, got {status}', file=sys.stderr)
            break
    result = {
        'run_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'port_main': 8765, 'port_degraded': 8766,
        'items': items, 'ran': len(items), 'verdict': verdict,
        'mismatches': sum(not item['match'] for item in items),
        'command': ('~/search3_venv/bin/python '
                    '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/g2/g2_demo_run.py'),
    }
    tmp = OUT / 'demo_run.json.tmp'
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, OUT / 'demo_run.json')
    print(json.dumps({'verdict': verdict, 'ran': len(items),
                      'mismatches': result['mismatches']}, ensure_ascii=False))
    return 0 if verdict == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
