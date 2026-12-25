#!/usr/bin/env python3
"""从页面 HTML 的 **CMS 模板元素**里补标题，写进新表 `page_cms_title`（只增，不覆盖任何已有列）。

    python3 工具/fix_cms_titles.py [--workers 12] [--limit N] [--dry-run]

为什么需要（2026-09-28 晚场发现）：`news1/www1` 的文章页 `<title>` 是**空字符串**，
没有 `<meta og:title>`、没有 `<h1>`，锚文本也是空的（列表页的 `<a class="a"></a>` 只有 href，
标题在同一个 `.item` 里的 `<div class="h">`）。于是 `apply_page_meta.py` 的三级兜底
（og:title → h1 → 入链锚文本）全部落空 —— 全库 **106,076 条（16.2%）空标题**，其中
news1+www1 占 **92,108** 条。但标题其实**就在静态 HTML 里**：

    <div class="tit"><div class="t2"></div><div class="t"> 中国人民大学考点2023年…考试举行 </div>

抽样 40/40 都能取到。本脚本把这类标题抽出来存成独立表，由 `apply_page_meta.py`
作为兜底候选（插在 og:title/h1 之后、入链锚文本之前）使用，
**原始 `page.title` 一个字都不动**，来源与原文都可回溯。

只处理"原标题为空/空白"的页，所以不可能覆盖任何真实标题。
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import re
import sqlite3
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
DB = ROOT / "crawler" / "data" / "crawl.sqlite"
LOGDIR = ROOT / "crawler" / "data" / "logs"        # 日志落仓库，别放 /tmp（重启会清空）

import io_util  # noqa: E402  （工具/io_util.py：读完即丢页缓存，免 sudo）

# 顺序即优先级：越靠前越可信
PATTERNS: list[tuple[str, re.Pattern]] = [
    # 最可信：<div class="tit"> … <div class="t2"></div> <div class="t">标题</div>
    (r"html:div.tit>div.t", re.compile(
        r'<div[^>]*class="[^"]*\btit\b[^"]*"[^>]*>(.{0,4000}?)'
        r'<div[^>]*class="[^"]*\bt\b[^"]*"[^>]*>(.*?)</div>', re.S | re.I)),
    (r"html:div.t", re.compile(r'<div[^>]*class="[^"]*\bt\b[^"]*"[^>]*>(.*?)</div>', re.S | re.I)),
    (r"html:cms-title", re.compile(
        r'<[a-z]+[^>]*class="[^"]*(?:xw[_-]?title|article[_-]?title|news[_-]?title|biaoti|title)[^"]*"[^>]*>(.*?)</[a-z]+>',
        re.S | re.I)),
    (r"html:tit", re.compile(r'<div[^>]*class="[^"]*tit[^"]*"[^>]*>(.*?)</div>', re.S | re.I)),
    (r"html:h1", re.compile(r"<h1[^>]*>(.*?)</h1>", re.S | re.I)),
    (r"html:h2", re.compile(r"<h2[^>]*>(.*?)</h2>", re.S | re.I)),
    (r"html:og:title", re.compile(r'<meta[^>]+(?:property|name)="og:title"[^>]+content="([^"]*)"', re.I)),
    (r"html:og:title", re.compile(r'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="og:title"', re.I)),
]
TAG = re.compile(r"<[^>]+>")
BAD = re.compile(r"HTTP\s*404|无法找到页面|页面不存在|404\s*not\s*found|^[45]\d\d$|"
                 r"^\s*\d+\s*[>»>§\.\-–—]*\s*$|分享到|返回顶部|网站地图|Copyright", re.I)
NAVWORDS = {"首页", "更多", "查看更多", "详情", "正文", "导航", "菜单", "登录", "上一页", "下一页", "投稿邮箱", "友情链接", "联系我们"}


def extract(path: str) -> tuple[str, str] | None:
    try:
        t = io_util.read_text(path)          # 读完立刻 fadvise 丢页缓存，防 9p 缓存堆爆内存
    except Exception:
        return None
    for src, pat in PATTERNS:
        grp = 2 if src == "html:div.tit>div.t" else 1
        for m in pat.finditer(t):
            txt = re.sub(r"\s+", " ", TAG.sub("", m.group(grp))).strip()
            txt = txt.replace("&nbsp;", " ").replace("&amp;", "&").strip()
            if not (2 <= len(txt) <= 150):
                continue
            if txt in NAVWORDS or BAD.search(txt):
                continue
            if len(re.findall(r"[\u4e00-\u9fff]", txt)) < 2 and len(re.findall(r"[A-Za-z]", txt)) < 4:
                continue
            return txt, src
    return None


def _work(job):
    """worker：只做纯计算，结果**带着自己的 url_id** 回来。

    ⚠ 2026-10-04 事故：本脚本原先用 `pool.imap_unordered` 的结果、却按**提交顺序**去
    `todo[i-len(rows):i]` 取 url_id —— 而 imap_unordered 是**乱序**返回，导致标题挂到邻近页上
    （实测错配 26.7%~28.8%，污染 `page_alt.title_alt` 共 107,466 行）。
    修法**不是**换成保序的 `imap`（那会阻塞线程池），而是让 worker 把 url_id 一起带回来。
    """
    uid, path = job
    return uid, extract(path)


def _verify(conn, n: int, id_range=None) -> int:
    """抽样核对：page_cms_title 里的 (url_id, 标题) 是否真出自该页自己的 HTML。

    带 --id-range 时只在该区间内抽 —— 小范围修复后靠它验证"这一段是不是干净了"。
    """
    sql = ("SELECT c.url_id, c.title_cms, p.content_path FROM page_cms_title c"
           " JOIN page p ON p.url_id = c.url_id"
           " WHERE c.title_cms IS NOT NULL AND p.content_path IS NOT NULL")
    if id_range:
        sql += f" AND c.url_id >= {id_range[0]} AND c.url_id <= {id_range[1]}"
    sql += " ORDER BY random() LIMIT ?"
    rows = conn.execute(sql, (n,)).fetchall()
    ok = bad = none = 0
    ex = []
    for uid, stored, path in rows:
        got = extract(path)
        if got is None:
            none += 1
        elif got[0] == stored:
            ok += 1
        else:
            bad += 1
            if len(ex) < 5:
                ex.append((uid, stored[:44], got[0][:44]))
    print(f"[verify] 抽样 {len(rows)}：一致 {ok}　错配 {bad}（{bad / max(1, ok + bad):.1%}）"
          f"　重新抽不到 {none}")
    for uid, x, y in ex:
        print(f"    uid={uid}\n      库里={x!r}\n      重抽={y!r}")
    return 0 if bad == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--limit", type=int, default=0, help="0 = 全部")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh", action="store_true",
                    help="连已经抽过的也重抽（修历史错配必须加）")
    ap.add_argument("--verify", type=int, default=0,
                    help="只抽 N 条核对：库里的标题是否真出自该页，不写入")
    ap.add_argument("--id-range", nargs=2, type=int, metavar=("A", "B"), default=None,
                    help="只处理 url_id 在 [A,B] 内的页；分块执行的边界")
    ap.add_argument("--chunk", type=int, default=15000,
                    help="每块最多处理多少页，块间丢页缓存 + 查内存（默认 15000）")
    ap.add_argument("--min-mem-mb", type=int, default=2048,
                    help="MemAvailable 低于该值就熔断停下并打印断点（默认 2048）")
    a = ap.parse_args()

    conn = sqlite3.connect(DB, timeout=60)
    conn.execute("PRAGMA temp_store=FILE")
    conn.execute("PRAGMA cache_size=-16384")           # 16MB，别让 SQLite 也来抢内存

    if a.verify:
        rc = _verify(conn, a.verify, a.id_range)
        conn.close()
        return rc

    conn.execute("""CREATE TABLE IF NOT EXISTS page_cms_title(
        url_id INTEGER PRIMARY KEY, title_cms TEXT, src TEXT, ts INTEGER)""")

    sql = ("SELECT p.url_id, p.content_path FROM page p"
           " WHERE p.content_path IS NOT NULL AND COALESCE(TRIM(p.title),'')=''")
    if not a.refresh:
        sql += " AND p.url_id NOT IN (SELECT url_id FROM page_cms_title WHERE title_cms IS NOT NULL)"
    if a.id_range:
        sql += f" AND p.url_id >= {a.id_range[0]} AND p.url_id <= {a.id_range[1]}"
    sql += " ORDER BY p.url_id"          # page 的主键就是 url_id，排序不额外开销，断点才稳
    if a.limit:
        sql += f" LIMIT {a.limit}"

    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})").fetchone()[0]
    print(f"待处理（原标题为空）{'【全量重抽】' if a.refresh else ''}：{total} 页"
          f"；id_range={a.id_range}；chunk={a.chunk}", flush=True)
    if a.dry_run or not total:
        conn.close()
        return 0

    cur = conn.execute(sql)
    t0 = time.time()
    rows: list[tuple[int, str, str]] = []
    dels: list[int] = []
    hit = miss = done = 0
    mem_min = io_util.mem_available_mb()
    last_id = a.id_range[0] - 1 if a.id_range else -1
    drop_ok: bool | None = None

    with mp.Pool(a.workers) as pool:
        while True:
            avail = io_util.mem_available_mb()
            if avail is not None and avail < a.min_mem_mb:
                print(f"[熔断] MemAvailable={avail}MB < {a.min_mem_mb}MB —— 主动停。"
                      f"断点：--id-range {last_id + 1} {a.id_range[1] if a.id_range else '不限'}",
                      flush=True)
                break
            batch = cur.fetchmany(a.chunk)      # 内存里最多 chunk 行
            if not batch:
                break
            for uid, got in pool.imap_unordered(_work, batch, chunksize=64):
                done += 1
                if got is None:
                    miss += 1
                    dels.append(uid)            # 抽不到就删旧值，别留错的兜底标题
                else:
                    hit += 1
                    rows.append((uid, got[0], got[1]))
                if len(rows) + len(dels) >= 5000:
                    if rows:
                        conn.executemany(
                            "INSERT OR REPLACE INTO page_cms_title(url_id,title_cms,src,ts)"
                            " VALUES(?,?,?,?)", [(u, c, s, int(t0)) for u, c, s in rows])
                        rows = []
                    if dels:
                        conn.executemany("DELETE FROM page_cms_title WHERE url_id=?",
                                         [(u,) for u in dels])
                        dels = []
                    conn.commit()
            _av = io_util.mem_available_mb()
            if _av is not None:
                mem_min = _av if mem_min is None else min(mem_min, _av)
            last_id = batch[-1][0]
            el = time.time() - t0
            print(f"  块完成：已处理 {done}/{total}　命中 {hit} 未取到 {miss}　"
                  f"已用 {el / 60:.1f} 分钟　最后 id={last_id}", flush=True)

    if rows:
        conn.executemany("INSERT OR REPLACE INTO page_cms_title(url_id,title_cms,src,ts)"
                         " VALUES(?,?,?,?)", [(u, c, s, int(t0)) for u, c, s in rows])
    if dels:
        conn.executemany("DELETE FROM page_cms_title WHERE url_id=?", [(u,) for u in dels])
    conn.commit()
    tot = conn.execute("SELECT COUNT(*) FROM page_cms_title WHERE title_cms IS NOT NULL").fetchone()[0]
    print(f"完成：本次处理 {done} 页，取到标题 {hit}，未取到 {miss}，表内累计 {tot} 条，"
          f"用时 {(time.time() - t0) / 60:.1f} 分钟")
    print(f"断点提示：下次从这里续 —— --id-range {last_id + 1} "
          f"{a.id_range[1] if a.id_range else '不限'}")
    LOGDIR.mkdir(parents=True, exist_ok=True)       # 日志落仓库（/tmp 会被 WSL 重启清空）
    summary = {
        "started": int(t0), "finished": int(time.time()), "seconds": round(time.time() - t0, 1),
        "id_range": a.id_range, "chunk": a.chunk, "refresh": a.refresh,
        "processed": done, "hit": hit, "miss": miss, "table_total": tot,
        "resume_from": last_id + 1, "mem_min_available_mb": mem_min,
    }
    out = LOGDIR / f"fix_cms_titles.{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"日志摘要：{out}")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
