#!/bin/bash
# One-time setup for the radio's phone app (http://radio.local:8080).
#
#   sudo bash ~/woodradio/tools/app_setup.sh
#
# Installs the app's helper (the only thing the app may run as root - sound
# settings, restarts, power, Bluetooth, logs, update finishing) and allows it
# in sudo for the radio's user. After this, updates install from the app.

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0"
    exit 1
fi
HERE=$(cd "$(dirname "$0")" && pwd)
USER_NAME=${SUDO_USER:-juge88}

sed "s/^RADIO_USER=.*/RADIO_USER=\${RADIO_USER:-$USER_NAME}/" "$HERE/woodradio-admin.sh" > /usr/local/bin/woodradio-admin
chown root:root /usr/local/bin/woodradio-admin
chmod 755 /usr/local/bin/woodradio-admin

TMP=$(mktemp)
printf '%s ALL=(root) NOPASSWD: /usr/local/bin/woodradio-admin\n' "$USER_NAME" > "$TMP"
if visudo -cf "$TMP" >/dev/null; then
    install -m 440 "$TMP" /etc/sudoers.d/woodradio-app
else
    echo "The sudo rule didn't check out - nothing changed."; rm -f "$TMP"; exit 1
fi
rm -f "$TMP"

# make sure the current sound setting is the one the app calls "The Good One"
grep -q "^# radio-eq: fuller" /etc/asound.conf 2>/dev/null || echo "(Sound is not on 'fuller' right now - pick The Good One in the app.)"

echo "Phone app set up. Restart the radio:   sudo systemctl restart woodradio.service"
echo "Then on your phone (on home Wi-Fi) open:   http://radio.local:8080"
