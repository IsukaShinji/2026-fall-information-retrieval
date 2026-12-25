#!/usr/bin/env python3
"""H7.3: entity-conflict cases with document and /ask top-5 evidence."""

import argparse
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag' / 'current' / 'server.py'
DEFAULT_OUT = PROJECT / 'rag' / 'answer' / 'h51_entity6.json'

CASES = [
    ('口译 vs 笔译', '英语口译专业硕士培养方案'),
    ('博士 vs 硕士', '博士招生简章'),
    ('金融 vs 法律', '金融学专业硕士招生'),
    ('新闻 vs 计算机', '新闻学院本科培养方案'),
    ('会计 vs 统计', '会计学专业硕士招生'),
    ('最新口译 vs 纯笔译', '最新英语口译培养方案'),
]

LATEST_QUERY = '最新英语口译培养方案'


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h7_3_cases', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h7_3_cases'] = module
    spec.loader.exec_module(module)
    return module


def doc_row(server, row, entity_conflicts, page_classes, first_paras, query_entities):
    sha1, url, title = row[0], row[1], row[2]
    conflicts = server.entity_conflict_terms(
        query_entities, title, first_paras.get(sha1, ''))
    doc_entities = server._scan_entities(f'{title or ""}\n{first_paras.get(sha1, "")}')
    return {
        'sha1': sha1,
        'title': title,
        'url': url,
        'score': round(-float(row[7]), 6),
        'page_class': page_classes.get(sha1),
        'conflict': bool(conflicts),
        'conflict_terms': conflicts,
        'downweighted': sha1 in entity_conflicts,
        'major_entities': doc_entities.get('major', []),
        'pure_biyi': ('笔译' in doc_entities.get('major', []) and
                      '口译' not in doc_entities.get('major', [])),
    }


def search_case(server, query):
    intent = server.parse_time_intent(query)
    time_active = intent['type'] in (
        'explicit', 'relative', 'current', 'historical_upper', 'since')
    query_entities = server.extract_query_entities(query)
    phrase_possible = bool(server.phrase_candidates(query))
    tree_possible = server.entity_tree_query_info(query) is not None
    dconn = server.open_db()
    pconn = server.open_para()
    try:
        _original, used, expr, semantics, hits = server.fast_query(dconn, query)
        rows = server.Q.search(dconn, expr, server.TIME_CANDIDATES, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
        before_rows = rows[:5]
        time_meta = {'type': intent['type'], 'changed': False}
        if time_active:
            rows, _time_changed, time_meta = server.rerank_search_docs(
                rows, used, query, pconn, intent, 5)
        after_time_rows = rows[:5]
        phrase_meta = {'changed': False, 'capped': 0}
        if phrase_possible:
            rows, _phrase_changed, phrase_meta = server.rerank_search_docs_phrase(
                rows, query, pconn)
            phrase_meta['changed'] = _phrase_changed
        after_phrase_rows = rows[:5]
        tree_meta = {'changed': False, 'downweighted': 0}
        if tree_possible:
            rows, _tree_changed, tree_meta = server.rerank_search_docs_entity_tree(
                rows, query, pconn, 5)
            tree_meta['changed'] = _tree_changed
        before_entity_rows = rows[:5]
        rows, entity_changed, entity_meta = server.rerank_search_docs_entities(
            rows, query, pconn, 5)
        final_rows = rows[:5]
        final_shas = [row[0] for row in final_rows]
        all_shas = [row[0] for row in rows]
        first_paras = server.first_para_many(
            list(dict.fromkeys(all_shas + [row[0] for row in before_rows])), pconn)
        classes = server.page_class_many(
            list(dict.fromkeys(all_shas + [row[0] for row in before_rows])), pconn)
        entity_conflicts = entity_meta.get('conflicts', {})
        final = [doc_row(server, row, entity_conflicts, classes, first_paras,
                         query_entities) for row in final_rows]
        before = [doc_row(server, row, entity_conflicts, classes, first_paras,
                          query_entities) for row in before_rows]
        after_time = [doc_row(server, row, entity_conflicts, classes, first_paras,
                              query_entities) for row in after_time_rows]
        after_phrase = [doc_row(server, row, entity_conflicts, classes, first_paras,
                                query_entities) for row in after_phrase_rows]

        def rank_of(sha1, items):
            def item_sha1(item):
                return item['sha1'] if isinstance(item, dict) else item[0]
            return next((index + 1 for index, item in enumerate(items)
                         if item_sha1(item) == sha1), None)

        movements = []
        for item in before_entity_rows:
            before_rank = rank_of(item[0], before_entity_rows)
            after_rank = rank_of(item[0], final_rows)
            if item[0] in entity_conflicts:
                movements.append({
                    'sha1': item[0], 'title': item[2],
                    'before_rank': before_rank, 'after_rank': after_rank,
                    'moved_down': bool(after_rank is None or after_rank > before_rank),
                })
        return {
            'query': query,
            'intent': intent,
            'query_entities': query_entities,
            'time_changed': bool(time_meta.get('changed')),
            'phrase_changed': bool(phrase_meta.get('changed')),
            'phrase_capped': int(phrase_meta.get('capped') or 0),
            'tree_changed': bool(tree_meta.get('changed')),
            'entity_changed': entity_changed,
            'phrase_meta': phrase_meta,
            'tree_meta': tree_meta,
            'entity_meta': entity_meta,
            'before_top5': before,
            'after_time_top5': after_time,
            'after_phrase_top5': after_phrase,
            'final_top5': final,
            'top1_conflict': bool(final and final[0]['conflict']),
            'top5_pure_biyi': [item['title'] for item in final if item['pure_biyi']],
            'conflict_docs_moved_down': movements,
            'top5_unchanged': [row[0] for row in before_entity_rows] == final_shas,
        }
    finally:
        pconn.close()
        dconn.close()


def ask_case(server, query):
    citations, _used, semantics, hits, pool_n, time_meta = server.retrieve_for_ask(query)
    pconn = server.open_para()
    try:
        shas = [item['sha1'] for item in citations]
        first_paras = server.first_para_many(shas, pconn)
        classes = server.page_class_many(shas, pconn)
        query_entities = server.extract_query_entities(query)
        entity_conflicts = (time_meta.get('entity') or {}).get('conflicts', {})
        rows = []
        for citation in citations:
            conflicts = server.entity_conflict_terms(
                query_entities, citation.get('title'),
                first_paras.get(citation['sha1'], ''))
            doc_entities = server._scan_entities(
                f'{citation.get("title") or ""}\n{first_paras.get(citation["sha1"], "")}')
            rows.append({
                'n': citation['n'],
                'sha1': citation['sha1'],
                'title': citation.get('title'),
                'pub_date': citation.get('pub_date'),
                'page_class': classes.get(citation['sha1']),
                'conflict': bool(conflicts),
                'conflict_terms': conflicts,
                'downweighted': citation['sha1'] in entity_conflicts,
                'major_entities': doc_entities.get('major', []),
                'pure_biyi': ('笔译' in doc_entities.get('major', []) and
                              '口译' not in doc_entities.get('major', [])),
            })
    finally:
        pconn.close()
    return {
        'semantics': semantics,
        'hits': hits,
        'pool': pool_n,
        'citations': len(citations),
        'time_meta': time_meta,
        'entity_changed': bool(time_meta.get('entity_changed')),
        'entity_reordered': bool(time_meta.get('entity_reordered')),
        'top5': rows,
        'top1_conflict': bool(rows and rows[0]['conflict']),
        'top5_pure_biyi': [item['title'] for item in rows if item['pure_biyi']],
    }


def main():
    parser = argparse.ArgumentParser(description='Run H7.3 entity-conflict cases.')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT,
                        help='output JSON path (default: rag/answer/h51_entity6.json)')
    args = parser.parse_args()
    out = args.out
    server = load_server()
    cases = []
    for pair, query in CASES:
        search = search_case(server, query)
        ask = ask_case(server, query)
        cases.append({'pair': pair, 'query': query, 'search': search, 'ask': ask})
        print(json.dumps({
            'pair': pair,
            'search_entity_changed': search['entity_changed'],
            'search_top1_conflict': search['top1_conflict'],
            'search_top5_unchanged': search['top5_unchanged'],
            'ask_entity_changed': ask['entity_changed'],
            'ask_top1_conflict': ask['top1_conflict'],
            'pool_conflicts': len(search['entity_meta'].get('conflicts', {})),
        }, ensure_ascii=False), flush=True)
    latest_cases = [item for item in cases if item['query'] == LATEST_QUERY]
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_version': server.VERSION,
        'cases': cases,
        'pass': len(cases) == 6 and all(
            not item['search']['top1_conflict'] and not item['ask']['top1_conflict']
            for item in cases) and len(latest_cases) == 1 and
            not latest_cases[0]['search']['top5_pure_biyi'],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, out)
    print(json.dumps({'cases': len(cases), 'pass': payload['pass']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
