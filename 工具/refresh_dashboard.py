#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""刷新 `crawler/进度看板.md`（作业1 · 第一阶段：URL/页面爬取进度与分类）。

用法：
    python3 工具/refresh_dashboard.py              # 覆盖写 crawler/进度看板.md
    python3 工具/refresh_dashboard.py --out /tmp/x.md

设计约束（别改坏）：
- **只读**主库（`file:...?mode=ro` + `PRAGMA query_only`），绝不写库；
- `url` 表**只扫一次**（`GROUP BY host,state,note`，几千行），其余都是小表；
- 不打印大段输出、不把大结果攒成列表（§68/§69 的内存教训）；
- 写文件用「临时文件 + `os.replace`」原子替换（9p 上避免半截文件）。

口径定义见 `crawler/data/README_数据说明.md`；权威数字见 `crawler/data/quality_report.txt`。
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "crawler" / "data"

STATE_DESC = {
    "done": "成功抓到内容（有 page 行）",
    "failed": "抓取失败（404 / 超时 / 其它错误）",
    "pending": "排队待抓 —— 收工后剩下的是实测连不上的硬死站",
    "redirect": "重定向（已折叠到最终 URL）",
    "skipped": "主动跳过（非 HTML 附件、静态资源、robots 等）",
}


def human(n: int) -> str:
    return f"{n:,}"


def sdiff(n: int) -> str:
    return f"{n:+,}"


def count_lines(path: Path) -> int:
    n = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                return n
            n += chunk.count(b"\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "crawler" / "进度看板.md"))
    ap.add_argument("--db", default=str(DATA / "crawl.sqlite"))
    args = ap.parse_args()
    out_path = Path(args.out)

    t0 = time.time()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True, timeout=30)
    conn.execute("PRAGMA query_only=1")

    # ---- 唯一一次 url 全表扫描
    per_host: dict[str, dict[str, int]] = {}
    by_state: dict[str, int] = {}
    by_note: dict[tuple[str, str], int] = {}
    for host, state, note, n in conn.execute(
        "SELECT host, state, IFNULL(note,''), COUNT(*) FROM url GROUP BY host, state, note"
    ):
        h = per_host.setdefault(host, {})
        h[state] = h.get(state, 0) + n
        h["_all"] = h.get("_all", 0) + n
        by_state[state] = by_state.get(state, 0) + n
        if state in ("skipped", "failed"):
            by_note[(state, note or "(空)")] = by_note.get((state, note or "(空)"), 0) + n
    hosts_total = len(per_host)
    hosts_done = sum(1 for h in per_host.values() if h.get("done"))
    total_urls = sum(by_state.values())

    # ---- page / page_alt（各一次扫描）
    page_total, uniq = conn.execute("SELECT COUNT(*), COUNT(DISTINCT content_sha1) FROM page").fetchone()
    flag_n: dict[str, int] = {}
    titled_n = empty_n = 0
    has_page_alt = bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='page_alt'"
    ).fetchone())
    if has_page_alt:
        # flag 是**逗号多值**（如 "soft404,generic_title"），必须拆开累加
        for raw, n in conn.execute("SELECT IFNULL(flag,''), COUNT(*) FROM page_alt GROUP BY flag"):
            for f in raw.split(","):
                f = f.strip()
                if f:
                    flag_n[f] = flag_n.get(f, 0) + n
        # `page_alt.title_alt` 只存**兜底标题**；最终交付标题 = COALESCE(title_alt, page.title)
        titled_n, empty_n = conn.execute(
            "SELECT"
            " SUM(CASE WHEN IFNULL(a.title_alt,'')<>'' OR IFNULL(p.title,'')<>'' THEN 1 ELSE 0 END),"
            " SUM(CASE WHEN IFNULL(a.title_alt,'')='' AND IFNULL(p.title,'')='' THEN 1 ELSE 0 END)"
            " FROM page p LEFT JOIN page_alt a ON a.url_id = p.url_id"
        ).fetchone()
        titled_n, empty_n = int(titled_n or 0), int(empty_n or 0)
    # ---- PageRank（作业 3，2026-10-16 加入）
    try:
        n_url = conn.execute("SELECT COUNT(*) FROM url").fetchone()[0]
        n_alias = conn.execute("SELECT COUNT(*) FROM url WHERE redirect_to IS NOT NULL").fetchone()[0]
        n_pr = conn.execute("SELECT COUNT(*) FROM pagerank").fetchone()[0] if n_url else 0
        if n_pr:
            sum_all, mx, mn = conn.execute("SELECT SUM(pr), MAX(pr), MIN(pr) FROM pagerank").fetchone()
            dangling, ndeg0 = conn.execute(
                "SELECT SUM(outdeg=0), SUM(indeg=0) FROM pagerank p JOIN url u ON u.id=p.url_id"
                " WHERE u.redirect_to IS NULL").fetchone()
            sum_alias = conn.execute(
                "SELECT SUM(p.pr) FROM pagerank p JOIN url u ON u.id=p.url_id"
                " WHERE u.redirect_to IS NOT NULL").fetchone()[0] or 0.0
            pr_stats = (n_url, n_url - n_alias, n_alias, float(sum_all) - float(sum_alias),
                        float(sum_all), float(mx), float(mn), int(dangling), int(ndeg0))
        else:
            pr_stats = None
    except Exception:                                  # 老库没有 pagerank 表也不该崩
        pr_stats = None

    conn.close()

    # ---- 交付物
    deliverables = [
        ("pages.csv", "作业 1 正式交付物（url,title，UTF-8 带 BOM）"),
        ("pages_with_aliases.csv", "交付物 + 重定向源别名"),
        ("pages_index.csv", "去重去噪后的可检索语料（作业 2 入口）"),
        ("pagerank.csv", "**作业 3 交付物**（url,pagerank；URL 集合与顺序 = pages.csv）"),
        ("pagerank_full.csv", "PageRank 全库四列版（含 failed/pending/重定向别名）"),
        ("pagerank_global_20261023.csv", "2026-10-23 全局重算（991,666 URL；旧交付未覆盖）"),
    ]
    deliv_rows = []
    for name, desc in deliverables:
        p = DATA / name
        if p.exists():
            st = p.stat()
            deliv_rows.append(
                (name, count_lines(p), st.st_size,
                 datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M"), desc)
            )
    deliv_counts = {name: rows for name, rows, *_ in deliv_rows}

    # ---- 渲染
    L: list[str] = []
    A = L.append
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    A("# 进度看板 —— 第一阶段（爬虫 + PageRank）")
    A("")
    A("> **本文件由脚本自动生成，请勿手改。** 刷新：`python3 工具/refresh_dashboard.py`")
    A(f"> 刷新时间 **{now}**（耗时 {time.time() - t0:.0f}s）｜数据源 `crawler/data/crawl.sqlite`（只读）")
    A("> 权威口径：`crawler/data/quality_report.txt` · `项目文档/主要结果.md` · `项目文档/全过程记录/00-总览与索引.md` §0")
    A("")
    A("## 1. 爬取进度（URL 状态）")
    A("")
    A("| 状态 | 数量 | 占比 | 含义 |")
    A("| --- | --- | --- | --- |")
    for st in ("done", "failed", "redirect", "skipped", "pending"):
        n = by_state.get(st, 0)
        A(f"| `{st}` | {human(n)} | {n / total_urls * 100:.1f}% | {STATE_DESC.get(st, '')} |")
    A(f"| **合计（发现 URL）** | **{human(total_urls)}** | 100% | 已入队并规范化过的 URL 全集 |")
    A("")
    A("## 2. 页面与内容分类")
    A("")
    A("| 口径 | 数量 | 说明 |")
    A("| --- | --- | --- |")
    A(f"| 抓取 URL 数 | {human(total_urls)} | 同上表的 done+failed+redirect+skipped |")
    A(f"| 成功页面（`page` 行） | {human(page_total)} | 有内容的 URL |")
    A(f"| 唯一内容（`content_sha1` 去重） | {human(uniq)} | 同一内容挂在多个 URL 下 |")
    A(f"| 冗余 URL | {human(page_total - uniq)} | 重复内容的镜像 URL |")
    A(f"| 可检索文档 | {human(deliv_counts.get('pages_index.csv', 0) - 1)} | "
      "`pages_index.csv` 去重去噪后的行数（作业 2 入口） |")
    if titled_n or empty_n:
        A(f"| 交付口径**有标题** | {human(titled_n)} | 原始 `<title>` + 兜底标题 |")
        A(f"| 交付口径**空标题** | {human(empty_n)} | 仍为空 |")
    A("")
    if has_page_alt:
        A("页面标记（只在 `page_alt.flag` 标，不删行）：")
        A("")
        A("| 标记 | 数量 | 含义 |")
        A("| --- | --- | --- |")
        for k, desc in (
            ("soft404", "软 404：HTTP 200 但内容是错误页"),
            ("login", "登录墙 / 认证页"),
            ("shell", "JS 壳页 / 正文过短"),
            ("generic_title", "标题 = 站点名或空，信息量≈0"),
        ):
            A(f"| `{k}` | {human(flag_n.get(k, 0))} | {desc} |")
        A("")
    else:
        A("> 当前工作库没有 `page_alt` 表（补抓库 schema），因此不展示页面标记；不能把这些标记误读为 0。")
        A("")
    A("## 3. 跳过 / 失败的原因（按数量降序）")
    A("")
    A("| 状态 | `note` | 数量 |")
    A("| --- | --- | --- |")
    for (st, note), n in sorted(by_note.items(), key=lambda kv: -kv[1])[:15]:
        A(f"| `{st}` | `{note}` | {human(n)} |")
    A("")
    A("## 4. 主机覆盖")
    A("")
    A("| 指标 | 数值 |")
    A("| --- | --- |")
    A(f"| 发现的主机（二级域名） | {human(hosts_total)} |")
    A(f"| 其中有成功页的主机 | {human(hosts_done)} |")
    A("")
    A("成功页最多的主机（Top 8）：")
    A("")
    A("| 主机 | 成功页 |")
    A("| --- | --- |")
    for n, h in sorted(((v.get("done", 0), k) for k, v in per_host.items()), reverse=True)[:8]:
        A(f"| `{h}` | {human(n)} |")
    A("")
    A("## 5. 交付物")
    A("")
    A("| 文件 | 行数 | 大小 | 最后导出 | 说明 |")
    A("| --- | --- | --- | --- | --- |")
    for name, rows, size, mtime, desc in deliv_rows:
        A(f"| `crawler/data/{name}` | {human(rows - 1)} | {size / 1e6:.1f}MB | {mtime} | {desc} |")
    A("")
    A("## 5b. PageRank（作业 3）")
    A("")
    if pr_stats:
        n_url, n_rep, n_alias, sum_rep, sum_all, mx, mn, dangling, ndeg0 = pr_stats
        A("| 指标 | 数值 |")
        A("| --- | --- |")
        A(f"| `pagerank` 表行数（= URL 总数） | {human(n_url)} |")
        A(f"| 代表节点数（折叠重定向后） | {human(n_rep)} |")
        A(f"| 重定向别名 | {human(n_alias)} |")
        A(f"| **ΣPR(代表)** | **{sum_rep:,.1f}**（应 = 代表节点数，Brin98 归一化） |")
        A(f"| ΣPR（全部行，含别名重复） | {sum_all:,.1f} |")
        A(f"| 悬挂节点（`outdeg=0`） | {human(dangling)}（{100.0 * dangling / max(1, n_rep):.1f}%） |")
        A(f"| 零入度节点 | {human(ndeg0)} |")
        A(f"| PR 范围 | {mn:.6f} ~ {mx:.6f} |")
        A("")
        A("生成/复算：`python3 -m crawler.run --pagerank --pagerank-out crawler/data/pagerank_global_20261023.csv`；"
          "旧 `pagerank.csv` / `pagerank_full.csv` 保留不动。")
        A("")
    else:
        A("`pagerank` 表为空 —— 作业 3 尚未计算。")
        A("")
    A("## 6. 下一步 / 待输入")
    A("")
    A("- ~~等助教 URL 集合~~ **2026-10-09 作废（§81）**：该集合是**事后**由大家提交的 URL 汇总生成、")
    A("  供**后续评测**「应尽量包含」的列表，**不是作业 1 的指标** ⇒ 作业 1 阶段无覆盖率核对可做。")
    A("  清单公布后若需核对/补抓再用（命令如下）：")
    A("  `python3 -m crawler.run --coverage ta.txt --coverage-out crawler/data/coverage.csv`")
    A("- **一周后复爬前**：先跑 `python3 工具/freshness_probe.py` 看库外还有多少新页面，再决定规模；")
    A("  收尾走 `bash 工具/finalize_round10.sh` 的八步（重导 → 审计 → 备份轮换）。")
    A("- **当前 pending**：见 `crawler/data/logs/pending_remaining_20261023.txt`（904 条）—— 主要是死站、登录墙或外站跳转。")
    A("- **作业 1 / 2 / 3 均已交付**（爬虫 10-15、查询集合 10-15、PageRank 10-16）；")
    A("  下一步等作业 4/5 的要求。**按用户 10-16 的说法，大概率不再补爬新页面**（真要补就得重算 PR）。")
    A("")
    A(f"_生成命令：`python3 工具/refresh_dashboard.py`（{time.strftime('%F %T')}）_")
    A("")

    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_text("\n".join(L), encoding="utf-8")
    os.replace(tmp, out_path)
    print(f"{out_path} 已刷新（{time.time() - t0:.0f}s）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
