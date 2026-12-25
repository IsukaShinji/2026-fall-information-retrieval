#!/usr/bin/env python3
"""D1.2a: /health, /search, and /ask with answered/refused/degraded states."""
import argparse, json, os, re, sqlite3, sys, threading, time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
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
VERSION = 'd1.2a-20261121'

for p in (WORK/'logs/run_pilot_1000.py', WORK/'logs/build_full_index_v2.py',
          TOOL_DIR/'query_full_index_v2.py', WORK/'rag/c0_5/c0_5_eval.py',
          WORK/'rag/c0/c0_eval.py'):
    if not p.exists():
        raise SystemExit(f'missing required module: {p}')
sys.path.insert(0, str(TOOL_DIR))
sys.path.insert(0, str(WORK/'rag/c0_5'))
import query_full_index_v2 as Q
import c0_5_eval as R
E = R.E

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
LLM_KEY = os.environ.get('RAG_LLM_API_KEY', '').strip()
LLM_BASE_URL = os.environ.get('RAG_LLM_BASE_URL', '').strip()
LLM_MODEL = os.environ.get('RAG_LLM_MODEL', '').strip()
LLM_TIMEOUT = 30
PROXY_NAMES = ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY',
               'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy')
SYSTEM_PROMPT = (
    '你是中国人民大学校园信息检索助手。只能依据用户提供的证据回答，不能使用证据以外的知识。'
    '用中文回答。每个陈述事实的句子末尾必须标注证据编号，例如 [1]，可用多个编号如 [1][3]。'
    '如果证据不足以回答，必须返回 insufficient，不得编造。'
    '只输出一个 JSON 对象：{"status":"answered","answer":"..."}，'
    '或 {"status":"insufficient","answer":"insufficient"}。'
)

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


class LLMConfigError(Exception):
    pass


def proxy_flags():
    return {name: ('set' if os.environ.get(name) else 'MISSING') for name in PROXY_NAMES}


def strip_code_fence(text):
    text = text.strip()
    if text.startswith('```'):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == '```':
            return '\n'.join(lines[1:-1]).strip()
    return text


def parse_llm_content(content):
    text = (content or '').strip()
    if not text:
        return {'status': 'insufficient', 'answer': None}
    clean = strip_code_fence(text)
    if clean.strip('。.!！').lower() in ('insufficient', '证据不足', '无法回答'):
        return {'status': 'insufficient', 'answer': None}
    if clean.startswith(('{', '[')):
        try:
            obj = json.loads(clean)
        except Exception:
            return {'status': 'parse_error', 'answer': None}
        if not isinstance(obj, dict):
            return {'status': 'parse_error', 'answer': None}
        status = str(obj.get('status', '')).strip().lower()
        answer = obj.get('answer')
        if status == 'insufficient':
            return {'status': 'insufficient', 'answer': None}
        if isinstance(answer, str) and answer.strip().lower() == 'insufficient':
            return {'status': 'insufficient', 'answer': None}
        if isinstance(answer, str) and answer.strip():
            return {'status': 'answered', 'answer': answer.strip()}
        return {'status': 'insufficient', 'answer': None}
    return {'status': 'answered', 'answer': clean}


def classify_generated_answer(content, n_evidence):
    parsed = parse_llm_content(content)
    if parsed['status'] == 'parse_error':
        return {'status': 'degraded', 'answer': None, 'reason': 'parse_error'}
    if parsed['status'] == 'insufficient' or not parsed.get('answer'):
        return {'status': 'refused', 'answer': None, 'reason': 'generator_insufficient'}
    answer = parsed['answer']
    nums = [int(x) for x in re.findall(r'\[(\d+)\]', answer)]
    if not nums:
        return {'status': 'refused', 'answer': None, 'reason': 'no_citation'}
    if any(n < 1 or n > n_evidence for n in nums):
        return {'status': 'refused', 'answer': None, 'reason': 'invalid_citation'}
    return {'status': 'answered', 'answer': answer, 'reason': None}


def call_llm(messages):
    if not (LLM_KEY and LLM_BASE_URL and LLM_MODEL):
        raise LLMConfigError('RAG_LLM_API_KEY / RAG_LLM_BASE_URL / RAG_LLM_MODEL must be set')
    url = LLM_BASE_URL.rstrip('/') + '/chat/completions'
    body = json.dumps({'model': LLM_MODEL, 'messages': messages, 'temperature': 0},
                      ensure_ascii=False).encode('utf-8')
    last_error = 'model_unavailable'
    for attempt in (0, 1):
        req = Request(url, data=body, method='POST', headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + LLM_KEY,
        })
        try:
            with urlopen(req, timeout=LLM_TIMEOUT) as resp:
                raw = resp.read()
            try:
                data = json.loads(raw.decode('utf-8'))
                content = data['choices'][0]['message']['content']
            except Exception:
                return None, 'parse_error'
            if not isinstance(content, str) or not content.strip():
                return '', None
            return content.strip(), None
        except HTTPError as exc:
            last_error = f'http_{exc.code}'
            if 500 <= exc.code < 600 and attempt == 0:
                continue
            return None, last_error
        except (URLError, TimeoutError) as exc:
            last_error = 'timeout' if isinstance(exc, TimeoutError) else 'model_unavailable'
            if attempt == 0:
                continue
            return None, last_error
        except Exception:
            return None, 'model_unavailable'
    return None, last_error


def retrieve_for_ask(q):
    dconn = open_db()
    try:
        used, expr, semantics, nhits = E.build_query(dconn, q)
        rows = E.search(dconn, expr, 50)
    finally:
        dconn.close()
    pconn = open_para()
    try:
        pool = []
        for rank, row in enumerate(rows, 1):
            sha1, url, title, pagerank, body_len, simhash, bm25 = row
            paras = pconn.execute(
                'SELECT para_id,text,char_start,char_end,heading_path FROM para '
                'WHERE sha1=? ORDER BY para_id', (sha1,)).fetchall()
            for para_id, text, start, end, heading_path in paras:
                pool.append({'para_id': para_id, 'sha1': sha1, 'url': url,
                             'title': title, 'text': text, 'char_start': start,
                             'char_end': end, 'heading_path': heading_path,
                             'doc_rank': rank, 'doc_bm25': float(bm25)})
    finally:
        pconn.close()
    if not pool:
        return [], used, semantics, nhits, 0
    x = {'q': {'query': q}, 'used': used, 'pool': pool, 'gold': '', 'spans': []}
    base, _idf = R.base_scores(x)
    scored = R.answer_type_scores(x, base)
    top5 = R.select(scored, cap=2)
    citations = []
    for n, (_score, p) in enumerate(top5, 1):
        citations.append({'n': n, 'para_id': p['para_id'], 'sha1': p['sha1'],
                          'url': p['url'], 'title': p['title'], 'text': p['text']})
    return citations, used, semantics, nhits, len(pool)


def build_ask_messages(q, citations):
    evidence = []
    for c in citations:
        text = (c.get('text') or '').replace('\n', ' ').strip()
        evidence.append(f"[{c['n']}] 标题：{c.get('title') or ''}\n内容：{text}")
    user = ('问题：' + q + '\n\n证据：\n' + '\n\n'.join(evidence) +
            '\n\n请只依据以上证据回答。每个陈述事实的句子末尾必须标注引用编号，例如 [1]。'
            '如果证据不足以回答，只输出 JSON 的 insufficient。')
    return [{'role': 'system', 'content': SYSTEM_PROMPT},
            {'role': 'user', 'content': user}]

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

class Handler(BaseHTTPRequestHandler):
    server_version = 'D1.2aRAG'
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
        elif parsed.path == '/ask':
            self.handle_ask(parsed, t0)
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

    def handle_ask(self, parsed, t0):
        params = parse_qs(parsed.query, keep_blank_values=True)
        q = params.get('q', [None])[0]
        if q is None or not q.strip():
            self._error(400, 'bad_request', 'q is required and must be non-empty', t0); return
        if len(q) > MAX_Q:
            self._error(400, 'bad_request', f'q exceeds {MAX_Q} characters', t0); return

        t_ret = time.perf_counter()
        try:
            citations, used, semantics, nhits, pool_n = retrieve_for_ask(q)
        except Exception as exc:
            self._error(503, 'retrieval_failed', f'{type(exc).__name__}: {exc}', t0,
                        {'query': q}); return
        retrieval_ms = (time.perf_counter()-t_ret)*1000
        base_extra = {'query': q, 'evidence_count': len(citations),
                      'retrieval_ms': round(retrieval_ms, 3), 'pool': pool_n,
                      'semantics': semantics, 'hits': nhits}

        if not citations:
            took = round((time.perf_counter()-t0)*1000, 3)
            payload = {'query': q, 'status': 'refused', 'answer': None,
                       'reason': 'generator_insufficient',
                       'citations': [], 'evidence_count': 0, 'took_ms': took,
                       'model': LLM_MODEL}
            self._send(200, payload, t0, {**base_extra, 'ask_status': 'refused',
                                          'reason': 'generator_insufficient'})
            return

        t_llm = time.perf_counter()
        try:
            content, llm_error = call_llm(build_ask_messages(q, citations))
        except LLMConfigError as exc:
            self._error(503, 'llm_not_configured', str(exc), t0, base_extra); return
        llm_ms = (time.perf_counter()-t_llm)*1000
        extra = {**base_extra, 'llm_ms': round(llm_ms, 3), 'model': LLM_MODEL}

        if llm_error:
            if llm_error in ('model_unavailable', 'timeout'):
                extra['proxy'] = proxy_flags()
            took = round((time.perf_counter()-t0)*1000, 3)
            payload = {'query': q, 'status': 'degraded', 'answer': None,
                       'reason': llm_error,
                       'citations': citations, 'evidence_count': len(citations),
                       'took_ms': took, 'model': LLM_MODEL}
            extra.update({'ask_status': 'degraded', 'reason': llm_error})
            self._send(200, payload, t0, extra)
            return

        t_parse = time.perf_counter()
        classified = classify_generated_answer(content, len(citations))
        parse_ms = (time.perf_counter()-t_parse)*1000
        status = classified['status']
        answer = classified['answer']
        reason = classified['reason']
        took = round((time.perf_counter()-t0)*1000, 3)
        payload = {'query': q, 'status': status, 'answer': answer,
                   'reason': reason,
                   'citations': citations, 'evidence_count': len(citations),
                   'took_ms': took, 'model': LLM_MODEL}
        extra.update({'ask_status': status, 'parse_ms': round(parse_ms, 3)})
        if reason:
            extra['reason'] = reason
        self._send(200, payload, t0, extra)

def main():
    global INDEX, PARA_DB, LOG_PATH, LLM_BASE_URL, LLM_MODEL
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--index', default=str(DEFAULT_INDEX))
    ap.add_argument('--para', default=str(DEFAULT_PARA))
    ap.add_argument('--log', default=str(LOG_PATH))
    ap.add_argument('--llm-base-url', default='')
    ap.add_argument('--llm-model', default='')
    args = ap.parse_args()
    INDEX = Path(args.index).expanduser()
    PARA_DB = Path(args.para).expanduser()
    LOG_PATH = Path(args.log).expanduser()
    if args.llm_base_url:
        LLM_BASE_URL = args.llm_base_url.strip()
    if args.llm_model:
        LLM_MODEL = args.llm_model.strip()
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
