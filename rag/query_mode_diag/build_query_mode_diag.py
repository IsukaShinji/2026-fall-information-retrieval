#!/usr/bin/env python3
"""Read-only diagnosis of query modes and dropped high-df terms."""

import collections
import csv
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0, str(PROJECT / '工具/search3'))
sys.path.insert(0, str(PROJECT))

import ltr_b_v2 as L
import query_full_index_v2 as qv

OUT = Path(__file__).resolve().parent
QUESTION_WORDS = ['怎么', '什么', '哪些', '如何', '需要', '可以', '是否', '请问', '多少', '什么时候', '的', '了']


def diagnose(split, qrels, con):
    rows = []
    for query in qrels:
        original, used_after_or, expr, mode, n = qv.build_query(con, query)
        used = [t for t in original if t not in qv.DOMAIN_STOP] or list(original)
        dropped = [t for t in used if t not in used_after_or]
        and_expr = ' '.join(qv.quote(t) for t in used)
        n_and = qv.count_hits(con, and_expr)
        qwords = [t for t in original if t in QUESTION_WORDS]
        rows.append({
            'split': split,
            'query': query,
            'mode': mode,
            'n_and': n_and,
            'n_final': n,
            'tokens': ' | '.join(original),
            'used_tokens': ' | '.join(used),
            'dropped': ' | '.join(dropped),
            'n_dropped': len(dropped),
            'question_hits': ' | '.join(qwords),
            'n_question_hits': len(qwords),
        })
    return rows


def summarize(rows):
    out = {'nq': len(rows), 'and': 0, 'or': 0}
    for row in rows:
        if row['mode'] == 'AND':
            out['and'] += 1
        else:
            out['or'] += 1
    out['or_pct'] = round(100 * out['or'] / out['nq'], 2) if out['nq'] else 0.0
    return out


def main():
    meta, variants = L.load_meta()
    q22, _, _ = L.load_qrels('2022秋标注.xlsx', meta, variants)
    q24, _, _ = L.load_qrels('2024秋标注.xlsx', meta, variants)
    q25, _, _ = L.load_qrels('2025秋标注.xlsx', meta, variants)
    dev = L.merge_qrels((q22, q24))
    dev_eval = {q: d for q, d in dev.items() if any(rel > 0 for rel in d.values())}
    val_eval = {q: d for q, d in q25.items() if any(rel > 0 for rel in d.values())}

    con = sqlite3.connect(f'file:{L.DEFAULT_INDEX}?mode=ro', uri=True)
    dev_rows = diagnose('dev', dev_eval, con)
    val_rows = diagnose('val', val_eval, con)
    all_rows = dev_rows + val_rows

    fields = list(all_rows[0])
    with (OUT / 'query_mode_diag.csv').open('w', encoding='utf-8', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    dropped_counter = collections.Counter()
    dropped_queries = collections.defaultdict(list)
    for row in all_rows:
        for term in [t for t in row['dropped'].split(' | ') if t]:
            dropped_counter[term] += 1
            if len(dropped_queries[term]) < 3:
                dropped_queries[term].append(row['query'])
    df_cache = {}
    for term in dropped_counter:
        df_cache[term] = qv.count_hits(con, qv.quote(term))
    top_dropped = [
        {
            'term': term,
            'count': count,
            'df': df_cache[term],
            'examples': dropped_queries[term],
        }
        for term, count in sorted(
            dropped_counter.items(),
            key=lambda kv: (-kv[1], -df_cache[kv[0]], kv[0]),
        )[:10]
    ]

    def question_dist(rows):
        dist = collections.Counter()
        for row in rows:
            dist[min(row['n_question_hits'], 3)] += 1
        return {
            '0': dist[0], '1': dist[1], '2': dist[2], '3+': dist[3],
            'mean': round(sum(r['n_question_hits'] for r in rows) / len(rows), 3),
        }

    report = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'source_index': str(L.DEFAULT_INDEX),
        'question_words': QUESTION_WORDS,
        'summary': {
            'dev': summarize(dev_rows),
            'val': summarize(val_rows),
            'overall': summarize(all_rows),
        },
        'top_dropped': top_dropped,
        'question_distribution': {
            'dev': question_dist(dev_rows),
            'val': question_dist(val_rows),
            'overall': question_dist(all_rows),
        },
    }
    (OUT / 'query_mode_diag.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    lines = [
        '# Query mode diagnosis（2026-11-24）',
        '',
        '## 汇总',
        '',
        '| split | nq | AND | OR | OR 占比 |',
        '| --- | ---: | ---: | ---: | ---: |',
    ]
    for split in ('dev', 'val', 'overall'):
        item = report['summary'][split]
        lines.append(f"| {split} | {item['nq']} | {item['and']} | {item['or']} | {item['or_pct']}% |")

    lines += [
        '',
        '## OR 模式被丢的高 df 词（Top 10）',
        '',
        '| 词 | 被丢次数 | df | 示例 query |',
        '| --- | ---: | ---: | --- |',
    ]
    for item in top_dropped:
        examples = '；'.join(item['examples'])
        lines.append(f"| {item['term']} | {item['count']} | {item['df']} | {examples} |")

    lines += [
        '',
        '## 疑问/虚词命中分布',
        '',
        '| split | 0 | 1 | 2 | 3+ | 均值 |',
        '| --- | ---: | ---: | ---: | ---: | ---: |',
    ]
    for split in ('dev', 'val', 'overall'):
        item = report['question_distribution'][split]
        lines.append(f"| {split} | {item['0']} | {item['1']} | {item['2']} | {item['3+']} | {item['mean']} |")

    lines += [
        '',
        '## OR 模式 query 明细',
        '',
        '| split | query | AND 命中 | 最终命中 | 被丢词 |',
        '| --- | --- | ---: | ---: | --- |',
    ]
    for row in all_rows:
        if row['mode'] == 'OR':
            lines.append(
                f"| {row['split']} | {row['query']} | {row['n_and']} | {row['n_final']} | {row['dropped'] or '—'} |")

    (OUT / 'query_mode_diag.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    hashes = []
    for name in ('build_query_mode_diag.py', 'query_mode_diag.csv', 'query_mode_diag.json', 'query_mode_diag.md'):
        digest = hashlib.sha256((OUT / name).read_bytes()).hexdigest()
        hashes.append(f'{digest}  {name}')
    (OUT / 'SHA256SUMS').write_text('\n'.join(hashes) + '\n', encoding='utf-8')

    print(json.dumps(report['summary'], ensure_ascii=False, indent=2))
    print(json.dumps(report['question_distribution'], ensure_ascii=False, indent=2))
    print(json.dumps(top_dropped, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
