#!/usr/bin/env python3
import csv
import json
import os
import random
import sqlite3
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import jieba
jieba.setLogLevel(60)

HOME = Path.home()
WORK = HOME / 'search3_work'
SAMPLE = WORK / 'fts5_5000.csv'
TEXT_DB = WORK / 'fts5_5000' / 'fts_default.sqlite'
CLASS_DB = WORK / 'gap_classification.sqlite'
MANIFEST = WORK / 'manifest_full_544615.csv'
HTML_DIR = WORK / 'html'
OUT_DIR = WORK / 'e2e_5000'
OUT_DB = OUT_DIR / 'url_index_5000.sqlite'
OUT_SHA1_DB = OUT_DIR / 'sha1_index_5000.sqlite'
OUT_JSON = WORK / 'e2e_5000_result.json'
OUT_CSV = WORK / 'e2e_5000_query_results.csv'
OUT_DETAIL = WORK / 'e2e_5000_details.jsonl'
OUT_MD = WORK / 'e2e_5000_summary.md'
LOG = WORK / 'logs' / 'e2e_5000.log'

QUERIES = [
    '中国人民大学', '招生', '研究生', '经济学院', '新闻',
    '人工智能', '计算机', '法学院', '商学院', '图书馆',
    '就业', '国际交流', '奖学金', '科研', '教师',
    '讲座', '校友', '校园', '统计', '金融',
]
RANK = {'strict': 0, 'scheme': 1, 'slash': 2, 'missing': 3, '': 4, None: 4}
REPS = 10
os.environ['HTML_ROOT'] = str(HTML_DIR)
sys.path.insert(0, str(WORK / 'logs'))
import run_pilot_1000 as pilot


def log(msg):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def quantile(values, p):
    if not values:
        return 0.0
    values = sorted(values)
    idx = min(len(values) - 1, max(0, int(round((p / 100.0) * (len(values) - 1)))))
    return values[idx]


def pct(values, p):
    return quantile(values, p) * 1000.0


def ms_stats(values):
    return {
        'mean_ms': statistics.fmean(values) * 1000.0 if values else 0.0,
        'p50_ms': pct(values, 50),
        'p95_ms': pct(values, 95),
    }


def prep_query(q):
    tokens = [t.strip() for t in jieba.cut(q) if t.strip()]
    fq = ' '.join('"' + t.replace('"', '""') + '"' for t in tokens)
    return tokens, fq


def search(conn, fq, limit):
    return conn.execute(
        'SELECT rowid, bm25(fts) AS score FROM fts WHERE fts MATCH ? '
        'ORDER BY score LIMIT ?', (fq, limit)
    ).fetchall()


def timed_search(conn, fq, limit, reps=REPS):
    conn.execute(
        'SELECT rowid, bm25(fts) AS score FROM fts WHERE fts MATCH ? '
        'ORDER BY score LIMIT 1', (fq,)
    ).fetchone()
    times = []
    rows = None
    for _ in range(reps):
        t0 = time.perf_counter()
        rows = conn.execute(
            'SELECT rowid, bm25(fts) AS score FROM fts WHERE fts MATCH ? '
            'ORDER BY score LIMIT ?', (fq, limit)
        ).fetchall()
        times.append(time.perf_counter() - t0)
    return times, rows


def decode_html(raw):
    for enc in ('utf-8', 'gb18030'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode('utf-8', errors='replace')


OUT_DIR.mkdir(parents=True, exist_ok=True)
LOG.write_text('', encoding='utf-8')
for path in (OUT_DB, OUT_SHA1_DB):
    if path.exists():
        raise SystemExit(f'refusing to overwrite {path}')

sample = []
orig_sha1_by_rowid = {}
with SAMPLE.open(encoding='utf-8', newline='') as fh:
    for rowid, row in enumerate(csv.DictReader(fh), 1):
        sample.append(row)
        orig_sha1_by_rowid[rowid] = row['sha1']
log(f'sample={len(sample)}')

manifest = {}
with MANIFEST.open(encoding='utf-8', newline='') as fh:
    for row in csv.DictReader(fh):
        manifest[row['sha1']] = row

cls = sqlite3.connect(f'file:{CLASS_DB}?mode=ro', uri=True)
all_shas = [row['sha1'] for row in sample]
a_shas = set()
for start in range(0, len(all_shas), 500):
    chunk = all_shas[start:start + 500]
    marks = ','.join('?' for _ in chunk)
    for (sha1,) in cls.execute(
            f"SELECT DISTINCT sha1 FROM class_map WHERE class='A' AND sha1 IN ({marks})",
            chunk):
        a_shas.add(sha1)

kept = [row for row in sample if row['sha1'] in a_shas]
need = Counter(row['shard'] for row in sample if row['sha1'] not in a_shas)
non_a = len(sample) - len(kept)
log(f'original_A={len(kept)} non_A_excluded={non_a} replacement_need={dict(need)}')

text_by_sha1 = {}
text_conn = sqlite3.connect(f'file:{TEXT_DB}?mode=ro', uri=True)
for rowid, text in text_conn.execute('SELECT rowid,text FROM fts ORDER BY rowid'):
    sha1 = orig_sha1_by_rowid.get(rowid)
    if sha1 is None:
        raise SystemExit(f'unexpected text rowid {rowid}')
    text_by_sha1[sha1] = text
text_conn.close()

replacements = []
for row in manifest.values():
    if not any(need.values()):
        break
    sha1 = row['sha1']
    if sha1 in text_by_sha1:
        continue
    path = HTML_DIR / sha1[:2] / f'{sha1}.html'
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        continue
    shard = pilot.stratum_for(size)
    if need.get(shard, 0) <= 0:
        continue
    raw = path.read_bytes()
    parser = pilot.TreeBuilder()
    parser.feed(decode_html(raw))
    parser.close()
    tokens = [t.strip() for t in jieba.cut(pilot.extract_text(parser.root)) if t.strip()]
    text_by_sha1[sha1] = ' '.join(tokens)
    replacements.append({
        'sha1': sha1, 'bytes': size, 'shard': shard,
        'path': f'crawler/data/html/{sha1[:2]}/{sha1}.html', 'charset': '',
    })
    need[shard] -= 1
if any(need.values()):
    raise SystemExit(f'could not fill replacement strata: {dict(need)}')

final_rows = kept + replacements
final_rows.sort(key=lambda row: (row['shard'], row['sha1']))
if len(final_rows) != len(sample):
    raise SystemExit(f'final sample size {len(final_rows)} != {len(sample)}')
shas = [row['sha1'] for row in final_rows]
new_sha1_by_rowid = {rowid: sha1 for rowid, sha1 in enumerate(shas, 1)}
log(f'final_sample={len(final_rows)} replacements={len(replacements)} strata={dict(Counter(r["shard"] for r in final_rows))}')

candidates = {}
for start in range(0, len(shas), 500):
    chunk = shas[start:start + 500]
    marks = ','.join('?' for _ in chunk)
    sql = f'''SELECT m.sha1,c.ta_url,c.canon,c.match
              FROM class_map m JOIN cov c ON c.canon=m.canon
              WHERE m.class='A' AND m.sha1 IN ({marks})'''
    for sha1, ta_url, canon, match in cls.execute(sql, chunk):
        candidates.setdefault(sha1, {})[ta_url] = (ta_url, canon, match)

fallback = 0
for sha1 in shas:
    if not candidates.get(sha1):
        m = manifest.get(sha1)
        if not m:
            raise SystemExit(f'no URL candidate or manifest row for {sha1}')
        candidates[sha1] = {m['ta_url']: (m['ta_url'], m['canon'], m['match'])}
        fallback += 1
for sha1 in candidates:
    candidates[sha1] = sorted(
        candidates[sha1].values(),
        key=lambda x: (RANK.get((x[2] or '').lower(), 4), len(x[0]), x[0], x[1]),
    )
url_rows = sum(len(v) for v in candidates.values())
log(f'url_rows={url_rows} fallback={fallback} expansion={url_rows/len(shas):.4f}')

url_conn = sqlite3.connect(OUT_DB)
url_conn.execute('PRAGMA journal_mode=OFF')
url_conn.execute('PRAGMA synchronous=OFF')
url_conn.execute('PRAGMA temp_store=MEMORY')
url_conn.execute('PRAGMA cache_size=-200000')
url_conn.execute("CREATE VIRTUAL TABLE fts USING fts5(text, content='', tokenize='unicode61')")
url_conn.execute('CREATE TABLE docmap(doc_id INTEGER PRIMARY KEY, sha1 TEXT, ta_url TEXT, canon TEXT, match TEXT)')

t0 = time.perf_counter()
doc_id = 0
for i, row in enumerate(final_rows, 1):
    sha1 = row['sha1']
    text = text_by_sha1[sha1]
    for ta_url, canon, match in candidates[sha1]:
        doc_id += 1
        url_conn.execute('INSERT INTO fts(rowid,text) VALUES (?,?)', (doc_id, text))
        url_conn.execute(
            'INSERT INTO docmap(doc_id,sha1,ta_url,canon,match) VALUES (?,?,?,?,?)',
            (doc_id, sha1, ta_url, canon, match),
        )
    if i % 500 == 0:
        url_conn.commit()
        log(f'indexed_source={i}/{len(final_rows)} url_docs={doc_id}')
url_conn.commit()
url_conn.execute('VACUUM')
url_conn.commit()
build_s = time.perf_counter() - t0
log(f'url_index_built docs={doc_id} build_s={build_s:.2f} bytes={OUT_DB.stat().st_size}')

sha1_conn = sqlite3.connect(OUT_SHA1_DB)
sha1_conn.execute('PRAGMA journal_mode=OFF')
sha1_conn.execute('PRAGMA synchronous=OFF')
sha1_conn.execute('PRAGMA temp_store=MEMORY')
sha1_conn.execute('PRAGMA cache_size=-200000')
sha1_conn.execute("CREATE VIRTUAL TABLE fts USING fts5(text, content='', tokenize='unicode61')")
t0 = time.perf_counter()
for rowid, row in enumerate(final_rows, 1):
    sha1_conn.execute('INSERT INTO fts(rowid,text) VALUES (?,?)', (rowid, text_by_sha1[row['sha1']]))
    if rowid % 1000 == 0:
        sha1_conn.commit()
sha1_conn.commit()
sha1_conn.execute('VACUUM')
sha1_conn.commit()
sha1_build_s = time.perf_counter() - t0
log(f'sha1_index_built docs={len(final_rows)} build_s={sha1_build_s:.2f} bytes={OUT_SHA1_DB.stat().st_size}')

docmap = {
    doc_id: {'sha1': sha1, 'ta_url': ta_url, 'canon': canon, 'match': match}
    for doc_id, sha1, ta_url, canon, match in url_conn.execute(
        'SELECT doc_id,sha1,ta_url,canon,match FROM docmap ORDER BY doc_id'
    )
}

rows_out = []
details = []
for q in QUERIES:
    tokens, fq = prep_query(q)
    sha1_hits = sha1_conn.execute('SELECT count(*) FROM fts WHERE fts MATCH ?', (fq,)).fetchone()[0]
    url_hits = url_conn.execute('SELECT count(*) FROM fts WHERE fts MATCH ?', (fq,)).fetchone()[0]

    sha1_times, sha1_res = timed_search(sha1_conn, fq, 10)
    url10_times, url10_res = timed_search(url_conn, fq, 10)
    url50_times, url50_res = timed_search(url_conn, fq, 50)

    sha1_top10 = [new_sha1_by_rowid[r] for r, _ in sha1_res[:10]]
    url_top10 = [docmap[r] for r, _ in url10_res[:10]]
    url50 = [docmap[r] for r, _ in url50_res]

    seen = set()
    dedup_sha1_top10 = []
    for d in url50:
        if d['sha1'] not in seen:
            seen.add(d['sha1'])
            dedup_sha1_top10.append(d)
        if len(dedup_sha1_top10) >= 10:
            break

    url_sha1s = [d['sha1'] for d in url_top10]
    url_urls = [d['ta_url'] for d in url_top10]
    dedup_sha1s = [d['sha1'] for d in dedup_sha1_top10]
    dedup_urls = [d['ta_url'] for d in dedup_sha1_top10]

    overlap_sha1 = len(set(url_sha1s) & set(dedup_sha1s)) / 10.0
    overlap_url = len(set(url_urls) & set(dedup_urls)) / 10.0
    overlap_direct = len(set(sha1_top10) & set(dedup_sha1s)) / 10.0
    same_page_dups = len(url_top10) - len(set(url_sha1s))

    row = {
        'query': q,
        'tokens': ' '.join(tokens),
        'sha1_hits': sha1_hits,
        'url_hits': url_hits,
        'url_top10_n': len(url_top10),
        'sha1_top10_n': len(dedup_sha1_top10),
        'same_page_dups_url_top10': same_page_dups,
        'overlap_sha1_at10': round(overlap_sha1, 4),
        'overlap_url_at10': round(overlap_url, 4),
        'overlap_direct_sha1_at10': round(overlap_direct, 4),
        'sha1_top10_p50_ms': round(ms_stats(sha1_times)['p50_ms'], 4),
        'sha1_top10_p95_ms': round(ms_stats(sha1_times)['p95_ms'], 4),
        'url_top10_p50_ms': round(ms_stats(url10_times)['p50_ms'], 4),
        'url_top10_p95_ms': round(ms_stats(url10_times)['p95_ms'], 4),
        'url_top50_p50_ms': round(ms_stats(url50_times)['p50_ms'], 4),
        'url_top50_p95_ms': round(ms_stats(url50_times)['p95_ms'], 4),
    }
    rows_out.append(row)
    details.append({
        'query': q,
        'tokens': tokens,
        'sha1_top10': sha1_top10,
        'url_top10': url_top10,
        'sha1_dedup_top10': dedup_sha1_top10,
        'same_page_dups_url_top10': same_page_dups,
        'overlap_sha1_at10': round(overlap_sha1, 4),
        'overlap_url_at10': round(overlap_url, 4),
    })
    log(f'query={q} hits={sha1_hits}/{url_hits} dups={same_page_dups} overlap={overlap_sha1:.2f}')

with OUT_CSV.open('w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows_out[0]))
    w.writeheader()
    w.writerows(rows_out)
with OUT_DETAIL.open('w', encoding='utf-8') as fh:
    for d in details:
        fh.write(json.dumps(d, ensure_ascii=False) + '\n')

lat_sha1 = []
lat_url10 = []
lat_url50 = []
for r in rows_out:
    lat_sha1.append(r['sha1_top10_p50_ms'])
    lat_url10.append(r['url_top10_p50_ms'])
    lat_url50.append(r['url_top50_p50_ms'])
dups = [r['same_page_dups_url_top10'] for r in rows_out]
overlaps_sha1 = [r['overlap_sha1_at10'] for r in rows_out]
overlaps_url = [r['overlap_url_at10'] for r in rows_out]
dups_queries = sum(1 for d in dups if d > 0)
result = {
    'original_sample': len(sample),
    'original_A': len(kept),
    'non_A_excluded': non_a,
    'replacements': len(replacements),
    'replacement_strata': dict(Counter(r['shard'] for r in replacements)),
    'final_sample_sha1': len(final_rows),
    'final_strata': dict(Counter(r['shard'] for r in final_rows)),
    'url_docs': doc_id,
    'expansion': doc_id / len(final_rows),
    'fallback_urls': fallback,
    'build_s': build_s,
    'sha1_build_s': sha1_build_s,
    'url_index_bytes': OUT_DB.stat().st_size,
    'sha1_index_bytes': OUT_SHA1_DB.stat().st_size,
    'queries': len(QUERIES),
    'reps_per_query': REPS,
    'same_page_dups_url_top10_total': sum(dups),
    'same_page_dups_url_top10_avg': statistics.fmean(dups),
    'same_page_dups_url_top10_max': max(dups),
    'queries_with_dup': dups_queries,
    'overlap_sha1_at10_avg': statistics.fmean(overlaps_sha1),
    'overlap_url_at10_avg': statistics.fmean(overlaps_url),
    'latency_p50_of_query_p50_ms': {
        'sha1_top10': quantile(lat_sha1, 50),
        'url_top10': quantile(lat_url10, 50),
        'url_top50': quantile(lat_url50, 50),
    },
    'notes': [
        'original 5,000 sample had 243 non-A sha1; replaced with A docs from manifest in the same size strata',
        'both indexes are contentless FTS5 with the same jieba-tokenized text; URL index has one row per TA URL',
        'latency is warm in-process, 10 reps/query; OS page cache not controlled',
        'overlap is exact set overlap at 10; sha1-level and URL-level reported separately',
    ],
}
OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

lines = [
    '# 5,000 页端到端与 URL/sha1 去重对照',
    '',
    f'- 原始样本 {len(sample)}；A 类保留 {len(kept)}；非 A 剔除 {non_a}；同分层补 {len(replacements)}；最终 {len(final_rows)}',
    f'- 分层: {dict(Counter(r["shard"] for r in final_rows))}',
    f'- URL 展开 {doc_id} 行（{doc_id/len(final_rows):.4f}×）；fallback={fallback}',
    f'- 索引: sha1 5,000 docs {sha1_build_s:.2f}s / {OUT_SHA1_DB.stat().st_size/1024**2:.1f} MiB；URL {doc_id} docs {build_s:.2f}s / {OUT_DB.stat().st_size/1024**2:.1f} MiB',
    f'- 查询: {len(QUERIES)} 条；jieba 精确切词；每条 warm 10 次取 P50/P95',
    f'- 延迟 P50: sha1 top10 {quantile(lat_sha1,50):.3f} ms；URL top10 {quantile(lat_url10,50):.3f} ms；URL top50 {quantile(lat_url50,50):.3f} ms',
    f'- URL top10 同页重复: 总 {sum(dups)} 条；均值 {statistics.fmean(dups):.2f}/query；最大 {max(dups)}；{dups_queries}/{len(QUERIES)} 条 query 出现',
    f'- top10 重合率: sha1 级 {statistics.fmean(overlaps_sha1)*100:.1f}%；URL 级 {statistics.fmean(overlaps_url)*100:.1f}%',
    f'- 明细: `{OUT_CSV}`、`{OUT_DETAIL}`',
]
OUT_MD.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'done result={OUT_JSON} summary={OUT_MD}')
