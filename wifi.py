# Wi-Fi on the OLED (Apps > Utilities > Wi-Fi): see the networks around, join one (typing its password on the
# Pi's keyboard), with NetworkManager (nmcli), as the Wi-Fi icon on the desktop does.
import re, shutil, subprocess, threading, time


def _split(line):                                     # nmcli -t: fields split by ":", with "\:" inside a field
    return [f.replace("\\:", ":").replace("\\\\", "\\") for f in re.split(r"(?<!\\):", line)]


def _nm(*args, timeout=20, stdin=None):
    try:
        r = subprocess.run(["nmcli"] + list(args), capture_output=True, text=True, timeout=timeout, input=stdin)
        return r.returncode, (r.stdout or ""), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 1, "", "took too long"
    except OSError as e:
        return 1, "", str(e)


class Wifi:
    def __init__(self):
        self.nets = []; self.cur = ""; self.ip = ""; self.busy = ""; self.msg = ""; self.at = 0

    def ok(self): return bool(shutil.which("nmcli"))

    def scan(self, rescan=True):
        if self.busy: return
        self.busy = "Looking for networks..."

        def go():
            code, out, err = _nm("-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                                 "--rescan", "yes" if rescan else "auto", timeout=25)
            best = {}
            for line in out.splitlines():
                f = _split(line)
                if len(f) < 4 or not f[1]: continue                 # (hidden networks have no name)
                try: sig = int(f[2])
                except ValueError: sig = 0
                n = {"ssid": f[1], "signal": sig, "secure": bool(f[3].strip() and f[3].strip() != "--"),
                     "in_use": f[0].strip() == "*"}
                old = best.get(n["ssid"])
                if not old or n["in_use"] or (sig > old["signal"] and not old["in_use"]): best[n["ssid"]] = n
            self.nets = sorted(best.values(), key=lambda n: (not n["in_use"], -n["signal"]))
            self.cur = next((n["ssid"] for n in self.nets if n["in_use"]), "")
            self.ip = self._ip()
            if code and not self.nets: self.msg = self._why(err)
            self.busy = ""; self.at = time.time()
        threading.Thread(target=go, daemon=True).start()

    @staticmethod
    def _ip():
        code, out, _ = _nm("-t", "-f", "IP4.ADDRESS", "device", "show", "wlan0", timeout=5)
        m = re.search(r"(\d+\.\d+\.\d+\.\d+)", out)
        return m.group(1) if m else ""

    @staticmethod
    def _why(err):
        e = err.lower()
        if "not authorized" in e or "insufficient" in e: return "Not allowed: run the installer again"
        if "secrets were required" in e or "802-1x" in e or "password" in e: return "Wrong password?"
        if "no network with ssid" in e: return "Network not found"
        if "radio" in e or "wifi is disabled" in e: return "Wi-Fi is switched off"
        return (err.splitlines() or ["Didn't work"])[-1][:60]

    def known(self, ssid):
        code, out, _ = _nm("-t", "-f", "NAME,TYPE", "connection", "show", timeout=8)
        for line in out.splitlines():
            f = _split(line)
            if len(f) >= 2 and f[0] == ssid and "wireless" in f[1]: return True
        return False

    def connect(self, ssid, password=None):
        if self.busy: return
        self.busy = "Joining %s..." % ssid; self.msg = ""

        def go():
            if password is None and self.known(ssid):
                code, out, err = _nm("--wait", "30", "connection", "up", "id", ssid, timeout=40)
            elif password:                                    # the password goes in on stdin, not the command line
                code, out, err = _nm("--ask", "--wait", "30", "device", "wifi", "connect", ssid, timeout=45,
                                     stdin=password + "\n")
            else:
                code, out, err = _nm("--wait", "30", "device", "wifi", "connect", ssid, timeout=40)
            self.msg = ("Joined %s" % ssid) if code == 0 else self._why(err or out)
            self.busy = ""; self.scan(rescan=False)
        threading.Thread(target=go, daemon=True).start()

    def radio_on(self):
        code, out, _ = _nm("radio", "wifi", timeout=5)
        return "enabled" in out


class WifiView:
    """The networks around, strongest first (the one you're on at the top). Up / down and Enter to join; a
    password is asked for when the network needs one and isn't saved yet. R looks again. Esc: back."""
    name, title = "wifi", "Wi-Fi"
    no_score = True; wants_text = True

    def __init__(self, wifi=None):
        self.w = wifi or Wifi(); self.over = False; self.score = 0; self.sel = 0; self.top = 0
        self.pw_for = None; self.pw = ""; self.show = False; self.t = 0.0
        if self.w.ok(): self.w.scan()

    def esc_stays(self): return self.pw_for is not None       # Esc while typing a password: back to the list

    def chars(self, cs):
        for c in cs:
            if self.pw_for is not None:                       # typing the password
                if c == "\x1b": self.pw_for = None; self.pw = ""
                elif c == "\r":
                    if len(self.pw) >= 8 or not self.pw: self.w.connect(self.pw_for, self.pw or None); self.pw_for = None; self.pw = ""
                    else: self.w.msg = "Wi-Fi passwords are 8 or more"
                elif c == "\b": self.pw = self.pw[:-1]
                elif c == "\t": self.show = not self.show
                elif len(c) == 1 and c.isprintable() and len(self.pw) < 63: self.pw += c
                continue
            if c in "rR": self.w.scan()
            elif c == "\r" and self.w.nets and not self.w.busy:
                n = self.w.nets[min(self.sel, len(self.w.nets) - 1)]
                if n["in_use"]: self.w.msg = "Already on %s" % n["ssid"]
                elif n["secure"] and not self.w.known(n["ssid"]): self.pw_for = n["ssid"]; self.pw = ""; self.show = False
                else: self.w.connect(n["ssid"])

    def update(self, dt, presses, held):
        self.t += dt
        if self.pw_for is None and self.w.nets:
            if "up" in presses: self.sel = max(0, self.sel - 1)
            if "down" in presses: self.sel = min(len(self.w.nets) - 1, self.sel + 1)
        if self.w.ok() and not self.w.busy and time.time() - self.w.at > 30: self.w.scan(rescan=False)

    @staticmethod
    def bars(g, x, y, sig):                           # 4 little signal bars
        for i in range(4):
            h = 2 + i * 2
            if sig >= (i + 1) * 22: g.box(x + i * 3, y + 8 - h, 2, h)
            else: g.px(x + i * 3, y + 7)

    @staticmethod
    def lock(g, x, y):
        g.frame(x, y + 3, 5, 4); g.px(x + 1, y + 1); g.px(x + 3, y + 1); g.hline(x + 1, y, 3); g.px(x + 1, y + 2); g.px(x + 3, y + 2)

    def draw(self, g, best):
        w = self.w
        g.set_font("f4x6")
        if w.cur:                                     # the network you're on, and your address on it
            ip = w.ip or ""; room = (127 - g.width(ip) - 6) // 4
            g.text(0, 5, ("WI-FI: " + w.cur)[:room]); g.text(127 - g.width(ip), 5, ip)
        else:
            g.text(0, 5, "WI-FI: NOT CONNECTED")
        g.hline(0, 7, 128)
        g.set_font("f5x7")
        if not w.ok():
            for i, t in enumerate(("NetworkManager (nmcli)", "isn't on this Pi, so", "join Wi-Fi from the", "desktop instead.")):
                g.text(0, 16 + i * 8, t)
        elif self.pw_for is not None:                 # the password page
            g.text(0, 16, "Password for"); g.text(0, 24, self.pw_for[:25])
            shown = self.pw if self.show else ("*" * max(0, len(self.pw) - 1) + self.pw[-1:]) if self.pw else ""
            tail = shown[-24:]
            g.frame(0, 30, 128, 11); g.text(2, 38, tail)
            if int(self.t * 2) % 2 == 0: g.box(2 + len(tail) * 5, 32, 4, 7)
            g.set_font("f4x6"); g.text(0, 46, "TAB: SHOW / HIDE" if len(self.pw) < 8 else "ENTER: JOIN")
        else:
            nets = w.nets
            if not nets:
                g.text(0, 18, w.busy or w.msg or "No networks found")
                if not w.busy: g.text(0, 28, "R: look again")
            self.sel = min(self.sel, max(0, len(nets) - 1))
            if self.sel < self.top: self.top = self.sel
            if self.sel >= self.top + 5: self.top = self.sel - 4
            for i, n in enumerate(nets[self.top:self.top + 5]):
                y = 9 + i * 8; k = self.top + i
                if k == self.sel: g.box(0, y, 128, 8); g.color = 0
                g.text(1, y + 7, ("*" if n["in_use"] else " ") + n["ssid"][:19])
                if n["secure"]: self.lock(g, 110, y)
                self.bars(g, 117, y - 1, n["signal"]); g.color = 1
        # the yellow strip
        g.set_font("f4x6")
        if w.busy: line1 = w.busy.upper()[:31]
        elif w.msg: line1 = w.msg.upper()[:31]
        elif self.pw_for is not None: line1 = "TYPE THE PASSWORD"
        else: line1 = "%d NETWORKS" % len(w.nets) if w.nets else ""
        g.text(0, 56, line1)
        g.text(0, 63, "ENTER JOIN  ESC BACK" if self.pw_for is not None else "ENTER JOIN  R SCAN  ESC BACK")
