#!/bin/bash
# One-time: lets the radio shut the Pi down itself when the knob is held
# ~8 seconds (so it's safe to unplug). Allows exactly one command for the
# radio's user - "systemctl poweroff" - without a password, nothing else.
#
#   sudo bash ~/woodradio/tools/poweroff_setup.sh

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0"
    exit 1
fi
USER_NAME=${SUDO_USER:-juge88}
RULE=/etc/sudoers.d/woodradio-poweroff
TMP=$(mktemp)
printf '%s ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff, /bin/systemctl poweroff\n' "$USER_NAME" > "$TMP"
if visudo -cf "$TMP" >/dev/null; then
    install -m 440 "$TMP" "$RULE"
    echo "Done - holding the knob ~8 seconds will now power the radio off safely."
else
    echo "That rule didn't check out - nothing changed."
fi
rm -f "$TMP"
