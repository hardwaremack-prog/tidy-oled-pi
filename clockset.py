# How the time looks, everywhere on the screen: 12 or 24 hours, AM / PM, a flashing colon, seconds, the date.
# Set it in Apps > Utilities > Clock settings, or under Clock in the remote. Kept after a restart.
DEFAULTS = {"clock_24": False, "clock_ampm": True, "clock_blink": True, "clock_seconds": True, "clock_zero": False, "clock_date": True}


def hour(t, s):
    """The hour as it's shown: 2, 02 or 14."""
    h = t.hour if s.get("clock_24") else t.hour % 12 or 12
    return "%02d" % h if s.get("clock_24") or s.get("clock_zero") else "%d" % h


def ampm(t, s):
    return "" if s.get("clock_24") or not s.get("clock_ampm", True) else "AM" if t.hour < 12 else "PM"


def short(t, s, tight=False):
    """2:05 PM, 14:05, or 2:05p where there's little room."""
    a = ampm(t, s)
    return "%s:%02d" % (hour(t, s), t.minute) + ((a[0].lower() if tight else " " + a) if a else "")


def draw_big(g, t, s, colon, top=0):
    """The big clock: the time, with the seconds and AM / PM small beside it."""
    h = hour(t, s); b = "%s:%02d" % (h, t.minute); a = ampm(t, s); sec = ":%02d" % t.second if s.get("clock_seconds", True) else ""
    g.set_font("helvB08"); side = max(g.width(a) if a else 0, g.width(":00") if sec else 0)
    g.set_font("logi32"); tw = g.width(b); x = (128 - tw - (side + 3 if side else 0)) // 2
    if colon: g.text(x, 38 + top, b)
    else: g.text(x, 38 + top, h); g.text(x + g.width(h + ":"), 38 + top, "%02d" % t.minute)    # (the numbers stay put)
    g.set_font("helvB08")
    if a: g.text(x + tw + 3, 38 + top, a)
    if sec: g.text(x + tw + 3, (22 if a else 38) + top, sec)


class ClockView:
    """Up / Down: which one. Left / Right or Space: change it. Esc: back."""
    name, title = "clock", "Clock settings"
    no_score = True
    ROWS = (("clock_24", "HOURS", "12 HOUR", "24 HOUR"), ("clock_ampm", "AM / PM", "HIDE", "SHOW"), ("clock_blink", "COLON", "STEADY", "FLASHING"),
            ("clock_seconds", "SECONDS", "HIDE", "SHOW"), ("clock_zero", "FIRST ZERO", "2:05", "02:05"), ("clock_date", "DATE", "HIDE", "SHOW"))

    def __init__(self, get, put, now, colon):
        self.get, self.put, self.now, self.colon = get, put, now, colon; self.over = False; self.score = 0; self.row = 0

    def chars(self, cs): pass

    def unused(self, k): return k in ("clock_ampm", "clock_zero") and self.get().get("clock_24")

    def update(self, dt, presses, held):
        if "up" in presses: self.row = (self.row - 1) % len(self.ROWS)
        if "down" in presses: self.row = (self.row + 1) % len(self.ROWS)
        k = self.ROWS[self.row][0]
        if ("left" in presses or "right" in presses or "fire" in presses) and not self.unused(k): self.put(k, not self.get().get(k))

    def draw(self, g, best):
        s = self.get(); t = self.now()
        g.set_font("f5x7"); g.text(0, 7, "CLOCK")                    # how it looks now, top right
        a = ampm(t, s); x = short(t, dict(s, clock_ampm=False)) + (":%02d" % t.second if s.get("clock_seconds", True) else "")
        if not self.colon(): x = x.replace(":", " ", 1)
        x += " " + a if a else ""
        g.text(128 - g.width(x), 7, x); g.hline(0, 9, 128)
        for i, (k, n, off, on) in enumerate(self.ROWS):
            y = 17 + i * 8 - (1 if i > 3 else 0); v = "-" if self.unused(k) else on if s.get(k, DEFAULTS[k]) else off
            if i == self.row: g.box(0, y - 7, 128, 8); g.color = 0; v = "< %s >" % v if v != "-" else "24 HOUR"
            g.text(2, y, n); g.text(126 - g.width(v), y, v); g.color = 1
        g.set_font("f4x6"); g.text(0, 63, "^v PICK  <> CHANGE  ESC BACK")
