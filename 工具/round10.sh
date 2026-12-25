#!/bin/bash
# 第十轮（2026-09-29 中午）：把可重试失败 + 零成功主机 + 顽固 pending 再挖一遍。
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY all_proxy ALL_PROXY
export no_proxy='*' NO_PROXY='*'
cd "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论" || exit 1
TS=$(date +%m%d-%H%M)
echo "[r10] $(date +%H:%M:%S) dd 搬库到快盘"
dd if=crawler/data/crawl.sqlite of=/tmp/ruc_crawl_data/crawl.sqlite.new bs=8M conv=fsync 2>&1 | tail -1
mv crawler/data/crawl.sqlite "crawler/data/crawl.sqlite.repo-$TS"
for s in "" -wal -shm; do
  [ -e "/tmp/ruc_crawl_data/crawl.sqlite$s" ] && mv "/tmp/ruc_crawl_data/crawl.sqlite$s" "/tmp/ruc_crawl_data/crawl.sqlite$s.prev-$(date +%H%M)"
done
mv /tmp/ruc_crawl_data/crawl.sqlite.new /tmp/ruc_crawl_data/crawl.sqlite
ln -sf /tmp/ruc_crawl_data/crawl.sqlite crawler/data/crawl.sqlite
echo "[r10] $(date +%H:%M:%S) 入队"
python3 -u 工具/requeue_retry.py 2>&1 | tail -4
echo "[r10] $(date +%H:%M:%S) 开始爬"
exec python3 -u 工具/pull_pending.py 32 0.02
