"""The cars' real numbers, the way each team paints them - NASCAR's own little pictures.

They're the teams' artwork, so they aren't part of this program: the radio fetches each one
from NASCAR once (as it does the Flyers' logo, radio/nhl.py), keeps it in cache/car_numbers/
and looks again once a month, for when a team changes it. Until one's there, or if there
isn't one, the number's drawn in the scoreboard's own lettering (radio/speedway.py).

tick() is for the network worker; everything else only reads what's already been fetched.
"""
import io
import os
import time

import requests
from PIL import Image, ImageChops, ImageDraw

from radio.logs import _log_throttled

URL = "https://cf.nascar.com/data/images/carbadges/1/{number}.png"          # (1 is the Cup Series)
HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "car_numbers")
# the ones to have ready before anybody asks
USUAL = ("12 77 1 2 3 4 5 6 7 8 9 10 11 16 17 19 20 21 22 23 24 34 35 38 41 42 43 45 47 48 51 54 60 71 88 97").split()
TIMEOUT = 10
BETWEEN, IDLE, TRY_AGAIN = 2.0, 60.0, 15 * 60          # seconds: from one to the next, with nothing to do, and after NASCAR didn't answer
NOT_THERE, FRESH = 24 * 3600, 30 * 86400               # how long to believe there isn't one, and how long one's good for

RECOLOUR = {"77": (226, 24, 34)}                       # Hocevar's blue goes red here, to go with the car he's in

_have = {}               # number -> the picture (cropped, see-through round the outside), or None
_asked = set(USUAL)      # every number anybody's wanted
_not_before = {}         # number -> when it's worth asking NASCAR again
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


def _ours(number, im):
    """The picture as it's shown: white stays white, and the colour round it becomes ours where we've got one."""
    ink = RECOLOUR.get(number)
    if ink is None:
        return im
    r, g, b, a = im.split()
    white = ImageChops.darker(ImageChops.darker(r, g), b)
    out = Image.composite(Image.new("RGB", im.size, (255, 255, 255)), Image.new("RGB", im.size, ink), white)
    out.putalpha(a)
    return out


def badge(number):
    """That car's real number, or None if it hasn't been fetched."""
    if not number.isdigit() or len(number) > 3:
        return None
    if number not in _have:
        _asked.add(number)
        try:
            _have[number] = _ours(number, _open(_path(number)))
        except Exception:
            _have[number] = None
    return _have[number]


def _due(now):
    for n in sorted(_asked, key=lambda n: (n not in ("12", "77"), int(n))):
        if now < _not_before.get(n, 0):
            continue
        try:
            if now - os.path.getmtime(_path(n)) < FRESH:                     # (one from "the future" is fine too: the Pi's clock starts out wrong)
                continue
        except OSError:
            pass
        return n
    return None


def tick(now=None):
    """Fetch one, if there's one to fetch. Returns how many seconds until it next needs calling."""
    global stamp
    now = time.time() if now is None else now
    n = _due(now)
    if n is None:
        return IDLE
    try:
        r = requests.get(URL.format(number=n), timeout=TIMEOUT)
        code = getattr(r, "status_code", 0)
        if code not in (200, 403, 404):
            raise OSError(f"HTTP {code}")
    except Exception as e:                                                   # NASCAR's not answering: leave it all a while
        _log_throttled("car numbers", f"Couldn't fetch the car numbers yet ({type(e).__name__}) - will try again.", every=86400)
        return TRY_AGAIN
    try:
        if code != 200:
            raise ValueError("there isn't one")
        im = _ours(n, _open(io.BytesIO(r.content)))
        os.makedirs(HERE, exist_ok=True)
        with open(_path(n) + ".tmp", "wb") as f:
            f.write(r.content)
        os.replace(_path(n) + ".tmp", _path(n))
        _have[n] = im
        stamp += 1
    except Exception:                                                        # none for this car, or not a picture: the drawn number does
        _not_before[n] = now + NOT_THERE
    return BETWEEN
