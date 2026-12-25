"""The radio's health screen: tap the ON AIR corner to see how the Pi and the
Spotify link are doing, in plain words.

Everything here is read-only. The system readings come from /proc, /sys and a
few harmless status commands, taken on a background thread only while the
screen is open (so it costs nothing the rest of the time). The Spotify side
reads the record that radio/spotify.py keeps of every real call, plus one
live test per opening (a single devices lookup, never while a rate-limit hold
is on). The drawing loop only ever paints what was last collected."""

import datetime
import glob
import os
import re
import shutil
import subprocess
import threading
import time

from PIL import Image, ImageDraw, ImageFont

from radio.display import HEIGHT, SAFE_RIGHT, SAFE_TOP, WIDTH
from radio.gfx import CREAM, CREAM_DIM, FONT, draw_crisp_text
import radio.spotify as spotify
import radio.state as state
import radio.weather as weather

HEALTH_DISPLAY_SECONDS = 40      # auto-closes after this (each page flip starts it over)
PAGES = ("SPOTIFY", "THE PI", "AUDIO")    # tap flips to the next page; the last tap closes
SAMPLE_FAST_SECONDS = 2.0        # /proc readings
SAMPLE_SLOW_SECONDS = 6.0        # the few status commands
CHECK_MIN_GAP_SECONDS = 15.0     # between live Spotify tests
TOUCH_ZONE_LEFT = WIDTH - 180    # the ON AIR corner: top strip, right side
TOUCH_ZONE_BOTTOM = 58

TEMP_AMBER_C = 60.0
TEMP_RED_C = 75.0

_PROC_START = time.time()

_until = 0.0                     # screen is showing while now < _until
_page = 0
_version = 0                     # bumped whenever new readings arrive (wakes the idle loop)
_sys = {}                        # latest system readings
_check = {"state": "idle", "done_ts": 0.0, "ms": None, "radio": None,
          "playing": None, "err": "", "kind": None, "hold": 0.0}
_check_lock = threading.Lock()
_wake = threading.Event()
_started = False
_start_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Open / close
# ---------------------------------------------------------------------------
def showing(now=None):
    return (time.time() if now is None else now) < _until


def in_touch_zone(x, y):
    return x is not None and y is not None and x >= TOUCH_ZONE_LEFT and y <= TOUCH_ZONE_BOTTOM


def signature():
    """Changes whenever the screen opens, closes or gets fresh readings."""
    return (_until, _version, _page)


def open_screen():
    global _until, _page
    _page = 0
    _until = time.time() + HEALTH_DISPLAY_SECONDS
    _ensure_sampler()
    _wake.set()
    start_spotify_check()


def close_screen():
    global _until, _version
    _until = 0.0
    _version += 1


def tap():
    """A tap while it's showing: next page, or close after the last one."""
    global _until, _page, _version
    if _page < len(PAGES) - 1:
        _page += 1
        _until = time.time() + HEALTH_DISPLAY_SECONDS
        _version += 1
    else:
        close_screen()


# ---------------------------------------------------------------------------
# System readings
# ---------------------------------------------------------------------------
def _run(args, timeout=2.0, any_exit=False):
    """Output of a status command, or "" if it can't run. `systemctl is-active`
    prints "inactive"/"failed" and exits non-zero, so it asks for any_exit."""
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return out.stdout.strip() if (out.returncode == 0 or any_exit) else ""
    except Exception:
        return ""


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except Exception:
        return ""


def _sample_fast():
    d = {}
    raw = _read("/sys/class/thermal/thermal_zone0/temp").strip()
    if raw:
        try:
            d["temp_c"] = int(raw) / 1000.0
        except ValueError:
            pass
    try:
        d["load"] = os.getloadavg()[0]
        d["cores"] = os.cpu_count() or 4
    except Exception:
        pass
    mem = {}
    for line in _read("/proc/meminfo").splitlines():
        parts = line.replace(":", "").split()
        if len(parts) >= 2 and parts[0] in ("MemTotal", "MemAvailable"):
            mem[parts[0]] = int(parts[1])
    if "MemTotal" in mem and "MemAvailable" in mem and mem["MemTotal"]:
        d["mem_used_pct"] = 100.0 * (1 - mem["MemAvailable"] / mem["MemTotal"])
        d["mem_free_mb"] = mem["MemAvailable"] / 1024.0
    try:
        u = shutil.disk_usage("/")
        d["disk_used_pct"] = 100.0 * u.used / u.total
        d["disk_free_gb"] = u.free / 1e9
    except Exception:
        pass
    up = _read("/proc/uptime").split()
    if up:
        try:
            d["uptime_s"] = float(up[0])
        except ValueError:
            pass
    d["service_s"] = time.time() - _PROC_START
    # wifi signal: /proc/net/wireless, first interface line
    for line in _read("/proc/net/wireless").splitlines()[2:]:
        parts = line.replace(":", " ").split()
        if len(parts) >= 4:
            try:
                d["wifi_dbm"] = float(parts[3].rstrip("."))
            except ValueError:
                pass
            break
    return d


def _sample_slow():
    d = {}
    vc = shutil.which("vcgencmd") or "/usr/bin/vcgencmd"
    out = _run([vc, "get_throttled"])
    if "=" in out:
        try:
            d["throttled"] = int(out.split("=", 1)[1], 16)
        except ValueError:
            pass
    ssid = _run(["iwgetid", "-r"])
    if not ssid:
        for line in _run(["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"]).splitlines():
            if line.startswith("yes:"):
                ssid = line[4:]
                break
    d["ssid"] = ssid
    ips = _run(["hostname", "-I"]).split()
    d["ip"] = ips[0] if ips else ""
    d["raspotify"] = _run(["systemctl", "is-active", "raspotify"], any_exit=True) or "unknown"
    ntp = _run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
    d["clock_synced"] = {"yes": True, "no": False}.get(ntp)
    d["popfix"] = _run(["systemctl", "is-active", "silence-keepalive.service"], any_exit=True) or "unknown"
    restarts = _run(["systemctl", "show", "woodradio.service", "-p", "NRestarts", "--value"])
    d["restarts"] = int(restarts) if restarts.isdigit() else None
    d.update(_sample_audio())
    return d


_last_underrun_check = 0.0


def _sample_audio():
    """Is sound actually coming out? Read-only looks at ALSA."""
    global _last_underrun_check
    d = {}
    cards = []
    for line in _read("/proc/asound/cards").splitlines():
        m = re.match(r"\s*(\d+)\s+\[(.+?)\s*\]:\s*(.*)", line)
        if m:
            cards.append((int(m.group(1)), m.group(2).strip(), m.group(3).strip()))
    d["cards"] = [c[1] for c in cards]
    running = False
    seen_pcm = False
    for path in glob.glob("/proc/asound/card*/pcm*p/sub*/status"):
        seen_pcm = True
        if "RUNNING" in _read(path):
            running = True
    d["pcm_seen"] = seen_pcm
    d["pcm_running"] = running
    # mixer: first card that has a simple control
    mix = None
    for idx in [c[0] for c in cards] or [0]:
        ctls = re.findall(r"'([^']+)'", _run(["amixer", "-c", str(idx), "scontrols"]))
        if not ctls:
            continue
        name = next((c for c in ctls if c in ("Master", "PCM", "Digital", "Headphone", "Speaker")), ctls[0])
        out = _run(["amixer", "-c", str(idx), "sget", name])
        pct = re.search(r"\[(\d+)%\]", out)
        on = re.search(r"\[(on|off)\]", out)
        mix = {"name": name,
               "pct": int(pct.group(1)) if pct else None,
               "muted": (on.group(1) == "off") if on else False}
        break
    d["mixer"] = mix
    now = time.time()
    if now - _last_underrun_check >= 30.0:
        _last_underrun_check = now
        log = _run(["journalctl", "-u", "raspotify", "--since", "1 hour ago", "--no-pager", "-q"], timeout=4.0)
        d["underruns"] = log.count("underrun occurred") if log else None
    return d


def _sampler_loop():
    global _version
    while True:
        _wake.wait()
        last_slow = 0.0
        while showing():
            try:
                data = _sample_fast()
                now = time.time()
                if now - last_slow >= SAMPLE_SLOW_SECONDS or last_slow == 0.0:
                    data.update(_sample_slow())
                    last_slow = now
                merged = dict(_sys)
                merged.update(data)
                _sys.clear()
                _sys.update(merged)
                _version += 1
            except Exception as e:
                print(f"Health reading error (continuing): {e}")
            end = time.time() + SAMPLE_FAST_SECONDS
            while time.time() < end and showing():
                time.sleep(0.2)
        _wake.clear()


def _ensure_sampler():
    global _started
    with _start_lock:
        if not _started:
            _started = True
            threading.Thread(target=_sampler_loop, daemon=True).start()


# ---------------------------------------------------------------------------
# Live Spotify test - one devices lookup per opening
# ---------------------------------------------------------------------------
def start_spotify_check():
    with _check_lock:
        if _check["state"] == "running":
            return
        if time.time() - _check["done_ts"] < CHECK_MIN_GAP_SECONDS and _check["state"] != "idle":
            return
        _check["state"] = "running"
    threading.Thread(target=_run_spotify_check, daemon=True).start()


def _run_spotify_check():
    global _version
    result = {"state": "ok", "ms": None, "radio": None, "playing": None, "err": "",
              "kind": None, "hold": 0.0}
    try:
        hold = spotify._spotify_hold_remaining()
        if hold > 0:
            result.update(state="hold", hold=hold)
        else:
            t0 = time.time()
            devices = spotify.sp.devices().get("devices", []) or []
            result["ms"] = int((time.time() - t0) * 1000)
            hint = spotify.SPOTIFY_RADIO_DEVICE_HINT.lower()
            mine = [dv for dv in devices if hint in (dv.get("name") or "").lower()]
            result["radio"] = bool(mine)
            if mine:
                spotify.note_receiver_seen()
            else:
                # the person is looking at it right now - don't wait to confirm
                spotify.note_receiver_missing()
                spotify._restart_receiver_async("radio not in Spotify's list (health check)", force=True)
            result["playing"] = bool(mine and mine[0].get("is_active"))
    except Exception as exc:
        if isinstance(exc, spotify.SpotifyHeldOff):
            result.update(state="hold", hold=spotify._spotify_hold_remaining())
        else:
            result.update(state="fail", kind=spotify._classify_spotify_error(exc),
                          err=spotify._short_error_text(exc))
    result["done_ts"] = time.time()
    with _check_lock:
        _check.update(result)
    _version += 1


# ---------------------------------------------------------------------------
# Turning readings into plain status (level: 0 good, 1 watch, 2 bad, None n/a)
# ---------------------------------------------------------------------------
GOOD, WATCH, BAD = 0, 1, 2


def _dur(seconds):
    s = int(max(0, seconds))
    if s < 90:
        return f"{s}s"
    if s < 5400:
        return f"{s // 60}m"
    if s < 172800:
        return f"{s // 3600}h {(s % 3600) // 60}m" if s < 36000 else f"{s // 3600}h"
    return f"{s // 86400}d {(s % 86400) // 3600}h"


def _power_status(d):
    t = d.get("throttled")
    if t is None:
        return "unknown", None
    if t & 0x1:
        return "UNDER-VOLTAGE NOW", BAD
    if t & 0x4 or t & 0x2 or t & 0x8:
        return "THROTTLED NOW", BAD
    if t & 0x10000:
        return "dipped earlier", WATCH
    if t & 0x70000:
        return "was throttled", WATCH
    return "OK", GOOD


def system_rows(d):
    """[(label, value, level)] for the Pi."""
    rows = []
    c = d.get("temp_c")
    if c is None:
        rows.append(("TEMP", "unknown", None))
    else:
        lvl = BAD if c >= TEMP_RED_C else WATCH if c >= TEMP_AMBER_C else GOOD
        rows.append(("TEMP", f"{c:.0f}C / {c * 9 / 5 + 32:.0f}F", lvl))
    p_text, p_lvl = _power_status(d)
    rows.append(("POWER", p_text, p_lvl))
    if "load" in d:
        per = d["load"] / max(1, d.get("cores", 4))
        rows.append(("CPU", f"load {d['load']:.2f}", BAD if per > 1.5 else WATCH if per > 0.9 else GOOD))
    else:
        rows.append(("CPU", "unknown", None))
    if "mem_used_pct" in d:
        u = d["mem_used_pct"]
        rows.append(("MEMORY", f"{u:.0f}% used, {d['mem_free_mb']:.0f}MB free",
                     BAD if u > 92 else WATCH if u > 80 else GOOD))
    else:
        rows.append(("MEMORY", "unknown", None))
    if "disk_used_pct" in d:
        u = d["disk_used_pct"]
        rows.append(("SD CARD", f"{u:.0f}% full, {d['disk_free_gb']:.1f}GB free",
                     BAD if u > 92 else WATCH if u > 80 else GOOD))
    else:
        rows.append(("SD CARD", "unknown", None))
    rows.append(("UPTIME", _dur(d["uptime_s"]) if "uptime_s" in d else "unknown", None))
    svc = _dur(d["service_s"]) if "service_s" in d else "unknown"
    rs = d.get("restarts")
    if rs is not None:
        svc += f", {rs} restart{'s' if rs != 1 else ''}"
    rows.append(("RADIO APP", svc, WATCH if (rs or 0) >= 3 else None))
    dbm = d.get("wifi_dbm")
    ssid = d.get("ssid") or ""
    if dbm is None:
        rows.append(("WIFI", ssid or "unknown", None))
    else:
        lvl = GOOD if dbm >= -67 else WATCH if dbm >= -75 else BAD
        rows.append(("WIFI", f"{ssid} {dbm:.0f}dBm".strip(), lvl))
    rows.append(("IP", d.get("ip") or "none", BAD if d.get("ip") == "" else None))
    try:
        import radio.network as network
        online = network._net_connected
    except Exception:
        online = True
    rows.append(("INTERNET", "online" if online else "OFFLINE", GOOD if online else BAD))
    cs = d.get("clock_synced")
    rows.append(("CLOCK", "synced" if cs else "NOT SYNCED" if cs is False else "unknown",
                 GOOD if cs else BAD if cs is False else None))
    return rows


def audio_rows(now=None):
    d = _sys
    rows = []
    cards = d.get("cards")
    if cards is None:
        rows.append(("SOUND CARD", "unknown", None))
    elif cards:
        rows.append(("SOUND CARD", ", ".join(cards)[:40], GOOD))
    else:
        rows.append(("SOUND CARD", "NONE FOUND", BAD))
    # what Spotify says vs what the sound hardware is doing
    try:
        import radio.network as network
        pb = network._playback_snapshot[0]
        import radio.spotify as _sp
        says_playing = bool(pb and pb.get("is_playing") and _sp._playback_on_radio(pb))
    except Exception:
        says_playing = False
    flowing = d.get("pcm_running")
    if not d.get("pcm_seen") and cards is not None:
        rows.append(("OUTPUT", "no audio output found", BAD if cards else None))
    elif says_playing and not flowing:
        rows.append(("OUTPUT", "SILENT (Spotify says playing)", BAD))
    elif flowing and (says_playing or d.get("popfix") != "active"):
        rows.append(("OUTPUT", "sound is flowing", GOOD))
    else:
        rows.append(("OUTPUT", "idle (nothing playing)", GOOD))
    # the silent stream that keeps the amp awake between songs (it was quietly
    # off from 2026-10-12 to v80 - this row is so that can't happen again)
    pf = d.get("popfix")
    if pf not in (None, "", "unknown"):
        rows.append(("POP FIX", "on" if pf in ("active", "activating") else "OFF (you may hear pops)",
                     GOOD if pf in ("active", "activating") else WATCH))
    mx = d.get("mixer")
    if mx is None:
        rows.append(("MIXER", "no mixer control", None))
    elif mx["muted"]:
        rows.append(("MIXER", f"{mx['name']} MUTED", BAD))
    else:
        pct = f"{mx['pct']}%" if mx["pct"] is not None else "on"
        rows.append(("MIXER", f"{mx['name']} {pct}", GOOD if (mx["pct"] is None or mx["pct"] > 0) else WATCH))
    rows.append(("RADIO VOLUME", f"{int(state._current_volume)}%", None))
    n = d.get("underruns")
    if n is None:
        rows.append(("CRACKLES", "log not readable", None))
    else:
        rows.append(("CRACKLES", f"{n} in the last hour", GOOD if n == 0 else WATCH if n < 20 else BAD))
    return rows


def spotify_rows(now=None):
    """([(label, value, level)], advice) for the Spotify link, plus weather."""
    now = time.time() if now is None else now
    h = spotify.spotify_health_snapshot()
    rows = []
    recent_fail = h["err_ts"] > h["ok_ts"]
    kind = h["err_kind"]
    hold = h["hold_remaining"]

    if hold > 0:
        rows.append(("LINK", f"RATE LIMITED, {_dur(hold)} left", BAD))
    elif recent_fail and now - h["err_ts"] < 600:
        name = {"auth": "SIGN-IN FAILED", "network": "CAN'T REACH SPOTIFY",
                "server": "SPOTIFY SERVER ERROR", "rate": "RATE LIMITED"}.get(kind, "ERROR")
        rows.append(("LINK", name, BAD))
    elif h["ok_ts"]:
        ago = now - h["ok_ts"]
        rows.append(("LINK", f"working, {_dur(ago)} ago", GOOD if ago < 120 else WATCH))
    else:
        rows.append(("LINK", "no contact yet", WATCH))

    rows.append(("HOLD", f"resumes in {_dur(hold)}" if hold > 0 else "none", BAD if hold > 0 else GOOD))

    # Spotify ends a sign-in six months after it was made (radio/spotify.py)
    si = spotify.sign_in_state(now)
    until = datetime.datetime.fromtimestamp(si["until"])
    day = f"{until:%b} {until.day}" if si["exact"] else f"about {until:%b} {until.day}"
    if si["state"] == "out" or (kind == "auth" and recent_fail):
        rows.append(("LOGIN", "NEEDS SIGNING IN", BAD))
    elif si["state"] == "soon":
        rows.append(("LOGIN", f"runs out {day}" if si["days"] > 0 else "runs out any day", WATCH))
    else:
        rows.append(("LOGIN", f"good to {day}", GOOD))

    with _check_lock:
        ck = dict(_check)
    if ck["state"] == "running":
        rows.append(("LIVE TEST", "checking...", None))
        rows.append(("RADIO", "checking...", None))
    elif ck["state"] == "ok":
        rows.append(("LIVE TEST", f"passed, {ck['ms']}ms", GOOD if (ck["ms"] or 0) < 1500 else WATCH))
        if ck["radio"]:
            rows.append(("RADIO", "visible, playing here" if ck["playing"] else "visible, idle", GOOD))
        else:
            rows.append(("RADIO", "NOT IN SPOTIFY LIST", BAD))
    elif ck["state"] == "hold":
        rows.append(("LIVE TEST", "skipped (on hold)", WATCH))
        rows.append(("RADIO", "unknown", None))
    elif ck["state"] == "fail":
        names = {"auth": "FAILED: sign-in", "network": "FAILED: no network",
                 "server": "FAILED: Spotify down", "rate": "FAILED: rate limit"}
        rows.append(("LIVE TEST", names.get(ck["kind"], "FAILED"), BAD))
        rows.append(("RADIO", "unknown", None))
    else:
        rows.append(("LIVE TEST", "not run yet", None))
        rows.append(("RADIO", "unknown", None))

    rp = _sys.get("raspotify")
    if rp and rp != "unknown":
        rows.append(("RASPOTIFY", "running" if rp == "active" else f"NOT RUNNING ({rp})",
                     GOOD if rp == "active" else BAD))
    else:
        rows.append(("RASPOTIFY", "unknown", None))

    hz = spotify.heal
    if hz["count"]:
        when = _dur(now - hz["ts"])
        if hz["ok"]:
            rows.append(("AUTO-FIX", f"restarted it {when} ago", WATCH if now - hz["ts"] < 900 else None))
        else:
            rows.append(("AUTO-FIX", hz["text"] or "restart failed", BAD))
    else:
        rows.append(("AUTO-FIX", "ready (none needed)", GOOD))

    n = sum(1 for t in h["err_times"] if now - t < 3600)
    rows.append(("ERRORS", f"{n} in the last hour", GOOD if n == 0 else WATCH if n < 10 else BAD))
    if h["err_ts"]:
        rows.append(("LAST ERROR", f"{_dur(now - h['err_ts'])} ago", None))
        rows.append(("", h["err_text"] or "(no detail)", None))
    else:
        rows.append(("LAST ERROR", "none since start", GOOD))

    # weather sits under Spotify - it's the other thing that talks to the internet
    wk = weather._last_weather_ok_ts
    if wk and now - wk < 900:
        rows.append(("WEATHER", f"ok, {_dur(now - wk)} ago", GOOD))
    elif weather._last_weather_error:
        rows.append(("WEATHER", f"FAILED: {weather._last_weather_error}", BAD))
    else:
        rows.append(("WEATHER", "waiting", WATCH))
    return rows


def advice(sys_rows, sp_rows, now=None):
    """One plain-words line: the most important thing to do, or all good."""
    d = _sys
    lookup = {label: (value, lvl) for label, value, lvl in sp_rows if label}
    link = lookup.get("LINK", ("", None))[0]
    if "SIGN-IN" in link or "NEEDS SIGNING" in lookup.get("LOGIN", ("",))[0]:
        return "Sign in to Spotify again: app, More, Spotify sign-in.", BAD
    if "RATE" in link:
        return "Spotify is rate-limiting - leave it, it recovers by itself.", WATCH
    if d.get("raspotify") not in (None, "", "active", "unknown"):
        return "Spotify receiver is stopped - restart raspotify on the Pi.", BAD
    if lookup.get("RADIO", ("",))[0].startswith("NOT IN"):
        fix = lookup.get("AUTO-FIX", ("", None))
        if spotify.heal["count"] and spotify.heal["ok"] is False:
            return "Radio dropped out of Spotify and can't restart raspotify yet.", BAD
        return "Radio dropped out of Spotify - restarting raspotify for you.", BAD
    if "CAN'T REACH" in link or "SERVER" in link:
        return "Can't reach Spotify - check wifi, then give it a minute.", WATCH
    au = {label: (value, lvl) for label, value, lvl in audio_rows(now)}
    if "MUTED" in au["MIXER"][0]:
        return "Sound is muted in the mixer.", BAD
    if au["OUTPUT"][0].startswith("SILENT"):
        return "Spotify says it's playing but no sound is coming out.", BAD
    if au["SOUND CARD"][0] == "NONE FOUND":
        return "No sound card found - check the audio board connection.", BAD
    power = _power_status(d)
    if power[1] == BAD:
        return "Power supply is too weak - try a better 5V adapter or cable.", BAD
    c = d.get("temp_c")
    if c is not None and c >= TEMP_RED_C:
        return "Running hot - check the airflow behind the radio.", BAD
    if d.get("clock_synced") is False:
        return "Clock isn't syncing - Spotify logins can fail without it.", WATCH
    if not lookup:
        return "Reading...", None
    bad = [r for r in list(sys_rows) + list(sp_rows) + audio_rows(now) if r[2] == BAD]
    if bad:
        return f"Needs a look: {bad[0][0].title()}.", BAD
    if lookup.get("LOGIN", ("",))[0].startswith("runs out"):
        return "Spotify sign-in runs out soon - renew it in the app.", WATCH
    watch = [r for r in list(sys_rows) + list(sp_rows) + audio_rows(now) if r[2] == WATCH]
    if watch:
        return f"Mostly fine - keep an eye on {watch[0][0].title()}.", WATCH
    return "All good.", GOOD


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------
_COL_GOOD = (104, 196, 118)
_COL_WATCH = (236, 176, 64)
_COL_BAD = (226, 76, 60)
_COL_GREY = (128, 118, 104)
_LEVEL_COL = {GOOD: _COL_GOOD, WATCH: _COL_WATCH, BAD: _COL_BAD, None: _COL_GREY}
_PANEL = (14, 12, 10, 236)
_EDGE = (150, 122, 80, 255)

_fonts = {}
_overlay_cache = {"key": None, "img": None}


def _font(size):
    f = _fonts.get(size)
    if f is None:
        try:
            f = ImageFont.truetype(FONT, size)
        except Exception:
            f = ImageFont.load_default()
        _fonts[size] = f
    return f


def _fit(text, font, max_w):
    if font.getlength(text) <= max_w:
        return text
    while text and font.getlength(text + "...") > max_w:
        text = text[:-1]
    return text.rstrip() + "..."


def _dot(img, cx, cy, r, color):
    k = 4
    size = int(r * 2 + 2)
    tile = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    ImageDraw.Draw(tile).ellipse([k, k, (size - 1) * k, (size - 1) * k], fill=tuple(color) + (255,))
    tile = tile.resize((size, size), Image.LANCZOS)
    img.paste(tile, (int(round(cx - size / 2)), int(round(cy - size / 2))), tile)


def _panel(img, x0, y0, x1, y1, radius, fill, edge):
    """Rounded panel with a thin edge, anti-aliased (drawn 4x, shrunk)."""
    k = 4
    w, h = x1 - x0, y1 - y0
    for inset, color in ((0, edge), (1.5, fill)):
        mask = Image.new("L", (w * k, h * k), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [inset * k, inset * k, w * k - 1 - inset * k, h * k - 1 - inset * k],
            radius=int((radius - inset) * k), fill=255)
        mask = mask.resize((w, h), Image.LANCZOS)
        img.paste(Image.new("RGBA", (w, h), color), (x0, y0), mask)


def _worst(*levels):
    real = [l for l in levels if l is not None]
    return max(real) if real else None


def spotify_page(sp_rows):
    keep = ("LINK", "LOGIN", "LIVE TEST", "RADIO", "RASPOTIFY", "AUTO-FIX", "ERRORS", "LAST ERROR", "")
    return [r for r in sp_rows if r[0] in keep]


def pi_page(sys_rows, sp_rows):
    by = {label: (value, lvl) for label, value, lvl in sys_rows}
    rows = []
    rows.append(("TEMP",) + by["TEMP"])
    rows.append(("POWER",) + by["POWER"])
    cpu, mem = by["CPU"], by["MEMORY"]
    mem_short = mem[0].split(",")[0]
    rows.append(("CPU / MEMORY", f"{cpu[0]}, {mem_short}", _worst(cpu[1], mem[1])))
    rows.append(("SD CARD",) + by["SD CARD"])
    rows.append(("WIFI",) + by["WIFI"])
    net, clk = by["INTERNET"], by["CLOCK"]
    rows.append(("INTERNET", f"{net[0]}, clock {clk[0]}", _worst(net[1], clk[1])))
    up, app = by["UPTIME"], by["RADIO APP"]
    rows.append(("UPTIME", f"{up[0]}, radio app {app[0]}", app[1]))
    rows.append(("IP",) + by["IP"])
    for label, value, lvl in sp_rows:
        if label == "WEATHER":
            rows.append((label, value, lvl))
    return rows


def build_overlay(now=None, page=None):
    """The whole health screen as one RGBA layer the size of the display."""
    now = time.time() if now is None else now
    page = _page if page is None else page
    sys_rows = system_rows(_sys)
    sp_rows = spotify_rows(now)
    note, note_lvl = advice(sys_rows, sp_rows, now)
    rows = (spotify_page(sp_rows) if page == 0
            else pi_page(sys_rows, sp_rows) if page == 1 else audio_rows(now))

    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    _panel(img, 4, 4, WIDTH - 4, HEIGHT - 4, 11, _PANEL, _EDGE)
    d = ImageDraw.Draw(img)
    f = _font(19)
    f_small = _font(13)
    bright, dim = CREAM, CREAM_DIM

    T, R = SAFE_TOP - 2, SAFE_RIGHT          # keep clear of the walnut window's top and right edges
    draw_crisp_text(img, (18, 10 + T), PAGES[page], _font(21), bright)
    hint = f"{page + 1}/{len(PAGES)}   tap for " + ("next" if page < len(PAGES) - 1 else "close")
    draw_crisp_text(img, (WIDTH - 18 - R - f_small.getlength(hint), 15 + T), hint, f_small, _COL_GREY)
    d.line([(14, 38 + T), (WIDTH - 14 - R, 38 + T)], fill=(90, 74, 50, 255), width=1)

    y = 46 + T
    label_w = 128
    room = WIDTH - 18 - R - (18 + label_w)
    for label, value, lvl in rows[:9]:
        if label:
            _dot(img, 22, y + 11, 4, _LEVEL_COL[lvl])
            draw_crisp_text(img, (34, y), label, f, dim)
            col = bright if lvl in (None, GOOD) else _LEVEL_COL[lvl]
            draw_crisp_text(img, (18 + label_w + 14, y), _fit(value, f, room - 14), f, col)
        else:
            draw_crisp_text(img, (34, y), _fit(value, f_small, WIDTH - 60 - R), f_small, dim)
            y -= 4
        y += 24

    ly = 270 + T // 2
    d.line([(14, ly), (WIDTH - 14 - R, ly)], fill=(90, 74, 50, 255), width=1)
    _dot(img, 24, ly + 25, 5, _LEVEL_COL[note_lvl])
    draw_crisp_text(img, (38, ly + 15), _fit(note, _font(16), WIDTH - 56 - R), _font(16),
                    _LEVEL_COL[note_lvl] if note_lvl else bright)
    return img


def draw_overlay(frame, now=None):
    """Paint the health screen over `frame` (a PIL image the size of the display).
    Rebuilt at most about once a second; the same layer is reused between."""
    now = time.time() if now is None else now
    key = (_version, int(now), _page)
    if _overlay_cache["key"] != key:
        _overlay_cache["img"] = build_overlay(now)
        _overlay_cache["key"] = key
    layer = _overlay_cache["img"]
    frame.paste(layer, (0, 0), layer)
    return frame
