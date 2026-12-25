#!/usr/bin/env python3
"""D1.2a acceptance: answered/refused/degraded state machine."""
import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
APP = WORK / 'rag/app'
DEV = WORK / 'rag/eval/queries_dev.jsonl'
PARA = WORK / 'para_index_v1/para.sqlite'
LOG = WORK / 'rag/logs/d0_access.jsonl'
BAD_LOG = WORK / 'rag/logs/d1_2a_bad_access.jsonl'
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(base, path, timeout=120):
    started = time.perf_counter()
    try:
        with OPENER.open(base + path, timeout=timeout) as response:
            body, status = response.read(), response.status
    except urllib.error.HTTPError as exc:
        body, status = exc.read(), exc.code
    elapsed_ms = (time.perf_counter() - started) * 1000
    try:
        obj = json.loads(body)
    except Exception:
        obj = None
    return status, obj, elapsed_ms


def cite_nums(answer):
    return [int(value) for value in re.findall(r'\[(\d+)\]', answer or '')]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8765')
    parser.add_argument('--bad-port', type=int, default=8767)
    parser.add_argument('--out', default=str(APP / 'd1_2a_test_result.json'))
    args = parser.parse_args()

    rows = [json.loads(line) for line in open(DEV, encoding='utf-8')]
    known_c1_miss = {'dev-004', 'dev-011', 'dev-013'}
    answerable = [row for row in rows
                  if row['answerable'] and row['qid'] not in known_c1_miss][:5]
    refusals = [next(row for row in rows if row['qid'] == qid)
                for qid in ('dev-019', 'dev-024')]
    key = os.environ.get('RAG_LLM_API_KEY', '')

    sys.path.insert(0, str(APP))
    import server as app_server

    offline_cases = {
        'valid_citation': app_server.classify_generated_answer('答案 [1]', 5),
        'out_of_range': app_server.classify_generated_answer('答案 [6]', 5),
        'no_citation': app_server.classify_generated_answer('这段没有编号', 5),
        'insufficient': app_server.classify_generated_answer('insufficient', 5),
        'empty_answer': app_server.classify_generated_answer('', 5),
        'malformed_json': app_server.classify_generated_answer('{"status":', 5),
    }
    offline_checks = {
        'valid_answered': offline_cases['valid_citation']['status'] == 'answered',
        'out_of_range_invalid': offline_cases['out_of_range'] == {
            'status': 'refused', 'answer': None, 'reason': 'invalid_citation'},
        'no_citation_refused': offline_cases['no_citation'] == {
            'status': 'refused', 'answer': None, 'reason': 'no_citation'},
        'insufficient_refused': offline_cases['insufficient'] == {
            'status': 'refused', 'answer': None, 'reason': 'generator_insufficient'},
        'empty_refused': offline_cases['empty_answer'] == {
            'status': 'refused', 'answer': None, 'reason': 'generator_insufficient'},
        'malformed_json_degraded': offline_cases['malformed_json'] == {
            'status': 'degraded', 'answer': None, 'reason': 'parse_error'},
    }

    health_status, health, _ = get(args.base, '/health', timeout=20)
    before = LOG.stat().st_size if LOG.exists() else 0
    para_conn = sqlite3.connect('file:' + str(PARA) + '?mode=ro&immutable=1', uri=True)
    answer_rows = []
    for row in answerable:
        status, obj, client_ms = get(
            args.base, '/ask?' + urllib.parse.urlencode({'q': row['query']}), timeout=120)
        citations = (obj or {}).get('citations') or []
        nums = cite_nums((obj or {}).get('answer'))
        mapping_ok = True
        for citation in citations:
            number = citation.get('n')
            para_id = citation.get('para_id')
            if not isinstance(number, int) or number < 1 or number > len(citations):
                mapping_ok = False
                continue
            mapped = para_conn.execute(
                'SELECT sha1,url FROM para WHERE para_id=?', (para_id,)).fetchone()
            if not mapped or mapped[0] != citation.get('sha1') or mapped[1] != citation.get('url'):
                mapping_ok = False
        valid = (status == 200 and (obj or {}).get('status') == 'answered'
                 and bool((obj or {}).get('answer'))
                 and (obj or {}).get('reason') is None
                 and len(citations) == 5 and nums
                 and all(1 <= number <= 5 for number in nums)
                 and mapping_ok
                 and all((citation.get('text') or '').strip() for citation in citations))
        answer_rows.append({
            'qid': row['qid'],
            'http_status': status,
            'status': (obj or {}).get('status'),
            'reason': (obj or {}).get('reason'),
            'citation_nums': nums,
            'evidence_count': (obj or {}).get('evidence_count'),
            'citation_mapping_ok': mapping_ok,
            'valid': valid,
            'client_ms': round(client_ms, 3),
            'took_ms': (obj or {}).get('took_ms'),
        })
    para_conn.close()

    refusal_rows = []
    for row in refusals:
        status, obj, client_ms = get(
            args.base, '/ask?' + urllib.parse.urlencode({'q': row['query']}), timeout=120)
        reason = (obj or {}).get('reason')
        valid = (status == 200 and (obj or {}).get('status') == 'refused'
                 and (obj or {}).get('answer') is None
                 and reason in ('generator_insufficient', 'no_citation')
                 and (obj or {}).get('evidence_count') == 5
                 and len((obj or {}).get('citations') or []) == 5)
        refusal_rows.append({
            'qid': row['qid'],
            'http_status': status,
            'status': (obj or {}).get('status'),
            'reason': reason,
            'answer': (obj or {}).get('answer'),
            'evidence_count': (obj or {}).get('evidence_count'),
            'valid': valid,
            'client_ms': round(client_ms, 3),
            'took_ms': (obj or {}).get('took_ms'),
        })

    bad = subprocess.Popen(
        [sys.executable, str(APP / 'server.py'), '--port', str(args.bad_port),
         '--llm-base-url', 'http://127.0.0.1:9', '--log', str(BAD_LOG)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    bad_ready = False
    for _ in range(60):
        try:
            status, _, _ = get(f'http://127.0.0.1:{args.bad_port}', '/health', timeout=2)
            if status == 200:
                bad_ready = True
                break
        except Exception:
            time.sleep(0.1)
    bad_ask = {'ready': bad_ready}
    if bad_ready:
        query = answerable[0]['query']
        status, obj, client_ms = get(
            f'http://127.0.0.1:{args.bad_port}',
            '/ask?' + urllib.parse.urlencode({'q': query}), timeout=120)
        search_status, _, _ = get(
            f'http://127.0.0.1:{args.bad_port}',
            '/search?' + urllib.parse.urlencode({'q': query}), timeout=60)
        bad_ask.update({
            'http_status': status,
            'status': (obj or {}).get('status'),
            'reason': (obj or {}).get('reason'),
            'answer': (obj or {}).get('answer'),
            'evidence_count': (obj or {}).get('evidence_count'),
            'search_status': search_status,
            'client_ms': round(client_ms, 3),
        })
    try:
        bad.terminate()
        bad.wait(timeout=5)
    except Exception:
        bad.kill()
    time.sleep(0.3)

    main_log_text = ''
    if LOG.exists():
        with open(LOG, encoding='utf-8') as handle:
            handle.seek(before)
            main_log_text = handle.read()
    bad_log_text = BAD_LOG.read_text(encoding='utf-8') if BAD_LOG.exists() else ''
    joined_logs = main_log_text + '\n' + bad_log_text
    logs_no_key = bool(key) and key not in joined_logs
    logs_no_auth = 'Authorization' not in joined_logs and 'Bearer ' not in joined_logs

    checks = {
        'health_200': health_status == 200,
        'offline_state_machine': all(offline_checks.values()),
        'five_answered': len(answer_rows) == 5 and all(row['valid'] for row in answer_rows),
        'two_refused': len(refusal_rows) == 2 and all(row['valid'] for row in refusal_rows),
        'bad_base_degraded': (
            bad_ask.get('ready')
            and bad_ask.get('http_status') == 200
            and bad_ask.get('status') == 'degraded'
            and (bad_ask.get('reason') in ('model_unavailable', 'timeout', 'parse_error')
                 or (isinstance(bad_ask.get('reason'), str)
                     and bad_ask.get('reason', '').startswith('http_')))
        ),
        'bad_base_evidence_5': bad_ask.get('evidence_count') == 5,
        'bad_search_200': bad_ask.get('search_status') == 200,
        'logs_no_key': logs_no_key,
        'logs_no_authorization': logs_no_auth,
    }
    output = {
        'base': args.base,
        'health': health,
        'answerable_qids': [row['qid'] for row in answerable],
        'excluded_known_c1_miss': sorted(known_c1_miss),
        'offline_cases': offline_cases,
        'offline_checks': offline_checks,
        'answers': answer_rows,
        'refusals': refusal_rows,
        'bad_base': bad_ask,
        'checks': checks,
        'pass': all(checks.values()),
    }
    output_path = Path(args.out)
    temporary = Path(args.out + '.tmp')
    temporary.write_text(json.dumps(output, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(temporary, output_path)
    print(json.dumps({
        'pass': output['pass'],
        'checks': checks,
        'answers': answer_rows,
        'refusals': refusal_rows,
        'bad_base': {key_name: bad_ask.get(key_name) for key_name in
                     ('ready', 'http_status', 'status', 'reason', 'evidence_count', 'search_status')},
    }, ensure_ascii=False))
    sys.exit(0 if output['pass'] else 1)


if __name__ == '__main__':
    main()
