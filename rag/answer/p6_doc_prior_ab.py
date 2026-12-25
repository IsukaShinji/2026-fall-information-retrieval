#!/usr/bin/env python3
"""P6: DOC_W structural diagnostic and five offline A/B replays.

No HTTP server is started.  Each variant runs in a fresh Python process, clears
all relevant caches, asserts its effective DOC_W/finish mode, then measures
offline top-5 and citation exact hits against the frozen p2 set.
"""

import argparse
import hashlib
import importlib.util
import json
import math
import os
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path


sys.dont_write_bytecode = True

ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = ROOT / 'rag/answer'
SERVER_PATH = ROOT / 'rag/current/server.py'
Q_PATH = ROOT / '工具/search3/query_full_index_v2.py'
EVALSET = ANSWER / 'p2_evalset.jsonl'
I1_JSON = ANSWER / 'i1_phaseb.json'
I3_JSON = ANSWER / 'i3_diagnosis.json'
I1_STOPWORDS = ANSWER / 'i1_stopwords.json'
DEV_PATH = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
OUT_JSON = ANSWER / 'p6_doc_prior_ab.json'
OUT_REPORT = ANSWER / 'p6_doc_prior_ab_report.md'
Q_SHA = '850f5b4ee1b1839b561cae7e9b83996a0eddb1c30c3b6d3d4cddf923f8442f8e'
VARIANTS = ('B0', 'A2a', 'A2b', 'A1p', 'A1q')
EXPECTED_DOC_W = {'B0': 1.0, 'A2a': 0.2, 'A2b': 0.1, 'A1p': 0.0, 'A1q': 0.0}
STRATA = ('招生报名', '课程培养', '时间通知', '复合长句', '超语料')


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_jsonl(path):
    with open(path, encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def atomic_json(path, payload):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


def clear_caches(server):
    names = ('PLAN_CACHE', 'DF_CACHE', 'SNIPPET_CACHE', 'DATE_CACHE',
             'PAGE_CLASS_CACHE', 'ENTITY_TEXT_CACHE', 'ENTITY_SCAN_CACHE')
    for module in (server, server.Q, server.R):
        for name in names:
            cache = getattr(module, name, None)
            if cache is not None and hasattr(cache, 'clear'):
                cache.clear()


def normalized_scores(raw, pool):
    maximum = max(raw) if raw else 0.0
    values = [float(p.get('doc_bm25') or 0.0) for p in pool]
    low, high = (min(values), max(values)) if values else (0.0, 0.0)
    result = []
    for score, para in zip(raw, pool):
        sp = score / maximum if maximum else 0.0
        dn = (high - float(para.get('doc_bm25') or 0.0)) / (high - low) \
            if high > low else 1.0
        result.append((sp, dn, para))
    return result


def original_finish(doc_w, state):
    def finish(raw, pool):
        pairs = normalized_scores(raw, pool)
        scored = [(sp + doc_w * dn, para) for sp, dn, para in pairs]
        state['score_max'] = max([state.get('score_max', 0.0)] +
                                 [score for score, _ in scored])
        return scored
    return finish


def custom_finish(mode, state):
    def finish(raw, pool):
        pairs = normalized_scores(raw, pool)
        if mode == 'tie':
            scored = [(sp + 1e-4 * dn, para) for sp, dn, para in pairs]
        elif mode == 'bucket':
            scored = [(round(sp / 0.02) * 0.02 + 1e-4 * dn, para)
                      for sp, dn, para in pairs]
        else:
            raise ValueError(mode)
        state['score_max'] = max([state.get('score_max', 0.0)] +
                                 [score for score, _ in scored])
        return scored
    return finish


def percentile(values, fraction):
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    pos = (len(values) - 1) * fraction
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return values[lower]
    return values[lower] + (values[upper] - values[lower]) * (pos - lower)


def stats_for_pairs(pairs):
    sp = [item[0] for item in pairs]
    dn = [item[1] for item in pairs]
    ratios = [d / s for s, d, _ in pairs if s > 0]
    return {
        'n': len(pairs),
        'sp_min': min(sp) if sp else None,
        'sp_max': max(sp) if sp else None,
        'sp_range': max(sp) - min(sp) if sp else None,
        'sp_std': statistics.pstdev(sp) if len(sp) > 1 else 0.0,
        'dn_min': min(dn) if dn else None,
        'dn_max': max(dn) if dn else None,
        'dn_range': max(dn) - min(dn) if dn else None,
        'dn_std': statistics.pstdev(dn) if len(dn) > 1 else 0.0,
        'ratio_median': statistics.median(ratios) if ratios else None,
        'ratio_p95': percentile(ratios, 0.95),
    }


def ranked(pairs, score_fn):
    return sorted(
        enumerate(pairs),
        key=lambda item: (-score_fn(item[1]), item[1][2]['sha1'],
                          item[1][2]['char_start']),
    )


def rank_of_gold(pairs, gold_ids, score_fn):
    order = ranked(pairs, score_fn)
    found = {}
    for rank, (_index, (_sp, _dn, para)) in enumerate(order, 1):
        if para.get('para_id') in gold_ids and para.get('para_id') not in found:
            found[para['para_id']] = rank
    return found


def pct_rank(values, needle):
    if not values:
        return None
    return 100.0 * sum(value <= needle for value in values) / len(values)


def load_inputs():
    p2 = load_jsonl(EVALSET)
    p2_answerable = [row for row in p2 if row.get('answerable')]
    if len(p2) != 100 or len(p2_answerable) != 80:
        raise SystemExit('p2 must be 100 rows / 80 answerable')
    i1_rows = json.loads(I1_JSON.read_text(encoding='utf-8'))['stages']['l3']['rows']
    if len(i1_rows) != 100:
        raise SystemExit('i1_phaseb must contain 100 rows')
    i3 = json.loads(I3_JSON.read_text(encoding='utf-8'))
    failure_qids = [row['qid'] for row in i3['attribution']]
    if len(failure_qids) != 18:
        raise SystemExit('i3 attribution must contain 18 rows')
    dev_rows = load_jsonl(DEV_PATH)
    dev_by_qid = {row['qid']: row for row in dev_rows}
    s1_dev = json.loads(I1_STOPWORDS.read_text(encoding='utf-8'))['per_query']['S1']['dev']
    dev17 = []
    for row in s1_dev:
        if not (row.get('layer1') or {}).get('doc_recall_at_50'):
            continue
        source = dev_by_qid[row['qid']]
        dev17.append({
            'qid': row['qid'],
            'query': source['query'],
            'gold_para_ids': row.get('gold_para_ids') or [],
            'key_points': source.get('key_points') or [],
            'evidence_snippets': source.get('evidence_snippets') or [],
        })
    if len(dev17) != 17:
        raise SystemExit(f'dev doc17 must be 17, got {len(dev17)}')
    return p2, p2_answerable, i1_rows, i3, failure_qids, dev17


def run_retrieve(server, row):
    citations, used, semantics, nhits, pool_size, time_meta = \
        server.retrieve_for_ask(row['query'])
    return {
        'qid': row['qid'],
        'citation_para_ids': [citation['para_id'] for citation in citations],
        'citation_sha1': [citation['sha1'] for citation in citations],
        'used': len(used),
        'semantics': semantics,
        'hits': nhits,
        'pool_size': pool_size,
        'time_meta': time_meta,
    }


def citation_exact(server, rows, gold_by_qid):
    records = []
    for row in rows:
        retrieved = run_retrieve(server, row)
        gold = {int(value) for value in gold_by_qid[row['qid']]}
        hit = any(para_id in gold for para_id in retrieved['citation_para_ids'])
        records.append({
            'qid': row['qid'],
            'citation_para_ids': retrieved['citation_para_ids'],
            'citation_sha1': retrieved['citation_sha1'],
            'exact_hit': hit,
        })
    return {
        'hits': sum(record['exact_hit'] for record in records),
        'denominator': len(records),
        'rate': round(sum(record['exact_hit'] for record in records) / len(records), 6),
        'per_query': records,
    }


def citation_exact_from_b0(rows, b0_rows):
    by_qid = {row['qid']: row for row in b0_rows}
    records = []
    for row in rows:
        retrieved = by_qid[row['qid']]
        gold = {int(value) for value in row.get('gold_para_ids') or []}
        hit = any(para_id in gold for para_id in retrieved['citation_para_ids'])
        records.append({
            'qid': row['qid'],
            'citation_para_ids': retrieved['citation_para_ids'],
            'citation_sha1': retrieved['citation_sha1'],
            'exact_hit': hit,
        })
    return {
        'hits': sum(record['exact_hit'] for record in records),
        'denominator': len(records),
        'rate': round(sum(record['exact_hit'] for record in records) / len(records), 6),
        'per_query': records,
    }


def offline_record(i0, server, row, gold_spans=None):
    result = i0.offline_top5(
        server, row['query'], row.get('gold_para_ids') or [],
        gold_spans if gold_spans is not None else row.get('gold_spans') or [],
        row.get('key_points') or [], row.get('evidence_snippets') or [],
    )
    if result.get('status') != 'ok':
        raise RuntimeError(f"offline top5 failed for {row['qid']}: {result.get('error')}")
    return {
        'qid': row['qid'],
        'hit_any': bool(result['hit_any']),
        'hit_all': bool(result['hit_all']),
        'mrr': float(result['mrr']),
        'point_hits': int(result['point_hits']),
        'point_total': int(result['point_total']),
        'top5_para_ids': [item['para_id'] for item in result['top5']],
    }


def summarize_rows(records):
    return {
        'n': len(records),
        'hit_any': sum(row['hit_any'] for row in records),
        'hit_all': sum(row['hit_all'] for row in records),
        'mrr': round(sum(row['mrr'] for row in records) / len(records), 6)
        if records else None,
        'point_hits': sum(row['point_hits'] for row in records),
        'point_total': sum(row['point_total'] for row in records),
        'per_query': records,
    }


def p2_by_category(records, p2):
    categories = {row['qid']: row.get('category') for row in p2}
    result = {}
    for name in STRATA:
        qids = {qid for qid, category in categories.items() if category == name}
        group = [row for row in records if row['qid'] in qids]
        if not group:
            result[name] = {'n': 0, 'hit_any': 0, 'hit_all': 0}
        else:
            result[name] = {
                'n': len(group),
                'hit_any': sum(row['hit_any'] for row in group),
                'hit_all': sum(row['hit_all'] for row in group),
            }
    return result


def diagnostics(server, p2_answerable, i1_rows, i3, failure_qids):
    original = server.R.finish
    capture = {'pairs': None}

    def finish(raw, pool):
        pairs = normalized_scores(raw, pool)
        capture['pairs'] = pairs
        return [(sp + server.R.DOC_W * dn, para) for sp, dn, para in pairs]

    identity_by_qid = {
        row['qid']: [c['para_id'] for c in
                     ((row.get('layer3') or {}).get('response') or {}).get('citations') or []]
        for row in i1_rows
    }
    i3_by_qid = {row['qid']: row for row in i3['attribution']}
    server.R.finish = finish
    per_query = []
    all_sp = []
    all_dn = []
    all_ratios = []
    try:
        for row in p2_answerable:
            capture['pairs'] = None
            retrieved = run_retrieve(server, row)
            if retrieved['citation_para_ids'] != identity_by_qid[row['qid']]:
                raise RuntimeError(f"capture finish changed citations: {row['qid']}")
            pairs = capture['pairs']
            if not pairs:
                raise RuntimeError(f"no finish capture: {row['qid']}")
            all_sp.extend(value[0] for value in pairs)
            all_dn.extend(value[1] for value in pairs)
            all_ratios.extend(value[1] / value[0] for value in pairs
                              if value[0] > 0)
            item = {'qid': row['qid'], 'query': row['query'], 'stats': stats_for_pairs(pairs)}
            if row['qid'] in failure_qids:
                gold_ids = {int(value) for value in
                            i3_by_qid[row['qid']].get('gold_para_ids') or []}
                b0_ranks = rank_of_gold(pairs, gold_ids,
                                        lambda value: value[0] + value[1])
                w0_ranks = rank_of_gold(pairs, gold_ids,
                                        lambda value: value[0])
                sp_values = [value[0] for value in pairs]
                dn_values = [value[1] for value in pairs]
                entries = []
                for para_id in sorted(gold_ids):
                    row_value = next((value for value in pairs if value[2].get('para_id') == para_id), None)
                    if row_value is None:
                        entries.append({'para_id': para_id, 'present': False})
                        continue
                    entries.append({
                        'para_id': para_id,
                        'present': True,
                        'sp': round(row_value[0], 6),
                        'dn': round(row_value[1], 6),
                        'sp_percentile': round(pct_rank(sp_values, row_value[0]), 6),
                        'dn_percentile': round(pct_rank(dn_values, row_value[1]), 6),
                        'rank_b0': b0_ranks.get(para_id),
                        'rank_w0': w0_ranks.get(para_id),
                        'rank_delta_w0_minus_b0': (
                            w0_ranks.get(para_id) - b0_ranks.get(para_id)
                            if w0_ranks.get(para_id) is not None and
                            b0_ranks.get(para_id) is not None else None),
                    })
                item['gold'] = entries
                item['best_rank_b0'] = min(b0_ranks.values()) if b0_ranks else None
                item['best_rank_w0'] = min(w0_ranks.values()) if w0_ranks else None
                item['best_rank_delta'] = (
                    item['best_rank_w0'] - item['best_rank_b0']
                    if item['best_rank_b0'] is not None and item['best_rank_w0'] is not None
                    else None)
            per_query.append(item)
    finally:
        server.R.finish = original
    return {
        'per_query': per_query,
        'global': {
            'n_values': len(all_sp),
            'dn_range': max(all_dn) - min(all_dn) if all_dn else None,
            'dn_std': statistics.pstdev(all_dn) if len(all_dn) > 1 else 0.0,
            'sp_range': max(all_sp) - min(all_sp) if all_sp else None,
            'sp_std': statistics.pstdev(all_sp) if len(all_sp) > 1 else 0.0,
            'ratio_median': statistics.median(all_ratios) if all_ratios else None,
            'ratio_p95': percentile(all_ratios, 0.95),
        },
    }


def run_variant(variant):
    if variant not in VARIANTS:
        raise SystemExit('unknown variant: ' + variant)
    started = time.time()
    i0 = load_module('p6_i0_baseline', ANSWER / 'i0_baseline.py')
    server = load_module('p6_rag_server', SERVER_PATH)
    if sha256(Q_PATH) != Q_SHA:
        raise SystemExit('Q sha256 mismatch')
    if server.R.DOC_W != 1.0:
        raise SystemExit(f'initial DOC_W is {server.R.DOC_W}, expected 1.0')
    p2, p2_answerable, i1_rows, i3, failure_qids, dev17 = load_inputs()
    server.R.DOC_W = 1.0
    clear_caches(server)
    original = server.R.finish
    result = {
        'variant': variant,
        'doc_w': EXPECTED_DOC_W[variant],
        'finish_mode': 'bucket' if variant == 'A1q' else
                       'tie' if variant == 'A1p' else 'original',
        'started_at': now_iso(),
    }

    identity = None
    b0_rows = None
    if variant == 'B0':
        b0_rows = []
        mismatches = []
        for row in i1_rows:
            retrieved = run_retrieve(server, row)
            expected = [c['para_id'] for c in
                        ((row.get('layer3') or {}).get('response') or {}).get('citations') or []]
            if retrieved['citation_para_ids'] != expected:
                mismatches.append({'qid': row['qid'], 'expected': expected,
                                   'actual': retrieved['citation_para_ids']})
            b0_rows.append(retrieved)
        identity = {'matched': len(i1_rows) - len(mismatches),
                    'total': len(i1_rows), 'mismatches': mismatches}
        if mismatches:
            raise SystemExit('B0 citation identity failed: ' + json.dumps(mismatches[:2]))
        result['diagnostics'] = diagnostics(server, p2_answerable, i1_rows, i3, failure_qids)

    server.R.DOC_W = EXPECTED_DOC_W[variant]
    state = {'score_max': 0.0}
    if variant in ('B0', 'A2a', 'A2b'):
        server.R.finish = original_finish(EXPECTED_DOC_W[variant], state)
    else:
        server.R.finish = custom_finish('tie' if variant == 'A1p' else 'bucket', state)
    if server.R.DOC_W != EXPECTED_DOC_W[variant]:
        raise SystemExit(f'effective DOC_W mismatch for {variant}: {server.R.DOC_W}')
    clear_caches(server)

    p2_records = [offline_record(i0, server, row) for row in p2_answerable]
    dev_records = [offline_record(i0, server, row, gold_spans=[]) for row in dev17]
    p2_summary = summarize_rows(p2_records)
    dev_summary = summarize_rows(dev_records)
    category = p2_by_category(p2_records, p2_answerable)

    if b0_rows is None:
        citations = citation_exact(server, p2_answerable,
                                   {row['qid']: row.get('gold_para_ids') or []
                                    for row in p2_answerable})
    else:
        citations = citation_exact_from_b0(p2_answerable, b0_rows)
    result.update({
        'identity': identity,
        'offline': {'dev_doc17': dev_summary, 'p2_80': p2_summary},
        'p2_by_category': category,
        'citation_exact': {key: value for key, value in citations.items()
                           if key != 'per_query'},
        'citation_exact_per_query': citations['per_query'],
        'finish_score_max': round(state['score_max'], 9),
        'duration_seconds': round(time.time() - started, 3),
        'finished_at': now_iso(),
    })
    return result


def evaluate_gate(variant_result, baseline):
    dev = variant_result['offline']['dev_doc17']
    p2 = variant_result['offline']['p2_80']
    category = variant_result['p2_by_category']
    base_category = baseline['p2_by_category']
    category_delta = {}
    for name in STRATA:
        current = category[name]['hit_any']
        previous = base_category[name]['hit_any']
        category_delta[name] = current - previous
    checks = {
        'dev_hit_any_ge_14': dev['hit_any'] >= 14,
        'dev_hit_all_ge_11': dev['hit_all'] >= 11,
        'dev_mrr_ge_0.544118': dev['mrr'] >= 0.544118,
        'p2_hit_any_ge_63': p2['hit_any'] >= 63,
        'p2_citation_exact_ge_56': variant_result['citation_exact']['hits'] >= 56,
        'no_category_drop_2': all(delta >= -1 for delta in category_delta.values()),
    }
    return {
        'checks': checks,
        'category_delta_from_b0': category_delta,
        'passed': all(checks.values()),
    }


def write_report(payload):
    variants = payload['variants']
    b0 = variants['B0']
    diag = b0['diagnostics']
    global_stats = diag['global']
    failure_rows = [row for row in diag['per_query'] if 'gold' in row]
    deltas = [row['best_rank_delta'] for row in failure_rows
              if row['best_rank_delta'] is not None]
    improved = sum(delta < 0 for delta in deltas)
    unchanged = sum(delta == 0 for delta in deltas)
    worsened = sum(delta > 0 for delta in deltas)
    eligible = [name for name, row in variants.items() if row['gate']['passed']]
    lines = [
        '# P6 DOC_W 结构诊断 + A/B 回放',
        f"结论：B0 引用恒等 {b0['identity']['matched']}/{b0['identity']['total']}；"
        f"18 条失败中 DOC_W=0 使 gold 段前移 {improved}、不变 {unchanged}、后退 {worsened}。",
        f"- P6.1：dn 极差 {global_stats['dn_range']:.6f}、σ {global_stats['dn_std']:.6f}；"
        f"sp 极差 {global_stats['sp_range']:.6f}、σ {global_stats['sp_std']:.6f}；"
        f"dn/sp 中位 {global_stats['ratio_median']:.6f}、p95 {global_stats['ratio_p95']:.6f}。",
        '- 分值量级：A2a/A2b/A1p/A1q finish_max = '
        f"{variants['A2a']['finish_score_max']}/{variants['A2b']['finish_score_max']}/"
        f"{variants['A1p']['finish_score_max']}/{variants['A1q']['finish_score_max']}；"
        '无 0–50 桶化，A1 为 0–1 量级。',
    ]
    for name in VARIANTS:
        row = variants[name]
        dev = row['offline']['dev_doc17']
        p2 = row['offline']['p2_80']
        cat = row['gate']['category_delta_from_b0']
        cat_text = '/'.join(f"{cat[key]:+d}" for key in STRATA)
        lines.append(
            f"- {name}：dev {dev['hit_any']}/17·{dev['hit_all']}/17·{dev['mrr']:.6f}；"
            f"p2 {p2['hit_any']}/80·{p2['hit_all']}/80·{p2['mrr']:.6f}·{p2['point_hits']}/{p2['point_total']}；"
            f"citation {row['citation_exact']['hits']}/80；五类Δ {cat_text}；gate={row['gate']['passed']}。")
    lines.extend([
        '- 门：dev any≥14、all≥11、MRR≥0.544118；p2 any≥63；citation≥56；五类任一类不得 −2。',
        ('决定：过门 → 进副本在线复测；候选 ' + ', '.join(eligible) + '。')
        if eligible else
        '决定：未过门 → 永久关闭 DOC_W 假设，不再开同类实验；不合并、不进在线复测。',
        '复跑：`~/search3_venv/bin/python -B rag/answer/p6_doc_prior_ab.py --all`',
    ])
    tmp = OUT_REPORT.with_name(OUT_REPORT.name + '.tmp')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    os.replace(tmp, OUT_REPORT)


def merge_partials(partials, started_at):
    payload = {
        'meta': {
            'task': 'P6 DOC_W structural diagnostic + A/B replay',
            'started_at': started_at,
            'finished_at': now_iso(),
            'q_sha256': sha256(Q_PATH),
            'server_sha256': sha256(SERVER_PATH),
            'evalset_sha256': sha256(EVALSET),
            'i1_json_sha256': sha256(I1_JSON),
            'i3_json_sha256': sha256(I3_JSON),
            'constraints': {
                'http_server_started': False,
                'network_requests': 0,
                'rag_current_modified': False,
                'p2_evalset_modified': False,
            },
        },
        'variants': {},
    }
    for path in partials:
        data = json.loads(path.read_text(encoding='utf-8'))
        payload['variants'][data['variant']] = data
    baseline = payload['variants']['B0']
    for name in VARIANTS:
        payload['variants'][name]['gate'] = evaluate_gate(
            payload['variants'][name], baseline)
    eligible = [name for name in VARIANTS if payload['variants'][name]['gate']['passed']]
    payload['decision'] = {
        'eligible_variants': eligible,
        'merge': bool(eligible),
        'rule': '过门 → 进副本在线复测 / 未过门 → 永久关闭 DOC_W 假设',
    }
    atomic_json(OUT_JSON, payload)
    write_report(payload)
    return payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--variant', choices=VARIANTS)
    parser.add_argument('--partial', type=Path)
    args = parser.parse_args()
    if args.all:
        started_at = now_iso()
        partials = []
        for name in VARIANTS:
            path = ANSWER / f'.p6_{name}.json'
            partials.append(path)
            command = [sys.executable, '-B', str(Path(__file__)), '--variant', name,
                       '--partial', str(path)]
            subprocess.run(command, cwd=ROOT, check=True)
        try:
            payload = merge_partials(partials, started_at)
            print(json.dumps({
                'decision': payload['decision'],
                'variants': {name: payload['variants'][name]['gate']['passed']
                             for name in VARIANTS},
            }, ensure_ascii=False))
        finally:
            for path in partials:
                path.unlink(missing_ok=True)
        return
    if not args.variant or not args.partial:
        raise SystemExit('use --all or --variant <name> --partial <path>')
    atomic_json(args.partial, run_variant(args.variant))
    print(args.variant, 'done')


if __name__ == '__main__':
    main()
