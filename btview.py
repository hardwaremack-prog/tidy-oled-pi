# Tidy OLED: Bluetooth on the little screen (F4), so a mouse or keyboard can be paired with just the Pi's keyboard.
# It drives bluetoothctl (in a pseudo-terminal, the way it likes to be run) and reads what it says.
import os, pty, re, select, subprocess, threading, time

MAC = r"([0-9A-F]{2}(?::[0-9A-F]{2}){5})"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x01|\x02")


def ctl(*args, timeout=4):
    try:
        return subprocess.run(["bluetoothctl", *args], capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


class Bt:
    def __init__(self):
        self.dev = {}                                  # mac -> {"name", "rssi", "paired", "connected", "seen"}
        self.sel = None; self.msg = "Starting Bluetooth..."; self.msg_at = time.time()
        self.passkey = None; self.busy = None          # busy: (what, mac) while pairing / connecting
        self.dirty = True; self.alive = True; self.scanning = False; self.lock = threading.Lock()
        self.want_trust_connect = set()
        try:
            m, s = pty.openpty()
            self.p = subprocess.Popen(["bluetoothctl"], stdin=s, stdout=s, stderr=s, close_fds=True,
                                      env=dict(os.environ, TERM="dumb"))
            os.close(s); self.fd = m
        except OSError as e:
            self.alive = False; self.msg = "bluetoothctl not found (%s)" % e.__class__.__name__; return
        threading.Thread(target=self.reader, daemon=True).start()
        threading.Thread(target=self.status_loop, daemon=True).start()
        for c in ("power on", "agent KeyboardDisplay", "default-agent", "devices", "scan on"):
            self.send(c)
        self.scanning = True

    # ---- talking to bluetoothctl
    def send(self, cmd):
        try: os.write(self.fd, (cmd + "\n").encode())
        except OSError: self.alive = False

    def say(self, m):
        self.msg = m; self.msg_at = time.time(); self.dirty = True

    def reader(self):
        buf = ""
        while self.alive:
            try:
                r, _, _ = select.select([self.fd], [], [], 0.5)
                if not r: continue
                data = os.read(self.fd, 4096).decode("utf-8", "replace")
            except OSError:
                break
            if not data: break
            buf += data
            parts = re.split(r"[\r\n]+", buf); buf = parts.pop()
            for line in parts: self.line(ANSI.sub("", line))
            if re.search(r"\(yes/no\):\s*$", ANSI.sub("", buf)) or "Enter PIN code" in buf:   # questions end without a newline
                self.line(ANSI.sub("", buf)); buf = ""
        self.alive = False

    def line(self, l):
        l = l.strip()
        if not l: return
        with self.lock:
            m = re.search(r"\[NEW\] Device " + MAC + r" (.+)$", l) or re.search(r"^(?:\[[^\]]*\][#>]\s*)?Device " + MAC + r" (.+)$", l)
            if m:
                d = self.dev.setdefault(m.group(1), {"name": "", "rssi": -999, "paired": False, "connected": False})
                d["name"] = m.group(2).strip(); d["seen"] = time.time(); self.dirty = True; return
            m = re.search(r"\[DEL\] Device " + MAC, l)
            if m:
                d = self.dev.get(m.group(1))
                if d and not d["paired"]: self.dev.pop(m.group(1), None)
                self.dirty = True; return
            m = re.search(r"\[CHG\] Device " + MAC + r" (Name|Alias|RSSI|Connected|Paired): (.+)$", l)
            if m:
                d = self.dev.setdefault(m.group(1), {"name": "", "rssi": -999, "paired": False, "connected": False})
                k, v = m.group(2), m.group(3).strip(); d["seen"] = time.time()
                if k in ("Name", "Alias"): d["name"] = v
                elif k == "RSSI":
                    n = re.search(r"-?\d+", v.split("(")[-1]); d["rssi"] = int(n.group(0)) if n else d["rssi"]
                elif k == "Connected": d["connected"] = v.startswith("yes")
                elif k == "Paired": d["paired"] = v.startswith("yes")
                self.dirty = True; return
        if "Pairing successful" in l:
            mac = self.busy[1] if self.busy else None
            self.say("Paired. Connecting...")
            if mac: self.send("trust " + mac); self.send("connect " + mac); self.busy = ("connect", mac)
            self.passkey = None
        elif "Failed to pair" in l or "AuthenticationFailed" in l or "AuthenticationCanceled" in l:
            self.busy = None; self.passkey = None
            self.say("Pairing failed. Put it in pairing mode and press Enter again")
        elif "AlreadyExists" in l:
            mac = self.busy[1] if self.busy else None
            if mac: self.send("trust " + mac); self.send("connect " + mac); self.busy = ("connect", mac)
        elif "Connection successful" in l:
            self.busy = None; self.say("Connected!")
        elif "Failed to connect" in l:
            self.busy = None; self.say("Couldn't connect. Is it switched on and close by?")
        elif "Successful disconnected" in l or "Successfully disconnected" in l:
            self.busy = None; self.say("Disconnected")
        elif "Device has been removed" in l:
            self.say("Forgotten")
        elif "org.bluez.Error.Blocked" in l or "rfkill" in l.lower():
            self.say("Bluetooth is switched off (blocked). Turn it on from the desktop")
        elif "No default controller" in l:
            self.say("No Bluetooth on this Pi was found")
        elif "Discovery started" in l:
            self.scanning = True; self.say("Scanning... put your device in pairing mode")
        elif "Discovery stopped" in l:
            self.scanning = False; self.dirty = True
        elif re.search(r"Passkey: (\d{6})", l) or re.search(r"Confirm passkey (\d{6})", l):
            k = re.search(r"(\d{6})", l).group(1); self.passkey = k
            self.say("Type %s then Enter on the new keyboard" % k)
            if "Confirm passkey" in l: self.send("yes")
        elif "Enter PIN code" in l:
            self.passkey = "0000"; self.send("0000"); self.say("Type 0000 then Enter on the new keyboard")
        elif "Authorize service" in l or "Request authorization" in l or ("(yes/no)" in l and "agent" in l.lower()):
            self.send("yes")

    def status_loop(self):                             # paired / connected, every couple of seconds
        while self.alive:
            p = ctl("devices", "Paired"); c = ctl("devices", "Connected")
            if "Invalid" in p or not p.strip().startswith("Device") and "paired-devices" not in p:
                p2 = ctl("paired-devices")
                if p2.strip(): p = p2
            pm = set(re.findall(r"Device " + MAC, p)); cm = set(re.findall(r"Device " + MAC, c))
            with self.lock:
                for mac, name in re.findall(r"Device " + MAC + r" (.+)", p + "\n" + c):
                    d = self.dev.setdefault(mac, {"name": name.strip(), "rssi": -999, "paired": False, "connected": False})
                    if not d["name"]: d["name"] = name.strip()
                for mac, d in self.dev.items():
                    np, nc = mac in pm, mac in cm
                    if (np, nc) != (d["paired"], d["connected"]): d["paired"], d["connected"] = np, nc; self.dirty = True
            time.sleep(2)

    # ---- what's shown, and what the keys do
    def listing(self):
        with self.lock:
            items = [(m, d) for m, d in self.dev.items()
                     if d["name"] and not re.fullmatch(r"[0-9A-F]{2}(-[0-9A-F]{2}){5}", d["name"])]
        items.sort(key=lambda it: (not it[1]["connected"], not it[1]["paired"], -it[1]["rssi"], it[1]["name"].lower()))
        return items

    def selected(self):
        items = self.listing()
        if not items: return None, None
        macs = [m for m, _ in items]
        if self.sel not in macs: self.sel = macs[0]
        return self.sel, dict(items)[self.sel]

    def move(self, step):
        items = self.listing()
        if not items: return
        macs = [m for m, _ in items]
        i = macs.index(self.sel) if self.sel in macs else 0
        self.sel = macs[max(0, min(len(macs) - 1, i + step))]; self.dirty = True

    def act(self, mac=None):
        if mac is None: mac, d = self.selected()
        else: d = self.dev.get(mac)
        if not mac or not d: return
        name = d["name"][:20]
        if d["connected"]:
            self.send("disconnect " + mac); self.busy = ("disconnect", mac); self.say("Disconnecting " + name + "...")
        elif d["paired"]:
            self.send("connect " + mac); self.busy = ("connect", mac); self.say("Connecting " + name + "...")
        else:
            self.send("scan off")                      # (pairing goes better with the scan paused)
            self.send("pair " + mac); self.busy = ("pair", mac); self.say("Pairing " + name + "...")

    def connect(self, mac):
        self.send("connect " + mac); self.busy = ("connect", mac); self.say("Connecting...")

    def disconnect(self, mac):
        self.send("disconnect " + mac); self.busy = ("disconnect", mac); self.say("Disconnecting...")

    def pair(self, mac):
        d = self.dev.get(mac)
        if d and d["paired"]: return self.connect(mac)
        self.send("scan off"); self.send("pair " + mac); self.busy = ("pair", mac); self.say("Pairing...")

    def remove(self, mac=None):
        if mac is None: mac, _ = self.selected()
        if mac:
            self.send("remove " + mac); self.say("Forgetting...")
            with self.lock:
                if mac in self.dev: self.dev[mac]["paired"] = self.dev[mac]["connected"] = False

    def rescan(self):
        self.send("scan off"); self.send("scan on"); self.say("Scanning... put your device in pairing mode")

    def close(self):
        if not self.alive: return
        for c in ("scan off", "quit"): self.send(c)
        time.sleep(0.2)
        try: self.p.kill()
        except Exception: pass
        try: os.close(self.fd)
        except OSError: pass
        self.alive = False

    def state(self):
        return {"msg": self.msg, "passkey": self.passkey, "scanning": self.scanning, "sel": self.sel,
                "busy": self.busy[1] if self.busy else None,
                "devices": [{"mac": m, "name": d["name"], "rssi": d["rssi"], "paired": d["paired"],
                             "connected": d["connected"]} for m, d in self.listing()]}

    def draw(self, g, blink):
        g.box(0, 0, 128, 8); g.color = 0; g.set_font("f4x6")
        g.text(2, 6, "BLUETOOTH"); r = "SCANNING" if self.scanning else ""; g.text(126 - g.width(r), 6, r); g.color = 1
        if self.passkey:                               # a keyboard's code, big
            g.set_font("f5x7"); g.centre(20, "TYPE ON THE NEW KEYBOARD:")
            g.set_font("logi32")
            if g.width(self.passkey) > 128: g.set_font("helvB18")
            g.centre(54, self.passkey)
            g.set_font("f4x6"); g.centre(63, "THEN ENTER")
            self.dirty = False; return
        items = self.listing(); sel, _ = self.selected()
        g.set_font("f5x7")
        if not items:
            g.centre(28, "Looking for devices..."); g.set_font("f4x6"); g.centre(38, "PUT THE MOUSE IN PAIRING MODE")
        else:
            macs = [m for m, _ in items]; i = macs.index(sel) if sel in macs else 0
            top = max(0, min(i - 2, len(items) - 5))
            for row, (mac, d) in enumerate(items[top:top + 5]):
                y = 17 + row * 8
                tag = "C" if d["connected"] else "P" if d["paired"] else ""
                busy = self.busy and self.busy[1] == mac and blink
                if mac == sel:
                    g.box(0, y - 7, 128, 8); g.color = 0
                g.fit(2, y, d["name"], 118)
                if tag or busy: g.text(122, y, "*" if busy else tag)
                g.color = 1
        g.set_font("f4x6")
        hint = self.msg if time.time() - self.msg_at < 10 or self.busy else "ENTER PAIR  DEL FORGET  R SCAN  F4 EXIT"
        w = g.width(hint)
        if w <= 128:
            g.centre(63, hint)
        else:                                          # too long: it slides along, round and round
            span = w + 30; off = int((time.time() - self.msg_at) * 30) % span
            g.text(-off, 63, hint); g.text(span - off, 63, hint)
            self.dirty = True
        self.dirty = self.dirty and w > 128
