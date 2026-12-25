#!/usr/bin/env python3
"""H31: exercise /search and /ask with 20 input-shape edge cases."""

import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h31/h31_robust.json'
BASE = 'http://127.0.0.1:8765'

LONG_QUERY = '中国人民大学招生简章' * 10
CASES = [
    ('space', '带空格', '中国人民大学 招生 简章'),
    ('fullwidth_space', '全角空格', '中国人民大学　招生'),
    ('double_quote', '全角双引号', '“双引号”测试'),
    ('single_quote', '全角单引号', '‘单引号’'),
    ('newline', '换行', '招生\n简章'),
    ('tab', '制表符', '招生\t简章'),
    ('long_100', '超长 100 字', LONG_QUERY),
    ('short', '超短', '招生'),
    ('digits', '纯数字', '2026'),
    ('english', '纯英文', 'RAG'),
    ('mixed', '中英混合', 'RAG和LLM的区别'),
    ('bang', '特殊符号', '!!!'),
    ('question', '特殊符号', '???'),
    ('underscore', '特殊符号', '___'),
    ('dash', '特殊符号', '——'),
    ('ellipsis', '特殊符号', '……'),
    ('url', 'URL', 'https://www.ruc.edu.cn'),
    ('email', '邮箱', 'test@ruc.edu.cn'),
    ('emoji', 'emoji', '招生😀'),
    ('long_digits', '超长数字串', '12345678901234567890'),
]


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h31', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h31'] = module
    spec.loader.exec_module(module)
    return module


def get_json(path, params, timeout):
    url = BASE + path + '?' + urllib.parse.urlencode(params)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    started = time.perf_counter()
    try:
        with opener.open(url, timeout=timeout) as response:
            raw = response.read().decode('utf-8', 'replace')
            body = json.loads(raw)
            return {'http_status': response.status, 'body': body,
                    'client_ms': round((time.perf_counter() - started) * 1000, 3),
                    'error': None}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', 'replace')
        try:
            body = json.loads(raw)
        except Exception:
            body = {'raw_prefix': raw[:300]}
        return {'http_status': exc.code, 'body': body,
                'client_ms': round((time.perf_counter() - started) * 1000, 3),
                'error': None}
    except Exception as exc:
        return {'http_status': None, 'body': {},
                'client_ms': round((time.perf_counter() - started) * 1000, 3),
                'error': f'{type(exc).__name__}: {exc}'}


def tokenize_plans(server, cases):
    connection = server.open_db()
    plans = {}
    try:
        for case in cases:
            original, used, expression, semantics, hits = server.fast_query(
                connection, case['query'])
            plans[case['id']] = {
                'original': original,
                'used': used,
                'expression': expression,
                'semantics': semantics,
                'hits': hits,
            }
    finally:
        connection.close()
    return plans


def is_pure_symbol(query):
    return bool(query) and not query.strip() or bool(re.fullmatch(r'[\W_]+', query))


def main():
    cases = [{'id': cid, 'category': category, 'query': query}
             for cid, category, query in CASES]
    server = load_server()
    plans = tokenize_plans(server, cases)
    rows = []
    for index, case in enumerate(cases, 1):
        search = get_json('/search', {'q': case['query'], 'top': 5}, 90)
        ask = get_json('/ask', {'q': case['query']}, 180)
        search_body = search['body']
        ask_body = ask['body']
        rows.append({
            **case,
            'query_len': len(case['query']),
            'plan': plans[case['id']],
            'search': {
                'http_status': search['http_status'],
                'is_5xx': bool(search['http_status'] and search['http_status'] >= 500),
                'crashed': search['http_status'] is None or bool(search['error']),
                'client_ms': search['client_ms'],
                'result_count': len(search_body.get('results') or []),
                'error': search['error'],
                'body_status': search_body.get('status'),
                'body_error': search_body.get('error'),
            },
            'ask': {
                'http_status': ask['http_status'],
                'is_5xx': bool(ask['http_status'] and ask['http_status'] >= 500),
                'crashed': ask['http_status'] is None or bool(ask['error']),
                'client_ms': ask['client_ms'],
                'status': ask_body.get('status'),
                'reason': ask_body.get('reason'),
                'citations': len(ask_body.get('citations') or []),
                'claims': len((ask_body.get('verification') or {}).get('claims') or []),
                'error': ask['error'],
                'body_error': ask_body.get('error'),
            },
        })
        print(f'[{index}/20] {case["id"]} search={search["http_status"]} '
              f'ask={ask["http_status"]}/{ask_body.get("status")}', flush=True)

    five_xx = [row['id'] for row in rows
               for api in ('search', 'ask')
               if (row[api]['http_status'] or 0) >= 500]
    crashed = [row['id'] for row in rows
               for api in ('search', 'ask')
               if row[api]['http_status'] is None or row[api]['error']]
    bad_400 = []
    for row in rows:
        for api in ('search', 'ask'):
            if row[api]['http_status'] == 400 and not is_pure_symbol(row['query']):
                bad_400.append({'id': row['id'], 'api': api})
    space_quote = [row for row in rows if row['category'] in (
        '带空格', '全角空格', '全角双引号', '全角单引号', '换行', '制表符')]
    space_quote_fail = [row['id'] for row in space_quote
                        if row['search']['http_status'] != 200 or
                        row['ask']['http_status'] != 200 or
                        not row['plan']['used']]
    status_counts = {}
    for row in rows:
        key = str(row['ask']['status'])
        status_counts[key] = status_counts.get(key, 0) + 1
    payload = {
        'base': BASE,
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'n': len(rows),
        'cases': rows,
        'summary': {
            'all_have_terminal': all(row['search']['http_status'] is not None and
                                     row['ask']['http_status'] is not None
                                     for row in rows),
            'five_xx': five_xx,
            'crashed': crashed,
            'bad_400': bad_400,
            'space_quote_fail': space_quote_fail,
            'search_200': sum(row['search']['http_status'] == 200 for row in rows),
            'ask_200': sum(row['ask']['http_status'] == 200 for row in rows),
            'search_400': sum(row['search']['http_status'] == 400 for row in rows),
            'ask_400': sum(row['ask']['http_status'] == 400 for row in rows),
            'ask_status_counts': status_counts,
        },
    }
    payload['summary']['pass'] = all((
        payload['summary']['all_have_terminal'],
        not five_xx,
        not crashed,
        not bad_400,
        not space_quote_fail,
    ))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps(payload['summary'], ensure_ascii=False))


if __name__ == '__main__':
    main()
