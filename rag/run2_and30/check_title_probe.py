#!/usr/bin/env python3
"""Check whether A fallback probing differs between title=1 and title=3."""

import json
import os
import sqlite3
import sys
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path('~/search3_work')
sys.path.insert(0, str(PROJECT / '工具/search3'))

import query_full_index_v2 as qv


def a_top_count(con, expr, text_cache, title_weight):
    rows = qv.with_final(qv.search(con, expr, 100, title_weight, 1.0), 0.0)
    deduped, _, _ = qv.dedupe(rows, 10, 0.8, text_cache)
    return len(qv.clean_top(deduped, text_cache, 0.8, 10))


def main():
    data = json.loads((PROJECT / 'search3/work3/test_queries.json').read_text(encoding='utf-8'))
    queries = [item['query'] for uid in data for item in uid['queries']]
    con = sqlite3.connect(f'file:{WORK}/full_index_v2/full_index_544615_simhash.sqlite?mode=ro', uri=True)
    text_cache = qv.TextCache()
    rows = []
    for index, query in enumerate(queries, 1):
        _, _, expr, mode, _ = qv.build_query(con, query, and_min=30)
        n1 = a_top_count(con, expr, text_cache, 1.0)
        n3 = a_top_count(con, expr, text_cache, 3.0)
        rows.append({
            'query': query,
            'mode30': mode,
            'a_top_title1': n1,
            'a_top_title3': n3,
            'fallback_title1': mode == 'AND' and n1 < 10,
            'fallback_title3': mode == 'AND' and n3 < 10,
            'fallback_mismatch': (mode == 'AND') and ((n1 < 10) != (n3 < 10)),
        })
        if index % 20 == 0:
            print(f'{index}/{len(queries)}', flush=True)
    con.close()
    out = {
        'queries': len(rows),
        'fallback_title1': sum(row['fallback_title1'] for row in rows),
        'fallback_title3': sum(row['fallback_title3'] for row in rows),
        'fallback_mismatch': sum(row['fallback_mismatch'] for row in rows),
        'mismatches': [row for row in rows if row['fallback_mismatch']],
        'rows': rows,
    }
    path = Path(__file__).resolve().parent / 'title_probe_scope.json'
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, path)
    print(json.dumps({key: out[key] for key in ('queries', 'fallback_title1', 'fallback_title3', 'fallback_mismatch')}, ensure_ascii=False, indent=2))
    if out['mismatches']:
        print(json.dumps(out['mismatches'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
