#!/usr/bin/env python3
import csv
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
HTML_ROOT = WORK / 'html_fts5' / 'crawler' / 'data' / 'html'
os.environ['HTML_ROOT'] = str(HTML_ROOT)
sys.path.insert(0, str(WORK / 'logs'))
import run_pilot_1000 as p
import jieba
jieba.setLogLevel(60)

MANIFEST = WORK / 'fts5_5000.csv'
TOKENS = WORK / 'fts5_5000' / 'tokenized.jsonl'
OUT = WORK / 'fts5_5000' / 'tx_test'
OUT.mkdir(parents=True, exist_ok=True)
RESULT = WORK / 'fts5_tx_result.json'
SUMMARY = WORK / 'fts5_tx_summary.md'
LOG = WORK / 'logs' / 'fts5_tx_test.log'
TOTAL = 5000

rows = list(csv.DictReader(MANIFEST.open(encoding='utf-8', newline='')))

def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')

# Precompute tokenized text once
t0 = time.perf_counter()
with TOKENS.open('w', encoding='utf-8') as fh:
    for idx, row in enumerate(rows, 1):
        path = HTML_ROOT / row['path'].split('crawler/data/html/', 1)[-1]
        raw = path.read_bytes()
        charset = (row.get('charset') or 'utf-8').strip() or 'utf-8'
        try:
            text_html = raw.decode(charset)
        except (LookupError, UnicodeDecodeError):
            text_html = raw.decode('utf-8', errors='replace')
        parser = p.TreeBuilder()
        parser.feed(text_html)
        parser.close()
        text = p.extract_text(parser.root)
        tokens = [tok.strip() for tok in jieba.cut(text) if tok.strip()]
        fh.write(json.dumps({'id': idx, 'text': ' '.join(tokens)}, ensure_ascii=False) + '\n')
        if idx % 500 == 0:
            log(f'tokenized={idx}/{len(rows)}')
prep_s = time.perf_counter() - t0
log(f'tokenized_prep_s={prep_s:.3f}')

def run_tx(tx_size):
    path = OUT / f'contentless_tx{tx_size}.sqlite'
    if path.exists():
        raise SystemExit(f'refusing to overwrite {path}')
    conn = sqlite3.connect(path)
    conn.execute('PRAGMA journal_mode=OFF')
    conn.execute('PRAGMA synchronous=OFF')
    conn.execute('PRAGMA temp_store=MEMORY')
    conn.execute('PRAGMA cache_size=-200000')
    conn.execute("CREATE VIRTUAL TABLE fts USING fts5(text, content='', tokenize='unicode61')")
    cur = conn.cursor()
    t0 = time.perf_counter()
    with TOKENS.open(encoding='utf-8') as fh:
        for idx, line in enumerate(fh, 1):
            doc = json.loads(line)
            cur.execute('INSERT INTO fts(rowid,text) VALUES (?,?)', (doc['id'], doc['text']))
            if idx % tx_size == 0:
                conn.commit()
    conn.commit()
    build_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    conn.execute('VACUUM')
    vacuum_s = time.perf_counter() - t0
    pc = conn.execute('PRAGMA page_count').fetchone()[0]
    ps = conn.execute('PRAGMA page_size').fetchone()[0]
    try:
        idx_bytes = conn.execute("SELECT sum(pgsize) FROM dbstat WHERE name LIKE 'fts_%'").fetchone()[0]
    except Exception:
        idx_bytes = None
    conn.close()
    file_bytes = path.stat().st_size
    return {
        'tx_size': tx_size,
        'file_bytes': file_bytes,
        'bytes_per_doc': file_bytes / TOTAL,
        'build_s': build_s,
        'vacuum_s': vacuum_s,
        'total_s': prep_s + build_s + vacuum_s,
        'page_bytes': pc * ps,
        'dbstat_fts_bytes': idx_bytes,
        'db_path': str(path),
    }

runs = []
for tx in (1, 500, 5000, 10000):
    log(f'tx_test start tx={tx}')
    r = run_tx(tx)
    runs.append(r)
    log(f'tx_test done tx={tx} build={r["build_s"]:.2f}s total={r["total_s"]:.2f}s bytes/doc={r["bytes_per_doc"]:.1f}')
result = {'docs': TOTAL, 'prep_s': prep_s, 'runs': runs, 'note': 'background full HTML copy may add I/O noise'}
RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
lines = ['# FTS5 contentless transaction test', '']
lines.append(f'- docs={TOTAL}；prep={prep_s:.1f}s；背景全量复制同时运行，可能有 I/O 噪声')
lines.append('| tx | build_s | vacuum_s | total_s | file MiB | bytes/doc |')
lines.append('| ---: | ---: | ---: | ---: | ---: | ---: |')
for r in runs:
    lines.append(f'| {r["tx_size"]} | {r["build_s"]:.2f} | {r["vacuum_s"]:.2f} | {r["total_s"]:.2f} | {r["file_bytes"]/1024/1024:.2f} | {r["bytes_per_doc"]:.1f} |')
lines.append('')
lines.append(f'- 产物: `{RESULT}`、`{OUT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'result={RESULT} summary={SUMMARY}')
