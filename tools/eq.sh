#!/bin/bash
# The radio's EQ - tuned for a warm, clean, natural sound on this little
# 4" full-range speaker in its small box: clear vocals, defined guitars, a
# little bass warmth, smooth mids, relaxed treble that never gets harsh.
#
#   sudo bash ~/woodradio/tools/eq.sh natural  the pick - warm, clean, easy to listen to
#   sudo bash ~/woodradio/tools/eq.sh fuller   same, with a touch more bass warmth
#   sudo bash ~/woodradio/tools/eq.sh deep     the same mids and treble as fuller, with real low bass at
#                                              everyday volume that steps back by itself as it gets loud
#   sudo bash ~/woodradio/tools/eq.sh softer   same, with the treble relaxed further
#   sudo bash ~/woodradio/tools/eq.sh natural -8   same, whole radio 8 dB quieter (so 100% stays clean)
#   sudo bash ~/woodradio/tools/eq.sh off      back to exactly how it was before
#   sudo bash ~/woodradio/tools/eq.sh status   which one is on
#
# "Louder" (the switch on the phone app's Sound page; settings/loud holds 1 or 0,
# or EQ_LOUD=1 here) works with every sound above. The little amp (3 W) is
# already at its limit on the loudest notes, so the only way to get more out
# of it is to bring the average up underneath those peaks:
#   both channels are mixed to one first   the amp does this anyway - doing it here
#                                          lets the limiter see what the amp really gets
#   a gentle compressor (3:1 above -14 dB) +8 dB for everything quieter than that
#   limiter ceiling -4 dB                  where this amp starts clipping (2.5 W at 5 V) -
#                                          the old -1.5 dB let the amp itself clip at full volume
#   bass boost 2 dB less, high-pass 8 Hz higher   bass uses up the most of the amp
# At normal listening levels nothing is compressed - it's the same sound, 8 dB
# louder for the same spot on the knob. Measured on test music at full volume:
# about 2 dB louder on modern loud recordings, 4-5 dB on older/quieter ones.
#
# What "natural" does - tuned from a real measurement of THIS speaker in THIS
# box (pink noise recorded by phone, 2026-10-12). The bare speaker turned out
# flat through the mids, but: almost nothing below ~120 Hz (thin, no depth),
# a 6-8 dB hole from 4 to 10 kHz (dull, and it makes the mids stick out -
# that's the honky "phone" sound), and a sharp peak at 12-16 kHz (the
# uncomfortable edge). So:
#   high-pass ~80 Hz      protects the speaker from bass it can't play (that's what broke up)
#   +5 dB around 110 Hz   pulls the bass down as far as this box can go - some depth
#   -2 dB around 1.5 kHz  a small bump that read as shouty
#   +5 dB around 5.5 kHz  fills in the hole - clearer vocals, defined guitars (still sits below the mids)
#   +4 dB around 9.4 kHz  ...the rest of the hole
#   -9 dB around 14.5 kHz removes the sharp peak - relaxed, never harsh
#   overall -3 dB         headroom for the boosts, so nothing clips
# "deep" (v80) isn't an EQ curve but one small filter written for this radio -
# tools/native/radio_sound.c says what it does and why.
#
# How: Spotify (raspotify) plays into ALSA's "default" device; this puts that
# chain of LADSPA filters (swh-plugins) in front of the dmix that feeds the
# amp. Your original /etc/asound.conf is saved once as
# /etc/asound.conf.before-eq and "off" puts it back. Safe to run any time.

CONF=${EQ_CONF:-/etc/asound.conf}
BACKUP=${EQ_BACKUP:-/etc/asound.conf.before-eq}
MODE=${1:-natural}
# Optional 2nd value: turn the whole radio down by this many dB (e.g. -8) so
# the top of the knob stays below where the speaker starts breaking up -
# then 100% is the loudest it can play cleanly. 32-bit audio means nothing
# is lost by turning it down here.
TRIM=${2:-0}
# "custom" (from the phone app's sliders):  eq.sh custom BASS MIDS TREBLE LEVEL
#   each in dB, relative to "fuller" (The Good One); LEVEL is the overall trim
CB=${2:-0}; CM=${3:-0}; CT=${4:-0}
[ "$MODE" = custom ] && TRIM=${5:-0}
# "Louder": EQ_LOUD=1/0, else whatever the phone app last saved in settings/loud
LOUD=${EQ_LOUD:-}
if [ -z "$LOUD" ]; then
    LOUD=$(head -c 1 "$(dirname "$0")/../settings/loud" 2>/dev/null)
fi
[ "$LOUD" = 1 ] || LOUD=0
# EQ_QUICK=1 (the phone app): just rewrite the sound settings - no stopping or
# restarting Spotify; the app pauses and resumes the song so they take effect.

# preset: bass boost dB, bass centre Hz, bass width (octaves), high-pass Hz, limiter makeup dB,
#         presence dip dB (negative = cut), dip centre Hz, dip width (octaves), top roll-off Hz (0 = none),
#         limiter ceiling dB (lower = more headroom before the amp clips/crackles),
#         limiter release seconds (longer = smoother, no gritty "pumping" on bass),
#         extra bands: "gain:Hz:octaves ..." (negative gain = cut)
case "$MODE" in
    natural) BOOST=5; CENTRE=110; WIDTH=0.65; HPF=80; MAKEUP=-3; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-1.5; REL=0.8; BANDS="-2:1470:0.5 5:5500:1.4 4:9400:0.6 -9:14500:0.65" ;;
    fuller)  BOOST=7; CENTRE=105; WIDTH=0.7;  HPF=75; MAKEUP=-4; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-1.5; REL=0.8; BANDS="-2:1470:0.5 5:5500:1.4 4:9400:0.6 -9:14500:0.65" ;;
    softer)  BOOST=5; CENTRE=110; WIDTH=0.65; HPF=80; MAKEUP=-3; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-1.5; REL=0.8; BANDS="-2:1470:0.5 3:5500:1.4 2:9400:0.6 -11:14500:0.7" ;;
    latenight) BOOST=3; CENTRE=115; WIDTH=0.65; HPF=90; MAKEUP=-6; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-1.5; REL=0.8; BANDS="-2:1470:0.5 4:5500:1.4 2:9400:0.6 -12:14500:0.7" ;;
    bass)    BOOST=10; CENTRE=95; WIDTH=0.8; HPF=70; MAKEUP=-7; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-1.5; REL=0.8; BANDS="-3:350:0.9 -2:1470:0.5 4:5500:1.4 4:9400:0.6 -9:14500:0.65" ;;
    vocals)  BOOST=4; CENTRE=115; WIDTH=0.65; HPF=85; MAKEUP=-3; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-1.5; REL=0.8; BANDS="-2:400:1.0 -1:1470:0.5 2:2600:1.0 5:5500:1.4 3:9400:0.6 -9:14500:0.65" ;;
    custom)
        BOOST=$(awk -v b="$CB" 'BEGIN { v = 7 + b; if (v < 0) v = 0; if (v > 11) v = 11; printf "%g", v }')
        CENTRE=105; WIDTH=0.7; HPF=75; MAKEUP=-4; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-1.5; REL=0.8
        BANDS="-2:1470:0.5 5:5500:1.4 4:9400:0.6 -9:14500:0.65"
        awk -v m="$CM" 'BEGIN { exit !(m != 0) }' && BANDS="$BANDS $CM:1000:1.6"
        awk -v t="$CT" 'BEGIN { exit !(t != 0) }' && BANDS="$BANDS $CT:7000:1.6"
        # boosts eat headroom - keep the loud end clean
        MAKEUP=$(awk -v m="$MAKEUP" -v b="$CB" 'BEGIN { if (b > 0) m -= b * 0.6; printf "%g", m }') ;;
    deep)    BOOST=0; CENTRE=105; WIDTH=0.7;  HPF=0; MAKEUP=0; DIP=0; DIPHZ=4000; DIPW=1.0; LPF=0; CEIL=-4; REL=0.25; BANDS="" ;;
    off|status) ;;
    *) echo "Use: sudo bash $0 fuller | deep | natural | softer | bass | latenight | vocals | custom B M T L | off | status"; exit 1 ;;
esac

if [ "$MODE" != off ] && [ "$MODE" != status ]; then
    MAKEUP=$(awk -v m="$MAKEUP" -v t="$TRIM" 'BEGIN { printf "%g", m + t }')
fi

COMP=""
LOUDNOTE=""
if [ "$LOUD" = 1 ] && [ "$MODE" != off ] && [ "$MODE" != status ]; then
    BOOST=$(awk -v b="$BOOST" 'BEGIN { v = b - 2; if (v < 0) v = 0; printf "%g", v }')
    HPF=$(awk -v h="$HPF" 'BEGIN { printf "%g", h + 8 }')
    CEIL=-4; REL=0.3
    COMP="0 30 250 -14 3 6 8"      # RMS, attack ms, release ms, threshold dB, ratio, knee dB, makeup dB
    LOUDNOTE=" + louder"
fi
if [ "$MODE" = deep ]; then        # Louder is a setting inside its own filter
    COMP=""; LOUDNOTE=$([ "$LOUD" = 1 ] && echo " + louder")
fi

if [ "$MODE" = status ]; then
    if grep -q "^# radio-eq:" "$CONF" 2>/dev/null; then
        grep "^# radio-eq:" "$CONF" | sed 's/^# radio-eq: /EQ is /'
    else
        echo "EQ is off (stock audio setup)."
    fi
    exit 0
fi

if [ "$(id -u)" != 0 ]; then
    echo "This needs sudo:   sudo bash $0 $MODE"
    exit 1
fi

# Audio before graphics: when the Pi gets busy (the screen redraws, the
# album-art fade), the music player should never be the one kept waiting -
# that's what an underrun click is. Give Spotify's player a higher priority
# and the radio's display program a slightly lower one. Undone by "off".
set_priorities() {
    if [ "$1" = on ]; then
        mkdir -p /etc/systemd/system/raspotify.service.d /etc/systemd/system/woodradio.service.d
        printf '[Service]\nNice=-10\nIOSchedulingClass=best-effort\nIOSchedulingPriority=0\n' \
            > /etc/systemd/system/raspotify.service.d/radio-priority.conf
        printf '[Service]\nNice=5\n' > /etc/systemd/system/woodradio.service.d/radio-priority.conf
    else
        rm -f /etc/systemd/system/raspotify.service.d/radio-priority.conf \
              /etc/systemd/system/woodradio.service.d/radio-priority.conf
    fi
    systemctl daemon-reload 2>/dev/null
}

restart_audio() {
    for s in silence-keepalive raspotify; do
        if systemctl list-unit-files "$s.service" >/dev/null 2>&1 && systemctl restart "$s" 2>/dev/null; then
            echo "  restarted $s"
        fi
    done
}

if [ "$MODE" = off ]; then
    if [ -f "$BACKUP" ]; then
        cp "$BACKUP" "$CONF"
        set_priorities off
        echo "EQ off - your original audio setup is back."
        restart_audio
    else
        echo "EQ was never turned on (no saved original) - nothing to do."
    fi
    exit 0
fi

# the filters (one small Debian package)
LIB=""
for d in /usr/lib/ladspa /usr/lib/arm-linux-gnueabihf/ladspa /usr/local/lib/ladspa; do
    [ -f "$d/single_para_1203.so" ] && LIB=$d && break
done
if [ -z "$LIB" ]; then
    echo "Installing the filters (swh-plugins)..."
    if ! apt-get install -y swh-plugins >/dev/null 2>&1; then
        apt-get update >/dev/null 2>&1
        apt-get install -y swh-plugins >/dev/null || { echo "Couldn't install swh-plugins - is the radio online?"; exit 1; }
    fi
    for d in /usr/lib/ladspa /usr/lib/arm-linux-gnueabihf/ladspa /usr/local/lib/ladspa; do
        [ -f "$d/single_para_1203.so" ] && LIB=$d && break
    done
fi
for f in highpass_iir_1890 lowpass_iir_1891 single_para_1203 fast_lookahead_limiter_1913; do
    if [ ! -f "$LIB/$f.so" ]; then
        echo "Missing filter $f in $LIB - stopping, nothing changed."
        exit 1
    fi
done

if [ "$LOUD" = 1 ] && [ "$MODE" != deep ] && [ ! -f "$LIB/sc4_1882.so" ]; then
    echo "(The compressor for 'Louder' isn't on this radio - leaving Louder off.)"
    LOUD=0; COMP=""; LOUDNOTE=""; CEIL=-1.5; REL=0.8
    BOOST=$(awk -v b="$BOOST" 'BEGIN { printf "%g", b + 2 }'); HPF=$(awk -v h="$HPF" 'BEGIN { printf "%g", h - 8 }')
fi

# "deep" is its own small filter. It has to live in a system folder (Spotify's
# player isn't allowed to look inside /home), and it's tried out - playing into
# nothing, so it can't be heard - before the radio is switched over to it.
DEEPLIB=${EQ_DEEPLIB:-/usr/local/lib/ladspa/radio_sound.so}
NATIVE=$(cd "$(dirname "$0")" && pwd)/native
deep_works() {
    local t ok
    t=$(mktemp)
    cat > "$t" <<T
pcm.nowhere { type null }
pcm.try {
    type plug
    slave.pcm {
        type ladspa
        slave.pcm { type plug slave.pcm "nowhere" }
        channels 2
        path "/usr/local/lib/ladspa"
        plugins [ {
            label radio_deep
            filename "$DEEPLIB"
            policy none
            input.bindings.0 "Input 1"
            input.bindings.1 "Input 2"
            output.bindings.0 "Output 1"
            output.bindings.1 "Output 2"
            input { controls [ 1 58 3 0 0 ] }
        } ]
    }
}
T
    ALSA_CONFIG_PATH=$t timeout 10 aplay -q -D try -t raw -f S16_LE -r 44100 -c 2 -d 1 /dev/zero >/dev/null 2>&1; ok=$?
    rm -f "$t"
    return $ok
}
if [ "$MODE" = deep ]; then
    SRC=${EQ_DEEPSRC:-$NATIVE/radio_sound-armv7l.so}
    mkdir -p "$(dirname "$DEEPLIB")"
    if ! cmp -s "$SRC" "$DEEPLIB" || ! deep_works; then
        install -m 644 "$SRC" "$DEEPLIB"        # (makes a new file - never writes into the one that's playing)
        if ! deep_works; then                   # the ready-made one won't run here: build it on the radio, if it can
            T=$(mktemp -d)
            if ! { command -v gcc >/dev/null && gcc -O2 -fno-math-errno -shared -fPIC -o "$T/r.so" "$NATIVE/radio_sound.c" -lm 2>/dev/null \
                    && install -m 644 "$T/r.so" "$DEEPLIB" && deep_works; }; then
                rm -rf "$T"
                echo "This radio can't run the Deep sound - nothing changed."
                exit 1
            fi
            rm -rf "$T"
        fi
    fi
fi

# save the original once (never overwrite it with an EQ version)
if [ ! -f "$BACKUP" ] && [ -z "$EQ_QUICK" ]; then
    if grep -q "^# radio-eq:" "$CONF" 2>/dev/null; then
        echo "Odd: $CONF already has the EQ but there's no saved original - stopping."
        exit 1
    fi
    cp "$CONF" "$BACKUP"
    echo "Saved your original audio setup as $BACKUP"
fi

# the optional treble stages (only written into the chain when the preset uses them)
TREBLE=""
if [ "$DIP" != 0 ]; then
    TREBLE="$TREBLE
        {
            label singlePara
            filename \"$LIB/single_para_1203.so\"
            input { controls [ $DIP $DIPHZ $DIPW ] }
        }"
fi
if [ "$LPF" != 0 ]; then
    TREBLE="$TREBLE
        {
            label lowpass_iir
            filename \"$LIB/lowpass_iir_1891.so\"
            input { controls [ $LPF 1 ] }
        }"
fi
for b in $BANDS; do
    IFS=: read -r BG BF BW <<< "$b"
    TREBLE="
        {
            label singlePara
            filename \"$LIB/single_para_1203.so\"
            input { controls [ $BG $BF $BW ] }
        }$TREBLE"
done

TDESC=""
[ -n "$BANDS" ] && TDESC=", mids $(echo $BANDS | sed -E 's/:[0-9.]+( |$)/ Hz /g; s/:/ dB at /g')"
[ "$DIP" != 0 ] && TDESC="$TDESC, highs $DIP dB around $DIPHZ Hz"
[ "$LPF" != 0 ] && TDESC="$TDESC, softened above $LPF Hz"

COMPSTAGE=""
MONO=""
if [ -n "$COMP" ]; then
    COMPSTAGE="
        {
            label sc4
            filename \"$LIB/sc4_1882.so\"
            policy none
            input.bindings.0 \"Left input\"
            input.bindings.1 \"Right input\"
            output.bindings.0 \"Left output\"
            output.bindings.1 \"Right output\"
            input { controls [ $COMP ] }
        }"
    # both channels mixed to one before the filters (the amp plays one channel anyway)
    MONO="
    ttable.0.0 0.5
    ttable.1.0 0.5
    ttable.0.1 0.5
    ttable.1.1 0.5"
fi

if [ "$MODE" = deep ]; then
    ABOUT="low bass at everyday volume, stepping back as it gets loud"
    FILTERS="
        {
            label radio_deep
            filename \"$DEEPLIB\"
            policy none
            input.bindings.0 \"Input 1\"
            input.bindings.1 \"Input 2\"
            output.bindings.0 \"Output 1\"
            output.bindings.1 \"Output 2\"
            input { controls [ $LOUD 58 3 0 $TRIM ] }
        }"
else
    ABOUT="bass +$BOOST dB at $CENTRE Hz, high-pass $HPF Hz$TDESC, level ${MAKEUP} dB"
    FILTERS="
        {
            label highpass_iir
            filename \"$LIB/highpass_iir_1890.so\"
            input { controls [ $HPF 2 ] }
        }
        {
            label singlePara
            filename \"$LIB/single_para_1203.so\"
            input { controls [ $BOOST $CENTRE $WIDTH ] }
        }$TREBLE$COMPSTAGE
        {
            label fastLookaheadLimiter
            filename \"$LIB/fast_lookahead_limiter_1913.so\"
            policy none
            input.bindings.0 \"Input 1\"
            input.bindings.1 \"Input 2\"
            output.bindings.0 \"Output 1\"
            output.bindings.1 \"Output 2\"
            input { controls [ $MAKEUP $CEIL $REL ] }
        }"
fi

write_conf() {   # $1 = file, uses $FMT
cat > "$1" <<CONFEOF
# radio-eq: $MODE$LOUDNOTE ($ABOUT)
# Written by ~/woodradio/tools/eq.sh - "sudo bash ~/woodradio/tools/eq.sh off" restores
# the original (saved as $BACKUP).

pcm.dmixed {
    type dmix
    ipc_key 1024
    ipc_perm 0666          # whoever opens the speaker first, the others can still join in
    slave {
        pcm "hw:0,0"
        # a roomier buffer than the default, so a busy moment on the Pi
        # doesn't click (the player also gets priority over the screen - see
        # set_priorities). Kept at ~0.19 s: bigger made the volume knob lag.
        period_size 1024
        buffer_size 8192
        rate 44100
        format $FMT
        channels 2
    }
}

# the EQ's output goes into the same dmix as before
pcm.radio_eq_out {
    type plug
    slave.pcm "dmixed"
}

pcm.radio_eq {
    type ladspa
    slave.pcm "radio_eq_out"
    path "$LIB"
    channels 2
    plugins [$FILTERS
    ]
}

pcm.!default {
    type plug
    slave.pcm "radio_eq"$MONO
}

ctl.!default {
    type hw
    card 0
}
CONFEOF
}

# Switch, then check the new setup actually opens - if it doesn't, put the
# old one straight back. The players are stopped first so the shared mixer is
# really rebuilt (with them running, a test can't tell the difference).
# 32-bit first: the volume knob turns the music down digitally, and at the
# low volumes this radio is played at (12-20%) that left 16-bit music with
# only a handful of bits - heard as a grainy edge on high notes and fades
# (2026-10-12). 32-bit keeps it smooth at any volume. 16-bit is the fallback
# if the amp's driver won't take 32.
if [ -n "$EQ_QUICK" ]; then
    # same audio path as now - only the EQ settings change
    FMT=S16_LE; grep -q "format S32_LE" "$CONF" 2>/dev/null && FMT=S32_LE
    write_conf "$CONF.new"
    chmod 644 "$CONF.new"
    mv -f "$CONF.new" "$CONF"            # in one go, so the player never catches it half written
    echo "EQ $MODE$LOUDNOTE: $ABOUT."
    exit 0
fi
PREV=$(mktemp)
cp "$CONF" "$PREV"
if [ -z "$EQ_SKIP_CHECK" ]; then
    systemctl stop silence-keepalive raspotify 2>/dev/null
fi
OKFMT=""
for FMT in S32_LE S16_LE; do
    write_conf "$CONF"
    chmod 644 "$CONF"
    if [ -n "$EQ_SKIP_CHECK" ] || timeout 10 aplay -q -D default -t raw -f S16_LE -r 44100 -c 2 -d 1 /dev/zero 2>/tmp/radio-eq-check.txt; then
        OKFMT=$FMT
        break
    fi
done
if [ -z "$OKFMT" ]; then
    cp "$PREV" "$CONF"
    rm -f "$PREV"
    echo "The EQ setup didn't open - your audio is back exactly as it was. What ALSA said:"
    cat /tmp/radio-eq-check.txt
    restart_audio
    exit 1
fi
rm -f "$PREV"
echo "EQ $MODE$LOUDNOTE: $ABOUT."

# Spotify needs to be playing through "default" for this to apply
RC=${EQ_RASPOTIFY_CONF:-/etc/raspotify/conf}
if [ -f "$RC" ]; then
    # Full-quality stream: raspotify's default 160 kbps sounds grainy/swishy in the highs.
    if grep -qE '^[[:space:]]*LIBRESPOT_BITRATE=' "$RC"; then
        sed -i -E 's/^[[:space:]]*LIBRESPOT_BITRATE=.*/LIBRESPOT_BITRATE="320"/' "$RC"
    else
        printf '\n# full-quality stream (set by ~/woodradio/tools/eq.sh)\nLIBRESPOT_BITRATE="320"\n' >> "$RC"
    fi
    echo "Spotify stream set to full quality (320 kbps)."
    # player output in 32-bit too, so its volume control keeps full detail
    PFMT=S16; [ "$OKFMT" = S32_LE ] && PFMT=S32
    if grep -qE '^[[:space:]]*LIBRESPOT_FORMAT=' "$RC"; then
        sed -i -E "s/^[[:space:]]*LIBRESPOT_FORMAT=.*/LIBRESPOT_FORMAT=\"$PFMT\"/" "$RC"
    else
        printf '\n# output format (set by ~/woodradio/tools/eq.sh)\nLIBRESPOT_FORMAT="%s"\n' "$PFMT" >> "$RC"
    fi
    echo "Audio path: $( [ "$PFMT" = S32 ] && echo '32-bit (smooth at low volume)' || echo '16-bit (the amp would not take 32)')."
    DEV=$(grep -E '^[[:space:]]*LIBRESPOT_DEVICE=' "$RC" | tail -1 | cut -d= -f2- | tr -d '"'"'"' ')
    if [ -n "$DEV" ] && [ "$DEV" != default ]; then
        echo "NOTE: raspotify is set to play to '$DEV', not 'default' - the EQ won't apply until that's 'default'."
    fi
fi
set_priorities on
echo "Spotify's player now gets priority over the screen (fewer underrun clicks)."
restart_audio

