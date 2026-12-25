#!/usr/bin/env python3
"""H7.1 time regression: run 10 cases with time plus entity factors."""

import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT = PROJECT / 'rag' / 'h7_1' / 'h7_1_time_cases.json'
OLD = PROJECT / 'rag' / 'h5j' / 'h5j_time_cases.json'
DEV_EVAL = PROJECT / 'rag' / 'h7_1' / 'h7_1_dev_eval.json'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def date_row(server, sha1):
    fields = server.date_fields(sha1)
    pub_date = fields.get('pub_date')
    return {'sha1': sha1, 'pub_date': pub_date,
            'year': int(pub_date[:4]) if pub_date else None,
            'validity': fields.get('validity')}


def search_top5(server, query, intent):
    conn = server.open_db()
    pconn = server.open_para()
    try:
        _original, used, expr, semantics, hits = server.fast_query(conn, query)
        active = intent['type'] in (
            'explicit', 'relative', 'current', 'historical_upper', 'since')
        rows = server.Q.search(conn, expr, server.TIME_CANDIDATES, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
        baseline = [date_row(server, row[0]) for row in rows[:5]]
        meta = {'type': intent['type'], 'changed': False}
        if active:
            rows, _changed, meta = server.rerank_search_docs(
                rows, used, query, pconn, intent, 5)
        if server.entity_constraint_allowed(intent):
            rows, entity_changed, entity_meta = server.rerank_search_docs_entities(
                rows, query, pconn, 5)
        else:
            entity_changed = False
            entity_meta = {'changed': False, 'skipped': 'time_intent_guard'}
        meta['entity_changed'] = entity_changed
        meta['entity'] = entity_meta
        top = [date_row(server, row[0]) for row in rows[:5]]
        return top, baseline, semantics, hits, meta
    finally:
        pconn.close()
        conn.close()


def atomic_json(path, payload):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


def main():
    module = load_module('h2_time_for_h7', PROJECT / 'rag' / 'h2' / 'h2_time_cases.py')
    module.OUT = OUT
    module.search_top5 = search_top5
    with contextlib.redirect_stdout(io.StringIO()):
        module.main()
    current = json.loads(OUT.read_text(encoding='utf-8'))
    old = {case['case']: case for case in
           json.loads(OLD.read_text(encoding='utf-8'))['cases']}
    comparisons = []
    for case in current['cases']:
        before = old[case['case']]
        comparisons.append({
            'case': case['case'],
            'ask_same': before['ask']['top5_years'] == case['ask']['top5_years'],
            'search_same': before['search']['top5_years'] == case['search']['top5_years'],
            'ask_before': before['ask']['top5_years'],
            'ask_after': case['ask']['top5_years'],
            'search_before': before['search']['top5_years'],
            'search_after': case['search']['top5_years'],
        })
    current['comparison_to_h5j'] = {
        'all_10_top5_unchanged': len(comparisons) == 10 and all(
            item['ask_same'] and item['search_same'] for item in comparisons),
        'cases': comparisons,
    }
    atomic_json(OUT, current)
    dev = json.loads(DEV_EVAL.read_text(encoding='utf-8'))
    dev['time_cases'] = current['cases']
    dev['time_comparison_to_h5j'] = current['comparison_to_h5j']
    atomic_json(DEV_EVAL, dev)
    print(json.dumps({
        'time_cases': len(comparisons),
        'all_10_top5_unchanged': current['comparison_to_h5j'][
            'all_10_top5_unchanged'],
        'changed_cases': [item['case'] for item in comparisons
                          if not (item['ask_same'] and item['search_same'])],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
