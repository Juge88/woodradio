"""Father's Day - the woodshop.

The face takes on Gwaltney Woodshop's own colours - shop green on cream by
day; at night the shop's dark and the clamp lamp is on, warm cream digits on
dark walnut. Behind the gauge, the shop:

  left    a pegboard: a sourdough bow knife hung up top, a mallet, three
          chisels, a combination square, two F-clamps, and a card pinned up
          with a little pink handprint and DAD on it (from Millie). A clamp
          lamp hangs off the corner, lit at night
  bench   a maple workbench along the bottom: a walnut bowl with a teal
          epoxy ring and a tape measure on the left; on the right a coffee
          mug and a walnut board with a hand plane on it
  right   a Flyers pennant on the wall, and a shelf with an old twin-lens
          camera and two jars of screws

The date line counts down to Father's Day, and on the day reads HAPPY
FATHER'S DAY - DAD.

Animations (Decor, all on the clock face only - they belong to the shop):
  plane      the plane takes a long stroke down the board, a shaving curls up
             out of it and drops on the bench
  tape       the tape measure's blade runs out along the bench and snaps back
  steam      steam curls up off the coffee
  dust       (night) dust drifting down through the lamp light

The pointer is a carpenter's pencil.

Shows from a week before Father's Day (the 3rd Sunday of June) through the
day after.
"""

import datetime
import math
import random
import time

from PIL import Image, ImageDraw, ImageFont

from radio import state as _state
from radio.display import HEIGHT, SCALE, WIDTH
from themes.gust import Gust
from themes.base import _theme_forced
from themes.drawkit import Pen

_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
FATHERSDAY_MODE = "auto"    # "auto" (a week before Father's Day through the day after) | "on" | "off"
DAD_NAME = "DAD"

# How often each animation comes around (seconds, picked at random between the two).
PLANE_EVERY = (45, 90)
TAPE_EVERY = (60, 120)
STEAM_EVERY = (50, 100)
DUST_EVERY = (40, 80)

LOOK = {
    "night": dict(bg=(24, 18, 14), glow=(84, 58, 30), text=(255, 226, 176), dim=(214, 182, 136)),
    "day": dict(bg=(240, 232, 214), glow=(250, 246, 234), text=(34, 70, 50), dim=(102, 112, 90), logo=(44, 92, 62)),
}
INK = {False: (40, 30, 22), True: (10, 7, 5)}

BENCH_Y = 284                     # the bench top
BOARD = (372, 478, BENCH_Y - 8)   # the walnut board on the bench: x0, x1, top
PLANE_REST = 410                  # the plane's left end when it's sitting still
PLANE_K = 1.3                     # drawn on a 48x26 grid, shown this much bigger
PLANE_W, PLANE_H = int(48 * PLANE_K), int(26 * PLANE_K)
MUG = (352, BENCH_Y)              # bottom centre of the mug
TAPE = (104, BENCH_Y)             # bottom-left corner of the tape measure
PENNANT = (376, 66)               # the pennant's top corner at the staff
CLAMP_LAMP = (138, 44)            # mouth of the clamp lamp's shade
_FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _fathers_day(year):
    d = datetime.date(year, 6, 1)
    return d + datetime.timedelta(days=(6 - d.weekday()) % 7 + 14)     # the 3rd Sunday


def fathersday_active():
    forced = _theme_forced("fathersday")
    if forced is not None:
        return forced
    if FATHERSDAY_MODE == "on":
        return True
    if FATHERSDAY_MODE == "off":
        return False
    today = datetime.date.today()
    fd = _fathers_day(today.year)
    return fd - datetime.timedelta(days=7) <= today <= fd + datetime.timedelta(days=1)


def date_line():
    today = datetime.date.today()
    fd = _fathers_day(today.year)
    days = (fd - today).days
    stamp = today.strftime("%b %d").upper()
    if days == 0:
        return ("HAPPY FATHER'S DAY", DAD_NAME)
    if days == 1:
        return (stamp, "FATHER'S DAY TOMORROW")
    if 1 < days <= 7:
        return (stamp, f"{days} DAYS TO FATHER'S DAY")
    if _theme_forced("fathersday"):
        return ("HAPPY FATHER'S DAY", DAD_NAME)       # previewing on the knob, out of season
    return None


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------
_DAY = dict(
    peg=(200, 164, 120), peg_hole=(150, 116, 80), peg_frame=(150, 104, 66),
    walnut=(110, 72, 48), walnut_d=(84, 54, 36), padauk=(204, 96, 52), maple=(232, 206, 160), cherry=(178, 102, 64), purple=(126, 64, 96),
    steel=(196, 202, 208), steel_d=(140, 148, 156), red=(204, 52, 40), handle=(210, 150, 80), beech=(222, 190, 140),
    bench=(226, 196, 146), bench_front=(206, 172, 120), bench_line=(186, 150, 100), bench_shadow=(150, 116, 80),
    epoxy=(40, 170, 170), epoxy_hi=(150, 226, 220), card=(252, 250, 244), hand=(236, 112, 156), crayon=(40, 80, 160),
    lamp=(70, 110, 84), lamp_in=(250, 240, 210), orange=(240, 100, 30), black=(26, 22, 22), white=(250, 248, 244),
    cam=(30, 28, 30), cam_trim=(170, 170, 176), glass=(200, 220, 228), screws=(150, 150, 156), lid=(190, 160, 70),
    mug=(242, 238, 228), mug_rim=(40, 62, 110), coffee=(80, 50, 30), tape=(240, 196, 40), tape_d=(40, 38, 40),
    pencil=(222, 70, 46))


def _night_of(c):
    to = (20, 14, 10)
    return tuple(int(c[i] * 0.58 + to[i] * 0.42) for i in range(3))


_NIGHT = {k: _night_of(v) for k, v in _DAY.items()}
_NIGHT.update(lamp_in=(255, 236, 190), orange=(170, 76, 30), white=(170, 160, 150), epoxy=(30, 120, 124),
              card=(170, 164, 154), hand=(170, 84, 114), mug=(160, 150, 136))


def _pal(night):
    return _NIGHT if night else _DAY


def _font(size):
    try:
        return ImageFont.truetype(_FONT_BOLD, size)
    except OSError:
        return ImageFont.load_default()


def _text(p, x, y, txt, size, col, rot=0.0):
    """Text centred at (x, y) on the pen's 4x layer, optionally rotated."""
    from themes.drawkit import K
    f = _font(int(size * K))
    bb = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), txt, font=f)
    w, h = bb[2] - bb[0] + 8, bb[3] - bb[1] + 8
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((4 - bb[0], 4 - bb[1]), txt, font=f, fill=col + (255,))
    if rot:
        lay = lay.rotate(rot, resample=Image.BICUBIC, expand=True)
    p.im.alpha_composite(lay, (int((x - p.ox) * K - lay.width / 2), int((y - p.oy) * K - lay.height / 2)))
    p.d = ImageDraw.Draw(p.im)


# The bow knife, in its own units: 100 long, the spine along v=0, v measured
# down. A straight laminated arm; at the head a short tab drops down to hold
# the blade's far end; at the heel the wood drops deep with a curved inside
# corner to hold the near end; the handle runs on in line with the spine,
# necks in, and ends in a pointed bulb with a hole through it.
_KNIFE_OUTLINE = [(0.6, 0.8), (6, 0), (86, 0), (90.5, -0.9), (95.5, -0.6), (99.6, 1.8), (101.2, 3.8), (99.4, 6.4),
                  (94.5, 8.8), (89.5, 8.6), (84.5, 7.2), (80, 6.6), (76, 8.6), (73, 11.0), (69.6, 11.8),
                  (68, 10.4), (65.5, 7.6), (61.5, 5.2), (56, 4.2), (8, 4.2), (6.0, 4.8), (5.6, 10.0), (4.8, 11.4),
                  (1.8, 11.6), (0.3, 10.0), (-0.4, 3.2)]
_KNIFE_HOLE = (92, 3.9, 2.0)
_KNIFE_STRIPES = ((-1.2, 1.0, "walnut"), (1.0, 1.8, "maple"), (1.8, 2.8, "padauk"), (2.8, 3.4, "maple"),
                  (3.4, 4.6, "walnut"), (4.6, 5.8, "maple"), (5.8, 7.0, "purple"), (7.0, 8.2, "maple"),
                  (8.2, 9.6, "padauk"), (9.6, 12.4, "walnut"))


def _KNIFE_X(u, x0, k):
    return x0 + u * k


def _bow_knife(p, c, ink, x0, y0, k):
    """The bow knife at (x0, y0) = the head end of the spine, k px per unit."""
    from themes.drawkit import K, smooth
    # the blade first - its ends are held inside the wood
    p.box(x0 + 5 * k, y0 + 9.9 * k, x0 + 69 * k, y0 + 11.1 * k, c["steel"], r=0.2, w=0.5)
    for u in range(7, 67, 3):
        p.line([(x0 + u * k, y0 + 11.1 * k), (x0 + (u + 1.5) * k, y0 + 11.8 * k)], c["steel_d"], 0.5, it=0)
    pad = 3
    bx0, by0 = x0 - 1 * k - pad, y0 - 1.5 * k - pad
    bx1, by1 = x0 + 102 * k + pad, y0 + 12.5 * k + pad
    W, H = int((bx1 - bx0) * K), int((by1 - by0) * K)

    def T(u, v):
        return ((x0 + u * k - bx0) * K, (y0 + v * k - by0) * K)

    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    md.polygon([T(u, v) for u, v in smooth(_KNIFE_OUTLINE, 2)], fill=255)
    hu, hv, hr = _KNIFE_HOLE
    md.ellipse([T(hu - hr, hv - hr), T(hu + hr, hv + hr)], fill=0)
    wood = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wood)
    for v0, v1, key in _KNIFE_STRIPES:
        wd.rectangle([T(-2, v0), T(104, v1)], fill=c[key] + (255,))
    from PIL import ImageFilter as _F
    g = max(1, int(0.6 * K))
    ox, oy = int(round((bx0 - p.ox) * K)), int(round((by0 - p.oy) * K))
    # a soft shadow on the pegboard behind it, so the open frame reads
    shadow = mask.filter(_F.MaxFilter(2 * g + 1)).point(lambda v: v * 90 // 255).filter(_F.GaussianBlur(K * 0.6))
    p.im.paste(Image.new("RGBA", (W, H), (40, 26, 14, 255)), (ox + int(1.4 * K), oy + int(1.8 * K)), shadow)
    p.im.paste(Image.new("RGBA", (W, H), ink + (255,)), (ox, oy), mask.filter(_F.MaxFilter(2 * g + 1)))
    p.im.paste(wood, (ox, oy), mask)
    p.d = ImageDraw.Draw(p.im)


# ---------------------------------------------------------------------------
# The scene (2x layer behind the gauge, built once per look)
# ---------------------------------------------------------------------------
_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


def _pegboard(p, c, ink, night):
    x0, y0, x1, y1 = 4, 34, 128, 184
    p.box(x0 - 3, y0 - 3, x1 + 3, y1 + 3, c["peg_frame"], r=1.2)
    p.box(x0, y0, x1, y1, c["peg"], line=None, r=0.4)
    for y in range(int(y0) + 5, int(y1) - 2, 8):
        for x in range(int(x0) + 5, int(x1) - 2, 8):
            p.oval(x - 0.9, y - 0.9, x + 0.9, y + 0.9, c["peg_hole"], line=None)

    def peg(x, y):
        p.line([(x, y), (x + 2.5, y - 2.5)], c["steel_d"], 1.2, it=0)

    # the bow knife (Kevin's own design), hung on the board: one peg through
    # the hole in its bulb handle, one under the arm near the head
    peg(38, 59)
    _bow_knife(p, c, ink, 12, 50, 1.08)
    hx, hy = _KNIFE_X(92, 12, 1.08), 50 + 3.9 * 1.08            # the peg through the handle's hole
    p.oval(hx - 1.1, hy - 1.1, hx + 1.1, hy + 1.1, c["steel_d"], line=None)
    # mallet (head up), three chisels, the combination square
    peg(22, 86); peg(36, 86)
    p.box(26.5, 96, 31.5, 136, c["beech"], r=1.2, w=0.7)
    p.box(16, 84, 42, 98, c["beech"], r=1.4)
    p.line([(16.5, 90), (41.5, 90)], c["peg_frame"], 0.5, it=0)
    for i, x in enumerate((56, 68, 80)):
        peg(x - 4, 84)
        h = (20, 24, 18)[i]
        p.shape([(x - 2.2, 106), (x + 2.2, 106), (x + 1.4, 106 + h), (x - 1.4, 106 + h)], c["steel"], w=0.6, it=0)
        p.box(x - 3, 102, x + 3, 106.5, c["steel_d"], r=0.6, w=0.6)
        p.box(x - 3.8, 84, x + 3.8, 102.5, (c["handle"], c["red"], c["cherry"])[i], r=2.4, w=0.7)
    peg(104, 82)
    p.box(103, 84, 109, 136, c["steel"], r=0.4, w=0.6)
    for k in range(9):
        y = 90 + k * 5.2
        p.line([(103.5, y), (105.5 if k % 2 else 106.8, y)], c["steel_d"], 0.5, it=0)
    p.box(98, 82, 122, 92, c["steel_d"], r=1.2)
    p.oval(113, 85, 117, 89, c["glass"], line=None)
    # Millie's card: a pink handprint and DAD, pinned up
    p.shape([(12, 146), (60, 144), (61, 180), (13, 182)], c["card"], w=0.7, it=0)
    hx, hy = 25, 166
    p.oval(hx - 6, hy - 4.6, hx + 6, hy + 6.4, c["hand"], line=None)
    for fx, fy, ln in ((-4.8, -4, 6), (-1.6, -5.2, 7.2), (1.6, -5.2, 7.2), (4.6, -4.2, 6)):
        p.line([(hx + fx, hy + fy), (hx + fx * 1.15, hy + fy - ln)], c["hand"], 3.0, it=0)
    p.line([(hx - 5.6, hy + 1.2), (hx - 10, hy - 2.4)], c["hand"], 3.0, it=0)
    _text(p, 47, 164, "DAD", 9, c["crayon"], rot=8)
    p.oval(35, 145, 39, 149, c["red"], w=0.5)
    # F-clamps hung on the right of the board
    for k, x in enumerate((78, 102)):
        peg(x, 146)
        p.box(x - 1.2, 146, x + 1.2, 182, c["steel"], r=0.4, w=0.5)
        p.box(x - 1.6, 146, x + 13, 152, c["red"], r=1.0, w=0.6)
        y = 162 + k * 3
        p.box(x - 1.6, y, x + 13, y + 6, c["red"], r=1.0, w=0.6)
        p.line([(x + 10, y + 6), (x + 10, y + 9)], c["steel_d"], 1.0, it=0)
        p.box(x + 7.4, y + 9, x + 12.6, y + 16, c["handle"], r=1.6, w=0.6)
    # the clamp lamp, hung off the board's corner
    lx, ly = CLAMP_LAMP
    p.line([(126, 34), (129, 24), (lx, 24), (lx, ly - 12)], c["steel_d"], 1.2, it=0)
    p.shape([(lx - 9, ly - 1), (lx - 5, ly - 13), (lx + 5, ly - 13), (lx + 9, ly - 1)], c["lamp"], it=1)
    p.oval(lx - 9, ly - 3, lx + 9, ly + 2, c["lamp_in"], w=0.7)
    if night:
        p.glow(lx, ly + 2, 16, (255, 220, 160), 170)
        p.oval(lx - 7, ly - 2.4, lx + 7, ly + 1.4, (255, 250, 230), line=None)


def _build_scene(night):
    c = _pal(night)
    ink = INK[night]
    p = Pen(WIDTH, HEIGHT, ink=ink)

    if night:      # the lamp's light pooling on the wall and bench below it
        for gx, gy, r, a in ((90, 110, 80, 70), (150, 150, 60, 40), (110, 240, 80, 70), (60, 276, 60, 60), (180, 276, 60, 40)):
            p.glow(gx, gy, r, (255, 196, 120), a)

    _pegboard(p, c, ink, night)

    # right wall: the Flyers pennant, the shelf with the camera and screw jars
    # (black felt with orange trim; the team logo on it is Decor's - see Pennant)
    px, py = PENNANT
    p.shape([(px, py), (px + 92, py + 14), (px, py + 28)], c["orange"], it=0)
    p.shape([(px + 2, py + 2.6), (px + 84, py + 14), (px + 2, py + 25.4)], c["black"], line=None, it=0)
    p.box(px - 2, py - 1, px + 6, py + 29, c["orange"], r=0.6, w=0.6)
    p.oval(px - 1, py - 3, px + 3, py + 1, c["steel"], w=0.5)
    sy = 152
    p.box(364, sy, 478, sy + 5, c["walnut"], r=0.6)
    for bx in (376, 466):
        p.shape([(bx - 2, sy + 5), (bx + 2, sy + 5), (bx + 2, sy + 16), (bx - 2, sy + 12)], c["steel_d"], w=0.5, it=0)
    # the twin-lens camera: tall black box, two lenses stacked, hood on top
    cx = 386
    p.box(cx - 13, sy - 40, cx + 13, sy, c["cam"], r=1.6)
    p.box(cx - 11, sy - 46, cx + 11, sy - 39, c["cam"], r=0.8, w=0.6)
    p.box(cx - 11, sy - 40.5, cx + 11, sy - 38, c["cam_trim"], line=None, r=0.4)
    for ly_, r in ((sy - 28, 7.4), (sy - 12, 7.8)):
        p.oval(cx - r, ly_ - r, cx + r, ly_ + r, c["cam_trim"], w=0.7)
        p.oval(cx - r * 0.66, ly_ - r * 0.66, cx + r * 0.66, ly_ + r * 0.66, c["cam"], line=None)
        p.oval(cx - r * 0.38, ly_ - r * 0.38, cx + r * 0.38, ly_ + r * 0.38, (80, 96, 120) if not night else (44, 52, 64), line=None)
        p.oval(cx - r * 0.42, ly_ - r * 0.5, cx - r * 0.1, ly_ - r * 0.18, (220, 230, 240) if not night else (120, 126, 134), line=None)
    p.box(cx + 13, sy - 24, cx + 16, sy - 14, c["cam_trim"], r=0.8, w=0.5)               # focus knob
    for jx in (420, 452):                                            # jars of screws
        p.shape([(jx - 10, sy - 26), (jx + 10, sy - 26), (jx + 11, sy - 2), (jx + 9, sy), (jx - 9, sy), (jx - 11, sy - 2)],
                c["glass"] + (150,), it=1, w=0.7)
        rng = random.Random(jx)
        for _ in range(26):
            x, y = rng.uniform(jx - 8, jx + 8), rng.uniform(sy - 14, sy - 3)
            p.line([(x - 1.4, y), (x + 1.4, y + rng.uniform(-1, 1))], c["screws"], 0.9, it=0)
        p.box(jx - 10.5, sy - 31, jx + 10.5, sy - 25, c["lid"], r=0.8, w=0.6)
        p.line([(jx - 6, sy - 22), (jx - 6, sy - 6)], (255, 255, 255, 110), 1.2, it=0)

    # the workbench: maple top, a front edge of glued-up strips, dark below
    p.box(-6, BENCH_Y, WIDTH + 6, BENCH_Y + 5, c["bench"], r=0.6)
    p.box(-6, BENCH_Y + 5, WIDTH + 6, BENCH_Y + 20, c["bench_front"], r=0.4)
    for x in range(10, WIDTH, 26):
        p.line([(x, BENCH_Y + 5.5), (x, BENCH_Y + 19.5)], c["bench_line"], 0.6, it=0)
    p.box(-6, BENCH_Y + 20, WIDTH + 6, HEIGHT + 6, c["bench_shadow"], line=None, r=0)
    for lx in (26, 454):
        p.box(lx - 9, BENCH_Y + 20, lx + 9, HEIGHT + 6, c["bench_front"], r=0.4)
    for x in range(4, WIDTH, 30):                                   # dog holes along the top
        if not 150 < x < 330:
            p.oval(x - 1.4, BENCH_Y + 1.2, x + 1.4, BENCH_Y + 3.6, c["bench_line"], line=None)

    # walnut bowl with a teal epoxy ring
    bx, bw = 50, 66
    top = BENCH_Y - 30
    bowl = [(bx - bw / 2, top + 2), (bx - bw / 2 + 2, top + 14), (bx - 18, top + 26), (bx - 8, BENCH_Y - 0.5),
            (bx + 8, BENCH_Y - 0.5), (bx + 18, top + 26), (bx + bw / 2 - 2, top + 14), (bx + bw / 2, top + 2)]
    p.shape(bowl, c["walnut"], it=2)
    p.line([(bx - bw / 2 + 0.6, top + 7), (bx - 26, top + 12), (bx, top + 13.6), (bx + 26, top + 12), (bx + bw / 2 - 0.6, top + 7)],
           c["epoxy"], 3.0, it=2)
    p.line([(bx - 20, top + 11.4), (bx - 4, top + 12.6)], c["epoxy_hi"], 0.8, it=1)
    p.oval(bx - bw / 2, top - 1.6, bx + bw / 2, top + 5, c["walnut_d"], w=0.8)
    for k in range(4):                                               # grain
        y = top + 18 + k * 2.6
        p.line([(bx - 16 + k * 2, y), (bx, y + 0.8), (bx + 16 - k * 2, y)], c["walnut_d"], 0.5, it=1)

    # the board the plane works on, and the mug
    x0, x1, by = BOARD
    p.box(x0, by, x1, BENCH_Y + 0.5, c["walnut"], r=0.6)
    for k in range(2):
        p.line([(x0 + 3, by + 3 + k * 2.4), (x0 + 40, by + 2.6 + k * 2.4), (x1 - 3, by + 3.4 + k * 2.4)], c["walnut_d"], 0.5, it=1)
    mx, my = MUG
    p.oval(mx + 7, my - 18, mx + 17, my - 6, None, line=c["mug_rim"], w=2.0)
    p.box(mx - 10, my - 22, mx + 10, my, c["mug"], r=1.8)
    p.box(mx - 10, my - 22, mx + 10, my - 19, c["mug_rim"], line=None, r=0.8)
    p.line([(mx - 9.6, my - 1.4), (mx + 9.6, my - 1.4)], c["mug_rim"], 1.0, it=0)
    return p.out(scale=SCALE)


# ---------------------------------------------------------------------------
# Sprites
# ---------------------------------------------------------------------------
_sprite_cache = {}


def _plane(night):
    """A bench plane, side on, facing left: (sprite, mouth x offset)."""
    key = ("plane", night)
    if key in _sprite_cache:
        return _sprite_cache[key]
    c = _pal(night)
    body, japan = ((48, 50, 58), (30, 32, 38)) if not night else ((30, 30, 36), (20, 20, 24))
    rose = (130, 56, 40) if not night else (72, 34, 26)
    brass = (214, 172, 80) if not night else (120, 98, 50)
    p = Pen(48, 26, ink=INK[night])
    b = 26                                                       # bottom of the sprite = the sole
    p.shape([(1, b - 1), (2, b - 7), (46, b - 7), (47, b - 1)], body, it=0)        # the body and sole
    p.line([(1.5, b - 1.6), (46.5, b - 1.6)], c["steel"], 0.8, it=0)
    p.shape([(10, b - 7), (11.5, b - 12), (13.5, b - 12), (15, b - 7)], body, it=1)  # front knob's boss
    p.shape([(10.5, b - 12), (9.6, b - 15), (11, b - 19), (14, b - 19), (15.4, b - 15), (14.5, b - 12)], rose, w=0.7, it=2)  # knob
    p.shape([(19, b - 7), (27, b - 21), (30, b - 21), (23, b - 7)], c["steel_d"], it=0)  # the iron
    p.shape([(20.5, b - 7.5), (27.5, b - 19.5), (31, b - 17), (25, b - 7.5)], japan, w=0.7, it=1)  # lever cap
    p.oval(25.2, b - 13.8, 27.6, b - 11.4, brass, line=None)
    p.oval(28.6, b - 22.6, 31.4, b - 19.8, brass, w=0.5)                            # adjuster
    p.shape([(31, b - 7), (33.5, b - 17), (36, b - 23), (40, b - 24), (42.5, b - 21), (40, b - 18), (38.2, b - 12),
             (39.5, b - 7)], rose, w=0.8, it=2)                                       # the tote
    p.oval(36.6, b - 20.8, 39.4, b - 18.2, (240, 232, 214) if not night else (90, 84, 76), line=None)
    spr = p.out(scale=PLANE_K)
    _sprite_cache[key] = (spr, 22 * PLANE_K)
    return _sprite_cache[key]


CURL_STEPS = 6
CURL_K = 1.5                      # the shaving is drawn on a 26-px grid, shown this much bigger
CURL_S = int(26 * CURL_K)


def _curl(step, night, rot=0):
    """The shaving, curling up out of the plane's mouth - step 0 (just started) to 5 (a full curl)."""
    key = ("curl", step, night, rot)
    if key in _sprite_cache:
        return _sprite_cache[key]
    col = (238, 214, 168) if not night else (130, 112, 84)
    edge = (190, 150, 100) if not night else (90, 72, 50)
    p = Pen(26, 26, ink=edge)
    turns = 0.25 + step * 0.22
    pts = []
    n = 26
    for i in range(n + 1):
        u = i / n
        a = math.pi * 0.5 + u * turns * 2 * math.pi
        r = 9 * (1 - 0.55 * u)
        pts.append((13 + math.cos(a) * r * 0.9 - 6, 22 - (u * 4) - math.sin(a) * r))
    p.line(pts, edge, 3.4, it=1)
    p.line(pts, col, 2.2, it=1)
    spr = p.out(scale=CURL_K)
    if rot:
        spr = spr.rotate(rot, resample=Image.BICUBIC)
    _sprite_cache[key] = spr
    return spr


def _tape_sprite(night):
    key = ("tape", night)
    if key not in _sprite_cache:
        c = _pal(night)
        p = Pen(22, 20, ink=INK[night])
        p.box(1, 3, 20, 19.5, c["tape"], r=4.2)
        p.oval(5, 6.5, 16, 17.5, c["tape_d"], w=0.6)
        p.oval(8.5, 10, 12.5, 14, c["steel"], line=None)
        p.box(15, 0.5, 19, 4, c["tape_d"], r=0.8, w=0.5)                      # the lock button
        _sprite_cache[key] = p.out()
    return _sprite_cache[key]


def _steam(step):
    """A wisp of steam rising and curling, one of 12 phases."""
    key = ("steam", step)
    if key not in _sprite_cache:
        p = Pen(24, 40)
        for w, off, a in ((1.0, 0.0, 120), (0.8, 2.1, 90)):
            pts = []
            for i in range(14):
                u = i / 13
                x = 12 + off * 2 - 4 + 4.5 * math.sin(u * 5.0 + step / 12 * 2 * math.pi + off) * (0.4 + u)
                pts.append((x, 38 - u * 34))
            for i in range(len(pts) - 1):
                fade = int(a * (1 - i / 13) * min(1.0, i / 3))
                p.line([pts[i], pts[i + 1]], (255, 255, 255, fade), 1.6 * w, it=0)
        _sprite_cache[key] = p.out()
    return _sprite_cache[key]


def _mote(level):
    key = ("mote", level)
    if key not in _sprite_cache:
        p = Pen(8, 8)
        p.glow(4, 4, 2.4, (255, 224, 170), 60 + level * 40)
        p.oval(3.4, 3.4, 4.6, 4.6, (255, 236, 200, 150 + level * 50), line=None)
        _sprite_cache[key] = p.out()
    return _sprite_cache[key]


# ---------------------------------------------------------------------------
# The plane: sits on the board; now and then takes a long stroke, a shaving
# curls up out of it, then the plane lifts back and the shaving drops.
# ---------------------------------------------------------------------------
class PlaneStroke:
    STROKE = 1.9          # seconds pushing the plane down the board
    BACK = 1.1            # lifting it back
    REST = 4.5            # the shaving lying on the bench before it's swept off
    TRAVEL = 40           # px

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*PLANE_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            self.t0 = now

    def draw(self, frame, night, now):
        if not _state.on_face:
            if self.t0 is not None:
                self.t0 = None
                self.next_at = now + _rng.uniform(*PLANE_EVERY)
            return
        spr, mouth = _plane(night)
        x, lift = PLANE_REST, 0.0
        curl = None
        if self.t0 is not None:
            e = now - self.t0
            if e < self.STROKE:
                u = e / self.STROKE
                k = u * u * (3 - 2 * u)
                x = PLANE_REST - self.TRAVEL * k
                step = min(CURL_STEPS - 1, int(u * CURL_STEPS))
                curl = (_curl(step, night), x + mouth - 0.3 * CURL_S, BOARD[2] - PLANE_H - 0.55 * CURL_S + 8)
            elif e < self.STROKE + self.BACK:
                u = (e - self.STROKE) / self.BACK
                k = u * u * (3 - 2 * u)
                x = PLANE_REST - self.TRAVEL * (1 - k)
                lift = 3.0 * math.sin(u * math.pi)
                # the shaving tips off the front of the plane and drops on the bench
                fx = PLANE_REST - self.TRAVEL + mouth - 0.3 * CURL_S - u * 30
                y0 = BOARD[2] - PLANE_H - 0.55 * CURL_S + 8
                fy = y0 + (BENCH_Y - 0.85 * CURL_S - y0) * min(1.0, u * 1.4) ** 2
                curl = (_curl(CURL_STEPS - 1, night, rot=int(u * 3) * 30), fx, fy)
            elif e < self.STROKE + self.BACK + self.REST:
                fx = PLANE_REST - self.TRAVEL + mouth - 0.3 * CURL_S - 30
                curl = (_curl(CURL_STEPS - 1, night, rot=90), fx, BENCH_Y - 0.85 * CURL_S)
            else:
                self.t0 = None
                self.next_at = now + _rng.uniform(*PLANE_EVERY)
        frame.paste(spr, (int(round(x)), int(round(BOARD[2] - PLANE_H - lift))), spr)
        if curl is not None:
            im, cx, cy = curl
            frame.paste(im, (int(round(cx)), int(round(cy))), im)


# ---------------------------------------------------------------------------
# The tape measure: its blade runs out along the bench and snaps back.
# ---------------------------------------------------------------------------
class Tape:
    OUT = 1.2
    HOLD = 1.8
    SNAP = 0.35
    REACH = 78

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*TAPE_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            if other_active:
                self.next_at = now + 15
                return
            self.t0 = now

    def draw(self, frame, night, now):
        if not _state.on_face:
            if self.t0 is not None:
                self.t0 = None
                self.next_at = now + _rng.uniform(*TAPE_EVERY)
            return
        c = _pal(night)
        tx, ty = TAPE
        ext, hop = 0.0, 0.0
        if self.t0 is not None:
            e = now - self.t0
            if e < self.OUT:
                u = e / self.OUT
                ext = self.REACH * (1 - (1 - u) ** 2)
            elif e < self.OUT + self.HOLD:
                ext = self.REACH
            elif e < self.OUT + self.HOLD + self.SNAP:
                u = (e - self.OUT - self.HOLD) / self.SNAP
                ext = self.REACH * (1 - u * u)
            elif e < self.OUT + self.HOLD + self.SNAP + 0.3:
                u = (e - self.OUT - self.HOLD - self.SNAP) / 0.3
                hop = 2.5 * math.sin(u * math.pi)
            else:
                self.t0 = None
                self.next_at = now + _rng.uniform(*TAPE_EVERY)
        if ext > 0.5:
            d = ImageDraw.Draw(frame)
            x0 = tx + 1 - ext
            d.rectangle([x0, ty - 3, tx + 2, ty - 1], fill=c["tape"])
            d.line([(x0, ty - 3.2), (tx + 2, ty - 3.2)], fill=INK[night])
            for k in range(int(ext / 6)):
                xx = tx - k * 6
                d.line([(xx, ty - 3), (xx, ty - (1.6 if k % 2 else 2.2))], fill=INK[night])
            d.rectangle([x0 - 1, ty - 5, x0, ty - 1], fill=c["steel_d"])         # the hook on its end
        spr = _tape_sprite(night)
        frame.paste(spr, (int(tx), int(round(ty - 20 - hop))), spr)


# ---------------------------------------------------------------------------
# Steam off the coffee, and (at night) dust drifting through the lamp light
# ---------------------------------------------------------------------------
class Steam:
    SECONDS = 9.0

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*STEAM_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            self.t0 = now

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS or not _state.on_face:
            self.t0 = None
            self.next_at = now + _rng.uniform(*STEAM_EVERY)
            return
        spr = _steam(int(e * 5) % 12)
        k = min(1.0, e / 1.2, (self.SECONDS - e) / 1.5)
        if k < 1.0:
            spr = spr.copy()
            spr.putalpha(spr.getchannel("A").point(lambda v: int(v * k)))
        mx, my = MUG
        frame.paste(spr, (mx - 12, my - 22 - 38), spr)


class Dust:
    SECONDS = 22.0

    def __init__(self):
        self.t0 = None
        self.motes = []
        self.next_at = time.time() + _rng.uniform(*DUST_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night):
        if self.t0 is not None or now < self.next_at:
            return
        if not night or not _state.on_face:
            self.next_at = now + 30
            return
        self.t0 = now
        lx, ly = CLAMP_LAMP
        self.motes = [dict(x=lx + _rng.uniform(-14, 40), y=ly + _rng.uniform(4, 60), vy=_rng.uniform(3, 7),
                           sway=_rng.uniform(2, 6), ph=_rng.uniform(0, 6.3), delay=_rng.uniform(0, 8),
                           life=_rng.uniform(8, 13)) for _ in range(12)]

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS or not night or not _state.on_face:
            self.t0 = None
            self.next_at = now + _rng.uniform(*DUST_EVERY)
            return
        for m in self.motes:
            k = e - m["delay"]
            if k < 0 or k > m["life"]:
                continue
            x = m["x"] + m["sway"] * math.sin(k * 0.7 + m["ph"]) + k * 1.2
            y = m["y"] + k * m["vy"]
            lvl = 1 if (k * 1.3 + m["ph"]) % 3 < 1.2 else 0
            if min(k, m["life"] - k) < 1.5:
                lvl = 0
            spr = _mote(lvl)
            frame.paste(spr, (int(x) - 4, int(y) - 4), spr)


# ---------------------------------------------------------------------------
# The pennant's logo: the real team logo the radio already keeps for game
# nights (radio/nhl.py downloads it once and keeps it on disk). Until it has
# one, the pennant just says FLYERS.
# ---------------------------------------------------------------------------
LOGO_BOX = (19, 14)                # how big the logo can be on the pennant
LOGO_AT = (PENNANT[0] + 18, PENNANT[1] + 14)     # its centre, on a round white felt patch
PATCH_R = 10.8


def _team_logo():
    try:
        from radio import nhl
        return nhl.team_logo()
    except Exception:
        return None


def _warm_logo(im, night):
    """The shop's warm light on the crisp logo, so it sits in the scene: a
    touch less saturated, pulled toward amber, dimmer at night."""
    from PIL import ImageEnhance
    im = im.convert("RGBA")
    r, g, b, a = im.split()
    rgb = ImageEnhance.Color(Image.merge("RGB", (r, g, b))).enhance(0.86)
    tint = (1.0, 0.86, 0.7) if night else (1.0, 0.92, 0.8)
    k = 0.62 if night else 1.0
    rgb = Image.merge("RGB", [ch.point(lambda v, t=t: int(v * (0.74 + 0.26 * t) * k)) for ch, t in zip(rgb.split(), tint)])
    return Image.merge("RGBA", (*rgb.split(), a))


class Pennant:
    def __init__(self):
        self._key = None
        self._spr = None
        self._names = {}

    def _name(self, night):
        """The small FLYERS beside the logo patch."""
        if night not in self._names:
            p = Pen(34, 12)
            _text(p, 17, 6, "FLYERS", 6, _pal(night)["orange"], rot=-4)
            self._names[night] = p.out()
        return self._names[night]

    def draw(self, frame, night):
        if not _state.on_face:
            return
        logo = _team_logo()
        key = (id(logo) if logo is not None else None, night)
        if key != self._key:
            self._key = key
            if logo is not None:
                kf = min(LOGO_BOX[0] / logo.width, LOGO_BOX[1] / logo.height)
                fit = logo.convert("RGBA").resize((max(1, int(logo.width * kf)), max(1, int(logo.height * kf))), Image.LANCZOS)
                # on a round white felt patch: the logo's black wing would vanish on black felt
                S = int(PATCH_R * 2 + 4)
                p = Pen(S, S, ink=INK[night])
                p.oval(2, 2, S - 2, S - 2, (240, 236, 226) if not night else (150, 140, 128), w=0.6)
                patch = p.out()
                lg = _warm_logo(fit, night)
                patch.alpha_composite(lg, ((S - lg.width) // 2, (S - lg.height) // 2))
                self._spr = patch
            else:
                c = _pal(night)
                p = Pen(60, 16)
                _text(p, 30, 8, "FLYERS", 8, c["orange"], rot=-3)
                self._spr = p.out()
        spr = self._spr
        if logo is not None:
            frame.paste(spr, (int(round(LOGO_AT[0] - spr.width / 2)), int(round(LOGO_AT[1] - spr.height / 2))), spr)
            name = self._name(night)
            frame.paste(name, (int(PENNANT[0] + 30), int(PENNANT[1] + 14 - name.height / 2)), name)
        else:
            frame.paste(spr, (int(PENNANT[0] + 36 - 30), int(PENNANT[1] + 14 - 8)), spr)


# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "fathersday"
active = fathersday_active
LAMP = "soft"                     # the boot's dial-lamp style (radio.sequences.LAMP_STYLES)


def boot_touch(decor, at, night_mode):
    """The plane takes a stroke down the board."""
    decor.plane.next_at = at


class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.gust = Gust([("shaving", (238, 214, 168)), ("shaving", (222, 186, 132)), ("shaving", (204, 150, 96))], count=20)      # blows across the screen - and the one thing over album art
        self.dust = Dust()
        self.steam = Steam()
        self.tape = Tape()
        self.plane = PlaneStroke()
        self.pennant = Pennant()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        night = bool(night_mode)
        self.pennant.draw(frame, night)
        self.dust.maybe_start(now, night)
        self.dust.draw(frame, night, now)
        self.steam.maybe_start(now)
        self.steam.draw(frame, night, now)
        self.tape.maybe_start(now, other_active=self.plane.active())
        self.tape.draw(frame, night, now)
        self.plane.maybe_start(now)
        self.plane.draw(frame, night, now)
        self.gust.maybe_start(now)
        self.gust.draw(frame, night, now)


def draw_pointer(poly, seg, circle):
    """A carpenter's pencil, sharpened with a knife: the lead points at the
    scale. Pointer space: tip at (0, 0), pointing along +x (so 'up' on
    screen is -x)."""
    OUT = (40, 22, 16)
    BODY = (222, 70, 46)
    BODY_D = (176, 44, 30)
    WOOD = (232, 196, 140)
    LEAD = (60, 60, 66)
    body = [(-9, -3.6), (-31, -3.6), (-31, 3.6), (-9, 3.6)]
    seg(body + [body[0]], OUT, 1.6)
    poly(body, BODY)
    poly([(-9, 1.2), (-31, 1.2), (-31, 3.6), (-9, 3.6)], BODY_D)
    wood = [(-1.6, -1.1), (-9, -3.6), (-9, 3.6), (-1.6, 1.1)]
    seg(wood + [wood[0]], OUT, 1.4)
    poly(wood, WOOD)
    seg([(-6.5, -2.6), (-8.2, 0), (-6.5, 2.6)], (200, 160, 104), 0.6)               # knife facets
    lead = [(0.4, -0.5), (-2.2, -1.2), (-2.2, 1.2), (0.4, 0.5)]
    poly(lead, LEAD)
