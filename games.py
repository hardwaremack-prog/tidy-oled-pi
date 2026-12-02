# Tidy OLED games: Snake, Blocks, Bricks and Missile Command on the little 128x64 screen.
# Controls (keyboard, the remote window, or its on-screen pad):
#   W A S D or the arrow keys = move,  Space / Enter = fire / drop / launch,  P = pause,  Esc / Q = back
# The mouse (over the remote's screen mirror, or the Pi's own mouse):
#   Missile Command: aim and click to fire.  Bricks: the paddle follows; click launches.
#   Blocks: move to line up; left click turns, right click drops.  Snake: click beside the head to turn that way.
# The two-colour module's yellow strip is the bottom 16 rows: the games keep their scores and grounds there.

import json, math, os, random, threading

ACTIONS = ("left", "right", "up", "down", "fire", "pause", "quit")


class Keys:
    """What's held right now, and the presses since the last frame (from the remote and the Pi's keyboard)."""
    def __init__(self):
        self.held = set(); self.q = []; self.lock = threading.Lock()
        self.abs = None; self.rel = [0.0, 0.0]; self.clicks = []     # the mouse
        self.btn = 0; self.path = []                                  # held mouse button (1 left, 2 right) and where it went
        self.typed = []                                               # letters, for games that use them (Doodle, Chess...)

    def down(self, a):
        if a not in ACTIONS: return
        with self.lock:
            if a not in self.held:
                self.held.add(a); self.q.append(a)

    def up(self, a):
        with self.lock:
            self.held.discard(a)

    def tap(self, a):
        with self.lock:
            self.q.append(a)

    def clear(self):
        with self.lock:
            self.held.clear(); self.q.clear(); self.abs = None; self.rel = [0.0, 0.0]; self.clicks = []
            self.btn = 0; self.path = []; self.typed = []

    def point(self, x, y, btn=None):                  # the mouse over the remote's mirror (screen pixels)
        with self.lock:
            self.abs = (max(0.0, min(127.0, x)), max(0.0, min(63.0, y)))
            if btn is not None: self.btn = btn
            self.path.append(self.abs + (self.btn,)); self.path = self.path[-200:]

    def button(self, btn):                            # the Pi's mouse: a button held (1 / 2) or let go (0)
        with self.lock: self.btn = btn

    def char(self, ch):
        with self.lock:
            self.typed.append(ch); self.typed = self.typed[-40:]

    def take_chars(self):
        with self.lock:
            t, self.typed = self.typed, []
            return t

    def nudge(self, dx, dy):                          # the Pi's mouse (how far it moved)
        with self.lock: self.rel[0] += dx; self.rel[1] += dy

    def click(self, button, x=None, y=None):
        with self.lock:
            if x is not None: self.abs = (max(0.0, min(127.0, x)), max(0.0, min(63.0, y)))
            self.clicks.append((button, self.abs))

    def take_mouse(self):
        with self.lock:
            m = {"abs": self.abs, "rel": tuple(self.rel), "clicks": self.clicks, "btn": self.btn, "path": self.path}
            self.abs = None; self.rel = [0.0, 0.0]; self.clicks = []; self.path = []
            return m

    def take(self):
        with self.lock:
            p, self.q = self.q, []
            return p, set(self.held)


from gamekit import Repeat, hud                       # noqa: E402  (shared with games2.py)


# ====================================================================== Snake
class Snake:
    name, title = "snake", "Snake"
    CELL, COLS, ROWS, X0, Y0 = 3, 42, 15, 1, 1

    def __init__(self):
        cy = self.ROWS // 2
        self.body = [(8, cy), (7, cy), (6, cy)]
        self.dir = (1, 0); self.turns = []
        self.step = 0.14; self.acc = 0.0
        self.score = 0; self.over = False; self.t = 0.0
        self.place_food()

    def place_food(self):
        free = [(x, y) for x in range(self.COLS) for y in range(self.ROWS) if (x, y) not in self.body]
        self.food = random.choice(free)

    def mouse(self, m):
        out = []
        for b, at in m["clicks"]:
            if not at: continue
            hx = self.X0 + self.body[0][0] * self.CELL + 1; hy = self.Y0 + self.body[0][1] * self.CELL + 1
            d = self.turns[-1] if self.turns else self.dir
            if d[0]: out.append("up" if at[1] < hy else "down")     # going sideways: turn up or down
            else: out.append("left" if at[0] < hx else "right")
        return out

    def update(self, dt, presses, held):
        self.t += dt
        for a in presses:
            d = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.get(a)
            last = self.turns[-1] if self.turns else self.dir
            if d and d != last and (d[0] != -last[0] or d[1] != -last[1]) and len(self.turns) < 3:
                self.turns.append(d)
        self.acc += dt
        while self.acc >= self.step and not self.over:
            self.acc -= self.step
            if self.turns: self.dir = self.turns.pop(0)
            hx, hy = self.body[0][0] + self.dir[0], self.body[0][1] + self.dir[1]
            if not (0 <= hx < self.COLS and 0 <= hy < self.ROWS) or (hx, hy) in self.body[:-1]:
                self.over = True; return
            self.body.insert(0, (hx, hy))
            if (hx, hy) == self.food:
                self.score += 10; self.step = max(0.06, self.step - 0.004)
                if len(self.body) >= self.COLS * self.ROWS: self.over = True; return
                self.place_food()
            else:
                self.body.pop()

    def draw(self, g, best):
        g.frame(0, 0, 128, 48)
        c = self.CELL
        for i, (x, y) in enumerate(self.body):
            px, py = self.X0 + x * c, self.Y0 + y * c
            if i == 0: g.box(px, py, 3, 3)
            else: g.box(px, py, 2, 2)
        fx, fy = self.X0 + self.food[0] * c, self.Y0 + self.food[1] * c
        if int(self.t * 6) % 2: g.box(fx, fy, 3, 3)
        else: g.px(fx + 1, fy); g.px(fx, fy + 1); g.px(fx + 2, fy + 1); g.px(fx + 1, fy + 2)
        hud(g, "SCORE %d" % self.score, "BEST %d" % max(best, self.score))


# ====================================================================== Blocks (falling blocks)
SHAPES = {
    "I": [(0, 1), (1, 1), (2, 1), (3, 1)], "O": [(1, 0), (2, 0), (1, 1), (2, 1)], "T": [(1, 0), (0, 1), (1, 1), (2, 1)],
    "S": [(1, 0), (2, 0), (0, 1), (1, 1)], "Z": [(0, 0), (1, 0), (1, 1), (2, 1)], "J": [(0, 0), (0, 1), (1, 1), (2, 1)],
    "L": [(2, 0), (0, 1), (1, 1), (2, 1)],
}


class Blocks:
    name, title = "blocks", "Blocks"
    W, H, CELL, WX, WY = 10, 20, 3, 49, 2               # the well: 30 x 60 pixels, framed

    def __init__(self):
        self.grid = [[0] * self.W for _ in range(self.H)]
        self.bag = []; self.next = self.take(); self.spawn()
        self.score = 0; self.lines = 0; self.level = 1; self.acc = 0.0
        self.rep = Repeat(); self.over = False; self.flash = 0.0

    def take(self):
        if not self.bag:
            self.bag = list(SHAPES); random.shuffle(self.bag)
        return self.bag.pop()

    def spawn(self):
        self.kind = self.next; self.next = self.take()
        self.cells = list(SHAPES[self.kind]); self.x = 3; self.y = 0
        if not self.fits(self.cells, self.x, self.y): self.over = True

    def fits(self, cells, x, y):
        for cx, cy in cells:
            gx, gy = x + cx, y + cy
            if gx < 0 or gx >= self.W or gy >= self.H or (gy >= 0 and self.grid[gy][gx]): return False
        return True

    def rotate(self):
        if self.kind == "O": return
        n = 4 if self.kind == "I" else 3
        rc = [(n - 1 - cy, cx) for cx, cy in self.cells]
        for kick in (0, -1, 1, -2, 2):
            if self.fits(rc, self.x + kick, self.y):
                self.cells = rc; self.x += kick; return

    def lock(self):
        for cx, cy in self.cells:
            if self.y + cy >= 0: self.grid[self.y + cy][self.x + cx] = 1
        full = [r for r in range(self.H) if all(self.grid[r])]
        for r in full:
            del self.grid[r]; self.grid.insert(0, [0] * self.W)
        if full:
            self.score += (0, 40, 100, 300, 1200)[len(full)] * self.level
            self.lines += len(full); self.level = 1 + self.lines // 10; self.flash = 0.15
        self.spawn()

    def mouse(self, m):
        out = []
        if m["abs"]:                                   # line the piece up under the mouse
            want = int((m["abs"][0] - self.WX) // self.CELL) - 1
            for _ in range(self.W):
                if want < self.x and self.fits(self.cells, self.x - 1, self.y): self.x -= 1
                elif want > self.x and self.fits(self.cells, self.x + 1, self.y): self.x += 1
                else: break
        self.mrel = getattr(self, "mrel", 0.0) + m["rel"][0]
        while abs(self.mrel) >= 14:                    # the Pi's mouse: a column for every bit of movement
            step = 1 if self.mrel > 0 else -1; self.mrel -= 14 * step
            if self.fits(self.cells, self.x + step, self.y): self.x += step
        for b, at in m["clicks"]:
            out.append("fire" if b == "R" else "up")
        return out

    def update(self, dt, presses, held):
        self.flash = max(0, self.flash - dt)
        for _ in range(self.rep.fire("left", held, presses, dt)):
            if self.fits(self.cells, self.x - 1, self.y): self.x -= 1
        for _ in range(self.rep.fire("right", held, presses, dt)):
            if self.fits(self.cells, self.x + 1, self.y): self.x += 1
        if "up" in presses: self.rotate()
        if "fire" in presses:                          # drop it all the way
            while self.fits(self.cells, self.x, self.y + 1):
                self.y += 1; self.score += 2
            self.lock(); self.acc = 0; return
        step = 0.04 if "down" in held else max(0.08, 0.8 - (self.level - 1) * 0.07)
        self.acc += dt
        while self.acc >= step and not self.over:
            self.acc -= step
            if self.fits(self.cells, self.x, self.y + 1):
                self.y += 1
                if "down" in held: self.score += 1
            else:
                self.lock(); self.acc = 0; break

    def draw(self, g, best):
        c = self.CELL
        g.frame(self.WX - 1, self.WY - 1, self.W * c + 2, self.H * c + 2)
        for r in range(self.H):
            for x in range(self.W):
                if self.grid[r][x]: g.box(self.WX + x * c, self.WY + r * c, 2, 2)
        gy = self.y                                     # where it would land: a dot in each cell
        while self.fits(self.cells, self.x, gy + 1): gy += 1
        for cx, cy in self.cells:
            if gy + cy >= 0: g.px(self.WX + (self.x + cx) * c + 1, self.WY + (gy + cy) * c + 1)
        for cx, cy in self.cells:
            if self.y + cy >= 0: g.box(self.WX + (self.x + cx) * c, self.WY + (self.y + cy) * c, 2, 2)
        g.set_font("f5x7"); g.text(10, 8, "NEXT")
        for cx, cy in SHAPES[self.next]:
            g.box(10 + cx * 5, 14 + cy * 5, 4, 4)
        g.set_font("f4x6"); g.text(2, 38, "BEST"); g.set_font("f5x7"); g.text(2, 46, str(max(best, self.score)))
        g.set_font("f4x6")
        g.text(86, 7, "SCORE"); g.set_font("f6x10"); g.text(86, 18, str(self.score))
        g.set_font("f4x6"); g.text(86, 29, "LINES"); g.set_font("f6x10"); g.text(86, 40, str(self.lines))
        g.set_font("f6x10"); g.text(86, 61, "LV %d" % self.level)
        g.set_font("f4x6"); g.text(2, 61, "W:TURN")
        if self.flash > 0:
            g.frame(self.WX - 2, self.WY - 2, self.W * c + 4, self.H * c + 4)


# ====================================================================== Bricks
class Bricks:
    name, title = "bricks", "Bricks"
    BW, BH, COLS, ROWS, BX, BY = 11, 3, 10, 5, 4, 11

    def __init__(self):
        self.score = 0; self.lives = 3; self.level = 1; self.over = False
        self.pw = 22; self.px = 64 - 11; self.t = 0.0
        self.new_level()

    def new_level(self):
        self.bricks = set()
        for r in range(self.ROWS):
            for c in range(self.COLS):
                if self.level % 3 == 2 and (r + c) % 2: continue          # every few levels a new pattern
                if self.level % 3 == 0 and c in (4, 5) and r < 3: continue
                self.bricks.add((c, r))
        self.reset_ball()

    def reset_ball(self):
        self.stuck = True; self.speed = 70 + (self.level - 1) * 10
        self.bx, self.by = self.px + self.pw / 2 - 1, 57.0; self.vx = self.vy = 0.0

    def launch(self):
        a = math.radians(random.uniform(-35, 35))
        self.vx, self.vy = math.sin(a) * self.speed, -math.cos(a) * self.speed; self.stuck = False

    def mouse(self, m):
        if m["abs"]: self.px = max(0, min(128 - self.pw, m["abs"][0] - self.pw / 2))
        self.px = max(0, min(128 - self.pw, self.px + m["rel"][0] * 0.35))
        return ["fire" for _ in m["clicks"]]

    def update(self, dt, presses, held):
        self.t += dt
        mv = (("right" in held) - ("left" in held)) * 120 * dt
        self.px = max(0, min(128 - self.pw, self.px + mv))
        if self.stuck:
            self.bx = self.px + self.pw / 2 - 1
            if "fire" in presses or "up" in presses: self.launch()
            return
        n = max(1, int(math.hypot(self.vx, self.vy) * dt) + 1)        # small steps: never jump through a brick
        for _ in range(n):
            ox, oy = self.bx, self.by
            self.bx += self.vx * dt / n; self.by += self.vy * dt / n
            if self.bx < 0: self.bx = 0; self.vx = abs(self.vx)
            if self.bx > 126: self.bx = 126; self.vx = -abs(self.vx)
            if self.by < 8: self.by = 8; self.vy = abs(self.vy)
            if self.vy > 0 and 58 <= self.by + 2 <= 61 and self.px - 1 <= self.bx + 1 <= self.px + self.pw + 1:
                off = ((self.bx + 1) - (self.px + self.pw / 2)) / (self.pw / 2)       # where it hit: the angle
                a = math.radians(max(-60, min(60, off * 60)))
                sp = math.hypot(self.vx, self.vy)
                self.vx, self.vy = math.sin(a) * sp, -math.cos(a) * sp; self.by = 56
            hit = None
            for (c, r) in self.bricks:
                x0, y0 = self.BX + c * (self.BW + 1), self.BY + r * (self.BH + 1)
                if self.bx + 2 > x0 and self.bx < x0 + self.BW and self.by + 2 > y0 and self.by < y0 + self.BH:
                    hit = (c, r, x0, y0); break
            if hit:
                c, r, x0, y0 = hit
                self.bricks.discard((c, r)); self.score += 10 * (self.ROWS - r)
                if ox + 2 <= x0 or ox >= x0 + self.BW: self.vx = -self.vx
                else: self.vy = -self.vy
                sp = math.hypot(self.vx, self.vy); k = min(150, sp + 1.5) / sp
                self.vx *= k; self.vy *= k
                if not self.bricks:
                    self.level += 1; self.score += 100; self.new_level(); return
            if self.by > 64:
                self.lives -= 1
                if self.lives <= 0: self.over = True
                else: self.reset_ball()
                return

    def draw(self, g, best):
        g.set_font("f4x6"); g.text(0, 6, "%d" % self.score)
        b = "BEST %d" % max(best, self.score); g.text(64 - g.width(b) // 2, 6, b)
        for i in range(self.lives): g.box(124 - i * 6, 2, 4, 4)
        g.hline(0, 8, 128)
        for (c, r) in self.bricks:
            g.box(self.BX + c * (self.BW + 1), self.BY + r * (self.BH + 1), self.BW, self.BH)
        g.box(int(self.px), 59, self.pw, 2)
        g.box(int(self.bx), int(self.by), 2, 2)
        if self.stuck and int(self.t * 3) % 2:
            g.set_font("f4x6"); g.centre(45, "SPACE TO LAUNCH")


# ====================================================================== Missile Command
CITY_X = (14, 34, 94, 114)
BASE_X = 64


class Missiles:
    name, title = "missile", "Missile Command"

    def __init__(self):
        self.score = 0; self.wave = 0; self.over = False
        self.cities = [True] * 4; self.cx, self.cy = 64.0, 30.0
        self.next_wave()

    def next_wave(self):
        self.wave += 1; self.ammo = 15; self.base_ok = True
        self.to_spawn = 7 + 3 * self.wave; self.spawn_t = 1.2
        self.enemy = []; self.shots = []; self.booms = []; self.banner = 2.0

    def targets(self):
        t = [CITY_X[i] for i in range(4) if self.cities[i]]
        if self.base_ok: t.append(BASE_X)
        return t or [64]

    def add_enemy(self, x0=None, y0=8.0):
        tx = random.choice(self.targets()) + random.uniform(-3, 3)
        x0 = random.uniform(4, 124) if x0 is None else x0
        sp = 6 + 2.2 * self.wave
        d = math.hypot(tx - x0, 58 - y0)
        self.enemy.append({"sx": x0, "sy": y0, "x": x0, "y": y0, "tx": tx, "vx": (tx - x0) / d * sp, "vy": (58 - y0) / d * sp,
                           "split": self.wave >= 3 and random.random() < 0.18})

    def boom(self, x, y, big=9):
        self.booms.append({"x": x, "y": y, "t": 0.0, "max": big})

    @staticmethod
    def radius(b):                                     # grows, holds, shrinks
        t, m = b["t"], b["max"]
        return m * t / 0.4 if t < 0.4 else m if t < 0.6 else max(0, m * (1 - (t - 0.6) / 0.4))

    def mouse(self, m):
        if m["abs"]: self.cx, self.cy = m["abs"][0], m["abs"][1]
        self.cx += m["rel"][0] * 0.3; self.cy += m["rel"][1] * 0.3
        self.cx = max(2, min(125, self.cx)); self.cy = max(10, min(50, self.cy))
        return ["fire" for _ in m["clicks"]]

    def update(self, dt, presses, held):
        self.banner = max(0, self.banner - dt)
        sp = 85 * dt
        self.cx = max(2, min(125, self.cx + (("right" in held) - ("left" in held)) * sp))
        self.cy = max(10, min(50, self.cy + (("down" in held) - ("up" in held)) * sp))
        if "fire" in presses and self.ammo > 0 and self.base_ok and len(self.shots) < 3:
            self.ammo -= 1
            d = math.hypot(self.cx - BASE_X, self.cy - 53)
            self.shots.append({"x": BASE_X, "y": 53.0, "tx": self.cx, "ty": self.cy,
                               "vx": (self.cx - BASE_X) / d * 130, "vy": (self.cy - 53) / d * 130})
        if self.banner <= 0 and self.to_spawn > 0:
            self.spawn_t -= dt
            if self.spawn_t <= 0:
                self.add_enemy(); self.to_spawn -= 1
                self.spawn_t = random.uniform(0.5, 2.0) / (1 + self.wave * 0.15)
        for s in self.shots[:]:
            s["x"] += s["vx"] * dt; s["y"] += s["vy"] * dt
            if s["y"] <= s["ty"]:
                self.shots.remove(s); self.boom(s["tx"], s["ty"])
        for b in self.booms[:]:
            b["t"] += dt
            if b["t"] > 1.0: self.booms.remove(b)
        for e in self.enemy[:]:
            e["x"] += e["vx"] * dt; e["y"] += e["vy"] * dt
            if e["split"] and e["y"] > 26:              # some split in three
                e["split"] = False
                for _ in range(2): self.add_enemy(e["x"], e["y"])
            if any(math.hypot(e["x"] - b["x"], e["y"] - b["y"]) <= self.radius(b) for b in self.booms):
                self.enemy.remove(e); self.score += 25; self.boom(e["x"], e["y"], 5); continue
            if e["y"] >= 58:
                self.enemy.remove(e); self.boom(e["x"], 58, 6)
                for i, x in enumerate(CITY_X):
                    if self.cities[i] and abs(e["x"] - x) <= 6: self.cities[i] = False
                if abs(e["x"] - BASE_X) <= 5: self.base_ok = False; self.ammo = 0
        if not any(self.cities):
            self.over = True; return
        if self.banner <= 0 and self.to_spawn == 0 and not self.enemy and not self.shots and not self.booms:
            self.score += 5 * self.ammo + 100 * sum(self.cities)
            self.next_wave()

    def draw(self, g, best):
        g.set_font("f4x6"); g.text(0, 6, str(self.score))
        w = "WAVE %d" % self.wave; g.text(64 - g.width(w) // 2, 6, w)
        a = "AMMO %d" % self.ammo; g.text(128 - g.width(a), 6, a)
        g.hline(0, 63, 128)                            # the ground, cities and the base (in the yellow strip)
        for i, x in enumerate(CITY_X):
            if self.cities[i]:
                g.box(x - 4, 59, 9, 4); g.box(x - 3, 57, 2, 2); g.box(x + 1, 56, 2, 3)
            else:
                g.px(x - 3, 62); g.px(x, 61); g.px(x + 3, 62)
        if self.base_ok:
            g.triangle(BASE_X - 5, 62, BASE_X + 5, 62, BASE_X, 54)
        else:
            g.hline(BASE_X - 4, 62, 9)
        for e in self.enemy:
            g.line(e["sx"], e["sy"], e["x"], e["y"]); g.box(int(e["x"]) - 1, int(e["y"]) - 1, 2, 2)
        for s in self.shots:
            g.line(BASE_X, 53, s["x"], s["y"])
            g.px(int(s["tx"]) - 1, int(s["ty"]) - 1); g.px(int(s["tx"]) + 1, int(s["ty"]) + 1)
            g.px(int(s["tx"]) + 1, int(s["ty"]) - 1); g.px(int(s["tx"]) - 1, int(s["ty"]) + 1)
        for b in self.booms:
            r = int(round(self.radius(b)))
            if r > 0:
                if int(b["t"] * 12) % 2: g.disc(int(b["x"]), int(b["y"]), r)
                else: g.circle(int(b["x"]), int(b["y"]), r)
        x, y = int(self.cx), int(self.cy)
        g.hline(x - 4, y, 3); g.hline(x + 2, y, 3); g.vline(x, y - 4, 3); g.vline(x, y + 2, 3)
        if self.banner > 0:
            g.set_font("helvB12"); g.centre(32, "WAVE %d" % self.wave)
            if self.wave == 1:
                g.set_font("f4x6"); g.centre(44, "SAVE THE CITIES")


GAMES = [Snake, Blocks, Bricks, Missiles]
BY_NAME = {c.name: c for c in GAMES}


# ====================================================================== menu, pause, game over
class Runner:
    def __init__(self, keys, state_path, apps=None):
        self.keys = keys; self.path = state_path; self.apps = apps
        self.state = "menu"; self.sel = 0; self.game = None; self.t = 0.0; self.new_best = False
        self.best = self.load().get("best", {})
        self.stack = []; self.items = []; self.items_t = -9.0
        self.open("games")

    # ---- the folders (Ctrl+Alt+A: APPS > Games, Utilities, MP3, MIDI, Pictures)
    def root(self):
        if self.apps: return self.apps.root()
        return [{"label": c.title, "kind": "game", "name": c.name} for c in GAMES]

    def games_items(self):
        if self.apps: return self.apps.games()
        return self.root()

    def open(self, where="apps"):
        """Show the menu: at the top (apps) or in the Games folder (games / menu)."""
        self.stack = [["APPS" if self.apps else "GAMES", self.root, 0]]
        if self.apps and where in ("games", "menu"): self.stack.append(["GAMES", self.games_items, 0])
        self.state = "menu"; self.refresh()

    def refresh(self):
        try: self.items = self.stack[-1][1]()
        except Exception as e: self.items = [{"label": "(couldn't open: %s)" % e.__class__.__name__, "kind": "note"}]
        self.items_t = self.t
        self.stack[-1][2] = max(0, min(len(self.items) - 1, self.stack[-1][2]))

    @property
    def msel(self): return self.stack[-1][2]

    @msel.setter
    def msel(self, v): self.stack[-1][2] = v

    def activate(self, it):
        k = it["kind"]
        if k == "folder":
            self.stack.append([it["label"].upper(), it["open"], 0]); self.refresh()
        elif k == "game":
            self.start(it["name"])
        elif k in ("action", "file"):
            if it["do"]() == "exit": return "exit"
            self.refresh()
        elif k == "view":                              # a full-screen app (the system monitor); Esc comes back here
            self.game = it["make"](); self.state = "play"; self.keys.clear()
        elif k == "picture":
            from apps import PictureView
            self.game = PictureView(it["files"], it["i"], self.edit_picture); self.state = "play"; self.keys.clear()
        return None

    def edit_picture(self, px):                        # a saved drawing back into Doodle, to carry on with it
        self.start("doodle", intro=False); self.game.snap(); self.game.px = bytearray(px); self.game.say("Opened in Doodle")

    def load(self):
        try:
            with open(self.path) as f: return json.load(f)
        except Exception: return {}

    def save_best(self):
        d = self.load(); d["best"] = self.best
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w") as f: json.dump(d, f)
        except OSError: pass

    @property
    def name(self):
        return self.game.name if self.game and self.state != "menu" else None

    def start(self, name, intro=True):
        cls = BY_NAME.get(name)
        if not cls: self.state = "menu"; return
        self.sel = GAMES.index(cls); self.state = "intro" if intro else "play"; self.keys.clear(); self.intro_t = self.t
        if self.apps and len(self.stack) == 1:         # (opened from the remote: Esc comes back to the right folder)
            self.stack.append(["UTILITIES" if name == "doodle" else "GAMES",
                               self.apps.utilities if name == "doodle" else self.games_items, 0]); self.refresh()
        if cls.name == "doodle":                       # Doodle keeps the drawing while the games stay open
            self.doodle = getattr(self, "doodle", None) or cls(); self.game = self.doodle
        else:
            self.game = cls()

    def update(self, dt):
        """Returns "exit" when the player leaves the games."""
        self.t += dt
        presses, held = self.keys.take()
        m = self.keys.take_mouse()
        typed = self.keys.take_chars()
        if self.state == "menu":
            if self.t - self.items_t > 2: self.refresh()   # (songs playing, new files)
            n = len(self.items); top = self.menu_top()
            if m["abs"] and 12 <= m["abs"][1] < 12 + 9 * 4 and n:            # point at one; click opens it
                self.msel = min(n - 1, top + int((m["abs"][1] - 12) // 9))
            if m["rel"][1] and n:
                self.mwheel = getattr(self, "mwheel", 0.0) + m["rel"][1]
                while abs(self.mwheel) >= 20:
                    st = 1 if self.mwheel > 0 else -1; self.mwheel -= 20 * st; self.msel = (self.msel + st) % n
            if m["clicks"]: presses = presses + [("quit" if b == "R" else "fire") for b, _ in m["clicks"]]
            for a in presses:
                if a == "up" and n: self.msel = (self.msel - 1) % n
                elif a == "down" and n: self.msel = (self.msel + 1) % n
                elif a in ("fire", "right") and n:
                    if self.activate(self.items[self.msel]) == "exit": return "exit"
                    return None
                elif a in ("quit", "left"):
                    if len(self.stack) == 1: return "exit"
                    self.stack.pop(); self.refresh(); return None
        elif self.state == "intro":                    # the start screen: Space / Enter / a click to play
            if typed and "\r" in typed: presses = presses + ["fire"]
            if m["clicks"] and self.t - self.intro_t > 0.3: presses = presses + ["fire"]
            if "quit" in presses: self.state = "menu"; self.refresh()
            elif ("fire" in presses or "right" in presses) and self.t - self.intro_t > 0.3:
                self.state = "play"; self.keys.clear()
        elif self.state == "play":
            if getattr(self.game, "pointer", False): m = self.pointer(m)
            if hasattr(self.game, "mouse"): presses = presses + self.game.mouse(m)
            if typed and hasattr(self.game, "chars"): self.game.chars(typed)
            if "quit" in presses: self.state = "menu"; return None
            if "pause" in presses: self.state = "paused"; return None
            self.game.update(min(dt, 0.1), presses, held)
            if self.game.over:
                self.state = "over"; self.t = 0.0
                b = self.best.get(self.game.name, 0)
                if getattr(self.game, "result", None) is not None:    # board games: count the wins
                    self.new_best = self.game.score > 0
                    if self.new_best: self.best[self.game.name] = b + 1; self.save_best()
                else:
                    self.new_best = self.game.score > b
                    if self.new_best: self.best[self.game.name] = self.game.score; self.save_best()
        elif self.state == "paused":
            if m["clicks"]: presses = presses + ["pause"]
            if "quit" in presses: self.state = "menu"
            elif "pause" in presses or "fire" in presses: self.state = "play"
        elif self.state == "over":
            if m["clicks"] and self.t > 0.8: presses = presses + ["fire"]
            if self.t > 0.8:                           # (a moment, so a held fire key doesn't restart it)
                if "fire" in presses: self.start(self.game.name, intro=False)
                elif "quit" in presses: self.state = "menu"
        return None

    def pointer(self, m):
        """The Pi's own mouse only says how far it moved: keep an arrow on the screen and click where it points."""
        if not hasattr(self, "vp"): self.vp = [64.0, 32.0]; self.vp_t = 0.0
        if m["abs"]:                                   # the remote's mouse knows where it is
            self.vp = list(m["abs"])
        elif m["rel"][0] or m["rel"][1]:
            self.vp[0] = max(0.0, min(127.0, self.vp[0] + m["rel"][0] * 0.25))
            self.vp[1] = max(0.0, min(63.0, self.vp[1] + m["rel"][1] * 0.25))
            self.vp_t = self.t; m = dict(m, abs=tuple(self.vp))
        if any(at is None for b, at in m["clicks"]):
            m = dict(m, clicks=[(b, at if at is not None else tuple(self.vp)) for b, at in m["clicks"]])
        return dict(m, rel=(0.0, 0.0))

    def draw_pointer(self, g):                         # a small arrow, drawn so it shows on light and dark
        if not getattr(self.game, "pointer", False) or self.t - getattr(self, "vp_t", -99) > 4: return
        x0, y0 = int(self.vp[0]), int(self.vp[1])
        for y, row in enumerate(("X....", "XX...", "XXX..", "XXXX.", "XX...", "X.X..")):
            for x, ch in enumerate(row):
                if ch == "X" and 0 <= x0 + x < 128 and 0 <= y0 + y < 64: g.buf[(y0 + y) * 128 + x0 + x] ^= 1

    def menu_top(self):                               # the menu shows 4 at a time and scrolls
        return max(0, min(len(self.items) - 4, self.msel - 1))

    def draw(self, g):
        g.clear(); g.color = 1
        if self.state == "menu":
            n = len(self.items); sel = self.msel
            g.set_font("f5x7")
            title = " > ".join(t for t, _, _ in self.stack[-2:]) if len(self.stack) > 1 else self.stack[0][0]
            g.text(1, 7, title); pos = "%d/%d" % (sel + 1, n) if n else ""; g.text(118 - g.width(pos), 7, pos)
            g.hline(0, 10, 128)
            top = self.menu_top()
            if top > 0: g.triangle(122, 7, 126, 7, 124, 4)
            if top + 4 < n: g.triangle(122, 4, 126, 4, 124, 7)
            g.set_font("f6x10")
            for i, it in enumerate(self.items[top:top + 4], start=top):
                y = 21 + (i - top) * 9
                right = ""
                if it["kind"] == "game" and self.best.get(it["name"]): right = str(self.best[it["name"]])
                if i == sel and it["kind"] != "note":
                    g.box(0, y - 8, 128, 9); g.color = 0
                if it["kind"] == "note": g.set_font("f4x6"); g.fit(4, y - 1, it["label"]); g.set_font("f6x10")
                else: g.fit(4 + (7 if it.get("playing") else 0), y, it["label"], 118 - g.width(right))
                if it.get("playing"):                  # a music note: playing now
                    g.disc(4, y - 2, 1); g.vline(5, y - 7, 6); g.px(6, y - 7); g.px(7, y - 6)
                if it["kind"] == "folder": g.triangle(120, y - 7, 120, y - 1, 124, y - 4)
                elif right: g.text(124 - g.width(right), y, right)
                g.color = 1
            if not n: g.set_font("f5x7"); g.centre(34, "(empty)")
            g.set_font("f4x6")
            g.centre(63, "W/S PICK  SPACE OPEN  ESC BACK" if len(self.stack) > 1 else "W/S PICK  SPACE OPEN  ESC CLOSE")
            return
        if self.state == "intro":
            from intro import draw_intro
            draw_intro(g, self.game, self.best.get(self.game.name, 0), self.t - getattr(self, "intro_t", 0)); return
        self.game.draw(g, self.best.get(self.game.name, 0))
        if self.state == "play": self.draw_pointer(g)
        if self.state == "over" and getattr(self.game, "over_bar", False):
            # a thin bar across the top, so the board stays in view (where the mines were, the last move)
            res = getattr(self.game, "result", None) or getattr(self.game, "banner", None) or "GAME OVER"
            g.color = 1; g.box(0, 0, 128, 9); g.color = 0; g.set_font("f4x6")
            if self.t > 0.8 and int(self.t / 2) % 2:
                g.text(2, 7, "SPACE: AGAIN"); g.text(126 - g.width("ESC: MENU"), 7, "ESC: MENU")
            else:
                g.text(2, 7, res)
                if res == getattr(self.game, "result", None): right = "WINS %d" % self.best.get(self.game.name, 0)
                else: right = ("NEW BEST %d" if self.new_best else "SCORE %d") % self.game.score
                g.text(126 - g.width(right), 7, right)
            g.color = 1
            return
        if self.state == "paused":
            g.color = 0; g.box(28, 20, 72, 20); g.color = 1; g.frame(28, 20, 72, 20)
            g.set_font("helvB10"); g.centre(34, "PAUSED")
        elif self.state == "over":                     # a box in the blue part, clear of the yellow strip
            g.color = 0; g.box(10, 0, 108, 48); g.color = 1; g.frame(10, 0, 108, 48)
            res = getattr(self.game, "result", None); why = getattr(self.game, "why", "")
            g.set_font("helvB10"); g.centre(13, res or "GAME OVER")
            g.set_font("f5x7")
            if res: g.centre(24, "WINS %d" % self.best.get(self.game.name, 0))
            else:
                if why: g.set_font("f4x6"); g.centre(21, why); g.set_font("f5x7")
                g.centre(30 if why else 24, "SCORE %d" % self.game.score)
                if self.new_best:
                    if int(self.t * 3) % 2: g.centre(38 if why else 33, "NEW BEST!")
                elif not why:
                    g.centre(33, "BEST %d" % self.best.get(self.game.name, 0))
            if self.t > 0.8:
                g.set_font("f4x6"); g.centre(45, "SPACE AGAIN  ESC MENU")


# the rest of the TidyOS Pro games, Chess and Doodle (games2.py)
from games2 import NEW_GAMES                          # noqa: E402  (it uses Repeat and hud from here)
GAMES.extend(NEW_GAMES)
BY_NAME.update({c.name: c for c in NEW_GAMES})
