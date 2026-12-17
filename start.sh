#!/usr/bin/env bash
# Driftcam launcher for Linux/macOS. First run installs everything (several GB).
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  . .venv/bin/activate
  pip install --upgrade pip
  pip install torch --index-url https://download.pytorch.org/whl/cu128
  pip install -r requirements.txt
else
  . .venv/bin/activate
  pip install -q -r requirements.txt
fi
[ "$1" = "demo" ] && export DRIFTCAM_DEMO=1
echo "Open http://localhost:8000 in your browser"
python -m uvicorn app.server:app --host 127.0.0.1 --port 8000
