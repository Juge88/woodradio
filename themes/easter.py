"""Easter - the spring garden.

A fresh build (none of the old bunting/flanking-egg art): a soft moonlit
blue-violet face at night, pale spring cream by day, with a loose clump of
tulips and daffodils and a watering can on the left, a pink flowering tree
on a green hill on the right (a big spring moon behind it at night), clouds
by day, and painted eggs tucked into the grass either side of the logo.
The needle is a carrot.

Animations (Decor):
  bunny       hops in, sniffs around, hides a new egg in the grass, hops off
              (the hidden eggs pile up through the day, then start over)
  hatching    one egg wobbles, a chick pops out of the shell, looks around
              and ducks back in
  butterflies by day, a pair flutters across the flowers
  peek        a bunny's ears poke up out of a leafy clump in the flower bed,
              then its face - it looks one way, the other, and ducks back down

Shows from 9 days before Easter Sunday through the Monday after.
"""

import datetime
import math
import random
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from radio import state as _state
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from themes.gust import Gust
from themes.base import _theme_forced

S = SCALE
_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
EASTER_MODE = "auto"   # "auto" (~9 days before Easter Sunday through the Monday after) | "on" | "off"

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
BUNNY_EVERY = (120, 240)          # the bunny
HATCH_EVERY = (120, 240)          # the hatching chick
BUTTERFLIES_EVERY = (90, 180)     # the butterflies (by day)
PEEK_EVERY = (70, 150)            # bunny ears pop up out of the flower bed
CHICK_EGG = 2          # which of the eggs in EGGS is the one that hatches (Decor draws it)

def _easter_sunday(year):
    """Western (Gregorian) Easter Sunday for a given year - the Anonymous
    Gregorian algorithm (Meeus/Jones/Butcher), the standard closed-form way
    to compute it without a lookup table."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


def easter_active():
    forced = _theme_forced("easter")
    if forced is not None:
        return forced
    if EASTER_MODE == "on":
        return True
    if EASTER_MODE == "off":
        return False
    now = datetime.datetime.now()
    today = now.date()
    easter = _easter_sunday(now.year)
    start = easter - datetime.timedelta(days=9)
    end = easter + datetime.timedelta(days=1)
    return start <= today <= end




LOOK = {
    "night": dict(bg=(18, 20, 40), glow=(52, 52, 96), text=(236, 226, 252), dim=(178, 168, 212)),
    "day": dict(bg=(238, 244, 230), glow=(250, 253, 244), text=(46, 92, 58), dim=(104, 134, 102), logo=(186, 88, 136)),
}
OUTL = (40, 34, 44)
C = {
    True: dict(back=(36, 44, 74), front=(28, 36, 52), grass=(40, 52, 66), fence=(170, 176, 204), fence_sh=(120, 124, 158),
               tree=(58, 44, 52), blossom=[(150, 110, 150), (112, 82, 124), (190, 150, 190)], moon=(238, 234, 212),
               cloud=None, can=(96, 118, 140), can_d=(70, 88, 108), stem=(52, 84, 70),
               petals=[(196, 110, 150), (220, 196, 110), (200, 90, 110), (210, 206, 226)], mute=0.62),
    False: dict(back=(186, 218, 150), front=(150, 196, 112), grass=(116, 170, 88), fence=(252, 252, 246), fence_sh=(206, 208, 200),
                tree=(132, 96, 74), blossom=[(252, 214, 228), (236, 162, 190), (255, 236, 242)], moon=None,
                cloud=(255, 255, 255), can=(120, 170, 200), can_d=(84, 130, 160), stem=(84, 150, 74),
                petals=[(236, 110, 160), (250, 214, 60), (224, 60, 76), (252, 250, 246)], mute=1.0),
}
EGGS = [(136, 304, 0), (170, 312, 1), (312, 311, 2), (352, 303, 3), (436, 305, 4), (466, 309, 5)]
EGG_COLS = [((246, 170, 196), (255, 236, 150)), ((150, 204, 240), (255, 255, 255)), ((250, 222, 110), (236, 120, 160)),
            ((176, 222, 150), (255, 250, 220)), ((206, 176, 238), (255, 230, 120)), ((255, 190, 140), (150, 204, 240))]


def ground_y(x):
    xf = x / WIDTH
    return 288 - 8 * math.sin(xf * math.pi * 1.2 + 0.2) - 6 * abs(xf - 0.5)


def back_y(x):
    k = min(1.0, max(0.0, (x - 150) / 200.0))
    k = k * k * (3 - 2 * k)
    return ground_y(x) - k * (44 + 12 * math.sin(x / 60.0))


def mix(c, bg, a):
    return tuple(int(c[i] * a + bg[i] * (1 - a)) for i in range(3))


def egg_sprite(i, night, w=15, h=19):
    s = 4
    im = Image.new("RGBA", ((w + 2) * s, (h + 2) * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    base, band = EGG_COLS[i % len(EGG_COLS)]
    if night:
        base, band = mix(base, (40, 44, 80), 0.6), mix(band, (40, 44, 80), 0.6)
    pts = []
    for k in range(48):
        t = k / 48 * 2 * math.pi
        y = -math.cos(t)
        pts.append(((1 + w / 2 + math.sin(t) * w / 2 * (1 - 0.12 * max(0, -y))) * s, (1 + h / 2 + y * h / 2) * s))
    d.polygon(pts, fill=base + (255,), outline=OUTL + (255,), width=int(0.8 * s))
    mask = Image.new("L", im.size, 0); ImageDraw.Draw(mask).polygon(pts, fill=255)
    deco = Image.new("RGBA", im.size, (0, 0, 0, 0)); dd = ImageDraw.Draw(deco)
    style = i % 3
    cy = (1 + h * 0.55) * s
    if style == 0:        # zigzag band
        zz = [((1 + j * w / 6) * s, cy + (1.4 if j % 2 else -1.4) * s) for j in range(7)]
        dd.line(zz, fill=band + (255,), width=int(1.6 * s))
    elif style == 1:      # two stripes
        for yy in (h * 0.4, h * 0.68):
            dd.line([(0, (1 + yy) * s), ((w + 2) * s, (1 + yy) * s)], fill=band + (255,), width=int(1.4 * s))
    else:                 # dots
        for dx, dy in ((0.3, 0.5), (0.7, 0.45), (0.5, 0.75), (0.5, 0.28)):
            x, y = (1 + w * dx) * s, (1 + h * dy) * s
            dd.ellipse([x - 1.1 * s, y - 1.1 * s, x + 1.1 * s, y + 1.1 * s], fill=band + (255,))
    im.paste(deco, (0, 0), Image.fromarray(np.minimum(np.asarray(deco.split()[3]), np.asarray(mask))))
    d = ImageDraw.Draw(im)
    d.polygon(pts, outline=OUTL + (255,), width=int(0.8 * s))
    d.ellipse([(1 + w * 0.22) * s, (1 + h * 0.18) * s, (1 + w * 0.4) * s, (1 + h * 0.34) * s], fill=(255, 255, 255, 150))
    return im.resize((w + 2, h + 2), Image.LANCZOS)


# The leafy clump in the flower bed the bunny peeks out of (screen px). Drawn
# into the scene, and drawn again over the bunny while it peeks so it looks
# like it's behind the leaves.
PEEK_X = 101


def _clump_shapes():
    """[(polygon, colour key)] for the clump, back to front."""
    gx, gy = PEEK_X, ground_y(PEEK_X) + 4
    leaves = []
    for dx, h, lean in ((-15, 14, -6), (-9, 19, -3), (-3, 22, 1), (4, 20, 4), (10, 17, 6), (15, 12, 7)):
        bx = gx + dx
        leaves.append(([(bx - 3.2, gy), (bx + lean * 0.4 - 1.6, gy - h * 0.55), (bx + lean, gy - h),
                        (bx + lean * 0.4 + 2.2, gy - h * 0.5), (bx + 3.2, gy)], "leaf"))
    leaves.append(([(gx - 19, gy + 1), (gx - 14, gy - 7), (gx, gy - 9), (gx + 14, gy - 7), (gx + 19, gy + 1)], "mound"))
    return leaves


def _clump_cols(night):
    c = C[night]
    return {"leaf": c["stem"], "mound": tuple(int(v * 0.86) for v in c["stem"])}


def _build_scene(night):
    c = C[night]
    s = 4
    im = Image.new("RGBA", (WIDTH * s, HEIGHT * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def P(pts, col, out=True, w=0.8):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,), outline=OUTL + (255,) if out else None,
                  width=int(w * s) if out else 0)

    def E(x0, y0, x1, y1, col, out=True, w=0.8):
        d.ellipse([x0 * s, y0 * s, x1 * s, y1 * s], fill=col + (255,), outline=OUTL + (255,) if out else None,
                  width=int(w * s) if out else 0)

    def Ln(pts, col, w):
        d.line([(x * s, y * s) for x, y in pts], fill=col + (255,), width=max(1, int(w * s)), joint="curve")

    # sky pieces: moon at night, clouds by day
    if night:
        glow = Image.new("L", im.size, 0)
        ImageDraw.Draw(glow).ellipse([(420 - 46) * s, (96 - 46) * s, (420 + 46) * s, (96 + 46) * s], fill=70)
        glow = glow.filter(ImageFilter.GaussianBlur(14 * s))
        lay = Image.new("RGBA", im.size, (220, 214, 250, 0)); lay.putalpha(glow); im.alpha_composite(lay)
        d = ImageDraw.Draw(im)
        E(392, 68, 448, 124, c["moon"], out=False)
        for cx, cy, r in ((408, 86, 6), (428, 104, 4), (432, 80, 3)):
            E(cx - r, cy - r, cx + r, cy + r, (218, 214, 196), out=False)
    else:
        for cx, cy, sc in ((408, 70, 1.0), (36, 44, 0.8)):
            pts = []
            for dx, dy, r in ((-20, 4, 11), (-6, -4, 14), (10, -1, 12), (22, 5, 9)):
                pts.append((cx + dx * sc, cy + dy * sc, r * sc))
            for x, y, r in pts:
                E(x - r, y - r, x + r, y + r, (206, 222, 226), out=False)
            for x, y, r in pts:
                E(x - r + 0.8, y - r - 1.2, x + r - 0.8, y + r - 1.8, c["cloud"], out=False)
            d.rectangle([(cx - 30 * sc) * s, (cy + 5 * sc) * s, (cx + 31 * sc) * s, (cy + 14 * sc) * s], fill=(0, 0, 0, 0))
            Ln([(cx - 30 * sc, cy + 5 * sc), (cx + 30 * sc, cy + 5 * sc)], (206, 222, 226), 1.2)
    # back hill on the right with the flowering tree
    pts = [(x, back_y(x)) for x in range(140, 490, 4)]
    P(pts + [(490, HEIGHT + 2), (140, HEIGHT + 2)], c["back"], out=False)
    tx, ty = 432, back_y(432) + 2
    K = 1.5
    trunk = [(-5, 0), (-3, -30), (-12, -44), (-8, -46), (0, -36), (6, -50), (10, -48), (4, -30), (5, 0)]
    P([(tx + x * K, ty + y * K) for x, y in trunk], c["tree"])
    lobes = [(tx + x * K, ty + y * K, r * K) for x, y, r in
             ((-24, -50, 16), (0, -64, 20), (22, -52, 16), (-10, -42, 12), (12, -40, 12))]
    mask = Image.new("L", im.size, 0); md = ImageDraw.Draw(mask)
    for x, y, r in lobes:
        md.ellipse([(x - r) * s, (y - r) * s, (x + r) * s, (y + r) * s], fill=255)
    edge = mask.filter(ImageFilter.MaxFilter(5))
    im.paste(Image.new("RGBA", im.size, OUTL + (255,)), (0, 0), edge)
    im.paste(Image.new("RGBA", im.size, c["blossom"][1] + (255,)), (0, 0), mask)
    hi = Image.new("L", im.size, 0); hd = ImageDraw.Draw(hi)
    for x, y, r in lobes:
        hd.ellipse([(x - r * 0.7 - 3) * s, (y - r * 0.7 - 4) * s, (x + r * 0.7 - 3) * s, (y + r * 0.7 - 4) * s], fill=255)
    hi = Image.fromarray(np.minimum(np.asarray(hi), np.asarray(mask)))
    im.paste(Image.new("RGBA", im.size, c["blossom"][0] + (255,)), (0, 0), hi)
    d = ImageDraw.Draw(im)
    rng = random.Random(4)
    for _ in range(80):
        x, y = rng.uniform(tx - 64, tx + 64), rng.uniform(ty - 130, ty - 40)
        if 0 <= x < WIDTH and 0 <= y < HEIGHT and mask.getpixel((int(x * s), int(y * s))):
            r = rng.uniform(0.8, 1.5); E(x - r, y - r, x + r, y + r, c["blossom"][2], out=False)
    # front meadow
    pts = [(x, ground_y(x)) for x in range(-5, 490, 4)]
    P(pts + [(490, HEIGHT + 2), (-5, HEIGHT + 2)], c["front"], out=False)
    Ln(pts, c["grass"], 1.4)
    # a loose clump of tulips and daffodils in the corner
    rng = random.Random(11)
    F = 1.7
    spots = [(8, 50, 0), (24, 70, 1), (40, 58, 2), (56, 44, 1), (74, 64, 0), (92, 40, 3), (110, 52, 1), (130, 34, 2)]
    for x, h, i in spots:
        gy = ground_y(x) + 3
        top = gy - h
        lean = rng.uniform(-3, 3)
        top_x = x + lean
        Ln([(x, gy), (x + lean * 0.4, gy - h * 0.5), (top_x, top)], OUTL, 3.2)
        Ln([(x, gy), (x + lean * 0.4, gy - h * 0.5), (top_x, top)], c["stem"], 1.8)
        side = 1 if i % 2 else -1
        P([(x, gy - 2), (x + side * 9, gy - h * 0.55), (x + side * 1, gy - 10)], c["stem"], w=0.7)     # leaf
        x = top_x
        col = c["petals"][i % 4]
        if i % 4 == 1:     # daffodil: petals + trumpet
            for a in range(6):
                ang = a / 6 * 2 * math.pi
                px_, py_ = x + 3.6 * F * math.cos(ang), top + 3.6 * F * math.sin(ang)
                E(px_ - 2.6 * F, py_ - 2.6 * F, px_ + 2.6 * F, py_ + 2.6 * F, col, w=0.7)
            E(x - 2.4 * F, top - 2.4 * F, x + 2.4 * F, top + 2.4 * F,
              mix((246, 150, 40), (40, 44, 80), c["mute"]) if night else (246, 150, 40), w=0.7)
        else:              # tulip cup
            P([(x + dx * F, top + dy * F) for dx, dy in ((-4, -3), (-4.5, 2), (-2, 5), (2, 5), (4.5, 2), (4, -3),
                                                         (2, -1), (0, -4), (-2, -1))], col, w=0.8)
    # the leafy clump the bunny peeks out of
    cols = _clump_cols(night)
    for pts, key in _clump_shapes():
        P(pts, cols[key], w=0.7)
    # watering can in the corner
    cx, cy = 150, ground_y(150) + 6
    W_ = 1.5

    def cp(pts):
        return [(cx + x * W_, cy + y * W_) for x, y in pts]
    P(cp([(-12, 0), (-13, -16), (9, -16), (8, 0)]), c["can"], w=1.0)
    Ln(cp([(8, -5), (20, -18)]), OUTL, 5.0); Ln(cp([(8, -5), (20, -18)]), c["can"], 3.0)
    P(cp([(18, -21), (24, -20), (21, -15)]), c["can_d"])
    d.arc([(cx - 10 * W_) * s, (cy - 26 * W_) * s, (cx + 6 * W_) * s, (cy - 10 * W_) * s], 180, 360,
          fill=OUTL + (255,), width=int(3.2 * s))
    Ln(cp([(-13, -11), (9, -11)]), c["can_d"], 1.6)
    # grass tufts along the bottom
    rng = random.Random(5)
    for _ in range(46):
        x = rng.uniform(0, WIDTH); gy = ground_y(x) + rng.uniform(6, 24)
        for k in (-1, 0, 1):
            Ln([(x, gy), (x + k * 2.2, gy - rng.uniform(3, 6))], c["grass"], 0.9)
    lay = im.resize((SW, SH), Image.LANCZOS)
    # eggs tucked in the grass
    for x, y, i in EGGS:
        if i == CHICK_EGG:          # this one is Decor's - it can hatch
            continue
        e = egg_sprite(i, night)
        e2 = e.resize((e.width * S, e.height * S), Image.LANCZOS)
        lay.alpha_composite(e2, (int((x - e.width / 2) * S), int((y - e.height) * S)))
        g = ImageDraw.Draw(lay)
        for k in (-4, -1, 2, 5):
            g.line([((x + k) * S, (y + 1) * S), ((x + k + 0.8) * S, (y - 3) * S)], fill=c["grass"] + (255,), width=2 * S // 2)
    return lay


def draw_pointer(poly, seg, circle):
    OUT = (70, 30, 14)
    ORANGE = (240, 120, 30)
    ORANGE_D = (196, 84, 20)
    GREEN = (70, 150, 60)
    GREEN_D = (38, 92, 36)
    root = [(0.6, 0), (-6, -2.2), (-14, -3.6), (-21, -4.4), (-23, -3.2), (-23, 3.2), (-21, 4.4), (-14, 3.6), (-6, 2.2)]
    seg(root + [root[0]], OUT, 1.8)
    poly(root, ORANGE)
    poly([(-3, -0.2), (-14, 0.4), (-21, 1.6), (-21, 3.6), (-14, 3.0), (-6, 1.6)], ORANGE_D)   # shade side
    for x, w in ((-7, 1.6), (-12, 2.4), (-17, 3.2)):
        seg([(x, -w), (x - 1.2, -w * 0.3)], OUT, 0.7)
        seg([(x - 1.5, w * 0.2), (x - 0.4, w)], OUT, 0.7)
    for a in (-0.5, 0.0, 0.5):
        tip = (-23 - 12 * math.cos(a), 12 * math.sin(a))
        mid = (-23 - 6 * math.cos(a), 6 * math.sin(a))
        leaf = [(-23, -0.6), (mid[0] - 1.8 * math.sin(a), mid[1] - 2.2 * math.cos(a)), tip,
                (mid[0] + 1.8 * math.sin(a), mid[1] + 2.2 * math.cos(a)), (-23, 0.6)]
        seg(leaf + [leaf[0]], GREEN_D, 1.2)
        poly(leaf, GREEN)
        seg([(-23, 0), mid], GREEN_D, 0.5)


def bunny(pose="sit", facing_left=True):
    s = 4
    W, H = 34, 30
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    FUR, FUR_D, BELLY, PINK = (176, 150, 132), (140, 114, 98), (236, 224, 212), (238, 164, 176)
    O = OUTL + (255,)

    def E(x0, y0, x1, y1, col, out=True):
        d.ellipse([x0 * s, y0 * s, x1 * s, y1 * s], fill=col + (255,), outline=O if out else None, width=int(0.8 * s) if out else 0)

    def P(pts, col):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,), outline=O, width=int(0.8 * s))
    E(26, 17, 33, 24, (252, 250, 246))                        # cotton tail
    E(12, 12, 30, 29, FUR)                                    # body
    E(21, 20, 31, 29.5, FUR_D)                                # haunch
    E(6, 26, 17, 29.5, FUR)                                   # front paws
    head_y = 9 if pose == "sit" else 13
    P([(12, head_y), (9, head_y - 13), (12.5, head_y - 14), (15, head_y)], FUR)   # back ear
    P([(14, head_y), (15, head_y - 14), (18.5, head_y - 13), (17.5, head_y)], FUR)  # front ear
    d.polygon([(15.9 * s, (head_y - 1) * s), (16.4 * s, (head_y - 11) * s), (17.4 * s, (head_y - 10.4) * s), (16.9 * s, (head_y - 1) * s)], fill=PINK + (255,))
    E(4, head_y - 2, 19, head_y + 11, FUR)                    # head
    E(3.5, head_y + 4, 11, head_y + 11, BELLY, out=False)     # muzzle
    E(8, head_y + 1.4, 10.4, head_y + 3.8, (30, 22, 24), out=False)   # eye
    E(8.7, head_y + 1.8, 9.5, head_y + 2.6, (255, 255, 255), out=False)
    E(3, head_y + 4.2, 5.4, head_y + 6.2, PINK)               # nose
    spr = im.resize((W, H), Image.LANCZOS)
    return spr if facing_left else spr.transpose(Image.FLIP_LEFT_RIGHT)


def chick_egg(night):
    s = 4
    W, H = 16, 22
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    O = OUTL + (255,)
    Y = (255, 222, 70)
    d.ellipse([3.5 * s, 3 * s, 12.5 * s, 12 * s], fill=Y + (255,), outline=O, width=int(0.8 * s))   # chick head
    d.polygon([(3 * s, 7.4 * s), (0.6 * s, 8.4 * s), (3.2 * s, 9.2 * s)], fill=(246, 140, 40, 255), outline=O)
    d.ellipse([5.4 * s, 5.8 * s, 7 * s, 7.4 * s], fill=(30, 22, 24, 255))
    d.polygon([(7 * s, 3.4 * s), (8 * s, 0.6 * s), (9 * s, 3.2 * s)], fill=Y + (255,), outline=O)     # tuft
    base, band = EGG_COLS[1]
    if night:
        base, band = mix(base, (40, 44, 80), 0.6), mix(band, (40, 44, 80), 0.6)
    # bottom half-shell with a zigzag top edge
    pts = [(1.5, 11)]
    for j in range(7):
        pts.append((1.5 + j * 13 / 6, 11 + (-1.8 if j % 2 else 1.4)))
    pts += [(14.5, 11), (14.5, 15), (12, 20), (8, 21.5), (4, 20), (1.5, 15)]
    d.polygon([(x * s, y * s) for x, y in pts], fill=base + (255,), outline=O, width=int(0.8 * s))
    d.line([(2 * s, 16 * s), (14 * s, 16 * s)], fill=band + (255,), width=int(1.4 * s))
    return im.resize((W, H), Image.LANCZOS)


def butterfly(col):
    s = 4
    W = 14
    im = Image.new("RGBA", (W * s, W * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    O = OUTL + (255,)
    for sx in (-1, 1):
        cx = 7 + sx * 3.4
        d.ellipse([(cx - 3.4) * s, 1.5 * s, (cx + 3.4) * s, 7.8 * s], fill=col + (255,), outline=O, width=int(0.7 * s))
        cx = 7 + sx * 2.6
        d.ellipse([(cx - 2.6) * s, 6.4 * s, (cx + 2.6) * s, 11.4 * s], fill=col + (255,), outline=O, width=int(0.7 * s))
        d.ellipse([(7 + sx * 3.4 - 1) * s, 3.6 * s, (7 + sx * 3.4 + 1) * s, 5.6 * s], fill=(255, 255, 255, 220))
    d.line([(7 * s, 2.5 * s), (7 * s, 11 * s)], fill=O, width=int(1.4 * s))
    d.line([(7 * s, 3 * s), (5 * s, 0.5 * s)], fill=O, width=int(0.5 * s))
    d.line([(7 * s, 3 * s), (9 * s, 0.5 * s)], fill=O, width=int(0.5 * s))
    return im.resize((W, W), Image.LANCZOS)



_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


# ---------------------------------------------------------------------------
# Sprites (built once, cached)
# ---------------------------------------------------------------------------
_sprite_cache = {}


def _cached(key, build):
    if key not in _sprite_cache:
        _sprite_cache[key] = build()
    return _sprite_cache[key]


def _bunny_sprite(facing_left):
    def build():
        b = bunny("sit", facing_left)
        return b.resize((int(b.width * 1.5), int(b.height * 1.5)), Image.LANCZOS)
    return _cached(("bunny", facing_left), build)


def _egg(i, night):
    return _cached(("egg", i, night), lambda: egg_sprite(i, night))


def _chick(night):
    def build():
        ch = chick_egg(night)
        return ch.resize((int(ch.width * 1.4), int(ch.height * 1.4)), Image.LANCZOS)
    return _cached(("chick", night), build)


def _fly(colour, wide):
    def build():
        b = butterfly(colour).resize((20, 20), Image.LANCZOS)
        return b if wide else b.resize((9, 20), Image.LANCZOS)
    return _cached(("fly", colour, wide), build)


# ---------------------------------------------------------------------------
# Bunny: hops in from the right, sniffs, hides an egg, hops off.
# ---------------------------------------------------------------------------
HIDE_SLOTS = [(388, 317, 3), (100, 318, 5), (412, 319, 0), (60, 319, 1)]    # (x, y, egg style) - clear grass, away from the logo


class BunnyVisit:
    SPEED = 70.0       # px/s along the ground
    HOP = 0.55         # seconds per hop
    SNIFF = 4.0

    def __init__(self):
        self.phase = None       # in | sniff | out
        self.x = 0.0
        self.t0 = 0.0
        self.stop_x = 300.0
        self.hidden = []        # eggs hidden so far
        self.day = None
        self.next_at = time.time() + _rng.uniform(*BUNNY_EVERY)

    def active(self):
        return self.phase is not None

    def maybe_start(self, now, other_active=False):
        if self.phase is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            today = datetime.date.today()
            if self.day != today or len(self.hidden) >= len(HIDE_SLOTS):
                self.hidden, self.day = [], today
            self.slot = HIDE_SLOTS[len(self.hidden)]
            self.stop_x = self.slot[0] + 26
            self.x = float(WIDTH + 10)
            self.phase, self.t0 = "in", now

    def _hop_y(self, k):
        u = (k / self.HOP) % 1.0
        return 9 * 4 * u * (1 - u)

    def draw(self, frame, night_mode, now, dt):
        if self.phase is None:
            return
        dt = min(dt, 0.1)
        k = now - self.t0
        if self.phase == "in":
            self.x -= self.SPEED * dt
            lift = self._hop_y(k)
            if self.x <= self.stop_x:
                self.x, self.phase, self.t0 = self.stop_x, "sniff", now
        elif self.phase == "sniff":
            lift = 0.0
            if k > self.SNIFF:
                self.hidden.append(self.slot)          # the egg is left behind
                self.phase, self.t0 = "out", now
        else:
            self.x += self.SPEED * 1.3 * dt
            lift = self._hop_y(k)
            if self.x > WIDTH + 12:
                self.phase = None
                self.next_at = now + _rng.uniform(*BUNNY_EVERY)
                return
        spr = _bunny_sprite(self.phase != "out")
        if self.phase == "sniff":
            lift = 1.0 if int(k * 3) % 2 else 0.0      # little nose twitches
        feet = ground_y(self.x) + 22
        frame.paste(spr, (int(round(self.x)), int(round(feet - spr.height - lift))), spr)

    def draw_hidden(self, frame, night_mode):
        for x, y, style in self.hidden:
            e = _egg(style, bool(night_mode))
            frame.paste(e, (int(x - e.width / 2), int(y - e.height)), e)


# ---------------------------------------------------------------------------
# Hatching: the egg wobbles, cracks, a chick looks out, then ducks back in.
# ---------------------------------------------------------------------------
class Hatch:
    X, Y = 312, 311
    WOBBLE, OUT = 2.6, 7.0

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*HATCH_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            self.t0 = now

    def draw(self, frame, night_mode, now):
        night = bool(night_mode)
        e = now - self.t0 if self.t0 is not None else -1
        if self.t0 is not None and e > self.WOBBLE + self.OUT + 1.2:
            self.t0 = None
            self.next_at = now + _rng.uniform(*HATCH_EVERY)
            e = -1
        if e < 0 or e < self.WOBBLE or e > self.WOBBLE + self.OUT:
            egg = _egg(CHICK_EGG, night)
            dx = 0
            if 0 <= e < self.WOBBLE:                       # rocking side to side, faster as it goes
                dx = int(round(1.6 * math.sin(e * (8 + 4 * e))))
            frame.paste(egg, (int(self.X - egg.width / 2) + dx, int(self.Y - egg.height)), egg)
            return
        ch = _chick(night)
        bob = 1 if int((e - self.WOBBLE) * 2.5) % 2 else 0   # looks around
        frame.paste(ch, (int(self.X - ch.width / 2), int(self.Y + 3 - ch.height) - bob), ch)


# ---------------------------------------------------------------------------
# Butterflies: by day, a pair flutters across the flowers.
# ---------------------------------------------------------------------------
class Butterflies:
    SECONDS = 22.0
    COLOURS = ((250, 196, 60), (160, 196, 250))

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*BUTTERFLIES_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, night_mode):
        if self.t0 is None and now >= self.next_at:
            if night_mode:
                self.next_at = now + 120
                return
            self.t0 = now

    def draw(self, frame, now):
        if self.t0 is None:
            return
        k = now - self.t0
        if k > self.SECONDS:
            self.t0 = None
            self.next_at = now + _rng.uniform(*BUTTERFLIES_EVERY)
            return
        u = k / self.SECONDS
        for i, col in enumerate(self.COLOURS):
            uu = u - i * 0.06
            if not 0 <= uu <= 1:
                continue
            x = 12 + uu * 250 + 10 * math.sin(uu * 21 + i)
            y = 205 + 22 * math.sin(uu * 11 + i * 2) + 12 * i
            spr = _fly(col, int((now + i * 0.11) * 6) % 2 == 0)
            frame.paste(spr, (int(x - spr.width / 2), int(y - spr.height / 2)), spr)


# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "easter"
active = easter_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "soft"


def boot_touch(decor, at, night_mode):
    """Butterflies by day; by night the egg starts to wobble and hatch."""
    if night_mode:
        decor.hatch.next_at = at
    else:
        decor.flies.next_at = at



# ---------------------------------------------------------------------------
# Peek: a bunny's ears poke up out of the clump, then its face; it looks one
# way, then the other, and ducks back down.
# ---------------------------------------------------------------------------
def _peek_sprite(night, facing_left, wiggle):
    def build():
        s = 4
        W, H = 26, 34
        im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        FUR, BELLY, PINK = (176, 150, 132), (236, 224, 212), (238, 164, 176)
        if night:
            FUR, BELLY, PINK = mix(FUR, (40, 44, 80), 0.62), mix(BELLY, (40, 44, 80), 0.62), mix(PINK, (40, 44, 80), 0.62)
        O = OUTL + (255,)

        def E(x0, y0, x1, y1, col, out=True):
            d.ellipse([x0 * s, y0 * s, x1 * s, y1 * s], fill=col + (255,), outline=O if out else None,
                      width=int(0.8 * s) if out else 0)

        def P(pts, col, out=True):
            d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,), outline=O if out else None,
                      width=int(0.8 * s) if out else 0)
        tip = 1.5 if wiggle else 0.0
        P([(8, 15), (6 - tip, 1), (10, 0.6), (11.5, 15)], FUR)                    # ears
        P([(14, 15), (15.5, 0.6), (19.5 + tip, 1.5), (17.5, 15)], FUR)
        P([(8.6, 13), (7.6 - tip, 3), (9.6, 2.6), (10.4, 13)], PINK, out=False)
        P([(15, 13), (16.2, 2.6), (18.2 + tip, 3.2), (16.6, 13)], PINK, out=False)
        E(4, 12, 22, 29, FUR)                                                       # head
        E(4.5, 20, 12, 28, BELLY, out=False)                                        # muzzle
        E(8, 16, 10.6, 18.6, (30, 22, 24), out=False)
        E(8.7, 16.5, 9.5, 17.3, (255, 255, 255), out=False)
        E(15.4, 16, 18, 18.6, (30, 22, 24), out=False)
        E(16.1, 16.5, 16.9, 17.3, (255, 255, 255), out=False)
        E(4, 20.6, 6.6, 22.8, PINK)                                                 # nose
        spr = im.resize((W, H), Image.LANCZOS)
        return spr if facing_left else spr.transpose(Image.FLIP_LEFT_RIGHT)
    return _cached(("peek", night, facing_left, wiggle), build)


def _clump_sprite(night):
    def build():
        from themes.drawkit import Pen
        x0, y0 = PEEK_X - 24, ground_y(PEEK_X) - 22
        p = Pen(48, 30, ox=x0, oy=y0, ink=OUTL)
        cols = _clump_cols(night)
        for pts, key in _clump_shapes():
            p.shape(pts, cols[key], w=0.7, it=0)
        return p.out(), int(x0), int(y0)
    return _cached(("clump", night), build)


class Peek:
    SECONDS = 5.6

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + random.uniform(*PEEK_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and _state.on_face:
            if other_active:
                self.next_at = now + 15
                return
            self.t0 = now

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS or not _state.on_face:       # (it belongs to the flower bed - clock face only)
            self.t0 = None
            self.next_at = now + random.uniform(*PEEK_EVERY)
            return
        night = bool(night_mode)
        # how much is showing above the clump: ears first, then the face, then down
        if e < 0.7:
            up = 15 * (e / 0.7)
        elif e < 1.3:
            up = 15 + 12 * ((e - 0.7) / 0.6)
        elif e < 4.6:
            up = 27 + (1.0 if int(e * 3) % 4 == 0 else 0.0)
        else:
            up = 27 * max(0.0, 1 - (e - 4.6) / 0.5)
        if up < 1:
            return
        facing_left = not (2.4 < e < 3.6)
        wiggle = 1.3 < e < 4.6 and int(e * 6) % 5 == 0
        spr = _peek_sprite(night, facing_left, wiggle)
        base = ground_y(PEEK_X) - 6                      # it sits down in the clump, below this
        vis = int(round(min(up, spr.height)))
        part = spr.crop((0, 0, spr.width, vis))
        frame.paste(part, (int(PEEK_X - spr.width / 2), int(base - vis)), part)
        clump, cx, cy = _clump_sprite(night)
        frame.paste(clump, (cx, cy), clump)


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
        self.gust = Gust([("blossom", (250, 190, 210)), ("blossom", (252, 246, 246)), ("blossom", (206, 184, 236)), ("petal", (250, 176, 200)), ("petal", (252, 236, 150))])      # blows across the screen - and the one thing over album art
        self.bunny = BunnyVisit()
        self.hatch = Hatch()
        self.flies = Butterflies()
        self.peek = Peek()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        self.peek.maybe_start(now, other_active=self.bunny.active())
        self.peek.draw(frame, night_mode, now)
        face = _state.on_face             # the hidden eggs and the hatching egg sit in the grass
        self.bunny.maybe_start(now, other_active=self.hatch.active())
        if face:
            self.hatch.maybe_start(now, other_active=self.bunny.active())
        self.flies.maybe_start(now, night_mode)
        scene = _offstage(frame)
        self.bunny.draw_hidden(scene, night_mode)
        self.hatch.draw(scene, night_mode, now)
        self.bunny.draw(frame, night_mode, now, dt)
        self.flies.draw(frame, now)
        self.gust.maybe_start(now)
        self.gust.draw(frame, night_mode, now)
