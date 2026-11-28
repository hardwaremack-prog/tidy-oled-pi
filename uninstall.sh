#!/bin/bash
# Tidy OLED for Raspberry Pi -- remove.   Run:  sudo ./uninstall.sh
if [ "$(id -u)" -ne 0 ]; then echo "Run it with sudo:  sudo ./uninstall.sh"; exit 1; fi
systemctl disable --now tidy-oled 2>/dev/null
rm -f /etc/systemd/system/tidy-oled.service
systemctl daemon-reload
rm -rf /opt/tidy-oled
echo "Removed. (Your settings are still in /etc/tidy-oled.ini; delete it too if you like.)"
