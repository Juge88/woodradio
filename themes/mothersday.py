"""Mother's Day - Annie's plant corner.

The face goes deep plum with blush-pink digits at night, warm blush-cream by
day, and a little indoor jungle grows along the windowsill:

  left    a big monstera (holes and all) in a terracotta pot, and a snake
          plant in a cream pot beside it
  right   a hanging planter with string-of-hearts trailing down, a jar of
          pink tulips, a spider plant with a baby runner hanging over the
          sill, and a small cream pot with a pink handprint on it (Millie's)
          holding a succulent
  top     a string of fairy lights - warm and glowing at night

The date line counts down to Mother's Day ("3 DAYS TO MOTHER'S DAY"), and on
the day it reads HAPPY MOTHER'S DAY - MOM (HAPPY 1ST MOTHER'S DAY the first
year, 2027).

Animations (Decor):
  hummingbird  (day) an Anna's hummingbird darts in, sips from the tulips,
               zips off
  butterfly    (day) a pink butterfly flutters in, lands on the monstera,
               opens and closes its wings a while, flutters away
  fireflies    (night) a few fireflies drift and blink around the plants
  hearts       a few little heart leaves come loose from the string-of-hearts
               and flutter down
  the fairy lights twinkle at night (on the clock face only)

The pointer is a monstera leaf on its stem.

Shows from a week before Mother's Day (the 2nd Sunday of May) through the
day after.
"""

import datetime
import math
import random
import time

from PIL import Image, ImageDraw, ImageFilter

from radio import state as _state
from radio.display import HEIGHT, SCALE, WIDTH
from themes.gust import Gust
from themes.base import _theme_forced
from themes.drawkit import K, Pen

_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
MOTHERSDAY_MODE = "auto"    # "auto" (a week before Mother's Day through the day after) | "on" | "off"
MOM_NAME = "MOM"
FIRST_MOTHERS_DAY = 2027    # her first one - the date line says 1ST that year

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
HUMMINGBIRD_EVERY = (70, 140)
BUTTERFLY_EVERY = (80, 160)
FIREFLIES_EVERY = (40, 80)
HEARTS_EVERY = (90, 170)

LOOK = {
    "night": dict(bg=(32, 14, 28), glow=(88, 38, 66), text=(255, 212, 222), dim=(226, 168, 188)),
    "day": dict(bg=(248, 237, 231), glow=(255, 250, 246), text=(132, 36, 70), dim=(160, 106, 124), logo=(184, 50, 92)),
}
INK = {False: (44, 26, 30), True: (14, 6, 12)}

SILL_Y = 290                     # top of the windowsill everything stands on
VINE_POT = (463, 64)             # the hanging planter (centre of its rim)
TULIP_TOPS = [(355, 228), (366, 219), (377, 230)]      # the three tulip cups
LEAF_PERCH = (84, 113)           # where the butterfly lands (top of the big monstera leaf)
LIGHTS = []                      # fairy light bulb positions, filled in by _light_positions()


def _mothers_day(year):
    d = datetime.date(year, 5, 1)
    return d + datetime.timedelta(days=(6 - d.weekday()) % 7 + 7)      # the 2nd Sunday


def mothersday_active():
    forced = _theme_forced("mothersday")
    if forced is not None:
        return forced
    if MOTHERSDAY_MODE == "on":
        return True
    if MOTHERSDAY_MODE == "off":
        return False
    today = datetime.date.today()
    md = _mothers_day(today.year)
    return md - datetime.timedelta(days=7) <= today <= md + datetime.timedelta(days=1)


def date_line():
    """Counts down to the day, then HAPPY MOTHER'S DAY and her name."""
    today = datetime.date.today()
    md = _mothers_day(today.year)
    days = (md - today).days
    stamp = today.strftime("%b %d").upper()
    if days == 0:
        return ("HAPPY 1ST MOTHER'S DAY" if today.year == FIRST_MOTHERS_DAY else "HAPPY MOTHER'S DAY", MOM_NAME)
    if days == 1:
        return (stamp, "MOTHER'S DAY TOMORROW")
    if 1 < days <= 7:
        return (stamp, f"{days} DAYS TO MOTHER'S DAY")
    if _theme_forced("mothersday"):
        return ("HAPPY MOTHER'S DAY", MOM_NAME)      # previewing on the knob, out of season
    return None


# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------
def _pal(night):
    if night:
        return dict(
            leaf=(46, 84, 62), leaf2=(56, 98, 70), vein=(30, 58, 44), stem=(40, 70, 50),
            snake=(44, 80, 56), snake_band=(66, 108, 74), snake_edge=(150, 140, 74),
            pot=(112, 58, 46), pot_rim=(98, 50, 40), cream_pot=(150, 132, 128), cream_rim=(132, 114, 112),
            sill=(70, 44, 40), sill_front=(52, 32, 30), sill_line=(84, 56, 50),
            hearts=(84, 104, 88), hearts_mark=(130, 140, 124), hearts_vine=(96, 64, 80),
            spider=(56, 96, 58), spider_stripe=(150, 150, 118),
            tulip=(206, 96, 132), tulip_d=(160, 60, 98), glass=(110, 104, 132), water=(90, 92, 128),
            succ=(110, 136, 128), succ_tip=(178, 112, 126), hand=(214, 110, 146),
            cord=(150, 126, 112), wire=(40, 24, 34), bulb=(255, 214, 150))
    return dict(
        leaf=(70, 138, 82), leaf2=(96, 160, 98), vein=(42, 98, 58), stem=(80, 128, 70),
        snake=(58, 112, 70), snake_band=(118, 164, 104), snake_edge=(222, 204, 96),
        pot=(206, 114, 78), pot_rim=(188, 98, 66), cream_pot=(242, 232, 218), cream_rim=(226, 214, 198),
        sill=(214, 176, 132), sill_front=(186, 146, 104), sill_line=(236, 204, 166),
        hearts=(118, 150, 118), hearts_mark=(200, 214, 190), hearts_vine=(148, 92, 118),
        spider=(88, 156, 72), spider_stripe=(240, 242, 206),
        tulip=(240, 120, 160), tulip_d=(206, 72, 118), glass=(206, 222, 230), water=(176, 204, 220),
        succ=(156, 192, 178), succ_tip=(226, 142, 156), hand=(236, 112, 156),
        cord=(214, 190, 160), wire=(96, 80, 74), bulb=(250, 244, 222))


def _heart_pts(cx, cy, w, n=40, rot=0.0):
    """Heart outline centred at (cx, cy), width w, rotated by rot radians (0 = point down)."""
    pts = []
    ca, sa = math.cos(rot), math.sin(rot)
    for i in range(n):
        t = i / n * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        x, y = x * w / 34, y * w / 34
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return pts


def _masked(p, bbox, draw_mask, fill, ink, w=0.9):
    """A shape built as a mask (so it can have holes cut in it), given one
    clean outline - only the shape's own bounding box is processed."""
    x0, y0, x1, y1 = bbox
    pad = 4
    ox, oy = (x0 - p.ox - pad) * K, (y0 - p.oy - pad) * K
    W = int((x1 - x0 + 2 * pad) * K)
    H = int((y1 - y0 + 2 * pad) * K)
    m = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(m)

    def to_mask(pts):
        return [((x - p.ox) * K - ox, (y - p.oy) * K - oy) for x, y in pts]

    draw_mask(md, to_mask)
    ix, iy = int(round(ox)), int(round(oy))
    if ink is not None:
        g = max(1, int(w * K))
        edge = m.filter(ImageFilter.MaxFilter(2 * g + 1))
        p.im.paste(Image.new("RGBA", (W, H), ink + (255,)), (ix, iy), edge)
    p.im.paste(Image.new("RGBA", (W, H), fill + (255,)), (ix, iy), m)
    p.d = ImageDraw.Draw(p.im)


def _leaf_frame(bx, by, ang):
    """(u, v) leaf coordinates -> screen: v runs from the base (0) to the tip, u sideways."""
    a = math.radians(ang)
    ca, sa = math.cos(a), math.sin(a)
    return lambda u, v: (bx + u * ca + v * sa, by + u * sa - v * ca)


def _monstera_leaf(p, bx, by, ang, L, W, c, ink, seed):
    """A split-leaf monstera leaf, base at (bx, by), pointing ang degrees from straight up."""
    F = _leaf_frame(bx, by, ang)
    rng = random.Random(seed)
    outline = []
    for i in range(72):
        t = i / 72 * 2 * math.pi
        dt = min(t, 2 * math.pi - t)                       # distance from the base
        u = (W / 2) * math.sin(t) * (1 + 0.2 * math.cos(t)) * (1 - 0.42 * math.exp(-((t - math.pi) / 0.75) ** 2))
        v = L / 2 - (L / 2) * math.cos(t) + 0.13 * L * math.exp(-(dt / 0.42) ** 2)
        outline.append(F(u, v))
    slits, holes = [], []
    for side in (-1, 1):
        for j, f in enumerate((0.28, 0.46, 0.64)):
            f += rng.uniform(-0.03, 0.03)
            inner = (side * W * 0.1, f * L)
            mid = (side * W * 0.36, f * L + 0.09 * L)
            outer = (side * W * 0.72, f * L + 0.15 * L)
            hw = 0.04 * L
            sl, sr = [], []
            for (x, y), k in ((inner, 0.3), (mid, 0.85), (outer, 1.25)):
                sl.append(F(x, y + hw * k))
                sr.append(F(x, y - hw * k))
            slits.append(sl + sr[::-1])
            if j == 1:
                holes.append((F(side * W * 0.19, (f + 0.12) * L), 0.028 * L))
    xs = [x for x, y in outline]
    ys = [y for x, y in outline]
    bbox = (min(xs), min(ys), max(xs), max(ys))

    def draw_mask(md, T):
        md.polygon(T(outline), fill=255)
        for s in slits:
            md.polygon(T(s), fill=0)
        for (hx, hy), r in holes:
            md.ellipse(T([(hx - r, hy - r), (hx + r, hy + r)]), fill=0)

    _masked(p, bbox, draw_mask, c["leaf"], ink)
    # midrib, and a vein down the middle of each segment between the slits
    p.line([F(0, 0.02 * L), F(0, 0.5 * L), F(0, 0.9 * L)], c["vein"], 0.9)
    for side in (-1, 1):
        for f in (0.2, 0.37, 0.55, 0.74):
            p.line([F(side * W * 0.05, f * L), F(side * W * 0.3, f * L + 0.1 * L)], c["vein"], 0.6, it=0)
    return F


def _pot(p, cx, top, bot, w_top, w_bot, body, rim, ink, rim_h=6):
    p.shape([(cx - w_top / 2 + 2, top + rim_h), (cx + w_top / 2 - 2, top + rim_h), (cx + w_bot / 2, bot),
             (cx - w_bot / 2, bot)], body, line=ink, it=0)
    p.box(cx - w_top / 2, top, cx + w_top / 2, top + rim_h, rim, line=ink, r=1.2)


def _strip(p, pts, w0, fill, ink, stripe=None, w=0.7):
    """A leaf as a curved tapered strip along pts (wide at the start, a point at the end)."""
    left, right = [], []
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        a = pts[min(i + 1, n - 1)]
        b = pts[max(i - 1, 0)]
        dx, dy = a[0] - b[0], a[1] - b[1]
        d = math.hypot(dx, dy) or 1
        hw = w0 * (1 - i / (n - 1)) ** 0.8
        left.append((x - dy / d * hw, y + dx / d * hw))
        right.append((x + dy / d * hw, y - dx / d * hw))
    p.shape(left + right[::-1], fill, line=ink, w=w, it=1)
    if stripe is not None:
        p.line(pts[:int(n * 0.8)], stripe, max(0.5, w0 * 0.55), it=1)


def _quad(p0, p1, p2, n=10):
    out = []
    for i in range(n + 1):
        u = i / n
        a, b, c = (1 - u) ** 2, 2 * (1 - u) * u, u * u
        out.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))
    return out


def _tulip_cup(p, cx, cy, c, ink, s=1.0):
    """A tulip flower, (cx, cy) the top of the cup."""
    w, h = 8 * s, 11 * s
    p.shape([(cx - w / 2, cy + 2), (cx - w / 2 - 0.6, cy + h * 0.55), (cx - w * 0.3, cy + h), (cx + w * 0.3, cy + h),
             (cx + w / 2 + 0.6, cy + h * 0.55), (cx + w / 2, cy + 2), (cx + w * 0.2, cy + 3.5), (cx, cy - 1),
             (cx - w * 0.2, cy + 3.5)], c["tulip"], line=ink, w=0.7, it=1)
    p.shape([(cx - w * 0.22, cy + 3.8), (cx, cy - 0.4), (cx + w * 0.22, cy + 3.8), (cx + w * 0.1, cy + h * 0.85),
             (cx - w * 0.1, cy + h * 0.85)], c["tulip_d"], line=None, it=1)


def _catenary(x0, y0, x1, y1, sag, n=24):
    return [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n + sag * 4 * (i / n) * (1 - i / n)) for i in range(n + 1)]


def _light_positions():
    if LIGHTS:
        return LIGHTS
    swags = [(-6, 4, 112, 8, 20), (112, 8, 226, 4, 18), (226, 4, 336, 10, 16)]
    for x0, y0, x1, y1, sag in swags:
        pts = _catenary(x0, y0, x1, y1, sag, 60)
        for i in range(5, 60, 11):
            LIGHTS.append((pts[i][0], pts[i][1] + 3))
    return LIGHTS


# ---------------------------------------------------------------------------
# The scene (2x layer behind the gauge, built once per look)
# ---------------------------------------------------------------------------
_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


def _build_scene(night):
    c = _pal(night)
    ink = INK[night]
    p = Pen(WIDTH, HEIGHT, ink=ink)

    # fairy lights across the top
    for x0, y0, x1, y1, sag in [(-6, 4, 112, 8, 20), (112, 8, 226, 4, 18), (226, 4, 336, 10, 16)]:
        p.line(_catenary(x0, y0, x1, y1, sag, 30), c["wire"], 0.6, it=0)
    for x, y in _light_positions():
        if night:
            p.glow(x, y + 1, 9, (255, 190, 110), 120)
        p.line([(x, y - 3), (x, y - 1)], c["wire"], 0.8, it=0)
        p.oval(x - 2.2, y - 1.4, x + 2.2, y + 3.6, c["bulb"], w=0.5)

    # the windowsill
    p.box(-6, SILL_Y, WIDTH + 6, SILL_Y + 5, c["sill"], r=0.8)
    p.box(-6, SILL_Y + 5, WIDTH + 6, SILL_Y + 13, c["sill_front"], r=0.4)
    p.line([(-6, SILL_Y + 1.6), (WIDTH + 6, SILL_Y + 1.6)], c["sill_line"], 0.8, it=0)

    # --- left: the monstera, then the snake plant in front of it
    stems = [(-86, 44, 44, 36, 1), (-56, 70, 56, 48, 2), (-26, 90, 66, 54, 3), (-2, 104, 66, 56, 4), (17, 80, 54, 46, 5)]
    base = (74, 254)
    tops = []
    for ang, reach, L, W, seed in stems:
        a = math.radians(ang)
        tx, ty = base[0] + math.sin(a) * reach, base[1] - math.cos(a) * reach
        mid = (base[0] + math.sin(a) * reach * 0.4, base[1] - reach * 0.62)
        p.line(_quad(base, mid, (tx, ty)), ink, 2.8, it=0)
        p.line(_quad(base, mid, (tx, ty)), c["stem"], 1.6, it=0)
        tops.append((tx, ty, ang * 0.8, L, W, seed))
    for tx, ty, ang, L, W, seed in sorted(tops, key=lambda t: -abs(t[2])):    # the upright ones in front
        _monstera_leaf(p, tx, ty, ang, L, W, c, ink, seed)
    _pot(p, 74, 252, SILL_Y, 50, 38, c["pot"], c["pot_rim"], ink, rim_h=7)

    # snake plant
    blades = [(-9, 58), (-3, 74), (3, 66), (8, 80), (13, 54)]
    for dx, h in blades:
        bx = 20 + dx
        lean = dx * 0.25
        pts = [(bx - 3.2, SILL_Y - 26), (bx - 3.6 + lean * 0.3, SILL_Y - 26 - h * 0.5), (bx + lean, SILL_Y - 26 - h),
               (bx + 3.6 + lean * 0.3, SILL_Y - 26 - h * 0.5), (bx + 3.2, SILL_Y - 26)]
        p.shape(pts, c["snake"], line=c["snake_edge"], w=0.8, it=2)
        for k in range(3, int(h / 9)):
            y = SILL_Y - 26 - k * 9
            hw = 2.6 * (1 - k * 9 / h)
            xm = bx + lean * (k * 9 / h)
            p.line([(xm - hw, y + 1.4), (xm, y - 0.4), (xm + hw, y + 1.4)], c["snake_band"], 0.9, it=0)
    _pot(p, 20, SILL_Y - 28, SILL_Y, 32, 26, c["cream_pot"], c["cream_rim"], ink, rim_h=5)

    # --- right: the hanging string-of-hearts
    hx, hy = VINE_POT
    for cx in (-12, 0, 12):
        p.line([(hx, -2), (hx + cx, hy - 4)], c["cord"], 0.7, it=0)
    p.oval(hx - 2, hy - 30, hx + 2, hy - 26, None, line=c["cord"], w=0.6)
    rng = random.Random(4)
    vines = [(-11, 112, -9), (-5, 150, 4), (2, 128, -5), (8, 168, 6), (12, 98, 3)]
    for vx, length, drift in vines:
        pts = []
        for k in range(16):
            u = k / 15
            pts.append((hx + vx + drift * u + 2.2 * math.sin(u * 6 + vx), hy + 4 + length * u))
        p.line(pts, c["hearts_vine"], 0.6, it=1)
        for k in range(1, 15):
            x, y = pts[k]
            side = 1 if k % 2 else -1
            lx, ly = x + side * 3.0, y + 1.4
            rot = side * 0.5 + rng.uniform(-0.2, 0.2)
            p.shape(_heart_pts(lx, ly, 5.2, 24, rot), c["hearts"], line=ink, w=0.45, it=0)
            p.oval(lx - 0.8, ly - 0.9, lx + 0.8, ly + 0.7, c["hearts_mark"], line=None)
    _pot(p, hx, hy - 4, hy + 18, 30, 22, c["cream_pot"], c["cream_rim"], ink, rim_h=5)
    for cx in (-9, 0, 9):                                     # the cords cross the pot, macrame-style
        p.line([(hx + cx * 0.9, hy + 1), (hx + cx * 0.6, hy + 17)], c["cord"], 0.6, it=0)

    # tulips in a jar
    jx = 366
    for (tx, ty), lean in zip(TULIP_TOPS, (-6, 0, 6)):
        p.line(_quad((jx + lean * 0.3, SILL_Y - 18), (jx + lean * 0.6, ty + 30), (tx, ty + 10)), c["stem"], 1.4, it=0)
    _strip(p, _quad((jx - 2, SILL_Y - 16), (jx - 12, SILL_Y - 40), (jx - 18, SILL_Y - 54)), 3.4, c["leaf2"], ink)
    _strip(p, _quad((jx + 3, SILL_Y - 16), (jx + 12, SILL_Y - 36), (jx + 16, SILL_Y - 50)), 3.2, c["leaf2"], ink)
    for (tx, ty) in TULIP_TOPS:
        _tulip_cup(p, tx, ty, c, ink)
    p.shape([(jx - 11, SILL_Y - 34), (jx + 11, SILL_Y - 34), (jx + 12, SILL_Y - 2), (jx + 10, SILL_Y),
             (jx - 10, SILL_Y), (jx - 12, SILL_Y - 2)], c["glass"] + (190,), line=ink, w=0.7, it=1)
    p.shape([(jx - 11, SILL_Y - 18), (jx + 11, SILL_Y - 18), (jx + 12, SILL_Y - 2), (jx + 10, SILL_Y),
             (jx - 10, SILL_Y), (jx - 12, SILL_Y - 2)], c["water"] + (200,), line=None, it=1)
    p.box(jx - 12, SILL_Y - 37, jx + 12, SILL_Y - 33, c["glass"], w=0.7, r=1)
    p.line([(jx - 7, SILL_Y - 30), (jx - 7, SILL_Y - 8)], (255, 255, 255, 120), 1.2, it=0)

    # spider plant, with a runner and a baby hanging over the front of the sill
    sx = 414
    runner = _quad((sx + 6, SILL_Y - 32), (sx + 36, SILL_Y - 44), (sx + 30, SILL_Y + 8))
    p.line(runner, c["stem"], 0.8, it=0)
    bx, by = runner[-1]
    for ang, ln in ((-60, 8), (-20, 10), (20, 9), (60, 7), (-100, 6), (100, 6)):
        a = math.radians(ang)
        _strip(p, _quad((bx, by), (bx + math.sin(a) * ln * 0.6, by - ln * 0.5), (bx + math.sin(a) * ln, by - math.cos(a) * ln * 0.4 + 3)),
               1.3, c["spider"], ink, w=0.45)
    leaves = [(-70, 30, 30), (-48, 38, 22), (-26, 42, 14), (-8, 40, 10), (10, 44, 12), (28, 40, 16),
              (48, 36, 22), (70, 30, 28), (-36, 30, 30), (38, 32, 30)]
    for ang, ln, droop in leaves:
        a = math.radians(ang)
        b = (sx, SILL_Y - 30)
        m = (sx + math.sin(a) * ln * 0.6, SILL_Y - 30 - math.cos(a) * ln * 0.9)
        e = (sx + math.sin(a) * ln * 1.15, SILL_Y - 30 - math.cos(a) * ln * 0.9 + droop)
        _strip(p, _quad(b, m, e, 12), 2.6, c["spider"], ink, stripe=c["spider_stripe"], w=0.55)
    _pot(p, sx, SILL_Y - 30, SILL_Y, 40, 30, c["pot"], c["pot_rim"], ink, rim_h=6)

    # the little handprint pot with a succulent
    px = 456
    for ring, (n, r) in enumerate(((9, 9.5), (7, 6.5), (5, 3.6))):
        for k in range(n):
            a = k / n * 2 * math.pi + ring * 0.4
            tip = (px + math.cos(a) * r * 1.25, SILL_Y - 29 - abs(math.sin(a)) * r * 0.45 - (2 - ring) * 0.2)
            p.shape([(px + math.cos(a + 0.5) * r * 0.35, SILL_Y - 26), tip, (px + math.cos(a - 0.5) * r * 0.35, SILL_Y - 26)],
                    c["succ"], line=ink, w=0.45, it=1)
            p.oval(tip[0] - 0.8, tip[1] - 0.8, tip[0] + 0.8, tip[1] + 0.8, c["succ_tip"], line=None)
    _pot(p, px, SILL_Y - 26, SILL_Y, 32, 26, c["cream_pot"], c["cream_rim"], ink, rim_h=5)
    hx2, hy2, hs = px + 1, SILL_Y - 9, 1.3                         # Millie's handprint
    p.oval(hx2 - 3 * hs, hy2 - 2.4 * hs, hx2 + 3 * hs, hy2 + 3.2 * hs, c["hand"], line=None)
    for fx, fy, ln in ((-2.4, -2, 3.0), (-0.8, -2.6, 3.6), (0.8, -2.6, 3.6), (2.3, -2.1, 3.0)):
        p.line([(hx2 + fx * hs, hy2 + fy * hs), (hx2 + fx * 1.15 * hs, hy2 + (fy - ln) * hs)], c["hand"], 1.5 * hs, it=0)
    p.line([(hx2 - 2.8 * hs, hy2 + 0.6 * hs), (hx2 - 5 * hs, hy2 - 1.2 * hs)], c["hand"], 1.5 * hs, it=0)

    return p.out(scale=SCALE)


# ---------------------------------------------------------------------------
# Fairy lights twinkling (night, clock face only - never asks for full speed)
# ---------------------------------------------------------------------------
_sprite_cache = {}


def _bulb_glow(level):
    key = ("bulb", level)
    if key not in _sprite_cache:
        p = Pen(40, 40)
        p.glow(20, 21, 6 + level * 1.5, (255, 196, 120), 60 + level * 40)
        p.oval(17.8, 18.6, 22.2, 23.6, (255, 240, 200), line=None)
        _sprite_cache[key] = p.out()
    return _sprite_cache[key]


class Twinkle:
    def __init__(self):
        self.state = {}

    def draw(self, frame, night, now):
        if not night or not _state.on_face:
            return
        for i, (x, y) in enumerate(_light_positions()):
            lvl, until = self.state.get(i, (0, 0.0))
            if now >= until:
                r = _rng.random()
                lvl = 2 if r < 0.12 else 1 if r < 0.4 else 0
                self.state[i] = (lvl, now + _rng.uniform(0.6, 2.4))
            if lvl:
                spr = _bulb_glow(lvl)
                frame.paste(spr, (int(round(x - 20)), int(round(y - 20))), spr)


# ---------------------------------------------------------------------------
# Hummingbird (day): darts in, sips from each tulip, zips away.
# An Anna's hummingbird - green back, rose-magenta head.
# ---------------------------------------------------------------------------
HB_K = 1.45                     # drawn on a 30x20 grid, shown this much bigger
HB_W, HB_H = int(30 * HB_K), int(20 * HB_K)


def _hummingbird(facing_left, wing):
    key = ("hb", facing_left, wing)
    if key in _sprite_cache:
        return _sprite_cache[key]
    ink = (30, 30, 34)
    p = Pen(30, 20, ink=ink)
    # drawn facing left: beak at the left
    p.shape([(20, 10), (28, 13.5), (27, 15.5), (19.5, 12.5)], (54, 104, 84), w=0.5, it=1)        # tail
    p.shape([(9, 8.5), (14, 6.6), (21, 8.6), (22, 11.6), (16, 13.8), (10.5, 12.6)], (88, 156, 112), w=0.6, it=2)  # body
    p.shape([(12, 11.5), (17, 12.6), (14, 14)], (226, 230, 214), line=None, it=1)                # pale belly
    p.oval(6.4, 5.2, 12.6, 11.2, (204, 44, 110), w=0.6)                                          # rose head
    p.oval(8.6, 6.8, 10.2, 8.4, (20, 20, 24), line=None)
    p.oval(8.9, 7.0, 9.5, 7.6, (255, 255, 255), line=None)
    p.line([(6.8, 8.6), (0.5, 9.6)], (30, 30, 34), 0.8, it=0)                                   # beak
    if wing == 0:
        p.shape([(14, 8), (17, 0.6), (21.5, 1.2), (17.5, 8.4)], (220, 232, 236, 170), line=(120, 140, 150), w=0.4, it=1)
    else:
        p.shape([(14, 9), (19, 15.8), (23, 16.6), (17.5, 10)], (220, 232, 236, 170), line=(120, 140, 150), w=0.4, it=1)
    spr = p.out(scale=HB_K)
    if not facing_left:
        spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
    _sprite_cache[key] = spr
    return spr


def _ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


class Hummingbird:
    DART = 0.55             # seconds to dart between spots
    SIP = 1.6               # seconds at each flower

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*HUMMINGBIRD_EVERY)
        self.path = []

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night, other_active=False):
        if self.t0 is not None or now < self.next_at:
            return
        if night or other_active:
            self.next_at = now + 25
            return
        self.t0 = now
        # (x, y) are the bill's tip: in from the right, a sip at each tulip, a pause
        # to hover and look around, then off up and away to the right
        cups = sorted(TULIP_TOPS, key=lambda t: -t[0])
        sips = [(cx + 6, cy + 5) for cx, cy in cups]
        _rng.shuffle(sips)
        self.path = [((WIDTH + 30, 150), 0.0)]
        for s in sips:
            self.path += [(s, self.DART), (s, self.SIP)]
        self.path += [((408, 170), self.DART), ((408, 170), 1.2), ((WIDTH + 30, 90), 0.8)]

    def _where(self, e):
        t = 0.0
        prev = self.path[0][0]
        for pos, dur in self.path[1:]:
            if e <= t + dur:
                u = (e - t) / dur if dur else 1.0
                if pos == prev:
                    return pos[0], pos[1] + 1.2 * math.sin(e * 9), False
                k = _ease(u)
                return prev[0] + (pos[0] - prev[0]) * k, prev[1] + (pos[1] - prev[1]) * k, pos[0] > prev[0]
            t += dur
            prev = pos
        return None

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        w = self._where(now - self.t0)
        if w is None:
            self.t0 = None
            self.next_at = now + _rng.uniform(*HUMMINGBIRD_EVERY)
            return
        x, y, going_right = w
        spr = _hummingbird(not going_right, int(now * 30) % 2)
        # the sprite's bill tip is at its left edge (or right, flipped)
        ox = x - 0.5 * HB_K if not going_right else x - HB_W + 0.5 * HB_K
        frame.paste(spr, (int(round(ox)), int(round(y - 9.6 * HB_K))), spr)


# ---------------------------------------------------------------------------
# Butterfly (day): flutters in, lands on the big monstera leaf, opens and
# closes its wings a while, flutters off.
# ---------------------------------------------------------------------------
BF = 26
BF_STEPS = 4      # wing opening, 0 = edge-on .. 3 = wide open


def _butterfly(step):
    key = ("bf", step)
    if key in _sprite_cache:
        return _sprite_cache[key]
    ink = (54, 30, 44)
    big = Pen(22, 22, ink=ink)              # drawn on a 22-px grid, shown at BF
    c = 11
    for sgn in (-1, 1):
        big.shape([(c, c - 1), (c + sgn * 4, c - 8.5), (c + sgn * 9.5, c - 8), (c + sgn * 9, c - 2.5), (c + sgn * 1.2, c + 0.5)],
                  (240, 146, 186), w=0.6, it=2)
        big.shape([(c, c + 0.5), (c + sgn * 7, c + 1.5), (c + sgn * 6.5, c + 6.5), (c + sgn * 2.4, c + 7.2)],
                  (218, 110, 162), w=0.6, it=2)
        big.oval(c + sgn * 5.6 - 1.3, c - 5.2 - 1.3, c + sgn * 5.6 + 1.3, c - 5.2 + 1.3, (255, 230, 236), line=None)
        big.oval(c + sgn * 4.2 - 0.8, c + 3.6 - 0.8, c + sgn * 4.2 + 0.8, c + 3.6 + 0.8, (120, 50, 90), line=None)
    wings = big.out(scale=BF / 22)
    width = [0.12, 0.42, 0.72, 1.0][step]
    ww = max(2, int(round(BF * width)))
    squash = wings.resize((ww, BF), Image.LANCZOS)
    im = Image.new("RGBA", (BF, BF), (0, 0, 0, 0))
    im.alpha_composite(squash, ((BF - ww) // 2, 0))
    body = Pen(22, 22, ink=ink)
    body.oval(c - 1.1, c - 6, c + 1.1, c + 6, (70, 40, 52), line=None)
    body.line([(c - 0.4, c - 5.6), (c - 2.6, c - 9.6)], (70, 40, 52), 0.5, it=0)
    body.line([(c + 0.4, c - 5.6), (c + 2.6, c - 9.6)], (70, 40, 52), 0.5, it=0)
    im.alpha_composite(body.out(scale=BF / 22))
    _sprite_cache[key] = im
    return im


class Butterfly:
    FLY_IN = 6.0
    FLY_OUT = 5.0

    def __init__(self):
        self.t0 = None
        self.stay = 10.0
        self.next_at = time.time() + _rng.uniform(*BUTTERFLY_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night, other_active=False):
        if self.t0 is not None or now < self.next_at:
            return
        if night or other_active:
            self.next_at = now + 25
            return
        self.t0 = now
        self.stay = _rng.uniform(8, 16)

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        px, py = LEAF_PERCH
        if e < self.FLY_IN:
            u = e / self.FLY_IN
            k = 1 - (1 - u) ** 2
            x = -16 + (px + 16) * k + 10 * math.sin(u * 7.5) * (1 - u)
            y = 34 + (py - 34) * k - 14 * math.sin(u * math.pi) + 5 * math.sin(u * 13) * (1 - u)
            step = int(now * 14) % 6
            step = (3, 2, 1, 0, 1, 2)[step]
        elif e < self.FLY_IN + self.stay:
            x, y = px, py
            k = e - self.FLY_IN
            # perched: wings slowly fold up and open out again
            ph = (k * 0.7) % 3.0
            step = 3 if ph < 1.6 else (2, 1, 0, 0, 1, 2)[min(5, int((ph - 1.6) / 1.4 * 6))]
        elif e < self.FLY_IN + self.stay + self.FLY_OUT:
            u = (e - self.FLY_IN - self.stay) / self.FLY_OUT
            k = u * u
            x = px + (-30 - px) * k + 9 * math.sin(u * 8)
            y = py - 130 * k - 8 * math.sin(u * 11)
            step = (3, 2, 1, 0, 1, 2)[int(now * 14) % 6]
        else:
            self.t0 = None
            self.next_at = now + _rng.uniform(*BUTTERFLY_EVERY)
            return
        spr = _butterfly(step)
        frame.paste(spr, (int(round(x - BF / 2)), int(round(y - BF / 2))), spr)


# ---------------------------------------------------------------------------
# Fireflies (night): a few drift around the plants, blinking.
# ---------------------------------------------------------------------------
def _firefly(level):
    key = ("ff", level)
    if key not in _sprite_cache:
        p = Pen(32, 32)
        if level:
            p.glow(16, 16, 3 + level * 2.2, (214, 255, 140), 70 + level * 55)
        p.oval(15, 15, 17, 17, (240, 255, 190) if level else (120, 130, 90), line=None)
        _sprite_cache[key] = p.out()
    return _sprite_cache[key]


class Fireflies:
    SECONDS = 26.0
    ZONES = ((10, 150, 140, 270), (330, 150, 470, 270), (150, 214, 330, 262))

    def __init__(self):
        self.t0 = None
        self.flies = []
        self.next_at = time.time() + _rng.uniform(*FIREFLIES_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night):
        if self.t0 is not None or now < self.next_at:
            return
        if not night:
            self.next_at = now + 30
            return
        self.t0 = now
        self.flies = []
        for i in range(8):
            x0, y0, x1, y1 = self.ZONES[i % 3 if i < 6 else 2]
            self.flies.append(dict(x=_rng.uniform(x0, x1), y=_rng.uniform(y0, y1), ax=_rng.uniform(8, 22), ay=_rng.uniform(6, 14),
                                   fx=_rng.uniform(0.12, 0.3), fy=_rng.uniform(0.15, 0.35), ph=_rng.uniform(0, 6.3),
                                   blink=_rng.uniform(2.2, 4.0), off=_rng.uniform(0, 4), delay=_rng.uniform(0, 5)))

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS + 5:
            self.t0 = None
            self.next_at = now + _rng.uniform(*FIREFLIES_EVERY)
            return
        for f in self.flies:
            k = e - f["delay"]
            if k < 0 or k > self.SECONDS:
                continue
            x = f["x"] + f["ax"] * math.sin(k * f["fx"] * 6.28 + f["ph"])
            y = f["y"] + f["ay"] * math.sin(k * f["fy"] * 6.28 + f["ph"] * 1.7) - k * 0.6
            b = ((k + f["off"]) % f["blink"]) / f["blink"]
            lvl = 2 if b < 0.18 else 1 if b < 0.34 else 0
            if min(k, self.SECONDS - k) < 1.0:                   # ease in and out
                lvl = min(lvl, 1)
            spr = _firefly(lvl)
            frame.paste(spr, (int(x) - 16, int(y) - 16), spr)


# ---------------------------------------------------------------------------
# Hearts: a few little leaves come loose from the string-of-hearts and
# flutter down.
# ---------------------------------------------------------------------------
HEART_STEPS = 10


def _falling_heart(step, night):
    key = ("heart", step, night)
    if key not in _sprite_cache:
        c = _pal(night)
        p = Pen(12, 12, ink=INK[night])
        p.shape(_heart_pts(6, 6, 6.2, 24, step / HEART_STEPS * 2 * math.pi), c["hearts"], w=0.45, it=0)
        p.oval(5.2, 5.0, 6.8, 6.6, c["hearts_mark"], line=None)
        _sprite_cache[key] = p.out()
    return _sprite_cache[key]


class Hearts:
    SECONDS = 9.0

    def __init__(self):
        self.t0 = None
        self.leaves = []
        self.next_at = time.time() + _rng.uniform(*HEARTS_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is not None or now < self.next_at:
            return
        self.t0 = now
        hx, hy = VINE_POT
        self.leaves = [dict(x=hx + _rng.uniform(-14, 14), y=hy + _rng.uniform(40, 130), delay=_rng.uniform(0, 3.5),
                            sway=_rng.uniform(6, 12), ph=_rng.uniform(0, 6.3), vx=_rng.uniform(-14, -5),
                            spin=_rng.uniform(1.0, 2.2) * _rng.choice((-1, 1))) for _ in range(4)]

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS + 4:
            self.t0 = None
            self.next_at = now + _rng.uniform(*HEARTS_EVERY)
            return
        for lf in self.leaves:
            k = e - lf["delay"]
            if k < 0 or k > self.SECONDS:
                continue
            y = lf["y"] + k * (SILL_Y + 20 - lf["y"]) / self.SECONDS
            x = lf["x"] + lf["vx"] * k + lf["sway"] * math.sin(k * 1.8 + lf["ph"])
            spr = _falling_heart(int(k * lf["spin"] * 3) % HEART_STEPS, bool(night))
            frame.paste(spr, (int(x) - 6, int(y) - 6), spr)


# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "mothersday"
active = mothersday_active
LAMP = "soft"


def boot_touch(decor, at, night_mode):
    """Fireflies at night; by day, the hummingbird."""
    if night_mode:
        decor.fireflies.next_at = at
    else:
        decor.hummingbird.next_at = at


class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.gust = Gust([("petal", (240, 128, 164)), ("petal", (250, 196, 210)), ("petal", (226, 96, 140)), ("heart", (118, 150, 118))])      # blows across the screen - and the one thing over album art
        self.twinkle = Twinkle()
        self.hummingbird = Hummingbird()
        self.butterfly = Butterfly()
        self.fireflies = Fireflies()
        self.hearts = Hearts()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        night = bool(night_mode)
        self.twinkle.draw(frame, night, now)
        self.hearts.maybe_start(now)
        self.hearts.draw(frame, night, now)
        self.fireflies.maybe_start(now, night)
        self.fireflies.draw(frame, night, now)
        self.butterfly.maybe_start(now, night, other_active=self.hummingbird.active())
        self.butterfly.draw(frame, night, now)
        self.hummingbird.maybe_start(now, night, other_active=self.butterfly.active())
        self.hummingbird.draw(frame, night, now)
        self.gust.maybe_start(now)
        self.gust.draw(frame, night, now)


def draw_pointer(poly, seg, circle):
    """A monstera leaf on its stem: the stem's end points at the scale, the
    leaf above it. Pointer space: tip at (0, 0), pointing along +x (so 'up'
    on screen is -x). The leaf is built from separate lobes - the gaps
    between them are its splits."""
    STEM = (84, 132, 74)
    LEAF = (70, 140, 84)
    VEIN = (40, 96, 56)
    OUT = (30, 54, 36)
    seg([(0, 0), (-13, 0)], OUT, 2.4)
    seg([(0, 0), (-13, 0)], STEM, 1.3)
    # leaf from x=-12 (base) to x=-34 (tip); lobes on each side separated by gaps
    lobes = []
    for sgn in (-1, 1):
        lobes.append([(-12.5, 0), (-11.5, sgn * 4.6), (-13.5, sgn * 7.4), (-17.2, sgn * 7.8), (-17.4, sgn * 0.8)])
        lobes.append([(-18.6, sgn * 0.8), (-18.4, sgn * 8.0), (-22.6, sgn * 7.6), (-23.2, sgn * 0.8)])
        lobes.append([(-24.4, sgn * 0.8), (-24.2, sgn * 7.0), (-28.2, sgn * 5.6), (-28.8, sgn * 0.8)])
    tip = [(-29.8, -4.6), (-33.6, -2.2), (-34.6, 0), (-33.6, 2.2), (-29.8, 4.6), (-29.6, 0)]
    for lb in lobes + [tip]:
        seg(lb + [lb[0]], OUT, 1.4)
    for lb in lobes + [tip]:
        poly(lb, LEAF)
    seg([(-12, 0), (-34, 0)], VEIN, 0.9)
