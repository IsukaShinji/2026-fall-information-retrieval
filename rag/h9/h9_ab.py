#!/usr/bin/env python3
"""H9 A/B: RAG_DOC_TOP_K=50 vs 100 on dev, time, and entity sets."""

import csv
import importlib.util
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
HOME = Path.home()
WORK = HOME / 'search3_work'
SERVER = PROJECT / 'rag/current/server.py'
DEV = WORK / 'rag/eval/queries_dev.jsonl'
CAND = WORK / 'rag/eval/candidates_20261120.csv'
DOC_DB = WORK / 'full_index_v2/full_index_544615_simhash.sqlite'
PARA_DB = WORK / 'para_index_v1/para.sqlite'
H5J_TIME = PROJECT / 'rag/h5j/h5j_time_cases.json'
OUT = PROJECT / 'rag/h9/h9_ab.json'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_server(label, top_k=None):
    if top_k is None:
        os.environ.pop('RAG_DOC_TOP_K', None)
    else:
        os.environ['RAG_DOC_TOP_K'] = str(top_k)
    return load_module(f'rag_server_h9_{label}', SERVER)


def aggregate(rows):
    n = len(rows)
    return {
        'n': n,
        'hit_any': sum(1 for row in rows if row['hit_any']),
        'hit_all': sum(1 for row in rows if row['hit_all']),
        'mrr': round(sum(row['mrr'] for row in rows) / n, 4) if n else 0.0,
        'fail_qids': [row['qid'] for row in rows if not row['hit_any']],
    }


def build_pool(srv, rows, para_conn):
    pool = []
    for rank, row in enumerate(rows, 1):
        sha1, url, title, _pagerank, _body_len, _simhash, bm25 = row
        paras = para_conn.execute(
            'SELECT para_id,text,char_start,char_end,heading_path '
            'FROM para WHERE sha1=? ORDER BY para_id', (sha1,)).fetchall()
        for para_id, text, start, end, heading_path in paras:
            pool.append({'para_id': para_id, 'sha1': sha1, 'url': url,
                         'title': title, 'text': text, 'char_start': start,
                         'char_end': end, 'heading_path': heading_path,
                         'doc_rank': rank, 'doc_bm25': float(bm25)})
    return pool


def dev_metrics(srv, base, queries, candidates, doc_conn, para_conn, top_k):
    per_query = []
    recalls = []
    for query in queries:
        candidate = candidates[query['source_candidate_id']]
        used, expr, semantics, nhits = srv.E.build_query(doc_conn, query['query'])
        rows = srv.E.search(doc_conn, expr, top_k)
        rows100 = rows if top_k >= 100 else srv.E.search(doc_conn, expr, 100)
        pool = build_pool(srv, rows, para_conn)
        spans, _found = base.spans_from_paragraphs(query, candidate, para_conn)
        gold = candidate['sha1']
        rank50 = next((i + 1 for i, row in enumerate(rows100[:50])
                       if row[0] == gold), None)
        rank100 = next((i + 1 for i, row in enumerate(rows100[:100])
                        if row[0] == gold), None)
        recalls.append({'qid': query['qid'], 'rank50': rank50, 'rank100': rank100})
        evaluation = {'q': query, 'gold': gold, 'used': used, 'pool': pool,
                      'spans': spans, 'doc_rank': next(
                          (i + 1 for i, row in enumerate(rows) if row[0] == gold),
                          None)}
        if pool:
            base_scores, _idf = srv.R.base_scores(evaluation)
            scored = srv.R.answer_type_scores(evaluation, base_scores)
            time_scores, _time_changed, _time_meta = srv.rerank_paragraphs_time(
                scored, srv.parse_time_intent(query['query']), para_conn)
            entity_scores, _entity_changed, _entity_meta = srv.rerank_paragraphs_entities(
                time_scores, query['query'], para_conn)
            top5 = srv.R.select(entity_scores, cap=2)
            hit_any, hit_all, mrr = srv.R.metrics(top5, evaluation)
            gold_top5 = next((i + 1 for i, (_score, para) in enumerate(top5)
                              if para['sha1'] == gold), None)
        else:
            hit_any = hit_all = False
            mrr = 0.0
            gold_top5 = None
        per_query.append({
            'qid': query['qid'], 'query': query['query'],
            'semantics': semantics, 'hits': nhits, 'doc_rank': evaluation['doc_rank'],
            'docs': len(rows), 'pool': len(pool), 'gold_top5_rank': gold_top5,
            'hit_any': bool(hit_any), 'hit_all': bool(hit_all), 'mrr': round(mrr, 4),
            'top5': [{'sha1': para['sha1'], 'para_id': para['para_id']}
                     for _score, para in top5] if pool else [],
        })
    doc17 = [row for row in per_query if row['doc_rank'] is not None]
    return {
        'all18': aggregate(per_query),
        'doc17': aggregate(doc17),
        'doc_recall_at_50': {
            'hits': sum(1 for row in recalls if row['rank50'] is not None),
            'n': len(recalls),
            'rate': round(sum(1 for row in recalls if row['rank50'] is not None) /
                          len(recalls), 4),
            'miss_qids': [row['qid'] for row in recalls if row['rank50'] is None],
        },
        'doc_recall_at_100': {
            'hits': sum(1 for row in recalls if row['rank100'] is not None),
            'n': len(recalls),
            'rate': round(sum(1 for row in recalls if row['rank100'] is not None) /
                          len(recalls), 4),
            'miss_qids': [row['qid'] for row in recalls if row['rank100'] is None],
        },
        'dev018': next(row for row in per_query if row['qid'] == 'dev-018'),
        'per_query': per_query,
    }


def date_year(srv, sha1):
    pub = srv.date_fields(sha1).get('pub_date')
    return int(pub[:4]) if pub else None


def time_cases(srv, queries):
    cases = []
    for index, query in enumerate(queries, 1):
        intent = srv.parse_time_intent(query)
        citations, _used, semantics, nhits, pool_n, ask_meta = srv.retrieve_for_ask(query)
        conn = srv.open_db()
        pconn = srv.open_para()
        try:
            _orig, used2, expr, search_sem, search_hits = srv.fast_query(conn, query)
            active = intent['type'] in ('explicit', 'relative', 'current',
                                        'historical_upper', 'since')
            rows = srv.Q.search(conn, expr, srv.DOC_TOP_K if active else 5, 3.0, 1.0)
            rows = srv.Q.with_final(rows, 0.0)
            if active:
                rows, _changed, _search_meta = srv.rerank_search_docs(
                    rows, used2, query, pconn, intent)
        finally:
            pconn.close()
            conn.close()
        cases.append({
            'case': index, 'query': query,
            'ask_years': [date_year(srv, item['sha1']) for item in citations[:5]],
            'search_years': [date_year(srv, row[0]) for row in rows[:5]],
            'ask_semantics': semantics, 'ask_hits': nhits, 'ask_pool': pool_n,
            'search_semantics': search_sem, 'search_hits': search_hits,
            'ask_meta_changed': ask_meta.get('changed'),
        })
    return cases


def doc_conflicts(srv, title, text, query_entities):
    return srv.entity_conflict_terms(query_entities, title, text)


def entity_cases(srv, cases):
    out = []
    for pair, query in cases:
        intent = srv.parse_time_intent(query)
        query_entities = srv.extract_query_entities(query)
        conn = srv.open_db()
        pconn = srv.open_para()
        try:
            _orig, used, expr, _sem, _hits = srv.fast_query(conn, query)
            rows = srv.Q.search(conn, expr, srv.DOC_TOP_K, 3.0, 1.0)
            rows = srv.Q.with_final(rows, 0.0)
            if intent['type'] in ('explicit', 'relative', 'current',
                                  'historical_upper', 'since'):
                rows, _changed, _meta = srv.rerank_search_docs(
                    rows, used, query, pconn, intent, 5)
            rows, _echanged, _emeta = srv.rerank_search_docs_entities(
                rows, query, pconn, 5)
            shas = [row[0] for row in rows[:5]]
            texts = srv.entity_text_many(shas, pconn)
        finally:
            pconn.close()
            conn.close()
        search_rows = []
        for row in rows[:5]:
            conflicts = doc_conflicts(srv, row[2], texts.get(row[0], ''), query_entities)
            entities = srv._scan_entities(f'{row[2] or ""}\n{texts.get(row[0], "")}')
            search_rows.append({'title': row[2], 'conflict': bool(conflicts),
                                'pure_biyi': ('笔译' in entities.get('major', []) and
                                              '口译' not in entities.get('major', []))})
        citations, _used, _sem, _hits, _pool, _meta = srv.retrieve_for_ask(query)
        pconn = srv.open_para()
        try:
            texts = srv.entity_text_many([item['sha1'] for item in citations], pconn)
        finally:
            pconn.close()
        ask_rows = []
        for item in citations:
            conflicts = doc_conflicts(srv, item.get('title'), texts.get(item['sha1'], ''),
                                      query_entities)
            entities = srv._scan_entities(
                f'{item.get("title") or ""}\n{texts.get(item["sha1"], "")}')
            ask_rows.append({'title': item.get('title'), 'conflict': bool(conflicts),
                             'pure_biyi': ('笔译' in entities.get('major', []) and
                                           '口译' not in entities.get('major', []))})
        out.append({
            'pair': pair, 'query': query,
            'search_top1_conflict': bool(search_rows and search_rows[0]['conflict']),
            'ask_top1_conflict': bool(ask_rows and ask_rows[0]['conflict']),
            'search_top5_pure_biyi': [row['title'] for row in search_rows if row['pure_biyi']],
            'ask_top5_pure_biyi': [row['title'] for row in ask_rows if row['pure_biyi']],
        })
    latest = next(row for row in out if row['query'] == '最新英语口译培养方案')
    passed = (len(out) == 6 and all(not row['search_top1_conflict'] and
                                    not row['ask_top1_conflict'] for row in out) and
              not latest['search_top5_pure_biyi'])
    return {'cases': out, 'pass': passed}


def main():
    base = load_module('h2_eval_for_h9', PROJECT / 'rag/h2/h2_eval.py')
    time_mod = load_module('h2_time_for_h9', PROJECT / 'rag/h2/h2_time_cases.py')
    entity_mod = load_module('h7_3_cases_for_h9', PROJECT / 'rag/h7_3/h7_3_cases.py')
    queries = base.load_dev()
    with open(CAND, encoding='utf-8', newline='') as handle:
        candidates = {row['candidate_id']: row for row in csv.DictReader(handle)}
    h5j = {case['query']: case for case in
           json.loads(H5J_TIME.read_text(encoding='utf-8'))['cases']}
    results = {}
    for top_k in (50, 100):
        srv = load_server(str(top_k), top_k)
        doc_conn = sqlite3.connect('file:' + str(DOC_DB) + '?mode=ro', uri=True)
        para_conn = sqlite3.connect(
            'file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True)
        para_conn.execute('PRAGMA query_only=ON')
        try:
            dev = dev_metrics(srv, base, queries, candidates, doc_conn, para_conn, top_k)
        finally:
            para_conn.close()
            doc_conn.close()
        tcases = time_cases(srv, time_mod.QUERIES)
        for case in tcases:
            old = h5j[case['query']]
            case['matches_h5j'] = (
                case['ask_years'] == old['ask']['top5_years'] and
                case['search_years'] == old['search']['top5_years'])
        ecases = entity_cases(srv, entity_mod.CASES)
        results[str(top_k)] = {
            'top_k': top_k, 'doc_top_k': srv.DOC_TOP_K,
            'version': srv.VERSION, 'dev': dev, 'time': {
                'cases': tcases, 'matches_h5j': sum(1 for c in tcases if c['matches_h5j']),
                'pass': all(c['matches_h5j'] for c in tcases),
            }, 'entity': ecases,
        }
        print(json.dumps({'top_k': top_k, 'dev_all18': dev['all18'],
                          'dev_doc17': dev['doc17'],
                          'recall50': dev['doc_recall_at_50']['hits'],
                          'recall100': dev['doc_recall_at_100']['hits'],
                          'dev018': dev['dev018'],
                          'time': results[str(top_k)]['time']['pass'],
                          'entity': ecases['pass']}, ensure_ascii=False), flush=True)
    a, b = results['50'], results['100']
    a_time = {(case['case']): (case['ask_years'], case['search_years'])
              for case in a['time']['cases']}
    for case in b['time']['cases']:
        case['same_as_50'] = (case['ask_years'], case['search_years']) == a_time[case['case']]
    b['time']['same_as_50'] = all(case['same_as_50'] for case in b['time']['cases'])
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'default_top_k': 50,
        'config_env': 'RAG_DOC_TOP_K',
        'a': a, 'b': b,
        'ab_delta': {
            'hit_any_all18': b['dev']['all18']['hit_any'] - a['dev']['all18']['hit_any'],
            'hit_all_all18': b['dev']['all18']['hit_all'] - a['dev']['all18']['hit_all'],
            'mrr_all18': round(b['dev']['all18']['mrr'] - a['dev']['all18']['mrr'], 4),
            'hit_any_doc17': b['dev']['doc17']['hit_any'] - a['dev']['doc17']['hit_any'],
            'mrr_doc17': round(b['dev']['doc17']['mrr'] - a['dev']['doc17']['mrr'], 4),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps({'delta': payload['ab_delta'],
                      'b_time_same_as_50': b['time']['same_as_50'],
                      'b_entity_pass': b['entity']['pass']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
