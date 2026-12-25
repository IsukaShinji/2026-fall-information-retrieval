#!/usr/bin/env python3
"""Export v4 run2 with the single AND-threshold change; keep run1 frozen."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path('~/search3_work')
sys.path.insert(0, str(WORK / 'logs'))
sys.path.insert(0, str(PROJECT / '工具/search3'))

import query_full_index_v2 as qv

FROZEN_RUN1 = PROJECT / 'search3/提交_20261114/run1.xlsx'
FROZEN_RUN1_SHA256 = 'a6941c79018601a28b3755971633e090263e6907b8df9257500041e4edf9a33a'
STUDENT_ID = 'IsukaShinji'
STUDENT_NAME = 'IsukaShinji'
ILLEGAL_XML = re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F]')


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def atomic_copy(src, dst):
    tmp = dst.with_suffix(dst.suffix + '.tmp')
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def clean_cell(value):
    return ILLEGAL_XML.sub('', value)


class RawCache:
    def __init__(self):
        self.cache = {}

    def raw(self, sha1):
        if sha1 not in self.cache:
            path = qv.HTML_DIR / sha1[:2] / f'{sha1}.html'
            self.cache[sha1] = qv.b2.decode_html(path.read_bytes())
        return self.cache[sha1]


def load_urls(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    wb.close()
    groups = {}
    order = []
    for row in rows:
        query = row[1]
        if query not in groups:
            groups[query] = []
            order.append(query)
        groups[query].append(row[3])
    return order, groups


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--outdir', default=str(Path(__file__).resolve().parent / 'build'))
    parser.add_argument('--index', default=str(WORK / 'full_index_v2/full_index_544615_simhash.sqlite'))
    parser.add_argument('--queries-json', default=str(PROJECT / 'search3/work3/test_queries.json'))
    parser.add_argument('--and-min', type=int, default=30)
    parser.add_argument('--content-chars', type=int, default=32000)
    args = parser.parse_args()
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    frozen_sha = sha256(FROZEN_RUN1)
    if frozen_sha != FROZEN_RUN1_SHA256:
        raise SystemExit(f'frozen run1 hash mismatch: {frozen_sha}')

    data = json.loads(Path(args.queries_json).read_text(encoding='utf-8'))
    queries = [item['query'] for uid in data for item in uid['queries']]
    con = sqlite3.connect(f'file:{args.index}?mode=ro', uri=True)
    text_cache = qv.TextCache()
    raw_cache = RawCache()
    wb = Workbook(write_only=True)
    ws = wb.create_sheet('Sheet1')
    ws.append(['id', 'query', 'rank', 'URL', 'content'])
    rowid = 0
    short_queries = []
    modes10 = {'AND': 0, 'OR': 0}
    modes30 = {'AND': 0, 'OR': 0}
    stats = {'rows': 0, 'empty_content': 0, 'max_content': 0, 'ufffd_removed': 0}

    for query in queries:
        _, _, _, mode10, _ = qv.build_query(con, query, and_min=10)
        _, _, expr, mode, _ = qv.build_query(con, query, and_min=args.and_min)
        modes10[mode10] += 1
        a_raw = qv.with_final(qv.search(con, expr, 100, 1.0, 1.0), 0.0)
        a_all, _, _ = qv.dedupe(a_raw, 10, 0.8, text_cache)
        a_top = qv.clean_top(a_all, text_cache, 0.8, 10)
        if len(a_top) < 10 and mode != 'OR':
            _, _, expr_or, _, _ = qv.build_or_query(con, query)
            a_raw2 = qv.with_final(qv.search(con, expr_or, 100, 1.0, 1.0), 0.0)
            a_all2, _, _ = qv.dedupe(a_raw2, 10, 0.8, text_cache)
            a_top2 = qv.clean_top(a_all2, text_cache, 0.8, 10)
            if len(a_top2) > len(a_top):
                expr = expr_or
                a_top = a_top2
                mode = 'OR'

        b_raw = qv.with_final(qv.search(con, expr, 100, 3.0, 1.0), 0.2)
        b_all, _, _ = qv.dedupe(b_raw, 10, 0.8, text_cache)
        b_top = qv.clean_top(b_all, text_cache, 0.8, 10)
        if len(b_top) < 10 and mode != 'OR':
            _, _, expr_or, _, _ = qv.build_or_query(con, query)
            b_raw2 = qv.with_final(qv.search(con, expr_or, 100, 3.0, 1.0), 0.2)
            b_all2, _, _ = qv.dedupe(b_raw2, 10, 0.8, text_cache)
            b_top2 = qv.clean_top(b_all2, text_cache, 0.8, 10)
            if len(b_top2) > len(b_top):
                expr = expr_or
                b_top = b_top2
                mode = 'OR'

        modes30[mode] += 1
        if len(b_top[:10]) < 10:
            short_queries.append([query, len(b_top[:10])])
        for rank, row in enumerate(b_top[:10], 1):
            sha1, url = row[0], row[1]
            content = clean_cell(raw_cache.raw(sha1))[:args.content_chars]
            removed = content.count('\ufffd')
            content = content.replace('\ufffd', '')
            rowid += 1
            ws.append([rowid, query, rank, url, content])
            stats['rows'] += 1
            stats['empty_content'] += int(not content)
            stats['max_content'] = max(stats['max_content'], len(content))
            stats['ufffd_removed'] += removed

    run_b = outdir / 'run_B.xlsx'
    run_b_tmp = outdir / 'run_B.xlsx.tmp'
    wb.save(run_b_tmp)
    os.replace(run_b_tmp, run_b)
    con.close()

    atomic_copy(FROZEN_RUN1, outdir / 'run_A.xlsx')
    atomic_copy(FROZEN_RUN1, outdir / f'{STUDENT_ID}{STUDENT_NAME}_run1.xlsx')
    atomic_copy(run_b, outdir / f'{STUDENT_ID}{STUDENT_NAME}_run2.xlsx')

    order1, groups1 = load_urls(outdir / 'run_A.xlsx')
    order2, groups2 = load_urls(outdir / 'run_B.xlsx')
    common = [query for query in order1 if query in groups2]
    overlaps = []
    identical_sets = 0
    identical_order = 0
    different_set_queries = 0
    rank_change_queries = 0
    same_set_reordered_queries = 0
    for query in common:
        left = groups1[query]
        right = groups2[query]
        overlap = len(set(left) & set(right)) / max(1, len(left))
        overlaps.append(overlap)
        same_set = set(left) == set(right)
        identical_sets += int(same_set)
        identical_order += int(left == right)
        different_set_queries += int(not same_set)
        same_order = left == right
        rank_change_queries += int(not same_order)
        same_set_reordered_queries += int(same_set and not same_order)
    summary = {
        'mechanism': 'AND threshold 10 -> 30',
        'and_min': args.and_min,
        'index': args.index,
        'queries': len(queries),
        'rows': stats['rows'],
        'queries_with_10_rows': len(queries) - len(short_queries),
        'short_queries': short_queries,
        'mode_counts_10': modes10,
        'or10_queries': modes10['OR'],
        'or10_pct': round(100 * modes10['OR'] / len(queries), 2),
        'mode_counts_30': modes30,
        'or30_queries': modes30['OR'],
        'or30_pct': round(100 * modes30['OR'] / len(queries), 2),
        'empty_content': stats['empty_content'],
        'max_content_chars': stats['max_content'],
        'ufffd_removed': stats['ufffd_removed'],
        'run1_sha256': sha256(outdir / 'run_A.xlsx'),
        'run2_sha256': sha256(outdir / 'run_B.xlsx'),
        'run1_matches_frozen': sha256(outdir / 'run_A.xlsx') == FROZEN_RUN1_SHA256,
        'overlap_run1_run2_at10_mean': sum(overlaps) / len(overlaps) if overlaps else None,
        'identical_sets': identical_sets,
        'identical_order': identical_order,
        'different_set_queries': different_set_queries,
        'rank_change_queries': rank_change_queries,
        'same_set_reordered_queries': same_set_reordered_queries,
        'outdir': str(outdir),
    }
    tmp = outdir / 'export_summary.json.tmp'
    tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, outdir / 'export_summary.json')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
