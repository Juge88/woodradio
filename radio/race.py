"""NASCAR Cup race days, for the race-day look (themes/raceday.py).

Which race and when comes from NASCAR's own schedule; the race itself from its live
feed (cf.nascar.com - the one the sports dashboard reads). For every car that has the
exact race time it last crossed the line, how long its last lap took, and when it went
down pit road and came out again. So where each one is on the track isn't a guess: the
TV runs half a minute or so behind, and by then the radio usually knows both ends of the
lap a car's on, and only has to move it from the one to the other.

What isn't in there: which lane anybody's in, and what happened in a wreck - only that
the yellow came out and that car stopped coming round.

Only tracks that have been drawn (themes/race_assets/) get the look; any other Sunday is
a normal day. Nothing here draws, and the drawing loop never touches the network: it asks
race_day() and look(), which read what the worker last put there.
"""

import bisect
import collections
import datetime
import json
import os
import random
import statistics
import time

import requests

from radio import entries, nascar
from radio.logs import _log_recovered, _log_throttled, _net_error_text

SCHEDULE_URL = "https://cf.nascar.com/cacher/{year}/1/race_list_basic.json"           # the Cup Series' own
SCHEDULE_ALL = "https://cf.nascar.com/cacher/{year}/race_list_basic.json"             # ...or everybody's, if that one's not there
LIVE_URL = "https://cf.nascar.com/live/feeds/live-feed.json"
WEEKEND_URL = "https://cf.nascar.com/cacher/{year}/1/{race}/weekend-feed.json"          # who starts where, if the live feed hasn't got it yet
FINISH_URL = "https://cf.nascar.com/live/feeds/series_1/{race}/live_feed.json"           # ...and how one that's over ended up
# NASCAR's number for each track we've drawn, and what it's called over the clock
TRACKS = {105: "daytona", 82: "talladega", 14: "bristol", 22: "martinsville", 157: "watkins_glen", 111: "atlanta", 214: "cota", 84: "phoenix", 42: "las_vegas", 4: "darlington", 43: "texas",
          41: "kansas", 103: "dover", 177: "n_wilkesboro", 162: "charlotte", 52: "nashville", 198: "pocono", 133: "michigan", 39: "chicagoland", 206: "iowa", 99: "sonoma", 123: "indianapolis",
          221: "san_diego", 45: "gateway", 26: "richmond", 138: "new_hampshire", 40: "homestead"}
TITLES = {"n_wilkesboro": "NORTH WILKESBORO"}              # (the rest are just their names)
# The races that go by a name of their own, the ones run after dark (and roughly when, for as long as only the day's been given out)
OWN_NAMES = (("DAYTONA 500", "DAYTONA 500"), ("CLASH", "THE CLASH"), ("DUEL 1", "DUEL 1"), ("DUEL 2", "DUEL 2"), ("DUEL", "THE DUELS"), ("COCA-COLA 600", "COCA-COLA 600"), ("SOUTHERN 500", "SOUTHERN 500"),
             ("BRICKYARD 400", "BRICKYARD 400"), ("ALL-STAR", "ALL-STAR RACE"))
EVENINGS = (("DUEL", 19), ("CLASH", 20), ("COCA-COLA 600", 18), ("SOUTHERN 500", 18), ("NIGHT RACE", 19.5), ("COKE ZERO", 19.5), ("ALL-STAR", 19))
EVENING_TRACKS = {"richmond": 19.5, "nashville": 19}

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "themes", "race_assets")
CACHE_DIR = os.path.join(ROOT, "cache")
SCHEDULE_FILE = os.path.join(CACHE_DIR, "nascar_races.json")
GREENS_FILE = os.path.join(CACHE_DIR, "nascar_greens.json")
FINISHES = os.path.join(CACHE_DIR, "race_finishes")
REQUEST_TIMEOUT = 10
SCHEDULE_REFRESH, SCHEDULE_RETRY = 12 * 3600, 30 * 60
FINISH_EVERY, FINISH_AGAIN = 40, 6 * 3600         # seconds between looking up one old finish and the next, and between rounds of it
POLL_RACING, POLL_WAITING, POLL_FAILED = 5, 20, 15          # seconds between looks at the live feed
LOOK_LEAD = 3600                 # the look comes on this long before the green flag
LOOK_TAIL = 2 * 3600             # ...and stays this long after the checkered one
RACE_LASTS = 3.4 * 3600          # about how long one takes, for when nobody saw it end
LONGEST = 9 * 3600               # ...and the longest one could go on, rain and all
GREEN_AFTER = 17 * 60            # the listed time is when the TV comes on; the green flag's about this much later, to begin with
FEED_STALE = 600                 # a feed this old no longer proves they're still racing
QUIET = 75.0                     # this long without a word and the cars just keep going round
MARKS_KEPT = 14                  # line crossings remembered for each car
CAUTION = 2.4                    # a lap behind the pace car takes this many times as long, till we've seen one
STOP_LASTS = 40.0                # and a pit stop about this long, from the top of pit road to the end of it

GREEN, YELLOW, RED, WHITE, CHECKERED = "green", "yellow", "red", "white", "checkered"
FLAG_STATES = {1: GREEN, 2: YELLOW, 3: RED}

# What the look needs for one moment. cars: number -> laps gone (128.42: 42% of the time of lap 129 has gone); order: the
# numbers, first to last; lap: laps the leader's finished; pits: number -> how far through his stop (0-1); out: gone home;
# home: the ones who've had the checkered flag, in order; coming: (seconds until the flag changes, what to), if that's known
Look = collections.namedtuple("Look", "clock cars order lap laps flag stage pits out home coming fresh")


# ---------------------------------------------------------------------------
# One race, as far as it's known
# ---------------------------------------------------------------------------
class Car:
    def __init__(self, number, name=""):
        self.number, self.name = number, name
        self.driver = None           # the number NASCAR knows him by
        self.start = None
        self.marks = []              # [(laps done, race time he crossed the line)], oldest first
        self.lap_time = None
        self.stops = ()              # ((race time in, out or None if he's not out yet), ...)
        self.running = True
        self.lost = None             # the last crossing before he dropped out, once we've said so


class Tape:
    def __init__(self, race_id, laps):
        self.id, self.laps = race_id, laps
        self.cars = {}
        self.flags = ()              # ((race time, flag), ...)
        self.stages = ()             # ((race time, number, the lap it ends on), ...)
        self.newest = 0.0            # race time of the last thing it's heard
        self.finish = None           # race time when the winner took the checkered flag
        self._roll = None
        self.pace, self.slot = 50.0, 0.004       # until there are laps to go by: how long one takes, and how far apart they line up (laps)

    def usual(self):
        """An ordinary lap (seconds)."""
        return statistics.median([c.lap_time for c in self.cars.values() if c.lap_time and c.running] or [self.pace])

    def flag_at(self, clock):
        """(the flag at that moment, when it next changes and what to - or None)"""
        flag, then = GREEN, None
        for when, f in self.flags:
            if when <= clock:
                flag = f
            elif f != flag:
                then = when - clock, f
                break
        return flag, then

    def _spent(self, t):
        """How much of the race up to this moment was run under green, behind the pace car, and stopped under a red flag (seconds of each)."""
        if self._roll is None or self._roll[0] is not self.flags:
            times, sums, kinds = [0.0], [(0.0, 0.0, 0.0)], [0]
            for when, f in self.flags:
                past = list(sums[-1])
                past[kinds[-1]] += when - times[-1]
                times.append(when)
                sums.append(tuple(past))
                kinds.append(1 if f == YELLOW else 2 if f == RED else 0)
            self._roll = self.flags, times, sums, kinds
        _, times, sums, kinds = self._roll
        i = max(0, bisect.bisect_right(times, t) - 1)
        g, y, r = sums[i]
        more = t - times[i]
        return (g + more, y, r) if kinds[i] == 0 else (g, y + more, r) if kinds[i] == 1 else (g, y, r + more)

    def _ran(self, t):
        """How far a car would have got by this race time, in seconds of racing: a lot less behind the pace car,
        and next to nothing under a red flag."""
        g, y, r = self._spent(t)
        return g + y / CAUTION + r * 0.004

    def _between(self, a, clock, b, laps, usual):
        """How much of the way from one crossing (at race time a) to the next (at b) he's come: at racing speed
        while it's green, and at whatever speed fits for the rest."""
        (g0, y0, r0), (g, y, r), (g1, y1, r1) = self._spent(a), self._spent(clock), self._spent(b)
        slow, stopped = y1 - y0, r1 - r0
        if slow + stopped < 0.5:
            return (clock - a) / max(0.01, b - a)
        need = max(0.0, usual * laps - (g1 - g0))
        behind = min(1.2, need / slow) if slow > 0.5 else 0.4
        under = max(0.0005, min(1.2, (need - behind * slow) / stopped)) if stopped > 0.5 else 0.0005
        whole = (g1 - g0) + behind * slow + under * stopped
        return ((g - g0) + behind * (y - y0) + under * (r - r0)) / max(0.01, whole)

    def _stops(self, c):
        """His pit stops, with a good guess at the end of one he's still making."""
        return [(a, b if b else max(a + STOP_LASTS, self.newest + 4.0)) for a, b in c.stops]

    def _way(self, c, pit):
        """Everything known about where he was when: [(laps gone, race time)], with the ends of pit road put in."""
        way = list(c.marks)
        for a, b in self._stops(c):
            before = [m for m in c.marks if m[1] <= a]
            if not before:
                continue
            into, out = before[-1][0] + pit[0], before[-1][0] + 1 + pit[1]
            way = [m for m in way if not a - 1 < m[1] < b + 1] + [(into, a), (out, b)]
        way.sort(key=lambda m: m[1])
        return way

    def _missing(self, c, since, usual):
        """Whether we already know he didn't come round again after this crossing: he's listed as out, or
        most of the others have been by, and a while ago."""
        if not c.running:
            return True
        others = sorted(o.marks[-1][1] for o in self.cars.values() if o is not c and o.running and o.marks)
        been = [t for t in others if t > since + 0.5 * usual]
        return len(others) > 3 and len(been) > 0.6 * len(others) and self._ran(self.newest) > self._ran(been[len(been) // 2]) + 0.4 * usual + 3.0

    def look(self, clock, pit=(0.93, 0.06)):
        """Everybody at this race time. pit: how far through a lap's time pit road leaves the track, and joins it again."""
        flag, coming = self.flag_at(clock)
        usual, ran = self.usual(), self._ran(clock)
        fresh = clock - self.newest < QUIET
        cars, pits, out, home = {}, {}, set(), []
        for n, c in self.cars.items():
            way = self._way(c, pit) if c.stops else c.marks
            grid = -(c.start or 30) * self.slot        # where he lined up
            if not way:                                # the first lap, and he's not been round yet
                if c.start and c.running:
                    cars[n] = grid + max(0.0, ran) / usual
                continue
            if self.finish is not None:                # he's had the checkered flag: he only has to come in
                over = next((m for m in c.marks if m[1] >= self.finish - 0.0005), None)
                if over is not None and over[1] <= clock:
                    home.append((-over[0], over[1], n))
                    cars[n] = over[0] + (ran - self._ran(over[1])) / usual
                    continue
            before = after = None
            for m in way:
                if m[1] <= clock:
                    before = m
                else:
                    after = m
                    break
            if before is None and after[0] <= 1:       # the first lap
                before = grid, 0.0
            if before is None:                         # not that far back: he was on the lap before this one
                cars[n] = after[0] - (self._ran(after[1]) - ran) / usual
            elif after is not None:
                u = self._between(before[1], clock, after[1], after[0] - before[0], usual)
                cars[n] = before[0] + (after[0] - before[0]) * max(0.0, min(1.0, u))
            else:
                u = (ran - self._ran(before[1])) / usual
                if fresh and (c.lost == before or self._missing(c, before[1], usual) and u > 0.15 + 0.4 * (sum(map(ord, n)) * 29 % 10) / 10.0):
                    c.lost = before                    # he never came round again: somewhere on this lap he's dropped out
                    out.add(n)
                    continue
                cars[n] = before[0] + (min(u, 0.985) if fresh and self.finish is None else u)
            for a, b in self._stops(c) if c.stops else ():
                if a <= clock < b:
                    pits[n] = (clock - a) / max(1.0, b - a)
        home = [n for _, _, n in sorted(home)]
        there = set(home)
        order = home + sorted((n for n in cars if n not in there), key=lambda n: -cars[n])
        lap = max([int(cars[n]) for n in cars] or [0])
        laps = self.laps
        if self.finish is not None and clock >= self.finish:
            flag, lap, coming = CHECKERED, laps, None
        elif laps and lap >= laps - 1 and flag == GREEN:
            flag = WHITE
        stage = None
        for when, number, until in self.stages:
            if when <= clock or stage is None:
                stage = number, until
        return Look(clock, cars, order, max(0, min(lap, laps or lap)), laps, flag, stage, pits, out, home, coming, fresh)


def last_finish(track):
    """How the last race there really ended, as a Tape: the last lap to the thousandth, the ones before it at the usual pace.
    Returns (the tape, its name, the year - or None if it isn't really one of theirs), or None."""
    try:
        with open(os.path.join(ASSETS, track, "track.json")) as f:
            pace = json.load(f)["lap"]
        d = _finish(os.path.join(FINISHES, track + ".json")) or _finish(os.path.join(ASSETS, track, "finish.json")) or _made_up(track, pace)
    except (OSError, ValueError, KeyError):
        return None
    tape = Tape(d["id"], d["laps"])
    for i, (n, name, laps, at, last, status, start) in enumerate(d["cars"]):
        c = tape.cars[n] = Car(n, name.upper())
        c.start, c.lap_time, c.running = start, last if last < pace * 1.06 else pace, status in (1, 2)
        t, marks = at - last, [(laps, at), (laps - 1, at - last)]
        for j in range(6):
            t -= c.lap_time * (1.0 + 0.004 * ((i * 7 + j * 5) % 11 / 10.0 - 0.4))
            marks.append((laps - 2 - j, t))
        c.marks = marks[::-1]
    tape.finish = min(c.marks[-1][1] for c in tape.cars.values() if c.marks[-1][0] == tape.laps)
    tape.newest = 1e9
    tape.stages = ((0.0, 3, tape.laps),)
    return tape, d["name"], d["year"]


def _finish(path):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if d["cars"] and d["laps"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _made_up(track, pace):
    """Something to show at a track till the radio's been able to look up how the last race there went: the same people, in another order."""
    with open(os.path.join(ASSETS, "talladega", "finish.json")) as f:
        real = json.load(f)["cars"]
    r = random.Random(track)
    cars, laps, at, out = list(real), 100, 7000.0, []
    r.shuffle(cars)
    for i, (n, name, *_, start) in enumerate(cars):
        at += r.uniform(0.12, 0.030 * pace) if i else 0.0
        down = int((at - 7000.0) / pace)
        out.append([n, name, laps - down, round(at - down * pace, 3), round(pace * r.uniform(0.998, 1.012), 3), 1, start])
    return dict(id=0, name="", year=None, laps=laps, cars=out)


# ---------------------------------------------------------------------------
# The schedule
# ---------------------------------------------------------------------------
_races = ()                      # this season's and next's races at tracks we've drawn, in order
_tape = None                     # the race that's on
_live = {}                       # ...and what the feed last said about it: updated, racing, ended (clock times)
_zero = None                     # the clock time when the race's own clock read 0: the green flag
_greens = None                   # how long after the listed time the green came, lately
_loaded = False
_next_schedule = _next_live = _next_grid = 0.0
_next_finish = None              # when to look up how an old race ended
_wanted = None                   # ...and which ones: [(track, race, year)]


def _eastern(text):
    """A schedule time like 2027-02-21T14:30:00, which is US Eastern, as clock time."""
    d = datetime.datetime.fromisoformat(str(text)[:19])
    march, november = datetime.datetime(d.year, 3, 8, 2), datetime.datetime(d.year, 11, 1, 2)
    march += datetime.timedelta(days=(6 - march.weekday()) % 7)
    november += datetime.timedelta(days=(6 - november.weekday()) % 7)
    return d.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=-4 if march <= d < november else -5))).timestamp()


def _utc(text):
    return datetime.datetime.fromisoformat(str(text)[:19]).replace(tzinfo=datetime.timezone.utc).timestamp()


def _parse_schedule(data):
    out = []
    for ev in (data if isinstance(data, list) else data.get("series_1") if isinstance(data, dict) else None) or ():
        try:
            track = TRACKS.get(int(ev.get("track_id") or 0))
            if track is None or ev.get("race_id") is None or ev.get("series_id") not in (None, 1, "1"):
                continue
            text = str(ev.get("race_date") or ev.get("date_scheduled") or "")
            start = _eastern(text)
            if text[11:19] in ("", "00:00:00"):               # only the day's out yet: the usual sort of time, unless there's a timetable
                name = str(ev.get("race_name") or "").upper()
                start += 3600 * next((h for words, h in EVENINGS if words in name), EVENING_TRACKS.get(track, 15))
                for item in ev.get("schedule") or ():
                    if str(item.get("event_name") or "").strip().lower() == "race" and item.get("start_time_utc"):
                        start = _utc(item["start_time_utc"])
            out.append({"id": int(ev["race_id"]), "name": str(ev.get("race_name") or "").strip(), "track": track, "start_ts": start,
                        "laps": int(ev.get("scheduled_laps") or 0)})
        except (TypeError, ValueError, AttributeError):
            continue
    return tuple(sorted(out, key=lambda r: r["start_ts"]))


def title(race):
    """What it's called on the board: DAYTONA 500, not the sponsor's whole name - or else where it is."""
    name = str(race.get("name") or "").upper()
    return next((short for words, short in OWN_NAMES if words in name), None) or place_name(race["track"])


def place_name(track):
    return TITLES.get(track) or track.replace("_", " ").upper()


def _ensure_loaded():
    global _loaded, _races
    if _loaded:
        return
    _loaded = True
    try:
        with open(SCHEDULE_FILE) as f:
            _races = tuple(json.load(f))
    except (OSError, ValueError):
        pass


# ---------------------------------------------------------------------------
# What the drawing side reads
# ---------------------------------------------------------------------------
def _load_greens():
    global _greens
    if _greens is None:
        try:
            with open(GREENS_FILE) as f:
                _greens = [float(v) for v in json.load(f)][-7:]
        except (OSError, ValueError, TypeError):
            _greens = []
    return _greens


def green_flag(race):
    """(when the green flag waves, whether that's known for sure): until the race's own clock starts, it's a while
    after the listed time, going by the last few races."""
    if _tape is not None and _tape.id == race["id"] and _zero is not None and _live.get("racing"):
        return _zero, True
    seen = _load_greens()
    return race["start_ts"] + statistics.median(seen + [GREEN_AFTER] * (len(seen) < 3)), False


def ended(race):
    """The clock time when the winner took the checkered flag, or None if he hasn't."""
    if _tape is not None and _tape.id == race["id"]:
        return _live.get("ended")
    return race.get("ended")


def race_day(now=None):
    """The race the race-day look is for right now, or None: from an hour before the green flag
    until two hours after the checkered one (midnight at the latest, unless it ran that late)."""
    _ensure_loaded()
    now = time.time() if now is None else now
    best = None
    for race in _races:
        if now < green_flag(race)[0] - LOOK_LEAD:
            break
        if now > race["start_ts"] + LONGEST + LOOK_TAIL:
            continue
        done = ended(race)
        ours = _tape is not None and _tape.id == race["id"]
        if done is None and ours and _live.get("racing") and now - _live["updated"] < FEED_STALE:
            return race                                      # they're racing: nothing else matters
        if done and now < done + 480:
            return race                                      # nor while the winner's doing his donuts
        done = done or max(race["start_ts"] + RACE_LASTS, _live.get("updated", 0) if ours else 0)
        midnight = datetime.datetime.combine(datetime.date.fromtimestamp(race["start_ts"]) + datetime.timedelta(days=1), datetime.time()).timestamp()
        if now < min(done + LOOK_TAIL, max(midnight, done + 1800)):
            best = race                                      # (two in one evening, like the Duels: the later one, once its hour comes)
    return best


def next_race(now=None):
    _ensure_loaded()
    now = time.time() if now is None else now
    return next((r for r in _races if r["start_ts"] > now), None)


def in_turn(tracks, now=None):
    """These tracks in the order their next races come up, and then any that haven't got one."""
    _ensure_loaded()
    now = time.time() if now is None else now
    out = []
    for r in _races:
        if r["start_ts"] > now - LOOK_TAIL and r["track"] in tracks and r["track"] not in out:
            out.append(r["track"])
    return out + sorted((t for t in tracks if t not in out), key=place_name)


def tape(race):
    """What's known about this race, or None if nothing is yet."""
    return _tape if _tape is not None and _tape.id == race["id"] else None


def clock_of(race, now, delay):
    """The race's own clock as the TV's showing it, or None before the green flag's known."""
    when, sure = green_flag(race)
    return now - delay - when if sure else None


def grid(race):
    """The numbers in the order they start, once it's known."""
    t = tape(race)
    cars = [c for c in t.cars.values() if c.start] if t else []
    return [c.number for c in sorted(cars, key=lambda c: c.start)]


# ---------------------------------------------------------------------------
# Worker side
# ---------------------------------------------------------------------------
def _get(url, key):
    try:
        r = requests.get(url, timeout=REQUEST_TIMEOUT)
    except Exception as e:
        _log_throttled(key, f"NASCAR {key} fetch failed: {_net_error_text(e)}")
        return None
    if getattr(r, "status_code", 0) != 200:
        _log_throttled(key, f"NASCAR {key} fetch failed: HTTP {getattr(r, 'status_code', '?')}")
        return None
    try:
        return r.json()
    except Exception:
        _log_throttled(key, f"NASCAR {key} fetch returned something that isn't JSON.")
        return None


def _write(path, what):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(path + ".tmp", "w") as f:
            json.dump(what, f)
        os.replace(path + ".tmp", path)
    except OSError as e:
        print(f"Couldn't save {os.path.basename(path)} ({type(e).__name__}).")


def _schedule(year):
    """That year's races at the tracks we've drawn."""
    for url in (SCHEDULE_URL, SCHEDULE_ALL):
        races = _parse_schedule(_get(url.format(year=year), "race schedule"))
        if races:
            return races
    return ()


def schedule():
    _ensure_loaded()
    return _races


def new_pictures(now=None):
    """When every car's number was last due to be fetched again: noon (Eastern) on the Wednesday of Daytona 500 week, and six
    hours before the race. Everybody's got new paint by then. The day's from NASCAR's schedule; or else it's the usual one."""
    now = time.time() if now is None else now
    best = 0.0
    for year in (datetime.date.fromtimestamp(now).year, datetime.date.fromtimestamp(now).year - 1):
        start = next((r["start_ts"] for r in schedule() if "DAYTONA 500" in r["name"].upper() and datetime.date.fromtimestamp(r["start_ts"]).year == year), None)
        if start is None:
            day = next(d for d, kind in nascar.races(year) if kind == "500")
            start = _eastern(day.isoformat() + "T14:30:00")
        day = datetime.datetime.fromtimestamp(start - 5 * 3600, datetime.timezone.utc).date()              # the day it is there (February: five hours behind)
        wednesday = day - datetime.timedelta(days=(day.weekday() - 2) % 7)
        best = max([best] + [t for t in (_eastern(wednesday.isoformat() + "T12:00:00"), start - 6 * 3600) if t <= now])
    return best


def _refresh_schedule(now):
    global _races
    today = datetime.date.fromtimestamp(now)
    found, ok = [], False
    for y in (today.year, today.year + 1) if today.month >= 11 else (today.year,):
        races = _schedule(y)
        ok = ok or bool(races)
        found += races
    if found:
        over = {r["id"]: r["ended"] for r in _races if r.get("ended")}
        _races = tuple(sorted((dict(r, ended=over.get(r["id"])) for r in found), key=lambda r: r["start_ts"]))
        _write(SCHEDULE_FILE, list(_races))
        _log_recovered("race schedule", "NASCAR schedule working again.")
    return ok


def _finishes_wanted(now):
    """The last race run at each track, where that isn't the one we've got: [(track, the race's number, the year)]"""
    year, last = datetime.date.fromtimestamp(now).year, {}
    for y in (year - 1, year):
        for race in _schedule(y):
            if race["start_ts"] < now - 12 * 3600 and not any(words in race["name"].upper() for words in ("DUEL", "CLASH", "ALL-STAR")):
                last[race["track"]] = race["track"], race["id"], y
    have = {t: (_finish(os.path.join(FINISHES, t + ".json")) or _finish(os.path.join(ASSETS, t, "finish.json")) or {}).get("id") for t in last}
    ahead = next_race(now)
    return sorted((w for w in last.values() if have[w[0]] != w[1]), key=lambda w: ahead is None or w[0] != ahead["track"])


def _look_up_finish(track, race, year):
    """How it ended, out of what's left up from its live page. Returns True if that was all there."""
    data = _get(FINISH_URL.format(race=race), "old finish")
    try:
        cars = []
        for v in sorted(data["vehicles"], key=lambda v: int(v.get("running_position") or 99)):
            laps, at, last = int(v.get("laps_completed") or 0), float(v.get("vehicle_elapsed_time") or 0), float(v.get("last_lap_time") or 0)
            if laps > 8 and at > last > 0:
                cars.append([str(v["vehicle_number"]).strip(), _name(v.get("driver") or {}), laps, round(at, 3), round(last, 3), int(v.get("status") or 1), int(v.get("starting_position") or 30)])
        laps = max(c[2] for c in cars)
        if len(cars) < 20 or data.get("race_id") != race:
            return False
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
    os.makedirs(FINISHES, exist_ok=True)
    _write(os.path.join(FINISHES, track + ".json"), dict(id=race, name=str(data.get("run_name") or ""), year=year, laps=laps, cars=cars))
    return True


def _old_finishes(now):
    """One at a time, a while after starting up and only when nothing's racing."""
    global _next_finish, _wanted
    if _next_finish is None:
        _next_finish = now + 90
    if now < _next_finish:
        return
    if _wanted is None:
        _wanted = _finishes_wanted(now)
    if _wanted:
        _look_up_finish(*_wanted.pop(0))
        _next_finish = now + FINISH_EVERY
    if not _wanted:
        _next_finish, _wanted = now + FINISH_AGAIN, None


def _due_live(now):
    """The race to be watching the live feed for, or None."""
    for race in _races:
        if race["start_ts"] - LOOK_LEAD <= now <= race["start_ts"] + LONGEST:
            if not (_live.get("settled") if tape(race) else race.get("ended")):
                return race
    return None


def _name(who):
    """BLANEY, out of the feed's "Blaney (P)" and the like."""
    return (entries.tidy(who.get("last_name")) or entries.surname(who.get("full_name"))).upper()


def _take_grid(race, data):
    """Who starts where, from the weekend's page (qualifying's done long before the race). True if it was there."""
    global _tape, _live, _zero
    races = [r for r in (data.get("weekend_race") if isinstance(data, dict) else None) or () if isinstance(r, dict) and r.get("race_id") == race["id"]]
    found = {}
    for r in (races[0].get("results") if races else None) or ():
        try:
            place, n = int(r.get("starting_position") or 0), str(r.get("car_number") or "").strip()
            if place > 0 and n:
                found[n] = place, entries.surname(r.get("driver_fullname")).upper(), entries._driver_id(r.get("driver_id"))
        except (TypeError, ValueError, AttributeError):
            continue
    if len(found) < 10:
        return False
    if _tape is None or _tape.id != race["id"]:
        _tape, _live, _zero = Tape(race["id"], race["laps"]), {}, None
    for n, (place, name, driver) in found.items():
        c = _tape.cars.get(n) or Car(n, name)
        c.driver = c.driver or driver
        c.start = c.start or place
        _tape.cars = dict(_tape.cars, **{n: c})
    return True


def _pit_stops(stops):
    """((race time in, out - or None if he's still in there), ...), the last few."""
    out = []
    for p in stops or ():
        a, b = float(p.get("pit_in_elapsed_time") or 0), float(p.get("pit_out_elapsed_time") or 0)
        if a > 0 and (b > a or b <= 0):
            out.append((a, b if b > a else None))
    return tuple((a, b) for i, (a, b) in enumerate(out) if b or i == len(out) - 1)[-3:]


def _take_in(race, data, seen):
    """One reading of the live feed. Returns True if it's our race."""
    global _tape, _live, _zero
    if not isinstance(data, dict) or data.get("race_id") != race["id"] or data.get("run_type") not in (None, 3) or not isinstance(data.get("vehicles"), list):
        return False
    laps, lap = int(data.get("laps_in_race") or race["laps"] or 0), int(data.get("lap_number") or 0)
    if not 20 <= laps <= 800:                                     # practice and qualifying say things like 999
        return False
    if _tape is None or _tape.id != race["id"]:
        _tape, _live, _zero = Tape(race["id"], laps), {}, None
    t = _tape
    t.laps, newest, crossed = laps, float(data.get("elapsed_time") or 0), False
    for v in data["vehicles"]:
        try:
            n = str(v["vehicle_number"]).strip()
            c = t.cars.get(n) or Car(n)
            c.name = _name(v.get("driver") or {}) or c.name
            c.driver = entries._driver_id((v.get("driver") or {}).get("driver_id")) or c.driver
            c.start = int(v.get("starting_position") or 0) or c.start
            done, at, last = int(v.get("laps_completed") or 0), float(v.get("vehicle_elapsed_time") or 0), float(v.get("last_lap_time") or 0)
            if done > 0 and at > 0 and (not c.marks or done > c.marks[-1][0] and at > c.marks[-1][1]):
                marks = list(c.marks)
                if 0 < last < at and (not marks or done - marks[-1][0] > 1):     # one we didn't see: his last lap says when it was
                    marks.append((done - 1, at - last))
                c.marks = (marks + [(done, at)])[-MARKS_KEPT:]
                crossed = True
            if last > 0 and at > last and abs(t._ran(at) - t._ran(at - last) - last) < 0.5:      # (a lap with no caution in it)
                c.lap_time = last
            c.stops = _pit_stops(v.get("pit_stops"))
            c.running = v.get("status") in (None, 1, 2)
            newest = max(newest, at)
            if n not in t.cars:
                t.cars = dict(t.cars, **{n: c})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    was = _live
    flag = FLAG_STATES.get(int(data.get("flag_state") or 0), GREEN if lap > 0 else None)
    if newest > 0:
        zero = seen - newest
        # the freshest reading says it best; a much later one, with cars crossing the line, means the race's clock was stopped a while
        if _zero is None or was.get("rough") or zero < _zero or crossed and zero > _zero + 20:
            _zero = zero
    elif flag == GREEN and _zero is None:                          # they've gone green, and nobody's been round yet to say exactly when
        _zero = seen - 2.0
    rough = newest <= 0 and _zero is not None
    now = newest if _zero is None else max(newest, seen - _zero - POLL_RACING / 2.0)          # about what the race's clock says
    same = (lap, flag, newest)
    changed = seen if was.get("same") != same else was.get("changed", seen)
    t.newest = max(t.newest, now if seen - changed < (100 if flag == GREEN else 900) else newest)      # (the same page over and over isn't news)
    if flag and (not t.flags or t.flags[-1][1] != flag):
        t.flags = (t.flags + ((now if t.flags else 0.0, flag),))[-80:]
    stage = data.get("stage") or {}
    if stage.get("stage_num") and (not t.stages or t.stages[-1][1] != stage["stage_num"]):
        t.stages += ((now, stage["stage_num"], stage.get("finish_at_lap")),)
    first = [c.marks[-1][1] for c in t.cars.values() if c.marks and c.marks[-1][0] >= laps]
    racing = was.get("racing") or lap > 0 or flag == GREEN or newest > 5
    if racing and not was.get("racing") and lap <= 2 and newest < 300:
        _note_green(race, _zero if _zero is not None else seen)
    live = dict(was, updated=seen, racing=racing, rough=rough, same=same, changed=changed)
    if first and not was.get("ended"):
        t.finish = min(first)
        late = seen - (_zero + t.finish)
        live["ended"] = _zero + t.finish if late < 3600 else race["start_ts"] + RACE_LASTS
        _set_ended(race, live["ended"])
    if live.get("ended") and seen - live["ended"] > 240:                          # everybody's home: that's the last we need
        live["settled"] = True
    _live = live
    return True


def _set_ended(race, when):
    """Remembered with the schedule, so a restart in the evening knows it's over."""
    global _races
    _races = tuple(dict(r, ended=when) if r["id"] == race["id"] else r for r in _races)
    _write(SCHEDULE_FILE, list(_races))


def _note_green(race, at):
    """The race clock started at the green flag: how long after the listed time was that?"""
    global _greens
    late = at - race["start_ts"]
    if 0 <= late <= 3600:
        _greens = (_load_greens() + [round(late)])[-7:]
        _write(GREENS_FILE, _greens)
        print(f"NASCAR: the green flag came {late / 60:.0f} minutes after the listed time.")


def tick(now=None):
    """Do whatever's due. Called from the network worker; returns how many seconds until it next needs calling."""
    global _next_schedule, _next_live, _next_grid
    now = time.time() if now is None else now
    _ensure_loaded()
    if now >= _next_schedule:
        _next_schedule = now + (SCHEDULE_REFRESH if _refresh_schedule(now) else SCHEDULE_RETRY)
    race = _due_live(now)
    if race is not None and now >= _next_live:
        data = _get(LIVE_URL, "live feed")
        ours = data is not None and _take_in(race, data, time.time())
        entries.learn_live(data)
        if ours:
            _log_recovered("live feed", "NASCAR live feed working again.")
        close = now > green_flag(race)[0] - 600                  # the sooner it's known they've gone green, the better the pace laps can be timed to it
        _next_live = now + (POLL_FAILED if data is None else POLL_RACING if ours and (close or _live.get("racing")) else POLL_WAITING)
    if race is not None and now >= _next_grid and not _live.get("racing") and not grid(race):
        _next_grid = now + 300
        data = _get(WEEKEND_URL.format(year=datetime.date.fromtimestamp(race["start_ts"]).year, race=race["id"]), "starting order")
        if data is not None:
            _take_grid(race, data)
            entries.learn_weekend(data, race["id"])
    if race is None:
        _old_finishes(now)
    waits = [_next_schedule - now, _next_finish - now if _next_finish is not None else 3600.0]
    if race is not None:
        waits = [_next_schedule - now, _next_live - now]
    else:
        ahead = next_race(now)
        if ahead is not None:
            waits.append(ahead["start_ts"] - LOOK_LEAD - now)
    return max(1.0, min(waits + [3600.0]))
