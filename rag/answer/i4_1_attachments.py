#!/usr/bin/env python3
"""I4.1: verify local attachment extraction on a copied server, read-only to current."""
import hashlib, json, os, statistics, time
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen
from urllib.error import HTTPError, URLError

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = PROJECT/'rag/answer'
EVALSET = ANSWER/'p2_evalset.jsonl'
BASE = 'http://127.0.0.1:8765'
COPY = 'http://127.0.0.1:8767'
SAMPLES = [
    '7c56154c6288d8e4aac74e2683719a8ceb4f4ac9',
    'af20cc7d0eb50ecf2a7d465c89d4760c66f1e78a',
    '01ac9e54030043d3d56ab9ef8685b70383fa01d5',
]
QIDS = ['p2-001', 'p2-002', 'p2-003', 'p2-004', 'p2-037']


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def get_json(url, timeout=180):
    started = time.perf_counter()
    try:
        with urlopen(url, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw.decode('utf-8')), (time.perf_counter()-started)*1000, None
    except HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='replace')
        try:
            obj = json.loads(raw)
        except Exception:
            obj = {'raw': raw}
        return exc.code, obj, (time.perf_counter()-started)*1000, None
    except Exception as exc:
        return None, None, (time.perf_counter()-started)*1000, f'{type(exc).__name__}: {exc}'


def p95(values):
    vals = sorted(values)
    return vals[max(0, int(round(0.95*(len(vals)-1))))] if vals else None


def main():
    started_at = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    rows = [json.loads(line) for line in EVALSET.read_text(encoding='utf-8').splitlines() if line.strip()]
    by_qid = {row['qid']: row for row in rows}
    candidates = []
    for row in rows:
        for sha1 in row.get('gold_sha1') or []:
            if sha1 not in candidates:
                candidates.append(sha1)
    mapping_samples = []
    manifest = Path.home()/'search3_work/manifest_full_544615.csv'
    manifest_lines = manifest.read_text(encoding='utf-8', errors='replace').splitlines()
    header = manifest_lines[0].split(',')
    sha_col = header.index('sha1'); path_col = header.index('content_path')
    manifest_rows = {}
    for line in manifest_lines[1:]:
        if not line.startswith(SAMPLES[0][:2]) and not line.startswith(SAMPLES[1][:2]) and not line.startswith(SAMPLES[2][:2]):
            continue
        fields = line.split(',')
        if len(fields) > path_col and fields[sha_col] in SAMPLES:
            manifest_rows[fields[sha_col]] = fields[path_col]
    for sha1 in SAMPLES:
        local = Path.home()/f'search3_work/html/{sha1[:2]}/{sha1}.html'
        mapping_samples.append({'sha1': sha1, 'manifest_content_path': manifest_rows.get(sha1),
                                'local_path': str(local), 'exists': local.is_file()})

    cold_rows, errors = [], []
    chosen_yes, chosen_no = [], []
    for sha1 in candidates[:80]:
        status, body, elapsed, error = get_json(f'{COPY}/attachments?sha1={quote(sha1)}', 30)
        count = (body or {}).get('count') if isinstance(body, dict) else None
        item = {'sha1': sha1, 'http_status': status, 'count': count,
                'cold_ms': round(elapsed, 3), 'error': error,
                'attachments': (body or {}).get('attachments', []) if isinstance(body, dict) else []}
        cold_rows.append(item)
        if error or status != 200:
            errors.append(item)
        elif count and len(chosen_yes) < 5:
            chosen_yes.append(item)
        elif count == 0 and len(chosen_no) < 5:
            chosen_no.append(item)
        if len(chosen_yes) >= 5 and len(chosen_no) >= 5 and len(cold_rows) >= 12:
            break
    selected = chosen_yes + chosen_no
    hot_times = []
    hot_rows = []
    for repeat in range(5):
        for item in selected:
            status, body, elapsed, error = get_json(f'{COPY}/attachments?sha1={quote(item["sha1"])}', 30)
            hot_times.append(elapsed)
            hot_rows.append({'sha1': item['sha1'], 'repeat': repeat + 1,
                             'http_status': status, 'count': (body or {}).get('count') if isinstance(body, dict) else None,
                             'hot_ms': round(elapsed, 3), 'error': error})

    comparisons = []
    for qid in QIDS:
        row = by_qid[qid]
        q = quote(row['query'])
        search = {}
        for label, base in [('base', BASE), ('copy', COPY)]:
            status, body, elapsed, error = get_json(f'{base}/search?q={q}&top=10', 120)
            search[label] = {'http_status': status, 'elapsed_ms': round(elapsed, 3), 'error': error,
                             'sha1s': [x.get('sha1') for x in (body or {}).get('results', [])] if isinstance(body, dict) else []}
        ask = {}
        for label, base in [('base', BASE), ('copy', COPY)]:
            status, body, elapsed, error = get_json(f'{base}/ask?q={q}', 240)
            ask[label] = {'http_status': status, 'elapsed_ms': round(elapsed, 3), 'error': error,
                          'status': (body or {}).get('status') if isinstance(body, dict) else None,
                          'sha1s': [x.get('sha1') for x in (body or {}).get('citations', [])] if isinstance(body, dict) else []}
        comparisons.append({'qid': qid, 'query': row['query'], 'search': search, 'ask': ask,
                            'search_equal': search['base']['sha1s'] == search['copy']['sha1s'],
                            'ask_equal': ask['base']['sha1s'] == ask['copy']['sha1s']})

    cold_times = [x['cold_ms'] for x in cold_rows]
    result = {
        'meta': {
            'started_at': started_at, 'finished_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            'server_sha256': sha256(PROJECT/'rag/current/server.py'),
            'copy_server_sha256': sha256(PROJECT/'rag/answer/i4_ui/server.py'),
            'index_sha256': sha256(Path.home()/'search3_work/full_index_v2/full_index_544615_simhash.sqlite'),
            'evalset_sha256': sha256(EVALSET), 'ports': [8765, 8767],
            'mapping_samples': mapping_samples,
        },
        'scan': {'candidates_tested': len(cold_rows), 'cold_rows': cold_rows,
                 'cold_p95_ms': round(p95(cold_times), 3) if cold_times else None,
                 'errors': errors},
        'selected_with_attachments': chosen_yes,
        'selected_no_attachments': chosen_no,
        'hot': {'n': len(hot_times), 'hot_p95_ms': round(p95(hot_times), 3) if hot_times else None,
                'rows': hot_rows},
        'comparisons': comparisons,
        'checks': {
            'mapping_samples_exist': all(x['exists'] for x in mapping_samples),
            'errors_zero': len(errors) == 0,
            'cold_p95_le_300': bool(cold_times and p95(cold_times) <= 300),
            'hot_p95_le_10': bool(hot_times and p95(hot_times) <= 10),
            'search_all_equal': all(x['search_equal'] for x in comparisons),
            'ask_all_equal': all(x['ask_equal'] for x in comparisons),
        },
    }
    tmp = ANSWER/'i4_1_attachments.json.tmp'
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, ANSWER/'i4_1_attachments.json')
    print(json.dumps(result['checks'], ensure_ascii=False))
    print(json.dumps({'cold_p95_ms': result['scan']['cold_p95_ms'], 'hot_p95_ms': result['hot']['hot_p95_ms'],
                      'selected_yes': [x['sha1'] for x in chosen_yes],
                      'selected_no': [x['sha1'] for x in chosen_no]}, ensure_ascii=False))

if __name__ == '__main__':
    main()
