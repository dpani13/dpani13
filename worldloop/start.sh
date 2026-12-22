#!/usr/bin/env bash
# Worldloop launcher for Linux. "./start.sh demo" needs no graphics card.
set -e
cd "$(dirname "$0")"
if [ "$1" = "demo" ]; then
  export WORLDLOOP_DEMO=1
  venv=.venv-demo reqs=requirements-demo.txt
else
  venv=.venv reqs=requirements.txt
fi
[ -d "$venv" ] || python3 -m venv "$venv"
. "$venv/bin/activate"
if [ "$1" != "demo" ]; then
  python -c "import torch" 2>/dev/null || pip install torch --index-url https://download.pytorch.org/whl/cu128
fi
pip install -q -r "$reqs"
echo "Open http://localhost:8001 in your browser"
exec python -m uvicorn app.server:app --host 127.0.0.1 --port 8001
