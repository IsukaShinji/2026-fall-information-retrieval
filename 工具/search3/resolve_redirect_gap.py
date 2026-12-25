#!/usr/bin/env python3
import csv
import json
import sqlite3
import time
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
MAIN = PROJECT / 'crawler/data/backup/full_graph_pagerank_20261023_1023.sqlite'
DB = WORK / 'gap_classification.sqlite'
OUT = WORK / 'gap_classification.csv'
SUMMARY = WORK / 'gap_classification_summary.md'
RESULT = WORK / 'gap_classification.json'
LOG = WORK / 'logs' / 'resolve_redirect_gap.log'
MAX_HOPS = 5


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


LOG.write_text('', encoding='utf-8')
local = sqlite3.connect(DB)
src = sqlite3.connect(f'file:{MAIN.resolve()}?mode=ro', uri=True)
rows = list(local.execute('''SELECT c.canon, u.url_id
                             FROM cov_canon c JOIN class_map m ON m.canon=c.canon
                             JOIN main_url u ON u.canon=c.canon
                             WHERE m.class='C' '''))
log(f'c_with_main_url={len(rows)}')
starts = {url_id: canon for canon, url_id in rows}
resolved = {}
unresolved = set(starts)
current = starts

for hop in range(MAX_HOPS):
    ids = list(current)
    log(f'hop={hop+1} ids={len(ids)}')
    next_ids = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        marks = ','.join('?' for _ in chunk)
        q = f'''SELECT u.id, u.state, u.redirect_to, p.content_sha1
                FROM url u LEFT JOIN page p ON p.url_id=u.id
                WHERE u.id IN ({marks})'''
        found = list(src.execute(q, chunk))
        found_ids = {r[0] for r in found}
        for uid in chunk:
            if uid not in found_ids:
                unresolved.discard(uid)
        for uid, state, redirect_to, sha1 in found:
            canon = current.get(uid)
            if canon is None:
                continue
            if sha1:
                resolved[canon] = sha1
                unresolved.discard(uid)
            elif redirect_to:
                next_ids[redirect_to] = canon
                unresolved.discard(uid)
            elif state not in ('redirect', 'done'):
                unresolved.discard(uid)
    current = next_ids
    if not current:
        break

log(f'resolved={len(resolved)} unresolved_starts={len(unresolved)}')
updates = []
for canon, sha1 in resolved.items():
    path = f'crawler/data/html/{sha1[:2]}/{sha1}.html'
    updates.append(('A', 'main_redirect', sha1, path, canon))
local.executemany("UPDATE class_map SET class=?, source=?, sha1=?, content_path=? WHERE canon=?", updates)
local.commit()
log(f'updated={len(updates)}')

metrics = {
    'coverage_canons': local.execute('SELECT COUNT(*) FROM cov_canon').fetchone()[0],
    'A_direct': local.execute("SELECT COUNT(*) FROM class_map WHERE class='A' AND source='main'").fetchone()[0],
    'A_redirect': local.execute("SELECT COUNT(*) FROM class_map WHERE class='A' AND source='main_redirect'").fetchone()[0],
    'B_final': local.execute("SELECT COUNT(*) FROM class_map WHERE source='backfill_20261022'").fetchone()[0],
    'B_stop': local.execute("SELECT COUNT(*) FROM class_map WHERE source='backfill_20261021'").fetchone()[0],
    'C_none': local.execute("SELECT COUNT(*) FROM class_map WHERE class='C'").fetchone()[0],
    'C_hit0': local.execute("SELECT COUNT(*) FROM class_map m JOIN cov_canon c ON c.canon=m.canon WHERE m.class='C' AND c.hit='0'").fetchone()[0],
    'C_no_url': local.execute("SELECT COUNT(*) FROM cov_canon c JOIN class_map m ON m.canon=c.canon WHERE m.class='C' AND NOT EXISTS(SELECT 1 FROM main_url u WHERE u.canon=c.canon)").fetchone()[0],
}
metrics['A_total'] = metrics['A_direct'] + metrics['A_redirect']
metrics['B_total'] = metrics['B_final'] + metrics['B_stop']
metrics['A_plus_B'] = metrics['A_total'] + metrics['B_total']
RESULT.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')

fields = ['canon','class','source','sha1','content_path','ta_url_example','match','hit','ta_url_count']
with OUT.open('w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=fields)
    w.writeheader()
    q = '''SELECT m.canon,m.class,m.source,m.sha1,m.content_path,
                  c.ta_url,c.match,c.hit,c.ta_url_count
           FROM class_map m JOIN cov_canon c ON c.canon=m.canon
           ORDER BY m.class, m.canon'''
    for row in local.execute(q):
        w.writerow(dict(zip(fields, row)))

lines = ['# TA canon 缺口三分类（含重定向解析）', '', '| 类别 | 数量 | 含义 |', '| --- | ---: | --- |']
lines.append(f'| A 可映射 | {metrics["A_total"]} | direct={metrics["A_direct"]} + redirect={metrics["A_redirect"]} |')
lines.append(f'| B 补抓可补 | {metrics["B_total"]} | final={metrics["B_final"]} + stop={metrics["B_stop"]} |')
lines.append(f'| C 无正文 | {metrics["C_none"]} | 其中 hit=0 {metrics["C_hit0"]}；三库均无 URL {metrics["C_no_url"]} |')
lines.append(f'| 合计 | {metrics["coverage_canons"]} | 去重 coverage canon |')
lines.append('')
lines.append(f'- A+B 可检索量: {metrics["A_plus_B"]}')
lines.append(f'- 逐 canon 明细: `{OUT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
local.close()
src.close()
log(f'done metrics={metrics}')
