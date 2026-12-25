#!/bin/bash
# Gathers everything the radio would need on a new memory card into one file.
# The app's Backup page runs this (as root, through woodradio-admin):
#
#   sudo bash ~/woodradio/tools/backup.sh /dev/shm/woodradio-backup.tar.gz
#
# What goes in:
#   program/   ~/woodradio, with the private parts (config.py, settings, Spotify sign-in)
#   home/      the font, and any Python pieces installed for the radio's user
#   system/    every file outside the home folder that isn't as the system shipped it
#   player/    the Spotify player itself, in case it can't be downloaded any more
#   facts/     what was installed and switched on, the time zone, the radio's name
#   restore.sh and READ ME FIRST.txt, which put it all on a new card
#
# Left out on purpose: the Wi-Fi password and the login password (a new card
# asks for both when it's written), and anything that belongs to this one card.
# It's put together in memory, so it doesn't wear the card.

OUT=${1:-/dev/shm/woodradio-backup.tar.gz}
RADIO_USER=${RADIO_USER:-juge88}
H=/home/$RADIO_USER
RADIO=$H/woodradio
[ "$(id -u)" = 0 ] || { echo "This needs sudo."; exit 1; }
[ -f "$RADIO/main.py" ] || { echo "Can't find the radio's program in $RADIO."; exit 1; }
set -o pipefail
umask 077
renice -n 10 -p $$ >/dev/null 2>&1; ionice -c 3 -p $$ 2>/dev/null       # the music comes first
W=$(mktemp -d /dev/shm/radio-backup.XXXXXX) || exit 1
trap 'rm -rf "$W"' EXIT
rm -f "$OUT"                                     # the last one, if the phone never fetched it
B=$W/radio-backup
mkdir -p "$B/facts" "$B/system" "$B/player" "$B/home"

# --- facts --------------------------------------------------------------------
F=$B/facts
rel() { sed -nE "s/^$1=\"?([^\"]*)\"?$/\1/p" /etc/os-release; }
{
    echo "RADIO_USER=$RADIO_USER"
    echo "ARCH=$(dpkg --print-architecture)"
    echo "OS_ID=$(rel ID)"
    echo "OS_VERSION=$(rel VERSION_ID)"
    echo "OS_NAME='$(rel PRETTY_NAME | tr -d "'")'"
    echo "HOST_NAME=$(tr -d '[:space:]' < /etc/hostname)"
    echo "TIME_ZONE=$(readlink -f /etc/localtime | sed 's#^/usr/share/zoneinfo/##')"
    echo "RADIO_VERSION=$(tr -dc 0-9 < "$RADIO/VERSION" 2>/dev/null)"
    echo "PYTHON=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
    echo "MADE='$(date '+%B %-d, %Y')'"
} > "$F/radio.env"
dpkg-query -W -f='${db:Status-Abbrev} ${Package} ${Version}\n' 2>/dev/null | sed -n 's/^ii  *//p' > "$F/packages.txt"
apt-mark showmanual 2>/dev/null | sort > "$F/packages-by-hand.txt"
systemctl list-unit-files --no-legend --state=enabled,enabled-runtime 2>/dev/null | awk '{print $1}' | sort > "$F/switched-on.txt"
id -nG "$RADIO_USER" | tr ' ' '\n' | sort > "$F/groups.txt"
uname -a > "$F/kernel.txt"

# --- system files that aren't as they were shipped ----------------------------
L=$W/list; : > "$L"
LC_ALL=C; export LC_ALL
cat /var/lib/dpkg/info/*.list | grep '^/etc/' | sort -u > "$W/owned"
find /etc -xdev -type f 2>/dev/null | sort | comm -23 - "$W/owned" >> "$L"                       # added
dpkg-query -W -f='${Conffiles}\n' 2>/dev/null | awk '$1 ~ /^\/etc\// && length($2) == 32 {print $2 "  " $1}' \
    | md5sum -c --quiet 2>/dev/null | sed -n 's/: FAILED$//p' >> "$L"                              # changed
find /usr/local -xdev \( -type f -o -type l \) -not -path '*/__pycache__/*' 2>/dev/null >> "$L"
[ -f "/var/spool/cron/crontabs/$RADIO_USER" ] && echo "/var/spool/cron/crontabs/$RADIO_USER" >> "$L"
BOOT=/boot/firmware; [ -f "$BOOT/config.txt" ] || BOOT=/boot
for f in "$BOOT/config.txt" "$BOOT/cmdline.txt"; do [ -f "$f" ] && echo "$f" >> "$L"; done
# the screen's driver settings came from its maker, not from Raspberry Pi OS
sed -nE 's/^[[:space:]]*dtoverlay=([A-Za-z0-9_-]+).*/\1/p' "$BOOT/config.txt" 2>/dev/null | sort -u | while read -r o; do
    for f in "$BOOT/overlays/$o.dtbo" "$BOOT/overlays/$o-overlay.dtb"; do [ -f "$f" ] && echo "$f"; done
done >> "$L"
# keys for the places extra programs were installed from
grep -rhoE 'signed-by=[^] ,]+|^Signed-By:[[:space:]]*/[^[:space:]]+' /etc/apt/sources.list.d 2>/dev/null \
    | sed -E 's/^(signed-by=|Signed-By:[[:space:]]*)//' | sort -u | while read -r f; do [ -f "$f" ] && echo "$f"; done >> "$L"
# the Spotify player's own saved login (not its songs)
for d in /var/cache/raspotify $(sed -nE 's/^[[:space:]]*LIBRESPOT_(SYSTEM_)?CACHE="?([^"]+)"?[[:space:]]*$/\2/p' /etc/raspotify/conf 2>/dev/null); do
    find "$d" -maxdepth 2 -type f -name '*.json' 2>/dev/null
done >> "$L"

PRIVATE='^/etc/(shadow|gshadow|passwd|group|subuid|subgid)-?$|^/etc/(\.pwd\.lock|machine-id|fstab|mtab|resolv\.conf|ld\.so\.cache)$|^/etc/ssh/ssh_host_|^/etc/(ssl|ca-certificates|NetworkManager/system-connections|netplan|wpa_supplicant|alternatives|cloud|credstore[^/]*|ppp|samba|lvm|wireguard)/|^/etc/ssh/.*key|^/etc/security/opasswd'
sort -u "$L" | grep -vE "$PRIVATE" | while read -r f; do
    [ -e "$f" ] || [ -L "$f" ] || continue
    case $f in /etc/*) grep -qsaE '^[[:space:]]*(psk|wpa_passphrase)[[:space:]]*=' "$f" && continue ;; esac     # a Wi-Fi password somewhere unusual
    [ "$(stat -c %s "$f")" -le 15000000 ] && printf '%s\n' "${f#/}"
done > "$W/system"
tar -C / -cf - -T "$W/system" 2>/dev/null | tar -C "$B/system" -xpf - || { echo "Couldn't copy the system files."; exit 1; }

# --- the Spotify player -------------------------------------------------------
if dpkg-query -W raspotify >/dev/null 2>&1; then
    dpkg-query -L raspotify | while read -r f; do [ -f "$f" ] && [ ! -L "$f" ] && printf '%s\n' "${f#/}"; done \
        | grep -v '^usr/share/doc/' > "$W/player"
    [ -s "$W/player" ] && tar -C / -cf - -T "$W/player" 2>/dev/null | tar -C "$B/player" -xpf -
fi

# --- the font and Python pieces from the home folder --------------------------
[ -d "$H/.fonts" ] && cp -a "$H/.fonts" "$B/home/fonts"
if ls -d "$H"/.local/lib/python3* >/dev/null 2>&1; then
    mkdir -p "$B/home/python"
    tar -C "$H/.local/lib" -cf - --exclude=__pycache__ . | tar -C "$B/home/python" -xpf -
fi

cp "$RADIO/tools/restore.sh" "$B/restore.sh" || exit 1
sed "s|@DATE@|$(date '+%B %-d, %Y')|; s|@OS@|$(rel PRETTY_NAME)|; s|@USER@|$RADIO_USER|g; s|@HOST@|$(tr 'A-Z' 'a-z' < /etc/hostname)|g; s|@TZ@|$(readlink -f /etc/localtime | sed 's#^/usr/share/zoneinfo/##')|; s/\r*$/\r/" \
    "$RADIO/tools/restore_readme.txt" > "$B/READ ME FIRST.txt" || exit 1

# --- one file -----------------------------------------------------------------
# (the program goes straight in from where it is - no second copy in memory)
tar -cf - -C "$W" radio-backup \
        --exclude='__pycache__' --exclude='*.pyc' --exclude='*.bak' --exclude='*.tar.gz' --exclude="${RADIO#/}/.impeccable" \
        --transform="flags=r;s#^${RADIO#/}#radio-backup/program#" -C / "${RADIO#/}" \
    | gzip -4 > "$OUT.part" || { rm -f "$OUT.part"; echo "Couldn't write the backup."; exit 1; }
# read it back from start to finish before calling it a backup
tar -tzf "$OUT.part" > "$W/inside" 2>/dev/null || { rm -f "$OUT.part"; echo "The backup didn't read back properly."; exit 1; }
for need in program/main.py program/config.py program/VERSION restore.sh facts/radio.env "READ ME FIRST.txt" system/etc/asound.conf; do
    grep -qxF "radio-backup/$need" "$W/inside" || { rm -f "$OUT.part"; echo "The backup came out without $need."; exit 1; }
done
chown "$RADIO_USER": "$OUT.part"
mv -f "$OUT.part" "$OUT"
echo "backup ready: $(stat -c %s "$OUT") bytes, $(wc -l < "$W/system") system files"
