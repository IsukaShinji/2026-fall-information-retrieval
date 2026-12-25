#!/usr/bin/env python3
"""新鲜度探针：只读地判断"库外还有多少没抓的 URL"。

    python3 工具/freshness_probe.py [--top 30] [--extra URL]... [--delay 1.5] [--follow-robots]

做什么：
  1. 从库里挑出**出度最大**的 N 个页（枢纽页 = 新内容的第一现场），再加上 --extra 指定的 URL；
  2. **实抓**这些页（GET，单线程，带延迟，遵守 robots），用爬虫自己的
     `extract.parse` + `urlnorm.normalize` 抽链接 —— 与抓取期同一套规则，避免"假的缺口"；
  3. 把抽到的 canon 批量对 `url` 表做差集，分出三类：
        NEW         库里完全没有 → 真新内容
        KNOWN_UNDONE 库里已有但 state != done → 可以重试的存量
        known       已在库里且 done → 无变化
  4. 只写 /tmp（新 URL 清单 + JSON 摘要），**绝不写库**；终端只打印一张紧凑摘要。

为什么不直接用爬虫：`ensure_url` 是 ON CONFLICT DO NOTHING，已 done 的 URL 永不回队，
直接跑 `run_full_crawl.sh` 在 pending=0 时等于空转（笔记 §4.1 / §66）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import urllib.robotparser as robotparser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from crawler import charset_util, config, extract, urlnorm  # noqa: E402

DB = ROOT / "crawler" / "data" / "crawl.sqlite"


def pick_hubs(cur, top: int) -> list[str]:
    """出度最大的页。E: 盘（9p）偶发坏读，重试三次（笔记 §1）。"""
    sql = ("select u.canon, count(*) c from link l join url u on u.id=l.src"
           " where u.state='done' group by l.src order by c desc limit ?")
    last: Exception | None = None
    for attempt in range(3):
        try:
            return [r[0] for r in cur.execute(sql, (top,)).fetchall()]
        except sqlite3.DatabaseError as e:      # malformed / disk I/O error
            last = e
            print(f"  （读库失败，第 {attempt + 1} 次重试：{e}）")
            time.sleep(3)
    raise SystemExit(f"读库连续失败：{last}")


def robots_allows(host: str, url: str, cache: dict) -> bool:
    if host not in cache:
        rp = robotparser.RobotFileParser()
        try:
            r = requests.get(f"https://{host}/robots.txt", timeout=10,
                             headers={"User-Agent": config.USER_AGENT})
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        cache[host] = rp
    try:
        return cache[host].can_fetch(config.USER_AGENT, url)
    except Exception:
        return True


def fetch_links(sess: requests.Session, url: str) -> tuple[list[str], str]:
    r = sess.get(url, timeout=20, allow_redirects=True)
    ctype = (r.headers.get("content-type") or "").lower()
    if "html" not in ctype:
        return [], f"非 HTML（{ctype[:40]}）"
    text, charset = charset_util.detect_and_decode(r.content, r.encoding)
    title, _src, links, _trunc = extract.parse(text, r.url)
    out: list[str] = list(extract.embedded_ruc_urls(title))
    for href, anchor in links:
        out.append(href)
        out.extend(extract.embedded_ruc_urls(anchor))
    canons: list[str] = []
    for raw in out:
        canon = urlnorm.normalize(raw)
        if canon and urlnorm.in_scope(urlnorm.host_of(canon)):
            canons.append(canon)
    return canons, f"{r.status_code} {len(r.content)}B {charset}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=30, help="按出度取多少个枢纽页")
    ap.add_argument("--extra", action="append", default=[], help="额外指定要探的 URL（可重复）")
    ap.add_argument("--delay", type=float, default=1.5, help="每页之间的间隔秒")
    ap.add_argument("--no-robots", action="store_true", help="跳过 robots 检查（不建议）")
    ap.add_argument("--out", default="/tmp/freshness_new_urls.txt")
    ap.add_argument("--json", default="/tmp/freshness.json")
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cur = con.cursor()
    targets = pick_hubs(cur, args.top) + [u for u in args.extra]

    sess = requests.Session()
    sess.headers["User-Agent"] = config.USER_AGENT
    rcache: dict = {}
    all_new: list[tuple[str, str]] = []
    all_undone: list[tuple[str, str]] = []
    report = []

    for i, url in enumerate(targets, 1):
        host = urlnorm.host_of(url)
        if not args.no_robots and not robots_allows(host, url, rcache):
            print(f"[{i:3d}/{len(targets)}] 跳过（robots 禁抓） {url}")
            report.append({"url": url, "skipped": "robots"})
            continue
        try:
            canons, info = fetch_links(sess, url)
        except Exception as e:  # noqa: BLE001
            print(f"[{i:3d}/{len(targets)}] 失败 {url}  {type(e).__name__}: {str(e)[:60]}")
            report.append({"url": url, "error": f"{type(e).__name__}"})
            time.sleep(args.delay)
            continue

        uniq = sorted(set(canons))
        new, undone, done = [], [], 0
        for j in range(0, len(uniq), 400):
            chunk = uniq[j:j + 400]
            marks = "?" * (len(chunk) - 1)
            q = f"select canon,state from url where canon in ({'?,' * (len(chunk) - 1)}?)"
            found = {c: s for c, s in cur.execute(q, chunk)}
            for c in chunk:
                st = found.get(c)
                if st is None:
                    new.append(c)
                elif st != "done":
                    undone.append(c)
                else:
                    done += 1
        all_new += [(url, c) for c in new]
        all_undone += [(url, c) for c in undone]
        report.append({"url": url, "info": info, "links": len(uniq),
                       "new": len(new), "known_undone": len(undone), "known_done": done})
        flag = "★" if new else " "
        print(f"[{i:3d}/{len(targets)}]{flag} 链接{len(uniq):5d} 新{len(new):5d} "
              f"待重试{len(undone):4d} 已有{done:5d}  {url}")
        if new:
            for c in new[:3]:
                print(f"          NEW {c}")
        time.sleep(args.delay)

    Path(args.out).write_text("\n".join(c for _s, c in all_new), encoding="utf-8")
    Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("=" * 72)
    print(f"探了 {len(targets)} 页：新 URL {len(all_new)} 条（{len({c for _s, c in all_new})} 个唯一）"
          f"；库里已有但非 done {len(all_undone)} 条")
    print(f"清单：{args.out}　摘要：{args.json}")
    if all_new:
        hosts: dict[str, int] = {}
        for _s, c in all_new:
            hosts[urlnorm.host_of(c)] = hosts.get(urlnorm.host_of(c), 0) + 1
        top = sorted(hosts.items(), key=lambda kv: -kv[1])[:10]
        print("新 URL 最多的 host：" + " ".join(f"{h}({n})" for h, n in top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
