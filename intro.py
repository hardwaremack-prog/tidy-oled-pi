# Tidy OLED games: the start screen each game opens with (a little picture of it, how to play, the keys)
import math, time
from games2 import t35, w35, PIECES

HOW = {
    "snake": ("WASD / ARROWS: TURN", "EAT DOTS, MISS WALLS"),
    "blocks": ("A/D MOVE  W TURN", "S FAST  SPACE DROP"),
    "bricks": ("A/D OR MOUSE: PADDLE", "SPACE: LAUNCH BALL"),
    "missile": ("WASD / MOUSE: AIM", "SPACE / CLICK: FIRE"),
    "mines": ("SPACE / CLICK: OPEN", "F / RIGHT CLICK: FLAG"),
    "2048": ("WASD / ARROWS: SLIDE", "MATCH TILES TO 2048"),
    "paradrop": ("A/D OR MOUSE: AIM", "SPACE: FIRE (HOLD)"),
    "drill": ("WASD: DIG AND FLY", "SPACE AT TOP: SHOP"),
    "copter": ("WASD / MOUSE: FLY", "SPACE: DROP THE MAN"),
    "checkers": ("PICK A PIECE, THEN", "WHERE IT GOES"),
    "chess": ("PICK A PIECE, THEN", "A SQUARE. L: LEVEL"),
    "doodle": ("MOUSE OR SPACE+ARROWS", "H: ALL THE KEYS"),
}


# ---- the pictures: 32 x 32, top-left at (x, y)
def i_snake(g, x, y):
    for i in range(14):                                 # a wiggly body, getting thinner
        t = i / 13; bx = x + 4 + t * 20; by = y + 22 + math.sin(t * 6.3) * 5
        g.disc(int(bx), int(by), 3 if i < 10 else 2)
    g.disc(x + 26, y + 15, 4)                           # the head, an eye, a tongue
    g.color = 0; g.px(x + 27, y + 14); g.color = 1
    g.line(x + 30, y + 15, x + 31, y + 13); g.line(x + 30, y + 15, x + 31, y + 17)
    g.disc(x + 7, y + 7, 3); g.line(x + 7, y + 4, x + 9, y + 1)   # an apple


def i_blocks(g, x, y):
    for (c, r) in ((0, 3), (1, 3), (2, 3), (1, 2), (3, 3), (3, 2), (3, 1), (2, 1), (1, 0), (2, 0)):
        bx, by = x + 2 + c * 7, y + 4 + r * 7
        if (c + r) % 2: g.box(bx, by, 6, 6)
        else: g.frame(bx, by, 6, 6); g.px(bx + 2, by + 2)


def i_bricks(g, x, y):
    for r in range(3):
        for c in range(4): g.box(x + 1 + c * 8, y + 2 + r * 4, 7, 3)
    g.disc(x + 20, y + 20, 2); g.line(x + 20, y + 20, x + 12, y + 27)
    g.box(x + 6, y + 29, 14, 2)


def i_missile(g, x, y):
    g.hline(x, y + 31, 32)
    g.box(x + 2, y + 27, 7, 4); g.box(x + 4, y + 25, 2, 2); g.box(x + 22, y + 27, 8, 4); g.box(x + 25, y + 24, 2, 3)
    g.triangle(x + 12, y + 30, x + 19, y + 30, x + 15, y + 24)
    g.line(x + 3, y, x + 11, y + 13); g.box(x + 11, y + 13, 2, 2)
    g.line(x + 30, y + 2, x + 22, y + 11)
    g.circle(x + 21, y + 12, 5)                       # an explosion catching one


def i_mines(g, x, y):
    cx, cy = x + 14, y + 17
    for k in range(8):
        a = k * math.pi / 4; g.line(cx + math.cos(a) * 7, cy + math.sin(a) * 7, cx + math.cos(a) * 11, cy + math.sin(a) * 11)
    g.disc(cx, cy, 7); g.color = 0; g.disc(cx - 3, cy - 3, 1); g.color = 1
    g.vline(x + 27, y + 2, 12); g.box(x + 22, y + 2, 5, 4); g.hline(x + 24, y + 13, 6)   # a flag


def i_2048(g, x, y):
    g.box(x + 1, y + 6, 30, 22)
    g.color = 0; t35(g, x + 1 + (30 - w35("2048")) // 2, y + 15, "2048"); g.color = 1
    g.frame(x + 4, y + 1, 7, 4); g.frame(x + 22, y + 28, 7, 4)


def i_paradrop(g, x, y):
    g.circle(x + 16, y + 12, 11); g.color = 0; g.box(x + 4, y + 13, 25, 12); g.color = 1   # the canopy
    g.hline(x + 5, y + 12, 23)
    for sx in (x + 5, x + 16, x + 27): g.line(sx, y + 12, x + 16, y + 23)
    g.disc(x + 16, y + 24, 2); g.vline(x + 16, y + 26, 4); g.line(x + 16, y + 29, x + 14, y + 31); g.line(x + 16, y + 29, x + 18, y + 31)


def i_drill(g, x, y):
    for a in range(0, 32, 3):
        for b in range(18, 32, 3): g.px(x + a + (b % 2), y + b)
    g.box(x + 8, y + 3, 14, 9); g.color = 0; g.box(x + 10, y + 5, 4, 3); g.color = 1
    g.triangle(x + 10, y + 12, x + 20, y + 12, x + 15, y + 19)
    g.color = 0; g.box(x + 21, y + 21, 9, 9); g.color = 1                # a gem in the dirt
    g.line(x + 25, y + 21, x + 29, y + 25); g.line(x + 29, y + 25, x + 25, y + 29); g.line(x + 25, y + 29, x + 21, y + 25); g.line(x + 21, y + 25, x + 25, y + 21)


def i_copter(g, x, y):
    g.hline(x + 2, y + 3, 26); g.vline(x + 15, y + 4, 3)
    g.box(x + 9, y + 7, 13, 8); g.color = 0; g.box(x + 17, y + 8, 3, 3); g.color = 1
    g.hline(x + 21, y + 10, 9); g.vline(x + 29, y + 8, 4)
    g.hline(x + 9, y + 17, 13); g.px(x + 11, y + 16); g.px(x + 19, y + 16)
    g.vline(x + 15, y + 19, 4); g.px(x + 14, y + 20); g.px(x + 16, y + 20)   # the stuntman
    g.box(x + 6, y + 27, 20, 4)                         # the hay


def i_checkers(g, x, y):
    g.disc(x + 11, y + 22, 8); g.color = 0; g.circle(x + 11, y + 22, 5); g.color = 1
    g.disc(x + 11, y + 15, 8); g.color = 0; g.circle(x + 11, y + 15, 5); g.px(x + 11, y + 15); g.color = 1   # a king
    g.circle(x + 24, y + 9, 6); g.circle(x + 24, y + 9, 3)


def i_chess(g, x, y):
    sh = PIECES["N"]
    for r in range(7):
        for c in range(7):
            if sh[r][c] == "X": g.box(x + 2 + c * 4, y + 2 + r * 4, 4, 4)
    g.color = 0; g.box(x + 10, y + 8, 2, 2); g.color = 1


def i_doodle(g, x, y):
    g.circle(x + 12, y + 18, 10); g.px(x + 8, y + 15); g.px(x + 16, y + 15)
    for k in range(9): a = 0.5 + k * 0.27; g.px(x + 12 + int(math.cos(a) * 6), y + 19 + int(math.sin(a) * 5))
    g.line(x + 30, y + 1, x + 21, y + 10); g.line(x + 31, y + 2, x + 22, y + 11); g.line(x + 29, y + 0, x + 20, y + 9)   # a pencil
    g.px(x + 20, y + 11)


ICONS = {"snake": i_snake, "blocks": i_blocks, "bricks": i_bricks, "missile": i_missile, "mines": i_mines, "2048": i_2048,
         "paradrop": i_paradrop, "drill": i_drill, "copter": i_copter, "checkers": i_checkers, "chess": i_chess,
         "doodle": i_doodle}


def draw_intro(g, game, best, t):
    """The start screen: the picture, the name, the best, how to play; the keys along the yellow strip."""
    icon = ICONS.get(game.name)
    if icon: icon(g, 2, 4)
    g.set_font("helvB10"); title = game.title.replace(" (draw)", "")
    if g.width(title) > 90: g.set_font("helvB08")
    g.text(38, 13, title)
    g.set_font("f4x6")
    if best and not getattr(game, "no_score", False):
        b = ("WINS %d" if game.name in ("chess", "checkers") else "BEST %d") % best; g.text(38, 21, b)
    l1, l2 = HOW.get(game.name, ("", ""))
    g.text(38, 32, l1); g.text(38, 40, l2)
    g.text(1, 55, "F6 MUSIC  F7 NEXT  +/- VOLUME")      # the yellow strip: the keys that work in every game
    g.text(1, 63, "F8 PAUSE  F9 MENU")
    if int(t * 2.5) % 2 or t < 0.4:
        g.box(84, 57, 44, 7); g.color = 0; g.text(86, 63, "SPACE GO"); g.color = 1
