"""Background network worker and the shared snapshots it publishes."""

from spotipy.exceptions import SpotifyException
import time
import socket
import threading

from radio.controls import _sync_volume_from, _wake_from_sleep
from radio.logs import _log_recovered, _log_throttled, _net_error_text
from radio.playing import _prepare_art_for
from radio.spotify import (_pause_radio_if_playing, _playback_on_radio,
    _spotify_retry_after, fallback_playback, sp)
from radio.state import _net_wake
from radio.weather import _net_update_weather, FORECAST_POLL_SECONDS, get_forecast
import radio.nascar as nascar
import radio.badges as badges
import radio.entries as entries
import radio.race as race
import radio.nowplaying as nowplaying
import radio.nhl as nhl
import radio.spotify as spotify
import radio.state as state
import radio.weather as weather

                              # replaces the old sunset-only 30min buffer
WEATHER_POLL_SECONDS = 300
WIFI_CHECK_SECONDS = 30
SPOTIFY_POLL_SECONDS = 3.0          # while the radio itself is playing
SPOTIFY_IDLE_POLL_SECONDS = 5.0     # nothing playing on the radio
SPOTIFY_FALLBACK_SECONDS = 20.0     # when "what's playing" comes back empty, how often to double-check via the device list


# ---------------------------------------------------------------------------
# Shared network state
#
# Everything that talks to the internet on a timer - the Spotify poll, the
# weather and forecast fetches, the wifi check and the album-art download -
# runs on one background thread (_network_worker_loop, further down). The
# drawing loop only ever READS what that thread last published, so a slow or
# dead connection can't freeze the face. Before this, all of those calls ran
# inline in the drawing loop: every Spotify poll (every 2.5s) stalled the
# animation while it waited on the network, and a bad connection froze the
# screen for seconds at a time.
#
# Each snapshot is a tuple swapped in with a single assignment, so the drawing
# loop always sees one complete, consistent set of values without a lock.
# ---------------------------------------------------------------------------
# (playback, progress_ms at the last good poll, when that reading arrived,
#  when the last good poll happened)
_playback_snapshot = (None, 0.0, 0.0, 0.0)
_net_connected = True

# Riding out short outages instead of flashing the screen:
WIFI_RECHECK_SECONDS = 5.0           # quick second look after a failed wifi check
WIFI_FAILS_FOR_OFFLINE = 2           # consecutive failed checks before OFF AIR shows
WIFI_OFFLINE_RECHECK_SECONDS = 10.0  # how often to look for the connection coming back
WEATHER_RETRY_SECONDS = 60           # retry sooner than the usual 5 min after a failure
FORECAST_RETRY_SECONDS = 300
SPOTIFY_STALE_GRACE_SECONDS = 20.0   # a missed poll or short outage keeps the last track up
SPOTIFY_STALE_MAX_SECONDS = 300.0    # never show a track longer than this without hearing from Spotify
SPOTIFY_MIN_POLL_GAP = 1.0           # floor between early (requested) polls
SPOTIFY_OFFLINE_POLL_SECONDS = 15.0  # keep trying now and then even when the wifi check says offline
SLEEP_POLL_SECONDS = 5.0             # slower Spotify poll while asleep (to notice music being sent here)
SLEEP_SETTLE_SECONDS = 8.0           # right after sleep, "still playing" is just the pause landing


def check_internet_connected():
    try:
        with socket.create_connection(("8.8.8.8", 53), timeout=1.5):
            return True
    except OSError:
        return False


def _believable_playback(snapshot, now_ts):
    """What the playing screen should show right now, or None for the clock
    face.

    Only music actually coming out of the radio counts. And it rides out
    short Spotify/wifi hiccups instead of flashing to the clock: within
    SPOTIFY_STALE_GRACE_SECONDS of the last good poll the last reading stands
    as-is; after that it's kept only while that track would still be
    playing, and never past SPOTIFY_STALE_MAX_SECONDS without hearing from
    Spotify. (One failed poll used to drop straight to the clock face
    mid-song, and a rate limit held it there for as long as Spotify said.)"""
    playback, progress_ms, progress_at, good_ts = snapshot
    if not playback or not playback.get('item') or not playback.get('is_playing'):
        return None
    if not _playback_on_radio(playback):
        return None
    age = now_ts - good_ts
    if age <= SPOTIFY_STALE_GRACE_SECONDS:
        return playback
    if age > SPOTIFY_STALE_MAX_SECONDS:
        return None
    duration_ms = playback['item'].get('duration_ms') or 0
    predicted_ms = progress_ms + (now_ts - progress_at) * 1000.0
    return playback if predicted_ms < duration_ms else None


# ---------------------------------------------------------------------------
# Sane song timing
#
# Every so often Spotify reports nonsense timing for the song playing on the
# radio - seen 2026-10-10: a ~4 minute song reported as ~32 HOURS long and
# ~16 hours in (964:46 / 967:07 on the progress bar), as if it were counting
# the whole playlist. The title and artwork are still right; only the numbers
# are off. When that happens the song's real length is looked up once from
# Spotify's catalog (cached), and the radio keeps its own count of how far in
# the song is, from when it first saw it.
TRACK_MAX_PLAUSIBLE_MS = 45 * 60 * 1000     # longer than this for one song = a bad reading
_catalog_durations = {}                     # track id -> real length in ms (None = lookup failed)
_local_clock = {"key": None, "progress": 0.0, "at": 0.0, "playing": False}


def _catalog_duration(track):
    tid = track.get('id')
    if not tid or track.get('type', 'track') != 'track':
        return None
    if tid in _catalog_durations:
        return _catalog_durations[tid]
    try:
        real = float((sp.track(tid) or {}).get('duration_ms') or 0) or None
    except Exception as exc:
        _log_throttled("spotify-timing-lookup", f"Couldn't look up a song's real length: {_net_error_text(exc)}")
        return None                         # not cached - try again on the next poll
    if len(_catalog_durations) > 500:
        _catalog_durations.clear()
    _catalog_durations[tid] = real
    return real


def _sane_timing(fresh, got_at):
    """(playback, progress_ms) to publish - Spotify's own reading when its
    numbers make sense, otherwise the song's real length + the radio's own clock."""
    track = fresh.get('item') or {}
    reported_dur = float(track.get('duration_ms') or 0)
    progress = float(fresh.get('progress_ms') or 0)
    playing = bool(fresh.get('is_playing'))
    key = track.get('id') or track.get('uri') or track.get('name')

    clk = _local_clock
    if clk["key"] != key:
        clk.update(key=key, progress=0.0, at=got_at, playing=playing)
    else:
        if clk["playing"]:
            clk["progress"] += max(0.0, got_at - clk["at"]) * 1000.0
        clk["at"] = got_at
        clk["playing"] = playing

    bogus = (reported_dur <= 0 or reported_dur > TRACK_MAX_PLAUSIBLE_MS
             or progress < 0 or progress > reported_dur + 5000)
    if not bogus:
        clk["progress"] = progress          # keep our own clock lined up with the real one
        return fresh, progress

    real = _catalog_duration(track)
    if not real:
        return fresh, progress              # nothing better to go on
    _log_throttled("spotify-timing",
                   f"Spotify reported odd timing for '{track.get('name', '?')}' "
                   f"({reported_dur / 60000:.0f} min long, {progress / 60000:.0f} min in) - "
                   f"showing its real length ({real / 60000:.1f} min) and the radio's own count.",
                   every=600.0)
    fixed = dict(fresh)
    fixed['item'] = dict(track, duration_ms=real)
    fixed['progress_ms'] = min(clk["progress"], real)
    return fixed, fixed['progress_ms']


def _network_worker_loop(wifi_ok_at_start, weather_ok_at_start):
    global _net_connected, _playback_snapshot

    start = time.time()
    wifi_fails = 0 if wifi_ok_at_start else WIFI_FAILS_FOR_OFFLINE
    fallback_next = 0.0          # next "nothing playing?" double-check (see SPOTIFY_FALLBACK_SECONDS)
    last_player_stamp = None     # last report seen from the radio's own player (radio/nowplaying.py)
    fallback_pb = None           # what that check last found
    next_wifi = start + (WIFI_CHECK_SECONDS if wifi_ok_at_start else WIFI_OFFLINE_RECHECK_SECONDS)
    next_weather = start + (WEATHER_POLL_SECONDS if weather_ok_at_start else WEATHER_RETRY_SECONDS)
    next_forecast = start
    next_device_check = start + 60   # is the radio still in Spotify's device list?
    next_nhl = start + 20          # game-day data: shortly after boot, then as nhl.tick() asks
    next_nascar = start + 40       # Daytona race dates: same idea, nascar.tick()
    next_race = start + 30         # race days, and the race itself: race.tick()
    next_badges = start + 60       # the cars' real numbers: badges.tick()
    next_entries = start + 50      # who's in which car: entries.tick()
    last_spotify_attempt = 0.0
    spotify_backoff_until = 0.0
    sleep_gen_seen = None
    sleep_armed = False

    while True:
        try:
            now = time.time()

            # Wifi/internet. One missed check used to flip the radio to OFF
            # AIR (and the clock face) for a full 30s while the music kept
            # playing - now it takes two misses in a row, a few seconds apart.
            if now >= next_wifi:
                if check_internet_connected():
                    wifi_fails = 0
                    _net_connected = True
                    next_wifi = now + WIFI_CHECK_SECONDS
                else:
                    wifi_fails += 1
                    if wifi_fails >= WIFI_FAILS_FOR_OFFLINE:
                        _net_connected = False
                        next_wifi = now + WIFI_OFFLINE_RECHECK_SECONDS
                    else:
                        next_wifi = now + WIFI_RECHECK_SECONDS

            if now >= next_weather:
                ok = _net_update_weather()
                next_weather = time.time() + (WEATHER_POLL_SECONDS if ok else WEATHER_RETRY_SECONDS)

            if now >= next_forecast:
                forecast = get_forecast()
                if forecast is not None:
                    weather._forecast_snapshot = forecast
                    weather._last_forecast_ok_ts = time.time()
                    next_forecast = time.time() + FORECAST_POLL_SECONDS
                else:
                    next_forecast = time.time() + FORECAST_RETRY_SECONDS

            if now >= next_nhl:
                try:
                    next_nhl = time.time() + nhl.tick()
                except Exception as e:
                    print(f"Game-day update error (continuing): {e}")
                    next_nhl = time.time() + 300

            if now >= next_nascar:
                try:
                    next_nascar = time.time() + nascar.tick()
                except Exception as e:
                    print(f"Race-date update error (continuing): {e}")
                    next_nascar = time.time() + 900

            if now >= next_race:
                try:
                    next_race = time.time() + race.tick()
                except Exception as e:
                    print(f"Race day update error (continuing): {e}")
                    next_race = time.time() + 120

            if now >= next_entries:
                try:
                    next_entries = time.time() + entries.tick(race.schedule())
                except Exception as e:
                    print(f"Car entries update error (continuing): {e}")
                    next_entries = time.time() + 900

            if now >= next_badges:
                try:
                    next_badges = time.time() + badges.tick(since=race.new_pictures(), first=entries.his_numbers())
                except Exception as e:
                    print(f"Car number update error (continuing): {e}")
                    next_badges = time.time() + 900

            # Is the radio still listed as a Spotify device? (raspotify can
            # quietly drop out after a network blip - see restart_receiver.)
            if now >= next_device_check:
                listed = None
                last_pb = _playback_snapshot[0]
                if last_pb and last_pb.get('is_playing') and _playback_on_radio(last_pb):
                    listed = True          # it's playing right now, so it's there
                    spotify.note_receiver_seen()
                elif _net_connected:
                    listed = spotify.check_receiver()
                next_device_check = time.time() + (25.0 if listed is False else 300.0)

            # Spotify.
            now = time.time()
            if state.sleeping:
                interval = SLEEP_POLL_SECONDS
            elif _net_connected:
                # Poll briskly only while the radio itself is playing (the
                # progress bar and song changes need it); when nothing is on
                # the radio, a slower poll still notices music being sent to
                # it within a few seconds.
                last_pb = _playback_snapshot[0]
                if last_pb and last_pb.get('is_playing') and _playback_on_radio(last_pb):
                    interval = SPOTIFY_POLL_SECONDS
                else:
                    interval = SPOTIFY_IDLE_POLL_SECONDS
            else:
                interval = SPOTIFY_OFFLINE_POLL_SECONDS
            due = last_spotify_attempt + interval
            requested = state._spotify_poll_request_at
            if requested is not None:
                due = min(due, max(requested, last_spotify_attempt + SPOTIFY_MIN_POLL_GAP))
            # A hold started by ANY Spotify call (knob, tap, sleep/wake) stops
            # the poll too, not just a 429 the poll itself got.
            due = max(due, spotify_backoff_until, spotify._spotify_blocked_until)
            # The radio's own player just reported something (new song, play,
            # pause...) - pick it up now, not at the next poll. Reading the
            # file needs no internet, so the Spotify hold doesn't apply.
            player_stamp = nowplaying.stamp()
            if player_stamp is not None and player_stamp != last_player_stamp:
                due = now
            if now >= due:
                last_player_stamp = player_stamp
                if requested is not None and now >= requested:
                    state._spotify_poll_request_at = None
                last_spotify_attempt = now
                fresh, ok = None, False
                local = nowplaying.playback(spotify._device_id_cache)
                try:
                    if local is not None:
                        # The radio's own player says what's playing - the
                        # truth, and no Spotify call needed (see radio/nowplaying.py).
                        fresh = local
                    else:
                        fresh = sp.current_playback()
                    ok = True
                except SpotifyException as exc:
                    if getattr(exc, "http_status", None) == 429:
                        # The shared hold (_note_spotify_rate_limit) has
                        # already logged it; this just keeps the poll parked.
                        spotify_backoff_until = time.time() + _spotify_retry_after(exc)
                    else:
                        _log_throttled("spotify", f"Spotify API error "
                                                  f"{getattr(exc, 'http_status', '?')}: {exc}")
                except Exception as exc:
                    _log_throttled("spotify", f"Spotify poll failed: {_net_error_text(exc)}")

                # Spotify sometimes answers "nothing playing" while the radio
                # IS playing (see spotify.fallback_playback). Every so often,
                # double-check through the device list; between those checks,
                # an empty answer doesn't wipe out what the fallback found.
                publish = True
                if ok and not fresh:
                    if time.time() >= fallback_next:
                        fallback_next = time.time() + SPOTIFY_FALLBACK_SECONDS
                        fallback_pb = fallback_playback()
                        if fallback_pb is not None:
                            fresh = fallback_pb
                            _log_throttled("spotify-empty", "Spotify says nothing is playing, but the radio "
                                           "is the active device - using the device list instead.", every=1800.0)
                    elif fallback_pb is not None:
                        publish = False
                elif ok:
                    fallback_pb = None

                if ok and publish:
                    got_at = time.time()
                    _log_recovered("spotify", "Spotify polling working again.")
                    # Hearing back from Spotify proves we're online, whatever
                    # the wifi check last said.
                    wifi_fails = 0
                    _net_connected = True
                    on_radio = _playback_on_radio(fresh)
                    track = (fresh or {}).get('item')
                    if on_radio and track:
                        # Artwork first, THEN publish - the new track and its
                        # artwork reach the screen together (the hard cut)
                        # instead of the title changing under the old picture.
                        _prepare_art_for(track)
                    if on_radio:
                        _sync_volume_from(fresh)
                        spotify.enforce_quiet_hours(fresh)
                    if track:
                        fresh, progress = _sane_timing(fresh, got_at)
                    else:
                        progress = 0.0
                    _playback_snapshot = (fresh, progress, got_at, got_at)

                    if state.sleeping:
                        # Music starting on the radio while it sleeps means
                        # someone sent it here from a phone - wake up for it
                        # rather than play behind a dark screen with the knob
                        # locked out. Only "armed" once the radio has been
                        # seen quiet during THIS sleep, so the pause that goes
                        # with falling asleep can't be mistaken for new music.
                        if state._sleep_generation != sleep_gen_seen:
                            sleep_gen_seen = state._sleep_generation
                            sleep_armed = False
                        playing_here = bool(fresh and fresh.get('is_playing') and on_radio)
                        if not playing_here:
                            sleep_armed = True
                        elif sleep_armed:
                            _wake_from_sleep("music started playing on the radio")
                        elif time.time() - state._sleep_entered_ts >= SLEEP_SETTLE_SECONDS:
                            # Still playing well after going to sleep - the
                            # pause didn't land (network blip). Try again.
                            _pause_radio_if_playing()
        except Exception as e:
            print(f"Network worker error (continuing): {e}")
            time.sleep(2)

        # Rest until something's due - capped short so a change in sleep
        # state or a poll request gets picked up promptly.
        wait = min(next_wifi, next_weather, next_forecast, next_nhl, next_nascar, next_device_check) - time.time()
        _net_wake.wait(max(0.05, min(0.5, wait)))
        _net_wake.clear()


def _start_network_worker(wifi_ok, weather_ok):
    global _net_connected
    _net_connected = wifi_ok
    threading.Thread(target=_network_worker_loop, args=(wifi_ok, weather_ok),
                     daemon=True, name="network-worker").start()
