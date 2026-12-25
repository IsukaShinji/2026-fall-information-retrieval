#!/usr/bin/env python3
"""G1: offline recomputation of every headline metric (no LLM, no index writes).

Reuses the frozen scripts unchanged; only output paths are redirected to
rag/g1/eval_out/. Any |diff| > 1e-6 is reported as MISMATCH and exits non-zero.
"""
import argparse
import json
import math
import os
import sqlite3
import sys
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path.home() / 'search3_work'
OUT = PROJECT / 'rag/g1/eval_out'
TOL = 1e-6

for extra in (PROJECT / '工具/search3', WORK / 'rag/e1', WORK / 'rag/e2',
              WORK / 'rag/c0_5', WORK / 'rag/c0'):
    sys.path.insert(0, str(extra))
sys.path.append(str(PROJECT / 'rag/e1'))
sys.path.append(str(PROJECT / 'rag/e2'))

EXPECTED_DOC = {
    'dev': {'nq': 113,
            'ndcg10': {'A': 0.17707603805313238, 'B0': 0.18286541707538484,
                       'p': 0.11228877112288771},
            'map10': {'A': 0.1180671832810476, 'B0': 0.12223349877479671,
                      'p': 0.04989501049895011}},
    'val': {'nq': 73,
            'ndcg10': {'A': 0.2886236709584361, 'B0': 0.2885333143493755,
                       'p': 0.9664033596640336},
            'map10': {'A': 0.24943737769080235, 'B0': 0.24740650141335074,
                      'p': 0.5696430356964304}},
}

CHECKS = []


def resolve_out_dir(skip_e2a, out_dir):
    if out_dir:
        return Path(out_dir), False
    if skip_e2a:
        return PROJECT / 'rag/g1/eval_out_skip_e2a', True
    return OUT, False


def check(name, actual, expected):
    if isinstance(expected, int) and not isinstance(expected, bool):
        ok = int(actual) == expected
        diff = abs(int(actual) - expected)
    else:
        ok = isinstance(actual, (int, float)) and math.isclose(
            float(actual), float(expected), rel_tol=0.0, abs_tol=TOL)
        diff = abs(float(actual) - float(expected)) if isinstance(actual, (int, float)) else None
    CHECKS.append({'check': name, 'actual': actual, 'expected': expected,
                   'abs_diff': diff, 'pass': ok})


def doc_level():
    import eval_map_v3 as D
    import ltr_b_v2 as L
    import query_full_index_v2 as qv
    meta, variants = L.load_meta()
    q22, _, _ = L.load_qrels('2022秋标注.xlsx', meta, variants)
    q24, _, _ = L.load_qrels('2024秋标注.xlsx', meta, variants)
    q25, _, _ = L.load_qrels('2025秋标注.xlsx', meta, variants)
    dev = L.merge_qrels((q22, q24))
    con = sqlite3.connect(f'file:{L.DEFAULT_INDEX}?mode=ro', uri=True)
    try:
        tc = qv.TextCache()
        result = {'dev': D.evaluate(dev, con, tc),
                  'val': D.evaluate(q25, con, tc)}
    finally:
        con.close()
    for split, expected in EXPECTED_DOC.items():
        got = result[split]
        check(f'doc.{split}.nq', got['nq'], expected['nq'])
        for metric in ('ndcg10', 'map10'):
            check(f'doc.{split}.{metric}.A', got[metric]['A'], expected[metric]['A'])
            check(f'doc.{split}.{metric}.B0', got[metric]['B0'], expected[metric]['B0'])
            check(f'doc.{split}.{metric}.p', got[metric]['bootstrap']['p_two_sided'],
                  expected[metric]['p'])
    return result


def para_level():
    import e1a_para18 as P
    OUT.mkdir(parents=True, exist_ok=True)
    P.OUT = OUT / 'para_level.json'
    P.main()
    got = json.loads((OUT / 'para_level.json').read_text(encoding='utf-8'))
    ref = json.loads((PROJECT / 'rag/e1/e1a_para_level.json').read_text(encoding='utf-8'))
    for denom in ('all18', 'doc_hit17', 'c1_hit14'):
        for field in ('n', 'hit_any', 'hit_all', 'mrr'):
            check(f'para.{denom}.{field}', got['denominators'][denom][field],
                  ref['denominators'][denom][field])
        for field in ('hits', 'total', 'value'):
            check(f'para.{denom}.point_recall.{field}',
                  got['denominators'][denom]['point_recall_at_5'][field],
                  ref['denominators'][denom]['point_recall_at_5'][field])
    check('para.doc_recall.hits', got['doc_recall_at_50']['hits'],
          ref['doc_recall_at_50']['hits'])
    return got


def e1b_level():
    import e1b_run as B
    rows = [json.loads(line) for line in open(WORK / 'rag/e1/e1b_answers.jsonl', encoding='utf-8')]
    e1a = json.loads((WORK / 'rag/e1/e1a_para_level.json').read_text(encoding='utf-8'))
    got = B.build_metrics(rows, e1a)
    ref = json.loads((WORK / 'rag/e1/e1b_metrics.json').read_text(encoding='utf-8'))
    pairs = [('end_to_end.answer_rate', got['end_to_end']['answer_rate'], ref['end_to_end']['answer_rate']),
             ('end_to_end.over_refusal', got['end_to_end']['over_refusal'], ref['end_to_end']['over_refusal']),
             ('end_to_end.refusal_accuracy', got['end_to_end']['refusal_accuracy'], ref['end_to_end']['refusal_accuracy']),
             ('end_to_end.degraded', got['end_to_end']['degraded'], ref['end_to_end']['degraded']),
             ('citation.pair_count', got['citation']['pair_count'], ref['citation']['pair_count']),
             ('citation.support_count', got['citation']['support_count'], ref['citation']['support_count']),
             ('coverage.term.all18.covered', got['coverage']['term']['all18']['covered'],
              ref['coverage']['term']['all18']['covered']),
             ('coverage.term.all18.denominator', got['coverage']['term']['all18']['denominator'],
              ref['coverage']['term']['all18']['denominator']),
             ('coverage.judge.all18.covered', got['coverage']['judge']['all18']['covered'],
              ref['coverage']['judge']['all18']['covered']),
             ('coverage.judge.all18.denominator', got['coverage']['judge']['all18']['denominator'],
              ref['coverage']['judge']['all18']['denominator']),
             ('answer_shape.claim_density', got['answer_shape']['claim_density'],
              ref['answer_shape']['claim_density']),
             ('answer_shape.answer_chars.mean', got['answer_shape']['answer_chars']['mean'],
              ref['answer_shape']['answer_chars']['mean'])]
    for name, actual, expected in pairs:
        check('e1b.' + name, actual, expected)
    return got


def e2a_level():
    import e2a_run as E2
    import hashlib
    test_path = WORK / 'rag/eval/queries_test.jsonl'
    raw = test_path.read_bytes()
    read_meta = {'test_file': str(test_path),
                 'sha256': hashlib.sha256(raw).hexdigest(),
                 'read_at_utc': None,
                 'read_mode': 'offline recompute from frozen answers (no /ask call)',
                 'bytes': len(raw)}
    rows = [json.loads(line) for line in open(WORK / 'rag/e2/e2a_answers.jsonl', encoding='utf-8')]
    got = E2.build_metrics(rows, read_meta)
    ref = json.loads((WORK / 'rag/e2/e2a_metrics.json').read_text(encoding='utf-8'))
    pairs = [('end_to_end.answer_rate', got['end_to_end']['answer_rate']['rate'],
              ref['end_to_end']['answer_rate']['rate']),
             ('end_to_end.over_refusal', got['end_to_end']['over_refusal']['count'],
              ref['end_to_end']['over_refusal']['count']),
             ('end_to_end.refusal_accuracy', got['end_to_end']['refusal_accuracy']['count'],
              ref['end_to_end']['refusal_accuracy']['count']),
             ('end_to_end.degraded', got['end_to_end']['degraded']['count'],
              ref['end_to_end']['degraded']['count']),
             ('citation.pair_count', got['citation']['pair_count'], ref['citation']['pair_count']),
             ('citation.support_count', got['citation']['support_count'], ref['citation']['support_count']),
             ('coverage.term.all18.points.count', got['coverage']['term']['all18']['points']['count'],
              ref['coverage']['term']['all18']['points']['count']),
             ('coverage.term.all18.points.n', got['coverage']['term']['all18']['points']['n'],
              ref['coverage']['term']['all18']['points']['n']),
             ('coverage.judge.all18.points.count', got['coverage']['judge']['all18']['points']['count'],
              ref['coverage']['judge']['all18']['points']['count']),
             ('coverage.judge.all18.points.n', got['coverage']['judge']['all18']['points']['n'],
              ref['coverage']['judge']['all18']['points']['n']),
             ('answer_shape.claim_density', got['answer_shape']['claim_density'],
              ref['answer_shape']['claim_density'])]
    for name, actual, expected in pairs:
        check('e2a.' + name, actual, expected)
    return got


def main():
    global OUT
    parser = argparse.ArgumentParser()
    parser.add_argument('--skip-e2a', action='store_true',
                        help='skip the frozen test/E2a branch (test data is not read)')
    parser.add_argument('--out-dir', default=None)
    args = parser.parse_args()
    OUT, auto_skip_dir = resolve_out_dir(args.skip_e2a, args.out_dir)
    if auto_skip_dir:
        print(f'--skip-e2a without --out-dir: writing {OUT}', flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    doc = doc_level()
    (OUT / 'doc_level.json').write_text(json.dumps(doc, ensure_ascii=False, indent=2),
                                        encoding='utf-8')
    para_level()
    e1b_level()
    if not args.skip_e2a:
        e2a_level()
    failed = [c for c in CHECKS if not c['pass']]
    summary = {'tolerance': TOL, 'checks': len(CHECKS), 'failed': len(failed),
               'status': 'MISMATCH' if failed else 'OK',
               'out_dir': str(OUT),
               'e2a_skipped': bool(args.skip_e2a),
               'e2a_note': ('E2a skipped: test frozen' if args.skip_e2a
                            else 'E2a recomputed from frozen answers'),
               'failed_checks': failed, 'all_checks': CHECKS}
    tmp = OUT / 'summary.json.tmp'
    tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, OUT / 'summary.json')
    print(json.dumps({'status': summary['status'], 'checks': summary['checks'],
                      'failed': summary['failed'],
                      'e2a_note': summary['e2a_note'],
                      'failed_checks': failed[:10]}, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
