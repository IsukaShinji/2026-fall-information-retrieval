#!/usr/bin/env python3
"""文件读取 + 页缓存释放（免 sudo）。

为什么需要：本项目的 HTML 树在 `/mnt/e`（9p，跨文件系统挂载）上，一共 52 万份 / 21.5GB。
**读这些文件的字节会进 WSL 的页缓存**，而 WSL 页面缓存算在虚拟机内存里 —— 2026-10-04 两次
OOM（宿主机卡死）的真凶就是这个，跟 Python 里的数据结构无关。

`posix_fadvise(fd, 0, 0, POSIX_FADV_DONTNEED)` 告诉内核"这个文件我用完了，可以立刻丢弃"，
**不需要 root**（比 `drop_caches` 精准得多：只丢自己读过的，不砸别人）。

注意：WSL 的 9p 对 fadvise 的支持不完整，调用可能抛 OSError —— 一律静默忽略；
真正的防线是调用方的 `--min-mem-mb` 内存熔断（读 /proc/meminfo 的 MemAvailable）。
"""
from __future__ import annotations

import os

try:
    _DONTNEED = os.POSIX_FADV_DONTNEED
except AttributeError:          # 非 Linux / 老 Python
    _DONTNEED = None


def _advise(fd: int) -> None:
    if _DONTNEED is None:
        return
    try:
        os.posix_fadvise(fd, 0, 0, _DONTNEED)
    except (OSError, ValueError):
        pass                    # 9p 支持不完整，静默忽略


def read_bytes(path: str, *, fadvise: bool = True) -> bytes:
    """读整个文件；读完后按 fadvise 丢弃该文件的页缓存。"""
    fd = os.open(path, os.O_RDONLY)
    try:
        parts = []
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            parts.append(b)
        data = b"".join(parts)
        if fadvise:
            _advise(fd)
        return data
    finally:
        os.close(fd)


def read_text(path: str, encoding: str = "utf-8", errors: str = "replace",
              *, fadvise: bool = True) -> str:
    return read_bytes(path, fadvise=fadvise).decode(encoding, errors)


def mem_available_mb() -> int | None:
    """当前 MemAvailable（MB）；读不到返回 None。"""
    try:
        with open("/proc/meminfo", encoding="ascii", errors="replace") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None
