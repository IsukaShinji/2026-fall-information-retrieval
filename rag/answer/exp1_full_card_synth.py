#!/usr/bin/env python3
"""#1: full-card fact extraction followed by citation-constrained synthesis."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import statistics
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path


sys.dont_write_bytecode = True
ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = ROOT / 'rag/answer'
CURRENT = ROOT / 'rag/current'
EVALSET = ANSWER / 'p2_evalset.jsonl'
I1_JSON = ANSWER / 'i1_phaseb.json'
OUT_JSON = ANSWER / 'exp1_full_card_synth.json'
OUT_REPORT = ANSWER / 'exp1_full_card_synth_report.md'
PARTIAL = ANSWER / '.exp1_full_card_synth.partial.jsonl'
ENV_FILE = Path.home() / '.config/rag_llm.env'

PASS1_SYSTEM = (
    '你是校园网页证据卡事实抽取器。只从给定证据卡抽取原文明确支持的原子事实；'
    '不得补充外部知识、不得推断。每张卡最多 3 条，每条不超过 120 字；'
    '没有事实的卡不要输出。只输出 JSON：{"facts":[{"n":1,"fact":"..."}]}。'
    'n 必须在 1..5。'
)


def load_env():
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if line.startswith('export '):
            line = line[7:].strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


load_env()
os.environ.setdefault('TMPDIR', str(ANSWER))
sys.path.insert(0, str(CURRENT))
import server  # noqa: E402
server.jieba.dt.tmp_dir = str(ANSWER)
sys.path.insert(0, str(ROOT / 'rag/e1'))
import e1b_run as e1b  # noqa: E402


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def load_jsonl(path):
    with open(path, encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def atomic_write(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def compact_citations(citations):
    keys = ('n', 'para_id', 'sha1', 'url', 'title', 'pub_date', 'date_source',
            'date_confidence', 'validity')
    return [{key: citation.get(key) for key in keys} for citation in citations]


def evidence_cards(query, citations):
    lines = [f'问题：{query}', '', '证据卡：']
    for citation in citations:
        body = (citation.get('text') or '').replace('\n', ' ').strip()
        date = citation.get('pub_date') or '未知'
        lines.append(
            f"[{citation['n']}] 标题：{citation.get('title') or ''}\n"
            f"日期：{date}\n正文：{body}")
    return '\n\n'.join(lines)


def parse_json_object(content):
    if not content or not content.strip():
        return None, 'empty_content'
    clean = server.strip_code_fence(content)
    try:
        return json.loads(clean), None
    except Exception:
        start, end = clean.find('{'), clean.rfind('}')
        if start >= 0 and end > start:
            try:
                return json.loads(clean[start:end + 1]), None
            except Exception as exc:
                return None, f'json_error: {exc}'
        return None, 'json_error'


def normalize_facts(content, n_cards):
    obj, error = parse_json_object(content)
    if error:
        return [], [], error
    if not isinstance(obj, dict) or not isinstance(obj.get('facts'), list):
        return [], [], 'facts_shape_error'
    facts, invalid = [], []
    per_card = Counter()
    for item in obj['facts']:
        if not isinstance(item, dict):
            invalid.append({'item': item, 'reason': 'not_object'})
            continue
        try:
            number = int(item.get('n'))
        except (TypeError, ValueError):
            invalid.append({'item': item, 'reason': 'bad_n'})
            continue
        text = item.get('fact')
        if number < 1 or number > n_cards:
            invalid.append({'item': item, 'reason': 'n_out_of_range'})
            continue
        if not isinstance(text, str) or not text.strip():
            invalid.append({'item': item, 'reason': 'empty_fact'})
            continue
        text = text.strip()
        if per_card[number] >= 3:
            invalid.append({'item': item, 'reason': 'over_three_per_card'})
            continue
        facts.append({'n': number, 'fact': text, 'chars': len(text),
                      'over_120': len(text) > 120})
        per_card[number] += 1
    return facts, invalid, None


def facts_user_message(query, facts):
    rendered = '\n'.join(f"[{item['n']}] {item['fact']}" for item in facts)
    return ('问题：' + query + '\n\n事实：\n' + rendered +
            '\n\n请只依据以上事实回答。')


def response_metrics(status, reason, verification, generation_ms, judge_ms,
                     content=None):
    claims = (verification or {}).get('claims') or []
    return {
        'status': status, 'reason': reason,
        'generation_ms': generation_ms, 'judge_ms': judge_ms,
        'claim_count': len(claims) if isinstance(claims, list) else 0,
        'support_count': (verification or {}).get('support_count', 0),
        'citation_count': (verification or {}).get('citation_count', 0),
        'citation_support_rate': (verification or {}).get('citation_support_rate'),
        'unsupported_claim_ids': (verification or {}).get('unsupported_claim_ids', []),
        'verification': verification, 'raw_response': content,
    }


def process_item(item, i1_row, citations, server, e1b):
    expected = [citation['para_id'] for citation in
                ((i1_row.get('layer3') or {}).get('response') or {}).get(
                    'citations', [])]
    actual = [citation['para_id'] for citation in citations]
    row = {
        'qid': item['qid'], 'query': item['query'], 'category': item['category'],
        'answerable': bool(item['answerable']),
        'gold_para_ids': item.get('gold_para_ids') or [],
        'key_points': item.get('key_points') or [],
        'expected_citation_para_ids': expected,
        'citation_para_ids': actual,
        'citation_match': actual == expected,
        'citations': compact_citations(citations),
        'term_coverage': [],
    }
    if actual != expected:
        row.update({'status': 'error', 'reason': 'citation_mismatch',
                    'error': {'expected': expected, 'actual': actual}})
        return row
    try:
        started = time.perf_counter()
        content1, error1, attempts1 = server.call_llm_with_attempts(
            [{'role': 'system', 'content': PASS1_SYSTEM},
             {'role': 'user', 'content': evidence_cards(item['query'], citations)}],
            retries=0)
        pass1_ms = round((time.perf_counter() - started) * 1000, 3)
        facts, invalid_facts, facts_error = normalize_facts(content1, len(citations))
        row.update({'facts': facts, 'facts_count': len(facts),
                    'invalid_facts': invalid_facts,
                    'facts_parse_error': facts_error,
                    'facts_per_card': dict(Counter(item['n'] for item in facts)),
                    'pass1_ms': pass1_ms, 'pass1_attempts': attempts1,
                    'pass1_raw_response': content1})
        if error1:
            row.update({'status': 'degraded', 'reason': f'pass1_{error1}',
                        'error': error1})
            return row
        if not facts:
            row.update({'status': 'refused', 'reason': 'generator_insufficient',
                        'error': None, 'answer': None,
                        'second_pass_skipped': 'empty_facts'})
            return row
        messages = [{'role': 'system', 'content': server.SYSTEM_PROMPT},
                    {'role': 'user', 'content': facts_user_message(item['query'], facts)}]
        started = time.perf_counter()
        content2, error2, attempts2 = server.call_llm_with_attempts(
            messages, retries=0)
        generation_ms = round((time.perf_counter() - started) * 1000, 3)
        row.update({'pass2_ms': generation_ms, 'pass2_attempts': attempts2,
                    'pass2_raw_response': content2})
        if error2:
            row.update({'status': 'degraded', 'reason': error2, 'error': error2,
                        'answer': None})
            return row
        classified = server.classify_generated_answer(content2, len(citations))
        row['generated_answer'] = classified.get('answer')
        if classified['status'] != 'answered':
            row.update({'status': classified['status'],
                        'reason': classified['reason'], 'error': None,
                        'answer': None})
        else:
            started = time.perf_counter()
            verdict = server.verify_answer(classified['answer'], citations)
            judge_ms = round((time.perf_counter() - started) * 1000, 3)
            if not verdict['ok']:
                status, reason = 'degraded', verdict.get('reason')
            else:
                status, reason = verdict.get('status'), verdict.get('reason')
            row.update(response_metrics(
                status, reason, verdict.get('verification'), generation_ms,
                judge_ms, content2))
            row['answer'] = classified['answer'] if status == 'answered' else None
        if row.get('status') == 'answered' and item['answerable']:
            row['term_coverage'] = e1b.term_coverage(
                row['answer'], item.get('key_points') or [])
            row['judge_coverage'] = e1b.coverage_call(
                item['query'], row['answer'], item.get('key_points') or [])
    except Exception as exc:
        row.update({'status': 'error', 'reason': 'exception',
                    'error': f'{type(exc).__name__}: {exc}'})
    return row


def build_rows(evalset, i1_rows, citations_by_qid, resume, workers):
    old = {}
    if resume and PARTIAL.exists():
        old = {row['qid']: row for row in load_jsonl(PARTIAL)}
    completed = dict(old)
    pending = [item for item in evalset if item['qid'] not in old]
    if pending:
        server.split_claims('预热。')
    done = len(old)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(process_item, item, i1_rows[item['qid']],
                               citations_by_qid[item['qid']], server, e1b): item
                   for item in pending}
        for future in concurrent.futures.as_completed(futures):
            item = futures[future]
            try:
                row = future.result()
            except Exception as exc:
                row = {'qid': item['qid'], 'query': item['query'],
                       'category': item['category'],
                       'answerable': bool(item['answerable']),
                       'status': 'error', 'reason': 'future_exception',
                       'error': f'{type(exc).__name__}: {exc}'}
            completed[item['qid']] = row
            done += 1
            atomic_write(PARTIAL, ''.join(
                json.dumps(value, ensure_ascii=False) + '\n'
                for value in completed.values()))
            print(f"[{done:03d}/{len(evalset)}] {item['qid']} "
                  f"{row.get('status')} {row.get('reason') or ''} "
                  f"facts={row.get('facts_count', 0)} "
                  f"claims={row.get('claim_count', 0)}", flush=True)
    return [completed[item['qid']] for item in evalset]


def summarize(rows, i1_rows):
    for row in rows:
        row.setdefault('final_status', row.get('status'))
        row.setdefault('term_coverage', [])
    answerable = [row for row in rows if row['answerable']]
    refusal = [row for row in rows if not row['answerable']]
    answered = [row for row in answerable if row.get('status') == 'answered']
    superset_answered = [row for row in refusal if row.get('status') == 'answered']
    statuses = Counter()
    for row in rows:
        status = row.get('status')
        reason = row.get('reason') or ''
        if status == 'answered':
            statuses['answered'] += 1
        elif status == 'degraded':
            statuses['degraded'] += 1
        elif status == 'refused' and reason == 'generator_insufficient':
            statuses['refused_generator_insufficient'] += 1
        elif status == 'refused' and reason == 'unsupported_claim':
            statuses['refused_unsupported_claim'] += 1
        else:
            statuses[f'{status}:{reason or "unknown"}'] += 1
    support_num = sum(row.get('support_count', 0) for row in answered)
    support_den = sum(row.get('citation_count', 0) for row in answered)
    claims_total = sum(row.get('claim_count', 0) for row in answered)
    i1_claims = sum(
        ((row.get('layer3') or {}).get('response') or {}).get(
            'verification', {}).get('claims', 0)
        for row in i1_rows.values()
        if (row.get('layer3') or {}).get('status') == 'answered')
    i1_degraded = {qid for qid, row in i1_rows.items()
                   if (row.get('layer3') or {}).get('status') == 'degraded'}
    degraded_qids = [row['qid'] for row in rows if row.get('status') == 'degraded']
    new_degraded = [qid for qid in degraded_qids if qid not in i1_degraded]
    facts_counts = [row.get('facts_count', 0) for row in rows]
    term_all = e1b.coverage_summary(answerable)
    judge_all = e1b.coverage_summary(answerable, judge=True)
    term_answered = e1b.coverage_summary(answered) if answered else None
    judge_answered = e1b.coverage_summary(answered, judge=True) if answered else None
    support_rate = round(support_num / support_den, 6) if support_den else 0.0
    hard_gates = {
        'under_refusal_zero': len(superset_answered) == 0,
        'new_degraded_le_1': len(new_degraded) <= 1,
        'citation_support_ge_0.9805': support_rate >= 0.9805,
    }
    hard_gates['pass'] = all(hard_gates.values())
    return {
        'citation_identity': {'matched': sum(row.get('citation_match') is True
                                             for row in rows), 'n': len(rows)},
        'status_breakdown': dict(sorted(statuses.items())),
        'facts': {
            'total': sum(facts_counts),
            'empty_queries': sum(value == 0 for value in facts_counts),
            'distribution': dict(sorted(Counter(facts_counts).items())),
            'invalid_total': sum(len(row.get('invalid_facts') or []) for row in rows),
            'parse_errors': [row['qid'] for row in rows
                             if row.get('facts_parse_error')],
        },
        'answerable': {
            'n': len(answerable), 'answered': len(answered),
            'claims_total': claims_total,
            'answer_chars_mean': round(statistics.fmean(
                [len(row.get('answer') or '') for row in answered]), 3)
            if answered else None,
            'support': {'support_count': support_num,
                        'citation_count': support_den, 'rate': support_rate},
            'term_all80': term_all, 'term_answered_only': term_answered,
            'judge_all80': judge_all, 'judge_answered_only': judge_answered,
            'i1_p2_claims_total': i1_claims,
            'short_answer_warning': claims_total < 50,
        },
        'refusal': {
            'n': len(refusal), 'answered_under_refusal': len(superset_answered),
            'under_refusal_qids': [row['qid'] for row in superset_answered],
        },
        'degraded': {'count': len(degraded_qids), 'qids': degraded_qids,
                     'new_vs_i1': new_degraded},
        'hard_gates': hard_gates,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    started_at = now_iso()
    evalset = load_jsonl(EVALSET)
    i1 = json.load(open(I1_JSON, encoding='utf-8'))
    i1_rows = {row['qid']: row for row in i1['stages']['l3']['rows']}
    citations_by_qid = {}
    mismatches = []
    for index, item in enumerate(evalset, 1):
        citations, *_ = server.retrieve_for_ask(item['query'])
        citations_by_qid[item['qid']] = citations
        expected = [citation['para_id'] for citation in
                    ((i1_rows[item['qid']].get('layer3') or {}).get('response') or {}).get(
                        'citations', [])]
        actual = [citation['para_id'] for citation in citations]
        if actual != expected:
            mismatches.append({'qid': item['qid'], 'expected': expected,
                               'actual': actual})
        if index % 20 == 0:
            print(f'identity {index}/{len(evalset)}', flush=True)
    if mismatches:
        print(json.dumps({'status': 'stopped_citation_mismatch', 'mismatches': mismatches},
                         ensure_ascii=False, indent=2))
        raise SystemExit(2)
    rows = build_rows(evalset, i1_rows, citations_by_qid, args.resume,
                      max(1, args.workers))
    summary = summarize(rows, i1_rows)
    result = {
        'meta': {
            'experiment': '#1 full-card extraction to citation-constrained synthesis',
            'started_at': started_at, 'finished_at': now_iso(),
            'server_sha256': sha256_file(CURRENT / 'server.py'),
            'q_sha256': sha256_file(Path(server.Q.__file__)),
            'index_sha256': sha256_file(Path(server.INDEX)),
            'evalset_sha256': sha256_file(EVALSET),
            'i1_json_sha256': sha256_file(I1_JSON),
            'model': server.LLM_MODEL,
            'judge_model': (server.LLM_JUDGE_MODEL or server.LLM_MODEL).strip(),
            'temperature': 0, 'workers': args.workers,
            'pass1_system_prompt': PASS1_SYSTEM,
            'pass1_system_prompt_sha256': sha256_text(PASS1_SYSTEM),
            'pass2_system_prompt_sha256': sha256_text(server.SYSTEM_PROMPT),
            'retrieval_identity': '100/100 versus i1_phaseb.json',
        },
        'substeps': {
            '1.0': 'dynamic server/e1 import; env loaded; workers=4; resume checkpoints',
            '1.1': 'retrieve_for_ask unchanged; 100/100 citation para_id identity required',
            '1.2': 'one serial pass-1 call per query; JSON facts; n in 1..5; max 3/card; <=120 chars requested',
            '1.3': 'one pass-2 call per query; original SYSTEM_PROMPT; facts only; original 5 citations retained',
            '1.4': 'classify + verify_answer + term/judge coverage; all80 and answered-only',
        },
        'summary': summary,
        'per_query': rows,
    }
    atomic_write(OUT_JSON, json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    s = summary
    hard = s['hard_gates']
    verdict = '值得进一步核验' if hard['pass'] else '不值得合入（硬门未过）'
    degraded_details = [
        {'qid': row['qid'], 'reason': row.get('reason'),
         'judge_error': ((row.get('verification') or {}).get('judge_error'))}
        for row in rows if row.get('status') == 'degraded'
    ]
    lines = [
        '# #1 全卡抽取 → 带引用合成',
        f"结论：{verdict}；answered {s['answerable']['answered']}/80，under_refusal {s['refusal']['answered_under_refusal']}，degraded {s['degraded']['count']}，support {s['answerable']['support']['support_count']}/{s['answerable']['support']['citation_count']}={s['answerable']['support']['rate']:.6f}。",
        f"- 1.1 检索恒等：{s['citation_identity']['matched']}/{s['citation_identity']['n']}；任何 1 条不一致都会在开跑前停止。",
        f"- 1.2 facts：总计 {s['facts']['total']}，空 facts {s['facts']['empty_queries']}/100，分布 {s['facts']['distribution']}，丢弃 {s['facts']['invalid_total']}，解析失败 {len(s['facts']['parse_errors'])} 条 {s['facts']['parse_errors']}。",
        f"- 1.3/1.4 状态：{s['status_breakdown']}；answered claims 总数 {s['answerable']['claims_total']}，平均答案 {s['answerable']['answer_chars_mean']} 字。",
        f"- 覆盖 all80：term {s['answerable']['term_all80']['covered']}/{s['answerable']['term_all80']['denominator']}={s['answerable']['term_all80']['rate']:.4f}，judge {s['answerable']['judge_all80']['covered']}/{s['answerable']['judge_all80']['denominator']}={s['answerable']['judge_all80']['rate']:.4f}。",
        f"- 覆盖 answered-only：term {s['answerable']['term_answered_only']['covered']}/{s['answerable']['term_answered_only']['denominator']}={s['answerable']['term_answered_only']['rate']:.4f}，judge {s['answerable']['judge_answered_only']['covered']}/{s['answerable']['judge_answered_only']['denominator']}={s['answerable']['judge_answered_only']['rate']:.4f}。",
        f"- 超语料：20 条中 answered {s['refusal']['answered_under_refusal']}（{s['refusal']['under_refusal_qids']}）；degraded 新于 I1：{s['degraded']['new_vs_i1']}。",
        f"- 硬门：under=0 {hard['under_refusal_zero']}；new degraded≤1 {hard['new_degraded_le_1']}；support≥0.9805 {hard['citation_support_ge_0.9805']}；总判 {hard['pass']}。",
        f"- 可比性：本实验 answered claims {s['answerable']['claims_total']}；I1 p2 存档 claims {s['answerable']['i1_p2_claims_total']}（任务提示的 62 对应阶段一 dev 62–63 claims；p2 实际另列）。short_answer_warning={s['answerable']['short_answer_warning']}。",
        f"- 失败原样：degraded={degraded_details}；status_breakdown={s['status_breakdown']}。",
        '复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/exp1_full_card_synth.py --resume --workers 4`',
    ]
    atomic_write(OUT_REPORT, '\n'.join(lines) + '\n')
    if PARTIAL.exists():
        PARTIAL.unlink()
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
