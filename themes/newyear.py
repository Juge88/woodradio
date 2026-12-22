"""New Year's - the ball drop over the foothills.

Midnight blue and gold at night, champagne-cream by day. Behind the gauge,
rolling foothills with pines (a few house lights twinkling on them at night),
a tall mast on the left with a glittering ball at the top and a marquee sign
at its foot with the new year in bulbs, an ice bucket with champagne and two
flutes on the right, and curly streamers hanging from the top.

New Year's Eve: the date line counts down ("5H 12M TO 2027", then "38 MIN
TO 2027", then the last seconds). At 11:59 the ball starts down the mast;
at midnight it lands, the year lights up in the sign, and a big fireworks
finale goes up with confetti coming down for a couple of minutes.
New Year's Day: HAPPY NEW YEAR and the year.

Animations (Decor):
  fireworks   (night) a launch every half-minute or so
  confetti    gold and silver confetti flutters down now and then
  cork        (clock face only) the champagne cork pops and flies off, and
              the flutes fizz
  ball        the ball glints; the drop and the finale at midnight

The pointer is a champagne flute.

Shows all of December 31 and January 1.
"""

import datetime
import math
import random
import threading
import time

from PIL import Image, ImageDraw, ImageFilter

from radio import state as _state
from radio.display import HEIGHT, SCALE, WIDTH
from themes.base import _theme_forced
from themes.drawkit import Pen

_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
NEWYEAR_MODE = "auto"       # "auto" (Dec 31 and Jan 1) | "on" | "off"

FIREWORKS_EVERY = (25, 50)  # a launch, at night
CONFETTI_EVERY = (70, 140)
CORK_EVERY = (80, 160)
DROP_SECONDS = 60.0         # the ball comes down over the last minute of the year
FINALE_SECONDS = 150.0      # fireworks after midnight

LOOK = {
    "night": dict(bg=(10, 10, 26), glow=(42, 36, 72), text=(252, 230, 170), dim=(208, 190, 150), logo=(240, 206, 128)),
    "day": dict(bg=(240, 235, 224), glow=(252, 250, 244), text=(36, 36, 64), dim=(112, 106, 112), logo=(172, 128, 40)),
}
INK = {False: (36, 32, 40), True: (6, 6, 14)}
GOLD, SILVER, ROSE, NAVY, WHITE = (236, 190, 70), (206, 210, 220), (230, 150, 150), (60, 80, 160), (250, 248, 240)

MAST_X = 54
BALL_TOP, BALL_BOTTOM = 56, 208       # ball centre at the top / after the drop
BALL_R = 12
SIGN = (14, 220, 94, 250)             # the marquee sign at the mast's foot
BUCKET = (428, 290)                   # bottom centre of the ice bucket
CORK = (459, 199)                     # the cork, sitting in the bottle's neck
FLUTES = ((372, 290, 6), (390, 290, -6))   # (x, bottom, lean degrees)
GARLAND = ((-6, 4, 130, 8, 20), (130, 8, 262, 4, 18), (262, 4, 392, 12, 16))   # tinsel swags: x0, y0, x1, y1, sag
GARLAND_STARS = ((62, 26, 6, GOLD, 5.0), (196, 25, 9, SILVER, 4.4), (326, 24, 5, GOLD, 4.6), (100, 18, 10, ROSE, 3.6),
                 (232, 16, 12, GOLD, 3.6), (360, 20, 9, SILVER, 3.4))
BALLOON_KNOT = (16, 220)              # the bunch is tied to the sign's corner
BALLOONS = ((14, 172, 10, GOLD), (34, 164, 10.5, (44, 44, 54)), (8, 150, 9, SILVER), (28, 141, 9.5, ROSE),
            (44, 186, 8.5, (250, 248, 240)))
NUMBERS_AT = (436, 112)               # the big gold foil year balloons over the champagne (centre)
FLOAT_EVERY = (90, 170)               # a balloon slips loose and floats away


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------
def _target_year(today=None):
    today = today or datetime.date.today()
    return today.year + 1 if today.month == 12 else today.year


def _midnight_ts(year):
    """Local midnight starting Jan 1 of `year`, as a timestamp."""
    return datetime.datetime(year, 1, 1, 0, 0).timestamp()


def newyear_active():
    forced = _theme_forced("newyear")
    if forced is not None:
        return forced
    if NEWYEAR_MODE == "on":
        return True
    if NEWYEAR_MODE == "off":
        return False
    t = datetime.date.today()
    return (t.month, t.day) in ((12, 31), (1, 1))


def date_line():
    today = datetime.date.today()
    year = _target_year(today)
    if (today.month, today.day) == (1, 1):
        return ("HAPPY NEW YEAR", str(year))
    if (today.month, today.day) != (12, 31):
        return ("HAPPY NEW YEAR", str(year)) if _theme_forced("newyear") else None
    now = time.time()
    left = _midnight_ts(year) - now
    if left <= 0:
        return ("HAPPY NEW YEAR", str(year))
    if left <= 60:
        return ("COUNTDOWN", str(int(math.ceil(left))))
    h, m = int(left // 3600), int(left % 3600 // 60)
    if h:
        return ("NEW YEAR'S EVE", f"{h}H {m:02d}M TO {year}")
    return ("NEW YEAR'S EVE", f"{int(math.ceil(left / 60))} MIN TO {year}")


# ---------------------------------------------------------------------------
# The scene (2x layer behind the gauge, built once per look)
# ---------------------------------------------------------------------------
_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


def _hill(x, base, amp, f, ph):
    return base - amp * (0.6 * math.sin(x * f + ph) + 0.4 * math.sin(x * f * 2.3 + ph * 1.7))


def _pine(p, x, y, h, col, ink):
    w = h * 0.42
    pts = [(x, y - h)]
    for k in range(3):
        yy = y - h + (k + 1) * h / 3.2
        ww = w * (0.45 + 0.28 * k)
        pts = [(x - ww * 0.55, yy - h * 0.06)] + pts + [(x + ww * 0.55, yy - h * 0.06)]
        pts = [(x - ww, yy)] + pts + [(x + ww, yy)]
    p.shape(pts, col, line=ink, w=0.5, it=0)
    p.box(x - 1, y - 2, x + 1, y + 1, col, line=None, r=0)


def _streamer(p, x, length, col, ink, ph):
    pts = []
    for i in range(int(length)):
        u = i / length
        pts.append((x + 3.4 * math.sin(i * 0.5 + ph) * (0.6 + u * 0.4), -2 + i))
    dark = tuple(int(v * 0.7) for v in col)
    for i in range(len(pts) - 1):
        twist = math.sin(i * 0.5 + ph + 1.2)
        p.line([pts[i], pts[i + 1]], col if twist > 0 else dark, 1.2 + 1.4 * abs(twist), it=0)


def _catenary(x0, y0, x1, y1, sag, n=40):
    return [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n + sag * 4 * (i / n) * (1 - i / n)) for i in range(n + 1)]


def _tinsel(p, x0, y0, x1, y1, sag, night):
    """A fuzzy gold tinsel rope along a swag: lots of short strands at random angles."""
    rng = random.Random(int(x0 * 7 + x1))
    pts = _catenary(x0, y0, x1, y1, sag, 80)
    shades = ((236, 190, 70), (250, 214, 110), (200, 150, 40), (255, 236, 170))
    if night:
        shades = tuple(tuple(int(v * 0.6) for v in c) for c in shades)
    for x, y in pts:
        for _ in range(5):
            a = rng.uniform(0, math.pi * 2)
            ln = rng.uniform(1.6, 3.4)
            p.line([(x, y), (x + math.cos(a) * ln, y + math.sin(a) * ln)], rng.choice(shades), 0.6, it=0)
    if night:
        for x, y in pts[::9]:
            p.oval(x - 0.6, y - 0.6, x + 0.6, y + 0.6, (255, 236, 180), line=None)


def _star(p, cx, cy, r, col, ink):
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    p.shape(pts, col, line=ink, w=0.5, it=0)
    p.line([(cx - r * 0.3, cy - r * 0.35), (cx - r * 0.05, cy - r * 0.6)], (255, 255, 255, 160), 0.6, it=0)


def _balloon(p, cx, cy, r, col, ink):
    p.shape([(cx + r * 0.95 * math.cos(a), cy + r * 1.12 * math.sin(a) + (r * 0.12 if math.sin(a) > 0 else 0))
             for a in [i / 30 * 2 * math.pi for i in range(30)]], col, line=ink, w=0.6, it=1)
    p.shape([(cx - 1.6, cy + r * 1.2 + 2.2), (cx, cy + r * 1.12), (cx + 1.6, cy + r * 1.2 + 2.2)], col, line=ink, w=0.5, it=0)
    hi = (255, 255, 255, 150)
    p.oval(cx - r * 0.55, cy - r * 0.7, cx - r * 0.2, cy - r * 0.2, hi, line=None)


def _build_scene(night):
    ink = INK[night]
    p = Pen(WIDTH, HEIGHT, ink=ink)
    rng = random.Random(31)
    if night:
        for _ in range(70):                                      # stars
            x, y = rng.uniform(0, WIDTH), rng.uniform(2, 236)
            if 128 < x < 352 and 60 < y < 218:
                continue
            r = rng.choice((0.5, 0.6, 0.8, 1.1))
            p.oval(x - r, y - r, x + r, y + r, (236, 232, 210, rng.randint(120, 230)), line=None)
    # a gold tinsel garland swagged across the top (never in front of ON AIR),
    # foil stars hanging from it, and a few curly streamers at the ends
    for x, length, col, ph in ((8, 46, SILVER, 0.0), (22, 30, ROSE, 1.4), (370, 40, SILVER, 0.3), (384, 26, NAVY, 2.5)):
        c = col if not night else tuple(int(v * 0.62) for v in col)
        _streamer(p, x, length, c, ink, ph)
    for (x0, y0, x1, y1, sag) in GARLAND:
        _tinsel(p, x0, y0, x1, y1, sag, night)
    for (sx, sy, ln, col, r) in GARLAND_STARS:
        c = col if not night else tuple(int(v * 0.7) for v in col)
        p.line([(sx, sy), (sx, sy + ln)], (150, 140, 120) if not night else (90, 84, 76), 0.5, it=0)
        _star(p, sx, sy + ln + r, r, c, ink)
    # the foothills: a far ridge, a near one, pines along both
    far = (34, 40, 74) if night else (168, 194, 140)
    near = (20, 24, 46) if night else (118, 162, 94)
    pine_far = (26, 32, 60) if night else (86, 128, 86)
    pine_near = (12, 14, 30) if night else (46, 92, 62)
    pts = [(x, _hill(x, 262, 12, 0.012, 0.6)) for x in range(-6, WIDTH + 8, 4)]
    p.shape(pts + [(WIDTH + 8, HEIGHT + 6), (-6, HEIGHT + 6)], far, line=None, it=0)
    for x in range(-4, WIDTH + 6, 7):
        if rng.random() < 0.55:
            _pine(p, x + rng.uniform(-2, 2), _hill(x, 262, 12, 0.012, 0.6) + 2, rng.uniform(9, 15), pine_far, None)
    if night:                                                    # house lights on the far ridge
        for x in (160, 196, 248, 312, 338):
            y = _hill(x, 262, 12, 0.012, 0.6) + 4
            p.glow(x, y, 4, (255, 200, 120), 120)
            p.box(x - 1, y - 0.8, x + 1, y + 0.8, (255, 220, 150), line=None, r=0)
    pts = [(x, _hill(x, 288, 7, 0.009, 2.2)) for x in range(-6, WIDTH + 8, 4)]
    p.shape(pts + [(WIDTH + 8, HEIGHT + 6), (-6, HEIGHT + 6)], near, line=None, it=0)
    for x, h in ((4, 30), (112, 22), (124, 28), (464, 34), (478, 24), (340, 20)):
        _pine(p, x, _hill(x, 288, 7, 0.009, 2.2) + 3, h, pine_near, None)

    # the mast: two rails with cross-bracing, a cap on top
    mast = (88, 90, 104) if night else (120, 124, 138)
    top, foot = BALL_TOP + BALL_R + 2, SIGN[1]
    for dx in (-3.4, 3.4):
        p.line([(MAST_X + dx, top), (MAST_X + dx, foot)], mast, 1.2, it=0)
    y = top
    k = 0
    while y < foot - 6:
        p.line([(MAST_X - 3.4, y), (MAST_X + 3.4, y + 6)] if k % 2 else [(MAST_X + 3.4, y), (MAST_X - 3.4, y + 6)],
               mast, 0.6, it=0)
        y += 6
        k += 1
    p.line([(MAST_X, BALL_TOP - BALL_R - 10), (MAST_X, top)], mast, 1.4, it=0)        # the pole the ball rides
    p.box(MAST_X - 6, top - 2, MAST_X + 6, top + 1, mast, r=0.6, w=0.6)
    # the sign's frame (its bulbs are Decor's: they light at midnight)
    x0, y0, x1, y1 = SIGN
    frame_c = (40, 36, 52) if night else (60, 56, 72)
    p.box(x0 - 2, y0 - 2, x1 + 2, y1 + 2, (176, 140, 60) if night else GOLD, r=2)
    p.box(x0, y0, x1, y1, frame_c, line=None, r=1.4)
    p.box(MAST_X - 10, y1 + 2, MAST_X + 10, _hill(MAST_X, 288, 7, 0.009, 2.2) + 4, frame_c, r=0.6)
    # a bunch of balloons tied to the sign's corner
    kx, ky = BALLOON_KNOT
    for bx_, by_, r, col in BALLOONS:
        p.line([(kx, ky), (bx_ + (kx - bx_) * 0.4 + 3, (by_ + ky) / 2), (bx_, by_ + r + 2)],
               (150, 140, 120) if not night else (90, 84, 76), 0.5, it=1)
    for bx_, by_, r, col in BALLOONS:
        _balloon(p, bx_, by_, r, col if not night else tuple(int(v * 0.62) for v in col), ink)

    # champagne: ice bucket with the bottle, two flutes beside it
    bx, by = BUCKET
    bottle = (24, 64, 44) if not night else (16, 40, 30)
    foil = GOLD if not night else (150, 120, 50)
    label = (248, 240, 214) if not night else (130, 124, 110)
    # bottle, leaning right out of the bucket (clear of the date line)
    ang = math.radians(20)
    ca, sa = math.cos(ang), math.sin(ang)

    def B(u, v):        # bottle coordinates: u across, v up from the bucket's floor
        return (bx - 4 + u * ca + v * sa, by - 6 - v * ca + u * sa)

    body = [B(-9, 0), B(-9, 50), B(-7, 58), B(-3.6, 66), B(-3.4, 82), B(3.4, 82), B(3.6, 66), B(7, 58), B(9, 50), B(9, 0)]
    p.shape(body, bottle, it=2)
    p.shape([B(-3.8, 70), B(-3.6, 86), B(3.6, 86), B(3.8, 70)], foil, w=0.6, it=0)
    p.shape([B(-8.6, 36), B(-8.6, 50), B(8.6, 50), B(8.6, 36)], label, w=0.6, it=0)
    p.line([B(-5, 43), B(5, 43)], foil, 1.2, it=0)
    p.line([B(-6, 4), B(-6, 52)], (255, 255, 255, 70), 1.4, it=0)
    # bucket in front of it, ice poking out the top
    silver = (200, 206, 216) if not night else (104, 108, 124)
    silver_d = (160, 166, 180) if not night else (78, 82, 98)
    for ix, iy in ((-16, -40), (-6, -42), (14, -41), (20, -38)):
        p.box(bx + ix - 4, by + iy - 5, bx + ix + 4, by + iy + 3, (220, 236, 246, 220) if not night else (120, 132, 150, 220),
              w=0.5, r=1.4)
    p.shape([(bx - 26, by - 38), (bx + 26, by - 38), (bx + 21, by), (bx - 21, by)], silver, it=0)
    p.box(bx - 28, by - 41, bx + 28, by - 36, silver_d, r=1.2)
    for dx in (-30, 30):
        p.oval(bx + dx - 3, by - 30, bx + dx + 3, by - 22, None, line=silver_d, w=1.2)
    p.line([(bx - 18, by - 32), (bx - 15, by - 6)], (255, 255, 255, 120), 1.6, it=0)
    # the flutes
    wine = (244, 206, 110) if not night else (160, 132, 70)
    glass = (226, 234, 240, 150) if not night else (120, 126, 150, 150)
    for fx, fb, lean in FLUTES:
        a = math.radians(lean)

        def G(u, v, fx=fx, fb=fb, a=a):
            return (fx + u * math.cos(a) + v * math.sin(a), fb - v * math.cos(a) + u * math.sin(a))

        p.shape([G(-6, 0), G(6, 0), G(5, 1.6), G(-5, 1.6)], glass, w=0.5, it=0)
        p.line([G(0, 1), G(0, 16)], glass, 1.4, it=0)
        bowl = [G(-1.4, 16), G(-4.6, 22), G(-5.4, 40), G(5.4, 40), G(4.6, 22), G(1.4, 16)]
        p.shape([G(-1.2, 17), G(-4.3, 22.5), G(-5, 34), G(5, 34), G(4.3, 22.5), G(1.2, 17)], wine, line=None, it=1)
        p.shape(bowl, glass, w=0.5, it=1)
        p.line([G(-3, 22), G(-3.6, 37)], (255, 255, 255, 140), 0.8, it=0)
    return p.out(scale=SCALE)


# ---------------------------------------------------------------------------
# Sprites
# ---------------------------------------------------------------------------
_sprite_cache = {}

DIGITS = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
}


def _sign(year, lit, night):
    """The year in bulbs: the old year in plain white bulbs until midnight
    (lit=False), the new one in gold after (lit=True)."""
    key = ("sign", year, lit, night)
    if key in _sprite_cache:
        return _sprite_cache[key]
    x0, y0, x1, y1 = SIGN
    W, H = int(x1 - x0) + 16, int(y1 - y0) + 16
    p = Pen(W, H, ox=x0 - 8, oy=y0 - 8)
    txt = str(year)[-4:]
    step = 3.1
    dw = 5 * step
    gap = 3.4
    total = len(txt) * dw + (len(txt) - 1) * gap
    sx = (x0 + x1) / 2 - total / 2 + step / 2
    sy = (y0 + y1) / 2 - 3 * step
    dots = []
    for i, ch in enumerate(txt):
        rows = DIGITS.get(ch, DIGITS["0"])
        for r, row in enumerate(rows):
            for col, bit in enumerate(row):
                if bit == "1":
                    dots.append((sx + i * (dw + gap) + col * step, sy + r * step))
    if night:
        for x, y in dots[::3]:
            p.glow(x, y, 6, (255, 200, 110) if lit else (200, 210, 255), 70 if lit else 40)
    for x, y in dots:
        if lit:
            p.oval(x - 1.3, y - 1.3, x + 1.3, y + 1.3, (255, 226, 140), line=None)
        else:
            p.oval(x - 1.1, y - 1.1, x + 1.1, y + 1.1, (236, 238, 246) if night else (226, 228, 236), line=None)
    spr = p.out()
    _sprite_cache[key] = (spr, x0 - 8, y0 - 8)
    return _sprite_cache[key]


def _ball(night, glint):
    """The ball: silver with coloured facets. glint 0-3 picks where it sparkles."""
    key = ("ball", night, glint)
    if key in _sprite_cache:
        return _sprite_cache[key]
    S = 72
    c = S / 2
    p = Pen(S, S, ink=INK[night])
    if night:
        p.glow(c, c, BALL_R + 5, (255, 236, 200), 110)
    p.oval(c - BALL_R, c - BALL_R, c + BALL_R, c + BALL_R, SILVER, w=0.8)
    rng = random.Random(5)
    cols = (GOLD, ROSE, NAVY, WHITE, SILVER, (150, 200, 230))
    for r in range(-4, 4):                       # facets: rows of little diamonds, squeezed at the edges
        for k in range(-5, 5):
            u, v = (k + 0.5 + (r % 2) * 0.5) / 5.2, (r + 0.5) / 4.4
            if u * u + v * v > 0.86:
                continue
            x = c + BALL_R * u * math.sqrt(max(0.0, 1 - v * v))
            y = c + BALL_R * v
            s = 2.3 * math.sqrt(max(0.1, 1 - u * u - v * v)) + 0.4
            p.shape([(x, y - s), (x + s * 0.8, y), (x, y + s), (x - s * 0.8, y)], rng.choice(cols), line=(120, 120, 140), w=0.3, it=0)
    gx, gy = ((c - 5, c - 6), (c + 4, c - 3), (c - 2, c + 5), (c + 6, c + 4))[glint]
    for a in range(4):
        ang = a * math.pi / 2 + math.pi / 4 * (glint % 2)
        p.line([(gx, gy), (gx + 4.2 * math.cos(ang), gy + 4.2 * math.sin(ang))], (255, 255, 255), 0.8, it=0)
    p.oval(gx - 1.2, gy - 1.2, gx + 1.2, gy + 1.2, (255, 255, 255), line=None)
    spr = p.out()
    _sprite_cache[key] = spr
    return spr


def _cork(night, rot=0):
    key = ("cork", night, rot)
    if key not in _sprite_cache:
        p = Pen(14, 14, ink=INK[night])
        col = (214, 176, 120) if not night else (130, 106, 74)
        p.shape([(4.4, 2.5), (9.6, 2.5), (10.4, 8), (8.6, 11.5), (5.4, 11.5), (3.6, 8)], col, w=0.6, it=1)
        p.line([(4.2, 8), (9.8, 8)], (150, 120, 80), 0.6, it=0)
        spr = p.out()
        if rot:
            spr = spr.rotate(rot, resample=Image.BICUBIC)
        _sprite_cache[key] = spr
    return _sprite_cache[key]


CONFETTI_COLS = (GOLD, SILVER, WHITE, ROSE, NAVY, (250, 214, 120))
FLUTTER = 8


def _confetti(ci, step):
    key = ("conf", ci, step)
    if key not in _sprite_cache:
        col = CONFETTI_COLS[ci]
        p = Pen(10, 10)
        w = 1.4 + 2.0 * abs(math.cos(step / FLUTTER * math.pi))          # turning over as it falls
        p.box(5 - w / 2, 2.5, 5 + w / 2, 7.5, col, line=None, r=0.3)
        spr = p.out().rotate(step * 23 + ci * 40, resample=Image.BICUBIC)
        _sprite_cache[key] = spr
    return _sprite_cache[key]


# fireworks (the 4th of July's bursts, without the lake's reflections)
FW_COLOURS = [(255, 214, 120), (255, 246, 220), (255, 120, 140), (130, 180, 255), (200, 160, 255), (255, 170, 80)]
FW_SPOTS = [(92, 60, 30), (26, 120, 22), (392, 104, 30), (448, 160, 22), (196, 34, 22), (296, 32, 22), (112, 150, 22),
            (156, 44, 22)]
# each colour always bursts in the same style, and there are only two sizes -
# so the finale only ever needs a small, fixed set of pictures (made ahead of
# time in the background, see Decor.draw)
FW_STYLE = ("peony", "willow", "ring", "peony", "ring", "willow")
_fw_ready = threading.Event()      # set once every firework picture is drawn
FW_STEPS = 13
RISE, BLOOM, FADE = 1.0, 0.7, 2.4


def _burst(style, col, step, r):
    key = ("burst", style, col, step, r)
    if key in _sprite_cache:
        return _sprite_cache[key]
    M = int(r + 22)
    s = 3
    im = Image.new("RGBA", (2 * M * s, 2 * M * s), (0, 0, 0, 0))
    u = min(1.0, (step + 1) / 6.0)
    ex = 1 - (1 - u) ** 2
    fade = 1.0 if step < 6 else max(0.0, 1 - (step - 5) / 8.0)
    rr = r * ex
    cx = cy = M
    g = Image.new("L", im.size, 0)
    ImageDraw.Draw(g).ellipse([(cx - rr * 0.9) * s, (cy - rr * 0.9) * s, (cx + rr * 0.9) * s, (cy + rr * 0.9) * s],
                              fill=int(70 * fade))
    g = g.filter(ImageFilter.GaussianBlur(max(1.0, rr * s * 0.4)))
    lay = Image.new("RGBA", im.size, col + (0,))
    lay.putalpha(g)
    im.alpha_composite(lay)
    d = ImageDraw.Draw(im)
    rng = random.Random(sum(col) * 7 + len(style))
    hot = tuple(min(255, c + 90) for c in col)
    n = 26
    droop = 14 * max(0, step - 3) / 9.0 if style == "willow" else 4 * max(0, step - 3) / 9.0
    for k in range(n):
        a = k / n * 2 * math.pi + rng.uniform(-0.05, 0.05)
        rad = rr * rng.uniform(0.85, 1.05)
        if style == "ring" and k % 2:
            rad *= 0.55
        if style == "willow":
            pts = []
            for t in range(9):
                uu = t / 8
                pts.append((cx + math.cos(a) * rad * uu, cy + math.sin(a) * rad * uu + droop * uu * uu))
            d.line([(x * s, y * s) for x, y in pts], fill=col + (int(210 * fade),), width=int(1.0 * s), joint="curve")
            x, y = pts[-1]
        else:
            x0, y0 = cx + math.cos(a) * rad * 0.35, cy + math.sin(a) * rad * 0.35
            x, y = cx + math.cos(a) * rad, cy + math.sin(a) * rad + droop * 0.5
            d.line([(x0 * s, y0 * s), (x * s, y * s)], fill=col + (int(230 * fade),), width=int(1.0 * s))
        d.ellipse([(x - 1.3) * s, (y - 1.3) * s, (x + 1.3) * s, (y + 1.3) * s], fill=hot + (int(255 * fade),))
    if step < 4:
        d.ellipse([(cx - 2) * s, (cy - 2) * s, (cx + 2) * s, (cy + 2) * s], fill=(255, 250, 230, 230))
    spr = im.resize((2 * M, 2 * M), Image.LANCZOS)
    _sprite_cache[key] = (spr, M)
    return _sprite_cache[key]


# ---------------------------------------------------------------------------
# Fireworks: a volley now and then at night, and the finale at midnight
# ---------------------------------------------------------------------------
class Fireworks:
    def __init__(self):
        self.bursts = []
        self.finale_until = 0.0
        self.next_launch = 0.0
        self.next_at = time.time() + _rng.uniform(*FIREWORKS_EVERY)

    def active(self):
        return bool(self.bursts)

    def finale(self, now, seconds):
        self.finale_until = max(self.finale_until, now + seconds)
        self.next_launch = now

    def _launch(self, now, spot=None):
        x, y, r = spot or _rng.choice(FW_SPOTS)
        ci = _rng.randrange(len(FW_COLOURS))
        self.bursts.append(dict(t0=now, x=x + _rng.uniform(-8, 8), y=y + _rng.uniform(-6, 6), r=r,
                                col=FW_COLOURS[ci], style=FW_STYLE[ci]))

    def maybe_start(self, now, night):
        if not _fw_ready.is_set():          # the pictures are still being drawn (first few seconds) - hold
            self.next_launch = max(self.next_launch, now + 0.5)
            if self.next_at < now + 1.5:
                self.next_at = now + 1.5
            return
        if now < self.finale_until:
            if now >= self.next_launch:
                self._launch(now)
                if _rng.random() < 0.3:
                    self._launch(now + 0.15)
                self.next_launch = now + _rng.uniform(0.35, 0.95)
            return
        if self.bursts or now < self.next_at:
            return
        if not night:
            self.next_at = now + 60
            return
        for i, spot in enumerate(_rng.sample(FW_SPOTS, _rng.choice((1, 2, 2, 3)))):
            self._launch(now + i * 0.7, spot)

    def draw(self, frame, now):
        if not self.bursts:
            return
        d = ImageDraw.Draw(frame)
        alive = []
        for b in self.bursts:
            e = now - b["t0"]
            if e > RISE + BLOOM + FADE:
                continue
            alive.append(b)
            if e < 0:
                continue
            if e < RISE:
                u = e / RISE
                k = 1 - (1 - u) ** 2
                gx, gy = b["x"], HEIGHT - 30
                hx, hy = gx + (b["x"] - gx) * k, gy + (b["y"] - gy) * k
                for j in range(6):
                    q = max(0.0, u - j * 0.035)
                    q2 = 1 - (1 - q) ** 2
                    ty = gy + (b["y"] - gy) * q2
                    d.point((hx + 0.4 * math.sin(j), ty), fill=(255, 200 - j * 20, 120 - j * 15))
                d.ellipse([hx - 1.4, hy - 1.4, hx + 1.4, hy + 1.4], fill=(255, 240, 200))
                continue
            k = e - RISE
            step = int(k / BLOOM * 5.999) if k < BLOOM else 6 + min(6, int((k - BLOOM) / FADE * 7))
            spr, M = _burst(b["style"], b["col"], step, b["r"])
            frame.paste(spr, (int(b["x"] - M), int(b["y"] - M)), spr)
        self.bursts = alive
        if not alive and now >= self.finale_until:
            self.next_at = max(self.next_at, now + _rng.uniform(*FIREWORKS_EVERY))


# ---------------------------------------------------------------------------
# Confetti: now and then, and lots of it at midnight
# ---------------------------------------------------------------------------
class Confetti:
    SECONDS = 12.0

    def __init__(self):
        self.t0 = None
        self.pieces = []
        self.until = 0.0
        self.next_at = time.time() + _rng.uniform(*CONFETTI_EVERY)

    def active(self):
        return self.t0 is not None

    def start(self, now, seconds=None, count=30):
        self.t0 = now
        span = seconds or 4.0
        self.until = now + (seconds or self.SECONDS) + 6
        self.pieces = [dict(x=_rng.uniform(-10, WIDTH + 10), delay=_rng.uniform(0, span), vy=_rng.uniform(26, 40),
                            sway=_rng.uniform(5, 14), ph=_rng.uniform(0, 6.3), drift=_rng.uniform(-8, 8),
                            ci=_rng.randrange(len(CONFETTI_COLS)), flip=_rng.uniform(5, 10)) for _ in range(count)]

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at:
            self.start(now)

    def draw(self, frame, night_or_now, now=None):
        now = night_or_now if now is None else now          # (called as draw(frame, now) or draw(frame, night, now))
        if self.t0 is None:
            return
        if now > self.until:
            self.t0 = None
            self.next_at = now + _rng.uniform(*CONFETTI_EVERY)
            return
        e = now - self.t0
        for c in self.pieces:
            k = e - c["delay"]
            y = -8 + k * c["vy"]
            if k < 0 or y > HEIGHT + 8:
                continue
            x = c["x"] + c["drift"] * k + c["sway"] * math.sin(k * 2.1 + c["ph"])
            spr = _confetti(c["ci"], int(k * c["flip"]) % FLUTTER)
            frame.paste(spr, (int(x) - 5, int(y) - 5), spr)


# ---------------------------------------------------------------------------
# The champagne: now and then the cork pops and flies, and the flutes fizz
# ---------------------------------------------------------------------------
class Cork:
    FLY = 1.5
    FIZZ = 8.0
    BACK = 9.0           # the cork's back in its bottle (the scene resets) after this long

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*CORK_EVERY)
        self.bubbles = []

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            if other_active:
                self.next_at = now + 12
                return
            self.t0 = now
            self.bubbles = [dict(f=i % 2, x=_rng.uniform(-2.6, 2.6), delay=_rng.uniform(0, self.FIZZ - 2),
                                 v=_rng.uniform(9, 15)) for i in range(18)]

    def draw(self, frame, night, now):
        if not _state.on_face:
            if self.t0 is not None:
                self.t0 = None
                self.next_at = now + _rng.uniform(*CORK_EVERY)
            return
        cx, cy = CORK
        if self.t0 is None:
            spr = _cork(night, -20)
            frame.paste(spr, (cx - 7, cy - 8), spr)
            return
        e = now - self.t0
        if e > self.BACK:
            self.t0 = None
            self.next_at = now + _rng.uniform(*CORK_EVERY)
            return
        d = ImageDraw.Draw(frame, "RGBA")
        if e < self.FLY:                                      # up and away to the left, spinning
            u = e / self.FLY
            x = cx - 120 * u
            y = cy - 150 * u + 210 * u * u
            spr = _cork(night, int(u * 12) * 45 % 360)
            frame.paste(spr, (int(x) - 7, int(y) - 7), spr)
        if e < 0.25:                                          # the pop
            for a in range(8):
                ang = a / 8 * 2 * math.pi
                d.line([(cx + 4 * math.cos(ang), cy - 6 + 4 * math.sin(ang)),
                        (cx + 9 * math.cos(ang), cy - 6 + 9 * math.sin(ang))], fill=(255, 250, 220, 220), width=1)
        if e < 1.6:                                           # foam spilling over the neck
            for j in range(7):
                u = min(1.0, e / 1.2)
                fx = cx - 3 - j * 2.2 * u + 2 * math.sin(j * 1.7)
                fy = cy - 4 + j * 2.6 * u - 4 * (1 - u)
                r = 2.2 - j * 0.15
                a = int(230 * (1 - max(0.0, e - 1.0) / 0.6))
                d.ellipse([fx - r, fy - r, fx + r, fy + r], fill=(255, 252, 240, max(0, a)))
        for b in self.bubbles:                                # the flutes fizz
            k = e - b["delay"]
            if k < 0:
                continue
            fx, fb, lean = FLUTES[b["f"]]
            v = 17 + k * b["v"]
            if v > 33:
                continue
            a = math.radians(lean)
            x = fx + b["x"] * math.cos(a) + v * math.sin(a)
            y = fb - v * math.cos(a) + b["x"] * math.sin(a)
            d.ellipse([x - 0.7, y - 0.7, x + 0.7, y + 0.7], fill=(255, 255, 240, 220))


# ---------------------------------------------------------------------------
# The ball and the sign: the ball glints at the top of the mast; over the
# year's last minute it comes down, and at midnight the year lights up.
# ---------------------------------------------------------------------------
class BallDrop:
    SHOW_DROP = 8.0      # previewing on the knob: a quick drop...
    SHOW_HOLD = 26.0     # ...and the year lit up this long

    def __init__(self):
        self.show_t0 = None
        self.glint = 0
        self.glint_until = 0.0

    def active(self):
        now = time.time()
        if self.show_t0 is not None and now - self.show_t0 < self.SHOW_DROP + 0.5:
            return True
        mid = _midnight_ts(_target_year())
        return mid - DROP_SECONDS - 1 <= now < mid + 1

    def show(self, now):
        self.show_t0 = now

    def state(self, now):
        """(how far down 0..1, the year lit?)"""
        if self.show_t0 is not None:
            e = now - self.show_t0
            if e < self.SHOW_DROP:
                return min(1.0, e / self.SHOW_DROP), False
            if e < self.SHOW_DROP + self.SHOW_HOLD:
                return 1.0, True
            self.show_t0 = None
        today = datetime.date.today()
        if (today.month, today.day) == (1, 1):
            return 1.0, True
        if (today.month, today.day) == (12, 31):
            left = _midnight_ts(_target_year(today)) - now
            if left <= 0:
                return 1.0, True
            if left < DROP_SECONDS:
                return 1 - left / DROP_SECONDS, False
        return 0.0, False

    def draw(self, frame, night, now):
        if not _state.on_face:
            return
        down, lit = self.state(now)
        year = _target_year()
        spr, sx, sy = _sign(year if lit else year - 1, lit, night)
        frame.paste(spr, (int(sx), int(sy)), spr)
        if now >= self.glint_until:
            self.glint = (self.glint + 1 + _rng.randrange(3)) % 4
            self.glint_until = now + _rng.uniform(0.25, 0.7)
        y = BALL_TOP + (BALL_BOTTOM - BALL_TOP) * down
        ball = _ball(night, self.glint)
        frame.paste(ball, (int(MAST_X - ball.width / 2), int(round(y - ball.height / 2))), ball)


# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "newyear"
active = newyear_active
LAMP = "pop"


def boot_touch(decor, at, night_mode):
    """A firework at night; by day, confetti."""
    if night_mode:
        decor.fireworks.next_at = at
    else:
        decor.confetti.next_at = at



# ---------------------------------------------------------------------------
# The year in big gold foil number balloons over the champagne, bobbing a
# little - and now and then one balloon from the bunch slips loose and
# floats away. Both belong to the scene, so clock face only.
# ---------------------------------------------------------------------------
_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _number_balloon(ch, night):
    key = ("num", ch, night)
    if key in _sprite_cache:
        return _sprite_cache[key]
    from PIL import ImageFont
    S4 = 4
    W, H = 26, 34
    m = Image.new("L", (W * S4, H * S4), 0)
    try:
        f = ImageFont.truetype(_FONT, 28 * S4)
        bb = ImageDraw.Draw(m).textbbox((0, 0), ch, font=f)
        ImageDraw.Draw(m).text(((W * S4 - (bb[2] - bb[0])) / 2 - bb[0], (H * S4 - (bb[3] - bb[1])) / 2 - bb[1]), ch, font=f, fill=255)
    except OSError:                                   # no font: build it from the sign's bulb pattern
        rows = DIGITS.get(ch, DIGITS["0"])
        for r, row in enumerate(rows):
            for c, bit in enumerate(row):
                if bit == "1":
                    ImageDraw.Draw(m).rectangle([(3 + c * 4) * S4, (2 + r * 4.3) * S4, (7.4 + c * 4) * S4,
                                                 (6.6 + r * 4.3) * S4], fill=255)
    puffy = m.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(2))
    puffy = puffy.point(lambda v: 255 if v > 90 else 0)
    edge = puffy.filter(ImageFilter.MaxFilter(5))
    k = 0.66 if night else 1.0
    gold = tuple(int(v * k) for v in (236, 186, 60))
    dark = tuple(int(v * k) for v in (170, 118, 30))
    im = Image.new("RGBA", m.size, (0, 0, 0, 0))
    im.paste(Image.new("RGBA", m.size, INK[night] + (255,)), (0, 0), edge)
    im.paste(Image.new("RGBA", m.size, dark + (255,)), (0, 0), puffy)
    inner = puffy.filter(ImageFilter.MinFilter(9))
    im.paste(Image.new("RGBA", m.size, gold + (255,)), (-S4, -S4), inner)       # lit from the upper left
    shine = inner.filter(ImageFilter.MinFilter(9))
    hl = Image.new("RGBA", m.size, (255, 250, 220, 0))
    hl.putalpha(shine.point(lambda v: 110 if v else 0))
    im.alpha_composite(hl, (-3 * S4, -3 * S4))
    spr = im.resize((W, H), Image.LANCZOS)
    _sprite_cache[key] = spr
    return spr


class YearBalloons:
    def draw(self, frame, night, now):
        if not _state.on_face:
            return
        year = str(_target_year())
        if any(("num", ch, night) not in _sprite_cache for ch in year):
            return                    # still being made in the background (Decor._warm) - a frame or two
        cx, cy = NUMBERS_AT
        knot = (BUCKET[0] - 6, BUCKET[1] - 40)
        d = ImageDraw.Draw(frame)
        spots = []
        for i, ch in enumerate(year):
            x = cx + (i - 1.5) * 21
            y = cy + 2.2 * math.sin(now * 0.8 + i * 1.3) + (2 if i % 2 else 0)
            spots.append((ch, x, y))
        for ch, x, y in spots:
            d.line([(x, y + 16), (knot[0] + (x - knot[0]) * 0.3, knot[1] - 30), knot],
                   fill=(150, 140, 120) if not night else (90, 84, 76), width=1)
        for ch, x, y in spots:
            spr = _number_balloon(ch, night)
            frame.paste(spr, (int(round(x - spr.width / 2)), int(round(y - spr.height / 2))), spr)


class FloatAway:
    SECONDS = 9.0

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*FLOAT_EVERY)
        self.col = GOLD

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            self.t0 = now
            self.col = _rng.choice((GOLD, SILVER, ROSE, (250, 248, 240)))

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS or not _state.on_face:
            self.t0 = None
            self.next_at = now + _rng.uniform(*FLOAT_EVERY)
            return
        key = ("loose", self.col, night)
        if key not in _sprite_cache:
            q = Pen(28, 44, ink=INK[night])
            col = self.col if not night else tuple(int(v * 0.62) for v in self.col)
            _balloon(q, 14, 12, 9, col, INK[night])
            q.line([(14, 23), (12, 30), (16, 36), (13, 42)], (150, 140, 120) if not night else (90, 84, 76), 0.5, it=1)
            _sprite_cache[key] = q.out()
        spr = _sprite_cache[key]
        x = 22 + e * 9 + 7 * math.sin(e * 1.4)
        y = 136 - e * e * 4.2 - e * 6
        frame.paste(spr, (int(x - 14), int(y - 12)), spr)

class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.fireworks = Fireworks()
        self.confetti = Confetti()
        self.gust = self.confetti        # confetti is New Year's gust (the one thing over album art)
        self.cork = Cork()
        self.ball = BallDrop()
        self.years = YearBalloons()
        self.floater = FloatAway()
        self._fired = set()          # the midnights already celebrated
        self._show_done_at = 0.0
        self._warmed = False

    def showcase(self, now):
        """Previewing on the knob: the drop and a short finale, now and again."""
        if self.ball.show_t0 is None and now - self._show_done_at > 50:
            self.ball.show(now)
            self._show_done_at = now + BallDrop.SHOW_DROP + BallDrop.SHOW_HOLD

    def _celebrate(self, now, night):
        year = _target_year()
        # the drop shown on the knob lands: a short finale
        if self.ball.show_t0 is not None:
            e = now - self.ball.show_t0
            if BallDrop.SHOW_DROP <= e < BallDrop.SHOW_DROP + 1 and ("show", self.ball.show_t0) not in self._fired:
                self._fired.add(("show", self.ball.show_t0))
                if night:
                    self.fireworks.finale(now, 22)
                self.confetti.start(now, seconds=10, count=46)
        mid = _midnight_ts(year)          # Dec 31: the one coming; Jan 1: the one just gone
        if 0 <= now - mid < FINALE_SECONDS and mid not in self._fired:
            self._fired.add(mid)
            self.fireworks.finale(now, FINALE_SECONDS - (now - mid))
            self.confetti.start(now, seconds=50, count=60)

    def _warm(self):
        """Make every firework picture in the background now, so a burst
        (or the whole finale) never waits on drawing one mid-show."""
        def work():
            for night in (False, True):                  # the year's foil balloons (a font render each)
                for ch in set(str(_target_year())):
                    _number_balloon(ch, night)
            for ci, col in enumerate(FW_COLOURS):
                for r in sorted({spot[2] for spot in FW_SPOTS}):
                    for step in range(FW_STEPS):
                        _burst(FW_STYLE[ci], col, step, r)
            _fw_ready.set()
        threading.Thread(target=work, daemon=True, name="fireworks-warm").start()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        night = bool(night_mode)
        if not self._warmed:
            self._warmed = True
            self._warm()
        self._celebrate(now, night)
        self.fireworks.maybe_start(now, night)
        self.fireworks.draw(frame, now)
        self.ball.draw(frame, night, now)
        self.years.draw(frame, night, now)
        self.floater.maybe_start(now)
        self.floater.draw(frame, night, now)
        self.cork.maybe_start(now, other_active=self.fireworks.active() and now < self.fireworks.finale_until)
        self.cork.draw(frame, night, now)
        self.confetti.maybe_start(now)
        self.confetti.draw(frame, now)


def draw_pointer(poly, seg, circle):
    """A champagne flute standing on the scale: its foot at the tip, the
    bowl above. Pointer space: tip at (0, 0), pointing along +x (so 'up' on
    screen is -x)."""
    OUT = (60, 60, 80)
    GLASS = (226, 234, 242)
    WINE = (240, 196, 90)
    seg([(0, -4.6), (0, 4.6)], OUT, 2.2)                          # the foot
    seg([(0, -4.2), (0, 4.2)], GLASS, 1.0)
    seg([(0, 0), (-11, 0)], OUT, 2.4)                             # the stem
    seg([(0, 0), (-11, 0)], GLASS, 1.1)
    bowl = [(-11, -1.4), (-15, -4.2), (-30, -5.0), (-30, 5.0), (-15, 4.2), (-11, 1.4)]
    seg(bowl + [bowl[0]], OUT, 1.6)
    poly(bowl, GLASS)
    poly([(-12, -1.2), (-15.4, -3.8), (-25.5, -4.4), (-25.5, 4.4), (-15.4, 3.8), (-12, 1.2)], WINE)
    for x, y in ((-15, 1.2), (-19, -1.6), (-22.5, 1.0), (-17.5, -0.4)):
        circle(x, y, 0.6, (255, 250, 220))
    seg([(-16, -3.2), (-28, -4.0)], (255, 255, 255), 0.6)
