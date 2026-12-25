#!/usr/bin/env python3
"""H19: full-query vs short-query comparison and no-body archive check."""

import http.client
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/h19')
FULL = '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？'
SHORT = '东方女子学堂招生简章'
NOBODY = 'c3d81c82e0356104cce732c1b1ef5ce25fb25df3'


def ask(query):
    url = 'http://127.0.0.1:8765/ask?' + urllib.parse.urlencode({'q': query})
    with urllib.request.urlopen(url, timeout=180) as resp:
        data = json.loads(resp.read().decode())
    citations = data.get('citations') or []
    claims = (data.get('verification') or {}).get('claims') or []
    return {
        'query': query,
        'status': data.get('status'),
        'reason': data.get('reason'),
        'citations': len(citations),
        'claims': len(claims),
        'answer_chars': len(data.get('answer') or ''),
        'citation_details': [{
            'n': item.get('n'),
            'title': item.get('title'),
            'url': item.get('url'),
            'pub_date': item.get('pub_date'),
            'year': (item.get('pub_date') or '')[:4] or None,
        } for item in citations[:5]],
        'claim_texts': [item.get('text') for item in claims[:8]],
    }


def no_body():
    conn = http.client.HTTPConnection('127.0.0.1', 8765, timeout=15)
    conn.request('GET', '/archive?' + urllib.parse.urlencode({'sha1': NOBODY}))
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    text = body.decode('utf-8', 'replace')
    return {'http': resp.status,
            'content_type': resp.getheader('Content-Type'),
            'bytes': len(body),
            'has_nobody_note': '该页原站无可提取正文' in text,
            'has_title': '清史国际' in text}


def main():
    full = ask(FULL)
    short = ask(SHORT)
    archive = no_body()
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_version': 'h17-20261125',
        'full_query': full,
        'short_query': short,
        'no_body_archive': archive,
        'checks': {
            'full_answered_5_3': full['status'] == 'answered' and
                                 full['citations'] == 5 and full['claims'] == 3,
            'short_has_comparison': short['status'] is not None and
                                    short['citations'] > 0,
            'no_body_200': archive['http'] == 200 and archive['has_nobody_note'],
        },
        'known_boundary': '短 query 缺意图时召回漂移：短 query 第 3–5 条落到清史研究所页面，'
                          '完整 query 仍为艺术学院 5 条证据。',
    }
    payload['pass'] = all(payload['checks'].values())
    tmp = OUT / 'h19_query_compare.json.tmp'
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT / 'h19_query_compare.json')
    print(json.dumps({'pass': payload['pass'],
                      'full': {k: full[k] for k in ('status', 'citations', 'claims')},
                      'short': {k: short[k] for k in ('status', 'citations', 'claims')},
                      'short_titles': [x['title'] for x in short['citation_details']],
                      'no_body': archive}, ensure_ascii=False))


if __name__ == '__main__':
    main()
