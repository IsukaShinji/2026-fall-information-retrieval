#!/usr/bin/env python3
"""H18: live /page and /archive acceptance checks; writes h18_links.json."""

import http.client
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT = PROJECT / 'rag/h18'
ART = '01ac9e54030043d3d56ab9ef8685b70383fa01d5'
CMST = 'e2501a34072a017b4e7889afa1e9b30d5843d229'
NOBODY = 'c3d81c82e0356104cce732c1b1ef5ce25fb25df3'


def get(path):
    conn = http.client.HTTPConnection('127.0.0.1', 8765, timeout=15)
    conn.request('GET', path)
    resp = conn.getresponse()
    body = resp.read()
    headers = {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    return resp.status, headers, body


def page_case(sha1=None, url=None):
    params = {}
    if sha1 is not None:
        params['sha1'] = sha1
    if url is not None:
        params['url'] = url
    status, headers, body = get('/page?' + urlencode(params))
    return {'http': status, 'location': headers.get('location'),
            'bytes': len(body)}


def archive_case(sha1):
    status, headers, body = get('/archive?' + urlencode({'sha1': sha1}))
    text = body.decode('utf-8', 'replace')
    title = re.search(r'<h1>(.*?)</h1>', text, re.S)
    return {'http': status,
            'content_type': headers.get('content-type'),
            'bytes': len(body),
            'has_archive_note': '原站不可用，以下是本地存档' in text,
            'has_nobody_note': '该页原站无可提取正文' in text,
            'title': re.sub(r'<[^>]+>', '', title.group(1)) if title else None}


def main():
    html = (PROJECT / 'rag/current/static/index.html').read_text(encoding='utf-8')
    frontend = {
        'search_title_uses_page_sha1':
            "title.append(linkTitle(item, '', true));" in html,
        'search_card_has_archive_link':
            "archive.href = '/archive?sha1='" in html,
        'qa_source_card_keeps_url_param':
            "linkTitle(item, 'source-title', true, true)" in html,
    }
    cases = {
        'page_url_only': page_case(url='https://example.com'),
        'page_art': page_case(sha1=ART),
        'page_art_with_url': page_case(sha1=ART, url='https://example.com'),
        'page_cmst': page_case(sha1=CMST),
        'page_unknown': page_case(sha1='0' * 40),
        'archive_art': archive_case(ART),
        'archive_nobody': archive_case(NOBODY),
    }
    probe = json.loads((OUT / 'h18_probe_test.json').read_text(encoding='utf-8'))
    regression = json.loads((OUT / 'h18_regress.json').read_text(encoding='utf-8'))
    ui_path = OUT / 'h18_ui.json'
    ui = (json.loads(ui_path.read_text(encoding='utf-8'))
          if ui_path.exists() else {})
    checks = {
        'url_only_400': cases['page_url_only']['http'] == 400,
        'art_falls_to_archive': (cases['page_art']['http'] == 302 and
                                 (cases['page_art']['location'] or '').startswith('/archive?sha1=')),
        'url_param_not_trusted': (cases['page_art_with_url']['location'] or '').startswith('/archive?sha1='),
        'cmst_goes_online': cases['page_cmst']['http'] == 302 and
                            (cases['page_cmst']['location'] or '').startswith('https://cmst.ruc.edu.cn/'),
        'unknown_404': cases['page_unknown']['http'] == 404,
        'nobody_200_html': (cases['archive_nobody']['http'] == 200 and
                            'text/html' in (cases['archive_nobody']['content_type'] or '') and
                            cases['archive_nobody']['has_nobody_note']),
        'probe_pass': bool(probe.get('pass')),
        'frontend_pass': all(frontend.values()),
        'ui_edge_pass': bool(ui.get('pass')),
        'regression_pass': bool(regression.get('pass')),
    }
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'version': 'h17-20261125',
        'policy': {'page_input': 'sha1 only; url parameter is ignored',
                   'allowed_hosts': ['ruc.edu.cn', '*.ruc.edu.cn'],
                   'head_timeout_s': 2,
                   'head_fallback_get_on': [405, 501],
                   'cache_ttl_online_s': 600,
                   'cache_ttl_offline_s': 60},
        'cases': cases,
        'frontend': frontend,
        'ui_edge': ui,
        'probe_test': probe,
        'regression': regression,
        'checks': checks,
        'pass': all(checks.values()),
    }
    tmp = OUT / 'h18_links.json.tmp'
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT / 'h18_links.json')
    print(json.dumps({'pass': payload['pass'], 'checks': checks,
                      'cases': cases}, ensure_ascii=False))


if __name__ == '__main__':
    main()
