"""Quiet logging helpers: repeat errors are printed once, not every few seconds."""

import requests
import time

_log_last_ts = {}


def _log_throttled(key, message, every=300.0):
    """Print a repeating network error once, then at most every `every`
    seconds while it keeps happening, instead of writing the same line to
    the journal (and the SD card) over and over through an outage."""
    now = time.time()
    last = _log_last_ts.get(key)
    if last is None or now - last >= every:
        _log_last_ts[key] = now
        print(message)


def _log_recovered(key, message):
    if _log_last_ts.pop(key, None) is not None:
        print(message)


def _net_error_text(e):
    """Short description of a failed web request. requests puts the full URL
    - API key included - into its error messages, and those land in the
    journal, which sometimes gets pasted around when debugging. Keep the URL
    out of it."""
    if isinstance(e, requests.exceptions.Timeout):
        return "timed out"
    if isinstance(e, requests.exceptions.ConnectionError):
        return "no connection"
    if isinstance(e, requests.exceptions.RequestException):
        return type(e).__name__
    return f"{type(e).__name__}: {e}"
