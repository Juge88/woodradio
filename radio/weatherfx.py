"""Live weather on the screen - on every face (plain, holiday, race, game
night) and over album art too.

What it shows comes from the real weather (radio/weather.py), with how hard
it's coming down taken from OpenWeather's condition code:

  rain / drizzle   real drops on the glass (radio/wet.py) that bead up, join
                   and run down it, with the rain coming down fast behind them;
                   the wind leans it over. The glass dries off slowly after
  thunderstorm     heavy rain, and every so often a lightning bolt forks down
                   the sky with a short flicker of light around it (never a
                   full-screen flash - those paint down this screen as bands)
                   On the plain dial the lamps sag with it and the needle jumps (radio/lamps.py)
  snow             flakes near and far, out of focus up close, drifting down;
                   it piles up on the clock and along the bottom of the glass
                   (radio/snowlay.py) for as long as it really snows, and on
                   the Valentine's, Thanksgiving and New Year's scenes too
                   (radio/snowpack.py)
  freezing         frost creeps in from the corners of the glass (radio/ice.py), melting back as it
                   warms up. Snow on the clock drips as it thaws, runs down the glass and slips off
                   the numbers, and if that freezes again it hangs off them as icicles
  wind             on a windy day (15+ mph, or gusts 25+) the theme's gust
                   comes round more often and blows faster; the plain face
                   gets its own gust of leaves

The phone app can turn it off (Settings - Weather on the screen) or preview
any kind for a minute and a half (weather_preview), since you can't wait
around for a thunderstorm to see what it looks like.

It all moves at 10 frames a second - as often as this screen can be redrawn
from top to bottom. Real rain is too quick for that to follow a drop, so like
a film of it every frame has its own long, thin streaks. Only lightning asks
for full speed, briefly.
"""

import math
import random
import time

import datetime
import functools

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from radio import ice, settings, snowlay, snowpack, wet
from radio.display import even_red, HEIGHT, WIDTH

WINDY_MPH, GUSTY_MPH = 15, 25
LIGHTNING_EVERY = (14, 40)      # seconds between bolts in a thunderstorm
PREVIEW_SECONDS = 90
SMALL_PRINT = ((178, 184, 300, 214), (0, 216, 480, 250), (398, 20, 456, 42))     # the plain face's date, scale and ON AIR
RAIN_FPS = 10.0                 # the face's speed while it rains - the same as the now-playing screen (main.PLAYING_FPS)
KINDS = ("rain", "drizzle", "storm", "snow", "wind", "frost", "thaw", "icicles", "bulb")
STILL = ("frost", "thaw", "icicles", "bulb")       # (the previews of these have nothing falling)

_rng = random.Random()


def current(condition, extra, now=None):
    """(kind, intensity 0..1, windy) for what's outside - or what the app is
    previewing. kind is None for nothing to show."""
    now = now or time.time()
    s = settings.view("settings") or {}
    pv = s.get("weather_preview") or {}
    if pv.get("kind") in KINDS and now < float(pv.get("until") or 0):
        k = pv["kind"]
        if k == "wind":
            return None, 0.0, True
        if k in STILL:
            return None, 0.0, False
        return k, (0.4 if k == "drizzle" else 0.8), False
    if s.get("weather_fx", "auto") == "off":
        return None, 0.0, False
    extra = extra or {}
    code = extra.get("id") or 0
    wind = max(float(extra.get("wind") or 0), 0.0)
    windy = wind >= WINDY_MPH or float(extra.get("gust") or 0) >= GUSTY_MPH
    cond = (condition or "").lower()
    if 200 <= code < 300 or "thunder" in cond:
        return "storm", 1.0 if code in (202, 212, 221, 232) else 0.8, windy
    if 300 <= code < 400 or "drizzle" in cond:
        return "drizzle", 0.45 if code in (302, 312, 314) else 0.3, windy
    if 500 <= code < 600 or "rain" in cond:
        level = {500: 0.4, 501: 0.65, 502: 0.9, 503: 1.0, 504: 1.0, 511: 0.6,
                 520: 0.45, 521: 0.65, 522: 0.9, 531: 0.65}.get(code, 0.6)
        return "rain", level, windy
    if 600 <= code < 700 or "snow" in cond:
        return "snow", {600: 0.4, 601: 0.7, 602: 1.0, 620: 0.4, 621: 0.7, 622: 1.0}.get(code, 0.6), windy
    if 700 <= code < 800 or cond in ("mist", "fog", "haze", "smoke"):
        if code == 781:                                   # a tornado: that's a storm
            return "storm", 1.0, True
        if code == 771:                                   # squalls: wind
            return None, 0.0, True
        return None, 0.0, windy                           # fog and haze: nothing drawn (dropped 2026-12-27)
    return None, 0.0, windy


_cache = {}


def _faded(img, k):
    key = ("fade", id(img), round(k, 2))
    if key not in _cache:
        out = img.copy()
        out.putalpha(img.getchannel("A").point(lambda v: int(v * k)))
        _cache[key] = out
    return _cache[key]


# ---------------------------------------------------------------------------
# Lightning: a forked bolt down the sky, flickering a few times
# ---------------------------------------------------------------------------
BOLT_TONES = {   # (halo, core) - a deeper violet bolt by day so it shows on a light sky
    "day": ((104, 112, 226), (70, 76, 190)),
    "night": ((120, 160, 255), (214, 238, 255)),
    "art": ((150, 170, 255), (240, 246, 255)),
}


def _jagged(rng, a, b, rough):
    """From a to b the way lightning goes: halve it, knock the middle sideways, and again."""
    pts = [a, b]
    while rough > 0.7:
        out = [pts[0]]
        for p, q in zip(pts, pts[1:]):
            m = rng.gauss(0, rough)
            out += [((p[0] + q[0]) / 2 + m, (p[1] + q[1]) / 2 + rng.gauss(0, rough * 0.3)), q]
        pts, rough = out, rough * 0.52
    return pts


def _bolt(seed, tone="night"):
    key = ("bolt", seed, tone)
    if key in _cache:
        return _cache[key]
    for old in [k for k in _cache if k[0] == "bolt"][:-3]:
        _cache.pop(old)
    rng = random.Random(seed)
    W, H, S = 180, 190, 3
    main = _jagged(rng, (W / 2 + rng.uniform(-14, 14), -4), (W / 2 + rng.uniform(-34, 34), H - 28), 15)
    lines = [(main, 2.0, 255)]
    for _ in range(rng.randint(3, 5)):                     # forks, each thinner than what it left
        i = rng.randrange(len(main) // 8, len(main) * 3 // 4)
        x, y = main[i]
        side, far = rng.choice((-1, 1)), rng.uniform(26, 62)
        fork = _jagged(rng, (x, y), (x + side * far * rng.uniform(0.5, 1.0), y + far), 6)
        lines.append((fork, 1.0, 190))
        if rng.random() < 0.6:
            x, y = fork[len(fork) // 2]
            lines.append((_jagged(rng, (x, y), (x + side * rng.uniform(4, 20), y + rng.uniform(12, 26)), 3), 0.7, 130))
    core = Image.new("L", (W * S, H * S), 0)
    d = ImageDraw.Draw(core)
    for pts, wide, level in lines:
        n = len(pts)
        for i in range(n - 1):                             # thinning out towards its end
            k = 1.0 - 0.6 * i / n
            d.line([(pts[i][0] * S, pts[i][1] * S), (pts[i + 1][0] * S, pts[i + 1][1] * S)], fill=int(level * (0.45 + 0.55 * k)), width=max(1, int(round(wide * S * k))))
    core = core.reduce(S)
    c = np.asarray(core, np.float32)
    glow = sum(np.asarray(core.filter(ImageFilter.GaussianBlur(far)), np.float32) * k for far, k in ((2.0, 0.8), (7.0, 1.3), (18.0, 1.5)))
    glow = np.clip(glow, 0, 200) * np.clip((np.minimum(np.arange(W), W - 1 - np.arange(W)) / 26.0), 0, 1)[None, :] * np.clip((H - 1 - np.arange(H)) / 26.0, 0, 1)[:, None]
    halo_c, core_c = (np.array(v, np.float32) for v in BOLT_TONES[tone])
    a = c + glow * (1 - c / 255)
    k = (c / np.maximum(a, 1))[..., None]
    out = _cache[key] = Image.fromarray(np.dstack([core_c * k + halo_c * (1 - k), a]).astype(np.uint8), "RGBA")
    return out


# ---------------------------------------------------------------------------
# Lots of little soft things at once: each is a table of (how far across, how
# far down, how much of what's there is left, how much is added), and they all
# go down on the picture in one step (as in radio/wet.py)
# ---------------------------------------------------------------------------
def _lay(pic, things):
    """things: [(x, y, table)] in whole pixels, drawn as one."""
    if not things:
        return
    xs = np.concatenate([t[0] + x for x, _, t in things])
    ys = np.concatenate([t[1] + y for _, y, t in things])
    left = np.concatenate([t[2] for _, _, t in things])
    add = np.concatenate([t[3] for _, _, t in things])
    on = (xs >= 0) & (xs < WIDTH) & (ys >= 0) & (ys < HEIGHT)
    at = ys[on] * WIDTH + xs[on]
    flat = pic.reshape(-1, 3)
    new = (flat[at] * left[on][:, None] >> 7) + add[on]
    flat[at] = np.minimum(new, 255)


def _table(cover, colour, left, up):
    """From how solid each pixel of it is (0 to 1), and its colour."""
    ys, xs = np.nonzero(cover > 0.012)
    c = cover[ys, xs]
    colour = np.broadcast_to(np.asarray(colour, np.float32), cover.shape + (3,))[ys, xs]
    return ((xs + left).astype(np.int32), (ys + up).astype(np.int32), ((1 - c) * 128).astype(np.uint16), (colour * c[:, None]).astype(np.uint16))


# ---------------------------------------------------------------------------
# Rain: long, thin and quick, brighter towards the front of each streak
# ---------------------------------------------------------------------------
RAIN_TONES = {"day": ((104, 128, 150), 0.34), "night": ((150, 176, 196), 0.24), "art": ((214, 226, 238), 0.30)}


@functools.lru_cache(maxsize=160)
def _streak(long, lean, near, tone):
    """lean: hundredths of a pixel across for each one down."""
    colour, solid = RAIN_TONES[tone]
    wide = (1.15 if near else 0.62)
    far = int(math.ceil(abs(lean) / 100.0 * long)) + 3
    y = np.arange(long, dtype=np.float32)
    along = np.clip(np.sin(np.clip(y / (long - 1), 0, 1) ** 1.5 * math.pi), 0, 1) ** 0.8
    off = np.arange(-2, far, dtype=np.float32)[None, :] - (y * lean / 100.0)[:, None]
    cover = np.clip(wide - np.abs(off) + 0.35, 0, 1) * min(1.0, wide) * along[:, None] * solid * (1.0 if near else 0.62)
    return _table(cover, colour, -2, 0)


@functools.lru_cache(maxsize=12)
def _splash(step, tone):
    """Where a drop hits: a little crown that opens and falls back."""
    colour, solid = RAIN_TONES[tone]
    k, w, h = 4, 15, 9
    im = Image.new("L", (w * k, h * k), 0)
    d = ImageDraw.Draw(im)
    r = 2.0 + 1.9 * step
    d.arc([(7.5 - r) * k, (7.2 - r * 0.3) * k, (7.5 + r) * k, (7.2 + r * 0.3) * k], 0, 360, fill=150 - 40 * step, width=3)
    for side, up in ((-0.8, 2.6), (0.1, 4.0), (0.9, 2.2)):
        x, y = 7.5 + side * r, 7.0 - up * (0.75 + 0.45 * step - 0.28 * step * step)
        d.ellipse([(x - 0.55) * k, (y - 0.55) * k, (x + 0.55) * k, (y + 0.55) * k], fill=230 - 60 * step)
    return _table(np.asarray(im.reduce(k), np.float32) / 255 * min(1, solid * 2.6), colour, -7, -7)


# ---------------------------------------------------------------------------
# Snow: far ones small and slow, near ones big, soft and quick. Placed to a
# quarter of a pixel, so even the slow ones drift instead of stepping.
# ---------------------------------------------------------------------------
SNOW_MAX_FLAKES = 150
# the flake's colour, how solid, and how dark the shadow it throws on the face
FLAKE_TONES = {"day": ((200, 255, 255), 0.95, 0.20), "night": ((168, 206, 226), 0.85, 0.0), "art": ((226, 240, 250), 0.88, 0.16)}
FLAKE_TURNS = 12


@functools.lru_cache(maxsize=2200)
def _flake(kind, size, turn, qx, qy, tone):
    """size in quarter pixels; qx, qy: which quarter of the pixel it's in."""
    colour, solid, dark = FLAKE_TONES[tone]
    r, k = size / 4.0, 4
    W = int(math.ceil(r * 1.9 + 3)) + (5 if dark else 0)
    im = Image.new("L", ((2 * W + 1) * k, (2 * W + 1) * k), 0)
    d = ImageDraw.Draw(im)
    cx, cy = (W + qx / 4.0) * k + k / 2.0, (W + qy / 4.0) * k + k / 2.0
    if kind == "crystal":                                  # close enough to see its arms, tumbling as it falls
        squash = 0.72 + 0.28 * abs(math.cos(turn * math.pi / FLAKE_TURNS * 2))
        at = lambda a, f: (cx + math.cos(a) * r * k * f, cy + math.sin(a) * r * k * f * squash)
        for i in range(6):
            a = math.pi / 3 * i + turn * math.pi / 3 / FLAKE_TURNS
            d.line([(cx, cy), at(a, 1.0)], fill=255, width=3)
            for f, ln in ((0.42, 0.30), (0.70, 0.24)):
                x, y = at(a, f)
                for side in (-1, 1):
                    b = a + side * math.pi / 3
                    d.line([(x, y), (x + math.cos(b) * r * k * ln, y + math.sin(b) * r * k * ln * squash)], fill=230, width=2)
        soft = 0.28
    else:                                                  # a clump of snow, not quite round
        for i in range(3 if r > 1.2 else 1):
            a = turn * 1.3 + i * 2.1
            q = r * k * (1.0 if r <= 1.2 else 0.74)
            x, y = (cx + math.cos(a) * r * k * 0.34, cy + math.sin(a) * r * k * 0.34) if r > 1.2 else (cx, cy)
            d.ellipse([x - q, y - q, x + q, y + q], fill=255)
        soft = {"far": 0.35, "mid": 0.45, "near": 1.25}[kind]
    c = np.asarray(im.filter(ImageFilter.GaussianBlur(soft * k)).reduce(k), np.float32) / 255
    c = c * solid * {"far": 0.70, "mid": 0.95, "near": 0.72, "crystal": 0.95}[kind]
    if not dark:
        return _table(c, colour, -W, -W)
    away = {"far": 1, "mid": 2, "near": 4, "crystal": 3}[kind]      # the nearer to us, the further off its shadow falls
    s = np.asarray(Image.fromarray((c * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.5 + away * 0.4)), np.float32) / 255 * dark * 1.5
    s = np.pad(s, ((away, 0), (away, 0)))[:-away, :-away]
    whole = c + s * (1 - c)
    k = (c / np.maximum(whole, 1e-3))[..., None]
    return _table(whole, np.array(colour, np.float32) * k + np.array((44, 40, 40), np.float32) * (1 - k), -W, -W)


class WeatherFX:
    def __init__(self):
        self._flakes = None
        self.bolt_at = time.time() + _rng.uniform(*LIGHTNING_EVERY)
        self.bolt = None              # (t0, x, seed)
        self.kind = None
        self.level = 0.0
        self.windy = False
        self.wind_gust = None         # the plain face's own gust of leaves on a windy day
        self._preview_seen = None
        self.glass = wet.Glass()
        self.lying = snowlay.Lying()
        self.splashes = []            # [(x, y, when)]
        self.previewing = 0.0         # when the app's preview was started, or 0
        self.deep = 0.0               # how deep the snow on the clock is, 0 to 1
        self.frost = self.icy = self.thaw = 0.0     # frost, icicles, and how fast it's all melting
        self.bulb_at = None           # when to show the app's preview of the tired bulb next
        self.ice_on_glass, self.icicles = ice.Frost(), ice.Icicles()
        self._melted_at = None
        self._evened = (None, None)   # a face, and the same with its red evened out
        self._ledges_for = None
        self.snowing_since = None

    def update(self, condition, extra, now):
        """Read the weather (or the app's preview). Returns True the moment a
        new preview starts, so the caller can blow the theme's gust right away
        rather than leave you waiting for it."""
        self.kind, self.level, self.windy = current(condition, extra, now)
        pv = (settings.view("settings") or {}).get("weather_preview") or {}
        previewing = bool(pv.get("kind")) and now < float(pv.get("until") or 0)
        temp = (extra or {}).get("temp")
        try:                                     # snow piling up on the holiday scenes (radio/snowpack.py)
            if not previewing:
                snowpack.update(self.kind, self.level, temp, now)
                ice.update(temp, snowpack.depth(), now)
            elif self.kind == "snow":
                snowpack.update("snow", 1.0, None, now, preview=True)
        except Exception:
            pass
        started = bool(pv.get("kind")) and pv.get("until") != self._preview_seen
        self._preview_seen = pv.get("until")
        if not previewing:
            self.previewing = 0.0
        elif started or not self.previewing:
            self.previewing = now
        # (a preview hasn't got two hours: its snow piles up in half a minute)
        self.deep = min(1.0, (now - self.previewing) / 30.0) if previewing and self.kind == "snow" else snowpack.depth()
        self.frost, self.icy = ice.now_on_glass()
        self.thaw = 0.0 if self.kind == "snow" else ice.thawing(temp)
        if previewing:
            self._show(pv["kind"], now - self.previewing)
        elif (settings.view("settings") or {}).get("weather_fx", "auto") == "off":
            self.frost = self.icy = 0.0
        if not previewing or pv["kind"] != "bulb":
            self.bulb_at = None
        elif started or self.bulb_at is None:
            self.bulb_at = now + 1.5
        if started and now < float(pv.get("until") or 0):
            # show it straight away: the first bolt in a couple of seconds, the wind now
            self.bolt, self.bolt_at = None, now + 1.5
            if self.wind_gust is not None:
                self.wind_gust.next_at = now
            return True
        return False

    def bulb_now(self, now):
        """The app's previewing the tired bulb, and it's time it played up."""
        if self.bulb_at is None or now < self.bulb_at:
            return False
        self.bulb_at = now + 14.0
        return True

    def _show(self, kind, e):
        """A preview's own cold spell or thaw, e seconds in: a morning's worth in a minute and a half."""
        def ease(a, b):
            x = min(1.0, max(0.0, (e - a) / float(b - a)))
            return x * x * (3 - 2 * x)
        self.frost = self.icy = self.thaw = 0.0
        if kind == "frost":
            self.frost, self.thaw = min(1.0, max(0.0, e - 1) / 38.0) * (1 - ease(56, 88)), float(e > 56)
        elif kind == "thaw":
            self.deep, self.thaw = 0.9 * (1 - ease(10, 86)), float(e > 3)
        elif kind == "icicles":
            self.icy, self.thaw = ease(1, 30) * (1 - ease(58, 88)), float(e > 56)
            self.deep = 0.5 * (1 - ease(56, 84))

    def wind_factor(self):
        """How much harder the gusts blow (and how much more often) today."""
        return 1.5 if self.windy else 1.0

    def fps(self):
        """The frame rate the weather wants: rain and snow fall smoothly at RAIN_FPS."""
        return RAIN_FPS if self.kind in ("rain", "drizzle", "storm", "snow") or self.glass.moving() else 0.0

    def busy(self, now):
        """Lightning wants full speed for its second; so does a windy-day gust,
        and snow sliding off a number."""
        return self.lying.busy(now) or self.icicles.busy(now) or (self.bolt is not None and now - self.bolt[0] < 1.0) or \
            (self.wind_gust is not None and self.wind_gust.active())

    def _leaves(self):
        """Seasonal leaves for the plain face's windy-day gust."""
        from themes.gust import Gust
        m = time.localtime().tm_mon
        if m in (9, 10, 11):
            cols = [("maple", (200, 92, 36)), ("maple", (226, 150, 44)), ("oak", (150, 92, 44)), ("oak", (178, 56, 36))]
        elif m in (12, 1, 2):
            cols = [("oak", (140, 104, 70)), ("oak", (112, 84, 60)), ("maple", (150, 110, 70))]
        else:
            cols = [("maple", (96, 150, 70)), ("oak", (120, 168, 84)), ("maple", (70, 128, 60)), ("petal", (250, 230, 236))]
        return Gust(cols, every=(25, 60), count=22)

    def draw(self, frame, night_mode, now, on_art=False, plain=False, look=None):
        """look: which holiday's face it's going on, if any."""
        kind = self.kind
        wind = self.windy and plain
        falls = kind in ("rain", "drizzle", "storm")
        lies = self.deep > 0.01 and not on_art
        frosty = self.frost > 0.01 and not on_art
        icy = self.icy > 0.02 and plain
        if not lies:
            self.lying.draw(None, 0, False, plain, "", "", now)
        if not icy:
            self.icicles.clear()
        if kind is None and not wind and not lies and not frosty and not icy and not self.glass.wet():
            self.glass.last = now
            return frame
        # what only changes now and then is kept as it was for as long as the face underneath is the same one
        clock = datetime.datetime.now()
        hour, minute = clock.strftime("%I").lstrip("0") or "12", clock.strftime("%M")
        if self._evened[0] is not frame:
            self._evened = frame, even_red(frame.convert("RGB") if frame.mode != "RGB" else frame)
        frame = self._evened[1]
        if frosty:
            frame = self.ice_on_glass.draw(frame, self.frost, bool(night_mode), look)
        if icy:
            frame = self.icicles.on(frame, self.icy, bool(night_mode), hour, minute, now, quick=bool(self.previewing))
        if kind is None and not wind and not lies and not self.glass.wet() and self.thaw <= 0:
            self.glass.last = now
            return frame
        frame = frame.copy()
        if wind:
            if self.wind_gust is None:
                self.wind_gust = self._leaves()
                self.wind_gust.next_at = now + 1
            self.wind_gust.maybe_start(now)
            self.wind_gust.draw(frame, night_mode and not on_art, now)
        tone = "art" if on_art else ("night" if night_mode else "day")
        if lies:
            self.lying.draw(frame, self.deep, bool(night_mode), plain, hour, minute, now, quick=bool(self.previewing),
                            date=(clock.strftime("%a").upper(), clock.strftime("%b %d").upper()), thaw=self.thaw)
        if kind == "storm":
            self._lightning(frame, now, tone)
        melts = self.thaw > 0 and not on_art and (lies or icy or frosty)
        if melts:
            self._melt(now, plain, hour, minute, lies, icy, frosty)
        self._melted_at = now if melts else None
        if falls or kind == "snow" or self.glass.wet():
            pic = np.array(frame)
            if falls:
                self._rain(pic, tone, now, self.level if kind != "storm" else 1.0, kind == "drizzle", plain)
            if kind != "snow":
                self.snowing_since = None
            else:
                self.snowing_since = self.snowing_since or now
                self._snow(pic, tone, now, self.level)
            self._wet(pic, tone, now, (self.level if kind != "storm" else 1.0) if falls else 0.0, kind == "drizzle", plain, on_art, hour, minute)
            frame = Image.fromarray(pic)
        return frame

    def _melt(self, now, plain, hour, minute, lies, icy, frosty):
        """The thaw: water off the snow, the icicles and the edge of the frost, which then runs down the glass."""
        dt = min(0.5, now - self._melted_at) if self._melted_at else 0.0
        fast = dt * self.thaw * (2.0 if self.previewing else 1.0)
        g = self.glass
        if lies and plain:
            low, wet_now = snowlay.undersides(hour, minute), min(1.0, 0.25 + self.deep)
            g.melt([(x, y, 1.9, 3.2) for x, y in low], 2.3 * fast * wet_now)
            g.melt([(x + _rng.uniform(-20, 18), y - _rng.uniform(4, 84), 0.7, 1.9) for x, y in low], 1.5 * fast * wet_now)
        elif lies:
            g.melt([(_rng.uniform(20, WIDTH - 20), _rng.uniform(70, 170), 0.9, 2.2)], 0.9 * fast * min(1.0, 0.25 + self.deep))
        if icy and self.icicles.tips:
            g.melt([(x, y, 1.6, 2.6) for x, y in self.icicles.tips], 1.6 * fast)
        if frosty:
            g.melt([(x, y, 1.0, 2.7) for x, y in ice.frost_edge(self.frost, _rng, 2)], 3.2 * fast)

    def _wet(self, pic, tone, now, level, fine, plain, on_art, hour, minute):
        """What's on the glass. Less of it over a scene or a song's artwork, which there's more to see of."""
        g = self.glass
        g.clear = () if on_art else SMALL_PRINT
        if plain and self._ledges_for != (hour, minute):
            self._ledges_for, g.ledges = (hour, minute), snowlay.undersides(hour, minute)
        elif not plain:
            self._ledges_for, g.ledges = None, ()
        if self.previewing and now - self.previewing < 5:
            g.owed += 1.2                                    # (no waiting for a preview to get wet)
        g.step(now, level, fine, 1.0 if plain else 0.5)
        g.lay(pic, tone == "night" or on_art)

    def _snow(self, pic, tone, now, level):
        if self._flakes is None:
            rng = random.Random(29)
            out = []
            for i in range(SNOW_MAX_FLAKES):
                depth = rng.random()
                if i % 23 == 7:          # a few right up close, sharp: a crystal
                    f = ("crystal", rng.choice((18, 21, 24)), rng.uniform(40, 54))
                elif depth < 0.10:       # nearly against the glass: big and out of focus
                    f = ("near", rng.choice((12, 14, 17)), rng.uniform(66, 92))
                elif depth < 0.45:
                    f = ("mid", rng.choice((5, 6, 7, 8)), rng.uniform(34, 50))
                else:
                    f = ("far", rng.choice((2, 3, 4)), rng.uniform(17, 28))
                out.append(f + (rng.uniform(0, WIDTH), rng.uniform(0, 1), rng.uniform(3, 11), rng.uniform(0.12, 0.34), rng.uniform(0, 6.3), rng.uniform(-1.1, 1.1)))
            self._flakes = out
        n = int((55 + 95 * level) * min(1.0, 0.08 + (now - self.snowing_since) / 9.0))      # (it starts with a few)
        drift = 0.55 if self.windy else 0.10
        span = HEIGHT + 40
        things = []
        for kind, size, v, x0, ph, sway, freq, sph, spin in self._flakes[:n]:
            y = (ph * span + now * v) % span - 20
            wind = drift * v * now + 7 * math.sin(now * 0.21 + y * 0.012)            # the air moves about, and they all go with it
            x = (x0 + wind + sway * math.sin(now * freq * 2 * math.pi + sph) + sway * 0.4 * math.sin(now * freq * 5.1 + sph * 2)) % (WIDTH + 40) - 20
            turn = int(now * spin * 3 + sph * 3) % FLAKE_TURNS if kind == "crystal" else int(sph * 2) % {"far": 1, "mid": 2, "near": 3}[kind]
            fine = 4 if kind in ("far", "mid") else 2                                 # (a big soft one doesn't need setting so finely)
            things.append((int(x // 1), int(y // 1), _flake(kind, size, turn, int(x % 1 * fine) * 4 // fine, int(y % 1 * fine) * 4 // fine, tone)))
        order = {"far": 0, "mid": 1, "crystal": 2, "near": 3}
        for k in range(4):                                                            # (each lot in one go, the far ones first)
            _lay(pic, [t for t, f in zip(things, self._flakes) if order[f[0]] == k])

    def _rain(self, pic, tone, now, level, fine, plain):
        rng = _rng
        lean = 34 if self.windy else 9                       # it leans over in the wind
        things = []
        for _ in range(int(10 if fine else 16 + 44 * level)):
            near = not fine and rng.random() < 0.34
            long = rng.randrange(10, 20, 2) if fine else rng.randrange(52, 96, 6) if near else rng.randrange(26, 52, 4)
            things.append((int(rng.uniform(-60 if lean > 20 else -14, WIDTH)), int(rng.uniform(-long, HEIGHT)), _streak(long, lean + rng.choice((-2, 0, 0, 2)), near, tone)))
        if not plain and tone != "art":                      # on a scene there's a ground for it to hit
            self.splashes = [q for q in self.splashes if now - q[2] < 0.3]
            for _ in range(int(1 + 5 * level)):
                self.splashes.append((rng.randrange(6, WIDTH - 6), int(HEIGHT - 4 - 62 * rng.random() ** 1.6), now))
            things += [(x, y, _splash(min(2, int((now - t) * 10)), tone)) for x, y, t in self.splashes]
        _lay(pic, things)

    def _lightning(self, frame, now, tone):
        if self.bolt is None and now >= self.bolt_at:
            self.bolt = (now, _rng.choice((40, 80, 350, 390, 430)), _rng.randrange(1000))
        if self.bolt is None:
            return
        t0, x, seed = self.bolt
        e = now - t0
        if e > 0.9:
            self.bolt = None
            self.bolt_at = now + _rng.uniform(*LIGHTNING_EVERY)
            return
        # three quick flickers: on, off, on, on-dimmer, gone
        if (e < 0.08) or (0.16 < e < 0.26) or (0.34 < e < 0.5):
            spr = _bolt(seed, tone)
            if 0.34 < e:
                spr = _faded(spr, 0.6)
            frame.paste(spr, (x - spr.width // 2, -4), spr)
