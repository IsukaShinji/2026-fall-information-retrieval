#!/usr/bin/env python3
import argparse,csv,json,re,sys
from pathlib import Path
from openpyxl import load_workbook
sys.path.insert(0,'~/search3_work/logs')
import query_full_index_v2 as qv
import run_pilot_1000 as pilot
ILLEGAL=re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F]')
def clean(s): return ILLEGAL.sub('',s)
def shingles(s,n=8):
    s=re.sub(r'\s+','',s); return {s[i:i+n] for i in range(max(1,len(s)-n+1))}
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--dir',default='~/search3_work/deliverables'); ap.add_argument('--manifest',default='~/search3_work/manifest_full_544615.csv'); ap.add_argument('--queries-json',required=True); args=ap.parse_args()
    qs=[x['query'] for u in json.loads(Path(args.queries_json).read_text(encoding='utf-8')) for x in u['queries']]
    url2sha={}
    with open(args.manifest,encoding='utf-8',newline='') as f:
        for r in csv.DictReader(f): url2sha[r['ta_url']]=r['sha1']
    report={'queries':len(qs),'runs':{},'errors':[]}
    for run in ('A','B'):
        p=Path(args.dir)/f'run_{run}.xlsx'; wb=load_workbook(p,read_only=True,data_only=True); ws=wb.worksheets[0]
        rows=list(ws.iter_rows(values_only=True)); hdr=rows[0]; data=rows[1:]; wb.close()
        rr={'file':str(p),'rows':len(data),'header':list(hdr),'id_ok':False,'rank_ok':False,'urls_ok':0,'urls_missing':0,'empty_content':0,'over_max':0,'content_prefix_mismatch':0,'same_sha1_dups':0,'near_dup_pairs':0,'query_count':0}
        if list(hdr)!=['id','query','rank','URL','content']: report['errors'].append(f'{run}: header')
        rr['id_ok']= [r[0] for r in data]==list(range(1,len(data)+1))
        # group by query, preserve order
        groups=[]; cur=None
        for r in data:
            if cur is None or r[1]!=cur[0]: cur=[r[1],[]]; groups.append(cur)
            cur[1].append(r)
        rr['query_count']=len(groups)
        rr['rank_ok']=all([x[2] for x in g[1]]==list(range(1,len(g[1])+1)) for g in groups)
        for q,g in groups:
            shas=[]
            texts=[]
            for r in g:
                _,qq,rank,url,content=r
                sha=url2sha.get(url); rr['urls_ok' if sha else 'urls_missing']+=1
                if sha: shas.append(sha)
                if not content: rr['empty_content']+=1
                if len(content or '')>32000: rr['over_max']+=1
                if sha:
                    path=qv.HTML_DIR/sha[:2]/f'{sha}.html'; raw=path.read_bytes(); html=qv.b2.decode_html(raw)
                    if content!=clean(html)[:32000]: rr['content_prefix_mismatch']+=1
                    p2=pilot.TreeBuilder(); p2.feed(html); p2.close(); texts.append(re.sub(r'\s+',' ',pilot.extract_text(p2.root)).strip())
                else: texts.append('')
            rr['same_sha1_dups']+=len(shas)-len(set(shas))
            for i in range(len(texts)):
                A=shingles(texts[i]) if texts[i] else set()
                for j in range(i+1,len(texts)):
                    B=shingles(texts[j]) if texts[j] else set()
                    if A and B and len(A&B)/max(1,len(A|B))>=0.8: rr['near_dup_pairs']+=1
        report['runs'][run]=rr
        print(run,rr)
    Path(args.dir,'verify_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__': main()
