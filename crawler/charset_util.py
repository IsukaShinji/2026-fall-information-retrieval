"""字符编码判定链：BOM -> HTTP 头 -> meta -> chardet -> 兜底。

禁止使用 requests 的 r.encoding / r.text：
实测 ruc.edu.cn 下 26 个页面中有 21 个响应头不带 charset，requests 会一律回退成
ISO-8859-1，而真实编码是 UTF-8（法学站则是 GB2312），直接用会把标题读成乱码。
"""
from __future__ import annotations

import re

_META_CHARSET = re.compile(
    rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_\-:.]+)""", re.I
)
_META_HTTP_EQUIV = re.compile(
    rb"""<meta[^>]+http-equiv\s*=\s*["']?content-type["']?[^>]*?"""
    rb"""content\s*=\s*["']?[^"'>]*charset=([A-Za-z0-9_\-:.]+)""",
    re.I,
)
_ALIASES = {
    "utf8": "utf-8",
    "utf-8": "utf-8",
    "utf-8-sig": "utf-8-sig",
    "gb2312": "gb18030",   # gb18030 是 gb2312/gbk 的超集，避免生僻字解码失败
    "gbk": "gb18030",
    "gb18030": "gb18030",
    "big5": "big5",
    "big5-hkscs": "big5hkscs",
    "latin1": "iso-8859-1",
    "iso8859-1": "iso-8859-1",
    "iso-8859-1": "iso-8859-1",
    "windows-1252": "cp1252",
    "ascii": "ascii",
    "us-ascii": "ascii",
}
_SUSPECT_LATIN = ("iso-8859-1", "cp1252", "latin1")

# 已经是"中文 / 东亚"编码，不必再怀疑（chardet 猜这些就认了）
_TRUSTED_CJK = {"utf-8", "utf-8-sig", "gb18030", "big5", "big5hkscs", "euc-jp",
                "shift_jis", "euc-kr", "utf-16"}
# 单字节码表把中文解成"排版符号"时的特征区间（macroman/johab 猜错就长这样）
_SYMBOL_RANGES = ((0x00A0, 0x00FF), (0x2000, 0x2BFF), (0x02B0, 0x02FF), (0xFB00, 0xFB4F))


def _is_symbol_char(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _SYMBOL_RANGES)


def _looks_garbled(text: str) -> bool:
    """整页解出来“只有排版符号、没有字母/汉字” —— 典型是用错了单字节码表。"""
    high = [ch for ch in text[:65536] if ord(ch) > 127]
    if len(high) < 3:
        return False
    symbols = sum(1 for ch in high if _is_symbol_char(ch))
    return symbols >= 0.6 * len(high)


def _han_count(text: str) -> int:
    return sum(1 for ch in text[:65536] if "\u4e00" <= ch <= "\u9fff")


def _looks_chinese(text: str, need: int = 3) -> bool:
    """按 gb18030 解出来是否像中文页：汉字够多，且在非 ASCII 字符里占比够高。"""
    sample = text[:65536]
    han = sum(1 for ch in sample if "\u4e00" <= ch <= "\u9fff")
    high = sum(1 for ch in sample if ord(ch) > 127)
    return han >= need and han >= 0.4 * max(1, high)


def _canon_name(name: str | None) -> str | None:
    if not name:
        return None
    key = name.strip().strip("\"'").lower()
    return _ALIASES.get(key) or key or None


def declared_charset(
    content: bytes, header_charset: str | None
) -> tuple[str | None, str | None]:
    """返回 (meta 声明的编码, HTTP 头声明的编码)，只解析不解码。"""
    head = content[:4096]
    meta = _META_CHARSET.search(head) or _META_HTTP_EQUIV.search(head)
    meta_name = _canon_name(meta.group(1).decode("ascii", "ignore")) if meta else None
    return meta_name, _canon_name(header_charset)


def _looks_like_utf8(content: bytes) -> bool:
    """含非 ASCII 字节且能按 UTF-8 解码 —— 才认为它其实真的是 UTF-8。"""
    sample = content[:65536]
    if not any(b >= 0x80 for b in sample):
        return False
    try:
        sample.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def detect_and_decode(content: bytes, header_charset: str | None = None) -> tuple[str, str]:
    """返回 (文本, 实际采用的编码名)。"""
    if content.startswith(b"\xef\xbb\xbf"):
        return content.decode("utf-8-sig", "replace"), "utf-8-sig"
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", "replace"), "utf-16"

    meta_name, header_name = declared_charset(content, header_charset)

    candidates: list[str] = []
    for name in (header_name, meta_name):
        if name and name not in candidates:
            candidates.append(name)

    # 拉丁系声明不可信：内容若真是 UTF-8，优先按 UTF-8 解，否则中文标题必然乱码
    if (
        candidates
        and any(c.startswith(_SUSPECT_LATIN) for c in candidates)
        and _looks_like_utf8(content)
    ):
        candidates.insert(0, "utf-8")

    for name in candidates:
        try:
            return content.decode(name), name
        except (UnicodeDecodeError, LookupError):
            continue

    try:
        import chardet  # 可选依赖

        guess = chardet.detect(content[:200000]).get("encoding")
        name = _canon_name(guess)
        if name:
            try:
                text = content.decode(name)
            except (UnicodeDecodeError, LookupError):
                text = None
            if text is not None:
                # chardet 猜单字节/异域码表时可能是中文页误判：解出来只有排版符号、
                # 没有汉字，而按 gb18030 能解且含汉字 —— 改按 gb18030（确定性规则，
                # 不是逐页主观判断；全站 60 万+ 个 URL 里只有极少数命中，见笔记 §28）
                if name not in _TRUSTED_CJK and _looks_garbled(text):
                    try:
                        gb = content.decode("gb18030")
                    except UnicodeDecodeError:
                        gb = None
                    if gb is not None and _looks_chinese(gb):
                        return gb, "gb18030"
                return text, name
    except ImportError:
        pass

    return content.decode("utf-8", "replace"), "utf-8(replace)"
