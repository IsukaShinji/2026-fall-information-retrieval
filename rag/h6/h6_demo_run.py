#!/usr/bin/env python3
"""H6: warm the live service, run the eight demo queries, and compare with G2."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT_DIR = PROJECT / 'rag' / 'h6'
G2_PATH = PROJECT / 'rag' / 'g2' / 'demo_run.json'

CASES = [
    (1, 'dev-001', 8765, 'answered', '多引用',
     '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'),
    (2, 'dev-018', 8765, 'answered', 'gold doc miss 但答对',
     '以同等学力申请硕士学位，课程考试有什么要求？'),
    (3, 'test-007', 8765, 'answered', '2021 截止 + 过期 badge',
     '农业经济管理类专业教指委“本科教学质量与教学改革工程”项目的申报截止时间是什么时候？'),
    (4, 'test-010', 8765, 'answered', '历史学年同年份',
     '2013-2014学年第一学期本科生选课的时间安排是什么？'),
    (5, 'dev-019', 8765, 'refused', 'time_sensitive',
     '2030年中国人民大学本科招生简章什么时候发布？'),
    (6, 'dev-024', 8765, 'refused', 'corpus_gap',
     '智能信息检索导论 教学大纲 考核方式'),
    (7, 'dev-004', 8765, 'refused', '已知排序失败 over-refusal',
     '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？'),
    (8, 'dev-001', 8766, 'degraded', '坏 base_url 降级',
     '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'),
]


def get_json(url, timeout):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=timeout) as response:
            body = json.loads(response.read().decode('utf-8'))
            return response.status, body, round((time.perf_counter() - started) * 1000, 3), None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', 'replace')
        try:
            body = json.loads(raw)
        except Exception:
            body = {'raw_prefix': raw[:500]}
        return exc.code, body, round((time.perf_counter() - started) * 1000, 3), None
    except Exception as exc:
        return None, {}, round((time.perf_counter() - started) * 1000, 3), (
            f'{type(exc).__name__}: {exc}')


def search_url(port, query):
    return (f'http://127.0.0.1:{port}/search?' +
            urllib.parse.urlencode({'q': query, 'top': 10}))


def ask_url(port, query):
    return f'http://127.0.0.1:{port}/ask?' + urllib.parse.urlencode({'q': query})


def run_warmup(rounds=3):
    queries = []
    for case in CASES:
        if case[2] == 8765 and case[5] not in queries:
            queries.append(case[5])
    records = []
    for round_index in range(1, rounds + 1):
        started = time.perf_counter()
        ok = True
        for query in queries:
            http_status, body, client_ms, error = get_json(
                search_url(8765, query), timeout=60.0)
            count = len(body.get('results') or [])
            ok = ok and http_status == 200 and count > 0 and error is None
            records.append({
                'round': round_index,
                'query': query,
                'http_status': http_status,
                'results': count,
                'client_ms': client_ms,
                'error': error,
            })
        print(f'warmup round {round_index}: ok={ok} '
              f'ms={round((time.perf_counter() - started) * 1000, 3)}', flush=True)
    return {
        'rounds': rounds,
        'unique_queries': len(queries),
        'requests': len(records),
        'ok': all(row['http_status'] == 200 and row['results'] > 0 and
                  row['error'] is None for row in records),
        'records': records,
    }


def first_pub_date(citations):
    if not citations:
        return None
    return citations[0].get('pub_date')


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    baseline = json.loads(G2_PATH.read_text(encoding='utf-8'))
    baseline_by_index = {item['index']: item for item in baseline['items']}
    warmup = run_warmup(rounds=3)

    rows = []
    for index, qid, port, expected, note, query in CASES:
        http_status, body, client_ms, error = get_json(
            ask_url(port, query), timeout=180.0 if port == 8765 else 60.0)
        citations = body.get('citations') or []
        status = body.get('status')
        reason = body.get('reason')
        base = baseline_by_index[index]
        row = {
            'index': index,
            'qid': qid,
            'port': port,
            'query': query,
            'http_status': http_status,
            'client_error': error,
            'status': status,
            'reason': reason,
            'citations': len(citations),
            'first_pub_date': first_pub_date(citations),
            'took_ms': body.get('took_ms'),
            'client_ms': client_ms,
            'expected_status': expected,
            'expected_match': http_status == 200 and status == expected,
            'terminal': status in ('answered', 'refused', 'degraded'),
            'note': note,
            'g2_status': base.get('status'),
            'g2_reason': base.get('reason'),
            'g2_took_ms': base.get('took_ms'),
            'g2_citations': base.get('citations'),
            'status_match_g2': status == base.get('status'),
            'took_delta_ms': (round(body['took_ms'] - base['took_ms'], 3)
                              if isinstance(body.get('took_ms'), (int, float)) and
                              isinstance(base.get('took_ms'), (int, float)) else None),
        }
        rows.append(row)
        print(f"[{index}/8] {qid}@{port} {status} reason={reason} "
              f"cites={len(citations)} first={row['first_pub_date']} "
              f"took={row['took_ms']} g2={row['g2_status']}", flush=True)

    status_differences = [{
        'index': row['index'],
        'qid': row['qid'],
        'g2_status': row['g2_status'],
        'h6_status': row['status'],
        'g2_reason': row['g2_reason'],
        'h6_reason': row['reason'],
    } for row in rows if not row['status_match_g2']]

    payload = {
        'run_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'port_main': 8765,
        'port_degraded': 8766,
        'warmup': {key: value for key, value in warmup.items() if key != 'records'},
        'warmup_records': warmup['records'],
        'items': rows,
        'ran': len(rows),
        'all_terminal': all(row['terminal'] for row in rows),
        'all_expected': all(row['expected_match'] for row in rows),
        'status_differences': status_differences,
        'g2_path': str(G2_PATH.relative_to(PROJECT)),
        'verdict': ('PASS' if len(rows) == 8 and
                    all(row['terminal'] for row in rows) and
                    all(row['expected_match'] for row in rows) else 'FAIL'),
        'explanation_policy': 'status differences must be explained in demo_final.md; latency deltas are recorded only',
    }
    out_json = OUT_DIR / 'demo_final.json'
    tmp_json = out_json.with_suffix('.json.tmp')
    tmp_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8')
    os.replace(tmp_json, out_json)

    lines = [
        '# H6 demo final',
        '',
        f"- run_at: `{payload['run_at']}`",
        f"- warmup: `3` rounds x `{warmup['unique_queries']}` `/search` queries; "
        f"requests `{warmup['requests']}`; ok `{str(warmup['ok']).lower()}`",
        f"- verdict: `{payload['verdict']}`; all_terminal `{str(payload['all_terminal']).lower()}`; "
        f"all_expected `{str(payload['all_expected']).lower()}`",
        '',
        '| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |',
        '|---:|---|---:|---|---|---:|---|---:|---|---:|---:|',
    ]
    for row in rows:
        lines.append(
            f"| {row['index']} | {row['qid']} | {row['port']} | {row['status']} | "
            f"{row['reason']} | {row['citations']} | {row['first_pub_date']} | "
            f"{row['took_ms']} | {row['g2_status']} | {row['g2_took_ms']} | "
            f"{row['took_delta_ms']} |")
    lines.extend(['', '## Status comparison', ''])
    if status_differences:
        for diff in status_differences:
            lines.append(
                f"- `{diff['qid']}`: G2 `{diff['g2_status']}/{diff['g2_reason']}` -> "
                f"H6 `{diff['h6_status']}/{diff['h6_reason']}`; explanation pending.")
    else:
        lines.append('- `8/8` statuses match G2; no status difference.')
    lines.extend([
        '',
        '## Reproduction',
        '',
        '```bash',
        '~/search3_venv/bin/python rag/h6/h6_demo_run.py',
        '```',
        '',
    ])
    out_md = OUT_DIR / 'demo_final.md'
    tmp_md = out_md.with_suffix('.md.tmp')
    tmp_md.write_text('\n'.join(lines), encoding='utf-8')
    os.replace(tmp_md, out_md)
    print(json.dumps({'verdict': payload['verdict'], 'ran': payload['ran'],
                      'all_terminal': payload['all_terminal'],
                      'status_differences': len(status_differences)},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
