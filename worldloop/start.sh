#!/usr/bin/env bash
# Worldloop launcher for Linux. Renders free on your NVIDIA card.
# "./start.sh demo" uses placeholders; "./start.sh cloud" uses the paid fal.ai service.
set -e
cd "$(dirname "$0")"
venv=.venv-light reqs=requirements.txt
case "$1" in
  demo) export WORLDLOOP_DEMO=1 ;;
  cloud) export WORLDLOOP_ENGINE=cloud ;;
  *) venv=.venv reqs=requirements-gpu.txt ;;
esac
[ -d "$venv" ] || python3 -m venv "$venv"
. "$venv/bin/activate"
if [ "$venv" = .venv ]; then
  python -c "import torch" 2>/dev/null || pip install torch --index-url https://download.pytorch.org/whl/cu128
fi
pip install -q -r "$reqs"
echo "Open http://localhost:8001 in your browser"
exec python -m uvicorn app.server:app --host 127.0.0.1 --port 8001
