"""Settings the phone app can change - saved on the radio in
~/woodradio/settings/ (outside the code, so updates never overwrite them).

Everything here falls back to the old built-in value / config.py when a
setting has never been changed, so a radio without this folder behaves
exactly as before."""

import json
import os
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = os.path.join(BASE, "settings")
_lock = threading.RLock()
_cache = {}      # name -> (mtime, data)

DEFAULTS = {
    "settings": {
        "pin": None,              # none in the code: the first PIN entered in the app is kept (pin_ok)
        "startup_volume": 20,
        "quiet_hours": {"on": False, "start": "20:00", "end": "07:00", "max": 25},
        "weather_lat": None,
        "weather_lon": None,
        "weather_place": "",
        "eq_mode": "fuller",
        "eq_label": "The Good One",
        "eq_custom": [],          # saved custom sounds: {"name", "bass", "mids", "treble", "level"}
        "goal_delay": 30,         # seconds the Flyers goal (and the live score) wait, to line up with the TV
    },
    # Spotify mixes for the app's Mixes page and the knob's triple press.
    # The default playlist (spotify.DEFAULT_PLAYLIST_URI) always comes first.
    "mixes": [
        {"name": "Mix 1", "uri": "spotify:playlist:37i9dQZF1E8HmSTnwr8T33"},
        {"name": "Mix 2", "uri": "spotify:playlist:4dDoUCOR4KuYEZz7599ESL"},
        {"name": "Mix 3", "uri": "spotify:artist:13ZEDW6vyBF12HYcZRr4EV"},
    ],
    "birthdays": None,            # None = use BIRTHDAYS from config.py
}


def _path(name):
    return os.path.join(DIR, name + ".json")


def load(name):
    """The saved value (or its default). Re-reads the file only when it changed."""
    with _lock:
        p = _path(name)
        try:
            mtime = os.stat(p).st_mtime
        except OSError:
            return _copy(DEFAULTS.get(name))
        hit = _cache.get(name)
        if hit and hit[0] == mtime:
            return _copy(hit[1])
        try:
            with open(p) as f:
                data = json.load(f)
        except Exception:
            return _copy(hit[1]) if hit else _copy(DEFAULTS.get(name))
        if isinstance(DEFAULTS.get(name), dict) and isinstance(data, dict):
            merged = _copy(DEFAULTS[name])
            merged.update(data)
            data = merged
        _cache[name] = (mtime, data)
        return _copy(data)


_views = {}      # name -> (when, value): see view()


def view(name):
    """load() for things that ask on every frame: the same value without a
    fresh copy (don't change it), and the file is only looked at once a second.
    A change made in the app shows at once - save() clears this."""
    now = time.monotonic()
    hit = _views.get(name)
    if hit and 0 <= now - hit[0] < 1.0:
        return hit[1]
    v = load(name)
    _views[name] = (now, v)
    return v


def save(name, data):
    with _lock:
        os.makedirs(DIR, exist_ok=True)
        p = _path(name)
        tmp = p + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, p)
        _cache.pop(name, None)
        _views.pop(name, None)


def get(key, default=None):
    v = load("settings").get(key)
    return default if v is None else v


def put(**changes):
    with _lock:
        s = load("settings")
        s.update(changes)
        save("settings", s)
        return s


def pin_ok(entered):
    """True if this is the radio's PIN. With none saved yet, the first PIN
    entered (4+ digits) becomes the PIN."""
    entered = str(entered or "")
    with _lock:
        saved = get("pin")
        if saved:
            return entered == str(saved)
        if len(entered) < 4 or not entered.isdigit():
            return False
        put(pin=entered)
        return True


def _copy(x):
    return json.loads(json.dumps(x)) if x is not None else None


# ---------------------------------------------------------------------------
# Small helpers other parts of the radio use
# ---------------------------------------------------------------------------
def birthdays(fallback):
    """[(name, month, day), ...] - from the app if it has been used, else config.py."""
    b = load("birthdays")
    if b is None:
        return fallback
    out = []
    for e in b:
        try:
            out.append((str(e["name"]), int(e["month"]), int(e["day"])))
        except Exception:
            pass
    return out


def goal_delay():
    """Seconds the game-day look holds back the live score and the goal celebration."""
    try:
        return max(0, min(180, int(get("goal_delay", 30))))
    except (TypeError, ValueError):
        return 30


def quiet_max_volume(now=None):
    """The volume cap right now if quiet hours are on and it's within them, else None."""
    q = get("quiet_hours") or {}
    if not q.get("on"):
        return None
    t = time.localtime(now if now is not None else time.time())
    cur = t.tm_hour * 60 + t.tm_min

    def mins(s):
        h, m = str(s).split(":")
        return int(h) * 60 + int(m)
    try:
        a, b = mins(q.get("start", "20:00")), mins(q.get("end", "07:00"))
    except Exception:
        return None
    inside = (a <= cur < b) if a <= b else (cur >= a or cur < b)
    return int(q.get("max", 25)) if inside else None
