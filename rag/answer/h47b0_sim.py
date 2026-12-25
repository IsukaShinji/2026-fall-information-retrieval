#!/usr/bin/env python3
"""H47-B0 read-only simulation: entity-tree reranking without the 16-char gate."""

import importlib.util
import json
import os
import sqlite3
import sys
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
DEV = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
DOC_DB = Path.home() / 'search3_work/full_index_v2/full_index_544615_simhash.sqlite'
PARA_DB = Path.home() / 'search3_work/para_index_v1/para.sqlite'
OUT = PROJECT / 'rag/answer/h47b0_sim.json'


def load_server():
    spec = importlib.util.spec_from_file_location('srv_h47b0', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['srv_h47b0'] = module
    spec.loader.exec_module(module)
    return module


def load_dev():
    rows = [json.loads(line) for line in DEV.read_text(encoding='utf-8').splitlines()
            if line.strip()]
    rows = [row for row in rows if row.get('answerable')]
    if len(rows) != 18:
        raise RuntimeError(f'expected 18 answerable dev queries, got {len(rows)}')
    return rows


def run_pipeline(srv, doc_conn, para_conn, query, unlimited):
    srv.ENTITY_TREE_MAX_QUERY_CHARS = 10000 if unlimited else 16
    intent = srv.parse_time_intent(query)
    time_active = intent['type'] in (
        'explicit', 'relative', 'current', 'historical_upper', 'since')
    phrase_possible = bool(srv.phrase_candidates(query))
    tree_possible = srv.entity_tree_query_info(query) is not None
    query_entities = srv.extract_query_entities(query)
    entity_active = bool(query_entities.get('degree') or query_entities.get('major'))
    _original, used, expr, semantics, hits = srv.fast_query(doc_conn, query)
    rerank_k = max(5, srv.DOC_TOP_K) if (
        time_active or entity_active or phrase_possible or tree_possible) else 5
    rows = srv.Q.search(doc_conn, expr, rerank_k, 3.0, 1.0)
    rows = srv.Q.with_final(rows, 0.0)
    before_tree = [row[0] for row in rows[:5]]
    time_meta = {'changed': False}
    if time_active:
        rows, _changed, time_meta = srv.rerank_search_docs(
            rows, used, query, para_conn, intent, 5)
    phrase_meta = {'changed': False, 'downweighted': 0}
    if phrase_possible:
        rows, _changed, phrase_meta = srv.rerank_search_docs_phrase(
            rows, query, para_conn)
    pre_tree = list(rows)
    factors, tree_meta = srv.entity_tree_doc_info(
        query, [(row[0], row[2]) for row in pre_tree], para_conn)
    if tree_possible and factors:
        rows, _changed, returned_meta = srv.rerank_search_docs_entity_tree(
            rows, query, para_conn, 5)
        tree_meta.update(returned_meta)
    else:
        tree_meta['reordered'] = False
    entity_meta = {'changed': False, 'downweighted': 0}
    if entity_active:
        rows, _changed, entity_meta = srv.rerank_search_docs_entities(
            rows, query, para_conn, 5)
    return {
        'intent': intent,
        'semantics': semantics,
        'hits': hits,
        'used': used,
        'query_entities': query_entities,
        'tree_possible': tree_possible,
        'query_info': srv.entity_tree_query_info(query),
        'factors': factors,
        'tree_meta': tree_meta,
        'time_meta': time_meta,
        'phrase_meta': phrase_meta,
        'entity_meta': entity_meta,
        'before_tree': before_tree,
        'top5': rows[:5],
    }


def classify_doc(srv, query_info, title, text):
    matches = srv._entity_tree_matches(f'{title or ""}\n{text or ""}')
    if any(item['node_id'] == query_info['node_id'] for _s, _e, item in matches):
        return 'exact', 1.0
    roots = {item['root'] for _s, _e, item in matches}
    if query_info['root'] in roots:
        return 'same_root', None
    if roots:
        return 'other_root', None
    return 'no_unit', None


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
                    gold.append({'sha1': hit[0], 'title': hit[1], 'url': url})
            current = run_pipeline(srv, doc_conn, para_conn, row['query'], False)
            sim = run_pipeline(srv, doc_conn, para_conn, row['query'], True)
            current_sha1 = [doc[0] for doc in current['top5']]
            sim_sha1 = [doc[0] for doc in sim['top5']]
            current_rank = {sha1: index + 1 for index, sha1 in enumerate(current_sha1)}
            query_info = sim['query_info']
            downweighted = []
            if query_info is not None:
                texts = srv.entity_text_many(
                    [doc[0] for doc in current['top5']], para_conn)
                classes = srv.page_class_many(
                    [doc[0] for doc in current['top5']], para_conn)
                for rank, doc in enumerate(current['top5'], 1):
                    category, _factor = classify_doc(
                        srv, query_info, doc[2], texts.get(doc[0], ''))
                    if doc[0] in sim['factors']:
                        category = category if category != 'exact' else 'exact'
                        downweighted.append({
                            'rank': rank,
                            'sha1': doc[0],
                            'title': doc[2] or '',
                            'page_class': classes.get(doc[0]),
                            'category': category,
                            'factor': sim['factors'][doc[0]],
                        })
            gold_down = [item for item in gold if item['sha1'] in sim['factors']]
            gold_current_rank = [{
                'sha1': item['sha1'],
                'title': item['title'],
                'rank': current_rank.get(item['sha1']),
                'downweighted': item['sha1'] in sim['factors'],
            } for item in gold]
            per_query.append({
                'qid': row['qid'],
                'query': row['query'],
                'query_chars': len(row['query'].replace(' ', '')),
                'query_info': query_info,
                'multi_root': bool(query_info and query_info['multi_root']),
                'roots': [] if query_info is None else query_info['roots'],
                'tree_possible': sim['tree_possible'],
                'downweighted_in_current_top5': downweighted,
                'gold': gold_current_rank,
                'gold_downweighted': gold_down,
                'current_top5': [{
                    'rank': index + 1, 'sha1': doc[0], 'title': doc[2] or '',
                } for index, doc in enumerate(current['top5'])],
                'sim_top5': [{
                    'rank': index + 1, 'sha1': doc[0], 'title': doc[2] or '',
                } for index, doc in enumerate(sim['top5'])],
                'top5_changed': current_sha1 != sim_sha1,
                'top5_membership_changed': set(current_sha1) != set(sim_sha1),
                'tree_meta': sim['tree_meta'],
                'entity_meta': sim['entity_meta'],
            })
    finally:
        para_conn.close()
        doc_conn.close()

    affected = [row for row in per_query if row['downweighted_in_current_top5']]
    gold_mis = [row for row in per_query if row['gold_downweighted']]
    changed = [row for row in per_query if row['top5_changed']]
    result = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_version': srv.VERSION,
        'server_sha256': __import__('hashlib').sha256(SERVER.read_bytes()).hexdigest(),
        'scope': 'dev-001..dev-018, answerable full-sentence queries',
        'method': 'in-memory ENTITY_TREE_MAX_QUERY_CHARS=10000; production unchanged',
        'summary': {
            'queries': len(per_query),
            'affected': len(affected),
            'gold_mis_downweighted': len(gold_mis),
            'top5_changed': len(changed),
            'top5_membership_changed': sum(
                1 for row in per_query if row['top5_membership_changed']),
            'multi_root_queries': sum(1 for row in per_query if row['multi_root']),
            'tree_possible_queries': sum(1 for row in per_query if row['tree_possible']),
        },
        'decision': {
            'gold_mis_downweighted_zero': len(gold_mis) == 0,
            'top5_changed_le_3': len(changed) <= 3,
            'proceed': len(gold_mis) == 0 and len(changed) <= 3,
        },
        'per_query': per_query,
    }
    tmp = OUT.with_suffix(OUT.suffix + '.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps(result['summary'], ensure_ascii=False))
    print(json.dumps(result['decision'], ensure_ascii=False))
    for row in per_query:
        if row['tree_possible']:
            print(row['qid'], 'roots=', row['roots'], 'multi=', row['multi_root'],
                  'down=', [(d['rank'], d['sha1'][:8], d['category'], d['factor'])
                            for d in row['downweighted_in_current_top5']],
                  'gold_down=', [g['sha1'][:8] for g in row['gold_downweighted']],
                  'top5_changed=', row['top5_changed'])


if __name__ == '__main__':
    main()
