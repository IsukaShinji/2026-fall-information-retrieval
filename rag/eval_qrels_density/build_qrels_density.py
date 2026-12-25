#!/usr/bin/env python3
"""Read-only qrels density audit for Work3 dev/val."""

import collections
import csv
import hashlib
import json
import statistics as st
import sys
from datetime import datetime, timezone
from pathlib import Path

import openpyxl

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0, str(PROJECT / '工具/search3'))
sys.path.insert(0, str(PROJECT))

import ltr_b_v2 as L

OUT = Path(__file__).resolve().parent
YEAR_FILES = {
    2022: '2022秋标注.xlsx',
    2024: '2024秋标注.xlsx',
    2025: '2025秋标注.xlsx',
}


def read_raw(name):
    wb = openpyxl.load_workbook(L.BASE / name, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    header = rows[0]
    qi = header.index('query')
    ri = header.index('rel')
    total = collections.Counter()
    positive = collections.Counter()
    for row in rows[1:]:
        query = str(row[qi])
        total[query] += 1
        if int(row[ri]) > 0:
            positive[query] += 1
    wb.close()
    return total, positive


def summarize(values):
    values = list(values)
    nonzero = [v for v in values if v > 0]
    return {
        'queries': len(values),
        'zero_positive': len(values) - len(nonzero),
        'eval_queries': len(nonzero),
        'median': st.median(nonzero) if nonzero else None,
        'mean': round(sum(nonzero) / len(nonzero), 4) if nonzero else None,
        'min': min(nonzero) if nonzero else None,
        'max': max(nonzero) if nonzero else None,
        'le3': sum(1 for v in nonzero if v <= 3),
        'le5': sum(1 for v in nonzero if v <= 5),
    }


def main():
    raw_total = {}
    raw_positive = {}
    raw_queries = {}
    for year, name in YEAR_FILES.items():
        raw_total[year], raw_positive[year] = read_raw(name)
        raw_queries[year] = set(raw_total[year])

    meta, variants = L.load_meta()
    mapped = {}
    mapped_meta = {}
    for year, name in YEAR_FILES.items():
        qrels, raw_rows, mapped_rows = L.load_qrels(name, meta, variants)
        mapped[year] = qrels
        mapped_meta[year] = {
            'raw_rows': raw_rows,
            'mapped_rows': mapped_rows,
            'mapping_rate': round(mapped_rows / raw_rows, 4),
            'queries_in_dict': len(qrels),
        }

    dev = L.merge_qrels((mapped[2022], mapped[2024]))
    groups = {
        'shared': mapped[2022].keys() & mapped[2024].keys(),
        '2022_only': mapped[2022].keys() - mapped[2024].keys(),
        '2024_new': mapped[2024].keys() - mapped[2022].keys(),
    }

    positive = lambda docs: sum(1 for rel in docs.values() if rel > 0)

    dev_groups = {}
    for name, queries in groups.items():
        values = [positive(dev[q]) for q in queries]
        dev_groups[name] = {'mapped_queries': len(queries), **summarize(values)}

    dev_values = [positive(docs) for docs in dev.values()]

    per_query = []
    for query in sorted(raw_queries[2022] | raw_queries[2024]):
        in22 = query in raw_queries[2022]
        in24 = query in raw_queries[2024]
        m22 = len(mapped[2022].get(query, {}))
        m24 = len(mapped[2024].get(query, {}))
        per_query.append({
            'query': query,
            'in_2022': in22,
            'in_2024': in24,
            'raw_group': 'shared' if in22 and in24 else ('2022_only' if in22 else '2024_new'),
            'mapped_group': 'shared' if m22 and m24 else (
                'only_2022_mapped' if m22 else ('2024_new' if m24 else 'unmapped')),
            'raw_rows_2022': raw_total[2022].get(query, 0),
            'raw_pos_2022': raw_positive[2022].get(query, 0),
            'raw_rows_2024': raw_total[2024].get(query, 0),
            'raw_pos_2024': raw_positive[2024].get(query, 0),
            'mapped_rows_2022': m22,
            'mapped_pos_2022': positive(mapped[2022].get(query, {})),
            'mapped_rows_2024': m24,
            'mapped_pos_2024': positive(mapped[2024].get(query, {})),
            'merged_rows': len(dev.get(query, {})),
            'merged_pos': positive(dev.get(query, {})),
            'in_dev_eval': positive(dev.get(query, {})) > 0,
        })

    report = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'sources': {str(k): v for k, v in YEAR_FILES.items()},
        'raw_query_overlap': {
            '2022': len(raw_queries[2022]),
            '2024': len(raw_queries[2024]),
            '2025': len(raw_queries[2025]),
            '2022_and_2024': len(raw_queries[2022] & raw_queries[2024]),
            '2022_only': len(raw_queries[2022] - raw_queries[2024]),
            '2024_new': len(raw_queries[2024] - raw_queries[2022]),
            '2025_and_2022': len(raw_queries[2025] & raw_queries[2022]),
            '2025_and_2024': len(raw_queries[2025] & raw_queries[2024]),
        },
        'raw_positive': {
            str(year): summarize([raw_positive[year].get(q, 0) for q in raw_queries[year]])
            for year in YEAR_FILES
        },
        'raw_positive_mean_all_queries': {
            str(year): round(sum(raw_positive[year].values()) / len(raw_queries[year]), 4)
            for year in YEAR_FILES
        },
        'group_definition': {
            'json_dev_groups': 'mapped dict membership: query has >=1 mapped row in that year',
            'csv_raw_group': 'raw xlsx query string membership',
            'csv_mapped_group': 'mapped_rows_2022 / mapped_rows_2024 > 0',
        },
        'mapped': {str(k): v for k, v in mapped_meta.items()},
        'dev': {
            'merged_queries': len(dev),
            'eval_queries': sum(1 for v in dev_values if v > 0),
            'dropped': sum(1 for v in dev_values if v == 0),
            **summarize(dev_values),
            'groups': dev_groups,
        },
        'val_2025': summarize([positive(d) for d in mapped[2025].values()]),
    }

    (OUT / 'qrels_density.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    fields = list(per_query[0])
    with (OUT / 'qrels_density_per_query.csv').open('w', encoding='utf-8', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(per_query)

    lines = []
    for name in ('qrels_density.json', 'qrels_density_per_query.csv'):
        digest = hashlib.sha256((OUT / name).read_bytes()).hexdigest()
        lines.append(f'{digest}  {name}')
    (OUT / 'SHA256SUMS').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps(report['dev'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
