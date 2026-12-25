#!/usr/bin/env python3
"""H9 retrieval-only latency benchmark for RAG_DOC_TOP_K=50/100."""

import importlib.util
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
DEV = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
AB = PROJECT / 'rag/h9/h9_ab.json'
OUT = PROJECT / 'rag/h9/h9_bench.json'
REPS = 3


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_server(label, top_k):
    os.environ['RAG_DOC_TOP_K'] = str(top_k)
    return load_module(f'rag_server_h9_bench_{label}', SERVER)


def percentile(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, max(0, int(round(p / 100.0 * (len(values) - 1)))))]


def main():
    dev_queries = []
    with open(DEV, encoding='utf-8') as handle:
        for line in handle:
            item = json.loads(line)
            if item['split'] != 'dev':
                raise RuntimeError(f"non-dev split: {item['qid']}")
            if item['answerable']:
                dev_queries.append(item['query'])
    time_mod = load_module('h2_time_for_h9_bench', PROJECT / 'rag/h2/h2_time_cases.py')
    entity_mod = load_module('h7_3_cases_for_h9_bench', PROJECT / 'rag/h7_3/h7_3_cases.py')
    queries = dev_queries + list(time_mod.QUERIES) + [query for _pair, query in entity_mod.CASES]
    latencies = {}
    for top_k in (50, 100):
        srv = load_server(str(top_k), top_k)
        for query in queries:
            srv.retrieve_for_ask(query)
        samples = []
        per_query = []
        for round_no in range(REPS):
            for query in queries:
                started = time.perf_counter()
                srv.retrieve_for_ask(query)
                elapsed = (time.perf_counter() - started) * 1000.0
                samples.append(elapsed)
                per_query.append({'round': round_no + 1, 'query': query,
                                  'retrieval_ms': round(elapsed, 3)})
        latencies[str(top_k)] = {
            'top_k': top_k,
            'queries': len(queries),
            'reps': REPS,
            'samples': len(samples),
            'p50_ms': round(percentile(samples, 50), 3),
            'p95_ms': round(percentile(samples, 95), 3),
            'mean_ms': round(sum(samples) / len(samples), 3),
            'max_ms': round(max(samples), 3),
            'per_query': per_query,
        }
        print(json.dumps({str(top_k): {key: latencies[str(top_k)][key]
                                      for key in ('p50_ms', 'p95_ms', 'mean_ms', 'max_ms')}},
                         ensure_ascii=False), flush=True)
    ab = json.loads(AB.read_text(encoding='utf-8'))
    a, b = ab['a']['dev']['all18'], ab['b']['dev']['all18']
    p95_delta = round(latencies['100']['p95_ms'] - latencies['50']['p95_ms'], 3)
    hit_any_delta = b['hit_any'] - a['hit_any']
    mrr_delta = round(b['mrr'] - a['mrr'], 4)
    recommend_100 = hit_any_delta >= 1 and mrr_delta >= 0 and p95_delta < 300
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'version': 'h9-20261125',
        'query_set': 'dev18+time10+entity6',
        'warmup': 'one full 34-query pass per K',
        'a': latencies['50'],
        'b': latencies['100'],
        'comparison': {
            'p50_delta_ms': round(latencies['100']['p50_ms'] - latencies['50']['p50_ms'], 3),
            'p95_delta_ms': p95_delta,
            'hit_any_delta_all18': hit_any_delta,
            'mrr_delta_all18': mrr_delta,
            'b_time_same_as_a': ab['b']['time']['same_as_50'],
            'b_entity_pass': ab['b']['entity']['pass'],
        },
        'decision': {
            'gate': 'hit_any_delta>=1 and mrr_delta>=0 and p95_delta<300',
            'recommend_100': bool(recommend_100),
            'recommended_top_k': 100 if recommend_100 else 50,
            'reason': ('扩池有收益' if recommend_100 else '扩池无收益：回退 50'),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps({'comparison': payload['comparison'],
                      'decision': payload['decision']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
