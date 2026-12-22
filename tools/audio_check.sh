#!/bin/bash
# Radio audio check - one command that gathers everything needed to track down
# a sound problem, then plays a slow test tone (low to high) so you can hear
# the speaker on its own - no Spotify, no music:
#
#   sudo bash ~/woodradio/tools/audio_check.sh
#
# It only looks and listens - nothing on the radio is changed.
#
# What the tone tells us: a pure tone should sound perfectly smooth. If it
# sounds scratchy, buzzy or fuzzy at some point, that's the hardware (speaker,
# something rattling, wiring or power) - not Spotify and not the EQ. If it's
# smooth all the way, the grain is in the music itself (stream quality / EQ).
# Places where it sounds sharp or piercing are the speaker's peaks - the pitch
# printed on screen at that moment is exactly what the EQ should pull down.

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0"
    exit 1
fi

line() { printf '  %-13s %s\n' "$1" "$2"; }

echo
echo "=== Radio audio check ==="

# EQ mode
if grep -q "^# radio-eq:" /etc/asound.conf 2>/dev/null; then
    line "EQ" "$(grep '^# radio-eq:' /etc/asound.conf | head -1 | sed 's/^# radio-eq: //')"
else
    line "EQ" "off"
fi

# Spotify stream quality
BR=$(grep -E '^[[:space:]]*LIBRESPOT_BITRATE=' /etc/raspotify/conf 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"'"'"' ')
line "Stream" "${BR:-160 (default)} kbps"

# Power and heat
if command -v vcgencmd >/dev/null 2>&1; then
    T=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2)
    TEMP=$(vcgencmd measure_temp 2>/dev/null | cut -d= -f2)
    V=$(( ${T:-0} ))
    msg=""
    (( V & 0x1 ))     && msg="$msg LOW POWER NOW;"
    (( V & 0x6 ))     && msg="$msg SLOWED DOWN NOW;"
    (( V & 0x8 ))     && msg="$msg HOT NOW;"
    (( V & 0x10000 )) && msg="$msg low power since boot;"
    (( V & 0x60000 )) && msg="$msg slowed down since boot;"
    (( V & 0x80000 )) && msg="$msg got hot since boot;"
    line "Power/heat" "${msg:- fine} (${T:-?}, ${TEMP:-?})"
else
    line "Power/heat" "can't check here (no vcgencmd)"
fi

# How busy the Pi is
line "CPU load" "$(cut -d' ' -f1-3 /proc/loadavg) (4 cores)"
TOP=$(ps -eo pcpu=,comm= --sort=-pcpu 2>/dev/null | head -3 | awk '{printf "%s %s%%, ", $2, $1}')
line "Busiest" "${TOP%, }"

# Audio hiccups Spotify's player logged in the last hour
LOG=$(journalctl -u raspotify --since "1 hour ago" --no-pager 2>/dev/null)
N=$(printf '%s\n' "$LOG" | grep -ciE "underrun|xrun|recover|alsasink.*error")
line "Audio errors" "$N in the last hour"
LAST=$(printf '%s\n' "$LOG" | grep -iE "underrun|xrun|recover|alsasink.*error" | tail -1 | cut -c1-140)
[ -n "$LAST" ] && echo "                last: $LAST"

echo
echo "Next: a slow test tone from low to high, about 30 seconds."
echo "PAUSE THE MUSIC FIRST, then press Enter."
read -r _

python3 - <<'PY'
import array, math, subprocess, sys, time, wave

SR = 44100                      # same rate Spotify plays at - nothing gets resampled
F0, F1, T = 40.0, 16000.0, 30.0 # sweep range (Hz) and length (s)
AMP = 0.1                       # -20 dB: comfortable, nowhere near the amp's limit
PATH = "/tmp/radio_sweep.wav"

print("  making the tone...", flush=True)
n = int(SR * T)
K = F1 / F0
c = 2 * math.pi * F0 * T / math.log(K)   # log sweep: equal time per octave
fade = int(0.05 * SR)
try:
    import numpy as np
    t = np.arange(n) / SR
    x = AMP * np.sin(c * (np.power(K, t / T) - 1))
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    data = np.repeat((x * env * 32767).astype("<i2"), 2).tobytes()
except ImportError:
    buf = array.array("h")
    for i in range(n):
        g = i / fade if i < fade else ((n - i) / fade if i > n - fade else 1.0)
        v = int(AMP * g * 32767 * math.sin(c * (K ** (i / SR / T) - 1)))
        buf.append(v)
        buf.append(v)
    if sys.byteorder != "little":
        buf.byteswap()
    data = buf.tobytes()
with wave.open(PATH, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(data)

print("  playing - listen for scratchy/buzzy/fuzzy (hardware) and sharp/piercing (EQ):\n", flush=True)
p = subprocess.Popen(["aplay", "-q", "-D", "default", PATH])
t0 = time.time()
last = -1
while p.poll() is None:
    el = time.time() - t0
    s = int(el)
    if s != last and s <= T:
        last = s
        f = F0 * K ** (s / T)
        bar = "#" * max(1, int(28 * s / T))
        print(f"  {s:3d}s  {f:7,.0f} Hz  {bar}", flush=True)
    time.sleep(0.05)
if p.returncode:
    print("  (the tone couldn't play - copy any error above)")
PY

echo
echo "Done. Send Claude a photo of this screen, plus:"
echo "  1. Did the tone sound smooth and clean the whole way? If not, around which Hz"
echo "     did it go scratchy, buzzy or fuzzy?"
echo "  2. Around which Hz did it sound sharp or piercing?"
echo
