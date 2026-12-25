"""命令行入口（唯一入口，避免脚本满天飞）。

用法：
  # 抓取（断点续爬是默认行为，直接重跑同一条命令即可）
  python -m crawler.run --seeds crawler/seeds.txt --ta-list ta.txt
  python -m crawler.run --seeds crawler/seeds.txt --workers 16 --max-pages 2000   # 小样试跑

  # 交付物与覆盖率
  python -m crawler.run --export data/pages.csv
  python -m crawler.run --coverage ta.txt --coverage-out data/coverage.csv

  # 统计 / 局部重爬 / 清空重来
  python -m crawler.run --stats
  python -m crawler.run --pagerank --pagerank-out data/pagerank_full.csv   # 四列全量版
  python 工具/make_pagerank_deliver.py       # 作业 3 交付物（两列，按 pages.csv 裁剪）
  python -m crawler.run --recrawl-failed
  python -m crawler.run --recrawl-host www.ruc.edu.cn
  python -m crawler.run --recrawl-version 2
  python -m crawler.run --fresh
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import signal
import sys
from pathlib import Path

from . import config, fastdata
from .crawler import Crawler
from .store import Store

log = logging.getLogger("crawler")


def _read_lines(path) -> list[str]:
    if not path:
        return []
    source = Path(path)
    text = source.read_text(encoding="utf-8-sig", errors="replace")
    if source.suffix.lower() == ".json":
        payload = json.loads(text)
        if isinstance(payload, dict):
            payload = payload.get("urls") or payload.get("data") or []
        if not isinstance(payload, list):
            raise ValueError(f"JSON URL 清单应为数组：{source}")
        out = []
        for item in payload:
            value = item.get("url") if isinstance(item, dict) else item
            if isinstance(value, str) and value.strip():
                out.append(value.strip())
        return out
    lines = text.splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m crawler.run", description="RUC 校园爬虫")
    parser.add_argument("--seeds", action="append", default=[],
                        help="种子 URL 文件（一行一个，可给多次）")
    parser.add_argument("--requeue-seeds", action="store_true",
                        help="把种子中尚未 done 的 URL 置回 pending（已完成的不重抓）")
    parser.add_argument("--seeds-only", action="store_true",
                        help="只处理 --seeds 清单：不装载其他 pending，也不把新发现链接入队")
    parser.add_argument("--no-fast-switch", action="store_true",
                        help="不自动搬库（库已手工指向可写快速盘时使用）")
    parser.add_argument("--ta-list", default="",
                        help="助教 URL 集合文件：这些 URL 优先级最高，并用于覆盖率核对")
    parser.add_argument("--workers", type=int, default=config.WORKERS)
    parser.add_argument("--max-pages", type=int, default=0, help="本次最多抓多少页（0=不限）")
    parser.add_argument("--export", default="", help="导出 url,title CSV 后退出")
    parser.add_argument("--with-aliases", action="store_true",
                        help="导出时追加重定向源 URL（助教集合里写老 URL 时的保险）")
    parser.add_argument("--map", default="", help="导出 URL->本地HTML 对照表 CSV 后退出")
    parser.add_argument("--coverage", default="", help="与助教集合比对后退出")
    parser.add_argument("--coverage-out", default="", help="覆盖率报告的 CSV 输出路径")
    parser.add_argument("--stats", action="store_true", help="打印落库统计后退出")
    parser.add_argument("--pagerank", action="store_true",
                        help="在站内图上算 PageRank 并写回数据库")
    parser.add_argument("--pagerank-out", default="",
                        help="PageRank CSV 输出路径（给了就导出，隐含 --pagerank）")
    parser.add_argument("--pagerank-damping", type=float, default=0.85)
    parser.add_argument("--pagerank-iter", type=int, default=200)
    parser.add_argument("--pagerank-tol", type=float, default=1e-8)
    parser.add_argument("--pagerank-no-fold", action="store_true",
                        help="不做重定向折叠（只用于对比实验）")
    parser.add_argument("--recrawl-failed", action="store_true")
    parser.add_argument("--recrawl-host", default="")
    parser.add_argument("--recrawl-version", type=int, default=0)
    parser.add_argument("--fresh", action="store_true", help="清空数据库与已存 HTML（危险）")
    parser.add_argument("--verbose", action="store_true")
    return parser


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if config.CAMPUS_DNS_MAPPED:
        log.info("校园内网 DNS 覆盖生效：%d 个主机（工具/campus_hosts.tsv）", config.CAMPUS_DNS_MAPPED)
    # 主库挪到快速盘（只在 crawler/.fast_data 标记存在时生效；失败也不影响抓取）。
    # 必须在 Store() 之前：SQLite 连接一旦建立，路径就定死了。
    # 但只读入口（--stats/--export/--map/--coverage）不搬：搬库会把仓库路径从真文件
    # 变成指向 /tmp 的符号链接，跑一条只读命令不该有这种副作用（§44 实测踩到）。
    read_only = bool(args.stats or args.export or args.map or args.coverage)
    if not read_only and not args.no_fast_switch:
        fastdata.switch_if_needed()

    if args.fresh:
        removed = []
        for path in (config.CRAWL_DB, Path(str(config.CRAWL_DB) + "-wal"),
                     Path(str(config.CRAWL_DB) + "-shm")):
            # 主库可能是指向快速盘的符号链接：连它指向的真文件一起删（否则会"清空"了个寂寞）
            victims = [path]
            if path.is_symlink():
                victims.append(Path(os.path.realpath(path)))
            for victim in victims:
                if victim.exists():
                    victim.unlink()
                    removed.append(victim.name)
        if config.HTML_DIR.exists():
            shutil.rmtree(config.HTML_DIR)
            removed.append(config.HTML_DIR.name + "/")
        log.warning("已清空：%s", ", ".join(removed) or "（本来就没有）")

    store = Store()
    try:
        if args.stats:
            log.info("落库统计：%s", json.dumps(store.stats(), ensure_ascii=False))
            attachments = store.attachment_stats()
            if attachments:
                log.info("被跳过的非 HTML 附件（未纳入语料）：%s",
                         json.dumps(attachments, ensure_ascii=False))
            return 0
        if args.pagerank or args.pagerank_out:
            from .pagerank import compute
            pr_stats = compute(store, damping=args.pagerank_damping, tol=args.pagerank_tol,
                               max_iter=args.pagerank_iter,
                               fold_redirects=not args.pagerank_no_fold)
            log.info("PageRank 统计：%s", json.dumps(pr_stats, ensure_ascii=False))
            for row in store.top_pagerank(20):
                log.info("  %9.4f  入度 %-6d 出度 %-5d %s", row["pr"], row["indeg"],
                         row["outdeg"], row["canon"])
            if args.pagerank_out:
                count = store.export_pagerank(args.pagerank_out)
                log.info("已导出 %d 行 PageRank 到 %s", count, args.pagerank_out)
            return 0
        if args.export:
            count = store.export_csv(args.export, with_aliases=args.with_aliases)
            log.info("已导出 %d 行到 %s%s", count, args.export,
                     "（含重定向源别名）" if args.with_aliases else "")
            return 0
        if args.map:
            count = store.export_map(args.map)
            log.info("已导出 %d 行 URL->本地文件 对照表到 %s", count, args.map)
            return 0
        if args.coverage:
            hit, total, rows = store.coverage(_read_lines(args.coverage), args.coverage_out or None)
            strict = sum(1 for r in rows if r["state"] == "done" and r["match"] == "strict")
            relaxed = hit - strict
            dead = sum(1 for r in rows if r["state"] == "failed")
            other = total - hit - dead
            log.info("覆盖率：严格 %d/%d = %.2f%%；宽松 +%d 条（http/https 或尾斜杠写法不同）= %d/%d = %.2f%%",
                     strict, total, (100.0 * strict / total) if total else 0.0,
                     relaxed, hit, total, (100.0 * hit / total) if total else 0.0)
            log.info("未覆盖构成：死链(4xx/5xx，作业说明可不管) %d 条；其他（待抓/附件/未发现）%d 条%s",
                     dead, other, f"（明细见 {args.coverage_out}）" if args.coverage_out else "")
            return 0
        if args.recrawl_failed or args.recrawl_host or args.recrawl_version:
            changed = 0
            if args.recrawl_failed:
                changed += store.requeue(state="failed")
            if args.recrawl_host:
                changed += store.requeue(host=args.recrawl_host)
            if args.recrawl_version:
                changed += store.requeue(older_version=args.recrawl_version)
            store.commit()
            log.info("已置回 pending：%d 条", changed)
            return 0

        seeds = [url for path in args.seeds for url in _read_lines(path)]
        ta_urls = _read_lines(args.ta_list)
        if not seeds and not store.count_pending():
            log.error("没有种子也没有未完成的 pending URL，请用 --seeds 指定种子文件")
            return 2
        crawler = Crawler(seeds=seeds, ta_urls=ta_urls, workers=args.workers,
                          max_pages=args.max_pages, store=store,
                          requeue_seeds=args.requeue_seeds,
                          expand_links=not args.seeds_only,
                          load_pending=not args.seeds_only,
                          enqueue_existing_seeds=args.seeds_only)
        signal.signal(signal.SIGINT, lambda *_: crawler.request_stop())
        signal.signal(signal.SIGTERM, lambda *_: crawler.request_stop())
        crawler.run()
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
