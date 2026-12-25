"""爬虫主引擎：线程池 + 每主机礼貌性 + 断点续爬 + 链接入库。"""
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib import robotparser
from urllib.parse import urlsplit

import requests
import urllib3
from requests.adapters import HTTPAdapter

# 证书有问题的站回退到 verify=False 时，urllib3 会对每次请求打一条 InsecureRequestWarning，
# 日志会被刷爆；这里统一静音（只在 TLS 回退路径上才真的会用到）。
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

from . import charset_util, config, extract, urlnorm
from .frontier import Frontier, Item
from .store import Store, acquire_writer_lock

log = logging.getLogger("crawler")

HTML_TYPES = {"text/html", "application/xhtml+xml"}
AMBIGUOUS_BINARY_TYPES = {"", "application/octet-stream", "binary/octet-stream"}
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


# ---------------------------------------------------------------------- 指标
class Metrics:
    """分阶段计时 + 计数。用于解释"时间到底花在哪"。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # 线程本地累加、出日志时才合并：每页有十几次 inc/add_time，共享一把锁
        # 在 32 线程下就是热点（笔记 §25.4 提速方向 3）。
        self._local = threading.local()
        self._stores: list[dict] = []

    def _store(self) -> dict:
        store = getattr(self._local, "store", None)
        if store is None:
            store = {"counters": Counter(), "totals": Counter(), "samples": Counter()}
            self._local.store = store
            with self._lock:
                self._stores.append(store)
        return store

    def inc(self, key: str, n: int = 1) -> None:
        self._store()["counters"][key] += n

    def add_time(self, key: str, seconds: float) -> None:
        store = self._store()
        store["totals"][key] += float(seconds)
        store["samples"][key] += 1

    def snapshot(self) -> dict:
        with self._lock:
            stores = list(self._stores)
        counters: Counter[str] = Counter()
        totals: Counter[str] = Counter()
        samples: Counter[str] = Counter()
        for store in stores:
            counters.update(store["counters"])
            totals.update(store["totals"])
            samples.update(store["samples"])
        return {
            "counters": dict(counters),
            "avg": {k: totals[k] / samples[k] for k in totals if samples[k]},
        }


# ------------------------------------------------------------------ robots
class RobotsCache:
    """robots.txt 规则缓存（内存 + 落库），避免反复抓取。"""

    def __init__(self, store: Store) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._parsers: dict[str, robotparser.RobotFileParser] = {}
        self._locks: dict[str, threading.Lock] = {}

    def _host_lock(self, host: str) -> threading.Lock:
        with self._lock:
            lock = self._locks.get(host)
            if lock is None:
                lock = self._locks[host] = threading.Lock()
            return lock

    def _fetch(self, host: str, scheme: str) -> str:
        """抓一次 robots.txt。

        200 -> 规则落库（下次运行直接复用）；4xx -> 落库为空（该站没有 robots）；
        超时/5xx -> 只在本次运行内按"无 robots"处理，不落库，留给下次重试。
        否则一次网络抖动会把"暂时抓不到"永久固化成"这个站没有 robots"。
        """
        url = f"{scheme}://{host}/robots.txt"
        try:
            with requests.Session() as session:
                session.trust_env = False
                session.proxies = {}
                resp = session.get(url, timeout=(5.0, 8.0),
                                   headers={"User-Agent": config.USER_AGENT})
        except requests.RequestException:
            return ""
        if 400 <= resp.status_code < 500:
            self._store.save_robots(host, "", int(time.time()))
            return ""
        if resp.status_code != 200:
            return ""
        text = resp.content.decode("utf-8", "replace")
        self._store.save_robots(host, text, int(time.time()))
        return text

    def _parser(self, host: str, scheme: str) -> robotparser.RobotFileParser:
        with self._lock:
            cached = self._parsers.get(host)
        if cached is not None:
            return cached
        with self._host_lock(host):
            with self._lock:
                cached = self._parsers.get(host)
            if cached is not None:
                return cached
            text = self._store.get_robots_text(host)
            if text is None:
                text = self._fetch(host, scheme)
            parser = robotparser.RobotFileParser()
            parser.parse(text.splitlines())
            with self._lock:
                self._parsers[host] = parser
            return parser

    def rules_for(self, url: str) -> tuple[bool, str, float | None]:
        """返回 (是否允许, host, crawl_delay)；取不到 robots 视为允许。"""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        if not host:
            return False, "", None
        parser = self._parser(host, parts.scheme or "https")
        try:
            allowed = parser.can_fetch(config.USER_AGENT, url)
        except Exception:  # robots 解析异常不应中断抓取
            allowed = True
        delay = None
        try:
            raw_delay = parser.crawl_delay(config.USER_AGENT)
            if raw_delay:
                delay = min(float(raw_delay), config.ROBOTS_CRAWL_DELAY_MAX)
        except Exception:
            delay = None
        return allowed, host, delay


# ---------------------------------------------------------------------- 引擎
def _join_anchors(anchors: list[str]) -> str | None:
    """至多 3 个去重锚文本，\\x1f 分隔，总长 <=300。"""
    picked: list[str] = []
    seen: set[str] = set()
    for anchor in anchors:
        anchor = (anchor or "").strip()
        if not anchor or anchor in seen:
            continue
        seen.add(anchor)
        picked.append(anchor)
        if len(picked) >= 3:
            break
    return "\x1f".join(picked)[:300] or None


def _looks_html(body: bytes) -> bool:
    """响应头把 HTML 标成 octet-stream 时，用正文开头复核，避免误跳过。"""
    head = body[:8192].lstrip().lower()
    return any(marker in head for marker in (
        b"<!doctype html", b"<html", b"<head", b"<title", b"<meta",
    ))


def _nofollow_reason(canon: str, depth: int) -> str | None:
    """登记节点与边、但不入队抓取的原因：挡住会无限膨胀的爬虫陷阱。

    实测 ruc 域下没有真陷阱（分页/会话/日历类 URL 都是 0 条），这三道闸只是保险，
    只挡极端情况：深度过深、URL 过长、查询参数过多。正常页面不受影响。
    """
    if depth > config.MAX_DEPTH:
        return "depth"
    if len(canon) > config.MAX_URL_LENGTH:
        return "long"
    _, _, query = canon.partition("?")
    if query and query.count("&") + 1 > config.MAX_QUERY_PARAMS:
        return "params"
    return None


def _junk_url(canon: str) -> str | None:
    """已知无正文价值的 URL 形态（见 config.SKIP_URL_PATTERNS）。

    §31 实测：期刊站的 `getTxtFile.do?fileType=EndNote` 返回引用文件、`showArticleByLexeme.do`
    返回空壳页。这类 URL 只登记节点与边，不抓正文。
    """
    if "showArticleByLexeme.do" in canon:
        query = canon.partition("?")[2]
        aid = ""
        for kv in query.split("&"):
            k, _, v = kv.partition("=")
            if k == "articleID":
                aid = v
        if not aid:                      # 只有参数为空/缺失才是壳页（§41.8 实测）
            return "junk:showArticleByLexeme(empty)"
    for pat in config.SKIP_URL_PATTERNS:
        if pat in canon:
            return "junk:" + pat
    path = canon.partition("?")[0].partition("#")[0].lower()
    if path.endswith(config.STATIC_ASSET_EXT):
        return "junk:static"
    if path.endswith(config.ATTACHMENT_EXT):
        return "junk:attachment"
    return None


class Crawler:
    def __init__(self, seeds=(), ta_urls=(), workers: int | None = None,
                 max_pages: int = 0, store: Store | None = None,
                 requeue_seeds: bool = False, expand_links: bool = True,
                 load_pending: bool = True, enqueue_existing_seeds: bool = False) -> None:
        self.store = store or Store()
        # 单写者守卫（笔记 §42）：多实例并发写同一个库会把主库写坏。
        self._writer_lock = acquire_writer_lock(self.store.path)
        self.frontier = Frontier()
        self.metrics = Metrics()
        self.robots = RobotsCache(self.store)
        self._stop = threading.Event()
        self._workers = workers or config.WORKERS
        self._max_pages = max_pages or config.MAX_PAGES
        self._pages = 0
        self._pages_lock = threading.Lock()
        self._limit_hit = False
        self._started = time.time()
        self._seed_urls = [s for s in seeds if s.strip()]
        self._requeue_seeds = requeue_seeds
        self._expand_links = expand_links
        self._load_pending = load_pending
        self._enqueue_existing_seeds = enqueue_existing_seeds
        self._ta = {c for c in (urlnorm.normalize(u) for u in ta_urls) if c}
        self._ta_ids: list[int] = []
        self._retry_heap: list[tuple[float, str, int, Item]] = []
        self._retry_lock = threading.Lock()
        self._persisted_done: dict[str, int] = {}
        self._persisted_fail: dict[str, int] = {}
        self._persisted_next: dict[str, float] = {}
        # 证书有问题的站（如 www.ccrl.ruc.edu.cn）：第一次 SSLError 后记住，
        # 后续对该主机直接不校验证书，省掉每次都白跑一次握手。
        self._insecure_hosts: set[str] = set()

    # ------------------------------------------------------------ 工具
    def _level(self, canon: str, depth: int) -> int:
        if canon in self._ta:
            return 2
        return 1 if depth <= 2 else 0

    def _priority(self, canon: str, depth: int) -> int:
        return self._level(canon, depth)

    def request_stop(self) -> None:
        log.warning("收到停止信号：等当前页处理完就退出")
        self._stop.set()
        self.frontier.stop()

    # ------------------------------------------------------------ 装载与种子
    def _load_state(self) -> None:
        host_rows = self.store.load_host_state()
        for host, row in host_rows.items():
            self.frontier.restore_host(host, row["next_allowed_at"],
                                       row["avg_fetch_secs"], row["fail_streak"],
                                       row["pages_done"])
        if not self._load_pending:
            log.info("只处理显式种子：不装载库内其他 pending（主机状态 %d 个）", len(host_rows))
            return
        rows = self.store.load_pending()
        junk_ids = [row["id"] for row in rows if _junk_url(row["canon"])]
        if junk_ids:
            self.store.mark_skipped_many(junk_ids, "junk_url")
        loaded = 0
        for row in rows:
            if _junk_url(row["canon"]):
                continue
            item = Item(row["id"], row["canon"], row["depth"], row["attempts"])
            self.frontier.add(row["host"], item, self._level(row["canon"], row["depth"]))
            loaded += 1
        log.info("装载 pending URL %d 条（其中 %d 条按 SKIP_URL_PATTERNS 跳过）、主机状态 %d 个",
                 loaded, len(junk_ids), len(host_rows))

    def seed(self, urls, label: str = "种子") -> int:
        added = 0
        for raw in urls:
            canon = urlnorm.normalize(raw)
            if not canon:
                log.warning("种子无法规范化，跳过：%r", raw)
                continue
            host = urlnorm.host_of(canon)
            if not urlnorm.in_scope(host):
                log.warning("种子不在 %s 域内，跳过：%s", config.DOMAIN_SUFFIX, canon)
                continue
            url_id, created = self.store.ensure_url(canon, raw=raw, depth=0, priority=2)
            row = None if created else self.store.conn.execute(
                "SELECT state FROM url WHERE id=?", (url_id,)).fetchone()
            if created or (self._enqueue_existing_seeds and row is not None
                           and row["state"] == "pending"):
                self.frontier.add(host, Item(url_id, canon, 0), 2)
                added += 1
        log.info("新增%s %d 条（已入队/已抓取的不再入队）", label, added)
        return added

    # ------------------------------------------------------------ 重试队列
    def _schedule_retry(self, host: str, item: Item, delay: float) -> None:
        with self._retry_lock:
            self._retry_heap.append((time.time() + delay, host, self._level(item.canon, item.depth), item))
            self.frontier.set_external(len(self._retry_heap))

    def _retry_loop(self) -> None:
        while not self._stop.is_set():
            now = time.time()
            due, keep = [], []
            with self._retry_lock:
                for entry in self._retry_heap:
                    (due if entry[0] <= now else keep).append(entry)
                self._retry_heap = keep
                # 顺序要紧：先把到期项放回 frontier（size 增加），再下调 external。
                # 反过来的话，take() 可能在两步之间看到 size==0/active==0/external==0，
                # 判定"全部抓完"而让 worker 集体退出，这批重试就被丢掉了。
                for _, host, level, item in due:
                    self.frontier.add(host, item, level)
                self.frontier.set_external(len(keep))
            self._stop.wait(1.0)

    # ------------------------------------------------------------ 内容落盘
    @staticmethod
    def _save_content(body: bytes) -> tuple[str, str]:
        sha1 = hashlib.sha1(body).hexdigest()
        path = config.HTML_DIR / sha1[:2] / (
            f"{sha1}.html.gz" if config.COMPRESS_HTML else f"{sha1}.html")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            # tmp 名带线程号：同一内容被多个线程同时写入时不会互踩
            tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            if config.COMPRESS_HTML:
                with gzip.open(tmp, "wb") as handle:
                    handle.write(body)
            else:
                with open(tmp, "wb") as handle:
                    handle.write(body)
            os.replace(tmp, path)
        return sha1, str(path)

    @staticmethod
    def _header_charset(resp: requests.Response) -> str | None:
        content_type = resp.headers.get("Content-Type") or ""
        match = re.search(r"charset\s*=\s*([\w\-]+)", content_type, re.I)
        return match.group(1) if match else None

    @staticmethod
    def _read_body(resp: requests.Response) -> tuple[bytes, bool]:
        chunks, total, truncated = [], 0, False
        for chunk in resp.iter_content(64 * 1024):
            if not chunk:
                continue
            chunks.append(chunk)
            total += len(chunk)
            if total > config.MAX_PAGE_BYTES:
                truncated = True
                break
        body = b"".join(chunks)[: config.MAX_PAGE_BYTES]
        return body, truncated

    # ------------------------------------------------------------ 一页的处理
    def _handle(self, session: requests.Session, host: str, item: Item) -> tuple[float, bool]:
        """处理一页，返回 (本次抓取耗时, 该主机是否"健康")。

        所有分支都必须返回，由 worker 统一调用 frontier.release()，
        保证 take/release 严格配对（否则 active 计数会失衡导致提前退出）。
        """
        junk = _junk_url(item.canon)
        if junk:
            self.metrics.inc("skipped_junk")
            self.store.mark_skipped(item.url_id, junk)
            return 0.0, True

        robots_started = time.time()
        robots_started = time.time()
        allowed, _, crawl_delay = self.robots.rules_for(item.canon)
        # 首次遇到某个主机时，这里会同步联网抓一次 robots.txt（见 RobotsCache._parser）。
        # 它发生在页面处理路径上，以前完全没计时，是"每页账面差 0.5s"的嫌疑人之一。
        self.metrics.add_time("robots", time.time() - robots_started)
        if crawl_delay:
            self.frontier.set_min_interval(host, crawl_delay)
        if not allowed:
            self.metrics.inc("skipped_robots")
            self.store.mark_skipped(item.url_id, "robots")
            return 0.0, True

        started = time.time()
        try:
            resp = session.get(item.canon, stream=True, allow_redirects=True,
                               timeout=(config.CONNECT_TIMEOUT, config.READ_TIMEOUT),
                               verify=host not in self._insecure_hosts)
        except requests.Timeout:
            self._fail(host, item, None, "timeout")
            return 0.0, False
        except requests.TooManyRedirects:
            self.store.mark_failed(item.url_id, None, item.attempts + 1, 0.0, "too_many_redirects")
            return 0.0, True
        except requests.exceptions.SSLError:
            # 证书链有问题的校内站不少（自签/旧链）。回退一次"不校验证书"是安全的：
            # 我们只取公开网页正文，不做任何需要信任的写操作。
            if not config.TLS_VERIFY_FALLBACK:
                self._fail(host, item, None, "SSLError")
                return 0.0, False
            self._insecure_hosts.add(host)
            self.metrics.inc("tls_fallback")
            try:
                resp = session.get(item.canon, stream=True, allow_redirects=True,
                                   timeout=(config.CONNECT_TIMEOUT, config.READ_TIMEOUT),
                                   verify=False)
            except requests.RequestException as exc:
                self._fail(host, item, None, type(exc).__name__)
                return 0.0, False
        except requests.RequestException as exc:
            self._fail(host, item, None, type(exc).__name__)
            return 0.0, False

        try:
            elapsed = time.time() - started
            # 注意：stream=True 时上面的 session.get() 只等到响应头就返回了，
            # elapsed 是 TTFB，不含正文下载。正文时间单独记在 "body" 里 ——
            # 以前它两边都没算，账面上每页少了一大截。
            self.metrics.add_time("ttfb", elapsed)
            code = resp.status_code
            if code != 200:
                return self._bad_status(host, item, code, elapsed)
            return self._good_response(host, item, resp, elapsed)
        finally:
            resp.close()

    def _bad_status(self, host: str, item: Item, code: int, elapsed: float) -> tuple[float, bool]:
        self.metrics.inc(f"http_{code // 100}xx")
        if code in RETRYABLE_STATUS:
            if code in (429, 503):
                self.frontier.cooldown(host, min(30.0, config.HOST_COOLDOWN / 10))
            self._fail(host, item, code, f"http_{code}")
            return 0.0, False
        # 404/403 等属于正常响应：记录后不再重试，也不惩罚主机
        self.store.mark_failed(item.url_id, code, item.attempts + 1, 0.0, f"http_{code}")
        return elapsed, True

    def _good_response(self, host: str, item: Item, resp: requests.Response,
                       elapsed: float) -> tuple[float, bool]:
        self.metrics.inc("http_2xx")
        raw_content_type = resp.headers.get("Content-Type") or ""
        content_type = raw_content_type.split(";")[0].strip().lower()
        ambiguous_type = content_type in AMBIGUOUS_BINARY_TYPES
        if not ambiguous_type and content_type not in HTML_TYPES:
            self.metrics.inc("skipped_ctype")
            self.store.mark_skipped(item.url_id, "ctype:" + content_type)
            return elapsed, True

        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > config.MAX_PAGE_BYTES * 4:
            self.metrics.inc("skipped_too_large")
            self.store.mark_skipped(item.url_id, "too_large:" + declared)
            return elapsed, True
        body_started = time.time()
        body, truncated = self._read_body(resp)
        self.metrics.add_time("body", time.time() - body_started)
        if not body:
            self.store.mark_failed(item.url_id, 200, item.attempts + 1, 0.0, "empty_body")
            return elapsed, True
        if ambiguous_type and not _looks_html(body):
            self.metrics.inc("skipped_ctype")
            self.store.mark_skipped(item.url_id, "ctype:" + (content_type or "missing_html_sniff"))
            return elapsed, True

        url_id = item.url_id
        page_canon = item.canon
        final_canon = urlnorm.normalize(resp.url) or page_canon
        if final_canon != page_canon:
            final_host = urlnorm.host_of(final_canon)
            if not urlnorm.in_scope(final_host):
                self.metrics.inc("redirect_out_of_scope")
                self.store.mark_skipped(url_id, "redirect_out_of_scope")
                return elapsed, True
            final_id, created = self.store.ensure_url(final_canon, raw=resp.url, depth=item.depth)
            self.store.set_redirect(url_id, final_id)
            if not created and self.store.page_exists(final_id):
                self.metrics.inc("redirect_shortcut")
                return elapsed, True
            self.metrics.inc("redirects")
            if final_host != host:
                # 这次请求顺带访问了目标主机，必须补记它的礼貌性间隔
                self.frontier.touch_host(final_host, elapsed)
            url_id, page_canon = final_id, final_canon

        save_started = time.time()
        text, charset_used = charset_util.detect_and_decode(body, self._header_charset(resp))
        content_sha1, content_path = self._save_content(body)
        self.metrics.add_time("save", time.time() - save_started)
        self.metrics.inc("bytes", len(body))
        if truncated:
            self.metrics.inc("truncated_body")

        parse_started = time.time()
        note = None
        try:
            title, title_source, raw_links, links_truncated = extract.parse(text, page_canon)
            if links_truncated:
                note = "links_truncated"
                self.metrics.inc("links_truncated")
        except Exception as exc:  # 解析失败也要把内容留下，后续可重解析
            title, title_source, raw_links = "", "", []
            note = "parse_error:" + type(exc).__name__
            self.metrics.inc("parse_error")
        self.metrics.add_time("parse", time.time() - parse_started)

        # 纯 Python 的逐链接处理（规范化 + 分站内/站外），吃 GIL，以前没计时
        classify_started = time.time()
        links, ext_links, ext_out = self._classify_links(raw_links, item.depth, page_canon)
        self.metrics.add_time("classify", time.time() - classify_started)

        store_started = time.time()
        self.store.persist_page(
            url_id=url_id, title=title, title_source=title_source, charset=charset_used,
            content_type=(resp.headers.get("Content-Type") or ""), content_sha1=content_sha1,
            content_path=content_path, content_bytes=len(body), fetch_seconds=elapsed,
            http_code=200, ext_out=ext_out, fetcher_version=config.FETCHER_VERSION,
            links=links, ext_links=ext_links, note=note,
        )
        self.metrics.add_time("store", time.time() - store_started)
        self.metrics.inc("pages")
        return elapsed, True

    def _classify_links(self, raw_links: list[tuple[str, str]], depth: int,
                        page_canon: str) -> tuple[list[tuple[int, int, str]], list[tuple[str, int]], int]:
        per_dst: dict[str, list[str]] = defaultdict(list)
        external: Counter[str] = Counter()
        t_norm = time.time()
        for absolute, anchor in raw_links:
            canon = urlnorm.normalize(absolute)
            if not canon or canon == page_canon:
                continue
            host = urlnorm.host_of(canon)
            if urlnorm.in_scope(host):
                per_dst[canon].append(anchor)
            else:
                external[host] += 1
        self.metrics.add_time("cl_norm", time.time() - t_norm)
        self.metrics.inc("raw_links", len(raw_links))
        self.metrics.inc("uniq_dst", len(per_dst))

        next_depth = depth + 1
        # 先算好每个目标的元信息，再一次性批量注册（笔记 §25.4：逐条 ensure_url
        # 每条都要重抢一次 GIL，是 classify 阶段 0.4~0.6s/页 的根因）。
        plan: list[tuple[str, str, list[str], str | None]] = []
        for canon, anchors in per_dst.items():
            host = urlnorm.host_of(canon)
            # 爬虫陷阱防线：节点和边照记（PageRank 要用），但不入队抓取
            nofollow = _nofollow_reason(canon, next_depth) or _junk_url(canon)
            plan.append((canon, host, anchors, nofollow))
        registered = self.store.ensure_urls([
            (canon, None, next_depth, self._priority(canon, next_depth),
             "pending" if self._expand_links and not nofollow else "skipped")
            for canon, _host, _anchors, nofollow in plan
        ])
        links: list[tuple[int, int, str]] = []
        for (canon, host, anchors, nofollow), (dst_id, created) in zip(plan, registered):
            links.append((dst_id, len(anchors), _join_anchors(anchors) or ""))
            if not created or not self._expand_links:
                continue
            if nofollow:
                self.metrics.inc("nofollow_" + nofollow)
                continue
            self.frontier.add(host, Item(dst_id, canon, next_depth),
                              self._level(canon, next_depth))
        return links, list(external.items()), sum(external.values())

    def _fail(self, host: str, item: Item, http_code: int | None, note: str) -> None:
        attempts = item.attempts + 1
        if attempts < config.MAX_ATTEMPTS:
            delay = config.RETRY_BACKOFF[min(attempts - 1, len(config.RETRY_BACKOFF) - 1)]
            self.store.mark_failed(item.url_id, http_code, attempts, time.time() + delay, note)
            self._schedule_retry(host, item._replace(attempts=attempts), delay)
            self.metrics.inc("retries")
        else:
            self.store.mark_failed(item.url_id, http_code, attempts, 0.0, note)
            self.metrics.inc("failed")

    # ------------------------------------------------------------ worker
    def _make_session(self) -> requests.Session:
        session = requests.Session()
        # 校园网页必须直连：不读取 http(s)_proxy，也不让 .netrc 改变请求。
        session.trust_env = False
        session.proxies = {}
        session.headers.update({
            "User-Agent": config.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        })
        # 不保存 Cookie：站点之间互不干扰，也避免被会话状态牵着走
        session.cookies.clear()
        session.max_redirects = config.MAX_REDIRECTS
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=4, max_retries=0)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        return session

    def _worker(self, index: int) -> None:
        session = self._make_session()
        try:
            while not self._stop.is_set():
                wait_started = time.time()
                taken = self.frontier.take()
                if taken is None:
                    return
                self.metrics.add_time("wait", time.time() - wait_started)
                host, item = taken
                cycle_started = time.time()
                elapsed, host_ok = 0.0, False
                try:
                    mark_started = time.time()
                    self.store.mark_in_progress(item.url_id)
                    self.metrics.add_time("mark", time.time() - mark_started)
                    elapsed, host_ok = self._handle(session, host, item)
                except Exception:
                    # 注意：这里绝不能 rollback —— 批量事务里还有别的页已写好的数据，
                    # 回滚会把它们一起丢掉。把本页标记为失败即可（未提交的 in_progress
                    # 会在下次启动时被 recover() 归位为 pending 重抓）。
                    log.exception("worker#%d 处理 %s 时异常", index, item.canon)
                    host_ok = False
                    try:
                        self.store.mark_failed(item.url_id, None, item.attempts + 1,
                                               0.0, "worker_exception")
                    except Exception:
                        log.exception("标记失败状态时又出错：%s", item.canon)
                finally:
                    self.frontier.release(host, elapsed, ok=host_ok)
                    # 整页占用的墙钟时间（take 到 release），用来算线程占用率：
                    # 它明显大于"各阶段之和"就说明有阶段没计时；明显小于
                    # 线程数×运行时间/完成页数 就说明线程在空等主机。
                    self.metrics.add_time("cycle", time.time() - cycle_started)
                    if elapsed:
                        self.metrics.add_time("fetch", elapsed)
                    with self._pages_lock:
                        self._pages += 1
                        done = self._pages
                        # 只让第一个跨过上限的线程负责收工，否则每个线程都会喊一次
                        hit_limit = bool(self._max_pages and done >= self._max_pages
                                         and not self._limit_hit)
                        if hit_limit:
                            self._limit_hit = True
                        # 进度日志的判定必须在锁里：否则几十个线程会同时判定"跨过 50 的
                        # 整数倍"并一起进 _log_progress，各自去落库几百个主机状态，
                        # 把整个进程卡在原地（实测就是日志风暴 + 几十秒停顿）。
                        should_log = done % config.PROGRESS_EVERY == 0
                if should_log:
                    self._log_progress()
                if hit_limit:
                    log.info("达到 --max-pages=%d，主动停止", self._max_pages)
                    self.request_stop()
        finally:
            session.close()

    # ------------------------------------------------------------ 进度与主循环
    def _persist_host_state(self, snapshot: dict) -> None:
        """把每个主机的下次可访问时间/失败次数/已抓页数落库，重启后礼貌性不丢。"""
        done = snapshot.get("done", {})
        fail = snapshot.get("fail", {})
        avg = snapshot.get("avg", {})
        rows: list[tuple[str, float, int, float, int]] = []
        for host, next_allowed_at in snapshot["next"].items():
            total = done.get(host, 0)
            delta = total - self._persisted_done.get(host, 0)
            fail_streak = fail.get(host, 0)
            if (not delta and fail_streak == self._persisted_fail.get(host, 0)
                    and abs(next_allowed_at - self._persisted_next.get(host, 0.0)) < 0.05):
                continue
            self._persisted_done[host] = total
            self._persisted_fail[host] = fail_streak
            self._persisted_next[host] = next_allowed_at
            rows.append((host, next_allowed_at, fail_streak, avg.get(host, 0.0), delta))
        self.store.update_hosts(rows)

    def _log_progress(self, final: bool = False) -> None:
        snapshot = self.frontier.snapshot()
        self._persist_host_state(snapshot)
        metrics = self.metrics.snapshot()
        counters = metrics["counters"]
        averages = metrics["avg"]
        elapsed = time.time() - self._started
        done = self._pages
        rate = done / elapsed if elapsed > 0 else 0.0
        log.info(
            "%s完成 %d | 队列 %d | 在飞 %d | 活跃主机 %d | 速率 %.1f 页/s | "
            "ttfb %.2fs | parse %.2fs | store %.2fs | 4xx %d | 重试 %d | "
            "跳过(robots/类型) %d/%d | 重定向 %d | 新 URL %d",
            "【最终】" if final else "【进度】", done, snapshot["size"], snapshot["active"],
            snapshot["hosts_queued"], rate,
            averages.get("ttfb", 0.0), averages.get("parse", 0.0), averages.get("store", 0.0),
            counters.get("http_4xx", 0), counters.get("retries", 0),
            counters.get("skipped_robots", 0), counters.get("skipped_ctype", 0),
            counters.get("redirects", 0), self.store.new_urls,
        )
        # 时间去向：每一列都是"每页平均值"，加起来应该接近 cycle（整页占用）
        phases = (("空等", "wait"), ("robots", "robots"), ("标记", "mark"),
                  ("等响应头", "ttfb"), ("下载正文", "body"),
                  ("存盘", "save"), ("解析", "parse"), ("归类链接", "classify"),
                  ("入库", "store"))
        parts = " + ".join(f"{name} {averages.get(k, 0.0):.3f}s" for name, k in phases)
        accounted = sum(averages.get(k, 0.0) for _, k in phases)
        cycle = averages.get("cycle", 0.0)
        ceiling = self._workers / cycle if cycle else 0.0
        log.info("  每页耗时：%s（已计时合计 %.3fs）", parts, accounted)
        log.info("  整页占用 %.3fs = 已计时 %.3fs + 未计时 %.3fs | 线程上限 %.1f 页/s，"
                 "实际 %.1f 页/s（用掉 %.0f%%）",
                 cycle, accounted, max(0.0, cycle - accounted), ceiling, rate,
                 (rate / ceiling * 100.0) if ceiling else 0.0)
        log.info("  归类链接：每页原始链接 %.0f 条、唯一目标 %.0f 条（URL 规范化占 %.1fms）",
                 (counters.get("raw_links", 0) / done) if done else 0.0,
                 (counters.get("uniq_dst", 0) / done) if done else 0.0,
                 averages.get("cl_norm", 0.0) * 1000.0)
        if self._ta_ids:
            states = self.store.count_states(self._ta_ids)
            log.info("助教集合 %d 条：%s", len(self._ta_ids),
                     "  ".join(f"{k}={v}" for k, v in sorted(states.items())))

    def _stats_loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(config.PROGRESS_SECONDS)
            if not self._stop.is_set():
                self._log_progress()

    def run(self) -> None:
        if config.GIL_SWITCH_INTERVAL:
            sys.setswitchinterval(config.GIL_SWITCH_INTERVAL)
        run_id = self.store.start_run(
            config_hash=json.dumps({
                "norm": config.NORM_VERSION, "fetcher": config.FETCHER_VERSION,
                "workers": self._workers,
            }, sort_keys=True),
            seeds="\n".join(self._seed_urls),
        )
        recovered = self.store.recover()
        if recovered:
            log.info("断点恢复：%d 个 in_progress URL 归位为 pending", recovered)
        if self._requeue_seeds:
            canons = sorted({c for c in (urlnorm.normalize(u) for u in self._seed_urls)
                             if c and urlnorm.in_scope(urlnorm.host_of(c))})
            changed = self.store.requeue_canons(canons)
            log.info("种子补抓：%d 条尚未完成的 URL 已置回 pending", changed)
        self._load_state()
        self.seed(self._seed_urls, label="种子")
        # 助教集合里的 URL 可能不被任何页链到（孤岛页），必须自己直接入队，
        # 只给优先级是不够的 —— 后续覆盖率核对就靠这一步兜底。
        self.seed(sorted(self._ta), label="助教 URL")
        self._ta_ids = self.store.ids_for(sorted(self._ta))
        self.store.commit()

        threading.Thread(target=self._retry_loop, name="retry", daemon=True).start()
        threading.Thread(target=self._stats_loop, name="stats", daemon=True).start()

        try:
            with ThreadPoolExecutor(max_workers=self._workers, thread_name_prefix="crawl") as pool:
                futures = [pool.submit(self._worker, i) for i in range(self._workers)]
                for future in futures:
                    future.result()
        except KeyboardInterrupt:
            self.request_stop()
        finally:
            self.store.commit()
            self._log_progress(final=True)
            stats = self.store.stats()
            log.info("落库统计：%s", stats)
            self.store.finish_run(run_id, note=json.dumps(self.metrics.snapshot()["counters"]))
            self.store.close()
