#!/usr/bin/env python3
"""本地重扫描已抓 HTML，产出 page_meta 表（只增不删，原始数据不动）。

    python3 工具/scan_pages.py [--workers 12] [--limit N] [--out /tmp/page_meta.tsv] [--import]

每个页面只读本地 `html/<sha1[:2]>/<sha1>.html`，单遍 HTMLParser 提取：
  title_html  <title> 原文        og_title    <meta property=og:title>
  h1 / h2     首个 h1 / h2 文本     text_chars  可见文本字符数
  cjk_chars   可见文本中汉字数       has_pwd     是否有 <input type=password>（登录页）
  has_login   是否出现"统一身份认证/请登录"等字样   n_links <a href> 个数
TSV 落到 /tmp（快盘），`--import` 时整批写进主库的新表 `page_meta`（不碰任何已有列）。
"""
from __future__ import annotations

import argparse
import multiprocessing as mp
import os
import re
import sqlite3
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

import io_util  # noqa: E402  （工具/io_util.py：读完即丢页缓存，免 sudo）
sys.path.insert(0, str(ROOT))
DB = ROOT / "crawler" / "data" / "crawl.sqlite"
CJK = re.compile(r"[\u4e00-\u9fff]")
LOGIN_KW = ("统一身份认证", "请登录", "用户登录", "微人大", "学号", "密码登录")


class Mini(HTMLParser):
    """只收我们需要的东西，单遍扫完（比 bs4 快一个量级）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.og = ""
        self.h1 = ""
        self.h2 = ""
        self.text = 0
        self.cjk = 0
        self.links = 0
        self.pwd = 0
        self.login_hit = 0
        self._cap: str | None = None
        self._buf: list[str] = []
        self._txt: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "title":
            self._cap = "title"
        elif tag == "h1" and not self.h1:
            self._cap = "h1"
        elif tag == "h2" and not self.h2:
            self._cap = "h2"
        elif tag == "a":
            self.links += 1
        elif tag == "input" and dict(attrs).get("type", "").lower() == "password":
            self.pwd += 1
        elif tag == "meta":
            d = {k.lower(): (v or "") for k, v in attrs}
            if d.get("property", "").lower() == "og:title" and not self.og:
                self.og = d.get("content", "")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag in ("title", "h1", "h2"):
            txt = re.sub(r"\s+", " ", "".join(self._buf)).strip()
            if txt:
                if tag == "title" and not self.title:
                    self.title = txt
                elif tag == "h1" and not self.h1:
                    self.h1 = txt
                elif tag == "h2" and not self.h2:
                    self.h2 = txt
            self._buf = []
            self._cap = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._cap:
            self._buf.append(data)
        self._txt.append(data)

    def finalize(self):
        """文本统计只做一遍（逐节点调正则会被 CSS 长文本拖慢一个量级）。"""
        body = "".join(self._txt)
        self.text = len(body.strip())
        self.cjk = len(CJK.findall(body))
        self.login_hit = int(any(k in body for k in LOGIN_KW))
        self._txt = []


def scan_one(args):
    url_id, path, charset = args
    try:
        raw = io_util.read_bytes(path)   # 读完立刻 fadvise 丢页缓存，防 9p 缓存堆爆内存
    except Exception:
        return None
    try:
        text = raw.decode(charset or "utf-8", "replace")
    except (LookupError, TypeError):
        text = raw.decode("utf-8", "replace")
    p = Mini()
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    p.finalize()
    clean = lambda s: re.sub(r"[\t\n\r]+", " ", (s or ""))[:200]
    return "\t".join([str(url_id), clean(p.title), clean(p.og), clean(p.h1), clean(p.h2),
                      str(p.text), str(p.cjk), str(p.pwd), str(p.login_hit), str(p.links)])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--missing", action="store_true",
                    help="只扫 page_meta 里还没有的页（增量补扫，用于补抓之后）")
    ap.add_argument("--out", default="/tmp/page_meta.tsv")
    ap.add_argument("--import", dest="do_import", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    q = ("SELECT u.id, p.content_path, p.charset FROM url u JOIN page p ON p.url_id=u.id"
         " WHERE u.state='done'")
    if args.missing:
        have = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                            " AND name='page_meta'").fetchone()
        if have:
            q += " AND u.id NOT IN (SELECT url_id FROM page_meta)"
        else:
            print("page_meta 表不存在，--missing 退化为全量扫描", flush=True)
    if args.limit:
        q += f" LIMIT {args.limit}"
    rows = list(conn.execute(q))
    print(f"待扫描 {len(rows)} 页，workers={args.workers}", flush=True)

    t0 = time.time()
    done = 0
    with open(args.out, "w", encoding="utf-8") as fh:
        with mp.Pool(args.workers) as pool:
            for line in pool.imap_unordered(scan_one, rows, chunksize=64):
                if line:
                    fh.write(line + "\n")
                done += 1
                if done % 20000 == 0:
                    el = time.time() - t0
                    print(f"  {done}/{len(rows)}  {done/el:.0f} 文件/s  已用 {el/60:.1f} 分钟"
                          f"  预计剩余 {(len(rows)-done)/(done/el)/60:.1f} 分钟", flush=True)
    el = time.time() - t0
    print(f"扫描完成：{done} 页 / {el/60:.1f} 分钟（{done/el:.0f} 文件/s）→ {args.out}", flush=True)

    if args.do_import:
        conn2 = sqlite3.connect(DB)
        conn2.execute("""CREATE TABLE IF NOT EXISTS page_meta(
            url_id INTEGER PRIMARY KEY, title_html TEXT, og_title TEXT, h1 TEXT, h2 TEXT,
            text_chars INTEGER, cjk_chars INTEGER, has_password INTEGER,
            has_login_kw INTEGER, n_links INTEGER, scanned_ts INTEGER)""")
        ts = int(time.time())
        buf = []
        with open(args.out, encoding="utf-8") as fh:
            for line in fh:
                f = line.rstrip("\n").split("\t")
                if len(f) != 10:
                    continue
                buf.append((int(f[0]), f[1], f[2], f[3], f[4], int(f[5]), int(f[6]),
                            int(f[7]), int(f[8]), int(f[9]), ts))
                if len(buf) >= 5000:
                    conn2.executemany("INSERT OR REPLACE INTO page_meta VALUES(?,?,?,?,?,?,?,?,?,?,?)", buf)
                    conn2.commit(); buf.clear()
        if buf:
            conn2.executemany("INSERT OR REPLACE INTO page_meta VALUES(?,?,?,?,?,?,?,?,?,?,?)", buf)
        conn2.commit()
        n = conn2.execute("SELECT COUNT(*) FROM page_meta").fetchone()[0]
        print(f"已导入 page_meta：{n} 行", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
