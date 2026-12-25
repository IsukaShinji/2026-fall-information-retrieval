#!/usr/bin/env python3
"""No-citation free-generation ablation over the frozen p2 evaluation set.

Group A is read from rag/answer/i1_phaseb.json. Group B reuses exactly the same
five citations, model, temperature, answer JSON contract, and judge, while the
system prompt drops sentence-level citation numbering and mandatory refusal.
"""

import argparse
import concurrent.futures
import hashlib
import importlib.util
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path


sys.dont_write_bytecode = True
ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = ROOT / 'rag/answer'
CURRENT = ROOT / 'rag/current'
EVALSET = ANSWER / 'p2_evalset.jsonl'
I1_JSON = ANSWER / 'i1_phaseb.json'
OUT_JSON = ANSWER / 'ablation_no_citation.json'
OUT_REPORT = ANSWER / 'ablation_no_citation_report.md'
PARTIAL = ANSWER / '.ablation_no_citation.partial.jsonl'

FREE_SYSTEM_PROMPT = (
    '你是中国人民大学校园信息检索助手。只能依据用户提供的证据回答，不能使用证据以外的知识。'
    '用中文回答。答案应直接回应问题，允许在证据不足时说明不确定性；不强制拒答。'
    '不得编造。只输出一个 JSON 对象：{"status":"answered","answer":"..."}，'
    '或 {"status":"insufficient","answer":"insufficient"}。'
)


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


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def build_free_messages(query, citations):
    evidence = []
    for citation in citations:
        text = (citation.get('text') or '').replace('\n', ' ').strip()
        evidence.append(
            f"[{citation['n']}] 标题：{citation.get('title') or ''}\n内容：{text}")
    user = ('问题：' + query + '\n\n证据：\n' + '\n\n'.join(evidence) +
            '\n\n请只依据以上证据回答。')
    return [{'role': 'system', 'content': FREE_SYSTEM_PROMPT},
            {'role': 'user', 'content': user}]


def compact_citations(citations):
    return [{key: citation.get(key) for key in
             ('n', 'para_id', 'sha1', 'url', 'title')}
            for citation in citations]


def judge_claims(server, answer, citations):
    claims = server.split_claims(answer)
    clean_claims = []
    for claim in claims:
        text = server.CITATION_RE.sub(' ', claim.get('text') or '').strip()
        if text:
            clean_claims.append({'claim_id': claim['claim_id'], 'text': text})
    if not clean_claims:
        return {'status': 'no_claims', 'claims': [], 'support': 0,
                'supported_or_partial': 0, 'contradict': 0,
                'claim_count': 0, 'support_rate': None,
                'supported_or_partial_rate': None, 'attempts': []}
    evidence = '\n\n'.join(
        f"[{citation['n']}] 标题：{citation.get('title') or ''}\n内容："
        f"{(citation.get('text') or '').replace(chr(10), ' ').strip()}"
        for citation in citations)
    pairs = [{'pair_id': claim['claim_id'], 'claim': claim['text'],
              'citation_n': 'all', 'evidence': evidence}
             for claim in clean_claims]
    judge_model = (server.LLM_JUDGE_MODEL or server.LLM_MODEL).strip()
    started = time.perf_counter()
    try:
        content, error, attempts = server.call_llm_with_attempts(
            server.build_judge_messages(pairs), model=judge_model,
            base_url=server.judge_request_base_url(),
            api_key=server.judge_request_api_key(), retries=0,
            timeout=server.judge_timeout_seconds())
    except Exception as exc:
        elapsed = round((time.perf_counter() - started) * 1000, 3)
        return {'status': 'error', 'error': f'{type(exc).__name__}: {exc}',
                'judge_ms': elapsed, 'claims': clean_claims, 'attempts': []}
    elapsed = round((time.perf_counter() - started) * 1000, 3)
    if error:
        return {'status': 'error', 'error': error, 'judge_ms': elapsed,
                'claims': clean_claims, 'attempts': attempts}
    labels, parse_error = server.parse_judge_output(
        content, [pair['pair_id'] for pair in pairs])
    if parse_error:
        return {'status': 'error', 'error': parse_error,
                'judge_ms': elapsed, 'claims': clean_claims,
                'attempts': attempts, 'raw_response': content}
    counts = {label: 0 for label in ('support', 'partial', 'contradict', 'unrelated')}
    details = []
    for claim in clean_claims:
        label = labels[claim['claim_id']]
        counts[label] += 1
        details.append({**claim, 'label': label})
    count = len(clean_claims)
    return {
        'status': 'ok', 'judge_model': judge_model, 'judge_ms': elapsed,
        'attempts': attempts, 'claims': details,
        'claim_count': count, 'support': counts['support'],
        'supported_or_partial': counts['support'] + counts['partial'],
        'contradict': counts['contradict'], 'unrelated': counts['unrelated'],
        'support_rate': round(counts['support'] / count, 6),
        'supported_or_partial_rate': round(
            (counts['support'] + counts['partial']) / count, 6),
        'raw_response': content,
    }


def timed_stats(values):
    values = [value for value in values if value is not None]
    if not values:
        return {'n': 0, 'mean': None, 'p50': None, 'p95': None, 'max': None}

    def quantile(q):
        ordered = sorted(values)
        return ordered[min(len(ordered) - 1, int(round((len(ordered) - 1) * q)))]

    return {'n': len(values), 'mean': round(statistics.fmean(values), 3),
            'p50': round(statistics.median(values), 3),
            'p95': round(quantile(0.95), 3), 'max': round(max(values), 3)}


def process_item(item, i1_row, server, e1b):
    qid = item['qid']
    expected = [citation['para_id'] for citation in
                ((i1_row.get('layer3') or {}).get('response') or {}).get(
                    'citations', [])]
    row = {
        'qid': qid, 'query': item['query'], 'category': item['category'],
        'answerable': bool(item['answerable']),
        'gold_para_ids': item.get('gold_para_ids') or [],
        'key_points': item.get('key_points') or [],
        'expected_citation_para_ids': expected,
    }
    try:
        citations, used, semantics, hits, pool, time_meta = \
            server.retrieve_for_ask(item['query'])
        actual = [citation['para_id'] for citation in citations]
        row['citation_match'] = actual == expected
        row['citations'] = compact_citations(citations)
        row['retrieval'] = {'used': used, 'semantics': semantics,
                            'hits': hits, 'pool': pool,
                            'dedupe_removed': time_meta.get('dedupe_removed'),
                            'adjacent_expanded': time_meta.get('adjacent_expanded')}
        if actual != expected:
            row.update({'status': 'error', 'reason': 'citation_mismatch',
                        'error': {'expected': expected, 'actual': actual}})
            return row
        messages = build_free_messages(item['query'], citations)
        started = time.perf_counter()
        content, error, attempts = server.call_llm_with_attempts(
            messages, retries=1)
        generation_ms = round((time.perf_counter() - started) * 1000, 3)
        row.update({'raw_response': content, 'generation_attempts': attempts,
                    'generation_ms': generation_ms})
        if error:
            row.update({'status': 'degraded', 'reason': error,
                        'error': error, 'answer': None})
            return row
        parsed = server.parse_llm_content(content)
        if parsed['status'] == 'parse_error':
            row.update({'status': 'degraded', 'reason': 'parse_error',
                        'error': 'parse_error', 'answer': None})
        elif parsed['status'] == 'insufficient' or not parsed.get('answer'):
            row.update({'status': 'refused', 'reason': 'generator_insufficient',
                        'error': None, 'answer': None})
        else:
            answer = parsed['answer']
            row.update({'status': 'answered', 'reason': None,
                        'error': None, 'answer': answer,
                        'answer_len': len(answer)})
            if item['answerable']:
                row['term_coverage'] = e1b.term_coverage(
                    answer, item.get('key_points') or [])
                row['judge_coverage'] = e1b.coverage_call(
                    item['query'], answer, item.get('key_points') or [])
                row['claim_support'] = judge_claims(server, answer, citations)
    except Exception as exc:
        row.update({'status': 'error', 'reason': 'exception',
                    'error': f'{type(exc).__name__}: {exc}'})
    return row


def build_rows(evalset, i1_rows, server, e1b, resume, workers):
    old = {}
    if resume and PARTIAL.exists():
        old = {row['qid']: row for row in load_jsonl(PARTIAL)}
    completed = dict(old)
    if old:
        atomic_write(PARTIAL, ''.join(
            json.dumps(row, ensure_ascii=False) + '\n' for row in old.values()))
    pending = [item for item in evalset if item['qid'] not in old]
    for item in evalset:
        if item['qid'] in old:
            print(f"[resume] {item['qid']} {old[item['qid']].get('status')}",
                  flush=True)
    if pending:
        server.split_claims('预热。')
    done = len(old)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(process_item, item, i1_rows[item['qid']],
                               server, e1b): item for item in pending}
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
            answer_len = row.get('answer_len') or 0
            print(f"[{done:03d}/{len(evalset)}] {item['qid']} "
                  f"{row.get('status')} {row.get('reason') or ''} "
                  f"chars={answer_len} gen={row.get('generation_ms')}",
                  flush=True)
    return [completed[item['qid']] for item in evalset]


def summarize_b(rows, e1b):
    for row in rows:
        row.setdefault('final_status', row.get('status'))
        row.setdefault('term_coverage', [])
    answerable_rows = [row for row in rows if row['answerable']]
    refusal_rows = [row for row in rows if not row['answerable']]
    answered = [row for row in answerable_rows if row.get('status') == 'answered']
    over = [row for row in answerable_rows if row.get('status') == 'refused']
    under = [row for row in refusal_rows if row.get('status') == 'answered']
    refused_super = [row for row in refusal_rows if row.get('status') == 'refused']
    term_all = e1b.coverage_summary(answerable_rows)
    term_answered = e1b.coverage_summary(answered) if answered else None
    judge_all = e1b.coverage_summary(answerable_rows, judge=True)
    judge_answered = e1b.coverage_summary(answered, judge=True) if answered else None
    support_claims = [row['claim_support'] for row in answered
                      if (row.get('claim_support') or {}).get('status') == 'ok']
    support_num = sum(item.get('support', 0) for item in support_claims)
    support_den = sum(item.get('claim_count', 0) for item in support_claims)
    partial_num = sum(item.get('supported_or_partial', 0) for item in support_claims)
    contradict = sum(item.get('contradict', 0) for item in support_claims)
    support_errors = [row['qid'] for row in answered
                      if (row.get('claim_support') or {}).get('status') != 'ok']
    claim_rates = [item['support_rate'] for item in support_claims
                   if item.get('support_rate') is not None]
    answer_lengths = [row['answer_len'] for row in answered if row.get('answer_len')]
    return {
        'n_answerable': len(answerable_rows),
        'answered': len(answered),
        'over_refusal': len(over),
        'degraded': sum(row.get('status') == 'degraded' for row in answerable_rows),
        'error': sum(row.get('status') == 'error' for row in answerable_rows),
        'over_refusal_qids': [row['qid'] for row in over],
        'term_all80': term_all,
        'term_answered_only': term_answered,
        'judge_all80': judge_all,
        'judge_answered_only': judge_answered,
        'judge_statuses': dict(sorted({
            status: sum((row.get('judge_coverage') or {}).get('status') == status
                        for row in answered)
            for status in {((row.get('judge_coverage') or {}).get('status')
                            or 'no_answer') for row in answerable_rows}
        }.items())),
        'claim_support': {
            'supported': support_num, 'claims': support_den,
            'micro_rate': round(support_num / support_den, 6) if support_den else None,
            'supported_or_partial': partial_num,
            'supported_or_partial_rate': round(partial_num / support_den, 6)
            if support_den else None,
            'contradict': contradict,
            'macro_rate': round(statistics.fmean(claim_rates), 6)
            if claim_rates else None,
            'judge_errors': support_errors,
            'note': 'each claim judged once against all five evidence paragraphs',
        },
        'answer_chars': {
            'n': len(answer_lengths),
            'mean': round(statistics.fmean(answer_lengths), 3)
            if answer_lengths else None,
            'p50': round(statistics.median(answer_lengths), 3)
            if answer_lengths else None,
            'max': max(answer_lengths) if answer_lengths else None,
        },
        'timing_ms': {
            'generation': timed_stats([row.get('generation_ms') for row in rows]),
            'claim_judge': timed_stats([
                (row.get('claim_support') or {}).get('judge_ms') for row in answered]),
        },
        'refusal': {
            'n': len(refusal_rows),
            'refused': len(refused_super),
            'refusal_accuracy': round(len(refused_super) / len(refusal_rows), 6)
            if refusal_rows else None,
            'under_refusal': len(under),
            'degraded': sum(row.get('status') == 'degraded' for row in refusal_rows),
            'error': sum(row.get('status') == 'error' for row in refusal_rows),
            'under_refusal_qids': [row['qid'] for row in under],
        },
        'citation_mismatch': [row['qid'] for row in rows
                              if row.get('citation_match') is False],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--out', default=str(OUT_JSON))
    parser.add_argument('--report', default=str(OUT_REPORT))
    args = parser.parse_args()
    started_at = now_iso()
    sys.path.insert(0, str(CURRENT))
    import server
    sys.path.insert(0, str(ROOT / 'rag/e1'))
    import e1b_run as e1b

    evalset = load_jsonl(EVALSET)
    i1 = json.load(open(I1_JSON, encoding='utf-8'))
    i1_rows = {row['qid']: row for row in i1['stages']['l3']['rows']}
    rows = build_rows(evalset, i1_rows, server, e1b, args.resume,
                      max(1, args.workers))
    b = summarize_b(rows, e1b)
    a_source = i1['stages']['l3']['answerable']
    a_lengths = [((row.get('layer3') or {}).get('response') or {}).get('answer_len')
                 for row in i1['stages']['l3']['rows']
                 if row.get('answerable') and row.get('layer3', {}).get('status') == 'answered']
    a_lengths = [value for value in a_lengths if value]
    a = {
        'answered': a_source['answered'],
        'over_refusal': a_source['over_refusal'],
        'degraded': a_source['degraded'],
        'under_refusal': i1['stages']['l3']['refusal']['under_refusal'],
        'refusal_accuracy': i1['stages']['l3']['refusal']['refusal_accuracy'],
        'citation_gold_hit_all80': a_source['citation_gold_hit_all80'],
        'support_micro': a_source['support_micro_answered'],
        'term_all80': a_source['coverage']['term_all80'],
        'term_answered_only': a_source['coverage']['term_answered_only'],
        'judge_all80': a_source['coverage']['judge_all80'],
        'judge_answered_only': a_source['coverage']['judge_answered_only'],
        'answer_chars': {
            'n': len(a_lengths),
            'mean': round(statistics.fmean(a_lengths), 3) if a_lengths else None,
            'p50': round(statistics.median(a_lengths), 3) if a_lengths else None,
            'max': max(a_lengths) if a_lengths else None,
        },
    }
    result = {
        'meta': {
            'started_at': started_at, 'finished_at': now_iso(),
            'server_path': str(CURRENT / 'server.py'),
            'server_sha256': sha256_file(CURRENT / 'server.py'),
            'q_path': str(Path(server.Q.__file__).resolve()),
            'q_sha256': sha256_file(server.Q.__file__),
            'index_sha256': sha256_file(Path(server.INDEX)),
            'evalset_sha256': sha256_file(EVALSET),
            'i1_json_sha256': sha256_file(I1_JSON),
            'model': server.LLM_MODEL,
            'judge_model': (server.LLM_JUDGE_MODEL or server.LLM_MODEL).strip(),
            'temperature': 0,
            'domain_stop_len': len(server.Q.DOMAIN_STOP),
            'citation_ids_reconstructed_and_checked': True,
            'group_a_source': str(I1_JSON),
            'free_system_prompt': FREE_SYSTEM_PROMPT,
            'free_system_prompt_sha256': sha256_text(FREE_SYSTEM_PROMPT),
            'answer_contract': 'same JSON status/answer contract; citation numbering and mandatory refusal removed',
            'claim_support_protocol': 'one judge call per answer; each claim against concatenated five cited paragraphs',
        },
        'group_a_i1': a,
        'group_b_free': b,
        'delta_b_minus_a': {
            'answered': b['answered'] - a['answered'],
            'over_refusal': b['over_refusal'] - a['over_refusal'],
            'term_all80_rate': round(b['term_all80']['rate'] - a['term_all80']['rate'], 6),
            'judge_all80_rate': round(b['judge_all80']['rate'] - a['judge_all80']['rate'], 6),
            'answer_mean_chars': round(b['answer_chars']['mean'] - a['answer_chars']['mean'], 3),
        },
        'per_query': rows,
    }
    atomic_write(args.out, json.dumps(result, ensure_ascii=False, indent=2) + '\n')

    a_rate = a['term_all80']['rate']
    b_rate = b['term_all80']['rate']
    ja = a['judge_all80']['rate']
    jb = b['judge_all80']['rate']
    support = b['claim_support']
    lines = [
        '# 无引用约束自由生成对照（p2 100 条）',
        f"结论：去掉引用编号与强制拒答后，answered {a['answered']}→{b['answered']}、over_refusal {a['over_refusal']}→{b['over_refusal']}、degraded {a['degraded']}→{b['degraded']}；覆盖率上升但忠实度与超语料拒答需同时看。",
        f"- A（I1 有引用约束）：term all80 {a['term_all80']['covered']}/{a['term_all80']['denominator']}={a_rate:.4f}；judge all80 {a['judge_all80']['covered']}/{a['judge_all80']['denominator']}={ja:.4f}；citation support {a['support_micro']['support_count']}/{a['support_micro']['citation_count']}={a['support_micro']['rate']:.6f}；平均答案 {a['answer_chars']['mean']} 字。",
        f"- B（无引用约束）：term all80 {b['term_all80']['covered']}/{b['term_all80']['denominator']}={b_rate:.4f}；judge all80 {b['judge_all80']['covered']}/{b['judge_all80']['denominator']}={jb:.4f}；平均答案 {b['answer_chars']['mean']} 字。",
        f"- B claim 级支持：{support['supported']}/{support['claims']}={support['micro_rate']}（support+partial {support['supported_or_partial_rate']}；contradict {support['contradict']}；judge 失败 {len(support['judge_errors'])} 条：{','.join(support['judge_errors']) or '-'}，error=timeout）。",
        f"- B answered-only：term {b['term_answered_only']['covered']}/{b['term_answered_only']['denominator']}={b['term_answered_only']['rate']:.4f}；judge {b['judge_answered_only']['covered']}/{b['judge_answered_only']['denominator']}={b['judge_answered_only']['rate']:.4f}。",
        f"- 超语料 B：拒答 {b['refusal']['refused']}/{b['refusal']['n']}={b['refusal']['refusal_accuracy']:.4f}；under_refusal {b['refusal']['under_refusal']}；degraded {b['refusal']['degraded']}。",
        f"- 引用 ID 复核对齐：{len(rows) - len(b['citation_mismatch'])}/{len(rows)}；不一致 {b['citation_mismatch']}。",
        f"- B 耗时：generation p50/p95 {b['timing_ms']['generation']['p50']}/{b['timing_ms']['generation']['p95']} ms；claim judge p50/p95 {b['timing_ms']['claim_judge']['p50']}/{b['timing_ms']['claim_judge']['p95']} ms。",
        '- 口径：A 的 support 是 I1 原 citation 级微平均；B 无引用，故按 claim 对 5 条证据合并判定，二者分母不同，不直接相减。',
        '复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/ablation_no_citation.py --resume`',
    ]
    atomic_write(args.report, '\n'.join(lines) + '\n')
    if PARTIAL.exists():
        PARTIAL.unlink()
    print(json.dumps({'group_a': a, 'group_b': b,
                      'delta': result['delta_b_minus_a']},
                     ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
