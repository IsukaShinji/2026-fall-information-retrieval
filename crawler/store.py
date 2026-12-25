"""存储层：单文件 SQLite（URL 身份 + 页面 + 边 + 主机状态）。

设计要点（笔记 §16/§17）：
- URL 身份 = canon（唯一索引）；整数 id 是图节点身份；边只引 id；
- 一页的 page 行 + 它的 link 行 + url.state 在同一个事务里提交 ->
  "要么全有要么全无"，断点恢复不会出现有页无边；
- 写操作由单一连接 + 一把可重入锁串行化，按批提交；
- 重抓幂等：写边前先 DELETE FROM link WHERE src=?。

为什么只用一个库文件：SQLite 在 WAL 模式下不保证跨 ATTACH 库的原子提交，
分库就换不到上面那条原子性；需要拆时再把 link 表导出到独立文件即可。
"""
from __future__ import annotations

import csv
import fcntl
import os
import sqlite3
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from . import config, urlnorm

SCHEMA = """
CREATE TABLE IF NOT EXISTS url (
    id            INTEGER PRIMARY KEY,
    canon         TEXT NOT NULL UNIQUE,
    raw_first     TEXT,
    host          TEXT NOT NULL,
    state         TEXT NOT NULL,
    priority      INTEGER NOT NULL DEFAULT 0,
    depth         INTEGER NOT NULL DEFAULT 0,
    attempts      INTEGER NOT NULL DEFAULT 0,
    first_seen_ts INTEGER,
    next_try_ts   REAL NOT NULL DEFAULT 0,
    http_code     INTEGER,
    redirect_to   INTEGER,
    ext_out       INTEGER NOT NULL DEFAULT 0,
    norm_version  INTEGER NOT NULL DEFAULT 1,
    note          TEXT
);
CREATE INDEX IF NOT EXISTS url_state ON url(state, priority DESC, depth ASC);
CREATE INDEX IF NOT EXISTS url_host  ON url(host, state);

CREATE TABLE IF NOT EXISTS page (
    url_id          INTEGER PRIMARY KEY,
    title           TEXT,
    title_source    TEXT,
    charset         TEXT,
    content_type    TEXT,
    content_sha1    TEXT,
    content_path    TEXT,
    content_bytes   INTEGER,
    fetch_seconds   REAL,
    fetched_ts      INTEGER,
    fetcher_version INTEGER,
    note            TEXT
);
CREATE INDEX IF NOT EXISTS page_sha1 ON page(content_sha1);

CREATE TABLE IF NOT EXISTS link (
    src    INTEGER NOT NULL,
    dst    INTEGER NOT NULL,
    n      INTEGER NOT NULL DEFAULT 1,
    anchor TEXT,
    PRIMARY KEY (src, dst)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS link_dst ON link(dst);

CREATE TABLE IF NOT EXISTS link_ext (
    src      INTEGER NOT NULL,
    dst_host TEXT NOT NULL,
    n        INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (src, dst_host)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS host_state (
    host           TEXT PRIMARY KEY,
    robots_text    TEXT,
    robots_ts      INTEGER,
    next_allowed_at REAL NOT NULL DEFAULT 0,
    fail_streak    INTEGER NOT NULL DEFAULT 0,
    avg_fetch_secs REAL NOT NULL DEFAULT 0,
    pages_done     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS run (
    run_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    started_ts  INTEGER,
    finished_ts INTEGER,
    config_hash TEXT,
    seeds       TEXT,
    note        TEXT
);

-- PageRank 结果（节点即 url 行；悬挂节点也有一行，outdeg=0）
CREATE TABLE IF NOT EXISTS pagerank (
    url_id INTEGER PRIMARY KEY,
    pr     REAL NOT NULL,
    indeg  INTEGER NOT NULL,
    outdeg INTEGER NOT NULL
);
"""

PENDING_STATES = ("pending",)


def acquire_writer_lock(db_path: Path):
    """单写者守卫：同一个库同时只允许一个爬虫进程写（笔记 §42）。

    2026-09-27 主库被写坏的直接诱因就是多个实例同时写同一个库、又各自走
    `fastdata` 的搬库逻辑互相踩。锁由内核在进程退出时自动释放，不留死锁；
    返回的句柄必须活到进程结束（调用方持有引用即可）。
    """
    lock_path = Path(str(db_path) + ".writer.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.seek(0)
        holder = (fh.read() or "").strip()
        fh.close()
        raise RuntimeError(
            f"另一个爬虫正在写 {db_path}（{lock_path.name} 被 pid={holder or '?'} 持有）。"
            "同一个库绝不并发两个写进程——先确认它退出了再启动（笔记 §42）。"
        )
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    return fh


class Store:
    """线程安全的 SQLite 封装；所有写操作串行化并批量提交。"""

    def __init__(self, db_path=None, autocommit_pages: int | None = None,
                 autocommit_seconds: float | None = None) -> None:
        path = Path(db_path or config.CRAWL_DB)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._conn = sqlite3.connect(
            str(path), timeout=30.0, check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        for pragma in (
            "journal_mode=WAL",
            "synchronous=NORMAL",
            "busy_timeout=30000",
            "temp_store=MEMORY",
            f"cache_size=-{config.DB_CACHE_KIB}",
            f"mmap_size={config.DB_MMAP_BYTES}",
            f"wal_autocheckpoint={config.DB_WAL_AUTOCHECKPOINT}",
        ):
            self._conn.execute("PRAGMA " + pragma)
        self._conn.executescript(SCHEMA)
        self._lock = threading.RLock()
        self._in_txn = False
        self._pages_since_commit = 0
        self._last_commit = time.time()
        self._id_cache: dict[str, int] = {}
        self._id_cache_limit = 2_000_000
        self._batch_pages = autocommit_pages or config.BATCH_PAGES
        self._batch_seconds = autocommit_seconds or config.BATCH_SECONDS
        self.new_urls = 0

    # ------------------------------------------------------------ 事务
    def _begin(self) -> None:
        if not self._in_txn:
            self._conn.execute("BEGIN IMMEDIATE")
            self._in_txn = True

    def maybe_commit(self) -> bool:
        with self._lock:
            if not self._in_txn:
                return False
            if (self._pages_since_commit < self._batch_pages
                    and time.time() - self._last_commit < self._batch_seconds):
                return False
            return self.commit()

    def commit(self) -> bool:
        with self._lock:
            if not self._in_txn:
                return False
            self._conn.execute("COMMIT")
            self._in_txn = False
            self._pages_since_commit = 0
            self._last_commit = time.time()
            return True

    def rollback(self) -> None:
        with self._lock:
            if self._in_txn:
                self._conn.execute("ROLLBACK")
                self._in_txn = False

    def close(self) -> None:
        with self._lock:
            try:
                self.commit()
            finally:
                self._conn.close()

    # ------------------------------------------------------------ 启动恢复
    def recover(self) -> int:
        """把上次崩溃遗留的 in_progress 归位为 pending。"""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE url SET state='pending' WHERE state='in_progress'"
            )
            return cur.rowcount or 0

    # ------------------------------------------------------------ URL 身份
    def ensure_url(self, canon: str, raw: str | None = None, host: str | None = None,
                   depth: int = 0, priority: int = 0, state: str = "pending"
                   ) -> tuple[int, bool]:
        """幂等注册一个 URL，返回 (url_id, created)。created=False 表示库里已有。"""
        cached = self._id_cache.get(canon)
        if cached is not None:
            return cached, False
        host = host or urlnorm.host_of(canon)
        with self._lock:
            self._begin()
            cur = self._conn.execute(
                "INSERT INTO url(canon, raw_first, host, state, priority, depth,"
                " first_seen_ts, norm_version)"
                " VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(canon) DO NOTHING",
                (canon, raw, host, state, priority, depth, int(time.time()),
                 config.NORM_VERSION),
            )
            row = self._conn.execute("SELECT id FROM url WHERE canon=?", (canon,)).fetchone()
            url_id = int(row["id"])
            created = bool(cur.rowcount)
            if created:
                self.new_urls += 1
            if len(self._id_cache) >= self._id_cache_limit:
                self._id_cache.clear()
            self._id_cache[canon] = url_id
            return url_id, created

    def ensure_urls(self, entries: list[tuple[str, str | None, int, int, str]]
                    ) -> list[tuple[int, bool]]:
        """批量版 `ensure_url`：语义完全相同，只把每 500 条合并成一次事务里的
        "一次 SELECT + 一次 executemany INSERT"。

        entries 的每项为 `(canon, raw, depth, priority, state)`，返回等长的
        `[(url_id, created), ...]`。

        为什么需要它（笔记 §25.4 的实测结论）：现场 72% 的每页耗时在 `classify`
        阶段，而该阶段此前对每个唯一目标各调一次 `ensure_url`；32 线程下每多执行
        一条 sqlite3 语句就多一次重抢 GIL 的机会，几十条语句能把一页拖到几百毫秒。
        合并后每页的语句数从几十条降到两三条。
        """
        out: list[tuple[int, bool]] = [(-1, False)] * len(entries)
        misses: list[int] = []
        for i, (canon, _raw, _depth, _priority, _state) in enumerate(entries):
            cached = self._id_cache.get(canon)
            if cached is not None:
                out[i] = (cached, False)
            else:
                misses.append(i)
        if not misses:
            return out
        ts = int(time.time())
        with self._lock:
            self._begin()
            for start in range(0, len(misses), 500):
                idx = misses[start:start + 500]
                chunk = [entries[i] for i in idx]
                canons = [e[0] for e in chunk]
                marks = ",".join("?" * len(canons))
                known = {r["canon"] for r in self._conn.execute(
                    f"SELECT canon FROM url WHERE canon IN ({marks})", canons)}
                fresh = [e for e in chunk if e[0] not in known]
                if fresh:
                    self._conn.executemany(
                        "INSERT INTO url(canon, raw_first, host, state, priority, depth,"
                        " first_seen_ts, norm_version)"
                        " VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(canon) DO NOTHING",
                        [(e[0], e[1], urlnorm.host_of(e[0]), e[4], e[3], e[2], ts,
                          config.NORM_VERSION) for e in fresh],
                    )
                    self.new_urls += len(fresh)
                ids = {r["canon"]: int(r["id"]) for r in self._conn.execute(
                    f"SELECT id, canon FROM url WHERE canon IN ({marks})", canons)}
                for i, entry in zip(idx, chunk):
                    if len(self._id_cache) >= self._id_cache_limit:
                        self._id_cache.clear()
                    url_id = ids[entry[0]]
                    self._id_cache[entry[0]] = url_id
                    out[i] = (url_id, entry[0] not in known)
            return out

    def mark_in_progress(self, url_id: int) -> None:
        with self._lock:
            self._begin()
            self._conn.execute("UPDATE url SET state='in_progress' WHERE id=?", (url_id,))

    def page_exists(self, url_id: int) -> bool:
        with self._lock:
            return self._conn.execute(
                "SELECT 1 FROM page WHERE url_id=?", (url_id,)
            ).fetchone() is not None

    def set_redirect(self, url_id: int, target_id: int, note: str = "redirect") -> None:
        with self._lock:
            self._begin()
            self._conn.execute(
                "UPDATE url SET state='redirect', redirect_to=?, note=? WHERE id=?",
                (target_id, note, url_id),
            )

    def mark_skipped(self, url_id: int, note: str) -> None:
        with self._lock:
            self._begin()
            self._conn.execute(
                "UPDATE url SET state='skipped', note=? WHERE id=?", (note, url_id)
            )

    def mark_skipped_many(self, url_ids, note: str) -> int:
        """批量置 skipped（装载时一次性清掉已知的无价值 URL，一条事务）。"""
        ids = list(url_ids)
        if not ids:
            return 0
        with self._lock:
            self._begin()
            self._conn.executemany(
                "UPDATE url SET state='skipped', note=? WHERE id=?", ((note, i) for i in ids)
            )
        return len(ids)

    def mark_failed(self, url_id: int, http_code: int | None, attempts: int,
                    next_try_ts: float = 0.0, note: str = "") -> None:
        with self._lock:
            self._begin()
            self._conn.execute(
                "UPDATE url SET state=?, http_code=?, attempts=?, next_try_ts=?, note=?"
                " WHERE id=?",
                ("pending" if next_try_ts else "failed", http_code, attempts,
                 next_try_ts, note or None, url_id),
            )

    def count_pending(self) -> int:
        with self._lock:
            return int(self._conn.execute(
                "SELECT COUNT(*) FROM url WHERE state='pending'"
            ).fetchone()[0])

    def ids_for(self, canons: list[str]) -> list[int]:
        """把一批 canon 换成 url_id（只用于助教集合这种小集合）。"""
        out: list[int] = []
        with self._lock:
            for i in range(0, len(canons), 500):
                chunk = canons[i:i + 500]
                marks = ",".join("?" * len(chunk))
                out.extend(int(r["id"]) for r in self._conn.execute(
                    f"SELECT id FROM url WHERE canon IN ({marks})", chunk))
        return out

    def count_states(self, url_ids: list[int]) -> dict[str, int]:
        """按状态统计一批 url_id（用于"助教集合完成度"进度播报）。"""
        out: Counter[str] = Counter()
        with self._lock:
            for i in range(0, len(url_ids), 500):
                chunk = url_ids[i:i + 500]
                marks = ",".join("?" * len(chunk))
                for row in self._conn.execute(
                        f"SELECT state, COUNT(*) AS n FROM url WHERE id IN ({marks})"
                        " GROUP BY state", chunk):
                    out[row["state"]] += int(row["n"])
        return dict(out)

    def load_pending(self) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(
                "SELECT id, canon, host, depth, priority, attempts FROM url"
                " WHERE state='pending' ORDER BY priority DESC, depth ASC, id ASC"
            ))

    def requeue(self, *, state: str | None = None, host: str | None = None,
                older_version: int | None = None) -> int:
        """局部重爬：把符合条件的 URL 置回 pending。"""
        where, params = [], []
        if state:
            where.append("state=?")
            params.append(state)
        if host:
            where.append("host=?")
            params.append(host)
        if older_version is not None:
            where.append("id IN (SELECT url_id FROM page WHERE fetcher_version < ?)")
            params.append(older_version)
        if not where:
            raise ValueError("requeue 需要至少一个条件")
        with self._lock:
            self._begin()
            cur = self._conn.execute(
                # redirect_to 必须一起清：把 state='redirect' 的行挂回 pending 后，
                # 若还留着 redirect_to，审计 B 段就会报“非 redirect 有 redirect_to”
                # （2026-10-04 实测 9 行，全是 *.vpn.ruc.edu.cn 的登录跳转壳）。
                "UPDATE url SET state='pending', next_try_ts=0, attempts=0, redirect_to=NULL"
                f" WHERE {' AND '.join(where)}",
                params,
            )
            return cur.rowcount or 0

    def requeue_canons(self, canons: list[str]) -> int:
        """把一批指定 URL 中尚未 done 的置回 pending（补抓助教清单用）。"""
        if not canons:
            return 0
        with self._lock:
            self._begin()
            self._conn.execute("CREATE TEMP TABLE IF NOT EXISTS _requeue_canons"
                               "(canon TEXT PRIMARY KEY)")
            self._conn.execute("DELETE FROM _requeue_canons")
            self._conn.executemany(
                "INSERT OR IGNORE INTO _requeue_canons(canon) VALUES(?)",
                ((c,) for c in canons),
            )
            cur = self._conn.execute(
                "UPDATE url SET state='pending', next_try_ts=0, attempts=0,"
                " redirect_to=NULL, priority=2, depth=0"
                " WHERE state!='done' AND canon IN (SELECT canon FROM _requeue_canons)"
            )
            self._conn.execute("DELETE FROM _requeue_canons")
            return cur.rowcount or 0

    # ------------------------------------------------------------ 主机状态
    def update_host(self, host: str, next_allowed_at: float, fail_streak: int,
                    avg_fetch_secs: float, pages_done_delta: int = 0) -> None:
        with self._lock:
            self._begin()
            self._conn.execute(
                "INSERT INTO host_state(host, next_allowed_at, fail_streak, avg_fetch_secs,"
                " pages_done) VALUES(?,?,?,?,?)"
                " ON CONFLICT(host) DO UPDATE SET"
                "   next_allowed_at=excluded.next_allowed_at,"
                "   fail_streak=excluded.fail_streak,"
                "   avg_fetch_secs=excluded.avg_fetch_secs,"
                "   pages_done=host_state.pages_done+excluded.pages_done",
                (host, next_allowed_at, fail_streak, avg_fetch_secs, pages_done_delta),
            )

    def update_hosts(self, rows: list[tuple[str, float, int, float, int]]) -> None:
        """批量版 `update_host`：一次 executemany 写完所有变更主机。

        进度日志本来会对全部主机逐条 UPDATE（300+ 条语句，每条都要抢一次全局写锁），
        32 线程下会把别的主机写入全卡住 —— 实测 `--max-pages=400` 因为这段停顿被推迟
        到第 1029 页才生效。批量后每个日志只剩 1 条语句。
        """
        if not rows:
            return
        with self._lock:
            self._begin()
            self._conn.executemany(
                "INSERT INTO host_state(host, next_allowed_at, fail_streak, avg_fetch_secs,"
                " pages_done) VALUES(?,?,?,?,?)"
                " ON CONFLICT(host) DO UPDATE SET"
                "   next_allowed_at=excluded.next_allowed_at,"
                "   fail_streak=excluded.fail_streak,"
                "   avg_fetch_secs=excluded.avg_fetch_secs,"
                "   pages_done=host_state.pages_done+excluded.pages_done",
                rows,
            )

    def load_host_state(self) -> dict[str, sqlite3.Row]:
        with self._lock:
            return {
                row["host"]: row
                for row in self._conn.execute(
                    "SELECT host, next_allowed_at, fail_streak, avg_fetch_secs, pages_done"
                    " FROM host_state"
                )
            }

    def save_robots(self, host: str, text: str, ts: int) -> None:
        with self._lock:
            self._begin()
            self._conn.execute(
                "INSERT INTO host_state(host, robots_text, robots_ts) VALUES(?,?,?)"
                " ON CONFLICT(host) DO UPDATE SET robots_text=excluded.robots_text,"
                " robots_ts=excluded.robots_ts",
                (host, text, ts),
            )

    def get_robots_text(self, host: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT robots_text FROM host_state WHERE host=?", (host,)
            ).fetchone()
        return row["robots_text"] if row else None

    # ------------------------------------------------------------ 写入一页
    def persist_page(self, *, url_id: int, title: str, title_source: str, charset: str,
                     content_type: str, content_sha1: str, content_path: str,
                     content_bytes: int, fetch_seconds: float, http_code: int,
                     ext_out: int, fetcher_version: int,
                     links: list[tuple[int, int, str]],
                     ext_links: list[tuple[str, int]], note: str | None = None) -> None:
        """一页的页面信息 + 出边 + 状态，同一事务提交。"""
        with self._lock:
            self._begin()
            self._conn.execute(
                "INSERT INTO page(url_id, title, title_source, charset, content_type,"
                " content_sha1, content_path, content_bytes, fetch_seconds, fetched_ts,"
                " fetcher_version, note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(url_id) DO UPDATE SET"
                "   title=excluded.title, title_source=excluded.title_source,"
                "   charset=excluded.charset, content_type=excluded.content_type,"
                "   content_sha1=excluded.content_sha1, content_path=excluded.content_path,"
                "   content_bytes=excluded.content_bytes,"
                "   fetch_seconds=excluded.fetch_seconds, fetched_ts=excluded.fetched_ts,"
                "   fetcher_version=excluded.fetcher_version, note=excluded.note",
                (url_id, title, title_source, charset, content_type, content_sha1,
                 content_path, content_bytes, fetch_seconds, int(time.time()),
                 fetcher_version, note),
            )
            # 重抓幂等：先清旧边再写新边
            self._conn.execute("DELETE FROM link WHERE src=?", (url_id,))
            if links:
                self._conn.executemany(
                    "INSERT OR REPLACE INTO link(src, dst, n, anchor) VALUES(?,?,?,?)",
                    [(url_id, dst, n, anchor) for dst, n, anchor in links],
                )
            self._conn.execute("DELETE FROM link_ext WHERE src=?", (url_id,))
            if ext_links:
                self._conn.executemany(
                    "INSERT OR REPLACE INTO link_ext(src, dst_host, n) VALUES(?,?,?)",
                    [(url_id, dst_host, n) for dst_host, n in ext_links],
                )
            self._conn.execute(
                "UPDATE url SET state='done', http_code=?, ext_out=?, attempts=attempts+1,"
                " redirect_to=NULL WHERE id=?",
                (http_code, ext_out, url_id),
            )
            self._pages_since_commit += 1
            self.maybe_commit()

    def start_run(self, config_hash: str, seeds: str, note: str = "") -> int:
        with self._lock:
            self._begin()
            cur = self._conn.execute(
                "INSERT INTO run(started_ts, config_hash, seeds, note) VALUES(?,?,?,?)",
                (int(time.time()), config_hash, seeds, note),
            )
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, note: str = "") -> None:
        with self._lock:
            self._begin()
            self._conn.execute(
                "UPDATE run SET finished_ts=?, note=? WHERE run_id=?",
                (int(time.time()), note, run_id),
            )

    # ------------------------------------------------------------ 统计与导出
    def stats(self) -> dict[str, int]:
        with self._lock:
            out = {row["state"]: row["n"] for row in self._conn.execute(
                "SELECT state, COUNT(*) AS n FROM url GROUP BY state"
            )}
            out["pages"] = self._conn.execute("SELECT COUNT(*) FROM page").fetchone()[0]
            out["links"] = self._conn.execute("SELECT COUNT(*) FROM link").fetchone()[0]
            out["link_ext"] = self._conn.execute("SELECT COUNT(*) FROM link_ext").fetchone()[0]
            out["empty_title"] = self._conn.execute(
                "SELECT COUNT(*) FROM page WHERE title IS NULL OR title=''"
            ).fetchone()[0]
            out["hosts"] = self._conn.execute(
                "SELECT COUNT(DISTINCT host) FROM url"
            ).fetchone()[0]
        return out

    def attachment_stats(self) -> dict[str, int]:
        """被跳过的非 HTML 附件按 MIME 类型统计（写报告用：多少附件没进语料）。"""
        with self._lock:
            rows = list(self._conn.execute(
                "SELECT note, COUNT(*) AS n FROM url"
                " WHERE state='skipped' AND note LIKE 'ctype:%' GROUP BY note"
            ))
        return {r["note"][len("ctype:"):]: int(r["n"]) for r in rows}

    def export_csv(self, path, with_aliases: bool = False) -> int:
        """导出交付物：url,title（UTF-8-BOM，Excel 友好；标题已折叠空白）。

        with_aliases=True 时，额外给每个重定向源 URL 也导一行（标题取它最终指到的
        那个页面），这样即使助教集合里写的是老 URL，字符串比对也能命中。
        跳转壳页（站点根目录只有一个 JS 跳转，自身没有标题）沿用它唯一那条
        出边指向页面的标题，避免交付物出现大片空标题。
        """
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            rows = list(self._conn.execute(
                "SELECT u.canon AS url, COALESCE(NULLIF(p.title,''),"
                "   (SELECT p2.title FROM link l JOIN url d ON d.id=l.dst"
                "    JOIN page p2 ON p2.url_id=d.id"
                "    WHERE l.src=u.id AND p2.title IS NOT NULL AND p2.title<>''"
                "      AND (SELECT COUNT(*) FROM link l2 WHERE l2.src=u.id)=1"
                "    LIMIT 1), '') AS title"
                " FROM url u JOIN page p ON p.url_id=u.id"
                " WHERE u.state='done' ORDER BY u.id"
            ))
            if with_aliases:
                for r in self._conn.execute(
                        "SELECT id, canon, redirect_to FROM url WHERE state='redirect'"):
                    cur, hops = r["redirect_to"], 0
                    while cur is not None and hops < 10:
                        nxt = self._conn.execute(
                            "SELECT state, redirect_to FROM url WHERE id=?", (cur,)).fetchone()
                        if nxt is None:
                            break
                        if nxt["state"] != "redirect":
                            page = self._conn.execute(
                                "SELECT title FROM page WHERE url_id=?", (cur,)).fetchone()
                            if page is not None:
                                rows.append({"url": r["canon"], "title": page["title"] or ""})
                            break
                        cur, hops = nxt["redirect_to"], hops + 1
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["url", "title"])
            for row in rows:
                writer.writerow([row["url"], row["title"]])
        return len(rows)

    def export_map(self, path) -> int:
        """导出「URL -> 本地 HTML 文件」对照表（找文件、按站点浏览时用）。"""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            rows = list(self._conn.execute(
                "SELECT u.canon AS url, COALESCE(p.title,'') AS title, p.content_path,"
                " p.content_bytes, p.charset, u.http_code"
                " FROM url u JOIN page p ON p.url_id=u.id ORDER BY u.id"
            ))
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["url", "title", "content_path", "bytes", "charset", "http_code"])
            for row in rows:
                writer.writerow([row["url"], row["title"], row["content_path"],
                                 row["content_bytes"], row["charset"], row["http_code"]])
        return len(rows)

    def coverage(self, ta_urls: list[str], out_path=None) -> tuple[int, int, list]:
        """与助教 URL 集合比对：同一套规范化函数处理后再查库。

        会顺着重定向链追（最多 10 跳），所以报告的 state 与 http_code 是
        **追完链之后最终那一跳**的结果 —— 用来区分"死链(404)"和"没抓到"。

        宽松匹配（第二列 match 记来源，与严格命中分开计数，不混淆口径）：
          strict 原样命中；scheme http/https 互换后命中；slash 末尾斜杠增删后命中。
        ruc 站内同一页常同时被写成 http:// 与 https://（实测随机 50 页里 43 页
        只有其中一种写法），助教集合里出现另一种写法不该算"没抓到"。
        """
        results, hit, relaxed = [], 0, 0

        def resolve(canon: str):
            """返回 (row, state)；state 是追完重定向链之后的最终状态。"""
            row = self._conn.execute(
                "SELECT id, state, redirect_to, http_code FROM url WHERE canon=?", (canon,)
            ).fetchone()
            state = row["state"] if row else "missing"
            hops = 0
            while row is not None and state == "redirect" and hops < 10:
                nxt = self._conn.execute(
                    "SELECT id, state, redirect_to, http_code FROM url WHERE id=?",
                    (row["redirect_to"],),
                ).fetchone()
                if nxt is None:
                    break
                row, state, hops = nxt, nxt["state"], hops + 1
            return row, state

        def variants(canon: str):
            parts = urlsplit(canon)
            other = "https" if parts.scheme == "http" else "http"
            yield "scheme", urlunsplit((other, parts.netloc, parts.path, parts.query, ""))
            if parts.path.endswith("/") and len(parts.path) > 1:
                yield "slash", urlunsplit((parts.scheme, parts.netloc, parts.path[:-1],
                                           parts.query, ""))
            else:
                yield "slash", urlunsplit((parts.scheme, parts.netloc, parts.path + "/",
                                           parts.query, ""))

        with self._lock:
            for raw in ta_urls:
                canon = urlnorm.normalize(raw)
                row, state, match = None, "missing", "missing"
                if canon:
                    row, state = resolve(canon)
                    if state == "done":
                        match = "strict"
                    else:
                        for why, alt in variants(canon):
                            if alt == canon:
                                continue
                            r2, s2 = resolve(alt)
                            if s2 == "done":
                                row, state, match = r2, s2, why
                                break
                        else:
                            if row is not None:
                                match = "strict"      # 我们有这条 URL，只是它是死链/待抓
                ok = state == "done"
                hit += int(ok and match == "strict")
                relaxed += int(ok and match != "strict")
                results.append({"ta_url": raw, "canon": canon or "", "state": state,
                                "http_code": (row["http_code"] if row and row["http_code"] else ""),
                                "match": match, "hit": "1" if ok else "0"})
        if out_path:
            out_path = Path(out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with open(out_path, "w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.DictWriter(
                    fh, fieldnames=["ta_url", "canon", "state", "http_code", "match", "hit"])
                writer.writeheader()
                writer.writerows(results)
        return hit + relaxed, len(ta_urls), results

    # ------------------------------------------------------------ PageRank
    @property
    def conn(self) -> sqlite3.Connection:
        """连接句柄（只读用途，例如 PageRank 装载图）；写操作仍请走本类的方法。"""
        return self._conn

    def save_pagerank(self, rows: list[tuple[int, float, int, int]]) -> None:
        with self._lock:
            self._begin()
            self._conn.execute("DELETE FROM pagerank")
            for i in range(0, len(rows), 20000):
                self._conn.executemany(
                    "INSERT INTO pagerank(url_id, pr, indeg, outdeg) VALUES(?,?,?,?)",
                    rows[i:i + 20000],
                )
            self.commit()

    def export_pagerank(self, path) -> int:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            cur = self._conn.execute(
                "SELECT u.canon, p.pr, p.indeg, p.outdeg FROM pagerank p"
                " JOIN url u ON u.id=p.url_id ORDER BY p.pr DESC, u.canon ASC")
            with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.writer(fh)
                writer.writerow(["url", "pagerank", "in_degree", "out_degree"])
                n = 0
                for canon, pr, indeg, outdeg in cur:
                    writer.writerow([canon, f"{pr:.6f}", indeg, outdeg])
                    n += 1
        return n

    def top_pagerank(self, limit: int = 20, only_pages: bool = True) -> list[sqlite3.Row]:
        query = ("SELECT u.canon, u.state, p.title, pr.pr, pr.indeg, pr.outdeg"
                 " FROM pagerank pr JOIN url u ON u.id=pr.url_id"
                 " LEFT JOIN page p ON p.url_id=pr.url_id")
        if only_pages:
            query += " WHERE u.state='done'"
        query += " ORDER BY pr.pr DESC, u.canon ASC LIMIT ?"
        with self._lock:
            return list(self._conn.execute(query, (limit,)))
