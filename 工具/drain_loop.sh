#!/bin/bash
# 反复跑补抓直到 pending 归零（每轮都会自然露出下一层，实测每轮 ~300 条）。
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
export no_proxy='*' NO_PROXY='*'
cd "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论" || exit 1
PEND='import sqlite3;c=sqlite3.connect("file:/tmp/ruc_crawl_data/crawl.sqlite?mode=ro",uri=True);print(c.execute("select count(*) from url where state=%s" % chr(39)+"pending"+chr(39)).fetchone()[0])'
for i in $(seq 1 10); do
  n=$(python3 -c "$PEND")
  echo "[drain] 第 $i 轮 起点 pending=$n  $(date +%H:%M:%S)"
  [ "$n" = "0" ] && break
  python3 -u 工具/pull_pending.py 32 0.02 2>&1 | tail -3
done
echo "[drain] 结束 pending=$(python3 -c "$PEND")  $(date +%H:%M:%S)"
