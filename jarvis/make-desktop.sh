#!/usr/bin/env bash
# Writes the Jarvis Desktop page to $1. Same app, plus the tag that lets the
# installed version ask for files, commands, a shortcut and notifications.
# It is separate because a page with full access is not allowed to search the web.
set -e
out=$(realpath -m "$1")
cd "$(dirname "$0")"
sed -e 's|<!--desktop-->|<script type="application/json" id="claude-artifacts-manifest">{"permissions":["full-access","shortcuts","notifications"]}</script>|' \
    -e 's|<title>Jarvis</title>|<title>Jarvis Desktop</title>|' \
    -e 's|searches the web, |works with files and commands on the computer it is installed on, |' index.html > "$out"
