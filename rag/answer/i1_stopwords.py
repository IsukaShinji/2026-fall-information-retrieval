#!/usr/bin/env python3
"""I1 Phase A: standard stopword selection and read-only offline A/B.

The parent process builds a word list with per-word corpus evidence, then runs
each S0/S1/S2/S3 measurement in its own process. S0 runs twice at the start and
once at the end; all three canonical results must be byte-for-byte identical.
No server is started and no production file is modified.
"""

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import os
import sqlite3
import statistics
import subprocess
import sys
import time
import traceback
from collections import Counter
from datetime import datetime
from pathlib import Path


sys.dont_write_bytecode = True

ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = ROOT / 'rag/answer'
CURRENT = ROOT / 'rag/current'
SERVER_PATH = CURRENT / 'server.py'
INDEX_PATH = CURRENT / 'static/index.html'
EVALSET = ANSWER / 'p2_evalset.jsonl'
I0_JSON = ANSWER / 'i0_baseline.json'
WORDLIST = ANSWER / 'i1_stopwords_wordlist.json'
OUT_JSON = ANSWER / 'i1_stopwords.json'
OUT_REPORT = ANSWER / 'i1_stopwords_report.md'
DEV_PATH = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
CAND_PATH = Path.home() / 'search3_work/rag/eval/candidates_20261120.csv'
DOC_DB = Path.home() / 'search3_work/full_index_v2/full_index_544615_simhash.sqlite'
PARA_DB = Path.home() / 'search3_work/para_index_v1/para.sqlite'
STRATA = ('招生报名', '课程培养', '时间通知', '复合长句', '超语料')
FAILURE_LABELS = (
    'doc_miss', 'para_miss', 'chunk_or_dedupe_loss', 'over_refusal',
    'generation_incomplete', 'judge_degraded', 'under_refusal',
)

EXCLUDED_CONTENT = {
    '申请', '申请者', '条件', '要求', '材料', '时间', '专业', '学院', '项目',
    '计划', '通知', '方案', '中心', '基地', '招生', '培养', '课程', '考试',
    '报名', '成绩', '论文', '导师', '学费', '附件', '表格',
}

FUNCTION_GROUPS = {
    '助词': (
        '的 地 得 了 着 过 所 之 中 上 下 里 内 外'
    ),
    '介词': (
        '在 与 对 为 以 由 从 向 给 把 被 将 于 按 按照 根据 关于 对于 '
        '通过 经过 截至 截止 到 自 往 朝 沿 随着 针对 除 除了 作为 基于 鉴于'
    ),
    '连词': (
        '和 并 而 及 或 或者 以及 并且 而且 但 但是 不过 然而 然后 同时 '
        '因此 所以 如果 若 因为 由于 虽然 尽管 只要 只有 除非 无论 而是 还是 '
        '还有 即 则 且'
    ),
    '代词': (
        '这 那 这些 那些 此 该 其 其中 它 他 她 我 你 我们 你们 他们 她们 '
        '自己 本人 大家 对方'
    ),
    '疑问词': (
        '什么 哪些 哪个 哪 哪里 哪儿 怎么 怎样 如何 为什么 为何 何时 多少 几 '
        '是否 能否 可否 是不是 有没有 要不要 哪几种 多久 哪天 哪一天 几点 几场 '
        '哪项 何种 何地 怎么样 什么时候'
    ),
    '系动词': '是 为 系 属于 成为',
    '情态': (
        '可以 可 能 能够 会 应 应该 应当 须 需 需要 必须 要 得 愿意 想 想要'
    ),
    '语气': '吗 呢 吧 啊 呀 嘛 哦 啦 么',
}

S3_CONNECTORS = {
    '否则', '反之', '一方面', '另一方面', '进而', '从而', '及其', '乃至',
    '以便', '以免', '此外', '另外',
}
MANDATORY_S3 = {'怎样', '多久', '哪几种', '是否', '能否', '要不要', '有没有'}

A0_EXPECTED = {
    'dev_doc17_n': 17,
    'dev_hit_any': 14,
    'dev_hit_all': 11,
    'dev_mrr': 0.5343,
    'l0_r10': 72,
    'l0_r50': 79,
    'l0_mrr': 0.640744,
    'l2_any': 61,
    'l2_all': 58,
    'l2_mrr': 0.538125,
    'l2_points': 83,
    'l2_point_total': 109,
    'doc_hit_any': 61,
    'doc_hit_all': 58,
    'doc_hit_mrr': 0.544937,
    'doc_hit_points': 83,
    'doc_hit_point_total': 107,
    'semantics_or': 80,
}


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def load_jsonl(path):
    with open(path, encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def parse_function_groups():
    mapping = {}
    for category, raw in FUNCTION_GROUPS.items():
        for word in raw.split():
            mapping.setdefault(word, []).append(category)
    for word in S3_CONNECTORS:
        mapping.setdefault(word, []).append('连词')
    return mapping


def fts_df(conn, word):
    row = conn.execute('SELECT doc FROM temp.fts_vocab WHERE term=?',
                       (word,)).fetchone()
    return int(row[0]) if row else 0


def build_wordlist():
    started_at = now_iso()
    _i0, server, _h2 = load_runtime()
    category_map = parse_function_groups()
    overlap = set(category_map) & EXCLUDED_CONTENT
    if overlap:
        raise RuntimeError('function/exclusion overlap: ' + ','.join(sorted(overlap)))

    p2_rows = load_jsonl(EVALSET)
    dev_rows = load_jsonl(DEV_PATH)
    token_counts = {'dev': Counter(), 'p2': Counter()}
    token_qids = {'dev': {}, 'p2': {}}
    for split, rows in (('dev', dev_rows), ('p2', p2_rows)):
        for row in rows:
            tokens = server.Q.tokenize(row['query'])
            token_counts[split].update(tokens)
            for token in set(tokens):
                token_qids[split].setdefault(token, set()).add(row['qid'])

    conn = sqlite3.connect('file:' + str(DOC_DB) + '?mode=ro', uri=True)
    try:
        conn.execute('CREATE VIRTUAL TABLE IF NOT EXISTS temp.fts_vocab '
                     'USING fts5vocab(main, fts, row)')
        dfs = {word: fts_df(conn, word) for word in category_map}
    finally:
        conn.close()

    s0 = {'中国人民大学', '人大'}
    s1 = set(s0)
    s2 = set(s0)
    for word, categories in category_map.items():
        if word in EXCLUDED_CONTENT or dfs.get(word, 0) <= 0:
            continue
        if dfs[word] >= 20000:
            s1.add(word)
        if dfs[word] >= 2000:
            s2.add(word)
    s3 = set(s2)
    for word, categories in category_map.items():
        if word in EXCLUDED_CONTENT:
            continue
        if '疑问词' in categories or word in S3_CONNECTORS:
            s3.add(word)
    if not MANDATORY_S3.issubset(s3):
        missing = sorted(MANDATORY_S3 - s3)
        raise RuntimeError('S3 missing mandatory words: ' + ','.join(missing))
    if (s0 | s1 | s2 | s3) & EXCLUDED_CONTENT:
        raise RuntimeError('excluded content term leaked into a variant')

    selected = sorted((s0 | s1 | s2 | s3))
    words = []
    for word in selected:
        dev_qids = token_qids['dev'].get(word, set())
        p2_qids = token_qids['p2'].get(word, set())
        categories = category_map.get(word, ['领域屏蔽词'])
        words.append({
            'word': word,
            'df': int(dfs.get(word, 0)),
            'dev_count': int(token_counts['dev'][word]),
            'p2_count': int(token_counts['p2'][word]),
            'dev_query_count': len(dev_qids),
            'p2_query_count': len(p2_qids),
            'category': '/'.join(categories),
            'affected_queries': len(dev_qids) + len(p2_qids),
            'in_s0': word in s0,
            'in_s1': word in s1,
            'in_s2': word in s2,
            'in_s3': word in s3,
        })

    variants = {
        's0': sorted(s0),
        's1': sorted(s1),
        's2': sorted(s2),
        's3': sorted(s3),
    }
    payload = {
        'schema': 'i1-stopwords-wordlist-v1',
        'generated_at': started_at,
        'source': 'internal curated Chinese function-word categories; no external list',
        'thresholds': {'s1_df_ge': 20000, 's2_df_ge': 2000},
        'excluded_content_terms': sorted(EXCLUDED_CONTENT),
        'mandatory_s3': sorted(MANDATORY_S3),
        'variant_sizes': {name: len(items) for name, items in variants.items()},
        'variants': variants,
        'words': words,
    }
    atomic_write(WORDLIST, json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    return payload


def load_runtime():
    i0 = load_module('i1_i0_baseline', ANSWER / 'i0_baseline.py')
    srv = i0.load_module('i1_rag_server', SERVER_PATH)
    h2 = load_module('i1_h2_eval', ROOT / 'rag/h2/h2_eval.py')
    return i0, srv, h2


def configure_variant(server, target_words):
    target = frozenset(target_words)
    if target & EXCLUDED_CONTENT:
        raise RuntimeError('excluded content term in target variant')
    server.Q.DOMAIN_STOP = target
    for name in ('PLAN_CACHE', 'DF_CACHE', 'SNIPPET_CACHE', 'DATE_CACHE',
                 'PAGE_CLASS_CACHE', 'ENTITY_TEXT_CACHE', 'ENTITY_SCAN_CACHE'):
        cache = getattr(server, name, None)
        if cache is not None and hasattr(cache, 'clear'):
            cache.clear()
    if server.Q.DOMAIN_STOP != target:
        raise AssertionError('DOMAIN_STOP did not switch to target variant')
    return target


def probe_query(server, query):
    conn = server.open_db()
    try:
        original, used, expr, semantics, hits = server.fast_query(conn, query)
    finally:
        conn.close()
    return {
        'original': list(original),
        'used': list(used),
        'expr': expr,
        'semantics': semantics,
        'hits': hits,
        'used_count': len(used),
    }


def offline_search(server, query):
    intent = server.parse_time_intent(query)
    time_active = intent['type'] in (
        'explicit', 'relative', 'current', 'historical_upper', 'since')
    phrase_possible = bool(server.phrase_candidates(query))
    tree_possible = server.entity_tree_query_info(query) is not None
    query_entities = server.extract_query_entities(query)
    entity_active = bool(query_entities.get('degree') or
                         query_entities.get('major'))
    conn = server.open_db()
    try:
        original, used, expr, semantics, hits = server.fast_query(conn, query)
        if not used:
            return {
                'status': 'EMPTY', 'semantics': 'EMPTY', 'used': [],
                'hits': 0, 'result_shas': [], 'first_gold_rank': None,
                'doc_recall_at_10': False, 'doc_recall_at_50': False,
                'doc_mrr_at_10': 0.0, 'dedupe_removed': 0,
            }
        rows = server.Q.search(conn, expr, 50, 3.0, 1.0)
        rows = server.Q.with_final(rows, 0.0)
    finally:
        conn.close()

    pconn = server.open_para()
    try:
        if time_active:
            rows, _changed, _meta = server.rerank_search_docs(
                rows, used, query, pconn, intent, 50)
        if phrase_possible:
            rows, _changed, _meta = server.rerank_search_docs_phrase(
                rows, query, pconn)
        if tree_possible:
            rows, _changed, _meta = server.rerank_search_docs_entity_tree(
                rows, query, pconn, 50)
        if entity_active:
            rows, _changed, _meta = server.rerank_search_docs_entities(
                rows, query, pconn, 50)
        rows, dedupe_meta = server.dedupe_search_rows(rows, pconn)
    finally:
        pconn.close()

    result_shas = []
    seen = set()
    for row in rows:
        sha1 = row[0]
        if sha1 in seen:
            continue
        seen.add(sha1)
        result_shas.append(sha1)
        if len(result_shas) >= 50:
            break
    return {
        'status': 'ok', 'semantics': semantics, 'used': list(used),
        'hits': hits, 'result_shas': result_shas,
        'dedupe_removed': int(dedupe_meta.get('removed') or 0),
    }


def first_rank(values, gold):
    gold = set(gold or [])
    return next((index for index, value in enumerate(values, 1)
                 if value in gold), None)


def compact_l2(result):
    if not isinstance(result, dict):
        return {'status': 'error', 'error': repr(result)}
    return {
        'status': result.get('status'),
        'semantics': result.get('semantics'),
        'hits': result.get('hits'),
        'pool_size': result.get('pool_size'),
        'error': result.get('error'),
        'hit_any': bool(result.get('hit_any')),
        'hit_all': bool(result.get('hit_all')),
        'mrr': float(result.get('mrr') or 0.0),
        'point_hits': int(result.get('point_hits') or 0),
        'point_total': int(result.get('point_total') or 0),
        'top5': [{key: row.get(key) for key in
                  ('rank', 'para_id', 'sha1', 'doc_rank')}
                 for row in (result.get('top5') or [])],
        'point_diagnostics': result.get('point_diagnostics') or [],
    }


def dev_gold(server, h2_module, query, candidate):
    conn = sqlite3.connect('file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True)
    conn.execute('PRAGMA query_only=ON')
    try:
        rows = conn.execute(
            'SELECT para_id,text,char_start,char_end FROM para '
            'WHERE sha1=? ORDER BY para_id', (candidate['sha1'],)).fetchall()
        spans = []
        for index, point in enumerate(query.get('key_points') or []):
            hit = h2_module.find_span_in_paragraphs(point, rows)
            if hit is None and index < len(query.get('evidence_snippets') or []):
                hit = h2_module.find_span_in_paragraphs(
                    query['evidence_snippets'][index], rows)
            spans.append(hit)
    finally:
        conn.close()
    gold_ids, gold_spans = [], []
    for index, hit in enumerate(spans):
        if hit is None:
            gold_ids.append(-(index + 1))
            gold_spans.append(None)
        else:
            start, end, para_id = hit
            gold_ids.append(para_id)
            gold_spans.append({'para_id': para_id, 'start': start, 'end': end})
    return gold_ids, gold_spans


def h8_probe(server, query, candidate, target_words):
    original = server.Q.tokenize(query)
    reference_removed = {'以', '什么', '，', '？'}
    reference_used = [term for term in original if term not in reference_removed]
    actual_used = [term for term in original if term not in target_words] or list(original)
    gold_sha = candidate['sha1']
    conn = server.open_db()
    try:
        def measure(used):
            if not used:
                return {'count': 0, 'gold_rank_top1000': None}
            expr = ' '.join(server.Q.quote(term) for term in used)
            count = server.Q.count_hits(conn, expr)
            rows = server.Q.search(conn, expr, 1000, 3.0, 1.0)
            rank = next((index for index, row in enumerate(rows, 1)
                         if row[0] == gold_sha), None)
            return {'count': count, 'gold_rank_top1000': rank}
        reference = measure(reference_used)
        actual = measure(actual_used)
    finally:
        conn.close()
    path_matches = (actual['count'] == 839 and
                    actual['gold_rank_top1000'] == 51 and
                    [term for term in actual_used if term.isalnum()] ==
                    [term for term in reference_used if term.isalnum()])
    return {
        'original': original,
        'reference_removed': sorted(reference_removed),
        'reference_used': reference_used,
        'reference': reference,
        'variant_used': actual_used,
        'variant': actual,
        'matches_h8_reference': path_matches,
        'path_difference': None if path_matches else (
            'variant path differs from H8 reference; dev-018 remains a miss, '
            'but this variant is not credited as an H8 reproduction'),
    }


def worker_main(args):
    wordlist = json.loads(Path(args.wordlist).read_text(encoding='utf-8'))
    variant = args.worker
    if variant not in wordlist['variants']:
        raise SystemExit('unknown variant: ' + variant)
    i0, server, h2 = load_runtime()
    target = configure_variant(server, wordlist['variants'][variant])
    p2_rows = load_jsonl(EVALSET)
    dev_rows = load_jsonl(DEV_PATH)
    with open(CAND_PATH, encoding='utf-8', newline='') as handle:
        candidates = {row['candidate_id']: row for row in csv.DictReader(handle)}

    started_at = now_iso()
    started = time.perf_counter()
    p2_records, dev_records, errors = [], [], []
    for index, row in enumerate(p2_rows, 1):
        record = {
            'qid': row['qid'], 'query': row['query'],
            'category': row['category'], 'answerable': bool(row['answerable']),
            'gold_sha1': row.get('gold_sha1') or [],
            'gold_para_ids': row.get('gold_para_ids') or [],
        }
        try:
            probe = probe_query(server, row['query'])
            record['probe'] = probe
            if row['answerable']:
                layer1 = offline_search(server, row['query'])
                layer1['first_gold_rank'] = first_rank(
                    layer1.get('result_shas') or [], row['gold_sha1'])
                rank = layer1['first_gold_rank']
                layer1['doc_recall_at_10'] = bool(rank and rank <= 10)
                layer1['doc_recall_at_50'] = bool(rank and rank <= 50)
                layer1['doc_mrr_at_10'] = (
                    round(1.0 / rank, 6) if rank and rank <= 10 else 0.0)
                layer2_raw = i0.offline_top5(
                    server, row['query'], row['gold_para_ids'],
                    row.get('gold_spans') or [], row.get('key_points') or [],
                    row.get('evidence_snippets') or [])
                layer2 = compact_l2(layer2_raw)
                layer2['first_gold_rank'] = first_rank(
                    [item.get('para_id') for item in layer2['top5']],
                    row.get('gold_para_ids') or [])
                record['layer1'] = layer1
                record['layer2'] = layer2
            else:
                record['refusal_offline'] = {
                    'semantics': probe['semantics'],
                    'used_count': probe['used_count'],
                }
        except Exception as exc:
            error = f'{type(exc).__name__}: {exc}'
            errors.append({'layer': 'p2', 'qid': row['qid'], 'error': error,
                           'traceback': traceback.format_exc()})
            record['error'] = error
        p2_records.append(record)
        if index % 20 == 0:
            print(f'[{variant}] p2 {index}/100', flush=True)

    for index, row in enumerate(dev_rows, 1):
        if not row['answerable']:
            continue
        candidate = candidates.get(row.get('source_candidate_id'))
        if candidate is None:
            error = f"missing candidate: {row.get('source_candidate_id')}"
            errors.append({'layer': 'dev_setup', 'qid': row['qid'], 'error': error})
            dev_records.append({'qid': row['qid'], 'query': row['query'],
                                'error': error})
            continue
        record = {'qid': row['qid'], 'query': row['query'],
                  'gold_sha1': [candidate['sha1']]}
        try:
            probe = probe_query(server, row['query'])
            gold_ids, gold_spans = dev_gold(server, h2, row, candidate)
            layer1 = offline_search(server, row['query'])
            layer1['first_gold_rank'] = first_rank(
                layer1.get('result_shas') or [], [candidate['sha1']])
            rank = layer1['first_gold_rank']
            layer1['doc_recall_at_10'] = bool(rank and rank <= 10)
            layer1['doc_recall_at_50'] = bool(rank and rank <= 50)
            layer1['doc_mrr_at_10'] = (
                round(1.0 / rank, 6) if rank and rank <= 10 else 0.0)
            layer2 = compact_l2(i0.offline_top5(
                server, row['query'], gold_ids, gold_spans,
                row.get('key_points') or [], row.get('evidence_snippets') or []))
            layer2['first_gold_rank'] = first_rank(
                [item.get('para_id') for item in layer2['top5']], gold_ids)
            record.update({'probe': probe, 'layer1': layer1, 'layer2': layer2,
                           'gold_para_ids': gold_ids})
            if row['qid'] == 'dev-018':
                record['h8'] = h8_probe(
                    server, row['query'], candidate, target)
        except Exception as exc:
            error = f'{type(exc).__name__}: {exc}'
            errors.append({'layer': 'dev', 'qid': row['qid'], 'error': error,
                           'traceback': traceback.format_exc()})
            record['error'] = error
        dev_records.append(record)
        print(f'[{variant}] dev {index}/18 {row["qid"]}', flush=True)

    payload = {
        'variant': variant,
        'words_sha256': sha256_text('\n'.join(sorted(target)) + '\n'),
        'word_count': len(target),
        'started_at': started_at,
        'finished_at': now_iso(),
        'duration_seconds': round(time.perf_counter() - started, 3),
        'p2': p2_records,
        'dev': dev_records,
        'errors': errors,
    }
    atomic_write(args.worker_out,
                 json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'variant': variant, 'word_count': len(target),
                      'errors': len(errors),
                      'seconds': payload['duration_seconds']},
                     ensure_ascii=False), flush=True)


def para_metrics(rows):
    valid = [row for row in rows
             if (row.get('layer2') or {}).get('status') == 'ok']
    n = len(valid)
    hits = sum(row['layer2']['hit_any'] for row in valid)
    alls = sum(row['layer2']['hit_all'] for row in valid)
    points = sum(row['layer2']['point_hits'] for row in valid)
    total = sum(row['layer2']['point_total'] for row in valid)
    return {
        'n': len(rows),
        'valid_n': n,
        'hit_any': hits,
        'hit_all': alls,
        'mrr': round(sum(row['layer2']['mrr'] for row in valid) / n, 6)
        if n else None,
        'point_hits': points,
        'point_total': total,
        'error_qids': [row['qid'] for row in rows
                       if (row.get('layer2') or {}).get('status') != 'ok'],
    }


def doc_metrics(answerable):
    n = len(answerable)
    ranks = [(row.get('layer1') or {}).get('first_gold_rank')
             for row in answerable]
    return {
        'n': n,
        'recall_at_10': sum(bool(rank and rank <= 10) for rank in ranks),
        'recall_at_50': sum(bool(rank and rank <= 50) for rank in ranks),
        'mrr_at_10': round(sum(1.0 / rank if rank and rank <= 10 else 0.0
                               for rank in ranks) / n, 6) if n else None,
        'fail_qids_50': [row['qid'] for row, rank in zip(answerable, ranks)
                         if not rank],
    }


def semantics_summary(records):
    counts = Counter((row.get('probe') or {}).get('semantics', 'ERROR')
                     for row in records)
    used = [(row.get('probe') or {}).get('used_count', 0) for row in records]
    return {
        'n': len(records),
        'AND': counts.get('AND', 0),
        'OR': counts.get('OR', 0),
        'EMPTY': counts.get('EMPTY', 0),
        'ERROR': counts.get('ERROR', 0),
        'used_mean': round(statistics.fmean(used), 6) if used else None,
    }


def summarize_worker(payload):
    p2 = payload['p2']
    answerable = [row for row in p2 if row['answerable'] and 'layer1' in row]
    refusals = [row for row in p2 if not row['answerable']]
    doc_hit = [row for row in answerable
               if (row.get('layer1') or {}).get('doc_recall_at_50')]
    by_stratum = {}
    for name in STRATA:
        if name == '超语料':
            group = refusals
            by_stratum[name] = {
                'n': len(group),
                'semantics': semantics_summary(group),
                'empty_qids': [row['qid'] for row in group
                               if (row.get('probe') or {}).get('semantics') == 'EMPTY'],
            }
            continue
        group = [row for row in answerable if row['category'] == name]
        failures = Counter()
        for row in group:
            if not (row.get('layer1') or {}).get('doc_recall_at_50'):
                failures['doc_miss'] += 1
            elif not (row.get('layer2') or {}).get('hit_any'):
                failures['para_miss'] += 1
        by_stratum[name] = {
            'n': len(group),
            'doc': doc_metrics(group),
            'para': para_metrics(group),
            'failure_counts': {label: failures.get(label, 0)
                               for label in FAILURE_LABELS},
        }

    dev_rows = [row for row in payload['dev'] if 'layer1' in row]
    dev_doc17 = [row for row in dev_rows
                 if (row.get('layer1') or {}).get('doc_recall_at_50')]
    dev18 = [row for row in dev_rows]
    dev_any = sum((row.get('layer2') or {}).get('hit_any') for row in dev_doc17)
    dev_all = sum((row.get('layer2') or {}).get('hit_all') for row in dev_doc17)
    dev_mrr = round(sum((row.get('layer2') or {}).get('mrr', 0.0)
                        for row in dev_doc17) / len(dev_doc17), 6) \
        if dev_doc17 else None
    return {
        'word_count': payload['word_count'],
        'words_sha256': payload['words_sha256'],
        'duration_seconds': payload['duration_seconds'],
        'dev': {
            'n_doc17': len(dev_doc17),
            'hit_any': dev_any,
            'hit_all': dev_all,
            'mrr': dev_mrr,
            'n18': len(dev18),
            'all18_hit_any': sum((row.get('layer2') or {}).get('hit_any')
                                 for row in dev18),
            'all18_hit_all': sum((row.get('layer2') or {}).get('hit_all')
                                 for row in dev18),
            'all18_mrr': round(sum((row.get('layer2') or {}).get('mrr', 0.0)
                                   for row in dev18) / len(dev18), 6)
            if dev18 else None,
            'rows': [{key: row.get(key) for key in
                      ('qid', 'query', 'gold_sha1', 'gold_para_ids',
                       'layer1', 'layer2', 'h8', 'error')}
                     for row in dev18],
        },
        'layer1': doc_metrics(answerable),
        'layer2_all80': para_metrics(answerable),
        'layer2_doc_hit': para_metrics(doc_hit),
        'by_stratum': by_stratum,
        'semantics_answerable': semantics_summary(answerable),
        'semantics_all100': semantics_summary(p2),
        'semantics_refusal': semantics_summary(refusals),
        'refusal': {
            'n': len(refusals),
            'empty': sum((row.get('probe') or {}).get('semantics') == 'EMPTY'
                         for row in refusals),
            'empty_qids': [row['qid'] for row in refusals
                           if (row.get('probe') or {}).get('semantics') == 'EMPTY'],
        },
        'errors': payload.get('errors') or [],
        'dev018_h8': next((row.get('h8') for row in payload['dev']
                           if row['qid'] == 'dev-018'), None),
        '_answerable': answerable,
    }


def canonical_worker(payload):
    summary = summarize_worker(payload)
    return {
        'variant': payload['variant'],
        'word_count': payload['word_count'],
        'words_sha256': payload['words_sha256'],
        'dev': {key: value for key, value in summary['dev'].items()
                if key != 'rows'},
        'dev_rows': summary['dev']['rows'],
        'layer1': summary['layer1'],
        'layer2_all80': summary['layer2_all80'],
        'layer2_doc_hit': summary['layer2_doc_hit'],
        'by_stratum': summary['by_stratum'],
        'semantics_answerable': summary['semantics_answerable'],
        'semantics_all100': summary['semantics_all100'],
        'semantics_refusal': summary['semantics_refusal'],
        'errors': summary['errors'],
    }


def a0_checks(s0_summary):
    dev = s0_summary['dev']
    l1 = s0_summary['layer1']
    l2 = s0_summary['layer2_all80']
    dh = s0_summary['layer2_doc_hit']
    sem = s0_summary['semantics_answerable']
    checks = {
        'dev_doc17_n': dev['n_doc17'] == A0_EXPECTED['dev_doc17_n'],
        'dev_hit_any': dev['hit_any'] == A0_EXPECTED['dev_hit_any'],
        'dev_hit_all': dev['hit_all'] == A0_EXPECTED['dev_hit_all'],
        'dev_mrr': round(dev['mrr'], 4) == A0_EXPECTED['dev_mrr'],
        'l0_r10': l1['recall_at_10'] == A0_EXPECTED['l0_r10'],
        'l0_r50': l1['recall_at_50'] == A0_EXPECTED['l0_r50'],
        'l0_mrr': round(l1['mrr_at_10'], 6) == A0_EXPECTED['l0_mrr'],
        'l2_any': l2['hit_any'] == A0_EXPECTED['l2_any'],
        'l2_all': l2['hit_all'] == A0_EXPECTED['l2_all'],
        'l2_mrr': round(l2['mrr'], 6) == A0_EXPECTED['l2_mrr'],
        'l2_points': (l2['point_hits'], l2['point_total']) ==
                     (A0_EXPECTED['l2_points'], A0_EXPECTED['l2_point_total']),
        'doc_hit_any': dh['hit_any'] == A0_EXPECTED['doc_hit_any'],
        'doc_hit_all': dh['hit_all'] == A0_EXPECTED['doc_hit_all'],
        'doc_hit_mrr': round(dh['mrr'], 6) == A0_EXPECTED['doc_hit_mrr'],
        'doc_hit_points': (dh['point_hits'], dh['point_total']) ==
                          (A0_EXPECTED['doc_hit_points'],
                           A0_EXPECTED['doc_hit_point_total']),
        'semantics_or': sem['OR'] == A0_EXPECTED['semantics_or'],
    }
    return {'pass': all(checks.values()), 'checks': checks,
            'expected': A0_EXPECTED}


def load_i0_http_refusal():
    if not I0_JSON.exists():
        return {'available': False, 'http_200': None, 'n': None}
    payload = json.loads(I0_JSON.read_text(encoding='utf-8'))
    refusal = payload['aggregates']['refusal']['layer1_refusal']
    return {'available': True, 'http_200': refusal['http_200'],
            'n': refusal['n'], 'source': str(I0_JSON)}


def gate_summary(summary, baseline, http_refusal):
    dev = summary['dev']
    l1 = summary['layer1']
    l2 = summary['layer2_all80']
    dh = summary['layer2_doc_hit']
    b2 = baseline['layer2_all80']
    bdh = baseline['layer2_doc_hit']
    core = {
        'dev_any_ge_14': dev['hit_any'] >= 14,
        'dev_all_ge_11': dev['hit_all'] >= 11,
        'dev_mrr_ge_0.5343': round(dev['mrr'], 4) >= 0.5343,
        'l0_r10_ge_72': l1['recall_at_10'] >= 72,
        'l0_r50_ge_79': l1['recall_at_50'] >= 79,
        'l0_mrr_ge_0.640744': round(l1['mrr_at_10'], 6) >= 0.640744,
        'l2_any_ge_61': l2['hit_any'] >= 61,
        'l2_all_ge_58': l2['hit_all'] >= 58,
        'l2_mrr_ge_0.538125': round(l2['mrr'], 6) >= 0.538125,
        'l2_points_ge_83_of_109': (l2['point_hits'] >= 83 and
                                   l2['point_total'] >= 109),
        'doc_hit_any_ge_61': dh['hit_any'] >= 61,
        'doc_hit_all_ge_58': dh['hit_all'] >= 58,
        'doc_hit_mrr_ge_0.544937': round(dh['mrr'], 6) >= 0.544937,
        'doc_hit_points_ge_83_of_107': (dh['point_hits'] >= 83 and
                                        dh['point_total'] >= 107),
    }
    strata = {}
    for name in STRATA[:4]:
        current = summary['by_stratum'][name]['para']['hit_any']
        base = baseline['by_stratum'][name]['para']['hit_any']
        strata[name] = {'current': current, 'baseline': base,
                        'not_down': current >= base}
    no_new_empty = (summary['refusal']['empty'] <= baseline['refusal']['empty'])
    http_ok = bool(http_refusal.get('available') and
                   http_refusal.get('http_200') == http_refusal.get('n') == 20)
    core_pass = all(core.values()) and no_new_empty and http_ok
    strata_pass = all(item['not_down'] for item in strata.values())
    return {
        'core_checks': core,
        'core_pass': core_pass,
        'strata': strata,
        'strata_pass': strata_pass,
        'no_new_empty': no_new_empty,
        'http_refusal_200_20': http_ok,
        'pass': bool(core_pass and strata_pass),
        'pending_user_adjudication': bool(core_pass and not strata_pass),
    }


def rank_or_none(value):
    return 999 if value is None else int(value)


def compare_variant(baseline, variant):
    base_rows = {row['qid']: row for row in baseline['_answerable']}
    flips = []
    degradations = []
    for row in variant['_answerable']:
        old = base_rows.get(row['qid'])
        if old is None:
            continue
        old_sem = (old.get('probe') or {}).get('semantics')
        new_sem = (row.get('probe') or {}).get('semantics')
        old_doc = (old.get('layer1') or {}).get('first_gold_rank')
        new_doc = (row.get('layer1') or {}).get('first_gold_rank')
        old_l2 = (old.get('layer2') or {}).get('first_gold_rank')
        new_l2 = (row.get('layer2') or {}).get('first_gold_rank')
        old_mrr = (old.get('layer2') or {}).get('mrr', 0.0)
        new_mrr = (row.get('layer2') or {}).get('mrr', 0.0)
        if old_sem == 'OR' and new_sem == 'AND':
            flips.append({
                'qid': row['qid'], 'category': row['category'],
                'old_semantics': old_sem, 'new_semantics': new_sem,
                'old_doc_rank': old_doc, 'new_doc_rank': new_doc,
                'old_l2_rank': old_l2, 'new_l2_rank': new_l2,
                'old_l2_mrr': old_mrr, 'new_l2_mrr': new_mrr,
            })
        loss = ((old_mrr - new_mrr) * 10.0 +
                (rank_or_none(new_doc) - rank_or_none(old_doc)) / 50.0 +
                (rank_or_none(new_l2) - rank_or_none(old_l2)) / 10.0)
        if loss > 0:
            degradations.append({
                'qid': row['qid'], 'category': row['category'],
                'loss': round(loss, 6),
                'old_doc_rank': old_doc, 'new_doc_rank': new_doc,
                'old_l2_rank': old_l2, 'new_l2_rank': new_l2,
                'old_l2_mrr': old_mrr, 'new_l2_mrr': new_mrr,
            })
    degradations.sort(key=lambda item: (-item['loss'], item['qid']))
    return {'or_to_and': flips, 'top_degradations': degradations[:3]}


def report_variant_line(label, summary, gate, comparison, h8):
    dev = summary['dev']
    l1 = summary['layer1']
    l2 = summary['layer2_all80']
    dh = summary['layer2_doc_hit']
    sem = summary['semantics_answerable']
    strata = [summary['by_stratum'][name]['para']['hit_any']
              for name in STRATA[:4]]
    base_strata = gate.get('_base_strata') or strata
    deltas = [new - old for new, old in zip(strata, base_strata)]
    top = ', '.join(
        f'{item["qid"]}:doc{item["old_doc_rank"]}→{item["new_doc_rank"]},'
        f'l2:{item["old_l2_rank"]}→{item["new_l2_rank"]}'
        for item in comparison['top_degradations']) or 'none'
    h8_text = 'na'
    if h8:
        if label == 'S0':
            h8_text = (f'ref51={h8["reference"]["gold_rank_top1000"]},'
                       'baseline_act=None')
        else:
            h8_text = (f'ref51={h8["reference"]["gold_rank_top1000"]},'
                       f'act={h8["variant"]["gold_rank_top1000"]},'
                       f'match={h8["matches_h8_reference"]}')
    if gate['pass']:
        state = 'PASS'
    elif gate['pending_user_adjudication']:
        drops = [f'{name}{item["current"] - item["baseline"]:+d}'
                 for name, item in gate.get('strata', {}).items()
                 if not item['not_down']]
        state = 'PENDING(' + ','.join(drops) + ')'
    else:
        failed = [name for name, ok in gate.get('core_checks', {}).items()
                  if not ok]
        state = 'FAIL(' + ','.join(failed) + ')'
    lines = [
        f'{label}｜词表 {summary["word_count"]}｜dev doc17 any/all/MRR '
        f'{dev["hit_any"]}/{dev["hit_all"]}/{dev["mrr"]:.4f}（18: '
        f'{dev["all18_hit_any"]}/{dev["all18_hit_all"]}/{dev["all18_mrr"]:.4f}）'
        f'｜p2 L0 R@10/R@50/MRR {l1["recall_at_10"]}/{l1["recall_at_50"]}/'
        f'{l1["mrr_at_10"]:.6f}｜{state}',
        f'{label}｜L2 all any/all/MRR/pt {l2["hit_any"]}/{l2["hit_all"]}/'
        f'{l2["mrr"]:.6f}/{l2["point_hits"]}/{l2["point_total"]}｜doc_hit '
        f'{dh["hit_any"]}/{dh["hit_all"]}/{dh["mrr"]:.6f}/'
        f'{dh["point_hits"]}/{dh["point_total"]}｜五类 any '
        f'{"/".join(map(str, strata))}/0（Δ{"+".join(map(str, deltas))}）',
        f'{label}｜sem AND/OR/EMPTY {sem["AND"]}/{sem["OR"]}/{sem["EMPTY"]}'
        f'｜used μ {sem["used_mean"]:.2f}｜OR→AND '
        f'{len(comparison["or_to_and"])}｜降Top3 {top}｜H8 {h8_text}',
    ]
    return lines


def make_report(result):
    lines = [result['conclusion']]
    for label in ('S0', 'S1', 'S2', 'S3'):
        summary = result['variants'][label]['summary']
        gate = result['variants'][label]['gate']
        comparison = result['variants'][label]['comparison']
        h8 = summary.get('dev018_h8')
        lines.extend(report_variant_line(label, summary, gate, comparison, h8))
    lines.append(result['decision'])
    lines.append(
        '复跑：~/search3_venv/bin/python -B rag/answer/i1_stopwords.py '
        '--evalset rag/answer/p2_evalset.jsonl --variants s0,s1,s2,s3 '
        '--out rag/answer/i1_stopwords.json '
        '--report rag/answer/i1_stopwords_report.md')
    return '\n'.join(lines) + '\n'


def run_worker(label):
    tmp = ANSWER / f'.i1_worker_{label}.json.tmp'
    if tmp.exists():
        tmp.unlink()
    command = [
        sys.executable, '-B', str(Path(__file__).resolve()),
        '--worker', label,
        '--wordlist', str(WORDLIST),
        '--worker-out', str(tmp),
    ]
    print(f'[{label}] start', flush=True)
    completed = subprocess.run(
        command, cwd=ROOT, text=True, capture_output=True,
        env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    if completed.stdout:
        print(completed.stdout.rstrip(), flush=True)
    if completed.stderr:
        print(completed.stderr.rstrip(), file=sys.stderr, flush=True)
    if completed.returncode != 0:
        raise RuntimeError(f'worker {label} failed rc={completed.returncode}: '
                           f'{completed.stderr[-2000:]}')
    if not tmp.exists():
        raise RuntimeError(f'worker {label} did not create {tmp}')
    payload = json.loads(tmp.read_text(encoding='utf-8'))
    tmp.unlink()
    return payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--evalset', default=str(EVALSET))
    parser.add_argument('--variants', default='s0,s1,s2,s3')
    parser.add_argument('--out', default=str(OUT_JSON))
    parser.add_argument('--report', default=str(OUT_REPORT))
    parser.add_argument('--worker')
    parser.add_argument('--wordlist', default=str(WORDLIST))
    parser.add_argument('--worker-out')
    args = parser.parse_args()
    if args.worker:
        worker_main(args)
        return
    if Path(args.evalset).resolve() != EVALSET.resolve():
        raise SystemExit(f'Phase A only accepts frozen eval set: {EVALSET}')

    started_at = now_iso()
    started = time.perf_counter()
    wordlist_payload = build_wordlist()
    wordlist_sha = sha256_file(WORDLIST)
    http_refusal = load_i0_http_refusal()
    requested = [item.strip().lower() for item in args.variants.split(',')
                 if item.strip()]

    s0_a = run_worker('s0')
    s0_b = run_worker('s0')
    s0_a_canon = canonical_worker(s0_a)
    s0_b_canon = canonical_worker(s0_b)
    s0_identical = (s0_a_canon == s0_b_canon)
    s0_summary = summarize_worker(s0_a)
    a0 = a0_checks(s0_summary)
    if not s0_identical or not a0['pass']:
        failure = {
            'meta': {
                'started_at': started_at, 'finished_at': now_iso(),
                'server_sha256': sha256_file(SERVER_PATH),
                'index_sha256': sha256_file(INDEX_PATH),
                'evalset_sha256': sha256_file(EVALSET),
                'wordlist_sha256': wordlist_sha,
            },
            'a0': a0,
            's0_repeat_identical': s0_identical,
            's0_a': s0_summary,
            'raw_errors': s0_a.get('errors') or [],
            'conclusion': ('I1 Phase A 停止：S0 首两次不一致' if not s0_identical
                           else 'I1 Phase A 停止：离线入口与 I0 不等价'),
        }
        atomic_write(Path(args.out),
                     json.dumps(failure, ensure_ascii=False, indent=2) + '\n')
        atomic_write(Path(args.report), failure['conclusion'] + '\n')
        raise SystemExit(2)

    workers = {'S0': s0_a}
    for label in requested:
        if label == 's0':
            continue
        if label not in ('s1', 's2', 's3'):
            raise SystemExit('unknown variant in --variants: ' + label)
        workers[label.upper()] = run_worker(label)

    s0_c = run_worker('s0')
    s0_c_canon = canonical_worker(s0_c)
    s0_end_identical = (s0_a_canon == s0_c_canon)
    if not s0_end_identical:
        failure = {
            'meta': {
                'started_at': started_at, 'finished_at': now_iso(),
                'server_sha256': sha256_file(SERVER_PATH),
                'index_sha256': sha256_file(INDEX_PATH),
                'evalset_sha256': sha256_file(EVALSET),
                'wordlist_sha256': wordlist_sha,
            },
            'a0': a0,
            's0_repeat_identical': s0_identical,
            's0_end_identical': False,
            's0_a': s0_summary,
            's0_end': summarize_worker(s0_c),
            'raw_errors': (s0_a.get('errors') or []) + (s0_c.get('errors') or []),
            'conclusion': 'I1 Phase A 停止：S0 首尾不一致，harness 不可信',
        }
        atomic_write(Path(args.out),
                     json.dumps(failure, ensure_ascii=False, indent=2) + '\n')
        atomic_write(Path(args.report), failure['conclusion'] + '\n')
        raise SystemExit(2)

    summaries = {}
    variants_out = {}
    baseline = s0_summary
    for label, payload in workers.items():
        summary = summarize_worker(payload)
        summaries[label] = summary
        if label == 'S0':
            gate = {
                'pass': bool(a0['pass']),
                'pending_user_adjudication': False,
                'core_pass': bool(a0['pass']),
                'core_checks': a0['checks'],
                'strata': {},
                'strata_pass': True,
                'no_new_empty': True,
                'http_refusal_200_20': True,
            }
        else:
            gate = gate_summary(summary, baseline, http_refusal)
            gate['_base_strata'] = [
                baseline['by_stratum'][name]['para']['hit_any']
                for name in STRATA[:4]]
        comparison = (compare_variant(baseline, summary)
                      if label != 'S0' else {'or_to_and': [], 'top_degradations': []})
        variants_out[label] = {
            'summary': summary,
            'gate': gate,
            'comparison': comparison,
        }

    passing = [label for label in ('S1', 'S2', 'S3')
               if label in variants_out and variants_out[label]['gate']['pass']]
    pending = [label for label in ('S1', 'S2', 'S3')
               if label in variants_out and
               variants_out[label]['gate']['pending_user_adjudication']]
    selected = passing[0] if passing else None
    if selected:
        conclusion = f'I1 结论：{selected} 全门通过，Phase A 胜出（保守优先）。'
        decision = (f'决策：建议 Phase B 仅候选 {selected}；尚未授权改运行副本，'
                    f'当前 rag/current 未动。')
    elif pending:
        conclusion = ('I1 结论：无变体可自行过门；'
                      f'{"/".join(pending)} 仅因分层 -1 待裁决。')
        decision = ('决策：提交用户裁决分层下降；不进入 Phase B、不改运行副本、'
                    '不调阈值补偿。')
    else:
        conclusion = 'I1 结论：S1/S2/S3 均未过门，Phase A 判负。'
        decision = '决策：I1 判负；不动运行副本、不调阈值补偿。'

    all_errors = []
    for label, payload in workers.items():
        for error in payload.get('errors') or []:
            all_errors.append({'variant': label, **error})
    meta = {
        'started_at': started_at,
        'finished_at': now_iso(),
        'duration_seconds': round(time.perf_counter() - started, 3),
        'mode': 'phase_a_offline_no_server',
        'port': None,
        'server_sha256': sha256_file(SERVER_PATH),
        'index_sha256': sha256_file(INDEX_PATH),
        'evalset_sha256': sha256_file(EVALSET),
        'evalset_file': str(EVALSET),
        'wordlist_sha256': wordlist_sha,
        'wordlist_file': str(WORDLIST),
        'version': summaries['S0'].get('version'),
        'model': None,
        'a0': a0,
        's0_repeat_identical': s0_identical,
        's0_end_identical': s0_end_identical,
        'http_refusal_i0_archive': http_refusal,
        'constraints': {
            'current_modified': False,
            'test_read': False,
            'server_started': False,
            'tmp_used': False,
            'sha256sums_created': False,
            'stage_dir_created': False,
        },
    }
    result = {
        'meta': meta,
        'wordlist': {
            'path': str(WORDLIST),
            'sha256': wordlist_sha,
            'variant_sizes': wordlist_payload['variant_sizes'],
            'excluded_content_terms': wordlist_payload['excluded_content_terms'],
        },
        'conclusion': conclusion,
        'decision': decision,
        'selected_variant': selected,
        'pending_user_adjudication': pending,
        'variants': variants_out,
        'raw_errors': all_errors,
        'per_query': {
            label: {
                'p2': payload['p2'],
                'dev': payload['dev'],
            }
            for label, payload in workers.items()
        },
    }
    report = make_report(result)
    atomic_write(Path(args.out), json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    atomic_write(Path(args.report), report)
    print(report, flush=True)
    print(json.dumps({
        'out': args.out, 'report': args.report,
        'selected_variant': selected,
        'pending_user_adjudication': pending,
        'a0_pass': a0['pass'],
        's0_repeat_identical': s0_identical,
        's0_end_identical': s0_end_identical,
        'raw_errors': len(all_errors),
    }, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
