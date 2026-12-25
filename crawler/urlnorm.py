"""URL 规范化：确定性纯函数，同一输入永远得到同一输出。

它是「URL 身份」的唯一来源（见笔记 §17）：
  - 只做不改变资源语义的变换；
  - 故意不做查询参数排序/剔除（由 config 开关控制，默认关闭）；
  - NORM_VERSION 变化时必须对已存 canon 重新规范化并合并节点。
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

from . import config

NORM_VERSION = config.NORM_VERSION

_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
)
_PCT = re.compile(r"%([0-9A-Fa-f]{2})")
_MULTI_SLASH = re.compile(r"/{2,}")
_DEFAULT_PORTS = {"http": "80", "https": "443"}


def _norm_pct(text: str) -> str:
    """百分号编码规范化：十六进制统一大写；非保留字符解回原字符。"""

    def repl(match: re.Match) -> str:
        ch = chr(int(match.group(1), 16))
        if ch in _UNRESERVED:
            return ch
        return "%" + match.group(1).upper()

    return _PCT.sub(repl, text)


def normalize(url: str) -> str | None:
    """返回规范化的 http(s) URL；非 http(s) 或不可解析时返回 None。"""
    if not url:
        return None
    url = url.strip().translate({ord(c): None for c in "\t\n\r"})
    if not url:
        return None
    try:
        parts = urlsplit(url)
        port = parts.port  # 非法端口在这里抛 ValueError
    except ValueError:
        return None

    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        return None

    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return None
    netloc = host if port is None or str(port) == _DEFAULT_PORTS[scheme] else f"{host}:{port}"

    path = _norm_pct(parts.path or "/")
    path = _MULTI_SLASH.sub("/", path)
    if not path.startswith("/"):
        path = "/" + path

    query = _norm_pct(parts.query)
    if query:
        pairs = [p for p in query.split("&") if p]
        if config.DROP_QUERY_PARAMS:
            pairs = [
                p
                for p in pairs
                if p.split("=", 1)[0].lower() not in config.DROP_QUERY_PARAMS
            ]
        if config.SORT_QUERY_PARAMS:
            pairs.sort()
        query = "&".join(pairs)

    # 片段（#frag）不会发给服务器，直接丢弃
    return urlunsplit((scheme, netloc, path, query, ""))


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def in_scope(host: str, suffix: str = config.DOMAIN_SUFFIX) -> bool:
    """是否属于目标域（含其子域）。"""
    host = (host or "").lower().rstrip(".")
    return host == suffix or host.endswith("." + suffix)
