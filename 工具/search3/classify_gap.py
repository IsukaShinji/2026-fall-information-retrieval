#!/usr/bin/env python3
import csv
import json
import sqlite3
import time
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
BACKUP = PROJECT / 'crawler/data/backup'
COVERAGE = PROJECT / 'crawler/data/coverage_ta2026_final.csv'
DB = WORK / 'gap_classification.sqlite'
OUT = WORK / 'gap_classification.csv'
SUMMARY = WORK / 'gap_classification_summary.md'
RESULT = WORK / 'gap_classification.json'
LOG = WORK / 'logs' / 'gap_classification.log'

SOURCES = [
    ('main', BACKUP / 'full_graph_pagerank_20261023_1023.sqlite'),
    ('final', BACKUP / 'backfill_20261022_1235_final.sqlite'),
    ('stop', BACKUP / 'backfill_20261021_2343_stop.sqlite'),
]


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def load_source(conn, label, path):
    conn.execute(f'CREATE TABLE {label}_url(url_id INTEGER, canon TEXT)')
    conn.execute(f'CREATE TABLE {label}_page(url_id INTEGER, sha1 TEXT)')
    src = sqlite3.connect(f'file:{path.resolve()}?mode=ro', uri=True)
    n = 0
    batch = []
    for url_id, canon in src.execute('SELECT id,canon FROM url INDEXED BY sqlite_autoindex_url_1'):
        batch.append((url_id, canon or ''))
        n += 1
        if len(batch) >= 10000:
            conn.executemany(f'INSERT INTO {label}_url VALUES (?,?)', batch)
            batch.clear()
            log(f'{label}_url={n}')
    if batch:
        conn.executemany(f'INSERT INTO {label}_url VALUES (?,?)', batch)
    log(f'{label}_url_done={n}')
    n = 0
    batch = []
    for url_id, sha1 in src.execute('SELECT rowid,content_sha1 FROM page INDEXED BY page_sha1 WHERE content_sha1 IS NOT NULL'):
        batch.append((url_id, sha1))
        n += 1
        if len(batch) >= 10000:
            conn.executemany(f'INSERT INTO {label}_page VALUES (?,?)', batch)
            batch.clear()
            log(f'{label}_page={n}')
    if batch:
        conn.executemany(f'INSERT INTO {label}_page VALUES (?,?)', batch)
    src.close()
    conn.execute(f'CREATE INDEX {label}_url_canon ON {label}_url(canon)')
    conn.execute(f'CREATE INDEX {label}_page_url ON {label}_page(url_id)')
    log(f'{label}_loaded url={n if False else "see above"}')


if DB.exists():
    raise SystemExit(f'refusing to overwrite {DB}')
LOG.write_text('', encoding='utf-8')
conn = sqlite3.connect(DB)
conn.execute('PRAGMA journal_mode=OFF')
conn.execute('PRAGMA synchronous=OFF')
conn.execute('PRAGMA temp_store=MEMORY')
conn.execute('CREATE TABLE cov(canon TEXT, ta_url TEXT, match TEXT, hit TEXT)')
conn.execute('CREATE TABLE cov_canon(canon TEXT PRIMARY KEY, ta_url TEXT, match TEXT, hit TEXT, ta_url_count INTEGER)')
conn.execute('CREATE TABLE class_map(canon TEXT PRIMARY KEY, class TEXT, source TEXT, sha1 TEXT, content_path TEXT)')

for label, path in SOURCES:
    log(f'loading {label}')
    load_source(conn, label, path)
    conn.commit()

n = 0
batch = []
with COVERAGE.open(encoding='utf-8-sig', newline='') as fh:
    for row in csv.DictReader(fh):
        batch.append((row.get('canon') or '', row.get('ta_url') or '', row.get('match') or '', row.get('hit') or ''))
        n += 1
        if len(batch) >= 10000:
            conn.executemany('INSERT INTO cov VALUES (?,?,?,?)', batch)
            batch.clear()
            log(f'coverage={n}')
if batch:
    conn.executemany('INSERT INTO cov VALUES (?,?,?,?)', batch)
log(f'coverage_done={n}')
conn.execute('CREATE INDEX cov_canon_idx ON cov(canon)')
conn.execute('''INSERT INTO cov_canon
                SELECT canon, MIN(ta_url), MIN(match), MIN(hit), COUNT(*)
                FROM cov GROUP BY canon''')
conn.commit()
log('cov_canon built')

for label, cls, srcname in [('main', 'A', 'main'), ('final', 'B', 'backfill_20261022'), ('stop', 'B', 'backfill_20261021')]:
    before = conn.total_changes
    conn.execute(f'''INSERT INTO class_map
                     SELECT c.canon, ?, ?, p.sha1,
                            'crawler/data/html/' || substr(p.sha1,1,2) || '/' || p.sha1 || '.html'
                     FROM cov_canon c
                     JOIN {label}_url u ON u.canon=c.canon
                     JOIN {label}_page p ON p.url_id=u.url_id
                     LEFT JOIN class_map m ON m.canon=c.canon
                     WHERE m.canon IS NULL''', (cls, srcname))
    conn.commit()
    log(f'class {cls} {srcname} rows_added={conn.total_changes-before}')

conn.execute('''INSERT INTO class_map
                SELECT c.canon, 'C', 'none', '', ''
                FROM cov_canon c LEFT JOIN class_map m ON m.canon=c.canon
                WHERE m.canon IS NULL''')
conn.commit()

metrics = {
    'coverage_rows': n,
    'coverage_canons': conn.execute('SELECT COUNT(*) FROM cov_canon').fetchone()[0],
    'class_rows': conn.execute('SELECT COUNT(*) FROM class_map').fetchone()[0],
    'A_main': conn.execute("SELECT COUNT(*) FROM class_map WHERE class='A'").fetchone()[0],
    'B_final': conn.execute("SELECT COUNT(*) FROM class_map WHERE source='backfill_20261022'").fetchone()[0],
    'B_stop': conn.execute("SELECT COUNT(*) FROM class_map WHERE source='backfill_20261021'").fetchone()[0],
    'C_none': conn.execute("SELECT COUNT(*) FROM class_map WHERE class='C'").fetchone()[0],
    'C_hit0': conn.execute("SELECT COUNT(*) FROM class_map m JOIN cov_canon c ON c.canon=m.canon WHERE m.class='C' AND c.hit='0'").fetchone()[0],
}
metrics['B_total'] = metrics['B_final'] + metrics['B_stop']
metrics['A_plus_B'] = metrics['A_main'] + metrics['B_total']
RESULT.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')

fields = ['canon','class','source','sha1','content_path','ta_url_example','match','hit','ta_url_count']
with OUT.open('w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=fields)
    w.writeheader()
    q = '''SELECT m.canon,m.class,m.source,m.sha1,m.content_path,
                  c.ta_url,c.match,c.hit,c.ta_url_count
           FROM class_map m JOIN cov_canon c ON c.canon=m.canon
           ORDER BY m.class, m.canon'''
    for row in conn.execute(q):
        w.writerow(dict(zip(fields, row)))

lines = ['# TA canon 缺口三分类', '', '| 类别 | 数量 | 含义 |', '| --- | ---: | --- |']
lines.append(f'| A 可映射 | {metrics["A_main"]} | TA canon 命中主快照 page |')
lines.append(f'| B 补抓可补 | {metrics["B_total"]} | final={metrics["B_final"]} + stop={metrics["B_stop"]} |')
lines.append(f'| C 死链/无正文 | {metrics["C_none"]} | 两边都没有，其中 hit=0 {metrics["C_hit0"]} |')
lines.append(f'| 合计 | {metrics["coverage_canons"]} | 去重 coverage canon |')
lines.append('')
lines.append(f'- A+B 可检索量: {metrics["A_plus_B"]}')
lines.append(f'- 逐 canon 明细: `{OUT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
conn.close()
log(f'done metrics={metrics}')
