#!/usr/bin/env python3
"""H29: capture multi-root / single-root /search behavior and tree factors."""

import importlib.util
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h29/h29_multi_root.json'
QUERIES = [
    '艺术学院和新闻学院的招生',
    '金融和法律的就业',
    '博士或硕士的报考',
    '东方女子学堂招生简章',
]


def load_server():
    spec = importlib.util.spec_from_file_location('h29_probe_server', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h29_probe_server'] = module
    spec.loader.exec_module(module)
    return module


def search(query, top=10):
    url = ('http://127.0.0.1:8765/search?' +
           urllib.parse.urlencode({'q': query, 'top': top}))
    with urllib.request.urlopen(url, timeout=120) as response:
        return json.loads(response.read().decode('utf-8'))


def main():
    server = load_server()
    pconn = server.open_para()
    records = []
    try:
        for query in QUERIES:
            info = server.entity_tree_query_info(query)
            body = search(query, top=50)
            results = body.get('results') or []
            docs = [(row.get('sha1'), row.get('title')) for row in results]
            factors, diagnostic = server.entity_tree_doc_info(query, docs, pconn)
            top = []
            for row in results[:5]:
                sha1 = row.get('sha1')
                top.append({
                    'rank': row.get('rank'),
                    'title': row.get('title'),
                    'sha1': sha1,
                    'score': row.get('score'),
                    'page_class': server.page_class(sha1, pconn),
                    'tree_factor': factors.get(sha1, 1.0),
                    'doc_title_roots': sorted({match[2]['root'] for match in
                                               server._entity_tree_matches(
                                                   row.get('title') or '')}),
                })
            records.append({
                'query': query,
                'query_chars': len(''.join(ch for ch in query
                                           if ch.isalnum() or '\u4e00' <= ch <= '\u9fff')),
                'query_info': info,
                'multi_root': bool(info and info.get('multi_root')),
                'tree_meta': body.get('entity_tree_meta') or diagnostic,
                'all_top10_factors_one': all(
                    factors.get(row.get('sha1'), 1.0) == 1.0 for row in results),
                'all_top50_factors_one': all(
                    factors.get(row.get('sha1'), 1.0) == 1.0 for row in results),
                'top5': top,
            })
    finally:
        pconn.close()
    payload = {'mode': 'read-only', 'server_version': server.VERSION,
               'queries': records}
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps([{item['query']: {'multi_root': item['multi_root'],
                                       'factors': [row['tree_factor'] for row in item['top5']]}}
                      for item in records], ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
