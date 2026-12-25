#!/usr/bin/env python3
"""抓取收尾：导出交付 CSV + 算 PageRank + 写 final_report.txt + 把主库搬回仓库。

    python3 工具/finalize_crawl.py [--elapsed-hours 4.2] [--rounds 2] [--skip-restore]

跟 `工具/auto_full_crawl.py` 的收尾是同一段代码（这里只是能在抓取停止后单独跑）。
收尾按顺序做：
  1. 落库统计 + 空标题/编码分布 + 疑似乱码抽查 + 每主机页数 Top10 + 入度 Top10 + 精确去重组数
  2. `--export` 交付物 `crawler/data/pages.csv`（url,title，UTF-8-BOM）与含重定向别名的保险版
  3. `--pagerank`：站内图 + 重定向折叠 + 悬挂节点标准处理，导出四列全量版 `crawler/data/pagerank_full.csv`；
     再跑 `工具/make_pagerank_deliver.py` 生成作业 3 交付物 `crawler/data/pagerank.csv`（两列，按 pages.csv 裁剪）
  4. 把 /tmp 上的主库搬回 `crawler/data/crawl.sqlite`（收尾产物要留在仓库里）
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "工具"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elapsed-hours", type=float, default=4.0,
                    help="报告里写的总抓取小时数（默认为 4.0，仅影响报告里的一个数字）")
    ap.add_argument("--rounds", type=int, default=2, help="报告里写的自动续跑轮数")
    ap.add_argument("--skip-restore", action="store_true",
                    help="不把主库从 /tmp 搬回仓库（想接着抓就别搬）")
    ap.add_argument("--skip-pagerank", action="store_true",
                    help="不计算 PageRank（属后续作业；link 图完整，随时可补算）")
    ap.add_argument("--skip-export", action="store_true",
                    help="不重导交付 CSV（pages.csv 由 工具/apply_page_meta.py 产出，"
                         "重导会冲掉标题兜底）")
    args = ap.parse_args()

    import auto_full_crawl as A          # 工具/ 下的收尾实现
    if args.skip_restore:
        A.fastdata.restore_to_repo = lambda *a, **k: True   # type: ignore[assignment]
    A.finalize(args.rounds, time.time() - args.elapsed_hours * 3600,
               skip_pagerank=args.skip_pagerank, skip_export=args.skip_export)
    return 0


if __name__ == "__main__":
    sys.exit(main())
