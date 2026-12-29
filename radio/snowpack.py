"""Snow piling up on the holiday scenes - Valentine's, Thanksgiving and New
Year's (Christmas is snowy already).

How deep it is (0..1) builds while it actually snows and melts away after:

  building   about 2 hours to full in heavy snow, 3 in moderate, 5 in light
  melting    about 2 hours once it's above 40 F, 6 hours around freezing,
             and only very slowly (a day) when it's well below

It's kept in the settings folder ("snowpack"), so a restart doesn't clear the
yard. The app's Snow preview shows it at full depth for its minute and a half
without touching the real amount.

Where it sits comes from the scene itself: every top edge in the theme's scene
layer (a roof, a fence rail, the hills, a haystack, the tree's canopy) gets a
cap of snow - thickest on flat tops, thinner on slopes, none on anything
steep - in lumps rather than a ruler-straight line. THEMES (below) lists the
themes it shows on and the areas of each to leave alone (the moon, balloons,
the garland). The caps are worked out in the background (a second or two on
the Pi) and kept, so the face never stalls for them.
"""

import math
import time

import numpy as np
from PIL import Image, ImageFilter

from radio import settings

# the themes it piles up on, and the parts of each scene to leave bare
# (x0, y0, x1, y1 boxes in screen pixels)
THEMES = {
    "valentines": [(376, 60, 480, 146)],                     # the moon (and by day the clouds)
    "thanksgiving": [(370, 40, 480, 190)],                    # the moon
    "newyear": [(0, 0, 480, 62), (0, 60, 100, 192)],         # the garland, the balloons and the top of the mast
}

STEPS = 8                       # the depth is shown in this many steps (each one redraws the scene once)
FULL_HOURS = {"heavy": 2.0, "moderate": 3.0, "light": 5.0}
MELT_HOURS = {"warm": 2.0, "cool": 6.0, "cold": 24.0}
CAP_MAX = 13.0                  # the deepest cap, in scene pixels (the scene is drawn at 2x)
SAVE_EVERY = 300.0

_state = None                   # {"depth": 0..1, "ts": last update}
_last_save = 0.0
_preview_until = 0.0


def _load():
    global _state
    if _state is None:
        s = settings.load("snowpack") or {}
        _state = {"depth": float(s.get("depth") or 0.0), "ts": float(s.get("ts") or time.time())}
    return _state


def update(kind, intensity, temp_f, now, preview=False):
    """Call every frame or so with what's falling right now."""
    global _last_save, _preview_until
    st = _load()
    if preview and kind == "snow":
        _preview_until = now + 2.0          # show it full while the preview runs
        return
    dt = max(0.0, min(now - st["ts"], 48 * 3600.0))     # (after a long power-off it melts as if it had been on)
    st["ts"] = now
    d = st["depth"]
    if kind == "snow" and not preview:
        hours = FULL_HOURS["heavy" if intensity >= 0.8 else "moderate" if intensity >= 0.55 else "light"]
        d += dt / (hours * 3600.0)
    elif d > 0:
        t = 34.0 if temp_f is None else float(temp_f)
        hours = MELT_HOURS["warm" if t > 40 else "cool" if t > 28 else "cold"]
        d -= dt / (hours * 3600.0)
    d = min(1.0, max(0.0, d))
    changed = _step_of(d) != _step_of(st["depth"])
    st["depth"] = d
    if changed or (d > 0 and now - _last_save > SAVE_EVERY):
        _last_save = now
        try:
            settings.save("snowpack", {"depth": round(d, 4), "ts": now})
        except Exception:
            pass


def _step_of(d):
    return int(math.ceil(d * STEPS - 1e-6)) if d > 0.01 else 0


def depth():
    """How deep it really is, 0 to 1."""
    return _load()["depth"]


def step(now=None):
    """The depth to draw, 0..STEPS (0 = no snow on the ground)."""
    now = now or time.time()
    if now < _preview_until:
        return STEPS
    return _step_of(_load()["depth"])


# ---------------------------------------------------------------------------
# The caps themselves
# ---------------------------------------------------------------------------
SNOW = {False: ((252, 253, 255), (206, 216, 232)),      # (snow, its shaded underside) by day
        True: ((118, 126, 148), (84, 90, 110))}         # and at night: moonlit blue-grey

_noise_cache = {}


def _noise(w, seed):
    """A smooth 0..1 wobble along the width, so caps come in lumps."""
    key = (w, seed)
    if key not in _noise_cache:
        rng = np.random.default_rng(seed)
        x = np.arange(w, dtype=np.float32)
        n = np.zeros(w, dtype=np.float32)
        for wl, amp in ((140, 0.5), (55, 0.32), (19, 0.18)):
            ph = rng.uniform(0, 2 * np.pi)
            n += amp * (0.5 + 0.5 * np.sin(x / wl * 2 * np.pi + ph))
        _noise_cache[key] = n
    return _noise_cache[key]


def caps(scene, night, level_step, skip=(), scale=2):
    """An RGBA layer, the size of the scene, with snow on its top edges."""
    level = level_step / float(STEPS)
    a = np.asarray(scene.getchannel("A"), dtype=np.uint8)
    H, W = a.shape
    solid = a >= 220
    for x0, y0, x1, y1 in skip:                                   # areas to leave bare
        solid[max(0, y0 * scale):max(0, y1 * scale), max(0, x0 * scale):max(0, x1 * scale)] = False
    above = np.zeros_like(solid)
    above[1:] = solid[:-1]
    top = solid & ~above                                          # a surface with open air above it
    top[0] = False

    # how flat each surface is: from the smoothed edge of the shape
    soft = np.asarray(Image.fromarray((solid * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)),
                      dtype=np.float32)
    gy = np.zeros_like(soft)
    gx = np.zeros_like(soft)
    gy[1:-1] = soft[2:] - soft[:-2]
    gx[:, 1:-1] = soft[:, 2:] - soft[:, :-2]
    flat = np.where(top, gy / (np.hypot(gx, gy) + 1e-3), 0.0)    # 1 = level, 0 = a wall
    flat = np.clip((flat - 0.45) / 0.55, 0, 1) ** 1.4             # steep stuff gets none

    # deeper with the snow, and lumpy; light snow is patchy
    lump = _noise(W, 7)[None, :]
    depth = CAP_MAX * (0.15 + 0.85 * level) * flat * (0.7 + 0.6 * lump)
    if level < 0.5:
        patch = _noise(W, 23)[None, :]
        depth = np.where(patch < 0.35 + 1.3 * level, depth, 0.0)
    depth = np.where(top, depth, 0.0)

    cap = np.zeros((H, W), dtype=bool)
    tmax = int(math.ceil(depth.max())) if depth.size else 0
    for k in range(1, tmax + 1):                                  # stack it up above each surface
        rows = depth >= k - 0.5
        cap[:-k] |= rows[k:]
    cap &= ~solid | top                                           # sits on things, never inside them

    # round the lumps off and keep tiny thin bits from showing as noise
    m = Image.fromarray((cap * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.6))
    m = m.point(lambda v: 255 if v >= 120 else int(v * 1.6) if v >= 60 else 0)
    mask = np.asarray(m, dtype=np.uint8)

    # a shaded line where the snow meets the surface underneath
    snow_c, shade_c = SNOW[bool(night)]
    under = np.zeros((H, W), dtype=bool)
    under[:-2] = solid[2:] & (mask[:-2] > 0) & ~solid[:-2]
    rgb = np.empty((H, W, 3), dtype=np.uint8)
    rgb[:] = snow_c
    rgb[under] = shade_c
    out = np.dstack([rgb, mask])
    return Image.fromarray(out, "RGBA")


# ---------------------------------------------------------------------------
# Kept per theme, look and depth; built in the background
# ---------------------------------------------------------------------------
import threading                                            # noqa: E402

_layers = {}            # (theme, night, step) -> RGBA layer
_building = set()
_lock = threading.Lock()
LAYERS_KEPT = 6


def _build(key, scene):
    name, night, st = key
    try:
        if callable(scene):
            scene = scene()
        lay = caps(scene, night, st, THEMES.get(name, ()))
    except Exception as e:
        print(f"Snow caps for {name} failed: {e}")
        lay = None
    with _lock:
        _building.discard(key)
        if lay is not None:
            if len(_layers) >= LAYERS_KEPT:
                _layers.pop(next(iter(_layers)))
            _layers[key] = lay


def layer_for(name, night, scene, now=None):
    """(layer or None, the depth step it shows). Asks for the right one in the
    background and meanwhile hands back the nearest one it already has.
    scene can be the scene image or a function that gives it (only called
    when a layer needs building)."""
    if name not in THEMES:
        return None, 0
    want = step(now)
    if want == 0:
        return None, 0
    key = (name, bool(night), want)
    with _lock:
        if key in _layers:
            return _layers[key], want
        if key not in _building:
            _building.add(key)
            threading.Thread(target=_build, args=(key, scene), daemon=True, name="snowcaps").start()
        have = [k for k in _layers if k[0] == name and k[1] == bool(night)]
    if not have:
        return None, 0
    best = min(have, key=lambda k: abs(k[2] - want))
    return _layers.get(best), best[2]


def shown_key(name):
    """For the face's content key: changes when the snow on screen should change."""
    if name not in THEMES:
        return None
    with _lock:
        return step(), len(_layers), tuple(sorted(_layers))
