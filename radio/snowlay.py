"""Snow on the clock itself: caps on the numbers (and on the date and the name, on the plain face), and a
drift along the bottom of the glass. How deep it is comes from radio/snowpack.py, so it builds up for as long
as it's really snowing, and melts away after.

Each number carries its own. When one changes, what was lying on it slides off, and the new one starts
bare and catches up - so the hour's always the snowiest, and the last figure of the minutes the least.

When it thaws, it goes heavy and wet: now and then what's left on a number lets go all at once.
"""
import functools
import math
import queue
import random
import threading
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from radio.display import HEIGHT, SCALE, WIDTH

K = 4                              # worked out this much bigger, then averaged down
DEEPEST = 10.0                     # a cap at its deepest, in screen pixels
CATCHES_UP = 240.0                 # seconds for a new number to have as much on it as the rest
STEPS = 10                         # ...in this many steps
SLIDE = 1.1                        # seconds for it to fall off


def _wobble(x, seed):
    out = np.zeros_like(x, dtype=np.float32)
    for i, (wave, much) in enumerate(((37.0, 0.55), (17.0, 0.33), (8.3, 0.12))):
        out += much * (0.5 + 0.5 * np.sin(x / wave * 2 * math.pi + seed * 1.9 + i * 2.1))
    return out


def _soft(a, far):
    return np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(far)), np.float32)


def _even(a, far):
    """Each spot as the average of the square round it."""
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (far + 1, far)
        t = np.cumsum(np.pad(a.astype(np.float32), pad), axis=axis, dtype=np.float64)
        n = 2 * far + 1
        a = (t[n:] - t[:-n] if axis == 0 else t[:, n:] - t[:, :-n]) / n
    return a


def cap(mask, deep, night, seed=0, crown=False, lit=1.0):
    """mask: a shape K times its size on the screen, with room above it. Returns the snow lying on it, as a picture
    the size it is on the screen (shadow and all). deep: in screen pixels. crown: only along the very top of it.
    lit: how much of the light it's on comes through it at night."""
    solid = np.asarray(mask) >= 128
    H, W = solid.shape
    top = solid.copy()
    top[1:] &= ~solid[:-1]
    if crown:
        top &= np.cumsum(solid, axis=0) == 1
    soft = _soft(solid * 255.0, 1.1 * K)
    gy, gx = np.zeros_like(soft), np.zeros_like(soft)
    gy[1:-1], gx[:, 1:-1] = soft[2:] - soft[:-2], soft[:, 2:] - soft[:, :-2]
    flat = np.where(top, np.clip((gy / (np.hypot(gx, gy) + 1e-3) - 0.42) / 0.5, 0, 1), 0)
    much = deep * K * flat ** 0.8 * (0.62 + 0.5 * _wobble(np.arange(W) / K, seed))[None, :]
    if much.max() > 0:                                                 # even it out along each ledge, so it lies smooth and tapers off at the ends
        spread = lambda a: _even(a, int(1.4 * K))
        ledge = np.where(top, 1.0, 0.0)
        much = np.where(top, spread(much) / np.maximum(spread(ledge), 1e-4), 0) * np.minimum(1, spread(np.where(flat > 0.05, 1.0, 0.0)) / np.maximum(spread(ledge), 1e-4)) ** 0.5
    ys, xs = np.nonzero(much > 0.6)
    lies = np.zeros((H, W), np.float32)
    for y, x, m in zip(ys, xs, much[ys, xs]):
        lies[max(0, int(round(y - m))):y + int(1.3 * K * min(1.0, m / (3.0 * K))) + 1, x] = 255
    lies = _soft(lies, 0.85 * K)                                       # round it off
    lies = np.clip((lies - 96) * 5, 0, 255)
    big = _soft(lies, 1.5 * K)
    slope = np.zeros_like(big)
    slope[2:-2, 2:-2] = (big[4:, 2:-2] - big[:-4, 2:-2]) * 0.8 + (big[2:-2, 4:] - big[2:-2, :-4]) * 0.45                     # + on the sides facing the light
    light = np.clip(0.5 + slope / (190.0 / K * 2.0) * 0.5, 0, 1)
    down = lambda a: a.reshape(H // K, K, W // K, K).mean((1, 3))
    a, light = down(lies), down(light)
    if night:                                                          # lit from underneath, by the number it's on
        near = down(np.minimum(255, 1.1 * _soft(solid * 255.0, 1.5 * K) + 1.5 * _soft(solid * 255.0, 5.0 * K))) / 255.0
        near = np.clip(near * 1.25 * lit, 0, 1)[..., None]
        cool, warm = np.array((92, 116, 136), np.float32), np.array((226, 204, 158), np.float32)
        colour = (cool * (1 - near) + warm * near) * (0.62 + 0.55 * light)[..., None]
    else:
        lo, hi = np.array((146, 176, 212), np.float32), np.array((196, 255, 255), np.float32)
        colour = lo + (hi - lo) * (np.clip(light * 1.5, 0, 1) ** 0.8)[..., None]
        cast = np.asarray(Image.fromarray(a.astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.3)), np.float32)
        cast = np.pad(cast, ((2, 0), (2, 0)))[:-2, :-2] * 0.34
        whole = a + cast * (1 - a / 255.0)
        colour = colour * (a / np.maximum(whole, 1))[..., None] + np.array((34, 30, 30), np.float32) * (1 - a / np.maximum(whole, 1))[..., None]
        a = whole
    return Image.fromarray(np.dstack([np.clip(colour, 0, 255), a]).astype(np.uint8), "RGBA")


# These take the Pi a good part of a second each, so they're drawn off to one side: until the next one's
# ready, the last one stays up.
_made, _asked = {}, queue.Queue()
_waiting = set()
_drawer = None


def _draw_them():
    while True:
        key = _asked.get()
        try:
            _made[key] = key[0](*key[1:])
        except Exception as e:
            _made[key] = None
            print(f"Snow on the clock couldn't be drawn ({e}).")
        _waiting.discard(key)
        time.sleep(0.02)                     # (the clock comes first)


def _get(draw, *what):
    """The picture, or None if it's still being drawn."""
    global _drawer
    key = (draw,) + what
    if key in _made:
        got = _made[key] = _made.pop(key)    # (the longest unused go first)
        while len(_made) > 150:
            _made.pop(next(iter(_made)))
        return got
    if key not in _waiting:
        _waiting.add(key)
        _asked.put(key)
        if _drawer is None:
            _drawer = threading.Thread(target=_draw_them, daemon=True, name="snow-on-clock")
            _drawer.start()
    return None


ROOM = 14                                    # above and to each side of a figure


def _on_figure(c, step, night, plain):
    """The snow on one of the clock's figures: (the picture, how far left and above the figure's origin it starts)."""
    from radio import dial
    font = dial.font(dial.CLOCK_PT * K)
    box = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), c, font=font)
    x0, y0 = box[0] // K - ROOM, box[1] // K - ROOM
    w, h = box[2] // K + ROOM - x0, box[3] // K + 6 - y0
    m = Image.new("L", (w * K, h * K), 0)
    ImageDraw.Draw(m).text((-x0 * K, -y0 * K), c, font=font, fill=255, stroke_width=5 if plain else 1)
    return cap(m, DEEPEST * (0.55 if c == ":" else 1.0) * (0.12 + 0.88 * step / STEPS), night, seed=ord(c), lit=1.0 if plain else 0.22), x0, y0


def _places(hour, minute, plain):
    """Where each figure is: [(figure, x, y)] of its drawing origin on the screen."""
    if plain:
        from radio import dial
        fixed, moving, top = dial._pens(hour, minute)
        return [(c, x, top) for c, x in fixed + moving]
    from radio import face
    parts, top, _ = face._clock_places(hour, minute)
    font = face.fonts["clock_big"]
    return [(c, int(round((x + font.getlength(text[:i + 1]) - font.getlength(c)) / SCALE)), int(round(top / SCALE)))
            for text, x in parts for i, c in enumerate(text)]


def undersides(hour, minute):
    """The lowest point of each of the clock's figures on the plain face, where water would gather: [(x, y)]"""
    from radio import dial
    font, out = dial.font(dial.CLOCK_PT), []
    for c, x, y in _places(hour, minute, True):
        a, b, w, h = font.getbbox(c)
        m = np.asarray(font.getmask(c), np.uint8).reshape(font.getmask(c).size[::-1])
        rows = np.flatnonzero(m.max(axis=1) > 128)
        low = np.flatnonzero(m[rows[-1]] > 128)
        out.append((x + a + float(low.mean()), y + b + int(rows[-1]) + 2))
    return tuple(out)


def _on_print(what, step, night):
    """...on the date, or the name, on the plain face."""
    from radio import dial
    if what == "name":
        from radio.face import get_logo_mask, logo_top_for_centre
        from radio.gfx import LOGO_HOME_CY, LOGO_HOME_WIDTH
        big = get_logo_mask()
        w, h = LOGO_HOME_WIDTH, int(LOGO_HOME_WIDTH * big.height / big.width)
        x, y = int(WIDTH / 2 - w / 2), int(logo_top_for_centre(w, LOGO_HOME_CY))
        m = Image.new("L", ((w + 2 * ROOM) * K, (h + 2 * ROOM) * K), 0)
        m.paste(big.resize((w * K, h * K), Image.LANCZOS), (ROOM * K, ROOM * K))
        return cap(m, 3.4 * step / STEPS, night, 5, crown=True), x - ROOM, y - ROOM
    small, y0 = dial._date_mask(*what)
    small = small.crop((0, 0, WIDTH, small.height // 2 * 2))
    return cap(small.resize((small.width * K, small.height * K), Image.BICUBIC), 3.6 * step / STEPS, night, 3, crown=True), 0, y0


def drift_line(deep):
    """How high the drift stands in each column, in pixels: deepest in the corners."""
    x = np.arange(WIDTH, dtype=np.float32)
    side = np.abs(x / (WIDTH - 1) * 2 - 1)
    return deep * (7.0 + 5.5 * _wobble(x / 5.2, 2) + 30.0 * np.clip((side - 0.42) / 0.58, 0, 1) ** 1.7 * (0.8 + 0.35 * _wobble(x / 4.0, 6)))


def _drift(step, night, plain):
    high = drift_line(step / 20.0)
    tall = int(high.max()) + 6
    y = np.arange(tall * K, dtype=np.float32)[:, None] / K
    under = y - (tall - np.repeat(np.interp(np.arange(WIDTH * K) / K, np.arange(WIDTH), high), 1))[None, :]              # how far below its surface
    a = np.clip(under * K / 2 + 0.5, 0, 1).reshape(tall, K, WIDTH, K).mean((1, 3))
    under = under.reshape(tall, K, WIDTH, K).mean((1, 3))
    slope = np.gradient(high)[None, :]
    rng = np.random.default_rng(4)
    grain = np.asarray(Image.fromarray((rng.random((tall, WIDTH)) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8)), np.float32) / 255 - 0.5
    folds = _wobble((np.arange(WIDTH)[None, :] + under * 3.1) / 3.3, 11) - 0.5                                           # soft hollows in it
    light = 0.93 - 0.30 * np.clip(under / 26, 0, 1) - 0.42 * np.clip(slope, -0.5, 0.5) + 0.07 * folds * np.clip(under / 5, 0, 1) + 0.22 * grain
    light += 0.10 * np.exp(-((under - 0.8) / 1.1) ** 2)
    light = np.clip(light, 0, 1)[..., None]
    if night:
        lo, hi = np.array((24, 34, 50), np.float32), np.array((112, 146, 172), np.float32)
        colour = lo + (hi - lo) * light
        if plain:                                                      # the dial's own two bulbs are under it
            x = np.arange(WIDTH)[None, :]
            lamp = (np.exp(-((x - 135) / 62.0) ** 2) + np.exp(-((x - 345) / 62.0) ** 2)) * np.clip(0.35 + under / 24.0, 0, 1)
            colour = colour * (1 - 0.55 * lamp[..., None]) + np.array((222, 172, 104), np.float32) * (lamp[..., None] * (0.45 + 0.5 * light))
            colour += np.array((26, 24, 14), np.float32) * light * 0.8
    else:
        lo, hi = np.array((128, 164, 204), np.float32), np.array((196, 255, 255), np.float32)
        colour = lo + (hi - lo) * light
    if not night:
        shade = np.clip(1 - (-under) / 5.0, 0, 1) * (under < 0.5) * 0.22                                               # its shadow on the card
        whole = a + shade * (1 - a)
        colour = colour * (a / np.maximum(whole, 1e-3))[..., None] + np.array((40, 36, 34), np.float32) * (1 - a / np.maximum(whole, 1e-3))[..., None]
        a = whole
    return Image.fromarray(np.dstack([np.clip(colour, 0, 255), a * 255]).astype(np.uint8), "RGBA"), 0, HEIGHT - tall


class Lying:
    """What's lying on the clock now, and what's just coming off it."""

    def __init__(self):
        self.since = {}                      # (place along the clock, figure) -> when it came up
        self.falling = []                    # [(picture, x, y, when it let go)]
        self.shown = None
        self.last = {}                       # what each part had on it last, to go on with
        self.bare = {}                       # figures whose snow has slid off in the thaw, and when
        self.next_slip = None

    def _put(self, frame, name, got, night, plain):
        got = got or self.last.get((name, night, plain))
        if got:
            self.last[name, night, plain] = got
            frame.paste(got[0], got[1:], got[0])

    def busy(self, now):
        return any(now - f[3] < SLIDE for f in self.falling)

    def draw(self, frame, deep, night, plain, hour, minute, now, quick=False, date=None, thaw=0.0):
        """deep: 0 to 1. quick: a preview, where it all goes faster. thaw: how fast it's melting, 0 to 1."""
        if deep <= 0.01:
            self.since.clear()
            self.last.clear()
            self.bare.clear()
            self.falling, self.shown = [], None
            return
        places = _places(hour, minute, plain)
        names = [(i - len(places), c) for i, (c, _, _) in enumerate(places)]
        first = not self.since
        for (key, (c, x, y)) in zip(names, places):
            if key not in self.since:
                self.since[key] = now - 1e6 if first else now + 0.4                                                      # (it comes up as the minute rolls)
        for key in [k for k in self.since if k not in names]:
            del self.since[key]
        if thaw <= 0:
            for key in self.bare:                                                                                        # snowing again: it starts over on these
                if key in self.since:
                    self.since[key] = now
            self.bare.clear()
            self.next_slip = None
        else:
            wait = random.uniform(13, 22) if quick else random.uniform(60, 240) / (0.4 + thaw)
            self.next_slip = self.next_slip or now + wait
            if now >= self.next_slip:
                self.next_slip = now + wait
                ready = [k for k in names if self.shown and k in self.shown and k[1] != ":"]
                if ready:
                    self.bare[random.choice(ready)] = now
        self.bare = {k: t for k, t in self.bare.items() if k in names}
        out = {}
        for key, (c, x, y) in zip(names, places):
            if key in self.bare:
                continue
            got = min(1.0, max(0.0, (now - self.since[key]) / (CATCHES_UP / (12.0 if quick else 1.0)))) ** 0.7
            step = int(math.ceil(STEPS * deep * got - 0.01))
            if step > 0:
                got = _get(_on_figure, c, step, night, plain) or self.last.get((key, night, plain))
                if got:
                    self.last[key, night, plain] = got
                    out[key] = got[0], x + got[1], y + got[2]
        if self.shown:
            self.falling += [(im, x, y, now) for key, (im, x, y) in self.shown.items() if key not in names or self.bare.get(key) == now]
        self.shown = out
        self.falling = [f for f in self.falling if now - f[3] < SLIDE]
        for im, x, y in out.values():
            frame.paste(im, (x, y), im)
        if plain:
            step = max(1, int(round(STEPS * deep)))
            for what in ((date,) if date else ()) + ("name",):
                self._put(frame, "name" if what == "name" else "date", _get(_on_print, what, step, night), night, plain)
        self._put(frame, "drift", _get(_drift, max(1, int(round(20 * deep))), night, plain), night, plain)
        for im, x, y, let_go in self.falling:                                  # off it comes, breaking up into powder as it goes
            t = now - let_go
            if t < 0.3:
                bit = im.copy()
                bit.putalpha(bit.getchannel("A").point([int(v * (1 - t / 0.3)) for v in range(256)]))
                frame.paste(bit, (int(x), int(y + 260 * t * t)), bit)
            rng = random.Random(int(let_go * 1000) + int(x))
            for _ in range(16):
                r, wide, up, fast = rng.choice((1, 1, 2, 2, 3)), rng.uniform(0.2, 0.8), rng.uniform(ROOM - 6, ROOM + 6), rng.uniform(0.7, 1.15)
                puff = _puff(r, night, int(4 * (1.0 - (t / SLIDE) ** 2) + 0.99))
                frame.paste(puff, (int(x + im.width * wide + (wide - 0.5) * 30 * t) - r - 2, int(y + up + 250 * t * t * fast) - r - 2), puff)


@functools.lru_cache(maxsize=40)
def _puff(r, night, level):
    W = 2 * r + 5
    m = Image.new("L", (W * K, W * K), 0)
    ImageDraw.Draw(m).ellipse([2.4 * K, 2.4 * K, (W - 2.4) * K, (W - 2.4) * K], fill=60 * level)
    out = Image.new("RGBA", (W, W), ((150, 176, 190) if night else (192, 246, 252)) + (0,))
    out.putalpha(m.filter(ImageFilter.GaussianBlur(0.6 * K)).reduce(K))
    return out
