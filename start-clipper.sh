#!/usr/bin/env bash
# Clipper launcher for Linux/macOS. Needs ffmpeg installed.
# Other commands: ./start-clipper.sh test / check / auth youtube / auth tiktok
set -e
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo "Install ffmpeg first (e.g. brew install ffmpeg / apt install ffmpeg)"; exit 1; }
if [ ! -d .venv-clipper ]; then
  python3 -m venv .venv-clipper
  . .venv-clipper/bin/activate
  pip install --upgrade pip
  pip install -r requirements-clipper.txt
else
  . .venv-clipper/bin/activate
  pip install -q -r requirements-clipper.txt
fi
python -m clipper "$@"
