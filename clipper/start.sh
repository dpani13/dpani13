#!/usr/bin/env bash
# Starts the clipper. The first run installs everything and asks for your posting key.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] || python -m autoclip.main setup
exec python -m autoclip.main run
