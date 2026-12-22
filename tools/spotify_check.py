"""Show exactly what Spotify's API is telling the radio right now - read only.

    cd ~/woodradio && python3 tools/spotify_check.py

(Run it from ~/woodradio, as your normal user - it uses the radio's own saved
Spotify login, which lives there.)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.chdir(os.path.dirname(HERE))

from radio.spotify import sp, SPOTIFY_RADIO_DEVICE_HINT  # noqa: E402


def mins(ms):
    if ms is None:
        return "?"
    s = int(ms) // 1000
    return f"{s // 60}:{s % 60:02d}"


def summary(label, pb):
    print(f"\n{label}:")
    if not pb:
        print("   (empty - Spotify says nothing)")
        return
    dev = pb.get("device") or {}
    item = pb.get("item") or {}
    print(f"   device      {dev.get('name', '(none given)')}  active={dev.get('is_active')}")
    print(f"   playing     {pb.get('is_playing')}   type={pb.get('currently_playing_type')}")
    print(f"   song        {item.get('name', '(none given)')} - "
          f"{', '.join(a.get('name', '') for a in item.get('artists') or [])}")
    print(f"   time        {mins(pb.get('progress_ms'))} of {mins(item.get('duration_ms'))}")
    ctx = pb.get("context") or {}
    if ctx:
        print(f"   from        {ctx.get('type')} {ctx.get('uri', '')[:40]}")


print("=== What Spotify tells the radio ===")
try:
    devs = sp.devices().get("devices", []) or []
    print("\nDevices:")
    for d in devs:
        mark = "  <- the radio" if SPOTIFY_RADIO_DEVICE_HINT in (d.get("name") or "").lower() else ""
        print(f"   {d.get('name')!r:24} active={d.get('is_active')}  vol={d.get('volume_percent')}{mark}")
    if not devs:
        print("   (none)")
except Exception as e:
    print(f"\nDevices: failed - {e}")

for label, call in (("Playback (what the radio uses)", sp.current_playback),
                    ("Currently playing (backup)", sp.current_user_playing_track)):
    try:
        summary(label, call())
    except Exception as e:
        print(f"\n{label}: failed - {e}")
print()
