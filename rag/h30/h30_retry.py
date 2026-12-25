#!/usr/bin/env python3
"""H30: verify generation retries once while judge never retries."""

import argparse
import importlib.util
import json
import os
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
OUT = PROJECT / 'rag/h30/h30_retry.json'
QUERY = '2013-2014学年第一学期本科生选课的时间安排是什么？'


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h30', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h30'] = module
    spec.loader.exec_module(module)
    return module


class MockHandler(BaseHTTPRequestHandler):
    counts = {}
    statuses = {}

    def do_POST(self):
        name = self.path.split('/')[1]
        MockHandler.counts[name] = MockHandler.counts.get(name, 0) + 1
        if name == 'always500':
            status = 500
        elif name == 'ok':
            status = 200
        else:
            status = 500 if MockHandler.counts[name] == 1 else 200
        MockHandler.statuses.setdefault(name, []).append(status)
        self.send_response(status)
        body = (b'{"choices":[{"message":{"content":"mock-ok"}}]}'
                if status == 200 else b'{"error":"mock"}')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return


def write_json(payload):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)


def read_new_jsonl(path, offset):
    if not path.exists():
        return [], offset
    with open(path, encoding='utf-8') as handle:
        handle.seek(offset)
        lines = handle.readlines()
        return [json.loads(line) for line in lines if line.strip()], handle.tell()


def run_live(server):
    query = urllib.parse.quote(QUERY)
    url = f'http://127.0.0.1:8765/ask?q={query}'
    log_path = Path(server.LOG_PATH).expanduser()
    offset = log_path.stat().st_size if log_path.exists() else 0
    started = time.perf_counter()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=180) as response:
        body = json.loads(response.read().decode('utf-8'))
    client_ms = round((time.perf_counter() - started) * 1000, 3)
    records, _ = read_new_jsonl(log_path, offset)
    logs = [row for row in records if row.get('path', '').startswith('/ask')]
    log = logs[-1] if logs else {}
    verification = body.get('verification') or {}
    judge_attempts = (body.get('judge_attempts') or
                      verification.get('judge_attempts') or
                      log.get('judge_attempts') or [])
    generation_attempts = (body.get('generation_attempts') or
                           log.get('generation_attempts') or [])
    return {
        'query': QUERY,
        'client_ms': client_ms,
        'status': body.get('status'),
        'reason': body.get('reason'),
        'generation_ms': body.get('generation_ms'),
        'judge_ms': body.get('judge_ms'),
        'took_ms': body.get('took_ms'),
        'claims': len(verification.get('claims') or []),
        'citations': len(body.get('citations') or []),
        'generation_attempts': generation_attempts,
        'judge_attempts': judge_attempts,
        'log_record': log,
        'pass_no_generation_retry': len(generation_attempts) == 1,
        'pass_judge_at_most_once': len(judge_attempts) <= 1,
        'pass_judge_under_31s': body.get('judge_ms') is not None and
                                float(body['judge_ms']) < 31000,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()

    server = load_server()
    mock = ThreadingHTTPServer(('127.0.0.1', 0), MockHandler)
    thread = threading.Thread(target=mock.serve_forever, daemon=True)
    thread.start()
    port = mock.server_address[1]
    server.LLM_KEY = 'mock-key'
    server.LLM_MODEL = 'mock-model'
    server.LLM_BASE_URL = f'http://127.0.0.1:{port}/failonce'
    try:
        content, error, attempts = server.call_llm(
            [{'role': 'user', 'content': 'x'}], retries=1,
            with_attempts=True)
        retry_once = {
            'content': content,
            'error': error,
            'attempts': attempts,
            'pass': (error is None and content == 'mock-ok' and
                     [item['http_status'] for item in attempts] == [500, 200]),
        }

        server.LLM_BASE_URL = f'http://127.0.0.1:{port}/always500'
        content, error, attempts = server.call_llm(
            [{'role': 'user', 'content': 'x'}], retries=0,
            with_attempts=True)
        no_retry_500 = {
            'content': content,
            'error': error,
            'attempts': attempts,
            'pass': (error == 'http_500' and
                     [item['http_status'] for item in attempts] == [500]),
        }

        server.LLM_BASE_URL = f'http://127.0.0.1:{port}/ok'
        legacy_content, legacy_error = server.call_llm(
            [{'role': 'user', 'content': 'x'}], retries=0)
        legacy_pair = {
            'content': legacy_content,
            'error': legacy_error,
            'pass': legacy_error is None and legacy_content == 'mock-ok',
        }
    finally:
        mock.shutdown()
        mock.server_close()

    payload = {
        'mock': {
            'retry_once': retry_once,
            'no_retry_500': no_retry_500,
            'legacy_two_value_return': legacy_pair,
            'request_counts': MockHandler.counts,
            'status_sequences': MockHandler.statuses,
        },
        'live': None,
    }
    if args.live:
        payload['live'] = run_live(load_server())
    payload['pass'] = all((
        retry_once['pass'], no_retry_500['pass'], legacy_pair['pass'],
        (payload['live'] is None or all((
            payload['live']['pass_no_generation_retry'],
            payload['live']['pass_judge_at_most_once'],
            payload['live']['pass_judge_under_31s'],
        ))),
    ))
    write_json(payload)
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == '__main__':
    main()
