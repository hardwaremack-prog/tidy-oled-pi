# Tidy OLED games, part 2 (the rest of the TidyOS Pro games, plus Chess and Doodle):
# Minesweeper, 2048, Paradrop, Deep Drill, StuntCopter, Checkers, Chess, and Doodle (draw, save to Pictures).
import math, os, random, struct, threading, time, zlib
from gamekit import Repeat, hud

# ---- a tiny 3x5 font (numbers and a few letters) for cells too small for the boards' fonts
F35 = {
    "0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111",
    "4": "101101111001001", "5": "111100111001111", "6": "111100111101111", "7": "111001010010010",
    "8": "111101111101111", "9": "111101111001111", "K": "101110100110101", "C": "111100100100111",
    "I": "111010010010111", "S": "111100111001111", "G": "111100101101111", "R": "110101110101101",
    "E": "111100110100111", "D": "110101101101110", "M": "101111111101101", "V": "101101101101010",
    "$": "011110010011110", "?": "111001011000010", "-": "000000111000000",
}


def t35(g, x, y, s):                                   # top-left at (x, y); 4 px a character
    for ch in str(s):
        bits = F35.get(ch.upper())
        if bits:
            for i, b in enumerate(bits):
                if b == "1": g.px(x + i % 3, y + i // 3)
        x += 4


def w35(s): return len(str(s)) * 4 - 1


# ====================================================================== Minesweeper
class Mines:
    name, title = "mines", "Minesweeper"
    over_bar = True; pointer = True
    C, R, N, CS, X0, Y0 = 21, 9, 26, 6, 1, 9            # 21 x 9 cells of 6 px, 26 mines

    def __init__(self):
        self.mine = [[False] * self.C for _ in range(self.R)]; self.open = [[False] * self.C for _ in range(self.R)]
        self.flag = [[False] * self.C for _ in range(self.R)]
        self.cx, self.cy = self.C // 2, self.R // 2; self.placed = False; self.over = False; self.won = False
        self.t = 0.0; self.score = 0; self.rep = Repeat(0.2, 0.08); self.boom = None

    def near(self, x, y):
        return [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and 0 <= x + dx < self.C and 0 <= y + dy < self.R]

    def count(self, x, y): return sum(self.mine[b][a] for a, b in self.near(x, y))

    def place(self, sx, sy):                           # after the first click: never a mine there or next to it
        safe = set(self.near(sx, sy)) | {(sx, sy)}
        cells = [(x, y) for x in range(self.C) for y in range(self.R) if (x, y) not in safe]
        for x, y in random.sample(cells, self.N): self.mine[y][x] = True
        self.placed = True

    def reveal(self, x, y):
        if self.flag[y][x] or self.over: return
        if not self.placed: self.place(x, y)
        if self.open[y][x]:                            # an open number: open its neighbours if its flags are all placed
            if sum(self.flag[b][a] for a, b in self.near(x, y)) == self.count(x, y):
                for a, b in self.near(x, y):
                    if not self.open[b][a] and not self.flag[b][a]: self.reveal(a, b)
            return
        if self.mine[y][x]:
            self.boom = (x, y); self.over = True; self.banner = "BOOM!"; return
        stack = [(x, y)]
        while stack:
            a, b = stack.pop()
            if self.open[b][a] or self.flag[b][a]: continue
            self.open[b][a] = True
            if self.count(a, b) == 0: stack += [p for p in self.near(a, b) if not self.open[p[1]][p[0]]]
        if sum(not self.open[b][a] for a in range(self.C) for b in range(self.R)) == self.N:
            self.won = True; self.over = True
            self.score = max(1, 999 - int(self.t)); self.banner = "CLEARED IN %ds!" % int(self.t)

    def cell_at(self, at):
        if not at: return None
        x, y = int((at[0] - self.X0) // self.CS), int((at[1] - self.Y0) // self.CS)
        return (x, y) if 0 <= x < self.C and 0 <= y < self.R else None

    def mouse(self, m):
        c = self.cell_at(m["abs"])
        if c: self.cx, self.cy = c
        for b, at in m["clicks"]:
            c = self.cell_at(at)
            if c:
                self.cx, self.cy = c
                if b == "R": self.toggle_flag()
                else: self.reveal(*c)
        return []

    def chars(self, cs):
        if "f" in cs: self.toggle_flag()

    def toggle_flag(self):
        if not self.open[self.cy][self.cx] and not self.over: self.flag[self.cy][self.cx] = not self.flag[self.cy][self.cx]

    def update(self, dt, presses, held):
        if self.placed and not self.over: self.t += dt
        for a, (dx, dy) in (("left", (-1, 0)), ("right", (1, 0)), ("up", (0, -1)), ("down", (0, 1))):
            for _ in range(self.rep.fire(a, held, presses, dt)):
                self.cx = max(0, min(self.C - 1, self.cx + dx)); self.cy = max(0, min(self.R - 1, self.cy + dy))
        if "fire" in presses: self.reveal(self.cx, self.cy)

    def draw(self, g, best):
        g.set_font("f4x6")
        left = self.N - sum(map(sum, self.flag)); g.text(0, 6, "MINES %d" % left)
        tm = "%03d" % min(999, int(self.t)); g.text(128 - g.width(tm), 6, tm)
        g.text(54, 6, "F FLAG")
        for y in range(self.R):
            for x in range(self.C):
                px, py = self.X0 + x * self.CS, self.Y0 + y * self.CS
                if self.open[y][x]:
                    n = self.count(x, y)
                    if n: t35(g, px + 1, py, n)
                elif self.over and self.mine[y][x] and not self.flag[y][x]:
                    g.disc(px + 2, py + 2, 2)                          # a mine
                    if self.boom == (x, y):                            # the one that went off
                        g.box(px - 1, py - 1, 7, 7); g.color = 0; g.disc(px + 2, py + 2, 2); g.color = 1
                elif self.over and self.flag[y][x] and not self.mine[y][x]:
                    g.line(px, py, px + 4, py + 4); g.line(px + 4, py, px, py + 4)   # a flag that was wrong
                else:
                    g.box(px, py, 5, 5)
                    if self.flag[y][x]:
                        g.color = 0; g.vline(px + 1, py + 1, 3); g.hline(px + 2, py + 1, 2); g.px(px + 2, py + 2); g.color = 1
        if not self.over and int(time.time() * 3) % 2:  # the cursor
            px, py = self.X0 + self.cx * self.CS, self.Y0 + self.cy * self.CS
            g.frame(px - 1, py - 1, 7, 7)


# ====================================================================== 2048
class Twenty48:
    name, title = "2048", "2048"
    over_bar = True; pointer = True
    TS = 15                                             # tile size (4 x 15 + 3 = 63 px)

    def __init__(self):
        self.b = [[0] * 4 for _ in range(4)]; self.score = 0; self.over = False; self.new = None; self.t = 0.0
        self.add(); self.add()

    def add(self):
        free = [(x, y) for x in range(4) for y in range(4) if not self.b[y][x]]
        if free:
            x, y = random.choice(free); self.b[y][x] = 4 if random.random() < 0.1 else 2; self.new = (x, y, time.time())

    def slide(self, d):
        moved = False
        for i in range(4):
            line = [self.cell(d, i, j) for j in range(4)]
            vals = [v for v in line if v]; out = []
            while vals:
                if len(vals) > 1 and vals[0] == vals[1]:
                    out.append(vals[0] * 2); self.score += vals[0] * 2; vals = vals[2:]
                else:
                    out.append(vals.pop(0))
            out += [0] * (4 - len(out))
            if out != line: moved = True
            for j in range(4): self.set(d, i, j, out[j])
        if moved: self.add()
        if not self.can_move(): self.over = True

    def cell(self, d, i, j):                           # j counts from the side the tiles slide towards
        x, y = {"left": (j, i), "right": (3 - j, i), "up": (i, j), "down": (i, 3 - j)}[d]
        return self.b[y][x]

    def set(self, d, i, j, v):
        x, y = {"left": (j, i), "right": (3 - j, i), "up": (i, j), "down": (i, 3 - j)}[d]
        self.b[y][x] = v

    def can_move(self):
        for y in range(4):
            for x in range(4):
                if not self.b[y][x]: return True
                if x < 3 and self.b[y][x] == self.b[y][x + 1]: return True
                if y < 3 and self.b[y][x] == self.b[y + 1][x]: return True
        return False

    def mouse(self, m):
        for b, at in m["clicks"]:                      # click towards a side of the board to slide that way
            if at:
                dx, dy = at[0] - 31, at[1] - 31
                self.slide(("right" if dx > 0 else "left") if abs(dx) > abs(dy) else ("down" if dy > 0 else "up"))
        return []

    def update(self, dt, presses, held):
        for a in presses:
            if a in ("left", "right", "up", "down"): self.slide(a)

    def draw(self, g, best):
        for y in range(4):
            for x in range(4):
                v = self.b[y][x]; px, py = x * (self.TS + 1), y * (self.TS + 1)
                if not v:
                    g.px(px + 7, py + 7); continue
                txt = str(v) if v < 1024 else "%dK" % (v // 1024)
                if self.new and self.new[:2] == (x, y) and time.time() - self.new[2] < 0.25:
                    g.frame(px + 3, py + 3, self.TS - 6, self.TS - 6); continue
                if v >= 8:
                    g.box(px, py, self.TS, self.TS); g.color = 0
                    t35(g, px + (self.TS - w35(txt)) // 2, py + 5, txt); g.color = 1
                else:
                    g.frame(px, py, self.TS, self.TS); t35(g, px + (self.TS - w35(txt)) // 2, py + 5, txt)
        g.set_font("helvB10"); g.text(70, 12, "2048")
        g.set_font("f4x6"); g.text(70, 24, "SCORE"); g.set_font("f6x10"); g.text(70, 35, str(self.score))
        g.set_font("f4x6"); g.text(70, 47, "BEST"); g.set_font("f6x10"); g.text(70, 58, str(max(best, self.score)))
        g.vline(66, 0, 64)


# ====================================================================== Paradrop (Airborne!-style)
class Paradrop:
    name, title = "paradrop", "Paradrop"
    GX, PY = 64, 53                                     # the gun's pivot

    def __init__(self):
        self.ang = 0.0; self.helis = []; self.troops = []; self.shells = []; self.jets = []; self.bombs = []; self.bursts = []
        self.score = 0; self.level = 1; self.kills = 0; self.over = False; self.cool = 0.0
        self.next_heli = 0.8; self.next_jet = 12.0; self.why = ""

    def mouse(self, m):
        if m["abs"]:
            dx, dy = m["abs"][0] - self.GX, self.PY - m["abs"][1]
            if dy > 1: self.ang = max(-1.35, min(1.35, math.atan2(dx, dy)))
        self.ang = max(-1.35, min(1.35, self.ang + m["rel"][0] * 0.01))
        return ["fire" for _ in m["clicks"]]

    def fire(self):
        if self.cool > 0 or len(self.shells) >= 6: return
        s, c = math.sin(self.ang), math.cos(self.ang)
        self.shells.append([self.GX + s * 8, self.PY - c * 8, s * 95, -c * 95]); self.cool = 0.13

    def update(self, dt, presses, held):
        self.cool = max(0, self.cool - dt)
        self.ang = max(-1.35, min(1.35, self.ang + (("right" in held) - ("left" in held)) * 2.2 * dt))
        if "fire" in presses or "fire" in held or "up" in held: self.fire()
        self.next_heli -= dt
        if self.next_heli <= 0:
            d = random.choice((1, -1))
            self.helis.append({"x": -6.0 if d > 0 else 134.0, "y": random.randint(9, 27), "d": d,
                               "sp": 16 + self.level * 4 + random.random() * 6, "drops": random.choice((0, 1, 1, 2))})
            self.next_heli = max(0.8, 3.0 - self.level * 0.3) + random.random() * 1.2
        if self.level >= 2:
            self.next_jet -= dt
            if self.next_jet <= 0:
                d = random.choice((1, -1)); self.jets.append({"x": -8.0 if d > 0 else 136.0, "d": d, "bombed": False})
                self.next_jet = max(5.0, 14 - self.level) + random.random() * 4
        for h in self.helis[:]:
            h["x"] += h["d"] * h["sp"] * dt
            if h["drops"] and abs(h["x"] - self.GX) > 12 and 4 < h["x"] < 124 and random.random() < dt * (0.5 + 0.15 * self.level):
                h["drops"] -= 1; self.troops.append({"x": h["x"], "y": h["y"] + 3.0, "t": 0.0, "st": 0})
            if h["x"] < -10 or h["x"] > 138: self.helis.remove(h)
        for j in self.jets[:]:
            j["x"] += j["d"] * 70 * dt
            if not j["bombed"] and abs(j["x"] - (self.GX - j["d"] * 22)) < 3:
                j["bombed"] = True; self.bombs.append([j["x"], 9.0, j["d"] * 18.0, 0.0])
            if j["x"] < -12 or j["x"] > 140: self.jets.remove(j)
        for b in self.bombs[:]:
            b[3] += 40 * dt; b[0] += b[2] * dt; b[1] += b[3] * dt
            if b[1] >= self.PY - 2 and abs(b[0] - self.GX) < 7: self.over = True; self.why = "A BOMB HIT THE GUN"; return
            if b[1] > 63: self.bombs.remove(b); self.bursts.append([b[0], 62.0, 0.0])
        for p in self.troops:
            if p["st"] in (0, 1, 3):
                p["t"] += dt
                if p["st"] == 0 and p["t"] > 0.5: p["st"] = 1
                p["y"] += (32 if p["st"] in (0, 3) else 9) * dt
                if p["y"] >= 61:
                    p["y"] = 61
                    if p["st"] == 3: p["st"] = 4; self.score += 3     # its chute was shot: it doesn't survive
                    else: p["st"] = 2
        self.troops = [p for p in self.troops if p["st"] != 4]
        for s in self.shells[:]:
            s[0] += s[2] * dt; s[1] += s[3] * dt; hit = False
            for h in self.helis[:]:
                if abs(s[0] - h["x"]) < 5 and abs(s[1] - h["y"]) < 3:
                    self.helis.remove(h); self.score += 10; self.kills += 1; self.bursts.append([h["x"], h["y"], 0.0]); hit = True; break
            if not hit:
                for p in self.troops[:]:
                    if p["st"] in (0, 1, 3) and abs(s[0] - p["x"]) < 2 and p["y"] - 2 <= s[1] <= p["y"] + 1:
                        self.troops.remove(p); self.score += 5; self.kills += 1; hit = True; break
                    if p["st"] == 1 and abs(s[0] - p["x"]) < 3 and p["y"] - 6 <= s[1] <= p["y"] - 3:
                        p["st"] = 3; self.score += 2; hit = True; break
            if not hit:
                for b in self.bombs[:]:
                    if abs(s[0] - b[0]) < 3 and abs(s[1] - b[1]) < 3:
                        self.bombs.remove(b); self.score += 15; self.bursts.append([b[0], b[1], 0.0]); hit = True; break
            if hit or s[1] < 7 or s[0] < 0 or s[0] > 127: self.shells.remove(s)
        for b in self.bursts[:]:
            b[2] += dt
            if b[2] > 0.35: self.bursts.remove(b)
        if self.kills >= self.level * 15: self.level += 1
        left = sum(1 for p in self.troops if p["st"] == 2 and p["x"] < self.GX)
        right = sum(1 for p in self.troops if p["st"] == 2 and p["x"] >= self.GX)
        if left >= 4 or right >= 4: self.over = True; self.why = "THEY STORMED THE GUN"

    def draw(self, g, best):
        g.set_font("f4x6"); g.text(0, 6, str(self.score))
        l = sum(1 for p in self.troops if p["st"] == 2 and p["x"] < self.GX); r = sum(1 for p in self.troops if p["st"] == 2 and p["x"] >= self.GX)
        t = "LV%d  L%d R%d" % (self.level, l, r); g.text(128 - g.width(t), 6, t)
        g.hline(0, 63, 128)
        g.box(self.GX - 6, 57, 13, 6); g.box(self.GX - 3, self.PY - 1, 7, 4)      # the gun
        s, c = math.sin(self.ang), math.cos(self.ang)
        g.line(self.GX, self.PY, self.GX + s * 8, self.PY - c * 8); g.line(self.GX + 1, self.PY, self.GX + 1 + s * 8, self.PY - c * 8)
        for h in self.helis:
            x, y = int(h["x"]), h["y"]
            g.box(x - 3, y, 6, 3); g.hline(x - 5, y - 2, 11 if int(time.time() * 12) % 2 else 7); g.vline(x, y - 1, 1)
            g.hline(x + (3 if h["d"] < 0 else -6), y + 1, 3)
        for j in self.jets:
            x = int(j["x"]); g.hline(x - 5, 8, 11); g.hline(x - 2 * j["d"], 7, 3); g.px(x - 5 * j["d"], 6)
        for b in self.bombs: g.box(int(b[0]) - 1, int(b[1]) - 1, 2, 3)
        for p in self.troops:
            x, y = int(p["x"]), int(p["y"])
            g.vline(x, y - 2, 3); g.px(x - 1, y - 1); g.px(x + 1, y - 1)
            if p["st"] == 1:
                g.hline(x - 2, y - 6, 5); g.px(x - 3, y - 5); g.px(x + 3, y - 5); g.line(x - 3, y - 5, x, y - 3); g.line(x + 3, y - 5, x, y - 3)
        for sh in self.shells: g.px(int(sh[0]), int(sh[1]))
        for b in self.bursts:
            r = int(1 + b[2] * 12); g.circle(int(b[0]), int(b[1]), r)


# ====================================================================== Deep Drill
ORES = [("C", 6, 3, 2), ("I", 14, 5, 8), ("S", 28, 8, 16), ("G", 55, 12, 26), ("R", 95, 16, 38), ("E", 150, 20, 52),
        ("D", 240, 26, 70), ("M", 420, 34, 90)]          # letter, value, hardness, from depth
UPS = [("Drill power", 25), ("Fuel tank", 18), ("Hull", 18), ("Cargo bay", 30)]


class Drill:
    name, title = "drill", "Deep Drill"
    over_bar = True
    COLS, ROWS, CS, VR = 16, 140, 8, 7
    E, DIRT, STONE, ROCK, LAVA = 0, 1, 2, 3, 4

    def __init__(self):
        self.t = [[0] * self.COLS for _ in range(self.ROWS)]; self.hp = [[0] * self.COLS for _ in range(self.ROWS)]
        for r in range(1, self.ROWS):
            for c in range(self.COLS):
                d = r; x = random.random()
                k = self.DIRT if x < max(0.25, 0.75 - d * 0.006) else self.STONE
                if d > 6 and random.random() < 0.05 + d * 0.0006: k = self.ROCK
                if d > 18 and random.random() < 0.03 + d * 0.0004: k = self.LAVA
                for i, (ch, val, hard, mind) in enumerate(ORES):
                    if d >= mind and random.random() < 0.045 - i * 0.004: k = 10 + i
                self.t[r][c] = k; self.hp[r][c] = self.hardness(k, d)
        self.r, self.c = 0, 8; self.face = 1; self.cash = 0; self.score = 0; self.lv = [0, 0, 0, 0]
        self.fuel = self.max_fuel(); self.hull = self.max_hull(); self.cargo = []
        self.deep = 0; self.over = False; self.why = ""; self.msg = "Dig down! Bring ore back up"; self.msg_t = 3.0
        self.shop = False; self.ssel = 0; self.rep = Repeat(0.16, 0.12); self.fall = 0.0

    def hardness(self, k, d):
        if k == self.DIRT: return 1
        if k == self.STONE: return 3 + d // 25
        if k == self.ROCK: return 12 + d // 10
        if k == self.LAVA: return 2
        if k >= 10: return ORES[k - 10][2]
        return 0

    def power(self): return 2 + self.lv[0] * 2
    def max_fuel(self): return 60 + self.lv[1] * 35
    def max_hull(self): return 50 + self.lv[2] * 30
    def max_cargo(self): return 5 + self.lv[3] * 3
    def cost(self, i): return int(UPS[i][1] * (1.7 ** self.lv[i]))

    def say(self, m): self.msg = m; self.msg_t = 2.5

    def surface(self):                                 # sell, refuel, repair
        if self.cargo:
            v = sum(ORES[o][1] for o in self.cargo); self.cash += v; self.score += v; self.say("Sold %d ore for $%d" % (len(self.cargo), v))
            self.cargo = []
        need = self.max_fuel() - self.fuel; pay = min(need, self.cash * 2); self.fuel += pay; self.cash -= (pay + 1) // 2
        need = self.max_hull() - self.hull; pay = min(need, self.cash); self.hull += pay; self.cash -= pay

    def step(self, dr, dc):
        r, c = self.r + dr, self.c + dc
        if not (0 <= c < self.COLS) or r < 0 or r >= self.ROWS: return
        if dc: self.face = dc
        k = self.t[r][c]
        if k == self.E:
            if dr < 0 or dr == 0:
                if dr < 0: self.fuel -= 1                 # flying up costs fuel
                self.r, self.c = r, c
            elif dr > 0: self.r, self.c = r, c
        else:
            if dr < 0: return                             # can't dig upward
            self.fuel -= 1
            self.hp[r][c] -= self.power()
            if self.hp[r][c] <= 0:
                if k == self.LAVA:
                    self.hull -= 18; self.say("Ouch, lava!")
                if k >= 10:
                    if len(self.cargo) < self.max_cargo(): self.cargo.append(k - 10); self.say("Got " + "copper iron silver gold ruby emerald diamond mythril".split()[k - 10])
                    else: self.say("Cargo full - go up and sell")
                self.t[r][c] = self.E; self.r, self.c = r, c
        self.deep = max(self.deep, self.r)
        if self.r == 0: self.surface()

    def chars(self, cs):
        if "u" in cs and self.r == 0: self.shop = not self.shop

    def mouse(self, m):
        for b, at in m["clicks"]:                        # click beside the pod to dig / move that way
            if at:
                px, py = (self.c * self.CS) + 4, 8 + (self.r - self.top()) * self.CS + 4
                dx, dy = at[0] - px, at[1] - py
                if abs(dx) > abs(dy): self.step(0, 1 if dx > 0 else -1)
                else: self.step(1 if dy > 0 else -1, 0)
        return []

    def top(self): return max(0, min(self.ROWS - self.VR, self.r - 2))

    def update(self, dt, presses, held):
        self.msg_t = max(0, self.msg_t - dt)
        if self.shop:
            for a in presses:
                if a == "up": self.ssel = (self.ssel - 1) % 4
                elif a == "down": self.ssel = (self.ssel + 1) % 4
                elif a == "fire":
                    cst = self.cost(self.ssel)
                    if self.cash >= cst:
                        self.cash -= cst; self.lv[self.ssel] += 1
                        if self.ssel == 1: self.fuel = self.max_fuel()
                        if self.ssel == 2: self.hull = self.max_hull()
                    else: self.say("Need $%d" % cst)
                elif a in ("left", "right"): self.shop = False
            return
        if self.r == 0 and "fire" in presses: self.shop = True; return
        for a, (dr, dc) in (("left", (0, -1)), ("right", (0, 1)), ("down", (1, 0)), ("up", (-1, 0))):
            for _ in range(self.rep.fire(a, held, presses, dt)): self.step(dr, dc)
        if self.r < self.ROWS - 1 and self.t[self.r + 1][self.c] == self.E and "up" not in held:   # falling
            self.fall += dt
            if self.fall > 0.09: self.fall = 0; self.r += 1; self.deep = max(self.deep, self.r)
        else: self.fall = 0
        if self.hull <= 0: self.over = True; self.why = self.banner = "THE POD BROKE"
        elif self.fuel <= 0 and self.r > 0: self.over = True; self.why = self.banner = "OUT OF FUEL"

    def draw(self, g, best):
        g.set_font("f4x6")
        g.text(0, 6, "$%d" % self.cash); g.text(30, 6, "D%d" % self.r)
        g.text(52, 6, "F"); g.frame(56, 1, 22, 5); g.box(57, 2, int(20 * max(0, self.fuel) / self.max_fuel()), 3)
        g.text(81, 6, "H"); g.frame(85, 1, 18, 5); g.box(86, 2, int(16 * max(0, self.hull) / self.max_hull()), 3)
        cg = "%d/%d" % (len(self.cargo), self.max_cargo()); g.text(128 - g.width(cg), 6, cg)
        top = self.top(); blink = int(time.time() * 4) % 2
        for vr in range(self.VR):
            r = top + vr; y = 8 + vr * self.CS
            for c in range(self.COLS):
                k = self.t[r][c]; x = c * self.CS
                if r == 0:
                    if c in (1, 2, 3):                     # the shop
                        g.frame(8, y + 1, 24, 7); t35(g, 18, y + 2, "$")
                    continue
                if k == self.DIRT:
                    for a in range(0, 8, 4):
                        for b in range(0, 8, 4): g.px(x + a + (b // 4) * 2, y + b)
                elif k == self.STONE:
                    for a in range(0, 8, 2):
                        for b in range(0, 8, 2):
                            if (a + b) % 4 == 0: g.px(x + a, y + b)
                elif k == self.ROCK:
                    g.box(x, y, 7, 7); g.color = 0; g.px(x + 2, y + 2); g.px(x + 4, y + 4); g.color = 1
                elif k == self.LAVA:
                    for a in range(8): g.px(x + a, y + 3 + ((a + blink) % 2))
                elif k >= 10:
                    g.frame(x, y, 7, 7); t35(g, x + 2, y + 1, ORES[k - 10][0])
        px, py = self.c * self.CS, 8 + (self.r - top) * self.CS     # the pod
        g.box(px + 1, py + 1, 5, 4); g.hline(px + 1, py + 6, 5)
        if self.face > 0: g.px(px + 6, py + 2); g.px(px + 7, py + 3)
        else: g.px(px, py + 2); g.px(px - 1, py + 3)
        g.px(px + 3, py + 7)
        if self.r == 0 and not self.shop:
            g.set_font("f4x6"); g.text(70, 15, "SPACE: SHOP")
        if self.shop:
            g.color = 0; g.box(6, 10, 116, 50); g.color = 1; g.frame(6, 10, 116, 50)
            g.set_font("f4x6"); g.text(10, 17, "UPGRADES   $%d" % self.cash)
            for i, (nm, _) in enumerate(UPS):
                y = 26 + i * 8
                if i == self.ssel: g.box(8, y - 6, 112, 8); g.color = 0
                g.text(11, y, "%s L%d" % (nm, self.lv[i])); c = "$%d" % self.cost(i); g.text(117 - g.width(c), y, c); g.color = 1
            g.text(10, 58, "SPACE BUY  A/D CLOSE")
        elif self.msg_t > 0:
            g.color = 0; g.box(0, 56, 128, 8); g.color = 1; g.set_font("f4x6"); g.centre(63, self.msg)


# ====================================================================== StuntCopter
class Copter:
    name, title = "copter", "StuntCopter"
    GY = 56

    def __init__(self):
        self.hx, self.hy, self.vx, self.dir = 64.0, 18.0, 0.0, 1
        self.man = None; self.splats = []; self.level = 1; self.score = 0; self.men = 10; self.landed = 0; self.over = False
        self.wx = -30.0; self.birds = []; self.next_bird = 6.0; self.msg = ""; self.msg_t = 0.0; self.target = None
        self.set_level()

    def set_level(self): self.wsp = 12 + self.level * 3.5; self.hay = max(10, 20 - (self.level - 1) * 2)

    def drop(self):
        if self.man is None and self.men > 0:
            self.man = [self.hx, self.hy + 4, self.vx * 0.6, 0.0]

    def mouse(self, m):
        if m["abs"]: self.target = (m["abs"][0], min(34.0, max(10.0, m["abs"][1])))
        self.hx = max(6, min(121, self.hx + m["rel"][0] * 0.3))
        if m["clicks"]: self.drop()
        return []

    def update(self, dt, presses, held):
        self.msg_t = max(0, self.msg_t - dt)
        ax = ("right" in held) - ("left" in held)
        if ax: self.target = None
        if self.target:
            dx = self.target[0] - self.hx; ax = max(-1, min(1, dx / 6))
            self.hy += max(-1, min(1, (self.target[1] - self.hy) / 4)) * 30 * dt
        self.vx = ax * 50; self.hx = max(6, min(121, self.hx + self.vx * dt))
        if ax: self.dir = 1 if ax > 0 else -1
        self.hy = max(10, min(34, self.hy + (("down" in held) - ("up" in held)) * 30 * dt))
        if "fire" in presses: self.drop()
        self.wx += self.wsp * dt
        if self.wx > 140: self.wx = -40 - random.random() * 20
        if self.level >= 2:
            self.next_bird -= dt
            if self.next_bird <= 0:
                d = random.choice((1, -1)); self.birds.append([-4.0 if d > 0 else 132.0, 36 + random.random() * 12, d * (20 + self.level * 3)])
                self.next_bird = max(2.5, 8 - self.level) + random.random() * 3
        for b in self.birds[:]:
            b[0] += b[2] * dt
            if b[0] < -8 or b[0] > 136: self.birds.remove(b)
        if self.man:
            m = self.man; m[3] += 70 * dt; m[0] += m[2] * dt; m[1] += m[3] * dt
            for b in self.birds:
                if abs(m[0] - b[0]) < 3 and abs(m[1] - b[1]) < 3: m[2] = b[2] * 1.2; m[3] *= 0.5
            if m[1] >= self.GY - 2:
                hl = self.wx + 4
                if hl <= m[0] <= hl + self.hay:
                    bonus = int(15 * (1 - abs(m[0] - (hl + self.hay / 2)) / (self.hay / 2)))
                    pts = (10 + bonus) * self.level; self.score += pts; self.landed += 1
                    self.msg = "IN THE HAY! +%d" % pts; self.msg_t = 1.5
                    if self.landed % 4 == 0: self.level += 1; self.set_level(); self.msg = "LEVEL %d" % self.level
                else:
                    self.men -= 1; self.splats.append([m[0], 1.0]); self.msg = "OUCH!"; self.msg_t = 1.2
                    if self.men <= 0: self.over = True
                self.man = None
        for s in self.splats[:]:
            s[1] -= dt
            if s[1] <= 0: self.splats.remove(s)

    def draw(self, g, best):
        g.set_font("f4x6"); g.text(0, 6, str(self.score)); t = "MEN %d  LV%d" % (self.men, self.level); g.text(128 - g.width(t), 6, t)
        g.hline(0, 63, 128)
        x, y = int(self.hx), int(self.hy)                   # the copter
        g.box(x - 3, y, 7, 4); g.hline(x - 7 * self.dir, y + 1, 4) if self.dir > 0 else g.hline(x + 4, y + 1, 4)
        g.hline(x - 5, y - 2, 11 if int(time.time() * 14) % 2 else 6); g.vline(x, y - 1, 1); g.hline(x - 3, y + 5, 7)
        wx = int(self.wx)                                    # the hay wagon
        g.box(wx + 4, self.GY, self.hay, 4)
        g.frame(wx, self.GY + 3, self.hay + 8, 3); g.circle(wx + 3, 61, 1); g.circle(wx + self.hay + 4, 61, 1)
        g.hline(wx + self.hay + 8, 60, 4)
        for b in self.birds:
            bx, by = int(b[0]), int(b[1]); up = int(time.time() * 6) % 2
            g.px(bx, by); g.px(bx - 1, by - up); g.px(bx + 1, by - up); g.px(bx - 2, by - 1 + up); g.px(bx + 2, by - 1 + up)
        if self.man:
            mx, my = int(self.man[0]), int(self.man[1])
            g.vline(mx, my - 2, 3); g.px(mx - 1, my - 3); g.px(mx + 1, my - 3); g.px(mx - 1, my + 1); g.px(mx + 1, my + 1)
        for s in self.splats:
            sx = int(s[0]); g.hline(sx - 3, 62, 7); g.px(sx - 2, 61); g.px(sx + 2, 61)
        if self.msg_t > 0: g.set_font("f5x7"); g.centre(46, self.msg)


# ====================================================================== the 8x8 boards (Checkers, Chess)
def board(g, cur, sel, marks, blink):
    for r in range(8):
        for c in range(8):
            if (r + c) % 2:                                  # dark squares: a light dot pattern
                for a in range(0, 8, 2):
                    for b in range(0, 8, 2): g.px(c * 8 + a, r * 8 + b)
    for (r, c) in marks:                                  # where the chosen piece can go
        g.color = 0; g.box(c * 8 + 2, r * 8 + 2, 4, 4); g.color = 1; g.box(c * 8 + 3, r * 8 + 3, 2, 2)
    if sel: g.frame(sel[1] * 8, sel[0] * 8, 8, 8)
    if cur and blink: g.frame(cur[1] * 8, cur[0] * 8, 8, 8)


def square_at(at):
    if not at or at[0] >= 64: return None
    return (min(7, int(at[1] // 8)), min(7, int(at[0] // 8)))


class BoardGame:
    """Cursor / mouse picking for Checkers and Chess, and the Pi thinking on its own thread."""
    over_bar = True; pointer = True; flip = False     # flip: the board is drawn turned round (you at the top)
    def __init__(self):
        self.cur = (6, 3); self.sel = None; self.rep = Repeat(0.2, 0.09); self.thinking = False
        self.over = False; self.result = None; self.score = 0; self.last = ""; self.msg = ""

    def v(self, rc):                                     # a board square <-> where it is on the screen
        return (7 - rc[0], 7 - rc[1]) if rc and self.flip else rc

    def mouse(self, m):
        s = self.v(square_at(m["abs"]))
        if s: self.cur = s
        for b, at in m["clicks"]:
            s = self.v(square_at(at))
            if s: self.cur = s; self.pick()
        return []

    def move_cursor(self, presses, held, dt):
        k = -1 if self.flip else 1
        for a, (dr, dc) in (("left", (0, -k)), ("right", (0, k)), ("up", (-k, 0)), ("down", (k, 0))):
            for _ in range(self.rep.fire(a, held, presses, dt)):
                self.cur = (max(0, min(7, self.cur[0] + dr)), max(0, min(7, self.cur[1] + dc)))

    def think(self, fn):
        if self.thinking: return
        self.thinking = True
        def run():
            try: fn()
            finally: self.thinking = False
        threading.Thread(target=run, daemon=True).start()


# ====================================================================== Checkers (you: white, starting at the top)
class Checkers(BoardGame):
    name, title = "checkers", "Checkers"
    flip = True

    def __init__(self):
        super().__init__()
        self.b = [[None] * 8 for _ in range(8)]
        for r in range(8):
            for c in range(8):
                if (r + c) % 2:
                    if r < 3: self.b[r][c] = "b"
                    elif r > 4: self.b[r][c] = "w"
        self.turn = "w"; self.cur = (5, 0)

    @staticmethod
    def moves(b, side):
        """Every legal move for a side: (path of squares, captured squares). Captures are a must."""
        caps, plain = [], []
        for r in range(8):
            for c in range(8):
                p = b[r][c]
                if not p or p.lower() != side: continue
                dirs = [(-1, -1), (-1, 1)] if p == "w" else [(1, -1), (1, 1)] if p == "b" else [(-1, -1), (-1, 1), (1, -1), (1, 1)]
                for dr, dc in dirs:
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < 8 and 0 <= cc < 8 and b[rr][cc] is None: plain.append(([(r, c), (rr, cc)], []))

                def jumps(path, taken, piece):
                    r0, c0 = path[-1]; found = False
                    ds = [(-1, -1), (-1, 1)] if piece == "w" else [(1, -1), (1, 1)] if piece == "b" else [(-1, -1), (-1, 1), (1, -1), (1, 1)]
                    for dr, dc in ds:
                        mr, mc, tr, tc = r0 + dr, c0 + dc, r0 + 2 * dr, c0 + 2 * dc
                        if 0 <= tr < 8 and 0 <= tc < 8 and (mr, mc) not in taken:
                            q = b[mr][mc]
                            if q and q.lower() != side and (b[tr][tc] is None or (tr, tc) == path[0]):
                                found = True
                                crowned = piece.islower() and ((side == "w" and tr == 0) or (side == "b" and tr == 7))
                                if crowned: caps.append((path + [(tr, tc)], taken + [(mr, mc)]))
                                else: jumps(path + [(tr, tc)], taken + [(mr, mc)], piece)
                    if not found and taken: caps.append((path, taken))
                jumps([(r, c)], [], p)
        return caps if caps else plain

    @staticmethod
    def play(b, mv):
        b = [row[:] for row in b]; path, taken = mv
        (r0, c0), (r1, c1) = path[0], path[-1]
        p = b[r0][c0]; b[r0][c0] = None
        for r, c in taken: b[r][c] = None
        if (p == "w" and r1 == 0) or (p == "b" and r1 == 7): p = p.upper()
        b[r1][c1] = p
        return b

    @staticmethod
    def value(b):
        v = 0
        for r in range(8):
            for c in range(8):
                p = b[r][c]
                if p == "b": v += 100 + r * 3
                elif p == "B": v += 165
                elif p == "w": v -= 100 + (7 - r) * 3
                elif p == "W": v -= 165
        return v

    def search(self, b, side, depth, a, bt):
        ms = self.moves(b, side)
        if not ms: return (-10000 if side == "b" else 10000), None
        if depth == 0: return self.value(b), None
        best = None
        if side == "b":
            v = -99999
            for mv in ms:
                s, _ = self.search(self.play(b, mv), "w", depth - 1, a, bt)
                if s > v or (s == v and random.random() < 0.3): v, best = s, mv
                a = max(a, v)
                if a >= bt: break
        else:
            v = 99999
            for mv in ms:
                s, _ = self.search(self.play(b, mv), "b", depth - 1, a, bt)
                if s < v: v, best = s, mv
                bt = min(bt, v)
                if a >= bt: break
        return v, best

    def ai(self):
        _, mv = self.search(self.b, "b", 4, -99999, 99999)
        if mv:
            self.b = self.play(self.b, mv); self.last = "%s%d-%s%d" % ("abcdefgh"[mv[0][0][1]], 8 - mv[0][0][0], "abcdefgh"[mv[0][-1][1]], 8 - mv[0][-1][0])
        self.turn = "w"; self.check_end()

    def check_end(self):
        if not self.moves(self.b, self.turn):
            self.over = True; self.result = "YOU WIN" if self.turn == "b" else "TIDY WINS"; self.score = 1 if self.turn == "b" else 0

    def options(self):
        return [mv for mv in self.moves(self.b, "w") if self.sel and mv[0][0] == self.sel]

    def pick(self):
        if self.turn != "w" or self.thinking or self.over: return
        r, c = self.cur; p = self.b[r][c]
        if p and p.lower() == "w":
            self.sel = (r, c) if any(mv[0][0] == (r, c) for mv in self.moves(self.b, "w")) else None
            if not self.sel: self.msg = "THAT ONE CAN'T MOVE" if not self.moves(self.b, "w")[0][1] else "YOU MUST JUMP"
            return
        for mv in self.options():
            if mv[0][-1] == (r, c):
                self.b = self.play(self.b, mv); self.sel = None; self.msg = ""
                self.turn = "b"; self.check_end()
                if not self.over: self.think(self.ai)
                return

    def update(self, dt, presses, held):
        self.move_cursor(presses, held, dt)
        if "fire" in presses: self.pick()

    def draw(self, g, best):
        blink = int(time.time() * 3) % 2
        v = self.v
        board(g, v(self.cur), v(self.sel), [v(mv[0][-1]) for mv in self.options()], blink)
        for r in range(8):
            for c in range(8):
                p = self.b[r][c]
                if not p: continue
                vr, vc = v((r, c)); x, y = vc * 8 + 3, vr * 8 + 3
                g.color = 0; g.disc(x, y, 4); g.color = 1
                if p.lower() == "w": g.circle(x, y, 3)
                else: g.disc(x, y, 3)
                if p.isupper():
                    g.color = 0 if p == "B" else 1; g.px(x, y); g.px(x - 1, y); g.px(x + 1, y); g.px(x, y - 1); g.color = 1
        g.set_font("f5x7"); g.text(68, 8, "CHECKERS")
        g.set_font("f4x6")
        g.text(68, 20, "TIDY THINKING" if self.thinking else "YOUR MOVE" if self.turn == "w" else "")
        if self.last: g.text(68, 28, "TIDY: " + self.last)
        if self.msg: g.text(68, 36, self.msg[:15])
        g.text(68, 63, "WINS %d" % best)


# ====================================================================== Chess (you: white)
VAL = {"P": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 0}
N_OFF = (-21, -19, -12, -8, 8, 12, 19, 21); K_OFF = (-11, -10, -9, -1, 1, 9, 10, 11)
B_OFF = (-11, -9, 9, 11); R_OFF = (-10, -1, 1, 10)
PIECES = {
    "P": [".......", "...X...", "..XXX..", "..XXX..", "...X...", "..XXX..", ".XXXXX."],
    "N": ["..XX...", ".XXXX..", "XXXXXX.", "XX.XXX.", "..XXX..", ".XXXXX.", ".XXXXX."],
    "B": ["...X...", "..XXX..", "..X.X..", "..XXX..", "...X...", ".XXXXX.", ".XXXXX."],
    "R": [".X.X.X.", ".XXXXX.", "..XXX..", "..XXX..", "..XXX..", ".XXXXX.", ".XXXXX."],
    "Q": ["X..X..X", ".X.X.X.", ".XXXXX.", "..XXX..", "..XXX..", ".XXXXX.", ".XXXXX."],
    "K": ["...X...", "..XXX..", "...X...", ".XXXXX.", "..XXX..", ".XXXXX.", ".XXXXX."],
}


def sq(r, c): return 21 + r * 10 + c                     # mailbox square for row r (0 = top / rank 8), column c


class Pos:
    def __init__(self):
        self.b = [" "] * 120
        rows = ["rnbqkbnr", "pppppppp", "........", "........", "........", "........", "PPPPPPPP", "RNBQKBNR"]
        for r in range(8):
            for c in range(8): self.b[sq(r, c)] = rows[r][c]
        self.side = "w"; self.castle = {"K": True, "Q": True, "k": True, "q": True}; self.ep = None

    def copy(self):
        p = Pos.__new__(Pos); p.b = self.b[:]; p.side = self.side; p.castle = dict(self.castle); p.ep = self.ep; return p

    @staticmethod
    def mine(ch, side): return ch.isalpha() and (ch.isupper() if side == "w" else ch.islower())

    def attacked(self, s, by):                          # is square s attacked by side `by`?
        b = self.b
        pawn, step = ("P", 10) if by == "w" else ("p", -10)
        if b[s + step - 1] == pawn or b[s + step + 1] == pawn: return True
        for o in N_OFF:
            if b[s + o] == ("N" if by == "w" else "n"): return True
        for o in K_OFF:
            if b[s + o] == ("K" if by == "w" else "k"): return True
        for offs, kinds in ((B_OFF, "BQ"), (R_OFF, "RQ")):
            for o in offs:
                t = s + o
                while b[t] == ".": t += o
                if b[t] != " " and self.mine(b[t], by) and b[t].upper() in kinds: return True
        return False

    def king(self, side):
        return self.b.index("K" if side == "w" else "k")

    def pseudo(self):
        b, side, out = self.b, self.side, []
        for s in range(21, 99):
            p = b[s]
            if not self.mine(p, side): continue
            u = p.upper()
            if u == "P":
                d = -10 if side == "w" else 10; start = (81, 88) if side == "w" else (31, 38)
                if b[s + d] == ".":
                    out.append((s, s + d))
                    if start[0] <= s <= start[1] and b[s + 2 * d] == ".": out.append((s, s + 2 * d))
                for t in (s + d - 1, s + d + 1):
                    if (b[t].isalpha() and not self.mine(b[t], side)) or t == self.ep: out.append((s, t))
            elif u in "NK":
                for o in (N_OFF if u == "N" else K_OFF):
                    t = s + o
                    if b[t] == "." or (b[t].isalpha() and not self.mine(b[t], side)): out.append((s, t))
                if u == "K":                                # castling
                    if side == "w" and s == 95 and not self.attacked(95, "b"):
                        if self.castle["K"] and b[96] == b[97] == "." and b[98] == "R" and not self.attacked(96, "b"): out.append((95, 97))
                        if self.castle["Q"] and b[94] == b[93] == b[92] == "." and b[91] == "R" and not self.attacked(94, "b"): out.append((95, 93))
                    if side == "b" and s == 25 and not self.attacked(25, "w"):
                        if self.castle["k"] and b[26] == b[27] == "." and b[28] == "r" and not self.attacked(26, "w"): out.append((25, 27))
                        if self.castle["q"] and b[24] == b[23] == b[22] == "." and b[21] == "r" and not self.attacked(24, "w"): out.append((25, 23))
            else:
                for o in (B_OFF if u == "B" else R_OFF if u == "R" else B_OFF + R_OFF):
                    t = s + o
                    while b[t] == ".": out.append((s, t)); t += o
                    if b[t].isalpha() and not self.mine(b[t], side): out.append((s, t))
        return out

    def play(self, mv):
        f, t = mv; p = self.copy(); b = p.b; piece = b[f]
        if piece.upper() == "P" and t == self.ep: b[t + (10 if self.side == "w" else -10)] = "."
        p.ep = None
        if piece.upper() == "P" and abs(t - f) == 20: p.ep = (f + t) // 2
        if piece.upper() == "K" and abs(t - f) == 2:        # castling: the rook goes over too
            if t == 97: b[98], b[96] = ".", "R"
            elif t == 93: b[91], b[94] = ".", "R"
            elif t == 27: b[28], b[26] = ".", "r"
            elif t == 23: b[21], b[24] = ".", "r"
        b[t] = piece; b[f] = "."
        if piece == "P" and t < 31: b[t] = "Q"               # promotion (always a queen)
        if piece == "p" and t > 90: b[t] = "q"
        for s, k in ((95, "KQ"), (25, "kq"), (91, "Q"), (98, "K"), (21, "q"), (28, "k")):
            if f == s or t == s:
                for ch in k: p.castle[ch] = False
        p.side = "b" if self.side == "w" else "w"
        return p

    def legal(self):
        out = []
        for mv in self.pseudo():
            n = self.play(mv)
            if not n.attacked(n.king(self.side), n.side): out.append(mv)
        return out

    def score(self):                                    # from black's side (the Pi plays black)
        v = 0
        for s in range(21, 99):
            p = self.b[s]
            if not p.isalpha(): continue
            r, c = s // 10 - 2, s % 10 - 1
            centre = 6 - (abs(3.5 - r) + abs(3.5 - c))
            x = VAL[p.upper()]
            if p.upper() in "NB": x += centre * 4
            if p.upper() == "P": x += (r if p.islower() else 7 - r) * 6 + (centre * 2 if 2 <= c <= 5 else 0)
            v += x if p.islower() else -x
        return v


def name_sq(s): return "abcdefgh"[s % 10 - 1] + str(10 - s // 10)


class Chess(BoardGame):
    name, title = "chess", "Chess"

    def __init__(self):
        super().__init__()
        self.p = Pos(); self.depth = 2; self.cur = (6, 4); self.status = ""

    def search(self, p, depth, a, b):
        ms = p.legal()
        if not ms:
            if p.attacked(p.king(p.side), "b" if p.side == "w" else "w"): return (-50000 - depth) if p.side == "b" else (50000 + depth), None
            return 0, None
        if depth == 0: return p.score(), None
        ms.sort(key=lambda m: -VAL.get(p.b[m[1]].upper(), 0) if p.b[m[1]].isalpha() else 1)
        best = None
        if p.side == "b":
            v = -99999
            for mv in ms:
                s, _ = self.search(p.play(mv), depth - 1, a, b)
                if s > v or (s == v and random.random() < 0.25): v, best = s, mv
                a = max(a, v)
                if a >= b: break
        else:
            v = 99999
            for mv in ms:
                s, _ = self.search(p.play(mv), depth - 1, a, b)
                if s < v: v, best = s, mv
                b = min(b, v)
                if a >= b: break
        return v, best

    def ai(self):
        _, mv = self.search(self.p, self.depth + 1, -99999, 99999)
        if mv:
            self.last = name_sq(mv[0]) + name_sq(mv[1]); self.p = self.p.play(mv)
        self.check_end()

    def check_end(self):
        ms = self.p.legal(); inchk = self.p.attacked(self.p.king(self.p.side), "b" if self.p.side == "w" else "w")
        self.status = "CHECK!" if inchk else ""
        if not ms:
            self.over = True
            if inchk: self.result = "TIDY WINS" if self.p.side == "w" else "CHECKMATE!"; self.score = 1 if self.p.side == "b" else 0
            else: self.result = "STALEMATE"; self.score = 0

    def options(self):
        if not self.sel: return []
        f = sq(*self.sel)
        return [(t // 10 - 2, t % 10 - 1) for (a, t) in self.p.legal() if a == f]

    def pick(self):
        if self.p.side != "w" or self.thinking or self.over: return
        r, c = self.cur; s = sq(r, c); pc = self.p.b[s]
        if pc.isalpha() and pc.isupper():
            self.sel = (r, c); return
        if self.sel:
            mv = (sq(*self.sel), s)
            if mv in self.p.legal():
                self.p = self.p.play(mv); self.sel = None; self.last = ""
                self.check_end()
                if not self.over: self.think(self.ai)

    def chars(self, cs):
        if "l" in cs and not self.thinking: self.depth = self.depth % 3 + 1

    def update(self, dt, presses, held):
        self.move_cursor(presses, held, dt)
        if "fire" in presses: self.pick()

    def draw(self, g, best):
        blink = int(time.time() * 3) % 2
        board(g, self.cur, self.sel, self.options(), blink)
        for r in range(8):
            for c in range(8):
                pc = self.p.b[sq(r, c)]
                if not pc.isalpha(): continue
                shape = PIECES[pc.upper()]; x0, y0 = c * 8, r * 8
                on = {(x, y) for y in range(7) for x in range(7) if shape[y][x] == "X"}
                g.color = 0                                    # a clear edge round the piece, so it reads on the dots
                for (x, y) in on:
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            if 0 <= x + dx < 8 and 0 <= y + dy < 8: g.px(x0 + x + dx, y0 + y + dy)
                g.color = 1
                for (x, y) in on:
                    edge = any((x + dx, y + dy) not in on for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                    if pc.islower() or edge: g.px(x0 + x, y0 + y)     # black pieces filled, white ones outlined
        if self.sel: g.frame(self.sel[1] * 8, self.sel[0] * 8, 8, 8)
        g.set_font("f5x7"); g.text(68, 8, "CHESS")
        g.set_font("f4x6"); g.text(100, 7, "LV%d" % self.depth)
        g.text(68, 18, "THINKING..." if self.thinking else "YOUR MOVE" if self.p.side == "w" else "")
        if self.last: g.text(68, 26, "TIDY: " + self.last)
        if self.status and blink: g.set_font("f5x7"); g.text(68, 38, self.status); g.set_font("f4x6")
        g.text(68, 55, "L: LEVEL"); g.text(68, 63, "WINS %d" % best)


# ====================================================================== Doodle: draw on the little screen, save to Pictures
def png(path, rgb, w, h):
    raw = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
                chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def pictures_dir():
    try:
        import subprocess
        d = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True, text=True, timeout=3).stdout.strip()
        if d and d != os.path.expanduser("~"): return d
    except Exception:
        pass
    return os.path.expanduser("~/Pictures")


class Doodle:
    name, title = "doodle", "Doodle (draw)"
    no_score = True

    def __init__(self):
        self.px = bytearray(128 * 64); self.x, self.y = 64.0, 32.0; self.pen = False; self.erase = False
        self.size = 1; self.undo = []; self.last = None; self.msg = "H: HELP  (WHAT THE KEYS DO)"; self.msg_t = 5.0
        self.help = False
        self.score = 0; self.over = False; self.clear_ask = 0.0; self.stroke = False; self.rep = Repeat(0.12, 0.03)

    def say(self, m, t=2.5): self.msg = m; self.msg_t = t

    def snap(self):
        self.undo.append(bytes(self.px)); self.undo = self.undo[-15:]

    def dot(self, x, y, ink):
        for a in range(self.size):
            for b in range(self.size):
                xx, yy = int(x) + a - self.size // 2, int(y) + b - self.size // 2
                if 0 <= xx < 128 and 0 <= yy < 64: self.px[yy * 128 + xx] = ink

    def line(self, x0, y0, x1, y1, ink):
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for i in range(n + 1):
            t = i / n; self.dot(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, ink)

    def fill(self, x, y, ink):
        x, y = int(x), int(y)
        if not (0 <= x < 128 and 0 <= y < 64) or self.px[y * 128 + x] == ink: return
        self.snap(); old = self.px[y * 128 + x]; st = [(x, y)]
        while st:
            a, b = st.pop()
            if 0 <= a < 128 and 0 <= b < 64 and self.px[b * 128 + a] == old:
                self.px[b * 128 + a] = ink; st += [(a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)]

    def save(self):
        d = pictures_dir()
        try:
            os.makedirs(d, exist_ok=True)
            nm = time.strftime("Tidy OLED doodle %Y-%m-%d %H%M%S.png"); S = 4; w, h = 128 * S, 64 * S
            rgb = bytearray(w * h * 3)
            for y in range(64):
                col = (255, 214, 64) if y >= 48 else (120, 200, 255)
                for x in range(128):
                    if self.px[y * 128 + x]:
                        for yy in range(y * S, y * S + S):
                            i = (yy * w + x * S) * 3
                            rgb[i:i + S * 3] = bytes(col) * S
            png(os.path.join(d, nm), bytes(rgb), w, h)
            self.say("Saved to Pictures: " + nm[10:-4], 4); self.saved = os.path.join(d, nm)
        except OSError as e:
            self.say("Couldn't save (%s)" % e.__class__.__name__, 4)

    def chars(self, cs):
        for ch in cs:
            if ch == " ":
                self.pen = not self.pen; self.say("Pen down: drawing" if self.pen else "Pen up: just moving")
                if self.pen: self.snap(); self.dot(self.x, self.y, 0 if self.erase else 1)
            elif ch == "e": self.erase = not self.erase; self.say("Eraser" if self.erase else "Pen")
            elif ch == "b": self.size = self.size % 3 + 1; self.say("Brush size %d" % self.size)
            elif ch == "f": self.fill(self.x, self.y, 0 if self.erase else 1); self.say("Filled")
            elif ch == "u":
                if self.undo: self.px = bytearray(self.undo.pop()); self.say("Undone")
            elif ch == "i": self.snap(); self.px = bytearray(1 - v for v in self.px); self.say("Inverted")
            elif ch in ("c", "n"):
                self.snap(); self.px = bytearray(128 * 64); self.say("Started over (U brings it back)")
            elif ch == "\r": self.save()
            elif ch in ("h", "?", "/"): self.help = not self.help; continue
            if self.help and ch != " ": self.help = False

    def mouse(self, m):
        btn = m.get("btn", 0)
        for b, at in m["clicks"]:                          # a click: a dot (left), rubbed out (right)
            if at: self.x, self.y = at
            self.snap(); self.dot(self.x, self.y, 0 if b == "R" else (0 if self.erase else 1)); self.last = (self.x, self.y)
        pts = m.get("path", [])
        if m["rel"][0] or m["rel"][1]:
            nx = max(0, min(127, self.x + m["rel"][0] * 0.35)); ny = max(0, min(63, self.y + m["rel"][1] * 0.35))
            pts = pts + [(nx, ny, btn)]
        if m["abs"] and not pts: self.x, self.y = m["abs"]
        for (x, y, b) in pts:
            if b:
                if not self.stroke: self.snap(); self.stroke = True; self.last = (self.x, self.y)
                ink = 0 if (b == 2 or self.erase) else 1
                lx, ly = self.last if self.last else (x, y)
                self.line(lx, ly, x, y, ink); self.last = (x, y)
            else:
                self.stroke = False; self.last = None
            self.x, self.y = x, y
        if not btn and not pts: self.stroke = False
        return []

    def update(self, dt, presses, held):
        self.msg_t = max(0, self.msg_t - dt)
        for a, (dx, dy) in (("left", (-1, 0)), ("right", (1, 0)), ("up", (0, -1)), ("down", (0, 1))):
            for _ in range(self.rep.fire(a, held, presses, dt)):
                ox, oy = self.x, self.y
                self.x = max(0, min(127, self.x + dx)); self.y = max(0, min(63, self.y + dy))
                if self.pen: self.line(ox, oy, self.x, self.y, 0 if self.erase else 1)

    def draw(self, g, best):
        if self.help:                                      # what the keys do
            g.set_font("f4x6"); g.centre(6, "DOODLE KEYS  (H TO CLOSE)"); g.hline(0, 8, 128)
            rows = (("SPACE", "PEN UP / DOWN"), ("ARROWS", "MOVE, DRAWS IF PEN DOWN"), ("E", "ERASER ON / OFF"),
                    ("B", "BRUSH SIZE 1 2 3"), ("F", "FILL"), ("U", "UNDO"), ("C", "START OVER"), ("ENTER", "SAVE TO PICTURES"))
            for i, (k, v) in enumerate(rows):
                g.text(1, 15 + i * 6, k); g.text(30, 15 + i * 6, v)
            g.centre(63, "MOUSE: LEFT DRAWS, RIGHT RUBS")
            return
        g.buf[:] = self.px
        x, y = int(self.x), int(self.y)
        if True:                                           # the cursor (steady): a small cross that shows on ink and paper
            for (a, b) in ((x - 2, y), (x - 1, y), (x + 1, y), (x + 2, y), (x, y - 2), (x, y - 1), (x, y + 1), (x, y + 2)):
                if 0 <= a < 128 and 0 <= b < 64: g.buf[b * 128 + a] ^= 1
        if self.msg_t > 0:
            g.color = 0; g.box(0, 56, 128, 8); g.color = 1; g.set_font("f4x6"); g.fit(1, 63, self.msg)

    def state(self):
        return {"pen": self.pen, "erase": self.erase, "size": self.size, "msg": self.msg if self.msg_t > 0 else ""}


NEW_GAMES = [Mines, Twenty48, Paradrop, Drill, Copter, Checkers, Chess, Doodle]
