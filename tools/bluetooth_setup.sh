#!/bin/bash
# Lets the radio work as a Bluetooth speaker too - for anything that isn't
# Spotify (a game on the NHL / radio-station app, a podcast...). Bluetooth
# needs no Wi-Fi or internet on the radio's side: your phone streams over
# its own data and sends the sound straight to the radio.
#
#   sudo bash ~/woodradio/tools/bluetooth_setup.sh        turn it on
#   sudo bash ~/woodradio/tools/bluetooth_setup.sh off    turn it back off
#
# Then on your phone: Bluetooth -> pair with "Radio". It plays through the
# same EQ as Spotify. Spotify keeps working exactly as before.

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0 ${1:-}"
    exit 1
fi

units() { systemctl list-unit-files --no-legend 2>/dev/null | awk '{print $1}' | grep -E "^($1)\.service$"; }

if [ "${1:-on}" = off ]; then
    systemctl disable --now woodradio-bt-agent.service woodradio-bt-ready.service 2>/dev/null
    for u in $(units 'bluealsa-aplay|bluealsa|bluealsad'); do systemctl disable --now "$u" 2>/dev/null; done
    rm -f /etc/systemd/system/woodradio-bt-agent.service /etc/systemd/system/woodradio-bt-ready.service
    systemctl daemon-reload
    echo "Bluetooth speaker mode off."
    exit 0
fi

if grep -qsE '^[[:space:]]*dtoverlay=disable-bt' /boot/firmware/config.txt /boot/config.txt; then
    echo "Bluetooth is switched off in config.txt (dtoverlay=disable-bt) - tell Claude; nothing changed."
    exit 1
fi

echo "Installing the Bluetooth audio pieces (a minute or two)..."
if ! apt-get install -y bluez bluez-alsa-utils bluez-tools >/dev/null 2>&1; then
    apt-get update >/dev/null 2>&1
    apt-get install -y bluez bluez-alsa-utils bluez-tools >/dev/null || { echo "Couldn't install - is the radio online? Nothing changed."; exit 1; }
fi
rfkill unblock bluetooth 2>/dev/null

# Always findable and pairable, no PIN, named "Radio"
MC=/etc/bluetooth/main.conf
if [ -f "$MC" ]; then
    [ -f "$MC.before-radio" ] || cp "$MC" "$MC.before-radio"
    sed -i -E 's/^[#[:space:]]*DiscoverableTimeout[[:space:]]*=.*/DiscoverableTimeout = 0/; s/^[#[:space:]]*PairableTimeout[[:space:]]*=.*/PairableTimeout = 0/' "$MC"
    grep -qE '^DiscoverableTimeout' "$MC" || sed -i '/^\[General\]/a DiscoverableTimeout = 0' "$MC"
    grep -qE '^PairableTimeout' "$MC" || sed -i '/^\[General\]/a PairableTimeout = 0' "$MC"
    # announce as a speaker - phones (Samsung especially) hide "uncategorized" devices
    grep -qE '^Class[[:space:]]*=' "$MC" || sed -i '/^\[General\]/a Class = 0x240414' "$MC"
fi

# auto-accept pairing (no PIN - the radio has no keyboard)
cat > /etc/systemd/system/woodradio-bt-agent.service <<'U'
[Unit]
Description=Wood radio Bluetooth pairing (no PIN)
After=bluetooth.service
Requires=bluetooth.service

[Service]
ExecStart=/usr/bin/bt-agent -c NoInputNoOutput
Restart=always
RestartSec=5

[Install]
WantedBy=bluetooth.target
U
# switch Bluetooth on, findable, named "Radio" - every boot
cat > /etc/systemd/system/woodradio-bt-ready.service <<'U'
[Unit]
Description=Wood radio Bluetooth on and findable
After=bluetooth.service woodradio-bt-agent.service
Requires=bluetooth.service

[Service]
Type=oneshot
ExecStartPre=/bin/sleep 3
ExecStart=/usr/bin/bluetoothctl power on
ExecStart=/usr/bin/bluetoothctl system-alias Radio
ExecStart=/usr/bin/bluetoothctl pairable on
ExecStart=/usr/bin/bluetoothctl discoverable on
RemainAfterExit=yes

[Install]
WantedBy=bluetooth.target
U

systemctl daemon-reload
systemctl enable bluetooth >/dev/null 2>&1
systemctl restart bluetooth
# the Bluetooth audio receiver + the player that sends it to the radio's speaker (through the EQ)
for u in $(units 'bluealsa|bluealsad') $(units 'bluealsa-aplay'); do
    systemctl enable "$u" >/dev/null 2>&1
    systemctl restart "$u"
done
systemctl enable --now woodradio-bt-agent.service >/dev/null 2>&1
systemctl enable woodradio-bt-ready.service >/dev/null 2>&1
systemctl restart woodradio-bt-ready.service

echo
for u in bluetooth $(units 'bluealsa|bluealsad|bluealsa-aplay' | sed 's/\.service$//') woodradio-bt-agent; do
    printf '  %-22s %s\n' "$u" "$(systemctl is-active "$u")"
done
echo
echo "Done. On your phone: Settings -> Bluetooth -> pair with \"Radio\"."
echo "(If it doesn't show up, run this again, or send Claude what's above.)"
