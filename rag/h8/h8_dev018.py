#!/usr/bin/env python3
"""Read-only attribution probe for dev-018 (no server/index writes)."""

import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
HOME = Path.home()
INDEX = HOME / 'search3_work/full_index_v2/full_index_544615_simhash.sqlite'
OUT = PROJECT / 'rag/h8/h8_dev018.json'
sys.path.insert(0, str(PROJECT / '工具/search3'))
import query_full_index_v2 as Q


def count_match(conn, expr):
    return conn.execute('SELECT count(*) FROM fts WHERE fts MATCH ?',
                        (expr,)).fetchone()[0]


def df_body50(conn, term):
    return conn.execute(
        'SELECT count(*) FROM fts JOIN doc d ON d.doc_id=fts.rowid '
        'WHERE fts MATCH ? AND d.body_len>=50', (Q.quote(term),)).fetchone()[0]


def probe(conn, expr, limit):
    n = conn.execute(
        'SELECT count(*) FROM (SELECT 1 FROM fts WHERE fts MATCH ? LIMIT ?)',
        (expr, limit)).fetchone()[0]
    return {'limit': limit, 'count': n, 'capped': n >= limit}


def main():
    query = '以同等学力申请硕士学位，课程考试有什么要求？'
    gold_url = 'https://gs.ruc.edu.cn/info/1025/1130.htm'
    conn = sqlite3.connect('file:' + str(INDEX) + '?mode=ro', uri=True)
    conn.execute('PRAGMA query_only=ON')
    try:
        original = Q.tokenize(query)
        used = ([term for term in original if term not in Q.DOMAIN_STOP]
                or list(original))
        token_rows = [{'term': term,
                       'df_all': count_match(conn, Q.quote(term)),
                       'df_body_ge_50': df_body50(conn, term)}
                      for term in used]
        df_by_term = {item['term']: item['df_all'] for item in token_rows}
        and_expr = ' '.join(Q.quote(term) for term in used)
        or_expr = ' OR '.join(Q.quote(term) for term in used)
        and_count = count_match(conn, and_expr)
        or_count = count_match(conn, or_expr)
        gold = conn.execute(
            'SELECT doc_id,sha1,title,body_len FROM doc WHERE url=?',
            (gold_url,)).fetchone()
        gold_payload = None
        if gold:
            doc_id, sha1, title, body_len = gold
            presence = []
            for term in used:
                n = conn.execute(
                    'SELECT count(*) FROM fts WHERE rowid=? AND fts MATCH ?',
                    (doc_id, Q.quote(term))).fetchone()[0]
                presence.append({'term': term, 'present': bool(n)})
            and_rows = Q.search(conn, and_expr, 1000, 3.0, 1.0)
            and_rank = next((i + 1 for i, row in enumerate(and_rows)
                             if row[0] == sha1), None)
            without = [term for term in used if term not in ('以', '什么', '，', '？')]
            diagnostic_expr = ' '.join(Q.quote(term) for term in without)
            diagnostic_rows = Q.search(conn, diagnostic_expr, 1000, 3.0, 1.0)
            diagnostic_rank = next((i + 1 for i, row in enumerate(diagnostic_rows)
                                    if row[0] == sha1), None)
            gold_payload = {
                'url': gold_url, 'doc_id': doc_id, 'sha1': sha1,
                'title': title, 'body_len': body_len,
                'term_presence': presence,
                'missing_terms': [item['term'] for item in presence
                                  if not item['present']],
                'blocking_missing_terms': [
                    item['term'] for item in presence
                    if not item['present'] and df_by_term.get(item['term'], 0) > 0],
                'zero_df_missing_terms': [
                    item['term'] for item in presence
                    if not item['present'] and df_by_term.get(item['term'], 0) == 0],
                'and_rank_top_1000': and_rank,
                'and_returned': len(and_rows),
                'diagnostic_without_function_words': {
                    'removed': ['以', '什么', '，', '？'],
                    'expr': diagnostic_expr,
                    'count': count_match(conn, diagnostic_expr),
                    'gold_rank_top_1000': diagnostic_rank,
                    'returned': len(diagnostic_rows),
                },
            }
        payload = {
            'generated_at_utc': datetime.now(timezone.utc).isoformat(),
            'query': query,
            'mode': 'read-only',
            'index': str(INDEX),
            'tokenization': {
                'original': original,
                'domain_stop': sorted(Q.DOMAIN_STOP),
                'used': used,
            },
            'question_word': {
                'term': '什么',
                'df_all': count_match(conn, Q.quote('什么')),
                'df_body_ge_50': df_body50(conn, '什么'),
            },
            'token_df': token_rows,
            'and': {
                'expr': and_expr,
                'count': and_count,
                'probe_limit_9': probe(conn, and_expr, 9),
                'probe_limit_10': probe(conn, and_expr, 10),
                'threshold': 10,
                'chosen': and_count >= 10,
                'reached_or_fallback': and_count < 10,
            },
            'or': {'expr': or_expr, 'count': or_count},
            'gold': gold_payload,
            'conclusion': {
                'function_word_blocks_and': True,
                'reason': ('gold 缺“以”和“什么”；AND 仍有 21 篇（>=10），'
                           'fast_query 保持 AND，不进入 OR 兜底'),
                'secondary_boundary': ('去掉“以/什么”后 gold 仅第 51 名，'
                                       '仍被 top-50 截断，重排无法补回'),
            },
            'known_boundaries': [
                'top-50 截断后重排无法补回：重排只处理 Q.search 的 top-50。',
                ('/search 使用 Q.search + with_final(alpha=0.0)，仅按 sha1 去重；'
                 '作业3 使用 simhash+jaccard dedupe、clean_top 与 alpha=0.2。'),
            ],
        }
    finally:
        conn.close()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps({
        '什么': payload['question_word'],
        'used': payload['tokenization']['used'],
        'and': payload['and'],
        'or': payload['or'],
        'gold_missing': payload['gold']['missing_terms'],
        'gold_rank': payload['gold']['and_rank_top_1000'],
        'diagnostic_rank': payload['gold']['diagnostic_without_function_words']['gold_rank_top_1000'],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
