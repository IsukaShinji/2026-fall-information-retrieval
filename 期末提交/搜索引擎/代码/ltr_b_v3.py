#!/usr/bin/env python3
"""Run B v3 experiment: depth-200 candidates, pairwise RankNet, body coverage.

Read-only against the existing FTS5 index.  Run A and Run B share the same
BM25 candidate pool; Run B reranks it with a pairwise model fitted on
2022+2024 qrels.  2025 is validation only.
"""

import argparse
import json
import math
import random
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/工具')

import ltr_b_v2 as L
import query_full_index_v2 as qv

FEATURES = [
    'bm25_z',
    'title_cov',
    'body_cov',
    'pr_z',
    'url_depth_z',
    'is_doc',
    'body_log_z',
]


def query_terms(used):
    terms = {t for t in used if t not in qv.DOMAIN_STOP}
    return terms or set(used)


def body_coverage(text, terms):
    if not terms:
        return 0.0
    return sum(1 for term in terms if term in text) / len(terms)


def features_for_rows(rows, used, tc):
    if not rows:
        return []
    terms = query_terms(used)
    bm25 = [-float(r[6] or 0.0) for r in rows]
    pr = [math.log1p(max(float(r[3] or 0.0), 0.0)) for r in rows]
    body = [math.log1p(max(float(r[4] or 0.0), 0.0)) for r in rows]
    depth = [L.url_depth(r[1]) for r in rows]
    bm25_z = L.zscore(bm25)
    pr_z = L.zscore(pr)
    body_z = L.zscore(body)
    depth_z = L.zscore(depth)
    out = []
    for i, row in enumerate(rows):
        title_set = L.title_tokens(row[2])
        text = tc.text(row[0])
        out.append([
            bm25_z[i],
            len(terms & title_set) / max(1, len(terms)),
            body_coverage(text, terms),
            pr_z[i],
            depth_z[i],
            L.is_document_url(row[1]),
            body_z[i],
        ])
    return out


def search_rows(con, query, limit, title_weight):
    _, used, expr, _, _ = qv.build_query(con, query)
    rows = qv.search(con, expr, limit, title_weight, 1.0)
    return rows, used


def fallback_rows(con, query, limit, title_weight):
    _, used, expr, _, _ = qv.build_or_query(con, query)
    return qv.search(con, expr, limit, title_weight, 1.0), used


def collect_training(qrels, con, tc, limit, title_weight):
    features = []
    relevances = []
    queries = []
    counts = defaultdict(int)
    for query, qdocs in qrels.items():
        rows, used = search_rows(con, query, limit, title_weight)
        if len(rows) < 10:
            alt, alt_used = fallback_rows(con, query, limit, title_weight)
            if len(alt) > len(rows):
                rows, used = alt, alt_used
        feats = features_for_rows(rows, used, tc)
        for row, feat in zip(rows, feats):
            if row[0] not in qdocs:
                continue
            rel = max(0, int(qdocs[row[0]]))
            features.append(feat)
            relevances.append(rel)
            queries.append(query)
            counts['positive'] += rel >= 2
            counts['negative'] += rel < 2
    counts['examples'] = len(features)
    counts['queries_with_examples'] = len(set(queries))
    counts['relevant_examples'] = sum(r > 0 for r in relevances)
    return features, relevances, queries, counts


def fit_ranknet(features, relevances, queries, l2=0.5, epochs=1500, lr=0.05):
    groups = defaultdict(list)
    for i, query in enumerate(queries):
        groups[query].append(i)
    pairs = []
    for indexes in groups.values():
        for a in range(len(indexes)):
            for b in range(a + 1, len(indexes)):
                i, j = indexes[a], indexes[b]
                if relevances[i] == relevances[j]:
                    continue
                pairs.append((i, j, 1.0 if relevances[i] > relevances[j] else -1.0))
    if not pairs:
        raise ValueError('no pairwise training examples')
    dim = len(features[0])
    weights = [0.0] * (dim + 1)
    for epoch in range(epochs):
        grad = [0.0] * (dim + 1)
        for i, j, target in pairs:
            xi, xj = features[i], features[j]
            diff = (weights[0] + sum(weights[k + 1] * xi[k] for k in range(dim)) -
                    (weights[0] + sum(weights[k + 1] * xj[k] for k in range(dim))))
            coeff = -target * L.sigmoid(-target * diff)
            for k in range(dim):
                grad[k + 1] += coeff * (xi[k] - xj[k])
        for k in range(1, dim + 1):
            grad[k] += l2 * weights[k]
        step = lr / len(pairs)
        for k in range(dim + 1):
            weights[k] -= step * grad[k]
    return weights, len(pairs)


def rank_all(con, query, model, scaler, tc, limit, title_weight, jac_threshold):
    def rank_rows(current_rows, current_used):
        feats = features_for_rows(current_rows, current_used, tc)
        a_scores = [-float(r[6] or 0.0) for r in current_rows]
        b0_rows = qv.with_final(current_rows, 0.2)
        b0_scores = [-float(r[7] or 0.0) for r in b0_rows]
        b_scores = L.score_features(L.scale(feats, scaler, FEATURES), model)
        a_top = qv.clean_top(
            L.dedupe_scored(current_rows, a_scores, tc, 10, jac_threshold)[0],
            tc, jac_threshold, 10)
        b0_top = qv.clean_top(
            L.dedupe_scored(current_rows, b0_scores, tc, 10, jac_threshold)[0],
            tc, jac_threshold, 10)
        b_top = qv.clean_top(
            L.dedupe_scored(current_rows, b_scores, tc, 10, jac_threshold)[0],
            tc, jac_threshold, 10)
        return a_top, b0_top, b_top

    rows, used = search_rows(con, query, limit, title_weight)
    best = rank_rows(rows, used)
    if any(len(top) < 10 for top in best):
        alt, alt_used = fallback_rows(con, query, limit, title_weight)
        alt_best = rank_rows(alt, alt_used)
        best = tuple(
            alt_top if len(alt_top) > len(current_top) else current_top
            for alt_top, current_top in zip(alt_best, best))
    return best


def overlap(a_rows, b_rows):
    au = [r[1] for r in a_rows]
    bu = [r[1] for r in b_rows]
    return len(set(au) & set(bu)) / max(1, len(au))


def evaluate(qrels, con, model, scaler, tc, limit, title_weight, jac_threshold):
    values = {'A': [], 'B0': [], 'LTR': []}
    deltas = {'LTR-B0': [], 'LTR-A': [], 'B0-A': []}
    overlaps = {'A-B0': [], 'A-LTR': [], 'B0-LTR': []}
    details = []
    for query, qdocs in qrels.items():
        a_top, b0_top, b_top = rank_all(
            con, query, model, scaler, tc, limit, title_weight, jac_threshold)
        av = L.ndcg10(a_top, qdocs)
        b0v = L.ndcg10(b0_top, qdocs)
        bv = L.ndcg10(b_top, qdocs)
        if av is None or b0v is None or bv is None:
            continue
        values['A'].append(av)
        values['B0'].append(b0v)
        values['LTR'].append(bv)
        deltas['LTR-B0'].append(bv - b0v)
        deltas['LTR-A'].append(bv - av)
        deltas['B0-A'].append(b0v - av)
        overlaps['A-B0'].append(overlap(a_top, b0_top))
        overlaps['A-LTR'].append(overlap(a_top, b_top))
        overlaps['B0-LTR'].append(overlap(b0_top, b_top))
        details.append({
            'query': query,
            'A': av,
            'B0': b0v,
            'LTR': bv,
            'LTR-B0': bv - b0v,
            'LTR-A': bv - av,
            'A-LTR': overlap(a_top, b_top),
            'A-B0': overlap(a_top, b0_top),
        })
    return {
        'nq': len(values['A']),
        'means': {key: statistics.fmean(val) for key, val in values.items()},
        'deltas': {
            key: {
                'mean': statistics.fmean(val),
                'bootstrap': L.paired_bootstrap(val, rounds=10000),
            }
            for key, val in deltas.items()
        },
        'overlaps': {key: statistics.fmean(val) for key, val in overlaps.items()},
        'identical': {
            'A-B0': sum(abs(x - 1.0) < 1e-12 for x in overlaps['A-B0']),
            'A-LTR': sum(abs(x - 1.0) < 1e-12 for x in overlaps['A-LTR']),
            'B0-LTR': sum(abs(x - 1.0) < 1e-12 for x in overlaps['B0-LTR']),
        },
        'details': details,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--index', default=str(L.DEFAULT_INDEX))
    ap.add_argument('--out', default='~/search3_work/ltr_b_v3_final')
    ap.add_argument('--limit', type=int, default=200)
    ap.add_argument('--title-weight', type=float, default=3.0)
    ap.add_argument('--epochs', type=int, default=1500)
    ap.add_argument('--l2', type=float, default=0.5)
    ap.add_argument('--max-dev-queries', type=int, default=0)
    ap.add_argument('--max-val-queries', type=int, default=0)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    meta, variants = L.load_meta()
    q22, _, _ = L.load_qrels('2022秋标注.xlsx', meta, variants)
    q24, _, _ = L.load_qrels('2024秋标注.xlsx', meta, variants)
    q25, _, _ = L.load_qrels('2025秋标注.xlsx', meta, variants)
    dev = L.merge_qrels((q22, q24))
    if args.max_dev_queries:
        dev = dict(list(dev.items())[:args.max_dev_queries])
    if args.max_val_queries:
        q25 = dict(list(q25.items())[:args.max_val_queries])
    con = sqlite3.connect(f'file:{args.index}?mode=ro', uri=True)
    tc = qv.TextCache()
    print(f'collecting training examples: {len(dev)} dev queries, depth={args.limit}', flush=True)
    features, relevances, train_queries, counts = collect_training(
        dev, con, tc, args.limit, args.title_weight)
    if not features:
        raise SystemExit('no training examples')
    print(f'training examples: {counts}', flush=True)
    scaler = L.fit_scaler(features, FEATURES)
    scaled = L.scale(features, scaler, FEATURES)
    print(f'fitting pairwise RankNet: {len(scaled)} examples', flush=True)
    weights, pair_count = fit_ranknet(
        scaled, relevances, train_queries, l2=args.l2, epochs=args.epochs)
    print(f'pairwise examples: {pair_count}', flush=True)
    print('evaluating dev and 2025...', flush=True)
    dev_eval = evaluate(dev, con, weights, scaler, tc, args.limit, args.title_weight, 0.8)
    val_eval = evaluate(q25, con, weights, scaler, tc, args.limit, args.title_weight, 0.8)
    result = {
        'index': args.index,
        'title_weight': args.title_weight,
        'limit': args.limit,
        'objective': 'ranknet',
        'feature_names': FEATURES,
        'scaler': scaler,
        'weights': weights,
        'training': counts,
        'pairwise_examples': pair_count,
        'dev': dev_eval,
        'val': val_eval,
    }
    (out / 'ltr_b_v3_result.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = [
        '# LTR Run B v3',
        '',
        f'- index: `{args.index}`',
        f'- retrieval: BM25 title={args.title_weight}/body=1, top-{args.limit}',
        f'- train: {counts}; pairwise={pair_count}',
        '- features: ' + ', '.join(FEATURES),
        '- weights: ' + ', '.join(f'{n}={w:.4f}' for n, w in zip(['intercept'] + FEATURES, weights)),
        f"- dev: A={dev_eval['means']['A']:.6f}, B0={dev_eval['means']['B0']:.6f}, LTR={dev_eval['means']['LTR']:.6f}",
        f"- dev LTR-B0: delta={dev_eval['deltas']['LTR-B0']['mean']:+.6f}, p={dev_eval['deltas']['LTR-B0']['bootstrap']['p_two_sided']:.4f}, overlap={dev_eval['overlaps']['A-LTR']*100:.2f}%",
        f"- val: A={val_eval['means']['A']:.6f}, B0={val_eval['means']['B0']:.6f}, LTR={val_eval['means']['LTR']:.6f}",
        f"- val LTR-B0: delta={val_eval['deltas']['LTR-B0']['mean']:+.6f}, p={val_eval['deltas']['LTR-B0']['bootstrap']['p_two_sided']:.4f}, overlap={val_eval['overlaps']['A-LTR']*100:.2f}%",
        f"- val LTR-A: delta={val_eval['deltas']['LTR-A']['mean']:+.6f}, p={val_eval['deltas']['LTR-A']['bootstrap']['p_two_sided']:.4f}",
    ]
    (out / 'ltr_b_v3_summary.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
    print('\n'.join(summary), flush=True)


if __name__ == '__main__':
    main()
