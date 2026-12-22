#!/usr/bin/env bash
# Start gemini-webapi-proxy from a local venv (with Node BotGuard sidecar).
#
# Usage:
#   ./start.sh                                      # default port 4982, ./data
#   PORT=4983 GOP_DATA_DIR=./data-acc2 ./start.sh   # run a second isolated instance
#
# A venv is created on first run at ./.venv (Python 3.11+).
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

export PORT="${PORT:-4982}"
export HTTP_PROXY="${HTTP_PROXY:-}"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
  .venv/bin/pip install -e ".[browser-cookie]"
  .venv/bin/playwright install chromium
fi

if [[ ! -d node_modules/playwright-core ]]; then
  if command -v npm >/dev/null 2>&1; then
    npm install --omit=dev --no-audit --no-fund
  else
    echo "Warning: npm not found; install Node.js and run 'npm install' for BotGuard sidecar." >&2
  fi
fi

exec .venv/bin/gemini-webapi-proxy --host 0.0.0.0 --port "$PORT"
