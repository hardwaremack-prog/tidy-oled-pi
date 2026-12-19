# The lights and the two rear fans of SunFounder's Pironman 5 cases (Apps > Utilities > Case lights + fans, and the remote).
# The case's board has WS2812 lights on GPIO10 (SPI), and both rear fans together on GPIO6. The fans' own lights are on GPIO5
# (Pironman 5 MAX) and can only be on or off. Nothing here touches a pin until it's switched on, because on a Pi without
# the case something else may be wired there. Turning it on and off goes through /usr/local/sbin/tidy-oled-case.
import atexit, colorsys, fcntl, glob, math, os, re, shutil, struct, subprocess, tempfile, threading, time
from fan import SYS, DT, _read, _int

HELPER = "/usr/local/sbin/tidy-oled-case"
SPI = "/dev/spidev0.0"
FAN_PIN, FAN_LED_PIN, PWM_HZ = 6, 5, 50
COLORS = [("RED", "ff0000"), ("ORANGE", "ff5000"), ("YELLOW", "ffb400"), ("GREEN", "00ff00"), ("TEAL", "00ff80"), ("CYAN", "00c8ff"),
          ("BLUE", "0000ff"), ("PURPLE", "8000ff"), ("PINK", "ff0080"), ("WHITE", "ffffff"), ("WARM", "ff9040")]
EFFECTS = ("steady", "breathe", "rainbow", "off")
FANS = ("auto", "0", "40", "60", "80", "100")         # below about 40% this kind of fan may not start
DEFAULTS = {"on": False, "color": "00c8ff", "effect": "steady", "bright": 50, "fans": "auto", "fan_led": True, "leds": 4}
HOT, HOT_OFF = 75, 70                                 # full speed from here, whatever was picked


def check(c):
    """The settings with anything odd put right."""
    d = dict(DEFAULTS)
    if isinstance(c, dict):
        if re.fullmatch(r"[0-9a-f]{6}", str(c.get("color", "")).lower()): d["color"] = str(c["color"]).lower()
        if c.get("effect") in EFFECTS: d["effect"] = c["effect"]
        if str(c.get("fans")) in FANS: d["fans"] = str(c["fans"])
        for k, lo, hi in (("bright", 5, 100), ("leds", 1, 60)):
            try: d[k] = max(lo, min(hi, int(c.get(k, d[k]))))
            except (TypeError, ValueError): pass
        d["on"] = c.get("on") is True; d["fan_led"] = c.get("fan_led", True) is not False
    return d


def frame(c, t):
    """The colour of each light (r, g, b) at time t."""
    n, e = c["leds"], c["effect"]
    if e == "off": return [(0, 0, 0)] * n
    k = c["bright"] / 100
    if e == "rainbow":
        return [tuple(int(255 * k * v) for v in colorsys.hsv_to_rgb((t / 8 + i / max(n, 4)) % 1, 1, 1)) for i in range(n)]
    if e == "breathe": k *= 0.06 + 0.94 * (0.5 - 0.5 * math.cos(t * 2 * math.pi / 4))
    h = c["color"]
    return [tuple(int(int(h[i:i + 2], 16) * k) for i in (0, 2, 4))] * n


_BITS = [bytes(0xF0 if v >> b & 1 else 0xC0 for b in range(7, -1, -1)) for v in range(256)]


def encode(px):
    """WS2812 data as SPI bytes at 6.4 MHz: one byte for each bit (short pulse = 0, long = 1), green first, quiet before and after."""
    return bytes(64) + b"".join(_BITS[g] + _BITS[r] + _BITS[b] for r, g, b in px) + bytes(64)


def auto_speed(t, now):
    """Rear fans by temperature: off when cool, 40% at 50C up to 100% at 70C. Once on, they stay on down to 45C."""
    if t is None: return 100
    if t < (45 if now else 50): return 0
    return max(40, min(100, int(round(40 + (t - 50) * 3))))


class Lights:
    def __init__(self):
        self.fd = os.open(SPI, os.O_RDWR)
        try:
            fcntl.ioctl(self.fd, 0x40016B01, struct.pack("B", 0))          # SPI mode 0
            fcntl.ioctl(self.fd, 0x40016B03, struct.pack("B", 8))          # 8 bits
            fcntl.ioctl(self.fd, 0x40046B04, struct.pack("I", 6400000))    # speed
        except OSError:
            os.close(self.fd); raise

    def show(self, px): os.write(self.fd, encode(px))
    def close(self): os.close(self.fd)


def load_lgpio():
    """The GPIO library. It puts a small pipe (.lgd-nfy0) in its work folder and goes there. In /tmp, one left by another
    program (Pironman Pilot, SunFounder's, anything run as root) stops it with "No such file", so it gets its own folder."""
    if "d" not in LG:
        LG["d"] = tempfile.mkdtemp(prefix="tidy-oled-gpio-"); atexit.register(shutil.rmtree, LG["d"], True)
    os.environ["LG_WD"] = LG["d"]; here = os.getcwd()
    try:
        import lgpio
        return lgpio
    finally: os.chdir(here)


LG = {}


class Fans:
    def __init__(self):
        lgpio = load_lgpio()
        self.lg = lgpio; self.last = None; self.led = None
        chip = next((int(re.search(r"\d+$", d).group()) for d in sorted(glob.glob(SYS + "/bus/gpio/devices/gpiochip*"))
                     if self._is_header(int(re.search(r"\d+$", d).group()))), None)
        if chip is None: raise OSError("NO PI 5 GPIO FOUND")
        self.h = lgpio.gpiochip_open(chip)
        try: lgpio.gpio_claim_output(self.h, FAN_PIN, 1)
        except Exception: lgpio.gpiochip_close(self.h); raise
        try: lgpio.gpio_claim_output(self.h, FAN_LED_PIN, 1); self.has_led = True
        except Exception: self.has_led = False        # (something else has GPIO5: leave it)

    def _is_header(self, n):
        try: h = self.lg.gpiochip_open(n)
        except Exception: return False
        try: return "rp1" in " ".join(str(x) for x in self.lg.gpio_get_chip_info(h)).lower()
        finally: self.lg.gpiochip_close(h)

    def speed(self, pct):
        if pct in (0, 100):
            if self.last not in (0, 100): self.lg.tx_pwm(self.h, FAN_PIN, 0, 0)
            self.lg.gpio_write(self.h, FAN_PIN, 1 if pct else 0)           # (each time: a pulse may still have been ending)
        elif pct != self.last: self.lg.tx_pwm(self.h, FAN_PIN, PWM_HZ, pct)
        self.last = pct

    def light(self, on):
        if self.has_led and on != self.led: self.lg.gpio_write(self.h, FAN_LED_PIN, 1 if on else 0); self.led = on

    def close(self):
        """Let go with the fans running: the safe way round."""
        try: self.speed(100); time.sleep(0.03); self.speed(100)
        finally: self.lg.gpiochip_close(self.h)


class Case:
    def __init__(self, get, put):
        """get() / put(dict): the settings that are kept."""
        self.get = lambda: check(get()); self._put = put
        self.pi5 = "bcm2712" in _read(DT + "/compatible") and "Pi 500" not in _read(DT + "/model")
        self.lights = self.fans = None; self.lerr = self.ferr = self.herr = ""; self.busy = False; self.now = 0; self.hot = False
        self.rival = False; self.rival_at = 0; self.wake = threading.Event(); self.lock = threading.RLock(); self.quit = False

    def temp(self):
        t = _int(_read(SYS + "/class/thermal/thermal_zone0/temp"))
        return t / 1000 if t is not None else None

    def set(self, **kw):
        c = dict(self.get(), **kw); c["on"] = self.get()["on"]      # (on and off only through switch)
        self._put(check(c)); self.wake.set()

    def switch(self, on):
        if not self.pi5 or self.busy: return
        self.busy = True; self.herr = ""
        def go():
            try:
                if not on: self._put(dict(self.get(), on=False)); self.release(dark=True)
                r = subprocess.run(["sudo", "-n", HELPER, "on" if on else "off"], capture_output=True, text=True, timeout=60)
                if r.returncode: self.herr = "RUN INSTALL.SH AGAIN" if "sudo" in r.stderr else (r.stderr.strip()[-31:].upper() or "IT DIDN'T WORK")
                elif on: self._put(dict(self.get(), on=True))
            except Exception as e: self.herr = e.__class__.__name__.upper()
            finally: self.rival_at = 0; self.busy = False; self.wake.set()
        threading.Thread(target=go, daemon=True).start()

    def release(self, dark=False):
        with self.lock:
            if self.lights:
                try:
                    if dark: self.lights.show([(0, 0, 0)] * self.get()["leds"])
                    self.lights.close()
                except OSError: pass
                self.lights = None
            if self.fans:
                try: self.fans.close()
                except Exception: pass
                self.fans = None
            self.now = 0

    def stop(self, dark=False):
        """Tidy OLED is stopping."""
        self.quit = True
        if self.lock.acquire(timeout=1): self.release(dark); self.lock.release()

    def status(self):
        c = self.get(); t = self.temp()
        s = dict(c, pi5=self.pi5, busy=self.busy, now=self.now, temp=round(t) if t is not None else None, colors=COLORS)
        s["say"] = self.say(c, t); return s

    def say(self, c, t):
        if not self.pi5: return "NEEDS A PI 5 IN A PIRONMAN CASE"
        if self.busy: return "ONE MOMENT..."
        if self.herr: return self.herr
        if not c["on"]: return "OFF"
        if self.rival: return "SUNFOUNDER'S APP IS ON: OFF, ON"
        if self.ferr or self.lerr: return self.ferr or self.lerr
        if self.hot: return "HOT: FANS AT FULL SPEED"
        return "REAR FANS %d%%" % self.now if self.now else "REAR FANS OFF"

    def check_rival(self):
        """SunFounder's own service drives the same pins, so both at once would fight."""
        if time.time() - self.rival_at < 20: return
        self.rival_at = time.time()
        try: self.rival = subprocess.run(["systemctl", "is-active", "--quiet", "pironman5.service"], timeout=5).returncode == 0
        except (OSError, subprocess.SubprocessError): self.rival = False

    def fan_step(self, c):
        t = self.temp(); self.hot = t is not None and t >= (HOT_OFF if self.hot else HOT)
        want = 100 if self.hot else auto_speed(t, self.now) if c["fans"] == "auto" else int(c["fans"])
        try:
            if not self.fans: self.fans = Fans(); self.now = 100       # (starts at full speed)
            self.fans.light(c["fan_led"])
            if want and not self.now and want < 100:                   # a push, so a slow fan really starts
                self.fans.speed(100); self.wake_fan = time.time() + 1; self.now = want; return
            if time.time() >= getattr(self, "wake_fan", 0): self.fans.speed(want)
            self.now = want; self.ferr = ""
        except ImportError: self.ferr = "FANS: RUN INSTALL.SH AGAIN"
        except Exception as e:
            self.ferr = "ANOTHER APP HAS THE FANS" if "busy" in str(e).lower() else "FANS: " + str(e)[:24].upper()
            if self.fans:
                try: self.fans.close()
                except Exception: pass
            self.fans = None; self.now = 0

    def light_step(self, c, t):
        try:
            if not self.lights: self.lights = Lights()
            self.lights.show(frame(c, t)); self.lerr = ""
        except FileNotFoundError: self.lerr = "REBOOT TO FINISH THE LIGHTS"
        except OSError as e:
            self.lerr = "LIGHTS: " + (e.strerror or "ERROR")[:22].upper()
            if self.lights:
                try: self.lights.close()
                except OSError: pass
            self.lights = None

    def loop(self):
        fan_at = light_at = 0
        while not self.quit:
            wait = 2.0
            try:
                c = self.get()
                if c["on"] and not self.busy:
                    self.check_rival(); changed = self.wake.is_set(); self.wake.clear(); n = time.monotonic()
                    if self.rival: self.release()
                    else:
                        moving = c["effect"] in ("breathe", "rainbow") and not self.lerr
                        with self.lock:
                            if self.quit or not self.get()["on"] or self.busy: continue
                            if changed or n - fan_at >= 1: self.fan_step(c); fan_at = n
                            if changed or moving or n - light_at >= 3: self.light_step(c, n); light_at = n
                        wait = 0.05 if moving else 0.5
                else: self.wake.clear()
            except Exception as e: print("[tidy-oled] case: %s" % e, flush=True)
            self.wake.wait(wait)


class CaseView:
    """Up / Down: which one. Left / Right: change it. Space: turn it all on or off (twice for off). Esc: back."""
    name, title = "case", "Case lights + fans"
    no_score = True
    ROWS = ("COLOR", "EFFECT", "BRIGHTNESS", "REAR FANS", "FAN LIGHTS")

    def __init__(self, case):
        self.c = case; self.over = False; self.score = 0; self.row = 0; self.at = 0; self.ask = 0; self.s = case.status()

    def chars(self, cs): pass

    def change(self, d):
        s = self.s
        if self.row == 0:
            i = next((k for k, (_, h) in enumerate(COLORS) if h == s["color"]), -1 if d > 0 else 0)
            kw = {"color": COLORS[(i + d) % len(COLORS)][1]}
            if s["effect"] in ("off", "rainbow"): kw["effect"] = "steady"        # so the colour shows
        elif self.row == 1: kw = {"effect": EFFECTS[(EFFECTS.index(s["effect"]) + d) % len(EFFECTS)]}
        elif self.row == 2: kw = {"bright": max(5, min(100, (s["bright"] + d * 10) // 10 * 10))}
        elif self.row == 3: kw = {"fans": FANS[max(0, min(len(FANS) - 1, FANS.index(s["fans"]) + d))]}
        else: kw = {"fan_led": not s["fan_led"]}
        self.c.set(**kw)

    def update(self, dt, presses, held):
        self.at += dt; self.ask = max(0, self.ask - dt)
        if self.s["on"]:
            if "up" in presses: self.row = (self.row - 1) % len(self.ROWS)
            if "down" in presses: self.row = (self.row + 1) % len(self.ROWS)
            d = ("right" in presses) - ("left" in presses)
            if d: self.change(d); self.at = 1
        if "fire" in presses and self.s["pi5"]:
            if not self.s["on"]: self.c.switch(True)
            elif self.ask > 0: self.ask = 0; self.c.switch(False)
            else: self.ask = 5
            self.at = 1
        if self.at >= 0.4: self.at = 0; self.s = self.c.status()

    def value(self, i):
        s = self.s
        if i == 0: return next((n for n, h in COLORS if h == s["color"]), "#" + s["color"].upper())
        if i == 1: return s["effect"].upper()
        if i == 2: return "%d%%" % s["bright"]
        if i == 3: return {"auto": "AUTO", "0": "OFF"}.get(s["fans"], s["fans"] + "%")
        return "ON" if s["fan_led"] else "OFF"

    def draw(self, g, best):
        s = self.s
        g.set_font("f5x7"); g.text(0, 7, "PIRONMAN CASE")
        t = "%dC" % s["temp"] if s["temp"] is not None else "--"
        g.text(128 - g.width(t), 7, t); g.hline(0, 9, 128)
        if not s["on"]:
            g.centre(22, "LIGHTS + REAR FANS")
            g.set_font("f4x6")
            g.centre(33, "FOR SUNFOUNDER PIRONMAN 5")
            g.centre(41, "TAKES OVER FROM ITS OWN APP")
            g.text(0, 55, "" if s["say"] == "OFF" else s["say"][:32]); g.text(0, 63, "SPACE TURN ON   ESC BACK" if s["pi5"] else "ESC BACK")
            return
        for i, n in enumerate(self.ROWS):
            y = 17 + i * 8; v = self.value(i)
            if i == self.row: g.box(0, y - 7, 128, 8); g.color = 0; v = "< %s >" % v
            g.text(2, y, n); g.text(126 - g.width(v), y, v); g.color = 1
        g.set_font("f4x6")
        g.text(0, 57, "SPACE AGAIN: TURN IT ALL OFF" if self.ask else s["say"][:32]); g.text(0, 63, "^v PICK <> CHANGE SPC OFF ESC")
