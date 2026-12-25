#!/usr/bin/env bash
# 抓取入口（统一一条命令，避免每次临时拼参数）。
#
#   bash 工具/run_full_crawl.sh [workers] [max_pages] [log] [max_seconds] [fg|bg] [finalize]
#
#   workers      默认 32
#   max_pages    默认 0（不限）
#   log          默认 /tmp/crawl_full.log
#   max_seconds  默认 10800（3 小时自动收工）
#   fg | bg      默认 bg：后台跑并把日志写文件；fg = 前台跑完再返回
#   finalize     传 "finalize" 时，抓取结束后自动跑 工具/finalize_crawl.py（导出 CSV+PageRank+搬库）
#   watch        传 "watch" 时不抓取，只起一个后台监视循环：每 5 分钟把进度行 +
#                HTML 落盘质量抽检（工具/quality_probe.py）追加到 <log>.quality
#
# 断点续爬是默认行为：再跑一次同一条命令即从上次的断点继续，不会重抓已完成的页。
set -u
cd "$(dirname "$0")/.." || exit 1

WORKERS=${1:-32}
MAX_PAGES=${2:-0}
LOG=${3:-/tmp/crawl_full.log}
MAX_SECONDS=${4:-10800}
MODE=${5:-bg}
FINALIZE=${6:-}
ELAPSED_HOURS=${ELAPSED_HOURS:-$(awk "BEGIN{printf \"%.1f\", 4.5+$MAX_SECONDS/3600}")}

if [ "$MODE" = "watch" ]; then
  setsid nohup bash 工具/watch_quality.sh "$LOG" "$MAX_SECONDS" "${WATCH_INTERVAL:-300}" > /dev/null 2>&1 &
  echo "监视已后台启动：PID=$!  输出=${LOG}.quality（每 5 分钟一次：进度行 + HTML 质量抽检）"
  exit 0
fi

# 种子：crawler/seeds.txt（377 主机根）+ crawler/seeds_more.txt（679 条，含 16 个链接到不了的孤岛主机）。
#       2026-10-15 起种子、看板、核验清单都收进 crawler/（§83）。
# ensure_url 是 ON CONFLICT DO NOTHING，已抓/已跳过的不会被重抓，所以带上它是零成本的完备性保证。
SEED_ARGS=(--seeds crawler/seeds.txt)
[ -f crawler/seeds_more.txt ] && SEED_ARGS+=(--seeds crawler/seeds_more.txt)

CMD=(python3 -u -m crawler.run "${SEED_ARGS[@]}" --workers "$WORKERS")
if [ "$MAX_PAGES" != "0" ]; then
  CMD+=(--max-pages "$MAX_PAGES")
fi

if [ "$MODE" = "fg" ]; then
  timeout "$MAX_SECONDS" "${CMD[@]}" 2>&1 | tee "$LOG" | tail -20
  echo "exit=${PIPESTATUS[0]}  log=$LOG"
else
  if [ "$FINALIZE" = "finalize" ]; then
    CMDSTR="timeout $MAX_SECONDS ${CMD[*]}"
    nohup bash -c "$CMDSTR; rc=\$?; echo \"crawl exit=\$rc\"; date; python3 工具/finalize_crawl.py --elapsed-hours $ELAPSED_HOURS" > "$LOG" 2>&1 &
  else
    nohup timeout "$MAX_SECONDS" "${CMD[@]}" > "$LOG" 2>&1 &
  fi
  echo "已后台启动：PID=$!  workers=$WORKERS  max_pages=$MAX_PAGES  上限=${MAX_SECONDS}s  finalize=$FINALIZE"
  echo "日志：$LOG   看进度： grep '【进度】' $LOG | tail -3"
fi
