# Tidy OLED apps menu (Ctrl+Alt+A): folders of Games, Utilities, MP3, MIDI and Pictures (the Doodle drawings).
import os, re, signal, shutil, struct, subprocess, threading, time, zlib

MP3_EXTS = (".mp3",)


def short(name, n=24):
    name = re.sub(r"\.(mp3|mid|midi|kar|rmi|png)$", "", name, flags=re.I).replace("_", " ")
    return name if len(name) <= n else name[:n - 1] + "~"


# ====================================================================== MP3 player (mpg123, or ffplay / cvlc if that's what's there)
class Mp3Player:
    def __init__(self, folder="~/Music"):
        self.folder = os.path.expanduser(folder); self.proc = None; self.cur = None; self.paused = False
        self.list = []; self.lock = threading.RLock(); self.err = ""; self.on_start = None
        threading.Thread(target=self._loop, daemon=True).start()

    def files(self):
        out = []
        for root, dirs, fs in os.walk(self.folder):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in fs:
                if f.lower().endswith(MP3_EXTS): out.append(os.path.join(root, f))
            if len(out) > 2000: break
        out.sort(key=lambda p: os.path.basename(p).lower())
        return out

    def cmd(self, path):
        if shutil.which("mpg123"): return ["mpg123", "-q", path]
        if shutil.which("ffplay"): return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]
        if shutil.which("cvlc"): return ["cvlc", "--play-and-exit", "--quiet", path]
        return None

    def play(self, path):
        with self.lock:
            self._kill(); c = self.cmd(path)
            if not c: self.err = "install mpg123 to play MP3s"; return
            self.list = self.files()
            try:
                self.proc = subprocess.Popen(c, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                             start_new_session=True)
                self.cur = path; self.paused = False; self.err = ""
                if self.on_start: self.on_start()
            except OSError as e:
                self.err = str(e)

    def toggle(self):
        with self.lock:
            if not self.proc: return
            try: os.killpg(self.proc.pid, signal.SIGCONT if self.paused else signal.SIGSTOP); self.paused = not self.paused
            except OSError: pass

    def next(self):
        with self.lock:
            if not self.cur: return
            fs = self.list or self.files()
            if not fs: return
            i = fs.index(self.cur) if self.cur in fs else -1
            self.play(fs[(i + 1) % len(fs)])

    def stop(self):
        with self.lock: self._kill(); self.cur = None

    def _kill(self):
        p = self.proc; self.proc = None
        if p:
            try: os.killpg(p.pid, signal.SIGCONT); os.killpg(p.pid, signal.SIGTERM)
            except OSError: pass
            try: p.wait(1)
            except Exception: pass

    def _loop(self):                                   # a song ended by itself: the next one
        while True:
            time.sleep(0.5)
            with self.lock:
                if self.proc and not self.paused and self.proc.poll() is not None:
                    self.proc = None; self.next()

    def now_name(self):
        return short(os.path.basename(self.cur), 60) if self.cur and self.proc and not self.paused else ""


# ====================================================================== the Doodle drawings
def pictures_dir():
    try:
        d = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True, timeout=3).stdout.strip()
        if d and d != os.path.expanduser("~"): return d
    except Exception:
        pass
    return os.path.expanduser("~/Pictures")


def doodles():
    d = pictures_dir()
    try: fs = [os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(".png") and f.lower().startswith("tidy oled doodle")]
    except OSError: return []
    return sorted(fs, key=lambda p: os.path.getmtime(p), reverse=True)


def read_doodle(path):
    """A saved drawing back as 128 x 64 on/off pixels (Doodle saves 512 x 256, 4 pixels to one)."""
    with open(path, "rb") as f: data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n": raise ValueError("not a PNG")
    i = 8; w = h = 0; idat = b""; ctype = bits = 0
    while i < len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]; t = data[i + 4:i + 8]; body = data[i + 8:i + 8 + n]; i += 12 + n
        if t == b"IHDR": w, h, bits, ctype = struct.unpack(">IIBB", body[:10])
        elif t == b"IDAT": idat += body
    if bits != 8 or ctype != 2: raise ValueError("not a Doodle picture")
    raw = zlib.decompress(idat); stride = w * 3 + 1; sx, sy = w / 128, h / 64
    px = bytearray(128 * 64)
    for y in range(64):
        row = int(y * sy + sy / 2); off = row * stride
        if raw[off] != 0: raise ValueError("unexpected PNG filter")
        for x in range(128):
            j = off + 1 + int(x * sx + sx / 2) * 3
            px[y * 128 + x] = 1 if raw[j] + raw[j + 1] + raw[j + 2] > 150 else 0
    return px


class PictureView:
    """A Doodle drawing, full screen. Left / right: the others. E or Space: draw on it in Doodle."""
    name, title = "picture", "Picture"
    no_score = True

    def __init__(self, files, i, open_in_doodle):
        self.files = files; self.i = i; self.open_in_doodle = open_in_doodle; self.over = False; self.score = 0
        self.px = None; self.err = ""; self.load(); self.shown = time.time()

    def load(self):
        try: self.px = read_doodle(self.files[self.i]); self.err = ""
        except Exception as e: self.px = None; self.err = str(e)
        self.shown = time.time()

    def chars(self, cs):
        if "e" in cs and self.px is not None: self.open_in_doodle(self.px)

    def mouse(self, m):
        return ["right" for _ in m["clicks"]]

    def update(self, dt, presses, held):
        if not self.files: return
        if "right" in presses or "down" in presses: self.i = (self.i + 1) % len(self.files); self.load()
        if "left" in presses or "up" in presses: self.i = (self.i - 1) % len(self.files); self.load()
        if "fire" in presses and self.px is not None: self.open_in_doodle(self.px)

    def draw(self, g, best):
        if self.px is not None: g.buf[:] = self.px
        else: g.set_font("f5x7"); g.centre(30, "Can't open this one"); g.set_font("f4x6"); g.centre(40, self.err[:30])
        if time.time() - self.shown < 2.5:              # which one, for a moment
            nm = os.path.basename(self.files[self.i])[17:-4] if self.files else ""
            g.color = 0; g.box(0, 56, 128, 8); g.color = 1; g.set_font("f4x6")
            g.text(1, 63, "%d/%d %s" % (self.i + 1, len(self.files), nm)); g.text(128 - g.width("E: EDIT"), 63, "E: EDIT")


# ====================================================================== what's in the folders
class Apps:
    """The menu's folders. `hooks` reach the rest of Tidy OLED (terminal, Bluetooth, the pages, the MIDI jukebox)."""
    def __init__(self, hooks, mp3):
        self.h = hooks; self.mp3 = mp3

    def root(self):
        return [{"label": "Games", "kind": "folder", "open": self.games},
                {"label": "Utilities", "kind": "folder", "open": self.utilities},
                {"label": "MP3", "kind": "folder", "open": self.mp3_list},
                {"label": "MIDI", "kind": "folder", "open": self.midi_list},
                {"label": "Pictures", "kind": "folder", "open": self.pictures}]

    def games(self):
        import games
        return [{"label": c.title, "kind": "game", "name": c.name} for c in games.GAMES if c.name != "doodle"]

    def utilities(self):
        return [{"label": "Doodle (draw)", "kind": "game", "name": "doodle"},
                {"label": "Terminal", "kind": "action", "do": self.h["term"]},
                {"label": "Bluetooth", "kind": "action", "do": self.h["bt"]},
                {"label": "Stopwatch", "kind": "action", "do": self.h["stopwatch"]},
                {"label": "Screen off", "kind": "action", "do": self.h["sleep"]},
                {"label": "Back to the pages", "kind": "action", "do": lambda: "exit"}]

    def mp3_list(self):
        fs = self.mp3.files()
        items = []
        if self.mp3.cur:
            items.append({"label": "Resume" if self.mp3.paused else "Pause", "kind": "action", "do": self._mp3_toggle})
            items.append({"label": "Stop", "kind": "action", "do": self._mp3_stop})
        for p in fs:
            items.append({"label": short(os.path.basename(p)), "kind": "file", "playing": p == self.mp3.cur,
                          "do": (lambda p=p: self._mp3_play(p))})
        if not fs: items.append({"label": "(no MP3s in ~/Music)", "kind": "note"})
        if self.mp3.err: items.append({"label": self.mp3.err, "kind": "note"})
        return items

    def _mp3_play(self, p):
        jb = self.h["jukebox"]()
        if jb and jb.playing: jb.stop()                # one at a time
        self.mp3.play(p)

    def _mp3_toggle(self): self.mp3.toggle()
    def _mp3_stop(self): self.mp3.stop()

    def midi_list(self):
        jb = self.h["jukebox"]()
        if not jb: return [{"label": "(the MIDI player isn't running)", "kind": "note"}]
        items = []
        if jb.playing:
            items.append({"label": "Resume" if jb.paused else "Pause", "kind": "action", "do": jb.toggle})
            items.append({"label": "Stop", "kind": "action", "do": jb.stop})
        fs = jb.files()
        for f in fs:
            items.append({"label": short(f), "kind": "file", "playing": jb.playing and jb.cur == f,
                          "do": (lambda f=f: self._midi_play(jb, f))})
        if not fs: items.append({"label": "(drop MIDI files in the remote)", "kind": "note"})
        return items

    def _midi_play(self, jb, f):
        if self.mp3.cur: self.mp3.stop()
        jb.play(f)

    def pictures(self):
        fs = doodles()
        if not fs: return [{"label": "(no drawings yet: Utilities, Doodle)", "kind": "note"}]
        return [{"label": time.strftime("%b %d %H:%M", time.localtime(os.path.getmtime(p))), "kind": "picture", "files": fs, "i": i}
                for i, p in enumerate(fs)]
