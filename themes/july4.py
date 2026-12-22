"""4th of July - the lake.

A fresh build (none of the old bunting/flags/firework art): a deep navy night
sky (bright blue day) over a still lake. A pine shoreline with a few cabin
lights runs along the far side, a dock with a flag and a red chair sits on
the left, and a rowboat with someone in it floats on the right.

Animations (Decor):
  fireworks   at night, every few minutes the person in the boat launches a
              rocket - it climbs, bursts (a peony, a willow or a ring) high
              over the shore, and the whole show is reflected in the water;
              now and then it's a three-burst finale
  flyover     by day, four blue-and-gold jets cross the sky in a diamond,
              trailing smoke that hangs and drifts off (SMOKE picks white
              or red/white/blue)
  lake life   by day, a speedboat tows a water-skier across the front of
              the lake, she carves over the wake, and the rowboat rocks
              when the wake reaches it
  flag        the dock's flag ripples all the time
  fire pit    at night the fire pit on the dock is lit - flames flicker, its
              light shimmers on the water, and now and then a log settles and
              a burst of sparks goes up
  boat        bobs gently on the water

The pointer is a firework rocket with a lit wick.

Shows from 6 days before July 4 through 2 days after.
"""

import math
import random
import threading
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from radio import state as _state
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from themes.gust import Gust
from themes.base import _in_date_window, _theme_forced

S = SCALE
_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
JULY4_MODE = "auto"   # "auto" (~1 week around July 4) | "on" | "off"

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
FIREWORKS_EVERY = (45, 90)        # a launch (at night)
FINALE_CHANCE = 0.33              # how often a launch is a three-burst finale
FLYOVER_EVERY = (90, 180)         # the jets (by day)
SKIER_EVERY = (60, 120)           # the speedboat and water-skier (by day)
EMBERS_EVERY = (30, 60)           # the fire pit on the dock sends up a burst of sparks (at night)
SMOKE = "tricolor"                # the jets' smoke: "tricolor" (red/white/blue) or "white" (like the real team)

LOOK = {
    "night": dict(bg=(10, 16, 38), glow=(34, 44, 86), text=(248, 236, 208), dim=(186, 180, 170)),
    "day": dict(bg=(222, 234, 244), glow=(244, 249, 253), text=(26, 42, 88), dim=(84, 98, 132), logo=(178, 34, 52)),
}
O = (26, 22, 30)
RED, WHITE, BLUE = (190, 36, 50), (248, 244, 234), (40, 62, 130)
HORIZON = 212
DOCK_Y = 262
FIRE_PIT = (82, DOCK_Y - 7)         # the fire pit on the dock: centre of its bowl's bottom (screen px)
BOAT_POS = (392, 236)
TUBE = (BOAT_POS[0] + 57, BOAT_POS[1] + 20)          # where the rockets leave the boat
S4 = 4


def july4_active():
    forced = _theme_forced("july4")
    if forced is not None:
        return forced
    if JULY4_MODE == "on":
        return True
    if JULY4_MODE == "off":
        return False
    return _in_date_window(7, 4, days_before=6, days_after=2)



# ---------------------------------------------------------------------------
# Drawing helpers (supersampled 4x, then scaled down)
# ---------------------------------------------------------------------------
def _canvas(w=WIDTH, h=HEIGHT):
    im = Image.new("RGBA", (w * S4, h * S4), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def _tools(d):
    def P(pts, col, out=True, w=0.8):
        d.polygon([(x * S4, y * S4) for x, y in pts], fill=(col + (255,)) if len(col) == 3 else col,
                  outline=O + (255,) if out else None, width=int(w * S4) if out else 0)

    def R(x0, y0, x1, y1, col, out=True, w=0.8):
        P([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col, out, w)

    def E(x0, y0, x1, y1, col, out=True, w=0.8):
        d.ellipse([x0 * S4, y0 * S4, x1 * S4, y1 * S4], fill=(col + (255,)) if len(col) == 3 else col,
                  outline=O + (255,) if out else None, width=int(w * S4) if out else 0)

    def L(pts, col, w):
        d.line([(x * S4, y * S4) for x, y in pts], fill=(col + (255,)) if len(col) == 3 else col,
               width=max(1, int(w * S4)), joint="curve")
    return P, R, E, L


def _glow(im, cx, cy, r, col, a=90):
    g = Image.new("L", im.size, 0)
    ImageDraw.Draw(g).ellipse([(cx - r) * S4, (cy - r) * S4, (cx + r) * S4, (cy + r) * S4], fill=a)
    g = g.filter(ImageFilter.GaussianBlur(r * S4 * 0.45))
    lay = Image.new("RGBA", im.size, col + (0,))
    lay.putalpha(g)
    im.alpha_composite(lay)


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
    im, d = _canvas()
    P, R, E, L = _tools(d)
    far = (16, 24, 40) if night else (98, 140, 110)
    far2 = (22, 32, 52) if night else (128, 168, 132)
    water = (14, 26, 56) if night else (104, 160, 204)
    water2 = (22, 38, 74) if night else (140, 188, 222)
    if night:
        rng = random.Random(3)
        for _ in range(60):
            x, y = rng.uniform(0, WIDTH), rng.uniform(4, 150)
            if 130 < x < 350 and 50 < y < 200:
                continue
            r = rng.uniform(0.4, 0.9)
            E(x - r, y - r, x + r, y + r, (220, 224, 240), out=False)
    else:
        for cx, cy, sc in ((418, 44, 1.0), (54, 56, 0.8)):
            for dx, dy, r in ((-20, 4, 11), (-6, -4, 14), (10, -1, 12), (22, 5, 9)):
                E(cx + dx * sc - r * sc, cy + dy * sc - r * sc, cx + dx * sc + r * sc, cy + dy * sc + r * sc,
                  (255, 255, 255), out=False)
    R(-2, HORIZON, WIDTH + 2, HEIGHT + 2, water, out=False)
    rng = random.Random(8)
    for _ in range(70):
        x, y = rng.uniform(0, WIDTH), rng.uniform(HORIZON + 6, HEIGHT)
        w = rng.uniform(6, 22) * (0.5 + (y - HORIZON) / 120)
        L([(x, y), (x + w, y)], water2, 0.9)

    def shore(x):
        xf = x / WIDTH
        return HORIZON - (4 + 30 * abs(xf - 0.5) ** 1.4 * 2)
    pts = [(x, shore(x)) for x in range(-4, WIDTH + 6, 4)]
    P(pts + [(WIDTH + 4, HORIZON + 1), (-4, HORIZON + 1)], far2, out=False)
    rng = random.Random(5)
    x = -6
    while x < WIDTH + 8:
        base = shore(x) + 6
        h = rng.uniform(10, 18) * (0.5 + abs(x / WIDTH - 0.5) * 1.6)
        P([(x, base - h), (x - h * 0.3, base), (x + h * 0.3, base)], far, out=False)
        x += rng.uniform(5, 9)
    R(-2, HORIZON - 3, WIDTH + 2, HORIZON + 1, far, out=False)
    if night:
        for x in (38, 96, 402, 452):
            _glow(im, x, HORIZON - 5, 5, (255, 200, 120), 120)
            d = ImageDraw.Draw(im)
            P, R, E, L = _tools(d)
            R(x - 1.2, HORIZON - 6, x + 1.2, HORIZON - 3.6, (255, 214, 140), out=False)
            L([(x, HORIZON + 3), (x, HORIZON + 12)], (180, 140, 80, 140), 1.0)
    # the dock, lower left, with a chair; the flag on the end post is Decor's (it ripples)
    wood = (54, 42, 38) if night else (150, 110, 80)
    wood_d = (38, 30, 28) if night else (116, 82, 58)
    dy = DOCK_Y
    for px in (6, 42, 78, 112):
        R(px, dy, px + 5, dy + 30, wood_d)
        L([(px + 2.5, dy + 32), (px + 2.5, dy + 44)], wood_d + (110,), 3.6)
    P([(-4, dy - 6), (118, dy - 6), (120, dy + 1), (-4, dy + 1)], wood)
    for px in range(4, 118, 9):
        L([(px, dy - 5.5), (px, dy + 0.5)], wood_d, 0.6)
    R(112, dy - 58, 115, dy - 6, (200, 200, 210) if not night else (120, 124, 140))
    chair = (220, 70, 60) if not night else (110, 44, 44)
    P([(30, dy - 6), (34, dy - 24), (44, dy - 26), (42, dy - 14), (52, dy - 14), (52, dy - 6), (48, dy - 6),
       (48, dy - 11), (38, dy - 11), (36, dy - 6)], chair)
    # the fire pit beside the chair: a steel bowl on short legs with logs in it
    # (its flames are Decor's - lit at night)
    fx, fy = FIRE_PIT
    steel = (70, 70, 78) if not night else (40, 38, 44)
    for lx in (fx - 7, fx + 7):
        L([(lx, fy - 2), (lx + (1.5 if lx > fx else -1.5), dy - 6)], steel, 1.4)
    log = (120, 80, 52) if not night else (54, 36, 28)
    for pts in (((fx - 8, fy - 7), (fx + 5, fy - 10)), ((fx - 4, fy - 10), (fx + 8, fy - 6))):
        L(pts, O, 3.8)
        L(pts, log, 2.6)
    P([(fx - 12, fy - 7), (fx + 12, fy - 7), (fx + 9, fy - 1), (fx - 9, fy - 1)], steel)
    if night:
        _glow(im, fx, fy - 8, 26, (255, 150, 70), 70)
        d = ImageDraw.Draw(im)
        P, R, E, L = _tools(d)
    return im.resize((SW, SH), Image.LANCZOS)


# ---------------------------------------------------------------------------
# Sprites: the boat, the rippling flag
# ---------------------------------------------------------------------------
_sprite_cache = {}


def _boat(night):
    key = ("boat", night)
    if key in _sprite_cache:
        return _sprite_cache[key]
    W, H = 70, 46
    im = Image.new("RGBA", (W * S4, H * S4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P, R, E, L = _tools(d)
    hull = (240, 238, 228) if not night else (120, 124, 140)
    stripe = RED if not night else (120, 30, 40)
    P([(4, 30), (66, 30), (60, 41), (12, 41)], hull)
    L([(6, 33), (64, 33)], stripe, 1.6)
    skin = (236, 186, 150) if not night else (130, 100, 90)
    shirt = BLUE if not night else (40, 50, 90)
    P([(34, 30), (35, 18), (44, 18), (46, 30)], shirt)
    E(35.5, 9.5, 43.5, 18.5, skin)
    P([(34.5, 13), (36, 8.5), (43, 8.5), (44.5, 13)], RED if not night else (110, 30, 40))
    L([(44, 21), (52, 24)], shirt, 2.6)
    E(51, 22.5, 54, 25.5, skin, w=0.6)
    P([(54, 30), (56, 20), (60, 20), (58, 30)], (60, 60, 70) if night else (90, 90, 100))
    spr = im.resize((W, H), Image.LANCZOS)
    refl = spr.transpose(Image.FLIP_TOP_BOTTOM)
    a = np.array(refl)
    a[:, :, 3] = (a[:, :, 3] * 0.35).astype(np.uint8)
    _sprite_cache[key] = (spr, Image.fromarray(a))
    return _sprite_cache[key]


FLAG_FRAMES = 8
FLAG_W, FLAG_H = 30, 18
FLAG_POS = (113, DOCK_Y - 60)          # top-left of the flag sprite (screen px)


def _flag(night, frame):
    key = ("flag", night, frame % FLAG_FRAMES)
    if key in _sprite_cache:
        return _sprite_cache[key]
    red = (150, 30, 44) if night else RED
    white = (206, 204, 196) if night else WHITE
    blue = (34, 50, 104) if night else BLUE
    W, H = FLAG_W + 6, FLAG_H + 8
    im = Image.new("RGBA", (W * S4, H * S4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P, R, E, L = _tools(d)
    ph = frame / FLAG_FRAMES * 2 * math.pi
    ox, oy = 2, 4                       # sprite origin -> flag top-left, so the wave has room above and below
    x, y, w, h = ox, oy, FLAG_W, FLAG_H

    def wv(k):
        return 2.0 * math.sin(k / 8 * 3.2 - ph)
    for i in range(7):
        col = red if i % 2 == 0 else white
        y0 = y + i * h / 7
        pts = [(x + k * w / 8, y0 + wv(k)) for k in range(9)] + \
              [(x + k * w / 8, y0 + h / 7 + wv(k)) for k in range(8, -1, -1)]
        P(pts, col, out=False)
    P([(x, y), (x + w * 0.42, y + wv(3.4)), (x + w * 0.42, y + h * 0.54 + wv(3.4)), (x, y + h * 0.54)], blue, out=False)
    outline = [(x + k * w / 8, y + wv(k)) for k in range(9)] + [(x + k * w / 8, y + h + wv(k)) for k in range(8, -1, -1)]
    L(outline + [outline[0]], O, 0.9)
    _sprite_cache[key] = im.resize((W, H), Image.LANCZOS)
    return _sprite_cache[key]


# ---------------------------------------------------------------------------
# Fireworks (with reflection). Sprites are built lazily, one per animation
# step, and cached.
# ---------------------------------------------------------------------------
COLOURS = [(255, 80, 90), (120, 170, 255), (255, 230, 150), (160, 255, 170), (250, 250, 250), (255, 150, 60)]
SPOTS = [(72, 74, 42), (410, 64, 42), (380, 128, 26), (100, 124, 26), (440, 118, 26), (60, 150, 26)]   # x, y, radius
# Each colour always bursts in the same style, and there are just two sizes, so
# the whole show needs only a small, fixed set of pictures - all drawn ahead of
# time in the background (Decor._warm). Drawing one mid-burst took ~100 ms on
# the Pi, which is what made the bursts stutter as they opened.
FW_STYLE = ("peony", "willow", "ring", "peony", "ring", "willow")
_fw_ready = threading.Event()      # set once every firework picture is drawn
STEPS = 13                 # 0..5 expanding, 6..12 fading
REFLECT_SQUASH = 0.62
RISE = 1.1                 # seconds a rocket climbs
BLOOM = 0.7                # seconds to open
FADE = 2.6


def _burst_sprite(style, col, step, r):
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
    g = g.filter(ImageFilter.GaussianBlur(rr * s * 0.4))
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
    # reflection: flipped, squashed, rippled sideways, dimmed
    flip = spr.transpose(Image.FLIP_TOP_BOTTOM).resize((2 * M, max(1, int(2 * M * REFLECT_SQUASH))), Image.LANCZOS)
    arr = np.array(flip)
    out = np.zeros_like(arr)
    for y in range(arr.shape[0]):
        shift = int(round(2.2 * math.sin(y * 0.55 + step * 0.7) + 1.2 * math.sin(y * 1.7)))
        out[y] = np.roll(arr[y], shift, axis=0)
        if y % 3 == 2:
            out[y, :, 3] = out[y, :, 3] // 3
    out[:, :, 3] = (out[:, :, 3] * 0.55).astype(np.uint8)
    refl = Image.fromarray(out, "RGBA").filter(ImageFilter.GaussianBlur(0.6))
    _sprite_cache[key] = (spr, refl, M)
    return _sprite_cache[key]


class Show:
    def __init__(self):
        self.bursts = []
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*FIREWORKS_EVERY)

    def active(self):
        return bool(self.bursts)

    def maybe_start(self, now, night_mode):
        if self.bursts or now < self.next_at:
            return
        if not night_mode:
            self.next_at = now + 60
            return
        if not _fw_ready.is_set():          # the pictures are still being drawn (first ~10 s) - hold the launch
            self.next_at = now + 1.5
            return
        finale = _rng.random() < FINALE_CHANCE
        spots = _rng.sample(SPOTS, 3 if finale else 1)
        for i, (x, y, r) in enumerate(spots):
            ci = _rng.randrange(len(COLOURS))
            self.bursts.append(dict(t0=now + i * 0.75, x=x, y=y, r=r, col=COLOURS[ci], style=FW_STYLE[ci]))

    def draw(self, frame, now):
        if not self.bursts:
            return
        d = ImageDraw.Draw(frame)
        alive = []
        for b in self.bursts:
            e = now - b["t0"]
            total = RISE + BLOOM + FADE
            if e > total:
                continue
            alive.append(b)
            if e < 0:
                continue
            if e < RISE:
                p = e / RISE
                p2 = 1 - (1 - p) ** 2
                hx = TUBE[0] + (b["x"] - TUBE[0]) * p2
                hy = TUBE[1] + (b["y"] - TUBE[1]) * p2
                if e < 0.25:                                       # muzzle flash
                    d.ellipse([TUBE[0] - 4, TUBE[1] - 4, TUBE[0] + 4, TUBE[1] + 4], fill=(255, 220, 140))
                pts = []
                for k in range(8, -1, -1):
                    q = max(0.0, p - k * 0.03)
                    q2 = 1 - (1 - q) ** 2
                    pts.append((TUBE[0] + (b["x"] - TUBE[0]) * q2, TUBE[1] + (b["y"] - TUBE[1]) * q2))
                for i in range(len(pts) - 1):
                    f = i / len(pts)
                    col = (int(120 + 135 * f), int(90 + 110 * f), int(60 + 60 * f))
                    d.line([pts[i], pts[i + 1]], fill=col, width=1)
                d.ellipse([hx - 1.6, hy - 1.6, hx + 1.6, hy + 1.6], fill=(255, 240, 200))
                continue
            k = e - RISE
            if k < BLOOM:
                step = int(k / BLOOM * 5.999)
            else:
                step = 6 + min(6, int((k - BLOOM) / FADE * 7))
            spr, refl, M = _burst_sprite(b["style"], b["col"], step, b["r"])
            frame.paste(spr, (int(b["x"] - M), int(b["y"] - M)), spr)
            ry = int(HORIZON + (HORIZON - b["y"] - M) * REFLECT_SQUASH)
            if 0 <= ry < HEIGHT and _state.on_face:        # (no lake to reflect in over album art)
                frame.paste(refl, (int(b["x"] - M), ry), refl)
        self.bursts = alive
        if not alive:
            self.next_at = now + _rng.uniform(*FIREWORKS_EVERY)


# ---------------------------------------------------------------------------
# By day: a flyover - four blue-and-gold jets in a tight diamond cross the
# sky trailing smoke that hangs, spreads and drifts off.
# ---------------------------------------------------------------------------
NAVY = (22, 40, 98)
GOLD = (244, 190, 44)
JET_W, JET_H = 38, 16
JET_K = JET_W / 30.0          # the jet is drawn on a 30-unit grid, scaled to JET_W
FORMATION = ((0, 0), (-31, -10), (-31, 10), (-62, 0))       # lead, left wing, right wing, slot
JET_SPEED = 165.0          # px/s
TRAIL_LIFE = 5.5           # seconds a puff of smoke lasts
TRAIL_STEP = 5.0           # px between smoke puffs
FLY_Y0, FLY_Y1 = 41.0, 31.0                                 # the lead's height entering / leaving (a gentle climb)
SMOKE_COLS = {"white": [(246, 247, 250)] * 4,
              "tricolor": [(246, 247, 250), (214, 48, 58), (52, 86, 182), (246, 247, 250)]}
SMOKE_BAND = (4, 96)       # the strip of sky the smoke can reach (screen y)
SMOKE_HALF = 2             # the smoke is drawn at 1/SMOKE_HALF size and scaled up (it's soft; much cheaper)
SMOKE_SHADE = {(246, 247, 250): (168, 182, 204), (214, 48, 58): (150, 30, 40), (52, 86, 182): (30, 50, 120)}


def _jet():
    if "jet" in _sprite_cache:
        return _sprite_cache["jet"]
    k = JET_K
    im = Image.new("RGBA", (JET_W * S4, JET_H * S4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P0, R0, E0, L0 = _tools(d)

    def P(pts, col, out=True, w=0.8):
        P0([(x * k, y * k) for x, y in pts], col, out, w)

    def L(pts, col, w):
        L0([(x * k, y * k) for x, y in pts], col, w * k)
    # twin tails, canted
    P([(2.5, 6.5), (4.5, 0.8), (8.0, 0.8), (9.0, 6.5)], NAVY, w=0.7)
    L([(4.6, 1.3), (7.8, 1.3)], GOLD, 0.9)
    # the far wing, peeking below
    P([(10, 8.2), (18, 8.2), (13.5, 11.6), (8.5, 11.6)], NAVY, w=0.7)
    L([(10.5, 8.6), (17.2, 8.6)], GOLD, 0.6)
    # fuselage, nose to the right
    body = [(1.0, 6.4), (4.0, 5.0), (12.0, 4.4), (20.0, 4.2), (24.5, 4.8), (29.4, 6.6), (24.5, 8.2),
            (12.0, 8.6), (4.0, 8.4)]
    P(body, NAVY, w=0.7)
    L([(5.0, 6.6), (24.5, 6.6)], GOLD, 1.0)                 # the gold stripe down its side
    P([(17.0, 4.5), (18.6, 2.6), (22.4, 2.7), (24.8, 4.7)], (44, 58, 84), w=0.6)   # canopy
    L([(19.0, 3.3), (21.8, 3.3)], (150, 180, 214), 0.6)
    P([(0.2, 5.8), (1.6, 5.6), (1.6, 7.6), (0.2, 7.4)], (70, 70, 80), out=False)   # exhaust
    _sprite_cache["jet"] = im.resize((JET_W, JET_H), Image.LANCZOS)
    return _sprite_cache["jet"]


class Flyover:
    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*FLYOVER_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night_mode, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if night_mode or other_active:
                self.next_at = now + (120 if night_mode else 20)
                return
            self.t0 = now

    @staticmethod
    def _lead(e):
        """The lead jet's tail position e seconds after it entered."""
        x = -JET_W - 6 + JET_SPEED * e
        k = min(1.0, max(0.0, x / WIDTH))
        return x, FLY_Y0 + (FLY_Y1 - FLY_Y0) * k

    def draw(self, frame, now):
        if self.t0 is None:
            return
        e = now - self.t0
        cross = (WIDTH + JET_W + 60 - FORMATION[-1][0]) / JET_SPEED
        if e > cross + TRAIL_LIFE:
            self.t0 = None
            self.next_at = now + _rng.uniform(*FLYOVER_EVERY)
            return
        y0, y1 = SMOKE_BAND
        dte = TRAIL_STEP / JET_SPEED
        k_now = int(e / dte)
        k_old = max(0, int((e - TRAIL_LIFE) / dte) + 1)
        cols = SMOKE_COLS.get(SMOKE, SMOKE_COLS["white"])
        # The smoke is drawn at half size and scaled up - it's soft anyway, and
        # it's a quarter of the pixels to blur every frame (the Pi was spending
        # most of each flyover frame here).
        H2 = SMOKE_HALF
        mw, mh = WIDTH // H2, (y1 - y0) // H2
        masks = {}
        for j, (ox, oy) in enumerate(FORMATION):
            col = cols[j]
            m = masks.get(col)
            if m is None:
                m = masks[col] = Image.new("L", (mw, mh), 0)
            md = ImageDraw.Draw(m)
            for k in range(k_old, k_now + 1):                  # oldest first, so newer smoke sits on top
                te = k * dte
                age = e - te
                lx, ly = self._lead(te)
                x = lx + ox + 6.0 * age                        # the wind takes it
                if x < -8 or x > WIDTH + 8:
                    continue
                f = age / TRAIL_LIFE
                base = 1.5 + 4.4 * f ** 0.5                    # thin at the jet, billowing as it ages
                lump = 0.5 + 0.5 * math.sin(k * 2.3 + j * 1.7) * math.sin(k * 0.61 + j)
                r = base * (0.8 + 0.45 * lump)
                y = ly + oy + JET_H * 0.55 + 0.9 * age - y0 + 0.35 * base * math.sin(k * 1.31 + j)
                a = int(235 * (1.0 - f) ** 1.2)
                if a < 6 or r < 0.6:
                    continue
                md.ellipse([(x - r) / H2, (y - r) / H2, (x + r) / H2, (y + r) / H2], fill=a)
        # coloured smoke first, white last - so with red/white/blue the white
        # sits in the middle as its own stripe instead of buried under the others
        for col, m in sorted(masks.items(), key=lambda cm: cm[0] == SMOKE_COLS["white"][0]):
            m = m.filter(ImageFilter.GaussianBlur(1.0 / H2))
            a = np.asarray(m)
            top = a.copy()                                     # a 3x3 erosion (the smoke's lit top), in numpy
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx or dy:
                        np.minimum(top, np.roll(np.roll(a, dy, 0), dx, 1), out=top)
            full = m.resize((WIDTH, y1 - y0), Image.BILINEAR)
            top = Image.fromarray(top, "L").resize((WIDTH, y1 - y0), Image.BILINEAR)
            shade = SMOKE_SHADE.get(col, tuple(int(c * 0.7) for c in col))
            frame.paste(Image.new("RGB", full.size, shade), (0, y0 + 2), full)      # the shaded underside
            frame.paste(Image.new("RGB", top.size, col), (0, y0), top)
        jet = _jet()
        lx, ly = self._lead(e)
        for ox, oy in FORMATION:
            x = lx + ox
            if -JET_W < x < WIDTH + 2:
                bob = 0.6 * math.sin(now * 3.1 + ox)
                frame.paste(jet, (int(round(x)), int(round(ly + oy + bob))), jet)


# ---------------------------------------------------------------------------
# By day: lake life - a speedboat tows a water-skier across the front of the
# lake, right to left, carving back and forth over the wake. The rowboat
# rocks when the wake reaches it.
# ---------------------------------------------------------------------------
SKI_LANE = 315             # the waterline the speedboat runs along (screen y)
SKI_SPEED = 100.0          # px/s
ROPE = 84                  # boat's tow point to the skier's handle (px)
BOAT_K = 1.4               # the boat and skier are drawn on a small grid, scaled up by this
BOAT_W, BOAT_H = int(64 * BOAT_K), int(26 * BOAT_K)
SKIER_W, SKIER_H = int(26 * BOAT_K), int(28 * BOAT_K)


def _scaled_tools(d, k):
    """_tools, but drawing on a grid k times smaller than the sprite."""
    P0, R0, E0, L0 = _tools(d)

    def P(pts, col, out=True, w=0.8):
        P0([(x * k, y * k) for x, y in pts], col, out, w)

    def E(x0, y0, x1, y1, col, out=True, w=0.8):
        E0(x0 * k, y0 * k, x1 * k, y1 * k, col, out, w)

    def L(pts, col, w):
        L0([(x * k, y * k) for x, y in pts], col, w * k)
    return P, None, E, L


def _speedboat():
    if "speedboat" in _sprite_cache:
        return _sprite_cache["speedboat"]
    W, H = BOAT_W, BOAT_H
    im = Image.new("RGBA", (W * S4, H * S4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P, R, E, L = _scaled_tools(d, BOAT_K)
    wl = 22                                                    # waterline in the sprite
    # outboard motor at the stern (right)
    P([(55, wl - 9), (61, wl - 10), (62, wl - 4), (59, wl + 2), (57, wl + 2), (56, wl - 4)], (40, 40, 48), w=0.6)
    # the driver
    E(36.2, wl - 18.5, 41.8, wl - 12.9, (236, 186, 150), w=0.6)
    P([(35.8, wl - 16), (36.6, wl - 19.4), (41.6, wl - 19.4), (42.6, wl - 16)], RED, w=0.6)    # cap
    P([(35.5, wl - 9), (36.5, wl - 13.5), (42, wl - 13.5), (43, wl - 9)], WHITE, w=0.6)
    # the windshield
    P([(26, wl - 9), (30, wl - 15), (33.5, wl - 15), (32, wl - 9)], (170, 206, 232, 220), w=0.6)
    # hull: a raised pointed bow on the left
    hull = [(1, wl - 10), (8, wl - 9), (54, wl - 9), (57, wl - 8.5), (57, wl - 3), (54, wl), (14, wl), (6, wl - 4)]
    P(hull, WHITE)
    L([(5, wl - 7.4), (56, wl - 6.6)], RED, 2.0)              # the stripe
    L([(9, wl - 3.4), (55, wl - 3.0)], BLUE, 1.2)
    P([(8, wl - 9), (54, wl - 9), (54, wl - 10.4), (12, wl - 10.4)], BLUE, w=0.5)    # the deck edge
    # a little flag on the stern
    L([(52, wl - 9), (52, wl - 19)], (90, 90, 100), 0.6)
    P([(52.2, wl - 19), (57.5, wl - 19), (57.5, wl - 15.6), (52.2, wl - 15.6)], RED, w=0.4)
    P([(52.2, wl - 19), (54.6, wl - 19), (54.6, wl - 17.4), (52.2, wl - 17.4)], BLUE, out=False)
    _sprite_cache["speedboat"] = im.resize((W, H), Image.LANCZOS)
    return _sprite_cache["speedboat"]


def _skier(lean):
    """lean: 0..2 - how hard she's leaning into the cut."""
    key = ("skier", lean)
    if key in _sprite_cache:
        return _sprite_cache[key]
    W, H = SKIER_W, SKIER_H
    im = Image.new("RGBA", (W * S4, H * S4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P, R, E, L = _scaled_tools(d, BOAT_K)
    skin = (236, 186, 150)
    tilt = (0.0, 2.0, 3.6)[lean]                               # leans back (to the right) more on a cut
    fx, fy = 12.0, 23.5                                        # feet
    hip = (fx + 3.0 + tilt * 0.6, fy - 8.0)
    sh = (hip[0] + 1.5 + tilt, hip[1] - 7.5)
    head = (sh[0] - 0.8, sh[1] - 3.6)
    # skis (tips up, toward the left / the boat)
    L([(3.0, fy + 0.4), (20.5, fy + 1.0)], (220, 60, 50), 1.5)
    L([(1.6, fy - 0.8), (3.2, fy + 0.4)], (220, 60, 50), 1.3)
    # legs: bent knees
    knee = (fx - 1.8, fy - 4.6)
    L([(fx, fy - 0.2), knee, hip], BLUE, 2.4)
    # torso + life vest
    L([hip, sh], (232, 72, 52), 3.4)
    # arms out to the handle
    hand = (sh[0] - 7.5, sh[1] + 2.4)
    L([(sh[0] - 0.4, sh[1] + 0.8), hand], skin, 1.3)
    L([(hand[0], hand[1] - 2.2), (hand[0], hand[1] + 2.2)], (40, 40, 48), 1.0)   # the handle
    E(head[0] - 2.4, head[1] - 2.4, head[0] + 2.4, head[1] + 2.4, skin, w=0.6)
    P([(head[0] - 2.6, head[1] - 0.8), (head[0] - 2.2, head[1] - 2.8), (head[0] + 2.4, head[1] - 2.8),
       (head[0] + 3.0, head[1] - 0.2)], (120, 70, 40), out=False)                  # hair
    spr = im.resize((W, H), Image.LANCZOS)
    _sprite_cache[key] = (spr, (hand[0] * BOAT_K, hand[1] * BOAT_K))
    return _sprite_cache[key]


class LakeLife:
    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*SKIER_EVERY)
        self.passed_rowboat = 0.0          # when the wake reached the rowboat (it rocks)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night_mode, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if night_mode or other_active:
                self.next_at = now + (120 if night_mode else 20)
                return
            self.t0 = now
            self.phase = _rng.uniform(0, 6.3)

    def rowboat_rock(self, now):
        """Extra pitch for the rowboat (px) as the wake rolls under it."""
        e = now - self.passed_rowboat
        if e < 0 or e > 5:
            return 0.0
        return 2.2 * math.exp(-e / 1.4) * math.sin(e * 6.0)

    def draw(self, frame, now):
        if self.t0 is None:
            return
        e = now - self.t0
        bx = WIDTH + 6 - SKI_SPEED * e                       # the boat's bow (screen x)
        if bx < -BOAT_W - ROPE - SKIER_W - 90:
            self.t0 = None
            self.next_at = now + _rng.uniform(*SKIER_EVERY)
            return
        if self.passed_rowboat < self.t0 and bx < BOAT_POS[0] + 30:
            self.passed_rowboat = now + 0.6
        d = ImageDraw.Draw(frame, "RGBA")
        wl = SKI_LANE
        bob = 0.8 * math.sin(now * 5.2)
        stern = bx + BOAT_W - 5
        # the wake: foam left on the water behind the boat, spreading and fading
        for k in range(36):
            age = k * 0.09
            x = stern + SKI_SPEED * age
            if x > WIDTH + 4 or x < -4:
                continue
            a = int(200 * (1 - k / 36) ** 1.5)
            spread = 1.0 + age * 3.2
            d.line([(x, wl - 0.5 - spread * 0.25), (x + 5, wl - 0.5 - spread * 0.25)],
                   fill=(255, 255, 255, a), width=1)
            d.line([(x, wl + 1 + spread * 0.5), (x + 4, wl + 1 + spread * 0.5)],
                   fill=(236, 246, 252, int(a * 0.8)), width=1)
        # the skier, carving back and forth across the wake
        cut = math.sin(e * 1.7 + self.phase)
        lean = 2 if abs(cut) > 0.8 else (1 if abs(cut) > 0.35 else 0)
        spr, (hx, hy) = _skier(lean)
        sx = stern + ROPE - hx
        sy = wl + 3.0 * cut - (SKIER_H - 4.5 * BOAT_K)
        if -SKIER_W < sx < WIDTH + 4:
            # spray off the skis on the hard part of the cut
            if lean == 2:
                for i in range(7):
                    q = (now * 3.0 + i / 7.0) % 1.0
                    px = sx + 18 * BOAT_K + q * 20 + (i % 3) * 2
                    py = wl + 3.0 * cut - 1 - math.sin(q * math.pi) * (6 + (i % 2) * 4)
                    d.ellipse([px - 1, py - 1, px + 1, py + 1], fill=(255, 255, 255, int(230 * (1 - q))))
            frame.paste(spr, (int(round(sx)), int(round(sy))), spr)
            # the tow rope, from the boat's tow point to her handle
            d.line([(stern - 8, wl - 16 + bob), (sx + hx, sy + hy)], fill=(70, 60, 50, 230), width=1)
        # the boat, with spray at the bow and a rooster tail off the motor
        boat = _speedboat()
        if -BOAT_W < bx < WIDTH + 4:
            for i in range(9):
                q = (now * 2.4 + i / 9.0) % 1.0
                px = stern + 6 + q * 30
                py = wl - 4 - math.sin(q * math.pi) * 12
                r = 1.6 + 1.4 * q
                d.ellipse([px - r, py - r, px + r, py + r], fill=(255, 255, 255, int(220 * (1 - q))))
            frame.paste(boat, (int(round(bx)), int(round(wl - 22 * BOAT_K + bob))), boat)
            d.polygon([(bx + 3, wl - 6 + bob), (bx - 7, wl - 1), (bx + 14, wl + 0.5)], fill=(255, 255, 255, 200))



# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "july4"
active = july4_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "pop"
BOOT_TOUCH_SECONDS = 1.6


def boot_touch(decor, at, night_mode):
    """One firework over the lake at night; by day, the jets fly over."""
    if night_mode:
        decor.show.next_at = at
    else:
        decor.jets.next_at = at



# ---------------------------------------------------------------------------
# The fire pit (night): flames flickering in the bowl, their light shimmering
# on the water below the dock, and now and then a burst of sparks.
# ---------------------------------------------------------------------------
FLAME_FRAMES = 6


def _flame(i):
    key = ("flame", i)
    if key in _sprite_cache:
        return _sprite_cache[key]
    rng = random.Random(i * 7 + 3)
    W, H = 40, 40
    im = Image.new("RGBA", (W * S4, H * S4), (0, 0, 0, 0))
    _glow(im, 20, 30, 14, (255, 140, 60), 110)
    d = ImageDraw.Draw(im)
    P, R, E, L = _tools(d)
    for col, scale in (((236, 90, 30), 1.0), ((255, 170, 60), 0.68), ((255, 236, 160), 0.36)):
        tongues = []
        for k in range(5):
            x = 20 + (k - 2) * 3.4 * scale
            h = (11 + rng.uniform(-3, 5)) * scale * (1.25 if k == 2 else 1.0)
            tongues.append((x, h, rng.uniform(-2.5, 2.5) * scale))
        pts = [(20 - 9 * scale, 33)]
        for x, h, lean in tongues:
            pts += [(x - 1.5 * scale, 33 - h * 0.45), (x + lean, 33 - h), (x + 1.5 * scale, 33 - h * 0.45)]
        pts.append((20 + 9 * scale, 33))
        P(pts, col, out=False)
    spr = im.resize((W, H), Image.LANCZOS)
    _sprite_cache[key] = spr
    return spr


def _shimmer(i):
    """The fire's reflection on the water: a few broken orange dashes."""
    key = ("shimmer", i)
    if key in _sprite_cache:
        return _sprite_cache[key]
    rng = random.Random(i * 11 + 1)
    W, H = 30, 40
    im = Image.new("RGBA", (W * S4, H * S4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P, R, E, L = _tools(d)
    for k in range(7):
        y = 4 + k * 5 + rng.uniform(-1, 1)
        w = (9 - k) * rng.uniform(0.6, 1.2)
        x = 15 + rng.uniform(-2, 2)
        L([(x - w, y), (x + w, y)], (255, 160, 70, int(150 - k * 16)), 1.1)
    spr = im.resize((W, H), Image.LANCZOS)
    _sprite_cache[key] = spr
    return spr


class FirePit:
    def __init__(self):
        self.t0 = None
        self.sparks = []
        self.next_at = time.time() + random.uniform(*EMBERS_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night):
        if self.t0 is not None or now < self.next_at:
            return
        if not night or not _state.on_face:
            self.next_at = now + 30
            return
        self.t0 = now
        fx, fy = FIRE_PIT
        self.sparks = [dict(x=fx + random.uniform(-5, 5), vx=random.uniform(-6, 6), vy=random.uniform(26, 48),
                            delay=random.uniform(0, 1.2), life=random.uniform(1.4, 2.6), ph=random.uniform(0, 6.3))
                       for _ in range(16)]

    def draw(self, frame, night, now):
        if not night or not _state.on_face:
            if self.t0 is not None:
                self.t0 = None
                self.next_at = now + random.uniform(*EMBERS_EVERY)
            return
        fx, fy = FIRE_PIT
        sh = _shimmer(int(now * 5) % FLAME_FRAMES)
        frame.paste(sh, (fx - 15, DOCK_Y + 4), sh)
        fl = _flame(int(now * 9) % FLAME_FRAMES)
        frame.paste(fl, (fx - 20, fy - 7 - 33), fl)
        if self.t0 is None:
            return
        e = now - self.t0
        if e > 4.2:
            self.t0 = None
            self.next_at = now + random.uniform(*EMBERS_EVERY)
            return
        d = ImageDraw.Draw(frame, "RGBA")
        for sp in self.sparks:
            k = e - sp["delay"]
            if k < 0 or k > sp["life"]:
                continue
            x = sp["x"] + sp["vx"] * k + 2.5 * math.sin(k * 5 + sp["ph"])
            y = fy - 16 - sp["vy"] * k + 6 * k * k
            a = int(255 * (1 - k / sp["life"]))
            d.ellipse([x - 0.9, y - 0.9, x + 0.9, y + 0.9], fill=(255, 200, 110, a))

class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.gust = Gust([("star", (210, 40, 46)), ("star", (250, 250, 246)), ("star", (40, 70, 160)), ("confetti", (210, 40, 46)), ("confetti", (250, 250, 246)), ("confetti", (40, 70, 160))])      # blows across the screen - and the one thing over album art
        self.show = Show()
        self.jets = Flyover()
        self.lake = LakeLife()
        self.fire = FirePit()
        self._warmed = False

    def _warm(self):
        """Draw every firework picture (and its reflection) in the background
        now, so no burst ever waits on one mid-show."""
        def work():
            for ci, col in enumerate(COLOURS):
                for r in sorted({spot[2] for spot in SPOTS}):
                    for step in range(13):
                        _burst_sprite(FW_STYLE[ci], col, step, r)
            _fw_ready.set()
        threading.Thread(target=work, daemon=True, name="fireworks-warm").start()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        night = bool(night_mode)
        if not self._warmed:
            self._warmed = True
            self._warm()
        self.fire.maybe_start(now, night)
        self.fire.draw(frame, night, now)
        # the show and the jets go first, so the boat and flag sit in front of them
        self.show.maybe_start(now, night)
        self.show.draw(frame, now)
        self.jets.maybe_start(now, night, other_active=self.lake.active())
        self.jets.draw(frame, now)
        self.lake.maybe_start(now, night, other_active=self.jets.active())
        if _state.on_face:                 # the dock's flag and the rowboat belong to the lake scene
            flag = _flag(night, int(now * 4) % FLAG_FRAMES)
            frame.paste(flag, (FLAG_POS[0] - 2, FLAG_POS[1] - 4 + 3), flag)
            boat, refl = _boat(night)
            bob = int(round(1.0 * math.sin(now * 0.9) + self.lake.rowboat_rock(now)))
            bx, by = BOAT_POS
            frame.paste(refl, (bx, by + 38 + bob), refl)
            frame.paste(boat, (bx, by + bob), boat)
        self.lake.draw(frame, now)              # in front of everything: it's the nearest thing
        self.gust.maybe_start(now)
        self.gust.draw(frame, night, now)


def draw_pointer(poly, seg, circle):
    """A firework rocket flying up: the lit wick end is at the scale (it's
    just been lit), the nose points away. Pointer space: tip at (0, 0),
    pointing along +x - so 'up' on screen is -x."""
    OUT = (30, 24, 34)
    NOSE = (210, 40, 52)
    BODY = (248, 244, 232)
    FIN = (44, 70, 150)
    body = [(-5, -3.2), (-21, -3.2), (-21, 3.2), (-5, 3.2)]
    for sgn in (-1, 1):
        f = [(-6, sgn * 3.2), (-7.5, sgn * 7.6), (-12.5, sgn * 3.2)]
        seg(f + [f[0]], OUT, 1.4)
        poly(f, FIN)
    seg(body + [body[0]], OUT, 1.6)
    poly(body, BODY)
    for x in (-13, -17):
        poly([(x, -3.2), (x - 1.8, -3.2), (x - 1.8, 3.2), (x, 3.2)], NOSE)
    nose = [(-27.6, 0), (-21, -3.4), (-21, 3.4)]
    seg(nose + [nose[0]], OUT, 1.6)
    poly(nose, NOSE)
    poly([(-3, -1.2), (-5, -1.2), (-5, 1.2), (-3, 1.2)], (120, 120, 130))       # nozzle
    seg([(-3, 0), (-1.2, 0.8), (0.2, 0.2)], (70, 50, 30), 0.9)                  # the wick
    for a in range(8):                                                          # the spark on its end
        ang = a / 8 * 2 * math.pi
        seg([(0.2, 0.2), (0.2 + 3.2 * math.cos(ang), 0.2 + 3.2 * math.sin(ang))], (255, 200, 80), 0.6)
    circle(0.2, 0.2, 1.3, (255, 250, 220))
