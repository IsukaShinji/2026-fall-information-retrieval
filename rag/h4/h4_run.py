#!/usr/bin/env python3
"""Run one real /ask query and print its observable time/answer fields."""

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def fetch_json(url, timeout):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, json.loads(response.read()), (
                time.perf_counter() - started) * 1000, None
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            body = json.loads(raw)
        except Exception:
            body = {'raw_prefix': raw[:300].decode('utf-8', 'replace')}
        return exc.code, body, (time.perf_counter() - started) * 1000, None
    except Exception as exc:
        return None, None, (time.perf_counter() - started) * 1000, (
            f'{type(exc).__name__}: {exc}')


def _years(citations):
    years = []
    for citation in citations:
        value = citation.get('pub_date') or ''
        years.append(int(value[:4]) if len(value) >= 4 and value[:4].isdigit() else None)
    return years


def run_query(query, qid=None, base_url='http://127.0.0.1:8765', timeout=150.0):
    url = base_url.rstrip('/') + '/ask?' + urllib.parse.urlencode({'q': query})
    http_status, body, client_ms, error = fetch_json(url, timeout)
    body = body or {}
    citations = body.get('citations') or []
    verification = body.get('verification') or {}
    claims = verification.get('claims') or []
    return {
        'qid': qid,
        'query': query,
        'http_status': http_status,
        'client_error': error,
        'client_ms': round(client_ms, 3),
        'status': body.get('status'),
        'reason': body.get('reason'),
        'answer': body.get('answer'),
        'citations': len(citations),
        'pub_dates': [citation.get('pub_date') for citation in citations],
        'top5_years': _years(citations),
        'citation_details': [{
            'n': citation.get('n'),
            'title': citation.get('title'),
            'url': citation.get('url'),
            'pub_date': citation.get('pub_date'),
            'date_source': citation.get('date_source'),
            'date_confidence': citation.get('date_confidence'),
            'validity': citation.get('validity'),
        } for citation in citations],
        'claims': len(claims),
        'generation_ms': body.get('generation_ms'),
        'judge_ms': body.get('judge_ms'),
        'total_ms': body.get('took_ms'),
        'time_intent': body.get('time_intent'),
        'time_changed': body.get('time_changed'),
        'time_reordered': body.get('time_reordered'),
        'time_meta': body.get('time_meta'),
        'verification': verification,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qid', help='optional query id')
    parser.add_argument('--query', required=True, help='exact /ask query text')
    parser.add_argument('--base-url', default='http://127.0.0.1:8765')
    parser.add_argument('--timeout', type=float, default=150.0)
    parser.add_argument('--out', help='optional JSON output path')
    args = parser.parse_args()

    result = run_query(args.query, qid=args.qid, base_url=args.base_url,
                       timeout=args.timeout)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + '.tmp')
        tmp.write_text(text + '\n', encoding='utf-8')
        os.replace(tmp, target)
    print(text)


if __name__ == '__main__':
    main()
