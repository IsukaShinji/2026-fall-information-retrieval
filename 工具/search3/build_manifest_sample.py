#!/usr/bin/env python3
import csv
import json
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SNAPSHOT = PROJECT / 'crawler/data/backup/full_graph_pagerank_20261023_1023.sqlite'
COVERAGE = PROJECT / 'crawler/data/coverage_ta2026_final.csv'
INPUTS = [WORK / 'pilot_1000.csv', WORK / 'fts5_5000.csv']
OUT = WORK / 'manifest_sample_6000.csv'
SUMMARY = WORK / 'manifest_sample_6000_summary.md'
RESULT = WORK / 'manifest_sample_6000.json'
LOG = WORK / 'logs' / 'build_manifest_sample.log'


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


LOG.write_text('', encoding='utf-8')
samples = {}
for path, source in zip(INPUTS, ('pilot_1000', 'fts5_5000')):
    with path.open(encoding='utf-8', newline='') as fh:
        for row in csv.DictReader(fh):
            sha1 = row['sha1']
            if sha1 not in samples:
                samples[sha1] = {
                    'sha1': sha1,
                    'sample_source': source,
                    'bytes': row.get('bytes', ''),
                    'shard': row.get('shard', ''),
                    'path': row.get('path', ''),
                }
            elif source not in samples[sha1]['sample_source']:
                samples[sha1]['sample_source'] += '+' + source
log(f'sample_rows={sum(1 for _ in INPUTS[0].open(encoding="utf-8")) + sum(1 for _ in INPUTS[1].open(encoding="utf-8")) - 2} unique={len(samples)}')

page_variants = defaultdict(list)
conn = sqlite3.connect(f'file:{SNAPSHOT}?mode=ro', uri=True)
shas = list(samples)
for start in range(0, len(shas), 500):
    chunk = shas[start:start + 500]
    marks = ','.join('?' for _ in chunk)
    sql = f'''SELECT p.content_sha1, p.url_id, p.title, p.content_path, p.content_bytes,
                     u.canon, COALESCE(u.raw_first, u.canon) AS page_url, COALESCE(pr.pr, 0) AS pr
              FROM page p
              JOIN url u ON u.id = p.url_id
              LEFT JOIN pagerank pr ON pr.url_id = p.url_id
              WHERE p.content_sha1 IN ({marks})'''
    for row in conn.execute(sql, chunk):
        page_variants[row[0]].append({
            'url_id': row[1], 'title': row[2] or '', 'content_path': row[3] or '',
            'content_bytes': row[4] or 0, 'canon': row[5] or '',
            'page_url': row[6] or '', 'pagerank': row[7] or 0.0,
        })
conn.close()
log(f'page_variants={sum(len(v) for v in page_variants.values())} sha1_hit={len(page_variants)}')

chosen = {}
for sha1, info in samples.items():
    variants = page_variants.get(sha1, [])
    if not variants:
        chosen[sha1] = dict(info, canon='', page_url='', title='', content_path=info['path'],
                            content_bytes=0, pagerank=0.0, page_variants=0)
        continue
    best = sorted(variants, key=lambda v: (-v['pagerank'], v['url_id']))[0]
    chosen[sha1] = dict(info, **best, page_variants=len(variants))

canon_to_ta = defaultdict(list)
sample_canons = {v['canon'] for v in chosen.values() if v['canon']}
coverage_rows = 0
with COVERAGE.open(encoding='utf-8-sig', newline='') as fh:
    for row in csv.DictReader(fh):
        coverage_rows += 1
        canon = row.get('canon') or ''
        if canon in sample_canons:
            canon_to_ta[canon].append(row.get('ta_url') or '')
        if coverage_rows % 100000 == 0:
            log(f'coverage={coverage_rows}')
log(f'coverage_rows={coverage_rows} matched_canons={len(canon_to_ta)}')

fields = ['sha1', 'sample_source', 'bytes', 'shard', 'path', 'content_path', 'content_bytes',
          'page_url', 'canon', 'title', 'pagerank', 'page_variants', 'ta_url_count', 'ta_url_examples']
with OUT.open('w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=fields)
    w.writeheader()
    for sha1 in sorted(chosen):
        row = chosen[sha1]
        tas = canon_to_ta.get(row['canon'], [])
        w.writerow({**{k: row[k] for k in fields[:12]},
                    'ta_url_count': len(tas),
                    'ta_url_examples': ' | '.join(tas[:3])})

hit = sum(1 for r in chosen.values() if r['canon'] in canon_to_ta)
no_page = sum(1 for r in chosen.values() if not r['canon'])
summary = {
    'sample_unique': len(chosen),
    'page_hit': len(chosen) - no_page,
    'page_missing': no_page,
    'coverage_rows': coverage_rows,
    'matched_canons': len(canon_to_ta),
    'manifest_coverage_hit': hit,
    'manifest_coverage_missing': len(chosen) - hit,
    'multi_page_variants': sum(1 for r in chosen.values() if r['page_variants'] > 1),
    'multi_ta_url': sum(1 for r in chosen.values() if len(canon_to_ta.get(r['canon'], [])) > 1),
}
RESULT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
lines = ['# Manifest 6,000 页样本首版', '']
for k, v in summary.items():
    lines.append(f'- {k}: {v}')
lines.append(f'- 输出: `{OUT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'result={RESULT} summary={SUMMARY} out={OUT}')
