#!/usr/bin/env python3
"""I6 parent: run S1 baseline, I6.1 four rare-word variants and I6.2 AND-front variant."""
import hashlib, json, os, subprocess, sys, time
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = PROJECT/'rag/answer'
WORKER = ANSWER/'i6_worker.py'
WORDLIST = ANSWER/'i1_stopwords_wordlist.json'
EVALSET = ANSWER/'p2_evalset.jsonl'
PYTHON = Path.home()/'search3_venv/bin/python'
GATES = {
    'dev_any': 14, 'dev_all': 11, 'dev_mrr': 0.544118,
    'l0_r10': 74, 'l0_r50': 80, 'l0_mrr': 0.645551,
    'l2_any': 63, 'l2_all': 60, 'l2_mrr': 0.540625,
    'l2_points': 87, 'l2_point_total': 109,
}
VARIANTS = [
    ('k5_w010', 'i6_1', 5, 0.10),
    ('k5_w020', 'i6_1', 5, 0.20),
    ('k8_w010', 'i6_1', 8, 0.10),
    ('k8_w020', 'i6_1', 8, 0.20),
    ('and4', 'i6_2', 4, 0.0),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def atomic(path, payload):
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, path)


def summarize(payload):
    import i1_stopwords as i1
    return i1.summarize_worker(payload)


def compact(summary, stats):
    dev = summary['dev']
    l0 = summary['layer1']
    l2 = summary['layer2_all80']
    dh = summary['layer2_doc_hit']
    strata = {}
    for name, item in summary['by_stratum'].items():
        strata[name] = {
            'n': item.get('n'),
            'doc_r10': (item.get('doc') or {}).get('recall_at_10'),
            'doc_r50': (item.get('doc') or {}).get('recall_at_50'),
            'doc_mrr': (item.get('doc') or {}).get('mrr_at_10'),
            'para_any': (item.get('para') or {}).get('hit_any'),
            'para_all': (item.get('para') or {}).get('hit_all'),
            'para_mrr': (item.get('para') or {}).get('mrr'),
            'point_hits': (item.get('para') or {}).get('point_hits'),
            'point_total': (item.get('para') or {}).get('point_total'),
            'failures': item.get('failure_counts') or {},
        }
    probes = {}
    for row in stats.get('and_probe_queries') or []:
        probes[row.get('query')] = row
    accepted = [row for row in probes.values() if row.get('accepted')]
    return {
        'dev': {'any': dev['hit_any'], 'all': dev['hit_all'], 'mrr': dev['mrr'],
                'n_doc17': dev['n_doc17'], 'ranks': [
                    {'qid': row.get('qid'), 'doc_rank': (row.get('layer1') or {}).get('first_gold_rank'),
                     'para_rank': (row.get('layer2') or {}).get('first_gold_rank')}
                    for row in dev.get('rows') or []]},
        'l0': {'r10': l0['recall_at_10'], 'r50': l0['recall_at_50'], 'mrr': l0['mrr_at_10'],
               'fail_qids_50': l0.get('fail_qids_50')},
        'l2': {'any': l2['hit_any'], 'all': l2['hit_all'], 'mrr': l2['mrr'],
               'points': [l2['point_hits'], l2['point_total']], 'error_qids': l2.get('error_qids')},
        'doc_hit': {'any': dh['hit_any'], 'all': dh['hit_all'], 'mrr': dh['mrr'],
                    'points': [dh['point_hits'], dh['point_total']]},
        'strata': strata,
        'semantics': summary['semantics_answerable'],
        'or_to_and': {'semantic_label_flips': 0,
                      'probe_queries': len(probes), 'candidate_pool_front_flips': len(accepted),
                      'accepted_qids': [row.get('query') for row in accepted],
                      'details': list(probes.values())},
        'errors': summary.get('errors') or [],
        'stats': {k: v for k, v in stats.items() if k != 'and_probe_queries'},
    }


def gates(item):
    dev, l0, l2 = item['dev'], item['l0'], item['l2']
    checks = {
        'dev_any': dev['any'] >= GATES['dev_any'],
        'dev_all': dev['all'] >= GATES['dev_all'],
        'dev_mrr': dev['mrr'] >= GATES['dev_mrr'],
        'l0_r10': l0['r10'] >= GATES['l0_r10'],
        'l0_r50': l0['r50'] >= GATES['l0_r50'],
        'l0_mrr': l0['mrr'] >= GATES['l0_mrr'],
        'l2_any': l2['any'] >= GATES['l2_any'],
        'l2_all': l2['all'] >= GATES['l2_all'],
        'l2_mrr': l2['mrr'] >= GATES['l2_mrr'],
        'l2_points': l2['points'][0] >= GATES['l2_points'] and l2['points'][1] == GATES['l2_point_total'],
        'errors_zero': not item['errors'],
    }
    return {'pass': all(checks.values()), 'checks': checks}


def delta(item, base):
    return {
        'dev_any': item['dev']['any'] - base['dev']['any'],
        'dev_all': item['dev']['all'] - base['dev']['all'],
        'dev_mrr': round(item['dev']['mrr'] - base['dev']['mrr'], 6),
        'l0_r10': item['l0']['r10'] - base['l0']['r10'],
        'l0_r50': item['l0']['r50'] - base['l0']['r50'],
        'l0_mrr': round(item['l0']['mrr'] - base['l0']['mrr'], 6),
        'l2_any': item['l2']['any'] - base['l2']['any'],
        'l2_all': item['l2']['all'] - base['l2']['all'],
        'l2_mrr': round(item['l2']['mrr'] - base['l2']['mrr'], 6),
        'l2_points': item['l2']['points'][0] - base['l2']['points'][0],
    }


def run_worker(label, mode, k, weight):
    out = ANSWER/f'.i6_work_{label}.json'
    stats_path = ANSWER/f'.i6_stats_{label}.json'
    for path in (out, stats_path):
        if path.exists():
            path.unlink()
    env = dict(os.environ, I6_MODE=mode, I6_K=str(k), I6_W=str(weight),
               I6_STATS=str(stats_path), PYTHONDONTWRITEBYTECODE='1')
    command = [str(PYTHON), '-B', str(WORKER), '--worker', 's1',
               '--wordlist', str(WORDLIST), '--worker-out', str(out)]
    started = time.perf_counter()
    completed = subprocess.run(command, cwd=PROJECT, text=True, capture_output=True, env=env)
    if completed.stdout:
        print(completed.stdout.rstrip(), flush=True)
    if completed.stderr:
        print(completed.stderr.rstrip(), file=sys.stderr, flush=True)
    if completed.returncode != 0 or not out.exists():
        raise RuntimeError(f'{label} failed rc={completed.returncode}: {completed.stderr[-2500:]}')
    payload = json.loads(out.read_text(encoding='utf-8'))
    stats = json.loads(stats_path.read_text(encoding='utf-8')) if stats_path.exists() else {}
    item = compact(summarize(payload), stats)
    item.update({'label': label, 'mode': mode, 'k': k, 'weight': weight,
                 'duration_seconds': round(time.perf_counter()-started, 3)})
    out.unlink()
    if stats_path.exists():
        stats_path.unlink()
    return item


def main():
    started_at = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    base = run_worker('s1_baseline', 'baseline', 0, 0.0)
    base_gate = gates(base)
    expected = {'dev': [14, 11, 0.544118], 'l0': [74, 80, 0.645551],
                'l2': [63, 60, 0.540625, 87, 109]}
    actual = {'dev': [base['dev']['any'], base['dev']['all'], base['dev']['mrr']],
              'l0': [base['l0']['r10'], base['l0']['r50'], base['l0']['mrr']],
              'l2': [base['l2']['any'], base['l2']['all'], base['l2']['mrr'],
                     base['l2']['points'][0], base['l2']['points'][1]]}
    baseline_ok = all((abs(a-b) < 1e-6 if isinstance(a, float) else a == b)
                      for key in expected for a, b in zip(actual[key], expected[key]))
    results61, failures61 = [], []
    results62, failures62 = [], []
    for label, mode, k, weight in VARIANTS:
        try:
            item = run_worker(label, mode, k, weight)
            item['delta_vs_s1'] = delta(item, base)
            item['gate'] = gates(item)
        except Exception as exc:
            item = {'label': label, 'mode': mode, 'k': k, 'weight': weight,
                    'error': f'{type(exc).__name__}: {exc}', 'gate': {'pass': False}}
            item['delta_vs_s1'] = None
        if mode == 'i6_1':
            results61.append(item)
            if not item['gate']['pass']:
                failures61.append(label)
        else:
            results62.append(item)
            if not item['gate']['pass']:
                failures62.append(label)
    meta = {'started_at': started_at, 'finished_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            'server_sha256': sha256(PROJECT/'rag/current/server.py'),
            'index_sha256': sha256(Path.home()/'search3_work/full_index_v2/full_index_544615_simhash.sqlite'),
            'evalset_sha256': sha256(EVALSET),
            'wordlist_sha256': sha256(WORDLIST), 'gates_after_i1': GATES}
    payload61 = {'meta': meta, 'baseline': base, 'baseline_expected': expected,
                 'baseline_actual': actual, 'baseline_matches_i1': baseline_ok,
                 'variants': results61, 'failures': failures61,
                 'recommendation': None}
    passed = [v for v in results61 if v.get('gate', {}).get('pass')]
    if passed:
        best = max(passed, key=lambda v: (v['delta_vs_s1']['l2_any'], v['delta_vs_s1']['dev_any'],
                                          v['delta_vs_s1']['l0_r10']))
        payload61['recommendation'] = best['label']
    payload62 = {'meta': meta, 'baseline': base, 'baseline_expected': expected,
                 'baseline_actual': actual, 'baseline_matches_i1': baseline_ok,
                 'variants': results62, 'failures': failures62,
                 'recommendation': (results62[0]['label'] if results62 and results62[0].get('gate', {}).get('pass') else None)}
    atomic(ANSWER/'i6_1_rare.json', payload61)
    atomic(ANSWER/'i6_2_and_pool.json', payload62)
    print(json.dumps({'baseline_matches_i1': baseline_ok, 'baseline_gate': base_gate,
                      'i6_1': [(v['label'], v.get('gate'), v.get('delta_vs_s1')) for v in results61],
                      'i6_2': [(v['label'], v.get('gate'), v.get('delta_vs_s1')) for v in results62],
                      'recommendation_61': payload61['recommendation'],
                      'recommendation_62': payload62['recommendation']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
