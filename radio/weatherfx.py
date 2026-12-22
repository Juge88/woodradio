"""Live weather on the screen - on every face (plain, holiday, race, game
night) and over album art too.

What it shows comes from the real weather (radio/weather.py), with how hard
it's coming down taken from OpenWeather's condition code:

  rain / drizzle   slanting streaks - a few fine ones for drizzle, lots for
                   a downpour; the wind leans them over
  thunderstorm     heavy rain, and every so often a lightning bolt forks down
                   the sky with a short flicker of light around it (never a
                   full-screen flash - those paint down this screen as bands)
  fog / mist       soft banks of fog drifting slowly across the low part of
                   the face (higher and thicker in real fog)
  snow             flakes drifting down and swaying - crystals up close, soft
                   puffs and specks further off (more of them when it's
                   heavy) - and on Valentine's, Thanksgiving and New Year's
                   it piles up on the scene (radio/snowpack.py)
  wind             on a windy day (15+ mph, or gusts 25+) the theme's gust
                   comes round more often and blows faster; the plain face
                   gets its own gust of leaves

The phone app can turn it off (Settings - Weather on the screen) or preview
any kind for a minute and a half (weather_preview), since you can't wait
around for a thunderstorm to see what it looks like.

Rain falls continuously (each drop carries on from where it was) at 10 frames
a second - the now-playing screen's speed, which the radio already handles
easily - with streaks just long enough to join up from frame to frame. Fog
only needs a few steps a second. Only lightning asks for full speed, briefly.
"""

import math
import random
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from radio import settings, snowpack
from radio.display import HEIGHT, WIDTH

STEPS_PER_SECOND = 5            # how often fog moves on - the face's resting speed (main.IDLE_FPS)
WINDY_MPH, GUSTY_MPH = 15, 25
LIGHTNING_EVERY = (14, 40)      # seconds between bolts in a thunderstorm
PREVIEW_SECONDS = 90
RAIN_FPS = 10.0                 # the face's speed while it rains - the same as the now-playing screen (main.PLAYING_FPS)
RAIN_MAX_DROPS = 130
KINDS = ("rain", "drizzle", "storm", "fog", "snow", "wind")

_rng = random.Random()


def current(condition, extra, now=None):
    """(kind, intensity 0..1, windy) for what's outside - or what the app is
    previewing. kind is None for nothing to show."""
    now = now or time.time()
    s = settings.load("settings") or {}
    pv = s.get("weather_preview") or {}
    if pv.get("kind") in KINDS and now < float(pv.get("until") or 0):
        k = pv["kind"]
        if k == "wind":
            return None, 0.0, True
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
        return "fog", {701: 0.45, 711: 0.5, 721: 0.35, 741: 0.85}.get(code, 0.4), windy
    return None, 0.0, windy


# ---------------------------------------------------------------------------
# Fog: a few big soft banks, drawn once, drifting slowly
# ---------------------------------------------------------------------------
_fog_cache = {}


def _fog_bank(i, tone):
    key = (i, tone)
    if key not in _fog_cache:
        rng = random.Random(i * 13 + 5)
        W, H = 380, 110
        m = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(m)
        for _ in range(9):                                   # puffs kept well inside, so the blur never hits an edge
            rx, ry = rng.uniform(36, 70), rng.uniform(12, 20)
            cx, cy = rng.uniform(50 + rx, W - 50 - rx), rng.uniform(34 + ry, H - 34 - ry)
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=235)
        m = m.filter(ImageFilter.GaussianBlur(15))
        # and fade the very edges to nothing anyway - no hard box ever shows
        xs, ys = np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)
        fx = np.clip(np.minimum(xs, W - 1 - xs) / 60.0, 0, 1)
        fy = np.clip(np.minimum(ys, H - 1 - ys) / 28.0, 0, 1)
        m = Image.fromarray((np.asarray(m, dtype=np.float32) * fy[:, None] * fx[None, :]).astype(np.uint8))
        col = {"day": (226, 230, 234), "night": (120, 124, 140), "art": (226, 230, 236)}[tone]
        lay = Image.new("RGBA", (W, H), col + (0,))
        lay.putalpha(m)
        _fog_cache[key] = lay
    return _fog_cache[key]


def _faded(img, k):
    key = ("fade", id(img), round(k, 2))
    if key not in _fog_cache:
        out = img.copy()
        out.putalpha(img.getchannel("A").point(lambda v: int(v * k)))
        _fog_cache[key] = out
    return _fog_cache[key]


# ---------------------------------------------------------------------------
# Lightning: a forked bolt down the sky, flickering a few times
# ---------------------------------------------------------------------------
BOLT_TONES = {   # (halo, core, fork) - a deeper violet bolt by day so it shows on a light sky
    "day": ((120, 120, 220), (86, 92, 196, 255), (110, 116, 210, 230)),
    "night": ((200, 210, 255), (235, 240, 255, 255), (215, 225, 255, 230)),
    "art": ((200, 210, 255), (240, 244, 255, 255), (220, 228, 255, 230)),
}


def _bolt(seed, tone="night"):
    key = ("bolt", seed, tone)
    if key in _fog_cache:
        return _fog_cache[key]
    rng = random.Random(seed)
    W, H = 120, 170
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow = Image.new("L", (W, H), 0)
    gd = ImageDraw.Draw(glow)
    pts = [(W / 2 + rng.uniform(-10, 10), 0)]
    while pts[-1][1] < H - 30:
        x, y = pts[-1]
        pts.append((x + rng.uniform(-14, 14), y + rng.uniform(10, 22)))
    fork = [pts[len(pts) // 2]]
    for _ in range(4):
        x, y = fork[-1]
        fork.append((x + rng.uniform(4, 16) * rng.choice((-1, 1)), y + rng.uniform(8, 16)))
    gd.line(pts, fill=150, width=12)
    gd.line(fork, fill=100, width=8)
    glow = glow.filter(ImageFilter.GaussianBlur(9))
    halo_c, core_c, fork_c = BOLT_TONES[tone]
    halo = Image.new("RGBA", (W, H), halo_c + (0,))
    halo.putalpha(glow)
    lay.alpha_composite(halo)
    d = ImageDraw.Draw(lay)
    d.line(pts, fill=core_c, width=2)
    d.line(fork, fill=fork_c, width=1)
    _fog_cache[key] = lay
    return lay



# ---------------------------------------------------------------------------
# Snow: real flakes - six-armed crystals up close, soft puffs behind them and
# tiny specks far off - drifting down and swaying, each one carrying on from
# where it was (at the same 10 frames a second as rain)
# ---------------------------------------------------------------------------
SNOW_MAX_FLAKES = 110
FLAKE_TONES = {     # (fill, rim) - a blue-grey rim by day so white flakes show on the cream face
    "day": ((255, 255, 255), (120, 140, 178)),
    "night": ((236, 240, 250), None),
    "art": ((255, 255, 255), (70, 80, 100)),
}
FLAKE_TURNS = 6


def _flake(kind, size, turn, tone):
    key = ("flake", kind, size, turn, tone)
    if key in _fog_cache:
        return _fog_cache[key]
    fill, rim = FLAKE_TONES[tone]
    S = 4
    W = size * 2 + 4
    lay = Image.new("RGBA", (W * S, W * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    c = W * S / 2.0
    if kind == "crystal":
        r = size * S
        arms = []
        for k in range(6):
            a = math.pi / 3 * k + turn / float(FLAKE_TURNS) * (math.pi / 3)
            ex, ey = c + math.cos(a) * r, c + math.sin(a) * r
            arms.append([(c, c), (ex, ey)])
            for f in (0.5, 0.72):                          # the little branches
                bx, by = c + math.cos(a) * r * f, c + math.sin(a) * r * f
                for side in (-1, 1):
                    b = a + side * math.pi / 3.2
                    ln = r * (0.34 if f == 0.5 else 0.22)
                    arms.append([(bx, by), (bx + math.cos(b) * ln, by + math.sin(b) * ln)])
        if rim is not None:
            for seg in arms:
                d.line(seg, fill=rim + (230,), width=int(2.6 * S))
        for seg in arms:
            d.line(seg, fill=fill + (255,), width=int(1.1 * S))
        d.ellipse([c - 1.2 * S, c - 1.2 * S, c + 1.2 * S, c + 1.2 * S], fill=fill + (255,))
        spr = lay.resize((W, W), Image.LANCZOS)
    else:                                                  # a soft round puff
        r = size * S * 0.55
        if rim is not None:
            d.ellipse([c - r - 0.8 * S, c - r - 0.8 * S, c + r + 0.8 * S, c + r + 0.8 * S], fill=rim + (170,))
        d.ellipse([c - r, c - r, c + r, c + r], fill=fill + (255,))
        spr = lay.resize((W, W), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.5 if kind == "puff" else 0))
    _fog_cache[key] = spr
    return spr


def _faded_flake(spr, k):
    return _faded(spr, k) if k < 0.99 else spr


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
        self._rain_sets = {}

    def update(self, condition, extra, now):
        """Read the weather (or the app's preview). Returns True the moment a
        new preview starts, so the caller can blow the theme's gust right away
        rather than leave you waiting for it."""
        self.kind, self.level, self.windy = current(condition, extra, now)
        pv = (settings.load("settings") or {}).get("weather_preview") or {}
        previewing = bool(pv.get("kind")) and now < float(pv.get("until") or 0)
        try:                                     # snow piling up on the holiday scenes (radio/snowpack.py)
            if not previewing:
                snowpack.update(self.kind, self.level, (extra or {}).get("temp"), now)
            elif self.kind == "snow":
                snowpack.update("snow", 1.0, None, now, preview=True)
        except Exception:
            pass
        started = bool(pv.get("kind")) and pv.get("until") != self._preview_seen
        self._preview_seen = pv.get("until")
        if started and now < float(pv.get("until") or 0):
            # show it straight away: the first bolt in a couple of seconds, the wind now
            self.bolt, self.bolt_at = None, now + 1.5
            if self.wind_gust is not None:
                self.wind_gust.next_at = now
            return True
        return False

    def wind_factor(self):
        """How much harder the gusts blow (and how much more often) today."""
        return 1.5 if self.windy else 1.0

    def fps(self):
        """The frame rate the weather wants: rain and snow fall smoothly at RAIN_FPS."""
        return RAIN_FPS if self.kind in ("rain", "drizzle", "storm", "snow") else 0.0

    def busy(self, now):
        """Lightning wants full speed for its second; so does a windy-day gust."""
        return (self.bolt is not None and now - self.bolt[0] < 1.0) or \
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

    def draw(self, frame, night_mode, now, on_art=False, plain=False):
        kind = self.kind
        wind = self.windy and plain
        if kind is None and not wind:
            return frame
        frame = frame.copy()
        if wind:
            if self.wind_gust is None:
                self.wind_gust = self._leaves()
                self.wind_gust.next_at = now + 1
            self.wind_gust.maybe_start(now)
            self.wind_gust.draw(frame, night_mode and not on_art, now)
        if kind is None:
            return frame
        tone = "art" if on_art else ("night" if night_mode else "day")
        step = int(now * STEPS_PER_SECOND)
        if kind in ("rain", "drizzle", "storm"):
            self._rain(frame, tone, now, self.level if kind != "storm" else 1.0, kind == "drizzle")
        if kind == "storm":
            self._lightning(frame, now, tone)
        if kind == "fog":
            self._fog(frame, tone, step / float(STEPS_PER_SECOND), self.level)
        if kind == "snow":
            self._snow(frame, tone, now, self.level)
        return frame

    def _snow(self, frame, tone, now, level):
        if self._flakes is None:
            rng = random.Random(29)
            out = []
            for i in range(SNOW_MAX_FLAKES):
                depth = rng.random()
                if depth < 0.3:          # near: a crystal you can see the arms on
                    f = ("crystal", rng.choice((5, 6, 7)), rng.uniform(52, 72), 1.0)
                elif depth < 0.7:        # middle: a soft puff
                    f = ("puff", rng.choice((4, 5)), rng.uniform(38, 50), 0.92)
                else:                    # far: a small speck, fainter and slower
                    f = ("speck", 3, rng.uniform(24, 34), 0.7)
                out.append((i,) + f + (rng.uniform(0, WIDTH), rng.uniform(0, 1), rng.uniform(5, 15),
                                       rng.uniform(0.35, 0.8), rng.uniform(0, 6.3), rng.uniform(-1.2, 1.2)))
            out.sort(key=lambda f: f[2])                 # draw the far ones first
            self._flakes = out
        n = int(40 + 70 * level)                       # light snow: 40-odd flakes; heavy: all 110
        drift = 0.45 if self.windy else 0.06
        span = HEIGHT + 24
        for i, kind, size, v, alpha, x0, ph, sway, freq, sph, spin in self._flakes:
            if i >= n:
                continue
            y = (ph * span + now * v) % span - 12
            x = (x0 + now * v * drift + sway * math.sin(now * freq * 2 * math.pi + sph)) % (WIDTH + 20) - 10
            turn = int(now * spin * 2 + sph * 3) % FLAKE_TURNS if kind == "crystal" else 0
            spr = _faded_flake(_flake(kind, size, turn, tone), alpha)
            frame.paste(spr, (int(x) - spr.width // 2, int(y) - spr.height // 2), spr)

    def _drops(self, drizzle):
        """The rain's drops: each one keeps falling from where it was, so frame
        to frame it reads as rain coming down rather than streaks jumping about.
        Two depths - far drops fainter, thinner and slower than near ones."""
        key = "drizzle" if drizzle else "rain"
        if key not in self._rain_sets:
            rng = random.Random(41 if drizzle else 17)
            out = []
            for _ in range(RAIN_MAX_DROPS):
                near = rng.random() < 0.4
                if drizzle:
                    v = rng.uniform(95, 125) if near else rng.uniform(70, 90)
                else:
                    v = rng.uniform(230, 280) if near else rng.uniform(170, 210)
                out.append((rng.uniform(0, WIDTH + 80), rng.uniform(0, 1), v, near))
            self._rain_sets[key] = out
        return self._rain_sets[key]

    def _rain(self, frame, tone, now, level, drizzle):
        d = ImageDraw.Draw(frame, "RGBA")
        drops = self._drops(drizzle)
        n = int((26 if drizzle else 30) + (0 if drizzle else 90) * level)
        lean = 0.32 if self.windy else 0.12                  # streaks lean over in the wind
        base = {"day": (96, 118, 150, 130), "night": (196, 210, 232, 120), "art": (226, 234, 246, 130)}[tone]
        far = base[:3] + (int(base[3] * 0.55),)
        if drizzle:
            base = base[:3] + (int(base[3] * 0.8),)
            far = far[:3] + (int(far[3] * 0.8),)
        span_y = HEIGHT + 40
        for x0, ph, v, near in drops[:n]:
            # each streak is as long as the drop falls in one frame (RAIN_FPS),
            # so frame after frame the streaks join up into a steady fall
            ln = v / RAIN_FPS * (0.9 if near else 0.75)
            y = (ph * span_y + now * v) % span_y - 20
            x = (x0 + (now * v + ph * span_y) * lean) % (WIDTH + 80) - 40
            d.line([(x, y), (x + ln * lean, y + ln)], fill=base if near else far, width=1)

    def _fog(self, frame, tone, t, level):
        # banks stay low - over the dial and the scene, never across the time -
        # and thin enough to see through; real fog adds more and thicker
        k = min(0.85, 0.4 + 0.5 * level)
        banks = [(0, 262, 3.0, 0.0), (1, 236, -2.2, 190.0), (2, 290, 2.4, 330.0)]
        if level >= 0.7:
            banks += [(3, 206, -1.6, 90.0), (4, 278, 1.2, 260.0)]
        for i, y, speed, off in banks:
            bank = _faded(_fog_bank(i, tone), k)
            span = WIDTH + bank.width
            x = int((off + t * speed) % span) - bank.width
            frame.paste(bank, (x, y - bank.height // 2), bank)

    def _lightning(self, frame, now, tone):
        if self.bolt is None and now >= self.bolt_at:
            self.bolt = (now, _rng.choice((20, 70, 330, 380, 420)), _rng.randrange(1000))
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
