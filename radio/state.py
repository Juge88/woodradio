"""Live state shared between threads: asleep/awake, volume, and early-poll requests."""

import time
import threading

_net_wake = threading.Event()        # nudges the worker awake early
_spotify_poll_request_at = None      # when an early Spotify poll was asked for


def _request_spotify_poll(delay=0.0):
    """Ask the network worker for a fresh Spotify reading soon - used after
    a button press (so the screen catches up quickly instead of waiting out
    the normal poll interval) and when a track has just run out."""
    global _spotify_poll_request_at
    when = time.time() + delay
    if _spotify_poll_request_at is None or when < _spotify_poll_request_at:
        _spotify_poll_request_at = when
    _net_wake.set()


on_face = False   # main_loop sets this: True while the clock face (not a song) is on screen
sleeping = False  # main_loop reads this to blank the display when True
power_off_requested = False   # set by an extra-long knob hold; main_loop shuts the Pi down safely
powering_off = False          # main_loop sets this once it's committed - the SIGTERM handler then leaves the screen alone
# Stamped on the thread that flips `sleeping` on, BEFORE flipping it, so the
# network worker can never see a new sleep paired with the previous sleep's
# bookkeeping (see its auto-wake check).
_sleep_generation = 0     # bumped every time the radio goes to sleep
_sleep_entered_ts = 0.0   # when the current sleep began
_auto_woke_ts = 0.0       # when incoming music last woke the radio by itself

_current_volume = 50     # the radio's volume percent - set by the knob, and kept matched to
_volume_last_change_ts = 0.0  # main_loop uses this to fade the VU gauge from active back to idle brightness
_volume_touch_ts = 0.0        # last time the radio itself set the volume (knob or startup level)


# A short note shown on screen for a few seconds (e.g. the playlist that the
# knob just switched to): (text, show-until timestamp). main_loop draws it.
toast = ("", 0.0)


def show_toast(text, seconds=3.5):
    global toast
    toast = (text, time.time() + seconds)
