#!/usr/bin/env python3
"""H10: HTTP-only /search and /ask stress benchmark against the live server."""

import argparse
import csv
import importlib.util
import json
import math
import os
import random
import re
import socket
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path.home() / 'search3_work'
DEV = WORK / 'rag/eval/queries_dev.jsonl'
MANIFEST = WORK / 'manifest_full_544615.csv'
LOG_DIR = WORK / 'rag/logs'
OUT_DIR = PROJECT / 'rag/h10'
SEARCH_OUT = OUT_DIR / 'h10_search_bench.json'
ASK_OUT = OUT_DIR / 'h10_ask_bench.json'
SEED = 20261125

DEV_ANSWERABLE = [
    'dev-001', 'dev-002', 'dev-003', 'dev-004', 'dev-005', 'dev-006',
    'dev-007', 'dev-008', 'dev-009', 'dev-010', 'dev-011', 'dev-012',
    'dev-013', 'dev-014', 'dev-015', 'dev-016', 'dev-017', 'dev-018',
]
DEV_REFUSAL = [f'dev-{index:03d}' for index in range(19, 25)]
ASK_DEV = ['dev-001', 'dev-002', 'dev-003', 'dev-004', 'dev-005',
           'dev-006', 'dev-011', 'dev-013', 'dev-016', 'dev-018']
ASK_TIME = [0, 5]
KEY_PATTERNS = {
    'sk_token': re.compile(r'sk-[A-Za-z0-9_-]{8,}'),
    'bearer': re.compile(r'Bearer\s+[A-Za-z0-9._-]{8,}', re.IGNORECASE),
    'api_key': re.compile(r'api[_-]?key', re.IGNORECASE),
    'env_key_name': re.compile(r'RAG_LLM(?:_JUDGE)?_API_KEY'),
}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read_dev():
    records = {}
    with DEV.open(encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get('split') == 'dev':
                records[record['qid']] = record
    missing = [qid for qid in DEV_ANSWERABLE + DEV_REFUSAL if qid not in records]
    if missing:
        raise SystemExit(f'missing dev qids: {missing}')
    return records


def sample_manifest(count=18):
    rng = random.Random(SEED)
    reservoir = []
    eligible = 0
    with MANIFEST.open(newline='', encoding='utf-8') as handle:
        for row_number, row in enumerate(csv.DictReader(handle), 1):
            title = re.sub(r'\s+', ' ', (row.get('title') or '')).strip()
            if len(title) < 8 or len(title) > 120:
                continue
            if not any(char.isalpha() or '\u4e00' <= char <= '\u9fff'
                       for char in title):
                continue
            eligible += 1
            item = {'row_number': row_number, 'sha1': row.get('sha1'),
                    'title': title, 'url': row.get('ta_url')}
            if len(reservoir) < count:
                reservoir.append(item)
            else:
                slot = rng.randrange(eligible)
                if slot < count:
                    reservoir[slot] = item
    if len(reservoir) != count:
        raise SystemExit(f'manifest sample short: {len(reservoir)}/{count}')
    return {'seed': SEED, 'eligible_rows': eligible, 'rows': reservoir}


def read_queries():
    dev = read_dev()
    time_module = load_module('h10_time_cases', PROJECT / 'rag/h2/h2_time_cases.py')
    entity_module = load_module('h10_entity_cases', PROJECT / 'rag/h7_3/h7_3_cases.py')
    sampled = sample_manifest(18)
    random_rows = sampled['rows']
    search_queries = []
    for qid in DEV_ANSWERABLE:
        search_queries.append({'source': 'dev', 'qid': qid,
                               'query': dev[qid]['query']})
    for index, query in enumerate(time_module.QUERIES, 1):
        search_queries.append({'source': 'time', 'qid': f'time-{index}',
                               'query': query})
    for index, (pair, query) in enumerate(entity_module.CASES, 1):
        search_queries.append({'source': 'entity', 'qid': f'entity-{index}',
                               'pair': pair, 'query': query})
    for index, row in enumerate(random_rows[:16], 1):
        search_queries.append({'source': 'manifest', 'qid': f'random-{index}',
                               'query': row['title'], 'manifest_sha1': row['sha1'],
                               'manifest_row': row['row_number']})

    ask_queries = []
    for qid in ASK_DEV:
        ask_queries.append({'source': 'dev', 'qid': qid,
                            'query': dev[qid]['query']})
    for qid in DEV_REFUSAL:
        ask_queries.append({'source': 'refusal', 'qid': qid,
                            'query': dev[qid]['query']})
    for case_index in ASK_TIME:
        ask_queries.append({'source': 'time', 'qid': f'time-{case_index + 1}',
                            'query': time_module.QUERIES[case_index]})
    for index, row in enumerate(random_rows[16:18], 1):
        ask_queries.append({'source': 'manifest', 'qid': f'ask-random-{index}',
                            'query': row['title'], 'manifest_sha1': row['sha1'],
                            'manifest_row': row['row_number']})
    if len(search_queries) != 50 or len(ask_queries) != 20:
        raise SystemExit(f'bad query counts: search={len(search_queries)} ask={len(ask_queries)}')
    return search_queries, ask_queries, sampled


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return round(ordered[lower], 3)
    value = ordered[lower] * (upper - position) + ordered[upper] * (position - lower)
    return round(value, 3)


def stats(values):
    clean = [float(value) for value in values if value is not None]
    return {'n': len(clean), 'p50': percentile(clean, 0.50),
            'p95': percentile(clean, 0.95),
            'max': round(max(clean), 3) if clean else None,
            'mean': round(statistics.fmean(clean), 3) if clean else None}


def fetch_json(url, timeout):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read()
            client_ms = (time.perf_counter() - started) * 1000
            return response.status, json.loads(raw), client_ms, None, False
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        client_ms = (time.perf_counter() - started) * 1000
        try:
            body = json.loads(raw)
        except Exception:
            body = {'raw_prefix': raw[:300].decode('utf-8', 'replace')}
        return exc.code, body, client_ms, None, False
    except (socket.timeout, TimeoutError) as exc:
        return None, None, (time.perf_counter() - started) * 1000, f'{type(exc).__name__}: {exc}', True
    except Exception as exc:
        return None, None, (time.perf_counter() - started) * 1000, f'{type(exc).__name__}: {exc}', False


def health(base_url):
    status, body, client_ms, error, timed_out = fetch_json(
        base_url.rstrip('/') + '/health', 30.0)
    return {'http_status': status, 'body': body, 'client_ms': round(client_ms, 3),
            'client_error': error, 'timed_out': timed_out}


def search_once(base_url, query, timeout):
    url = base_url.rstrip('/') + '/search?' + urllib.parse.urlencode(
        {'q': query, 'top': 10})
    status, body, client_ms, error, timed_out = fetch_json(url, timeout)
    body = body or {}
    results = body.get('results') or []
    return {'http_status': status, 'client_ms': round(client_ms, 3),
            'server_took_ms': body.get('took_ms'), 'n': len(results),
            'client_error': error, 'timed_out': timed_out,
            'error_code': (body.get('error') or {}).get('code')}


def ask_once(base_url, query, timeout):
    url = base_url.rstrip('/') + '/ask?' + urllib.parse.urlencode({'q': query})
    status, body, client_ms, error, timed_out = fetch_json(url, timeout)
    body = body or {}
    citations = body.get('citations') or []
    return {
        'http_status': status,
        'client_ms': round(client_ms, 3),
        'server_took_ms': body.get('took_ms'),
        'status': body.get('status'),
        'reason': body.get('reason'),
        'citations': len(citations),
        'first_pub_date': citations[0].get('pub_date') if citations else None,
        'generation_ms': body.get('generation_ms'),
        'judge_ms': body.get('judge_ms'),
        'client_error': error,
        'timed_out': timed_out,
        'error_code': (body.get('error') or {}).get('code'),
    }


def log_offsets(paths):
    offsets = {}
    for path in paths:
        try:
            offsets[str(path)] = path.stat().st_size
        except OSError:
            offsets[str(path)] = 0
    return offsets


def scan_logs(paths, offsets):
    hits = {name: 0 for name in KEY_PATTERNS}
    lines = {name: 0 for name in KEY_PATTERNS}
    scanned_bytes = 0
    missing = []
    for path in paths:
        try:
            with path.open('rb') as handle:
                handle.seek(min(offsets.get(str(path), 0), path.stat().st_size))
                raw = handle.read()
        except OSError:
            missing.append(str(path))
            continue
        scanned_bytes += len(raw)
        text = raw.decode('utf-8', 'replace')
        for name, pattern in KEY_PATTERNS.items():
            hits[name] += len(pattern.findall(text))
            lines[name] += sum(1 for line in text.splitlines() if pattern.search(line))
    return {'scanned_bytes': scanned_bytes, 'matches': hits, 'lines': lines,
            'missing': missing,
            'total_matches': sum(hits.values()),
            'total_lines': sum(lines.values())}


def run_search(base_url, queries, rounds, timeout, warmup=3):
    for item in queries[:warmup]:
        search_once(base_url, item['query'], timeout)
    cases = []
    for item in queries:
        attempts = []
        for round_index in range(1, rounds + 1):
            result = search_once(base_url, item['query'], timeout)
            result['round'] = round_index
            attempts.append(result)
        cases.append({**item, 'attempts': attempts})
    attempts = [attempt for case in cases for attempt in case['attempts']]
    return {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'base_url': base_url,
        'warmup': warmup,
        'rounds': rounds,
        'query_count': len(queries),
        'request_count': len(attempts),
        'cases': cases,
        'summary': {
            'http_non_200': sum(1 for item in attempts if item['http_status'] != 200),
            'http_5xx': sum(1 for item in attempts
                            if item['http_status'] and item['http_status'] >= 500),
            'empty_results': sum(1 for item in attempts if item['n'] == 0),
            'client_errors': sum(1 for item in attempts if item['client_error']),
            'timeouts': sum(1 for item in attempts if item['timed_out']),
            'server_took': stats([item['server_took_ms'] for item in attempts]),
            'client_ms': stats([item['client_ms'] for item in attempts]),
        },
    }


def run_ask(base_url, queries, timeout):
    cases = []
    for item in queries:
        result = ask_once(base_url, item['query'], timeout)
        cases.append({**item, 'result': result})
    results = [case['result'] for case in cases]
    statuses = {}
    for result in results:
        key = result.get('status') or 'no_terminal_status'
        statuses[key] = statuses.get(key, 0) + 1
    degraded = [{'qid': case['qid'], 'query': case['query'],
                 'reason': case['result'].get('reason')}
                for case in cases if case['result'].get('status') == 'degraded']
    return {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'base_url': base_url,
        'query_count': len(queries),
        'cases': cases,
        'summary': {
            'http_non_200': sum(1 for item in results if item['http_status'] != 200),
            'http_5xx': sum(1 for item in results
                            if item['http_status'] and item['http_status'] >= 500),
            'client_errors': sum(1 for item in results if item['client_error']),
            'timeouts': sum(1 for item in results if item['timed_out']),
            'statuses': statuses,
            'degraded': degraded,
            'over_60s': sum(1 for item in results
                            if item['server_took_ms'] is not None and item['server_took_ms'] > 60000),
            'server_took': stats([item['server_took_ms'] for item in results]),
            'generation_ms': stats([item['generation_ms'] for item in results]),
            'judge_ms': stats([item['judge_ms'] for item in results]),
            'client_ms': stats([item['client_ms'] for item in results]),
        },
    }


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    with tmp.open('w', encoding='utf-8') as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('search', 'ask', 'all'), default='all')
    parser.add_argument('--base-url', default='http://127.0.0.1:8765')
    parser.add_argument('--search-timeout', type=float, default=60.0)
    parser.add_argument('--ask-timeout', type=float, default=180.0)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--warmup', type=int, default=3)
    args = parser.parse_args()

    search_queries, ask_queries, sampled = read_queries()
    before_health = health(args.base_url)
    if before_health['http_status'] != 200:
        raise SystemExit(f"health failed: {before_health}")
    log_paths = [LOG_DIR / 'd0_access.jsonl', LOG_DIR / 'h10_8765.log']
    offsets = log_offsets(log_paths)

    started = datetime.now(timezone.utc).isoformat()
    if args.mode in ('search', 'all'):
        payload = run_search(args.base_url, search_queries, args.rounds,
                             args.search_timeout, args.warmup)
        payload['sampled_manifest'] = sampled
        payload['health_before'] = before_health
        payload['range_started_utc'] = started
        write_json(SEARCH_OUT, payload)
        print('search', json.dumps(payload['summary'], ensure_ascii=False), flush=True)
    if args.mode in ('ask', 'all'):
        payload = run_ask(args.base_url, ask_queries, args.ask_timeout)
        payload['sampled_manifest'] = sampled
        payload['health_before'] = before_health
        payload['range_started_utc'] = started
        write_json(ASK_OUT, payload)
        print('ask', json.dumps(payload['summary'], ensure_ascii=False), flush=True)

    after_health = health(args.base_url)
    log_scan = scan_logs(log_paths, offsets)
    audit = {'finished_at_utc': datetime.now(timezone.utc).isoformat(),
             'health_after': after_health, 'logs': log_scan}
    if args.mode in ('search', 'all'):
        current = json.loads(SEARCH_OUT.read_text(encoding='utf-8'))
        current['audit'] = audit
        write_json(SEARCH_OUT, current)
    if args.mode in ('ask', 'all'):
        current = json.loads(ASK_OUT.read_text(encoding='utf-8'))
        current['audit'] = audit
        write_json(ASK_OUT, current)
    print('audit', json.dumps(audit, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
