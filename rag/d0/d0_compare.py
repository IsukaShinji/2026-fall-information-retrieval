#!/usr/bin/env python3
"""Capture a D0 top-10 baseline or compare a running server against it."""
import argparse, json, os, urllib.parse, urllib.request
from pathlib import Path

HOME=Path.home(); WORK=HOME/'search3_work'; APP=WORK/'rag/app'
DEV=WORK/'rag/eval/queries_dev.jsonl'
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))

def queries():
    rows=[json.loads(l) for l in open(DEV,encoding='utf-8')]
    ans=[r for r in rows if r['answerable']][:8]
    ref=[r for r in rows if not r['answerable']]
    return ans+[ref[0],ref[-1]]

def get(base, q):
    url=base+'/search?'+urllib.parse.urlencode({'q':q,'top':10})
    with OPENER.open(url,timeout=30) as r:
        return json.loads(r.read())

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--mode',choices=['capture','compare'],required=True)
    ap.add_argument('--base',default='http://127.0.0.1:8765')
    ap.add_argument('--out',default=str(APP/'d0_baseline_top10.json'))
    args=ap.parse_args()
    if args.mode=='capture':
        out={}
        for q in queries():
            d=get(args.base,q['query'])
            out[q['qid']]={'query':q['query'],'results':[
                {'rank':r['rank'],'url':r['url'],'sha1':r['sha1'],'score':r['score'],
                 'snippet_len':len(r['snippet']),'snippet':r['snippet']} for r in d['results']]}
        tmp=Path(args.out+'.tmp'); tmp.write_text(json.dumps(out,ensure_ascii=False,indent=1),encoding='utf-8'); os.replace(tmp,Path(args.out))
        print('captured',len(out),'queries ->',args.out); return
    base=json.load(open(APP/'d0_baseline_top10.json',encoding='utf-8'))
    rows=[]; same=0; diff=[]
    for qid,b in base.items():
        d=get(args.base,b['query'])
        cur=[{'rank':r['rank'],'url':r['url'],'sha1':r['sha1'],'score':r['score'],
              'snippet_len':len(r['snippet']),'snippet':r['snippet']} for r in d['results']]
        ok=(len(cur)==len(b['results']) and all(
            c['rank']==o['rank'] and c['url']==o['url'] and c['sha1']==o['sha1']
            and abs(c['score']-o['score'])<1e-6 for c,o in zip(cur,b['results'])))
        if ok: same+=1
        else: diff.append(qid)
        rows.append({'qid':qid,'same_url_rank_score':ok,
                     'old_snippet_nonempty':sum(1 for x in b['results'] if x['snippet']),
                     'new_snippet_nonempty':sum(1 for x in cur if x['snippet']),
                     'old_snippet_len_sum':sum(x['snippet_len'] for x in b['results']),
                     'new_snippet_len_sum':sum(x['snippet_len'] for x in cur)})
    out={'queries':len(base),'same_url_rank_score':same,'diff_qids':diff,
         'all_same':same==len(base),'per_query':rows,
         'snippet_nonempty':all(r['new_snippet_nonempty']==10 for r in rows)}
    Path(APP/'d0_1_compare.json').write_text(json.dumps(out,ensure_ascii=False,indent=1),encoding='utf-8')
    print(json.dumps(out,ensure_ascii=False))

if __name__=='__main__': main()
