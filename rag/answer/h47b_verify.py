#!/usr/bin/env python3
"""H47-B verification: compare entity-tree reranking at 16 and 60 chars."""

import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
DEV = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
DOC_DB = Path.home() / 'search3_work/full_index_v2/full_index_544615_simhash.sqlite'
PARA_DB = Path.home() / 'search3_work/para_index_v1/para.sqlite'
CASE_OUT = PROJECT / 'rag/answer/h47b_case.json'
DEV_OUT = PROJECT / 'rag/answer/h47b_dev.json'


def load_server():
    spec = importlib.util.spec_from_file_location('srv_h47b', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['srv_h47b'] = module
    spec.loader.exec_module(module)
    return module


def load_dev():
    rows = [json.loads(line) for line in DEV.read_text(encoding='utf-8').splitlines()
            if line.strip()]
    rows = [row for row in rows if row.get('answerable')]
    if len(rows) != 18:
        raise RuntimeError(f'expected 18 answerable dev queries, got {len(rows)}')
    return rows


def atomic_json(path, payload):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


def run_pipeline(srv, doc_conn, para_conn, query, limit):
    srv.ENTITY_TREE_MAX_QUERY_CHARS = limit
    intent = srv.parse_time_intent(query)
    time_active = intent['type'] in (
        'explicit', 'relative', 'current', 'historical_upper', 'since')
    phrase_possible = bool(srv.phrase_candidates(query))
    tree_possible = srv.entity_tree_query_info(query) is not None
    query_entities = srv.extract_query_entities(query)
    entity_active = bool(query_entities.get('degree') or query_entities.get('major'))
    _original, used, expr, _semantics, _hits = srv.fast_query(doc_conn, query)
    rerank_k = max(5, srv.DOC_TOP_K) if (
        time_active or entity_active or phrase_possible or tree_possible) else 5
    rows = srv.Q.search(doc_conn, expr, rerank_k, 3.0, 1.0)
    rows = srv.Q.with_final(rows, 0.0)
    if time_active:
        rows, _changed, _meta = srv.rerank_search_docs(
            rows, used, query, para_conn, intent, 5)
    if phrase_possible:
        rows, _changed, _meta = srv.rerank_search_docs_phrase(
            rows, query, para_conn)
    factors, tree_meta = srv.entity_tree_doc_info(
        query, [(row[0], row[2]) for row in rows], para_conn)
    if tree_possible and factors:
        rows, _changed, returned_meta = srv.rerank_search_docs_entity_tree(
            rows, query, para_conn, 5)
        tree_meta.update(returned_meta)
    else:
        tree_meta['reordered'] = False
    if entity_active:
        rows, _changed, _meta = srv.rerank_search_docs_entities(
            rows, query, para_conn, 5)
    return {
        'query_info': srv.entity_tree_query_info(query),
        'tree_possible': tree_possible,
        'factors': factors,
        'tree_meta': tree_meta,
        'top5': rows[:5],
    }


def classify_doc(srv, query_info, title, text):
    matches = srv._entity_tree_matches(f'{title or ""}\n{text or ""}')
    exact = any(item['node_id'] == query_info['node_id']
                for _s, _e, item in matches)
    roots = {item['root'] for _s, _e, item in matches}
    if exact:
        category = 'exact'
    elif query_info['root'] in roots:
        category = 'same_root'
    elif roots:
        category = 'other_root'
    else:
        category = 'no_unit'
    return category


def main():
    srv = load_server()
    queries = load_dev()
    doc_conn = sqlite3.connect('file:' + str(DOC_DB) + '?mode=ro', uri=True)
    para_conn = sqlite3.connect(
        'file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True)
    para_conn.execute('PRAGMA query_only=ON')
    per_query = []
    try:
        for row in queries:
            gold = []
            for url in row.get('gold_urls') or []:
                hit = doc_conn.execute(
                    'SELECT sha1,title FROM doc WHERE url=?', (url,)).fetchone()
                if hit:
                    gold.append({'sha1': hit[0], 'title': hit[1]})
            old = run_pipeline(srv, doc_conn, para_conn, row['query'], 16)
            new = run_pipeline(srv, doc_conn, para_conn, row['query'], 60)
            old_sha1 = [doc[0] for doc in old['top5']]
            new_sha1 = [doc[0] for doc in new['top5']]
            old_rank = {sha1: index + 1 for index, sha1 in enumerate(old_sha1)}
            new_rank = {sha1: index + 1 for index, sha1 in enumerate(new_sha1)}
            query_info = new['query_info']
            downweighted = []
            if query_info is not None:
                texts = srv.entity_text_many(old_sha1, para_conn)
                classes = srv.page_class_many(old_sha1, para_conn)
                for rank, doc in enumerate(old['top5'], 1):
                    category = classify_doc(
                        srv, query_info, doc[2], texts.get(doc[0], ''))
                    factor = new['factors'].get(doc[0], 1.0)
                    if doc[0] in new['factors']:
                        downweighted.append({
                            'old_rank': rank,
                            'new_rank': new_rank.get(doc[0]),
                            'sha1': doc[0],
                            'title': doc[2] or '',
                            'page_class': classes.get(doc[0]),
                            'category': category,
                            'factor': factor,
                        })
            gold_checks = []
            for item in gold:
                factor = new['factors'].get(item['sha1'])
                if factor is None and query_info is not None:
                    texts = srv.entity_text_many([item['sha1']], para_conn)
                    category = classify_doc(
                        srv, query_info, item['title'], texts.get(item['sha1'], ''))
                    factor = 1.0 if category == 'exact' else None
                gold_checks.append({
                    'sha1': item['sha1'],
                    'title': item['title'],
                    'old_rank': old_rank.get(item['sha1']),
                    'new_rank': new_rank.get(item['sha1']),
                    'factor': factor if factor is not None else 1.0,
                    'downweighted': item['sha1'] in new['factors'],
                })
            per_query.append({
                'qid': row['qid'],
                'query': row['query'],
                'roots': [] if query_info is None else query_info['roots'],
                'root_count': 0 if query_info is None else len(query_info['roots']),
                'multi_root': bool(query_info and query_info['multi_root']),
                'tree_possible': bool(new['tree_possible']),
                'current_top5': [{
                    'rank': index + 1, 'sha1': doc[0], 'title': doc[2] or '',
                } for index, doc in enumerate(new['top5'])],
                'before_top5': [{
                    'rank': index + 1, 'sha1': doc[0], 'title': doc[2] or '',
                } for index, doc in enumerate(old['top5'])],
                'downweighted_in_before_top5': downweighted,
                'gold': gold_checks,
                'top5_changed': old_sha1 != new_sha1,
                'new_rank_of_old_docs': {sha1: new_rank.get(sha1) for sha1 in old_sha1},
            })
    finally:
        para_conn.close()
        doc_conn.close()

    changed = [row['qid'] for row in per_query if row['top5_changed']]
    dev001 = next(row for row in per_query if row['qid'] == 'dev-001')
    dev001_old3 = next(
        item for item in dev001['before_top5'] if item['rank'] == 3)
    dev001_new5 = next(
        item for item in dev001['current_top5'] if item['rank'] == 5)
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_version': srv.VERSION,
        'server_sha256': hashlib.sha256(SERVER.read_bytes()).hexdigest(),
        'limits': {'before': 16, 'after': 60},
        'factors': {
            'content': {'same_root': srv.ENTITY_TREE_FACTOR_SAME_ROOT,
                        'other_root': srv.ENTITY_TREE_FACTOR_OTHER_ROOT,
                        'none': srv.ENTITY_TREE_FACTOR_NONE},
            'list': {'same_root': srv.ENTITY_TREE_FACTOR_LIST_SAME_ROOT,
                     'other_root': srv.ENTITY_TREE_FACTOR_LIST_OTHER_ROOT,
                     'none': srv.ENTITY_TREE_FACTOR_LIST_NONE},
        },
        'summary': {
            'queries': len(per_query),
            'top5_changed_qids': changed,
            'top5_changed': len(changed),
            'dev001_notice_old_rank': 3,
            'dev001_notice_new_rank': dev001['new_rank_of_old_docs'].get(dev001_old3['sha1']),
            'dev001_notice_sha1': dev001_old3['sha1'],
            'dev001_fifth_sha1': dev001_new5['sha1'],
        },
        'pass': changed == ['dev-001'] and dev001['new_rank_of_old_docs'].get(
            dev001_old3['sha1']) == 5 and all(
                item['factor'] == 1.0 for row in per_query for item in row['gold']),
        'per_query': per_query,
    }
    atomic_json(CASE_OUT, payload)

    if DEV_OUT.exists():
        dev = json.loads(DEV_OUT.read_text(encoding='utf-8'))
        dev['h47b_tree_check'] = {
            'before_limit': 16,
            'after_limit': 60,
            'top5_changed_qids': changed,
            'dev001': dev001,
            'factors_unchanged': payload['factors'],
            'pass': payload['pass'],
        }
        atomic_json(DEV_OUT, dev)
    print(json.dumps({'pass': payload['pass'], 'summary': payload['summary']},
                     ensure_ascii=False))
    print(json.dumps(dev001['downweighted_in_before_top5'], ensure_ascii=False))
    print(json.dumps(dev001['gold'], ensure_ascii=False))


if __name__ == '__main__':
    main()
