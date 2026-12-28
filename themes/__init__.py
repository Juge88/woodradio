"""Holiday themes - one file per holiday.

Every theme file provides the same four things:
  NAME            the name the knob's theme preview uses (THEME_CYCLE in base.py)
  active()        True when the theme should be showing right now
  Decor           holds the theme's running animations; Decor().draw(frame,
                  night_mode, t, dt) draws the theme over the face every frame
  draw_pointer()  optional - the theme's skin for the gauge pointer

and, for the full-face holiday look (optional):
  LOOK            {"day": {...}, "night": {...}} - the face's colours:
                  bg / glow (background), text (clock digits), dim (date,
                  gauge, ON AIR) and optionally logo
  scene(night)    a 2x-size transparent layer painted into the background,
                  behind the gauge (treeline, moon...). Built once and cached.

To add a theme: make a new file with those four things, add it to ALL below
(and PRIORITY, where it ranks against the others), and add its name to THEME_CYCLE in
themes/base.py so the knob can preview it.
"""
import datetime
import random
import time

from themes import (birthday, christmas, daytona, easter, fathersday, flyers, halloween, indy, july4, mothersday,
                    newyear, raceday, stpats, thanksgiving, valentines)
from themes import base

# Draw order, first to last - a later theme draws over an earlier one if two
# are ever showing at once (a birthday in December, say).
ALL = [christmas, newyear, halloween, thanksgiving, valentines, july4, stpats, easter, mothersday, fathersday,
       birthday, flyers, daytona, indy, raceday]

# When more than one theme is showing, whose pointer and whose colours and scene
# the face wears - first one showing wins. (A Flyers game night outranks a
# holiday's month, and so do Daytona and Indy weeks: they're a few hours / a week, the
# holiday is a month. But see _order(): on the actual holiday, the holiday wins.)
PRIORITY = [raceday, daytona, indy, birthday, flyers, newyear, mothersday, fathersday, valentines, christmas, halloween,
            thanksgiving, stpats, easter, july4]
POINTER_PRIORITY = PRIORITY
LOOK_PRIORITY = PRIORITY


def _thanksgiving(year):
    d = datetime.date(year, 11, 1)
    return d + datetime.timedelta(days=(3 - d.weekday()) % 7 + 21)       # the 4th Thursday


# The actual day of each holiday theme: on that day the holiday beats a Flyers
# game or a Daytona week, all day and night. (Birthdays always come first anyway.)
HOLIDAY_DAYS = [
    (christmas, lambda y: datetime.date(y, 12, 25)),
    (halloween, lambda y: datetime.date(y, 10, 31)),
    (thanksgiving, _thanksgiving),
    (valentines, lambda y: datetime.date(y, 2, 14)),
    (stpats, lambda y: datetime.date(y, 3, 17)),
    (easter, easter._easter_sunday),
    (july4, lambda y: datetime.date(y, 7, 4)),
    (mothersday, mothersday._mothers_day),
    (fathersday, fathersday._fathers_day),
    (newyear, lambda y: datetime.date(y, 12, 31)),       # New Year's Eve...
    (newyear, lambda y: datetime.date(y, 1, 1)),         # ...and the day
]


def _holiday_today():
    """The holiday theme whose actual day it is today (and which is showing), or None."""
    today = datetime.date.today()
    for theme, day_fn in HOLIDAY_DAYS:
        try:
            if day_fn(today.year) == today and theme.active():
                return theme
        except Exception:
            continue
    return None


def _order():
    """PRIORITY, with the holiday whose actual day it is moved ahead of Daytona (which outranks all else)."""
    holiday = _holiday_today()
    if holiday is None:
        return PRIORITY
    return [holiday] + [t for t in PRIORITY if t is not holiday]


def preview_should_yield(override, since, now):
    """True when a theme picked with the knob/app earlier should step aside:
    a game night (or a race day) has begun since it was picked (and it isn't the game-night
    look itself that was picked)."""
    if override is None or override in (flyers.NAME, raceday.NAME):
        return False
    from radio import nhl, race
    r = race.race_day(now)
    if r is not None and since < race.green_flag(r)[0] - race.LOOK_LEAD:
        return True
    g = nhl.theme_game(now)
    return g is not None and since < nhl.puck_drop(g) - nhl.THEME_LEAD


def create_decor():
    """(theme, Decor) for every theme, in draw order."""
    return [(theme, theme.Decor()) for theme in ALL]


def pointer_theme():
    """The theme module whose pointer should show right now, or None. The
    theme wearing the face decides: its pointer if it has one, the plain
    needle if it doesn't - a holiday's pointer never turns up on another
    theme's face."""
    owner = look_theme()
    if owner is not None:
        return owner if getattr(owner, "draw_pointer", None) is not None else None
    for theme in _order():
        if getattr(theme, "draw_pointer", None) is not None and theme.active():
            return theme
    return None


_memo = {}


def _once_a_second(name, work):
    """Themes change with the date, a game or the knob - nothing that needs
    working out again for every frame."""
    key = (int(time.time() * 2), base._theme_override, base._night_override)
    hit = _memo.get(name)
    if hit is not None and hit[0] == key:
        return hit[1]
    v = work()
    _memo[name] = (key, v)
    return v


def showing():
    """The names of every theme that's active right now."""
    return _once_a_second("showing", lambda: tuple(t.NAME for t in ALL if t.active()))


def look_theme():
    """The theme whose colours/scene the face should wear right now, or None
    for the stock face. Only themes that define a LOOK count."""
    return _once_a_second("look", _look_theme)


def _look_theme():
    for theme in _order():
        if getattr(theme, "LOOK", None) and theme.active():
            return theme
    return None


# When a theme first shows up - at boot, on wake, or flipped to with the knob
# (or between its day and night looks) - its animations shouldn't make you
# wait minutes for the first one: the first starts within a few seconds and
# the rest follow in turn. After that each keeps its own *_EVERY timing.
KICK_FIRST = (4.0, 10.0)     # seconds until the first animation
KICK_GAP = (25.0, 45.0)      # between each of the others after it
_kick_rng = random.Random()


def kick_decor(decor, now):
    """Bring a theme's animations forward: every timer on the Decor's pieces
    (anything with a next_at, or the sleigh's santa_next) gets pulled in,
    staggered so they don't all go at once."""
    timers = []
    for part in vars(decor).values():
        # leave alone anything already running (e.g. the touch the boot
        # sequence started) - don't line it up to go again straight away
        a = getattr(part, "active", None)
        running = a() if callable(a) else (a is True or getattr(part, "t0", None) is not None)
        if running:
            continue
        for attr in ("next_at", "santa_next"):
            if isinstance(getattr(part, attr, None), (int, float)):
                timers.append((part, attr))
    _kick_rng.shuffle(timers)
    at = now + _kick_rng.uniform(*KICK_FIRST)
    for part, attr in timers:
        setattr(part, attr, at)
        at += _kick_rng.uniform(*KICK_GAP)


# Previewing a theme with the knob: it shows off - every animation it has comes
# round again a moment after it finishes (they overlap where they can), no
# waiting minutes between them.
SHOWCASE_GAP = (1.0, 2.5)


def showcase(decor, now):
    """Called every frame for the theme being previewed. A theme's Decor can
    add its own showcase(now) for things that aren't on a timer (Daytona's
    moments, the Flyers goal); every timer gets pulled in close."""
    own = getattr(decor, "showcase", None)
    if callable(own):
        own(now)
    for part in vars(decor).values():
        a = getattr(part, "active", None)
        running = a() if callable(a) else (a is True or getattr(part, "t0", None) is not None)
        if running or getattr(part, "santa_x", None) is not None:
            continue
        for attr in ("next_at", "santa_next"):
            v = getattr(part, attr, None)
            if isinstance(v, (int, float)) and v > now + SHOWCASE_GAP[1]:
                setattr(part, attr, now + _kick_rng.uniform(*SHOWCASE_GAP))


def hold_face(decor):
    """True when the Decor asks the main loop not to rebuild the face right
    now (a pre-rendered clip is playing under it)."""
    h = getattr(decor, "hold_face", None)
    return bool(callable(h) and h())


def decor_fps(decor):
    """How many frames a second a theme's quiet, all-the-time motion wants (the Flyers' game),
    or 0 for the face's own resting speed."""
    f = getattr(decor, "fps", None)
    return f() if callable(f) else 0


def draw_gust(decor, frame, night_mode, now):
    """While music plays, a theme's gust is the only thing drawn over the album
    art (see themes/gust.py). Themes without one draw nothing there."""
    gust = getattr(decor, "gust", None)
    if gust is None:
        return
    gust.maybe_start(now)
    gust.draw(frame, night_mode, now)


def gust_due(decor, now):
    """Starts the theme's gust if it's time; True while there's one to draw."""
    gust = getattr(decor, "gust", None)
    if gust is None:
        return False
    gust.maybe_start(now)
    return gust.active()


def gust_busy(decor):
    """True while the theme's gust is blowing (full speed over album art)."""
    gust = getattr(decor, "gust", None)
    return gust is not None and gust.active()


def decor_busy(decor):
    """True while any of a theme's animations is actually running (the main
    loop only runs at full speed while something is moving)."""
    busy = getattr(decor, "busy", None)
    if callable(busy) and busy():
        return True
    for part in vars(decor).values():
        a = getattr(part, "active", None)
        if callable(a):
            if a():
                return True
        elif a is True:
            return True
        elif getattr(part, "t0", None) is not None:
            return True
        if getattr(part, "santa_x", None) is not None:
            return True
    return False
