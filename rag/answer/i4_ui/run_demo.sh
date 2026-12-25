#!/usr/bin/env bash
set -euo pipefail

PORT=8767
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
LOG="${RAG_DEMO_LOG:-$HOME/search3_work/rag/logs/i4_ui_run.log}"

if ss -ltn | awk '{print $4}' | grep -qE "[:.]${PORT}$"; then
  echo "8767 已被占用，拒绝启动演示副本。" >&2
  exit 2
fi

mkdir -p "$(dirname "$LOG")"
: > "$LOG"
RAG_SERVER="$HERE/server.py" bash "$ROOT/rag/run.sh" --port "$PORT" >>"$LOG" 2>&1 &
PID=$!

cleanup() {
  kill "$PID" 2>/dev/null || true
  wait "$PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

START_MS=$(date +%s%3N)
for _ in $(seq 1 50); do
  if curl -fsS --max-time 1 "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1; then
    END_MS=$(date +%s%3N)
    echo "演示地址：http://127.0.0.1:${PORT}/"
    echo "启动到可访问：$((END_MS - START_MS)) ms"
    echo "停止：kill ${PID}"
    wait "$PID"
    exit $?
  fi
  if ! kill -0 "$PID" 2>/dev/null; then
    echo "服务提前退出，日志尾部：" >&2
    tail -20 "$LOG" >&2
    exit 1
  fi
  sleep 0.2
done

echo "10 秒内未通过健康检查，日志尾部：" >&2
tail -20 "$LOG" >&2
exit 1
