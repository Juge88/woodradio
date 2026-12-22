"""What the radio's own Spotify player says is playing - read from the file
its event hook keeps up to date (tools/librespot_event.py, installed by
tools/nowplaying_setup.sh).

Why: Spotify's web "what's playing" answer for this player can go stale or
come back empty while music is playing (2026-10-11: it said "paused on Dylan
Gossett" while Waylon Jennings was playing). Then the radio showed no Spotify
screen, pause sent the wrong command, and sleep couldn't stop the music. The
player itself always knows, so when this file exists it's the truth, and the
web answer is only the fallback for a radio without the hook.
"""
import json
import os
import time

PATH = "/run/raspotify/nowplaying.json"
STALE_PAST_END_MS = 30000      # "playing" this far past the song's end = the player went quiet - don't trust it

_cache = {"mtime": None, "data": None}


def _read():
    try:
        mtime = os.stat(PATH).st_mtime
    except OSError:
        _cache.update(mtime=None, data=None)
        return None
    if mtime != _cache["mtime"]:
        try:
            with open(PATH) as f:
                data = json.load(f)
        except Exception:
            return _cache["data"]          # caught mid-write - keep the last good read
        _cache.update(mtime=mtime, data=data)
    return _cache["data"]


def stamp():
    """Changes whenever the player reports something - lets the network worker
    react straight away instead of waiting for its next poll."""
    _read()
    return _cache["mtime"]


def playback(device_id=None, now=None):
    """A playback-shaped dict (same shape as Spotify's web answer) built from
    the player's own reports, or None when there's nothing to go on (hook not
    installed, or no song since the player started) - then the caller asks
    Spotify the old way."""
    d = _read()
    if not d or not d.get("name"):
        return None
    now = time.time() if now is None else now
    dur = int(d.get("duration_ms") or 0)
    pos = float(d.get("position_ms") or 0)
    playing = bool(d.get("playing")) and d.get("session", True) is not False
    if playing:
        pos += max(0.0, now - float(d.get("position_ts") or now)) * 1000.0
        if dur and pos > dur + STALE_PAST_END_MS:
            playing = False
    if dur:
        pos = min(pos, dur)
    device = {"id": device_id, "name": "Radio (player)", "is_active": True}
    if d.get("volume") is not None:
        device["volume_percent"] = round(int(d["volume"]) * 100 / 65535)
    covers = d.get("covers") or []
    item = {
        "id": d.get("track_id") or None,
        "uri": d.get("uri") or None,
        "type": "track",
        "name": d.get("name") or "",
        "artists": [{"name": a} for a in (d.get("artists") or [])],
        "album": {"name": d.get("album") or "", "images": [{"url": c} for c in covers]},
        "duration_ms": dur,
    }
    return {"device": device, "is_playing": playing, "progress_ms": int(pos), "item": item,
            "from_player": True,
            "player_age_s": now - float(d.get("event_ts") or now),     # since the player last reported anything
            "player_session": d.get("session", True) is not False}
