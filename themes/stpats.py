"""St. Patrick's Day - the end of the rainbow.

A fresh build (none of the old garland/clover art): deep forest green with
warm gold digits at night, pale spring cream by day, and the Irish
countryside behind the gauge - layered green hills, one long dry-stone wall
across the fields, a whitewashed thatched cottage with a red half-door on the
left (its windows glow at night), and a pot of gold on the right, where a
faint rainbow lands by day. A crescent moon and stars at night.

Animations (Decor):
  smoke        curls up from the cottage chimney all the time
  leprechaun   now and then he rises up out of the gold - just a big green
               hat and a round curly beard, eyes peeking through, a clay pipe,
               hands on the rim - looks about, flips a coin, blinks, and
               sinks back down
  sheep        now and then one wanders in along the wall, grazes a while,
               and ambles off
  rainbow      by day a sparkle slides down the rainbow into the pot

The pointer is a shamrock.

Shows from 10 days before March 17 through the day after.
"""

import math
import random
import time

from PIL import Image, ImageDraw

from radio import state as _state
from radio.display import HEIGHT, SCALE, WIDTH
from themes.gust import Gust
from themes.base import _in_date_window, _theme_forced
from themes.drawkit import K, Pen

_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
STPATS_MODE = "auto"   # "auto" (Mar 17, 10 days before/1 after) | "on" | "off"

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
LEPRECHAUN_EVERY = (120, 240)     # the leprechaun
SHEEP_EVERY = (150, 300)          # the sheep
SPARKLE_EVERY = (60, 150)         # the rainbow sparkle (by day)
SHOOTING_STAR_EVERY = (40, 90)    # a shooting star (at night)

LOOK = {
    "night": dict(bg=(8, 22, 16), glow=(26, 58, 40), text=(246, 214, 130), dim=(186, 170, 120)),
    "day": dict(bg=(236, 242, 222), glow=(250, 252, 240), text=(20, 86, 46), dim=(92, 124, 92), logo=(255, 246, 222)),
}
INK = (26, 34, 24)
C = {
    True: dict(h3=(20, 44, 30), h2=(14, 34, 22), h1=(10, 26, 16), grass=(26, 54, 34),
               stone=[(70, 74, 70), (60, 64, 62), (80, 82, 76)], wall=(250, 250, 244), wall_sh=(150, 152, 146),
               thatch=(96, 76, 44), thatch_d=(66, 50, 28), thatch_hi=(118, 96, 58), chimney=(96, 96, 92),
               door=(120, 30, 34), frame=(200, 200, 196), glass=(255, 206, 120)),
    False: dict(h3=(150, 206, 120), h2=(104, 180, 90), h1=(64, 150, 70), grass=(52, 128, 58),
                stone=[(186, 184, 172), (168, 166, 156), (200, 198, 186)], wall=(252, 251, 244), wall_sh=(214, 214, 204),
                thatch=(214, 176, 96), thatch_d=(170, 132, 62), thatch_hi=(234, 204, 130), chimney=(200, 196, 184),
                door=(204, 44, 44), frame=(255, 255, 255), glass=(150, 196, 222)),
}
C[True]["wall"] = (170, 172, 168); C[True]["wall_sh"] = (120, 124, 120)


def stpats_active():
    forced = _theme_forced("stpats")
    if forced is not None:
        return forced
    if STPATS_MODE == "on":
        return True
    if STPATS_MODE == "off":
        return False
    return _in_date_window(3, 17, days_before=10, days_after=1)



# ---------------------------------------------------------------------------
# Drawing kit: shapes are smoothed with Chaikin corner-cutting so they come
# out round and hand-drawn, never blocky.
# ---------------------------------------------------------------------------
def hill(x, base, amp, freq, ph):
    return base - amp * math.sin(x / WIDTH * math.pi * freq + ph)


H3 = lambda x: hill(x, 238, 22, 1.8, 0.4) - 10 * abs(x / WIDTH - 0.5)
H2 = lambda x: hill(x, 262, 16, 1.4, 1.8)
H1 = lambda x: hill(x, 290, 10, 1.1, 0.2) - 6 * abs(x / WIDTH - 0.5)
POT = (452, 294)            # centre-bottom of the pot
COTTAGE_X, COTTAGE_W = 12, 96


# ---------------------------------------------------------------------------
# pieces
# ---------------------------------------------------------------------------
def cottage(p, c, night, base):
    x0, x1 = COTTAGE_X, COTTAGE_X + COTTAGE_W
    wall_top = base - 27
    roof_top = wall_top - 22
    # whitewashed walls, a soft shaded foot
    p.box(x0, wall_top, x1, base, c["wall"], r=1.4)
    p.line([(x0 + 1.5, base - 2.2), (x1 - 1.5, base - 2.2)], c["wall_sh"], 2.6, it=0)
    # the thatch: a thick soft blanket of straw, rounded at the gable ends, eaves curling down
    roof = [(x0 - 7, wall_top + 6), (x0 - 7, wall_top - 5), (x0 - 2, wall_top - 15), (x0 + 10, roof_top),
            (x1 - 10, roof_top), (x1 + 2, wall_top - 15), (x1 + 7, wall_top - 5), (x1 + 7, wall_top + 6),
            (x1 + 1, wall_top + 3.5), (x0 + COTTAGE_W / 2, wall_top + 2), (x0 - 1, wall_top + 3.5)]
    p.shape(roof, c["thatch"], it=3)
    mid = (x0 + x1) / 2
    for i in range(11):                                   # combed straw
        xx = x0 + 2 + i * (COTTAGE_W - 4) / 10
        lean = (xx - mid) * 0.1
        p.line([(xx - lean * 0.2, roof_top + 3), (xx + lean * 0.6, wall_top - 7), (xx + lean, wall_top + 1.5)],
               c["thatch_d"], 0.6)
    # the ridge: a neat darker band of straw along the top
    p.line([(x0 + 9, roof_top + 1.6), (x1 - 9, roof_top + 1.6)], c["thatch_d"], 2.6, it=0)
    p.line([(x0 + 6, wall_top - 13), (x0 + 16, roof_top + 4)], c["thatch_hi"], 1.4)
    # stone chimneys at both ends, poking up through the thatch
    for cx in (x0 + 9, x1 - 9):
        p.box(cx - 4.5, roof_top - 11, cx + 4.5, roof_top + 3, c["chimney"], r=0.8)
        p.box(cx - 5.8, roof_top - 13.6, cx + 5.8, roof_top - 10.6, c["chimney"], r=0.8)
        p.line([(cx - 4.5, roof_top - 5), (cx + 4.5, roof_top - 5)], INK, 0.5, it=0)
    # windows: deep-set, square, white frames with four panes and a sill
    for wx in (x0 + 11, x1 - 25):
        if night:
            p.glow(wx + 7, base - 13, 11, (255, 190, 110), 120)
        p.box(wx, base - 20, wx + 14, base - 6, c["frame"], r=0.8)
        p.box(wx + 1.8, base - 18.2, wx + 12.2, base - 7.8, c["glass"], line=None, r=0.4)
        p.line([(wx + 7, base - 18.2), (wx + 7, base - 7.8)], c["frame"], 1.1, it=0)
        p.line([(wx + 1.8, base - 13), (wx + 12.2, base - 13)], c["frame"], 1.1, it=0)
        p.box(wx - 1.6, base - 6.2, wx + 15.6, base - 4.2, c["frame"], w=0.6, r=0.6)
    # red half-door, round-topped
    dx = mid - 7
    p.shape([(dx, base), (dx, base - 16), (dx + 2.4, base - 21), (dx + 7, base - 22.6), (dx + 11.6, base - 21), (dx + 14, base - 16),
             (dx + 14, base)], c["door"], it=2)
    p.line([(dx + 0.8, base - 10), (dx + 13.2, base - 10)], INK, 0.6, it=0)
    p.oval(dx + 10.2, base - 8, dx + 12, base - 6.2, (240, 200, 80), line=None)
    # grass tucked along the foot so it sits IN the ground
    for i in range(26):
        xx = x0 - 6 + i * (COTTAGE_W + 12) / 25
        p.line([(xx, base + 1.5), (xx + 0.8, base - 2.8)], c["grass"], 0.9, it=0)
        p.line([(xx + 1.5, base + 1.5), (xx + 2.6, base - 1.8)], c["grass"], 0.9, it=0)


def stone_wall(p, c, xa, xb, ground, off, seed):
    """Dry-stone wall: two tidy courses of rounded stones following the ground,
    the top course set over the joints of the bottom one."""
    rng = random.Random(seed)
    for course, (dy, start, h) in enumerate(((0.0, 0.0, 4.0), (-3.4, 2.6, 3.6))):
        x = xa + start
        while x < xb:
            w = rng.uniform(4.8, 5.8)
            y = ground(x + w / 2) + off + dy
            p.oval(x, y - h * 0.6, x + w, y + h * 0.4, rng.choice(c["stone"]), w=0.55)
            x += w - 0.5


def pot_back(p, night):
    """The pot's open mouth and the heap of gold (behind the leprechaun)."""
    px, py = POT
    GOLD, GOLD_D, GOLD_HI = (246, 196, 50), (196, 142, 28), (255, 236, 150)
    p.oval(px - 17, py - 25, px + 17, py - 17, (30, 30, 34))                        # the mouth
    rng = random.Random(4)
    for k in range(16):                                                           # the gold heap, a soft dome
        a = rng.uniform(0.15, math.pi - 0.15)
        r = rng.uniform(0.2, 1.0)
        gx = px + math.cos(a) * 15 * r
        gy = py - 22 - math.sin(a) * 9 * (1 - r * 0.45)
        p.oval(gx - 3.4, gy - 2.1, gx + 3.4, gy + 2.1, GOLD, line=GOLD_D, w=0.5)
        p.line([(gx - 1.6, gy - 0.8), (gx + 0.4, gy - 1.2)], GOLD_HI, 0.6, it=0)


def pot_front(p, night):
    """The round black belly, its rim and legs - drawn in front of the leprechaun."""
    px, py = POT
    BODY, HI, RIM = (38, 38, 42), (90, 92, 100), (52, 52, 58)
    for lx in (-11, 11):
        p.shape([(px + lx - 2.4, py - 4), (px + lx + 2.4, py - 4), (px + lx + 1.6, py + 2.4), (px + lx - 1.6, py + 2.4)], BODY, it=2)
    belly = [(px - 18, py - 20), (px - 21, py - 11), (px - 17, py - 3), (px - 8, py + 0.6), (px + 8, py + 0.6),
             (px + 17, py - 3), (px + 21, py - 11), (px + 18, py - 20)]
    p.shape(belly, BODY, it=3)
    p.line([(px - 15, py - 16), (px - 16.5, py - 10), (px - 13, py - 5)], HI, 1.3)            # shine
    # the rim: a thick rolled lip, front half only (the back half is under the gold)
    p.d.arc([(px - 19 - p.ox) * K, (py - 25.5 - p.oy) * K, (px + 19 - p.ox) * K, (py - 15.5 - p.oy) * K], 0, 180,
            fill=INK + (255,), width=int(4.4 * K))
    p.d.arc([(px - 19 - p.ox) * K, (py - 25.5 - p.oy) * K, (px + 19 - p.ox) * K, (py - 15.5 - p.oy) * K], 2, 178,
            fill=RIM + (255,), width=int(2.8 * K))
    if night:
        pass


def _sheep(p, x, y, night, pose="graze", step=0):
    """Grazing sheep, facing left; (x, y) = ground under its middle."""
    wool = (248, 246, 238) if not night else (150, 156, 150)
    FACE = (38, 34, 34)
    for i, lx in enumerate((-6, -3, 5, 8)):
        sw = 0.0 if pose == "graze" else (1.4 if (i + step) % 2 else -1.4)      # legs swing when walking
        p.shape([(x + lx - 1.1, y - 6), (x + lx + 1.1, y - 6), (x + lx + 0.9 + sw, y), (x + lx - 0.9 + sw, y)], FACE, line=None, it=1)
    p.blobs([(x - 5, y - 12, 5), (x, y - 14, 5.6), (x + 5.5, y - 12.5, 5.2), (x + 8, y - 9, 4), (x - 7, y - 8, 4),
             (x, y - 8.6, 5.4), (x + 4, y - 8, 4.8)], wool)
    p.d.arc([(x - 3 - p.ox) * K, (y - 16 - p.oy) * K, (x + 3 - p.ox) * K, (y - 10 - p.oy) * K], 200, 330,
            fill=(200, 200, 194, 255) if not night else (110, 116, 110, 255), width=int(0.6 * K))
    if pose == "graze":
        p.shape([(x - 9, y - 11), (x - 13, y - 7), (x - 15.4, y - 2.6), (x - 13.4, y - 1.2), (x - 10, y - 4), (x - 7.6, y - 8.6)],
                FACE, it=2)                                                          # head, down in the grass
        p.oval(x - 11.4, y - 11.8, x - 7.2, y - 9.2, FACE)                            # ear
    else:
        p.shape([(x - 8, y - 12), (x - 12, y - 16), (x - 16.4, y - 15.4), (x - 17, y - 12.4), (x - 13, y - 9.6), (x - 8.6, y - 8.6)],
                FACE, it=2)                                                          # head up, walking
        p.oval(x - 10.6, y - 17.8, x - 6.6, y - 15.2, FACE)
        p.oval(x - 14.4, y - 15.4, x - 13, y - 14, (240, 240, 236), line=None)       # eye



# ---------------------------------------------------------------------------
# The scene (2x layer behind the gauge, built once per look)
# ---------------------------------------------------------------------------
_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


def _cottage_base():
    return max(H2(x) for x in range(COTTAGE_X, COTTAGE_X + COTTAGE_W + 1)) + 3


def _build_scene(night):
    c = C[night]
    p = Pen(WIDTH, HEIGHT)
    if night:
        rng = random.Random(2)
        for _ in range(55):
            x, y = rng.uniform(0, WIDTH), rng.uniform(4, 170)
            if 130 < x < 350 and 50 < y < 210:
                continue
            r = rng.uniform(0.4, 0.9)
            p.oval(x - r, y - r, x + r, y + r, (220, 230, 220), line=None)
        p.glow(410, 58, 26, (230, 230, 190), 50)
        m = Image.new("L", p.im.size, 0); md = ImageDraw.Draw(m)
        md.ellipse([392 * K, 40 * K, 428 * K, 76 * K], fill=255)
        md.ellipse([402 * K, 34 * K, 438 * K, 70 * K], fill=0)
        p.im.paste(Image.new("RGBA", p.im.size, (244, 236, 200, 255)), (0, 0), m)
        p.d = ImageDraw.Draw(p.im)
    else:
        cl = Pen(60, 32, 38, 30)
        cl.blobs([(50, 50, 9), (62, 44, 12), (76, 47, 10), (88, 52, 7), (68, 54, 8)], (255, 255, 255), line=(214, 226, 222), w=0.8)
        p.paste(cl)
    for fn, col in ((H3, c["h3"]), (H2, c["h2"])):
        pts = [(x, fn(x)) for x in range(-4, WIDTH + 6, 4)]
        p.d.polygon(p._p(pts + [(WIDTH + 4, HEIGHT + 2), (-4, HEIGHT + 2)]), fill=col + (255,))
    if not night:                                        # faint rainbow, landing in the pot
        cx, cy = 362, 281
        cols = [(236, 90, 90), (246, 170, 80), (246, 226, 110), (120, 200, 110), (100, 160, 230), (150, 120, 210)]
        rb = Image.new("RGBA", p.im.size, (0, 0, 0, 0)); rd = ImageDraw.Draw(rb)
        for i, col in enumerate(cols):
            r = 92 - i * 4.2
            rd.arc([(cx - r) * K, (cy - r) * K, (cx + r) * K, (cy + r) * K], 180, 360, fill=col + (150,), width=int(4.4 * K))
        p.im.alpha_composite(rb); p.d = ImageDraw.Draw(p.im)
    # the cottage sits on the lowest point of the ground under it, so it's never floating
    base = _cottage_base()
    cottage(p, c, night, base)
    stone_wall(p, c, -6, 486, H2, 13, 7)
    pts = [(x, H1(x)) for x in range(-4, WIDTH + 6, 4)]
    p.d.polygon(p._p(pts + [(WIDTH + 4, HEIGHT + 2), (-4, HEIGHT + 2)]), fill=c["h1"] + (255,))
    rng = random.Random(6)
    for _ in range(60):
        x = rng.uniform(0, WIDTH); y = H1(x) + rng.uniform(4, 26)
        p.line([(x, y), (x - 1.2, y - 4)], c["grass"], 0.8, it=0)
        p.line([(x + 1.6, y), (x + 2.6, y - 3.4)], c["grass"], 0.8, it=0)
    if night:
        p.glow(POT[0], POT[1] - 20, 18, (255, 210, 90), 110)
    pot_back(p, night)
    pot_front(p, night)
    return p.out(scale=SCALE)



# ---------------------------------------------------------------------------
# The leprechaun: just a hat and a round curly beard, with eyes peeking out,
# a clay pipe and his hands on the rim.
# ---------------------------------------------------------------------------
_sprite_cache = {}
RIM = POT[1] - 20                          # y of the pot's rim
LEP_BOX = (POT[0] - 26, RIM - 44, 56, 50)  # x, y, w, h of the leprechaun sprite (screen px)
POT_BOX = (POT[0] - 24, RIM - 8, 48, 34)


def _leprechaun(eyes):
    """eyes: 'left' | 'right' | 'up' | 'blink'."""
    key = ("lep", eyes)
    if key in _sprite_cache:
        return _sprite_cache[key]
    bx, by_, bw, bh = LEP_BOX
    p = Pen(bw, bh, bx, by_)
    x, y = POT[0], RIM + 2                  # bottom of the beard, just inside the pot
    ORANGE, ORANGE_D = (228, 116, 44), (176, 78, 24)
    GREEN, GREEN_D, GREEN_HI = (38, 142, 62), (22, 96, 40), (80, 184, 96)
    curls = [(x - 9, y - 16, 5.4), (x + 9, y - 16, 5.4), (x - 11.5, y - 11, 4.4), (x + 11.5, y - 11, 4.4), (x - 7, y - 8, 5),
             (x + 7, y - 8, 5), (x - 3, y - 4, 4.4), (x + 3, y - 4, 4.4), (x, y - 1.6, 3.2), (x, y - 12, 7)]
    p.blobs(curls, ORANGE)
    for cx_, cy_, r in ((x - 7, y - 11, 2.4), (x + 7, y - 11, 2.4), (x - 2, y - 6, 2), (x + 3, y - 7, 2), (x - 9, y - 16, 2.2),
                        (x + 9, y - 16, 2.2)):
        p.d.arc([(cx_ - r - p.ox) * K, (cy_ - r - p.oy) * K, (cx_ + r - p.ox) * K, (cy_ + r - p.oy) * K], 200, 340,
                fill=ORANGE_D + (255,), width=int(0.7 * K))
    # eyes peeking out through the beard, right under the brim
    look = {"left": (-0.9, 0.0), "right": (0.9, 0.0), "up": (0.7, -0.6), "blink": (0, 0)}[eyes]
    for ex in (x - 4.2, x + 4.2):
        p.oval(ex - 2.9, y - 17.6, ex + 2.9, y - 12.6, (26, 16, 10), line=None)
        if eyes == "blink":
            p.line([(ex - 2.0, y - 15.0), (ex, y - 14.2), (ex + 2.0, y - 15.0)], (252, 250, 244), 0.9)
            continue
        p.oval(ex - 2.1, y - 17.0, ex + 2.1, y - 13.2, (252, 250, 244), line=INK, w=0.45)
        px_, py_ = ex + look[0], y - 15.1 + look[1]
        p.oval(px_ - 0.95, py_ - 1.05, px_ + 0.95, py_ + 1.05, (20, 16, 14), line=None)
        p.oval(px_ - 0.35, py_ - 0.85, px_ + 0.25, py_ - 0.25, (255, 255, 255), line=None)
    # clay pipe out of the right side of the beard
    p.line([(x + 6, y - 8.6), (x + 12, y - 9.8), (x + 17, y - 9.2)], INK, 1.8, it=1)
    p.line([(x + 6, y - 8.6), (x + 12, y - 9.8), (x + 17, y - 9.2)], (236, 230, 214), 0.9, it=1)
    p.shape([(x + 16, y - 8.6), (x + 15.6, y - 13.8), (x + 20.4, y - 13.8), (x + 20, y - 8.6)], (236, 230, 214), w=0.6, it=2)
    p.oval(x + 16.4, y - 14.6, x + 19.6, y - 12.8, (70, 50, 40), line=None)
    # the hat, pulled right down onto the beard
    by = y - 19.5
    crown = [(x - 10, by), (x - 11.5, by - 10), (x - 11, by - 18), (x - 9, by - 19.5), (x + 9, by - 19.5), (x + 11, by - 18),
             (x + 11.5, by - 10), (x + 10, by)]
    p.shape(crown, GREEN, it=2)
    p.line([(x - 8.6, by - 16.5), (x - 9.4, by - 6)], GREEN_HI, 1.4)
    p.shape([(x - 10.6, by - 2), (x - 11.2, by - 6.8), (x + 11.2, by - 6.8), (x + 10.6, by - 2)], (24, 24, 24), line=None, it=1)
    p.box(x - 3, by - 7.4, x + 3, by - 1.4, (246, 196, 50), w=0.6, r=0.6)
    p.box(x - 1.4, by - 5.8, x + 1.4, by - 3, (24, 24, 24), line=None, r=0.2)
    p.oval(x - 17, by - 3, x + 17, by + 3.4, GREEN_D)
    p.line([(x - 13, by - 1.2), (x - 4, by - 2.2)], GREEN, 1.0)
    spr = p.out()
    _sprite_cache[key] = spr
    return spr


def _hands():
    if "hands" in _sprite_cache:
        return _sprite_cache["hands"]
    bx, by_, bw, bh = LEP_BOX
    p = Pen(bw, bh, bx, by_)
    GREEN_D, SKIN = (22, 96, 40), (240, 190, 156)
    for sgn in (-1, 1):
        hx = POT[0] + sgn * 15
        p.oval(hx - 3.4, RIM - 5.4, hx + 3.4, RIM - 1.4, GREEN_D, w=0.7)
        p.blobs([(hx - 1.8, RIM - 1.2, 1.9), (hx, RIM - 0.8, 2.0), (hx + 1.8, RIM - 1.2, 1.9), (hx, RIM - 2.6, 2.4)], SKIN, w=0.6)
    _sprite_cache["hands"] = p.out()
    return _sprite_cache["hands"]


def _pot_front_sprite():
    if "pot" in _sprite_cache:
        return _sprite_cache["pot"]
    bx, by_, bw, bh = POT_BOX
    p = Pen(bw, bh, bx, by_)
    pot_front(p, False)
    _sprite_cache["pot"] = p.out()
    return _sprite_cache["pot"]


def _coin(glint):
    key = ("coin", glint)
    if key in _sprite_cache:
        return _sprite_cache[key]
    p = Pen(10, 10, 0, 0)
    p.oval(2.2, 2.2, 7.8, 7.8, (246, 196, 50), line=(170, 120, 20), w=0.7)
    p.line([(3.6, 4.2), (5.2, 3.4)], (255, 240, 170), 0.8, it=0)
    if glint:
        for a in range(4):
            ang = a * math.pi / 2 + math.pi / 4
            p.line([(5, 5), (5 + 4.6 * math.cos(ang), 5 + 4.6 * math.sin(ang))], (255, 250, 220), 0.6, it=0)
    _sprite_cache[key] = p.out()
    return _sprite_cache[key]


class Leprechaun:
    RISE, SINK = 0.9, 0.8
    HIDE = 30                    # px below his up position when hidden
    # (seconds from fully up, eyes) - his little routine
    SCRIPT = ((0.0, "left"), (1.2, "right"), (2.4, "left"), (3.2, "up"), (5.0, "blink"), (5.25, "right"), (6.2, "left"))
    TOSS = (3.2, 4.8)            # the coin's flight
    STAY = 7.2

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*LEPRECHAUN_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            self.t0 = now

    def draw(self, frame, now):
        if self.t0 is None:
            return
        e = now - self.t0
        total = self.RISE + self.STAY + self.SINK
        if e > total:
            self.t0 = None
            self.next_at = now + _rng.uniform(*LEPRECHAUN_EVERY)
            return
        if e < self.RISE:
            u = e / self.RISE
            dy = self.HIDE * (1 - u) ** 2
            k = -1.0
        elif e < self.RISE + self.STAY:
            dy, k = 0.0, e - self.RISE
        else:
            u = (e - self.RISE - self.STAY) / self.SINK
            dy, k = self.HIDE * u * u, self.STAY
        eyes = "left"
        for at, ey in self.SCRIPT:
            if k >= at:
                eyes = ey
        spr = _leprechaun(eyes)
        bx, by_, bw, bh = LEP_BOX
        top = by_ + int(round(dy))
        visible = RIM - 1 - top                      # he's clipped at the pot's mouth
        if visible <= 0:
            return
        part = spr.crop((0, 0, spr.width, min(spr.height, visible)))
        frame.paste(part, (bx, top), part)
        pot = _pot_front_sprite()
        frame.paste(pot, (POT_BOX[0], POT_BOX[1]), pot)
        if dy < 1:
            h = _hands()
            frame.paste(h, (bx, by_), h)
        if self.TOSS[0] <= k <= self.TOSS[1]:        # flip the coin up and catch it
            u = (k - self.TOSS[0]) / (self.TOSS[1] - self.TOSS[0])
            cx = POT[0] + 16 + 6 * math.sin(u * math.pi)
            cy = RIM - 6 - 44 * 4 * u * (1 - u)
            c = _coin(int(now * 6) % 2 == 0)
            frame.paste(c, (int(cx - 5), int(cy - 5)), c)


# ---------------------------------------------------------------------------
# Chimney smoke, always curling up (stepped a few times a second).
# ---------------------------------------------------------------------------
def _draw_smoke(frame, night, now):
    base = _cottage_base()
    x0 = COTTAGE_X + COTTAGE_W - 9
    y0 = base - 27 - 22 - 16
    col = (206, 210, 204) if not night else (104, 114, 110)
    d = ImageDraw.Draw(frame, "RGBA")
    t = int(now * 5) / 5.0
    for i in range(5):
        u = (t * 0.22 + i / 5.0) % 1.0
        x = x0 + 4 * math.sin(u * 3.4 + 0.6) + u * 10
        y = y0 - u * 42
        r = 2.4 + u * 4.2
        a = int(190 * (1 - u) ** 1.3)
        d.ellipse([x - r, y - r * 0.85, x + r, y + r * 0.85], fill=col + (a,))


# ---------------------------------------------------------------------------
# A sheep wanders in along the wall, grazes a while, and ambles off.
# ---------------------------------------------------------------------------
SHEEP_SCALE = 1.35


def _sheep_sprite(night, pose, step):
    key = ("sheep", night, pose, step)
    if key in _sprite_cache:
        return _sprite_cache[key]
    p = Pen(40, 30, 0, 0)
    _sheep(p, 22, 28, night, pose, step)
    spr = p.out()
    spr = spr.resize((int(spr.width * SHEEP_SCALE), int(spr.height * SHEEP_SCALE)), Image.LANCZOS)
    if pose == "walk_out":
        spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
    _sprite_cache[key] = spr
    return spr


class Sheep:
    SPEED = 9.0
    START_X, STOP_X = WIDTH + 30, 352

    def __init__(self):
        self.x = None
        self.next_at = time.time() + _rng.uniform(*SHEEP_EVERY)

    def active(self):
        return self.x is not None

    def maybe_start(self, now):
        if self.x is None and now >= self.next_at:
            self.x, self.phase, self.t0, self.walked = float(self.START_X), "in", now, 0.0
            self.graze = _rng.uniform(25, 60)

    def draw(self, frame, night, now, dt):
        if self.x is None:
            return
        dt = min(dt, 0.1)
        if self.phase == "in":
            self.x -= self.SPEED * dt
            self.walked += self.SPEED * dt
            if self.x <= self.STOP_X:
                self.phase, self.t0 = "graze", now
        elif self.phase == "graze":
            if now - self.t0 > self.graze:
                self.phase = "out"
        else:
            self.x += self.SPEED * dt
            self.walked += self.SPEED * dt
            if self.x > self.START_X:
                self.x = None
                self.next_at = now + _rng.uniform(*SHEEP_EVERY)
                return
        if self.phase == "graze":
            spr = _sheep_sprite(bool(night), "graze", 0)
        else:
            spr = _sheep_sprite(bool(night), "walk" if self.phase == "in" else "walk_out", int(self.walked / 2.5) % 2)
        feet = H2(self.x) + 19
        ox = 22 * SHEEP_SCALE if self.phase != "out" else spr.width - 22 * SHEEP_SCALE
        frame.paste(spr, (int(round(self.x - ox)), int(round(feet - 28 * SHEEP_SCALE))), spr)


# ---------------------------------------------------------------------------
# By day, a sparkle slides down the rainbow into the pot.
# ---------------------------------------------------------------------------
RAINBOW = (362, 281, 82)          # centre x, y and the middle band's radius


class RainbowSparkle:
    SECONDS = 3.2

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*SPARKLE_EVERY)

    def maybe_start(self, now, night):
        if self.t0 is None and now >= self.next_at:
            if night:
                self.next_at = now + 120
                return
            self.t0 = now

    def draw(self, frame, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS + 0.6:
            self.t0 = None
            self.next_at = now + _rng.uniform(*SPARKLE_EVERY)
            return
        d = ImageDraw.Draw(frame)
        cx, cy, r = RAINBOW
        for j in range(4):
            u = (e - j * 0.12) / self.SECONDS
            if not 0 <= u <= 1:
                continue
            ang = math.pi + math.pi * (u * u * 0.4 + u * 0.6)       # speeds up on the way down
            x, y = cx + r * math.cos(ang), cy + r * math.sin(ang)
            s = 3.4 - j * 0.8
            col = (255, 255, 240) if j == 0 else (255, 244, 190)
            d.line([(x - s, y), (x + s, y)], fill=col, width=1)
            d.line([(x, y - s), (x, y + s)], fill=col, width=1)
            if j == 0:
                d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=(255, 255, 255))


# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ---------------------------------------------------------------------------
# Shooting star (night): a streak across the sky over the hills, now and then
# two close together. Kept to the sky above and beside the clock.
# ---------------------------------------------------------------------------
STAR_PATHS = (((300, 22), (170, 58)), ((150, 18), (40, 64)), ((470, 120), (372, 150)), ((120, 90), (20, 130)),
              ((360, 30), (250, 52)))


class ShootingStar:
    STREAK = 0.9          # seconds across

    def __init__(self):
        self.t0 = None
        self.stars = []
        self.next_at = time.time() + _rng.uniform(*SHOOTING_STAR_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night):
        if self.t0 is not None or now < self.next_at:
            return
        if not night:
            self.next_at = now + 60
            return
        self.t0 = now
        paths = _rng.sample(STAR_PATHS, 2)
        self.stars = [(paths[0], 0.0)]
        if _rng.random() < 0.3:
            self.stars.append((paths[1], _rng.uniform(0.6, 1.4)))

    def draw(self, frame, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.STREAK + 1.8:
            self.t0 = None
            self.next_at = now + _rng.uniform(*SHOOTING_STAR_EVERY)
            return
        d = ImageDraw.Draw(frame, "RGBA")
        for ((x0, y0), (x1, y1)), delay in self.stars:
            k = e - delay
            if k < 0 or k > self.STREAK + 0.5:
                continue
            u = min(1.0, k / self.STREAK)
            u = 1 - (1 - u) ** 1.6
            fade = 1.0 if k < self.STREAK else max(0.0, 1 - (k - self.STREAK) / 0.5)
            hx, hy = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
            for j in range(14):                              # the tail, thinning and fading behind the head
                q = max(0.0, u - j * 0.022)
                tx, ty = x0 + (x1 - x0) * q, y0 + (y1 - y0) * q
                a = int(230 * fade * (1 - j / 14) ** 1.5)
                r = 1.3 * (1 - j / 16)
                d.ellipse([tx - r, ty - r, tx + r, ty + r], fill=(255, 250, 220, a))
            if fade > 0.2:
                d.ellipse([hx - 1.8, hy - 1.8, hx + 1.8, hy + 1.8], fill=(255, 255, 240, int(255 * fade)))
                d.ellipse([hx - 4, hy - 4, hx + 4, hy + 4], fill=(255, 250, 210, int(50 * fade)))


# ======================================================================
NAME = "stpats"
active = stpats_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "soft"


def boot_touch(decor, at, night_mode):
    """A sparkle runs up the rainbow by day; by night the leprechaun peeks out."""
    if night_mode:
        decor.lep.next_at = at
    else:
        decor.sparkle.next_at = at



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
        self.gust = Gust([("clover", (70, 150, 70)), ("clover", (40, 120, 60)), ("clover", (110, 180, 90)), ("coin", (236, 186, 60))])      # blows across the screen - and the one thing over album art
        self.lep = Leprechaun()
        self.sheep = Sheep()
        self.sparkle = RainbowSparkle()
        self.shooting = ShootingStar()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        night = bool(night_mode)
        face = _state.on_face             # the cottage's smoke, the rainbow's pot and the
        scene = _offstage(frame)          # leprechaun at it belong to the scene - hidden over album art
        _draw_smoke(scene, night, now)
        self.shooting.maybe_start(now, night)
        self.shooting.draw(frame, now)
        if face:
            self.sparkle.maybe_start(now, night)
        self.sparkle.draw(scene, now)
        self.sheep.maybe_start(now)
        self.sheep.draw(frame, night, now, dt)
        if face:
            self.lep.maybe_start(now)
        self.lep.draw(scene, now)
        self.gust.maybe_start(now)
        self.gust.draw(frame, night, now)


def draw_pointer(poly, seg, circle):
    """A shamrock on its stem: the stem's end points at the scale, three heart
    leaves at the top. Pointer space: tip at (0, 0), pointing along +x."""
    G = (72, 170, 76); G_D = (30, 100, 44); OUT = (18, 44, 24)
    cx = -20.5
    seg([(0.4, 0), (-7, 1.2), (-14, 0.6), (cx, 0)], OUT, 2.8)
    seg([(0.4, 0), (-7, 1.2), (-14, 0.6), (cx, 0)], G_D, 1.5)
    for ang in (math.pi, math.pi / 3, -math.pi / 3):
        pts = []
        for i in range(40):
            t = i / 40 * 2 * math.pi
            hx = 16 * math.sin(t) ** 3
            hy = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            ux, uy = hx * 0.29, (hy - 17) * 0.29
            ca, sa = math.cos(ang), math.sin(ang)
            pts.append((cx + ca * (-uy) - sa * ux, sa * (-uy) + ca * ux))
        seg(pts + [pts[0]], OUT, 1.3)
        poly(pts, G)
        seg([(cx, 0), (cx + math.cos(ang) * 5.2, math.sin(ang) * 5.2)], G_D, 0.6)
    circle(cx, 0, 1.1, G_D)
