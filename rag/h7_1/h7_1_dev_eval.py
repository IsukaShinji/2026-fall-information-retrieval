#!/usr/bin/env python3
"""H7.1 dev gate: time-aware paragraph scoring followed by entity downweight."""

import argparse
import csv
import importlib.util
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
H2_EVAL = PROJECT / 'rag' / 'h2' / 'h2_eval.py'
SERVER = PROJECT / 'rag' / 'current' / 'server.py'
DEV = Path.home() / 'search3_work' / 'rag' / 'eval' / 'queries_dev.jsonl'
CAND = Path.home() / 'search3_work' / 'rag' / 'eval' / 'candidates_20261120.csv'
DOC_DB = Path.home() / 'search3_work' / 'full_index_v2' / 'full_index_544615_simhash.sqlite'
PARA_DB = Path.home() / 'search3_work' / 'para_index_v1' / 'para.sqlite'
OUT = PROJECT / 'rag' / 'h7_1' / 'h7_1_dev_eval.json'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(OUT))
    args = parser.parse_args()
    base = load_module('h2_eval_for_h7', H2_EVAL)
    srv = base.load_server()
    queries = base.load_dev()
    with open(CAND, encoding='utf-8', newline='') as handle:
        candidates = {row['candidate_id']: row for row in csv.DictReader(handle)}
    doc_conn = sqlite3.connect('file:' + str(DOC_DB) + '?mode=ro', uri=True)
    para_conn = sqlite3.connect(
        'file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True)
    para_conn.execute('PRAGMA query_only=ON')
    per_query = []
    try:
        for index, query in enumerate(queries, 1):
            candidate = candidates.get(query['source_candidate_id'])
            if candidate is None:
                raise RuntimeError(f"missing candidate: {query['qid']}")
            evaluation, semantics, nhits = base.build_eval(
                srv, doc_conn, para_conn, query, candidate)
            intent = srv.parse_time_intent(query['query'])
            if evaluation['pool']:
                baseline_scores, _idf = srv.R.base_scores(evaluation)
                scored = srv.R.answer_type_scores(evaluation, baseline_scores)
                base_top5 = srv.R.select(scored, cap=2)
                time_scores, time_changed, time_meta = srv.rerank_paragraphs_time(
                    scored, intent, para_conn)
                time_top5 = srv.R.select(time_scores, cap=2)
                time_any, time_all, time_mrr = srv.R.metrics(time_top5, evaluation)
                if srv.entity_constraint_allowed(intent):
                    h7_scores, entity_changed, entity_meta = srv.rerank_paragraphs_entities(
                        time_scores, query['query'], para_conn)
                else:
                    h7_scores = time_scores
                    entity_changed = False
                    entity_meta = {'changed': False,
                                   'skipped': 'time_intent_guard'}
                h7_top5 = srv.R.select(h7_scores, cap=2)
                baseline_any, baseline_all, baseline_mrr = srv.R.metrics(
                    base_top5, evaluation)
                h7_any, h7_all, h7_mrr = srv.R.metrics(h7_top5, evaluation)
            else:
                base_top5, time_top5, h7_top5 = [], [], []
                baseline_any = baseline_all = h7_any = h7_all = False
                baseline_mrr = h7_mrr = 0.0
                time_changed = entity_changed = False
                time_meta = {'type': intent['type'], 'changed': False}
                entity_meta = {'changed': False}
                time_any = time_all = False
                time_mrr = 0.0
            baseline_keys = [(p['sha1'], p['para_id']) for _s, p in base_top5]
            time_keys = [(p['sha1'], p['para_id']) for _s, p in time_top5]
            h7_keys = [(p['sha1'], p['para_id']) for _s, p in h7_top5]
            per_query.append({
                'qid': query['qid'],
                'query': query['query'],
                'doc_rank': evaluation['doc_rank'],
                'semantics': semantics,
                'hits': nhits,
                'pool': len(evaluation['pool']),
                'intent': intent,
                'time_meta': time_meta,
                'entity_meta': entity_meta,
                'baseline': {
                    'hit_any': bool(baseline_any), 'hit_all': bool(baseline_all),
                    'mrr': round(baseline_mrr, 4),
                    'top5': base.top5_dates(srv, base_top5),
                },
                'time': {
                    'hit_any': bool(time_any),
                    'hit_all': bool(time_all),
                    'mrr': round(time_mrr, 4),
                    'top5': base.top5_dates(srv, time_top5),
                },
                'h7': {
                    'hit_any': bool(h7_any), 'hit_all': bool(h7_all),
                    'mrr': round(h7_mrr, 4),
                    'top5': base.top5_dates(srv, h7_top5),
                },
                'time_changed': time_changed,
                'entity_changed': entity_changed,
                'time_order_changed': baseline_keys != time_keys,
                'entity_order_changed': time_keys != h7_keys,
            })
            print(f"[{index}/18] {query['qid']} entity={entity_changed} "
                  f"base={bool(baseline_any)} h7={bool(h7_any)} "
                  f"mrr={h7_mrr:.4f}", flush=True)
    finally:
        para_conn.close()
        doc_conn.close()

    doc_rows = [row for row in per_query if row['doc_rank'] is not None]
    c1_hit14 = [row for row in per_query if row['baseline']['hit_any']]
    result = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'version': srv.VERSION,
        'time_factor': srv.TIME_FACTOR,
        'entity_factor': srv.ENTITY_FACTOR,
        'c1_frozen': base.C1_FROZEN,
        'baseline': {
            'all18': base.aggregate(per_query, 'baseline'),
            'doc17': base.aggregate(doc_rows, 'baseline'),
            'c1_hit14': base.aggregate(c1_hit14, 'baseline'),
        },
        'h7': {
            'all18': base.aggregate(per_query, 'h7'),
            'doc17': base.aggregate(doc_rows, 'h7'),
            'c1_hit14': base.aggregate(c1_hit14, 'h7'),
        },
        'changed_qids': [row['qid'] for row in per_query if row['entity_changed']],
        'reordered_qids': [row['qid'] for row in per_query
                           if row['entity_order_changed']],
        'per_query': per_query,
    }
    doc17 = result['h7']['doc17']
    result['gate'] = {
        'hit_any_doc17_ge_14': doc17['hit_any'] >= 14,
        'mrr_doc17_ge_0.5343': doc17['mrr'] >= 0.5343,
        'pass': doc17['hit_any'] >= 14 and doc17['mrr'] >= 0.5343,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + '.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, out)
    print(json.dumps({
        'baseline_doc17': result['baseline']['doc17'],
        'h7_doc17': result['h7']['doc17'],
        'h7_all18': result['h7']['all18'],
        'entity_changed_qids': result['changed_qids'],
        'reordered_qids': result['reordered_qids'],
        'gate': result['gate'],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
