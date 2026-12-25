#!/usr/bin/env python3
"""Evaluate delivered A/B0 configs with nDCG@10 and MAP@10 on dev/2025."""

import json
import sqlite3
import statistics
import sys
from pathlib import Path

sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/工具')

import eval_b0_linear as E
import ltr_b_v2 as L
import query_full_index_v2 as qv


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


def evaluate(qrels, con, tc):
    out = {'A': [], 'B0': [], 'A_map': [], 'B0_map': []}
    deltas = {'ndcg': [], 'map': []}
    for query, qdocs in qrels.items():
        a_top, b_top = E.rank(con, query, tc, 3.0, 100)
        av = L.ndcg10(a_top, qdocs)
        bv = L.ndcg10(b_top, qdocs)
        am = ap10(a_top, qdocs)
        bm = ap10(b_top, qdocs)
        if None in (av, bv, am, bm):
            continue
        out['A'].append(av)
        out['B0'].append(bv)
        out['A_map'].append(am)
        out['B0_map'].append(bm)
        deltas['ndcg'].append(bv - av)
        deltas['map'].append(bm - am)
    return {
        'nq': len(out['A']),
        'ndcg10': {'A': statistics.fmean(out['A']), 'B0': statistics.fmean(out['B0']),
                   'delta': statistics.fmean(deltas['ndcg']),
                   'bootstrap': L.paired_bootstrap(deltas['ndcg'], rounds=10000)},
        'map10': {'A': statistics.fmean(out['A_map']), 'B0': statistics.fmean(out['B0_map']),
                  'delta': statistics.fmean(deltas['map']),
                  'bootstrap': L.paired_bootstrap(deltas['map'], rounds=10000)},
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
    out = L.WORK / 'ltr_b_v3_final' / 'eval_map_v3_result.json'
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
