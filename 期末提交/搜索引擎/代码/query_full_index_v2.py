#!/usr/bin/env python3
import argparse, csv, json, math, sqlite3, statistics, sys, time, re
from pathlib import Path
from collections import Counter
import jieba
jieba.setLogLevel(60)
HOME=Path.home(); WORK=HOME/'search3_work'; HTML_DIR=WORK/'html'
sys.path.insert(0,str(WORK/'logs'))
import run_pilot_1000 as pilot
import build_full_index_v2 as b2
DOMAIN_STOP=frozenset({'一方面', '上', '下', '不过', '与', '且', '中', '中国人民大学', '为', '为什么', '乃至', '之', '了', '于', '人大', '什么', '从', '从而', '他', '他们', '以', '以及', '会', '但', '但是', '作为', '你', '关于', '其', '其中', '内', '则', '到', '即', '及', '及其', '另一方面', '另外', '只有', '只要', '可', '可以', '同时', '向', '吗', '呢', '和', '因为', '因此', '在', '地', '基于', '外', '大家', '她', '如何', '如果', '它', '对', '对于', '将', '尽管', '属于', '并', '并且', '应', '应当', '应该', '得', '必须', '怎样', '想', '成为', '我', '我们', '或', '或者', '所', '所以', '把', '按', '按照', '无论', '是', '是否', '根据', '此', '此外', '然而', '由', '由于', '的', '着', '系', '经过', '给', '而', '而且', '而是', '能', '能够', '自', '自己', '虽然', '被', '要', '该', '过', '还是', '还有', '这', '这些', '进而', '通过', '那', '那些', '里', '针对', '除了', '随着', '需', '需要'}); MAX_OR_HITS=200000

def quote(t): return '"'+t.replace('"','""')+'"'
def tokenize(q): return [t.strip() for t in jieba.cut(q) if t.strip()]
def count_hits(conn,expr):
    if not expr: return 0
    return conn.execute('SELECT count(*) FROM fts WHERE fts MATCH ?',(expr,)).fetchone()[0]
def build_query(conn,q,and_min=10):
    original=tokenize(q); used=[t for t in original if t not in DOMAIN_STOP] or list(original)
    and_expr=' '.join(quote(t) for t in used); n=count_hits(conn,and_expr)
    if n>=and_min: return original,used,and_expr,'AND',n
    ts=list(used); expr=' OR '.join(quote(t) for t in ts); n=count_hits(conn,expr)
    while n>MAX_OR_HITS and len(ts)>2:
        dfs=[(count_hits(conn,quote(t)),t) for t in ts]; _,drop=max(dfs); ts.remove(drop)
        expr=' OR '.join(quote(t) for t in ts); n=count_hits(conn,expr)
    return original,ts,expr,'OR',n

def build_or_query(conn,q):
    original=tokenize(q); used=[t for t in original if t not in DOMAIN_STOP] or list(original)
    ts=list(used); expr=' OR '.join(quote(t) for t in ts); n=count_hits(conn,expr)
    while n>MAX_OR_HITS and len(ts)>2:
        dfs=[(count_hits(conn,quote(t)),t) for t in ts]; _,drop=max(dfs); ts.remove(drop)
        expr=' OR '.join(quote(t) for t in ts); n=count_hits(conn,expr)
    return original,ts,expr,'OR',n

def search(conn,expr,limit,tw,bw=1.0):
    return conn.execute('''SELECT d.sha1,d.url,d.title,d.pagerank,d.body_len,d.simhash,
                                  bm25(fts,?,?) AS bm25
                           FROM fts JOIN doc d ON d.doc_id=fts.rowid
                           WHERE fts MATCH ? AND d.body_len>=50
                           ORDER BY bm25 LIMIT ?''',(tw,bw,expr,limit)).fetchall()

def with_final(rows,alpha):
    if not rows: return []
    prs=[max(float(r[3] or 0),0.0) for r in rows]; lp=[math.log1p(x) for x in prs]; mx=max(lp) if lp else 0.0
    out=[]
    for r,pr,x in zip(rows,prs,lp):
        final=float(r[6])-(alpha*(x/mx if mx else 0.0))
        out.append(tuple(r)+(final,))
    return out

class TextCache:
    def __init__(self): self.cache={}
    def text(self,sha1):
        if sha1 in self.cache: return self.cache[sha1]
        path=HTML_DIR/sha1[:2]/f'{sha1}.html'
        raw=path.read_bytes(); html=b2.decode_html(raw)
        p=pilot.TreeBuilder(); p.feed(html); p.close()
        text=re.sub(r'\s+',' ',pilot.extract_text(p.root)).strip()
        self.cache[sha1]=text; return text

def shingles(text,n=8):
    s=re.sub(r'\s+','',text)
    return {s[i:i+n] for i in range(max(1,len(s)-n+1))}

def jaccard(a,b):
    A=shingles(a); B=shingles(b)
    return len(A&B)/max(1,len(A|B))

def clean_top(rows,text_cache,jac_threshold=0.8,limit=10):
    out=[]
    for r in rows:
        if all(jaccard(text_cache.text(r[0]),text_cache.text(c[0]))<jac_threshold for c in out):
            out.append(r)
            if len(out)>=limit: break
    return out

def top_near_pairs(rows,jac_threshold=0.8,text_cache=None):
    n=0
    for i in range(len(rows)):
        for j in range(i+1,len(rows)):
            if jaccard(text_cache.text(rows[i][0]),text_cache.text(rows[j][0]))>=jac_threshold: n+=1
    return n

def dedupe(rows,threshold=10,jac_threshold=0.8,text_cache=None):
    if not rows: return [],{'raw':0,'dedup':0,'near_pairs':0,'checked_pairs':0},[]
    parent=list(range(len(rows)))
    def find(x):
        while parent[x]!=x:
            parent[x]=parent[parent[x]]; x=parent[x]
        return x
    def union(a,b):
        ra,rb=find(a),find(b)
        if ra!=rb: parent[rb]=ra
    checked=0; near=0; mask=(1<<64)-1
    for i,a in enumerate(rows):
        ha=int(a[5] or 0)&mask
        for j in range(i+1,len(rows)):
            b=rows[j]; hb=int(b[5] or 0)&mask
            if (ha^hb).bit_count()>threshold: continue
            checked+=1
            if jaccard(text_cache.text(a[0]),text_cache.text(b[0]))>=jac_threshold:
                union(i,j); near+=1
    groups={}
    for i,r in enumerate(rows): groups.setdefault(find(i),[]).append(i)
    reps=[]
    for idxs in groups.values():
        # representative = highest BM25; deterministic tie on URL
        i=max(idxs,key=lambda z:(float(rows[z][6]),rows[z][1]))
        reps.append(i)
    reps.sort(key=lambda i:float(rows[i][7]))
    roots=[find(i) for i in range(len(rows))]
    return [rows[i] for i in reps],{'raw':len(rows),'dedup':len(reps),'near_pairs':near,'checked_pairs':checked},roots

def quantile(v,p):
    v=sorted(v); return v[min(len(v)-1,max(0,int(round((p/100.0)*(len(v)-1)))))]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--index',required=True); ap.add_argument('--prefix',default='full_index_official20_v2')
    ap.add_argument('--queries-json',default=''); ap.add_argument('--queries-limit',type=int,default=0)
    ap.add_argument('--b-title-weight',type=float,default=3.0); ap.add_argument('--alpha',type=float,default=0.2)
    ap.add_argument('--simhash-threshold',type=int,default=10); ap.add_argument('--jaccard-threshold',type=float,default=0.8)
    ap.add_argument('--reps',type=int,default=5)
    args=ap.parse_args(); index=Path(args.index)
    if not index.exists(): raise SystemExit(f'missing index: {index}')
    queries=['中国人民大学','招生','研究生','经济学院','新闻','人工智能','计算机','法学院','商学院','图书馆','就业','国际交流','奖学金','科研','教师','讲座','校友','校园','统计','金融']
    if args.queries_json:
        data=json.loads(Path(args.queries_json).read_text(encoding='utf-8'))
        queries=[item['query'] for uid in data for item in uid['queries']]
        if args.queries_limit: queries=queries[:args.queries_limit]
    conn=sqlite3.connect(f'file:{index}?mode=ro',uri=True)
    docs=conn.execute('SELECT count(*) FROM doc').fetchone()[0]
    tc=TextCache(); rows_out=[]; details=[]; lat_a=[]; lat_b=[]; dedup_a=[]; dedup_b=[]; overlaps=[]; sem={'AND':0,'OR':0}
    for q in queries:
        original,used,expr,semantics,hits=build_query(conn,q)
        # A search repeated for warm latency
        ta=[]; a_raw=None
        for _ in range(args.reps):
            t0=time.perf_counter(); a_raw=with_final(search(conn,expr,100,1.0,1.0),0.0); ta.append(time.perf_counter()-t0)
        lat_a.extend(ta)
        t0=time.perf_counter(); a_all,a_stats,a_roots=dedupe(a_raw,args.simhash_threshold,args.jaccard_threshold,tc); dedup_a.append(time.perf_counter()-t0)
        a_top=clean_top(a_all,tc,args.jaccard_threshold,10)
        if len(a_top)<10 and semantics!='OR':
            o2,u2,e2,s2,h2=build_or_query(conn,q)
            a_raw2=with_final(search(conn,e2,100,1.0,1.0),0.0)
            a_all2,a_stats2,a_roots2=dedupe(a_raw2,args.simhash_threshold,args.jaccard_threshold,tc)
            if len(a_all2)>len(a_all):
                original,used,expr,semantics,hits=o2,u2,e2,s2,h2
                a_raw,a_all,a_stats,a_roots=a_raw2,a_all2,a_stats2,a_roots2
                a_top=clean_top(a_all,tc,args.jaccard_threshold,10)
        a_dups=top_near_pairs(a_top,args.jaccard_threshold,tc)
        b_raw=None; tb=[]
        for _ in range(args.reps):
            t0=time.perf_counter(); b_raw=with_final(search(conn,expr,100,args.b_title_weight,1.0),args.alpha); tb.append(time.perf_counter()-t0)
        lat_b.extend(tb)
        t0=time.perf_counter(); b_all,b_stats,b_roots=dedupe(b_raw,args.simhash_threshold,args.jaccard_threshold,tc); dedup_b.append(time.perf_counter()-t0)
        b_top=clean_top(b_all,tc,args.jaccard_threshold,10)
        if len(b_top)<10 and semantics!='OR':
            o2,u2,e2,s2,h2=build_or_query(conn,q)
            b_raw2=with_final(search(conn,e2,100,args.b_title_weight,1.0),args.alpha)
            b_all2,b_stats2,b_roots2=dedupe(b_raw2,args.simhash_threshold,args.jaccard_threshold,tc)
            if len(b_all2)>len(b_all):
                original,used,expr,semantics,hits=o2,u2,e2,s2,h2
                b_raw,b_all,b_stats,b_roots=b_raw2,b_all2,b_stats2,b_roots2
                b_top=clean_top(b_all,tc,args.jaccard_threshold,10)
        b_dups=top_near_pairs(b_top,args.jaccard_threshold,tc)
        sem[semantics]+=1
        a_shas={r[0] for r in a_top}; b_shas={r[0] for r in b_top}; overlap=len(a_shas&b_shas)/10.0; overlaps.append(overlap)
        for run,top,roots in (('A',a_top,a_roots),('B',b_top,b_roots)):
            for rank,r in enumerate(top,1):
                rows_out.append({'query':q,'run':run,'rank':rank,'sha1':r[0],'url':r[1],'title':r[2],
                                 'pagerank':r[3],'body_len':r[4],'simhash':r[5],'bm25':r[6],'final':r[7]})
        details.append({'query':q,'tokens':original,'used_tokens':used,'semantics':semantics,'hits':hits,
                        'a_raw':len(a_raw),'a_dedup':a_stats['dedup'],'a_checked_pairs':a_stats['checked_pairs'],
                        'a_near_pairs':a_stats['near_pairs'],'a_top10_dups':a_dups,
                        'b_raw':len(b_raw),'b_dedup':b_stats['dedup'],'b_checked_pairs':b_stats['checked_pairs'],
                        'b_near_pairs':b_stats['near_pairs'],'b_top10_dups':b_dups,
                        'overlap_at10':round(overlap,4),'a_top10':[r[:7] for r in a_top],'b_top10':[r[:8] for r in b_top]})
    for name,data in [('csv',rows_out)]:
        with (WORK/f'{args.prefix}.csv').open('w',encoding='utf-8',newline='') as fh:
            w=csv.DictWriter(fh,fieldnames=list(data[0])); w.writeheader(); w.writerows(data)
    md=[f'# 全量索引 v2 干跑 top-10（SimHash 去重）','']
    for d in details:
        md.append(f"## {d['query']}（{d['semantics']}，hits={d['hits']}，A/B 重合 {d['overlap_at10']*100:.0f}%）")
        md.append(f"A raw={d['a_raw']} dedup={d['a_dedup']} near_pairs={d['a_near_pairs']} top10_dups={d['a_top10_dups']}")
        for i,r in enumerate(d['a_top10'],1): md.append(f"A{i}. {r[2]} | {r[1]} | bm25={r[6]:.4f}")
        md.append(f"B raw={d['b_raw']} dedup={d['b_dedup']} near_pairs={d['b_near_pairs']} top10_dups={d['b_top10_dups']}")
        for i,r in enumerate(d['b_top10'],1): md.append(f"B{i}. {r[2]} | {r[1]} | final={r[7]:.4f}")
        md.append('')
    (WORK/f'{args.prefix}_top10.md').write_text('\n'.join(md),encoding='utf-8')
    result={'index':str(index),'documents':docs,'queries':len(queries),'queries_source':args.queries_json or 'builtin',
            'semantics_counts':sem,'reps_per_query':args.reps,'b_title_weight':args.b_title_weight,'pr_alpha':args.alpha,
            'simhash_threshold':args.simhash_threshold,'jaccard_threshold':args.jaccard_threshold,
            'a_search_ms':{'p50':quantile(lat_a,50)*1000,'p95':quantile(lat_a,95)*1000},
            'b_search_ms':{'p50':quantile(lat_b,50)*1000,'p95':quantile(lat_b,95)*1000},
            'a_dedup_ms':{'p50':quantile(dedup_a,50)*1000,'p95':quantile(dedup_a,95)*1000},
            'b_dedup_ms':{'p50':quantile(dedup_b,50)*1000,'p95':quantile(dedup_b,95)*1000},
            'overlap_a_b_at10_avg':statistics.fmean(overlaps),
            'same_page_dups_a':sum(d['a_top10_dups'] for d in details),
            'same_page_dups_b':sum(d['b_top10_dups'] for d in details),
            'a_near_pairs':sum(d['a_near_pairs'] for d in details),'b_near_pairs':sum(d['b_near_pairs'] for d in details),
            'csv':str(WORK/f'{args.prefix}.csv'),'top10_md':str(WORK/f'{args.prefix}_top10.md')}
    (WORK/f'{args.prefix}_result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    sm=['# 全量索引 v2 干跑','',
        f'- index: `{index}`；docs: {docs:,}；queries: {len(queries)}',
        f'- semantics: {sem}；B: title={args.b_title_weight} alpha={args.alpha}',
        f'- SimHash hamming<={args.simhash_threshold} + Jaccard>={args.jaccard_threshold}',
        f"- A search P50/P95: {result['a_search_ms']['p50']:.2f}/{result['a_search_ms']['p95']:.2f} ms；dedup: {result['a_dedup_ms']['p50']:.2f}/{result['a_dedup_ms']['p95']:.2f} ms",
        f"- B search P50/P95: {result['b_search_ms']['p50']:.2f}/{result['b_search_ms']['p95']:.2f} ms；dedup: {result['b_dedup_ms']['p50']:.2f}/{result['b_dedup_ms']['p95']:.2f} ms",
        f"- A/B top10 重合: {result['overlap_a_b_at10_avg']*100:.1f}%",
        f"- top10 实测重复: A {result['same_page_dups_a']} 条 / B {result['same_page_dups_b']} 条；近重复对 A {result['a_near_pairs']} / B {result['b_near_pairs']}",
        f'- 明细: `{result["csv"]}`、`{result["top10_md"]}`']
    (WORK/f'{args.prefix}_summary.md').write_text('\n'.join(sm)+'\n',encoding='utf-8')
    print(json.dumps({k:result[k] for k in ('documents','semantics_counts','a_search_ms','b_search_ms','a_dedup_ms','b_dedup_ms','overlap_a_b_at10_avg','same_page_dups_a','same_page_dups_b')},ensure_ascii=False))
if __name__=='__main__': main()
