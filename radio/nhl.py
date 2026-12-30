"""Flyers game days, from the NHL's public web API (the same one the sports
dashboard uses from this house).

Everything here runs on the background network worker (see tick()); the
drawing loop only ever reads what it last published, through today_game(),
next_game() and team_logo(). Nothing in this file draws anything - the
game-day look lives in themes/flyers.py.

What it does:
  * The season schedule is fetched at startup and every 6 hours, and saved to
    cache/ so a reboot without internet still knows which days are game days.
  * On a game day, from 30 minutes before puck drop until the game is final,
    the live score, period and clock are polled every 30 seconds. No other
    time is the live endpoint touched - and a 429 (rate limit) is honoured.
  * While it's being played, the NHL's play list too: every faceoff, shot, hit
    and whistle, with the time on the game clock and the spot on the ice.
    radio/gametape.py lines it up with the TV, for the little rink to act out.
  * The team logo is downloaded once into cache/ and reused from then on.

Which team: NHL_TEAM = "PHI" by default; add NHL_TEAM = "XXX" to config.py to
follow another team.
"""

import collections
import datetime
import json
import os
import time
from io import BytesIO

import requests
from PIL import Image

from radio.logs import _log_recovered, _log_throttled, _net_error_text

try:
    from config import NHL_TEAM
except ImportError:
    NHL_TEAM = "PHI"
TEAM = str(NHL_TEAM).upper()

API = "https://api-web.nhle.com/v1"
SCHEDULE_URL = API + "/club-schedule-season/{team}/now"
SCORE_URL = API + "/score/{date}"
PLAYS_URL = API + "/gamecenter/{id}/play-by-play"
AFTER_URL = API + "/gamecenter/{id}/landing"        # has the three stars, a few minutes after the horn
# The backup for the live score only (a different company's servers, so an
# NHL outage or rate limit doesn't freeze the scoreboard): ESPN's scoreboard.
BACKUP_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates={ymd}"
BACKUP_ABBREV = {"TBL": "TB", "SJS": "SJ", "NJD": "NJ", "LAK": "LA"}      # where ESPN spells a team differently
# NHL's own logos are SVG only, which the Pi can't draw without extra
# software; ESPN's CDN serves the same logo as a plain PNG.
LOGO_URLS = ["https://a.espncdn.com/i/teamlogos/nhl/500/{team_lower}.png"]

SCHEDULE_REFRESH_SECONDS = 6 * 3600
SCHEDULE_RETRY_SECONDS = 15 * 60
LIVE_POLL_SECONDS = 30
LIVE_POLL_PLAYING = 10                # while the puck is actually in play: goals are caught within ~10 s,
                                      # so the goal delay (Settings in the app) lines up with the TV
PLAYS_POLL_SECONDS = 10               # the play list, in between those (so the game clock's read every 5 s or so)
STARS_POLL_SECONDS = 60               # the three stars, once it's over, until they're in
LIVE_BLOCK_MAX = 120                  # during a game, a "slow down" from the NHL holds the radio off this long at most
BACKUP_AFTER = 45                     # no fresh NHL reading for this long during a game: ask the backup source
BACKUP_POLL_SECONDS = 20
LIVE_WINDOW_BEFORE = 30 * 60          # start polling this long before puck drop
LIVE_GIVE_UP_AFTER = 5 * 3600         # stop polling this long after the scheduled start
LOGO_RETRY_SECONDS = 30 * 60
REQUEST_TIMEOUT = 10
FINAL_STATES = ("FINAL", "OFF")
LIVE_STATES = ("LIVE", "CRIT")

CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache")
SCHEDULE_CACHE = os.path.join(CACHE_DIR, f"nhl_schedule_{TEAM}.json")
LOGO_CACHE = os.path.join(CACHE_DIR, f"team_logo_{TEAM}.png")

# Published state - each replaced with a single assignment, never mutated in
# place, so the drawing loop always sees a complete, consistent value.
_games = ()              # tuple of parsed games (dicts), season schedule order
_live = {}               # game id -> latest live fields for that game
_logo = None             # PIL RGBA image once downloaded
_plays = {}              # game id -> (when it was read, (Play, ...)): the NHL's play list, in order
_drops = None            # kind of game -> how long after the listed time the puck really dropped, lately (seconds)
_stars = {}              # game id -> ((which star, name, 0 us / 1 them, a goalie or not), ...)
_clocks = {}             # game id -> ((when it was read, period, seconds left, running), ...): the game clock, lately

# Worker-side timing (only the worker touches these)
_next_schedule = 0.0
_next_live = 0.0
_next_logo = 0.0
_next_backup = 0.0
_next_plays = 0.0
_next_stars = 0.0
_blocked_until = 0.0
_loaded_disk_cache = False


# ---------------------------------------------------------------------------
# Parsing - defensive throughout: a missing or renamed field should mean "no
# game-day look", never a crash.
# ---------------------------------------------------------------------------
def _parse_utc(text):
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None


def _parse_game(g):
    if not isinstance(g, dict):
        return None
    home, away = g.get("homeTeam") or {}, g.get("awayTeam") or {}
    if TEAM not in (home.get("abbrev"), away.get("abbrev")):
        return None
    start_utc = _parse_utc(g.get("startTimeUTC"))
    if start_utc is None or g.get("id") is None:
        return None
    we_are_home = home.get("abbrev") == TEAM
    us, them = (home, away) if we_are_home else (away, home)
    # local (this Pi's clock) start time - a 7pm ET game shows as 4pm here,
    # and a late West-coast game counts for the right evening
    start_local = datetime.datetime.fromtimestamp(start_utc.timestamp())
    return {
        "id": g.get("id"),
        "game_type": g.get("gameType"),            # 1 preseason, 2 regular, 3 playoffs
        "api_date": g.get("gameDate"),             # the NHL's own date for the game
        "start_ts": start_utc.timestamp(),
        "start_local": start_local,
        "home": we_are_home,
        "national": any(isinstance(b, dict) and b.get("market") == "N" and b.get("countryCode") == "US" for b in g.get("tvBroadcasts") or ()),
        "opponent": them.get("abbrev"),
        "opponent_name": (them.get("commonName") or {}).get("default"),
        "state": g.get("gameState"),
        "schedule_state": g.get("gameScheduleState"),   # OK / PPD / CNCL
        "us": us.get("score"),
        "them": them.get("score"),
        "shots_us": us.get("sog"),                 # (only in the live score, not the schedule)
        "shots_them": them.get("sog"),
        "last_period_type": (g.get("gameOutcome") or {}).get("lastPeriodType"),
    }


def _parse_schedule(data):
    games = data.get("games") if isinstance(data, dict) else None
    if not isinstance(games, list):
        return None
    parsed = [p for p in (_parse_game(g) for g in games) if p is not None]
    parsed.sort(key=lambda p: p["start_ts"])
    return tuple(parsed)


def _parse_live(data, game_id):
    games = data.get("games") if isinstance(data, dict) else None
    if not isinstance(games, list):
        return None
    for g in games:
        if isinstance(g, dict) and g.get("id") == game_id:
            base = _parse_game(g) or {}
            clock = g.get("clock") or {}
            period = g.get("periodDescriptor") or {}
            return {
                "state": g.get("gameState"),
                "us": base.get("us"),
                "them": base.get("them"),
                "period": period.get("number", g.get("period")),
                "period_type": period.get("periodType"),
                "clock": clock.get("timeRemaining"),
                "clock_running": bool(clock.get("running")),
                "shots_us": base.get("shots_us"),
                "shots_them": base.get("shots_them"),
                "source": "nhl",
                "intermission": bool(clock.get("inIntermission")),
                "last_period_type": base.get("last_period_type"),
                "updated": time.time(),
            }
    return None


# A play: name (its number in the NHL's list), period, left (seconds on the
# clock), kind, team (0 us, 1 them), x and y (feet from center ice), way (+1 if
# we shoot at the right-hand net that period), up (our skaters, our goalie in,
# theirs, their goalie in), why (what a whistle was for, how a shot missed).
Play = collections.namedtuple("Play", "name period left kind team x y way up why")
PLAY_KINDS = {"faceoff": "faceoff", "shot-on-goal": "save", "missed-shot": "miss", "blocked-shot": "block", "goal": "goal", "hit": "hit",
              "giveaway": "giveaway", "takeaway": "takeaway", "stoppage": "whistle", "penalty": "penalty", "period-end": "end"}


def _clock_seconds(text):
    try:
        mm, ss = str(text).split(":")
        return int(mm) * 60 + int(ss)
    except ValueError:
        return None


def _parse_plays(data):
    """The NHL's play list as Plays, or None if it isn't one of our games."""
    if not isinstance(data, dict) or not isinstance(data.get("plays"), list):
        return None
    home, away = data.get("homeTeam") or {}, data.get("awayTeam") or {}
    if TEAM not in (home.get("abbrev"), away.get("abbrev")):
        return None
    we_are_home = home.get("abbrev") == TEAM
    our_id = (home if we_are_home else away).get("id")
    out = []
    for p in sorted((p for p in data["plays"] if isinstance(p, dict)), key=lambda p: p.get("sortOrder") or 0):
        kind, period = PLAY_KINDS.get(p.get("typeDescKey")), p.get("periodDescriptor") or {}
        left = _clock_seconds(p.get("timeRemaining"))
        if kind is None or left is None or period.get("periodType") == "SO":
            continue
        d = p.get("details") or {}
        owner = d.get("eventOwnerTeamId")
        x, y = d.get("xCoord"), d.get("yCoord")
        if kind not in ("whistle", "end") and (owner is None or (kind != "penalty" and (x is None or y is None))):
            continue
        side, n = p.get("homeTeamDefendingSide"), period.get("number") or 1
        home_right = side == "right" if side in ("left", "right") else _ends.get(home.get("abbrev"), True) == (n % 2 == 1)
        up = (5, True, 5, True)
        code = str(p.get("situationCode") or "")
        if len(code) == 4 and code.isdigit():        # away goalie, away skaters, home skaters, home goalie
            theirs, ours = (code[0], code[1]), (code[3], code[2])
            if not we_are_home:
                theirs, ours = ours, theirs
            up = (int(ours[1]), ours[0] == "1", int(theirs[1]), theirs[0] == "1")
        out.append(Play(p.get("eventId"), period.get("number"), left, kind, None if owner is None else 0 if owner == our_id else 1,
                        x, y, 1 if home_right != we_are_home else -1, up, d.get("reason") or ""))
    return tuple(out)


def _note_clock(game_id, seen, period, left, running):
    """Keep the last few minutes of what the game clock said, and when."""
    global _clocks
    if period is None or left is None:
        return
    new = dict(_clocks)
    new[game_id] = ((_clocks.get(game_id) or ()) + ((seen, period, left, bool(running)),))[-90:]
    _clocks = new


# ----------------------------------------------------------------------
# Which end's whose. Every building starts its games the same way round, and they change
# ends each period (overtime too). So it's known before the first play's in: from the last
# game there. True where the home team starts out defending the right-hand net.
# ----------------------------------------------------------------------
_ends = {"PHI": True, "SEA": False, "CHI": True}
_ends_loaded = False
_next_ends = 0.0


def _load_ends():
    global _ends_loaded, _ends
    if _ends_loaded:
        return
    _ends_loaded = True
    try:
        with open(ENDS_FILE) as f:
            _ends = dict(_ends, **{str(k): bool(v) for k, v in json.load(f).items()})
    except (OSError, ValueError, AttributeError):
        pass


def _note_ends(data):
    """Learn it from a game's play list, as the NHL sends it."""
    global _ends
    home = ((data.get("homeTeam") or {}).get("abbrev")) if isinstance(data, dict) else None
    for p in (data.get("plays") if home else None) or ():
        side, period = p.get("homeTeamDefendingSide"), (p.get("periodDescriptor") or {}).get("number")
        if side in ("left", "right") and isinstance(period, int):
            right = (side == "right") == (period % 2 == 1)
            _load_ends()
            if _ends.get(home) != right:
                _ends = dict(_ends, **{home: right})
                _save(ENDS_FILE, lambda tmp: _write_json(tmp, _ends))
            return True
    return False


def _write_json(path, what):
    with open(path, "w") as f:
        json.dump(what, f)


def _building(g):
    return TEAM if g.get("home") else g.get("opponent")


def way(g, period):
    """+1 if we shoot at the right-hand net in this period of this game, or -1."""
    got = _plays.get(g.get("id"))
    for p in (got[1] if got else ()):
        if p.way is not None and p.period:
            return p.way if (p.period - period) % 2 == 0 else -p.way
    _load_ends()
    first = 1 if _ends.get(_building(g), True) != bool(g.get("home")) else -1
    return first if period % 2 == 1 else -first


def _look_up_ends(g):
    """For a building we haven't been in: how the last game there went."""
    home = _building(g)
    data = _get_json(SCHEDULE_URL.format(team=home), "ends", blocks=False)
    games = [x for x in (data.get("games") if isinstance(data, dict) else None) or () if isinstance(x, dict)
             and (x.get("homeTeam") or {}).get("abbrev") == home and x.get("gameState") in FINAL_STATES and not x.get("neutralSite")]
    if not games:
        return False
    return _note_ends(_get_json(PLAYS_URL.format(id=games[-1].get("id")), "ends", blocks=False) or {})


def play_list(game_id):
    """(when it was last read, the Plays, the clock readings), or None before there are any."""
    got = _plays.get(game_id)
    return None if got is None else (got[0], got[1], _clocks.get(game_id) or ())


def _parse_backup(data, game):
    """The same live fields from ESPN's scoreboard, or None if our game isn't
    in it (or hasn't started)."""
    events = data.get("events") if isinstance(data, dict) else None
    if not isinstance(events, list):
        return None
    ours = BACKUP_ABBREV.get(TEAM, TEAM)
    for ev in events:
        try:
            comp = ev["competitions"][0]
            sides = {c["team"]["abbreviation"]: c for c in comp["competitors"]}
            if ours not in sides or len(sides) != 2:
                continue
            us = int(sides[ours]["score"])
            them = int(next(c for a, c in sides.items() if a != ours)["score"])
            status = ev.get("status") or comp.get("status") or {}
            kind = status.get("type") or {}
            phase = kind.get("state")
            if phase not in ("in", "post"):
                return None
            # the same matchup can't be played twice in a day, but a wrong day's game could be listed
            start = _parse_utc((ev.get("date") or "")[:16] + ":00Z")
            if start is not None and abs(start.timestamp() - game["start_ts"]) > 6 * 3600:
                continue
            period = int(status.get("period") or 0)
            if period <= 3:
                ptype = "REG"
            elif period == 5 and game.get("game_type") != 3:
                ptype = "SO"
            else:
                ptype = "OT"
            return {
                "state": "LIVE" if phase == "in" else "FINAL",
                "us": us,
                "them": them,
                "period": period or None,
                "period_type": ptype,
                # ESPN doesn't count an intermission down - leave the clock out and
                # the face runs its own (see themes/flyers.py: _intermission_left)
                "clock": None if kind.get("name") == "STATUS_END_PERIOD" else status.get("displayClock"),
                "intermission": phase == "in" and kind.get("name") == "STATUS_END_PERIOD",
                "last_period_type": ptype if phase == "post" else None,
                "updated": time.time(),
                "source": "backup",
            }
        except (KeyError, IndexError, TypeError, ValueError, StopIteration):
            continue
    return None


# ---------------------------------------------------------------------------
# What the drawing side reads
# ---------------------------------------------------------------------------
def _merged(game):
    live = _live.get(game["id"])
    if not live:
        return game
    out = dict(game)
    for k, v in live.items():
        if v is not None:
            out[k] = v
    return out


def _ensure_loaded():
    """Read the saved schedule (and logo) the first time anything asks, so a
    radio that boots with no internet - or before the network worker's first
    pass - still knows which days are game days."""
    if not _loaded_disk_cache:
        _load_disk_cache()


def game_on(day):
    """The game on a given local date (a datetime.date), merged with the
    latest live score if there is one - or None. Postponed/cancelled games
    don't count."""
    _ensure_loaded()
    for g in _games:
        if g["start_local"].date() == day and g.get("schedule_state") in (None, "OK"):
            return _merged(g)
    return None


def today_game(now=None):
    """Today's game (by this radio's local date), or None."""
    return game_on(datetime.datetime.fromtimestamp(now if now is not None else time.time()).date())


def next_game(now=None):
    """The next game that hasn't finished yet (could be today's)."""
    now = now if now is not None else time.time()
    _ensure_loaded()
    for g in _games:
        g2 = _merged(g)
        if g2.get("state") in FINAL_STATES:
            continue
        if g["start_ts"] + LIVE_GIVE_UP_AFTER >= now and g.get("schedule_state") in (None, "OK"):
            return g2
    return None


# The NHL only lists when the broadcast starts. The puck drops a while after that, and how long
# depends on whose broadcast it is - so the radio notes it down at every game it sees start.
DROP_AFTER = {"local": 8 * 60, "national": 12 * 60, "playoffs": 20 * 60}      # to begin with
DROPS_FILE = os.path.join(CACHE_DIR, "nhl_puck_drops.json")
DROPS_KEPT = 7
ENDS_FILE = os.path.join(CACHE_DIR, "nhl_ends.json")
ENDS_AHEAD = 24 * 3600     # find out about a building this long before a game there


def _drop_kind(g):
    return "playoffs" if g.get("game_type") == 3 else "national" if g.get("national") else "local"


def _load_drops():
    global _drops
    if _drops is None:
        try:
            with open(DROPS_FILE) as f:
                _drops = {k: [float(s) for s in v][-DROPS_KEPT:] for k, v in json.load(f).items() if k in DROP_AFTER}
        except (OSError, ValueError, TypeError, AttributeError):
            _drops = {}
    return _drops


def puck_drop(g):
    """When the puck should really drop in this game (the listed time is when the broadcast starts)."""
    kind = _drop_kind(g)
    seen = _load_drops().get(kind) or []
    usual = sorted(seen + [DROP_AFTER[kind]] * (len(seen) < 3))          # the middle one of the last few
    return g["start_ts"] + (usual[(len(usual) - 1) // 2] + usual[len(usual) // 2]) / 2.0


def _note_drop(g, live):
    """The clock's just started: how long after the listed time was that?"""
    global _drops
    left = _clock_seconds(live.get("clock"))
    if live.get("period") != 1 or not live.get("clock_running") or left is None or not 1120 <= left < 1200 or g["id"] in _dropped:
        return
    late = live["updated"] - (1200 - left) - g["start_ts"]
    _dropped.add(g["id"])
    if not 0 <= late <= 3600:
        return
    new = dict(_load_drops())
    new[_drop_kind(g)] = (new.get(_drop_kind(g)) or [])[-(DROPS_KEPT - 1):] + [round(late)]
    _drops = new
    print(f"NHL: the puck dropped {late / 60:.0f} minutes after the listed time.")

    def write(path):
        with open(path, "w") as f:
            json.dump(new, f)
    _save(DROPS_FILE, write)


_dropped = set()           # games it's been noted for
THEME_LEAD = 3600          # the game-day look comes on this long before puck drop
THEME_TAIL = 2.5 * 3600    # ...and stays this long after the final horn - but not past midnight,
THEME_TAIL_LATE = 1800     # unless the horn went about then: it always gets this long
GAME_LASTS = 160 * 60      # about how long a game takes, for when nobody saw it end (the radio was off)
LIVE_STALE = 600           # a live reading older than this no longer proves the game is still on


def _midnight_after(dt):
    return datetime.datetime.combine(dt.date() + datetime.timedelta(days=1), datetime.time()).timestamp()


def theme_game(now=None):
    """The game the game-day look is for right now, or None.

    On from an hour before puck drop until two and a half hours after the
    final horn (midnight at the latest - or, if the game runs long, half an
    hour after the horn). Any other time it's just a normal day. A game that
    started last evening and is still going after midnight counts too."""
    now = now if now is not None else time.time()
    today = datetime.datetime.fromtimestamp(now).date()
    for day in (today, today - datetime.timedelta(days=1)):
        g = game_on(day)
        if g is None or now < puck_drop(g) - THEME_LEAD:
            continue
        state = g.get("state")
        if state in LIVE_STATES and now - (g.get("updated") or 0) < LIVE_STALE:
            return g                           # still being played, whatever the hour
        ended = g.get("updated") if state in FINAL_STATES else None      # the poll that saw it go final
        ended = ended or g["start_ts"] + GAME_LASTS
        if now < min(ended + THEME_TAIL, max(_midnight_after(g["start_local"]), ended + THEME_TAIL_LATE)):
            return g
    return None


def team_logo():
    """The team logo (PIL RGBA) once it's been downloaded, else None."""
    _ensure_loaded()
    return _logo


# ---------------------------------------------------------------------------
# Worker side
# ---------------------------------------------------------------------------
def _get_json(url, key, max_block=6 * 3600, blocks=True):
    """GET + JSON with a timeout, honouring 429. Returns parsed JSON or None."""
    global _blocked_until
    try:
        r = requests.get(url, timeout=REQUEST_TIMEOUT, headers={"Accept": "application/json"})
    except Exception as e:
        _log_throttled(key, f"NHL {key} fetch failed: {_net_error_text(e)}")
        return None
    code = getattr(r, "status_code", 200)
    if code == 429:
        try:
            wait = float((getattr(r, "headers", None) or {}).get("Retry-After", 300))
        except (TypeError, ValueError):
            wait = 300.0
        wait = max(60.0, min(wait, max_block))
        if blocks:
            _blocked_until = time.time() + wait
        _log_throttled(key, f"NHL {key}: asked to slow down (429) - holding off {wait:.0f}s.")
        return None
    if code != 200:
        _log_throttled(key, f"NHL {key} fetch failed: HTTP {code}")
        return None
    try:
        data = r.json()
    except Exception:
        data = None
    if data is None:
        _log_throttled(key, f"NHL {key} fetch returned something that isn't JSON.")
    return data


def _load_disk_cache():
    global _games, _loaded_disk_cache
    _loaded_disk_cache = True
    try:
        with open(SCHEDULE_CACHE) as f:
            parsed = _parse_schedule(json.load(f))
        if parsed:
            _games = parsed
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"Couldn't read the saved NHL schedule ({type(e).__name__}) - will refetch.")
    try:
        if os.path.exists(LOGO_CACHE):
            _set_logo(Image.open(LOGO_CACHE))
    except Exception:
        pass


def _save(path, write):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = path + ".tmp"
        write(tmp)
        os.replace(tmp, path)          # never leaves a half-written file behind
    except Exception as e:
        print(f"Couldn't save {os.path.basename(path)} ({type(e).__name__}).")


def _set_logo(img):
    global _logo
    img = img.convert("RGBA")
    bbox = img.getbbox()
    _logo = img.crop(bbox) if bbox else img


def _refresh_schedule():
    global _games
    data = _get_json(SCHEDULE_URL.format(team=TEAM), "schedule")
    parsed = _parse_schedule(data) if data is not None else None
    if not parsed:
        if data is not None:
            keys = list(data)[:12] if isinstance(data, dict) else type(data).__name__
            _log_throttled("schedule-shape", f"NHL schedule had no usable games (keys: {keys}).", every=86400)
        return False
    _games = parsed
    _log_recovered("schedule", "NHL schedule fetch working again.")
    def write(path):
        with open(path, "w") as f:
            json.dump(data, f)
    _save(SCHEDULE_CACHE, write)
    return True


def _refresh_logo():
    for url in LOGO_URLS:
        try:
            r = requests.get(url.format(team_lower=TEAM.lower()), timeout=REQUEST_TIMEOUT)
            if getattr(r, "status_code", 0) != 200:
                continue
            img = Image.open(BytesIO(r.content))
            img.load()
        except Exception:
            continue
        _set_logo(img)
        _save(LOGO_CACHE, lambda p: img.save(p, "PNG"))
        print(f"{TEAM} logo downloaded.")
        return True
    _log_throttled("logo", f"Couldn't download the {TEAM} logo yet - will retry later.", every=86400)
    return False


def _live_game_to_poll(now):
    """Today's game if we're inside its polling window and it isn't final."""
    today = datetime.datetime.fromtimestamp(now).date()
    for day in (today, today - datetime.timedelta(days=1)):    # a late game runs past midnight
        g = game_on(day)
        if g is None or g.get("state") in FINAL_STATES:
            continue
        if now < g["start_ts"] - LIVE_WINDOW_BEFORE or now > g["start_ts"] + LIVE_GIVE_UP_AFTER:
            continue
        return g
    return None


def _publish_live(g, live):
    global _live
    if live["state"] in FINAL_STATES:
        before = (_live.get(g["id"]) or {}).get("updated") or 0
        if live["updated"] - before > LIVE_STALE:      # nobody was looking when it ended: go by how long games take
            live = dict(live, updated=min(live["updated"], max(before, g["start_ts"] + GAME_LASTS)))
    new = dict(_live)
    new[g["id"]] = live
    _live = new


def stars(game_id):
    """The three stars, once they've been picked: ((1, "F. NAZAR", 1, False), ...) - which one, his name, 0 us / 1 them, a goalie or not."""
    return _stars.get(game_id) or ()


def _parse_stars(data):
    def words(v):
        return str((v.get("default") if isinstance(v, dict) else v) or "")
    rows = (data.get("summary") or {}).get("threeStars") if isinstance(data, dict) else None
    out = [(r.get("star") or i + 1, words(r.get("name")).upper(), 0 if words(r.get("teamAbbrev")) == TEAM else 1, r.get("position") == "G")
           for i, r in enumerate(rows or ()) if isinstance(r, dict) and words(r.get("name"))]
    return tuple(sorted(out))[:3]


def _refresh_stars(g):
    global _stars
    found = _parse_stars(_get_json(AFTER_URL.format(id=g["id"]), "stars", max_block=LIVE_BLOCK_MAX))
    if found:
        _log_recovered("stars", "NHL three stars are in.")
        _stars = {g["id"]: found}


def _refresh_plays(g):
    global _plays
    data = _get_json(PLAYS_URL.format(id=g["id"]), "plays", max_block=LIVE_BLOCK_MAX)
    plays = _parse_plays(data) if data is not None else None
    if plays is None:
        return False
    _log_recovered("plays", "NHL play list working again.")
    _note_ends(data)
    seen, clock = time.time(), data.get("clock") or {}
    if data.get("gameState") in LIVE_STATES and not clock.get("inIntermission"):
        _note_clock(g["id"], seen, (data.get("periodDescriptor") or {}).get("number"), _clock_seconds(clock.get("timeRemaining")), clock.get("running"))
    new = dict(_plays)
    new[g["id"]] = (seen, plays)
    _plays = new
    return True


def _refresh_live(g):
    data = _get_json(SCORE_URL.format(date=g["api_date"]), "live", max_block=LIVE_BLOCK_MAX)
    live = _parse_live(data, g["id"]) if data is not None else None
    if live is None:
        if data is not None:
            _log_throttled("live-shape", "NHL live score: today's game wasn't in the answer.", every=1800)
        return False
    _log_recovered("live", "NHL live score working again.")
    _log_recovered("backup-used", "NHL live score is back - done with the backup.")
    _nhl_live_ok[g["id"]] = live["updated"]
    if live["state"] in LIVE_STATES and not live["intermission"]:
        _note_clock(g["id"], live["updated"], live["period"], _clock_seconds(live["clock"]), live["clock_running"])
        _note_drop(g, live)
    _publish_live(g, live)
    return True


_nhl_live_ok = {}        # game id -> when the NHL itself last gave a live reading


def _live_age(g, now):
    """Seconds since the NHL's own feed last answered for this game."""
    return now - _nhl_live_ok.get(g["id"], 0)


def _refresh_backup(g, now):
    """The NHL hasn't given a fresh reading for a while mid-game: get the
    score from the backup instead, so the face never sits on a stale one."""
    ymd = (g.get("api_date") or "").replace("-", "")
    if len(ymd) != 8:
        return
    data = _get_json(BACKUP_URL.format(ymd=ymd), "backup", blocks=False)
    live = _parse_backup(data, g) if data is not None else None
    if live is None:
        return
    old = _live.get(g["id"]) or {}
    if old.get("state") in FINAL_STATES:
        return
    for k in ("us", "them"):
        if old.get(k) is not None and live[k] < old[k]:
            return          # the backup is a step behind what we already had - a score dipping
                            # and coming back would set off the goal light for a goal already seen
    _log_throttled("backup-used", "NHL live score isn't updating - using the backup score for now.", every=3600)
    _publish_live(g, live)


def tick(now=None):
    """Do whatever's due. Called from the network worker; returns how many
    seconds until it next needs calling."""
    global _next_schedule, _next_live, _next_logo, _next_backup, _next_plays, _next_stars, _next_ends
    now = now if now is not None else time.time()
    if not _loaded_disk_cache:
        _load_disk_cache()
    if now < _blocked_until:
        # told to slow down - but a game in progress still gets its score, from the backup
        g = _live_game_to_poll(now)
        if g is None or now < g["start_ts"]:
            return max(1.0, _blocked_until - now)
        if now >= _next_backup and _live_age(g, now) > BACKUP_AFTER:
            _refresh_backup(g, now)
            _next_backup = now + BACKUP_POLL_SECONDS
        return max(1.0, min(_blocked_until, _next_backup) - now)

    if now >= _next_schedule:
        ok = _refresh_schedule()
        _next_schedule = now + (SCHEDULE_REFRESH_SECONDS if ok else SCHEDULE_RETRY_SECONDS)

    if _logo is None and now >= _next_logo:
        _refresh_logo()
        _next_logo = now + LOGO_RETRY_SECONDS

    g = _live_game_to_poll(now)
    if g is not None and now >= _next_live:
        answered = _refresh_live(g)
        playing = (_live.get(g["id"]) or {}).get("state") in LIVE_STATES
        # (an unanswered try can take 10 s of the network worker's time - don't repeat it briskly)
        _next_live = now + (LIVE_POLL_PLAYING if playing and answered else LIVE_POLL_SECONDS)
        # once the puck should have dropped: if the NHL isn't answering, the backup does
        if now >= g["start_ts"] and now >= _next_backup and _live_age(g, time.time()) > BACKUP_AFTER:
            _refresh_backup(g, now)
            _next_backup = now + BACKUP_POLL_SECONDS
        if not playing or _next_plays < now:
            _next_plays = now + PLAYS_POLL_SECONDS / 2       # halfway to the next look at the score
        if answered and (_live.get(g["id"]) or {}).get("state") in FINAL_STATES:
            _refresh_plays(g)                                # it's just finished: how it ended
    elif g is not None and now >= _next_plays and g.get("state") in LIVE_STATES:
        answered = _refresh_plays(g)
        _next_plays = now + (PLAYS_POLL_SECONDS if answered and not g.get("intermission") else LIVE_POLL_SECONDS)

    coming = next_game(now)
    if coming is not None and coming["start_ts"] - now < ENDS_AHEAD and now >= _next_ends:
        _load_ends()
        if _building(coming) not in _ends:
            _look_up_ends(coming)
        _next_ends = now + 3600

    over = theme_game(now)
    if over is not None and (over.get("state") not in FINAL_STATES or over["id"] in _stars):
        over = None
    if over is not None and now >= _next_stars:
        _refresh_stars(over)
        _next_stars = now + (STARS_POLL_SECONDS if now - (over.get("updated") or 0) < 2700 else 900)

    waits = [_next_schedule - now]
    if over is not None:
        waits.append(_next_stars - now)
    if _logo is None:
        waits.append(_next_logo - now)
    g = _live_game_to_poll(now)
    if g is not None:
        waits.append(_next_live - now)
        if g.get("state") in LIVE_STATES:
            waits.append(_next_plays - now)
    else:
        # sleep until this game's (or the next game's) polling window opens
        upcoming = next_game(now)
        if upcoming is not None:
            waits.append(upcoming["start_ts"] - LIVE_WINDOW_BEFORE - now)
    return max(1.0, min(waits))
