"""A gust: a handful of little themed pieces blowing across the whole screen,
tumbling as they go - the way Thanksgiving's leaves do.

Every theme has one (Decor.gust). It shows on the clock face like any other
moment, and it's the one thing that carries over a song's album art: while
music plays, the main loop draws only the theme's gust (themes.draw_gust).

    Gust(pieces, every=(70, 140), count=24)

pieces is a list of (shape, colour) to pick from at random - repeat an entry
to make it more common. Shapes: maple, oak, clover, coin, petal, blossom,
heart, star, confetti, streamer, check, candycorn, shaving.
"""

import math
import random
import threading
import time

from PIL import Image, ImageDraw

from radio.display import WIDTH

_rng = random.Random()
WIND = 1.0          # set by the screen's live weather: 1.5 on a windy day - more often, harder (radio/weatherfx.py)
TURNS = 10          # tumbling: this many pre-drawn turns per piece
TILE = 16           # each piece is drawn on a TILE x TILE square
_cache = {}

INK = {False: (60, 34, 20), True: (14, 8, 6)}


def _dim(c, night):
    return tuple(int(v * 0.58) for v in c) if night else c


def _shape(d, shape, col, night, s):
    """Draw one piece, flat, on a TILE-square layer (s = supersample)."""
    o = INK[night] + (255,)
    w = int(0.5 * s)
    c = (8, 8)

    def P(pts, fill, outline=True):
        d.polygon([(x * s, y * s) for x, y in pts], fill=fill + (255,), outline=o if outline else None,
                  width=w if outline else 0)

    def E(x0, y0, x1, y1, fill, outline=True):
        d.ellipse([x0 * s, y0 * s, x1 * s, y1 * s], fill=fill + (255,), outline=o if outline else None,
                  width=w if outline else 0)

    if shape == "maple":
        pts = []
        for k in range(10):
            a = -math.pi / 2 + k * math.pi / 5
            r = 6.0 if k % 2 == 0 else 2.8
            pts.append((c[0] + math.cos(a) * r, c[1] + math.sin(a) * r))
        P(pts, col)
        d.line([(8 * s, 8 * s), (8 * s, 14.5 * s)], fill=o, width=w)
    elif shape == "oak":
        pts = []
        for k in range(24):
            a = k / 24 * 2 * math.pi
            r = 1 + 0.18 * math.sin(a * 5)
            pts.append((8 + math.cos(a) * 3.4 * r, 8 + math.sin(a) * 6.0 * r))
        P(pts, col)
        d.line([(8 * s, 8 * s), (8 * s, 15 * s)], fill=o, width=w)
    elif shape == "clover":
        for a in (-math.pi / 2, math.pi / 6, math.pi * 5 / 6):              # three heart-ish lobes
            lx, ly = 8 + math.cos(a) * 3.0, 7.4 + math.sin(a) * 3.0
            E(lx - 3.0, ly - 3.0, lx + 3.0, ly + 3.0, col)
        E(6.6, 6.0, 9.4, 8.8, col, outline=False)
        d.line([(8 * s, 8.5 * s), (9.5 * s, 14.5 * s)], fill=o, width=int(0.8 * s))
    elif shape == "coin":
        E(2.5, 2.5, 13.5, 13.5, col)
        E(4.6, 4.6, 11.4, 11.4, tuple(min(255, v + 30) for v in col), outline=False)
        d.line([(6 * s, 6.2 * s), (8 * s, 5.4 * s)], fill=(255, 255, 230, 200), width=int(0.8 * s))
    elif shape == "petal":
        P([(8, 2), (11.4, 6.5), (10.6, 12), (8, 14), (5.4, 12), (4.6, 6.5)], col)
        d.line([(8 * s, 4 * s), (8 * s, 12 * s)], fill=tuple(int(v * 0.86) for v in col) + (255,), width=int(0.4 * s))
    elif shape == "blossom":
        for k in range(5):
            a = -math.pi / 2 + k * 2 * math.pi / 5
            px, py = 8 + math.cos(a) * 3.4, 8 + math.sin(a) * 3.4
            E(px - 2.6, py - 2.6, px + 2.6, py + 2.6, col)
        E(6.4, 6.4, 9.6, 9.6, _dim((250, 214, 90), night), outline=False)
    elif shape == "heart":
        pts = []
        for i in range(30):
            t = i / 30 * 2 * math.pi
            x = 16 * math.sin(t) ** 3
            y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((8 + x * 0.36, 8.4 + y * 0.36))
        P(pts, col)
    elif shape == "star":
        pts = []
        for k in range(10):
            a = -math.pi / 2 + k * math.pi / 5
            r = 6.2 if k % 2 == 0 else 2.6
            pts.append((8 + math.cos(a) * r, 8.4 + math.sin(a) * r))
        P(pts, col)
    elif shape == "confetti":
        P([(5.5, 3.5), (10.5, 3.5), (10.5, 12.5), (5.5, 12.5)], col, outline=False)
    elif shape == "streamer":
        pts = [(4 + 1.6 * math.sin(i * 0.9), 1 + i * 1.4) for i in range(11)]
        for i in range(len(pts) - 1):
            d.line([(pts[i][0] * s + 4 * s, pts[i][1] * s), (pts[i + 1][0] * s + 4 * s, pts[i + 1][1] * s)],
                   fill=col + (255,), width=int(1.8 * s))
    elif shape == "check":                                                    # a little chequered flag square
        for i in range(3):
            for j in range(3):
                fill = (240, 240, 236) if (i + j) % 2 else (24, 24, 26)
                fill = _dim(fill, night)
                d.rectangle([(3.5 + i * 3) * s, (3.5 + j * 3) * s, (6.5 + i * 3) * s, (6.5 + j * 3) * s], fill=fill + (255,))
        d.rectangle([3.5 * s, 3.5 * s, 12.5 * s, 12.5 * s], outline=o, width=w)
    elif shape == "candycorn":
        P([(8, 2.5), (12.5, 13.5), (3.5, 13.5)], _dim((246, 150, 40), night))
        P([(8, 2.5), (9.8, 7), (6.2, 7)], _dim((250, 246, 236), night), outline=False)
        P([(4.6, 11), (11.4, 11), (12.5, 13.5), (3.5, 13.5)], _dim((250, 210, 60), night), outline=False)
        d.polygon([(8 * s, 2.5 * s), (12.5 * s, 13.5 * s), (3.5 * s, 13.5 * s)], outline=o, width=w)
    elif shape == "shaving":                                                  # a curl of wood off the plane
        # a curl of wood: a ribbon winding in on itself, thinning toward the middle
        pts = []
        for i in range(30):
            u = i / 29
            ang = math.pi * 0.15 + u * 1.65 * 2 * math.pi
            r = 6.4 * (1 - 0.82 * u)
            pts.append((8 + math.cos(ang) * r, 8 + math.sin(ang) * r * 0.86))
        edge = tuple(int(v * 0.66) for v in col)
        for i in range(len(pts) - 1):
            wd = 2.7 - 1.6 * i / len(pts)
            seg = [(pts[i][0] * s, pts[i][1] * s), (pts[i + 1][0] * s, pts[i + 1][1] * s)]
            d.line(seg, fill=edge + (255,), width=int((wd + 0.9) * s))
        for i in range(len(pts) - 1):
            wd = 2.7 - 1.6 * i / len(pts)
            seg = [(pts[i][0] * s, pts[i][1] * s), (pts[i + 1][0] * s, pts[i + 1][1] * s)]
            d.line(seg, fill=col + (255,), width=int(wd * s))


def _piece(shape, col, step, night):
    key = (shape, col, step, night)
    if key in _cache:
        return _cache[key]
    s = 4
    lay = Image.new("RGBA", (TILE * s, TILE * s), (0, 0, 0, 0))
    _shape(ImageDraw.Draw(lay), shape, _dim(col, night) if shape not in ("check", "candycorn") else col, night, s)
    spr = lay.resize((TILE, TILE), Image.LANCZOS)
    # tumbling in the wind: squash across as it turns over, and spin
    t = step / TURNS
    w = max(2, int(round(TILE * abs(math.cos(t * math.pi)))))
    spr = spr.resize((w, TILE), Image.LANCZOS)
    tile = Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))
    tile.alpha_composite(spr, ((TILE - w) // 2, 0))
    tile = tile.rotate(step * 36, resample=Image.BICUBIC)
    _cache[key] = tile
    return tile


class Gust:
    SECONDS = 10.0

    def __init__(self, pieces, every=(70, 140), count=24):
        self.pieces = list(pieces)
        self.every = every
        self.count = count
        self.t0 = None
        self.blown = []
        self.next_at = time.time() + _rng.uniform(*every)
        self._warmed = False

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if not self._warmed:              # the first time the theme's on: draw the pieces in the background
            self._warmed = True
            threading.Thread(target=self.warm, daemon=True, name="gust-warm").start()
        if self.t0 is None and now >= self.next_at:
            self.t0 = now
            self.blown = []
            for _ in range(int(self.count * (1.25 if WIND > 1 else 1.0))):
                shape, col = _rng.choice(self.pieces)
                self.blown.append(dict(shape=shape, col=col, y=_rng.uniform(16, 290), delay=_rng.uniform(0, 4.5),
                                       vx=_rng.uniform(70, 140) * WIND, fall=_rng.uniform(4, 14), bob=_rng.uniform(6, 18),
                                       ph=_rng.uniform(0, 6.3), spin=_rng.uniform(4, 9)))

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS:
            self.t0 = None
            self.next_at = now + _rng.uniform(*self.every) / WIND
            return
        night = bool(night_mode)
        for b in self.blown:
            k = e - b["delay"]
            if k < 0:
                continue
            x = -TILE + k * b["vx"] * (1 + 0.25 * math.sin(k * 1.7 + b["ph"]))
            if x > WIDTH + TILE:
                continue
            y = b["y"] + k * b["fall"] + b["bob"] * math.sin(k * 2.3 + b["ph"])
            spr = _piece(b["shape"], b["col"], int(k * b["spin"]) % TURNS, night)
            frame.paste(spr, (int(x) - TILE // 2, int(y) - TILE // 2), spr)

    def warm(self):
        """Draw every piece's turns ahead of time (call from a background thread)."""
        for shape, col in set(self.pieces):
            for night in (False, True):
                for step in range(TURNS):
                    _piece(shape, col, step, night)
