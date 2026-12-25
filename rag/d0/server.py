#!/usr/bin/env python3
"""D0: /health and /search over the existing document index (no LLM, no /ask)."""
import argparse, json, os, sqlite3, sys, threading, time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

HOME = Path.home(); WORK = HOME/'search3_work'
PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
TOOL_DIR = PROJECT/'工具/search3'
LOG_DIR = WORK/'rag/logs'
DEFAULT_INDEX = WORK/'full_index_v2/full_index_544615_simhash.sqlite'
DEFAULT_PARA = WORK/'para_index_v1/para.sqlite'
MAX_Q = 512
VERSION = 'd0.3-20261121'

for p in (WORK/'logs/run_pilot_1000.py', WORK/'logs/build_full_index_v2.py',
          TOOL_DIR/'query_full_index_v2.py'):
    if not p.exists():
        raise SystemExit(f'missing required module: {p}')
sys.path.insert(0, str(TOOL_DIR))
import query_full_index_v2 as Q

INDEX = DEFAULT_INDEX
PARA_DB = DEFAULT_PARA
LOG_PATH = LOG_DIR/'d0_access.jsonl'
SNIPPET_CACHE = OrderedDict()
SNIPPET_LOCK = threading.Lock()
SNIPPET_MAX = 5000
DF_CACHE = OrderedDict()
DF_LOCK = threading.Lock()
DF_MAX = 10000
LOG_LOCK = threading.Lock()

def open_db():
    conn = sqlite3.connect('file:' + str(INDEX) + '?mode=ro', uri=True, timeout=5)
    conn.execute('PRAGMA cache_size=-65536')
    conn.execute('PRAGMA mmap_size=1073741824')
    conn.execute('PRAGMA temp_store=MEMORY')
    try:
        conn.execute('CREATE VIRTUAL TABLE IF NOT EXISTS temp.fts_vocab '
                     'USING fts5vocab(main, fts, row)')
    except sqlite3.Error:
        pass
    conn.execute('PRAGMA query_only=ON')
    return conn

def probe_count(conn, expr, limit):
    n = conn.execute('SELECT count(*) FROM '
                     '(SELECT 1 FROM fts WHERE fts MATCH ? LIMIT ?)',
                     (expr, limit)).fetchone()[0]
    return n, n >= limit

def fast_query(conn, q):
    max_or = 200000
    original = Q.tokenize(q)
    used = [t for t in original if t not in Q.DOMAIN_STOP] or list(original)
    and_expr = ' '.join(Q.quote(t) for t in used)
    n, capped = probe_count(conn, and_expr, 10)
    if n >= 10:
        return original, used, and_expr, 'AND', '>=10'
    ts = list(used)
    expr = ' OR '.join(Q.quote(t) for t in ts)
    n, capped = probe_count(conn, expr, max_or + 1)
    df_cache = {}

    def exact_df(term):
        if term in df_cache:
            return df_cache[term]
        with DF_LOCK:
            if term in DF_CACHE:
                DF_CACHE.move_to_end(term)
                df_cache[term] = DF_CACHE[term]
                return df_cache[term]
        df, over = probe_count(conn, Q.quote(term), max_or + 1)
        if over:
            try:
                row = conn.execute('SELECT doc FROM temp.fts_vocab '
                                   'WHERE term=?', (term,)).fetchone()
                if row is not None:
                    df = row[0]
            except sqlite3.Error:
                pass
        with DF_LOCK:
            DF_CACHE[term] = df
            DF_CACHE.move_to_end(term)
            if len(DF_CACHE) > DF_MAX:
                DF_CACHE.popitem(last=False)
        df_cache[term] = df
        return df

    while n > max_or and len(ts) > 2:
        _, drop = max((exact_df(t), t) for t in ts)
        ts.remove(drop)
        expr = ' OR '.join(Q.quote(t) for t in ts)
        n, capped = probe_count(conn, expr, max_or + 1)
    hits = '>200000' if capped else n
    return original, ts, expr, 'OR', hits

def open_para():
    conn = sqlite3.connect('file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True, timeout=5)
    conn.execute('PRAGMA query_only=ON')
    return conn

def snippet(pconn, sha1, title):
    with SNIPPET_LOCK:
        if sha1 in SNIPPET_CACHE:
            SNIPPET_CACHE.move_to_end(sha1)
            return SNIPPET_CACHE[sha1]
    text = ''
    if pconn is not None:
        try:
            row = pconn.execute('SELECT text FROM para WHERE sha1=? ORDER BY para_id LIMIT 1',
                                (sha1,)).fetchone()
            if row and row[0]: text = row[0]
        except Exception:
            text = ''
    if not text: text = title or ''
    text = text.replace('\ufeff', '').strip()[:200]
    with SNIPPET_LOCK:
        SNIPPET_CACHE[sha1] = text
        if len(SNIPPET_CACHE) > SNIPPET_MAX:
            SNIPPET_CACHE.popitem(last=False)
    return text

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

class Handler(BaseHTTPRequestHandler):
    server_version = 'D0Search/0.3'
    def log_message(self, fmt, *args):
        pass

    def _send(self, status, obj, t0, extra=None, body=None):
        if body is None:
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
            t_build = time.perf_counter()
            original, used, expr, semantics, hits = fast_query(conn, q)
            build_ms = (time.perf_counter()-t_build)*1000
            t_fts = time.perf_counter()
            rows = Q.search(conn, expr, top, 3.0, 1.0)
            rows = Q.with_final(rows, 0.0)
            search_ms = (time.perf_counter()-t_fts)*1000
        except Exception as e:
            conn.close()
            self._error(503, 'search_failed', f'{type(e).__name__}: {e}', t0,
                        {'query': q, 'top': top}); return
        conn.close()
        try:
            pconn = open_para()
        except Exception:
            pconn = None
        results, seen = [], set()
        t_snip = time.perf_counter()
        try:
            for r in rows:
                sha1 = r[0]
                if sha1 in seen: continue
                seen.add(sha1)
                results.append({'rank': len(results)+1, 'url': r[1], 'title': r[2], 'sha1': sha1,
                                'pagerank': float(r[3] or 0),
                                'score': round(-float(r[7]), 6),
                                'snippet': snippet(pconn, sha1, r[2])})
                if len(results) >= top: break
        finally:
            if pconn is not None: pconn.close()
        snippet_ms = (time.perf_counter()-t_snip)*1000
        took = round((time.perf_counter()-t0)*1000, 3)
        payload = {'query': q, 'top': top, 'took_ms': took, 'results': results}
        t_json = time.perf_counter()
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        json_ms = (time.perf_counter()-t_json)*1000
        self._send(200, None, t0,
                   {'query': q, 'top': top, 'n': len(results), 'semantics': semantics, 'hits': hits,
                    'fts_ms': round(build_ms+search_ms, 3), 'build_ms': round(build_ms, 3),
                    'search_ms': round(search_ms, 3), 'snippet_ms': round(snippet_ms, 3),
                    'json_ms': round(json_ms, 3)}, body=body)

def main():
    global INDEX, PARA_DB, LOG_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--index', default=str(DEFAULT_INDEX))
    ap.add_argument('--para', default=str(DEFAULT_PARA))
    ap.add_argument('--log', default=str(LOG_PATH))
    args = ap.parse_args()
    INDEX = Path(args.index).expanduser()
    PARA_DB = Path(args.para).expanduser()
    LOG_PATH = Path(args.log).expanduser()
    if not PARA_DB.exists():
        raise SystemExit(f'missing para db: {PARA_DB}')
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
