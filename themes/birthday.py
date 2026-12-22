"""Birthdays (from config.BIRTHDAYS) - the party table.

A fresh build (none of the old bunting/balloons/name-banner art): plum and
berry with warm cream digits at night, bright cream by day, and a party
behind the gauge - a stack of wrapped presents on the left with a bunch of
balloons tied to them, a three-tier cake with frosting drips, sprinkles and
four striped candles on the right, a polka-dot tablecloth with confetti and
a party popper along the bottom. The date line under the clock reads
HAPPY BIRTHDAY and the person's name.

Animations (Decor):
  candles     flicker all the time (and light up the cake at night); now and
              then they all blow out with curls of smoke, then relight one by one
  balloon     now and then one slips free and floats up and away
  popper      every few minutes the party popper goes off and confetti
              flutters down across the face

The pointer is a lit birthday candle.

Whose birthday it is comes from BIRTHDAYS in config.py: each entry shows
from the day before through the day after.
"""

import datetime
import math
import random
import time

from PIL import Image, ImageDraw

from radio import state as _state
from radio.display import HEIGHT, SCALE, WIDTH
from themes.gust import Gust
from themes.base import _date_delta_days, _in_date_window, _theme_forced
from themes.drawkit import Pen

_rng = random.Random()      # the animations' own dice, so they don't shift anyone else's
BIRTHDAY_MODE = "auto"   # "auto" (the day before/after each entry in BIRTHDAYS) | "on" | "off"

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
CANDLES_EVERY = (120, 240)        # the candles blowing out
BALLOON_EVERY = (150, 300)        # a loose balloon
POPPER_EVERY = (90, 180)          # the party popper

LOOK = {
    "night": dict(bg=(30, 12, 34), glow=(78, 34, 76), text=(255, 216, 172), dim=(222, 172, 164)),
    "day": dict(bg=(250, 244, 234), glow=(255, 252, 246), text=(118, 36, 88), dim=(150, 100, 122), logo=(198, 58, 108)),
}
INK = (40, 24, 36)
PINK, TEAL, YELLOW, PURPLE, ORANGE = (240, 96, 150), (40, 186, 190), (250, 204, 60), (150, 96, 214), (250, 140, 60)
PARTY = (PINK, TEAL, YELLOW, PURPLE, ORANGE)
TABLE_Y = 278
KNOT = (42, TABLE_Y - 103)                      # where the balloon strings are tied
CANDLES = [412, 422, 432, 442]
CANDLE_TOP = TABLE_Y - 91                       # top of the top tier, where the candles stand
POPPER = (352, TABLE_Y - 2)


_memo = {"key": None, "until": 0.0, "value": None}
MEMO_SECONDS = 3.0


def _active_birthday():
    """Returns (name, month, day) for whichever birthday should be shown
    right now, or None. Asked dozens of times a frame (every theme check
    goes through it), so the answer is kept for a few seconds instead of
    re-reading the birthday list from disk every time."""
    key = (_theme_forced("birthday"), BIRTHDAY_MODE)
    now = time.time()
    if _memo["key"] == key and now < _memo["until"]:
        return _memo["value"]
    value = _work_out_birthday()
    _memo.update(key=key, until=now + MEMO_SECONDS, value=value)
    return value


def _work_out_birthday():
    """"on" and the manual knob preview both show whichever birthday is
    soonest, since there's no calendar date to anchor a window to in
    either case."""
    forced = _theme_forced("birthday")
    if forced is False:
        return None
    show_soonest = forced is True or BIRTHDAY_MODE == "on"
    if not show_soonest and BIRTHDAY_MODE == "off":
        return None

    today = datetime.datetime.now().date()
    from radio import settings as _settings          # the phone app's list, if it has been used
    bdays = _settings.birthdays(BIRTHDAYS)
    if show_soonest:
        if not bdays:
            return None
        return min(bdays, key=lambda b: _date_delta_days(today, b[1], b[2]))

    candidates = [b for b in bdays if _in_date_window(b[1], b[2], days_before=1, days_after=1)]
    if not candidates:
        return None
    candidates.sort(key=lambda b: _date_delta_days(today, b[1], b[2]))
    return candidates[0]


def birthday_active():
    return _active_birthday() is not None



def date_line():
    """HAPPY BIRTHDAY + the name, on the date line under the clock."""
    b = _active_birthday()
    if b is None:
        return None
    return ("HAPPY BIRTHDAY", str(b[0]).upper())


def _dim(c, night, k=0.62, to=(30, 12, 34)):
    return tuple(int(c[i] * k + to[i] * (1 - k)) for i in range(3)) if night else c


def _pen(w, h, ox=0, oy=0):
    return Pen(w, h, ox, oy, ink=INK)


# ---------------------------------------------------------------------------
# The scene (2x layer behind the gauge, built once per look)
# ---------------------------------------------------------------------------
def _present(p, x0, y0, x1, y1, box, ribbon, night, bow=True):
    box, ribbon = _dim(box, night), _dim(ribbon, night)
    p.box(x0, y0, x1, y1, box, r=1.4)
    mx = (x0 + x1) / 2
    p.box(mx - 2.4, y0, mx + 2.4, y1, ribbon, w=0.6, r=0.3)
    p.box(x0, (y0 + y1) / 2 - 2.2, x1, (y0 + y1) / 2 + 2.2, ribbon, w=0.6, r=0.3)
    rng = random.Random(int(x0 * 7 + y0))
    for _ in range(int((x1 - x0) * (y1 - y0) / 90)):
        dx, dy = rng.uniform(x0 + 3, x1 - 3), rng.uniform(y0 + 3, y1 - 3)
        if abs(dx - mx) > 4.5 and abs(dy - (y0 + y1) / 2) > 4.5:
            p.oval(dx - 1.1, dy - 1.1, dx + 1.1, dy + 1.1, tuple(min(255, c + 60) for c in box), line=None)
    if bow:
        for sgn in (-1, 1):
            p.shape([(mx, y0 - 0.5), (mx + sgn * 4, y0 - 7), (mx + sgn * 10, y0 - 8), (mx + sgn * 11, y0 - 3),
                     (mx + sgn * 6, y0 - 1)], ribbon, w=0.7, it=3)
            p.shape([(mx, y0 - 0.5), (mx + sgn * 5, y0 + 2), (mx + sgn * 7, y0 + 7), (mx + sgn * 3, y0 + 5)], ribbon, w=0.6, it=2)
        p.oval(mx - 2.6, y0 - 3.4, mx + 2.6, y0 + 1.4, ribbon, w=0.7)


def _balloon(p, cx, cy, r, col, night, knot=None, string_len=0.0):
    """A balloon; its string runs to `knot`, or hangs down string_len px if no knot."""
    col = _dim(col, night, 0.72)
    kx, ky = cx, cy + r * 1.18
    string = (120, 110, 120) if night else (150, 140, 150)
    if knot is not None:
        p.line([(kx, ky + 1.5), (kx + (knot[0] - kx) * 0.3 + 4, ky + (knot[1] - ky) * 0.35), (knot[0] + 2, knot[1] - 12), knot],
               string, 0.6)
    elif string_len:
        p.line([(kx, ky + 1.5), (kx + 2.5, ky + string_len * 0.4), (kx - 2, ky + string_len * 0.75), (kx + 1, ky + string_len)],
               string, 0.6)
    pts = []
    for i in range(40):
        t = i / 40 * 2 * math.pi
        w = r * (1 - 0.14 * max(0, math.sin(t)))
        pts.append((cx + math.cos(t) * w, cy + math.sin(t) * r * 1.16))
    p.shape(pts, col, it=0)
    p.shape([(kx - 2, ky + 2.2), (kx, ky - 0.6), (kx + 2, ky + 2.2)], col, w=0.6, it=1)
    p.shape([(cx - r * 0.55, cy - r * 0.55), (cx - r * 0.25, cy - r * 0.8), (cx - r * 0.05, cy - r * 0.62), (cx - r * 0.42, cy - r * 0.2)],
            (255, 255, 255, 150) if not night else (255, 255, 255, 70), line=None, it=3)


def _cake(p, night):
    FROST = (255, 250, 244) if not night else (206, 190, 196)
    SPONGE = [_dim(c, night, 0.7) for c in ((248, 170, 196), (160, 220, 222), (252, 222, 130))]
    PLATE = (236, 236, 240) if not night else (150, 146, 160)
    p.shape([(404, TABLE_Y), (410, TABLE_Y - 8), (446, TABLE_Y - 8), (452, TABLE_Y)], PLATE, it=2)
    p.oval(372, TABLE_Y - 12, 484, TABLE_Y - 5, PLATE)
    tiers = [(382, 474, TABLE_Y - 42, TABLE_Y - 9, 0), (392, 464, TABLE_Y - 68, TABLE_Y - 42, 1),
             (402, 454, TABLE_Y - 90, TABLE_Y - 68, 2)]
    rng = random.Random(7)
    for x0, x1, y0, y1, i in tiers:
        p.box(x0, y0, x1, y1, SPONGE[i], r=2.4)
        cap = [(x0 - 1.5, y0 - 2.5, x1 + 1.5, y0 + 4, 2.2)]          # frosting cap with fat drips down the side
        xx = x0 + 3
        while xx < x1 - 4:
            depth = rng.uniform(4, 11)
            wd = rng.uniform(3.4, 4.6)
            cap.append((xx, y0, xx + wd, y0 + 4 + depth, wd / 2))
            xx += wd + rng.uniform(3, 6)
        p.union(cap, FROST)
        for _ in range(int((x1 - x0) / 4)):                          # sprinkles
            sx, sy = rng.uniform(x0 + 3, x1 - 3), rng.uniform(y0 + 16, y1 - 4)
            a = rng.uniform(0, math.pi)
            col = _dim(rng.choice((PINK, TEAL, YELLOW, PURPLE, (255, 255, 255))), night, 0.7)
            p.line([(sx - math.cos(a) * 1.4, sy - math.sin(a) * 1.4), (sx + math.cos(a) * 1.4, sy + math.sin(a) * 1.4)], col, 0.9, it=0)
    # the candles (their flames are Decor's - they flicker and blow out)
    for i, cx in enumerate(CANDLES):
        col = _dim((PINK, TEAL, YELLOW, PURPLE)[i], night, 0.8)
        p.box(cx - 1.8, CANDLE_TOP - 14, cx + 1.8, CANDLE_TOP - 1, (255, 255, 255) if not night else (210, 206, 214), w=0.6, r=0.6)
        for k in range(3):
            y = CANDLE_TOP - 12 + k * 4
            p.line([(cx - 1.6, y + 1.4), (cx + 1.6, y - 0.6)], col, 1.1, it=0)
        p.line([(cx, CANDLE_TOP - 14), (cx, CANDLE_TOP - 16)], INK, 0.6, it=0)


def _popper(p, night):
    x, y = POPPER
    p.shape([(x - 12, y + 1), (x + 1, y - 7), (x + 3, y - 2), (x - 11, y + 3)], _dim(TEAL, night, 0.8), it=1)
    for k in range(3):
        p.line([(x - 9 + k * 4, y + 1.2 - k * 1.9), (x - 8.2 + k * 4, y - 1.6 - k * 1.9)], _dim(YELLOW, night, 0.8), 0.9, it=0)
    p.oval(x - 0.5, y - 7, x + 4, y - 1.4, _dim(PINK, night, 0.8), w=0.6)


_scene_cache = {}


def scene(night_mode):
    key = bool(night_mode)
    if key not in _scene_cache:
        _scene_cache[key] = _build_scene(key)
    return _scene_cache[key]


def _build_scene(night):
    p = _pen(WIDTH, HEIGHT)
    cloth = (246, 206, 222) if not night else (74, 28, 62)
    cloth_d = (230, 170, 196) if not night else (58, 20, 48)
    edge = (255, 255, 255) if not night else (110, 60, 96)
    p.box(-4, TABLE_Y - 4, WIDTH + 4, TABLE_Y + 1, edge, line=None, r=0)
    p.shape([(-4, TABLE_Y), (WIDTH + 4, TABLE_Y), (WIDTH + 4, HEIGHT + 4), (-4, HEIGHT + 4)], cloth, line=None, it=0)
    for y in range(TABLE_Y + 8, HEIGHT + 8, 12):                       # polka dots
        for x in range(-4 + (y // 12 % 2) * 8, WIDTH + 8, 16):
            p.oval(x - 1.8, y - 1.8, x + 1.8, y + 1.8, cloth_d, line=None)
    p.line([(-4, TABLE_Y - 4), (WIDTH + 4, TABLE_Y - 4)], INK, 0.8, it=0)
    rng = random.Random(3)
    for _ in range(40):                                               # confetti on the table
        x = rng.uniform(0, WIDTH)
        y = rng.uniform(TABLE_Y - 3, TABLE_Y + 1)
        p.box(x - 1.2, y - 0.8, x + 1.2, y + 0.8, _dim(rng.choice(PARTY), night, 0.8), line=None, r=0.3)
    _present(p, 6, TABLE_Y - 58, 80, TABLE_Y - 3, PURPLE, YELLOW, night, bow=False)
    _present(p, 84, TABLE_Y - 34, 124, TABLE_Y - 3, TEAL, PINK, night)
    for cx, cy, r, col in BUNCH:
        _balloon(p, cx, cy, r, col, night, KNOT)
    _present(p, 16, TABLE_Y - 94, 68, TABLE_Y - 58, PINK, (255, 255, 255), night)   # on top of the strings' ends
    _cake(p, night)
    _popper(p, night)
    return p.out(scale=SCALE)


BUNCH = ((20, 100, 15, TEAL), (64, 80, 17, PINK), (104, 110, 14, YELLOW), (32, 50, 14, PURPLE), (92, 38, 13, ORANGE))


# ---------------------------------------------------------------------------
# Candle flames: flicker, and now and then blow out and relight
# ---------------------------------------------------------------------------
_sprite_cache = {}
FLAME_W, FLAME_H = 24, 30


def _flame(variant, night):
    """variant 0-3: a slightly different height/lean each, for the flicker. None = a relight spark."""
    key = ("flame", variant, night)
    if key in _sprite_cache:
        return _sprite_cache[key]
    p = _pen(FLAME_W, FLAME_H)
    cx, base = FLAME_W / 2, FLAME_H - 6              # the flame's base (just above the wick)
    if variant is None:
        for a in range(6):
            ang = a * math.pi / 3
            p.line([(cx, base - 2), (cx + 3.4 * math.cos(ang), base - 2 + 3.4 * math.sin(ang))], (255, 230, 150), 0.6, it=0)
    else:
        lean, tall = ((0, 1.0), (0.7, 0.92), (-0.6, 1.06), (0.2, 0.86))[variant]
        if night:
            p.glow(cx, base - 4, 9, (255, 190, 90), 130)
        h = 8.6 * tall
        p.shape([(cx + lean * 1.6, base - h), (cx + 2.4, base - 3.2), (cx + 1.6, base), (cx - 1.6, base), (cx - 2.4, base - 3.2)],
                (255, 170, 50), line=(200, 90, 20), w=0.5, it=2)
        p.shape([(cx + lean, base - h * 0.7), (cx + 1.1, base - 2.6), (cx, base - 0.8), (cx - 1.1, base - 2.6)], (255, 244, 170),
                line=None, it=2)
    _sprite_cache[key] = p.out()
    return _sprite_cache[key]


class Candles:
    OUT_GAP = 0.14               # the flames go out right to left, this far apart
    DARK = 3.2                   # seconds with the candles out (smoke curling)
    RELIGHT_GAP = 0.45

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*CANDLES_EVERY)
        self.phase = [_rng.uniform(0, 10) for _ in CANDLES]

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            self.t0 = now

    def draw(self, frame, night, now):
        e = None if self.t0 is None else now - self.t0
        n = len(CANDLES)
        if e is not None and e > n * self.OUT_GAP + self.DARK + n * self.RELIGHT_GAP + 0.6:
            self.t0, e = None, None
            self.next_at = now + _rng.uniform(*CANDLES_EVERY)
        d = None
        for i, cx in enumerate(CANDLES):
            spr = None
            if e is None:
                spr = _flame(int(now * 6 + self.phase[i] * 7) % 4, night)
            else:
                out_at = (n - 1 - i) * self.OUT_GAP
                relight_at = n * self.OUT_GAP + self.DARK + i * self.RELIGHT_GAP
                if e < out_at:
                    spr = _flame(int(now * 6 + self.phase[i] * 7) % 4, night)
                elif e < relight_at:
                    k = e - out_at                                  # smoke curling up from the wick
                    if d is None:
                        d = ImageDraw.Draw(frame, "RGBA")
                    col = (190, 184, 190) if not night else (130, 120, 136)
                    for j in range(4):
                        u = (k * 0.55 - j * 0.16)
                        if not 0 <= u <= 1:
                            continue
                        sx = cx + 3.2 * math.sin(u * 5 + i) + u * 3
                        sy = CANDLE_TOP - 17 - u * 30
                        r = 1.2 + u * 2.6
                        a = int(170 * (1 - u))
                        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=col + (a,))
                elif e < relight_at + 0.25:
                    spr = _flame(None, night)                       # the match touches the wick
                else:
                    spr = _flame(int(now * 6 + self.phase[i] * 7) % 4, night)
            if spr is not None:
                frame.paste(spr, (int(cx - FLAME_W / 2), int(CANDLE_TOP - 16.4 - (FLAME_H - 6))), spr)


# ---------------------------------------------------------------------------
# A balloon slips free and floats away
# ---------------------------------------------------------------------------
BAL_W, BAL_H = 40, 70


def _loose_balloon(col, night):
    key = ("bal", col, night)
    if key in _sprite_cache:
        return _sprite_cache[key]
    p = _pen(BAL_W, BAL_H)
    _balloon(p, BAL_W / 2, 18, 14, col, night, string_len=34)
    _sprite_cache[key] = p.out()
    return _sprite_cache[key]


class LooseBalloon:
    SPEED = 26.0

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*BALLOON_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at:
            self.t0 = now
            self.col = _rng.choice(PARTY)
            self.sway = _rng.uniform(5, 9)

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        x = 58 + e * 7 + self.sway * math.sin(e * 1.3)
        y = 70 - e * self.SPEED
        if y < -BAL_H - 4:
            self.t0 = None
            self.next_at = now + _rng.uniform(*BALLOON_EVERY)
            return
        spr = _loose_balloon(self.col, night)
        frame.paste(spr, (int(x - BAL_W / 2), int(y)), spr)


# ---------------------------------------------------------------------------
# The party popper goes off: confetti flutters down across the face
# ---------------------------------------------------------------------------
def _confetti(col, rot, night):
    key = ("conf", col, rot, night)
    if key in _sprite_cache:
        return _sprite_cache[key]
    p = _pen(8, 8)
    c = _dim(col, night, 0.85)
    w = (2.6, 1.6, 0.6, 1.6)[rot]                     # a little rectangle tumbling end over end
    p.box(4 - w, 2.6, 4 + w, 5.4, c, line=None, r=0.4)
    _sprite_cache[key] = p.out()
    return _sprite_cache[key]


class Popper:
    PIECES = 26
    SECONDS = 9.0

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _rng.uniform(*POPPER_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at:
            if other_active:
                self.next_at = now + 20
                return
            self.t0 = now
            self.bits = []
            for _ in range(self.PIECES):
                ang = math.radians(_rng.uniform(100, 150))              # up and to the left
                v = _rng.uniform(120, 230)
                self.bits.append(dict(vx=math.cos(ang) * v, vy=-math.sin(ang) * v, col=_rng.choice(PARTY),
                                      spin=_rng.uniform(3, 7), ph=_rng.uniform(0, 6.3), sway=_rng.uniform(4, 10)))

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS:
            self.t0 = None
            self.next_at = now + _rng.uniform(*POPPER_EVERY)
            return
        x0, y0 = POPPER[0] + 2, POPPER[1] - 5
        if e < 0.3:                                                     # the pop
            d = ImageDraw.Draw(frame)
            r = 3 + e * 20
            for a in range(8):
                ang = a * math.pi / 4
                d.line([(x0 + math.cos(ang) * r * 0.4, y0 + math.sin(ang) * r * 0.4),
                        (x0 + math.cos(ang) * r, y0 + math.sin(ang) * r)], fill=(255, 236, 160), width=1)
        drag, fall = 2.2, 24.0
        for b in self.bits:
            # shot out fast, air drag slows it, then it flutters down at a gentle speed
            k = 1 - math.exp(-drag * e)
            x = x0 + b["vx"] / drag * k + b["sway"] * math.sin(e * 2.2 + b["ph"]) * min(1, e)
            y = y0 + b["vy"] / drag * k + fall * max(0.0, e - 0.4)
            if y > TABLE_Y + 2 or x < -6:
                continue
            spr = _confetti(b["col"], int(e * b["spin"] + b["ph"]) % 4, night)
            frame.paste(spr, (int(x) - 4, int(y) - 4), spr)


try:
    # Family birthdays - kept in config.py (never pasted back into chat)
    # rather than in this file, same reasoning as the API keys above.
    # Falls back to an empty list so an old config.py without this entry
    # doesn't crash the radio - the birthday theme just never triggers.
    from config import BIRTHDAYS
except ImportError:
    BIRTHDAYS = []


# ======================================================================
# How the radio uses this theme (the same hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "birthday"
active = birthday_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "pop"


def boot_touch(decor, at, night_mode):
    """The party popper goes off."""
    decor.popper.next_at = at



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
        self.gust = Gust([("confetti", (236, 64, 80)), ("confetti", (250, 190, 40)), ("confetti", (60, 170, 220)), ("confetti", (120, 200, 90)), ("streamer", (200, 110, 220)), ("streamer", (250, 140, 60)), ("star", (250, 214, 80))])      # blows across the screen - and the one thing over album art
        self.candles = Candles()
        self.balloon = LooseBalloon()
        self.popper = Popper()

    def draw(self, frame, night_mode, t, dt):
        if _active_birthday() is None:
            return
        now = time.time()
        night = bool(night_mode)
        face = _state.on_face             # the cake's candles and the popper sit on the table
        scene = _offstage(frame)
        if face:
            self.candles.maybe_start(now, other_active=self.popper.active())
            self.popper.maybe_start(now, other_active=self.candles.active())
        self.balloon.maybe_start(now)
        self.candles.draw(scene, night, now)
        self.balloon.draw(frame, night, now)
        self.popper.draw(scene, night, now)
        self.gust.maybe_start(now)
        self.gust.draw(frame, night, now)


def draw_pointer(poly, seg, circle):
    """A striped birthday candle, lit: its base is at the scale, the flame on
    top. Pointer space: tip at (0, 0), pointing along +x."""
    OUT = (60, 30, 40)
    WHITE = (252, 250, 244)
    STRIPE = (236, 84, 140)
    body = [(0, -2.4), (-18, -2.4), (-18, 2.4), (0, 2.4)]
    seg(body + [body[0]], OUT, 1.6)
    poly(body, WHITE)
    for k in range(4):
        x = -3 - k * 4.4
        poly([(x, -2.4), (x - 2.2, -2.4), (x - 4.2, 2.4), (x - 2, 2.4)], STRIPE)
    seg([(-18, 0), (-20.4, 0)], (40, 30, 30), 0.8)
    flame = [(-19.8, 0), (-21.6, -2.8), (-25, -3.2), (-29.5, 0), (-25, 3.2), (-21.6, 2.8)]
    seg(flame + [flame[0]], (210, 100, 20), 0.9)
    poly(flame, (255, 170, 50))
    poly([(-20.8, 0), (-22.2, -1.4), (-25, -1.6), (-27, 0), (-25, 1.6), (-22.2, 1.4)], (255, 240, 160))
