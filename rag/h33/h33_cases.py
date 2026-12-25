#!/usr/bin/env python3
"""H33: verify two improved boundary cases and two recorded boundaries."""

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
OUT = PROJECT / 'rag/h33/h33_cases.json'
BASE = 'http://127.0.0.1:8765'
QIDS = ('H32-021', 'H32-035', 'H32-008', 'H32-048')


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h33', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h33'] = module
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
    source = json.loads(H32.read_text(encoding='utf-8'))
    by_qid = {item['qid']: item for item in source['cases']}
    server = load_server()
    paragraph_connection = server.open_para()
    rows = []
    try:
        for qid in QIDS:
            old = by_qid[qid]
            status, body = get_json('/search', {'q': old['query'], 'top': 5})
            results = body.get('results') or []
            citations, _used, _semantics, _hits, _pool, time_meta = \
                server.retrieve_for_ask(old['query'])
            classes = server.page_class_many(
                [item.get('sha1') for item in results + citations],
                paragraph_connection)
            row = {
                'qid': qid,
                'query': old['query'],
                'h32_top1_overlap': old.get('top1_overlap'),
                'h32_top5': old.get('top5'),
                'h33_search': {
                    'http_status': status,
                    'time_intent': body.get('time_intent'),
                    'time_changed': body.get('time_changed'),
                    'blank_titles_moved': body.get('blank_titles_moved'),
                    'list_docs': body.get('time_meta', {}).get('list_docs'),
                    'list_downweighted': body.get('time_meta', {}).get('list_downweighted'),
                    'results': [{
                        'rank': item.get('rank'),
                        'title': item.get('title'),
                        'title_placeholder': bool(item.get('title_placeholder')),
                        'sha1': item.get('sha1'),
                        'url': item.get('url'),
                        'score': item.get('score'),
                        'pub_date': item.get('pub_date'),
                        'page_class': classes.get(item.get('sha1')),
                    } for item in results],
                },
                'h33_ask_sources': [{
                    'n': item.get('n'),
                    'title': item.get('title'),
                    'title_placeholder': bool(item.get('title_placeholder')),
                    'sha1': item.get('sha1'),
                    'pub_date': item.get('pub_date'),
                    'page_class': classes.get(item.get('sha1')),
                } for item in citations],
                'ask_time_meta': {
                    'list_docs': time_meta.get('list_docs'),
                    'list_downweighted': time_meta.get('list_downweighted'),
                    'blank_titles_moved': time_meta.get('blank_titles_moved'),
                },
            }
            search_titles = [item['title'] for item in row['h33_search']['results']]
            ask_titles = [item['title'] for item in row['h33_ask_sources']]
            row['checks'] = {
                'search_titles_nonempty': all(bool((title or '').strip())
                                              for title in search_titles),
                'ask_titles_nonempty': all(bool((title or '').strip())
                                           for title in ask_titles),
                'search_placeholder_count': sum(
                    item['title_placeholder'] for item in row['h33_search']['results']),
                'ask_placeholder_count': sum(
                    item['title_placeholder'] for item in row['h33_ask_sources']),
            }
            if qid == 'H32-021':
                top1 = row['h33_search']['results'][0]
                row['checks']['top1_changed_from_h32'] = (
                    top1['title'] != old['top5'][0]['title'])
                row['checks']['top1_is_hist_list_page'] = (
                    '历史学院' in (top1['title'] or '') and
                    top1['page_class'] == 'list_page')
            if qid == 'H32-035':
                row['checks']['no_blank_title_card'] = \
                    row['checks']['search_titles_nonempty']
            rows.append(row)
            print(f"{qid}: status={status} "
                  f"top1={row['h33_search']['results'][0]['title']!r} "
                  f"placeholder={row['checks']['search_placeholder_count']}",
                  flush=True)
    finally:
        paragraph_connection.close()

    improved = rows[0]['checks']['top1_changed_from_h32'] and \
        not rows[0]['checks']['top1_is_hist_list_page']
    blank_fixed = rows[1]['checks']['no_blank_title_card']
    payload = {
        'cases': rows,
        'summary': {
            'n': len(rows),
            'h32_021_improved': improved,
            'h32_035_no_blank_title': blank_fixed,
            'pass': bool(improved and blank_fixed),
        },
    }
    atomic_json(OUT, payload)
    print(json.dumps(payload['summary'], ensure_ascii=False))


if __name__ == '__main__':
    main()
