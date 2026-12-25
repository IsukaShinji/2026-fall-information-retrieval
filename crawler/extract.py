"""HTML 抽取：标题 + 链接（含锚文本）。"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from . import config

_WS = re.compile(r"\s+")
_JUNK = re.compile("[\ue000-\uf8ff\ufffd\U000f0000-\U0010fffd]")
_SKIP_SCHEMES = ("javascript:", "mailto:", "tel:", "data:", "about:", "file:")
_META_REFRESH = re.compile(r"""url\s*=\s*['"]?\s*([^'";\s]+)""", re.I)
_JS_REDIRECT = re.compile(
    r"""location\s*(?:\.\s*(?:href|replace|assign)\s*(?:=\s*|\()\s*|=\s*)['"]([^'"]+)['"]""",
    re.I,
)
_EMBEDDED_URL = re.compile(r"""https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+""")
_EMBEDDED_TRIM = ".,;:!?）)】」》>\"'"

try:  # lxml 更快；缺失时退回标准库解析器
    import lxml  # noqa: F401

    _PARSER = "lxml"
except ImportError:
    _PARSER = "html.parser"


def _clean(text: str | None, limit: int) -> str:
    # 图标字体的私用区字符（iconfont/FontAwesome）和替换符会污染标题与锚文本，先剔掉
    return _WS.sub(" ", _JUNK.sub("", text or "")).strip()[:limit]


def embedded_ruc_urls(text: str | None) -> list[str]:
    """从 title / 锚文本里抠出被"代理包裹"的真实 ruc.edu.cn URL。

    学校网站集群页会把校内站写成这种形式（2026-09-29 发现）：

        <a href="https://webvpn.ruc.edu.cn/http/7772647.../"
           title="http://cloudlab.ruc.edu.cn/" rel="nofollow">http://cloudlab.ruc.edu.cn/</a>

    真实域名只出现在 `title` 属性与锚文本里，`href` 指向 WebVPN 包装器。
    只读 href 会让这类站点**整站漏掉**（集群页 211 个域名里就漏了 3 个：cloudlab/guoyi/imr）。
    这里只认 ruc.edu.cn 域，避免把正文里随口提到的外链也当边。
    """
    found: list[str] = []
    for match in _EMBEDDED_URL.finditer(text or ""):
        url = match.group(0).rstrip(_EMBEDDED_TRIM)
        host = (urlparse(url).hostname or "").lower()
        if host == "ruc.edu.cn" or host.endswith(".ruc.edu.cn"):
            found.append(url)
    return found


def parse(html: str, page_url: str) -> tuple[str, str, list[tuple[str, str]], bool]:
    """解析一页。

    返回 (title, title_source, links, truncated)：
      links = [(绝对URL(未规范化), 锚文本)]，按出现顺序、未去重；
      truncated = 链接数是否超过 MAX_LINKS_PER_PAGE 被截断。
    """
    soup = BeautifulSoup(html, _PARSER)

    # 先把"跳转壳页"的目标抓出来：不少站点根目录只有一个 JS/meta 跳转，
    # 正文和后续链接全在目标页上。不记这条边，整棵子树就丢了。
    stub_targets: list[str] = []
    for script in soup.find_all("script"):
        for match in _JS_REDIRECT.finditer(script.string or script.get_text() or ""):
            stub_targets.append(match.group(1))
    for meta in soup.find_all("meta"):
        if "refresh" in (meta.get("http-equiv") or "").lower() and meta.get("content"):
            match = _META_REFRESH.search(meta["content"])
            if match:
                stub_targets.append(match.group(1))

    for tag in soup(["script", "style"]):
        tag.decompose()

    title, source = "", ""
    if soup.title is not None:
        title, source = _clean(soup.title.get_text(" ", strip=True), 300), "title"
    if not title:
        og = soup.find("meta", attrs={"property": "og:title"})
        if og is not None and og.get("content"):
            title, source = _clean(og["content"], 300), "og:title"
    if not title:
        h1 = soup.find("h1")
        if h1 is not None:
            title, source = _clean(h1.get_text(" ", strip=True), 300), "h1"

    base_tag = soup.find("base", href=True)
    base = urljoin(page_url, base_tag["href"]) if base_tag else page_url

    links: list[tuple[str, str]] = []
    truncated = False
    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not href or href.lower().startswith(_SKIP_SCHEMES):
            continue
        try:
            absolute = urljoin(base, href)
        except ValueError:
            continue
        anchor = _clean(a.get_text(" ", strip=True), 200)
        if not anchor:
            anchor = _clean(a.get("title"), 200)
        if not anchor:
            img = a.find("img", alt=True)
            if img is not None:
                anchor = _clean(img.get("alt"), 200)
        links.append((absolute, anchor))
        # href 被 WebVPN 之类包裹时，真实 URL 只在 title / 锚文本里（见 embedded_ruc_urls）
        wrapped = "%s %s" % (a.get("title") or "", anchor)
        for inner in dict.fromkeys(embedded_ruc_urls(wrapped)):  # title 与锚文本常重复同一 URL
            try:
                inner_abs = urljoin(base, inner)
            except ValueError:
                continue
            if inner_abs != absolute:
                links.append((inner_abs, anchor))
        if len(links) >= config.MAX_LINKS_PER_PAGE:
            truncated = True
            break

    for href in stub_targets:
        if len(links) >= config.MAX_LINKS_PER_PAGE:
            break
        href = href.strip()
        if not href or href.lower().startswith(_SKIP_SCHEMES):
            continue
        try:
            links.append((urljoin(base, href), ""))
        except ValueError:
            continue

    return title, source, links, truncated
