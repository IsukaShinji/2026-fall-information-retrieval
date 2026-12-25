#!/usr/bin/env python3
"""Build per-query metric vectors and latency stats for the Work3 evaluation report."""

import csv
import hashlib
import json
import sqlite3
import statistics as st
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0, str(PROJECT / '工具/search3'))
sys.path.insert(0, str(PROJECT))

import ltr_b_v2 as L
import eval_b0_linear as E
import query_full_index_v2 as qv

OUT = Path(__file__).resolve().parent
REFERENCE = Path('~/search3_work/ltr_b_v3_final/eval_map_v3_result.json')


def ap10(rows, qrels):
    relevant = {sha1 for sha1, rel in qrels.items() if rel > 0}
    if not relevant:
        return None
    hits = 0
    total = 0.0
    for rank, row in enumerate(rows[:10], 1):
        if row[0] in relevant:
            hits += 1
            total += hits / rank
    return total / min(len(relevant), 10)


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, max(0, int(round((p / 100.0) * (len(values) - 1)))))]


def evaluate(name, qrels, con, tc):
    rows = []
    for query, docs in qrels.items():
        t0 = time.perf_counter()
        _, _, expr, _, _ = qv.build_query(con, query)
        t1 = time.perf_counter()
        qv.search(con, expr, 100, 3.0, 1.0)
        t2 = time.perf_counter()
        a_top, b_top = E.rank(con, query, tc, 3.0, 100)
        t3 = time.perf_counter()
        av = L.ndcg10(a_top, docs)
        bv = L.ndcg10(b_top, docs)
        am = ap10(a_top, docs)
        bm = ap10(b_top, docs)
        if None in (av, bv, am, bm):
            continue
        rows.append({
            'split': name,
            'query': query,
            'ndcg_A': av,
            'ndcg_B0': bv,
            'map_A': am,
            'map_B0': bm,
            'delta_ndcg': bv - av,
            'delta_map': bm - am,
            'bm25_ms': round(1000 * (t2 - t1), 3),
            'pipeline_ms': round(1000 * (t3 - t2), 3),
        })
    return rows


def summarize(rows):
    nd = [r['ndcg_B0'] - r['ndcg_A'] for r in rows]
    mp = [r['map_B0'] - r['map_A'] for r in rows]
    return {
        'nq': len(rows),
        'ndcg10': {
            'A': st.fmean(r['ndcg_A'] for r in rows),
            'B0': st.fmean(r['ndcg_B0'] for r in rows),
            'delta': st.fmean(nd),
            'bootstrap': L.paired_bootstrap(nd, rounds=10000),
        },
        'map10': {
            'A': st.fmean(r['map_A'] for r in rows),
            'B0': st.fmean(r['map_B0'] for r in rows),
            'delta': st.fmean(mp),
            'bootstrap': L.paired_bootstrap(mp, rounds=10000),
        },
    }


def latency(rows):
    out = {}
    for key in ('bm25_ms', 'pipeline_ms'):
        values = [r[key] for r in rows]
        warm = values[1:] if len(values) > 1 else values
        out[key] = {
            'first': values[0],
            'p50_warm': pct(warm, 50),
            'p95_warm': pct(warm, 95),
            'max_warm': max(warm),
            'mean_warm': round(st.fmean(warm), 3),
            'n': len(warm),
        }
    return out


def main():
    started = datetime.now(timezone.utc).isoformat()
    meta, variants = L.load_meta()
    q22, _, _ = L.load_qrels('2022秋标注.xlsx', meta, variants)
    q24, _, _ = L.load_qrels('2024秋标注.xlsx', meta, variants)
    q25, _, _ = L.load_qrels('2025秋标注.xlsx', meta, variants)
    dev = L.merge_qrels((q22, q24))

    con = sqlite3.connect(f'file:{L.DEFAULT_INDEX}?mode=ro', uri=True)
    tc = qv.TextCache()
    dev_rows = evaluate('dev', dev, con, tc)
    val_rows = evaluate('val', q25, con, tc)
    all_rows = dev_rows + val_rows

    fields = list(all_rows[0])
    with (OUT / 'per_query_metrics.csv').open('w', encoding='utf-8', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    report = {
        'generated_at': started,
        'source_index': str(L.DEFAULT_INDEX),
        'caliber': {
            'dev': '2022+2024, merged by query string, max rel per sha1',
            'val': '2025',
            'ndcg10': 'gain 2^rel-1, rel>0 only, k=10',
            'map10': 'relevant rel>0, denominator min(R,10)',
        },
        'dev': summarize(dev_rows),
        'val': summarize(val_rows),
        'latency': {
            'dev': latency(dev_rows),
            'val': latency(val_rows),
        },
    }

    if REFERENCE.exists():
        ref = json.loads(REFERENCE.read_text(encoding='utf-8'))
        checks = {}
        for split in ('dev', 'val'):
            for metric in ('ndcg10', 'map10'):
                for run in ('A', 'B0'):
                    got = report[split][metric][run]
                    want = ref[split][metric][run]
                    checks[f'{split}.{metric}.{run}'] = {
                        'got': got,
                        'want': want,
                        'abs_diff': abs(got - want),
                        'ok': abs(got - want) <= 1e-9,
                    }
        report['verification_vs_eval_map_v3'] = {
            'reference': str(REFERENCE),
            'all_ok': all(item['ok'] for item in checks.values()),
            'checks': checks,
        }

    (OUT / 'report_assets.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    lines = []
    for name in ('build_report_assets.py', 'per_query_metrics.csv', 'report_assets.json'):
        digest = hashlib.sha256((OUT / name).read_bytes()).hexdigest()
        lines.append(f'{digest}  {name}')
    (OUT / 'SHA256SUMS').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({
        'dev_nq': report['dev']['nq'],
        'val_nq': report['val']['nq'],
        'verification_all_ok': report.get('verification_vs_eval_map_v3', {}).get('all_ok'),
        'latency_dev': report['latency']['dev'],
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
