"""Knob (rotary encoder) and touchscreen input."""

import datetime
import time
import threading
from gpiozero import RotaryEncoder, Button as GPIOButton
from evdev import InputDevice, ecodes, list_devices

from radio.display import HEIGHT, WIDTH
from radio.forecast import FORECAST_DISPLAY_SECONDS
import radio.health as health
from radio.spotify import (_find_radio_device_id, _radio_not_found,
    _report_spotify_error, _spotify_control, sp, touch_next_track, touch_play_pause, next_playlist,
    touch_previous_track)
from radio.weather import _on_today
from themes.base import THEME_CYCLE
import radio.state as state
import radio.weather as weather
import themes.base as theme_base

VOLUME_SYNC_QUIET_SECONDS = 4.0      # knob must be idle this long before syncing to Spotify's volume


# ---------------------------------------------------------------------------
# Rotary encoder - volume (turn), play/pause (single press),
# next track (double press), sleep/wake toggle (~2s hold), theme preview
# (hold the knob down AND twist it - cycles through the holiday themes on
# demand; whatever you land on stays up for the rest of the day/night and
# reverts to normal auto/date behavior at the next sunrise or sunset).
#
# gpiozero pin numbers are BCM GPIO numbers, not physical header pin numbers:
#   CLK -> physical pin 29 -> BCM GPIO5
#   DT  -> physical pin 31 -> BCM GPIO6
#   SW  -> physical pin 33 -> BCM GPIO13
# Callbacks below run on gpiozero's own background thread, not the render
# loop, so a slow Spotify call here never stalls the display.
# ---------------------------------------------------------------------------
ENCODER_CLK_BCM = 5
ENCODER_DT_BCM = 6
ENCODER_SW_BCM = 13

VOLUME_STEP = 4          # percent per detent
VOLUME_DEBOUNCE = 0.12   # after the knob stops: send the final level this soon
VOLUME_SEND_EVERY = 0.3  # while it's still turning: send the level this often, so the
                         # sound follows the knob instead of waiting for it to stop
                         # (~3 calls a second at most - easy on Spotify's rate limits)
DOUBLE_PRESS_WINDOW = 0.35  # seconds to wait for a second press
HOLD_TIME = 2.0          # seconds held = sleep/wake toggle
POWER_OFF_HOLD = 8.0     # keep holding this long (in total) = shut the Pi down so it's safe to unplug
AUTO_WAKE_HOLD_GRACE = HOLD_TIME + 1.5   # a hold finishing this soon after an auto-wake was a "wake"

_theme_gesture_active = False   # True once a hold+twist has been seen this press
_theme_override_index = 0       # position in THEME_CYCLE while browsing
_theme_step_accum = 0            # detents accumulated toward the next theme change
THEME_STEPS_PER_CHANGE = 3       # detents required to advance one theme - a single
                         # Spotify's real value by the network worker (no extra API calls:
                         # it rides along on the regular playback poll)
_volume_send_timer = None
_press_pending_timer = None

_encoder = RotaryEncoder(ENCODER_CLK_BCM, ENCODER_DT_BCM, max_steps=0)
_encoder_button = GPIOButton(ENCODER_SW_BCM, pull_up=True, hold_time=HOLD_TIME, bounce_time=0.05)


_volume_last_send_ts = 0.0
_volume_last_sent = None


def _send_volume():
    global _volume_send_timer, _volume_last_send_ts, _volume_last_sent
    _volume_send_timer = None
    level = state._current_volume
    if level == _volume_last_sent and time.time() - _volume_last_send_ts < 2.0:
        return
    _volume_last_send_ts = time.time()
    _volume_last_sent = level
    try:
        device_id = _find_radio_device_id()
        if device_id is None:
            # Without the radio's own id, sp.volume() changes whatever device
            # is active - it could turn a phone up or down.
            _radio_not_found()
            return
        _spotify_control(lambda: sp.volume(state._current_volume, device_id=device_id))
    except Exception as e:
        _report_spotify_error("Volume control failed", e)


def _adjust_volume(delta):
    global _volume_send_timer
    if state.sleeping:
        return
    from radio import settings
    cap = settings.quiet_max_volume()
    state._current_volume = max(0, min(100 if cap is None else cap, state._current_volume + delta))
    state._volume_last_change_ts = time.time()
    state._volume_touch_ts = state._volume_last_change_ts
    if _volume_send_timer:
        _volume_send_timer.cancel()
    since = time.time() - _volume_last_send_ts
    # still turning and it's been a moment since the last send: send now,
    # otherwise send shortly after the knob settles
    delay = 0.0 if since >= VOLUME_SEND_EVERY else max(VOLUME_DEBOUNCE, VOLUME_SEND_EVERY - since)
    _volume_send_timer = threading.Timer(delay, _send_volume)
    _volume_send_timer.daemon = True
    _volume_send_timer.start()


def _do_single_press():
    global _press_pending_timer
    _press_pending_timer = None
    if state.sleeping:
        return
    touch_play_pause()


def _do_double_press():
    global _press_pending_timer
    if _press_pending_timer:
        _press_pending_timer.cancel()
        _press_pending_timer = None
    if state.sleeping:
        return
    touch_next_track()


_press_count = 0
_press_deferred = False      # the press window closed while the knob was still down
_hold_fired = False          # this press has already become a hold (sleep/wake)


def _do_presses():
    """The press window closed: 1 press = play/pause, 2 = next track,
    3 = next playlist."""
    global _press_pending_timer, _press_deferred
    _press_pending_timer = None
    if _encoder_button.is_pressed:
        # Still held down: this might be the start of a long hold (sleep, or
        # the 8-second power off), and a hold must not also start the music -
        # that music would wake the radio the moment it went to sleep. Decide
        # when the knob is let go: a slow click still counts as a click.
        _press_deferred = True
        return
    n = _press_count
    if state.sleeping:
        return
    if n >= 3:
        threading.Thread(target=next_playlist, daemon=True, name="next-playlist").start()
    elif n == 2:
        touch_next_track()
    else:
        touch_play_pause()


def _on_encoder_pressed():
    global _press_pending_timer, _press_count, _press_deferred, _hold_fired
    _press_deferred = False
    _hold_fired = False
    if _press_pending_timer is None:
        _press_count = 0
    else:
        _press_pending_timer.cancel()
    _press_count += 1
    # wait out the window after every press, so a third press can still land
    _press_pending_timer = threading.Timer(DOUBLE_PRESS_WINDOW, _do_presses)
    _press_pending_timer.daemon = True
    _press_pending_timer.start()


def _on_encoder_held():
    global _press_pending_timer, _press_deferred, _hold_fired
    _press_deferred = False
    _hold_fired = True
    if _press_pending_timer:
        _press_pending_timer.cancel()
        _press_pending_timer = None
    if _theme_gesture_active:
        # This hold was spent browsing themes, not asking to sleep - don't
        # also toggle sleep just because the hold crossed HOLD_TIME.
        return
    # Keep holding past POWER_OFF_HOLD = power off (sleep happens first at
    # HOLD_TIME, so the music is already paused and the screen dark by then).
    threading.Thread(target=_watch_for_power_off, args=(time.time() - HOLD_TIME,),
                     daemon=True, name="power-off-hold").start()
    if not state.sleeping and time.time() - state._auto_woke_ts < AUTO_WAKE_HOLD_GRACE:
        # Music sent from a phone woke the radio while this hold was in
        # progress - the hold was someone waking it by hand, and that's
        # already happened. Toggling here would put it straight back to
        # sleep and pause the music that was just sent.
        print("Already awake (woke for incoming music) - ignoring this hold")
        return
    # Only flip the flag here - main_loop (the one thread that owns the
    # framebuffer) is responsible for actually playing the transition
    # animation and updating the screen, so two threads never write to
    # the display at the same time.
    if not state.sleeping:
        state._sleep_entered_ts = time.time()
        state._sleep_generation += 1
        state.sleeping = True
    else:
        state.sleeping = False
    print("Sleep requested" if state.sleeping else "Wake requested")


def _watch_for_power_off(pressed_at):
    """Runs while the knob stays held after the sleep toggle. Let go before
    POWER_OFF_HOLD and nothing more happens; hold on and main_loop powers the
    Pi down (radio.main: _power_off)."""
    while _encoder_button.is_pressed:
        if _theme_gesture_active:
            return
        if time.time() - pressed_at >= POWER_OFF_HOLD:
            state.power_off_requested = True
            print("Power off requested (knob held)")
            return
        time.sleep(0.05)


def _wake_from_sleep(reason):
    """Wake without the knob - used when music starts playing on the radio
    while it's asleep (someone sent it here from a phone). Sleep used to
    leave that music playing behind a dark screen, with the knob locked out
    of changing the volume. main_loop plays the normal wake animation."""
    pass  # (shared state now lives in its own module)
    if state.sleeping:
        print(f"Waking: {reason}")
        state._auto_woke_ts = time.time()   # stamped BEFORE the flag flips (see _on_encoder_held)
        state.sleeping = False


def _on_encoder_released():
    global _theme_gesture_active, _theme_step_accum, _press_deferred
    if _press_deferred and not _hold_fired and not _theme_gesture_active:
        _press_deferred = False
        threading.Thread(target=_do_presses, daemon=True, name="slow-click").start()
    _press_deferred = False
    _theme_gesture_active = False
    _theme_step_accum = 0


def _next_theme_boundary():
    """The next sunrise or sunset from now (whichever comes first), used to
    time a manually-browsed theme back out to auto. Falls back to 12 hours
    out if weather hasn't loaded yet, rather than never expiring."""
    now = datetime.datetime.now()
    candidates = []
    for t in (weather._last_sunrise_time, weather._last_sunset_time):
        if t is None:
            continue
        # Same time of day moved onto today first. The raw fetched datetime
        # broke once the last good weather reading was more than a day old:
        # "plus one day" was still in the past, so a preview expired the
        # moment it was picked.
        t = _on_today(t, now)
        if t <= now:
            t = t + datetime.timedelta(days=1)
        candidates.append(t)
    if not candidates:
        return now + datetime.timedelta(hours=12)
    return min(candidates)


def _cycle_theme(step):
    global _theme_override_index
    _theme_override_index = (_theme_override_index + step) % len(THEME_CYCLE)
    choice, night = THEME_CYCLE[_theme_override_index]
    theme_base._theme_override = choice
    theme_base._night_override = night
    theme_base._theme_override_since = time.time()
    is_previewing = choice is not None or night is not None
    theme_base._theme_override_expires_at = _next_theme_boundary() if is_previewing else None
    label = choice or "auto"
    if night is not None:
        label += " (night)" if night else " (day)"
    print(f"Theme preview: {label}")


def _on_encoder_rotated(step):
    global _theme_gesture_active, _press_pending_timer, _theme_step_accum
    if _encoder_button.is_pressed:
        # Holding the knob down while turning it browses themes instead of
        # adjusting volume - and it means this press was a theme gesture,
        # not a click, so cancel any pending single/double-press timer and
        # don't let _on_encoder_held fire the sleep toggle either.
        _theme_gesture_active = True
        if _press_pending_timer:
            _press_pending_timer.cancel()
            _press_pending_timer = None
        # A single detent used to jump a full theme, which read as way too
        # sensitive on the knob. Require a few detents in the same direction
        # before actually advancing, so a light nudge doesn't skip themes -
        # a reversal resets the count rather than partially cancelling it,
        # so changing your mind mid-twist doesn't sneak through an early
        # change.
        if (step > 0) != (_theme_step_accum > 0) and _theme_step_accum != 0:
            _theme_step_accum = 0
        _theme_step_accum += step
        if abs(_theme_step_accum) >= THEME_STEPS_PER_CHANGE:
            _cycle_theme(1 if _theme_step_accum > 0 else -1)
            _theme_step_accum = 0
        return
    _adjust_volume(VOLUME_STEP * step)


_encoder.when_rotated_clockwise = lambda: _on_encoder_rotated(1)
_encoder.when_rotated_counter_clockwise = lambda: _on_encoder_rotated(-1)
_encoder_button.when_pressed = _on_encoder_pressed
_encoder_button.when_released = _on_encoder_released
_encoder_button.when_held = _on_encoder_held


# ---------------------------------------------------------------------------
# Touchscreen - left third = previous track, middle third = play/pause,
# right third = next track. The touch controller's raw X/Y axes don't line
# up with the screen's visual orientation (confirmed by calibration taps on
# real hardware) - raw Y tracks left/right, inverted (right = low Y, left =
# high Y) - so zone classification uses raw Y alone. Runs in its own daemon
# thread reading evdev events directly, same pattern as the encoder's
# gpiozero callbacks: this thread only classifies taps and calls the
# existing touch_play_pause()/touch_next_track()/touch_previous_track()
# functions, never touches the framebuffer itself.
# ---------------------------------------------------------------------------
TOUCH_Y_LEFT_THRESHOLD = 2637    # raw Y above this = left third = previous track
TOUCH_Y_RIGHT_THRESHOLD = 1552   # raw Y below this = right third = next track
# Raw X tracks vertical position (confirmed during the original touch
# calibration - top taps landed ~460-840, bottom taps ~3460-3620). The
# panel's since been remounted upside-down, and that same 180-degree flip
# that swapped next/previous for the Y zones flips this too: what was
# physically "top" (low raw X) is now the VISUAL bottom, which is where the
# gauge sits. This threshold is inferred from that same flip logic, not
# independently re-measured with real taps post-remount the way Y was -
# worth confirming live and nudging if the gauge tap doesn't land right.
TOUCH_X_GAUGE_THRESHOLD = 2000   # raw X below this = visual bottom half = gauge area

# Raw ranges of the XPT2046 (from the original calibration taps). Used only to
# place the tap glow where the finger actually landed; the zone thresholds
# above still decide what the tap DOES. The panel is mounted upside-down, so
# raw Y high = visual right, and raw X low = visual bottom.
TOUCH_RAW_Y_MIN, TOUCH_RAW_Y_MAX = 467, 3722
TOUCH_RAW_X_MIN, TOUCH_RAW_X_MAX = 450, 3620


def _touch_to_screen(rx, ry):
    """Raw touch values -> (screen x, screen y), clamped onto the screen."""
    fx = (ry - TOUCH_RAW_Y_MIN) / float(TOUCH_RAW_Y_MAX - TOUCH_RAW_Y_MIN)
    fy = 1.0 - (rx - TOUCH_RAW_X_MIN) / float(TOUCH_RAW_X_MAX - TOUCH_RAW_X_MIN) if rx is not None else 0.5
    fx = min(1.0, max(0.0, fx))
    fy = min(1.0, max(0.0, fy))
    return fx * (WIDTH - 1), fy * (HEIGHT - 1)


_forecast_display_until = 0.0
TOUCH_TAP_COOLDOWN = 0.3         # seconds between accepted taps - resistive
                                  # panels can bounce/jitter on contact

_last_touch_action_ts = 0.0

# ---------------------------------------------------------------------------
# Tap feedback - a brief warm glow where you tapped, so the screen confirms
# the touch actually registered instead of you waiting to hear whether the
# song changed. This matters most for play/pause and skip: the on-screen
# state doesn't reflect the new Spotify state until the next poll (up to
# SPOTIFY_POLL_SECONDS later), so without this a tap can feel like it did
# nothing for a couple of seconds.
#
# The touch thread only ever records WHERE and WHEN a tap landed (same
# pattern as the `sleeping` flag - it never touches the framebuffer itself);
# main_loop is the one place that actually draws, every frame, fading the
# glow out over TAP_PULSE_DURATION. Built generic (any x/y, any duration) on
# purpose so the same mechanism can back a knob-press flash or any future
# gesture later without new plumbing.
# ---------------------------------------------------------------------------
TAP_PULSE_DURATION = 0.35
TAP_PULSE_RADIUS = 34
TAP_PULSE_COLOR = (255, 196, 122)   # same warm tone as the bulb/edge-light glow elsewhere
_last_tap_x = None
_last_tap_y = None
_last_tap_ts = 0.0


def _register_tap(x, y):
    global _last_tap_x, _last_tap_y, _last_tap_ts
    _last_tap_x, _last_tap_y, _last_tap_ts = x, y, time.time()


def _find_touch_device():
    for path in list_devices():
        dev = InputDevice(path)
        name_lower = dev.name.lower()
        if any(hint in name_lower for hint in ("touch", "ads7846", "xpt2046", "tsc")):
            return dev
    return None


def _touch_reader_loop():
    global _last_touch_action_ts, _forecast_display_until
    while True:
        dev = _find_touch_device()
        if dev is None:
            print("No touchscreen device found - touch controls disabled.")
            return
        print(f"Touch controls listening on {dev.path} ({dev.name}).")
        x = None
        y = None
        touching = False
        try:
            for event in dev.read_loop():
                if event.type == ecodes.EV_ABS and event.code == ecodes.ABS_X:
                    x = event.value
                elif event.type == ecodes.EV_ABS and event.code == ecodes.ABS_Y:
                    y = event.value
                elif event.type == ecodes.EV_KEY and event.code == ecodes.BTN_TOUCH:
                    touching = (event.value == 1)
                    if not touching and y is not None:
                        now = time.time()
                        if now - _last_touch_action_ts >= TOUCH_TAP_COOLDOWN:
                            _last_touch_action_ts = now
                            tx, ty = _touch_to_screen(x, y)
                            if state.sleeping:
                                pass
                            elif health.showing(now):
                                # a tap while it's showing flips the page (the last one
                                # closes it) and does nothing else
                                health.tap()
                            elif state.on_face and health.in_touch_zone(tx, ty):
                                # the ON AIR corner opens it (clock face only - while a
                                # song is on screen the top of the screen still skips)
                                _register_tap(tx, ty)
                                health.open_screen()
                            elif x is not None and x < TOUCH_X_GAUGE_THRESHOLD:
                                _register_tap(tx, ty)
                                # Tapped the gauge area - show the 5-day
                                # forecast in its place for a few seconds
                                # rather than navigating anywhere; skip/
                                # play/pause zones are unaffected everywhere
                                # else on screen.
                                _forecast_display_until = now + FORECAST_DISPLAY_SECONDS
                            elif y > TOUCH_Y_LEFT_THRESHOLD:
                                # Panel is mounted upside-down (180 deg from
                                # the orientation it was calibrated in), so
                                # the raw sensor's physical left/right swaps
                                # from the viewer's perspective - this zone
                                # now reads as the visual right side.
                                _register_tap(tx, ty)
                                touch_next_track()
                            elif y < TOUCH_Y_RIGHT_THRESHOLD:
                                _register_tap(tx, ty)
                                touch_previous_track()
                            else:
                                _register_tap(tx, ty)
                                touch_play_pause()
        except Exception as e:
            print(f"Touch reader error, restarting in 2s: {e}")
            time.sleep(2)


threading.Thread(target=_touch_reader_loop, daemon=True).start()


def _sync_volume_from(playback):
    """Keep the knob's number matched to the radio's real volume, so a change
    made from a phone (or by whoever sent music here) doesn't make the next
    knob turn jump from a stale value. Uses the volume that already comes
    back with the regular playback poll - no extra API calls - and stays out
    of the way while the knob is in use so it never fights a turn."""
    pass  # (shared state now lives in its own module)
    vol = ((playback or {}).get('device') or {}).get('volume_percent')
    if vol is None or _volume_send_timer is not None:
        return
    if time.time() - state._volume_touch_ts < VOLUME_SYNC_QUIET_SECONDS:
        return
    state._current_volume = max(0, min(100, int(vol)))
