"""Boot, shutdown and sleep/wake animations."""

from PIL import Image, ImageDraw, ImageFilter
import numpy as np
import random
import math
import datetime
import time

from radio.display import downsample, HEIGHT, SCALE, SH, SW, WIDTH
import radio.display as _display
from radio.face import (_logo_resize_cache, draw_compass_gauge_layer, draw_logo, face_palette,
    get_logo_mask, render_frame)
import themes
from radio import dial
from radio.gfx import (ease_out_back, fonts, LOGO_BIG_WIDTH, LOGO_HOME_CY, LOGO_HOME_WIDTH,
    NeedlePhysics, smoothstep)

# ======================================================================
# Build a demo sequence: idle day gauge (needle alive) -> minute changes
# (digit roll) -> day fades to night (gauge dissolves, clock stays)
# ======================================================================


# ======================================================================
# Boot sequence - respects whichever mode (day/night) is actually
# time-appropriate, staged reveal like old equipment warming up
# ======================================================================

# NOTE: boot_frame() and shutdown_frame() used to live here - full-canvas
# renderers that rebuilt every element at a different alpha on each frame.
# They were replaced by the motion-based sequences further down (travelling
# logo, one-cut clear, live needle sweep), because a full-screen crossfade
# changes every pixel and so costs a whole ~307KB SPI write per frame - about
# 10fps at this panel's 24MHz ceiling no matter how fast the render is. That
# is what made the old fades look like a slideshow.


SEQUENCE_MAX_FPS = 40.0     # the sequences never draw faster than this (no point, just heat)
_last_show = [0.0]


def show_frame(frame):
    """The display write, paced: on a cheap frame (only the needle's rows
    changed) the loops here would otherwise spin flat out."""
    gap = 1.0 / SEQUENCE_MAX_FPS - (time.time() - _last_show[0])
    if gap > 0:
        time.sleep(gap)
    _display.show_frame(frame)
    _last_show[0] = time.time()


def crt_collapse_frame(progress):
    """progress: 0.0 -> 1.0. A thin bright horizontal line collapses down
    to a dot, then fades to black - the classic tube power-off look."""
    img = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    draw = ImageDraw.Draw(img)

    if progress < 0.55:
        # Vertical collapse: full-width line shrinking in height
        line_progress = progress / 0.55
        line_height = max(1, int(6 * (1 - line_progress) ** 2) + 1)
        cy = HEIGHT / 2
        brightness = int(255 * (1 - line_progress * 0.3))
        draw.rectangle([0, cy - line_height / 2, WIDTH, cy + line_height / 2],
                       fill=(brightness, brightness, brightness))
    elif progress < 0.8:
        # Horizontal collapse: line shrinking to a small bright dot at center
        dot_progress = (progress - 0.55) / 0.25
        line_w = max(2, int(WIDTH * (1 - dot_progress) ** 2))
        cy = HEIGHT / 2
        cx = WIDTH / 2
        draw.rectangle([cx - line_w / 2, cy - 1, cx + line_w / 2, cy + 1], fill=(255, 255, 255))
    else:
        # Final dot fading out
        fade_progress = (progress - 0.8) / 0.2
        alpha = max(0, 1.0 - fade_progress)
        r = max(0, 3 * (1 - fade_progress))
        cx, cy = WIDTH / 2, HEIGHT / 2
        if r > 0.3:
            brightness = int(255 * alpha)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(brightness, brightness, brightness))

    return img


# Sweeps use a much softer spring than the live needle so they settle slowly
# and deliberately. stiffness scales damping by sqrt() internally, so the
# overshoot character is unchanged - it just takes longer to get there.
SWEEP_STIFFNESS = 0.30


NEEDLE_BOOT_OFFSET = 10.0  # degrees short of the real reading the needle parks at pre-sweep


def _settled_frame(night_mode, temp_value, with_gauge=True, connected=True):
    """The fully-settled clock face - the end state of boot / start state of
    shutdown. Built once per sequence instead of re-rendered every frame.

    with_gauge=False leaves the temperature gauge out entirely, giving a
    reusable base that the boot needle sweep can composite a freshly-drawn
    gauge onto without paying for a whole re-render each frame."""
    _now = datetime.datetime.now()
    return render_frame(
        0.0,
        1.0 if night_mode else 0.0,
        1.0 if with_gauge else 0.0,
        temp_value,
        1.0,
        0.0,
        new_minute=_now.strftime("%M"),
        hour_str=_now.strftime("%I").lstrip("0") or "12",
        connected=connected,
    )


def _needle_frame(base_final, needle_value, night_mode):
    """Composite the gauge at a given needle value onto an already-finished
    480x320 frame.

    The gauge is drawn at supersampled scale like everywhere else, but only
    its own band gets downsampled here rather than the whole canvas - a full
    re-render is ~106ms (mostly the full-frame resize), which would cap the
    sweep at well under 10fps. Doing just the band keeps it in the ~30ms
    range, and since only the needle's rows change, show_frame's dirty-row
    diffing makes the write almost free."""
    if dial.ready():
        return dial.draw_gauge(base_final.copy(), needle_value, night_mode)
    pal = face_palette()
    gauge_layer, gauge_dy = draw_compass_gauge_layer(
        SW / 2, SH / 2 + 100 * SCALE, 900 * SCALE, needle_value,
        20 * SCALE, fonts["scale_label"],
        pal["cream_dim"] if night_mode else pal["ink_dim"],
        pal["cream_dim"] if night_mode else pal["ink_dim"],
        (SW, SH), night_mode=night_mode, needle_energy=0.0,
        label_halo=pal["halo_night"] if night_mode else pal["halo_day"])

    band = downsample(gauge_layer, (WIDTH, max(1, gauge_layer.height // SCALE)))
    frame = base_final.copy()
    frame.paste(band, (0, int(gauge_dy // SCALE)), band)
    name, at = _name_mask()                              # a holiday's needle stands behind the name, here as on the face
    frame.paste(base_final.crop(at + (at[0] + name.width, at[1] + name.height)), at, name)
    return frame


_name = []


def _name_mask():
    """The name's lettering where it sits on the face: (mask, its corner)."""
    if not _name:
        w = LOGO_HOME_WIDTH
        _name.append((get_logo_mask().resize((w, _logo_height_for(w)), Image.LANCZOS), (int(WIDTH / 2 - w / 2), int(_logo_home_top()))))
    return _name[0]


def _logo_height_for(width):
    mask = get_logo_mask()
    return int(width * (mask.height / mask.width))


def _logo_home_top():
    """Top edge of the logo in its home spot on the face (the face draws it
    centred on LOGO_HOME_CY)."""
    return _logo_top_for_centre(LOGO_HOME_WIDTH, LOGO_HOME_CY)


def _logo_top_for_centre(width, centre_y):
    """draw_logo() treats its y argument as the logo's TOP edge, not its
    middle - so putting the logo on the screen's vertical centre means
    offsetting by half its height, or it sits low."""
    return centre_y - _logo_height_for(width) / 2.0


def draw_logo_shine(canvas, center_x, top_y, width, progress, brightness_mult=1.0):
    """Sweep a soft highlight across the logo, clipped to the lettering.

    progress runs 0..1 as the band travels from one side to the other;
    values outside that range draw nothing. The band is built at the logo's
    own size rather than the full canvas, so it costs almost nothing and
    only dirties the rows the logo occupies. brightness_mult defaults to
    1.0 (every existing caller is unaffected) - the boot sequence varies it
    slightly boot to boot so the highlight never looks like the same canned
    clip playing back."""
    if progress is None or progress < 0.0 or progress > 1.0:
        return
    mask = get_logo_mask()
    height = _logo_height_for(width)
    cached = _logo_resize_cache.get(width)
    if cached is None:
        cached = mask.resize((width, height), Image.LANCZOS)
        _logo_resize_cache[width] = cached

    w, h = cached.size
    xs = np.arange(w, dtype=np.float32)[None, :]
    ys = np.arange(h, dtype=np.float32)[:, None]
    # Diagonal sweep: shear the band so it leans, like light crossing a
    # raised surface, instead of a flat vertical wipe.
    skew = 0.6
    d = (xs + ys * skew) / float(w + h * skew)
    # Travel a bit beyond both edges so the highlight enters and leaves
    # cleanly rather than popping into existence mid-logo.
    centre = -0.15 + progress * 1.3
    band = np.exp(-((d - centre) ** 2) / (2.0 * 0.07 ** 2))

    letter_alpha = np.asarray(cached, dtype=np.float32) / 255.0
    shine_alpha = (band * letter_alpha * 200.0 * brightness_mult).clip(0, 255).astype(np.uint8)

    overlay = Image.new("RGBA", (w, h), (255, 250, 235, 0))
    overlay.putalpha(Image.fromarray(shine_alpha, mode="L"))
    canvas.paste(overlay, (int(center_x - w / 2), int(top_y)), overlay)


# ----------------------------------------------------------------------
# Timing knobs for the two sequences (seconds)
# ----------------------------------------------------------------------
BOOT_WARM_SECONDS = 0.85        # big logo warms up like a tube
BOOT_SHINE_SECONDS = 1.0        # highlight sweeps the big logo
BOOT_SNAP_SECONDS = 0.42        # logo drops into its home spot (was a 1.15s drag)
SHUT_NEEDLE_DROP_SECONDS = 0.8  # needle falls like a meter losing power
NEEDLE_DROP_DEGREES = 28.0      # how far it falls
SHUT_SHINE_SECONDS = 0.9        # one last highlight across the small logo
SHUT_COOL_SECONDS = 0.9         # logo fades out like a filament cooling

# The dial lamp coming on / going out. This panel repaints top to bottom
# over SPI at about a tenth of a second for the whole screen, so anything
# that changes every pixel at once (a flash, a fade, a flicker) shows up as
# a band scrolling down the glass - one per step. So the lamp never does
# that: the light pours DOWN the dial behind a soft, warm edge onto the logo
# (and at shutdown the dark comes down the same way, leaving the logo the
# last thing lit). Only the rows around that edge change each frame, and
# it travels the same way the panel paints, so it stays smooth and clean.
#
# Each theme picks a style with LAMP = "...":
#   seconds  how long the edge takes to cross the screen
#   path     (time 0..1, how far down 0..1) keyframes - stutters, fall-backs
#   edge     colour of the warmth riding on the edge, and glow its strength
#   flicker  how much that warmth wavers (Halloween's bulb that won't catch)
LAMP_SOFT_PX = 64                 # height of the soft edge between dark and lit
# Which boot to use:
#   "ignition" - the logo lights like a neon sign (a spark runs along the
#                lettering, each letter catching with a flicker), the face
#                snaps on, and the needle finds its way to the reading, ON AIR
#                lighting as it gets there. Shutdown: ON AIR flickers off,
#                the face snaps off, the logo sputters out letter by letter.
#                Everything big happens in the logo, gauge and ON AIR - the
#                parts of the screen this panel can redraw quickly.
#   "classic"  - the dial lamp stutters on behind the logo, every face alike
#   "themed"   - each theme's own lamp style (below) and its own little touch
# The other two stay fully in place, so switching back is one word.
BOOT_STYLE = "ignition"
# classic: (brightness, hold seconds) steps for the whole face
CLASSIC_ON = ((0.32, 0.07), (0.14, 0.06), (0.62, 0.08), (0.50, 0.05), (0.88, 0.07), (1.0, 0.0))
CLASSIC_OFF = ((0.70, 0.06), (0.82, 0.05), (0.35, 0.07), (0.45, 0.05), (0.12, 0.07), (0.0, 0.0))
LAMP_STYLES = {
    "classic": dict(kind="steps", on=CLASSIC_ON, off=CLASSIC_OFF),
    # the plain face and the gentle themes: an old dial lamp easing on
    "soft": dict(seconds=0.8, path=((0, 0), (1, 1)), edge=(255, 206, 140), glow=0.22, flicker=0.0),
    # Halloween: a bulb that really doesn't want to catch - it creeps on,
    # slips back, hangs there wavering, then finally comes on
    "eerie": dict(seconds=1.4, path=((0, 0), (0.22, 0.42), (0.32, 0.24), (0.5, 0.26), (0.68, 0.66),
                                     (0.76, 0.54), (0.84, 0.58), (1, 1)),
                  edge=(255, 140, 50), glow=0.42, flicker=0.65),
    # Christmas: warm gold, with a few glints riding the edge
    "twinkle": dict(seconds=0.9, path=((0, 0), (1, 1)), edge=(255, 222, 140), glow=0.3, flicker=0.0,
                    sparkle=True),
    # Flyers game day: a red goal-light edge that surges, drops back, surges again
    "goal": dict(seconds=0.8, path=((0, 0), (0.28, 0.72), (0.46, 0.34), (0.72, 1), (1, 1)),
                 edge=(255, 46, 30), glow=0.5, flicker=0.0),
    # the 4th and birthdays: quick, with a bright warm-white edge
    "pop": dict(seconds=0.5, path=((0, 0), (1, 1)), edge=(255, 246, 226), glow=0.5, flicker=0.0),
}
# The plain face's own touch: as the lamp comes up the needle kicks past the
# reading and settles back (like a meter twitching when the set gets power),
# and the corner flips from OFF AIR to ON AIR with a flicker - the radio
# going on air.
PLAIN_KICK_SPEED = 160.0          # the needle's initial jolt (deg/s) - ~7 degrees past the reading
PLAIN_TOUCH_SECONDS = 1.6
ON_AIR_CATCH = ((0.85, True), (0.93, False), (1.01, True), (1.13, False), (1.24, True))   # (seconds in, lit?)
BOOT_TOUCH_DEFAULT_SECONDS = 1.0   # how long boot keeps drawing a theme's touch before
                                   # handing it to the main loop (which carries it on)


def _theme_bits():
    """(lamp style, the theme module or None, themed boot?) for whatever look is showing."""
    theme = themes.look_theme()
    if BOOT_STYLE != "themed":
        return LAMP_STYLES["classic"], theme, False
    style = LAMP_STYLES.get(getattr(theme, "LAMP", None)) or LAMP_STYLES["soft"]
    return style, theme, True


FILAMENT_COOL = (255, 110, 36)  # the colour a glowing logo drifts to as it dies


def _ease_out_cubic(x):
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _logo_only(night_mode, color, width=None, top=None, alpha=1.0):
    f = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    width = LOGO_HOME_WIDTH if width is None else width
    top = _logo_home_top() if top is None else top
    draw_logo(f, WIDTH / 2, top, width, color, night_mode, alpha_mult=alpha)
    return f


def _lamp_path(path, u):
    """How far up the lit edge is (0..1) at time u (0..1), eased between keyframes."""
    u = max(0.0, min(1.0, u))
    for (t0, v0), (t1, v1) in zip(path, path[1:]):
        if u <= t1:
            k = 0.0 if t1 <= t0 else (u - t0) / (t1 - t0)
            return v0 + (v1 - v0) * smoothstep(0, 1, k)
    return path[-1][1]


_lamp_masks = {}


def _lamp_masks_for(soft):
    """(the top->bottom gradient across the edge band, the warmth riding on it)."""
    if soft not in _lamp_masks:
        ramp = np.linspace(0.0, 1.0, soft, dtype=np.float32)
        band = np.repeat(((1.0 - ramp) * 255).astype(np.uint8)[:, None], WIDTH, axis=1)
        glow = np.exp(-((ramp - 0.55) ** 2) / (2 * 0.24 ** 2))
        glow = np.repeat((glow * 255).astype(np.uint8)[:, None], WIDTH, axis=1)
        _lamp_masks[soft] = (Image.fromarray(band, "L"), glow)
    return _lamp_masks[soft]


def _lamp(dark, lit, style, on=True):
    """The lamp coming on (the light pours down the dial) or going out (the
    dark comes down over it, the logo last). See LAMP_STYLES for why it's a
    moving edge rather than a flash, and why it always travels downward."""
    if style.get("kind") == "steps":
        # the classic lamp: the whole face steps up (or down) with a couple
        # of stutters
        for level, hold in style["on" if on else "off"]:
            show_frame(dark if level <= 0.0 else lit if level >= 1.0 else Image.blend(dark, lit, level))
            if hold:
                time.sleep(hold)
        return
    soft = LAMP_SOFT_PX
    band_mask, glow_profile = _lamp_masks_for(soft)
    top_img, bottom_img = (lit, dark) if on else (dark, lit)
    edge_col = style.get("edge", (255, 206, 140))
    glow_k = style.get("glow", 0.25)
    flicker = style.get("flicker", 0.0)
    sparkle = style.get("sparkle", False)
    seconds = style.get("seconds", 0.8)
    path = style.get("path", ((0, 0), (1, 1)))
    rng = random.Random()
    start = time.time()
    while True:
        u = (time.time() - start) / seconds
        if u >= 1.0:
            break
        pos = _lamp_path(path, u)
        edge_y = int(round(-soft + pos * (HEIGHT + soft)))     # top of the soft band
        f = bottom_img.copy()
        if edge_y > 0:
            f.paste(top_img.crop((0, 0, WIDTH, edge_y)), (0, 0))
        b0, b1 = max(0, edge_y), min(HEIGHT, edge_y + soft)
        if b1 > b0:
            m0 = b0 - edge_y
            mask = band_mask.crop((0, m0, WIDTH, m0 + (b1 - b0)))
            band = Image.composite(top_img.crop((0, b0, WIDTH, b1)), bottom_img.crop((0, b0, WIDTH, b1)), mask)
            k = glow_k * (1.0 - flicker * rng.random())
            if k > 0.02:
                g = Image.fromarray((glow_profile[m0:m0 + (b1 - b0)] * k).astype(np.uint8), "L")
                band.paste(Image.new("RGB", band.size, edge_col), (0, 0), g)
            if sparkle:
                d = ImageDraw.Draw(band)
                for _ in range(4):
                    x = rng.uniform(8, WIDTH - 8)
                    y = soft * 0.55 - m0 + rng.uniform(-6, 6)
                    if 0 <= y < band.height:
                        r = rng.uniform(1.0, 2.0)
                        d.line([(x - r * 2, y), (x + r * 2, y)], fill=(255, 246, 210))
                        d.line([(x, y - r * 2), (x, y + r * 2)], fill=(255, 246, 210))
            f.paste(band, (0, b0))
        show_frame(f)
    show_frame(lit if on else dark)


def _with_decor(frame, decor, night_mode, t, dt):
    """Draw a theme's own pieces (bulb string, boat, animations) over a frame."""
    if decor is None:
        return frame
    f = frame.copy()
    try:
        decor.draw(f, night_mode, t, dt)
    except Exception as e:
        print(f"Theme drawing skipped during the sequence: {e}")
        return frame
    return f


def _run_for(duration, fn):
    start = time.time()
    while True:
        elapsed = time.time() - start
        if elapsed >= duration:
            break
        fn(elapsed / duration, elapsed)


# ----------------------------------------------------------------------
# "ignition" - neon logo, a snap, and a startup sweep
# ----------------------------------------------------------------------
IGNITE_SECONDS = 1.15           # the spark's run along the big logo
IGNITE_TUBE = 0.10              # how bright the unlit "tube" shows before it catches
IGNITE_SHINE_SECONDS = 0.8      # the shine across the lit logo
NEON_SEGMENTS = 9               # the lettering catches in this many pieces
CATCH = ((0.00, 1.0), (0.04, 0.22), (0.08, 1.0), (0.13, 0.35), (0.17, 1.0))   # a piece catching: (seconds in, level)
SPUTTER = ((0.00, 0.30), (0.05, 1.0), (0.09, 0.18), (0.14, 0.75), (0.19, IGNITE_TUBE))  # a piece going out
POWER_FLASH_SECONDS = 0.35      # the warm burst round the logo as the face snaps on
# The needle finding the reading when the radio starts or wakes. It used to run
# 30 degrees past and back like a car's dash at the turn of a key, over a hundred
# degrees a second; this is the pace it moves at when the temperature changes.
FIND_FROM = 8.0                 # degrees short of the reading it starts
FIND_EASE_SECONDS = 1.0         # easing away from there and up to it...
FIND_STIFFNESS = 0.75           # ...then settling like a real meter: a hair past,
FIND_DAMPING = 0.82             #    and back
FIND_NEAR = 0.8                 # this close to the reading, ON AIR starts to catch
FIND_LONGEST = 4.5              # seconds, whatever happens
ON_AIR_FLICKER = ((0.0, True), (0.06, False), (0.11, True), (0.19, False), (0.25, True))
OFF_AIR_FLICKER = ((0.0, False), (0.07, True), (0.12, False), (0.2, True), (0.27, False))
SPUTTER_GAP = 0.09              # between one piece going out and the next (right to left)

_neon_cache = {}


def _neon_geometry(width):
    """The logo at `width` as a 0..1 array, where the lettering sits in each
    column (for the spark to ride), its left/right ends, and the pieces it
    catches in."""
    if width in _neon_cache:
        return _neon_cache[width]
    mask = get_logo_mask()
    h = _logo_height_for(width)
    m = _logo_resize_cache.get(width)
    if m is None:
        m = mask.resize((width, h), Image.LANCZOS)
        _logo_resize_cache[width] = m
    a = np.asarray(m, dtype=np.float32) / 255.0
    col = a.sum(axis=0)
    ys = np.arange(a.shape[0], dtype=np.float32)[:, None]
    cy = (a * ys).sum(axis=0) / np.maximum(col, 1e-3)
    filled = np.flatnonzero(col > 0.5)
    x0, x1 = (int(filled[0]), int(filled[-1])) if filled.size else (0, width - 1)
    known = col > 0.5
    if known.any():
        cy = np.interp(np.arange(width), np.flatnonzero(known), cy[known])
    edges = np.linspace(x0, x1 + 1, NEON_SEGMENTS + 1).astype(int)
    seg_of = np.clip(np.searchsorted(edges, np.arange(width), side="right") - 1, 0, NEON_SEGMENTS - 1)
    _neon_cache[width] = (a, cy, x0, x1, edges, seg_of)
    return _neon_cache[width]


def _pattern(steps, e):
    level = steps[0][1]
    for at, v in steps:
        if e >= at:
            level = v
    return level


_spark_sprite = {}


def _spark(r=13):
    if r not in _spark_sprite:
        size = r * 2 + 1
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        d = np.sqrt((xx - r) ** 2 + (yy - r) ** 2) / r
        a = np.clip(1.0 - d, 0, 1) ** 2.2
        im = Image.new("RGBA", (size, size), (255, 244, 214, 0))
        im.putalpha(Image.fromarray((a * 255).astype(np.uint8), "L"))
        _spark_sprite[r] = im
    return _spark_sprite[r]


def _draw_neon_logo(canvas, top, width, color, colmult):
    """The logo with each column at its own brightness (0..1+), glowing like
    a neon tube - on black, so it glows by day as well as by night."""
    a, cy, x0, x1, edges, seg_of = _neon_geometry(width)
    lvl = np.clip(colmult, 0.0, 1.4)
    alpha = np.clip(a * np.minimum(lvl, 1.0)[None, :] * 255.0, 0, 255).astype(np.uint8)
    hot = np.clip(lvl - 1.0, 0.0, 0.4) / 0.4                                  # past 1.0 = white-hot
    col = np.empty(a.shape + (3,), dtype=np.float32)
    for k in range(3):
        col[:, :, k] = color[k] + (255 - color[k]) * hot[None, :] * 0.75
    rgba = np.dstack([col.astype(np.uint8), alpha])
    logo = Image.fromarray(rgba, "RGBA")
    pad = 12
    tile = Image.new("RGBA", (logo.width + pad * 2, logo.height + pad * 2), (0, 0, 0, 0))
    tile.paste(logo, (pad, pad), logo)
    glow = tile.filter(ImageFilter.GaussianBlur(4))
    glow.putalpha(glow.split()[3].point(lambda v: min(255, int(v * 1.7))))
    x = int(WIDTH / 2 - width / 2)
    canvas.paste(glow, (x - pad, int(top) - pad), glow)
    canvas.paste(logo, (x, int(top)), logo)


def _ignite_logo(top, width, color, seconds):
    """Black screen: the unlit tube shows faintly, then a spark runs along the
    lettering and each piece catches with a flicker behind it."""
    a, cy, x0, x1, edges, seg_of = _neon_geometry(width)
    black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    rng = random.Random()
    lx = int(WIDTH / 2 - width / 2)
    cols = np.arange(width)
    start = time.time()
    run0, run1 = 0.18, seconds - 0.12                                    # when the spark sets off / arrives
    passed = [None] * NEON_SEGMENTS
    while True:
        e = time.time() - start
        if e >= seconds:
            break
        u = smoothstep(0, 1, (e - run0) / (run1 - run0)) if e > run0 else 0.0
        front = x0 - 8 + u * (x1 - x0 + 16)
        mult = np.full(width, IGNITE_TUBE * min(1.0, e / 0.15), dtype=np.float32)
        for k in range(NEON_SEGMENTS):
            if passed[k] is None and front >= edges[k]:
                passed[k] = e
            if passed[k] is not None:
                seg = (seg_of == k) & (cols <= front)
                mult[seg] = _pattern(CATCH, e - passed[k])
        near = (cols > front - 7) & (cols <= front)
        mult[near] = 1.35                                                # white-hot right behind the spark
        f = black.copy()
        _draw_neon_logo(f, top, width, color, mult)
        if run0 < e < run1 + 0.04:
            fx = int(round(min(max(front, x0), x1)))
            sx, sy = lx + fx, top + float(cy[fx])
            sp = _spark()
            f.paste(sp, (int(sx - sp.width / 2), int(sy - sp.height / 2)), sp)
            d = ImageDraw.Draw(f)
            for _ in range(5):                                           # crackle off the spark
                ang = rng.uniform(math.pi * 0.55, math.pi * 1.45)
                dist = rng.uniform(3, 11)
                px, py = sx + math.cos(ang) * dist, sy + math.sin(ang) * dist * 0.8 + rng.uniform(0, 3)
                d.point([(px, py), (px + 1, py)], fill=(255, 236, 190))
        show_frame(f)
    full = black.copy()
    _draw_neon_logo(full, top, width, color, np.ones(width, dtype=np.float32))
    show_frame(full)


def _sputter_logo(top, width, color):
    """The logo goes out like neon: piece by piece from the right, each one
    sputtering, then the dim tube left behind fades away."""
    a, cy, x0, x1, edges, seg_of = _neon_geometry(width)
    black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    order = list(range(NEON_SEGMENTS - 1, -1, -1))
    t_end = 0.08 + SPUTTER_GAP * NEON_SEGMENTS + SPUTTER[-1][0]
    fade = 0.45
    start = time.time()
    while True:
        e = time.time() - start
        if e >= t_end + fade:
            break
        mult = np.ones(width, dtype=np.float32)
        for i, k in enumerate(order):
            t0 = 0.08 + i * SPUTTER_GAP
            if e >= t0:
                mult[seg_of == k] = _pattern(SPUTTER, e - t0)
        if e > t_end:
            mult = np.minimum(mult, IGNITE_TUBE * (1.0 - (e - t_end) / fade))
        f = black.copy()
        _draw_neon_logo(f, top, width, color, mult)
        show_frame(f)
    show_frame(black)


def _find_reading(base_off, base_on, start_value, target, night_mode, decor):
    """The needle finds its way to the reading: it eases off its rest, glides
    up, drifts a hair past and settles - and ON AIR catches as it arrives.
    Timed by the clock, so it takes as long on a busy face as on a quiet one."""
    phys = NeedlePhysics(start_value)
    t0 = last = time.time()
    on_air_at = None
    value = start_value
    while True:
        now = time.time()
        e, dt, last = now - t0, min(now - last, 0.12), now
        heading = start_value + (target - start_value) * smoothstep(0, 1, e / FIND_EASE_SECONDS)
        if dt > 0:
            value = phys.step(heading, dt, stiffness=FIND_STIFFNESS, damping_mult=FIND_DAMPING)
        if on_air_at is None and (abs(value - target) < FIND_NEAR or e > FIND_EASE_SECONDS * 2.5):
            on_air_at = now
        lit_on = on_air_at is not None and _pattern(ON_AIR_FLICKER, now - on_air_at)
        face = base_on if lit_on else base_off
        show_frame(_with_decor(_needle_frame(face, value, night_mode), decor, night_mode, now, dt))
        if on_air_at is not None and now - on_air_at > ON_AIR_FLICKER[-1][0] + 0.02:
            if abs(value - target) < 0.05 and abs(phys.velocity) < 0.25 or e > FIND_LONGEST:
                break


def _play_boot_ignition(night_mode, target_temp, decor):
    pal = face_palette()
    logo_color = pal["logo_night"] if night_mode else pal["logo_day"]
    black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    big_top = _logo_top_for_centre(LOGO_BIG_WIDTH, HEIGHT // 2)
    start_value = target_temp - FIND_FROM
    # the face (OFF AIR, then ON AIR) built up front, on the black screen
    base_off = _settled_frame(night_mode, start_value, with_gauge=False, connected=False)
    base_on = _settled_frame(night_mode, start_value, with_gauge=False, connected=True)
    _neon_geometry(LOGO_BIG_WIDTH)

    # 1. the neon logo lights
    _ignite_logo(big_top, LOGO_BIG_WIDTH, logo_color, IGNITE_SECONDS)

    # 2. the shine
    shine_brightness = random.uniform(0.85, 1.12)

    def _shine(p, elapsed):
        f = black.copy()
        _draw_neon_logo(f, big_top, LOGO_BIG_WIDTH, logo_color, np.ones(LOGO_BIG_WIDTH, dtype=np.float32))
        draw_logo_shine(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, smoothstep(0, 1, p),
                        brightness_mult=shine_brightness)
        show_frame(f)
    _run_for(IGNITE_SHINE_SECONDS * random.uniform(0.92, 1.08), _shine)

    # 3. snap down to its spot
    home_top = _logo_home_top()

    def _snap(p, elapsed):
        e = ease_out_back(p, overshoot=0.9)
        width = int(LOGO_BIG_WIDTH + (LOGO_HOME_WIDTH - LOGO_BIG_WIDTH) * e)
        top = big_top + (home_top - big_top) * e
        f = black.copy()
        draw_logo(f, WIDTH / 2, top, width, logo_color, night_mode)
        show_frame(f)
    _run_for(BOOT_SNAP_SECONDS, _snap)
    show_frame(_logo_only(night_mode, logo_color))
    time.sleep(0.1)

    # 4. power on: the face snaps on in one go, with a warm burst round the
    #    logo - and the theme's own touch starts right then (the bulbs
    #    lighting one by one, the bats, the flyover...). It only moves small
    #    parts of the screen, so it's fine on this panel, and the main loop
    #    carries it on after the boot (same Decor object).
    theme = themes.look_theme()
    touch = getattr(theme, "boot_touch", None) if decor is not None else None
    if touch is not None:
        try:
            touch(decor, time.time(), night_mode)
        except Exception as e:
            print(f"Theme boot touch skipped: {e}")
    touch_start = time.time()
    hold = getattr(theme, "BOOT_TOUCH_SECONDS", BOOT_TOUCH_DEFAULT_SECONDS) if touch else 0.0
    lit_base = _needle_frame(base_off, start_value, night_mode)
    lit = _with_decor(lit_base, decor, night_mode, time.time(), 0.0)
    show_frame(lit)
    lw = LOGO_HOME_WIDTH + 60
    lh = _logo_height_for(LOGO_HOME_WIDTH) + 40
    burst = _radial_burst(lw, lh, (255, 214, 150))
    t0 = last = time.time()
    while time.time() - t0 < POWER_FLASH_SECONDS:
        now = time.time()
        dt, last = now - last, now
        k = 1.0 - (now - t0) / POWER_FLASH_SECONDS
        f = _with_decor(lit_base, decor, night_mode, now, dt)
        b = burst.copy()
        b.putalpha(b.split()[3].point(lambda v, k=k: int(v * k)))
        f.paste(b, (int(WIDTH / 2 - lw / 2), int(home_top + _logo_height_for(LOGO_HOME_WIDTH) / 2 - lh / 2)), b)
        show_frame(f)

    # 5. the needle finds the reading, ON AIR catching as it gets there (the touch plays on)
    _find_reading(base_off, base_on, start_value, target_temp, night_mode, decor)
    # if the touch is still mid-way, let it finish its moment before the loop takes over
    last = time.time()
    while decor is not None and time.time() - touch_start < hold:
        now = time.time()
        dt, last = now - last, now
        show_frame(_with_decor(_needle_frame(base_on, target_temp, night_mode), decor, night_mode, now, dt))
    if decor is None:
        show_frame(_settled_frame(night_mode, target_temp))
    print("Boot sequence complete.")


def _radial_burst(w, h, color):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    a = np.clip(1.0 - d, 0, 1) ** 1.6 * 150
    im = Image.new("RGBA", (w, h), color + (0,))
    im.putalpha(Image.fromarray(a.astype(np.uint8), "L"))
    return im


def _play_shutdown_ignition(night_mode, starting_temp, decor):
    pal = face_palette()
    logo_color = pal["logo_night"] if night_mode else pal["logo_day"]
    base_on = _settled_frame(night_mode, starting_temp, with_gauge=False, connected=True)
    base_off = _settled_frame(night_mode, starting_temp, with_gauge=False, connected=False)
    _neon_geometry(LOGO_HOME_WIDTH)

    # 1. the needle drops; ON AIR flickers off as it goes
    rest = starting_temp - NEEDLE_DROP_DEGREES
    drop = NeedlePhysics(starting_temp)
    value = starting_temp
    start = last = time.time()
    while time.time() - start < max(SHUT_NEEDLE_DROP_SECONDS, OFF_AIR_FLICKER[-1][0] + 0.05):
        now = time.time()
        dt, last = now - last, now
        value = drop.step(rest, 0.045, stiffness=1.1, damping_mult=0.75)
        face = base_on if _pattern(OFF_AIR_FLICKER, now - start) else base_off
        show_frame(_with_decor(_needle_frame(face, value, night_mode), decor, night_mode, now, dt))
    time.sleep(0.12)

    # 2. the face snaps off, leaving the logo
    home_top = _logo_home_top()
    alone = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    _draw_neon_logo(alone, home_top, LOGO_HOME_WIDTH, logo_color, np.ones(LOGO_HOME_WIDTH, dtype=np.float32))
    show_frame(alone)
    time.sleep(0.15)

    # 3. one last shine
    def _shine(p, elapsed):
        f = alone.copy()
        draw_logo_shine(f, WIDTH / 2, home_top, LOGO_HOME_WIDTH, smoothstep(0, 1, p))
        show_frame(f)
    _run_for(SHUT_SHINE_SECONDS, _shine)

    # 4. it sputters out like neon, piece by piece
    _sputter_logo(home_top, LOGO_HOME_WIDTH, logo_color)
    print("Shutdown sequence complete.")


def play_boot_sequence(fonts_dict, night_mode, target_temp, decor=None):
    """Big logo warms up and shines, snaps down into its home spot, the dial
    lamp comes on behind it in the theme's own way, the theme does its one
    little touch, and the needle catches up to the reading.

    `decor` is the main loop's own Decor for the theme that's showing, so an
    animation the touch starts simply carries on once the loop takes over."""
    print("Playing boot sequence...")
    if BOOT_STYLE == "ignition":
        return _play_boot_ignition(night_mode, target_temp, decor)
    style, theme, themed = _theme_bits()
    # Build the face (and warm the theme's sprite caches) up front, on the
    # black screen, so nothing stalls mid-animation the first time a theme's
    # art is drawn after power-up.
    boot_start_value = target_temp - NEEDLE_BOOT_OFFSET
    plain = themed and theme is None
    base_on = _settled_frame(night_mode, boot_start_value, with_gauge=False)
    # the plain face comes up OFF AIR and goes on air during its touch
    base = _settled_frame(night_mode, boot_start_value, with_gauge=False, connected=False) if plain else base_on
    lit = _needle_frame(base, boot_start_value, night_mode)
    _with_decor(lit, decor, night_mode, time.time(), 0.0)
    pal = face_palette()
    logo_color = pal["logo_night"] if night_mode else pal["logo_day"]
    black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    big_top = _logo_top_for_centre(LOGO_BIG_WIDTH, HEIGHT // 2)

    # 1. Warm-up: the big logo comes on like a tube - a ramp with a few
    #    decaying flickers riding on it.
    def _warm(p, elapsed):
        base_p = smoothstep(0, 1, p)
        flicker = (1.0 - p) * (0.16 * math.sin(elapsed * 41) + 0.08 * math.sin(elapsed * 73 + 1.3))
        a = max(0.0, min(1.0, base_p + flicker * base_p))
        f = black.copy()
        draw_logo(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, logo_color, night_mode, alpha_mult=a)
        show_frame(f)
    _run_for(BOOT_WARM_SECONDS, _warm)

    # 2. Shine across it (speed/brightness vary a little boot to boot).
    shine_brightness = random.uniform(0.85, 1.12)
    def _shine(p, elapsed):
        f = black.copy()
        draw_logo(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, logo_color, night_mode)
        draw_logo_shine(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, smoothstep(0, 1, p),
                        brightness_mult=shine_brightness)
        show_frame(f)
    _run_for(BOOT_SHINE_SECONDS * random.uniform(0.9, 1.1), _shine)

    home_top = _logo_home_top()

    # 3. Snap: shrink and drop to the home spot fast, with a small settle -
    #    a quick decisive move instead of the old slow drag.
    def _snap(p, elapsed):
        e = ease_out_back(p, overshoot=0.9)
        width = int(LOGO_BIG_WIDTH + (LOGO_HOME_WIDTH - LOGO_BIG_WIDTH) * e)
        top = big_top + (home_top - big_top) * e
        f = black.copy()
        draw_logo(f, WIDTH / 2, top, width, logo_color, night_mode)
        show_frame(f)
    _run_for(BOOT_SNAP_SECONDS, _snap)
    dark = _logo_only(night_mode, logo_color)
    show_frame(dark)
    time.sleep(0.12)

    # The theme's touch is timed to begin just as the lamp finishes; the
    # lit frame includes the theme's own pieces (bulb string, boat...) as
    # they look at that moment.
    lamp_seconds = (sum(h for _, h in style["on"]) + 0.1 * len(style["on"])) if style.get("kind") == "steps" \
        else style.get("seconds", 0.75)
    touch = getattr(theme, "boot_touch", None) if (decor is not None and themed) else None
    if touch is not None:
        try:
            touch(decor, time.time() + lamp_seconds, night_mode)
        except Exception as e:
            print(f"Theme boot touch skipped: {e}")
    lit = _with_decor(lit, decor, night_mode, time.time(), 0.0)

    # 4. The dial lamp comes on behind the logo, in the theme's style.
    _lamp(dark, lit, style, on=True)

    # 5. Needle finds the real temperature with its small overshoot thunk,
    #    while the theme's touch plays (for at least its own few seconds).
    hold = getattr(theme, "BOOT_TOUCH_SECONDS", BOOT_TOUCH_DEFAULT_SECONDS) if touch else 0.0
    sweep = NeedlePhysics(boot_start_value)
    if plain:
        hold = PLAIN_TOUCH_SECONDS
        sweep.velocity = PLAIN_KICK_SPEED
    sweep_start = last = time.time()
    value = boot_start_value
    settled = False
    while time.time() - sweep_start < max(2.0, hold):
        now = time.time()
        dt, last = now - last, now
        if not settled:
            value = sweep.step(target_temp, 0.045, stiffness=1.5, damping_mult=0.9)
            settled = abs(value - target_temp) < 0.05 and now - sweep_start > 0.6
        face = base
        if plain:
            on_air = False
            for at, lit_now in ON_AIR_CATCH:
                if now - sweep_start >= at:
                    on_air = lit_now
            face = base_on if on_air else base
        show_frame(_with_decor(_needle_frame(face, value, night_mode), decor, night_mode, now, dt))
        if settled and now - sweep_start >= hold:
            break
        if settled:
            time.sleep(0.03)

    if decor is None:
        show_frame(_settled_frame(night_mode, target_temp))
    print("Boot sequence complete.")


def play_shutdown_sequence(fonts_dict, night_mode, starting_temp, decor=None):
    """The needle drops like a meter losing power, the dial lamp goes out in
    the theme's style, the logo gets one last shine, then fades like a
    cooling filament."""
    print("Playing shutdown sequence...")
    if BOOT_STYLE == "ignition":
        return _play_shutdown_ignition(night_mode, starting_temp, decor)
    style, theme, themed = _theme_bits()
    pal = face_palette()
    logo_color = pal["logo_night"] if night_mode else pal["logo_day"]

    # 1. Needle drop. Only the needle's rows change per frame.
    base = _settled_frame(night_mode, starting_temp, with_gauge=False)
    rest = starting_temp - NEEDLE_DROP_DEGREES
    drop = NeedlePhysics(starting_temp)
    value = starting_temp
    start = last = time.time()
    lit = None
    while time.time() - start < SHUT_NEEDLE_DROP_SECONDS:
        now = time.time()
        dt, last = now - last, now
        value = drop.step(rest, 0.045, stiffness=1.1, damping_mult=0.75)
        lit = _with_decor(_needle_frame(base, value, night_mode), decor, night_mode, now, dt)
        show_frame(lit)
    if lit is None:
        lit = _with_decor(_needle_frame(base, value, night_mode), decor, night_mode, time.time(), 0.0)

    # 2. The lamp goes out in the theme's style, leaving the logo alone.
    dark = _logo_only(night_mode, logo_color)
    _lamp(dark, lit, style, on=False)
    time.sleep(0.15)

    # 3. One last highlight across it.
    def _shine(p, elapsed):
        f = dark.copy()
        draw_logo_shine(f, WIDTH / 2, _logo_home_top(), LOGO_HOME_WIDTH, smoothstep(0, 1, p))
        show_frame(f)
    _run_for(SHUT_SHINE_SECONDS, _shine)

    # 4. Filament cool-down: dims while drifting toward a deep orange, the
    #    way a hot element looks on its way out.
    #    (At night only - the day logo is a dark red that would brighten
    #    on its way to orange, so by day it simply fades.)
    def _cool(p, elapsed):
        a = (1.0 - p) ** 1.6
        mix = min(1.0, p * 1.6) if night_mode else 0.0
        color = tuple(int(c + (fc - c) * mix) for c, fc in zip(logo_color, FILAMENT_COOL))
        show_frame(_logo_only(night_mode, color, alpha=a))
    _run_for(SHUT_COOL_SECONDS, _cool)
    show_frame(Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)))

    print("Shutdown sequence complete.")
