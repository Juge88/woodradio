#!/bin/bash
# Plays 20 seconds of "pink noise" (a steady hiss with equal energy in every
# octave - the standard test signal for speakers) so a phone recording of it
# shows exactly where THIS speaker in THIS box is too loud (honky, sharp) or
# too quiet (thin). The EQ is then tuned from that, instead of by guessing.
#
#   sudo bash ~/woodradio/tools/measure.sh
#
# Turn the EQ off first (sudo bash ~/woodradio/tools/eq.sh off) so the
# recording shows the bare speaker, and pause the music.

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0"
    exit 1
fi
echo "Making the test sound..."
python3 - <<'PY'
import array, math, random, sys, wave
SR, T, AMP = 44100, 20.0, 0.3           # 20 s, about -20 dB average - clear but comfortable
n = int(SR * T)
fade = int(0.3 * SR)
try:
    import numpy as np
    rng = np.random.default_rng(7)
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = 1.0
    spec /= np.sqrt(f)                       # 1/f power = pink
    spec[f < 30] = 0
    x = np.fft.irfft(spec, n)
    x /= np.sqrt(np.mean(x ** 2))
    x *= AMP / 3.0                           # ~3x crest headroom
    env = np.ones(n)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    s = np.clip(x * env, -0.99, 0.99)
    data = np.repeat((s * 32767).astype("<i2"), 2).tobytes()
except ImportError:
    # Paul Kellet's pink filter, pure Python (slower - about half a minute)
    r = random.Random(7)
    b0 = b1 = b2 = b3 = b4 = b5 = b6 = 0.0
    buf = array.array("h")
    for i in range(n):
        w = r.uniform(-1, 1)
        b0 = 0.99886 * b0 + w * 0.0555179; b1 = 0.99332 * b1 + w * 0.0750759
        b2 = 0.96900 * b2 + w * 0.1538520; b3 = 0.86650 * b3 + w * 0.3104856
        b4 = 0.55000 * b4 + w * 0.5329522; b5 = -0.7616 * b5 - w * 0.0168980
        p = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + w * 0.5362) * 0.11; b6 = w * 0.115926
        g = i / fade if i < fade else ((n - i) / fade if i > n - fade else 1.0)
        v = int(max(-0.99, min(0.99, p * AMP * 2.2 * g)) * 32767)
        buf.append(v); buf.append(v)
    if sys.byteorder != "little":
        buf.byteswap()
    data = buf.tobytes()
with wave.open("/tmp/radio_pink.wav", "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data)
PY
echo
echo "START RECORDING on your phone now: about 1 foot straight in front of the"
echo "speaker, phone mic pointed at it, room quiet. Then press Enter."
read -r _
sleep 1
aplay -q -D default /tmp/radio_pink.wav
echo
echo "Done - stop recording and send the recording to Claude."
echo "Then turn your EQ back on:   sudo bash ~/woodradio/tools/eq.sh natural"
