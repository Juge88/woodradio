"""Valentine's Day - the carved oak.

A fresh build (none of the old banner/candle/heart-burst art): the face goes
wine-dark with blush text at night, blush-cream by day, and a big old oak
stands behind the gauge with "A+K" carved in a heart on its trunk (glowing softly at night), a rope
swing on its low branch, and four paper-heart lanterns hung in the crown
(they glow at night).

Animations (Decor):
  cardinals   a pair flies in now and then, perches on the swing branch
              facing each other for a minute or so, then flies off together
  petals      a little drift of rose petals sways down across the clock
  swing       a breeze catches the rope swing and it sways, settling slowly
  squirrel    a squirrel scampers in, runs up the oak, looks around with a
              flick of its tail, and runs back down and away

The pointer is a long-stemmed red rose.

Shows from two weeks before February 14 through three days after.
"""

import math
import random
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from radio import state as _state
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from themes.base import _in_date_window, _theme_forced

S = SCALE
_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
VALENTINE_MODE = "auto"   # "auto" (Feb 14, 2wk before/3d after) | "on" | "off"

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
CARDINALS_EVERY = (150, 300)      # the cardinals
PETALS_EVERY = (90, 180)          # the petals
SWING_EVERY = (60, 120)           # a breeze sets the swing swaying
SQUIRREL_EVERY = (90, 180)        # a squirrel runs up the oak

LOOK = {
    "night": dict(bg=(26, 8, 14), glow=(76, 22, 36), text=(255, 198, 190), dim=(222, 150, 152)),
    "day": dict(bg=(246, 232, 228), glow=(253, 245, 242), text=(122, 22, 38), dim=(152, 92, 98), logo=(176, 40, 56)),
}
_COLORS = {
    True: dict(trunk=(34, 14, 16), bark=(22, 8, 10), canopy=[(96, 34, 50), (46, 13, 22), (62, 20, 32)],
               ground=(30, 10, 16), ground2=(38, 13, 20), carve_in=(236, 146, 124), carve_line=(20, 8, 8),
               rope=(120, 92, 70), seat=(70, 44, 34)),
    False: dict(trunk=(128, 90, 72), bark=(100, 68, 54), canopy=[(252, 228, 232), (222, 136, 154), (240, 178, 190)],
                ground=(222, 206, 196), ground2=(210, 190, 180), carve_in=(222, 186, 148), carve_line=(84, 52, 40),
                rope=(150, 116, 84), seat=(120, 82, 60)),
}
_FONT_SERIF_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
LANTERNS = [(26, 118), (96, 118), (140, 44), (184, 34)]
HEART = (67, 178, 36)                 # the carved heart: centre x, y, width (screen px)


def valentine_active():
    forced = _theme_forced("valentines")
    if forced is not None:
        return forced
    if VALENTINE_MODE == "on":
        return True
    if VALENTINE_MODE == "off":
        return False
    return _in_date_window(2, 14, days_before=14, days_after=3)


# ---------------------------------------------------------------------------
# The scene (2x layer behind the gauge, built once per look)
# ---------------------------------------------------------------------------
_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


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


def heart_pts(cx, cy, w, n=60):
    """Heart outline centred at (cx, cy), width w (screen px)."""
    pts = []
    for i in range(n):
        t = i / n * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * w / 34, cy + y * w / 34))
    return pts


def ground_y(x):
    xf = x / WIDTH
    return 292 - 10 * math.sin(xf * math.pi * 1.3 + 0.3) - 8 * abs(xf - 0.5)


def _tree(night):
    """Oak: thick trunk with bark lines, limbs, a big clumped crown up and over."""
    c = _COLORS[night]
    s = 4
    im = Image.new("RGBA", (WIDTH * s, HEIGHT * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def poly(pts, col):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,))

    def line(pts, col, w):
        d.line([(x * s, y * s) for x, y in pts], fill=col + (255,), width=max(1, int(w * s)), joint="curve")

    def blob(x, y, r, col):
        d.ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s], fill=col + (255,))

    # trunk: flared base, two main limbs up into the crown, one low limb for the swing
    base = ground_y(66) + 6
    poly([(28, base), (44, base - 26), (46, base - 100), (54, 132), (82, 132), (88, base - 100), (90, base - 26),
          (108, base)], c["trunk"])
    limbs = [
        [(62, 140), (40, 106), (18, 80)],
        [(76, 138), (96, 102), (118, 72), (142, 48)],
        [(68, 140), (72, 100), (80, 66)],
        [(82, 196), (116, 186), (156, 182)],          # the low branch with the swing
    ]
    for pts, w in zip(limbs, (11, 9, 8, 7)):
        line(pts, c["trunk"], w)
    for x0 in (52, 59, 66, 74, 81):                   # bark lines
        line([(x0, base - 4), (x0 + 1.5, base - 60), (x0 - 0.5, 140)], c["bark"], 0.9)
    # the crown: one bold two-tone silhouette built from merged lobes -
    # a big one over the tree, reaching over the top of the clock but never into it
    lobes = [(66, 60, 56), (18, 70, 36), (124, 22, 32), (166, 14, 28), (204, 8, 23), (40, 22, 40),
             (98, 10, 40), (148, -4, 30), (-6, 40, 34), (82, 96, 32), (36, 104, 30), (8, 108, 26), (104, 50, 22)]
    mask = Image.new("L", im.size, 0)
    md = ImageDraw.Draw(mask)
    for x, y, r in lobes:
        md.ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s], fill=255)
    im.paste(Image.new("RGBA", im.size, c["canopy"][1] + (255,)), (0, 0), mask)
    # lighter lobes up and to the left, clipped to the crown - flat two-tone
    hi = Image.new("L", im.size, 0)
    hd = ImageDraw.Draw(hi)
    for x, y, r in lobes:
        hd.ellipse([(x - r * 0.72 - 5) * s, (y - r * 0.72 - 6) * s, (x + r * 0.72 - 5) * s, (y + r * 0.72 - 6) * s],
                   fill=255)
    hi = Image.fromarray(np.minimum(np.asarray(hi), np.asarray(mask)).astype(np.uint8), mode="L")
    im.paste(Image.new("RGBA", im.size, c["canopy"][2] + (255,)), (0, 0), hi)
    d = ImageDraw.Draw(im)
    # blossom flecks scattered in the crown (fixed seed: the same tree every time)
    rng = random.Random(9)
    for _ in range(70):
        x, y = rng.uniform(-10, 230), rng.uniform(-10, 140)
        if mask.getpixel((int(max(0, x) * s), int(max(0, y) * s))) and rng.random() < 0.9:
            blob(x, y, rng.uniform(1.0, 1.8), c["canopy"][0])
    # (the rope swing hangs from the low branch, but it's drawn live - see Swing - so it can sway)
    return im.resize((SW, SH), Image.LANCZOS)


def _heart_layer(night):
    """The carved heart with A+K, on its own layer so it can glow at night."""
    c = _COLORS[night]
    s = 4
    im = Image.new("RGBA", (WIDTH * s, HEIGHT * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def poly(pts, col):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,))

    hx, hy, hw = HEART
    poly(heart_pts(hx, hy, hw), c["carve_line"])
    poly(heart_pts(hx, hy + 0.3, hw - 4), c["carve_in"])
    try:
        f = ImageFont.truetype(_FONT_SERIF_BOLD, int(11 * s))
    except OSError:
        f = ImageFont.load_default()
    txt = "A+K"
    bb = d.textbbox((0, 0), txt, font=f)
    d.text((hx * s - (bb[2] - bb[0]) / 2 - bb[0], (hy - 6.5) * s - bb[1]), txt, font=f, fill=c["carve_line"] + (255,))
    return im.resize((SW, SH), Image.LANCZOS)


def _lantern_sprite(night):
    s = 4
    W, H = 14, 22
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.line([(7 * s, 0), (7 * s, 7 * s)], fill=(60, 40, 36, 255), width=int(0.6 * s))
    body = (255, 110, 120) if night else (214, 60, 78)
    hp = heart_pts(7, 14, 12)
    d.polygon([(x * s, y * s) for x, y in hp], fill=body + (255,), outline=(90, 20, 30, 255), width=int(0.7 * s))
    d.line([(4 * s, 12 * s), (10 * s, 12 * s)], fill=(160, 40, 56, 200), width=int(0.5 * s))
    return im.resize((W, H), Image.LANCZOS)


def _build_scene(night):
    c = _COLORS[night]
    lay = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    # rolling ground, a second soft rise behind on the right
    def rise(x):                                   # eases in from nothing, so there's no step at its left edge
        k = min(1.0, max(0.0, (x - 170) / 190.0))
        return (16 + 10 * math.sin(x / 70.0)) * k * k * (3 - 2 * k)
    pts = [(x, ground_y(x) - rise(x)) for x in range(170, 490, 6)]
    d.polygon([(x * S, y * S) for x, y in pts] + [(490 * S, SH), (170 * S, SH)], fill=c["ground2"] + (255,))
    pts = [(x, ground_y(x)) for x in range(-5, 490, 5)]
    d.polygon([(x * S, y * S) for x, y in pts] + [(490 * S, SH), (-5 * S, SH)], fill=c["ground"] + (255,))
    lay = Image.alpha_composite(lay, _tree(night))
    if night:                                       # the carving glows softly, like the lanterns
        glow_tile(lay, HEART[0] * S, HEART[1] * S, 30 * S, (255, 140, 120), strength=160)
    lay = Image.alpha_composite(lay, _heart_layer(night))
    lan = _lantern_sprite(night)
    lan2 = lan.resize((lan.width * S, lan.height * S), Image.LANCZOS)
    for x, y in LANTERNS:
        if night:
            glow_tile(lay, x * S, (y + 14) * S, 16 * S, (255, 110, 120), strength=110)
        lay.alpha_composite(lan2, (int((x - 7) * S), int(y * S)))
    return lay


# ---------------------------------------------------------------------------
# Cardinals: a pair flies in, perches on the swing branch, then leaves.
# ---------------------------------------------------------------------------
_bird_cache = {}
BIRD_W, BIRD_H = 18, 16


def _cardinal(male, facing_left, wing):
    """wing: 'rest' (folded, perched), 'up' or 'down' (flying)."""
    key = (male, facing_left, wing)
    if key in _bird_cache:
        return _bird_cache[key]
    s = 4
    im = Image.new("RGBA", (BIRD_W * s, BIRD_H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    OUT = (40, 10, 10, 255)
    body = (206, 30, 38) if male else (170, 128, 96)
    wingc = (160, 20, 28) if male else (150, 90, 66)

    def P(pts, col):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,), outline=OUT, width=max(1, int(0.6 * s)))

    P([(12, 9), (17.5, 13.5), (15, 14.5), (10.5, 11)], body)                      # tail
    d.ellipse([4 * s, 5 * s, 13.5 * s, 13 * s], fill=body + (255,), outline=OUT, width=int(0.6 * s))
    P([(4.5, 6.5), (6, 1), (7.8, 3.6), (9.5, 5.5)], body)                         # crest
    d.ellipse([3 * s, 3.5 * s, 9 * s, 9.5 * s], fill=body + (255,), outline=OUT, width=int(0.6 * s))
    d.polygon([(3.2 * s, 5.2 * s), (5.6 * s, 5 * s), (6 * s, 8.4 * s), (3.4 * s, 8.4 * s)],
              fill=(20, 12, 12, 255) if male else (90, 60, 50, 255))            # mask
    d.polygon([(0.6 * s, 6.8 * s), (3.6 * s, 5.8 * s), (3.6 * s, 7.8 * s)], fill=(240, 130, 50, 255))  # beak
    d.ellipse([4.6 * s, 5.4 * s, 5.6 * s, 6.4 * s], fill=(250, 250, 250, 255))    # eye glint
    if wing == "up":
        P([(8, 8), (10.5, 0.5), (14.5, 3.5), (12.5, 8.5)], wingc)
    elif wing == "down":
        P([(8, 8), (13, 12.5), (16, 15.5), (10.5, 11.5)], wingc)
    else:
        P([(8, 8), (13, 8.5), (12, 11.5), (8.5, 11)], wingc)
        for fx in (8, 10):
            d.line([(fx * s, 13 * s), (fx * s, 15.5 * s)], fill=(90, 50, 40, 255), width=int(0.6 * s))
    spr = im.resize((BIRD_W, BIRD_H), Image.LANCZOS)
    if not facing_left:
        spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
    _bird_cache[key] = spr
    return spr


def _branch_top(x):
    """Top edge of the swing branch at x (its centreline runs (82,196)->(116,186), 7px thick)."""
    return 196 + (x - 82) / (116 - 82) * (186 - 196) - 3.2


class Cardinals:
    PERCH = ((96, False), (108, True))        # (x, male) - she's on the left facing right, he faces her
    FLY_IN, FLY_OUT = 3.4, 3.0

    def __init__(self):
        self.t0 = None
        self.stay = 0.0
        self.next_at = time.time() + _rng.uniform(*CARDINALS_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            self.t0 = now
            self.stay = _rng.uniform(45, 100)

    @staticmethod
    def _perch_pos(x):
        return x, _branch_top(x) - 15.2

    @staticmethod
    def _bez(p0, p1, p2, u):
        a, b = (1 - u) ** 2, 2 * (1 - u) * u
        c = u * u
        return a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        e = now - self.t0
        total = self.FLY_IN + self.stay + self.FLY_OUT + 0.6
        if e > total:
            self.t0 = None
            self.next_at = now + _rng.uniform(*CARDINALS_EVERY)
            return
        for i, (px, male) in enumerate(self.PERCH):
            lag = 0.6 if male else 0.0
            tx, ty = self._perch_pos(px)
            flap = "up" if int(now * 8) % 2 == 0 else "down"
            eb = e - lag
            if eb < 0:
                continue
            if eb < self.FLY_IN:                                   # flying in from the right
                u = eb / self.FLY_IN
                u = 1 - (1 - u) ** 2                               # ease out: glides to a stop
                x, y = self._bez((WIDTH + 24 + i * 6, ty - 96), (tx + 150, ty - 80), (tx, ty), u)
                spr = _cardinal(male, True, flap if u < 0.9 else "rest")
            elif eb < self.FLY_IN + self.stay:                     # perched, facing each other
                x, y = tx, ty
                hop = int(eb * 0.9 + i * 0.37) % 7 == 0 and (eb * 0.9 + i * 0.37) % 1 < 0.2
                if hop:
                    y -= 1
                spr = _cardinal(male, male, "rest")
            else:                                                  # off together, up and away to the right
                u = min(1.0, (eb - self.FLY_IN - self.stay) / self.FLY_OUT)
                u = u * u
                x, y = self._bez((tx, ty), (tx + 90, ty - 60), (WIDTH + 30, ty - 130), u)
                spr = _cardinal(male, False, flap)
            frame.paste(spr, (int(round(x - BIRD_W / 2)), int(round(y))), spr)


# ---------------------------------------------------------------------------
# Petals: a drift of rose petals sways down across the clock.
# ---------------------------------------------------------------------------
_petal_cache = {}
PETAL_STEPS = 12


def _petal(step, night):
    key = (step, night)
    if key in _petal_cache:
        return _petal_cache[key]
    s = 4
    im = Image.new("RGBA", (8 * s, 8 * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([1.5 * s, 2.5 * s, 6.5 * s, 5.5 * s], fill=(204, 36, 56, 255))
    d.ellipse([3.5 * s, 3 * s, 6 * s, 4.6 * s], fill=(232, 80, 96, 255))
    im = im.rotate(step * 360.0 / PETAL_STEPS, resample=Image.BICUBIC).resize((8, 8), Image.LANCZOS)
    _petal_cache[key] = im
    return im


class PetalDrift:
    SECONDS = 15.0

    def __init__(self):
        self.t0 = None
        self.petals = []
        self.next_at = time.time() + _rng.uniform(*PETALS_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at:
            self.t0 = now
            self.petals = [dict(x=_rng.uniform(230, 500), delay=_rng.uniform(0, 5.5), sway=_rng.uniform(9, 18),
                                ph=_rng.uniform(0, 6.28), spin=_rng.uniform(0.8, 2.2) * _rng.choice((-1, 1)),
                                vx=_rng.uniform(-22, -8)) for _ in range(7)]

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS + 5.6:
            self.t0 = None
            self.next_at = now + _rng.uniform(*PETALS_EVERY)
            return
        for p in self.petals:
            k = e - p["delay"]
            if k < 0 or k > self.SECONDS:
                continue
            y = -8 + k * (HEIGHT + 16) / self.SECONDS
            x = p["x"] + p["vx"] * k + p["sway"] * math.sin(k * 1.6 + p["ph"])
            spr = _petal(int(k * p["spin"] * 3) % PETAL_STEPS, bool(night_mode))
            frame.paste(spr, (int(x) - 4, int(y) - 4), spr)


# ---------------------------------------------------------------------------
# The rope swing: hangs still, and now and then a breeze sets it swaying.
# Drawn live (on the clock face only) so it can move.
# ---------------------------------------------------------------------------
SWING_PIVOTS = ((130, 184.5), (148, 184.5))
SWING_LEN = 71.5
SWING_STEP = 1.0                  # degrees between the pre-drawn swing positions
_swing_cache = {}


def _swing(step, night):
    """The swing at step * SWING_STEP degrees, on a 72x84 tile whose top-left is (104, 180)."""
    key = (step, night)
    if key in _swing_cache:
        return _swing_cache[key]
    from themes.drawkit import Pen
    c = _COLORS[night]
    a = math.radians(step * SWING_STEP)
    p = Pen(72, 84, ox=104, oy=180, ink=(40, 20, 16) if not night else (10, 4, 6))
    dx, dy = SWING_LEN * math.sin(a), SWING_LEN * math.cos(a)
    ends = []
    for px, py in SWING_PIVOTS:
        ex, ey = px + dx, py + dy
        p.line([(px, py), (ex, ey)], c["rope"], 1.0, it=0)
        ends.append((ex, ey))
    (x0, y0), (x1, y1) = ends
    p.shape([(x0 - 4, y0 - 0.5), (x1 + 4, y1 - 0.5), (x1 + 4, y1 + 3.5), (x0 - 4, y0 + 3.5)], c["seat"], line=None, it=0)
    spr = p.out()
    _swing_cache[key] = spr
    return spr


class Swing:
    SECONDS = 16.0

    def __init__(self):
        self.t0 = None
        self.amp = 0.0
        self.next_at = time.time() + _rng.uniform(*SWING_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            self.t0 = now
            self.amp = _rng.uniform(9, 13) * _rng.choice((-1, 1))

    def draw(self, frame, night_mode, now):
        if not _state.on_face:
            return
        ang = 0.0
        if self.t0 is not None:
            e = now - self.t0
            if e > self.SECONDS:
                self.t0 = None
                self.next_at = now + _rng.uniform(*SWING_EVERY)
            else:
                ramp = min(1.0, e / 1.2)                           # the breeze builds, then lets it go
                ang = self.amp * ramp * math.exp(-max(0.0, e - 1.2) / 5.0) * math.sin(e * 2.6)
        spr = _swing(int(round(ang / SWING_STEP)), bool(night_mode))
        frame.paste(spr, (104, 180), spr)


# ---------------------------------------------------------------------------
# A squirrel: scampers in from the left, runs up the oak, stops below the
# crown to look around (tail flicking), then runs back down and away.
# ---------------------------------------------------------------------------
SQ_CLIMB_X = 84                   # it climbs the right side of the trunk (clear of the carved heart)
SQ_TOP = 150                      # how high it goes
SQ_K = 1.3                        # drawn on a 30x26 grid, shown this much bigger
_sq_cache = {}


def _squirrel(pose, night):
    """Facing right. pose: 0/1 = running strides, 2 = sitting up, 3 = sitting, tail flicked."""
    key = (pose, night)
    if key in _sq_cache:
        return _sq_cache[key]
    from themes.drawkit import Pen
    k = 0.62 if night else 1.0
    dim = lambda c: tuple(int(v * k) for v in c)
    fur, dark, belly = dim((168, 166, 160)), dim((118, 114, 110)), dim((246, 242, 234))   # a grey squirrel - it shows on the bark
    p = Pen(30, 26, ink=(46, 34, 30) if not night else (10, 6, 6))
    if pose in (0, 1):
        stretch = 2.0 if pose else 0.0
        # the big tail, curling up behind
        p.shape([(9, 15), (3, 13), (0.5, 7), (2.5, 2), (7, 0.8), (9.5, 4), (6.5, 6), (7, 10), (11, 13)], fur, it=2)
        p.line([(3, 4), (2.6, 8), (6, 12)], dark, 0.6, it=1)
        p.shape([(9 - stretch * 0.4, 16), (12, 12), (19 + stretch * 0.4, 12), (22 + stretch * 0.5, 15),
                 (19 + stretch * 0.5, 19), (12, 19.5)], fur, it=2)                                      # body
        p.shape([(13, 18.6), (19, 18.2), (17, 19.6)], belly, line=None, it=0)
        p.oval(19.5 + stretch * 0.5, 9.5, 27 + stretch * 0.5, 16, fur, w=0.6)                            # head
        p.shape([(21 + stretch * 0.5, 10.5), (21.5 + stretch * 0.5, 7.2), (23.4 + stretch * 0.5, 10)], fur, w=0.5, it=0)
        p.oval(23.6 + stretch * 0.5, 11.4, 25 + stretch * 0.5, 12.8, (20, 14, 10), line=None)
        legs = ((11, 21, 7 if pose else 14), (19, 21, 25 if pose else 18))
        for lx, ly, fx in legs:
            p.line([(lx, ly - 2), (fx, 23.5)], dark, 1.6, it=0)
    else:
        flick = pose == 3
        if flick:
            p.shape([(12, 18), (6, 17), (4, 12), (5.5, 5), (9, 1), (12, 3), (9.5, 7), (9.5, 12), (13, 15)], fur, it=2)
        else:
            p.shape([(12, 19), (6, 18), (3, 13), (3.5, 7), (7, 3), (10, 5), (7.5, 9), (8.5, 13), (13, 16)], fur, it=2)
        p.shape([(12, 22), (12.5, 13), (16, 8.5), (20, 10), (20.5, 16), (19, 22)], fur, it=2)              # body, upright
        p.shape([(15.5, 13), (19, 13.5), (18.5, 21), (15, 21)], belly, line=None, it=1)
        p.oval(15, 3.5, 23.5, 11, fur, w=0.6)                                                            # head
        p.shape([(16.5, 5), (16.4, 1.2), (18.8, 4.2)], fur, w=0.5, it=0)
        p.oval(19.6, 5.4, 21, 6.8, (20, 14, 10), line=None)
        p.oval(18.4, 11.6, 21.2, 14, dim((150, 96, 60)), w=0.5)                                          # paws (a nut)
        p.line([(13, 22), (20, 22.5)], dark, 1.8, it=0)
    spr = p.out(scale=SQ_K)
    _sq_cache[key] = spr
    return spr


class Squirrel:
    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*SQUIRREL_EVERY)
        self.plan = []

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            if other_active:
                self.next_at = now + 15
                return
            self.t0 = now
            gy = ground_y(SQ_CLIMB_X) + 2
            run_in = (SQ_CLIMB_X + 26) / 110.0
            climb = (gy - SQ_TOP) / 70.0
            # (seconds, kind, from, to) - kind: run / climb / sit
            self.plan = [(run_in, "run", (-26, ground_y(0) + 2), (SQ_CLIMB_X, gy)),
                         (climb, "up", (SQ_CLIMB_X, gy), (SQ_CLIMB_X, SQ_TOP)),
                         (_rng.uniform(3.0, 5.0), "sit", (SQ_CLIMB_X, SQ_TOP), (SQ_CLIMB_X, SQ_TOP)),
                         (climb * 0.8, "down", (SQ_CLIMB_X, SQ_TOP), (SQ_CLIMB_X, gy)),
                         (run_in * 0.9, "back", (SQ_CLIMB_X, gy), (-30, ground_y(0) + 2))]

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        if not _state.on_face:
            self.t0 = None
            self.next_at = now + _rng.uniform(*SQUIRREL_EVERY)
            return
        e = now - self.t0
        night = bool(night_mode)
        for dur, kind, a, b in self.plan:
            if e > dur:
                e -= dur
                continue
            u = e / dur
            x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
            stride = int(now * 12) % 2
            k = SQ_K
            if kind == "run":
                spr = _squirrel(stride, night)
                frame.paste(spr, (int(x - 26 * k), int(y - 24 * k - 2 * stride)), spr)
            elif kind == "back":
                spr = _squirrel(stride, night).transpose(Image.FLIP_LEFT_RIGHT)
                frame.paste(spr, (int(x - 4 * k), int(y - 24 * k - 2 * stride)), spr)
            elif kind == "up":
                spr = _squirrel(stride, night).rotate(90, expand=True)          # head up the trunk
                frame.paste(spr, (int(x - 12 * k), int(y - 26 * k)), spr)
            elif kind == "down":
                spr = _squirrel(stride, night).rotate(-90, expand=True)         # head first, down
                frame.paste(spr, (int(x - 12 * k), int(y - 4 * k)), spr)
            else:
                spr = _squirrel(3 if int(e * 2.5) % 3 == 0 else 2, night)
                frame.paste(spr, (int(x - 14 * k), int(y - 14 * k)), spr)
            return
        self.t0 = None
        self.next_at = now + _rng.uniform(*SQUIRREL_EVERY)


# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "valentines"
active = valentine_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "soft"


def boot_touch(decor, at, night_mode):
    """The cardinals fly in to the branch."""
    decor.cardinals.next_at = at



def _offstage(frame):
    """Where a scene-only piece draws while album art is showing: a hidden
    scratch picture - so a moment that's already running still plays out and
    finishes on time, it just isn't seen over the art."""
    global _OFFSTAGE
    if _state.on_face:
        return frame
    if _OFFSTAGE is None or _OFFSTAGE.size != frame.size:
        _OFFSTAGE = Image.new("RGB", frame.size)
    return _OFFSTAGE


_OFFSTAGE = None


class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.cardinals = Cardinals()
        self.petals = PetalDrift()
        self.gust = self.petals          # the rose petals are Valentine's gust (the one thing over album art)
        self.swing = Swing()
        self.squirrel = Squirrel()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        self.swing.maybe_start(now)
        self.swing.draw(frame, night_mode, now)
        self.squirrel.maybe_start(now)
        self.squirrel.draw(frame, night_mode, now)
        if _state.on_face:                 # they perch on the oak - over album art they'd sit on thin air
            self.cardinals.maybe_start(now, other_active=self.petals.active())
        self.cardinals.draw(_offstage(frame), night_mode, now)
        self.petals.maybe_start(now)
        self.petals.draw(frame, night_mode, now)


def draw_pointer(poly, seg, circle):
    """A long-stemmed red rose standing upright: the stem's end points at the
    scale, the bud at the top. Pointer space: tip at (0, 0), pointing along
    +x (so 'up' on screen is -x)."""
    STEM = (70, 120, 56)
    STEM_D = (40, 74, 34)
    RED = (200, 28, 44)
    RED_D = (140, 14, 28)
    OUT = (54, 10, 16)
    seg([(0, 0), (-24, 0)], STEM_D, 2.4)
    seg([(0, 0), (-24, 0)], STEM, 1.3)
    poly([(-8, 1), (-4.5, 3.6), (-6.6, 1)], STEM_D)                               # thorns
    poly([(-15, -1), (-11.5, -3.6), (-13.6, -1)], STEM_D)
    leaf = [(-11, 0.6), (-14.5, 4.4), (-19.5, 5.2), (-16, 1.4)]
    seg(leaf + [leaf[0]], STEM_D, 0.8)
    poly(leaf, STEM)
    poly([(-24, 0), (-21.6, -3.4), (-25.2, -1.2)], STEM)                          # sepals
    poly([(-24, 0), (-21.6, 3.4), (-25.2, 1.2)], STEM)
    bud = [(-24.4, 0), (-25.2, -3.8), (-29, -4.8), (-33, -3.2), (-34.6, 0), (-33, 3.2), (-29, 4.8), (-25.2, 3.8)]
    seg(bud + [bud[0]], OUT, 1.6)
    poly(bud, RED)
    seg([(-26, -2.6), (-30, -1), (-34, 0.4)], RED_D, 0.8)                         # petal edges
    seg([(-26, 2.6), (-29.5, 1.8), (-32.8, 2.6)], RED_D, 0.8)
