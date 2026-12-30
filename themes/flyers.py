"""Flyers game day - the arena, from an upper-deck seat at center ice.

On a game day - from an hour before puck drop until two and a half hours after
the final horn - the face is the Flyers' building, drawn against photos of it:
two bowls with the suites and the ribbon boards between them, the Cup and
retired-number banners in the rafters, and the big center-hung scoreboard with
the clock on it, kept short so nearly all of the ice shows. (Until December
2026 it was the Philadelphia skyline.)

  Evening nobody's in an hour before; they come in bit by bit. The pre-game
          skate, the resurfacer, the lights down and flames as the teams come
          out, and everybody along the blue lines for the anthem. Afterwards the
          three stars, people leaving, and the ice cleaned in an empty building.
          (See _evening(); the slow parts hardly redraw.)
  Ice     while it's being played it's the real game (radio/gametape.py and
          radio/rink.py): every shot, faceoff, hit and whistle by the right side,
          from the right spot, as the TV gets to it, with the right number of
          men on. The skating in between is made up. If the NHL's play list
          stops coming the whole thing's made up, except the goals. Home side
          in its own colour, visitors in white.
  Board   the date line becomes the game: "4:08 PM - VS BOS" (when the puck
          really drops, not the listed time), then the live score and period, "INT 12:34" counting down the intermission, then
          the final. The panel over the clock has the shots and the time left
          in the period (PP or PK with it when somebody's in the box).
  Goal    held back by the goal delay (Settings in the app, 30 s to start) so
          it doesn't beat the TV - and the radio uses that wait to know what's
          coming. For the Flyers the building goes red in waves for about 14
          seconds, the crowd's up, and the line says GOAL!
  Break   the resurfacer laps the ice, outside in, leaving it shining. It starts
          when the period ends and pulls off as the puck drops.
  Logo    the real team logo (radio/nhl.py downloads it once): the two at
          center ice, one each side of the red line, and on the resurfacer.
          Nothing's there until it has.
  After   (off by default - set AFTERGLOW = True) the morning after a win, the
          look and the final score stay up until noon.

The pictures in flyers_assets/ are drawn by release/flyers_art/arena.py. The
data side lives in radio/nhl.py (schedule, live score, plays, three stars,
logo), polled by the network worker; nothing here touches the network.
"""

import collections
import datetime
import math
import os
import threading
import time
import traceback
import zlib

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from radio import gametape, nhl, rink
from radio.display import HEIGHT, SH, SW, WIDTH
from radio.gfx import FONT
from themes.gust import Gust
from themes.base import _theme_forced

GAMEDAY_MODE = "auto"          # "auto" (game days) | "on" (force) | "off"
AFTERGLOW = False              # True: after a win, keep the look (and the final score) until noon next day
AFTERGLOW_UNTIL_HOUR = 12
GOAL_SECONDS = 14.0            # how long the goal light show runs
SCORE_STALE = 240.0            # a live score this old (plus the goal delay) is marked as not updating
INTERMISSION_SECONDS = 18 * 60  # a regular-season intermission; the NHL's own countdown wins
FRESH_ICE_FADE = 180.0         # seconds for the glossy fresh ice to fade after puck drop
CLOCK_COASTS = 25.0            # how long the period clock runs on by itself between readings
PLAY_FPS, MACHINE_FPS = 10, 6  # frames a second for the game (as the now-playing screen), and for the resurfacer's slow laps

ORANGE = (247, 73, 2)
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flyers_assets")

LOOK = {
    "night": dict(bg=(12, 11, 16), glow=(26, 22, 26), text=(255, 104, 34), dim=(236, 150, 104)),
    "day": dict(bg=(236, 233, 228), glow=(250, 248, 244), text=(24, 20, 20), dim=(96, 84, 78),
                logo=(226, 74, 18)),
}

_overlay_cache = {}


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
    if nhl.theme_game(now) is not None:        # an hour before puck drop until a while after the horn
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


def _drop_at(g):
    """When the puck should drop on the TV: a while after the listed time (radio/nhl.py), and the TV's delay."""
    return nhl.puck_drop(g) + _goal_delay(time.time())


def _drop_time(g):
    return datetime.datetime.fromtimestamp(nhl.puck_drop(g) + 30).strftime("%I:%M %p").lstrip("0")          # (to the nearest minute)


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
                return (ng["start_local"].strftime("%a ").upper() + _drop_time(ng), vs)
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
    return (_drop_time(g), ("VS " if g.get("home") else "AT ") + (g.get("opponent") or "?"))


def _hardly_anybody_in():
    """Early on, and once most of them have gone home, the face itself is painted on the empty building,
    so a full house doesn't show for a moment as the look comes up or the radio's switched on. (Ice puts
    everyone where they belong on top of it, so nothing's seen to change - but painting the face afresh
    is slow, so it's done as the resurfacer comes out and nobody's skating.)"""
    now = time.time()
    g = _live_game(now)
    if g is None:
        return bool(_theme_forced(NAME))                     # the knob's preview starts with the doors opening
    if g.get("state") in nhl.FINAL_STATES:
        return now > (g.get("updated") or g["start_ts"] + nhl.GAME_LASTS) + CLEAN_FROM * 60
    return g.get("state") not in nhl.LIVE_STATES and now < _drop_at(g) + FLOOD * 60


def scene_key():
    """Anything that changes the painted background (face.py rebuilds it when
    this changes): the logo arriving, and the building filling up."""
    return nhl.team_logo() is not None, _hardly_anybody_in()


# ---------------------------------------------------------------------------
# The arena (2x layer, like every theme's scene)
# ---------------------------------------------------------------------------
CENTER_LOGO_FEET = 15.0        # how long each of the two logos at center ice is
CENTER_LOGO_AWAY = 7.6         # and how far its middle is from the red line
CENTER_LOGO_INK = 0.88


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


def _paint_logos(pic, logo):
    """The team logo at center ice, the way the building has it: two of them, one each side
    of the red line and each the right way up from its own end, so from this seat they're
    lying on their sides."""
    im = _warm(_fit(logo, 400, 400), True)
    im = im.crop(im.getchannel("A").getbbox() or (0, 0, im.width, im.height))      # the file has clear margins
    deep, wide = CENTER_LOGO_FEET, CENTER_LOGO_FEET * im.height / im.width
    top, bottom = rink.spot(0, deep / 2)[1], rink.spot(0, -deep / 2)[1]
    for side in (-1, 1):
        x0, _, _ = rink.spot(side * CENTER_LOGO_AWAY - wide / 2, 0)
        x1, _, _ = rink.spot(side * CENTER_LOGO_AWAY + wide / 2, 0)
        flat = im.transpose(Image.ROTATE_90 if side > 0 else Image.ROTATE_270)
        flat = flat.resize((max(1, round((x1 - x0) * 2)), max(1, round((bottom - top) * 2))), Image.LANCZOS)
        flat.putalpha(flat.getchannel("A").point(lambda v: int(v * CENTER_LOGO_INK)))
        pic.paste(flat, (round(x0 * 2), round(top * 2)), flat)


def _picture(name):
    with Image.open(os.path.join(ASSETS, name)) as im:
        pic = im.convert("RGB")
    if pic.size != (SW, SH):
        raise ValueError(f"{name} is the wrong size")
    logo = nhl.team_logo()
    if logo is not None:
        try:
            _paint_logos(pic, logo)
        except Exception as e:
            print(f"Couldn't paint the logos: {e}")
    return pic


def scene(night_mode):
    return _picture("arena_empty.png" if _hardly_anybody_in() else "arena.png").convert("RGBA")


# ---------------------------------------------------------------------------
# The goal light: red waves through the building
# ---------------------------------------------------------------------------
GOAL_RED = (255, 38, 22)
WAVE_PHASES = 12           # pre-built steps of one wave
WAVE_PERIOD = 0.8          # seconds for a wave to roll past
WAVE_LENGTH = 150.0        # px between wave crests
GOAL_FADE_IN = 0.35
GOAL_FADE_OUT = 1.6
JUMP_EVERY = 0.24          # how fast the crowd's up and down
# the scoreboard hangs in front of everything on the ice behind it
BOARD = [[(96, 62), (113, 55), (367, 55), (384, 62), (384, 203), (367, 214), (113, 214), (96, 203)],
         [(131, 29), (349, 29), (349, 57), (131, 57)]]
_wave_cache = {}

_goal_until = 0.0
_goal_total = GOAL_SECONDS
_last_score = {}


def _start_goal(now, seconds=GOAL_SECONDS):
    global _goal_until, _goal_total
    _goal_until, _goal_total = now + seconds, seconds


def _new_goals(now):
    """Goals since the last look at the (delayed) score: (the Flyers', theirs).
    Not on the first reading - a radio switched on mid-game shouldn't celebrate."""
    g = _current_game(now)
    if g is None or g.get("us") is None or g.get("them") is None or g.get("state") not in nhl.LIVE_STATES + nhl.FINAL_STATES:
        return 0, 0
    prev, new = _last_score.get(g["id"]), (g["us"], g["them"])
    _last_score[g["id"]] = new
    return (0, 0) if prev is None else (max(0, new[0] - prev[0]), max(0, new[1] - prev[1]))


def _goals_on_the_way(now):
    """Goals the NHL has already told us about that the goal delay is still
    holding back: [(when it's due, 0 Flyers / 1 them, a name for it)]."""
    delay, out = _goal_delay(now), []
    for (_, _, a), (seen, _, b) in zip(_history, _history[1:]):
        for team, k in enumerate(("us", "them")):
            if a.get(k) is not None and b.get(k) is not None and b[k] > a[k]:
                out.append((seen + delay, team, (b.get("id"), k, b[k])))
    return out


def _goal_envelope(left, total):
    """0..1: quick fade in at the start, a longer fade at the end."""
    gone = total - left
    k = min(1.0, gone / GOAL_FADE_IN) if GOAL_FADE_IN > 0 else 1.0
    if left < GOAL_FADE_OUT:
        k = min(k, max(0.0, left / GOAL_FADE_OUT))
    return k


def _board_mask():
    if "board" not in _wave_cache:
        m = Image.new("L", (WIDTH * 2, HEIGHT * 2), 0)
        d = ImageDraw.Draw(m)
        for shape in BOARD:
            d.polygon([(x * 2, y * 2) for x, y in shape], fill=255)
        _wave_cache["board"] = m.reduce(2)
    return _wave_cache["board"]


def _wave_mask():
    """How strongly each pixel takes the red: the crowd fully, the ice and the roof less, the scoreboard not at all."""
    if "mask" not in _wave_cache:
        m = np.ones((HEIGHT, WIDTH), dtype=np.float32)
        m[:28] = 0.35
        ice = Image.new("L", (WIDTH, HEIGHT), 0)
        ImageDraw.Draw(ice).polygon([rink.spot(*p)[:2] for p in rink._lap(0.01)], fill=255)
        m[np.asarray(ice) > 0] = 0.38
        _wave_cache["mask"] = m * (1.0 - np.asarray(_board_mask(), dtype=np.float32) / 255.0)
    return _wave_cache["mask"]


def _wave_layer(i):
    """Red light for wave step i (RGB, black where there's no light)."""
    key = ("wave", i)
    if key not in _wave_cache:
        yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        u = (np.abs(xx - WIDTH / 2) + (HEIGHT - yy) * 0.45) / WAVE_LENGTH - i / WAVE_PHASES
        k = _wave_mask() * (0.30 + 0.70 * (0.5 + 0.5 * np.cos(u * 2 * math.pi)) ** 2)
        _wave_cache[key] = Image.fromarray((k[..., None] * np.array(GOAL_RED, dtype=np.float32)).clip(0, 255).astype(np.uint8), "RGB")
    return _wave_cache[key]


def _goal_light(now, level):
    """The red light over the whole screen right now, or None."""
    q = round(level * 8) / 8.0               # a few fade steps
    if q <= 0:
        return None
    layer = _wave_layer(int((now / WAVE_PERIOD) % 1.0 * WAVE_PHASES) % WAVE_PHASES)
    if q < 1.0:
        layer = ImageChops.multiply(layer, Image.new("RGB", layer.size, (int(255 * q),) * 3))
    return layer


# ---------------------------------------------------------------------------
# Flames off the bottom corners of the scoreboard as the game starts, the way
# they bring the team out in the building
# ---------------------------------------------------------------------------
FLAME_BURSTS = ((0.0, 0.8), (1.0, 0.8), (2.0, 1.2))        # when each one goes up, and how long it's there
FLAME_STEPS, FLAME_W, FLAME_H = 8, 84, 98
FLAME_AT = (30, 113)                                       # where the left one's picture goes
FLAME_JETS = ((72.5, 0.12), (68.5, 0.56))                  # where across it each jet comes out, and its lean


def _flame_picture(i, right):
    """Step i of a burst: light to add to the screen, black where there isn't any."""
    key = ("flame", i, right)
    if key not in _wave_cache:
        if right:
            _wave_cache[key] = _flame_picture(i, False).transpose(Image.FLIP_LEFT_RIGHT)
            return _wave_cache[key]
        k, p, rng = 3, (i + 0.5) / FLAME_STEPS, np.random.RandomState(20 + i)
        reach = math.sin(min(1.0, p * 2.4) * math.pi / 2)
        gone = max(0.0, (p - 0.5) / 0.5)                    # then it's cut off at the bottom and what's left floats up
        im = Image.new("RGB", (FLAME_W * k, FLAME_H * k), 0)
        d = ImageDraw.Draw(im)
        blobs = []
        for x, lean in FLAME_JETS:
            for j in range(18):
                t = j / 17.0
                if t < gone * 0.8:
                    continue
                up = (t * 62 + gone * 12) * reach
                r = (2.0 + 8.5 * math.sin(min(1.0, t * 1.15) * math.pi) ** 0.7) * (0.55 + 0.45 * reach) * (1 - 0.45 * gone)
                blobs.append((x - math.sin(lean) * up + rng.uniform(-2.6, 2.6) * t, FLAME_H - 6 - math.cos(lean) * up + rng.uniform(-2, 2) * t, r * rng.uniform(0.82, 1.15), t))
        for size, colour in ((1.25, (204, 54, 8)), (0.92, (255, 124, 30)), (0.5, (255, 204, 180))):
            for x, y, r, t in blobs:
                if size > 0.6 or t < 0.8:
                    d.ellipse([(x - r * size) * k, (y - r * size) * k, (x + r * size) * k, (y + r * size) * k], fill=colour)
        im = im.filter(ImageFilter.GaussianBlur(1.3 * k)).reduce(k)
        halo = Image.new("RGB", (FLAME_W // 4, FLAME_H // 4), 0)
        ImageDraw.Draw(halo).ellipse([5, 5, FLAME_W // 4 - 6, FLAME_H // 4 - 4], fill=tuple(int(v * reach * (1 - 0.7 * gone)) for v in (120, 46, 10)))
        halo = halo.filter(ImageFilter.GaussianBlur(3)).resize(im.size, Image.BICUBIC)
        _wave_cache[key] = ImageChops.multiply(ImageChops.add(im, halo), Image.new("RGB", im.size, (int(255 * (1 - 0.35 * gone)),) * 3))
    return _wave_cache[key]


def _draw_flames(frame, age):
    for start, secs in FLAME_BURSTS:
        if 0 <= age - start < secs:
            i = min(FLAME_STEPS - 1, int((age - start) / secs * FLAME_STEPS))
            for right in (False, True):
                x, y = WIDTH - FLAME_AT[0] - FLAME_W if right else FLAME_AT[0], FLAME_AT[1]
                box = (x, y, x + FLAME_W, y + FLAME_H)
                frame.paste(ImageChops.add(frame.crop(box), _flame_picture(i, right)), box)


# ---------------------------------------------------------------------------
# Intermission: the ice resurfacer (a generic one - no brand on it, the team
# logo on its tank) is the countdown.
# ---------------------------------------------------------------------------
_RESURFACER_W, _RESURFACER_H = 60, 33
MACHINE_FEET = 18.5            # its length on the ice (a real one's 14 - it's drawn a little big, like the players)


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


def _machine_picture(width, height, right):
    key = ("machine", width, height, right, nhl.team_logo() is not None)
    if key not in _overlay_cache:
        im = _get_resurfacer().resize((width, height), Image.LANCZOS)
        if right:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        _overlay_cache[key] = im
    return _overlay_cache[key]


# ---------------------------------------------------------------------------
# The panel over the clock: time left in the period, and shots
# ---------------------------------------------------------------------------
PANEL = (136, 33, 344, 52)
PANEL_PT = 16
PANEL_COLOUR = (255, 158, 92)


def _panel_picture(left, right, bright=1.0):
    """Two short pieces of text, one at each end of the panel (or one in the middle)."""
    key = ("panel", left, right, bright)
    old = _overlay_cache.get("panel")
    if old is not None and old[0] == key:
        return old[1]
    k, w, h = 4, PANEL[2] - PANEL[0], PANEL[3] - PANEL[1]
    font = _overlay_cache.get("panel font")
    if font is None:
        font = _overlay_cache["panel font"] = ImageFont.truetype(FONT, PANEL_PT * k)
    m = Image.new("L", (w * k, h * k), 0)
    d = ImageDraw.Draw(m)
    if left and right:
        need, room = d.textlength(left, font=font) + d.textlength(right, font=font), (w - 18 - 12) * k
        if need > room:                                  # a long name: both a little smaller
            font = ImageFont.truetype(FONT, int(PANEL_PT * k * room / need))
        d.text((9 * k, h * k / 2), left, font=font, fill=255, anchor="lm", stroke_width=1)
        d.text(((w - 9) * k, h * k / 2), right, font=font, fill=255, anchor="rm", stroke_width=1)
    else:
        d.text((w * k / 2, h * k / 2), left or right, font=font, fill=255, anchor="mm", stroke_width=1)
    m = m.reduce(k)
    glow = m.filter(ImageFilter.GaussianBlur(2.2)).point([min(255, int(v * 0.55 * bright)) for v in range(256)])
    _overlay_cache["panel"] = (key, (m.point([int(v * bright) for v in range(256)]), glow))
    return _overlay_cache["panel"][1]


def _clock_left(g, now):
    """The period clock as text, run on between readings, or None if it isn't known."""
    if g.get("source") == "backup" or g.get("intermission") or g.get("period_type") == "SO":
        return None
    try:
        mm, ss = str(g.get("clock") or "").split(":")
        left = int(mm) * 60 + int(ss)
    except ValueError:
        return None
    gone = now - _goal_delay(now) - (g.get("updated") or now)
    if g.get("clock_running"):
        left -= max(0.0, min(CLOCK_COASTS, gone))
    left = int(max(0, left))
    return "%d:%02d" % (left // 60, left % 60)


def _waiting_for_puck(g):
    """The NHL calls it live, but the clock hasn't moved: they're still on the anthem."""
    return (g.get("state") in nhl.LIVE_STATES and (g.get("period") or 1) == 1 and not g.get("clock_running")
            and not g.get("intermission") and g.get("clock") in (None, "20:00") and not g.get("shots_us") and not g.get("shots_them"))


def _panel_text(g, now):
    """What the panel says about a real game: (left, right)."""
    if g is None:
        return "", ""
    shots = "SHOTS %d-%d" % (g["shots_us"], g["shots_them"]) if g.get("shots_us") is not None and g.get("shots_them") is not None else ""
    state = g.get("state")
    if state in nhl.FINAL_STATES:
        won = (g.get("us") or 0) > (g.get("them") or 0)
        return ("FLYERS WIN" if won and nhl.TEAM == "PHI" else "FINAL"), shots
    if state in nhl.LIVE_STATES and not _waiting_for_puck(g):
        if now - (g.get("updated") or now) > SCORE_STALE:
            return "", ""
        return shots, _clock_left(g, now) or ("SHOOTOUT" if g.get("period_type") == "SO" else "")
    left = int(_drop_at(g) - now)
    if left <= 0:
        return "PUCK DROP", ""
    return "PUCK DROP", ("%d:%02d:%02d" % (left // 3600, left // 60 % 60, left % 60) if left >= 3600 else "%d:%02d" % (left // 60, left % 60))


# ---------------------------------------------------------------------------
# Everything on the ice, laid under the face's own numbers
# ---------------------------------------------------------------------------
TOP = 200                      # the first row anything on the ice reaches


# ---------------------------------------------------------------------------
# The evening, from the doors opening to the lights-out
# ---------------------------------------------------------------------------
# Before it, in minutes from when the puck should drop
DOORS, SKATE, FLOOD, READY, INTRO = -60, -36, -19, -8, -5.5
INTRO_SECONDS, ANTHEM_SECONDS = 40.0, 150.0
# After it, in minutes from the final horn
FULL_UNTIL, CLEAN_FROM, CLEAN_TO, GONE_BY = 3, 14, 26, 28
STAR_SECONDS = 9.0             # each of the three stars' turn on the ice
CROWD_STEPS = 120              # how finely the building fills and empties
ORDINAL = {1: "1ST", 2: "2ND", 3: "3RD"}
AWAY = 5.0                     # not drawn for this many seconds: the screen's been on something else

# scene   doors (nobody on the ice) / warm / flood / intro / anthem / set (waiting for the puck) / play / break / won / stars
# through how far along it is, 0 to 1 (the resurfacer's laps, a star's turn)
# text    the panel's two halves
# crowd   how full the building is, 0 to 1
# fresh   the ice has just been done
# star    whose turn it is: (0 us / 1 them, a goalie or not)
Evening = collections.namedtuple("Evening", "scene through text crowd fresh star", defaults=(None, ("", ""), 1.0, False, None))
FAST = ("warm", "intro", "play", "won", "stars")           # the scenes with skaters in them

# Previewing with the knob on a quiet day, the whole evening goes by in a couple of minutes
PREVIEW = (("doors", 9.0), ("warm", 8.0), ("flood", 9.0), ("intro", 8.0), ("anthem", 6.0), ("play", 40.0), ("break", 12.0), ("won", 6.0), ("stars", 27.0), ("after", 16.0))
PREVIEW_GOAL = 28.0            # seconds into the preview's play


def _filling(minutes):
    """How full it is this many minutes from the puck dropping (minus: before it)."""
    return max(0.0, min(1.0, (minutes - DOORS) / float(INTRO - DOORS))) ** 1.7


def _emptying(minutes, won):
    """...and this long after the horn. After a loss they don't hang about."""
    start = FULL_UNTIL if won else 0.5
    return (1.0 - max(0.0, min(1.0, (minutes - start) / (GONE_BY - start)))) ** 1.8


class Ice:
    """The rink with whatever's on it. The face is taken apart once each time it
    changes - its numbers, needle and name go back on top - so the players pass
    behind the scale and it's always readable."""

    def __init__(self):
        self.ready = False
        self.face_key = None
        self.building = None
        self.crowd = self.last_still = None

    def _build(self, had_logo):
        """The bare building, off the drawing loop: at rest and with the crowd up."""
        try:
            from radio import face
            from radio.gfx import draw_linen_texture
            out = []
            for name in ("arena.png", "arena_up.png", "arena_empty.png"):
                pic = draw_linen_texture(_picture(name), opacity=22)
                out.append(face.apply_edge_light(pic.reduce(2), 1.0))
            moved = ImageChops.difference(out[0], out[1]).convert("L").point(lambda v: 255 if v > 3 else 0)
            m = np.array(moved)
            m[np.asarray(_board_mask()) > 0] = 0
            self.rest, self.up, self.empty = out
            self.jump = Image.fromarray(m).filter(ImageFilter.MaxFilter(3))
            self.board = _board_mask().crop((0, TOP, WIDTH, HEIGHT))
            with Image.open(os.path.join(ASSETS, "crowd.png")) as im:
                line = im.convert("L")               # everyone's place in the line at the doors
            r, g, b = ImageChops.difference(self.rest, self.empty).split()
            seen = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > 1 else 0)
            self.line = Image.composite(line, Image.new("L", line.size), seen)
            self.crowd = self.last_still = None
            _house_lights()
            self.had_logo, self.face_key = had_logo, None
            _wave_mask()
            for i in range(WAVE_PHASES):
                _wave_layer(i)
                time.sleep(0.02)
            for i in range(FLAME_STEPS):
                _flame_picture(i, True)
                time.sleep(0.02)
            self.ready = True
        except Exception:
            print(f"Couldn't get the ice ready:\n{traceback.format_exc(limit=4)}")
        finally:
            self.building = None

    def get_ready(self):
        logo = nhl.team_logo() is not None
        if (not self.ready or self.had_logo != logo) and self.building is None:
            self.building = threading.Thread(target=self._build, args=(logo,), daemon=True, name="flyers-ice")
            self.building.start()
        return self.ready

    def _take_apart(self, face):
        """What the face puts over the bare ice (see themes.daytona._face_over)."""
        from themes.daytona import _face_over
        self.on_empty, self.crowd = _hardly_anybody_in(), None         # which picture it's on
        bare = np.asarray((self.empty if self.on_empty else self.rest).crop((0, TOP, WIDTH, HEIGHT)))
        # the dial's lamp may be a hair up or down: match it, or the whole rink would count as "different"
        a, b = float(face[96:, 150:200].mean()), float(bare[96:, 150:200].mean())
        k = a / b if b > 1 and 0.6 < a / b < 1.2 else 1.0
        dim = [min(255, int(v * k + 0.5)) for v in range(256)] * 3
        self.dim = None if abs(k - 1) < 0.004 else dim
        self.base = Image.fromarray(bare) if self.dim is None else Image.fromarray(bare).point(dim)
        self.over = _face_over(face, np.asarray(self.base, dtype=np.int16))

    def _seat(self, crowd):
        """Put this many people in (0 to CROWD_STEPS): work out what has to go over the picture the face is on."""
        cut = crowd * 255 // CROWD_STEPS
        here = self.line.point(lambda v: 255 if 0 < v <= cut else 0)
        gone = self.line.point(lambda v: 255 if v > cut else 0)
        over, where = (self.rest, here) if self.on_empty else (self.empty, gone)
        parts = (0, 0, WIDTH, TOP), (0, TOP, WIDTH, HEIGHT)
        lit = (lambda im: im) if self.dim is None else (lambda im: im.point(self.dim))
        self.crowd = crowd
        self.seats = [(lit(over.crop(b)), where.crop(b)) for b in parts] if where.getbbox() else None
        up = ImageChops.subtract(self.jump, gone)
        self.jumping = [(lit(self.up.crop(b)), up.crop(b)) for b in parts]

    def draw(self, frame, paint, light=None, jump=False, crowd=CROWD_STEPS, lamps=None, still=None):
        """paint(picture) puts things on the ice (its rows start at TOP). lamps: the house lights,
        as something to multiply the screen by, or None for all of them on. still: a name for the
        picture when nothing's moving in it, so the same one can go up again for next to nothing."""
        upper, box = (0, 0, WIDTH, TOP), (0, TOP, WIDTH, HEIGHT)
        face = np.asarray(frame.crop(box))
        key = zlib.crc32(face[::3].tobytes())
        if key != self.face_key:
            self._take_apart(face)
            self.face_key = key
        if crowd != self.crowd:
            self._seat(crowd)
        if self.seats is not None:
            frame.paste(self.seats[0][0], (0, 0), self.seats[0][1])
        still = still and (still, key, crowd)
        if still and self.last_still and self.last_still[0] == still:
            if lamps is not None:
                frame.paste(ImageChops.multiply(frame.crop(upper), lamps.crop(upper)), (0, 0))
            frame.paste(self.last_still[1], (0, TOP))
            return
        pic = self.base.copy()
        if self.seats is not None:
            pic.paste(self.seats[1][0], (0, 0), self.seats[1][1])
        if jump:
            frame.paste(self.jumping[0][0], (0, 0), self.jumping[0][1])
            pic.paste(self.jumping[1][0], (0, 0), self.jumping[1][1])
        if light is not None:
            pic = ImageChops.lighter(pic, light.crop(box))
            frame.paste(ImageChops.lighter(frame.crop(upper), light.crop(upper)), (0, 0))
        paint(pic)
        if lamps is not None:
            pic = ImageChops.multiply(pic, lamps.crop(box))
            frame.paste(ImageChops.multiply(frame.crop(upper), lamps.crop(upper)), (0, 0))
        pic.paste(self.base, (0, 0), self.board)              # the scoreboard's in front
        flat = np.array(pic).reshape(-1, 3)
        hard, colour, soft, add, mul = self.over
        flat[soft] = np.clip((add + mul * flat[soft]) >> 8, 0, 255)
        flat[hard] = colour
        done = Image.fromarray(flat.reshape(HEIGHT - TOP, WIDTH, 3))
        frame.paste(done, (0, TOP))
        self.last_still = (still, done) if still else None


def _house_lights():
    """The building with the lights down (L, to multiply by): the scoreboard and ON AIR stay lit."""
    if "house" not in _wave_cache:
        m = np.full((HEIGHT, WIDTH), 96, dtype=np.uint8)
        m[:28] = 170
        ice = Image.new("L", (WIDTH, HEIGHT), 0)
        ImageDraw.Draw(ice).polygon([rink.spot(*p)[:2] for p in rink._lap(0.01)], fill=255)
        m[np.asarray(ice) > 0] = 104
        sign = Image.new("L", (WIDTH, HEIGHT), 0)
        ImageDraw.Draw(sign).rounded_rectangle([402, 23, 455, 39], radius=8, fill=255)
        m = np.maximum(m, np.asarray(sign.filter(ImageFilter.GaussianBlur(3.5)).point(lambda v: min(255, v * 5 // 4))))
        m[np.asarray(_board_mask()) > 0] = 255
        _wave_cache["house"] = Image.fromarray(m)
    return _wave_cache["house"]


def _spotlights(spots):
    """The lights down but for these: [(x, y, how far across)], in feet on the ice."""
    m = _house_lights().copy()
    for x, y, across in spots:
        sx, sy, px = rink.spot(x, y)
        w = max(16, int(across * px / 8) * 8)
        key = ("spot", w)
        if key not in _wave_cache:
            t = Image.new("L", (w // 2 + 8, w // 3 + 8), 0)
            ImageDraw.Draw(t).ellipse([4, 4, w // 2 + 3, w // 3 + 3], fill=255)
            _wave_cache[key] = t.filter(ImageFilter.GaussianBlur(2)).resize((w + 16, int((w // 3 + 8) * 1.24)), Image.BICUBIC)
        t = _wave_cache[key]
        box = (int(sx - t.width / 2), int(sy - t.height / 2))
        box += (box[0] + t.width, box[1] + t.height)
        m.paste(ImageChops.lighter(m.crop(box), t), box)
    m.paste(255, (0, 0), _board_mask())
    return Image.merge("RGB", (m, m, m))


# ======================================================================
# How the radio uses this theme (the same hooks as every theme file - see
# themes/__init__.py).
# ======================================================================
NAME = "flyers"
ALWAYS_NIGHT = True      # game days always wear the night look (see radio.weather.is_night_mode)
NO_WEATHER = True        # it doesn't rain or snow in the building (see main.py)
active = gameday_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "goal"
BOOT_TOUCH_SECONDS = 1.3


def boot_touch(decor, at, night_mode):
    """The goal lights flash once (no GOAL! line)."""
    decor.lamps_until = at + 1.2


def _light_goal_lamp(frame, end, top=0):
    """A red goal light, up on the glass behind a net (end: -1 left, 1 right)."""
    key = "goal lamp"
    if key not in _overlay_cache:
        t = Image.new("RGB", (84, 60), 0)
        d = ImageDraw.Draw(t)
        d.ellipse([29, 17, 55, 43], fill=(255, 30, 20))
        t = t.filter(ImageFilter.GaussianBlur(8))
        ImageDraw.Draw(t).ellipse([39, 27, 45, 33], fill=(255, 130, 96))
        _overlay_cache[key] = t
    t = _overlay_cache[key]
    x, y, _ = rink.spot(end * 103, 0, 10)
    x, y = int(x) - 42, int(y) - 30 - top
    box = (x, max(0, y), x + 84, y + 60)
    frame.paste(ImageChops.lighter(frame.crop(box), t.crop((0, max(0, -y), 84, 60))), box)


class Decor:
    """Game day: the building through the evening, the teams, the goal, the resurfacer and the panel over the clock."""

    def __init__(self):
        self.gust = Gust([("confetti", (247, 73, 2)), ("confetti", (24, 24, 26)), ("confetti", (250, 250, 246)), ("streamer", (247, 73, 2)), ("streamer", (24, 24, 26))])      # blows across the screen - and the one thing over album art
        self.ice = Ice()
        self.game = rink.Game()
        self.tape = gametape.Tape()     # the real game, lined up with the TV
        self.kits = self.kits_for = None
        self.lamps_until = 0.0          # boot: the goal lights flash once
        self.last = 0.0                 # when the ice was last drawn
        self.preview_t0 = None
        self.break_over = None          # when the last intermission finished (the fresh ice fades)
        self.flames_at = None           # when the flames went up
        self.over_for = self.over_at = self.bows_at = None      # which game's finished, when, and when the three stars started
        self.scene = None

    def busy(self):
        """The goal celebration needs full speed (the rest moves slowly)."""
        now = time.time()
        return now < _goal_until or now < self.lamps_until

    def _skating(self):
        return self.scene in FAST or self.scene in ("anthem", "set") and not self.game.still()

    def fps(self):
        if self._skating():
            return PLAY_FPS
        return (PLAY_FPS if self.preview_t0 is not None else MACHINE_FPS) if self.scene in ("break", "flood") else 0

    def hold_face(self):
        """While they skate the main loop keeps the face it already built, but for real
        changes (the minute, the score) - rebuilding it is what would make them hitch."""
        return self._skating()

    def _dress(self, us, them, home):
        if self.kits_for != (us, them, home):
            self.kits_for = (us, them, home)
            self.kits = (rink.sweater(us, home), rink.sweater(them, not home))
            threading.Thread(target=rink.warm_up_pictures, args=(self.kits, lambda: time.sleep(0.02)), daemon=True, name="sweaters").start()

    # -- what's going on -------------------------------------------------
    def _evening(self, now, g):
        if _theme_forced(NAME) and nhl.theme_game(now) is None:          # picked with the knob, and it isn't game time
            return self._preview(now)
        self.preview_t0 = None
        if g is None:
            return Evening("play")
        text = _panel_text(g, now)
        if g.get("state") in nhl.FINAL_STATES:
            return self._afterwards(now, g, text)
        if g.get("state") in nhl.LIVE_STATES and not _waiting_for_puck(g):
            left = _intermission_left(g, now)
            if left is not None:
                return Evening("break", 1.0 - left / max(INTERMISSION_SECONDS, left), text)
            return Evening("play", None, text)
        m = (now - _drop_at(g)) / 60.0
        crowd = _filling(m)
        if m < SKATE:
            return Evening("doors", None, text, crowd)
        if m < FLOOD:
            return Evening("warm", None, text, crowd)
        if m < READY:
            return Evening("flood", (m - FLOOD) / float(READY - FLOOD), text, crowd)
        s = (m - INTRO) * 60
        if s < 0:
            return Evening("doors", None, text, crowd, True)
        if s < INTRO_SECONDS:
            return Evening("intro", s / INTRO_SECONDS, ("LET'S GO FLYERS" if nhl.TEAM == "PHI" else "HERE THEY COME", ""), crowd, True)
        if s < INTRO_SECONDS + ANTHEM_SECONDS:
            return Evening("anthem", None, ("NATIONAL ANTHEM", ""), crowd, True)
        return Evening("set", None, text, crowd, True)

    def _afterwards(self, now, g, text):
        won = (g.get("us") or 0) > (g.get("them") or 0)
        if self.over_for != g["id"]:                    # just now - or, if the radio's only just come on, when it was
            self.over_for, self.bows_at = g["id"], None
            saw_it = self.scene in ("play", "break") and now - self.last < AWAY
            self.over_at = now if saw_it else g.get("updated") or g["start_ts"] + nhl.GAME_LASTS
        gone = now - self.over_at
        m, stars = gone / 60.0, nhl.stars(g["id"])
        crowd = _emptying(m, won)
        if self.bows_at is None and stars and (40 if won else 12) < gone < 1200:
            self.bows_at = now
        if self.bows_at is not None and now - self.bows_at < len(stars) * STAR_SECONDS:
            turn = (now - self.bows_at) / STAR_SECONDS
            which, name, *who = stars[len(stars) - 1 - int(turn)]                # third, second, first
            return Evening("stars", turn % 1.0, (f"{ORDINAL.get(which, '')} STAR", name), crowd, False, who)
        part = int(now) % 24                             # and their names again now and then
        if part >= 12 and self.bows_at is not None and stars:
            which, name = stars[min(len(stars) - 1, (part - 12) // 4)][:2]
            text = f"{ORDINAL.get(which, '')} STAR", name
        if won and gone < 150:
            return Evening("won", None, text, crowd)
        if CLEAN_FROM <= m < CLEAN_TO:
            return Evening("flood", (m - CLEAN_FROM) / float(CLEAN_TO - CLEAN_FROM), text, crowd)
        return Evening("doors", None, text, crowd, m >= CLEAN_TO)

    def _preview(self, now):
        """The whole evening in a couple of minutes, with made-up numbers."""
        if self.preview_t0 is None or now - self.last > AWAY:
            self.preview_t0 = now
        whole = sum(s for _, s in PREVIEW)
        t = (now - self.preview_t0) % whole
        for name, secs in PREVIEW:
            if t < secs:
                break
            t -= secs
        u = t / secs
        if name == "doors":
            return Evening("doors", None, ("PREVIEW", ""), u * 0.45)
        if name == "warm":
            return Evening("warm", None, ("PREVIEW", ""), 0.45 + u * 0.3)
        if name == "flood":
            return Evening("flood", u, ("PREVIEW", ""), 0.75 + u * 0.25)
        if name == "intro":
            return Evening("intro", u, ("LET'S GO FLYERS", ""), 1.0, True)
        if name == "anthem":
            return Evening("anthem", None, ("NATIONAL ANTHEM", ""), 1.0, True)
        if name == "play":
            to_go = PREVIEW_GOAL - t
            self.game.goals_coming([(self.game.t + to_go, 0, ("preview", self.preview_t0, int((now - self.preview_t0) // whole)))] if to_go > -1 else [])
            if -0.5 < to_go <= 0 and now > _goal_until:
                _start_goal(now, 9.0)
            left = int(522 - t)
            return Evening("play", None, ("SHOTS 24-19", "%d:%02d" % (left // 60, left % 60)))
        if name == "stars":
            turn = t / STAR_SECONDS
            return Evening("stars", turn % 1.0, (f"{ORDINAL[3 - min(2, int(turn))]} STAR", ""), 1.0, False, ((0, True), (1, False), (0, False))[min(2, int(turn))])
        if name == "after":
            return Evening("flood", u, ("FLYERS WIN", "SHOTS 31-27"), (1.0 - min(1.0, u * 1.15)) ** 1.4)
        return Evening(name, u, ("FLYERS WIN", "SHOTS 31-27") if name == "won" else ("SHOTS 26-19", ""))

    @staticmethod
    def _way(g):
        """Which net we're shooting at, going by the building and the period (see radio/nhl.py)."""
        if g is None:
            return 1
        live = g.get("state") in nhl.LIVE_STATES and not _waiting_for_puck(g)
        period = (g.get("period") or 1) + (1 if g.get("intermission") else 0) if live or g.get("state") in nhl.FINAL_STATES else 1
        return nhl.way(g, period)

    def _follow(self, now, g, ours, theirs):
        """The game as it's being played: the real plays when there's a list of them, else made up but for the goals.
        Says what the panel should, if the list knows better."""
        game, goals = self.game, _goals_on_the_way(now)
        look = None
        if g is not None and g.get("source") != "backup" and g.get("period_type") != "SO":
            look = self.tape.look(now, _goal_delay(now), g["id"], goals)
        if look is not None:
            game.ends(look.way)
            game.follow([(game.t + when - now, play) for when, play in look.script], look.up, look.running)
        else:
            game.follow(None)
            game.goals_coming([(game.t + due - now, team, name) for due, team, name in goals])
            game.ends(self._way(g))
        for team, n in enumerate((ours, theirs)):
            if n and not (game.scored and game.scored[1] == team) and not (game.flight and game.flight[4] == "goal"):
                game.goal_now(team)
        if look is None:
            return None
        us, we_have_a_goalie, them, they_have_a_goalie = look.up
        box = "" if us == them or not (we_have_a_goalie and they_have_a_goalie) else "PP  " if us > them else "PK  "
        return "SHOTS %d-%d" % look.shots, box + "%d:%02d" % divmod(int(look.left), 60)

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        g = _current_game(now)
        ours, theirs = _new_goals(now)
        if ours:
            _start_goal(now)
        scene_was, game = self.scene, self.game
        what = self._evening(now, g)
        self.scene, text = what.scene, what.text
        if now - self.last > AWAY:
            scene_was = None
        step = min(0.2, max(0.0, now - self.last))
        self.last = now
        self._dress(nhl.TEAM, (g or {}).get("opponent") or "BOS", (g or {}).get("home", True))
        if self.preview_t0 is None and (self.scene != "play" or self.scene != scene_was):
            game.ends(self._way(g))
        if self.scene != scene_was:
            if self.scene == "play":
                game.faceoff((0, 0)) if scene_was in ("warm", "intro", "anthem", "set") else game.reset()
                if what.crowd == 1.0 and scene_was in ("doors", "warm", "flood", "intro", "anthem", "set"):
                    self.flames_at = now
            elif self.scene == "intro":
                game.come_out()
                self.flames_at = now
            elif scene_was == "play":
                game.follow(None)
            if self.scene == "play" and scene_was in ("break", "flood", "intro", "anthem", "set", "doors"):
                self.break_over = now
        if self.scene == "play" and self.preview_t0 is None:
            text = self._follow(now, g, ours, theirs) or text
        lit = now < _goal_until
        light = _goal_light(now, _goal_envelope(_goal_until - now, _goal_total)) if lit else None
        if self.ice.get_ready():
            up = (lit or self.scene == "stars" and what.star[0] == 0) and int(now / JUMP_EVERY) % 2 == 0
            still = None
            if not lit and now >= self.lamps_until and (self.scene == "doors" or self.scene in ("anthem", "set") and scene_was == self.scene and game.still()):
                still = self.scene, what.fresh
            self.ice.draw(frame, lambda pic: self._paint(pic, now, step, what, lit), light, up, int(round(what.crowd * CROWD_STEPS)), self._lamps(now, what), still)
            if self.flames_at is not None and 0 <= now - self.flames_at < FLAME_BURSTS[-1][0] + FLAME_BURSTS[-1][1]:
                _draw_flames(frame, now - self.flames_at)
        self._panel(frame, now, text, lit)
        self.gust.maybe_start(now)
        self.gust.draw(frame, night_mode, now)

    def _lamps(self, now, what):
        """The house lights: down for the teams coming out, the anthem and the three stars."""
        if what.scene == "intro":
            return _spotlights([(-62 * math.cos(now * 1.3), 20 * math.sin(now * 1.9), 34), (58 * math.cos(now * 1.1 + 1), 22 * math.sin(now * 1.6 + 2), 34), (0, 0, 30)])
        if what.scene == "anthem":
            if "anthem lamps" not in _wave_cache:
                _wave_cache["anthem lamps"] = _spotlights([(x, y, 26) for x in (-27, 27) for y in (-26, -9, 9, 26)] + [(0, 0, 24)])
            return _wave_cache["anthem lamps"]
        if what.scene == "stars":
            p = self.game.star(*what.star)
            return _spotlights([(p.x, p.y, 34)])
        return None

    def _paint(self, pic, now, step, what, lit):
        """Whatever's on the ice, onto the screen's rows from TOP down."""
        game, scene = self.game, self.scene
        shine = None
        if scene in ("break", "flood"):
            shine = rink.fresh_ice(what.through), 1.0
        elif what.fresh:
            shine = rink.fresh_ice(1.0), 1.0
        elif scene == "play" and self.break_over is not None and now - self.break_over < FRESH_ICE_FADE:
            shine = rink.fresh_ice(1.0), 1.0 - (now - self.break_over) / FRESH_ICE_FADE
        if shine is not None:
            mask, k = shine
            k = round(k * 12) / 12.0
            if k > 0:
                glossy = ImageChops.screen(pic, Image.new("RGB", pic.size, tuple(int(v * k) for v in (52, 60, 72))))
                pic.paste(glossy, (0, 0), mask.crop((0, TOP, WIDTH, HEIGHT)))
        if scene in ("break", "flood"):
            x, y, dx, dy = rink.machine_at(what.through)
            sx, sy, px = rink.spot(x, y)
            w = max(8, int(round(max(0.42, abs(dx)) * MACHINE_FEET * px)))
            h = max(6, int(round(MACHINE_FEET * px * _RESURFACER_H / _RESURFACER_W * 1.05)))
            im = _machine_picture(w, h, dx > 0)
            pic.paste(im, (int(round(sx - w / 2)), int(round(sy - TOP - h * 0.86))), im)
        elif scene == "stars":
            who = game.star(*what.star)
            game.bow(step, what.through, who)
            game.draw(pic, self.kits, TOP, only=who)
        elif scene != "doors":
            if scene in ("warm", "intro"):
                game.warm_up(step)
            elif scene in ("anthem", "set"):
                game.line_up(step, scene == "anthem")
            elif scene == "won":
                game.salute(step)
            else:
                game.step(step)
            if (lit or game.scored is not None and game.t - game.scored[0] < 6) and int(now * 4) % 2 == 0:
                team = game.scored[1] if game.scored else 0
                _light_goal_lamp(pic, game.attack(team), TOP)
            game.draw(pic, self.kits, TOP, (0,) if scene == "won" else (0, 1))
        if now < self.lamps_until and int(now * 5) % 2 == 0:
            _light_goal_lamp(pic, -1, TOP)
            _light_goal_lamp(pic, 1, TOP)

    def _panel(self, frame, now, text, lit):
        bright = 1.0
        if lit:
            text, bright = ("GOAL!   GOAL!   GOAL!", ""), (1.0 if int(now * 2.5) % 2 == 0 else 0.35)
        if text[0] or text[1]:
            letters, glow = _panel_picture(text[0], text[1], bright)
            frame.paste(ORANGE, PANEL, glow)
            frame.paste(PANEL_COLOUR, PANEL, letters)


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
