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
# another install or the automatic update check may be running: wait for it (up to 5 minutes) instead of giving up
APT="apt-get -o DPkg::Lock::Timeout=300"
if fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1; then echo "   (waiting for another install / update to finish...)"; fi
$APT update -qq || true
$APT install -y i2c-tools python3-smbus2 python3-gpiozero python3-evdev python3-pyte playerctl mpg123 mpv ffmpeg python3-mutagen python3-numpy pulseaudio-utils || \
  { $APT install -y i2c-tools python3-pip python3-gpiozero python3-evdev playerctl; pip3 install --break-system-packages smbus2 pyte mutagen; }

# the Pironman 5 case's rear fans (a Pi 5 only; on its own, so the rest still installs)
$APT install -y python3-lgpio || true

# the MIDI jukebox in the remote: FluidSynth and a General MIDI sound font (on its own, so the rest still installs)
$APT install -y fluidsynth fluid-soundfont-gm || echo "   (couldn't install FluidSynth - the music player needs it: sudo apt install fluidsynth fluid-soundfont-gm)"
# (Debian's FluidSynth package can start its own always-on synth at every login: Tidy OLED starts it only for a song)
systemctl --global disable fluidsynth.service >/dev/null 2>&1 || true

echo "== Copying to /opt/tidy-oled"
mkdir -p /opt/tidy-oled
cp "$SRC/tidy_oled.py" "$SRC/games.py" "$SRC/games2.py" "$SRC/gamekit.py" "$SRC/intro.py" "$SRC/apps.py" "$SRC/sysview.py" "$SRC/btview.py" "$SRC/midi.py" "$SRC/aichat.py" "$SRC/wifi.py" "$SRC/viz.py" "$SRC/soundcheck.py" "$SRC/fan.py" "$SRC/pironman.py" "$SRC/clockset.py" "$SRC/term-bashrc" "$SRC/oled_data.json" "$SRC/remote.html" "$SRC/tidy-oled.svg" "$SRC/tidy-oled-remote.sh" "$SRC/tidy-oled-apps.sh" "$SRC/tidy-oled-apps.svg" /opt/tidy-oled/
chmod +x /opt/tidy-oled/tidy-oled-remote.sh /opt/tidy-oled/tidy-oled-apps.sh
[ -f /etc/tidy-oled.ini ] || cp "$SRC/tidy-oled.ini" /etc/tidy-oled.ini
sed -i 's/^contrast = 207$/contrast = 255/' /etc/tidy-oled.ini     # (the old default brightness: up to full)
usermod -aG i2c,gpio,video,input,systemd-journal,bluetooth,netdev "$RUN_USER" || true

# the remote's Update button: Tidy OLED may run the updater (and only that) as root
install -m 755 -o root -g root "$SRC/tidy-oled-update" /usr/local/sbin/tidy-oled-update
install -m 755 -o root -g root "$SRC/tidy-oled-cpu" /usr/local/sbin/tidy-oled-cpu
install -m 755 -o root -g root "$SRC/tidy-oled-fan" /usr/local/sbin/tidy-oled-fan
install -m 755 -o root -g root "$SRC/tidy-oled-case" /usr/local/sbin/tidy-oled-case
# the only things Tidy OLED may do as root: run its own updater, reboot, switch the local AI on / off (Utilities), run the CPU fan, switch to or from its own Pironman case control, and hold the CPU at full speed while music plays
# Wi-Fi (Apps > Utilities > Wi-Fi): Tidy OLED runs outside the desktop session, so let it ask NetworkManager the
# same things the desktop's Wi-Fi icon can (look for networks, join one). Only for this one user.
mkdir -p /etc/polkit-1/rules.d
cat > /etc/polkit-1/rules.d/50-tidy-oled-wifi.rules <<RULES
polkit.addRule(function(action, subject) {
    if (subject.user == "$RUN_USER" && action.id.indexOf("org.freedesktop.NetworkManager.") == 0) {
        return polkit.Result.YES;
    }
});
RULES
echo "$RUN_USER ALL=(root) NOPASSWD: /usr/local/sbin/tidy-oled-update, /usr/local/sbin/tidy-oled-cpu, /usr/local/sbin/tidy-oled-fan, /usr/local/sbin/tidy-oled-case, /usr/bin/systemctl reboot, /usr/bin/systemctl enable --now ollama, /usr/bin/systemctl disable --now ollama" > /tmp/tidy-oled.sudoers
if visudo -cf /tmp/tidy-oled.sudoers >/dev/null; then
  install -m 440 -o root -g root /tmp/tidy-oled.sudoers /etc/sudoers.d/tidy-oled
fi
rm -f /tmp/tidy-oled.sudoers

cat > /etc/systemd/system/tidy-oled.service <<EOF
[Unit]
Description=Tidy OLED - the little utility screen
# early in the boot (to show the boot log) and one of the last to stop (to show the shutdown)
DefaultDependencies=no
After=local-fs.target systemd-modules-load.service systemd-journald.service
Before=basic.target

[Service]
User=$RUN_USER
SupplementaryGroups=i2c gpio video input systemd-journal bluetooth netdev$(getent group spi >/dev/null && echo " spi")
Environment=XDG_RUNTIME_DIR=/run/user/$RUN_UID
# the MIDI, MP3 and Opus players may run at real-time priority, so a busy moment doesn't make the music stutter
LimitRTPRIO=60
LimitNICE=-5
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$RUN_UID/bus
ExecStart=/usr/bin/python3 /opt/tidy-oled/tidy_oled.py
Restart=always
RestartSec=3
TimeoutStopSec=4

[Install]
WantedBy=basic.target
EOF
systemctl daemon-reload
systemctl disable tidy-oled >/dev/null 2>&1 || true      # (re-linked: it now starts with the boot itself)
systemctl enable tidy-oled

echo "== Adding the Tidy OLED Remote icon (desktop and menu)"
DESKTOP_ENTRY="[Desktop Entry]
Type=Application
Name=Tidy OLED Remote
Comment=See the little OLED screen live and control it
Exec=/opt/tidy-oled/tidy-oled-remote.sh
Icon=/opt/tidy-oled/tidy-oled.svg
Terminal=false
Categories=Utility;System;"
echo "$DESKTOP_ENTRY" > /usr/share/applications/tidy-oled-remote.desktop
APPS_ENTRY="[Desktop Entry]
Type=Application
Name=Tidy OLED Apps
Comment=Open the apps menu (Games, Utilities, MP3, MIDI, Pictures) on the little screen
Exec=/opt/tidy-oled/tidy-oled-apps.sh
Icon=/opt/tidy-oled/tidy-oled-apps.svg
Terminal=false
Categories=Utility;System;"
echo "$APPS_ENTRY" > /usr/share/applications/tidy-oled-apps.desktop
RUN_HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
DESK="$(sudo -u "$RUN_USER" xdg-user-dir DESKTOP 2>/dev/null)"
[ -n "$DESK" ] && [ "$DESK" != "$RUN_HOME" ] || DESK="$RUN_HOME/Desktop"
mkdir -p "$DESK"
echo "$DESKTOP_ENTRY" > "$DESK/tidy-oled-remote.desktop"
echo "$APPS_ENTRY" > "$DESK/tidy-oled-apps.desktop"
chown "$RUN_USER": "$DESK" "$DESK/tidy-oled-remote.desktop" "$DESK/tidy-oled-apps.desktop"
chmod +x "$DESK/tidy-oled-remote.desktop" "$DESK/tidy-oled-apps.desktop"
sudo -u "$RUN_USER" XDG_RUNTIME_DIR=/run/user/$RUN_UID DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$RUN_UID/bus \
  gio set "$DESK/tidy-oled-remote.desktop" metadata::trusted true 2>/dev/null || true
sudo -u "$RUN_USER" XDG_RUNTIME_DIR=/run/user/$RUN_UID DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$RUN_UID/bus \
  gio set "$DESK/tidy-oled-apps.desktop" metadata::trusted true 2>/dev/null || true

echo "== Adding the Tidy OLED folder to the desktop (shortcuts to its music, drawings, settings...)"
# where the settings say the music is (or the usual places)
ini_get() { python3 - "$1" "$2" "$3" <<'PY' 2>/dev/null
import configparser, sys
c = configparser.ConfigParser(); c.read("/etc/tidy-oled.ini")
print(c.get(sys.argv[1], sys.argv[2], fallback=sys.argv[3]).strip() or sys.argv[3])
PY
}
home_path() { case "$1" in "~"*) echo "$RUN_HOME${1#\~}" ;; *) echo "$1" ;; esac; }
MUSIC="$(home_path "$(ini_get mp3 folder '~/Music')")"
MIDI="$(home_path "$(ini_get midi folder '~/Music/MIDI')")"
PICS="$(sudo -u "$RUN_USER" xdg-user-dir PICTURES 2>/dev/null)"
[ -n "$PICS" ] && [ "$PICS" != "$RUN_HOME" ] || PICS="$RUN_HOME/Pictures"
TF="$DESK/Tidy OLED"
sudo -u "$RUN_USER" mkdir -p "$TF" "$MUSIC" "$MIDI" "$PICS" "$RUN_HOME/.config/tidy-oled"
ln -sfn "$MUSIC" "$TF/Music (MP3 and Opus)"
ln -sfn "$MIDI" "$TF/MIDI songs"
ln -sfn "$PICS" "$TF/Doodles (in Pictures)"
ln -sfn "$RUN_HOME/.config/tidy-oled" "$TF/Saved settings and high scores"
ln -sfn /etc/tidy-oled.ini "$TF/Settings file (tidy-oled.ini)"
ln -sfn /opt/tidy-oled "$TF/Program files"
echo "$DESKTOP_ENTRY" > "$TF/Tidy OLED Remote.desktop"
echo "$APPS_ENTRY" > "$TF/Tidy OLED Apps.desktop"
printf '%s\n' "[Desktop Entry]" "Type=Link" "Name=Tidy OLED help (GitHub)" "Icon=help-browser" \
  "URL=https://github.com/hardwaremack-prog/tidy-oled-pi#readme" > "$TF/Tidy OLED help.desktop"
chown -h "$RUN_USER": "$TF" "$TF"/*
chmod +x "$TF"/*.desktop
for f in "$TF"/*.desktop; do
  sudo -u "$RUN_USER" XDG_RUNTIME_DIR=/run/user/$RUN_UID DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$RUN_UID/bus \
    gio set "$f" metadata::trusted true 2>/dev/null || true
done

echo
echo "== Looking for the screen"
i2cdetect -y 1 2>/dev/null | grep -qE " 3c| 3d" && echo "Found it on I2C." || echo "Not seen yet (that's normal before a reboot, or check the 4 wires)."
systemctl restart tidy-oled
if [ "$REBOOT" = yes ]; then
  echo "Done. Reboot once to finish:  sudo reboot"
else
  echo "Done. It's running and will start by itself at boot."
fi
echo "Double-click Tidy OLED Remote on the desktop to see and control the screen."
echo "Settings: /etc/tidy-oled.ini   (then: sudo systemctl restart tidy-oled)"
