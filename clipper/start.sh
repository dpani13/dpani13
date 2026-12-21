#!/usr/bin/env bash
# Kick auto-clipper launcher for Linux/macOS. First run installs everything.
#   ./start.sh         watch the channels in config.json
#   ./start.sh test    2-minute self-test with a fake stream
#   ./start.sh youtube connect your YouTube channel (one time)
#   ./start.sh instagram connect your Instagram account (one time)
#   ./start.sh tiktok  connect your TikTok account (one time)
#   ./start.sh review  look at new clips and choose which to post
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
case "$1" in
  test) python run.py --test ;;
  youtube) python run.py --youtube ;;
  instagram) python run.py --instagram ;;
  tiktok) python run.py --tiktok ;;
  review) python run.py --review ;;
  *) python run.py ;;
esac
