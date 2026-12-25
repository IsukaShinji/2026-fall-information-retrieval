#!/usr/bin/env python3
"""Evaluate the single run2 variant: AND threshold 10 -> 30."""

import argparse
import csv
import json
import os
import sqlite3
import statistics
import sys
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path('~/search3_work')
sys.path.insert(0, str(PROJECT / '工具/search3'))
sys.path.insert(0, str(PROJECT))

import eval_b0_linear as E
import ltr_b_v2 as L
import query_full_index_v2 as qv

REFERENCE = WORK / 'ltr_b_v3_final' / 'eval_map_v3_result.json'
TITLE_WEIGHT = 3.0
LIMIT = 100


def atomic_text(path, text):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def atomic_json(path, value):
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + '\n')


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


def rank_pair(con, query, text_cache, and_min):
    _, _, expr, mode, hits = qv.build_query(con, query, and_min=and_min)
    rows = qv.search(con, expr, LIMIT, TITLE_WEIGHT, 1.0)
    a_top, b_top = E.rank_rows(rows, text_cache)
    if len(a_top) < 10 or len(b_top) < 10:
        _, _, expr_or, _, _ = qv.build_or_query(con, query)
        rows_or = qv.search(con, expr_or, LIMIT, TITLE_WEIGHT, 1.0)
        a_or, b_or = E.rank_rows(rows_or, text_cache)
        if len(a_or) > len(a_top):
            a_top = a_or
        if len(b_or) > len(b_top):
            b_top = b_or
    return a_top, b_top, mode, hits


def summarize(values):
    return {
        'nq': len(values),
        'mean': statistics.fmean(values) if values else None,
        'bootstrap': L.paired_bootstrap(values, rounds=10000) if values else {},
    }


def evaluate(split, qrels, con, text_cache):
    per_query = []
    for query, qdocs in qrels.items():
        a10, b0, mode10, hits10 = rank_pair(con, query, text_cache, 10)
        a30, b30, mode30, hits30 = rank_pair(con, query, text_cache, 30)
        values = {
            'ndcg_a10': L.ndcg10(a10, qdocs),
            'ndcg_b0': L.ndcg10(b0, qdocs),
            'ndcg_a30': L.ndcg10(a30, qdocs),
            'ndcg_b30': L.ndcg10(b30, qdocs),
            'map_a10': ap10(a10, qdocs),
            'map_b0': ap10(b0, qdocs),
            'map_a30': ap10(a30, qdocs),
            'map_b30': ap10(b30, qdocs),
        }
        if any(value is None for value in values.values()):
            continue
        row = {
            'split': split,
            'query': query,
            'mode10': mode10,
            'mode30': mode30,
            'hits10': hits10,
            'hits30': hits30,
            **values,
            'ndcg_b30_minus_b0': values['ndcg_b30'] - values['ndcg_b0'],
            'ndcg_b30_minus_a10': values['ndcg_b30'] - values['ndcg_a10'],
            'map_b30_minus_b0': values['map_b30'] - values['map_b0'],
            'map_b30_minus_a10': values['map_b30'] - values['map_a10'],
        }
        per_query.append(row)

    def series(key):
        return [row[key] for row in per_query]

    summary = {
        'nq': len(per_query),
        'and10': sum(row['mode10'] == 'AND' for row in per_query),
        'or10': sum(row['mode10'] == 'OR' for row in per_query),
        'and30': sum(row['mode30'] == 'AND' for row in per_query),
        'or30': sum(row['mode30'] == 'OR' for row in per_query),
        'ndcg10': {
            name: statistics.fmean(series(name)) if per_query else None
            for name in ('ndcg_a10', 'ndcg_b0', 'ndcg_a30', 'ndcg_b30')
        },
        'map10': {
            name: statistics.fmean(series(name)) if per_query else None
            for name in ('map_a10', 'map_b0', 'map_a30', 'map_b30')
        },
        'deltas': {
            'b30_minus_b0_ndcg': summarize(series('ndcg_b30_minus_b0')),
            'b30_minus_a10_ndcg': summarize(series('ndcg_b30_minus_a10')),
            'b30_minus_b0_map': summarize(series('map_b30_minus_b0')),
            'b30_minus_a10_map': summarize(series('map_b30_minus_a10')),
        },
        'b30_vs_b0': {
            'better_ndcg': sum(row['ndcg_b30_minus_b0'] > 1e-15 for row in per_query),
            'worse_ndcg': sum(row['ndcg_b30_minus_b0'] < -1e-15 for row in per_query),
            'tied_ndcg': sum(abs(row['ndcg_b30_minus_b0']) <= 1e-15 for row in per_query),
        },
    }
    summary['or_pct10'] = round(100 * summary['or10'] / summary['nq'], 2) if summary['nq'] else 0.0
    summary['or_pct30'] = round(100 * summary['or30'] / summary['nq'], 2) if summary['nq'] else 0.0
    return summary, per_query


def baseline_check(result):
    if not REFERENCE.exists():
        return {'ok': None, 'reason': f'missing reference: {REFERENCE}'}
    ref = json.loads(REFERENCE.read_text(encoding='utf-8'))
    checks = []
    for split in ('dev', 'val'):
        for metric in ('ndcg10', 'map10'):
            prefix = 'ndcg' if metric == 'ndcg10' else 'map'
            actuals = {
                'A': result[split][metric][f'{prefix}_a10'],
                'B0': result[split][metric][f'{prefix}_b0'],
                'delta': result[split][metric][f'{prefix}_b0'] - result[split][metric][f'{prefix}_a10'],
            }
            for name, key in (('A', 'A'), ('B0', 'B0'), ('delta', 'delta')):
                actual = actuals[name]
                expected = ref[split][metric][key]
                checks.append({
                    'split': split,
                    'metric': metric,
                    'field': name,
                    'actual': actual,
                    'expected': expected,
                    'abs_error': abs(actual - expected),
                })
    return {
        'ok': all(check['abs_error'] <= 1e-9 for check in checks),
        'max_abs_error': max(check['abs_error'] for check in checks),
        'checks': checks,
    }


def make_markdown(result):
    lines = [
        '# Run2 variant: AND threshold 30（2026-11-24）',
        '',
        '单一机制：`build_query` 的 AND 命中阈值 `10 -> 30`；title 权重、PageRank alpha、去重参数均未变。',
        '',
        '| split | nq | OR% @10 | OR% @30 | nDCG A10 | nDCG B0 | nDCG B30 | B30-B0 | B30-A10 |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
    ]
    for split in ('dev', 'val'):
        s = result[split]
        lines.append(
            f"| {split} | {s['nq']} | {s['or_pct10']}% | {s['or_pct30']}% | "
            f"{s['ndcg10']['ndcg_a10']:.6f} | {s['ndcg10']['ndcg_b0']:.6f} | "
            f"{s['ndcg10']['ndcg_b30']:.6f} | {s['deltas']['b30_minus_b0_ndcg']['mean']:+.6f} | "
            f"{s['deltas']['b30_minus_a10_ndcg']['mean']:+.6f} |"
        )
    baseline = result['baseline_check']
    baseline_text = (
        f"all_ok={baseline.get('ok')}，最大绝对误差 `{baseline['max_abs_error']:.3e}`"
        if 'max_abs_error' in baseline else baseline.get('reason', 'not checked')
    )
    lines += [
        '',
        '## 显著性（B30 - B0，paired bootstrap 10,000）',
        '',
        '| split | metric | delta | 95% CI | p |',
        '| --- | --- | ---: | --- | ---: |',
    ]
    for split in ('dev', 'val'):
        for _, metric in (('ndcg', 'ndcg'), ('map', 'map')):
            d = result[split]['deltas'][f'b30_minus_b0_{metric}']
            b = d['bootstrap']
            lines.append(
                f"| {split} | {metric} | {d['mean']:+.6f} | "
                f"[{b['ci95'][0]:+.6f}, {b['ci95'][1]:+.6f}] | {b['p_two_sided']:.4f} |"
            )
    gate = result['gate']
    lines += [
        '',
        '## 门',
        '',
        f"- dev ΔnDCG(B30-B0) = {gate['dev_delta']:+.6f}，`> 0`：{gate['dev_pass']}",
        f"- val ΔnDCG(B30-B0) = {gate['val_delta']:+.6f}，`>= -0.01`：{gate['val_pass']}",
        f"- 结论：**{'采用 B30 作为新 run2' if gate['adopt'] else '回退 B0'}**",
        '',
        '## 基线复现',
        '',
        f"- 与 `eval_map_v3_result.json` 的 A/B0/delta 对比：{baseline_text}。",
    ]
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--outdir', default=str(Path(__file__).resolve().parent))
    parser.add_argument('--limit', type=int, default=0)
    args = parser.parse_args()
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    meta, variants = L.load_meta()
    q22, _, _ = L.load_qrels('2022秋标注.xlsx', meta, variants)
    q24, _, _ = L.load_qrels('2024秋标注.xlsx', meta, variants)
    q25, _, _ = L.load_qrels('2025秋标注.xlsx', meta, variants)
    dev = L.merge_qrels((q22, q24))
    dev = {query: docs for query, docs in dev.items() if any(rel > 0 for rel in docs.values())}
    val = {query: docs for query, docs in q25.items() if any(rel > 0 for rel in docs.values())}
    if args.limit:
        dev = dict(list(dev.items())[:args.limit])
        val = dict(list(val.items())[:args.limit])

    con = sqlite3.connect(f'file:{L.DEFAULT_INDEX}?mode=ro', uri=True)
    text_cache = qv.TextCache()
    result = {}
    all_rows = []
    for split, qrels in (('dev', dev), ('val', val)):
        summary, rows = evaluate(split, qrels, con, text_cache)
        result[split] = summary
        all_rows.extend(rows)
    con.close()

    dev_delta = result['dev']['deltas']['b30_minus_b0_ndcg']['mean']
    val_delta = result['val']['deltas']['b30_minus_b0_ndcg']['mean']
    gate = {
        'dev_delta': dev_delta,
        'dev_pass': dev_delta > 0,
        'val_delta': val_delta,
        'val_pass': val_delta >= -0.01,
        'adopt': dev_delta > 0 and val_delta >= -0.01,
    }
    result['gate'] = gate
    result['baseline_check'] = baseline_check(result) if not args.limit else {'ok': None, 'reason': 'limit run'}
    result['config'] = {
        'mechanism': 'AND threshold 10 -> 30',
        'baseline_and_min': 10,
        'variant_and_min': 30,
        'title_weight': TITLE_WEIGHT,
        'pagerank_alpha': 0.2,
        'limit': LIMIT,
        'bootstrap_rounds': 10000,
    }

    atomic_json(outdir / 'run2_and30_eval.json', result)
    fields = list(all_rows[0]) if all_rows else []
    csv_tmp = (outdir / 'run2_and30_per_query.csv').with_suffix('.csv.tmp')
    with csv_tmp.open('w', encoding='utf-8', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)
    os.replace(csv_tmp, outdir / 'run2_and30_per_query.csv')
    atomic_text(outdir / 'run2_and30_eval.md', make_markdown(result))
    print(json.dumps({'gate': gate, 'dev': result['dev']['deltas'], 'val': result['val']['deltas']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
