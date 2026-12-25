#!/usr/bin/env python3
"""D0 acceptance test against a running server."""
import argparse, csv, json, os, statistics, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HOME = Path.home(); WORK = HOME/'search3_work'; APP = WORK/'rag/app'
DEV = WORK/'rag/eval/queries_dev.jsonl'; MANIFEST = WORK/'manifest_full_544615.csv'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def get(base, path):
    t0 = time.perf_counter()
    try:
        with OPENER.open(base + path, timeout=20) as r:
            body, status = r.read(), r.status
    except urllib.error.HTTPError as e:
        body, status = e.read(), e.code
    ms = (time.perf_counter()-t0)*1000
    try: obj = json.loads(body)
    except Exception: obj = None
    return status, obj, ms

def pct(v, p):
    v = sorted(v); k = (len(v)-1)*p/100.0
    f = int(k); c = min(f+1, len(v)-1)
    return v[f] + (v[c]-v[f])*(k-f)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://127.0.0.1:8765')
    ap.add_argument('--bad-port', type=int, default=8766)
    ap.add_argument('--repeats', type=int, default=3)
    ap.add_argument('--out', default=str(APP/'d0_test_result.json'))
    args = ap.parse_args()

    rows = [json.loads(l) for l in open(DEV, encoding='utf-8')]
    ans = [r for r in rows if r['answerable']][:8]
    ref = [r for r in rows if not r['answerable']]
    qs = ans + [ref[0], ref[-1]]

    urls = set()
    with open(MANIFEST, encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            for k in ('ta_url', 'canon'):
                u = (r.get(k) or '').strip()
                if u: urls.add(u)

    health_status, health, _ = get(args.base, '/health')
    for q in qs:
        get(args.base, '/search?' + urllib.parse.urlencode({'q': q['query'], 'top': 10}))

    client_ms, server_ms, per = [], [], []
    all10 = ranks_ok = url_ok = score_ok = True
    for _ in range(args.repeats):
        for q in qs:
            path = '/search?' + urllib.parse.urlencode({'q': q['query'], 'top': 10})
            st, obj, ms = get(args.base, path)
            client_ms.append(ms)
            if st != 200 or not obj or 'results' not in obj:
                all10 = False; per.append({'qid': q['qid'], 'status': st, 'n': 0}); continue
            res = obj['results']; server_ms.append(float(obj.get('took_ms', 0)))
            if len(res) != 10: all10 = False
            if [r['rank'] for r in res] != list(range(1, 11)): ranks_ok = False
            if any((r.get('url') or '') not in urls for r in res): url_ok = False
            if any(res[i]['score'] < res[i+1]['score']-1e-9 for i in range(len(res)-1)): score_ok = False
            per.append({'qid': q['qid'], 'answerable': q['answerable'], 'status': st,
                        'n': len(res), 'took_ms': round(ms, 3), 'top1': res[0]['url'] if res else None})

    st_def, obj_def, _ = get(args.base, '/search?' + urllib.parse.urlencode({'q': qs[0]['query']}))
    default_top_ok = (st_def == 200 and obj_def is not None and obj_def.get('top') == 10
                      and len(obj_def.get('results', [])) == 10)

    err = {}
    for name, path in [('empty_q', '/search?q='), ('blank_q', '/search?q=%20'),
                       ('long_q', '/search?q=' + 'a'*513),
                       ('top0', '/search?q=test&top=0'), ('top100', '/search?q=test&top=100'),
                       ('topabc', '/search?q=test&top=abc'), ('unknown', '/nope')]:
        st, obj, _ = get(args.base, path)
        err[name] = {'status': st, 'code': (obj or {}).get('error', {}).get('code')}

    badp = subprocess.Popen([sys.executable, str(APP/'server.py'), '--port', str(args.bad_port),
                             '--index', str(WORK/'missing_index.sqlite')],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    bad_status = None
    for _ in range(50):
        try:
            bad_status, _, _ = get(f'http://127.0.0.1:{args.bad_port}', '/health'); break
        except Exception:
            time.sleep(0.1)
    try:
        badp.terminate(); badp.wait(timeout=5)
    except Exception:
        badp.kill()
    bad_ok = bad_status == 503

    checks = {
        'health_200': health_status == 200,
        'doc_count_544615': bool(health) and health.get('doc_count') == 544615,
        'all_10_results': all10, 'ranks_1_10': ranks_ok,
        'urls_in_manifest': url_ok, 'scores_desc': score_ok,
        'default_top_10': default_top_ok,
        'empty_q_400': err['empty_q']['status'] == 400,
        'long_q_400': err['long_q']['status'] == 400,
        'blank_q_400': err['blank_q']['status'] == 400,
        'top0_400': err['top0']['status'] == 400,
        'top100_400': err['top100']['status'] == 400,
        'topabc_400': err['topabc']['status'] == 400,
        'unknown_404': err['unknown']['status'] == 404,
        'bad_index_503': bad_ok,
    }
    out = {'base': args.base, 'health': {'status': health_status, 'body': health},
           'queries': [q['qid'] for q in qs], 'requests': len(client_ms),
           'client_ms': {'p50': round(pct(client_ms, 50), 3), 'p95': round(pct(client_ms, 95), 3),
                         'max': round(max(client_ms), 3)},
           'server_ms': {'p50': round(pct(server_ms, 50), 3), 'p95': round(pct(server_ms, 95), 3),
                         'max': round(max(server_ms), 3)},
           'errors': err, 'bad_index_status': bad_status, 'checks': checks,
           'pass': all(checks.values()), 'per_query': per}
    tmp = Path(args.out + '.tmp'); tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, Path(args.out))
    print(json.dumps({'pass': out['pass'], 'health': health_status,
                      'doc_count': (health or {}).get('doc_count'),
                      'requests': len(client_ms), 'client_p50': out['client_ms']['p50'],
                      'client_p95': out['client_ms']['p95'], 'bad_index': bad_status,
                      'checks': checks}, ensure_ascii=False))
    sys.exit(0 if out['pass'] else 1)

if __name__ == '__main__':
    main()
