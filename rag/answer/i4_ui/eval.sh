#!/usr/bin/env bash
# Delegates to the G1 offline evaluator (rag/eval.sh -> rag/g1/g1_eval.py).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
exec "$(cd "$HERE/.." && pwd)/eval.sh" "$@"
