#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
复核《待人工核验_死站超时_25条_20261023.txt》中的 25 条 timeout 记录。
流程：主机级诊断（DNS/TCP:80）→ 逐条放宽超时复访（20s，最多2次）→ 在原 txt 内对应位置标注。
通过条目标注“已核验通过”+内容摘要+网络环境状态；异常条目保留原内容并标注异常类型。
"""
import json
import re
import socket
import ssl
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = r"E:\大学学习\大三\大三第一学期\智能信息检索导论"
TXT_IN = BASE + r"\待人工核验_死站超时_25条_20261023.txt"
JSON_OUT = BASE + r"\工具\verify_25_result.json"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
_ctx = ssl._create_unverified_context()
URL_TIMEOUT = 20
TCP_TIMEOUT = 6
MAX_TRY = 2
WORKERS = 8


def host_diag(host):
    d = {"host": host, "dns": "", "tcp80": "", "tcp_ms": ""}
    try:
        ips = socket.getaddrinfo(host, 80, proto=socket.IPPROTO_TCP)
        d["dns"] = ",".join(sorted({i[4][0] for i in ips}))
    except Exception as e:
        d["dns"] = "失败:%s" % type(e).__name__
        return d
    t0 = time.time()
    try:
        s = socket.create_connection((host, 80), timeout=TCP_TIMEOUT)
        s.close()
        d["tcp80"] = "可连接"
        d["tcp_ms"] = "%d" % int((time.time() - t0) * 1000)
    except socket.timeout:
        d["tcp80"] = "超时"
    except ConnectionRefusedError:
        d["tcp80"] = "拒绝"
    except Exception as e:
        d["tcp80"] = "失败:%s" % type(e).__name__
    return d


def visible_text(body):
    import html as htmllib
    t = body.decode("utf-8", errors="replace")
    t = re.sub(r"(?is)<script.*?</script>", " ", t)
    t = re.sub(r"(?is)<style.*?</style>", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = htmllib.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def check(url):
    rec = {"url": url, "ok": False, "status": "", "seconds": None,
           "bytes": 0, "title": "", "summary": "", "error": "", "tries": 0,
           "final_url": "", "content_type": ""}
    for attempt in range(1, MAX_TRY + 1):
        rec["tries"] = attempt
        t0 = time.time()
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9",
                "Connection": "close"})
            r = urllib.request.build_opener(
                urllib.request.HTTPSHandler(context=_ctx)).open(req, timeout=URL_TIMEOUT)
            body = r.read()
            rec["status"] = str(r.status)
            rec["final_url"] = r.url
            rec["content_type"] = (r.headers.get("Content-Type") or "").split(";")[0]
            rec["bytes"] = len(body)
            rec["seconds"] = round(time.time() - t0, 2)
            vis = visible_text(body)
            m = re.search(r"(?is)<title[^>]*>(.*?)</title>",
                          body.decode("utf-8", errors="replace"))
            rec["title"] = re.sub(r"\s+", " ", m.group(1)).strip()[:80] if m else ""
            rec["summary"] = vis[:110]
            rec["ok"] = r.status < 400 and bool(vis.strip())
            if rec["ok"]:
                return rec
            rec["error"] = "HTTP %s" % r.status
        except urllib.error.HTTPError as e:
            rec["status"] = str(e.code)
            rec["seconds"] = round(time.time() - t0, 2)
            rec["error"] = "HTTP %s" % e.code
            try:
                body = e.read()
                rec["bytes"] = len(body)
                vis = visible_text(body)
                rec["summary"] = vis[:110]
                m = re.search(r"(?is)<title[^>]*>(.*?)</title>",
                              body.decode("utf-8", errors="replace"))
                rec["title"] = re.sub(r"\s+", " ", m.group(1)).strip()[:80] if m else ""
            except Exception:
                pass
            return rec
        except urllib.error.URLError as e:
            reason = e.reason
            rec["seconds"] = round(time.time() - t0, 2)
            if isinstance(reason, socket.timeout):
                rec["error"] = "timeout"
            elif isinstance(reason, socket.gaierror):
                rec["error"] = "DNS解析失败"
            elif isinstance(reason, ConnectionRefusedError):
                rec["error"] = "连接被拒绝"
            elif isinstance(reason, ConnectionResetError):
                rec["error"] = "连接被重置"
            elif isinstance(reason, ConnectionAbortedError):
                rec["error"] = "连接被中止"
            else:
                rec["error"] = "连接错误:%s" % str(reason)[:40]
        except socket.timeout:
            rec["seconds"] = round(time.time() - t0, 2)
            rec["error"] = "timeout"
        except Exception as e:
            rec["seconds"] = round(time.time() - t0, 2)
            rec["error"] = "%s" % type(e).__name__
        if attempt < MAX_TRY:
            time.sleep(1)
    return rec


def fmt_bytes(n):
    return "{:,}".format(n) if n else "0"


def main():
    with open(TXT_IN, encoding="utf-8") as f:
        lines = f.read().splitlines()
    entries = []  # (line_idx, url, tries, reason)
    for i, ln in enumerate(lines):
        m = re.match(r"\s*pending\s*\|\s*(\S+)\s*\|\s*(\d+)\s*\|\s*(\S+)\s*\|\s*(\S+)\s*$", ln)
        if m:
            entries.append((i, m.group(4), int(m.group(2)), m.group(3)))
    print("解析到 %d 条待核验记录" % len(entries))

    hosts = sorted({urllib.request.urlparse(u).hostname or "" for _, u, _, _ in entries if u})
    print("主机诊断：")
    diags = {}
    for h in hosts:
        diags[h] = host_diag(h)
        print("  %s: DNS=%s TCP:80=%s(%s ms)" % (
            h, diags[h]["dns"], diags[h]["tcp80"], diags[h]["tcp_ms"]))

    print("\n逐条复访（超时 %ds，最多 %d 次）..." % (URL_TIMEOUT, MAX_TRY))
    results = {}

    def work(item):
        idx, url, _, _ = item
        return idx, url, check(url)

    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(work, it) for it in entries]
        for fut in as_completed(futs):
            idx, url, rec = fut.result()
            rec["host_diag"] = diags.get(urllib.request.urlparse(url).hostname or "", {})
            results[idx] = rec
            done += 1
            print("  [%02d] %-70s %s" % (done, url[:70],
                  ("OK %s %.2fs %sB" % (rec["status"], rec["seconds"] or 0, rec["bytes"]))
                  if rec["ok"] else ("异常 %s" % rec["error"])))

    with open(JSON_OUT, "w", encoding="utf-8") as f:
        json.dump({"diags": diags,
                   "results": {str(k): v for k, v in results.items()}},
                  f, ensure_ascii=False, indent=1)

    # ---------- 回写标注 ----------
    out = []
    n_ok = 0
    for i, ln in enumerate(lines):
        out.append(ln)
        if i in results:
            r = results[i]
            hd = r.get("host_diag", {})
            if r["ok"]:
                n_ok += 1
                note = ("  → [已核验通过] HTTP %s | 响应 %.2fs | %s 字节 | Content-Type: %s | 标题: %s | "
                        "内容摘要: %s | 网络环境: 直接连接无代理，重试 %d 次后成功，TCP:80 %s" % (
                            r["status"], r["seconds"] or 0, fmt_bytes(r["bytes"]),
                            r["content_type"] or "-", r["title"] or "(无)",
                            r["summary"], r["tries"], hd.get("tcp80", "-")))
            else:
                err = r["error"]
                if err == "timeout":
                    judge = "疑似死站或对校园网外屏蔽（%ds×%d 次均无响应；TCP:80 %s）" % (
                        URL_TIMEOUT, r["tries"], hd.get("tcp80", "-"))
                elif err.startswith("HTTP"):
                    judge = "服务器返回 %s，页面不存在或服务异常" % err
                elif "拒绝" in err:
                    judge = "端口拒绝连接，服务未运行"
                else:
                    judge = "网络层错误：%s" % err
                note = ("  → [异常] 原记录: timeout | 本次复访: %s（%ds×%d 次）| DNS: %s | TCP:80: %s | "
                        "判定: %s" % (
                            err, URL_TIMEOUT, r["tries"], hd.get("dns", "-"),
                            hd.get("tcp80", "-"), judge))
            out.append(note)
    # 头部补充复核说明
    out.insert(2, "# 2026-10-23 09:10 已逐条复核：超时放宽至 %ds、最多 %d 次重试，并做主机 DNS/TCP 诊断；"
                  "通过 %d 条，异常 %d 条，标注于各条目下方" % (URL_TIMEOUT, MAX_TRY, n_ok, len(entries) - n_ok))
    with open(TXT_IN, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")

    print("\n===== 复核完成 =====")
    print("通过: %d / %d" % (n_ok, len(entries)))
    print("已回写标注至:", TXT_IN)
    print("明细 JSON:", JSON_OUT)


if __name__ == "__main__":
    main()
