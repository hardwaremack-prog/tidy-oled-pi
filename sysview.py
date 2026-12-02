# Tidy OLED: the boot and shutdown log screens, and a real terminal on the little screen.
import collections, json, os, re, subprocess, threading, time


def run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def uptime():
    try:
        with open("/proc/uptime") as f: return float(f.read().split()[0])
    except (OSError, ValueError): return 0.0


# ====================================================================== the system's state, and the journal as it's written
class SysState:
    """systemctl is-system-running: starting while booting, running / degraded when up, stopping while shutting down."""
    def __init__(self):
        self.state = run(["systemctl", "is-system-running"]) or "unknown"
        self.jobs = 0; self.going = ""                 # going: "poweroff" / "reboot" / "" while stopping
        self.booting_at_start = self.state in ("initializing", "starting")
        threading.Thread(target=self.loop, daemon=True).start()

    def check_going(self):
        j = run(["systemctl", "list-jobs", "--no-legend", "--no-pager"], 2)
        self.jobs = len([l for l in j.splitlines() if l.strip()])
        if "reboot.target" in j or "kexec.target" in j: self.going = "reboot"
        elif "poweroff.target" in j or "halt.target" in j: self.going = "poweroff"
        return self.going

    def loop(self):
        while True:
            st = run(["systemctl", "is-system-running"], 2) or self.state
            self.state = st
            busy = st in ("initializing", "starting", "stopping")
            if busy: self.check_going()
            else: self.jobs = 0
            time.sleep(0.4 if busy else 1.0)

    @property
    def booting(self): return self.state in ("initializing", "starting")

    @property
    def stopping(self): return self.state == "stopping"


OK_WORDS = ("Started ", "Finished ", "Reached target ", "Mounted ", "Listening on ", "Created slice ", "Activated swap ",
            "Stopped ", "Unmounted ", "Closed ", "Removed slice ", "Stopped target ", "Deactivated swap ")


def classify(msg, kernel):
    """(tag, text): OK / -- / !! / k"""
    if kernel: return "k", msg
    if msg.startswith(("Failed", "Dependency failed")) or " failed" in msg[:60]: return "!!", msg
    for w in OK_WORDS:
        if msg.startswith(w): return "OK", msg[len(w):] if w in ("Started ", "Finished ", "Stopped ") else msg
    return "--", msg


class Journal:
    """Follows the journal (systemd's own messages and the kernel's) from the start of this boot."""
    def __init__(self):
        self.q = collections.deque(maxlen=400)          # waiting to be shown
        self.ok = True
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        try:
            p = subprocess.Popen(["journalctl", "-b", "-f", "-n", "all", "-o", "json", "--no-pager",
                                  "_PID=1", "+", "_TRANSPORT=kernel"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except OSError:
            self.ok = False; return
        for line in p.stdout:
            try:
                j = json.loads(line)
            except ValueError:
                continue
            m = j.get("MESSAGE")
            if not isinstance(m, str) or not m.strip(): continue
            m = re.sub(r"[^\x20-\x7e]", "", m).strip().rstrip(".")
            self.q.append(classify(m, j.get("_TRANSPORT") == "kernel"))
        self.ok = False


class LogView:
    """The scrolling log: shows lines from the journal at a readable pace (catching up quickly if far behind)."""
    def __init__(self, journal, rows=8):
        self.j = journal; self.rows = collections.deque(maxlen=rows); self.acc = 0.0; self.fails = 0

    def skip_backlog(self):
        self.j.q.clear()

    def update(self, dt):
        q = self.j.q
        if len(q) > 80:                                 # far behind: jump close to now
            for _ in range(len(q) - 40): q.popleft()
        self.acc += dt * (40 if len(q) > 12 else 14)
        while self.acc >= 1 and q:
            self.acc -= 1; t = q.popleft(); self.rows.append(t)
            if t[0] == "!!": self.fails += 1
        if not q: self.acc = min(self.acc, 1)

    def draw(self, g, y0, blink):
        g.set_font("f4x6")
        for i, (tag, text) in enumerate(self.rows):
            y = y0 + i * 6
            if tag == "OK":
                g.box(0, y - 5, 9, 6); g.color = 0; g.text(1, y, "OK"); g.color = 1
            elif tag == "!!":
                if blink: g.box(0, y - 5, 9, 6); g.color = 0; g.text(1, y, "!!"); g.color = 1
                else: g.text(1, y, "!!")
            elif tag == "k":
                g.px(3, y - 2); g.px(4, y - 2)
            else:
                g.text(1, y, "..")
            g.fit(11, y, text)


def topbar(g, left, right):
    g.box(0, 0, 128, 8); g.color = 0
    g.set_font("f4x6"); g.text(2, 6, left); g.text(126 - g.width(right), 6, right); g.color = 1


def draw_boot(g, view, sysst, blink):
    topbar(g, "BOOTING  %.1fs" % uptime(), ("%d JOBS" % sysst.jobs) if sysst.jobs else "")
    view.draw(g, 15, blink)


def draw_ready(g, secs, failed, ip, n_units):
    g.set_font("helvB14"); g.centre(18, "READY")
    g.set_font("f6x10"); g.centre(32, "booted in %.1f s" % secs)
    g.set_font("f5x7")
    g.centre(43, "%d services running" % n_units if not failed else "%d running, %d FAILED" % (n_units, failed))
    g.set_font("f6x10"); g.centre(60, ("IP " + ip) if ip else "no network yet")


def draw_shutdown(g, view, sysst, blink):
    t = "RESTARTING" if sysst.going == "reboot" else "SHUTTING DOWN"
    topbar(g, t, ("%d JOBS" % sysst.jobs) if sysst.jobs else "")
    view.draw(g, 15, blink)


def draw_goodbye(g, going):
    if going == "reboot":
        g.set_font("helvB12"); g.centre(28, "Restarting...")
        g.set_font("f5x7"); g.centre(44, "see you in a moment")
    else:
        g.circle(64, 18, 10); g.color = 0; g.box(60, 5, 9, 8); g.color = 1; g.box(63, 5, 3, 12)   # a power symbol
        g.set_font("helvB10"); g.centre(44, "Safe to switch off")
        g.set_font("f5x7"); g.centre(60, "Raspberry Pi halted")


# ====================================================================== a terminal on the little screen
COLS, ROWS = 25, 9                       # the 5x7 font: real lower-case letters you can read (4x6 was too small)
CW, CH = 5, 7

# Linux key codes -> (plain, with shift), US layout
_KEYS = {}


def keytable():
    if _KEYS: return _KEYS
    from evdev import ecodes as E
    rows = ["1234567890-=", "!@#$%^&*()_+"]
    nums = [E.KEY_1, E.KEY_2, E.KEY_3, E.KEY_4, E.KEY_5, E.KEY_6, E.KEY_7, E.KEY_8, E.KEY_9, E.KEY_0, E.KEY_MINUS, E.KEY_EQUAL]
    for k, a, b in zip(nums, rows[0], rows[1]): _KEYS[k] = (a, b)
    for ch in "abcdefghijklmnopqrstuvwxyz":
        _KEYS[getattr(E, "KEY_" + ch.upper())] = (ch, ch.upper())
    for k, a, b in ((E.KEY_LEFTBRACE, "[", "{"), (E.KEY_RIGHTBRACE, "]", "}"), (E.KEY_SEMICOLON, ";", ":"),
                    (E.KEY_APOSTROPHE, "'", '"'), (E.KEY_GRAVE, "`", "~"), (E.KEY_BACKSLASH, "\\", "|"),
                    (E.KEY_COMMA, ",", "<"), (E.KEY_DOT, ".", ">"), (E.KEY_SLASH, "/", "?"), (E.KEY_SPACE, " ", " "),
                    (E.KEY_102ND, "\\", "|")):
        _KEYS[k] = (a, b)
    return _KEYS


def special_from_code(code):
    from evdev import ecodes as E
    return {E.KEY_ENTER: "\r", E.KEY_KPENTER: "\r", E.KEY_BACKSPACE: "\x7f", E.KEY_TAB: "\t", E.KEY_ESC: "\x1b",
            E.KEY_UP: "\x1b[A", E.KEY_DOWN: "\x1b[B", E.KEY_RIGHT: "\x1b[C", E.KEY_LEFT: "\x1b[D",
            E.KEY_HOME: "\x1b[H", E.KEY_END: "\x1b[F", E.KEY_DELETE: "\x1b[3~", E.KEY_INSERT: "\x1b[2~",
            E.KEY_PAGEUP: "\x1b[5~", E.KEY_PAGEDOWN: "\x1b[6~"}.get(code)


NAMED = {"Enter": "\r", "Backspace": "\x7f", "Tab": "\t", "Escape": "\x1b", "ArrowUp": "\x1b[A", "ArrowDown": "\x1b[B",
         "ArrowRight": "\x1b[C", "ArrowLeft": "\x1b[D", "Home": "\x1b[H", "End": "\x1b[F", "Delete": "\x1b[3~",
         "Insert": "\x1b[2~", "PageUp": "\x1b[5~", "PageDown": "\x1b[6~"}


def chord(ch, ctrl=False, alt=False):
    """A character with Ctrl / Alt held, as a terminal sends it."""
    if ctrl and len(ch) == 1:
        c = ch.lower()
        if "a" <= c <= "z": ch = chr(ord(c) - 96)
        elif c in "[3": ch = "\x1b"
        elif c in "\\4": ch = "\x1c"
        elif c in "]5": ch = "\x1d"
        elif c == " " or c == "2" or c == "@": ch = "\x00"
    return ("\x1b" + ch) if alt else ch


class OledTerm:
    def __init__(self, here):
        import pty, struct, fcntl, termios, pyte
        ALT_MODES = {47, 1047, 1049, 47 << 5, 1047 << 5, 1049 << 5}   # (pyte numbers private modes << 5)

        class Screen(pyte.Screen):                     # full-screen programs (top, less, nano): a clean screen when they quit
            def reset_mode(self, *modes, **kw):
                if any(m in ALT_MODES for m in modes):
                    self.erase_in_display(2); self.cursor_position(1, 1)
                super().reset_mode(*modes, **kw)

            def set_mode(self, *modes, **kw):
                if any(m in ALT_MODES for m in modes):
                    self.erase_in_display(2); self.cursor_position(1, 1)
                super().set_mode(*modes, **kw)
        self.screen = Screen(COLS, ROWS); self.stream = pyte.ByteStream(self.screen)
        self.lock = threading.Lock(); self.dirty = True; self.alive = True
        env = dict(os.environ, TERM="xterm", COLUMNS=str(COLS), LINES=str(ROWS))
        rc = os.path.join(here, "term-bashrc")
        self.pid, self.fd = pty.fork()
        if self.pid == 0:                              # the shell
            os.chdir(os.path.expanduser("~"))
            try: os.execvpe("bash", ["bash", "--rcfile", rc, "-i"], env)
            finally: os._exit(1)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        threading.Thread(target=self.reader, daemon=True).start()

    def reader(self):
        while True:
            try:
                data = os.read(self.fd, 4096)
            except OSError:
                break
            if not data: break
            with self.lock:
                try: self.stream.feed(data)
                except Exception: pass
                self.dirty = True
        self.alive = False

    def write(self, s):
        if not self.alive: return
        try: os.write(self.fd, s.encode() if isinstance(s, str) else s)
        except OSError: self.alive = False

    def at_prompt(self):
        """True when the shell itself is waiting for a command (no program like nano or top running)."""
        try: return os.tcgetpgrp(self.fd) == self.pid
        except OSError: return False

    def close(self):
        try: os.kill(self.pid, 9)
        except OSError: pass
        try: os.close(self.fd)
        except OSError: pass
        try: os.waitpid(self.pid, os.WNOHANG)
        except OSError: pass
        self.alive = False

    def draw(self, g, blink):
        g.set_font("f5x7")
        with self.lock:
            buf = self.screen.buffer; cx, cy = self.screen.cursor.x, self.screen.cursor.y
            hidden = self.screen.cursor.hidden
            for y in range(ROWS):
                row = buf[y]; base = y * CH + 6
                line = "".join(row[x].data for x in range(COLS))
                if line.strip(): g.text(0, base, line)
                for x in range(COLS):                  # reverse video (prompts, menus, selections)
                    ch = row[x]
                    if ch.reverse:
                        g.color = 1; g.box(x * CW, y * CH, CW, CH); g.color = 0; g.text(x * CW, base, ch.data); g.color = 1
            self.dirty = False
        if blink and not hidden and 0 <= cx < COLS and 0 <= cy < ROWS:
            x, y = cx * CW, cy * CH
            for yy in range(y, y + CH):                # an inverse block cursor
                for xx in range(x, min(128, x + CW)):
                    i = yy * 128 + xx
                    if 0 <= yy < 64: g.buf[i] = 0 if g.buf[i] else 1
