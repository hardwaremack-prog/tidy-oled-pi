#!/usr/bin/env python3
"""Redraws the README's pictures of the little screen with the real drawing code and made-up numbers.
    python3 docs/make_pictures.py          (needs Pillow and pyte; no screen, no Pi)
Not made here: the photos, wiring.svg, remote.png, and the game, start screen, visualizer and boot pictures."""
import os, random, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp(); os.environ["HOME"] = TMP    # (nothing of yours is read or changed)
from PIL import Image
import tidy_oled as T
import apps, aichat, btview, fan, games, midi, pironman, soundcheck, sysview, wifi

g = T.Canvas(); NO = set()


def tile():
    """What's on the canvas, as the two-colour screen shows it."""
    im = Image.new("RGB", (128, 64)); px = im.load()
    for y in range(64):
        for x in range(128):
            if g.buf[y * 128 + x]: px[x, y] = (255, 214, 64) if y >= 48 else (120, 200, 255)
    return im.resize((256, 128), Image.NEAREST)


def shot(draw, *a):
    g.clear(); g.color = 1; draw(g, *a); return tile()


def sheet(name, tiles, cols=4):
    rows = -(-len(tiles) // cols); im = Image.new("RGB", (cols * 264 + 8, rows * 136 + 8), (40, 40, 40))
    for i, t in enumerate(tiles): im.paste(t, (8 + i % cols * 264, 8 + i // cols * 136))
    im.quantize(64).save(os.path.join(HERE, name), optimize=True); print(name, im.size)


# ---- the pages
T.preview(TMP + "/pages")
P = {f[3:-4]: Image.open("%s/pages/%s" % (TMP, f)).resize((256, 128), Image.NEAREST) for f in sorted(os.listdir(TMP + "/pages"))}
sheet("pages.png", list(P.values()))

# ---- the apps menu, with a few songs and scores that don't exist
for d, names in (("Music", ["Midnight Arcade.mp3", "Neon Roads.mp3"]), ("Music/MIDI", ["Cloud Harbor.mid", "Neon Roads.mid", "Pixel Rain.mid", "Sunset Drive.mid"])):
    os.makedirs("%s/%s" % (TMP, d), exist_ok=True)
    for n in names: open("%s/%s/%s" % (TMP, d, n), "wb").close()
jb = midi.Jukebox(TMP + "/Music/MIDI", "", TMP + "/state.json")


class Songs:                                           # the MIDI player, as if it were playing
    playing, paused, cur = True, False, "Pixel Rain.mid"
    files = staticmethod(jb.files); toggle = stop = play = staticmethod(lambda *a: None)


class FakeAI(aichat.AI):
    def status(self, fresh=False): return {"installed": True, "on": True, "model": "qwen2.5:0.5b", "mb": 612}


def make_fan(**kw):
    f = fan.Fan(lambda: kw["level"], lambda n: None); f.pi5 = True
    f.state = lambda: dict({"pi5": True, "found": True, "now": 0, "rpm": 0, "temp": 46, "starts": 50, "early": False, "testing": False,
                            "reboot": False, "say": ""}, **kw)
    return f


def make_case(now=40, temp=52, **kw):
    c = pironman.Case(lambda: dict({"on": True}, **kw), lambda d: None); c.pi5 = True; c.now = now; c.temp = lambda: temp; return c


ai = FakeAI(); ai.msgs = [{"role": "user", "content": "What's a Pi 5?"},
                          {"role": "assistant", "content": "A tiny computer with a 2.4 GHz quad-core CPU, about as big as a credit card."}]
sw = {"ms": lambda: 89800, "run": lambda: True, "toggle": lambda: None, "reset": lambda: None}
hooks = dict.fromkeys(("term", "bt", "stopwatch", "sleep", "flip", "update", "reboot"), lambda: None)
hooks.update(jukebox=lambda: Songs, ai=ai, sw=sw, fan=make_fan(level=1), case=make_case(), clock=(lambda: T.SET, lambda *a: None, T.now_local, lambda: True),
             viz={"shuffle": lambda *a: True, "music": None, "now": None, "playing": None, "remember": None, "mode": lambda: 0})
run = games.Runner(games.Keys(), TMP + "/games.json", apps=apps.Apps(hooks, apps.Mp3Player(TMP + "/Music")))
run.best = {"snake": 340, "blocks": 329, "bricks": 280, "missiles": 1275}


def menu(path, sel=0):
    """The apps menu: the folders to open, then the line to stop on (a number, or how its name starts)."""
    run.open("apps")
    for p in path:
        run.msel = next(i for i, it in enumerate(run.items) if it["label"] == p); run.activate(run.items[run.msel])
    run.msel = sel if isinstance(sel, int) else next(i for i, it in enumerate(run.items) if it["label"].startswith(sel))
    run.draw(g); return tile()


sheet("apps.png", [menu([], 1), menu(["Games"], 2), menu(["MP3"], 3), menu(["MIDI"], "Pixel")])


# ---- utilities
def sysmon(cpu, temp, mem, hist, up, down):
    s = apps.SysMon(); s.cpu, s.temp, s.mem, s.disk, s.hist, s.up, s.down = cpu, temp, mem, 42, hist, up, down
    s.clock = "2400MHZ"; s.uptime = 12000; s.blink = 1; return s


def wifi_view():
    w = wifi.Wifi(); w.ok = lambda: True; w.scan = lambda *a, **k: None; w.cur = "Harbor House"; w.ip = "192.168.1.42"; w.band = 5; w.at = time.time()
    w.nets = [dict(ssid=s, signal=q, secure=k, in_use=s == w.cur, band=5, bands=b) for s, q, k, b in
              (("Harbor House", 92, True, {2.4, 5}), ("Workshop", 71, True, {2.4}), ("Lakeside Guest", 58, False, {2.4, 5}), ("Garage", 30, True, {2.4}))]
    return wifi.WifiView(w)


def bluetooth():
    b = btview.Bt.__new__(btview.Bt)
    b.__dict__.update(dev={}, sel=None, msg="Connected!", msg_at=time.time(), passkey=None, busy=None, dirty=True, alive=True, scanning=True,
                      lock=__import__("threading").Lock())
    for i, (n, r, p, c) in enumerate((("Travel Mouse", -48, True, True), ("Desk Speaker", -55, True, False), ("Mini Keyboard", -61, False, False), ("Headphones", -70, False, False))):
        b.dev["AA:BB:CC:DD:EE:0%d" % i] = {"name": n, "rssi": r, "paired": p, "connected": c}
    return b


def sound():
    s = soundcheck.SoundCheck.__new__(soundcheck.SoundCheck)
    s.__dict__.update(over=False, score=0, top=0, fixes=[], msg="", busy=False,
                      lines=[(t, False) for t in ("Sound to: Bluetooth", "Wi-Fi on 5 GHz: good", "Wi-Fi power save: off", "Sound buffer: steady", "Tip: a USB mouse/keys", "  keeps Bluetooth free")])
    return s


def terminal():
    import pyte
    t = sysview.OledTerm.__new__(sysview.OledTerm); t.screen = pyte.Screen(sysview.COLS, sysview.ROWS); t.lock = __import__("threading").Lock()
    prompt = "\x1b[7m~#\x1b[0m "
    pyte.Stream(t.screen).feed(prompt + "ls\r\nDesktop    Music\r\nDocuments  Pictures\r\nDownloads\r\n" + prompt + "uptime -p\r\nup 3 hours, 20 minutes\r\n" + prompt)
    return t


calm = sysmon(12, 52, 31, [8 + i * 7 % 9 for i in range(30)] + [34, 58, 41, 20, 12, 10, 14, 9, 11, 12], 2200, 179000)
hot = sysmon(92, 74, 63, [20 + i * 2 for i in range(36)] + [90, 94, 91, 92], 4100, 610000)
laps = apps.StopwatchView(sw); laps.laps = [41200, 79800]


def chat(v):
    v.t = 1; return v


CASE = pironman.CaseView(make_case(color="0000ff", bright=60, fans="40")); CASE_FAN = pironman.CaseView(make_case(now=80, color="ff0080", effect="breathe", fans="80"))
CASE_FAN.row = 3
FAN = fan.FanView(make_fan(level=1, now=1, rpm=1890)); FAN_AUTO = fan.FanView(make_fan(level=0))
FAN.angle = 0.5
U = {"menu": menu(["Utilities"], "Case"), "calm": shot(calm.draw, 0), "hot": shot(hot.draw, 0), "wifi": shot(wifi_view().draw, 0),
     "bt": shot(bluetooth().draw, False), "sound": shot(sound().draw, 0), "ai": shot(chat(aichat.AIChat(ai)).draw, 0), "sw": shot(laps.draw, 0),
     "term": shot(terminal().draw, True), "fan": shot(FAN.draw, 0), "case": shot(CASE.draw, 0), "menu2": menu(["Utilities"], "Check")}
sheet("utilities.png", list(U.values()))
sheet("fans-lights.png", [shot(FAN_AUTO.draw, 0), U["fan"], U["case"], shot(CASE_FAN.draw, 0)])

# ---- the picture at the top
random.seed(4); m = games.Missiles(); m.banner = 0
for i in range(95): m.update(0.05, {"fire"} if i in (50, 64, 78) else NO, NO)
H = [P["weather"], P["news"], P["earth"], P["network_busy"], P["stocks"], P["keys"], U["term"], shot(m.draw, 0), U["ai"], U["calm"], U["wifi"], U["case"]]
sheet("hero.png", H)
os._exit(0)                                            # (the players' threads are still waiting for songs)
