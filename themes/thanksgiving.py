"""Thanksgiving - a harvest farm.

A fresh build (none of the old garland/pie/turkey art): the face goes warm
brown and honey-gold at night, wheat-cream by day, and a farm stands behind
the gauge - a red gambrel barn on the left (board-and-batten, X doors, loft
window, a cupola with a rooster weathervane), rolling fields with furrows, a
split-rail fence, corn shocks, and a green tractor on the right. At night a
huge harvest moon rises beside the clock and the barn's windows glow.

Animations (Decor):
  weathervane  every few minutes a gust catches it: it spins a turn or two,
               wobbles, and settles on a new heading
  turkey       now and then struts in along the fence, stops to peck, and
               heads back out
  geese        a V of geese flies across the moon (and the sky by day)
  tractor      the tractor puffs to life and pulls its loaded hay wagon off
               across the field, then comes back round and parks again
  leaves       a gust sends autumn leaves tumbling across the whole screen
  crows        two crows land on the fence posts, look about and caw, and
               flap off again
  owl          (night) an owl rises up in the lit hay-loft window, blinks,
               looks around, and sinks back down

Shows from two weeks before Thanksgiving through Thanksgiving Day (Black Friday the
Christmas theme takes over - that's when the tree goes up).
"""

import datetime
import math
import random
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from radio import state as _state
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from themes.base import _theme_forced

S = SCALE
_rng = random.Random()      # the vane's and geese's own dice, so they don't shift anyone else's
THANKSGIVING_MODE = "auto"   # "auto" (2 weeks before Thanksgiving - Thanksgiving Day) | "on" | "off"

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
VANE_EVERY = (90, 180)            # the weathervane spin
TURKEY_EVERY = (120, 240)         # the turkey
GEESE_EVERY = (150, 300)          # the geese
TRACTOR_EVERY = (120, 240)        # the tractor takes the hay wagon round the farm
LEAVES_EVERY = (60, 120)          # a gust of autumn leaves
CROWS_EVERY = (70, 140)           # crows on the fence
OWL_EVERY = (60, 130)             # the owl in the hay loft (at night)
DAYS_BEFORE = 14

LOOK = {
    "night": dict(bg=(20, 11, 8), glow=(66, 34, 16), text=(250, 190, 100), dim=(206, 150, 96)),
    "day": dict(bg=(238, 226, 200), glow=(250, 242, 222), text=(74, 36, 22), dim=(128, 88, 60), logo=(170, 62, 30)),
}
_COLORS = {
    True: dict(hill_back=(46, 25, 16), hill_front=(30, 17, 12), shock=(76, 54, 26), tie=(40, 24, 14),
               fence=(44, 28, 20), furrow=(40, 22, 15), moon=(250, 200, 110)),
    False: dict(hill_back=(222, 186, 120), hill_front=(204, 156, 90), shock=(224, 180, 94), tie=(140, 92, 50),
                fence=(146, 104, 72), furrow=(190, 142, 80), moon=None),
}
MOON = (414, 124, 40)                 # centre x, y, radius (screen px) - the geese fly across it
BARN_CX, BARN_BASE = 64, 262
VANE_X, VANE_Y = BARN_CX, BARN_BASE - 112 - 26   # the arrow's pivot on the rod (screen px)


def thanksgiving_day(year):
    """The fourth Thursday of November."""
    first = datetime.date(year, 11, 1)
    return first + datetime.timedelta(days=(3 - first.weekday()) % 7 + 21)


def thanksgiving_active():
    forced = _theme_forced("thanksgiving")
    if forced is not None:
        return forced
    if THANKSGIVING_MODE == "on":
        return True
    if THANKSGIVING_MODE == "off":
        return False
    today = datetime.datetime.now().date()
    start = thanksgiving_day(today.year) - datetime.timedelta(days=DAYS_BEFORE)
    return start <= today <= thanksgiving_day(today.year)          # Black Friday it's Christmas (the tree goes up)


# ---------------------------------------------------------------------------
# The scene (2x layer behind the gauge, built once per look)
# ---------------------------------------------------------------------------
_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


def R(d, x0, y0, x1, y1, col):
    d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], fill=col)


def P(d, pts, col):
    d.polygon([(x * S, y * S) for x, y in pts], fill=col)


def L(d, pts, col, w):
    d.line([(x * S, y * S) for x, y in pts], fill=col, width=max(1, int(w * S)), joint="curve")


def glow_tile(lay, cx, cy, r, colour, strength=90):
    half = int(r * 2.2)
    g = Image.new("L", (half * 2, half * 2), 0)
    ImageDraw.Draw(g).ellipse([half - r, half - r, half + r, half + r], fill=strength)
    g = g.filter(ImageFilter.GaussianBlur(r * 0.45))
    tile = Image.new("RGBA", g.size, colour + (0,))
    tile.putalpha(g)
    x0, y0 = int(cx - half), int(cy - half)
    sx, sy = max(0, -x0), max(0, -y0)
    lay.alpha_composite(tile.crop((sx, sy, tile.width, tile.height)), (max(0, x0), max(0, y0)))


def hill(xf, base, amp, phase, dip=0.0):
    return base - amp * math.sin(xf * math.pi * 1.6 + phase) - dip * math.exp(-((xf - 0.5) * 3.2) ** 2)


def _build_scene(night):
    c = _COLORS[night]
    lay = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    if night:
        mx, my, mr = 414, 124, 40
        glow_tile(lay, mx * S, my * S, mr * 1.9 * S, c["moon"], strength=80)
        d = ImageDraw.Draw(lay)
        d.ellipse([(mx - mr) * S, (my - mr) * S, (mx + mr) * S, (my + mr) * S], fill=c["moon"] + (255,))
        cr = tuple(int(v * 0.93) for v in c["moon"]) + (255,)
        for dx, dy, r in ((-12, -10, 8), (10, 8, 6), (-4, 16, 5), (16, -14, 4)):
            d.ellipse([(mx + dx - r) * S, (my + dy - r) * S, (mx + dx + r) * S, (my + dy + r) * S], fill=cr)
    d = ImageDraw.Draw(lay)
    # back hills, then the near field (low through the middle)
    xs = [i / 80 for i in range(81)]
    back = [(xf * WIDTH, hill(xf, 226, 10, 0.4, dip=14)) for xf in xs]
    P(d, back + [(WIDTH, HEIGHT), (0, HEIGHT)], c["hill_back"] + (255,))
    front = [(xf * WIDTH, hill(xf, 262, 7, 2.1, dip=10) - 14 * abs(xf - 0.5) * 2) for xf in xs]
    P(d, front + [(WIDTH, HEIGHT), (0, HEIGHT)], c["hill_front"] + (255,))
    # furrows curving across the near field
    for k in range(5):
        pts = [(xf * WIDTH, hill(xf, 262, 7, 2.1, dip=10) - 14 * abs(xf - 0.5) * 2 + 8 + k * 11 + 6 * xf) for xf in xs]
        L(d, pts, c["furrow"] + (255,), 1.2)
    lay = _barn(lay, night, 64, 262)
    d = ImageDraw.Draw(lay)
    # split-rail fence on the right
    fc = c["fence"] + (255,)
    posts = list(range(300, 486, 26))
    for i, x in enumerate(posts):
        g = hill(x / WIDTH, 262, 7, 2.1, dip=10) - 14 * abs(x / WIDTH - 0.5) * 2 + 4
        R(d, x - 1.8, g - 20, x + 1.8, g, fc)
        if i + 1 < len(posts):
            x2 = posts[i + 1]
            g2 = hill(x2 / WIDTH, 262, 7, 2.1, dip=10) - 14 * abs(x2 / WIDTH - 0.5) * 2 + 4
            L(d, [(x, g - 16), (x2, g2 - 13)], fc, 2.2)
            L(d, [(x, g - 8), (x2, g2 - 6)], fc, 2.2)
    # corn shocks in the field behind the fence
    for x, h in ((344, 50), (380, 42), (452, 56)):
        g = hill(x / WIDTH, 226, 10, 0.4, dip=14) + 16
        P(d, [(x - 15, g), (x - 3, g - h), (x + 3, g - h), (x + 15, g)], c["shock"] + (255,))
        P(d, [(x - 2, g - h), (x, g - h - 6), (x + 2, g - h)], c["shock"] + (255,))
        L(d, [(x - 6, g - h * 0.55), (x + 6, g - h * 0.55)], c["tie"] + (255,), 1.6)
        for k in (-7, -2, 3, 8):
            L(d, [(x + k * 0.5, g - h * 0.5), (x + k, g)], c["tie"] + (255,), 0.6)
    # (the tractor and its hay wagon are drawn live - see TractorRun - so they can drive)
    return lay


def _sprite_paste(lay, im, x0, y0):
    """Paste a 4x-drawn sprite (local units = screen px) at screen (x0, y0)."""
    w, h = im.width // 4, im.height // 4
    im2 = im.resize((w * S, h * S), Image.LANCZOS)
    lay.alpha_composite(im2, (int(x0 * S), int(y0 * S)))


def _barn(lay, night, cx, base):
    """A classic red gambrel barn, gable end on: board-and-batten walls, white
    trim, X doors on a slider track, the hay loft window under a hay hood, two
    side windows, and a cupola on the ridge carrying the weathervane's rod
    (the vane itself is drawn by WeatherVane so it can turn)."""
    s = 4
    X0, Y0 = cx - 62, base - 148          # sprite origin, screen px
    W, H = 124, 150
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if night:
        RED, BOARD, ROOF, TRIM = (74, 22, 17), (58, 16, 12), (30, 16, 13), (122, 92, 70)
        WIN, VANE, OUT = (255, 190, 96), (20, 12, 10), (18, 9, 7)
    else:
        RED, BOARD, ROOF, TRIM = (180, 52, 40), (150, 40, 32), (86, 50, 40), (248, 240, 222)
        WIN, VANE, OUT = (206, 222, 226), (48, 36, 30), (60, 26, 20)

    def lx(x):
        return (x - X0) * s

    def ly(y):
        return (y - Y0) * s

    def poly(pts, fill, outline=None, w=0.8):
        d.polygon([(lx(x), ly(y)) for x, y in pts], fill=fill + (255,),
                  outline=(outline + (255,)) if outline else None, width=int(w * s) if outline else 1)

    def rect(x0, y0, x1, y1, fill):
        d.rectangle([lx(x0), ly(y0), lx(x1), ly(y1)], fill=fill + (255,))

    def line(pts, fill, w):
        d.line([(lx(x), ly(y)) for x, y in pts], fill=fill + (255,), width=max(1, int(w * s)))

    bx0, bx1, wall = cx - 50, cx + 50, base - 66
    knee, peak = base - 92, base - 112
    roof = [(bx0 - 5, wall + 2), (bx0 + 8, knee), (cx, peak), (bx1 - 8, knee), (bx1 + 5, wall + 2)]
    gable = [(bx0, wall + 1), (bx0 + 11, knee + 3), (cx, peak + 5), (bx1 - 11, knee + 3), (bx1, wall + 1), (bx1, base), (bx0, base)]
    # cupola + weathervane behind the roof line
    rect(cx - 6, peak - 12, cx + 6, peak + 2, RED)
    for x in (cx - 3.5, cx, cx + 3.5):
        line([(x, peak - 9), (x, peak - 3)], TRIM, 0.8)
    poly([(cx - 8.5, peak - 11), (cx, peak - 19), (cx + 8.5, peak - 11)], ROOF, OUT, 0.6)
    line([(cx, peak - 19), (cx, peak - 31)], VANE, 0.8)
    # roof edge (dark), white trim inside it, then the red gable wall
    poly(roof, ROOF, OUT, 0.8)
    poly([(bx0 - 1.2, wall + 2), (bx0 + 10.4, knee + 2.2), (cx, peak + 3.6), (bx1 - 10.4, knee + 2.2), (bx1 + 1.2, wall + 2)], TRIM)
    gable = [(bx0, wall + 2), (bx0 + 12.2, knee + 4), (cx, peak + 6), (bx1 - 12.2, knee + 4), (bx1, wall + 2), (bx1, base), (bx0, base)]
    poly(gable, RED)
    # board and batten, kept inside the wall
    boards = Image.new("RGBA", im.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(boards)
    for x in range(int(bx0) + 3, int(bx1), 4):
        bd.line([(lx(x), ly(peak)), (lx(x), ly(base))], fill=BOARD + (255,), width=max(1, int(0.55 * s)))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).polygon([(lx(x), ly(y)) for x, y in gable], fill=255)
    boards.putalpha(Image.fromarray(np.minimum(np.asarray(boards.split()[3]), np.asarray(mask)).astype(np.uint8), mode="L"))
    im.alpha_composite(boards)
    d = ImageDraw.Draw(im)
    line([(bx0, wall + 3), (bx0, base)], TRIM, 2.2)                             # corner boards
    line([(bx1, wall + 3), (bx1, base)], TRIM, 2.2)
    # hay hood at the peak, loft window under it
    poly([(cx - 9, peak + 12), (cx, peak + 5), (cx + 9, peak + 12)], ROOF, OUT, 0.6)
    line([(cx, peak + 12), (cx, peak + 16)], VANE, 0.9)                          # hay hook
    rect(cx - 10, peak + 18, cx + 10, peak + 40, TRIM)
    rect(cx - 8, peak + 20, cx + 8, peak + 38, WIN)
    line([(cx, peak + 20), (cx, peak + 38)], TRIM, 1.0)
    line([(cx - 8, peak + 29), (cx + 8, peak + 29)], TRIM, 1.0)
    # side windows
    for wx in (bx0 + 13, bx1 - 13):
        rect(wx - 6, wall + 14, wx + 6, wall + 26, TRIM)
        rect(wx - 4.8, wall + 15.2, wx + 4.8, wall + 24.8, WIN)
        line([(wx, wall + 15), (wx, wall + 25)], TRIM, 0.8)
        line([(wx - 5, wall + 20), (wx + 5, wall + 20)], TRIM, 0.8)
    # big X doors on a slider track
    line([(cx - 30, wall + 16), (cx + 30, wall + 16)], OUT, 1.4)
    dx0, dx1, dy0 = cx - 22, cx + 22, wall + 18
    rect(dx0, dy0, dx1, base, TRIM)
    for x0, x1 in ((dx0 + 2.2, cx - 1.1), (cx + 1.1, dx1 - 2.2)):
        rect(x0, dy0 + 2.2, x1, base, RED)
        for x in range(int(x0) + 3, int(x1), 4):
            line([(x, dy0 + 2.2), (x, base)], BOARD, 0.5)
        line([(x0, dy0 + 2.2), (x1, base)], TRIM, 1.8)
        line([(x1, dy0 + 2.2), (x0, base)], TRIM, 1.8)
        line([(x0, (dy0 + base) / 2), (x1, (dy0 + base) / 2)], TRIM, 1.4)
    if night:
        g = Image.new("L", im.size, 0)
        gd = ImageDraw.Draw(g)
        for (x0, y0, x1, y1) in ((cx - 8, peak + 20, cx + 8, peak + 38), (bx0 + 8, wall + 15, bx0 + 18, wall + 25),
                                 (bx1 - 18, wall + 15, bx1 - 8, wall + 25)):
            gd.rectangle([lx(x0) - 6 * s, ly(y0) - 6 * s, lx(x1) + 6 * s, ly(y1) + 6 * s], fill=120)
        g = g.filter(ImageFilter.GaussianBlur(7 * s))
        glow = Image.new("RGBA", im.size, (255, 170, 80, 0))
        glow.putalpha(g)
        im = Image.alpha_composite(glow, im)
    _sprite_paste(lay, im, X0, Y0)
    return lay


def _tractor(lay, night, cx, ground):
    """(Paste the tractor into a scene layer - kept for reference; the farm
    scene no longer has it: it's drawn live so it can drive. See TractorRun.)"""
    _sprite_paste(lay, _tractor_im(night), cx - 50, ground - 66 + 1)
    return lay


def _tractor_im(night):
    """A classic mid-century farm tractor, side view facing left: big lugged
    rear tire under a fender, small ribbed front tire, long hood over the
    engine block, radiator grille and headlight, air and exhaust stacks, the
    steering wheel, pan seat and drawbar. Green with yellow wheels - no
    maker's name or logo on it."""
    s = 4
    W, H = 100, 66
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if night:
        GREEN, GREEN_D, YEL, TIRE, TREAD, STEEL, OUT = (40, 70, 36), (26, 46, 24), (122, 102, 34), (14, 12, 12), (30, 28, 26), (44, 42, 40), (6, 6, 6)
        LAMP = (255, 214, 140)
    else:
        GREEN, GREEN_D, YEL, TIRE, TREAD, STEEL, OUT = (48, 124, 52), (32, 92, 38), (240, 198, 40), (36, 34, 32), (62, 58, 54), (92, 90, 88), (16, 16, 14)
        LAMP = (236, 232, 214)
    GY = 65                                    # ground line, local units

    def P(pts, fill, ow=0.9):
        d.polygon([(x * s, y * s) for x, y in pts], fill=fill + (255,), outline=OUT + (255,), width=max(1, int(ow * s)))

    def RR(x0, y0, x1, y1, fill, r=0.0, ow=0.9):
        d.rounded_rectangle([x0 * s, y0 * s, x1 * s, y1 * s], radius=int(r * s), fill=fill + (255,),
                            outline=OUT + (255,), width=max(1, int(ow * s)))

    def C(x, y, r, fill, ow=0.9):
        d.ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s], fill=fill + (255,),
                  outline=OUT + (255,), width=max(1, int(ow * s)))

    def Ln(pts, fill, w):
        d.line([(x * s, y * s) for x, y in pts], fill=fill + (255,), width=max(1, int(w * s)), joint="curve")

    rw = (74, GY - 19, 19)                       # rear wheel centre + tire radius
    fw = (17, GY - 11, 11)                       # front wheel
    # stacks behind the hood
    RR(27, 8, 30.5, 26, STEEL, 0.8)                            # exhaust
    RR(26, 6, 31.5, 9, STEEL, 0.6)                             # exhaust cap
    RR(19.5, 13, 22.5, 26, GREEN_D, 0.6)                       # air intake
    RR(18.5, 11.5, 23.5, 14, GREEN_D, 0.6)
    # steering column + wheel
    Ln([(60, 30), (52, 17)], OUT, 1.6)
    d.ellipse([46 * s, 13.5 * s, 59 * s, 18.5 * s], outline=OUT + (255,), width=int(1.6 * s))
    # chassis rail + drawbar + footstep
    RR(12, 45, 70, 49, STEEL, 0.6)
    RR(86, 50, 99, 53, STEEL, 0.4)
    C(96, 51.5, 1.2, OUT, 0.3)
    RR(56, 47, 66, 49.5, STEEL, 0.3)
    # engine block under the hood
    RR(24, 33, 52, 46, STEEL, 1.5)
    for bx in (29, 35, 41, 47):
        C(bx, 39.5, 1.3, (70, 68, 66) if not night else (30, 30, 30), 0.3)
    # rear tire: lugs first, then the tire, rim, bolts, hub
    x, y, r = rw
    for k in range(20):
        a = k / 20 * 2 * math.pi
        side = 1 if k % 2 else -1
        pts = []
        for da, rr in ((-0.07, r - 1), (0.07, r - 1), (0.05 + 0.03 * side, r + 2.2), (-0.05 + 0.03 * side, r + 2.2)):
            pts.append((x + rr * math.cos(a + da), y + rr * math.sin(a + da)))
        P(pts, TIRE, 0.4)
    C(x, y, r, TIRE)
    d.ellipse([(x - r + 3) * s, (y - r + 3) * s, (x + r - 3) * s, (y + r - 3) * s], outline=TREAD + (255,), width=int(0.8 * s))
    C(x, y, 11, YEL)
    C(x, y, 8.4, YEL, 0.5)
    for k in range(8):
        a = k / 8 * 2 * math.pi
        C(x + 6.4 * math.cos(a), y + 6.4 * math.sin(a), 0.9, STEEL, 0.3)
    C(x, y, 3.6, STEEL, 0.6)
    C(x, y, 1.4, OUT, 0.2)
    # fender over the rear wheel, with the platform running to it
    fr = r + 4
    arc = [(x + fr * math.cos(math.radians(a)), y + fr * math.sin(math.radians(a))) for a in range(188, 353, 6)]
    inner = [(x + (fr - 3.6) * math.cos(math.radians(a)), y + (fr - 3.6) * math.sin(math.radians(a))) for a in range(352, 187, -6)]
    P(arc + inner, GREEN, 0.8)
    # fuel tank / cowl behind the hood, dash
    RR(49, 19, 64, 33, GREEN, 2.0)
    # hood with a yellow pinstripe, side panel line and louvers
    RR(8, 20, 55, 34, GREEN, 3.0)
    Ln([(10, 30.2), (53, 30.2)], YEL, 1.0)
    Ln([(10, 24), (53, 24)], GREEN_D, 0.5)
    for lxp in (36, 39.5, 43):
        Ln([(lxp, 25.5), (lxp - 2, 29)], OUT, 0.6)
    # radiator grille at the front
    RR(3, 18, 11, 47, GREEN, 1.5)
    RR(4.8, 20.5, 9.2, 44.5, GREEN_D, 0.8)
    for gy in range(22, 44, 2):
        Ln([(5.2, gy), (8.8, gy)], OUT, 0.35)
    # headlight on the side of the grille housing
    RR(10, 16, 13, 20, STEEL, 0.4)
    C(9.5, 16, 3.3, STEEL, 0.6)
    C(8.6, 16, 2.2, LAMP, 0.4)
    # pan seat on its spring
    Ln([(72, 25), (70, 33)], OUT, 1.4)
    Ln([(70.5, 27), (72.5, 28), (70.5, 29), (72.5, 30), (70.5, 31)], STEEL, 0.6)
    RR(64, 20.5, 79, 25.5, (34, 32, 30) if not night else (18, 16, 16), 2.4, 0.7)
    RR(77, 14, 80.5, 24, (34, 32, 30) if not night else (18, 16, 16), 1.4, 0.6)
    # front tire: ribbed
    x, y, r = fw
    C(x, y, r, TIRE)
    for rr_ in (r - 2.2, r - 3.6):
        d.ellipse([(x - rr_) * s, (y - rr_) * s, (x + rr_) * s, (y + rr_) * s], outline=TREAD + (255,), width=int(0.6 * s))
    C(x, y, 5.8, YEL)
    C(x, y, 2.2, STEEL, 0.5)
    RR(15, 44, 19.5, 51, STEEL, 0.5)                            # front axle bracket
    if night:
        g = Image.new("L", im.size, 0)
        ImageDraw.Draw(g).ellipse([2 * s, 10 * s, 16 * s, 22 * s], fill=150)
        g = g.filter(ImageFilter.GaussianBlur(4 * s))
        glow = Image.new("RGBA", im.size, (255, 200, 120, 0))
        glow.putalpha(g)
        im = Image.alpha_composite(im, glow)
    return im




# ---------------------------------------------------------------------------
# Weathervane: sits still on its heading; every few minutes a gust spins it
# a turn or two, then it wobbles and settles on a new heading. Drawn from the
# front, so turning is a horizontal squash (and a flip past side-on).
# ---------------------------------------------------------------------------
VANE_STEPS = 72
_vane_cache = {}
_VANE_SHAPES = [   # (dx from the rod, dy from the arrow line), screen px
    [(-7.5, 0), (-5, -1.8), (-5, 1.8)],                                           # arrowhead
    [(-5.5, -0.45), (5.5, -0.45), (5.5, 0.45), (-5.5, 0.45)],                     # shaft
    [(4, -1.6), (7, -1.6), (6, 0), (7, 1.6), (4, 1.6)],                           # tail
    [(-4.5, -6), (-1, -8), (1.5, -12.5), (3.4, -11), (2.4, -8.5), (5.5, -11.5),   # the rooster
     (5, -6.5), (1, -5), (-3.5, -5)],
]


def _vane_sprite(step, night):
    key = (step, night)
    if key in _vane_cache:
        return _vane_cache[key]
    s = 4
    W, H = 20, 18                                      # sprite covers dx -10..10, dy -14..4
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = math.cos(step / VANE_STEPS * 2 * math.pi)
    if abs(c) < 0.1:
        c = 0.1 if c >= 0 else -0.1                    # side-on: a sliver, never gone
    col = (104, 82, 64, 255) if night else (48, 36, 30, 255)   # moonlit metal at night
    for shape in _VANE_SHAPES:
        d.polygon([((10 + dx * c) * s, (14 + dy) * s) for dx, dy in shape], fill=col)
    d.line([(10 * s, 3 * s), (10 * s, 18 * s)], fill=col, width=int(0.8 * s))    # the rod through it
    spr = im.resize((W, H), Image.LANCZOS)
    _vane_cache[key] = spr
    return spr


class WeatherVane:
    SETTLE_HEADINGS = (0.0, 0.45, -0.45, math.pi, math.pi - 0.45, math.pi + 0.45)

    def __init__(self):
        self.theta = 0.3
        self.omega = 0.0
        self.target = 0.3
        self.phase = "still"            # still | spinning | settling
        self.next_at = time.time() + _rng.uniform(*VANE_EVERY)

    def active(self):
        return self.phase != "still"

    def step(self, now, dt):
        dt = min(dt, 0.1)
        if self.phase == "still":
            if now >= self.next_at:
                self.phase = "spinning"
                self.omega = _rng.choice((-1, 1)) * _rng.uniform(9.0, 15.0)
                self.target = _rng.choice(self.SETTLE_HEADINGS)
            return
        if self.phase == "spinning":
            self.omega *= math.exp(-1.1 * dt)          # the gust dies away
            self.theta += self.omega * dt
            if abs(self.omega) < 2.5:
                self.phase = "settling"
                # the nearest turn of the new heading
                k = round((self.theta - self.target) / (2 * math.pi))
                self.target += k * 2 * math.pi
            return
        # settling: the wind lines it up - a springy, wobbly stop
        acc = -9.0 * (self.theta - self.target) - 2.4 * self.omega
        self.omega += acc * dt
        self.theta += self.omega * dt
        if abs(self.omega) < 0.04 and abs(self.theta - self.target) < 0.01:
            self.theta = self.target % (2 * math.pi)
            self.omega = 0.0
            self.phase = "still"
            self.next_at = now + _rng.uniform(*VANE_EVERY)

    def draw(self, frame, night_mode):
        step = int(round(self.theta / (2 * math.pi) * VANE_STEPS)) % VANE_STEPS
        spr = _vane_sprite(step, bool(night_mode))
        frame.paste(spr, (VANE_X - 10, VANE_Y - 14), spr)


# ---------------------------------------------------------------------------
# Turkey: struts in from the right along the fence, stops to peck a couple of
# times, and heads back out. Flat style: banded fanned tail, blue-grey head,
# red wattle.
# ---------------------------------------------------------------------------
_turkey_cache = {}
TURKEY_W, TURKEY_H = 46, 44
TURKEY_FEET = 41                   # feet line inside the sprite


def _turkey_sprite(pose, leg, facing_left, night):
    """pose: 'walk' or 'peck'; leg: 0..3 walk phase."""
    key = (pose, leg, facing_left, night)
    if key in _turkey_cache:
        return _turkey_cache[key]
    s = 4
    im = Image.new("RGBA", (TURKEY_W * s, TURKEY_H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    OUT = (22, 14, 10)
    bands = [(96, 50, 28), (170, 86, 40), (226, 196, 150), (120, 64, 34), (200, 110, 50)]
    cx, cy = 29, 22
    for i, col in enumerate(bands):                     # fanned tail, outer bands first
        r = 20 - i * 3.4
        d.pieslice([(cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s], 190, 350, fill=col + (255,),
                   outline=OUT + (255,), width=max(1, int(0.8 * s)))
    for k in range(9):                                  # feather lines
        a = math.radians(196 + k * 18.5)
        d.line([(cx * s, cy * s), ((cx + 19 * math.cos(a)) * s, (cy + 19 * math.sin(a)) * s)],
               fill=OUT + (255,), width=max(1, int(0.5 * s)))
    # legs (behind the body): alternate as it walks
    swing = (0.0, 2.2, 0.0, -2.2)[leg] if pose == "walk" else 0.0
    LEG = (214, 140, 52, 255)
    for lx, sw in ((cx - 4, swing), (cx + 1, -swing)):
        fx = lx + sw
        d.line([(lx * s, (cy + 10) * s), (fx * s, (cy + 19) * s)], fill=LEG, width=int(1.4 * s))
        d.line([((fx - 2.5) * s, (cy + 19) * s), ((fx + 1.5) * s, (cy + 19) * s)], fill=LEG, width=int(1.2 * s))
    bob = (0.0, -0.8, 0.0, -0.8)[leg] if pose == "walk" else 0.6
    d.ellipse([(cx - 11) * s, (cy - 7 + bob) * s, (cx + 8) * s, (cy + 12 + bob) * s], fill=(74, 42, 24, 255),
              outline=OUT + (255,), width=int(1 * s))                          # body
    d.polygon([((cx - 3) * s, (cy + 1 + bob) * s), ((cx + 5) * s, (cy + 3 + bob) * s),
               ((cx + 1) * s, (cy + 10 + bob) * s)], fill=(120, 66, 34, 255))  # wing
    if pose == "peck":
        hx, hy = cx - 17, cy + 4                       # head down at the ground
    else:
        hx, hy = cx - 12.5 - (0.8 if leg in (1, 3) else 0.0), cy - 13.5 + bob
    d.line([((cx - 8) * s, (cy - 2 + bob) * s), ((hx + 0.5) * s, (hy + 1.5) * s)], fill=OUT + (255,), width=int(4.2 * s))
    d.line([((cx - 8) * s, (cy - 2 + bob) * s), ((hx + 0.5) * s, (hy + 1.5) * s)], fill=(148, 150, 170, 255), width=int(2.6 * s))
    d.ellipse([(hx - 3.5) * s, (hy - 3.5) * s, (hx + 3.5) * s, (hy + 3.5) * s], fill=(160, 164, 186, 255),
              outline=OUT + (255,), width=int(0.9 * s))                         # head
    d.polygon([((hx - 3.5) * s, (hy - 0.5) * s), ((hx - 7) * s, (hy + 0.5) * s), ((hx - 3.5) * s, (hy + 1.5) * s)],
              fill=(236, 190, 60, 255))                                         # beak
    d.ellipse([(hx - 4) * s, (hy + 1) * s, (hx - 1) * s, (hy + 6.5) * s], fill=(200, 40, 34, 255))    # wattle
    d.ellipse([(hx - 1.1) * s, (hy - 2.1) * s, (hx + 0.3) * s, (hy - 0.7) * s], fill=(10, 10, 10, 255))  # eye
    spr = im.resize((TURKEY_W, TURKEY_H), Image.LANCZOS)
    if not facing_left:
        spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
    if night:
        r, g, b, a = spr.split()
        dim = lambda v: int(v * 0.62)
        spr = Image.merge("RGBA", (r.point(dim), g.point(dim), b.point(dim), a))
    _turkey_cache[key] = spr
    return spr


def _field_y(x):
    """The near field's ground line, screen px (same curve as the scene)."""
    xf = x / WIDTH
    return hill(xf, 262, 7, 2.1, dip=10) - 14 * abs(xf - 0.5) * 2


class TurkeyWalk:
    SPEED = 13.0             # px/s - a strut, not a run
    START_X = WIDTH + 26
    STOP_X = 300

    def __init__(self):
        self.x = None
        self.phase = None        # in | peck | out
        self.t0 = 0.0
        self.walked = 0.0
        self.next_at = time.time() + random.uniform(*TURKEY_EVERY)

    def active(self):
        return self.x is not None

    def maybe_start(self, now, other_active=False):
        if self.x is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            self.x, self.phase, self.t0, self.walked = float(self.START_X), "in", now, 0.0

    def step(self, now, dt):
        if self.x is None:
            return
        dt = min(dt, 0.1)
        if self.phase == "in":
            self.x -= self.SPEED * dt
            self.walked += self.SPEED * dt
            if self.x <= self.STOP_X:
                self.phase, self.t0 = "peck", now
        elif self.phase == "peck":
            if now - self.t0 > 3.6:
                self.phase = "out"
        else:
            self.x += self.SPEED * dt
            self.walked += self.SPEED * dt
            if self.x > self.START_X:
                self.x = None
                self.next_at = now + random.uniform(*TURKEY_EVERY)

    def draw(self, frame, night_mode, now):
        if self.x is None:
            return
        if self.phase == "peck":
            k = (now - self.t0) % 1.2
            pose, leg = ("peck" if 0.25 < k < 0.6 else "walk"), 0
        else:
            pose, leg = "walk", int(self.walked / 3.2) % 4
        spr = _turkey_sprite(pose, leg, self.phase != "out", bool(night_mode))
        feet = _field_y(self.x) + 22
        frame.paste(spr, (int(round(self.x - TURKEY_W / 2)), int(round(feet - TURKEY_FEET))), spr)


# ---------------------------------------------------------------------------
# Geese: a V of seven flies up and across the moon (the same path by day).
# ---------------------------------------------------------------------------
_goose_cache = {}
GEESE_PATH = ((505, 205), (318, -25))       # start, end (screen px) - across the upper moon
GEESE_SECONDS = 16.0


def _goose_sprite(flap, night):
    key = (flap, night)
    if key in _goose_cache:
        return _goose_cache[key]
    s = 4
    W, H = 16, 16
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = (14, 8, 6, 255) if night else (70, 56, 48, 255)
    # drawn flying left, then turned to the flight heading
    d.ellipse([4 * s, 7 * s, 12 * s, 9.6 * s], fill=col)                         # body
    d.line([(4.5 * s, 8 * s), (1.6 * s, 7.2 * s)], fill=col, width=int(1.1 * s))  # neck
    d.ellipse([0.4 * s, 6.4 * s, 2.4 * s, 8.2 * s], fill=col)                    # head
    d.polygon([(11.5 * s, 8 * s), (14 * s, 7 * s), (14 * s, 9.4 * s)], fill=col)  # tail
    if flap == 0:
        d.polygon([(6 * s, 8 * s), (9 * s, 8 * s), (10.5 * s, 2 * s), (8.5 * s, 2.4 * s)], fill=col)    # wings up
    else:
        d.polygon([(6 * s, 8.4 * s), (9 * s, 8.4 * s), (10 * s, 13.6 * s), (8 * s, 13 * s)], fill=col)  # wings down
    (x0, y0), (x1, y1) = GEESE_PATH
    heading = math.degrees(math.atan2(-(y1 - y0), x1 - x0))    # screen up = +
    im = im.rotate(heading - 180, resample=Image.BICUBIC, expand=True)
    spr = im.resize((im.width // s, im.height // s), Image.LANCZOS)
    _goose_cache[key] = spr
    return spr


class GeeseV:
    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*GEESE_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            self.t0 = now

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        p = (now - self.t0) / GEESE_SECONDS
        if p > 1.25:
            self.t0 = None
            self.next_at = now + _rng.uniform(*GEESE_EVERY)
            return
        (x0, y0), (x1, y1) = GEESE_PATH
        L = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / L, (y1 - y0) / L          # flight direction
        px, py = -uy, ux                                # sideways
        lead = (x0 + (x1 - x0) * p, y0 + (y1 - y0) * p)
        for i in range(7):
            rank = (i + 1) // 2
            side = 0 if i == 0 else (1 if i % 2 else -1)
            gx = lead[0] - ux * rank * 12 + px * side * rank * 6.5
            gy = lead[1] - uy * rank * 12 + py * side * rank * 6.5
            flap = int((now * 3.2 + i * 0.37) * 2) % 2
            spr = _goose_sprite(flap, bool(night_mode))
            frame.paste(spr, (int(gx - spr.width / 2), int(gy - spr.height / 2)), spr)


# ======================================================================
# How the radio uses this theme (the same hooks as every theme file - see
# themes/__init__.py).
# ---------------------------------------------------------------------------
# The tractor and its hay wagon. Parked, the wagon's hitched on behind, just
# off the right edge. Now and then the tractor puffs to life, pulls the loaded
# wagon off across the field to the left, and a little later comes back round
# from the right and parks again. Clock face only.
# ---------------------------------------------------------------------------
TRACTOR_PARK_X = 374                 # sprite left edge when parked (tractor centre 424)
RIG_W, RIG_H = 186, 66
_rig_cache = {}


def _rig(night):
    """Tractor (facing left) + loaded hay wagon hitched behind it, one sprite."""
    if night in _rig_cache:
        return _rig_cache[night]
    s = 4
    im = Image.new("RGBA", (RIG_W * s, RIG_H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if night:
        WOOD, WOOD_D, HAY, TWINE, TIRE, YEL, OUT = (66, 46, 30), (44, 30, 20), (104, 86, 46), (60, 46, 24), (14, 12, 12), (122, 102, 34), (6, 6, 6)
    else:
        WOOD, WOOD_D, HAY, TWINE, TIRE, YEL, OUT = (156, 108, 66), (118, 80, 46), (232, 196, 110), (168, 128, 60), (36, 34, 32), (240, 198, 40), (16, 16, 14)

    def R(x0, y0, x1, y1, col, w=0.7):
        d.rectangle([x0 * s, y0 * s, x1 * s, y1 * s], fill=col + (255,), outline=OUT + (255,), width=int(w * s))

    def C(cx, cy, r, col, w=0.7):
        d.ellipse([(cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s], fill=col + (255,), outline=OUT + (255,), width=int(w * s))

    d.line([(96 * s, 51.5 * s), (110 * s, 50.5 * s)], fill=OUT + (255,), width=int(1.6 * s))     # the tongue
    R(106, 44, 180, 49.5, WOOD)                                                             # the bed
    for x in range(110, 180, 8):
        d.line([(x * s, 44.5 * s), (x * s, 49 * s)], fill=WOOD_D + (255,), width=int(0.5 * s))
    R(106, 30, 108.5, 44, WOOD, 0.5)                                                        # stakes at the ends
    R(177.5, 30, 180, 44, WOOD, 0.5)
    for row, (y0, y1, xs) in enumerate(((33, 44, (109, 126, 143, 160)), (22, 33, (117.5, 134.5, 151.5)))):
        for bx in xs:
            R(bx, y0, bx + 17, y1, HAY, 0.6)
            for tx in (bx + 5, bx + 12):
                d.line([(tx * s, (y0 + 0.6) * s), (tx * s, (y1 - 0.6) * s)], fill=TWINE + (255,), width=int(0.6 * s))
            for k in range(3):
                yy = y0 + 2.5 + k * 3
                d.line([((bx + 1.5) * s, yy * s), ((bx + 4) * s, (yy - 0.6) * s)], fill=TWINE + (160,), width=int(0.4 * s))
    for wx in (117, 168):                                                                   # wagon wheels
        C(wx, 57.5, 7.5, TIRE)
        C(wx, 57.5, 3.6, YEL, 0.5)
    tractor = _tractor_im(night)
    im.alpha_composite(tractor, (0, 0))
    spr = im.resize((RIG_W, RIG_H), Image.LANCZOS)
    _rig_cache[night] = spr
    return spr


def _puff(level, night):
    key = ("puff", level, night)
    if key not in _rig_cache:
        lay = Image.new("RGBA", (16 * 4, 16 * 4), (0, 0, 0, 0))
        r = (2.2 + level * 1.3) * 4
        col = (140, 136, 130) if not night else (90, 80, 74)
        ImageDraw.Draw(lay).ellipse([32 - r, 32 - r, 32 + r, 32 + r], fill=col + (max(50, 190 - level * 45),))
        _rig_cache[key] = lay.resize((16, 16), Image.LANCZOS)
    return _rig_cache[key]


class TractorRun:
    START = 1.4          # chugging to life
    OUT_SPEED = 40.0     # px a second
    AWAY = 3.5           # out of sight round the farm
    BACK = 4.2           # rolling back in to park

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*TRACTOR_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            if other_active:
                self.next_at = now + 15
                return
            self.t0 = now

    def _where(self, now):
        """(sprite x, jiggle px, puffing?) or None when done."""
        if self.t0 is None:
            return TRACTOR_PARK_X, 0.0, False
        e = now - self.t0
        out_dist = TRACTOR_PARK_X + RIG_W + 10
        out_time = out_dist / self.OUT_SPEED + 1.0
        if e < self.START:
            return TRACTOR_PARK_X, 0.6 * math.sin(e * 40), True
        e -= self.START
        if e < out_time:
            # ease off the line, then steady
            dist = self.OUT_SPEED * max(0.0, e - 0.5) + self.OUT_SPEED * 0.5 * min(e, 1.0) ** 2
            return TRACTOR_PARK_X - dist, 0.4 * math.sin(now * 30), True
        e -= out_time
        if e < self.AWAY:
            return None, 0.0, False
        e -= self.AWAY
        if e < self.BACK:
            u = e / self.BACK
            k = 1 - (1 - u) ** 2                    # slowing to a stop
            return WIDTH + 4 + (TRACTOR_PARK_X - WIDTH - 4) * k, 0.4 * math.sin(now * 30), u < 0.9
        self.t0 = None
        self.next_at = now + _rng.uniform(*TRACTOR_EVERY)
        return TRACTOR_PARK_X, 0.0, False

    def draw(self, frame, night_mode, now):
        if not _state.on_face:
            if self.t0 is not None:
                self.t0 = None
                self.next_at = now + _rng.uniform(*TRACTOR_EVERY)
            return
        night = bool(night_mode)
        x, jig, puffing = self._where(now)
        if x is None:
            return
        cx = x + 50                                 # the tractor's centre
        ground = _field_y(min(max(cx, 0), WIDTH)) + 16
        y = ground - RIG_H + 1 + jig
        rig = _rig(night)
        frame.paste(rig, (int(round(x)), int(round(y))), rig)
        if puffing:
            for i in range(4):                       # puffs off the exhaust stack, drifting up and back
                age = (now * 1.8 + i / 4) % 1.0
                px = x + 29 + age * 14
                py = y + 5 - age * 20
                pf = _puff(min(3, int(age * 4)), night)
                frame.paste(pf, (int(px) - 8, int(py) - 8), pf)


# ---------------------------------------------------------------------------
# A gust of autumn leaves tumbling across the whole screen (over album art
# too - it's weather).
# ---------------------------------------------------------------------------
LEAF_COLS = ((214, 88, 38), (232, 150, 40), (178, 50, 34), (196, 128, 52), (150, 92, 44))
LEAF_TURNS = 10


def _leaf(shape, ci, step, night):
    key = ("leaf", shape, ci, step, night)
    if key in _rig_cache:
        return _rig_cache[key]
    s = 4
    lay = Image.new("RGBA", (14 * s, 14 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    col = LEAF_COLS[ci]
    if night:
        col = tuple(int(v * 0.55) for v in col)
    out = (60, 30, 16) if not night else (16, 8, 6)
    if shape == 0:                                   # maple: five points
        pts = []
        for k in range(10):
            a = -math.pi / 2 + k * math.pi / 5
            r = 5.6 if k % 2 == 0 else 2.6
            pts.append((7 + math.cos(a) * r, 7 + math.sin(a) * r))
    else:                                            # oak-ish: an oval with wavy lobes
        pts = []
        for k in range(24):
            a = k / 24 * 2 * math.pi
            r = 1 + 0.18 * math.sin(a * 5)
            pts.append((7 + math.cos(a) * 3.2 * r, 7 + math.sin(a) * 5.6 * r))
    d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,), outline=out + (255,), width=int(0.5 * s))
    d.line([(7 * s, 7 * s), (7 * s, 13 * s)], fill=out + (255,), width=int(0.5 * s))
    spr = lay.resize((14, 14), Image.LANCZOS)
    # turning over in the wind: squash across, and spin
    t = step / LEAF_TURNS
    w = max(2, int(round(14 * abs(math.cos(t * math.pi)))))
    spr = spr.resize((w, 14), Image.LANCZOS)
    tile = Image.new("RGBA", (14, 14), (0, 0, 0, 0))
    tile.alpha_composite(spr, ((14 - w) // 2, 0))
    tile = tile.rotate(step * 36, resample=Image.BICUBIC)
    _rig_cache[key] = tile
    return tile


class LeafGust:
    SECONDS = 10.0

    def __init__(self):
        self.t0 = None
        self.leaves = []
        self.next_at = time.time() + _rng.uniform(*LEAVES_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at:
            self.t0 = now
            from themes import gust as _gust               # (a windy day blows them faster)
            self.leaves = [dict(y=_rng.uniform(20, 280), delay=_rng.uniform(0, 4.5), vx=_rng.uniform(70, 140) * _gust.WIND,
                                fall=_rng.uniform(4, 14), bob=_rng.uniform(6, 18), ph=_rng.uniform(0, 6.3),
                                spin=_rng.uniform(4, 9), shape=_rng.randrange(2), ci=_rng.randrange(len(LEAF_COLS)))
                           for _ in range(24)]

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS:
            from themes import gust as _gust
            self.t0 = None
            self.next_at = now + _rng.uniform(*LEAVES_EVERY) / _gust.WIND
            return
        night = bool(night_mode)
        for lf in self.leaves:
            k = e - lf["delay"]
            if k < 0:
                continue
            x = -14 + k * lf["vx"] * (1 + 0.25 * math.sin(k * 1.7 + lf["ph"]))
            if x > WIDTH + 14:
                continue
            y = lf["y"] + k * lf["fall"] + lf["bob"] * math.sin(k * 2.3 + lf["ph"])
            spr = _leaf(lf["shape"], lf["ci"], int(k * lf["spin"]) % LEAF_TURNS, night)
            frame.paste(spr, (int(x) - 7, int(y) - 7), spr)


# ---------------------------------------------------------------------------
# Crows: two fly in, land on fence posts, look about and caw, then flap off.
# ---------------------------------------------------------------------------
CROW_POSTS = (300, 352)          # (the posts clear of the parked tractor)


def _post_top(x):
    return _field_y(x) + 4 - 20


def _crow(pose, night):
    """Facing right. pose: 0/1 flying (wings up/down), 2 perched, 3 perched
    cawing (beak open, head up), 4 perched head down."""
    key = ("crow", pose, night)
    if key in _rig_cache:
        return _rig_cache[key]
    s = 4
    W, H = 26, 22
    lay = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    body = (34, 32, 40) if not night else (12, 12, 16)
    sheen = (70, 76, 96) if not night else (40, 42, 54)
    beak = (50, 46, 44) if not night else (20, 18, 18)

    def Pp(pts, col):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,))
    if pose in (0, 1):
        Pp([(3, 12), (9, 9.5), (17, 9.5), (21, 11), (17, 13.5), (9, 13.5)], body)       # body
        Pp([(3, 12), (0, 10), (0, 14)], body)                                           # tail
        Pp([(19, 9), (23, 8.6), (25.5, 10.2), (21.5, 11.6)], body)                     # head
        Pp([(25, 10), (26, 10.6), (24.5, 11.4)], beak)
        if pose == 0:
            Pp([(9, 10), (13, 1), (17, 2), (15, 10)], body)
            Pp([(11, 9.5), (14, 3), (16, 3.6), (14.4, 9.5)], sheen)
        else:
            Pp([(9, 12), (12, 20), (16, 19.5), (15, 12)], body)
    else:
        hy = {3: -1.5, 4: 2.5}.get(pose, 0.0)
        Pp([(5, 15), (8, 9), (15, 8), (19, 11), (16, 17), (9, 18)], body)               # body
        Pp([(6, 15), (1, 20), (4, 21), (9, 17)], body)                                  # tail
        Pp([(10, 10), (14, 8.6), (17, 11), (13, 13)], sheen)                            # folded wing
        Pp([(15, 9 + hy), (18, 6 + hy), (22, 7 + hy), (21, 11 + hy), (17, 12)], body)   # head
        if pose == 3:
            Pp([(21.5, 8 + hy), (26, 6.4 + hy), (22, 9 + hy)], beak)
            Pp([(21.5, 9.6 + hy), (25.5, 11 + hy), (21.5, 10.6 + hy)], beak)
        else:
            Pp([(21.5, 8 + hy), (26, 9 + hy), (21.5, 10.4 + hy)], beak)
        d.ellipse([19 * s, (7.6 + hy) * s, 20.4 * s, (9 + hy) * s], fill=(200, 200, 190, 255) if not night else (90, 90, 84, 255))
        d.line([(11 * s, 18 * s), (11 * s, 21.5 * s)], fill=beak + (255,), width=int(0.7 * s))
        d.line([(14 * s, 17.5 * s), (14 * s, 21.5 * s)], fill=beak + (255,), width=int(0.7 * s))
    spr = lay.resize((W, H), Image.LANCZOS)
    _rig_cache[key] = spr
    return spr


class Crows:
    FLY_IN = 4.0
    FLY_OUT = 3.5

    def __init__(self):
        self.t0 = None
        self.stay = 8.0
        self.birds = []
        self.next_at = time.time() + _rng.uniform(*CROWS_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            if other_active:
                self.next_at = now + 15
                return
            self.t0 = now
            self.stay = _rng.uniform(7, 11)
            self.birds = [dict(post=x, start=(-30 - i * 24, 60 + i * 26), delay=i * 0.7, ph=_rng.uniform(0, 6))
                          for i, x in enumerate(CROW_POSTS)]

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        if not _state.on_face:
            self.t0 = None
            self.next_at = now + _rng.uniform(*CROWS_EVERY)
            return
        night = bool(night_mode)
        e = now - self.t0
        if e > self.FLY_IN + self.stay + self.FLY_OUT + 2:
            self.t0 = None
            self.next_at = now + _rng.uniform(*CROWS_EVERY)
            return
        for b in self.birds:
            k = e - b["delay"]
            px, py = b["post"], _post_top(b["post"])
            flip = False
            if k < 0:
                continue
            if k < self.FLY_IN:
                u = k / self.FLY_IN
                q = 1 - (1 - u) ** 2
                sx, sy = b["start"]
                x = sx + (px - sx) * q
                y = sy + (py - 14 - sy) * q - 26 * math.sin(u * math.pi) + 14 * q
                pose = int(now * 9) % 2 if u < 0.85 else 1
            elif k < self.FLY_IN + self.stay:
                x, y = px, py - 14
                m = (k - self.FLY_IN + b["ph"]) % 4.0
                pose = 3 if m < 0.7 else 4 if 2.0 < m < 2.6 else 2
                flip = int((k - self.FLY_IN + b["ph"]) / 2.4) % 2 == 1
            elif k < self.FLY_IN + self.stay + self.FLY_OUT:
                u = (k - self.FLY_IN - self.stay) / self.FLY_OUT
                x = px + 260 * u * u + 40 * u
                y = py - 14 - 170 * u
                pose = int(now * 9) % 2
            else:
                continue
            spr = _crow(pose, night)
            if flip:
                spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
            frame.paste(spr, (int(x - 13), int(y - 6)), spr)


# ---------------------------------------------------------------------------
# The owl (night): in the lit hay-loft window an owl rises up into view as a
# dark shape against the lamplight, blinks, looks one way and the other, and
# sinks back down.
# ---------------------------------------------------------------------------
LOFT = (56, 170, 72, 188)             # the loft window's glass (screen px): x0, y0, x1, y1


def _owl(look, blink):
    key = ("owl", look, blink)
    if key in _rig_cache:
        return _rig_cache[key]
    s = 4
    W, H = 16, 20
    lay = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    dark = (40, 26, 20)

    def Pp(pts, col):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,))
    Pp([(2, 20), (2, 9), (4, 4), (5.5, 1), (7, 4), (9, 4), (10.5, 1), (12, 4), (14, 9), (14, 20)], dark)   # head + tufts + body
    for ex in (5.5, 10.5):
        if blink:
            d.line([((ex - 2) * s, 8 * s), ((ex + 2) * s, 8 * s)], fill=(255, 210, 120, 255), width=int(0.8 * s))
        else:
            d.ellipse([(ex - 2.2) * s, 5.8 * s, (ex + 2.2) * s, 10.2 * s], fill=(255, 214, 110, 255))
            d.ellipse([(ex - 0.9 + look) * s, 7.1 * s, (ex + 0.9 + look) * s, 8.9 * s], fill=(12, 8, 6, 255))
    Pp([(7.2, 10), (8.8, 10), (8, 12.4)], (120, 90, 40))
    spr = lay.resize((W, H), Image.LANCZOS)
    _rig_cache[key] = spr
    return spr


class LoftOwl:
    SECONDS = 7.0

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*OWL_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night):
        if self.t0 is not None or now < self.next_at:
            return
        if not night or not _state.on_face:
            self.next_at = now + 30
            return
        self.t0 = now

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS or not night_mode or not _state.on_face:
            self.t0 = None
            self.next_at = now + _rng.uniform(*OWL_EVERY)
            return
        x0, y0, x1, y1 = LOFT
        if e < 1.0:
            up = e / 1.0
        elif e < self.SECONDS - 1.0:
            up = 1.0
        else:
            up = max(0.0, (self.SECONDS - e) / 1.0)
        look = -1.0 if 2.2 < e < 3.4 else 1.0 if 3.8 < e < 5.0 else 0.0
        blink = (1.5 < e < 1.65) or (5.4 < e < 5.55)
        owl = _owl(look, blink)
        top = y1 - (y1 - y0 - 1) * up                   # rises from the sill
        ox = int((x0 + x1) / 2 - owl.width / 2)
        vis = int(min(owl.height, y1 - top))
        if vis < 1:
            return
        part = owl.crop((0, 0, owl.width, vis))
        frame.paste(part, (ox, int(top)), part)
        d = ImageDraw.Draw(frame)                       # the window's cross bars back on top
        trim = (122, 92, 70)
        d.line([((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1)], fill=trim, width=1)
        d.line([(x0, (y0 + y1) / 2 + 1), (x1, (y0 + y1) / 2 + 1)], fill=trim, width=1)



# ======================================================================
NAME = "thanksgiving"
active = thanksgiving_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "soft"
BOOT_TOUCH_SECONDS = 1.2


def boot_touch(decor, at, night_mode):
    """A gust catches the rooster weathervane."""
    decor.vane.next_at = at


class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.vane = WeatherVane()
        self.turkey = TurkeyWalk()
        self.geese = GeeseV()
        self.tractor = TractorRun()
        self.leaves = LeafGust()
        self.gust = self.leaves          # the leaves are Thanksgiving's gust (the one thing over album art)
        self.crows = Crows()
        self.owl = LoftOwl()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        self.vane.step(now, dt)
        if _state.on_face:                 # it sits on the barn roof - not over album art
            self.vane.draw(frame, night_mode)
        self.owl.maybe_start(now, bool(night_mode))
        self.owl.draw(frame, night_mode, now)
        self.tractor.maybe_start(now, other_active=self.turkey.active())
        self.tractor.draw(frame, night_mode, now)
        self.crows.maybe_start(now, other_active=self.turkey.active())
        self.crows.draw(frame, night_mode, now)
        self.turkey.maybe_start(now, other_active=self.geese.active() or self.tractor.active() or self.crows.active())
        self.turkey.step(now, dt)
        self.turkey.draw(frame, night_mode, now)
        self.geese.maybe_start(now, other_active=self.turkey.active())
        self.geese.draw(frame, night_mode, now)
        self.leaves.maybe_start(now)
        self.leaves.draw(frame, night_mode, now)


def draw_pointer(poly, seg, circle):
    """A wild turkey feather: brown with thin pale bars, quill away from the
    scale. Pointer space: tip at (0, 0), pointing along +x."""
    OUT = (52, 32, 20)
    BROWN = (118, 72, 40)
    BAR = (206, 176, 128)
    vane = [(1.0, 0), (-3, -2.6), (-11, -4.4), (-20, -4.6), (-27, -3.2), (-30, -1.0), (-30, 1.0), (-27, 3.2),
            (-20, 4.6), (-11, 4.4), (-3, 2.6)]
    seg(vane + [vane[0]], OUT, 1.8)
    poly(vane, BROWN)
    for x in (-26, -21, -16, -11, -6):              # thin pale bars, like a wild turkey feather
        w = 4.4 * (1 - abs(x + 15) / 17)
        poly([(x - 0.55, -w), (x + 0.55, -w + 0.9), (x + 0.55, w - 0.9), (x - 0.55, w)], BAR)
    poly([(-30, -0.6), (0, -0.25), (0, 0.25), (-30, 0.6)], (70, 44, 26))   # the shaft down the middle
    seg([(-36, 0), (-29, 0)], (226, 208, 170), 1.2)
