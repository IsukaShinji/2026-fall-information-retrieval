#!/usr/bin/env python3
"""H47-B2 read-only simulation: /ask entity-tree limit 16 vs 60 chars."""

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
OUT = PROJECT / 'rag/answer/h47b2_sim.json'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def atomic_json(path, payload):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


def load_queries():
    dev_rows = [json.loads(line) for line in DEV.read_text(encoding='utf-8').splitlines()
                if line.strip()]
    dev_rows = [row for row in dev_rows if row.get('answerable')]
    if len(dev_rows) != 18:
        raise RuntimeError(f'expected 18 answerable dev queries, got {len(dev_rows)}')
    time_mod = load_module('h47b2_time_cases', PROJECT / 'rag/h2/h2_time_cases.py')
    entity_mod = load_module('h47b2_entity_cases', PROJECT / 'rag/h7_3/h7_3_cases.py')
    queries = []
    for row in dev_rows:
        queries.append({'group': 'dev', 'qid': row['qid'], 'query': row['query'],
                        'gold_urls': row.get('gold_urls') or []})
    for index, query in enumerate(time_mod.QUERIES, 1):
        queries.append({'group': 'time', 'qid': f'time-{index:02d}',
                        'query': query, 'gold_urls': []})
    for pair, query in entity_mod.CASES:
        queries.append({'group': 'entity', 'qid': pair,
                        'query': query, 'gold_urls': []})
    if len(queries) != 34:
        raise RuntimeError(f'expected 34 queries, got {len(queries)}')
    return queries


def ask_snapshot(srv, query, limit):
    srv.ENTITY_TREE_ASK_MAX_QUERY_CHARS = limit
    citations, _used, semantics, hits, pool_n, meta = srv.retrieve_for_ask(query)
    return {
        'limit': limit,
        'citations': [{
            'n': item['n'], 'sha1': item['sha1'], 'title': item.get('title') or '',
            'para_id': item['para_id'],
        } for item in citations],
        'top5': [item['sha1'] for item in citations[:5]],
        'top1': citations[0]['sha1'] if citations else None,
        'semantics': semantics,
        'hits': hits,
        'pool': pool_n,
        'meta': meta,
    }


def top50_factors(srv, query, pconn):
    dconn = srv.open_db()
    try:
        _original, _used, expr, semantics, hits = srv.fast_query(dconn, query)
        rows = srv.Q.search(dconn, expr, srv.DOC_TOP_K, 3.0, 1.0)
        rows = srv.Q.with_final(rows, 0.0)
    finally:
        dconn.close()
    query_info = srv.entity_tree_query_info(query, max_chars=60)
    factors = {}
    diagnostic = {'skipped': 'no_query_node'}
    if query_info is not None:
        factors, diagnostic = srv.entity_tree_doc_info(
            query, [(row[0], row[2]) for row in rows], pconn, max_chars=60)
    items = []
    for rank, row in enumerate(rows, 1):
        if row[0] in factors:
            items.append({'rank': rank, 'sha1': row[0], 'title': row[2] or '',
                          'factor': factors[row[0]],
                          'page_class': srv.page_class_many([row[0]], pconn).get(row[0])})
    return {
        'query_info': query_info,
        'factors': factors,
        'diagnostic': diagnostic,
        'downweighted': items,
        'docs_top50': [{'rank': index + 1, 'sha1': row[0], 'title': row[2] or ''}
                       for index, row in enumerate(rows)],
        'semantics': semantics,
        'hits': hits,
    }


def main():
    srv = load_module('h47b2_server', SERVER)
    queries = load_queries()
    doc_conn = sqlite3.connect('file:' + str(DOC_DB) + '?mode=ro', uri=True)
    para_conn = sqlite3.connect(
        'file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True)
    para_conn.execute('PRAGMA query_only=ON')
    per_query = []
    try:
        for row in queries:
            gold = []
            for url in row['gold_urls']:
                hit = doc_conn.execute(
                    'SELECT sha1,title FROM doc WHERE url=?', (url,)).fetchone()
                if hit:
                    gold.append({'sha1': hit[0], 'title': hit[1]})
            tree = top50_factors(srv, row['query'], para_conn)
            ask16 = ask_snapshot(srv, row['query'], 16)
            ask60 = ask_snapshot(srv, row['query'], 60)
            gold_checks = [{
                'sha1': item['sha1'], 'title': item['title'],
                'downweighted': item['sha1'] in tree['factors'],
            } for item in gold]
            per_query.append({
                'group': row['group'],
                'qid': row['qid'],
                'query': row['query'],
                'query_chars': len(row['query'].replace(' ', '')),
                'root_count': 0 if tree['query_info'] is None else len(tree['query_info']['roots']),
                'roots': [] if tree['query_info'] is None else tree['query_info']['roots'],
                'multi_root': bool(tree['query_info'] and tree['query_info']['multi_root']),
                'query_node': None if tree['query_info'] is None else tree['query_info']['node'],
                'tree_diagnostic': tree['diagnostic'],
                'downweighted_top50': tree['downweighted'],
                'downweighted_count': len(tree['downweighted']),
                'gold': gold_checks,
                'gold_downweighted': [item for item in gold_checks if item['downweighted']],
                'ask16': ask16,
                'ask60': ask60,
                'ask_top5_changed': ask16['top5'] != ask60['top5'],
                'ask_top1_changed': ask16['top1'] != ask60['top1'],
            })
    finally:
        para_conn.close()
        doc_conn.close()

    dev = [row for row in per_query if row['group'] == 'dev']
    times = [row for row in per_query if row['group'] == 'time']
    dev001 = next(row for row in dev if row['qid'] == 'dev-001')
    fifth = dev001['ask16']['citations'][4] if len(dev001['ask16']['citations']) >= 5 else None
    summary = {
        'queries': len(per_query),
        'dev_queries': len(dev),
        'time_queries': len(times),
        'entity_queries': len(per_query) - len(dev) - len(times),
        'tree_eligible': sum(1 for row in per_query if row['root_count'] > 0),
        'multi_root': sum(1 for row in per_query if row['multi_root']),
        'gold_mis_downweighted': sum(1 for row in per_query if row['gold_downweighted']),
        'time_top1_changed': sum(1 for row in times if row['ask_top1_changed']),
        'time_top1_changed_qids': [row['qid'] for row in times if row['ask_top1_changed']],
        'dev_top5_changed': sum(1 for row in dev if row['ask_top5_changed']),
        'dev_top5_changed_qids': [row['qid'] for row in dev if row['ask_top5_changed']],
        'entity_top5_changed': sum(1 for row in per_query if row['group'] == 'entity' and row['ask_top5_changed']),
        'dev001_ask16_fifth': fifth,
        'dev001_ask16_fifth_is_news': bool(fifth and '新闻学院' in (fifth.get('title') or '')),
        'dev001_ask60_top5': dev001['ask60']['top5'],
    }
    decision = {
        'gold_mis_zero': summary['gold_mis_downweighted'] == 0,
        'time_top1_unchanged': summary['time_top1_changed'] == 0,
        'proceed': summary['gold_mis_downweighted'] == 0 and summary['time_top1_changed'] == 0,
        'verdict': ('可放宽 /ask 到 60 字'
                    if summary['gold_mis_downweighted'] == 0 and summary['time_top1_changed'] == 0
                    else '保留 16 字'),
    }
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_version': srv.VERSION,
        'server_sha256': hashlib.sha256(SERVER.read_bytes()).hexdigest(),
        'method': 'in-process ask limit switch 16→60; read-only',
        'summary': summary,
        'decision': decision,
        'per_query': per_query,
    }
    atomic_json(OUT, payload)
    print(json.dumps({'summary': summary, 'decision': decision}, ensure_ascii=False))
    for row in times:
        print(row['qid'], 'top1_changed=', row['ask_top1_changed'],
              'roots=', row['roots'], 'down=', row['downweighted_count'],
              'gold=', bool(row['gold_downweighted']))


if __name__ == '__main__':
    main()
