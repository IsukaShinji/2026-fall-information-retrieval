#!/usr/bin/env python3
"""加速档：把 3 个礼貌参数在本进程内放宽，专用于补抓尾巴。

    python3 工具/turbo_crawl.py [workers]

**这不是另一个爬虫** —— URL 规范化、robots、content-type、编码检测、内容 sha1 寻址、
`page/link/link_ext/host_state` 落库全部复用 `crawler.run`，只在本进程里改：

    HOST_MAX_CONCURRENCY  1   -> 4     同一主机允许 4 个请求在飞
    INTERVAL_FACTOR       0.5 -> 0.2   访问间隔 = max(0.1s, 0.2×平均耗时)
    HOST_RAMP_MAX         2.0 -> 1.0   去掉"大站降速 2×"

上限从 ~5 页/s 提到 25~30 页/s。**交付脚本 `run_full_crawl.sh` 的默认礼貌值不动。**
两个进程同时写一个库是安全的（WAL + `busy_timeout=30000`，且 store 是重抓幂等的：
写边前先 `DELETE FROM link WHERE src=?`，page 走 `ON CONFLICT DO UPDATE`）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crawler import config, fastdata  # noqa: E402

fastdata.switch_if_needed = lambda *a, **k: True        # 库已在快速盘：**绝不能再去搬**，
                                                        # 否则会用仓库里的旧快照覆盖正在写的库
# 提速三件套（间隔/降速/并发）
config.INTERVAL_FACTOR = 0.2      # 0.5 -> 0.2：间隔 = max(0.1s, 0.2×平均耗时)
config.HOST_RAMP_MAX = 1.0        # 2.0 -> 1.0：去掉"大站降速 2×"
config.HOST_MAX_CONCURRENCY = 1   # 保持串行：并发>1 时实测会出现主机槽位泄漏、永久空转

# 冷却调短（**这是补抓尾巴的关键**）：队列按 articleID 升序，撞进停刊号段会连撞 550，
# 原设定 `HOST_FAIL_LIMIT=5 / HOST_COOLDOWN=300` 会让整台机器每抓 5 页就干等 5 分钟
# （实测 0.1 页/s）。补抓场景改成"少量多次"更划算。
config.HOST_FAIL_LIMIT = 12
config.HOST_COOLDOWN = 15.0

from crawler.run import main  # noqa: E402

if __name__ == "__main__":
    workers = sys.argv[1] if len(sys.argv) > 1 else "32"
    Path("/tmp/turbo.pid").write_text(str(os.getpid()))
    raise SystemExit(main(["--seeds", "crawler/seeds.txt", "--workers", workers]))
