# Tidy OLED apps menu (Ctrl+Alt+A): folders of Games, Utilities, MP3, MIDI and Pictures (the Doodle drawings).
import base64, os, random, re, sys, signal, shutil, struct, subprocess, threading, time, zlib

MP3_EXTS = (".mp3",)


def short(name, n=24):
    name = re.sub(r"\.(mp3|mid|midi|kar|rmi|png)$", "", name, flags=re.I).replace("_", " ")
    return name if len(name) <= n else name[:n - 1] + "~"


# ====================================================================== MP3 / Opus player, and turning MP3s into Opus
KINDS = {"mp3": (".mp3",), "opus": (".opus", ".ogg")}


def kind_of(path):
    e = os.path.splitext(path)[1].lower()
    return next((k for k, ex in KINDS.items() if e in ex), None)


def first_on_cpu():
    """The music player goes first when the CPU is busy (real-time, as the MIDI player does; else a better nice)."""
    try: os.sched_setscheduler(0, os.SCHED_RR, os.sched_param(40))
    except (OSError, AttributeError):
        try: os.nice(-5)
        except OSError: pass


class Mp3Player:
    """Plays the MP3s and Opus files in the Music folder (and its sub-folders), one after another."""
    def __init__(self, folder="~/Music"):
        self.folder = os.path.expanduser(folder); self.proc = None; self.cur = None; self.paused = False
        self.list = []; self.lock = threading.RLock(); self.err = ""; self.on_start = None
        self._cache = {}; self.conv = Converter(self); self.shuffle = False; self.history = []
        threading.Thread(target=self._loop, daemon=True).start()

    def files(self, kind="mp3"):
        """Every file of a kind under the Music folder, by name (looked up again at most every 3 s)."""
        c = self._cache.get(kind)
        if c and time.time() - c[0] < 3: return c[1]
        exts = KINDS[kind]; out = []
        for root, dirs, fs in os.walk(self.folder):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in fs:
                if f.lower().endswith(exts): out.append(os.path.join(root, f))
            if len(out) > 3000: break
        out.sort(key=lambda p: os.path.basename(p).lower())
        self._cache[kind] = (time.time(), out)
        return out

    def forget(self): self._cache = {}

    def cmd(self, path):
        # every player gets a big cushion of decoded sound (about a second), so a burst of CPU from a game, a build or
        # the AI doesn't make it run dry and stutter
        if shutil.which("mpv"):
            # the whole song is read into memory first (no waiting on the SD card mid-song), 2 s of sound ready ahead
            return ["mpv", "--no-video", "--really-quiet", "--no-terminal", "--audio-buffer=2", "--cache=yes",
                    "--demuxer-max-bytes=64MiB", "--demuxer-readahead-secs=600", "--audio-stream-silence=no", path]
        if path.lower().endswith(".mp3") and shutil.which("mpg123"): return ["mpg123", "-q", "-b", "1024", path]
        if shutil.which("ffplay"): return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path]
        if shutil.which("cvlc"): return ["cvlc", "--play-and-exit", "--quiet", path]
        return None

    def play(self, path, remember=True):
        with self.lock:
            if remember and self.cur and self.cur != path: self.history = (self.history + [self.cur])[-50:]
            self._kill(); c = self.cmd(path)
            if not c:
                self.err = "install ffmpeg to play Opus" if not path.lower().endswith(".mp3") else "install mpg123 to play MP3s"
                return
            self.list = self.files(kind_of(path) or "mp3")
            try:
                # (no forced PipeWire / Pulse latency: a huge one makes PipeWire keep re-timing the stream, and the
                # music speeds up and slows down, worst on Bluetooth; mpv's own 1 s cushion is enough)
                self.proc = subprocess.Popen(c, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                             start_new_session=True, preexec_fn=first_on_cpu)
                self.cur = path; self.paused = False; self.err = ""
                if self.on_start: self.on_start()
            except OSError as e:
                self.err = str(e)

    def toggle(self):
        with self.lock:
            if not self.proc: return
            try: os.killpg(self.proc.pid, signal.SIGCONT if self.paused else signal.SIGSTOP); self.paused = not self.paused
            except OSError: pass

    def next(self, step=1):
        with self.lock:
            if not self.cur: return
            fs = self.files(kind_of(self.cur) or "mp3")
            if not fs: return
            if self.shuffle and step < 0 and self.history:          # back, in shuffle: the song before
                p = self.history.pop()
                if p in fs: return self.play(p, remember=False)
            if self.shuffle and step > 0 and len(fs) > 1:          # a random one (not one of the last few)
                recent = set(self.history[-min(len(fs) - 1, 20):]) | {self.cur}
                pick = random.choice([f for f in fs if f not in recent] or [f for f in fs if f != self.cur])
                return self.play(pick)
            i = fs.index(self.cur) if self.cur in fs else -1
            self.play(fs[(i + step) % len(fs)])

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

    def rel(self, p): return os.path.relpath(p, self.folder)

    def path_of(self, rel):                           # a name from the remote, back to a file (only inside the Music folder)
        p = os.path.realpath(os.path.join(self.folder, rel))
        return p if p.startswith(os.path.realpath(self.folder) + os.sep) and os.path.isfile(p) else None

    def info(self):                                   # tags and album art of the song that's on (looked up once per song)
        c = self.cur
        if not c: return {}
        try: key = "%s|%d" % (c, os.path.getmtime(c))
        except OSError: key = c
        if getattr(self, "_info_key", None) != key:
            t = tags_of(c); data, mime = art_of(c)
            self._info = dict(t, art=bool(data), art_id=str(abs(hash(key)) % 10 ** 9)); self._art = (data, mime)
            self._info_key = key
        return self._info

    def art(self):
        self.info(); return getattr(self, "_art", (None, None))

    def state(self):
        return {"cur": self.rel(self.cur) if self.cur else None, "tags": self.info(), "kind": kind_of(self.cur) if self.cur else None,
                "name": short(os.path.splitext(os.path.basename(self.cur))[0], 60) if self.cur else "", "paused": self.paused,
                "playing": bool(self.cur and self.proc), "err": self.err, "folder": self.folder, "shuffle": self.shuffle,
                "mp3s": len(self.files("mp3")), "opus": len(self.files("opus")),
                "can_play_opus": bool(shutil.which("ffplay") or shutil.which("mpv") or shutil.which("cvlc")),
                "can_convert": bool(shutil.which("ffmpeg")), "conv": self.conv.state()}


# ---------------------------------------------------------------------- song tags and album art
try:
    import mutagen
    from mutagen.flac import Picture
except ImportError:
    mutagen = None

COVERS = ("cover.jpg", "folder.jpg", "front.jpg", "album.jpg", "cover.png", "folder.png", "front.png")


def _mime(data):
    return "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"


def art_of(path):
    """The album art of a song: (bytes, mime), or (None, None). Looks inside the file, then for cover.jpg beside it."""
    if mutagen:
        try:
            f = mutagen.File(path); t = f.tags if f else None
            if t is not None:
                if hasattr(t, "getall"):                                    # MP3: ID3 APIC frames, the front cover first
                    pics = t.getall("APIC")
                    if pics:
                        p = next((x for x in pics if x.type == 3), pics[0])
                        return p.data, p.mime if "/" in (p.mime or "") else _mime(p.data)
                for b in (t.get("metadata_block_picture") or []):          # Opus / Ogg
                    try:
                        p = Picture(base64.b64decode(b))
                        if p.data: return p.data, p.mime or _mime(p.data)
                    except Exception: pass
            if getattr(f, "pictures", None):                                 # FLAC
                return f.pictures[0].data, f.pictures[0].mime
        except Exception:
            pass
    if shutil.which("ffmpeg"):                                              # no mutagen: ffmpeg can pull it out
        try:
            r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-an", "-map", "0:v:0?",
                                "-frames:v", "1", "-c:v", "copy", "-f", "image2pipe", "-"], capture_output=True, timeout=20)
            if r.returncode == 0 and len(r.stdout) > 100: return r.stdout, _mime(r.stdout)
        except Exception:
            pass
    d = os.path.dirname(path)
    try: names = {n.lower(): n for n in os.listdir(d)}
    except OSError: names = {}
    for c in COVERS:
        if c in names:
            try:
                with open(os.path.join(d, names[c]), "rb") as fh: data = fh.read(8 * 1048576)
                return data, _mime(data)
            except OSError: pass
    return None, None


def tags_of(path):
    """Title, artist and album of a song (empty if it has none)."""
    out = {"title": "", "artist": "", "album": ""}
    if not mutagen: return out
    try:
        f = mutagen.File(path, easy=True)
        if f and f.tags:
            for k in out: out[k] = short((f.tags.get(k) or [""])[0], 80)
    except Exception:
        pass
    return out


def smaller_art(data):
    """Big pictures are shrunk to 600 px so the art doesn't take up more room than the song."""
    if len(data) < 250000 or not shutil.which("ffmpeg"): return data, _mime(data)
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "image2pipe", "-i", "-",
                            "-vf", "scale='min(600,iw)':-2", "-q:v", "4", "-f", "image2pipe", "-c:v", "mjpeg", "-"],
                           input=data, capture_output=True, timeout=30)
        if r.returncode == 0 and 100 < len(r.stdout) < len(data): return r.stdout, "image/jpeg"
    except Exception:
        pass
    return data, _mime(data)


def put_art(opus_path, data, mime):
    """Album art into an Opus file (a METADATA_BLOCK_PICTURE tag, the way Opus players look for it)."""
    if not mutagen or not data: return False
    p = Picture(); p.type = 3; p.mime = mime; p.desc = "Cover (front)"; p.data = data
    f = mutagen.File(opus_path)
    if f is None: return False
    if f.tags is None: f.add_tags()
    f.tags["metadata_block_picture"] = [base64.b64encode(p.write()).decode("ascii")]
    f.save()
    return True


QUALITY = {"24k": "Tiny: 24 kbps, mono", "32k": "Small: 32 kbps", "48k": "Medium: 48 kbps", "64k": "Good: 64 kbps",
           "96k": "Best: 96 kbps"}


class Converter:
    """MP3s into Opus (or big Opus files into smaller ones), with ffmpeg, one at a time in the background.
    An MP3 only goes once its Opus copy checks out; a shrunk Opus file only replaces the old one if it's smaller."""
    def __init__(self, player, bitrate="32k"):
        self.p = player; self.bitrate = bitrate; self.running = False; self.stop_req = False; self.job = "mp3"
        self.n = self.i = self.done = 0; self.failed = []; self.saved = 0; self.deleted = 0; self.name = ""; self.msg = ""

    @staticmethod
    def probe(path, what):                           # duration / bit_rate of a file (0 if it can't be read, -1 no ffprobe)
        if not shutil.which("ffprobe"): return -1
        try:
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=" + what, "-of", "csv=p=0", path],
                                 capture_output=True, text=True, timeout=30).stdout.strip()
            return float(out)
        except Exception:
            return 0

    def seconds(self, path): return self.probe(path, "duration")

    def start(self, delete_after, bitrate=None, job="mp3"):
        if self.running: return "already converting"
        if not shutil.which("ffmpeg"): return "ffmpeg isn't installed (run the installer again)"
        if bitrate in QUALITY: self.bitrate = bitrate
        if job == "opus":                             # shrink: every Opus file that's well above the chosen size
            todo = self.p.files("opus")
            if not todo: self.msg = "No Opus files yet"; return None
        else:
            todo = [m for m in self.p.files("mp3") if not os.path.exists(os.path.splitext(m)[0] + ".opus")
                    or delete_after]                    # (already converted, but its MP3 is to go: just tidy up)
            if not todo: self.msg = "Every MP3 already has an Opus copy (use Make smaller in OPUS)"; return None
        self.running = True; self.stop_req = False; self.job = job; self.n = len(todo)
        self.i = self.done = self.deleted = self.saved = 0; self.failed = []; self.msg = ""
        threading.Thread(target=self._run, args=(todo, delete_after, job), daemon=True).start()
        return None

    def cancel(self): self.stop_req = True

    def encode(self, src, dst):
        kbps = self.bitrate
        args = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-map", "0:a:0",
                "-map_metadata", "0", "-c:a", "libopus", "-b:a", kbps, "-vbr", "on", "-compression_level", "10"]
        if kbps == "24k": args += ["-ac", "1"]                     # so few bits sound better in mono
        if int(kbps[:-1]) <= 32: args += ["-cutoff", "12000"]
        r = subprocess.run(args + ["-f", "opus", dst], capture_output=True, text=True, timeout=1800)
        if r.returncode != 0 or not os.path.exists(dst) or os.path.getsize(dst) < 1024:
            raise RuntimeError((r.stderr.strip().splitlines() or ["ffmpeg failed"])[-1][:80])
        # the tags (title, artist, album, track, year...) come across with -map_metadata; the album art doesn't, so:
        data, mime = art_of(src)
        if data:
            try: put_art(dst, *smaller_art(data))
            except Exception as e: print("[tidy-oled] album art not kept for %s (%s)" % (src, e), file=sys.stderr)

    def same_length(self, a, b):
        x, y = self.seconds(a), self.seconds(b)
        return os.path.getsize(b) > 1024 and (x < 0 or (y > 0 and abs(x - y) < max(2.0, x * 0.02)))

    def _run(self, todo, delete_after, job):
        target = int(self.bitrate[:-1]) * 1000
        for k, src in enumerate(todo):
            if self.stop_req: self.msg = "Stopped after %d of %d" % (self.done, self.n); break
            self.i = k + 1; self.name = short(os.path.splitext(os.path.basename(src))[0], 40)
            out = os.path.splitext(src)[0] + ".opus"; tmp = out + ".part"
            try:
                if job == "opus":
                    br = self.probe(src, "bit_rate")
                    if 0 < br < target * 1.25: self.done += 1; continue      # already that small
                    self.encode(src, tmp)
                    if src == self.p.cur: raise RuntimeError("kept: it was playing")
                    if os.path.getsize(tmp) < os.path.getsize(src) and self.same_length(src, tmp):
                        self.saved += os.path.getsize(src) - os.path.getsize(tmp); os.replace(tmp, src); self.deleted += 1
                    else: os.remove(tmp)
                    self.done += 1; continue
                if not os.path.exists(out):
                    self.encode(src, tmp); os.replace(tmp, out)
                self.done += 1
                if delete_after:                           # only once the Opus copy plays for as long as the MP3
                    ok = self.same_length(src, out)
                    if ok and src != self.p.cur:
                        self.saved += os.path.getsize(src) - os.path.getsize(out); os.remove(src); self.deleted += 1
                    elif ok:
                        self.failed.append(os.path.basename(src) + " (kept: it was playing)")
                    else:
                        self.failed.append(os.path.basename(src) + " (kept: the Opus copy didn't check out)")
            except Exception as e:
                self.failed.append("%s: %s" % (os.path.basename(src), e))
                try: os.remove(tmp)
                except OSError: pass
        else:
            self.msg = ("Made %d of %d Opus files smaller" % (self.deleted, self.n) if job == "opus" else
                        "Converted %d of %d" % (self.done, self.n) + (", deleted %d MP3s" % self.deleted if delete_after else ""))
        self.running = False; self.p.forget()

    def state(self):
        return {"running": self.running, "job": self.job, "i": self.i, "n": self.n, "done": self.done, "name": self.name,
                "deleted": self.deleted, "saved_mb": round(self.saved / 1048576, 1), "failed": self.failed[-5:],
                "nfailed": len(self.failed), "msg": self.msg, "bitrate": self.bitrate, "quality": QUALITY}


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


# ====================================================================== a little system monitor
class SysMon:
    """CPU, memory, disk and temperature as bars, a tiny CPU graph, and Pi's face: happy when things are calm,
    puffing when busy, sweating when hot. The yellow strip: network up / down and how long it's been on."""
    name, title = "sysmon", "System"
    no_score = True

    def __init__(self):
        self.over = False; self.score = 0; self.hist = [0] * 40; self.at = 0
        self.cpu = self.mem = self.disk = 0; self.temp = None; self.up = self.down = 0.0; self.uptime = 0
        self.prev_cpu = self.prev_net = None; self.mem_txt = ""; self.clock = "--"; self.blink = 0; self.read()

    @staticmethod
    def _cpu():
        with open("/proc/stat") as f: v = [int(x) for x in f.readline().split()[1:]]
        idle = v[3] + (v[4] if len(v) > 4 else 0)
        return sum(v), idle

    @staticmethod
    def _net():
        rx = tx = 0
        with open("/proc/net/dev") as f:
            for line in f.readlines()[2:]:
                name, data = line.split(":", 1)
                if name.strip() == "lo": continue
                d = data.split(); rx += int(d[0]); tx += int(d[8])
        return time.time(), rx, tx

    def read(self):
        try:
            tot, idle = self._cpu()
            if self.prev_cpu:
                dt, di = tot - self.prev_cpu[0], idle - self.prev_cpu[1]
                self.cpu = max(0, min(100, round(100 * (dt - di) / dt))) if dt else 0
            self.prev_cpu = (tot, idle)
        except (OSError, ValueError): pass
        try:
            m = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    k, v = line.split(":", 1); m[k] = int(v.split()[0])
            used = m["MemTotal"] - m.get("MemAvailable", m.get("MemFree", 0))
            self.mem = round(100 * used / m["MemTotal"])
            self.mem_txt = "%.1f/%.0fG" % (used / 1048576, m["MemTotal"] / 1048576) if m["MemTotal"] > 1048576 else \
                "%d/%dM" % (used // 1024, m["MemTotal"] // 1024)
        except (OSError, ValueError, KeyError, ZeroDivisionError): pass
        try:
            st = os.statvfs("/"); self.disk = round(100 * (1 - st.f_bavail / st.f_blocks)) if st.f_blocks else 0
        except OSError: pass
        try:
            with open("/sys/class/thermal/thermal_zone0/temp") as f: self.temp = int(f.read()) / 1000
        except (OSError, ValueError): self.temp = None
        try:
            now = self._net()
            if self.prev_net and now[0] > self.prev_net[0]:
                dt = now[0] - self.prev_net[0]
                self.down = (now[1] - self.prev_net[1]) / dt; self.up = (now[2] - self.prev_net[2]) / dt
            self.prev_net = now
        except (OSError, ValueError, IndexError): pass
        try:
            with open("/proc/uptime") as f: self.uptime = int(float(f.read().split()[0]))
        except (OSError, ValueError): pass
        try:
            with open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq") as f: self.clock = "%dMHZ" % (int(f.read()) // 1000)
        except (OSError, ValueError): self.clock = "--"
        self.hist = self.hist[1:] + [self.cpu]

    def update(self, dt, presses, held):
        self.at += dt; self.blink += dt
        if self.at >= 1.0: self.at = 0; self.read()

    @staticmethod
    def rate(b):
        for u in ("B", "K", "M", "G"):
            if b < 1000 or u == "G": return ("%d%s" % (b, u)) if b >= 10 or u == "B" else ("%.1f%s" % (b, u))
            b /= 1024

    def face(self, g, cx, cy):
        hot = self.temp is not None and self.temp >= 70; busy = self.cpu >= 70
        g.circle(cx, cy, 10)
        if self.blink % 4 < 0.15:                      # a blink now and then
            g.hline(cx - 5, cy - 3, 3); g.hline(cx + 3, cy - 3, 3)
        elif busy:                                     # squinting with effort
            g.line(cx - 6, cy - 4, cx - 3, cy - 3); g.line(cx + 6, cy - 4, cx + 3, cy - 3)
        else:
            g.disc(cx - 4, cy - 3, 1); g.disc(cx + 4, cy - 3, 1)
        if busy or hot:                                # an "o" mouth: puffing
            g.circle(cx, cy + 4, 2)
        elif self.cpu >= 35:                           # a straight face: working
            g.hline(cx - 3, cy + 4, 7)
        else:                                          # a smile: all calm
            g.px(cx - 4, cy + 2); g.px(cx + 4, cy + 2); g.hline(cx - 3, cy + 3, 2); g.hline(cx + 2, cy + 3, 2); g.hline(cx - 1, cy + 4, 3)
        if hot:                                        # a drop of sweat
            g.px(cx + 11, cy - 6); g.vline(cx + 11, cy - 5, 2); g.hline(cx + 10, cy - 3, 3); g.px(cx + 11, cy - 2)
        else:                                          # rosy cheeks
            g.px(cx - 7, cy + 1); g.px(cx + 7, cy + 1)

    def draw(self, g, best):
        g.set_font("f4x6")
        rows = (("CPU", self.cpu, "%d%%" % self.cpu),
                ("TEMP", min(100, round(self.temp or 0)), "%dC" % round(self.temp) if self.temp is not None else "--"),
                ("RAM", self.mem, "%d%%" % self.mem), ("DISK", self.disk, "%d%%" % self.disk))
        for i, (lab, pct, val) in enumerate(rows):
            y = 2 + i * 11
            g.text(0, y + 6, lab)
            g.frame(18, y, 44, 7); g.box(19, y + 1, round(42 * max(0, min(100, pct)) / 100), 5)
            g.text(83 - g.width(val), y + 6, val)
        self.face(g, 106, 13)
        gx, gy, gh = 87, 33, 13                        # the CPU graph, the last 40 seconds
        g.frame(gx - 1, gy - 1, 42, gh + 2)
        for i, v in enumerate(self.hist):
            h = round(gh * v / 100)
            if h: g.vline(gx + i, gy + gh - h, h)
        # the yellow strip
        u = self.uptime; up = "%dd %dh" % (u // 86400, u // 3600 % 24) if u >= 86400 else "%dh %02dm" % (u // 3600, u // 60 % 60)
        g.triangle(1, 55, 5, 55, 3, 51); g.text(8, 56, self.rate(self.up))
        g.triangle(1, 58, 5, 58, 3, 62); g.text(8, 63, self.rate(self.down))
        g.text(40, 56, "CLOCK " + self.clock); g.text(40, 63, "ON " + up)
        g.text(127 - g.width("ESC"), 63, "ESC")


# ====================================================================== the stopwatch, with the keyboard
class StopwatchView:
    """The same stopwatch as the Stopwatch page, run from the keyboard. Space: start / stop. L or Enter: lap.
    R or Backspace: reset. Esc: back (it keeps running, and the page shows it)."""
    name, title = "stopwatch", "Stopwatch"
    no_score = True

    def __init__(self, sw):
        self.sw = sw; self.over = False; self.score = 0; self.laps = []; self.flash = 0

    @staticmethod
    def fmt(m_s, tenths=True):
        sec = m_s // 1000; h = sec // 3600; m = sec // 60 % 60
        if h: return "%d:%02d:%02d" % (h, m, sec % 60)
        return ("%02d:%02d.%d" % (m, sec % 60, m_s // 100 % 10)) if tenths else "%02d:%02d" % (m, sec % 60)

    def chars(self, cs):
        for c in "".join(cs).lower():                 # (cs: a list of the letters typed)
            if c in "l\r" and self.sw["run"]():
                self.laps.append(self.sw["ms"]()); self.flash = 0.6
            elif c in "r\x7f\b":
                self.sw["reset"](); self.laps = []

    def update(self, dt, presses, held):
        self.flash = max(0, self.flash - dt)
        if "fire" in presses: self.sw["toggle"]()

    def draw(self, g, best):
        m_s = self.sw["ms"](); run = self.sw["run"]()
        g.set_font("f5x7")
        g.text(0, 7, "STOPWATCH"); st = "RUNNING" if run else "STOPPED" if m_s else "READY"
        g.text(128 - g.width(st), 7, st); g.hline(0, 9, 128)
        b = self.fmt(m_s)
        g.set_font("logi32")
        if g.width(b) > 126: g.set_font("helvB18")
        g.centre(42 if not self.laps else 40, b)
        if self.flash and self.laps:                   # "LAP n" for a moment after L
            g.set_font("f5x7"); g.color = 0; g.box(40, 12, 48, 9); g.color = 1; g.centre(19, "LAP %d" % len(self.laps))
        g.set_font("f4x6")                             # the yellow strip: the last laps, then the keys
        if self.laps:
            last = self.laps[-2:]; n = len(self.laps)
            parts = ["L%d %s" % (n - len(last) + i + 1, self.fmt(t - (self.laps[n - len(last) + i - 1] if n - len(last) + i else 0)))
                     for i, t in enumerate(last)]
            g.text(0, 55, "  ".join(parts))
        else:
            g.text(0, 55, "SPACE START/STOP  L LAP")
        g.text(0, 63, "R RESET  ESC BACK (KEEPS GOING)")


# ====================================================================== what's in the folders
class Apps:
    """The menu's folders. `hooks` reach the rest of Tidy OLED (terminal, Bluetooth, the pages, the MIDI jukebox)."""
    def __init__(self, hooks, mp3):
        self.h = hooks; self.mp3 = mp3; self.reboot_ask = 0

    def _soundcheck(self):
        from soundcheck import SoundCheck
        return SoundCheck()

    def _fan(self):
        from fan import FanView
        return FanView(self.h["fan"])

    def _clock(self):
        from clockset import ClockView
        return ClockView(*self.h["clock"])

    def _case(self):
        from pironman import CaseView
        return CaseView(self.h["case"])

    def _wifi(self):
        from wifi import WifiView
        if not hasattr(self, "_wf"):
            import wifi; self._wf = wifi.Wifi()              # (one, so the list is still there next time)
        return WifiView(self._wf)

    def _ai_chat(self):
        from aichat import AIChat
        return AIChat(self.h["ai"])

    def _ai_label(self):                               # "Turn AI off (640MB)" / "Turn AI on"
        ai = self.h.get("ai")
        if ai is None: return "AI: not here"
        if ai.switching: return "AI: turning %s..." % ai.switching
        st = ai.status(fresh=True)
        if not st["installed"]: return "AI: not installed"
        return ("Turn AI off (%dMB)" % st["mb"]) if st["on"] else "Turn AI on"

    def _ai_switch(self):
        ai = self.h.get("ai")
        if ai is None or not ai.status()["installed"]: return
        ai.switch(not ai.status()["on"])

    def _reboot_label(self):
        return "Sure? Space again: reboot" if time.time() - self.reboot_ask < 5 else "Reboot the Pi"

    def _reboot(self):                                 # twice, so a slip doesn't reboot it
        if time.time() - self.reboot_ask < 5: return self.h["reboot"]()
        self.reboot_ask = time.time()

    def root(self):
        return [{"label": "Games", "kind": "folder", "open": self.games},
                {"label": "Utilities", "kind": "folder", "open": self.utilities},
                {"label": "MP3", "kind": "folder", "open": self.mp3_list},
                {"label": "OPUS", "kind": "folder", "open": self.opus_list},
                {"label": "MIDI", "kind": "folder", "open": self.midi_list},
                {"label": "Pictures", "kind": "folder", "open": self.pictures},
                {"label": "Visualizer", "kind": "view", "make": self._viz}]

    def games(self):
        import games
        return [{"label": c.title, "kind": "game", "name": c.name} for c in games.GAMES if c.name != "doodle"]

    def utilities(self):
        return [{"label": "Doodle (draw)", "kind": "game", "name": "doodle"},
                {"label": "Terminal", "kind": "action", "do": self.h["term"]},
                {"label": "Bluetooth", "kind": "action", "do": self.h["bt"]},
                {"label": "System monitor", "kind": "view", "make": SysMon},
                {"label": "CPU fan", "kind": "view", "make": self._fan},
                {"label": "Case lights + fans", "kind": "view", "make": self._case},
                {"label": "Wi-Fi", "kind": "view", "make": self._wifi},
                {"label": "Sound check", "kind": "view", "make": self._soundcheck},
                {"label": "AI Chat", "kind": "view", "make": self._ai_chat},
                {"label": self._ai_label(), "kind": "action", "do": self._ai_switch},
                {"label": "Stopwatch", "kind": "view", "make": lambda: StopwatchView(self.h["sw"])} if "sw" in self.h
                else {"label": "Stopwatch", "kind": "action", "do": self.h["stopwatch"]},
                {"label": "Clock settings", "kind": "view", "make": self._clock},
                {"label": "Flip screen", "kind": "action", "do": self.h["flip"]},
                {"label": "Screen off (F8: on)", "kind": "action", "do": self.h["sleep"]},
                {"label": "Check for updates", "kind": "action", "do": self.h["update"]},
                {"label": self._reboot_label(), "kind": "action", "do": self._reboot},
                {"label": "Back to the pages", "kind": "action", "do": lambda: "exit"}]

    def opus_list(self): return self.mp3_list("opus")

    def mp3_list(self, kind="mp3"):
        fs = self.mp3.files(kind)
        items = self._music_top()
        if self.mp3.cur:
            items.append({"label": "Resume" if self.mp3.paused else "Pause", "kind": "action", "do": self._mp3_toggle})
            items.append({"label": "Stop", "kind": "action", "do": self._mp3_stop})
        for p in fs:
            items.append({"label": short(os.path.basename(p)), "kind": "file", "playing": p == self.mp3.cur,
                          "do": (lambda p=p: self._mp3_play(p))})
        if not fs: items.append({"label": "(no %s files in ~/Music)" % kind.upper(), "kind": "note"})
        if self.mp3.err: items.append({"label": self.mp3.err, "kind": "note"})
        return items

    def _mp3_play(self, p):
        jb = self.h["jukebox"]()
        if jb and jb.playing: jb.stop()                # one at a time
        self.mp3.play(p)

    def _music_top(self):                              # the first two lines of every music folder
        if "viz" not in self.h: return []
        return [{"label": "Visualizer", "kind": "view", "make": self._viz},
                {"label": "Shuffle: " + ("ON" if self.h["viz"]["shuffle"]() else "OFF"), "kind": "action",
                 "do": lambda: self.h["viz"]["shuffle"](None)}]

    def _viz(self):
        from viz import Visualizer
        return Visualizer(self.h["viz"])

    def _mp3_toggle(self): self.mp3.toggle()
    def _mp3_stop(self): self.mp3.stop()

    def midi_list(self):
        jb = self.h["jukebox"]()
        if not jb: return [{"label": "(the MIDI player isn't running)", "kind": "note"}]
        items = self._music_top()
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
