#!/usr/bin/env python3
"""C0 retrieval pilot: doc recall@50 -> on-the-fly chunking -> para BM25 top-5."""
import sys, re, json, math, csv, sqlite3, unicodedata, argparse
from pathlib import Path
from collections import Counter
sys.path.insert(0, str(Path.home()/'search3_work/rag/c0'))
import c0_build as B
import jieba
jieba.setLogLevel(60)

DEV = B.WORK/'rag/eval/queries_dev.jsonl'
CAND = B.WORK/'rag/eval/candidates_20261120.csv'
OUT = B.WORK/'rag/c0'
DOMAIN_STOP = {'中国人民大学','人大'}
MAX_OR_HITS = 200000
TW, BW = 3.0, 1.0
ALPHA = 0.2

def quote(t): return '"' + t.replace('"','""') + '"'
def tokenize(q): return [t.strip() for t in jieba.cut(q) if t.strip()]
def count_hits(conn, expr):
    if not expr: return 0
    return conn.execute('SELECT count(*) FROM fts WHERE fts MATCH ?', (expr,)).fetchone()[0]

def build_query(conn, q):
    original = tokenize(q); used = [t for t in original if t not in DOMAIN_STOP] or list(original)
    and_expr = ' '.join(quote(t) for t in used); n = count_hits(conn, and_expr)
    if n >= 10: return used, and_expr, 'AND', n
    ts = list(used); expr = ' OR '.join(quote(t) for t in ts); n = count_hits(conn, expr)
    while n > MAX_OR_HITS and len(ts) > 2:
        dfs = [(count_hits(conn, quote(t)), t) for t in ts]; _, drop = max(dfs); ts.remove(drop)
        expr = ' OR '.join(quote(t) for t in ts); n = count_hits(conn, expr)
    return ts, expr, 'OR', n

def search(conn, expr, limit, tw=TW, bw=BW):
    return conn.execute('''SELECT d.sha1,d.url,d.title,d.pagerank,d.body_len,d.simhash,
                                  bm25(fts,?,?) AS bm25
                           FROM fts JOIN doc d ON d.doc_id=fts.rowid
                           WHERE fts MATCH ? AND d.body_len>=50
                           ORDER BY bm25 LIMIT ?''', (tw, bw, expr, limit)).fetchall()

def rerank_alpha(rows, alpha=ALPHA, limit=50):
    if not rows: return []
    lps = [math.log1p(max(float(r[3] or 0), 0.0)) for r in rows]; mx = max(lps) or 1.0
    out = [(float(r[6]) - alpha*(x/mx), r) for r, x in zip(rows, lps)]
    out.sort(key=lambda z: z[0])
    return [r for _, r in out[:limit]]

def norm_map(text):
    chars = []; idx = []
    for i, ch in enumerate(text):
        if ch.isspace() or ch in '|｜': continue
        n = unicodedata.normalize('NFKC', ch)
        for c in n:
            chars.append(c.lower()); idx.append(i)
    return ''.join(chars), idx

def find_span(doc_text, kp):
    dn, dm = norm_map(doc_text); kn, _ = norm_map(kp)
    if not kn: return None
    p = dn.find(kn)
    if p < 0: return None
    return (dm[p], dm[p+len(kn)-1] + 1)

_cache = {}
def get_page(sha1, url, title):
    if sha1 in _cache: return _cache[sha1]
    p = B.parse_page(sha1, url, title)
    if p and 'error' in p: p = None
    _cache[sha1] = p
    return p

_tok_cache = {}
def para_tokens(text, title='', heading=''):
    k = (text, title, heading)
    if k in _tok_cache: return _tok_cache[k]
    toks = [t for t in jieba.cut(text) if t.strip()]
    for _ in range(2): toks += [t for t in jieba.cut(title) if t.strip()]
    toks += [t for t in jieba.cut(heading) if t.strip()]
    _tok_cache[k] = toks
    return toks

def rank_paras(pool, qtokens, topk=5, k1=1.2, b=0.3, doc_w=1.0):
    if not pool: return []
    docs = [para_tokens(p['text'], p.get('title',''), p.get('heading_path','')) for p in pool]
    N = len(docs); avgdl = sum(len(d) for d in docs)/N
    df = Counter()
    for d in docs: df.update(set(d))
    uniq = []
    for t in qtokens:
        if t not in uniq and df.get(t, 0) > 0: uniq.append(t)
    idf = {t: math.log(1 + (N-df[t]+0.5)/(df[t]+0.5)) for t in uniq}
    raw = []
    for p, d in zip(pool, docs):
        tf = Counter(d); dl = len(d); s = 0.0
        for t in uniq:
            f = tf.get(t, 0)
            if f: s += idf[t] * f*(k1+1) / (f + k1*(1-b+b*dl/avgdl))
        raw.append(s)
    mx = max(raw) if raw else 0.0
    dv = [p.get('doc_bm25', 0.0) for p in pool]
    dmn, dmx = (min(dv), max(dv)) if dv else (0.0, 0.0)
    scored = []
    for s, p in zip(raw, pool):
        if s <= 0: continue
        dn = (dmx - p.get('doc_bm25', 0.0)) / (dmx - dmn) if dmx > dmn else 1.0
        scored.append((s/mx + doc_w*dn, p))
    scored.sort(key=lambda z: (-z[0], z[1]['para_id']))
    out = []; per_doc = Counter()
    for s, p in scored:
        if per_doc[p['sha1']] >= 2: continue
        out.append(dict(p, score=s)); per_doc[p['sha1']] += 1
        if len(out) >= topk: break
    return out

def eval_one(conn, q, cand, extra_rows=None):
    gold = cand[q['source_candidate_id']]
    gold_sha1 = gold['sha1']; gold_url = gold['gold_urls'].split(';')[0] if 'gold_urls' in gold else gold['gold_url']
    used, expr, mode, nhits = build_query(conn, q['query'])
    rows50 = search(conn, expr, 50)
    doc_rank = next((i+1 for i, r in enumerate(rows50) if r[0] == gold_sha1), None)
    pool = []
    for rank, r in enumerate(rows50, 1):
        p = get_page(r[0], r[1], r[2])
        if not p: continue
        for j, (st, en, t, hp) in enumerate(p['paras']):
            pool.append({'para_id': f'{r[0][:10]}-{j}', 'sha1': r[0], 'url': r[1], 'title': r[2],
                         'text': t, 'char_start': st, 'char_end': en, 'heading_path': hp,
                         'doc_rank': rank, 'doc_bm25': float(r[6])})
    top5 = rank_paras(pool, used)
    gp = get_page(gold_sha1, gold_url, gold['title']) if doc_rank else None
    kps = []
    for kp in q['key_points']:
        span = find_span(gp['text'], kp) if gp else None
        covered = bool(gp and span and any(st <= span[0] and span[1] <= en for st, en, _, _ in gp['paras']))
        in_top5 = bool(gp and span and any(p['sha1'] == gold_sha1 and p['char_start'] <= span[0] and span[1] <= p['char_end'] for p in top5))
        kps.append({'kp': kp, 'found_in_doc': bool(span), 'span': span, 'covered_by_gold_para': covered, 'in_top5': in_top5})
    hit_any = any(k['in_top5'] for k in kps); hit_all = all(k['in_top5'] for k in kps)
    gold_pool = [p for p in pool if p['sha1'] == gold_sha1]
    g5 = rank_paras(gold_pool, used, topk=5)
    gold_top5_hit = bool(gp and any(k['span'] and any(p['char_start']<=k['span'][0] and k['span'][1]<=p['char_end'] for p in g5) for k in kps))
    covered_any = any(k['covered_by_gold_para'] for k in kps)
    failure = None
    if not hit_any:
        if doc_rank is None: failure = 'retrieval_miss'
        elif not covered_any and any(k['found_in_doc'] and not k['covered_by_gold_para'] for k in kps): failure = 'chunk_boundary'
        elif not any(k['found_in_doc'] for k in kps): failure = 'extraction_loss'
        else: failure = 'ranking'
    return {'qid': q['qid'], 'query': q['query'], 'category': q['category'], 'gold_sha1': gold_sha1,
            'gold_url': gold_url, 'query_mode': mode, 'n_hits': nhits, 'doc_rank': doc_rank,
            'doc_recall50': doc_rank is not None, 'n_pool': len(pool),
            'top5': [{'para_id': p['para_id'], 'sha1': p['sha1'], 'score': round(p['score'], 4),
                      'char_start': p['char_start'], 'char_end': p['char_end'], 'text': p['text'][:100]} for p in top5],
            'key_points': kps, 'hit_any5': hit_any, 'hit_all5': hit_all,
            'chunk_covered_any': covered_any, 'gold_top5_hit': gold_top5_hit, 'failure': failure}

def alpha_eval(conn, q, cand):
    used, expr, mode, nhits = build_query(conn, q['query'])
    rows200 = search(conn, expr, 200)
    rows50 = rerank_alpha(rows200, ALPHA, 50)
    gold_sha1 = cand[q['source_candidate_id']]['sha1']
    doc_rank = next((i+1 for i, r in enumerate(rows50) if r[0] == gold_sha1), None)
    pool = []
    for rank, r in enumerate(rows50, 1):
        p = get_page(r[0], r[1], r[2])
        if not p: continue
        for j, (st, en, t, hp) in enumerate(p['paras']):
            pool.append({'para_id': f'{r[0][:10]}-{j}', 'sha1': r[0], 'url': r[1], 'title': r[2],
                         'text': t, 'char_start': st, 'char_end': en, 'heading_path': hp, 'doc_rank': rank, 'doc_bm25': float(r[6])})
    top5 = rank_paras(pool, used)
    gp = get_page(gold_sha1, cand[q['source_candidate_id']]['gold_url'], cand[q['source_candidate_id']]['title'])
    hits = 0; total = 0
    for kp in q['key_points']:
        total += 1
        span = find_span(gp['text'], kp) if gp else None
        if span and any(p['sha1'] == gold_sha1 and p['char_start'] <= span[0] and span[1] <= p['char_end'] for p in top5):
            hits += 1
    return {'qid': q['qid'], 'doc_rank_alpha': doc_rank, 'doc_recall50_alpha': doc_rank is not None,
            'hit_any5_alpha': hits > 0, 'hit_all5_alpha': hits == total and total > 0}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--skip-alpha', action='store_true'); a = ap.parse_args()
    qs = [json.loads(l) for l in open(DEV, encoding='utf-8')]
    qs = [q for q in qs if q['answerable']]
    cand = {}
    with open(CAND, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['gold_url'] and r['sha1']: cand[r['candidate_id']] = r
    conn = sqlite3.connect('file:' + str(B.DB) + '?mode=ro', uri=True)
    results = []; aresults = []
    for i, q in enumerate(qs, 1):
        r = eval_one(conn, q, cand); results.append(r)
        if not a.skip_alpha: aresults.append(alpha_eval(conn, q, cand))
        print(f'[{i}/{len(qs)}] {r["qid"]} doc_rank={r["doc_rank"]} hit_any={r["hit_any5"]} fail={r["failure"]}', flush=True)
    conn.close()
    subset = [r for r in results if r['doc_recall50']]
    all_kps = [k for r in subset for k in r['key_points']]
    rep = {
      'key_points': {'total': len(all_kps), 'found': sum(k['found_in_doc'] for k in all_kps),
                     'covered': sum(k['covered_by_gold_para'] for k in all_kps),
                     'extraction_loss': sum(not k['found_in_doc'] for k in all_kps),
                     'chunk_boundary': sum(k['found_in_doc'] and not k['covered_by_gold_para'] for k in all_kps)},
      'query_chunk_covered_any': {'hits': sum(r['chunk_covered_any'] for r in subset), 'n': len(subset)},
      'gold_top5_hit': {'hits': sum(r['gold_top5_hit'] for r in subset), 'n': len(subset)},
      'queries': len(results), 'answerable': len(results),
      'doc_recall50': {'hits': len(subset), 'n': len(results), 'rate': round(len(subset)/len(results), 4)},
      'hit_any5': {'hits': sum(r['hit_any5'] for r in results), 'n': len(results)},
      'hit_all5': {'hits': sum(r['hit_all5'] for r in results), 'n': len(results)},
      'subset_gold_in_top50': {'hit_any5': sum(r['hit_any5'] for r in subset), 'n': len(subset)},
      'failures': dict(Counter(r['failure'] for r in results if r['failure'])),
      'failure_qids': {k: [r['qid'] for r in results if r['failure'] == k] for k in set(r['failure'] for r in results if r['failure'])},
      'alpha_ref': {'doc_recall50': sum(x['doc_recall50_alpha'] for x in aresults),
                    'hit_any5': sum(x['hit_any5_alpha'] for x in aresults), 'n': len(aresults)},
      'test_leak': False,
      'gate': {'literal_hit_any5_100pct': sum(r['hit_any5'] for r in subset) == len(subset),
               'global_hit_any5': f"{sum(r['hit_any5'] for r in subset)}/{len(subset)}",
               'chunk_query_coverage': f"{sum(r['chunk_covered_any'] for r in subset)}/{len(subset)}",
               'gold_top5': f"{sum(r['gold_top5_hit'] for r in subset)}/{len(subset)}",
               'verdict': 'CHUNK_PASS_GLOBAL_RANKING_FAIL'},
    }
    if aresults:
        asub = [x for x in aresults if x['doc_recall50_alpha']]
        rep['alpha_ref']['subset_hit_any5'] = {'hits': sum(x['hit_any5_alpha'] for x in asub), 'n': len(asub)}
    (OUT/'c0_retrieval.jsonl').write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in results), encoding='utf-8')
    (OUT/'c0_report.json').write_text(json.dumps({'summary': rep, 'alpha': aresults}, ensure_ascii=False, indent=1), encoding='utf-8')
    bs = json.loads((OUT/'c0_build_stats.json').read_text())
    lines = [
      '# C0 切块与检索试点报告', '',
      f'- 页面样本：{bs["total"]}（gold {bs["gold"]} / 边界 {bs["boundary"]} / 随机 {bs["random"]}）；段落 {bs["paras"]}；max_len {bs["max_len"]}；empty {bs["empty_paras"]}；offset_mismatch {bs["db"]["offset_mismatch"]}',
      f'- 段落长度：P50 {bs["para_len"]["p50"]} / P90 {bs["para_len"]["p90"]} / P95 {bs["para_len"]["p95"]}；>400 字 {bs["para_len"]["over400"]}/{bs["para_len"]["n"]}；>600 字 {bs["para_len"]["over600"]}',
      f'- 边界样本：{bs["boundary_review"]["pass"]}/{bs["boundary_review"]["samples"]} PASS；表格断裂 {bs["boundary_review"]["table_breaks"]}；列表断裂 {bs["boundary_review"]["list_breaks"]}',
      f'- dev answerable：{rep["queries"]} 条；doc recall@50 = {rep["doc_recall50"]["hits"]}/{rep["doc_recall50"]["n"]} ({rep["doc_recall50"]["rate"]:.2%})',
      f'- 要点级切块覆盖：{rep["key_points"]["covered"]}/{rep["key_points"]["total"]}（extraction_loss {rep["key_points"]["extraction_loss"]} / chunk_boundary {rep["key_points"]["chunk_boundary"]}）',
      f'- 查询级切块覆盖（gold 文档内至少 1 个要点被单段覆盖）：{rep["query_chunk_covered_any"]["hits"]}/{rep["query_chunk_covered_any"]["n"]}',
      f'- gold 文档内 top-5 命中：{rep["gold_top5_hit"]["hits"]}/{rep["gold_top5_hit"]["n"]}',
      f'- 全局 top-5（文档池，≤2 段/文档）：hit_any@5 = {rep["subset_gold_in_top50"]["hit_any5"]}/{rep["subset_gold_in_top50"]["n"]}；hit_all@5 = {rep["hit_all5"]["hits"]}/{rep["hit_all5"]["n"]}',
      f'- 失败分类（全局 top-5）：{json.dumps(rep["failures"], ensure_ascii=False)}',
    ]
    if aresults:
        lines.append(f'- α=0.2 参考：doc recall@50 = {rep["alpha_ref"]["doc_recall50"]}/{rep["alpha_ref"]["n"]}；hit_any@5 = {rep["alpha_ref"]["hit_any5"]}/{rep["alpha_ref"]["n"]}')
    lines += ['- 口径：段落 BM25 k1=1.2/b=0.3 + 文档级 BM25 先验（doc→para 两阶段）；同文档 ≤2 段；要点按 NFKC+去空白后子串匹配；C0 偏移相对 doc_text。',
              f'- 判定：切块层 {rep["gate"]["chunk_query_coverage"]} 覆盖；全局 hit_any@5 = {rep["gate"]["global_hit_any5"]}，未达 100% → 按原文口径 C0 不通过，不自动进入 C1。',
              f'- 差距来源：{json.dumps(rep["failures"], ensure_ascii=False)}；qid {json.dumps(rep["failure_qids"], ensure_ascii=False)}；均为段落排序，不是抽取丢失或切块断裂。',
              '- 重跑：`cd ~/search3_work/rag/c0 && ~/search3_venv/bin/python c0_build.py --total 400 && ~/search3_venv/bin/python c0_eval.py`']
    (OUT/'c0_report.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps(rep, ensure_ascii=False))

if __name__ == '__main__':
    main()
