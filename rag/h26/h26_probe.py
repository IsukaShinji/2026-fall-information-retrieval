#!/usr/bin/env python3
"""H26: inspect the short-query top-5 from /search and /ask."""

import importlib.util
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h26/h26_top5.json'
QUERY = '东方女子学堂招生简章'
BASE = 'http://127.0.0.1:8765'


def load_server():
    spec = importlib.util.spec_from_file_location('h26_probe_server', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h26_probe_server'] = module
    spec.loader.exec_module(module)
    return module


def get_json(path, params):
    url = BASE + path + '?' + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=120) as response:
        return json.load(response)


def relevance(title):
    title = title or ''
    if '东方女子学堂招生简章' in title:
        return 'target_art_admission_brochure'
    if '徐悲鸿' in title or '优雅女子学堂' in title:
        return 'related_art_school'
    if '曲江尔雅女子游学院' in title:
        return 'related_art_school'
    if '日语系' in title:
        return 'unrelated_foreign_language_department'
    if '母亲到国民教师' in title or 'Motherhood' in title:
        return 'unrelated_womens_education_history'
    if '推荐阅读_社会学视野网' in title:
        return 'unrelated_sociology_reference'
    if '政坛轶闻' in title:
        return 'unrelated_qing_history'
    return 'unjudged'


def classify(server, pconn, sha1, title, query_info):
    text = server._normalize_entity_text(title or '')
    paragraphs = server.entity_text_many([sha1], pconn).get(sha1, '')
    matches = server._entity_tree_matches(f'{text}\n{paragraphs}')
    if any(item['node_id'] == query_info['node_id']
           for _start, _end, item in matches):
        label = 'exact'
    else:
        roots = {item['root'] for _start, _end, item in matches}
        label = ('same_root' if query_info['root'] in roots else
                 ('other_root' if roots else 'no_unit'))
    page_class = server.page_class(sha1, pconn)
    if label == 'exact':
        factor = server.ENTITY_TREE_FACTOR_EXACT
    elif page_class == 'content_page':
        factor = {'same_root': server.ENTITY_TREE_FACTOR_SAME_ROOT,
                  'other_root': server.ENTITY_TREE_FACTOR_OTHER_ROOT,
                  'no_unit': server.ENTITY_TREE_FACTOR_NONE}[label]
    else:
        factor = {'same_root': server.ENTITY_TREE_FACTOR_LIST_SAME_ROOT,
                  'other_root': server.ENTITY_TREE_FACTOR_LIST_OTHER_ROOT,
                  'no_unit': server.ENTITY_TREE_FACTOR_LIST_NONE}[label]
    return {'page_class': page_class, 'unit_label': label,
            'unit_factor': factor}


def main():
    server = load_server()
    query_info = server.entity_tree_query_info(QUERY)
    pconn = server.open_para()
    try:
        search = get_json('/search', {'q': QUERY, 'top': 5})
        ask = get_json('/ask', {'q': QUERY})
        search_rows = []
        for item in search['results']:
            row = {'rank': item['rank'], 'sha1': item.get('sha1'),
                   'title': item.get('title'),
                   'url': item.get('url'), 'score': item.get('score'),
                   'snippet': (item.get('snippet') or '')[:200],
                   'relevance': relevance(item.get('title'))}
            row.update(classify(server, pconn, item['sha1'],
                                item.get('title'), query_info))
            search_rows.append(row)
        ask_rows = []
        for item in ask.get('citations', []):
            row = {'n': item['n'], 'sha1': item.get('sha1'),
                   'para_id': item.get('para_id'),
                   'title': item.get('title'), 'url': item.get('url'),
                   'text': (item.get('text') or '')[:200],
                   'relevance': relevance(item.get('title'))}
            row.update(classify(server, pconn, item['sha1'],
                                item.get('title'), query_info))
            ask_rows.append(row)
        payload = {
            'query': QUERY,
            'query_info': query_info,
            'factors': {
                'content': {'exact': server.ENTITY_TREE_FACTOR_EXACT,
                            'same_root': server.ENTITY_TREE_FACTOR_SAME_ROOT,
                            'other_root': server.ENTITY_TREE_FACTOR_OTHER_ROOT,
                            'no_unit': server.ENTITY_TREE_FACTOR_NONE},
                'list': {'exact': server.ENTITY_TREE_FACTOR_EXACT,
                         'same_root': server.ENTITY_TREE_FACTOR_LIST_SAME_ROOT,
                         'other_root': server.ENTITY_TREE_FACTOR_LIST_OTHER_ROOT,
                         'no_unit': server.ENTITY_TREE_FACTOR_LIST_NONE}},
            'search': {'took_ms': search.get('took_ms'), 'top5': search_rows},
            'ask': {'status': ask.get('status'), 'reason': ask.get('reason'),
                    'took_ms': ask.get('took_ms'), 'top5': ask_rows},
        }
        tmp = OUT.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                       encoding='utf-8')
        tmp.replace(OUT)
    finally:
        pconn.close()
    print(json.dumps({'search': payload['search']['top5'],
                      'ask': payload['ask']['top5']},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
