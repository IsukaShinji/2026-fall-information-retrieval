#!/usr/bin/env bash
# Current product entry point. Serves the deployed copy by default.
# RAG_SERVER=/path/to/server.py overrides the program; --port is passed through.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ENV_FILE="${RAG_ENV_FILE:-$HOME/.config/rag_llm.env}"
PRE_KEY="${RAG_LLM_API_KEY:-}"
PRE_BASE="${RAG_LLM_BASE_URL:-}"
PRE_MODEL="${RAG_LLM_MODEL:-}"
PRE_JUDGE_KEY="${RAG_LLM_JUDGE_API_KEY:-}"
PRE_JUDGE_BASE="${RAG_LLM_JUDGE_BASE_URL:-}"
PRE_JUDGE_MODEL="${RAG_LLM_JUDGE_MODEL:-}"
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
if [ -n "$PRE_KEY" ];   then RAG_LLM_API_KEY="$PRE_KEY"; fi
if [ -n "$PRE_BASE" ];  then RAG_LLM_BASE_URL="$PRE_BASE"; fi
if [ -n "$PRE_MODEL" ]; then RAG_LLM_MODEL="$PRE_MODEL"; fi
if [ -n "$PRE_JUDGE_KEY" ];   then RAG_LLM_JUDGE_API_KEY="$PRE_JUDGE_KEY"; fi
if [ -n "$PRE_JUDGE_BASE" ];  then RAG_LLM_JUDGE_BASE_URL="$PRE_JUDGE_BASE"; fi
if [ -n "$PRE_JUDGE_MODEL" ]; then RAG_LLM_JUDGE_MODEL="$PRE_JUDGE_MODEL"; fi

missing=()
for var in RAG_LLM_API_KEY RAG_LLM_BASE_URL RAG_LLM_MODEL; do
  if [ -z "${!var:-}" ]; then missing+=("$var"); fi
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "warning: missing LLM env: ${missing[*]} (expected in: $ENV_FILE)" >&2
  echo "warning: starting in offline mode; /health and /search remain 200, /ask returns degraded (llm_not_configured)" >&2
fi

INDEX="$HOME/search3_work/full_index_v2/full_index_544615_simhash.sqlite"
PARA="$HOME/search3_work/para_index_v1/para.sqlite"
DATE="$HOME/search3_work/date_sidecar_v2/date.sqlite"
[ -f "$INDEX" ] || { echo "missing doc index: $INDEX" >&2; exit 3; }
[ -f "$PARA" ]  || { echo "missing para db: $PARA" >&2; exit 3; }
[ -f "$DATE" ]  || { echo "missing date sidecar: $DATE" >&2; exit 4; }

SERVER="${RAG_SERVER:-$HOME/search3_work/rag/app/server.py}"
PYTHON="${RAG_PYTHON:-$HOME/search3_venv/bin/python}"
[ -f "$SERVER" ] || { echo "missing server: $SERVER" >&2; exit 3; }
[ -x "$PYTHON" ] || { echo "missing python: $PYTHON" >&2; exit 3; }
exec "$PYTHON" -B "$SERVER" --date "$DATE" "$@"
