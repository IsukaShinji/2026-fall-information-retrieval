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
OUT = WORK / 'fts5_5000'
LOG = WORK / 'logs' / 'build_fts5_5000.log'
RESULT = WORK / 'fts5_5000_result.json'
SUMMARY = WORK / 'fts5_5000_summary.md'
OUT.mkdir(parents=True, exist_ok=True)

rows = list(csv.DictReader(MANIFEST.open(encoding='utf-8', newline='')))

def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')

def connect(path):
    c = sqlite3.connect(path)
    c.execute('PRAGMA journal_mode=OFF')
    c.execute('PRAGMA synchronous=OFF')
    c.execute('PRAGMA temp_store=MEMORY')
    c.execute('PRAGMA cache_size=-200000')
    return c

def dbstat_sum(conn, pattern):
    try:
        rows = conn.execute(
            "SELECT name, sum(pgsize) FROM dbstat WHERE name LIKE ? GROUP BY name",
            (pattern,),
        ).fetchall()
        return {'available': True, 'bytes': sum(v for _, v in rows), 'tables': {k: v for k, v in rows}}
    except Exception as exc:
        return {'available': False, 'error': f'{type(exc).__name__}: {exc}'}

def logical_size(conn):
    pc = conn.execute('PRAGMA page_count').fetchone()[0]
    ps = conn.execute('PRAGMA page_size').fetchone()[0]
    return pc * ps

paths = {
    'default': OUT / 'fts_default.sqlite',
    'contentless': OUT / 'fts_contentless.sqlite',
    'external': OUT / 'fts_external.sqlite',
}
for path in paths.values():
    if path.exists():
        raise SystemExit(f'refusing to overwrite existing {path}')
conns = {k: connect(v) for k, v in paths.items()}
conns['default'].execute("CREATE VIRTUAL TABLE fts USING fts5(text, tokenize='unicode61')")
conns['contentless'].execute("CREATE VIRTUAL TABLE fts USING fts5(text, content='', tokenize='unicode61')")
conns['external'].execute('CREATE TABLE doc(id INTEGER PRIMARY KEY, text TEXT)')
conns['external'].execute("CREATE VIRTUAL TABLE fts USING fts5(text, content='doc', content_rowid='id', tokenize='unicode61')")

cursors = {k: c.cursor() for k, c in conns.items()}
prep_s = read_s = decode_s = parse_s = extract_s = tokenize_s = 0.0
insert_s = {k: 0.0 for k in conns}
commit_s = {k: 0.0 for k in conns}
text_bytes_total = 0
tokenized_bytes_total = 0
tokens_total = 0
errors = []
t_all = time.perf_counter()

for idx, row in enumerate(rows, 1):
    doc_id = idx
    path = HTML_ROOT / row['path'].split('crawler/data/html/', 1)[-1]
    try:
        t0 = time.perf_counter()
        raw = path.read_bytes()
        read_s += time.perf_counter() - t0
        charset = (row.get('charset') or 'utf-8').strip() or 'utf-8'
        t0 = time.perf_counter()
        try:
            text_html = raw.decode(charset)
        except (LookupError, UnicodeDecodeError):
            text_html = raw.decode('utf-8', errors='replace')
        decode_s += time.perf_counter() - t0
        t0 = time.perf_counter()
        parser = p.TreeBuilder()
        parser.feed(text_html)
        parser.close()
        parse_s += time.perf_counter() - t0
        t0 = time.perf_counter()
        text = p.extract_text(parser.root)
        extract_s += time.perf_counter() - t0
        text_bytes = len(text.encode('utf-8'))
        t0 = time.perf_counter()
        tokens = [tok.strip() for tok in jieba.cut(text) if tok.strip()]
        tokenized = ' '.join(tokens)
        tokenize_s += time.perf_counter() - t0
        tokenized_bytes = len(tokenized.encode('utf-8'))
        text_bytes_total += text_bytes
        tokenized_bytes_total += tokenized_bytes
        tokens_total += len(tokens)

        t0 = time.perf_counter()
        cursors['default'].execute('INSERT INTO fts(rowid,text) VALUES (?,?)', (doc_id, tokenized))
        insert_s['default'] += time.perf_counter() - t0
        t0 = time.perf_counter()
        cursors['contentless'].execute('INSERT INTO fts(rowid,text) VALUES (?,?)', (doc_id, tokenized))
        insert_s['contentless'] += time.perf_counter() - t0
        t0 = time.perf_counter()
        cursors['external'].execute('INSERT INTO doc(id,text) VALUES (?,?)', (doc_id, tokenized))
        cursors['external'].execute('INSERT INTO fts(rowid,text) VALUES (?,?)', (doc_id, tokenized))
        insert_s['external'] += time.perf_counter() - t0
    except Exception as exc:
        errors.append(f'{row["sha1"]}\t{type(exc).__name__}: {exc}')
        continue

    if idx % 500 == 0:
        for key, conn in conns.items():
            t0 = time.perf_counter(); conn.commit(); commit_s[key] += time.perf_counter() - t0
        log(f'indexed={idx}/{len(rows)}')

for key, conn in conns.items():
    t0 = time.perf_counter(); conn.commit(); commit_s[key] += time.perf_counter() - t0
prep_s = read_s + decode_s + parse_s + extract_s + tokenize_s

vacuum_s = {}
sizes = {}
dbstat = {}
for key, conn in conns.items():
    t0 = time.perf_counter(); conn.execute('VACUUM'); vacuum_s[key] = time.perf_counter() - t0
    sizes[key] = {'file_bytes': paths[key].stat().st_size, 'logical_bytes': logical_size(conn)}
    dbstat[key] = dbstat_sum(conn, 'fts_%')
    if key == 'external':
        dbstat['doc'] = dbstat_sum(conn, 'doc')

for conn in conns.values():
    conn.close()

configs = {}
for key in ('default', 'contentless', 'external'):
    build = insert_s[key] + commit_s[key]
    configs[key] = {
        'db_path': str(paths[key]),
        'file_bytes': sizes[key]['file_bytes'],
        'logical_bytes': sizes[key]['logical_bytes'],
        'bytes_per_doc': sizes[key]['file_bytes'] / len(rows),
        'insert_s': insert_s[key],
        'commit_s': commit_s[key],
        'build_s': build,
        'vacuum_s': vacuum_s[key],
        'total_s': prep_s + build + vacuum_s[key],
        'dbstat_fts': dbstat[key],
    }
configs['external']['dbstat_doc'] = dbstat.get('doc')

result = {
    'task': 'fts5_5000_size',
    'docs': len(rows),
    'errors': len(errors),
    'error_examples': errors[:5],
    'prep_s': prep_s,
    'read_s': read_s,
    'decode_s': decode_s,
    'parse_s': parse_s,
    'extract_s': extract_s,
    'tokenize_s': tokenize_s,
    'text_bytes_total': text_bytes_total,
    'text_bytes_per_doc': text_bytes_total / len(rows),
    'tokenized_bytes_total': tokenized_bytes_total,
    'tokens_total': tokens_total,
    'tokens_per_doc': tokens_total / len(rows),
    'configs': configs,
    'assumptions': [
        '5,000 docs sampled proportionally by page.content_bytes strata',
        'jieba.cut exact; pre-tokenized text joined with spaces',
        'FTS5 tokenize=unicode61',
        'PRAGMA journal_mode=OFF, synchronous=OFF, temp_store=MEMORY, cache_size=-200000',
        'VACUUM after build; file_bytes is on-disk size',
        'external-content doc table stores tokenized text, not original HTML text',
    ],
}
RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

lines = ['# FTS5 5,000 文档体积实测', '']
lines.append(f'- docs={len(rows)}；正文 UTF-8 总字节={text_bytes_total}；均值={text_bytes_total/len(rows):.1f}；tokens={tokens_total}；tokens/doc={tokens_total/len(rows):.1f}')
lines.append(f'- prep={prep_s:.1f}s（read={read_s:.1f} decode={decode_s:.1f} parse={parse_s:.1f} extract={extract_s:.1f} tokenize={tokenize_s:.1f}）')
lines.append('')
lines.append('| config | file GiB | bytes/doc | fts index GiB | build_s | vacuum_s |')
lines.append('| --- | ---: | ---: | ---: | ---: | ---: |')
for key in ('default', 'contentless', 'external'):
    cfg = configs[key]
    idx = cfg['dbstat_fts']
    idx_gib = f"{idx['bytes']/(1024**3):.3f}" if idx.get('available') else 'n/a'
    lines.append(f'| {key} | {cfg["file_bytes"]/(1024**3):.3f} | {cfg["bytes_per_doc"]:.1f} | {idx_gib} | {cfg["build_s"]:.1f} | {cfg["vacuum_s"]:.1f} |')
lines.append('')
lines.append(f'- external doc table GiB: {configs["external"]["dbstat_doc"]["bytes"]/(1024**3):.3f}' if configs['external']['dbstat_doc'].get('available') else '- external doc table dbstat: n/a')
lines.append(f'- errors={len(errors)}；DB: `{OUT}`')
lines.append('- 预切词= jieba 精确；未装 lxml；journal=OFF；VACUUM 后口径')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'result={RESULT} summary={SUMMARY}')
