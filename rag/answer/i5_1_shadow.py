#!/usr/bin/env python3
"""I5.1: compare baseline /ask against sentence-boundary truncation shadow."""
import hashlib, json, os, re, time
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen
from urllib.error import HTTPError

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = PROJECT/'rag/answer'
BASE = 'http://127.0.0.1:8765'
SHADOW = 'http://127.0.0.1:8768'
P2_QIDS = ['p2-002', 'p2-001', 'p2-003', 'p2-037', 'p2-079']


def sha256(path):
    h=hashlib.sha256()
    with open(path,'rb') as fh:
        for b in iter(lambda: fh.read(1<<20), b''): h.update(b)
    return h.hexdigest()


def ask(base, query, timeout=240):
    started=time.perf_counter()
    try:
        with urlopen(f'{base}/ask?q={quote(query)}', timeout=timeout) as resp:
            body=json.loads(resp.read().decode('utf-8'))
            return resp.status, body, round((time.perf_counter()-started)*1000,3), None
    except HTTPError as exc:
        raw=exc.read().decode('utf-8',errors='replace')
        try: body=json.loads(raw)
        except Exception: body={'raw':raw}
        return exc.code, body, round((time.perf_counter()-started)*1000,3), None
    except Exception as exc:
        return None, None, round((time.perf_counter()-started)*1000,3), f'{type(exc).__name__}: {exc}'


def support(body):
    v=(body or {}).get('verification') or {}
    return {'rate':v.get('citation_support_rate'), 'support_count':v.get('support_count'),
            'pair_count':v.get('judged_pair_count'), 'citation_count':v.get('citation_count')}


def tail_state(text):
    value=String= str(text or '')
    partial=''
    if len(value) == 500 and (not value or value[-1] not in '。！？；'):
        positions=[value.rfind(mark) for mark in '。！？；']
        cut=max(positions)
        partial=value[cut+1:] if cut >= 0 else value[-80:]
    meaningful=re.sub(r'[\W_]+', '', partial)
    return {'length':len(value), 'ends_sentence': bool(value and value[-1] in '。！？；'),
            'partial_tail':partial, 'meaningful_partial_tail':meaningful,
            'tail80':value[-80:]}


def main():
    started_at=time.strftime('%Y-%m-%dT%H:%M:%S%z')
    dev=json.load(open(ANSWER/'h62_dev.json',encoding='utf-8'))
    dev_rows=[{'qid':r['qid'],'query':r['query'],'source':'dev'} for r in dev['rows'] if r.get('answerable')]
    assert len(dev_rows)==18, len(dev_rows)
    p2rows={r['qid']:r for r in (json.loads(line) for line in open(ANSWER/'p2_evalset.jsonl',encoding='utf-8'))}
    cases=dev_rows+[{'qid':qid,'query':p2rows[qid]['query'],'source':'p2'} for qid in P2_QIDS]
    rows=[]
    for case in cases:
        b_status,b_body,b_ms,b_err=ask(BASE,case['query'])
        s_status,s_body,s_ms,s_err=ask(SHADOW,case['query'])
        b_cites=(b_body or {}).get('citations') or []
        s_cites=(s_body or {}).get('citations') or []
        by_n={c.get('n'):c for c in s_cites}
        cite_compare=[]
        for c in b_cites:
            other=by_n.get(c.get('n'))
            if not other: continue
            bt=tail_state(c.get('text'))
            st=tail_state(other.get('text'))
            cite_compare.append({'n':c.get('n'),'para_id':c.get('para_id'),
                'baseline':bt,'shadow':st,
                'shadow_contains_baseline_partial_tail': bool(
                    bt['partial_tail'] and
                    str(other.get('text') or '').endswith(bt['partial_tail']))})
        rows.append({
            'qid':case['qid'],'query':case['query'],'source':case['source'],
            'baseline':{'http_status':b_status,'elapsed_ms':b_ms,'error':b_err,
                        'status':(b_body or {}).get('status'),'reason':(b_body or {}).get('reason'),
                        'support':support(b_body),'judge_ms':(b_body or {}).get('judge_ms'),
                        'citations':b_cites},
            'shadow':{'http_status':s_status,'elapsed_ms':s_ms,'error':s_err,
                      'status':(s_body or {}).get('status'),'reason':(s_body or {}).get('reason'),
                      'support':support(s_body),'judge_ms':(s_body or {}).get('judge_ms'),
                      'citations':s_cites},
            'citation_compare':cite_compare,
            'answered_equal': (b_body or {}).get('status') == (s_body or {}).get('status'),
        })
    def agg(label):
        answered=sum(r[label]['status']=='answered' for r in rows)
        supp=sum((r[label]['support']['support_count'] or 0) for r in rows)
        pairs=sum((r[label]['support']['pair_count'] or 0) for r in rows)
        rates=[r[label]['support']['rate'] for r in rows if r[label]['support']['rate'] is not None]
        judges=[r[label]['judge_ms'] for r in rows if r[label]['judge_ms'] is not None]
        return {'answered':answered,'n':len(rows),'support_micro':supp/pairs if pairs else None,
                'support_macro':sum(rates)/len(rates) if rates else None,
                'judge_ms_sum':round(sum(judges),3),'judge_ms_mean':round(sum(judges)/len(judges),3) if judges else None,
                'errors':sum(1 for r in rows if r[label]['error'])}
    compare=[x for r in rows for x in r['citation_compare']]
    checked=[x for x in compare if x['baseline']['meaningful_partial_tail']]
    result={'meta':{'started_at':started_at,'finished_at':time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                    'server_sha256':sha256(PROJECT/'rag/current/server.py'),
                    'shadow_server_sha256':sha256(ANSWER/'i5_shadow/server.py'),
                    'index_sha256':sha256(Path.home()/'search3_work/full_index_v2/full_index_544615_simhash.sqlite'),
                    'evalset_sha256':sha256(ANSWER/'p2_evalset.jsonl'),
                    'ports':[8765,8768], 'selected_qids':[c['qid'] for c in cases]},
            'rows':rows,'aggregate':{'baseline':agg('baseline'),'shadow':agg('shadow')},
            'citation_check':{'pairs_compared':len(compare),'baseline_partial_tail_count':len(checked),
                'shadow_contains_partial_tail_count':sum(x['shadow_contains_baseline_partial_tail'] for x in checked),
                'removed_partial_tail_count':sum(not x['shadow_contains_baseline_partial_tail'] for x in checked),
                'shadow_ends_sentence_count':sum(x['shadow']['ends_sentence'] for x in checked),
                'examples':checked[:10]},
            'verdict':None}
    base_agg=result['aggregate']['baseline']; shadow_agg=result['aggregate']['shadow']
    gain=(shadow_agg['answered'] > base_agg['answered'] or
          (shadow_agg['support_micro'] or 0) > (base_agg['support_micro'] or 0))
    result['verdict']=('worth_merging' if gain else 'not_worth_merging')
    tmp=ANSWER/'i5_1_shadow.json.tmp'
    tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(tmp,ANSWER/'i5_1_shadow.json')
    print(json.dumps({'aggregate':result['aggregate'],'citation_check':{k:v for k,v in result['citation_check'].items() if k!='examples'},'verdict':result['verdict']},ensure_ascii=False))

if __name__=='__main__': main()
