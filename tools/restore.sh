#!/bin/bash
# Turns a fresh memory card into the radio again, from a backup made in the
# app (More, Backup). It's inside every backup, next to READ ME FIRST.txt,
# which has the steps that come before this one. On the new card:
#
#   sudo bash radio-backup/restore.sh
#
# It can safely be run again if it was cut off partway.

HERE=$(cd "$(dirname "$0")" && pwd)
stop() { echo; echo "STOPPED: $*"; echo "You can run this again once that's sorted out. If you're stuck, send Claude everything above."; exit 1; }
step() { echo; echo "== $*"; }
[ "$(id -u)" = 0 ] || { echo "This needs sudo:   sudo bash $0"; exit 1; }
[ -f "$HERE/facts/radio.env" ] && [ -f "$HERE/program/main.py" ] || stop "This has to be run from inside an unpacked radio backup."
. "$HERE/facts/radio.env"
U=$RADIO_USER; H=/home/$U; RADIO=$H/woodradio
YES=""; REBOOT=1
for a in "$@"; do case $a in --yes) YES=1 ;; --no-reboot) REBOOT="" ;; esac; done

echo "Radio backup from $MADE (version ${RADIO_VERSION:-?})"

step "Checking this card"
. /etc/os-release
id "$U" >/dev/null 2>&1 || stop "This card's user name isn't $U. Write the card again and set the user name to $U."
GOT=$(dpkg --print-architecture)
[ "$GOT" = "$ARCH" ] || stop "This card has the wrong kind of system ($GOT, and the radio needs $ARCH). Write the card again with Raspberry Pi OS Lite (32-bit)."
[ "${VERSION_ID:-}" = "$OS_VERSION" ] || echo "   Heads up: the radio ran $OS_NAME, and this card has $PRETTY_NAME. Carrying on, but the screen or sound may need Claude's help afterwards."
[ "$(df --output=avail -k / | tail -1)" -gt 700000 ] || stop "There isn't enough room on this card."
if [ -f "$RADIO/main.py" ] && [ -z "$YES" ]; then
    echo "   This card already has a radio on it. Going on puts it back to how it was on $MADE."
    read -r -p "   Type yes to go on: " a < /dev/tty || a=""
    [ "$a" = yes ] || { echo "Nothing changed."; exit 0; }
fi
exec > >(tee "$H/radio-restore.log") 2>&1
echo "   ok: $PRETTY_NAME, $GOT"

SYS=$HERE/system
LEFT=""
# put one saved system file back, keeping the card's own next to it the first time
put() {
    [ -e "$SYS$1" ] || [ -L "$SYS$1" ] || return 0
    mkdir -p "$(dirname "$1")"
    [ -f "$1" ] && [ ! -e "$1.new-card" ] && ! cmp -s "$SYS$1" "$1" && cp -p "$1" "$1.new-card"
    cp -a --remove-destination "$SYS$1" "$1" && chown -h root:root "$1"
}
each() { (cd "$SYS" && find "$1" \( -type f -o -type l \) 2>/dev/null) | sed 's#^\.##' | sort; }

step "Installing what the radio needs (this is the long part, up to 15 minutes)"
export DEBIAN_FRONTEND=noninteractive
APT="apt-get -y -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confold -o Acquire::Retries=3"
for f in $(each ./usr/share/keyrings) $(each ./etc/apt/keyrings) $(each ./etc/apt/trusted.gpg.d); do put "$f"; done
for f in $(each ./etc/apt/sources.list.d); do [ -e "$f" ] || put "$f"; done
$APT update 2>&1 | grep -E '^(E|Err)' | head -5
apt-cache show python3-numpy >/dev/null 2>&1 || stop "This card can't reach the internet. Check its Wi-Fi."
# whatever was on the old card and isn't on this one. (Both started from the
# same system, so that's what was added for the radio. Parts that belong to the
# system itself - kernel, firmware, Wi-Fi - stay as this card has them.)
WANT=$(comm -23 <(cut -d' ' -f1 "$HERE/facts/packages.txt" | sort -u) \
                <(dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' | sed -n 's/^ii  *//p' | sort -u) \
    | grep -vE '^(linux-|raspi-firmware|raspi-config|firmware-|raspberrypi-|rpi-|grub|initramfs|dracut|cloud-|netplan|network-manager|openssh|systemd|libc6|libc-bin)' \
    | comm -12 - <(apt-cache pkgnames | sort -u))
if [ -n "$WANT" ]; then
    echo "   $(echo $WANT | wc -w) to install, like $(echo "$WANT" | grep -E '^(python3-(pil|numpy|gpiozero|evdev)|raspotify|swh-plugins|bluez-alsa-utils|alsa-utils)$' | tr '\n' ' ')"
    if ! $APT install --no-install-recommends $WANT > /tmp/radio-apt.txt 2>&1; then
        echo "   Not all at once, so one at a time..."
        for p in $WANT; do $APT install --no-install-recommends "$p" >> /tmp/radio-apt.txt 2>&1 || echo "   couldn't install $p"; done
    fi
else
    echo "   already there"
fi
if ! command -v librespot >/dev/null; then
    echo "   The Spotify player can't be downloaded any more, so the copy in the backup goes in instead."
    # (files only, so the card's own folders keep the permissions they have)
    if [ -n "$(find "$HERE/player" -type f 2>/dev/null | head -1)" ]; then
        (cd "$HERE/player" && find . -type f -print0 | tar --null -T - -cf -) | tar -C / --keep-directory-symlink -xpf -
        systemctl daemon-reload >/dev/null 2>&1
    else
        echo "   ...but there isn't one in this backup."
    fi
fi

step "Putting the radio's program and settings back"
systemctl stop woodradio raspotify silence-keepalive >/dev/null 2>&1
mkdir -p "$RADIO"
cp -a "$HERE/program/." "$RADIO/"
[ -d "$HERE/home/fonts" ] && mkdir -p "$H/.fonts" && cp -a "$HERE/home/fonts/." "$H/.fonts/"
PYNOW=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if [ "$PYNOW" = "$PYTHON" ]; then
    [ -d "$HERE/home/python" ] && mkdir -p "$H/.local/lib" && cp -a "$HERE/home/python/." "$H/.local/lib/"
fi
chown -R "$U": "$RADIO" "$H/.fonts" "$H/.local" 2>/dev/null
chmod 600 "$RADIO"/.cache* "$RADIO/config.py" 2>/dev/null
echo "   version $(cat "$RADIO/VERSION" 2>/dev/null), with your birthdays, mixes, sounds and keys"

step "Putting the sound, the Spotify login and the radio's services back"
for f in $(each .); do
    case $f in
        /etc/asound.conf*|/etc/raspotify/*|/etc/systemd/system/*|/etc/systemd/journald.conf.d/*|/etc/systemd/system.conf.d/*) put "$f" ;;
        /etc/modprobe.d/*|/etc/modules-load.d/*|/etc/modules|/etc/udev/rules.d/*|/etc/tmpfiles.d/*|/etc/sysctl.d/*) put "$f" ;;
        /etc/bluetooth/*|/etc/default/blue*|/etc/default/raspotify|/etc/NetworkManager/conf.d/*|/etc/NetworkManager/dispatcher.d/*) put "$f" ;;
        /usr/local/lib/python3*) [ "$PYNOW" = "$PYTHON" ] && put "$f" ;;
        /usr/local/*|/var/cache/raspotify/*) put "$f" ;;
        /etc/sudoers.d/*)
            # only the radio's own permissions, and only if they check out
            if grep -qE 'woodradio|raspotify|systemctl' "$SYS$f" && visudo -cqf "$SYS$f" >/dev/null 2>&1; then put "$f"; chmod 440 "$f"; fi ;;
        /boot/*|/usr/share/keyrings/*|/etc/apt/*) ;;                    # done above and below
        *) LEFT="$LEFT $f" ;;
    esac
done
sudo -u "$U" python3 -c 'import spotipy' 2>/dev/null || pip3 install --break-system-packages -q spotipy >> /tmp/radio-apt.txt 2>&1
command -v librespot >/dev/null && echo "   Spotify player: $(librespot --version 2>/dev/null | head -1 | cut -c1-60)"

step "Setting up the screen and amp"
BOOT=/boot/firmware; [ -f "$BOOT/config.txt" ] || BOOT=/boot
for old in ./boot/firmware ./boot; do
    [ -f "$SYS/${old#./}/config.txt" ] || continue
    for f in $(each "$old/overlays"); do                                # the screen's own driver settings
        n=$BOOT/overlays/$(basename "$f"); [ -e "$n" ] || { mkdir -p "$BOOT/overlays"; cp "$SYS$f" "$n"; }
    done
    if ! cmp -s "$SYS/${old#./}/config.txt" "$BOOT/config.txt"; then
        [ -e "$BOOT/config.txt.new-card" ] || cp "$BOOT/config.txt" "$BOOT/config.txt.new-card" 2>/dev/null
        cp "$SYS/${old#./}/config.txt" "$BOOT/config.txt"
    fi
    echo "   $(grep -cE '^[[:space:]]*dtoverlay=' "$BOOT/config.txt") driver lines in place"
    break
done

step "Name, time zone and Wi-Fi"
if [ -n "${HOST_NAME:-}" ] && [ "$(cat /etc/hostname)" != "$HOST_NAME" ]; then
    sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$HOST_NAME/" /etc/hosts
    echo "$HOST_NAME" > /etc/hostname; hostname "$HOST_NAME" 2>/dev/null
    [ -d /etc/cloud/cloud.cfg.d ] && echo "preserve_hostname: true" > /etc/cloud/cloud.cfg.d/99-radio.cfg
fi
[ -f "/usr/share/zoneinfo/${TIME_ZONE:-none}" ] && ln -sf "/usr/share/zoneinfo/$TIME_ZONE" /etc/localtime && echo "$TIME_ZONE" > /etc/timezone
for g in $(cat "$HERE/facts/groups.txt"); do getent group "$g" >/dev/null && usermod -aG "$g" "$U"; done
CON=$(nmcli -t -f NAME,TYPE connection show --active 2>/dev/null | sed -n 's/:802-11-wireless$//p' | head -1)
if [ -n "$CON" ]; then
    nmcli connection modify "$CON" connection.autoconnect yes connection.autoconnect-retries 0 2>/dev/null   # never give up on the Wi-Fi
    [ -f /usr/local/bin/wifi-watchdog.sh ] && CON="$CON" python3 - <<'P'
import os, re
p = "/usr/local/bin/wifi-watchdog.sh"
s = open(p).read()                                       # it asks for the network by name, and a new card names it its own way
name = os.environ["CON"].replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")
open(p, "w").write(re.sub(r"(nmcli connection up ).*", lambda m: m.group(1) + '"' + name + '"', s))
P
fi
echo "   called $(cat /etc/hostname), time zone ${TIME_ZONE:-unchanged}${CON:+, Wi-Fi \"$CON\"}"

step "Switching everything on"
bash "$RADIO/tools/finish_setup.sh" > /tmp/radio-finish.txt 2>&1        # clean start-up, easy on the card, restarts itself if it freezes
systemctl daemon-reload
ON=0; for u in $(cat "$HERE/facts/switched-on.txt"); do
    case $u in woodradio*|raspotify*|silence-keepalive*|wifi-watchdog*|bluetooth.service|bluealsa*|*radio*) ;;
        *) [ -f "$SYS/etc/systemd/system/$u" ] || continue ;;
    esac
    systemctl enable "$u" >/dev/null 2>&1 && ON=$((ON + 1)) || echo "   couldn't switch on $u"
done
echo "   $ON services on"

step "Checking"
BAD=0
check() { if eval "$2" >/dev/null 2>&1; then echo "   ok       $1"; else echo "   MISSING  $1"; BAD=1; fi; }
check "the radio's program" "[ -f $RADIO/main.py ] && systemctl is-enabled woodradio"
check "your keys and settings" "[ -f $RADIO/config.py ] && [ -d $RADIO/settings ]"
check "its Spotify sign-in" "[ -s $RADIO/.cache ]"
check "the Spotify player and its login" "command -v librespot && ls /var/cache/raspotify/*.json && systemctl is-enabled raspotify"
check "everything the program is written with" "sudo -u $U python3 -c 'import PIL, numpy, requests, spotipy, gpiozero, evdev'"
check "the sound setup" "grep -q radio-eq /etc/asound.conf"
check "the screen's driver" "for o in \$(sed -nE 's/^[[:space:]]*dtoverlay=(tft[A-Za-z0-9]*|[a-z0-9]*35[a-z]).*/\1/p' $BOOT/config.txt); do [ -f $BOOT/overlays/\$o.dtbo ] || exit 1; done"
check "the font" "ls $H/.fonts/*.ttf"
{ echo; echo "Files from the old card that were left aside (they're in the backup under system/):"; echo "$LEFT" | tr ' ' '\n'; } > "$H/radio-restore-left-aside.txt"
chown "$U": "$H/radio-restore.log" "$H/radio-restore-left-aside.txt"

echo
if [ "$BAD" = 1 ]; then
    echo "Nearly there, but something above says MISSING. Send Claude everything on this screen."
    exit 1
fi
echo "Done. The radio restarts now and should come up by itself in a minute or two."
case $HERE in */radio-backup) rm -rf "$HERE" ;; esac        # the unpacked copy; the backup file itself stays where it is
[ -n "$REBOOT" ] && { sync; sleep 5; systemctl reboot; }
exit 0
