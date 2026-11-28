#!/bin/bash
# Tidy OLED: one-line install (or update). On the Raspberry Pi, in a terminal:
#   curl -sSL https://raw.githubusercontent.com/hardwaremack-prog/tidy-oled-pi/main/get.sh | bash
set -e
REPO="https://github.com/hardwaremack-prog/tidy-oled-pi"
DIR="$HOME/tidy-oled-pi"
echo "== Tidy OLED: getting the newest version"
if ! command -v git >/dev/null 2>&1; then sudo apt-get install -y git; fi
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" fetch -q --depth 1 origin main && git -C "$DIR" reset -q --hard origin/main
else
  rm -rf "$DIR"; git clone -q --depth 1 "$REPO" "$DIR"
fi
cd "$DIR"
sudo ./install.sh
