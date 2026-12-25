#!/usr/bin/env python3
"""用 page_meta 产出的字段做"标记 + 标题兜底 + 重导出"（只增不删，原始数据不动）。

    python3 工具/apply_page_meta.py [--no-export]

做四件事（每一步都不修改 `url`/`page`/`link` 里的任何已有列）：
  1. 打标记写入新表 `page_alt(url_id, title_alt, title_src, flag, note, ts)`
     flag ∈ soft404 / login / shell / ''（可多值用逗号连）
  2. 标题兜底：og:title → h1 → 入链锚文本（都对"站点名/导航词"做排除），仍不行就留空 = 沿用原标题
  3. 重导出（旧文件先备份成 *.bak-20260926）：
       pages.csv            全量 434,331 行（url,title，title 优先后为兜底标题）——**一行不删**
       pages_with_aliases.csv 追加重定向源
       pages_index.csv      **可检索语料**：按 content_sha1 去重 + 剔除 soft404/login/shell；
                            第 5 列 in_degree = 站内入度（link 表里不同 src 的个数，与 PageRank 无关）
  4. 写 crawler/data/quality_report.txt：三口径（抓取 URL / 唯一内容 / 可检索）+ 标记统计 + 兜底来源统计
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "crawler" / "data" / "crawl.sqlite"
OUT = ROOT / "crawler" / "data"
STAMP = "bak-20260928b"   # 每轮收尾换个日期，别覆盖上一轮的备份（b = 深度补抓后这一轮）

SOFT404 = re.compile(r"HTTP\s*404|无法找到页面|页面不存在|404\s*not\s*found|404\s*错误|"
                     r"页面没有找到|系统提示.*404", re.I)
BARE_ERR = re.compile(r"^\s*[45]\d\d\s*$")      # 标题直接就是 "404"/"405" 这类
PAGENUM = re.compile(r"^\s*\d+\s*[>»>§\.\-–—]*\s*$")   # "4 >"、"3 »" 这类分页序号
LOGIN_T = re.compile(r"登录|统一身份认证|sign\s*in|log\s*in", re.I)
GOOD_ANCHOR = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
ANCHOR_STOP = {"更多", "查看更多", "详情", "点击", "首页", "返回", "more", "next",
               "详情>>", ">>", "链接", "进入", "查看", "查看详情", "阅读全文", "here"}
# 兜底候选的黑名单：分享按钮 / 分页 / 导航拼接，这类文本当标题比站点名更差
SHARE_JUNK = re.compile(r"分享到|新浪微博|QQ空间|微信|上一页|下一页|返回顶部|打印|网站地图|"
                        r"内网|登陆|登录|首页|更多|点击|导航|菜单|English|Copyright|版权所有", re.I)
# 模板闸门：同一 host 上同一个兜底标题被选中超过这个次数，说明它是导航/模板文本
# 而不是这一页的标题（实测：期刊站锚文本 "可视化 0" 在 jjll 上重复 2340 次，
# 而 econ.ruc.edu.cn 真正有效的兜底标题最多只重复 15 次 —— 阈值 50 能把两者干净分开）。
ALT_HOST_MAX = 50


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-export", action="store_true")
    ap.add_argument("--db", default=str(DB),
                    help="主库路径（默认仓库主库；可指向 /tmp 的 ext4 副本，避开 9p 随机读）")
    ap.add_argument("--out", default=str(OUT),
                    help="导出目录（默认仓库 crawler/data；可先写 /tmp 再拷回，避开 9p 写抖动）")
    args = ap.parse_args()
    os.environ.setdefault("SQLITE_TMPDIR", "/tmp")   # 排序临时文件落 ext4，别落 9p
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(args.db, timeout=60)
    conn.row_factory = sqlite3.Row
    # 2026-10-04 OOM 复盘：分析脚本**不能**学抓取期那套（1GB mmap + 256MB cache + temp 全内存）。
    # 9p 上 mmap 几乎没收益，却把文件页算进 RSS；temp 全内存则会让 2,854 万行的 GROUP BY 撑爆内存。
    conn.execute("PRAGMA mmap_size=0")
    conn.execute("PRAGMA cache_size=-65536")        # 64MB
    conn.execute("PRAGMA temp_store=FILE")          # 临时表落 /tmp（ext4，快且不占内存）

    # 只取用得到的 5 列，且存成轻量 tuple：原先 71 万个 sqlite3.Row 对象是最大的一坨内存
    meta = {r[0]: r[1:] for r in conn.execute(
        "SELECT url_id, og_title, h1, cjk_chars, has_password, text_chars FROM page_meta")}
    print(f"page_meta {len(meta)} 行（轻量 tuple）", flush=True)

    # ---- CMS 模板标题（工具/fix_cms_titles.py 产出）
    # news1/www1 的文章页 <title> 是空的、没有 og:title、没有 h1、锚文本也空，
    # 标题只存在于 <div class="tit"><div class="t">标题</div></div> 这种 CMS 模板元素里。
    # 抽样 15/15 命中，故作为一级候选插在 og:title/h1 之后、入链锚文本之前。
    cms_title: dict[int, tuple[str, str]] = {}
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='page_cms_title'").fetchone():
        cms_title = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT url_id, title_cms, src FROM page_cms_title"
            " WHERE title_cms IS NOT NULL AND TRIM(title_cms)<>''")}
    if cms_title:
        print(f"page_cms_title {len(cms_title)} 行（页面内 CMS 模板元素，见 工具/fix_cms_titles.py）", flush=True)

    # ---- 每主机"主导标题"（= 站点名），用于识别 generic title
    # 原先把 71 万条标题塞进 defaultdict(Counter) 再取每 host 众数；改成 SQL 聚合，
    # 只回传"重复 ≥20 次且长度 ≤40"的候选（几百行），语义与原来完全等价。
    dominant: dict[str, str] = {}
    for h, t, c in conn.execute("""SELECT u.host AS h, p.title AS t, COUNT(*) AS c
                                   FROM url u JOIN page p ON p.url_id=u.id
                                   WHERE u.state='done' AND p.title IS NOT NULL AND p.title<>''
                                   GROUP BY u.host, p.title
                                   HAVING c>=20 AND LENGTH(p.title)<=40"""):
        if dominant.get(h, (None, -1))[1] < c:
            dominant[h] = (t, c)
    # 2026-10-04 BUG 修复：原来写的是 `{h: t for h, (_t, _c) in ...}` ——
    # 字典推导只绑定 h/(_t,_c)，`t` 用的是**循环结束后残留的最后一个标题**，
    # 结果 232 个 host 全指向同一个标题，generic_title 从 ~28 万掉到 12.5 万，
    # 大批"标题=站点名"的页不再走兜底。现在按 host 取自己的最大计数标题。
    dominant = {h: v[0] for h, v in dominant.items()}
    _n_unq = len(set(dominant.values()))
    print(f"每 host 主导标题 {len(dominant)} 个（不同标题 {_n_unq} 种）", flush=True)
    if len(dominant) >= 10 and _n_unq == 1:
        raise SystemExit("dominant 只解出 1 种标题 —— 变量泄漏回归，拒绝导出")

    # ---- 入链锚文本（每个页面留前 3 条候选：首选被黑名单挡掉时还有备选）
    best_anchor: dict[int, list[tuple[int, str]]] = {}
    # 2026-10-04：这里**必须** NOT INDEXED。link_dst 只含 dst，用它做 GROUP BY(dst,anchor)
    # 会退化成"扫索引 + 每条边回表一次" = 2,791 万次 4KB 随机读；9p 上每次都要过一遍
    # Windows 侧 NTFS/Defender，实测 15 分钟都没跑完，还把宿主机拖到卡死。
    # NOT INDEXED 强制整表顺序扫描（实测 77s）+ 临时 B 树排序（temp 落 ext4）。
    for r in conn.execute("""SELECT dst, anchor, SUM(n) AS tot FROM link NOT INDEXED
                             WHERE anchor<>'' GROUP BY dst, anchor"""):
        a = (r["anchor"] or "").strip()
        if not (2 <= len(a) <= 40) or a.lower() in ANCHOR_STOP or not GOOD_ANCHOR.search(a):
            continue
        tot = int(r["tot"])
        lst = best_anchor.get(r["dst"])
        if lst is None:
            best_anchor[r["dst"]] = [(tot, a)]
        elif len(lst) < 3:
            lst.append((tot, a)); lst.sort(reverse=True)
        elif tot > lst[-1][0]:
            lst[-1] = (tot, a); lst.sort(reverse=True)

    conn.execute("""CREATE TABLE IF NOT EXISTS page_alt(
        url_id INTEGER PRIMARY KEY, title_alt TEXT, title_src TEXT, flag TEXT, note TEXT, ts INTEGER)""")
    ts = int(time.time())

    stats = collections.Counter()

    def _iter_recs():
        """流式产出每条记录（不再攒 71 万条列表）。第一遍只数计数，第二遍边判边写。"""
        seen = 0
        for r in conn.execute("""SELECT u.id, u.canon, u.host, u.state, u.http_code, u.depth,
                                        p.title, p.content_sha1, p.content_bytes
                                 FROM url u LEFT JOIN page p ON p.url_id=u.id
                                 WHERE u.state='done'"""):
            seen += 1
            if seen % 200000 == 0:
                print(f"    …已扫 {seen} 行", flush=True)
            uid, host, title, canon = r["id"], r["host"], (r["title"] or "").strip(), r["canon"]
            m = meta.get(uid)
            flags = []
            if SOFT404.search(title) or BARE_ERR.match(title):
                flags.append("soft404")
            if m is not None:
                # 登录墙只在"正文也很短"时才算（笔记 §43）：清史所那种带口令框/检索框的
                # 长文档页曾被整页误杀 —— 5,818 条 login 里有 3,077 条正文超 1,000 汉字。
                if (m[2] or 0) < 400 and (m[3] or LOGIN_T.search(title)):
                    flags.append("login")
                if (m[4] or 0) < 300 or (m[2] or 0) < 60:
                    flags.append("shell")
            else:
                if r["content_bytes"] is not None and r["content_bytes"] < 2048:
                    flags.append("shell")
            generic = bool(host in dominant and title == dominant[host]) or not title
            if generic:
                flags.append("generic_title")

            soft = "soft404" in flags
            alt, src, cands = None, None, []
            # 软 404 不给兜底：它们已被 pages_index.csv 剔除，pages.csv 里保留原样标题
            # （"HTTP404 无法找到页面"）反而一眼可辨；用导航锚文本替换只会把 404 伪装成正常页。
            if (generic or soft or BARE_ERR.match(title) or not title) and not soft:
                cand = []
                if m is not None and (m[0] or "").strip():
                    cand.append(("og:title", m[0].strip()))
                if m is not None and (m[1] or "").strip():
                    cand.append(("h1", m[1].strip()))
                if uid in cms_title:
                    _ct, _cs = cms_title[uid]
                    cand.append((_cs, _ct))
                for _tot, _a in best_anchor.get(uid, ()):
                    cand.append(("anchor", _a))
                for name, txt in cand:
                    txt = re.sub(r"\s+", " ", txt).strip()
                    if not (3 <= len(txt) <= 120) or not GOOD_ANCHOR.search(txt):
                        continue
                    if txt == title or txt in dominant.values():
                        continue
                    if title and len(title) > len(txt) and txt in title:
                        continue      # 候选只是原标题的一段（"通知公告" vs "通知公告_人大公管"）：换掉只会丢信息
                    if SOFT404.search(txt) or BARE_ERR.match(txt) or PAGENUM.match(txt):
                        continue
                    if len(re.findall(r"[\u4e00-\u9fff]", txt)) < 2 and len(re.findall(r"[A-Za-z]", txt)) < 4:
                        continue      # 至少 2 个汉字 或 4 个字母，挡掉 "4 >"、"404" 这类
                    if SHARE_JUNK.search(txt):
                        continue
                    if len(txt.split()) >= 3:      # "登陆内网 首页 内网首页" 这类拼接
                        continue
                    cands.append((name, txt))
                if cands:
                    src, alt = cands[0]
            yield [uid, host, title, alt, src, flags, cands]

    # 模板闸门：同一 host 上同一个兜底标题被选中太多次 -> 换下一个候选，没有就退回原标题。
    # 第一遍：只统计计数（Counter 很小）；第二遍：重新流一遍，边判边写库。
    conc = collections.Counter((rec[1], rec[3]) for rec in _iter_recs() if rec[3])
    print(f"模板闸门计数 {len(conc)} 组（(host, 兜底标题)）", flush=True)
    gated = 0

    def _page_alt_rows():
        nonlocal gated
        for rec in _iter_recs():
            uid, host, title, alt, src, flags, cands = rec
            if alt and conc[(host, alt)] > ALT_HOST_MAX:
                alt = src = None
                for name, txt in cands:
                    if conc[(host, txt)] <= ALT_HOST_MAX:
                        alt, src = txt, name
                        break
                gated += 1
            if src:
                stats["fix_" + src] += 1
            stats["rows"] += 1
            for f in flags:
                stats["flag_" + f] += 1
            yield (uid, alt, src, ",".join(flags), "", ts)

    conn.executemany("INSERT OR REPLACE INTO page_alt VALUES(?,?,?,?,?,?)", _page_alt_rows())
    if gated:
        print(f"模板闸门拦下 {gated} 条（同 host 重复 >{ALT_HOST_MAX} 次的兜底标题）", flush=True)
        stats["gated"] = gated
    conn.commit()
    print("page_alt 已写入", stats["rows"], "行；兜底成功", sum(v for k, v in stats.items() if k.startswith("fix_")),
          "；标记", {k[5:]: v for k, v in stats.items() if k.startswith("flag_")}, flush=True)

    if args.no_export:
        return 0

    # ---- 备份旧交付物
    for name in ("pages.csv", "pages_with_aliases.csv"):
        p = out / name
        if p.exists() and not (out / f"{name}.{STAMP}").exists():
            shutil.copy2(p, out / f"{name}.{STAMP}")
    alt = {r[0]: r[1] for r in conn.execute("SELECT url_id, title_alt FROM page_alt WHERE title_alt IS NOT NULL")}
    rowsof = lambda q: conn.execute(q)
    n = 0
    with open(out / "pages.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh); w.writerow(["url", "title"])
        for r in rowsof("""SELECT u.id, u.canon, p.title FROM url u JOIN page p ON p.url_id=u.id
                           WHERE u.state='done' ORDER BY u.id"""):
            w.writerow([r["canon"], alt.get(r["id"]) or (r["title"] or "")]); n += 1
    print(f"pages.csv 已导出 {n} 行", flush=True)

    with open(out / "pages_with_aliases.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh); w.writerow(["url", "title"])
        seen = 0
        for r in rowsof("""SELECT u.id, u.canon, p.title FROM url u JOIN page p ON p.url_id=u.id
                           WHERE u.state='done' ORDER BY u.id"""):
            w.writerow([r["canon"], alt.get(r["id"]) or (r["title"] or "")]); seen += 1
        for r in rowsof("SELECT id, canon, redirect_to FROM url WHERE state='redirect'"):
            cur, hops, t = r["redirect_to"], 0, ""
            while cur is not None and hops < 10:
                nxt = conn.execute("SELECT state, redirect_to, id FROM url WHERE id=?", (cur,)).fetchone()
                if nxt is None:
                    break
                if nxt["state"] != "redirect":
                    pg = conn.execute("SELECT title FROM page WHERE url_id=?", (cur,)).fetchone()
                    t = (alt.get(cur) or (pg["title"] if pg else "") or "")
                    break
                cur, hops = nxt["redirect_to"], hops + 1
            w.writerow([r["canon"], t]); seen += 1
    print(f"pages_with_aliases.csv 已导出 {seen} 行", flush=True)

    # ---- 可检索语料：按 sha1 去重 + 剔噪，代表 URL 取"入度最高→URL 最短"
    # in_degree 从 link 表现算（link 的 PK 是 (src,dst)，行数即"不同 src 的个数"）。
    # 以前这里 JOIN pagerank 取 pr.indeg —— pagerank 表已按用户要求清空，JOIN 会静默退化成
    # 全 0，既让 in_degree 变成废列，又让"代表 URL 取入度最高者"退化成"取最短 URL"。
    # 现在不再依赖 pagerank：原始边在，入度就永远算得出来（笔记 §49）。
    indeg: dict[int, int] = {dst: n for dst, n in conn.execute("SELECT dst, COUNT(*) FROM link GROUP BY dst")}
    print(f"link 入度表 {len(indeg)} 个节点", flush=True)
    q = """SELECT u.id, u.canon, p.title, p.content_sha1 AS sha1, p.content_bytes AS bytes,
                  pa.title_alt AS alt, pa.flag AS flag
           FROM url u JOIN page p ON p.url_id=u.id
           LEFT JOIN page_alt pa ON pa.url_id=u.id WHERE u.state='done'"""
    # 2026-10-04：原来把 71 万条按 sha1 攒成 dict-of-list 再挑代表（约 300MB 峰值）。
    # 改成 `ORDER BY content_sha1` 流式：同一 sha1 必然相邻，逐组只保留 1 个最优代表，
    # 内存 O(1)。排序走 temp_store=FILE（落 /tmp，ext4），不进内存。
    q += " ORDER BY p.content_sha1"
    kept = n_groups = n_multi = members = 0
    best_key = best_row = None
    cur_sha = object()
    with open(out / "pages_index.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh); w.writerow(["url", "title", "content_sha1", "bytes", "in_degree"])
        for r in rowsof(q):
            sha1 = r["sha1"]
            if sha1 != cur_sha:
                if n_groups and members > 1:
                    n_multi += 1
                if best_row is not None:
                    w.writerow(best_row); kept += 1
                cur_sha, n_groups, members = sha1, n_groups + 1, 0
                best_key = best_row = None
            members += 1
            flag = r["flag"] or ""
            if "soft404" in flag or "login" in flag or "shell" in flag:
                continue
            key = (indeg.get(r["id"], 0), -len(r["canon"]))
            if best_key is None or key > best_key:
                best_key = key
                best_row = [r["canon"], r["alt"] or (r["title"] or ""), sha1, r["bytes"], key[0]]
        if n_groups and members > 1:
            n_multi += 1
        if best_row is not None:
            w.writerow(best_row); kept += 1
    print(f"pages_index.csv 已导出 {kept} 行（唯一内容 {n_groups} 组，其中 ≥2 URL 的 {n_multi} 组）", flush=True)

    # ---- 质量报告
    tot = stats["rows"]
    _cmsfix = sum(v for k, v in stats.items() if k.startswith("fix_html:"))
    uniq = conn.execute("SELECT COUNT(DISTINCT content_sha1) FROM page").fetchone()[0]
    rep = [
        "抓取产物质量报告 " + time.strftime("%F %T"),
        "=" * 60,
        f"口径一 · 抓取 URL 数        : {tot}",
        f"口径二 · 唯一内容数          : {uniq}",
        f"口径三 · 可检索文档数        : {kept}（= pages_index.csv 行数，已去重去噪）",
        "",
        "标记（不删行，只在 page_alt.flag 里标）:",
        f"  soft404 软 404（HTTP 200 但内容/标题是错误页）: {stats['flag_soft404']}",
        f"  login   登录墙/认证页                          : {stats['flag_login']}",
        f"  shell   JS 壳页/正文过短（<300 字符 或 <60 汉字）: {stats['flag_shell']}",
        f"  generic_title 标题=站点名或空（信息量≈0）      : {stats['flag_generic_title']}",
        "",
        "标题兜底（仅在标题 generic/空/软404 时启用，来源可追溯）:",
        f"  页面内 CMS 模板 {_cmsfix} 条（div.tit>div.t 等，见 fix_cms_titles.py）",
        f"  h1 {stats['fix_h1']} 条 / og:title {stats['fix_og:title']} 条 / 入链锚文本 {stats['fix_anchor']} 条",
        "  —— 未命中兜底的保持原样，不编造标题",
        "",
        "重复与去重:",
        f"  唯一内容 {n_groups} 组（其中 ≥2 个 URL 的重复组 {n_multi} 组），冗余 URL {tot - uniq} 条",
        "  pages_index.csv 每组只留 1 条代表 URL（入度最高者），内容文件本来就是一份",
        "",
        "原始数据: url/page/link/link_ext/host_state 全部未改动；原始 <title> 仍在 page.title；",
        "          兜底标题只写在 page_alt.title_alt。要回溯随时可查。",
    ]
    (out / "quality_report.txt").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print("quality_report.txt 已写出", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
