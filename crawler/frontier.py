"""URL frontier：优先级 + 每主机一条队列 + 主机可访问时间。

Mercator 的设计（Najork & Heydon 2001，Week3 课件 p.9-10）：
  front queues 管优先级、back queues 每主机一条、堆按"最早可再访问时间"取。
本实现的取舍：主机数 H 只有几十到几百，直接线性扫描选主机即可 —— 比堆更简单，
也不存在堆的延迟删除问题；每个主机的队列再分 3 个优先级。
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import NamedTuple

from . import config

class Item(NamedTuple):
    url_id: int
    canon: str
    depth: int
    attempts: int = 0


def _level_of(queues: list[deque]) -> int:
    """返回该主机当前可弹出的最高优先级；全空返回 -1。"""
    for level in (2, 1, 0):
        if queues[level]:
            return level
    return -1


class Frontier:
    def __init__(self, base_interval=None, interval_factor=None, max_interval=None,
                 fail_limit=None, cooldown=None, ramp_pages=None, ramp_max=None,
                 host_concurrency=None) -> None:
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._queues: dict[str, list[deque[Item]]] = {}
        self._host_next: dict[str, float] = {}
        self._host_min: dict[str, float] = {}
        self._host_avg: dict[str, float] = {}
        self._host_fail: dict[str, int] = {}
        self._host_done: dict[str, int] = {}
        self._host_inflight: dict[str, int] = {}
        self._size = 0
        self._active = 0
        self._external = 0
        self._stopped = False
        self._base = config.BASE_HOST_INTERVAL if base_interval is None else base_interval
        self._factor = config.INTERVAL_FACTOR if interval_factor is None else interval_factor
        self._max_interval = config.MAX_HOST_INTERVAL if max_interval is None else max_interval
        self._fail_limit = config.HOST_FAIL_LIMIT if fail_limit is None else fail_limit
        self._cooldown = config.HOST_COOLDOWN if cooldown is None else cooldown
        self._ramp_pages = config.HOST_RAMP_PAGES if ramp_pages is None else ramp_pages
        self._ramp_max = config.HOST_RAMP_MAX if ramp_max is None else ramp_max
        self._host_conc = (config.HOST_MAX_CONCURRENCY if host_concurrency is None
                           else host_concurrency)

    # ------------------------------------------------------------ 装载/停止
    def restore_host(self, host: str, next_allowed_at: float, avg_fetch_secs: float,
                     fail_streak: int, pages_done: int = 0) -> None:
        with self._lock:
            if next_allowed_at:
                self._host_next[host] = float(next_allowed_at)
            if avg_fetch_secs:
                self._host_avg[host] = float(avg_fetch_secs)
            if fail_streak:
                self._host_fail[host] = int(fail_streak)
            if pages_done:
                self._host_done[host] = int(pages_done)

    def _interval(self, host: str, avg: float) -> float:
        """该主机下次可访问的间隔（调用时必须已持锁）。

        基础间隔 / robots 下限 / 响应时间自适应之外，再对"已经抓了很多页的大站"
        缓慢上调，避免对大站连续几小时维持 10 QPS（笔记 §18 的约定）。
        """
        interval = max(self._base, self._host_min.get(host, 0.0), self._factor * avg)
        interval_override = config.HOST_INTERVAL_OVERRIDE.get(host)
        if interval_override is not None:
            # 显式覆盖用于本轮已确认的大站补抓：只保留 robots 下限和固定间隔，
            # 不再被历史平均耗时二次放大。并发仍受 HOST_CONCURRENCY_OVERRIDE 限制。
            return min(max(interval_override, self._host_min.get(host, 0.0)),
                       self._max_interval)
        ramp = 1.0 + min(self._host_done.get(host, 0) / self._ramp_pages, self._ramp_max)
        return min(interval * ramp, self._max_interval)

    def stop(self) -> None:
        with self._cv:
            self._stopped = True
            self._cv.notify_all()

    def set_external(self, count: int) -> None:
        """登记"不在 frontier 里但还会回来的"条目数（例如等退避的重试）。"""
        with self._cv:
            self._external = max(0, int(count))
            self._cv.notify_all()

    # ------------------------------------------------------------ 入队
    def add(self, host: str, item: Item, level: int = 0) -> None:
        with self._cv:
            queues = self._queues.get(host)
            if queues is None:
                queues = self._queues[host] = [deque(), deque(), deque()]
            queues[level].append(item)
            self._size += 1
            self._cv.notify()

    def set_min_interval(self, host: str, seconds: float) -> None:
        """robots.txt 声明的 Crawl-delay 作为该主机的间隔下限。"""
        with self._lock:
            self._host_min[host] = float(seconds)

    def cooldown(self, host: str, seconds: float) -> None:
        """收到 429/503 等信号时主动退避。"""
        with self._lock:
            self._host_next[host] = max(
                self._host_next.get(host, 0.0), time.time() + float(seconds)
            )

    # ------------------------------------------------------------ 出队
    def take(self) -> tuple[str, Item] | None:
        """取一个可访问主机的 URL；全部完成或已停止时返回 None。"""
        with self._cv:
            while True:
                if self._stopped:
                    return None
                now = time.time()
                best_host, best_key, wait_until = None, None, None
                for host, queues in self._queues.items():
                    level = _level_of(queues)
                    if level < 0:
                        continue
                    # 该主机已有请求在飞：本轮跳过。release() 一定会 notify_all 把我们
                    # 叫醒，所以这里不把它的 ready_at 算进 wait_until —— 否则会出现
                    # "预约时间已过、但上一个请求还没回来"的 5ms 忙等。
                    host_limit = config.HOST_CONCURRENCY_OVERRIDE.get(host, self._host_conc)
                    if self._host_inflight.get(host, 0) >= host_limit:
                        continue
                    ready_at = self._host_next.get(host, 0.0)
                    if ready_at > now:
                        wait_until = ready_at if wait_until is None else min(wait_until, ready_at)
                        continue
                    key = (-level, ready_at, host)
                    if best_key is None or key < best_key:
                        best_key, best_host = key, host
                if best_host is not None:
                    queues = self._queues[best_host]
                    level = _level_of(queues)
                    item = queues[level].popleft()
                    self._size -= 1
                    if _level_of(queues) < 0:
                        del self._queues[best_host]
                    self._active += 1
                    # 占坑：取出即预约下次可访问时间，并记一笔在飞请求。
                    # 只靠 release() 更新 _host_next 是不够的 —— 那样 N 个线程能在
                    # 一次 release 之前同时从同一主机取页（实测单主机 32 并发、
                    # 64 req/s，远超配置的 10 req/s）。
                    self._host_inflight[best_host] = self._host_inflight.get(best_host, 0) + 1
                    interval = self._interval(best_host, self._host_avg.get(best_host, 0.0))
                    self._host_next[best_host] = max(
                        now + interval, self._host_next.get(best_host, 0.0)
                    )
                    return best_host, item
                if self._size == 0 and self._active == 0 and self._external == 0:
                    return None
                timeout = 0.5 if wait_until is None else max(0.005, min(0.5, wait_until - now))
                self._cv.wait(timeout)

    def touch_host(self, host: str, fetch_seconds: float) -> None:
        """记录一次"顺带访问了该主机"（例如跨主机重定向），但不改变 active 计数。"""
        with self._lock:
            prev = self._host_avg.get(host)
            avg = float(fetch_seconds) if prev is None else 0.7 * prev + 0.3 * float(fetch_seconds)
            self._host_avg[host] = avg
            self._host_done[host] = self._host_done.get(host, 0) + 1
            interval = self._interval(host, avg)
            self._host_next[host] = max(time.time() + interval, self._host_next.get(host, 0.0))

    def release(self, host: str, fetch_seconds: float, ok: bool = True) -> None:
        """一次取用结束：更新该主机的下次可访问时间，并唤醒等待者。"""
        with self._cv:
            self._active = max(0, self._active - 1)
            now = time.time()
            remaining = self._host_inflight.get(host, 1) - 1
            if remaining > 0:
                self._host_inflight[host] = remaining
            else:
                self._host_inflight.pop(host, None)
            if ok:
                prev = self._host_avg.get(host)
                avg = float(fetch_seconds) if prev is None else 0.7 * prev + 0.3 * float(fetch_seconds)
                self._host_avg[host] = avg
                self._host_fail[host] = 0
                self._host_done[host] = self._host_done.get(host, 0) + 1
                interval = self._interval(host, avg)
                self._host_next[host] = max(now + interval, self._host_next.get(host, 0.0))
            else:
                streak = self._host_fail.get(host, 0) + 1
                self._host_fail[host] = streak
                if streak >= self._fail_limit:
                    self._host_next[host] = now + self._cooldown
                else:
                    self._host_next[host] = now + min(2.0 ** streak, self._max_interval)
            self._cv.notify_all()

    # ------------------------------------------------------------ 观测
    def snapshot(self) -> dict:
        with self._lock:
            levels = {0: 0, 1: 0, 2: 0}
            for queues in self._queues.values():
                for level in (0, 1, 2):
                    levels[level] += len(queues[level])
            return {
                "size": self._size,
                "active": self._active,
                "hosts_queued": len(self._queues),
                "hosts_seen": len(self._host_next),
                "levels": levels,
                "avg": dict(self._host_avg),
                "done": dict(self._host_done),
                "next": dict(self._host_next),
                "fail": dict(self._host_fail),
                "inflight": dict(self._host_inflight),
            }
