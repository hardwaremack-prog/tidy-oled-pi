#!/bin/bash
# Tidy OLED Apps: opens the apps menu (Games, Utilities, MP3, MIDI, Pictures) on the little screen
PORT=$(awk -F= '/^\[remote\]/{r=1;next} /^\[/{r=0} r && $1 ~ /^[ \t]*port[ \t]*$/ {gsub(/[ \t]/,"",$2); print $2}' /etc/tidy-oled.ini 2>/dev/null)
URL="http://127.0.0.1:${PORT:-8099}/cmd?c=game&name=apps"
if command -v curl >/dev/null 2>&1; then curl -s -X POST "$URL" >/dev/null
else python3 -c "import urllib.request,sys; urllib.request.urlopen(urllib.request.Request(sys.argv[1], method='POST'))" "$URL"; fi
