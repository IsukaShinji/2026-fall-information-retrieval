#!/usr/bin/env python3
"""Measure single-run search+dedupe latency with a fresh TextCache per run."""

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
import query_full_index_v2 as qv

OUT = Path(__file__).resolve().parent


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, max(0, int(round((p / 100.0) * (len(values) - 1)))))]


def summarize(values):
    warm = values[1:] if len(values) > 1 else values
    return {
        'first': round(values[0], 3),
        'p50_warm': round(pct(warm, 50), 3),
        'p95_warm': round(pct(warm, 95), 3),
        'max_warm': round(max(warm), 3),
        'mean_warm': round(st.fmean(warm), 3),
        'n': len(warm),
    }


def measure(queries, con, run):
    tc = qv.TextCache()
    values = []
    for query in queries:
        t0 = time.perf_counter()
        _, _, expr, _, _ = qv.build_query(con, query)
        rows = qv.search(con, expr, 100, 3.0, 1.0)
        if run == 'A':
            ranked, _ = L.dedupe_scored(rows, [-float(r[6] or 0) for r in rows], tc, 10, 0.8)
            qv.clean_top(ranked, tc, 0.8, 10)
        else:
            raw = qv.with_final(rows, 0.2)
            ranked, _ = L.dedupe_scored(rows, [-float(r[7] or 0) for r in raw], tc, 10, 0.8)
            qv.clean_top(ranked, tc, 0.8, 10)
        values.append(1000 * (time.perf_counter() - t0))
    return summarize(values)


def main():
    meta, variants = L.load_meta()
    q22, _, _ = L.load_qrels('2022秋标注.xlsx', meta, variants)
    q24, _, _ = L.load_qrels('2024秋标注.xlsx', meta, variants)
    q25, _, _ = L.load_qrels('2025秋标注.xlsx', meta, variants)
    dev = list(L.merge_qrels((q22, q24)))
    val = list(q25)

    con = sqlite3.connect(f'file:{L.DEFAULT_INDEX}?mode=ro', uri=True)
    result = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'note': 'build_query + FTS5 search + dedupe + clean_top; fresh TextCache per run; first query excluded from warm stats',
        'split': {},
    }
    for name, queries in (('dev', dev), ('val', val)):
        result['split'][name] = {
            'nq': len(queries),
            'A': measure(queries, con, 'A'),
            'B0': measure(queries, con, 'B0'),
        }

    (OUT / 'single_run_latency.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result['split'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
