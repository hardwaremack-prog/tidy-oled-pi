#!/usr/bin/env python3
# Tidy OLED for Raspberry Pi -- the little 128x64 SSD1306 screen, drawn the way TidyOS and The Shelf draw it
# (their own U8g2 fonts and layouts, pixel for pixel): status, watch face, now playing with bouncing bars,
# the sunlit earth, news one headline at a time, today's affirmation, big clock, weather, the 4-day
# temperature graph, world times, color of the day, CPU temperature, messages (from The Shelf) and a stopwatch,
# plus the Pi's own: CPU speed against stock, power & voltage (and under-voltage warnings), every core's load
# with RAM and swap, network speed (it jumps to that page by itself when there's a burst of traffic), and the
# top processes by CPU and by RAM.
#
# Wiring (Pi 400 header on the back):  VCC -> pin 1 (3.3V)   SDA -> pin 3   SCL -> pin 5   GND -> pin 6
# Optional button (does what BOOT does on the boards): pin 11 (GPIO17) and pin 9 (GND)
#   tap once = hold this page (tap again to let them turn), tap twice = next page,
#   on the stopwatch page hold 1 s = start / stop, 3 s = reset.
# Without a button:  sudo systemctl kill -s USR1 tidy-oled  (next page)   -s USR2 (hold / let go)
#
# python3 tidy_oled.py              run on the screen
# python3 tidy_oled.py --preview D  draw every page as a picture into folder D (needs Pillow; no screen needed)

import configparser, json, math, os, re, signal, socket, subprocess, sys, threading, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:                                   # (older Python)
    ZoneInfo = None

VERSION = "2.24"
HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 128, 64

with open(os.path.join(HERE, "oled_data.json")) as f:
    DATA = json.load(f)
FONTS = DATA["fonts"]
WORLD_TOP, WORLD_BOTTOM = DATA["world"]["top"], DATA["world"]["bottom"]
WORLD = [bytes.fromhex(r) for r in DATA["world"]["rows"]]
COLOR_NAMES, COLOR_MEANINGS, AFFIRM = DATA["colors"], DATA["meanings"], DATA["affirm"]
sys.path.insert(0, HERE)
import games as GAMES_MOD                             # Snake, Blocks, Bricks, Missile Command
import sysview as SV                                  # the boot / shutdown screens and the terminal
import btview as BTV                                  # Bluetooth on the screen (F4)
import apps as APPS_MOD                               # the apps menu (Ctrl+Alt+A): Games, Utilities, MP3, MIDI, Pictures
import midi as MIDI                                   # the MIDI jukebox (songs dropped into the remote)
import fan as FAN_MOD                                 # the Pi 5 CPU fan (Utilities, the remote)
import pironman as CASE_MOD                           # the Pironman 5 case: its lights and rear fans
import aichat as AI_MOD                               # the AI chat (Utilities): the local AI the Task Manager installs
STATE_PATH = os.path.join(os.path.expanduser("~"), ".config", "tidy-oled", "state.json")

WDAY = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def ms():
    return int(time.monotonic() * 1000)


# ====================================================================== settings
CFG = configparser.ConfigParser()
CFG.read_dict({"screen": {"address": "0x3C", "bus": "1", "driver": "ssd1306", "flip": "no", "contrast": "255",
                          "sleep_minutes": "0", "button_gpio": "17"},
               "place": {"latitude": "", "longitude": "", "city": ""},
               "shelf": {"url": "http://127.0.0.1:8080"},
               "network": {"spike_kb": "500"},
               "pages": {"skip": ""},
               "stocks": {"symbols": "ANT, NVDA, AMD, AAPL, MSFT, GOOGL, AMZN, META, TSLA, .SPX, .DJI"},
               "remote": {"port": "8099", "listen": "127.0.0.1"},
               "midi": {"folder": "~/Music/MIDI", "soundfont": ""},
               "mp3": {"folder": "~/Music", "opus_bitrate": "32k", "full_speed_cpu": "yes"},
               "power": {"sensor": "auto", "shunt_ohms": "0.1"},
               "update": {"repo": "https://github.com/hardwaremack-prog/tidy-oled-pi", "branch": "main"},
               "care": {"pixel_shift": "yes", "shift_minutes": "3", "dim_minutes": "5", "dim_contrast": "30", "day_dim_contrast": "140",
                        "night": "dim", "night_start": "23:00", "night_end": "07:00"}})
for p in ("/etc/tidy-oled.ini", os.path.join(HERE, "tidy-oled.ini")):
    CFG.read(p)


# ====================================================================== a little U8g2 (as The Shelf's simulator)
class Canvas:
    def __init__(self):
        self.buf = bytearray(W * H)
        self.color = 1
        self.font = None
        self.moving = False

    def clear(self):
        self.buf[:] = bytes(W * H)

    def px(self, x, y):
        x = int(x); y = int(y)
        if 0 <= x < W and 0 <= y < H:
            self.buf[y * W + x] = self.color

    def hline(self, x, y, w):
        y = int(y)
        if not 0 <= y < H:
            return
        x = int(x); a = max(0, x); b = min(W, x + int(w))
        if b > a:
            self.buf[y * W + a:y * W + b] = bytes([self.color]) * (b - a)

    def vline(self, x, y, h):
        for i in range(int(h)):
            self.px(x, y + i)

    def box(self, x, y, w, h):
        for j in range(int(h)):
            self.hline(x, y + j, w)

    def frame(self, x, y, w, h):
        self.hline(x, y, w); self.hline(x, y + h - 1, w); self.vline(x, y, h); self.vline(x + w - 1, y, h)

    def line(self, x0, y0, x1, y1):
        x0, y0, x1, y1 = round(x0), round(y0), round(x1), round(y1)
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        e = dx + dy
        while True:
            self.px(x0, y0)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * e
            if e2 >= dy:
                e += dy; x0 += sx
            if e2 <= dx:
                e += dx; y0 += sy

    def circle(self, cx, cy, r):
        x, y, e = r, 0, 1 - r
        while x >= y:
            for a, b in ((x, y), (y, x), (-y, x), (-x, y), (-x, -y), (-y, -x), (y, -x), (x, -y)):
                self.px(cx + a, cy + b)
            y += 1
            if e < 0:
                e += 2 * y + 1
            else:
                x -= 1; e += 2 * (y - x) + 1

    def disc(self, cx, cy, r):
        x, y, e = r, 0, 1 - r
        while x >= y:
            self.hline(cx - x, cy + y, 2 * x + 1); self.hline(cx - x, cy - y, 2 * x + 1)
            self.hline(cx - y, cy + x, 2 * y + 1); self.hline(cx - y, cy - x, 2 * y + 1)
            y += 1
            if e < 0:
                e += 2 * y + 1
            else:
                x -= 1; e += 2 * (y - x) + 1

    def rframe(self, x, y, w, h, r):
        self.hline(x + r, y, w - 2 * r); self.hline(x + r, y + h - 1, w - 2 * r)
        self.vline(x, y + r, h - 2 * r); self.vline(x + w - 1, y + r, h - 2 * r)
        for a in range(0, 91, 6):
            c, s = math.cos(math.radians(a)) * r, math.sin(math.radians(a)) * r
            self.px(x + r - c, y + r - s); self.px(x + w - 1 - r + c, y + r - s)
            self.px(x + r - c, y + h - 1 - r + s); self.px(x + w - 1 - r + c, y + h - 1 - r + s)

    def triangle(self, x0, y0, x1, y1, x2, y2):
        ed = ((x0, y0, x1, y1), (x1, y1, x2, y2), (x2, y2, x0, y0))
        for y in range(min(y0, y1, y2), max(y0, y1, y2) + 1):
            xs = []
            for ax, ay, bx, by in ed:
                if ay <= y <= by or by <= y <= ay:
                    if ay == by:
                        xs += [ax, bx]
                    else:
                        xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
            if xs:
                a, b = round(min(xs)), round(max(xs))
                self.hline(a, y, b - a + 1)
        self.line(x0, y0, x1, y1); self.line(x1, y1, x2, y2); self.line(x2, y2, x0, y0)

    # ---- text, with the boards' fonts
    def set_font(self, name):
        self.font = FONTS.get(name)

    def _glyph(self, ch):
        c = ord(ch)
        if not (c in (0xB0, 0xB7) or 32 <= c <= 126):
            c = 63
        g = self.font["g"]
        return g.get(str(c)) or g.get("63")

    def width(self, s):
        if not self.font:
            return 0
        s = str(s); w = 0
        for i, ch in enumerate(s):
            g = self._glyph(ch)
            if not g:
                continue
            w += max(g[0], g[1] + g[2]) if i == len(s) - 1 else g[0]
        return w

    def text(self, x, y, s):
        if not self.font:
            return
        a = self.font["a"]
        for ch in str(s):
            g = self._glyph(ch)
            if not g:
                continue
            adv, xo, w, rows = g
            if x + xo + w >= 0 and x + xo < W:
                for r, bits in enumerate(rows):
                    if bits:
                        for i in range(w):
                            if (bits >> (w - 1 - i)) & 1:
                                self.px(x + xo + i, y - a + r)
            x += adv

    def centre(self, y, s):
        self.text((W - self.width(s)) // 2, y, s)

    def fit(self, x, y, s, max_w=W):
        s = str(s)
        while len(s) > 1 and self.width(s) > max_w - x:
            s = s[:-1]
        self.text(x, y, s)

    def deg(self, x, y_top, r):                       # a degree sign after text that ends at x
        self.circle(x + r + 1, y_top + r, r)
        return x + 2 * r + 3

    def to_ssd1306(self):                             # the screen's memory layout: 8 pages of 128 columns
        out = bytearray(1024); b = self.buf
        for p in range(8):
            base = p * 8 * W
            for x in range(W):
                v = 0
                for k in range(8):
                    if b[base + k * W + x]:
                        v |= 1 << k
                out[p * W + x] = v
        return out


g = Canvas()

# ---- helpers (as on The Shelf)
SCROLL = 30


def plain(s):
    s = str(s or "")
    s = re.sub("[‘’]", "'", s); s = re.sub("[“”]", '"', s)
    s = re.sub("[–—]", "-", s); s = s.replace("…", "...").replace(" ", " ").replace("&amp;", "&")
    return re.sub(r"[^\x20-\x7e]", "", s).strip()


def pass_ms(tw):
    return 0 if tw <= 128 else 1500 + (tw - 128) * 1000 // SCROLL + 1500


TICK = {"rev": False}                                 # news and stocks scroll the other way (Shift+F7; remembered)


def draw_pass(y, t, el, rev=False):                   # wait 1.5 s, slide until the end shows, wait 1.5 s
    tw = g.width(t)                                   # (rev: start at the end and slide back to the beginning)
    if tw <= 128:
        g.text((128 - tw) // 2, y, t); return
    g.moving = True
    off = 0 if el < 1500 else min((el - 1500) * SCROLL // 1000, tw - 128)
    g.text(-(tw - 128 - off) if rev else -off, y, t)


def draw_loop(y, t, el, rev=False, gap=40):           # round and round (the song name; the stocks)
    tw = g.width(t)
    if tw <= 128:
        g.text((128 - tw) // 2, y, t); return
    g.moving = True
    span = tw + gap
    off = 0 if el < 1500 else ((el - 1500) * SCROLL // 1000) % span
    if rev: off = (span - off) % span                 # gliding right instead of left
    g.text(-off, y, t); g.text(span - off, y, t)


def header(t):
    g.set_font("f5x7"); g.text((128 - g.width(t)) // 2, 7, t); g.hline(0, 10, 128)


def ampm(t):
    return "%d:%02d %s" % (t.hour % 12 or 12, t.minute, "AM" if t.hour < 12 else "PM")


def now_local():
    return datetime.now().astimezone()


def clock_ok():
    return time.time() > 1700000000


def wd(t):                                            # Python Monday=0 -> Sunday=0
    return WDAY[(t.weekday() + 1) % 7]


# ====================================================================== what the screen shows (filled in the background)
class State:
    lock = threading.Lock()
    host = socket.gethostname()
    model = "PI"
    ip = ""
    ssid = ""
    rssi = None
    wired = False
    st_total = 0
    st_used = 0
    st_kind = "SD"
    ram_free = 0
    cpu_pct = 0
    cpu_mhz = 0
    temp_c = 0.0
    song = ""
    unread = 0
    wx = None                                        # dict: temp, code, hi, lo, lat, lon, city
    temps = []                                       # last 4 days, every 3 h, newest last
    city_t = None                                    # Moscow, Los Angeles, Tokyo
    news = []
    stocks = []                                      # (name, last, change %), as TidyOS: CNBC, every 5 minutes
    # 1.1: speed, power, cores, network, top processes
    cores = []                                       # % per core
    load = (0.0, 0.0, 0.0)
    ram_total = 0
    swap_total = 0
    swap_free = 0
    stock_mhz = 0
    max_mhz = 0
    governor = ""
    volts_core = None
    volts_sdram = None
    watts = None                                     # Pi 5 / 500 only (the power chip can be read)
    volts_in = None
    watts_est = None                                 # no way to measure it (Pi 400 / 4): worked out from the CPU
    sensor = None                                    # an INA219 / INA226 on the I2C pins: {"name", "v", "a", "w"}
    throttled = None
    net_if = ""
    rx = 0                                           # bytes a second now
    tx = 0
    rx_hist = []                                     # the last 60 seconds
    tx_hist = []
    rx_total = 0
    tx_total = 0
    top_cpu = []                                     # (name, %)
    top_ram = []                                     # (name, bytes)
    procs = 0


S = State()


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def fetch_json(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "tidy-oled/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def model_name():
    m = read("/proc/device-tree/model").replace("\x00", "")
    k = re.search(r"Raspberry Pi (\d+|Zero 2 W|Zero W|Zero|Compute Module \d+)", m)
    if not k:
        return "PI"
    s = k.group(1)
    return "PI " + ("CM" + s.split()[-1] if s.startswith("Compute") else s.upper())


_cpu_prev = None
_core_prev = {}
_net_prev = None
_proc_prev = {}
_proc_at = 0.0
CLK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096


def stock_mhz():
    """What the Pi runs at out of the box (not what it's set to)."""
    m = read("/proc/device-tree/model").replace("\x00", "")
    if "Pi 500" in m or "Pi 5" in m: return 2400
    if "Pi 400" in m: return 1800
    if "Compute Module 4" in m: return 1500
    if "Pi 4" in m:
        r = re.search(r"Rev 1\.(\d+)", m)
        return 1800 if r and int(r.group(1)) >= 4 else 1500
    if "Pi 3 Model B Plus" in m or "Pi 3 Model A Plus" in m: return 1400
    if "Pi 3" in m: return 1200
    if "Zero 2" in m: return 1000
    return int(read("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq", "0") or 0) // 1000


def vcgen(*a):
    return run(["vcgencmd"] + list(a), 2)


def read_power():
    v = re.search(r"([\d.]+)V", vcgen("measure_volts", "core"))
    S.volts_core = float(v.group(1)) if v else None
    v = re.search(r"([\d.]+)V", vcgen("measure_volts", "sdram_c"))
    S.volts_sdram = float(v.group(1)) if v else None
    t = re.search(r"0x([0-9a-fA-F]+)", vcgen("get_throttled"))
    S.throttled = int(t.group(1), 16) if t else None
    adc = vcgen("pmic_read_adc")                      # Pi 5 / 500: every rail's current and voltage
    if "current" in adc:
        amps = dict(re.findall(r"(\w+)_A current\(\d+\)=([\d.]+)A", adc))
        volts = dict(re.findall(r"(\w+)_V volt\(\d+\)=([\d.]+)V", adc))
        S.watts = sum(float(amps[k]) * float(volts[k]) for k in amps if k in volts)
        S.volts_in = float(volts["EXT5V"]) if "EXT5V" in volts else None
        return
    read_sensor()
    # no way to measure it here: work it out from how busy and how fast the CPU is (the model's typical draw)
    idle, full = POWER_MODEL.get(S.model, (2.5, 6.0))
    stock = S.stock_mhz or S.cpu_mhz or 1
    S.watts_est = idle + (full - idle) * min(1.0, S.cpu_pct / 100.0) * min(1.4, (S.cpu_mhz or stock) / stock)


POWER_MODEL = {"PI 400": (2.7, 5.9), "PI 4": (2.7, 6.4), "PI 3": (1.4, 3.7), "PI 3B+": (1.9, 5.1),
               "PI ZERO 2 W": (0.6, 2.0), "PI CM4": (2.3, 6.0)}   # watts: idle, all four cores flat out
_SENSOR = {"bus": None, "addr": None, "kind": None, "next": 0.0}


def _word(bus, addr, reg):                            # INA chips send the high byte first
    v = bus.read_word_data(addr, reg)
    return ((v & 0xFF) << 8) | (v >> 8)


def read_sensor():
    """An INA219 / INA226 power sensor in the 5V line, on the same I2C pins as the screen: real volts, amps, watts."""
    if CFG["power"]["sensor"].strip().lower() in ("no", "off", "none"): return
    try:
        from smbus2 import SMBus
    except ImportError:
        return
    if _SENSOR["addr"] is None:                       # look for one now and then (it might be added later)
        if time.time() < _SENSOR["next"]: return
        _SENSOR["next"] = time.time() + 60
        try:
            bus = _SENSOR["bus"] or SMBus(int(CFG["screen"]["bus"])); _SENSOR["bus"] = bus
        except Exception:
            return
        for a in range(0x40, 0x50):
            try:
                if _word(bus, a, 0xFE) == 0x5449 and (_word(bus, a, 0xFF) >> 4) == 0x226:
                    _SENSOR.update(addr=a, kind="INA226"); break
                if _word(bus, a, 0x00) in (0x399F, 0x3FFF, 0x199F):
                    _SENSOR.update(addr=a, kind="INA219"); break
            except Exception:
                continue
        if _SENSOR["addr"] is None: return
        print("[tidy-oled] power sensor: %s at 0x%02X" % (_SENSOR["kind"], _SENSOR["addr"]), file=sys.stderr)
    bus, a = _SENSOR["bus"], _SENSOR["addr"]
    try:
        ohms = max(0.001, float(CFG["power"]["shunt_ohms"] or 0.1))
        sh = _word(bus, a, 0x01); sh = sh - 0x10000 if sh & 0x8000 else sh
        if _SENSOR["kind"] == "INA226":
            v = _word(bus, a, 0x02) * 1.25e-3; amps = sh * 2.5e-6 / ohms
        else:
            v = (_word(bus, a, 0x02) >> 3) * 4e-3; amps = sh * 1e-5 / ohms
        amps = abs(amps)
        S.sensor = {"name": _SENSOR["kind"], "v": v, "a": amps, "w": v * amps}
    except Exception:
        S.sensor = None; _SENSOR["addr"] = None        # unplugged: look again later


def read_cores():
    global _core_prev
    out = []
    for ln in read("/proc/stat").split("\n"):
        m = re.match(r"cpu(\d+)\s+(.*)", ln)
        if not m: continue
        v = [int(x) for x in m.group(2).split()]; idle = v[3] + (v[4] if len(v) > 4 else 0); tot = sum(v)
        pv = _core_prev.get(m.group(1))
        out.append(int(round(100 * ((tot - pv[0]) - (idle - pv[1])) / (tot - pv[0]))) if pv and tot > pv[0] else 0)
        _core_prev[m.group(1)] = (tot, idle)
    S.cores = out
    la = read("/proc/loadavg").split()
    if len(la) >= 3: S.load = tuple(float(x) for x in la[:3])


def read_net():
    global _net_prev
    rx = tx = 0; best = ("", -1)
    for ln in read("/proc/net/dev").split("\n")[2:]:
        if ":" not in ln: continue
        name, d = ln.split(":", 1); name = name.strip(); d = d.split()
        if name == "lo" or name.startswith(("veth", "docker", "br-", "virbr", "podman", "cni", "flannel")): continue
        r, t = int(d[0]), int(d[8]); rx += r; tx += t
        if r + t > best[1]: best = (name, r + t)
    now = time.monotonic()
    if _net_prev:
        dt = max(0.2, now - _net_prev[2])
        S.rx = max(0, int((rx - _net_prev[0]) / dt)); S.tx = max(0, int((tx - _net_prev[1]) / dt))
        S.rx_hist = (S.rx_hist + [S.rx])[-60:]; S.tx_hist = (S.tx_hist + [S.tx])[-60:]
    _net_prev = (rx, tx, now)
    S.rx_total, S.tx_total, S.net_if = rx, tx, best[0]


PROC_LABEL = ("python", "python3", "node", "bash", "sh", "java", "perl", "ruby")


def proc_name(pid, comm):
    if comm.split(".")[0] in PROC_LABEL or comm.startswith("python"):
        args = read("/proc/%s/cmdline" % pid).split("\x00")[1:]
        for a in args:
            if a and not a.startswith("-"):
                return os.path.basename(a.rstrip("/"))[:15]
    return comm


def read_procs():
    """Like top: who used the CPU in the last couple of seconds, and who holds the most RAM (by name)."""
    global _proc_prev, _proc_at
    now = time.monotonic(); dt = now - _proc_at if _proc_at else 0
    cpu, ram, cur = {}, {}, {}
    n = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit(): continue
        st = read("/proc/%s/stat" % pid)
        if not st: continue
        try:
            comm = st[st.index("(") + 1:st.rindex(")")]
            f = st[st.rindex(")") + 2:].split()
            ticks = int(f[11]) + int(f[12]); rss = int(f[21]) * PAGE
        except (ValueError, IndexError):
            continue
        n += 1
        if f[0] == "Z" or f[1] == "2" or pid == "2": continue   # (zombies and the kernel's own threads)
        name = proc_name(pid, comm)
        cur[pid] = ticks
        if dt and pid in _proc_prev:
            cpu[name] = cpu.get(name, 0) + (ticks - _proc_prev[pid]) / CLK / dt * 100
        if rss: ram[name] = ram.get(name, 0) + rss
    _proc_prev, _proc_at = cur, now
    S.procs = n
    if dt:
        S.top_cpu = sorted(((k, v) for k, v in cpu.items() if v >= 0.5), key=lambda x: -x[1])[:3]
    S.top_ram = sorted(ram.items(), key=lambda x: -x[1])[:3]



CPUFAST = {"on": False, "quiet": 0}


def cpu_for_music(n):
    """While music plays the CPU stays at full speed (so it's never slow to fill the sound buffer); 30 s after the
    music stops it goes back to how it was. Off with full_speed_cpu = no under [mp3]."""
    if CFG["mp3"].get("full_speed_cpu", "yes").strip().lower() in ("no", "0", "false", "off"): return
    playing = is_playing()
    CPUFAST["quiet"] = 0 if playing else CPUFAST["quiet"] + 1
    want = playing or (CPUFAST["on"] and CPUFAST["quiet"] < 30)
    if want != CPUFAST["on"] and os.path.exists("/usr/local/sbin/tidy-oled-cpu"):
        try:
            r = subprocess.run(["sudo", "-n", "/usr/local/sbin/tidy-oled-cpu", "fast" if want else "normal"],
                               capture_output=True, timeout=10)
            if r.returncode == 0: CPUFAST["on"] = want
        except Exception: pass


def sys_loop():                                       # once a second: this Pi
    global _cpu_prev
    S.model = model_name()
    S.stock_mhz = stock_mhz()
    root = run(["findmnt", "-n", "-o", "SOURCE", "/"])
    S.st_kind = "NVME" if "nvme" in root else "USB" if "/sd" in root else "SD"
    n = 0
    while True:
        try:
            s = read("/proc/stat").split("\n")[0].split()[1:]
            v = [int(x) for x in s]; idle = v[3] + (v[4] if len(v) > 4 else 0); tot = sum(v)
            if _cpu_prev:
                dt, di = tot - _cpu_prev[0], idle - _cpu_prev[1]
                S.cpu_pct = int(round(100 * (dt - di) / dt)) if dt else 0
            _cpu_prev = (tot, idle)
            mi = read("/proc/meminfo")
            m = re.search(r"MemAvailable:\s+(\d+)", mi)
            S.ram_free = int(m.group(1)) * 1024 if m else 0
            S.temp_c = int(read("/sys/class/thermal/thermal_zone0/temp", "0") or 0) / 1000
            m = re.search(r"MemTotal:\s+(\d+)", mi); S.ram_total = int(m.group(1)) * 1024 if m else 0
            m = re.search(r"SwapTotal:\s+(\d+)", mi); S.swap_total = int(m.group(1)) * 1024 if m else 0
            m = re.search(r"SwapFree:\s+(\d+)", mi); S.swap_free = int(m.group(1)) * 1024 if m else 0
            S.max_mhz = int(read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq", "0") or 0) // 1000
            S.governor = read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").strip()
            read_cores()
            read_net()
            if n % 2 == 0:
                read_procs()
                read_power()
            S.cpu_mhz = int(read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", "0") or 0) // 1000
            if n % 5 == 0:                            # the network, every 5 s
                ip = ""
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
                        sk.connect(("10.255.255.255", 1)); ip = sk.getsockname()[0]
                except OSError:
                    pass
                S.ip = ip if ip and not ip.startswith("127.") else ""
                S.rssi = None; S.ssid = ""
                for ln in read("/proc/net/wireless").split("\n")[2:]:
                    p = ln.split()
                    if len(p) > 3:
                        try:
                            S.rssi = int(float(p[3].rstrip(".")))
                        except ValueError:
                            pass
                S.ssid = run(["iwgetid", "-r"]) if S.rssi is not None else ""
                S.wired = bool(S.ip) and S.rssi is None
                st = os.statvfs("/")
                S.st_total = st.f_blocks * st.f_frsize; S.st_used = (st.f_blocks - st.f_bfree) * st.f_frsize
            if n % 3 == 0:                            # the song playing (any player that playerctl sees)
                song = ""
                if run(["playerctl", "status"], 2) == "Playing":
                    song = run(["playerctl", "metadata", "--format", "{{artist}} - {{title}}"], 2).strip(" -")
                    if not song:
                        song = os.path.basename(run(["playerctl", "metadata", "xesam:url"], 2))
                if not song and JB["j"]:
                    song = JB["j"].now_name()                  # the MIDI jukebox
                if not song and MP3["p"]:
                    song = MP3["p"].now_name()                 # the MP3 player
                S.song = song
            cpu_for_music(n)
            if n % 10 == 0 and time.time() - VOL["at"] > 8:   # the Pi's volume, for the remote's slider
                VOL["v"] = get_volume(); VOL["at"] = time.time()
            if n % 15 == 0:                           # new messages on The Shelf, if it runs here
                try:
                    lst = fetch_json(CFG["shelf"]["url"].rstrip("/") + "/api/messaging/conversations", 3)
                    S.unread = sum(int(c.get("unread") or 0) for c in lst)
                except Exception:
                    S.unread = 0
        except Exception as e:
            print("[tidy-oled] system:", e, file=sys.stderr)
        n += 1
        time.sleep(1)


def geo():
    c = CFG["place"]
    if c["latitude"] and c["longitude"]:
        return float(c["latitude"]), float(c["longitude"]), c["city"]
    tries = [("https://ipwho.is/", lambda j: (j["latitude"], j["longitude"], j.get("city", "")) if j.get("success") is not False and j.get("latitude") is not None else None),
             ("https://ipapi.co/json/", lambda j: (j["latitude"], j["longitude"], j.get("city", "")) if j.get("latitude") is not None else None),
             ("http://ip-api.com/json/?fields=status,city,lat,lon", lambda j: (j["lat"], j["lon"], j.get("city", "")) if j.get("status") == "success" else None)]
    for url, pick in tries:
        try:
            r = pick(fetch_json(url))
            if r:
                return r
        except Exception:
            pass
    return None


def weather():
    gp = geo()
    if not gp:
        raise RuntimeError("can't find where this Pi is (no internet yet?)")
    lat, lon, city = gp
    w = fetch_json("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&current=temperature_2m,weather_code"
                   "&daily=temperature_2m_max,temperature_2m_min&hourly=temperature_2m&past_days=4"
                   "&temperature_unit=fahrenheit&timezone=auto&forecast_days=1" % (lat, lon))
    off = timedelta(seconds=w.get("utc_offset_seconds", 0))
    nowu = datetime.now(timezone.utc)
    pts = []
    for t, v in zip(w["hourly"]["time"], w["hourly"]["temperature_2m"]):
        if datetime.fromisoformat(t).replace(tzinfo=timezone.utc) - off > nowu:
            break
        pts.append(v)
    pts = pts[-97:]
    temps = [round(pts[i]) if pts[i] is not None else 0 for i in range(len(pts) - 1, -1, -3)][::-1]
    S.temps = temps
    S.wx = {"temp": round(w["current"]["temperature_2m"]), "code": w["current"]["weather_code"],
            "hi": round(w["daily"]["temperature_2m_max"][0]), "lo": round(w["daily"]["temperature_2m_min"][0]),
            "lat": float(lat), "lon": float(lon), "city": plain(city)[:24]}


def city_temps():
    a = fetch_json("https://api.open-meteo.com/v1/forecast?latitude=55.76,34.05,35.68&longitude=37.62,-118.24,139.69"
                   "&current=temperature_2m&temperature_unit=fahrenheit")
    if not isinstance(a, list):
        a = [a]
    S.city_t = [round(c["current"]["temperature_2m"]) for c in a][:3]


NEWS_FEEDS = ("https://feeds.npr.org/1001/rss.xml", "https://feeds.bbci.co.uk/news/rss.xml",
              "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml")
UA = "Mozilla/5.0 (X11; Linux aarch64) tidy-oled/" + VERSION


def news():
    why = []
    for f in NEWS_FEEDS:
        try:
            req = urllib.request.Request(f, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml"})
            with urllib.request.urlopen(req, timeout=12) as r:
                root = ET.fromstring(r.read())
            t = [plain(i.findtext("title") or "")[:120] for i in root.iter("item")]
            t = [x for x in t if x][:6]
            if t:
                S.news = t; return
            why.append("%s: no headlines" % f.split("/")[2])
        except Exception as e:
            why.append("%s: %s" % (f.split("/")[2], e.__class__.__name__))
    raise RuntimeError("no news (" + "; ".join(why) + ")")      # (so it tries again soon)


INDEX_NAMES = {".SPX": "S&P 500", ".DJI": "Dow", ".IXIC": "Nasdaq"}


def stocks():                                         # the same quotes as TidyOS's desktop (CNBC, no key needed)
    syms = [x.strip() for x in CFG["stocks"]["symbols"].replace(";", ",").split(",") if x.strip()]
    if not syms: S.stocks = []; return
    url = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=" +
           urllib.parse.quote("|".join(syms)) + "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    q = j["FormattedQuoteResult"]["FormattedQuote"]
    if isinstance(q, dict): q = [q]
    out = []
    for x in q:
        if not x.get("last"): continue
        sym = x.get("symbol", "")
        pct = plain(x.get("change_pct") or "")
        if pct and pct[0] not in "+-": pct = ("+" if not pct.startswith("0.00") else "") + pct
        out.append((INDEX_NAMES.get(sym, sym), plain(x["last"]), pct))
    if not out: raise RuntimeError("no quotes")
    S.stocks = out


def net_loop():                                       # weather every 25 min, world temps and news every 30, stocks every 5
    due = {weather: 0, city_temps: 0, news: 0, stocks: 0}
    every = {weather: 25 * 60, city_temps: 30 * 60, news: 30 * 60, stocks: 5 * 60}
    last_ip = None
    while True:
        if S.ip != last_ip:                           # just got online (or a new network): fetch everything now
            if S.ip: due = {fn: 0 for fn in due}
            last_ip = S.ip
        for fn in due:
            if time.time() >= due[fn]:
                try:
                    fn(); due[fn] = time.time() + every[fn]
                except Exception as e:
                    print("[tidy-oled] %s: %s" % (fn.__name__, e), file=sys.stderr)
                    due[fn] = time.time() + 30           # no internet yet: try again soon
        time.sleep(5)


# ====================================================================== pages
def wx_text(c):
    if c == 0: return "Clear"
    if c == 1: return "Mostly clear"
    if c == 2: return "Partly cloudy"
    if c == 3: return "Cloudy"
    if c in (45, 48): return "Fog"
    if 51 <= c <= 57: return "Drizzle"
    if 61 <= c <= 67: return "Rain"
    if 71 <= c <= 77: return "Snow"
    if 80 <= c <= 82: return "Showers"
    if c in (85, 86): return "Snow showers"
    if c >= 95: return "Thunderstorms"
    return ""


def fmt_free(b):
    return ("%.1fG free" % (b / 1073741824)) if b >= 1073741824 else ("%dM free" % (b // 1048576)) if b >= 1048576 else ("%dK free" % (b // 1024))


def draw_status(ctl):
    g.set_font("helvB08"); g.text(0, 9, S.model)
    x = g.width(S.model) + 4
    g.set_font("f5x7"); g.text(x, 9, "v" + VERSION)
    g.text(128 - g.width(S.st_kind), 9, S.st_kind)
    g.hline(0, 12, 128)
    g.set_font("f6x10")
    if S.ip:
        l1 = S.host + ".local"
        if g.width(l1) > 128: g.set_font("f5x7")
        g.text(0, 24, l1)
        g.set_font("f6x10")
        g.fit(0, 35, ("Wi-Fi %d dBm" % S.rssi) if S.rssi is not None else "Ethernet")
        bottom = "IP " + S.ip
    else:
        g.text(0, 24, "Joining network...")
        g.fit(0, 35, S.ssid or S.host)
        bottom = S.model.title().replace("Pi", "Pi")
    if S.st_total > 0:                                # storage: a bar and what's free
        w = min(62, S.st_used * 62 // S.st_total)
        g.frame(0, 39, 64, 7); g.box(1, 40, w, 5)
        g.set_font("f5x7"); fr = fmt_free(S.st_total - S.st_used); g.text(128 - g.width(fr), 46, fr)
    g.set_font("f4x6")                                # the bottom (yellow) strip
    ram = fmt_free(S.ram_free).replace(" free", "")
    g.centre(54, ("BTN 1x hold  2x next   RAM %s" % ram) if ctl.button else ("CPU %d%%   RAM %s free" % (S.cpu_pct, ram)))
    g.set_font("f6x10"); g.centre(63, bottom)


def hand(cx, cy, a, ln, w):
    s, c = math.sin(a), math.cos(a)
    tx, ty = cx + round(s * ln), cy - round(c * ln)
    px, py = round(c * w), round(s * w)
    g.triangle(cx + px, cy + py, cx - px, cy - py, tx, ty)
    g.line(cx, cy, tx, ty)


def draw_watch():
    t = now_local()
    cx, cy = 31, 32
    g.circle(cx, cy, 31); g.circle(cx, cy, 30)
    for i in range(60):
        a = i * math.pi / 30
        if i % 5 == 0:
            r0 = 22 if i % 15 == 0 else 24
            for k in range(-1, (1 if i % 15 == 0 else 0) + 1):     # quarter marks a bit bolder
                ka = a + k * 0.025
                g.line(cx + round(math.sin(ka) * r0), cy - round(math.cos(ka) * r0),
                       cx + round(math.sin(ka) * 28), cy - round(math.cos(ka) * 28))
        else:
            g.px(cx + round(math.sin(a) * 27), cy - round(math.cos(a) * 27))
    sec = t.second + t.microsecond / 1e6
    mn = t.minute + t.second / 60; hr = (t.hour % 12) + mn / 60
    hand(cx, cy, hr * math.pi / 6, 15, 2.5)
    hand(cx, cy, mn * math.pi / 30, 23, 2.0)
    sa = sec * math.pi / 30                           # a sweeping second hand with a short tail
    g.line(cx - round(math.sin(sa) * 6), cy + round(math.cos(sa) * 6), cx + round(math.sin(sa) * 26), cy - round(math.cos(sa) * 26))
    g.disc(cx, cy, 2); g.color = 0; g.px(cx, cy); g.color = 1
    g.moving = True
    d = wd(t)[:3].upper()
    g.set_font("helvB08"); g.text(96 - g.width(d) // 2, 12, d)
    g.set_font("helvB18"); b = str(t.day); g.text(96 - g.width(b) // 2, 35, b)
    g.set_font("f5x7"); b = "%s %d" % (MON[t.month - 1], t.year); g.text(96 - g.width(b) // 2, 45, b)
    g.set_font("f6x10"); b = ampm(t); g.text(96 - g.width(b) // 2, 60, b)


def draw_now(el):
    g.set_font("f5x7")
    g.disc(3, 7, 2); g.vline(5, 0, 8); g.line(5, 0, 9, 2)    # a music note
    g.text(13, 7, "NOW PLAYING")
    g.hline(0, 10, 128)
    n = plain(S.song)
    n = re.sub(r"\.[A-Za-z0-9]{1,4}$", "", n).replace("_", " ")
    g.set_font("helvB12"); draw_loop(34, n, el)
    g.moving = True                                   # bouncing bars along the bottom
    f = ms() // 110
    for i in range(16):
        h = ((f * 2654435761 + i * 40503) ^ ((f >> 3) * 977)) & 0xFFFFFFFF
        bh = 2 + (h >> 7) % 15
        g.box(i * 8 + 1, 64 - bh, 6, bh)


def draw_clock():
    t = now_local()
    h = t.hour % 12 or 12
    b = ("%d:%02d" if ms() % 1000 < 600 else "%d %02d") % (h, t.minute)
    g.set_font("logi32"); tw = g.width(b)
    g.set_font("helvB08"); ap = "AM" if t.hour < 12 else "PM"; aw = g.width(ap); x = (128 - tw - aw - 3) // 2
    g.set_font("logi32"); g.text(x, 38, b)
    g.set_font("helvB08"); g.text(x + tw + 3, 38, ap); g.text(x + tw + 3, 22, ":%02d" % t.second)
    g.centre(58, "%s, %s %d" % (wd(t), MON[t.month - 1], t.day))
    g.moving = True


def todays_affirmation():
    t = now_local()
    return AFFIRM[(t.timetuple().tm_yday - 1 + t.year - 1900) % len(AFFIRM)]   # the same one as on TidyOS


def todays_color():
    return (int(time.time() // 86400) * 7) % len(COLOR_NAMES)


def draw_affirm(el):
    header("TODAY'S AFFIRMATION")
    for sx in (6, 121):                               # little sparkles
        g.hline(sx - 2, 4, 5); g.vline(sx, 2, 5)
    g.set_font("helvB12"); draw_pass(38, plain(todays_affirmation()), el)
    t = now_local()
    g.set_font("f5x7"); g.centre(62, "%s, %s %d" % (wd(t), MON[t.month - 1], t.day))


def draw_color(el):
    header("COLOR OF THE DAY")
    c = todays_color(); name = COLOR_NAMES[c]
    g.set_font("helvB14")
    if g.width(name) > 112: g.set_font("helvB10")
    tw = g.width(name); x = (128 - tw - 12) // 2
    g.disc(x + 4, 29, 4)                              # a paint dot beside the name
    g.text(x + 12, 35, name)
    g.set_font("f6x10"); draw_pass(61, COLOR_MEANINGS[c], el)


def draw_temp():
    header("CPU TEMPERATURE")
    c = S.temp_c
    g.rframe(8, 13, 9, 26, 4); g.circle(12, 41, 6); g.disc(12, 41, 4)   # a thermometer
    g.color = 0; g.box(9, 35, 7, 4); g.color = 1
    lvl = max(2, min(20, int((c - 20) * 20 / 70))); g.box(10, 37 - lvl, 5, lvl + 3)
    b = "%.0f" % c
    g.set_font("helvB18"); g.text(30, 36, b)
    x = g.deg(30 + g.width(b), 17, 2); g.text(x, 36, "C")
    b = "%.0f" % (c * 9 / 5 + 32)
    g.set_font("helvB10"); w = g.width(b) + 7 + g.width("F")
    g.text(128 - w, 36, b); g.deg(128 - w + g.width(b), 26, 1); g.text(128 - g.width("F"), 36, "F")
    up = int(float(read("/proc/uptime", "0").split()[0] or 0)) // 60
    u = ("Up %dd %dh" % (up // 1440, up % 1440 // 60)) if up >= 1440 else ("Up %dh %dm" % (up // 60, up % 60))
    g.set_font("f5x7"); g.centre(55, "%s - CPU %d%%" % (u, S.cpu_pct))
    g.centre(63, "%s RAM - %d MHz" % (fmt_free(S.ram_free), S.cpu_mhz))


# the sunlit earth: day and night on the world map as they are right now; the sun over the spot where it's
# straight overhead; where this Pi is (its weather location) blinks
def sun_position(t):
    gm = time.gmtime(t)
    hours = gm.tm_hour + gm.tm_min / 60 + gm.tm_sec / 3600
    y = 2 * math.pi / 365 * (gm.tm_yday - 1 + (hours - 12) / 24)   # NOAA's approximation
    decl = (0.006918 - 0.399912 * math.cos(y) + 0.070257 * math.sin(y) - 0.006758 * math.cos(2 * y)
            + 0.000907 * math.sin(2 * y) - 0.002697 * math.cos(3 * y) + 0.00148 * math.sin(3 * y))
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(y) - 0.032077 * math.sin(y) - 0.014615 * math.cos(2 * y) - 0.040849 * math.sin(2 * y))
    sub = -15.0 * (hours - 12 + eqt / 60)
    while sub < -180: sub += 360
    while sub > 180: sub -= 360
    return decl, sub


_earth = {"at": -1, "pix": None, "sun": None}


def draw_earth():
    minute = int(time.time() // 60)
    if _earth["at"] != minute:                        # the map only changes once a minute
        decl, sub = sun_position(time.time())
        sd, cd = math.sin(decl), math.cos(decl)
        cos_col = [math.cos(math.radians((-180 + (x + 0.5) * 360 / 128) - sub)) for x in range(128)]
        pix = []
        for y in range(64):
            lat = math.radians(WORLD_TOP - (y + 0.5) * (WORLD_TOP - WORLD_BOTTOM) / 64)
            a, b = math.sin(lat) * sd, math.cos(lat) * cd
            row = WORLD[y]
            for x in range(128):
                z = a + b * cos_col[x]
                if (row[x >> 3] >> (7 - (x & 7))) & 1:            # land: day, twilight, night
                    on = True if z > 0.05 else ((x + y) & 1) if z > -0.10 else (not (x & 1) and not (y & 1))
                else:                                            # the day/night line over the sea
                    on = abs(z) < 0.025 and (x + y) % 3 == 0
                if on:
                    pix.append(y * W + x)
        _earth.update(at=minute, pix=pix, sun=(round((sub + 180) * 128 / 360),
                                               round((WORLD_TOP - math.degrees(decl)) * 64 / (WORLD_TOP - WORLD_BOTTOM))))
    for i in _earth["pix"]:
        g.buf[i] = 1
    sx, sy = _earth["sun"]
    g.color = 0; g.disc(sx, sy, 6); g.color = 1
    g.disc(sx, sy, 2)
    for k in range(8):
        a = k * math.pi / 4; c, d = math.cos(a), math.sin(a)
        g.line(sx + round(c * 4), sy + round(d * 4), sx + round(c * 6), sy + round(d * 6))
    if S.wx:                                          # here: flashes between a ring and a spot
        hx = round((S.wx["lon"] + 180) * 128 / 360); hy = round((WORLD_TOP - S.wx["lat"]) * 64 / (WORLD_TOP - WORLD_BOTTOM))
        g.color = 0; g.disc(hx, hy, 4); g.color = 1
        if (ms() // 400) % 2: g.circle(hx, hy, 3)
        else: g.disc(hx, hy, 2)
        g.px(hx, hy)
    b = ampm(now_local())
    g.set_font("f5x7"); w = g.width(b)
    g.color = 0; g.box(0, 55, w + 3, 9); g.color = 1
    g.text(1, 63, b)
    g.moving = True


def draw_weather():
    wx = S.wx
    header("WEATHER")
    b = str(wx["temp"])
    g.set_font("helvB18"); g.text(0, 38, b)
    x = g.deg(g.width(b), 19, 2); g.text(x, 38, "F"); x += g.width("F") + 6
    g.set_font("f6x10")
    c = wx_text(wx["code"])
    sp = None                                         # the conditions, over two lines if needed
    if g.width(c) > 128 - x:
        for i, ch in enumerate(c):
            if ch == " " and i * 6 <= 128 - x: sp = i
    if sp is not None:
        g.text(x, 24, c[:sp]); g.fit(x, 35, c[sp + 1:])
    else:
        g.fit(x, 30, c)
    g.set_font("f5x7"); g.text(x, 46, "High %d  Low %d" % (wx["hi"], wx["lo"]))
    g.set_font("f6x10"); g.centre(62, wx["city"] or "Weather")


def draw_wxgraph():                                   # the last 4 days of outside temperatures, every 3 hours
    T = S.temps; n = len(T)
    lo, hi = min(T), max(T); dlo, dhi = lo, hi
    if lo < 45 and hi > 20: dlo = min(dlo, 32); dhi = max(dhi, 32)   # keep freezing on the graph when it's near
    if dhi - dlo < 10: m = (dhi + dlo) / 2; dlo, dhi = m - 5, m + 5
    X0, X1, Y0, Y1 = 16, 127, 12, 46
    Y = lambda f: Y1 - round((f - dlo) * (Y1 - Y0) / (dhi - dlo))
    X = lambda i: X0 + round(i * (X1 - X0) / (n - 1))
    g.set_font("f5x7"); g.text(0, 7, "OUTSIDE - 4 DAYS")
    b = str(S.wx["temp"] if S.wx else T[-1]); w = g.width(b) + 4 + g.width("F now")
    g.text(128 - w, 7, b); g.deg(128 - w + g.width(b) - 1, 1, 1); g.text(128 - g.width("F now"), 7, "F now")
    g.set_font("f4x6"); g.text(0, Y0 + 5, "%.0f" % dhi); g.text(0, Y1, "%.0f" % dlo)
    if dlo <= 32 <= dhi:                              # the freezing line, dashed
        fy = Y(32)
        for x in range(X0, X1 + 1, 4): g.hline(x, fy, 2)
        if fy - 3 > Y0 + 6 and fy + 3 < Y1 - 5: g.text(0, fy + 3, "32")
    # midnights: a dotted line each day, and the day's name underneath (points 3 hours apart, the last one now)
    now = time.time(); start = now - (n - 1) * 10800
    d = datetime.fromtimestamp(start).astimezone()
    mid = start - (d.hour * 3600 + d.minute * 60 + d.second) + 86400
    prev_x = X(0)
    g.set_font("f5x7")
    while True:
        fi = (mid - start) / 10800
        mx = X0 + round(fi * (X1 - X0) / (n - 1)) if fi < n - 1 else X(n - 1)
        nm = wd(datetime.fromtimestamp(mid - 43200))[:3]
        if mx - prev_x > 16: g.text((prev_x + mx) // 2 - g.width(nm) // 2, 56, nm)
        if fi >= n - 1: break
        for y in range(Y0, Y1 + 1, 3): g.px(mx, y)
        prev_x = mx; mid += 86400
    for i in range(1, n): g.line(X(i - 1), Y(T[i - 1]), X(i), Y(T[i]))
    g.disc(X(n - 1), Y(T[n - 1]), 1)
    g.set_font("f4x6"); g.centre(63, "lo %.0f  hi %.0f  - - freezing" % (lo, hi))


_news = {"items": [], "lens": []}


def headline_ms(t):
    g.set_font("helvB12"); return max(4500, pass_ms(g.width(t)))


def news_duration():
    _news["items"] = list(S.news)                     # a snapshot for the whole page
    _news["lens"] = [headline_ms(t) for t in _news["items"]]
    return sum(_news["lens"]) or 6000


def draw_news(el):
    items, lens = _news["items"], _news["lens"]
    if not items: return
    i, start = 0, 0
    while i < len(items) - 1 and el - start >= lens[i]:
        start += lens[i]; i += 1
    header("NEWS - %d OF %d" % (i + 1, len(items)))
    g.set_font("helvB12"); draw_pass(28, items[i], el - start, TICK["rev"])
    g.moving = True
    for k in range(len(items)):                       # which headline, and the time: all in the blue part
        x = 128 - (len(items) - k) * 8 + 3
        if k == i: g.disc(x, 40, 2)
        else: g.circle(x, 40, 2)
    g.set_font("f5x7"); g.text(0, 43, ampm(now_local()))
    draw_keys("STOCKS")


def draw_keys(other):
    """The yellow strip under the news and stocks pages: their keys, the same on both."""
    ctl = LIVE.get("ctl")
    held = bool(ctl and ctl.held)
    g.set_font("f4x6")
    g.centre(55, "F7 %s  F8 %s  F9 NEXT" % (other, "GO ON" if held else "PAUSE"))
    g.centre(63, "F9 F9 BACK  SHIFT+F7 %s" % ("FWD" if TICK["rev"] else "REVERSE"))


STOCK_SEP = "   |   "


def stock_line():
    return STOCK_SEP.join("%s %s %s" % q for q in S.stocks if q[0] not in INDEX_NAMES.values()) or \
        STOCK_SEP.join("%s %s %s" % q for q in S.stocks)


def stocks_duration():                                # once all the way round, at least 9 s
    g.set_font("helvB12"); tw = g.width(stock_line() + STOCK_SEP)
    return max(9000, min(60000, 1500 + tw * 1000 // SCROLL))


def draw_stocks(el):
    q = S.stocks
    up = sum(1 for x in q if x[2].startswith("+")); dn = sum(1 for x in q if x[2].startswith("-"))
    header("STOCKS - %d UP %d DOWN" % (up, dn))
    g.set_font("helvB12"); draw_loop(27, stock_line() + STOCK_SEP, el, TICK["rev"], 0)
    idx = [x for x in q if x[0] in INDEX_NAMES.values()][:2]
    g.set_font("f5x7")                                # the S&P 500 and Dow (or the time): still in the blue part
    if idx:
        for k, x in enumerate(idx):
            g.fit(0, 36 + k * 9, "%s %s %s" % x, 128)
    else:
        g.text(0, 43, ampm(now_local()))
    draw_keys("NEWS")


KEY_HELP = (("F KEYS", ["F9 NEXT PAGE", "F9x2 BACK", "F8 PAUSE", "F7 NEWS/STOCKS", "SH+F7 REVERSE", "F4 BLUETOOTH"]),
            ("CTRL+ALT +", ["A APPS MENU", "G GAMES", "O TERMINAL", "M PLAY  N NEXT", "F FLIP SCREEN", "ESC CLOSES IT"]))


def draw_keys_page():                                 # every key on one screen: the pages on the left, Ctrl+Alt on the right
    g.set_font("f5x7")
    for c, (title, rows) in enumerate(KEY_HELP):
        g.text(c * 66 + (62 - g.width(title)) // 2, 7, title)
        g.set_font("f4x6")
        for i, r in enumerate(rows):
            g.text(c * 66, 17 + i * 6, r)
        g.set_font("f5x7")
    g.hline(0, 10, 128); g.vline(63, 11, 36)
    g.set_font("f4x6")                                # the yellow strip: in a game, and the Pi 400's Fn key
    g.centre(55, "GAME: F6 PLAY F7 SONG F9 MENU")
    g.centre(63, "PI 400/500: HOLD FN FOR F KEYS")


ZONES = (("Moscow", "Europe/Moscow"), ("Los Angeles", "America/Los_Angeles"), ("Tokyo", "Asia/Tokyo"))


def draw_world():
    header("WORLD TIME")
    g.set_font("f6x10")
    for i, (name, tz) in enumerate(ZONES):
        w = datetime.now(ZoneInfo(tz)) if ZoneInfo else datetime.utcnow()
        y = 20 + i * 11
        g.text(0, y, name)
        g.text(74, y, "%d:%02d%s" % (w.hour % 12 or 12, w.minute, "a" if w.hour < 12 else "p"))
        if S.city_t:
            b = str(S.city_t[i]); x = 128 - 5 - g.width(b); g.text(x, y, b); g.deg(x + g.width(b) - 1, y - 8, 1)
    g.set_font("f6x10"); g.centre(63, "Here " + ampm(now_local()))


def draw_msg():
    header("MESSAGES")
    b = str(S.unread)
    g.set_font("logi32"); w = g.width(b)
    g.set_font("helvB12"); w2 = g.width(" new"); x = (128 - w - w2) // 2
    g.set_font("logi32"); g.text(x, 46, b)
    g.set_font("helvB12"); g.text(x + w, 46, " new")
    g.set_font("f5x7"); g.centre(62, "Open The Shelf to read")


def draw_stopwatch(ctl):
    m_s = ctl.sw_ms(); sec = m_s // 1000; h = sec // 3600; m = (sec // 60) % 60
    b = ("%d:%02d:%02d" % (h, m, sec % 60)) if h else ("%02d:%02d.%d" % (m, sec % 60, m_s // 100 % 10))
    header("STOPWATCH - RUNNING" if ctl.sw_run else "STOPWATCH - STOPPED" if m_s else "STOPWATCH")
    g.set_font("logi32")
    if g.width(b) > 126: g.set_font("helvB18")
    g.centre(46 if g.font is FONTS["logi32"] else 40, b)
    g.set_font("f5x7")
    if ctl.button:
        g.centre(62, "Hold button 1 s to stop" if ctl.sw_run else "1 s: go on   3 s: reset" if m_s else "Hold button 1 s to start")
    else:
        g.centre(62, "Keys: Apps > Stopwatch" if not ctl.sw_run else "Stop: Apps > Stopwatch")
    if ctl.sw_run: g.moving = True


def short(b):
    b = float(b)
    for u, k in (("G", 1073741824), ("M", 1048576), ("K", 1024)):
        if b >= k: return ("%.1f" % (b / k)).rstrip("0").rstrip(".") + u if b / k < 100 else "%d%s" % (b / k, u)
    return "%dB" % b


def arrow(x, y, up):                                  # a small filled arrow, 7 wide, its base on y
    if up: g.triangle(x, y, x + 6, y, x + 3, y - 6)
    else: g.triangle(x, y - 6, x + 6, y - 6, x + 3, y)


def draw_speed():                                     # CPU speed now, against what this Pi runs at out of the box
    header("CPU SPEED")
    stock = S.stock_mhz or S.max_mhz or 1; cur = S.cpu_mhz
    b = str(cur)
    g.set_font("helvB18"); g.text(0, 34, b)
    g.set_font("helvB08"); g.text(_w(b, "helvB18") + 2, 34, "MHz")
    g.set_font("f5x7")
    a = "stock %d" % stock; g.text(128 - g.width(a), 20, a)
    if S.max_mhz and S.max_mhz != stock:
        a = ("OC %d" if S.max_mhz > stock else "cap %d") % S.max_mhz
    else:
        a = "max %d" % (S.max_mhz or stock)
    g.text(128 - g.width(a), 30, a)
    top = max(stock, S.max_mhz) * 1.1                 # the bar: now, with a mark where stock is
    g.frame(0, 37, 128, 8); g.box(1, 38, min(126, int(cur * 126 / top)), 6)
    sx = int(stock * 126 / top) + 1
    g.color = 0; g.vline(sx, 38, 6); g.color = 1
    g.vline(sx, 35, 2); g.vline(sx, 45, 2)
    pct = round(100 * cur / stock) if stock else 0
    g.set_font("f6x10")
    line = ("%d%% of stock" % pct) if pct != 100 else "at stock speed"
    g.centre(56, line)
    g.set_font("f4x6"); g.centre(63, "governor: %s" % (S.governor or "?"))


def _w(t, font):
    keep = g.font; g.set_font(font); w = g.width(t); g.font = keep; return w


def draw_power():
    header("POWER & VOLTAGE")
    g.set_font("helvB18")
    if S.watts is not None:                           # Pi 5 / 500: the whole board's draw
        b = "%.1f" % S.watts; g.text(0, 31, b); g.set_font("helvB10"); g.text(_w(b, "helvB18") + 2, 31, "W")
        g.set_font("f5x7")
        if S.volts_in: a = "in %.2fV" % S.volts_in; g.text(128 - g.width(a), 19, a)
    elif S.sensor:                                    # measured by the INA sensor in the 5V line
        se = S.sensor
        b = "%.1f" % se["w"]; g.text(0, 31, b); g.set_font("helvB10"); g.text(_w(b, "helvB18") + 2, 31, "W")
        g.set_font("f5x7")
        a = "%.2fV" % se["v"]; g.text(128 - g.width(a), 19, a)
        a = "%.2fA" % se["a"]; g.text(128 - g.width(a), 28, a)
    elif S.watts_est is not None:                     # worked out: there's nothing on the board to measure it
        b = "%.1f" % S.watts_est; g.text(8, 31, b); g.set_font("helvB10"); g.text(8 + _w(b, "helvB18") + 2, 31, "W")
        g.set_font("helvB10"); g.text(0, 27, "~")
        g.set_font("f5x7"); g.text(128 - g.width("estimated"), 19, "estimated")
    elif S.volts_core is not None:
        b = "%.2f" % S.volts_core; g.text(0, 31, b); g.set_font("helvB10"); g.text(_w(b, "helvB18") + 2, 31, "V")
        g.set_font("f5x7"); g.text(128 - g.width("CPU core"), 19, "CPU core")
    else:
        g.set_font("f6x10"); g.text(0, 28, "vcgencmd not found")
    g.set_font("f5x7")
    if S.volts_core is not None and (S.watts is not None or (S.watts_est is not None and not S.sensor)):
        a = "core %.2fV" % S.volts_core; g.text(128 - g.width(a), 28, a)
    elif S.volts_sdram is not None:
        a = "RAM %.2fV" % S.volts_sdram; g.text(128 - g.width(a), 28, a)
    t = S.throttled
    five = S.watts is None and not S.sensor           # (no reading of the 5V: say what the low-voltage alarm says)
    if t is None:
        msg, sub = "", ""
    elif t & 0x1:
        msg, sub = ("5V LOW NOW!" if five else "LOW VOLTAGE NOW!"), ("under 4.63V: better supply" if five else "use a better power supply")
    elif t & 0x6:
        msg, sub = "SLOWED DOWN NOW", "too hot" if t & 0x8 else "power or heat"
    elif t & 0x8:
        msg, sub = "SOFT TEMP LIMIT", "it's warm - cool it down"
    elif t & 0x10000:
        msg, sub = ("5V OK now" if five else "Power OK now"), "it was low since boot"
    elif t & 0xE0000:
        msg, sub = "OK now", "was slowed down since boot"
    else:
        msg, sub = ("5V supply OK" if five else "Power OK"), ("over 4.63V, never low" if five else "never low, never slowed")
    if S.sensor and not (t and t & 0xF): sub = "measured (%s)" % S.sensor["name"]
    if t is not None and t & 0xF:                     # something wrong right now: say it in reverse
        g.box(0, 35, 128, 11); g.color = 0
        g.set_font("f6x10"); g.centre(44, msg); g.color = 1
        if t & 0x1 and (ms() // 500) % 2: g.frame(0, 35, 128, 11)
        g.moving = True
    else:
        g.set_font("f6x10"); g.centre(44, msg)
    g.set_font("f5x7"); g.centre(58, sub)          # (the message stays in the blue part, this line in the yellow)


def draw_cores():
    n = len(S.cores) or 1
    header("CPU %d%%   LOAD %.2f" % (S.cpu_pct, S.load[0]))
    rows = S.cores[:4]
    h = 8 if len(rows) <= 4 else 6
    for i, c in enumerate(rows):                      # one bar for each core
        y = 13 + i * 9
        g.set_font("f5x7"); g.text(0, y + 7, "C%d" % i)
        g.frame(14, y, 90, 8); g.box(15, y + 1, int(88 * min(100, c) / 100), 6)
        a = "%d%%" % c; g.text(128 - g.width(a), y + 7, a)
    used = S.ram_total - S.ram_free                   # the bottom strip: RAM and swap
    g.set_font("f4x6")
    g.text(0, 55, "RAM"); g.frame(16, 50, 56, 6)
    if S.ram_total: g.box(17, 51, int(54 * used / S.ram_total), 4)
    a = "%s/%s" % (short(used), short(S.ram_total)); g.text(128 - g.width(a), 55, a)
    g.text(0, 63, "SWAP"); g.frame(16, 58, 56, 6)
    su = S.swap_total - S.swap_free
    if S.swap_total: g.box(17, 59, int(54 * su / S.swap_total), 4)
    a = ("%s/%s" % (short(su), short(S.swap_total))) if S.swap_total else "off"
    g.text(128 - g.width(a), 63, a)


def draw_net(spike=False):
    header(("NETWORK - BUSY" if spike else "NETWORK") + ("  " + S.net_if if S.net_if else ""))
    rx, tx = S.rx_hist[-60:], S.tx_hist[-60:]
    top = max([1024] + rx + tx)
    Y0, Y1 = 13, 46
    for i, v in enumerate(rx):                        # down: filled; up: a line on top
        x = 128 - (len(rx) - i) * 2
        hh = int((Y1 - Y0) * v / top)
        if hh: g.box(x, Y1 - hh + 1, 2, hh)
    pts = [(128 - (len(tx) - i) * 2, Y1 - int((Y1 - Y0) * v / top)) for i, v in enumerate(tx)]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        g.color = 0; g.line(x0, y0 - 1, x1, y1 - 1); g.color = 1
        g.line(x0, y0, x1, y1)
    g.set_font("f4x6"); a = short(top) + "/s"
    g.color = 0; g.box(0, Y0, g.width(a) + 1, 6); g.color = 1; g.text(0, Y0 + 5, a)
    g.hline(0, Y1 + 1, 128)
    g.set_font("f6x10")                               # the bottom strip: now, and since boot
    arrow(0, 56, False); g.text(9, 57, short(S.rx) + "/s")
    arrow(66, 56, True); g.text(75, 57, short(S.tx) + "/s")
    g.set_font("f4x6"); g.centre(63, "since boot  down %s   up %s" % (short(S.rx_total), short(S.tx_total)))
    g.moving = spike


def draw_top(kind):
    if kind == "cpu":
        header("TOP CPU")
        rows = [(n, "%d%%" % round(v)) for n, v in S.top_cpu]
        foot = "CPU %d%%  -  %d processes" % (S.cpu_pct, S.procs)
        if not rows: rows = [("all quiet", "")]
    else:
        header("TOP RAM")
        rows = [(n, short(v)) for n, v in S.top_ram]
        foot = "%s used of %s" % (short(S.ram_total - S.ram_free), short(S.ram_total))
    g.set_font("f6x10")
    for i, (name, val) in enumerate(rows[:3]):
        y = 22 + i * 11
        g.text(0, y, "%d" % (i + 1)); g.vline(8, y - 8, 9)
        vw = g.width(val); g.text(128 - vw, y, val)
        g.fit(12, y, name, 128 - vw - 4)
    g.set_font("f5x7"); g.centre(60, foot)


# ====================================================================== the carousel
P_STATUS, P_WATCH, P_NOW, P_EARTH, P_NEWS, P_AFFIRM, P_CLOCK, P_WEATHER, P_WXGRAPH, P_WORLD, P_COLOR, P_TEMP, P_MSG, P_SW, \
    P_SPEED, P_POWER, P_CORES, P_NET, P_TOPCPU, P_TOPRAM, P_STOCKS, P_KEYS = range(22)
P_COUNT = 22
PAGE_NAMES = ["status", "watch", "now_playing", "earth", "news", "affirmation", "clock", "weather", "temp_graph",
              "world_time", "color", "cpu_temp", "messages", "stopwatch",
              "cpu_speed", "power", "cores", "network", "top_cpu", "top_ram", "stocks", "keys"]
# the order they turn in: the Pi's own pages mixed in with the TidyOS / Shelf ones
ORDER = [P_STATUS, P_KEYS, P_WATCH, P_CORES, P_TOPCPU, P_NOW, P_SPEED, P_EARTH, P_NEWS, P_STOCKS, P_POWER, P_TOPRAM, P_AFFIRM,
         P_CLOCK, P_NET, P_WEATHER, P_WXGRAPH, P_WORLD, P_COLOR, P_TEMP, P_MSG, P_SW]
SKIP = {x.strip().lower() for x in CFG["pages"]["skip"].replace(";", ",").split(",") if x.strip()}


class Carousel:
    def __init__(self):
        self.page = P_STATUS; self.page_at = ms(); self.page_len = 10000
        self.held = False; self.note_at = 0; self.note = ""
        self.sw_run = False; self.sw_start = 0; self.sw_acc = 0
        self.button = None
        self.spike = False                            # showing the network because of a burst of traffic

    def sw_ms(self):
        return self.sw_acc + (ms() - self.sw_start if self.sw_run else 0)

    def ready(self, p):
        if p == P_NOW: return bool(S.song)
        if p in (P_WATCH, P_CLOCK, P_AFFIRM, P_COLOR, P_EARTH, P_WORLD): return clock_ok()
        if p == P_WEATHER: return S.wx is not None
        if p == P_WXGRAPH: return len(S.temps) > 1 and clock_ok()
        if p == P_NEWS: return len(S.news) > 0
        if p == P_STOCKS: return len(S.stocks) > 0
        if p == P_MSG: return S.unread > 0
        if p == P_SW: return bool(self.button) or self.sw_ms() > 0
        if p == P_SPEED: return S.cpu_mhz > 0
        if p == P_POWER: return S.volts_core is not None or S.watts is not None or S.sensor is not None
        if p == P_CORES: return bool(S.cores)
        if p == P_NET: return len(S.rx_hist) > 2
        if p == P_TOPCPU: return S.procs > 0
        if p == P_TOPRAM: return bool(S.top_ram)
        return True

    def length(self, p):
        if p == P_STATUS: return 10000
        if p in (P_WATCH, P_EARTH, P_WXGRAPH, P_NET): return 9000
        if p == P_NEWS: return news_duration()
        if p == P_STOCKS: return stocks_duration()
        if p == P_KEYS: return 12000
        if p == P_NOW: return 10000
        if p == P_AFFIRM: g.set_font("helvB12"); return max(7000, pass_ms(g.width(plain(todays_affirmation()))))
        if p == P_COLOR: g.set_font("f6x10"); return max(7000, pass_ms(g.width(COLOR_MEANINGS[todays_color()])))
        return 6000

    def go(self, p):
        self.page = p; self.page_at = ms(); self.page_len = self.length(p)

    def next(self):
        i = ORDER.index(self.page) if self.page in ORDER else -1
        for _ in range(len(ORDER)):
            i = (i + 1) % len(ORDER)
            if PAGE_NAMES[ORDER[i]] not in SKIP and self.ready(ORDER[i]): break
        self.go(ORDER[i])

    def prev(self):
        i = ORDER.index(self.page) if self.page in ORDER else 0
        for _ in range(len(ORDER)):
            i = (i - 1) % len(ORDER)
            if PAGE_NAMES[ORDER[i]] not in SKIP and self.ready(ORDER[i]): break
        self.go(ORDER[i])

    def draw(self):
        el = ms() - self.page_at
        g.clear(); g.color = 1; g.moving = False
        p = self.page
        try:
            {P_STATUS: lambda: draw_status(self), P_WATCH: draw_watch, P_NOW: lambda: draw_now(el), P_EARTH: draw_earth,
             P_NEWS: lambda: draw_news(el), P_AFFIRM: lambda: draw_affirm(el), P_CLOCK: draw_clock, P_WEATHER: draw_weather,
             P_WXGRAPH: draw_wxgraph, P_WORLD: draw_world, P_COLOR: lambda: draw_color(el), P_TEMP: draw_temp,
             P_MSG: draw_msg, P_SW: lambda: draw_stopwatch(self), P_SPEED: draw_speed, P_POWER: draw_power,
             P_CORES: draw_cores, P_NET: lambda: draw_net(self.spike), P_TOPCPU: lambda: draw_top("cpu"),
             P_TOPRAM: lambda: draw_top("ram"), P_STOCKS: lambda: draw_stocks(el), P_KEYS: draw_keys_page}[p]()
        except Exception as e:                        # a page that can't draw yet: skip it
            print("[tidy-oled] page %d: %s" % (p, e), file=sys.stderr)
            g.clear(); self.next(); return
        if self.held or (self.note_at and ms() - self.note_at < 1500):   # "HOLD" in the corner while held
            g.set_font("f5x7"); t = "HOLD" if self.held else (self.note or "TURNING"); w = g.width(t) + 4
            g.color = 1; g.box(128 - w, 0, w, 9); g.color = 0; g.text(128 - w + 2, 7, t); g.color = 1
            if not self.held: g.moving = True


# ====================================================================== the screen over I2C
class Screen:
    def __init__(self):
        from smbus2 import SMBus, i2c_msg
        self.msg = i2c_msg
        self.bus = SMBus(int(CFG["screen"]["bus"]))
        self.addr = int(CFG["screen"]["address"], 0)
        self.sh1106 = CFG["screen"]["driver"].lower() == "sh1106"
        self.flip = flip_wanted()
        seg, com = self.turned(self.flip)
        contrast = max(0, min(255, int(CFG["screen"]["contrast"])))
        self.cmds([0xAE, 0xD5, 0x80, 0xA8, 0x3F, 0xD3, 0x00, 0x40, 0x8D, 0x14, 0x20, 0x02 if self.sh1106 else 0x00, seg, com,
                   0xDA, 0x12, 0x81, contrast, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0x2E, 0xAF])
        self.big = True
        self.level = contrast

    @staticmethod
    def turned(flip):
        """Turned the same way as TidyOS and The Shelf (the two-colour module's yellow strip at the bottom, pins on top);
        flip turns the picture around, for a screen mounted the other way up."""
        return (0xA1, 0xC8) if flip else (0xA0, 0xC0)

    def set_flip(self, flip, buf):
        """Turn the picture around now. The left-right half only counts for pixels sent afterwards, so send it again."""
        self.cmds(self.turned(flip)); self.show(buf)
        self.flip = flip                              # (only once it worked: otherwise it's tried again)

    def cmds(self, lst):
        self.bus.i2c_rdwr(self.msg.write(self.addr, [0x00] + list(lst)))

    def _data(self, chunk):
        self.bus.i2c_rdwr(self.msg.write(self.addr, b"\x40" + bytes(chunk)))

    shift = (0, 0)
    level = None

    def set_level(self, v):
        """Brightness 0-255. Low levels also lower the pre-charge and VCOMH, for a properly dim screen."""
        v = max(0, min(255, int(v)))
        if v == self.level: return
        self.level = v
        if v < 40: self.cmds([0xD9, 0x22, 0xDB, 0x20, 0x81, v])   # (a gentler pre-charge: dim but still easy to read)
        else: self.cmds([0xD9, 0xF1, 0xDB, 0x40, 0x81, v])

    @staticmethod
    def shifted(buf, dx, dy):
        """The picture moved dx right / dy down (0 or 1), in the screen's 8-pages-of-columns layout."""
        if not dx and not dy: return buf
        out = bytearray(1024)
        for x in range(128):
            sx = x - dx
            if not 0 <= sx < 128: continue
            col = 0
            for p in range(8): col |= buf[p * 128 + sx] << (8 * p)
            col = (col << dy) & 0xFFFFFFFFFFFFFFFF
            for p in range(8): out[p * 128 + x] = (col >> (8 * p)) & 0xFF
        return bytes(out)

    def show(self, buf):
        buf = self.shifted(buf, *self.shift)
        if self.sh1106:                               # page by page, the panel starts 2 columns in
            for p in range(8):
                self.cmds([0xB0 + p, 0x02, 0x10]); self._data(buf[p * 128:(p + 1) * 128])
            return
        self.cmds([0x21, 0, 127, 0x22, 0, 7])
        if self.big:
            try:
                self._data(buf); return
            except OSError:
                self.big = False                      # an adapter that wants small writes
        for i in range(0, 1024, 32):
            self._data(buf[i:i + 32])

    def power(self, on):
        self.cmds([0xAF if on else 0xAE])


def splash(scr, msg):
    g.clear(); g.set_font("helvB12"); g.centre(24, "Tidy OLED")
    g.set_font("f5x7"); g.centre(40, msg)
    fb = bytes(g.to_ssd1306())
    LIVE["frame"] = fb; LIVE["n"] += 1
    if scr:
        scr.show(fb)


# ====================================================================== the screen remote (a little web page, opened by the desktop icon)
LIVE = {"frame": bytes(1024), "n": 0, "ctl": None, "asleep": False, "screen": False}
EV = {"next": False, "prev": False, "hold": False, "goto": None, "sw": False, "swreset": False, "sleep": False, "wake": False,
      "game": None, "gamequit": False, "term": None, "bt": None, "newsstock": False, "scrollrev": False}
TERM = {"t": None}                                    # the terminal on the screen, while it's open
BT = {"b": None}                                      # the Bluetooth screen, while it's open
TOUCH = {"t": 0}                                      # the last time someone pressed something (remote or keyboard)
CARE = {"dim": False, "night": False}                 # for the remote
SET = {}                                              # the screen settings (settings file, then changes made in the remote)
PREVIEW = {"level": None, "until": 0}                 # a brightness being tried out in the remote


def hm(v):
    try:
        h, m = str(v).strip().split(":"); h, m = int(h), int(m)
        return h * 60 + m if 0 <= h < 24 and 0 <= m < 60 else None
    except ValueError:
        return None


def flip_wanted():
    """Upside down? What was picked last (remote, Ctrl+Alt+F, the Utilities menu), or flip in the settings file."""
    if "flip" in SET: return SET["flip"]
    return bool(load_state().get("settings", {}).get("flip", CFG["screen"].getboolean("flip")))


def flip_screen():
    change_setting("flip", "0" if flip_wanted() else "1")


def load_settings():
    c = CFG["care"]
    SET.update(flip=CFG["screen"].getboolean("flip"),
               contrast=max(0, min(255, int(CFG["screen"]["contrast"]))),
               sleep_minutes=float(CFG["screen"]["sleep_minutes"] or 0),
               dim_minutes=float(c["dim_minutes"] or 0), dim_contrast=max(0, min(255, int(c["dim_contrast"] or 30))),
               day_dim_contrast=max(0, min(255, int(c["day_dim_contrast"] or 140))),
               night=c["night"].strip().lower(), night_start=c["night_start"].strip(), night_end=c["night_end"].strip(),
               pixel_shift=c.getboolean("pixel_shift"), shift_minutes=max(1.0, float(c["shift_minutes"] or 3)),
               shuffle=False, viz_mode=0, fan_level=0, case={})
    for k, v in load_state().get("settings", {}).items():   # what was changed in the remote wins
        if k in SET: SET[k] = v


def change_setting(k, v):
    """From the remote: checked, applied at once, and kept."""
    try:
        if k in ("contrast", "dim_contrast", "day_dim_contrast"): v = max(0, min(255, int(float(v))))
        elif k in ("sleep_minutes", "dim_minutes"): v = max(0.0, min(1440.0, float(v)))
        elif k == "night":
            v = str(v).lower()
            if v not in ("dim", "off", "no"): return False
        elif k in ("night_start", "night_end"):
            if hm(v) is None: return False
            v = str(v).strip()
        elif k in ("pixel_shift", "shuffle", "flip"): v = str(v).lower() in ("1", "true", "yes", "on")
        elif k == "fan_level": v = max(0, min(4, int(v)))
        elif k == "case":                              # (only from the program itself: the remote sends text)
            if not isinstance(v, dict): return False
        elif k == "viz_mode": v = max(0, min(20, int(v)))
        else: return False
    except ValueError:
        return False
    SET[k] = v
    d = load_state(); d.setdefault("settings", {})[k] = v
    try:
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        with open(STATE_PATH, "w") as f: json.dump(d, f)
    except OSError: pass
    if k in ("contrast", "dim_contrast", "day_dim_contrast"):   # show it on the screen for a moment
        PREVIEW["level"] = v; PREVIEW["until"] = ms() + 2500
    return True
MODE = {"m": None}                                    # boot / ready / shutdown, for the remote
KEYS = GAMES_MOD.Keys()
GAME = {"r": None}                                    # the games' runner while they're open
KBD = {"on": False, "ok": None, "err": "", "last": 0}            # the Pi's own keyboard for the games
JB = {"j": None}                                      # the MIDI jukebox
MP3 = {"p": None}                                     # the MP3 player (the apps menu's MP3 folder)
APPS = {"a": None}
CASE = {"c": None}                                    # the Pironman 5 case's lights and rear fans
FAN = {"f": None}                                     # the CPU fan (a Pi 5 with a fan on its fan plug)


def load_state():
    try:
        with open(STATE_PATH) as f: return json.load(f)
    except Exception: return {}


def save_kbd(on):
    d = load_state(); d["kbd"] = bool(on)
    try:
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        with open(STATE_PATH, "w") as f: json.dump(d, f)
    except OSError: pass


# the Pi's keyboard (Linux input devices): only used while the games are open, plus Ctrl+Alt+G to open them.
# While a game is playing the keyboard is "grabbed", so the keys go to the game and not into other windows.
KEYMAP = None


# ---- music and volume keys (F6 / F7, Ctrl+Alt+M / N, + / -): whichever player is on, the Pi's own sound
OVERLAY = {"text": "", "until": 0.0}                  # a short note over a game (volume, the song)


def note(text, secs=1.6):
    OVERLAY["text"] = text; OVERLAY["until"] = time.time() + secs


def music(cmd):
    """play/pause ("toggle"), "next", "prev" or "stop" on whatever music is on: MP3 / Opus first, then MIDI."""
    mp, jb = MP3["p"], JB["j"]
    if cmd == "stop":
        if mp and mp.cur: mp.stop()
        if jb and jb.playing: jb.stop()
        note("MUSIC STOPPED"); return
    if mp and mp.cur:                                 # an MP3 / Opus is on (playing or paused)
        mp.toggle() if cmd == "toggle" else mp.next(-1 if cmd == "prev" else 1)
        time.sleep(0.15); note(("PAUSED" if mp.paused else "PLAYING") if cmd == "toggle" else "NEXT: " + mp.now_name()[:20])
    elif jb and (jb.playing or jb.files()):
        jb.toggle() if cmd == "toggle" else jb.prev() if cmd == "prev" else jb.next()
        time.sleep(0.2); note(("PAUSED" if jb.paused or not jb.playing else "PLAYING") if cmd == "toggle" else "NEXT: " + jb.now_name()[:20])
    elif mp and (mp.files("mp3") or mp.files("opus")):
        mp.play((mp.files("mp3") or mp.files("opus"))[0]); note("PLAYING: " + mp.now_name()[:20])
    else:
        note("NO MUSIC YET")


_ASK = object()


def shuffle(on=_ASK):
    """shuffle() says if it's on; shuffle(None) flips it; shuffle(True / False) sets it. For MP3, Opus and MIDI,
    and it's kept for next time."""
    if on is _ASK: return bool(SET.get("shuffle", False))
    if on is None: on = not SET.get("shuffle", False)
    change_setting("shuffle", "1" if on else "0")
    if MP3["p"]: MP3["p"].shuffle = bool(on)
    if JB["j"]:
        try: JB["j"].set_shuffle(bool(on))
        except Exception: pass
    note("SHUFFLE " + ("ON" if on else "OFF"), 1.5)
    return bool(on)


def now_playing():
    mp, jb = MP3["p"], JB["j"]
    if mp and mp.cur:
        t = mp.info(); n = t.get("title") or os.path.splitext(os.path.basename(mp.cur))[0]
        return ("%s - %s" % (t["artist"], n) if t.get("artist") else n) + (" (paused)" if mp.paused else "")
    if jb and jb.playing: return jb.now_name() + (" (paused)" if jb.paused else "")
    return ""


def is_playing():
    mp, jb = MP3["p"], JB["j"]
    return bool((mp and mp.cur and mp.proc and not mp.paused) or (jb and jb.playing and not jb.paused))


VOL = {"v": None, "at": 0.0}


def get_volume():
    if run(["which", "wpctl"]):
        m = re.search(r"([\d.]+)", run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]))
        return round(float(m.group(1)) * 100) if m else None
    if run(["which", "pactl"]):
        m = re.search(r"(\d+)%", run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"]))
        return int(m.group(1)) if m else None
    m = re.search(r"\[(\d+)%\]", run(["amixer", "-M", "sget", "Master"]))
    return int(m.group(1)) if m else None


def set_volume(pct):
    pct = max(0, min(100, int(pct)))
    if run(["which", "wpctl"]): run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "%.2f" % (pct / 100)])
    elif run(["which", "pactl"]): run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "%d%%" % pct])
    else: run(["amixer", "-q", "-M", "sset", "Master", "%d%%" % pct])
    VOL["v"] = pct; VOL["at"] = time.time()


def volume(step):
    """The Pi's own sound, up or down (PipeWire, PulseAudio or ALSA, whichever is there)."""
    pct = None
    if run(["which", "wpctl"]):
        run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "%d%%%s" % (abs(step), "+" if step > 0 else "-")])
        m = re.search(r"([\d.]+)", run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]))
        if m: pct = round(float(m.group(1)) * 100)
    elif run(["which", "pactl"]):
        run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "%+d%%" % step])
        m = re.search(r"(\d+)%", run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"]))
        if m: pct = int(m.group(1))
    else:
        out = run(["amixer", "-M", "sset", "Master", "%d%%%s" % (abs(step), "+" if step > 0 else "-")])
        m = re.search(r"\[(\d+)%\]", out)
        if m: pct = int(m.group(1))
    if pct is not None: VOL["v"] = pct; VOL["at"] = time.time()
    note("VOLUME %s" % ("%d%%" % pct if pct is not None else ("UP" if step > 0 else "DOWN")))


MEDIA_KEYS = {}                                       # filled in once evdev is loaded (see kbd_loop)


def kbd_loop():
    global KEYMAP
    try:
        import evdev, select
        from evdev import ecodes as E
    except ImportError:
        KBD["ok"] = False; KBD["err"] = "needs python3-evdev (run the installer again)"; return
    KEYMAP = {E.KEY_LEFT: "left", E.KEY_A: "left", E.KEY_RIGHT: "right", E.KEY_D: "right", E.KEY_UP: "up", E.KEY_W: "up",
              E.KEY_DOWN: "down", E.KEY_S: "down", E.KEY_SPACE: "fire", E.KEY_ENTER: "fire", E.KEY_KPENTER: "fire",
              E.KEY_P: "pause", E.KEY_ESC: "quit", E.KEY_Q: "quit"}
    CTRL = (E.KEY_LEFTCTRL, E.KEY_RIGHTCTRL); ALT = (E.KEY_LEFTALT, E.KEY_RIGHTALT)
    SHIFT = (E.KEY_LEFTSHIFT, E.KEY_RIGHTSHIFT)
    # a speaker sends "play" or "pause" by what it thinks is going on, which can be out of step, so both toggle
    MEDIA_KEYS.update({E.KEY_PLAYPAUSE: "toggle", E.KEY_PLAYCD: "toggle", E.KEY_PAUSECD: "toggle", E.KEY_PLAY: "toggle",
                       E.KEY_NEXTSONG: "next", E.KEY_PREVIOUSSONG: "prev", E.KEY_STOPCD: "stop",
                       E.KEY_FASTFORWARD: "next", E.KEY_REWIND: "prev"})
    devs = {}; info = {}; grabbed = False; scan_at = 0; mods = set(); caps = False; want_k_was = False
    # F9 on the pages: a tap = next page; a double tap, or held half a second, = previous page (the Pi 400's
    # keyboard can send Fn+9 as a quick tap even while it's held, so the double tap always works)
    f9 = {"at": 0, "done": True, "tap": 0}
    try: table = SV.keytable()
    except Exception: table = {}
    KBD["ok"] = True
    while True:
        try:
            if not KBD["on"]:
                for d in devs.values():
                    try: d.close()                        # (closing also lets go of a grab)
                    except OSError: pass
                devs = {}; info = {}; grabbed = False; scan_at = 0; time.sleep(0.4); continue
            if time.time() > scan_at:                     # keyboards: anything with letters and a space bar
                scan_at = time.time() + 5
                try:
                    for path in evdev.list_devices():
                        if path in devs: continue
                        try:
                            d = evdev.InputDevice(path)
                            cap = d.capabilities(); keys = cap.get(E.EV_KEY, []); rel = cap.get(E.EV_REL, [])
                            kb = E.KEY_A in keys and E.KEY_SPACE in keys           # a keyboard
                            mo = E.REL_X in rel and E.BTN_LEFT in keys             # a mouse
                            # media buttons: a Bluetooth speaker or headphones (BlueZ turns their play / pause / next
                            # buttons into a little "(AVRCP)" input device), or a keyboard's media keys
                            md = any(k in keys for k in MEDIA_KEYS)
                            if kb or mo or md: devs[path] = d; info[path] = {"kbd": kb, "mouse": mo, "grabbed": False}
                            else: d.close()
                        except OSError: pass
                    KBD["err"] = "" if any(i["kbd"] for p_, i in info.items() if p_ in devs) else "no keyboard found (is this user in the input group? reboot after installing)"
                except OSError as e:
                    KBD["err"] = str(e)
            game_on = GAME["r"] is not None
            if want_k_was is False and (TERM["t"] is not None or game_on or BT["b"] is not None):
                # taking the keyboard: Caps Lock always starts off, and its light goes off to match (the Pi 400's
                # keyboard can report its light as on when it isn't, which made everything type in capitals)
                caps = False
                for p_, d_ in devs.items():
                    try:
                        if info[p_]["kbd"]: d_.set_led(E.LED_CAPSL, 0)
                    except (OSError, AttributeError): pass
            want_k_was = TERM["t"] is not None or game_on or BT["b"] is not None
            want_k = game_on or TERM["t"] is not None or BT["b"] is not None   # the keyboard: games, terminal, Bluetooth
            for path, d in devs.items():                     # the mouse: only while the games are open
                i = info[path]
                want = (i["kbd"] and want_k) or (i["mouse"] and game_on)
                if want != i["grabbed"]:
                    if want:
                        # take it over only once every key on it is up: grabbing while Ctrl+Alt (or F4) is still held
                        # would leave the desktop thinking those keys never came up (stuck modifiers, odd typing)
                        try: held = d.active_keys()
                        except OSError: held = []
                        if held: continue
                    try: d.grab() if want else d.ungrab()
                    except OSError: pass
                    i["grabbed"] = want
            if grabbed and not want_k: KEYS.clear()
            grabbed = want_k
            if not devs:
                time.sleep(0.5); continue
            # outside the games a mouse only has to wake the screen, so it's looked at 4 times a second rather than on
            # each of its hundreds of moves a second (fewer wake-ups for the Pi while music plays)
            quiet = [d for p_, d in devs.items() if not game_on and info[p_]["mouse"] and not info[p_]["kbd"]]
            watch = [d for d in devs.values() if d not in quiet]
            if f9["tap"] and ms() - f9["tap"] > 400:     # one F9 tap and no second: next page
                f9["tap"] = 0; EV["next"] = True
            wait = 0.05 if f9["tap"] else 0.25
            try:
                r, _, _ = select.select(watch, [], [], wait) if watch else (time.sleep(wait) or ([], [], []))
            except (OSError, ValueError):
                devs = {}; continue
            for d in quiet:
                try:
                    if any(True for _ in d.read()): TOUCH["t"] = ms()
                except BlockingIOError: pass
                except OSError: devs.pop(d.path, None)
            for d in r:
                try:
                    evs = list(d.read())
                except OSError:
                    devs.pop(d.path, None); continue
                for ev in evs:
                    if ev.type in (E.EV_KEY, E.EV_REL): TOUCH["t"] = ms()   # any typing or mouse: you're using it, so no dimming
                    if ev.type == E.EV_KEY: KBD["last"] = time.time()
                    if GAME["r"] is not None and info.get(d.path, {}).get("mouse"):
                        if ev.type == E.EV_REL and ev.code in (E.REL_X, E.REL_Y):
                            KEYS.nudge(ev.value if ev.code == E.REL_X else 0, ev.value if ev.code == E.REL_Y else 0)
                            TOUCH["t"] = ms(); continue
                        if ev.type == E.EV_KEY and ev.code in (E.BTN_LEFT, E.BTN_RIGHT, E.BTN_MIDDLE):
                            if ev.value == 1: KEYS.click("R" if ev.code == E.BTN_RIGHT else "L"); TOUCH["t"] = ms()
                            if ev.value in (0, 1): KEYS.button((2 if ev.code == E.BTN_RIGHT else 1) if ev.value else 0)
                            continue
                    if ev.type != E.EV_KEY: continue
                    if ev.code in MEDIA_KEYS:                    # a speaker's / keyboard's play, pause, next, back, stop
                        if ev.value == 1: TOUCH["t"] = ms(); threading.Thread(target=music, args=(MEDIA_KEYS[ev.code],), daemon=True).start()
                        continue
                    if GAME["r"] is not None or TERM["t"] is not None: TOUCH["t"] = ms()
                    if ev.code in CTRL + ALT + SHIFT:
                        (mods.add if ev.value else mods.discard)(ev.code); continue
                    ctrl, alt, shift = bool(mods & set(CTRL)), bool(mods & set(ALT)), bool(mods & set(SHIFT))
                    if ev.value == 1 and ctrl and alt and ev.code == E.KEY_A:   # the apps menu
                        EV["game"] = "apps"; continue
                    if ev.value == 1 and ctrl and alt and ev.code == E.KEY_G:   # straight to the games
                        EV["game"] = "menu"; continue
                    if ev.value == 1 and ctrl and alt and ev.code == E.KEY_O:
                        EV["term"] = "toggle"; continue
                    if ev.value == 1 and ctrl and alt and ev.code in (E.KEY_M, E.KEY_N):   # music: play/pause, next
                        music("toggle" if ev.code == E.KEY_M else "next"); continue
                    if ev.value == 1 and ctrl and alt and ev.code == E.KEY_F:   # the screen's upside down: turn it
                        EV["wake"] = True; flip_screen(); continue
                    if GAME["r"] is not None and ev.code in (E.KEY_F6, E.KEY_F7):  # music in a game: F6 play/pause, F7 next
                        if ev.value == 1: music("toggle" if ev.code == E.KEY_F6 else "next")
                        continue
                    if GAME["r"] is not None and ev.code in (E.KEY_EQUAL, E.KEY_KPPLUS, E.KEY_MINUS, E.KEY_KPMINUS):
                        if ev.value in (1, 2): volume(5 if ev.code in (E.KEY_EQUAL, E.KEY_KPPLUS) else -5)   # + / -: volume
                        continue
                    if ev.value == 1 and ev.code == E.KEY_CAPSLOCK:
                        caps = not caps
                        for p_, d_ in devs.items():           # the desktop can't see it while we hold the keyboard
                            if info[p_]["kbd"]:
                                try: d_.set_led(E.LED_CAPSL, 1 if caps else 0)
                                except (OSError, AttributeError): pass
                        continue
                    if ev.code == E.KEY_F4 and TERM["t"] is None:                  # F4: Bluetooth on the screen
                        if ev.value == 1: EV["bt"] = "toggle"; TOUCH["t"] = ms()
                        continue
                    b = BT["b"]
                    if b is not None and TERM["t"] is None:                       # keys on the Bluetooth screen
                        if ev.value in (1, 2):
                            TOUCH["t"] = ms()
                            if ev.code in (E.KEY_UP, E.KEY_W): b.move(-1)
                            elif ev.code in (E.KEY_DOWN, E.KEY_S): b.move(1)
                            elif ev.value == 1 and ev.code in (E.KEY_ENTER, E.KEY_KPENTER, E.KEY_SPACE): b.act()
                            elif ev.value == 1 and ev.code in (E.KEY_DELETE, E.KEY_BACKSPACE): b.remove()
                            elif ev.value == 1 and ev.code == E.KEY_R: b.rescan()
                            elif ev.value == 1 and ev.code in (E.KEY_ESC, E.KEY_Q): EV["bt"] = "0"
                        continue
                    if ev.code == E.KEY_F7 and TERM["t"] is None:                  # F7: news <-> stocks; Shift+F7: scroll the other way
                        if ev.value == 1:
                            TOUCH["t"] = ms(); EV["scrollrev" if shift else "newsstock"] = True
                        continue
                    if ev.code == E.KEY_F9 and TERM["t"] is None and GAME["r"] is None:   # F9 on the pages
                        TOUCH["t"] = ms()
                        if ev.value == 1:
                            if shift:                                             # Shift+F9: previous page
                                EV["prev"] = True; f9["done"] = True; f9["tap"] = 0
                            elif f9["tap"] and ms() - f9["tap"] <= 400:           # the second tap: previous page
                                EV["prev"] = True; f9["done"] = True; f9["tap"] = 0
                            else: f9["at"] = ms(); f9["done"] = False             # wait: a tap or a hold?
                        elif not f9["done"] and ev.value == 2 and ms() - f9["at"] >= 500:
                            f9["done"] = True; EV["prev"] = True                  # still held after 0.5 s: back
                        elif not f9["done"] and ev.value == 0:
                            f9["done"] = True
                            if ms() - f9["at"] >= 500: EV["prev"] = True          # let go after 0.5 s: back
                            else: f9["tap"] = ms()            # a tap: next page, unless a second one follows
                        continue
                    if ev.code in (E.KEY_F8, E.KEY_F9) and TERM["t"] is None:     # F8 / F9: the screen's buttons
                        if ev.value == 1:
                            TOUCH["t"] = ms()
                            if GAME["r"] is not None:
                                KEYS.tap("pause" if ev.code == E.KEY_F8 else "quit")
                            elif ev.code == E.KEY_F9:
                                EV["prev" if shift else "next"] = True
                            elif LIVE["ctl"] is not None and LIVE["ctl"].page == P_SW:
                                EV["swreset" if shift else "sw"] = True
                            elif not shift:
                                EV["hold"] = True
                        continue
                    t = TERM["t"]
                    if t is not None:                     # typing into the terminal (held keys repeat)
                        if ev.code == E.KEY_ESC and ev.value == 1 and not (ctrl or alt or shift) and t.at_prompt():
                            EV["term"] = "0"; continue        # Esc at the prompt: back to the pages (in nano, vi... it's Esc)
                        if ev.value in (1, 2):
                            sp = SV.special_from_code(ev.code)
                            if sp: t.write(("\x1b" + sp) if alt and len(sp) == 1 else sp)
                            elif ev.code in table:
                                a, b = table[ev.code]
                                ch = b if shift else a
                                if caps and a.isalpha(): ch = a if shift else b
                                t.write(SV.chord(ch, ctrl, alt))
                        continue
                    if GAME["r"] is None: continue
                    gm = GAME["r"].game if GAME["r"].state == "play" else None
                    if gm is not None and getattr(gm, "wants_text", False):   # typing (the AI chat): every key is a letter
                        if ev.code == E.KEY_ESC:
                            if ev.value == 1 and getattr(gm, "esc_stays", lambda: False)(): KEYS.char("\x1b")
                            elif ev.value == 1: KEYS.down("quit")
                            elif ev.value == 0: KEYS.up("quit")
                        elif ev.code in (E.KEY_UP, E.KEY_DOWN, E.KEY_PAGEUP, E.KEY_PAGEDOWN):
                            a = "up" if ev.code in (E.KEY_UP, E.KEY_PAGEUP) else "down"
                            if ev.value in (1, 2): KEYS.tap(a)
                        elif ev.value in (1, 2):
                            if ev.code in (E.KEY_ENTER, E.KEY_KPENTER): KEYS.char("\r")
                            elif ev.code == E.KEY_BACKSPACE: KEYS.char("\b")
                            elif ev.code == E.KEY_TAB: KEYS.char("\t")
                            elif ev.code in table and not ctrl and not alt:
                                lo, hi = table[ev.code]; ch = hi if shift else lo
                                if caps and lo.isalpha(): ch = lo if shift else hi
                                KEYS.char(ch)
                        continue
                    if ev.value == 1:                          # letters for the games that use them (Doodle, Chess...)
                        if ev.code in (E.KEY_ENTER, E.KEY_KPENTER): KEYS.char("\r")
                        elif ev.code in table: KEYS.char(table[ev.code][0])
                    a = KEYMAP.get(ev.code)
                    if a:
                        if ev.value == 1: KEYS.down(a)
                        elif ev.value == 0: KEYS.up(a)
        except Exception as e:                        # never let one odd key stop the keyboard for good
            print("[tidy-oled] keyboard: %s: %s" % (e.__class__.__name__, e), file=sys.stderr)
            KBD["err"] = "had a hiccup (%s), carried on" % e.__class__.__name__
            time.sleep(0.5)
PAGE_TITLES = {"status": "Status", "watch": "Watch", "now_playing": "Now playing", "earth": "Sunlit earth", "news": "News",
               "affirmation": "Affirmation", "clock": "Big clock", "weather": "Weather", "temp_graph": "4-day temps",
               "world_time": "World time", "color": "Color of the day", "cpu_temp": "CPU temp", "messages": "Messages",
               "stopwatch": "Stopwatch", "cpu_speed": "CPU speed", "power": "Power & voltage", "cores": "Cores",
               "network": "Network", "top_cpu": "Top CPU", "top_ram": "Top RAM", "stocks": "Stocks", "keys": "Keys"}


def remote_state(local=True):
    ctl = LIVE["ctl"]
    if not ctl:
        return {"starting": True}
    left = 0 if ctl.held else max(0, ctl.page_len - (ms() - ctl.page_at))
    gr = GAME["r"]
    return {"version": VERSION, "host": S.host, "model": S.model, "screen": LIVE["screen"], "asleep": LIVE["asleep"],
            "game": (gr.state if gr.state == "menu" else gr.game.name) if gr else None,
            "game_state": gr.state if gr else None,
            "game_extra": gr.game.state() if gr and gr.game and gr.state != "menu" and hasattr(gr.game, "state") else None,
            "games": [{"id": c.name, "title": c.title} for c in GAMES_MOD.GAMES],
            "kbd": KBD["on"], "kbd_ok": KBD["ok"], "kbd_err": KBD["err"],
            "kbd_ago": int(time.time() - KBD["last"]) if KBD["last"] else None,
            "term": TERM["t"] is not None, "local": local, "mode": MODE["m"],
            "dim": CARE["dim"], "night": CARE["night"], "settings": SET, "fan": FAN["f"].status() if FAN["f"] and FAN["f"].pi5 else None,
            "case": CASE["c"].status() if CASE["c"] and CASE["c"].pi5 else None,
            "bt": BT["b"].state() if BT["b"] else None,
            "audio": dict(MP3["p"].state(), vol=VOL["v"]) if MP3["p"] else None,
            "midi": JB["j"].state() if JB["j"] else None,
            "page": PAGE_NAMES[ctl.page], "held": ctl.held, "spike": ctl.spike, "left": left, "len": ctl.page_len, "button": bool(ctl.button),
            "sw_run": ctl.sw_run, "sw_ms": ctl.sw_ms(), "n": LIVE["n"],
            "pages": [{"id": PAGE_NAMES[p], "title": PAGE_TITLES[PAGE_NAMES[p]], "ready": p == P_SW or ctl.ready(p),
                       "skip": PAGE_NAMES[p] in SKIP} for p in ORDER]}


# ====================================================================== updating from GitHub (the remote's Update button)
UPD_LOG = "/run/tidy-oled-update.log"
UPD = {"started": 0}


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def update_check():
    m = re.match(r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", CFG["update"]["repo"].strip())
    if not m:
        return {"error": "the [update] repo setting isn't a GitHub address"}
    owner, repo = m.groups(); br = CFG["update"]["branch"].strip() or "main"
    try:
        req = urllib.request.Request("https://raw.githubusercontent.com/%s/%s/%s/tidy_oled.py" % (owner, repo, br),
                                     headers={"User-Agent": "tidy-oled/" + VERSION, "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=12) as r:
            head = r.read(4000).decode("utf-8", "replace")
        latest = re.search(r'VERSION = "([^"]+)"', head).group(1)
    except Exception as e:
        return {"error": "couldn't reach GitHub (%s)" % e.__class__.__name__}
    note = ""
    try:
        c = fetch_json("https://api.github.com/repos/%s/%s/commits/%s" % (owner, repo, br), 10)
        note = plain(c["commit"]["message"].split("\n")[0])[:140]
    except Exception:
        pass
    return {"current": VERSION, "latest": latest, "newer": vtuple(latest) > vtuple(VERSION), "note": note,
            "can": os.path.exists("/etc/sudoers.d/tidy-oled") or os.path.exists("/usr/local/sbin/tidy-oled-update")}


def update_status():
    try:
        age = time.time() - os.path.getmtime(UPD_LOG)
        with open(UPD_LOG) as f: lines = [l.rstrip() for l in f if l.strip()]
    except OSError:
        return {"state": "none"}
    done = any(l.startswith("UPDATE-OK") for l in lines); failed = any(l.startswith("UPDATE-FAILED") for l in lines)
    state = "ok" if done else "failed" if failed else ("running" if age < 600 else "none")
    if state in ("ok", "failed") and age > 900: state = "none"
    steps = [l[3:] for l in lines if l.startswith("== ")]
    return {"state": state, "step": steps[-1] if steps else "", "reboot": any("Reboot once" in l for l in lines),
            "tail": lines[-6:], "version": VERSION}


def update_start():
    if update_status()["state"] == "running" and time.time() - UPD["started"] < 600:
        return {"ok": True}
    try:
        r = subprocess.run(["sudo", "-n", "/usr/local/sbin/tidy-oled-update"], capture_output=True, text=True, timeout=20)
    except Exception as e:
        return {"error": str(e)}
    if r.returncode != 0:
        return {"error": (r.stderr.strip().splitlines() or ["the updater couldn't start"])[-1] +
                         " - run sudo ./install.sh once by hand to turn the Update button on"}
    UPD["started"] = time.time()
    return {"ok": True}


def remote_server():
    import base64
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import urlparse, parse_qs
    html_path = os.path.join(HERE, "remote.html")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json"):
            b = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", kind); self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path in ("/", "/index.html"):
                with open(html_path, "rb") as f:
                    self.send(200, f.read(), "text/html; charset=utf-8")
            elif u.path == "/frame":
                self.send(200, json.dumps({"n": LIVE["n"], "asleep": LIVE["asleep"],
                                           "f": base64.b64encode(LIVE["frame"]).decode()}))
            elif u.path == "/state":
                self.send(200, json.dumps(remote_state(self.local())))
            elif u.path == "/audio/art":              # the album art of the song that's on
                data, mime = MP3["p"].art() if MP3["p"] else (None, None)
                if not data: return self.send(404, '{"error":"no art"}')
                self.send_response(200); self.send_header("Content-Type", mime or "image/jpeg")
                self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "max-age=3600")
                self.end_headers(); self.wfile.write(data)
            elif u.path == "/audio/list":             # the MP3s or the Opus files, for the remote's list
                mp = MP3["p"]; kind = (parse_qs(u.query).get("kind") or ["mp3"])[0]
                if not mp or kind not in APPS_MOD.KINDS: return self.send(200, "[]")
                out = []
                for p_ in mp.files(kind):
                    try: mb = round(os.path.getsize(p_) / 1048576, 1)
                    except OSError: mb = 0
                    out.append({"f": mp.rel(p_), "name": APPS_MOD.short(os.path.splitext(os.path.basename(p_))[0], 80), "mb": mb})
                self.send(200, json.dumps(out))
            elif u.path == "/update/check":
                self.send(200, json.dumps(update_check()))
            elif u.path == "/update/status":
                self.send(200, json.dumps(update_status()))
            else:
                self.send(404, '{"error":"not found"}')

        def local(self):
            return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

        def do_POST(self):
            u = urlparse(self.path); q = parse_qs(u.query, keep_blank_values=True)
            TOUCH["t"] = ms()
            c = u.path.strip("/")
            if c == "midi/upload":                    # a MIDI file dropped into the remote (the file is the body)
                j = JB["j"]
                try: n = int(self.headers.get("Content-Length") or 0)
                except ValueError: n = 0
                if not j or n <= 0: return self.send(400, '{"error":"no file"}')
                if n > MIDI.MAX_BYTES: return self.send(413, json.dumps({"error": "too big (8 MB at most)"}))
                data = self.rfile.read(n)
                try: r = j.add((q.get("name") or ["song.mid"])[0], data)
                except OSError as e: r = {"error": str(e)}
                return self.send(400 if "error" in r else 200, json.dumps(r))
            if c == "audio/upload":                   # an MP3 / Opus file dropped into the remote: into the Music folder
                mp = MP3["p"]
                try: n = int(self.headers.get("Content-Length") or 0)
                except ValueError: n = 0
                nm = os.path.basename((q.get("name") or [""])[0]).replace("\x00", "")
                if not mp or n <= 0 or not APPS_MOD.kind_of(nm) or nm.startswith("."):
                    return self.send(400, '{"error":"not an MP3 or Opus file"}')
                if n > 400 * 1048576: return self.send(413, '{"error":"too big (400 MB at most)"}')
                dest = os.path.join(mp.folder, nm); base, ext = os.path.splitext(dest); k = 2
                while os.path.exists(dest): dest = "%s (%d)%s" % (base, k, ext); k += 1
                try:
                    os.makedirs(mp.folder, exist_ok=True)
                    with open(dest + ".part", "wb") as f:
                        left = n
                        while left > 0:
                            chunk = self.rfile.read(min(1048576, left))
                            if not chunk: break
                            f.write(chunk); left -= len(chunk)
                    if left: os.remove(dest + ".part"); return self.send(400, '{"error":"it didn\'t all arrive"}')
                    os.replace(dest + ".part", dest); mp.forget()
                except OSError as e:
                    return self.send(500, json.dumps({"error": str(e)}))
                return self.send(200, json.dumps({"ok": True, "name": os.path.basename(dest)}))
            if c == "cmd" and q.get("c"):
                c = q["c"][0]
            if c == "update":
                return self.send(200, json.dumps(update_start()))
            if c in ("next", "prev", "hold", "sw", "swreset", "sleep", "wake", "gamequit", "newsstock", "scrollrev"):
                EV[c] = True
            elif c == "game":
                EV["game"] = (q.get("name") or ["menu"])[0]
            elif c == "fan":                          # the CPU fan: its speed, a test, the 40C start
                f = FAN["f"]; do = (q.get("do") or [""])[0]
                if not f or not f.pi5: return self.send(409, '{"error":"no Pi 5 fan"}')
                if do == "test": f.test()
                elif do == "early": f.toggle_early()
                elif do in ("0", "1", "2", "3", "4"): f.set(int(do))
                else: return self.send(400, '{"error":"bad fan command"}')
            elif c == "case":                         # the Pironman case: on / off, or one setting
                f = CASE["c"]; k = (q.get("k") or [""])[0]; v = (q.get("v") or [""])[0]
                if not f or not f.pi5: return self.send(409, '{"error":"no Pi 5"}')
                if k == "on": f.switch(v == "1")
                elif k == "fan_led": f.set(fan_led=v == "1")
                elif k in ("color", "effect", "bright", "fans", "leds"): f.set(**{k: v.lstrip("#").lower()})
                else: return self.send(400, '{"error":"bad case command"}')
            elif c == "kbd":
                KBD["on"] = (q.get("on") or ["0"])[0] == "1"; save_kbd(KBD["on"])
            elif c == "key" and q.get("k"):
                k = q["k"][0]
                if (q.get("d") or ["1"])[0] == "1": KEYS.down(k)
                else: KEYS.up(k)
            elif c == "keysclear":
                KEYS.clear()
            elif c == "bt":                             # Bluetooth
                do = (q.get("do") or [""])[0]; mac = (q.get("mac") or [""])[0].upper()
                if do in ("open", "close", "toggle"):
                    EV["bt"] = {"open": "1", "close": "0"}.get(do, "toggle")
                else:
                    b = BT["b"]
                    if b is None: return self.send(409, '{"error":"Bluetooth screen is not open"}')
                    if do == "scan": b.rescan()
                    elif re.fullmatch(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}", mac) and do in ("pair", "connect", "disconnect", "remove", "select"):
                        if do == "select": b.sel = mac; b.dirty = True
                        else: getattr(b, do)(mac)
                    else:
                        return self.send(400, '{"error":"bad Bluetooth command"}')
            elif c in ("mouse", "click"):              # the mouse over the remote's screen mirror
                try:
                    x = float((q.get("x") or ["-1"])[0]); y = float((q.get("y") or ["-1"])[0])
                except ValueError:
                    x = y = -1
                at = (x, y) if x >= 0 and y >= 0 else (None, None)
                if c == "mouse" and at[0] is not None:
                    d = (q.get("d") or [""])[0]
                    KEYS.point(at[0], at[1], int(d) if d in ("0", "1", "2") else None)
                elif c == "click": KEYS.click("R" if (q.get("b") or ["L"])[0] == "R" else "L", *at)
            elif c == "char" and q.get("k"):            # a letter for the games that use them
                k = q["k"][0]
                r_ = GAME["r"]; txt = r_ is not None and getattr(r_.game, "wants_text", False)
                if len(k) == 1 or k in ("\b",): KEYS.char(k if txt or k in ("\r", "\b") else k.lower())
            elif c == "set":
                if not change_setting((q.get("k") or [""])[0], (q.get("v") or [""])[0]):
                    return self.send(400, '{"error":"that setting or value is not allowed"}')
            elif c in ("term", "tkey"):                # the terminal: only from this Pi itself, never over the network
                if not self.local():
                    return self.send(403, '{"error":"the terminal only works on the Pi itself"}')
                if c == "term":
                    EV["term"] = (q.get("on") or ["toggle"])[0]
                elif TERM["t"] is not None and q.get("raw"):
                    TERM["t"].write(q["raw"][0])
                elif TERM["t"] is not None and q.get("k"):
                    k = q["k"][0]
                    ctrl = (q.get("ctrl") or ["0"])[0] == "1"; alt = (q.get("alt") or ["0"])[0] == "1"
                    if k in SV.NAMED: TERM["t"].write(("\x1b" if alt else "") + SV.NAMED[k])
                    elif len(k) == 1: TERM["t"].write(SV.chord(k, ctrl, alt))
                    else: TERM["t"].write(k.replace("\r\n", "\r").replace("\n", "\r"))   # pasted text
            elif c == "music" and (q.get("do") or [""])[0] in ("toggle", "next", "prev", "stop"):   # whatever is on
                music(q["do"][0])
            elif c == "audio" and MP3["p"]:           # MP3 / Opus: play, convert, the Pi's volume
                mp = MP3["p"]; do = (q.get("do") or [""])[0]; f = (q.get("f") or [""])[0]
                if do == "play":
                    path = mp.path_of(f)
                    if not path: return self.send(404, '{"error":"no such file"}')
                    if JB["j"] and JB["j"].playing: JB["j"].stop()      # one at a time
                    mp.play(path)
                elif do in ("toggle", "stop"): getattr(mp, do)()
                elif do in ("next", "prev"): mp.next(1 if do == "next" else -1)
                elif do == "convert":
                    err = mp.conv.start((q.get("del") or ["0"])[0] == "1", (q.get("br") or [""])[0],
                                        "opus" if (q.get("job") or [""])[0] == "opus" else "mp3")
                    if err: return self.send(409, json.dumps({"error": err}))
                elif do == "cancel": mp.conv.cancel()
                elif do == "shuffle": shuffle((q.get("on") or ["1"])[0] == "1")
                elif do == "vol":
                    try: set_volume(int(float((q.get("v") or ["50"])[0])))
                    except ValueError: return self.send(400, '{"error":"bad volume"}')
                elif do == "delete":
                    path = mp.path_of(f)
                    if not path: return self.send(404, '{"error":"no such file"}')
                    if path == mp.cur: mp.stop()
                    try: os.remove(path); mp.forget()
                    except OSError as e: return self.send(500, json.dumps({"error": str(e)}))
                else:
                    return self.send(400, '{"error":"bad music command"}')
            elif c == "midi" and JB["j"]:             # the MIDI jukebox
                j = JB["j"]; do = (q.get("do") or [""])[0]; name = (q.get("name") or [""])[0]
                if do in ("play", "toggle") and MP3["p"] and MP3["p"].cur: MP3["p"].stop()   # one at a time
                if do == "play": j.play(name or None)
                elif do in ("toggle", "next", "prev", "stop"): getattr(j, do)()
                elif do == "shuffle": shuffle((q.get("on") or ["0"])[0] == "1")      # (one shuffle for all the music)
                elif do == "vol":
                    try: j.set_volume(int(float((q.get("v") or ["70"])[0])))
                    except ValueError: return self.send(400, '{"error":"bad volume"}')
                elif do == "delete" and name:
                    if not j.remove(name): return self.send(404, '{"error":"no such song"}')
                else:
                    return self.send(400, '{"error":"bad music command"}')
            elif c == "goto" and q.get("page") and q["page"][0] in PAGE_NAMES:
                EV["goto"] = PAGE_NAMES.index(q["page"][0])
            else:
                return self.send(400, '{"error":"unknown command"}')
            self.send(200, '{"ok":true}')

    host = CFG["remote"]["listen"].strip() or "127.0.0.1"
    port = int(CFG["remote"]["port"])
    try:
        srv = ThreadingHTTPServer((host, port), H)
    except OSError as e:
        print("[tidy-oled] screen remote can't start on %s:%d (%s)" % (host, port, e), file=sys.stderr); return
    print("[tidy-oled] screen remote on http://%s:%d" % (host, port), file=sys.stderr)
    srv.serve_forever()


def connect_screen():
    try:
        scr = Screen(); LIVE["screen"] = True; return scr
    except Exception as e:                            # no screen (yet): keep going, the remote still shows it
        LIVE["screen"] = False
        print("[tidy-oled] no screen on I2C (%s) - running without it" % e, file=sys.stderr)
        return None


def main():
    scr = connect_screen(); scr_try = ms(); started = ms()
    threading.Thread(target=remote_server, daemon=True).start()
    splash(scr, "starting on " + model_name().title())
    threading.Thread(target=sys_loop, daemon=True).start()
    threading.Thread(target=net_loop, daemon=True).start()
    ctl = Carousel(); LIVE["ctl"] = ctl
    try:
        MP3["p"] = APPS_MOD.Mp3Player(CFG["mp3"]["folder"]); MP3["p"].conv.bitrate = CFG["mp3"]["opus_bitrate"].strip() or "32k"
        if MP3["p"].conv.bitrate not in APPS_MOD.QUALITY: MP3["p"].conv.bitrate = "32k"
    except Exception as e: print("[tidy-oled] MP3 player can't start (%s)" % e, file=sys.stderr)

    def hook(k, v):
        def f(): EV[k] = v; return "exit"
        return f
    def menu_update():                                # Apps > Utilities > Check for updates
        def go():
            note("CHECKING GITHUB...", 15); c = update_check()
            if c.get("error"): note(c["error"][:40].upper(), 4); return
            if not c["newer"]: note("UP TO DATE (v%s)" % VERSION, 3); return
            note("UPDATING TO v%s..." % c["latest"], 8); r = update_start()
            if r.get("error"): note("UPDATE: " + r["error"][:30].upper(), 5)
        threading.Thread(target=go, daemon=True).start()

    FAN["f"] = FAN_MOD.Fan(lambda: int(SET.get("fan_level", 0)), lambda n: change_setting("fan_level", n))
    CASE["c"] = CASE_MOD.Case(lambda: SET.get("case"), lambda d: change_setting("case", d))

    def menu_reboot():                                # Apps > Utilities > Reboot the Pi (pressed twice)
        note("REBOOTING...", 30)
        for cmd in (["sudo", "-n", "/usr/bin/systemctl", "reboot"], ["systemctl", "reboot"]):
            try:
                if subprocess.run(cmd, capture_output=True, timeout=15).returncode == 0: return
            except Exception: pass
        note("CAN'T REBOOT: RUN INSTALL.SH AGAIN", 5)
    APPS["a"] = APPS_MOD.Apps({"term": hook("term", "1"), "bt": hook("bt", "1"), "stopwatch": hook("goto", P_SW),
                               "sleep": hook("sleep", True), "flip": flip_screen, "jukebox": lambda: JB["j"],
                               "update": menu_update, "reboot": menu_reboot, "ai": AI_MOD.AI(), "fan": FAN["f"], "case": CASE["c"],
                               "viz": {"music": lambda c: music(c), "now": now_playing, "playing": is_playing,
                                       "shuffle": shuffle, "remember": lambda m: change_setting("viz_mode", m),
                                       "mode": lambda: SET.get("viz_mode", 0)},
                               "sw": {"ms": lambda: ctl.sw_ms(), "run": lambda: ctl.sw_run,
                                      "toggle": lambda: stopwatch(), "reset": lambda: stopwatch(reset=True)}}, MP3["p"])
    TICK["rev"] = bool(load_state().get("scroll_rev", False))   # Shift+F7's choice, from last time
    KBD["on"] = bool(load_state().get("kbd", True))   # on unless it was switched off in the remote
    try:
        JB["j"] = MIDI.Jukebox(CFG["midi"]["folder"], CFG["midi"]["soundfont"], STATE_PATH)
    except Exception as e:
        print("[tidy-oled] MIDI jukebox can't start (%s)" % e, file=sys.stderr)
    threading.Thread(target=kbd_loop, daemon=True).start()
    game_frame = 0

    def power(on):
        if scr:
            try: scr.power(on)
            except OSError: pass

    btn = None
    pin = CFG["screen"]["button_gpio"].strip()
    if pin and pin.lower() not in ("none", "off", "no"):
        try:
            from gpiozero import Button
            btn = Button(int(pin), pull_up=True, bounce_time=None)
        except Exception as e:
            print("[tidy-oled] no button on GPIO %s (%s)" % (pin, e), file=sys.stderr)
    signal.signal(signal.SIGUSR1, lambda *a: EV.__setitem__("next", True))
    signal.signal(signal.SIGUSR2, lambda *a: EV.__setitem__("hold", True))
    sysst = SV.SysState(); journal = SV.Journal(); view = SV.LogView(journal)
    booting = sysst.booting_at_start; ready_until = 0; ready_info = None; shut = False; sys_frame = 0
    upd_seen = 0; upd_st = None; updated_until = 0; updated_reboot = False
    us = update_status()                              # just updated (the installer restarted us)? say so
    if us["state"] == "ok" and time.time() - os.path.getmtime(UPD_LOG) < 120 and not booting:
        updated_until = ms() + 5000; updated_reboot = us["reboot"]

    def on_term(*a):                                  # stopped: at shutdown, a last picture; otherwise screen off
        going = ""
        if (SV.run(["systemctl", "is-system-running"], 1) == "stopping") or sysst.stopping:
            going = sysst.check_going() or "poweroff"
        if TERM["t"]: TERM["t"].close()
        try: CASE["c"].stop(dark=bool(going))
        except Exception: pass
        if going and scr:
            try:
                g.clear(); g.color = 1; SV.draw_goodbye(g, going); scr.show(bytes(g.to_ssd1306()))
            except OSError: pass
        else:
            power(False)
        os._exit(0)
    signal.signal(signal.SIGTERM, on_term)

    def stopwatch(reset=False):
        if reset: ctl.sw_run = False; ctl.sw_acc = 0
        elif ctl.sw_run: ctl.sw_acc += ms() - ctl.sw_start; ctl.sw_run = False
        else: ctl.sw_start = ms(); ctl.sw_run = True

    load_settings()
    if "shuffle" not in load_state().get("settings", {}) and JB["j"]:   # first time: the MIDI player's own shuffle
        SET["shuffle"] = bool(getattr(JB["j"], "shuffle", False))
    if MP3["p"]: MP3["p"].shuffle = bool(SET.get("shuffle"))
    if JB["j"]:
        try: JB["j"].set_shuffle(bool(SET.get("shuffle")))
        except Exception: pass
    if CASE["c"].pi5: threading.Thread(target=CASE["c"].loop, daemon=True).start()
    if FAN["f"].pi5: threading.Thread(target=FAN["f"].loop, daemon=True).start()
    SHIFTS = [(0, 0), (1, 0), (1, 1), (0, 1)]

    def is_night():
        n_start, n_end = hm(SET["night_start"]), hm(SET["night_end"])
        if SET["night"] not in ("dim", "off") or n_start is None or n_end is None or n_start == n_end or not clock_ok(): return False
        lt = time.localtime(); now_m = lt.tm_hour * 60 + lt.tm_min
        return (n_start <= now_m < n_end) if n_start < n_end else (now_m >= n_start or now_m < n_end)
    touch_seen = 0
    was_down = swallow = False; down_at = tap_at = 0
    last_frame = last_sec = 0; wake_at = ms(); asleep = False; last_unread = 0; off_by_hand = False
    spike_b = float(CFG["network"]["spike_kb"] or 0) * 1024; spike_last = spike_quiet = 0
    time.sleep(1.2)
    ctl.go(P_STATUS)
    while True:
        t = ms()
        if scr is None and t - scr_try > (1000 if t - started < 60000 else 15000):   # plugged in later? find it
            scr_try = t; scr = connect_screen()
            if scr and asleep: power(False)
        down = bool(btn and btn.is_pressed)
        if btn and not ctl.button:
            ctl.button = True
        if down and not was_down:
            down_at = t; wake_at = t
            if asleep:
                power(True); asleep = False; off_by_hand = False; swallow = True; last_frame = 0
        if not down and was_down:
            held = t - down_at
            if swallow: swallow = False
            elif held >= 3000:
                if ctl.page == P_SW: stopwatch(reset=True)
            elif held >= 1000:
                if ctl.page == P_SW: stopwatch()
            elif GAME["r"]: KEYS.tap("pause")             # playing: the button pauses
            elif tap_at and t - tap_at < 450: tap_at = 0; EV["next"] = True    # two taps: next page
            else: tap_at = t
        if tap_at and not down and t - tap_at >= 450: tap_at = 0; EV["hold"] = True   # one tap: hold / let go
        was_down = down

        # from the remote: the screen off / on by hand
        if EV["sleep"]:
            EV["sleep"] = False
            if not asleep: power(False); asleep = True; off_by_hand = True
        if EV["wake"]:
            EV["wake"] = False; wake_at = t
            if asleep: power(True); asleep = False; off_by_hand = False; last_frame = 0
        # the screen sleeps after a while without a press (not while music plays; a new message wakes it)
        if S.unread > last_unread or S.song or ctl.spike: wake_at = t
        last_unread = S.unread
        if any(EV[k] for k in ("next", "prev", "hold", "sw", "swreset", "newsstock", "scrollrev")) or EV["goto"] is not None:
            wake_at = t
            if asleep:                                # F8 / F9 (or the remote's buttons) on a dark screen: just wake it
                power(True); asleep = False; off_by_hand = False; last_frame = 0
                EV["next"] = EV["prev"] = EV["hold"] = EV["newsstock"] = EV["scrollrev"] = False
        if TOUCH["t"] != touch_seen:                  # something pressed on the remote or the keyboard
            touch_seen = TOUCH["t"]; wake_at = max(wake_at, touch_seen)
            if asleep and not off_by_hand: power(True); asleep = False; last_frame = 0
        idle = t - wake_at
        sleep_ms = SET["sleep_minutes"] * 60000; dim_ms = SET["dim_minutes"] * 60000; night_kind = SET["night"]
        night = is_night(); CARE["night"] = night
        nap = (sleep_ms and idle > sleep_ms) or (night and night_kind == "off" and idle > 60000)
        if nap and not asleep:
            power(False); asleep = True
        if not nap and asleep and not off_by_hand:
            power(True); asleep = False; last_frame = 0
        # ---- looking after the screen: dim when idle or at night, and move the picture now and then
        busy = MODE["m"] is not None or GAME["r"] is not None or TERM["t"] is not None or BT["b"] is not None
        dim = not busy and ((dim_ms and idle > dim_ms) or (night and night_kind == "dim" and idle > 60000))
        CARE["dim"] = bool(dim)
        if scr:
            try:
                # idle in the daytime: only a little dimmer; the low level is for the night
                lvl = (SET["dim_contrast"] if night else SET["day_dim_contrast"]) if dim else SET["contrast"]
                if PREVIEW["level"] is not None and t < PREVIEW["until"]: lvl = PREVIEW["level"]
                scr.set_level(lvl)
                if scr.flip != SET["flip"]: scr.set_flip(SET["flip"], LIVE["frame"])
                scr.shift = SHIFTS[int(time.time() // (SET["shift_minutes"] * 60)) % 4] if SET["pixel_shift"] and not busy else (0, 0)
            except OSError: pass
        # ---- booting, ready, shutting down: the system's own log on the screen
        mode = None
        if sysst.stopping:
            if not shut:
                shut = True
                while len(journal.q) > 6: journal.q.popleft()   # (the lines just before shutdown began)
                if TERM["t"]: TERM["t"].close(); TERM["t"] = None
                if BT["b"]: BT["b"].close(); BT["b"] = None
                GAME["r"] = None
            mode = "shutdown"
        elif booting:
            if not sysst.booting:                     # boot finished: say so for a few seconds
                booting = False; ready_until = t + 6000
                sa = SV.run(["systemd-analyze"], 5)
                m = re.search(r"=\s*(?:(\d+)min\s*)?([\d.]+)s", sa)
                secs = (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else SV.uptime()
                failed = len([l for l in SV.run(["systemctl", "--failed", "--no-legend", "--plain"]).splitlines() if l.strip()])
                n_units = len([l for l in SV.run(["systemctl", "list-units", "--type=service", "--state=running",
                                                  "--no-legend", "--plain"]).splitlines() if l.strip()])
                ready_info = (secs, failed, n_units)
            else:
                mode = "boot"
        if mode is None and t < ready_until: mode = "ready"
        if mode is None and UPD["started"] and time.time() - UPD["started"] < 600:   # installing an update
            if t - upd_seen > 500:
                upd_seen = t; upd_st = update_status()
            if upd_st and upd_st["state"] == "running": mode = "update"
        if mode is None and t < updated_until: mode = "updated"
        if mode is None and not sysst.stopping and not booting and len(journal.q) > 20:
            journal.q.clear()                         # (not showing the log: don't keep it)
        MODE["m"] = mode
        if mode:
            if asleep: power(True); asleep = False; off_by_hand = False
            wake_at = t
            if t - sys_frame >= 60:
                dt = (t - sys_frame) / 1000 if sys_frame else 0.06; sys_frame = t
                view.update(dt)
                g.clear(); g.color = 1; blink = (t // 400) % 2 == 0
                if mode == "boot": SV.draw_boot(g, view, sysst, blink)
                elif mode == "shutdown": SV.draw_shutdown(g, view, sysst, blink)
                elif mode == "update":
                    SV.topbar(g, "UPDATING", "NOW v" + VERSION)
                    g.set_font("f4x6")
                    for i, line in enumerate((upd_st or {}).get("tail", [])[-8:]):
                        g.fit(0, 15 + i * 6, re.sub(r"[^\x20-\x7e]", "", line.replace("== ", "> ")))
                elif mode == "updated":
                    g.set_font("helvB12"); g.centre(24, "UPDATED")
                    g.set_font("f6x10"); g.centre(40, "now version " + VERSION)
                    g.set_font("f5x7"); g.centre(60, "restart the Pi to finish" if updated_reboot else "all done")
                else: SV.draw_ready(g, ready_info[0], ready_info[1], S.ip, ready_info[2])
                fb = bytes(g.to_ssd1306()); LIVE["frame"] = fb; LIVE["n"] += 1; LIVE["asleep"] = False
                if scr:
                    try: scr.show(fb)
                    except OSError: scr = None; scr_try = t
            time.sleep(0.01)
            continue

        # ---- Bluetooth: F4 (Pi keyboard) or the remote's Bluetooth button
        if EV["bt"]:
            want = EV["bt"]; EV["bt"] = None
            if BT["b"] and want in ("toggle", "0"):
                BT["b"].close(); BT["b"] = None; ctl.page_at = t; last_frame = 0
            elif not BT["b"] and want in ("toggle", "1"):
                if TERM["t"]: TERM["t"].close(); TERM["t"] = None
                GAME["r"] = None; KEYS.clear()
                BT["b"] = BTV.Bt()
            if asleep: power(True); asleep = False; off_by_hand = False
        if BT["b"]:
            bb = BT["b"]; wake_at = t
            blink = (t // 400) % 2 == 0
            if bb.dirty or blink != getattr(bb, "_blink", None) or t - last_frame > 1000:
                bb._blink = blink; last_frame = t
                g.clear(); g.color = 1; bb.draw(g, blink)
                fb = bytes(g.to_ssd1306()); LIVE["frame"] = fb; LIVE["n"] += 1; LIVE["asleep"] = False
                if scr:
                    try: scr.show(fb)
                    except OSError: scr = None; scr_try = t
            time.sleep(0.02)
            continue

        # ---- the terminal: Ctrl+Alt+O (Pi keyboard) or the remote's Terminal button
        if EV["term"]:
            want = EV["term"]; EV["term"] = None
            if TERM["t"] and want in ("toggle", "0"):
                TERM["t"].close(); TERM["t"] = None; ctl.page_at = t; last_frame = 0
            elif not TERM["t"] and want in ("toggle", "1"):
                if BT["b"]: BT["b"].close(); BT["b"] = None
                try:
                    TERM["t"] = SV.OledTerm(HERE); GAME["r"] = None; KEYS.clear()
                except Exception as e:
                    print("[tidy-oled] terminal can't start:", e, file=sys.stderr)
            if asleep: power(True); asleep = False; off_by_hand = False
        if TERM["t"]:
            tt = TERM["t"]
            if not tt.alive:                          # typed exit
                tt.close(); TERM["t"] = None; ctl.page_at = t; last_frame = 0
            else:
                wake_at = t
                blink = (t // 500) % 2 == 0
                if tt.dirty or blink != getattr(tt, "_blink", None) or t - last_frame > 1000:
                    tt._blink = blink; last_frame = t
                    g.clear(); g.color = 1; tt.draw(g, blink)
                    fb = bytes(g.to_ssd1306()); LIVE["frame"] = fb; LIVE["n"] += 1; LIVE["asleep"] = False
                    if scr:
                        try: scr.show(fb)
                        except OSError: scr = None; scr_try = t
                time.sleep(0.015)
                continue

        # the games: open, played, closed
        if EV["game"]:
            name = EV["game"]; EV["game"] = None
            if TERM["t"]: TERM["t"].close(); TERM["t"] = None
            if BT["b"]: BT["b"].close(); BT["b"] = None
            if GAME["r"] is None: GAME["r"] = GAMES_MOD.Runner(KEYS, STATE_PATH, apps=APPS["a"])
            if name in ("menu", "apps", "games"): GAME["r"].open(name)
            else: GAME["r"].start(name)
            if asleep: power(True); asleep = False; off_by_hand = False
        if EV["gamequit"]:
            EV["gamequit"] = False
            if GAME["r"]: GAME["r"] = None; KEYS.clear(); ctl.page_at = t; last_frame = 0
        if GAME["r"]:
            wake_at = t
            if t - game_frame >= 33:                  # ~30 frames a second
                dt = (t - game_frame) / 1000 if game_frame else 0.033; game_frame = t
                try:
                    res = GAME["r"].update(dt)
                    if res != "exit": g.clear(); g.color = 1; GAME["r"].draw(g)
                except Exception as e:                # a bug in one game or app: back to the menu, not a restart
                    import traceback; traceback.print_exc()
                    r_ = GAME["r"]; res = None
                    try: r_.state = "menu"; r_.refresh()
                    except Exception: res = "exit"
                    note("OOPS: %s" % e.__class__.__name__.upper(), 3)
                    if res != "exit": g.clear(); g.color = 1; r_.draw(g)
                if res == "exit":
                    GAME["r"] = None; KEYS.clear(); ctl.page_at = t; last_frame = 0
                else:
                    if time.time() < OVERLAY["until"]:         # volume / song note, in the middle of the blue part
                        g.set_font("f5x7"); w = min(124, g.width(OVERLAY["text"]) + 8); x = (128 - w) // 2
                        g.color = 0; g.box(x, 17, w, 13); g.color = 1; g.frame(x, 17, w, 13); g.fit(x + 4, 27, OVERLAY["text"], x + w - 2)
                    fb = bytes(g.to_ssd1306()); LIVE["frame"] = fb; LIVE["n"] += 1; LIVE["asleep"] = False
                    if scr:
                        try: scr.show(fb)
                        except OSError as e:
                            print("[tidy-oled] screen:", e, file=sys.stderr); scr = None; scr_try = t
            time.sleep(0.005)
            continue
        game_frame = 0
        LIVE["asleep"] = asleep
        if asleep:
            time.sleep(0.04); continue

        redraw = False
        if EV["next"] or EV["prev"]:
            back = EV["prev"]; EV["next"] = EV["prev"] = False
            if ctl.spike: ctl.spike = False; spike_quiet = t + 60000   # moved on by hand: no jumping back for a minute
            ctl.prev() if back else ctl.next(); redraw = True
        if EV["goto"] is not None:
            p = EV["goto"]; EV["goto"] = None
            if ctl.spike: ctl.spike = False; spike_quiet = t + 60000
            ctl.go(p); redraw = True
            if p == P_SW and not ctl.button: ctl.held = True   # no button: the remote runs it, so stay there
        if EV["newsstock"]:                           # F7: the news, then the stocks, then the news...
            EV["newsstock"] = False
            p = P_STOCKS if ctl.page == P_NEWS else P_NEWS
            if not ctl.ready(p): p = P_NEWS if p == P_STOCKS else P_STOCKS
            if ctl.ready(p):
                if ctl.spike: ctl.spike = False; spike_quiet = t + 60000
                ctl.go(p); redraw = True
        if EV["scrollrev"]:                           # Shift+F7: news and stocks scroll the other way (remembered)
            EV["scrollrev"] = False; TICK["rev"] = not TICK["rev"]
            d = load_state(); d["scroll_rev"] = TICK["rev"]
            try:
                os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
                with open(STATE_PATH, "w") as f: json.dump(d, f)
            except OSError: pass
            ctl.note = "BACKWARDS" if TICK["rev"] else "FORWARDS"; ctl.note_at = ms() | 1; redraw = True
        if EV["hold"]:
            EV["hold"] = False; ctl.held = not ctl.held; ctl.note = ""; ctl.note_at = ms() | 1
            if not ctl.held: ctl.page_at = ms()
            redraw = True
        if EV["sw"] or EV["swreset"]:
            stopwatch(reset=EV["swreset"]); EV["sw"] = EV["swreset"] = False; redraw = True
        # a burst of network traffic: jump to the network page while it lasts, then carry on 5 s after it calms
        busy = spike_b > 0 and max(S.rx, S.tx) >= spike_b
        if busy and not ctl.spike and not ctl.held and t >= spike_quiet and "network" not in SKIP:
            ctl.spike = True; ctl.go(P_NET); redraw = True
        if ctl.spike:
            if ctl.page != P_NET: ctl.spike = False
            elif busy: spike_last = t; ctl.page_at = t
            elif t - spike_last > 5000: ctl.spike = False; ctl.next(); redraw = True
        if not ctl.held and t - ctl.page_at >= ctl.page_len: ctl.next(); redraw = True
        if not ctl.held and not ctl.ready(ctl.page) and ctl.page != P_STATUS: ctl.next(); redraw = True
        if redraw or (g.moving and t - last_frame >= 50) or t - last_sec >= 1000:
            last_frame = t
            if t - last_sec >= 1000: last_sec = t
            ctl.draw()
            fb = bytes(g.to_ssd1306())
            LIVE["frame"] = fb; LIVE["n"] += 1
            if scr:
                try:
                    scr.show(fb)
                except OSError as e:
                    print("[tidy-oled] screen:", e, file=sys.stderr); scr = None; scr_try = t
        time.sleep(0.01 if g.moving else 0.04)


# ====================================================================== pictures of every page (for checking, no screen needed)
def preview(folder):
    from PIL import Image
    os.makedirs(folder, exist_ok=True)
    S.model = "PI 400"; S.host = "pi400"; S.ip = "192.168.1.42"; S.rssi = -54; S.st_total = 64 * 2**30; S.st_used = 21 * 2**30
    S.ram_free = int(2.9 * 2**30); S.cpu_pct = 7; S.cpu_mhz = 1800; S.temp_c = 46.7; S.unread = 3
    S.song = "Fleetwood Mac - Dreams (2004 Remaster).mp3"
    S.wx = {"temp": 34, "code": 3, "hi": 38, "lo": 27, "lat": 42.33, "lon": -83.05, "city": "Detroit"}
    S.temps = [40, 38, 36, 35, 37, 41, 43, 39, 36, 33, 31, 30, 32, 36, 38, 35, 31, 29, 27, 26, 28, 33, 36, 34, 31, 29, 28, 27, 30, 35, 37, 36, 34]
    S.city_t = [21, 58, 46]
    S.news = ["Snow moves across the Great Lakes ahead of the holiday weekend", "Short one"]
    S.stocks = [("ANT", "97.17", "+1.20%"), ("NVDA", "181.46", "+0.84%"), ("AMD", "214.30", "-1.12%"), ("AAPL", "268.05", "+0.31%"),
                ("S&P 500", "6,812.10", "+0.42%"), ("Dow", "47,950.32", "-0.10%")]
    S.stock_mhz = 1800; S.max_mhz = 2000; S.governor = "ondemand"; S.volts_core = 0.8600; S.volts_sdram = 1.1000; S.throttled = 0x50000
    S.cores = [12, 48, 5, 91]; S.load = (0.84, 0.61, 0.40); S.ram_total = 4 * 2**30; S.swap_total = 512 * 2**20; S.swap_free = 470 * 2**20
    S.net_if = "wlan0"; S.rx_total = int(2.3 * 2**30); S.tx_total = 310 * 2**20
    S.rx_hist = [int(20000 + 15000 * math.sin(i / 4)) for i in range(45)] + [2400000, 3100000, 2900000, 3300000, 3000000, 2800000, 900000, 120000, 40000, 30000, 25000, 22000, 20000, 21000, 19000]
    S.tx_hist = [int(8000 + 6000 * math.cos(i / 5)) for i in range(45)] + [300000, 420000, 380000, 400000, 350000, 210000, 90000, 20000, 9000, 8000, 7000, 7000, 6000, 7000, 6000]
    S.rx, S.tx = S.rx_hist[-1], S.tx_hist[-1]
    S.top_cpu = [("chromium", 41.3), ("server.js", 12.0), ("Xwayland", 6.4)]; S.top_ram = [("chromium", 912 * 2**20), ("node", 210 * 2**20), ("wayfire", 96 * 2**20)]
    S.procs = 187
    ctl = Carousel(); ctl.button = True; ctl.sw_acc = 83400

    def save(name):
        img = Image.new("RGB", (W, H), (0, 0, 0)); pxl = img.load()
        for y in range(H):
            for x in range(W):
                if g.buf[y * W + x]:
                    pxl[x, y] = (255, 214, 64) if y >= 48 else (120, 200, 255)   # the two-colour module's look
        img.resize((W * 4, H * 4), Image.NEAREST).save(os.path.join(folder, name + ".png"))

    for i, p in enumerate(ORDER):
        ctl.go(p); ctl.page_at = ms() - 200
        ctl.draw(); save("%02d_%s" % (i + 1, PAGE_NAMES[p]))
    S.throttled = 0x50005; ctl.go(P_POWER); ctl.draw(); save("%02d_power_low_voltage" % (len(ORDER) + 1))
    S.rx_hist = S.rx_hist[:51]; S.rx = S.rx_hist[-1]; S.tx_hist = S.tx_hist[:51]; S.tx = S.tx_hist[-1]
    ctl.spike = True; ctl.go(P_NET); ctl.draw(); save("%02d_network_busy" % (len(ORDER) + 2))
    print("saved", len(ORDER) + 2, "pages to", folder)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--preview":
        preview(sys.argv[2])
    else:
        main()
