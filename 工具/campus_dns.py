#!/usr/bin/env python3
"""把指定主机强制解析到校园内网 IP —— 在 socket 层覆盖，不动 /etc/hosts、不动系统 DNS。

    import campus_dns          # 导入即生效（读 工具/campus_hosts.tsv）
    campus_dns.load_map()      # 换映射文件后重新加载

为什么需要它（2026-09-28 实测）：部分 `*.ruc.edu.cn` 站点的公网 CDN 会对非校内来源
直接返回「vpn提示」403（例 `news1.ruc.edu.cn`、`www1.ruc.edu.cn` 当时我们 0 页）；
只有从校园网访问其**内网地址**（校园 DNS 10.3.3.3 解析出的 `10.21.x.x`）才通。
本机 WSL 的解析器是 8.8.8.8/1.1.1.1，永远拿不到内网地址，所以在这里做覆盖。

只改**名字→地址**这一步：URL、Host 头、TLS SNI、重定向逻辑全部不变，
TLS 的证书报错仍由 `crawler.config.TLS_VERIFY_FALLBACK` 处理。
"""
from __future__ import annotations

import socket
from pathlib import Path

MAP_FILE = Path(__file__).resolve().parent / "campus_hosts.tsv"
_ORIG_GETADDRINFO = socket.getaddrinfo
_MAP: dict[str, str] = {}


def load_map(path: Path | str = MAP_FILE) -> dict[str, str]:
    """读取 `IP<TAB>主机名` 映射；# 开头为注释。返回生效的映射表。"""
    global _MAP, _installed
    m: dict[str, str] = {}
    p = Path(path)
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            ip, _, host = line.partition("\t")
            host = host.strip().lower()
            if ip.strip() and host:
                m[host] = ip.strip()
    _MAP = m
    if m and not _installed:
        socket.getaddrinfo = _patched
        _installed = True
    elif not m and _installed:
        socket.getaddrinfo = _ORIG_GETADDRINFO
        _installed = False
    return m


def _patched(host, port, family=0, type=0, proto=0, flags=0):
    ip = _MAP.get(str(host).lower())
    return _ORIG_GETADDRINFO(ip if ip else host, port, family, type, proto, flags)


_installed = False
MAPPED = load_map()

if __name__ == "__main__":
    print(f"映射文件：{MAP_FILE}")
    print(f"生效 {len(MAPPED)} 条：")
    for h, ip in sorted(MAPPED.items()):
        try:
            got = socket.getaddrinfo(h, 443, socket.AF_INET)[0][4][0]
        except Exception as exc:
            got = f"解析失败 {exc}"
        print(f"  {h:42s} -> {got}   (期望 {ip})")
