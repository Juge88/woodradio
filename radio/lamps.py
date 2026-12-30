"""The two bulbs under the plain dial at night, when something's up with them.

  a tired bulb   once an evening the right-hand one buzzes, drops out, and catches again, like it's
                 loose in its socket. The numbers have their own light, so they stay lit
  a storm        when lightning hits, both sag and flicker for a second, the numbers a little with
                 them, and the needle gives a jump

A bulb's light doesn't switch on and off: the filament takes a moment to cool, going redder as it does, and
less of one to heat back up. Everything the bulbs light is in the bottom half of the screen, and
that's all that gets sent again, so it keeps up. (Dim the whole of this screen at once and you see it happen
from the top down.)
"""
import datetime
import random

import numpy as np
from PIL import Image

from radio.dial import FILAMENT
from radio.display import HEIGHT, WIDTH

BULBS = ((147.0, 326.0), (329.0, 326.0))       # where they sit, left and right, just under the glass
TOP = 156                      # the first row they light
NUMBERS_TOP = 40               # ...and the first row the numbers' own light reaches
NUMBERS_SAG = 0.30             # in a storm, how much of the sag the numbers get
COOLS, HEATS = 0.085, 0.05     # seconds for most of the change
STEPS = 14                     # shades of dim
EVENING = (17, 23)             # the hours a tired bulb plays up between
STORM = ((0.03, 0.15, 0.30), (0.15, 0.24, 0.85), (0.24, 0.42, 0.12), (0.42, 0.52, 0.75), (0.52, 0.60, 0.35))   # (from, to, how much gets through)
STORM_SECONDS = 1.2

_rng = random.Random()
_tables = {}


def _smooth(a, b, x):
    x = np.clip((x - a) / float(b - a), 0, 1)
    return x * x * (3 - 2 * x)


def _shares(top):
    """How much of the light at each spot from this row down is each bulb's."""
    yy, xx = np.mgrid[top:HEIGHT, 0:WIDTH].astype(np.float32)
    near = [1 / (1 + ((xx - x) / 78.0) ** 2 + ((yy - y) / 92.0) ** 2) ** 1.5 for x, y in BULBS]
    return [n / (near[0] + near[1] + 0.03) * _smooth(top, 232, yy) for n in near]


def _table(which, step):
    """What to multiply the picture by (128 is as it was), for a bulb this dim. which: "right" or "both"."""
    key = which, step
    if key not in _tables:
        lit = max(0.035, step / float(STEPS))
        redder = np.array(FILAMENT, np.float32) / 2.0
        if which == "right":
            left = 1 - _shares(TOP)[1] * (1 - lit * lit)
        else:                                                      # ...and the numbers above, a little
            y = np.arange(NUMBERS_TOP, HEIGHT, dtype=np.float32)[:, None]
            left = 1 - np.maximum(sum(_shares(NUMBERS_TOP)) * (1 - lit * lit), _smooth(NUMBERS_TOP, NUMBERS_TOP + 40, y) * (1 - (1 - (1 - lit) * NUMBERS_SAG) ** 2))
        _tables[key] = np.round(np.sqrt(left[..., None] ** redder) * 128).astype(np.uint8)
    return _tables[key]


def _sag(contact, seconds):
    """How brightly it's lit, 200 times a second, given when the current gets through."""
    out, lit = [], 1.0
    for i in range(int(seconds * 200) + 1):
        t = i / 200.0
        gets = next((v for a, b, v in contact if a <= t < b), 1.0)
        lit += (gets - lit) * 0.005 / (COOLS if gets < lit else HEATS)
        out.append(lit)
    return out


def _loose(rng):
    """One spell of a loose bulb: a buzz, out, and back with a stutter or two. Returns (when the current gets through, how long)."""
    t, contact = 0.0, []
    for _ in range(rng.randint(4, 7)):
        long = rng.uniform(0.05, 0.12)
        contact.append((t, t + long, rng.choice((0.05, 0.1, 0.25, 0.4))))
        t += long + rng.uniform(0.07, 0.24)
    out = rng.uniform(0.7, 1.4)
    contact.append((t, t + out, 0.0))
    t += out
    for _ in range(rng.randint(1, 3)):
        t += rng.uniform(0.10, 0.18)
        long = rng.uniform(0.06, 0.13)
        contact.append((t, t + long, rng.choice((0.1, 0.3, 0.5))))
        t += long
    return contact, t + 0.35


class Lamps:
    def __init__(self):
        self.spell = None              # (which, when it began, how bright it is as it goes)
        self.tonight = None            # the evening its turn was picked for
        self.due = None
        self.last_strike = None

    # ------------------------------------------------------------------
    def strike(self, now, night):
        """Lightning's hit."""
        if night:
            self.spell = ("both", now, _sag(STORM, STORM_SECONDS))

    def play_up(self, now):
        contact, long = _loose(_rng)
        self.spell = ("right", now, _sag(contact, long))
        self.due = None

    def busy(self, now):
        return self.spell is not None and now - self.spell[1] < len(self.spell[2]) / 200.0

    def _turn(self, now):
        """Is it time for the tired bulb? Once an evening, some time while the radio's likely to be looked at."""
        clock = datetime.datetime.fromtimestamp(now)
        if not EVENING[0] <= clock.hour < EVENING[1]:
            self.due = None
            return False
        if self.tonight != clock.date():
            self.tonight = clock.date()
            left = (clock.replace(hour=EVENING[1], minute=0, second=0, microsecond=0) - clock).total_seconds()
            self.due = now + _rng.uniform(0.05, 0.75) * left
        return self.due is not None and now >= self.due

    def draw(self, frame, now, night, quiet=False):
        """The plain face, as its bulbs are lighting it just now. quiet: not the time for the tired bulb to start."""
        if not night:
            self.spell = None
            return frame
        if self.spell is None and self._turn(now):
            if quiet:
                self.due = now + _rng.uniform(20, 120)              # (something else is going on: in a minute, then)
            else:
                self.play_up(now)
        if self.spell is None:
            return frame
        which, began, lit = self.spell
        at = int((now - began) * 200)
        if not 0 <= at < len(lit):
            self.spell = None
            return frame
        step = int(round(max(0.0, min(1.0, lit[at])) * STEPS))
        if step >= STEPS:
            return frame
        much = _table(which, step)
        top = TOP if which == "right" else NUMBERS_TOP
        area = np.array(frame.crop((0, top, WIDTH, HEIGHT)), dtype=np.uint16)
        area *= much
        area >>= 7
        frame = frame.copy()
        frame.paste(Image.fromarray(area.astype(np.uint8)), (0, top))
        return frame
