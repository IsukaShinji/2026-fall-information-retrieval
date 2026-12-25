#!/usr/bin/env python3
"""#2: one strict second chance for generator_insufficient via R.select offset 5."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import statistics
import sys
import threading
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
OUT_JSON = ANSWER / 'exp2_refusal_retry.json'
OUT_REPORT = ANSWER / 'exp2_refusal_retry_report.md'
PARTIAL = ANSWER / '.exp2_refusal_retry.partial.jsonl'
ENV_FILE = Path.home() / '.config/rag_llm.env'
FOCUS_QIDS = ('p2-006', 'p2-008', 'p2-027', 'p2-028', 'p2-048', 'p2-075')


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

TLS = threading.local()
ORIGINAL_SELECT = server.R.select


def offset_select(scored, topk=5, cap=2):
    offset = int(getattr(TLS, 'offset', 0) or 0)
    if offset <= 0:
        return ORIGINAL_SELECT(scored, topk=topk, cap=cap)
    selected = ORIGINAL_SELECT(scored, topk=topk + offset, cap=cap)
    return selected[offset:]


server.R.select = offset_select


def retrieve_with_offset(query, offset):
    TLS.offset = int(offset)
    try:
        return server.retrieve_for_ask(query)
    finally:
        TLS.offset = 0


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_jsonl(path):
    with open(path, encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def atomic_write(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def compact_citations(citations):
    keys = ('n', 'para_id', 'sha1', 'url', 'title', 'pub_date')
    return [{key: citation.get(key) for key in keys} for citation in citations]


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


def run_ask_round(query, citations):
    started = time.perf_counter()
    if not citations:
        return {
            'status': 'refused', 'reason': 'generator_insufficient',
            'reason_detail': 'no_evidence', 'answer': None,
            'generated_answer': None, 'raw_response': None,
            'generation_ms': 0.0, 'judge_ms': 0.0, 'took_ms': 0.0,
            'claim_count': 0, 'citation_count': 0, 'support_count': 0,
            'citation_support_rate': None, 'verification': None,
            'attempts': [],
        }
    try:
        content, error, attempts = server.call_llm_with_attempts(
            server.build_ask_messages(query, citations), retries=1)
    except Exception as exc:
        elapsed = round((time.perf_counter() - started) * 1000, 3)
        return {
            'status': 'degraded', 'reason': f'{type(exc).__name__}: {exc}',
            'answer': None, 'generated_answer': None, 'raw_response': None,
            'generation_ms': elapsed, 'judge_ms': 0.0, 'took_ms': elapsed,
            'claim_count': 0, 'citation_count': 0, 'support_count': 0,
            'citation_support_rate': None, 'verification': None,
            'attempts': [],
        }
    generation_ms = round((time.perf_counter() - started) * 1000, 3)
    if error:
        return {
            'status': 'degraded', 'reason': error, 'answer': None,
            'generated_answer': None, 'raw_response': content,
            'generation_ms': generation_ms, 'judge_ms': 0.0,
            'took_ms': generation_ms, 'claim_count': 0,
            'citation_count': 0, 'support_count': 0,
            'citation_support_rate': None, 'verification': None,
            'attempts': attempts,
        }
    classified = server.classify_generated_answer(content, len(citations))
    base = {
        'generated_answer': classified.get('answer'), 'raw_response': content,
        'generation_ms': generation_ms, 'judge_ms': 0.0,
        'attempts': attempts,
    }
    if classified['status'] != 'answered':
        base.update({
            'status': classified['status'], 'reason': classified['reason'],
            'answer': None, 'claim_count': 0, 'citation_count': 0,
            'support_count': 0, 'citation_support_rate': None,
            'verification': None, 'took_ms': generation_ms,
        })
        return base
    started = time.perf_counter()
    verdict = server.verify_answer(classified['answer'], citations)
    judge_ms = round((time.perf_counter() - started) * 1000, 3)
    if not verdict['ok']:
        status, reason = 'degraded', verdict.get('reason')
    else:
        status, reason = verdict.get('status'), verdict.get('reason')
    verification = verdict.get('verification') or {}
    base.update({
        'status': status, 'reason': reason,
        'answer': classified['answer'] if status == 'answered' else None,
        'judge_ms': judge_ms, 'took_ms': round(generation_ms + judge_ms, 3),
        'claim_count': len(verification.get('claims') or []),
        'citation_count': verification.get('citation_count', 0),
        'support_count': verification.get('support_count', 0),
        'citation_support_rate': verification.get('citation_support_rate'),
        'verification': verification,
    })
    return base


def process_item(item, i1_row, citations_first, identity_ok, server):
    expected = [citation['para_id'] for citation in
                ((i1_row.get('layer3') or {}).get('response') or {}).get(
                    'citations', [])]
    first_ids = [citation['para_id'] for citation in citations_first]
    row = {
        'qid': item['qid'], 'query': item['query'], 'category': item['category'],
        'answerable': bool(item['answerable']),
        'expected_citation_para_ids': expected,
        'first_citation_para_ids': first_ids,
        'citation_match': first_ids == expected,
        'offset0_identity': identity_ok,
        'first_citations': compact_citations(citations_first),
    }
    try:
        first = run_ask_round(item['query'], citations_first)
        row['first'] = first
        trigger = (first.get('status') == 'refused' and
                   first.get('reason') == 'generator_insufficient')
        row['second_triggered'] = trigger
        row['second'] = None
        final = first
        if trigger:
            started = time.perf_counter()
            citations_second, *_ = retrieve_with_offset(item['query'], 5)
            retrieval_ms = round((time.perf_counter() - started) * 1000, 3)
            second_ids = [citation['para_id'] for citation in citations_second]
            overlap = len(set(first_ids) & set(second_ids))
            second_meta = {
                'offset': 5, 'retrieval_ms': retrieval_ms,
                'retrieved_citation_count': len(citations_second),
                'citation_para_ids': second_ids,
                'overlap_with_first': overlap,
                'citations': compact_citations(citations_second),
            }
            second = run_ask_round(item['query'], citations_second)
            second_meta.update(second)
            row['second'] = second_meta
            final = second
        row['final_status'] = final.get('status')
        row['final_reason'] = final.get('reason')
        row['recovered'] = bool(trigger and final.get('status') == 'answered')
        row['under_refusal'] = bool(not item['answerable'] and
                                    final.get('status') == 'answered')
    except Exception as exc:
        row.update({'status': 'error', 'final_status': 'error',
                    'final_reason': 'exception',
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
                               citations_by_qid[item['qid']], True, server): item
                   for item in pending}
        for future in concurrent.futures.as_completed(futures):
            item = futures[future]
            try:
                row = future.result()
            except Exception as exc:
                row = {'qid': item['qid'], 'query': item['query'],
                       'category': item['category'],
                       'answerable': bool(item['answerable']),
                       'final_status': 'error', 'final_reason': 'future_exception',
                       'error': f'{type(exc).__name__}: {exc}'}
            completed[item['qid']] = row
            done += 1
            atomic_write(PARTIAL, ''.join(
                json.dumps(value, ensure_ascii=False) + '\n'
                for value in completed.values()))
            second = row.get('second') or {}
            retrieved = second.get('retrieved_citation_count')
            if retrieved is None:
                retrieved = len(second.get('citation_para_ids') or [])
            print(f"[{done:03d}/{len(evalset)}] {item['qid']} "
                  f"first={((row.get('first') or {}).get('status'))}/"
                  f"{((row.get('first') or {}).get('reason'))} "
                  f"trigger={row.get('second_triggered')} "
                  f"final={row.get('final_status')}/{row.get('final_reason')} "
                  f"second_cites={retrieved}", flush=True)
    return [completed[item['qid']] for item in evalset]


def summarize(rows, i1_rows):
    first_status = Counter()
    final_status = Counter()
    first_support_num = first_support_den = 0
    final_support_num = final_support_den = 0
    first_claims = final_claims = 0
    first_judge_ms, second_judge_ms = [], []
    triggered = []
    recovered = []
    under = []
    second_citation_counts = []
    second_overlaps = []
    final_degraded = []
    for row in rows:
        first = row.get('first') or {}
        status = first.get('status')
        reason = first.get('reason') or ''
        first_status[f'{status}:{reason}' if reason else status] += 1
        first_claims += first.get('claim_count', 0)
        if status == 'answered':
            first_support_num += first.get('support_count', 0)
            first_support_den += first.get('citation_count', 0)
        if first.get('judge_ms') is not None:
            first_judge_ms.append(first['judge_ms'])
        final = row.get('second') or first
        fstatus = final.get('status')
        freason = final.get('reason') or ''
        final_status[f'{fstatus}:{freason}' if freason else fstatus] += 1
        final_claims += final.get('claim_count', 0)
        if fstatus == 'answered':
            final_support_num += final.get('support_count', 0)
            final_support_den += final.get('citation_count', 0)
        if row.get('second'):
            triggered.append(row['qid'])
            second_citation_counts.append(
                row['second'].get('retrieved_citation_count',
                                  len(row['second'].get('citation_para_ids') or [])))
            second_overlaps.append(row['second'].get('overlap_with_first', 0))
            if row['second'].get('judge_ms') is not None:
                second_judge_ms.append(row['second']['judge_ms'])
        if row.get('recovered'):
            recovered.append(row['qid'])
        if row.get('under_refusal'):
            under.append(row['qid'])
        if fstatus == 'degraded':
            final_degraded.append(row['qid'])
    triggered_answerable = [qid for qid in triggered
                            if next(row for row in rows if row['qid'] == qid)['answerable']]
    triggered_superset = [qid for qid in triggered if qid not in triggered_answerable]
    first_answered = int(first_status.get('answered', 0))
    final_answered = int(final_status.get('answered', 0))
    first_support_rate = (round(first_support_num / first_support_den, 6)
                          if first_support_den else 0.0)
    final_support_rate = (round(final_support_num / final_support_den, 6)
                          if final_support_den else 0.0)
    i1_degraded = {qid for qid, row in i1_rows.items()
                   if (row.get('layer3') or {}).get('status') == 'degraded'}
    new_degraded = [qid for qid in final_degraded if qid not in i1_degraded]
    i1_status = Counter()
    for row in i1_rows.values():
        status = (row.get('layer3') or {}).get('status')
        reason = (row.get('layer3') or {}).get('reason') or ''
        i1_status[f'{status}:{reason}' if reason else str(status)] += 1
    hard = {
        'under_refusal_zero': not under,
        'new_degraded_le_1': len(new_degraded) <= 1,
        'citation_support_ge_0.9805': final_support_rate >= 0.9805,
    }
    hard['pass'] = all(hard.values())
    focus = []
    for qid in FOCUS_QIDS:
        row = next(row for row in rows if row['qid'] == qid)
        first = row.get('first') or {}
        second = row.get('second') or {}
        focus.append({
            'qid': qid,
            'first_status': first.get('status'),
            'first_reason': first.get('reason'),
            'triggered': row.get('second_triggered'),
            'second_status': second.get('status'),
            'second_reason': second.get('reason'),
            'second_citation_count': second.get(
                'retrieved_citation_count', len(second.get('citation_para_ids') or [])),
            'recovered': row.get('recovered'),
        })
    return {
        'citation_identity': {'offset0_matched': sum(row.get('citation_match') is True
                                                     for row in rows), 'n': len(rows)},
        'first': {
            'status_breakdown': dict(sorted(first_status.items())),
            'i1_status_breakdown': dict(sorted(i1_status.items())),
            'answered': first_answered,
            'claims_total': first_claims,
            'support': {'support_count': first_support_num,
                        'citation_count': first_support_den,
                        'rate': first_support_rate},
            'judge_ms': timed_stats(first_judge_ms),
        },
        'second': {
            'triggered_total': len(triggered),
            'triggered_answerable': triggered_answerable,
            'triggered_superset': triggered_superset,
            'recovered': recovered,
            'recovered_count': len(recovered),
            'second_citation_count_distribution': dict(sorted(Counter(
                second_citation_counts).items())),
            'overlap_distribution': dict(sorted(Counter(second_overlaps).items())),
            'judge_ms': timed_stats(second_judge_ms),
        },
        'final': {
            'status_breakdown': dict(sorted(final_status.items())),
            'answered': final_answered,
            'answered_net_change': final_answered - first_answered,
            'claims_total': final_claims,
            'support': {'support_count': final_support_num,
                        'citation_count': final_support_den,
                        'rate': final_support_rate},
            'under_refusal': len(under), 'under_refusal_qids': under,
            'degraded_qids': final_degraded,
            'new_degraded_vs_i1': new_degraded,
        },
        'focus_qids': focus,
        'hard_gates': hard,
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
        citations, *_ = retrieve_with_offset(item['query'], 0)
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
        print(json.dumps({'status': 'stopped_offset0_mismatch',
                          'mismatches': mismatches}, ensure_ascii=False, indent=2))
        raise SystemExit(2)
    rows = build_rows(evalset, i1_rows, citations_by_qid, args.resume,
                      max(1, args.workers))
    summary = summarize(rows, i1_rows)
    result = {
        'meta': {
            'experiment': '#2 strict second chance for generator_insufficient',
            'started_at': started_at, 'finished_at': now_iso(),
            'server_sha256': sha256_file(CURRENT / 'server.py'),
            'q_sha256': sha256_file(Path(server.Q.__file__)),
            'index_sha256': sha256_file(Path(server.INDEX)),
            'evalset_sha256': sha256_file(EVALSET),
            'i1_json_sha256': sha256_file(I1_JSON),
            'model': server.LLM_MODEL,
            'judge_model': (server.LLM_JUDGE_MODEL or server.LLM_MODEL).strip(),
            'temperature': 0, 'workers': args.workers,
            'retrieval_scheme': 'A: thread-local wrapper around R.select, offset 0/5',
            'offset0_identity': '100/100 versus i1_phaseb.json',
            'offset5_scope': 'only first.status=refused and first.reason=generator_insufficient',
        },
        'substeps': {
            '2.0': 'independent script/process; dynamic server import; workers=4; resume checkpoints',
            '2.1': 'all 100 run normal retrieve/build_ask_messages/call retries=1/verify_answer',
            '2.2': 'strict trigger: refused + generator_insufficient only',
            '2.3': 'scheme A R.select offset 0 identity then offset 5; record overlap and citation count',
            '2.4': 'report trigger split, recoveries, net answered, superset under_refusal',
        },
        'summary': summary,
        'per_query': rows,
    }
    atomic_write(OUT_JSON, json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    s = summary
    hard = s['hard_gates']
    verdict = '值得进一步核验' if hard['pass'] else '不值得合入（硬门未过）'
    degraded_detail = [
        {'qid': row['qid'],
         'judge_error': (((row.get('first') or {}).get('verification') or {}).get('judge_error'))}
        for row in rows if (row.get('first') or {}).get('status') == 'degraded'
    ]
    focus = '；'.join(
        f"{item['qid']} {item['first_status']}/{item['first_reason']}→"
        f"{item['second_status'] or '-'}/{item['second_reason'] or '-'}"
        for item in s['focus_qids'])
    lines = [
        '# #2 拒答二次机会（窄扩池 6–10）',
        f"结论：{verdict}；首轮 answered {s['first']['answered']}/100，二轮挽回 {s['second']['recovered_count']}，最终 under_refusal {s['final']['under_refusal']}，final support {s['final']['support']['support_count']}/{s['final']['support']['citation_count']}={s['final']['support']['rate']:.6f}。",
        f"- 2.3 偏移 0 恒等：{s['citation_identity']['offset0_matched']}/{s['citation_identity']['n']}；不成立即停，未启用方案 B。",
        f"- 2.1 首轮：{s['first']['status_breakdown']}；claims {s['first']['claims_total']}；support {s['first']['support']['support_count']}/{s['first']['support']['citation_count']}={s['first']['support']['rate']:.6f}；judge ms {s['first']['judge_ms']}。",
        f"- 2.2 触发：{s['second']['triggered_total']} 条；可答 {len(s['second']['triggered_answerable'])} {s['second']['triggered_answerable']}；超语料 {len(s['second']['triggered_superset'])} {s['second']['triggered_superset']}。",
        f"- 2.3 二轮取段：引用数分布 {s['second']['second_citation_count_distribution']}；与首轮 para_id 重叠分布 {s['second']['overlap_distribution']}；二轮 judge ms {s['second']['judge_ms']}。",
        f"- 2.4 挽回：{s['second']['recovered']}；final answered {s['final']['answered']}（净 +{s['final']['answered_net_change']}）；最终状态 {s['final']['status_breakdown']}。",
        f"- 重点 qid：{focus}。",
        f"- 超语料 under_refusal：{s['final']['under_refusal']} {s['final']['under_refusal_qids']}；degraded {degraded_detail}，新于 I1 {s['final']['new_degraded_vs_i1']}。",
        f"- 硬门：under=0 {hard['under_refusal_zero']}；new degraded≤1 {hard['new_degraded_le_1']}；support≥0.9805 {hard['citation_support_ge_0.9805']}；总判 {hard['pass']}。",
        '复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/exp2_refusal_retry.py --resume --workers 4`',
    ]
    atomic_write(OUT_REPORT, '\n'.join(lines) + '\n')
    if PARTIAL.exists():
        PARTIAL.unlink()
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    try:
        main()
    finally:
        server.R.select = ORIGINAL_SELECT
