#!/usr/bin/env python3
"""Train and evaluate a pointwise LTR Run B on the existing FTS5 index.

Run A and Run B share the same BM25 top-100 candidates. Run B reranks them
with a small pointwise logistic model fitted on 2022+2024 qrels; 2025 is
used only for validation.
"""

import argparse
import csv
import json
import math
import random
import re
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import jieba
from openpyxl import load_workbook

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path('~/search3_work')
BASE = PROJECT / 'search3/work3'
GAP = WORK / 'gap_classification.csv'
DEFAULT_INDEX = WORK / 'full_index_v2/full_index_544615_simhash.sqlite'
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(WORK / 'logs'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from crawler import urlnorm
import query_full_index_v2 as qv

jieba.setLogLevel(60)
DOMAIN_STOP = qv.DOMAIN_STOP
FEATURE_NAMES = ['bm25_z', 'title_cov', 'pr_z', 'url_depth_z', 'is_doc', 'body_log_z', 'b0_z']


def load_meta():
    meta = {}
    with GAP.open(encoding='utf-8', newline='') as fh:
        for row in csv.DictReader(fh):
            meta[row['canon']] = (row['class'], row.get('sha1') or '')
    variants = {}
    for canon in meta:
        try:
            parsed = urlsplit(canon)
        except ValueError:
            continue
        if parsed.scheme not in ('http', 'https'):
            continue
        values = [canon]
        other = 'https' if parsed.scheme == 'http' else 'http'
        values.append(urlunsplit((other, parsed.netloc, parsed.path, parsed.query, '')))
        if parsed.path.endswith('/') and len(parsed.path) > 1:
            path = parsed.path[:-1]
        else:
            path = parsed.path + '/'
        values.append(urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, '')))
        for value in values:
            variants.setdefault(value, canon)
    return meta, variants


def load_qrels(name, meta, variants):
    path = BASE / name
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    qi = header.index('query')
    ui = header.index('url')
    ri = header.index('rel')
    out = defaultdict(dict)
    raw = 0
    mapped = 0
    for row in rows:
        raw += 1
        rel = int(row[ri])
        url = str(row[ui] or '')
        canon = urlnorm.normalize(url)
        base = variants.get(canon)
        if not base:
            continue
        cls, sha1 = meta[base]
        if cls != 'A' or not sha1:
            continue
        mapped += 1
        query = str(row[qi])
        out[query][sha1] = max(out[query].get(sha1, -99), rel)
    wb.close()
    return out, raw, mapped


def merge_qrels(parts):
    out = {}
    for part in parts:
        for query, docs in part.items():
            target = out.setdefault(query, {})
            for sha1, rel in docs.items():
                target[sha1] = max(target.get(sha1, -99), rel)
    return out


def qrels_stats(qrels):
    pairs = sum(len(docs) for docs in qrels.values())
    positives = sum(sum(1 for rel in docs.values() if rel >= 2) for docs in qrels.values())
    return {
        'queries': len(qrels),
        'pairs': pairs,
        'positive_pairs': positives,
        'negative_pairs': pairs - positives,
    }


def zscore(values):
    if not values:
        return []
    mean = statistics.fmean(values)
    var = statistics.fmean((x - mean) ** 2 for x in values)
    std = math.sqrt(var)
    if std == 0:
        return [0.0 for _ in values]
    return [(x - mean) / std for x in values]


def title_tokens(title):
    return {t.strip() for t in jieba.cut(title or '') if t.strip()}


def is_document_url(url):
    try:
        path = urlsplit(url).path
    except ValueError:
        return 0.0
    last = path.rstrip('/').split('/')[-1].lower()
    if last.startswith('index.'):
        return 0.0
    ext = last.rsplit('.', 1)[-1] if '.' in last else ''
    return 1.0 if ext in {'htm', 'html', 'shtml', 'php', 'asp', 'aspx', 'jsp'} else 0.0


def url_depth(url):
    try:
        path = urlsplit(url).path
    except ValueError:
        return 0.0
    return float(min(20, len([p for p in path.split('/') if p])))


def candidate_features(rows, query_tokens):
    if not rows:
        return []
    qset = {t for t in query_tokens if t not in DOMAIN_STOP}
    if not qset:
        qset = set(query_tokens)
    bm25 = [-float(r[6] or 0.0) for r in rows]
    pr = [math.log1p(max(float(r[3] or 0.0), 0.0)) for r in rows]
    body = [math.log1p(max(float(r[4] or 0.0), 0.0)) for r in rows]
    depth = [url_depth(r[1]) for r in rows]
    bm25_z = zscore(bm25)
    pr_z = zscore(pr)
    body_z = zscore(body)
    depth_z = zscore(depth)
    max_pr = max(pr) if pr else 0.0
    b0_z = zscore([bm25[i] + 0.2 * (pr[i] / max_pr if max_pr else 0.0) for i in range(len(rows))])
    out = []
    for i, row in enumerate(rows):
        title_set = title_tokens(row[2])
        title_cov = len(qset & title_set) / max(1, len(qset))
        out.append([
            bm25_z[i],
            title_cov,
            pr_z[i],
            depth_z[i],
            is_document_url(row[1]),
            body_z[i],
            b0_z[i],
        ])
    return out


def collect_examples(qrels, con, title_weight, limit):
    features = []
    labels = []
    relevances = []
    queries = []
    counts = defaultdict(int)
    for query, qdocs in qrels.items():
        _, used, expr, _, _ = qv.build_query(con, query)
        rows = qv.search(con, expr, limit, title_weight, 1.0)
        feats = candidate_features(rows, used)
        for row, feat in zip(rows, feats):
            if row[0] not in qdocs:
                continue
            features.append(feat)
            labels.append(1 if qdocs[row[0]] >= 2 else 0)
            relevances.append(max(0, int(qdocs[row[0]])))
            queries.append(query)
            counts['positive'] += labels[-1]
            counts['negative'] += 1 - labels[-1]
    counts['examples'] = len(labels)
    counts['queries_with_examples'] = len(set(queries))
    return features, labels, relevances, queries, counts


def select_features(features, names):
    indexes = [FEATURE_NAMES.index(name) for name in names]
    return [[row[i] for i in indexes] for row in features]


def fit_scaler(features, feature_names):
    means = []
    stds = []
    for j in range(len(feature_names)):
        values = [row[j] for row in features]
        mean = statistics.fmean(values)
        std = math.sqrt(statistics.fmean((x - mean) ** 2 for x in values))
        means.append(mean)
        stds.append(std if std else 1.0)
    return {'mean': means, 'std': stds}


def scale(features, scaler, feature_names):
    return [[(row[j] - scaler['mean'][j]) / scaler['std'][j] for j in range(len(feature_names))]
            for row in features]


def sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-min(z, 50.0)))
    e = math.exp(max(z, -50.0))
    return e / (1.0 + e)


def fit_logistic(features, labels, l2=0.1, epochs=3000, lr=0.1):
    n = len(labels)
    positives = sum(labels)
    negatives = n - positives
    if not positives or not negatives:
        raise ValueError('training data needs both classes')
    # Equal total weight for positives and negatives; ranking is the target.
    pos_weight = n / (2.0 * positives)
    neg_weight = n / (2.0 * negatives)
    dim = len(features[0])
    weights = [0.0] * (dim + 1)
    for epoch in range(epochs):
        grad = [0.0] * (dim + 1)
        for row, label in zip(features, labels):
            z = weights[0] + sum(weights[j + 1] * row[j] for j in range(dim))
            err = (sigmoid(z) - label) * (pos_weight if label else neg_weight)
            grad[0] += err
            for j, value in enumerate(row):
                grad[j + 1] += err * value
        for j in range(1, dim + 1):
            grad[j] += l2 * weights[j]
        step = lr / n
        for j in range(dim + 1):
            weights[j] -= step * grad[j]
    return weights


def fit_ranknet(features, labels, queries, l2=0.5, epochs=2000, lr=0.05):
    """Pairwise RankNet over labeled documents from the same query."""
    groups = defaultdict(list)
    for i, query in enumerate(queries):
        groups[query].append(i)
    pairs = []
    for indexes in groups.values():
        for a in range(len(indexes)):
            for b in range(a + 1, len(indexes)):
                i, j = indexes[a], indexes[b]
                if labels[i] == labels[j]:
                    continue
                # Target +1 means document i should outrank document j.
                target = 1.0 if labels[i] > labels[j] else -1.0
                pairs.append((i, j, target))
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
            # d softplus(-target * diff) / d diff
            coeff = -target * sigmoid(-target * diff)
            for k in range(dim):
                grad[k + 1] += coeff * (xi[k] - xj[k])
        for k in range(1, dim + 1):
            grad[k] += l2 * weights[k]
        step = lr / len(pairs)
        for k in range(dim + 1):
            weights[k] -= step * grad[k]
    return weights


def solve_linear(matrix, vector):
    n = len(vector)
    a = [list(matrix[i]) + [vector[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(a[row][col]))
        if abs(a[pivot][col]) < 1e-12:
            continue
        a[col], a[pivot] = a[pivot], a[col]
        div = a[col][col]
        a[col] = [x / div for x in a[col]]
        for row in range(n):
            if row == col:
                continue
            factor = a[row][col]
            if factor:
                a[row] = [a[row][k] - factor * a[col][k] for k in range(n + 1)]
    return [a[i][n] for i in range(n)]


def fit_ridge(features, targets, l2=1.0):
    dim = len(features[0])
    n = len(features)
    # Design matrix has an unregularized intercept.
    design = [[1.0] + list(row) for row in features]
    xtx = [[0.0] * (dim + 1) for _ in range(dim + 1)]
    xty = [0.0] * (dim + 1)
    for row, target in zip(design, targets):
        for i in range(dim + 1):
            xty[i] += row[i] * target
            for j in range(dim + 1):
                xtx[i][j] += row[i] * row[j]
    for i in range(1, dim + 1):
        xtx[i][i] += l2 * n
    return solve_linear(xtx, xty)


def score_features(features, weights):
    out = []
    for row in features:
        out.append(weights[0] + sum(weights[j + 1] * row[j] for j in range(len(row))))
    return out


def dedupe_scored(rows, scores, text_cache, threshold=10, jac_threshold=0.8):
    if not rows:
        return [], {'raw': 0, 'dedup': 0, 'near_pairs': 0, 'checked_pairs': 0}
    parent = list(range(len(rows)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    checked = 0
    near = 0
    mask = (1 << 64) - 1
    for i, left in enumerate(rows):
        hleft = int(left[5] or 0) & mask
        for j in range(i + 1, len(rows)):
            right = rows[j]
            hright = int(right[5] or 0) & mask
            if (hleft ^ hright).bit_count() > threshold:
                continue
            checked += 1
            if qv.jaccard(text_cache.text(left[0]), text_cache.text(right[0])) >= jac_threshold:
                union(i, j)
                near += 1
    groups = defaultdict(list)
    for i in range(len(rows)):
        groups[find(i)].append(i)
    selected = []
    for indexes in groups.values():
        # In a duplicate group keep the document with the best rerank score.
        best = max(indexes, key=lambda i: (scores[i], rows[i][1]))
        selected.append(best)
    selected.sort(key=lambda i: scores[i], reverse=True)
    return [rows[i] for i in selected], {
        'raw': len(rows),
        'dedup': len(selected),
        'near_pairs': near,
        'checked_pairs': checked,
    }


def rank_query(con, query, model, scaler, text_cache, title_weight, limit, jac_threshold, feature_names):
    def rank_rows(rows, used):
        feats = select_features(candidate_features(rows, used), feature_names)
        a_scores = [-float(r[6] or 0.0) for r in rows]
        b_scores = score_features(scale(feats, scaler, feature_names), model)
        a_rows, a_stats = dedupe_scored(rows, a_scores, text_cache, 10, jac_threshold)
        b_rows, b_stats = dedupe_scored(rows, b_scores, text_cache, 10, jac_threshold)
        return (qv.clean_top(a_rows, text_cache, jac_threshold, 10),
                qv.clean_top(b_rows, text_cache, jac_threshold, 10), a_stats, b_stats)

    _, used, expr, _, _ = qv.build_query(con, query)
    rows = qv.search(con, expr, limit, title_weight, 1.0)
    a_top, b_top, a_stats, b_stats = rank_rows(rows, used)
    if len(a_top) < 10 or len(b_top) < 10:
        _, used_or, expr_or, _, _ = qv.build_or_query(con, query)
        rows_or = qv.search(con, expr_or, limit, title_weight, 1.0)
        a_or, b_or, a_stats_or, b_stats_or = rank_rows(rows_or, used_or)
        if len(a_or) > len(a_top):
            a_top, a_stats = a_or, a_stats_or
        if len(b_or) > len(b_top):
            b_top, b_stats = b_or, b_stats_or
    return a_top, b_top, a_stats, b_stats


def ndcg10(rows, qrels, k=10):
    gains = {sha1: 2 ** rel - 1 for sha1, rel in qrels.items() if rel > 0}
    if not gains:
        return None
    dcg = sum(gains.get(row[0], 0) / math.log2(i + 1) for i, row in enumerate(rows[:k], 1))
    ideal = sorted(gains.values(), reverse=True)[:k]
    denom = sum(gain / math.log2(i + 1) for i, gain in enumerate(ideal, 1))
    return dcg / denom if denom else None


def percentile(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, max(0, int(round((p / 100.0) * (len(values) - 1)))))]


def paired_bootstrap(deltas, rounds=5000, seed=42):
    rng = random.Random(seed)
    n = len(deltas)
    if not n:
        return {}
    samples = []
    for _ in range(rounds):
        samples.append(statistics.fmean(deltas[rng.randrange(n)] for _ in range(n)))
    low = percentile(samples, 2.5)
    high = percentile(samples, 97.5)
    left = sum(1 for x in samples if x <= 0)
    right = sum(1 for x in samples if x >= 0)
    p = min(1.0, (2.0 * min(left, right) + 1.0) / (rounds + 1.0))
    return {
        'mean_delta': statistics.fmean(deltas),
        'ci95': [low, high],
        'p_two_sided': p,
        'rounds': rounds,
        'queried': n,
    }


def evaluate(qrels, con, model, scaler, text_cache, title_weight, limit, jac_threshold, feature_names, blend=0.0):
    a_values = []
    b_values = []
    deltas = []
    overlaps = []
    identical = 0
    ordered = 0
    details = []
    for query, qdocs in qrels.items():
        a_top, b_top, _, _ = rank_query(con, query, model, scaler, text_cache, title_weight, limit, jac_threshold, feature_names)
        if blend:
            # Conservative calibration: keep a fraction of the BM25 ordering.
            _, used, expr, _, _ = qv.build_query(con, query)
            rows = qv.search(con, expr, limit, title_weight, 1.0)
            feats = select_features(candidate_features(rows, used), feature_names)
            base_name = 'b0_z' if 'b0_z' in feature_names else 'bm25_z'
            base_index = feature_names.index(base_name)
            bm25_z = [r[base_index] for r in feats]
            model_z = score_features(scale(feats, scaler, feature_names), model)
            mixed = [(1.0 - blend) * bm25_z[i] + blend * model_z[i] for i in range(len(rows))]
            b_rows, _ = dedupe_scored(rows, mixed, text_cache, 10, jac_threshold)
            b_top = qv.clean_top(b_rows, text_cache, jac_threshold, 10)
        av = ndcg10(a_top, qdocs)
        bv = ndcg10(b_top, qdocs)
        if av is None or bv is None:
            continue
        a_values.append(av)
        b_values.append(bv)
        deltas.append(bv - av)
        a_urls = [r[1] for r in a_top]
        b_urls = [r[1] for r in b_top]
        overlap = len(set(a_urls) & set(b_urls)) / max(1, len(a_urls))
        overlaps.append(overlap)
        identical += set(a_urls) == set(b_urls)
        ordered += a_urls == b_urls
        details.append({'query': query, 'A': av, 'B': bv, 'delta': bv - av, 'overlap': overlap})
    return {
        'nq': len(a_values),
        'A': statistics.fmean(a_values) if a_values else None,
        'B': statistics.fmean(b_values) if b_values else None,
        'delta': statistics.fmean(deltas) if deltas else None,
        'bootstrap': paired_bootstrap(deltas) if deltas else {},
        'overlap_mean': statistics.fmean(overlaps) if overlaps else None,
        'identical_sets': identical,
        'identical_order': ordered,
        'details': details,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--index', default=str(DEFAULT_INDEX))
    ap.add_argument('--out', default=str(WORK / 'ltr_b_v2'))
    ap.add_argument('--title-weight', type=float, default=3.0)
    ap.add_argument('--limit', type=int, default=100)
    ap.add_argument('--l2', type=float, default=0.1)
    ap.add_argument('--epochs', type=int, default=3000)
    ap.add_argument('--objective', choices=['pointwise', 'ranknet', 'ridge'], default='pointwise')
    ap.add_argument('--target', choices=['binary', 'rel', 'gain'], default='binary')
    ap.add_argument('--features', default=','.join(FEATURE_NAMES))
    ap.add_argument('--blend', type=float, default=0.0)
    ap.add_argument('--include-2023', action='store_true')
    ap.add_argument('--bootstrap', type=int, default=5000)
    args = ap.parse_args()
    feature_names = [name.strip() for name in args.features.split(',') if name.strip()]
    unknown = [name for name in feature_names if name not in FEATURE_NAMES]
    if unknown:
        raise SystemExit(f'unknown features: {unknown}')
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    meta, variants = load_meta()
    q22, r22, m22 = load_qrels('2022秋标注.xlsx', meta, variants)
    q23, r23, m23 = load_qrels('2023秋标注.xlsx', meta, variants)
    q24, r24, m24 = load_qrels('2024秋标注.xlsx', meta, variants)
    q25, r25, m25 = load_qrels('2025秋标注.xlsx', meta, variants)
    dev = merge_qrels((q22, q24))
    train_qrels = merge_qrels((q22, q23, q24)) if args.include_2023 else dev
    val = q25
    con = sqlite3.connect(f'file:{args.index}?mode=ro', uri=True)
    features, labels, relevances, train_queries, train_counts = collect_examples(
        train_qrels, con, args.title_weight, args.limit)
    if not features:
        raise SystemExit('no training examples')
    features = select_features(features, feature_names)
    scaler = fit_scaler(features, feature_names)
    scaled = scale(features, scaler, feature_names)
    if args.objective == 'pointwise':
        weights = fit_logistic(scaled, labels, l2=args.l2, epochs=args.epochs)
    elif args.objective == 'ranknet':
        weights = fit_ranknet(scaled, labels, train_queries, l2=args.l2, epochs=args.epochs)
    else:
        if args.target == 'binary':
            targets = labels
        elif args.target == 'rel':
            targets = relevances
        else:
            targets = [2 ** value - 1 for value in relevances]
        weights = fit_ridge(scaled, targets, l2=args.l2)
    tc = qv.TextCache()
    dev_eval = evaluate(dev, con, weights, scaler, tc, args.title_weight, args.limit, 0.8, feature_names, args.blend)
    val_eval = evaluate(val, con, weights, scaler, tc, args.title_weight, args.limit, 0.8, feature_names, args.blend)
    result = {
        'index': args.index,
        'title_weight': args.title_weight,
        'objective': args.objective,
        'target': args.target,
        'limit': args.limit,
        'feature_names': feature_names,
        'blend': args.blend,
        'scaler': scaler,
        'weights': weights,
        'training': train_counts,
        'qrels': {
            '2022_raw_mapped': [r22, m22],
            '2023_raw_mapped': [r23, m23],
            '2024_raw_mapped': [r24, m24],
            '2025_raw_mapped': [r25, m25],
            'dev': qrels_stats(dev),
            'train_qrels': qrels_stats(train_qrels),
            'val': qrels_stats(val),
        },
        'dev': dev_eval,
        'val': val_eval,
    }
    (out / 'ltr_b_v2_result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = [
        '# LTR Run B v2',
        '',
        f'- index: `{args.index}`',
        f'- retrieval: BM25 title={args.title_weight}/body=1，top-{args.limit}',
        f'- train: {train_counts}',
        f'- weights: ' + ', '.join(f'{n}={w:.4f}' for n, w in zip(['intercept'] + feature_names, weights)),
        f"- dev: A={dev_eval['A']:.6f}, B={dev_eval['B']:.6f}, delta={dev_eval['delta']:+.6f}, overlap={dev_eval['overlap_mean']*100:.2f}%",
        f"- val: A={val_eval['A']:.6f}, B={val_eval['B']:.6f}, delta={val_eval['delta']:+.6f}, overlap={val_eval['overlap_mean']*100:.2f}%",
        f"- val bootstrap: p={val_eval['bootstrap']['p_two_sided']:.4f}, CI={val_eval['bootstrap']['ci95']}",
        f"- val identical sets={val_eval['identical_sets']}/{val_eval['nq']}, order={val_eval['identical_order']}/{val_eval['nq']}",
    ]
    (out / 'ltr_b_v2_summary.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
    print('\n'.join(summary))


if __name__ == '__main__':
    main()
