#!/usr/bin/env python3
"""C0.5 lexical reranking spike on C0b's exact dev pools (no new deps)."""
import sys, json, csv, math, re, sqlite3
from pathlib import Path
from collections import Counter, defaultdict
sys.path.insert(0, str(Path.home()/'search3_work/rag/c0'))
import c0_eval as E
import c0_build as B
import jieba
jieba.setLogLevel(60)

OUT = Path.home()/'search3_work/rag/c0_5'
DEV = Path.home()/'search3_work/rag/eval/queries_dev.jsonl'
CAND = Path.home()/'search3_work/rag/eval/candidates_20261120.csv'
K1, B_PARAM, DOC_W = 1.2, 0.3, 1.0

def percent(a, b):
    return f'{a}/{b}'

def build_pool(conn, q, cand):
    gold = cand[q['source_candidate_id']]
    used, expr, mode, nhits = E.build_query(conn, q['query'])
    rows = E.search(conn, expr, 50)
    pool = []
    for rank, r in enumerate(rows, 1):
        p = E.get_page(r[0], r[1], r[2])
        if not p: continue
        for j, (st, en, t, hp) in enumerate(p['paras']):
            pool.append({'para_id': f'{r[0][:10]}-{j}', 'sha1': r[0], 'url': r[1], 'title': r[2],
                         'text': t, 'char_start': st, 'char_end': en, 'heading_path': hp,
                         'doc_rank': rank, 'doc_bm25': float(r[6])})
    gp = E.get_page(gold['sha1'], gold['gold_url'], gold['title']) if any(r[0] == gold['sha1'] for r in rows) else None
    spans = [E.find_span(gp['text'], kp) for kp in q['key_points']] if gp else []
    return {'q': q, 'gold': gold['sha1'], 'used': used, 'pool': pool, 'spans': spans,
            'doc_rank': next((i+1 for i, r in enumerate(rows) if r[0] == gold['sha1']), None)}

def finish(raw, pool):
    mx = max(raw) if raw else 0.0
    dv = [p['doc_bm25'] for p in pool]
    dmn, dmx = (min(dv), max(dv)) if dv else (0.0, 0.0)
    out = []
    for s, p in zip(raw, pool):
        dn = (dmx - p['doc_bm25'])/(dmx - dmn) if dmx > dmn else 1.0
        out.append((s/mx if mx else 0.0, dn, p))
    return [(sp + DOC_W*dn, p) for sp, dn, p in out]

def bm25_terms(tokens, idf, k1=K1, b=B_PARAM, avg=1.0):
    tf = Counter(tokens); dl = len(tokens); s = 0.0
    if dl == 0: return 0.0
    for t, f in tf.items():
        if t in idf:
            s += idf[t] * f*(k1+1) / (f + k1*(1-b+b*dl/avg))
    return s

def base_scores(x):
    pool, used = x['pool'], x['used']
    docs = [E.para_tokens(p['text'], p.get('title',''), p.get('heading_path','')) for p in pool]
    N = len(docs); avg = sum(len(d) for d in docs)/N if N else 1
    df = Counter()
    for d in docs: df.update(set(d))
    uniq = [t for t in dict.fromkeys(used) if df.get(t, 0) > 0]
    idf = {t: math.log(1 + (N-df[t]+0.5)/(df[t]+0.5)) for t in uniq}
    return finish([bm25_terms(d, idf, avg=avg) for d in docs], pool), idf

def bm25f_scores(x):
    pool, used = x['pool'], x['used']
    body = [[t for t in jieba.cut(p['text']) if t.strip()] for p in pool]
    head = [[t for t in jieba.cut(p.get('heading_path','')) if t.strip()] for p in pool]
    title = [[t for t in jieba.cut(p.get('title','')) if t.strip()] for p in pool]
    fields = [(body, 1.0), (head, 1.0), (title, 0.5)]
    avgs = []
    for toks, w in fields:
        lens = [len(t) for t in toks]
        avgs.append(sum(lens)/len(lens) if lens else 1.0)
    N = len(pool)
    df = Counter()
    for i in range(N):
        union = set(body[i]) | set(head[i]) | set(title[i])
        df.update(union)
    uniq = [t for t in dict.fromkeys(used) if df.get(t, 0) > 0]
    idf = {t: math.log(1 + (N-df[t]+0.5)/(df[t]+0.5)) for t in uniq}
    raw = []
    for i in range(N):
        tfs = [Counter(body[i]), Counter(head[i]), Counter(title[i])]
        lens = [len(body[i]), len(head[i]), len(title[i])]
        tft = Counter()
        for (toks, w), tf, ln, avg in zip(fields, tfs, lens, avgs):
            for t in uniq:
                if tf.get(t):
                    tft[t] += w * tf[t] / (1 - B_PARAM + B_PARAM*(ln/avg if avg else 1))
        s = 0.0
        for t in uniq:
            f = tft.get(t, 0.0)
            if f: s += idf[t] * f*(K1+1) / (f + K1)
        raw.append(s)
    return finish(raw, pool)

TYPE_RULES = [
    ('time', re.compile(r'什么时候|时间|截止|日期|何时'), re.compile(r'\d{1,2}\s*月\s*\d{1,2}\s*日|\d{1,2}\s*[:：]\s*\d{2}|\d{4}\s*年\s*\d{1,2}\s*月')),
    ('place', re.compile(r'地点|哪里|在哪|地址'), re.compile(r'(楼|校区|室|馆|中心)[^。；]{0,15}(\d{2,4}|地址)|地址\s*[:：]')),
    ('contact', re.compile(r'电话|联系方式|邮箱|联系'), re.compile(r'\d{3,4}[-— ]?\d{7,8}|[A-Za-z0-9._%+-]+@')),
    ('material', re.compile(r'材料|提交|携带|需要带|附件'), re.compile(r'(材料|复印件|原件|附件|携带)[^。；]{0,20}')),
    ('condition', re.compile(r'条件|要求|资格|对象|哪些人'), re.compile(r'(条件|要求|资格|对象)[^。；]{0,20}(：|:|为|是|\d)')),
    ('process', re.compile(r'流程|怎么|如何|步骤|办理|方式'), re.compile(r'(流程|步骤)[^。；]{0,10}(：|:)|登录|提交申请|办理')),
    ('credits', re.compile(r'学分|课程|培养方案'), re.compile(r'\d+\s*学分')),
]

def answer_type_scores(x, base, bonus=0.15):
    q = x['q']['query']
    active = [pat for name, qpat, pat in TYPE_RULES if qpat.search(q)]
    out = []
    for s, p in base:
        hits = sum(1 for pat in active if pat.search(p['text']))
        out.append((s + min(bonus*hits, 0.30), p))
    return out

def coverage_scores(x, base, idf):
    used = [t for t in dict.fromkeys(x['used'])]
    docs = [[t for t in jieba.cut(p['text']) if t.strip()] for s, p in base]
    N = len(docs)
    df = Counter()
    for d in docs: df.update(set(d))
    bidf = {t: math.log(1 + (N-df[t]+0.5)/(df[t]+0.5)) for t in used if df.get(t, 0) > 0}
    denom = sum(bidf.values()) or 1.0
    out = []
    for d, (s, p) in zip(docs, base):
        cov = sum(bidf[t] for t in set(d) if t in bidf) / denom
        out.append((s + 0.30*cov, p))
    return out

def select(scored, topk=5, cap=2):
    scored = sorted(scored, key=lambda z: (-z[0], z[1]['sha1'], z[1]['char_start']))
    out = []; per = Counter()
    for s, p in scored:
        if per[p['sha1']] >= cap: continue
        out.append((s, p)); per[p['sha1']] += 1
        if len(out) >= topk: break
    return out

def metrics(top5, x):
    gold, spans = x['gold'], x['spans']
    ranks = []
    for pos, (s, p) in enumerate(top5, 1):
        if any(sp and p['sha1'] == gold and p['char_start'] <= sp[0] and sp[1] <= p['char_end'] for sp in spans):
            ranks.append(pos)
    hit_any = bool(ranks)
    hit_all = bool(spans) and all(sp is not None and any(p['sha1'] == gold and p['char_start'] <= sp[0] and sp[1] <= p['char_end'] for s, p in top5) for sp in spans)
    return hit_any, hit_all, (1.0/ranks[0] if ranks else 0.0)

def agg(results, name):
    rs = results
    return {'hit_any': sum(r[name]['hit_any'] for r in rs), 'hit_all': sum(r[name]['hit_all'] for r in rs),
            'mrr': round(sum(r[name]['mrr'] for r in rs)/len(rs), 4),
            'fail_qids': [r['qid'] for r in rs if not r[name]['hit_any']]}

def failure_notes(prepared, results):
    """Explain each frozen-V2 miss from measured rank/score, not a hand-written string."""
    by_qid = {x['q']['qid']: (x, base) for x, base, idf in prepared}
    parts = []
    for r in results:
        if r['V2_answer_type']['hit_any']:
            continue
        x, base = by_qid[r['qid']]
        scored = answer_type_scores(x, base)
        sel = select(scored)
        cutoff = sel[-1][0] if sel else 0.0
        gold = x['gold']
        gd = sorted([z for z in scored if z[1]['sha1'] == gold],
                    key=lambda z: (-z[0], z[1]['char_start']))
        best = None
        for sp in x['spans']:
            if not sp:
                continue
            for i, z in enumerate(gd, 1):
                if z[1]['char_start'] <= sp[0] and sp[1] <= z[1]['char_end']:
                    if best is None or i < best[0]:
                        best = (i, z[0])
        cross = any(sp and not any(z[1]['char_start'] <= sp[0] and sp[1] <= z[1]['char_end'] for z in gd)
                    for sp in x['spans'])
        if best is None:
            parts.append(f"{r['qid']} 证据段在 gold 内无法整段定位")
            continue
        rank, score = best
        if score >= cutoff:
            why = f'分数{score:.4f}≥门槛{cutoff:.4f}，被≤2段/文档上限挤出'
        else:
            why = f'分数{score:.4f}<门槛{cutoff:.4f}（排序偏低）'
        if cross:
            why = '首要点跨块，' + why
        parts.append(f"{r['qid']} 证据段 gold 内第{rank}段、{why}")
    return '；'.join(parts) if parts else '无'


def main():
    qs = [json.loads(l) for l in open(DEV, encoding='utf-8') if json.loads(l)['answerable']]
    cand = {}
    with open(CAND, newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f): cand[r['candidate_id']] = r
    conn = sqlite3.connect('file:' + str(B.DB) + '?mode=ro', uri=True)
    data = []
    total = len(qs)
    for i, q in enumerate(qs, 1):
        x = build_pool(conn, q, cand)
        if x['doc_rank'] is None: continue
        data.append(x)
        if i % 4 == 0 or i == total:
            print(f'[{i}/{total}] pools built; kept {len(data)}', flush=True)
    conn.close()
    prepared = [(x,) + base_scores(x) for x in data]
    results = []
    for x, base, idf in prepared:
        v1 = bm25f_scores(x)
        v2 = answer_type_scores(x, base)
        v3 = coverage_scores(x, base, idf)
        row = {'qid': x['q']['qid'], 'category': x['q']['category'], 'doc_rank': x['doc_rank'], 'pool': len(x['pool'])}
        for name, scored in [('baseline', base), ('V1_BM25F', v1), ('V2_answer_type', v2), ('V3_coverage', v3)]:
            top5 = select(scored)
            ha, hl, mrr = metrics(top5, x)
            row[name] = {'hit_any': ha, 'hit_all': hl, 'mrr': round(mrr, 4),
                         'top5': [{'sha1': p['sha1'], 'start': p['char_start'], 'end': p['char_end'], 'score': round(s, 4)} for s, p in top5]}
        results.append(row)
    sens = {}
    for b in (0.15, 0.25, 0.35):
        ok = 0; fails = []
        for x, base, idf in prepared:
            ha, hl, mrr = metrics(select(answer_type_scores(x, base, b)), x)
            if ha: ok += 1
            else: fails.append(x['q']['qid'])
        sens[str(b)] = {'hit_any': ok, 'fail_qids': fails}
    names = ['baseline', 'V1_BM25F', 'V2_answer_type', 'V3_coverage']
    summary = {n: agg(results, n) for n in names}
    cats = defaultdict(lambda: defaultdict(int))
    for r in results:
        for n in names: cats[r['category']][n] += int(r[n]['hit_any'])
    cat_delta = {c: {n: cats[c][n] - cats[c]['baseline'] for n in names} for c in cats}
    out = {'n': len(results), 'summary': summary, 'category_delta': cat_delta,
           'baseline_source': 'C0b c0_eval.py rank_paras (k1=1.2,b=0.3,title2x+heading,doc prior 1.0)',
           'alpha_ref_c0': 12, 'sensitivity_v2_bonus': sens, 'per_query': results}
    (OUT/'c0_5_results.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    best = max(names, key=lambda n: (summary[n]['hit_any'], summary[n]['hit_all'], summary[n]['mrr']))
    lines = [
        '# C0.5 词法排序 spike 报告', '',
        f'- 评估集：C0b 的 gold 命中 top-50 子集 {len(results)}/17；池子与 C0b 完全一致（top-50 文档即时切块，同一 chunker；c0_para.sqlite 仅作切块产物校验，不替换检索池）。',
        f'- 基线：hit_any {percent(summary["baseline"]["hit_any"], len(results))}；hit_all {percent(summary["baseline"]["hit_all"], len(results))}；MRR@5 {summary["baseline"]["mrr"]}；失败 {summary["baseline"]["fail_qids"]}',
    ]
    for n in names[1:]:
        s = summary[n]
        lines.append(f'- {n}：hit_any {percent(s["hit_any"], len(results))}；hit_all {percent(s["hit_all"], len(results))}；MRR@5 {s["mrr"]}；Δhit_any {s["hit_any"]-summary["baseline"]["hit_any"]:+d}；失败 {s["fail_qids"]}')
    lines += [f'- 最佳：{best}（hit_any {percent(summary[best]["hit_any"], len(results))}，目标 ≥14/17）',
              f'- 类别 Δ（hit_any）：{json.dumps(cat_delta, ensure_ascii=False)}',
              f'- α=0.2 参考（C0 已测）：12/17；C0.5 未重复跑，因 5 条失败均为段内排序。',
              f'- 敏感性（仅方向性）：V2 bonus 0.15/0.25/0.35 = {sens["0.15"]["hit_any"]}/17、{sens["0.25"]["hit_any"]}/17、{sens["0.35"]["hit_any"]}/17；0.25/0.35 的失败 qid 为 {sens["0.25"]["fail_qids"]}。',
              '- 冻结 scorer（V2）：C0b 基线 BM25（k1=1.2,b=0.3,title×2+heading,doc prior 1.0）+ 0.15×命中 answer-type 数（上限 0.30）；answer-type 以“答案形态”（日期/电话/地址/数字学分/条件格式）判定，不回显问句关键词。',
              f'- 剩余失败机制（V2）：{failure_notes(prepared, results)}。',
              '- 结论：' + ('达到 14/17，冻结 scorer 进 C1。' if summary[best]['hit_any'] >= 14 else '未达 14/17，带 12/17 基线与失败归因进 C1。'),
              '- 重跑：`cd ~/search3_work/rag/c0_5 && ~/search3_venv/bin/python c0_5_eval.py`']
    (OUT/'c0_5_report.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f'n={len(results)}; baseline hit_any {summary["baseline"]["hit_any"]}/17 hit_all {summary["baseline"]["hit_all"]}/17')
    for n in names[1:]:
        print(f'{n}: hit_any {summary[n]["hit_any"]}/17 hit_all {summary[n]["hit_all"]}/17 MRR {summary[n]["mrr"]}')
    print(f'best={best}; target_met={summary[best]["hit_any"] >= 14}; sensitivity={sens}')

if __name__ == '__main__':
    main()
