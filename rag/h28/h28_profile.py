#!/usr/bin/env python3
"""H28 read-only judge timing profile from existing logs and live capture."""

import importlib.util
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
LIVE = PROJECT / 'rag/h28/h28_live.json'
ACCESS = Path.home() / 'search3_work/rag/logs/d0_access.jsonl'
OUT = PROJECT / 'rag/h28/h28_judge_profile.json'


def load_server():
    spec = importlib.util.spec_from_file_location('h28_server', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h28_server'] = module
    spec.loader.exec_module(module)
    return module


def percentile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return None
    index = max(0, min(len(ordered) - 1,
                       int(math.ceil(fraction * len(ordered))) - 1))
    return round(ordered[index], 3)


def judge_bucket(value):
    if value < 5000:
        return '<5s'
    if value < 10000:
        return '5-10s'
    if value < 20000:
        return '10-20s'
    if value < 30000:
        return '20-30s'
    if value < 60000:
        return '30-60s'
    return '>=60s'


def read_ask_records():
    records = []
    with ACCESS.open(encoding='utf-8') as handle:
        for line in handle:
            try:
                item = json.loads(line)
            except Exception:
                continue
            if '/ask' not in item.get('path', ''):
                continue
            if not isinstance(item.get('judge_ms'), (int, float)):
                continue
            if item['judge_ms'] <= 0:
                continue
            records.append(item)
    return records


def profile_target(server, item, records):
    answer = item.get('answer') or ''
    citations = item.get('citations') or []
    claims, pairs, decisions = server.prepare_verification(answer, citations)
    user_chars = len(server.build_judge_messages(pairs)[1]['content']) if pairs else 0
    first_three = {claim['claim_id'] for claim in claims[:3]}
    first_pairs = [pair for pair in pairs if pair['claim_id'] in first_three]
    first_user_chars = (len(server.build_judge_messages(first_pairs)[1]['content'])
                        if first_pairs else 0)
    history = [row for row in records if row.get('query') == item.get('query')]
    values = [row['judge_ms'] for row in history]
    statuses = Counter(row.get('ask_status') for row in history)
    return {
        'qid': item.get('_qid'),
        'query': item.get('query'),
        'status': item.get('status'),
        'reason': item.get('reason'),
        'citations': len(citations),
        'claims_count': len(claims),
        'claim_chars': [len(claim['text']) for claim in claims],
        'claim_chars_total': sum(len(claim['text']) for claim in claims),
        'judged_pair_count': len(pairs),
        'lexical_guard_unrelated': len(decisions),
        'judge_user_chars': user_chars,
        'judge_item_chars': sum(len(pair['claim']) + len(pair['evidence'])
                                for pair in pairs),
        'pairs': [{'pair_id': pair['pair_id'], 'claim_chars': len(pair['claim']),
                    'evidence_chars': len(pair['evidence']),
                    'citation_n': pair['citation_n']} for pair in pairs],
        'first3_claims': {
            'claim_count': len(claims[:3]),
            'pair_count': len(first_pairs),
            'judge_user_chars': first_user_chars,
            'input_reduction': (round(1 - first_user_chars / user_chars, 4)
                                if user_chars else 0),
            'claim_coverage': round(len(claims[:3]) / len(claims), 4) if claims else 0,
        },
        'live': {
            'judge_ms': item.get('judge_ms'),
            'generation_ms': item.get('generation_ms'),
            'took_ms': item.get('took_ms'),
            'client_elapsed_ms': item.get('_client_elapsed_ms'),
        },
        'history': {
            'n': len(values),
            'min_ms': round(min(values), 3) if values else None,
            'p50_ms': percentile(values, 0.50),
            'p95_ms': percentile(values, 0.95),
            'max_ms': round(max(values), 3) if values else None,
            'statuses': dict(statuses),
            'last5': [{'ts': row.get('ts'), 'judge_ms': row.get('judge_ms'),
                        'ask_status': row.get('ask_status'), 'reason': row.get('reason')}
                      for row in history[-5:]],
        },
    }


def main():
    server = load_server()
    records = read_ask_records()
    live = json.loads(LIVE.read_text(encoding='utf-8'))
    targets = [profile_target(server, item, records) for item in live]
    values = [row['judge_ms'] for row in records]
    buckets = Counter(judge_bucket(value) for value in values)
    gt20 = sum(1 for value in values if value > 20000)
    gt30 = sum(1 for value in values if value > 30000)
    gt60 = sum(1 for value in values if value >= 60000)
    result = {
        'meta': {
            'task': 'H28', 'mode': 'read-only',
            'sources': [str(ACCESS), str(LIVE), str(SERVER)],
            'note': 'd0_access.jsonl does not store claims text/count; claims were captured from the two live /ask responses.',
        },
        'judge_structure': {
            'server_class': 'ThreadingHTTPServer',
            'daemon_threads': True,
            'requests_per_ask': 1,
            'batch_mode': 'one JSON request containing all judged claim-evidence pairs',
            'timeout_seconds': server.LLM_TIMEOUT,
            'retry_attempts': 1,
            'max_attempts': 2,
            'worst_single_request_seconds': server.LLM_TIMEOUT * 2,
            'shared_judge_lock': False,
        },
        'targets': targets,
        'judge_ms_distribution': {
            'n': len(values),
            'min_ms': round(min(values), 3) if values else None,
            'p50_ms': percentile(values, 0.50),
            'p90_ms': percentile(values, 0.90),
            'p95_ms': percentile(values, 0.95),
            'max_ms': round(max(values), 3) if values else None,
            'buckets': dict(buckets),
            'gt_20s': gt20,
            'gt_20s_rate': round(gt20 / len(values), 4) if values else 0,
            'gt_30s': gt30,
            'gt_30s_rate': round(gt30 / len(values), 4) if values else 0,
            'gte_60s': gt60,
        },
        'concurrency': {
            'code_basis': 'Server(ThreadingHTTPServer), daemon_threads=True; each /ask runs in its own handler thread.',
            'judge_locks': 'call_llm and verify_answer use only local state; no shared connection or judge lock. LOG_LOCK only serializes the access-log append.',
            'parallel_2_worst_local_s': 60,
            'parallel_3_worst_local_s': 60,
            'parallel_2_worst_if_provider_serializes_s': 120,
            'parallel_3_worst_if_provider_serializes_s': 180,
            'caveat': 'Provider concurrency/rate limits are not observable from the repo; local code is concurrency-safe.',
        },
        'schemes': {
            'parallel_judge_2_3': {
                'worst_local_s': 60,
                'coverage': 'unchanged',
                'request_multiplier': '2-3x',
                'cost': 'more requests and repeated system/evidence tokens; any shard failure degrades the whole answer',
                'note': 'Parallelism lowers wall-clock only if provider serves shards concurrently; retry still leaves a 60s local worst case.',
            },
            'timeout_20_no_retry': {
                'worst_s': 20,
                'coverage': 'unchanged',
                'cost': 'no extra tokens; higher degraded probability',
                'history_gt_20s': f'{gt20}/{len(values)} ({round(gt20 / len(values) * 100, 2)}%)',
                'history_gt_30s': f'{gt30}/{len(values)} ({round(gt30 / len(values) * 100, 2)}%)',
            },
            'first_3_claims': {
                'request_count_delta': 0,
                'coverage': '3/8 dev-018, 3/9 test-010; remaining claims unverified',
                'worst_s': 60,
                'cost': 'coverage loss; one batch remains one request',
                'target_reduction': {target['qid']: target['first3_claims'] for target in targets},
            },
        },
        'recommendation': {
            'primary': 'parallel_judge_2_3',
            'reason': 'Only option preserving claim coverage; use 3-way evidence grouping to reduce wall-clock.',
            'condition': 'Also disable the second retry to cap the local worst case at 30s; otherwise the worst remains 60s.',
            'reject': 'timeout_20_no_retry is not preferred because 6.36% of historical judge calls exceed 20s, raising demo degraded risk; first_3_claims loses coverage.',
        },
    }
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps({
        'targets': [{target['qid']: {'claims': target['claims_count'],
                                     'pairs': target['judged_pair_count'],
                                     'judge_ms': target['live']['judge_ms']}}
                    for target in targets],
        'judge_n': len(values),
        'p50': result['judge_ms_distribution']['p50_ms'],
        'p95': result['judge_ms_distribution']['p95_ms'],
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
