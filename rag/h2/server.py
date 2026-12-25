#!/usr/bin/env python3
"""D1.3: /health, /search, and /ask with claim-level citation verification."""
import argparse, json, os, re, sqlite3, sys, threading, time
import jieba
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
DEFAULT_DATE = WORK/'date_sidecar_v2/date.sqlite'
MAX_Q = 512
VERSION = 'h2-20261124'
TIME_AS_OF = '2026-10-23'
TIME_NOW_YEAR = 2026
TIME_FACTOR = 0.8
TIME_CANDIDATES = 50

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
DATE_DB = DEFAULT_DATE
LOG_PATH = LOG_DIR/'d0_access.jsonl'
SNIPPET_CACHE = OrderedDict()
SNIPPET_LOCK = threading.Lock()
SNIPPET_MAX = 5000
DATE_CACHE = OrderedDict()
DATE_LOCK = threading.Lock()
DATE_MAX = 5000
PAGE_CLASS_CACHE = OrderedDict()
PAGE_CLASS_LOCK = threading.Lock()
PAGE_CLASS_MAX = 5000
DF_CACHE = OrderedDict()
DF_LOCK = threading.Lock()
DF_MAX = 10000
LOG_LOCK = threading.Lock()
LLM_KEY = os.environ.get('RAG_LLM_API_KEY', '').strip()
LLM_BASE_URL = os.environ.get('RAG_LLM_BASE_URL', '').strip()
LLM_JUDGE_BASE_URL = os.environ.get('RAG_LLM_JUDGE_BASE_URL', '').strip()
LLM_MODEL = os.environ.get('RAG_LLM_MODEL', '').strip()
LLM_JUDGE_MODEL = os.environ.get('RAG_LLM_JUDGE_MODEL', '').strip()
PROMPT_VERSION = (os.environ.get('RAG_PROMPT_VERSION', 'v1') or 'v1').strip().lower()
if PROMPT_VERSION not in ('v1', 'v2'):
    PROMPT_VERSION = 'v1'
LLM_TIMEOUT = 30
CLAIM_SPLIT_RE = re.compile(r'(?<=[。！？；])')
CITATION_RE = re.compile(r'\[(\d+)\]')
CITATION_ONLY_RE = re.compile(r'^(?:\[\d+\])+[。！？；]?$')
LEADING_CITATION_RE = re.compile(r'^((?:\[\d+\])+)\s*')
JUDGE_LABELS = {'support', 'partial', 'contradict', 'unrelated'}
CLAIM_STOP = {
    '什么', '怎么', '哪些', '多少', '哪里', '什么时候', '如何', '是否',
    '可以', '需要', '应该', '我们', '你们', '他们', '以及', '并且',
    '但是', '因为', '所以', '如果', '那么', '这个', '那个', '这些',
    '那些', '其中', '根据', '按照', '关于', '对于', '通过', '进行',
    '提供', '相关', '有关', '问题', '请问', '一下', '一个', '一种',
    '不是', '没有', '不能', '可能', '已经', '目前', '现在', '此外',
}
jieba.setLogLevel(60)
PROXY_NAMES = ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY',
               'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy')
SYSTEM_PROMPT = (
    '你是中国人民大学校园信息检索助手。只能依据用户提供的证据回答，不能使用证据以外的知识。'
    '用中文回答。答案只包含能直接由证据支持的陈述；每个句子（以。！？；分隔）末尾都必须至少标注一个证据编号，'
    '例如 [1] 或 [1][3]。禁止输出没有引用的总结句、过渡句、补充说明或推测；无法引用的句子就不要写。'
    '如果证据不足以回答，必须返回 insufficient，不得编造。'
    '只输出一个 JSON 对象：{"status":"answered","answer":"..."}，'
    '或 {"status":"insufficient","answer":"insufficient"}。'
)
STALENESS_RULE = (
    '当前日期是 2026-11-21。注意每条证据的发布时间：如果某项信息的年份与当前日期相差超过 2 年，'
    '且证据没有明确标注“长期有效”，必须在对应句子中注明该信息的年份（例如“2021 年的通知显示……”）。'
    '如果问题询问的是当前或未来的安排，而证据只能提供已过期年份的信息，必须返回 insufficient，'
    '并说明该信息可能已经过期。'
)
SYSTEM_PROMPT_V2 = SYSTEM_PROMPT.replace(
    '如果证据不足以回答，必须返回 insufficient，不得编造。',
    '如果证据不足以回答，必须返回 insufficient，不得编造。' + STALENESS_RULE)

def system_prompt():
    return SYSTEM_PROMPT_V2 if PROMPT_VERSION == 'v2' else SYSTEM_PROMPT

JUDGE_SYSTEM_PROMPT = (
    '你是严格的引用支持判定器。只依据给定 evidence 判断 claim，不使用外部知识。'
    '标签定义：support=证据直接支持 claim 的核心事实；partial=证据只支持 claim 的一部分；'
    'contradict=证据与 claim 矛盾；unrelated=证据没有回答该 claim 或不足以判断。'
    '每个 item 必须且只能给一个 label。'
    '只输出 JSON 对象：{"items":[{"id":"...","label":"support"}]}。'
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


def date_fields(sha1):
    fields = {'pub_date': None, 'date_source': None,
              'date_confidence': None, 'validity': None}
    if not sha1:
        return fields
    with DATE_LOCK:
        cached = DATE_CACHE.get(sha1)
        if cached is not None:
            DATE_CACHE.move_to_end(sha1)
            return dict(cached)
    try:
        conn = sqlite3.connect('file:' + str(DATE_DB) + '?mode=ro', uri=True, timeout=2)
        try:
            row = conn.execute(
                'SELECT pub_date,source,confidence,validity FROM date WHERE sha1=?',
                (sha1,)).fetchone()
        finally:
            conn.close()
        if row:
            fields = {'pub_date': row[0], 'date_source': row[1],
                      'date_confidence': row[2], 'validity': row[3]}
    except (OSError, sqlite3.Error):
        pass
    with DATE_LOCK:
        DATE_CACHE[sha1] = dict(fields)
        DATE_CACHE.move_to_end(sha1)
        while len(DATE_CACHE) > DATE_MAX:
            DATE_CACHE.popitem(last=False)
    return fields


def date_fields_many(sha1s):
    unique = list(dict.fromkeys(sha1 for sha1 in sha1s if sha1))
    fields_map, missing = {}, []
    with DATE_LOCK:
        for sha1 in unique:
            cached = DATE_CACHE.get(sha1)
            if cached is not None:
                DATE_CACHE.move_to_end(sha1)
                fields_map[sha1] = dict(cached)
            else:
                missing.append(sha1)
    if missing:
        found = {}
        try:
            conn = sqlite3.connect('file:' + str(DATE_DB) + '?mode=ro',
                                   uri=True, timeout=2)
            try:
                for start in range(0, len(missing), 400):
                    chunk = missing[start:start + 400]
                    marks = ','.join('?' * len(chunk))
                    rows = conn.execute(
                        'SELECT sha1,pub_date,source,confidence,validity '
                        f'FROM date WHERE sha1 IN ({marks})', chunk).fetchall()
                    for sha1, pub_date, source, confidence, validity in rows:
                        found[sha1] = {'pub_date': pub_date, 'date_source': source,
                                       'date_confidence': confidence,
                                       'validity': validity}
            finally:
                conn.close()
        except (OSError, sqlite3.Error):
            pass
        with DATE_LOCK:
            for sha1 in missing:
                fields = found.get(sha1) or {
                    'pub_date': None, 'date_source': None,
                    'date_confidence': None, 'validity': None}
                fields_map[sha1] = dict(fields)
                DATE_CACHE[sha1] = dict(fields)
                DATE_CACHE.move_to_end(sha1)
            while len(DATE_CACHE) > DATE_MAX:
                DATE_CACHE.popitem(last=False)
    return fields_map


TIME_RANGE_RE = re.compile(r'(20\d{2})\s*[-—–至]\s*(20\d{2})\s*学年')
TIME_YEAR_RE = re.compile(r'(20\d{2})\s*年')
TITLE_YEAR_RE = re.compile(r'20\d{2}')
TIME_HISTORICAL_RE = re.compile(r'历年|往年|以前|之前')
TIME_CURRENT_RE = re.compile(r'最新|最近|目前|现在')


def parse_time_intent(query):
    text = str(query or '')
    years = set()
    for start, end in TIME_RANGE_RE.findall(text):
        years.update((int(start), int(end)))
    years.update(int(year) for year in TIME_YEAR_RE.findall(text))
    ordered_years = sorted(years)
    historical = bool(TIME_HISTORICAL_RE.search(text))
    current = bool(TIME_CURRENT_RE.search(text))
    if historical:
        return {'type': 'historical', 'years': ordered_years, 'recency': False}
    if ordered_years:
        return {'type': 'explicit', 'years': ordered_years, 'recency': current}
    if '今年' in text:
        return {'type': 'relative', 'years': [TIME_NOW_YEAR], 'recency': True}
    if '去年' in text:
        return {'type': 'relative', 'years': [TIME_NOW_YEAR - 1], 'recency': False}
    if '前年' in text:
        return {'type': 'relative', 'years': [TIME_NOW_YEAR - 2], 'recency': False}
    if current:
        return {'type': 'current', 'years': [], 'recency': True}
    return {'type': 'none', 'years': [], 'recency': False}


def page_class(sha1, pconn):
    with PAGE_CLASS_LOCK:
        cached = PAGE_CLASS_CACHE.get(sha1)
        if cached is not None:
            PAGE_CLASS_CACHE.move_to_end(sha1)
            return cached
    if pconn is None:
        label = 'list_page'
    else:
        row = pconn.execute(
            'SELECT count(*), COALESCE(sum(length(text)),0) FROM para WHERE sha1=?',
            (sha1,)).fetchone()
        label = ('content_page' if row and row[0] >= 2 and row[1] >= 500
                 else 'list_page')
    with PAGE_CLASS_LOCK:
        PAGE_CLASS_CACHE[sha1] = label
        PAGE_CLASS_CACHE.move_to_end(sha1)
        while len(PAGE_CLASS_CACHE) > PAGE_CLASS_MAX:
            PAGE_CLASS_CACHE.popitem(last=False)
    return label


def page_class_many(sha1s, pconn):
    unique = list(dict.fromkeys(sha1 for sha1 in sha1s if sha1))
    labels, missing = {}, []
    with PAGE_CLASS_LOCK:
        for sha1 in unique:
            cached = PAGE_CLASS_CACHE.get(sha1)
            if cached is not None:
                PAGE_CLASS_CACHE.move_to_end(sha1)
                labels[sha1] = cached
            else:
                missing.append(sha1)
    if missing and pconn is not None:
        for start in range(0, len(missing), 400):
            chunk = missing[start:start + 400]
            marks = ','.join('?' * len(chunk))
            rows = pconn.execute(
                'SELECT sha1,count(*),COALESCE(sum(length(text)),0) FROM para '
                f'WHERE sha1 IN ({marks}) GROUP BY sha1', chunk).fetchall()
            stats = {row[0]: (row[1], row[2]) for row in rows}
            for sha1 in chunk:
                count, total = stats.get(sha1, (0, 0))
                labels[sha1] = ('content_page' if count >= 2 and total >= 500
                                else 'list_page')
    else:
        for sha1 in missing:
            labels[sha1] = 'list_page'
    with PAGE_CLASS_LOCK:
        for sha1, label in labels.items():
            PAGE_CLASS_CACHE[sha1] = label
            PAGE_CLASS_CACHE.move_to_end(sha1)
        while len(PAGE_CLASS_CACHE) > PAGE_CLASS_MAX:
            PAGE_CLASS_CACHE.popitem(last=False)
    return labels


def usable_time_date(fields):
    return (fields.get('validity') == 'valid' and fields.get('pub_date') and
            fields['pub_date'] <= TIME_AS_OF and
            fields.get('date_source') != 'P6:attr=starttime')


def title_years(title):
    return {int(year) for year in TITLE_YEAR_RE.findall(str(title or ''))}


def time_doc_info(intent, docs, pconn):
    """Return {sha1: 0.8} for downweighted content documents."""
    diagnostic = {'type': intent['type'], 'years': intent['years'],
                  'recency': intent['recency'], 'docs': 0, 'content_docs': 0,
                  'eligible': 0, 'title_matched': 0, 'in_window': 0,
                  'has_recent': False,
                  'downweighted': 0, 'changed': False}
    if intent['type'] in ('none', 'historical'):
        return {}, diagnostic
    window = None
    if intent['type'] in ('explicit', 'relative') and intent['years']:
        window = {year + offset for year in intent['years']
                  for offset in (-1, 0, 1)}
    unique_docs = []
    seen = set()
    for sha1, title in docs:
        if not sha1 or sha1 in seen:
            continue
        seen.add(sha1)
        unique_docs.append((sha1, title))
    diagnostic['docs'] = len(unique_docs)
    classes = page_class_many([sha1 for sha1, _title in unique_docs], pconn)
    content = [(sha1, title) for sha1, title in unique_docs
               if classes.get(sha1) == 'content_page']
    fields_map = date_fields_many([sha1 for sha1, _title in content])
    infos = {}
    for sha1, title in content:
        fields = fields_map.get(sha1) or {
            'pub_date': None, 'date_source': None,
            'date_confidence': None, 'validity': None}
        year = int(fields['pub_date'][:4]) if usable_time_date(fields) else None
        diagnostic['eligible'] += int(year is not None)
        infos[sha1] = {'year': year, 'title_years': title_years(title)}
    diagnostic['content_docs'] = len(infos)
    factors = {}
    years = set(intent['years'])
    if years and min(years) > TIME_NOW_YEAR:
        if not any(info['year'] in years for info in infos.values()):
            diagnostic['future_guard'] = True
            return {}, diagnostic
    if window is not None:
        title_hits = set()
        if intent['type'] == 'explicit':
            exact = set(intent['years'])
            title_hits = {sha1 for sha1, info in infos.items()
                          if info['title_years'] & exact}
            if not title_hits:
                title_hits = {sha1 for sha1, info in infos.items()
                              if info['title_years'] & window}
        date_hits = {sha1 for sha1, info in infos.items()
                     if info['year'] is not None and info['year'] in window}
        in_window = title_hits | date_hits
        diagnostic['title_matched'] = len(title_hits)
        diagnostic['in_window'] = len(in_window)
        if not in_window:
            return {}, diagnostic
        for sha1, info in infos.items():
            if info['year'] is not None and sha1 not in in_window:
                factors[sha1] = TIME_FACTOR
    elif intent['type'] == 'current' and intent['recency']:
        diagnostic['has_recent'] = any(
            info['year'] is not None and info['year'] >= 2024
            for info in infos.values())
        if not diagnostic['has_recent']:
            return {}, diagnostic
        for sha1, info in infos.items():
            if info['year'] is not None and info['year'] < 2020:
                factors[sha1] = TIME_FACTOR
    diagnostic['downweighted'] = len(factors)
    diagnostic['changed'] = bool(factors)
    return factors, diagnostic


def rerank_paragraphs_time(scored, intent, pconn):
    if not scored:
        return scored, False, {'type': intent['type'], 'changed': False}
    factors, diagnostic = time_doc_info(
        intent, [(para['sha1'], para.get('title')) for _score, para in scored], pconn)
    if not factors:
        return scored, False, diagnostic
    adjusted = [(score * factors.get(para['sha1'], 1.0), para)
                for score, para in scored]
    adjusted.sort(key=lambda z: (-z[0], z[1]['sha1'], z[1]['char_start']))
    return adjusted, True, diagnostic


def rerank_search_docs(rows, used, query, pconn, intent, visible=None):
    diagnostic = {'type': intent['type'], 'years': intent['years'],
                  'recency': intent['recency'], 'changed': False}
    if pconn is None or not rows or intent['type'] in ('none', 'historical'):
        return rows, False, diagnostic
    factors, diagnostic = time_doc_info(
        intent, [(row[0], row[2]) for row in rows], pconn)
    if not factors:
        return rows, False, diagnostic
    if visible is not None and not any(row[0] in factors for row in rows[:visible]):
        diagnostic['changed'] = False
        diagnostic['visible_in_window'] = True
        return rows, False, diagnostic
    order = {row[0]: index for index, row in enumerate(rows)}
    adjusted = [row[:7] + (float(row[7]) * factors.get(row[0], 1.0),)
                for row in rows]
    adjusted.sort(key=lambda row: (float(row[7]), order[row[0]]))
    return adjusted, True, diagnostic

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


def call_llm(messages, model=None):
    target_model = (model or LLM_MODEL).strip()
    if not (LLM_KEY and LLM_BASE_URL and target_model):
        raise LLMConfigError('RAG_LLM_API_KEY / RAG_LLM_BASE_URL / RAG_LLM_MODEL must be set')
    url = LLM_BASE_URL.rstrip('/') + '/chat/completions'
    body = json.dumps({'model': target_model, 'messages': messages, 'temperature': 0},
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


def judge_independence_level():
    judge_model = (LLM_JUDGE_MODEL or LLM_MODEL).strip()
    judge_base = (LLM_JUDGE_BASE_URL or LLM_BASE_URL).strip().rstrip('/')
    model_base = (LLM_BASE_URL or '').strip().rstrip('/')
    if judge_model == LLM_MODEL.strip():
        return 'self_judge'
    if judge_base == model_base:
        return 'same_provider'
    return 'cross_provider'



def split_claims(answer):
    claims = []
    for piece in CLAIM_SPLIT_RE.split(answer or ''):
        text = piece.strip()
        if not text:
            continue
        leading = LEADING_CITATION_RE.match(text)
        if leading and claims:
            for value in CITATION_RE.findall(leading.group(1)):
                number = int(value)
                if number not in claims[-1]['citation_nums']:
                    claims[-1]['citation_nums'].append(number)
            text = text[leading.end():].strip()
            if not text:
                continue
        if CITATION_ONLY_RE.fullmatch(text) and claims:
            claims[-1]['text'] = claims[-1]['text'].rstrip() + text
            for value in CITATION_RE.findall(text):
                number = int(value)
                if number not in claims[-1]['citation_nums']:
                    claims[-1]['citation_nums'].append(number)
            continue
        nums = []
        for value in CITATION_RE.findall(text):
            number = int(value)
            if number not in nums:
                nums.append(number)
        claims.append({'claim_id': f'c{len(claims)+1}', 'text': text,
                       'citation_nums': nums})
    return claims


def claim_terms(text):
    clean = CITATION_RE.sub(' ', text)
    terms = set()
    for token in jieba.cut(clean):
        token = token.strip()
        if len(token) >= 2 and token not in CLAIM_STOP:
            terms.add(token)
    return terms


def lexical_guard(claim_text, evidence):
    return any(term in (evidence or '') for term in claim_terms(claim_text))


def build_judge_messages(pairs):
    items = [{'id': pair['pair_id'], 'claim': pair['claim'],
              'citation': pair['citation_n'], 'evidence': pair['evidence']}
             for pair in pairs]
    user = ('逐条判断下列 claim 是否由对应 evidence 支持；不要使用外部知识。\n'
            '待判定：\n' + json.dumps({'items': items}, ensure_ascii=False))
    return [{'role': 'system', 'content': JUDGE_SYSTEM_PROMPT},
            {'role': 'user', 'content': user}]


def parse_judge_output(content, expected_ids):
    if not content or not content.strip():
        return None, 'empty_judge_output'
    clean = strip_code_fence(content)
    try:
        obj = json.loads(clean)
    except Exception:
        return None, 'judge_json_error'
    if isinstance(obj, dict):
        items = obj.get('items')
    elif isinstance(obj, list):
        items = obj
    else:
        items = None
    if not isinstance(items, list):
        return None, 'judge_shape_error'
    labels = {}
    expected = set(expected_ids)
    for item in items:
        if not isinstance(item, dict):
            return None, 'judge_shape_error'
        pair_id = str(item.get('id') or item.get('item_id') or
                      item.get('pair_id') or '').strip()
        label = str(item.get('label') or '').strip().lower()
        if pair_id not in expected:
            continue
        if label not in JUDGE_LABELS:
            return None, 'judge_label_error'
        if pair_id in labels:
            return None, 'judge_duplicate'
        labels[pair_id] = label
    if any(pair_id not in labels for pair_id in expected_ids):
        return None, 'judge_missing_claim'
    return labels, None


def prepare_verification(answer, citations):
    claims = split_claims(answer)
    pairs = []
    decisions = []
    for claim in claims:
        for number in claim['citation_nums']:
            pair_id = f"{claim['claim_id']}_n{number}"
            if number < 1 or number > len(citations):
                decisions.append({'pair_id': pair_id, 'claim_id': claim['claim_id'],
                                  'citation': number, 'label': 'unrelated',
                                  'source': 'invalid_citation'})
                continue
            citation = citations[number - 1]
            evidence = citation.get('text') or ''
            if not lexical_guard(claim['text'], evidence):
                decisions.append({'pair_id': pair_id, 'claim_id': claim['claim_id'],
                                  'citation': number, 'label': 'unrelated',
                                  'source': 'lexical_guard'})
                continue
            judge_claim = CITATION_RE.sub('', claim['text']).strip()
            judge_evidence = ('标题：' + (citation.get('title') or '') +
                              '\n内容：' + evidence)
            pairs.append({'pair_id': pair_id, 'claim_id': claim['claim_id'],
                          'claim': judge_claim, 'citation_n': number,
                          'evidence': judge_evidence})
    return claims, pairs, decisions


def aggregate_verification(claims, decisions, judge_meta):
    by_claim = {}
    for decision in decisions:
        by_claim.setdefault(decision['claim_id'], []).append(decision)
    claim_records = []
    unsupported = []
    for claim in claims:
        claim_decisions = by_claim.get(claim['claim_id'], [])
        labels = [decision['label'] for decision in claim_decisions]
        supported = bool(claim_decisions) and 'support' in labels and 'contradict' not in labels
        if not supported:
            unsupported.append(claim['claim_id'])
        claim_records.append({**claim, 'supported': supported,
                              'support_count': labels.count('support'),
                              'decisions': claim_decisions})
    support_count = sum(1 for decision in decisions if decision['label'] == 'support')
    citation_count = len(decisions)
    rate = (support_count / citation_count) if citation_count else 0.0
    verification = {
        'performed': bool(judge_meta.get('performed')),
        'available': True,
        'claims': claim_records,
        'citation_count': citation_count,
        'support_count': support_count,
        'citation_support_rate': round(rate, 6),
        'unsupported_claim_ids': unsupported,
        'judge_model': judge_meta.get('judge_model'),
        'self_judge': bool(judge_meta.get('self_judge')),
        'judged_pair_count': judge_meta.get('judged_pair_count', 0),
        'lexical_unrelated_count': sum(
            1 for decision in decisions if decision.get('source') == 'lexical_guard'),
    }
    if unsupported:
        return {'status': 'refused', 'reason': 'unsupported_claim',
                'verification': verification}
    return {'status': 'answered', 'reason': None, 'verification': verification}


def verify_answer(answer, citations):
    claims, pairs, decisions = prepare_verification(answer, citations)
    judge_model = (LLM_JUDGE_MODEL or LLM_MODEL).strip()
    judge_meta = {'performed': False, 'judge_model': judge_model,
                  'self_judge': not bool(LLM_JUDGE_MODEL), 'judged_pair_count': 0}
    if not pairs:
        verdict = aggregate_verification(claims, decisions, judge_meta)
        return {'ok': True, **verdict}
    judge_meta['performed'] = True
    judge_meta['judged_pair_count'] = len(pairs)
    try:
        content, judge_error = call_llm(build_judge_messages(pairs), model=judge_model)
    except LLMConfigError as exc:
        judge_error = str(exc)
        content = None
    if judge_error:
        partial = aggregate_verification(claims, decisions, judge_meta)
        partial['verification']['available'] = False
        partial['verification']['judge_error'] = judge_error
        partial['verification']['pending_pair_ids'] = [pair['pair_id'] for pair in pairs]
        return {'ok': False, 'reason': 'verification_unavailable',
                'verification': partial['verification']}
    labels, parse_error = parse_judge_output(content, [pair['pair_id'] for pair in pairs])
    if parse_error:
        partial = aggregate_verification(claims, decisions, judge_meta)
        partial['verification']['available'] = False
        partial['verification']['judge_error'] = parse_error
        partial['verification']['pending_pair_ids'] = [pair['pair_id'] for pair in pairs]
        return {'ok': False, 'reason': 'verification_unavailable',
                'verification': partial['verification']}
    for pair in pairs:
        decisions.append({'pair_id': pair['pair_id'], 'claim_id': pair['claim_id'],
                          'citation': pair['citation_n'], 'label': labels[pair['pair_id']],
                          'source': 'judge'})
    verdict = aggregate_verification(claims, decisions, judge_meta)
    return {'ok': True, **verdict}

def retrieve_for_ask(q):
    intent = parse_time_intent(q)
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
        if not pool:
            return [], used, semantics, nhits, 0, {'type': intent['type'], 'changed': False}
        x = {'q': {'query': q}, 'used': used, 'pool': pool, 'gold': '', 'spans': []}
        base, _idf = R.base_scores(x)
        scored = R.answer_type_scores(x, base)
        reranked, changed, time_meta = rerank_paragraphs_time(scored, intent, pconn)
        top5 = R.select(reranked, cap=2)
        citations = []
        for n, (_score, p) in enumerate(top5, 1):
            citation = {'n': n, 'para_id': p['para_id'], 'sha1': p['sha1'],
                        'url': p['url'], 'title': p['title'], 'text': p['text']}
            citation.update(date_fields(p['sha1']))
            citations.append(citation)
        time_meta['changed'] = changed
        return citations, used, semantics, nhits, len(pool), time_meta
    finally:
        pconn.close()


def build_ask_messages(q, citations):
    evidence = []
    for c in citations:
        text = (c.get('text') or '').replace('\n', ' ').strip()
        evidence.append(f"[{c['n']}] 标题：{c.get('title') or ''}\n内容：{text}")
    user = ('问题：' + q + '\n\n证据：\n' + '\n\n'.join(evidence) +
            '\n\n请只依据以上证据回答。每个陈述事实的句子末尾必须标注引用编号，例如 [1]。'
            '如果证据不足以回答，只输出 JSON 的 insufficient。')
    return [{'role': 'system', 'content': system_prompt()},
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
        if parsed.path == '/':
            self.handle_index(t0)
        elif parsed.path == '/health':
            self.handle_health(t0)
        elif parsed.path == '/search':
            self.handle_search(parsed, t0)
        elif parsed.path == '/ask':
            self.handle_ask(parsed, t0)
        else:
            self._error(404, 'not_found', f'unknown path: {parsed.path}', t0)

    def handle_index(self, t0):
        index_path = Path(__file__).resolve().parent/'static/index.html'
        try:
            body = index_path.read_bytes()
        except OSError as exc:
            self._error(503, 'static_unavailable', f'{type(exc).__name__}: {exc}', t0)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)
        rec = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'path': self.path,
               'status': 200, 'took_ms': round((time.perf_counter()-t0)*1000, 3)}
        try:
            with LOG_LOCK:
                with LOG_PATH.open('a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False)+'\n')
        except Exception:
            pass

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
                         'version': VERSION, 'prompt_version': PROMPT_VERSION}, t0)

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
        intent = parse_time_intent(q)
        time_active = intent['type'] in ('explicit', 'relative', 'current')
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
            rows = Q.search(conn, expr, TIME_CANDIDATES if time_active else top, 3.0, 1.0)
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
        time_meta = {'type': intent['type'], 'changed': False}
        before_order = [row[0] for row in rows[:top]]
        t_time = time.perf_counter()
        if time_active and pconn is not None:
            try:
                rows, time_changed, time_meta = rerank_search_docs(
                    rows, used, q, pconn, intent, top)
                time_meta['changed'] = time_changed
            except Exception as exc:
                time_meta = {'type': intent['type'], 'changed': False,
                             'error': f'{type(exc).__name__}: {exc}'}
        time_rerank_ms = (time.perf_counter()-t_time)*1000
        time_reordered = before_order != [row[0] for row in rows[:top]]
        results, seen = [], set()
        t_snip = time.perf_counter()
        try:
            for r in rows:
                sha1 = r[0]
                if sha1 in seen: continue
                seen.add(sha1)
                result = {'rank': len(results)+1, 'url': r[1], 'title': r[2], 'sha1': sha1,
                          'pagerank': float(r[3] or 0),
                          'score': round(-float(r[7]), 6),
                          'snippet': snippet(pconn, sha1, r[2])}
                result.update(date_fields(sha1))
                results.append(result)
                if len(results) >= top: break
        finally:
            if pconn is not None: pconn.close()
        snippet_ms = (time.perf_counter()-t_snip)*1000
        took = round((time.perf_counter()-t0)*1000, 3)
        payload = {'query': q, 'top': top, 'took_ms': took, 'results': results,
                   'time_intent': time_meta['type'],
                   'time_changed': time_meta['changed'],
                   'time_reordered': time_reordered,
                   'time_meta': time_meta}
        t_json = time.perf_counter()
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        json_ms = (time.perf_counter()-t_json)*1000
        self._send(200, None, t0,
                   {'query': q, 'top': top, 'n': len(results), 'semantics': semantics, 'hits': hits,
                    'fts_ms': round(build_ms+search_ms, 3), 'build_ms': round(build_ms, 3),
                    'search_ms': round(search_ms, 3), 'snippet_ms': round(snippet_ms, 3),
                    'json_ms': round(json_ms, 3),
                    'time_rerank_ms': round(time_rerank_ms, 3),
                    'time_intent': time_meta['type'],
                    'time_changed': time_meta['changed'],
                    'time_reordered': time_reordered,
                    'time_meta': time_meta}, body=body)

    def handle_ask(self, parsed, t0):
        params = parse_qs(parsed.query, keep_blank_values=True)
        q = params.get('q', [None])[0]
        if q is None or not q.strip():
            self._error(400, 'bad_request', 'q is required and must be non-empty', t0); return
        if len(q) > MAX_Q:
            self._error(400, 'bad_request', f'q exceeds {MAX_Q} characters', t0); return

        t_ret = time.perf_counter()
        try:
            citations, used, semantics, nhits, pool_n, time_meta = retrieve_for_ask(q)
        except Exception as exc:
            self._error(503, 'retrieval_failed', f'{type(exc).__name__}: {exc}', t0,
                        {'query': q}); return
        retrieval_ms = (time.perf_counter()-t_ret)*1000
        base_extra = {'query': q, 'evidence_count': len(citations),
                      'retrieval_ms': round(retrieval_ms, 3), 'pool': pool_n,
                      'semantics': semantics, 'hits': nhits,
                      'prompt_version': PROMPT_VERSION,
                      'time_intent': time_meta['type'],
                      'time_changed': time_meta['changed'],
                      'time_meta': time_meta}

        judge_model = (LLM_JUDGE_MODEL or LLM_MODEL).strip()
        self_judge = not bool(LLM_JUDGE_MODEL)
        judge_independence = judge_independence_level()
        base_extra['judge_independence'] = judge_independence
        if not citations:
            took = round((time.perf_counter()-t0)*1000, 3)
            verification = {'performed': False, 'available': False,
                            'reason': 'no_evidence'}
            payload = {'query': q, 'status': 'refused', 'answer': None,
                       'reason': 'generator_insufficient',
                       'citations': [], 'evidence_count': 0, 'took_ms': took,
                       'generation_ms': 0.0, 'judge_ms': 0.0,
                       'model': LLM_MODEL, 'judge_model': judge_model,
                       'self_judge': self_judge,
                       'judge_independence': judge_independence,
                       'verification': verification}
            self._send(200, payload, t0, {**base_extra, 'ask_status': 'refused',
                                          'reason': 'generator_insufficient',
                                          'generation_ms': 0.0, 'judge_ms': 0.0})
            return

        t_llm = time.perf_counter()
        try:
            content, llm_error = call_llm(build_ask_messages(q, citations))
        except LLMConfigError as exc:
            self._error(503, 'llm_not_configured', str(exc), t0, base_extra); return
        generation_ms = (time.perf_counter()-t_llm)*1000

        if llm_error:
            extra = {**base_extra, 'generation_ms': round(generation_ms, 3),
                     'judge_ms': 0.0, 'model': LLM_MODEL,
                     'judge_model': judge_model, 'self_judge': self_judge}
            if llm_error in ('model_unavailable', 'timeout'):
                extra['proxy'] = proxy_flags()
            took = round((time.perf_counter()-t0)*1000, 3)
            verification = {'performed': False, 'available': False,
                            'reason': 'generation_failed'}
            payload = {'query': q, 'status': 'degraded', 'answer': None,
                       'reason': llm_error, 'citations': citations,
                       'evidence_count': len(citations), 'took_ms': took,
                       'generation_ms': round(generation_ms, 3), 'judge_ms': 0.0,
                       'model': LLM_MODEL, 'judge_model': judge_model,
                       'self_judge': self_judge,
                       'judge_independence': judge_independence,
                       'verification': verification}
            extra.update({'ask_status': 'degraded', 'reason': llm_error})
            self._send(200, payload, t0, extra)
            return

        t_parse = time.perf_counter()
        classified = classify_generated_answer(content, len(citations))
        parse_ms = (time.perf_counter()-t_parse)*1000
        extra = {**base_extra, 'generation_ms': round(generation_ms, 3),
                 'parse_ms': round(parse_ms, 3), 'judge_ms': 0.0,
                 'model': LLM_MODEL, 'judge_model': judge_model,
                 'self_judge': self_judge}

        if classified['status'] != 'answered':
            took = round((time.perf_counter()-t0)*1000, 3)
            verification = {'performed': False, 'available': False,
                            'reason': classified['reason']}
            payload = {'query': q, 'status': classified['status'], 'answer': None,
                       'reason': classified['reason'], 'citations': citations,
                       'evidence_count': len(citations), 'took_ms': took,
                       'generation_ms': round(generation_ms, 3), 'judge_ms': 0.0,
                       'model': LLM_MODEL, 'judge_model': judge_model,
                       'self_judge': self_judge,
                       'judge_independence': judge_independence,
                       'verification': verification}
            extra.update({'ask_status': classified['status'],
                          'reason': classified['reason']})
            self._send(200, payload, t0, extra)
            return

        t_judge = time.perf_counter()
        verdict = verify_answer(classified['answer'], citations)
        judge_ms = (time.perf_counter()-t_judge)*1000
        took = round((time.perf_counter()-t0)*1000, 3)
        status = 'degraded' if not verdict['ok'] else verdict['status']
        answer = classified['answer'] if status == 'answered' else None
        reason = verdict['reason']
        verification = verdict['verification']
        payload = {'query': q, 'status': status, 'answer': answer,
                   'reason': reason, 'citations': citations,
                   'evidence_count': len(citations), 'took_ms': took,
                   'generation_ms': round(generation_ms, 3),
                   'judge_ms': round(judge_ms, 3), 'model': LLM_MODEL,
                   'judge_model': judge_model, 'self_judge': self_judge,
                   'judge_independence': judge_independence,
                   'verification': verification}
        extra.update({'ask_status': status, 'reason': reason,
                      'judge_ms': round(judge_ms, 3),
                      'citation_support_rate': verification.get('citation_support_rate'),
                      'self_judge': self_judge})
        self._send(200, payload, t0, extra)

def main():
    global INDEX, PARA_DB, LOG_PATH, LLM_BASE_URL, LLM_MODEL, LLM_JUDGE_MODEL
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--index', default=str(DEFAULT_INDEX))
    ap.add_argument('--para', default=str(DEFAULT_PARA))
    ap.add_argument('--log', default=str(LOG_PATH))
    ap.add_argument('--llm-base-url', default='')
    ap.add_argument('--llm-model', default='')
    ap.add_argument('--llm-judge-model', default='')
    args = ap.parse_args()
    INDEX = Path(args.index).expanduser()
    PARA_DB = Path(args.para).expanduser()
    LOG_PATH = Path(args.log).expanduser()
    if args.llm_base_url:
        LLM_BASE_URL = args.llm_base_url.strip()
    if args.llm_model:
        LLM_MODEL = args.llm_model.strip()
    if args.llm_judge_model:
        LLM_JUDGE_MODEL = args.llm_judge_model.strip()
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
