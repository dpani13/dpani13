#!/usr/bin/env bash
# Sidekick launcher for macOS and Linux.
#   ./start.sh           the bar, with voice
#   ./start.sh check     test the screen, mouse, microphone and API key
#   ./start.sh novoice   typed requests only
set -e
cd "$(dirname "$0")"
if [ ! -f .venv/sidekick-ready ]; then
  rm -rf .venv
  python3 -m venv .venv
  . .venv/bin/activate
  pip install -q --upgrade pip
  pip install -r requirements-core.txt
  pip install -r requirements.txt || echo "Voice packages didn't install: typed requests only."
  touch .venv/sidekick-ready
fi
. .venv/bin/activate
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Paste your Claude API key into $(pwd)/.env, then run ./start.sh again."
  exit 0
fi
case "$1" in
  check) exec python -m app.main --check ;;
  novoice) exec python -m app.main --no-voice ;;
  *) exec python -m app.main ;;
esac
