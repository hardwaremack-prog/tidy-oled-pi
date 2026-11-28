# Tidy OLED games: the small helpers the games share (key repeat, the score strip)


class Repeat:
    """Held left / right / down: one move at once, then repeats after a short wait (like a real keyboard)."""
    def __init__(self, first=0.17, every=0.05):
        self.first, self.every, self.t = first, every, {}

    def fire(self, a, held, presses, dt):
        if a in presses:
            self.t[a] = -self.first; return 1
        if a not in held:
            self.t.pop(a, None); return 0
        self.t[a] = self.t.get(a, -self.first) + dt
        n = 0
        while self.t[a] >= self.every:
            self.t[a] -= self.every; n += 1
        return n


def hud(g, left, right):                              # the yellow strip: score on the left, best on the right
    g.set_font("f6x10"); g.text(0, 62, left)
    g.text(128 - g.width(right), 62, right)
