"""Theme preview state (hold-and-twist) and shared date helpers."""

import datetime

# Manual theme preview - hold the encoder knob down and twist it to browse
# through the holiday themes on demand, independent of the calendar and the
# real sunrise/sunset. Set by _cycle_theme() (encoder section, further down)
# and cleared automatically at the next sunrise/sunset by main_loop().
#
# Each stop is (theme, forced_night):
#   theme        - None means "no override - use the auto/on/off MODE flags
#                  and the real date, as normal." "off" forces no holiday
#                  decorations at all. Anything else names the theme to force.
#   forced_night - None means "use the real sunrise/sunset as normal", True
#                  forces the night look, False forces the day look - so you
#                  can pull up a theme's night-glow version to show it off
#                  without waiting for it to actually get dark.
THEME_CYCLE = [
    (None, None),
    ("off", False), ("off", True),
    ("halloween", False), ("halloween", True),
    ("thanksgiving", False), ("thanksgiving", True),
    ("christmas", False), ("christmas", True),
    ("newyear", False), ("newyear", True),
    ("valentines", False), ("valentines", True),
    ("stpats", False), ("stpats", True),
    ("easter", False), ("easter", True),
    ("mothersday", False), ("mothersday", True),
    ("fathersday", False), ("fathersday", True),
    ("july4", False), ("july4", True),
    ("birthday", False), ("birthday", True),
    ("flyers", True),                    # night only - see flyers.ALWAYS_NIGHT
    ("daytona", False), ("daytona", True),
    ("raceday", None),                   # its own day and night - see raceday.is_night
    ("indy", False), ("indy", True),
]
_theme_override = None
_night_override = None
_theme_override_expires_at = None
_theme_override_since = 0.0           # when the knob last picked a theme (showcase mode runs a few minutes from then)
SHOWCASE_SECONDS = 180.0              # how long a knob-picked theme shows off before its animations go back to normal timing


def _theme_forced(name):
    """True/False/None - None means no override is active, so the caller
    should fall through to its own MODE flag and date logic."""
    if _theme_override is None:
        return None
    return _theme_override == name


def _in_date_window(month, day, days_before, days_after):
    """True if today falls within [days_before] days before <month/day>
    through [days_after] days after it, for the current year. Shared by
    any "minor" holiday - one whose decorations shouldn't run for its
    entire calendar month the way Halloween/Thanksgiving/Christmas do,
    since those three have an actual month-long decorating tradition and
    something like Valentine's Day doesn't. Rather than write bespoke
    date math for each one, every minor holiday calls this with its own
    date and window."""
    now = datetime.datetime.now()
    year = now.year
    target = datetime.date(year, month, day)
    today = now.date()
    start = target - datetime.timedelta(days=days_before)
    end = target + datetime.timedelta(days=days_after)
    if start <= end:
        return start <= today <= end
    # Window wraps across New Year's (e.g. a late-December target with a
    # window running into January) - not needed by Valentine's, but a
    # holiday near the year boundary would hit this.
    return today >= start or today <= end


# Shared by more than one theme (so no theme file has to import another):
HEART_FLICKER_STEPS = 5   # glow flicker steps for the flanking hearts/clovers/eggs/balloons
RAINBOW_COLORS = [(210, 62, 58), (232, 146, 56), (232, 208, 72),
                   (86, 156, 88), (78, 132, 196), (128, 92, 176)]


def _date_delta_days(today, month, day):
    """Smallest absolute day distance from `today` to the nearest calendar
    occurrence of month/day - checks last year/this year/next year so it
    stays correct right across the year boundary."""
    best = None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            d = datetime.date(y, month, day)
        except ValueError:
            continue   # Feb 29 in a non-leap year - not needed by any real
                       # entry here, but safe rather than crashing on one.
        dist = abs((d - today).days)
        if best is None or dist < best:
            best = dist
    return best if best is not None else 9999
