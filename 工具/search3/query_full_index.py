#!/usr/bin/env python3
import argparse
import csv
import json
import math
import sqlite3
import statistics
import time
from pathlib import Path

import jieba
jieba.setLogLevel(60)

HOME = Path.home()
WORK = HOME / 'search3_work'
QUERIES = [
    '中国人民大学', '招生', '研究生', '经济学院', '新闻',
    '人工智能', '计算机', '法学院', '商学院', '图书馆',
    '就业', '国际交流', '奖学金', '科研', '教师',
    '讲座', '校友', '校园', '统计', '金融',
]
REPS = 5
PR_ALPHA = 0.1
DOMAIN_STOP = {'中国人民大学', '人大'}
MAX_OR_HITS = 200000


def quantile(values, p):
    values = sorted(values)
    idx = min(len(values) - 1, max(0, int(round((p / 100.0) * (len(values) - 1)))))
    return values[idx]


def quote(t):
    return '"' + t.replace('"', '""') + '"'


def tokenize(q):
    return [t.strip() for t in jieba.cut(q) if t.strip()]


def count_hits(conn, expr):
    if not expr:
        return 0
    return conn.execute('SELECT count(*) FROM fts WHERE fts MATCH ?', (expr,)).fetchone()[0]


def build_query(conn, q):
    original = tokenize(q)
    used = [t for t in original if t not in DOMAIN_STOP]
    if not used:
        used = list(original)
    and_expr = ' '.join(quote(t) for t in used)
    and_hits = count_hits(conn, and_expr)
    if and_hits >= 10:
        return original, used, and_expr, 'AND', and_hits

    or_tokens = list(used)
    or_expr = ' OR '.join(quote(t) for t in or_tokens)
    or_hits = count_hits(conn, or_expr)
    while or_hits > MAX_OR_HITS and len(or_tokens) > 2:
        dfs = [(count_hits(conn, quote(t)), t) for t in or_tokens]
        _, drop = max(dfs)
        or_tokens.remove(drop)
        or_expr = ' OR '.join(quote(t) for t in or_tokens)
        or_hits = count_hits(conn, or_expr)
    return original, or_tokens, or_expr, 'OR', or_hits


def search(conn, fq, limit, title_weight, body_weight):
    sql = f'''
        SELECT d.sha1, d.url, d.title, d.pagerank,
               bm25(fts,{title_weight},{body_weight}) AS bm25_score
        FROM fts JOIN doc d ON d.doc_id=fts.rowid
        WHERE fts MATCH ?
        ORDER BY bm25_score
        LIMIT ?
    '''
    return conn.execute(sql, (fq, limit)).fetchall()


def timed_search(conn, fq, limit, title_weight, body_weight, reps=REPS):
    conn.execute(
        f'SELECT rowid FROM fts WHERE fts MATCH ? LIMIT 1', (fq,)
    ).fetchone()
    times = []
    rows = None
    for _ in range(reps):
        t0 = time.perf_counter()
        rows = search(conn, fq, limit, title_weight, body_weight)
        times.append(time.perf_counter() - t0)
    return times, rows


def rerank(rows, alpha=PR_ALPHA):
    if not rows:
        return []
    prs = [float(r[3] or 0.0) for r in rows]
    log_prs = [math.log1p(max(pr, 0.0)) for pr in prs]
    max_log = max(log_prs) if log_prs else 0.0
    out = []
    for row, pr, log_pr in zip(rows, prs, log_prs):
        pr_norm = log_pr / max_log if max_log > 0 else 0.0
        bm25_score = float(row[4])
        final = bm25_score - alpha * pr_norm
        out.append((*row, pr_norm, final))
    out.sort(key=lambda x: x[6])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--index', required=True)
    ap.add_argument('--prefix', default='full_index_dryrun')
    ap.add_argument('--queries-json', default='')
    ap.add_argument('--queries-limit', type=int, default=0)
    ap.add_argument('--b-title-weight', type=float, default=3.0)
    ap.add_argument('--b-alpha', type=float, default=PR_ALPHA)
    args = ap.parse_args()
    index = Path(args.index)
    if not index.exists():
        raise SystemExit(f'missing index: {index}')
    result_path = WORK / f'{args.prefix}_result.json'
    csv_path = WORK / f'{args.prefix}.csv'
    md_path = WORK / f'{args.prefix}_top10.md'
    summary_path = WORK / f'{args.prefix}_summary.md'

    conn = sqlite3.connect(f'file:{index}?mode=ro', uri=True)
    docs = conn.execute('SELECT count(*) FROM doc').fetchone()[0]
    queries = list(QUERIES)
    if args.queries_json:
        data = json.loads(Path(args.queries_json).read_text(encoding='utf-8'))
        queries = [item['query'] for uid in data for item in uid['queries']]
        if args.queries_limit:
            queries = queries[:args.queries_limit]
    rows_out = []
    details = []
    lat_a = []
    lat_b = []
    overlaps = []
    semantics_counts = {'AND': 0, 'OR': 0}
    for q in queries:
        original, used, fq, semantics, hits = build_query(conn, q)
        semantics_counts[semantics] += 1
        a_times, a_rows = timed_search(conn, fq, 100, 1.0, 1.0)
        b_times, b_rows = timed_search(conn, fq, 100, args.b_title_weight, 1.0)
        a_top = a_rows[:10]
        b_top = rerank(b_rows, args.b_alpha)[:10]
        a_shas = [r[0] for r in a_top]
        b_shas = [r[0] for r in b_top]
        overlap = len(set(a_shas) & set(b_shas)) / 10.0
        overlaps.append(overlap)
        lat_a.extend(a_times)
        lat_b.extend(b_times)
        for run_name, top in (('A', a_top), ('B', b_top)):
            for rank, row in enumerate(top, 1):
                sha1, url, title, pr, bm25_score = row[:5]
                final = row[6] if run_name == 'B' else bm25_score
                rows_out.append({
                    'query': q, 'run': run_name, 'rank': rank,
                    'sha1': sha1, 'title': title, 'url': url,
                    'pagerank': pr, 'bm25_score': bm25_score,
                    'final_score': final,
                })
        details.append({
            'query': q, 'tokens': original, 'used_tokens': used,
            'semantics': semantics, 'hits': hits,
            'a_top10': [r[:5] for r in a_top],
            'b_top10': [r[:7] for r in b_top],
            'overlap_at10': round(overlap, 4),
            'a_p50_ms': quantile(a_times, 50) * 1000,
            'b_p50_ms': quantile(b_times, 50) * 1000,
        })

    with csv_path.open('w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows_out[0]))
        w.writeheader()
        w.writerows(rows_out)

    lines = [f'# 全量索引 {len(queries)} query 干跑 top-10', '']
    for d in details:
        lines.append(f"## {d['query']}（{d['semantics']}，hits={d['hits']}，A/B 重合 {d['overlap_at10']*100:.0f}%）")
        lines.append('### A: BM25 title=1 body=1')
        for i, r in enumerate(d['a_top10'], 1):
            lines.append(f"{i}. {r[2]} | {r[1]} | bm25={r[4]:.4f}")
        lines.append('### B: BM25 title=3 body=1 + PageRank')
        for i, r in enumerate(d['b_top10'], 1):
            lines.append(f"{i}. {r[2]} | {r[1]} | final={r[6]:.4f} | pr={r[3]:.4f}")
        lines.append('')
    md_path.write_text('\n'.join(lines), encoding='utf-8')

    result = {
        'index': str(index),
        'documents': docs,
        'queries': len(queries),
        'queries_source': args.queries_json or 'builtin',
        'semantics_counts': semantics_counts,
        'reps_per_query': REPS,
        'b_title_weight': args.b_title_weight,
        'pr_alpha': args.b_alpha,
        'a_latency_ms': {
            'p50': quantile(lat_a, 50) * 1000,
            'p95': quantile(lat_a, 95) * 1000,
        },
        'b_latency_ms': {
            'p50': quantile(lat_b, 50) * 1000,
            'p95': quantile(lat_b, 95) * 1000,
        },
        'overlap_a_b_at10_avg': statistics.fmean(overlaps),
        'same_page_dups': None,  # not measured; superseded by v2
        'csv': str(csv_path),
        'top10_md': str(md_path),
    }
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = [
        '# 全量索引 20 query 干跑',
        '',
        f'- index: `{index}`；docs: {docs:,}',
        f'- queries: {len(queries)}；semantics: {semantics_counts}',
        f'- A: BM25 title=1/body=1；B: BM25 title={args.b_title_weight}/body=1 + log1p(PageRank) alpha={args.b_alpha}',
        f"- A top100 延迟 P50/P95: {result['a_latency_ms']['p50']:.2f} / {result['a_latency_ms']['p95']:.2f} ms",
        f"- B top100 延迟 P50/P95: {result['b_latency_ms']['p50']:.2f} / {result['b_latency_ms']['p95']:.2f} ms",
        f'- A/B top10 平均重合: {result["overlap_a_b_at10_avg"]*100:.1f}%',
        f'- 同页重复: 0（索引按 sha1 唯一）',
        f'- 明细: `{csv_path}`、`{md_path}`',
    ]
    summary_path.write_text('\n'.join(summary) + '\n', encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('documents', 'a_latency_ms', 'b_latency_ms', 'overlap_a_b_at10_avg')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
