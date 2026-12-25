#!/usr/bin/env python3
import csv
import json
import statistics
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
CSV_PATH = WORK / 'e2e_5000_query_results.csv'
JSON_PATH = WORK / 'e2e_5000_result.json'
MD_PATH = WORK / 'e2e_5000_summary.md'


def quantile(values, p):
    values = sorted(values)
    idx = min(len(values) - 1, max(0, int(round((p / 100.0) * (len(values) - 1)))))
    return values[idx]


with CSV_PATH.open(encoding='utf-8', newline='') as fh:
    rows = list(csv.DictReader(fh))

lat_sha1 = [float(r['sha1_top10_p50_ms']) for r in rows]
lat_url10 = [float(r['url_top10_p50_ms']) for r in rows]
lat_url50 = [float(r['url_top50_p50_ms']) for r in rows]
p95_sha1 = [float(r['sha1_top10_p95_ms']) for r in rows]
p95_url10 = [float(r['url_top10_p95_ms']) for r in rows]
p95_url50 = [float(r['url_top50_p95_ms']) for r in rows]
dups = [int(r['same_page_dups_url_top10']) for r in rows]
overlaps_sha1 = [float(r['overlap_sha1_at10']) for r in rows]
overlaps_url = [float(r['overlap_url_at10']) for r in rows]

result = json.loads(JSON_PATH.read_text(encoding='utf-8'))
result['same_page_dups_url_top10_total'] = sum(dups)
result['same_page_dups_url_top10_avg'] = statistics.fmean(dups)
result['same_page_dups_url_top10_max'] = max(dups)
result['queries_with_dup'] = sum(1 for d in dups if d > 0)
result['overlap_sha1_at10_avg'] = statistics.fmean(overlaps_sha1)
result['overlap_url_at10_avg'] = statistics.fmean(overlaps_url)
result['latency_p50_of_query_p50_ms'] = {
    'sha1_top10': round(quantile(lat_sha1, 50), 4),
    'url_top10': round(quantile(lat_url10, 50), 4),
    'url_top50': round(quantile(lat_url50, 50), 4),
}
result['latency_p95_of_query_p95_ms'] = {
    'sha1_top10': round(quantile(p95_sha1, 50), 4),
    'url_top10': round(quantile(p95_url10, 50), 4),
    'url_top50': round(quantile(p95_url50, 50), 4),
}
JSON_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')

lines = [
    '# 5,000 页端到端与 URL/sha1 去重对照',
    '',
    f"- 原始样本 {result['original_sample']}；A 类保留 {result['original_A']}；非 A 剔除 {result['non_A_excluded']}；同分层补 {result['replacements']}；最终 {result['final_sample_sha1']}",
    f"- 分层: {result['final_strata']}",
    f"- URL 展开 {result['url_docs']} 行（{result['expansion']:.4f}×）；fallback={result['fallback_urls']}",
    f"- 索引: sha1 {result['final_sample_sha1']:,} docs {result['sha1_build_s']:.2f}s / {result['sha1_index_bytes']/1024**2:.1f} MiB；URL {result['url_docs']:,} docs {result['build_s']:.2f}s / {result['url_index_bytes']/1024**2:.1f} MiB",
    f"- 查询: {result['queries']} 条；jieba 精确切词；每条 warm {result['reps_per_query']} 次取 P50/P95",
    f"- 延迟 P50: sha1 top10 {quantile(lat_sha1,50):.3f} ms；URL top10 {quantile(lat_url10,50):.3f} ms；URL top50 {quantile(lat_url50,50):.3f} ms",
    f"- URL top10 同页重复: 总 {sum(dups)} 条；均值 {statistics.fmean(dups):.2f}/query；最大 {max(dups)}；{sum(1 for d in dups if d > 0)}/{len(rows)} 条 query 出现",
    f"- top10 重合率: sha1 级 {statistics.fmean(overlaps_sha1)*100:.1f}%；URL 级 {statistics.fmean(overlaps_url)*100:.1f}%",
    f"- 结论: URL 主键会在 top-10 引入同页重复；按 sha1 建主键是必要的",
    f"- 明细: `{CSV_PATH}`、`{WORK / 'e2e_5000_details.jsonl'}`",
]
MD_PATH.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(json.dumps(result['latency_p50_of_query_p50_ms'], ensure_ascii=False))
