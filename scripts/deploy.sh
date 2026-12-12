#!/usr/bin/env bash
# One-shot setup for Linux/macOS: venv + dependencies + Ollama model selection.
# Usage: scripts/deploy.sh [--model NAME] [--semantic] [--dev] [--no-pull] [--run]
set -euo pipefail
cd "$(dirname "$0")/.."

MODEL=""; SEMANTIC=0; DEV=0; PULL=1; RUN=0
while [ $# -gt 0 ]; do
  case "$1" in
    --model|-m) MODEL="$2"; shift 2;;
    --semantic) SEMANTIC=1; shift;;
    --dev) DEV=1; shift;;
    --no-pull) PULL=0; shift;;
    --run) RUN=1; shift;;
    -h|--help) sed -n 2,3p "$0"; exit 0;;
    *) echo "Unknown option: $1" >&2; exit 1;;
  esac
done

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || { echo "Python 3.10+ not found" >&2; exit 1; }
"$PY" -c 'import sys; sys.exit(sys.version_info < (3,10))' || { echo "Python 3.10+ required" >&2; exit 1; }
command -v ollama >/dev/null || { echo "Ollama not found. Install from https://ollama.com" >&2; exit 1; }

echo "==> Creating virtual environment (.venv)"
[ -d .venv ] || "$PY" -m venv .venv
. .venv/bin/activate
pip install --upgrade pip >/dev/null

EXTRAS=""
[ $SEMANTIC -eq 1 ] && EXTRAS="semantic"
[ $DEV -eq 1 ] && EXTRAS="${EXTRAS:+$EXTRAS,}dev"
echo "==> Installing dependencies"
pip install -e ".${EXTRAS:+[$EXTRAS]}"

# Make sure the Ollama server is reachable
if ! curl -fsS http://localhost:11434/api/tags >/dev/null 2>&1; then
  echo "==> Starting 'ollama serve' in the background"
  nohup ollama serve >/dev/null 2>&1 &
  for _ in $(seq 1 20); do
    curl -fsS http://localhost:11434/api/tags >/dev/null 2>&1 && break; sleep 1
  done
fi

if [ -z "$MODEL" ]; then
  echo "==> Installed Ollama models:"
  mapfile -t MODELS < <(ollama list | awk 'NR>1 {print $1}')
  i=1; for m in "${MODELS[@]:-}"; do [ -n "$m" ] && { echo "  $i) $m"; i=$((i+1)); }; done
  read -r -p "Pick a number, or type a model name to download [gemma4:e4b]: " ANS
  ANS="${ANS:-gemma4:e4b}"
  if [[ "$ANS" =~ ^[0-9]+$ ]] && [ "$ANS" -ge 1 ] && [ "$ANS" -le "${#MODELS[@]}" ]; then
    MODEL="${MODELS[$((ANS-1))]}"
  else
    MODEL="$ANS"
  fi
fi

if [ $PULL -eq 1 ] && ! ollama list | awk 'NR>1 {print $1}' | grep -qx "$MODEL"; then
  echo "==> Pulling $MODEL"
  ollama pull "$MODEL"
fi

echo "RAG_LLM_MODEL_NAME=$MODEL" > .env
echo "==> Saved model choice to .env (RAG_LLM_MODEL_NAME=$MODEL)"
echo "==> Done. Start with: scripts/run.sh"
[ $RUN -eq 1 ] && exec scripts/run.sh
