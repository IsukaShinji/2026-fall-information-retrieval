#!/usr/bin/env python3
"""D1.2b acceptance: batch citation support judging and strict refusal."""
import argparse
import json
import os
import re
import sqlite3
import statistics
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
BAD_LOG = WORK / 'rag/logs/d1_2b_bad_access.jsonl'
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


def timing_summary(items, field):
    values = [float(item[field]) for item in items if item.get(field) is not None]
    if not values:
        return {'mean': None, 'max': None, 'n': 0}
    return {'mean': round(statistics.fmean(values), 3),
            'max': round(max(values), 3), 'n': len(values)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8765')
    parser.add_argument('--bad-port', type=int, default=8767)
    parser.add_argument('--out', default=str(APP / 'd1_2b_test_result.json'))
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

    split = app_server.split_claims('报名时间 [1]；考试安排 [2]。没有引用。')
    synthetic_citations = [
        {'text': '报名时间为2026年5月1日，考试安排另行通知。'},
        {'text': '考试安排将在报名结束后另行通知。'},
    ]
    synthetic_answer = '报名时间是2026年5月1日 [1]；考试安排另行通知 [2]。'
    synthetic_claims, synthetic_pairs, synthetic_decisions = app_server.prepare_verification(
        synthetic_answer, synthetic_citations)
    synthetic_meta = {'performed': True, 'judge_model': 'offline-fake',
                      'self_judge': True, 'judged_pair_count': len(synthetic_pairs)}
    for pair in synthetic_pairs:
        synthetic_decisions.append({
            'pair_id': pair['pair_id'], 'claim_id': pair['claim_id'],
            'citation': pair['citation_n'], 'label': 'partial', 'source': 'judge'})
    synthetic_verdict = app_server.aggregate_verification(
        synthetic_claims, synthetic_decisions, synthetic_meta)
    missing_labels, missing_error = app_server.parse_judge_output(
        '{"items":[{"id":"c1_n1","label":"support"}]}', ['c1_n1', 'c2_n2'])
    judge_citations = [{'title': '测试通知', 'text': '报名时间为2026年5月1日。'}]
    original_call_llm = app_server.call_llm
    app_server.call_llm = lambda messages, model=None: ('{"items":[]}', None)
    missing_verdict = app_server.verify_answer('报名时间为2026年5月1日 [1]。', judge_citations)
    app_server.call_llm = lambda messages, model=None: (None, 'timeout')
    timeout_verdict = app_server.verify_answer('报名时间为2026年5月1日 [1]。', judge_citations)
    app_server.call_llm = original_call_llm
    offline_cases = {
        'split_citations': [claim['citation_nums'] for claim in split],
        'guard_hit': app_server.lexical_guard(
            '报名时间安排 [1]', '报名时间为2026年5月1日，考试安排另行通知。'),
        'guard_miss': app_server.lexical_guard(
            '火星基地开放 [1]', '报名时间为2026年5月1日。'),
        'missing_judge_claim': missing_error,
        'fabricated_partial': synthetic_verdict['reason'],
        'fabricated_rate': synthetic_verdict['verification']['citation_support_rate'],
    }
    offline_checks = {
        'split_three_claims': len(split) == 3,
        'citation_numbers': offline_cases['split_citations'] == [[1], [2], []],
        'lexical_guard_hit': offline_cases['guard_hit'] is True,
        'lexical_guard_miss': offline_cases['guard_miss'] is False,
        'missing_claim_detected': missing_labels is None and missing_error == 'judge_missing_claim',
        'missing_claim_degraded': missing_verdict['ok'] is False
        and missing_verdict['reason'] == 'verification_unavailable'
        and missing_verdict['verification']['available'] is False,
        'judge_timeout_degraded': timeout_verdict['ok'] is False
        and timeout_verdict['reason'] == 'verification_unavailable'
        and timeout_verdict['verification']['available'] is False,
        'fabricated_partial_refused': synthetic_verdict['status'] == 'refused'
        and synthetic_verdict['reason'] == 'unsupported_claim',
    }

    health_status, health, _ = get(args.base, '/health', timeout=20)
    before = LOG.stat().st_size if LOG.exists() else 0
    para_conn = sqlite3.connect('file:' + str(PARA) + '?mode=ro&immutable=1', uri=True)
    answer_rows = []
    for row in answerable:
        status, obj, client_ms = get(
            args.base, '/ask?' + urllib.parse.urlencode({'q': row['query']}), timeout=180)
        citations = (obj or {}).get('citations') or []
        verification = (obj or {}).get('verification') or {}
        claims = verification.get('claims') or []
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
        judged_pairs = [decision for claim in claims
                        for decision in (claim.get('decisions') or [])]
        all_support = (bool(claims) and all(claim.get('supported') for claim in claims)
                       and bool(judged_pairs)
                       and all(decision.get('label') == 'support' for decision in judged_pairs))
        rate = verification.get('citation_support_rate')
        valid = (status == 200 and (obj or {}).get('status') == 'answered'
                 and bool((obj or {}).get('answer')) and (obj or {}).get('reason') is None
                 and len(citations) == 5 and nums
                 and all(1 <= number <= 5 for number in nums) and mapping_ok
                 and verification.get('available') is True
                 and verification.get('performed') is True
                 and rate == 1.0 and all_support)
        answer_rows.append({
            'qid': row['qid'],
            'http_status': status,
            'status': (obj or {}).get('status'),
            'reason': (obj or {}).get('reason'),
            'citation_nums': nums,
            'claim_count': len(claims),
            'judged_pair_count': len(judged_pairs),
            'all_support': all_support,
            'citation_support_rate': rate,
            'citation_mapping_ok': mapping_ok,
            'self_judge': (obj or {}).get('self_judge'),
            'generation_ms': (obj or {}).get('generation_ms'),
            'judge_ms': (obj or {}).get('judge_ms'),
            'took_ms': (obj or {}).get('took_ms'),
            'client_ms': round(client_ms, 3),
            'valid': valid,
        })
    para_conn.close()

    refusal_rows = []
    for row in refusals:
        status, obj, client_ms = get(
            args.base, '/ask?' + urllib.parse.urlencode({'q': row['query']}), timeout=180)
        verification = (obj or {}).get('verification') or {}
        valid = (status == 200 and (obj or {}).get('status') == 'refused'
                 and (obj or {}).get('reason') == 'generator_insufficient'
                 and (obj or {}).get('answer') is None
                 and (obj or {}).get('evidence_count') == 5
                 and verification.get('performed') is False
                 and (obj or {}).get('judge_ms') == 0.0)
        refusal_rows.append({
            'qid': row['qid'],
            'http_status': status,
            'status': (obj or {}).get('status'),
            'reason': (obj or {}).get('reason'),
            'answer': (obj or {}).get('answer'),
            'evidence_count': (obj or {}).get('evidence_count'),
            'verification_performed': verification.get('performed'),
            'judge_ms': (obj or {}).get('judge_ms'),
            'generation_ms': (obj or {}).get('generation_ms'),
            'took_ms': (obj or {}).get('took_ms'),
            'client_ms': round(client_ms, 3),
            'valid': valid,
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
            'verification_performed': ((obj or {}).get('verification') or {}).get('performed'),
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

    timing_rows = answer_rows
    timings = {
        'generation_ms': timing_summary(timing_rows, 'generation_ms'),
        'judge_ms': timing_summary(timing_rows, 'judge_ms'),
        'total_ms': timing_summary(timing_rows, 'took_ms'),
    }
    checks = {
        'health_200': health_status == 200,
        'offline_state_machine': all(offline_checks.values()),
        'five_answered': len(answer_rows) == 5 and all(row['valid'] for row in answer_rows),
        'five_support_rate_1': all(row['citation_support_rate'] == 1.0 for row in answer_rows),
        'two_refused_before_judge': len(refusal_rows) == 2 and all(row['valid'] for row in refusal_rows),
        'bad_base_degraded': (bad_ask.get('ready')
                              and bad_ask.get('http_status') == 200
                              and bad_ask.get('status') == 'degraded'
                              and bad_ask.get('reason') in ('model_unavailable', 'timeout')
                              and bad_ask.get('answer') is None),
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
        'timings_ms': timings,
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
        'bad_base': {name: bad_ask.get(name) for name in
                     ('ready', 'http_status', 'status', 'reason', 'evidence_count', 'search_status')},
        'timings_ms': timings,
    }, ensure_ascii=False))
    sys.exit(0 if output['pass'] else 1)


if __name__ == '__main__':
    main()
