"""What goes by at the races: the blimp and the banner plane anywhere, and at each track something of its
own - the freight behind Martinsville, a bootlegger with the sheriff after him at North Wilkesboro, balloons
over Sonoma, the trotters inside Dover.

Everything here is an item: (the box it's in, a function that draws it on a picture whose top left corner is
at that spot of the screen). Above the track it goes behind the clock and the pylon, down on the ground
behind the cars, and with a third part to it (True) over the top of the crowd in front of us;
themes/raceday.py sees to it all. The pictures are drawn once each and kept.
"""

import functools
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter

from radio import speedway
from radio.display import WIDTH

EVERY = (100, 220)               # seconds between one and the next
SECONDS = {"banner": 41.0, "blimp": 178.0, "train": 62.0, "glider": 75.0, "balloons": 150.0, "airliner": 46.0, "duster": 17.0, "chase": 21.0, "traffic": 34.0, "trotters": 84.0,
           "geese": 24.0, "pelicans": 30.0, "eagle": 70.0, "sailboat": 150.0, "barge": 150.0, "helicopter": 40.0, "fighters": 5.0, "speedboat": 44.0, "beachball": 26.0, "chopper": 58.0, "jumper": 52.0, "bear": 46.0, "moose": 52.0, "deer": 34.0, "gator": 66.0,
           "tumbleweed": 21.0, "tractor": 58.0, "combine": 52.0, "landing": 30.0, "star": 1.5}
# what there is to see, by day and after dark
BY_DAY = {
    "daytona": ("banner", "blimp", "beachball"), "talladega": ("landing", "banner", "blimp", "beachball", "landing"), "bristol": ("banner", "blimp", "beachball"), "martinsville": ("train", "train", "banner"), "watkins_glen": ("deer", "glider", "chopper", "banner"),
    "atlanta": ("airliner", "airliner", "banner"), "phoenix": ("tumbleweed", "balloons", "banner"), "las_vegas": ("fighters", "tumbleweed", "airliner", "banner"), "darlington": ("traffic", "traffic", "banner"),
    "texas": ("tumbleweed", "banner", "blimp"), "kansas": ("combine", "duster", "blimp", "banner"), "dover": ("trotters", "trotters", "banner"), "n_wilkesboro": ("chase", "chase", "banner"), "charlotte": ("blimp", "banner", "beachball"),
    "nashville": ("balloons", "banner"), "pocono": ("bear", "eagle", "bear", "banner", "beachball"), "michigan": ("sailboat", "beachball", "blimp", "banner"), "chicagoland": ("duster", "tractor", "banner"), "iowa": ("tractor", "duster", "banner"),
    "indianapolis": ("blimp", "chopper", "banner"), "gateway": ("barge", "airliner", "banner"), "richmond": ("banner", "blimp"), "new_hampshire": ("moose", "geese", "banner"),
    "homestead": ("gator", "pelicans", "speedboat", "beachball", "banner"), "cota": ("chopper", "banner", "blimp"), "sonoma": ("balloons", "chopper", "banner"), "san_diego": ("helicopter", "fighters", "sailboat", "beachball", "banner")}
BY_NIGHT = {"martinsville": ("train", "train", "star"), "las_vegas": ("airliner", "airliner", "star"), "darlington": ("traffic", "traffic", "star"), "n_wilkesboro": ("chase", "chase", "star"), "gateway": ("airliner", "blimp", "star"), "homestead": ("airliner", "star")}
ANY_NIGHT = ("blimp", "airliner", "star")                         # ...and everywhere else
# where the animals and the farm machinery go, across the open ground behind each track (screen pixels), the way they're headed
WALKS = {"pocono": ((478, 175), (346, 174)), "new_hampshire": ((383, 180), (344, 181)), "watkins_glen": ((478, 172), (346, 173)), "homestead": ((302, 206), (172, 206)), "phoenix": ((352, 180), (66, 186)), "las_vegas": ((482, 176), (66, 177)),
         "texas": ((322, 175), (66, 176)), "iowa": ((344, 181), (482, 183)), "chicagoland": ((482, 179), (344, 176)), "kansas": ((482, 172), (380, 171)), "talladega": ((330, 177), (246, 176))}
FIREWORKS = 75.0                 # how long they go on
SPARKS = [(255, 220, 150), (255, 90, 70), (110, 170, 255), (255, 255, 255), (120, 235, 130)]
FREIGHT = [(128, 60, 44), (92, 96, 104), (30, 32, 38), (170, 120, 50), (128, 60, 44), (60, 84, 120), (150, 152, 158), (30, 32, 38), (104, 74, 52), (92, 96, 104)]
_art = {}


# ---------------------------------------------------------------------------
# Little pictures
# ---------------------------------------------------------------------------
def _drawn(key, w, h, make):
    """A little picture, drawn big and brought down."""
    if key not in _art:
        k = 6
        im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
        make(ImageDraw.Draw(im), k)
        _art[key] = im.reduce(k)
    return _art[key]


def _shapes(key, w, h, *parts):
    """...out of simple shapes: ("poly", colour, (x, y), ...), ("line", colour, how wide, (x, y), ...), ("oval", colour, x0, y0, x1, y1) or ("box", ...)"""
    def make(d, k):
        for kind, colour, *rest in parts:
            if kind == "poly":
                d.polygon([(x * k, y * k) for x, y in rest], fill=colour + (255,) * (len(colour) == 3))
            elif kind == "line":
                d.line([(x * k, y * k) for x, y in rest[1:]], fill=colour + (255,) * (len(colour) == 3), width=max(1, int(rest[0] * k)), joint="curve")
            elif kind == "oval":
                d.ellipse([v * k for v in rest], fill=colour + (255,) * (len(colour) == 3))
            else:
                d.rectangle([v * k for v in rest], fill=colour + (255,) * (len(colour) == 3))
    return _drawn(key, w, h, make)


def _flip(key, im):
    key = "flipped", key
    if key not in _art:
        _art[key] = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return _art[key]


def _shrunk(key, im, k):
    """...further off (to the nearest twentieth)"""
    k = round(k * 20) / 20.0
    if k >= 0.98:
        return im
    key = "small", key, k
    if key not in _art:
        a = im.convert("RGBa").resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
        _art[key] = a.convert("RGBA")
    return _art[key]


def _banner(who):
    """A little prop plane, going left to right, with a banner behind it."""
    real = speedway.real(who)
    key = "banner", who, speedway.stamp()
    if key not in _art:
        body, _ = speedway.paint(who)
        ink = (20, 21, 26) if sum(body) > 380 else (250, 250, 250)
        words, num = speedway.lettering("GO", "mid", 1), speedway.number(who, 10) if real is None else speedway.real_number(who, 24, 11, body)
        w = words.width + num.width + 12
        k = 4
        im = Image.new("RGBA", ((w + 40) * k, 19 * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.polygon([(0, 3 * k), (3 * k, 9.5 * k), (0, 16 * k), (w * k, 16 * k), (w * k, 3 * k)], fill=body + (255,), outline=tuple(int(v * 0.55) for v in body) + (255,))
        d.line([(w * k, 3 * k), ((w + 8) * k, 9 * k), (w * k, 16 * k)], fill=(70, 76, 92, 255), width=k // 3)
        d.line([((w + 8) * k, 9 * k), ((w + 19) * k, 8.6 * k)], fill=(70, 76, 92, 255), width=k // 3)
        P = lambda *pts: [((w + 18 + x) * k, y * k) for x, y in pts]
        d.polygon(P((0.4, 3.6), (2.4, 3.6), (4.4, 7.4), (1.6, 7.6)), fill=(206, 36, 44, 255))                                 # the tail
        d.polygon(P((0.6, 7.2), (10.0, 6.0), (17.4, 6.8), (19.0, 8.4), (17.0, 10.4), (9.0, 10.8), (1.4, 8.8)), fill=(250, 250, 250, 255), outline=(120, 128, 144, 255))
        d.polygon(P((9.4, 6.2), (11.4, 4.2), (13.6, 4.6), (14.6, 6.4)), fill=(92, 126, 160, 255))
        d.polygon(P((6.0, 8.6), (13.0, 8.4), (9.8, 13.2), (6.6, 13.2)), fill=(206, 36, 44, 255))                                 # the wing on our side
        d.line(P((2.0, 8.4), (16.0, 8.6)), fill=(206, 36, 44, 255), width=k // 2)
        d.line(P((19.4, 5.2), (19.4, 11.6)), fill=(110, 116, 130, 200), width=k // 3)
        im = im.reduce(k)
        im.paste(ink, (6, 5), words)
        at = (8 + words.width, 4)
        if real is not None:
            im.paste(num, at)
        elif speedway.red(who):
            big = Image.new("L", (num.width + 2, num.height + 2), 0)
            big.paste(num, (1, 1))
            im.paste((255, 255, 255), (at[0] - 1, at[1] - 1), big.filter(ImageFilter.MaxFilter(3)))
            im.paste((222, 22, 32), at, num)
        else:
            im.paste(ink, at, num)
        _art[key] = im
    return _art[key]


def _glider(turn):
    """Long thin wings, seen from below and to one side as it circles."""
    def make(d, k):
        a = 2 * math.pi * turn / 24.0
        ax, ay = math.cos(a), 0.34 * math.sin(a)                     # the way it's pointing
        wx, wy = -math.sin(a), 0.34 * math.cos(a)
        P = lambda f, s, up=0.0: ((12 + ax * f + wx * s) * k, (7 + ay * f + wy * s - up) * k)
        d.polygon([P(1.2, 0), P(0.4, 10.5, 1.6), P(-0.5, 10.5, 1.6), P(-0.9, 0), P(-0.5, -10.5, 1.6), P(0.4, -10.5, 1.6)], fill=(250, 252, 255, 255))
        d.line([P(3.6, 0), P(-5.4, 0)], fill=(214, 222, 232, 255), width=int(1.3 * k))
        d.line([P(-5.2, 0), P(-5.8, 0, 1.9)], fill=(206, 40, 46, 255), width=int(1.1 * k))
    return _drawn(("glider", turn), 24, 14, make)


def _eagle(turn):
    """The same way round as the glider: dark wings with fingers at the ends, a white head and tail."""
    def make(d, k):
        a = 2 * math.pi * turn / 24.0
        ax, ay = math.cos(a), 0.40 * math.sin(a)
        wx, wy = -math.sin(a), 0.40 * math.cos(a)
        P = lambda f, s, up=0.0: ((11 + ax * f + wx * s) * k, (7 + ay * f + wy * s - up) * k)
        d.polygon([P(1.7, 0), P(1.3, 4.5, .9), P(.6, 8.6, 2.0), P(-1.3, 8.2, 1.8), P(-1.6, 4, .7), P(-1.7, 0), P(-1.6, -4, .7), P(-1.3, -8.2, 1.8), P(.6, -8.6, 2.0), P(1.3, -4.5, .9)], fill=(66, 48, 40, 255))
        d.line([P(2.4, 0), P(-2.6, 0)], fill=(54, 40, 34, 255), width=int(1.7 * k))
        d.line([P(2.2, 0), P(3.7, 0)], fill=(250, 250, 248, 255), width=int(1.5 * k))
        d.line([P(-2.4, 0), P(-3.9, 0)], fill=(250, 250, 248, 255), width=int(1.7 * k))
    return _drawn(("eagle", turn), 22, 14, make)


BALLOONS = [((214, 44, 52), (250, 206, 60), (44, 92, 180)), ((116, 60, 150), (244, 130, 50), (250, 214, 90)), ((34, 128, 120), (250, 246, 236), (222, 70, 60)), ((36, 74, 168), (248, 248, 248), (214, 44, 52))]
def _balloon(which):
    """A hot air balloon, in stripes."""
    def make(d, k):
        import numpy as np
        a, b, c = BALLOONS[which % len(BALLOONS)]
        w, h = 17 * k, 24 * k
        im = d._image
        y, x = np.mgrid[0:h, 0:w] / float(k)
        u, v = (x - 8.5) / 8.0, (y - 8.4) / 8.0
        half = np.where(v < 0, np.sqrt(np.clip(1 - v * v, 0, 1)), np.sqrt(np.clip(1 - v * v * 0.62, 0, 1)) * (1 - 0.30 * np.clip(v, 0, 1.2) ** 2))       # round on top, drawn in below
        on = (np.abs(u) < half) & (v > -1) & (v < 1.10)
        gore = np.floor((np.arcsin(np.clip(u / np.maximum(half, 1e-3), -1, 1)) / math.pi + 0.5) * 7).astype(int)
        rgb = np.array([a, b, a, c, a, b, a, a], float)[np.clip(gore, 0, 7)] * (1.08 - 0.26 * np.clip(u / np.maximum(half, 1e-3), -1, 1))[..., None]
        im.paste(Image.fromarray(np.dstack([rgb.clip(0, 255), on * 255.0]).astype(np.uint8), "RGBA"), (0, 0))
        for e in (-1.5, 1.5):
            d.line([((8.5 + e * 1.7) * k, 17.0 * k), ((8.5 + e) * k, 20.4 * k)], fill=(90, 70, 56, 255), width=k // 3)
        d.rectangle([6.9 * k, 20.2 * k, 10.1 * k, 22.6 * k], fill=(134, 92, 58, 255))
    return _drawn(("balloon", which), 17, 24, make)


def _airliner():
    return _shapes("airliner", 27, 11, ("poly", (178, 188, 204), (11.5, 5.6), (17.0, 5.6), (10.0, 10.4), (8.0, 10.4)), ("poly", (250, 250, 252), (2.0, 4.4), (22.0, 4.2), (26.2, 5.8), (23.6, 7.2), (6.0, 7.4), (1.0, 5.4)),
                   ("poly", (34, 74, 168), (0.4, 0.4), (3.0, 0.4), (6.4, 4.5), (1.6, 4.9)), ("line", (120, 146, 180), 0.5, (7.4, 5.3), (22.4, 5.1)), ("oval", (150, 160, 178), 11.4, 7.4, 15.4, 9.2), ("poly", (206, 214, 226), (13.0, 4.4), (17.2, 4.4), (12.6, 2.0), (11.4, 2.0)))


def _duster():
    """A crop duster: a yellow biplane, going right to left."""
    y_, dk = (250, 206, 50), (180, 134, 26)
    return _shapes("duster", 21, 11, ("poly", dk, (5.6, 1.4), (13.0, 1.4), (13.0, 2.6), (5.6, 2.6)), ("poly", y_, (2.2, 4.6), (12.0, 4.0), (19.6, 4.8), (19.6, 6.2), (11.0, 7.6), (3.0, 7.2)), ("poly", (206, 40, 46), (17.2, 1.4), (19.6, 1.0), (20.2, 5.0), (16.6, 5.0)),
                   ("poly", y_, (5.0, 7.6), (13.4, 7.4), (13.4, 8.8), (5.0, 8.8)), ("line", (70, 60, 50), 0.5, (6.6, 2.4), (6.6, 7.8)), ("line", (70, 60, 50), 0.5, (12.0, 2.4), (12.0, 7.6)), ("oval", (110, 150, 190), 9.0, 3.0, 12.0, 5.0),
                   ("line", (90, 90, 96), 0.7, (1.6, 2.2), (1.6, 9.4)), ("oval", (40, 40, 46), 5.4, 8.6, 7.4, 10.6))


def _car(colour, roof=None, kind="car"):
    """Something on the road, going left to right, side on."""
    roof = roof or tuple(int(v * 0.8) for v in colour)
    glass = (120, 150, 180)
    if kind == "coupe":                                              # an old one, with fat fenders
        parts = (("poly", colour, (0.6, 5.2), (1.6, 2.6), (3.6, 0.7), (6.2, 0.6), (7.6, 2.5), (10.6, 2.9), (11.4, 5.2)), ("poly", glass, (4.6, 1.2), (6.0, 1.2), (6.9, 2.4), (4.6, 2.4)), ("oval", colour, 0.4, 3.0, 4.4, 6.0), ("oval", colour, 7.4, 3.2, 11.2, 6.0))
    elif kind == "truck":
        parts = (("poly", colour, (0.4, 3.0), (5.0, 3.0), (5.4, 0.8), (8.0, 0.8), (9.2, 2.8), (11.6, 3.2), (11.6, 5.2), (0.4, 5.2)), ("poly", glass, (6.0, 1.2), (7.7, 1.2), (8.6, 2.7), (6.0, 2.7)))
    else:
        parts = (("poly", colour, (0.4, 5.2), (0.6, 3.0), (2.8, 2.6), (4.2, 0.8), (7.4, 0.8), (9.0, 2.6), (11.4, 3.1), (11.6, 5.2)), ("poly", roof, (4.2, 0.6), (7.4, 0.6), (7.9, 1.2), (3.8, 1.2)), ("poly", glass, (4.4, 1.3), (7.1, 1.3), (8.2, 2.5), (3.6, 2.5)))
    return _shapes(("road", colour, roof, kind), 12, 7, *parts, ("oval", (20, 20, 24), 1.4, 4.0, 4.0, 6.6), ("oval", (20, 20, 24), 8.0, 4.0, 10.6, 6.6))


def _trotter(step, silks):
    """A horse in harness, and the driver sitting up in the sulky behind: going left to right."""
    coat, dark = (110, 66, 42), (70, 42, 30)
    a = step * math.pi / 3
    legs = []
    for x, ph in ((11.0, 0.0), (12.2, math.pi), (16.0, math.pi), (17.2, 0.0)):
        s = math.sin(a + ph) * 1.9
        legs.append(("line", dark if ph else coat, 0.7, (x, 7.0), (x + s * 0.5, 9.0), (x + s, 10.8 - max(0.0, math.cos(a + ph)) * 0.9)))
    return _shapes(("trotter", step, silks), 23, 12, ("oval", (60, 60, 66), 1.2, 5.6, 6.6, 11.0), ("oval", (232, 232, 236), 1.9, 6.3, 5.9, 10.3), ("line", (90, 72, 56), 0.5, (3.9, 8.2), (6.0, 6.9), (16.6, 6.0)),
                   ("line", (240, 240, 240), 0.9, (4.6, 7.0), (7.6, 7.6)), ("poly", silks, (3.0, 7.0), (3.4, 3.8), (5.4, 3.6), (6.0, 6.8)), ("line", silks, 0.8, (5.0, 4.4), (7.4, 5.4)), ("oval", (240, 200, 60), 3.4, 1.7, 5.7, 3.9),
                   *legs, ("poly", coat, (9.8, 5.0), (12.0, 4.5), (15.4, 4.7), (17.8, 4.4), (18.2, 6.4), (16.8, 7.5), (11.6, 7.5), (9.8, 6.8)), ("poly", coat, (16.4, 5.2), (18.6, 2.2), (20.0, 2.0), (22.2, 3.7), (21.6, 4.5), (19.8, 4.0), (18.4, 6.2)),
                   ("line", dark, 0.8, (16.6, 4.6), (18.8, 2.0)), ("line", dark, 0.9, (10.0, 5.2), (8.4, 6.8), (8.6, 8.4)))


def _boat(which):
    """A sailboat: a tall mainsail, and a jib in a color."""
    jib = ((222, 60, 60), (250, 206, 70), (60, 130, 210), (250, 250, 250))[which % 4]
    return _shapes(("boat", which % 4), 13, 14, ("poly", (252, 252, 252), (6.2, 0.6), (6.2, 10.6), (11.6, 10.6)), ("poly", jib, (5.6, 2.4), (5.6, 10.6), (1.6, 10.6)), ("line", (120, 110, 100), 0.4, (5.9, 0.2), (5.9, 11.4)),
                   ("poly", (250, 250, 250), (1.0, 11.2), (12.2, 11.2), (10.4, 13.4), (2.6, 13.4)), ("line", (34, 74, 150), 0.6, (1.6, 11.7), (11.8, 11.7)))


def _ball(turn):
    """A beach ball, on the go."""
    def make(d, k):
        c, r = 5.5 * k, 4.9 * k
        for i, colour in enumerate(((236, 60, 60), (250, 250, 250), (56, 120, 220), (250, 250, 250), (252, 206, 50), (250, 250, 250))):
            d.pieslice([c - r, c - r, c + r, c + r], turn * 45 + i * 60, turn * 45 + i * 60 + 60, fill=colour + (255,))
        d.ellipse([c - r, c - r, c + r, c + r], outline=(70, 80, 104, 255), width=int(0.5 * k))
        d.ellipse([c - 0.9 * k, c - 0.9 * k, c + 0.9 * k, c + 0.9 * k], fill=(250, 250, 250, 255))
    return _drawn(("ball", turn), 11, 11, make)


def _parachute(step):
    """A square canopy in red, white and blue, somebody under it, and a flag as big as he is."""
    def make(d, k):
        P = lambda *q: [(x * k, y * k) for x, y in q]
        cells = 8
        top = lambda i: (2 + 22.0 * i / cells, 6.4 - 4.6 * math.sin(math.pi * i / cells) ** 0.8)
        for i in range(cells):
            (x0, y0), (x1, y1) = top(i), top(i + 1)
            d.polygon(P((x0, y0), (x1, y1), (x1, y1 + 3.6), (x0, y0 + 3.6)), fill=((214, 40, 50), (250, 250, 250), (40, 76, 176), (250, 250, 250))[i % 4] + (255,))
        for x in (3.4, 9.0, 17.0, 22.6):
            d.line(P((x, 8.2 if x in (3.4, 22.6) else 5.4), (13, 19.4)), fill=(96, 106, 128, 255), width=max(1, k // 4))
        d.ellipse([12.0 * k, 18.6 * k, 14.2 * k, 20.8 * k], fill=(244, 244, 244, 255))
        d.polygon(P((11.8, 20.6), (14.4, 20.6), (14.0, 24.0), (14.6, 27.0), (13.4, 27.0), (13.0, 24.6), (12.6, 27.0), (11.4, 27.0), (12.0, 24.0)), fill=(40, 60, 130, 255))
        w = lambda u, v: (14.2 + u * 15, 25.4 + v * 9.6 + 0.9 * math.sin(u * 5 - step * math.pi / 2) * u)
        for j in range(7):
            d.polygon(P(*[w(i / 6.0, j / 7.0) for i in range(7)], *[w(1 - i / 6.0, (j + 1) / 7.0) for i in range(7)]), fill=((206, 36, 48) if j % 2 == 0 else (248, 248, 248)) + (255,))
        d.polygon(P(*[w(0.42 * i / 4.0, 0) for i in range(5)], *[w(0.42 * (1 - i / 4.0), 0.57) for i in range(5)]), fill=(36, 58, 132, 255))
    return _drawn(("parachute", step), 31, 38, make)


def _bear(step):
    """A black bear, going left to right."""
    c, d = (46, 38, 38), (30, 26, 28)
    a = step * math.pi / 2
    legs = [("line", d if i % 2 else c, 1.5, (x, 5.6), (x + 0.9 * math.sin(a + i * math.pi / 2 * 3), 8.5)) for i, x in enumerate((2.8, 4.2, 7.6, 9.0))]
    return _shapes(("bear", step), 15, 10, *legs, ("oval", c, 1.2, 1.5, 7.6, 7.0), ("oval", c, 4.4, 1.9, 10.6, 7.0), ("oval", c, 9.0, 1.4, 12.8, 5.0), ("oval", c, 9.4, 0.7, 10.7, 2.0), ("oval", c, 11.0, 0.7, 12.2, 2.0), ("oval", (160, 122, 92), 11.6, 2.8, 14.0, 4.6), ("oval", (20, 18, 20), 13.2, 2.9, 14.1, 3.7))


def _moose(step, head_down):
    c, d, leg = (92, 64, 46), (70, 48, 36), (150, 132, 112)
    a = step * math.pi / 2
    y = 3.0 if head_down else 0.0
    legs = [("line", leg, 0.9, (x, 8.6), (x + 1.0 * math.sin(a + i * math.pi / 2 * 3), 14.4)) for i, x in enumerate((3.4, 4.6, 9.4, 10.6))]
    return _shapes(("moose", step, head_down), 20, 16, *legs, ("poly", c, (2.0, 5.4), (6.0, 4.6), (10.2, 3.2), (12.2, 5.0), (12.0, 9.0), (8.0, 10.0), (3.0, 9.6)), ("poly", d, (10.6, 3.8), (13.8, 3.2 + y), (14.6, 6.0 + y), (11.6, 8.0)),
                   ("poly", d, (13.0, 2.8 + y), (15.0, 3.0 + y), (18.4, 6.2 + y), (18.0, 7.6 + y), (16.4, 7.4 + y), (13.4, 5.8 + y)), ("line", d, 0.8, (14.0, 7.0 + y), (14.2, 8.6 + y)),
                   ("poly", (214, 180, 134), (13.4, 3.0 + y), (10.0, 1.8 + y), (9.4, -0.0 + y), (10.8, 1.0 + y), (11.0, -0.2 + y), (12.4, 1.0 + y), (12.8, 0.0 + y), (14.0, 2.6 + y)), ("poly", (230, 198, 152), (14.4, 2.8 + y), (15.2, 0.0 + y), (16.2, 1.2 + y), (17.0, 0.0 + y), (17.8, 1.4 + y), (18.8, 0.6 + y), (17.6, 2.8 + y)))


def _deer(step):
    c, d = (176, 122, 76), (140, 92, 58)
    a = step * math.pi / 2
    legs = [("line", d, 0.7, (x, 6.6), (x + 1.2 * math.sin(a + i * math.pi / 2 * 3), 10.5)) for i, x in enumerate((3.0, 4.0, 7.6, 8.6))]
    return _shapes(("deer", step), 14, 12, *legs, ("oval", c, 2.0, 3.8, 9.6, 7.6), ("poly", (250, 250, 248), (1.4, 3.4), (2.8, 4.0), (2.4, 5.6)), ("poly", c, (8.0, 4.6), (9.8, 1.6), (11.0, 2.0), (9.8, 5.8)), ("poly", c, (9.8, 1.4), (13.0, 2.6), (12.6, 3.4), (10.2, 3.2)),
                   ("line", (206, 176, 130), 0.4, (10.2, 1.6), (9.4, 0.2)), ("line", (206, 176, 130), 0.4, (10.6, 1.6), (11.2, 0.2)))


def _gator(step):
    """All you see of him: his eyes, his back and what he's leaving behind him."""
    c, w = (74, 98, 56), (176, 224, 230)
    s = 0.7 * math.sin(step * math.pi / 2)
    return _shapes(("gator", step), 24, 7, ("line", w, 0.5, (22.6, 3.8), (13.0, 1.0)), ("line", w, 0.5, (22.6, 4.2), (13.0, 6.4)), ("line", c, 1.5, (1.4, 3.6 + s), (4.6, 3.8 - s * 0.6), (8.6, 3.6)), ("oval", c, 7.4, 2.2, 16.6, 5.2), ("poly", (96, 124, 70), (8.4, 2.8), (9.4, 1.8), (10.4, 2.7), (11.4, 1.7), (12.4, 2.7), (13.4, 1.8), (14.4, 2.8)),
                   ("poly", c, (16.0, 2.7), (22.4, 3.2), (22.4, 4.6), (16.0, 4.9)), ("oval", (240, 226, 110), 16.6, 1.8, 17.8, 3.0))


def _tumbleweed(turn):
    def make(d, k):
        rng = random.Random(5)
        c, r = 5 * k, 4.4 * k
        for i in range(17):
            a, b = rng.uniform(0, 6.28) + turn * math.pi / 4, rng.uniform(0.5, 2.4)
            pts = [(c + r * q * math.cos(a + b * q), c + r * q * math.sin(a + b * q)) for q in (0.05, 0.35, 0.65, 1.0)]
            d.line(pts, fill=((168, 126, 72), (142, 104, 58), (196, 154, 94))[i % 3] + (255,), width=max(1, int(0.55 * k)))
        d.ellipse([c - r * 0.86, c - r * 0.86, c + r * 0.86, c + r * 0.86], outline=(150, 110, 62, 255), width=max(1, int(0.5 * k)))
    return _drawn(("tumbleweed", turn), 10, 10, make)


def _tractor():
    red, dk = (206, 44, 40), (150, 30, 30)
    return _shapes("tractor", 18, 12, ("poly", red, (6.6, 4.8), (15.6, 5.0), (16.0, 8.6), (6.6, 8.6)), ("line", (70, 74, 84), 0.8, (13.0, 4.8), (13.0, 1.6)), ("box", dk, 2.0, 0.6, 8.0, 1.5), ("line", (90, 94, 106), 0.5, (2.8, 1.4), (2.8, 5.6)), ("line", (90, 94, 106), 0.5, (7.4, 1.4), (7.4, 4.8)), ("oval", (226, 180, 146), 4.0, 2.0, 5.8, 3.8),
                   ("box", (60, 90, 160), 3.8, 3.6, 6.0, 5.8), ("oval", (30, 30, 34), 0.6, 4.2, 7.6, 11.2), ("oval", (236, 236, 236), 2.8, 6.4, 5.4, 9.0), ("oval", (30, 30, 34), 12.6, 7.2, 16.8, 11.3), ("oval", (236, 236, 236), 14.0, 8.5, 15.5, 10.0))


def _combine():
    red, dk = (206, 44, 40), (150, 30, 30)
    return _shapes("combine", 28, 14, ("poly", red, (3.0, 3.0), (15.6, 3.0), (17.4, 5.4), (17.4, 9.6), (3.4, 9.6)), ("poly", dk, (3.0, 3.0), (1.0, 8.0), (3.4, 9.6)), ("poly", (120, 156, 190), (14.4, 1.2), (18.8, 1.4), (20.0, 5.8), (15.0, 5.6)), ("box", (240, 240, 240), 14.0, 0.6, 19.0, 1.5), ("line", red, 1.0, (5.0, 3.0), (10.0, 0.8)), ("poly", (246, 206, 80), (4.0, 3.0), (7.0, 1.9), (12.6, 3.0)),
                   ("poly", (250, 206, 50), (18.4, 8.8), (22.0, 9.6), (22.4, 12.6), (18.0, 12.0)), ("line", (120, 90, 40), 0.7, (22.4, 7.4), (26.6, 8.8), (26.6, 12.6), (22.4, 13.0), (22.4, 7.4)), ("oval", (30, 30, 34), 12.4, 6.8, 19.0, 13.4), ("oval", (250, 206, 50), 14.4, 8.8, 17.0, 11.4), ("oval", (30, 30, 34), 3.4, 9.2, 7.6, 13.4), ("oval", (250, 206, 50), 4.7, 10.5, 6.3, 12.1))


def _cessna(prop):
    """A little high-winged plane, coming in from the right."""
    return _shapes(("cessna", prop), 20, 10, ("poly", (250, 250, 250), (2.6, 4.2), (6.4, 3.0), (10.6, 3.2), (18.6, 4.4), (18.6, 5.4), (10.0, 6.8), (3.6, 6.6)), ("poly", (206, 40, 50), (15.6, 4.2), (17.6, 0.8), (19.4, 0.8), (19.2, 4.8)), ("poly", (120, 156, 190), (5.8, 3.4), (10.2, 3.4), (10.4, 4.6), (5.2, 4.6)), ("poly", (206, 40, 50), (4.4, 2.2), (12.0, 1.9), (12.0, 3.0), (4.4, 3.2)),
                   ("line", (206, 40, 50), 0.5, (3.4, 5.6), (18.4, 5.0)), ("line", (110, 116, 130), 0.4, (2.3, 2.6 if prop else 4.2), (2.3, 7.4 if prop else 5.8)), ("line", (110, 116, 130), 0.5, (6.0, 6.6), (5.6, 8.6)), ("line", (110, 116, 130), 0.5, (9.4, 6.6), (10.0, 8.6)), ("oval", (30, 30, 34), 4.9, 7.8, 6.5, 9.4), ("oval", (30, 30, 34), 9.2, 7.8, 10.8, 9.4))


HELD = ("check", 0, "us", 1, "green", "check", "yellow", 0, "us")                   # (0 and 1 are for Blaney and Hocevar, whatever cars they're in)
def _held(kind, step, light):
    """A flag on a stick, being waved over somebody's head: its foot is at (9, 21)."""
    who = None
    if kind in (0, 1):
        his = speedway.his()
        who = his[kind] if kind < len(his) else None
        kind = "check" if who is None else (who, speedway.paint(who)[0])
    def make(d, k):
        ph = 2 * math.pi * step / 10.0
        a = 0.40 * math.sin(ph)
        up = (math.sin(a), -math.cos(a))
        foot = (9.0, 21.0)
        T = foot[0] + 17 * up[0], foot[1] + 17 * up[1]
        go = 1 if math.cos(ph) <= 0 else -1                          # it trails behind the way it's going
        fold = 0.62 + 0.38 * abs(math.cos(ph))
        w = lambda u, v: (T[0] - up[0] * v * 9 + go * u * 11 * fold, T[1] - up[1] * v * 9 + 1.3 * math.sin(u * 4.4 - ph * 2) * u + 1.2 * u)
        P = lambda *q: [(x * k, y * k) for x, y in q]
        d.line(P(foot, T), fill=(206, 176, 126, 255), width=max(1, int(0.9 * k)))
        body = kind[1] if who else {"check": (248, 248, 250), "us": (248, 248, 248), "green": (30, 160, 76), "yellow": (252, 208, 30)}[kind]
        edge = P(*[w(i / 6.0, 0) for i in range(7)], *[w(1 - i / 6.0, 1) for i in range(7)])
        d.polygon(edge, fill=body + (255,))
        if kind == "check":
            for i in range(4):
                for j in range(3):
                    if (i + j) % 2:
                        d.polygon(P(w(i / 4.0, j / 3.0), w((i + 1) / 4.0, j / 3.0), w((i + 1) / 4.0, (j + 1) / 3.0), w(i / 4.0, (j + 1) / 3.0)), fill=(26, 26, 32, 255))
        if kind == "us":
            for j in (0, 2, 4):
                d.polygon(P(*[w(i / 6.0, j / 5.0) for i in range(7)], *[w(1 - i / 6.0, (j + 1) / 5.0) for i in range(7)]), fill=(206, 36, 48, 255))
            d.polygon(P(w(0, 0), w(0.45, 0), w(0.45, 0.58), w(0, 0.58)), fill=(36, 58, 132, 255))
        d.line(edge + edge[:1], fill=tuple(int(v * 0.5) for v in body) + (255,) if sum(body) > 120 else (96, 98, 110, 255), width=max(1, k // 3))
        d._mid = w(0.5, 0.5)
    key = "held", kind, step, light
    if key not in _art:
        im = _drawn(("held big", kind, step), 26, 24, make).copy()
        if who:
            ph = 2 * math.pi * step / 10.0
            a = 0.40 * math.sin(ph)
            go, fold = 1 if math.cos(ph) <= 0 else -1, 0.62 + 0.38 * abs(math.cos(ph))
            m = speedway.door_number(who, 0)
            if fold > 0.80:
                x = 9 + 17 * math.sin(a) - math.sin(a) * 4.5 + go * 5.5 * fold
                y = 21 - 17 * math.cos(a) + math.cos(a) * 4.5 + 0.7
                im.paste((240, 40, 50) if speedway.red(who) else (24, 40, 150) if sum(kind[1]) > 380 else (250, 250, 250), (int(round(x - m.width / 2)), int(round(y - m.height / 2))), m)
        if light == "night":
            r, g, b, alpha = im.split()
            im = Image.merge("RGBA", (r.point(lambda v: int(v * 0.66)), g.point(lambda v: int(v * 0.67)), b.point(lambda v: int(v * 0.76)), alpha))
        _art[key] = im
    return _art[key]


def _cart(colour, back, light):
    """A golf cart, and whoever's got the keys."""
    dim = 0.6 if light == "night" else 1.0
    q = lambda c: tuple(int(v * dim) for v in c)
    im = _shapes(("cart", colour, light), 8, 7, ("box", q((250, 250, 250)), 0.8, 0.3, 6.6, 1.3), ("line", q((190, 196, 206)), 0.4, (1.2, 1.0), (1.2, 4.0)), ("line", q((190, 196, 206)), 0.4, (5.9, 1.0), (6.4, 3.8)), ("oval", q((226, 180, 146)), 2.7, 1.5, 4.3, 3.1),
                 ("box", q((60, 90, 160)), 2.6, 3.0, 4.4, 4.4), ("poly", q(colour), (0.6, 3.8), (4.6, 4.2), (5.0, 3.6), (7.2, 4.0), (7.4, 5.4), (0.6, 5.4)), ("oval", q((26, 28, 34)), 1.0, 4.6, 2.7, 6.4), ("oval", q((26, 28, 34)), 5.2, 4.6, 6.9, 6.4))
    return _flip(("cart", colour, light), im) if back else im


def _helicopter(turn, tv=False):
    grey, dk = ((236, 240, 246), (206, 44, 52)) if tv else ((132, 142, 158), (74, 82, 98))
    r = (9.5, 5.5, 2.5, 6.5)[turn]
    return _shapes(("helicopter", turn, tv), 25, 12, ("line", (60, 66, 80, 210), 0.6, (15.5 - r, 1.3), (15.5 + r, 1.3)), ("line", dk, 0.8, (15.5, 1.2), (15.5, 3.4)), ("poly", grey, (0.8, 3.8), (3.0, 4.0), (10.0, 5.0), (12.0, 3.4), (18.6, 3.2), (22.4, 5.4), (22.8, 7.6), (19.0, 8.8), (11.0, 8.6), (8.6, 6.8), (1.4, 5.4)),
                   ("poly", dk, (0.2, 1.0), (1.8, 1.0), (3.4, 4.6), (1.0, 4.8)), ("poly", (120, 160, 196), (18.4, 3.8), (21.6, 5.4), (22.2, 6.6), (18.4, 6.4)), ("box", (214, 220, 230), 12.6, 4.6, 15.8, 6.6), ("line", dk, 0.5, (11.0, 10.4), (20.4, 10.4)), ("line", dk, 0.4, (13.0, 8.6), (12.6, 10.4)), ("line", dk, 0.4, (18.0, 8.6), (18.4, 10.4)))


def _speedboat():
    return _shapes("speedboat", 24, 7, ("poly", (236, 246, 250), (0, 5.8), (9.0, 4.4), (12.0, 6.4), (0, 6.8)), ("poly", (250, 250, 250), (9.4, 3.4), (22.6, 2.4), (18.6, 5.8), (10.4, 5.8)), ("line", (236, 70, 130), 0.8, (9.8, 4.4), (20.8, 3.8)), ("poly", (110, 150, 180), (13.4, 3.0), (15.2, 1.2), (16.0, 1.2), (16.6, 2.8)))


def jet():
    if "jet" not in _art:
        k = 6
        im = Image.new("RGBA", (17 * k, 9 * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for points, colour in (([(4, 4.4), (8.6, 0.6), (10.6, 0.6), (9.6, 4.4)], (92, 100, 116, 255)), ([(1, 3.4), (12.5, 3.1), (16.6, 4.6), (12.5, 5.7), (1, 5.4)], (122, 130, 146, 255)),
                               ([(3.4, 4.8), (7.4, 8.6), (9.6, 8.6), (9.8, 4.8)], (72, 80, 96, 255)), ([(0.6, 3.4), (1.6, 0.9), (3.0, 0.9), (4.4, 3.4)], (92, 100, 116, 255)), ([(10.4, 3.4), (13.4, 3.7), (12.0, 2.7)], (40, 46, 58, 255))):
            d.polygon([(x * k, y * k) for x, y in points], fill=colour)
        _art["jet"] = im.reduce(k)
    return _art["jet"]


def picture(im, x, y):
    """An item, out of a picture and where its corner goes."""
    x, y = int(round(x)), int(round(y))
    return (x, y, x + im.width, y + im.height), lambda pic, ox, oy: pic.paste(im, (x - ox, y - oy), im)


def _cloud(colour, mask, x, y):
    """A puff of something, as an item."""
    x, y = int(round(x - mask.width / 2)), int(round(y - mask.height / 2))
    return (x, y, x + mask.width, y + mask.height), lambda pic, ox, oy: pic.paste(colour, (x - ox, y - oy), mask)


def _glow(size, colour):
    key = "glow", size, colour
    if key not in _art:
        im = Image.new("L", (size, size), 0)
        ImageDraw.Draw(im).ellipse([size * 0.28, size * 0.28, size * 0.72, size * 0.72], fill=255)
        m = im.filter(ImageFilter.GaussianBlur(size * 0.17))
        _art[key] = Image.merge("RGBA", [Image.new("L", m.size, v) for v in colour] + [m])
    return _art[key]


def _along(way, u):
    """u (0 to 1) of the way along one of the track's ways: (x, y, how big a foot is there, which way it's heading)"""
    u = max(0.0, min(0.99999, u)) * (len(way) - 1)
    i = int(u)
    (xa, ya, za), (xb, yb, zb) = way[i], way[i + 1]
    u -= i
    return xa + (xb - xa) * u, ya + (yb - ya) * u, za + (zb - za) * u, 1 if xb >= xa else -1


# ---------------------------------------------------------------------------
# One of them now and then
# ---------------------------------------------------------------------------
class Passing:
    def __init__(self):
        self.what = self.since = self.due = None
        self.rng = random.Random()
        self.who = self.rng.randrange(2)
        self.bursts, self.burst_at = [], 0.0

    def quick(self):
        return self.what not in (None, "blimp", "glider", "balloons", "sailboat", "barge", "eagle", "jumper") or bool(self.bursts)

    def items(self, track, light, now, showing_off, before=False):
        """What's going by: [(where, how to draw it)]. before: they haven't started yet"""
        there = BY_NIGHT.get(track.name, ANY_NIGHT) if light == "night" else BY_DAY.get(track.name, ())
        if before and light != "night":
            there = ("jumper",) + there
        if self.what is None:
            if self.due is None or self.due > now + EVERY[1]:
                self.due = now + (self.rng.uniform(3, 6) if showing_off else self.rng.uniform(*EVERY))
            if not there or now < self.due:
                return []
            self.what, self.since = (there[0] if showing_off and self.who < 2 else self.rng.choice(there)), now
            self.who += 1
        age = now - self.since
        if self.what not in there or not 0 <= age < SECONDS[self.what]:
            self.what, self.due = None, now + (self.rng.uniform(4, 9) if showing_off else self.rng.uniform(*EVERY))
            return []
        return getattr(self, "_" + self.what)(track, light, age, self.who)

    @staticmethod
    def _banner(track, light, age, who):
        his = speedway.his()
        if not his:
            return []
        im = _banner(his[who % len(his)])
        return [picture(im, -im.width + age * (WIDTH + im.width + 8) / SECONDS["banner"], 56 + 1.0 * math.sin(age * 0.9))]                      # (between the name and the clock)

    @staticmethod
    def _blimp(track, light, age, who):
        if "blimp" not in _art:
            with Image.open(os.path.join(os.path.dirname(speedway.ASSETS), "daytona_assets", "blimp.png")) as im:
                _art["blimp"] = im.convert("RGBA")                   # his own
        beat = int(age * 2) / 2.0
        im, x, y = _art["blimp"], beat * 3.0 - 36, 70 + 1.4 * math.sin(beat * 0.3)
        if light != "night":
            return [picture(im, x, y)]
        if "blimp night" not in _art:                                   # lit from inside, a little
            r, g, b, a = im.split()
            _art["blimp night"] = Image.merge("RGBA", (r.point(lambda v: int(v * 0.46)), g.point(lambda v: int(v * 0.48)), b.point(lambda v: int(v * 0.62)), a))
        out = [picture(_glow(im.width + 12, (120, 150, 220)), x - 6, y - (im.width + 12 - im.height) / 2), picture(_art["blimp night"], x, y)]
        if int(beat) % 2:
            out.append(picture(_glow(9, (255, 90, 80)), x + im.width / 2 - 4, y + im.height - 6))
        return out

    @staticmethod
    def _star(track, light, age, who):
        """Quick, make a wish."""
        rng = random.Random(who * 7 + len(track.name))
        x0, y0 = rng.uniform(372, 452), rng.uniform(58, 78)
        u = age / SECONDS["star"]
        x, y = x0 - 92 * u, y0 + 34 * u
        long = 30 * math.sin(math.pi * min(1.0, u * 1.05))
        if long < 3:
            return []

        def paint(pic, ox, oy):
            d = ImageDraw.Draw(pic)
            for i in range(10):
                a, b = i / 10.0 * long, (i + 1) / 10.0 * long
                k = (1 - i / 10.0) ** 1.6 * min(1.0, (1 - u) * 2.5)
                c = tuple(int(v * k + w * (1 - k)) for v, w in zip((255, 250, 232), (30, 32, 58)))
                d.line([(x + a * 0.938 - ox, y - a * 0.346 - oy), (x + b * 0.938 - ox, y - b * 0.346 - oy)], fill=c)
            d.point((x - ox, y - oy), fill=(255, 255, 255))
        return [((int(x) - 2, int(y - 12), int(x + 32), int(y) + 3), paint)]

    @staticmethod
    def _glider(track, light, age, who):
        a = age * 2 * math.pi / 15.0
        return [picture(_glider(int(round((a + math.pi / 2) / (2 * math.pi) * 24)) % 24), 420 + 26 * math.cos(a) - 12 - (age - 37) * 0.35, 112 - age * 0.55 + 9 * math.sin(a) - 7)]

    @staticmethod
    def _eagle(track, light, age, who):
        a = age * 2 * math.pi / 11.0
        return [picture(_eagle(int(round((a + math.pi / 2) / (2 * math.pi) * 24)) % 24), 412 + 24 * math.cos(a) - 11 - (age - 35) * 0.3, 104 - age * 0.35 + 8 * math.sin(a) - 7)]

    @staticmethod
    def _balloons(track, light, age, who):
        """Three of them, up from behind the hills and away on the breeze."""
        out, foot = [], min(track.horizon + 24, 150) if track.name != "sonoma" else 138
        for i, (x0, size, late) in enumerate(((452, 1.0, 0.0), (392, 0.7, 16.0), (108, 0.6, 30.0))):
            t = int((age - late) * 4) / 4.0
            if t < 0 or t > 116:
                continue
            im = _shrunk(("balloon", (who + i) % 4), _balloon((who + i) % 4), size * min(1.0, 0.86 + t / 300.0))
            up = min(1.0, t / 70.0)
            y = foot - 78 * (up * (2 - up)) * (0.8 + 0.2 * size) - max(0.0, t - 70) * 0.9 + 1.2 * math.sin(t * 0.5 + i)
            out.append(picture(im, x0 - t * (0.42 if i < 2 else 0.16) - im.width / 2, y - im.height))
        return out

    @staticmethod
    def _airliner(track, light, age, who):
        """On its way down to the airport."""
        u = age / SECONDS["airliner"]
        x, y = -30 + u * (WIDTH + 60), 52 + 52 * u
        if light != "night":
            return [picture(_airliner(), x, y)]
        out = [((int(x) + 6, int(y) + 4, int(x) + 24, int(y) + 7), lambda pic, ox, oy: [pic.paste(c, (int(x) + dx - ox, int(y) + 5 - oy, int(x) + dx + 1 - ox, int(y) + 6 - oy)) for dx, c in ((8, (255, 70, 60)), (15, (255, 236, 190)), (22, (90, 255, 140)))])]
        if age % 1.3 < 0.16:
            out.append(picture(_glow(11, (255, 255, 255)), x + 9, y))
        return out

    @staticmethod
    def _duster(track, light, age, who):
        """Down over the corn, laying it out behind, and up again."""
        speed, low = 34.0, min(TOP_ROW - 12, track.horizon + 13)
        at = lambda t: (WIDTH + 24 - t * speed, low - 46 * min(1.0, abs(t - 7.6) / 7.6) ** 2.2)
        x, y = at(age)
        box = (int(x) - 2, int(y) - 2, int(x) + 118, int(low) + 22)

        def paint(pic, ox, oy):
            for i in range(22):
                t = age - 0.35 - i * 0.14
                if 4.2 < t < 11.0:
                    px, py = at(t)
                    m = _puff(3 + i // 3, 92 - i * 4)
                    pic.paste((244, 248, 240), (int(px + 12 - ox - m.width / 2), int(py + 9 + i * 0.22 - oy - m.height / 2)), m)
            im = _duster()
            pic.paste(im, (int(x) - ox, int(y) - oy), im)
        return [(box, paint)]

    @staticmethod
    def _on_the_road(way, u, im, back=False):
        x, y, z, way_ = _along(way, u)
        return picture(_flip(("road", id(im)), im) if (way_ < 0) != back else im, x - im.width / 2, y - im.height + 1)

    def _chase(self, track, light, age, who):
        """A bootlegger with a load on, and the sheriff right behind him. (He gets away.)"""
        way = track.ways.get("road")
        if not way:
            return []
        out, u = [], age / SECONDS["chase"]
        for i, (im, lag) in enumerate(((_car((26, 26, 30), kind="coupe"), 0.0), (_car((246, 246, 246), (30, 32, 38)), 0.085 + 0.02 * math.sin(age * 0.9)))):
            v = u * 1.12 - lag
            if not 0 < v < 1:
                continue
            x, y, z, _ = _along(way, v)
            y -= abs(math.sin(age * 9 + i)) * 0.8                       # (it's not much of a road)
            if light == "night":
                out.append(picture(_glow(17, (255, 236, 176)), x + 2, y - 11))
            out.append(picture(im, x - 6, y - 6))
            if i:
                c = (255, 40, 50) if int(age * 7) % 2 else (70, 120, 255)
                out.append(picture(_glow(11 if light == "night" else 7, c), x - (6 if light == "night" else 4), y - (12 if light == "night" else 10)))
                out.append(((int(x) - 1, int(y) - 7, int(x) + 1, int(y) - 5), functools.partial(_dot, int(x) - 1, int(y) - 7, 2, c)))
        return out

    @staticmethod
    def _traffic(track, light, age, who):
        """Folks going by on the country road, both ways."""
        way, out = track.ways.get("road"), []
        for i, (start, back, colour, kind) in enumerate(((0.0, False, (206, 52, 48), "truck"), (3.5, True, (60, 110, 170), "car"), (6.0, False, (240, 240, 238), "car"), (9.0, True, (70, 130, 84), "truck"), (12.5, False, (40, 42, 50), "truck"))):
            v = (age - start) / 20.0
            if not way or not 0 < v < 1:
                continue
            x, y, z, _ = _along(way, 1 - v if back else v)
            im = _car(colour, kind=kind)
            if light == "night":
                out.append(picture(_glow(13, (255, 236, 176)), x - 14 if back else x + 1, y - 9))
            out.append(picture(_flip(("road", colour, kind), im) if back else im, x - 6, y - (6 if back else 5)))
        return out

    @staticmethod
    def _trotters(track, light, age, who):
        """Two of them, neck and neck, twice round the horse track."""
        way, out = track.ways.get("oval"), []
        if not way:
            return []
        for i, (silks, lag) in enumerate((((206, 40, 50), 0.0), ((44, 96, 190), 0.030 + 0.012 * math.sin(age * 0.33)))):
            u = 0.08 + age / 40.0 - lag
            x, y, z, _ = _along(way, u % 1.0)
            x2, _, _, _ = _along(way, (u + 0.012) % 1.0)
            im = _shrunk(("trotter", int(age * 9 + i * 2) % 6, silks), _trotter(int(age * 9 + i * 2) % 6, silks), min(1.0, z / track.ways["near"]))
            if x2 < x:
                im = _flip(("trotter", int(age * 9 + i * 2) % 6, silks, im.width), im)
            out.append((y, picture(im, x - im.width / 2, y - im.height + 2)))
        return [q for _, q in sorted(out, key=lambda p: p[0])]

    @staticmethod
    def _birds(spots, age, colour, flap, span=3.2):
        """Birds a long way off: two strokes each."""
        x0, y0, x1, y1 = min(x for x, _ in spots) - 5, min(y for _, y in spots) - 5, max(x for x, _ in spots) + 6, max(y for _, y in spots) + 6

        def paint(pic, ox, oy):
            d = ImageDraw.Draw(pic)
            for i, (x, y) in enumerate(spots):
                lift = 1.9 * math.sin(age * flap + i * 0.7)
                d.line([(x - ox - span, y - oy - lift), (x - ox, y - oy), (x - ox + span, y - oy - lift)], fill=colour)
                d.point((x - ox + 1, y - oy), fill=colour)
        return [((int(x0), int(y0), int(x1), int(y1)), paint)]

    def _geese(self, track, light, age, who):
        """Heading south, in a V."""
        x, y = -50 + age * 24.0, 92 - age * 1.1
        return self._birds([(x - abs(i) * 8.0 + 0.8 * math.sin(age + i), y + i * 3.4 + 0.6 * math.sin(age * 1.3 + i * 2)) for i in range(-4, 5)], age, (62, 58, 66), 8.0)

    def _pelicans(self, track, light, age, who):
        """In a line, low over the water."""
        x, y = WIDTH + 60 - age * 19.0, track.horizon - 5
        return self._birds([(x + i * 9.0, y + 1.5 * math.sin(age * 0.8 - i * 0.5)) for i in range(6)], age * (1 if int(age / 3) % 2 else 0.15), (96, 88, 96), 6.0, 3.0)

    @staticmethod
    def _sailboat(track, light, age, who):
        way = track.ways.get("water")
        if not way:
            return []
        x, y, z, _ = _along(way, int(age * 4) / 4.0 / SECONDS["sailboat"])
        return [picture(_boat(who), x - 6, y - 13 + 0.5 * math.sin(age))]

    @staticmethod
    def _barge(track, light, age, who):
        """A towboat, pushing three of them up the river."""
        way = track.ways.get("water")
        if not way:
            return []
        im = _shapes("barge", 46, 9, *[("box", c, 12 + i * 11.0, 5.0, 22 + i * 11.0, 8.2) for i, c in enumerate(((150, 74, 56), (96, 104, 118), (150, 74, 56)))], *[("poly", (214, 190, 120), (13 + i * 11.0, 5.0), (17 + i * 11.0, 3.4), (21 + i * 11.0, 5.0)) for i in (0, 2)],
                     ("box", (246, 246, 246), 2.0, 3.6, 10.6, 8.2), ("box", (246, 246, 246), 4.0, 0.8, 8.6, 3.8), ("box", (90, 120, 150), 4.6, 1.4, 8.0, 2.6), ("box", (206, 50, 50), 2.0, 6.6, 10.6, 8.2))
        x, y, z, _ = _along(way, int(age * 3) / 3.0 / SECONDS["barge"])
        return [picture(im, x - 23, y - 8)]

    @staticmethod
    def _speedboat(track, light, age, who):
        way = track.ways.get("water")
        if not way:
            return []
        x, y, z, _ = _along(way, age / SECONDS["speedboat"])
        return [picture(_speedboat(), x - 12, y - 5 + 0.7 * math.sin(age * 3))]

    @staticmethod
    def _helicopter(track, light, age, who):
        """Off the carrier and away along the bay."""
        u = age / SECONDS["helicopter"]
        x, y = 372 - 420 * u ** 1.5, 170 - 74 * min(1.0, u * 2.6) ** 0.7 + 1.4 * math.sin(age)
        im = _helicopter(int(age * 10) % 4)
        return [picture(_flip(("helicopter", int(age * 10) % 4), im), x, y)]

    @staticmethod
    def _stroll(track, u, im, name):
        """...somebody on four legs (or four wheels), u of the way across the open ground."""
        (x0, y0), (x1, y1) = WALKS[track.name]
        if x1 < x0:
            im = _flip((name, id(im)), im)
        return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, im

    def _bear(self, track, light, age, who):
        """Seeing what's in the coolers. He stops for a look round half way."""
        t = age if age < 20 else 20.0 if age < 26 else age - 6
        x, y, im = self._stroll(track, t / 40.0, _bear(int(t * 5) % 4 if t != 20.0 else 0), "bear")
        return [picture(im, x - im.width / 2, y - im.height + 1)]

    def _moose(self, track, light, age, who):
        """Out from behind the trees, something to eat, and back in."""
        out = min(1.0, age / 17.0) if age < 33 else max(0.0, 1 - (age - 33) / 17.0)
        still = 17 <= age < 33
        im = _moose(0 if still else int(age * 4) % 4, still and int(age * 0.35) % 2 == 1)
        (x0, y0), (x1, y1) = WALKS[track.name]
        x, y = x0 + (x1 - x0) * out, y0 + (y1 - y0) * out
        if age < 33:
            im = _flip(("moose", id(im)), im)
        left, top = int(round(x - im.width / 2)), int(round(y - im.height + 1))
        show = min(im.width, x0 - left)                                 # the rest of him's still in the woods
        return [picture(im.crop((0, 0, show, im.height)), left, top)] if show > 1 else []

    def _deer(self, track, light, age, who):
        """Three of them, in a hurry."""
        out = []
        for i, late in enumerate((0.0, 1.6, 4.4)):
            u = (age - late) / 28.0
            if 0 <= u <= 1:
                x, y, im = self._stroll(track, u, _deer(int(age * 7 + i) % 4), "deer")
                out.append(picture(im, x - im.width / 2, y - im.height + 1 + i % 2 * 2 - 1.8 * abs(math.sin(age * 5.5 + i))))
        return out

    def _gator(self, track, light, age, who):
        x, y, im = self._stroll(track, age / SECONDS["gator"], _gator(int(age * 2.5) % 4), "gator")
        return [picture(im, x - im.width / 2, y - im.height / 2 + 0.6 * math.sin(age * 0.7))]

    def _tumbleweed(self, track, light, age, who):
        out = []
        for i, (late, size) in enumerate(((0.0, 1.0), (4.0, 0.75))):
            u = (age - late) / 16.0
            if 0 <= u <= 1:
                x, y, _ = self._stroll(track, u, _tumbleweed(0), "tumbleweed")
                turn = int((x if WALKS[track.name][1][0] > WALKS[track.name][0][0] else -x) / 4.0) % 8
                im = _shrunk(("tumbleweed", turn), _tumbleweed(turn), size)
                out.append(picture(im, x - im.width / 2, y - im.height + 1 - 6.5 * abs(math.sin(age * 2.6 + i))))
        return out

    def _tractor(self, track, light, age, who):
        x, y, im = self._stroll(track, age / SECONDS["tractor"], _tractor(), "tractor")
        out = [picture(im, x - im.width / 2, y - im.height + 1 + (int(age * 6) % 2) * 0.6)]
        d = 1 if WALKS[track.name][1][0] > WALKS[track.name][0][0] else -1
        t = int(age * 4) / 4.0
        for i in range(2):
            u = (t / 1.6 + i / 2.0) % 1.0
            m = _puff(3, int(130 * (1 - u)) // 8 * 8)
            out.append(_cloud((210, 214, 220), m, x + 4 * d - d * 6 * u, y - 12 - 7 * u))
        return out

    def _combine(self, track, light, age, who):
        """Getting the wheat in, with the dust going up behind."""
        x, y, im = self._stroll(track, age / SECONDS["combine"], _combine(), "combine")
        d = 1 if WALKS[track.name][1][0] > WALKS[track.name][0][0] else -1
        out, t = [], int(age * 5) / 5.0
        for i in range(4):
            u = (t / 2.2 + i / 4.0) % 1.0
            m = _puff(3 + int(3 * u), int(120 * (1 - u)) // 8 * 8)
            out.append(_cloud((232, 210, 156), m, x - d * (13 + 14 * u), y - 5 - 4 * u))
        return out + [picture(im, x - im.width / 2, y - im.height + 1)]

    @staticmethod
    def _landing(track, light, age, who):
        """Somebody flying in to watch: the town's airport is right behind the backstretch."""
        (x0, y0), (x1, y1) = WALKS["talladega"]
        im = _cessna(int(age * 12) % 2)
        if age < 14:                                                    # down out of the sky...
            u = age / 14.0
            x, y = 500 + (x0 - 500) * u, 96 + (y0 - 96) * (1 - (1 - u) ** 1.7)
        else:                                                           # ...and along the runway
            u = 1 - (1 - min(1.0, (age - 14) / 14.0)) ** 1.6
            x, y = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
        return [picture(im, x - im.width / 2, y - im.height + 1)]

    @staticmethod
    def _beachball(track, light, age, who):
        """Batted along over everybody's heads, from one side to the other."""
        hop, gap = 1.45, 34.0
        n, u = int(age / hop), age % hop / hop
        x = (12 + (n + u) * gap) * (1 if who % 2 else -1) + (0 if who % 2 else WIDTH)
        if 176 < x < 304:                                            # (nobody on the steps to keep it up: it goes over them in one)
            u = (x - 176) / 128.0
            y = 268 - 4 * 34 * u * (1 - u)
        else:
            y = 281 - 4 * (15 + 5 * (n * 7 % 3)) * u * (1 - u)
        im = _ball(int(age * 5) % 8)
        return [picture(im, x - im.width / 2, y - im.height) + (True,)] if -8 < x < WIDTH + 8 else []

    @staticmethod
    def _chopper(track, light, age, who):
        """The television people: in from the right, hangs there to watch, and off again."""
        im = _helicopter(int(age * 10) % 4, True)
        come, go = max(0.0, 1 - age / 9.0) ** 2, max(0.0, (age - 46) / 12.0) ** 2
        return [picture(im, 408 + 110 * come + 110 * go + 5 * math.sin(age * 0.35), 104 - 26 * come - 40 * go + 2.4 * math.sin(age * 0.8))]

    @staticmethod
    def _jumper(track, light, age, who):
        """Down out of the sky with the flag, before they start."""
        u = age / SECONDS["jumper"]
        k = 0.72 + 0.28 * u
        im = _shrunk("jumper%d" % (int(age * 2.5) % 4), _parachute(int(age * 2.5) % 4), k)
        foot = track.spot(0.03)[1] - 14
        return [picture(im, 474 - 124 * u ** 2 + 5 * math.sin(age * 0.28) * min(1.0, u * 4) - im.width / 2, -24 + (foot + 24) * (1 - (1 - u) ** 1.12) - im.height)]          # (down past ON AIR)

    @staticmethod
    def _fighters(track, light, age, who):
        """A pair of them, low and gone."""
        x, y = -40 + age * 116.0, 118 - 9.0 * age
        return [picture(jet(), x, y), picture(jet(), x - 22, y + 8)]

    @staticmethod
    def _train(track, light, age, who):
        """Two engines and a couple of dozen cars, along the real line behind the backstretch."""
        rail = track.ways.get("rail") or ()
        if len(rail) < 2:
            return []
        dim = 0.45 if light == "night" else 1.0
        head = -20 + age * 13.0
        top, foot = int(min(p[1] for p in rail)) - 9, int(max(p[1] for p in rail)) + 3

        def paint(pic, ox, oy):
            d = ImageDraw.Draw(pic)
            for i in range(24):
                x = head - i * 12.4
                j = next((j for j in range(len(rail) - 1) if rail[j][0] <= x < rail[j + 1][0]), None)
                if j is None:
                    continue
                (xa, ya, za), (xb, yb, zb) = rail[j], rail[j + 1]
                u = (x - xa) / (xb - xa)
                y, z, slope = ya + (yb - ya) * u, za + (zb - za) * u, (yb - ya) / (xb - xa)
                w, h = 11.6, max(4.0, 23 * z)
                c = (24, 26, 30) if i < 2 else FREIGHT[i * 7 % len(FREIGHT)]
                shape = [(a - ox, b - oy) for a, b in ((x, y - h), (x + w, y - h + slope * w), (x + w, y + slope * w), (x, y))]
                tint = lambda q: tuple(int(v * dim) for v in q)
                d.polygon(shape, fill=tint(c))
                d.line(shape[:2], fill=tint(tuple(min(255, v + 46) for v in c)))
                d.line([shape[3], shape[2]], fill=tint((26, 24, 24)))
        return [((0, top, WIDTH, foot), paint)]

    def fireworks(self, now, on):
        """Over the far side, either side of the clock."""
        if on and now >= self.burst_at:
            self.burst_at = now + self.rng.uniform(0.35, 1.1)
            x = self.rng.choice((self.rng.uniform(80, 130), self.rng.uniform(350, 460), self.rng.uniform(350, 460)))
            self.bursts.append((now, x, self.rng.uniform(46, 112), self.rng.choice(SPARKS), self.rng.uniform(17, 27), self.rng.uniform(0, 6.3)))
        self.bursts = [b for b in self.bursts if now - b[0] < 1.7]
        return [((x - size - 3, y - size - 3, x + size + 4, y + size + 17), functools.partial(_burst, (now - t0) / 1.7, x, y, colour, size, ph)) for t0, x, y, colour, size, ph in self.bursts]


TOP_ROW = speedway.TOP


def _dot(x, y, size, colour, pic, ox, oy):
    pic.paste(colour, (x - ox, y - oy, x + size - ox, y + size - oy))


def _puff(size, thick):
    key = "puff", size, thick
    if key not in _art:
        m = Image.new("L", (size * 2 + 4, size * 2 + 4), 0)
        ImageDraw.Draw(m).ellipse([3, 4, size * 2, size * 2 - 1], fill=thick)
        _art[key] = m.filter(ImageFilter.GaussianBlur(size * 0.30 + 0.6))
    return _art[key]


def _burst(u, x, y, colour, size, ph, pic, ox, oy):
    d = ImageDraw.Draw(pic)
    x, y = x - ox, y - oy
    r, fall = size * (1 - (1 - u) ** 2.6), 13 * u * u
    c = tuple(int(v * (1 - u) ** 0.7) for v in colour)
    for ring, count in ((1.0, 17), (0.58, 9)):
        for i in range(count):
            a = ph + i * 2 * math.pi / count + ring
            px, py = x + r * ring * math.cos(a), y + r * ring * math.sin(a) * 0.94 + fall
            d.rectangle([px, py, px + 1, py + 1], fill=c)
            if u < 0.55:
                d.point((x + r * ring * 0.8 * math.cos(a), y + r * ring * 0.8 * math.sin(a) * 0.94 + fall * 0.8), fill=tuple(v // 2 for v in c))


# ---------------------------------------------------------------------------
# What never stops: windmills, pump jacks, fireflies, and whoever's leading, on the big screen
# ---------------------------------------------------------------------------
def warm_up(track, light, pause):
    """Draw whatever's always moving there ahead of time, off the drawing loop, so its first few seconds don't stutter."""
    for i in range(len(track.ways.get("wavers", ()))):
        for step in range(10):
            _held(HELD[i % len(HELD)], step, light)
        pause()
    for x, y, r in track.ways.get("ferris", ()):
        for step in range(16):
            _wheel(int(r), step)
            pause()
    for h in {int(round(mill[2])) for mill in track.ways.get("windmills", ())}:
        for step in range(12):
            _rotor(h, step, light)
        pause()


class Always:
    """The little things that move the whole time. They only change a few times a second, so in between
    they're the same pictures over again."""

    def __init__(self):
        self.rng = random.Random(7)
        self.wave, self.last = {}, 0.0
        self.flies = [(self.rng.choice((self.rng.uniform(70, 134), self.rng.uniform(346, 474))), self.rng.uniform(156, 168), self.rng.uniform(0, 9), self.rng.uniform(4, 9)) for _ in range(22)]

    def items(self, track, light, now, leader=None, crowd=1.0, excited=False, caution=False, seated=None):
        """crowd: how full the place is (0 to 1). excited: something worth waving a flag about is going on. seated(x, y): whether
        whoever sits there has come in yet (and not gone home)"""
        out = []
        for x, y, h, ph in track.ways.get("windmills", ()):
            step = int(now * 3 + ph * 7) % 36
            im = _rotor(int(round(h)), step, light)
            out.append(picture(im, x - im.width / 2, y - h - im.height / 2))
        for x, y, h, ph in track.ways.get("pumps", ()):
            im = _pump(int(round(h)), int(now * 4 + ph) % 24, light)
            out.append(picture(im, x - im.width / 2, y - im.height + 1))
        for x, y, r in track.ways.get("ferris", ()):
            im = _wheel(int(r), int(now * 2.4) % 16)
            out.append(picture(im, x - im.width / 2, y - im.height / 2))
        for x, y, z, ph in track.ways.get("chimney", ()):
            out.append(_smoke(x, y, 2.6, int(now * 4) / 4.0 + ph, light))
        if track.name == "nashville" and light == "night":
            for x, y, ph, every in self.flies:
                lit = math.sin((now / every + ph) * 2 * math.pi)
                if lit > 0.55:
                    out.append(picture(_glow(7, (220, 255, 120)), x + 3 * math.sin(now * 0.4 + ph) - 3, y + 2 * math.sin(now * 0.31 + ph * 2) - 3))
        for x, y, w, h, over in ([tuple(track.ways["screen"]) + (0,)] if track.ways.get("screen") else []) + list(track.ways.get("screens", ())):
            if leader:
                x, y, w, h = [int(round(v)) for v in (x, y, w, h)]
                item = (x, y, x + w, y + h), functools.partial(_on_screen, x, y, w, h, leader, light)
                out.append(item + (True,) if over else item)
        if crowd > 0.08:
            for i, (x, y, z, ph) in enumerate(track.ways.get("grills", ())):
                out.append(_smoke(x, y, max(1.0, 7.0 * z * 2.0), int(now * 5) / 5.0 + ph * 3, light))
        for i, way in enumerate(track.ways.get("carts", ())):
            long = len(way) - 1
            u = (now * (3.4 + 0.7 * i) + i * 31) % (2.0 * long + 24)                       # there, a wait, back, and another one
            u = u if u < long else long if u < long + 12 else 2 * long + 12 - u if u < 2 * long + 12 else 0.0
            j = min(long, int(u))
            x, y, z, seen = way[j]
            if seen:
                x2 = way[min(long, j + 1)][0]
                back = (u != 0) and (now * (3.4 + 0.7 * i) + i * 31) % (2.0 * long + 24) > long + 6
                x += (x2 - x) * (u - j)
                im = _cart(((250, 206, 50), (206, 44, 52), (60, 130, 90), (60, 110, 200))[i % 4], (x2 < x) != back, light)
                out.append(picture(im, x - 4, y - 6))
        if caution:
            for i, (x, y, z, _) in enumerate(track.ways.get("beacons", ())):
                on = (int(now * 6) + i) % 3
                if on:
                    out.append((((int(x) - 1), int(y) - 2, int(x) + 1, int(y)), functools.partial(_dot, int(x) - 1, int(y) - 2, 2, ((255, 180, 30), (255, 60, 50))[on - 1])))
        for i, (x, y, z, n) in enumerate(track.ways.get("wavers", ())):                   # flags, in amongst the people in front of us
            if crowd >= 1 or crowd > 0.05 and seated is not None and seated(x - 2.6 * z, y + 5.5 * z):
                quick = 9.0 if excited else 3.6 + (i * 37 % 5) * 0.5
                self.wave[i] = (self.wave.get(i, i * 3.3) + quick * max(0.0, min(0.5, now - self.last))) % 10.0
                im = _held(HELD[i % len(HELD)], int(self.wave[i]), light)
                out.append(picture(im, x - 9, y - 21) + (True,))
        self.last = now
        return out


def _wheel(r, step):
    """A Ferris wheel, a sixth of a turn in sixteen steps."""
    size = r * 2 + 8

    def make(d, k):
        c = size / 2.0 * k
        a0 = step / 16.0 * math.pi / 3
        for q, w in ((r, 0.9), (r * 0.86, 0.5)):
            d.ellipse([c - q * k, c - q * k, c + q * k, c + q * k], outline=(236, 240, 246, 255), width=max(1, int(w * k)))
        for i in range(12):
            a = a0 + i * math.pi / 6
            x, y = c + r * k * math.cos(a), c + r * k * math.sin(a)
            d.line([(c, c), (x, y)], fill=(206, 212, 224, 255), width=max(1, int(0.45 * k)))
            d.rounded_rectangle([x - 1.9 * k, y, x + 1.9 * k, y + 3.2 * k], radius=k, fill=((214, 44, 54), (250, 206, 60))[i % 2] + (255,))
        d.ellipse([c - 1.6 * k, c - 1.6 * k, c + 1.6 * k, c + 1.6 * k], fill=(206, 44, 54, 255))
    return _drawn(("wheel", r, step), size, size, make)


def _smoke(x, y, big, t, light):
    """Somebody's cooking."""
    grey = (232, 234, 238) if light != "night" else (104, 108, 124)
    puffs = []
    for i in range(3):
        u = (t / 3.2 + i / 3.0) % 1.0
        puffs.append((x + 1 + big * 2.2 * u + 0.8 * math.sin(t + i * 2), y - big * (1.6 + 4.6 * u), max(3, int(round(2.0 + 3.0 * u * min(1.6, big / 2.2)))), int(118 * min(1.0, u * 6) * (1 - u) ** 1.1)))
    box = int(min(p[0] - p[2] - 3 for p in puffs)), int(min(p[1] - p[2] - 3 for p in puffs)), int(max(p[0] + p[2] + 4 for p in puffs)), int(max(p[1] + p[2] + 4 for p in puffs))

    def paint(pic, ox, oy):
        for px, py, size, thick in puffs:
            if thick > 6:
                m = _puff(size, thick // 8 * 8)
                pic.paste(grey, (int(px - ox - m.width / 2), int(py - oy - m.height / 2)), m)
    return box, paint


def _rotor(h, step, light):
    """The blades of a windmill, a third of a turn in twelve steps - round it goes."""
    col = (250, 251, 253) if light != "night" else (92, 98, 122)
    r = h * 0.5
    size = int(r * 2 + 3)
    turn = step % 12 * math.pi / 18
    c = size / 2.0
    blades = []
    for a in (turn, turn + 2.0944, turn + 4.1888):
        ca, sa = math.cos(a), math.sin(a)
        blades.append(("poly", (128, 146, 172) if light != "night" else (60, 66, 88), (c - sa * 0.35, c + ca * 0.35), (c + ca * r - sa * 0.3, c + sa * r + ca * 0.3), (c + ca * r * 0.32 - sa * r * 0.13, c + sa * r * 0.32 + ca * r * 0.13)))
        blades.append(("poly", col, (c, c), (c + ca * r, c + sa * r), (c + ca * r * 0.32 - sa * r * 0.10, c + sa * r * 0.32 + ca * r * 0.10)))
    return _shapes(("rotor", h, step % 12, light), size, size, *blades, ("oval", (206, 214, 226) if light != "night" else (84, 90, 112), c - 0.8, c - 0.8, c + 0.8, c + 0.8))


def _pump(h, step, light):
    """A pump jack, nodding."""
    col = (62, 66, 78) if light != "night" else (24, 26, 36)
    a = 0.30 * math.sin(step * math.pi / 12)
    w, t = int(h * 1.9), int(h * 1.25)
    cx, y0 = w * 0.46, t - 0.5
    py = y0 - h * 0.72
    P = lambda u, v: (cx + u * h * math.cos(a) + v * h * math.sin(a), py + u * h * math.sin(a) - v * h * math.cos(a))
    front, back = P(0.62, 0.0), P(-0.52, 0.0)
    return _shapes(("pump", h, step, light), w, t, ("line", col, 0.8, (cx - h * 0.30, y0), (cx, py)), ("line", col, 0.8, (cx + h * 0.30, y0), (cx, py)), ("line", col, 0.5, (cx - h * 0.18, y0 - h * 0.28), (cx + h * 0.18, y0 - h * 0.28)), ("line", col, 1.3, back, front),
                   ("poly", col, P(0.54, 0.14), P(0.78, 0.10), P(0.80, -0.16), P(0.60, -0.16)), ("line", col, 0.5, (front[0] + h * 0.10, front[1]), (front[0] + h * 0.10, y0)), ("line", col, 0.8, back, (cx - h * 0.56, y0 - h * 0.20)), ("box", (190, 60, 50) if light != "night" else (70, 28, 30), cx - h * 0.78, y0 - h * 0.30, cx - h * 0.42, y0))


def _on_screen(x, y, w, h, leader, light, pic, ox, oy):
    """The leader's number, as big as the screen."""
    real = speedway.real_number(leader, w, h)
    if real is not None:
        pic.paste(real, (x - ox, y - oy))
        return
    key = "screen", w, h, leader, speedway.stamp()
    if key not in _art:
        body, roof = speedway.paint(leader)
        im = Image.new("RGB", (w * 4, h * 4), body)
        ImageDraw.Draw(im).polygon([(0, h * 4), (0, h * 2.8), (w * 1.2, h * 4)], fill=roof)
        ImageDraw.Draw(im).polygon([(w * 4, 0), (w * 4, h * 1.2), (w * 2.8, 0)], fill=roof)
        im = im.reduce(4)
        tall = 13 if h >= 16 else 10 if h >= 12 else 8
        m = speedway.number(leader, tall)
        at = (w - m.width) // 2, (h - m.height) // 2
        if speedway.red(leader):
            big = Image.new("L", (m.width + 2, m.height + 2), 0)
            big.paste(m, (1, 1))
            im.paste((255, 255, 255), (at[0] - 1, at[1] - 1), big.filter(ImageFilter.MaxFilter(3)))
            ink = (222, 22, 32)
        else:
            ink = (16, 17, 22) if 0.30 * body[0] + 0.59 * body[1] + 0.11 * body[2] > 150 else (252, 252, 250)
        im.paste(ink, at, m)
        _art[key] = im
    pic.paste(_art[key], (x - ox, y - oy))
