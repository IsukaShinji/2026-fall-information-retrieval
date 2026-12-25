#!/usr/bin/env python3
"""I4.2: fetch three demo answers and prepare highlight assertions."""
import hashlib, json, os, time
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = PROJECT/'rag/answer'
BASE = 'http://127.0.0.1:8767'
CASES = [
    ('dev-003', '中国人民大学高瓴人工智能学院2022年优秀大学生夏令营的申请条件是什么？', ['高瓴人工智能学院']),
    ('dev-004', '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？', ['劳动人事学院']),
    ('dev-006', '第二十六届中国专利奖北京地区申报材料的截止时间是什么时候？', ['中国专利奖']),
]

def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as fh:
        for b in iter(lambda: fh.read(1<<20), b''): h.update(b)
    return h.hexdigest()

def main():
    out={'meta':{'started_at':time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                 'server_sha256':sha256(PROJECT/'rag/current/server.py'),
                 'copy_server_sha256':sha256(ANSWER/'i4_ui/server.py'),
                 'index_sha256':sha256(Path.home()/'search3_work/full_index_v2/full_index_544615_simhash.sqlite'),
                 'port':8767},'cases':[]}
    for qid,q,nouns in CASES:
        started=time.perf_counter()
        with urlopen(f'{BASE}/ask?q={quote(q)}', timeout=240) as resp:
            body=json.loads(resp.read().decode('utf-8')); status=resp.status
        out['cases'].append({'qid':qid,'query':q,'http_status':status,
                             'elapsed_ms':round((time.perf_counter()-started)*1000,3),
                             'answer':body.get('answer',''), 'response_status':body.get('status'),
                             'citations':body.get('citations',[]),'expected_nouns':nouns})
    out['meta']['finished_at']=time.strftime('%Y-%m-%dT%H:%M:%S%z')
    tmp=ANSWER/'i4_2_highlight.json.tmp'
    tmp.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(tmp,ANSWER/'i4_2_highlight.json')
    print(json.dumps([{'qid':c['qid'],'status':c['response_status'],'answer':c['answer'][:100],
                       'citations':len(c['citations'])} for c in out['cases']],ensure_ascii=False))

if __name__=='__main__': main()
