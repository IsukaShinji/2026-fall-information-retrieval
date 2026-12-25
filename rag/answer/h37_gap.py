import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'e1' / 'e1b_answers.jsonl'
OUT = ROOT / 'answer' / 'h37_gap.json'
sys.path.insert(0, str(ROOT / 'current'))

import server


def keyword_ratio(keywords, text):
    if not keywords:
        return 0.0, 0
    text = text or ''
    hits = sum(1 for keyword in keywords if keyword and keyword in text)
    return hits / len(keywords), hits


def pool_for(query):
    dconn = server.open_db()
    try:
        _original, used, expr, _semantics, nhits = server.fast_query(dconn, query)
        docs = server.Q.search(dconn, expr, server.DOC_TOP_K, 3.0, 1.0)
    finally:
        dconn.close()

    pconn = server.open_para()
    pool = []
    try:
        for rank, row in enumerate(docs, 1):
            sha1, url, title = row[0], row[1], row[2]
            rows = pconn.execute(
                'SELECT para_id,text FROM para WHERE sha1=? ORDER BY para_id',
                (sha1,)).fetchall()
            for para_id, text in rows:
                pool.append({
                    'para_id': para_id,
                    'sha1': sha1,
                    'url': url,
                    'title': title,
                    'text': text,
                    'doc_rank': rank,
                })
    finally:
        pconn.close()
    return used, nhits, pool


def main():
    rows = [json.loads(line) for line in open(SRC, encoding='utf-8')]
    answered = [row for row in rows if row.get('final_status') == 'answered']
    per_query = []
    missing_rows = []
    point_counts = Counter()
    query_counts = Counter()
    bands = Counter()
    term_total = 0
    judge_total = 0
    key_point_total = 0

    for row in answered:
        key_points = row.get('key_points') or []
        term_flags = [bool(point.get('covered'))
                      for point in (row.get('term_coverage') or [])]
        judge_flags = [bool(flag) for flag in
                       ((row.get('judge_coverage') or {}).get('points') or [])]
        key_point_total += len(key_points)
        term_total += sum(term_flags)
        judge_total += sum(judge_flags)
        denominator = len(key_points) or 1
        judge_ratio = sum(judge_flags) / denominator
        band = ('full' if judge_ratio >= 0.8 else
                ('partial' if judge_ratio >= 0.4 else 'low'))
        bands[band] += 1

        citations = (row.get('response') or {}).get('citations') or []
        citation_texts = [(citation.get('para_id'), citation.get('n'),
                           citation.get('sha1'), citation.get('text') or '')
                          for citation in citations]
        missing = []
        point_results = []
        pool = []
        pool_loaded = False

        for index, key_point in enumerate(key_points, 1):
            if index - 1 < len(judge_flags) and judge_flags[index - 1]:
                continue
            term_point = (row.get('term_coverage') or [{}] * len(key_points))[index - 1]
            keywords = term_point.get('keywords') or []
            best_citation = (0.0, 0, None, None)
            for para_id, number, sha1, text in citation_texts:
                ratio, hits = keyword_ratio(keywords, text)
                if ratio > best_citation[0] or (
                        ratio == best_citation[0] and hits > best_citation[1]):
                    best_citation = (ratio, hits, para_id, number)

            if not pool_loaded:
                _used, _nhits, pool = pool_for(row['query'])
                pool_loaded = True
            best_pool = (0.0, 0, None, None, None)
            for para in pool:
                ratio, hits = keyword_ratio(keywords, para['text'])
                if ratio > best_pool[0] or (
                        ratio == best_pool[0] and hits > best_pool[1]):
                    best_pool = (ratio, hits, para['para_id'], para['sha1'],
                                 para['title'])

            if best_citation[0] >= 0.5:
                cause = 'generation_gap'
                evidence_scope = 'citation'
            elif best_pool[0] >= 0.5:
                cause = 'retrieval_gap'
                evidence_scope = 'top50_pool'
            else:
                cause = 'corpus_gap'
                evidence_scope = 'none'
            point_counts[cause] += 1
            item = {
                'qid': row['qid'],
                'point_index': index,
                'band': band,
                'key_point': key_point,
                'key_point_summary': key_point[:120],
                'keywords': keywords,
                'cause': cause,
                'evidence_scope': evidence_scope,
                'citation_match': {
                    'ratio': round(best_citation[0], 4),
                    'hits': best_citation[1],
                    'para_id': best_citation[2],
                    'n': best_citation[3],
                },
                'pool_match': {
                    'ratio': round(best_pool[0], 4),
                    'hits': best_pool[1],
                    'para_id': best_pool[2],
                    'sha1': best_pool[3],
                    'title': best_pool[4],
                },
                'pool_docs': len({para['sha1'] for para in pool}),
                'pool_paras': len(pool),
            }
            missing_rows.append(item)
            missing.append(item)
            point_results.append(cause)

        if not missing:
            query_cause = 'none'
        elif 'retrieval_gap' in point_results:
            query_cause = 'retrieval_gap'
        elif 'generation_gap' in point_results:
            query_cause = 'generation_gap'
        else:
            query_cause = 'corpus_gap'
        query_counts[query_cause] += 1
        per_query.append({
            'qid': row['qid'],
            'query': row['query'],
            'band': band,
            'key_points': len(key_points),
            'term_covered': sum(term_flags),
            'judge_covered': sum(judge_flags),
            'judge_coverage_ratio': round(judge_ratio, 4),
            'citation_count': len(citations),
            'missing_count': len(missing),
            'query_attribution': query_cause,
            'missing_point_causes': point_results,
            'missing_points': missing,
        })

    gap_queries = sum(count for cause, count in query_counts.items()
                      if cause != 'none')
    result = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'source': str(SRC),
        'answered_count': len(answered),
        'total_key_points': key_point_total,
        'term_covered': term_total,
        'judge_covered': judge_total,
        'bands': {
            'full': bands['full'],
            'partial': bands['partial'],
            'low': bands['low'],
        },
        'gap_query_count': gap_queries,
        'point_attribution_counts': dict(point_counts),
        'point_attribution_total': sum(point_counts.values()),
        'query_attribution_counts': dict(query_counts),
        'query_attribution_pct': {
            cause: round(count / gap_queries * 100, 2)
            for cause, count in query_counts.items() if cause != 'none'
        },
        'method': {
            'coverage': 'judge_coverage.points / key_points; bands full>=80%, partial 40-80%, low<40%',
            'missing_point': 'judge_coverage point is false',
            'keyword_overlap': 'term_coverage.keywords exact substring hits / keyword count; >=50% is a match',
            'citation_scope': '5 response citations',
            'pool_scope': 'current /ask fast_query + Q.search top-50 docs, then all para rows for those docs',
            'query_rule': 'retrieval_gap if any missing point in pool; else generation_gap; else corpus_gap',
        },
        'per_query': per_query,
        'missing_points': missing_rows,
        'commands': [
            '~/search3_venv/bin/python -B rag/e1/e1b_run.py --recompute-from-jsonl',
            '~/search3_venv/bin/python -B rag/answer/h37_gap.py',
        ],
    }
    temporary = str(OUT) + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, OUT)
    print(json.dumps({
        'answered': result['answered_count'],
        'bands': result['bands'],
        'points': result['point_attribution_counts'],
        'queries': result['query_attribution_counts'],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
