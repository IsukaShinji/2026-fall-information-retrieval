#!/usr/bin/env python3
"""Evaluate the existing linear B0 (BM25 + PageRank) against A with the
same representative-selection rule used by the LTR candidate."""

import json
import sqlite3
import statistics
import sys
from pathlib import Path

sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/工具')

import ltr_b_v2 as L
import query_full_index_v2 as qv


def rank_rows(rows, text_cache):
    a_rows, _ = L.dedupe_scored(rows, [-float(r[6] or 0) for r in rows], text_cache, 10, 0.8)
    raw = qv.with_final(rows, 0.2)
    b_rows, _ = L.dedupe_scored(rows, [-float(r[7] or 0) for r in raw], text_cache, 10, 0.8)
    return qv.clean_top(a_rows, text_cache, 0.8, 10), qv.clean_top(b_rows, text_cache, 0.8, 10)


def rank(con, query, text_cache, title_weight=3.0, limit=100):
    _, _, expr, _, _ = qv.build_query(con, query)
    rows = qv.search(con, expr, limit, title_weight, 1.0)
    a_top, b_top = rank_rows(rows, text_cache)
    if len(a_top) < 10 or len(b_top) < 10:
        _, _, expr_or, _, _ = qv.build_or_query(con, query)
        rows_or = qv.search(con, expr_or, limit, title_weight, 1.0)
        a_or, b_or = rank_rows(rows_or, text_cache)
        if len(a_or) > len(a_top):
            a_top = a_or
        if len(b_or) > len(b_top):
            b_top = b_or
    return a_top, b_top


def evaluate(qrels, con, text_cache):
    av, bv, deltas, overlap = [], [], [], []
    identical = 0
    for query, qdocs in qrels.items():
        a_top, b_top = rank(con, query, text_cache)
        a = L.ndcg10(a_top, qdocs)
        b = L.ndcg10(b_top, qdocs)
        if a is None or b is None:
            continue
        av.append(a)
        bv.append(b)
        deltas.append(b - a)
        au = [r[1] for r in a_top]
        bu = [r[1] for r in b_top]
        overlap.append(len(set(au) & set(bu)) / max(1, len(au)))
        identical += set(au) == set(bu)
    return {
        'nq': len(av),
        'A': statistics.fmean(av),
        'B0': statistics.fmean(bv),
        'delta': statistics.fmean(deltas),
        'bootstrap': L.paired_bootstrap(deltas, rounds=10000),
        'overlap_mean': statistics.fmean(overlap),
        'identical_sets': identical,
    }


def main():
    meta, variants = L.load_meta()
    q22, _, _ = L.load_qrels('2022秋标注.xlsx', meta, variants)
    q24, _, _ = L.load_qrels('2024秋标注.xlsx', meta, variants)
    q25, _, _ = L.load_qrels('2025秋标注.xlsx', meta, variants)
    dev = L.merge_qrels((q22, q24))
    con = sqlite3.connect(f'file:{L.DEFAULT_INDEX}?mode=ro', uri=True)
    tc = qv.TextCache()
    result = {'dev': evaluate(dev, con, tc), 'val': evaluate(q25, con, tc)}
    out = L.WORK / 'ltr_b_v2_final' / 'b0_comparison.json'
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
