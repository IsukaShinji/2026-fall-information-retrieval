#!/usr/bin/env python3
"""H7.1: verify four F0 queries after time plus entity reranking."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag' / 'current' / 'server.py'
BASELINE = PROJECT / 'rag' / 'd0' / 'd0_baseline_top10.json'
OUT = PROJECT / 'rag' / 'h7_1' / 'h7_1_f0_check.json'
DEV_EVAL = PROJECT / 'rag' / 'h7_1' / 'h7_1_dev_eval.json'
QIDS = ('dev-001', 'dev-006', 'dev-008', 'dev-024')


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h7_1_f0', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h7_1_f0'] = module
    spec.loader.exec_module(module)
    return module


def atomic_json(path, payload):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


def main():
    server = load_server()
    baseline = json.loads(BASELINE.read_text(encoding='utf-8'))
    checks = []
    for qid in QIDS:
        query = baseline[qid]['query']
        intent = server.parse_time_intent(query)
        active = intent['type'] in (
            'explicit', 'relative', 'current', 'historical_upper', 'since')
        dconn = server.open_db()
        pconn = server.open_para()
        try:
            _original, used, expr, _semantics, _hits = server.fast_query(dconn, query)
            rows = server.Q.search(dconn, expr, server.TIME_CANDIDATES, 3.0, 1.0)
            rows = server.Q.with_final(rows, 0.0)
            if active:
                rows, _changed, _meta = server.rerank_search_docs(
                    rows, used, query, pconn, intent, 10)
            if server.entity_constraint_allowed(intent):
                rows, entity_changed, entity_meta = server.rerank_search_docs_entities(
                    rows, query, pconn, 10)
            else:
                entity_changed = False
                entity_meta = {'changed': False, 'skipped': 'time_intent_guard'}
        finally:
            pconn.close()
            dconn.close()
        got = [{'rank': index + 1, 'sha1': row[0],
                'score': round(-float(row[7]), 6)}
               for index, row in enumerate(rows[:10])]
        expected = [{'rank': item['rank'], 'sha1': item['sha1'],
                     'score': item['score']}
                    for item in baseline[qid]['results'][:10]]
        checks.append({
            'qid': qid,
            'query': query,
            'entities': server.extract_query_entities(query),
            'entity_changed': entity_changed,
            'entity_meta': entity_meta,
            'got': got,
            'expected': expected,
            'identical': got == expected,
        })
    payload = {'generated_at_utc': datetime.now(timezone.utc).isoformat(),
               'server_version': server.VERSION,
               'checks': checks,
               'pass': all(item['identical'] for item in checks)}
    atomic_json(OUT, payload)
    dev = json.loads(DEV_EVAL.read_text(encoding='utf-8'))
    dev['f0_checks'] = checks
    dev['f0_identical'] = payload['pass']
    atomic_json(DEV_EVAL, dev)
    print(json.dumps({'pass': payload['pass'],
                      'identical': [item['qid'] for item in checks
                                    if item['identical']]}, ensure_ascii=False))


if __name__ == '__main__':
    main()
