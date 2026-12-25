#!/usr/bin/env bash
set -euo pipefail
[ -f "$HOME/.config/rag_llm.env" ] || { echo "missing ~/.config/rag_llm.env"; exit 2; }
set -a; . "$HOME/.config/rag_llm.env"; set +a
exec "$HOME/search3_venv/bin/python" "$HOME/search3_work/rag/app/server.py" "$@"
