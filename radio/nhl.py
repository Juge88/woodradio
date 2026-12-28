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
  * The team logo is downloaded once into cache/ and reused from then on.

Which team: NHL_TEAM = "PHI" by default; add NHL_TEAM = "XXX" to config.py to
follow another team.
"""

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

# Worker-side timing (only the worker touches these)
_next_schedule = 0.0
_next_live = 0.0
_next_logo = 0.0
_next_backup = 0.0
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


THEME_LEAD = 3600          # the game-day look comes on this long before puck drop
THEME_TAIL = 1800          # ...and stays this long after the final horn (if that's past midnight)
LIVE_STALE = 600           # a live reading older than this no longer proves the game is still on


def _midnight_after(dt):
    return datetime.datetime.combine(dt.date() + datetime.timedelta(days=1), datetime.time()).timestamp()


def theme_game(now=None):
    """The game the game-day look is for right now, or None.

    On from an hour before puck drop until midnight - or, if the game runs
    long, until half an hour after the final horn. Before that window it's
    just a normal day. A game that started last evening and is still going
    after midnight counts too."""
    now = now if now is not None else time.time()
    today = datetime.datetime.fromtimestamp(now).date()
    for day in (today, today - datetime.timedelta(days=1)):
        g = game_on(day)
        if g is None:
            continue
        start = g["start_ts"]
        if now < start - THEME_LEAD:
            continue
        until = _midnight_after(g["start_local"])
        state = g.get("state")
        if state in FINAL_STATES:
            ended = g.get("updated")           # the poll that saw it go final
            if ended:
                until = max(until, ended + THEME_TAIL)
        elif state in LIVE_STATES and now - (g.get("updated") or 0) < LIVE_STALE:
            return g                           # still being played, whatever the hour
        if now < until:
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
    new = dict(_live)
    new[g["id"]] = live
    _live = new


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
    global _next_schedule, _next_live, _next_logo, _next_backup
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

    waits = [_next_schedule - now]
    if _logo is None:
        waits.append(_next_logo - now)
    g = _live_game_to_poll(now)
    if g is not None:
        waits.append(_next_live - now)
    else:
        # sleep until this game's (or the next game's) polling window opens
        upcoming = next_game(now)
        if upcoming is not None:
            waits.append(upcoming["start_ts"] - LIVE_WINDOW_BEFORE - now)
    return max(1.0, min(waits))
