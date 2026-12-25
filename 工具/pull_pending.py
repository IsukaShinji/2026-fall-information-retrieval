#!/usr/bin/env python3
"""补抓尾巴专用驱动：绕开 frontier 的冷却/串行策略，直接拉 pending 队列。

    python3 工具/pull_pending.py [threads=8] [interval=0.15]

**不是另一个爬虫**：单页处理仍走 `Crawler._handle` —— URL 规范化、robots、content-type、
编码检测、内容 sha1 寻址（`html/<sha1[:2]>/<sha1>.html`）、`page/link/link_ext/host_state`
落库全部是原路径，所以产物与主爬虫完全同规格。换掉的只是调度器：

  * 无主机冷却（`HOST_COOLDOWN=1s`、`HOST_FAIL_LIMIT=999`）—— 尾巴队列按 articleID 升序，
    撞进停刊号段会连撞 550，原策略每 5 页就整台机器歇 300 秒（实测掉到 0.1 页/s）；
  * 固定间隔（默认 0.15s/请求）+ N 线程，不看"平均耗时×系数"那套自适应；
  * 每 URL 最多 3 次，失败即记 `failed`，不再挂回堆里。

为什么需要它：`jjll` 剩 7,002 条全是同一个主机的文章页，frontier 的礼貌策略成了纯瓶颈。
"""
from __future__ import annotations

import queue
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "工具"))

import campus_dns  # noqa: E402  把部分 *.ruc.edu.cn 强制解析到校园内网 IP（见 工具/campus_dns.py）

from crawler import config, fastdata, urlnorm  # noqa: E402

if os.environ.get("RUC_HTML_FAST"):        # 临时把 HTML 也写到快速盘（实测对照用；收尾要 merge 回来）
    _d = Path(os.environ["RUC_HTML_FAST"])
    _d.mkdir(parents=True, exist_ok=True)
    config.HTML_DIR = _d
    print(f"[campus] HTML_DIR 临时切到 {_d}", flush=True)

fastdata.switch_if_needed = lambda *a, **k: True   # 库已在快速盘：绝不能再去搬
config.HOST_COOLDOWN = 1.0
config.HOST_FAIL_LIMIT = 999

from crawler.crawler import Crawler, _junk_url   # noqa: E402
from crawler.frontier import Item            # noqa: E402
from crawler.store import Store              # noqa: E402


def state_of(store: Store, uid: int) -> tuple[str, int]:
    with store._lock:
        row = store._conn.execute("SELECT state, attempts FROM url WHERE id=?", (uid,)).fetchone()
    return (row[0], row[1] or 0) if row else ("?", 0)


def main() -> int:
    threads = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    interval = float(sys.argv[2]) if len(sys.argv) > 2 else 0.15
    # 可选第 3 参：只抓 note 等于该值的 pending（用来和另一个进程"分片"，避免同一 URL 两边抢）
    only_note = sys.argv[3] if len(sys.argv) > 3 else ""

    # 每页提交：主爬虫是"凑够 50 页或 10 秒"才 commit，一旦爬虫卡在等冷却，
    # 那个写事务就一直开着 → 别的进程（和它自己重启）全部 `database is locked`。
    # 提交粒度可用环境变量调：默认每页一次 COMMIT（最保守）。
    # 实测 32 线程 + 每页 COMMIT 时，吞吐被写锁串行化在 ~22 页/s；
    # 逐页提交只是"别攥着写锁"的保险，单写者场景下批量提交安全得多
    # （崩了最多丢一个批次的 in_progress，下次启动 recover 自动归位）。
    store = Store(autocommit_pages=int(os.environ.get("RUC_COMMIT_PAGES", "1")),
                  autocommit_seconds=float(os.environ.get("RUC_COMMIT_SECS", "0.5")))
    fixed = store.recover()
    if fixed:
        print(f"启动前把 {fixed} 条遗留 in_progress 归位为 pending", flush=True)
    if only_note:
        with store._lock:
            rows = list(store._conn.execute(
                "SELECT id, canon, host, depth, priority, attempts FROM url"
                " WHERE state='pending' AND note=? ORDER BY id ASC", (only_note,)))
    else:
        rows = store.load_pending()

    # 装载时先清掉已知无价值的 URL（静态资源 / SKIP_URL_PATTERNS）。
    # 主爬虫在 Crawler._load_state 里做这一步，pull_pending 不走 _load_state，
    # 少了它就会把 su.ruc.edu.cn 的 `?v=<毫秒>` 缓存串静态资源当正文页抓
    # ——2026-09-28 22:08 那次实测：几千条这种 URL 堵在队头，8 分钟里 0 页落地（§60）。
    junk_ids = [r["id"] for r in rows if _junk_url(r["canon"])]
    if junk_ids:
        for i in range(0, len(junk_ids), 5000):
            store.mark_skipped_many(junk_ids[i:i + 5000], "junk_url")
        store.commit()
        junk_set = set(junk_ids)
        rows = [r for r in rows if r["id"] not in junk_set]
    print(f"待补抓 {len(rows)} 条（另有 {len(junk_ids)} 条无价值 URL 直接判 junk_url），"
          f"threads={threads}，每请求间隔 {interval}s", flush=True)
    if not rows:
        store.close()
        return 0

    crawler = Crawler(seeds=(), ta_urls=(), workers=1, max_pages=0, store=store)
    q: queue.Queue = queue.Queue()
    for r in rows:
        q.put((r["id"], r["canon"], r["host"], r["depth"] or 0, r["attempts"] or 0))

    done = [0]
    failed = [0]
    counter_lock = threading.Lock()
    t0 = time.time()

    def worker() -> None:
        session = crawler._make_session()
        while True:
            try:
                uid, canon, host, depth, attempts = q.get_nowait()
            except queue.Empty:
                return
            for attempt in range(attempts, 3):
                try:
                    store.mark_in_progress(uid)
                    crawler._handle(session, host, Item(uid, canon, depth, attempt))
                except Exception as exc:                       # 库里被别的进程占锁等
                    print(f"!! {canon[:90]} 第{attempt + 1}次异常: {exc}", flush=True)
                    time.sleep(1.0)
                finally:
                    store.maybe_commit()    # 失败/异常路径也要按批量阈值落盘
                if state_of(store, uid)[0] == "done":
                    with counter_lock:
                        done[0] += 1
                        n = done[0] + failed[0]
                        if n % 200 == 0:
                            el = time.time() - t0
                            print(f"  {n}/{len(rows)}  {n / el:.1f} 页/s  "
                                  f"done={done[0]} failed={failed[0]}  已用 {el / 60:.1f} 分钟",
                                  flush=True)
                    break
                time.sleep(0.4)
            else:
                with counter_lock:
                    failed[0] += 1
            time.sleep(interval)

    pool = [threading.Thread(target=worker, daemon=True) for _ in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()

    leftover = store.recover()
    el = time.time() - t0
    print(f"完成：done={done[0]} failed={failed[0]} 归位 in_progress={leftover}  "
          f"用时 {el / 60:.1f} 分钟", flush=True)
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
