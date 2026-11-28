# Tidy OLED -- the MIDI jukebox: MIDI files dropped into the remote (or copied into the folder) play one after
# another on the Pi's own sound (HDMI, or Bluetooth headphones paired with F4), through FluidSynth, while you
# play the games. When a song ends the next one starts by itself, and after the last one it goes back to the first.

import json, os, random, re, shutil, signal, subprocess, tempfile, threading, time

EXTS = (".mid", ".midi", ".kar", ".rmi")
MAX_BYTES = 8 * 1024 * 1024
SF_DIRS = ("/usr/share/sounds/sf2", "/usr/share/soundfonts", "/usr/share/sounds/sf3")
SF_LIKE = ("default-GM.sf2", "FluidR3_GM.sf2", "FluidR3_GM.sf3", "TimGM6mb.sf2", "default-GM.sf3")


def nice_name(fn):
    n = re.sub(r"\.(mid|midi|kar|rmi)$", "", fn, flags=re.I)
    return n.replace("_", " ").strip() or fn


def is_midi(head):
    return head[:4] == b"MThd" or (head[:4] == b"RIFF" and head[8:12] == b"RMID")


class Jukebox:
    def __init__(self, folder, soundfont="", state_path=None):
        self.folder = os.path.expanduser(folder or "~/Music/MIDI")
        self.sf_cfg = soundfont.strip()
        self.state_path = state_path
        self.lock = threading.RLock()
        self.proc = None; self.errf = None
        self.cur = None                    # the file name playing (or paused)
        self.playing = False               # True from Play until Stop (also while paused)
        self.paused = False
        self.started = 0.0; self.paused_at = 0.0; self.paused_total = 0.0
        self.shuffle = False; self.vol = 70
        self.history = []
        self.err = ""; self.driver = "pulseaudio"; self.quick = 0; self.dfail = 0
        self.vol_done = None; self.vol_tries = 0
        self.changed = 0                   # bumps when the song changes (the OLED shows its name)
        self._files = []; self._mt = None
        self._load()
        threading.Thread(target=self._loop, daemon=True).start()

    # ---------------------------------------------------------------- the folder
    def files(self):
        try:
            mt = os.stat(self.folder).st_mtime
        except OSError:
            self._files = []; self._mt = None; return []
        if mt != self._mt:
            try:
                fs = [f for f in os.listdir(self.folder) if f.lower().endswith(EXTS) and os.path.isfile(os.path.join(self.folder, f))]
            except OSError:
                fs = []
            self._files = sorted(fs, key=lambda s: s.lower()); self._mt = mt
        return self._files

    def safe_name(self, name):
        name = os.path.basename(str(name).replace("\\", "/")).strip()
        name = re.sub(r'[\x00-\x1f<>:"|?*]', "", name).strip(". ")
        if not name.lower().endswith(EXTS):
            name = (name or "song") + ".mid"
        return name[:120]

    def add(self, name, data):
        if len(data) > MAX_BYTES:
            return {"error": "%s is too big (8 MB at most)" % name}
        if not is_midi(data[:16]):
            return {"error": "%s isn't a MIDI file" % name}
        os.makedirs(self.folder, exist_ok=True)
        fn = self.safe_name(name); base, ext = os.path.splitext(fn); n = 2
        while os.path.exists(os.path.join(self.folder, fn)):
            with open(os.path.join(self.folder, fn), "rb") as f:
                if f.read() == data: return {"ok": True, "name": fn, "same": True}   # the same song again
            fn = "%s (%d)%s" % (base, n, ext); n += 1
        tmp = os.path.join(self.folder, ".upload-" + fn)
        with open(tmp, "wb") as f: f.write(data)
        os.replace(tmp, os.path.join(self.folder, fn))
        return {"ok": True, "name": fn}

    def remove(self, name):
        with self.lock:
            fn = os.path.basename(name)
            if fn not in self.files(): return False
            if fn == self.cur:
                if self.playing and len(self.files()) > 1: self._go(self._after(fn))
                else: self.stop()
            try: os.remove(os.path.join(self.folder, fn))
            except OSError: return False
            self.history = [h for h in self.history if h != fn]
            return True

    # ---------------------------------------------------------------- what's needed to play
    def soundfont(self):
        if self.sf_cfg and os.path.isfile(os.path.expanduser(self.sf_cfg)):
            return os.path.expanduser(self.sf_cfg)
        for d in SF_DIRS:
            for n in SF_LIKE:
                if os.path.isfile(os.path.join(d, n)): return os.path.join(d, n)
        for d in SF_DIRS:
            try:
                for n in sorted(os.listdir(d)):
                    if n.lower().endswith((".sf2", ".sf3")): return os.path.join(d, n)
            except OSError:
                pass
        return None

    def ready(self):
        if not shutil.which("fluidsynth"):
            return "needs FluidSynth: press Check for updates, or run sudo ./install.sh again"
        if not self.soundfont():
            return "needs a sound font: sudo apt install fluid-soundfont-gm"
        return ""

    # ---------------------------------------------------------------- controls
    def play(self, name=None):
        with self.lock:
            fs = self.files()
            if not fs: self.err = "drop some MIDI files in first"; return
            if name is not None and name not in fs: return
            if name is None and self.playing:
                if self.paused: self._resume()
                return
            self.err = ""; self.quick = 0; self.dfail = 0
            self._go(name or (self.cur if self.cur in fs else (random.choice(fs) if self.shuffle else fs[0])))

    def toggle(self):
        with self.lock:
            if not self.playing: self.play()
            elif self.paused: self._resume()
            else: self._pause()

    def next(self):
        with self.lock:
            fs = self.files()
            if not fs: return
            self.err = ""; self.quick = 0; self.dfail = 0
            self._go(self._after(self.cur))

    def prev(self):
        with self.lock:
            fs = self.files()
            if not fs: return
            self.err = ""; self.quick = 0; self.dfail = 0
            if self.playing and self.elapsed() > 3:        # a few seconds in: back to the start of this song
                return self._go(self.cur, back=True)
            while self.history and self.history[-1] not in fs: self.history.pop()
            if self.shuffle and self.history:
                return self._go(self.history.pop(), back=True)
            i = fs.index(self.cur) if self.cur in fs else 0
            self._go(fs[(i - 1) % len(fs)], back=True)

    def stop(self):
        with self.lock:
            self.playing = False; self.paused = False; self._kill()

    def set_shuffle(self, on):
        with self.lock: self.shuffle = bool(on); self._save()

    def set_volume(self, v):
        with self.lock:
            self.vol = max(0, min(100, int(v))); self.vol_done = None; self.vol_tries = 0; self._save()

    def elapsed(self):
        if not self.playing or not self.started: return 0
        now = self.paused_at if self.paused else time.time()
        return max(0, now - self.started - self.paused_total)

    def state(self):
        with self.lock:
            fs = self.files()
            return {"files": [{"f": f, "name": nice_name(f)} for f in fs[:500]], "count": len(fs),
                    "cur": self.cur if self.playing else None, "name": nice_name(self.cur) if self.playing and self.cur else "",
                    "playing": self.playing, "paused": self.paused, "shuffle": self.shuffle, "vol": self.vol,
                    "at": int(self.elapsed()), "err": self.ready() or self.err, "folder": self.folder.replace(os.path.expanduser("~"), "~", 1)}

    def now_name(self):                     # for the OLED's Now playing page
        return nice_name(self.cur) if self.playing and not self.paused and self.cur else ""

    # ---------------------------------------------------------------- inside
    def _after(self, cur):
        fs = self.files()
        if not fs: return None
        if self.shuffle and len(fs) > 1:
            recent = set(self.history[-max(1, len(fs) // 2):]) | {cur}
            pick = [f for f in fs if f not in recent] or [f for f in fs if f != cur]
            return random.choice(pick)
        i = fs.index(cur) if cur in fs else -1
        return fs[(i + 1) % len(fs)]

    def _go(self, name, back=False):
        if not name: return self.stop()
        if self.cur and self.playing and not back and self.cur != name:
            self.history.append(self.cur); self.history = self.history[-200:]
        self._kill()
        self.cur = name; self.playing = True; self.paused = False
        self.changed += 1                   # (the loop starts it)

    def _pause(self):
        if self.proc and self.proc.poll() is None:
            self._sig(self.proc, signal.SIGSTOP)
        self.paused = True; self.paused_at = time.time()

    def _resume(self):
        if self.proc and self.proc.poll() is None:
            self._sig(self.proc, signal.SIGCONT)
        if self.paused: self.paused_total += time.time() - self.paused_at
        self.paused = False

    def _kill(self):
        p = self.proc; self.proc = None
        if p and p.poll() is None:
            self._sig(p, signal.SIGCONT); self._sig(p, signal.SIGTERM)
            try: p.wait(2)
            except Exception: self._sig(p, signal.SIGKILL)
        self._closeerr()

    @staticmethod
    def _first_on_cpu():                # the music gets the CPU before the games and the desktop (if allowed)
        try: os.sched_setscheduler(0, os.SCHED_RR, os.sched_param(40))
        except (OSError, AttributeError):
            try: os.nice(-5)
            except OSError: pass

    @staticmethod
    def _sig(p, sg):                    # (its own process group: FluidSynth and anything it started)
        try: os.killpg(p.pid, sg)
        except OSError:
            try: p.send_signal(sg)
            except OSError: pass

    def _closeerr(self):
        if self.errf:
            try: self.errf.close()
            except OSError: pass
            self.errf = None

    def _start(self):
        sf = self.soundfont()
        why = self.ready()
        if why:
            self.err = why; self.playing = False; return
        path = os.path.join(self.folder, self.cur)
        gain = 0.6 if self.driver == "pulseaudio" else round(0.9 * self.vol / 100, 2)
        # smooth over choppy: bigger sound buffers (fine for music), 48 kHz like the desktop's sound server (no
        # resampling), chorus off and fewer voices (less work), two cores, and first call on the CPU (below)
        cmd = ["fluidsynth", "-ni", "-q", "-a", self.driver, "-g", str(gain), "-r", "48000", "-z", "2048", "-c", "8",
               "-C", "0", "-o", "synth.polyphony=128", "-o", "synth.cpu-cores=2", "-o", "audio.realtime-prio=60",
               "-o", "player.reset-synth=1", sf, path]
        self.errf = tempfile.TemporaryFile()
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=self.errf,
                                         start_new_session=True, preexec_fn=self._first_on_cpu)
        except OSError as e:
            self.err = str(e); self.playing = False; self._closeerr(); return
        self.started = time.time(); self.paused_total = 0.0; self.vol_done = None; self.vol_tries = 0

    def _errtext(self):
        try:
            self.errf.seek(0)
            lines = [l.strip() for l in self.errf.read().decode("utf-8", "replace").splitlines() if l.strip()]
            return lines[-1][:160] if lines else ""
        except Exception:
            return ""

    def _ended(self):
        p = self.proc; took = time.time() - self.started
        rc = p.returncode; why = self._errtext()
        self.proc = None; self._closeerr()
        if took < 2 and rc != 0:            # the sound didn't open: try the other way (desktop sound server / sound card)
            self.driver = "alsa" if self.driver == "pulseaudio" else "pulseaudio"
            self.dfail += 1
            if self.dfail >= 2:
                self.dfail = 0
                self.err = "can't play: " + (why or "FluidSynth stopped (exit %s)" % rc); self.playing = False
            return                          # (the loop tries the same song again)
        self.dfail = 0
        if took < 2:
            self.quick += 1
            if self.quick >= max(2, len(self.files())):
                self.err = "none of these files would play" + (" (" + why + ")" if why else ""); self.playing = False; return
        else:
            self.quick = 0
        nxt = self._after(self.cur)
        if nxt: self._go(nxt)
        else: self.playing = False

    def _apply_volume(self):            # through the desktop's sound server: changes while the song plays
        if self.driver != "pulseaudio" or not self.proc or self.vol_done == (self.proc.pid, self.vol) or self.vol_tries > 40:
            return
        self.vol_tries += 1
        try:
            out = subprocess.run(["pactl", "list", "sink-inputs"], capture_output=True, text=True, timeout=2).stdout
        except Exception:
            self.vol_tries = 99; return
        sid = None
        for block in out.split("Sink Input #")[1:]:
            if re.search(r'application\.process\.id = "%d"' % self.proc.pid, block):
                sid = block.split()[0]; break
        if sid is None: return
        try:
            subprocess.run(["pactl", "set-sink-input-volume", sid, "%d%%" % self.vol], timeout=2)
            self.vol_done = (self.proc.pid, self.vol)
        except Exception:
            pass

    def _loop(self):
        while True:
            try:
                with self.lock:
                    if self.playing and self.proc is None and self.cur:
                        if self.cur not in self.files():
                            nxt = self._after(self.cur)
                            if nxt and nxt != self.cur: self.cur = nxt
                            else: self.playing = False
                        if self.playing: self._start()
                    elif self.proc is not None and self.proc.poll() is not None and not self.paused:
                        self._ended()
                    if self.proc is not None and not self.paused: self._apply_volume()
            except Exception as e:
                self.err = str(e)
            time.sleep(0.25)

    def _load(self):
        if not self.state_path: return
        try:
            with open(self.state_path) as f: d = json.load(f).get("midi", {})
            self.vol = max(0, min(100, int(d.get("vol", 70)))); self.shuffle = bool(d.get("shuffle", False))
        except Exception:
            pass

    def _save(self):
        if not self.state_path: return
        try:
            try:
                with open(self.state_path) as f: d = json.load(f)
            except Exception:
                d = {}
            d["midi"] = {"vol": self.vol, "shuffle": self.shuffle}
            os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
            with open(self.state_path, "w") as f: json.dump(d, f)
        except OSError:
            pass
