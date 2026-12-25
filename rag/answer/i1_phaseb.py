#!/usr/bin/env python3
"""I1 Phase B: S1 online hard gates with read-only measurement.

The production Q file is changed before this script starts. This script never
edits production code or indexes. It records the dynamic and fixed-doc79
paragraph MRRs, then runs the six online regression groups and I0 layer 3.
"""

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path


sys.dont_write_bytecode = True

ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = ROOT / 'rag/answer'
CURRENT = ROOT / 'rag/current'
SERVER_PATH = CURRENT / 'server.py'
INDEX_PATH = CURRENT / 'static/index.html'
EVALSET = ANSWER / 'p2_evalset.jsonl'
I0_JSON = ANSWER / 'i0_baseline.json'
WORDLIST = ANSWER / 'i1_stopwords_wordlist.json'
OUT_JSON = ANSWER / 'i1_phaseb.json'
OUT_REPORT = ANSWER / 'i1_phaseb_report.md'
DEV_PATH = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
CAND_PATH = Path.home() / 'search3_work/rag/eval/candidates_20261120.csv'
D0_BASELINE = Path.home() / 'search3_work/rag/app/d0_baseline_top10.json'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

K_EXPECTED = {
    'dev_any': 14,
    'dev_all': 11,
    'dev_mrr_floor': 0.5343,
    'dev_mrr_expected': 0.544118,
    'time': 10,
    'f0': 4,
    'demo': 8,
    'entity': 6,
    'anomaly_total': 8,
    'anomaly_non_super': 3,
    'robust_200': 30,
    'robust_400': 10,
    'bench_n': 600,
    'bench_p95': 345.0,
    'answered': 67,
    'over_refusal': 13,
    'citation': 51,
    'support_micro': 0.980519,
    'judge_p95': 11265.0,
    'super_refusal': 20,
    'super_search_200': 20,
}

DEMO_CASES = [
    (1, 'dev-001', 8765, 'answered',
     '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'),
    (2, 'dev-018', 8765, 'answered',
     '以同等学力申请硕士学位，课程考试有什么要求？'),
    (3, 'test-007', 8765, 'answered',
     '农业经济管理类专业教指委“本科教学质量与教学改革工程”项目的申报截止时间是什么时候？'),
    (4, 'test-010', 8765, 'answered',
     '2013-2014学年第一学期本科生选课的时间安排是什么？'),
    (5, 'dev-019', 8765, 'refused',
     '2030年中国人民大学本科招生简章什么时候发布？'),
    (6, 'dev-024', 8765, 'refused',
     '智能信息检索导论 教学大纲 考核方式'),
    (7, 'dev-004', 8765, 'answered',
     '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？'),
    (8, 'dev-001', 8766, 'degraded',
     '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'),
]


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_jsonl(path):
    with open(path, encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def http_json(url, timeout, payload=None):
    data = None
    headers = {'Accept': 'application/json'}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(
        url, data=data, headers=headers, method='POST' if data else 'GET')
    started = time.perf_counter()
    try:
        with OPENER.open(request, timeout=timeout) as response:
            raw = response.read()
            status = response.status
            error = None
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        status = exc.code
        error = f'HTTPError: {exc}'
    except Exception as exc:
        return None, None, round((time.perf_counter() - started) * 1000, 3), \
            f'{type(exc).__name__}: {exc}'
    elapsed = round((time.perf_counter() - started) * 1000, 3)
    try:
        body = json.loads(raw.decode('utf-8'))
    except Exception as exc:
        return status, None, elapsed, \
            f'invalid_json: {type(exc).__name__}: {exc}; body={raw[:300]!r}'
    return status, body, elapsed, error


def search_once(base, query, top=50, timeout=90):
    url = base + '/search?' + urllib.parse.urlencode({'q': query, 'top': top})
    status, body, elapsed, error = http_json(url, timeout)
    return {'http_status': status, 'response': body,
            'client_ms': elapsed, 'client_error': error}


def ask_once(base, query, timeout=180):
    url = base + '/ask?' + urllib.parse.urlencode({'q': query})
    status, body, elapsed, error = http_json(url, timeout)
    return {'http_status': status, 'response': body,
            'client_ms': elapsed, 'client_error': error}


def health(base):
    status, body, elapsed, error = http_json(base + '/health', 10)
    return {'http_status': status, 'body': body,
            'client_ms': elapsed, 'error': error}


def compact_response(body):
    body = body or {}
    verification = body.get('verification') or {}
    time_meta = body.get('time_meta') or {}
    return {
        'status': body.get('status'),
        'reason': body.get('reason'),
        'answer_len': len(body.get('answer') or ''),
        'citations': [{
            'n': item.get('n'), 'para_id': item.get('para_id'),
            'sha1': item.get('sha1'), 'title': item.get('title'),
        } for item in body.get('citations') or []],
        'verification': {
            'citation_count': verification.get('citation_count'),
            'support_count': verification.get('support_count'),
            'citation_support_rate': verification.get('citation_support_rate'),
            'claims': len(verification.get('claims') or []),
            'reason': verification.get('reason'),
        },
        'generation_ms': body.get('generation_ms'),
        'judge_ms': body.get('judge_ms'),
        'took_ms': body.get('took_ms'),
        'time_meta': {
            'dedupe_removed': time_meta.get('dedupe_removed'),
            'adjacent_expanded': time_meta.get('adjacent_expanded'),
            'time_changed': time_meta.get('time_changed'),
            'entity_changed': time_meta.get('entity_changed'),
        },
    }


def load_runtime():
    i1 = load_module('i1b_stopwords', ANSWER / 'i1_stopwords.py')
    i0, server, h2 = i1.load_runtime()
    wordlist = json.loads(WORDLIST.read_text(encoding='utf-8'))
    target = wordlist['variants']['s1']
    i1.configure_variant(server, target)
    if len(server.Q.DOMAIN_STOP) != 122:
        raise AssertionError(f'DOMAIN_STOP len={len(server.Q.DOMAIN_STOP)}')
    if server.Q.DOMAIN_STOP != frozenset(target):
        raise AssertionError('DOMAIN_STOP is not the frozen S1 set')
    return i1, i0, server, h2, wordlist


def run_dev(i1, i0, server, h2):
    queries = [row for row in load_jsonl(DEV_PATH) if row['answerable']]
    with open(CAND_PATH, encoding='utf-8', newline='') as handle:
        candidates = {row['candidate_id']: row
                      for row in csv.DictReader(handle)}
    rows = []
    for index, query in enumerate(queries, 1):
        candidate = candidates.get(query['source_candidate_id'])
        if candidate is None:
            raise RuntimeError(f"missing candidate: {query['qid']}")
        gold_ids, gold_spans = i1.dev_gold(server, h2, query, candidate)
        layer1 = i1.offline_search(server, query['query'])
        rank = i1.first_rank(layer1.get('result_shas') or [],
                             [candidate['sha1']])
        layer1['first_gold_rank'] = rank
        layer1['doc_recall_at_50'] = bool(rank and rank <= 50)
        layer2 = i1.compact_l2(i0.offline_top5(
            server, query['query'], gold_ids, gold_spans,
            query.get('key_points') or [], query.get('evidence_snippets') or []))
        rows.append({
            'qid': query['qid'], 'query': query['query'],
            'gold_sha1': [candidate['sha1']],
            'gold_para_ids': gold_ids,
            'layer1': {key: layer1.get(key) for key in
                       ('semantics', 'hits', 'first_gold_rank',
                        'doc_recall_at_50')},
            'layer2': layer2,
        })
        print(f'[dev {index}/18] {query["qid"]} doc={rank} '
              f'l2={layer2["mrr"]}', flush=True)
    doc17 = [row for row in rows if row['layer1']['doc_recall_at_50']]
    metrics = {
        'n_doc17': len(doc17),
        'hit_any': sum(row['layer2']['hit_any'] for row in doc17),
        'hit_all': sum(row['layer2']['hit_all'] for row in doc17),
        'mrr': round(sum(row['layer2']['mrr'] for row in doc17) /
                     len(doc17), 6) if doc17 else None,
        'all18_hit_any': sum(row['layer2']['hit_any'] for row in rows),
        'all18_hit_all': sum(row['layer2']['hit_all'] for row in rows),
        'all18_mrr': round(sum(row['layer2']['mrr'] for row in rows) /
                           len(rows), 6) if rows else None,
    }
    checks = {
        'n_doc17': len(doc17) == 17,
        'hit_any_ge_14': metrics['hit_any'] >= 14,
        'hit_all_ge_11': metrics['hit_all'] >= 11,
        'mrr_ge_0.5343': round(metrics['mrr'], 4) >= 0.5343,
        'mrr_near_expected_0.5441': round(metrics['mrr'], 4) == 0.5441,
    }
    return {'metrics': metrics, 'checks': checks,
            'pass': all(checks.values()), 'rows': rows}


def run_f0(server):
    module = load_module('i1b_f0', ROOT / 'rag/h5c/h5c_f0_check.py')
    baseline = json.loads(module.BASELINE.read_text(encoding='utf-8'))
    rows = []
    for qid in module.QIDS:
        query = baseline[qid]['query']
        got = module.current_results(server, query)
        expected = [{'rank': item['rank'], 'sha1': item['sha1'],
                     'score': item['score']}
                    for item in baseline[qid]['results'][:10]]
        rows.append({'qid': qid, 'query': query, 'got': got,
                     'expected': expected, 'identical': got == expected})
    return {'n': len(rows), 'matches': sum(row['identical'] for row in rows),
            'pass': all(row['identical'] for row in rows), 'rows': rows}


def run_time(base):
    module = load_module('i1b_time_cases', ROOT / 'rag/h2/h2_time_cases.py')
    rows = []
    for index, query in enumerate(module.QUERIES, 1):
        result = search_once(base, query, top=5, timeout=90)
        body = result.get('response') or {}
        results = body.get('results') or []
        row = {
            'case': index, 'query': query,
            'http_status': result['http_status'],
            'client_error': result['client_error'],
            'time_intent': body.get('time_intent'),
            'time_changed': body.get('time_changed'),
            'result_count': len(results),
            'top5_sha1': [item.get('sha1') for item in results[:5]],
        }
        row['pass'] = (row['http_status'] == 200 and row['result_count'] == 5)
        rows.append(row)
        print(f'[time {index}/10] {row["http_status"]} n={row["result_count"]} '
              f'intent={row["time_intent"]}', flush=True)
    return {'cases': rows, 'pass_count': sum(row['pass'] for row in rows),
            'total': len(rows), 'pass': all(row['pass'] for row in rows)}


def run_demo(base, degraded_base):
    expected = {item['index']: item['status'] for item in json.loads(
        (ANSWER / 'h62_demo/expected_demo.json').read_text(encoding='utf-8'))['items']}
    rows = []
    for index, qid, port, exp, query in DEMO_CASES:
        target = degraded_base if port == 8766 else base
        result = ask_once(target, query, timeout=60 if port == 8766 else 180)
        body = result.get('response') or {}
        status = body.get('status') if isinstance(body, dict) else None
        row = {
            'index': index, 'qid': qid, 'port': port, 'query': query,
            'http_status': result['http_status'], 'status': status,
            'reason': body.get('reason') if isinstance(body, dict) else None,
            'client_error': result['client_error'],
            'expected': exp, 'expected_match': status == exp,
            'terminal': status in ('answered', 'refused', 'degraded'),
            'citations': len(body.get('citations') or [])
            if isinstance(body, dict) else 0,
            'first_pub_date': next(
                (item.get('pub_date') for item in body.get('citations') or []
                 if item.get('pub_date')), None) if isinstance(body, dict) else None,
        }
        rows.append(row)
        print(f'[demo {index}/8] {qid}@{port} {status} expected={exp}', flush=True)
    differences = [row for row in rows if not row['expected_match']]
    return {'n': len(rows), 'matches': len(rows) - len(differences),
            'differences': differences,
            'pass': len(rows) == 8 and not differences and
                    all(row['terminal'] for row in rows), 'rows': rows}


def run_entity(server):
    module = load_module('i1b_entity', ROOT / 'rag/h7_3/h7_3_cases.py')
    cases = []
    for pair, query in module.CASES:
        search = module.search_case(server, query)
        ask = module.ask_case(server, query)
        cases.append({
            'pair': pair, 'query': query,
            'search': {
                'top1_conflict': search.get('top1_conflict'),
                'entity_changed': search.get('entity_changed'),
                'entity_reordered': search.get('entity_reordered'),
                'top5_pure_biyi': search.get('top5_pure_biyi'),
            },
            'ask': {
                'top1_conflict': ask.get('top1_conflict'),
                'entity_changed': ask.get('entity_changed'),
                'entity_reordered': ask.get('entity_reordered'),
                'top5_pure_biyi': ask.get('top5_pure_biyi'),
            },
        })
        print(f'[entity] {pair} search={search.get("top1_conflict")} '
              f'ask={ask.get("top1_conflict")}', flush=True)
    latest = [item for item in cases if item['query'] == module.LATEST_QUERY]
    passed = (len(cases) == 6 and all(
        not item['search']['top1_conflict'] and
        not item['ask']['top1_conflict'] for item in cases) and
        len(latest) == 1 and not latest[0]['search']['top5_pure_biyi'])
    return {'n': len(cases), 'pass': passed, 'cases': cases}


def run_sample50(server, base):
    module = load_module('i1b_h32', ROOT / 'rag/h32/h32_sample50.py')
    cases, _pools = module.build_cases()
    conn = server.open_db()
    rows = []
    try:
        for index, case in enumerate(cases, 1):
            query = case['query']
            _original, used, _expr, _semantics, _hits = server.fast_query(conn, query)
            terms = module.center_terms(server, used)
            response = search_once(base, query, top=5, timeout=90)
            body = response.get('response') or {}
            results = body.get('results') or []
            title = (results[0].get('title') if results else '') or ''
            label, hits = module.overlap_label(terms, title)
            row = {
                'qid': f'H32-{index:03d}', 'category': case['category'],
                'source': case['source'], 'query': query,
                'used': used, 'center_terms': terms,
                'http_status': response['http_status'],
                'result_count': len(results), 'top1_title': title,
                'top1_overlap': label, 'top1_hits': hits,
                'error': response['client_error'],
            }
            if case['category'] == '超语料':
                ask = ask_once(base, query, timeout=180)
                ask_body = ask.get('response') or {}
                row['ask'] = {
                    'http_status': ask['http_status'],
                    'status': ask_body.get('status'),
                    'reason': ask_body.get('reason'),
                    'error': ask['client_error'],
                }
            rows.append(row)
            print(f'[sample {index}/50] {row["qid"]} '
                  f'{row["category"]} {row["top1_overlap"]}', flush=True)
    finally:
        conn.close()
    non_super = [row for row in rows if
                 row['category'] != '超语料' and row['top1_overlap'] == 'no']
    anomalies = [row for row in rows if row['top1_overlap'] == 'no']
    ooc = [row for row in rows if row['category'] == '超语料']
    refused = sum((row.get('ask') or {}).get('status') == 'refused' for row in ooc)
    http_ok = all(row['http_status'] == 200 for row in rows)
    checks = {
        'all_search_200': http_ok,
        'non_super_anomalies_le_3': len(non_super) <= 3,
        'total_anomalies_not_up': len(anomalies) <= 8,
        'ooc_refused_10': refused == 10,
    }
    return {'n': len(rows), 'checks': checks, 'pass': all(checks.values()),
            'non_super_anomaly_count': len(non_super),
            'non_super_anomaly_qids': [row['qid'] for row in non_super],
            'anomaly_count': len(anomalies),
            'anomaly_qids': [row['qid'] for row in anomalies],
            'ooc_refused': refused, 'ooc_n': len(ooc), 'rows': rows}


def run_robust(server, base):
    module = load_module('i1b_h31', ROOT / 'rag/h31/h31_robust.py')
    cases = [{'id': item[0], 'category': item[1], 'query': item[2]}
             for item in module.CASES]
    conn = server.open_db()
    plans = {}
    try:
        for case in cases:
            _o, used, expr, semantics, hits = server.fast_query(conn, case['query'])
            plans[case['id']] = {'used': used, 'expression': expr,
                                 'semantics': semantics, 'hits': hits}
    finally:
        conn.close()
    rows = []
    for index, case in enumerate(cases, 1):
        search = search_once(base, case['query'], top=5, timeout=90)
        ask = ask_once(base, case['query'], timeout=180)
        rows.append({
            **case, 'plan': plans[case['id']],
            'search': {'http_status': search['http_status'],
                       'error': search['client_error'],
                       'result_count': len((search.get('response') or {}).get('results') or [])},
            'ask': {'http_status': ask['http_status'],
                    'error': ask['client_error'],
                    'status': (ask.get('response') or {}).get('status')},
        })
        print(f'[robust {index}/20] search={search["http_status"]} '
              f'ask={ask["http_status"]}', flush=True)
    statuses = [row[api]['http_status'] for row in rows
                for api in ('search', 'ask')]
    five_xx = [row['id'] for row in rows for api in ('search', 'ask')
               if (row[api]['http_status'] or 0) >= 500]
    crashed = [row['id'] for row in rows for api in ('search', 'ask')
               if (row[api]['http_status'] is None
                   or (row[api]['http_status'] or 0) >= 500
                   or (row[api]['error']
                       and row[api]['http_status'] not in (200, 400)))]
    checks = {
        'http_200_30': statuses.count(200) == 30,
        'http_400_10': statuses.count(400) == 10,
        'five_xx_0': not five_xx,
        'crashed_0': not crashed,
    }
    return {'n': len(rows), 'checks': checks, 'pass': all(checks.values()),
            'http_200': statuses.count(200), 'http_400': statuses.count(400),
            'five_xx': five_xx, 'crashed': crashed, 'rows': rows}


def percentile(values, fraction):
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


def run_bench(base):
    module = load_module('i1b_h5g', ROOT / 'rag/h5g/h5g_bench.py')
    query_rows = module.query_rows()
    per_query, samples, errors = [], [], []
    for qid, query in query_rows:
        for _ in range(3):
            search_once(base, query, top=10, timeout=30)
        local = []
        server_ms = []
        for _round in range(30):
            result = search_once(base, query, top=10, timeout=30)
            if result['http_status'] != 200:
                errors.append({'qid': qid, 'status': result['http_status'],
                               'error': result['client_error']})
                break
            local.append(result['client_ms'])
            server_ms.append(float((result.get('response') or {}).get('took_ms') or 0))
        if len(local) != 30:
            continue
        samples.extend(local)
        per_query.append({
            'qid': qid, 'query': query, 'n': len(local),
            'p50_ms': round(percentile(local, 0.50), 2),
            'p95_ms': round(percentile(local, 0.95), 2),
            'max_ms': round(max(local), 2),
            'server_p95_ms': round(percentile(server_ms, 0.95), 2),
        })
        print(f'[bench {len(per_query)}/{len(query_rows)}] {qid} '
              f'p95={per_query[-1]["p95_ms"]}', flush=True)
    overall = {
        'n': len(samples),
        'p50_ms': round(percentile(samples, 0.50), 2) if samples else None,
        'p95_ms': round(percentile(samples, 0.95), 2) if samples else None,
        'mean_ms': round(statistics.fmean(samples), 2) if samples else None,
        'max_ms': round(max(samples), 2) if samples else None,
    }
    checks = {
        'n_600': overall['n'] == 600,
        'p95_le_345': bool(overall['p95_ms'] is not None and
                           overall['p95_ms'] <= 345.0),
        'no_errors': not errors,
    }
    return {'queries': len(query_rows), 'rounds': 30, 'overall': overall,
            'checks': checks, 'pass': all(checks.values()),
            'errors': errors, 'per_query': per_query}


def run_l3(base, coverage_module):
    rows_payload = load_jsonl(EVALSET)
    rows = []
    for index, query in enumerate(rows_payload, 1):
        first = ask_once(base, query['query'], timeout=180)
        first_body = first.get('response') or {}
        first_status = first_body.get('status') if isinstance(first_body, dict) else None
        row = {
            'qid': query['qid'], 'query': query['query'],
            'category': query['category'], 'answerable': query['answerable'],
            'gold_para_ids': query.get('gold_para_ids') or [],
            'key_points': query.get('key_points') or [],
            'layer3': {
                'http_status': first['http_status'],
                'status': first_status or 'error',
                'reason': first_body.get('reason') if isinstance(first_body, dict) else None,
                'client_error': first['client_error'],
                'response': compact_response(first_body),
            },
            'retry': None, 'retry_recovered': None,
        }
        if first_status == 'degraded':
            time.sleep(1.0)
            retry = ask_once(base, query['query'], timeout=180)
            retry_body = retry.get('response') or {}
            retry_status = retry_body.get('status') if isinstance(retry_body, dict) else None
            row['retry'] = {
                'http_status': retry['http_status'], 'status': retry_status,
                'reason': retry_body.get('reason') if isinstance(retry_body, dict) else None,
                'client_error': retry['client_error'],
            }
            row['retry_recovered'] = retry_status not in (None, 'degraded')
        response = first_body if isinstance(first_body, dict) else {}
        if first_status == 'answered' and response.get('answer'):
            row['term_coverage'] = coverage_module.term_coverage(
                response.get('answer'), row['key_points'])
            row['judge_coverage'] = coverage_module.coverage_call(
                row['query'], response.get('answer'), row['key_points'])
        else:
            row['term_coverage'] = []
            row['judge_coverage'] = {
                'status': 'no_answer' if first_status == 'refused' else 'not_answered',
                'points': [None] * len(row['key_points']),
            }
        rows.append(row)
        print(f'[L3 {index}/100] {row["qid"]} {row["layer3"]["status"]} '
              f'coverage={row["judge_coverage"].get("status")}', flush=True)

    for row in rows_payload:
        pass
    answerable = [row for row in rows if row['answerable']]
    refusals = [row for row in rows if not row['answerable']]
    for row in refusals:
        search = search_once(base, row['query'], top=50, timeout=90)
        row['search'] = {'http_status': search['http_status'],
                         'client_error': search['client_error']}
    i0 = load_module('i1b_l3_i0', ANSWER / 'i0_baseline.py')
    answer_summary = i0.ask_summary(rows, coverage_module)
    refusal_summary = i0.refusal_summary(rows)
    judge_p95 = answer_summary['timing_all80']['judge_ms']['p95']
    checks = {
        'answered_ge_67': answer_summary['answered'] >= 67,
        'over_refusal_le_13': answer_summary['over_refusal'] <= 13,
        'degraded_0': answer_summary['degraded'] == 0,
        'error_0': answer_summary['error'] == 0,
        'under_refusal_0': refusal_summary['under_refusal'] == 0,
        'citation_ge_51': answer_summary['citation_gold_hit_all80'] >= 51,
        'support_micro_ge_0.980519': (answer_summary['support_micro_answered']['rate']
                                       is not None and
                                       answer_summary['support_micro_answered']['rate'] >=
                                       0.980519),
        'judge_p95_le_11265': judge_p95 is not None and judge_p95 <= 11265.0,
        'super_refused_20': refusal_summary['refused'] == 20,
        'super_search_200_20': all(row.get('search', {}).get('http_status') == 200
                                   for row in refusals),
    }
    return {'answerable': answer_summary, 'refusal': refusal_summary,
            'judge_p95_ms': judge_p95, 'checks': checks,
            'pass': all(checks.values()), 'rows': rows}


def run_p2(i1, i0, server):
    rows_payload = load_jsonl(EVALSET)
    baseline = json.loads(I0_JSON.read_text(encoding='utf-8'))
    fixed79_qids = {row['qid'] for row in baseline['per_query']
                    if row['answerable'] and row['layer1']['doc_recall_at_50']}
    rows = []
    for index, query in enumerate(rows_payload, 1):
        if not query['answerable']:
            continue
        layer1 = i1.offline_search(server, query['query'])
        rank = i1.first_rank(layer1.get('result_shas') or [], query['gold_sha1'])
        layer1['first_gold_rank'] = rank
        layer2 = i1.compact_l2(i0.offline_top5(
            server, query['query'], query['gold_para_ids'],
            query.get('gold_spans') or [], query.get('key_points') or [],
            query.get('evidence_snippets') or []))
        rows.append({'qid': query['qid'], 'category': query['category'],
                     'layer1': layer1, 'layer2': layer2})
        print(f'[p2 {index}/100] {query["qid"]} doc={rank} '
              f'l2={layer2["mrr"]}', flush=True)
    def metrics(selected):
        n = len(selected)
        return {
            'n': n,
            'r10': sum(bool((row['layer1'].get('first_gold_rank') or 0) <= 10)
                       for row in selected),
            'r50': sum(bool((row['layer1'].get('first_gold_rank') or 0) <= 50)
                       for row in selected),
            'doc_mrr': round(sum(1.0 / row['layer1']['first_gold_rank']
                                 if row['layer1'].get('first_gold_rank') and
                                 row['layer1']['first_gold_rank'] <= 10 else 0.0
                                 for row in selected) / n, 6) if n else None,
            'any': sum(row['layer2']['hit_any'] for row in selected),
            'all': sum(row['layer2']['hit_all'] for row in selected),
            'l2_mrr': round(sum(row['layer2']['mrr'] for row in selected) / n, 6)
            if n else None,
            'points': sum(row['layer2']['point_hits'] for row in selected),
            'point_total': sum(row['layer2']['point_total'] for row in selected),
        }
    dynamic = [row for row in rows
               if (row['layer1'].get('first_gold_rank') or 999) <= 50]
    fixed = [row for row in rows if row['qid'] in fixed79_qids]
    return {
        'all80': metrics(rows),
        'dynamic_doc_hit': metrics(dynamic),
        'fixed_doc79': metrics(fixed),
        'fixed_doc79_qids': sorted(fixed79_qids),
        'dynamic_qids': [row['qid'] for row in dynamic],
        'rows': rows,
    }


def checks_all(stages):
    return {
        'dev': stages.get('dev', {}).get('pass', False),
        'time': stages.get('time', {}).get('pass', False),
        'f0': stages.get('f0', {}).get('pass', False),
        'demo': stages.get('demo', {}).get('pass', False),
        'entity': stages.get('entity', {}).get('pass', False),
        'sample50': stages.get('sample50', {}).get('pass', False),
        'robust': stages.get('robust', {}).get('pass', False),
        'bench': stages.get('bench', {}).get('pass', False),
        'l3': stages.get('l3', {}).get('pass', False),
    }


def build_report(result):
    dev = result['stages'].get('dev', {})
    dm = dev.get('metrics', {})
    time_s = result['stages'].get('time', {})
    f0 = result['stages'].get('f0', {})
    demo = result['stages'].get('demo', {})
    entity = result['stages'].get('entity', {})
    sample = result['stages'].get('sample50', {})
    robust = result['stages'].get('robust', {})
    bench = result['stages'].get('bench', {})
    l3 = result['stages'].get('l3', {})
    a3 = l3.get('answerable', {})
    r3 = l3.get('refusal', {})
    p2 = result['stages'].get('p2', {})
    dynamic = p2.get('dynamic_doc_hit', {})
    fixed = p2.get('fixed_doc79', {})
    checks = result['checks']
    lines = [
        ('结论：' + ('S1 全门通过，准予保留；未回退。' if result['pass']
                    else 'S1 至少一门失败，必须回退；失败项见下。')),
        (f"dev：doc17 {dm.get('hit_any')}/{dm.get('hit_all')}/"
         f"{dm.get('mrr')}（门 14/11/≥0.5343，预期 0.5441）"
         f"；修正口径=I1 fast_query+offline_top5。"),
        (f"时间 {time_s.get('pass_count')}/{time_s.get('total')}；"
         f"F0 {f0.get('matches')}/{f0.get('n')}；"
         f"demo {demo.get('matches')}/{demo.get('n')} 差异 "
         f"{len(demo.get('differences') or [])}；实体 {entity.get('n') if entity.get('pass') else 0}/6。"),
        (f"50 抽样：非超语料异常 {sample.get('non_super_anomaly_count')}/3 "
         f"{sample.get('non_super_anomaly_qids')}；总异常 {sample.get('anomaly_count')}/8；"
         f"OOC 拒答 {sample.get('ooc_refused')}/{sample.get('ooc_n')}。"),
        (f"鲁棒：200={robust.get('http_200')}/30、400={robust.get('http_400')}/10、"
         f"5xx={len(robust.get('five_xx') or [])}、crashed={len(robust.get('crashed') or [])}。"),
        (f"/search bench：n={bench.get('overall', {}).get('n')}，"
         f"p95={bench.get('overall', {}).get('p95_ms')} ms（≤345）；"
         f"max={bench.get('overall', {}).get('max_ms')} ms。"),
        (f"I0 L3：answered {a3.get('answered')}/80、over {a3.get('over_refusal')}/13、"
         f"degraded {a3.get('degraded')}、citation {a3.get('citation_gold_hit_all80')}/80、"
         f"support micro {a3.get('support_micro_answered', {}).get('rate')}。"),
        (f"I0 L3 时延：judge p95 {l3.get('judge_p95_ms')} ms（≤11265）；"
         f"term/judge coverage 见 JSON；retry_initial_degraded "
         f"{a3.get('retry_initial_degraded')}。"),
        (f"超语料：拒答 {r3.get('refused')}/20、under {r3.get('under_refusal')}、"
         f"degraded {r3.get('degraded')}；/search 200 "
         f"{sum(1 for row in l3.get('rows', []) if not row.get('answerable') and row.get('search', {}).get('http_status') == 200)}/20。"),
        (f"p2 MRR：动态 doc{dynamic.get('n')} "
         f"{dynamic.get('l2_mrr')}；固定 doc79 {fixed.get('l2_mrr')}；"
         f"dynamic any/all={dynamic.get('any')}/{dynamic.get('all')}、"
         f"fixed any/all={fixed.get('any')}/{fixed.get('all')}。"),
        (f"机制：Q 改前 {result['meta']['qfile_sha256_before'][:8]}… → 改后 "
         f"{result['meta']['qfile_sha256_after'][:8]}…；DOMAIN_STOP 122；"
         f"wordlist {result['meta']['wordlist_sha256'][:8]}…；其余字节 diff 仅常量行。"),
        (f"门禁汇总：{checks}；回退状态：{result['rollback']['status']}。"),
        ('复跑：bash rag/run.sh --port 8765（另起 8766 坏 base_url）；'
         '~/search3_venv/bin/python -B rag/answer/i1_phaseb.py '
         '--base http://127.0.0.1:8765'),
    ]
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8765')
    parser.add_argument('--degraded-base', default='http://127.0.0.1:8766')
    parser.add_argument('--out', default=str(OUT_JSON))
    parser.add_argument('--report', default=str(OUT_REPORT))
    args = parser.parse_args()

    required = ('RAG_LLM_API_KEY', 'RAG_LLM_BASE_URL', 'RAG_LLM_MODEL',
                'RAG_LLM_JUDGE_MODEL')
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise SystemExit('missing shell env: ' + ', '.join(missing) +
                         '; source ~/.config/rag_llm.env without printing it')

    started_at = now_iso()
    started = time.perf_counter()
    i1, i0, server, h2, wordlist = load_runtime()
    qpath = Path(server.Q.__file__).resolve()
    backup = qpath.with_name(qpath.name + '.bak_i1')
    before_sha = sha256_file(backup)
    after_sha = sha256_file(qpath)
    s1 = wordlist['variants']['s1']
    word_sha = sha256_text('\n'.join(sorted(s1)) + '\n')
    if word_sha != '2a420e9b4ff1195453f8d6f762a15dfbf3ea94db6a49ad6d85b280d6b43ef475':
        raise SystemExit(f'unexpected S1 wordlist sha: {word_sha}')
    if len(s1) != 122 or server.Q.DOMAIN_STOP != frozenset(s1):
        raise SystemExit('runtime DOMAIN_STOP is not S1/122')

    main_health = health(args.base)
    degraded_health = health(args.degraded_base)
    if main_health['http_status'] != 200:
        raise SystemExit(f"main server unavailable: {main_health}")

    stages = {}
    def stage(name, fn):
        print(f'--- {name} start ---', flush=True)
        stage_started = time.perf_counter()
        try:
            value = fn()
        except Exception as exc:
            value = {'pass': False, 'error': f'{type(exc).__name__}: {exc}',
                     'traceback': traceback.format_exc()}
            print(f'--- {name} ERROR {value["error"]} ---', flush=True)
        stages[name] = value
        print(f'--- {name} done {round(time.perf_counter()-stage_started, 3)}s '
              f'pass={value.get("pass")} ---', flush=True)

    stage('dev', lambda: run_dev(i1, i0, server, h2))
    stage('f0', lambda: run_f0(server))
    stage('entity', lambda: run_entity(server))
    stage('p2', lambda: run_p2(i1, i0, server))
    stage('time', lambda: run_time(args.base))
    stage('bench', lambda: run_bench(args.base))
    stage('sample50', lambda: run_sample50(server, args.base))
    stage('robust', lambda: run_robust(server, args.base))
    stage('demo', lambda: run_demo(args.base, args.degraded_base))
    coverage_module = load_module('i1b_e1b_run', ROOT / 'rag/e1/e1b_run.py')
    stage('l3', lambda: run_l3(args.base, coverage_module))

    checks = checks_all(stages)
    passed = all(checks.values())
    result = {
        'meta': {
            'started_at': started_at, 'finished_at': now_iso(),
            'duration_seconds': round(time.perf_counter() - started, 3),
            'base': args.base, 'degraded_base': args.degraded_base,
            'qfile_path': str(qpath), 'qfile_backup': str(backup),
            'qfile_sha256_before': before_sha,
            'qfile_sha256_after': after_sha,
            'server_sha256': sha256_file(SERVER_PATH),
            'index_sha256': sha256_file(INDEX_PATH),
            'evalset_sha256': sha256_file(EVALSET),
            'wordlist_sha256': word_sha,
            'wordlist_file_sha256': sha256_file(WORDLIST),
            'domain_stop_len': len(server.Q.DOMAIN_STOP),
            'domain_stop_exact_s1': server.Q.DOMAIN_STOP == frozenset(s1),
            'version': server.VERSION,
            'temperature': 0,
            'judge_timeout_seconds': int(os.environ.get('LLM_JUDGE_TIMEOUT', '45')),
            'judge_retries': 0,
            'main_health': main_health,
            'degraded_health': degraded_health,
        },
        'checks': checks,
        'pass': passed,
        'rollback': {'required': not passed,
                     'status': 'not_required' if passed else 'pending_manual_rollback'},
        'stages': stages,
    }
    report = build_report(result)
    atomic_write(args.out, json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    atomic_write(args.report, report)
    print(report, flush=True)
    print(json.dumps({'pass': passed, 'checks': checks,
                      'out': args.out, 'report': args.report},
                     ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
