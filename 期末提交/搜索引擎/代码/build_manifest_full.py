#!/usr/bin/env python3
import csv
import json
import sqlite3
import time
from collections import Counter
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
CLASS_DB = WORK / 'gap_classification.sqlite'
PAGES = PROJECT / 'crawler/data/pages.csv'
PAGERANK = PROJECT / 'crawler/data/pagerank_global_20261023.csv'
LOOKUP = WORK / 'manifest_lookup.sqlite'
OUT = WORK / 'manifest_full_544615.csv'
SUMMARY = WORK / 'manifest_full_summary.md'
RESULT = WORK / 'manifest_full_summary.json'
LOG = WORK / 'logs' / 'manifest_full.log'


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def load_csv_table(conn, path, table, fields):
    conn.execute(f'CREATE TABLE {table} ({",".join(f"{f} TEXT" for f in fields)})')
    n = 0
    batch = []
    with path.open(encoding='utf-8-sig', newline='') as fh:
        for row in csv.DictReader(fh):
            batch.append(tuple(row.get(f) or '' for f in fields))
            n += 1
            if len(batch) >= 10000:
                conn.executemany(f'INSERT INTO {table} VALUES ({",".join("?" for _ in fields)})', batch)
                batch.clear()
                log(f'{table}={n}')
    if batch:
        conn.executemany(f'INSERT INTO {table} VALUES ({",".join("?" for _ in fields)})', batch)
    conn.commit()
    log(f'{table}_done={n}')


def rank_match(match):
    return {'strict': 0, 'scheme': 1, 'slash': 2}.get((match or '').lower(), 3)


def url_variants(url):
    yield url
    if url.startswith('http://'):
        yield 'https://' + url[7:]
    elif url.startswith('https://'):
        yield 'http://' + url[8:]
    if url.endswith('/'):
        yield url.rstrip('/')
    else:
        yield url + '/'


LOG.write_text('', encoding='utf-8')
if LOOKUP.exists():
    raise SystemExit(f'refusing to overwrite {LOOKUP}')
if OUT.exists():
    raise SystemExit(f'refusing to overwrite {OUT}')
lookup = sqlite3.connect(LOOKUP)
lookup.execute('PRAGMA journal_mode=OFF')
lookup.execute('PRAGMA synchronous=OFF')
load_csv_table(lookup, PAGES, 'pages', ['url', 'title'])
lookup.execute('CREATE INDEX pages_url_idx ON pages(url)')
load_csv_table(lookup, PAGERANK, 'pr', ['url', 'pagerank'])
lookup.execute('CREATE INDEX pr_url_idx ON pr(url)')
lookup.commit()

def lookup_title(url):
    for v in url_variants(url):
        row = lookup.execute('SELECT title FROM pages WHERE url=? LIMIT 1', (v,)).fetchone()
        if row and row[0]:
            return row[0]
    return ''


def lookup_pr(url):
    for v in url_variants(url):
        row = lookup.execute('SELECT pagerank FROM pr WHERE url=? LIMIT 1', (v,)).fetchone()
        if row and row[0]:
            try:
                return float(row[0])
            except ValueError:
                pass
    return 0.0


cls = sqlite3.connect(CLASS_DB)
cls.execute('CREATE TABLE IF NOT EXISTS sha1_stats AS '
            "SELECT sha1, COUNT(DISTINCT canon) AS canon_count FROM class_map "
            "WHERE class='A' AND sha1<>'' GROUP BY sha1")
cls.commit()
canon_counts = dict(cls.execute('SELECT sha1,canon_count FROM sha1_stats'))
log(f'sha1_stats={len(canon_counts)}')

best = {}
rows = 0
q = '''SELECT m.sha1,m.canon,m.source,c.ta_url,c.match
       FROM class_map m JOIN cov c ON c.canon=m.canon
       WHERE m.class='A' AND m.sha1<>'' '''
for sha1, canon, source, ta_url, match in cls.execute(q):
    rows += 1
    ta_url = ta_url or canon
    key = (rank_match(match), len(ta_url), ta_url, canon)
    rec = best.get(sha1)
    if rec is None:
        best[sha1] = {'key': key, 'sha1': sha1, 'ta_url': ta_url, 'canon': canon,
                      'match': match, 'source': source, 'candidates': 1}
    else:
        rec['candidates'] += 1
        if key < rec['key']:
            rec.update({'key': key, 'ta_url': ta_url, 'canon': canon,
                        'match': match, 'source': source})
log(f'A_rows={rows} unique_sha1={len(best)}')

fields = ['sha1','ta_url','canon','match','title','pagerank','content_path',
          'canon_count','ta_url_candidates','source']
match_counts = Counter()
title_missing = 0
pr_missing = 0
with OUT.open('w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=fields)
    w.writeheader()
    for i, sha1 in enumerate(best, 1):
        rec = best[sha1]
        title = lookup_title(rec['ta_url']) or lookup_title(rec['canon'])
        pr = lookup_pr(rec['ta_url'])
        if not pr:
            pr = lookup_pr(rec['canon'])
        if not title:
            title_missing += 1
        if not pr:
            pr_missing += 1
        match_counts[rec['match'] or 'unknown'] += 1
        path = f'crawler/data/html/{sha1[:2]}/{sha1}.html'
        w.writerow({'sha1': sha1, 'ta_url': rec['ta_url'], 'canon': rec['canon'],
                    'match': rec['match'], 'title': title, 'pagerank': pr,
                    'content_path': path, 'canon_count': canon_counts.get(sha1, 1),
                    'ta_url_candidates': rec['candidates'], 'source': rec['source']})
        if i % 50000 == 0:
            log(f'written={i}/{len(best)}')
lookup.close()
cls.close()

result = {
    'unique_sha1': len(best),
    'A_rows': rows,
    'avg_canon_per_sha1': rows / len(best) if best else 0,
    'match_counts': dict(match_counts),
    'title_missing': title_missing,
    'pagerank_missing': pr_missing,
    'source_counts': dict(Counter(r['source'] for r in best.values())),
    'multi_canon_sha1': sum(1 for sha1 in best if canon_counts.get(sha1, 1) > 1),
}
RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
lines = ['# 全量 manifest 首版', '']
for k, v in result.items():
    lines.append(f'- {k}: {v}')
lines.append(f'- 输出: `{OUT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'done result={RESULT} summary={SUMMARY}')
