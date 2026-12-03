# Sound check (Apps > Utilities > Sound check): finds the usual reasons music cuts out on a Pi, and fixes the ones
# it can. It looks at where the sound goes (Bluetooth / HDMI / USB), dropouts PipeWire has counted, power and
# heat (vcgencmd), and Wi-Fi power saving (which starves Bluetooth on the Pi's shared radio).
import glob, os, re, shutil, subprocess, threading

PW_CONF = os.path.expanduser("~/.config/pipewire/pipewire.conf.d/50-tidy-oled-steady.conf")
PW_PULSE = os.path.expanduser("~/.config/pipewire/pipewire-pulse.conf.d/50-tidy-oled-steady.conf")


def _run(*c, timeout=6):
    try: return subprocess.run(list(c), capture_output=True, text=True, timeout=timeout).stdout
    except Exception: return ""


def output():
    """("bluetooth" / "hdmi" / "usb" / "speaker" / "?", its name)"""
    out = _run("wpctl", "inspect", "@DEFAULT_AUDIO_SINK@")
    name = re.search(r'node\.name = "([^"]+)"', out); desc = re.search(r'node\.description = "([^"]+)"', out)
    n = (name.group(1) if name else "") + " " + (desc.group(1) if desc else "")
    kind = ("bluetooth" if "bluez" in n else "hdmi" if "hdmi" in n.lower() else "usb" if "usb" in n.lower()
            else "speaker" if n.strip() else "?")
    return kind, (desc.group(1) if desc else name.group(1) if name else "unknown")


def throttled():
    """What the Pi's firmware says: under-voltage / slowed down, now or since it started."""
    out = _run("vcgencmd", "get_throttled")
    m = re.search(r"0x([0-9a-fA-F]+)", out)
    if not m: return None
    v = int(m.group(1), 16)
    return {"undervolt_now": bool(v & 1), "slow_now": bool(v & 6), "undervolt_ever": bool(v & 0x10000),
            "slow_ever": bool(v & 0x60000), "hot_ever": bool(v & 0x80000)}


def temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f: return int(f.read()) / 1000
    except (OSError, ValueError): return None


def wifi_powersave():
    """True / False / None: Wi-Fi power saving (the Pi's radio naps between packets, and Bluetooth sound waits)."""
    out = _run("iw", "dev", "wlan0", "get", "power_save")
    if "on" in out.lower(): return True
    if "off" in out.lower(): return False
    return None


def wifi_ghz():
    """2.4 or 5 (the band the Wi-Fi is on), or None when it isn't connected."""
    m = re.search(r"freq:\s*(\d+)", _run("iw", "dev", "wlan0", "link"))
    if not m: return None
    return 5 if int(m.group(1)) >= 4900 else 2.4


def xruns():
    """Dropouts PipeWire has counted for the sound players (pw-top's ERR column), or None if it can't say."""
    if not shutil.which("pw-top"): return None
    out = _run("pw-top", "-b", "-n", "2", timeout=8)
    errs = 0; seen = False
    for line in out.splitlines():
        f = line.split()
        # S ID QUANT RATE WAIT BUSY W/Q B/Q ERR FORMAT NAME: ERR is the 9th
        if len(f) >= 10 and any(k in line for k in ("mpv", "mpg123", "ffplay", "fluidsynth", "FluidSynth", "bluez", "alsa")):
            try: errs = max(errs, int(f[8])); seen = True
            except (ValueError, IndexError): pass
    return errs if seen else None


def steady_on():
    return os.path.exists(PW_CONF)


class SoundCheck:
    """Shows what it found (worst first); Enter puts the fixes in; Esc: back."""
    name, title = "soundcheck", "Sound check"
    no_score = True

    def __init__(self):
        self.over = False; self.score = 0; self.top = 0; self.lines = [("Looking...", False)]; self.fixes = []; self.msg = ""
        self.busy = True; threading.Thread(target=self.check, daemon=True).start()

    def check(self):
        self.busy = True; L = []; fixes = []
        kind, nm = output()
        L.append(("Sound to: %s" % {"bluetooth": "Bluetooth", "hdmi": "HDMI", "usb": "USB",
                                    "speaker": "speaker", "?": "?"}[kind], False))
        t = throttled()
        if t:
            if t["undervolt_now"] or t["undervolt_ever"]:
                L.append(("! Low power seen: use the", True)); L.append(("  official 5.1V supply", True))
            if t["slow_now"] or t["hot_ever"] or t["slow_ever"]:
                L.append(("! The Pi slowed itself", True)); L.append(("  (heat or low power)", True))
        gov = _run("cat", "/sys/devices/system/cpu/cpufreq/policy0/scaling_governor").strip()
        if gov: L.append(("CPU: " + ("full speed" if gov == "performance" else gov), False))
        c = temp()
        if c is not None: L.append(("CPU %d C%s" % (c, "  (hot!)" if c >= 75 else ""), c >= 75))
        ps = wifi_powersave(); band = wifi_ghz()
        if band: L.append(("Wi-Fi on %s GHz%s" % (band, ": good" if band == 5 else ""), False))
        if kind == "bluetooth" and band == 2.4:              # 2.4 GHz Wi-Fi shares the airwaves with Bluetooth
            L.append(("! 2.4GHz Wi-Fi + Bluetooth", True)); L.append(("  share the air: use 5GHz", True))
        if kind == "bluetooth" and ps and band != 5:
            L.append(("! Wi-Fi power save is on", True)); fixes.append("wifi")
        elif ps is False: L.append(("Wi-Fi power save: off", False))
        x = xruns()
        if x: L.append(("! %d sound dropouts" % x, True))
        if not steady_on():
            L.append(("Sound buffer: small", kind == "bluetooth")); fixes.append("steady")
        else:
            L.append(("Sound buffer: steady", False))
        if kind == "bluetooth":
            L.append(("Tip: a USB mouse/keys", False)); L.append(("  keeps Bluetooth free", False))
        L = L[:1] + sorted(L[1:], key=lambda l: not l[1])   # where the sound goes, then the problems first
        self.lines = L; self.top = 0; self.fixes = fixes; self.busy = False

    def fix(self):
        self.busy = True; done = []
        if "steady" in self.fixes:
            # a steadier PipeWire for everything: a bigger smallest buffer (set for the whole sound system, so it
            # doesn't fight the players the way a forced per-song buffer did)
            try:
                # (and it plays 44.1 kHz songs at 44.1 kHz, so MP3s aren't resampled on the way)
                for p, body in ((PW_CONF, "context.properties = {\n    default.clock.min-quantum = 1024\n"
                                          "    default.clock.quantum = 1024\n"
                                          "    default.clock.allowed-rates = [ 44100 48000 ]\n}\n"),
                                (PW_PULSE, "pulse.properties = {\n    pulse.min.req = 1024/48000\n"
                                           "    pulse.min.quantum = 1024/48000\n}\n")):
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p, "w") as f: f.write("# Tidy OLED's Sound check: a steadier sound buffer\n" + body)
                _run("systemctl", "--user", "restart", "pipewire", "pipewire-pulse", "wireplumber", timeout=20)
                done.append("buffer")
            except OSError as e:
                self.msg = str(e)[:30]
        if "wifi" in self.fixes:                      # Wi-Fi power saving off, kept (NetworkManager: 2 = off)
            out = _run("nmcli", "-t", "-f", "NAME,TYPE,DEVICE", "connection", "show", "--active")
            for line in out.splitlines():
                f = line.split(":")
                if len(f) >= 3 and "wireless" in f[1]:
                    _run("nmcli", "connection", "modify", f[0], "802-11-wireless.powersave", "2")
                    _run("nmcli", "connection", "up", f[0], timeout=30)
                    done.append("wifi")
        self.msg = ("FIXED: " + " + ".join(done).upper()) if done else (self.msg or "NOTHING TO FIX")
        self.check()

    def chars(self, cs):
        if "\r" in cs and not self.busy and self.fixes: threading.Thread(target=self.fix, daemon=True).start()
        if "r" in "".join(cs).lower() and not self.busy: threading.Thread(target=self.check, daemon=True).start()

    def update(self, dt, presses, held):
        if "down" in presses: self.top = min(max(0, len(self.lines) - 5), self.top + 1)
        if "up" in presses: self.top = max(0, self.top - 1)
        if "fire" in presses and not self.busy and self.fixes: threading.Thread(target=self.fix, daemon=True).start()

    def draw(self, g, best):
        g.set_font("f4x6"); g.text(0, 5, "SOUND CHECK"); g.hline(0, 7, 128)
        g.set_font("f5x7")
        for i, (t, bad) in enumerate(self.lines[self.top:self.top + 5]):
            g.text(0, 15 + i * 8, t[:25])
        g.set_font("f4x6")
        if self.top > 0: g.text(122, 13, "^")
        if self.top + 5 < len(self.lines): g.text(122, 46, "v")
        g.set_font("f4x6")
        if self.busy: g.text(0, 56, "WORKING...")
        elif self.msg: g.text(0, 56, self.msg[:31])
        elif self.fixes: g.text(0, 56, "ENTER: FIX " + " + ".join(self.fixes).upper())
        else: g.text(0, 56, "ALL LOOKS GOOD")
        g.text(0, 63, "UP/DN MORE  R AGAIN  ESC BACK")
