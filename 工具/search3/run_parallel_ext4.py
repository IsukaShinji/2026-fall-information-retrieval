#!/usr/bin/env python3
import csv
import json
import multiprocessing as mp
import os
import sqlite3
import sys
import time
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
os.environ['HTML_ROOT'] = str(WORK / 'html_ext4' / 'crawler' / 'data' / 'html')
sys.path.insert(0, str(WORK / 'logs'))
import run_pilot_1000 as p

MANIFEST = WORK / 'pilot_1000.csv'
LEVELS = tuple(int(x) for x in sys.argv[1:]) if len(sys.argv) > 1 else (1, 2, 4, 8)
SUFFIX = '' if LEVELS == (1, 2, 4, 8) else '_' + '_'.join(str(n) for n in LEVELS)
RESULT = WORK / f'pilot_1000_ext4_parallel{SUFFIX}.json'
SUMMARY = WORK / f'pilot_1000_ext4_parallel{SUFFIX}_summary.md'
RUN_LOG = WORK / 'logs' / 'pilot_1000_ext4_parallel.log'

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
    with RUN_LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')

def worker(worker_rows, barrier, start_event, out_queue):
    import jieba
    jieba.setLogLevel(60)
    jieba.initialize()
    list(jieba.cut('预热文本'))
    list(jieba.cut_for_search('预热文本'))
    try:
        barrier.wait(timeout=180)
    except Exception as exc:
        out_queue.put({'error': f'barrier:{type(exc).__name__}:{exc}', 'n': 0})
        return
    start_event.wait(timeout=180)
    t0 = time.perf_counter()
    n = 0
    read_sum = 0.0
    total_sum = 0.0
    flags = {}
    for row in worker_rows:
        r = p.measure_page(row, meta.get(row['sha1'], {}), drop_cache=False)
        n += 1
        read_sum += r['read_s']
        total_sum += r['total_cut_s']
        for flag in r.get('flags', []):
            flags[flag] = flags.get(flag, 0) + 1
    elapsed = time.perf_counter() - t0
    out_queue.put({'n': n, 'elapsed_s': elapsed, 'read_sum': read_sum, 'total_sum': total_sum, 'flags': flags})

def run_level(workers):
    ctx = mp.get_context('fork')
    chunks = [rows[i::workers] for i in range(workers)]
    barrier = ctx.Barrier(workers + 1)
    start_event = ctx.Event()
    out_queue = ctx.Queue()
    procs = [ctx.Process(target=worker, args=(chunk, barrier, start_event, out_queue)) for chunk in chunks]
    for proc in procs:
        proc.start()
    try:
        barrier.wait(timeout=180)
    except Exception as exc:
        for proc in procs:
            proc.terminate()
        raise RuntimeError(f'workers failed to initialize: {exc}') from exc
    t0 = time.perf_counter()
    start_event.set()
    for proc in procs:
        proc.join()
    wall = time.perf_counter() - t0
    results = [out_queue.get(timeout=30) for _ in range(workers)]
    errors = [r for r in results if 'error' in r]
    total_n = sum(r.get('n', 0) for r in results)
    if errors:
        raise RuntimeError(f'worker errors: {errors}')
    return {
        'workers': workers,
        'pages': total_n,
        'wall_s': wall,
        'pages_per_s': total_n / wall,
        'read_mean_ms': sum(r['read_sum'] for r in results) / total_n * 1000,
        'pipeline_mean_ms': sum(r['total_sum'] for r in results) / total_n * 1000,
        'flags': {k: sum(r.get('flags', {}).get(k, 0) for r in results) for k in {k for r in results for k in r.get('flags', {})}},
    }

RUN_LOG.write_text('', encoding='utf-8')
runs = []
for n in LEVELS:
    log(f'parallel start workers={n}')
    run = run_level(n)
    runs.append(run)
    log(f'parallel done workers={n} wall={run["wall_s"]:.2f}s pages/s={run["pages_per_s"]:.2f}')
base = next((r['pages_per_s'] for r in runs if r['workers'] == 1), None)
for run in runs:
    run['speedup'] = run['pages_per_s'] / base if base else None
RESULT.write_text(json.dumps({'pages': len(rows), 'runs': runs}, ensure_ascii=False, indent=2), encoding='utf-8')

lines = ['# Pilot 1000 ext4 parallel throughput', '']
lines.append('| workers | pages | wall_s | pages/s | speedup | read_mean_ms | pipeline_mean_ms |')
lines.append('| ---: | ---: | ---: | ---: | ---: | ---: | ---: |')
for run in runs:
    speedup = 'n/a' if run['speedup'] is None else f'{run["speedup"]:.2f}×'
    lines.append(f'| {run["workers"]} | {run["pages"]} | {run["wall_s"]:.2f} | {run["pages_per_s"]:.2f} | {speedup} | {run["read_mean_ms"]:.2f} | {run["pipeline_mean_ms"]:.2f} |')
lines.append('')
lines.append(f'- 同一 `pilot_1000.csv`；ext4；warm；未装 lxml；不计 worker 启动/jieba 预热。')
lines.append(f'- 产物: `{RESULT}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'result={RESULT} summary={SUMMARY}')
