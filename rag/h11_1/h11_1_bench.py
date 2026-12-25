#!/usr/bin/env python3
"""H11.1: measure cold and hot /search latency with vocabulary-cache warmup."""

import argparse
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path.home() / 'search3_work'
LOG_DIR = WORK / 'rag/logs'
OUT = PROJECT / 'rag/h11_1/h11_1_cold_warm.json'
BASE_URL = 'http://127.0.0.1:8765'
SERVER = PROJECT / 'rag/current/server.py'
ACCESS_LOG = LOG_DIR / 'd0_access.jsonl'
WARMUP_QUERIES = (
    '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？',
    '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？',
    '最新英语口译培养方案',
)
KEY_PATTERNS = {
    'sk_token': re.compile(r'sk-[A-Za-z0-9_-]{8,}'),
    'bearer': re.compile(r'Bearer\s+[A-Za-z0-9._-]{8,}', re.IGNORECASE),
    'api_key_assignment': re.compile(r'api[_-]?key\s*[=:]\s*\S+', re.IGNORECASE),
}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fetch_json(url, timeout=30.0):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, json.loads(response.read()), (
                time.perf_counter()-started)*1000, None
    except Exception as exc:
        return None, None, (time.perf_counter()-started)*1000, (
            f'{type(exc).__name__}: {exc}')


def percentile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return None
    position = (len(ordered)-1)*fraction
    lower, upper = math.floor(position), math.ceil(position)
    if lower == upper:
        return round(ordered[lower], 3)
    value = ordered[lower]*(upper-position) + ordered[upper]*(position-lower)
    return round(value, 3)


def latency_summary(rows):
    values = [row['server_took_ms'] for row in rows
              if row['server_took_ms'] is not None]
    return {'n': len(values), 'p50': percentile(values, 0.50),
            'p95': percentile(values, 0.95),
            'max': round(max(values), 3) if values else None,
            'over_500': sum(1 for value in values if value > 500)}


def queries():
    dev = {}
    with (WORK / 'rag/eval/queries_dev.jsonl').open(encoding='utf-8') as handle:
        for line in handle:
            item = json.loads(line)
            dev[item['qid']] = item['query']
    time_module = load_module('h11_1_time_cases', PROJECT / 'rag/h2/h2_time_cases.py')
    entity_module = load_module('h11_1_entity_cases', PROJECT / 'rag/h7_3/h7_3_cases.py')
    rows = []
    for qid in ('dev-002', 'dev-005', 'dev-006', 'dev-008', 'dev-011'):
        rows.append({'source': 'dev', 'qid': qid, 'query': dev[qid]})
    for index in range(3):
        rows.append({'source': 'time', 'qid': f'time-{index + 1}',
                     'query': time_module.QUERIES[index]})
    for index, (pair, query) in enumerate(
            (entity_module.CASES[0], entity_module.CASES[2]), 1):
        rows.append({'source': 'entity', 'qid': f'entity-{index}',
                     'pair': pair, 'query': query})
    if len(rows) != 10:
        raise SystemExit(f'expected 10 queries, got {len(rows)}')
    return rows


def run_search(query):
    url = BASE_URL + '/search?' + urllib.parse.urlencode(
        {'q': query, 'top': 10})
    status, body, client_ms, error = fetch_json(url)
    body = body or {}
    results = body.get('results') or []
    return {'http_status': status, 'client_ms': round(client_ms, 3),
            'server_took_ms': body.get('took_ms'), 'n': len(results),
            'error': error}


def wait_health(proc, timeout=30.0):
    deadline = time.perf_counter() + timeout
    last_error = None
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            return None, f'process exited {proc.returncode}'
        status, body, _client_ms, error = fetch_json(BASE_URL + '/health', 2.0)
        if status == 200:
            return body, None
        last_error = error
        time.sleep(0.02)
    return None, last_error or 'health timeout'


def start_server(label, warmup):
    log_path = LOG_DIR / f'h11_1_8765_{label}.log'
    env = os.environ.copy()
    env['RAG_SERVER'] = str(SERVER)
    env['RAG_WARMUP'] = '1' if warmup else '0'
    log_handle = log_path.open('wb')
    started = time.perf_counter()
    proc = subprocess.Popen(
        ['bash', 'rag/current/run.sh', '--port', '8765'],
        cwd=PROJECT, env=env, stdout=log_handle, stderr=subprocess.STDOUT)
    health, error = wait_health(proc)
    startup_ms = round((time.perf_counter()-started)*1000, 3)
    log_handle.flush()
    text = log_path.read_text(encoding='utf-8', errors='replace')
    return proc, log_handle, log_path, startup_ms, health, error, text


def stop_server(proc, handle):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    handle.close()


def log_scan(paths, offsets):
    hits = {name: 0 for name in KEY_PATTERNS}
    for path in paths:
        try:
            with path.open('rb') as handle:
                handle.seek(min(offsets.get(str(path), 0), path.stat().st_size))
                text = handle.read().decode('utf-8', 'replace')
        except OSError:
            continue
        for name, pattern in KEY_PATTERNS.items():
            hits[name] += len(pattern.findall(text))
    return {'matches': hits, 'total': sum(hits.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skip-disabled-check', action='store_true')
    args = parser.parse_args()
    access_offset = ACCESS_LOG.stat().st_size if ACCESS_LOG.exists() else 0
    cases = queries()

    proc, handle, log_path, startup_ms, health, error, log_text = start_server(
        'warmup', True)
    result = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server': str(SERVER),
        'startup_ms_with_warmup': startup_ms,
        'health': health,
        'startup_error': error,
        'warmup_enabled': True,
        'warmup_queries': WARMUP_QUERIES,
        'queries': cases,
    }
    result['cold_set_disjoint_from_warmup'] = not (
        {item['query'] for item in cases} & set(WARMUP_QUERIES))
    if error:
        result['pass'] = False
        stop_server(proc, handle)
        tmp = OUT.with_suffix(OUT.suffix + '.tmp')
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                       encoding='utf-8')
        os.replace(tmp, OUT)
        print(json.dumps({'pass': False, 'startup_error': error}, ensure_ascii=False))
        return

    cold = []
    for case in cases:
        row = dict(case)
        row.update(run_search(case['query']))
        cold.append(row)
    warm = []
    for case in cases:
        row = dict(case)
        row.update(run_search(case['query']))
        warm.append(row)
    stop_server(proc, handle)

    disabled = None
    if not args.skip_disabled_check:
        time.sleep(0.2)
        proc2, handle2, log_path2, startup2, health2, error2, text2 = start_server(
            'disabled', False)
        disabled = {'startup_ms': startup2, 'health': health2,
                    'startup_error': error2,
                    'skipped_log': 'WARMUP skipped RAG_WARMUP=0' in text2,
                    'warmup_ok_log': 'WARMUP ok' in text2}
        if error2 is None:
            stop_server(proc2, handle2)
        else:
            stop_server(proc2, handle2)

    cold_summary = latency_summary(cold)
    warm_summary = latency_summary(warm)
    result.update({
        'warmup_log_ok': 'WARMUP ok' in log_text,
        'warmup_log_tail': [line for line in log_text.splitlines()
                            if line.startswith('WARMUP')],
        'cold': cold,
        'warm': warm,
        'cold_summary': cold_summary,
        'warm_summary': warm_summary,
        'disabled_check': disabled,
        'logs': log_scan(
            [LOG_DIR / 'h11_1_8765_warmup.log', LOG_DIR / 'h11_1_8765_disabled.log',
             ACCESS_LOG],
            {str(LOG_DIR / 'h11_1_8765_warmup.log'): 0,
             str(LOG_DIR / 'h11_1_8765_disabled.log'): 0,
             str(ACCESS_LOG): access_offset}),
        'pass': {
            'cold_p95_lt_500': cold_summary['p95'] is not None and cold_summary['p95'] < 500,
            'startup_lt_10s': startup_ms < 10000,
            'warmup_log_ok': 'WARMUP ok' in log_text,
            'disabled_skip_ok': disabled is None or (
                disabled['skipped_log'] and not disabled['warmup_ok_log']),
            'no_key_in_logs': log_scan(
                [LOG_DIR / 'h11_1_8765_warmup.log',
                 LOG_DIR / 'h11_1_8765_disabled.log', ACCESS_LOG],
                {str(LOG_DIR / 'h11_1_8765_warmup.log'): 0,
                 str(LOG_DIR / 'h11_1_8765_disabled.log'): 0,
                 str(ACCESS_LOG): access_offset})['total'] == 0,
        },
    })
    result['pass']['all'] = all(result['pass'].values())
    tmp = OUT.with_suffix(OUT.suffix + '.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps({
        'startup_ms': startup_ms,
        'cold': cold_summary,
        'warm': warm_summary,
        'disabled': disabled,
        'pass': result['pass'],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
