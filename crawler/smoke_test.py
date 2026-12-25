"""离线冒烟测试：只碰 SQLite，不联网、不启动爬虫、不写 data/。

    python -m crawler.smoke_test

覆盖：URL 身份幂等、未提交事务对外不可见（证明"页 + 出边 + 状态"同事务）、
重抓幂等、断点恢复、失败与重排队、主机状态往返、重定向折叠与覆盖率、
交付 CSV 的格式与 BOM、WebVPN 包裹链接的抽取（§62）。
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import config, fastdata
from .crawler import Crawler
from .frontier import Frontier, Item
from .pagerank import compute, pagerank
from .store import Store

OK: list[str] = []
BAD: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    (OK if cond else BAD).append(name)
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"   <- {detail}" if detail and not cond else ""))


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "crawl.sqlite"
        s = Store(db_path=db)

        # ---------------------------------------------------------- URL 身份
        a_id, a_new = s.ensure_url("https://www.ruc.edu.cn/a", raw="https://WWW.ruc.edu.cn/a")
        a2_id, a2_new = s.ensure_url("https://www.ruc.edu.cn/a")
        check("ensure_url 幂等（同 canon 只登记一次）",
              a_new and not a2_new and a_id == a2_id, f"{a_id},{a2_id},{a_new},{a2_new}")

        b_id, _ = s.ensure_url("https://www.ruc.edu.cn/b")
        c_id, _ = s.ensure_url("https://news.ruc.edu.cn/c")
        check("count_pending 只数 pending", s.count_pending() == 3, str(s.count_pending()))

        # 批量注册（笔记 §25.4：一页几十个出链接合并成两三条 SQL，语义须与逐条一致）
        batch = s.ensure_urls([
            ("https://www.ruc.edu.cn/a", None, 1, 3, "pending"),        # 库里已存在
            ("https://iso.ruc.edu.cn/x", None, 2, 1, "pending"),        # 新增
            ("https://iso.ruc.edu.cn/x?p=1", None, 2, 1, "skipped"),    # 新增且 skipped
        ])
        check("ensure_urls 命中已有 canon：同一 id、created=False",
              batch[0] == (a_id, False), str(batch[0]))
        check("ensure_urls 按输入顺序返回新 id、created=True",
              batch[1][1] and batch[2][1] and batch[1][0] != batch[2][0], str(batch))
        again = s.ensure_urls([("https://iso.ruc.edu.cn/x", None, 1, 3, "pending")])
        check("ensure_urls 幂等：第二次不再新建", again[0] == (batch[1][0], False), str(again))
        row = s._conn.execute(
            "SELECT depth, priority, state FROM url WHERE canon=?",
            ("https://iso.ruc.edu.cn/x?p=1",)).fetchone()
        check("ensure_urls 落库 depth/priority/state 与参数一致",
              (row["depth"], row["priority"], row["state"]) == (2, 1, "skipped"), dict(row))
        check("ensure_urls 只把 pending 计入待抓",
              s.count_pending() == 4, str(s.count_pending()))

        # ------------------------------------------------- 一页 + 出边 + 状态同事务
        s.mark_in_progress(b_id)
        s.persist_page(
            url_id=b_id, title="标题B", title_source="title", charset="utf-8",
            content_type="text/html", content_sha1="sha1b", content_path=str(Path(td) / "b.html.gz"),
            content_bytes=1234, fetch_seconds=0.12, http_code=200, ext_out=2,
            fetcher_version=1,
            links=[(c_id, 2, "锚文本1\x1f锚文本2"), (a_id, 1, "他页")],
            ext_links=[("outside.example.com", 2)],
        )
        raw = sqlite3.connect(str(db))
        n = raw.execute("SELECT COUNT(*) FROM page").fetchone()[0]
        raw.close()
        check("批量事务未提交时对外不可见", n == 0, f"另一个连接看到 page={n}")

        s.commit()
        raw = sqlite3.connect(str(db))
        raw.row_factory = sqlite3.Row
        got = {(r["src"], r["dst"]): (r["n"], r["anchor"]) for r in raw.execute("SELECT * FROM link")}
        check("出边写入了正确的 src/dst/次数/锚文本",
              got.get((b_id, c_id)) == (2, "锚文本1\x1f锚文本2") and (b_id, a_id) in got, str(got))
        ext = raw.execute("SELECT n FROM link_ext WHERE src=? AND dst_host=?",
                          (b_id, "outside.example.com")).fetchone()
        check("站外链接按 host 汇总入库", ext is not None and ext["n"] == 2, str(ext and dict(ext)))
        row = raw.execute("SELECT state, http_code, ext_out FROM url WHERE id=?", (b_id,)).fetchone()
        check("页面状态置 done 并记 ext_out",
              (row["state"], row["http_code"], row["ext_out"]) == ("done", 200, 2), dict(row))
        check("page_exists 能查到已抓页", s.page_exists(b_id) and not s.page_exists(c_id))

        # ---------------------------------------------------------- 重抓幂等
        s.persist_page(
            url_id=b_id, title="标题B2", title_source="title", charset="utf-8",
            content_type="text/html", content_sha1="sha1b2", content_path=str(Path(td) / "b2.html.gz"),
            content_bytes=99, fetch_seconds=0.2, http_code=200, ext_out=0,
            fetcher_version=1, links=[(c_id, 1, "改过的锚文本")], ext_links=[],
        )
        s.commit()
        got = {(r["src"], r["dst"]): (r["n"], r["anchor"]) for r in raw.execute("SELECT * FROM link")}
        n_ext = raw.execute("SELECT COUNT(*) FROM link_ext").fetchone()[0]
        row = raw.execute("SELECT title FROM page WHERE url_id=?", (b_id,)).fetchone()
        check("重抓时旧边先删再写，不重复累积", len(got) == 1 and got[(b_id, c_id)][1] == "改过的锚文本", str(got))
        check("重抓时 link_ext 也被清掉", n_ext == 0, str(n_ext))
        check("重抓覆盖 page 行", row["title"] == "标题B2", row["title"])

        # ------------------------------------------------- 失败 / 重排队 / 恢复
        state = lambda i: raw.execute("SELECT state FROM url WHERE id=?", (i,)).fetchone()["state"]
        s.mark_failed(a_id, 500, 1, time.time() + 5, "http_500")
        s.commit()
        row = raw.execute("SELECT state, attempts, next_try_ts FROM url WHERE id=?", (a_id,)).fetchone()
        check("可重试失败 -> 回 pending 并记下退避时间",
              row["state"] == "pending" and row["attempts"] == 1 and row["next_try_ts"] > time.time(),
              dict(row))
        s.mark_failed(a_id, None, 3, 0.0, "timeout")
        s.commit()
        check("超过重试上限 -> failed", state(a_id) == "failed", state(a_id))
        moved = s.requeue(state="failed")
        s.commit()
        check("requeue 把 failed 捞回 pending", moved == 1 and state(a_id) == "pending", f"{moved}")
        pdf_id, _ = s.ensure_url("https://www.ruc.edu.cn/a.pdf")
        s.mark_skipped(pdf_id, "ctype:application/pdf")
        s.commit()
        check("非 HTML 附件按类型统计",
              s.attachment_stats() == {"application/pdf": 1}, str(s.attachment_stats()))

        s.mark_in_progress(c_id)
        s.commit()
        check("recover 把 in_progress 归位 pending", s.recover() == 1 and state(c_id) == "pending",
              state(c_id))
        raw.close()

        # ------------------------------------------------- 重定向折叠 + 覆盖率
        s.ensure_url("https://www.ruc.edu.cn/target")
        t_id = s._conn.execute("SELECT id FROM url WHERE canon=?",
                               ("https://www.ruc.edu.cn/target",)).fetchone()["id"]
        s.persist_page(
            url_id=t_id, title="目标页", title_source="title", charset="utf-8",
            content_type="text/html", content_sha1="sha1t", content_path=str(Path(td) / "t.html.gz"),
            content_bytes=10, fetch_seconds=0.1, http_code=200, ext_out=0,
            fetcher_version=1, links=[], ext_links=[],
        )
        old_id, _ = s.ensure_url("https://www.ruc.edu.cn/old")
        mid_id, _ = s.ensure_url("https://www.ruc.edu.cn/mid")
        s.set_redirect(old_id, mid_id)
        s.set_redirect(mid_id, t_id)
        s.commit()
        hit, total, res = s.coverage([
            "https://www.ruc.edu.cn/old",                  # 经两跳重定向命中
            "HTTPS://WWW.RUC.EDU.CN/old#section",          # 大小写/片段差异 -> 同一身份
            "https://www.ruc.edu.cn/never-seen",           # 库里没有
        ])
        check("覆盖率会顺着重定向链追踪", hit == 2 and total == 3, f"{hit}/{total} {[r['state'] for r in res]}")
        check("URL 身份：host 大小写与片段不影响 canon", res[1]["hit"] == "1", str(res[1]))

        # ---------------------------------------------------------- 主机状态
        s.update_host("www.ruc.edu.cn", 123.0, 2, 0.5)
        s.update_host("www.ruc.edu.cn", 456.0, 0, 0.7, pages_done_delta=3)
        s.commit()
        hs = s.load_host_state()["www.ruc.edu.cn"]
        check("host_state 往返 + pages_done 累加",
              (hs["next_allowed_at"], hs["fail_streak"], hs["pages_done"]) == (456.0, 0, 3), dict(hs))

        # 批量写主机状态（笔记 §25.4：进度日志从"每主机一条 UPDATE"变成一次 executemany）
        s.update_hosts([("a.ruc.edu.cn", 1.5, 0, 0.2, 3), ("b.ruc.edu.cn", 2.5, 1, 0.4, 5)])
        s.update_hosts([("a.ruc.edu.cn", 3.5, 0, 0.2, 2)])
        s.update_hosts([])
        hs2 = s.load_host_state()
        check("update_hosts 批量插入 + pages_done 累加",
              (hs2["a.ruc.edu.cn"]["next_allowed_at"], hs2["a.ruc.edu.cn"]["pages_done"]) == (3.5, 5)
              and (hs2["b.ruc.edu.cn"]["next_allowed_at"], hs2["b.ruc.edu.cn"]["fail_streak"]) == (2.5, 1),
              str(dict(hs2["a.ruc.edu.cn"])) + str(dict(hs2["b.ruc.edu.cn"])))

        # ---------------------------------------------------------- 交付物
        stub_id, _ = s.ensure_url("http://stub.ruc.edu.cn/")
        s.persist_page(
            url_id=stub_id, title="", title_source="", charset="ascii",
            content_type="text/html", content_sha1="sha1s",
            content_path=str(Path(td) / "s.html"), content_bytes=300,
            fetch_seconds=0.05, http_code=200, ext_out=0, fetcher_version=2,
            links=[(t_id, 1, "")], ext_links=[],
        )
        s.commit()
        out = Path(td) / "pages.csv"
        rows = s.export_csv(out)
        lines = out.read_text(encoding="utf-8-sig").strip().splitlines()
        check("CSV 表头是 url,title", lines[0] == "url,title", lines[0])
        check("CSV 行数与 done 页数一致", rows == len(lines) - 1 == 3, f"{rows} vs {len(lines) - 1}")
        check("跳转壳页沿用目标页标题（不留空标题）",
              any(l.startswith("http://stub.ruc.edu.cn/,目标页") for l in lines),
              [l for l in lines if "stub" in l])
        check("CSV 带 BOM（Excel 打开不乱码）", out.read_bytes()[:3] == b"\xef\xbb\xbf")
        mp = Path(td) / "url_map.csv"
        mp_rows = s.export_map(mp)
        head = mp.read_text(encoding="utf-8-sig").strip().splitlines()[0]
        check("--map 对照表带 URL 与文件路径",
              head.startswith("url,title,content_path") and mp_rows == 3, f"{head} / {mp_rows}")
        out2 = Path(td) / "pages_aliases.csv"
        n2 = s.export_csv(out2, with_aliases=True)
        body2 = out2.read_text(encoding="utf-8-sig")
        check("--with-aliases 把重定向源 URL 也导出一行",
              n2 == 5 and "https://www.ruc.edu.cn/old" in body2
              and "https://www.ruc.edu.cn/mid" in body2, f"{n2}")
        st = s.stats()
        # 主机数 4 = www / news / iso（批量注册那两个）+ stub；skipped 2 来自
        # 批量注册里 state='skipped' 的那条与后续的 PDF 附件。
        check("stats 自洽（页面数 / 状态分布 / 主机数）",
              st["pages"] == 3 and st["done"] == 3 and st["redirect"] == 2
              and st["hosts"] == 4 and st["skipped"] == 2,
              str(st))
        s.close()

        # ------------------------------------------------- 内容按 sha1 去重
        saved_dir = config.HTML_DIR
        config.HTML_DIR = Path(td) / "html"
        try:
            _, p1 = Crawler._save_content(b"<html>same</html>")
            _, p2 = Crawler._save_content(b"<html>same</html>")
            _, p3 = Crawler._save_content(b"<html>diff</html>")
            files = list((Path(td) / "html").rglob("*.html"))
            check("同一内容只落一份 HTML（不同 URL 共享）",
                  p1 == p2 and len(files) == 2, f"{len(files)} 个文件")
            check("不同内容各落一份", p3 != p1, f"{p3} vs {p1}")
        finally:
            config.HTML_DIR = saved_dir

        # ------------------------------------------------- frontier 调度
        f1 = Frontier(base_interval=0.1, interval_factor=0.5, max_interval=5.0)
        f1.add("h1", Item(1, "https://h1/a", 1))
        got = f1.take()
        check("frontier 取到队列里的主机", got is not None and got[0] == "h1", str(got))
        f1.release("h1", 0.2, ok=True)
        small = f1.snapshot()["next"]["h1"] - time.time()
        f2 = Frontier(base_interval=0.1, interval_factor=0.5, max_interval=5.0)
        f2.restore_host("h1", 0.0, 0.2, 0, 3000)
        f2.add("h1", Item(1, "https://h1/a", 1))
        f2.take()
        f2.release("h1", 0.2, ok=True)
        big = f2.snapshot()["next"]["h1"] - time.time()
        check("大站自适应降速（抓过 3000 页的主机间隔明显更长）",
              big > small * 1.5, f"{small:.3f} vs {big:.3f}")
        check("frontier 记下每主机已抓页数", f2.snapshot()["done"] == {"h1": 3001},
              str(f2.snapshot()["done"]))

        # 礼貌性：同一主机不许并发出两条请求（曾经的真 bug —— 只有 release()
        # 才更新 _host_next，N 个线程能在一次 release 前同时取同一主机的页）
        f3 = Frontier(base_interval=0.01, interval_factor=0.5, max_interval=5.0)
        f3.add("h1", Item(1, "https://h1/a", 1))
        f3.add("h2", Item(2, "https://h2/a", 1))
        first = f3.take()
        second = f3.take()
        check("同一主机不会被并发取第二次",
              first is not None and second is not None and first[0] != second[0],
              f"{first} / {second}")
        check("取出即占坑（记下在飞请求）", set(f3.snapshot()["inflight"].values()) == {1},
              str(f3.snapshot()["inflight"]))
        f3.release(first[0], 0.01, ok=True)
        check("release 之后该主机在飞清零", first[0] not in f3.snapshot()["inflight"],
              str(f3.snapshot()["inflight"]))

        f4 = Frontier(base_interval=0.01, interval_factor=0.5, max_interval=5.0)
        for i in range(40):
            f4.add("only", Item(i, f"https://only/p{i}", 1))
        peak = [0]
        glk = threading.Lock()
        live = [0]
        def polite_worker() -> None:
            while True:
                got = f4.take()
                if got is None:
                    return
                with glk:
                    live[0] += 1
                    peak[0] = max(peak[0], live[0])
                time.sleep(0.01)
                with glk:
                    live[0] -= 1
                f4.release(got[0], 0.01, ok=True)
        pool = [threading.Thread(target=polite_worker) for _ in range(8)]
        for t in pool:
            t.start()
        for t in pool:
            t.join()
        check("单主机 8 线程并发跑：峰值并发恒为 1", peak[0] == 1, f"峰值 {peak[0]}")

        # ------------------------------------------------------------- PageRank
        import numpy as np
        # A -> B（B 悬挂）；解析解：PR(A)=0.70175, PR(B)=1.29825，总和 = 节点数
        pr, iters, delta = pagerank(2, np.array([0]), np.array([1]), tol=1e-12)
        check("PageRank 两节点解析解（含悬挂节点重分配）",
              abs(pr[0] - 0.701754) < 1e-5 and abs(pr[1] - 1.298246) < 1e-5
              and abs(pr.sum() - 2.0) < 1e-9,
              f"{pr} 轮数={iters} delta={delta:.2e}")
        pr3, _, _ = pagerank(3, np.array([0, 1, 2]), np.array([1, 2, 0]), tol=1e-12)
        check("PageRank 三节点有向环：每点都是基准值 1.0",
              np.allclose(pr3, 1.0), str(pr3))

        # 重定向折叠：A -> C，而 C 是 301 到 B 的旧地址，折叠后边应变成 A -> B
        s2 = Store(db_path=Path(td) / "pr.sqlite")
        a2, _ = s2.ensure_url("https://a.ruc.edu.cn/")
        b2, _ = s2.ensure_url("https://b.ruc.edu.cn/final")
        c2, _ = s2.ensure_url("http://b.ruc.edu.cn/")
        s2.set_redirect(c2, b2)
        s2.persist_page(url_id=a2, title="A", title_source="title", charset="utf-8",
                        content_type="text/html", content_sha1="x", content_path="/x",
                        content_bytes=1, fetch_seconds=0.0, http_code=200, ext_out=0,
                        fetcher_version=2, links=[(c2, 1, "锚"), (a2, 1, "自环")], ext_links=[])
        s2.commit()
        stats = compute(s2, verbose=False)
        rows = {r["canon"]: r for r in s2.top_pagerank(10, only_pages=False)
                if r["canon"].startswith(("http://a", "http://b", "https://a", "https://b"))}
        check("PageRank 重定向折叠：别名不单独成点、自环丢弃、边落到代表节点",
              stats["urls"] == 3 and stats["graph_nodes"] == 2 and stats["edges"] == 1
              and rows["https://a.ruc.edu.cn/"]["outdeg"] == 1
              and rows["https://b.ruc.edu.cn/final"]["indeg"] == 1
              and rows["http://b.ruc.edu.cn/"]["outdeg"] == 0,
              f"{stats} / {[(k, r['indeg'], r['outdeg']) for k, r in rows.items()]}")
        check("PageRank 别名与代表同分（http://b... 是老地址）",
              rows["http://b.ruc.edu.cn/"]["pr"] == rows["https://b.ruc.edu.cn/final"]["pr"],
              f"{rows['http://b.ruc.edu.cn/']['pr']} vs "
              f"{rows['https://b.ruc.edu.cn/final']['pr']}")
        check("PageRank ΣPR = 代表节点数（Brin 写法的不变量）",
              abs(stats["sum_pr_reps"] - stats["graph_nodes"]) < 1e-6, str(stats["sum_pr_reps"]))
        out_pr = Path(td) / "pr.csv"
        n_pr = s2.export_pagerank(out_pr)
        head_pr = out_pr.read_text(encoding="utf-8-sig").splitlines()
        prs = [float(line.split(",")[1]) for line in head_pr[1:]]
        check("PageRank CSV 导出（表头 + 按 PR 降序 + 别名与代表都导出）",
              n_pr == 3 and head_pr[0] == "url,pagerank,in_degree,out_degree"
              and prs == sorted(prs, reverse=True) and len(set(prs)) == 2,
              f"{n_pr} / {head_pr[:3]}")
        s2.close()

        # ------------------------------------------------- 主库搬到快速盘（笔记 §27）
        # 现场 17 页/s 的瓶颈是 E: 盘（9p）的写延迟，ext4 上同一段写库代码快 43 倍。
        repo = Path(td) / "repo"
        (repo / "data").mkdir(parents=True)
        fast = Path(td) / "fast"
        db3 = repo / "data" / "crawl.sqlite"
        s3 = Store(db_path=db3)
        for i in range(7):
            s3.ensure_url(f"https://www.ruc.edu.cn/fast/{i}", None, 1, 0, "pending")
        s3.commit()
        s3.close()
        marker = repo / ".fast_data"
        check("没有标记文件时不搬库", not fastdata.switch_if_needed(db3, marker, None)
              and not db3.is_symlink(), str(db3))
        marker.write_text(str(fast), encoding="utf-8")

        # 有别的写者（模拟"上一个爬虫还没退"）时不该动库
        holder = sqlite3.connect(str(db3), isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        blocked = fastdata.switch_if_needed(db3, marker, None)
        holder.execute("ROLLBACK")
        holder.close()
        check("库还被别人写着时不搬（避免搬出个半截库）",
              not blocked and not db3.is_symlink(), str(db3))

        moved = fastdata.switch_if_needed(db3, marker, None)
        check("搬库：仓库路径变成符号链接、库落到快速盘、条数不变、留了保险副本",
              moved and db3.is_symlink() and (fast / "crawl.sqlite").exists()
              and fastdata._count(db3) == 7 and fastdata.backup_path(db3).exists(),
              f"{moved} {db3.is_symlink()} {fastdata._count(db3)}")
        check("SQLite 顺着符号链接把 -wal/-shm 也建在快速盘（与 /tmp 实测一致）",
              not Path(str(db3) + "-wal").exists()
              and not Path(str(db3) + "-shm").exists(), str(list(repo.glob('*'))))
        s4 = Store(db_path=db3)          # 库里加一行，验证"照旧用仓库路径"能正常读写
        s4.ensure_url("https://www.ruc.edu.cn/fast/8", None, 1, 0, "pending")
        s4.commit()
        s4.close()
        check("搬完以后照旧用仓库路径读写，改动落在快速盘",
              fastdata._count(db3) == 8 and fastdata._count(fast / "crawl.sqlite") == 8,
              f"{fastdata._count(db3)}")
        check("再调一次是空操作（幂等）", fastdata.is_active(db3, marker)
              and fastdata.switch_if_needed(db3, marker, None))

        # 快速盘被清（/tmp 掉了）时，从仓库保险副本恢复
        (fast / "crawl.sqlite").unlink()
        check("快速盘被清后：从 .slow_backup 自动恢复",
              fastdata.switch_if_needed(db3, marker, None)
              and (fast / "crawl.sqlite").exists()
              and fastdata._count(db3) == 7, str(list(fast.glob('*'))))
        # 上面那条 7 而不是 8，就是在验"孤儿的旧 -wal 不会被回放"（删掉主库前它有第 8 行）
        check("保险副本会按需刷新（最多落后一轮）",
              fastdata.refresh_backup(db3, max_age=0)
              and fastdata._count(fastdata.backup_path(db3)) == 7,
              str(fastdata.backup_path(db3)))

        # 收尾：搬回仓库目录（真文件，不再是符号链接）
        check("收尾搬回仓库：符号链接换回真文件、条数不变、清掉保险副本",
              fastdata.restore_to_repo(db3, marker, keep_backup=False)
              and not db3.is_symlink() and fastdata._count(db3) == 7
              and not fastdata.backup_path(db3).exists(), str(db3))
        s5 = Store(db_path=db3)
        check("搬回后照旧能打开并读统计", s5.count_pending() == 7, str(s5.stats()))
        s5.close()

    # ------------------------------------------- 抽取：WebVPN 包裹链接（笔记 §62）
    from .extract import parse as parse_html

    _html = (
        '<a href="https://webvpn.ruc.edu.cn/http/7772647/" title="http://cloudlab.ruc.edu.cn/"'
        ' rel="nofollow">http://cloudlab.ruc.edu.cn/</a>'
        '<a href="/sy/index.htm">学院首页</a>'
        '<a href="https://example.com/x" title="见 http://law.ruc.edu.cn/a.htm">外站</a>'
    )
    _title, _src, _links, _trunc = parse_html(_html, "http://wcm.ruc.edu.cn/wzqjs/wzjsjd/index.htm")
    _urls = [u for u, _ in _links]
    check("WebVPN 包裹链接：真实域名能从 title 里抠出来（此前整站漏掉）",
          "http://cloudlab.ruc.edu.cn/" in _urls, str(_urls))
    check("WebVPN 包裹链接：包装器 href 原样保留（留痕）",
          any("webvpn.ruc.edu.cn" in u for u in _urls), str(_urls))
    check("WebVPN 包裹链接：title 与锚文本重复只记一次",
          _urls.count("http://cloudlab.ruc.edu.cn/") == 1, str(_urls))
    check("锚文本里出现的 ruc URL 也登记（即便 href 指向外站）",
          "http://law.ruc.edu.cn/a.htm" in _urls, str(_urls))
    check("相对链接照旧解析正确", "http://wcm.ruc.edu.cn/sy/index.htm" in _urls, str(_urls))

    print(f"\n通过 {len(OK)} 项，失败 {len(BAD)} 项")
    if BAD:
        print("失败项：" + "；".join(BAD))
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main())
