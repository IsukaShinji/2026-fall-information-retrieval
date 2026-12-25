#!/usr/bin/env python3
"""D1.3: /health, /search, and /ask with claim-level citation verification."""
import argparse, html, json, os, re, sqlite3, sys, threading, time, unicodedata
import jieba
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote, unquote

HOME = Path.home(); WORK = HOME/'search3_work'


def _find_project_root():
    candidates = []
    env_root = os.environ.get('RAG_PROJECT_ROOT', '').strip()
    if env_root:
        candidates.append(Path(env_root).expanduser())
    here = Path(__file__).resolve()
    candidates.extend(here.parents)
    cwd = Path.cwd().resolve()
    candidates.append(cwd)
    candidates.extend(cwd.parents)
    candidates.append(Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论'))
    seen = set()
    for root in candidates:
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        if (root/'工具/search3/query_full_index_v2.py').is_file():
            return root
    return Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')


PROJECT = _find_project_root()
TOOL_DIR = PROJECT/'工具/search3'
LOG_DIR = WORK/'rag/logs'
DEFAULT_INDEX = WORK/'full_index_v2/full_index_544615_simhash.sqlite'
DEFAULT_PARA = WORK/'para_index_v1/para.sqlite'
DEFAULT_DATE = WORK/'date_sidecar_v2/date.sqlite'
MAX_Q = 512
VERSION = 'h51-20261128'
EMPTY_QUERY_MESSAGE = '查询无有效词项'
TIME_AS_OF = '2026-10-23'
TIME_NOW_YEAR = 2026
TIME_FACTOR = 0.8
TIME_LIST_FACTOR = 0.9
PHRASE_FACTOR_TITLE = 1.6
PHRASE_FACTOR_BODY = 1.1
PHRASE_FACTOR_NONE = 0.85
PHRASE_MIN_CHARS = 4
PHRASE_MAX_CHARS = 8
PHRASE_MAX_QUERY_CHARS = 16
PHRASE_CENTER_WORDS = (
    '学堂', '学院', '项目', '计划', '简章', '招生简章',
    '培养方案', '通知', '方案', '中心', '基地', '实验班', '拔尖班',
)
ENTITY_TREE_PATH = Path(__file__).resolve().with_name('entity_tree.json')
if not ENTITY_TREE_PATH.exists():
    ENTITY_TREE_PATH = PROJECT/'rag/current/entity_tree.json'
ENTITY_TREE_MAX_QUERY_CHARS = 60
ENTITY_TREE_ASK_MAX_QUERY_CHARS = 60
ENTITY_TREE_FACTOR_EXACT = 1.0
ENTITY_TREE_FACTOR_SAME_ROOT = 0.75
ENTITY_TREE_FACTOR_OTHER_ROOT = 0.6
ENTITY_TREE_FACTOR_NONE = 0.65
ENTITY_TREE_FACTOR_LIST_SAME_ROOT = 0.85
ENTITY_TREE_FACTOR_LIST_OTHER_ROOT = 0.75
ENTITY_TREE_FACTOR_LIST_NONE = 0.8
ENTITY_QUERY_ROOT_HINTS = {
    '金融': '财政金融学院',
    '金融学': '财政金融学院',
    '法律': '法学院',
    '法学': '法学院',
    '法律硕士': '法学院',
}


def _load_entity_tree(path):
    if not path.exists():
        return [], 0
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, list):
        return [], 0
    terms, seen = [], set()
    for group in payload:
        if not isinstance(group, dict):
            continue
        root = unicodedata.normalize(
            'NFKC', str(group.get('parent') or '')).strip()
        if not root:
            continue
        entries = [(root, 'parent', f'{root}:root')]
        for child in group.get('children') or []:
            value = unicodedata.normalize('NFKC', str(child or '')).strip()
            if value:
                entries.append((value, 'child', f'{root}:{value}'))
        for alias in group.get('aliases') or []:
            value = unicodedata.normalize('NFKC', str(alias or '')).strip()
            if value:
                entries.append((value, 'alias', f'{root}:root'))
        for term, kind, node_id in entries:
            key = (term, root, node_id)
            if key in seen:
                continue
            seen.add(key)
            terms.append({'term': term, 'root': root, 'kind': kind,
                          'node_id': node_id})
    kind_order = {'child': 0, 'alias': 1, 'parent': 2}
    terms.sort(key=lambda item: (-len(item['term']),
                                 kind_order.get(item['kind'], 9),
                                 item['term']))
    return terms, len(payload)


ENTITY_TREE_TERMS, ENTITY_TREE_PARENT_COUNT = _load_entity_tree(ENTITY_TREE_PATH)
PHRASE_STOP_TOKENS = {
    '的', '了', '和', '与', '及', '或', '在', '是', '对', '为', '有',
    '把', '被', '将', '从', '到', '中', '上', '下', '等', '这', '那',
    '什么', '哪些', '哪个', '怎么', '如何', '为什么', '何时', '哪里',
    '多少', '是否', '能否', '可以', '需要', '应该', '请问', '关于',
    '以及', '并且', '而且', '我们', '你们', '他们', '申请者', '条件',
    '要求', '情况', '相关', '吗', '呢', '吧', '啊', '呀',
}
PAGE_CACHE = OrderedDict()
PAGE_CACHE_LOCK = threading.Lock()
ATTACH_CACHE = OrderedDict()
ATTACH_CACHE_LOCK = threading.Lock()
ATTACH_CACHE_MAX = 512
ATTACH_EXTS = frozenset({
    '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.zip', '.rar',
})
PAGE_CACHE_TTL = 600.0
PAGE_CACHE_NEG_TTL = 60.0
PAGE_CACHE_MAX = 2000
ARCHIVE_NOTE = '原站不可用，以下是本地存档'


def _doc_top_k_from_env():
    raw = os.environ.get('RAG_DOC_TOP_K', '50').strip()
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 50
    return value if 1 <= value <= 200 else 50


DOC_TOP_K = _doc_top_k_from_env()
TIME_CANDIDATES = DOC_TOP_K
ENTITY_FACTOR = TIME_FACTOR

ENTITY_TERMS = {
    'degree': (
        '本科', '硕士', '博士',
    ),
    'major': (
        '法律(非法学)', '法律(法学)',
        '口译', '笔译', '金融', '法律', '新闻', '计算机', '会计', '统计',
        '经济学', '法学', '社会学', '工商管理', '公共管理', '人力资源管理',
        '市场营销', '财务管理', '国际贸易', '财政学', '税务', '保险',
        '汉语言文学', '哲学',
        '历史学', '档案学', '数学', '人工智能', '软件工程', '数据科学',
    ),
    'college': (
        '财政金融学院', '劳动人事学院', '新闻学院', '信息学院',
        '信息资源管理学院', '外国语学院', '商学院', '法学院', '经济学院',
        '公共管理学院', '统计学院', '环境学院', '农业与农村发展学院',
        '马克思主义学院', '社会与人口学院', '文学院', '历史学院', '哲学院',
        '艺术学院', '国际关系学院', '教育学院', '体育部',
        '高瓴人工智能学院', '明理书院', '苏州校区', '中法学院',
        '应用经济学院', '国际商学院', '计算机学院',
    ),
}
DEGREE_LEVEL_TERMS = ('本科', '硕士', '博士')
ENTITY_SPECIFIC_MAJORS = (
    re.compile(r'法律(?:硕士)?\s*[（(]\s*(?:非)?法学\s*[）)]'),
)
ENTITY_MAJOR_EXCLUSIONS = {
    '保险': ('医疗保险', '养老保险'),
    '统计': ('统计表', '统计人数'),
    '法律': ('法律法规', '非法学'),
    '新闻': ('新闻网站', '新闻网'),
}

for p in (WORK/'logs/run_pilot_1000.py', WORK/'logs/build_full_index_v2.py',
          TOOL_DIR/'query_full_index_v2.py', WORK/'rag/c0_5/c0_5_eval.py',
          WORK/'rag/c0/c0_eval.py', WORK/'rag/c0/c0_build.py'):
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
ENTITY_TEXT_CACHE = OrderedDict()
ENTITY_TEXT_LOCK = threading.Lock()
ENTITY_TEXT_MAX = 5000
ENTITY_SCAN_CACHE = OrderedDict()
ENTITY_SCAN_LOCK = threading.Lock()
ENTITY_SCAN_MAX = 2000
DF_CACHE = OrderedDict()
DF_LOCK = threading.Lock()
DF_MAX = 10000
PLAN_CACHE = OrderedDict()
PLAN_LOCK = threading.Lock()
PLAN_MAX = 2000
LOG_LOCK = threading.Lock()
LLM_KEY = os.environ.get('RAG_LLM_API_KEY', '').strip()
LLM_BASE_URL = os.environ.get('RAG_LLM_BASE_URL', '').strip()
LLM_JUDGE_KEY = os.environ.get('RAG_LLM_JUDGE_API_KEY', '').strip()
LLM_JUDGE_BASE_URL = os.environ.get('RAG_LLM_JUDGE_BASE_URL', '').strip()
LLM_MODEL = os.environ.get('RAG_LLM_MODEL', '').strip()
LLM_JUDGE_MODEL = os.environ.get('RAG_LLM_JUDGE_MODEL', '').strip()
PROMPT_VERSION = (os.environ.get('RAG_PROMPT_VERSION', 'v1') or 'v1').strip().lower()
if PROMPT_VERSION not in ('v1', 'v2'):
    PROMPT_VERSION = 'v1'
LLM_TIMEOUT = 30
CLAIM_SPLIT_RE = re.compile(r'(?<=[。！？\n])|(?<=\]；)')
ASK_DEDUPE_SIMHASH_MAX = 10
ASK_DEDUPE_JACCARD = 0.8
ASK_DEDUPE_MAX_DOCS = 50
ASK_ADJACENT_MAX_CHARS = 500
SEARCH_DEDUPE_JACCARD = 0.95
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
    """解析查询并生成 FTS 表达式。
    输入只读索引连接与原始查询；输出原词、有效词、表达式、语义与命中量。
    先用 AND 探测 10 篇门槛，不足再转 OR，并在超宽时按 df 删词。
    计划写入 LRU；纯标点/下划线返回 EMPTY，避免触发 MATCH ''。
    """
    with PLAN_LOCK:
        cached = PLAN_CACHE.get(q)
        if cached is not None:
            # 命中 LRU 计划缓存时直接复用，避免重复分词与 FTS 探测。
            PLAN_CACHE.move_to_end(q)
            return (list(cached[0]), list(cached[1]), cached[2], cached[3],
                    cached[4], cached[5])

    def remember(original, used, expr, semantics, hits, and_hits):
        with PLAN_LOCK:
            PLAN_CACHE[q] = (list(original), list(used), expr, semantics, hits,
                             int(and_hits))
            PLAN_CACHE.move_to_end(q)
            while len(PLAN_CACHE) > PLAN_MAX:
                PLAN_CACHE.popitem(last=False)
        return original, used, expr, semantics, hits, int(and_hits)

    max_or = 200000
    original = Q.tokenize(q)
    used = [t for t in original if t not in Q.DOMAIN_STOP] or list(original)
    if not any(re.search(r'[^\W_]', t, re.UNICODE) for t in used):
        # 纯标点/下划线按空查询短路，避免执行 MATCH ''。
        return remember(original, [], '', 'EMPTY', 0, 0)
    and_expr = ' '.join(Q.quote(t) for t in used)
    n, capped = probe_count(conn, and_expr, 10)
    and_hits = n
    if n >= 10:
        # AND 命中至少 10 篇即优先 AND，减少 OR 泛化。
        return remember(original, used, and_expr, 'AND', '>=10', and_hits)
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

    # OR 超过 20 万时按 df 最大词逐个删除，保留至少两个词。
    while n > max_or and len(ts) > 2:
        _, drop = max((exact_df(t), t) for t in ts)
        ts.remove(drop)
        expr = ' OR '.join(Q.quote(t) for t in ts)
        n, capped = probe_count(conn, expr, max_or + 1)
    hits = '>200000' if capped else n
    return remember(original, ts, expr, 'OR', hits, and_hits)

class _SafeRedirectHandler(HTTPRedirectHandler):
    """Block redirects that leave the *.ruc.edu.cn whitelist."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not page_url_allowed(newurl):
            raise URLError('redirect_blocked: ' + str(newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _probe_status(url, method):
    """Return an HTTP status for a 2s probe, or None on network/TLS failure."""
    request = Request(url, method=method,
                      headers={'User-Agent': 'RUC-RAG-H18/1.0'})
    opener = build_opener(_SafeRedirectHandler())
    try:
        with opener.open(request, timeout=2) as response:
            return int(getattr(response, 'status', 0) or 0)
    except HTTPError as exc:
        return int(exc.code)
    except Exception:
        return None


def probe_online(url):
    """HEAD-probe with a one-shot GET fallback on 405/501; cache by URL."""
    if not re.match(r'^https?://', url or '', re.I):
        return False
    now = time.time()
    with PAGE_CACHE_LOCK:
        cached = PAGE_CACHE.get(url)
        if cached is not None and cached[0] > now:
            PAGE_CACHE.move_to_end(url)
            return cached[1]
    status = _probe_status(url, 'HEAD')
    if status in (405, 501):
        status = _probe_status(url, 'GET')
    online = status is not None and 200 <= status < 400
    ttl = PAGE_CACHE_TTL if online else PAGE_CACHE_NEG_TTL
    with PAGE_CACHE_LOCK:
        PAGE_CACHE[url] = (now + ttl, online)
        PAGE_CACHE.move_to_end(url)
        while len(PAGE_CACHE) > PAGE_CACHE_MAX:
            PAGE_CACHE.popitem(last=False)
    return online


def page_url_allowed(url):
    """Only ruc.edu.cn and its subdomains may be probed or linked online."""
    host = (urlparse(url or '').hostname or '').lower().rstrip('.')
    return host == 'ruc.edu.cn' or host.endswith('.ruc.edu.cn')


def archive_markup(title, url, pub_date, body_html, footer):
    safe_title = html.escape(title or '未命名文档')
    safe_url = html.escape(url or '')
    if re.match(r'^https?://', url or '', re.I):
        url_block = '<a href="%s" rel="noopener noreferrer">%s</a>' % (
            safe_url, safe_url)
    else:
        url_block = safe_url or '未知'
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>%s - 本地存档</title><style>'
        'body{margin:0;background:#f6f7fb;color:#172033;'
        'font:16px/1.8 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}'
        'main{max-width:820px;margin:0 auto;padding:28px 20px 48px;background:#fff;'
        'min-height:100vh;box-shadow:0 0 30px rgba(24,39,75,.06)}'
        '.note{padding:10px 14px;border:1px solid #f0c36d;border-radius:10px;'
        'background:#fff5e7;color:#8a4b00;font-size:14px}'
        'h1{margin:20px 0 8px;font-size:26px;line-height:1.4}'
        '.meta{margin:0 0 22px;color:#667085;font-size:13px;word-break:break-all}'
        'p{margin:0 0 14px;white-space:pre-wrap;overflow-wrap:anywhere}'
        '.nobody{padding:14px 16px;border:1px dashed #d0d5dd;border-radius:10px;'
        'background:#f9fafb;color:#667085}'
        'footer{margin-top:30px;color:#667085;font-size:12px}'
        '</style></head><body><main>'
        '<div class="note">%s</div><h1>%s</h1>'
        '<div class="meta">原 URL：%s<br>发布日期：%s</div>'
        '<article>%s</article>'
        '<footer>%s</footer>'
        '</main></body></html>'
    ) % (safe_title, ARCHIVE_NOTE, safe_title, url_block,
         html.escape(str(pub_date or '未知')), body_html, html.escape(footer))


def archive_target(sha1):
    return '/archive?sha1=' + quote(sha1 or '', safe='')


def open_para():
    conn = sqlite3.connect('file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True, timeout=5)
    conn.execute('PRAGMA query_only=ON')
    return conn


def date_fields(sha1):
    if not sha1:
        return {'pub_date': None, 'date_source': None,
                'date_confidence': None, 'validity': None}
    return date_fields_many([sha1]).get(sha1) or {
        'pub_date': None, 'date_source': None,
        'date_confidence': None, 'validity': None}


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
        failed = False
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
        except (OSError, sqlite3.Error) as exc:
            failed = True
            sys.stderr.write(
                f'date sidecar read failed: {type(exc).__name__}: {exc}\n')
        with DATE_LOCK:
            for sha1 in missing:
                fields = found.get(sha1) or {
                    'pub_date': None, 'date_source': None,
                    'date_confidence': None, 'validity': None}
                fields_map[sha1] = dict(fields)
                if failed:
                    continue
                DATE_CACHE[sha1] = dict(fields)
                DATE_CACHE.move_to_end(sha1)
            if not failed:
                while len(DATE_CACHE) > DATE_MAX:
                    DATE_CACHE.popitem(last=False)
    return fields_map


TIME_RANGE_RE = re.compile(
    r'(?<!\d)((?:19|20)\d{2})\s*年?\s*[-—–至]\s*((?:19|20)\d{2})'
    r'\s*(?:(?:学年?|年度|年)|'
    r'(?=(?:学期|秋季|春季|第一学期|第二学期)))(?!\d)')
TIME_YEAR_RE = re.compile(r'(?<!\d)((?:19|20)\d{2})\s*(?:年|届)(?!\d)')
TIME_UPPER_RE = re.compile(
    r'(?<!\d)((?:19|20)\d{2})\s*年?\s*(?:及以前|以前|之前)')
TIME_SINCE_RE = re.compile(
    r'(?<!\d)((?:19|20)\d{2})\s*年?\s*(?:以后|之后|起)')
TIME_RELATIVE_UPPER_RE = re.compile(
    r'(?<!\d)(去年|前年)(?:[^，。！？；\n]{0,20}?)(?:及以前|以前|之前)')
TITLE_RANGE_RE = re.compile(
    r'(?<!\d)((?:19|20)\d{2})\s*年?\s*[-—–至]\s*((?:19|20)\d{2})(?!\d)')
TITLE_YEAR_RE = re.compile(
    r'(?<!\d)(?:(20(?:[0-2]\d|3[0-5]))\s*(?:年|届)'
    r'|(20(?:[0-2]\d|3[0-5]))'
    r'(?!\s*(?:元|名|人|号|室|页|条|米|分))(?!\d)'
    r'|(19\d{2})\s*(?:年|届))(?!\d)')
TIME_HISTORICAL_RE = re.compile(r'历年|往年|以往|过去几年|历史上')
TIME_EARLY_RE = re.compile(r'更早|早于')
TIME_CURRENT_RE = re.compile(r'最新|最近|目前|现在')


def expand_year_range(start, end):
    low, high = sorted((int(start), int(end)))
    if high - low + 1 <= 5:
        return list(range(low, high + 1))
    return [low, high]


def make_time_intent(kind, years=None, ranges=None, canonical_year=None,
                     upper=None, lower=None, recency=False):
    return {
        'type': kind,
        'years': sorted(set(int(year) for year in (years or []))),
        'ranges': list(ranges or []),
        'is_range': bool(ranges),
        'canonical_year': canonical_year,
        'upper': upper,
        'lower': lower,
        'recency': bool(recency),
    }


def parse_time_intent(query):
    text = str(query or '')
    relative_values = {'今年': TIME_NOW_YEAR, '去年': TIME_NOW_YEAR - 1,
                       '前年': TIME_NOW_YEAR - 2}
    upper_candidates, lower_candidates, boundary_spans = [], [], []
    upper_matches = list(TIME_UPPER_RE.finditer(text))
    for match in upper_matches:
        upper_candidates.append((match.start(), int(match.group(1))))
        boundary_spans.append(match.span())
    relative_chars = list(text)
    for match in upper_matches:
        relative_chars[match.start():match.end()] = (
            ' ' * (match.end() - match.start()))
    relative_text = ''.join(relative_chars)
    for match in TIME_RELATIVE_UPPER_RE.finditer(relative_text):
        upper_candidates.append((match.start(), relative_values[match.group(1)]))
        boundary_spans.append(match.span())
    for match in TIME_SINCE_RE.finditer(text):
        lower_candidates.append((match.start(), int(match.group(1))))
        boundary_spans.append(match.span())
    upper = max(value for _start, value in upper_candidates) \
        if upper_candidates else None
    lower = min(value for _start, value in lower_candidates) \
        if lower_candidates else None
    remaining_chars = list(text)
    for start, end in boundary_spans:
        remaining_chars[start:end] = ' ' * (end - start)
    remaining = ''.join(remaining_chars)
    years = set()
    ranges = []
    for start, end in TIME_RANGE_RE.findall(remaining):
        start, end = int(start), int(end)
        ranges.append((start, end))
        years.update(expand_year_range(start, end))
    years.update(int(year) for year in TIME_YEAR_RE.findall(remaining))
    ordered_years = sorted(years)
    boundary_years = [year for year in (upper, lower) if year is not None]
    all_years = sorted(set(ordered_years) | set(boundary_years))
    current = bool(TIME_CURRENT_RE.search(text))
    if ordered_years:
        canonical = ranges[0][0] if ranges else ordered_years[0]
        return make_time_intent(
            'explicit', ordered_years, ranges, canonical, upper, lower, current)
    if upper is not None or lower is not None:
        kind = 'historical_upper' if upper is not None else 'since'
        canonical = upper if upper is not None else lower
        recency = bool(current) if kind == 'since' else False
        return make_time_intent(
            kind, all_years, [], canonical, upper, lower, recency)
    relative_years = None
    if '今年' in text:
        relative_years = [TIME_NOW_YEAR]
    elif '去年' in text:
        relative_years = [TIME_NOW_YEAR - 1]
    elif '前年' in text:
        relative_years = [TIME_NOW_YEAR - 2]
    if relative_years and ('之前' in text or '以前' in text):
        return make_time_intent('current', [], [], None, upper, lower, True)
    if relative_years:
        return make_time_intent(
            'relative', relative_years, [], relative_years[0],
            upper, lower, relative_years == [TIME_NOW_YEAR])
    if current:
        return make_time_intent('current', [], [], None, upper, lower, True)
    if TIME_HISTORICAL_RE.search(text) or TIME_EARLY_RE.search(text):
        return make_time_intent('historical', [], [], None, upper, lower, False)
    return make_time_intent('none', [], [], None, upper, lower, False)


def classify_page(count, total):
    if total < 500:
        return 'list_page'
    if count >= 2:
        return 'content_page' if total / count >= 80 else 'list_page'
    return 'content_page' if total >= 800 else 'list_page'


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
        label = classify_page(row[0], row[1]) if row else 'list_page'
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
    if missing:
        failed = pconn is None
        if pconn is None:
            for sha1 in missing:
                labels[sha1] = 'list_page'
        else:
            try:
                for start in range(0, len(missing), 400):
                    chunk = missing[start:start + 400]
                    marks = ','.join('?' * len(chunk))
                    rows = pconn.execute(
                        'SELECT sha1,count(*),COALESCE(sum(length(text)),0) FROM para '
                        f'WHERE sha1 IN ({marks}) GROUP BY sha1', chunk).fetchall()
                    stats = {row[0]: (row[1], row[2]) for row in rows}
                    for sha1 in chunk:
                        count, total = stats.get(sha1, (0, 0))
                        labels[sha1] = classify_page(count, total)
            except Exception:
                failed = True
                for sha1 in missing:
                    labels[sha1] = 'list_page'
        if not failed:
            with PAGE_CLASS_LOCK:
                for sha1 in missing:
                    label = labels.get(sha1)
                    if label is None:
                        continue
                    PAGE_CLASS_CACHE[sha1] = label
                    PAGE_CLASS_CACHE.move_to_end(sha1)
                while len(PAGE_CLASS_CACHE) > PAGE_CLASS_MAX:
                    PAGE_CLASS_CACHE.popitem(last=False)
    return labels


def _normalize_entity_text(value):
    return unicodedata.normalize('NFKC', str(value or ''))


def _mask_term(chars, term):
    text = ''.join(chars)
    matched = False
    for match in re.finditer(re.escape(term), text):
        matched = True
        start, end = match.span()
        chars[start:end] = ' ' * (end - start)
    return matched


def _scan_entities(value):
    """Extract query/document entity terms after longest-first masking."""
    text = _normalize_entity_text(value)
    if len(text) <= 12000:
        with ENTITY_SCAN_LOCK:
            cached = ENTITY_SCAN_CACHE.get(text)
            if cached is not None:
                ENTITY_SCAN_CACHE.move_to_end(text)
                return {key: list(terms) for key, terms in cached.items()}

    degree = []
    for term in ENTITY_TERMS['degree']:
        if term in text:
            degree.append(term)
    degree = list(dict.fromkeys(degree))

    chars = list(text)
    college = []
    for term in sorted(ENTITY_TERMS['college'], key=len, reverse=True):
        if _mask_term(chars, term):
            college.append(term)

    major = []
    for pattern in ENTITY_SPECIFIC_MAJORS:
        matches = list(pattern.finditer(''.join(chars)))
        for match in matches:
            normalized = re.sub(r'\s+', '',
                                unicodedata.normalize('NFKC', match.group(0)))
            canonical = ('法律(非法学)' if '非法学' in normalized
                         else '法律(法学)')
            major.append(canonical)
            start, end = match.span()
            chars[start:end] = ' ' * (end - start)

    # Exclusions are masked before generic terms so "医疗保险" cannot
    # trigger "保险", and "法律法规" cannot trigger "法律".
    for exclusions in ENTITY_MAJOR_EXCLUSIONS.values():
        for exclusion in sorted(exclusions, key=len, reverse=True):
            _mask_term(chars, exclusion)
    for term in sorted(ENTITY_TERMS['major'], key=len, reverse=True):
        if _mask_term(chars, term):
            major.append(term)

    result = {
        'degree': list(dict.fromkeys(degree)),
        'major': list(dict.fromkeys(major)),
        'college': list(dict.fromkeys(college)),
    }
    if len(text) <= 12000:
        # Pure entity scan cache: same text always yields the same terms.
        with ENTITY_SCAN_LOCK:
            ENTITY_SCAN_CACHE[text] = {
                key: list(terms) for key, terms in result.items()}
            ENTITY_SCAN_CACHE.move_to_end(text)
            while len(ENTITY_SCAN_CACHE) > ENTITY_SCAN_MAX:
                ENTITY_SCAN_CACHE.popitem(last=False)
    return result


def extract_query_entities(query):
    return _scan_entities(query)


def entity_constraint_allowed(intent):
    """H7.1: current/historical affect time only, never entity reranking."""
    return True


def entity_conflict_terms(query_entities, title, first_para):
    text = f'{title or ""}\n{first_para or ""}'
    doc_entities = _scan_entities(text)
    title_entities = _scan_entities(title)
    conflicts = {}
    for category, query_terms in query_entities.items():
        if not query_terms:
            continue
        if category == 'degree':
            query_terms = [term for term in query_terms
                           if term in DEGREE_LEVEL_TERMS]
            if not query_terms:
                continue
            title_levels = [term for term in title_entities.get('degree', [])
                            if term in DEGREE_LEVEL_TERMS]
            if title_levels:
                if any(term in title_levels for term in query_terms):
                    continue
                alternatives = [term for term in title_levels
                                if term not in query_terms]
                if alternatives:
                    conflicts[category] = alternatives
                continue
        doc_terms = doc_entities.get(category, [])
        college_context = '\n'.join(doc_entities.get('college', []))
        if any(term in doc_terms or
               (category == 'major' and term in college_context)
               for term in query_terms):
            continue
        if category == 'degree':
            alternatives = [term for term in DEGREE_LEVEL_TERMS
                            if term not in query_terms and term in doc_terms]
        else:
            alternatives = [term for term in doc_terms
                            if term not in query_terms]
        if alternatives:
            conflicts[category] = alternatives
    return conflicts


def entity_text_many(sha1s, pconn):
    """Return cached title-independent text for the first two paragraphs."""
    unique = list(dict.fromkeys(sha1 for sha1 in sha1s if sha1))
    texts, missing = {}, []
    with ENTITY_TEXT_LOCK:
        for sha1 in unique:
            cached = ENTITY_TEXT_CACHE.get(sha1)
            if cached is not None:
                ENTITY_TEXT_CACHE.move_to_end(sha1)
                texts[sha1] = cached
            else:
                missing.append(sha1)
    if missing and pconn is not None:
        found = {sha1: [] for sha1 in missing}
        for start in range(0, len(missing), 400):
            chunk = missing[start:start + 400]
            marks = ','.join('?' * len(chunk))
            rows = pconn.execute(
                'SELECT sha1,para_id,text FROM ('
                'SELECT sha1,para_id,text,'
                'ROW_NUMBER() OVER (PARTITION BY sha1 ORDER BY para_id) AS rn '
                f'FROM para WHERE sha1 IN ({marks})'
                ') WHERE rn<=2 ORDER BY sha1,para_id',
                chunk).fetchall()
            for sha1, _para_id, text in rows:
                if len(found[sha1]) < 2:
                    found[sha1].append(text or '')
        with ENTITY_TEXT_LOCK:
            for sha1 in missing:
                text = '\n'.join(found.get(sha1, []))
                texts[sha1] = text
                ENTITY_TEXT_CACHE[sha1] = text
                ENTITY_TEXT_CACHE.move_to_end(sha1)
            while len(ENTITY_TEXT_CACHE) > ENTITY_TEXT_MAX:
                ENTITY_TEXT_CACHE.popitem(last=False)
    else:
        for sha1 in missing:
            texts[sha1] = ''
    return texts


def first_para_many(sha1s, pconn):
    """Compatibility alias; H7.1 conflict scans use the first two paragraphs."""
    return entity_text_many(sha1s, pconn)


def entity_doc_info(query, docs, pconn):
    query_entities = extract_query_entities(query)
    diagnostic = {'query_entities': query_entities, 'docs': 0,
                  'content_docs': 0, 'conflicting': 0, 'changed': False,
                  'downweighted': 0, 'conflicts': {}}
    if not any(query_entities.values()):
        return {}, diagnostic
    if not (query_entities.get('degree') or query_entities.get('major')):
        diagnostic['skipped'] = 'college_only'
        return {}, diagnostic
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
    diagnostic['content_docs'] = len(content)
    first_paras = entity_text_many([sha1 for sha1, _title in content], pconn)
    factors, conflicts = {}, {}
    for sha1, title in content:
        hit = entity_conflict_terms(query_entities, title, first_paras.get(sha1, ''))
        if hit:
            factors[sha1] = ENTITY_FACTOR
            conflicts[sha1] = hit
    diagnostic['conflicts'] = conflicts
    diagnostic['conflicting'] = len(factors)
    diagnostic['downweighted'] = len(factors)
    diagnostic['changed'] = bool(factors)
    return factors, diagnostic


def rerank_paragraphs_entities(scored, query, pconn):
    if not scored:
        return scored, False, {'changed': False, 'reordered': False}
    factors, diagnostic = entity_doc_info(
        query, [(para['sha1'], para.get('title')) for _score, para in scored], pconn)
    if not factors:
        diagnostic['reordered'] = False
        return scored, False, diagnostic
    adjusted = [(score * factors.get(para['sha1'], 1.0), para)
                for score, para in scored]
    adjusted.sort(key=lambda z: (-z[0], z[1]['sha1'], z[1]['char_start']))
    diagnostic['reordered'] = ([para['para_id'] for _score, para in adjusted] !=
                               [para['para_id'] for _score, para in scored])
    return adjusted, True, diagnostic


def rerank_search_docs_entities(rows, query, pconn, visible=None):
    diagnostic = {'changed': False, 'downweighted': 0}
    if pconn is None or not rows:
        return rows, False, diagnostic
    factors, diagnostic = entity_doc_info(
        query, [(row[0], row[2]) for row in rows], pconn)
    if not factors:
        return rows, False, diagnostic
    order = {row[0]: index for index, row in enumerate(rows)}
    adjusted = []
    for row in rows:
        factor = factors.get(row[0], 1.0)
        score = float(row[7])
        ranked = score / factor if score > 0 else score * factor
        adjusted.append(row[:7] + (ranked,))
    adjusted.sort(key=lambda row: (float(row[7]), order[row[0]]))
    return adjusted, True, diagnostic


def rerank_search_docs_title_cov(rows, used, penalized_shas=None, weight=0.30,
                                 min_cov=0.60, min_terms=3):
    """M3b：/search 标题词覆盖提权（带冲突/降权豁免）。

    输入候选行、查询词项与禁止再提权的 sha1 集合；输出调整后行、是否变化与诊断。
    仅对非空标题且不在 penalized_shas 内的行，按查询词项在标题中的覆盖比例提权；
    时间/实体冲突降权行与空标题行保持原分，避免提权冲突破坏既有约束。
    """
    if not rows or len(used) < min_terms:
        return rows, False, {'changed': False, 'boosted': 0, 'skipped_penalized': 0}
    terms = [unicodedata.normalize('NFKC', str(t)).lower()
             for t in used if str(t).strip()]
    if len(terms) < min_terms:
        return rows, False, {'changed': False, 'boosted': 0, 'skipped_penalized': 0}
    penalized = set(penalized_shas or ())
    order = {row[0]: i for i, row in enumerate(rows)}
    adjusted = []
    boosted = 0
    skipped_penalized = 0
    for row in rows:
        sha1 = row[0]
        title = (row[2] or '').strip()
        score = float(row[7])
        if title and sha1 in penalized:
            skipped_penalized += 1
        if title and sha1 not in penalized:
            title_norm = unicodedata.normalize('NFKC', title).lower()
            hits = sum(1 for t in terms if t in title_norm)
            cov = hits / len(terms)
            if cov >= min_cov:
                factor = 1.0 + weight * cov
                ranked = score / factor if score > 0 else score * factor
                adjusted.append(row[:7] + (ranked,))
                boosted += 1
                continue
        adjusted.append(row)
    if boosted == 0:
        return rows, False, {'changed': False, 'boosted': 0,
                             'skipped_penalized': skipped_penalized}
    adjusted.sort(key=lambda row: (float(row[7]), order[row[0]]))
    return adjusted, True, {'changed': True, 'boosted': boosted,
                            'skipped_penalized': skipped_penalized,
                            'weight': weight, 'min_cov': min_cov}


def _entity_tree_matches(value):
    text = _normalize_entity_text(value)
    haystack = text
    matches = []
    for item in ENTITY_TREE_TERMS:
        term = item['term']
        hits = []
        pos = 0
        while True:
            start = haystack.find(term, pos)
            if start < 0:
                break
            end = start + len(term)
            hits.append((start, end))
            pos = end
        if not hits:
            continue
        matches.extend((start, end, item) for start, end in hits)
        chars = list(haystack)
        for start, end in hits:
            chars[start:end] = ' ' * (end - start)
        haystack = ''.join(chars)
    return matches


def entity_tree_query_info(query, max_chars=None):
    limit = ENTITY_TREE_MAX_QUERY_CHARS if max_chars is None else max_chars
    text = _normalize_entity_text(query)
    compact = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', '', text)
    if not compact or len(compact) > limit:
        return None
    matches = _entity_tree_matches(text)
    roots = {item['root'] for _start, _end, item in matches}
    for term, root in ENTITY_QUERY_ROOT_HINTS.items():
        if term not in text:
            continue
        if term in ('法律', '法学') and ('法律法规' in text or '非法学' in text):
            continue
        roots.add(root)
    if not matches and len(roots) < 2:
        return None
    kind_order = {'child': 0, 'alias': 1, 'parent': 2}
    if len(roots) >= 2:
        return {'root': None, 'roots': sorted(roots), 'multi_root': True,
                'matched_nodes': sorted({item['term'] for _s, _e, item in matches}),
                'node': None, 'kind': None, 'node_id': None,
                'query_chars': len(compact)}
    _start, _end, item = min(
        matches, key=lambda match: (kind_order.get(match[2]['kind'], 9),
                                    -len(match[2]['term']), match[0]))
    return {'root': item['root'], 'roots': sorted(roots), 'multi_root': False,
            'matched_nodes': [item['term']], 'node': item['term'],
            'kind': item['kind'], 'node_id': item['node_id'],
            'query_chars': len(compact)}


def entity_tree_doc_info(query, docs, pconn, max_chars=None):
    """计算短 query 的实体树分级降权因子。
    输入 query、候选文档与段落库连接；输出 sha1→factor 和诊断字段。
    /search 与 /ask 均默认 ≤60 字；仅命中单一 root 时生效，多 root 豁免。
    exact 保持 1.0；同院/其他/无单位按 content 或 list 常量系数降权。
    只读标题和前两段，避免把跨院通知整体误杀。
    """
    text = _normalize_entity_text(query)
    compact = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', '', text)
    diagnostic = {'query_chars': len(compact), 'eligible': False,
                  'root': None, 'roots': [], 'multi_root': False,
                  'matched_nodes': [], 'query_node': None, 'kind': None,
                  'docs': 0, 'content_docs': 0, 'exact': 0,
                  'same_root': 0, 'other_root': 0, 'no_unit': 0,
                  'same_root_content': 0, 'same_root_list': 0,
                  'other_root_content': 0, 'other_root_list': 0,
                  'no_unit_content': 0, 'no_unit_list': 0,
                  'downweighted': 0, 'changed': False}
    limit = ENTITY_TREE_MAX_QUERY_CHARS if max_chars is None else max_chars
    if len(compact) > limit:
        # 过长的 query 跳过实体树降权，避免超长句误匹配。
        diagnostic['skipped'] = 'query_too_long'
        return {}, diagnostic
    query_info = entity_tree_query_info(query, max_chars=limit)
    if query_info is None:
        diagnostic['skipped'] = 'no_query_node'
        return {}, diagnostic
    diagnostic.update({'eligible': True, 'root': query_info['root'],
                       'roots': query_info['roots'],
                       'multi_root': query_info['multi_root'],
                       'matched_nodes': query_info['matched_nodes'],
                       'query_node': query_info['node'],
                       'kind': query_info['kind']})
    if query_info['multi_root']:
        # 命中 ≥2 个 root 时豁免，避免跨院查询被单一学院规则误伤。
        diagnostic['skipped'] = 'multi_root'
        diagnostic['downweighted'] = 0
        diagnostic['changed'] = False
        return {}, diagnostic
    unique_docs, seen = [], set()
    for sha1, title in docs:
        if not sha1 or sha1 in seen:
            continue
        seen.add(sha1)
        unique_docs.append((sha1, title))
    diagnostic['docs'] = len(unique_docs)
    classes = page_class_many([sha1 for sha1, _title in unique_docs], pconn)
    content = [(sha1, title) for sha1, title in unique_docs
               if classes.get(sha1) == 'content_page']
    diagnostic['content_docs'] = len(content)
    first_paras = entity_text_many([sha1 for sha1, _title in unique_docs], pconn)
    factors = {}
    for sha1, title in unique_docs:
        is_content = classes.get(sha1) == 'content_page'
        matches = _entity_tree_matches(
            f'{title or ""}\n{first_paras.get(sha1, "")}')
        if any(item['node_id'] == query_info['node_id']
               for _start, _end, item in matches):
            # exact 节点保持 1.0，不再降权。
            diagnostic['exact'] += 1
            continue
        roots = {item['root'] for _start, _end, item in matches}
        # 同院/其他/无单位按 content 或 list 的树系数分级降权。
        if query_info['root'] in roots:
            diagnostic['same_root'] += 1
            if is_content:
                factor = ENTITY_TREE_FACTOR_SAME_ROOT
                diagnostic['same_root_content'] += 1
            else:
                factor = ENTITY_TREE_FACTOR_LIST_SAME_ROOT
                diagnostic['same_root_list'] += 1
        elif roots:
            diagnostic['other_root'] += 1
            if is_content:
                factor = ENTITY_TREE_FACTOR_OTHER_ROOT
                diagnostic['other_root_content'] += 1
            else:
                factor = ENTITY_TREE_FACTOR_LIST_OTHER_ROOT
                diagnostic['other_root_list'] += 1
        else:
            diagnostic['no_unit'] += 1
            if is_content:
                factor = ENTITY_TREE_FACTOR_NONE
                diagnostic['no_unit_content'] += 1
            else:
                factor = ENTITY_TREE_FACTOR_LIST_NONE
                diagnostic['no_unit_list'] += 1
        factors[sha1] = factor
    diagnostic['downweighted'] = len(factors)
    diagnostic['changed'] = bool(factors)
    return factors, diagnostic


def rerank_paragraphs_entity_tree(scored, query, pconn):
    if not scored:
        return scored, False, {'changed': False, 'reordered': False}
    factors, diagnostic = entity_tree_doc_info(
        query, [(para['sha1'], para.get('title')) for _score, para in scored], pconn,
        max_chars=ENTITY_TREE_ASK_MAX_QUERY_CHARS)
    if not factors:
        diagnostic['reordered'] = False
        return scored, False, diagnostic
    adjusted = [(score * factors.get(para['sha1'], 1.0), para)
                for score, para in scored]
    adjusted.sort(key=lambda z: (-z[0], z[1]['sha1'], z[1]['char_start']))
    diagnostic['reordered'] = ([para['para_id'] for _score, para in adjusted] !=
                               [para['para_id'] for _score, para in scored])
    return adjusted, True, diagnostic


def rerank_search_docs_entity_tree(rows, query, pconn, visible=None):
    diagnostic = {'changed': False, 'downweighted': 0}
    if pconn is None or not rows:
        return rows, False, diagnostic
    factors, diagnostic = entity_tree_doc_info(
        query, [(row[0], row[2]) for row in rows], pconn)
    if not factors:
        return rows, False, diagnostic
    order = {row[0]: index for index, row in enumerate(rows)}
    adjusted = []
    for row in rows:
        factor = factors.get(row[0], 1.0)
        score = float(row[7])
        ranked = score / factor if score > 0 else score * factor
        adjusted.append(row[:7] + (ranked,))
    adjusted.sort(key=lambda row: (float(row[7]), order[row[0]]))
    return adjusted, True, diagnostic


def phrase_candidates(query):
    """Return {phrase: {has_center, pos}} for 4-8 char token-boundary runs."""
    text = unicodedata.normalize('NFKC', query or '')
    compact = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', '', text)
    if not (PHRASE_MIN_CHARS <= len(compact) <= PHRASE_MAX_QUERY_CHARS):
        return {}
    found = {}
    for run in re.findall(r'[\u4e00-\u9fffA-Za-z0-9]+', text):
        tokens = [token.strip() for token in jieba.cut(run) if token.strip()]
        segments, current = [], []
        for token in tokens:
            if (token in PHRASE_STOP_TOKENS or
                    not re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9]+', token)):
                if current:
                    segments.append(current)
                    current = []
                continue
            current.append(token)
        if current:
            segments.append(current)
        for segment in segments:
            for start in range(len(segment)):
                joined = ''
                for token in segment[start:]:
                    joined += token
                    length = len(joined)
                    if length < PHRASE_MIN_CHARS:
                        continue
                    if length > PHRASE_MAX_CHARS:
                        break
                    has_center = any(word in joined
                                     for word in PHRASE_CENTER_WORDS)
                    entry = found.get(joined)
                    if entry is None:
                        found[joined] = {'has_center': has_center,
                                         'pos': len(found)}
                    elif has_center:
                        entry['has_center'] = True
    return found


def phrase_texts_many(sha1s, pconn):
    """Load paragraph text for phrase checks; called only for top-50 docs."""
    unique = list(dict.fromkeys(sha1 for sha1 in sha1s if sha1))
    parts = {sha1: [] for sha1 in unique}
    if pconn is not None:
        for start in range(0, len(unique), 400):
            chunk = unique[start:start + 400]
            marks = ','.join('?' * len(chunk))
            rows = pconn.execute(
                f'SELECT sha1,text FROM para WHERE sha1 IN ({marks}) '
                'ORDER BY sha1,para_id', chunk).fetchall()
            for sha1, text in rows:
                parts.setdefault(sha1, []).append(text or '')
    return {sha1: '\n'.join(values) for sha1, values in parts.items()}


def choose_query_phrase(query, docs, body_texts=None):
    candidates = phrase_candidates(query)
    diagnostic = {'candidates': len(candidates), 'phrase': None,
                  'title_hits': 0, 'body_hits': 0}
    if not candidates:
        return None, diagnostic
    centered = [phrase for phrase, info in candidates.items()
                if info['has_center']]
    pool = centered or list(candidates)
    scored = []
    for phrase in pool:
        hits = sum(1 for _sha1, title in docs
                   if phrase in (title or ''))
        scored.append((phrase, hits, candidates[phrase]['pos']))
    with_title = [item for item in scored if item[1] > 0]
    if with_title:
        with_title.sort(key=lambda item: (item[1], -len(item[0]), item[2]))
        phrase, hits, _pos = with_title[0]
        diagnostic.update({'phrase': phrase, 'title_hits': hits})
        return phrase, diagnostic
    if body_texts is None:
        pool.sort(key=lambda phrase: (-len(phrase), candidates[phrase]['pos']))
        phrase = pool[0]
        diagnostic['phrase'] = phrase
        return phrase, diagnostic
    with_body = []
    for phrase in pool:
        hits = sum(1 for sha1, _title in docs
                   if phrase in (body_texts.get(sha1) or ''))
        if hits:
            with_body.append((phrase, hits, candidates[phrase]['pos']))
    if not with_body:
        return None, diagnostic
    with_body.sort(key=lambda item: (-item[1], -len(item[0]), item[2]))
    phrase, hits, _pos = with_body[0]
    diagnostic.update({'phrase': phrase, 'body_hits': hits})
    return phrase, diagnostic


def phrase_doc_info(query, docs, pconn, body_texts=None, conflict_shas=None):
    """Return {sha1: factor} for content pages using the query's title phrase.
    Entity major/degree conflicts cap the phrase factor at 1.0; no conflict is
    changed, so title/body boosts only apply outside the conflict set.
    """
    diagnostic = {'phrase': None, 'docs': 0, 'content_docs': 0,
                  'title_hits': 0, 'body_hits': 0, 'none_hits': 0,
                  'boosted': 0, 'downweighted': 0, 'changed': False,
                  'capped': 0}
    unique_docs = []
    seen = set()
    for sha1, title in docs:
        if not sha1 or sha1 in seen:
            continue
        seen.add(sha1)
        unique_docs.append((sha1, title))
    diagnostic['docs'] = len(unique_docs)
    if not unique_docs:
        return {}, diagnostic
    classes = page_class_many([sha1 for sha1, _title in unique_docs], pconn)
    content = [(sha1, title) for sha1, title in unique_docs
               if classes.get(sha1) == 'content_page']
    diagnostic['content_docs'] = len(content)
    if not content:
        return {}, diagnostic
    if body_texts is None:
        body_texts = phrase_texts_many([sha1 for sha1, _title in content], pconn)
    phrase, selection = choose_query_phrase(query, content, body_texts)
    diagnostic.update(selection)
    if not phrase:
        return {}, diagnostic
    diagnostic['title_hits'] = 0
    diagnostic['body_hits'] = 0
    factors = {}
    for sha1, title in content:
        if phrase in (title or ''):
            factors[sha1] = PHRASE_FACTOR_TITLE
            diagnostic['title_hits'] += 1
        elif phrase in (body_texts.get(sha1) or ''):
            factors[sha1] = PHRASE_FACTOR_BODY
            diagnostic['body_hits'] += 1
        else:
            factors[sha1] = PHRASE_FACTOR_NONE
            diagnostic['none_hits'] += 1
    if conflict_shas:
        for sha1 in conflict_shas:
            if factors.get(sha1, 0.0) > 1.0:
                factors[sha1] = 1.0
                diagnostic['capped'] += 1
    diagnostic['boosted'] = diagnostic['title_hits'] + diagnostic['body_hits']
    diagnostic['downweighted'] = diagnostic['none_hits']
    diagnostic['changed'] = bool(factors)
    return factors, diagnostic


def rerank_paragraphs_phrase(scored, query, pconn, body_texts=None):
    if not scored:
        return scored, False, {'changed': False, 'reordered': False}
    docs = [(para['sha1'], para.get('title')) for _score, para in scored]
    conflict_factors, _conflict_diag = entity_doc_info(query, docs, pconn)
    factors, diagnostic = phrase_doc_info(
        query, docs, pconn, body_texts=body_texts,
        conflict_shas=set(conflict_factors))
    if not factors:
        diagnostic['reordered'] = False
        return scored, False, diagnostic
    adjusted = [(score * factors.get(para['sha1'], 1.0), para)
                for score, para in scored]
    adjusted.sort(key=lambda z: (-z[0], z[1]['sha1'], z[1]['char_start']))
    diagnostic['reordered'] = ([para['para_id'] for _score, para in adjusted] !=
                               [para['para_id'] for _score, para in scored])
    return adjusted, True, diagnostic


def rerank_search_docs_phrase(rows, query, pconn):
    diagnostic = {'phrase': None, 'changed': False, 'downweighted': 0}
    if pconn is None or not rows:
        return rows, False, diagnostic
    docs = [(row[0], row[2]) for row in rows]
    conflict_factors, _conflict_diag = entity_doc_info(query, docs, pconn)
    factors, diagnostic = phrase_doc_info(
        query, docs, pconn, conflict_shas=set(conflict_factors))
    if not factors:
        return rows, False, diagnostic
    order = {row[0]: index for index, row in enumerate(rows)}
    adjusted = []
    for row in rows:
        factor = factors.get(row[0], 1.0)
        score = float(row[7])
        ranked = score / factor if score > 0 else score * factor
        adjusted.append(row[:7] + (ranked,))
    adjusted.sort(key=lambda row: (float(row[7]), order[row[0]]))
    return adjusted, True, diagnostic


def usable_time_date(fields):
    pub_date = fields.get('pub_date')
    return (fields.get('validity') == 'valid' and isinstance(pub_date, str) and
            pub_date <= TIME_AS_OF and
            fields.get('date_source') != 'P6:attr=starttime')


def title_year_info(title):
    text = str(title or '')
    ranges, spans = [], []
    for match in TITLE_RANGE_RE.finditer(text):
        start, end = int(match.group(1)), int(match.group(2))
        ranges.append((start, end))
        spans.append(match.span())
    chars = list(text)
    for start, end in spans:
        chars[start:end] = ' ' * (end - start)
    years = {int(match.group(1) or match.group(2) or match.group(3))
             for match in TITLE_YEAR_RE.finditer(''.join(chars))}
    return {'years': years, 'ranges': ranges}


def title_years(title):
    info = title_year_info(title)
    years = set(info['years'])
    for start, end in info['ranges']:
        years.update((start, end))
    return years


def title_matches(intent, info, candidate_years=None):
    years = set(candidate_years if candidate_years is not None
                else intent['years'])
    if info['years'] & years:
        return True
    return any(start in years for start, _end in info['ranges'])


def bounds_allow_year(year, upper, lower):
    if year is None:
        return False
    if upper is not None and lower is not None:
        if lower <= upper:
            return lower <= year <= upper
        return year <= upper or year >= lower
    if upper is not None:
        return year <= upper
    if lower is not None:
        return year >= lower
    return True


def title_in_bounds(info, upper, lower):
    if upper is None and lower is None:
        return True
    if any(bounds_allow_year(year, upper, lower) for year in info['years']):
        return True
    for start, end in info['ranges']:
        low, high = sorted((start, end))
        if upper is not None and lower is not None:
            if lower <= upper:
                if low <= upper and high >= lower:
                    return True
            elif low <= upper or high >= lower:
                return True
        elif upper is not None:
            if low <= upper:
                return True
        elif high >= lower:
            return True
    return False


def bounds_overlap_window(upper, lower, window):
    return bool(window) and any(
        bounds_allow_year(year, upper, lower) for year in window)


def apply_list_time_factors(factors, list_infos, intent, exact_years=None):
    """对带日期的 list_page 施加半强度时间降权。
    输入共享 factors、list 文档信息、意图与精确年份；返回标记数量。
    仅 explicit 或 recency 生效；2020 年前的有效日期才受影响。
    精确目标年跳过；factor 取 TIME_LIST_FACTOR=0.9 与原因子的较小值。
    """
    if not list_infos or not (intent['type'] == 'explicit' or intent['recency']):
        # 只对 explicit/recency 的 dated list_page 生效。
        return 0
    marked = 0
    for sha1, info in list_infos.items():
        year = info['year']
        if year is None or year >= 2020:
            # 无日期或 2020 年及以后不降权。
            continue
        if intent['type'] == 'explicit' and exact_years and year in exact_years:
            # 明确点年份命中时跳过。
            continue
        # list_page 只用 0.9 的半强度系数。
        factors[sha1] = min(factors.get(sha1, 1.0), TIME_LIST_FACTOR)
        marked += 1
    return marked


def time_doc_info(intent, docs, pconn):
    """计算文档级时间降权因子。
    输入时间意图、文档列表与段落库连接；输出 sha1→factor 和诊断字段。
    explicit/relative 用 ±1 年窗口，historical_upper/since 用上下界护栏。
    content_page 用 0.8，list_page 由 apply_list_time_factors 用 0.9 降权。
    未来年护栏与标题命中先保护，避免把明确目标年误降。
    """
    diagnostic = {'type': intent['type'], 'years': intent['years'],
                  'recency': intent['recency'], 'upper': intent.get('upper'),
                  'lower': intent.get('lower'), 'is_range': intent.get('is_range'),
                  'canonical_year': intent.get('canonical_year'),
                  'docs': 0, 'content_docs': 0, 'list_docs': 0,
                  'eligible': 0, 'title_matched': 0, 'in_window': 0,
                  'has_recent': False,
                  'downweighted': 0, 'list_downweighted': 0, 'changed': False}
    if intent['type'] in ('none', 'historical'):
        # none/historical 不降权，避免把“历年”类查询误伤。
        return {}, diagnostic
    window = None
    if intent['type'] in ('explicit', 'relative') and intent['years']:
        # explicit/relative 允许目标年 ±1 年窗口，兼容发布年与标题年错位。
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
    list_pages = [(sha1, title) for sha1, title in unique_docs
                  if classes.get(sha1) == 'list_page']
    fields_map = date_fields_many([sha1 for sha1, _title in content + list_pages])
    content_ids = {sha1 for sha1, _title in content}
    infos, list_infos = {}, {}
    for sha1, title in content + list_pages:
        fields = fields_map.get(sha1) or {
            'pub_date': None, 'date_source': None,
            'date_confidence': None, 'validity': None}
        year = None
        if usable_time_date(fields):
            prefix = fields['pub_date'][:4]
            if prefix.isdigit():
                year = int(prefix)
        info = {'year': year, 'title': title_year_info(title)}
        if sha1 in content_ids:
            infos[sha1] = info
            diagnostic['eligible'] += int(year is not None)
        else:
            list_infos[sha1] = info
    diagnostic['content_docs'] = len(infos)
    diagnostic['list_docs'] = len(list_infos)
    factors = {}
    upper = intent.get('upper')
    lower = intent.get('lower')
    years = set(intent['years'])
    if years and min(years) > TIME_NOW_YEAR:
        # 未来年护栏：目标年全 > 2026 且无命中时不重排。
        future_title_hits = {sha1 for sha1, info in infos.items()
                             if title_matches(intent, info['title'], years)}
        future_date_hits = {sha1 for sha1, info in infos.items()
                            if info['year'] in years}
        if not future_title_hits and not future_date_hits:
            diagnostic['future_guard'] = True
            diagnostic['list_downweighted'] = 0
            return {}, diagnostic
    # list_page 只施加 0.9 的半强度惩罚。
    diagnostic['list_downweighted'] = apply_list_time_factors(
        factors, list_infos, intent,
        set(intent['years']) if intent['type'] == 'explicit' else None)
    if intent['type'] in ('historical_upper', 'since'):
        # 上/下界只降界外文档；标题命中与界内日期保留原分。
        upper = intent.get('upper')
        lower = intent.get('lower')
        title_hits, in_window = set(), set()
        for sha1, info in infos.items():
            title_hit = title_in_bounds(info['title'], upper, lower)
            date_hit = bounds_allow_year(info['year'], upper, lower)
            if title_hit:
                title_hits.add(sha1)
            if title_hit or date_hit:
                in_window.add(sha1)
        diagnostic['title_matched'] = len(title_hits)
        diagnostic['in_window'] = len(in_window)
        for sha1, info in infos.items():
            year = info['year']
            if year is None or sha1 in in_window or sha1 in title_hits:
                continue
            factors[sha1] = TIME_FACTOR
        if intent['type'] == 'since' and intent['recency']:
            diagnostic['has_recent'] = any(
                info['year'] is not None and info['year'] >= 2024
                for info in infos.values())
            if diagnostic['has_recent']:
                guard_years = set(intent['years'])
                for sha1, info in infos.items():
                    if sha1 in title_hits:
                        continue
                    year = info['year']
                    if (year is not None and year < 2020 and
                            year not in guard_years and
                            not (lower is not None and year >= lower)):
                        factors[sha1] = TIME_FACTOR
        diagnostic['downweighted'] = len(factors)
        diagnostic['changed'] = bool(factors)
        return factors, diagnostic
    if window is not None:
        title_hits = set()
        if intent['type'] == 'explicit':
            exact = set(intent['years'])
            title_hits = {sha1 for sha1, info in infos.items()
                          if title_matches(intent, info['title'], exact)}
            if not title_hits:
                title_hits = {sha1 for sha1, info in infos.items()
                              if title_matches(intent, info['title'], window)}
        date_hits = {sha1 for sha1, info in infos.items()
                     if info['year'] is not None and info['year'] in window}
        in_window = title_hits | date_hits
        diagnostic['title_matched'] = len(title_hits)
        diagnostic['in_window'] = len(in_window)
        if not in_window:
            diagnostic['downweighted'] = 0
            diagnostic['list_downweighted'] = 0
            diagnostic['changed'] = False
            return {}, diagnostic
        for sha1, info in infos.items():
            if info['year'] is not None and sha1 not in in_window:
                factors[sha1] = TIME_FACTOR
        if ((upper is not None or lower is not None) and
                bounds_overlap_window(upper, lower, window)):
            for sha1, info in infos.items():
                if (info['year'] is not None and sha1 not in title_hits and
                        not bounds_allow_year(info['year'], upper, lower)):
                    factors[sha1] = TIME_FACTOR
        if intent['type'] == 'explicit' and intent['recency']:
            diagnostic['has_recent'] = any(
                info['year'] is not None and info['year'] >= 2024
                for info in infos.values())
            if diagnostic['has_recent']:
                guard_years = set(intent['years']) | set(window or ())
                for sha1, info in infos.items():
                    if sha1 in title_hits:
                        continue
                    if (info['year'] is not None and info['year'] < 2020 and
                            info['year'] not in guard_years):
                        factors[sha1] = TIME_FACTOR
    elif intent['type'] == 'current' and intent['recency']:
        diagnostic['has_recent'] = any(
            info['year'] is not None and info['year'] >= 2024
            for info in infos.values())
        if not diagnostic['has_recent']:
            diagnostic['downweighted'] = 0
            diagnostic['list_downweighted'] = 0
            diagnostic['changed'] = False
            return {}, diagnostic
        for sha1, info in infos.items():
            if info['year'] is not None and info['year'] < 2020:
                factors[sha1] = TIME_FACTOR
    diagnostic['downweighted'] = len(factors)
    diagnostic['changed'] = bool(factors)
    return factors, diagnostic


def rerank_paragraphs_time(scored, intent, pconn):
    if not scored:
        return scored, False, {'type': intent['type'], 'changed': False,
                               'reordered': False}
    factors, diagnostic = time_doc_info(
        intent, [(para['sha1'], para.get('title')) for _score, para in scored], pconn)
    if not factors:
        diagnostic['reordered'] = False
        return scored, False, diagnostic
    adjusted = [(score * factors.get(para['sha1'], 1.0), para)
                for score, para in scored]
    adjusted.sort(key=lambda z: (-z[0], z[1]['sha1'], z[1]['char_start']))
    diagnostic['reordered'] = ([para['para_id'] for _score, para in adjusted] !=
                               [para['para_id'] for _score, para in scored])
    return adjusted, True, diagnostic


def rerank_search_docs(rows, used, query, pconn, intent, visible=None):
    diagnostic = {'type': intent['type'], 'years': intent['years'],
                  'recency': intent['recency'], 'downweighted': 0,
                  'changed': False}
    if pconn is None or not rows or intent['type'] in ('none', 'historical'):
        return rows, False, diagnostic
    factors, diagnostic = time_doc_info(
        intent, [(row[0], row[2]) for row in rows], pconn)
    if not factors:
        return rows, False, diagnostic
    order = {row[0]: index for index, row in enumerate(rows)}
    adjusted = []
    for row in rows:
        factor = factors.get(row[0], 1.0)
        score = float(row[7])
        ranked = score / factor if score > 0 else score * factor
        adjusted.append(row[:7] + (ranked,))
    adjusted.sort(key=lambda row: (float(row[7]), order[row[0]]))
    return adjusted, True, diagnostic

def snippet(pconn, sha1, title):
    with SNIPPET_LOCK:
        if sha1 in SNIPPET_CACHE:
            SNIPPET_CACHE.move_to_end(sha1)
            return SNIPPET_CACHE[sha1]
    fallback = (title or '').replace('\ufeff', '').strip()[:200]
    if pconn is None:
        return fallback
    text = ''
    try:
        row = pconn.execute('SELECT text FROM para WHERE sha1=? ORDER BY para_id LIMIT 1',
                            (sha1,)).fetchone()
        if row and row[0]: text = row[0]
    except Exception:
        return fallback
    if not text: text = title or ''
    text = text.replace('\ufeff', '').strip()[:200]
    with SNIPPET_LOCK:
        SNIPPET_CACHE[sha1] = text
        if len(SNIPPET_CACHE) > SNIPPET_MAX:
            SNIPPET_CACHE.popitem(last=False)
    return text


def normalize_display_titles(items, number_key=None):
    """Move blank titles to the end, backfill placeholders, and renumber."""
    if not items:
        return items
    named, blank = [], []
    for item in items:
        title = item.get('title')
        if isinstance(title, str) and title.strip():
            named.append(item)
        else:
            blank.append(item)
    ordered = named + blank
    for index, item in enumerate(ordered, 1):
        if number_key:
            item[number_key] = index
        title = item.get('title')
        if not (isinstance(title, str) and title.strip()):
            item['title'] = '无标题'
            item['title_placeholder'] = True
        else:
            item.pop('title_placeholder', None)
    return ordered


class LLMConfigError(Exception):
    pass


class EmptyQueryError(Exception):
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
    if clean.startswith(('{', '[')) and not re.match(r'^\[\d+\]', clean):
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


def judge_request_base_url():
    return (LLM_JUDGE_BASE_URL or LLM_BASE_URL).strip().rstrip('/')


def judge_request_api_key():
    return (LLM_JUDGE_KEY or LLM_KEY).strip()


def judge_timeout_seconds():
    """Read the judge-only timeout, defaulting to 45 seconds."""
    try:
        value = float(os.environ.get('LLM_JUDGE_TIMEOUT', '45'))
    except (TypeError, ValueError):
        return 45.0
    return value if value > 0 else 45.0


def call_llm(messages, model=None, base_url=None, api_key=None, retries=0,
             with_attempts=False, timeout=None):
    """调用 OpenAI 兼容 chat/completions，并可选返回尝试记录。
    输入 messages、模型/地址/key 覆盖、重试次数和 with_attempts；输出 content、error（及 attempts）。
    temperature 固定 0；单次超时 30s，5xx 或网络错误按 retries 决定是否再试。
    4xx 立即返回；解析失败与空内容不伪造成功。
    """
    target_model = (model or LLM_MODEL).strip()
    target_base = (base_url if base_url is not None else LLM_BASE_URL).strip().rstrip('/')
    target_key = (LLM_KEY if api_key is None else api_key).strip()
    if not (target_key and target_base and target_model):
        raise LLMConfigError('LLM API key / base URL / model must be set')
    url = target_base + '/chat/completions'
    request_timeout = LLM_TIMEOUT if timeout is None else timeout
    body = json.dumps({'model': target_model, 'messages': messages, 'temperature': 0},
                      ensure_ascii=False).encode('utf-8')
    attempts = []
    # 总尝试数 = 1 + 配置重试；生成默认 1 次重试，judge 默认 0 次。
    total_attempts = max(0, int(retries)) + 1
    last_error = 'model_unavailable'

    def result(content, error):
        if with_attempts:
            return content, error, attempts
        return content, error

    for attempt in range(1, total_attempts + 1):
        # 每次 attempt 记录 http_status 与耗时，便于区分重试原因。
        started = time.perf_counter()
        http_status = None
        req = Request(url, data=body, method='POST', headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + target_key,
        })
        try:
            with urlopen(req, timeout=request_timeout) as resp:
                http_status = getattr(resp, 'status', None) or 200
                raw = resp.read()
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            try:
                data = json.loads(raw.decode('utf-8'))
                content = data['choices'][0]['message']['content']
            except Exception:
                attempts.append({'attempt': attempt, 'http_status': http_status,
                                 'elapsed_ms': elapsed, 'error': 'parse_error'})
                return result(None, 'parse_error')
            attempts.append({'attempt': attempt, 'http_status': http_status,
                             'elapsed_ms': elapsed,
                             'error': None if isinstance(content, str) and content.strip()
                             else 'empty_content'})
            if not isinstance(content, str) or not content.strip():
                last_error = 'empty_content'
                if attempt < total_attempts:
                    continue
                return result(None, 'empty_content')
            return result(content.strip(), None)
        except HTTPError as exc:
            http_status = exc.code
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            last_error = f'http_{exc.code}'
            attempts.append({'attempt': attempt, 'http_status': http_status,
                             'elapsed_ms': elapsed, 'error': last_error})
            # 仅 5xx 且仍有尝试预算时重试，4xx 立即返回。
            if 500 <= exc.code < 600 and attempt < total_attempts:
                continue
            return result(None, last_error)
        except (URLError, TimeoutError) as exc:
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            last_error = ('timeout' if isinstance(exc, TimeoutError) or
                          isinstance(getattr(exc, 'reason', None), TimeoutError)
                          else 'model_unavailable')
            attempts.append({'attempt': attempt, 'http_status': http_status,
                             'elapsed_ms': elapsed, 'error': last_error})
            # 网络错误与超时按重试预算再试。
            if attempt < total_attempts:
                continue
            return result(None, last_error)
        except Exception:
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            attempts.append({'attempt': attempt, 'http_status': http_status,
                             'elapsed_ms': elapsed, 'error': 'model_unavailable'})
            return result(None, 'model_unavailable')
    return result(None, last_error)


def call_llm_with_attempts(messages, **kwargs):
    """Return (content, error, attempts), tolerating legacy two-value doubles."""
    try:
        result = call_llm(messages, with_attempts=True, **kwargs)
    except TypeError as exc:
        if 'with_attempts' not in str(exc):
            raise
        result = call_llm(messages, **kwargs)
    if len(result) == 3:
        return result
    content, error = result
    return content, error, []


def judge_independence_level():
    judge_model = (LLM_JUDGE_MODEL or LLM_MODEL).strip()
    if judge_model == LLM_MODEL.strip():
        return 'self_judge'
    if not (LLM_JUDGE_BASE_URL and LLM_JUDGE_KEY):
        return 'same_key'
    judge_base = judge_request_base_url()
    model_base = (LLM_BASE_URL or '').strip().rstrip('/')
    return 'same_provider' if judge_base == model_base else 'cross_provider'



def split_claims(answer):
    """切分答案 claims 并绑定引用编号。
    输入生成答案；输出含 claim_id、text、去重 citation_nums 的列表。
    只按句号/问号/感叹号/换行及“]；”切分，避免普通分号误杀。
    句首或独立引用编号会并入上一条 claim；空片段丢弃。
    """
    claims = []
    for piece in CLAIM_SPLIT_RE.split(answer or ''):
        text = piece.strip()
        if not text:
            continue
        leading = LEADING_CITATION_RE.match(text)
        if leading and claims:
            # 句首引用并入上一条，避免把引用单独拆成 claim。
            for value in CITATION_RE.findall(leading.group(1)):
                number = int(value)
                if number not in claims[-1]['citation_nums']:
                    claims[-1]['citation_nums'].append(number)
            text = text[leading.end():].strip()
            if not text:
                continue
        if CITATION_ONLY_RE.fullmatch(text) and claims:
            # 纯引用片段并入上一 claim。
            claims[-1]['text'] = claims[-1]['text'].rstrip() + text
            for value in CITATION_RE.findall(text):
                number = int(value)
                if number not in claims[-1]['citation_nums']:
                    claims[-1]['citation_nums'].append(number)
            continue
        # claim 内引用去重并保留出现顺序。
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
    clean = re.sub(r'<think>.*?</think>', '', strip_code_fence(content),
                   flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        obj = json.loads(clean)
    except Exception:
        obj = None
        start, end = clean.find('{'), clean.rfind('}')
        if start >= 0 and end > start:
            try:
                obj = json.loads(clean[start:end + 1])
            except Exception:
                obj = None
        if obj is None:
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
            guard_text = (citation.get('title') or '') + '\n' + evidence
            terms = claim_terms(claim['text'])
            if terms and not lexical_guard(claim['text'], guard_text):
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


_STRUCTURAL_VALUE_RE = re.compile(
    r'\d{4}\s*年\s*\d{1,2}\s*月|\d{1,2}\s*月\s*\d{1,2}\s*日|'
    r'\d{1,2}\s*[:：]\s*\d{2}|\d{1,2}\s*[点时]|'
    r'\d[\d,]*\.?\d*\s*(?:万|亿)?元|\d+(?:\.\d+)?\s*[%％]')


def is_structural_leadin(text):
    """A bare lead-in / markdown heading (no [n]) that introduces cited facts."""
    value = (text or '').strip()
    if not value or CITATION_RE.search(value):
        return False
    if not (value.endswith(('：', ':')) or re.match(r'^#{1,4}\s', value)):
        return False
    return not _STRUCTURAL_VALUE_RE.search(value)


def aggregate_verification(claims, decisions, judge_meta):
    by_claim = {}
    for decision in decisions:
        by_claim.setdefault(decision['claim_id'], []).append(decision)
    claim_records = []
    unsupported = []
    for index, claim in enumerate(claims):
        claim_decisions = by_claim.get(claim['claim_id'], [])
        labels = [decision['label'] for decision in claim_decisions]
        supported = bool(claim_decisions) and 'support' in labels and 'contradict' not in labels
        structural = False
        if (not claim.get('citation_nums') and
                is_structural_leadin(claim.get('text', '')) and
                any(other.get('citation_nums') for other in claims[index + 1:])):
            supported = True
            structural = True
        if not supported:
            unsupported.append(claim['claim_id'])
        record = {**claim, 'supported': supported,
                  'support_count': labels.count('support'),
                  'decisions': claim_decisions}
        if structural:
            record['structural_leadin'] = True
        claim_records.append(record)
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
        'judge_attempts': judge_meta.get('judge_attempts', []),
        'lexical_unrelated_count': sum(
            1 for decision in decisions if decision.get('source') == 'lexical_guard'),
    }
    if unsupported:
        return {'status': 'refused', 'reason': 'unsupported_claim',
                'verification': verification}
    return {'status': 'answered', 'reason': None, 'verification': verification}


def verify_answer(answer, citations):
    """逐 claim/引用对执行词法护栏与 judge 校验。
    输入答案与 citations；输出 ok、status、reason 和 verification 明细。
    无待判 pair 时只做本地聚合；judge 配置、请求或解析失败返回不可用。
    judge 成功的标签追加到 decisions；unsupported 最终拒答。
    """
    claims, pairs, decisions = prepare_verification(answer, citations)
    judge_model = (LLM_JUDGE_MODEL or LLM_MODEL).strip()
    judge_meta = {'performed': False, 'judge_model': judge_model,
                  'self_judge': judge_model == LLM_MODEL.strip(), 'judged_pair_count': 0,
                  'judge_attempts': []}
    if not pairs:
        # 无 judge pair 时仅用词法护栏聚合。
        verdict = aggregate_verification(claims, decisions, judge_meta)
        return {'ok': True, **verdict}
    judge_meta['performed'] = True
    judge_meta['judged_pair_count'] = len(pairs)
    try:
        # judge 使用独立地址/key 解析；请求失败仍保留已完成的词法结果。
        content, judge_error, judge_attempts = call_llm_with_attempts(
            build_judge_messages(pairs), model=judge_model,
            base_url=judge_request_base_url(), api_key=judge_request_api_key(),
            retries=0, timeout=judge_timeout_seconds())
        judge_meta['judge_attempts'] = judge_attempts
    except LLMConfigError as exc:
        judge_error = str(exc)
        content = None
    if judge_error:
        # judge 不可用转 verification_unavailable，由调用方降级。
        partial = aggregate_verification(claims, decisions, judge_meta)
        partial['verification']['available'] = False
        partial['verification']['judge_error'] = judge_error
        partial['verification']['pending_pair_ids'] = [pair['pair_id'] for pair in pairs]
        return {'ok': False, 'reason': 'verification_unavailable',
                'verification': partial['verification']}
    labels, parse_error = parse_judge_output(content, [pair['pair_id'] for pair in pairs])
    if parse_error:
        # 输出解析失败同样视为不可用，不猜测标签。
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

def ask_near_duplicate(sha1, kept, body_texts, doc_simhash):
    mask = (1 << 64) - 1
    candidate_hash = int(doc_simhash.get(sha1) or 0) & mask
    for item in kept:
        other = item['sha1']
        if other == sha1:
            continue
        other_hash = int(doc_simhash.get(other) or 0) & mask
        if (candidate_hash ^ other_hash).bit_count() > ASK_DEDUPE_SIMHASH_MAX:
            continue
        if Q.jaccard(body_texts.get(sha1, ''), body_texts.get(other, '')) >= ASK_DEDUPE_JACCARD:
            return True
    return False


def search_doc_bodies(pconn, sha1s):
    """读取 /search 候选的完整正文，供同文判定使用。
    先用 doc_text；缺失时回退拼接 para 表。读取失败返回空映射，不阻断搜索。
    """
    if pconn is None or not sha1s:
        return {}
    unique = list(dict.fromkeys(sha1s))
    bodies = {}
    try:
        placeholders = ','.join('?' for _ in unique)
        rows = pconn.execute(
            f'SELECT sha1,text FROM doc_text WHERE sha1 IN ({placeholders})',
            unique).fetchall()
        for sha1, text in rows:
            if text:
                bodies[sha1] = text
    except Exception:
        bodies = {}
    missing = [sha1 for sha1 in unique if sha1 not in bodies]
    for sha1 in missing:
        try:
            parts = pconn.execute(
                'SELECT text FROM para WHERE sha1=? ORDER BY para_id',
                (sha1,)).fetchall()
            text = '\n'.join((part[0] or '') for part in parts if part[0])
            if text:
                bodies[sha1] = text
        except Exception:
            continue
    return bodies


def dedupe_search_rows(rows, pconn):
    """对 /search 候选做完全同文去重，保留分数更高的先出现行。
    仅 simhash 完全相同且正文 Jaccard≥0.95 时合并；同 sha1 不在此处删除。
    返回保留行与可写入响应的诊断统计。
    """
    if not rows:
        return rows, {'candidate_count': 0, 'removed': 0,
                      'jaccard_threshold': SEARCH_DEDUPE_JACCARD}
    if pconn is None:
        return rows, {'candidate_count': len(rows), 'removed': 0,
                      'jaccard_threshold': SEARCH_DEDUPE_JACCARD,
                      'skipped': 'para_unavailable'}
    bodies = search_doc_bodies(pconn, [row[0] for row in rows])
    shingles = {}

    def shingles_for(sha1):
        cached = shingles.get(sha1)
        if cached is None:
            cached = Q.shingles(bodies.get(sha1, ''))
            shingles[sha1] = cached
        return cached

    kept, removed = [], []
    for row in rows:
        sha1 = row[0]
        duplicate_of = None
        if row[5] is not None:
            for prior in kept:
                if prior[0] == sha1 or prior[5] != row[5]:
                    continue
                current = shingles_for(sha1)
                other = shingles_for(prior[0])
                jac = len(current & other) / max(1, len(current | other))
                if jac >= SEARCH_DEDUPE_JACCARD:
                    duplicate_of = (prior, jac)
                    break
        if duplicate_of is None:
            kept.append(row)
        else:
            prior, jac = duplicate_of
            removed.append({'sha1': sha1, 'title': row[2], 'url': row[1],
                            'duplicate_of_sha1': prior[0],
                            'duplicate_of_title': prior[2],
                            'simhash': int(row[5]),
                            'jaccard': round(jac, 6)})
    return kept, {'candidate_count': len(rows), 'removed': len(removed),
                  'jaccard_threshold': SEARCH_DEDUPE_JACCARD,
                  'removed_detail': removed}


def retrieve_for_ask(q):
    """为 /ask 组装证据段落并选择引用。
    输入 query；输出 citations、used、semantics、hits、pool 大小和重排元数据。
    先取 top-50 文档的全部段落，再依次做时间、短语和实体重排。
    引用优先取重排结果并按镜像阈值去重，最多 5 条；不足时用固定 top-5 补齐。
    """
    intent = parse_time_intent(q)
    dconn = open_db()
    try:
        _original, used, expr, semantics, nhits, _and_hits = fast_query(dconn, q)
        if not used:
            raise EmptyQueryError(EMPTY_QUERY_MESSAGE)
        # 文档召回固定读取 DOC_TOP_K，默认 50。
        rows = Q.search(dconn, expr, DOC_TOP_K, 3.0, 1.0)
    finally:
        dconn.close()
    pconn = open_para()
    try:
        pool = []
        doc_simhash = {}
        next_by_para_id = {}
        last_para_by_sha = {}
        for rank, row in enumerate(rows, 1):
            sha1, url, title, pagerank, body_len, simhash, bm25 = row
            doc_simhash[sha1] = simhash
            paras = pconn.execute(
                'SELECT para_id,text,char_start,char_end,heading_path FROM para '
                'WHERE sha1=? ORDER BY para_id', (sha1,)).fetchall()
            for para_id, text, start, end, heading_path in paras:
                para = {'para_id': para_id, 'sha1': sha1, 'url': url,
                        'title': title, 'text': text, 'char_start': start,
                        'char_end': end, 'heading_path': heading_path,
                        'doc_rank': rank, 'doc_bm25': float(bm25)}
                pool.append(para)
                prev = last_para_by_sha.get(sha1)
                if prev is not None:
                    next_by_para_id[prev['para_id']] = para
                last_para_by_sha[sha1] = para
        if not pool:
            return [], used, semantics, nhits, 0, {'type': intent['type'],
                                                   'changed': False,
                                                   'reordered': False}
        body_texts = {}
        for item in pool:
            body_texts.setdefault(item['sha1'], []).append(item.get('text') or '')
        body_texts = {sha1: '\n'.join(values)
                      for sha1, values in body_texts.items()}
        x = {'q': {'query': q}, 'used': used, 'pool': pool, 'gold': '', 'spans': []}
        base, _idf = R.base_scores(x)
        scored = R.answer_type_scores(x, base)
        reranked, changed, time_meta = rerank_paragraphs_time(scored, intent, pconn)
        time_top5 = R.select(reranked, cap=2)
        phrase_changed = False
        phrase_meta = {'changed': False, 'reordered': False}
        # 只有短 query 才做标题短语重排。
        if phrase_candidates(q):
            reranked, phrase_changed, phrase_meta = rerank_paragraphs_phrase(
                reranked, q, pconn, body_texts=body_texts)
        phrase_top5 = R.select(reranked, cap=2)
        reranked, tree_changed, tree_meta = rerank_paragraphs_entity_tree(
            reranked, q, pconn)
        tree_top5 = R.select(reranked, cap=2)
        reranked, entity_changed, entity_meta = rerank_paragraphs_entities(
            reranked, q, pconn)
        top5 = R.select(reranked, cap=2)
        if changed:
            base_top5 = R.select(scored, cap=2)
            time_meta['reordered'] = ([para['para_id'] for _score, para in base_top5] !=
                                      [para['para_id'] for _score, para in time_top5])
        else:
            time_meta['reordered'] = False
        phrase_meta['reordered'] = ([para['para_id'] for _score, para in time_top5] !=
                                    [para['para_id'] for _score, para in phrase_top5])
        tree_meta['reordered'] = ([para['para_id'] for _score, para in phrase_top5] !=
                                  [para['para_id'] for _score, para in tree_top5])
        entity_meta['reordered'] = ([para['para_id'] for _score, para in tree_top5] !=
                                    [para['para_id'] for _score, para in top5])
        time_meta['phrase_changed'] = phrase_changed
        time_meta['phrase_reordered'] = phrase_meta['reordered']
        time_meta['phrase'] = phrase_meta
        time_meta['entity_tree_changed'] = tree_changed
        time_meta['entity_tree_reordered'] = tree_meta['reordered']
        time_meta['entity_tree'] = tree_meta
        time_meta['entity_changed'] = entity_changed
        time_meta['entity_reordered'] = entity_meta['reordered']
        time_meta['entity'] = entity_meta
        citation_items = []
        dedupe_removed = 0
        consumed_para_ids = set()
        adjacent_items = []

        def select_citation_item(para):
            # 选中段落后吸收同文档下一段；只扩正文，不新增引用名额。
            item = dict(para)
            nxt = next_by_para_id.get(para['para_id'])
            if (nxt is not None and nxt['para_id'] not in consumed_para_ids and
                    nxt.get('sha1') == para.get('sha1') and nxt.get('text')):
                first_text = item.get('text') or ''
                second_text = nxt.get('text') or ''
                merged_text = (first_text + ('\n' if first_text else '') + second_text)
                if len(first_text) < ASK_ADJACENT_MAX_CHARS:
                    if len(merged_text) > ASK_ADJACENT_MAX_CHARS:
                        merged_text = merged_text[:ASK_ADJACENT_MAX_CHARS]
                    item['text'] = merged_text
                    consumed_para_ids.add(nxt['para_id'])
                    adjacent_items.append({
                        'citation_para_id': para['para_id'],
                        'adjacent_para_id': nxt['para_id'],
                        'merged_chars': len(merged_text),
                        'truncated': len(first_text) + len(second_text) + (1 if first_text else 0) > ASK_ADJACENT_MAX_CHARS,
                    })
            consumed_para_ids.add(item['para_id'])
            return item

        for score, para in R.select(reranked, topk=len(reranked), cap=2):
            if para['para_id'] in consumed_para_ids:
                continue
            if int(para.get('doc_rank') or 0) > ASK_DEDUPE_MAX_DOCS:
                # 镜像去重只允许在 top-50 文档内选择引用，超出者跳过而不扩池。
                continue
            if ask_near_duplicate(para['sha1'], citation_items, body_texts, doc_simhash):
                dedupe_removed += 1
                continue
            citation_items.append(select_citation_item(para))
            if len(citation_items) >= 5:
                break
        if len(citation_items) < 5:
            # 去重后不足 5 条，按固定 top-5 顺序补齐。
            for _score, para in top5:
                if para['para_id'] in consumed_para_ids:
                    continue
                citation_items.append(select_citation_item(para))
                if len(citation_items) >= 5:
                    break
        citations = []
        citation_shas = []
        for n, p in enumerate(citation_items, 1):
            citation = {'n': n, 'para_id': p['para_id'], 'sha1': p['sha1'],
                        'url': p['url'], 'title': p['title'], 'text': p['text']}
            citations.append(citation)
            citation_shas.append(p['sha1'])
        date_map = date_fields_many(citation_shas)
        for citation in citations:
            citation.update(date_map.get(citation['sha1']) or {
                'pub_date': None, 'date_source': None,
                'date_confidence': None, 'validity': None})
        time_meta['blank_titles_moved'] = sum(
            1 for citation in citations
            if not isinstance(citation.get('title'), str) or
            not citation.get('title').strip())
        time_meta['dedupe_removed'] = dedupe_removed
        time_meta['adjacent_expanded'] = len(adjacent_items)
        time_meta['adjacent_items'] = adjacent_items
        citations = normalize_display_titles(citations, 'n')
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


WARMUP_QUERIES = (
    '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？',
    '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？',
    '最新英语口译培养方案',
)
WARMUP_TERMS_PATH = Path(__file__).resolve().with_name('warmup_terms.txt')


def warmup_search_query(q, top=10):
    intent = parse_time_intent(q)
    time_active = intent['type'] in (
        'explicit', 'relative', 'current', 'historical_upper', 'since')
    query_entities = extract_query_entities(q)
    entity_active = bool(query_entities.get('degree') or
                         query_entities.get('major'))
    conn = open_db()
    try:
        _original, used, expr, _semantics, _hits, _and_hits = fast_query(conn, q)
        if not used:
            return {'query': q, 'rows': 0, 'dates': 0}
        rerank_k = max(top, DOC_TOP_K)
        rows = Q.search(conn, expr,
                        rerank_k if time_active or entity_active else top,
                        3.0, 1.0)
        rows = Q.with_final(rows, 0.0)
    finally:
        conn.close()
    pconn = open_para()
    try:
        if time_active:
            rows, _changed, _meta = rerank_search_docs(
                rows, used, q, pconn, intent, top)
        if entity_active:
            rows, _changed, _meta = rerank_search_docs_entities(
                rows, q, pconn, top)
        seen, shas = set(), []
        for row in rows:
            sha1 = row[0]
            if sha1 in seen:
                continue
            seen.add(sha1)
            snippet(pconn, sha1, row[2])
            shas.append(sha1)
            if len(shas) >= top:
                break
        date_map = date_fields_many(shas)
    finally:
        pconn.close()
    return {'query': q, 'rows': len(shas), 'dates': len(date_map)}


def warmup_index_pages():
    conn = open_db()
    try:
        conn.execute('SELECT segid,term,pgno FROM fts_idx').fetchall()
        conn.execute('SELECT count(*) FROM fts_docsize').fetchone()
    finally:
        conn.close()


def warmup_vocab_cache(budget_ms=3000.0):
    """将静态词表批量预热进 df 缓存。
    输入预算毫秒（默认 3000）；输出 status、terms、found、elapsed 与 errors。
    词表缺失或去重后为空时跳过；最多处理 500 个词、每批查询 400 个。
    超时通过 progress_handler 中断，只记录状态，不阻塞服务启动。
    """
    started = time.perf_counter()
    deadline = started + budget_ms/1000.0
    errors = []
    try:
        lines = WARMUP_TERMS_PATH.read_text(encoding='utf-8').splitlines()
    except OSError as exc:
        elapsed = round((time.perf_counter()-started)*1000, 3)
        print(f'WARMUP vocab skipped missing={WARMUP_TERMS_PATH} '
              f'elapsed_ms={elapsed} error={type(exc).__name__}', flush=True)
        return {'status': 'missing', 'terms': 0, 'found': 0,
                'elapsed_ms': elapsed, 'errors': errors}
    terms, seen = [], set()
    for line in lines:
        term = line.strip()
        if not term or term in seen:
            continue
        seen.add(term)
        terms.append(term)
        if len(terms) >= 500:
            # 词表预热上限 500，避免启动时缓存无限膨胀。
            break
    if not terms:
        elapsed = round((time.perf_counter()-started)*1000, 3)
        print(f'WARMUP vocab skipped empty={WARMUP_TERMS_PATH} '
              f'elapsed_ms={elapsed}', flush=True)
        return {'status': 'empty', 'terms': 0, 'found': 0,
                'elapsed_ms': elapsed, 'errors': errors}
    if time.perf_counter() >= deadline:
        # 预算耗尽则跳过词表预热，保留 3 条固定检索预热。
        elapsed = round((time.perf_counter()-started)*1000, 3)
        print(f'WARMUP vocab skipped timeout elapsed_ms={elapsed} terms={len(terms)}',
              flush=True)
        return {'status': 'timeout', 'terms': len(terms), 'found': 0,
                'elapsed_ms': elapsed, 'errors': errors}
    found = {}
    status = 'ok'
    conn = None
    try:
        conn = open_db()

        def reached_deadline():
            return 1 if time.perf_counter() >= deadline else 0

        # SQLite progress handler 每 1000 步检查一次 3 秒预算。
        conn.set_progress_handler(reached_deadline, 1000)
        # 每批 400 个词，控制单条 IN 查询长度与参数上限。
        for start in range(0, len(terms), 400):
            if time.perf_counter() >= deadline:
                raise TimeoutError('vocab warmup budget exceeded')
            chunk = terms[start:start + 400]
            marks = ','.join('?' * len(chunk))
            rows = conn.execute(
                f'SELECT term,doc FROM temp.fts_vocab WHERE term IN ({marks})',
                chunk).fetchall()
            found.update({term: doc for term, doc in rows})
    except (sqlite3.OperationalError, TimeoutError) as exc:
        if time.perf_counter() >= deadline:
            status = 'timeout'
        else:
            status = 'error'
            errors.append(f'{type(exc).__name__}: {exc}')
        found = {}
    except Exception as exc:
        status = 'error'
        errors.append(f'{type(exc).__name__}: {exc}')
        found = {}
    finally:
        if conn is not None:
            conn.set_progress_handler(None, 0)
            conn.close()
    if time.perf_counter() > deadline:
        status = 'timeout'
        found = {}
    if found:
        with DF_LOCK:
            for term, doc in found.items():
                DF_CACHE[term] = doc
                DF_CACHE.move_to_end(term)
            while len(DF_CACHE) > DF_MAX:
                DF_CACHE.popitem(last=False)
    elapsed = round((time.perf_counter()-started)*1000, 3)
    if status == 'timeout':
        print(f'WARMUP vocab skipped timeout elapsed_ms={elapsed} terms={len(terms)}',
              flush=True)
    else:
        print(f'WARMUP vocab terms={len(terms)} found={len(found)} '
              f'elapsed_ms={elapsed} status={status}', flush=True)
    return {'status': status, 'terms': len(terms), 'found': len(found),
            'elapsed_ms': elapsed, 'errors': errors}


def run_warmup():
    flag = os.environ.get('RAG_WARMUP', '1').strip().lower()
    if flag in ('0', 'false', 'no', 'off'):
        print('WARMUP skipped RAG_WARMUP=0', flush=True)
        return
    started = time.perf_counter()
    results, errors = [], []
    jieba_started = time.perf_counter()
    try:
        Q.tokenize('预热')
    except Exception as exc:
        errors.append(f'jieba: {type(exc).__name__}: {exc}')
    print('WARMUP tokenizer elapsed_ms=%.3f' %
          ((time.perf_counter()-jieba_started)*1000), flush=True)
    try:
        vocab_result = warmup_vocab_cache()
        errors.extend(vocab_result.get('errors') or [])
    except Exception as exc:
        vocab_result = {'status': 'error', 'terms': 0, 'found': 0,
                        'elapsed_ms': 0.0,
                        'errors': [f'{type(exc).__name__}: {exc}']}
        errors.extend(vocab_result['errors'])
    for query in WARMUP_QUERIES:
        search_started = time.perf_counter()
        try:
            search_result = warmup_search_query(query)
        except Exception as exc:
            search_result = {'query': query, 'error': f'{type(exc).__name__}: {exc}'}
            errors.append(search_result['error'])
        search_result['search_ms'] = round(
            (time.perf_counter()-search_started)*1000, 3)
        ask_started = time.perf_counter()
        try:
            citations, _used, _semantics, _hits, pool_n, _meta = retrieve_for_ask(query)
            ask_result = {'citations': len(citations), 'pool': pool_n}
        except Exception as exc:
            ask_result = {'error': f'{type(exc).__name__}: {exc}'}
            errors.append(ask_result['error'])
        ask_result['retrieval_ms'] = round(
            (time.perf_counter()-ask_started)*1000, 3)
        results.append({'search': search_result, 'ask': ask_result})
    try:
        warmup_index_pages()
    except Exception as exc:
        errors.append(f'{type(exc).__name__}: {exc}')
    elapsed_ms = round((time.perf_counter()-started)*1000, 3)
    print('WARMUP ok elapsed_ms=%.3f queries=%d vocab_ms=%.3f errors=%d' %
          (elapsed_ms, len(WARMUP_QUERIES), vocab_result['elapsed_ms'],
           len(errors)), flush=True)
    for error in errors:
        print(f'WARMUP warning {error}', flush=True)

def extract_attachments(sha1):
    from urllib.parse import urljoin
    with ATTACH_CACHE_LOCK:
        cached = ATTACH_CACHE.get(sha1)
        if cached is not None:
            ATTACH_CACHE.move_to_end(sha1)
            return list(cached)
    path = WORK/'html'/sha1[:2]/f'{sha1}.html'
    if not path.is_file():
        raise FileNotFoundError(str(path))
    raw = Q.b2.decode_html(path.read_bytes())
    conn = open_db()
    try:
        row = conn.execute('SELECT url FROM doc WHERE sha1=?', (sha1,)).fetchone()
    finally:
        conn.close()
    page_url = (row[0] if row else '') or ''
    found, seen = [], set()
    pattern = re.compile(
        r'<a\b[^>]*\bhref\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))[^>]*>(.*?)</a>',
        re.IGNORECASE | re.DOTALL)
    for match in pattern.finditer(raw):
        href = html.unescape(next((part for part in match.groups()[:3]
                                   if part is not None), '')).strip()
        if not href:
            continue
        absolute = urljoin(page_url, href)
        parsed = urlparse(absolute)
        if parsed.scheme.lower() not in ('http', 'https'):
            continue
        suffix = Path(parsed.path).suffix.lower()
        if suffix not in ATTACH_EXTS:
            continue
        absolute = absolute.split('#', 1)[0]
        if absolute in seen:
            continue
        seen.add(absolute)
        anchor = html.unescape(re.sub(r'<[^>]+>', ' ', match.group(4)))
        title = re.sub(r'\s+', ' ', anchor).strip()
        if not title:
            title = unquote(Path(parsed.path).name) or absolute
        found.append({'title': title, 'url': absolute, 'ext': suffix[1:]})
        if len(found) >= 10:
            break
    with ATTACH_CACHE_LOCK:
        ATTACH_CACHE[sha1] = found
        ATTACH_CACHE.move_to_end(sha1)
        while len(ATTACH_CACHE) > ATTACH_CACHE_MAX:
            ATTACH_CACHE.popitem(last=False)
    return found


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

class Handler(BaseHTTPRequestHandler):
    server_version = 'D1.2aRAG'
    def log_message(self, fmt, *args):
        pass

    def _log_request(self, status, t0, extra=None):
        rec = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'path': self.path,
               'status': status, 'took_ms': round((time.perf_counter()-t0)*1000, 3)}
        if extra: rec.update(extra)
        try:
            with LOG_LOCK:
                with LOG_PATH.open('a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False)+'\n')
        except Exception:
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
        self._log_request(status, t0, extra)

    def _send_html(self, status, markup, t0, extra=None):
        body = markup.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; style-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(body)
        self._log_request(status, t0, extra)

    def _redirect(self, location, t0, extra=None):
        self.send_response(302)
        self.send_header('Location', location)
        self.send_header('Content-Length', '0')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self._log_request(302, t0, extra)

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
        elif parsed.path == '/attachments':
            self.handle_attachments(parsed, t0)
        elif parsed.path == '/page':
            # /page 只接受 sha1，在线优先，失败回退本地存档。
            self.handle_page(parsed, t0)
        elif parsed.path == '/archive':
            # /archive 直接渲染本地正文或 doc 元数据提示页。
            self.handle_archive(parsed, t0)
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

    def handle_attachments(self, parsed, t0):
        params = parse_qs(parsed.query, keep_blank_values=True)
        sha1 = (params.get('sha1', [None])[0] or '').strip().lower()
        if not re.fullmatch(r'[0-9a-f]{40}', sha1):
            self._error(400, 'bad_request', 'sha1 must be 40 hex chars', t0)
            return
        try:
            items = extract_attachments(sha1)
        except FileNotFoundError:
            self._send(404, {'error': 'attachment_source_missing'}, t0,
                       {'sha1': sha1})
            return
        except Exception as exc:
            self._error(503, 'attachment_parse_failed',
                        f'{type(exc).__name__}: {exc}', t0, {'sha1': sha1})
            return
        self._send(200, {'sha1': sha1, 'count': len(items),
                         'attachments': items}, t0,
                   {'sha1': sha1, 'attachments': len(items)})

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

    def handle_page(self, parsed, t0):
        """将 sha1 解析为规范 URL，并选择在线跳转或本地存档。
        输入 URL 与起始时间；只接受 40 位十六进制 sha1。
        校内 URL 探测 2 秒成功则 302 原站，否则或站外跳 /archive。
        doc 索引缺失/查询失败返回 503，sha1 不存在返回 404。
        """
        params = parse_qs(parsed.query, keep_blank_values=True)
        sha1 = (params.get('sha1', [None])[0] or '').strip().lower()
        if not re.fullmatch(r'[0-9a-f]{40}', sha1):
            self._error(400, 'bad_request', 'sha1 must be 40 hex chars', t0)
            return
        try:
            conn = open_db()
            try:
                row = conn.execute(
                    'SELECT url FROM doc WHERE sha1=?', (sha1,)).fetchone()
            finally:
                conn.close()
        except Exception as exc:
            self._error(503, 'index_unavailable', f'{type(exc).__name__}: {exc}',
                        t0, {'sha1': sha1})
            return
        if not row or not row[0]:
            self._error(404, 'not_found', 'sha1 not found in doc index', t0,
                        {'sha1': sha1})
            return
        url = str(row[0]).strip()
        host = (urlparse(url).hostname or '').lower().rstrip('.')
        allowed = page_url_allowed(url)
        if allowed and probe_online(url):
            # 仅校内域名探测；2 秒内 2xx/3xx 时跳原站。
            self._redirect(url, t0, {'probe': 'online', 'sha1': sha1,
                                     'host': host})
            return
        self._redirect(archive_target(sha1), t0,
                       # 探测失败或站外地址统一落到本地存档。
                       {'probe': 'archive', 'sha1': sha1, 'host': host,
                        'reason': 'offline' if allowed else 'off_domain'})

    def handle_archive(self, parsed, t0):
        """渲染本地存档页，并处理无段落文档的回退。
        输入 URL 与起始时间；仅接受 40 位十六进制 sha1。
        para 有正文则拼接段落；无正文回退 doc 元数据并返回 200 提示页。
        索引失败返回 503，两库都不存在时返回 404。
        """
        params = parse_qs(parsed.query, keep_blank_values=True)
        sha1 = (params.get('sha1', [None])[0] or '').strip().lower()
        if not re.fullmatch(r'[0-9a-f]{40}', sha1):
            self._error(400, 'bad_request', 'sha1 must be 40 hex chars', t0)
            return
        try:
            conn = open_para()
            try:
                rows = conn.execute(
                    'SELECT para_id, url, title, text, heading_path '
                    'FROM para WHERE sha1=? ORDER BY para_id', (sha1,)).fetchall()
            finally:
                conn.close()
        except Exception as exc:
            self._error(503, 'archive_unavailable', f'{type(exc).__name__}: {exc}',
                        t0, {'sha1': sha1})
            return
        dates = date_fields(sha1)
        if rows:
            # 有段落正文时按 para_id 顺序拼成单页。
            url = rows[0][1] or ''
            title = (rows[0][2] or '').strip() or '未命名文档'
            paragraphs = [(row[3] or '').strip() for row in rows]
            paragraphs = [text for text in paragraphs if text]
        else:
            paragraphs = []
        if paragraphs:
            # 正常本地存档页：保留原 URL、日期与段落正文。
            body_html = ''.join(
                '<p>%s</p>' % html.escape(text) for text in paragraphs)
            footer = '本地存档 · sha1 %s · 共 %d 段' % (sha1, len(paragraphs))
            extra = {'sha1': sha1, 'paragraphs': len(paragraphs),
                     'fallback': None, 'pub_date': dates.get('pub_date')}
        else:
            # 无正文回退 doc 表，仍返回 200 提示页而不是 JSON 404。
            try:
                dconn = open_db()
                try:
                    drow = dconn.execute(
                        'SELECT url, title FROM doc WHERE sha1=?',
                        (sha1,)).fetchone()
                finally:
                    dconn.close()
            except Exception as exc:
                self._error(503, 'archive_unavailable',
                            f'{type(exc).__name__}: {exc}', t0, {'sha1': sha1})
                return
            if not drow:
                self._error(404, 'not_found',
                            'sha1 not found in para or doc index', t0,
                            {'sha1': sha1})
                return
            url = drow[0] or ''
            title = (drow[1] or '').strip() or '未命名文档'
            body_html = '<p class="nobody">该页原站无可提取正文</p>'
            footer = '本地存档 · sha1 %s · 正文缺失' % sha1
            extra = {'sha1': sha1, 'paragraphs': 0,
                     'fallback': 'doc_no_body',
                     'pub_date': dates.get('pub_date')}
        markup = archive_markup(title, url, dates.get('pub_date'),
                                body_html, footer)
        extra['bytes'] = len(markup.encode('utf-8'))
        self._send_html(200, markup, t0, extra)

    def handle_search(self, parsed, t0):
        """处理 GET /search 的召回、重排、摘要与 JSON 返回。
        输入 URL 与起始时间；输出最多 top 条（1–50）结果及重排诊断。
        时间、短语、实体树、实体冲突与标题覆盖五类重排按条件依次叠加。
        空查询/非法 top 返回 400，索引失败返回 503。
        """
        params = parse_qs(parsed.query, keep_blank_values=True)
        q = params.get('q', [None])[0]
        if q is None or not q.strip():
            self._error(400, 'bad_request', 'q is required and must be non-empty', t0); return
        if len(q) > MAX_Q:
            self._error(400, 'bad_request', f'q exceeds {MAX_Q} characters', t0); return
        # top 限定 1–50，既保护响应体积也保持与候选池一致。
        top_raw = params.get('top', ['10'])[0]
        try:
            top = int(top_raw)
        except (TypeError, ValueError):
            self._error(400, 'bad_request', 'top must be an integer', t0, {'query': q}); return
        if top < 1 or top > 50:
            self._error(400, 'bad_request', 'top must be between 1 and 50', t0,
                        {'query': q, 'top': top}); return
        intent = parse_time_intent(q)
        time_active = intent['type'] in (
            'explicit', 'relative', 'current', 'historical_upper', 'since')
        phrase_possible = bool(phrase_candidates(q))
        tree_possible = entity_tree_query_info(q) is not None
        query_entities = extract_query_entities(q)
        entity_active = bool(query_entities.get('degree') or
                             query_entities.get('major'))
        try:
            conn = open_db()
        except Exception as e:
            self._error(503, 'index_unavailable', f'{type(e).__name__}: {e}', t0,
                        {'query': q, 'top': top}); return
        try:
            t_build = time.perf_counter()
            original, used, expr, semantics, hits, and_hits = fast_query(conn, q)
            if not used:
                conn.close()
                self._error(400, 'bad_request', EMPTY_QUERY_MESSAGE, t0,
                            {'query': q, 'top': top})
                return
            build_ms = (time.perf_counter()-t_build)*1000
            t_fts = time.perf_counter()
            # 固定从 DOC_TOP_K 池召回，支持同文去重后顺延补足。
            rerank_k = max(top, DOC_TOP_K)
            rows = Q.search(conn, expr, rerank_k, 3.0, 1.0)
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
        pre_rerank_scores = {row[0]: float(row[7]) for row in rows}
        t_time = time.perf_counter()
        # 五类重排依次执行；每类都记录 changed/reordered 供诊断。
        if time_active and pconn is not None:
            try:
                rows, time_changed, time_meta = rerank_search_docs(
                    rows, used, q, pconn, intent, top)
                time_meta['changed'] = time_changed
            except Exception as exc:
                time_meta = {'type': intent['type'], 'changed': False,
                             'error': f'{type(exc).__name__}: {exc}'}
        after_time_order = [row[0] for row in rows[:top]]
        time_rerank_ms = (time.perf_counter()-t_time)*1000
        time_reordered = before_order != after_time_order
        phrase_meta = {'changed': False, 'downweighted': 0}
        t_phrase = time.perf_counter()
        # 标题短语只对短 query 生效。
        if phrase_possible and pconn is not None:
            try:
                rows, phrase_changed, phrase_meta = rerank_search_docs_phrase(
                    rows, q, pconn)
                phrase_meta['changed'] = phrase_changed
            except Exception as exc:
                phrase_meta = {'changed': False,
                               'error': f'{type(exc).__name__}: {exc}'}
        phrase_rerank_ms = (time.perf_counter()-t_phrase)*1000
        after_phrase_order = [row[0] for row in rows[:top]]
        phrase_reordered = after_time_order != after_phrase_order
        tree_meta = {'changed': False, 'downweighted': 0}
        t_tree = time.perf_counter()
        # 实体树降权只跳过超长 query；≤60 字均可参与。
        if tree_possible and pconn is not None:
            try:
                rows, tree_changed, tree_meta = rerank_search_docs_entity_tree(
                    rows, q, pconn, top)
                tree_meta['changed'] = tree_changed
            except Exception as exc:
                tree_meta = {'changed': False,
                             'error': f'{type(exc).__name__}: {exc}'}
        tree_rerank_ms = (time.perf_counter()-t_tree)*1000
        after_tree_order = [row[0] for row in rows[:top]]
        tree_reordered = after_phrase_order != after_tree_order
        entity_meta = {'changed': False, 'downweighted': 0}
        t_entity = time.perf_counter()
        # 学历/专业冲突降权最后执行，与已有因子连乘。
        if entity_active and pconn is not None:
            try:
                rows, entity_changed, entity_meta = rerank_search_docs_entities(
                    rows, q, pconn, top)
                entity_meta['changed'] = entity_changed
            except Exception as exc:
                entity_meta = {'changed': False,
                               'error': f'{type(exc).__name__}: {exc}'}
        entity_rerank_ms = (time.perf_counter()-t_entity)*1000
        entity_reordered = after_tree_order != [row[0] for row in rows[:top]]
        # M3b：仅 /search 在去重前对未被时间/实体降权的候选做标题覆盖提权。
        penalized_shas = {
            row[0] for row in rows
            if float(row[7]) > pre_rerank_scores.get(row[0], float(row[7]))
        } | set((entity_meta.get('conflicts') or {}).keys())
        rows, title_cov_changed, title_cov_meta = rerank_search_docs_title_cov(
            rows, used, penalized_shas=penalized_shas)
        t_dedupe = time.perf_counter()
        # 输出前只去 simhash 完全相同且正文 Jaccard≥0.95 的完全同文。
        rows, dedupe_meta = dedupe_search_rows(rows, pconn)
        dedupe_ms = (time.perf_counter()-t_dedupe)*1000
        results, seen, result_shas = [], set(), []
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
                results.append(result)
                result_shas.append(sha1)
                if len(results) >= top: break
        finally:
            if pconn is not None: pconn.close()
        date_map = date_fields_many(result_shas)
        for result in results:
            result.update(date_map.get(result['sha1']) or {
                'pub_date': None, 'date_source': None,
                'date_confidence': None, 'validity': None})
        blank_titles_moved = sum(
            1 for result in results
            if not isinstance(result.get('title'), str) or
            not result.get('title').strip())
        results = normalize_display_titles(results, 'rank')
        snippet_ms = (time.perf_counter()-t_snip)*1000
        took = round((time.perf_counter()-t0)*1000, 3)
        payload = {'query': q, 'top': top, 'took_ms': took, 'results': results,
                   'time_intent': time_meta['type'],
                   'time_changed': time_meta['changed'],
                   'time_reordered': time_reordered,
                   'time_meta': time_meta,
                   'phrase_changed': phrase_meta.get('changed', False),
                   'phrase_reordered': phrase_reordered,
                   'phrase_meta': phrase_meta,
                   'entity_tree_changed': tree_meta.get('changed', False),
                   'entity_tree_reordered': tree_reordered,
                   'entity_tree_meta': tree_meta,
                   'entity_changed': entity_meta.get('changed', False),
                   'entity_reordered': entity_reordered,
                   'entity_meta': entity_meta,
                   'title_cov_rerank': title_cov_meta,
                   'search_dedupe': dedupe_meta,
                   'blank_titles_moved': blank_titles_moved,
                   'semantics': semantics,
                   'and_hits': int(and_hits)}
        t_json = time.perf_counter()
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        json_ms = (time.perf_counter()-t_json)*1000
        self._send(200, None, t0,
                   {'query': q, 'top': top, 'n': len(results), 'semantics': semantics, 'hits': hits,
                    'fts_ms': round(build_ms+search_ms, 3), 'build_ms': round(build_ms, 3),
                    'search_ms': round(search_ms, 3), 'snippet_ms': round(snippet_ms, 3),
                    'json_ms': round(json_ms, 3),
                    'time_rerank_ms': round(time_rerank_ms, 3),
                    'phrase_rerank_ms': round(phrase_rerank_ms, 3),
                    'entity_tree_rerank_ms': round(tree_rerank_ms, 3),
                    'entity_rerank_ms': round(entity_rerank_ms, 3),
                    'search_dedupe_ms': round(dedupe_ms, 3),
                    'search_dedupe_removed': dedupe_meta.get('removed', 0),
                    'time_intent': time_meta['type'],
                    'time_changed': time_meta['changed'],
                    'time_reordered': time_reordered,
                    'time_meta': time_meta,
                    'phrase_changed': phrase_meta.get('changed', False),
                    'phrase_reordered': phrase_reordered,
                    'phrase_meta': phrase_meta,
                    'entity_tree_changed': tree_meta.get('changed', False),
                    'entity_tree_reordered': tree_reordered,
                    'entity_tree_meta': tree_meta,
                    'entity_changed': entity_meta.get('changed', False),
                    'entity_reordered': entity_reordered,
                    'entity_meta': entity_meta,
                    'blank_titles_moved': blank_titles_moved}, body=body)

    def handle_ask(self, parsed, t0):
        """处理 GET /ask 的检索、生成、校验与三态返回。
        输入已解析 URL 与起始时间；输出 JSON answered/refused/degraded。
        空查询/超长返回 400，检索失败返回 503，无证据直接拒答。
        生成保留 1 次重试；judge 失败转 degraded，正常校验决定 answered/refused。
        """
        params = parse_qs(parsed.query, keep_blank_values=True)
        q = params.get('q', [None])[0]
        if q is None or not q.strip():
            # 空查询与超长输入属于客户端错误，不进入检索。
            self._error(400, 'bad_request', 'q is required and must be non-empty', t0); return
        if len(q) > MAX_Q:
            self._error(400, 'bad_request', f'q exceeds {MAX_Q} characters', t0); return

        # 检索阶段先固定证据集合，后续 LLM 与 judge 均复用。
        t_ret = time.perf_counter()
        try:
            citations, used, semantics, nhits, pool_n, time_meta = retrieve_for_ask(q)
        except EmptyQueryError as exc:
            self._error(400, 'bad_request', str(exc), t0, {'query': q}); return
        except Exception as exc:
            self._error(503, 'retrieval_failed', f'{type(exc).__name__}: {exc}', t0,
                        {'query': q}); return
        retrieval_ms = (time.perf_counter()-t_ret)*1000
        entity_meta = time_meta.get('entity') or {'changed': False}
        time_fields = {'time_intent': time_meta['type'],
                       'time_changed': bool(time_meta['changed']),
                       'time_reordered': bool(time_meta.get('reordered', False)),
                       'time_meta': time_meta,
                       'entity_changed': bool(time_meta.get('entity_changed', False)),
                       'entity_reordered': bool(time_meta.get('entity_reordered', False)),
                       'entity_meta': entity_meta,
                       'entity_tree_changed': bool(time_meta.get('entity_tree_changed', False)),
                       'entity_tree_reordered': bool(time_meta.get('entity_tree_reordered', False)),
                       'entity_tree_meta': time_meta.get('entity_tree') or {'changed': False},
                       'phrase_changed': bool(time_meta.get('phrase_changed', False)),
                       'phrase_reordered': bool(time_meta.get('phrase_reordered', False)),
                       'phrase_meta': time_meta.get('phrase') or {'changed': False}}
        base_extra = {'query': q, 'evidence_count': len(citations),
                      'retrieval_ms': round(retrieval_ms, 3), 'pool': pool_n,
                      'semantics': semantics, 'hits': nhits,
                      'prompt_version': PROMPT_VERSION, **time_fields}

        judge_model = (LLM_JUDGE_MODEL or LLM_MODEL).strip()
        self_judge = (judge_model == LLM_MODEL.strip())
        judge_independence = judge_independence_level()
        base_extra['judge_independence'] = judge_independence
        if not (LLM_KEY and LLM_BASE_URL and LLM_MODEL):
            took = round((time.perf_counter()-t0)*1000, 3)
            verification = {'performed': False, 'available': False,
                            'reason': 'llm_not_configured'}
            payload = {
                'query': q, 'status': 'degraded', 'answer': None,
                'reason': 'llm_not_configured',
                'message': 'LLM 未配置，当前为离线模式（仅 /health 与 /search 可用）：'
                           'RAG_LLM_API_KEY / RAG_LLM_BASE_URL / RAG_LLM_MODEL 未完整设置',
                'citations': citations, 'evidence_count': len(citations),
                'took_ms': took, 'generation_ms': 0.0, 'judge_ms': 0.0,
                'model': LLM_MODEL, 'judge_model': judge_model,
                'self_judge': self_judge,
                'judge_independence': judge_independence,
                'verification': verification, **time_fields,
            }
            self._send(200, payload, t0, {
                **base_extra, 'ask_status': 'degraded',
                'reason': 'llm_not_configured',
                'generation_ms': 0.0, 'judge_ms': 0.0,
            })
            return
        if not citations:
            # 无证据时直接拒答，避免向生成模型发送空上下文。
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
                       'verification': verification, **time_fields}
            self._send(200, payload, t0, {**base_extra, 'ask_status': 'refused',
                                          'reason': 'generator_insufficient',
                                          'generation_ms': 0.0, 'judge_ms': 0.0})
            return

        # 生成保留 1 次重试；失败由下方统一降级。
        t_llm = time.perf_counter()
        try:
            content, llm_error, llm_attempts = call_llm_with_attempts(
                build_ask_messages(q, citations), retries=1)
        except LLMConfigError as exc:
            took = round((time.perf_counter()-t0)*1000, 3)
            verification = {'performed': False, 'available': False,
                            'reason': 'llm_not_configured'}
            payload = {'query': q, 'status': 'degraded', 'answer': None,
                       'reason': 'llm_not_configured',
                       'message': f'LLM 未配置，当前为离线模式（仅 /health 与 /search 可用）：{exc}',
                       'citations': citations, 'evidence_count': len(citations),
                       'took_ms': took, 'generation_ms': 0.0, 'judge_ms': 0.0,
                       'generation_attempts': [],
                       'model': LLM_MODEL, 'judge_model': judge_model,
                       'self_judge': self_judge,
                       'judge_independence': judge_independence,
                       'verification': verification, **time_fields}
            extra = {**base_extra, 'ask_status': 'degraded',
                     'reason': 'llm_not_configured',
                     'generation_ms': 0.0, 'judge_ms': 0.0}
            self._send(200, payload, t0, extra)
            return
        generation_ms = (time.perf_counter()-t_llm)*1000

        if llm_error:
            extra = {**base_extra, 'generation_ms': round(generation_ms, 3),
                     'generation_attempts': llm_attempts,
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
                       'generation_attempts': llm_attempts,
                       'model': LLM_MODEL, 'judge_model': judge_model,
                       'self_judge': self_judge,
                       'judge_independence': judge_independence,
                       'verification': verification, **time_fields}
            extra.update({'ask_status': 'degraded', 'reason': llm_error})
            self._send(200, payload, t0, extra)
            return

        t_parse = time.perf_counter()
        classified = classify_generated_answer(content, len(citations))
        parse_ms = (time.perf_counter()-t_parse)*1000
        extra = {**base_extra, 'generation_ms': round(generation_ms, 3),
                 'generation_attempts': llm_attempts,
                 'parse_ms': round(parse_ms, 3), 'judge_ms': 0.0,
                 'model': LLM_MODEL, 'judge_model': judge_model,
                 'self_judge': self_judge}

        if classified['status'] != 'answered':
            # 生成结果不满足 answered 时保持其拒答/降级原因。
            took = round((time.perf_counter()-t0)*1000, 3)
            verification = {'performed': False, 'available': False,
                            'reason': classified['reason']}
            payload = {'query': q, 'status': classified['status'], 'answer': None,
                       'reason': classified['reason'], 'citations': citations,
                       'evidence_count': len(citations), 'took_ms': took,
                       'generation_ms': round(generation_ms, 3), 'judge_ms': 0.0,
                       'generation_attempts': llm_attempts,
                       'model': LLM_MODEL, 'judge_model': judge_model,
                       'self_judge': self_judge,
                       'judge_independence': judge_independence,
                       'verification': verification, **time_fields}
            extra.update({'ask_status': classified['status'],
                          'reason': classified['reason']})
            self._send(200, payload, t0, extra)
            return

        # judge 失败只降级，不把未校验答案冒充 answered。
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
                   'generation_attempts': llm_attempts,
                   'judge_ms': round(judge_ms, 3), 'model': LLM_MODEL,
                   'judge_model': judge_model, 'self_judge': self_judge,
                   'judge_independence': judge_independence,
                   'judge_attempts': verification.get('judge_attempts', []),
                   'verification': verification, **time_fields}
        extra.update({'ask_status': status, 'reason': reason,
                      'judge_ms': round(judge_ms, 3),
                      'judge_attempts': verification.get('judge_attempts', []),
                      'citation_support_rate': verification.get('citation_support_rate'),
                      'self_judge': self_judge})
        self._send(200, payload, t0, extra)

def main():
    global INDEX, PARA_DB, DATE_DB, LOG_PATH
    global LLM_BASE_URL, LLM_MODEL, LLM_JUDGE_MODEL
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--index', default=str(DEFAULT_INDEX))
    ap.add_argument('--para', default=str(DEFAULT_PARA))
    ap.add_argument('--date', default=str(DEFAULT_DATE))
    ap.add_argument('--log', default=str(LOG_PATH))
    ap.add_argument('--llm-base-url', default='')
    ap.add_argument('--llm-model', default='')
    ap.add_argument('--llm-judge-model', default='')
    args = ap.parse_args()
    INDEX = Path(args.index).expanduser()
    PARA_DB = Path(args.para).expanduser()
    DATE_DB = Path(args.date).expanduser()
    LOG_PATH = Path(args.log).expanduser()
    if args.llm_base_url:
        LLM_BASE_URL = args.llm_base_url.strip()
    if args.llm_model:
        LLM_MODEL = args.llm_model.strip()
    if args.llm_judge_model:
        LLM_JUDGE_MODEL = args.llm_judge_model.strip()
    if not INDEX.exists():
        print(f'missing doc index: {INDEX}', file=sys.stderr)
        raise SystemExit(3)
    if not PARA_DB.exists():
        raise SystemExit(f'missing para db: {PARA_DB}')
    if not DATE_DB.exists():
        print(f'missing date sidecar: {DATE_DB}', file=sys.stderr)
        raise SystemExit(4)
    if not (LLM_KEY and LLM_BASE_URL and LLM_MODEL):
        print('warning: LLM config incomplete (RAG_LLM_API_KEY / RAG_LLM_BASE_URL / '
              'RAG_LLM_MODEL); starting in offline mode: /health and /search work, '
              '/ask returns degraded (llm_not_configured)', file=sys.stderr, flush=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    run_warmup()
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
