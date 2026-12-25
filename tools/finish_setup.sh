#!/bin/bash
# One-time "button it up" setup for the radio. Safe to run more than once.
#
#   sudo bash ~/woodradio/tools/finish_setup.sh
#   sudo reboot
#
# 1. Clean boot      - no Linux text scrolling on the radio's screen at power-up,
#                      just the radio's own boot animation.
# 2. Easy on the SD  - logs kept in memory instead of written to the card all
#                      day, no swap file, no Spotify audio cache. (SD cards wear
#                      out from constant writing - the most likely thing to kill
#                      a Pi that runs 24/7.)
# 3. Watchdogs       - if the radio's program ever freezes, it's restarted
#                      within a couple of minutes; if the whole Pi ever locks
#                      up, it reboots itself.
# Every file it changes is saved first with a ".before-finish" copy.
#
# "finish_setup.sh heartbeat" does only the first half of 3 - updates use it to
# make sure that part is there.

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0"
    exit 1
fi
save() { [ -f "$1" ] && [ ! -f "$1.before-finish" ] && cp "$1" "$1.before-finish"; }

heartbeat() {
cat > /usr/local/bin/woodradio-heartbeat-check <<'SH'
#!/bin/bash
# Restart the radio's program if it's running but has stopped checking in
# (its main loop writes this file every 10 seconds).
F=/dev/shm/woodradio.heartbeat
systemctl is-active --quiet woodradio.service || exit 0
started=$(systemctl show -p ActiveEnterTimestamp --value woodradio.service)
up=$(( $(date +%s) - $(date -d "$started" +%s 2>/dev/null || date +%s) ))
[ "$up" -lt 180 ] && exit 0
if [ ! -f "$F" ] || [ $(( $(date +%s) - $(stat -c %Y "$F") )) -gt 120 ]; then
    logger -t woodradio-watchdog "radio stopped checking in - restarting it"
    systemctl restart woodradio.service
fi
SH
chmod 755 /usr/local/bin/woodradio-heartbeat-check
printf '[Unit]\nDescription=Restart the wood radio if it freezes\n\n[Service]\nType=oneshot\nExecStart=/usr/local/bin/woodradio-heartbeat-check\n' \
    > /etc/systemd/system/woodradio-heartbeat.service
printf '[Unit]\nDescription=Check on the wood radio every minute\n\n[Timer]\nOnBootSec=3min\nOnUnitActiveSec=1min\n\n[Install]\nWantedBy=timers.target\n' \
    > /etc/systemd/system/woodradio-heartbeat.timer
systemctl daemon-reload
systemctl enable --now woodradio-heartbeat.timer >/dev/null 2>&1
}
if [ "${1:-}" = heartbeat ]; then heartbeat; exit 0; fi

echo "== 1. Clean boot"
CMD=/boot/firmware/cmdline.txt
[ -f "$CMD" ] || CMD=/boot/cmdline.txt
if [ -f "$CMD" ]; then
    save "$CMD"
    LINE=$(tr '\n' ' ' < "$CMD" | sed -E 's/[[:space:]]+/ /g; s/^ //; s/ $//')
    NEW=""
    for tok in $LINE; do
        case "$tok" in
            fbcon=map:*) ;;                       # this sent the Linux console to the radio's screen
            *) NEW="$NEW $tok" ;;
        esac
    done
    for add in quiet loglevel=3 logo.nologo vt.global_cursor_default=0; do
        case " $NEW " in *" $add "*) ;; *) NEW="$NEW $add" ;; esac
    done
    NEW=${NEW# }
    if echo "$NEW" | grep -q "root="; then
        printf '%s\n' "$NEW" > "$CMD"
        echo "   boot text moved off the radio's screen ($CMD)"
    else
        echo "   skipped - $CMD didn't look right, left it alone"
    fi
else
    echo "   skipped - couldn't find cmdline.txt"
fi

echo "== 2. Easy on the SD card"
mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=30M\n' > /etc/systemd/journald.conf.d/radio-sd.conf
echo "   logs now kept in memory (30 MB max; they reset on reboot)"
if systemctl list-unit-files dphys-swapfile.service >/dev/null 2>&1 && systemctl is-enabled --quiet dphys-swapfile 2>/dev/null; then
    dphys-swapfile swapoff 2>/dev/null
    systemctl disable --now dphys-swapfile >/dev/null 2>&1
    echo "   swap file turned off"
else
    echo "   no swap file to turn off"
fi
RC=/etc/raspotify/conf
if [ -f "$RC" ]; then
    save "$RC"
    if grep -qE '^[[:space:]]*LIBRESPOT_DISABLE_AUDIO_CACHE=' "$RC"; then
        :
    elif grep -qE '^[[:space:]]*#[[:space:]]*LIBRESPOT_DISABLE_AUDIO_CACHE=' "$RC"; then
        sed -i -E 's/^[[:space:]]*#[[:space:]]*(LIBRESPOT_DISABLE_AUDIO_CACHE=.*)/\1/' "$RC"
    else
        printf '\n# no audio cache on the SD card (set by ~/woodradio/tools/finish_setup.sh)\nLIBRESPOT_DISABLE_AUDIO_CACHE=\n' >> "$RC"
    fi
    rm -rf /var/cache/raspotify/files 2>/dev/null
    echo "   Spotify's audio cache off"
fi

echo "== 3. Watchdogs"
mkdir -p /etc/systemd/system.conf.d
printf '[Manager]\nRuntimeWatchdogSec=15\n' > /etc/systemd/system.conf.d/radio-watchdog.conf
echo "   Pi reboots itself if it ever locks up completely"
heartbeat
echo "   radio program restarted automatically if it ever freezes"

echo
echo "All set. Restart the Pi to finish:   sudo reboot"
