#!/usr/bin/env python3
import argparse, csv, json, sqlite3, sys, re
from pathlib import Path
from openpyxl import Workbook
sys.path.insert(0,'~/search3_work/logs')
import query_full_index_v2 as qv
WORK=Path.home()/'search3_work'; HTML_DIR=WORK/'html'
ILLEGAL_XML=re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F]')
def clean_cell(s): return ILLEGAL_XML.sub('', s)
class RawCache:
    def __init__(self): self.cache={}
    def raw(self,sha1):
        if sha1 not in self.cache:
            p=HTML_DIR/sha1[:2]/f'{sha1}.html'
            raw=p.read_bytes(); self.cache[sha1]=qv.b2.decode_html(raw)
        return self.cache[sha1]
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--index',default=str(WORK/'full_index_v2'/'full_index_544615_simhash.sqlite'))
    ap.add_argument('--queries-json',required=True)
    ap.add_argument('--outdir',default=str(WORK/'deliverables'))
    ap.add_argument('--simhash-threshold',type=int,default=10)
    ap.add_argument('--jaccard-threshold',type=float,default=0.8)
    ap.add_argument('--alpha',type=float,default=0.2)
    ap.add_argument('--b-title-weight',type=float,default=3.0)
    ap.add_argument('--limit',type=int,default=0)
    ap.add_argument('--content-chars',type=int,default=32000)
    args=ap.parse_args()
    outdir=Path(args.outdir); outdir.mkdir(parents=True,exist_ok=True)
    data=json.loads(Path(args.queries_json).read_text(encoding='utf-8'))
    queries=[x['query'] for u in data for x in u['queries']]
    if args.limit: queries=queries[:args.limit]
    con=sqlite3.connect(f'file:{args.index}?mode=ro',uri=True)
    tc=qv.TextCache(); rc=RawCache(); stats={'queries':len(queries),'rows':0,'short_rows':0,'max_content':0,'empty_content':0}
    wbs={}; ws={}
    for run in ('A','B'):
        wb=Workbook(write_only=True); w=wb.create_sheet('Sheet1')
        w.append(['id','query','rank','URL','content'])
        wbs[run]=wb; ws[run]=w
    rowids={'A':0,'B':0}
    short_queries=[]
    for qi,q in enumerate(queries,1):
        _,_,expr,sem,hits=qv.build_query(con,q)
        ra=qv.with_final(qv.search(con,expr,100,1.0,1.0),0.0)
        da,sa,_=qv.dedupe(ra,args.simhash_threshold,args.jaccard_threshold,tc)
        da=qv.clean_top(da,tc,args.jaccard_threshold,10)
        if len(da)<10 and sem!='OR':
            _,_,expr2,_,_=qv.build_or_query(con,q)
            ra2=qv.with_final(qv.search(con,expr2,100,1.0,1.0),0.0)
            da2,sa2,_=qv.dedupe(ra2,args.simhash_threshold,args.jaccard_threshold,tc)
            da2=qv.clean_top(da2,tc,args.jaccard_threshold,10)
            if len(da2)>len(da): expr,da,sa=expr2,da2,sa2; sem='OR'
        rb=qv.with_final(qv.search(con,expr,100,args.b_title_weight,1.0),args.alpha)
        db,sb,_=qv.dedupe(rb,args.simhash_threshold,args.jaccard_threshold,tc)
        db=qv.clean_top(db,tc,args.jaccard_threshold,10)
        if len(db)<10 and sem!='OR':
            _,_,expr2,_,_=qv.build_or_query(con,q)
            rb2=qv.with_final(qv.search(con,expr2,100,args.b_title_weight,1.0),args.alpha)
            db2,sb2,_=qv.dedupe(rb2,args.simhash_threshold,args.jaccard_threshold,tc)
            db2=qv.clean_top(db2,tc,args.jaccard_threshold,10)
            if len(db2)>len(db): expr,db,sb=expr2,db2,sb2
        if len(da[:10])<10 or len(db[:10])<10: short_queries.append((q,len(da[:10]),len(db[:10])))
        for run,top in (('A',da[:10]),('B',db[:10])):
            for rank,r in enumerate(top,1):
                sha1,url=r[0],r[1]; html=rc.raw(sha1)
                content=clean_cell(html)[:args.content_chars]
                rowids[run]+=1
                ws[run].append([rowids[run],q,rank,url,content])
                stats['rows']+=1; stats['max_content']=max(stats['max_content'],len(content))
                if len(content)<args.content_chars: stats['short_rows']+=1
                if not content: stats['empty_content']+=1
    for run in ('A','B'):
        p=outdir/f'run_{run}.xlsx'; wbs[run].save(p)
        print(run,p)
    summary={'index':args.index,'queries':len(queries),'rows':stats['rows'],'short_rows':stats['short_rows'],
             'max_content_chars':stats['max_content'],'empty_content':stats['empty_content'],
             'b_title_weight':args.b_title_weight,'alpha':args.alpha,'simhash_threshold':args.simhash_threshold,
             'jaccard_threshold':args.jaccard_threshold,'outdir':str(outdir),'short_queries':short_queries}
    (outdir/'export_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__': main()
