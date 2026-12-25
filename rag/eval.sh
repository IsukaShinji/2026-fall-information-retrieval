#!/usr/bin/env bash
# Offline recomputation of all headline metrics. No LLM calls, no index writes.
# Output: rag/g1/eval_out/summary.json. Exit 1 on any |diff| > 1e-6.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
PYTHON="${RAG_PYTHON:-$HOME/search3_venv/bin/python}"
if [ ! -x "$PYTHON" ]; then echo "missing python: $PYTHON" >&2; exit 3; fi
exec "$PYTHON" "$ROOT/rag/g1/g1_eval.py" "$@"
