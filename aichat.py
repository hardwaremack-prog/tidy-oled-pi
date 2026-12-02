# AI chat on the OLED (Apps > Utilities > AI Chat), with the same local AI as the RPi Task Manager (F5 AI):
# Ollama on this Pi (127.0.0.1:11434), the model picked there, nothing leaves the Pi. "AI off" stops the engine
# so its memory is free again.
import json, os, re, shutil, subprocess, textwrap, threading, time, urllib.request

OLLAMA = "http://127.0.0.1:11434"
TM_SETTINGS = os.path.expanduser("~/.config/rpi400-taskmgr/settings.json")       # the Task Manager's model choice
HELPERS = ("/usr/local/bin/rpi400-helper", "/usr/local/bin/rpi500-helper")       # the Task Manager's AI switch
SYSTEM = ("You are a friendly helper running offline on a Raspberry Pi. Your answers show on a tiny 25-character "
          "wide screen, so keep them short: one to three plain sentences, no lists, no markdown, unless asked for more.")
COLS, LINES = 25, 5


def _get(path, timeout=1.5):
    try:
        with urllib.request.urlopen(OLLAMA + path, timeout=timeout) as r: return json.loads(r.read() or b"{}")
    except Exception:
        return None


def _rss_mb(names=("ollama",)):
    """How much memory the AI engine is using (all its processes), in MB."""
    kb = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit(): continue
        try:
            with open("/proc/%s/comm" % pid) as f: comm = f.read().strip()
            if not any(comm.startswith(n) for n in names): continue
            with open("/proc/%s/status" % pid) as f:
                for line in f:
                    if line.startswith("VmRSS:"): kb += int(line.split()[1]); break
        except (OSError, ValueError):
            pass
    return kb // 1024


class AI:
    """The engine: on / off, which model, and one conversation (kept while Tidy OLED runs)."""
    def __init__(self):
        self.msgs = []; self.busy = False; self.cancel = False; self.err = ""; self.stats = ""
        self.lock = threading.Lock(); self.changed = 0; self.switching = ""; self._st = (0, None)

    # ---- the engine
    def installed(self): return bool(shutil.which("ollama")) or _get("/api/tags", 0.5) is not None

    def status(self, fresh=False):
        """{"installed", "on", "models", "model", "mb"}, looked up at most every 3 s."""
        if not fresh and time.time() - self._st[0] < 3 and self._st[1]: return self._st[1]
        tags = _get("/api/tags", 1.0)
        models = sorted(m.get("name", "") for m in (tags or {}).get("models", []))
        st = {"installed": self.installed(), "on": tags is not None, "models": models,
              "model": self.model(models), "mb": _rss_mb() if tags is not None else 0}
        self._st = (time.time(), st)
        return st

    @staticmethod
    def model(models):
        try:
            with open(TM_SETTINGS) as f: want = json.load(f).get("ai_model", "")
        except (OSError, ValueError):
            want = ""
        if want and (want in models or not models): return want
        return models[0] if models else want

    def _run(self, *cmds):
        for c in cmds:
            try:
                r = subprocess.run(c, capture_output=True, text=True, timeout=60)
                if r.returncode == 0: return ""
                err = (r.stderr or r.stdout).strip().splitlines()
            except Exception as e:
                err = [str(e)]
        return (err or ["didn't work"])[-1][:60]

    def switch(self, on):
        """AI on / off: the Task Manager's helper if it's here, else systemd (both allowed without a password)."""
        if self.switching: return
        if not on: self.stop()
        self.switching = "on" if on else "off"

        def go():
            cmds = [["sudo", "-n", h, "ai", "on" if on else "off"] for h in HELPERS if os.path.exists(h)]
            cmds.append(["sudo", "-n", "/usr/bin/systemctl", "enable" if on else "disable", "--now", "ollama"])
            self.err = self._run(*cmds)
            if on and not self.err:                       # wait for it to answer
                for _ in range(30):
                    if _get("/api/tags", 0.5) is not None: break
                    time.sleep(0.5)
            self.switching = ""; self.status(fresh=True); self.changed += 1
        threading.Thread(target=go, daemon=True).start()

    # ---- the conversation
    def new(self):
        self.stop(); self.msgs = []; self.err = self.stats = ""; self.changed += 1

    def stop(self):
        if self.busy: self.cancel = True

    def ask(self, text):
        st = self.status(fresh=True)
        if not st["on"]: self.err = "The AI is off"; return
        m = st["model"]
        if not m or m not in st["models"]:
            self.err = "No model yet: download one in the Task Manager (F5)" if not st["models"] else "%s isn't downloaded" % m
            return
        with self.lock:
            self.msgs.append({"role": "user", "content": text}); self.msgs.append({"role": "assistant", "content": ""})
        self.busy = True; self.cancel = False; self.err = self.stats = ""; self.changed += 1
        hist = [{"role": "system", "content": SYSTEM}] + self.msgs[-13:-1]

        def work():
            body = json.dumps({"model": m, "messages": hist, "stream": True, "keep_alive": "3m",
                               "options": {"num_ctx": 2048}}).encode()
            req = urllib.request.Request(OLLAMA + "/api/chat", data=body, headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    for line in r:
                        if self.cancel: break
                        j = json.loads(line or b"{}")
                        if j.get("error"): self.err = j["error"][:80]; break
                        piece = j.get("message", {}).get("content", "")
                        if piece:
                            with self.lock: self.msgs[-1]["content"] += piece
                            self.changed += 1
                        if j.get("done"):
                            n, d = j.get("eval_count", 0), j.get("eval_duration", 0)
                            if n and d: self.stats = "%.1f words/s" % (n / (d / 1e9) * 0.75)
                            break
            except Exception as e:
                if not self.cancel: self.err = "No answer (%s)" % e.__class__.__name__
            with self.lock:
                if self.cancel: self.msgs[-1]["content"] += " [stopped]"
                if not self.msgs[-1]["content"].strip(): self.msgs.pop(); self.msgs.pop()
            self.busy = False; self.cancel = False; self.changed += 1
        threading.Thread(target=work, daemon=True).start()

    def lines(self):
        """The conversation as screen lines: (text, is_you)."""
        out = []
        with self.lock: msgs = [dict(m) for m in self.msgs]
        for m in msgs:
            t = re.sub(r"<think>.*?(</think>|$)", "", m["content"], flags=re.S)         # (models that think aloud)
            t = re.sub(r"[*_#`]+", "", t).replace("\r", "").strip()
            if m["role"] == "assistant" and not t: t = "..."
            you = m["role"] == "user"
            first = True
            for para in t.split("\n"):
                para = para.strip()
                if not para and not first: continue
                for w in textwrap.wrap(("> " if you else "") + para if first else para, COLS) or [""]:
                    out.append((w, you)); first = False
        return out


class AIChat:
    """The chat screen. Type, Enter to ask. Up / down: scroll. Esc: stop the answer, or go back.
    /new: a new chat. With the AI off, Enter turns it on."""
    name, title = "aichat", "AI Chat"
    no_score = True; wants_text = True

    def __init__(self, ai):
        self.ai = ai; self.over = False; self.score = 0; self.text = ""; self.scroll = 0; self.t = 0.0

    def esc_stays(self):                                  # Esc while it answers: stop the answer, don't leave
        return self.ai.busy

    def chars(self, cs):
        for c in cs:
            if c == "\r":
                q = self.text.strip(); self.text = ""; self.scroll = 0
                st = self.ai.status()
                if q.lower() == "/new": self.ai.new()
                elif q.lower() == "/off": self.ai.switch(False)
                elif not st["on"]:
                    if st["installed"]: self.ai.switch(True)
                elif q and not self.ai.busy: self.ai.ask(q)
            elif c == "\b": self.text = self.text[:-1]
            elif c == "\x1b" and self.ai.busy: self.ai.stop()
            elif len(c) == 1 and c.isprintable() and len(self.text) < 300: self.text += c

    def update(self, dt, presses, held):
        self.t += dt
        n = len(self.ai.lines())
        if "up" in presses: self.scroll = min(max(0, n - LINES), self.scroll + 1)
        if "down" in presses: self.scroll = max(0, self.scroll - 1)

    def draw(self, g, best):
        st = self.ai.status()
        g.set_font("f4x6")                                    # the top line: the model and how much memory it uses
        left = "AI " + (st["model"] or "no model") if st["on"] else "AI OFF"
        right = ("TURNING %s" % self.ai.switching.upper()) if self.ai.switching else \
            ("%dMB" % st["mb"] if st["on"] else "ENTER: ON" if st["installed"] else "")
        g.text(0, 5, left[:22]); g.text(128 - g.width(right), 5, right); g.hline(0, 7, 128)
        g.set_font("f5x7")
        lines = self.ai.lines()
        if not st["installed"]:
            body = ["The AI isn't installed.", "Install it in the RPi", "Task Manager (F5 AI),", "then come back here."]
            lines = [(b, False) for b in body]
        elif not st["on"]:
            lines = [(b, False) for b in ("The AI is off, so its", "memory is free.", "Press Enter to turn it", "on (takes a moment).")]
        elif not lines:
            lines = [(b, False) for b in ("Ask me anything. It", "all stays on this Pi.", "Up/down: scroll", "/new: new chat",
                                          "Esc: stop or go back")]
        elif self.ai.err:
            lines = lines + [(w, False) for w in textwrap.wrap("! " + self.ai.err, COLS)]
        end = len(lines) - self.scroll; start = max(0, end - LINES)
        for i, (txt, you) in enumerate(lines[start:end]):
            y = 9 + i * 8
            if you: g.box(0, y, 2, 7)                         # a mark beside your own lines
            g.text(4 if you else 0, y + 6, txt)
        if self.scroll: g.set_font("f4x6"); g.text(122, 46, "^")
        # the yellow strip: what you're typing (the last two lines of it), with a cursor
        g.set_font("f5x7")
        if self.ai.busy:
            dots = "." * (1 + int(self.t * 3) % 3)
            g.text(0, 55, "thinking" + dots if not lines or lines[-1][0] == "..." else "answering" + dots)
            g.set_font("f4x6"); g.text(0, 63, "ESC: STOP")
        else:
            shown = "> " + self.text
            rows = [shown[i:i + COLS] for i in range(0, len(shown), COLS)] or [""]
            rows = rows[-2:]
            for i, r in enumerate(rows): g.text(0, 55 + i * 8, r)
            if int(self.t * 2) % 2 == 0:                      # the cursor
                cx = len(rows[-1]) * 5; cy = 49 + (len(rows) - 1) * 8
                if cx < 128: g.box(cx, cy, 4, 7)
            if not self.text and self.ai.stats and len(rows) == 1:
                g.set_font("f4x6"); g.text(128 - g.width(self.ai.stats.upper()), 63, self.ai.stats.upper())
