#!/bin/bash
# Tidy OLED for Raspberry Pi -- installer.   Run:  sudo ./install.sh
set -e
if [ "$(id -u)" -ne 0 ]; then echo "Run it with sudo:  sudo ./install.sh"; exit 1; fi
SRC="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="${SUDO_USER:-pi}"
RUN_UID="$(id -u "$RUN_USER")"

echo "== Turning on I2C"
raspi-config nonint do_i2c 0 || true
CFGTXT=/boot/firmware/config.txt; [ -f "$CFGTXT" ] || CFGTXT=/boot/config.txt
REBOOT=no
if ! grep -q "^dtparam=i2c_arm_baudrate" "$CFGTXT"; then
  echo "dtparam=i2c_arm_baudrate=400000" >> "$CFGTXT"     # 4x faster, so moving pages stay smooth
  REBOOT=yes
fi

echo "== Installing what it needs"
apt-get update -qq || true
apt-get install -y i2c-tools python3-smbus2 python3-gpiozero playerctl || \
  { apt-get install -y i2c-tools python3-pip python3-gpiozero playerctl; pip3 install --break-system-packages smbus2; }

echo "== Copying to /opt/tidy-oled"
mkdir -p /opt/tidy-oled
cp "$SRC/tidy_oled.py" "$SRC/oled_data.json" /opt/tidy-oled/
[ -f /etc/tidy-oled.ini ] || cp "$SRC/tidy-oled.ini" /etc/tidy-oled.ini
usermod -aG i2c,gpio,video "$RUN_USER" || true

cat > /etc/systemd/system/tidy-oled.service <<EOF
[Unit]
Description=Tidy OLED - the little utility screen
After=network-online.target
Wants=network-online.target

[Service]
User=$RUN_USER
SupplementaryGroups=i2c gpio video
Environment=XDG_RUNTIME_DIR=/run/user/$RUN_UID
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$RUN_UID/bus
ExecStart=/usr/bin/python3 /opt/tidy-oled/tidy_oled.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable tidy-oled

echo
echo "== Looking for the screen"
i2cdetect -y 1 2>/dev/null | grep -qE " 3c| 3d" && echo "Found it on I2C." || echo "Not seen yet (that's normal before a reboot, or check the 4 wires)."
if [ "$REBOOT" = yes ]; then
  echo "Done. Reboot once to finish:  sudo reboot"
else
  systemctl restart tidy-oled
  echo "Done. It's running and will start by itself at boot."
fi
echo "Settings: /etc/tidy-oled.ini   (then: sudo systemctl restart tidy-oled)"
