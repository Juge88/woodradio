#!/bin/bash
# Runs once, as root, right after an update installs (woodradio-admin post-update),
# for the parts of an update that live outside ~/woodradio. Every step can safely
# run again, so a radio that skipped a version still ends up right.
#
#   1. the safety net: a new version that doesn't start is swapped back (v77)
#   2. the app's helper is the one that goes with this version (Deep, v80; backups, v81)
#   3. the pop fix works with 32-bit sound (v80)
#   4. the radio restarts itself if it ever freezes (v81 makes sure; it came with finish_setup.sh)
RADIO_USER=${RADIO_USER:-juge88}
RADIO=${RADIO:-/home/$RADIO_USER/woodradio}

# --- 1. The safety net ------------------------------------------------------
# If a new version hasn't confirmed it's running 10 minutes after it was
# installed, the previous version goes back and the bad one is noted.
cat > /usr/local/bin/woodradio-update-guard <<SH
#!/bin/bash
U=$RADIO_USER
H=/home/\$U
P=\$H/woodradio-update-pending
B=\$H/woodradio-before-update.tar.gz
[ -f "\$P" ] || exit 0
read ts ver < "\$P"
now=\$(date +%s)
[ \$((now - \${ts:-now})) -ge 600 ] || exit 0
if [ -f "\$B" ]; then
    runuser -u "\$U" -- tar xzf "\$B" -C "\$H" --exclude='woodradio/config.py' --exclude='woodradio/settings' --exclude='woodradio/.cache*'
    echo "\$ver" >> "\$H/woodradio-update-rolledback"
    chown "\$U": "\$H/woodradio-update-rolledback"
    logger -t woodradio-update-guard "v\$ver didn't start - put the previous version back"
fi
rm -f "\$P"
systemctl restart woodradio.service
SH
chmod 755 /usr/local/bin/woodradio-update-guard

printf '[Unit]\nDescription=Put the previous wood radio version back if a new one will not start\n\n[Service]\nType=oneshot\nExecStart=/usr/local/bin/woodradio-update-guard\n' \
    > /etc/systemd/system/woodradio-update-guard.service
printf '[Unit]\nDescription=Check on wood radio updates every 2 minutes\n\n[Timer]\nOnBootSec=4min\nOnUnitActiveSec=2min\n\n[Install]\nWantedBy=timers.target\n' \
    > /etc/systemd/system/woodradio-update-guard.timer
systemctl daemon-reload
systemctl enable --now woodradio-update-guard.timer >/dev/null 2>&1
echo "update guard: $(systemctl is-active woodradio-update-guard.timer)"

# --- 2. The app's helper ----------------------------------------------------
# (the one program the app may run as root - it lists which sounds are allowed)
if [ -f /usr/local/bin/woodradio-admin ] && [ -f "$RADIO/tools/woodradio-admin.sh" ]; then
    T=$(mktemp)
    sed "s/^RADIO_USER=.*/RADIO_USER=\${RADIO_USER:-$RADIO_USER}/" "$RADIO/tools/woodradio-admin.sh" > "$T"
    if bash -n "$T"; then
        install -o root -g root -m 755 "$T" /usr/local/bin/woodradio-admin && echo "app helper: up to date"
    fi
    rm -f "$T"
fi

# --- 3. The pop fix ---------------------------------------------------------
# A silent stream keeps the amp awake, so it doesn't pop between songs (set up
# 2026-09-18). It spoke 16-bit straight to the shared mixer - which went 32-bit
# on 2026-10-12 and has turned it away ever since. Now it goes through ALSA's
# converter, so it works with either, and it keeps trying instead of giving up.
CONF=/etc/asound.conf
UNIT=/etc/systemd/system/silence-keepalive.service
opens() { timeout 15 aplay -q -D default -t raw -f S16_LE -r 44100 -c 2 -d 1 /dev/zero >/dev/null 2>&1; }   # a silent second
if grep -q "plug:dmixed" "$UNIT" 2>/dev/null && grep -q "ipc_perm" "$CONF" 2>/dev/null && systemctl is-active --quiet silence-keepalive.service; then
    echo "pop fix: already on"
elif grep -q "^pcm.dmixed" "$CONF" 2>/dev/null; then
    cp -p "$CONF" "$CONF.before-v80"
    # The sound that's on now, written the new way: the same sound, but music
    # starts sooner (its filters are named by file, instead of the player
    # opening every filter on the radio to find them) and whoever opens the
    # speaker first, the others can still join in. Only taken if it comes out
    # as exactly the same sound, and really opens.
    MODE=$(sed -nE '1s/^# radio-eq: ([a-z]+).*/\1/p' "$CONF")
    ARGS=""
    if [ "$MODE" = custom ]; then
        ARGS=$(python3 -c 'import json, sys; s = json.load(open(sys.argv[1]))["eq_sliders"]; print(s["bass"], s["mids"], s["treble"], s["level"])' \
            "$RADIO/settings/settings.json" 2>/dev/null)
    fi
    T=$(mktemp)
    cp "$CONF" "$T"
    if [ -n "$MODE" ] && EQ_CONF=$T EQ_QUICK=1 bash "$RADIO/tools/eq.sh" "$MODE" $ARGS >/dev/null 2>&1 \
            && [ "$(head -1 "$T")" = "$(head -1 "$CONF")" ]; then
        install -m 644 "$T" "$CONF"
    elif ! grep -q "ipc_perm" "$CONF"; then
        sed -i 's/^\([[:space:]]*\)ipc_key 1024[[:space:]]*$/&\n\1ipc_perm 0666/' "$CONF"
    fi
    rm -f "$T"
    if opens; then
        echo "sound setup: ${MODE:-as it was}, checked"
    else
        cp -p "$CONF.before-v80" "$CONF"
        echo "sound setup: left exactly as it was"
    fi
    cat > "$UNIT" <<'U'
[Unit]
Description=Silent stream that keeps the amp awake (no pops between songs)
After=sound.target
StartLimitIntervalSec=0

[Service]
ExecStart=/usr/bin/aplay -q -D plug:dmixed -t raw -f S16_LE -c 2 -r 44100 /dev/zero
Restart=always
RestartSec=10
Nice=-5

[Install]
WantedBy=multi-user.target
U
    systemctl daemon-reload
    systemctl reset-failed silence-keepalive.service 2>/dev/null
    systemctl enable silence-keepalive.service >/dev/null 2>&1
    systemctl restart silence-keepalive.service
    sleep 3
    echo "pop fix: $(systemctl is-active silence-keepalive.service)"
fi

# --- 4. The freeze guard ----------------------------------------------------
if ! systemctl is-enabled --quiet woodradio-heartbeat.timer 2>/dev/null; then
    bash "$RADIO/tools/finish_setup.sh" heartbeat
fi
echo "freeze guard: $(systemctl is-active woodradio-heartbeat.timer)"
exit 0
