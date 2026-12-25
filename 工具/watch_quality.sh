#!/usr/bin/env bash
# 后台监视：每 INTERVAL 秒把「进度行 + HTML 质量抽检」追加到 <log>.quality，抓取结束自动退出。
#   bash 工具/watch_quality.sh [log] [max_seconds] [interval]
# ⚠ 必须用 setsid 启动，否则会随启动它的会话一起被杀（本仓库实测踩过）。
set -u
cd "$(dirname "$0")/.." || exit 1
LOG=${1:-/tmp/crawl_full.log}
MAX_SECONDS=${2:-10800}
INTERVAL=${3:-300}
OUT="${LOG}.quality"
deadline=$(( $(date +%s) + MAX_SECONDS + 3600 ))
echo "=== 监视启动 $(date '+%F %T')  日志=$LOG  间隔=${INTERVAL}s ===" > "$OUT"
while :; do
  { echo "===== $(date '+%F %T') ====="
    grep '【进度】' "$LOG" | tail -1
    python3 工具/quality_probe.py --minutes 5 --sample 200
  } >> "$OUT" 2>&1
  if grep -q 'crawl exit=' "$LOG" 2>/dev/null; then
    echo "[监视] 抓取已结束，监视退出 $(date '+%F %T')" >> "$OUT"; break
  fi
  if [ "$(date +%s)" -gt "$deadline" ]; then
    echo "[监视] 超过预计结束时间，监视退出 $(date '+%F %T')" >> "$OUT"; break
  fi
  sleep "$INTERVAL"
done
