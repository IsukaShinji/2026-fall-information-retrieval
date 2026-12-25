#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
深度甄别 46 条“可访问-有内容”链接的真实内容性质（v2，带内容嗅探）。
区分：目标正文 / 登录认证页 / 列表搜索结果页 / 站点壳页栏目页 / 非正文文件 / 异常页。
"""
import hashlib
import html as htmllib
import json
import re
import ssl
import urllib.error
import urllib.request
from urllib.parse import unquote

BASE = r"E:\大学学习\大三\大三第一学期\智能信息检索导论"
JSON_IN = BASE + r"\URL检查结果_342条_20261022.json"
ANALYSIS_OUT = BASE + r"\工具\verify_46_analysis.json"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
_ctx = ssl._create_unverified_context()

STOPWORDS = {
    "http", "https", "ruc", "edu", "cn", "action", "index", "pagenum", "type",
    "keywordstr", "category", "onlinefile", "book", "res", "flag", "dbname",
    "sfield", "pager", "offset", "token", "hl", "en", "us", "com", "jsp",
    "html", "htm", "blk", "pdf", "viewer", "weixin", "gmail", "qq", "mp",
    "puzzle", "scene", "mystudy", "images", "ResearchUpdate", "szdw", "zgjs",
    "xsfz", "zt", "dekt", "xwzx", "dt", "cbw", "yjbg", "zxdt", "IMIsd",
    "Foreign", "related", "Rule", "Law", "held", "successfully",
}


def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "*/*", "Connection": "close"})
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=_ctx))
    try:
        r = opener.open(req, timeout=timeout)
        return r.status, r.url, r.headers, r.read()
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.url, e.headers, e.read()
        except Exception:
            return e.code, e.url, e.headers, b""
    except Exception as ex:
        return None, url, None, ("__ERR__" + repr(ex)).encode("utf-8", "replace")


def visible_text(body):
    t = body.decode("utf-8", errors="replace")
    t = re.sub(r"(?is)<script.*?</script>", " ", t)
    t = re.sub(r"(?is)<style.*?</style>", " ", t)
    t = re.sub(r"(?is)<!--.*?-->", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = htmllib.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def sniff(body):
    """识别响应体真实类型。"""
    if body[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG图片"
    if body[:3] == b"\xff\xd8\xff":
        return "JPEG图片"
    if body[:6] in (b"GIF87a", b"GIF89a"):
        return "GIF图片"
    if body[:5] == b"%PDF-":
        return "PDF文件"
    if body[:2] == b"PK":
        return "ZIP/Office文件"
    if body[:4] == b"RIFF":
        return "WEBP/音视频文件"
    if body[:2] == b"\x1f\x8b":
        return "gzip压缩数据"
    if body[:2] == b"BM":
        return "BMP图片"
    if body[:4] == b"\x00\x00\x01\x00":
        return "ICO图标"
    head = body[:2048].decode("utf-8", errors="replace").lstrip("\ufeff\x00 \t\r\n")
    if re.search(r"(?is)<!doctype\s+html|<html[\s>]|<\?xml|<svg[\s>]|<meta[\s>]"
                 r"|<title[\s>]|<div[\s>]|<script[\s>]|<body[\s>]|<a\s", head):
        return "HTML(Content-Type被标为octet-stream)"
    printable = sum(1 for c in head if c.isprintable() or c in "\u4e00-\u9fff")
    if head and printable / max(len(head), 1) > 0.9:
        return "纯文本"
    return "未知二进制"


def tokens_of(url):
    u = unquote(url)
    toks = set()
    for m in re.finditer(r"[A-Za-z][A-Za-z \-']{5,}", u):
        w = m.group(0).strip()
        if w.lower() not in STOPWORDS:
            toks.add(w)
    for m in re.finditer(r"[\u4e00-\u9fff]{4,}", u):
        toks.add(m.group(0))
    for m in re.finditer(r"\b\d{4,}\b", u):
        toks.add(m.group(0))
    out = []
    for t in toks:
        if re.fullmatch(r"[0-9a-fA-F\-]{16,}", t):
            continue
        if re.fullmatch(r"[A-Za-z0-9_\-]{40,}", t):
            continue
        out.append(t)
    return out[:6]


def norm(s):
    return re.sub(r"[\s\-_/:.]+", "", s).lower()


def analyze(rec):
    url = rec["url"]
    status, final, headers, body = fetch(url)
    a = {
        "url": url, "status": status, "final_url": final,
        "content_type": (headers.get("Content-Type", "") if headers else ""),
        "content_encoding": (headers.get("Content-Encoding", "") if headers else ""),
        "bytes": len(body) if not body.startswith(b"__ERR__") else 0,
        "md5": hashlib.md5(body).hexdigest()[:10] if body and not body.startswith(b"__ERR__") else "",
        "kind": "", "visible_len": 0, "title": "", "has_password": False,
        "link_count": 0, "list_markers": [], "tokens": [], "token_hits": [],
        "snippet": "", "auto_kind": "", "error": "",
    }
    if body.startswith(b"__ERR__"):
        a["error"] = body[7:].decode("utf-8", "replace")[:120]
        a["auto_kind"] = "抓取失败"
        return a
    kind = sniff(body)
    a["kind"] = kind
    if kind == "gzip压缩数据":
        import gzip
        try:
            body = gzip.decompress(body)
            kind = sniff(body)
            a["kind"] = kind + "(gzip解压后)"
        except Exception:
            pass
    if kind.startswith("HTML"):
        html_text = body.decode("utf-8", errors="replace")
        vis = visible_text(body)
        a["visible_len"] = len(vis)
        a["snippet"] = vis[:300]
        m = re.search(r"(?is)<title[^>]*>(.*?)</title>", html_text)
        a["title"] = re.sub(r"\s+", " ", m.group(1)).strip()[:80] if m else ""
        a["has_password"] = bool(re.search(
            r"(?is)<input[^>]+type=[\"']?password", html_text))
        a["link_count"] = len(re.findall(r"(?is)<a\s", html_text))
        for pat, name in [(r"下一页", "下一页"), (r"尾页", "尾页"),
                          (r"共\s*\d+\s*[页頁]", "共N页"),
                          (r"pager\.offset", "分页参数")]:
            if re.search(pat, html_text if name != "分页参数" else url):
                a["list_markers"].append(name)
        toks = tokens_of(url)
        a["tokens"] = toks
        nv = norm(vis)
        a["token_hits"] = [t for t in toks if norm(t) and norm(t) in nv]
        login_hit = (a["has_password"] or "cas/login" in (final or "")
                     or "open.weixin.qq.com" in (final or ""))
        list_hit = ("列表页面" in a["title"] or "simpsearch" in url
                    or bool(a["list_markers"]))
        err_hit = bool(re.search(r"404|页面不存在|系统错误|异常|出错", a["title"]))
        js_shell = bool(re.search(r"(?is)未允许\s*JavaScript|doesn'?t work properly", vis))
        if login_hit:
            a["auto_kind"] = "登录/认证页"
        elif list_hit:
            a["auto_kind"] = "列表/搜索结果页"
        elif err_hit:
            a["auto_kind"] = "异常/错误页"
        elif js_shell:
            a["auto_kind"] = "JS应用壳页(无有效正文)"
        elif a["visible_len"] < 400:
            a["auto_kind"] = "站点壳页/导航页"
        elif a["token_hits"]:
            a["auto_kind"] = "疑似目标正文(URL特征词命中页面)"
        elif a["link_count"] > 120:
            a["auto_kind"] = "站点栏目页/导航页"
        elif a["visible_len"] < 2000:
            a["auto_kind"] = "疑似壳页(文本少且无特征词)"
        else:
            a["auto_kind"] = "疑似目标正文(文本量大)"
    elif kind == "纯文本":
        vis = body.decode("utf-8", errors="replace")
        a["visible_len"] = len(vis)
        a["snippet"] = vis[:300]
        a["auto_kind"] = "纯文本内容"
    elif kind == "未知二进制":
        a["snippet"] = "文件头16字节: " + body[:16].hex()
        a["auto_kind"] = "未知二进制文件"
    else:
        a["auto_kind"] = "非正文文件(%s)" % kind
    return a


def main():
    with open(JSON_IN, encoding="utf-8") as f:
        records = json.load(f)
    targets = [r for r in records if r.get("category") == "可访问-有内容"]
    print("待甄别链接数: %d" % len(targets))
    results = []
    for i, rec in enumerate(targets, 1):
        a = analyze(rec)
        results.append(a)
        print("[%02d] %s" % (i, a["url"]))
        print("     状态=%s CT=%s 编码=%s 字节=%s md5=%s 类型=%s" % (
            a["status"], a["content_type"][:28], a["content_encoding"],
            a["bytes"], a["md5"], a["kind"]))
        print("     标题=%r 可见文本=%d字符 密码框=%s 链接数=%d 列表特征=%s" % (
            a["title"][:50], a["visible_len"], a["has_password"],
            a["link_count"], a["list_markers"]))
        print("     URL特征词=%s 命中=%s" % (a["tokens"], a["token_hits"]))
        print("     摘要=%s" % a["snippet"][:150])
        print("     >>> 初判: %s %s" % (a["auto_kind"], a["error"]))
    with open(ANALYSIS_OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    from collections import Counter
    c = Counter(a["md5"] for a in results if a["md5"])
    dup = {k: v for k, v in c.items() if v > 1}
    print("\n响应完全相同的分组:", dup)
    print("\n初判分布:")
    for k, n in Counter(a["auto_kind"] for a in results).most_common():
        print("  %s: %d" % (k, n))


if __name__ == "__main__":
    main()
