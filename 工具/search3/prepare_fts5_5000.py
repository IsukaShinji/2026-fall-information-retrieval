#!/usr/bin/env python3
import csv
import json
import os
import random
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
os.environ['HTML_ROOT'] = str(WORK / 'html_fts5' / 'crawler' / 'data' / 'html')
sys.path.insert(0, str(WORK / 'logs'))
import run_pilot_1000 as p

MANIFEST = WORK / 'fts5_5000.csv'
LOG = WORK / 'logs' / 'prepare_fts5_5000.log'
DEST = WORK / 'html_fts5'
SEED = 42
TOTAL = 5000
QUOTAS = {'lt50k': 4033, '50-200k': 932, 'gt200k': 35}

def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')

rng = random.Random(SEED)
res = {k: p.Reservoir(v, rng) for k, v in QUOTAS.items()}
seen = 0
t0 = time.perf_counter()
conn = sqlite3.connect(f'file:{p.SNAPSHOT}?mode=ro', uri=True)
try:
    for sha1, size, ctype, charset in conn.execute(p.SQL):
        size = int(size or 0)
        label = p.stratum_for(size)
        if label in res:
            res[label].add((sha1, size, ctype, charset))
        seen += 1
        if seen % 100000 == 0:
            log(f'scan={seen}')
finally:
    conn.close()

rows = []
for label in ('lt50k', '50-200k', 'gt200k'):
    for sha1, size, ctype, charset in res[label].items:
        rows.append({'sha1': sha1, 'bytes': size, 'shard': label,
                     'path': f'crawler/data/html/{sha1[:2]}/{sha1}.html',
                     'content_type': ctype or '', 'charset': charset or ''})
rows.sort(key=lambda r: (r['shard'], r['sha1']))
with MANIFEST.open('w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=['sha1','bytes','shard','path','content_type','charset'])
    w.writeheader(); w.writerows(rows)

def copy_one(row):
    src = p.PROJECT_ROOT / row['path']
    dst = DEST / row['path']
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
        import shutil
        shutil.copy2(src, dst)
    return dst.stat().st_size

t1 = time.perf_counter()
bytes_total = 0
errors = []
with ThreadPoolExecutor(max_workers=8) as pool:
    futs = {pool.submit(copy_one, r): r for r in rows}
    for i, fut in enumerate(as_completed(futs), 1):
        r = futs[fut]
        try:
            bytes_total += fut.result()
        except Exception as exc:
            errors.append(f"{r['sha1']}\t{type(exc).__name__}: {exc}")
        if i % 500 == 0:
            log(f'copied={i}/{len(rows)}')
copy_s = time.perf_counter() - t1
summary = {
    'rows': len(rows), 'files': sum(1 for _ in DEST.rglob('*.html')),
    'bytes': bytes_total, 'scan_s': round(t1 - t0, 2),
    'copy_s': round(copy_s, 2), 'copy_errors': len(errors),
    'quotas': QUOTAS,
}
LOG.write_text(json.dumps(summary, ensure_ascii=False) + '\n' + '\n'.join(errors) + '\n', encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False))
if len(rows) != TOTAL or errors:
    raise SystemExit(1)
