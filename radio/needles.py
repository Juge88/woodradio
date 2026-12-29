"""The holidays' needles. Each is a real needle, like the plain face's: slim, standing up from behind the name, with its
point in among the marks - and made of something that belongs to the day.

They're painted ten times their size with light on them from up and to the left, then brought down, so they come
out smooth. That's done beforehand (python3 -m radio.needles, after changing one) and kept in needle_art/, as it'd take the Pi
a moment. Measured in screen pixels from the plain needle's own spot: across to the right, and down; the point's at
(0, -27) and everything below about 12 is behind the name.
"""
import functools
import math
import os

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

S = 12                             # painted this much bigger
ART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "needle_art")
LEFT, UP, WIDE, TALL = 18, 40, 36, 68         # the room there is round the spot
TIP, BASE = -27.0, 26.0


class Paint:
    def __init__(self, night):
        self.night = night
        self.rgb = np.zeros((TALL * S, WIDE * S, 3), np.float32)
        self.a = np.zeros((TALL * S, WIDE * S), np.float32)

    @staticmethod
    def _at(pts):
        return [((x + LEFT) * S, (y + UP) * S) for x, y in pts]

    def mask(self, *polys, lines=(), dots=()):
        m = Image.new("L", (WIDE * S, TALL * S), 0)
        d = ImageDraw.Draw(m)
        for p in polys:
            d.polygon(self._at(p), fill=255)
        for pts, wide in lines:
            q = self._at(pts)
            d.line(q, fill=255, width=max(1, int(round(wide * S))), joint="curve")
            r = wide * S / 2.0
            for x, y in (q[0], q[-1]):
                d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        for x, y, r in dots:
            (cx, cy), = self._at([(x, y)])
            d.ellipse([cx - r * S, cy - r * S, cx + r * S, cy + r * S], fill=255)
        return m

    def lay(self, mask, colour, round_=0.9, shine=0.0, edge=0.42, inside=None, solid=1.0):
        """A piece, in this colour. round_: how rounded its edges are, in pixels. shine: how much it glints. edge: how
        dark its outline is (0 for none). inside: only where this other mask is."""
        if inside is not None:
            mask = ImageChops.multiply(mask, inside)
        if edge:
            rim = mask.filter(ImageFilter.MaxFilter(2 * int(0.42 * S) + 1)) if inside is None else mask
            self._put(rim, np.array(colour, np.float32) * (1 - edge) * 0.62, 1.0)
        if round_:
            b = np.asarray(mask.filter(ImageFilter.GaussianBlur(round_ * S)), np.float32) / 255
            gx, gy = np.zeros_like(b), np.zeros_like(b)
            gx[:, 1:-1], gy[1:-1] = b[:, 2:] - b[:, :-2], b[2:] - b[:-2]
            k = round_ * S * 1.25
            slope = (gx * 0.85 + gy * 0.5) * k                       # + facing the light
            light = 1.0 + np.clip(slope, -0.45, 0.45)
            c = np.array(colour, np.float32)[None, None] * light[..., None]
            c += 255 * shine * np.clip(slope - 0.10, 0, 1)[..., None] * 2.2
        else:
            c = np.array(colour, np.float32)
        self._put(mask, c, solid)
        return mask

    def _put(self, mask, colour, solid):
        m = np.asarray(mask, np.float32) / 255 * solid
        self.rgb = self.rgb * (1 - m[..., None]) + np.minimum(colour, 255) * m[..., None]            # (premultiplied)
        self.a = self.a * (1 - m) + m

    def picture(self, per_pixel):
        k = S // per_pixel
        small = lambda q: q.reshape(TALL * per_pixel, k, WIDE * per_pixel, k, -1).mean((1, 3))
        a = small(self.a)[..., 0]
        c = small(self.rgb) / np.maximum(a, 1e-3)[..., None]
        return Image.fromarray(np.dstack([np.clip(c, 0, 255), a * 255]).astype(np.uint8), "RGBA")


def _shaft(top, wide=1.25, base=2.0):
    return [(-wide * 0.55, top), (wide * 0.55, top), (base, BASE), (-base, BASE)]


GOLD = (222, 168, 66)


def _curve(*pts, n=14):
    """A smooth line through these."""
    out = []
    p = [pts[0]] + list(pts) + [pts[-1]]
    for i in range(1, len(p) - 2):
        for j in range(n):
            t = j / n
            out.append(tuple(0.5 * (2 * p[i][k] + (p[i + 1][k] - p[i - 1][k]) * t + (2 * p[i - 1][k] - 5 * p[i][k] + 4 * p[i + 1][k] - p[i + 2][k]) * t * t
                                    + (3 * p[i][k] - p[i - 1][k] - 3 * p[i + 1][k] + p[i + 2][k]) * t ** 3) for k in (0, 1)))
    return out + [pts[-1]]


def both(pts):
    """The right half of something, and the same turned over for the left."""
    return pts + [(-x, y) for x, y in reversed(pts)]


# ----------------------------------------------------------------------
def valentines(p):
    """Cupid's arrow: a gold shaft with a red heart for its head."""
    p.lay(p.mask(_shaft(-14, 1.7, 1.7)), GOLD, 0.7, 0.5)
    for y in (3.0, 6.6, 10.2):                                       # the feathers
        for side in (-1, 1):
            p.lay(p.mask([(side * 0.5, y), (side * 5.0, y + 3.4), (side * 5.0, y + 6.4), (side * 0.5, y + 3.0)]), (250, 214, 214) if y != 6.6 else (222, 60, 76), 0.6, 0, 0.35)
    p.lay(p.mask(_shaft(1, 1.7, 1.7)), GOLD, 0.7, 0.5, 0.2)
    heart = _curve((0, TIP), (2.2, -23.6), (5.2, -19.2), (5.9, -15.8), (4.3, -13.0), (1.9, -12.9), (0, -15.2))
    p.lay(p.mask(both(heart)), (214, 26, 48), 1.5, 0.55, 0.5)
    p.lay(p.mask(lines=[([(-3.0, -15.2), (-3.4, -17.0), (-2.6, -19.2)], 0.8)]), (255, 214, 214), 0, 0, 0, solid=0.75)


def thanksgiving(p):
    """An ear of wheat."""
    p.lay(p.mask(lines=[([(0, -8), (0.2, 6), (0, BASE)], 1.5)]), (206, 154, 64), 0.6, 0.2)
    for side in (-1, 1):                                             # a leaf on the stalk
        if side > 0:
            p.lay(p.mask(_curve((0, 12), (2.4, 6), (6.2, 1.4), (7.4, 1.6), (4.6, 5.4), (1.0, 12.4))), (188, 146, 62), 0.6)
    beard = [([(x * 0.4, y), (x, y - 9.5)], 0.55) for x, y in ((-4.8, -11), (4.8, -11), (-3.4, -14), (3.4, -14), (-1.8, -16.5), (1.8, -16.5), (0, -17.5))]
    p.lay(p.mask(lines=beard), (150, 96, 30), 0, 0, 0)
    grain = lambda x, y, lean, size: [(x + size * (math.cos(a) * 1.7 * math.cos(lean) - math.sin(a) * 3.2 * math.sin(lean)), y + size * (math.cos(a) * 1.7 * math.sin(lean) + math.sin(a) * 3.2 * math.cos(lean)))
                                      for a in (i * math.pi / 12 for i in range(24))]
    for i in range(6):
        y, size = -4.4 - i * 2.75, 1.0 - 0.055 * i
        for side in (-1, 1):
            p.lay(p.mask(grain(side * 2.5 * size, y + (0.7 if side > 0 else -0.5), side * 0.42, size)), (232, 178, 72), 0.8, 0.35, 0.55)
    p.lay(p.mask(grain(0, -20.4, 0, 0.92)), (240, 190, 84), 0.8, 0.35, 0.55)


def christmas(p):
    """A stick of peppermint, drawn out to a point, tied with a bow."""
    stick = p.mask([(-0.35, TIP), (0.35, TIP), (2.3, -14), (2.3, BASE), (-2.3, BASE), (-2.3, -14)])
    p.lay(stick, (252, 246, 236), 1.1, 0.2, 0.55)
    bands = [[(-4, y), (4, y - 4.2), (4, y - 1.6), (-4, y + 2.6)] for y in np.arange(TIP - 2, BASE + 6, 5.2)]
    p.lay(p.mask(*bands), (210, 30, 36), 0, 0, 0, inside=stick)
    lit = p.mask(lines=[([(-0.9, -13), (-1.0, BASE)], 0.7)])
    p.lay(lit, (255, 255, 255), 0, 0, 0, inside=stick, solid=0.5)
    green = (36, 128, 66)
    for side in (-1, 1):
        p.lay(p.mask(_curve((0, 5), (side * 2.4, 8.4), (side * 5.0, 12.4), (side * 3.0, 12.6), (0, 6.6))), green, 0.6)
        p.lay(p.mask(_curve((0, 4.6), (side * 3.6, 0.6), (side * 7.2, 1.2), (side * 7.4, 5.4), (side * 4.0, 6.6), (0, 5.4))), green, 0.9, 0.3)
        p.lay(p.mask(_curve((side * 2.6, 4.2), (side * 4.8, 2.7), (side * 5.8, 3.7), (side * 4.4, 4.8), (side * 2.6, 4.4))), (18, 74, 40), 0, 0, 0)
    p.lay(p.mask(dots=[(0, 4.8, 1.7)]), (46, 146, 78), 0.8, 0.4)


def halloween(p):
    """A witch's broom, handle up."""
    handle = _curve((0.2, TIP), (-0.5, -18), (0.5, -8), (0, 2))
    p.lay(p.mask([(x - w, y) for (x, y), w in zip(handle, np.linspace(0.5, 1.5, len(handle)))] + [(x + w, y) for (x, y), w in reversed(list(zip(handle, np.linspace(0.5, 1.5, len(handle)))))]), (140, 88, 48), 0.7, 0.3)
    p.lay(p.mask(dots=[(-0.5, -17.6, 0.55), (0.4, -7.6, 0.6)]), (84, 48, 26), 0, 0, 0)
    brush = p.mask(both(_curve((1.7, 0), (4.0, 4.0), (6.0, 10.5), (6.6, 19))))
    p.lay(brush, (214, 150, 58), 1.6, 0.0, 0.6)
    straws = [([(x * 0.22, 0.5), (x * 0.72, 7), (x, 19)], 0.4) for x in (-5.4, -3.6, -1.9, 0, 1.9, 3.6, 5.4)]
    p.lay(p.mask(lines=straws), (136, 84, 30), 0, 0, 0, inside=brush, solid=0.85)
    p.lay(p.mask([(-2.0, -0.6), (2.0, -0.6), (2.9, 2.2), (-2.9, 2.2)]), (124, 66, 160), 0.7, 0.3)


def easter(p):
    """A carrot."""
    for a, long in ((-0.62, 11), (0.62, 11), (-0.26, 14), (0.26, 14), (0, 15)):
        tip = (math.sin(a) * long, 4 + math.cos(a) * long)
        n = (math.cos(a) * 1.5, -math.sin(a) * 1.5)
        mid = (tip[0] * 0.55, 4 + (tip[1] - 4) * 0.55)
        p.lay(p.mask(_curve((0, 3), (mid[0] - n[0], mid[1] - n[1]), tip, (mid[0] + n[0], mid[1] + n[1]), (0, 3))), (84, 164, 62), 0.6, 0.1)
    root = p.mask(both(_curve((0.15, TIP), (1.1, -19), (2.9, -8), (3.9, 0), (3.2, 4.0), (0.8, 4.9))))
    p.lay(root, (242, 124, 32), 1.5, 0.4, 0.45)
    p.lay(p.mask(lines=[(q, 0.45) for q in ([(-4, -1.0), (-1.4, -0.3)], [(1.0, -4.0), (4, -4.6)], [(-3.4, -7.4), (-1.0, -7.0)], [(0.4, -11.4), (3, -11.8)], [(-2.4, -15.0), (-0.4, -14.8)])]), (180, 78, 14), 0, 0, 0, inside=root)


def stpats(p):
    """A gold needle with a shamrock on it."""
    p.lay(p.mask(_shaft(TIP, 0.9, 2.1)), GOLD, 0.7, 0.5)
    for a in (0, 2 * math.pi / 3, -2 * math.pi / 3):
        heart = []
        for i in range(48):
            t = i / 48 * 2 * math.pi
            x, y = 16 * math.sin(t) ** 3 * 0.265, -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) * 0.265 - 4.7
            heart.append((x * math.cos(a) - y * math.sin(a), 3.6 + x * math.sin(a) + y * math.cos(a)))
        p.lay(p.mask(heart), (62, 164, 70), 1.3, 0.35, 0.5)
        p.lay(p.mask(lines=[([(0, 3.6), (math.sin(a) * 5.2, 3.6 - math.cos(a) * 5.2)], 0.5)]), (28, 100, 40), 0, 0, 0)
    p.lay(p.mask(dots=[(0, 3.6, 1.25)]), GOLD, 0.6, 0.6)


def july4(p):
    """A bottle rocket on its stick."""
    p.lay(p.mask(lines=[([(0, -4), (0, BASE)], 1.5)]), (214, 176, 116), 0.5, 0.2)
    for side in (-1, 1):
        p.lay(p.mask([(side * 2.4, -9.5), (side * 6.0, -1.8), (side * 6.0, 1.0), (side * 2.4, -2.8)]), (44, 78, 170), 0.8, 0.2)
    body = p.mask([(-2.9, -19.5), (2.9, -19.5), (2.9, -2.4), (-2.9, -2.4)])
    p.lay(body, (250, 246, 236), 1.3, 0.2, 0.55)
    p.lay(p.mask(*[[(-4, y), (4, y), (4, y + 2.3), (-4, y + 2.3)] for y in (-15.6, -11.0, -6.4)]), (212, 36, 46), 0, 0, 0, inside=body)
    p.lay(body, (0, 0, 0), 0, 0, 0, inside=p.mask([(1.5, -30), (4, -30), (4, 0), (1.5, 0)]), solid=0.16)
    p.lay(p.mask(both(_curve((0.1, TIP - 0.6), (1.7, -23.6), (3.7, -19.2)))), (212, 36, 46), 1.2, 0.5, 0.5)
    p.lay(p.mask([(-1.6, -2.4), (1.6, -2.4), (2.1, -0.6), (-2.1, -0.6)]), (96, 98, 112), 0.5)


def mothersday(p):
    """A monstera leaf on its stem."""
    p.lay(p.mask(lines=[(_curve((0, -4), (0.7, 6), (0, BASE)), 1.7)]), (74, 134, 74), 0.6, 0.2)
    leaf = p.mask(both(_curve((0, TIP), (2.6, -22.4), (6.4, -16.0), (8.0, -9.0), (6.8, -3.0), (3.6, -0.6), (0.9, -2.6), (0, -4.6))))
    cut = [_curve((side * 1.9, y), (side * 5.2, y - 2.1), (side * 10, y - 3.5), (side * 10, y - 1.7), (side * 5.0, y - 0.6), (side * 1.9, y)) for side in (-1, 1) for y in (-4.7, -9.0, -13.3)]
    leaf = ImageChops.subtract(leaf, p.mask(*cut))
    leaf = leaf.filter(ImageFilter.GaussianBlur(0.22 * S)).point(lambda v: 255 if v > 150 else 0)
    p.lay(leaf, (58, 150, 84), 1.4, 0.3, 0.5)
    p.lay(p.mask(lines=[([(0, -25), (0, -4)], 0.6)] + [([(0, y), (side * 5.4, y - 2.6)], 0.38) for side in (-1, 1) for y in (-2.6, -6.8, -11.1, -15.4)]), (150, 210, 150), 0, 0, 0, inside=leaf, solid=0.8)


def fathersday(p):
    """A carpenter's pencil."""
    body = p.mask([(-3.3, -13.0), (3.3, -13.0), (3.3, BASE), (-3.3, BASE)])
    p.lay(body, (222, 62, 44), 0.7, 0.35, 0.5)
    p.lay(body, (0, 0, 0), 0, 0, 0, inside=p.mask([(1.3, -14), (5, -14), (5, BASE), (1.3, BASE)]), solid=0.20)
    p.lay(body, (255, 255, 255), 0, 0, 0, inside=p.mask([(-1.6, -14), (-0.9, -14), (-0.9, BASE), (-1.6, BASE)]), solid=0.22)
    wood = p.mask([(-0.5, -24.5), (0.5, -24.5), (3.3, -13.4), (1.4, -12.2), (0, -13.4), (-1.6, -12.0), (-3.3, -13.4)])
    p.lay(wood, (238, 204, 148), 0.9, 0.2, 0.5)
    p.lay(p.mask([(0.4, -24), (3.4, -13), (1.4, -12)]), (196, 150, 96), 0, 0, 0, inside=wood, solid=0.8)
    p.lay(p.mask([(-0.25, TIP), (0.25, TIP), (1.35, -21.6), (-1.35, -21.6)]), (58, 58, 66), 0.5, 0.3, 0.4)


def newyear(p):
    """The minute hand of a grand old clock, for midnight."""
    p.lay(p.mask(_shaft(TIP, 0.8, 2.0)), GOLD, 0.7, 0.6)
    head = p.mask(both(_curve((0.35, -22.5), (1.6, -18.4), (4.5, -13.6), (4.7, -10.6), (2.6, -8.6), (1.0, -6.8))))
    hole = p.mask(both(_curve((0, -17.0), (1.4, -14.6), (2.5, -12.2), (1.5, -10.6), (0, -10.2))))
    p.lay(ImageChops.subtract(head, hole), GOLD, 0.8, 0.7, 0.5)
    for y, r in ((-5.4, 1.5), (4.6, 3.6)):
        ring = ImageChops.subtract(p.mask(dots=[(0, y, r)]), p.mask(dots=[(0, y, r - 1.35)])) if r > 2 else p.mask(dots=[(0, y, r)])
        p.lay(ring, GOLD, 0.6, 0.7, 0.5)
    p.lay(p.mask(dots=[(0, 9.4, 1.6)]), GOLD, 0.6, 0.7, 0.5)


def birthday(p):
    """A birthday candle, lit."""
    stick = p.mask([(-2.0, -14.5), (2.0, -14.5), (2.0, BASE), (-2.0, BASE)])
    p.lay(stick, (252, 248, 242), 1.0, 0.2, 0.5)
    p.lay(p.mask(*[[(-4, y), (4, y - 4.2), (4, y - 1.8), (-4, y + 2.4)] for y in np.arange(-15, BASE + 6, 5.4)]), (236, 88, 146), 0, 0, 0, inside=stick)
    p.lay(p.mask(lines=[([(0, -17.6), (0, -14.4)], 0.6)]), (60, 44, 40), 0, 0, 0)
    p.lay(p.mask(both(_curve((0.05, TIP - 1.0), (1.5, -23.6), (2.7, -20.0), (1.9, -17.0), (0, -16.0)))), (255, 156, 36), 0, 0, 0.0)
    p.lay(p.mask(both(_curve((0, -23.6), (1.0, -21.4), (1.5, -19.2), (0.9, -17.4), (0, -17.0)))), (255, 236, 150), 0, 0, 0)


def checkered(p):
    """A checkered flag on its pole."""
    p.lay(p.mask([(-0.45, -26), (0.45, -26), (1.3, BASE), (-1.3, BASE)]), (216, 220, 228), 0.5, 0.5)
    wave = lambda u: 1.1 * math.sin(u * 5.0) * u
    edge = lambda u, v: (0.7 + 12.6 * u, -24.6 + 9.6 * v + wave(u) + 1.4 * u)
    flag = p.mask([edge(i / 12, 0) for i in range(13)] + [edge(1 - i / 12, 1) for i in range(13)])
    p.lay(flag, (248, 248, 244), 0, 0, 0.8)
    for c in range(4):
        for r in range(3):
            if (c + r) % 2 == 0:
                p.lay(p.mask([edge((c + i / 4) / 4, r / 3) for i in range(5)] + [edge((c + 1 - i / 4) / 4, (r + 1) / 3) for i in range(5)]), (26, 26, 30), 0, 0, 0)
    for u, dark in ((0.30, 0.0), (0.62, 0.16), (0.95, 0.10)):               # the folds in it
        if dark:
            m = p.mask([edge(u - 0.13, -0.1), edge(u + 0.09, -0.1), edge(u + 0.09, 1.1), edge(u - 0.13, 1.1)]).filter(ImageFilter.GaussianBlur(0.8 * S))
            p.lay(m, (0, 0, 0), 0, 0, 0, inside=flag, solid=dark * 1.6)
    p.lay(p.mask(dots=[(0, -26.0, 1.3)]), (214, 40, 44), 0.6, 0.7)


def flyers(p):
    """A hockey stick, knob up."""
    wood = (230, 186, 120)
    stick = p.mask([(-1.35, -21), (1.35, -21), (1.5, 9.0), (1.2, 11.6), (-0.4, 12.8), (-12.6, 12.4), (-13.8, 11.0), (-13.2, 9.2), (-3.0, 9.0), (-1.5, 7.4)])
    p.lay(stick, wood, 0.9, 0.3, 0.6)
    p.lay(p.mask([(-13.9, 8), (-4.6, 8), (-5.6, 13.5), (-13.9, 13.5)]), (34, 32, 36), 0, 0, 0, inside=stick)
    p.lay(p.mask(*[[(x, 8), (x + 0.5, 8), (x - 0.4, 13.5), (x - 0.9, 13.5)] for x in (-12.0, -10.0, -8.0, -6.0)]), (92, 90, 98), 0, 0, 0, inside=stick, solid=0.8)
    p.lay(p.mask([(-1.6, -21), (1.6, -21), (1.6, -13.4), (-1.6, -13.4)]), (248, 246, 240), 0.8, 0.1, 0.55)
    p.lay(p.mask(lines=[([(-1.6, y + 0.9), (1.6, y)], 0.35) for y in (-19.2, -17.4, -15.6)]), (176, 172, 168), 0, 0, 0)
    p.lay(p.mask([(-2.1, -23.6), (2.1, -23.6), (2.1, -20.6), (-2.1, -20.6)]), (248, 246, 240), 0.8, 0.1, 0.55)
    p.lay(p.mask([(-2.3, 0.4), (2.3, 0.4), (2.3, 3.0), (-2.3, 3.0)]), (242, 100, 30), 0, 0, 0, inside=stick)


NEEDLES = {"valentines": valentines, "thanksgiving": thanksgiving, "christmas": christmas, "halloween": halloween, "easter": easter, "stpats": stpats,
           "july4": july4, "mothersday": mothersday, "fathersday": fathersday, "newyear": newyear, "birthday": birthday, "daytona": checkered,
           "indy": checkered, "flyers": flyers}
HALO = {"birthday": (255, 170, 70), "july4": (255, 200, 150)}         # the soft light round it at night, where that isn't a warm white


def _file(name, night, per_pixel, shade):
    return os.path.join(ART, "%s_%s_%d.png" % (name, ("night" if night else "day") if shade else "bare", per_pixel))


@functools.lru_cache(maxsize=12)
def picture(name, night, per_pixel=2, shade=True):
    """(The needle with its shadow, or at night a little light round it, and where its spot is in it.) None if that
    theme hasn't one."""
    if name not in NEEDLES:
        return None
    try:
        with Image.open(_file(name, night, per_pixel, shade)) as im:
            return im.convert("RGBA"), (LEFT * per_pixel, UP * per_pixel)
    except OSError:
        return painted(name, night, per_pixel, shade)


@functools.lru_cache(maxsize=6)
def across(name, night):
    """The needle lying on its side for the volume dial, pointing right, with its shadow or light: (it, how far in from
    its left its point is, how far down its middle is). None if that theme hasn't one."""
    got = picture(name, night, 3, False) if name in NEEDLES else None
    if got is None:
        return None
    im = got[0].transpose(Image.Transpose.ROTATE_270).resize((TALL, WIDE), Image.LANCZOS)          # (what was up points right)
    a = im.getchannel("A")
    if night:
        under = Image.new("RGBA", im.size, HALO.get(name, (255, 214, 160)) + (0,))
        under.putalpha(a.filter(ImageFilter.GaussianBlur(3.6)).point([int(v * 0.5) for v in range(256)]))
    else:
        under = Image.new("RGBA", im.size, (30, 24, 24, 0))
        under.putalpha(ImageChops.offset(a, 1, 1).filter(ImageFilter.GaussianBlur(1.0)).point([int(v * 0.42) for v in range(256)]))
    under.alpha_composite(im)
    return under, int(TALL - (UP + TIP)), LEFT


def painted(name, night, per_pixel, shade):
    draw = NEEDLES[name]
    p = Paint(night)
    draw(p)
    im = p.picture(per_pixel)
    at = LEFT * per_pixel, UP * per_pixel
    if not shade:
        return im, at
    a = im.getchannel("A")
    if night:
        r, g, b, a = im.split()
        im = Image.merge("RGBA", (r.point(lambda v: int(v * 0.90)), g.point(lambda v: int(v * 0.90)), b.point(lambda v: int(v * 0.88)), a))
        far = a.filter(ImageFilter.GaussianBlur(3.6 * per_pixel)).point(lambda v: min(255, int(v * 0.62)))
        under = Image.new("RGBA", im.size, HALO.get(name, (255, 214, 160)) + (0,))
        under.putalpha(far)
    else:
        under = Image.new("RGBA", im.size, (30, 24, 24, 0))
        cast = ImageChops.offset(a, int(1.2 * per_pixel), int(1.0 * per_pixel)).filter(ImageFilter.GaussianBlur(1.0 * per_pixel))
        under.putalpha(cast.point(lambda v: int(v * 0.42)))
    under.alpha_composite(im)
    return under, at


if __name__ == "__main__":
    os.makedirs(ART, exist_ok=True)
    for name_ in NEEDLES:
        for what in ((False, 2, True), (True, 2, True), (False, 3, False)):
            painted(name_, *what)[0].save(_file(name_, *what), optimize=True)
    print(len(os.listdir(ART)), "pictures in", ART)
