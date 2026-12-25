import csv, json, math, sqlite3, sys, collections, openpyxl
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
sys.path.insert(0,'/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
sys.path.insert(0,'~/search3_work/logs')
from crawler import urlnorm
import jieba
jieba.setLogLevel(60)
BASE=Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/search3/work3')
GAP='~/search3_work/gap_classification.csv'
INDEX='~/search3_work/full_index_v2/full_index_544615_simhash.sqlite'
DOMAIN_STOP={'中国人民大学','人大'}
MAX_OR_HITS=200000
# variant map
var={}; meta={}
with open(GAP,encoding='utf-8',newline='') as f:
    for r in csv.DictReader(f):
        c=r['canon']; meta[c]=(r['class'],r.get('sha1') or '')
for c in meta:
    try: p=urlsplit(c)
    except ValueError: continue
    if p.scheme not in ('http','https'): continue
    vs=[c]
    other='https' if p.scheme=='http' else 'http'
    vs.append(urlunsplit((other,p.netloc,p.path,p.query,'')))
    if p.path.endswith('/') and len(p.path)>1: vs.append(urlunsplit((p.scheme,p.netloc,p.path[:-1],p.query,'')))
    else: vs.append(urlunsplit((p.scheme,p.netloc,p.path+'/',p.query,'')))
    for v in vs: var.setdefault(v,c)
def load_qrels(name):
    wb=openpyxl.load_workbook(BASE/name,read_only=True,data_only=True); ws=wb.worksheets[0]
    rows=list(ws.iter_rows(values_only=True)); h=rows[0]; qi=h.index('query'); ui=h.index('url'); ri=h.index('rel')
    q=collections.defaultdict(dict)
    for r in rows[1:]:
        qq=str(r[qi]); u=str(r[ui]) if r[ui] else ''; rel=int(r[ri])
        if rel<=0: continue
        c=urlnorm.normalize(u); base=var.get(c)
        if not base: continue
        cls,sha=meta[base]
        if cls=='A' and sha: q[qq][sha]=max(q[qq].get(sha,0),rel)
    wb.close(); return q
dev={}
for part in (load_qrels('2022秋标注.xlsx'), load_qrels('2024秋标注.xlsx')):
    for q,d in part.items():
        cur=dev.setdefault(q,{})
        for sha,rel in d.items(): cur[sha]=max(cur.get(sha,0),rel)
val=load_qrels('2025秋标注.xlsx')
print('dev queries',len(dev),'pairs',sum(len(d) for d in dev.values()),'val',len(val),'pairs',sum(len(d) for d in val.values()))
con=sqlite3.connect(f'file:{INDEX}?mode=ro',uri=True); cur=con.cursor()
def quote(t): return '"'+t.replace('"','""')+'"'
def tokenize(q): return [t.strip() for t in jieba.cut(q) if t.strip()]
def count(expr): return cur.execute('select count(*) from fts where fts match ?',(expr,)).fetchone()[0]
def build(q):
    toks=tokenize(q); used=[t for t in toks if t not in DOMAIN_STOP] or toks
    expr=' '.join(quote(t) for t in used); n=count(expr)
    if n>=10: return expr
    ts=list(used); expr=' OR '.join(quote(t) for t in ts); n=count(expr)
    while n>MAX_OR_HITS and len(ts)>2:
        dfs=[(count(quote(t)),t) for t in ts]; _,drop=max(dfs); ts.remove(drop)
        expr=' OR '.join(quote(t) for t in ts); n=count(expr)
    return expr
def search(expr,limit,tw,bw=1.0):
    return cur.execute('''select d.sha1,d.pagerank,bm25(fts,?,?) as s from fts join doc d on d.doc_id=fts.rowid where fts match ? and d.body_len>=50 order by s limit ?''',(tw,bw,expr,limit)).fetchall()
def rerank(rows,a):
    if not rows: return []
    prs=[max(float(r[1] or 0),0) for r in rows]; lp=[math.log1p(x) for x in prs]; mx=max(lp) if lp else 0
    out=[]
    for r,pr,x in zip(rows,prs,lp):
        out.append((r[0],r[1],r[2],r[2]-(a*(x/mx if mx else 0))))
    return sorted(out,key=lambda z:z[3])
def ndcg(rows,qr,k=10):
    if not qr: return None
    gains={s:(2**v-1) for s,v in qr.items()}
    dcg=0
    for i,(sha,*_) in enumerate(rows[:k],1):
        dcg += gains.get(sha,0)/math.log2(i+1)
    ideal=sorted(gains.values(),reverse=True)[:k]
    idcg=sum(g/math.log2(i+1) for i,g in enumerate(ideal,1))
    return dcg/idcg if idcg else None
# prebuild query expressions
cache={}
def evalset(qrels,label):
    expr_cache={q:build(q) for q in qrels}
    print(label,'built',len(expr_cache))
    out=[]
    for tw in (1,3,5):
        for a in (0,0.1,0.2):
            vals=[]; n0=0
            for q,qr in qrels.items():
                rows=search(expr_cache[q],100,tw,1.0)
                rows=rerank(rows,a)[:10]
                v=ndcg(rows,qr)
                if v is None: n0+=1
                else: vals.append(v)
            out.append({'title_weight':tw,'alpha':a,'nq':len(vals),'ndcg10':sum(vals)/len(vals) if vals else 0,'zero_q':n0})
            print(label,tw,a,round(out[-1]['ndcg10'],5),len(vals))
    return out
res={'dev':evalset(dev,'dev'),'val':evalset(val,'val')}
# A vs best B
D={ (r['title_weight'],r['alpha']):r for r in res['dev']}
V={ (r['title_weight'],r['alpha']):r for r in res['val']}
best=max([r for r in res['dev'] if not (r['title_weight']==1 and r['alpha']==0)],key=lambda r:r['ndcg10'])
print('BEST_DEV',best)
print('A',D[(1,0)])
print('BEST_VAL',V[(best['title_weight'],best['alpha'])],'A_VAL',V[(1,0)])
json.dump({'dev':res['dev'],'val':res['val'],'best_dev':best,'a_dev':D[(1,0)],'a_val':V[(1,0)],'best_val':V[(best['title_weight'],best['alpha'])]},open('/tmp/grid_b_v2_result.json','w'),ensure_ascii=False,indent=2)
