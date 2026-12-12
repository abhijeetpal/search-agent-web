#!/usr/bin/env bash
# Start the web UI. Usage: scripts/run.sh [--model NAME] [--port N] [--host H]
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && { set -a; . ./.env; set +a; }
ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --model|-m) export RAG_LLM_MODEL_NAME="$2"; shift 2;;
    *) ARGS+=("$1"); shift;;
  esac
done
. .venv/bin/activate
exec python -m src --server "${ARGS[@]}"
