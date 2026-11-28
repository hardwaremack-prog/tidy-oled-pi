#!/bin/bash
# Tidy OLED remote: opens the screen remote in its own window (the desktop icon runs this)
PORT=$(awk -F= '/^\[remote\]/{r=1;next} /^\[/{r=0} r && $1 ~ /^[ \t]*port[ \t]*$/ {gsub(/[ \t]/,"",$2); print $2}' /etc/tidy-oled.ini 2>/dev/null)
URL="http://127.0.0.1:${PORT:-8099}"

for b in chromium-browser chromium google-chrome; do
  if command -v "$b" >/dev/null 2>&1; then
    exec "$b" --app="$URL" --window-size=640,940 --class=TidyOLED >/dev/null 2>&1
  fi
done
if command -v firefox >/dev/null 2>&1; then exec firefox --new-window "$URL"; fi
exec xdg-open "$URL"
