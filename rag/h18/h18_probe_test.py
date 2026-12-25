#!/usr/bin/env python3
"""H18: local HEAD 405/501 fallback and probe-cache TTL checks."""

import importlib.util
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h18/h18_probe_test.json'

os.environ['no_proxy'] = '127.0.0.1,localhost'
os.environ['NO_PROXY'] = '127.0.0.1,localhost'


def load_server():
    spec = importlib.util.spec_from_file_location('h18_server', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h18_server'] = module
    spec.loader.exec_module(module)
    return module


def serve(head_status, get_status):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_HEAD(self):
            self.send_response(head_status)
            self.end_headers()

        def do_GET(self):
            self.send_response(get_status)
            self.end_headers()
            if get_status == 200:
                self.wfile.write(b'ok')

    httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def ttl_for(module, url):
    expiry, _online = module.PAGE_CACHE[url]
    return round(expiry - time.time(), 3)


def main():
    srv = load_server()
    results = []
    for label, head_status, get_status, expected in [
        ('head_405_get_200', 405, 200, True),
        ('head_501_get_200', 501, 200, True),
        ('head_405_get_404', 405, 404, False),
        ('head_200', 200, 200, True),
    ]:
        httpd, port = serve(head_status, get_status)
        url = f'http://127.0.0.1:{port}/{label}'
        try:
            online = srv.probe_online(url)
            ttl = ttl_for(srv, url)
        finally:
            httpd.shutdown()
        results.append({'case': label, 'online': online, 'expected': expected,
                        'ttl_s': ttl,
                        'pass': online is expected and
                        (ttl > 500 if online else ttl <= 61)})
    allow = [
        ('example.com', 'https://example.com', False),
        ('ruc.edu.cn', 'https://ruc.edu.cn', True),
        ('art.ruc.edu.cn', 'https://art.ruc.edu.cn/a', True),
        ('uppercase_trailing_dot', 'https://ART.RUC.EDU.CN./a', True),
        ('evilruc.edu.cn', 'https://evilruc.edu.cn/a', False),
        ('ruc.edu.cn.evil.com', 'https://ruc.edu.cn.evil.com/a', False),
    ]
    allow_results = [{'case': name, 'url': url,
                      'allowed': srv.page_url_allowed(url),
                      'expected': expected,
                      'pass': srv.page_url_allowed(url) is expected}
                     for name, url, expected in allow]
    payload = {'probe_cases': results, 'allow_cases': allow_results,
               'pass': all(x['pass'] for x in results + allow_results)}
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    tmp.replace(OUT)
    print(json.dumps({'pass': payload['pass'], 'probe': results,
                      'allow': allow_results}, ensure_ascii=False))


if __name__ == '__main__':
    main()
