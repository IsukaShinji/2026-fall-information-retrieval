#!/usr/bin/env python3
"""H20: repeat two /ask queries and record status/citations/claims."""

import argparse
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone


FULL = '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'
SHORT = '东方女子学堂招生简章'


def ask(base_url, query, timeout):
    url = base_url.rstrip('/') + '/ask?' + urllib.parse.urlencode({'q': query})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            raw = response.read().decode('utf-8')
            http_status = response.status
    except Exception as exc:
        return {
            'http_status': None,
            'client_error': f'{type(exc).__name__}: {exc}',
            'elapsed_ms': round((time.perf_counter() - started) * 1000, 3),
        }
    elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
    try:
        payload = json.loads(raw)
    except Exception as exc:
        return {
            'http_status': http_status,
            'client_error': f'json: {exc}',
            'raw_head': raw[:500],
            'elapsed_ms': elapsed_ms,
        }

    verification = payload.get('verification') or {}
    claims = verification.get('claims') or []
    citations = payload.get('citations') or []
    return {
        'http_status': http_status,
        'status': payload.get('status'),
        'reason': payload.get('reason'),
        'citations': len(citations),
        'claims': len(claims),
        'unsupported_claim_ids': verification.get('unsupported_claim_ids') or [],
        'citation_support_rate': verification.get('citation_support_rate'),
        'answer_chars': len(payload.get('answer') or ''),
        'answer': payload.get('answer'),
        'claim_texts': [claim.get('text') for claim in claims],
        'claim_citations': [
            {
                'claim_id': claim.get('claim_id'),
                'text': claim.get('text'),
                'citation_nums': claim.get('citation_nums'),
                'supported': claim.get('supported'),
            }
            for claim in claims
        ],
        'citation_details': [
            {
                'n': index + 1,
                'title': citation.get('title'),
                'url': citation.get('url'),
                'pub_date': citation.get('pub_date'),
                'validity': citation.get('validity'),
            }
            for index, citation in enumerate(citations)
        ],
        'generation_ms': payload.get('generation_ms'),
        'judge_ms': payload.get('judge_ms'),
        'took_ms': payload.get('took_ms'),
        'model': payload.get('model'),
        'judge_model': payload.get('judge_model'),
        'self_judge': payload.get('self_judge'),
        'judge_independence': payload.get('judge_independence'),
        'time_intent': payload.get('time_intent'),
        'time_changed': payload.get('time_changed'),
        'verification': verification,
        'elapsed_ms': elapsed_ms,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:8765')
    parser.add_argument('--out', default=os.path.join(os.path.dirname(__file__), 'h20_repeat.json'))
    parser.add_argument('--timeout', type=float, default=180.0)
    args = parser.parse_args()

    runs = []
    for case, query in (('short', SHORT), ('full', FULL)):
        for run in range(1, 6):
            print(f'{case} {run}/5 ...', flush=True)
            result = ask(args.base_url, query, args.timeout)
            result.update({'case': case, 'run': run, 'query': query})
            runs.append(result)
            print(
                f"  {result.get('status')} reason={result.get('reason')} "
                f"cites={result.get('citations')} claims={result.get('claims')} "
                f"unsupported={len(result.get('unsupported_claim_ids') or [])} "
                f"ms={result.get('elapsed_ms')}",
                flush=True,
            )

    summary = {}
    for case in ('short', 'full'):
        selected = [item for item in runs if item['case'] == case]
        statuses = sorted({item.get('status') for item in selected}, key=str)
        reasons = sorted({item.get('reason') for item in selected}, key=str)
        summary[case] = {
            'runs': len(selected),
            'status_counts': {status: sum(1 for item in selected if item.get('status') == status) for status in statuses},
            'reason_counts': {reason: sum(1 for item in selected if item.get('reason') == reason) for reason in reasons},
            'unsupported_runs': sum(1 for item in selected if item.get('unsupported_claim_ids')),
            'claims': [item.get('claims') for item in selected],
            'citations': [item.get('citations') for item in selected],
        }

    document = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server': args.base_url,
        'queries': {'short': SHORT, 'full': FULL},
        'sampling': {'temperature': 0, 'top_p': None, 'seed': None, 'source': 'rag/current/server.py:call_llm'},
        'runs': runs,
        'summary': summary,
    }
    tmp = args.out + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    os.replace(tmp, args.out)
    print('WROTE', args.out, os.path.getsize(args.out))


if __name__ == '__main__':
    main()
