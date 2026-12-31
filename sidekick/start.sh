#!/usr/bin/env bash
# Sidekick launcher for Mac and Linux.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
echo "Open http://localhost:8002 in your browser"
exec python -m uvicorn app.server:app --host 127.0.0.1 --port 8002
