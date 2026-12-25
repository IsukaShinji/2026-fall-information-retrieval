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

MANIFEST = WORK / 'pilot_1000.csv'
SNAPSHOT = p.SNAPSHOT
COLD_JSONL = WORK / 'pilot_1000_ext4_cold_timing.jsonl'
WARM_JSONL = WORK / 'pilot_1000_ext4_warm_timing.jsonl'
RESULT_JSON = WORK / 'pilot_1000_ext4_result.json'
SUMMARY_MD = WORK / 'pilot_1000_ext4_summary.md'
EMPTY_CSV = WORK / 'pilot_1000_empty_text.csv'
RUN_LOG = WORK / 'logs' / 'pilot_1000_ext4_run.log'

rows = list(csv.DictReader(MANIFEST.open(encoding='utf-8', newline='')))

conn = sqlite3.connect(f'file:{SNAPSHOT}?mode=ro', uri=True)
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
    with RUN_LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')

def run_pass(label, drop_cache):
    out = WORK / f'pilot_1000_ext4_{label}_timing.jsonl'
    results = []
    t0 = time.perf_counter()
    with out.open('w', encoding='utf-8') as fh:
        for idx, row in enumerate(rows, 1):
            result = p.measure_page(row, meta.get(row['sha1'], {}), drop_cache=drop_cache)
            results.append(result)
            fh.write(json.dumps(result, ensure_ascii=False) + '\n')
            fh.flush()
            if idx % 100 == 0:
                log(f'{label} measured={idx}/{len(rows)}')
    elapsed = time.perf_counter() - t0
    log(f'{label} done elapsed={elapsed:.3f}s throughput={len(rows)/elapsed:.2f} pages/s')
    return results, elapsed

RUN_LOG.write_text('', encoding='utf-8')
log(f'html_root={HTML_ROOT}')
cold, cold_elapsed = run_pass('cold', True)
warm, warm_elapsed = run_pass('warm', False)

metrics = (
    'read_s', 'decode_s', 'parse_s', 'extract_s',
    'tokenize_cut_s', 'tokenize_search_s', 'total_cut_s', 'total_search_s',
    'text_chars', 'text_bytes', 'tokens_cut', 'tokens_search', 'bytes',
)
def pass_stats(results):
    out = {'overall': {'count': len(results)}, 'by_shard': {}}
    for metric in metrics:
        out['overall'][metric] = p.stats([r[metric] for r in results])
    for label in ('lt50k', '50-200k', 'gt200k'):
        subset = [r for r in results if r['shard'] == label]
        out['by_shard'][label] = {'count': len(subset)}
        for metric in metrics:
            out['by_shard'][label][metric] = p.stats([r[metric] for r in subset])
    return out

cold_stats = pass_stats(cold)
warm_stats = pass_stats(warm)
base = json.loads((WORK / 'pilot_1000_result.json').read_text(encoding='utf-8'))
pop_counts = base['sample']['population_counts']

def full_time(results, metric):
    m, se = p.stratified_mean_se(results, metric, pop_counts)
    return {
        'per_doc_ms': m * 1000,
        'total_hours': m * p.TOTAL_DOCS / 3600,
        'ci95_hours': [max(0.0, m - 1.96 * se) * p.TOTAL_DOCS / 3600,
                       (m + 1.96 * se) * p.TOTAL_DOCS / 3600],
    }

anomalies = {}
for key in ('non_html', 'empty_text', 'encoding_error', 'encoding_fallback', 'parse_error', 'extract_error', 'read_error', 'tokenize_error'):
    subset = [r for r in cold if key in r.get('flags', [])]
    anomalies[key] = {'count': len(subset), 'example_sha1': subset[0]['sha1'] if subset else None}

empty_rows = [r for r in cold if 'empty_text' in r.get('flags', [])]
with EMPTY_CSV.open('w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=['sha1', 'text_chars', 'path'])
    w.writeheader()
    for r in empty_rows:
        w.writerow({'sha1': r['sha1'], 'text_chars': r['text_chars'], 'path': r['path']})

result = {
    'task': 'pilot_1000_ext4_cold_warm',
    'html_root': str(HTML_ROOT),
    'parser': p.__dict__.get('PARSER_NAME', 'html.parser.HTMLParser (stdlib)'),
    'cold_elapsed_s': cold_elapsed,
    'warm_elapsed_s': warm_elapsed,
    'cold_pages_per_s': len(rows) / cold_elapsed,
    'warm_pages_per_s': len(rows) / warm_elapsed,
    'cold': cold_stats,
    'warm': warm_stats,
    'cold_warm_ratio': {
        metric: (cold_stats['overall'][metric]['mean'] / warm_stats['overall'][metric]['mean']
                 if warm_stats['overall'][metric]['mean'] else None)
        for metric in ('read_s', 'parse_s', 'tokenize_cut_s', 'tokenize_search_s', 'total_cut_s')
    },
    'extrapolation': {
        'total_docs': p.TOTAL_DOCS,
        'cold_exact': full_time(cold, 'total_cut_s'),
        'warm_exact': full_time(warm, 'total_cut_s'),
        'cold_search': full_time(cold, 'total_search_s'),
        'warm_search': full_time(warm, 'total_search_s'),
    },
    'text_bytes': cold_stats['overall']['text_bytes'],
    'anomalies': anomalies,
    'empty_text_count': len(empty_rows),
}
RESULT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

def ms_pair(s):
    return f'{s["mean"]*1000:.1f}/{s["p95"]*1000:.1f}'

lines = []
lines.append('# Pilot 1000 on ext4: cold vs warm')
lines.append('')
lines.append(f'- HTML_ROOT: `{HTML_ROOT}`；1,000 行清单')
lines.append(f'- cold: {cold_elapsed:.1f}s = {len(rows)/cold_elapsed:.2f} pages/s；warm: {warm_elapsed:.1f}s = {len(rows)/warm_elapsed:.2f} pages/s')
lines.append('- cold = 每文件 `posix_fadvise(DONTNEED)`；warm = 不 fadvise；parser = stdlib `html.parser`；未装 lxml')
lines.append('')
lines.append('## Overall 均值/P95（毫秒）')
lines.append('| pass | read | parse | cut | search | total_cut |')
lines.append('| --- | ---: | ---: | ---: | ---: | ---: |')
for name, s in (('cold', cold_stats), ('warm', warm_stats)):
    o = s['overall']
    lines.append(f'| {name} | {ms_pair(o["read_s"])} | {ms_pair(o["parse_s"])} | {ms_pair(o["tokenize_cut_s"])} | {ms_pair(o["tokenize_search_s"])} | {ms_pair(o["total_cut_s"])} |')
lines.append('')
lines.append('## Cold 分档 均值/P95（毫秒）')
lines.append('| shard | n | read | parse | cut | search |')
lines.append('| --- | ---: | ---: | ---: | ---: | ---: |')
for label in ('lt50k', '50-200k', 'gt200k'):
    s = cold_stats['by_shard'][label]
    lines.append(f'| {label} | {s["count"]} | {ms_pair(s["read_s"])} | {ms_pair(s["parse_s"])} | {ms_pair(s["tokenize_cut_s"])} | {ms_pair(s["tokenize_search_s"])} |')
lines.append('')
lines.append('## 外推（571,812，单进程）')
ex = result['extrapolation']
lines.append(f'- cold 精确: {ex["cold_exact"]["per_doc_ms"]:.1f} ms/页 → {ex["cold_exact"]["total_hours"]:.2f} h（CI {ex["cold_exact"]["ci95_hours"][0]:.2f}–{ex["cold_exact"]["ci95_hours"][1]:.2f}）')
lines.append(f'- warm 精确: {ex["warm_exact"]["per_doc_ms"]:.1f} ms/页 → {ex["warm_exact"]["total_hours"]:.2f} h（CI {ex["warm_exact"]["ci95_hours"][0]:.2f}–{ex["warm_exact"]["ci95_hours"][1]:.2f}）')
lines.append(f'- 正文字节: mean={result["text_bytes"]["mean"]:.0f} / median={result["text_bytes"]["p50"]:.0f} / P95={result["text_bytes"]["p95"]:.0f}；empty_text={len(empty_rows)}')
def ratio_text(value):
    return 'n/a' if value is None else f'{value:.2f}×'
lines.append(f'- cold/warm 比值: read={ratio_text(result["cold_warm_ratio"]["read_s"])} parse={ratio_text(result["cold_warm_ratio"]["parse_s"])} cut={ratio_text(result["cold_warm_ratio"]["tokenize_cut_s"])} total={ratio_text(result["cold_warm_ratio"]["total_cut_s"])}')
lines.append('')
lines.append(f'产物: `{RESULT_JSON}`、`{COLD_JSONL}`、`{WARM_JSONL}`、`{EMPTY_CSV}`')
SUMMARY_MD.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'result={RESULT_JSON} summary={SUMMARY_MD}')
