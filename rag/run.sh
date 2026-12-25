#!/usr/bin/env bash
# Thin entry point: always start the current product, not an archived snapshot.
# All env checks, --date/--port passthrough, warmup and judge overrides live in
# rag/current/run.sh.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
exec bash "$ROOT/rag/current/run.sh" "$@"
