"""Grows the frost on the glass:  python3 release/frost_art.py   writes radio/ice_art/frost.png

Window frost is feathers of ice. Each starts at the edge of the glass and grows inwards along a gently
curving spine, sending off smaller feathers as it goes, with barbs at 60 degrees or so either side of every one, and finer ones
off those. Where two feathers meet, both stop. This grows them that way, noting when each bit of ice arrived, so the radio can show it creeping
in and melting back.

The picture's three colours are three maps: how thick the ice is, how it catches the light (128 is
flat), and when it got there (0 first, 254 last, 255 never).
"""
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H, K = 480, 320, 4
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "radio", "ice_art", "frost.png")
CELL = 2                       # how finely we keep track of whose ice is where, in screen pixels


def reach(x, y):
    """How far in the frost comes from this spot on the edge: furthest from the corners, and further from the bottom two."""
    d = min(math.hypot(x - cx, (y - cy) * 1.15) / far for cx, cy, far in ((0, 0, 1.0), (W, 0, .82), (0, H, 1.12), (W, H, 1.2)))
    return 24 + 150 * math.exp(-(d / 78.0) ** 2)


class Frost:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.whose = np.zeros((H // CELL + 2, W // CELL + 2), np.int32)
        self.next, self.queue, self.parent = 1000, [], {}
        self.lines = []                                          # (x0, y0, x1, y1, width, solid, when)

    def mine(self, x, y, who, take=True):
        """Is there room for this one's ice here? (A side feather may cross what it's growing from.)"""
        i, j = int(y / CELL), int(x / CELL)
        if not (0 <= i < self.whose.shape[0] and 0 <= j < self.whose.shape[1]):
            return False
        if self.whose[i, j] not in (0, who, self.parent.get(who, who)):
            return False
        if take:
            self.whose[i, j] = who
        return True

    def grow(self, x, y, a, long, who, start, depth=0, bend=0.0):
        """One spine, side feather (depth 1), barb (2) or fine barb (3), and everything off it."""
        rng, step = self.rng, 1.0
        n = int(long / step)
        wide, solid = ((1.9, 255), (1.5, 245), (1.0, 205), (0.7, 160))[depth]
        apart = (2.9, 2.7, 2.5, 9)[depth]
        owed = {-1: rng.uniform(0, apart), 1: rng.uniform(0, apart)}
        fork = rng.uniform(7, 16)
        side_ = rng.choice((-1, 1))
        for i in range(n):
            f = i / float(max(1, n))
            a += bend * step * (1 + 1.3 * f) + rng.gauss(0, (0.022, 0.026, 0.03, 0.03)[depth])      # they curl over towards the tip
            nx, ny = x + math.cos(a) * step, y + math.sin(a) * step
            if not self.mine(nx, ny, who):
                break
            when = start + i * step / 150.0
            self.lines.append((x, y, nx, ny, wide * (1 - 0.6 * f), solid, when))
            x, y = nx, ny
            if depth == 0:
                fork -= step
                if fork <= 0 and f < 0.86:
                    fork, side_ = rng.uniform(9, 19), -side_
                    out = (long - i) * rng.uniform(0.34, 0.66)
                    if out > 9:
                        self.next += 1
                        self.parent[self.next] = who
                        self.queue.append((x, y, a + side_ * math.radians(rng.uniform(26, 44)), out, self.next, when + 0.03, 1, -side_ * rng.uniform(0.000, 0.010) + bend * 0.7))
            if depth < 3:
                for side in (-1, 1):
                    owed[side] -= step
                    if owed[side] <= 0:
                        owed[side] = apart * rng.uniform(0.7, 1.35)
                        shape = math.sin(math.pi * min(1.0, f * 0.90 + 0.12) ** 0.8)
                        out = (min(17.0, 5 + long * 0.13), min(13.0, 3 + long * 0.17), long * 0.36)[depth] * shape * rng.uniform(0.5, 1.15)
                        if out > 1.4:
                            self.grow(x, y, a + side * math.radians(rng.uniform(44, 62)), min(out, 6.5 if depth == 2 else 99), who, when + 0.02,
                                      3 if depth == 2 else 2, -side * rng.uniform(0.004, 0.018))


def bake(seed=11):
    fr = Frost(seed)
    rng = fr.rng
    seeds = []
    around = 2 * (W + H)
    p = 0.0
    while p < around:
        q = p
        if q < W: x, y, a = q, 0, math.pi / 2
        elif q < W + H: x, y, a = W, q - W, math.pi
        elif q < 2 * W + H: x, y, a = W - (q - W - H), H, -math.pi / 2
        else: x, y, a = 0, H - (q - 2 * W - H), 0.0
        far = reach(x, y) * rng.uniform(0.55, 1.1)
        middle = math.atan2(H / 2 - y, W / 2 - x)                # they lean towards the middle, more or less
        lean = math.atan2(math.sin(middle - a), math.cos(middle - a))
        seeds.append((far, x, y, a + lean * rng.uniform(0.1, 0.8) + rng.gauss(0, 0.42)))
        p += rng.uniform(6, 15)
    for who, (far, x, y, a) in enumerate(sorted(seeds, reverse=True), 1):
        late = 0.62 * (1 - min(1.0, far / 150.0))
        fr.grow(x, y, a, far, who, late * rng.uniform(0.6, 1.0), 0, rng.choice((-1, 1)) * rng.uniform(0.002, 0.011))
        while fr.queue:                                          # its side feathers, once it's found its own way
            fr.grow(*fr.queue.pop(0))
    latest = max(l[6] for l in fr.lines)
    thick, when = Image.new("L", (W * K, H * K), 0), Image.new("L", (W * K, H * K), 255)
    dt, dw = ImageDraw.Draw(thick), ImageDraw.Draw(when)
    for x0, y0, x1, y1, wide, solid, t in sorted(fr.lines, key=lambda l: (l[5], -l[6])):
        at = [(x0 * K, y0 * K), (x1 * K, y1 * K)]
        dt.line(at, fill=solid, width=max(2, int(round(wide * K))))
        dw.line(at, fill=int(254 * t / latest), width=max(2, int(round(wide * K))) + 5 * K)
    # the thin film between the barbs, and grains of ice in it
    t = np.asarray(thick, np.float32)
    film = np.asarray(thick.filter(ImageFilter.GaussianBlur(2.2 * K)), np.float32)
    grain = np.random.default_rng(seed).random((H * 2, W * 2)).astype(np.float32)
    grain = np.asarray(Image.fromarray((grain * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7)).resize((W * K, H * K), Image.BICUBIC), np.float32) / 255 - 0.5
    ys, xs = np.mgrid[0:H * K:8, 0:W * K:8] / float(K)
    edge = np.vectorize(lambda x, y: min(x, W - x, y, H - y) / (reach(*min(((x, 0), (x, H), (0, y), (W, y)), key=lambda q: math.hypot(q[0] - x, q[1] - y))) * 0.42))(xs, ys)
    haze = np.asarray(Image.fromarray(np.clip((1 - edge) * 255, 0, 255).astype(np.uint8)).resize((W * K, H * K), Image.BICUBIC), np.float32) / 255
    speck = np.clip((grain + 0.16) * 3.2, 0, 1)
    ice = np.maximum(t * 0.95, np.clip(film * (0.66 + 0.9 * grain) + 120 * haze ** 1.5 * (0.35 + speck), 0, 185))
    high = np.asarray(Image.fromarray(np.clip(ice, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.35 * K)), np.float32)
    gx, gy = np.zeros_like(high), np.zeros_like(high)
    gx[:, 1:-1], gy[1:-1] = high[:, 2:] - high[:, :-2], high[2:] - high[:-2]
    light = np.clip(128 + (gx * 0.55 + gy * 0.83) * 1.5, 0, 255)
    soon = np.where(haze > 0.02, 20 + 150 * (1 - haze), 255)                # (the film comes in as a smooth rounded border)
    down = lambda a: np.clip(np.asarray(a, np.float32).reshape(H, K, W, K).mean((1, 3)), 0, 255).astype(np.uint8)
    w = np.minimum(np.asarray(when.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MinFilter(5))), soon)
    out = Image.fromarray(np.dstack([down(ice), down(light), w.reshape(H, K, W, K).min((1, 3)).astype(np.uint8)]), "RGB")
    out.save(OUT, optimize=True)
    return out


if __name__ == "__main__":
    bake()
    print(OUT, os.path.getsize(OUT))
