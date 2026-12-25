# DEPRECATED 2026-11-22: A 使用 title=1.0，与提交件 run_A（title=3）不符；
# 本脚本仅为旧 v2 辅助实验，结果写 /tmp，违反 AGENTS.md 第 2 条。
# 报告口径以 eval_map_v3.py（A/B0 均 title=3.0）为准，请勿重跑或引用其数字。
import csv, math, sqlite3, sys, collections, openpyxl, json
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
sys.path.insert(0,'/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0,'~/search3_work/logs')
from crawler import urlnorm
import query_full_index_v2 as qv
BASE=Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/search3/work3')
GAP='~/search3_work/gap_classification.csv'; INDEX='~/search3_work/full_index_v2/full_index_544615_simhash.sqlite'
var={}; meta={}
with open(GAP,encoding='utf-8',newline='') as f:
    for r in csv.DictReader(f):
        c=r['canon']; meta[c]=(r['class'],r.get('sha1') or '')
for c in meta:
    try: p=urlsplit(c)
    except ValueError: continue
    if p.scheme not in ('http','https'): continue
    vs=[c]; other='https' if p.scheme=='http' else 'http'
    vs.append(urlunsplit((other,p.netloc,p.path,p.query,'')))
    if p.path.endswith('/') and len(p.path)>1: vs.append(urlunsplit((p.scheme,p.netloc,p.path[:-1],p.query,'')))
    else: vs.append(urlunsplit((p.scheme,p.netloc,p.path+'/',p.query,'')))
    for v in vs: var.setdefault(v,c)
def load(name):
    wb=openpyxl.load_workbook(BASE/name,read_only=True,data_only=True); ws=wb.worksheets[0]
    rows=list(ws.iter_rows(values_only=True)); h=rows[0]; qi=h.index('query'); ui=h.index('url'); ri=h.index('rel')
    out=collections.defaultdict(dict)
    for r in rows[1:]:
        rel=int(r[ri]);
        if rel<=0: continue
        u=str(r[ui]) if r[ui] else ''; c=urlnorm.normalize(u); base=var.get(c)
        if not base: continue
        cls,sha=meta[base]
        if cls=='A' and sha: out[str(r[qi])][sha]=max(out[str(r[qi])].get(sha,0),rel)
    wb.close(); return out
dev={}
for part in (load('2022秋标注.xlsx'),load('2024秋标注.xlsx')):
    for q,d in part.items():
        cur=dev.setdefault(q,{})
        for s,r in d.items(): cur[s]=max(cur.get(s,0),r)
val=load('2025秋标注.xlsx')
def ndcg(rows,qr,k=10):
    gains={s:(2**v-1) for s,v in qr.items()}; dcg=0
    for i,(sha,*_) in enumerate(rows[:k],1): dcg+=gains.get(sha,0)/math.log2(i+1)
    ideal=sorted(gains.values(),reverse=True)[:k]
    return dcg/sum(g/math.log2(i+1) for i,g in enumerate(ideal,1)) if ideal else None
con=sqlite3.connect(f'file:{INDEX}?mode=ro',uri=True); tc=qv.TextCache()
def eval_set(qrels,label):
    a=[]; b=[]; stats=[]
    for q,qr in qrels.items():
        _,_,expr,_,_=qv.build_query(con,q)
        ra=qv.with_final(qv.search(con,expr,100,1.0,1.0),0.0)
        da,sa,_=qv.dedupe(ra,10,0.8,tc); da=qv.clean_top(da,tc,0.8,10); a.append(ndcg(da,qr)); stats.append(sa)
        rb=qv.with_final(qv.search(con,expr,100,3.0,1.0),0.2)
        db,sb,_=qv.dedupe(rb,10,0.8,tc); db=qv.clean_top(db,tc,0.8,10); b.append(ndcg(db,qr)); stats.append(sb)
    print(label,'nq',len(a),'A',sum(a)/len(a),'B',sum(b)/len(b),'delta', (sum(b)-sum(a))/len(a))
    print(' dedup avg',{'raw':sum(s['raw'] for s in stats)/len(stats),'dedup':sum(s['dedup'] for s in stats)/len(stats),'near':sum(s['near_pairs'] for s in stats)/len(stats),'checked':sum(s['checked_pairs'] for s in stats)/len(stats)})
    return {'nq':len(a),'A':sum(a)/len(a),'B':sum(b)/len(b),'delta':(sum(b)-sum(a))/len(a)}
r={'dev':eval_set(dev,'dev'),'val':eval_set(val,'val')}
json.dump(r,open('/tmp/eval_dedupe_ndcg.json','w'),ensure_ascii=False,indent=2)
