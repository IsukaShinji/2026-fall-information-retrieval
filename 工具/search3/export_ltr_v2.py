#!/usr/bin/env python3
"""Export Run A (BM25) and the LTR Run B candidate to xlsx."""

import argparse
import json
import re
import sys
from pathlib import Path

from openpyxl import Workbook

sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0, '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/工具')

import ltr_b_v2 as L
import query_full_index_v2 as qv

ILLEGAL_XML = re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F]')


def clean_cell(value):
    return ILLEGAL_XML.sub('', value)


class RawCache:
    def __init__(self):
        self.cache = {}

    def raw(self, sha1):
        if sha1 not in self.cache:
            path = L.WORK / 'html' / sha1[:2] / f'{sha1}.html'
            self.cache[sha1] = qv.b2.decode_html(path.read_bytes())
        return self.cache[sha1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True)
    ap.add_argument('--queries-json', required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--content-chars', type=int, default=32000)
    args = ap.parse_args()
    model_data = json.loads(Path(args.model).read_text(encoding='utf-8'))
    feature_names = model_data['feature_names']
    scaler = model_data['scaler']
    weights = model_data['weights']
    title_weight = float(model_data['title_weight'])
    limit = int(model_data['limit'])
    data = json.loads(Path(args.queries_json).read_text(encoding='utf-8'))
    queries = [item['query'] for uid in data for item in uid['queries']]
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    con = L.sqlite3.connect(f'file:{L.DEFAULT_INDEX}?mode=ro', uri=True)
    tc = qv.TextCache()
    raw = RawCache()
    wbs = {}
    sheets = {}
    for run in ('A', 'B'):
        wb = Workbook(write_only=True)
        wbs[run] = wb
        sheets[run] = wb.create_sheet('Sheet1')
        sheets[run].append(['id', 'query', 'rank', 'URL', 'content'])
    row_id = {'A': 0, 'B': 0}
    stats = {'queries': len(queries), 'rows': 0, 'short_rows': 0, 'max_content': 0,
             'empty_content': 0, 'overlap': [], 'identical_sets': 0, 'identical_order': 0}
    for query in queries:
        a_top, b_top, _, _ = L.rank_query(
            con, query, weights, scaler, tc, title_weight, limit, 0.8, feature_names)
        a_urls = [r[1] for r in a_top]
        b_urls = [r[1] for r in b_top]
        stats['overlap'].append(len(set(a_urls) & set(b_urls)) / max(1, len(a_urls)))
        stats['identical_sets'] += set(a_urls) == set(b_urls)
        stats['identical_order'] += a_urls == b_urls
        for run, top in (('A', a_top), ('B', b_top)):
            for rank, row in enumerate(top[:10], 1):
                content = clean_cell(raw.raw(row[0]))[:args.content_chars]
                row_id[run] += 1
                sheets[run].append([row_id[run], query, rank, row[1], content])
                stats['rows'] += 1
                stats['max_content'] = max(stats['max_content'], len(content))
                stats['short_rows'] += len(content) < args.content_chars
                stats['empty_content'] += not content
    paths = {}
    for run in ('A', 'B'):
        path = outdir / f'run_{run}.xlsx'
        wbs[run].save(path)
        paths[run] = str(path)
    summary = {
        'index': str(L.DEFAULT_INDEX),
        'model': args.model,
        'queries': stats['queries'],
        'rows': stats['rows'],
        'short_rows': stats['short_rows'],
        'max_content_chars': stats['max_content'],
        'empty_content': stats['empty_content'],
        'a_title_weight': title_weight,
        'b_model': model_data.get('objective'),
        'b_features': feature_names,
        'b_weights': weights,
        'overlap_a_b_mean': sum(stats['overlap']) / len(stats['overlap']),
        'overlap_a_b_identical_sets': stats['identical_sets'],
        'overlap_a_b_identical_order': stats['identical_order'],
        'paths': paths,
    }
    (outdir / 'export_summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
