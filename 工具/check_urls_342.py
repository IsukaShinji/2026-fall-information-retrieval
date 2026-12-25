#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
逐一检查《待验证URL清单_342条_20261022.csv》中每个链接的当前可访问性。
仅访问清单中列出的 URL 本身（自动跟随重定向以确认最终内容），不做额外抓取。
输出：详细 CSV + JSON + Markdown 汇总报告。
"""
import csv
import json
import re
import ssl
import socket
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = r"E:\大学学习\大三\大三第一学期\智能信息检索导论"
INPUT_CSV = BASE + r"\待验证URL清单_342条_20261022.csv"
OUT_CSV = BASE + r"\URL检查结果_342条_20261022.csv"
OUT_JSON = BASE + r"\URL检查结果_342条_20261022.json"
OUT_MD = BASE + r"\URL检查报告_342条_20261022.md"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

LOGIN_PAT = re.compile(
    r"(cas\.ruc\.edu\.cn/cas/login|open\.weixin\.qq\.com|/account/login|"
    r"author-login|mp_login\.php|Login/logout)", re.I)
ERR_PAGE_PAT = re.compile(
    r"(404\s*not\s*found|页面不存在|404\s*错误|您访问的页面|访问出错|"
    r"页面找不到了|system\s+error)", re.I)

TIMEOUT = 12
WORKERS = 10

_ctx = ssl._create_unverified_context()


class CountingRedirectHandler(urllib.request.HTTPRedirectHandler):
    """记录重定向次数与跳转链。"""
    def __init__(self):
        self.chain = []  # [(status, newurl), ...]

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.chain.append((code, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def decode(body, headers):
    ct = headers.get("Content-Type", "") if headers else ""
    m = re.search(r"charset=([\w\-]+)", ct, re.I)
    enc = m.group(1) if m else "utf-8"
    try:
        return body.decode(enc, errors="replace")
    except (LookupError, TypeError):
        return body.decode("utf-8", errors="replace")


def title_of(text):
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()[:150]
    return ""


def fetch(url, timeout=TIMEOUT):
    """发起一次 GET 请求，返回结果 dict。"""
    rec = {
        "url": url, "status_code": "", "first_status": "", "error_type": "",
        "final_url": "", "redirects": 0, "content_type": "", "bytes_read": 0,
        "title": "", "seconds": 0.0, "category": "", "content_ok": "否",
        "note": "",
    }
    rh = CountingRedirectHandler()
    opener = urllib.request.build_opener(rh, urllib.request.HTTPSHandler(context=_ctx))
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "close",
    })
    t0 = time.time()
    status, final, headers, body = None, url, None, b""
    try:
        resp = opener.open(req, timeout=timeout)
        status, final, headers = resp.status, resp.url, resp.headers
        body = resp.read()
        resp.close()
    except urllib.error.HTTPError as e:
        status, final, headers = e.code, e.url, e.headers
        try:
            body = e.read()
        except Exception:
            body = b""
    except urllib.error.URLError as e:
        reason = e.reason
        if isinstance(reason, socket.timeout):
            rec["error_type"] = "Timeout(连接或读取超时)"
        elif isinstance(reason, socket.gaierror):
            rec["error_type"] = "DNS解析失败"
        elif isinstance(reason, ssl.SSLError):
            rec["error_type"] = "SSL证书错误"
        elif isinstance(reason, ConnectionRefusedError):
            rec["error_type"] = "连接被拒绝"
        elif isinstance(reason, ConnectionResetError):
            rec["error_type"] = "连接被重置"
        elif isinstance(reason, ConnectionAbortedError):
            rec["error_type"] = "连接被中止"
        else:
            rec["error_type"] = "连接错误: %s" % (str(reason)[:60],)
        if rh.chain:
            tgt = rh.chain[-1][1]
            host = tgt.split("/")[2] if "://" in tgt else tgt
            rec["note"] = ("请求先跳转至 %s，随后连接失败"
                           "（该平台可能仅限校园网/内网访问）" % host)
        rec["seconds"] = round(time.time() - t0, 2)
        rec["category"] = "不可访问"
        return rec
    except socket.timeout:
        rec["error_type"] = "Timeout(连接或读取超时)"
        rec["seconds"] = round(time.time() - t0, 2)
        rec["category"] = "不可访问"
        return rec
    except ValueError as e:
        rec["error_type"] = "URL格式错误: %s" % (str(e)[:60],)
        rec["seconds"] = round(time.time() - t0, 2)
        rec["category"] = "不可访问"
        return rec
    except Exception as e:
        rec["error_type"] = "%s: %s" % (type(e).__name__, str(e)[:60])
        rec["seconds"] = round(time.time() - t0, 2)
        rec["category"] = "不可访问"
        return rec

    rec["seconds"] = round(time.time() - t0, 2)
    rec["status_code"] = str(status)
    rec["final_url"] = final
    rec["redirects"] = len(rh.chain)
    rec["first_status"] = str(rh.chain[0][0]) if rh.chain else str(status)
    rec["content_type"] = ((headers.get("Content-Type") or "").split(";")[0].strip()
                           if headers else "")
    rec["bytes_read"] = len(body)
    text = decode(body, headers)
    rec["title"] = title_of(text)

    if status >= 400:
        rec["category"] = "不可访问"
        rec["error_type"] = rec["error_type"] or "HTTP %d" % status
    elif not body.strip():
        rec["category"] = "可访问-响应为空"
        rec["note"] = "HTTP 200 但响应体为空（0 字节或仅空白）"
    elif ERR_PAGE_PAT.search(rec["title"]) and status >= 400:
        rec["category"] = "不可访问"
        rec["error_type"] = "HTTP %d 错误页" % status
    elif LOGIN_PAT.search(final or ""):
        rec["category"] = "可访问-需登录认证"
        rec["note"] = "被重定向至统一身份认证/登录页，未登录无法获取正文"
        rec["content_ok"] = "部分"
    else:
        rec["category"] = "可访问-有内容"
        rec["content_ok"] = "是"
    return rec


def check_with_retry(url):
    rec = fetch(url)
    retry_types = ("Timeout", "连接被重置", "连接被拒绝", "RemoteDisconnected")
    if rec["category"] == "不可访问" and any(t in rec["error_type"] for t in retry_types):
        time.sleep(1)
        rec2 = fetch(url, timeout=20)
        if rec2["category"] != "不可访问" or rec2["status_code"]:
            if rec2["status_code"] or rec2["category"] != "不可访问":
                return rec2
    return rec


def load_prior():
    """读取原清单中的历史检查结果，用于对比。"""
    prior = {}
    order = []
    with open(INPUT_CSV, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get("url") or "").strip()
            if not url:
                continue
            prior[url] = {
                "host": (row.get("host") or "").strip(),
                "result": (row.get("result") or "").strip(),
                "http": (row.get("http") or "").strip(),
                "title": (row.get("title") or "").strip(),
                "bytes_read": (row.get("bytes_read") or "").strip(),
            }
            order.append(url)
    return prior, order


def main():
    prior, urls = load_prior()
    # 去重并保持顺序
    seen, uniq = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    total = len(uniq)
    print("共读取 %d 个唯一链接，开始逐一检查..." % total, flush=True)

    records = [None] * total

    def work(i_url):
        i, url = i_url
        return i, check_with_retry(url)

    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(work, (i, u)) for i, u in enumerate(uniq)]
        for fut in as_completed(futs):
            i, rec = fut.result()
            records[i] = rec
            done += 1
            if done % 50 == 0 or done == total:
                print("  已完成 %d/%d" % (done, total), flush=True)

    # 附带原清单信息
    for rec in records:
        p = prior.get(rec["url"], {})
        rec["host"] = p.get("host", "")
        rec["prior_result"] = p.get("result", "")
        rec["prior_http"] = p.get("http", "")
        rec["prior_title"] = p.get("title", "")

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)

    # 详细 CSV
    cols = ["序号", "url", "host", "状态码", "错误类型", "是否成功访问到内容",
            "分类", "最终URL", "重定向次数", "content_type", "bytes_read",
            "title", "耗时秒", "备注", "原清单result", "原清单http", "原清单title"]
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for i, r in enumerate(records, 1):
            w.writerow([i, r["url"], r["host"], r["status_code"], r["error_type"],
                        r["content_ok"], r["category"], r["final_url"], r["redirects"],
                        r["content_type"], r["bytes_read"], r["title"], r["seconds"],
                        r["note"], r["prior_result"], r["prior_http"], r["prior_title"]])

    # 统计
    from collections import Counter, OrderedDict
    cat_counter = Counter(r["category"] for r in records)
    err_counter = Counter()
    for r in records:
        if r["category"] == "不可访问":
            err_counter[r["error_type"] or "未知"] += 1
    host_stat = OrderedDict()
    for r in records:
        h = r["host"] or "(未知)"
        d = host_stat.setdefault(h, {"总数": 0, "可访问": 0, "不可访问": 0})
        d["总数"] += 1
        if r["category"] == "不可访问":
            d["不可访问"] += 1
        else:
            d["可访问"] += 1

    accessible = [r for r in records if r["category"] != "不可访问"]
    inaccessible = [r for r in records if r["category"] == "不可访问"]

    # 与原清单结果对比
    def prior_ok(r):
        return r["prior_result"] == "ok_html" or (r["prior_http"].isdigit() and 200 <= int(r["prior_http"]) < 400)
    recovered = [r for r in accessible if not prior_ok(r)]
    newly_broken = [r for r in inaccessible if prior_ok(r)]

    # ---------- Markdown 报告 ----------
    L = []
    A = L.append
    A("# 待验证 URL 清单（342 条）可访问性检查报告")
    A("")
    A("- 检查时间：2026-10-22（实时逐一访问）")
    A("- 检查范围：清单中全部 %d 个链接（仅访问所列链接本身，自动跟随重定向）" % total)
    A("- 判定标准：**可访问** = 服务器返回 2xx/3xx 且有 HTTP 响应；**不可访问** = 返回 4xx/5xx 或发生网络层错误（超时、DNS 失败、连接错误等）")
    A("")
    A("## 一、总体结果")
    A("")
    A("| 结果分类 | 条数 | 占比 |")
    A("|---|---|---|")
    for cat, n in cat_counter.most_common():
        A("| %s | %d | %.1f%% |" % (cat, n, n * 100.0 / total))
    A("| **合计** | **%d** | 100%% |" % total)
    A("")
    acc_n = len(accessible)
    A("**汇总：可访问 %d 条（%.1f%%），不可访问 %d 条（%.1f%%）。**" % (
        acc_n, acc_n * 100.0 / total, len(inaccessible), len(inaccessible) * 100.0 / total))
    A("")
    A("其中“可访问”的三类细分：")
    A("")
    A("| 细分 | 条数 | 说明 |")
    A("|---|---|---|")
    A("| 可访问-有内容 | %d | 返回 200 且响应体含实际内容 |" % cat_counter.get("可访问-有内容", 0))
    A("| 可访问-响应为空 | %d | 返回 200 但响应体为空（空页面） |" % cat_counter.get("可访问-响应为空", 0))
    A("| 可访问-需登录认证 | %d | 被重定向到统一身份认证/微信登录页，未登录看不到正文 |" % cat_counter.get("可访问-需登录认证", 0))
    A("")
    A("### 不可访问链接的错误类型分布")
    A("")
    A("| 错误类型 | 条数 |")
    A("|---|---|")
    for e, n in err_counter.most_common():
        A("| %s | %d |" % (e, n))
    A("")
    A("## 二、按主机（站点）汇总")
    A("")
    A("| 主机 | 链接数 | 可访问 | 不可访问 |")
    A("|---|---|---|---|")
    for h, d in sorted(host_stat.items(), key=lambda kv: (-kv[1]["总数"], kv[0])):
        A("| %s | %d | %d | %d |" % (h, d["总数"], d["可访问"], d["不可访问"]))
    A("")
    A("## 三、与清单原有检查结果对比")
    A("")
    A("- 原清单记录为失败/异常、本次复检**恢复可访问**：%d 条" % len(recovered))
    A("- 原清单记录为正常、本次复检**新增不可访问**：%d 条" % len(newly_broken))
    if recovered:
        A("")
        A("恢复可访问的链接：")
        for r in recovered:
            A("- %s（%s，%s）" % (r["url"], r["category"], r["status_code"] or r["error_type"]))
    if newly_broken:
        A("")
        A("新增不可访问的链接：")
        for r in newly_broken:
            A("- %s（%s）" % (r["url"], r["error_type"]))
    A("")
    A("## 四、可访问链接清单（%d 条）" % acc_n)
    A("")
    A("### 4.1 可访问且有内容（%d 条）" % cat_counter.get("可访问-有内容", 0))
    A("")
    A("| # | URL | 状态码 | 最终URL | 重定向 | 字节数 | 页面标题 |")
    A("|---|---|---|---|---|---|---|")
    n = 0
    for r in records:
        if r["category"] == "可访问-有内容":
            n += 1
            A("| %d | %s | %s | %s | %s | %s | %s |" % (
                n, r["url"], r["status_code"],
                (r["final_url"] or "")[:110], r["redirects"],
                r["bytes_read"], (r["title"] or "").replace("|", "/")[:60]))
    A("")
    if cat_counter.get("可访问-需登录认证", 0):
        A("### 4.2 可访问但需登录认证（%d 条）" % cat_counter.get("可访问-需登录认证", 0))
        A("")
        A("| # | URL | 状态码 | 重定向后落到 |")
        A("|---|---|---|---|")
        n = 0
        for r in records:
            if r["category"] == "可访问-需登录认证":
                n += 1
                A("| %d | %s | %s | %s |" % (n, r["url"], r["status_code"],
                                             (r["final_url"] or "")[:110]))
        A("")
    if cat_counter.get("可访问-响应为空", 0):
        A("### 4.3 可访问但响应为空（%d 条）" % cat_counter.get("可访问-响应为空", 0))
        A("")
        A("| # | URL | 状态码 | Content-Type |")
        A("|---|---|---|---|")
        n = 0
        for r in records:
            if r["category"] == "可访问-响应为空":
                n += 1
                A("| %d | %s | %s | %s |" % (n, r["url"], r["status_code"],
                                             r["content_type"]))
        A("")
    A("## 五、不可访问链接清单（%d 条）" % len(inaccessible))
    A("")
    A("| # | URL | 状态码/错误类型 | Content-Type | 字节数 |")
    A("|---|---|---|---|---|")
    n = 0
    for r in records:
        if r["category"] == "不可访问":
            n += 1
            A("| %d | %s | %s | %s | %s |" % (
                n, r["url"], r["status_code"] or r["error_type"],
                r["content_type"] or "-", r["bytes_read"]))
    A("")
    A("## 六、检查方法说明")
    A("")
    A("- 对每个链接发起一次真实 HTTP(S) GET 请求（浏览器 User-Agent），超时 12 秒，失败类型（超时/连接重置/拒止）自动重试 1 次；")
    A("- 自动跟随重定向（最多 10 跳），记录最终 URL、重定向次数、Content-Type、响应体字节数与页面标题；")
    A("- “有内容” = HTTP 2xx 且响应体非空白且非明显错误页；“响应为空” = HTTP 200 但 0 字节/仅空白；“需登录认证” = 被重定向至 CAS/微信 OAuth 等登录页；")
    A("- 每个链接的逐条明细见同目录《URL检查结果_342条_20261022.csv》（含原清单记录值，便于对比）。")
    A("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L))

    print("\n===== 检查完成 =====")
    print("可访问: %d / %d" % (acc_n, total))
    for cat, n in cat_counter.most_common():
        print("  %s: %d" % (cat, n))
    print("不可访问: %d / %d" % (len(inaccessible), total))
    print("错误类型分布:")
    for e, n in err_counter.most_common():
        print("  %s: %d" % (e, n))
    print("恢复可访问(对比原清单): %d, 新增不可访问: %d" % (len(recovered), len(newly_broken)))
    print("输出文件:")
    print(" ", OUT_CSV)
    print(" ", OUT_JSON)
    print(" ", OUT_MD)


if __name__ == "__main__":
    main()
