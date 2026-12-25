"""Spotify client, the shared rate-limit hold, and radio-only playback controls."""

import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOAuth, SpotifyOauthError
from spotipy.exceptions import SpotifyException
import requests
import calendar
import datetime
import json
import os
import re
import secrets
import time
import threading
import logging
import subprocess
import urllib.parse
from config import SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REDIRECT_URI

from radio.logs import _log_throttled
from radio.state import _request_spotify_poll
import radio.state as state
import radio.nowplaying as nowplaying

# Sanity ceiling on how long we'll honour a Retry-After. Spotify's real value is
# respected up to this; the cap only guards against a nonsense header.
SPOTIFY_MAX_BACKOFF_SECONDS = 6 * 60 * 60

# retries/status_retries are deliberately 0. spotipy hands urllib3 a Retry
# object, and urllib3's Retry.sleep() honours the server's Retry-After header
# by sleeping the FULL duration inside the request call. A Spotify 429 can ask
# for 4+ hours, which blocks this single-threaded loop completely - it wedges
# the display and stops SIGTERM (and therefore the shutdown animation) from
# being handled. With retries off, a 429 raises straight away and we do our own
# backoff in the network worker while the clock face keeps rendering.
#
# spotipy isn't documented as thread-safe, and this file calls it from several
# threads (the background network worker, the touch reader, the encoder
# callbacks, and the sleep/wake transitions). The one place overlap can do
# real damage is the hourly token refresh: two threads refreshing at the same
# moment both rewrite the token cache file, and a mangled cache file means the
# radio can't sign in to Spotify again until it's re-authorised by hand.
# Serialising just the token lookup rules that out. RLock rather than Lock
# because the SIGTERM handler runs on the main thread and can interrupt that
# same thread partway through a refresh.
_spotify_auth_settings = dict(
    client_id=SPOTIFY_CLIENT_ID,
    client_secret=SPOTIFY_CLIENT_SECRET,
    redirect_uri=SPOTIFY_REDIRECT_URI,
    scope="user-read-currently-playing user-read-playback-state user-modify-playback-state",
    open_browser=False
)
try:
    # spotipy's auth manager waits FOREVER on a token refresh by default. With
    # the lock below, a refresh stuck on a dropped connection would hold up
    # every Spotify call on every thread (and the shutdown animation), so
    # bound it.
    _spotify_auth = SpotifyOAuth(requests_timeout=10, **_spotify_auth_settings)
except TypeError:
    # A spotipy too old to have that option - same behaviour as before.
    _spotify_auth = SpotifyOAuth(**_spotify_auth_settings)
_spotify_token_lock = threading.RLock()
_unlocked_get_access_token = _spotify_auth.get_access_token


def _locked_get_access_token(*args, **kwargs):
    with _spotify_token_lock:
        return _unlocked_get_access_token(*args, **kwargs)


_spotify_auth.get_access_token = _locked_get_access_token


class _SafeCache(CacheFileHandler):
    """The saved sign-in, replaced in one step. spotipy writes over the file
    where it is, every hour - pull the plug at that moment and it's half a
    file, and the radio is signed out."""

    def save_token_to_cache(self, token_info):
        tmp = f"{self.cache_path}.new"
        try:
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                json.dump(token_info, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.cache_path)
        except OSError as e:
            print(f"Couldn't save the Spotify sign-in the safe way ({e}) - writing it directly.")
            super().save_token_to_cache(token_info)


_spotify_auth.cache_handler = _SafeCache(cache_path=getattr(_spotify_auth.cache_handler, "cache_path", None) or ".cache")

# Once Spotify turns the saved sign-in down it stays turned down until someone
# signs in again, and Spotify asks apps not to keep trying it. So it's
# remembered here, and only tried again every few hours in case it was a hiccup.
REFUSED_RETRY = 6 * 3600.0
_refused = None                 # {"ts", "token"} while Spotify won't accept the saved sign-in
_plain_refresh = _spotify_auth.refresh_access_token


def _refresh_unless_refused(refresh_token):
    global _refused
    r = _refused
    if r and r["token"] == refresh_token and 0 <= time.time() - r["ts"] < REFUSED_RETRY:
        raise SpotifyOauthError("error: invalid_grant, the radio needs signing in to Spotify again",
                                error="invalid_grant", error_description="needs signing in again")
    try:
        fresh = _plain_refresh(refresh_token)
    except SpotifyOauthError as e:
        if getattr(e, "error", None) == "invalid_grant" or "invalid_grant" in str(e):
            if not r:
                print("Spotify has ended the radio's sign-in. Sign in again from the app: More, Spotify sign-in.")
            _refused = {"ts": time.time(), "token": refresh_token}
        raise
    _refused = None
    return fresh


_spotify_auth.refresh_access_token = _refresh_unless_refused

# A plain requests.Session (no spotipy retry adapter). With spotipy's own
# adapter, a 429 surfaced as a generic "Max Retries" error that had thrown
# away Spotify's Retry-After header, so the radio never knew how long it was
# actually banned for, guessed 60s, and kept knocking - which is what turned
# a rate limit into a multi-hour one. A bare session hands the real 429
# response (header included) straight to spotipy's error handling. Requests
# also never retries on its own this way, which the comment above needs.
sp = spotipy.Spotify(
    auth_manager=_spotify_auth,
    requests_session=requests.Session(),
)


# ---------------------------------------------------------------------------
# One shared Spotify rate-limit hold for EVERY call in this file.
#
# Before, only the background poll backed off after a 429 - the knob, touch
# zones, sleep/wake and volume sync all kept calling straight through the ban,
# and every one of those calls tells Spotify the app is still hammering it.
# Every Spotify Web API call in spotipy goes through Spotify._internal_call,
# so guarding that one method covers all of them, including any added later.
# ---------------------------------------------------------------------------
SPOTIFY_UNKNOWN_BACKOFF_START = 60.0     # a 429 with no Retry-After: start here...
SPOTIFY_UNKNOWN_BACKOFF_MAX = 30 * 60.0  # ...and double each time, up to this
_spotify_blocked_until = 0.0
_spotify_unknown_backoff = SPOTIFY_UNKNOWN_BACKOFF_START


class SpotifyHeldOff(SpotifyException):
    """Raised locally, WITHOUT touching the network, while a Spotify rate-limit
    hold is in force. Subclasses SpotifyException with http_status 429 and a
    Retry-After header, so every existing 429 handler treats it the same."""


def _spotify_hold_remaining():
    return max(0.0, _spotify_blocked_until - time.time())


def _note_spotify_rate_limit(exc):
    global _spotify_blocked_until, _spotify_unknown_backoff
    hdrs = getattr(exc, "headers", None) or {}
    raw = hdrs.get("Retry-After") or hdrs.get("retry-after")
    wait = None
    if raw is not None:
        try:
            wait = float(raw)
        except (TypeError, ValueError):
            wait = None
    if wait is None:
        wait = _spotify_unknown_backoff
        _spotify_unknown_backoff = min(_spotify_unknown_backoff * 2, SPOTIFY_UNKNOWN_BACKOFF_MAX)
    wait = max(5.0, min(wait, SPOTIFY_MAX_BACKOFF_SECONDS))
    until = time.time() + wait
    if until > _spotify_blocked_until:
        _spotify_blocked_until = until
        until_text = datetime.datetime.fromtimestamp(until).strftime("%I:%M %p").lstrip("0")
        print(f"Spotify rate limited (429). Holding ALL Spotify calls for {wait:.0f}s "
              f"(until {until_text}). Music sent from a phone still plays; the "
              f"screen and knob controls catch up once the hold ends.")


# ---------------------------------------------------------------------------
# Spotify health record - what the radio's health screen reads. Every real
# Spotify call (the poll, the knob, taps) passes through the guard below, so
# this is filled in for free: when the last call worked, and what the last
# failure was (sorted into a plain kind: sign-in, rate limit, network, server).
# Nothing here touches the network.
# ---------------------------------------------------------------------------
_health_lock = threading.Lock()
health = {
    "ok_ts": 0.0,            # last time a Spotify call succeeded
    "err_ts": 0.0,           # last time one failed (not counting local holds)
    "err_kind": None,        # "auth" | "rate" | "network" | "server" | "other"
    "err_text": "",
    "err_times": [],         # recent failure times, for "errors in the last hour"
}


def _classify_spotify_error(exc):
    status = getattr(exc, "http_status", None)
    text = f"{type(exc).__name__} {exc}".lower()
    if status == 429:
        return "rate"
    # A 403 is NOT always a login problem: "Player command failed: Restriction
    # violated" is Spotify refusing one command (play while already playing,
    # pause while already paused) - the login is fine. Counting that as "auth"
    # made the health screen cry RE-AUTH for nothing (2026-10-11).
    player_refusal = "player command failed" in text or "restriction violated" in text
    if (status == 401 or (status == 403 and not player_refusal)
            or "oauth" in text or "invalid_grant" in text or "refresh token" in text):
        return "auth"
    if isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
        return "network"
    if isinstance(status, int) and status >= 500:
        return "server"
    return "other"


def _short_error_text(exc):
    status = getattr(exc, "http_status", None)
    msg = str(getattr(exc, "msg", "") or exc)
    # spotipy's messages carry the request URL; keep only the tail after "-"
    if " - " in msg:
        msg = msg.rsplit(" - ", 1)[-1]
    msg = " ".join(msg.split())
    return (f"{status}: {msg}" if status and status != -1 else msg)[:90]


def _note_spotify_ok():
    with _health_lock:
        health["ok_ts"] = time.time()


def _note_spotify_failure(exc):
    now = time.time()
    with _health_lock:
        health["err_ts"] = now
        health["err_kind"] = _classify_spotify_error(exc)
        health["err_text"] = _short_error_text(exc)
        health["err_times"] = [t for t in health["err_times"] if now - t < 3600][-199:] + [now]


def spotify_health_snapshot():
    with _health_lock:
        snap = dict(health)
        snap["err_times"] = list(health["err_times"])
    snap["hold_remaining"] = _spotify_hold_remaining()
    return snap


def spotify_token_info():
    """(has_token, seconds_until_access_token_expires or None, has_refresh).
    Reads only the local token file - no network."""
    try:
        handler = getattr(_spotify_auth, "cache_handler", None)
        info = handler.get_cached_token() if handler is not None else _spotify_auth.get_cached_token()
    except Exception:
        return False, None, False
    if not info:
        return False, None, False
    exp = info.get("expires_at")
    return True, (exp - time.time() if exp else None), bool(info.get("refresh_token"))


_unguarded_internal_call = getattr(sp, "_internal_call", None)
_last_forced_refresh = 0.0
FORCED_REFRESH_GAP = 60.0      # at most one forced refresh a minute (a real sign-out shouldn't loop)


def _force_token_refresh():
    """Swap the cached access token for a fresh one right now. True if it worked."""
    global _last_forced_refresh
    now = time.time()
    if now - _last_forced_refresh < FORCED_REFRESH_GAP:
        return False
    _last_forced_refresh = now
    try:
        with _spotify_token_lock:
            handler = getattr(_spotify_auth, "cache_handler", None)
            info = handler.get_cached_token() if handler is not None else _spotify_auth.get_cached_token()
            if not info or not info.get("refresh_token"):
                return False
            _spotify_auth.refresh_access_token(info["refresh_token"])
        print("Spotify said the sign-in token had expired - got a fresh one.")
        return True
    except Exception as e:
        print(f"Couldn't refresh the Spotify token: {e}")
        return False


def _guarded_internal_call(*args, **kwargs):
    global _spotify_unknown_backoff
    remaining = _spotify_hold_remaining()
    if remaining > 0:
        raise SpotifyHeldOff(429, -1, f"on hold for {remaining:.0f}s more (rate limited)",
                             headers={"Retry-After": str(int(remaining) + 1)})
    try:
        try:
            try:
                result = _unguarded_internal_call(*args, **kwargs)
            except requests.exceptions.ConnectionError:
                # "Connection reset by peer": Spotify had quietly closed a
                # connection the radio was keeping open (seen about once an
                # hour in the log, 2026-10). The request never got there - a
                # second try opens a fresh connection and just works. Only for
                # reads and settings (GET/PUT); a "next track" isn't repeated.
                if str(args[0] if args else kwargs.get("method", "")).upper() not in ("GET", "PUT"):
                    raise
                result = _unguarded_internal_call(*args, **kwargs)
        except SpotifyException as exc:
            # 401 "expired access token" while spotipy still thinks the token
            # is good (the Pi's clock is a little off right after a reboot, or
            # Spotify ended it early): get a fresh one and try once more,
            # instead of failing until the hourly refresh comes round.
            if getattr(exc, "http_status", None) == 401 and _force_token_refresh():
                result = _unguarded_internal_call(*args, **kwargs)
            else:
                raise
    except SpotifyException as exc:
        if getattr(exc, "http_status", None) == 429:
            _note_spotify_rate_limit(exc)
        _note_spotify_failure(exc)
        raise
    except Exception as exc:
        _note_spotify_failure(exc)
        raise
    _spotify_unknown_backoff = SPOTIFY_UNKNOWN_BACKOFF_START
    _note_spotify_ok()
    return result


if _unguarded_internal_call is not None:
    sp._internal_call = _guarded_internal_call
else:
    # A spotipy without that method (it's internal, so a future version could
    # rename it). Everything still works; the poll still honours 429s itself.
    print("Note: couldn't install the shared Spotify rate-limit hold on this spotipy version.")


def _report_spotify_error(what, exc):
    """Log a failed Spotify control. While a rate-limit hold is on, every knob
    turn and tap would otherwise print its own copy of the same line."""
    if isinstance(exc, SpotifyHeldOff):
        _log_throttled("spotify-hold", f"{what} skipped: Spotify {exc.msg}.", every=120.0)
    elif _refused:
        state.show_toast(SIGN_IN_NOTE)          # so the knob doesn't just seem broken
        _log_throttled("spotify-signed-out", f"{what}: {SIGN_IN_NOTE}.", every=600.0)
    else:
        print(f"{what}: {exc}")


class _QuietSpotipyRequestErrors(logging.Filter):
    """spotipy logs every failed API call itself, on top of the exception this
    file already catches and logs (throttled) - so an outage wrote each
    failure to the journal twice, the spotipy copy every 2.5 seconds. Drop
    just those per-request lines; spotipy's other warnings (like not being
    able to save its token cache) still come through."""
    def filter(self, record):
        return not str(record.msg).startswith("HTTP Error for")


logging.getLogger("spotipy.client").addFilter(_QuietSpotipyRequestErrors())


# Substring match (case-insensitive) against the Spotify Connect device name
# for this Pi's own Spotify receiver (raspotify/librespot). Defaults to
# matching the Pi's hostname ("Radio"), which is raspotify's default device
# name unless it's been set to something else in its own config - check the
# device picker in the Spotify app if this needs adjusting.
SPOTIFY_RADIO_DEVICE_HINT = "radio"

# Default playlist the radio starts from when nothing is queued. This is the
# actual fix for "the knob does nothing after it's been idle": once
# librespot's session lapses its queue is empty, so there is no track to
# resume and transfer_playback/start_playback have nothing to act on. Giving
# Spotify an explicit context to start FROM sidesteps that entirely and makes
# the radio standalone - no phone needed to prime it.
#
# To set this: open the playlist in Spotify -> Share -> Copy link, then take
# the id out of the URL. A link like
#   https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=...
# becomes "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"
# Leave as None to keep the old resume-only behaviour.
DEFAULT_PLAYLIST_URI = "spotify:playlist:3qpj3OcDH8MG5u2Zzhd2Kl"

# Volume the radio comes up at at boot and on wake. The encoder is a
# continuous rotary with no physical end stops, so its position carries no
# information about the real volume - without forcing a known level the
# radio can come back far louder than expected.
STARTUP_VOLUME = 20


def _startup_volume():
    """The phone app's start-up volume if set, kept under quiet hours' cap."""
    from radio import settings
    v = int(settings.get("startup_volume", STARTUP_VOLUME))
    cap = settings.quiet_max_volume()
    return min(v, cap) if cap is not None else v

# A pause younger than this is resumed in place; older (overnight), the
# player's session has usually lapsed and play starts fresh instead.
RESUME_FRESH_SECONDS = 15 * 60


# Cache the device id briefly. Every control (volume, skip, play) was
# calling sp.devices() first, which is a full network round-trip on top of
# the control call itself - and the volume knob fires these in bursts.
_device_id_cache = None
_device_id_cache_ts = 0.0
DEVICE_ID_CACHE_SECONDS = 30.0


# ---------------------------------------------------------------------------
# Self-healing the Spotify receiver (raspotify).
#
# After a brief network drop (a DNS hiccup is enough), raspotify can log
# "Spirc shut down unexpectedly" and stop registering as a Spotify Connect
# device while its service still reports "running" - so systemd never
# restarts it and the radio vanishes from Spotify until someone does it by
# hand. When Spotify answers fine but the radio isn't in the device list, it's
# confirmed missing for a moment, then raspotify is restarted (at most 3 times
# an hour, never twice within 10 minutes). Needs a one-time sudo permission
# for exactly that one command; without it the health screen says so.
# ---------------------------------------------------------------------------
RECEIVER_SERVICE = "raspotify"
RECEIVER_MISSING_CONFIRM_SECONDS = 20.0
RECEIVER_RESTART_COOLDOWN_SECONDS = 600.0
RECEIVER_MAX_RESTARTS_PER_HOUR = 3
_receiver_missing_since = 0.0
_receiver_restart_times = []
_receiver_lock = threading.Lock()
heal = {"ts": 0.0, "ok": None, "text": "", "count": 0}


def note_receiver_seen():
    global _receiver_missing_since
    _receiver_missing_since = 0.0


def note_receiver_missing():
    global _receiver_missing_since
    if not _receiver_missing_since:
        _receiver_missing_since = time.time()


def restart_receiver(reason, force=False):
    """Restart raspotify if it's been missing long enough (or `force`) and the
    cooldowns allow. Returns True if a restart was attempted and worked."""
    global _device_id_cache, _receiver_missing_since
    now = time.time()
    if _spotify_hold_remaining() > 0:
        return False
    with _receiver_lock:
        if not force and (not _receiver_missing_since
                          or now - _receiver_missing_since < RECEIVER_MISSING_CONFIRM_SECONDS):
            return False
        recent = [t for t in _receiver_restart_times if now - t < 3600]
        if recent and now - recent[-1] < RECEIVER_RESTART_COOLDOWN_SECONDS:
            return False
        if len(recent) >= RECEIVER_MAX_RESTARTS_PER_HOUR:
            return False
        _receiver_restart_times[:] = recent + [now]
    print(f"Restarting {RECEIVER_SERVICE}: {reason}")
    ok, text = False, ""
    try:
        r = subprocess.run(["sudo", "-n", "systemctl", "restart", RECEIVER_SERVICE],
                           capture_output=True, text=True, timeout=40)
        ok = r.returncode == 0
        if not ok:
            err = (r.stderr or "").strip()
            text = ("needs one-time setup" if "password" in err.lower() or "sudo" in err.lower()
                    else (err.splitlines() or ["failed"])[-1][:60])
    except Exception as e:
        text = type(e).__name__
    heal.update(ts=now, ok=ok, text=text, count=heal["count"] + 1)
    if ok:
        _device_id_cache = None
        _receiver_missing_since = 0.0
        print(f"{RECEIVER_SERVICE} restarted - the radio should reappear in Spotify in a few seconds.")
    else:
        print(f"Could not restart {RECEIVER_SERVICE}: {text}")
    return ok


def _restart_receiver_async(reason, force=False):
    threading.Thread(target=restart_receiver, args=(reason, force), daemon=True).start()


def _find_radio_device_id(force_refresh=False):
    global _device_id_cache, _device_id_cache_ts
    now = time.time()
    if (not force_refresh and _device_id_cache
            and now - _device_id_cache_ts < DEVICE_ID_CACHE_SECONDS):
        return _device_id_cache
    try:
        devices = sp.devices().get('devices', [])
    except Exception as e:
        _report_spotify_error("Could not list Spotify devices", e)
        return None
    for d in devices:
        if SPOTIFY_RADIO_DEVICE_HINT in (d.get('name') or '').lower():
            _device_id_cache = d.get('id')
            _device_id_cache_ts = now
            note_receiver_seen()
            return _device_id_cache
    _device_id_cache = None
    note_receiver_missing()      # Spotify answered, and the radio isn't in the list
    return None


def check_receiver():
    """One device-list lookup. True = radio is listed, False = confirmed
    missing (and the self-heal is given its chance), None = couldn't tell
    (Spotify unreachable or on hold)."""
    if _find_radio_device_id(force_refresh=True):
        return True
    if _receiver_missing_since:
        _radio_not_found()
        return False
    return None


def _radio_not_found():
    # During a rate-limit hold the device list simply couldn't be fetched -
    # saying "is raspotify running?" then would point at the wrong problem.
    if _spotify_hold_remaining() <= 0:
        _log_throttled("radio-missing",
                       "Radio's Spotify Connect device not found - is raspotify running?", every=120.0)
        _restart_receiver_async("radio not in Spotify's device list")


def _is_no_active_device(exc):
    text = str(exc).lower()
    return "no_active_device" in text or "no active device" in text


def _is_radio_device(device):
    """Same name match _find_radio_device_id() uses, applied to a device
    Spotify already handed back - no extra API call."""
    return SPOTIFY_RADIO_DEVICE_HINT in ((device or {}).get('name') or '').lower()


def _playback_on_radio(playback):
    """True only when this playback is on the radio itself - not the
    account's phone, car or another speaker. The radio used to show (and act
    on) whatever the account was playing anywhere, so Spotify in the car
    flipped the radio at home to that album art."""
    return bool(playback) and _is_radio_device(playback.get('device'))


def _pause_radio_if_playing():
    """Pause the radio, and ONLY the radio. A bare pause_playback() pauses
    the account's active device wherever it is, so putting the radio to
    sleep (or restarting it after a deploy) could pause music playing in the
    car. Returns False only if Spotify couldn't be reached to check."""
    try:
        local = nowplaying.playback()
        if local is not None:
            # The radio's own player knows for sure (radio/nowplaying.py).
            if local.get('is_playing'):
                device_id = _find_radio_device_id()
                if device_id:
                    _pause_quietly(device_id)
            return True
        current = sp.current_playback()
        if not current:
            # Spotify's "what's playing" can come back empty while the radio
            # is playing (see fallback_playback). If the radio is the active
            # device, pause it anyway - pausing something already paused is
            # just a harmless refusal.
            fb = fallback_playback(with_track=False)
            if fb:
                _pause_quietly(fb['device'].get('id'))
            return True
        if current.get('is_playing') and _playback_on_radio(current):
            sp.pause_playback(device_id=(current.get('device') or {}).get('id'))
        return True
    except Exception as e:
        _report_spotify_error("Could not pause the radio", e)
        return False


# ---------------------------------------------------------------------------
# When Spotify won't say what's playing
#
# Seen 2026-10-11: music playing on the radio, the radio listed as the ACTIVE
# device - but GET /me/player (current_playback) came back empty, over and
# over. A known Spotify glitch (it's been reported for years, on every kind
# of device). The radio then thought nothing was playing: no Spotify screen,
# pause tried to START the playlist instead (Spotify refused: 403
# "Restriction violated"), and sleep couldn't pause it.
# The device list still tells the truth, so when the main answer is empty the
# radio checks that list, and if the radio is the active device it asks the
# other "currently playing" endpoint for the song.
# ---------------------------------------------------------------------------
def fallback_playback(with_track=True):
    """A playback-shaped dict built from the device list (+ the currently-
    playing endpoint), or None if the radio isn't the active device."""
    try:
        devices = sp.devices().get('devices', []) or []
    except Exception as e:
        _report_spotify_error("Could not list Spotify devices", e)
        return None
    dev = next((d for d in devices if _is_radio_device(d)), None)
    if not dev:
        return None
    note_receiver_seen()
    if not dev.get('is_active'):
        return None
    pb = {'device': dev, 'is_playing': None, 'item': None, 'progress_ms': 0, 'from_fallback': True}
    if with_track:
        try:
            cur = sp.current_user_playing_track()
        except Exception:
            cur = None
        if cur:
            pb['is_playing'] = bool(cur.get('is_playing'))
            pb['item'] = cur.get('item')
            pb['progress_ms'] = cur.get('progress_ms') or 0
    return pb


def _pause_quietly(device_id):
    try:
        sp.pause_playback(device_id=device_id)
    except SpotifyException as e:
        if getattr(e, "http_status", None) != 403:     # 403 = it was already paused
            raise


def _playing_on_another_device():
    try:
        current = sp.current_playback()
    except Exception:
        return False
    return bool(current and current.get('is_playing') and not _playback_on_radio(current))


def _apply_startup_volume(device_id=None):
    """Force a known, modest volume. Called on boot and on wake."""
    pass  # (shared state now lives in its own module)
    state._current_volume = _startup_volume()
    state._volume_last_change_ts = 0.0
    state._volume_touch_ts = time.time()
    device_id = device_id or _find_radio_device_id()
    if device_id is None:
        # Without the radio's own id, sp.volume() would set the volume on
        # whatever device is active - possibly a phone. The local value above
        # still stands and gets pushed on the next real change.
        return
    try:
        sp.volume(_startup_volume(), device_id=device_id)
    except Exception as e:
        # Nothing playing yet is the normal case at boot - the local value is
        # what matters there, and it gets pushed on the next real change.
        if not _is_no_active_device(e):
            _report_spotify_error("Could not set startup volume", e)


def _wake_radio_device():
    """Re-activate the radio's Connect receiver after it has gone idle.

    raspotify/librespot drops its session after a period of inactivity, so
    the device stays visible to the API but stops being 'active' - every
    control then fails with NO_ACTIVE_DEVICE until something re-activates
    it. transfer_playback is the call that does that; start_playback alone
    can't, because there's no live session for it to resume."""
    device_id = _find_radio_device_id(force_refresh=True)
    if not device_id:
        _radio_not_found()
        return None
    try:
        sp.transfer_playback(device_id, force_play=False)
        time.sleep(0.4)  # give Spotify a moment to register the handover
        return device_id
    except Exception as e:
        _report_spotify_error("Could not wake the radio's Spotify device", e)
        return None


def _spotify_control(action, *args, **kwargs):
    """Run a Spotify control, and if it fails only because the receiver has
    gone idle, wake it and try once more. Without this, the first press
    after ~20 minutes idle always failed and left the radio unusable until
    something else kicked Spotify.

    Waking the receiver means transferring playback to it, though, so it's
    skipped when music is playing on a different device - otherwise turning
    the knob at home could pull music out of the car. Pressing play is the
    one deliberate way to bring music over to the radio."""
    try:
        return action(*args, **kwargs)
    except Exception as e:
        if not _is_no_active_device(e):
            raise
        if _playing_on_another_device():
            print("Music is playing on another device - leaving it there "
                  "(press play on the radio to bring it over).")
            return None
        if _wake_radio_device() is None:
            raise
        return action(*args, **kwargs)


def touch_play_pause():
    try:
        _touch_play_pause()
    except Exception as e:
        _report_spotify_error("Play/pause control failed", e)
    finally:
        # Catch the screen up quickly instead of waiting out the normal poll.
        _request_spotify_poll(0.6)


def default_uri():
    """The default playlist: the one chosen in the app (Mixes -> Make default),
    else the built-in one above."""
    try:
        from radio import settings
        d = settings.load("default_mix")
        if isinstance(d, dict) and d.get("uri"):
            return d["uri"]
    except Exception:
        pass
    return DEFAULT_PLAYLIST_URI


def default_name():
    try:
        from radio import settings
        d = settings.load("default_mix")
        if isinstance(d, dict) and d.get("uri") and d.get("name"):
            return d["name"]
    except Exception:
        pass
    return "Radio playlist"


def _cold_start(device_id):
    """Start music on the radio from cold: wake the receiver, then hand
    Spotify an explicit playlist to start from - the only reliable way back
    after the player's session has lapsed (overnight, after a restart)."""
    try:
        sp.transfer_playback(device_id, force_play=False)
        time.sleep(0.4)
        uri = default_uri()
        if uri:
            # Start the playlist FIRST, then shuffle - shuffle state applies
            # to whatever's currently active, so calling it before
            # start_playback meant there was no context yet to shuffle. (The
            # very first track can still occasionally be the playlist's track
            # 1 before shuffle kicks in - a known Spotify rough edge.)
            sp.start_playback(device_id=device_id, context_uri=uri)
            try:
                sp.shuffle(True, device_id=device_id)
            except Exception as e:
                _report_spotify_error("Could not enable shuffle", e)
        else:
            sp.start_playback(device_id=device_id)
        _apply_startup_volume(device_id)
    except Exception as e:
        _report_spotify_error("Could not start playback on the radio", e)


def _touch_play_pause():
    local = nowplaying.playback()
    if local is not None:
        # The radio's own player knows whether it's playing (radio/nowplaying.py)
        # - Spotify's web answer for it can be stale, and acting on a stale
        # "nothing's playing" used to send a playlist START at a playing radio,
        # which knocked the player's reporting out of sync.
        device_id = _find_radio_device_id()
        if not device_id:
            _radio_not_found()
            return
        if local.get('is_playing'):
            _pause_quietly(device_id)
            return
        fresh_pause = (local.get('player_session', True)
                       and local.get('player_age_s', 0) < RESUME_FRESH_SECONDS)
        if fresh_pause:
            try:
                sp.start_playback(device_id=device_id)    # resume right where it was
                return
            except Exception as e:
                # e.g. the player's Spotify session lapsed since - start
                # fresh below instead of giving up (that was the "didn't cold
                # start this morning, had to use the phone" of 2026-10-12)
                _report_spotify_error("Resume didn't take - starting fresh", e)
        # Paused a long time (overnight) or the player dropped its session:
        # a plain resume doesn't work from there - start fresh from the
        # default playlist. (Not via Spotify's "what's playing" answer below:
        # for this player it can be stale - it still said "paused on Dylan
        # Gossett" long after - and resuming THAT failed.)
        _cold_start(device_id)
        return
    current = sp.current_playback()
    if not current:
        # Spotify's "what's playing" came back empty - check whether the radio
        # is actually the active device before treating this as a cold start
        # (see fallback_playback).
        fb = fallback_playback()
        if fb:
            dev_id = fb['device'].get('id')
            if fb.get('is_playing') is False:
                sp.start_playback(device_id=dev_id)
                return
            try:
                sp.pause_playback(device_id=dev_id)
            except SpotifyException as e:
                if getattr(e, "http_status", None) != 403:
                    raise
                sp.start_playback(device_id=dev_id)      # it was paused - so this press means play
            return
    if current and current.get('is_playing') and _playback_on_radio(current):
        sp.pause_playback(device_id=(current.get('device') or {}).get('id'))
        return

    # Anything else - paused, idle, or playing on a different device - means
    # "play on the radio". Music playing on a phone or in the car gets
    # brought over by the transfer further down. (This used to pause the
    # other device instead, because the radio couldn't tell the difference.)
    device_id = _find_radio_device_id()
    active_device_id = (current.get('device') or {}).get('id') if current else None

    if device_id and not (current and current.get('device')):
        # Device exists but nothing is active - the classic post-idle
        # state, where librespot's queue has lapsed and there is nothing
        # to resume.
        _cold_start(device_id)
        return

    if device_id and current and active_device_id == device_id:
        # The radio is already the active device, just paused - a
        # plain resume is all this needs. transfer_playback() here
        # would be transferring a device to itself, which was the bug -
        # it either no-ops or errors instead of actually resuming.
        sp.start_playback(device_id=device_id)
    elif device_id:
        # Nothing active anywhere, or active on a different device -
        # this is the real "wake the radio up" case, which
        # start_playback() alone can't do for a Connect receiver that
        # has never had a session.
        sp.transfer_playback(device_id, force_play=True)
    else:
        _radio_not_found()


def _radio_skip(label, method_name):
    """Next/previous on the radio only. Without the radio's own device id,
    Spotify applies the skip to whatever device is active - it used to skip
    the song on a phone if the radio's receiver couldn't be found."""
    try:
        device_id = _find_radio_device_id()
        if device_id is None:
            _radio_not_found()
            return
        method = getattr(sp, method_name)
        _spotify_control(lambda: method(device_id=device_id))
    except Exception as e:
        _report_spotify_error(f"{label} control failed", e)
    finally:
        _request_spotify_poll(0.6)


def touch_next_track():
    _radio_skip("Next track", "next_track")


def touch_previous_track():
    _radio_skip("Previous track", "previous_track")


def _spotify_retry_after(exc):
    retry_after = 60.0
    hdrs = getattr(exc, "headers", None) or {}
    raw = hdrs.get("Retry-After") or hdrs.get("retry-after")
    if raw is not None:
        try:
            retry_after = float(raw)
        except (TypeError, ValueError):
            pass
    return max(5.0, min(retry_after, SPOTIFY_MAX_BACKOFF_SECONDS))


# ---------------------------------------------------------------------------
# Switching playlists from the knob (triple press).
#
# Cycles through your own playlists on Spotify - the ones on your profile
# (public), in your library's order, with the default playlist first. Listing
# private playlists would need a new Spotify permission (and signing the
# radio in again), so a playlist only shows up here if it's public.
# ---------------------------------------------------------------------------
PLAYLIST_LIST_SECONDS = 3600.0     # re-read the list hourly, so new playlists show up
MAX_PLAYLISTS = 8
_playlists = {"ts": 0.0, "items": [], "index": 0}


def _my_playlists():
    # The phone app's Mixes list wins (default playlist always first).
    from radio import settings
    _du = default_uri()
    mixes = [(m.get("name") or "Mix", m["uri"]) for m in (settings.load("mixes") or []) if m.get("uri")]
    if mixes:
        if _du:
            mixes = [m for m in mixes if m[1] != _du]
            mixes.insert(0, (default_name(), _du))
        return mixes
    if time.time() - _playlists["ts"] < PLAYLIST_LIST_SECONDS and _playlists["items"]:
        return _playlists["items"]
    me = (sp.current_user() or {}).get("id")
    items = []
    if me:
        page = sp.user_playlists(me, limit=50) or {}
        for pl in page.get("items") or []:
            if not pl or not pl.get("uri"):
                continue
            if ((pl.get("owner") or {}).get("id") != me):
                continue
            items.append((pl.get("name") or "Playlist", pl["uri"]))
    if _du:
        items = [it for it in items if it[1] != _du]
        try:
            dname = (sp.playlist(_du, fields="name") or {}).get("name") or "Radio mix"
        except Exception:
            dname = "Radio mix"
        items.insert(0, (dname, _du))
    items = items[:MAX_PLAYLISTS]
    _playlists.update(ts=time.time(), items=items)
    return items


def next_playlist():
    """Triple press: start the next playlist on the radio (shuffled) and
    show its name on screen."""
    try:
        items = _my_playlists()
        if not items:
            state.show_toast("No playlists found")
            return
        _playlists["index"] = (_playlists["index"] + 1) % len(items)
        name, uri = items[_playlists["index"]]
        state.show_toast(name)
        device_id = _find_radio_device_id()
        if not device_id:
            _radio_not_found()
            return
        try:
            sp.start_playback(device_id=device_id, context_uri=uri)
        except SpotifyException as e:
            if not _is_no_active_device(e):
                raise
            sp.transfer_playback(device_id, force_play=False)
            time.sleep(0.4)
            sp.start_playback(device_id=device_id, context_uri=uri)
        try:
            sp.shuffle(True, device_id=device_id)
        except Exception as e:
            _report_spotify_error("Could not enable shuffle", e)
        print(f"Playlist: {name}")
    except Exception as e:
        _report_spotify_error("Could not switch playlist", e)
        state.show_toast("Couldn't switch playlist")
    finally:
        _request_spotify_poll(0.8)


def signed_out_note(now=None):
    """Short warning for the screen when Spotify can't be used, else None."""
    now = time.time() if now is None else now
    if _refused:
        return SIGN_IN_NOTE
    with _health_lock:
        kind, err_ts, ok_ts = health["err_kind"], health["err_ts"], health["ok_ts"]
    if kind == "auth" and err_ts > ok_ts and now - err_ts < 1800:
        return SIGN_IN_NOTE
    if _receiver_missing_since and now - _receiver_missing_since > 300:
        return "Spotify speaker is offline"
    return None


# ---------------------------------------------------------------------------
# Signing in, from the phone app (More, Spotify sign-in)
#
# Since the summer of 2026 Spotify ends an app's sign-in six months after it
# was made, no matter how much the app is used. Nothing in the saved sign-in
# says when that is, so the radio writes the date down itself.
#
# How it goes: the app opens Spotify's own page, he taps Agree, and Spotify
# sends the phone to SPOTIFY_REDIRECT_URI with a one-time code on the end.
# That page can't load (127.0.0.1 is the phone itself), but its address is all
# the radio needs: he copies it, pastes it into the app, and it lands in
# finish_sign_in(). No terminal.
# ---------------------------------------------------------------------------
SIGN_IN_NOTE = "Spotify needs signing in again"
SIGN_IN_MONTHS = 6
FIRST_SIGN_IN = datetime.date(2026, 9, 3)      # for a sign-in made before the radio kept the date (v81): when it was set up
REMIND_DAYS = 14                               # start reminding this long before it runs out
_sign_in_mark = secrets.token_urlsafe(9)       # goes out with the link and has to come back with the code


def _months_later(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def sign_in_state(now=None):
    """{"state": "ok" / "soon" / "out", "until": when it runs out, "days": left, "exact": is that a known date?}"""
    now = time.time() if now is None else now
    from radio import settings
    ts = settings.view("settings").get("spotify_signed_in")
    made = datetime.datetime.fromtimestamp(ts) if ts else datetime.datetime.combine(FIRST_SIGN_IN, datetime.time(12))
    until = _months_later(made, SIGN_IN_MONTHS).timestamp()
    has_token, _, has_refresh = (True, None, True) if _refused else _token_info_view(now)
    out = bool(_refused) or not has_token or not has_refresh
    days = (datetime.date.fromtimestamp(until) - datetime.date.fromtimestamp(now)).days
    return {"state": "out" if out else "soon" if days <= REMIND_DAYS else "ok",
            "until": until, "days": days, "exact": bool(ts)}


_token_view = {"ts": -1e9, "v": (True, None, True)}


def _token_info_view(now):
    """spotify_token_info(), looked up at most every 10 s (the app asks every couple of seconds)."""
    if not 0 <= now - _token_view["ts"] < 10:
        _token_view.update(ts=now, v=spotify_token_info())
    return _token_view["v"]


def sign_in_link():
    """Spotify's own sign-in page for this radio."""
    return _spotify_auth.OAUTH_AUTHORIZE_URL + "?" + urllib.parse.urlencode({
        "client_id": SPOTIFY_CLIENT_ID, "response_type": "code", "redirect_uri": SPOTIFY_REDIRECT_URI,
        "scope": _spotify_auth.scope, "state": _sign_in_mark, "show_dialog": "true"})


def _code_from(address):
    """The one-time code out of whatever he pasted. ValueError says what's wrong in plain words."""
    text = str(address or "")
    if "code=" not in text and "%3D" in text:           # the address wrapped up inside another one
        text = urllib.parse.unquote(text)

    def part(name):
        m = re.search(r"(?:^|[?&\s])" + name + r"=([^&#\s]+)", text)
        return urllib.parse.unquote(m.group(1)) if m else ""
    if part("error"):
        raise ValueError("Spotify was told no. Tap Open Spotify again, then Agree.")
    code = part("code")
    if not code:
        if "accounts.spotify.com" in text:
            raise ValueError("That's Spotify's own page. Tap Agree on it first, then copy the address of the page that comes after.")
        raise ValueError("That isn't the right address. The one it needs has code= in it.")
    if part("state") not in ("", _sign_in_mark):
        raise ValueError("That address is from an earlier try. Tap Open Spotify and copy the new one.")
    return code


def finish_sign_in(address):
    """Trade the code in the pasted address for a new six-month sign-in."""
    global _refused, _last_forced_refresh
    code = _code_from(address)
    try:
        r = requests.post(_spotify_auth.OAUTH_TOKEN_URL, timeout=20, auth=(SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET),
                          data={"grant_type": "authorization_code", "code": code, "redirect_uri": SPOTIFY_REDIRECT_URI})
    except requests.exceptions.RequestException:
        raise ValueError("The radio couldn't reach Spotify. Check the Wi-Fi and tap Finish again.")
    try:
        tok = r.json()
    except ValueError:
        tok = {}
    if r.status_code != 200 or not tok.get("refresh_token") or not tok.get("access_token"):
        print(f"Spotify sign-in from the app didn't work: {r.status_code} {tok.get('error', '')} {tok.get('error_description', '')}")
        if tok.get("error") == "invalid_grant":
            raise ValueError("That address was already used, or it's too old. Tap Open Spotify and copy the new one.")
        raise ValueError("Spotify didn't accept that. Wait a minute, then tap Open Spotify and try once more.")
    from radio import settings
    account, who, sees_radio = _check_account(tok["access_token"])
    usual = settings.get("spotify_account")
    if not usual and not _refused:                       # before v81 it wasn't written down - ask while the old sign-in works
        try:
            usual = (sp.me() or {}).get("id")
        except Exception:
            usual = None
    if usual and account and account != usual and sees_radio is not True:
        raise ValueError(f"That's {who + chr(39) + 's' if who else 'a different'} Spotify account, and the radio plays from another one. "
                         "Nothing changed. Sign in with the radio's account.")
    now = time.time()
    tok["expires_at"] = int(now) + int(tok.get("expires_in") or 3600)
    if not tok.get("scope"):
        tok["scope"] = _spotify_auth.scope
    with _spotify_token_lock:
        _spotify_auth.cache_handler.save_token_to_cache(tok)
        _refused = None
        _last_forced_refresh = 0.0
    settings.put(spotify_signed_in=now, spotify_reminded=0, spotify_account=account or usual)
    _token_view["ts"] = -1e9
    _note_spotify_ok()
    _request_spotify_poll(0.2)
    print("Signed in to Spotify from the app.")
    return {"name": who, "sees_radio": sees_radio}


def _check_account(access_token):
    """(account id, its name, is the radio one of its speakers?) - None where Spotify doesn't say."""
    def ask(path):
        try:
            r = requests.get(sp.prefix + path, timeout=10, headers={"Authorization": f"Bearer {access_token}"})
            return r.json() if r.status_code == 200 else None
        except Exception:
            return None
    me, devices = ask("me"), ask("me/player/devices")
    account, who = (me or {}).get("id"), (me or {}).get("display_name") or None
    if devices is None:
        return account, who, None
    names = [str(d.get("name") or "").lower() for d in devices.get("devices") or []]
    return account, who, any(SPOTIFY_RADIO_DEVICE_HINT.lower() in n for n in names)


def sign_in_reminder(now=None):
    """(title, message) when it's time to nudge the phone about the sign-in
    running out, else None. Every few days, in the daytime. Whoever sends it
    then saves settings "spotify_reminded"."""
    now = time.time() if now is None else now
    si = sign_in_state(now)
    if si["state"] != "soon" or not 10 <= datetime.datetime.fromtimestamp(now).hour < 20:
        return None
    from radio import settings
    gap = 7 if si["days"] < 0 else 1 if si["days"] <= 2 else 4
    if now - float(settings.get("spotify_reminded", 0) or 0) < gap * 86400 - 3600:
        return None
    d = datetime.date.fromtimestamp(si["until"])
    when = ("could run out any day now" if si["days"] < 0
            else f"runs out {'on' if si['exact'] else 'around'} {d.strftime('%B')} {d.day}")
    return ("Spotify sign-in runs out soon",
            f"The radio's Spotify sign-in {when}. Renew it in the Radio app: More, Spotify sign-in. It takes a minute.")


def play_uri(uri, name=None):
    """Start a playlist / mix / album / artist on the radio (the app's Mixes page)."""
    try:
        device_id = _find_radio_device_id()
        if not device_id:
            _radio_not_found()
            return False
        try:
            sp.start_playback(device_id=device_id, context_uri=uri)
        except SpotifyException as e:
            if not _is_no_active_device(e):
                raise
            sp.transfer_playback(device_id, force_play=False)
            time.sleep(0.4)
            sp.start_playback(device_id=device_id, context_uri=uri)
        try:
            sp.shuffle(True, device_id=device_id)
        except Exception:
            pass
        if name:
            state.show_toast(name)
        return True
    except Exception as e:
        _report_spotify_error("Could not start that mix", e)
        return False
    finally:
        _request_spotify_poll(0.8)


_quiet_last_enforced = 0.0


def enforce_quiet_hours(playback):
    """During quiet hours, pull the radio's volume down to the cap if it's
    above it (whoever turned it up - the knob, a phone, the app)."""
    global _quiet_last_enforced
    from radio import settings
    cap = settings.quiet_max_volume()
    if cap is None or not _playback_on_radio(playback):
        return
    vol = ((playback or {}).get('device') or {}).get('volume_percent')
    if vol is None or vol <= cap or time.time() - _quiet_last_enforced < 10:
        return
    _quiet_last_enforced = time.time()
    try:
        device_id = (playback.get('device') or {}).get('id') or _find_radio_device_id()
        if device_id:
            sp.volume(cap, device_id=device_id)
            state._current_volume = cap
            print(f"Quiet hours: volume brought down to {cap}%")
    except Exception as e:
        _report_spotify_error("Quiet hours volume", e)
