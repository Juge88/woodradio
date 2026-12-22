"""Daytona race weeks, for the Daytona theme (themes/daytona.py).

The theme shows during Daytona 500 week and the summer Daytona race week.
The race dates come from NASCAR's own schedule feed (cf.nascar.com - the same
place the sports dashboard reads from), fetched in the background by the
network worker and saved to cache/ so a radio that boots with no internet
still knows them. If the feed has never worked, a fixed rule stands in:

    Daytona 500        the third Sunday of February
    summer race        the last Saturday of August

Nothing here draws anything and the drawing loop never touches the network:
it only calls in_window(), which reads what the worker last published.
"""

import datetime
import json
import os
import time

import requests

from radio.logs import _log_recovered, _log_throttled, _net_error_text

# The schedule feed, tried in order. Both are NASCAR's public CDN files.
SCHEDULE_URLS = [
    "https://cf.nascar.com/cacher/{year}/race_list_basic.json",
    "https://cf.nascar.com/cacher/{year}/1/schedule-feed.json",
    "https://cf.nascar.com/cacher/{year}/1/final/1-schedule-feed.json",
]
DAYS_BEFORE = 6                    # the theme comes on this many days before a race...
DAYS_AFTER = 1                     # ...and stays up through the day after
REFRESH_SECONDS = 12 * 3600
RETRY_SECONDS = 30 * 60
REQUEST_TIMEOUT = 10

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")
CACHE_FILE = os.path.join(CACHE_DIR, "nascar_daytona.json")

_races = {}                  # year -> tuple of (date, kind): kind is "500" or "summer"
_loaded = False
_next_fetch = 0.0            # worker-side timing


# ---------------------------------------------------------------------------
# What the drawing side reads
# ---------------------------------------------------------------------------
def _nth_weekday(year, month, weekday, n):
    """The n-th (1-based) given weekday (Mon=0) of a month; n=-1 is the last."""
    if n > 0:
        d = datetime.date(year, month, 1)
        d += datetime.timedelta(days=(weekday - d.weekday()) % 7 + 7 * (n - 1))
        return d
    nxt = datetime.date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - datetime.timedelta(days=1)
    return d - datetime.timedelta(days=(d.weekday() - weekday) % 7)


def fallback_races(year):
    """The fixed-date stand-in for a year with no feed data."""
    return ((_nth_weekday(year, 2, 6, 3), "500"), (_nth_weekday(year, 8, 5, -1), "summer"))


def races(year):
    """The Daytona race days for a year: from the feed when it has them,
    with the fixed rule filling in any race the feed didn't list."""
    _ensure_loaded()
    found = list(_races.get(year, ()))
    have = {kind for _, kind in found}
    for d, kind in fallback_races(year):
        if kind not in have:
            found.append((d, kind))
    return sorted(found)


def window(day):
    """Which race week a date falls in ("500" or "summer"), or None."""
    for year in (day.year, day.year - 1):
        for d, kind in races(year):
            if d - datetime.timedelta(days=DAYS_BEFORE) <= day <= d + datetime.timedelta(days=DAYS_AFTER):
                return kind
    return None


def in_window(day=None):
    return window(day or datetime.date.today()) is not None


# ---------------------------------------------------------------------------
# Parsing - defensive: a renamed field means "use the fixed dates", never a crash.
# ---------------------------------------------------------------------------
def _event_list(data):
    """The list of Cup races inside whatever shape the feed came in."""
    if isinstance(data, dict):
        for key in ("series_1", "Series_1", "races", "events", "schedule"):
            if isinstance(data.get(key), list):
                return data[key]
        for v in data.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v
        return []
    return data if isinstance(data, list) else []


def _event_date(ev):
    for key in ("race_date", "date_scheduled", "start_time", "date"):
        text = ev.get(key)
        if isinstance(text, str) and len(text) >= 10:
            try:
                return datetime.date.fromisoformat(text[:10])
            except ValueError:
                continue
    text = ev.get("start_time_utc")          # the dashboard's field; UTC, so shift to US Eastern
    if isinstance(text, str) and len(text) >= 19:
        try:
            return (datetime.datetime.fromisoformat(text[:19]) - datetime.timedelta(hours=5)).date()
        except ValueError:
            pass
    return None


def parse_daytona(data, year):
    """((date, kind), ...) for the Daytona races in a schedule feed."""
    out = []
    for ev in _event_list(data):
        if not isinstance(ev, dict):
            continue
        if ev.get("series_id") not in (None, 1, "1"):
            continue                                   # Cup only
        name = str(ev.get("race_name") or ev.get("name") or "")
        track = str(ev.get("track_name") or "")
        if "daytona" not in (name + " " + track).lower():
            continue
        day = _event_date(ev)
        if day is None or day.year != year:
            continue
        out.append((day, "500" if "500" in name else "summer"))
    # one race per kind (a feed with practice/qualifying rows lists a day more than once)
    best = {}
    for day, kind in sorted(out):
        best.setdefault(kind, day)
    return tuple(sorted((d, k) for k, d in best.items()))


# ---------------------------------------------------------------------------
# Worker side
# ---------------------------------------------------------------------------
def _save():
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = CACHE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump({str(y): [[d.isoformat(), k] for d, k in rs] for y, rs in _races.items()}, f)
        os.replace(tmp, CACHE_FILE)          # never leaves a half-written file
    except Exception as e:
        print(f"Couldn't save the Daytona race dates ({type(e).__name__}).")


def _load():
    global _races, _loaded
    _loaded = True
    try:
        with open(CACHE_FILE) as f:
            raw = json.load(f)
        _races = {int(y): tuple((datetime.date.fromisoformat(d), k) for d, k in rs) for y, rs in raw.items()}
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"Couldn't read the saved Daytona race dates ({type(e).__name__}) - will refetch.")


def _ensure_loaded():
    if not _loaded:
        _load()


def _fetch_year(year, future=False):
    """Returns True when the feed answered (even if it listed no Daytona race).

    future=True is next season's schedule, asked for from September on. NASCAR
    doesn't publish it until late in the year, and until then its server
    answers 403/404 for the missing file - that's "not out yet", not a fault,
    so it isn't logged (it used to print 'fetch failed: HTTP 403' twice a day
    all autumn, right after this year's fetch had worked)."""
    global _races
    answered = False
    for url in SCHEDULE_URLS:
        try:
            r = requests.get(url.format(year=year), timeout=REQUEST_TIMEOUT)
        except Exception as e:
            _log_throttled("nascar", f"NASCAR schedule fetch failed: {_net_error_text(e)}")
            continue
        code = getattr(r, "status_code", 0)
        if code != 200:
            if future and code in (403, 404):
                answered = True
                continue
            _log_throttled("nascar", f"NASCAR schedule fetch failed: HTTP {code or '?'}")
            continue
        try:
            data = r.json()
        except Exception:
            continue
        answered = True
        found = parse_daytona(data, year)
        if found:
            new = dict(_races)
            new[year] = found
            _races = new
            _save()
            _log_recovered("nascar", "NASCAR schedule fetch working again.")
            return True
        if not future:
            shape = list(data)[:12] if isinstance(data, dict) else type(data).__name__
            _log_throttled("nascar-shape", f"NASCAR schedule had no Daytona race for {year} (keys: {shape}).", every=86400)
    return answered


def tick(now=None):
    """Do whatever's due. Called from the network worker; returns how many
    seconds until it next needs calling."""
    global _next_fetch
    now = now if now is not None else time.time()
    _ensure_loaded()
    if now >= _next_fetch:
        year = datetime.date.today().year
        ok = _fetch_year(year)
        if datetime.date.today().month >= 9:        # next February's dates, once this season is nearly over
            ok = _fetch_year(year + 1, future=True) and ok
        _next_fetch = now + (REFRESH_SECONDS if ok else RETRY_SECONDS)
    return max(60.0, _next_fetch - now)
