#!/usr/bin/env bash
# Worldloop launcher for Linux and macOS. "./start.sh demo" is free and needs no account.
set -e
cd "$(dirname "$0")"
[ "$1" = "demo" ] && export WORLDLOOP_DEMO=1
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
echo "Open http://localhost:8001 in your browser"
exec python -m uvicorn app.server:app --host 127.0.0.1 --port 8001
