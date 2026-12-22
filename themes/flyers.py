"""Flyers game day - "Broad Street".

On a game day - from an hour before puck drop until midnight (or half an
hour after the final horn, if the game runs past midnight) - the face goes
orange-and-black and the real Philadelphia skyline stands behind the gauge, seen from South Philly where
the team plays: west on the left, east on the right. Every building is a real
one at its real height (to scale with each other) and in its real
left-to-right order; the only liberty taken is spacing - the Center City
cluster is packed to the left so it frames the clock instead of hiding
behind it, with City Hall just east of it and the Ben Franklin Bridge off to
the right over the Delaware.

  Night   black towers against the city's glow, a few warm windows, the
          crowns lit Flyers orange (the way the real towers light up for the
          team), City Hall's clock glowing, the bridge's cable lights on.
  Day     the skyline in soft Flyers-orange tints, the bridge its real blue.
  Logo    the real team logo (radio/nhl.py downloads it once) up in the sky
          on the right. Nothing is drawn there until it has downloaded.
  Rink    a strip of ice along the bottom; the Gwaltney logo sits on it.
  Line    the date line becomes the game: "4:00 PM - VS BOS", then the live
          score and period, "INT 12:34" counting down the intermission, then
          the final.
  Goal    when the Flyers score, the whole skyline and the ice light up red in
          waves for about 14 seconds (the bridge's cable lights chase red, the
          logo pulses), and the line says GOAL! - held back by the goal delay
          (Settings in the app, 30 s to start) so it doesn't beat the TV. The
          live score on the date line waits the same amount.
  Break   the intermission countdown: an ice resurfacer (team logo on its
          tank) starts at the right edge when the period ends and reaches the
          left edge at puck drop, leaving glossy fresh ice behind it - right
          over the Gwaltney logo.
  After   (off by default - set AFTERGLOW = True) the morning after a win, the
          look and the final score stay up until noon.
  Playoffs  the bridge's lights go Flyers orange.

The data side lives in radio/nhl.py (schedule, live score, logo), polled by
the network worker; nothing here touches the network.
"""

import datetime
import math
import random
import threading
import time

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

from radio import nhl
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from themes.gust import Gust
from themes.base import _theme_forced

GAMEDAY_MODE = "auto"          # "auto" (game days) | "on" (force) | "off"
AFTERGLOW = False              # True: after a win, keep the look (and the final score) until noon next day
AFTERGLOW_UNTIL_HOUR = 12
GOAL_SECONDS = 14.0            # how long the goal light show runs
SCORE_STALE = 240.0            # a live score this old (plus the goal delay) is marked as not updating
INTERMISSION_SECONDS = 18 * 60  # a regular-season intermission; the NHL's own countdown wins
FRESH_ICE_FADE = 180.0         # seconds for the glossy fresh ice to fade after puck drop
PREVIEW_INTERMISSION = 90.0    # knob preview: a fake 90-second intermission, on a loop
WINDOW_CHANCE = 0.055          # how many windows are lit at night (was 0.2 - too much)

ORANGE = (247, 73, 2)

ON_ALBUM_ART = False     # (no longer read: over album art every theme shows only its gust - main.py)

LOOK = {
    "night": dict(bg=(9, 8, 8), glow=(30, 19, 15), text=(255, 104, 34), dim=(222, 128, 86)),
    "day": dict(bg=(236, 233, 228), glow=(250, 248, 244), text=(24, 20, 20), dim=(96, 84, 78),
                logo=(226, 74, 18)),
}

_COLORS = {
    True: dict(back=(16, 12, 11), front=(5, 4, 4), hall=(8, 6, 6), bridge=(10, 8, 9),
               crown=(255, 112, 32), window=(236, 150, 84), cable_playoff=(255, 120, 40),
               clock=(255, 222, 170), cable_light=(255, 232, 190),
               boards=(52, 45, 43), ice=(27, 33, 39), ice_mark=(46, 56, 66)),
    False: dict(back=(246, 216, 198), front=(238, 186, 154), hall=(234, 178, 146), bridge=(150, 172, 198),
                crown=(226, 98, 40), window=None, cable_playoff=(236, 96, 30),
                clock=None, cable_light=None,
                boards=(250, 249, 247), ice=(226, 234, 241), ice_mark=(246, 250, 253)),
}

# ---------------------------------------------------------------------------
# The skyline, in screen pixels. PX_PER_FOOT keeps every building to scale
# with every other; BASE_Y is hidden behind the rink boards.
# ---------------------------------------------------------------------------
PX_PER_FOOT = 0.186
BASE_Y = 300
BOARD_TOP = 272              # the rink is tall enough for the resurfacer to
ICE_TOP = 276                # drive across the Gwaltney logo, which sits on the ice
CLOCK_ZONE = (118, 60, 362, 214)     # no lit windows behind the digits and date
# Where the team logo sits: "ice" = painted into the ice on the right, like a
# rink logo (see-through, lying flat); "sky" = low in the sky over the bridge.
LOGO_SPOT = "sky"
LOGO_BOXES = {"ice": (356, 279, 468, 321), "sky": (404, 138, 468, 186)}
LOGO_BOX = LOGO_BOXES[LOGO_SPOT]
ICE_SQUASH = 0.62                   # how flat the logo lies on the ice
ICE_OPACITY = {False: 0.62, True: 0.5}

# (name, centre x, width, height in feet, depth: 0 = back (Arch St) .. 2 = front (Chestnut))
# West to east, as seen from the south.
BUILDINGS = [
    ("one_commerce", -2, 18, 572, 1),     # 2005 Market
    ("two_commerce", 17, 18, 572, 1),     # 2001 Market
    ("dibona", 35, 18, 625, 1),           # 1901 Market
    ("ctc", 55, 28, 1113, 0),             # Comcast Technology Center, 1800 Arch
    ("bny", 73, 22, 792, 1),              # BNY Mellon Center, 1735 Market
    ("comcast", 93, 26, 973, 0),          # Comcast Center, 1701 JFK
    ("one_liberty", 112, 22, 945, 1),     # 1650 Market
    ("city_hall", 152, 40, 548, 1),       # Broad & Market
    ("two_liberty", 130, 18, 848, 2),     # 1601 Chestnut
]

_scene_cache = {}
_overlay_cache = {}
_windows_cache = {}


def _top(feet):
    return BASE_Y - feet * PX_PER_FOOT


# ---------------------------------------------------------------------------
# Game-day state
# ---------------------------------------------------------------------------
def _afterglow_game(now):
    """Yesterday's game, if the Flyers won it and it's still before noon."""
    dt = datetime.datetime.fromtimestamp(now)
    if dt.hour >= AFTERGLOW_UNTIL_HOUR:
        return None
    g = nhl.game_on(dt.date() - datetime.timedelta(days=1))
    if g is None or g.get("state") not in nhl.FINAL_STATES:
        return None
    us, them = g.get("us"), g.get("them")
    if us is None or them is None or us <= them:
        return None
    return g


def gameday_active():
    forced = _theme_forced("flyers")
    if forced is not None:
        return forced
    if GAMEDAY_MODE == "on":
        return True
    if GAMEDAY_MODE == "off":
        return False
    now = time.time()
    if nhl.theme_game(now) is not None:        # an hour before puck drop until midnight (or the horn + 30 min)
        return True
    return AFTERGLOW and _afterglow_game(now) is not None


def _live_game(now):
    """The game as the NHL reports it right now (no delay)."""
    return nhl.theme_game(now) or nhl.today_game(now)


_history = []          # [(seen_at, signature, game)] - live readings, oldest first
_delay_cache = [0.0, 30]


def _goal_delay(now):
    """The goal delay from the app's Settings (re-read every few seconds)."""
    if now - _delay_cache[0] > 5.0:
        try:
            from radio import settings
            _delay_cache[1] = settings.goal_delay()
        except Exception:
            pass
        _delay_cache[0] = now
    return _delay_cache[1]


def _current_game(now=None):
    """The game on the face: the one the look is up for - or, when the look
    is being previewed with the knob on a quiet day, today's.

    While it's being played, it's shown as it stood `goal delay` seconds ago:
    the TV runs behind the NHL's live feed, so the score, GOAL! and the light
    show all wait that long instead of spoiling the goal before you see it."""
    now = now if now is not None else time.time()
    g = _live_game(now)
    if g is None or g.get("state") not in nhl.LIVE_STATES + nhl.FINAL_STATES:
        return g
    if _history and _history[-1][2].get("id") != g.get("id"):
        del _history[:]
    sig = tuple(g.get(k) for k in ("us", "them", "state", "period", "period_type", "intermission", "clock", "updated"))
    if not _history or _history[-1][1] != sig:
        _history.append((now, sig, g))
    delay = _goal_delay(now)
    due = 0
    for i, (seen, _sig, _g) in enumerate(_history):
        if seen <= now - delay:
            due = i
    if due:
        del _history[:due]          # keep the newest reading that's due (and everything newer)
    return _history[0][2]


def _is_playoffs():
    g = _current_game()
    return bool(g and g.get("game_type") == 3)


def _score(g):
    return f"{nhl.TEAM} {g['us']}-{g['them']} {g.get('opponent') or '?'}"


def _period_text(g):
    p = g.get("period") or 0
    if g.get("period_type") == "SO":
        text = "SO"
    elif g.get("period_type") == "OT" or p > 3:
        text = "OT" if p <= 4 else f"{p - 3}OT"
    else:
        text = {1: "1ST", 2: "2ND", 3: "3RD"}.get(p, "")
    if g.get("intermission") and text:
        return "END " + text
    return text


def _time_text(start_local):
    return start_local.strftime("%I:%M %p").lstrip("0")


def date_line():
    """The two halves of the date line on a game day (drawn with the date's
    dot between them), or None to show the date as usual."""
    now = time.time()
    g = _current_game(now)
    if g is None:
        ag = _afterglow_game(now) if AFTERGLOW else None
        if ag is not None:
            return ("LAST NIGHT", "W " + _score(ag)[len(nhl.TEAM) + 1:])
        if _theme_forced("flyers"):
            # previewing on the knob on an off day: show the next game
            ng = nhl.next_game(now)
            if ng is not None:
                vs = ("VS " if ng.get("home") else "AT ") + (ng.get("opponent") or "?")
                return (ng["start_local"].strftime("%a ").upper() + _time_text(ng["start_local"]), vs)
        return None
    known = g.get("us") is not None and g.get("them") is not None
    if known and now < _goal_until:
        return ("GOAL!", _score(g))
    state = g.get("state")
    if known and state in nhl.FINAL_STATES:
        extra = g.get("last_period_type")
        return ("FINAL" + ("" if extra in (None, "REG") else "/" + extra), _score(g))
    if known and state in nhl.LIVE_STATES:
        left = _intermission_left(g, now)
        if left is not None:
            return (_score(g), "INT %d:%02d" % (int(left) // 60, int(left) % 60))
        if now - (g.get("updated") or now) > SCORE_STALE:
            # no fresh reading from either source: say so rather than show a
            # frozen score and period as if they were live
            return (_score(g), "NO UPDATE")
        return (_score(g), _period_text(g) or "LIVE")
    return (_time_text(g["start_local"]), ("VS " if g.get("home") else "AT ") + (g.get("opponent") or "?"))


def scene_key():
    """Anything that changes the painted background (face.py rebuilds it when
    this changes): the logo arriving, and playoff windows."""
    return (nhl.team_logo() is not None, _is_playoffs())


# ---------------------------------------------------------------------------
# Drawing the skyline (2x layer, like every theme's scene)
# ---------------------------------------------------------------------------
def _rect(d, x0, y0, x1, y1, col):
    S = SCALE
    d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], fill=col)


def _poly(d, pts, col):
    S = SCALE
    d.polygon([(x * S, y * S) for x, y in pts], fill=col)


def _commerce(d, cx, w, top, col, crowns):
    """Stepped setbacks up to a small diamond-topped crown."""
    body = top + 16
    _rect(d, cx - w / 2, body, cx + w / 2, BASE_Y, col)
    _rect(d, cx - w / 2 + 2, body - 6, cx + w / 2 - 2, body, col)
    _rect(d, cx - w / 2 + 4, body - 11, cx + w / 2 - 4, body - 6, col)
    _poly(d, [(cx - 3.5, body - 11), (cx, top), (cx + 3.5, body - 11)], col)


def _dibona(d, cx, w, top, col, crowns):
    _rect(d, cx - w / 2, top + 6, cx + w / 2, BASE_Y, col)
    _rect(d, cx - w / 2 + 3, top, cx + w / 2 - 3, top + 6, col)


def _ctc(d, cx, w, top, col, crowns):
    """Tall block with the lantern crown on top and the core just above it."""
    lantern = 15
    _rect(d, cx - w / 2, top + lantern, cx + w / 2, BASE_Y, col)
    _rect(d, cx - w / 2 + 1.5, top + 2, cx + w / 2 - 1.5, top + lantern, col)
    _rect(d, cx - w / 2 + 3, top, cx - w / 2 + 8, top + 2, col)          # the core, a floor proud
    crowns.append(("lantern", (cx - w / 2 + 1.5, top + 2, cx + w / 2 - 1.5, top + lantern)))


def _bny(d, cx, w, top, col, crowns):
    """Stepped pyramid crown."""
    body = top + 26
    _rect(d, cx - w / 2, body, cx + w / 2, BASE_Y, col)
    _rect(d, cx - w / 2 + 2.5, body - 5, cx + w / 2 - 2.5, body, col)
    _rect(d, cx - w / 2 + 5, body - 9, cx + w / 2 - 5, body - 5, col)
    pyr = [(cx - w / 2 + 5, body - 9), (cx, top), (cx + w / 2 - 5, body - 9)]
    _poly(d, pyr, col)
    crowns.append(("poly", pyr))


def _comcast(d, cx, w, top, col, crowns):
    """Tapers toward a flat top with softly rounded shoulders (the 'flash drive')."""
    S = SCALE
    tw = w * 0.84
    _poly(d, [(cx - w / 2, BASE_Y), (cx - tw / 2, top + 4), (cx + tw / 2, top + 4), (cx + w / 2, BASE_Y)], col)
    d.rounded_rectangle([(cx - tw / 2) * S, top * S, (cx + tw / 2) * S, (top + 10) * S], radius=int(3.5 * S), fill=col)
    crowns.append(("line", (cx - tw / 2 + 2, top + 1.6, cx + tw / 2 - 2)))   # the LED row at the top


def _liberty(d, cx, w, top, col, crowns, gables, spire):
    """Gabled setbacks with straight edges up to a needle spire."""
    span = BASE_Y - top
    body = top + spire + gables * 5.2 + 2
    _rect(d, cx - w / 2, body, cx + w / 2, BASE_Y, col)
    y = body
    outline = []
    for i in range(gables):
        hw = w / 2 * (1 - (i + 1) / (gables + 1.6))
        h = 3.2
        _rect(d, cx - hw, y - h, cx + hw, y, col)
        g = [(cx - hw, y - h), (cx, y - h - hw * 0.85), (cx + hw, y - h)]
        _poly(d, g, col)
        outline.append(g)
        y -= 5.2
    _poly(d, [(cx - 0.9, y + 1), (cx, top), (cx + 0.9, y + 1)], col)
    crowns.append(("gables", outline))
    return span


def _city_hall(d, cx, w, top, col, crowns):
    """Wide building with mansard pavilions, square tower, clock stage, rounded
    dome, and William Penn on top."""
    bld = BASE_Y - 34
    _rect(d, cx - w / 2, bld, cx + w / 2, BASE_Y, col)
    for px in (-w / 2, -5, w / 2 - 9):
        _poly(d, [(cx + px, bld), (cx + px + 2, bld - 7), (cx + px + 7, bld - 7), (cx + px + 9, bld)], col)
    _rect(d, cx - 6, top + 36, cx + 6, bld, col)                 # tower
    _rect(d, cx - 7.5, top + 24, cx + 7.5, top + 37, col)        # clock stage
    S = SCALE
    d.chord([(cx - 7) * S, (top + 15) * S, (cx + 7) * S, (top + 33) * S], 180, 360, fill=col)   # dome
    _rect(d, cx - 2.4, top + 8, cx + 2.4, top + 17, col)          # drum
    d.ellipse([(cx - 1.4) * S, top * S, (cx + 1.4) * S, (top + 2.8) * S], fill=col)  # William Penn
    _poly(d, [(cx - 1.8, top + 8.5), (cx - 1.1, top + 2.4), (cx + 1.1, top + 2.4), (cx + 1.8, top + 8.5)], col)
    crowns.append(("clock", (cx, top + 30.5, 4.0)))


BRIDGE_TOWERS = (346, 452)
BRIDGE_TOP = 214
BRIDGE_DECK = 258


def _cable_path():
    """The main cables, screen px, west to east."""
    a, b = BRIDGE_TOWERS
    top = BRIDGE_TOP

    def cable_y(x):
        if x <= a:                          # side span, up from the anchorage, slight sag
            f = (x - 314) / (a - 314)
            return 248 + (top + 2 - 248) * f + math.sin(math.pi * f) * 3
        if x <= b:                          # main span sags between the towers
            u = (x - (a + b) / 2) / ((b - a) / 2)
            return top + 2 + (1 - u * u) * 38
        return top + 2 + (x - b) / 60 * 30  # heading off toward Camden

    return [(float(x), cable_y(x)) for x in np.linspace(314, 490, 120)]


def _bridge(d, col, night, c, lights):
    """The Ben Franklin Bridge, broadside: Philadelphia anchorage, two towers,
    the main cables and suspenders, the deck, and the cable lights."""
    S = SCALE
    deck = BRIDGE_DECK
    _rect(d, 296, 246, 316, BASE_Y, col)                          # anchorage
    _rect(d, 290, deck, 490, deck + 4, col)                        # deck + truss
    top = BRIDGE_TOP
    for tx in BRIDGE_TOWERS:
        _poly(d, [(tx - 4.5, BASE_Y), (tx - 3, top + 3), (tx + 3, top + 3), (tx + 4.5, BASE_Y)], col)
        _rect(d, tx - 4, top, tx + 4, top + 4, col)
        _rect(d, tx - 3.5, top + 26, tx + 3.5, top + 29, col)     # strut
    path = _cable_path()
    d.line([(x * S, y * S) for x, y in path], fill=col, width=int(1.6 * S), joint="curve")
    for x, y in path[::5]:
        if y < deck - 1 and not any(abs(x - t) < 5 for t in BRIDGE_TOWERS):
            d.line([(x * S, y * S), (x * S, deck * S)], fill=col, width=max(1, int(0.6 * S)))
    if lights:
        for x, y in path[::3]:
            r = 0.75 * S
            d.ellipse([x * S - r, y * S - r, x * S + r, y * S + r], fill=lights + (255,))


_DRAWERS = {"one_commerce": _commerce, "two_commerce": _commerce, "dibona": _dibona, "ctc": _ctc,
            "bny": _bny, "comcast": _comcast, "city_hall": _city_hall}


def _building_rects():
    """Body rectangle of each tower (for placing windows), screen px."""
    out = []
    for name, cx, w, feet, depth in BUILDINGS:
        top = _top(feet)
        if name == "city_hall":
            out.append((cx - w / 2, BASE_Y - 30, cx + w / 2, BASE_Y - 4))
            continue
        crown = {"ctc": 18, "bny": 28, "comcast": 12, "one_liberty": 32, "two_liberty": 24,
                 "dibona": 8, "one_commerce": 18, "two_commerce": 18}[name]
        out.append((cx - w / 2, top + crown, cx + w / 2, BASE_Y - 3))
    return out


def _windows():
    """Every window position (screen px), fixed - the same in the scene and
    in the goal flash."""
    if "w" in _windows_cache:
        return _windows_cache["w"]
    rng = random.Random(4)
    cz = CLOCK_ZONE
    wins = []
    for x0, y0, x1, y1 in _building_rects():
        y = y0 + 3
        while y < y1 - 3:
            x = x0 + 2
            while x < x1 - 3:
                inside_clock = cz[0] <= x <= cz[2] and cz[1] <= y <= cz[3]
                if 0 <= x < WIDTH and not inside_clock and y < BOARD_TOP - 3 and rng.random() < WINDOW_CHANCE:
                    wins.append((x, y))
                x += 4
            y += 5
    _windows_cache["w"] = wins
    return wins


def _draw_crowns(d, crowns, colour, S):
    for kind, data in crowns:
        if kind == "lantern":
            x0, y0, x1, y1 = data
            d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], fill=colour + (255,))
        elif kind == "poly":
            pts = data
            inset = [(pts[0][0] + 1.2, pts[0][1] - 0.3), (pts[1][0], pts[1][1] + 2.2), (pts[2][0] - 1.2, pts[2][1] - 0.3)]
            d.polygon([(x * S, y * S) for x, y in inset], fill=colour + (255,))
        elif kind == "line":
            x0, y, x1 = data
            d.line([(x0 * S, y * S), (x1 * S, y * S)], fill=colour + (255,), width=int(1.3 * S))
        elif kind == "gables":
            for g in data:
                d.line([(x * S, y * S) for x, y in g], fill=colour + (255,), width=max(1, int(0.9 * S)))


def _soft_glow(layer_rgba, colour, strength, blur):
    """A glow built from the bright parts of `layer_rgba` (small, blurred,
    scaled back up - cheap)."""
    a = layer_rgba.split()[3]
    small = a.resize((SW // 4, SH // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(blur))
    small = small.resize((SW, SH), Image.BILINEAR).point(lambda v: min(255, int(v * strength)))
    g = Image.new("RGBA", (SW, SH), colour + (0,))
    g.putalpha(small)
    return g


def scene(night_mode):
    """2x background layer: skyline, bridge, rink, and the team logo."""
    key = (bool(night_mode),) + scene_key()
    cached = _scene_cache.get(key)
    if cached is not None:
        return cached
    night = bool(night_mode)
    c = _COLORS[night]
    S = SCALE
    lay = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    if night:
        # the city's warm glow on the low sky behind the towers and the bridge
        # (it's what makes black towers read against a black sky)
        q = 4
        glow = Image.new("L", (SW // q, SH // q), 0)
        gd = ImageDraw.Draw(glow)
        for x0, y0, x1, y1, v in ((-30, 150, 190, 360, 120), (120, 250, 320, 360, 60), (270, 215, 520, 360, 80)):
            gd.ellipse([x0 * SCALE // q, y0 * SCALE // q, x1 * SCALE // q, y1 * SCALE // q], fill=v)
        glow = glow.filter(ImageFilter.GaussianBlur(10)).resize((SW, SH), Image.BILINEAR)
        gl = Image.new("RGBA", (SW, SH), (122, 48, 16, 0))
        gl.putalpha(glow)
        lay = Image.alpha_composite(lay, gl)
    d = ImageDraw.Draw(lay)
    crowns = []
    for depth in (0, 1, 2):
        for name, cx, w, feet, dep in BUILDINGS:
            if dep != depth:
                continue
            col = (c["hall"] if name == "city_hall" else c["back"] if depth == 0 else c["front"]) + (255,)
            top = _top(feet)
            if name == "one_liberty":
                _liberty(d, cx, w, top, col, crowns, gables=4, spire=9)
            elif name == "two_liberty":
                _liberty(d, cx, w, top, col, crowns, gables=3, spire=4)
            else:
                _DRAWERS[name](d, cx, w, top, col, crowns)
    lights = c["cable_playoff"] if _is_playoffs() else c["cable_light"]
    _bridge(d, c["bridge"] + (255,), night, c, lights)

    # crowns: lit Flyers orange at night, an orange accent by day
    crown_layer = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    cd = ImageDraw.Draw(crown_layer)
    _draw_crowns(cd, [cr for cr in crowns if cr[0] != "clock"], c["crown"], S)
    if night:
        for kind, (cx, cy, r) in [cr for cr in crowns if cr[0] == "clock"]:
            cd.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=c["clock"] + (255,))
            cd.line([(cx * S, cy * S), (cx * S, (cy - r * 0.7) * S)], fill=(20, 14, 10, 255), width=max(1, int(0.9 * S)))
            cd.line([(cx * S, cy * S), ((cx + r * 0.55) * S, (cy + r * 0.2) * S)], fill=(20, 14, 10, 255),
                    width=max(1, int(0.9 * S)))
        for x, y in _windows():
            cd.rectangle([x * S, y * S, (x + 2) * S - 1, (y + 3) * S - 1], fill=c["window"] + (200,))
        lay = Image.alpha_composite(lay, _soft_glow(crown_layer, (255, 130, 50), 1.5, 2.4))
        # the cable lights get their own small glow
    lay = Image.alpha_composite(lay, crown_layer)

    # the rink along the bottom: boards with an orange kick plate, then ice
    d = ImageDraw.Draw(lay)
    _rect(d, 0, BOARD_TOP, WIDTH, ICE_TOP, c["boards"] + (255,))
    _rect(d, 0, ICE_TOP - 1.6, WIDTH, ICE_TOP, ORANGE + (255,))
    _rect(d, 0, ICE_TOP, WIDTH, HEIGHT, c["ice"] + (255,))
    rng = random.Random(7)
    for _ in range(16):
        x0, y0 = rng.uniform(-20, WIDTH), rng.uniform(ICE_TOP + 3, HEIGHT - 2)
        length, slope = rng.uniform(20, 70), rng.uniform(-0.08, 0.08)
        d.line([(x0 * S, y0 * S), ((x0 + length) * S, (y0 + length * slope) * S)],
               fill=c["ice_mark"] + (255,), width=max(1, int(0.7 * S)))

    # the team logo in the sky
    logo = nhl.team_logo()
    if logo is not None:
        lay = _paste_logo(lay, logo, night)

    if len(_scene_cache) > 6:
        _scene_cache.clear()
    _scene_cache[key] = lay
    return lay


def _fit(img, box_w, box_h):
    k = min(box_w / img.width, box_h / img.height)
    return img.resize((max(1, int(img.width * k)), max(1, int(img.height * k))), Image.LANCZOS)


def _warm(im, night):
    """The radio's warm look on the crisp team logo, so it sits IN the scene
    rather than on top of it: pulled toward the dial's amber, a touch less
    saturated, a hair softer, and dimmer at night."""
    im = im.convert("RGBA")
    r, g, b, a = im.split()
    rgb = ImageEnhance.Color(Image.merge("RGB", (r, g, b))).enhance(0.86)
    arr = np.asarray(rgb).astype(np.float32)
    tint = np.array([1.0, 0.84, 0.66]) if night else np.array([1.0, 0.9, 0.76])
    arr = arr * (0.72 + 0.28 * tint) * (0.84 if night else 1.0)
    rgb = Image.fromarray(arr.clip(0, 255).astype(np.uint8))
    return Image.merge("RGBA", (*rgb.split(), a)).filter(ImageFilter.GaussianBlur(0.6))


def _shaped_logo(logo, night, scale=1):
    """The logo as it appears in its spot: fitted, warmed, and - on the ice -
    lying flat and partly see-through, like paint under the surface."""
    x0, y0, x1, y1 = LOGO_BOX
    im = _warm(_fit(logo, (x1 - x0) * scale, (y1 - y0) * scale), night)
    if LOGO_SPOT == "ice":
        im = im.resize((im.width, max(1, int(im.height * ICE_SQUASH))), Image.LANCZOS)
        a = np.asarray(im.split()[3]).astype(np.float32) * ICE_OPACITY[bool(night)]
        im.putalpha(Image.fromarray(a.astype(np.uint8)))
    return im


def _paste_logo(lay, logo, night):
    S = SCALE
    x0, y0, x1, y1 = LOGO_BOX
    im = _shaped_logo(logo, night, S)
    px = int((x0 + x1) / 2 * S - im.width / 2)
    py = int((y0 + y1) / 2 * S - im.height / 2)
    if night and LOGO_SPOT != "ice":
        # a soft halo behind it, like a moon
        a = Image.new("L", lay.size, 0)
        a.paste(im.split()[3], (px, py))
        lay = Image.alpha_composite(lay, _soft_glow(Image.merge("RGBA", (a, a, a, a)), (255, 150, 90), 1.2, 3.5))
    lay.alpha_composite(im, (px, py))
    return lay


# ---------------------------------------------------------------------------
# Goal: the skyline and the ice light up red in waves that roll left to right
# (like the arena's goal lights), the bridge's cable lights chase red, and the
# logo in the sky pulses. The waves are a dozen pre-built red layers, laid on
# with "lighter" - dark towers and ice go red, while the bright clock digits
# and numbers in front stay exactly as they are.
# ---------------------------------------------------------------------------
GOAL_RED = (255, 38, 22)
PULSE_STEPS = 6
WAVE_PHASES = 12           # pre-built steps of one wave
WAVE_PERIOD = 0.8          # seconds for a wave to roll past
WAVE_LENGTH = 150.0        # px between wave crests
GOAL_FADE_IN = 0.35
GOAL_FADE_OUT = 1.6
_wave_cache = {}

_goal_until = 0.0
_goal_total = GOAL_SECONDS
_last_us = {}
SHOWCASE_GOAL_GAP = 8.0       # previewing with the knob: seconds between demo goals


def _start_goal(now, seconds=GOAL_SECONDS):
    global _goal_until, _goal_total
    _goal_until, _goal_total = now + seconds, seconds


def _watch_score(now):
    """Start the celebration when the Flyers' score goes up (not on the first
    reading - a radio switched on mid-game shouldn't celebrate)."""
    g = _current_game(now)
    if g is None or g.get("us") is None:
        return
    if g.get("state") not in nhl.LIVE_STATES + nhl.FINAL_STATES:
        return
    prev = _last_us.get(g["id"])
    if prev is not None and g["us"] > prev:
        _start_goal(now)
    _last_us[g["id"]] = g["us"]


_BRIDGE_BOX = (300, 200, WIDTH, 262)       # the area the chase is drawn in (screen px)


def _draw_bridge_chase(frame, now):
    x0, y0, x1, y1 = _BRIDGE_BOX
    tile = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    path = _cable_path()[::3]
    n = len(path)
    head = (now * 0.9) % 1.0                 # a sweep a little over once a second
    for i, (x, y) in enumerate(path):
        dist = min(abs(i / n - head), 1 - abs(i / n - head))
        k = 0.35 + 0.65 * math.exp(-(dist * 9) ** 2)
        r = 1.0 + 0.5 * k
        d.ellipse([x - x0 - r, y - y0 - r, x - x0 + r, y - y0 + r], fill=GOAL_RED + (int(255 * k),))
    glow = tile.filter(ImageFilter.GaussianBlur(2.2))
    glow.putalpha(glow.split()[3].point(lambda v: min(255, v * 2)))
    frame.paste(glow, (x0, y0), glow)
    frame.paste(tile, (x0, y0), tile)


def _logo_pulses():
    """The logo's red goal-light glow at a few brightness steps (screen px)."""
    logo = nhl.team_logo()
    key = ("pulse", logo is not None)
    if key in _overlay_cache:
        return _overlay_cache[key]
    steps = []
    if logo is not None:
        x0, y0, x1, y1 = LOGO_BOX
        pad = 22
        im = _fit(logo, x1 - x0, y1 - y0)
        if LOGO_SPOT == "ice":
            im = im.resize((im.width, max(1, int(im.height * ICE_SQUASH))), Image.LANCZOS)
        box = Image.new("L", (x1 - x0 + pad * 2, y1 - y0 + pad * 2), 0)
        box.paste(im.split()[3], (pad + (x1 - x0 - im.width) // 2, pad + (y1 - y0 - im.height) // 2))
        glow = box.filter(ImageFilter.GaussianBlur(7)).point(lambda v: min(255, v * 3))
        for i in range(1, PULSE_STEPS + 1):
            t = Image.new("RGBA", box.size, GOAL_RED + (0,))
            t.putalpha(glow.point(lambda v, k=i / PULSE_STEPS: int(v * k)))
            steps.append(t)
    _overlay_cache[key] = steps
    return steps


def _goal_mask():
    """How strongly each pixel takes the red (0..1, screen px): the towers and
    the bridge fully, the boards and the ice a little less. Cached."""
    if "mask" in _wave_cache:
        return _wave_cache["mask"]
    S = SCALE
    m = Image.new("L", (SW, SH), 0)
    d = ImageDraw.Draw(m)
    crowns = []
    for name, cx, w, feet, dep in BUILDINGS:
        top = _top(feet)
        if name == "one_liberty":
            _liberty(d, cx, w, top, 255, crowns, gables=4, spire=9)
        elif name == "two_liberty":
            _liberty(d, cx, w, top, 255, crowns, gables=3, spire=4)
        else:
            _DRAWERS[name](d, cx, w, top, 255, crowns)
    _bridge(d, 235, True, _COLORS[True], None)
    _rect(d, 0, BOARD_TOP, WIDTH, ICE_TOP, 210)
    _rect(d, 0, ICE_TOP, WIDTH, HEIGHT, 165)
    small = np.asarray(m.reduce(S), dtype=np.float32) / 255.0
    rows = np.flatnonzero(small.max(axis=1) > 0.02)
    y0 = int(rows[0]) if rows.size else 0
    _wave_cache["mask"] = (y0, small[y0:])
    return _wave_cache["mask"]


def _wave_layer(i):
    """Red light for wave step i (RGB, black where there's no light)."""
    key = ("wave", i)
    if key in _wave_cache:
        return _wave_cache[key]
    y0, mask = _goal_mask()
    h, w = mask.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # crests roll left to right, leaning a little so they read as waves, not bars
    u = (xx + (h - yy) * 0.45) / WAVE_LENGTH - i / WAVE_PHASES
    crest = (0.5 + 0.5 * np.cos(u * 2 * math.pi)) ** 2
    k = mask * (0.34 + 0.66 * crest)
    rgb = (k[..., None] * np.array(GOAL_RED, dtype=np.float32)).clip(0, 255).astype(np.uint8)
    _wave_cache[key] = Image.fromarray(rgb, "RGB")
    return _wave_cache[key]


def _goal_envelope(left, total):
    """0..1: quick fade in at the start, a longer fade at the end."""
    gone = total - left
    k = min(1.0, gone / GOAL_FADE_IN) if GOAL_FADE_IN > 0 else 1.0
    if left < GOAL_FADE_OUT:
        k = min(k, max(0.0, left / GOAL_FADE_OUT))
    return k


def _draw_goal_waves(frame, now, level):
    y0, mask = _goal_mask()
    i = int((now / WAVE_PERIOD) % 1.0 * WAVE_PHASES) % WAVE_PHASES
    layer = _wave_layer(i)
    q = round(level * 8) / 8.0               # a few fade steps (keeps unchanged frames identical)
    if q <= 0:
        return
    if q < 1.0:
        g = _wave_cache.get(("gray", q))
        if g is None:
            g = _wave_cache[("gray", q)] = Image.new("RGB", layer.size, (int(255 * q),) * 3)
        layer = ImageChops.multiply(layer, g)
    box = (0, y0, WIDTH, y0 + layer.height)
    frame.paste(ImageChops.lighter(frame.crop(box), layer), box)


def _draw_logo_pulse(frame, now, night=False):
    steps = _logo_pulses()
    if not steps:
        return
    phase = (now * 1.5) % 1.0
    level = 1.0 - abs(phase * 2 - 1) ** 0.6
    i = int(round(level * PULSE_STEPS))
    if i > 0:
        t = steps[i - 1]
        frame.paste(t, (LOGO_BOX[0] - 22, LOGO_BOX[1] - 22), t)
        # the logo itself stays on top of its glow
        logo = nhl.team_logo()
        x0, y0, x1, y1 = LOGO_BOX
        im = _logo_small(logo, night)
        frame.paste(im, (x0 + (x1 - x0 - im.width) // 2, y0 + (y1 - y0 - im.height) // 2), im)


def _logo_small(logo, night=False):
    key = ("small", id(logo), bool(night))
    if key not in _overlay_cache:
        _overlay_cache[key] = _shaped_logo(logo, night)
    return _overlay_cache[key]


# ---------------------------------------------------------------------------
# Intermission: the ice resurfacer (a generic one - no brand on it, the team
# logo on its tank) is the countdown. It starts at the right edge when the
# period ends and reaches the left edge at puck drop, leaving glossy fresh ice
# behind it; the date line counts down the time too.
# ---------------------------------------------------------------------------
_RESURFACER_W, _RESURFACER_H = 60, 33


def _intermission_left(g, now):
    """Seconds of intermission left (the NHL's countdown, run on locally
    between polls), or None when it isn't intermission."""
    if not (g and g.get("intermission") and g.get("state") in nhl.LIVE_STATES):
        return None
    try:
        mm, ss = str(g.get("clock") or "").split(":")
        left = int(mm) * 60 + int(ss)
    except ValueError:
        return None
    return max(0.0, left - max(0.0, now - (g.get("updated") or now)))


def _get_resurfacer():
    """Side view facing left (it drives right to left), logo on the tank."""
    logo = nhl.team_logo()
    key = ("resurfacer", id(logo) if logo is not None else None)
    if key in _overlay_cache:
        return _overlay_cache[key]
    s = 4
    k = _RESURFACER_W / 36.0                      # drawn in 36-wide units, scaled up
    W, H = _RESURFACER_W, _RESURFACER_H
    im = Image.new("RGBA", (W * s, H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    OUT = (34, 28, 26, 255)
    WHITE = (240, 238, 234, 255)
    GREY = (150, 150, 152, 255)
    u = s * k

    def R(x0, y0, x1, y1, fill, r=0.0, ow=0.8):
        d.rounded_rectangle([x0 * u, y0 * u, x1 * u, y1 * u], radius=int(r * u), fill=fill,
                            outline=OUT, width=max(1, int(ow * u)))

    # drawn facing right, flipped at the end. Like the real machine: the big
    # snow tank up front, the driver sitting high behind it, the conditioner
    # dragging at the very back laying the new ice.
    R(0.3, 13.2, 5.5, 17.6, GREY, 0.8)                                  # conditioner (rear)
    R(2.0, 9.0, 34.0, 16.4, WHITE, 1.6)                                 # lower body
    R(13.0, 0.6, 33.4, 12.5, WHITE, 5.5)                                # snow tank (front)
    d.rectangle([13.5 * u, 9.6 * u, 32.9 * u, 11.8 * u], fill=WHITE)
    d.rectangle([2.6 * u, 11.2 * u, 33.4 * u, 12.8 * u], fill=ORANGE + (255,))
    d.rectangle([2.6 * u, 12.8 * u, 33.4 * u, 13.4 * u], fill=(20, 18, 18, 255))
    d.rounded_rectangle([4.6 * u, 5.4 * u, 11.4 * u, 9.4 * u], radius=int(1.0 * u), fill=(60, 58, 60, 255),
                        outline=OUT, width=max(1, int(0.5 * u)))       # seat housing
    d.ellipse([6.4 * u, 0.2 * u, 10.0 * u, 3.8 * u], fill=(214, 168, 132, 255), outline=OUT, width=max(1, int(0.5 * u)))
    d.rounded_rectangle([5.6 * u, 3.6 * u, 10.6 * u, 8.6 * u], radius=int(1.4 * u), fill=ORANGE + (255,),
                        outline=OUT, width=max(1, int(0.5 * u)))       # driver, orange jacket
    d.line([(10.4 * u, 5.4 * u), (12.6 * u, 7.2 * u)], fill=OUT, width=int(1.0 * u))   # the wheel
    R(33.2, 11.0, 35.6, 15.2, GREY, 0.7)                                # front bumper
    for wx in (9.0, 27.5):
        d.ellipse([(wx - 2.6) * u, (17.3 - 2.6) * u, (wx + 2.6) * u, (17.3 + 2.6) * u], fill=(22, 20, 20, 255))
        d.ellipse([(wx - 0.9) * u, (17.3 - 0.9) * u, (wx + 0.9) * u, (17.3 + 0.9) * u], fill=(120, 120, 124, 255))
    im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if logo is not None:
        # on the tank's side (after the flip, so the logo reads the right way)
        bw, bh = 16.5 * u, 8.6 * u
        lg = _fit(logo, int(bw), int(bh))
        cx, cy = (36 - 23.2) * u, 5.4 * u
        im.alpha_composite(lg, (int(cx - lg.width / 2), int(cy - lg.height / 2)))
    spr = im.resize((W, H), Image.LANCZOS)
    _overlay_cache[key] = spr
    return spr


class Resurfacer:
    """Where the resurfacer is (0 = just starting at the right edge, 1 = at
    the left edge: puck drop), and the glossy ice it leaves."""
    START_X = WIDTH - _RESURFACER_W - 2
    END_X = 2

    def __init__(self):
        self.ended_at = None           # when the last intermission finished (fresh ice fades)
        self.was_on = False
        self.preview_t0 = None

    def progress(self, now):
        g = _current_game(now)
        left = _intermission_left(g, now)
        if left is not None:
            total = max(INTERMISSION_SECONDS, left)
            return 1.0 - left / total
        if _theme_forced("flyers"):
            if self.preview_t0 is None:
                self.preview_t0 = now
            return ((now - self.preview_t0) % PREVIEW_INTERMISSION) / PREVIEW_INTERMISSION
        self.preview_t0 = None
        return None

    def draw(self, frame, night_mode, now):
        p = self.progress(now)
        if p is None:
            if self.was_on:
                self.ended_at = now
            self.was_on = False
        else:
            self.was_on = True
        # glossy fresh ice: behind it while it works, then fading after puck drop
        if p is not None:
            x = self.START_X + (self.END_X - self.START_X) * p
            gloss_from, fade = int(x + _RESURFACER_W - 6), 1.0
        elif self.ended_at is not None and now - self.ended_at < FRESH_ICE_FADE:
            x, gloss_from, fade = None, 0, 1.0 - (now - self.ended_at) / FRESH_ICE_FADE
        else:
            return
        if gloss_from < WIDTH and fade > 0.01:
            h = HEIGHT - ICE_TOP - 1
            sheen = Image.new("RGBA", (WIDTH - max(0, gloss_from), h),
                              ((88, 108, 126) if night_mode else (255, 255, 255)) + (int((90 if night_mode else 120) * fade),))
            frame.paste(sheen, (max(0, gloss_from), ICE_TOP + 1), sheen)
        if x is not None:
            spr = _get_resurfacer()
            frame.paste(spr, (int(round(x)), HEIGHT - _RESURFACER_H - 1), spr)


# ======================================================================
# How the radio uses this theme (the same hooks as every theme file - see
# themes/__init__.py).
# ======================================================================
NAME = "flyers"
ALWAYS_NIGHT = True      # game days always wear the night look (see radio.weather.is_night_mode)
active = gameday_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "goal"
BOOT_TOUCH_SECONDS = 1.3


def boot_touch(decor, at, night_mode):
    """The bridge lights chase red once (just the chase - no GOAL! line)."""
    decor.boot_chase_until = at + 1.2


class Decor:
    """Game-day animations: the intermission resurfacer and the goal."""

    def __init__(self):
        self.gust = Gust([("confetti", (247, 73, 2)), ("confetti", (24, 24, 26)), ("confetti", (250, 250, 246)), ("streamer", (247, 73, 2)), ("streamer", (24, 24, 26))])      # blows across the screen - and the one thing over album art
        self.resurfacer = Resurfacer()
        self.boot_chase_until = 0.0     # boot: the bridge lights chase red once
        self.warmed = False

    def busy(self):
        """The goal celebration needs full speed (the rest moves slowly)."""
        now = time.time()
        return now < _goal_until or now < self.boot_chase_until

    def showcase(self, now):
        """Previewing with the knob: a goal every so often while the
        resurfacer does its laps (the date line stays as it is)."""
        g = _current_game(now)
        if g is not None and g.get("us") is not None:
            return                    # a real game on: only real goals (no fake GOAL! on the date line)
        if now > _goal_until + SHOWCASE_GOAL_GAP:
            _start_goal(now)

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        if not self.warmed:
            # build the goal light's layers in the background now, so the first
            # goal of the night doesn't stutter while they're made
            self.warmed = True
            threading.Thread(target=lambda: [_wave_layer(i) for i in range(WAVE_PHASES)], daemon=True).start()
        _watch_score(now)
        self.resurfacer.draw(frame, night_mode, now)
        if now < _goal_until:
            _draw_goal_waves(frame, now, _goal_envelope(_goal_until - now, _goal_total))
            _draw_bridge_chase(frame, now)
            _draw_logo_pulse(frame, now, night_mode)
        elif now < self.boot_chase_until:
            _draw_bridge_chase(frame, now)
        self.gust.maybe_start(now)
        self.gust.draw(frame, night_mode, now)


STICK_DROP = 16          # how far below the other needles the stick sits (px) - keeps the knob clear of the number


def draw_pointer(poly, seg, circle):
    """A wooden hockey stick: white knob tape at the top, a black-taped blade
    lying flat on the scale. Shapes in pointer space: tip at (0, 0), pointing
    along +x (see radio.face.draw_pointer_marker).

    Sits STICK_DROP px lower than the other needles, with a shorter shaft,
    so the knob stays well under the scale number instead of covering it."""
    WOOD = (226, 186, 124)
    OUTLINE = (36, 24, 18)
    TAPE = (26, 22, 22)
    KNOB = (246, 242, 234)
    k = STICK_DROP
    shape = [(k - 28, -1.7), (k + 0.2, -1.7), (k + 1.1, -0.9), (k + 1.3, 12.6), (k + 0.7, 14.0), (k - 0.5, 14.5),
             (k - 1.5, 13.9), (k - 1.7, 3.0), (k - 2.7, 1.7), (k - 28, 1.7)]
    seg(shape + [shape[0]], OUTLINE, 2.0)
    poly(shape, WOOD)
    poly([(k - 1.7, 5.6), (k + 1.3, 5.6), (k + 1.3, 12.6), (k + 0.7, 14.0), (k - 0.5, 14.5), (k - 1.5, 13.9)], TAPE)
    poly([(k - 28, -1.8), (k - 22.5, -1.8), (k - 22.5, 1.8), (k - 28, 1.8)], KNOB)
    circle(k - 28.3, 0, 2.0, KNOB)
