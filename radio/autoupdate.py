"""The radio updates itself from GitHub (like Nub's score bug).

Every few hours it reads a small feed in the Juge88/woodradio repo:

    https://raw.githubusercontent.com/Juge88/woodradio/main/version.json
    {"version": 78, "url": ".../woodradio-update-v78.tar.gz", "md5": "...",
     "size": 34717637, "notes": "What's new"}

If that's newer than this radio's VERSION file it downloads the update,
checks it (size, md5, that it really is a radio update) and installs it
overnight - between 3 and 5 AM, while nothing's playing - through the same
installer the app's Updates page uses. The app can also install it straight
away ("Install now", with the PIN).

Safety net: before restarting into a new version it leaves a marker
(~/woodradio-update-pending). The new version clears it once it has run for
a minute and a half. If it never does - the new version won't start - the
root guard tools/post_update.sh put in place (woodradio-update-guard.timer)
puts the previous version back after 10 minutes and notes the bad version,
so it isn't tried again. Your config.py and settings are never touched.
"""

import hashlib
import os
import threading
import time

import requests

from radio import settings

FEED = "https://raw.githubusercontent.com/Juge88/woodradio/main/version.json"
CHECK_EVERY = 6 * 3600           # seconds between looks at the feed
FIRST_CHECK = 300                # first look this long after start-up
WINDOW = (3, 5)                  # install between these hours (local), overnight
CONFIRM_AFTER = 90               # a new version counts as good after running this long

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)                       # ~/woodradio
HOME = os.path.dirname(BASE)
VERSION_FILE = os.path.join(BASE, "VERSION")
PENDING = os.path.join(HOME, "woodradio-update-pending")       # "this version still has to prove itself"
ROLLED_BACK = os.path.join(HOME, "woodradio-update-rolledback")  # written by the guard: the version it undid
DOWNLOAD = os.path.join(HOME, "woodradio-update-next.tar.gz")
HEARTBEAT = "/dev/shm/woodradio.heartbeat"

status = {"checked": 0.0, "latest": None, "notes": "", "ready": None, "error": "", "busy": False}
_lock = threading.Lock()
_wake = threading.Event()


def installed_version():
    try:
        return int(open(VERSION_FILE).read().strip())
    except (OSError, ValueError):
        return 0


def _bad_versions():
    try:
        return {int(x) for x in open(ROLLED_BACK).read().split()}
    except (OSError, ValueError):
        return set()


def _auto_on():
    return (settings.load("settings") or {}).get("auto_update", True) is not False


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check(download=True):
    """Look at the feed; fetch the update if there's a newer one. Safe to call any time."""
    with _lock:
        status.update(busy=True, error="")
        try:
            r = requests.get(FEED, timeout=20, headers={"Cache-Control": "no-cache"})
            if r.status_code == 404:                        # the repo isn't set up yet - nothing to fetch
                status.update(checked=time.time(), latest=None, ready=None, error="", waiting=True)
                return
            r.raise_for_status()
            status["waiting"] = False
            feed = r.json()
            latest = int(feed["version"])
            status.update(checked=time.time(), latest=latest, notes=str(feed.get("notes", ""))[:400])
            if latest <= installed_version() or latest in _bad_versions():
                status["ready"] = None
                return
            if status.get("ready") == latest and os.path.exists(DOWNLOAD):
                return
            if not download:
                return
            tmp = DOWNLOAD + ".part"
            with requests.get(feed["url"], stream=True, timeout=60) as d:
                d.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in d.iter_content(1 << 20):
                        f.write(chunk)
            if feed.get("size") and os.path.getsize(tmp) != int(feed["size"]):
                raise ValueError("the download came out the wrong size")
            if feed.get("md5") and _md5(tmp) != feed["md5"]:
                raise ValueError("the download didn't check out (md5)")
            from radio import webapp
            webapp._check_tarball(tmp)                      # really a radio update?
            os.replace(tmp, DOWNLOAD)
            status["ready"] = latest
            print(f"Update v{latest} downloaded; installs overnight (or Install now in the app).")
        except Exception as e:
            status["error"] = str(e)[:200]
            print(f"Update check: {e}")
        finally:
            status["busy"] = False


def install_now():
    """Install the downloaded update right away (the app's Install now)."""
    if not status.get("ready") or not os.path.exists(DOWNLOAD):
        raise ValueError("No update downloaded yet.")
    from radio import webapp
    if webapp._update.get("state") in ("checking", "backup", "installing", "restarting"):
        raise ValueError("An update is already installing.")
    version = status["ready"]
    import shutil
    shutil.copyfile(DOWNLOAD, webapp.UPLOAD)
    with open(PENDING, "w") as f:                          # the guard's cue, should this version not start
        f.write(f"{int(time.time())} {version}\n")
    print(f"Installing update v{version}.")
    threading.Thread(target=webapp._install_update, daemon=True, name="auto-update").start()
    return {"ok": True, "version": version}


def _quiet_now():
    """Overnight, and nothing's playing."""
    if not (WINDOW[0] <= time.localtime().tm_hour < WINDOW[1]):
        return False
    try:
        from radio import webapp
        return not webapp._now_playing().get("playing")
    except Exception:
        return False


def _confirm_running():
    """This version started fine: clear the marker so the guard leaves it be."""
    if not os.path.exists(PENDING):
        return
    time.sleep(CONFIRM_AFTER)
    try:
        fresh = time.time() - os.path.getmtime(HEARTBEAT) < 30
    except OSError:
        fresh = False
    if fresh:
        try:
            os.remove(PENDING)
            print(f"Update v{installed_version()} is running fine.")
        except OSError:
            pass


def _loop():
    _confirm_running()
    time.sleep(FIRST_CHECK)
    next_check = 0.0
    while True:
        now = time.time()
        if now >= next_check:
            check(download=True)
            next_check = now + CHECK_EVERY
        if _auto_on() and status.get("ready") and _quiet_now():
            try:
                install_now()
                return                                      # the radio restarts into the new version
            except Exception as e:
                status["error"] = str(e)[:200]
        _wake.wait(300)
        _wake.clear()


def start():
    threading.Thread(target=_loop, daemon=True, name="auto-update-check").start()


def check_soon():
    """The app's Check now: look at the feed in the background."""
    threading.Thread(target=check, daemon=True, name="update-check-now").start()


def info():
    return {"version": installed_version(), "latest": status.get("latest"), "ready": status.get("ready"),
            "notes": status.get("notes", ""), "checked": status.get("checked") or None,
            "error": status.get("error", ""), "busy": bool(status.get("busy")), "auto": _auto_on(),
            "waiting": bool(status.get("waiting")),
            "rolled_back": sorted(_bad_versions())}
