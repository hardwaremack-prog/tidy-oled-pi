# The Pi 5's CPU fan (Apps > Utilities > CPU fan, and the remote): the 4-pin fan plug that SunFounder's Pironman 5 tower
# cooler uses. The Pi runs this fan itself and leaves it off below 50C. Here you can keep it going at a minimum speed,
# start it sooner, and test it. Reading needs no rights; changes go through /usr/local/sbin/tidy-oled-fan.
import glob, math, os, subprocess, threading, time

HELPER = "/usr/local/sbin/tidy-oled-fan"
SYS, DT = "/sys", "/proc/device-tree"
CONFIGS = ("/boot/firmware/config.txt", "/boot/config.txt")
LEVELS = ("AUTO", "LOW", "MEDIUM", "HIGH", "FULL")


def _read(p):
    try:
        with open(p) as f: return f.read().replace("\0", " ").strip()
    except (OSError, UnicodeDecodeError): return ""


def _int(s):
    try: return int(s)
    except ValueError: return None


class Fan:
    def __init__(self, get, put):
        """get() / put(n): the minimum speed that's kept in the settings (0 automatic - 4 full)."""
        self.get = get; self.put = put; self.err = ""; self.testing = 0.0; self.result = ""; self.reboot = False
        self.pi5 = "bcm2712" in _read(DT + "/compatible") and "Pi 500" not in _read(DT + "/model")
        self.dev = None; self.lock = threading.Lock(); self.tries = 0

    def device(self):
        if self.dev is None and self.pi5:
            for d in glob.glob(SYS + "/class/thermal/cooling_device*"):
                if _read(d + "/type") == "pwm-fan": self.dev = d
        return self.dev

    def rpm(self):
        for p in glob.glob(SYS + "/devices/platform/cooling_fan/hwmon/*/fan1_input"):
            return _int(_read(p))
        return None

    def starts_at(self):
        """The temperature (C) where the Pi starts the fan by itself."""
        t = []
        for ty in glob.glob(SYS + "/class/thermal/thermal_zone0/trip_point_*_type"):
            if _read(ty) == "active":
                v = _int(_read(ty[:-5] + "_temp"))
                if v: t.append(v // 1000)
        return min(t) if t else 50

    @staticmethod
    def early():
        """Are our "start at 40C" lines in config.txt?"""
        for c in CONFIGS:
            if os.path.exists(c): return "# >>> Tidy OLED fan >>>" in _read(c)
        return False

    def state(self):
        d = self.device(); t = _int(_read(SYS + "/class/thermal/thermal_zone0/temp"))
        return {"pi5": self.pi5, "found": bool(d), "level": self.get(), "now": (_int(_read(d + "/cur_state")) or 0) if d else 0,
                "rpm": self.rpm(), "temp": round(t / 1000) if t is not None else None, "starts": self.starts_at(),
                "early": self.early(), "testing": self.testing > time.time(), "reboot": self.reboot, "say": ""}

    def status(self):
        s = self.state(); s["say"] = self.say(s); return s

    def say(self, s):
        """One short line: what's going on, and what to do about it."""
        if not s["pi5"]: return "NO PI 5 FAN PLUG ON THIS PI"
        if s["testing"]: return "TEST: FULL SPEED, LOOK AT IT"
        if s["reboot"]: return "REBOOT THE PI TO FINISH"
        if self.err: return self.err
        if self.result: return self.result
        if not s["found"]: return "REBOOT AGAIN, OR CHECK PLUG" if s["early"] else "PI HASN'T FOUND IT: E, REBOOT"
        if s["rpm"]: return "SPINNING"
        if s["now"]: return "ON BUT NOT TURNING: CHECK PLUG"
        return "OFF: COOL. STARTS AT %dC" % s["starts"]

    def run(self, *a):
        with self.lock:
            try: r = subprocess.run(["sudo", "-n", HELPER, *a], capture_output=True, text=True, timeout=25)
            except Exception as e: self.err = e.__class__.__name__.upper(); return False
            self.err = "" if r.returncode == 0 else ("RUN INSTALL.SH AGAIN" if "sudo" in r.stderr else r.stderr.strip()[:31].upper() or "IT DIDN'T WORK")
            return r.returncode == 0

    def _bg(self, f): threading.Thread(target=f, daemon=True).start()

    def set(self, n):
        n = max(0, min(4, int(n)))
        self.put(n); self.result = ""; self.tries = 0
        if self.device(): self._bg(lambda: self.run("level", str(self.get())))

    def toggle_early(self):
        if not self.pi5: return
        def go():
            if self.run("stock" if self.early() else "early"): self.reboot = True
        self._bg(go)

    def test(self):
        if not self.pi5 or self.testing > time.time(): return
        self.testing = time.time() + 7; self.result = ""
        def go():
            best = [0]
            def watch():
                while self.testing > time.time(): best[0] = max(best[0], self.rpm() or 0); time.sleep(0.5)
            before = self.rpm(); self._bg(watch); ok = self.run("test"); self.testing = 0.0
            if ok:
                if before is None: self.result = "DID IT SPIN? IF NOT: CHECK PLUG"
                else: self.result = "FAN WORKS: %d RPM" % best[0] if best[0] else "DIDN'T TURN: CHECK THE PLUG"
            if self.get() and self.device(): self.run("level", str(self.get()))
        self._bg(go)

    def keep(self):
        """Every few seconds: the Pi sets the fan whenever the temperature crosses a step, so put the minimum back."""
        if self.testing > time.time() or not self.get() or not self.device() or self.tries >= 5: return
        if (_int(_read(self.dev + "/cur_state")) or 0) < self.get():
            self.tries = 0 if self.run("level", str(self.get())) else self.tries + 1

    def loop(self):
        while True:
            try: self.keep()
            except Exception as e: print("[tidy-oled] fan: %s" % e, flush=True)
            time.sleep(3)


class FanView:
    """Left / Right: the speed. Space: test. E: start at 40C. Esc: back."""
    name, title = "cpufan", "CPU fan"
    no_score = True

    def __init__(self, fan):
        self.fan = fan; self.over = False; self.score = 0; self.at = 0; self.angle = 0.0; self.ask = 0; self.s = fan.status()

    def chars(self, cs):
        if "e" in "".join(cs).lower() and self.s["pi5"]:
            if self.ask > 0: self.ask = 0; self.fan.toggle_early()
            else: self.ask = 5

    def update(self, dt, presses, held):
        self.at += dt; self.ask = max(0, self.ask - dt)
        if self.s["pi5"]:
            n = self.s["level"]
            if "right" in presses or "up" in presses: n = min(4, n + 1)
            if "left" in presses or "down" in presses: n = max(0, n - 1)
            if n != self.s["level"]: self.fan.set(n); self.at = 1
            if "fire" in presses: self.fan.test(); self.at = 1
        if self.at >= 0.5: self.at = 0; self.s = self.fan.status()
        if self.s["rpm"]: self.angle += dt * (2 + self.s["rpm"] / 800)

    def draw(self, g, best):
        s = self.s
        g.set_font("f5x7"); g.text(0, 7, "CPU FAN")
        t = "%dC" % s["temp"] if s["temp"] is not None else "--"
        g.text(128 - g.width(t), 7, t); g.hline(0, 9, 128)
        g.circle(17, 28, 15); g.disc(17, 28, 2)       # the fan: it turns when the real one does
        for i in range(5):
            a = self.angle + i * 2 * math.pi / 5
            for k in (0, 0.22, 0.44):
                g.line(17 + 4 * math.cos(a), 28 + 4 * math.sin(a), 17 + 12 * math.cos(a + k), 28 + 12 * math.sin(a + k))
        g.set_font("helvB12"); g.text(40, 25, "%d" % s["rpm"] if s["rpm"] is not None else "--")
        w = g.width("%d" % s["rpm"] if s["rpm"] is not None else "--")
        g.set_font("f4x6"); g.text(43 + w, 25, "RPM")
        g.set_font("f5x7"); g.text(40, 36, "< %s >" % LEVELS[s["level"]])
        for i in range(4):                             # the speed it's running at now
            x = 40 + i * 12
            if i < s["now"]: g.box(x, 40, 10, 4)
            else: g.frame(x, 40, 10, 4)
        g.set_font("f4x6")
        if self.ask: say = "E AGAIN: " + ("BACK TO 50C START" if s["early"] else "START FAN AT 40C")
        else: say = s["say"]
        g.text(0, 55, say[:32]); g.text(0, 63, "<> SPEED SPC TEST E 40C ESC" if not s["early"] else "<> SPEED SPC TEST E 50C ESC")
