"""Wood Radio - the entry point systemd runs.

Where things live:
  main.py          the frame loop: decides what to draw each frame and paces it
  config.py        your keys, location and birthdays - updates never touch it
  radio/           the engine
    display.py       screen size and the framebuffer writer
    gfx.py           fonts, colours and shared drawing helpers
    face.py          the clock face, gauges and pointer
    playing.py       the now-playing screen (album art)
    sequences.py     boot, shutdown and sleep/wake animations
    forecast.py      the hidden 5-day forecast (tap the gauge)
    snowpack.py      snow piling up on the Valentine's, Thanksgiving and New
                     Year's scenes while it snows, melting after
    weatherfx.py     the real weather on every face and over album art - rain,
                     drizzle, storms, snow, wind
    weather.py       weather and day/night
    network.py       background worker: Spotify poll, weather, wifi
    spotify.py       Spotify client, rate-limit hold, radio-only controls
    controls.py      knob and touchscreen
    state.py         live state shared between threads (asleep, volume)
    logs.py          quiet logging helpers
  themes/          one file per holiday - see themes/__init__.py
"""

from PIL import Image
import datetime
import random
import time
import signal
import sys as _sys
import threading
import subprocess
import traceback

from radio.controls import TAP_PULSE_COLOR, TAP_PULSE_DURATION, TAP_PULSE_RADIUS
from radio.display import HEIGHT, show_frame, WIDTH
from radio.face import (bulb_breathe, draw_volume_gauge, face_content_key, render_frame,
    VOLUME_GAUGE_ACTIVE_SECONDS)
from radio.forecast import draw_forecast_overlay
from radio.logs import _log_throttled
import radio.health as health
from radio import dial, dialpops, lamps, weatherfx
import themes.gust as theme_gust
from radio.gfx import (_radial_glow, _render_section_times, fonts, Lamp, NeedlePhysics,
    PROFILING, smoothstep)
from radio.network import (_believable_playback, _start_network_worker,
    check_internet_connected)
from radio.playing import draw_album_art
from radio.sequences import play_boot_sequence, play_shutdown_sequence
from radio.spotify import _apply_startup_volume, _pause_radio_if_playing, signed_out_note
from radio.state import _request_spotify_poll
from radio.weather import _net_update_weather, is_night_mode
import radio.controls as controls
import radio.display as display
import radio.gfx as gfx
import radio.network as network
import radio.state as state
import radio.weather as weather
import themes
import themes.base as theme_base

RENDER_DT = 0.15
# Frame pacing. The old fixed `time.sleep(RENDER_DT)` at the bottom of
# main_loop slept a flat 150ms EVERY idle frame on top of however long the
# frame actually took to build - which was the single biggest cost in the
# loop, bigger than rendering and the SPI write combined (~150ms of a
# ~285ms frame was the Pi deliberately idling). Pacing is now adaptive:
# sleep only the remainder of the target frame budget, so the loop runs at
# TARGET_FPS when it can and simply runs flat-out when a frame takes longer
# than the budget. Keeps a ceiling on CPU use without throwing away frames
# the Pi could actually have drawn.
TARGET_FPS = 20.0
TARGET_FRAME_SECONDS = 1.0 / TARGET_FPS
# ...but only while something is actually moving. When nothing is (a settled
# needle, a still clock), the loop drops right down - most of the day is spent
# like that, and a Pi redrawing an unchanging screen 20 times a second is just
# heat in a wooden box. Any input or a song starting cuts the wait short, so
# nothing feels slower.
IDLE_FPS = 5.0                 # nothing moving
PLAYING_FPS = 10.0             # the now-playing screen (the bar ticks, the art breathes)
BUSY_HOLD_SECONDS = 1.2        # stay at full speed this long after the last motion
IDLE_POLL_SECONDS = 0.025      # how often an idle wait checks for input
MODE_TRANSITION_SECONDS = 1.8
GAUGE_REAPPEAR_SECONDS = 1.3


def _input_signature():
    """Anything a person (or Spotify) just did that the screen should answer
    right away: the knob, a tap, the forecast, a theme preview, sleep, a new
    playback reading."""
    return (state._volume_last_change_ts, controls._last_tap_ts, controls._forecast_display_until, health.signature(),
            theme_base._theme_override, theme_base._night_override, state.sleeping,
            state._current_volume, id(network._playback_snapshot))


def _look_decor(theme_decor):
    """The running Decor of the theme whose look is on the face (or None)."""
    owner = themes.look_theme()
    for theme, decor in theme_decor:
        if theme is owner:
            return decor
    return None


def _handle_sigterm(signum, frame_arg):
    """Lets `sudo systemctl stop woodradio.service` trigger a real shutdown
    animation instead of just killing the process - useful for testing the
    sequence on real hardware before the encoder's long-press exists."""
    if state.powering_off:
        # The Pi is shutting down on purpose (long knob hold) - keep the
        # "safe to unplug" note on screen; the panel holds its last picture.
        display.flush()
        _sys.exit(0)
    display.fresh_start()
    _pause_radio_if_playing()
    try:
        # Last known sunrise/sunset - no network call on the way out.
        _, _, sunrise_time, sunset_time = weather._weather_snapshot
        night_mode = is_night_mode(sunrise_time, sunset_time)
        play_shutdown_sequence(fonts, night_mode, 65.0)
    except Exception as e:
        print(f"Shutdown sequence failed: {e}")
    display.flush()
    _sys.exit(0)


_note_font = None


def _draw_note(frame, text):
    """A small rounded dark pill with cream text near the bottom of the screen."""
    from PIL import ImageDraw
    global _note_font
    if _note_font is None:
        _note_font = fonts.get("artist") or next(iter(fonts.values()))
    d = ImageDraw.Draw(frame, "RGBA")
    w = d.textlength(text, font=_note_font)
    x0, x1 = (WIDTH - w) / 2 - 16, (WIDTH + w) / 2 + 16
    y0, y1 = HEIGHT - 58, HEIGHT - 24
    d.rounded_rectangle([x0, y0, x1, y1], radius=17, fill=(16, 13, 10, 200), outline=(250, 240, 225, 70))
    d.text((WIDTH / 2, (y0 + y1) / 2), text, font=_note_font, fill=(250, 240, 225, 255), anchor="mm")
    return frame


HEARTBEAT_FILE = "/dev/shm/woodradio.heartbeat"   # tools/finish_setup.sh's watchdog restarts the radio if this goes stale
_heartbeat_ts = 0.0


def _heartbeat(now):
    global _heartbeat_ts
    if now - _heartbeat_ts >= 10.0:
        _heartbeat_ts = now
        try:
            with open(HEARTBEAT_FILE, "w") as f:
                f.write(str(int(now)))
        except OSError:
            pass


def _power_off():
    """Extra-long knob hold: pause the music, leave a small note on the
    screen, and shut the Pi down properly so it's safe to unplug. (The screen
    keeps showing its last picture after the Pi stops - and its backlight
    stays on while the cord's in - so the note stays readable until then.)"""
    from PIL import ImageDraw
    state.powering_off = True
    t = threading.Thread(target=_pause_radio_if_playing, daemon=True, name="power-off-pause")
    t.start()
    t.join(4.0)

    def note(lines):
        img = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
        d = ImageDraw.Draw(img)
        y = HEIGHT // 2 - 26 * len(lines) // 2
        for text, font, col in lines:
            w = d.textlength(text, font=font)
            d.text(((WIDTH - w) / 2, y), text, font=font, fill=col)
            y += 30
        show_frame(img)
        display.flush()

    big = fonts.get("artist") or next(iter(fonts.values()))
    note([("Shutting down...", big, (200, 190, 175))])
    time.sleep(1.0)
    r = subprocess.run(["sudo", "-n", "systemctl", "poweroff"], capture_output=True, text=True)
    if r.returncode == 0:
        note([("Off", big, (150, 140, 128)), ("safe to unplug when the screen turns white", big, (110, 104, 95))])
        print("Powering off (knob held).")
        time.sleep(60)               # systemd stops this process long before that
        return True
    print(f"Power off failed: {(r.stderr or r.stdout).strip()[:200]}")
    note([("Couldn't power off", big, (200, 120, 100)), ("(needs sudo permission - see log)", big, (110, 104, 95))])
    time.sleep(3)
    state.powering_off = False
    state.power_off_requested = False
    return False


_BLACK = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))


def main_loop():
    pass  # (shared state now lives in its own module)
    pass  # (shared state now lives in its own module)
    pass  # (shared state now lives in its own module)
    signal.signal(signal.SIGTERM, _handle_sigterm)

    fonts_dict = fonts  # module-level dict from the visual module above
    lamp = Lamp()
    needle = NeedlePhysics(62.0)
    volume_needle = NeedlePhysics(state._current_volume)
    _end_poll_asked_for = None  # which Spotify reading already got its track-end poll

    # One weather fetch and one wifi check up front, before the boot
    # animation, so boot knows day/night and the real temperature (same as
    # always). Everything after that runs on the background network worker,
    # started once boot has finished so it can't compete with the animation.
    weather_ok = _net_update_weather()
    wifi_ok = check_internet_connected()
    weather_temp, weather_condition, sunrise_time, sunset_time = weather._weather_snapshot

    # Boot sequence - plays once, respects real day/night state
    boot_night_mode = is_night_mode(sunrise_time, sunset_time)
    boot_target = weather_temp if weather_temp is not None else 65.0
    # Each theme's running animations (easter eggs, twinkle) - see themes/.
    # Made before boot so the theme's boot touch (started by the boot
    # sequence on the very same object) simply carries on in the loop.
    theme_decor = themes.create_decor()
    play_boot_sequence(fonts_dict, boot_night_mode, boot_target, decor=_look_decor(theme_decor))
    _apply_startup_volume()
    needle = NeedlePhysics(boot_target)  # continue from where boot left off
    _start_network_worker(wifi_ok, weather_ok)
    try:
        from radio import webapp          # the phone app (http://radio.local:8080)
        webapp.start()
    except Exception as e:
        print(f"Phone app didn't start: {e}")
    try:
        from radio import autoupdate      # updates itself from GitHub overnight
        autoupdate.start()
    except Exception as e:
        print(f"Auto-update didn't start: {e}")

    # Playback progress is interpolated locally off the wall clock between
    # polls (from the reading in _playback_snapshot), so the bar and mm:ss
    # labels stay smooth even though the worker only hits the API every
    # SPOTIFY_POLL_SECONDS.

    prev_night_mode = boot_night_mode

    # Idle-frame cache: most clock-face frames are visually identical to the
    # one before them (background, date, and gauge tick layout barely move
    # frame to frame) - only a real change (digit rollover, needle actually
    # in motion, a day/night transition, connectivity change) justifies
    # paying render_frame()'s real cost again. Everything else just reuses
    # the last built frame, which turns the vast majority of idle frames
    # into a near-free show_frame() call instead of a ~140ms rebuild.
    _cached_clock_frame = None
    _cached_needle_value = None
    _cached_bulb_level = None
    _cached_lamp_level = None
    _cached_connected = None
    _cached_minute_str = None
    _cached_forecast_showing = None
    _cached_face_key = None
    _cached_mid_roll = False      # the kept face was drawn partway through a minute roll
    NEEDLE_DIRTY_THRESHOLD = 0.05
    BULB_DIRTY_THRESHOLD = 0.01
    LAMP_DIRTY_THRESHOLD = 0.01
    night_progress = 1.0 if prev_night_mode else 0.0
    gauge_alpha = 1.0
    transitioning = False
    transition_start = 0.0
    transition_from = night_progress
    transition_to = night_progress
    reappearing = False
    reappear_start = 0.0

    prev_minute = datetime.datetime.now().strftime("%M")
    digit_roll_active = False
    digit_roll_start = 0.0
    digit_roll_old_minute = prev_minute

    start_time = time.time()

    print("Wood Radio main loop running. Ctrl+C to stop.")

    # --- Temporary profiling: prints avg render/write time every 3s so we
    # can see exactly where frame time is going on real hardware, instead
    # of guessing. Safe to delete once the stutter is diagnosed.
    _prof_render_total = 0.0
    _prof_write_total = 0.0
    _prof_count = 0
    _prof_last_print = time.time()

    prev_sleeping_state = False  # tracks sleeping flag from the previous tick
    _wx = weatherfx.WeatherFX()
    _lamps = lamps.Lamps()        # the plain dial's two bulbs: a loose one, and what a storm does to them
    _struck = None                # the last bolt of lightning that shook the needle
    _jolts = []                   # [(when, how hard)] still to come from it
    _kick_key = None              # which themes (and day/night) were showing last frame
    _busy_until = 0.0             # full speed until then (see IDLE_FPS)
    _next_yield_check = 0.0       # when to next check whether a theme preview should step aside
    last_frame_ts = time.time()   # for real-elapsed-time physics stepping

    while True:
        try:
            now_ts = time.time()
            t = now_ts - start_time
            # Real elapsed time since the previous iteration, not a fixed
            # constant - with adaptive pacing the frame interval varies, and
            # feeding physics a dt that doesn't match reality makes the
            # needle/lamp animate at the wrong speed. Clamped so a long
            # stall (network hiccup, sleep/wake) can't make the spring
            # physics jump wildly on the next frame.
            dt = min(max(now_ts - last_frame_ts, 0.001), 0.25)
            last_frame_ts = now_ts

            # Latest network state, as last published by the background
            # worker - this loop never waits on the network itself.
            weather_temp, weather_condition, sunrise_time, sunset_time = weather._weather_snapshot
            connected = network._net_connected
            _forecast_data = weather._forecast_snapshot
            playback_snap = network._playback_snapshot

            # Sleep/wake transitions are handled here, in the single thread
            # that owns the framebuffer - the encoder's button callback only
            # ever flips the `sleeping` flag, it never draws anything itself.
            _heartbeat(time.time())

            if state.power_off_requested:
                _power_off()
                state.sleeping = True        # if it couldn't power off, stay asleep (dark)
                prev_sleeping_state = True

            if state.sleeping and not prev_sleeping_state:
                # Pause on a side thread so the animation starts right away
                # instead of waiting on Spotify. If the pause doesn't land
                # (network blip), the network worker notices the radio still
                # playing once it's asleep and sends it again.
                threading.Thread(target=_pause_radio_if_playing, daemon=True,
                                 name="sleep-pause").start()
                try:
                    play_shutdown_sequence(fonts_dict, is_night_mode(sunrise_time, sunset_time), needle.value,
                                           decor=_look_decor(theme_decor))
                except Exception as e:
                    print(f"Sleep animation failed: {e}")
                prev_sleeping_state = True

            if not state.sleeping and prev_sleeping_state:
                wake_snap = network._playback_snapshot
                playing_since_sleep = (wake_snap[3] > state._sleep_entered_ts
                                       and _believable_playback(wake_snap, time.time()) is not None)
                if not playing_since_sleep:
                    # The encoder is continuous with no end stops, so its
                    # position tells us nothing about the real volume - come
                    # back at a known, modest level rather than wherever it
                    # happened to be before sleeping. (Side thread, so the
                    # wake animation doesn't wait on Spotify.)
                    threading.Thread(target=_apply_startup_volume, daemon=True,
                                     name="wake-volume").start()
                # Otherwise music is playing through the radio, confirmed by a
                # reading taken AFTER this sleep began (someone sent it here
                # while it slept, which is what woke it) - leave the volume
                # alone; forcing the startup level would yank it down
                # mid-song. The network worker keeps _current_volume matched
                # to the real level. (A reading from before the sleep doesn't
                # count - that music was paused by the sleep itself.)
                # Sleep/wake stays in the same process, so a manually
                # browsed theme (hold-and-twist) would otherwise sit there
                # until its own sunrise/sunset expiry - which could be
                # hours away. Every wake is a clean slate: drop back to
                # whatever theme actually applies right now, same as a
                # real cold boot already does (these globals start at None
                # anyway). No more digging back through the whole cycle by
                # hand to get "normal" back.
                theme_base._theme_override = None
                theme_base._night_override = None
                theme_base._theme_override_expires_at = None
                _kick_key = None              # the themes' first animations come quickly after a wake
                try:
                    wake_target = weather_temp if weather_temp is not None else 65.0
                    play_boot_sequence(fonts_dict, is_night_mode(sunrise_time, sunset_time), wake_target,
                                       decor=_look_decor(theme_decor))
                    needle = NeedlePhysics(wake_target)
                except Exception as e:
                    print(f"Wake animation failed: {e}")
                prev_sleeping_state = False

            if state.sleeping:
                # Dark until the knob is held again - or until music starts
                # playing on the radio (the network worker keeps a slow
                # Spotify poll going while asleep, to notice exactly that).
                show_frame(_BLACK, kept=True)    # sent once; the same picture again costs nothing
                time.sleep(0.1)
                continue

            if theme_base._theme_override is not None and now_ts >= _next_yield_check:
                # A theme picked earlier in the day (to look at it, or left on
                # by mistake) steps aside when a game night begins - 2026-10-21:
                # a Halloween preview from that morning kept the Flyers look
                # from coming on by itself. A theme picked DURING the game stays.
                _next_yield_check = now_ts + 5.0
                try:
                    if themes.preview_should_yield(theme_base._theme_override,
                                                   theme_base._theme_override_since, now_ts):
                        print("Game night - ending the theme preview")
                        theme_base._theme_override = None
                        theme_base._night_override = None
                        theme_base._theme_override_expires_at = None
                except Exception as e:
                    _log_throttled("yield-check", f"Preview check failed: {e}")

            if (theme_base._theme_override_expires_at is not None
                    and datetime.datetime.now() >= theme_base._theme_override_expires_at):
                # A manually-browsed theme (and/or forced day/night look) has
                # run its course - back to normal auto behavior until the
                # knob is used again.
                print("Theme preview expired - back to auto")
                theme_base._theme_override = None
                theme_base._night_override = None
                theme_base._theme_override_expires_at = None

            # Only music actually playing through the radio shows the playing
            # screen, and short network hiccups don't flash it back to the
            # clock (see _believable_playback).
            radio_playback = _believable_playback(playback_snap, now_ts)
            is_playing = radio_playback is not None
            state.on_face = not is_playing
            _plain = not is_playing and dial.ready()     # the plain face is up: it has pop-ups of its own

            current_night_mode = is_night_mode(sunrise_time, sunset_time)
            if current_night_mode != prev_night_mode and not transitioning:
                transitioning = True
                transition_start = now_ts
                transition_from = night_progress
                transition_to = 1.0 if current_night_mode else 0.0
                reappearing = False
                prev_night_mode = current_night_mode

            if transitioning:
                elapsed = now_ts - transition_start
                frac = min(1.0, elapsed / MODE_TRANSITION_SECONDS)
                night_progress = transition_from + (transition_to - transition_from) * smoothstep(0, 1, frac)
                gauge_alpha = max(0.0, 1.0 - frac ** 0.45)
                if frac >= 1.0:
                    transitioning = False
                    reappearing = True
                    reappear_start = now_ts
            elif reappearing:
                elapsed = now_ts - reappear_start
                frac = min(1.0, elapsed / GAUGE_REAPPEAR_SECONDS)
                gauge_alpha = smoothstep(0, 1, frac)
                if frac >= 1.0:
                    reappearing = False
                    gauge_alpha = 1.0
            else:
                gauge_alpha = 1.0

            current_minute = datetime.datetime.now().strftime("%M")
            if current_minute != prev_minute and not digit_roll_active:
                digit_roll_active = True
                digit_roll_start = now_ts
                digit_roll_old_minute = prev_minute
                prev_minute = current_minute

            digit_roll_progress = None
            if digit_roll_active:
                elapsed = now_ts - digit_roll_start
                digit_roll_progress = min(1.0, elapsed / dial.ROLL_SECONDS)
                if digit_roll_progress >= 1.0:
                    digit_roll_active = False
                    digit_roll_progress = None

            # Quantized to discrete steps. The raw lamp value is a pair of
            # slow sines, so it lands on a slightly different number every
            # single frame - and since it's applied as a brightness multiply
            # across the WHOLE image, that nudged every pixel by a unit or
            # two and made the entire screen read as "changed" to the
            # dirty-row diff in show_frame(). Snapping it to ~0.004 steps is
            # far below the visible threshold (about 1 level out of 255) but
            # means the full-screen repaint only happens when the glow
            # actually crosses a step, not 15 times a second.
            lamp_level = round(lamp.level(t, dt) / 0.004) * 0.004
            bulb_level = bulb_breathe(t)

            while _jolts and now_ts >= _jolts[0][0]:
                needle.velocity += _jolts.pop(0)[1]
            if weather_temp is not None:
                needle_value = needle.step(weather_temp, dt)
            else:
                needle_value = needle.value
            needle_energy = min(abs(needle.velocity) / 15.0, 1.0)

            _prof_render_start = time.perf_counter()
            if is_playing:
                track = radio_playback['item']
                # Song change is a clean cut - straight to the next track's
                # artwork. No static blip, no dissolve.

                duration_ms = track.get('duration_ms') or 1
                # Advance the last real reading by however long ago we took it.
                progress_ms = playback_snap[1] + (now_ts - playback_snap[2]) * 1000.0
                if progress_ms >= duration_ms:
                    # Track has run out - clamp the bar and ask the worker for
                    # a fresh poll right away, so the song change lands
                    # promptly instead of up to a full interval late.
                    # Asked ONCE per reading: this runs every frame, and when
                    # Spotify keeps reporting the finished song (end of a
                    # playlist, or a stale reading during an outage) asking
                    # every frame turned into a poll every second, nonstop.
                    progress_ms = duration_ms
                    # Only when Spotify's own reading was still short of the
                    # end (so it's really our clock that ran out), and only
                    # once per reading.
                    if (_end_poll_asked_for != playback_snap[2]
                            and playback_snap[1] < duration_ms - 1000):
                        _end_poll_asked_for = playback_snap[2]
                        _request_spotify_poll()
                blink_on = int(t * 2) % 2 == 0
                frame = draw_album_art(fonts_dict, track, int(progress_ms), duration_ms, blink_on, t)
            else:
                _now = datetime.datetime.now()
                _hour_str = _now.strftime("%I").lstrip("0") or "12"
                _minute_str = _now.strftime("%M")
                _forecast_showing = time.time() < controls._forecast_display_until

                _face_key = face_content_key()
                # A theme playing a pre-rendered clip under the face (Daytona)
                # asks for the face to be held: the ON AIR bulb's breathing and
                # tiny needle drift wait until the clip is done, so a ~140ms
                # face rebuild never lands in the middle of it. Real changes
                # (the minute, a transition, the forecast...) still go through.
                _hold = any(themes.hold_face(decor) for theme, decor in theme_decor if theme.NAME in themes.showing())
                if (digit_roll_active or _cached_mid_roll) and _cached_lamp_level is not None:
                    # a change of lamp level touches every row of the screen, and
                    # sending all of it just as the minute starts to roll cost
                    # the roll its first few steps - so that waits a moment
                    lamp_level = _cached_lamp_level
                _needs_render = (
                    _cached_clock_frame is None
                    or _face_key != _cached_face_key
                    or transitioning
                    or reappearing
                    or digit_roll_active
                    or _cached_mid_roll      # the roll just ended: draw the settled minute
                    or _minute_str != _cached_minute_str
                    or connected != _cached_connected
                    or _forecast_showing != _cached_forecast_showing
                    or abs(needle_value - (_cached_needle_value or 0)) > (1.0 if _hold else NEEDLE_DIRTY_THRESHOLD)
                    or (not _hold and abs(bulb_level - (_cached_bulb_level or 0)) > BULB_DIRTY_THRESHOLD)
                    or abs(lamp_level - (_cached_lamp_level or 0)) > LAMP_DIRTY_THRESHOLD
                )

                # Gauge fades out (not just visually hidden - genuinely not
                # drawn) whenever the forecast overlay is showing, using
                # the exact same gauge_alpha mechanism that already handles
                # the gauge's dissolve during day/night transitions -
                # reused rather than adding a new "suppress" parameter.
                _effective_gauge_alpha = 0.0 if _forecast_showing else gauge_alpha

                if _needs_render:
                    frame = render_frame(t, night_progress, _effective_gauge_alpha, needle_value, lamp_level, bulb_level,
                                          digit_roll_progress=digit_roll_progress,
                                          old_minute=digit_roll_old_minute if digit_roll_active else None,
                                          new_minute=_minute_str, hour_str=_hour_str,
                                          connected=connected, needle_energy=needle_energy,
                                          show_gauge=not _forecast_showing)
                    _cached_clock_frame = frame
                    _cached_needle_value = needle_value
                    _cached_bulb_level = bulb_level
                    _cached_lamp_level = lamp_level
                    _cached_connected = connected
                    _cached_minute_str = _minute_str
                    _cached_forecast_showing = _forecast_showing
                    _cached_face_key = _face_key
                    _cached_mid_roll = digit_roll_active
                else:
                    frame = _cached_clock_frame

                if _plain and not transitioning and not reappearing:
                    if _wx.bulb_now(now_ts) and current_night_mode:
                        _lamps.play_up(now_ts)
                    frame = _lamps.draw(frame, now_ts, current_night_mode,
                                        quiet=(_forecast_showing or digit_roll_active or _wx.kind is not None or _wx.deep > 0.01
                                               or _wx.frost > 0.05 or now_ts - state._volume_last_change_ts < 10))

                if _forecast_showing:
                    frame = frame.copy()
                    (dialpops.forecast if _plain else draw_forecast_overlay)(frame, current_night_mode, _forecast_data)

            _prof_render_total += time.perf_counter() - _prof_render_start

            # Holiday dressing. Drawn here rather than inside render_frame so
            # the cached clock frame isn't mutated - decorations animate every
            # frame, the face underneath usually doesn't. One file per theme,
            # under themes/.
            # A theme that has its own whole-face look only dresses the face
            # while it's the one wearing it - on a Flyers game day in October,
            # Halloween's spider doesn't drop in front of the skyline.
            _look_owner = themes.look_theme()
            _showing = themes.showing()
            if (_showing, current_night_mode) != _kick_key:
                # a theme just showed up (boot, wake, the knob, dusk/dawn):
                # don't make anyone wait minutes for its first animation
                _was = () if _kick_key is None else _kick_key[0]
                for theme, decor in theme_decor:
                    if theme.NAME in _showing and (theme.NAME not in _was or _kick_key is None
                                                   or _kick_key[1] != current_night_mode):
                        themes.kick_decor(decor, now_ts)
                _kick_key = (_showing, current_night_mode)
            for theme, decor in theme_decor:
                if theme.NAME in _showing and (getattr(theme, "LOOK", None) is None or theme is _look_owner):
                    if is_playing:
                        # over a song's artwork only the theme's gust blows
                        # through now and then (leaves, snow, shamrocks...) -
                        # nothing else from the scene carries over
                        try:
                            if not themes.gust_due(decor, now_ts):
                                continue
                            _dressed = frame.copy()
                            themes.draw_gust(decor, _dressed, current_night_mode, now_ts)
                            frame = _dressed
                        except Exception:
                            _log_throttled(f"gust-{theme.NAME}",
                                           f"{theme.NAME} gust error (skipped):\n{traceback.format_exc(limit=4)}",
                                           every=600.0)
                        continue
                    if (theme_base._theme_override == theme.NAME
                            and now_ts - theme_base._theme_override_since < theme_base.SHOWCASE_SECONDS):
                        # just picked on the knob: show off - every animation back to back
                        # (for a few minutes; a preview left on goes back to normal timing)
                        themes.showcase(decor, now_ts)
                    _dressed = frame.copy()
                    try:
                        decor.draw(_dressed, current_night_mode, t, dt)
                        frame = _dressed
                    except Exception:
                        # one theme's decoration going wrong mustn't freeze the
                        # whole face - skip it this frame and say why in the log
                        _log_throttled(f"decor-{theme.NAME}",
                                       f"{theme.NAME} decoration error (skipped):\n{traceback.format_exc(limit=4)}",
                                       every=600.0)

            # The real weather, on every face and over album art: rain,
            # drizzle, storms, snow - and wind, which blows the theme's
            # gust harder (radio/weatherfx.py). Not in the Flyers' arena,
            # which has a roof (a theme's NO_WEATHER).
            _no_weather = not is_playing and getattr(_look_owner, "NO_WEATHER", False)
            try:
                if _wx.update(weather_condition, weather.weather_extra(), now_ts):
                    for _t, _d in theme_decor:           # a preview just started: blow the gust now
                        if getattr(_d, "gust", None) is not None and not _d.gust.active():
                            _d.gust.next_at = now_ts + 1.0
                theme_gust.WIND = 1.0 if _no_weather else _wx.wind_factor()
                if not _no_weather:
                    frame = _wx.draw(frame, current_night_mode, now_ts, on_art=is_playing, plain=_look_owner is None,
                                     look=getattr(_look_owner, "NAME", None))
                if _wx.bolt is not None and _wx.bolt[0] != _struck:
                    _struck = _wx.bolt[0]
                    if _plain:                           # lightning: the lamps sag, and the needle jumps
                        _lamps.strike(now_ts, current_night_mode)
                        _way = random.choice((-1, 1))
                        _jolts = [(now_ts + 0.04, _way * random.uniform(8, 13)), (now_ts + 0.30, -_way * random.uniform(4, 8))]
            except Exception:
                _log_throttled("weatherfx", f"weather effect error (skipped):\n{traceback.format_exc(limit=4)}",
                               every=600.0)

            volume_needle_value = volume_needle.step(state._current_volume, dt, stiffness=1.6)
            _vol_elapsed = time.time() - state._volume_last_change_ts if state._volume_last_change_ts > 0 else 999.0
            _vol_brightness = max(0.0, 1.0 - _vol_elapsed / VOLUME_GAUGE_ACTIVE_SECONDS)
            if _plain:
                frame = dialpops.volume(frame, volume_needle_value, _vol_brightness, current_night_mode, now_ts)
            else:
                frame = draw_volume_gauge(frame, volume_needle_value, _vol_brightness, current_night_mode)

            # The health screen (tap the ON AIR corner) - over everything, on
            # the face or a song alike.
            if health.showing(now_ts):
                frame = health.draw_overlay(frame.copy(), now_ts)

            # A short note (the playlist the knob just picked), or a standing
            # warning if Spotify can't be reached/used - small, at the bottom.
            _note = state.toast[0] if now_ts < state.toast[1] else None
            if _note is None and not is_playing and int(now_ts) % 60 < 20:
                _note = signed_out_note(now_ts)      # shown 20 s of every minute, not nagging
            if _plain:
                frame = dialpops.note(frame, _note, current_night_mode, now_ts)    # (None too: the plate has to drop away)
            else:
                dialpops.forget_note()
                if _note:
                    frame = _draw_note(frame.copy(), _note)

            if controls._last_tap_ts and (now_ts - controls._last_tap_ts) < TAP_PULSE_DURATION:
                _tap_p = (now_ts - controls._last_tap_ts) / TAP_PULSE_DURATION
                _tap_alpha = int(200 * (1.0 - _tap_p))
                if _tap_alpha > 4:
                    frame = frame.copy()
                    _tap_glow = _radial_glow(TAP_PULSE_RADIUS * 2, TAP_PULSE_RADIUS * 2,
                                              TAP_PULSE_RADIUS, TAP_PULSE_RADIUS, TAP_PULSE_RADIUS,
                                              TAP_PULSE_COLOR, _tap_alpha)
                    frame.paste(_tap_glow, (int(controls._last_tap_x - TAP_PULSE_RADIUS),
                                             int(controls._last_tap_y - TAP_PULSE_RADIUS)), _tap_glow)

            _prof_write_start = time.perf_counter()
            show_frame(frame, kept=True)
            _prof_write_total += time.perf_counter() - _prof_write_start
            _prof_count += 1
            if PROFILING and now_ts - _prof_last_print >= 3.0 and _prof_count > 0:
                print(f"[profile] avg render: {(_prof_render_total/_prof_count)*1000:.2f} ms | "
                      f"avg show_frame: {(_prof_write_total/_prof_count)*1000:.2f} ms | "
                      f"{_prof_count} frames ({_prof_count/(now_ts-_prof_last_print):.1f} fps)")
                _tot_writes = display._fb_write_calls + display._fb_skipped_frames
                if _tot_writes > 0:
                    _avg_rows = (display._fb_rows_written / display._fb_write_calls) if display._fb_write_calls else 0
                    print(f"[profile-fb] avg rows written: {_avg_rows:.0f}/{HEIGHT} "
                          f"({_avg_rows/HEIGHT*100:.0f}% of screen) | "
                          f"{display._fb_skipped_frames} frames skipped entirely (no change)")
                    display._fb_rows_written = 0
                    display._fb_write_calls = 0
                    display._fb_skipped_frames = 0
                if gfx._render_section_count > 0:
                    breakdown = " | ".join(
                        f"{name}: {(total/gfx._render_section_count)*1000:.2f}ms"
                        for name, total in _render_section_times.items()
                    )
                    print(f"[profile-detail] {breakdown}")
                    _render_section_times.clear()
                    gfx._render_section_count = 0
                _prof_render_total = 0.0
                _prof_write_total = 0.0
                _prof_count = 0
                _prof_last_print = now_ts

            # Adaptive pacing: sleep only what's left of the frame budget.
            # If the frame already took longer than the budget, don't sleep
            # at all - previously this always slept a flat 150ms on top of
            # the frame's real cost regardless of how long it took.
            _moving = (transitioning or reappearing or digit_roll_active
                       or abs(needle.velocity) > 0.05
                       or (weather_temp is not None and abs(weather_temp - needle_value) > 0.05)
                       or _vol_brightness > 0.0
                       or abs(volume_needle.velocity) > 0.05
                       or (controls._last_tap_ts and now_ts - controls._last_tap_ts < TAP_PULSE_DURATION)
                       or now_ts < state.toast[1] + 0.5
                       or dialpops.busy(now_ts)
                       or (_plain and _lamps.busy(now_ts))
                       or (_wx.busy(now_ts) and not _no_weather)
                       or any((themes.gust_busy(decor) if is_playing else themes.decor_busy(decor))
                              for theme, decor in theme_decor
                              if theme.NAME in _showing and (getattr(theme, "LOOK", None) is None
                                                     or theme is _look_owner)))
            if _moving:
                _busy_until = now_ts + BUSY_HOLD_SECONDS
            if now_ts < _busy_until:
                _frame_budget = TARGET_FRAME_SECONDS
            else:
                _theme_fps = 0 if is_playing else max(
                    [themes.decor_fps(decor) for theme, decor in theme_decor
                     if theme is _look_owner and theme.NAME in _showing] or [0])       # the Flyers' game: 10
                _frame_budget = 1.0 / max(PLAYING_FPS if is_playing else IDLE_FPS, 0 if _no_weather else _wx.fps(), _theme_fps)   # rain falls at 10
            _frame_elapsed = time.time() - now_ts
            _wait = _frame_budget - _frame_elapsed
            if _frame_budget <= TARGET_FRAME_SECONDS:
                time.sleep(max(0.0, _wait))
            else:
                # an idle wait - but come straight back for any input
                _sig = _input_signature()
                _wake_at = time.time() + _wait
                while time.time() < _wake_at:
                    time.sleep(min(IDLE_POLL_SECONDS, max(0.0, _wake_at - time.time())))
                    if _input_signature() != _sig:
                        _busy_until = time.time() + BUSY_HOLD_SECONDS
                        break

        except KeyboardInterrupt:
            print("Stopped.")
            break
        except Exception as e:
            # the whole story once (then every 10 minutes while it lasts), a short line otherwise
            _log_throttled(f"loop-{type(e).__name__}-{e}"[:120],
                           f"Loop error (continuing):\n{traceback.format_exc(limit=6)}", every=600.0)
            time.sleep(2)


if __name__ == "__main__":
    main_loop()
