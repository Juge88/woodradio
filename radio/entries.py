"""Who's in which car, and for whom: number -> driver and team, out of NASCAR's own feeds.

Numbers move about, most of all over the winter. So nothing goes by a number alone: a
number's paint (radio/speedway.py) is only used while the driver and team it was painted
for are in it, and Kevin's two are followed by name, whatever number they're in.

The live feed says who's in which car from the first practice on; the page for the
weekend adds whose car it is (the live feed doesn't say). What's been learned is kept in
cache/. tick() is for the network worker; everything else only reads.
"""
import json
import os
import re
import time
import unicodedata

import requests

from radio import badges
from radio.logs import _log_recovered, _log_throttled

LIVE_URL = "https://cf.nascar.com/live/feeds/live-feed.json"
WEEKEND_URL = "https://cf.nascar.com/cacher/{year}/1/{race}/weekend-feed.json"
FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache", "car_entries.json")
TIMEOUT = 10
RACE_WEEK = 9 * 86400                      # this close to a race, somebody could turn up in a new number any day (Daytona's is more than a week long)
LIVE_EVERY, WEEKEND_EVERY = 600, 6 * 3600  # seconds between looks in a race week...
QUIET_EVERY = 6 * 3600                     # ...and at the live feed the rest of the time

HIS = (("Ryan Blaney", 4023), ("Carson Hocevar", 4326))         # Kevin's two: their names, and the number NASCAR knows each driver by
HIS_WERE = {4023: "12", 4326: "77"}        # the cars they were in when this was written, for a radio that hasn't heard from NASCAR yet

_cars = {}               # number -> {"id": NASCAR's number for the driver, "name", "team" (or None), "race": the race it's from, "live": heard on the live feed}
_loaded = False
_next_live = _next_weekend = 0.0
stamp = 0                # goes up whenever anything's changed


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------
def tidy(name):
    """Ryan Blaney, out of the feed's "* Ryan Blaney(i)" and "Ryan Blaney (P) #"."""
    return " ".join(re.sub(r"\([^)]*\)|[*#]", " ", str(name or "")).split())


def surname(name):
    """The part that goes on the board: Stenhouse out of Ricky Stenhouse Jr., Van Gisbergen out of Shane Van Gisbergen."""
    words = tidy(name).split()
    while len(words) > 1 and words[-1].strip(".,").upper() in ("JR", "SR", "II", "III", "IV"):
        words.pop()
    for i in range(1, len(words) - 1):
        if words[i].lower() in ("van", "von", "de", "di", "la", "st."):
            return " ".join(words[i:])
    return words[-1] if words else ""


def plain(text):
    """Only the letters and figures, for comparing: no accents, dots or capitals to disagree about."""
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "")).upper() if c.isascii() and c.isalnum())


def same_name(a, b):
    """The same driver, going by surnames (one of them may be cut short: Gisbergen)."""
    a, b = plain(surname(a)), plain(surname(b))
    return bool(a) and bool(b) and (a == b or min(len(a), len(b)) >= 6 and (a.endswith(b) or b.endswith(a)))


def same_team(a, b):
    cut = lambda t: plain(re.sub(r"\b(racing|motorsports|motor|sports|team|club|factory|inc|llc|the)\b", " ", str(t or ""), flags=re.I)) or plain(t)
    a, b = cut(a), cut(b)
    return a == b or min(len(a), len(b)) >= 4 and (a in b or b in a)


# ---------------------------------------------------------------------------
# What everything else asks
# ---------------------------------------------------------------------------
def _ensure_loaded():
    global _loaded, _cars
    if _loaded:
        return
    _loaded = True
    try:
        with open(FILE) as f:
            got = json.load(f)["cars"]
        _cars = {str(n): dict(id=c.get("id"), name=str(c.get("name") or ""), team=c.get("team"), race=int(c.get("race") or 0), live=bool(c.get("live"))) for n, c in got.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        _cars = {}
    if _cars:
        badges.field(_cars)


def who(number):
    """(the driver's name, NASCAR's number for him, the team or None) in this car now, or None if it isn't known."""
    _ensure_loaded()
    c = _cars.get(number)
    return (c["name"], c["id"], c["team"]) if c else None


def numbers():
    """Everybody that was in the last race, or is entered in this one."""
    _ensure_loaded()
    last = max((c["race"] for c in _cars.values()), default=0)
    return tuple(n for n, c in _cars.items() if c["race"] == last)


def number_of(name, driver):
    """The number he's in now, or None."""
    _ensure_loaded()
    cars = _cars
    if not cars:
        return HIS_WERE.get(driver)
    return next((n for n, c in cars.items() if c["id"] == driver), None) or next((n for n, c in cars.items() if c["id"] is None and same_name(c["name"], name)), None)


def his_numbers():
    """The cars Kevin's two are in, as far as anybody knows."""
    return tuple(n for n in (number_of(*him) for him in HIS) if n)


# ---------------------------------------------------------------------------
# Learning it
# ---------------------------------------------------------------------------
def _driver_id(v):
    try:
        return int(v) or None
    except (TypeError, ValueError):
        return None


def _keep(found, race, live):
    """found: {number: (name, driver id, team or None)} from this race's page or the live feed."""
    global _cars, stamp
    _ensure_loaded()
    cars = {n: dict(c) for n, c in _cars.items()}
    for n, (name, driver, team) in found.items():
        was = cars.get(n)
        same = was is not None and (was["id"] == driver if was["id"] and driver else same_name(was["name"], name))
        if was is not None and not live and was["live"] and was["race"] >= race:      # the live feed knows best who's in it; this only says whose it is
            if same and team:
                was["team"] = team
            continue
        if was is not None and not live and was["race"] > race:                       # (old news)
            continue
        cars[n] = dict(id=driver, name=name, team=team or (was["team"] if same else None), race=race, live=live)
    for n, c in list(cars.items()):                                                   # he can't be in his old car as well
        if n not in found and c["id"] and any(c["id"] == d for _, d, _ in found.values()) and (live or c["race"] <= race):
            del cars[n]
    if cars != _cars:
        _cars, stamp = cars, stamp + 1
        try:
            os.makedirs(os.path.dirname(FILE), exist_ok=True)
            with open(FILE + ".tmp", "w") as f:
                json.dump({"cars": cars}, f)
            os.replace(FILE + ".tmp", FILE)
        except OSError as e:
            print(f"Couldn't save who's in which car ({type(e).__name__}).")
    badges.field(cars)                                                                # anybody new gets his number fetched straight away


def learn_live(data):
    """Everybody in the live feed, if it's the Cup Series that's on (practice and qualifying too)."""
    if not isinstance(data, dict) or data.get("series_id") not in (1, "1", None) or not isinstance(data.get("vehicles"), list):
        return False
    race, found = _driver_id(data.get("race_id")) or 0, {}
    for v in data["vehicles"]:
        try:
            who_, n = v.get("driver") or {}, str(v["vehicle_number"]).strip()
            name = tidy(who_.get("full_name") or " ".join(str(who_.get(k) or "") for k in ("first_name", "last_name")))
        except (KeyError, TypeError, AttributeError):
            continue
        if n.isdigit() and len(n) <= 3 and name:
            found[n] = name, _driver_id(who_.get("driver_id")), None
    if race <= 0 or len(found) < 5:                                                   # nothing on, or a page that's half there
        return False
    _keep(found, race, True)
    return True


def learn_weekend(data, race):
    """The weekend's page: who's entered, and for which team."""
    pages = [r for r in (data.get("weekend_race") if isinstance(data, dict) else None) or () if isinstance(r, dict) and r.get("race_id") == race]
    found = {}
    for r in (pages[0].get("results") if pages else None) or ():
        try:
            n, name = str(r.get("car_number") or "").strip(), tidy(r.get("driver_fullname"))
        except AttributeError:
            continue
        if n.isdigit() and len(n) <= 3 and name:
            found[n] = name, _driver_id(r.get("driver_id")), str(r.get("team_name") or "").strip() or None
    if len(found) < 5:
        return False
    _keep(found, race, False)
    return True


def _get(url):
    try:
        r = requests.get(url, timeout=TIMEOUT)
        if getattr(r, "status_code", 0) != 200:
            raise OSError(f"HTTP {getattr(r, 'status_code', '?')}")
        data = r.json()
        _log_recovered("car entries", "NASCAR's lists of who's in which car are working again.")
        return data
    except Exception as e:
        _log_throttled("car entries", f"Couldn't look up who's in which car ({type(e).__name__}) - will try again.", every=86400)
        return None


def tick(races, now=None):
    """Look, if it's time to. races: the schedule (radio/race.py). Returns how many seconds until it next needs calling."""
    global _next_live, _next_weekend
    now = time.time() if now is None else now
    _ensure_loaded()
    ahead = next((r for r in races if r["start_ts"] > now - 6 * 3600), None)
    close = ahead is not None and ahead["start_ts"] - now < RACE_WEEK
    if now >= _next_live:
        _next_live = now + (LIVE_EVERY if close else QUIET_EVERY)
        learn_live(_get(LIVE_URL))
    elif close and now >= _next_weekend:                                              # (one thing at a time)
        _next_weekend = now + WEEKEND_EVERY
        data = _get(WEEKEND_URL.format(year=time.gmtime(ahead["start_ts"]).tm_year, race=ahead["id"]))
        if data is not None:
            learn_weekend(data, ahead["id"])
    if close:
        return max(5.0, min(_next_live, _next_weekend) - now)
    return max(5.0, min(_next_live - now, max(0.0, ahead["start_ts"] - RACE_WEEK - now) if ahead is not None else 1e9))
