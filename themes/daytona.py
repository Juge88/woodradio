"""Daytona - race week at the speedway.

The view is from the frontstretch grandstand, high up, looking across the
tri-oval: DAYTONA in the grass with the rows of racing flags either side, the
pit road and its war wagons, the far turns, the light towers, and a full house
in the stands. Shows during Daytona 500 week and the summer race week (dates
from radio/nascar.py: NASCAR's schedule feed, with a fixed-date fallback).

Every few seconds-to-a-minute something happens on the track. Each moment is a
short pre-rendered clip (made offline - a Pi 3 can't draw cars live) played
UNDER the clock, date and gauge, so the cars run behind the numbers:

  Day     the 2004 Daytona 500 field screaming past, Dale Jr.'s red #8 leading
          Blue Angels-style jets with red/white/blue smoke
          1998: Dale Sr.'s donuts in the infield grass
  Night   the 2004 field again, under the lights - the regular one, every 10-20 seconds
          July 2001: Jr. and Waltrip celebrating on their roofs in the grass,
          fireworks overhead
          a fireworks show on its own
          the 2009 Coke Zero 400, last lap - the big one, and Stewart's 14
          takes the checkered flag
          the 2009 field streaking past, Stewart's 14 leading

The fans cheer as the cars reach them, the flagman waves the green, and in
between a fan or two stretches or waves, a blimp drifts over (day) and cameras
flash in the stands (night).

The pointer is a checkered flag.

How the clips are stored (they're made by release/daytona_art/): each one is a
pile of strips - a few screen rows by the full width - and, for every frame, the
strips showing then. A strip is only unpacked, and the face laid over it, once -
when it first shows - then kept, so a frame costs only what changed in it.

How the clips get under the face: the face is drawn first as always (clock,
date, gauge - with the idle scene behind it). For each clip frame we work out
what the face added on top of the plain background (the difference between the
two), and lay exactly that over the clip frame - opaque pieces (digits, scale)
stay solid, glows stay glows, and the cars show through everywhere else.
"""

import json
import math
import os
import random
import threading
import time
import zlib
from io import BytesIO

import numpy as np
from PIL import Image

from radio import nascar
from radio.display import HEIGHT, SH, SW, WIDTH
from themes.gust import Gust
from themes.base import _theme_forced

NAME = "daytona"
DAYTONA_MODE = "auto"          # "auto" (race weeks) | "on" | "off"

# How often a moment comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the
# knob - the first one starts within a few seconds instead (themes.kick_decor).
EVERY = (25, 50)
NIGHT_EVERY = (14, 24)         # at night the race (the 2004 field under the lights) comes round this often...
NIGHT_SPECIAL = 0.35           # ...and this share of the time it's one of the night specials instead
SHOWCASE_GAP = (0.8, 1.6)      # previewing with the knob: every moment back to back, this far apart
CHAIN_GAP = 0.5                # between Dale's pit road and his donuts (seconds)
FLASH_EVERY = (0.8, 2.6)       # camera flashes in the stands at night...
FLASH_EVERY_BUSY = (0.35, 1.0) # ...and while something's happening
BLIMP_SPEED = 2.0              # pixels a second (it moves on the same half-second beat as the fans)
BLIMP_REST = 45                # seconds before it comes round again
MASK_LO, MASK_HI = 28, 70      # how far a pixel must differ from the plain background to count as "the face"

DAY_MOMENTS = [("field",), ("flyover",), ("donuts",)]
NIGHT_RACE = ("nightfield04",)
NIGHT_MOMENTS = [("celebrate",), ("crash",), ("nightfield",), ("fireworks",)]

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "daytona_assets")

ON_ALBUM_ART = False     # (no longer read: over album art every theme shows only its gust - main.py)

LOOK = {
    "day": dict(bg=(146, 192, 232), glow=(212, 230, 248), text=(22, 34, 70), dim=(40, 52, 86),
                logo=(200, 30, 40)),
    "night": dict(bg=(8, 12, 30), glow=(26, 32, 64), text=(250, 240, 214), dim=(214, 206, 190)),
}


def active():
    forced = _theme_forced("daytona")
    if forced is not None:
        return forced
    if DAYTONA_MODE == "on":
        return True
    if DAYTONA_MODE == "off":
        return False
    return nascar.in_window()


# ---------------------------------------------------------------------------
# The painted scene (2x layer, like every theme's scene) and the clips
# ---------------------------------------------------------------------------
_scene_cache = {}
_index = None


SCENE_DISK_CACHE = False   # its scene comes from its own pictures already (radio.face.theme_scene)


def scene(night_mode):
    """The speedway, painted into the background behind the face."""
    key = bool(night_mode)
    img = _scene_cache.get(key)
    if img is None:
        path = os.path.join(ASSETS, "scene_night.png" if key else "scene_day.png")
        try:
            img = Image.open(path).convert("RGBA")
            if img.size != (SW, SH):
                img = img.resize((SW, SH), Image.LANCZOS)
        except Exception as e:
            print(f"Daytona scene missing ({type(e).__name__}) - plain background.")
            img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
        _scene_cache[key] = img
    return img


def _clips():
    """The clip index (clips.json), read once. {} if the assets aren't there."""
    global _index
    if _index is None:
        try:
            with open(os.path.join(ASSETS, "clips.json")) as f:
                _index = json.load(f)
        except Exception as e:
            print(f"Daytona clips missing ({type(e).__name__}) - no moments.")
            _index = {}
    return _index


_data = {}


def _clip_bytes(meta):
    """The whole clip file, read once when it first plays (one file per clip, a few MB) - no
    seeking around the SD card in the middle of a moment. Only the moment playing now and the
    little idle loop are kept."""
    name = meta["file"]
    buf = _data.get(name)
    if buf is None:
        with open(os.path.join(ASSETS, name), "rb") as f:
            buf = f.read()
        for old in [k for k in _data if "idle" not in k or "idle" in name]:
            del _data[old]
        _data[name] = buf
    return buf


def _face_over(face, bg):
    """What the face (clock, date, gauge, ON AIR...) puts on top of the plain background, as just
    the pixels it touches, in row order. Solid ones (digits, scale, text): where they are and their
    colour. Soft ones (edges, glows): where they are, and add/mul so that the result over any
    picture is (add + mul * picture) >> 8."""
    diff = (face.astype(np.int16) - bg).reshape(-1, 3)
    mag = np.abs(diff).max(axis=1)
    m = np.clip((mag.astype(np.int32) - MASK_LO) * 256 // (MASK_HI - MASK_LO), 0, 256)
    flat = face.reshape(-1, 3)
    hard = np.flatnonzero(m == 256)
    soft = np.flatnonzero((mag > 4) & (m < 256))
    mul = 256 - m[soft][:, None]
    return hard, flat[hard], soft, m[soft][:, None] * flat[soft].astype(np.int32) + mul * diff[soft], mul


class Player:
    """Plays one clip's strips under the face, keeping every strip it has already done."""

    def __init__(self):
        self.key = None
        self.last = -1             # the newest strip already in self.canvas
        self.i = -1

    def draw(self, frame, meta, i, night):
        buf = _clip_bytes(meta)
        Y0, Y1 = meta["y0"], meta["y1"]
        face = np.asarray(frame.crop((0, Y0, WIDTH, Y1)))
        key = (meta["file"], zlib.crc32(face[::4].tobytes()))
        if key != self.key or i < self.i:                      # a new clip, the minute changed, or it's gone round again
            if key != self.key:
                self.over = _face_over(face, _plain_background(night)[Y0:Y1])
                pal = meta.get("palette")
                self.palette = None if pal is None else np.array(pal, np.uint8).reshape(256, 3)
                self.key = key
            self.canvas = face.copy()
            self.image = None
            self.last = -1
        self.i = i
        hard, colour, soft, add, mul = self.over
        tiles, last = meta["tiles"], self.last
        for k in meta["show"][i]:
            if k <= last:
                continue
            r0, r1, off, size = tiles[k]
            a, b = r0 - Y0, r1 - Y0
            if off < 0:
                self.canvas[a:b] = face[a:b]                   # back to the scene as it was
            else:
                if self.palette is not None:                   # flat-colour clips: a colour number per pixel, nothing to unpack
                    rows = self.palette[np.frombuffer(buf, np.uint8, size, off).reshape(b - a, WIDTH)]
                else:                                          # skies: small JPEGs
                    rows = np.array(Image.open(BytesIO(buf[off:off + size])))
                # the strip, with the face laid over it
                flat, p0, p1 = rows.reshape(-1, 3), a * WIDTH, b * WIDTH
                k0, k1 = np.searchsorted(soft, (p0, p1))
                if k1 > k0:
                    at = soft[k0:k1] - p0
                    flat[at] = np.clip((add[k0:k1] + mul[k0:k1] * flat[at]) >> 8, 0, 255)
                k0, k1 = np.searchsorted(hard, (p0, p1))
                if k1 > k0:
                    flat[hard[k0:k1] - p0] = colour[k0:k1]
                self.canvas[a:b] = rows
            self.last = max(self.last, k)
            self.image = None
        if self.image is None:
            self.image = Image.fromarray(self.canvas)
        frame.paste(self.image, (0, Y0))


_bg_cache = {}


def _plain_background(night):
    """The face's own background (idle scene, no clock or gauge) at screen size."""
    arr = _bg_cache.get(night)
    if arr is None:
        from radio import face
        from radio.display import downsample
        img = downsample(face.face_background(night), (WIDTH, HEIGHT))
        arr = np.asarray(img.convert("RGB"), dtype=np.int16)
        _bg_cache.clear()                       # only the current look is ever needed
        _bg_cache[night] = arr
    return arr


def _preload(meta, night):
    """Everything a clip's first frame needs, fetched off the drawing loop."""
    try:
        if meta is not None:
            _clip_bytes(meta)
        _plain_background(night)
    except Exception as e:
        print(f"Clip preload failed ({type(e).__name__}: {e}) - it'll load as it plays.")


# ---------------------------------------------------------------------------
# The moments
# ---------------------------------------------------------------------------
class Show:
    """Plays one moment (one clip, or Dale's two in a row) every so often."""

    def __init__(self):
        self.next_at = time.time() + random.uniform(*EVERY)
        self.t0 = None             # when the clip now playing started (None = nothing playing)
        self.seq = []              # clips still to come in this moment
        self.cur = None
        self.last = None           # the last moment played, so it never repeats back to back
        self.player = Player()
        self._failed = False
        self._loading = None       # the thread fetching the next clip (see _next_clip)
        self._load_started = 0.0
        self.showcase_until = 0.0  # while previewing with the knob: moments back to back
        self._turn = -1

    def active(self):
        return self.t0 is not None

    def _end(self, now):
        night = self.cur is not None and bool(_clips().get(self.cur, {}).get("night"))
        self.t0 = None
        self.cur = None
        self.seq = []
        self._loading = None
        if self.showcase_until > now:
            self.next_at = now + random.uniform(*SHOWCASE_GAP)
        else:
            self.next_at = now + random.uniform(*(NIGHT_EVERY if night else EVERY))

    def _start(self, now, night):
        clips = _clips()
        if night:
            specials = [m for m in NIGHT_MOMENTS if all(k in clips for k in m)]
            race = NIGHT_RACE if all(k in clips for k in NIGHT_RACE) else None
            every = ([race] if race else []) + specials
        else:
            every = [m for m in DAY_MOMENTS if all(k in clips for k in m)]
        if not every:
            self.next_at = now + random.uniform(*EVERY)
            return
        if self.showcase_until > now:
            # showing off: go round every moment in turn
            self._turn = (self._turn + 1) % len(every)
            pick = every[self._turn]
        elif night and race and (random.random() >= NIGHT_SPECIAL or not specials):
            pick = race
        else:
            pool = [m for m in (specials if night else every) if m != self.last] or every
            pick = random.choice(pool)
        self.last = pick
        self.seq = list(pick)
        self._next_clip(now, 0.0)

    def _next_clip(self, now, gap):
        self.cur = self.seq.pop(0)
        self.t0 = now + gap
        # Get the clip off the SD card (a few MB) and the plain background
        # ready in the background, and only start the clock once they are:
        # reading them on the first frame used to freeze the screen for a
        # moment and then jump into the clip part-way through.
        meta = _clips().get(self.cur)
        night = bool(meta and meta.get("night"))
        self._loading = threading.Thread(target=_preload, args=(meta, night), daemon=True, name="clip-load")
        self._load_started = time.monotonic()
        self._loading.start()

    def draw(self, frame, night, now):
        clips = _clips()
        if not clips or self._failed or frame.size != (WIDTH, HEIGHT):
            return
        if self.t0 is None:
            if now < self.next_at:
                return
            self._start(now, night)
            if self.t0 is None:
                return
        meta = clips.get(self.cur)
        if meta is None or bool(meta["night"]) != night:     # dusk or dawn came mid-moment
            self._end(now)
            return
        if self._loading is not None:
            if self._loading.is_alive() and time.monotonic() - self._load_started < 6.0:
                self.t0 = max(self.t0, now + 0.01)           # not ready yet: the idle scene stays up
                return
            self._loading = None
        e = now - self.t0
        if e < 0:
            return                                           # the gap between Dale's two clips
        i = int(e * meta["fps"])
        if i >= meta["frames"]:
            if self.seq:
                self._next_clip(now, CHAIN_GAP)
            else:
                self._end(now)
            return
        try:
            self.player.draw(frame, meta, i, night)
        except Exception as e2:
            print(f"Daytona clip error ({type(e2).__name__}: {e2}) - turning the moments off for now.")
            self._failed = True
            self._end(now)


class Quiet:
    """The little things going on between moments. All cheap: a few strips every
    now and then, at the radio's slow idle pace."""

    def __init__(self):
        self.player = Player()
        self.loop0 = None
        self.rng = random.Random()
        self.flash_at = 0.0
        self.flash = None
        self.blimp0 = time.time() - 110         # partway over already
        self._blimp = None
        self._under = None
        self._star = None
        self._failed = False

    def draw(self, frame, night, now, busy):
        if self._failed or frame.size != (WIDTH, HEIGHT) or not _clips():
            return
        try:
            if not night:
                self._draw_blimp(frame, now)
            if busy:
                self.loop0 = None
            else:
                self._fans(frame, night, now)
            if night:
                self._flashes(frame, now, busy)
        except Exception as e:
            print(f"Daytona idle error ({type(e).__name__}: {e}) - leaving it still.")
            self._failed = True

    def _fans(self, frame, night, now):
        meta = _clips().get("idle_night" if night else "idle_day")
        if meta is None:
            return
        if self.loop0 is None:
            self.loop0 = int(now * 2) / 2
        self.player.draw(frame, meta, int((now - self.loop0) * meta["fps"]) % meta["frames"], night)

    def _draw_blimp(self, frame, now):
        if self._blimp is None:
            with Image.open(os.path.join(ASSETS, "blimp.png")) as im:
                self._blimp = np.asarray(im.convert("RGBA")).astype(np.int32)
        h, w = self._blimp.shape[:2]
        trip = (WIDTH + w) / BLIMP_SPEED
        e = (int(now * 2) / 2 - self.blimp0) % (trip + BLIMP_REST)
        if e > trip:
            return
        x, y = int(e * BLIMP_SPEED) - w, 70 + int(round(1.4 * math.sin(e * 0.3)))
        x0, x1 = max(0, x), min(WIDTH, x + w)
        if x1 <= x0:
            return
        here = np.asarray(frame.crop((x0, y, x1, y + h)))
        key = (x, y, zlib.crc32(here))
        if self._under is None or self._under[0] != key:       # it passes behind the clock's digits
            mag = np.abs(here.astype(np.int16) - _plain_background(False)[y:y + h, x0:x1]).max(axis=2).astype(np.int32)
            free = 256 - np.clip((mag - MASK_LO) * 256 // (MASK_HI - MASK_LO), 0, 256)
            spr = self._blimp[:, x0 - x:x1 - x]
            a = (spr[..., 3] * free >> 8)[..., None]
            out = (spr[..., :3] * a + here.astype(np.int32) * (255 - a)) // 255
            self._under = (key, Image.fromarray(out.astype(np.uint8)))
        frame.paste(self._under[1], (x0, y))

    def _flashes(self, frame, now, busy):
        if now >= self.flash_at:
            self.flash = (self.rng.choice(_clips()["fans"]), now + 0.12)
            self.flash_at = now + self.rng.uniform(*(FLASH_EVERY_BUSY if busy else FLASH_EVERY))
        if self.flash is None:
            return
        (x, y), until = self.flash
        if self._star is None:
            yy, xx = np.mgrid[-6:7, -6:7].astype(np.float32)
            r = np.hypot(xx, yy)
            v = np.exp(-(r / 1.3) ** 2) + 0.35 * np.exp(-(r / 3.2) ** 2) + 0.6 * np.exp(-np.minimum(abs(xx), abs(yy)) * 2.2) * np.clip(1 - r / 6, 0, 1)
            star = np.full((13, 13, 4), 255, np.uint8)
            star[..., 3] = np.clip(v, 0, 1) * 245
            self._star = Image.fromarray(star, "RGBA")
        frame.paste(self._star, (x - 6, y - 6), self._star)
        if now >= until:
            self.flash = None


class Decor:
    """The moments, drawn over the finished face - but they're the clip frames
    with the face laid back on top, so the cars pass behind the clock."""

    def __init__(self):
        self.gust = Gust([("check", None), ("check", None), ("confetti", (250, 250, 246)), ("confetti", (24, 24, 26))])      # blows across the screen - and the one thing over album art
        self.show = Show()
        self.quiet = Quiet()

    def busy(self):
        return self.show.active()

    def hold_face(self):
        """While a moment plays, the main loop keeps the face it already built
        (no re-render for the ON AIR bulb's breathing) - a full face render
        mid-clip is what makes the cars hitch."""
        return self.show.active()

    def showcase(self, now):
        """Previewing with the knob: every moment back to back."""
        sh = self.show
        sh.showcase_until = now + 2.0
        if sh.t0 is None and sh.next_at > now + SHOWCASE_GAP[1]:
            sh.next_at = now + random.uniform(*SHOWCASE_GAP)

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        self.show.draw(frame, bool(night_mode), now)
        self.quiet.draw(frame, bool(night_mode), now, self.show.active())
        self.gust.maybe_start(now)
        self.gust.draw(frame, night_mode, now)


def draw_pointer(poly, seg, circle):
    """A checkered flag on a pole, the flag at the far end. Shapes in pointer
    space: tip at (0, 0), pointing along +x (see radio.face.draw_pointer_marker)."""
    OUT = (22, 22, 26)
    WHITE = (246, 246, 242)
    BLACK = (24, 24, 28)
    seg([(-0.5, 0), (-31, 0)], OUT, 2.2)                      # the pole
    seg([(-0.5, 0), (-31, 0)], (200, 204, 212), 1.0)
    x0, x1, y0, y1 = -31.0, -17.0, -0.8, 9.6                  # the flag, 4 x 3 squares
    seg([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], OUT, 1.5)
    cw, ch = (x1 - x0) / 4, (y1 - y0) / 3
    for r in range(3):
        for c in range(4):
            poly([(x0 + c * cw, y0 + r * ch), (x0 + (c + 1) * cw, y0 + r * ch),
                  (x0 + (c + 1) * cw, y0 + (r + 1) * ch), (x0 + c * cw, y0 + (r + 1) * ch)],
                 BLACK if (r + c) % 2 == 0 else WHITE)
    circle(0.2, 0, 1.6, (210, 36, 40))                        # a red tip on the scale
