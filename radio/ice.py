"""What the cold does to the glass, and what the thaw does after.

  frost      below freezing, feathers of ice creep in round the edge of the glass, further the colder it
             is, over a couple of hours - but never far enough to crowd the dial. Above freezing they
             shrink back, leaving beads of water
  icicles    when snow on the clock melts and then it freezes again, the meltwater hangs off the numbers and
             the top of the glass. The longer the melt, the longer they get. They drip away as it warms

How much of each there is comes from the real temperature (update(), called with every look at the weather)
and is kept in the settings folder ("ice"), so a restart doesn't warm it all up. The frost was
grown by release/frost_art.py.
"""
import functools
import math
import os
import random
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from radio import settings, snowlay
from radio.display import HEIGHT, WIDTH

ART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ice_art", "frost.png")
FROST_HOURS, FROST_GONE_HOURS = 2.0, 0.7       # to come all the way in, and to go
MELT_HOURS = 1.0                               # of melting snow for the longest icicles
FREEZE_HOURS, ICE_GONE_HOURS = 1.0, 1.5
SAVE_EVERY = 300.0
FROST_MOST = 0.40                              # how much of the frost that was grown ever shows (Kevin, 2026-12-29: all of it is too much)
STEPS = 24                                     # the frost is shown in this many
ICE_STEPS = 10
K = 4
GROWS_IN = 300.0                               # seconds for a new number's icicles to catch up with the rest
FALLS = 0.9                                    # ...and for an old one's to drop off the bottom of the screen
CLEAR = ((394, 14, 462, 46),)                  # kept thin over ON AIR

_state = None
_last_save = 0.0


def _load():
    global _state
    if _state is None:
        s = settings.load("ice") or {}
        _state = {k: float(s.get(k) or 0.0) for k in ("frost", "water", "ice")}
        _state["ts"] = float(s.get("ts") or time.time())
    return _state


def update(temp, snow, now):
    """temp: outside, in F (None if it isn't known). snow: how deep it's lying, 0 to 1."""
    global _last_save
    st = _load()
    hours = max(0.0, min(now - st["ts"], 48 * 3600.0)) / 3600.0
    st["ts"] = now
    if temp is None:
        return
    t = float(temp)
    toward = lambda v, goal, step: min(goal, v + step) if v < goal else max(goal, v - step)
    was = tuple(int(st[k] * 20) for k in ("frost", "water", "ice"))
    if t <= 32.0:
        st["frost"] = toward(st["frost"], min(1.0, 0.36 + 0.64 * (32.0 - t) / 13.0), hours / FROST_HOURS)
    elif t > 33.0:
        st["frost"] = max(0.0, st["frost"] - hours / FROST_GONE_HOURS)
    if t > 33.0:
        st["water"] = min(1.0, st["water"] + hours / MELT_HOURS) if snow > 0.03 else max(0.0, st["water"] - hours / 14.0)
        st["ice"] = max(0.0, st["ice"] - hours / ICE_GONE_HOURS)
    elif t <= 31.5 and st["water"] > 0:
        froze = min(st["water"], hours / FREEZE_HOURS)
        st["water"] -= froze
        st["ice"] = min(1.0, st["ice"] + froze)
    if was != tuple(int(st[k] * 20) for k in ("frost", "water", "ice")) or (max(st["frost"], st["water"], st["ice"]) > 0 and now - _last_save > SAVE_EVERY):
        _last_save = now
        try:
            settings.save("ice", {k: round(v, 4) if k != "ts" else v for k, v in st.items()})
        except Exception:
            pass


def now_on_glass():
    """(frost, icicles), 0 to 1 each."""
    st = _load()
    return st["frost"], st["ice"]


def thawing(temp):
    """How fast things are dripping: 0 not at all, 1 as fast as it gets."""
    return 0.0 if temp is None or temp <= 33.0 else min(1.0, 0.35 + (float(temp) - 33.0) / 14.0)


# ---------------------------------------------------------------------------
# Frost
# ---------------------------------------------------------------------------
_maps = None


def _frost_maps():
    global _maps
    if _maps is None:
        a = np.asarray(Image.open(ART).convert("RGB"), np.float32)
        thin = Image.new("L", (WIDTH, HEIGHT), 255)
        for box in CLEAR:
            ImageDraw.Draw(thin).rectangle(box, fill=70)
        thin = np.asarray(thin.filter(ImageFilter.GaussianBlur(7)), np.float32) / 255
        _maps = a[..., 0] / 255 * thin, (a[..., 1] - 128) / 127, a[..., 2] / 254
    return _maps


def _frost(step, night, look, behind):
    """The frost at this step as a picture to lay on. behind: roughly how light it is all over (rows of colours, 1/16 the size)."""
    thick, lean, when = _frost_maps()
    far = step / float(STEPS) * FROST_MOST * 1.10
    here = np.clip((far - when) / 0.10, 0, 1) * (when <= 1.0)
    ice = thick * here * here * (3 - 2 * here)
    if night:
        rough = np.frombuffer(behind, np.uint8).reshape(HEIGHT // 16, WIDTH // 16, 3)
        rough = np.asarray(Image.fromarray(rough).resize((WIDTH, HEIGHT), Image.BICUBIC), np.float32)
        catch = np.clip(0.62 + 0.95 * lean + 0.35 * ice, 0, 2)[..., None]
        colour = np.array((44, 66, 84), np.float32) * catch + rough * (0.75 + 1.35 * catch)
        cover = np.clip(ice * 1.02, 0, 0.92)
    else:
        catch = np.clip(0.60 + 0.80 * lean + 0.42 * ice, 0, 1)[..., None]
        lo, hi = np.array((112, 158, 196), np.float32), np.array((196, 255, 255), np.float32)
        colour = lo + (hi - lo) * catch
        cover = np.clip(ice * 1.15, 0, 0.94)
    return Image.fromarray(np.dstack([np.clip(colour, 0, 255), cover * 255]).astype(np.uint8), "RGBA")


class Frost:
    """The frost on whatever's showing."""

    def __init__(self):
        self.last = None               # (night, look) and the picture that's up
        self._on = (None, None, None)  # a face, the frost on it, and the two together

    def draw(self, frame, much, night, look):
        step = int(round(STEPS * much))
        if step <= 0:
            self.last = None
            return frame
        behind = None
        if night:                                                  # (rounded off, so the lamps' slow breathing doesn't count as a change)
            small = np.asarray(frame.resize((WIDTH // 16, HEIGHT // 16), Image.BOX).filter(ImageFilter.GaussianBlur(1.0)))
            key = ("behind", look)
            old = _behind.get(key)
            if old is None or np.abs(small.astype(np.int16) - old).max() > 40:
                _behind[key] = old = small.astype(np.int16)
            behind = old.astype(np.uint8).tobytes()
        got = snowlay._get(_frost, step, bool(night), look, behind)
        if got is None:
            got = self.last[1] if self.last and self.last[0] == (night, look) else None
        else:
            self.last = (night, look), got
        if got is None:
            return frame
        if self._on[0] is not frame or self._on[1] is not got:
            out = frame.copy()
            out.paste(got, (0, 0), got)
            self._on = frame, got, out
        return self._on[2]


_behind = {}


def frost_edge(much, rng, n=1):
    """Spots along the edge of the frost as it stands: where it's melting."""
    thick, _, when = _frost_maps()
    out = []
    for _ in range(n * 30):
        x, y = rng.randrange(WIDTH), rng.randrange(HEIGHT)
        if thick[y, x] > 0.12 and abs(when[y, x] - much * FROST_MOST * 1.1) < 0.08:
            out.append((x, y))
            if len(out) == n:
                break
    return out


# ---------------------------------------------------------------------------
# Icicles
# ---------------------------------------------------------------------------
def _hanging(spots, grown, night, seed, lit=False):
    """A row of icicles. spots: [(x, y, how long when fully grown)] in screen pixels, from wherever we're measuring. Returns
    (dx, dy, how much is left of what's there, how much of what's seen through it, from where (dx, dy), the colour added), and the
    tips. lit: at night, lit from the top by what they're hanging off."""
    parts, tips = [], []
    for i, (x0, y0, whole) in enumerate(spots):
        rng = random.Random(seed * 101 + i)
        long = whole * min(1.0, grown * rng.uniform(1.0, 1.35))
        if long < 2.5:
            continue
        root = (1.0 + 0.075 * long) * rng.uniform(0.92, 1.12)                    # half its width at the top
        w, h = int(math.ceil(root * 1.9)) + 4, int(math.ceil(long)) + 4
        ys, xs = np.mgrid[-2 * K:h * K, -w * K:(w + 1) * K].astype(np.float32)
        ys, xs = (ys + 0.5) / K, (xs + 0.5) / K - 0.5
        t = np.clip(ys / long, 0, 1)
        wave, at = rng.uniform(5.0, 8.0), rng.uniform(0, 6)
        ring = np.sin(ys * 2 * math.pi / wave + at) * np.clip(t * 4, 0, 1)
        half = root * ((1 - t) ** 0.80 * (1 + 0.07 * ring) + 0.55 * np.exp(-np.maximum(ys, 0) / 1.5)) + 0.45 * (1 - t ** 6)
        u = (xs - (x0 % 1.0) - rng.uniform(-0.03, 0.03) * ys * t) / np.maximum(half, 0.2)
        cover = np.clip((1 - np.abs(u)) * half * 1.3 + 0.5, 0, 1) * np.clip((long - ys) * 2, 0, 1) * (ys > -1.0)
        a = np.clip(np.abs(u), 0, 1)
        streak = np.exp(-((u + 0.32) / 0.20) ** 2) * (0.75 + 0.25 * ring)
        back = np.exp(-((u - 0.60) / 0.24) ** 2)
        tip = np.exp(-((long - ys) / 1.8) ** 2)
        if night and lit:                                                         # the light comes down inside it
            seen = 0.90 - 0.25 * a ** 3
            glow = 0.30 + 0.70 * (1 - t) ** 1.6
            shine = [c * glow * (0.62 + 0.55 * streak + 0.30 * back) * 0.80 + 120 * tip for c in (236, 190, 128)]
            cast = 0.0
        elif night:
            seen = 0.80 - 0.45 * a ** 3
            shine = [c * (0.80 * streak + 0.42 * back + 0.14 + 0.5 * tip) for c in (126, 164, 188)]
            cast = 0.25
        else:                                                                     # clear, and a little blue where it's thick
            seen = 0.50 - 0.22 * np.clip(-u, 0, 1) ** 4 - 0.30 * np.clip(u, 0, 1) ** 4
            shine = [c * (0.40 + 0.62 * streak + 0.26 * back + 0.3 * tip - 0.16 * a ** 4) for c in (138, 198, 226)]
            cast = 0.34
        under = np.clip(1.2 - np.abs((xs - (x0 % 1.0) - 2.0) / np.maximum(half + 0.7, 0.5)), 0, 1) * np.clip(long + 1.5 - ys, 0, 1) * np.clip(ys - 1.0, 0, 1) * cast      # its shadow
        small = lambda q: q.reshape(q.shape[0] // K, K, q.shape[1] // K, K).mean((1, 3))
        left, through, light, uu = small((1 - cover) * (1 - under)), small(cover * seen), np.dstack([small(cover * c) for c in shine]), small(u * half)
        yy, xx = np.mgrid[-2:h, -w:w + 1]
        keep = (left < 0.985) | (through > 0.015)
        dx, dy = xx[keep] + int(x0 // 1), yy[keep] + int(y0 // 1)
        parts.append((dx.astype(np.int32), dy.astype(np.int32), (left[keep] * 128).astype(np.uint16), (through[keep] * 128).astype(np.uint16),
                      (dx - np.rint(uu[keep] * 2.6)).astype(np.int32), np.maximum(dy, int(y0) + 5).astype(np.int32), light[keep].astype(np.uint16)))
        tips.append((x0, y0 + long))
    return (tuple(np.concatenate(p) for p in zip(*parts)) if parts else None), tuple(tips)


@functools.lru_cache(maxsize=24)
def _undersides(c):
    """Where icicles hang from one of the clock's figures on the plain face: along the bottom of it, [(x, y, how long)] from its origin."""
    from radio import dial
    font = dial.font(dial.CLOCK_PT)
    a, b, _, _ = font.getbbox(c, stroke_width=1)
    mask = font.getmask(c, stroke_width=1)
    m = np.asarray(mask, np.uint8).reshape(mask.size[::-1]) > 128
    low = np.array([np.flatnonzero(col)[-1] if col.any() else -99 for col in m.T])       # the lowest ink in each column
    wide = np.flatnonzero(low > low.max() - 5)
    rng = random.Random(ord(c) * 3)
    out, x = [], float(wide[0]) + rng.uniform(1.5, 4)
    while x <= wide[-1] - 1:
        i = int(round(x))
        if i in wide:
            long = 8 + 11 * rng.random() if len(out) % 2 == 0 else 5 + 5 * rng.random()  # a long one, a short one...
            out.append((x + a, float(low[i]) + b, long * (0.55 if c == ":" else 1.0)))
        x += rng.uniform(6.5, 10.5)
    return tuple(out)


def _on_figure(c, step, night):
    return _hanging(_undersides(c), step / float(ICE_STEPS), night, ord(c), lit=True)


def _eaves():
    """...and along the top of the glass: long ones in the corners, a few short ones between, none to speak of by ON AIR."""
    rng, out, x = random.Random(33), [], 4.0
    while x < WIDTH - 2:
        side = abs(x / WIDTH * 2 - 1)
        long = (10 + 44 * max(0.0, side - 0.30) ** 1.1) * rng.uniform(0.55, 1.25)
        if len(out) % 2:
            long *= 0.48
        if 386 < x < 468:
            long = min(long, 9.0)
        if rng.random() < 0.30 + 0.75 * side:
            out.append((x, -1.0, long))
        x += rng.uniform(6.5, 12) + long * 0.10
    return tuple(out)


def _on_edge(step, night):
    return _hanging(_eaves(), step / float(ICE_STEPS), night, 7)


def _lay(pic, parts):
    """Ice onto a picture (rows x columns x 3 of bytes), which is changed. parts: [(x, y, icicles)]."""
    if not parts:
        return
    flat = pic.reshape(-1, 3)
    dx, dy, left, through, sx, sy, light = (np.concatenate([p[2][i] + (p[0] if i in (0, 4) else p[1] if i in (1, 5) else 0) for p in parts]) for i in range(7))
    on = (dx >= 0) & (dx < WIDTH) & (dy >= 0) & (dy < HEIGHT)
    dx, dy, light = dx[on], dy[on], light[on]
    at = dy * WIDTH + dx
    seen = np.clip(sy[on], 0, HEIGHT - 1) * WIDTH + np.clip(sx[on], 0, WIDTH - 1)
    new = (flat[at] * left[on].astype(np.uint16)[:, None] + flat[seen] * through[on].astype(np.uint16)[:, None]) >> 7
    flat[at] = np.minimum(new + light, 255)


class Icicles:
    """The icicles on the plain face now, and any that have just let go."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.since, self.shown, self.falling = {}, {}, []
        self.last = {}
        self.tips = ()
        self._on = (None, None, None)          # a face, what's hanging on it, and the two together

    def busy(self, now):
        return any(now - f[3] < FALLS for f in self.falling)

    def on(self, frame, much, night, hour, minute, now, quick=False):
        """The face with its icicles. much: 0 to 1. quick: a preview, where it all goes faster."""
        places = snowlay._places(hour, minute, True)
        names = [(i - len(places), c) for i, (c, _, _) in enumerate(places)]
        first = not self.since
        for key in names:
            if key not in self.since:
                self.since[key] = now - 1e6 if first else now + 0.4
        for key in [k for k in self.since if k not in names]:
            del self.since[key]
        want = [(key, _on_figure, (key[1],), x, y, min(1.0, max(0.0, (now - self.since[key]) / (GROWS_IN / (12.0 if quick else 1.0))))) for key, (_, x, y) in zip(names, places)]
        want.append(("edge", _on_edge, (), 0, 0, 1.0))
        out, tips = {}, []
        for key, make, what, x, y, got in want:
            step = int(math.ceil(ICE_STEPS * much * got - 0.01))
            if step <= 0:
                continue
            made = snowlay._get(make, *what, step, bool(night)) or self.last.get((key, night))
            if made and made[0]:
                self.last[key, night] = made
                out[key] = x, y, made[0]
                tips += [(x + a, y + b) for a, b in made[1]]
        self.falling = [f for f in self.falling if now - f[3] < FALLS]
        self.falling += [(x, y, ice, now) for key, (x, y, ice) in self.shown.items() if key not in out and key != "edge" and key not in names]
        self.shown, self.tips = out, tuple(tips)
        hung = tuple((x, y, id(ice)) for x, y, ice in out.values())
        if self.falling or self._on[0] is not frame or self._on[1] != hung:
            pic = np.array(frame)
            _lay(pic, list(out.values()) + [(x, y + int(420 * (now - t) ** 2), ice) for x, y, ice, t in self.falling])
            got = Image.fromarray(pic)
            if self.falling:
                return got
            self._on = frame, hung, got
        return self._on[2]
