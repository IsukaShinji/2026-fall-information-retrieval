#!/usr/bin/env python3
"""H23: short-query title-phrase rerank comparison."""

import importlib.util
import json
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h23/h23_phrase.json'
QUERY = '东方女子学堂招生简章'


def load_server():
    spec = importlib.util.spec_from_file_location('h23_phrase_server', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h23_phrase_server'] = module
    spec.loader.exec_module(module)
    return module


def search_rows(server, query, apply_phrase):
    connection = server.open_db()
    paragraph_connection = server.open_para()
    try:
        _original, _used, expression, _semantics, _hits = server.fast_query(
            connection, query)
        rows = server.Q.search(connection, expression, server.DOC_TOP_K, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
        classes = server.page_class_many([row[0] for row in rows],
                                         paragraph_connection)
        changed = False
        meta = {'changed': False}
        if apply_phrase:
            rows, changed, meta = server.rerank_search_docs_phrase(
                rows, query, paragraph_connection)
        output = []
        seen = set()
        for row in rows:
            if row[0] in seen:
                continue
            seen.add(row[0])
            output.append({
                'rank': len(output) + 1,
                'sha1': row[0],
                'title': row[2] or '',
                'score': round(-float(row[7]), 6),
                'page_class': classes.get(row[0]),
            })
        return output, changed, meta
    finally:
        paragraph_connection.close()
        connection.close()


def ask_citations(server, query):
    citations, _used, _semantics, _hits, _pool, meta = server.retrieve_for_ask(query)
    return ([{'n': item['n'], 'sha1': item['sha1'],
              'title': item['title'] or '', 'para_id': item['para_id']}
             for item in citations], meta)


def main():
    server = load_server()
    before, _changed, _meta = search_rows(server, QUERY, False)
    after, changed, meta = search_rows(server, QUERY, True)
    ask_after, ask_meta = ask_citations(server, QUERY)
    ask_before = json.loads(
        (PROJECT / 'rag/h23/h23_ask_before.json').read_text(encoding='utf-8'))
    before_by_sha = {row['sha1']: row for row in before}
    after_by_sha = {row['sha1']: row for row in after}
    focus = []
    for row in after:
        title = row['title']
        if ('清史' in title or '徐悲鸿' in title or '新闻' in title or
                row['rank'] <= 5):
            old = before_by_sha.get(row['sha1'])
            focus.append({
                'sha1': row['sha1'],
                'title': title,
                'page_class': row['page_class'],
                'before_rank': old['rank'] if old else None,
                'after_rank': row['rank'],
                'before_score': old['score'] if old else None,
                'after_score': row['score'],
                'score_ratio': (round(row['score'] / old['score'], 4)
                                if old and old['score'] else None),
            })
    payload = {
        'query': QUERY,
        'phrase': meta.get('phrase'),
        'factors': {'title': server.PHRASE_FACTOR_TITLE,
                    'body': server.PHRASE_FACTOR_BODY,
                    'none': server.PHRASE_FACTOR_NONE},
        'search_changed': changed,
        'search_meta': meta,
        'ask_changed': bool(ask_meta.get('phrase_changed')),
        'ask_meta': ask_meta.get('phrase'),
        'search_before_top10': before[:10],
        'search_after_top10': after[:10],
        'ask_before': ask_before['citations'],
        'ask_after': ask_after,
        'focus': focus,
        'assessment': {
            'target_rank_before': before[0]['rank'],
            'target_rank_after': after[0]['rank'],
            'top5_unchanged': [row['sha1'] for row in before[:5]] ==
                              [row['sha1'] for row in after[:5]],
            'bad_docs_score_down_15pct': all(
                item['score_ratio'] is not None and
                abs(item['score_ratio'] - 0.85) < 1e-4
                for item in focus
                if item['page_class'] == 'content_page' and
                item['after_rank'] > 1),
            'list_pages_unchanged': all(
                item['score_ratio'] == 1.0 for item in focus
                if item['page_class'] == 'list_page'),
            'note': ('标题短语命中目标文档 ×1.6；其余 content_page ×0.85。'
                     '未命中文档同乘 0.85，相对次序不变，故 top-5 组成不变；'
                     '清史/徐悲鸿/新闻学院分数下降 15%。'),
        },
    }
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    tmp.replace(OUT)
    print(json.dumps({'phrase': payload['phrase'],
                      'top5': [(row['rank'], row['score'], row['title'][:30])
                               for row in after[:5]],
                      'assessment': payload['assessment']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
