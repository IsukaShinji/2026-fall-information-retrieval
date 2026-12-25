#!/usr/bin/env python3
"""H34: verify H32 boundary cases, page stats, and diagnostics."""

import importlib.util
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
H32 = PROJECT / 'rag/h32/h32_sample50.json'
H33 = PROJECT / 'rag/h33/h33_cases.json'
OUT = PROJECT / 'rag/h34/h34_cases.json'
BASE = 'http://127.0.0.1:8765'
QIDS = ('H32-008', 'H32-021', 'H32-035', 'H32-048')


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h34', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h34'] = module
    spec.loader.exec_module(module)
    return module


def get_json(path, params, timeout=60):
    url = BASE + path + '?' + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode('utf-8'))


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


def main():
    h32 = {item['qid']: item for item in json.loads(
        H32.read_text(encoding='utf-8'))['cases']}
    h33 = {item['qid']: item for item in json.loads(
        H33.read_text(encoding='utf-8'))['cases']}
    server = load_server()
    paragraph_connection = server.open_para()
    rows = []
    try:
        for qid in QIDS:
            old32, old33 = h32[qid], h33[qid]
            status, body = get_json('/search', {'q': old32['query'], 'top': 5})
            results = body.get('results') or []
            citations, _used, _semantics, _hits, _pool, ask_meta = \
                server.retrieve_for_ask(old32['query'])
            shas = [item.get('sha1') for item in results + citations]
            classes = server.page_class_many(shas, paragraph_connection)
            stats = {}
            for sha1 in dict.fromkeys(shas):
                count, total = paragraph_connection.execute(
                    'SELECT count(*),COALESCE(sum(length(text)),0) FROM para '
                    'WHERE sha1=?', (sha1,)).fetchone()
                stats[sha1] = {
                    'count': count, 'total': total,
                    'avg_len': round(total / count, 3) if count else 0,
                    'page_class': classes.get(sha1),
                }
            search_meta = body.get('time_meta') or {}
            row = {
                'qid': qid,
                'query': old32['query'],
                'h32_top1': old32['top5'][0]['title'],
                'h33_top1': old33['h33_search']['results'][0]['title'],
                'h34_search': {
                    'http_status': status,
                    'time_changed': bool(body.get('time_changed')),
                    'time_meta': {
                        'changed': bool(search_meta.get('changed')),
                        'list_downweighted': int(search_meta.get('list_downweighted') or 0),
                    },
                    'results': [{
                        'rank': item.get('rank'),
                        'title': item.get('title'),
                        'title_placeholder': bool(item.get('title_placeholder')),
                        'sha1': item.get('sha1'),
                        'pub_date': item.get('pub_date'),
                        **stats.get(item.get('sha1'), {}),
                    } for item in results],
                },
                'h34_ask_sources': [{
                    'n': item.get('n'),
                    'title': item.get('title'),
                    'title_placeholder': bool(item.get('title_placeholder')),
                    'sha1': item.get('sha1'),
                    **stats.get(item.get('sha1'), {}),
                } for item in citations],
                'h34_ask_meta': {
                    'changed': bool(ask_meta.get('changed')),
                    'list_downweighted': int(ask_meta.get('list_downweighted') or 0),
                },
            }
            row['checks'] = {
                'diagnostic_consistent': (
                    row['h34_search']['time_meta']['changed'] or
                    row['h34_search']['time_meta']['list_downweighted'] == 0) and (
                    row['h34_ask_meta']['changed'] or
                    row['h34_ask_meta']['list_downweighted'] == 0),
                'search_titles_nonempty': all(
                    bool((item.get('title') or '').strip())
                    for item in row['h34_search']['results']),
                'ask_titles_nonempty': all(
                    bool((item.get('title') or '').strip())
                    for item in row['h34_ask_sources']),
            }
            if qid == 'H32-008':
                top1 = row['h34_search']['results'][0]
                row['checks']['top1_changed_from_h33'] = (
                    top1['title'] != row['h33_top1'])
                row['checks']['top1_is_education_aggregate'] = (
                    '教育公告' in (top1.get('title') or ''))
            if qid == 'H32-021':
                top1 = row['h34_search']['results'][0]
                row['checks']['top1_improved'] = not (
                    '历史学院' in (top1.get('title') or '') and
                    top1.get('page_class') == 'list_page')
            if qid == 'H32-035':
                row['checks']['no_blank_title_card'] = \
                    row['checks']['search_titles_nonempty']
            rows.append(row)
            print(f"{qid}: top1={row['h34_search']['results'][0]['title']!r} "
                  f"diagnostic={row['checks']['diagnostic_consistent']}",
                  flush=True)
        by_qid = {row['qid']: row for row in rows}

        def diagnostic_probe(name, query, source_qid):
            docs = [(item['sha1'], item['title'])
                    for item in by_qid[source_qid]['h34_search']['results']]
            intent = server.parse_time_intent(query)
            factors, diagnostic = server.time_doc_info(
                intent, docs, paragraph_connection)
            consistent = not (
                not diagnostic.get('changed') and
                int(diagnostic.get('list_downweighted') or 0) > 0)
            return {
                'name': name,
                'query': query,
                'intent': intent['type'],
                'factors': len(factors),
                'changed': bool(diagnostic.get('changed')),
                'list_downweighted': int(diagnostic.get('list_downweighted') or 0),
                'consistent': consistent,
            }

        diagnostic_checks = [
            diagnostic_probe('not_in_window', '1999年校历', 'H32-021'),
            diagnostic_probe('not_has_recent', '目前校历', 'H32-008'),
        ]
    finally:
        paragraph_connection.close()

    summary = {
        'n': len(rows),
        'h32_008_fixed': bool(by_qid['H32-008']['checks']['top1_changed_from_h33'] and
                              not by_qid['H32-008']['checks']['top1_is_education_aggregate']),
        'h32_021_remains_improved': bool(by_qid['H32-021']['checks']['top1_improved']),
        'h32_035_no_blank_title': bool(by_qid['H32-035']['checks']['no_blank_title_card']),
        'diagnostics_consistent': (
            all(row['checks']['diagnostic_consistent'] for row in rows) and
            all(item['consistent'] for item in diagnostic_checks)),
    }
    summary['pass'] = all(summary[key] for key in (
        'h32_008_fixed', 'h32_021_remains_improved',
        'h32_035_no_blank_title', 'diagnostics_consistent'))
    atomic_json(OUT, {'cases': rows, 'diagnostic_checks': diagnostic_checks,
                      'summary': summary})
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
