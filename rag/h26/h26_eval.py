#!/usr/bin/env python3
"""H26 dev gate: time -> title-phrase -> entity-tree -> conflict reranking."""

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
H2_EVAL = PROJECT / 'rag/h2/h2_eval.py'
DEV = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
CAND = Path.home() / 'search3_work/rag/eval/candidates_20261120.csv'
DOC_DB = Path.home() / 'search3_work/full_index_v2/full_index_544615_simhash.sqlite'
PARA_DB = Path.home() / 'search3_work/para_index_v1/para.sqlite'
OUT = PROJECT / 'rag/h26/h26_dev_eval.json'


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
    base = load_module('h2_eval_for_h23', H2_EVAL)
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
                body_texts = {}
                for para in evaluation['pool']:
                    body_texts.setdefault(para['sha1'], []).append(
                        para.get('text') or '')
                body_texts = {sha1: '\n'.join(values)
                              for sha1, values in body_texts.items()}
                phrase_scores, phrase_changed, phrase_meta = \
                    srv.rerank_paragraphs_phrase(
                        time_scores, query['query'], para_conn,
                        body_texts=body_texts)
                phrase_top5 = srv.R.select(phrase_scores, cap=2)
                tree_scores, tree_changed, tree_meta = \
                    srv.rerank_paragraphs_entity_tree(
                        phrase_scores, query['query'], para_conn)
                tree_top5 = srv.R.select(tree_scores, cap=2)
                if srv.entity_constraint_allowed(intent):
                    final_scores, entity_changed, entity_meta = \
                        srv.rerank_paragraphs_entities(
                            tree_scores, query['query'], para_conn)
                else:
                    final_scores = tree_scores
                    entity_changed = False
                    entity_meta = {'changed': False,
                                   'skipped': 'time_intent_guard'}
                final_top5 = srv.R.select(final_scores, cap=2)
                baseline_any, baseline_all, baseline_mrr = srv.R.metrics(
                    base_top5, evaluation)
                time_any, time_all, time_mrr = srv.R.metrics(
                    time_top5, evaluation)
                phrase_any, phrase_all, phrase_mrr = srv.R.metrics(
                    phrase_top5, evaluation)
                tree_any, tree_all, tree_mrr = srv.R.metrics(
                    tree_top5, evaluation)
                final_any, final_all, final_mrr = srv.R.metrics(
                    final_top5, evaluation)
            else:
                base_top5 = time_top5 = phrase_top5 = tree_top5 = final_top5 = []
                baseline_any = baseline_all = time_any = time_all = False
                phrase_any = phrase_all = tree_any = tree_all = False
                final_any = final_all = False
                baseline_mrr = time_mrr = phrase_mrr = tree_mrr = final_mrr = 0.0
                time_changed = phrase_changed = tree_changed = entity_changed = False
                time_meta = {'type': intent['type'], 'changed': False}
                phrase_meta = {'changed': False}
                tree_meta = {'changed': False}
                entity_meta = {'changed': False}
            baseline_keys = [(p['sha1'], p['para_id']) for _s, p in base_top5]
            time_keys = [(p['sha1'], p['para_id']) for _s, p in time_top5]
            phrase_keys = [(p['sha1'], p['para_id']) for _s, p in phrase_top5]
            tree_keys = [(p['sha1'], p['para_id']) for _s, p in tree_top5]
            final_keys = [(p['sha1'], p['para_id']) for _s, p in final_top5]
            per_query.append({
                'qid': query['qid'],
                'query': query['query'],
                'doc_rank': evaluation['doc_rank'],
                'semantics': semantics,
                'hits': nhits,
                'pool': len(evaluation['pool']),
                'intent': intent,
                'time_meta': time_meta,
                'phrase_meta': phrase_meta,
                'entity_tree_meta': tree_meta,
                'entity_meta': entity_meta,
                'baseline': {
                    'hit_any': bool(baseline_any), 'hit_all': bool(baseline_all),
                    'mrr': round(baseline_mrr, 4),
                    'top5': base.top5_dates(srv, base_top5),
                },
                'time': {
                    'hit_any': bool(time_any), 'hit_all': bool(time_all),
                    'mrr': round(time_mrr, 4),
                    'top5': base.top5_dates(srv, time_top5),
                },
                'phrase': {
                    'hit_any': bool(phrase_any), 'hit_all': bool(phrase_all),
                    'mrr': round(phrase_mrr, 4),
                    'top5': base.top5_dates(srv, phrase_top5),
                },
                'entity_tree': {
                    'hit_any': bool(tree_any), 'hit_all': bool(tree_all),
                    'mrr': round(tree_mrr, 4),
                    'top5': base.top5_dates(srv, tree_top5),
                },
                'h26': {
                    'hit_any': bool(final_any), 'hit_all': bool(final_all),
                    'mrr': round(final_mrr, 4),
                    'top5': base.top5_dates(srv, final_top5),
                },
                'time_changed': time_changed,
                'phrase_changed': phrase_changed,
                'entity_tree_changed': tree_changed,
                'entity_changed': entity_changed,
                'time_order_changed': baseline_keys != time_keys,
                'phrase_order_changed': time_keys != phrase_keys,
                'entity_tree_order_changed': phrase_keys != tree_keys,
                'entity_order_changed': tree_keys != final_keys,
            })
            print(f"[{index}/18] {query['qid']} tree={tree_changed} "
                  f"base={bool(baseline_any)} h24={bool(final_any)} "
                  f"mrr={final_mrr:.4f}", flush=True)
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
        'phrase_factors': {'title': srv.PHRASE_FACTOR_TITLE,
                           'body': srv.PHRASE_FACTOR_BODY,
                           'none': srv.PHRASE_FACTOR_NONE},
        'entity_tree_factors': {'same_root': srv.ENTITY_TREE_FACTOR_SAME_ROOT,
                                'other_root': srv.ENTITY_TREE_FACTOR_OTHER_ROOT,
                                'none': srv.ENTITY_TREE_FACTOR_NONE},
        'c1_frozen': base.C1_FROZEN,
        'baseline': {
            'all18': base.aggregate(per_query, 'baseline'),
            'doc17': base.aggregate(doc_rows, 'baseline'),
            'c1_hit14': base.aggregate(c1_hit14, 'baseline'),
        },
        'time': {
            'all18': base.aggregate(per_query, 'time'),
            'doc17': base.aggregate(doc_rows, 'time'),
        },
        'phrase': {
            'all18': base.aggregate(per_query, 'phrase'),
            'doc17': base.aggregate(doc_rows, 'phrase'),
        },
        'entity_tree': {
            'all18': base.aggregate(per_query, 'entity_tree'),
            'doc17': base.aggregate(doc_rows, 'entity_tree'),
        },
        'h26': {
            'all18': base.aggregate(per_query, 'h26'),
            'doc17': base.aggregate(doc_rows, 'h26'),
            'c1_hit14': base.aggregate(c1_hit14, 'h26'),
        },
        'changed_qids': [row['qid'] for row in per_query if row['entity_tree_changed']],
        'reordered_qids': [row['qid'] for row in per_query
                           if row['entity_tree_order_changed']],
        'per_query': per_query,
    }
    doc17 = result['h26']['doc17']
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
        'time_doc17': result['time']['doc17'],
        'phrase_doc17': result['phrase']['doc17'],
        'entity_tree_doc17': result['entity_tree']['doc17'],
        'h26_doc17': result['h26']['doc17'],
        'h26_all18': result['h26']['all18'],
        'entity_tree_changed_qids': result['changed_qids'],
        'entity_tree_reordered_qids': result['reordered_qids'],
        'gate': result['gate'],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
