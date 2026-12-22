#!/usr/bin/python3
"""Spotify player event hook - installed as /usr/local/bin/woodradio-librespot-event
by tools/nowplaying_setup.sh, and run by the radio's Spotify player (librespot,
via raspotify's LIBRESPOT_ONEVENT) every time something changes: new song,
play, pause, seek, volume.

It keeps /run/raspotify/nowplaying.json up to date, which the radio reads to
know what's REALLY playing - straight from the player, no internet round trip.
(Spotify's own "what's playing" answer for this player can go stale: it said
"paused on Dylan Gossett" while Waylon was playing, 2026-10-11.)

librespot runs this one event at a time and waits for it, so there's no race.
It must never fail loudly - a broken hook only means the radio falls back to
asking Spotify, like it always did."""
import json
import os
import time

PATH = "/run/raspotify/nowplaying.json"


def main():
    env = os.environ
    ev = env.get("PLAYER_EVENT", "")
    try:
        with open(PATH) as f:
            st = json.load(f)
    except Exception:
        st = {}
    now = time.time()
    st["event"] = ev
    st["event_ts"] = now

    def position():
        try:
            st["position_ms"] = int(env.get("POSITION_MS") or 0)
            st["position_ts"] = now
        except ValueError:
            pass

    def lines(name):
        return [x for x in (env.get(name) or "").split("\n") if x.strip()]

    if ev == "track_changed":
        try:
            dur = int(env.get("DURATION_MS") or 0)
        except ValueError:
            dur = 0
        st.update(track_id=env.get("TRACK_ID") or "", uri=env.get("URI") or "",
                  name=env.get("NAME") or "", artists=lines("ARTISTS") or lines("SHOW_NAME"),
                  album=env.get("ALBUM") or env.get("SHOW_NAME") or "", covers=lines("COVERS"),
                  duration_ms=dur, item_type=env.get("ITEM_TYPE") or "Track",
                  position_ms=0, position_ts=now)
    elif ev == "playing":
        st["playing"] = True
        position()
    elif ev == "paused":
        st["playing"] = False
        position()
    elif ev in ("seeked", "position_correction"):
        position()
    elif ev in ("stopped", "unavailable"):
        st["playing"] = False
    elif ev == "volume_changed":
        try:
            st["volume"] = int(env.get("VOLUME") or 0)
        except ValueError:
            pass
    elif ev == "session_connected":
        st["session"] = True
    elif ev == "session_disconnected":
        st["session"] = False
        st["playing"] = False

    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.chmod(tmp, 0o644)          # the radio runs as a different user; raspotify's umask is 077
    os.replace(tmp, PATH)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
