"""The cars' real numbers, the way each team paints them - NASCAR's own little pictures.

They're the teams' artwork, so they aren't part of this program: the radio fetches each one
from NASCAR once (as it does the Flyers' logo, radio/nhl.py), keeps it in cache/car_numbers/
and looks again once a month, for when a team changes it. They all change most over the
winter, so every one's fetched again twice in the week of the Daytona 500 (radio/race.py says
when). An old one stays until there's a new one to take its place. Until one's there, or if
there isn't one, the number's drawn in the scoreboard's own lettering (radio/speedway.py).

tick() is for the network worker; everything else only reads what's already been fetched.
"""
import colorsys
import io
import os
import time

import requests
from PIL import Image, ImageChops, ImageDraw

from radio.logs import _log_throttled

URL = "https://cf.nascar.com/data/images/carbadges/1/{number}.png"          # (1 is the Cup Series)
HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "car_numbers")
# the ones to have ready before NASCAR's said who's racing (radio/entries.py)
USUAL = ("12 77 1 2 3 4 5 6 7 8 9 10 11 16 17 19 20 21 22 23 24 34 35 38 41 42 43 45 47 48 51 54 60 71 88 97").split()
TIMEOUT = 10
BETWEEN, IDLE, TRY_AGAIN = 2.0, 60.0, 15 * 60          # seconds: from one to the next, with nothing to do, and after NASCAR didn't answer
NOT_THERE, FRESH = 24 * 3600, 30 * 86400               # how long to believe there isn't one, and how long one's good for


_have = {}               # number -> the picture (cropped, see-through round the outside), or None
_inked = {}              # (number, colour) -> the same with its colours changed for that one
_field = set(USUAL)      # everybody who's racing
_asked = set()           # ...and any other number somebody's wanted to see
_not_before = {}         # number -> when it's worth asking NASCAR again
_failed = {}             # number -> when it last couldn't be had: those go to the back of the line
stamp = 0                # goes up whenever a new one's come in


def _path(number):
    return os.path.join(HERE, number + ".png")


def _open(data):
    """A picture that can be used, or an error."""
    im = Image.open(data)
    if im.format != "PNG" or not (16 <= im.width <= 1000 and 16 <= im.height <= 1000):
        raise ValueError("not a number's picture")
    im = im.convert("RGBA")
    if im.getchannel("A").getextrema()[0] > 200:                             # no see-through in it: take the plain background off, from the corners in
        for at in ((0, 0), (im.width - 1, 0), (0, im.height - 1), (im.width - 1, im.height - 1)):
            ImageDraw.floodfill(im, at, (0, 0, 0, 0), thresh=24)
    box = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
    if box is None:
        raise ValueError("an empty picture")
    return im.crop(box)


def _in(ink, im):
    """The picture with white left white, and all the colour in it this one."""
    r, g, b, a = im.split()
    white = ImageChops.darker(ImageChops.darker(r, g), b)
    out = Image.composite(Image.new("RGB", im.size, (255, 255, 255)), Image.new("RGB", im.size, ink), white)
    out.putalpha(a)
    return out


def badge(number, ink=None):
    """That car's real number, or None if it hasn't been fetched. ink: a colour to have it in instead of the team's."""
    if not number.isdigit() or len(number) > 3:
        return None
    if number not in _have:
        _asked.add(number)
        try:
            _have[number] = _open(_path(number))
        except Exception:
            _have[number] = None
    im = _have[number]
    if ink is None or im is None:
        return im
    if (number, ink) not in _inked:
        _inked[number, ink] = _in(ink, im)
    return _inked[number, ink]


def main_colour(number):
    """The colour there's most of in it (not counting its black and white, if there's any other), or None if there's no picture."""
    im = badge(number)
    if im is None:
        return None
    dots = [c[:3] for c in im.getdata() if c[3] > 160]
    if not dots:
        return None
    hues = {}
    for c in dots:
        h, s, v = colorsys.rgb_to_hsv(*(q / 255.0 for q in c))
        if s > 0.38 and v > 0.22:
            hues.setdefault(int(h * 12 + 0.5) % 12, []).append((s * v, c))
    best = max(hues.values(), key=lambda g: sum(w for w, _ in g), default=[])
    if len(best) > 0.05 * len(dots):                                         # (the shade there's most of: not the blur along the edges)
        shades = {}
        for w, c in best:
            shades.setdefault(tuple(v // 24 for v in c), []).append((w, c))
        best = max(shades.values(), key=lambda g: sum(w for w, _ in g))
        return tuple(int(sum(c[i] for _, c in best) / len(best)) for i in range(3))
    dark = sum(1 for c in dots if sum(c) < 330)
    return (44, 46, 54) if dark > len(dots) / 2 else (196, 199, 206)


def field(numbers):
    """Who's racing, as far as NASCAR's said: these are the ones to keep fetched."""
    global _field
    new = {n for n in numbers if n.isdigit() and len(n) <= 3}
    if new and new != _field:
        for n in new - _field:
            _not_before.pop(n, None)
        _field = new


def _due(now, since, first):
    for n in sorted(set(_field) | set(tuple(_asked)), key=lambda n: (_failed.get(n, 0.0), n not in first, int(n))):
        if now < _not_before.get(n, 0):
            continue
        try:
            when = os.path.getmtime(_path(n))
            if now - when < FRESH and when >= since:                         # (one from "the future" is fine too: the Pi's clock starts out wrong)
                continue
        except OSError:
            pass
        return n
    return None


def tick(now=None, since=0.0, first=("12", "77")):
    """Fetch one, if there's one to fetch. since: any older than this are to be fetched again. first: whose go to the
    front. Returns how many seconds until it next needs calling."""
    global stamp
    now = time.time() if now is None else now
    n = _due(now, since, first)
    if n is None:
        return IDLE
    try:
        r = requests.get(URL.format(number=n), timeout=TIMEOUT)
        code = getattr(r, "status_code", 0)
        if code not in (200, 403, 404):
            raise OSError(f"HTTP {code}")
    except Exception as e:                                                   # NASCAR's not answering: leave it all a while
        _failed[n] = now
        _log_throttled("car numbers", f"Couldn't fetch the car numbers yet ({type(e).__name__}) - will try again.", every=86400)
        return TRY_AGAIN
    try:
        if code != 200:
            raise ValueError("there isn't one")
        im = _open(io.BytesIO(r.content))
        try:
            with open(_path(n), "rb") as f:
                same = f.read() == r.content
        except OSError:
            same = False
        os.makedirs(HERE, exist_ok=True)
        with open(_path(n) + ".tmp", "wb") as f:
            f.write(r.content)
        os.replace(_path(n) + ".tmp", _path(n))
        _failed.pop(n, None)
        if not same or _have.get(n) is None:
            for k in [k for k in _inked if k[0] == n]:
                _inked.pop(k, None)
            _have[n] = im
            stamp += 1
    except Exception:                                                        # none for this car, or not a picture: whatever there was before does
        _failed[n], _not_before[n] = now, now + NOT_THERE
    return BETWEEN
