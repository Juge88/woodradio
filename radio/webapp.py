"""The radio's phone app: a small web app served on the home Wi-Fi at
http://radio.local:8080 (add it to the phone's home screen).

Runs on a background thread inside the radio program, so it sees exactly what
the radio sees. Anything that needs root (sound settings, restarts, power,
Bluetooth, logs, installing updates' system parts) goes through ONE fixed
helper, /usr/local/bin/woodradio-admin, installed by tools/app_setup.sh and
allowed by sudo for exactly that one program.

Updates, restarts, power, backups and the Spotify sign-in need the PIN
(settings: "pin"); everything else is open to anyone on the home Wi-Fi."""

import datetime
import json
import os
import re
import secrets
import subprocess
import tarfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import requests

from radio import settings
import radio.controls as controls
import radio.health as health
import radio.network as network
import radio.nowplaying as nowplaying
import radio.spotify as spotify
import radio.state as state
import themes
import themes.base as theme_base

PORT = 8080
HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)                       # ~/woodradio
HOME = os.path.dirname(BASE)
ADMIN = "/usr/local/bin/woodradio-admin"
UPLOAD = "/tmp/woodradio-upload.tar.gz"
BACKUP = os.path.join(HOME, "woodradio-before-update.tar.gz")
MAX_UPLOAD = 300 * 1024 * 1024

# ---------------------------------------------------------------------------
# Sound presets shown in the app (first = the one that sounds good)
# ---------------------------------------------------------------------------
PRESETS = [
    ("fuller", "The Good One", "Warm and clean with real depth. The everyday sound."),
    ("deep", "Deep", "The Good One with real low bass at everyday volume. It eases off by itself as you turn it up."),
    ("natural", "Natural", "The same tuning with a little less bass."),
    ("vocals", "Vocals", "Voices and guitars a touch more forward."),
    ("softer", "Softer Top", "Relaxed highs for long listening."),
    ("bass", "Hip-Hop", "Heavy low end for rap and 808s, a little quieter overall."),
]

THEME_LABELS = [
    (None, "Automatic"), ("off", "Plain"), ("halloween", "Halloween"),
    ("thanksgiving", "Thanksgiving"), ("christmas", "Christmas"), ("newyear", "New Year's"),
    ("valentines", "Valentine's"), ("stpats", "St. Patrick's"), ("easter", "Easter"),
    ("mothersday", "Mother's Day"), ("fathersday", "Father's Day"), ("july4", "4th of July"),
    ("birthday", "Birthday"), ("flyers", "Flyers game night"), ("daytona", "Daytona"), ("raceday", "Race day"),
    ("indy", "Indy 500"),
]


def _admin(*args, timeout=60):
    """Run the root helper. Returns (ok, output)."""
    try:
        r = subprocess.run(["sudo", "-n", ADMIN] + [str(a) for a in args],
                           capture_output=True, text=True, timeout=timeout)
        out = (r.stdout + r.stderr).strip()
        if r.returncode != 0 and ("password" in out.lower() or "not allowed" in out.lower()
                                  or "no such file" in out.lower()):
            out = "The app's one-time setup hasn't been run on the radio (tools/app_setup.sh)."
        return r.returncode == 0, out
    except Exception as e:
        return False, str(e)


# ---------------------------------------------------------------------------
# Now playing / controls
# ---------------------------------------------------------------------------
def _page_version():
    """Changes whenever an update brings a new app page, so an open app can
    reload itself instead of carrying on with the old one."""
    try:
        return int(os.stat(os.path.join(HERE, "webapp.html")).st_mtime)
    except OSError:
        return 0


def _now_playing():
    now = time.time()
    snap = network._playback_snapshot
    pb = network._believable_playback(snap, now)
    out = {"playing": False, "volume": int(state._current_volume), "asleep": bool(state.sleeping),
           "quiet_cap": settings.quiet_max_volume(), "sleep_timer": _sleep["until"] or None,
           "page": _page_version(), "signin": spotify.sign_in_state(now),
           "backup": settings.view("settings").get("last_backup")}
    if pb and pb.get("item"):
        item = pb["item"]
        dur = float(item.get("duration_ms") or 0)
        prog = float(snap[1]) + (now - snap[2]) * 1000.0 if pb.get("is_playing") else float(snap[1])
        imgs = (item.get("album") or {}).get("images") or []
        out.update(playing=bool(pb.get("is_playing")), name=item.get("name") or "",
                   artist=", ".join(a.get("name", "") for a in item.get("artists") or []),
                   album=(item.get("album") or {}).get("name") or "",
                   art=imgs[0]["url"] if imgs else None,
                   progress=min(prog, dur) / 1000.0 if dur else 0, duration=dur / 1000.0)
    else:
        local = nowplaying.playback()
        if local and local.get("item", {}).get("name"):
            out.update(name=local["item"]["name"], paused=True,
                       artist=", ".join(a["name"] for a in local["item"]["artists"]))
    return out


def _control(action, value=None):
    if action == "toggle":
        spotify.touch_play_pause()
    elif action == "next":
        spotify.touch_next_track()
    elif action == "prev":
        spotify.touch_previous_track()
    elif action == "volume":
        v = max(0, min(100, int(value)))
        cap = settings.quiet_max_volume()
        if cap is not None:
            v = min(v, cap)
        state._current_volume = v
        state._volume_last_change_ts = time.time()
        state._volume_touch_ts = time.time()
        controls._send_volume()
    elif action == "wake":
        if state.sleeping:
            state.sleeping = False
    elif action == "sleep":
        if not state.sleeping:
            state._sleep_entered_ts = time.time()
            state._sleep_generation += 1
            state.sleeping = True
    else:
        raise ValueError("unknown action")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Sleep timer: fade out over the last 30 s, then the radio goes to sleep
# ---------------------------------------------------------------------------
_sleep = {"until": 0.0, "gen": 0}


def _set_sleep_timer(minutes):
    _sleep["gen"] += 1
    gen = _sleep["gen"]
    if not minutes:
        _sleep["until"] = 0.0
        return {"ok": True, "sleep_timer": None}
    _sleep["until"] = time.time() + float(minutes) * 60

    def run():
        while _sleep["gen"] == gen and time.time() < _sleep["until"] - 30:
            time.sleep(1)
        if _sleep["gen"] != gen:
            return
        start = int(state._current_volume)
        for i in range(1, 7):                       # gentle fade over the last 30 s
            if _sleep["gen"] != gen:
                return
            time.sleep(5)
            _control("volume", max(0, round(start * (1 - i / 7.0))))
        if _sleep["gen"] == gen:
            _sleep["until"] = 0.0
            _control("sleep")
    threading.Thread(target=run, daemon=True, name="sleep-timer").start()
    return {"ok": True, "sleep_timer": _sleep["until"]}


# ---------------------------------------------------------------------------
# Sound
# ---------------------------------------------------------------------------
def _num(x, lo, hi):
    return max(lo, min(hi, round(float(x), 1)))


LOUD_FILE = os.path.join(settings.DIR, "loud")     # "1" = Louder on; tools/eq.sh reads it


def _loud_on():
    try:
        with open(LOUD_FILE) as f:
            return f.read(1) == "1"
    except OSError:
        return False


def _sound_in_use():
    """The sound that's actually on, read from the audio setup itself (the
    app's own note of it can be missing if it was set by hand)."""
    try:
        with open("/etc/asound.conf") as f:
            m = re.match(r"# radio-eq: (\w+)", f.readline())
            return m.group(1) if m else None
    except OSError:
        return None


def _eq_state():
    s = settings.load("settings")
    return {"presets": [{"mode": m, "name": n, "about": a} for m, n, a in PRESETS],
            "custom": s.get("eq_custom") or [], "current": s.get("eq_mode"), "label": s.get("eq_label"),
            "sliders": s.get("eq_sliders"), "loud": _loud_on()}


def _set_loud(on):
    """Switch Louder on or off, keeping whichever sound is on now."""
    s = settings.load("settings")
    mode = s.get("eq_mode") or _sound_in_use() or "fuller"
    sl = s.get("eq_sliders") if mode == "custom" else None
    if mode == "custom" and not sl:
        mode = "fuller"
    was = _loud_on()
    os.makedirs(settings.DIR, exist_ok=True)
    with open(LOUD_FILE, "w") as f:
        f.write("1" if on else "0")
    if mode == "custom":
        ok, out = _admin("eq", "custom", sl["bass"], sl["mids"], sl["treble"], sl["level"])
    else:
        ok, out = _admin("eq", mode)
    if ok and on and "leaving Louder off" in out:
        ok, out = False, "This radio is missing the piece Louder needs."
    if not ok:
        with open(LOUD_FILE, "w") as f:
            f.write("1" if was else "0")
        return {"ok": False, "error": out}
    threading.Thread(target=_blip_to_apply, daemon=True).start()
    return {"ok": True, "loud": bool(on)}


def _apply_eq(body):
    if "loud" in body:
        return _set_loud(bool(body["loud"]))
    if body.get("mode") in [m for m, _, _ in PRESETS]:
        mode = body["mode"]
        label = dict((m, n) for m, n, _ in PRESETS)[mode]
        ok, out = _admin("eq", mode)
        sliders = None
    else:
        c = body.get("custom") or {}
        sliders = {k: _num(c.get(k, 0), lo, hi) for k, lo, hi in
                   (("bass", -6, 4), ("mids", -4, 4), ("treble", -6, 4), ("level", -12, 0))}
        ok, out = _admin("eq", "custom", sliders["bass"], sliders["mids"], sliders["treble"], sliders["level"])
        mode, label = "custom", body.get("name") or "Custom"
    if not ok:
        return {"ok": False, "error": out}
    settings.put(eq_mode=mode, eq_label=label, eq_sliders=sliders)
    threading.Thread(target=_blip_to_apply, daemon=True).start()
    return {"ok": True, "label": label}


def _blip_to_apply():
    """New sound settings take effect when the player re-opens the speaker -
    a quick pause/resume does that, no restart needed."""
    try:
        local = nowplaying.playback()
        playing = bool(local and local.get("is_playing"))
        if not playing:
            snap = network._playback_snapshot[0]
            playing = bool(snap and snap.get("is_playing") and spotify._playback_on_radio(snap))
        if not playing:
            return
        dev = spotify._find_radio_device_id()
        if not dev:
            return
        spotify._pause_quietly(dev)
        time.sleep(1.2)
        spotify.sp.start_playback(device_id=dev)
    except Exception as e:
        print(f"Sound change resume: {e}")


def _save_custom(body):
    name = (body.get("name") or "").strip()[:30]
    if not name:
        raise ValueError("needs a name")
    c = body.get("custom") or {}
    entry = {"name": name}
    for k, lo, hi in (("bass", -6, 4), ("mids", -4, 4), ("treble", -6, 4), ("level", -12, 0)):
        entry[k] = _num(c.get(k, 0), lo, hi)
    s = settings.load("settings")
    lst = [e for e in (s.get("eq_custom") or []) if e.get("name") != name]
    lst.append(entry)
    settings.put(eq_custom=lst)
    return _eq_state()


def _delete_custom(name):
    s = settings.load("settings")
    settings.put(eq_custom=[e for e in (s.get("eq_custom") or []) if e.get("name") != name])
    return _eq_state()


# ---------------------------------------------------------------------------
# Mixes
# ---------------------------------------------------------------------------
LINK_RE = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z]+/)?|spotify:)(playlist|album|artist|show)[/:]([A-Za-z0-9]{22})")


def _mixes():
    d = settings.load("default_mix")
    name = d.get("name") if isinstance(d, dict) and d.get("uri") else None
    return {"mixes": settings.load("mixes") or [], "default": spotify.default_uri(),
            "default_name": name or "Radio playlist"}


def _mix_action(body):
    mixes = settings.load("mixes") or []
    act = body.get("action")
    i = body.get("index")
    if act == "add":
        m = LINK_RE.search(body.get("link") or "")
        if not m:
            raise ValueError("That doesn't look like a Spotify playlist, album or artist link.")
        mixes.append({"name": (body.get("name") or "").strip()[:40] or "New mix",
                      "uri": f"spotify:{m.group(1)}:{m.group(2)}"})
    elif act == "setdefault":
        # a mix in the list becomes the default; the old default takes its place in the list
        i = int(i)
        old = _mixes()
        new = mixes[i]
        mixes[i] = {"name": old["default_name"], "uri": old["default"]}
        settings.save("default_mix", {"name": new["name"], "uri": new["uri"]})
    elif act == "newdefault":
        m = LINK_RE.search(body.get("link") or "")
        if not m:
            raise ValueError("That doesn't look like a Spotify playlist, album or artist link.")
        old = _mixes()
        uri = f"spotify:{m.group(1)}:{m.group(2)}"
        if uri != old["default"] and not any(x.get("uri") == old["default"] for x in mixes):
            mixes.append({"name": old["default_name"], "uri": old["default"]})
        settings.save("default_mix", {"name": (body.get("name") or "").strip()[:40] or "Radio playlist", "uri": uri})
    elif act == "rename_default":
        d = _mixes()
        settings.save("default_mix", {"name": (body.get("name") or "").strip()[:40] or d["default_name"], "uri": d["default"]})
    elif act == "rename":
        mixes[int(i)]["name"] = (body.get("name") or "").strip()[:40] or mixes[int(i)]["name"]
    elif act == "delete":
        mixes.pop(int(i))
    elif act in ("up", "down"):
        i = int(i)
        j = i - 1 if act == "up" else i + 1
        if 0 <= j < len(mixes):
            mixes[i], mixes[j] = mixes[j], mixes[i]
    elif act == "play":
        uri = body.get("uri") or (mixes[int(i)]["uri"] if i is not None else None)
        name = body.get("name") or (mixes[int(i)]["name"] if i is not None else None)
        threading.Thread(target=spotify.play_uri, args=(uri, name), daemon=True).start()
        return _mixes()
    else:
        raise ValueError("unknown action")
    settings.save("mixes", mixes)
    spotify._playlists["index"] = 0
    return _mixes()


# ---------------------------------------------------------------------------
# Themes
# ---------------------------------------------------------------------------
def _themes():
    owner = themes.look_theme()
    out = {"themes": [{"id": t, "name": n} for t, n in THEME_LABELS],
           "override": theme_base._theme_override, "night": theme_base._night_override,
           "showing": getattr(owner, "NAME", None)}
    if out["override"] == "raceday":                       # which track, and what others there are
        track, night = themes.raceday.previewing()
        out.update(tracks=themes.raceday.picks(), track=track, night=night)
    return out


def _set_theme(body):
    choice = body.get("theme")
    night = body.get("night")          # True / False / None (= real sunrise/sunset)
    if choice not in [t for t, _ in THEME_LABELS]:
        raise ValueError("unknown theme")
    if choice == "flyers":
        night = True                   # game nights are night-only
    theme_base._theme_override_since = time.time()     # = show off all its animations for a few minutes
    if choice == "raceday":
        themes.raceday.pick(body.get("track"), night, theme_base._theme_override_since)
        night = None                   # a race has its own time of day
    theme_base._theme_override = choice
    theme_base._night_override = night
    previewing = choice is not None or night is not None
    theme_base._theme_override_expires_at = controls._next_theme_boundary() if previewing else None
    if state.sleeping:
        state.sleeping = False
    return _themes()


# ---------------------------------------------------------------------------
# Birthdays
# ---------------------------------------------------------------------------
def _birthdays():
    b = settings.load("birthdays")
    if b is None:
        from themes.birthday import BIRTHDAYS
        b = [{"name": n, "month": m, "day": d} for n, m, d in BIRTHDAYS]
    return {"birthdays": b}


def _save_birthdays(body):
    out = []
    for e in body.get("birthdays") or []:
        name = str(e.get("name", "")).strip()[:30]
        m, d = int(e.get("month")), int(e.get("day"))
        if name and 1 <= m <= 12 and 1 <= d <= 31:
            out.append({"name": name, "month": m, "day": d})
    settings.save("birthdays", out)
    return {"birthdays": out}


# ---------------------------------------------------------------------------
# Settings (weather place, start-up volume, quiet hours)
# ---------------------------------------------------------------------------
def _settings_view():
    s = settings.load("settings")
    return {"startup_volume": s.get("startup_volume"), "quiet_hours": s.get("quiet_hours"),
            "weather_place": s.get("weather_place") or "", "sleep_timer": _sleep["until"] or None,
            "goal_delay": settings.goal_delay(), "weather_fx": s.get("weather_fx", "auto") != "off"}


def _save_settings(body):
    changes = {}
    if "startup_volume" in body:
        changes["startup_volume"] = int(_num(body["startup_volume"], 0, 100))
    if "quiet_hours" in body:
        q = body["quiet_hours"] or {}
        for k in ("start", "end"):
            if not re.fullmatch(r"\d{1,2}:\d{2}", str(q.get(k, ""))):
                raise ValueError("times look like 20:00")
        changes["quiet_hours"] = {"on": bool(q.get("on")), "start": q["start"], "end": q["end"],
                                  "max": int(_num(q.get("max", 25), 0, 100))}
    if "goal_delay" in body:
        changes["goal_delay"] = int(_num(body["goal_delay"], 0, 180))
    if "weather_fx" in body:                  # the real weather on the screen, on or off
        changes["weather_fx"] = "auto" if body["weather_fx"] else "off"
    if "weather_preview" in body:             # show one kind for a minute and a half ("" stops it)
        from radio import weatherfx
        k = str(body["weather_preview"] or "")
        if k and k not in weatherfx.KINDS:
            raise ValueError("Unknown weather.")
        changes["weather_preview"] = {"kind": k, "until": time.time() + weatherfx.PREVIEW_SECONDS} if k else {}
    if body.get("zip"):
        from config import WEATHER_API_KEY
        z = re.sub(r"[^0-9]", "", str(body["zip"]))[:5]
        r = requests.get("https://api.openweathermap.org/geo/1.0/zip",
                         params={"zip": f"{z},US", "appid": WEATHER_API_KEY}, timeout=8)
        if r.status_code != 200:
            raise ValueError("Couldn't find that ZIP code.")
        g = r.json()
        changes.update(weather_lat=g["lat"], weather_lon=g["lon"], weather_place=f"{g.get('name', z)} ({z})")
    if changes:
        settings.put(**changes)
    return _settings_view()


# ---------------------------------------------------------------------------
# Health + logs
# ---------------------------------------------------------------------------
_health_cache = {"ts": 0.0, "data": None}


def _health():
    now = time.time()
    if now - _health_cache["ts"] > 8 or _health_cache["data"] is None:
        d = health._sample_fast()
        d.update(health._sample_slow())
        health._sys.update(d)
        health.start_spotify_check()
        sys_rows = health.system_rows(health._sys)
        sp_rows = health.spotify_rows(now)
        au_rows = health.audio_rows(now)
        note, lvl = health.advice(sys_rows, sp_rows, now)

        def rows(rs):
            return [{"label": a, "value": b, "level": c} for a, b, c in rs if a]
        _health_cache.update(ts=now, data={
            "summary": note, "level": lvl,
            "spotify": rows(health.spotify_page(sp_rows)),
            "pi": rows(health.pi_page(sys_rows, sp_rows)),
            "audio": rows(au_rows)})
    return _health_cache["data"]


def _logs():
    ok, out = _admin("logs", timeout=20)
    return {"ok": ok, "log": out}


# ---------------------------------------------------------------------------
# Bluetooth
# ---------------------------------------------------------------------------
def _bluetooth():
    ok, out = _admin("bt-status", timeout=15)
    if not ok:
        return {"ok": False, "error": out}
    info = {"ok": True, "visible": "Discoverable: yes" in out, "on": "Powered: yes" in out, "connected": []}
    for line in out.splitlines():
        if line.startswith("Device "):
            parts = line.split(" ", 2)
            info["connected"].append(parts[2] if len(parts) > 2 else parts[-1])
    return info


# ---------------------------------------------------------------------------
# Updates from the phone
# ---------------------------------------------------------------------------
_update = {"state": "idle", "msg": "", "ts": 0.0, "touched": False}       # touched: the new files have started going in


def _check_tarball(path):
    with tarfile.open(path, "r:gz") as tf:
        members = tf.getmembers()
    if not members:
        raise ValueError("That file is empty.")
    for m in members:
        n = m.name
        if not (n == "woodradio" or n.startswith("woodradio/")) or ".." in n.split("/") or n.startswith("/"):
            raise ValueError("That isn't a radio update file.")
    if not any(m.name == "woodradio/main.py" for m in members):
        raise ValueError("That isn't a radio update file (no main.py inside).")
    return members


def _install_update():
    try:
        _update.update(state="checking", msg="Checking the file...", ts=time.time(), touched=False)
        members = _check_tarball(UPLOAD)
        _update.update(state="backup", msg="Saving a copy of the current version...")
        subprocess.run(["tar", "czf", BACKUP, "-C", HOME, "--exclude=__pycache__",
                        "--exclude=woodradio/settings", "--exclude=woodradio/.cache*", os.path.basename(BASE)],
                       check=True, timeout=600)
        has_post = any(m.name == "woodradio/tools/post_update.sh" for m in members)
        _update.update(state="installing", msg="Installing...", touched=True)
        _extract(UPLOAD, members)
        if has_post and os.path.exists(os.path.join(BASE, "tools", "post_update.sh")):
            _update.update(msg="Finishing system changes...")
            ok, out = _admin("post-update", timeout=900)
            print(f"post_update: {'ok' if ok else 'FAILED'} {out[-300:]}")
        _update.update(state="restarting", msg="Restarting the radio...", ts=time.time())
        time.sleep(1.5)
        _admin("restart-radio")
    except Exception as e:
        traceback.print_exc()
        _update.update(state="failed", msg=f"Update didn't install: {e}", ts=time.time())


def _extract(path, members):
    with tarfile.open(path, "r:gz") as tf:
        for m in members:
            rel = m.name.split("/", 1)[1] if "/" in m.name else ""
            if not rel or rel == "config.py" or rel.startswith(("settings/", ".cache")) or not (m.isfile() or m.isdir()):
                continue
            m.name = rel
            dest = os.path.join(BASE, rel)
            if m.isfile() and os.path.lexists(dest) and not os.path.isdir(dest):
                os.remove(dest)                 # a fresh file, not written over one that's in use (radio/native)
            try:
                tf.extract(m, BASE, filter="data")
            except TypeError:                   # older Python without the filter option
                tf.extract(m, BASE)


def _rollback():
    if not os.path.exists(BACKUP):
        raise ValueError("No saved copy to go back to.")
    _update.update(state="installing", msg="Going back to the previous version...", ts=time.time())

    def run():
        try:
            members = _check_tarball(BACKUP)
            _extract(BACKUP, members)
            _update.update(state="restarting", msg="Restarting the radio...")
            time.sleep(1.5)
            _admin("restart-radio")
        except Exception as e:
            _update.update(state="failed", msg=f"Couldn't go back: {e}")
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True}


def _autoupdate_info():
    try:
        from radio import autoupdate
        return autoupdate.info()
    except Exception as e:
        return {"error": str(e), "version": 0}


def _version_info():
    try:
        st = os.stat(os.path.join(BASE, "main.py"))
        installed = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%b %d, %I:%M %p")
    except OSError:
        installed = "?"
    return {"installed": installed, "backup": os.path.exists(BACKUP)}


# ---------------------------------------------------------------------------
# Spotify sign-in (radio/spotify.py says why it's needed every six months)
# ---------------------------------------------------------------------------
def _signin_view():
    return dict(spotify.sign_in_state(), link=spotify.sign_in_link(), lands_on=spotify.SPOTIFY_REDIRECT_URI)


# ---------------------------------------------------------------------------
# Backup: one file with everything the radio would need on a new memory card.
# tools/backup.sh gathers it (as root), tools/restore.sh inside it puts it back.
# It's built in memory, waits there while the phone saves it, then goes away.
# ---------------------------------------------------------------------------
BACKUP_OUT = "/dev/shm/woodradio-backup.tar.gz"      # tools/woodradio-admin.sh writes it here
BACKUP_WAITS = 20 * 60
_bk = {"token": None, "name": "", "size": 0, "saved": False, "sent": 0, "sending": 0}
_bk_lock = threading.Lock()


def _backup_view():
    return {"last": settings.get("last_backup"), "size": _bk["size"],
            "saved": _bk["saved"], "sending": _bk["sending"] > 0, "sent": _bk["sent"]}


def _backup_make(ip):
    if not _bk_lock.acquire(blocking=False):
        raise ValueError("It's already putting one together. Give it a few seconds.")
    try:
        _bk.update(token=None, saved=False, sent=0)
        ok, out = _admin("backup", timeout=300)
        if not ok:
            print(f"Backup didn't work: {out[-400:]}")
            raise ValueError("The radio couldn't put the backup together. Send Claude the log from the Health page.")
        token = secrets.token_urlsafe(12)                     # (backup.sh has already read it back and checked it's all there)
        name = f"radio-backup-{datetime.date.today():%Y-%m-%d}.tar.gz"
        _bk.update(token=token, name=name, size=os.path.getsize(BACKUP_OUT))
        t = threading.Timer(BACKUP_WAITS, _backup_drop, args=(token,))
        t.daemon = True
        t.start()
        return {"ok": True, "path": f"/backup/{token}/{name}", "name": name, "size": _bk["size"], "ip": ip}
    except OSError as e:
        print(f"Backup went missing: {e}")
        raise ValueError("The backup didn't come out right. Try once more.")
    finally:
        _bk_lock.release()


def _backup_drop(token):
    if _bk["token"] == token:
        _bk["token"] = None
        try:
            os.remove(BACKUP_OUT)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "WoodRadio/1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _pin_ok(self):
        return settings.pin_ok(self.headers.get("X-Pin"))

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000:
            raise ValueError("too big")
        return json.loads(self.rfile.read(n) or b"{}")

    def _send_backup(self, path):
        """The waiting backup, to whoever has its one-off address (it's handed out for the PIN)."""
        parts = path.split("/")
        if len(parts) != 4 or not _bk["token"] or not secrets.compare_digest(parts[2].encode(), _bk["token"].encode()):
            return self._send(404, b"This backup link has run out. Make a new one in the Radio app: More, Backup.",
                              "text/plain; charset=utf-8")
        with open(BACKUP_OUT, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f'attachment; filename="{_bk["name"]}"')
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            sent = _bk["sent"] = 0
            _bk["sending"] += 1
            try:
                while True:
                    chunk = f.read(1 << 17)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    sent += len(chunk)
                    _bk["sent"] = sent
            finally:
                _bk["sending"] -= 1
        _bk["saved"] = True
        settings.put(last_backup=time.time())

    def do_GET(self):
        u = urlparse(self.path)
        if u.path.startswith("/backup/"):
            try:
                return self._send_backup(u.path)
            except OSError:                      # the phone hung up partway, or it was tidied away
                self.close_connection = True
                return
        try:
            if u.path in ("/", "/index.html"):
                with open(os.path.join(HERE, "webapp.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/manifest.json":
                return self._send(200, {"name": "Radio", "short_name": "Radio", "start_url": "/",
                                        "display": "standalone", "background_color": "#111112",
                                        "theme_color": "#111112",
                                        "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png"}]},
                                  "application/manifest+json")
            if u.path == "/icon.png":
                return self._send(200, _icon(), "image/png")
            if u.path == "/aeroflow.ttf":
                for fp in (os.path.expanduser("~/.fonts/Aeroflow-Regular.ttf"), "/home/juge88/.fonts/Aeroflow-Regular.ttf"):
                    if os.path.exists(fp):
                        with open(fp, "rb") as f:
                            return self._send(200, f.read(), "font/ttf")
                return self._send(404, {"error": "font not found"})
            if u.path == "/logo.png":
                return self._send(200, _logo(), "image/png")
            routes = {"/api/now": _now_playing, "/api/eq": _eq_state, "/api/mixes": _mixes,
                      "/api/themes": _themes, "/api/birthdays": _birthdays, "/api/settings": _settings_view,
                      "/api/health": _health, "/api/logs": _logs, "/api/freezes": _freezes, "/api/alerts": _alerts_view, "/api/bluetooth": _bluetooth,
                      "/api/update": lambda: dict(_update, **_version_info()), "/api/autoupdate": _autoupdate_info,
                      "/api/spotify": _signin_view, "/api/backup": _backup_view}
            if u.path in routes:
                return self._send(200, routes[u.path]())
            self._send(404, {"error": "not found"})
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"ok": False, "error": str(e)})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            if u.path == "/api/update":
                if not self._pin_ok():
                    return self._send(403, {"ok": False, "error": "Wrong PIN"})
                if _update["state"] in ("checking", "backup", "installing", "restarting") \
                        and time.time() - _update["ts"] < 600:
                    return self._send(409, {"ok": False, "error": "An update is already installing."})
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= MAX_UPLOAD:
                    return self._send(400, {"ok": False, "error": "No file, or it's too big."})
                with open(UPLOAD, "wb") as f:
                    left = n
                    while left:
                        chunk = self.rfile.read(min(1 << 20, left))
                        if not chunk:
                            break
                        f.write(chunk)
                        left -= len(chunk)
                _update.update(state="checking", msg="Received - checking...", ts=time.time())
                threading.Thread(target=_install_update, daemon=True, name="update").start()
                return self._send(200, {"ok": True})
            body = self._body()
            if u.path == "/api/control":
                return self._send(200, _control(body.get("action"), body.get("value")))
            if u.path == "/api/sleep-timer":
                return self._send(200, _set_sleep_timer(body.get("minutes")))
            if u.path == "/api/eq":
                act = body.get("action", "apply")
                if act == "save":
                    return self._send(200, _save_custom(body))
                if act == "delete":
                    return self._send(200, _delete_custom(body.get("name")))
                return self._send(200, _apply_eq(body))
            if u.path == "/api/mixes":
                return self._send(200, _mix_action(body))
            if u.path == "/api/themes":
                return self._send(200, _set_theme(body))
            if u.path == "/api/birthdays":
                return self._send(200, _save_birthdays(body))
            if u.path == "/api/settings":
                return self._send(200, _save_settings(body))
            if u.path == "/api/alerts":
                return self._send(200, _alerts_save(body))
            if u.path == "/api/bluetooth":
                act = body.get("action")
                if act not in ("visible-on", "visible-off", "disconnect"):
                    raise ValueError("unknown action")
                ok, out = _admin("bt-" + act, timeout=20)
                return self._send(200, dict(_bluetooth(), done=ok, msg=out[-200:]))
            if u.path == "/api/autoupdate":                  # updates from GitHub (radio/autoupdate.py)
                from radio import autoupdate
                act = body.get("action")
                if act == "check":
                    autoupdate.check_soon()
                    return self._send(200, dict(_autoupdate_info(), busy=True))
                if act == "auto":
                    settings.put(auto_update=bool(body.get("on")))
                    return self._send(200, _autoupdate_info())
                if act == "install":
                    if not self._pin_ok():
                        return self._send(403, {"ok": False, "error": "Wrong PIN"})
                    return self._send(200, autoupdate.install_now())
                raise ValueError("unknown action")
            if u.path in ("/api/system", "/api/rollback", "/api/spotify", "/api/backup"):
                if not self._pin_ok():
                    return self._send(403, {"ok": False, "error": "Wrong PIN"})
                if u.path == "/api/spotify":
                    done = spotify.finish_sign_in(body.get("address"))
                    return self._send(200, dict(_signin_view(), ok=True, **done))
                if u.path == "/api/backup":
                    return self._send(200, _backup_make(self.connection.getsockname()[0]))
                if u.path == "/api/rollback":
                    return self._send(200, _rollback())
                act = body.get("action")
                if act == "poweroff":
                    state.power_off_requested = True          # the radio's own safe power-off (note on screen)
                    return self._send(200, {"ok": True})
                if act not in ("restart-radio", "restart-spotify", "reboot"):
                    raise ValueError("unknown action")
                self._send(200, {"ok": True})
                threading.Timer(1.0, _admin, args=(act,)).start()
                return
            self._send(404, {"error": "not found"})
        except ValueError as e:
            self._send(400, {"ok": False, "error": str(e)})
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"ok": False, "error": str(e)})


_icon_png = None


def _icon():
    """A small dial icon in the radio's night colors for the phone's home screen."""
    global _icon_png
    if _icon_png is None:
        import io
        from PIL import Image, ImageDraw
        s = 512
        img = Image.new("RGB", (s, s), (17, 17, 18))
        d = ImageDraw.Draw(img)
        d.ellipse([96, 96, 416, 416], fill=(26, 26, 28), outline=(250, 240, 225), width=12)
        for k in range(11):
            import math
            a = math.radians(225 - k * 27)
            r1, r2 = 150, 128 if k % 5 == 0 else 138
            d.line([(256 + r1 * math.cos(a), 256 - r1 * math.sin(a)),
                    (256 + r2 * math.cos(a), 256 - r2 * math.sin(a))], fill=(250, 232, 200), width=6)
        d.line([(256, 256), (256 + 110 * 0.5, 256 - 110 * 0.866)], fill=(206, 46, 38), width=12)
        d.ellipse([236, 236, 276, 276], fill=(206, 46, 38))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        _icon_png = buf.getvalue()
    return _icon_png


_logo_png = None
LOGO_APP_COLOR = (226, 62, 50)     # the radio's needle / ON AIR red, a touch brighter for a black screen


def _logo():
    """The Gwaltney script logo, in the radio's red, on a see-through background."""
    global _logo_png
    if _logo_png is None:
        import io
        from PIL import Image
        from PIL import ImageFilter
        import numpy as np
        src = os.path.join(os.path.dirname(HERE), "gwaltney_logo.png")
        arr = 255 - np.array(Image.open(src).convert("L")).astype(np.int16)
        arr[arr < 40] = 0                                  # faint specks in the file
        mask = Image.fromarray(arr.clip(0, 255).astype(np.uint8), mode="L")
        mask = mask.crop(mask.point(lambda p: 255 if p > 60 else 0).getbbox())
        mask = mask.filter(ImageFilter.MaxFilter(3))       # a touch bolder, like the radio's face
        w = 560
        mask = mask.resize((w, max(1, int(w * mask.height / mask.width))), Image.LANCZOS)
        img = Image.new("RGBA", mask.size, LOGO_APP_COLOR + (0,))
        img.putalpha(mask)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        _logo_png = buf.getvalue()
    return _logo_png


# ---------------------------------------------------------------------------
# Phone alerts - pushed through ntfy (free app, no account): heat, power,
# Spotify freezes, Spotify signed out. Each alert has its own cool-down so a
# lasting problem doesn't buzz the phone every minute.
# ---------------------------------------------------------------------------
NTFY_SERVER = "https://ntfy.sh"
HOT_C = 75.0             # tell me
TOO_HOT_C = 82.0         # tell me AND put the radio to sleep (music off) until it cools
COOLED_C = 65.0
_alert_last = {}


def _alert_topic():
    t = settings.get("alert_topic")
    if not t:
        import secrets
        t = "gwaltney-radio-" + secrets.token_hex(5)
        settings.put(alert_topic=t)
    return t


def notify(key, title, message, priority=3, tags="radio", every=3600, force=False):
    """Push one alert to the phone (at most once per `every` seconds per key)."""
    if not force and not settings.get("alerts_on", True):
        return False
    now = time.time()
    if not force and key in _alert_last and now - _alert_last[key] < every:
        return False
    _alert_last[key] = now
    try:
        r = requests.post(f"{NTFY_SERVER}/{_alert_topic()}", data=message.encode("utf-8"), timeout=10,
                          headers={"Title": title, "Priority": str(priority), "Tags": tags})
        ok = r.status_code < 300
    except Exception as e:
        ok = False
        print(f"Phone alert not sent ({e})")
    items = settings.load("alert_log") or []
    items.insert(0, {"ts": now, "title": title, "msg": message, "sent": ok})
    settings.save("alert_log", items[:20])
    return ok


def _alerts_view():
    t = _alert_topic()
    return {"on": settings.get("alerts_on", True), "topic": t, "server": NTFY_SERVER,
            "log": settings.load("alert_log") or []}


def _alerts_save(body):
    if body.get("test"):
        ok = notify("test", "Radio test alert", "Alerts from your radio will show up like this.",
                    tags="radio,white_check_mark", force=True)
        if not ok:
            raise ValueError("Couldn't send - is the radio online?")
    if "on" in body:
        settings.put(alerts_on=bool(body["on"]))
    return _alerts_view()


def _read_temp_c():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read().strip()) / 1000.0
    except Exception:
        return None


def _read_throttled():
    try:
        out = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=5).stdout
        return int(out.split("=", 1)[1], 16)
    except Exception:
        return None


def _alert_watch():
    hot_count = 0
    hot_alerted = False
    slept_for_heat = False
    while True:
        time.sleep(60)
        try:
            c = _read_temp_c()
            if c is not None:
                f = round(c * 9 / 5 + 32)
                hot_count = hot_count + 1 if c >= HOT_C else 0
                if c >= TOO_HOT_C and not state.sleeping:
                    _control("sleep")
                    slept_for_heat = True
                    notify("too-hot", "Radio too hot - turned the music off",
                           f"The Pi hit {c:.0f}°C ({f}°F). The radio is asleep until it cools down. "
                           "Check nothing is blocking the back of the cabinet.", priority=5, tags="fire", every=1800)
                elif hot_count >= 2 and not hot_alerted:
                    hot_alerted = True
                    notify("hot", "Radio running hot",
                           f"The Pi is at {c:.0f}°C ({f}°F). It's safe (it slows itself down at 80°C), "
                           "but it needs more air around the back.", priority=4, tags="thermometer", every=3 * 3600)
                elif c <= COOLED_C and (hot_alerted or slept_for_heat):
                    notify("cooled", "Radio cooled down", f"Back to {c:.0f}°C ({f}°F)."
                           + (" Wake it from the knob or the app." if slept_for_heat else ""),
                           tags="white_check_mark", every=600)
                    hot_alerted = slept_for_heat = False
            t = _read_throttled()
            if t is not None and t & 0x1:
                notify("power", "Radio power is too low",
                       "The Pi is getting too little voltage from its power supply. Check the cable "
                       "and charger - a weak supply causes crackles and freezes.", priority=4, tags="zap",
                       every=6 * 3600)
            note = spotify.signed_out_note()
            if note == spotify.SIGN_IN_NOTE:
                if 8 <= datetime.datetime.now().hour < 21:          # nothing that can't wait for the morning
                    notify("signed-out", "Radio: " + note, "In the Radio app: More, Spotify sign-in. It takes a minute.",
                           tags="musical_note", every=24 * 3600)
            elif note:
                notify("spotify", "Radio: " + note, "Open the app's Health page for details.",
                       tags="musical_note", every=6 * 3600)
            nudge = spotify.sign_in_reminder()
            if nudge and notify("signin", *nudge, tags="musical_note", every=1800):
                settings.put(spotify_reminded=time.time())
        except Exception:
            traceback.print_exc()


# ---------------------------------------------------------------------------
# Freeze catcher - the radio's Spotify player sometimes sticks on a song while
# Spotify (and your phone) think it's still playing. When the song should have
# ended 20+ seconds ago and the player hasn't said a word, the radio saves the
# logs from that moment, restarts the player and picks the music back up.
# ---------------------------------------------------------------------------
FREEZE_PAST_END_MS = 20000
FREEZE_KEEP = 8


def _freezes():
    return {"freezes": settings.load("freezes") or []}


def _freeze_watch():
    last_key = None
    while True:
        time.sleep(5)
        try:
            d = nowplaying._read()
            if not d or not d.get("name"):
                continue
            playing = bool(d.get("playing")) and d.get("session", True) is not False
            dur = int(d.get("duration_ms") or 0)
            if not playing or dur <= 0 or state.sleeping:
                continue
            pos = float(d.get("position_ms") or 0) + max(0.0, time.time() - float(d.get("position_ts") or time.time())) * 1000.0
            key = (d.get("track_id"), d.get("event_ts"))
            if pos < dur + FREEZE_PAST_END_MS or key == last_key:
                continue
            last_key = key
            song = d.get("name") or ""
            artist = ", ".join(d.get("artists") or [])
            print(f"Spotify player looks stuck on '{song}' - saving logs and restarting it")
            ok, log = _admin("logs-freeze", timeout=20)
            if not ok:
                ok, log = _admin("logs", timeout=20)
            items = settings.load("freezes") or []
            items.insert(0, {"ts": time.time(), "song": song, "artist": artist,
                             "last_event": d.get("event") or "", "log": log[-9000:]})
            settings.save("freezes", items[:FREEZE_KEEP])
            state.show_toast("Spotify got stuck - restarting it", 6)
            notify("freeze", "Radio: Spotify got stuck", f"Stuck on {song}. Restarted it and saved the log "
                   "(app > More > Health > Caught freezes).", tags="musical_note", every=1800)
            if spotify.restart_receiver("stuck on a song", force=True):
                time.sleep(10)
                dev = spotify._find_radio_device_id(force_refresh=True)
                if dev:
                    try:
                        spotify.sp.transfer_playback(dev, force_play=True)
                        print("Picked the music back up after the freeze")
                    except Exception as e:
                        print(f"Couldn't pick the music back up after the freeze: {e}")
        except Exception:
            traceback.print_exc()
            time.sleep(30)


_started = False


def start():
    """Start the phone app's web server (once)."""
    global _started
    if _started:
        return
    _started = True
    try:
        os.remove(BACKUP_OUT)               # one that was waiting for the phone when the program stopped
    except OSError:
        pass

    def serve():
        for attempt in range(30):
            try:
                srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
                srv.daemon_threads = True
                print(f"Phone app ready at http://radio.local:{PORT}")
                srv.serve_forever()
                return
            except OSError as e:
                if attempt == 0:
                    print(f"Phone app couldn't start yet ({e}) - retrying")
                time.sleep(2)
    threading.Thread(target=serve, daemon=True, name="webapp").start()
    threading.Thread(target=_freeze_watch, daemon=True, name="freeze-watch").start()
    threading.Thread(target=_alert_watch, daemon=True, name="alert-watch").start()
