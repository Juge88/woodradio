#!/bin/bash
# Lets the radio hear straight from its own Spotify player what's playing,
# instead of trusting Spotify's website answer (which went stale on
# 2026-10-11 - "paused on Dylan Gossett" while Waylon was playing - so the
# radio showed no Spotify screen and pause/sleep misfired).
#
#   sudo bash ~/woodradio/tools/nowplaying_setup.sh        turn it on
#   sudo bash ~/woodradio/tools/nowplaying_setup.sh off    back to how it was
#
# What it does: installs a tiny event hook (tools/librespot_event.py) as
# /usr/local/bin/woodradio-librespot-event, tells raspotify to run it on every
# player event (LIBRESPOT_ONEVENT in /etc/raspotify/conf), and re-applies the
# current EQ mode (which also gives the audio a roomier buffer). Restarts
# Spotify on the radio - press play again afterwards.

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0 ${1:-}"
    exit 1
fi
HERE=$(cd "$(dirname "$0")" && pwd)
HOOK=/usr/local/bin/woodradio-librespot-event
RC=/etc/raspotify/conf
[ -f "$RC" ] || { echo "Can't find $RC - is raspotify installed? Nothing changed."; exit 1; }
[ -f "$RC.before-nowplaying" ] || cp "$RC" "$RC.before-nowplaying"

if [ "${1:-on}" = off ]; then
    sed -i -E '/^[[:space:]]*LIBRESPOT_ONEVENT=/d; /radio now-playing hook/d' "$RC"
    rm -f "$HOOK"
    systemctl restart raspotify
    echo "Now-playing hook off - the radio asks Spotify's website again."
    exit 0
fi

[ -f "$HERE/librespot_event.py" ] || { echo "Missing $HERE/librespot_event.py - nothing changed."; exit 1; }
install -m 755 "$HERE/librespot_event.py" "$HOOK"
if grep -qE '^[[:space:]]*LIBRESPOT_ONEVENT=' "$RC"; then
    sed -i -E "s#^[[:space:]]*LIBRESPOT_ONEVENT=.*#LIBRESPOT_ONEVENT=\"$HOOK\"#" "$RC"
else
    printf '\n# radio now-playing hook (set by ~/woodradio/tools/nowplaying_setup.sh)\nLIBRESPOT_ONEVENT="%s"\n' "$HOOK" >> "$RC"
fi
echo "Hook installed: $HOOK"

MODE=$(grep -m1 '^# radio-eq:' /etc/asound.conf 2>/dev/null | sed -E 's/^# radio-eq: ([a-z]+).*/\1/')
if [ -n "$MODE" ]; then
    echo "Re-applying EQ '$MODE' (adds the roomier audio buffer)..."
    bash "$HERE/eq.sh" "$MODE"
else
    systemctl restart raspotify
fi

echo
echo "Done. Press play (or send music from your phone). Within a few seconds"
echo "of the song starting this should show it:"
echo "   cat /run/raspotify/nowplaying.json"
