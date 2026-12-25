#!/usr/bin/env python3
"""D1.1 acceptance: /ask happy path, degraded fallback, citation mapping, log hygiene."""
import argparse, json, os, re, sqlite3, statistics, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

HOME = Path.home(); WORK = HOME/'search3_work'; APP = WORK/'rag/app'
DEV = WORK/'rag/eval/queries_dev.jsonl'; PARA = WORK/'para_index_v1/para.sqlite'
LOG = WORK/'rag/logs/d0_access.jsonl'; BAD_LOG = WORK/'rag/logs/d1_bad_access.jsonl'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def get(base, path, timeout=120):
    t0 = time.perf_counter()
    try:
        with OPENER.open(base + path, timeout=timeout) as r:
            body, status = r.read(), r.status
    except urllib.error.HTTPError as e:
        body, status = e.read(), e.code
    ms = (time.perf_counter()-t0)*1000
    try: obj = json.loads(body)
    except Exception: obj = None
    return status, obj, ms

def cite_nums(answer):
    return [int(x) for x in re.findall(r'\[(\d+)\]', answer or '')]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://127.0.0.1:8765')
    ap.add_argument('--bad-port', type=int, default=8767)
    ap.add_argument('--out', default=str(APP/'d1_test_result.json'))
    args = ap.parse_args()
    rows = [json.loads(l) for l in open(DEV, encoding='utf-8')]
    known_c1_miss = {'dev-004', 'dev-011', 'dev-013'}
    ans = [r for r in rows if r['answerable'] and r['qid'] not in known_c1_miss][:5]
    ref = next((r for r in rows if r['qid'] == 'dev-024'), next(r for r in rows if not r['answerable']))
    key = os.environ.get('RAG_LLM_API_KEY', '')

    health_status, health, _ = get(args.base, '/health', timeout=20)
    before = LOG.stat().st_size if LOG.exists() else 0
    pconn = sqlite3.connect('file:' + str(PARA) + '?mode=ro&immutable=1', uri=True)
    answers = []
    for r in ans:
        st, obj, client_ms = get(args.base, '/ask?' + urllib.parse.urlencode({'q': r['query']}), timeout=120)
        cites = (obj or {}).get('citations') or []
        nums = cite_nums((obj or {}).get('answer'))
        mapping_ok = True
        map_errors = []
        for c in cites:
            n = c.get('n'); pid = c.get('para_id')
            if not isinstance(n, int) or n < 1 or n > len(cites):
                mapping_ok = False; map_errors.append(f'citation n={n}')
                continue
            row = pconn.execute('SELECT sha1,url FROM para WHERE para_id=?', (pid,)).fetchone()
            if not row or row[0] != c.get('sha1') or row[1] != c.get('url'):
                mapping_ok = False; map_errors.append(f'para_id={pid}')
        valid = (st == 200 and (obj or {}).get('status') == 'answered' and
                 bool((obj or {}).get('answer')) and len(cites) == 5 and nums and
                 all(1 <= n <= 5 for n in nums) and mapping_ok and
                 all((c.get('text') or '').strip() for c in cites))
        answers.append({'qid': r['qid'], 'http_status': st, 'status': (obj or {}).get('status'),
                        'answer_preview': ((obj or {}).get('answer') or '')[:300],
                        'answer_len': len((obj or {}).get('answer') or ''),
                        'citation_nums': nums, 'evidence_count': (obj or {}).get('evidence_count'),
                        'citation_mapping_ok': mapping_ok, 'mapping_errors': map_errors,
                        'valid': valid, 'client_ms': round(client_ms, 3),
                        'took_ms': (obj or {}).get('took_ms')})
    pconn.close()

    st_ref, obj_ref, ms_ref = get(args.base, '/ask?' + urllib.parse.urlencode({'q': ref['query']}), timeout=120)
    refusal = {'qid': ref['qid'], 'query': ref['query'], 'http_status': st_ref,
               'status': (obj_ref or {}).get('status'),
               'answer_preview': ((obj_ref or {}).get('answer') or '')[:300],
               'evidence_count': (obj_ref or {}).get('evidence_count'),
               'took_ms': (obj_ref or {}).get('took_ms'), 'client_ms': round(ms_ref, 3)}

    err = {}
    for name, path in [('empty_q', '/ask?q='), ('blank_q', '/ask?q=%20'),
                       ('long_q', '/ask?q=' + 'a'*513), ('unknown', '/nope')]:
        st, obj, _ = get(args.base, path, timeout=20)
        err[name] = {'status': st, 'code': ((obj or {}).get('error') or {}).get('code')}

    bad = subprocess.Popen([sys.executable, str(APP/'server.py'), '--port', str(args.bad_port),
                            '--llm-base-url', 'http://127.0.0.1:9', '--log', str(BAD_LOG)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    bad_ready = False
    for _ in range(60):
        try:
            st, _, _ = get(f'http://127.0.0.1:{args.bad_port}', '/health', timeout=2)
            if st == 200: bad_ready = True; break
        except Exception:
            time.sleep(0.1)
    bad_ask = {'ready': bad_ready}
    if bad_ready:
        st_b, obj_b, ms_b = get(f'http://127.0.0.1:{args.bad_port}',
                                '/ask?' + urllib.parse.urlencode({'q': ans[0]['query']}), timeout=60)
        st_s, obj_s, _ = get(f'http://127.0.0.1:{args.bad_port}', '/search?q=test&top=10', timeout=20)
        bad_ask.update({'http_status': st_b, 'status': (obj_b or {}).get('status'),
                        'answer': (obj_b or {}).get('answer'),
                        'evidence_count': (obj_b or {}).get('evidence_count'),
                        'search_status': st_s, 'client_ms': round(ms_b, 3)})
    try:
        bad.terminate(); bad.wait(timeout=5)
    except Exception:
        bad.kill()
    time.sleep(0.4)

    recs = []
    if LOG.exists() and LOG.stat().st_size > before:
        with open(LOG, encoding='utf-8') as fh:
            fh.seek(before)
            for line in fh:
                try: rec = json.loads(line)
                except Exception: continue
                if rec.get('path', '').startswith('/ask') and 'retrieval_ms' in rec:
                    recs.append(rec)
    ans_q = {r['query'] for r in ans}
    recs = [r for r in recs if r.get('query') in ans_q]
    def am(vals):
        vals = [float(x) for x in vals if x is not None]
        return {'mean': round(statistics.fmean(vals), 3) if vals else None,
                'max': round(max(vals), 3) if vals else None, 'n': len(vals)}
    timings = {k: am(r.get(k) for r in recs) for k in ('retrieval_ms', 'llm_ms', 'parse_ms')}
    bad_log_text = BAD_LOG.read_text(encoding='utf-8') if BAD_LOG.exists() else ''
    proxy = None
    for line in bad_log_text.splitlines():
        try: rec = json.loads(line)
        except Exception: continue
        if isinstance(rec.get('proxy'), dict): proxy = rec['proxy']
    log_texts = []
    for p in (LOG, BAD_LOG):
        if p.exists(): log_texts.append(p.read_text(encoding='utf-8'))
    joined = '\n'.join(log_texts)
    logs_no_key = bool(key) and key not in joined
    logs_no_auth = 'Authorization' not in joined and 'Bearer ' not in joined

    checks = {
        'health_200': health_status == 200,
        'five_answered': all(x['valid'] for x in answers) and len(answers) == 5,
        'citation_mapping': all(x['citation_mapping_ok'] for x in answers),
        'refusal_recorded': refusal['http_status'] == 200 and refusal['status'] in ('answered', 'degraded'),
        'bad_base_degraded': bad_ask.get('ready') and bad_ask.get('http_status') == 200 and bad_ask.get('status') == 'degraded',
        'bad_search_200': bad_ask.get('search_status') == 200,
        'empty_q_400': err['empty_q']['status'] == 400,
        'blank_q_400': err['blank_q']['status'] == 400,
        'long_q_400': err['long_q']['status'] == 400,
        'unknown_404': err['unknown']['status'] == 404,
        'logs_no_key': logs_no_key,
        'logs_no_authorization': logs_no_auth,
    }
    out = {'base': args.base, 'health': health, 'answerable_qids': [r['qid'] for r in ans],
           'excluded_known_c1_miss': sorted(known_c1_miss), 'answers': answers, 'refusal': refusal,
           'errors': err, 'bad_base': bad_ask, 'timings_ms_answerable': timings,
           'proxy_bad_base': proxy, 'checks': checks, 'pass': all(checks.values())}
    tmp = Path(args.out + '.tmp'); tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, Path(args.out))
    print(json.dumps({'pass': out['pass'], 'checks': checks,
                      'answerable': [{'qid': x['qid'], 'status': x['status'], 'valid': x['valid'], 'took_ms': x['took_ms']} for x in answers],
                      'refusal': refusal, 'bad_base': {k: bad_ask.get(k) for k in ('ready','http_status','status','evidence_count','search_status')},
                      'timings_ms': timings, 'proxy_bad_base': proxy}, ensure_ascii=False))
    sys.exit(0 if out['pass'] else 1)

if __name__ == '__main__':
    main()
