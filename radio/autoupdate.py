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

It always goes to the newest one there is. Having one downloaded and waiting doesn't stop it looking again:
the app's Updates page looks every time it's opened, and right before installing - overnight or from the app -
it looks once more and fetches anything newer first. Each update is the whole program, so the ones in
between are never needed.

Safety net: before restarting into a new version it leaves a marker
(~/woodradio-update-pending). The new version clears it once it has run for
a minute and a half. If it never does - the new version won't start - the
root guard tools/post_update.sh put in place (woodradio-update-guard.timer)
puts the previous version back after 10 minutes and notes the bad version,
so it isn't tried again. Your config.py and settings are never touched.
"""

import hashlib
import os
import shutil
import threading
import time

import requests

from radio import settings

FEED = "https://raw.githubusercontent.com/Juge88/woodradio/main/version.json"
# The same file asked for the other way. The address above can be up to five minutes behind what's just been
# published; this one's a minute at most, but only answers so many times an hour. So: this first, then that.
FRESH = "https://api.github.com/repos/Juge88/woodradio/contents/version.json?ref=main"
CHECK_EVERY = 6 * 3600           # seconds between looks at the feed
FIRST_CHECK = 300                # first look this long after start-up
TRY_AGAIN = 3600                 # after an install that didn't take, wait this long before another go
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

status = {"checked": 0.0, "latest": None, "notes": "", "ready": None, "error": "", "busy": False,
          "getting": None}               # (version, how much of it so far, 0 to 1) while one's downloading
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


def _feed():
    """What the newest version is, as GitHub has it right now. None if the repo isn't set up yet."""
    wrong, missing = None, 0
    for url, headers in ((FRESH, {"Accept": "application/vnd.github.raw+json"}), (FEED, {"Cache-Control": "no-cache"})):
        try:
            r = requests.get(url, timeout=20, headers=headers)
            if r.status_code == 404:
                missing += 1
                continue
            r.raise_for_status()
            feed = r.json()
            return dict(feed, version=int(feed["version"]), url=str(feed["url"]))
        except Exception as e:
            wrong = e
    if missing == 2:
        return None
    raise wrong or ValueError("GitHub didn't answer")


def check(download=True):
    """Look at the feed; fetch the update if there's a newer one - also when there's already one downloaded and
    waiting. Safe to call any time."""
    with _lock:
        status.update(busy=True, error="", getting=None)
        try:
            feed = _feed()
            if feed is None:                                # the repo isn't set up yet - nothing to fetch
                status.update(checked=time.time(), latest=None, ready=None, error="", waiting=True)
                return
            status["waiting"] = False
            latest = feed["version"]
            status.update(checked=time.time(), latest=latest)
            if latest <= installed_version() or latest in _bad_versions():
                status.update(ready=None, notes=str(feed.get("notes", ""))[:400])
                return
            if status.get("ready") == latest and os.path.exists(DOWNLOAD):
                return
            if not download:
                return
            tmp = DOWNLOAD + ".part"
            size, got = int(feed.get("size") or 0), 0
            status["getting"] = (latest, 0.0)
            with requests.get(feed["url"], stream=True, timeout=60) as d:
                d.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in d.iter_content(1 << 20):
                        f.write(chunk)
                        got += len(chunk)
                        if size:
                            status["getting"] = (latest, min(1.0, got / size))
            if size and os.path.getsize(tmp) != size:
                raise ValueError("the download came out the wrong size")
            if feed.get("md5") and _md5(tmp) != feed["md5"]:
                raise ValueError("the download didn't check out (md5)")
            from radio import webapp
            webapp._check_tarball(tmp)                      # really a radio update?
            os.replace(tmp, DOWNLOAD)
            status.update(ready=latest, notes=str(feed.get("notes", ""))[:400])
            print(f"Update v{latest} downloaded; installs overnight (or Install now in the app).")
        except Exception as e:                              # (one that was already waiting still is)
            status["error"] = str(e)[:200]
            print(f"Update check: {e}")
        finally:
            status.update(busy=False, getting=None)


def _installing():
    """Is one going in already? (Not if it's been stuck a while.)"""
    from radio import webapp
    u = webapp._update
    return u.get("state") in ("checking", "backup", "installing", "restarting") and time.time() - u.get("ts", 0) < 900


def _install_newest():
    """Look for anything newer than what's waiting, then install the newest. Returns once it's in and the radio's been
    told to restart, or raises."""
    from radio import webapp
    waiting = status.get("ready")
    webapp._update.update(state="checking", msg="Checking GitHub for the newest version...", ts=time.time())
    try:
        done = threading.Event()

        def tell():                                         # (the app shows this while it waits)
            while not done.wait(1.0):
                now = status.get("getting")
                if now:
                    webapp._update.update(msg=f"Getting version {now[0]}... {int(now[1] * 100)}%", ts=time.time())
        threading.Thread(target=tell, daemon=True, name="update-progress").start()
        try:
            check()
        finally:
            done.set()
        with _lock:                                         # (so nothing swaps the file while it's being copied)
            version = status.get("ready")
            if not version or not os.path.exists(DOWNLOAD):
                raise ValueError("there's nothing newer to put on")
            if waiting and version != waiting:
                print(f"v{version} came out since v{waiting} was downloaded - installing that instead.")
            shutil.copyfile(DOWNLOAD, webapp.UPLOAD)
        with open(PENDING, "w") as f:                       # the guard's cue, should this version not start
            f.write(f"{int(time.time())} {version}\n")
    except Exception as e:
        webapp._update.update(state="failed", msg=f"Update didn't install: {e}", ts=time.time())
        raise
    print(f"Installing update v{version}.")
    webapp._install_update()
    if webapp._update.get("state") == "failed":
        if not webapp._update.get("touched"):               # none of it went in, so there's nothing for the guard to undo
            try:
                os.remove(PENDING)
            except OSError:
                pass
        raise ValueError(webapp._update.get("msg") or "it didn't install")


def install_now():
    """The app's Install now: the newest there is, right away."""
    if not status.get("ready") or not os.path.exists(DOWNLOAD):
        raise ValueError("No update downloaded yet.")
    if _installing():
        raise ValueError("An update is already installing.")
    from radio import webapp
    webapp._update.update(state="checking", msg="Checking GitHub for the newest version...", ts=time.time())

    def run():
        try:
            _install_newest()
        except Exception as e:
            print(f"Update: {e}")
    threading.Thread(target=run, daemon=True, name="auto-update").start()
    return {"ok": True, "version": status["ready"]}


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
    next_check = next_try = 0.0
    while True:
        now = time.time()
        if now >= next_check:
            check(download=True)
            next_check = now + CHECK_EVERY
        if _auto_on() and status.get("ready") and now >= next_try and _quiet_now():
            next_try = now + TRY_AGAIN
            if not _installing():
                try:
                    _install_newest()                       # (the radio restarts into the new version)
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
            "error": status.get("error", ""), "busy": bool(status.get("busy")), "getting": status.get("getting"), "auto": _auto_on(),
            "waiting": bool(status.get("waiting")),
            "rolled_back": sorted(_bad_versions())}
