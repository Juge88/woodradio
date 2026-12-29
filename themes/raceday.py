"""Race day - the real track, from a seat in the stands.

On the day of a Cup race at a track that's been drawn - from an hour before the green
flag until two hours after the checkered one - the face is the place itself: the real
shape off real maps, the clock up in the sky the way it is in his own Daytona, and forty
little cars. (That one, themes/daytona.py, has the rest of race week to itself.)

  Before   the stands fill up; the cars come round one at a time and park in their real
           starting places; jets at the end of the anthem; pace laps behind the pace car.
  Race     radio/race.py knows when each car really crossed the line, and the TV runs
           behind it by the goal delay (Settings in the app), so each one is moved between
           its own real crossings: who's leading, the gaps, who's lost a lap, who's in the
           pits. The lanes are made up; NASCAR doesn't say who's high or low. Somebody who
           stops coming round drops to the apron and drives in - no made-up wrecks.
  Pylon    the scoring pylon at the left. Its top counts down to the green flag, then has the
           lap and how many are left, and turns the color of whatever flag is out; under
           that, the running order by car number. Ryan Blaney (12) and Carson Hocevar (77) are
           always in it, wherever they are - and on the track they're in their own paint, with
           their numbers over them.
  Sky      the race and the stage over the clock, and who won it when it's over. The flagman
           has the flag that's out.
  After    the rest go in; the winner comes back round and does donuts. Then the stands
           empty and the sweepers go round.

Whether it's day or night there is the real thing too. The dial's put away, and it doesn't
rain or snow (that's the weather at home, not at the track). The pictures in race_assets/
are made by release/race_art/bake.py, the driving is radio/speedway.py.
"""

import collections
import datetime
import functools
import math
import os
import random
import threading
import time
import traceback
import zlib

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from radio import badges, entries, passing, race, speedway
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from radio.gfx import FONT
from radio.look import PLATE, PLATE_LOOK
from themes import base
from themes.base import _theme_forced
from themes.gust import Gust

NAME = "raceday"
EDGE = (240, 246, 252)           # the light edge round the lettering, by day
NO_WEATHER = True                # no rain or snow from home (see main.py)
NO_GAUGE = True                  # the dial's put away for the race (see radio.face.render_frame)
SMOOTH = True                    # no cloth texture over a bright sky (see radio.face.face_background)
FORECAST_PLATE = True            # the forecast gets a board of its own to go on (see radio.forecast)
LAMP = "goal"

AFTER_DARK = ("bristol", "richmond", "nashville", "n_wilkesboro", "charlotte")       # the places best known for racing at night (what a preview shows first)
LOOK = {                         # his Daytona's
    "day": dict(bg=(146, 192, 232), glow=(212, 230, 248), text=(22, 34, 70), dim=(40, 52, 86), logo=(200, 30, 40)),
    "night": dict(bg=(8, 12, 30), glow=(26, 32, 64), text=(250, 240, 214), dim=(214, 206, 190)),
}

FPS = 10
TOP = speedway.TOP
CROWD_STEPS = 120
AWAY = 5.0                       # not drawn for this many seconds: the screen's been on something else

# Before, in minutes from the green flag
GATES, GRID, ANTHEM, JETS, ROLL, FULL_BY = -60, (-54, -18), -13, -11.4, -5.2, -7
# After, in minutes from the checkered one
HOME_BY, FULL_UNTIL, SWEEP, GONE_BY = 5.5, 3.0, (36, 70), 34
OVERDUE = 6.0                    # this long past when it should have gone green, they're parked again
SPIN_SECONDS = 48.0

# scene    gates / anthem / roll / race / after
# minutes  from the green flag (before it), or since the checkered one (after)
# crowd    how full the stands are, 0 to 1
# look     the race itself (radio.race.Look), once it's on
Moment = collections.namedtuple("Moment", "scene minutes crowd look text sure", defaults=(None, ("", ""), True))
Show = collections.namedtuple("Show", "race tape began light look")   # what's on: began is None for a real one, or when a preview was started. look: which picture (day, night, or day_fall with the leaves turning)


# ---------------------------------------------------------------------------
# What's on
# ---------------------------------------------------------------------------
def _sun(lat, lon, when):
    """How high the sun is there (degrees)."""
    n = (when - 946728000.0) / 86400.0
    lon0, g = math.radians((280.46 + 0.9856474 * n) % 360), math.radians((357.528 + 0.9856003 * n) % 360)
    lam = lon0 + math.radians(1.915 * math.sin(g) + 0.02 * math.sin(2 * g))
    eps = math.radians(23.439)
    dec, ra = math.asin(math.sin(eps) * math.sin(lam)), math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    hour = math.radians(((18.697374558 + 24.06570982441908 * n) % 24) * 15 + lon) - ra
    a = math.radians(lat)
    return math.degrees(math.asin(math.sin(a) * math.sin(dec) + math.cos(a) * math.cos(dec) * math.cos(hour)))


_tracks = {}


def _track(name):
    if name not in _tracks:
        _tracks.clear()                                  # one at a time is plenty
        _tracks[name] = speedway.Speedway(name)
    return _tracks[name]


@functools.lru_cache(maxsize=None)
def _looks(name):
    """Which pictures there are: day, night, and day_fall if the woods round it turn."""
    here = os.path.join(speedway.ASSETS, name)
    return [w for w in ("day", "night", "day_fall") if os.path.exists(os.path.join(here, w + ".jpg"))]


def _light(name, when):
    """(day or night there, the picture for it)"""
    have = _looks(name)
    light = "night" if "night" in have and _sun(*_track(name).at, when) <= -2.5 else "day"
    return light, light + "_fall" if light + "_fall" in have and time.localtime(when).tm_mon in (9, 10, 11) else light


_preview = {"since": None, "turn": -1, "show": None}
_pick = {"track": None, "night": None, "since": 0.0}               # one asked for by name, in the app


def pick(track, night, since):
    """The app's choice of what to preview: this track (or None for the next one in line), by day or night (None: however it's
    usually run). since: when it was picked, so that picking race day with the knob later on goes back to the next in line."""
    _pick.update(track=track if track in speedway.tracks() else None, night=night, since=since)


def picks():
    """What there is to choose from, the next race first."""
    return [{"id": n, "name": race.place_name(n), "night": "night" in _looks(n)} for n in race.in_turn(speedway.tracks())]


def previewing():
    """(the track that's up in a preview, whether day or night was asked for)"""
    show = _preview["show"] if _theme_forced(NAME) else None
    return (show.race["track"] if show else None), _pick["night"]


def _preview_show(now):
    """Picked with the knob on a quiet day: the next track in line, with the last real finish there.
    Each time it's picked it's another one (and every other time round, the other time of day)."""
    since = base._theme_override_since
    if _preview["since"] != since or _preview["show"] is None:
        _preview["since"] = since
        names = race.in_turn(speedway.tracks(), now)
        if not names:
            return None
        asked, night = (_pick["track"], _pick["night"]) if _pick["since"] == since else (None, None)
        if asked is None:
            _preview["turn"] += 1
        turn = _preview["turn"]
        name = asked or names[turn % len(names)]
        tape, called, year = race.last_finish(name)
        have = _looks(name)
        light = "night" if name in AFTER_DARK else "day"
        if night is not None:
            light = "night" if night else "day"
        elif asked is None and turn // len(names) % 2:
            light = "day" if light == "night" else "night"
        light = light if light in have else "day"
        _preview["show"] = Show({"id": tape.id, "name": called, "track": name, "laps": tape.laps, "start_ts": now + 17 * 60, "year": year}, tape, now, light, light + "_fall" if light + "_fall" in have else light)
    return _preview["show"]


def _show(now=None):
    """What the look is up for, or None."""
    now = time.time() if now is None else now
    r = race.race_day(now)
    if r is not None and r["track"] in speedway.tracks():
        return Show(r, race.tape(r), None, *_light(r["track"], now))
    return _preview_show(now) if _theme_forced(NAME) else None


def active():
    forced = _theme_forced(NAME)
    if forced is not None:
        return forced
    r = race.race_day()
    return r is not None and r["track"] in speedway.tracks()


def is_night():
    """Whether it's dark at the track (see radio.weather.is_night_mode)."""
    show = _show()
    return None if show is None else show.light == "night"


_delay = [0.0, 30]


def _tv_delay(now):
    """How far the TV's behind: the goal delay from the app's Settings (re-read every few seconds)."""
    if now - _delay[0] > 5.0:
        try:
            from radio import settings
            _delay[1] = settings.goal_delay()
        except Exception:
            pass
        _delay[0] = now
    return _delay[1]


# Previewing on a quiet day: how long each part gets (seconds). The race part runs in real time to a real finish.
P_GATES, P_ANTHEM, P_ROLL, P_AFTER = 7.0, 9.0, 15.0, 110.0


def _run(track, tape):
    """How much of the end of the race the preview shows (seconds): from the leader crossing the line with a lap or a few to go."""
    laps = tape.laps - (1 if track.lap > 60 else 2 if track.lap > 20 else 3)
    return tape.finish - min(t for c in tape.cars.values() for n, t in c.marks if n == laps)


def _moment(show, now):
    """Where the day has got to."""
    r, tape = show.race, show.tape
    track = _track(r["track"])
    if tape is not None and tape.pace != track.lap:
        tape.pace, tape.slot = track.lap, track.long * GRID_GAP / 2
    if show.began is not None:
        t = now - show.began
        if t < P_GATES:
            return Moment("gates", GRID[1] + 1, (t / P_GATES) ** 1.3, None, (_count((P_GATES + P_ANTHEM + P_ROLL - t) * 20), "TO GREEN"))
        t -= P_GATES
        if t < P_ANTHEM:
            return Moment("anthem", JETS - 0.03 + t / 60.0, 1.0, None, (_count((P_ANTHEM + P_ROLL - t) * 20), "TO GREEN"))
        t -= P_ANTHEM
        if t < P_ROLL:
            return Moment("roll", (t - P_ROLL) / 60.0, 1.0, None, (_count(P_ROLL - t), "PACE LAPS"))
        t -= P_ROLL
        run = _run(track, tape)
        k = tape.look(tape.finish - run + t, track.pit_time)
        if t < run:
            return Moment("race", 0.0, 1.0, k, _race_text(k))
        t -= run
        if t < P_AFTER:
            return Moment("after", t / 60.0, 1.0, k, _winner(tape, k))
        t -= P_AFTER                                       # and then the rest of the evening in half a minute
        m = FULL_UNTIL + t * 1.5
        return Moment("after", m, _emptying(m), k, _winner(tape, k))
    delay = _tv_delay(now)
    green, sure = race.green_flag(r)
    over = race.ended(r)
    if over is not None and now >= over + delay and not (sure and tape.finish is None):
        m = (now - over - delay) / 60.0
        k = tape.look(race.clock_of(r, now, delay), track.pit_time) if sure else None
        return Moment("after", m, _emptying(m), k, _winner(tape, k))
    m = (now - green - delay) / 60.0
    if sure and m >= 0:
        k = tape.look(race.clock_of(r, now, delay), track.pit_time)
        return Moment("race", m, 1.0, k, _race_text(k))
    if m < ANTHEM or m >= OVERDUE:                         # (nothing's happened yet and it should have: they're waiting something out)
        return Moment("gates", min(m, 0), _filling(m), None, (_count(-m * 60), "TO GREEN") if m < 0 else ("", "DELAYED"), sure)
    if m < ROLL:
        return Moment("anthem", m, _filling(m), None, (_count(-m * 60), "TO GREEN"), sure)
    return Moment("roll", m, 1.0, None, (_count(-m * 60) if m < 0 else "", "PACE LAPS"), sure)


_latest = [0.0, None, None]


def _moment_lately(show, now):
    """The last frame's answer, if there's just been one: plenty for the words on the board."""
    if _latest[1] == (show.race["id"], show.began) and 0 <= now - _latest[0] < 0.6:
        return _latest[2]
    return _moment(show, now)


def _filling(m):
    return max(0.0, min(1.0, (m - GATES) / float(FULL_BY - GATES))) ** 1.5


def _emptying(m):
    return (1.0 - max(0.0, min(1.0, (m - FULL_UNTIL) / float(GONE_BY - FULL_UNTIL)))) ** 1.8


def _count(secs):
    left = int(max(0, secs))
    return "%d:%02d:%02d" % (left // 3600, left // 60 % 60, left % 60) if left >= 3600 else "%d:%02d" % (left // 60, left % 60)


def _race_text(k):
    """What the top of the pylon says while they're racing: the lap, and what's under it."""
    if not k.fresh:
        return "NO", "UPDATE"
    lap, left = str(min(k.lap + 1, k.laps) if k.laps else k.lap + 1), k.laps - k.lap
    if k.flag == race.YELLOW:
        return lap, "CAUTION"
    if k.flag == race.RED:
        return lap, "RED FLAG"
    return lap, "LAST LAP" if left <= 1 else "%d TO GO" % left


def _winner(tape, k):
    if k is None or not k.home:
        return "", "FINISH"
    return k.home[0], "WINNER"


def date_line():
    """The two halves of the line over the clock (drawn with the date's dot between them)."""
    now = time.time()
    show = _show(now)
    if show is None:
        return None
    what, called = _moment_lately(show, now), race.title(show.race)
    if what.scene == "race":
        return called, "STAGE %d" % what.look.stage[0] if what.look.stage else "LIVE"
    if what.scene == "after":
        k = what.look
        return called, "%s WINS" % show.tape.cars[k.home[0]].name.upper() if k is not None and k.home and show.tape.cars[k.home[0]].name else "FINAL"
    if show.began is not None:
        return called, str(show.race["year"] or "PREVIEW")
    return called, datetime.datetime.fromtimestamp(race.green_flag(show.race)[0] + 30).strftime("%I:%M %p").lstrip("0")


@functools.lru_cache(maxsize=16)
def _lettering(text, tall, wide):
    """The radio's own lettering, this tall (or as tall as will go in this width), and how long the words come out."""
    path = FONT
    size = tall * SCALE * 2048.0 / 1434.0                  # (its capitals are 1434 of 2048 tall)
    length = ImageFont.truetype(path, round(size)).getlength(text)
    if length > wide * SCALE:
        size *= wide * SCALE / length
    font = ImageFont.truetype(path, int(size))
    return font, font.getlength(text)


def paint_date_line(draw, name, under):
    """Where it is and how it's going, up over the clock (see radio.face). The radio's own thin
    letters, with a touch of weight so they carry over a busy sky."""
    def words(text, font, y, colour, edge):
        if edge:
            draw.text((x, y), text, font=font, fill=EDGE, anchor="ms", stroke_width=edge + 1, stroke_fill=EDGE)
        draw.text((x, y), text, font=font, fill=colour, anchor="ms", stroke_width=1, stroke_fill=colour)

    light = "night" if is_night() else "day"
    look, night = LOOK[light], light == "night"
    font, long = _lettering(name, 18, 326)
    x = min(SW / 2, 396 * SCALE - long / 2)                # (the long ones move over for ON AIR)
    words(name, font, 38 * SCALE, look["text"], 0 if night else 3)
    if under:
        colour, foot = (255, 206, 60) if night else (200, 30, 40), 52 * SCALE
        font, long = _lettering(under, 10, 250)
        words(under, font, foot, colour, 0 if night else 2)
        for side in (-1, 1):                               # three slashes either side
            for i in range(3):
                a = x + side * (long / 2 + 18 + i * 11) - 4
                draw.polygon([(a, foot), (a + 5, foot), (a + 8.4, foot - 17), (a + 3.4, foot - 17)], fill=colour)
    return True


def _hardly_anybody_in(now=None):
    """Early on, and late, the face is painted on the empty place, so that a full house never flashes up first
    (see the same thing in themes/flyers.py)."""
    now = time.time() if now is None else now
    show = _show(now)
    if show is None:
        return False
    if show.began is not None:
        return now - show.began < P_GATES
    what = _moment_lately(show, now)
    return what.scene == "gates" and what.minutes < GRID[1] or what.scene == "after" and what.minutes > GONE_BY - 6


def scene_key():
    """Anything that changes the painted background: the track, the time of day there, and the people arriving."""
    show = _show()
    return (show.race["track"], show.look, _hardly_anybody_in()) if show else None


def _open(track, name):
    with Image.open(os.path.join(speedway.ASSETS, track, name)) as im:
        return im.convert("RGB" if name.endswith(".jpg") else "RGBA")


def _painted(track, look, empty):
    """The place at 2x, as (what's behind the cars, what's in front of them from row TOP down)."""
    back = _open(track, look + ".jpg")
    if empty:
        gone = _open(track, "gone_%s.png" % look)
        back.paste(gone, (0, 0), gone)
    front = ("gone_front_%s.png" if empty else "front_%s.png") % look
    if not os.path.exists(os.path.join(speedway.ASSETS, track, front)):           # (where the fall's no different in front of us)
        front = front.replace("_fall", "")
    return back, _open(track, front)


def scene(night_mode):
    show = _show()
    if show is None:
        return Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    back, front = _painted(show.race["track"], show.look, _hardly_anybody_in())
    back.paste(front, (0, TOP * 2), front)
    return back.convert("RGBA")


# ---------------------------------------------------------------------------
# The place, with whatever's on it
# ---------------------------------------------------------------------------
PYLON = (10, 22, 64, TOP)                      # the scoring pylon, down to the trees it stands behind
MASK_LO, MASK_HI = 28, 70                      # how far a pixel must differ from the bare place to be the face's (as in themes/daytona.py)


def _half(im):
    """A see-through picture at half size (its edges kept clean)."""
    a = np.asarray(im, dtype=np.float32)
    al = a[..., 3:] / 255.0
    pre = np.dstack([a[..., :3] * al, al * 255.0]).reshape(im.height // 2, 2, im.width // 2, 2, 4).mean((1, 3))
    al = pre[..., 3:]
    rgb = np.where(al > 0, pre[..., :3] * 255.0 / np.maximum(al, 1e-3), 0)
    return np.dstack([rgb, al]).clip(0, 255).round().astype(np.uint8)


class Place:
    """The track and its people. The face is taken apart once each time it changes - its numbers and its
    name go back on top - so the cars run underneath, and anything in the sky goes behind the clock."""

    def __init__(self):
        self.key = self.face_key = self.crowd = self.building = self.last_still = None

    def get_ready(self, show):
        key = show.race["track"], show.look
        if self.key != key and self.building is None:
            self.building = threading.Thread(target=self._build, args=key, daemon=True, name="race-track")
            self.building.start()
        return self.key == key

    def seated(self, x, y):
        """Whether whoever's place this is has come in yet (going by how full it was a moment ago)."""
        x, y = int(x), int(y)
        when = self.line.getpixel((x, y)) if 0 <= x < WIDTH and 0 <= y < HEIGHT else 0
        return bool(self.crowd) and 0 < when <= self.crowd * 255 // CROWD_STEPS

    def _build(self, name, look):
        """Off the drawing loop: the place with everybody in, with nobody, and what's in front of the cars."""
        try:
            from radio import face
            low = (0, TOP, WIDTH, HEIGHT)
            self.whole, self.back, self.front = [], [], []
            for empty in (False, True):
                back, front = _painted(name, look, empty)
                both = back.copy()
                both.paste(front, (0, TOP * 2), front)
                both = face.apply_edge_light(both.reduce(2), 1.0 if look == "night" else 0.0)
                f = _half(front)
                solid = f[..., 3] > 250                    # (exactly as the face has it, lit the same)
                f[solid, :3] = np.asarray(both.crop(low))[solid]
                self.whole.append(both)
                self.back.append(face.apply_edge_light(back.reduce(2), 1.0 if look == "night" else 0.0).crop(low))
                self.front.append(Image.fromarray(f, "RGBA"))
                time.sleep(0.02)
            r, g, b = ImageChops.difference(*self.whole).split()
            seen = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v > 1 else 0)
            r, g, b, a = ImageChops.difference(*self.front).split()
            seen.paste(ImageChops.lighter(seen.crop(low), ImageChops.lighter(a, ImageChops.lighter(r, g)).point(lambda v: 255 if v > 1 else 0)), low)
            line = _open(name, "line.png").getchannel("R")             # everyone's place in the line at the gate
            near = line.filter(ImageFilter.MaxFilter(5))                # (and whatever's right beside somebody goes with them)
            line = Image.composite(line, near, line.point(lambda v: 255 if v else 0))
            self.line = Image.composite(line.point(lambda v: max(1, v)), Image.new("L", line.size), seen)
            ys, xs = np.nonzero(np.asarray(self.line))
            self.seats = list(zip(xs.tolist(), ys.tolist()))[::max(1, len(xs) // 4000)]
            self.stands = self.line.crop((0, 0, WIDTH, TOP)).getbbox()                       # any of them up behind the clock?
            self.heads, self.folk = _front_rows(*self.front)
            self.reach = _track(name).reach
            passing.warm_up(_track(name), "night" if look == "night" else "day", lambda: time.sleep(0.01))
            self.face_key = self.crowd = self.last_still = self.last_stands = None
            self.key = name, look
        except Exception:
            print(f"Couldn't get the track ready:\n{traceback.format_exc(limit=4)}")
            time.sleep(20)
        finally:
            self.building = None

    def _take_apart(self, face):
        """What the face puts over the bare track (see themes.daytona._face_over)."""
        from themes.daytona import _face_over
        self.on_empty, self.crowd = _hardly_anybody_in(), None
        bare = self.whole[self.on_empty].crop((0, TOP, WIDTH, HEIGHT))
        arr = np.asarray(bare)
        a, b = float(face[96:, 300:340].mean()), float(arr[96:, 300:340].mean())
        k = a / b if b > 1 and 0.6 < a / b < 1.2 else 1.0              # the dial's lamp may be a hair up or down
        self.dim = None if abs(k - 1) < 0.004 else [min(255, int(v * k + 0.5)) for v in range(256)] * 3
        self.base = bare if self.dim is None else bare.point(self.dim)
        hard, colour, soft, add, mul = _face_over(face, np.asarray(self.base, dtype=np.int16))
        at = np.concatenate([hard, soft])                      # ...and only the rows there's any of it in
        first, last = (int(at.min()) // WIDTH, int(at.max()) // WIDTH + 1) if len(at) else (0, 0)
        self.over = first, last, hard - first * WIDTH, colour, soft - first * WIDTH, add, mul

    def _seat(self, crowd):
        """Put this many people in (0 to CROWD_STEPS)."""
        cut = crowd * 255 // CROWD_STEPS
        here = self.line.point(lambda v: 255 if 0 < v <= cut else 0)
        low, up = (0, TOP, WIDTH, HEIGHT), (0, 0, WIDTH, TOP)
        lit = (lambda im: im) if self.dim is None else (lambda im: im.point(self.dim + list(range(256)) * (im.mode == "RGBA")))
        upper = self.whole[1].crop(up)
        upper.paste(self.whole[0].crop(up), (0, 0), here.crop(up))
        self.upper, self.bare = lit(upper), lit(self.whole[self.on_empty].crop(up))
        back, front = self.back[1].copy(), self.front[1].copy()
        m = here.crop(low)
        back.paste(self.back[0], (0, 0), m)
        front.paste(self.front[0], (0, 0), m)
        # What's in front of the cars only has to be laid over the picture again as far down as they ever come. Below that it goes on the ground for good.
        ground, near = lit(back), lit(front)
        low = min(HEIGHT - TOP, self.reach - TOP)
        ground.paste(near.crop((0, low, WIDTH, HEIGHT - TOP)), (0, low), near.crop((0, low, WIDTH, HEIGHT - TOP)))
        first = (near.crop((0, 0, WIDTH, low)).getchannel("A").getbbox() or (0, 0, 0, 1))[1]
        self.ground, self.near = ground, (first, near.crop((0, first, WIDTH, low)))
        nearest = near.convert("RGB")
        self.strips = [(x + STRIP / 2, x, top, nearest.crop((x, top, x + STRIP, HEIGHT - TOP)), self.folk.crop((x, top, x + STRIP, HEIGHT - TOP))) for x, top in self.heads]
        self.crowd, self.last_stands = crowd, None

    def _behind(self, pic, box, was):
        """That part of the upper picture with the face - as it `was` there - laid back over it."""
        face, bare = np.asarray(was, dtype=np.int32), np.asarray(self.bare.crop(box), dtype=np.int32)
        diff = face - bare
        mag = np.abs(diff).max(axis=2, keepdims=True)
        m = np.where(mag > 4, np.clip((mag - MASK_LO) * 256 // (MASK_HI - MASK_LO), 0, 256), 0)
        diff *= mag > 4
        out = (m * face + (256 - m) * (np.asarray(pic, dtype=np.int32) + diff)) >> 8
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))

    def draw(self, frame, paint, crowd=CROWD_STEPS, still=None, sky=(), lift=None):
        """paint(picture) puts the cars on (its rows start at TOP). still: a name for the picture when
        nothing's moving in it, so the same one can go up again for next to nothing. sky: whatever's going
        by, as [(the box it's in, a function that draws it on that much of the picture)] (radio/passing.py).
        lift: when the people in front of us are up out of their seats: how many rows, x across the screen."""
        near = [item for item in sky if len(item) > 2]                 # what goes over the top of everybody
        sky = [item for item in sky if len(item) == 2]
        box = (0, TOP, WIDTH, HEIGHT)
        plate = frame.crop(PLATE) if forecast_up(frame) else None      # the forecast's up: nothing drives over that
        face = np.asarray(frame.crop(box))
        key = zlib.crc32(face[::3].tobytes())
        if key != self.face_key:
            self._take_apart(face)
            self.face_key = key
        if crowd != self.crowd:
            self._seat(crowd)
        self._sky(frame, sky)
        still = still and (still, key, crowd)
        if still and self.last_still and self.last_still[0] == still:
            frame.paste(self.last_still[1], (0, TOP))
            return
        pic = self.ground.copy()
        for b, draw in sky:                                            # whatever's going by down on the ground, behind the cars
            if b[3] > TOP:
                draw(pic, 0, TOP)
        tags = paint(pic) or ()
        first, near_by = self.near
        pic.paste(near_by, (0, first), near_by)
        if lift is not None:
            for mid, x, top, them, mask in self.strips:
                up = lift(mid)
                if up > 0:
                    pic.paste(them, (x, top - up), mask)
        for b, draw, _ in near:
            draw(pic, 0, TOP)
        for im, at in tags:
            pic.paste(im, at, im if im.mode == "RGBA" else None)
        first, last, hard, colour, soft, add, mul = self.over
        if last > first:
            flat = np.array(pic.crop((0, first, WIDTH, last))).reshape(-1, 3)
            flat[soft] = np.clip((add + mul * flat[soft]) >> 8, 0, 255)
            flat[hard] = colour
            pic.paste(Image.fromarray(flat.reshape(last - first, WIDTH, 3)), (0, first))
        done = pic
        if plate is not None:
            done.paste(plate, (PLATE[0], PLATE[1] - TOP))
        frame.paste(done, (0, TOP))
        self.last_still = (still, done) if still else None

    def _sky(self, frame, items):
        """Everything above the track: the stands as full as they are, and whatever's flying."""
        was = frame.crop((0, 0, WIDTH, TOP)) if items or self.stands else None
        if self.stands and self.crowd != (0 if self.on_empty else CROWD_STEPS):
            here = was.crop(self.stands)
            key = zlib.crc32(np.asarray(here)[::2].tobytes())
            if self.last_stands is None or self.last_stands[0] != key:
                self.last_stands = key, self._behind(self.upper.crop(self.stands), self.stands, here)
            frame.paste(self.last_stands[1], self.stands[:2])
        for box in _together([b for b, _ in items]):
            pic = self.upper.crop(box)
            for b, draw in items:
                if b[0] < box[2] and b[2] > box[0] and b[1] < box[3] and b[3] > box[1]:
                    draw(pic, box[0], box[1])
            if box[0] < PYLON[2]:                                      # it goes behind the pylon
                x0, y0, x1, y1 = max(box[0], PYLON[0]), max(box[1], PYLON[1]), min(box[2], PYLON[2]), box[3]
                if x1 > x0 and y1 > y0:
                    pic.paste(self.upper.crop((x0, y0, x1, y1)), (x0 - box[0], y0 - box[1]))
            frame.paste(self._behind(pic, box, was.crop(box)), box[:2])


STRIP = 6                                      # the people in front of us get up this many pixels' worth at a time


def _front_rows(full, empty):
    """The people right in front of us, out of the stands with everybody in and with nobody: [(x, their first row from TOP down)]
    a strip at a time, and a mask of them."""
    a, b = np.asarray(full).astype(np.int16), np.asarray(empty).astype(np.int16)
    here = Image.fromarray(((np.abs(a - b).max(axis=2) > 26) & (a[..., 3] > 250)).astype(np.uint8) * 255, "L")
    here = here.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))      # no specks, no holes
    on, heads = np.asarray(here) > 0, []
    for x in range(0, WIDTH, STRIP):
        rows = np.flatnonzero(on[:, x:x + STRIP].any(axis=1))
        if len(rows) > 14:
            heads.append((x, int(rows[0])))
    return heads, here


def _together(boxes):
    """Boxes that overlap, made one."""
    out = []
    for b in boxes:
        b = max(0, int(b[0])), max(0, int(b[1])), min(WIDTH, int(b[2])), min(TOP, int(b[3]))
        if b[2] <= b[0] or b[3] <= b[1]:
            continue
        for o in [o for o in out if o[0] < b[2] and o[2] > b[0] and o[1] < b[3] and o[3] > b[1]]:
            out.remove(o)
            b = min(b[0], o[0]), min(b[1], o[1]), max(b[2], o[2]), max(b[3], o[3])
        out.append(b)
    return out


def forecast_up(frame):
    x, y = PLATE[0] + 20, PLATE[1] + 1
    return all(frame.getpixel((x + i * 100, y)) in [look[0] for look in PLATE_LOOK.values()] for i in range(4))


# ---------------------------------------------------------------------------
# Little things: the flag, smoke, jets
# ---------------------------------------------------------------------------
FLAG_COLOURS = {race.GREEN: (34, 178, 76), race.YELLOW: (252, 206, 20), race.RED: (222, 30, 36), race.WHITE: (248, 248, 250), race.CHECKERED: None}
FLAG_W, FLAG_H, FLAG_STEPS = 19, 13, 10
GREEN_WAVES = 25.0                               # how long he keeps the green one going after they've been turned loose (seconds)
_art = {}


def _flag_picture(flag, step):
    """The flag the flagman has out: on its stick, rippling."""
    key = ("flag", flag, step)
    if key not in _art:
        k, w, h = 5, FLAG_W + 2, FLAG_H + 4
        x, y = np.meshgrid((np.arange(w * k) + 0.5) / k, (np.arange(h * k) + 0.5) / k)
        ph = step / FLAG_STEPS * 2 * math.pi
        u = (x - 1.4) / (FLAG_W - 1.0)
        lift = np.sin(u * 5.0 - ph) * 1.5 * np.clip(u * 1.8, 0, 1)
        v = (y - 2 - lift) / (FLAG_H - 1.0)
        on = (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
        if flag == race.CHECKERED:
            check = (np.floor(np.clip(u, 0, 0.999) * 6) + np.floor(np.clip(v, 0, 0.999) * 4)) % 2
            rgb = np.where(check[..., None] > 0, np.array((24, 24, 28.0)), np.array((248, 248, 250.0)))
        else:
            rgb = np.broadcast_to(np.array(FLAG_COLOURS[flag], dtype=float), u.shape + (3,))
        rgb = rgb * (1.0 + 0.16 * np.cos(u * 5.0 - ph) * np.clip(u * 1.8, 0, 1))[..., None]
        edge = on & ((u < 0.05) | (u > 0.95) | (v < 0.08) | (v > 0.92))              # a thin dark hem, or it's lost against the crowd
        rgb = np.where(edge[..., None], rgb * 0.55 if flag not in (race.WHITE, race.CHECKERED) else np.array((70, 76, 92.0)), rgb)
        stick = (x < 1.4) & (y > 1.5)
        rgb = np.where(stick[..., None], np.array((226, 214, 190.0)), rgb)
        a = np.dstack([rgb.clip(0, 255), (on | stick) * 255.0]).astype(np.uint8)
        _art[key] = Image.fromarray(a, "RGBA").reduce(k)
    return _art[key]


def _puff(size, thick):
    """A ball of tyre smoke, as a mask."""
    key = ("puff", size, thick)
    if key not in _art:
        m = Image.new("L", (size * 2 + 4, size * 2 + 4), 0)
        ImageDraw.Draw(m).ellipse([3, 4, size * 2, size * 2 - 1], fill=thick)
        _art[key] = m.filter(ImageFilter.GaussianBlur(size * 0.30 + 0.6))
    return _art[key]


JET_SPEED, JET_TRAIL = 235.0, 7.0                      # pixels a second, and how long the smoke hangs there
JETS_IN = ((0, 0), (-15, -7), (-15, 7), (-30, -14), (-30, 14), (-30, 0))


def _jets_item(age):
    """Six of them over the place, left to right, trailing smoke: (where, how to draw it), or None once they've gone."""
    if not 0 <= age < 580 / JET_SPEED + JET_TRAIL:
        return None
    y0, band = 6, 74
    head = -20 + age * JET_SPEED
    rise = lambda x: 58 - x * 0.055
    level = int(150 * max(0.0, min(1.0, 1.6 - age / (580 / JET_SPEED + JET_TRAIL) * 1.6)))

    def paint(pic, ox, oy):
        trail = Image.new("L", (WIDTH, band), 0)
        d = ImageDraw.Draw(trail)
        for dx, dy in JETS_IN[:5]:
            x1 = min(WIDTH + 4.0, head + dx)
            if x1 > 0:
                d.line([(-4, rise(-4) + dy - y0), (x1, rise(x1) + dy - y0)], fill=level, width=2)
        trail = trail.filter(ImageFilter.GaussianBlur(0.8))
        pic.paste((250, 250, 252), (-ox, y0 - oy, WIDTH - ox, y0 + band - oy), trail)
        jet = passing.jet()
        for dx, dy in JETS_IN:
            x, y = int(head + dx), int(rise(head + dx) + dy - 4)
            if -17 < x < WIDTH:
                pic.paste(jet, (x - ox, y - oy), jet)
    return (0, y0, WIDTH, y0 + band), paint


# ---------------------------------------------------------------------------
# The scoring pylon: the lap and the flag on top, the running order under them
# ---------------------------------------------------------------------------
HEAD, COLUMN = (13, 25, 61, 53), (13, 55, 61, 168)
VOLUME_BOARD = (10, 52, 106, 258)
ROWS, ROW = 9, 12.5
DARK, WARM = (14, 16, 22), (255, 214, 120)
HEADS = {race.GREEN: ((20, 134, 62), (255, 255, 255)), race.YELLOW: ((252, 206, 24), (22, 22, 26)), race.RED: ((208, 26, 34), (255, 255, 255)), race.WHITE: ((246, 246, 248), (22, 22, 26)),
         race.CHECKERED: ((246, 246, 248), (22, 22, 26)), None: (DARK, WARM)}


class Order:
    """The top nine, with his two always in it, sliding past each other as they change places."""

    def __init__(self):
        self.at, self.key, self.picture = {}, None, None
        self.head_key = self.head = None

    @staticmethod
    def rows(order):
        """[(place, number)] to show: from the front, but room kept at the foot for his two."""
        his = [(order.index(n) + 1, n) for n in speedway.his() if n in order]
        show = [(i + 1, n) for i, n in enumerate(order[:ROWS])]
        for place, n in sorted(his, reverse=True):
            if place > ROWS:
                last = next(i for i in range(len(show) - 1, -1, -1) if show[i][1] not in speedway.his())
                show.pop(last)
                show.append((place, n))
        return sorted(show)

    def draw(self, frame, order, dt):
        want = self.rows(list(order)) if order else []
        moving = False
        at = {}
        for i, (place, n) in enumerate(want):
            y, have = i * ROW, self.at.get(n)
            if have is None:
                have = y if not self.at else min(ROWS * ROW, y + ROW)
            step = max(-70.0 * dt, min(70.0 * dt, y - have))
            at[n] = have + step
            moving = moving or abs(y - at[n]) > 0.01
        self.at = at
        key = tuple(want), speedway.stamp()
        if moving or key != self.key:
            im = Image.new("RGB", (COLUMN[2] - COLUMN[0], COLUMN[3] - COLUMN[1]), DARK)
            for place, n in reversed(want):
                y = int(round(at[n]))
                m = speedway.number(str(place), 8)
                im.paste((214, 216, 224) if place > 1 else (255, 216, 90), (15 - m.width, y + 1), m)
                im.paste(speedway.plate(n, 27, 12, 8, (250, 250, 250) if n in speedway.his() else None), (19, y))
            self.picture = im
            self.key = None if moving else key
        if self.picture is not None:
            frame.paste(self.picture, COLUMN[:2])

    def top(self, frame, text, flag, now):
        """The lap, and what's left - or the time to the green, or who won - on the colour of the flag that's out."""
        dull = flag == race.YELLOW and int(now * 1.5) % 2
        key = text, flag, dull, speedway.stamp()
        if key != self.head_key:
            back, ink = HEADS[flag]
            if dull:
                back = (214, 168, 14)
            w, h = HEAD[2] - HEAD[0], HEAD[3] - HEAD[1]
            im = Image.new("RGB", (w, h), back)
            big, small = text
            if flag == race.CHECKERED:
                for i in range(13):
                    for j in range(2):
                        if (i + j) % 2:
                            im.paste((22, 22, 26), (i * 4 - 1, j * 3, i * 4 + 3, j * 3 + 3))
            m = speedway.lettering(small, "small", 1)
            im.paste(ink, ((w - m.width + 1) // 2, h - 10), m)
            won = speedway.real_number(big, 34, 15, back) if flag == race.CHECKERED else None
            if won is not None:
                im.paste(won, ((w - 34) // 2, 5))
            elif big:
                lap = big.isdigit() and flag not in (None, race.CHECKERED)
                a = speedway.lettering("LAP", "small", 1) if lap else None
                b = speedway.lettering(big, "plate10" if flag == race.CHECKERED else "big" if len(big) < 7 and set(big) <= set("0123456789:") else "mid")
                x = (w - b.width - (a.width + 2 if a else 0) + 1) // 2
                y = 2 if flag != race.CHECKERED else 6
                if a:
                    im.paste(ink, (x, y + b.height - a.height - 1), a)
                    x += a.width + 2
                im.paste(ink, (x, y), b)
            self.head_key, self.head = key, im
        frame.paste(self.head, HEAD[:2])


# ---------------------------------------------------------------------------
# Everybody on the track
# ---------------------------------------------------------------------------
GRID_GAP = 1.30                  # how far apart the rows line up, in car lengths
PACE_LAP = 2.5                   # a pace lap takes this many times as long as a racing one
KNOWN_BY, WAIT_AT = 34.0, 0.88   # the green's known about this long before the TV shows it, and where on the lap they wait for it
PACE = "pace car"


class Drivers:
    """Where every car is, from the gates opening until the sweepers have gone in."""

    def __init__(self, track):
        self.track = track
        self.field = speedway.Field(track)
        self.free = {}           # cars driving themselves: number -> [laps gone along the track, laps a second, how far down pit road (or None), lane, how fast they'll settle to]
        self.gone = set()        # ...and the ones that have gone in for good
        self.lead = None         # the front of the pace laps: [laps gone, laps a second]
        self.goal = None         # ...and which time by the line will be the green flag
        self.pace = None         # where the pace car is, while it's out (laps gone)
        self.lead_was = None
        self.stops = {}          # who's in the pits: how far down pit road (0 to 1)
        self.scene = None
        self.puffs = []
        self.smoke_at = 0.0
        self.spun = 0.0
        self.moving = False
        self.rng = random.Random(4)

    # -- where they line up ----------------------------------------------
    def rows(self, lead, count, gap=GRID_GAP):
        """Everybody two by two behind the front row: [(laps gone, lane)]"""
        t = self.track
        at = t.line_up(lead, count, gap)
        return [(at[i // 2] - i % 2 * 0.5 * t.long_at(at[i // 2]), t.lanes[0] if i % 2 == 0 else t.lanes[-1]) for i in range(count)]

    def step(self, what, grid, now, dt):
        """Returns [(y, what kind of thing, x, how far round, colours, number or None)], the far ones first."""
        scene_was, self.scene = self.scene, what.scene
        if dt > 1 or scene_was is None:
            self.field, self.free, self.lead, self.pace = speedway.Field(self.track), {}, None, None
        out = {"gates": self._parked, "anthem": self._parked, "roll": self._roll, "race": self._race, "after": self._after}[what.scene](what, grid, now, min(dt, 0.3), scene_was)
        out += self._drive_themselves(min(dt, 0.3))
        self.last_cars = sorted(out, key=lambda c: c[0])
        return self.last_cars

    def _car(self, f, lane, colours, n=None):
        x, y = self.track.spot(f, lane)
        return y, "car", x, f % 1.0, colours, n

    # -- before ------------------------------------------------------------
    def _parked(self, what, grid, now, dt, scene_was):
        """One at a time they come out of the pits, go round, and park where they start."""
        t, out, self.moving = self.track, [], False
        speed = 60.0 / (2.3 * t.lap)                              # laps a minute
        for i, (n, (f, lane)) in enumerate(zip(grid, self.rows(-1.2 * t.long, len(grid)))):
            left = GRID[0] + (GRID[1] - GRID[0]) * i / max(1, len(grid) - 1)
            far = (f - t.pit_f[-1]) % 1.0
            gone = (what.minutes - left) * speed
            if gone < 0:
                continue
            if gone < far:
                self.moving = True
                f, lane = t.pit_f[-1] + gone, t.lanes[0] + (lane - t.lanes[0]) * max(0.0, 1 - (far - gone) / 0.12)
            out.append(self._car(f, lane, speedway.paint(n), n))
        return out

    def _roll(self, what, grid, now, dt, scene_was):
        """Two by two behind the pace car, timed to get to the line as the flag goes up."""
        t, self.moving = self.track, True
        usual, left = 1.0 / (PACE_LAP * t.lap), -what.minutes * 60.0
        front = -1.2 * t.long
        if self.lead is None:                                       # from where they're parked - or if it's switched on half way round, from about where they'd be
            parked = (what.minutes - ROLL) * 60.0 < 20
            self.lead = [front if parked else -usual * max(0.0, left), 0.0 if parked else usual]
            self.pace = self.goal = None
        lead, v = self.lead[0], usual
        if what.sure and left > 0.2:                                # the green's known to the second: get there on time
            if self.goal is None or self.goal <= lead:
                self.goal = min((math.floor(lead) + i for i in (1, 2, 3)), key=lambda to: abs(math.log((to - lead) / (usual * left)) + 0.4))
            to = self.goal
            v = max(0.05 * usual, min(3.4 * usual, (to - lead) / left))
            if to - lead < (1.0 - t.pit_f[0]) % 1.0 + 0.12 and self.pace is not None:
                self._pace_car_in(v)                                # and he pulls off
                self.gone.add(PACE)
        elif left > KNOWN_BY + 1:                                   # come round so as to be in the last turn when word of the green ought to come...
            far = usual * (left - KNOWN_BY)
            to = max(lead + 0.2 * far, round(lead + far - WAIT_AT) + WAIT_AT)
            v = max(0.5 * usual, min(1.7 * usual, (to - lead) / (left - KNOWN_BY)))
        elif 0.015 < math.ceil(lead) - lead <= 1.0 - WAIT_AT:       # ...and hold them back there until it does
            v = 0.08 * usual
        self.lead[1] += (v - self.lead[1]) * min(1.0, dt / (max(0.15, min(1.5, left / 6.0)) if what.sure else 1.5))
        self.lead[0] = lead = lead + self.lead[1] * dt
        spread = 1.0 + 0.22 * min(1.0, abs(lead - front) * 4)
        out = []
        for n, (f, lane) in zip(grid, self.rows(lead, len(grid), GRID_GAP * spread)):
            self.field.pos[n] = self.field.last[n] = f
            self.field.lane[n], self.field.back[n] = lane, 0.0
            out.append(self._car(f, lane, speedway.paint(n), n))
        if PACE not in self.gone:
            out += self._pace_car(lead + 2.4 * t.long_at(lead), self.lead[1], dt)
        return out

    def _pace_car(self, spot, v, dt):
        """The pace car, on its way to that spot in front of the leader (or there)."""
        if self.pace is None:
            self.pace = spot
        else:
            self.pace += max(0.3 * v, min(1.8 * v, v + (spot - self.pace) / 2.0)) * dt
        y, _, x, f, colours, _ = self._car(self.pace, self.track.lanes[0], speedway.paint(PACE))
        return [(y, "pace", x, f, colours, None)]

    def _pace_car_in(self, v):
        self.free[PACE] = [self.pace, v, None, self.track.lanes[0], 0.6]
        self.pace = None

    def _pit_long(self):
        """Pit road's length, in laps."""
        return max(0.06, (self.track.pit_f[-1] - self.track.pit_f[0]) % 1.0)

    # -- the race ------------------------------------------------------------
    def _race(self, what, grid, now, dt, scene_was):
        t, k, self.moving = self.track, what.look, True
        usual, out = 1.0 / t.lap, []
        want = {n: t.gone(g) for n, g in k.cars.items() if n not in k.pits}
        out += self._pits(k, want, dt)
        for n in list(self.field.pos):
            if n in k.out and n not in self.free:                  # he's dropped out: off the banking, and in
                self._let_go(n, usual, 0.45)
        for n in [n for n in self.free if n in want]:              # no, he's still going
            f = self.free.pop(n)
            if f[2] is None:
                self.field.pos[n], self.field.last[n], self.field.lane[n] = f[0], want[n], f[3]
        if scene_was == "roll" and self.field.pos:                 # (the pace laps were counted from nought too)
            both = [n for n in want if n in self.field.pos]
            if both:
                extra = round(sum(self.field.pos[n] - want[n] for n in both) / len(both))
                for n in both:
                    self.field.pos[n] -= extra
                    self.field.last[n] = want[n]
        pos = self.field.chase(want, dt, usual)
        lead = next((n for n in k.order if n in pos), None)
        if k.flag == race.YELLOW and lead is not None:             # the pace car comes out in front of the leader, and goes in before the green
            at = pos[lead]
            v = max(0.15 * usual, min(usual, (at - self.lead_was) / dt)) if dt > 0 and self.lead_was is not None else 0.4 * usual
            going = k.coming is not None and k.coming[1] == race.GREEN and k.coming[0] * v < (1.0 - t.pit_f[0]) % 1.0 + 0.12
            if self.pace is None and not going and PACE not in self.free and (t.pit_f[-1] - at) % 1.0 < 0.06:
                self.pace = at + (t.pit_f[-1] - at) % 1.0
            elif self.pace is not None and going:
                self._pace_car_in(v)
            if self.pace is not None:
                out += self._pace_car(at + 2.4 * t.long_at(at), v, dt)
        elif self.pace is not None:
            self._pace_car_in(0.6 * usual)
        self.lead_was = pos.get(lead)
        lively = 0.17 if k.flag in (race.GREEN, race.WHITE) else 0.0
        for n, f, lane in self.field.place(dict(pos), dt):         # (nobody runs dead level with the next man for long)
            i = sum(map(ord, n)) * 7 % 31
            out.append(self._car(f + lively * t.long_at(f) * math.sin(now * (0.5 + 0.03 * i) + i), lane + 0.07 * math.sin(now * (0.4 + 0.02 * i) + 2 * i), speedway.paint(n), n))
        return out

    def _pits(self, k, want, dt):
        """Down pit road, stopped at their own stalls, and out. (How long he'll be is a guess until he's out, so he
        eases into the truth: anyone still rolling down pit road when he's really gone stays off the track - out of
        `want` - till he gets to the end of it.)"""
        out, end = [], self.track.pit_f[-1]
        for n in set(self.stops) | set(k.pits):
            have = self.stops.get(n)
            to = _stop(n, k.pits[n]) if n in k.pits else 1.0
            if have is None:
                have = to if n in k.pits and (n not in self.field.pos or k.pits[n] > 0.5) else 0.0
            elif dt > 0:
                have = max(have, min(have + 0.20 * dt, to))
            if have >= 1.0 or n not in k.pits and n not in want:
                self.stops.pop(n, None)
                if n in want:                                      # back on the track where pit road joins it
                    at = math.floor(want[n] - end + 0.3) + end
                    self.field.pos[n], self.field.last[n], self.field.lane[n], self.field.back[n] = at, want[n], self.track.lanes[0], 0.0
                continue
            self.stops[n] = have
            want.pop(n, None)
            x, y, _ = self.track.pit_spot(have)
            out.append((y, "pit", x, have, speedway.paint(n), n))
        return out

    def _let_go(self, n, v, cruise):
        """From here he drives himself: down onto the apron, easing off to this share of racing speed, and in."""
        self.free[n] = [self.field.pos[n] - self.field.back.get(n, 0.0), v, None, self.field.lane.get(n, 0.0), cruise]

    def _drive_themselves(self, dt):
        """Whoever's done: round to pit road, down it, and in behind the wall."""
        t, out = self.track, []
        usual = 1.0 / t.lap
        for n, c in list(self.free.items()):
            pos, v, pit, lane, cruise = c
            c[1] = v = v + (cruise * usual - v) * min(1.0, dt / 2.5)
            if pit is None:
                c[0] = pos + v * dt
                c[3] = lane + max(-0.8 * dt, min(0.8 * dt, speedway.APRON - lane))
                if int(c[0] - t.pit_f[0]) != int(pos - t.pit_f[0]) or (c[0] - t.pit_f[0]) % 1.0 < v * dt:
                    c[2] = 0.0
                out.append(self._car(c[0], c[3], speedway.paint(n), n))
            else:
                c[2] = pit + 0.55 * v * dt / self._pit_long()
                if c[2] > 0.5:
                    del self.free[n]
                    self.gone.add(n)
                    continue
                x, y, _ = t.pit_spot(c[2])
                out.append((y, "pit", x, c[2], speedway.paint(n), n))
        return out

    # -- after -----------------------------------------------------------------
    def _after(self, what, grid, now, dt, scene_was):
        """They slow down and go in as they each get the flag; the winner comes back round and lights them up."""
        t, k, out = self.track, what.look, []
        usual = 1.0 / t.lap
        self.moving = False
        if scene_was != "after":
            self.gone, self.spun, self.puffs = set(), 0.0, []
        if SWEEP[0] <= what.minutes <= SWEEP[1]:
            self.moving = True
            for i in range(2):
                f = t.pit_f[-1] + (what.minutes - SWEEP[0]) * 60.0 / (4.2 * t.lap) - i * 3 * t.long
                y, _, x, g, _, _ = self._car(f, t.lanes[-1 if i else 0], None)
                out.append((y, "sweeper", x, g, speedway.SWEEPER, None))
            return out
        if k is None or not k.home or what.minutes > HOME_BY:
            self.free.clear()
            return out
        self.moving = True
        winner = k.home[0]
        want = {}
        for n, g in k.cars.items():
            if n in self.gone or n in self.free or n in k.pits:
                continue
            if n != winner and n in self.field.pos and (n in k.home or what.minutes > 1.3):
                i = k.home.index(n) if n in k.home else len(k.cars)
                self._let_go(n, usual, 0.66 - 0.20 * min(1.0, i / 36.0))         # (so that they string out)
                self.field.forget(n)
            elif n != winner:
                want[n] = t.gone(g)
        cool, far = max(28.0, t.lap * 1.1), 1.0 + t.show           # his lap back round to us: how long, how far
        since = what.minutes * 60.0
        if since < cool:
            u = since / cool
            want[winner] = k.laps + (u ** 3 - 2 * u * u + u) * cool / t.lap + (3 * u * u - 2 * u ** 3) * far        # slowing down all the way
        pos = self.field.chase(want, dt, usual)
        for n, f, lane in self.field.place(dict(pos), dt):
            out.append(self._car(f, lane, speedway.paint(n), n))
        if cool <= since < cool + SPIN_SECONDS + 7:
            out.append(self._donuts(winner, since - cool, now, dt))
        elif since >= cool and winner not in self.free and winner not in self.gone:
            self.free[winner] = [k.laps + far, 0.0, None, 0.0, 0.6]     # and off to victory lane
        return out

    def _donuts(self, n, since, now, dt):
        """Round and round out on the front stretch, in his own smoke."""
        big = self.track.size(self.track.show)
        x0, y0 = self.track.spot(self.track.show, -0.15)
        going = 0.0 if since > SPIN_SECONDS else min(1.0, since / 1.5, (SPIN_SECONDS - since) / 1.5)
        self.spun += 0.62 * going * dt
        a = 2 * math.pi * self.spun
        x, y = x0 + 0.5 * big * math.sin(a) * min(1.0, since / 1.5), y0 + 0.14 * big * (math.cos(a) - 1.0) * min(1.0, since / 1.5)
        if going > 0.5 and now - self.smoke_at > 0.09:
            self.smoke_at = now
            self.puffs.append([x - 0.36 * big * math.cos(a), y + 1.0, 0.0, self.rng.uniform(-6, 6), self.rng.uniform(7, 14)])
        return y, "spin", x, self.spun, speedway.paint(n), n

    def smoke(self, pic, dt):
        """The smoke, over the cars."""
        keep, big = [], self.track.size(self.track.show) / 20.0
        for p in self.puffs:
            p[0], p[1], p[2] = p[0] + p[3] * dt, p[1] - p[4] * dt, p[2] + dt / 2.6
            if p[2] < 1.0:
                keep.append(p)
                size = int((3 + 9 * p[2] ** 0.6) * big)
                m = _puff(size, 24 * int(1 + 7 * (1.0 - p[2]) ** 1.2 * min(1.0, p[2] * 9)))
                pic.paste((236, 236, 240), (int(p[0] - m.width / 2), int(p[1] - TOP - m.height / 2)), m)
        self.puffs = keep


def _stop(n, u):
    """How far down pit road he is, this far through his stop: in, stopped at his own stall, and out."""
    stall = 0.18 + 0.60 * (sum(map(ord, n)) * 37 % 100) / 100.0
    if u < 0.30:
        return stall * (u / 0.30)
    return stall if u < 0.66 else stall + (1.0 - stall) * (u - 0.66) / 0.34


# ======================================================================
# How the radio uses this theme (the same hooks as every theme file - see
# themes/__init__.py).
# ======================================================================
class Decor:
    """Race day: the place through the day, the cars, the flag, the running order and the panel over the clock."""

    def __init__(self):
        self.gust = Gust([("check", None), ("check", None), ("confetti", (250, 250, 246)), ("confetti", (24, 24, 26))])      # the one thing over album art
        self.place = Place()
        self.drivers = None
        self.order = Order()
        self.named = False              # whether it's really known who's who
        self.last = 0.0
        self.scene = None
        self.jets_from = None
        self.passing, self.always = passing.Passing(), passing.Always()
        self.flag, self.flag_from = None, 0.0
        self.rng = random.Random(9)

    def _on_track(self):
        return self.scene is not None and self.drivers is not None and (self.drivers.moving or bool(self.drivers.puffs))

    def fps(self):
        return FPS if self._on_track() or self.jets_from is not None or self.passing.quick() else 0

    def hold_face(self):
        """While they're running the main loop keeps the face it already built, but for real changes."""
        return self._on_track()

    def draw(self, frame, night_mode, t, dt):
        now = time.time()
        show = _show(now)
        if show is None:
            return
        speedway.on_show(show.tape.cars if show.tape is not None else None, show.began is None, now)
        what = _moment(show, now)
        _latest[:] = now, (show.race["id"], show.began), what
        step = now - self.last
        if not 0 <= step <= AWAY:                                  # (or the radio's clock was just put right)
            step = 9.0
        self.last = now
        if self.place.get_ready(show):
            track = _track(show.race["track"])
            if self.drivers is None or self.drivers.track is not track:
                self.drivers = Drivers(track)
            grid, self.named = _grid(show)
            cars = self.drivers.step(what, grid, now, step)
            leader = what.look.order[0] if what.look is not None and what.look.order else None
            flag = self._waving(what, now)
            lift, excited = self._on_their_feet(what, now)
            sky = self.always.items(track, show.light, now, leader, what.crowd, excited, what.look is not None and what.look.flag in (race.YELLOW, race.RED), self.place.seated)
            sky += self._jets(what, now) + self.passing.items(track, show.light, now, show.began is not None, what.scene == "gates")
            if show.light == "night" and what.scene == "after" or self.passing.bursts:
                sky += self.passing.fireworks(now, what.scene == "after" and what.minutes * 60 < passing.FIREWORKS)
            still = None if self.drivers.moving or self.drivers.puffs or flag or lift or any(item[0][3] > TOP for item in sky) else (what.scene, len(cars))
            self.place.draw(frame, lambda pic: self._paint(pic, cars, flag, now, min(step, 0.3)), int(round(what.crowd * CROWD_STEPS)), still, sky, lift)
            self._flashes(frame, what, show, now)
        k = what.look
        order = k.order if k is not None else _grid(show)[0] if self.named else []
        self.order.draw(frame, order, min(step, 0.3))
        self.order.top(frame, what.text, k.flag if k is not None else None, now)
        self._volume_board(frame, show.light, now)
        self.scene = what.scene
        self.gust.draw(frame, night_mode, now)

    @staticmethod
    def _volume_board(frame, light, now):
        """While the volume's being turned its dial comes up right where the pylon is (the main loop draws it after
        this): it gets a board of its own to go on, for as long as it's there."""
        from radio import state
        from radio.face import VOLUME_GAUGE_ACTIVE_SECONDS
        left = 1.0 - (now - state._volume_last_change_ts) / VOLUME_GAUGE_ACTIVE_SECONDS
        if not 0.0 < left <= 1.0:
            return
        key = "volume", light
        if key not in _art:
            k, w, h = 4, VOLUME_BOARD[2] - VOLUME_BOARD[0], VOLUME_BOARD[3] - VOLUME_BOARD[1]
            edge, fill = PLATE_LOOK[light == "night"]
            im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
            ImageDraw.Draw(im).rounded_rectangle([0, 0, w * k - 1, h * k - 1], radius=6 * k, fill=fill + (255,), outline=edge + (255,), width=int(1.5 * k))
            _art[key] = im.reduce(k)
        im = _art[key]
        fade = min(1.0, left * 4.0)
        frame.paste(im, VOLUME_BOARD[:2], im if fade >= 1.0 else im.getchannel("A").point(lambda v: int(v * fade)))

    def _jets(self, what, now):
        """The jets, as the anthem ends."""
        item = _jets_item((what.minutes - JETS) * 60.0) if what.scene == "anthem" and what.minutes >= JETS else None
        self.jets_from = now if item else None
        return [item] if item else []

    def _on_their_feet(self, what, now):
        """(How far out of their seats the people in front of us are, x across - or None - and whether they're worked up.) They're
        up for the start, the restarts, the last lap and the finish; and when there's nothing doing they do the wave."""
        k = what.look
        lately = now - self.flag_from
        if what.scene == "race" and k is not None and k.fresh and (k.flag == race.GREEN and lately < 13 or k.flag in (race.WHITE, race.CHECKERED) or k.laps and k.laps - k.lap <= 1) or what.scene == "after" and what.minutes < 0.7:
            return (lambda x: int(1.9 + 1.7 * math.sin(now * 8.0 + x / 19.0))), True
        if what.crowd > 0.72 and (what.scene == "race" and k is not None and k.flag == race.YELLOW or what.scene == "gates"):
            every, passes = (38.0, 3) if what.scene == "race" else (95.0, 2)
            t = (lately if what.scene == "race" else now) % every - 9.0
            if 0 <= t < passes * 5.2:
                at = -60 + t % 5.2 / 5.2 * (WIDTH + 120)
                return (lambda x: int(8.4 * math.exp(-((x - at) / 30.0) ** 2) + 0.4)), False
        return None, False

    def _waving(self, what, now):
        """The flag he's got out, if any: the green one's only for the start and the restarts."""
        k = what.look
        flag = k.flag if k is not None else None
        if flag != self.flag:
            self.flag, self.flag_from = flag, now if self.scene is not None else now - GREEN_WAVES
        if flag is None or flag == race.GREEN and now - self.flag_from > GREEN_WAVES or what.scene == "after" and what.minutes > HOME_BY:
            return None
        return flag

    def _paint(self, pic, cars, flag, now, dt):
        """Everything that's on the track, onto the screen's rows from TOP down. Returns what goes over the top of
        it all: the flagman's flag, and the tags for his two."""
        track, tags = self.drivers.track, []
        over = []
        if flag is not None and track.flag[0]:
            im = _flag_picture(flag, int(now * 8) % FLAG_STEPS)
            over.append((im, (int(track.flag[0]) - 1, int(track.flag[1]) - TOP - im.height + 3)))
        blink = int(now * 4) % 2
        for y, kind, x, f, colours, n in cars:
            if kind == "spin":
                track.spin(pic, x, y, f, colours, n)
            elif kind == "pit":
                track.pit_car(pic, x, y, f, colours, n)
            else:
                track.car(pic, x, y, f, colours, n)
            if kind in ("pace", "sweeper"):
                at = (int(x) - 2 + 3 * blink, int(y) - TOP - int(4 + 0.24 * track.size(f)))
                pic.paste((255, 196, 40), (at[0], at[1], at[0] + 2, at[1] + 2))
            elif n in speedway.his() and kind == "car" and self.named:
                big = track.size(f)
                im = speedway.plate(n, 25 if badges.badge(n) else 17, 14 if badges.badge(n) else 13, 8, (250, 250, 250))
                far = y - track.horizon < 14                              # on the far side it hangs below him, or it'd be up in the clock
                at = [int(round(x - im.width / 2)), int(round(y - TOP + (4 if far else -0.36 * big - im.height)))]
                at[0] = max(1, min(WIDTH - im.width - 1, at[0]))
                if tags and abs(at[0] - tags[0][1][0]) < im.width + 1 and abs(at[1] - tags[0][1][1]) < 14:        # side by side: one tag clear of the other
                    at[0] = tags[0][1][0] + (im.width + 1 if at[0] >= tags[0][1][0] and tags[0][1][0] < WIDTH - 2 * (im.width + 1) or tags[0][1][0] < im.width + 2 else -im.width - 1)
                tags.append((im, tuple(at)))
        if self.drivers.puffs:
            self.drivers.smoke(pic, dt)
        return over + tags

    def _flashes(self, frame, what, show, now):
        """Cameras going off in the stands after dark, for the start and the finish."""
        k = what.look
        if show.light != "night" or not self.place.seats or k is None or not (what.scene == "race" and (what.minutes < 0.4 and k.lap < 1 or k.flag == race.WHITE) or what.scene == "after" and what.minutes < 1.0):
            return
        for _ in range(self.rng.choice((2, 3, 4, 5))):
            x, y = self.rng.choice(self.place.seats)
            frame.paste((255, 255, 255), (x, y, x + 2, y + 2))


def _grid(show):
    """(Who starts where, whether that's really known). Until NASCAR says, it's the cars from the last race there,
    lined up any old how: nobody's named and there's no running order."""
    cars = [c for c in show.tape.cars.values() if c.start] if show.tape is not None else []
    if cars:
        return [c.number for c in sorted(cars, key=lambda c: c.start)], True
    entered = entries.numbers() if show.began is None else ()
    if len(entered) >= 25:                                     # (who's entered, at least)
        return sorted(entered, key=lambda n: zlib.crc32(n.encode())), False
    name = show.race["track"]
    if name not in _stand_ins:
        last = race.last_finish(name)
        _stand_ins[name] = sorted(last[0].cars, key=lambda n: zlib.crc32(n.encode())) if last else []
    return _stand_ins[name], False


_stand_ins = {}
