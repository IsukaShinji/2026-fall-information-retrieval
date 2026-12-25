#!/usr/bin/env python3
"""H25: short-query entity-tree rerank comparison with list-page factors."""

import importlib.util
import json
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h25/h25_phrase.json'
H23_PHRASE = PROJECT / 'rag/h23/h23_phrase.json'
QUERY = '东方女子学堂招生简章'


def load_server():
    spec = importlib.util.spec_from_file_location('h25_phrase_server', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h25_phrase_server'] = module
    spec.loader.exec_module(module)
    return module


def search_rows(server, query, apply_phrase, apply_tree):
    connection = server.open_db()
    paragraph_connection = server.open_para()
    try:
        _original, _used, expression, _semantics, _hits = server.fast_query(
            connection, query)
        rows = server.Q.search(connection, expression, server.DOC_TOP_K, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
        classes = server.page_class_many([row[0] for row in rows],
                                         paragraph_connection)
        phrase_changed = False
        phrase_meta = {'changed': False}
        tree_changed = False
        tree_meta = {'changed': False}
        if apply_phrase:
            rows, phrase_changed, phrase_meta = server.rerank_search_docs_phrase(
                rows, query, paragraph_connection)
        if apply_tree:
            rows, tree_changed, tree_meta = server.rerank_search_docs_entity_tree(
                rows, query, paragraph_connection)
        output, seen = [], set()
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
        return output, phrase_changed, phrase_meta, tree_changed, tree_meta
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
    baseline, _pc, _pm, _tc, _tm = search_rows(
        server, QUERY, apply_phrase=False, apply_tree=False)
    h23_rows, phrase_changed, phrase_meta, _tc, _tm = search_rows(
        server, QUERY, apply_phrase=True, apply_tree=False)
    after, _pc, _pm, tree_changed, tree_meta = search_rows(
        server, QUERY, apply_phrase=True, apply_tree=True)
    ask_after, ask_meta = ask_citations(server, QUERY)
    h23 = json.loads(H23_PHRASE.read_text(encoding='utf-8'))
    ask_before = h23.get('ask_after') or []

    baseline_by_sha = {row['sha1']: row for row in baseline}
    h23_by_sha = {row['sha1']: row for row in h23_rows}
    focus = []
    for row in after:
        title = row['title']
        if ('清史' in title or '徐悲鸿' in title or '新闻' in title or
                row['rank'] <= 10):
            base = baseline_by_sha.get(row['sha1'])
            old = h23_by_sha.get(row['sha1'])
            focus.append({
                'sha1': row['sha1'],
                'title': title,
                'page_class': row['page_class'],
                'baseline_rank': base['rank'] if base else None,
                'h23_rank': old['rank'] if old else None,
                'h25_rank': row['rank'],
                'baseline_score': base['score'] if base else None,
                'h23_score': old['score'] if old else None,
                'h25_score': row['score'],
                'score_ratio_vs_h23': (round(row['score'] / old['score'], 4)
                                       if old and old['score'] else None),
            })
    payload = {
        'query': QUERY,
        'entity_tree': {
            'parents': server.ENTITY_TREE_PARENT_COUNT,
            'nodes': len({item['term'] for item in server.ENTITY_TREE_TERMS}),
            'factors': {'content': {
                            'exact': server.ENTITY_TREE_FACTOR_EXACT,
                            'same_root': server.ENTITY_TREE_FACTOR_SAME_ROOT,
                            'other_root': server.ENTITY_TREE_FACTOR_OTHER_ROOT,
                            'none': server.ENTITY_TREE_FACTOR_NONE},
                        'list': {
                            'exact': server.ENTITY_TREE_FACTOR_EXACT,
                            'same_root': server.ENTITY_TREE_FACTOR_LIST_SAME_ROOT,
                            'other_root': server.ENTITY_TREE_FACTOR_LIST_OTHER_ROOT,
                            'none': server.ENTITY_TREE_FACTOR_LIST_NONE}},
        },
        'phrase': phrase_meta.get('phrase'),
        'phrase_changed': phrase_changed,
        'phrase_meta': phrase_meta,
        'tree_changed': tree_changed,
        'tree_meta': tree_meta,
        'ask_meta': ask_meta,
        'baseline_top10': baseline[:10],
        'h23_top10': h23_rows[:10],
        'h25_top10': after[:10],
        'ask_h23': ask_before,
        'ask_h25': ask_after,
        'focus': focus,
        'assessment': {
            'target_rank_h25': after[0]['rank'] if after else None,
            'target_score_h25': after[0]['score'] if after else None,
            'top5_h25': [(row['rank'], row['title'], row['score'])
                         for row in after[:5]],
            'ask_top5_titles': [item['title'] for item in ask_after[:5]],
            'ask_top5_para_ids': [item['para_id'] for item in ask_after[:5]],
            'qing_rank_h25': next((row['rank'] for row in after
                                   if '清史' in row['title']), None),
            'news_rank_h25': next((row['rank'] for row in after
                                   if '新闻学院' in row['title']), None),
            'xu_rank_h25': next((row['rank'] for row in after
                                 if '徐悲鸿' in row['title']), None),
        },
    }
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    tmp.replace(OUT)
    print(json.dumps({
        'tree_changed': tree_changed,
        'tree_meta': tree_meta,
        'h25_top5': payload['assessment']['top5_h25'],
        'ask_top5': [(item['n'], item['title'][:40], item['para_id'])
                     for item in ask_after[:5]],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
