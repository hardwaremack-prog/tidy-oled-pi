#!/bin/bash
# Tidy OLED for Raspberry Pi -- remove.   Run:  sudo ./uninstall.sh
if [ "$(id -u)" -ne 0 ]; then echo "Run it with sudo:  sudo ./uninstall.sh"; exit 1; fi
systemctl disable --now tidy-oled 2>/dev/null
rm -f /etc/systemd/system/tidy-oled.service
systemctl daemon-reload
rm -rf /opt/tidy-oled
/usr/local/sbin/tidy-oled-cpu normal 2>/dev/null || true
/usr/local/sbin/tidy-oled-case off 2>/dev/null || true
/usr/local/sbin/tidy-oled-fan level 0 2>/dev/null || true
/usr/local/sbin/tidy-oled-fan stock 2>/dev/null || true
rm -f /usr/local/sbin/tidy-oled-update /usr/local/sbin/tidy-oled-cpu /usr/local/sbin/tidy-oled-fan /usr/local/sbin/tidy-oled-case /etc/sudoers.d/tidy-oled /etc/polkit-1/rules.d/50-tidy-oled-wifi.rules
rm -f /usr/share/applications/tidy-oled-remote.desktop /usr/share/applications/tidy-oled-apps.desktop
U="${SUDO_USER:-pi}"; H="$(getent passwd "$U" | cut -d: -f6)"
D="$(sudo -u "$U" xdg-user-dir DESKTOP 2>/dev/null)"; [ -n "$D" ] || D="$H/Desktop"
rm -f "$D/tidy-oled-remote.desktop" "$D/tidy-oled-apps.desktop"
# the desktop folder: only its shortcuts go (the music, drawings and settings they point to stay)
TF="$D/Tidy OLED"
if [ -d "$TF" ]; then
  find "$TF" -maxdepth 1 \( -type l -o -name '*.desktop' \) -delete
  rmdir "$TF" 2>/dev/null || echo "Left $TF: it has other files in it."
fi
echo "Removed. (Your settings are still in /etc/tidy-oled.ini; delete it too if you like.)"
