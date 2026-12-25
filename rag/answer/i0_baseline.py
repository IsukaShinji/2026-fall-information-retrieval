#!/usr/bin/env python3
"""I0: read-only three-layer baseline over the frozen 100-query eval set.

Layer 1 calls the online /search endpoint at top=50.
Layer 2 replays the current /ask paragraph-rerank chain in-process and samples
before citation dedupe / adjacent expansion.
Layer 3 calls /ask serially, keeps the first result as the primary result,
retries an initial degraded result exactly once, and reports that retry
separately. No production file or index is modified.
"""

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import statistics
import sys
import time
import traceback
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True


ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER_DIR = ROOT / 'rag/answer'
CURRENT = ROOT / 'rag/current'
EVAL_PATH = ANSWER_DIR / 'p2_evalset.jsonl'
DEV_PATH = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
RUNTIME_SERVER = Path.home() / 'search3_work/rag/app/server.py'
RUNTIME_INDEX = Path.home() / 'search3_work/rag/app/static/index.html'
OUT_JSON = ANSWER_DIR / 'i0_baseline.json'
OUT_REPORT = ANSWER_DIR / 'i0_baseline_report.md'
BASE_URL = 'http://127.0.0.1:8765'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
STRATA = ('招生报名', '课程培养', '时间通知', '复合长句', '超语料')
FAILURE_LABELS = (
    'doc_miss', 'para_miss', 'chunk_or_dedupe_loss', 'over_refusal',
    'generation_incomplete', 'judge_degraded', 'under_refusal',
)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_jsonl(path):
    with open(path, encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def require_llm_env():
    required = ('RAG_LLM_API_KEY', 'RAG_LLM_BASE_URL', 'RAG_LLM_MODEL')
    missing = [name for name in required if not os.environ.get(name)]
    if not (os.environ.get('RAG_LLM_JUDGE_BASE_URL') or
            os.environ.get('RAG_LLM_BASE_URL')):
        missing.append('RAG_LLM_JUDGE_BASE_URL|RAG_LLM_BASE_URL')
    if not os.environ.get('RAG_LLM_JUDGE_MODEL'):
        missing.append('RAG_LLM_JUDGE_MODEL')
    if missing:
        raise SystemExit('missing shell env: ' + ', '.join(missing) +
                         '; run: set -a; . ~/.config/rag_llm.env; set +a')


def normalize_text(value):
    value = unicodedata.normalize('NFKC', str(value or ''))
    return re.sub(r'\s+', '', value)


def http_json(url, timeout):
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    started = time.perf_counter()
    try:
        with OPENER.open(request, timeout=timeout) as response:
            body = response.read()
            status = response.status
            error = None
    except urllib.error.HTTPError as exc:
        body = exc.read()
        status = exc.code
        error = f'HTTPError: {exc}'
    except Exception as exc:
        return None, None, (time.perf_counter() - started) * 1000, \
            f'{type(exc).__name__}: {exc}'
    elapsed = (time.perf_counter() - started) * 1000
    try:
        obj = json.loads(body.decode('utf-8'))
    except Exception as exc:
        snippet = body[:500].decode('utf-8', errors='replace')
        return status, None, elapsed, \
            f'invalid_json: {type(exc).__name__}: {exc}; body={snippet!r}'
    return status, obj, elapsed, error


def search_once(query, base_url, timeout):
    path = '/search?' + urllib.parse.urlencode({'q': query, 'top': 50})
    status, obj, elapsed, error = http_json(base_url + path, timeout)
    return {
        'http_status': status,
        'response': obj,
        'client_ms': round(elapsed, 3),
        'client_error': error,
    }


def ask_once(query, base_url, timeout):
    path = '/ask?' + urllib.parse.urlencode({'q': query})
    status, obj, elapsed, error = http_json(base_url + path, timeout)
    return {
        'http_status': status,
        'response': obj,
        'client_ms': round(elapsed, 3),
        'client_error': error,
    }


def search_metrics(item):
    response = item.get('response') or {}
    results = response.get('results') if isinstance(response, dict) else []
    results = results if isinstance(results, list) else []
    ranks = []
    for pos, result in enumerate(results, 1):
        if result.get('sha1') in item['_gold_sha1']:
            ranks.append(pos)
    first = ranks[0] if ranks else None
    return {
        'http_status': item.get('http_status'),
        'http_200': item.get('http_status') == 200,
        'non_5xx': bool(item.get('http_status')) and item['http_status'] < 500,
        'result_count': len(results),
        'doc_recall_at_10': bool(first and first <= 10),
        'doc_recall_at_50': bool(first and first <= 50),
        'doc_mrr_at_10': round(1.0 / first, 6) if first and first <= 10 else 0.0,
        'first_gold_rank': first,
        'top10_sha1': [row.get('sha1') for row in results[:10]],
        'top50_sha1': [row.get('sha1') for row in results[:50]],
    }


def offline_top5(server, query, gold_para_ids, gold_spans, key_points,
                 evidence_snippets):
    intent = server.parse_time_intent(query)
    dconn = server.open_db()
    try:
        _original, used, expr, semantics, nhits = server.fast_query(dconn, query)
        if not used:
            raise RuntimeError(server.EMPTY_QUERY_MESSAGE)
        rows = server.Q.search(dconn, expr, server.DOC_TOP_K, 3.0, 1.0)
    finally:
        dconn.close()

    pconn = server.open_para()
    try:
        pool = []
        for rank, row in enumerate(rows, 1):
            sha1, url, title, _pagerank, _body_len, _simhash, bm25 = row
            paras = pconn.execute(
                'SELECT para_id,text,char_start,char_end,heading_path FROM para '
                'WHERE sha1=? ORDER BY para_id', (sha1,)).fetchall()
            for para_id, text, start, end, heading_path in paras:
                pool.append({
                    'para_id': para_id, 'sha1': sha1, 'url': url,
                    'title': title, 'text': text, 'char_start': start,
                    'char_end': end, 'heading_path': heading_path,
                    'doc_rank': rank, 'doc_bm25': float(bm25),
                })
        if not pool:
            return {
                'status': 'ok', 'semantics': semantics, 'hits': nhits,
                'pool_size': 0, 'top5': [], 'error': None,
                'hit_any': False, 'hit_all': False, 'mrr': 0.0,
                'point_hits': 0, 'point_total': len(key_points),
                'point_diagnostics': [],
            }

        body_texts = {}
        for para in pool:
            body_texts.setdefault(para['sha1'], []).append(para.get('text') or '')
        body_texts = {sha1: '\n'.join(texts)
                      for sha1, texts in body_texts.items()}
        x = {'q': {'query': query}, 'used': used, 'pool': pool,
             'gold': '', 'spans': []}
        base, _idf = server.R.base_scores(x)
        scored = server.R.answer_type_scores(x, base)
        reranked, _time_changed, _time_meta = server.rerank_paragraphs_time(
            scored, intent, pconn)
        _time_top5 = server.R.select(reranked, cap=2)
        if server.phrase_candidates(query):
            reranked, _phrase_changed, _phrase_meta = \
                server.rerank_paragraphs_phrase(
                    reranked, query, pconn, body_texts=body_texts)
        _phrase_top5 = server.R.select(reranked, cap=2)
        reranked, _tree_changed, _tree_meta = \
            server.rerank_paragraphs_entity_tree(reranked, query, pconn)
        _tree_top5 = server.R.select(reranked, cap=2)
        reranked, _entity_changed, _entity_meta = \
            server.rerank_paragraphs_entities(reranked, query, pconn)
        top5 = server.R.select(reranked, cap=2)

        top5_rows = []
        for rank, (score, para) in enumerate(top5, 1):
            top5_rows.append({
                'rank': rank,
                'score': round(float(score), 6),
                'para_id': para['para_id'],
                'sha1': para['sha1'],
                'url': para['url'],
                'title': para['title'],
                'char_start': para['char_start'],
                'char_end': para['char_end'],
                'doc_rank': para['doc_rank'],
                'text': para['text'],
            })
        gold_ids = set(gold_para_ids)
        ranks = [rank for rank, row in enumerate(top5_rows, 1)
                 if row['para_id'] in gold_ids]
        hit_any = bool(ranks)
        hit_all = bool(gold_ids) and gold_ids.issubset(
            {row['para_id'] for row in top5_rows})
        mrr = 1.0 / ranks[0] if ranks else 0.0

        combined = normalize_text('\n'.join(row['text'] for row in top5_rows))
        point_diagnostics = []
        for index, point in enumerate(key_points):
            needle = normalize_text(point)
            snippet = normalize_text(evidence_snippets[index]) \
                if index < len(evidence_snippets) else ''
            method = None
            if needle and needle in combined:
                method = 'key_point_substring'
            elif snippet and snippet in combined:
                method = 'evidence_substring'
            span = gold_spans[index] if index < len(gold_spans) else None
            if method is None and isinstance(span, dict):
                span_para = span.get('para_id')
                if span_para in {row['para_id'] for row in top5_rows}:
                    method = 'gold_span_para'
            point_diagnostics.append({
                'point_index': index + 1,
                'point': point,
                'span': span,
                'covered': method is not None,
                'method': method,
            })
        return {
            'status': 'ok', 'semantics': semantics, 'hits': nhits,
            'pool_size': len(pool), 'top5': top5_rows, 'error': None,
            'hit_any': hit_any, 'hit_all': hit_all, 'mrr': round(mrr, 6),
            'point_hits': sum(point['covered'] for point in point_diagnostics),
            'point_total': len(point_diagnostics),
            'point_diagnostics': point_diagnostics,
        }
    finally:
        pconn.close()


def p95(values):
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    index = max(0, math.ceil(0.95 * len(values)) - 1)
    return values[index]


def timing_summary(values):
    values = [float(value) for value in values if value is not None]
    if not values:
        return {'n': 0, 'mean': None, 'p50': None, 'p95': None, 'max': None}
    return {
        'n': len(values),
        'mean': round(statistics.fmean(values), 3),
        'p50': round(statistics.median(values), 3),
        'p95': round(p95(values), 3),
        'max': round(max(values), 3),
    }


def doc_summary(rows):
    rows = [row for row in rows if row['answerable']]
    total = len(rows)
    return {
        'n': total,
        'recall_at_10': sum(row['layer1']['doc_recall_at_10'] for row in rows),
        'recall_at_10_rate': round(
            sum(row['layer1']['doc_recall_at_10'] for row in rows) / total, 6)
        if total else None,
        'mrr_at_10': round(
            sum(row['layer1']['doc_mrr_at_10'] for row in rows) / total, 6)
        if total else None,
        'recall_at_50': sum(row['layer1']['doc_recall_at_50'] for row in rows),
        'recall_at_50_rate': round(
            sum(row['layer1']['doc_recall_at_50'] for row in rows) / total, 6)
        if total else None,
        'fail_qids': [row['qid'] for row in rows
                      if not row['layer1']['doc_recall_at_50']],
    }


def para_summary(rows, doc_hit_only=False):
    rows = [row for row in rows if row['answerable']]
    if doc_hit_only:
        rows = [row for row in rows if row['layer1']['doc_recall_at_50']]
    valid = [row for row in rows if (row.get('layer2') or {}).get('status') == 'ok']
    total = len(valid)
    point_hits = sum(row['layer2']['point_hits'] for row in valid)
    point_total = sum(row['layer2']['point_total'] for row in valid)
    return {
        'n': total,
        'hit_any_at_5': sum(row['layer2']['hit_any'] for row in valid),
        'hit_any_at_5_rate': round(
            sum(row['layer2']['hit_any'] for row in valid) / total, 6)
        if total else None,
        'hit_all_at_5': sum(row['layer2']['hit_all'] for row in valid),
        'hit_all_at_5_rate': round(
            sum(row['layer2']['hit_all'] for row in valid) / total, 6)
        if total else None,
        'mrr_at_5': round(
            sum(row['layer2']['mrr'] for row in valid) / total, 6)
        if total else None,
        'point_recall_at_5': point_hits,
        'point_total': point_total,
        'point_recall_at_5_rate': round(point_hits / point_total, 6)
        if point_total else None,
        'error_qids': [row['qid'] for row in rows
                       if (row.get('layer2') or {}).get('status') != 'ok'],
    }


def search_refusal_summary(rows):
    rows = [row for row in rows if not row['answerable']]
    return {
        'n': len(rows),
        'http_200': sum(row['layer1']['http_200'] for row in rows),
        'non_5xx': sum(row['layer1']['non_5xx'] for row in rows),
        'client_error': sum(bool(row['layer1'].get('error')) for row in rows),
        'fail_qids': [row['qid'] for row in rows
                      if not row['layer1']['http_200'] or
                      not row['layer1']['non_5xx']],
    }


def citation_has_gold(row):
    response = (row.get('layer3') or {}).get('response') or {}
    citations = response.get('citations') or []
    gold = set(row.get('gold_para_ids') or [])
    return any(citation.get('para_id') in gold for citation in citations)


def response_values(row):
    response = (row.get('layer3') or {}).get('response') or {}
    verification = response.get('verification') or {}
    time_meta = response.get('time_meta') or {}
    return response, verification, time_meta


def ask_summary(rows, coverage_module):
    rows = [row for row in rows if row['answerable']]
    total = len(rows)
    answered = [row for row in rows
                if (row.get('layer3') or {}).get('status') == 'answered']
    refused = [row for row in rows
               if (row.get('layer3') or {}).get('status') == 'refused']
    degraded = [row for row in rows
                if (row.get('layer3') or {}).get('status') == 'degraded']
    errored = [row for row in rows
               if (row.get('layer3') or {}).get('status') not in
               ('answered', 'refused', 'degraded')]
    support_num = support_den = 0
    rates_all = []
    rates_answered = []
    for row in rows:
        response, verification, _ = response_values(row)
        rate = verification.get('citation_support_rate')
        if response.get('status') == 'answered':
            support_num += int(verification.get('support_count') or 0)
            support_den += int(verification.get('citation_count') or 0)
            if rate is not None:
                rates_answered.append(float(rate))
                rates_all.append(float(rate))
        else:
            rates_all.append(0.0)

    all_timings = {
        key: [response_values(row)[0].get(key) for row in rows]
        for key in ('generation_ms', 'judge_ms', 'took_ms')
    }
    answered_timings = {
        key: [response_values(row)[0].get(key) for row in answered]
        for key in ('generation_ms', 'judge_ms', 'took_ms')
    }
    coverage_rows = [{
        'key_points': row.get('key_points') or [],
        'final_status': (row.get('layer3') or {}).get('status'),
        'term_coverage': row.get('term_coverage') or [],
        'judge_coverage': row.get('judge_coverage') or {
            'status': 'not_answered', 'points': []},
    } for row in rows]
    answered_coverage_rows = [row for row in coverage_rows
                              if row['final_status'] == 'answered']
    coverage = {
        'term_all80': coverage_module.coverage_summary(coverage_rows, judge=False),
        'term_answered_only': coverage_module.coverage_summary(
            answered_coverage_rows, judge=False),
        'judge_all80': coverage_module.coverage_summary(coverage_rows, judge=True),
        'judge_answered_only': coverage_module.coverage_summary(
            answered_coverage_rows, judge=True),
        'judge_statuses': dict(Counter(
            (row.get('judge_coverage') or {}).get('status', 'missing')
            for row in rows if row['answerable'])),
    }
    dedupe_removed = sum(int((response_values(row)[2] or {}).get(
        'dedupe_removed') or 0) for row in rows)
    adjacent_expanded = sum(int((response_values(row)[2] or {}).get(
        'adjacent_expanded') or 0) for row in rows)
    return {
        'n': total,
        'answered': len(answered),
        'over_refusal': len(refused),
        'degraded': len(degraded),
        'error': len(errored),
        'degraded_reasons': dict(Counter(
            (row.get('layer3') or {}).get('reason') for row in degraded)),
        'refusal_reasons': dict(Counter(
            (row.get('layer3') or {}).get('reason') for row in refused)),
        'retry_initial_degraded': sum(row.get('retry') is not None for row in rows),
        'retry_recovered': sum(row.get('retry_recovered') is True for row in rows),
        'http_200': sum(row['layer3']['http_status'] == 200 for row in rows),
        'citation_gold_hit_all80': sum(citation_has_gold(row) for row in rows),
        'citation_gold_hit_all80_rate': round(
            sum(citation_has_gold(row) for row in rows) / total, 6)
        if total else None,
        'citation_gold_hit_answered': sum(citation_has_gold(row) for row in answered),
        'citation_gold_hit_answered_rate': round(
            sum(citation_has_gold(row) for row in answered) / len(answered), 6)
        if answered else None,
        'support_micro_answered': {
            'support_count': support_num,
            'citation_count': support_den,
            'rate': round(support_num / support_den, 6) if support_den else None,
        },
        'support_micro_all80': {
            'support_count': support_num,
            'citation_count': support_den,
            'rate': round(support_num / support_den, 6) if support_den else None,
        },
        'support_macro_answered': round(statistics.fmean(rates_answered), 6)
        if rates_answered else None,
        'support_macro_all80_missing_as_zero': round(
            statistics.fmean(rates_all), 6) if rates_all else None,
        'coverage': coverage,
        'dedupe_removed': dedupe_removed,
        'adjacent_expanded': adjacent_expanded,
        'timing_all80': {key: timing_summary(values)
                         for key, values in all_timings.items()},
        'timing_answered_only': {key: timing_summary(values)
                                 for key, values in answered_timings.items()},
    }


def refusal_summary(rows):
    rows = [row for row in rows if not row['answerable']]
    total = len(rows)
    refused = sum((row.get('layer3') or {}).get('status') == 'refused'
                  for row in rows)
    under = sum((row.get('layer3') or {}).get('status') == 'answered'
                for row in rows)
    degraded = sum((row.get('layer3') or {}).get('status') == 'degraded'
                   for row in rows)
    errored = sum((row.get('layer3') or {}).get('status') not in
                  ('answered', 'refused', 'degraded') for row in rows)
    return {
        'n': total,
        'refused': refused,
        'refusal_accuracy': round(refused / total, 6) if total else None,
        'under_refusal': under,
        'degraded': degraded,
        'error': errored,
        'degraded_reasons': dict(Counter(
            (row.get('layer3') or {}).get('reason') for row in rows
            if (row.get('layer3') or {}).get('status') == 'degraded')),
        'refusal_reasons': dict(Counter(
            (row.get('layer3') or {}).get('reason') for row in rows
            if (row.get('layer3') or {}).get('status') == 'refused')),
        'retry_initial_degraded': sum(row.get('retry') is not None for row in rows),
        'retry_recovered': sum(row.get('retry_recovered') is True for row in rows),
        'http_200': sum(row['layer3']['http_status'] == 200 for row in rows),
        'non_5xx': sum(bool(row['layer3']['http_status']) and
                       row['layer3']['http_status'] < 500 for row in rows),
        'fail_qids': [row['qid'] for row in rows
                      if (row.get('layer3') or {}).get('status') != 'refused'],
    }


def assign_failures(row):
    labels = []
    response = row.get('layer3') or {}
    status = response.get('status')
    reason = response.get('reason')
    if row['answerable']:
        if not row['layer1']['doc_recall_at_50']:
            labels.append('doc_miss')
        elif not (row.get('layer2') or {}).get('hit_any'):
            labels.append('para_miss')
        if (row.get('layer2') or {}).get('hit_any') and not citation_has_gold(row):
            labels.append('chunk_or_dedupe_loss')
        if status == 'refused':
            labels.append('over_refusal')
        if status == 'degraded':
            if reason == 'verification_unavailable':
                labels.append('judge_degraded')
            else:
                labels.append('generation_incomplete')
        elif status == 'answered':
            points = row.get('term_coverage') or []
            if points and not all(point.get('covered') for point in points):
                labels.append('generation_incomplete')
    else:
        if status == 'answered':
            labels.append('under_refusal')
        if status == 'degraded':
            labels.append('judge_degraded')
    row['failure_labels'] = labels


def subset_metrics(rows, coverage_module):
    answerable = [row for row in rows if row['answerable']]
    refusals = [row for row in rows if not row['answerable']]
    failures = Counter()
    for row in rows:
        failures.update(row.get('failure_labels') or [])
    return {
        'n': len(rows),
        'answerable_n': len(answerable),
        'refusal_n': len(refusals),
        'layer1_doc': doc_summary(rows),
        'layer1_refusal': search_refusal_summary(rows),
        'layer2_para_all80': para_summary(rows),
        'layer2_para_doc_hit': para_summary(rows, doc_hit_only=True),
        'layer3_answerable': ask_summary(rows, coverage_module),
        'layer3_refusal': refusal_summary(rows),
        'failure_counts': {label: failures.get(label, 0)
                           for label in FAILURE_LABELS},
    }


def eval_integrity(rows, dev_rows):
    answerable = [row for row in rows if row['answerable']]
    gold_para_occurrences = [pid for row in answerable
                             for pid in row.get('gold_para_ids') or []]
    gold_sha1 = [sha1 for row in answerable
                 for sha1 in row.get('gold_sha1') or []]
    sha_counts = Counter(gold_sha1)
    dev_urls = {url for row in dev_rows for url in row.get('gold_urls') or []}
    same_page_rows = [row for row in answerable
                      if set(row.get('gold_urls') or []) & dev_urls]
    same_page_urls = sorted({url for row in same_page_rows
                             for url in row.get('gold_urls') or []
                             if url in dev_urls})
    strata = Counter(row['category'] for row in rows)
    return {
        'n': len(rows),
        'answerable': len(answerable),
        'should_refuse': sum(not row['answerable'] for row in rows),
        'strata': {name: strata.get(name, 0) for name in STRATA},
        'gold_para_occurrences': len(gold_para_occurrences),
        'gold_para_unique': len(set(gold_para_occurrences)),
        'gold_sha1_unique': len(set(gold_sha1)),
        'gold_sha1_reused_by_two_queries': sum(
            count == 2 for count in sha_counts.values()),
        'key_points': sum(len(row.get('key_points') or []) for row in answerable),
        'dev_same_page_items': len(same_page_rows),
        'dev_same_page_urls': len(same_page_urls),
        'dev_same_page_url_list': same_page_urls,
    }


def aggregate_all(rows, coverage_module):
    return {
        'answerable': subset_metrics(
            [row for row in rows if row['answerable']], coverage_module),
        'refusal': subset_metrics(
            [row for row in rows if not row['answerable']], coverage_module),
        'all100': subset_metrics(rows, coverage_module),
        'by_stratum': {
            name: subset_metrics(
                [row for row in rows if row['category'] == name], coverage_module)
            for name in STRATA
        },
    }


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def fmt_rate(value):
    return '—' if value is None else f'{value:.4f}'


def fmt_counts(hits, total):
    return f'{hits}/{total}'


def failure_text(counts):
    short = {
        'doc_miss': 'doc', 'para_miss': 'para',
        'chunk_or_dedupe_loss': 'chunk', 'over_refusal': 'over',
        'generation_incomplete': 'gen', 'judge_degraded': 'judge',
        'under_refusal': 'under',
    }
    return ','.join(f'{short[name]}={counts.get(name, 0)}'
                    for name in FAILURE_LABELS)


def report_lines(result):
    answerable = result['aggregates']['answerable']
    refusal = result['aggregates']['refusal']
    l1 = answerable['layer1_doc']
    l2 = answerable['layer2_para_all80']
    l2h = answerable['layer2_para_doc_hit']
    l3 = answerable['layer3_answerable']
    r3 = refusal['layer3_refusal']
    lines = []
    lines.append('# I0 只读基线（三层拆分测量 · 2026-11-29）')
    lines.append(
        f'结论：可答 {l1["n"]} 条；/search R@10 {l1["recall_at_10"]}、'
        f'R@50 {l1["recall_at_50"]}、MRR@10 {l1["mrr_at_10"]:.4f}；'
        f'离线段落 any/all {l2["hit_any_at_5"]}/{l2["hit_all_at_5"]}、'
        f'MRR {l2["mrr_at_5"]:.4f}；/ask answered {l3["answered"]}、'
        f'over-refusal {l3["over_refusal"]}、degraded {l3["degraded"]}；'
        f'超语料 /search 200 {refusal["layer1_refusal"]["http_200"]}/{r3["n"]}、'
        f'拒答 {r3["refused"]}/{r3["n"]}、under-refusal {r3["under_refusal"]}。')
    lines.append(
        '口径纠偏：阶段一 doc17 14/17、hit_all 11/17、MRR 0.5343 与 '
        'c1_hit14 11/14、0.6488 来自离线段落重排 top-5（cap=2），不是 '
        '/search 文档级，也不是 /ask citation；/search 与 /ask 检索管线分叉，'
        '本报告三层分开，不与 14/17 混比。')
    lines.append(
        f'冻结：server `{result["meta"]["server_sha256"][:8]}…`、'
        f'index `{result["meta"]["index_sha256"][:8]}…`、'
        f'evalset `{result["meta"]["evalset_sha256"][:8]}…`；'
        f'100={result["meta"]["eval_integrity"]["answerable"]} 可答 + '
        f'{result["meta"]["eval_integrity"]["should_refuse"]} 超语料，五类各 20。')
    lines.append('## 五类分层')
    lines.append('| 分层 | 可答 | doc R@10/MRR/R@50 | para any/all/MRR/pt (all80) | '
                 'doc_hit any/all/MRR/pt | ans/ref/deg | cite | support µ/χ | '
                 'term/judge all80 | 失败计数 |')
    lines.append('|---|---:|---|---|---|---:|---|---|---|')
    for name in STRATA:
        block = result['aggregates']['by_stratum'][name]
        b1 = block['layer1_doc']
        b2 = block['layer2_para_all80']
        b2h = block['layer2_para_doc_hit']
        b3 = block['layer3_answerable']
        br = block['layer3_refusal']
        cov = b3['coverage']
        term = cov['term_all80']['rate'] if cov['term_all80']['denominator'] else None
        judge = cov['judge_all80']['rate'] if cov['judge_all80']['denominator'] else None
        if name == '超语料':
            lines.append(
                f'| {name} | 0 | — | — | — | 0/{br["refused"]}/{br["degraded"]} | — | — | — | '
                f'under={block["failure_counts"]["under_refusal"]},judge={block["failure_counts"]["judge_degraded"]} |')
        else:
            lines.append(
                f'| {name} | {b1["n"]} | {b1["recall_at_10"]}/{b1["mrr_at_10"]:.3f}/{b1["recall_at_50"]} | '
                f'{b2["hit_any_at_5"]}/{b2["hit_all_at_5"]}/{b2["mrr_at_5"]:.3f}/'
                f'{b2["point_recall_at_5"]}/{b2["point_total"]} | '
                f'{b2h["hit_any_at_5"]}/{b2h["hit_all_at_5"]}/{b2h["mrr_at_5"]:.3f}/'
                f'{b2h["point_recall_at_5"]}/{b2h["point_total"]} | '
                f'{b3["answered"]}/{b3["over_refusal"]}/{b3["degraded"]} | '
                f'{b3["citation_gold_hit_all80"]}/{b3["n"]} | '
                f'{fmt_rate(b3["support_micro_answered"]["rate"])}/{fmt_rate(b3["support_macro_answered"])} | '
                f'{fmt_rate(term)}/{fmt_rate(judge)} | {failure_text(block["failure_counts"])} |')
    t_all = l3['timing_all80']
    lines.append(
        f'性能/损耗：support µ {fmt_rate(l3["support_micro_answered"]["rate"])}、'
        f'χ {fmt_rate(l3["support_macro_answered"])}；term/Judge all80 '
        f'{fmt_rate(l3["coverage"]["term_all80"]["rate"])}/{fmt_rate(l3["coverage"]["judge_all80"]["rate"])}；'
        f'dedupe {l3["dedupe_removed"]}、adjacent {l3["adjacent_expanded"]}；'
        f'took p95 {t_all["took_ms"]["p95"]} ms、judge p95 {t_all["judge_ms"]["p95"]} ms；'
        f'retry {l3["retry_initial_degraded"]}→{l3["retry_recovered"]}。')
    extra = ''
    if result.get('raw_errors'):
        extra = '；错误=' + ' | '.join(
            f'{item["layer"]}:{item["qid"]}:{item["error"]}'
            for item in result['raw_errors'])
    lines.append(
        '交接：唯一入口 `交接_I阶段_入口.md`；I0 只读基线先于归因/补料/停用词。'
        f'复跑：`set -a; . ~/.config/rag_llm.env; set +a; bash rag/run.sh --port 8765` '
        f'后运行 `~/search3_venv/bin/python -B rag/answer/i0_baseline.py`{extra}')
    if len(lines) > 15:
        raise RuntimeError(f'report exceeds 15 lines: {len(lines)}')
    return lines


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default=BASE_URL)
    parser.add_argument('--eval', default=str(EVAL_PATH))
    parser.add_argument('--out', default=str(OUT_JSON))
    parser.add_argument('--report', default=str(OUT_REPORT))
    parser.add_argument('--search-timeout', type=float, default=90)
    parser.add_argument('--ask-timeout', type=float, default=180)
    parser.add_argument('--recompute-from', default='',
                        help='recompute aggregates/report from saved per_query')
    args = parser.parse_args()

    require_llm_env()
    rows = load_jsonl(Path(args.eval))
    if len(rows) != 100:
        raise SystemExit(f'eval must contain 100 rows, got {len(rows)}')
    if sum(bool(row['answerable']) for row in rows) != 80:
        raise SystemExit('eval must contain 80 answerable rows')
    if Counter(row['category'] for row in rows) != Counter({name: 20 for name in STRATA}):
        raise SystemExit('eval strata are not 20 each')
    dev_rows = load_jsonl(DEV_PATH)
    server = load_module('i0_server', CURRENT / 'server.py')
    coverage_module = load_module('i0_e1b_coverage', ROOT / 'rag/e1/e1b_run.py')

    if args.recompute_from:
        saved = json.loads(Path(args.recompute_from).read_text(encoding='utf-8'))
        per_query = saved['per_query']
        raw_errors = saved.get('raw_errors') or []
        for row in per_query:
            assign_failures(row)
        aggregates = aggregate_all(per_query, coverage_module)
        meta = saved['meta']
        meta['recomputed_at'] = now_iso()
        meta['eval_integrity'] = eval_integrity(per_query, dev_rows)
        result = {
            'meta': meta,
            'aggregates': aggregates,
            'raw_errors': raw_errors,
            'per_query': per_query,
        }
        atomic_write(Path(args.out),
                     json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        lines = report_lines(result)
        atomic_write(Path(args.report), '\n'.join(lines) + '\n')
        print(json.dumps({
            'out': args.out,
            'report': args.report,
            'recomputed_at': meta['recomputed_at'],
            'answerable': aggregates['answerable'],
            'refusal': aggregates['refusal'],
            'raw_error_count': len(raw_errors),
        }, ensure_ascii=False, indent=2), flush=True)
        return

    started_at = now_iso()
    started = time.perf_counter()
    raw_errors = []
    per_query = []
    for row in rows:
        item = {
            'qid': row['qid'], 'query': row['query'],
            'category': row['category'], 'answerable': bool(row['answerable']),
            'should_refuse': bool(row.get('should_refuse')),
            'key_points': row.get('key_points') or [],
            'gold_urls': row.get('gold_urls') or [],
            'gold_sha1': row.get('gold_sha1') or [],
            'gold_para_ids': row.get('gold_para_ids') or [],
            'gold_spans': row.get('gold_spans') or [],
            'evidence_snippets': row.get('evidence_snippets') or [],
            '_gold_sha1': set(row.get('gold_sha1') or []),
        }
        per_query.append(item)

    print(f'[I0] layer1 /search n={len(per_query)}', flush=True)
    for index, row in enumerate(per_query, 1):
        item = search_once(row['query'], args.base_url, args.search_timeout)
        row['layer1'] = search_metrics({**item, '_gold_sha1': row['_gold_sha1']})
        row['layer1']['error'] = item.get('client_error')
        if item.get('client_error'):
            raw_errors.append({'layer': 'search', 'qid': row['qid'],
                               'error': item['client_error']})
        if not row['answerable'] and not row['layer1']['http_200']:
            raw_errors.append({'layer': 'search_refusal', 'qid': row['qid'],
                               'error': f'http_status={row["layer1"]["http_status"]}; '
                                        f'client_error={item.get("client_error")}'})
        print(f'[{index}/{len(per_query)}] {row["qid"]} '
              f'status={row["layer1"]["http_status"]} '
              f'gold_rank={row["layer1"]["first_gold_rank"]}', flush=True)

    print(f'[I0] layer2 offline rerank n={sum(row["answerable"] for row in per_query)}',
          flush=True)
    answerable_rows = [row for row in per_query if row['answerable']]
    for index, row in enumerate(answerable_rows, 1):
        try:
            row['layer2'] = offline_top5(
                server, row['query'], row['gold_para_ids'], row['gold_spans'],
                row['key_points'], row['evidence_snippets'])
        except Exception as exc:
            row['layer2'] = {
                'status': 'error', 'error': f'{type(exc).__name__}: {exc}',
                'traceback': traceback.format_exc(),
                'hit_any': False, 'hit_all': False, 'mrr': 0.0,
                'point_hits': 0, 'point_total': len(row['key_points']),
                'point_diagnostics': [], 'top5': [],
            }
            raw_errors.append({'layer': 'offline', 'qid': row['qid'],
                               'error': row['layer2']['error']})
        print(f'[{index}/{len(answerable_rows)}] {row["qid"]} '
              f'para_any={row["layer2"].get("hit_any")} '
              f'para_all={row["layer2"].get("hit_all")}', flush=True)

    print(f'[I0] layer3 /ask serial n={len(per_query)}', flush=True)
    for index, row in enumerate(per_query, 1):
        first = ask_once(row['query'], args.base_url, args.ask_timeout)
        first_response = first.get('response') or {}
        first_status = first_response.get('status') if isinstance(first_response, dict) else None
        row['layer3'] = {
            'http_status': first.get('http_status'),
            'status': first_status or 'error',
            'reason': first_response.get('reason') if isinstance(first_response, dict) else None,
            'client_ms': first.get('client_ms'),
            'client_error': first.get('client_error'),
            'response': first_response,
        }
        if first.get('client_error') or first.get('http_status') != 200:
            raw_errors.append({
                'layer': 'ask', 'qid': row['qid'],
                'error': f'http_status={first.get("http_status")}; '
                         f'client_error={first.get("client_error")}',
            })
        retry = None
        retry_recovered = None
        if first_status == 'degraded':
            time.sleep(1.0)
            retry = ask_once(row['query'], args.base_url, args.ask_timeout)
            retry_response = retry.get('response') or {}
            retry_status = retry_response.get('status') if isinstance(retry_response, dict) else None
            retry_recovered = retry_status not in (None, 'degraded')
            retry = {
                'http_status': retry.get('http_status'),
                'status': retry_status or 'error',
                'reason': retry_response.get('reason') if isinstance(retry_response, dict) else None,
                'client_ms': retry.get('client_ms'),
                'client_error': retry.get('client_error'),
                'response': retry_response,
            }
            if retry.get('client_error'):
                raw_errors.append({'layer': 'ask_retry', 'qid': row['qid'],
                                   'error': retry['client_error']})
        row['retry'] = retry
        row['retry_recovered'] = retry_recovered
        response = first_response if isinstance(first_response, dict) else {}
        key_points = row['key_points']
        if first_status == 'answered' and response.get('answer'):
            row['term_coverage'] = coverage_module.term_coverage(
                response.get('answer'), key_points)
            row['judge_coverage'] = coverage_module.coverage_call(
                row['query'], response.get('answer'), key_points)
        else:
            row['term_coverage'] = []
            row['judge_coverage'] = {
                'status': 'not_answered' if first_status != 'refused' else 'no_answer',
                'points': [None] * len(key_points),
            }
        print(f'[{index}/{len(per_query)}] {row["qid"]} '
              f'ask={row["layer3"]["status"]} retry={row["retry_recovered"]} '
              f'judge_cov={row["judge_coverage"].get("status")}', flush=True)

    for row in per_query:
        assign_failures(row)
    aggregates = aggregate_all(per_query, coverage_module)
    finished_at = now_iso()
    result = {
        'meta': {
            'started_at': started_at,
            'finished_at': finished_at,
            'duration_seconds': round(time.perf_counter() - started, 3),
            'port': urllib.parse.urlparse(args.base_url).port,
            'base_url': args.base_url,
            'server_sha256': sha256_file(CURRENT / 'server.py'),
            'index_sha256': sha256_file(CURRENT / 'static/index.html'),
            'runtime_server_sha256': sha256_file(RUNTIME_SERVER),
            'runtime_index_sha256': sha256_file(RUNTIME_INDEX),
            'evalset_sha256': sha256_file(Path(args.eval)),
            'evalset_file': str(Path(args.eval)),
            'version': server.VERSION,
            'doc_top_k': server.DOC_TOP_K,
            'model': os.environ.get('RAG_LLM_MODEL', '').strip(),
            'judge_model': os.environ.get('RAG_LLM_JUDGE_MODEL', '').strip(),
            'prompt_version': server.PROMPT_VERSION,
            'eval_integrity': eval_integrity(per_query, dev_rows),
            'constraints': {
                'current_modified': False,
                'test_read': False,
                'tmp_used': False,
                'sha256sums_created': False,
            },
        },
        'aggregates': aggregates,
        'raw_errors': raw_errors,
        'per_query': [{key: value for key, value in row.items()
                       if not key.startswith('_')} for row in per_query],
    }
    atomic_write(Path(args.out),
                 json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    lines = report_lines(result)
    atomic_write(Path(args.report), '\n'.join(lines) + '\n')
    print(json.dumps({
        'out': args.out,
        'report': args.report,
        'duration_seconds': result['meta']['duration_seconds'],
        'answerable': aggregates['answerable'],
        'refusal': aggregates['refusal'],
        'raw_error_count': len(raw_errors),
    }, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
