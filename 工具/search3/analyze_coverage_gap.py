#!/usr/bin/env python3
import csv
import json
import sqlite3
import time
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SNAPSHOT = PROJECT / 'crawler/data/backup/full_graph_pagerank_20261023_1023.sqlite'
COVERAGE = PROJECT / 'crawler/data/coverage_ta2026_final.csv'
BACKFILL = PROJECT / 'crawler/data/backfill_pages_with_aliases_20261022.csv'
PAGES_ALIASES = PROJECT / 'crawler/data/pages_with_aliases.csv'
DB = WORK / 'coverage_gap.sqlite'
RESULT = WORK / 'coverage_gap.json'
SUMMARY = WORK / 'coverage_gap_summary.md'
LOG = WORK / 'logs' / 'coverage_gap.log'


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def stream_csv(path, fields, table, conn):
    n = 0
    with path.open(encoding='utf-8-sig', newline='') as fh:
        batch = []
        for row in csv.DictReader(fh):
            batch.append(tuple(row.get(f) or '' for f in fields))
            n += 1
            if len(batch) >= 10000:
                conn.executemany(f'INSERT OR IGNORE INTO {table} VALUES ({",".join("?" for _ in fields)})', batch)
                batch.clear()
                log(f'{table}={n}')
        if batch:
            conn.executemany(f'INSERT OR IGNORE INTO {table} VALUES ({",".join("?" for _ in fields)})', batch)
    return n


if DB.exists():
    raise SystemExit(f'refusing to overwrite {DB}')
LOG.write_text('', encoding='utf-8')
conn = sqlite3.connect(DB)
conn.execute('PRAGMA journal_mode=OFF')
conn.execute('PRAGMA synchronous=OFF')
conn.execute('CREATE TABLE page_canon(canon TEXT PRIMARY KEY, sha1 TEXT, path TEXT, title TEXT)')
conn.execute('CREATE TABLE coverage(canon TEXT, ta_url TEXT, match TEXT, hit TEXT)')
conn.execute('CREATE TABLE backfill(url TEXT PRIMARY KEY)')
conn.execute('CREATE TABLE pages_alias(url TEXT PRIMARY KEY)')

# Sequential page scan; no fetchall.
n = 0
batch = []
src = sqlite3.connect(f'file:{SNAPSHOT}?mode=ro', uri=True)
for canon, sha1, path, title in src.execute(
        'SELECT u.canon, p.content_sha1, p.content_path, p.title FROM page p JOIN url u ON u.id=p.url_id'):
    batch.append((canon or '', sha1 or '', path or '', title or ''))
    n += 1
    if len(batch) >= 10000:
        conn.executemany('INSERT OR IGNORE INTO page_canon VALUES (?,?,?,?)', batch)
        batch.clear()
        log(f'page={n}')
if batch:
    conn.executemany('INSERT OR IGNORE INTO page_canon VALUES (?,?,?,?)', batch)
src.close()
log(f'page_done={n}')

coverage_rows = stream_csv(COVERAGE, ['canon', 'ta_url', 'match', 'hit'], 'coverage', conn)
backfill_rows = stream_csv(BACKFILL, ['url'], 'backfill', conn)
alias_rows = stream_csv(PAGES_ALIASES, ['url'], 'pages_alias', conn)
conn.commit()

queries = {
    'page_canon_distinct': 'SELECT COUNT(*) FROM page_canon',
    'coverage_rows': 'SELECT COUNT(*) FROM coverage',
    'coverage_canons': 'SELECT COUNT(DISTINCT canon) FROM coverage',
    'missing_rows': 'SELECT COUNT(*) FROM coverage c LEFT JOIN page_canon p ON p.canon=c.canon WHERE p.canon IS NULL',
    'missing_canons': 'SELECT COUNT(DISTINCT c.canon) FROM coverage c LEFT JOIN page_canon p ON p.canon=c.canon WHERE p.canon IS NULL',
    'missing_hit0_rows': "SELECT COUNT(*) FROM coverage c LEFT JOIN page_canon p ON p.canon=c.canon WHERE p.canon IS NULL AND c.hit='0'",
    'missing_hit1_rows': "SELECT COUNT(*) FROM coverage c LEFT JOIN page_canon p ON p.canon=c.canon WHERE p.canon IS NULL AND c.hit='1'",
    'missing_in_backfill': 'SELECT COUNT(*) FROM coverage c LEFT JOIN page_canon p ON p.canon=c.canon JOIN backfill b ON b.url=c.canon WHERE p.canon IS NULL',
    'missing_in_pages_alias': 'SELECT COUNT(*) FROM coverage c LEFT JOIN page_canon p ON p.canon=c.canon JOIN pages_alias a ON a.url=c.canon WHERE p.canon IS NULL',
}
metrics = {k: conn.execute(q).fetchone()[0] for k, q in queries.items()}
metrics.update({'backfill_rows': backfill_rows, 'pages_alias_rows': alias_rows})
examples = [dict(zip(('canon','ta_url','match','hit','in_backfill','in_pages_alias'), row))
            for row in conn.execute('''SELECT c.canon,c.ta_url,c.match,c.hit,
                                               CASE WHEN b.url IS NULL THEN 0 ELSE 1 END,
                                               CASE WHEN a.url IS NULL THEN 0 ELSE 1 END
                                        FROM coverage c LEFT JOIN page_canon p ON p.canon=c.canon
                                        LEFT JOIN backfill b ON b.url=c.canon
                                        LEFT JOIN pages_alias a ON a.url=c.canon
                                        WHERE p.canon IS NULL LIMIT 20''')]
conn.close()
RESULT.write_text(json.dumps({'metrics': metrics, 'examples': examples},
                             ensure_ascii=False, indent=2), encoding='utf-8')
lines = ['# TA canon 缺口方向', '']
for k, v in metrics.items():
    lines.append(f'- {k}: {v}')
lines.append('')
lines.append('- 说明：missing 是 coverage 的 canon 在快照 page 中找不到；backfill/pages_alias 只有 url/title，不能恢复 sha1 或正文。')
lines.append(f'- 证据: `{RESULT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'done metrics={metrics}')
