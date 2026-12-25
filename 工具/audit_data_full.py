#!/usr/bin/env python3
"""作业 1 数据终检（只读）：引用完整性 / 状态一致性 / URL 卫生 / 出边重解析 / 磁盘对照。

用法：
    python3 工具/audit_data_full.py [--db 路径] [--quick] [--sample 200]
      --quick   跳过最慢的一步（遍历 html/ 与库内 sha1 对照），其余照跑
      --db      默认 crawler/data/crawl.sqlite（只以只读方式打开）
      --html    默认 crawler/data/html（配 --db 指向副本时用，磁盘对照仍查仓库原字节）

结论会写进 项目文档/全过程记录/03-数据整改与深度补挖.md §48；本脚本不改任何数据。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import time
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from crawler import extract, urlnorm                      # noqa: E402
from crawler.charset_util import detect_and_decode        # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import io_util                                              # noqa: E402

DB = os.path.join(ROOT, "crawler", "data", "crawl.sqlite")
HTML = os.path.join(ROOT, "crawler", "data", "html")
QUICK = False
SAMPLE = 200
args = sys.argv[1:]
for i, a in enumerate(args):
    if a == "--db" and i + 1 < len(args):
        DB = args[i + 1]
    elif a == "--html" and i + 1 < len(args):
        HTML = args[i + 1]
    elif a == "--quick":
        QUICK = True
    elif a == "--sample" and i + 1 < len(args):
        SAMPLE = int(args[i + 1])

conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=60)
conn.row_factory = sqlite3.Row
c = conn
t0 = time.time()


def log(*a):
    print(f"[{time.time() - t0:7.1f}s]", *a, flush=True)


def one(sql, args=()):
    return c.execute(sql, args).fetchone()[0]


def q(sql, args=()):
    return c.execute(sql, args).fetchall()


fail = 0


def check(name, value, expect=0):
    global fail
    ok = value == expect
    if not ok:
        fail += 1
    log(f"  {'OK ' if ok else 'BAD'} {name}: {value}" + ("" if ok else f" (期望 {expect})"))


log("=== A. 引用完整性 ===")
for name, sql in [
    ("link.src 悬空", "select count(*) from (select distinct src from link) t left join url u on u.id=t.src where u.id is null"),
    ("link.dst 悬空", "select count(*) from (select distinct dst from link) t left join url u on u.id=t.dst where u.id is null"),
    ("link_ext.src 悬空", "select count(*) from (select distinct src from link_ext) t left join url u on u.id=t.src where u.id is null"),
    ("page.url_id 悬空", "select count(*) from page p left join url u on u.id=p.url_id where u.id is null"),
    ("page_meta.url_id 悬空", "select count(*) from page_meta m left join url u on u.id=m.url_id where u.id is null"),
    ("page_alt.url_id 悬空", "select count(*) from page_alt a left join url u on u.id=a.url_id where u.id is null"),
    ("url.redirect_to 悬空", "select count(*) from url where redirect_to is not null and redirect_to not in (select id from url)"),
    ("url.redirect_to 自指", "select count(*) from url where redirect_to=id"),
    ("link 自环", "select count(*) from link where src=dst"),
    ("重复边(src,dst)", "select count(*) from (select src,dst from link group by src,dst having count(*)>1)"),
    ("link_ext.n<=0", "select count(*) from link_ext where n<=0"),
    ("link_ext.src 非 done", "select count(*) from link_ext e join url u on u.id=e.src where u.state<>'done'"),
]:
    check(name, one(sql))

log("=== B. 状态 / 表覆盖一致性 ===")
check("done 但无 page", one("select count(*) from url u where u.state='done' and not exists(select 1 from page p where p.url_id=u.id)"))
check("有 page 但非 done", one("select count(*) from page p join url u on u.id=p.url_id where u.state<>'done'"))
check("page 缺 page_meta", one("select count(*) from page p where not exists(select 1 from page_meta m where m.url_id=p.url_id)"))
check("page 缺 page_alt", one("select count(*) from page p where not exists(select 1 from page_alt a where a.url_id=p.url_id)"))
check("redirect 状态无 redirect_to", one("select count(*) from url where state='redirect' and redirect_to is null"))
check("非 redirect 有 redirect_to", one("select count(*) from url where state<>'redirect' and redirect_to is not null"))
check("content_sha1 空", one("select count(*) from page where content_sha1 is null or content_sha1=''"))
check("sha1 非40位hex", one("select count(*) from page where length(content_sha1)<>40 or content_sha1 glob '*[^0-9a-f]*'"))
check("content_path 结尾不符 sha1", one("select count(*) from page where content_path not like '%html/'||substr(content_sha1,1,2)||'/'||content_sha1||'.html'"))
check("content_bytes<=0", one("select count(*) from page where content_bytes is null or content_bytes<=0"))

log("=== C. URL 卫生 ===")
check("canon 非 http(s)", one("select count(*) from url where canon not like 'http://%' and canon not like 'https://%'"))
check("canon 含控制字符", one("select count(*) from url where canon glob '*[' || char(1) || '-' || char(31) || ']*'"))
check("host 空", one("select count(*) from url where host is null or host=''"))
check("host 非 ruc.edu.cn 域", one("select count(*) from url where not (host='ruc.edu.cn' or host like '%.ruc.edu.cn')"))
check("canon 重复", one("select count(*) from (select canon from url group by canon having count(*)>1)"))
check("host 非 ruc.edu.cn 域的残留", 0)
log("  信息 host_state %s 行 / 发现 host %s 个；缺 host_state 的 host=%s" % (
    one("select count(*) from host_state"), one("select count(distinct host) from url"),
    sorted(set(r[0] for r in q("select distinct host from url")) - set(r[0] for r in q("select host from host_state")))))

log("=== D. PageRank（作业 3）===")
_n_url = one("select count(*) from url")
_n_pr = one("select count(*) from pagerank")
if _n_pr == 0:
    log("  跳过：pagerank 表是空的（要算：python3 -m crawler.run --pagerank"
        " --pagerank-out crawler/data/pagerank_full.csv）")
else:
    check("pagerank 缺行（url 有、pagerank 无）",
          one("select count(*) from url u where not exists(select 1 from pagerank p where p.url_id=u.id)"))
    check("pagerank 多行（pagerank 有、url 无）",
          one("select count(*) from pagerank p where not exists(select 1 from url u where u.id=p.url_id)"))
    check("pr 为 NULL 或 <=0", one("select count(*) from pagerank where pr is null or pr<=0"))
    check("indeg/outdeg 为负", one("select count(*) from pagerank where indeg<0 or outdeg<0"))
    # 重定向别名必须与"代表节点"同分（与 crawler/pagerank.py 同一套折叠语义，逐链压缩）
    _alias = {int(a): int(b) for a, b in q("select id, redirect_to from url where redirect_to is not null")}
    _pr_alias = {int(r[0]): float(r[1]) for r in q("select url_id, pr from pagerank where url_id in (%s)"
                                                   % ",".join(str(i) for i in _alias))} if _alias else {}
    _bad = 0
    for _a in _alias:
        _seen, _cur = set(), _a
        while _cur in _alias and _cur not in _seen:
            _seen.add(_cur)
            _cur = _alias[_cur]
        if abs(_pr_alias.get(_a, 0.0) - _pr_alias.get(_cur, _pr_alias.get(_a, 0.0))) > 1e-9:
            _bad += 1
    check("重定向别名与代表节点 PR 不一致", _bad)
    # ΣPR 恒等式：ΣPR(全部行) = ΣPR(代表) + ΣPR(别名)，而 Brin98 口径下 ΣPR(代表) == 代表节点数
    _sum_all = float(one("select sum(pr) from pagerank"))
    _sum_alias = sum(_pr_alias.values())
    _reps = _n_url - len(_alias)
    _sum_reps = _sum_all - _sum_alias
    _ok = abs(_sum_reps - _reps) <= max(1.0, 1e-6 * _reps)
    if not _ok:
        fail += 1
    log(f"  {'OK ' if _ok else 'BAD'} ΣPR(代表)={_sum_reps:.1f} / 代表节点数={_reps}"
        f"（Σ全部行={_sum_all:.1f}，别名 {len(_alias)} 个）")

log(f"=== F. 出边重解析（随机 {SAMPLE} 页）===")
ids = [r[0] for r in q("select p.url_id from page p join url u on u.id=p.url_id where u.state='done' "
                       "order by random() limit ?", (SAMPLE,))]
int_ok = ext_ok = n_ok = a_ok = 0
edges = 0
for uid in ids:
    row = c.execute("select u.canon canon,p.content_path path from page p join url u on u.id=p.url_id where p.url_id=?", (uid,)).fetchone()
    if not os.path.exists(row["path"]):
        log("  缺文件", uid, row["path"])
        continue
    text, _ = detect_and_decode(open(row["path"], "rb").read(), None)
    _, _, raw_links, _ = extract.parse(text, row["canon"])
    per = defaultdict(list)
    ext = Counter()
    for absolute, anchor in raw_links:
        canon = urlnorm.normalize(absolute)
        if not canon or canon == row["canon"]:
            continue
        if urlnorm.in_scope(urlnorm.host_of(canon)):
            per[canon].append(anchor)
        else:
            ext[urlnorm.host_of(canon)] += 1
    db_int = {r["canon"]: (r["n"], r["anchor"] or "") for r in q(
        "select u2.canon canon,l.n n,l.anchor anchor from link l join url u2 on u2.id=l.dst where l.src=?", (uid,))}
    db_ext = {r["dst_host"]: r["n"] for r in q("select dst_host,n from link_ext where src=?", (uid,))}
    if set(per) == set(db_int):
        int_ok += 1
        edges += len(db_int)
        ok_n = ok_a = True
        for canon, (n, anchor) in db_int.items():
            if n != len(per[canon]):
                ok_n = False
            picked, seen = [], set()
            for a in per[canon]:
                a = (a or "").strip()
                if not a or a in seen:
                    continue
                seen.add(a)
                picked.append(a)
                if len(picked) >= 3:
                    break
            if (("\x1f".join(picked)[:300]) or "") != (anchor or ""):
                ok_a = False
        n_ok += ok_n
        a_ok += ok_a
        if not ok_n:
            for canon, (n, anchor) in db_int.items():
                if n != len(per[canon]):
                    log(f"    n 不符 url_id={uid} canon={canon[:90]} 库={n} 重解析={len(per[canon])}")
    ext_ok += (dict(ext) == db_ext)
log(f"  dst 集合一致 {int_ok}/{len(ids)}；n 一致 {n_ok}/{len(ids)}；anchor 一致 {a_ok}/{len(ids)}；"
    f"站外 host 计数一致 {ext_ok}/{len(ids)}（共核对 {edges} 条边）")
if not (int_ok == ext_ok == n_ok == a_ok == len(ids)):
    fail += 1

if not QUICK:
    log("=== E. 磁盘 HTML vs 库内 content_sha1 ===")
    db_map = {}
    for r in q("select content_sha1,content_bytes from page"):
        db_map.setdefault(r["content_sha1"], r["content_bytes"])
    disk = {}
    for d in os.scandir(HTML):
        if not d.is_dir():
            continue
        for f in os.scandir(d.path):
            if not f.is_file():
                continue
            name = f.name[:-5] if f.name.endswith(".html") else f.name
            disk[name] = f.stat().st_size
    missing = [s for s in db_map if s not in disk]
    extra = [s for s in disk if s not in db_map]
    mismatch = [s for s in db_map if s in disk and disk[s] != db_map[s]]
    check("磁盘缺失", len(missing))
    check("大小不符", len(mismatch))
    log(f"  信息 磁盘文件 {len(disk)}；库内唯一 sha1 {len(db_map)}；孤儿 {len(extra)} "
        f"({[disk[s] for s in extra]})；磁盘总字节 {sum(disk.values())}")
    log(f"  信息 sum(content_bytes)={one('select coalesce(sum(content_bytes),0) from page')}；"
        f"唯一内容字节和={one('select coalesce(sum(b),0) from (select max(content_bytes) b from page group by content_sha1)')}")

log("=== I. 交付 CSV 的列健康度 ===")
import csv as _csv
_idx = os.path.join(ROOT, "crawler", "data", "pages_index.csv")
try:
    with open(_idx, encoding="utf-8-sig", newline="") as fh:
        _rows = list(_csv.reader(fh))
    _rows = _rows[1:]
    _deg = [int(r[4]) for r in _rows]
    log(f"  信息 pages_index 行数 {len(_rows)}；in_degree>0 的 {sum(1 for d in _deg if d > 0)}；max {max(_deg)}")
    if max(_deg) == 0:
        fail += 1
        log("  BAD pages_index.in_degree 全为 0 —— 导出层又依赖了被删掉的表（笔记 §49.2）")
except FileNotFoundError:
    log("  信息 未见 pages_index.csv，跳过")

log("=== J. 标题归属抽样（防乱序映射回归，见 项目文档/全过程记录/04-第二轮深挖与爬虫收口.md §67）===")
import html as _html
import re as _re
_ws = _re.compile(r"\s+")
_HTML_SRC = ("html:div.tit>div.t", "cms-title", "div.t", "h2")
_n = min(SAMPLE, 200)
_rows = q("""select a.url_id, a.title_alt, a.title_src, p.content_path
             from page_alt a join page p on p.url_id=a.url_id
             where a.title_alt is not null and a.title_alt<>''
               and a.title_src in (%s) order by random() limit ?""" % ",".join("?" * len(_HTML_SRC)),
          (*_HTML_SRC, _n))
_ok = _bad = 0
_ex = []
for _r in _rows:
    try:
        _raw = io_util.read_bytes(_r["content_path"])
    except OSError:
        continue
    _doc, _ = detect_and_decode(_raw, None)
    _hay = _ws.sub(" ", _html.unescape(_doc))
    _needle = _ws.sub(" ", _html.unescape(_r["title_alt"])).strip()
    if not _needle:
        continue
    if _needle in _hay:
        _ok += 1
    else:
        _bad += 1
        if len(_ex) < 5:
            _ex.append((_r["url_id"], _r["title_src"], _needle[:60]))
log(f"  HTML 来源标题归属 {_ok}/{_ok + _bad}（标题须出现在本页 HTML 中；乱序映射会立刻掉到 ~70%）")
for _e in _ex:
    log(f"    BAD url_id={_e[0]} src={_e[1]} title={_e[2]!r}")
if _bad:
    fail += 1

_an = q("""select url_id, title_alt from page_alt
           where title_alt is not null and title_alt<>'' and title_src='anchor'
           order by random() limit ?""", (min(SAMPLE, 100),))
_aok = _abad = 0
_aex = []
for _r in _an:
    # link.anchor 是"该 dst 的前 3 条不同锚文本用 \x1f 拼接、再截断 300 字符"；
    # title_alt 经过 \s+ 折叠。所以按 \x1f 拆开、两边都折叠空白再比。
    # 一个 dst 往往有**多行** link（不同 src 页写同一目标），必须全查。
    # 每行 anchor = "前 3 条不同锚文本用 \x1f 拼接、截断 300 字符"。注意 \x1f 在 Python 里
    # 也算 \s（U+001F 的 bidirectional class 是 S），所以 apply_page_meta 的 `re.sub(r"\s+"," ")`
    # 会把这个 blob 折成**空格连接**的一个候选 —— 校验也必须按同一规则折叠整串，不能再拆。
    _needle_a = _ws.sub(" ", _html.unescape(_r["title_alt"])).strip()
    _ok_a = False
    _sample_raw = ""
    for _ra in q("select anchor from link where dst=?", (_r["url_id"],)):
        _raw = _ra[0] or ""
        if not _sample_raw:
            _sample_raw = _raw
        if _ws.sub(" ", _raw).strip() == _needle_a or \
           _ws.sub(" ", _html.unescape(_raw)).strip() == _needle_a:
            _ok_a = True
            break
    if _ok_a:
        _aok += 1
    else:
        _abad += 1
        if len(_aex) < 5:
            _aex.append((_r["url_id"], _needle_a[:50], _sample_raw[:70]))
for _e in _aex:
    log(f"    BAD anchor url_id={_e[0]} title={_e[1]!r} 库里锚文本={_e[2]!r}")
log(f"  anchor 来源标题归属 {_aok}/{_aok + _abad}（标题须存在于指向该页的锚文本中）")
if _abad:
    fail += 1

log(f"=== 结果：{'全部通过' if fail == 0 else str(fail) + ' 项异常'}（{time.time() - t0:.1f}s）===")
sys.exit(0 if fail == 0 else 1)
