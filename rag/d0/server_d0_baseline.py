#!/usr/bin/env python3
"""D0: /health and /search over the existing document index (no LLM, no /ask)."""
import argparse, json, os, sqlite3, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

HOME = Path.home(); WORK = HOME/'search3_work'
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
TOOL_DIR = PROJECT/'工具/search3'
LOG_DIR = WORK/'rag/logs'
DEFAULT_INDEX = WORK/'full_index_v2/full_index_544615_simhash.sqlite'
MAX_Q = 512
VERSION = 'd0.1-20261121'

for p in (WORK/'logs/run_pilot_1000.py', WORK/'logs/build_full_index_v2.py',
          TOOL_DIR/'query_full_index_v2.py'):
    if not p.exists():
        raise SystemExit(f'missing required module: {p}')
sys.path.insert(0, str(TOOL_DIR))
import query_full_index_v2 as Q

INDEX = DEFAULT_INDEX
LOG_PATH = LOG_DIR/'d0_access.jsonl'
TEXT_CACHE = Q.TextCache()
CACHE_LOCK = threading.Lock()
LOG_LOCK = threading.Lock()

def open_db():
    conn = sqlite3.connect('file:' + str(INDEX) + '?mode=ro', uri=True, timeout=5)
    conn.execute('PRAGMA query_only=ON')
    return conn

def snippet(sha1):
    with CACHE_LOCK:
        try:
            return TEXT_CACHE.text(sha1).replace('\ufeff', '').strip()[:200]
        except Exception:
            return ''

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

class Handler(BaseHTTPRequestHandler):
    server_version = 'D0Search/0.1'
    def log_message(self, fmt, *args):
        pass

    def _send(self, status, obj, t0, extra=None):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)
        rec = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'path': self.path,
               'status': status, 'took_ms': round((time.perf_counter()-t0)*1000, 3)}
        if extra: rec.update(extra)
        try:
            with LOG_LOCK:
                with LOG_PATH.open('a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False)+'\n')
        except Exception:
            pass

    def _error(self, status, code, message, t0, extra=None):
        self._send(status, {'error': {'code': code, 'message': message}}, t0, extra)

    def do_GET(self):
        t0 = time.perf_counter()
        parsed = urlparse(self.path)
        if parsed.path == '/health':
            self.handle_health(t0)
        elif parsed.path == '/search':
            self.handle_search(parsed, t0)
        else:
            self._error(404, 'not_found', f'unknown path: {parsed.path}', t0)

    def handle_health(self, t0):
        try:
            conn = open_db()
            try:
                n = conn.execute('SELECT count(*) FROM doc').fetchone()[0]
            finally:
                conn.close()
        except Exception as e:
            self._error(503, 'index_unavailable', f'{type(e).__name__}: {e}', t0)
            return
        self._send(200, {'status': 'ok', 'doc_count': n, 'index_path': str(INDEX),
                         'version': VERSION}, t0)

    def handle_search(self, parsed, t0):
        params = parse_qs(parsed.query, keep_blank_values=True)
        q = params.get('q', [None])[0]
        if q is None or not q.strip():
            self._error(400, 'bad_request', 'q is required and must be non-empty', t0); return
        if len(q) > MAX_Q:
            self._error(400, 'bad_request', f'q exceeds {MAX_Q} characters', t0); return
        top_raw = params.get('top', ['10'])[0]
        try:
            top = int(top_raw)
        except (TypeError, ValueError):
            self._error(400, 'bad_request', 'top must be an integer', t0, {'query': q}); return
        if top < 1 or top > 50:
            self._error(400, 'bad_request', 'top must be between 1 and 50', t0,
                        {'query': q, 'top': top}); return
        try:
            conn = open_db()
        except Exception as e:
            self._error(503, 'index_unavailable', f'{type(e).__name__}: {e}', t0,
                        {'query': q, 'top': top}); return
        try:
            original, used, expr, semantics, hits = Q.build_query(conn, q)
            rows = Q.search(conn, expr, top, 3.0, 1.0)
            rows = Q.with_final(rows, 0.0)
        except Exception as e:
            conn.close()
            self._error(503, 'search_failed', f'{type(e).__name__}: {e}', t0,
                        {'query': q, 'top': top}); return
        conn.close()
        results, seen = [], set()
        for r in rows:
            sha1 = r[0]
            if sha1 in seen: continue
            seen.add(sha1)
            results.append({'rank': len(results)+1, 'url': r[1], 'title': r[2], 'sha1': sha1,
                            'pagerank': float(r[3] or 0),
                            'score': round(-float(r[7]), 6), 'snippet': snippet(sha1)})
            if len(results) >= top: break
        took = round((time.perf_counter()-t0)*1000, 3)
        self._send(200, {'query': q, 'top': top, 'took_ms': took, 'results': results}, t0,
                   {'query': q, 'top': top, 'n': len(results), 'semantics': semantics, 'hits': hits})

def main():
    global INDEX
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--index', default=str(DEFAULT_INDEX))
    args = ap.parse_args()
    INDEX = Path(args.index).expanduser()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        srv = Server(('127.0.0.1', args.port), Handler)
    except OSError as e:
        raise SystemExit(f'cannot bind 127.0.0.1:{args.port}: {e}')
    print(f'LISTEN http://127.0.0.1:{args.port} index={INDEX} version={VERSION}', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

if __name__ == '__main__':
    main()
