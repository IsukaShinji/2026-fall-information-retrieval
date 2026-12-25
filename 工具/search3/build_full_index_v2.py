#!/usr/bin/env python3
import argparse, csv, json, os, re, sqlite3, sys, time, hashlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import jieba
jieba.setLogLevel(60)
HOME=Path.home(); WORK=HOME/'search3_work'; HTML_DIR=WORK/'html'; MANIFEST=WORK/'manifest_full_544615.csv'
os.environ['HTML_ROOT']=str(HTML_DIR)
sys.path.insert(0,str(WORK/'logs'))
import run_pilot_1000 as pilot
BATCH=200
SIMHASH_TOPK=128
QUERIES=[]

def log(msg, log_path):
    line=f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line,flush=True)
    with Path(log_path).open('a',encoding='utf-8') as fh: fh.write(line+'\n')

def decode_html(raw):
    match=re.search(rb'<meta[^>]+charset\s*=\s*["\']?\s*([A-Za-z0-9._-]+)',raw[:8192],re.I)
    encs=[]
    if match:
        enc=match.group(1).decode('ascii',errors='ignore').lower()
        if enc in ('gb2312','gbk','gb-2312'): enc='gb18030'
        encs.append(enc)
    encs.extend(['utf-8','gb18030'])
    seen=set()
    for enc in encs:
        if not enc or enc in seen: continue
        seen.add(enc)
        try: return raw.decode(enc)
        except (LookupError,UnicodeDecodeError): pass
    return raw.decode('utf-8',errors='replace')

def extract_title(root):
    stack=[root]
    while stack:
        node=stack.pop()
        if isinstance(node,str): continue
        if getattr(node,'tag','').lower()=='title':
            parts=[]; sub=[node]
            while sub:
                item=sub.pop()
                if isinstance(item,str):
                    text=item.strip()
                    if text: parts.append(text)
                else: sub.extend(reversed(item.children))
            return ' '.join(parts)
        stack.extend(reversed(node.children))
    return ''

def simhash64(tokens, topk=SIMHASH_TOPK):
    if not tokens: return 0
    v=[0]*64
    for token,count in Counter(tokens).most_common(topk):
        h=int.from_bytes(hashlib.blake2b(token.encode('utf-8'),digest_size=8).digest(),'big')
        w=min(int(count),3)
        for i in range(64):
            v[i]+=w if (h>>i)&1 else -w
    out=0
    for i,x in enumerate(v):
        if x>=0: out|=1<<i
    return out if out < (1<<63) else out-(1<<64)

def init_worker():
    jieba.setLogLevel(60); jieba.initialize()

def process_batch(items):
    records=[]
    for doc_id,sha1,title_hint,rel_path in items:
        try:
            path=HTML_DIR/rel_path.split('crawler/data/html/',1)[-1]
            raw=path.read_bytes(); html=decode_html(raw)
            parser=pilot.TreeBuilder(); parser.feed(html); parser.close()
            title=extract_title(parser.root).strip() or (title_hint or '').strip()
            text=pilot.extract_text(parser.root).replace('\x00',' ')
            title=title.replace('\x00',' ')[:2000]
            title_tokens=' '.join(t.strip() for t in jieba.cut(title) if t.strip())
            body_list=[t.strip() for t in jieba.cut(text) if t.strip()]
            body_tokens=' '.join(body_list)
            body_len=len(text.encode('utf-8'))
            sh=simhash64(body_list)
            records.append((doc_id,sha1,title,title_tokens,body_tokens,sh,body_len,len(raw),body_len,len(body_list),None))
        except Exception as exc:
            records.append((doc_id,sha1,(title_hint or '').strip(),'','',0,0,0,0,0,f'{type(exc).__name__}: {exc}'))
    return records

def batch_rows(rows,size):
    for start in range(0,len(rows),size): yield rows[start:start+size]

def load_rows(limit):
    rows=[]
    with MANIFEST.open(encoding='utf-8',newline='') as fh:
        for doc_id,row in enumerate(csv.DictReader(fh),1):
            if limit and doc_id>limit: break
            try: pr=float(row.get('pagerank') or 0)
            except ValueError: pr=0.0
            rows.append((doc_id,row['sha1'],row.get('title') or '',row['content_path'],row['ta_url'],pr))
    return rows

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--limit',type=int,default=0)
    ap.add_argument('--workers',type=int,default=8)
    ap.add_argument('--out',default=str(WORK/'full_index_v2'/'full_index_544615_simhash.sqlite'))
    ap.add_argument('--log',default=str(WORK/'logs'/'build_full_index_v2.log'))
    ap.add_argument('--result',default=str(WORK/'full_index_v2_result.json'))
    ap.add_argument('--summary',default=str(WORK/'full_index_v2_summary.md'))
    args=ap.parse_args()
    out_path=Path(args.out); out_path.parent.mkdir(parents=True,exist_ok=True)
    if out_path.exists(): raise SystemExit(f'refusing to overwrite {out_path}')
    Path(args.log).write_text('',encoding='utf-8')
    rows=load_rows(args.limit)
    if not rows: raise SystemExit('empty manifest')
    meta={doc_id:(url,pr) for doc_id,sha1,title,path,url,pr in rows}
    log(f'rows={len(rows)} workers={args.workers} out={out_path}',args.log)
    conn=sqlite3.connect(out_path)
    conn.execute('PRAGMA journal_mode=OFF'); conn.execute('PRAGMA synchronous=OFF')
    conn.execute('PRAGMA temp_store=MEMORY'); conn.execute('PRAGMA cache_size=-500000')
    conn.execute('CREATE TABLE doc(sha1 TEXT PRIMARY KEY, doc_id INTEGER NOT NULL UNIQUE, url TEXT NOT NULL, title TEXT NOT NULL, pagerank REAL NOT NULL, body_len INTEGER NOT NULL, simhash INTEGER NOT NULL)')
    conn.execute("CREATE VIRTUAL TABLE fts USING fts5(title, body, content='', tokenize='unicode61')")
    t0=time.perf_counter(); docs=0; errors=[]; title_empty=0; body_empty=0
    body_lt50=0; simhash_nonzero=0; text_bytes_total=0; tokens_total=0; html_bytes_total=0
    doc_batch=[]; fts_batch=[]
    items=[(doc_id,sha1,title,path) for doc_id,sha1,title,path,url,pr in rows]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=init_worker) as pool:
        for batch_no,records in enumerate(pool.map(process_batch,batch_rows(items,BATCH),chunksize=1),1):
            for doc_id,sha1,title,title_tokens,body_tokens,sh,body_len,html_bytes,text_bytes,token_count,err in records:
                url,pr=meta[doc_id]
                doc_batch.append((sha1,doc_id,url,title,pr,body_len,sh))
                fts_batch.append((doc_id,title_tokens,body_tokens))
                docs+=1; html_bytes_total+=html_bytes; text_bytes_total+=text_bytes; tokens_total+=token_count
                if not title: title_empty+=1
                if not body_tokens: body_empty+=1
                if body_len<50: body_lt50+=1
                if sh: simhash_nonzero+=1
                if err and len(errors)<20: errors.append(f'{sha1}\t{err}')
            if len(doc_batch)>=4000:
                conn.executemany('INSERT INTO doc(sha1,doc_id,url,title,pagerank,body_len,simhash) VALUES (?,?,?,?,?,?,?)',doc_batch)
                conn.executemany('INSERT INTO fts(rowid,title,body) VALUES (?,?,?)',fts_batch)
                conn.commit(); doc_batch.clear(); fts_batch.clear()
            if batch_no%10==0: log(f'indexed={docs}/{len(rows)} errors={len(errors)}',args.log)
    if doc_batch:
        conn.executemany('INSERT INTO doc(sha1,doc_id,url,title,pagerank,body_len,simhash) VALUES (?,?,?,?,?,?,?)',doc_batch)
        conn.executemany('INSERT INTO fts(rowid,title,body) VALUES (?,?,?)',fts_batch); conn.commit()
    build_s=time.perf_counter()-t0
    log(f'insert_done docs={docs} build_s={build_s:.2f}',args.log)
    conn.execute('VACUUM'); conn.commit()
    db_bytes=out_path.stat().st_size
    doc_count=conn.execute('SELECT count(*) FROM doc').fetchone()[0]
    fts_count=conn.execute('SELECT count(*) FROM fts').fetchone()[0]
    conn.close()
    result={'documents':doc_count,'fts_rows':fts_count,'errors':len(errors),'error_examples':errors,
            'title_empty':title_empty,'body_empty':body_empty,'body_lt50':body_lt50,
            'simhash_nonzero':simhash_nonzero,'simhash_topk':SIMHASH_TOPK,
            'html_bytes_total':html_bytes_total,'text_bytes_total':text_bytes_total,
            'tokens_total':tokens_total,'tokens_per_doc':tokens_total/docs if docs else 0,
            'build_s':build_s,'db_bytes':db_bytes,'workers':args.workers,'output':str(out_path)}
    Path(args.result).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# 全量索引 v2（SimHash + body_len）','',
           f'- documents: {doc_count:,}；fts_rows: {fts_count:,}',
           f'- errors: {len(errors)}；title_empty: {title_empty:,}；body_empty: {body_empty:,}；body_lt50: {body_lt50:,}',
           f'- simhash_nonzero: {simhash_nonzero:,}；topk: {SIMHASH_TOPK}',
           f'- HTML bytes: {html_bytes_total:,}；提取正文 UTF-8: {text_bytes_total:,}',
           f'- tokens: {tokens_total:,}；tokens/doc: {tokens_total/docs if docs else 0:.1f}',
           f'- build: {build_s:.1f}s；DB: {db_bytes/1024**3:.2f} GiB',
           f'- output: `{out_path}`']
    Path(args.summary).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    log(f'done result={args.result} summary={args.summary}',args.log)

if __name__=='__main__': main()
