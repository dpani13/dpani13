#!/usr/bin/env bash
# Kick auto-clipper launcher for Linux/macOS. First run installs everything.
#   ./start.sh         watch the channels in config.json
#   ./start.sh test    2-minute self-test with a fake stream
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  . .venv/bin/activate
  pip install --upgrade pip
  pip install -r requirements.txt
  pip install faster-whisper || echo "Captions unavailable; clips will be made without them."
else
  . .venv/bin/activate
  pip install -q -r requirements.txt
fi
if [ "$1" = "test" ]; then python run.py --test; else python run.py; fi
