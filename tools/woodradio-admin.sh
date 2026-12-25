#!/bin/bash
# The one program the radio's phone app may run as root (sudo allows exactly
# this file, nothing else). Installed to /usr/local/bin/woodradio-admin by
# tools/app_setup.sh. Every action is a fixed, checked command.
RADIO_USER=${RADIO_USER:-juge88}
RADIO=/home/$RADIO_USER/woodradio
num() { [[ "$1" =~ ^-?[0-9]+(\.[0-9]+)?$ ]]; }

case "$1" in
    eq)
        mode=$2
        case "$mode" in
            fuller|deep|natural|softer|vocals|latenight|bass) EQ_QUICK=1 bash "$RADIO/tools/eq.sh" "$mode" ;;
            custom)
                for v in "$3" "$4" "$5" "$6"; do num "$v" || { echo "bad value"; exit 2; }; done
                EQ_QUICK=1 bash "$RADIO/tools/eq.sh" custom "$3" "$4" "$5" "$6" ;;
            *) echo "unknown sound"; exit 2 ;;
        esac ;;
    restart-radio)   systemctl restart woodradio.service ;;
    restart-spotify) systemctl restart raspotify.service ;;
    reboot)          systemctl reboot ;;
    poweroff)        systemctl poweroff ;;
    logs)
        echo "=== radio ==="; journalctl -u woodradio.service -n 35 --no-pager -o short 2>&1 | cut -c1-220
        echo; echo "=== spotify player ==="; journalctl -u raspotify.service -n 15 --no-pager -o short 2>&1 | cut -c1-220
        # the sound setup, so a copied log shows how the audio is configured (no names or passwords)
        echo; echo "=== sound setup ==="
        grep -m1 "^# radio-eq:" /etc/asound.conf 2>/dev/null || echo "EQ off"
        echo "pop fix: $(systemctl is-active silence-keepalive.service 2>/dev/null)"
        grep -E '^[[:space:]]*LIBRESPOT_(BITRATE|FORMAT|DEVICE|VOLUME_CTRL|VOLUME_RANGE|INITIAL_VOLUME|ENABLE_VOLUME_NORMALISATION|NORMALISATION_[A-Z_]+|MIXER|BACKEND|DITHER)=' /etc/raspotify/conf 2>/dev/null | cut -c1-120
        vcgencmd get_throttled 2>/dev/null ;;
    logs-freeze)
        echo "=== radio ==="; journalctl -u woodradio.service -n 40 --no-pager -o short 2>&1 | cut -c1-220
        echo; echo "=== spotify player ==="; journalctl -u raspotify.service -n 60 --no-pager -o short 2>&1 | cut -c1-260 ;;
    bt-status)
        bluetoothctl show 2>&1 | grep -E "Powered|Discoverable|Alias"
        bluetoothctl devices Connected 2>/dev/null ;;
    bt-visible-on)
        systemctl enable woodradio-bt-ready.service >/dev/null 2>&1
        bluetoothctl pairable on >/dev/null; bluetoothctl discoverable on ;;
    bt-visible-off)
        systemctl disable woodradio-bt-ready.service >/dev/null 2>&1
        bluetoothctl discoverable off >/dev/null; bluetoothctl pairable off ;;
    bt-disconnect)   bluetoothctl disconnect ;;
    backup)          RADIO_USER=$RADIO_USER bash "$RADIO/tools/backup.sh" /dev/shm/woodradio-backup.tar.gz ;;
    post-update)
        # an update can carry system changes (sound, services...) in tools/post_update.sh
        if [ -f "$RADIO/tools/post_update.sh" ]; then
            bash "$RADIO/tools/post_update.sh" 2>&1 | tail -40
            rm -f "$RADIO/tools/post_update.sh"
        fi ;;
    *) echo "unknown action"; exit 2 ;;
esac
