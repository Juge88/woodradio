"""Water on the glass: what makes the radio look rained on.

Drops land, sit there as beads, and join up with whatever they touch. Once one's too heavy it lets go
and runs down the glass, fits and starts, swallowing the beads in its way and leaving a string of small
ones behind it. Each is a real little lens: it shows what's behind it, upside down and
squeezed, with its own shadow and shine - so at night they fill up with the dial's light.
When the rain stops they dry off, the small ones first.

It's all done with one table of screen pixels: for each wet one, which pixel is seen through it and how
bright. Laying that over a picture is one quick step however many drops there are, so the radio
can do it ten times a second. Only drops that have changed get looked at again.
"""
import functools
import math
import random

import numpy as np

from radio.display import HEIGHT, WIDTH

MOST = 330                     # beads on the glass in a downpour
LETS_GO = (3.6, 5.6)           # the size (half its width, in pixels) at which one starts to run
DRY_SECONDS = 420.0            # how long the glass takes to dry
LENS = 2.6                     # how much a drop squeezes what's behind it
SHAPES = 5


@functools.lru_cache(maxsize=700)
def _bead(size, shape, tail, night):
    """A drop as (dx, dy) of each pixel it touches from its middle, how much is left of what was there, how much of
    what's seen through it, where that is (dx, dy), and the shine added. size and tail are in half pixels."""
    r, tail = size / 2.0, tail / 2.0
    rng = random.Random(shape * 7 + 3)
    wide, tall = r * (1.0 if r < 2.2 else rng.uniform(0.92, 1.0)), r * (1.0 if r < 2.2 else rng.uniform(1.02, 1.22))
    w, up, down = int(math.ceil(r)) + 3, int(math.ceil(tall + tail)) + 2, int(math.ceil(tall)) + 4
    k = 4
    ys, xs = np.mgrid[-up * k:(down + 1) * k, -w * k:(w + 1) * k].astype(np.float32)
    ys, xs = (ys + 0.5) / k - 0.5, (xs + 0.5) / k - 0.5

    def field(x, y):
        """How far out from the middle: 1 at the edge."""
        a = np.arctan2(y, x)
        wob = 1.0
        if r >= 2.2:
            wob = 1 + 0.055 * np.sin(2 * a + shape * 1.7) + 0.04 * np.sin(3 * a + shape * 2.9)
        half = np.full_like(x, wide)
        yy = y / tall
        if tail > 0:                                                          # it narrows to nothing behind it
            t = np.clip(-y / (tall + tail), 0, 1)
            yy = np.where(y < 0, t, yy)
            half = np.where(y < 0, wide * (1 - 0.72 * t ** 0.7), half)
        return np.hypot(x / half, yy) / wob
    far = field(xs, ys)
    cover = np.clip((1.0 - far) * r * 1.3 + 0.5, 0, 1)
    near = np.clip(far, 0, 1)
    u, v = xs / wide, np.where(ys < 0, ys / (tall + tail), ys / tall)
    # light comes from up and to the left, as on the numbers: the near side of a drop is dark, the far side glows
    lean = (u * 0.55 + v * 0.83)
    spot = np.exp(-(((u + 0.34) / 0.24) ** 2 + ((v + 0.42) / 0.20) ** 2))
    rim = near ** 5
    if night:
        seen = 1.02 + 0.25 * lean * near - 0.35 * rim
        shine = 125 * np.clip(lean, 0, 1) ** 1.4 * near ** 3 + 170 * spot + 12               # (of the light there is round about: see lay())
        cast = 0.34
    else:
        seen = 0.985 + 0.20 * lean * near - 0.20 * rim * (lean < 0.25)
        shine = 150 * spot + 26 * np.clip(lean, 0, 1) ** 2 * near ** 2
        cast = 0.36
    if r < 1.6:
        shine = shine * 0.6
    under = np.clip((1.18 - field(xs - 0.30 * r ** 0.8 - 0.3, ys - 0.42 * r ** 0.8 - 0.4)) / 0.50, 0, 1) * cast * min(1.0, 0.45 + r / 6.0)     # its shadow
    small = lambda a: a.reshape(a.shape[0] // k, k, a.shape[1] // k, k).mean((1, 3))
    left, through, light = small((1 - cover) * (1 - under)), small(cover * seen), small(cover * shine)
    ys, xs = np.mgrid[-up:down + 1, -w:w + 1]
    keep = (left < 0.985) | (through > 0.015)
    ys, xs = ys[keep], xs[keep]
    lens = LENS if r > 2.6 else -0.75                                          # (the little ones hardly bend anything, or small print would go to bits)
    sy = np.where(ys < 0, -ys * lens * (tall / (tall + tail)), -ys * lens)
    return (xs.astype(np.int32), ys.astype(np.int32), (left[keep] * 128).astype(np.uint16), (through[keep] * 128).astype(np.uint16),
            np.rint(-xs * lens).astype(np.int32), np.rint(sy).astype(np.int32), light[keep].astype(np.uint16))


class Drop:
    __slots__ = ("x", "y", "r", "shape", "speed", "goes", "holds", "way", "limit", "drip", "bits", "key")

    def __init__(self, x, y, r, rng):
        self.x, self.y, self.r, self.shape = x, y, r, rng.randrange(SHAPES)
        self.speed, self.goes, self.holds, self.way = 0.0, False, 0.0, 0.0
        self.limit, self.drip = rng.uniform(*LETS_GO), rng.uniform(4, 10)
        self.bits = self.key = None


class Glass:
    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        self.drops, self.last, self.owed = [], None, 0.0
        self.clear = ()                # [(x0, y0, x1, y1)]: small print, where no big ones settle
        self.ledges = ()               # [(x, y)]: undersides of the numbers, where water collects and drips from
        self._still, self._still_for = None, None
        self.version = 0

    def wet(self):
        return bool(self.drops)

    def moving(self):
        return any(d.goes for d in self.drops)

    # ------------------------------------------------------------------
    def melt(self, spots, much):
        """Meltwater, at some of these spots: [(x, y, smallest, biggest)]. much: how many, on average."""
        rng = self.rng
        while spots and much > 0:
            if rng.random() < much:
                x, y, small, big = rng.choice(spots)
                self._land(x + rng.uniform(-1, 1), y + rng.uniform(0, 1.5), rng.uniform(small, big))
            much -= 1
        if len(self.drops) > MOST * 0.5:                                       # (a thaw goes on for hours: the oldest little ones dry up)
            for d in [d for d in self.drops if not d.goes and d.r < 2.2][:8]:
                self.drops.remove(d)
            self.version += 1

    def step(self, now, level, fine=False, share=1.0):
        """Move everything on. level: how hard it's raining, 0 for not at all. share: how much of the usual water."""
        dt = 0.0 if self.last is None else max(0.0, min(0.5, now - self.last))
        self.last = now
        rng = self.rng
        most = int(MOST * share * (0.55 if fine else 0.45 + 0.55 * level))
        if level > 0:
            self.owed += dt * share * (10 if fine else 9 + 22 * level) * (2.2 if len(self.drops) < most * 0.6 else 1.0)       # (quicker while the glass is still dry)
            while self.owed >= 1:
                self.owed -= 1
                size = rng.random()
                r = rng.uniform(0.6, 1.3) if fine or size < 0.70 else rng.uniform(1.3, 2.6) if size < 0.90 else rng.uniform(2.6, 4.8)
                if self.ledges and not fine and rng.random() < 0.05:
                    x, y = rng.choice(self.ledges)
                    self._land(x + rng.uniform(-2, 2), y + 1.5, rng.uniform(2.0, 3.2))
                else:
                    x, y = rng.uniform(0, WIDTH), rng.uniform(-2, HEIGHT)
                    if r > 1.6 and any(a <= x <= c and b <= y <= e for a, b, c, e in self.clear):
                        r = 1.1
                    self._land(x, y, r)
            if len(self.drops) > most:                                         # the oldest little ones go
                for d in [d for d in self.drops if not d.goes and d.r < 2.2][:max(1, (len(self.drops) - most) // 8)]:
                    self.drops.remove(d)
                self.version += 1
        elif self.drops:
            dry = dt / DRY_SECONDS
            for d in list(self.drops):
                was = int(d.r * 2)
                d.r -= dry * 7.5
                if d.r < 0.6:
                    self.drops.remove(d)
                    self.version += 1
                elif int(d.r * 2) != was:
                    self.version += 1
        for d in [d for d in self.drops if d.goes]:
            self._run(d, dt)

    def _land(self, x, y, r):
        for d in self.drops:
            if abs(d.x - x) < d.r + r and abs(d.y - y) < d.r + r and (d.x - x) ** 2 + (d.y - y) ** 2 < (0.9 * (d.r + r)) ** 2:
                self._join(d, x, y, r)
                return
        self.drops.append(Drop(x, y, r, self.rng))
        self.version += 1

    def _join(self, d, x, y, r):
        whole = d.r ** 3 + r ** 3
        if not d.goes:
            d.x += (x - d.x) * r ** 3 / whole
            d.y += (y - d.y) * r ** 3 / whole
        d.r = min(9.0, whole ** (1 / 3.0))
        if d.r > d.limit and not d.goes:
            d.goes, d.speed = True, 6.0
        self.version += 1

    def _run(self, d, dt):
        rng = self.rng
        if d.holds > 0:                                                        # caught on something for a moment
            d.holds -= dt
            d.speed *= 0.5
        else:
            top = 26 + 20 * max(0.0, d.r - 3.5)
            d.speed += (top - d.speed) * min(1.0, dt * 2.2)
            if rng.random() < dt * 0.55:
                d.holds = rng.uniform(0.2, 1.3)
        step = d.speed * dt
        d.way += (rng.uniform(-1, 1) - d.way * 0.6) * min(1.0, dt * 5)
        d.y += step
        d.x += d.way * step * 0.22
        d.drip -= step
        if d.drip <= 0 and d.r > 2.0:                                          # what it leaves behind
            r = rng.uniform(0.8, min(2.1, d.r * 0.42))
            d.r = max(1.6, (d.r ** 3 - r ** 3 * 1.6) ** (1 / 3.0))
            d.drip = rng.uniform(5, 15)
            self.drops.append(Drop(d.x + rng.uniform(-0.8, 0.8), d.y - d.r * 1.6 - r - 5, r, rng))
            self.version += 1
        for o in [o for o in self.drops if o is not d and abs(o.x - d.x) < d.r + o.r * 0.7 and -d.r * 0.4 < o.y - d.y < d.r + o.r]:
            self.drops.remove(o)
            self._join(d, o.x, o.y, o.r)
        if d.y > HEIGHT + 12:
            self.drops.remove(d)
        elif d.r < 3.0 and d.speed < 24:
            d.goes, d.limit = False, rng.uniform(*LETS_GO)
            self.version += 1

    # ------------------------------------------------------------------
    @staticmethod
    def _bits(d, night):
        tail = int(min(26, max(0.0, d.speed - 8) * 0.42)) // 3 * 3 if d.goes else 0
        size = max(1, int(round(d.r * 2)))
        at = int(round(d.x)), int(round(d.y))
        key = size, tail, at, night
        if d.key != key:
            dx, dy, left, through, sx, sy, light = _bead(size, d.shape, tail, night)
            x, y = at[0] + dx, at[1] + dy
            on = (x >= 0) & (x < WIDTH) & (y >= 0) & (y < HEIGHT)
            fx, fy = np.clip(at[0] + sx, 0, WIDTH - 1), np.clip(at[1] + sy, 0, HEIGHT - 1)
            d.bits = tuple(a[on] for a in (y * WIDTH + x, left, through, fy * WIDTH + fx, light))
            d.key = key
        return d.bits

    def lay(self, pic, night):
        """The water, onto a picture (rows x columns x 3 of bytes), which is changed."""
        night = bool(night)
        still_for = self.version, night
        if self._still_for != still_for:
            still = [self._bits(d, night) for d in sorted((d for d in self.drops if not d.goes), key=lambda d: d.r)]
            self._still = [np.concatenate(p) for p in zip(*still)] if still else None
            self._still_for = still_for
        flat = pic.reshape(-1, 3)
        glow = None
        if night:                                                              # drops pick up the light round about, in its own colour
            rough = pic[4::8, 4::8].astype(np.float32)
            rough = np.pad(rough, ((2, 2), (2, 2), (0, 0)), "edge")
            for axis in (0, 1):
                total = np.cumsum(np.insert(rough, 0, 0, axis=axis), axis=axis)
                rough = (total[5:] - total[:-5] if axis == 0 else total[:, 5:] - total[:, :-5]) / 5.0
            glow = (rough * 2.1 + 20).astype(np.uint32).reshape(-1, 3)
        run = [self._bits(d, night) for d in self.drops if d.goes]
        for bits in ([self._still] if self._still is not None else []) + run:
            at, left, through, seen, light = bits
            new = flat[at] * left[:, None]
            new += flat[seen] * through[:, None]
            new >>= 7
            if glow is None:
                new += light[:, None]
            else:
                new += (glow[at // WIDTH // 8 * (WIDTH // 8) + at % WIDTH // 8] * light[:, None] >> 8).astype(np.uint16)
            flat[at] = np.minimum(new, 255)
