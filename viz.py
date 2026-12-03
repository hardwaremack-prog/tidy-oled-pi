# The music visualizer (Apps > Visualizer, or the top of the MP3 / OPUS / MIDI folders): the same six looks as
# The Shelf's (bars, mirror, radial, kaleidoscope, starfield, scope), drawn from what the Pi is actually playing.
# The sound is listened to from the speakers' "monitor" (parec or pw-record) only while the visualizer is open.
import math, random, shutil, subprocess, threading, time

try:
    import numpy as np
except ImportError:
    np = None

RATE, CHUNK, NBARS = 22050, 512, 16
MODES = ["BARS", "MIRROR", "RADIAL", "KALEIDOSCOPE", "STARFIELD", "SCOPE"]


class Capture:
    """Reads what's going out to the speakers, a little at a time; stops by itself when nobody looks."""
    def __init__(self):
        self.wave = [0.0] * 256; self.bars = [0.0] * NBARS; self.level = 0.0; self.proc = None
        self.ok = None; self.seen = time.time(); self.lock = threading.Lock(); self.peak = 1e-3
        self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()

    @staticmethod
    def _cmd():
        if shutil.which("parec"):
            return ["parec", "-d", "@DEFAULT_MONITOR@", "--format=s16le", "--rate=%d" % RATE, "--channels=1",
                    "--latency-msec=40", "--client-name=Tidy OLED visualizer"]
        if shutil.which("pw-record"):
            return ["pw-record", "-P", "{ stream.capture.sink=true }", "--rate", str(RATE), "--channels", "1",
                    "--format", "s16", "-"]
        return None

    def _run(self):
        c = self._cmd()
        if not c: self.ok = False; return
        try:
            self.proc = subprocess.Popen(c, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        except OSError:
            self.ok = False; return
        win = [0.5 - 0.5 * math.cos(2 * math.pi * i / CHUNK) for i in range(CHUNK)]
        edges = [int(2 + (CHUNK / 2 - 2) * ((i / NBARS) ** 2)) for i in range(NBARS + 1)]     # low notes get more bars
        while time.time() - self.seen < 2:
            data = self.proc.stdout.read(CHUNK * 2)
            if not data or len(data) < CHUNK * 2:
                self.ok = False; break
            self.ok = True
            if np is not None:
                x = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
                spec = np.abs(np.fft.rfft(x * np.array(win, dtype=np.float32)))
                bands = [float(spec[edges[i]:max(edges[i] + 1, edges[i + 1])].mean()) for i in range(NBARS)]
                wave = x[::2][:256].tolist(); lvl = float(np.sqrt((x * x).mean()))
            else:                                            # no numpy: a slower, smaller sum does the same job
                import struct
                x = [v / 32768.0 for v in struct.unpack("<%dh" % CHUNK, data)]
                bands = []
                for i in range(NBARS):
                    k = (edges[i] + edges[i + 1]) // 2; re = im = 0.0
                    for n in range(0, CHUNK, 2):
                        a = 2 * math.pi * k * n / CHUNK; v = x[n] * win[n]; re += v * math.cos(a); im -= v * math.sin(a)
                    bands.append(math.hypot(re, im) / 4)
                wave = x[::2][:256]; lvl = math.sqrt(sum(v * v for v in x) / len(x))
            self.peak = max(self.peak * 0.995, max(bands) if bands else 0, 1e-3)
            with self.lock:
                # up at once, down gently (so the bars don't flicker)
                self.bars = [max(min(1.0, (v / self.peak) ** 0.7), b * 0.82) for v, b in zip(bands, self.bars)]
                self.wave = wave; self.level = lvl
        self.stop()

    def get(self):
        self.seen = time.time()
        if not self.thread.is_alive() and self.ok is not False:       # (it stopped while nobody looked) start again
            self.thread = threading.Thread(target=self._run, daemon=True); self.thread.start()
        with self.lock: return list(self.bars), list(self.wave), self.level

    def stop(self):
        p = self.proc; self.proc = None
        if p:
            try: p.kill(); p.wait(1)
            except Exception: pass


class Visualizer:
    """Up / Down: the next look. Space: play / pause. Left / Right: last / next song. S: shuffle. Esc: back."""
    name, title = "viz", "Visualizer"
    no_score = True

    def __init__(self, hooks, capture=None):
        self.h = hooks; self.over = False; self.score = 0; self.t = 0.0
        self.mode = int(hooks["mode"]() if callable(hooks.get("mode")) else hooks.get("mode", 0)) % len(MODES); self.cap = capture or Capture()
        self.peaks = [0.0] * NBARS; self.stars = [[random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(.1, 1)]
                                                  for _ in range(60)]
        self.flash = 1.5; self.scroll = 0.0; self.bars = [0.0] * NBARS; self.wave = [0.0] * 256; self.level = 0.0

    def chars(self, cs):
        for c in "".join(cs).lower():
            if c == "s": self.h["shuffle"](None); self.flash = 1.5
            elif c == "n": self.h["music"]("next")
            elif c == "p": self.h["music"]("prev")

    def update(self, dt, presses, held):
        self.t += dt; self.flash = max(0, self.flash - dt); self.scroll += dt
        if "up" in presses: self.mode = (self.mode - 1) % len(MODES); self.flash = 1.5; self.h["remember"](self.mode)
        if "down" in presses: self.mode = (self.mode + 1) % len(MODES); self.flash = 1.5; self.h["remember"](self.mode)
        if "fire" in presses: self.h["music"]("toggle")
        if "right" in presses: self.h["music"]("next")
        if "left" in presses: self.h["music"]("prev")
        self.bars, self.wave, self.level = self.cap.get()
        if self.cap.ok is False or not self.h["playing"]():           # nothing to hear: let it all settle
            self.bars = [0.0] * NBARS; self.wave = [0.0] * 256; self.level = 0.0
        for i, b in enumerate(self.bars): self.peaks[i] = max(b, self.peaks[i] - dt * 0.6)

    # ---- the six looks (the blue part, 128 x 48)
    def v_bars(self, g):
        w = 8
        for i, b in enumerate(self.bars):
            h = int(b * 44); x = i * w
            if h: g.box(x + 1, 46 - h, w - 2, h)
            g.hline(x + 1, 46 - int(self.peaks[i] * 44) - 2, w - 2)         # the little caps that fall slowly

    def v_mirror(self, g):                             # bass in the middle, mirrored out to both sides, up and down
        for i, b in enumerate(self.bars):
            h = int(b * 22)
            if h:
                g.box(64 + i * 4, 23 - h, 3, h * 2 + 1); g.box(61 - i * 4, 23 - h, 3, h * 2 + 1)

    def v_radial(self, g):
        cx, cy = 64, 23; r0 = 6 + min(5, self.level * 12)
        g.circle(cx, cy, int(r0))
        n = NBARS * 2
        for k in range(n):
            b = self.bars[k % NBARS if k < NBARS else n - 1 - k]
            a = 2 * math.pi * k / n + self.t * 0.4
            r1 = min(22, r0 + 2 + b * 11)
            g.line(int(cx + r0 * math.cos(a)), int(cy + r0 * math.sin(a)), int(cx + r1 * math.cos(a)), int(cy + r1 * math.sin(a)))

    def v_kaleido(self, g):
        cx, cy = 64, 23
        for i, b in enumerate(self.bars[:10]):
            if b < 0.05: continue
            r = 4 + i * 2 + b * 10; a0 = self.t * (0.6 + i * 0.08) + i
            for s in range(6):                                # six mirrored petals
                a = a0 + s * math.pi / 3
                x, y = cx + r * math.cos(a), cy + r * math.sin(a) * 0.85
                g.disc(int(x), int(y), 1 + int(b * 2))
                g.px(int(cx + r * 0.5 * math.cos(-a)), int(cy + r * 0.5 * math.sin(-a) * 0.85))

    def v_stars(self, g, dt=1 / 20):
        speed = 0.008 + self.level * 0.25 + self.bars[1] * 0.05
        for s in self.stars:
            s[2] -= speed
            if s[2] <= 0.05: s[0], s[1], s[2] = random.uniform(-1, 1), random.uniform(-1, 1), 1.0
            x = int(64 + s[0] / s[2] * 40); y = int(23 + s[1] / s[2] * 20)
            if 0 <= x < 128 and 0 <= y < 47:
                g.px(x, y)
                if s[2] < 0.35: g.px(x + 1, y)

    def v_scope(self, g):
        w = self.wave; n = len(w); prev = None
        top = max([abs(v) for v in w] + [0.05])           # fills the height whatever the volume
        for x in range(128):
            v = w[int(x * n / 128)] if n else 0
            y = int(23 - max(-1, min(1, v / top)) * 21)
            if prev is not None: g.line(x - 1, prev, x, y)
            prev = y

    def draw(self, g, best):
        [self.v_bars, self.v_mirror, self.v_radial, self.v_kaleido, self.v_stars, self.v_scope][self.mode](g)
        g.set_font("f4x6")
        if self.flash:                                          # the look's name, for a moment
            nm = MODES[self.mode] + ("  SHUFFLE ON" if self.h["shuffle"]() else "")
            g.color = 0; g.box(0, 0, g.width(nm) + 3, 7); g.color = 1; g.text(1, 6, nm)
        if self.cap.ok is False:
            g.color = 0; g.box(10, 18, 108, 11); g.color = 1; g.frame(10, 18, 108, 11); g.text(14, 26, "CAN'T HEAR THE SOUND")
        # the yellow strip: the song (sliding along when it's long), then the keys
        name = self.h["now"]() or "Nothing playing"
        g.set_font("f5x7"); w = g.width(name)
        if w <= 128: g.text((128 - w) // 2, 56, name)
        else:
            off = int(self.scroll * 20) % (w + 30)
            g.text(-off, 56, name); g.text(-off + w + 30, 56, name)
        g.set_font("f4x6")
        sh = "S:SHUF " + ("ON" if self.h["shuffle"]() else "OFF")
        g.text(0, 63, "UP/DN LOOK"); g.text(45, 63, "</> SONG"); g.text(127 - g.width(sh), 63, sh)
