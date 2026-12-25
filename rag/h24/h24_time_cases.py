#!/usr/bin/env python3
"""H24: ten time cases with time + phrase + entity-tree reranking."""

import importlib.util
import json
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
H5F = PROJECT / 'rag/h5f/h5f_time_cases.py'
OUT = PROJECT / 'rag/h24/h24_time_cases.json'
DEV_EVAL = PROJECT / 'rag/h24/h24_dev_eval.json'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    h5f = load('h24_h5f_time_cases', H5F)
    h5f.OUT = OUT
    h5f.DEV_EVAL = DEV_EVAL

    def search_top5(server, query, intent):
        connection = server.open_db()
        paragraph_connection = server.open_para()
        try:
            _original, used, expression, semantics, hits = server.fast_query(
                connection, query)
            active = intent['type'] in (
                'explicit', 'relative', 'current', 'historical_upper', 'since')
            phrase_active = bool(server.phrase_candidates(query))
            tree_active = server.entity_tree_query_info(query) is not None
            limit = server.TIME_CANDIDATES if (active or phrase_active or
                                               tree_active) else 5
            rows = server.Q.search(connection, expression, limit, 3.0, 1.0)
            rows = server.Q.with_final(rows, 0.0)
            baseline = [h5f.date_row(server, row[0]) for row in rows[:5]]
            meta = {'type': intent['type'], 'changed': False}
            if active:
                rows, _changed, meta = server.rerank_search_docs(
                    rows, used, query, paragraph_connection, intent)
            phrase_changed = False
            phrase_meta = {'changed': False}
            if phrase_active:
                rows, phrase_changed, phrase_meta = \
                    server.rerank_search_docs_phrase(
                        rows, query, paragraph_connection)
            meta['phrase_changed'] = phrase_changed
            meta['phrase'] = phrase_meta
            tree_changed = False
            tree_meta = {'changed': False}
            if tree_active:
                rows, tree_changed, tree_meta = \
                    server.rerank_search_docs_entity_tree(
                        rows, query, paragraph_connection)
            meta['entity_tree_changed'] = tree_changed
            meta['entity_tree'] = tree_meta
            top = [h5f.date_row(server, row[0]) for row in rows[:5]]
            return top, baseline, semantics, hits, meta
        finally:
            paragraph_connection.close()
            connection.close()

    h5f.search_top5 = search_top5
    h5f.main()
    payload = json.loads(OUT.read_text(encoding='utf-8'))
    comparison = payload.get('comparison_to_h5e', {})
    print(json.dumps({
        'all_10_top5_unchanged': comparison.get('all_10_top5_unchanged'),
        'changed': [item['case'] for item in comparison.get('cases', [])
                    if not (item['ask_same'] and item['search_same'])],
        'case5': comparison.get('case5'),
        'case6': comparison.get('case6'),
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
