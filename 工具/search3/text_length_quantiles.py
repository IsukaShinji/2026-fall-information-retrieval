#!/usr/bin/env python3
import csv
import json
import math
import os
import sys
import time
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
HTML_ROOT = WORK / 'html_fts5' / 'crawler' / 'data' / 'html'
os.environ['HTML_ROOT'] = str(HTML_ROOT)
sys.path.insert(0, str(WORK / 'logs'))
import run_pilot_1000 as p

MANIFEST = WORK / 'fts5_5000.csv'
RESULT = WORK / 'text_length_quantiles.json'
SUMMARY = WORK / 'text_length_quantiles_summary.md'
LOG = WORK / 'logs' / 'text_length_quantiles.log'


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def percentile(sorted_values, q):
    if not sorted_values:
        return None
    idx = max(0, math.ceil(q / 100 * len(sorted_values)) - 1)
    return sorted_values[idx]


chars = []
byte_lengths = []
errors = []
rows = list(csv.DictReader(MANIFEST.open(encoding='utf-8', newline='')))
LOG.write_text('', encoding='utf-8')
t0 = time.perf_counter()
for idx, row in enumerate(rows, 1):
    path = HTML_ROOT / row['path'].split('crawler/data/html/', 1)[-1]
    try:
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
        chars.append(len(text))
        byte_lengths.append(len(text.encode('utf-8')))
    except Exception as exc:
        errors.append(f'{row["sha1"]}\t{type(exc).__name__}: {exc}')
    if idx % 500 == 0:
        log(f'measured={idx}/{len(rows)}')
elapsed = time.perf_counter() - t0

chars_sorted = sorted(chars)
bytes_sorted = sorted(byte_lengths)
qs = (50, 75, 90, 95, 99)
result = {
    'docs': len(rows),
    'measured': len(chars),
    'errors': len(errors),
    'error_examples': errors[:5],
    'elapsed_s': elapsed,
    'chars': {
        'sum': sum(chars),
        'mean': sum(chars) / len(chars),
        'min': min(chars),
        'max': max(chars),
        'percentiles': {f'p{q}': percentile(chars_sorted, q) for q in qs},
        'gt_32000': sum(x > 32000 for x in chars),
        'gt_32767': sum(x > 32767 for x in chars),
    },
    'utf8_bytes': {
        'sum': sum(byte_lengths),
        'mean': sum(byte_lengths) / len(byte_lengths),
        'min': min(byte_lengths),
        'max': max(byte_lengths),
        'percentiles': {f'p{q}': percentile(bytes_sorted, q) for q in qs},
    },
    'note': '比例分层 5,000 篇；正文由 stdlib HTMLParser + extract_text 抽取；背景全量复制同时运行',
}
RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

lines = ['# 正文长度分位数（比例分层 5,000 篇）', '']
lines.append(f'- measured={len(chars)}/{len(rows)}；errors={len(errors)}；elapsed={elapsed:.1f}s')
lines.append(f'- 正文 UTF-8 总字节={result["utf8_bytes"]["sum"]}；均值={result["utf8_bytes"]["mean"]:.1f} B/doc')
lines.append('| 指标 | P50 | P75 | P90 | P95 | P99 | max |')
lines.append('| --- | ---: | ---: | ---: | ---: | ---: | ---: |')
for key, label in (('chars', '字符数'), ('utf8_bytes', 'UTF-8 字节')):
    d = result[key]
    q = d['percentiles']
    lines.append(f'| {label} | {q["p50"]} | {q["p75"]} | {q["p90"]} | {q["p95"]} | {q["p99"]} | {d["max"]} |')
lines.append('')
lines.append(f'- 字符数 >32,000：{result["chars"]["gt_32000"]}/{len(chars)}；>32,767：{result["chars"]["gt_32767"]}/{len(chars)}')
lines.append(f'- 产物：`{RESULT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'result={RESULT} summary={SUMMARY}')
