#!/usr/bin/env python3
import csv
import json
import os
import sqlite3
import sys
import time
from pathlib import Path
from statistics import mean

HOME = Path.home()
WORK = HOME / 'search3_work'
HTML_ROOT = WORK / 'html_ext4' / 'crawler' / 'data' / 'html'
os.environ['HTML_ROOT'] = str(HTML_ROOT)
sys.path.insert(0, str(WORK / 'logs'))
import run_pilot_1000 as p
import jieba
from lxml import etree
from lxml import html as lxml_html

jieba.setLogLevel(60)
MANIFEST = WORK / 'pilot_1000.csv'
JSONL = WORK / 'lxml_ab_timing.jsonl'
RESULT = WORK / 'lxml_ab_result.json'
SUMMARY = WORK / 'lxml_ab_summary.md'
LOG = WORK / 'logs' / 'lxml_ab.log'

rows = list(csv.DictReader(MANIFEST.open(encoding='utf-8', newline='')))
conn = sqlite3.connect(f'file:{p.SNAPSHOT}?mode=ro', uri=True)
meta = {}
shas = [r['sha1'] for r in rows]
for start in range(0, len(shas), 500):
    chunk = shas[start:start + 500]
    marks = ','.join('?' for _ in chunk)
    sql = f'''SELECT content_sha1, MIN(content_type), MIN(charset)
               FROM page WHERE content_sha1 IN ({marks})
               GROUP BY content_sha1'''
    for sha1, ctype, charset in conn.execute(sql, chunk):
        meta[sha1] = {'content_type': ctype, 'charset': charset}
conn.close()

def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')

def extract_lxml(doc):
    etree.strip_elements(doc, 'script', 'style', 'noscript', 'nav', with_tail=False)
    return ' '.join(doc.text_content().split())

results = []
errors = []
t0_all = time.perf_counter()
timing_fh = JSONL.open('w', encoding='utf-8')
for idx, row in enumerate(rows, 1):
    path = HTML_ROOT / row['path'].split('crawler/data/html/', 1)[-1]
    charset = (meta.get(row['sha1'], {}).get('charset') or 'utf-8').strip() or 'utf-8'
    out = {'sha1': row['sha1'], 'shard': row['shard'], 'bytes': row['bytes'], 'path': row['path']}
    t0 = time.perf_counter(); raw = path.read_bytes(); out['read_s'] = time.perf_counter() - t0
    t0 = time.perf_counter()
    try:
        html_text = raw.decode(charset)
    except (LookupError, UnicodeDecodeError):
        html_text = raw.decode('utf-8', errors='replace')
    out['decode_s'] = time.perf_counter() - t0

    t0 = time.perf_counter()
    try:
        parser = p.TreeBuilder(); parser.feed(html_text); parser.close()
        stdlib_root = parser.root
    except Exception as exc:
        stdlib_root = None; errors.append(f'{row["sha1"]}:stdlib_parse:{type(exc).__name__}:{exc}')
    out['stdlib_parse_s'] = time.perf_counter() - t0
    t0 = time.perf_counter()
    stdlib_text = p.extract_text(stdlib_root) if stdlib_root is not None else ''
    out['stdlib_extract_s'] = time.perf_counter() - t0

    t0 = time.perf_counter()
    try:
        lxml_doc = lxml_html.fromstring(html_text)
    except Exception as exc:
        lxml_doc = None; errors.append(f'{row["sha1"]}:lxml_parse:{type(exc).__name__}:{exc}')
    out['lxml_parse_s'] = time.perf_counter() - t0
    t0 = time.perf_counter()
    lxml_text = extract_lxml(lxml_doc) if lxml_doc is not None else ''
    out['lxml_extract_s'] = time.perf_counter() - t0

    t0 = time.perf_counter(); out['stdlib_tokens'] = sum(1 for _ in jieba.cut(stdlib_text)); out['stdlib_tokenize_s'] = time.perf_counter() - t0
    t0 = time.perf_counter(); out['lxml_tokens'] = sum(1 for _ in jieba.cut(lxml_text)); out['lxml_tokenize_s'] = time.perf_counter() - t0
    out['stdlib_text_chars'] = len(stdlib_text); out['lxml_text_chars'] = len(lxml_text)
    out['stdlib_total_s'] = out['read_s'] + out['decode_s'] + out['stdlib_parse_s'] + out['stdlib_extract_s'] + out['stdlib_tokenize_s']
    out['lxml_total_s'] = out['read_s'] + out['decode_s'] + out['lxml_parse_s'] + out['lxml_extract_s'] + out['lxml_tokenize_s']
    results.append(out)
    timing_fh.write(json.dumps(out, ensure_ascii=False) + '\n')
    if idx % 100 == 0:
        timing_fh.flush()
        log(f'measured={idx}/{len(rows)}')
timing_fh.close()
elapsed = time.perf_counter() - t0_all

metrics = ('read_s','decode_s','stdlib_parse_s','stdlib_extract_s','stdlib_tokenize_s','stdlib_total_s','lxml_parse_s','lxml_extract_s','lxml_tokenize_s','lxml_total_s')
stats = {m: p.stats([r[m] for r in results]) for m in metrics}
result = {
    'pages': len(results),
    'elapsed_s': elapsed,
    'errors': len(errors),
    'error_examples': errors[:5],
    'stats': stats,
    'stdlib_tokens_total': sum(r['stdlib_tokens'] for r in results),
    'lxml_tokens_total': sum(r['lxml_tokens'] for r in results),
    'note': 'background full HTML copy active; ext4 read cache warm',
}
RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

def ms(s, key):
    return f'{s[key]["mean"]*1000:.2f} / {s[key]["p95"]*1000:.2f}'
lines = ['# lxml A/B（同一 1,000 页，ext4）', '']
lines.append(f'- pages={len(results)}；elapsed={elapsed:.1f}s；errors={len(errors)}；背景全量复制同时运行')
lines.append('| parser | parse mean/P95 ms | extract mean/P95 ms | jieba mean/P95 ms | total mean/P95 ms |')
lines.append('| --- | ---: | ---: | ---: | ---: |')
lines.append(f'| stdlib | {ms(stats,"stdlib_parse_s")} | {ms(stats,"stdlib_extract_s")} | {ms(stats,"stdlib_tokenize_s")} | {ms(stats,"stdlib_total_s")} |')
lines.append(f'| lxml | {ms(stats,"lxml_parse_s")} | {ms(stats,"lxml_extract_s")} | {ms(stats,"lxml_tokenize_s")} | {ms(stats,"lxml_total_s")} |')
lines.append('')
lines.append(f'- tokens: stdlib={result["stdlib_tokens_total"]} lxml={result["lxml_tokens_total"]}')
lines.append(f'- 产物: `{RESULT}`、`{JSONL}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'result={RESULT} summary={SUMMARY}')
