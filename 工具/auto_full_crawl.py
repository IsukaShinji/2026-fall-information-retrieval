"""无人值守把全量抓取跑完，并自动收尾出交付物。

    python3 工具/auto_full_crawl.py [--rounds 3] [--round-seconds 10800]
                                    [--max-pages 200000] [--hours 6.5] [--workers 32]

流程：
  1. 先等**当前正在跑的**爬虫退出（不打断它）；
  2. 每轮结束后看收敛情况：该轮"新发现 URL / 已抓页数"的比例、pending 队列长度。
     还没收敛就再续一轮（断点续爬，不重抓），直到 轮数 / 总页数 / 总时长 / 收敛 任一命中；
  3. 收尾：落库统计、导出交付 CSV（纯净版 + 含重定向别名版）、算 PageRank 并导出、
     抽查标题乱码与空标题、汇总附件与每主机页数，全部写进 crawler/data/final_report.txt。

脚本不做任何交互。
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import fastdata   # noqa: E402 （主库切到 /tmp，见 crawler/fastdata.py 与笔记 §27）

DB = ROOT / "crawler" / "data" / "crawl.sqlite"
LOG = Path("/tmp/crawl_full.log")
REPORT = ROOT / "crawler" / "data" / "final_report.txt"

MOJIBAKE = re.compile(r"\ufffd|Ã[\u0080-\u00bf]|â\u0080|ï¿½")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def db_stats() -> dict:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        s: dict = {}
        s["states"] = {r["state"]: r["n"] for r in conn.execute(
            "SELECT state, COUNT(*) AS n FROM url GROUP BY state")}
        s["pages"] = conn.execute("SELECT COUNT(*) FROM page").fetchone()[0]
        s["urls"] = conn.execute("SELECT COUNT(*) FROM url").fetchone()[0]
        s["hosts"] = conn.execute("SELECT COUNT(DISTINCT host) FROM url").fetchone()[0]
        s["links"] = conn.execute("SELECT COUNT(*) FROM link").fetchone()[0]
        s["link_ext"] = conn.execute("SELECT COUNT(*) FROM link_ext").fetchone()[0]
        s["content_unique"] = conn.execute(
            "SELECT COUNT(DISTINCT content_sha1) FROM page").fetchone()[0]
        try:
            s["page_meta"] = conn.execute("SELECT COUNT(*) FROM page_meta").fetchone()[0]
        except sqlite3.Error:
            s["page_meta"] = 0
        s["empty_title"] = conn.execute(
            "SELECT COUNT(*) FROM page WHERE title IS NULL OR title=''").fetchone()[0]
        s["charset"] = {r["charset"]: r["n"] for r in conn.execute(
            "SELECT charset, COUNT(*) AS n FROM page GROUP BY charset ORDER BY n DESC")}
        return s
    finally:
        conn.close()


def last_progress() -> str:
    if not LOG.exists():
        return "(没有日志)"
    text = subprocess.run(["grep", "【进度】", str(LOG)],
                          capture_output=True, text=True).stdout
    return (text.strip().splitlines() or ["(还没有进度行)"])[-1]


def wait_for_running() -> None:
    while True:
        out = subprocess.run(["pgrep", "-f", "crawler.run"],
                             capture_output=True, text=True).stdout.strip()
        if not out:
            return
        log(f"已有爬虫在跑（PID {out.split()}），等它结束再接管")
        time.sleep(60)


def run_round(round_no: int, seconds: int, workers: int) -> None:
    cmd = ["timeout", str(seconds), sys.executable, "-u", "-m", "crawler.run",
           "--seeds", "crawler/seeds.txt", "--workers", str(workers)]
    log(f"第 {round_no} 轮开始：{' '.join(cmd[1:])}（上限 {seconds}s）")
    with open(LOG, "wb") as fh:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
        while proc.poll() is None:
            time.sleep(60)
            log("  进度：" + last_progress().split("INFO ", 1)[-1])
    log(f"第 {round_no} 轮结束（exit={proc.returncode}）")


def shell(args: list[str]) -> str:
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    return (proc.stdout + proc.stderr).strip()


def finalize(rounds_used: int, started: float, skip_pagerank: bool = False,
             skip_export: bool = False) -> None:
    s = db_stats()
    out: list[str] = []

    def add(line: str = "") -> None:
        out.append(line)

    add("=" * 74)
    add(f"作业 1 抓取收尾报告   {time.strftime('%Y-%m-%d %H:%M:%S')}")
    add(f"抓取总用时 {round((time.time() - started) / 3600, 2)} 小时，本轮自动续跑 {rounds_used} 轮")
    add("=" * 74)
    add(f"URL 总数 {s['urls']} / 已抓页面 {s['pages']} / 主机 {s['hosts']} 个")
    add(f"唯一内容（content_sha1）{s.get('content_unique', 0)} 份"
        f" / page_meta 覆盖 {s.get('page_meta', 0)} 行")
    add(f"站内边 {s['links']} 条 / 站外(按 host 聚合) {s['link_ext']} 条")
    add(f"URL 状态分布：{json.dumps(s['states'], ensure_ascii=False)}")
    add(f"空标题页面：{s['empty_title']}（{100.0 * s['empty_title'] / max(1, s['pages']):.1f}%）")
    add(f"页面编码分布：{json.dumps(s['charset'], ensure_ascii=False)}")

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        titles = [r["title"] for r in conn.execute(
            "SELECT title FROM page WHERE title IS NOT NULL AND title<>'' LIMIT 4000")]
        bad = [t for t in titles if MOJIBAKE.search(t)]
        add(f"疑似乱码标题：{len(bad)} 个（抽查前 4000 个非空标题）"
            + (f"，例如 {[t[:30] for t in bad[:3]]}" if bad else " —— 零乱码"))
        add()
        add("每主机页数 Top 10：")
        for r in conn.execute("SELECT u.host, COUNT(*) n FROM page p JOIN url u ON u.id=p.url_id"
                              " GROUP BY u.host ORDER BY n DESC LIMIT 10"):
            add(f"  {r['n']:>6}  {r['host']}")
        add()
        add("入度 Top 10（被链接最多的页）：")
        for r in conn.execute("SELECT u.canon, COUNT(*) n FROM link l JOIN url u ON u.id=l.dst"
                              " GROUP BY l.dst ORDER BY n DESC LIMIT 10"):
            add(f"  {r['n']:>6}  {r['canon']}")
        dup = conn.execute(
            "SELECT COUNT(*) FROM (SELECT content_sha1 FROM page GROUP BY content_sha1"
            " HAVING COUNT(*)>1)").fetchone()[0]
        add()
        add(f"内容 sha1 被多个 URL 共享的组数：{dup}（精确去重，见笔记 §24）")
    finally:
        conn.close()

    add()
    add("--stats 输出：")
    add(shell([sys.executable, "-m", "crawler.run", "--stats"]))

    add()
    add("交付 CSV：")
    if skip_export:
        add("  本次不重导。交付 CSV 由 工具/apply_page_meta.py 产出（带标题兜底）；")
        add("  `crawler.run --export` 只有原始 <title>，重导会把兜底标题冲掉。")
        for name in ("pages.csv", "pages_with_aliases.csv", "pages_index.csv"):
            f = REPORT.parent / name
            if f.exists():
                with open(f, encoding="utf-8-sig", errors="replace") as fh:
                    add(f"    {name:<26} {sum(1 for _ in fh) - 1:>9,} 行")
            else:
                add(f"    {name:<26} （缺失）")
    else:
        add("  " + shell([sys.executable, "-m", "crawler.run", "--export",
                           "crawler/data/pages.csv"]))
        add("  " + shell([sys.executable, "-m", "crawler.run", "--export",
                           "crawler/data/pages_with_aliases.csv", "--with-aliases"]))

    add()
    if skip_pagerank:
        add("PageRank：本次不计算（属后续作业）。原始 link 图完整，要算只需：")
        add("  python3 -m crawler.run --pagerank --pagerank-out crawler/data/pagerank_full.csv"
            "   # 约 10 秒（4 列全量版）")
        add("  # 作业 3 的**交付物**是两列版，跑完再执行：")
        add("  python3 工具/make_pagerank_deliver.py"
            "   # 按 pages.csv 的 URL 集合裁剪 → crawler/data/pagerank.csv")
    else:
        add("PageRank（站内图 + 重定向折叠 + 悬挂节点标准处理）：")
        add(shell([sys.executable, "-m", "crawler.run", "--pagerank",
                   "--pagerank-out", "crawler/data/pagerank_full.csv"]))
        add(shell([sys.executable, "工具/make_pagerank_deliver.py"]))

    add()
    add("=" * 74)
    add("交付物与后续：")
    add("  - 交付 CSV：crawler/data/pages.csv（url,title，UTF-8-BOM）")
    add("    保险版（追加重定向源）：crawler/data/pages_with_aliases.csv")
    add("    作业 2 语料（去重去噪）：crawler/data/pages_index.csv")
    add("  - PageRank：未计算（后续作业按需生成，见上）")
    add("  - 想再加量：bash 工具/run_full_crawl.sh 32 0 /tmp/crawl_full.log 10800 bg（断点续爬）")
    add("  - 助教 URL 集合到手后：python3 -m crawler.run --coverage ta.txt"
        " --coverage-out crawler/data/coverage.csv")
    add("=" * 74)

    text = "\n".join(out)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(text, encoding="utf-8")
    print(text, flush=True)
    # 收尾：把 /tmp 上的主库搬回仓库目录（交付物要留在仓库里）
    if fastdata.is_active():
        if fastdata.restore_to_repo():
            log(f"主库已搬回仓库目录：{DB}")
        else:
            log(f"注意：主库还在 {Path(DB).resolve()}，"
                f"收尾请跑 python3 工具/restore_data_from_fast.py")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3, help="最多自动续跑几轮")
    ap.add_argument("--round-seconds", type=int, default=10800, help="每轮上限秒数")
    ap.add_argument("--max-pages", type=int, default=200000, help="总页数超过即停止加量")
    ap.add_argument("--hours", type=float, default=6.5, help="从脚本启动算起的总时长上限")
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()

    started = time.time()
    wait_for_running()
    # 主库挪到快速盘（标记文件存在才生效；本轮跑完后由下一轮爬起来时切换）
    if fastdata.switch_if_needed():
        log(f"主库位置：{DB} -> {Path(DB).resolve()}")
    rounds = 0
    while rounds < args.rounds:
        before = db_stats()
        run_round(rounds + 1, args.round_seconds, args.workers)
        rounds += 1
        after = db_stats()
        new_pages = after["pages"] - before["pages"]
        new_urls = after["urls"] - before["urls"]
        pending = after["states"].get("pending", 0)
        ratio = new_urls / new_pages if new_pages else 0.0
        log(f"第 {rounds} 轮成绩：+{new_pages} 页 / +{new_urls} 新 URL"
            f"（{ratio:.2f} 新 URL/页），pending={pending}，累计 {after['pages']} 页")
        if after["pages"] >= args.max_pages:
            log(f"已达总页数上限 {args.max_pages}，停止加量")
            break
        if (time.time() - started) / 3600 >= args.hours:
            log(f"已达总时长上限 {args.hours} 小时，停止加量")
            break
        if ratio < 0.5 or pending < 5000:
            log("发现率明显下降（或队列基本清空），认为已收敛，停止加量")
            break
    finalize(rounds, started)
    return 0


if __name__ == "__main__":
    sys.exit(main())
