from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter, ImageOps, ImageChops
import numpy as np
import random
import math
import mmap
import os as _os

WIDTH, HEIGHT = 480, 320
SCALE = 2
SW, SH = WIDTH * SCALE, HEIGHT * SCALE

# ---------------------------------------------------------------------------
# Framebuffer output - writes frames straight to the physical screen.
# The display is 480x320 at 16-bit RGB565, so each pixel's 24-bit RGB has to
# be packed down to 2 bytes. Uses mmap rather than a plain file write because
# this fbtft-style driver only refreshes the panel reliably that way.
# ---------------------------------------------------------------------------
FB_DEVICE = "/dev/fb1"
_fb_handle = None
_fb_map = None
_fb_failed = False


def _init_framebuffer():
    """Opens the framebuffer once and keeps it mapped. Returns False (and
    stays quiet afterwards) if the device isn't available, so the radio keeps
    running even on a machine with no screen attached."""
    global _fb_handle, _fb_map, _fb_failed
    if _fb_map is not None:
        return True
    if _fb_failed:
        return False
    try:
        _fb_handle = _os.open(FB_DEVICE, _os.O_RDWR)
        _fb_map = mmap.mmap(_fb_handle, WIDTH * HEIGHT * 2)
        print(f"Framebuffer {FB_DEVICE} opened for direct display output.")
        return True
    except Exception as e:
        print(f"Framebuffer unavailable ({e}) - continuing without a screen.")
        _fb_failed = True
        if _fb_handle is not None:
            try:
                _os.close(_fb_handle)
            except Exception:
                pass
            _fb_handle = None
        return False


# Panel color correction: this specific clone screen skews blue under a
# neutral gray/white backlight. Nudge red up and blue down slightly before
# packing to RGB565. Tune these if the tint is still off after testing.
#
# Applied via precomputed lookup tables rather than per-frame float math -
# a per-pixel float32 multiply + clip was adding real render-loop overhead
# (this is what was making the clock/boot animation feel choppy). A LUT
# does the same correction as a single fast array index instead.
PANEL_RED_GAIN = 1.32
PANEL_BLUE_GAIN = 0.76
_RED_LUT = np.clip(np.arange(256, dtype=np.float32) * PANEL_RED_GAIN, 0, 255).astype(np.uint8)
_BLUE_LUT = np.clip(np.arange(256, dtype=np.float32) * PANEL_BLUE_GAIN, 0, 255).astype(np.uint8)


_prev_rgb565 = None       # last frame actually written, for dirty-row diffing
_force_full_write = True  # first frame (and after any failure) writes everything

# Profiling counters for the partial-write path - main_loop prints these
# alongside the render numbers so we can see how much of the screen is
# actually being pushed each frame.
_fb_rows_written = 0
_fb_write_calls = 0
_fb_skipped_frames = 0


def show_frame(frame):
    """Send one finished PIL frame to the physical display.

    Only the rows that actually changed since the last frame get written.
    The panel is 480x320 at 2 bytes/pixel = 307,200 bytes for a full frame,
    and pushing that over SPI is a hard bandwidth wall (~153ms at 16MHz) -
    which became THE bottleneck once the old fixed 150ms frame sleep was
    removed. Most frames only change a narrow band (the clock digits, the
    needle, the volume gauge), so writing just that row span instead of the
    whole buffer cuts the transfer proportionally. Rows are contiguous in
    the framebuffer, so a changed-row span is still a single flat write -
    no per-rectangle bookkeeping needed."""
    global _prev_rgb565, _force_full_write
    global _fb_rows_written, _fb_write_calls, _fb_skipped_frames

    if not _init_framebuffer():
        return
    try:
        arr = np.asarray(frame.convert("RGB"), dtype=np.uint8)
        r = _RED_LUT[arr[:, :, 0]].astype(np.uint16) >> 3
        g = arr[:, :, 1].astype(np.uint16) >> 2
        b = _BLUE_LUT[arr[:, :, 2]].astype(np.uint16) >> 3
        rgb565 = ((r << 11) | (g << 5) | b).astype("<u2")

        if _force_full_write or _prev_rgb565 is None or _prev_rgb565.shape != rgb565.shape:
            _fb_map.seek(0)
            _fb_map.write(rgb565.tobytes())
            _prev_rgb565 = rgb565
            _force_full_write = False
            _fb_rows_written += rgb565.shape[0]
            _fb_write_calls += 1
            return

        changed_rows = np.flatnonzero(np.any(rgb565 != _prev_rgb565, axis=1))
        if changed_rows.size == 0:
            # Nothing moved at all - skip the SPI transfer entirely.
            _fb_skipped_frames += 1
            return

        # Write each contiguous RUN of changed rows separately rather than
        # one min-to-max span - otherwise a change at the top (clock digits)
        # plus one at the bottom (logo/gauge) repaints everything between
        # them, even though the middle never moved. Runs are merged when the
        # untouched gap between them is small, since a handful of extra rows
        # is cheaper than the overhead of another seek+write.
        row_bytes = rgb565.shape[1] * 2
        MERGE_GAP = 8
        runs = []
        run_start = int(changed_rows[0])
        run_end = run_start
        for row in changed_rows[1:]:
            row = int(row)
            if row - run_end <= MERGE_GAP:
                run_end = row
            else:
                runs.append((run_start, run_end + 1))
                run_start = row
                run_end = row
        runs.append((run_start, run_end + 1))

        for y0, y1 in runs:
            _fb_map.seek(y0 * row_bytes)
            _fb_map.write(rgb565[y0:y1].tobytes())
            _fb_rows_written += (y1 - y0)
        _prev_rgb565 = rgb565
        _fb_write_calls += 1
    except Exception as e:
        # Any failure invalidates our idea of what's on screen, so the next
        # frame repaints in full rather than diffing against a stale copy.
        _force_full_write = True
        print(f"Frame write failed: {e}")


FONT = "/home/juge88/.fonts/Aeroflow-Regular.ttf"
LOGO_PATH = "/home/juge88/woodradio/gwaltney_logo.png"

# Night dial: a near-neutral grey base with a muted warm tone in the lit
# areas. Keeping the unlit surround off-warm stops the screen reading as
# brown-on-brown while the illumination field still pools warm at the centre.
BG_DARK = (17, 17, 18)
CREAM = (250, 240, 225)
CREAM_DIM = (200, 190, 175)

BG_LIGHT = (231, 217, 182)
INK_BLACK = (28, 22, 16)
INK_DIM = (70, 60, 48)
INK_HIGHLIGHT = (255, 250, 240)

NEEDLE_RED = (206, 46, 38)
LOGO_RED_DAY = (148, 48, 38)  # muted, aged painted-lettering red - ties to needle without looking modern
ON_AIR_RED = (196, 46, 38)

fonts = {
    "clock_big": ImageFont.truetype(FONT, 130 * SCALE),
    "date": ImageFont.truetype(FONT, 26 * SCALE),
    "scale_label": ImageFont.truetype(FONT, 19 * SCALE),
    "status": ImageFont.truetype(FONT, 13 * SCALE),
    "forecast_temp": ImageFont.truetype(FONT, 10 * SCALE),
    "clock_playing": ImageFont.truetype(FONT, 62),
    "name": ImageFont.truetype(FONT, 28),
    "artist": ImageFont.truetype(FONT, 21),
    "time_label": ImageFont.truetype(FONT, 18),
}


# ======================================================================
# Shared "lamp" driver - one underlying signal that background, logo,
# and (loosely) the ON AIR dot all breathe with, so it reads as one
# instrument with imperfect power rather than several unrelated effects.
# ======================================================================

class Lamp:
    def __init__(self):
        self.rare_dip_next = random.uniform(15, 35)
        self.rare_dip_timer = 0.0
        self.rare_dip_active = 0.0

    def level(self, t, dt):
        base = 1.0 + 0.012 * math.sin(t * 0.11) + 0.006 * math.sin(t * 0.037 + 0.7)
        self.rare_dip_timer += dt
        if self.rare_dip_timer > self.rare_dip_next:
            self.rare_dip_active = 1.0
            self.rare_dip_timer = 0.0
            self.rare_dip_next = random.uniform(20, 45)
        if self.rare_dip_active > 0:
            base -= 0.02 * self.rare_dip_active
            self.rare_dip_active = max(0.0, self.rare_dip_active - dt * 2.0)
        return base


# ======================================================================
# Needle: continuous underdamped spring + small constant stochastic
# forcing, so it's always faintly alive, and genuinely overshoots/
# settles whenever the real target (temperature) changes.
# ======================================================================

class NeedlePhysics:
    def __init__(self, start_value):
        self.value = start_value
        self.velocity = 0.0
        self.ou_state = 0.0

    def step(self, target, dt, stiffness=1.0, damping_mult=1.0, max_speed=None):
        # Ornstein-Uhlenbeck style continuous micro-noise - constant tiny
        # aliveness, not discrete "correction events"
        ou_theta, ou_sigma = 1.2, 0.35
        self.ou_state += -ou_theta * self.ou_state * dt + ou_sigma * math.sqrt(dt) * random.gauss(0, 1)

        # stiffness < 1 slows the whole movement down. Damping is scaled by
        # sqrt(stiffness) so the damping RATIO stays put - the needle settles
        # more slowly but with exactly the same amount of overshoot and the
        # same character, rather than going sluggish or bouncy.
        # damping_mult is separate from that - it's the knob for genuinely
        # MORE or LESS overshoot (a looser damping ratio), used for the
        # extra "thunk" on the wake sweep below. Leave it at 1.0 anywhere
        # the existing settle character should stay untouched.
        spring_k = 18.0 * stiffness
        damping = 5.4 * math.sqrt(stiffness) * damping_mult
        accel = spring_k * (target - self.value) - damping * self.velocity + self.ou_state * 0.15
        self.velocity += accel * dt
        # max_speed caps how fast the needle can travel, regardless of how
        # far off target it starts - without it, a big gap (like the boot
        # sweep's 0-to-real-temperature jump) builds huge spring velocity
        # and the scale reads as a blurred "spin" before slamming into the
        # overshoot. Capped, the open-road portion moves at one readable,
        # deliberate rate no matter the distance, and the spring's natural
        # deceleration (and the overshoot/settle character) takes over
        # exactly where it already would have - the clamp never engages
        # near the target since velocity is already below it there. None
        # (the default) leaves every existing caller's behavior untouched.
        if max_speed is not None:
            self.velocity = max(-max_speed, min(max_speed, self.velocity))
        self.value += self.velocity * dt
        return self.value


# ======================================================================
# Backgrounds / textures (unchanged from before)
# ======================================================================

def smoothstep(edge0, edge1, x):
    tt = np.clip((x - edge0) / (edge1 - edge0), 0, 1)
    return tt * tt * (3 - 2 * tt)


def build_radial_mask(cx, cy, inner_radius, outer_radius, invert=False, extra_blur=8):
    y, x = np.mgrid[0:SH, 0:SW]
    dist = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
    t = smoothstep(inner_radius, outer_radius, dist)
    if invert:
        t = 1 - t
    mask = (t * 255).astype(np.uint8)
    if extra_blur > 0:
        mask_img = Image.fromarray(mask, mode="L").filter(ImageFilter.GaussianBlur(extra_blur))
        mask = np.array(mask_img)
    return mask


def apply_mask_color(img, color, mask_array):
    mask_img = Image.fromarray(mask_array, mode="L")
    overlay = Image.new("RGB", img.size, color)
    return Image.composite(overlay, img, mask_img)


def draw_fine_grain_texture(img, intensity=6):
    w, h = img.size
    small = Image.new("L", (w // 4, h // 4), 0)
    pixels = small.load()
    for x in range(small.width):
        for y in range(small.height):
            pixels[x, y] = random.randint(0, 255)
    small = small.filter(ImageFilter.GaussianBlur(0.5))
    noise = small.resize((w, h), Image.BICUBIC)
    noise = ImageOps.autocontrast(noise)
    grain_layer = Image.new("RGB", img.size, (110, 95, 72))
    blended = Image.blend(img, grain_layer, intensity / 255)
    mask = noise.point(lambda p: int(p * 0.18))
    return Image.composite(blended, img, mask)


def draw_linen_texture(img, line_color=(38, 30, 26), spacing=10, opacity=35):
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for x in range(-h, w, spacing):
        odraw.line([(x, 0), (x + h, h)], fill=line_color + (opacity,), width=1)
    for x in range(0, w + h, spacing):
        odraw.line([(x, 0), (x - h, h)], fill=line_color + (opacity,), width=1)
    overlay = overlay.filter(ImageFilter.GaussianBlur(0.8))
    img = img.convert("RGBA")
    img = Image.alpha_composite(img, overlay)
    return img.convert("RGB")


_bg_cache = {}

def build_diffuse_illumination_field(seed, blob_count=3, bias_y=-0.12):
    """Broad, irregular, non-circular illumination - several soft offset
    elliptical blobs summed together plus large-scale noise, so there's no
    single center and no clean iso-brightness ring at any radius."""
    rng = random.Random(seed)
    y, x = np.mgrid[0:SH, 0:SW]
    field = np.zeros((SH, SW), dtype=np.float64)
    for i in range(blob_count):
        cx = SW * (0.5 + rng.uniform(-0.22, 0.22))
        cy = SH * (0.5 + bias_y + rng.uniform(-0.15, 0.15))
        sigx = SW * rng.uniform(0.30, 0.48)
        sigy = SH * rng.uniform(0.35, 0.55)
        amplitude = rng.uniform(0.55, 0.85) / blob_count * 1.6
        blob = amplitude * np.exp(-(((x - cx) ** 2) / (2 * sigx ** 2) + ((y - cy) ** 2) / (2 * sigy ** 2)))
        field += blob
    small = np.random.RandomState(seed + 99).rand(6, 9).astype(np.float64)
    noise_img = Image.fromarray((small * 255).astype(np.uint8), mode="L")
    noise_img = noise_img.resize((SW, SH), Image.BICUBIC)
    noise_img = noise_img.filter(ImageFilter.GaussianBlur(SW * 0.15))
    noise = np.array(noise_img).astype(np.float64) / 255.0
    field += (noise - 0.5) * 0.12
    return np.clip(field, 0.0, 1.0)


def get_cached_background(night_mode):
    key = "night" if night_mode else "day"
    if key in _bg_cache:
        return _bg_cache[key].copy()
    if night_mode:
        field = build_diffuse_illumination_field(seed=11)
        field_img = Image.fromarray((field * 255).astype(np.uint8), mode="L")
        img = Image.new("RGB", (SW, SH), BG_DARK)
        warm = Image.new("RGB", (SW, SH), (52, 45, 37))
        img = Image.composite(warm, img, field_img)
        img = draw_linen_texture(img, opacity=22)
    else:
        field = build_diffuse_illumination_field(seed=7)
        field_img = Image.fromarray((field * 255).astype(np.uint8), mode="L")
        img = Image.new("RGB", (SW, SH), BG_LIGHT)
        warm = Image.new("RGB", (SW, SH), (247, 234, 198))
        img = Image.composite(warm, img, field_img)
        img = draw_fine_grain_texture(img, intensity=6)
    _bg_cache[key] = img.copy()
    return img.copy()


# ======================================================================
# Text / glow helpers
# ======================================================================

def draw_glow_text(canvas, pos, text, font, color, blur_radius=4, glow_boost=1.4, glow_alpha=180):
    """Glow is built in a small tile around the glyphs and blurred there,
    rather than allocating and blurring a full canvas-sized RGBA layer.
    A Gaussian blur costs time proportional to the area it covers, and the
    text occupies a small fraction of the screen - this was the single
    biggest cost in the idle clock frame."""
    x, y = pos
    glow_color = tuple(min(255, int(c * glow_boost)) for c in color)

    probe = ImageDraw.Draw(canvas)
    tb = probe.textbbox((x, y), text, font=font)
    pad = int(blur_radius * 3) + 2
    x0 = max(0, int(tb[0]) - pad)
    y0 = max(0, int(tb[1]) - pad)
    x1 = min(canvas.width, int(tb[2]) + pad)
    y1 = min(canvas.height, int(tb[3]) + pad)

    if x1 > x0 and y1 > y0:
        tile = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
        tdraw = ImageDraw.Draw(tile)
        tdraw.text((x - x0, y - y0), text, font=font, fill=glow_color + (glow_alpha,))
        tile = tile.filter(ImageFilter.GaussianBlur(blur_radius))
        canvas.paste(tile, (x0, y0), tile)

    draw = ImageDraw.Draw(canvas)
    draw.text((x, y), text, font=font, fill=color)


def draw_embossed_text(draw, pos, text, font, fill, highlight):
    x, y = pos
    draw.text((x - SCALE, y - SCALE), text, font=font, fill=highlight)
    draw.text((x, y), text, font=font, fill=fill)


def blend_color(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def ease_out_back(x, overshoot=1.7):
    c1 = overshoot
    c3 = c1 + 1
    x = x - 1
    return 1 + c3 * x**3 + c1 * x**2


# ======================================================================
# Mechanical digit roll - old digit slides up+out, new slides up+in
# with a small overshoot/bounce, like an odometer wheel settling.
# ======================================================================

def draw_rolling_digit(canvas, x, y, old_text, new_text, font, color, progress, night_mode, highlight=None):
    """progress: 0.0 (still showing old) -> 1.0 (fully settled on new)."""
    eased = ease_out_back(min(progress, 1.0), overshoot=1.3)
    digit_h_est = font.size * 0.62

    old_offset = -eased * digit_h_est
    new_offset = (1 - eased) * digit_h_est

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)

    fade_out_alpha = max(0, int(255 * (1 - progress * 1.8)))
    fade_in_alpha = max(0, min(255, int(255 * (progress * 1.6))))

    if fade_out_alpha > 0:
        ldraw.text((x, y + old_offset), old_text, font=font, fill=color + (fade_out_alpha,))
    ldraw.text((x, y + new_offset), new_text, font=font, fill=color + (fade_in_alpha,))

    canvas.paste(layer, (0, 0), layer)

    canvas.paste(layer, (0, 0), layer)


# ======================================================================
# Logo
# ======================================================================

_logo_mask_cache = None
_logo_resize_cache = {}

def get_logo_mask():
    """New Gwaltney logo ships as dark strokes on a flat white background
    (no real transparency), so build the mask from inverted luminance."""
    global _logo_mask_cache
    if _logo_mask_cache is not None:
        return _logo_mask_cache
    logo = Image.open(LOGO_PATH).convert("L")
    arr = np.array(logo)
    alpha_arr = (255 - arr).astype(np.uint8)
    alpha_img = Image.fromarray(alpha_arr, mode="L")
    bbox = alpha_img.point(lambda p: 255 if p > 20 else 0).getbbox()
    alpha = alpha_img.crop(bbox)
    _logo_mask_cache = alpha
    return alpha


def draw_logo(canvas, center_x, y, target_width, color, night_mode, alpha_mult=1.0):
    mask = get_logo_mask()
    aspect = mask.height / mask.width
    target_height = int(target_width * aspect)
    # The LANCZOS resize result only depends on the target width, so keep it.
    cached = _logo_resize_cache.get(target_width)
    if cached is None:
        cached = mask.resize((target_width, target_height), Image.LANCZOS)
        _logo_resize_cache[target_width] = cached
    mask_resized = cached
    x = int(center_x - target_width / 2)

    if alpha_mult < 1.0:
        mask_resized = mask_resized.point(lambda p: int(p * alpha_mult))

    if night_mode:
        colored = Image.new("RGBA", mask_resized.size, color + (0,))
        colored.putalpha(mask_resized)
        # Blur a padded tile around the logo rather than the whole canvas.
        blur_r = 3
        pad = blur_r * 3 + 2
        tile = Image.new("RGBA", (mask_resized.width + pad * 2,
                                   mask_resized.height + pad * 2), (0, 0, 0, 0))
        tile.paste(colored, (pad, pad), colored)
        tile = tile.filter(ImageFilter.GaussianBlur(blur_r))
        canvas.paste(tile, (x - pad, int(y) - pad), tile)
        canvas.paste(colored, (x, int(y)), colored)
    else:
        colored = Image.new("RGBA", mask_resized.size, color + (255,))
        colored.putalpha(mask_resized)
        canvas.paste(colored, (x, int(y)), colored)


# ======================================================================
# ON AIR indicator - warm incandescent breathing, isolated glow at night
# ======================================================================

def draw_on_air_indicator(draw, canvas, right_edge_x, y, font, connected, night_mode, bulb_level):
    dot_r = 4 * SCALE
    text = "ON AIR" if connected else "OFF AIR"
    text_color = CREAM_DIM if night_mode else INK_DIM

    reserved_bbox = draw.textbbox((0, 0), "OFF AIR", font=font)
    reserved_w = reserved_bbox[2] - reserved_bbox[0]
    block_left_x = right_edge_x - reserved_w - dot_r * 2 - 6 * SCALE

    bbox = draw.textbbox((0, 0), text, font=font)
    text_h = bbox[3] - bbox[1]
    dot_cx = block_left_x + dot_r
    dot_cy = y + text_h / 2 + bbox[1]

    if connected:
        dimmed = tuple(int(c * (0.55 + 0.45 * bulb_level)) for c in ON_AIR_RED)
        if night_mode:
            # Same tile trick as draw_glow_text - the dot glow is tiny, so
            # there's no reason to blur the whole canvas for it.
            glow_r = dot_r * 2.4
            blur_r = 4 * SCALE
            pad = int(blur_r * 3) + 2
            gx0 = max(0, int(dot_cx - glow_r) - pad)
            gy0 = max(0, int(dot_cy - glow_r) - pad)
            gx1 = min(canvas.width, int(dot_cx + glow_r) + pad)
            gy1 = min(canvas.height, int(dot_cy + glow_r) + pad)
            if gx1 > gx0 and gy1 > gy0:
                tile = Image.new("RGBA", (gx1 - gx0, gy1 - gy0), (0, 0, 0, 0))
                tdraw = ImageDraw.Draw(tile)
                tdraw.ellipse([dot_cx - glow_r - gx0, dot_cy - glow_r - gy0,
                               dot_cx + glow_r - gx0, dot_cy + glow_r - gy0],
                              fill=dimmed + (int(90 * bulb_level),))
                tile = tile.filter(ImageFilter.GaussianBlur(blur_r))
                canvas.paste(tile, (gx0, gy0), tile)
        draw.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=dimmed)
    else:
        draw.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r],
                      outline=(110, 70, 60), width=1)

    draw.text((block_left_x + dot_r * 2 + 6 * SCALE, y), text, font=font, fill=text_color)


def bulb_breathe(t):
    """Warm incandescent breathing - slow, plus a rare tiny imperfection dip."""
    base = 0.82 + 0.18 * (0.5 + 0.5 * math.sin(t * 0.5))
    return base


# ======================================================================
# Compass gauge
# ======================================================================

# Needle silhouette lighting. The needle shape is drawn slightly enlarged into
# a small tile, blurred, and cached - giving a halo (night) or a shadow (day)
# that follows the needle's outline. Cached because the shape never changes;
# only the alpha is scaled per frame to track needle motion. This is also far
# cheaper than blurring a full-canvas layer every frame.
_needle_light_cache = {}

def get_needle_light_tile(colour, blur_px, spread, intensity=1.0):
    """Returns (tile, offset_x, offset_y) relative to (needle_cx, top_y).

    The silhouette is scaled about the needle's own vertical centre, not about
    top_y (which sits at the needle's base) - otherwise the halo grows upward
    only and reads as a smudge floating above the needle."""
    key = (colour, round(blur_px, 2), round(spread, 3), round(intensity, 2))
    hit = _needle_light_cache.get(key)
    if hit is not None:
        return hit

    # needle geometry in coordinates relative to (cx, top_y)
    TRI_TOP, TRI_TIP, TRI_HW = -22 * SCALE, -4 * SCALE, 6 * SCALE
    ELL_TOP, ELL_BOT, ELL_HW = -8 * SCALE, 2 * SCALE, 5 * SCALE
    cy = (TRI_TOP + ELL_BOT) / 2.0          # vertical centre of the silhouette

    def sy(y):
        return cy + (y - cy) * spread

    def sx(x):
        return x * spread

    top_extent = -sy(TRI_TOP)
    bot_extent = sy(ELL_BOT)
    half_w = max(sx(TRI_HW), sx(ELL_HW))

    pad = int(blur_px * 3) + 2 * SCALE
    w = int(half_w * 2 + pad * 2)
    h = int(top_extent + bot_extent + pad * 2)
    tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    tcx = w / 2.0
    ty = pad + top_extent                    # tile-local origin for top_y

    d.polygon([(tcx + sx(-TRI_HW), ty + sy(TRI_TOP)),
               (tcx + sx(TRI_HW), ty + sy(TRI_TOP)),
               (tcx, ty + sy(TRI_TIP))], fill=colour + (255,))
    d.ellipse([tcx + sx(-ELL_HW), ty + sy(ELL_TOP),
               tcx + sx(ELL_HW), ty + sy(ELL_BOT)], fill=colour + (255,))

    tile = tile.filter(ImageFilter.GaussianBlur(blur_px))
    if intensity != 1.0:
        # Blurring spreads the alpha thin, so the rim reads as almost nothing.
        # Boosting it back up after the blur keeps the soft falloff shape but
        # makes the halo actually visible against the dark dial.
        r_, g_, b_, a_ = tile.split()
        a_ = a_.point(lambda p: min(255, int(p * intensity)))
        tile = Image.merge("RGBA", (r_, g_, b_, a_))
    out = (tile, -tcx, -ty)
    _needle_light_cache[key] = out
    return out



# ======================================================================
# Edge-lit cutout glow
# ======================================================================

# Warm light escaping around the perimeter of every lit element - numerals,
# date, tick marks, scale numbers, the needle, ON AIR and the nameplate - as
# though each were a cutout in the dial with a bulb behind it.
#
# The rim is kept strictly OUTSIDE each element: the bloom has the element's
# own mask subtracted from it, so nothing washes over the face of the text and
# it stays crisp. The mask is taken from the max channel rather than luminance
# so the red needle registers as a lit element (its luminance is close to the
# dial's, but its red channel is not).
EDGE_LIGHT_RADIUS = 3.05
EDGE_LIGHT_STRENGTH = 0.34
EDGE_LIGHT_COLOUR = (255, 168, 96)
_EDGE_T0, _EDGE_T1 = 72.0, 128.0     # mask ramp on the max channel


_edge_lut_cache = {}

def _edge_mask_lut():
    lut = _edge_lut_cache.get("mask")
    if lut is None:
        span = _EDGE_T1 - _EDGE_T0
        lut = [0 if v <= _EDGE_T0 else
               (255 if v >= _EDGE_T1 else int(255 * (v - _EDGE_T0) / span))
               for v in range(256)]
        _edge_lut_cache["mask"] = lut
    return lut


def apply_edge_light(img, amount):
    """amount: 0 = off (full day), 1 = full night.

    Done entirely with PIL channel ops rather than numpy float math - the
    per-pixel arithmetic in Python/numpy cost more than everything else in the
    frame combined. Note that 'a + rim*tint*(1 - a/255)' is exactly PIL's
    screen blend, so the tinted rim is simply screened over the frame.
    """
    if amount <= 0.01:
        return img

    r, g, b = img.split()
    peak = ImageChops.lighter(ImageChops.lighter(r, g), b)
    mask = peak.point(_edge_mask_lut())

    bloom = mask.filter(ImageFilter.GaussianBlur(EDGE_LIGHT_RADIUS))
    rim = ImageChops.subtract(bloom, mask)      # clamps at zero -> outside only

    k = EDGE_LIGHT_STRENGTH * amount
    cr, cg, cb = EDGE_LIGHT_COLOUR
    tinted = Image.merge("RGB", (
        rim.point(lambda p, c=cr: int(p * k * c / 255)),
        rim.point(lambda p, c=cg: int(p * k * c / 255)),
        rim.point(lambda p, c=cb: int(p * k * c / 255)),
    ))
    return ImageChops.screen(img, tinted)


# ======================================================================
# Themed pointer marker - the small fixed arrow both gauges use (the tick
# scale slides past it; it never rotates itself). Reskinned per the active
# holiday: a candy cane for Christmas, Cupid's arrow for Valentine's, a
# broomstick for Halloween, corn on the cob for Thanksgiving - the plain red
# arrow below is the original look, used whenever no theme is active.
#
# Both call sites just draw a hardcoded triangle+circle in their own local
# coordinates (temp gauge points down, volume gauge points right). Rather
# than duplicate five shapes twice in two different orientations, this
# builds each shape once in "pointer space" - tip at the origin, forward
# (tail-to-tip) along +x - then rotates/translates into whatever direction
# and pixel scale the caller actually needs.
# ======================================================================

def _pointer_theme():
    if birthday_active():
        return "birthday"
    if valentine_active():
        return "valentines"
    if holiday_active():
        return "christmas"
    if spooky_active():
        return "halloween"
    if thanksgiving_active():
        return "thanksgiving"
    if stpats_active():
        return "stpats"
    if easter_active():
        return "easter"
    return None


def draw_pointer_marker(draw, tip, angle, scale):
    """Draws the fixed pointer/needle marker at `tip` (a world (x, y) pair),
    pointing along `angle` (radians, standard atan2 convention: 0 = +x,
    pi/2 = +y). `scale` is the caller's own pixel-per-unit factor (SCALE for
    the temp gauge, PATCH_SCALE for the volume gauge) so each keeps its
    existing on-screen size. Picks its look from _pointer_theme()."""
    tx, ty = tip
    ca, sa = math.cos(angle), math.sin(angle)

    def to_world(lx, ly):
        rx, ry = lx * scale, ly * scale
        return (tx + rx * ca - ry * sa, ty + rx * sa + ry * ca)

    def poly(points, fill):
        draw.polygon([to_world(x, y) for x, y in points], fill=fill + (255,))

    def seg(points, fill, width):
        draw.line([to_world(x, y) for x, y in points], fill=fill + (255,),
                   width=max(1, int(round(width * scale))), joint="curve")

    def circle(cx_, cy_, r, fill):
        wx, wy = to_world(cx_, cy_)
        rr = r * scale
        draw.ellipse([wx - rr, wy - rr, wx + rr, wy + rr], fill=fill + (255,))

    theme = _pointer_theme()

    if theme == "christmas":
        # Candy cane: cream body with a red-striped shaft and a smoothly
        # curved hook at the top. The body is light, so (unlike the OG
        # needle) it needs a DARK stroke underneath to stay visible against
        # a light day-mode background, not just a dark night one - same
        # double-draw trick the volume gauge's ticks use, just inverted
        # since here it's the fill that's light.
        CANE_BODY = (247, 244, 236)
        CANE_OUTLINE = (58, 42, 34)
        # The hook - a real sampled arc (not hand-placed segments), so the
        # curl reads as one smooth curve instead of jointed/"broken".
        hook_cx, hook_cy, hook_r = -16, -6, 6
        steps = 14
        hook = []
        for i in range(steps + 1):
            deg = 90 - i * (210 / steps)
            rad = math.radians(deg)
            hook.append((hook_cx + hook_r * math.cos(rad),
                         hook_cy + hook_r * math.sin(rad)))
        shaft = [(-16, 0), (-1, 0)]
        seg(shaft, CANE_OUTLINE, 6.5)
        seg(hook, CANE_OUTLINE, 6.5)
        seg(shaft, CANE_BODY, 5)
        seg(hook, CANE_BODY, 5)
        for i in range(3):
            fx = -14 + i * 5
            seg([(fx, -3), (fx + 2.4, 3)], (196, 40, 34), 2.4)

    elif theme == "valentines":
        # Cupid's arrow, fired outward from the gauge: feathers sit right
        # at the tip (the point touching the scale), the shaft and
        # arrowhead extend away from it, arrowhead leading the flight -
        # like it was just loosed off the gauge into the air.
        seg([(-2, 0), (-14, 0)], (168, 32, 52), 2)
        poly([(-14, -5), (-14, 5), (-23, 0)], (219, 44, 74))
        seg([(0, 0), (-5, -5)], (240, 150, 176), 2)
        seg([(0, 0), (-5, 5)], (240, 150, 176), 2)
        seg([(-3, -2), (-7, -5)], (240, 150, 176), 1.5)
        seg([(-3, 2), (-7, 5)], (240, 150, 176), 1.5)

    elif theme == "halloween":
        # Broomstick: a plain handle pointing at the scale, straw bristles
        # fanning out behind it.
        seg([(-12, 0), (0, 0)], (120, 78, 46), 3)
        for dy_ in (-6, -3, 0, 3, 6):
            seg([(-12, 0), (-20, dy_)], (196, 168, 96), 1.6)
        seg([(-13, -7), (-13, 7)], (90, 58, 34), 2)   # binding wrap

    elif theme == "birthday":
        # Little party hat, cone leading into the scale, striped, with a
        # pom-pom at the tip - same triangle+circle bones as the OG arrow.
        HAT_BASE = (232, 96, 140)
        HAT_STRIPE = (250, 220, 90)
        HAT_POM = (250, 240, 225)
        poly([(-16, -6), (-16, 6), (0, 0)], HAT_BASE)
        seg([(-11, -4), (-11, 4)], HAT_STRIPE, 2.0)
        seg([(-6, -2.6), (-6, 2.6)], HAT_STRIPE, 1.6)
        circle(-1, 0, 3.2, HAT_POM)

    elif theme == "stpats":
        # Shamrock: three lobes clustered near the tip (one leading, two
        # trailing to each side) plus a short stem, reusing the same flat
        # circular-lobe clover silhouette as the garland/flanking clovers.
        CLOVER_GREEN = (54, 128, 64)
        CLOVER_GREEN_DARK = (36, 96, 48)
        STEM_GREEN = (58, 110, 58)
        seg([(-14, 0), (-4, 0)], STEM_GREEN, 2.2)
        for lx, ly in ((-1, 0), (-6.5, -4.6), (-6.5, 4.6)):
            circle(lx, ly, 4.6, CLOVER_GREEN)
        for lx, ly in ((-1, 0), (-6.5, -4.6), (-6.5, 4.6)):
            circle(lx, ly, 1.8, CLOVER_GREEN_DARK)

    elif theme == "easter":
        # Pastel painted egg, narrow end leading into the scale - the same
        # egg curve as the flanking eggs/bunting, built directly in
        # pointer space (forward = +x) rather than reused from there.
        EGG_BODY = (234, 216, 226)
        EGG_OUTLINE = (150, 112, 128)
        EGG_BAND = (196, 170, 130)
        n = 24
        outline_pts = []
        for i in range(n):
            tt = i / n * math.tau
            r = 1.0 - 0.22 * max(0.0, math.cos(tt))
            lateral = math.sin(tt) * 6.4 * r
            forward = -9.0 * (1 - math.cos(tt))
            outline_pts.append((forward, lateral))
        poly(outline_pts, EGG_OUTLINE)
        inner_pts = [(fx * 0.86, fy * 0.82) for fx, fy in outline_pts]
        poly(inner_pts, EGG_BODY)
        seg([(-13, -3.2), (-7, 3.2)], EGG_BAND, 1.8)

    elif theme == "thanksgiving":
        # Corn on the cob: a tapered kernel body with a couple of husk
        # leaves peeling back at the tail.
        body = [(0, 0), (-4, -5), (-14, -4.5), (-18, 0),
                (-14, 4.5), (-4, 5)]
        poly(body, (233, 196, 72))
        for fx in (-13, -10, -7, -4):
            seg([(fx, -4), (fx, 4)], (210, 168, 40), 0.8)
        poly([(-15, -1), (-24, -8), (-14, -4)], (96, 140, 66))
        poly([(-15, 1), (-24, 8), (-14, 4)], (108, 156, 76))

    else:
        # OG look - unchanged from the original triangle + circle.
        poly([(-18, -6), (-18, 6), (0, 0)], NEEDLE_RED)
        circle(1, 0, 5, NEEDLE_RED)


def draw_compass_gauge_layer(cx, top_y, radius, needle_display_value, ppd_at_top,
                              label_font, tick_color, label_color, size,
                              night_mode=False, needle_energy=0.0):
    """Draws the gauge on its own transparent layer so it can be faded as a whole
    (ticks, labels, and needle together) via real alpha compositing.

    The layer is only as tall as the band the gauge actually occupies, not the
    full canvas - the gauge lives in the lower third, so a full-size layer meant
    allocating and compositing a screenful of empty pixels every frame. Returns
    (layer, y_offset); the caller pastes at that offset.

    needle_energy: 0..1+, reflects the needle's current motion (velocity/noise) -
    used to make the night-mode under-glow subtly track real movement rather
    than sitting static."""
    # Work out how far above top_y anything is drawn, from the real extents:
    # the labels sit furthest up, then the needle and its glow tile.
    _probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    _lb = _probe.textbbox((0, 0), "88", font=label_font)
    label_h = _lb[3] - _lb[1]
    label_reach = 13 * SCALE + 20 * SCALE + label_h
    needle_reach = 22 * SCALE * 1.10 + 12 * SCALE      # blade + glow tile padding
    band_top = int(top_y - max(label_reach, needle_reach) - 6 * SCALE)
    band_top = max(0, min(band_top, size[1]))

    # Everything below is drawn in layer-local coordinates.
    local_top_y = top_y - band_top
    layer = Image.new("RGBA", (size[0], size[1] - band_top), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    center_y = local_top_y + radius
    angle_per_degree = ppd_at_top / radius
    max_angle = 0.55
    max_deg_span = int(max_angle / angle_per_degree) + 1

    temp_rounded = round(needle_display_value)
    for deg in range(temp_rounded - max_deg_span, temp_rounded + max_deg_span + 1):
        rel = deg - needle_display_value
        angle = rel * angle_per_degree
        if abs(angle) > max_angle:
            continue
        x = cx + radius * math.sin(angle)
        y = center_y - radius * math.cos(angle)
        dx, dy = math.sin(angle), -math.cos(angle)
        is_major = (deg % 5 == 0)
        tick_len = 13 * SCALE if is_major else 7 * SCALE
        x2, y2 = x + dx * tick_len, y + dy * tick_len
        draw.line([(x, y), (x2, y2)], fill=tick_color + (255,), width=(2 if is_major else 1) * SCALE)
        if is_major:
            label = str(deg)
            bbox = draw.textbbox((0, 0), label, font=label_font)
            lw, lh = bbox[2] - bbox[0], bbox[3] - bbox[1]
            lx = x + dx * (tick_len + 20 * SCALE) - lw / 2
            ly = y + dy * (tick_len + 20 * SCALE) - lh / 2
            draw.text((lx, ly), label, font=label_font, fill=label_color + (255,))

    # Needle depth. Both the night glow and the day shadow are built from the
    # needle's OWN silhouette rather than a generic blob, so the light hugs the
    # shape tightly instead of washing the whole area. Small blur radii keep it
    # close in - a broad soft halo reads as ambient haze and disappears.
    needle_cx = cx
    if night_mode:
        glow_tile, gox, goy = get_needle_light_tile(
            (235, 130, 78), blur_px=2.4 * SCALE, spread=1.05, intensity=3.0)
        # Floor is high enough that the rim still reads when the needle is
        # essentially still; motion brightens it the rest of the way.
        a = 0.80 + 0.20 * min(needle_energy, 1.0)
        r_, g_, b_, al = glow_tile.split()
        al = al.point(lambda p: int(p * a))
        glow_tile = Image.merge("RGBA", (r_, g_, b_, al))
        layer.paste(glow_tile, (int(needle_cx + gox), int(local_top_y + goy)), glow_tile)
    else:
        shadow_tile, sox, soy = get_needle_light_tile(
            (24, 17, 12), blur_px=1.5 * SCALE, spread=1.04)
        off = int(1.5 * SCALE)
        layer.paste(shadow_tile,
                    (int(needle_cx + sox) + off, int(local_top_y + soy) + off),
                    shadow_tile)

    draw_pointer_marker(draw, (cx, local_top_y - 4 * SCALE), math.pi / 2, SCALE)
    return layer, band_top


VOLUME_GAUGE_ACTIVE_SECONDS = 2.6   # how long the fade-out takes after the last turn
VOLUME_GAUGE_POINTER_X = 46         # fixed pointer's x - shared with the knob-detent tap-pulse


def draw_volume_gauge(frame, value_percent, brightness, night_mode):
    """Vertical companion to the temperature compass gauge, built the exact
    same way: a fixed arrow marker that never rotates, with the tick/number
    scale sliding along a shallow arc past it as the value changes. Fully
    invisible at rest, fading in only while the volume is actively being
    turned. `value_percent` should already be the spring-smoothed needle
    value (see NeedlePhysics) so the scale settles instead of snapping.

    draw_compass_gauge_layer() does this same slide-past-a-fixed-pointer
    trick for temperature, arced horizontally under the clock. This is that
    same math with x/y swapped so the arc opens sideways instead of
    downward, since this one lives vertically on the left edge - kept as
    its own small supersampled patch (rather than folded into the main
    SW,SH render) so it can be composited independently of whichever base
    frame (clock face or album art) is currently showing."""
    if brightness <= 0.01:
        return frame

    PATCH_SCALE = 3
    radius = 160          # smaller than the temp gauge's radius since our
                           # visible range (0-100) is much narrower than temp's
    max_angle = 0.5        # radians either side of the fixed pointer
    angle_per_unit = max_angle / 50.0
    left_x = VOLUME_GAUGE_POINTER_X
    cy = HEIGHT // 2

    patch_w, patch_h = 100, 180
    patch_origin_x, patch_origin_y = left_x - 26, cy - patch_h // 2

    layer = Image.new("RGBA", (patch_w * PATCH_SCALE, patch_h * PATCH_SCALE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    def to_local(x, y):
        return ((x - patch_origin_x) * PATCH_SCALE, (y - patch_origin_y) * PATCH_SCALE)

    dim = CREAM_DIM if night_mode else INK_DIM
    # Warm off-white rather than stark white, and a thinner stroke - the
    # outline only has to lift the ticks and numbers off an unpredictable
    # album cover, not announce itself. Pulled toward the same cream the
    # clock face uses so it reads as part of the dial.
    OUTLINE = (252, 244, 226)
    OUTLINE_WIDTH = 1 * PATCH_SCALE

    label_font = ImageFont.truetype(FONT, 19 * PATCH_SCALE)

    for v in range(0, 101, 5):
        diff = v - value_percent
        angle = diff * angle_per_unit
        if abs(angle) > max_angle:
            continue
        # Arc now bulges AWAY from the screen (off to the left, into the
        # bezel/margin) instead of into it - the fixed pointer stays put at
        # left_x, but the scale curves off-canvas instead of on top of the
        # visible area. dx/dy (the outward tick/label direction) flips to
        # match, so labels land toward the visible right side.
        x = left_x - radius * (1 - math.cos(angle))
        y = cy - radius * math.sin(angle)
        dx, dy = math.cos(angle), -math.sin(angle)
        is_major = (v % 25 == 0)
        tick_len = 10 if is_major else 6
        x2, y2 = x + dx * tick_len, y + dy * tick_len
        lx1, ly1 = to_local(x, y)
        lx2, ly2 = to_local(x2, y2)
        tick_width = (2 if is_major else 1) * PATCH_SCALE
        # Sharp white stroke first (wider line, same endpoints), then the
        # real color on top at normal width - a crisp vector outline
        # rather than a blurred halo, so it reads clearly against any
        # background, light or dark, without going soft.
        draw.line([(lx1, ly1), (lx2, ly2)], fill=OUTLINE + (255,), width=tick_width + OUTLINE_WIDTH)
        draw.line([(lx1, ly1), (lx2, ly2)], fill=dim + (255,), width=tick_width)
        if is_major:
            label = str(v)
            lb = draw.textbbox((0, 0), label, font=label_font)
            # textbbox was measured on the already-supersampled font, so its
            # width/height are in supersampled pixels - convert back down to
            # the same "real" units as x/y/tick_len before using them here.
            # (This unit mismatch was the actual bug pushing labels off
            # the visible patch entirely - not just the arc direction.)
            lw = (lb[2] - lb[0]) / PATCH_SCALE
            lh = (lb[3] - lb[1]) / PATCH_SCALE
            lxp = x + dx * (tick_len + 14) - lw / 2
            lyp = y + dy * (tick_len + 14) - lh / 2
            tlx, tly = to_local(lxp, lyp)
            # PIL's native stroke_width/stroke_fill gives a genuinely crisp
            # per-glyph outline, not an approximation - the right tool for
            # sharp text specifically (unlike the tick lines above, which
            # need the manual double-draw trick since draw.line has no
            # built-in stroke option).
            draw.text((tlx, tly), label, font=label_font, fill=dim + (255,),
                      stroke_width=max(1, int(PATCH_SCALE * 0.9)),
                      stroke_fill=OUTLINE + (255,))

    # Fixed pointer - always at (left_x, cy), never rotates. Same marker as
    # the temperature gauge's (see draw_pointer_marker), just turned 90
    # degrees to point right into the scale instead of down onto it. No
    # outline on the pointer itself - the accent red reads fine unaided
    # (and the themed skins bring their own colors), the outline only earns
    # its place on the ticks and numbers.
    draw_pointer_marker(draw, to_local(left_x - 4, cy), 0.0, PATCH_SCALE)

    layer = layer.resize((patch_w, patch_h), Image.LANCZOS)

    if brightness < 1.0:
        r, g, b, a = layer.split()
        a = a.point(lambda v: int(v * brightness))
        layer = Image.merge("RGBA", (r, g, b, a))

    frame = frame.convert("RGBA")
    frame.alpha_composite(layer, (patch_origin_x, patch_origin_y))
    return frame.convert("RGB")


def composite_gauge_with_fade(img, gauge_layer, alpha_mult, y_offset=0):
    if alpha_mult <= 0.02:
        return img
    if alpha_mult >= 0.995:
        # Common case (no day/night transition in progress). PIL can paste an
        # RGBA layer straight onto an RGB image using the layer as its own
        # mask, so we skip converting the whole canvas to RGBA and back.
        img.paste(gauge_layer, (0, y_offset), gauge_layer)
        return img
    r, g, b, a = gauge_layer.split()
    a = a.point(lambda p: int(p * alpha_mult))
    faded = Image.merge("RGBA", (r, g, b, a))
    img_rgba = img.convert("RGBA")
    img_rgba.paste(faded, (0, y_offset), faded)
    return img_rgba.convert("RGB")


# ======================================================================
# Main frame renderer - handles a continuous "night_progress" 0..1 so
# day<->night can crossfade instead of hard-cutting.
# ======================================================================

# Set PROFILING = True to get per-frame timing in the journal every 3s:
#   [profile]        overall render / show_frame cost and the resulting fps
#   [profile-fb]     how much of the screen is actually being pushed over SPI
#   [profile-detail] render_frame broken down by section
# Left in (rather than deleted) because it's how every performance problem in
# this project has actually been diagnosed - guessing at them went badly.
# Off by default so the journal stays readable and real errors stand out.
PROFILING = False

_render_section_times = {}
_render_section_count = 0


def _rf_mark(name, t_prev):
    if not PROFILING:
        return t_prev
    now = time.perf_counter()
    _render_section_times[name] = _render_section_times.get(name, 0.0) + (now - t_prev)
    return now


# ======================================================================
# Holiday dressing - a swag of bulbs strung across the top of the face.
#
# Built to respect the same constraint everything else here does: a full
# screen change costs ~307KB over SPI (~102ms at this panel's 24MHz), so
# decoration has to stay in a narrow band and avoid touching pixels it
# doesn't need to. The string occupies the top ~50 rows and nothing else
# moves, which keeps the write small enough to run permanently.
#
# Bulbs are pre-rendered once per (colour, brightness step) and pasted, so
# the twinkle costs a paste rather than a redraw. Brightness is quantised
# for the same reason the lamp and the artwork breathing are - a continuous
# value lands somewhere new every frame and defeats the dirty-row diffing.
# ======================================================================

# Manual theme preview - hold the encoder knob down and twist it to browse
# through the holiday themes on demand, independent of the calendar and the
# real sunrise/sunset. Set by _cycle_theme() (encoder section, further down)
# and cleared automatically at the next sunrise/sunset by main_loop().
#
# Each stop is (theme, forced_night):
#   theme        - None means "no override - use the auto/on/off MODE flags
#                  and the real date, as normal." "off" forces no holiday
#                  decorations at all. Anything else names the theme to force.
#   forced_night - None means "use the real sunrise/sunset as normal", True
#                  forces the night look, False forces the day look - so you
#                  can pull up a theme's night-glow version to show it off
#                  without waiting for it to actually get dark.
THEME_CYCLE = [
    (None, None),
    ("off", False), ("off", True),
    ("halloween", False), ("halloween", True),
    ("thanksgiving", False), ("thanksgiving", True),
    ("christmas", False), ("christmas", True),
    ("valentines", False), ("valentines", True),
    ("stpats", False), ("stpats", True),
    ("easter", False), ("easter", True),
    ("july4", False), ("july4", True),
    ("birthday", False), ("birthday", True),
]
_theme_override = None
_night_override = None
_theme_override_expires_at = None


def _theme_forced(name):
    """True/False/None - None means no override is active, so the caller
    should fall through to its own MODE flag and date logic."""
    if _theme_override is None:
        return None
    return _theme_override == name


HOLIDAY_MODE = "auto"   # "auto" (December only) | "on" (force) | "off"

BULB_COLORS = [
    (214, 62, 48),    # red
    (46, 138, 72),    # green
    (232, 168, 56),   # amber
    (58, 104, 176),   # blue
    (226, 226, 214),  # warm white
]
BULB_COUNT = 14
STRING_SAG = 38           # how far the wire dips at centre, in px
STRING_ANCHOR_Y = 7       # where the wire meets the screen edges
BULB_BRIGHT_STEPS = 6     # quantisation levels for the twinkle
BULB_DROP = 9             # length of the visible lead wire, string to bulb cap
BULB_SPRITE_PAD = 20      # glow margin baked into each bulb sprite - MUST
                          # match `pad` in _get_bulb_sprite(). Kept as its
                          # own constant because the paste position has to
                          # subtract it to land the actual bulb cap at the
                          # end of the lead wire, not the top of the glow.
WIRE_COLOR_DAY = (52, 44, 34)
WIRE_COLOR_NIGHT = (96, 86, 70)

_bulb_sprite_cache = {}
_santa_sprite_cache = {}


def holiday_active():
    forced = _theme_forced("christmas")
    if forced is not None:
        return forced
    if HOLIDAY_MODE == "on":
        return True
    if HOLIDAY_MODE == "off":
        return False
    return datetime.datetime.now().month == 12


class StringSway:
    """Gives the wire a little weight. A spring pulled back toward rest with
    light damping and the occasional tiny nudge, so it drifts and settles
    instead of running on a loop - same reasoning as the needle and lamp,
    nothing in this UI should look like it's on a timer."""

    def __init__(self):
        self.value = 0.0
        self.velocity = 0.0

    def step(self, dt):
        if random.random() < 0.006:
            self.velocity += random.uniform(-0.6, 0.6)
        accel = -2.4 * self.value - 0.85 * self.velocity
        self.velocity += accel * dt
        self.value += self.velocity * dt
        return self.value


def _catenary_y(x_frac, sag):
    """Real rope hangs in a catenary, not a parabola - the difference is
    subtle but a parabola looks slightly too shallow at the anchors."""
    k = 1.9
    u = (x_frac - 0.5) * 2.0
    return STRING_ANCHOR_Y + sag * (1.0 - (math.cosh(k * u) - 1.0) / (math.cosh(k) - 1.0))


def _get_bulb_sprite(color, level, night_mode):
    """One bulb at one brightness step, glow included. Rendered at 3x and
    downsampled so the glass edge stays smooth, then cached - the twinkle
    only ever pastes these, never redraws them."""
    key = (color, level, night_mode)
    cached = _bulb_sprite_cache.get(key)
    if cached is not None:
        return cached

    S = 3
    bw, bh = 13, 19          # bulb body, final pixels
    pad = BULB_SPRITE_PAD    # room for the glow
    w, h = (bw + pad * 2) * S, (bh + pad * 2) * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    frac = level / float(BULB_BRIGHT_STEPS - 1)
    lit = 0.62 + 0.38 * frac
    glass = tuple(int(min(255, c * lit)) for c in color)

    cx = w // 2
    top = pad * S

    # Glow, strongest at night. Concentric translucent discs rather than a
    # blur pass - far cheaper, and this only runs once per cache entry.
    # Glow as a real radial gradient. Concentric ImageDraw circles don't work
    # here: drawing RGBA with ImageDraw REPLACES pixels rather than
    # compositing them, so stacked discs leave a flat near-invisible ring
    # instead of a falloff. Built with numpy and composited properly instead.
    # Runs once per cache entry, so the cost is irrelevant.
    gy = top + int(bh * S * 0.55)
    glow_r = float((pad + bw * 0.5) * S) * (0.82 + 0.18 * frac)
    peak = (255 if night_mode else 90) * (0.5 + 0.5 * frac)

    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.sqrt((xx - cx) ** 2 + (yy - gy) ** 2)
    falloff = np.clip(1.0 - dist / glow_r, 0.0, 1.0) ** 1.9
    glow_alpha = (falloff * peak).astype(np.uint8)

    # Glow colour is pushed brighter than the glass itself - a saturated red
    # or blue is too dark to read as thrown light at these alphas, where the
    # cream bulbs would carry fine on their own.
    glow_col = tuple(min(255, int(ch * 1.45 + 55)) for ch in glass)
    glow = Image.new("RGBA", (w, h), glow_col + (0,))
    glow.putalpha(Image.fromarray(glow_alpha, mode="L"))
    sprite = Image.alpha_composite(sprite, glow)
    d = ImageDraw.Draw(sprite)

    # Brass cap, then the glass envelope hanging below it.
    cap_w, cap_h = int(bw * 0.62 * S), int(bh * 0.28 * S)
    cap_col = (150, 122, 74) if not night_mode else (176, 148, 96)
    d.rounded_rectangle([cx - cap_w // 2, top, cx + cap_w // 2, top + cap_h],
                        radius=max(1, S), fill=cap_col + (255,))

    body_top = top + cap_h - S
    d.ellipse([cx - bw * S // 2, body_top, cx + bw * S // 2, body_top + bh * S],
              fill=glass + (255,))

    # Single specular dot so the glass reads as glass.
    hl_r = max(1, int(bw * S * 0.13))
    d.ellipse([cx - bw * S // 4 - hl_r, body_top + bh * S // 4 - hl_r,
               cx - bw * S // 4 + hl_r, body_top + bh * S // 4 + hl_r],
              fill=(255, 255, 255, int(120 * lit)))

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _bulb_sprite_cache[key] = sprite
    return sprite


def _get_santa_sprite(night_mode):
    """Easter egg: a sleigh and team in silhouette. Kept to one narrow band
    so it costs little, but drawn large enough to actually read as a sleigh
    rather than a smudge - the first pass was too small to make out."""
    cached = _santa_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    S = 3
    w, h = 150 * S, 46 * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    ink = (240, 232, 214, 255) if night_mode else (34, 27, 20, 255)
    thin = max(1, int(S * 0.9))

    def px(v):
        return int(v * S)

    # The sleigh crosses right-to-left, so the team faces LEFT - head and
    # antlers at the leading end, tail trailing behind.
    nose_red = (236, 86, 72, 255) if night_mode else (198, 44, 36, 255)

    def reindeer(ox, oy, lead=False):
        # Body
        d.ellipse([px(ox), px(oy), px(ox + 17), px(oy + 9)], fill=ink)
        # Legs, alternating stride so the pair doesn't look frozen
        for fx, lean in ((0.16, -1), (0.36, 1), (0.64, -1), (0.86, 1)):
            lx = px(ox + 17 * fx)
            d.line([(lx, px(oy + 8)), (lx + lean * px(2.5), px(oy + 16))],
                   fill=ink, width=thin)
        # Neck and head, at the leading (left) end
        nx, ny = px(ox + 3), px(oy + 1)
        hx, hy = px(ox - 3), px(oy - 5)
        d.line([(nx, ny), (hx, hy)], fill=ink, width=px(2.4))
        d.ellipse([hx - px(4), hy - px(2.2), hx + px(2.5), hy + px(2.2)], fill=ink)
        # Antlers sweeping back over the shoulders
        for dx_, dy_ in ((1.2, -1.0), (-0.4, -1.3), (-1.6, -0.8)):
            d.line([(hx, hy - px(1.5)), (hx + px(dx_ * 3), hy - px(1.5) + px(dy_ * 4))],
                   fill=ink, width=thin)
        # Tail, trailing
        d.line([(px(ox + 17), px(oy + 2)), (px(ox + 20), px(oy - 1))],
               fill=ink, width=thin)

        if lead:
            # Rudolph. Faint halo first, then the nose on top - ImageDraw
            # overwrites on RGBA rather than compositing, which works in our
            # favour here since the surrounding pixels are transparent.
            nx2, ny2 = hx - px(3.4), hy + px(0.4)
            for rr, aa in ((px(4.2), 70), (px(3.0), 130)):
                d.ellipse([nx2 - rr, ny2 - rr, nx2 + rr, ny2 + rr],
                          fill=nose_red[:3] + (aa,))
            r = px(1.9)
            d.ellipse([nx2 - r, ny2 - r, nx2 + r, ny2 + r], fill=nose_red)

    reindeer(8, 20, lead=True)
    reindeer(32, 20)

    # Traces running back to the sleigh
    d.line([(px(52), px(26)), (px(74), px(28))], fill=ink, width=thin)
    d.line([(px(52), px(29)), (px(74), px(30))], fill=ink, width=thin)

    # Sleigh body - flat seat, curved back, scrolled front runner
    d.polygon([(px(76), px(22)), (px(112), px(22)),
               (px(112), px(34)), (px(80), px(34))], fill=ink)
    # Raised back panel. An arc here produced a stray hook off the tail that
    # read as a mistake rather than a sleigh.
    d.polygon([(px(108), px(14)), (px(114), px(14)),
               (px(114), px(34)), (px(108), px(34))], fill=ink)
    # Front curl
    d.arc([px(68), px(20), px(84), px(38)], start=70, end=280, fill=ink, width=px(2.6))
    # Runner
    d.line([(px(72), px(38)), (px(114), px(38))], fill=ink, width=px(1.6))
    d.line([(px(84), px(34)), (px(84), px(38))], fill=ink, width=thin)
    d.line([(px(104), px(34)), (px(104), px(38))], fill=ink, width=thin)

    # Santa: shoulders, head, hat with a flopped point and a bobble
    d.ellipse([px(86), px(10), px(104), px(24)], fill=ink)          # body
    d.ellipse([px(91), px(4), px(101), px(13)], fill=ink)           # head
    d.polygon([(px(90), px(7)), (px(99), px(-1)), (px(103), px(5))], fill=ink)
    d.ellipse([px(97), px(-3), px(102), px(2)], fill=ink)           # bobble

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _santa_sprite_cache[night_mode] = sprite
    return sprite


ORNAMENT_COLORS = [
    (214, 62, 48), (232, 168, 56), (58, 104, 176), (226, 226, 214),
]

_tree_sprite_cache = {}
TREE_MAX_HEIGHT = 54   # fits between the logo and the bottom edge with margin


def _tree_half_width(fy, base_half):
    """Width of the foliage at a given height fraction (0=tip, 1=base).
    A gentle curve rather than a straight cone, so the silhouette bows out
    like real boughs instead of reading as a stack of flat triangles."""
    return base_half * (fy ** 0.82)


def _get_tree_sprite(night_mode, seed):
    """A small decorated pine with real strung lights woven through it, not
    just ornament balls - drawn once and cached. Static rather than
    twinkling on its own; the string above already carries the movement,
    and a second animated thing right next to the logo would compete with
    it rather than support it."""
    key = (night_mode, seed)
    cached = _tree_sprite_cache.get(key)
    if cached is not None:
        return cached

    rnd = random.Random(seed)
    S = 4
    w, h = 52 * S, 66 * S
    canvas_w, canvas_h = w + 24 * S, h + 12 * S   # extra margin for light glow
    sprite = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    ox, oy = 12 * S, 4 * S   # tree origin within the padded canvas

    if night_mode:
        needle_dark = (44, 62, 46, 255)
        needle_mid = (68, 92, 66, 255)
        needle_light = (94, 122, 88, 255)
        trunk_col = (74, 52, 36, 255)
    else:
        needle_dark = (34, 56, 34, 255)
        needle_mid = (48, 76, 46, 255)
        needle_light = (70, 100, 62, 255)
        trunk_col = (68, 46, 30, 255)

    cx = ox + w // 2
    top_y = oy + 2 * S
    base_y = oy + 54 * S
    base_half = 22 * S

    # Layered boughs: several overlapping tiers, each drawn as a soft-edged
    # wedge with a jagged bottom rather than one smooth triangle, so the
    # outline reads as needles rather than a solid pyramid.
    tiers = 5
    tier_h = (base_y - top_y) / tiers
    for i in range(tiers):
        f_top = i / tiers
        f_bot = (i + 1) / tiers + 0.14   # overlap into the tier below
        y0 = top_y + (base_y - top_y) * f_top
        y1 = min(base_y, top_y + (base_y - top_y) * f_bot)
        half_top = _tree_half_width(f_top, base_half) * 0.35
        half_bot = _tree_half_width(min(1.0, f_bot), base_half)

        # Jagged bottom edge - a handful of triangular teeth instead of a
        # straight line, so each tier looks like it's made of boughs.
        teeth = 7
        bottom_pts = []
        for j in range(teeth + 1):
            fx = j / teeth
            bx = cx - half_bot + 2 * half_bot * fx
            jag = (tier_h * 0.22) if j % 2 == 0 else 0
            bottom_pts.append((bx, y1 - jag))

        poly = [(cx, y0)] + bottom_pts + [(cx, y0)]
        shade = needle_dark if i % 2 == 0 else needle_mid
        d.polygon(poly, fill=shade)

        # A lighter sweep down the left side of each tier for form -
        # implies a light source without needing real shading passes.
        hi_pts = [(cx, y0)] + bottom_pts[:len(bottom_pts) // 2 + 1]
        d.polygon(hi_pts, fill=needle_light)

    d.rectangle([cx - 2.5 * S, base_y - S, cx + 2.5 * S, base_y + 7 * S], fill=trunk_col)

    # Star topper.
    star_col = (232, 190, 96, 255) if night_mode else (176, 138, 62, 255)
    star_y = top_y - 6 * S
    pts = []
    for k in range(10):
        ang = -math.pi / 2 + k * math.pi / 5
        r = 4.2 * S if k % 2 == 0 else 1.8 * S
        pts.append((cx + r * math.cos(ang), star_y + r * math.sin(ang)))
    d.polygon(pts, fill=star_col)

    # Strung lights - small warm points woven along a loose zigzag through
    # the boughs, each with a soft real glow (numpy radial gradient, same
    # technique as the string's bulbs - stacked ImageDraw circles don't
    # composite the way you'd expect on RGBA).
    light_cols = [(214, 62, 48), (232, 168, 56), (58, 104, 176), (226, 226, 214),
                  (46, 138, 72)]
    rows = 6
    lights = []
    for r_i in range(rows):
        fy = 0.16 + 0.15 * r_i
        half = _tree_half_width(fy, base_half) * 0.82
        y = top_y + (base_y - top_y) * fy
        per_row = 2 if r_i < 2 else 3
        for j in range(per_row):
            fx = (j + 0.5) / per_row
            x = cx - half + 2 * half * fx + rnd.uniform(-2, 2) * S
            lights.append((x, y + rnd.uniform(-2, 2) * S))

    glow_layer = np.zeros((canvas_h, canvas_w, 4), dtype=np.float32)
    yy, xx = np.mgrid[0:canvas_h, 0:canvas_w]
    for i, (lx, ly) in enumerate(lights):
        col = light_cols[i % len(light_cols)]
        r_glow = 7.0 * S
        dist = np.sqrt((xx - lx) ** 2 + (yy - ly) ** 2)
        falloff = np.clip(1.0 - dist / r_glow, 0.0, 1.0) ** 2.0
        peak = 235 if night_mode else 130
        a = falloff * peak
        for c in range(3):
            glow_layer[:, :, c] += a * (col[c] / 255.0) * 1.4
        glow_layer[:, :, 3] += a
    glow_layer = np.clip(glow_layer, 0, 255)
    glow_rgb = glow_layer[:, :, :3].astype(np.uint8)
    glow_a = np.clip(glow_layer[:, :, 3], 0, 255).astype(np.uint8)
    glow_img = Image.merge("RGBA", [Image.fromarray(glow_rgb[:, :, c]) for c in range(3)] + [Image.fromarray(glow_a)])
    sprite = Image.alpha_composite(sprite, glow_img)
    d = ImageDraw.Draw(sprite)

    # The bulb itself on top of its glow - small and bright, not just a halo.
    for i, (lx, ly) in enumerate(lights):
        col = light_cols[i % len(light_cols)]
        r_b = 1.5 * S
        d.ellipse([lx - r_b, ly - r_b, lx + r_b, ly + r_b], fill=col + (255,))
        d.ellipse([lx - r_b * 0.4, ly - r_b * 0.4, lx + r_b * 0.15, ly + r_b * 0.15],
                  fill=(255, 255, 255, 200))

    sprite = sprite.resize((canvas_w // S, canvas_h // S), Image.LANCZOS)

    # Constrain to what actually fits between the logo and the screen edge -
    # the tree was taller than that gap, which clipped the trunk off the
    # bottom of the screen entirely rather than just looking cramped.
    if sprite.height > TREE_MAX_HEIGHT:
        scale = TREE_MAX_HEIGHT / sprite.height
        sprite = sprite.resize((max(1, int(sprite.width * scale)), TREE_MAX_HEIGHT),
                               Image.LANCZOS)

    _tree_sprite_cache[key] = sprite
    return sprite


def draw_holiday_trees(canvas, night_mode):
    """Two small trees flanking the logo, bases aligned near the bottom
    edge like they're standing on the same shelf the logo sits on."""
    left = _get_tree_sprite(night_mode, seed=1)
    right = _get_tree_sprite(night_mode, seed=2)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)


# ======================================================================
# Halloween dressing - a web strung across the top, jack-o'-lanterns
# flanking the logo, and two easter eggs (a spider that drops from the
# web, a small bat flock that flutters past). Built on the same rules as
# the Christmas set: nothing that changes the whole screen every frame,
# nothing that isn't cached once it's static, and any moving element kept
# to as few rows as it can manage - a full-screen change costs a real,
# fixed ~102ms over SPI at this panel's 24MHz ceiling no matter how fast
# the render is, and that's the wall everything here is built around.
# ======================================================================

SPOOKY_MODE = "auto"   # "auto" (October only) | "on" | "off"

WEB_COLOR_NIGHT = (214, 210, 196)   # pale thread - has to read against near-black
WEB_COLOR_DAY = (64, 54, 42)        # dusky thread - has to read against cream

PUMPKIN_BASE_DAY = (162, 74, 26)
PUMPKIN_BASE_NIGHT = (150, 70, 28)
PUMPKIN_GLOW = (255, 208, 96)        # yellow, not orange - has to contrast against the
                                      # shell, not just look like a lighter version of it
JACKOLANTERN_FLICKER_STEPS = 5
JACKOLANTERN_MAX_HEIGHT = 54         # matches TREE_MAX_HEIGHT's job - fits the same slot

BAT_COLOR_NIGHT = (224, 216, 200)
BAT_COLOR_DAY = (46, 38, 30)

_web_sprite_cache = {}
_jackolantern_sprite_cache = {}
_spider_sprite_cache = {}
_bat_sprite_cache = {}


def spooky_active():
    forced = _theme_forced("halloween")
    if forced is not None:
        return forced
    if SPOOKY_MODE == "on":
        return True
    if SPOOKY_MODE == "off":
        return False
    return datetime.datetime.now().month == 10


def _get_web_sprite(night_mode):
    """The web is entirely static - no twinkle, no sway - so unlike the
    light string this gets drawn exactly once ever per mode and just
    pasted from then on. Cheapest possible decoration."""
    cached = _web_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    S = 3
    band_h = 66
    w, h = WIDTH * S, band_h * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    col = (WEB_COLOR_NIGHT if night_mode else WEB_COLOR_DAY) + (215,)
    thin = max(1, int(S * 0.7))

    if night_mode:
        # A tiny cool, moonlit halo at each corner's convergence point -
        # subtle on purpose, more "dew catching moonlight" than an actual
        # light source, which is why it's a pale blue-white rather than the
        # warm amber every other glow in this file uses.
        glow_mask = Image.new("L", (w, h), 0)
        gd = ImageDraw.Draw(glow_mask)
        for corner_x in (0, w):
            gd.ellipse([corner_x - 10 * S, -10 * S, corner_x + 10 * S, 10 * S], fill=140)
        glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(int(5 * S)))
        glow_tile = Image.new("RGBA", (w, h), (214, 224, 232, 0))
        glow_tile.putalpha(glow_mask)
        sprite = Image.alpha_composite(sprite, glow_tile)
        d = ImageDraw.Draw(sprite)

    def corner_web(corner_x, mirror):
        """Classic radiating-spoke web tucked into a top corner. mirror=-1
        for the right corner (built the same way, flipped in x)."""
        n_spokes = 6
        length = 44 * S
        spokes = []
        for i in range(n_spokes + 1):
            ang = math.radians(i * (90.0 / n_spokes))
            dx = math.cos(ang) * length * mirror
            dy = math.sin(ang) * length
            spokes.append((corner_x + dx, dy))
            d.line([(corner_x, 0), (corner_x + dx, dy)], fill=col, width=thin)
        # Concentric connecting strands at a few radii - straight segments
        # between adjacent spoke points, which reads as an arc at this
        # scale without needing real arc math per ring.
        for frac in (0.32, 0.58, 0.84):
            ring = [(corner_x + (sx - corner_x) * frac, sy * frac) for sx, sy in spokes]
            d.line(ring, fill=col, width=thin)

    corner_web(0, 1)
    corner_web(w, -1)

    # A slack connecting thread between the two corner webs, same sagging
    # catenary math as the light string - proven to look right at this
    # scale, no reason to invent something new.
    web_span_start = 44 * S * 0.86
    web_span_end = w - 44 * S * 0.86
    pts = []
    for i in range(31):
        xf = i / 30.0
        x = web_span_start + (web_span_end - web_span_start) * xf
        y = (8 + 10 * math.sin(math.pi * xf)) * S
        pts.append((x, y))
    d.line(pts, fill=col, width=thin)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _web_sprite_cache[night_mode] = sprite
    return sprite


def _radial_glow(w, h, cx, cy, radius, color, peak_alpha, falloff_pow=2.0):
    """Shared glow builder - true numpy radial gradient rather than stacked
    ImageDraw circles, which don't composite the way you'd expect on RGBA
    (learned that the hard way on the light string)."""
    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    falloff = np.clip(1.0 - dist / radius, 0.0, 1.0) ** falloff_pow
    alpha = (falloff * peak_alpha).astype(np.uint8)
    glow = Image.new("RGBA", (w, h), color + (0,))
    glow.putalpha(Image.fromarray(alpha, mode="L"))
    return glow


def _get_jackolantern_sprite(night_mode, seed, flicker_level):
    key = (night_mode, seed, flicker_level)
    cached = _jackolantern_sprite_cache.get(key)
    if cached is not None:
        return cached

    rnd = random.Random(seed)
    S = 4
    body_w, body_h = 44 * S, 34 * S
    pad = 18 * S
    w, h = body_w + pad * 2, body_h + pad * 2 + 10 * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    base_col = (PUMPKIN_BASE_NIGHT if night_mode else PUMPKIN_BASE_DAY) + (255,)
    shade_col = tuple(int(c * 0.78) for c in base_col[:3]) + (255,)
    stem_col = (74, 96, 48, 255)

    cx = w // 2
    body_top = pad
    body_bottom = pad + body_h

    # Ridged pumpkin body - overlapping vertical lobes rather than one
    # flat oval, so it reads as a pumpkin and not a ball.
    lobes = 5
    lobe_w = body_w / (lobes * 0.72)
    for i in range(lobes):
        lx = cx - body_w / 2 + (i + 0.5) * (body_w / lobes)
        col = base_col if i % 2 == 0 else shade_col
        d.ellipse([lx - lobe_w / 2, body_top, lx + lobe_w / 2, body_bottom], fill=col)

    # Stem, slightly curled.
    d.line([(cx, body_top), (cx + 3 * S, body_top - 10 * S)], fill=stem_col, width=int(3.2 * S))

    # Carved features - classic layout: eyes, then a nose, then a mouth,
    # stacked top to bottom in that order with no overlap between them.
    # (Previous version positioned the nose relative to the mouth's
    # position with an offset that put its apex ABOVE the eyes entirely -
    # that's the stray "hole in the forehead": it wasn't a rendering bug,
    # the triangle was genuinely floating in the wrong place.)
    feat = Image.new("L", (w, h), 0)
    fd = ImageDraw.Draw(feat)

    eye_y = body_top + body_h * 0.32
    eye_off = body_w * 0.19
    eye_w, eye_h = 8 * S, 9 * S
    for sign in (-1, 1):
        ex = cx + sign * eye_off
        fd.polygon([(ex - eye_w / 2, eye_y + eye_h / 2), (ex, eye_y - eye_h / 2),
                    (ex + eye_w / 2, eye_y + eye_h / 2)], fill=255)

    # Nose sits below the eyes, pointing down - the opposite orientation
    # from the eyes above it, which is what makes it read as a nose rather
    # than a third eye.
    nose_y = body_top + body_h * 0.50
    nose_w, nose_h = 7 * S, 8 * S
    fd.polygon([(cx - nose_w / 2, nose_y - nose_h / 2), (cx + nose_w / 2, nose_y - nose_h / 2),
                (cx, nose_y + nose_h / 2)], fill=255)

    # Jagged mouth, below the nose.
    mouth_y = body_top + body_h * 0.66
    mouth_w = body_w * 0.6
    teeth = 5
    mouth_pts = [(cx - mouth_w / 2, mouth_y)]
    for i in range(teeth):
        fx = (i + 0.5) / teeth
        mx = cx - mouth_w / 2 + mouth_w * fx
        my2 = mouth_y + (9 * S if i % 2 == 0 else 2 * S)
        mouth_pts.append((mx, my2))
    mouth_pts.append((cx + mouth_w / 2, mouth_y))
    fd.polygon(mouth_pts, fill=255)

    lit = 0.55 + 0.45 * (flicker_level / float(JACKOLANTERN_FLICKER_STEPS - 1))

    # Soft glow behind the cuts - a blurred copy of the feature mask, tinted
    # and composited under everything else.
    glow_tile = Image.new("RGBA", (w, h), PUMPKIN_GLOW + (0,))
    glow_mask = feat.filter(ImageFilter.GaussianBlur(int(3.2 * S)))
    glow_boost = int(min(255, 235 * lit))
    glow_mask = glow_mask.point(lambda v: min(255, int(v * glow_boost / 255)))
    glow_tile.putalpha(glow_mask)

    final = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    final = Image.alpha_composite(final, glow_tile)
    final = Image.alpha_composite(final, sprite)

    # Sharp bright cuts on top - a thin dark rind first so the edge reads
    # as carved, then the lit face colour itself.
    rind_col = tuple(int(c * 0.35) for c in base_col[:3])
    face_col = tuple(min(255, int(c * lit)) for c in PUMPKIN_GLOW)
    rim = feat.filter(ImageFilter.MaxFilter(2 * int(1.4 * S) + 1))
    final.paste(Image.new("RGBA", (w, h), rind_col + (255,)), (0, 0), rim)
    final.paste(Image.new("RGBA", (w, h), face_col + (255,)), (0, 0), feat)

    sprite = final.resize((w // S, h // S), Image.LANCZOS)
    if sprite.height > JACKOLANTERN_MAX_HEIGHT:
        scale = JACKOLANTERN_MAX_HEIGHT / sprite.height
        sprite = sprite.resize((max(1, int(sprite.width * scale)), JACKOLANTERN_MAX_HEIGHT),
                               Image.LANCZOS)

    _jackolantern_sprite_cache[key] = sprite
    return sprite


def draw_jackolanterns(canvas, night_mode, t):
    """Two jack-o'-lanterns flanking the logo, same slot the holiday trees
    use in December. Each flickers on its own slow, quantised schedule -
    a candle gutter, not a strobe."""
    level_l = int(round((0.5 + 0.5 * math.sin(t * 0.6)) * (JACKOLANTERN_FLICKER_STEPS - 1)))
    level_r = int(round((0.5 + 0.5 * math.sin(t * 0.5 + 2.4)) * (JACKOLANTERN_FLICKER_STEPS - 1)))
    left = _get_jackolantern_sprite(night_mode, 11, level_l)
    right = _get_jackolantern_sprite(night_mode, 12, level_r)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)


def _get_spider_sprite(night_mode):
    cached = _spider_sprite_cache.get(night_mode)
    if cached is not None:
        return cached
    S = 4
    w, h = 22 * S, 16 * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    ink = (232, 224, 208, 255) if night_mode else (24, 20, 16, 255)
    cx, cy = w // 2, h // 2 + 2 * S
    for side in (-1, 1):
        for i in range(4):
            spread = (i - 1.5) * 3.2 * S
            d.line([(cx, cy), (cx + side * 9 * S, cy + spread)], fill=ink, width=int(1.1 * S))
    d.ellipse([cx - 5 * S, cy - 3 * S, cx + 5 * S, cy + 4 * S], fill=ink)
    d.ellipse([cx - 3 * S, cy - 6 * S, cx + 3 * S, cy - 1 * S], fill=ink)
    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _spider_sprite_cache[night_mode] = sprite
    return sprite


# ======================================================================
# Thanksgiving dressing - a leaf-and-pinecone garland across the top, a
# single pumpkin pie slice (whipped cream, no plate/stand, nothing else
# with it) flanking the logo, and one easter egg: a turkey strutting
# across the bottom. The pie replaces an earlier candle-in-a-jar version -
# still "lit" via the same ambient warm-glow-halo technique used
# elsewhere in this file, just without an actual flame drawn into it,
# since nothing about a pie should look like it's on fire. Same rules as
# the other two sets:
# static where nothing needs to move, cached sprites, and any moving
# piece kept to a narrow band so it doesn't drag the SPI write time back
# up toward the ~102ms full-screen ceiling.
# ======================================================================

def _in_date_window(month, day, days_before, days_after):
    """True if today falls within [days_before] days before <month/day>
    through [days_after] days after it, for the current year. Shared by
    any "minor" holiday - one whose decorations shouldn't run for its
    entire calendar month the way Halloween/Thanksgiving/Christmas do,
    since those three have an actual month-long decorating tradition and
    something like Valentine's Day doesn't. Rather than write bespoke
    date math for each one, every minor holiday calls this with its own
    date and window."""
    now = datetime.datetime.now()
    year = now.year
    target = datetime.date(year, month, day)
    today = now.date()
    start = target - datetime.timedelta(days=days_before)
    end = target + datetime.timedelta(days=days_after)
    if start <= end:
        return start <= today <= end
    # Window wraps across New Year's (e.g. a late-December target with a
    # window running into January) - not needed by Valentine's, but a
    # holiday near the year boundary would hit this.
    return today >= start or today <= end


THANKSGIVING_MODE = "auto"   # "auto" (November only) | "on" | "off"

LEAF_COLORS = [
    (168, 62, 34), (196, 122, 32), (214, 158, 48), (140, 84, 40),
]
PINECONE_COL_DAY = (94, 66, 42)
PINECONE_COL_NIGHT = (112, 82, 52)

PIE_CRUST_DAY = (225, 166, 78)
PIE_CRUST_NIGHT = (204, 150, 72)
PIE_FILLING_DAY = (227, 128, 38)
PIE_FILLING_NIGHT = (208, 116, 34)
PIE_CREAM = (250, 246, 233)
PIE_CREAM_SHADE = (225, 216, 196)
PIE_OUTLINE = (70, 38, 20)
PIE_GLOW = (255, 200, 110)
PIE_GLOW_STEPS = 5
HARVEST_MAX_HEIGHT = 54   # same slot/budget as the tree and jack-o'-lantern

_garland_sprite_cache = {}
_harvest_sprite_cache = {}
_turkey_sprite_cache = {}


def thanksgiving_active():
    forced = _theme_forced("thanksgiving")
    if forced is not None:
        return forced
    if THANKSGIVING_MODE == "on":
        return True
    if THANKSGIVING_MODE == "off":
        return False
    return datetime.datetime.now().month == 11


def _get_garland_sprite(night_mode):
    """Autumn leaves and pinecones along a draped cord - entirely static,
    same catenary-sag construction as the light string and the spiderweb,
    drawn once and pasted from then on."""
    cached = _garland_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    rnd = random.Random(7)
    S = 3
    band_h = 60
    w, h = WIDTH * S, band_h * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    cord_col = ((96, 84, 66) if not night_mode else (128, 114, 92)) + (220,)
    pine_col = (PINECONE_COL_NIGHT if night_mode else PINECONE_COL_DAY) + (255,)

    def sag_y(xf, sag):
        return (10 + sag * math.sin(math.pi * xf)) * S

    pts = [(xf * w, sag_y(xf, 16)) for xf in [i / 48.0 for i in range(49)]]
    d.line(pts, fill=cord_col, width=max(1, int(S * 0.8)))

    n_clusters = 16
    for i in range(n_clusters):
        xf = (i + 0.5) / n_clusters
        x = xf * w
        y = sag_y(xf, 16)

        # Dense overlapping leaves so the cord itself is fully hidden -
        # the first pass left visible gaps between sparse clusters.
        for _ in range(rnd.randint(5, 8)):
            lcol = rnd.choice(LEAF_COLORS) + (255,)
            lx = x + rnd.uniform(-13, 13) * S
            ly = y + rnd.uniform(-3, 13) * S
            ang = rnd.uniform(-0.8, 0.8)
            lw, lh = 12 * S, 8 * S
            pts_leaf = []
            for k in range(6):
                a2 = k / 6.0 * math.tau
                r = lw / 2 if k % 2 == 0 else lw / 3.4
                px = lx + r * math.cos(a2) * math.cos(ang) - (lh / 2) * 0.3 * math.sin(a2) * math.sin(ang)
                py = ly + r * math.cos(a2) * math.sin(ang) + (lh / 2) * math.sin(a2) * math.cos(ang)
                pts_leaf.append((px, py))
            d.polygon(pts_leaf, fill=lcol)

        # A pinecone on roughly every third cluster.
        if i % 3 == 1:
            pc_x, pc_y = x, y + 10 * S
            pw, ph = 7 * S, 12 * S
            d.ellipse([pc_x - pw / 2, pc_y, pc_x + pw / 2, pc_y + ph], fill=pine_col)
            for row in range(3):
                ry = pc_y + 3 * S + row * 3 * S
                d.line([(pc_x - pw / 2, ry), (pc_x + pw / 2, ry)], fill=(0, 0, 0, 40), width=1)

        # An acorn on a different third, and a small berry cluster on the
        # remainder - a garland of nothing but leaves and pinecones was
        # asked to have "more stuff," and these are the two other things a
        # real autumn garland is made of.
        elif i % 3 == 0:
            ac_x, ac_y = x, y + 9 * S
            aw, ah = 6 * S, 8 * S
            cap_col = (94, 66, 42, 255) if not night_mode else (114, 84, 56, 255)
            nut_col = (176, 132, 74, 255) if not night_mode else (196, 152, 92, 255)
            d.ellipse([ac_x - aw / 2, ac_y + ah * 0.35, ac_x + aw / 2, ac_y + ah], fill=nut_col)
            d.chord([ac_x - aw / 2 - S * 0.5, ac_y, ac_x + aw / 2 + S * 0.5, ac_y + ah * 0.6],
                    start=0, end=180, fill=cap_col)
            d.line([(ac_x, ac_y - S), (ac_x, ac_y + S)], fill=cap_col, width=max(1, int(S * 0.6)))
        else:
            berry_col = (168, 40, 38, 255) if not night_mode else (198, 62, 54, 255)
            bx, by = x, y + 9 * S
            for dx_, dy_ in ((-3, 0), (3, 0), (0, -3), (0, 4)):
                r = 1.6 * S
                cx2, cy2 = bx + dx_ * S, by + dy_ * S
                d.ellipse([cx2 - r, cy2 - r, cx2 + r, cy2 + r], fill=berry_col)

    # Small warm string lights woven through the garland, on top of
    # everything else and glowing at night - every holiday's top band
    # should carry some actual light after dark, not just static shapes.
    light_positions = []
    for i in range(n_clusters):
        xf = (i + 0.5) / n_clusters
        x = xf * w + (7 * S if i % 2 else -7 * S)
        y = sag_y(xf, 16) + 11 * S
        light_positions.append((x, y))

    light_col = (255, 196, 110)
    if night_mode:
        mask = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(mask)
        for lx, ly in light_positions:
            md.ellipse([lx - 3.2 * S, ly - 3.2 * S, lx + 3.2 * S, ly + 3.2 * S], fill=255)
        glow_mask = mask.filter(ImageFilter.GaussianBlur(int(2.6 * S)))
        glow_mask = glow_mask.point(lambda v: min(255, int(v * 1.4)))
        glow_tile = Image.new("RGBA", (w, h), light_col + (0,))
        glow_tile.putalpha(glow_mask)
        sprite = Image.alpha_composite(sprite, glow_tile)
        d = ImageDraw.Draw(sprite)

    for lx, ly in light_positions:
        r = 1.7 * S
        d.ellipse([lx - r, ly - r, lx + r, ly + r], fill=light_col + (255,))

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _garland_sprite_cache[night_mode] = sprite
    return sprite


def _get_harvest_sprite(night_mode, glow_level, seed=21):
    """A single slice of pumpkin pie - crust, filling, whipped cream, no
    plate or stand, nothing else with it. Modeled directly on the classic
    flat-icon pie slice: a curved, tapering crust band (thin up by the
    cream, thicker toward the bottom) with a small separate crust tail,
    a bold uniform dark outline on every shape, a two-lobe whipped cream
    swirl, and a little seed texture on the filling. Only the filling
    face and the whipped cream glow - the warm ambient halo is built from
    those two shapes specifically, not the crust, so the light reads as
    coming off the pie's contents rather than the pie as an object.
    `seed` gives the left and right copy their own slight offset so they
    don't read as one sprite mirrored twice."""
    key = (night_mode, glow_level, seed)
    cached = _harvest_sprite_cache.get(key)
    if cached is not None:
        return cached

    rnd = random.Random(seed)
    S = 8
    pad = 12 * S
    cw, ch = 58 * S, 40 * S
    w, h = cw + pad * 2, ch + pad * 2
    ox = pad + rnd.uniform(-1.5, 1.5) * S   # the per-copy offset
    oy = pad

    def P(x, y):
        return (ox + x, oy + y)

    crust_col = (PIE_CRUST_NIGHT if night_mode else PIE_CRUST_DAY) + (255,)
    filling_col = (PIE_FILLING_NIGHT if night_mode else PIE_FILLING_DAY) + (255,)
    outline_w = max(2, int(S * 0.45))

    # The crust's outer silhouette: a point (the cut tip), a fairly
    # straight top edge (the knife cut), a curved crust edge bulging out
    # to the right, and a small separate triangular crust tail at the
    # bottom before the nearly-flat bottom edge runs back to the tip.
    tip = P(2 * S, 30 * S)
    top_end = P(42 * S, 3 * S)
    arc_cx, arc_cy = 42 * S, 18 * S
    arc_r = 15 * S
    n_steps = 22
    angles = [-90 + i * (180.0 / n_steps) for i in range(n_steps + 1)]
    arc_pts = [P(arc_cx + arc_r * math.cos(math.radians(a)),
                 arc_cy + arc_r * math.sin(math.radians(a))) for a in angles]
    flap_tip = P(46 * S, 34.5 * S)
    flap_notch = P(38 * S, 31.5 * S)
    crust_outline = [tip, top_end] + arc_pts[1:] + [flap_tip, flap_notch]

    # The filling/crust boundary - the same curve, but the crust band it
    # leaves behind tapers: thin near the top (by the cream) and
    # noticeably thicker toward the bottom, which is what actually sells
    # "crust" rather than a flat two-tone triangle.
    inset_pts = []
    for i, a in enumerate(angles):
        frac = i / float(n_steps)
        band = 3 * S + frac * 7 * S
        r = arc_r - band
        inset_pts.append(P(arc_cx + r * math.cos(math.radians(a)), arc_cy + r * math.sin(math.radians(a))))
    filling_poly = [tip, top_end] + inset_pts[1:]

    # Whipped cream - two rounded lobes (a wide, flattish base mound and
    # a smaller rounder coil on top) overlapping enough to read as one
    # continuous swirl rather than two stacked balls.
    cream_base = P(32 * S, 4 * S)
    cream_blobs = [
        (cream_base[0], cream_base[1] + 2 * S, 13 * S, 7.5 * S),
        (cream_base[0] - 3.5 * S, cream_base[1] - 6 * S, 8.5 * S, 7.5 * S),
    ]

    # Glow first - built ONLY from the filling face and the cream, then
    # blurred and composited behind everything else, same "blurred mask
    # behind, crisp shape on top" technique used all over this file, just
    # with a slow steady breathing level instead of a flicker (a pie
    # isn't guttering like a candle).
    glow_src = Image.new("L", (w, h), 0)
    gd = ImageDraw.Draw(glow_src)
    gd.polygon(filling_poly, fill=255)
    for bx, by, brx, bry in cream_blobs:
        gd.ellipse([bx - brx, by - bry, bx + brx, by + bry], fill=255)

    lit = 0.55 + 0.45 * (glow_level / float(PIE_GLOW_STEPS - 1))
    glow_mask = glow_src.filter(ImageFilter.GaussianBlur(int(3.4 * S)))
    glow_boost = int(min(255, (215 if night_mode else 80) * lit))
    glow_mask = glow_mask.point(lambda v: min(255, int(v * glow_boost / 255)))
    glow_tile = Image.new("RGBA", (w, h), PIE_GLOW + (0,))
    glow_tile.putalpha(glow_mask)

    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    d.polygon(crust_outline, fill=crust_col, outline=PIE_OUTLINE + (255,), width=outline_w)
    d.polygon(filling_poly, fill=filling_col, outline=PIE_OUTLINE + (255,), width=outline_w)

    # A little seed/graininess texture on the filling face.
    dot_col = tuple(int(c * 0.8) for c in filling_col[:3]) + (210,)
    for fx, fy in ((15, 24), (23, 15), (29, 25), (19, 29), (25, 19), (11, 27), (20, 22)):
        dot_x, dot_y = P(fx * S, fy * S)
        r = 0.75 * S
        d.ellipse([dot_x - r, dot_y - r, dot_x + r, dot_y + r], fill=dot_col)

    for bx, by, brx, bry in cream_blobs:
        d.ellipse([bx - brx, by - bry, bx + brx, by + bry], fill=PIE_CREAM + (255,),
                  outline=PIE_OUTLINE + (255,), width=outline_w)
    # A shallow swirl-groove arc on each lobe, so the fold in the cream
    # reads even within a single lobe, not just at the seam between them.
    for bx, by, brx, bry in cream_blobs:
        d.arc([bx - brx * 0.75, by - bry * 0.7, bx + brx * 0.75, by + bry * 0.9],
              start=200, end=340, fill=PIE_CREAM_SHADE + (255,), width=max(1, int(S * 0.35)))

    final = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    final = Image.alpha_composite(final, glow_tile)
    final = Image.alpha_composite(final, sprite)

    final = final.resize((w // S, h // S), Image.LANCZOS)
    if final.height > HARVEST_MAX_HEIGHT:
        scale = HARVEST_MAX_HEIGHT / final.height
        final = final.resize((max(1, int(final.width * scale)), HARVEST_MAX_HEIGHT), Image.LANCZOS)

    _harvest_sprite_cache[key] = final
    return final


def draw_harvest_display(canvas, night_mode, t):
    """Two pie slices flanking the logo, same slot as the Christmas trees
    and the jack-o'-lanterns - matches how the other two holidays frame
    the logo rather than sitting as a single centrepiece. A slow, gentle
    breathing on the glow level rather than a flame's flicker cadence -
    this is ambient warmth, not combustion."""
    level_l = int(round((0.5 + 0.5 * math.sin(t * 0.35)) * (PIE_GLOW_STEPS - 1)))
    level_r = int(round((0.5 + 0.5 * math.sin(t * 0.3 + 1.7)) * (PIE_GLOW_STEPS - 1)))
    level_l = max(0, min(PIE_GLOW_STEPS - 1, level_l))
    level_r = max(0, min(PIE_GLOW_STEPS - 1, level_r))
    left = _get_harvest_sprite(night_mode, level_l, seed=21)
    right = _get_harvest_sprite(night_mode, level_r, seed=22)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)


def _oval_feather(d, base_x, base_y, angle, length, width, color):
    """A feather as a true rotated ellipse, computed directly as a polygon
    rather than via Image.rotate - simpler to reason about and to get the
    pivot right. `angle` is the direction the feather points; the ellipse's
    near edge sits at the base point and the far edge extends `length`
    outward along that angle, so it reads as attached rather than floating."""
    cx = base_x + math.cos(angle) * length / 2
    cy = base_y + math.sin(angle) * length / 2
    pts = []
    n = 14
    for i in range(n):
        t = i / n * math.tau
        along = (length / 2) * math.cos(t)
        perp = (width / 2) * math.sin(t)
        wx = cx + along * math.cos(angle) - perp * math.sin(angle)
        wy = cy + along * math.sin(angle) + perp * math.cos(angle)
        pts.append((wx, wy))
    d.polygon(pts, fill=color)


TURKEY_TAIL_COLORS = [
    (168, 62, 34), (208, 128, 34), (196, 154, 40), (128, 76, 40),
]


def _get_turkey_sprite(night_mode, leg_phase):
    """Rebuilt from scratch after the first version didn't read as a turkey
    to anyone it was shown to. Bigger canvas, a real multi-colour fanned
    tail built from true ovals instead of thin triangular wedges (the
    triangles were the main problem - they read as a spiky blob, not
    feathers), and a much more deliberate head: snood, wattle, and beak
    are the features that actually say "turkey" in silhouette, so they
    get real size instead of being an afterthought."""
    key = (night_mode, leg_phase)
    cached = _turkey_sprite_cache.get(key)
    if cached is not None:
        return cached
    S = 5
    w, h = 56 * S, 44 * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    body_col = (168, 108, 62, 255) if night_mode else (128, 78, 42, 255)
    body_shade = tuple(int(c * 0.82) for c in body_col[:3]) + (255,)
    leg_col = (208, 128, 40, 255)
    beak_col = (222, 160, 50, 255)
    wattle_col = (196, 58, 46, 255)

    body_cx, body_cy = 26 * S, 24 * S
    body_w, body_h = 20 * S, 17 * S

    # Tail: six real ovals fanned behind the body (left, since the head
    # faces right), spanning a moderate 110 degrees so no single feather
    # points near-vertical the way the widest spread did in the first
    # attempt. Alternating through a proper autumn palette rather than
    # just two tones - this is doing a lot of the "turkey" signalling on
    # its own, the way it does on every hand-traced construction-paper
    # turkey.
    tail_base_x = body_cx - body_w * 0.32
    tail_base_y = body_cy
    n_feathers = 6
    for i in range(n_feathers):
        ang = math.radians(180 + (i - (n_feathers - 1) / 2) * (110 / (n_feathers - 1)))
        col = TURKEY_TAIL_COLORS[i % len(TURKEY_TAIL_COLORS)] + (255,)
        _oval_feather(d, tail_base_x, tail_base_y, ang, 22 * S, 8 * S, col)
    # A second, shorter inner row on top so the fan has real depth instead
    # of reading as one flat layer.
    for i in range(n_feathers - 1):
        ang = math.radians(180 + (i + 0.5 - (n_feathers - 1) / 2) * (110 / (n_feathers - 1)))
        col = TURKEY_TAIL_COLORS[(i + 2) % len(TURKEY_TAIL_COLORS)] + (255,)
        _oval_feather(d, tail_base_x, tail_base_y, ang, 15 * S, 6 * S, col)

    # Body - a genuinely round/plump ellipse, not egg-shaped, which is
    # closer to how a turkey's body silhouette actually reads.
    d.ellipse([body_cx - body_w / 2, body_cy - body_h / 2,
               body_cx + body_w / 2, body_cy + body_h / 2], fill=body_col)
    # Wing crease for a touch of form.
    d.arc([body_cx - body_w * 0.38, body_cy - body_h * 0.3,
           body_cx + body_w * 0.15, body_cy + body_h * 0.55],
          start=200, end=340, fill=body_shade, width=max(1, int(S * 0.7)))

    # Neck and head - proportioned bigger relative to the body than the
    # first pass, since a too-small head was part of why it didn't read.
    neck_x, neck_y = body_cx + body_w * 0.42, body_cy - body_h * 0.42
    head_x, head_y = neck_x + 4 * S, neck_y - 4 * S
    d.line([(body_cx + body_w * 0.28, body_cy - body_h * 0.15), (head_x, head_y)],
           fill=body_col, width=int(4 * S))
    head_r = 5 * S
    d.ellipse([head_x - head_r, head_y - head_r, head_x + head_r, head_y + head_r], fill=body_col)

    # Beak, snood (the droop over the beak), wattle (hangs below).
    beak_tip = (head_x + head_r + 3.5 * S, head_y + 0.5 * S)
    d.polygon([(head_x + head_r - S, head_y - 1.5 * S), beak_tip,
               (head_x + head_r - S, head_y + 2 * S)], fill=beak_col)
    d.line([(head_x + head_r - 1.5 * S, head_y - 1.5 * S),
            (head_x + head_r + 1 * S, head_y + 0.5 * S)], fill=wattle_col, width=int(1.6 * S))
    d.polygon([
        (head_x + head_r * 0.6, head_y + head_r * 0.5),
        (head_x + head_r * 0.3, head_y + head_r * 1.7),
        (head_x + head_r * 1.0, head_y + head_r * 0.9),
    ], fill=wattle_col)

    # Legs - short and stubby (a real turkey's legs barely show below the
    # body), each with a small three-toe foot rather than a bare line end.
    for sign, lift in ((-1, leg_phase), (1, 1 - leg_phase)):
        lx = body_cx + sign * body_w * 0.18
        ly = body_cy + body_h * 0.46
        foot_y = ly + (6 * S - lift * 2 * S)
        d.line([(lx, ly), (lx, foot_y)], fill=leg_col, width=int(2.2 * S))
        for toe in (-1, 0, 1):
            d.line([(lx, foot_y), (lx + toe * 2.2 * S, foot_y + 2.4 * S)],
                   fill=leg_col, width=max(1, int(S * 0.7)))

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _turkey_sprite_cache[key] = sprite
    return sprite


class TurkeyWalk:
    """Ground-level crossing, same easter-egg cadence as Santa's sleigh -
    a slow horizontal pass with a strutting bob, on its own random
    schedule. Only easter egg this holiday, so no mutual-exclusion
    bookkeeping needed the way the Halloween pair required."""

    BAND_Y = HEIGHT - 40
    SPEED = 34.0   # px/sec - slower than the bats/sleigh, this one's walking

    def __init__(self):
        self.x = None
        self.next_at = time.time() + random.uniform(300, 720)

    def active(self):
        return self.x is not None

    def maybe_start(self, now_ts):
        if self.x is None and now_ts >= self.next_at:
            self.x = float(-40)

    def step(self, dt):
        if self.x is None:
            return
        self.x += self.SPEED * dt
        if self.x > WIDTH + 40:
            self.x = None
            self.next_at = time.time() + random.uniform(300, 720)

    def draw(self, canvas, night_mode, t):
        if self.x is None:
            return
        leg_phase = 0.5 + 0.5 * math.sin(t * 7.0)
        bob = 2.0 * math.sin(t * 7.0)
        sprite = _get_turkey_sprite(night_mode, leg_phase)
        canvas.paste(sprite, (int(self.x - sprite.width / 2), int(self.BAND_Y - sprite.height + bob)),
                    sprite)




class SpiderDrop:
    """Drops from the web on a single thread, hangs a moment, climbs back
    up. Kept shallow on purpose - see the note at the top of this section
    on why a tall drop is more expensive than it looks."""

    DROP_DEPTH = 78
    ANCHOR_X_FRAC = 0.62

    def __init__(self):
        self.state = "idle"
        self.y = 0.0
        self.next_at = time.time() + random.uniform(240, 600)
        self.hold_until = 0.0

    def maybe_start(self, now_ts, other_active=False):
        # Won't start while the other easter egg is already running - a
        # spider dropping right through a passing bat would look like a
        # mistake, not two separate moments. If blocked, it just checks
        # again next frame rather than needing its own retry logic; once
        # the other one finishes this fires on the very next tick.
        if other_active:
            return
        if self.state == "idle" and now_ts >= self.next_at:
            self.state = "dropping"

    def step(self, dt):
        if self.state == "dropping":
            self.y += 90 * dt
            if self.y >= self.DROP_DEPTH:
                self.y = self.DROP_DEPTH
                self.state = "hanging"
                self.hold_until = time.time() + random.uniform(1.6, 3.2)
        elif self.state == "hanging":
            if time.time() >= self.hold_until:
                self.state = "climbing"
        elif self.state == "climbing":
            self.y -= 110 * dt
            if self.y <= 0:
                self.y = 0.0
                self.state = "idle"
                self.next_at = time.time() + random.uniform(240, 600)

    def active(self):
        return self.state != "idle"

    def draw(self, canvas, night_mode, t):
        if not self.active():
            return
        d = ImageDraw.Draw(canvas)
        col = WEB_COLOR_NIGHT if night_mode else WEB_COLOR_DAY
        x = WIDTH * self.ANCHOR_X_FRAC + 3 * math.sin(t * 2.2)
        top_y = 12
        d.line([(x, top_y), (x, top_y + self.y)], fill=col, width=1)
        spider = _get_spider_sprite(night_mode)
        canvas.paste(spider, (int(x - spider.width / 2), int(top_y + self.y - 4)), spider)


def _get_bat_sprite(night_mode, wing_up):
    key = (night_mode, wing_up)
    cached = _bat_sprite_cache.get(key)
    if cached is not None:
        return cached
    S = 4
    w, h = 26 * S, 16 * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    ink = (BAT_COLOR_NIGHT if night_mode else BAT_COLOR_DAY) + (255,)
    cx, cy = w // 2, h // 2
    d.ellipse([cx - 3 * S, cy - 2 * S, cx + 3 * S, cy + 3 * S], fill=ink)
    for sign in (-1, 1):
        tip_y = cy - (8 * S if wing_up else 1 * S)
        d.polygon([
            (cx, cy - 1 * S),
            (cx + sign * 9 * S, cy - 3 * S),
            (cx + sign * 12 * S, tip_y),
            (cx + sign * 6 * S, cy + 2 * S),
        ], fill=ink)
    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _bat_sprite_cache[key] = sprite
    return sprite


class BatFlock:
    """A handful of bats flutter across in a loose group, each with its own
    bob and flap timing so they don't read as one sprite copy-pasted."""

    COUNT = 3
    BAND_TOP = 34
    BAND_H = 46

    def __init__(self):
        self.active = False
        self.progress = 0.0
        self.next_at = time.time() + random.uniform(300, 720)
        self.offsets = [random.uniform(-14, 14) for _ in range(self.COUNT)]
        self.phases = [random.uniform(0, math.tau) for _ in range(self.COUNT)]
        self.lags = [i * 0.12 for i in range(self.COUNT)]

    def maybe_start(self, now_ts, other_active=False):
        if other_active:
            return
        if not self.active and now_ts >= self.next_at:
            self.active = True
            self.progress = -0.15

    def step(self, dt):
        if not self.active:
            return
        self.progress += dt * 0.16
        if self.progress > 1.2:
            self.active = False
            self.next_at = time.time() + random.uniform(300, 720)

    def draw(self, canvas, night_mode, t):
        if not self.active:
            return
        for i in range(self.COUNT):
            p = self.progress - self.lags[i]
            if p < -0.2 or p > 1.2:
                continue
            x = -30 + (WIDTH + 60) * p
            y = self.BAND_TOP + self.BAND_H / 2 + self.offsets[i] + 10 * math.sin(t * 2.6 + self.phases[i])
            wing_up = int(t * 9 + i) % 2 == 0
            bat = _get_bat_sprite(night_mode, wing_up)
            canvas.paste(bat, (int(x - bat.width / 2), int(y - bat.height / 2)), bat)



# ======================================================================
# Valentine's dressing - a "BE MINE" pennant banner with hearts strung
# alongside it, a candle with hearts clustered at its base flanking the
# logo, and one easter egg: a little burst of hearts on each outer margin
# of the clock, well clear of both the digits and the logo. Same rules as
# every other set here: static where nothing needs to move, cached
# sprites, moving pieces kept to a narrow band.
#
# Unlike Halloween/Thanksgiving/Christmas, this one isn't active for its
# whole calendar month - Valentine's doesn't have a month-long decorating
# tradition the way those three do, so it runs on a tighter window via
# _in_date_window() instead of a bare month check.
# ======================================================================

VALENTINE_MODE = "auto"   # "auto" (Feb 14, 2wk before/3d after) | "on" | "off"

HEART_COLORS = [(206, 48, 62), (232, 96, 112), (240, 150, 164)]
HEART_COLOR_WHITE = (238, 228, 214)
CANDY_PINK = (224, 130, 150)
BANNER_TEXT = "BE MINE"

HEART_FLICKER_STEPS = 5
VALENTINE_MAX_HEIGHT = 54   # same slot budget as every other flanking display

_banner_sprite_cache = {}
_valentine_sprite_cache = {}
_heart_particle_cache = {}


def valentine_active():
    forced = _theme_forced("valentines")
    if forced is not None:
        return forced
    if VALENTINE_MODE == "on":
        return True
    if VALENTINE_MODE == "off":
        return False
    return _in_date_window(2, 14, days_before=14, days_after=3)


def _heart_polygon(cx, cy, size, angle=0.0):
    """A heart as two circles plus a point, rotated as one unit - built as
    a fixed set of parametric points around the classic heart curve rather
    than assembled from separate primitives, so it rotates cleanly as a
    single shape."""
    pts = []
    n = 24
    for i in range(n):
        tt = i / n * math.tau
        hx = 16 * (math.sin(tt) ** 3)
        hy = -(13 * math.cos(tt) - 5 * math.cos(2 * tt) - 2 * math.cos(3 * tt) - math.cos(4 * tt))
        hx *= size / 16.0
        hy *= size / 16.0
        rx = hx * math.cos(angle) - hy * math.sin(angle)
        ry = hx * math.sin(angle) + hy * math.cos(angle)
        pts.append((cx + rx, cy + ry))
    return pts


def _get_banner_sprite(night_mode):
    """A string of pink hearts along a sagging cord - same construction as
    the light string, the web, and the leaf garland, drawn once and pasted
    from then on. At night each heart gets a soft glow behind it (built as
    a single blurred mask covering every heart at once, not per-heart -
    cheaper and gives a nicer continuous warm line along the string rather
    than isolated separate halos)."""
    cached = _banner_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    S = 3
    band_h = 50
    w, h = WIDTH * S, band_h * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    cord_col = ((110, 96, 80) if not night_mode else (138, 122, 100)) + (220,)

    def sag_y(xf, sag):
        return (8 + sag * math.sin(math.pi * xf)) * S

    pts = [(xf * w, sag_y(xf, 14)) for xf in [i / 48.0 for i in range(49)]]
    d.line(pts, fill=cord_col, width=max(1, int(S * 0.8)))

    n_hearts = 22
    heart_cols = HEART_COLORS + [HEART_COLOR_WHITE]
    heart_positions = []
    for i in range(n_hearts):
        xf = (i + 0.5) / n_hearts
        x = xf * w
        y = sag_y(xf, 14) + 5 * S
        size = (3.6 + (i % 3) * 0.5) * S
        heart_positions.append((x, y, size, heart_cols[i % len(heart_cols)]))

    if night_mode:
        mask = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(mask)
        for x, y, size, _ in heart_positions:
            md.polygon(_heart_polygon(x, y, size * 1.4), fill=255)
        glow_mask = mask.filter(ImageFilter.GaussianBlur(int(2.2 * S)))
        glow_mask = glow_mask.point(lambda v: min(255, int(v * 1.3)))
        glow_tile = Image.new("RGBA", (w, h), (232, 96, 120, 0))
        glow_tile.putalpha(glow_mask)
        sprite = Image.alpha_composite(sprite, glow_tile)
        d = ImageDraw.Draw(sprite)

    for x, y, size, col in heart_positions:
        d.polygon(_heart_polygon(x, y, size), fill=col + (255,))

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _banner_sprite_cache[night_mode] = sprite
    return sprite


def _get_valentine_sprite(night_mode, glow_level, seed=31):
    """Just a glowing heart flanking the logo - simpler than the earlier
    chocolate-box version, which had a gold ribbon that didn't fit the
    rest of the palette. Same flicker/quantised-glow technique as every
    other flanking display, just a plain heart shape rather than a scene."""
    key = (night_mode, glow_level, seed)
    cached = _valentine_sprite_cache.get(key)
    if cached is not None:
        return cached

    rnd = random.Random(seed)
    S = 5
    w, h = 48 * S, 48 * S
    cx, cy = w // 2, h // 2
    size = 15 * S

    heart_col = rnd.choice(HEART_COLORS)
    glow_col = tuple(min(255, int(c2 * 1.25 + 30)) for c2 in heart_col)

    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(_heart_polygon(cx, cy, size), fill=255)

    lit = 0.55 + 0.45 * (glow_level / float(HEART_FLICKER_STEPS - 1))
    glow_mask = mask.filter(ImageFilter.GaussianBlur(int(4.4 * S)))
    glow_boost = int(min(255, (215 if night_mode else 90) * lit))
    glow_mask = glow_mask.point(lambda v: min(255, int(v * glow_boost / 255)))
    glow_tile = Image.new("RGBA", (w, h), glow_col + (0,))
    glow_tile.putalpha(glow_mask)

    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sprite = Image.alpha_composite(sprite, glow_tile)
    sprite.paste(Image.new("RGBA", (w, h), heart_col + (255,)), (0, 0), mask)

    # A soft highlight near the top-left lobe for a touch of shine.
    hl_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(hl_mask).ellipse([cx - size * 0.55, cy - size * 0.5, cx, cy], fill=110)
    hl_mask = ImageChops.multiply(hl_mask, mask)
    sprite.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (0, 0), hl_mask)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    if sprite.height > VALENTINE_MAX_HEIGHT:
        scale = VALENTINE_MAX_HEIGHT / sprite.height
        sprite = sprite.resize((max(1, int(sprite.width * scale)), VALENTINE_MAX_HEIGHT), Image.LANCZOS)

    _valentine_sprite_cache[key] = sprite
    return sprite


def draw_valentine_display(canvas, night_mode, t):
    level_l = int(round((0.5 + 0.5 * math.sin(t * 0.9) + 0.15 * math.sin(t * 3.1)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_r = int(round((0.5 + 0.5 * math.sin(t * 0.8 + 1.7) + 0.15 * math.sin(t * 2.7)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_l = max(0, min(HEART_FLICKER_STEPS - 1, level_l))
    level_r = max(0, min(HEART_FLICKER_STEPS - 1, level_r))
    left = _get_valentine_sprite(night_mode, level_l, seed=31)
    right = _get_valentine_sprite(night_mode, level_r, seed=32)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)


def _get_heart_particle(night_mode, size_step):
    key = (night_mode, size_step)
    cached = _heart_particle_cache.get(key)
    if cached is not None:
        return cached
    S = 4
    size = (7 + size_step) * S
    pad = int(size * 0.3)
    w = h = int(size * 2 + pad * 2)
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    col = HEART_COLORS[size_step % len(HEART_COLORS)]
    pts = _heart_polygon(w / 2, h / 2, size)
    d.polygon(pts, fill=col + (255,))
    sprite = sprite.resize((max(1, w // S), max(1, h // S)), Image.LANCZOS)
    _heart_particle_cache[key] = sprite
    return sprite


class HeartBurst:
    """A little burst of hearts on each outer margin of the clock - well
    clear of the digits (which sit centred) and the logo/candles (which
    sit at the bottom). Pops a few hearts per side, each rising a short
    distance and fading, then resets. Only easter egg this holiday, so
    no mutual-exclusion bookkeeping needed."""

    BAND_Y = 118
    MARGIN_X = 34
    RISE = 26
    DURATION = 1.9
    HEARTS_PER_SIDE = 3

    def __init__(self):
        self.active = False
        self.elapsed = 0.0
        self.next_at = time.time() + random.uniform(240, 560)
        self.seeds = [random.uniform(0, 1) for _ in range(self.HEARTS_PER_SIDE)]

    def maybe_start(self, now_ts):
        if not self.active and now_ts >= self.next_at:
            self.active = True
            self.elapsed = 0.0

    def step(self, dt):
        if not self.active:
            return
        self.elapsed += dt
        if self.elapsed > self.DURATION:
            self.active = False
            self.next_at = time.time() + random.uniform(240, 560)

    def _draw_side(self, canvas, night_mode, x_base, sign):
        for i in range(self.HEARTS_PER_SIDE):
            start = self.seeds[i] * 0.5
            local_t = self.elapsed - start
            if local_t < 0 or local_t > 1.2:
                continue
            p = local_t / 1.2
            y = self.BAND_Y - self.RISE * p
            x = x_base + sign * 6 * math.sin(p * math.pi * 1.4 + i)
            alpha_p = min(1.0, min(p / 0.25, (1.2 - local_t) / 0.4))
            sprite = _get_heart_particle(night_mode, i)
            if alpha_p < 0.98:
                sprite = sprite.copy()
                r, g, b, a = sprite.split()
                a = a.point(lambda v: int(v * alpha_p))
                sprite = Image.merge("RGBA", (r, g, b, a))
            canvas.paste(sprite, (int(x - sprite.width / 2), int(y - sprite.height / 2)), sprite)

    def draw(self, canvas, night_mode, t):
        if not self.active:
            return
        self._draw_side(canvas, night_mode, self.MARGIN_X, 1)
        self._draw_side(canvas, night_mode, WIDTH - self.MARGIN_X, -1)


# ======================================================================
# 4th of July dressing - patriotic pennant bunting strung across the top
# (with small warm bulbs threaded along the cord so it's actually LIT at
# night, not just colored triangles), a pair of American flags flanking
# the logo, and one easter egg: a firework burst high over the face. Same
# rules as every other set here: static where nothing needs to move,
# cached sprites, moving/animated pieces kept small and quantised rather
# than redrawn from scratch every frame.
#
# Like Valentine's, this doesn't have a month-long decorating tradition,
# so it runs on a tight window via _in_date_window() rather than a bare
# month check.
# ======================================================================

JULY4_MODE = "auto"   # "auto" (~1 week around July 4) | "on" | "off"

BUNTING_COLORS = [(178, 34, 52), (245, 241, 230), (60, 82, 148)]   # red, white, blue
FLAG_RED = (178, 34, 52)
FLAG_WHITE = (245, 241, 230)
FLAG_BLUE = (60, 82, 148)
FIREWORK_COLORS = [(230, 76, 70), (240, 198, 88), (108, 190, 232), (235, 232, 224), (150, 210, 140)]

FLAG_RIPPLE_STEPS = 8
FLAG_MAX_HEIGHT = 54   # same flanking-slot budget as every other holiday's pair

_bunting_sprite_cache = {}
_flag_sprite_cache = {}
_firework_particle_cache = {}


def july4_active():
    forced = _theme_forced("july4")
    if forced is not None:
        return forced
    if JULY4_MODE == "on":
        return True
    if JULY4_MODE == "off":
        return False
    return _in_date_window(7, 4, days_before=6, days_after=2)


def _get_bunting_sprite(night_mode):
    """Pennant bunting on a sagging cord, same catenary-ish construction as
    the light string / web / garland / heart banner. Threaded with small
    warm bulbs between the pennants - one shared blurred glow mask for all
    of them at once (the light string's trick), so at night it reads as
    one continuous lit line instead of isolated dots, and isn't just
    colored triangles hanging there unlit."""
    cached = _bunting_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    S = 3
    band_h = 48
    w, h = WIDTH * S, band_h * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    cord_col = ((90, 78, 62) if not night_mode else (128, 112, 90)) + (220,)

    def sag_y(xf, sag=10):
        return (6 + sag * math.sin(math.pi * xf)) * S

    n_pennants = 16
    pennant_w, pennant_h = 13 * S, 17 * S

    light_positions = [((i / float(n_pennants)) * w, sag_y(i / float(n_pennants)) + 2 * S)
                        for i in range(n_pennants + 1)]

    if night_mode:
        mask = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(mask)
        for lx, ly in light_positions:
            md.ellipse([lx - 3.4 * S, ly - 3.4 * S, lx + 3.4 * S, ly + 3.4 * S], fill=255)
        glow_mask = mask.filter(ImageFilter.GaussianBlur(int(3.0 * S)))
        glow_tile = Image.new("RGBA", (w, h), (255, 224, 160, 0))
        glow_tile.putalpha(glow_mask)
        sprite = Image.alpha_composite(sprite, glow_tile)
        d = ImageDraw.Draw(sprite)

    pts = [(xf * w, sag_y(xf)) for xf in [i / 48.0 for i in range(49)]]
    d.line(pts, fill=cord_col, width=max(1, int(S * 0.8)))

    for i in range(n_pennants):
        xf = (i + 0.5) / n_pennants
        x = xf * w
        y = sag_y(xf)
        col = BUNTING_COLORS[i % len(BUNTING_COLORS)]
        d.polygon([(x - pennant_w / 2, y), (x + pennant_w / 2, y), (x, y + pennant_h)],
                  fill=col + (255,))
        # A fold line down the middle - reads as hanging cloth rather than
        # a flat cutout, same idea as the candy cane's stripe treatment.
        fold = tuple(int(c * 0.8) for c in col)
        d.line([(x, y + 2 * S), (x, y + pennant_h - 2 * S)], fill=fold + (200,),
               width=max(1, int(S * 0.5)))

    bulb_lit = (255, 240, 205) if night_mode else (250, 235, 190)
    bulb_rim = (120, 96, 60, 180)
    for lx, ly in light_positions:
        d.ellipse([lx - 1.6 * S, ly - 1.6 * S, lx + 1.6 * S, ly + 1.6 * S], fill=bulb_lit + (255,))
        d.ellipse([lx - 1.6 * S, ly - 1.6 * S, lx + 1.6 * S, ly + 1.6 * S], outline=bulb_rim,
                  width=max(1, int(S * 0.3)))

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _bunting_sprite_cache[night_mode] = sprite
    return sprite


def _get_flag_sprite(night_mode, phase_step, seed):
    """A small American flag on a pole - a wavy-edged silhouette (not a
    flat rectangle) so it reads as cloth catching a breeze, built the same
    way the valentine heart's highlight is: draw the full striped/canton
    artwork into a plain rectangle, then paste it through a mask shaped
    like the rippled outline. `phase_step` picks which of a handful of
    ripple frames this is - quantised like every other animated element
    here, not a per-frame recompute."""
    key = (night_mode, phase_step, seed)
    cached = _flag_sprite_cache.get(key)
    if cached is not None:
        return cached

    S = 4
    flag_w, flag_h = 38 * S, 26 * S
    pole_h = 34 * S
    pad = 6 * S
    w, h = int(flag_w + pad * 2 + 8 * S), int(pole_h + pad * 2)
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    pole_col = ((150, 138, 116) if night_mode else (90, 82, 70)) + (255,)
    pole_x = pad
    flag_top = pad
    d.line([(pole_x, flag_top - 2 * S), (pole_x, flag_top + pole_h)], fill=pole_col, width=int(1.6 * S))
    d.ellipse([pole_x - 1.6 * S, flag_top - 2 * S - 1.6 * S,
               pole_x + 1.6 * S, flag_top - 2 * S + 1.6 * S], fill=pole_col)

    phase = (phase_step / float(FLAG_RIPPLE_STEPS)) * math.tau

    n_pts = 9
    right_edge = []
    for i in range(n_pts + 1):
        yf = i / n_pts
        y = flag_top + yf * flag_h
        wave = math.sin(yf * math.pi * 2.2 + phase) * 2.6 * S
        x = pole_x + flag_w + wave
        right_edge.append((x, y))
    outline_pts = [(pole_x, flag_top)] + right_edge + [(pole_x, flag_top + flag_h)]

    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(outline_pts, fill=255)

    body = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    n_rows = 5
    row_h = flag_h / n_rows
    for i in range(n_rows):
        col = FLAG_RED if i % 2 == 0 else FLAG_WHITE
        y0 = flag_top + i * row_h
        bd.rectangle([pole_x, y0, pole_x + flag_w + 8 * S, y0 + row_h + 1], fill=col + (255,))
    canton_w, canton_h = flag_w * 0.42, row_h * 3
    bd.rectangle([pole_x, flag_top, pole_x + canton_w, flag_top + canton_h], fill=FLAG_BLUE + (255,))
    for ry in range(2):
        for rx in range(3):
            sx = pole_x + canton_w * (0.22 + rx * 0.32)
            sy = flag_top + canton_h * (0.28 + ry * 0.5)
            bd.ellipse([sx - 1.1 * S, sy - 1.1 * S, sx + 1.1 * S, sy + 1.1 * S], fill=FLAG_WHITE + (255,))

    sprite.paste(body, (0, 0), mask)

    # A little fold shading on the trailing side of each ripple crest, for
    # some dimensionality rather than a flat-colored cutout.
    shade_mask = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(shade_mask)
    for i in range(n_pts):
        yf0 = i / n_pts
        yf1 = (i + 0.6) / n_pts
        y0 = flag_top + yf0 * flag_h
        y1 = flag_top + yf1 * flag_h
        wv = math.sin(yf0 * math.pi * 2.2 + phase)
        if wv < 0:
            sd.rectangle([pole_x + flag_w * 0.15, y0, pole_x + flag_w + 8 * S, y1], fill=70)
    shade_mask = ImageChops.multiply(shade_mask, mask)
    sprite.paste(Image.new("RGBA", (w, h), (0, 0, 0, 255)), (0, 0), shade_mask)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    if sprite.height > FLAG_MAX_HEIGHT:
        scale = FLAG_MAX_HEIGHT / sprite.height
        sprite = sprite.resize((max(1, int(sprite.width * scale)), FLAG_MAX_HEIGHT), Image.LANCZOS)

    _flag_sprite_cache[key] = sprite
    return sprite


def draw_july4_flags(canvas, night_mode, t):
    """Two flags flanking the logo, same slot the pumpkins/candles/hearts
    use in their respective seasons. Poles planted on the outside, cloth
    waving in toward the logo - mirrored rather than two identical copies,
    each on its own ripple timing so they don't read as one sprite pasted
    twice."""
    phase_l = int(round((t * 1.3) % FLAG_RIPPLE_STEPS))
    phase_r = int(round((t * 1.1 + FLAG_RIPPLE_STEPS / 2.0) % FLAG_RIPPLE_STEPS))
    left = ImageOps.mirror(_get_flag_sprite(night_mode, phase_l, seed=41))
    right = _get_flag_sprite(night_mode, phase_r, seed=42)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)


def _get_spark_particle(color, night_mode):
    key = (color, night_mode)
    cached = _firework_particle_cache.get(key)
    if cached is not None:
        return cached
    S = 4
    r = 2.4 * S
    pad = int(r * 2.6)
    w = h = int(r * 2 + pad * 2)
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    peak_alpha = 235 if night_mode else 130
    glow = _radial_glow(w, h, w / 2, h / 2, r * 2.8, color, peak_alpha)
    sprite = Image.alpha_composite(sprite, glow)
    d = ImageDraw.Draw(sprite)
    d.ellipse([w / 2 - r, h / 2 - r, w / 2 + r, h / 2 + r], fill=color + (255,))
    sprite = sprite.resize((max(1, w // S), max(1, h // S)), Image.LANCZOS)
    _firework_particle_cache[key] = sprite
    return sprite


class Firework:
    """One easter egg for this holiday: a firework burst high over the
    face, well clear of the digits and the logo/flags - a handful of
    sparks thrown out from a point, arcing slightly with gravity, and
    fading out. Only easter egg this holiday, so no mutual-exclusion
    bookkeeping needed the way the Halloween pair required."""

    N_SPARKS = 12
    DURATION = 1.6
    BAND_TOP = 26
    BAND_BOTTOM = 68

    def __init__(self):
        self.active = False
        self.elapsed = 0.0
        self.next_at = time.time() + random.uniform(240, 560)
        self._new_burst()

    def _new_burst(self):
        self.cx = random.uniform(WIDTH * 0.22, WIDTH * 0.78)
        self.cy = random.uniform(self.BAND_TOP, self.BAND_BOTTOM)
        self.radius = random.uniform(28, 40)
        self.color = random.choice(FIREWORK_COLORS)
        self.angles = [i * (math.tau / self.N_SPARKS) + random.uniform(-0.15, 0.15)
                       for i in range(self.N_SPARKS)]
        self.speeds = [random.uniform(0.85, 1.15) for _ in range(self.N_SPARKS)]

    def maybe_start(self, now_ts):
        if not self.active and now_ts >= self.next_at:
            self.active = True
            self.elapsed = 0.0
            self._new_burst()

    def step(self, dt):
        if not self.active:
            return
        self.elapsed += dt
        if self.elapsed > self.DURATION:
            self.active = False
            self.next_at = time.time() + random.uniform(240, 560)

    def draw(self, canvas, night_mode, t):
        if not self.active:
            return
        p = self.elapsed / self.DURATION
        expand = 1.0 - (1.0 - min(1.0, p / 0.4)) ** 2   # quick burst, not a linear crawl
        dist = self.radius * expand
        fade = max(0.0, 1.0 - max(0.0, (p - 0.5) / 0.5))

        # Drawn into one small RGBA tile over just the burst's own footprint
        # rather than straight onto the (non-alpha) canvas, so the trailing
        # streaks can fade with real alpha - the same "build a tile, paste
        # it once" trick the ON AIR dot's glow uses, just for a bigger but
        # still tightly-bounded area.
        span = int(self.radius * 1.35)
        x0, y0 = int(self.cx - span), int(self.cy - span)
        tile_w, tile_h = span * 2, span * 2 + 16
        tile = Image.new("RGBA", (tile_w, tile_h), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)

        trail_col = tuple(min(255, int(c * 0.9) + 20) for c in self.color)
        trail_alpha = int(150 * fade)
        sprite_base = _get_spark_particle(self.color, night_mode)

        for i, ang in enumerate(self.angles):
            r = dist * self.speeds[i]
            x = self.cx + r * math.cos(ang)
            y = self.cy + r * math.sin(ang) + 9 * (p ** 2)   # a little droop, like gravity
            # A short trailing streak back toward the burst's center, so
            # each spark reads as still flying outward rather than sitting
            # on a static ring of dots - the actual motion cue, not just
            # the glow at the tip.
            if trail_alpha > 4 and r > 4:
                inner_r = r * 0.55
                ix = self.cx + inner_r * math.cos(ang)
                iy = self.cy + inner_r * math.sin(ang) + 9 * (p ** 2) * 0.55
                td.line([(ix - x0, iy - y0), (x - x0, y - y0)], fill=trail_col + (trail_alpha,), width=1)
            sprite = sprite_base
            if fade < 0.98:
                sprite = sprite.copy()
                rC, gC, bC, aC = sprite.split()
                aC = aC.point(lambda v: int(v * fade))
                sprite = Image.merge("RGBA", (rC, gC, bC, aC))
            tile.paste(sprite, (int(x - x0 - sprite.width / 2), int(y - y0 - sprite.height / 2)), sprite)

        canvas.paste(tile, (x0, y0), tile)


# ======================================================================
# St. Patrick's dressing - "lucky clover": a shamrock vine garland strung
# across the top, a pair of four-leaf clovers flanking the logo, and one
# easter egg: a rainbow arcing over the face with a shimmering pot of gold
# at one end. Same rules as every other set here: static where nothing
# needs to move, cached sprites, moving pieces kept small.
#
# Like Valentine's and July 4th, this doesn't have a month-long decorating
# tradition, so it runs on a tight window via _in_date_window() rather
# than a bare month check.
# ======================================================================

STPATS_MODE = "auto"   # "auto" (~10 days before March 17 through the day after) | "on" | "off"

CLOVER_GREEN_DAY = (52, 122, 62)
CLOVER_GREEN_NIGHT = (78, 152, 88)
VINE_COL_DAY = (74, 96, 56)
VINE_COL_NIGHT = (104, 130, 80)
GOLD_COL = (232, 186, 64)
GOLD_SHINE = (250, 220, 130)
POT_COL = (46, 40, 38)
RAINBOW_COLORS = [(210, 62, 58), (232, 146, 56), (232, 208, 72),
                   (86, 156, 88), (78, 132, 196), (128, 92, 176)]
CLOVER_MAX_HEIGHT = 54   # same flanking-slot budget as every other holiday's pair

_stpats_garland_sprite_cache = {}
_clover_sprite_cache = {}


def stpats_active():
    forced = _theme_forced("stpats")
    if forced is not None:
        return forced
    if STPATS_MODE == "on":
        return True
    if STPATS_MODE == "off":
        return False
    return _in_date_window(3, 17, days_before=10, days_after=1)


def _draw_clover(draw, cx, cy, leaf_r, fill_col, stem_col, stem_len):
    """Four-leaf clover as four overlapping circular lobes around a centre
    point (the classic flat clover-icon silhouette, deliberately simple -
    a flat silhouette rather than anything faux-3D) plus a short curling
    stem. `draw` is any ImageDraw.Draw (color or mask), so this is shared
    by the garland sprite, the flanking sprite, and mask-building for both."""
    offset = leaf_r * 0.72
    for lx, ly in ((cx - offset, cy - offset), (cx + offset, cy - offset),
                   (cx - offset, cy + offset), (cx + offset, cy + offset)):
        draw.ellipse([lx - leaf_r, ly - leaf_r, lx + leaf_r, ly + leaf_r], fill=fill_col)
    if stem_len > 0:
        steps = 8
        pts = []
        for i in range(steps + 1):
            frac = i / steps
            sx = cx + math.sin(frac * math.pi * 0.5) * leaf_r * 0.5
            sy = cy + frac * stem_len
            pts.append((sx, sy))
        draw.line(pts, fill=stem_col, width=max(1, int(leaf_r * 0.22)), joint="curve")


def _get_stpats_garland_sprite(night_mode):
    """A vine strung with small shamrocks, same sagging-cord construction
    as the light string / web / leaf garland / bunting / banner."""
    cached = _stpats_garland_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    S = 3
    band_h = 48
    w, h = WIDTH * S, band_h * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    vine_col = (VINE_COL_NIGHT if night_mode else VINE_COL_DAY) + (220,)

    def sag_y(xf, sag=12):
        return (7 + sag * math.sin(math.pi * xf)) * S

    pts = [(xf * w, sag_y(xf)) for xf in [i / 48.0 for i in range(49)]]
    d.line(pts, fill=vine_col, width=max(1, int(S * 0.9)))

    n_clovers = 15
    clover_col = (CLOVER_GREEN_NIGHT if night_mode else CLOVER_GREEN_DAY) + (255,)
    positions = [((i + 0.5) / n_clovers * w, sag_y((i + 0.5) / n_clovers) + 6 * S)
                 for i in range(n_clovers)]

    if night_mode:
        mask = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(mask)
        for x, y in positions:
            _draw_clover(md, x, y, 4.4 * S, 255, 0, 0)
        glow_mask = mask.filter(ImageFilter.GaussianBlur(int(2.2 * S)))
        glow_tile = Image.new("RGBA", (w, h), (140, 220, 140, 0))
        glow_tile.putalpha(glow_mask)
        sprite = Image.alpha_composite(sprite, glow_tile)
        d = ImageDraw.Draw(sprite)

    for x, y in positions:
        _draw_clover(d, x, y, 3.6 * S, clover_col, vine_col, 0)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _stpats_garland_sprite_cache[night_mode] = sprite
    return sprite


def _get_clover_sprite(night_mode, glow_level, seed):
    """A single four-leaf clover flanking the logo - same flicker/quantised
    glow technique as every other flanking display."""
    key = (night_mode, glow_level, seed)
    cached = _clover_sprite_cache.get(key)
    if cached is not None:
        return cached

    S = 5
    w, h = 46 * S, 54 * S
    cx, cy = w // 2, int(h * 0.42)
    leaf_r = 9.5 * S

    clover_col = (CLOVER_GREEN_NIGHT if night_mode else CLOVER_GREEN_DAY) + (255,)
    stem_col = (VINE_COL_NIGHT if night_mode else VINE_COL_DAY) + (255,)

    mask = Image.new("L", (w, h), 0)
    _draw_clover(ImageDraw.Draw(mask), cx, cy, leaf_r, 255, 255, 20 * S)

    lit = 0.55 + 0.45 * (glow_level / float(HEART_FLICKER_STEPS - 1))
    glow_mask = mask.filter(ImageFilter.GaussianBlur(int(4.0 * S)))
    glow_boost = int(min(255, (200 if night_mode else 80) * lit))
    glow_mask = glow_mask.point(lambda v: min(255, int(v * glow_boost / 255)))
    glow_tile = Image.new("RGBA", (w, h), (120, 220, 120, 0))
    glow_tile.putalpha(glow_mask)

    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sprite = Image.alpha_composite(sprite, glow_tile)
    body = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    _draw_clover(ImageDraw.Draw(body), cx, cy, leaf_r, clover_col, stem_col, 20 * S)
    sprite = Image.alpha_composite(sprite, body)

    # A soft highlight on the upper-left lobe, same trick as every other
    # flanking sprite's shine.
    hl_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(hl_mask).ellipse([cx - leaf_r * 1.3, cy - leaf_r * 1.3,
                                      cx - leaf_r * 0.2, cy - leaf_r * 0.2], fill=90)
    hl_mask = ImageChops.multiply(hl_mask, mask)
    sprite.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (0, 0), hl_mask)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    if sprite.height > CLOVER_MAX_HEIGHT:
        scale = CLOVER_MAX_HEIGHT / sprite.height
        sprite = sprite.resize((max(1, int(sprite.width * scale)), CLOVER_MAX_HEIGHT), Image.LANCZOS)

    _clover_sprite_cache[key] = sprite
    return sprite


def draw_stpats_display(canvas, night_mode, t):
    level_l = int(round((0.5 + 0.5 * math.sin(t * 0.8) + 0.15 * math.sin(t * 2.6)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_r = int(round((0.5 + 0.5 * math.sin(t * 0.7 + 2.1) + 0.15 * math.sin(t * 3.3)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_l = max(0, min(HEART_FLICKER_STEPS - 1, level_l))
    level_r = max(0, min(HEART_FLICKER_STEPS - 1, level_r))
    left = _get_clover_sprite(night_mode, level_l, seed=61)
    right = _get_clover_sprite(night_mode, level_r, seed=62)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)


class RainbowShimmer:
    """One easter egg for this holiday: a rainbow arcs up over the face,
    well clear of the digits and the logo/clovers, with a small pot of
    gold sitting at one end and a brief sparkle shimmer over it. Only
    easter egg this holiday, so no mutual-exclusion bookkeeping needed the
    way the Halloween pair required."""

    DURATION = 4.2
    ARC_BASE_Y = 92
    ARC_WIDTH = 210
    ARC_HEIGHT = 46
    N_SPARKLES = 6

    def __init__(self):
        self.active = False
        self.elapsed = 0.0
        self.next_at = time.time() + random.uniform(300, 700)
        self._new_arc()

    def _new_arc(self):
        self.cx = random.uniform(WIDTH * 0.32, WIDTH * 0.68)
        self.flip = random.choice((-1, 1))   # which end the pot of gold sits at
        self.sparkle_phases = [random.uniform(0, math.tau) for _ in range(self.N_SPARKLES)]

    def maybe_start(self, now_ts):
        if not self.active and now_ts >= self.next_at:
            self.active = True
            self.elapsed = 0.0
            self._new_arc()

    def step(self, dt):
        if not self.active:
            return
        self.elapsed += dt
        if self.elapsed > self.DURATION:
            self.active = False
            self.next_at = time.time() + random.uniform(300, 700)

    def draw(self, canvas, night_mode, t):
        if not self.active:
            return
        p = self.elapsed / self.DURATION
        rise = min(1.0, p / 0.25)
        fade = 1.0 if p < 0.7 else max(0.0, 1.0 - (p - 0.7) / 0.3)
        alpha_mult = min(rise, fade)
        if alpha_mult <= 0.02:
            return

        pad = 12
        arc_w, arc_h = self.ARC_WIDTH, self.ARC_HEIGHT
        tile_w = arc_w + pad * 2
        tile_h = arc_h * 2 + pad * 2 + 14
        x0 = int(self.cx - tile_w / 2)
        y0 = int(self.ARC_BASE_Y - arc_h - pad)
        tile = Image.new("RGBA", (tile_w, tile_h), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)

        band_w = 3
        ends_y = pad + arc_h
        for bi, col in enumerate(RAINBOW_COLORS):
            inset = bi * (band_w + 1)
            bbox = [pad + inset, pad + inset, tile_w - pad - inset, pad + arc_h * 2 - inset]
            alpha = int(225 * alpha_mult)
            td.arc(bbox, start=180, end=360, fill=col + (alpha,), width=band_w)

        end_x = pad if self.flip > 0 else tile_w - pad
        pw, ph = 15, 10
        td.polygon([(end_x - pw / 2, ends_y - ph), (end_x + pw / 2, ends_y - ph),
                    (end_x + pw / 2 - 2, ends_y), (end_x - pw / 2 + 2, ends_y)],
                   fill=POT_COL + (int(255 * alpha_mult),))
        td.ellipse([end_x - pw / 2, ends_y - ph - 3, end_x + pw / 2, ends_y - ph + 3],
                   fill=GOLD_COL + (int(255 * alpha_mult),))

        if 0.15 < p < 0.85:
            for i in range(self.N_SPARKLES):
                sp_t = t * 3.0 + self.sparkle_phases[i]
                twinkle = 0.5 + 0.5 * math.sin(sp_t)
                if twinkle < 0.55:
                    continue
                sx = end_x + math.cos(self.sparkle_phases[i] * 3) * 10
                sy = ends_y - ph - 4 + math.sin(self.sparkle_phases[i] * 2) * 7
                sr = 1.5 + twinkle * 1.3
                td.ellipse([sx - sr, sy - sr, sx + sr, sy + sr],
                           fill=GOLD_SHINE + (int(200 * alpha_mult * twinkle),))

        canvas.paste(tile, (x0, y0), tile)


# ======================================================================
# Easter dressing - "egg hunt": a pastel ribbon strung with small painted
# eggs across the top, a pair of decorated eggs flanking the logo, and one
# easter egg (fittingly): a bunny hopping across the face, leaving a small
# painted egg behind at each landing. Same rules as every other set here:
# static where nothing needs to move, cached sprites, moving pieces kept
# to a narrow band.
#
# Easter doesn't fall on a fixed calendar date, so its window is anchored
# to a computed Easter Sunday (the standard Anonymous Gregorian/Meeus
# algorithm) rather than the bare month/day _in_date_window() takes for
# every other minor holiday.
# ======================================================================

EASTER_MODE = "auto"   # "auto" (~9 days before Easter Sunday through the Monday after) | "on" | "off"

EASTER_EGG_COLORS = [(232, 178, 196), (186, 214, 232), (232, 224, 168),
                      (196, 224, 188), (214, 196, 232)]
EASTER_RIBBON_DAY = (214, 196, 208)
EASTER_RIBBON_NIGHT = (150, 134, 148)
BUNNY_COLOR_DAY = (168, 150, 140)
BUNNY_COLOR_NIGHT = (198, 184, 174)
BUNNY_TAIL_DAY = (245, 240, 230)
BUNNY_TAIL_NIGHT = (250, 246, 238)
EASTER_MAX_HEIGHT = 54   # same flanking-slot budget as every other holiday's pair

_easter_bunting_sprite_cache = {}
_easter_egg_sprite_cache = {}
_bunny_sprite_cache = {}
_bunny_egg_drop_cache = {}


def _easter_sunday(year):
    """Western (Gregorian) Easter Sunday for a given year - the Anonymous
    Gregorian algorithm (Meeus/Jones/Butcher), the standard closed-form way
    to compute it without a lookup table."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


def easter_active():
    forced = _theme_forced("easter")
    if forced is not None:
        return forced
    if EASTER_MODE == "on":
        return True
    if EASTER_MODE == "off":
        return False
    now = datetime.datetime.now()
    today = now.date()
    easter = _easter_sunday(now.year)
    start = easter - datetime.timedelta(days=9)
    end = easter + datetime.timedelta(days=1)
    return start <= today <= end


def _egg_polygon(cx, cy, w, h):
    """A simple egg outline - narrower toward the top, fuller toward the
    bottom - built as a fixed set of parametric points around the curve,
    same approach as the Valentine's heart, so it fills as one clean
    polygon."""
    pts = []
    n = 20
    for i in range(n):
        tt = i / n * math.tau
        r = 1.0 - 0.22 * max(0.0, math.cos(tt))
        x = math.sin(tt) * (w / 2) * r
        y = -math.cos(tt) * (h / 2)
        pts.append((cx + x, cy + y))
    return pts


def _get_easter_bunting_sprite(night_mode):
    """A pastel ribbon strung with small painted eggs, same sagging-cord
    construction as the light string / web / garland / bunting / banner."""
    cached = _easter_bunting_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    S = 3
    band_h = 50
    w, h = WIDTH * S, band_h * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    ribbon_col = (EASTER_RIBBON_NIGHT if night_mode else EASTER_RIBBON_DAY) + (220,)

    def sag_y(xf, sag=14):
        return (8 + sag * math.sin(math.pi * xf)) * S

    pts = [(xf * w, sag_y(xf)) for xf in [i / 48.0 for i in range(49)]]
    d.line(pts, fill=ribbon_col, width=max(1, int(S * 0.9)))

    n_eggs = 18
    egg_positions = []
    for i in range(n_eggs):
        xf = (i + 0.5) / n_eggs
        x = xf * w
        y = sag_y(xf) + 6 * S
        ew, eh = 7.5 * S, 10 * S
        egg_positions.append((x, y, ew, eh, EASTER_EGG_COLORS[i % len(EASTER_EGG_COLORS)]))

    if night_mode:
        mask = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(mask)
        for x, y, ew, eh, _ in egg_positions:
            md.polygon(_egg_polygon(x, y, ew * 1.5, eh * 1.5), fill=255)
        glow_mask = mask.filter(ImageFilter.GaussianBlur(int(2.4 * S)))
        glow_tile = Image.new("RGBA", (w, h), (232, 210, 220, 0))
        glow_tile.putalpha(glow_mask)
        sprite = Image.alpha_composite(sprite, glow_tile)
        d = ImageDraw.Draw(sprite)

    for x, y, ew, eh, col in egg_positions:
        d.polygon(_egg_polygon(x, y, ew, eh), fill=col + (255,))
        band_col = tuple(max(0, c - 40) for c in col)
        d.line([(x - ew * 0.34, y - eh * 0.02), (x + ew * 0.34, y - eh * 0.02)],
               fill=band_col + (200,), width=max(1, int(S * 0.6)))

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _easter_bunting_sprite_cache[night_mode] = sprite
    return sprite


def _get_easter_egg_sprite(night_mode, glow_level, seed):
    """A single decorated egg flanking the logo - same flicker/quantised
    glow technique as every other flanking display, sized to the same slot
    budget."""
    key = (night_mode, glow_level, seed)
    cached = _easter_egg_sprite_cache.get(key)
    if cached is not None:
        return cached

    rnd = random.Random(seed)
    S = 5
    w, h = 40 * S, 52 * S
    cx, cy = w // 2, h // 2
    ew, eh = 26 * S, 38 * S

    egg_col = rnd.choice(EASTER_EGG_COLORS)
    glow_col = tuple(min(255, int(c2 * 1.2 + 30)) for c2 in egg_col)

    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(_egg_polygon(cx, cy, ew, eh), fill=255)

    lit = 0.55 + 0.45 * (glow_level / float(HEART_FLICKER_STEPS - 1))
    glow_mask = mask.filter(ImageFilter.GaussianBlur(int(4.2 * S)))
    glow_boost = int(min(255, (200 if night_mode else 80) * lit))
    glow_mask = glow_mask.point(lambda v: min(255, int(v * glow_boost / 255)))
    glow_tile = Image.new("RGBA", (w, h), glow_col + (0,))
    glow_tile.putalpha(glow_mask)

    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sprite = Image.alpha_composite(sprite, glow_tile)
    sprite.paste(Image.new("RGBA", (w, h), egg_col + (255,)), (0, 0), mask)

    # A couple of decorative bands, offset so each egg on the pair looks
    # individually painted rather than identical twins.
    band_mask = Image.new("L", (w, h), 0)
    bd = ImageDraw.Draw(band_mask)
    b1 = cy - eh * 0.12
    b2 = cy + eh * 0.2
    bd.line([(cx - ew * 0.42, b1), (cx + ew * 0.42, b1)], fill=200, width=int(2.4 * S))
    bd.ellipse([cx - ew * 0.16, b2 - eh * 0.07, cx + ew * 0.16, b2 + eh * 0.07], fill=180)
    band_mask = ImageChops.multiply(band_mask, mask)
    band_col = tuple(max(0, c - 45) for c in egg_col)
    sprite.paste(Image.new("RGBA", (w, h), band_col + (255,)), (0, 0), band_mask)

    # A soft highlight near the top for a touch of shine, same trick as
    # the Valentine's heart's.
    hl_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(hl_mask).ellipse([cx - ew * 0.3, cy - eh * 0.42, cx + ew * 0.05, cy - eh * 0.1], fill=100)
    hl_mask = ImageChops.multiply(hl_mask, mask)
    sprite.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (0, 0), hl_mask)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    if sprite.height > EASTER_MAX_HEIGHT:
        scale = EASTER_MAX_HEIGHT / sprite.height
        sprite = sprite.resize((max(1, int(sprite.width * scale)), EASTER_MAX_HEIGHT), Image.LANCZOS)

    _easter_egg_sprite_cache[key] = sprite
    return sprite


def draw_easter_display(canvas, night_mode, t):
    level_l = int(round((0.5 + 0.5 * math.sin(t * 0.85) + 0.15 * math.sin(t * 2.9)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_r = int(round((0.5 + 0.5 * math.sin(t * 0.75 + 1.4) + 0.15 * math.sin(t * 2.5)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_l = max(0, min(HEART_FLICKER_STEPS - 1, level_l))
    level_r = max(0, min(HEART_FLICKER_STEPS - 1, level_r))
    left = _get_easter_egg_sprite(night_mode, level_l, seed=51)
    right = _get_easter_egg_sprite(night_mode, level_r, seed=52)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)


def _get_bunny_sprite(night_mode, ear_phase):
    """A simple bunny silhouette - body, head, two ears with a bit of
    flop/twitch tied to ear_phase, a puff tail, a foot - built the same
    flat-silhouette way as the turkey/bat sprites, no faux-3D shading."""
    key = (night_mode, ear_phase)
    cached = _bunny_sprite_cache.get(key)
    if cached is not None:
        return cached
    S = 4
    w, h = 34 * S, 34 * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    ink = (BUNNY_COLOR_NIGHT if night_mode else BUNNY_COLOR_DAY) + (255,)
    cx, cy = w * 0.45, h * 0.62

    d.ellipse([cx - 9 * S, cy - 7 * S, cx + 9 * S, cy + 8 * S], fill=ink)
    hx, hy = cx + 8 * S, cy - 7 * S
    d.ellipse([hx - 6 * S, hy - 6 * S, hx + 6 * S, hy + 6 * S], fill=ink)
    for sign, ph in ((-1, ear_phase), (1, -ear_phase * 0.6)):
        base = (hx + sign * 2 * S, hy - 4 * S)
        mid = (base[0] + sign * 1 * S, base[1] - 6 * S)
        tip = (base[0] + sign * (2 + ph) * S, base[1] - 11 * S)
        d.line([base, mid, tip], fill=ink, width=int(2.6 * S), joint="curve")
    d.ellipse([cx - 11 * S, cy + 2 * S, cx - 7 * S, cy + 6 * S],
              fill=(BUNNY_TAIL_NIGHT if night_mode else BUNNY_TAIL_DAY) + (255,))
    d.ellipse([cx + 2 * S, cy + 6 * S, cx + 13 * S, cy + 10 * S], fill=ink)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _bunny_sprite_cache[key] = sprite
    return sprite


def _get_dropped_egg_sprite(size_step):
    key = size_step
    cached = _bunny_egg_drop_cache.get(key)
    if cached is not None:
        return cached
    S = 4
    ew, eh = (5 + size_step) * S, (7 + size_step) * S
    pad = int(max(ew, eh) * 0.3)
    w = h = int(max(ew, eh) * 2 + pad * 2)
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    col = EASTER_EGG_COLORS[size_step % len(EASTER_EGG_COLORS)]
    d.polygon(_egg_polygon(w / 2, h / 2, ew, eh), fill=col + (255,))
    sprite = sprite.resize((max(1, w // S), max(1, h // S)), Image.LANCZOS)
    _bunny_egg_drop_cache[key] = sprite
    return sprite


class BunnyHop:
    """Easter's one easter egg (fittingly): a bunny hops across the bottom
    of the face, leaving a small painted egg behind at each landing. Only
    easter egg this holiday, so no mutual-exclusion bookkeeping needed the
    way the Halloween pair required."""

    BAND_Y = HEIGHT - 40
    SPEED = 46.0        # px/sec average - hops move faster than the turkey's walk
    HOP_PERIOD = 0.55   # seconds per hop cycle
    HOP_HEIGHT = 16
    EGG_LIFETIME = 6.0

    def __init__(self):
        self.x = None
        self.hop_t = 0.0
        self.next_at = time.time() + random.uniform(300, 720)
        self.dropped = []   # list of [x, y, age]
        self._last_hop_index = -1

    def active(self):
        return self.x is not None

    def maybe_start(self, now_ts):
        if self.x is None and now_ts >= self.next_at:
            self.x = float(-30)
            self.hop_t = 0.0
            self._last_hop_index = -1

    def step(self, dt):
        for egg in self.dropped:
            egg[2] += dt
        self.dropped = [e for e in self.dropped if e[2] < self.EGG_LIFETIME]

        if self.x is None:
            return
        self.x += self.SPEED * dt
        self.hop_t += dt
        hop_index = int(self.hop_t / self.HOP_PERIOD)
        if hop_index != self._last_hop_index:
            self._last_hop_index = hop_index
            self.dropped.append([self.x, self.BAND_Y + 4, 0.0])
        if self.x > WIDTH + 30:
            self.x = None
            self.next_at = time.time() + random.uniform(300, 720)

    def draw(self, canvas, night_mode, t):
        for i, (ex, ey, age) in enumerate(self.dropped):
            fade = max(0.0, 1.0 - age / self.EGG_LIFETIME)
            sprite = _get_dropped_egg_sprite(i % 3)
            if fade < 0.98:
                sprite = sprite.copy()
                r, g, b, a = sprite.split()
                a = a.point(lambda v: int(v * fade))
                sprite = Image.merge("RGBA", (r, g, b, a))
            canvas.paste(sprite, (int(ex - sprite.width / 2), int(ey - sprite.height)), sprite)

        if self.x is None:
            return
        phase = (self.hop_t % self.HOP_PERIOD) / self.HOP_PERIOD
        arc = math.sin(phase * math.pi)   # 0 at each landing, peak mid-hop
        lift = arc * self.HOP_HEIGHT
        ear_phase = round(arc * 1.4, 1)
        sprite = _get_bunny_sprite(night_mode, ear_phase)
        canvas.paste(sprite, (int(self.x - sprite.width / 2), int(self.BAND_Y - sprite.height - lift)), sprite)


# ======================================================================
# Birthday dressing - bright pennant bunting across the top (built from
# the same rainbow palette as St. Patrick's pot of gold, just reused for
# a party rather than a holiday), a pair of balloons flanking the logo, a
# name banner in the gap between the bunting and the clock digits, and one
# easter egg: a scatter of confetti drifting down across the top. Same
# rules as every other set here: static where nothing needs to move,
# cached sprites, moving pieces kept small.
#
# Unlike every other theme here, this one isn't gated to a single
# calendar date - BIRTHDAYS (imported from config.py) holds a name plus a
# month/day for each person, and whichever one's day is closest to today
# (within its own short window) gets shown. Two windows can only really
# overlap when two birthdays fall a couple of days apart, which is why
# "closest wins" rather than "first in the list wins".
# ======================================================================

BIRTHDAY_MODE = "auto"   # "auto" (the day before/after each entry in BIRTHDAYS) | "on" | "off"

BIRTHDAY_NAME_COLOR_DAY = (168, 62, 96)
BIRTHDAY_NAME_COLOR_NIGHT = (240, 170, 200)
BALLOON_MAX_HEIGHT = 54   # same flanking-slot budget as every other holiday's pair

_party_bunting_sprite_cache = {}
_balloon_sprite_cache = {}
_birthday_name_font_cache = {}
_confetti_particle_cache = {}


def _date_delta_days(today, month, day):
    """Smallest absolute day distance from `today` to the nearest calendar
    occurrence of month/day - checks last year/this year/next year so it
    stays correct right across the year boundary."""
    best = None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            d = datetime.date(y, month, day)
        except ValueError:
            continue   # Feb 29 in a non-leap year - not needed by any real
                       # entry here, but safe rather than crashing on one.
        dist = abs((d - today).days)
        if best is None or dist < best:
            best = dist
    return best if best is not None else 9999


def _active_birthday():
    """Returns (name, month, day) for whichever birthday should be shown
    right now, or None. "on" and the manual knob preview both show
    whichever birthday is soonest, since there's no calendar date to
    anchor a window to in either case."""
    forced = _theme_forced("birthday")
    if forced is False:
        return None
    show_soonest = forced is True or BIRTHDAY_MODE == "on"
    if not show_soonest and BIRTHDAY_MODE == "off":
        return None

    today = datetime.datetime.now().date()
    if show_soonest:
        if not BIRTHDAYS:
            return None
        return min(BIRTHDAYS, key=lambda b: _date_delta_days(today, b[1], b[2]))

    candidates = [b for b in BIRTHDAYS if _in_date_window(b[1], b[2], days_before=1, days_after=1)]
    if not candidates:
        return None
    candidates.sort(key=lambda b: _date_delta_days(today, b[1], b[2]))
    return candidates[0]


def birthday_active():
    return _active_birthday() is not None


def _get_party_bunting_sprite(night_mode):
    """Bright pennant bunting across the top, same sagging-cord
    construction as every other top decoration here - just built from the
    rainbow palette instead of a fixed holiday one, since this isn't tied
    to any single color scheme."""
    cached = _party_bunting_sprite_cache.get(night_mode)
    if cached is not None:
        return cached

    S = 3
    band_h = 48
    w, h = WIDTH * S, band_h * S
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)

    cord_col = ((90, 78, 62) if not night_mode else (128, 112, 90)) + (220,)

    def sag_y(xf, sag=10):
        return (6 + sag * math.sin(math.pi * xf)) * S

    n_pennants = 16
    pennant_w, pennant_h = 13 * S, 17 * S
    light_positions = [((i / float(n_pennants)) * w, sag_y(i / float(n_pennants)) + 2 * S)
                        for i in range(n_pennants + 1)]

    if night_mode:
        mask = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(mask)
        for lx, ly in light_positions:
            md.ellipse([lx - 3.4 * S, ly - 3.4 * S, lx + 3.4 * S, ly + 3.4 * S], fill=255)
        glow_mask = mask.filter(ImageFilter.GaussianBlur(int(3.0 * S)))
        glow_tile = Image.new("RGBA", (w, h), (255, 224, 160, 0))
        glow_tile.putalpha(glow_mask)
        sprite = Image.alpha_composite(sprite, glow_tile)
        d = ImageDraw.Draw(sprite)

    pts = [(xf * w, sag_y(xf)) for xf in [i / 48.0 for i in range(49)]]
    d.line(pts, fill=cord_col, width=max(1, int(S * 0.8)))

    for i in range(n_pennants):
        xf = (i + 0.5) / n_pennants
        x = xf * w
        y = sag_y(xf)
        col = RAINBOW_COLORS[i % len(RAINBOW_COLORS)]
        d.polygon([(x - pennant_w / 2, y), (x + pennant_w / 2, y), (x, y + pennant_h)], fill=col + (255,))
        fold = tuple(int(c * 0.8) for c in col)
        d.line([(x, y + 2 * S), (x, y + pennant_h - 2 * S)], fill=fold + (200,), width=max(1, int(S * 0.5)))

    if night_mode:
        bulb_lit = (255, 240, 205)
        bulb_rim = (120, 96, 60, 180)
        for lx, ly in light_positions:
            d.ellipse([lx - 1.6 * S, ly - 1.6 * S, lx + 1.6 * S, ly + 1.6 * S], fill=bulb_lit + (255,))
            d.ellipse([lx - 1.6 * S, ly - 1.6 * S, lx + 1.6 * S, ly + 1.6 * S], outline=bulb_rim,
                      width=max(1, int(S * 0.3)))

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    _party_bunting_sprite_cache[night_mode] = sprite
    return sprite


def _get_balloon_sprite(night_mode, glow_level, seed):
    """A single party balloon flanking the logo - round body, a small
    knot, and a light wavy string - same flicker/quantised glow technique
    as every other flanking display."""
    key = (night_mode, glow_level, seed)
    cached = _balloon_sprite_cache.get(key)
    if cached is not None:
        return cached

    rnd = random.Random(seed)
    S = 5
    w, h = 34 * S, 54 * S
    cx, cy = w // 2, int(h * 0.34)
    r = 12 * S

    balloon_col = rnd.choice(RAINBOW_COLORS)
    glow_col = tuple(min(255, int(c2 * 1.2 + 30)) for c2 in balloon_col)

    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([cx - r, cy - r * 1.08, cx + r, cy + r * 1.08], fill=255)
    md.polygon([(cx - 3 * S, cy + r), (cx + 3 * S, cy + r), (cx, cy + r + 5 * S)], fill=255)

    lit = 0.55 + 0.45 * (glow_level / float(HEART_FLICKER_STEPS - 1))
    glow_mask = mask.filter(ImageFilter.GaussianBlur(int(4.0 * S)))
    glow_boost = int(min(255, (200 if night_mode else 80) * lit))
    glow_mask = glow_mask.point(lambda v: min(255, int(v * glow_boost / 255)))
    glow_tile = Image.new("RGBA", (w, h), glow_col + (0,))
    glow_tile.putalpha(glow_mask)

    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sprite = Image.alpha_composite(sprite, glow_tile)
    sprite.paste(Image.new("RGBA", (w, h), balloon_col + (255,)), (0, 0), mask)

    sd = ImageDraw.Draw(sprite)
    steps = 8
    string_bottom = h - 2 * S
    string_top = cy + r + 5 * S
    pts = []
    for i in range(steps + 1):
        frac = i / steps
        sx = cx + math.sin(frac * math.pi * 2.4) * 2.4 * S
        sy = string_top + frac * (string_bottom - string_top)
        pts.append((sx, sy))
    string_col = (CREAM_DIM if night_mode else INK_DIM) + (220,)
    sd.line(pts, fill=string_col, width=max(1, int(S * 0.5)), joint="curve")

    hl_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(hl_mask).ellipse([cx - r * 0.5, cy - r * 0.7, cx, cy - r * 0.15], fill=100)
    hl_mask = ImageChops.multiply(hl_mask, mask)
    sprite.paste(Image.new("RGBA", (w, h), (255, 255, 255, 255)), (0, 0), hl_mask)

    sprite = sprite.resize((w // S, h // S), Image.LANCZOS)
    if sprite.height > BALLOON_MAX_HEIGHT:
        scale = BALLOON_MAX_HEIGHT / sprite.height
        sprite = sprite.resize((max(1, int(sprite.width * scale)), BALLOON_MAX_HEIGHT), Image.LANCZOS)

    _balloon_sprite_cache[key] = sprite
    return sprite


def _get_birthday_name_font(px_size):
    f = _birthday_name_font_cache.get(px_size)
    if f is None:
        f = ImageFont.truetype(FONT, px_size)
        _birthday_name_font_cache[px_size] = f
    return f


def draw_birthday_display(canvas, night_mode, t, name):
    """Two balloons flanking the logo (same slot every holiday's pair
    uses) plus a "Happy Birthday, {name}!" banner in the gap between the
    top bunting (ends ~y=50) and the clock digits (start ~y=100) - the
    same otherwise-empty band every top decoration here relies on being
    clear."""
    level_l = int(round((0.5 + 0.5 * math.sin(t * 0.9) + 0.15 * math.sin(t * 2.4)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_r = int(round((0.5 + 0.5 * math.sin(t * 0.8 + 1.9) + 0.15 * math.sin(t * 3.0)) *
                        (HEART_FLICKER_STEPS - 1)))
    level_l = max(0, min(HEART_FLICKER_STEPS - 1, level_l))
    level_r = max(0, min(HEART_FLICKER_STEPS - 1, level_r))
    left = _get_balloon_sprite(night_mode, level_l, seed=71)
    right = _get_balloon_sprite(night_mode, level_r, seed=72)
    y = HEIGHT - 6 - left.height
    logo_half = LOGO_HOME_WIDTH / 2
    gap = 14
    canvas.paste(left, (int(WIDTH / 2 - logo_half - gap - left.width), int(y)), left)
    canvas.paste(right, (int(WIDTH / 2 + logo_half + gap), int(y)), right)

    text = f"Happy Birthday, {name}!"
    S = 3
    font = _get_birthday_name_font(15 * S)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    bbox = probe.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad = 8 * S
    tile = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    tx, ty = pad - bbox[0], pad - bbox[1]
    col = BIRTHDAY_NAME_COLOR_NIGHT if night_mode else BIRTHDAY_NAME_COLOR_DAY

    if night_mode:
        glow_col = tuple(min(255, int(c * 1.3)) for c in col)
        glow_layer = Image.new("RGBA", tile.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow_layer).text((tx, ty), text, font=font, fill=glow_col + (200,))
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(int(1.4 * S)))
        tile = Image.alpha_composite(tile, glow_layer)

    ImageDraw.Draw(tile).text((tx, ty), text, font=font, fill=col + (255,))
    tile = tile.resize((max(1, tile.width // S), max(1, tile.height // S)), Image.LANCZOS)

    x = int(WIDTH / 2 - tile.width / 2)
    canvas.paste(tile, (x, 60), tile)


def _get_confetti_particle(color, night_mode):
    key = (color, night_mode)
    cached = _confetti_particle_cache.get(key)
    if cached is not None:
        return cached
    S = 4
    size = 3.4 * S
    pad = int(size * 0.6)
    w = h = int(size + pad * 2)
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(sprite).rectangle([pad, pad, pad + size, pad + size], fill=color + (255,))
    sprite = sprite.resize((max(1, w // S), max(1, h // S)), Image.LANCZOS)
    _confetti_particle_cache[key] = sprite
    return sprite


class ConfettiBurst:
    """Birthday's one easter egg: a little scatter of confetti squares
    drifts down across the top of the face, well clear of the digits and
    the logo/balloons, then fades. Only easter egg this holiday, so no
    mutual-exclusion bookkeeping needed the way the Halloween pair
    required."""

    N_PIECES = 10
    DURATION = 2.4
    BAND_TOP = 20
    BAND_BOTTOM = 70
    MARGIN_X = 40

    def __init__(self):
        self.active = False
        self.elapsed = 0.0
        self.next_at = time.time() + random.uniform(240, 560)
        self._new_burst()

    def _new_burst(self):
        self.xs = [random.uniform(self.MARGIN_X, WIDTH - self.MARGIN_X) for _ in range(self.N_PIECES)]
        self.y0s = [random.uniform(self.BAND_TOP, self.BAND_TOP + 10) for _ in range(self.N_PIECES)]
        self.drift = [random.uniform(-10, 10) for _ in range(self.N_PIECES)]
        self.starts = [random.uniform(0, 0.5) for _ in range(self.N_PIECES)]
        self.colors = [random.choice(RAINBOW_COLORS) for _ in range(self.N_PIECES)]

    def maybe_start(self, now_ts):
        if not self.active and now_ts >= self.next_at:
            self.active = True
            self.elapsed = 0.0
            self._new_burst()

    def step(self, dt):
        if not self.active:
            return
        self.elapsed += dt
        if self.elapsed > self.DURATION:
            self.active = False
            self.next_at = time.time() + random.uniform(240, 560)

    def draw(self, canvas, night_mode, t):
        if not self.active:
            return
        for i in range(self.N_PIECES):
            local_t = self.elapsed - self.starts[i]
            if local_t < 0 or local_t > 1.6:
                continue
            p = local_t / 1.6
            y = self.y0s[i] + (self.BAND_BOTTOM - self.y0s[i]) * p
            x = self.xs[i] + self.drift[i] * p
            alpha_p = min(1.0, min(p / 0.15, (1.6 - local_t) / 0.5))
            sprite = _get_confetti_particle(self.colors[i], night_mode)
            if alpha_p < 0.98:
                sprite = sprite.copy()
                r, g, b, a = sprite.split()
                a = a.point(lambda v: int(v * alpha_p))
                sprite = Image.merge("RGBA", (r, g, b, a))
            canvas.paste(sprite, (int(x - sprite.width / 2), int(y - sprite.height / 2)), sprite)


class HolidayString:
    def __init__(self):
        self.sway = StringSway()
        self.phases = [random.uniform(0, math.tau) for _ in range(BULB_COUNT)]
        self.rates = [random.uniform(0.16, 0.33) for _ in range(BULB_COUNT)]
        self.santa_x = None
        self.santa_next = time.time() + random.uniform(600, 1500)

    def _maybe_santa(self, now_ts):
        if self.santa_x is None and now_ts >= self.santa_next:
            self.santa_x = float(WIDTH + 20)
        return self.santa_x is not None

    def draw(self, canvas, t, dt, night_mode):
        sway = self.sway.step(dt)
        sag = STRING_SAG + sway * 5.0
        lean = sway * 3.0

        d = ImageDraw.Draw(canvas)
        # Embossed like the rest of the face - a dark base line with a
        # slightly-offset lighter highlight, rather than a single flat
        # colour. A flat line was nearly invisible against a dark night
        # background, which was making the whole string look unattached.
        wire_shadow = (20, 16, 12) if night_mode else (110, 96, 70)
        wire_lit = (150, 130, 96) if night_mode else (74, 62, 44)

        pts = []
        for i in range(41):
            xf = i / 40.0
            x = xf * WIDTH + lean * math.sin(math.pi * xf)
            pts.append((x, _catenary_y(xf, sag)))
        shadow_pts = [(x, y + 1) for x, y in pts]
        d.line(shadow_pts, fill=wire_shadow, width=3, joint="curve")
        d.line(pts, fill=wire_lit, width=2, joint="curve")

        for i in range(BULB_COUNT):
            xf = (i + 0.5) / BULB_COUNT
            x = xf * WIDTH + lean * math.sin(math.pi * xf)
            wire_y = _catenary_y(xf, sag)
            # bulb_y is where the CAP actually sits - the wire has to reach
            # here, not just to wherever the sprite happens to get pasted.
            bulb_y = wire_y + BULB_DROP

            d.line([(x, wire_y), (x, bulb_y + 2)], fill=wire_lit, width=2)

            # Quantised twinkle - see the note at the top of this section.
            raw = 0.5 + 0.5 * math.sin(t * self.rates[i] + self.phases[i])
            level = int(round(raw * (BULB_BRIGHT_STEPS - 1)))
            sprite = _get_bulb_sprite(BULB_COLORS[i % len(BULB_COLORS)], level, night_mode)
            # Sprite has BULB_SPRITE_PAD of glow margin above the actual cap,
            # so the paste has to start that far above bulb_y for the cap
            # (not the top of the halo) to land where the wire ends - this
            # offset was missing entirely before, which is why the bulbs
            # looked disconnected regardless of how long the lead was.
            canvas.paste(sprite, (int(x - sprite.width / 2), int(bulb_y - BULB_SPRITE_PAD)), sprite)

        now_ts = time.time()
        if self._maybe_santa(now_ts):
            santa = _get_santa_sprite(night_mode)
            y = int(STRING_ANCHOR_Y + STRING_SAG + 34)
            canvas.paste(santa, (int(self.santa_x), y), santa)
            self.santa_x -= 62.0 * dt
            if self.santa_x < -santa.width - 10:
                self.santa_x = None
                self.santa_next = now_ts + random.uniform(600, 1500)


def render_frame(t, night_progress, gauge_alpha, needle_value, lamp_level, bulb_level,
                  digit_roll_progress=None, old_minute=None, new_minute="45", hour_str="8",
                  connected=True, needle_energy=0.0):
    """night_progress: 0 = full day, 1 = full night (drives background/text crossfade).
    gauge_alpha: independent 0..1 - dissolves during the transition, then fades back
    in afterward once night mode has settled, using night-mode colors."""
    global _render_section_count
    _t0 = time.perf_counter()

    day_bg = get_cached_background(False)
    night_bg = get_cached_background(True)
    bg_blend_t = smoothstep(0, 1, night_progress)
    img = Image.blend(day_bg, night_bg, bg_blend_t)
    _t0 = _rf_mark("bg_blend", _t0)

    text_color = blend_color(INK_BLACK, CREAM, bg_blend_t)
    dim_color = blend_color(INK_DIM, CREAM_DIM, bg_blend_t)
    tick_color = dim_color

    # Gauge fade is driven externally now (dissolves during transition,
    # fades back in once settled) - see gauge_alpha parameter

    hour_display = hour_str

    time_font = fonts["clock_big"]
    dummy = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    sample = f"{hour_display}:{new_minute}"
    bbox = dummy.textbbox((0, 0), sample, font=time_font)
    time_h = bbox[3] - bbox[1]
    time_y = (SH - time_h) / 2 - 60 * SCALE

    # Draw hour + colon normally
    bbox_h = dummy.textbbox((0, 0), hour_display, font=time_font)
    bbox_c = dummy.textbbox((0, 0), ":", font=time_font)
    hour_w = bbox_h[2] - bbox_h[0]
    colon_w = bbox_c[2] - bbox_c[0]
    bbox_m = dummy.textbbox((0, 0), new_minute, font=time_font)
    minute_w = bbox_m[2] - bbox_m[0]
    total_w = hour_w + colon_w + minute_w
    start_x = SW / 2 - total_w / 2

    if night_progress > 0.5:
        glow_alpha = int(160 * min(1.0, (night_progress - 0.5) * 2))
        draw_glow_text(img, (start_x, time_y), hour_display, time_font, text_color, glow_alpha=glow_alpha)
        draw_glow_text(img, (start_x + hour_w, time_y), ":", time_font, text_color, glow_alpha=glow_alpha)
    else:
        draw = ImageDraw.Draw(img)
        highlight = blend_color(INK_HIGHLIGHT, CREAM, bg_blend_t)
        draw_embossed_text(draw, (start_x, time_y), hour_display, time_font, text_color, highlight)
        draw_embossed_text(draw, (start_x + hour_w, time_y), ":", time_font, text_color, highlight)

    # Minute - either static or mid-roll
    if digit_roll_progress is not None and old_minute is not None:
        draw_rolling_digit(img, start_x + hour_w + colon_w, time_y, old_minute, new_minute,
                            time_font, text_color, digit_roll_progress, night_progress > 0.5)
    else:
        if night_progress > 0.5:
            glow_alpha = int(160 * min(1.0, (night_progress - 0.5) * 2))
            draw_glow_text(img, (start_x + hour_w + colon_w, time_y), new_minute, time_font,
                            text_color, glow_alpha=glow_alpha)
        else:
            draw = ImageDraw.Draw(img)
            highlight = blend_color(INK_HIGHLIGHT, CREAM, bg_blend_t)
            draw_embossed_text(draw, (start_x + hour_w + colon_w, time_y), new_minute, time_font,
                                text_color, highlight)

    _t0 = _rf_mark("clock_text", _t0)

    draw = ImageDraw.Draw(img)

    _now_for_date = datetime.datetime.now()
    part1, part2 = _now_for_date.strftime("%a").upper(), _now_for_date.strftime("%b %d").upper()
    gap = 22 * SCALE
    date_font = fonts["date"]
    bbox_p1 = draw.textbbox((0, 0), part1, font=date_font)
    bbox_p2 = draw.textbbox((0, 0), part2, font=date_font)
    w1 = bbox_p1[2] - bbox_p1[0]
    w2 = bbox_p2[2] - bbox_p2[0]
    total_w2 = w1 + gap + w2
    start_x2 = (SW - total_w2) / 2
    date_y = SH / 2 + 26 * SCALE
    draw.text((start_x2, date_y), part1, font=date_font, fill=dim_color)
    draw.text((start_x2 + w1 + gap, date_y), part2, font=date_font, fill=dim_color)
    dot_r = 2.2 * SCALE
    dot_cx = start_x2 + w1 + gap / 2
    dot_cy = date_y + (bbox_p1[3] - bbox_p1[1]) / 2 + bbox_p1[1]
    draw.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=dim_color)

    _t0 = _rf_mark("date_text", _t0)

    gauge_top_y = SH / 2 + 100 * SCALE
    gauge_radius = 900 * SCALE
    if gauge_alpha > 0.02:
        gauge_layer, gauge_dy = draw_compass_gauge_layer(SW / 2, gauge_top_y, gauge_radius, needle_value,
                                                20 * SCALE, fonts["scale_label"], tick_color, dim_color,
                                                (SW, SH), night_mode=(night_progress > 0.5), needle_energy=needle_energy)
        img = composite_gauge_with_fade(img, gauge_layer, gauge_alpha, gauge_dy)
        draw = ImageDraw.Draw(img)

    _t0 = _rf_mark("gauge", _t0)

    draw_on_air_indicator(draw, img, SW - 18 * SCALE, 16 * SCALE, fonts["status"],
                           connected, night_progress > 0.5, bulb_level)

    _t0 = _rf_mark("on_air", _t0)

    img = img.resize((WIDTH, HEIGHT), Image.BILINEAR)
    _t0 = _rf_mark("resize", _t0)
    img = ImageEnhance.Brightness(img).enhance(lamp_level)
    _t0 = _rf_mark("brightness", _t0)

    logo_color = blend_color(LOGO_RED_DAY, CREAM, bg_blend_t)
    draw_logo(img, WIDTH / 2, HEIGHT - 62, 95, logo_color, night_progress > 0.5, alpha_mult=lamp_level)
    _t0 = _rf_mark("logo", _t0)

    img = apply_edge_light(img, bg_blend_t)
    _t0 = _rf_mark("edge_light", _t0)
    _render_section_count += 1

    return img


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

# ======================================================================
# PRODUCTION LAYER - Spotify, weather, WiFi, album art screen, main loop
# (everything above this point is the shared visual/rendering module)
# ======================================================================

import spotipy
from spotipy.oauth2 import SpotifyOAuth
from spotipy.exceptions import SpotifyException
import requests
from io import BytesIO
import datetime
import time
import socket
import signal
import sys as _sys
import threading
import logging
from gpiozero import RotaryEncoder, Button as GPIOButton
from evdev import InputDevice, ecodes, list_devices
from config import (SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REDIRECT_URI,
                     WEATHER_API_KEY, WEATHER_CITY)
try:
    # Family birthdays - kept in config.py (never pasted back into chat)
    # rather than in this file, same reasoning as the API keys above.
    # Falls back to an empty list so an old config.py without this entry
    # doesn't crash the radio - the birthday theme just never triggers.
    from config import BIRTHDAYS
except ImportError:
    BIRTHDAYS = []
try:
    # Optional: exact coordinates for the weather lookup. OpenWeatherMap has
    # deprecated looking places up by city name (it still works, but they no
    # longer maintain it), so coordinates are the durable way to ask. Falls
    # back to WEATHER_CITY when these aren't in config.py, so an older
    # config.py keeps working exactly as before.
    from config import WEATHER_LAT, WEATHER_LON
except ImportError:
    WEATHER_LAT = None
    WEATHER_LON = None

TWILIGHT_BUFFER_MINUTES = 15  # applied symmetrically after both sunrise and sunset,
                              # replaces the old sunset-only 30min buffer
WEATHER_POLL_SECONDS = 300
WIFI_CHECK_SECONDS = 30
SPOTIFY_POLL_SECONDS = 3.0          # while the radio itself is playing
SPOTIFY_IDLE_POLL_SECONDS = 5.0     # nothing playing on the radio
# Sanity ceiling on how long we'll honour a Retry-After. Spotify's real value is
# respected up to this; the cap only guards against a nonsense header.
SPOTIFY_MAX_BACKOFF_SECONDS = 6 * 60 * 60
RENDER_DT = 0.15
# Frame pacing. The old fixed `time.sleep(RENDER_DT)` at the bottom of
# main_loop slept a flat 150ms EVERY idle frame on top of however long the
# frame actually took to build - which was the single biggest cost in the
# loop, bigger than rendering and the SPI write combined (~150ms of a
# ~285ms frame was the Pi deliberately idling). Pacing is now adaptive:
# sleep only the remainder of the target frame budget, so the loop runs at
# TARGET_FPS when it can and simply runs flat-out when a frame takes longer
# than the budget. Keeps a ceiling on CPU use without throwing away frames
# the Pi could actually have drawn.
TARGET_FPS = 20.0
TARGET_FRAME_SECONDS = 1.0 / TARGET_FPS
MODE_TRANSITION_SECONDS = 1.8
GAUGE_REAPPEAR_SECONDS = 1.3
# Sweeps use a much softer spring than the live needle so they settle slowly
# and deliberately. stiffness scales damping by sqrt() internally, so the
# overshoot character is unchanged - it just takes longer to get there.
SWEEP_STIFFNESS = 0.30

# retries/status_retries are deliberately 0. spotipy hands urllib3 a Retry
# object, and urllib3's Retry.sleep() honours the server's Retry-After header
# by sleeping the FULL duration inside the request call. A Spotify 429 can ask
# for 4+ hours, which blocks this single-threaded loop completely - it wedges
# the display and stops SIGTERM (and therefore the shutdown animation) from
# being handled. With retries off, a 429 raises straight away and we do our own
# backoff in the network worker while the clock face keeps rendering.
#
# spotipy isn't documented as thread-safe, and this file calls it from several
# threads (the background network worker, the touch reader, the encoder
# callbacks, and the sleep/wake transitions). The one place overlap can do
# real damage is the hourly token refresh: two threads refreshing at the same
# moment both rewrite the token cache file, and a mangled cache file means the
# radio can't sign in to Spotify again until it's re-authorised by hand.
# Serialising just the token lookup rules that out. RLock rather than Lock
# because the SIGTERM handler runs on the main thread and can interrupt that
# same thread partway through a refresh.
_spotify_auth_settings = dict(
    client_id=SPOTIFY_CLIENT_ID,
    client_secret=SPOTIFY_CLIENT_SECRET,
    redirect_uri=SPOTIFY_REDIRECT_URI,
    scope="user-read-currently-playing user-read-playback-state user-modify-playback-state",
    open_browser=False
)
try:
    # spotipy's auth manager waits FOREVER on a token refresh by default. With
    # the lock below, a refresh stuck on a dropped connection would hold up
    # every Spotify call on every thread (and the shutdown animation), so
    # bound it.
    _spotify_auth = SpotifyOAuth(requests_timeout=10, **_spotify_auth_settings)
except TypeError:
    # A spotipy too old to have that option - same behaviour as before.
    _spotify_auth = SpotifyOAuth(**_spotify_auth_settings)
_spotify_token_lock = threading.RLock()
_unlocked_get_access_token = _spotify_auth.get_access_token


def _locked_get_access_token(*args, **kwargs):
    with _spotify_token_lock:
        return _unlocked_get_access_token(*args, **kwargs)


_spotify_auth.get_access_token = _locked_get_access_token

# A plain requests.Session (no spotipy retry adapter). With spotipy's own
# adapter, a 429 surfaced as a generic "Max Retries" error that had thrown
# away Spotify's Retry-After header, so the radio never knew how long it was
# actually banned for, guessed 60s, and kept knocking - which is what turned
# a rate limit into a multi-hour one. A bare session hands the real 429
# response (header included) straight to spotipy's error handling. Requests
# also never retries on its own this way, which the comment above needs.
sp = spotipy.Spotify(
    auth_manager=_spotify_auth,
    requests_session=requests.Session(),
)


# ---------------------------------------------------------------------------
# One shared Spotify rate-limit hold for EVERY call in this file.
#
# Before, only the background poll backed off after a 429 - the knob, touch
# zones, sleep/wake and volume sync all kept calling straight through the ban,
# and every one of those calls tells Spotify the app is still hammering it.
# Every Spotify Web API call in spotipy goes through Spotify._internal_call,
# so guarding that one method covers all of them, including any added later.
# ---------------------------------------------------------------------------
SPOTIFY_UNKNOWN_BACKOFF_START = 60.0     # a 429 with no Retry-After: start here...
SPOTIFY_UNKNOWN_BACKOFF_MAX = 30 * 60.0  # ...and double each time, up to this
_spotify_blocked_until = 0.0
_spotify_unknown_backoff = SPOTIFY_UNKNOWN_BACKOFF_START


class SpotifyHeldOff(SpotifyException):
    """Raised locally, WITHOUT touching the network, while a Spotify rate-limit
    hold is in force. Subclasses SpotifyException with http_status 429 and a
    Retry-After header, so every existing 429 handler treats it the same."""


def _spotify_hold_remaining():
    return max(0.0, _spotify_blocked_until - time.time())


def _note_spotify_rate_limit(exc):
    global _spotify_blocked_until, _spotify_unknown_backoff
    hdrs = getattr(exc, "headers", None) or {}
    raw = hdrs.get("Retry-After") or hdrs.get("retry-after")
    wait = None
    if raw is not None:
        try:
            wait = float(raw)
        except (TypeError, ValueError):
            wait = None
    if wait is None:
        wait = _spotify_unknown_backoff
        _spotify_unknown_backoff = min(_spotify_unknown_backoff * 2, SPOTIFY_UNKNOWN_BACKOFF_MAX)
    wait = max(5.0, min(wait, SPOTIFY_MAX_BACKOFF_SECONDS))
    until = time.time() + wait
    if until > _spotify_blocked_until:
        _spotify_blocked_until = until
        until_text = datetime.datetime.fromtimestamp(until).strftime("%I:%M %p").lstrip("0")
        print(f"Spotify rate limited (429). Holding ALL Spotify calls for {wait:.0f}s "
              f"(until {until_text}). Music sent from a phone still plays; the "
              f"screen and knob controls catch up once the hold ends.")


_unguarded_internal_call = getattr(sp, "_internal_call", None)


def _guarded_internal_call(*args, **kwargs):
    global _spotify_unknown_backoff
    remaining = _spotify_hold_remaining()
    if remaining > 0:
        raise SpotifyHeldOff(429, -1, f"on hold for {remaining:.0f}s more (rate limited)",
                             headers={"Retry-After": str(int(remaining) + 1)})
    try:
        result = _unguarded_internal_call(*args, **kwargs)
    except SpotifyException as exc:
        if getattr(exc, "http_status", None) == 429:
            _note_spotify_rate_limit(exc)
        raise
    _spotify_unknown_backoff = SPOTIFY_UNKNOWN_BACKOFF_START
    return result


if _unguarded_internal_call is not None:
    sp._internal_call = _guarded_internal_call
else:
    # A spotipy without that method (it's internal, so a future version could
    # rename it). Everything still works; the poll still honours 429s itself.
    print("Note: couldn't install the shared Spotify rate-limit hold on this spotipy version.")


def _report_spotify_error(what, exc):
    """Log a failed Spotify control. While a rate-limit hold is on, every knob
    turn and tap would otherwise print its own copy of the same line."""
    if isinstance(exc, SpotifyHeldOff):
        _log_throttled("spotify-hold", f"{what} skipped: Spotify {exc.msg}.", every=120.0)
    else:
        print(f"{what}: {exc}")


class _QuietSpotipyRequestErrors(logging.Filter):
    """spotipy logs every failed API call itself, on top of the exception this
    file already catches and logs (throttled) - so an outage wrote each
    failure to the journal twice, the spotipy copy every 2.5 seconds. Drop
    just those per-request lines; spotipy's other warnings (like not being
    able to save its token cache) still come through."""
    def filter(self, record):
        return not str(record.msg).startswith("HTTP Error for")


logging.getLogger("spotipy.client").addFilter(_QuietSpotipyRequestErrors())


# ---------------------------------------------------------------------------
# Shared network state
#
# Everything that talks to the internet on a timer - the Spotify poll, the
# weather and forecast fetches, the wifi check and the album-art download -
# runs on one background thread (_network_worker_loop, further down). The
# drawing loop only ever READS what that thread last published, so a slow or
# dead connection can't freeze the face. Before this, all of those calls ran
# inline in the drawing loop: every Spotify poll (every 2.5s) stalled the
# animation while it waited on the network, and a bad connection froze the
# screen for seconds at a time.
#
# Each snapshot is a tuple swapped in with a single assignment, so the drawing
# loop always sees one complete, consistent set of values without a lock.
# ---------------------------------------------------------------------------
# (playback, progress_ms at the last good poll, when that reading arrived,
#  when the last good poll happened)
_playback_snapshot = (None, 0.0, 0.0, 0.0)
# (temperature, condition, sunrise, sunset) from the last SUCCESSFUL fetch. A
# failed fetch leaves these alone - it used to wipe them, and no sunrise meant
# "daytime", so one weather hiccup at night flipped the face to the day theme.
_weather_snapshot = (None, None, None, None)
_forecast_snapshot = None
_net_connected = True
_net_wake = threading.Event()        # nudges the worker awake early
_spotify_poll_request_at = None      # when an early Spotify poll was asked for

# Riding out short outages instead of flashing the screen:
WIFI_RECHECK_SECONDS = 5.0           # quick second look after a failed wifi check
WIFI_FAILS_FOR_OFFLINE = 2           # consecutive failed checks before OFF AIR shows
WIFI_OFFLINE_RECHECK_SECONDS = 10.0  # how often to look for the connection coming back
WEATHER_RETRY_SECONDS = 60           # retry sooner than the usual 5 min after a failure
FORECAST_RETRY_SECONDS = 300
SPOTIFY_STALE_GRACE_SECONDS = 20.0   # a missed poll or short outage keeps the last track up
SPOTIFY_STALE_MAX_SECONDS = 300.0    # never show a track longer than this without hearing from Spotify
SPOTIFY_MIN_POLL_GAP = 1.0           # floor between early (requested) polls
SPOTIFY_OFFLINE_POLL_SECONDS = 15.0  # keep trying now and then even when the wifi check says offline
ART_RETRY_SECONDS = 30.0             # retry a failed album-art download this often
SLEEP_POLL_SECONDS = 5.0             # slower Spotify poll while asleep (to notice music being sent here)
SLEEP_SETTLE_SECONDS = 8.0           # right after sleep, "still playing" is just the pause landing
VOLUME_SYNC_QUIET_SECONDS = 4.0      # knob must be idle this long before syncing to Spotify's volume


def _request_spotify_poll(delay=0.0):
    """Ask the network worker for a fresh Spotify reading soon - used after
    a button press (so the screen catches up quickly instead of waiting out
    the normal poll interval) and when a track has just run out."""
    global _spotify_poll_request_at
    when = time.time() + delay
    if _spotify_poll_request_at is None or when < _spotify_poll_request_at:
        _spotify_poll_request_at = when
    _net_wake.set()


_log_last_ts = {}


def _log_throttled(key, message, every=300.0):
    """Print a repeating network error once, then at most every `every`
    seconds while it keeps happening, instead of writing the same line to
    the journal (and the SD card) over and over through an outage."""
    now = time.time()
    last = _log_last_ts.get(key)
    if last is None or now - last >= every:
        _log_last_ts[key] = now
        print(message)


def _log_recovered(key, message):
    if _log_last_ts.pop(key, None) is not None:
        print(message)


def _net_error_text(e):
    """Short description of a failed web request. requests puts the full URL
    - API key included - into its error messages, and those land in the
    journal, which sometimes gets pasted around when debugging. Keep the URL
    out of it."""
    if isinstance(e, requests.exceptions.Timeout):
        return "timed out"
    if isinstance(e, requests.exceptions.ConnectionError):
        return "no connection"
    if isinstance(e, requests.exceptions.RequestException):
        return type(e).__name__
    return f"{type(e).__name__}: {e}"


# Substring match (case-insensitive) against the Spotify Connect device name
# for this Pi's own Spotify receiver (raspotify/librespot). Defaults to
# matching the Pi's hostname ("Radio"), which is raspotify's default device
# name unless it's been set to something else in its own config - check the
# device picker in the Spotify app if this needs adjusting.
SPOTIFY_RADIO_DEVICE_HINT = "radio"

# Default playlist the radio starts from when nothing is queued. This is the
# actual fix for "the knob does nothing after it's been idle": once
# librespot's session lapses its queue is empty, so there is no track to
# resume and transfer_playback/start_playback have nothing to act on. Giving
# Spotify an explicit context to start FROM sidesteps that entirely and makes
# the radio standalone - no phone needed to prime it.
#
# To set this: open the playlist in Spotify -> Share -> Copy link, then take
# the id out of the URL. A link like
#   https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=...
# becomes "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"
# Leave as None to keep the old resume-only behaviour.
DEFAULT_PLAYLIST_URI = "spotify:playlist:3qpj3OcDH8MG5u2Zzhd2Kl"

# Volume the radio comes up at at boot and on wake. The encoder is a
# continuous rotary with no physical end stops, so its position carries no
# information about the real volume - without forcing a known level the
# radio can come back far louder than expected.
STARTUP_VOLUME = 20


# Cache the device id briefly. Every control (volume, skip, play) was
# calling sp.devices() first, which is a full network round-trip on top of
# the control call itself - and the volume knob fires these in bursts.
_device_id_cache = None
_device_id_cache_ts = 0.0
DEVICE_ID_CACHE_SECONDS = 30.0


def _find_radio_device_id(force_refresh=False):
    global _device_id_cache, _device_id_cache_ts
    now = time.time()
    if (not force_refresh and _device_id_cache
            and now - _device_id_cache_ts < DEVICE_ID_CACHE_SECONDS):
        return _device_id_cache
    try:
        devices = sp.devices().get('devices', [])
    except Exception as e:
        _report_spotify_error("Could not list Spotify devices", e)
        return None
    for d in devices:
        if SPOTIFY_RADIO_DEVICE_HINT in (d.get('name') or '').lower():
            _device_id_cache = d.get('id')
            _device_id_cache_ts = now
            return _device_id_cache
    _device_id_cache = None
    return None


def _radio_not_found():
    # During a rate-limit hold the device list simply couldn't be fetched -
    # saying "is raspotify running?" then would point at the wrong problem.
    if _spotify_hold_remaining() <= 0:
        print("Radio's Spotify Connect device not found - is raspotify running?")


def _is_no_active_device(exc):
    text = str(exc).lower()
    return "no_active_device" in text or "no active device" in text


def _is_radio_device(device):
    """Same name match _find_radio_device_id() uses, applied to a device
    Spotify already handed back - no extra API call."""
    return SPOTIFY_RADIO_DEVICE_HINT in ((device or {}).get('name') or '').lower()


def _playback_on_radio(playback):
    """True only when this playback is on the radio itself - not the
    account's phone, car or another speaker. The radio used to show (and act
    on) whatever the account was playing anywhere, so Spotify in the car
    flipped the radio at home to that album art."""
    return bool(playback) and _is_radio_device(playback.get('device'))


def _pause_radio_if_playing():
    """Pause the radio, and ONLY the radio. A bare pause_playback() pauses
    the account's active device wherever it is, so putting the radio to
    sleep (or restarting it after a deploy) could pause music playing in the
    car. Returns False only if Spotify couldn't be reached to check."""
    try:
        current = sp.current_playback()
        if current and current.get('is_playing') and _playback_on_radio(current):
            sp.pause_playback(device_id=(current.get('device') or {}).get('id'))
        return True
    except Exception as e:
        _report_spotify_error("Could not pause the radio", e)
        return False


def _playing_on_another_device():
    try:
        current = sp.current_playback()
    except Exception:
        return False
    return bool(current and current.get('is_playing') and not _playback_on_radio(current))


def _apply_startup_volume(device_id=None):
    """Force a known, modest volume. Called on boot and on wake."""
    global _current_volume, _volume_last_change_ts, _volume_touch_ts
    _current_volume = STARTUP_VOLUME
    _volume_last_change_ts = 0.0
    _volume_touch_ts = time.time()
    device_id = device_id or _find_radio_device_id()
    if device_id is None:
        # Without the radio's own id, sp.volume() would set the volume on
        # whatever device is active - possibly a phone. The local value above
        # still stands and gets pushed on the next real change.
        return
    try:
        sp.volume(STARTUP_VOLUME, device_id=device_id)
    except Exception as e:
        # Nothing playing yet is the normal case at boot - the local value is
        # what matters there, and it gets pushed on the next real change.
        if not _is_no_active_device(e):
            _report_spotify_error("Could not set startup volume", e)


def _wake_radio_device():
    """Re-activate the radio's Connect receiver after it has gone idle.

    raspotify/librespot drops its session after a period of inactivity, so
    the device stays visible to the API but stops being 'active' - every
    control then fails with NO_ACTIVE_DEVICE until something re-activates
    it. transfer_playback is the call that does that; start_playback alone
    can't, because there's no live session for it to resume."""
    device_id = _find_radio_device_id(force_refresh=True)
    if not device_id:
        _radio_not_found()
        return None
    try:
        sp.transfer_playback(device_id, force_play=False)
        time.sleep(0.4)  # give Spotify a moment to register the handover
        return device_id
    except Exception as e:
        _report_spotify_error("Could not wake the radio's Spotify device", e)
        return None


def _spotify_control(action, *args, **kwargs):
    """Run a Spotify control, and if it fails only because the receiver has
    gone idle, wake it and try once more. Without this, the first press
    after ~20 minutes idle always failed and left the radio unusable until
    something else kicked Spotify.

    Waking the receiver means transferring playback to it, though, so it's
    skipped when music is playing on a different device - otherwise turning
    the knob at home could pull music out of the car. Pressing play is the
    one deliberate way to bring music over to the radio."""
    try:
        return action(*args, **kwargs)
    except Exception as e:
        if not _is_no_active_device(e):
            raise
        if _playing_on_another_device():
            print("Music is playing on another device - leaving it there "
                  "(press play on the radio to bring it over).")
            return None
        if _wake_radio_device() is None:
            raise
        return action(*args, **kwargs)


def touch_play_pause():
    try:
        _touch_play_pause()
    except Exception as e:
        _report_spotify_error("Play/pause control failed", e)
    finally:
        # Catch the screen up quickly instead of waiting out the normal poll.
        _request_spotify_poll(0.6)


def _touch_play_pause():
    current = sp.current_playback()
    if current and current.get('is_playing') and _playback_on_radio(current):
        sp.pause_playback(device_id=(current.get('device') or {}).get('id'))
        return

    # Anything else - paused, idle, or playing on a different device - means
    # "play on the radio". Music playing on a phone or in the car gets
    # brought over by the transfer further down. (This used to pause the
    # other device instead, because the radio couldn't tell the difference.)
    device_id = _find_radio_device_id()
    active_device_id = (current.get('device') or {}).get('id') if current else None

    if device_id and not (current and current.get('device')):
        # Device exists but nothing is active - the classic post-idle
        # state, where librespot's queue has lapsed and there is nothing
        # to resume. Hand Spotify an explicit playlist to start from,
        # which is the only reliable way back from cold.
        try:
            sp.transfer_playback(device_id, force_play=False)
            time.sleep(0.4)
            if DEFAULT_PLAYLIST_URI:
                # Start the playlist FIRST, then shuffle - shuffle
                # state applies to whatever's currently active, and
                # calling it before start_playback (the order this used
                # to be in) meant there was no active context yet for
                # it to shuffle. Spotify's own docs/behaviour here is a
                # known rough edge: even with this fixed order, the
                # very first track can still occasionally be whatever
                # track 1 was before shuffle kicks in - the shuffle
                # call reliably turns shuffle ON for the session and
                # everything after, but isn't guaranteed to reshuffle
                # the track already mid-load. Worth knowing before
                # calling this "still broken" off one test.
                sp.start_playback(device_id=device_id,
                                  context_uri=DEFAULT_PLAYLIST_URI)
                try:
                    sp.shuffle(True, device_id=device_id)
                except Exception as e:
                    _report_spotify_error("Could not enable shuffle", e)
            else:
                sp.start_playback(device_id=device_id)
            _apply_startup_volume(device_id)
            return
        except Exception as e:
            _report_spotify_error("Could not start playback on the radio", e)
            return

    if device_id and current and active_device_id == device_id:
        # The radio is already the active device, just paused - a
        # plain resume is all this needs. transfer_playback() here
        # would be transferring a device to itself, which was the bug -
        # it either no-ops or errors instead of actually resuming.
        sp.start_playback(device_id=device_id)
    elif device_id:
        # Nothing active anywhere, or active on a different device -
        # this is the real "wake the radio up" case, which
        # start_playback() alone can't do for a Connect receiver that
        # has never had a session.
        sp.transfer_playback(device_id, force_play=True)
    else:
        _radio_not_found()


def _radio_skip(label, method_name):
    """Next/previous on the radio only. Without the radio's own device id,
    Spotify applies the skip to whatever device is active - it used to skip
    the song on a phone if the radio's receiver couldn't be found."""
    try:
        device_id = _find_radio_device_id()
        if device_id is None:
            _radio_not_found()
            return
        method = getattr(sp, method_name)
        _spotify_control(lambda: method(device_id=device_id))
    except Exception as e:
        _report_spotify_error(f"{label} control failed", e)
    finally:
        _request_spotify_poll(0.6)


def touch_next_track():
    _radio_skip("Next track", "next_track")


def touch_previous_track():
    _radio_skip("Previous track", "previous_track")


# ---------------------------------------------------------------------------
# Rotary encoder - volume (turn), play/pause (single press),
# next track (double press), sleep/wake toggle (~2s hold), theme preview
# (hold the knob down AND twist it - cycles through the holiday themes on
# demand; whatever you land on stays up for the rest of the day/night and
# reverts to normal auto/date behavior at the next sunrise or sunset).
#
# gpiozero pin numbers are BCM GPIO numbers, not physical header pin numbers:
#   CLK -> physical pin 29 -> BCM GPIO5
#   DT  -> physical pin 31 -> BCM GPIO6
#   SW  -> physical pin 33 -> BCM GPIO13
# Callbacks below run on gpiozero's own background thread, not the render
# loop, so a slow Spotify call here never stalls the display.
# ---------------------------------------------------------------------------
ENCODER_CLK_BCM = 5
ENCODER_DT_BCM = 6
ENCODER_SW_BCM = 13

VOLUME_STEP = 4          # percent per detent
VOLUME_DEBOUNCE = 0.25   # seconds of no rotation before we actually call Spotify
DOUBLE_PRESS_WINDOW = 0.35  # seconds to wait for a second press
HOLD_TIME = 2.0          # seconds held = sleep/wake toggle

sleeping = False  # main_loop reads this to blank the display when True
# Stamped on the thread that flips `sleeping` on, BEFORE flipping it, so the
# network worker can never see a new sleep paired with the previous sleep's
# bookkeeping (see its auto-wake check).
_sleep_generation = 0     # bumped every time the radio goes to sleep
_sleep_entered_ts = 0.0   # when the current sleep began
_auto_woke_ts = 0.0       # when incoming music last woke the radio by itself
AUTO_WAKE_HOLD_GRACE = HOLD_TIME + 1.5   # a hold finishing this soon after an auto-wake was a "wake"

_theme_gesture_active = False   # True once a hold+twist has been seen this press
_theme_override_index = 0       # position in THEME_CYCLE while browsing
_theme_step_accum = 0            # detents accumulated toward the next theme change
THEME_STEPS_PER_CHANGE = 3       # detents required to advance one theme - a single
                                  # detent used to jump a full theme, which felt too
                                  # sensitive; now it takes a deliberate twist
# The network worker keeps these current on every successful weather fetch,
# so the encoder's background thread always has a recent sunrise/sunset to
# time a theme preview against without needing to touch the network itself.
_last_sunrise_time = None
_last_sunset_time = None

_current_volume = 50     # the radio's volume percent - set by the knob, and kept matched to
                         # Spotify's real value by the network worker (no extra API calls:
                         # it rides along on the regular playback poll)
_volume_send_timer = None
_press_pending_timer = None
_volume_last_change_ts = 0.0  # main_loop uses this to fade the VU gauge from active back to idle brightness
_volume_touch_ts = 0.0        # last time the radio itself set the volume (knob or startup level)

_encoder = RotaryEncoder(ENCODER_CLK_BCM, ENCODER_DT_BCM, max_steps=0)
_encoder_button = GPIOButton(ENCODER_SW_BCM, pull_up=True, hold_time=HOLD_TIME, bounce_time=0.05)


def _send_volume():
    global _volume_send_timer
    _volume_send_timer = None
    try:
        device_id = _find_radio_device_id()
        if device_id is None:
            # Without the radio's own id, sp.volume() changes whatever device
            # is active - it could turn a phone up or down.
            _radio_not_found()
            return
        _spotify_control(lambda: sp.volume(_current_volume, device_id=device_id))
    except Exception as e:
        _report_spotify_error("Volume control failed", e)


def _adjust_volume(delta):
    global _current_volume, _volume_send_timer, _volume_last_change_ts, _volume_touch_ts
    if sleeping:
        return
    _current_volume = max(0, min(100, _current_volume + delta))
    _volume_last_change_ts = time.time()
    _volume_touch_ts = _volume_last_change_ts
    if _volume_send_timer:
        _volume_send_timer.cancel()
    _volume_send_timer = threading.Timer(VOLUME_DEBOUNCE, _send_volume)
    _volume_send_timer.start()


def _do_single_press():
    global _press_pending_timer
    _press_pending_timer = None
    if sleeping:
        return
    touch_play_pause()


def _do_double_press():
    global _press_pending_timer
    if _press_pending_timer:
        _press_pending_timer.cancel()
        _press_pending_timer = None
    if sleeping:
        return
    touch_next_track()


def _on_encoder_pressed():
    global _press_pending_timer
    if _press_pending_timer is not None:
        _do_double_press()
    else:
        _press_pending_timer = threading.Timer(DOUBLE_PRESS_WINDOW, _do_single_press)
        _press_pending_timer.start()


def _on_encoder_held():
    global sleeping, _press_pending_timer, _sleep_generation, _sleep_entered_ts
    if _press_pending_timer:
        _press_pending_timer.cancel()
        _press_pending_timer = None
    if _theme_gesture_active:
        # This hold was spent browsing themes, not asking to sleep - don't
        # also toggle sleep just because the hold crossed HOLD_TIME.
        return
    if not sleeping and time.time() - _auto_woke_ts < AUTO_WAKE_HOLD_GRACE:
        # Music sent from a phone woke the radio while this hold was in
        # progress - the hold was someone waking it by hand, and that's
        # already happened. Toggling here would put it straight back to
        # sleep and pause the music that was just sent.
        print("Already awake (woke for incoming music) - ignoring this hold")
        return
    # Only flip the flag here - main_loop (the one thread that owns the
    # framebuffer) is responsible for actually playing the transition
    # animation and updating the screen, so two threads never write to
    # the display at the same time.
    if not sleeping:
        _sleep_entered_ts = time.time()
        _sleep_generation += 1
        sleeping = True
    else:
        sleeping = False
    print("Sleep requested" if sleeping else "Wake requested")


def _wake_from_sleep(reason):
    """Wake without the knob - used when music starts playing on the radio
    while it's asleep (someone sent it here from a phone). Sleep used to
    leave that music playing behind a dark screen, with the knob locked out
    of changing the volume. main_loop plays the normal wake animation."""
    global sleeping, _auto_woke_ts
    if sleeping:
        print(f"Waking: {reason}")
        _auto_woke_ts = time.time()   # stamped BEFORE the flag flips (see _on_encoder_held)
        sleeping = False


def _on_encoder_released():
    global _theme_gesture_active, _theme_step_accum
    _theme_gesture_active = False
    _theme_step_accum = 0


def _next_theme_boundary():
    """The next sunrise or sunset from now (whichever comes first), used to
    time a manually-browsed theme back out to auto. Falls back to 12 hours
    out if weather hasn't loaded yet, rather than never expiring."""
    now = datetime.datetime.now()
    candidates = []
    for t in (_last_sunrise_time, _last_sunset_time):
        if t is None:
            continue
        # Same time of day moved onto today first. The raw fetched datetime
        # broke once the last good weather reading was more than a day old:
        # "plus one day" was still in the past, so a preview expired the
        # moment it was picked.
        t = _on_today(t, now)
        if t <= now:
            t = t + datetime.timedelta(days=1)
        candidates.append(t)
    if not candidates:
        return now + datetime.timedelta(hours=12)
    return min(candidates)


def _cycle_theme(step):
    global _theme_override, _night_override, _theme_override_index, _theme_override_expires_at
    _theme_override_index = (_theme_override_index + step) % len(THEME_CYCLE)
    choice, night = THEME_CYCLE[_theme_override_index]
    _theme_override = choice
    _night_override = night
    is_previewing = choice is not None or night is not None
    _theme_override_expires_at = _next_theme_boundary() if is_previewing else None
    label = choice or "auto"
    if night is not None:
        label += " (night)" if night else " (day)"
    print(f"Theme preview: {label}")


def _on_encoder_rotated(step):
    global _theme_gesture_active, _press_pending_timer, _theme_step_accum
    if _encoder_button.is_pressed:
        # Holding the knob down while turning it browses themes instead of
        # adjusting volume - and it means this press was a theme gesture,
        # not a click, so cancel any pending single/double-press timer and
        # don't let _on_encoder_held fire the sleep toggle either.
        _theme_gesture_active = True
        if _press_pending_timer:
            _press_pending_timer.cancel()
            _press_pending_timer = None
        # A single detent used to jump a full theme, which read as way too
        # sensitive on the knob. Require a few detents in the same direction
        # before actually advancing, so a light nudge doesn't skip themes -
        # a reversal resets the count rather than partially cancelling it,
        # so changing your mind mid-twist doesn't sneak through an early
        # change.
        if (step > 0) != (_theme_step_accum > 0) and _theme_step_accum != 0:
            _theme_step_accum = 0
        _theme_step_accum += step
        if abs(_theme_step_accum) >= THEME_STEPS_PER_CHANGE:
            _cycle_theme(1 if _theme_step_accum > 0 else -1)
            _theme_step_accum = 0
        return
    _adjust_volume(VOLUME_STEP * step)


_encoder.when_rotated_clockwise = lambda: _on_encoder_rotated(1)
_encoder.when_rotated_counter_clockwise = lambda: _on_encoder_rotated(-1)
_encoder_button.when_pressed = _on_encoder_pressed
_encoder_button.when_released = _on_encoder_released
_encoder_button.when_held = _on_encoder_held


# ---------------------------------------------------------------------------
# Touchscreen - left third = previous track, middle third = play/pause,
# right third = next track. The touch controller's raw X/Y axes don't line
# up with the screen's visual orientation (confirmed by calibration taps on
# real hardware) - raw Y tracks left/right, inverted (right = low Y, left =
# high Y) - so zone classification uses raw Y alone. Runs in its own daemon
# thread reading evdev events directly, same pattern as the encoder's
# gpiozero callbacks: this thread only classifies taps and calls the
# existing touch_play_pause()/touch_next_track()/touch_previous_track()
# functions, never touches the framebuffer itself.
# ---------------------------------------------------------------------------
TOUCH_Y_LEFT_THRESHOLD = 2637    # raw Y above this = left third = previous track
TOUCH_Y_RIGHT_THRESHOLD = 1552   # raw Y below this = right third = next track
# Raw X tracks vertical position (confirmed during the original touch
# calibration - top taps landed ~460-840, bottom taps ~3460-3620). The
# panel's since been remounted upside-down, and that same 180-degree flip
# that swapped next/previous for the Y zones flips this too: what was
# physically "top" (low raw X) is now the VISUAL bottom, which is where the
# gauge sits. This threshold is inferred from that same flip logic, not
# independently re-measured with real taps post-remount the way Y was -
# worth confirming live and nudging if the gauge tap doesn't land right.
TOUCH_X_GAUGE_THRESHOLD = 2000   # raw X below this = visual bottom half = gauge area

_forecast_display_until = 0.0
TOUCH_TAP_COOLDOWN = 0.3         # seconds between accepted taps - resistive
                                  # panels can bounce/jitter on contact

_last_touch_action_ts = 0.0

# ---------------------------------------------------------------------------
# Tap feedback - a brief warm glow where you tapped, so the screen confirms
# the touch actually registered instead of you waiting to hear whether the
# song changed. This matters most for play/pause and skip: the on-screen
# state doesn't reflect the new Spotify state until the next poll (up to
# SPOTIFY_POLL_SECONDS later), so without this a tap can feel like it did
# nothing for a couple of seconds.
#
# The touch thread only ever records WHERE and WHEN a tap landed (same
# pattern as the `sleeping` flag - it never touches the framebuffer itself);
# main_loop is the one place that actually draws, every frame, fading the
# glow out over TAP_PULSE_DURATION. Built generic (any x/y, any duration) on
# purpose so the same mechanism can back a knob-press flash or any future
# gesture later without new plumbing.
# ---------------------------------------------------------------------------
TAP_PULSE_DURATION = 0.35
TAP_PULSE_RADIUS = 34
TAP_PULSE_COLOR = (255, 196, 122)   # same warm tone as the bulb/edge-light glow elsewhere
_last_tap_x = None
_last_tap_y = None
_last_tap_ts = 0.0


def _register_tap(x, y):
    global _last_tap_x, _last_tap_y, _last_tap_ts
    _last_tap_x, _last_tap_y, _last_tap_ts = x, y, time.time()


def _find_touch_device():
    for path in list_devices():
        dev = InputDevice(path)
        name_lower = dev.name.lower()
        if any(hint in name_lower for hint in ("touch", "ads7846", "xpt2046", "tsc")):
            return dev
    return None


def _touch_reader_loop():
    global _last_touch_action_ts, _forecast_display_until
    while True:
        dev = _find_touch_device()
        if dev is None:
            print("No touchscreen device found - touch controls disabled.")
            return
        print(f"Touch controls listening on {dev.path} ({dev.name}).")
        x = None
        y = None
        touching = False
        try:
            for event in dev.read_loop():
                if event.type == ecodes.EV_ABS and event.code == ecodes.ABS_X:
                    x = event.value
                elif event.type == ecodes.EV_ABS and event.code == ecodes.ABS_Y:
                    y = event.value
                elif event.type == ecodes.EV_KEY and event.code == ecodes.BTN_TOUCH:
                    touching = (event.value == 1)
                    if not touching and y is not None:
                        now = time.time()
                        if now - _last_touch_action_ts >= TOUCH_TAP_COOLDOWN:
                            _last_touch_action_ts = now
                            if sleeping:
                                pass
                            elif x is not None and x < TOUCH_X_GAUGE_THRESHOLD:
                                # Tapped the gauge area - show the 5-day
                                # forecast in its place for a few seconds
                                # rather than navigating anywhere; skip/
                                # play/pause zones are unaffected everywhere
                                # else on screen.
                                _forecast_display_until = now + FORECAST_DISPLAY_SECONDS
                            elif y > TOUCH_Y_LEFT_THRESHOLD:
                                # Panel is mounted upside-down (180 deg from
                                # the orientation it was calibrated in), so
                                # the raw sensor's physical left/right swaps
                                # from the viewer's perspective - this zone
                                # now reads as the visual right side.
                                _register_tap(WIDTH * 5 / 6, HEIGHT / 2)
                                touch_next_track()
                            elif y < TOUCH_Y_RIGHT_THRESHOLD:
                                _register_tap(WIDTH * 1 / 6, HEIGHT / 2)
                                touch_previous_track()
                            else:
                                _register_tap(WIDTH / 2, HEIGHT / 2)
                                touch_play_pause()
        except Exception as e:
            print(f"Touch reader error, restarting in 2s: {e}")
            time.sleep(2)


threading.Thread(target=_touch_reader_loop, daemon=True).start()


def check_internet_connected():
    try:
        with socket.create_connection(("8.8.8.8", 53), timeout=1.5):
            return True
    except OSError:
        return False


def _weather_params():
    """Coordinates when config.py has them, otherwise the city name (see the
    WEATHER_LAT/WEATHER_LON import near the top of this section)."""
    params = {"appid": WEATHER_API_KEY, "units": "imperial"}
    if WEATHER_LAT is not None and WEATHER_LON is not None:
        params["lat"] = WEATHER_LAT
        params["lon"] = WEATHER_LON
    else:
        params["q"] = WEATHER_CITY
    return params


def get_weather():
    try:
        r = requests.get("https://api.openweathermap.org/data/2.5/weather",
                         params=_weather_params(), timeout=5)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        data = r.json()
        temp = data['main']['temp']
        condition = data['weather'][0]['main']
        sunrise = datetime.datetime.fromtimestamp(data['sys']['sunrise'])
        sunset = datetime.datetime.fromtimestamp(data['sys']['sunset'])
        _log_recovered("weather", "Weather fetch working again.")
        return temp, condition, sunrise, sunset
    except Exception as e:
        _log_throttled("weather", f"Weather fetch failed: {_net_error_text(e)}")
        return None, None, None, None


FORECAST_POLL_SECONDS = 3600  # forecast changes slowly - no reason to poll as
                              # often as current conditions


def get_forecast():
    """5 day / 3-hour-step forecast - same free API key as get_weather(),
    just a different endpoint (confirmed: OpenWeatherMap's free tier
    includes both, no separate subscription). Bucketed down to one
    high/low/condition per calendar day for the next 5 days.

    Deliberately the OLD v2.5 forecast endpoint, not the newer "One Call"
    API - One Call 3.0 requires its own paid subscription even on an
    otherwise-free account; this one doesn't."""
    try:
        r = requests.get("https://api.openweathermap.org/data/2.5/forecast",
                         params=_weather_params(), timeout=6)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        data = r.json()
        by_day = {}
        for entry in data['list']:
            dt = datetime.datetime.fromtimestamp(entry['dt'])
            day = dt.date()
            temp = entry['main']['temp']
            cond = entry['weather'][0]['main']
            if day not in by_day:
                by_day[day] = {'high': temp, 'low': temp, 'conditions': []}
            by_day[day]['high'] = max(by_day[day]['high'], temp)
            by_day[day]['low'] = min(by_day[day]['low'], temp)
            # Prefer the mid-afternoon reading for "the" condition icon -
            # more representative of the day than a 3am entry would be.
            by_day[day]['conditions'].append((abs(dt.hour - 14), cond))

        # Today now included as the first column (used to be excluded).
        # Worth knowing: the forecast API only returns 3-hour slots from
        # now forward, so "today" here reflects only the remaining part of
        # the day, not the morning that's already passed - if it's evening
        # and this morning had the day's actual low, today's low here
        # could read a bit warmer than what already happened. Same
        # limitation most weather apps have for "today" specifically.
        days = sorted(by_day.keys())[:5]
        result = []
        for d in days:
            info = by_day[d]
            info['conditions'].sort(key=lambda c: c[0])
            result.append({
                'label': d.strftime("%a").upper(),
                'high': round(info['high']),
                'low': round(info['low']),
                'condition': info['conditions'][0][1],
            })
        _log_recovered("forecast", "Forecast fetch working again.")
        return result
    except Exception as e:
        _log_throttled("forecast", f"Forecast fetch failed: {_net_error_text(e)}")
        return None


_forecast_icon_cache = {}


def _get_forecast_icon(condition, night_mode):
    """Simple line-art weather glyph matching the rest of the face's
    minimal style (same spirit as the on-air indicator's bulb icon) - not
    an illustration, just a clean recognizable symbol. Cached per
    condition/mode since these repeat across days constantly."""
    key = (condition, night_mode)
    cached = _forecast_icon_cache.get(key)
    if cached is not None:
        return cached

    S = 6
    w = h = 28 * S
    icon = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(icon)
    col = (CREAM_DIM if night_mode else INK_DIM) + (255,)
    lw = max(1, int(S * 0.55))
    cx, cy = w // 2, h // 2

    cond = (condition or "").lower()

    def cloud(cx, cy, scale=1.0):
        r = 6 * S * scale
        d.ellipse([cx - r * 1.7, cy - r * 0.3, cx - r * 0.3, cy + r * 0.9], outline=col, width=lw)
        d.ellipse([cx - r * 0.6, cy - r * 0.9, cx + r * 0.8, cy + r * 0.7], outline=col, width=lw)
        d.ellipse([cx + r * 0.1, cy - r * 0.2, cx + r * 1.5, cy + r * 0.9], outline=col, width=lw)
        d.line([(cx - r * 1.5, cy + r * 0.85), (cx + r * 1.3, cy + r * 0.85)], fill=col, width=lw)

    if "clear" in cond or "sun" in cond:
        r = 6 * S
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=lw)
        for i in range(8):
            ang = i * math.pi / 4
            x1, y1 = cx + math.cos(ang) * r * 1.35, cy + math.sin(ang) * r * 1.35
            x2, y2 = cx + math.cos(ang) * r * 1.75, cy + math.sin(ang) * r * 1.75
            d.line([(x1, y1), (x2, y2)], fill=col, width=lw)
    elif "rain" in cond or "drizzle" in cond or "thunderstorm" in cond:
        cloud(cx, cy - 3 * S, scale=0.85)
        for dx_ in (-6, 0, 6):
            d.line([(cx + dx_ * S * 0.5, cy + 4 * S), (cx + dx_ * S * 0.5 - 1.5 * S, cy + 8 * S)],
                   fill=col, width=lw)
    elif "snow" in cond:
        cloud(cx, cy - 3 * S, scale=0.85)
        for dx_ in (-6, 0, 6):
            fx, fy = cx + dx_ * S * 0.5, cy + 6.5 * S
            for a in range(3):
                ang = a * math.pi / 3
                d.line([(fx - math.cos(ang) * 2 * S, fy - math.sin(ang) * 2 * S),
                       (fx + math.cos(ang) * 2 * S, fy + math.sin(ang) * 2 * S)], fill=col, width=lw)
    else:  # clouds, mist, overcast, fallback
        cloud(cx, cy)

    icon = icon.resize((w // S, h // S), Image.LANCZOS)
    _forecast_icon_cache[key] = icon
    return icon


FORECAST_DISPLAY_SECONDS = 10


def draw_forecast_overlay(canvas, night_mode, forecast):
    """Drawn in place of the temperature gauge (which the caller has faded
    out via gauge_alpha=0.0) rather than as a separate screen - no new
    navigation state, just a timed overlay the same way the volume gauge
    already works.

    Went through two real-hardware rounds before this one: first pass
    overlapped the date text above (3 stacked rows placed too high).
    Second pass fixed that but the temps then ran into the logo below -
    tightening gaps only buys a few px, and 3 full rows genuinely don't
    fit in the space between the date and the logo at a readable size.
    This version drops to 2 rows instead of 3 - day label and icon share
    one line rather than stacking separately - which is what actually
    frees up enough room to clear the logo, not just another nudge."""
    if not forecast:
        return
    d = ImageDraw.Draw(canvas)
    col_dim = CREAM_DIM if night_mode else INK_DIM
    col_main = CREAM if night_mode else INK_BLACK
    label_font = fonts["status"]
    temp_font = fonts["forecast_temp"]

    n = len(forecast)
    col_w = WIDTH / n
    y_row1 = 222     # day label + icon, side by side on one line
    y_temp = 244     # raised well clear of the logo (which starts ~258)
    icon_size = 20   # downsized from the cached 28px master for inline use

    for i, day in enumerate(forecast):
        cx = col_w * (i + 0.5)

        # Day label + icon share one line now, side by side, rather than
        # stacked as separate rows - this is the actual space-saving move.
        lb = d.textbbox((0, 0), day['label'], font=label_font)
        label_w = lb[2] - lb[0]
        icon = _get_forecast_icon(day['condition'], night_mode)
        icon_small = icon.resize((icon_size, icon_size), Image.LANCZOS)
        gap = 4
        row1_w = label_w + gap + icon_size
        row1_x = cx - row1_w / 2
        d.text((row1_x, y_row1), day['label'], font=label_font, fill=col_dim)
        canvas.paste(icon_small, (int(row1_x + label_w + gap), y_row1 - 2), icon_small)

        # Degree mark dropped entirely per feedback - plain "high/low" reads
        # fine on its own and was the simplest way to remove it, rather
        # than keep the manually-drawn ring from the previous pass.
        temp_text = f"{day['high']}/{day['low']}"
        tb = d.textbbox((0, 0), temp_text, font=temp_font)
        tx = cx - (tb[2] - tb[0]) / 2
        tx = max(4, min(tx, WIDTH - (tb[2] - tb[0]) - 4))
        d.text((tx, y_temp), temp_text, font=temp_font, fill=col_main)


def _on_today(moment, now=None):
    """The same time of day as `moment`, moved onto today's date. Sunrise and
    sunset only drift a minute or two a day, so the last good reading keeps
    day/night right for days if the weather service goes quiet - the raw
    datetime went stale after one day and would have left the face stuck on
    night."""
    now = now or datetime.datetime.now()
    return datetime.datetime.combine(now.date(), moment.time())


def is_night_mode(sunrise_time, sunset_time):
    """Night is everything outside [sunrise+buffer, sunset+buffer) - real
    sunrise, not a guess. The old version never fetched sunrise at all and
    used a hardcoded 'before 6am = still night' cutoff instead, which is
    just wrong most of the year - e.g. a 6:45am sunrise meant the screen
    switched to day mode a real 45 minutes before the sun was actually up.
    This is now symmetric: the same buffer applies on both ends instead of
    a 30-minute sunset buffer paired with an unrelated fixed morning hour.

    A manual theme preview (encoder hold+twist) can force day or night
    outright, e.g. to show off a theme's night-glow look without waiting
    for it to actually get dark - that override takes priority here."""
    if _night_override is not None:
        return _night_override
    if sunrise_time is None or sunset_time is None:
        return False
    now = datetime.datetime.now()
    day_start = _on_today(sunrise_time, now) + datetime.timedelta(minutes=TWILIGHT_BUFFER_MINUTES)
    night_start = _on_today(sunset_time, now) + datetime.timedelta(minutes=TWILIGHT_BUFFER_MINUTES)
    return now < day_start or now >= night_start


def ms_to_mmss(ms):
    total_seconds = int(ms / 1000)
    return f"{total_seconds // 60}:{total_seconds % 60:02d}"


def draw_text_with_shadow(draw, pos, text, font, fill):
    x, y = pos
    draw.text((x + 1, y + 1), text, font=font, fill=(0, 0, 0))
    draw.text((x, y), text, font=font, fill=fill)


def apply_glow_gradient(img, glow_color=(255, 200, 120), center_strength=0.10, edge_strength=0.40):
    w, h = img.size
    img = img.convert("RGB")
    gradient = Image.new("L", (w, h), 0)
    gdraw = ImageDraw.Draw(gradient)
    max_radius = int((w**2 + h**2) ** 0.5 / 2)
    for i in range(max_radius, 0, -1):
        tt = i / max_radius
        blend_amount = center_strength + (edge_strength - center_strength) * tt
        alpha = int(255 * blend_amount)
        gdraw.ellipse([w/2 - i, h/2 - i, w/2 + i, h/2 + i], fill=alpha)
    glow_layer = Image.new("RGB", (w, h), glow_color)
    img = Image.composite(glow_layer, img, gradient)
    return img


def apply_edge_falloff(img, falloff_start=0.85, strength=0.5):
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mask)
    max_radius = int((w**2 + h**2) ** 0.5 / 2)
    for i in range(max_radius, 0, -1):
        tt = i / max_radius
        if tt < falloff_start:
            alpha = 0
        else:
            local_t = (tt - falloff_start) / (1 - falloff_start)
            alpha = int(255 * strength * local_t)
        mdraw.ellipse([w/2 - i, h/2 - i, w/2 + i, h/2 + i], fill=alpha)
    black = Image.new("RGB", (w, h), (0, 0, 0))
    img = Image.composite(black, img, mask)
    return img


def apply_warm_filter(img):
    img = img.convert("RGB")
    img = ImageEnhance.Color(img).enhance(0.95)
    img = ImageEnhance.Brightness(img).enhance(0.95)
    img = apply_glow_gradient(img)
    img = apply_edge_falloff(img)
    return img


def generate_static_frame():
    img = Image.new("L", (WIDTH, HEIGHT), 0)
    pixels = img.load()
    for x in range(0, WIDTH, 2):
        for y in range(0, HEIGHT, 2):
            v = random.randint(20, 140)
            pixels[x, y] = v
            if x + 1 < WIDTH:
                pixels[x + 1, y] = v
            if y + 1 < HEIGHT:
                pixels[x, y + 1] = v
            if x + 1 < WIDTH and y + 1 < HEIGHT:
                pixels[x + 1, y + 1] = v
    return img.convert("RGB")


def fit_text(draw, text, font, max_w):
    """Trim text with a trailing ellipsis until it fits max_w.
    Uses three periods, not the ... glyph - Aeroflow doesn't have one."""
    if not text:
        return text
    bbox = draw.textbbox((0, 0), text, font=font)
    if bbox[2] - bbox[0] <= max_w:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        cand = text[:mid].rstrip() + "..."
        cb = draw.textbbox((0, 0), cand, font=font)
        if cb[2] - cb[0] <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo].rstrip() + "...") if lo > 0 else "..."


# The top/bottom scrim gradients are identical on every frame, so build the
# masks once instead of drawing 210 lines per frame.
_gradient_cache = {}

def get_scrim_gradients():
    if "g" in _gradient_cache:
        return _gradient_cache["g"]
    bottom_h = 130
    bmask = Image.new("L", (WIDTH, bottom_h), 0)
    bd = ImageDraw.Draw(bmask)
    for y in range(bottom_h):
        bd.line([(0, y), (WIDTH, y)], fill=int(200 * (y / bottom_h)))
    top_h = 80
    tmask = Image.new("L", (WIDTH, top_h), 0)
    td = ImageDraw.Draw(tmask)
    for y in range(top_h):
        td.line([(0, y), (WIDTH, y)], fill=int(180 * (1 - y / top_h)))
    black_b = Image.new("RGB", (WIDTH, bottom_h), (0, 0, 0))
    black_t = Image.new("RGB", (WIDTH, top_h), (0, 0, 0))
    _gradient_cache["g"] = (bottom_h, bmask, black_b, top_h, tmask, black_t)
    return _gradient_cache["g"]


# Album art was previously downloaded, resized and warm-filtered on EVERY
# frame - roughly 7 HTTP requests per second to Spotify's CDN plus a full
# LANCZOS + filter pass each time. It only changes when the track changes, so
# the finished image is cached per track.
#
# The download now happens on the network worker, BEFORE it hands a new track
# to the screen, so the drawing loop never waits on Spotify's image server (it
# used to download inline, freezing the face for the length of the download
# on every track change - and a failed download had no fallback at all, it
# just errored every frame). Cache entries are (version, image); the version
# bumps whenever an entry is replaced - a retried download finally working
# after the fallback was shown - so the cached playing-screen base knows to
# rebuild with the real artwork.
_art_cache = {}
_ART_CACHE_MAX = 4
_art_failed_at = {}     # art key -> when its download last failed (paces retries)
_art_version = 0
_fallback_art = None


def _track_art_url(track):
    images = (track.get('album') or {}).get('images') or []
    for img in images:
        if img.get('url'):
            return img['url']
    return None


def _art_key(track):
    return (track.get('id') or track.get('uri') or _track_art_url(track)
            or track.get('name') or '?')


def _download_and_process_art(url):
    art_response = requests.get(url, timeout=5)
    if art_response.status_code != 200:
        raise RuntimeError(f"HTTP {art_response.status_code}")
    art_img = Image.open(BytesIO(art_response.content)).convert("RGB")
    art_img = ImageOps.fit(art_img, (WIDTH, HEIGHT), method=Image.LANCZOS, centering=(0.5, 0.4))
    return apply_warm_filter(art_img)


def _get_fallback_art():
    """Stands in when a track's artwork can't be had (download failed, or the
    track has none): the radio's own night dial - the same warm-lit backdrop
    as the clock face - with the logo set softly in the middle like a record
    label, so it reads as part of the radio rather than a missing picture.
    Built once."""
    global _fallback_art
    if _fallback_art is not None:
        return _fallback_art
    base = get_cached_background(True).resize((WIDTH, HEIGHT), Image.LANCZOS)
    try:
        logo_w = FALLBACK_ART_LOGO_WIDTH
        draw_logo(base, WIDTH / 2, _logo_top_for_centre(logo_w, FALLBACK_ART_LOGO_CENTRE_Y),
                  logo_w, CREAM, True, alpha_mult=FALLBACK_ART_LOGO_ALPHA)
    except Exception as e:
        print(f"Could not draw the logo on the fallback artwork: {e}")
    _fallback_art = apply_warm_filter(base)   # same finishing pass real artwork gets
    return _fallback_art


FALLBACK_ART_LOGO_WIDTH = 190
FALLBACK_ART_LOGO_CENTRE_Y = 150   # middle of the open band between the clock and the track title
FALLBACK_ART_LOGO_ALPHA = 0.55


def _store_art(key, img):
    global _art_version
    if key not in _art_cache and len(_art_cache) >= _ART_CACHE_MAX:
        oldest = next(iter(_art_cache))
        _art_cache.pop(oldest, None)
        _art_failed_at.pop(oldest, None)
    _art_version += 1
    _art_cache[key] = (_art_version, img)


def _prepare_art_for(track):
    """Network-worker side: make sure this track's artwork - or the fallback,
    if it can't be had - is cached before the screen sees the track. A failed
    download is retried every ART_RETRY_SECONDS while the track is current,
    and the real artwork swaps in as soon as one works."""
    key = _art_key(track)
    has_entry = key in _art_cache
    failed_at = _art_failed_at.get(key)
    if has_entry and failed_at is None:
        return
    if failed_at is not None and time.time() - failed_at < ART_RETRY_SECONDS:
        return
    url = _track_art_url(track)
    if url is None:
        # Nothing to download (local files, some odd releases) - the plain
        # face is the right answer, not a retry.
        _store_art(key, _get_fallback_art())
        _art_failed_at.pop(key, None)
        return
    try:
        img = _download_and_process_art(url)
    except Exception as e:
        _log_throttled("art", f"Album art download failed ({_net_error_text(e)}) - "
                              f"showing the plain face until a retry works.", every=120.0)
        if not has_entry:
            _store_art(key, _get_fallback_art())
        _art_failed_at[key] = time.time()
        return
    _store_art(key, img)
    _art_failed_at.pop(key, None)
    _log_recovered("art", "Album art downloads working again.")


def _art_for_track(track):
    """Drawing-loop side - never touches the network. Almost always a cache
    hit, since the worker fetches artwork before publishing a track."""
    entry = _art_cache.get(_art_key(track))
    if entry is not None:
        return entry
    return (0, _get_fallback_art())


# Cached base for the playing view: artwork + scrims + track/artist text.
# All of that is identical for the whole song, but it was being rebuilt from
# scratch on every frame - the artwork brightness pass alone touches every
# pixel. Only the clock, the blinking colon and the progress bar actually
# change frame to frame, so those get drawn onto a copy of the cached base
# instead.
_album_base_cache = None
_album_base_key = None

# The artwork "breathes" by about 1%. Left continuous it lands on a new value
# every frame, which both rebuilt the base and - because it is a whole-image
# brightness multiply - nudged every pixel enough to defeat show_frame()'s
# dirty-row diffing. Quantised, it only steps occasionally and is still well
# below anything the eye picks up.
ALBUM_BREATHE_STEP = 0.006


def _album_base_frame(fonts_dict, track, breathe_q):
    global _album_base_cache, _album_base_key

    art_version, art_img = _art_for_track(track)
    key = (_art_key(track), art_version, breathe_q)
    if key == _album_base_key and _album_base_cache is not None:
        return _album_base_cache

    canvas = ImageEnhance.Brightness(art_img).enhance(breathe_q)

    bottom_h, bmask, black_b, top_h, tmask, black_t = get_scrim_gradients()
    canvas.paste(
        Image.composite(black_b, canvas.crop((0, HEIGHT - bottom_h, WIDTH, HEIGHT)), bmask),
        (0, HEIGHT - bottom_h)
    )
    canvas.paste(
        Image.composite(black_t, canvas.crop((0, 0, WIDTH, top_h)), tmask),
        (0, 0)
    )

    draw = ImageDraw.Draw(canvas)

    # Show every credited artist, not just the first, and keep both lines
    # inside the screen instead of letting long names run off the edges.
    track_name = fit_text(draw, track.get('name') or '', fonts_dict["name"], WIDTH - 32)
    artists = [a.get('name', '') for a in track.get('artists', []) if a.get('name')]
    artist_name = fit_text(draw, ", ".join(artists), fonts_dict["artist"], WIDTH - 32)

    bbox = draw.textbbox((0, 0), track_name, font=fonts_dict["name"])
    draw_text_with_shadow(draw, ((WIDTH - (bbox[2]-bbox[0])) / 2, HEIGHT - 84),
                          track_name, fonts_dict["name"], CREAM)
    bbox2 = draw.textbbox((0, 0), artist_name, font=fonts_dict["artist"])
    draw_text_with_shadow(draw, ((WIDTH - (bbox2[2]-bbox2[0])) / 2, HEIGHT - 54),
                          artist_name, fonts_dict["artist"], CREAM_DIM)

    _album_base_key = key
    _album_base_cache = canvas
    return canvas


def draw_album_art(fonts_dict, track, progress_ms, duration_ms, blink_on, t):
    breathe = 1.0 + 0.012 * math.sin(t * 0.23 + 2.1)
    breathe_q = round(breathe / ALBUM_BREATHE_STEP) * ALBUM_BREATHE_STEP

    canvas = _album_base_frame(fonts_dict, track, breathe_q).copy()
    draw = ImageDraw.Draw(canvas)

    now = datetime.datetime.now()
    hour_str = now.strftime("%I").lstrip("0") or "12"
    minute_str = now.strftime("%M")
    colon = ":"
    bbox_h = draw.textbbox((0, 0), hour_str, font=fonts_dict["clock_playing"])
    bbox_c = draw.textbbox((0, 0), colon, font=fonts_dict["clock_playing"])
    hour_w = bbox_h[2] - bbox_h[0]
    colon_w = bbox_c[2] - bbox_c[0]
    bbox_m = draw.textbbox((0, 0), minute_str, font=fonts_dict["clock_playing"])
    minute_w = bbox_m[2] - bbox_m[0]
    total_w = hour_w + colon_w + minute_w
    start_x = WIDTH / 2 - total_w / 2

    draw_text_with_shadow(draw, (start_x, 12), hour_str, fonts_dict["clock_playing"], CREAM)
    if blink_on:
        draw_text_with_shadow(draw, (start_x + hour_w, 12), colon, fonts_dict["clock_playing"], CREAM)
    draw_text_with_shadow(draw, (start_x + hour_w + colon_w, 12), minute_str,
                           fonts_dict["clock_playing"], CREAM)

    # Progress bar with elapsed/remaining beside it (not over it), vertically
    # centred on the bar line like a real transport readout.
    time_font = fonts_dict["time_label"]
    elapsed_str = ms_to_mmss(progress_ms)
    remaining_str = ms_to_mmss(max(0, duration_ms - progress_ms))

    def reserved_w(s):
        # Measure an all-zeros string of the same shape so the bar endpoints
        # don't twitch as the digits tick over.
        ref = "".join("0" if ch.isdigit() else ch for ch in s)
        b = draw.textbbox((0, 0), ref, font=time_font)
        return b[2] - b[0]

    el_w = reserved_w(elapsed_str)
    rem_w = reserved_w(remaining_str)

    edge = 16
    gap = 12
    bar_y = HEIGHT - 20
    bar_left = edge + el_w + gap
    bar_right = WIDTH - edge - rem_w - gap

    draw.line([(bar_left, bar_y), (bar_right, bar_y)], fill=(90, 70, 50), width=2)
    if duration_ms > 0:
        pct = min(progress_ms / duration_ms, 1.0)
        fill_x = bar_left + int((bar_right - bar_left) * pct)
        draw.line([(bar_left, bar_y), (fill_x, bar_y)], fill=CREAM, width=2)

    b_el = draw.textbbox((0, 0), elapsed_str, font=time_font)
    el_y = bar_y - (b_el[1] + b_el[3]) / 2
    draw_text_with_shadow(draw, (edge, el_y), elapsed_str, time_font, CREAM_DIM)

    b_rem = draw.textbbox((0, 0), remaining_str, font=time_font)
    rem_y = bar_y - (b_rem[1] + b_rem[3]) / 2
    draw_text_with_shadow(draw, (WIDTH - edge - (b_rem[2] - b_rem[0]), rem_y),
                           remaining_str, time_font, CREAM_DIM)

    return canvas


NEEDLE_BOOT_OFFSET = 10.0  # degrees short of the real reading the needle parks at pre-sweep


def _settled_frame(night_mode, temp_value, with_gauge=True):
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
        connected=True,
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
    gauge_layer, gauge_dy = draw_compass_gauge_layer(
        SW / 2, SH / 2 + 100 * SCALE, 900 * SCALE, needle_value,
        20 * SCALE, fonts["scale_label"],
        CREAM_DIM if night_mode else INK_DIM,
        CREAM_DIM if night_mode else INK_DIM,
        (SW, SH), night_mode=night_mode, needle_energy=0.0)

    band = gauge_layer.resize(
        (WIDTH, max(1, gauge_layer.height // SCALE)), Image.BILINEAR)
    frame = base_final.copy()
    frame.paste(band, (0, int(gauge_dy // SCALE)), band)
    return frame


# Boot/shutdown are built from PARTIAL-screen motion (a travelling logo, a
# wipe) rather than full-screen crossfades. That's a hard constraint, not a
# style choice: a full-screen change is ~307KB over SPI, which is ~102ms at
# 24MHz no matter how fast the render is - about 10fps, which is what made
# the old fades look like a slideshow. Motion that only touches part of the
# screen writes proportionally fewer rows (see show_frame's dirty-row
# diffing) and so actually runs smoothly. The CRT collapse always looked
# good for exactly this reason - it only ever changes a narrow band.
LOGO_BIG_WIDTH = 280
LOGO_HOME_WIDTH = 95
LOGO_HOME_Y = HEIGHT - 62


def _logo_height_for(width):
    mask = get_logo_mask()
    return int(width * (mask.height / mask.width))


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


def play_boot_sequence(fonts_dict, night_mode, target_temp):
    """Logo fades up large and centred, then shrinks and travels down to its
    home position, then the clock face wipes in beneath it."""
    print("Playing boot sequence...")
    target = _settled_frame(night_mode, target_temp)
    black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    logo_color = CREAM if night_mode else LOGO_RED_DAY
    centre_y = HEIGHT // 2

    def run(duration, draw_fn):
        start = time.time()
        while True:
            elapsed = time.time() - start
            if elapsed >= duration:
                break
            draw_fn(smoothstep(0, 1, elapsed / duration))

    big_top = _logo_top_for_centre(LOGO_BIG_WIDTH, centre_y)

    # 1. Logo appears, large and truly centred on black - warming up like a
    #    tube coming on rather than a clean linear fade. A few small
    #    flickers ride on top of the ramp and decay out as it nears full
    #    brightness, so the very first thing the screen does on wake reads
    #    as physical rather than a software fade.
    fade_duration = 0.85
    fade_start = time.time()
    while True:
        elapsed = time.time() - fade_start
        if elapsed >= fade_duration:
            break
        base_p = smoothstep(0, 1, elapsed / fade_duration)
        decay = max(0.0, 1.0 - elapsed / fade_duration)
        flicker = decay * (0.16 * math.sin(elapsed * 41) + 0.08 * math.sin(elapsed * 73 + 1.3))
        p = max(0.0, min(1.0, base_p + flicker * base_p))
        f = black.copy()
        draw_logo(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, logo_color,
                  night_mode, alpha_mult=p)
        show_frame(f)

    # 2. Hold, with a highlight sweeping across the lettering. Speed and
    #    brightness vary a little boot to boot (picked once, not per frame)
    #    so repeat viewings never look like the same clip looping.
    shine_duration = 1.1 * random.uniform(0.88, 1.14)
    shine_brightness = random.uniform(0.85, 1.12)
    def _shine(p):
        f = black.copy()
        draw_logo(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, logo_color, night_mode)
        draw_logo_shine(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, p, brightness_mult=shine_brightness)
        show_frame(f)
    run(shine_duration, _shine)

    # 3. Shrink and travel down to the home position, staying centred on the
    #    path between the screen middle and its resting spot. Runs on its
    #    own eased-back curve (the same overshoot easing the digit roll
    #    uses) rather than a smoothstep, so the logo settles into its home
    #    spot with a small physical overshoot instead of just arriving -
    #    ties this move to the same "real mechanism" language as the needle
    #    sweep and digit roll rather than reading as a separate UI tween.
    travel_duration = 1.15
    travel_start = time.time()
    while True:
        elapsed = time.time() - travel_start
        if elapsed >= travel_duration:
            break
        eased = ease_out_back(elapsed / travel_duration, overshoot=0.7)
        width = int(LOGO_BIG_WIDTH + (LOGO_HOME_WIDTH - LOGO_BIG_WIDTH) * eased)
        top = big_top + (LOGO_HOME_Y - big_top) * eased
        f = black.copy()
        draw_logo(f, WIDTH / 2, top, width, logo_color, night_mode)
        show_frame(f)

    # 4. The face arrives all at once (one full write - a single ~100ms
    #    frame reads as a deliberate cut, unlike a scroll), with the needle
    #    parked just short of the real reading rather than at some fixed
    #    absolute value (like 0) that could be dozens of degrees away
    #    depending on the day. A capped travel SPEED was tried first (to
    #    tame a big, unpredictable gap) and still read as a fast reel
    #    spinning around and around before the catch - the actual fix is
    #    to not have a big gap to cross in the first place.
    boot_start_value = target_temp - NEEDLE_BOOT_OFFSET
    base = _settled_frame(night_mode, boot_start_value, with_gauge=False)
    show_frame(_needle_frame(base, boot_start_value, night_mode))

    hold_start = time.time()
    while time.time() - hold_start < 0.35:
        time.sleep(0.02)

    # 5. Needle finds the real temperature from NEEDLE_BOOT_OFFSET degrees
    #    short - a short, subtle catch-up with the same gentle overshoot
    #    thunk as before, not a long sweep across an unpredictable gap.
    #    Only the gauge band is redrawn per frame and only the needle's
    #    rows get written, so this runs smoothly where a full re-render
    #    could not.
    sweep = NeedlePhysics(boot_start_value)
    sweep_start = time.time()
    while time.time() - sweep_start < 2.0:
        value = sweep.step(target_temp, 0.045, stiffness=1.5, damping_mult=0.9)
        show_frame(_needle_frame(base, value, night_mode))
        if abs(value - target_temp) < 0.05 and time.time() - sweep_start > 0.6:
            break

    show_frame(target)
    print("Boot sequence complete.")


def play_shutdown_sequence(fonts_dict, night_mode, starting_temp):
    """Reverse of boot: the face wipes away, the logo grows back to centre,
    holds, then the CRT collapse finishes it."""
    print("Playing shutdown sequence...")
    # No _settled_frame() here on purpose: the face now clears in one cut
    # rather than scrolling away, so there's nothing to reveal from - and
    # building it anyway cost a full ~106ms render on every shutdown.
    black = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    logo_color = CREAM if night_mode else LOGO_RED_DAY
    centre_y = HEIGHT // 2

    def run(duration, draw_fn):
        start = time.time()
        while True:
            elapsed = time.time() - start
            if elapsed >= duration:
                break
            draw_fn(smoothstep(0, 1, elapsed / duration))

    # 1. The face clears all at once, leaving just the logo in its home
    #    spot - a clean cut rather than the old scroll-away.
    cleared = black.copy()
    draw_logo(cleared, WIDTH / 2, LOGO_HOME_Y, LOGO_HOME_WIDTH, logo_color, night_mode)
    show_frame(cleared)
    time.sleep(0.25)

    big_top = _logo_top_for_centre(LOGO_BIG_WIDTH, centre_y)

    # 2. Logo grows and rises back to true centre.
    def _travel_back(p):
        width = int(LOGO_HOME_WIDTH + (LOGO_BIG_WIDTH - LOGO_HOME_WIDTH) * p)
        top = LOGO_HOME_Y + (big_top - LOGO_HOME_Y) * p
        f = black.copy()
        draw_logo(f, WIDTH / 2, top, width, logo_color, night_mode)
        show_frame(f)
    run(1.05, _travel_back)

    # 3. Hold alone, with the highlight sweeping across before it cuts out.
    def _shine(p):
        f = black.copy()
        draw_logo(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, logo_color, night_mode)
        draw_logo_shine(f, WIDTH / 2, big_top, LOGO_BIG_WIDTH, p)
        show_frame(f)
    run(1.2, _shine)

    # 4. CRT collapse - unchanged, this one already looked right.
    crt_duration = 0.6
    crt_start = time.time()
    while True:
        crt_elapsed = time.time() - crt_start
        if crt_elapsed >= crt_duration:
            break
        show_frame(crt_collapse_frame(crt_elapsed / crt_duration))

    print("Shutdown sequence complete.")


# ======================================================================
# Background network worker - the one thread that talks to the internet on
# a schedule. It publishes snapshots (see "Shared network state" above) and
# never draws anything itself.
# ======================================================================

def _net_update_weather():
    """Fetch current weather. On success publish it; on failure leave the
    last good reading in place - the old inline fetch overwrote everything
    with None, which is_night_mode() reads as daytime."""
    global _weather_snapshot, _last_sunrise_time, _last_sunset_time
    temp, condition, sunrise, sunset = get_weather()
    if temp is None or sunrise is None or sunset is None:
        return False
    _weather_snapshot = (temp, condition, sunrise, sunset)
    _last_sunrise_time, _last_sunset_time = sunrise, sunset
    return True


def _believable_playback(snapshot, now_ts):
    """What the playing screen should show right now, or None for the clock
    face.

    Only music actually coming out of the radio counts. And it rides out
    short Spotify/wifi hiccups instead of flashing to the clock: within
    SPOTIFY_STALE_GRACE_SECONDS of the last good poll the last reading stands
    as-is; after that it's kept only while that track would still be
    playing, and never past SPOTIFY_STALE_MAX_SECONDS without hearing from
    Spotify. (One failed poll used to drop straight to the clock face
    mid-song, and a rate limit held it there for as long as Spotify said.)"""
    playback, progress_ms, progress_at, good_ts = snapshot
    if not playback or not playback.get('item') or not playback.get('is_playing'):
        return None
    if not _playback_on_radio(playback):
        return None
    age = now_ts - good_ts
    if age <= SPOTIFY_STALE_GRACE_SECONDS:
        return playback
    if age > SPOTIFY_STALE_MAX_SECONDS:
        return None
    duration_ms = playback['item'].get('duration_ms') or 0
    predicted_ms = progress_ms + (now_ts - progress_at) * 1000.0
    return playback if predicted_ms < duration_ms else None


def _sync_volume_from(playback):
    """Keep the knob's number matched to the radio's real volume, so a change
    made from a phone (or by whoever sent music here) doesn't make the next
    knob turn jump from a stale value. Uses the volume that already comes
    back with the regular playback poll - no extra API calls - and stays out
    of the way while the knob is in use so it never fights a turn."""
    global _current_volume
    vol = ((playback or {}).get('device') or {}).get('volume_percent')
    if vol is None or _volume_send_timer is not None:
        return
    if time.time() - _volume_touch_ts < VOLUME_SYNC_QUIET_SECONDS:
        return
    _current_volume = max(0, min(100, int(vol)))


def _spotify_retry_after(exc):
    retry_after = 60.0
    hdrs = getattr(exc, "headers", None) or {}
    raw = hdrs.get("Retry-After") or hdrs.get("retry-after")
    if raw is not None:
        try:
            retry_after = float(raw)
        except (TypeError, ValueError):
            pass
    return max(5.0, min(retry_after, SPOTIFY_MAX_BACKOFF_SECONDS))


def _network_worker_loop(wifi_ok_at_start, weather_ok_at_start):
    global _net_connected, _forecast_snapshot, _playback_snapshot, _spotify_poll_request_at

    start = time.time()
    wifi_fails = 0 if wifi_ok_at_start else WIFI_FAILS_FOR_OFFLINE
    next_wifi = start + (WIFI_CHECK_SECONDS if wifi_ok_at_start else WIFI_OFFLINE_RECHECK_SECONDS)
    next_weather = start + (WEATHER_POLL_SECONDS if weather_ok_at_start else WEATHER_RETRY_SECONDS)
    next_forecast = start
    last_spotify_attempt = 0.0
    spotify_backoff_until = 0.0
    sleep_gen_seen = None
    sleep_armed = False

    while True:
        try:
            now = time.time()

            # Wifi/internet. One missed check used to flip the radio to OFF
            # AIR (and the clock face) for a full 30s while the music kept
            # playing - now it takes two misses in a row, a few seconds apart.
            if now >= next_wifi:
                if check_internet_connected():
                    wifi_fails = 0
                    _net_connected = True
                    next_wifi = now + WIFI_CHECK_SECONDS
                else:
                    wifi_fails += 1
                    if wifi_fails >= WIFI_FAILS_FOR_OFFLINE:
                        _net_connected = False
                        next_wifi = now + WIFI_OFFLINE_RECHECK_SECONDS
                    else:
                        next_wifi = now + WIFI_RECHECK_SECONDS

            if now >= next_weather:
                ok = _net_update_weather()
                next_weather = time.time() + (WEATHER_POLL_SECONDS if ok else WEATHER_RETRY_SECONDS)

            if now >= next_forecast:
                forecast = get_forecast()
                if forecast is not None:
                    _forecast_snapshot = forecast
                    next_forecast = time.time() + FORECAST_POLL_SECONDS
                else:
                    next_forecast = time.time() + FORECAST_RETRY_SECONDS

            # Spotify.
            now = time.time()
            if sleeping:
                interval = SLEEP_POLL_SECONDS
            elif _net_connected:
                # Poll briskly only while the radio itself is playing (the
                # progress bar and song changes need it); when nothing is on
                # the radio, a slower poll still notices music being sent to
                # it within a few seconds.
                last_pb = _playback_snapshot[0]
                if last_pb and last_pb.get('is_playing') and _playback_on_radio(last_pb):
                    interval = SPOTIFY_POLL_SECONDS
                else:
                    interval = SPOTIFY_IDLE_POLL_SECONDS
            else:
                interval = SPOTIFY_OFFLINE_POLL_SECONDS
            due = last_spotify_attempt + interval
            requested = _spotify_poll_request_at
            if requested is not None:
                due = min(due, max(requested, last_spotify_attempt + SPOTIFY_MIN_POLL_GAP))
            # A hold started by ANY Spotify call (knob, tap, sleep/wake) stops
            # the poll too, not just a 429 the poll itself got.
            due = max(due, spotify_backoff_until, _spotify_blocked_until)
            if now >= due:
                if requested is not None and now >= requested:
                    _spotify_poll_request_at = None
                last_spotify_attempt = now
                fresh, ok = None, False
                try:
                    fresh = sp.current_playback()
                    ok = True
                except SpotifyException as exc:
                    if getattr(exc, "http_status", None) == 429:
                        # The shared hold (_note_spotify_rate_limit) has
                        # already logged it; this just keeps the poll parked.
                        spotify_backoff_until = time.time() + _spotify_retry_after(exc)
                    else:
                        _log_throttled("spotify", f"Spotify API error "
                                                  f"{getattr(exc, 'http_status', '?')}: {exc}")
                except Exception as exc:
                    _log_throttled("spotify", f"Spotify poll failed: {_net_error_text(exc)}")

                if ok:
                    got_at = time.time()
                    _log_recovered("spotify", "Spotify polling working again.")
                    # Hearing back from Spotify proves we're online, whatever
                    # the wifi check last said.
                    wifi_fails = 0
                    _net_connected = True
                    on_radio = _playback_on_radio(fresh)
                    track = (fresh or {}).get('item')
                    if on_radio and track:
                        # Artwork first, THEN publish - the new track and its
                        # artwork reach the screen together (the hard cut)
                        # instead of the title changing under the old picture.
                        _prepare_art_for(track)
                    if on_radio:
                        _sync_volume_from(fresh)
                    progress = float(fresh.get('progress_ms') or 0) if track else 0.0
                    _playback_snapshot = (fresh, progress, got_at, got_at)

                    if sleeping:
                        # Music starting on the radio while it sleeps means
                        # someone sent it here from a phone - wake up for it
                        # rather than play behind a dark screen with the knob
                        # locked out. Only "armed" once the radio has been
                        # seen quiet during THIS sleep, so the pause that goes
                        # with falling asleep can't be mistaken for new music.
                        if _sleep_generation != sleep_gen_seen:
                            sleep_gen_seen = _sleep_generation
                            sleep_armed = False
                        playing_here = bool(fresh and fresh.get('is_playing') and on_radio)
                        if not playing_here:
                            sleep_armed = True
                        elif sleep_armed:
                            _wake_from_sleep("music started playing on the radio")
                        elif time.time() - _sleep_entered_ts >= SLEEP_SETTLE_SECONDS:
                            # Still playing well after going to sleep - the
                            # pause didn't land (network blip). Try again.
                            _pause_radio_if_playing()
        except Exception as e:
            print(f"Network worker error (continuing): {e}")
            time.sleep(2)

        # Rest until something's due - capped short so a change in sleep
        # state or a poll request gets picked up promptly.
        wait = min(next_wifi, next_weather, next_forecast) - time.time()
        _net_wake.wait(max(0.05, min(0.5, wait)))
        _net_wake.clear()


def _start_network_worker(wifi_ok, weather_ok):
    global _net_connected
    _net_connected = wifi_ok
    threading.Thread(target=_network_worker_loop, args=(wifi_ok, weather_ok),
                     daemon=True, name="network-worker").start()


def _handle_sigterm(signum, frame_arg):
    """Lets `sudo systemctl stop woodradio.service` trigger a real shutdown
    animation instead of just killing the process - useful for testing the
    sequence on real hardware before the encoder's long-press exists."""
    _pause_radio_if_playing()
    try:
        # Last known sunrise/sunset - no network call on the way out.
        _, _, sunrise_time, sunset_time = _weather_snapshot
        night_mode = is_night_mode(sunrise_time, sunset_time)
        play_shutdown_sequence(fonts, night_mode, 65.0)
    except Exception as e:
        print(f"Shutdown sequence failed: {e}")
    _sys.exit(0)


def main_loop():
    global _render_section_count
    global _fb_rows_written, _fb_write_calls, _fb_skipped_frames
    global _theme_override, _night_override, _theme_override_expires_at
    signal.signal(signal.SIGTERM, _handle_sigterm)

    fonts_dict = fonts  # module-level dict from the visual module above
    lamp = Lamp()
    needle = NeedlePhysics(62.0)
    volume_needle = NeedlePhysics(_current_volume)
    _end_poll_asked_for = None  # which Spotify reading already got its track-end poll

    # One weather fetch and one wifi check up front, before the boot
    # animation, so boot knows day/night and the real temperature (same as
    # always). Everything after that runs on the background network worker,
    # started once boot has finished so it can't compete with the animation.
    weather_ok = _net_update_weather()
    wifi_ok = check_internet_connected()
    weather_temp, weather_condition, sunrise_time, sunset_time = _weather_snapshot

    # Boot sequence - plays once, respects real day/night state
    boot_night_mode = is_night_mode(sunrise_time, sunset_time)
    boot_target = weather_temp if weather_temp is not None else 65.0
    play_boot_sequence(fonts_dict, boot_night_mode, boot_target)
    _apply_startup_volume()
    needle = NeedlePhysics(boot_target)  # continue from where boot left off
    _start_network_worker(wifi_ok, weather_ok)

    # Playback progress is interpolated locally off the wall clock between
    # polls (from the reading in _playback_snapshot), so the bar and mm:ss
    # labels stay smooth even though the worker only hits the API every
    # SPOTIFY_POLL_SECONDS.

    prev_night_mode = boot_night_mode

    # Idle-frame cache: most clock-face frames are visually identical to the
    # one before them (background, date, and gauge tick layout barely move
    # frame to frame) - only a real change (digit rollover, needle actually
    # in motion, a day/night transition, connectivity change) justifies
    # paying render_frame()'s real cost again. Everything else just reuses
    # the last built frame, which turns the vast majority of idle frames
    # into a near-free show_frame() call instead of a ~140ms rebuild.
    _cached_clock_frame = None
    _cached_needle_value = None
    _cached_bulb_level = None
    _cached_lamp_level = None
    _cached_connected = None
    _cached_minute_str = None
    _cached_forecast_showing = None
    NEEDLE_DIRTY_THRESHOLD = 0.05
    BULB_DIRTY_THRESHOLD = 0.01
    LAMP_DIRTY_THRESHOLD = 0.01
    night_progress = 1.0 if prev_night_mode else 0.0
    gauge_alpha = 1.0
    transitioning = False
    transition_start = 0.0
    transition_from = night_progress
    transition_to = night_progress
    reappearing = False
    reappear_start = 0.0

    prev_minute = datetime.datetime.now().strftime("%M")
    digit_roll_active = False
    digit_roll_start = 0.0
    digit_roll_old_minute = prev_minute

    start_time = time.time()

    print("Wood Radio main loop running. Ctrl+C to stop.")

    # --- Temporary profiling: prints avg render/write time every 3s so we
    # can see exactly where frame time is going on real hardware, instead
    # of guessing. Safe to delete once the stutter is diagnosed.
    _prof_render_total = 0.0
    _prof_write_total = 0.0
    _prof_count = 0
    _prof_last_print = time.time()

    prev_sleeping_state = False  # tracks sleeping flag from the previous tick
    holiday = HolidayString()
    spider = SpiderDrop()
    bats = BatFlock()
    turkey = TurkeyWalk()
    heart_burst = HeartBurst()
    firework = Firework()
    stpats_rainbow = RainbowShimmer()
    easter_bunny = BunnyHop()
    confetti = ConfettiBurst()
    last_frame_ts = time.time()   # for real-elapsed-time physics stepping

    while True:
        try:
            now_ts = time.time()
            t = now_ts - start_time
            # Real elapsed time since the previous iteration, not a fixed
            # constant - with adaptive pacing the frame interval varies, and
            # feeding physics a dt that doesn't match reality makes the
            # needle/lamp animate at the wrong speed. Clamped so a long
            # stall (network hiccup, sleep/wake) can't make the spring
            # physics jump wildly on the next frame.
            dt = min(max(now_ts - last_frame_ts, 0.001), 0.25)
            last_frame_ts = now_ts

            # Latest network state, as last published by the background
            # worker - this loop never waits on the network itself.
            weather_temp, weather_condition, sunrise_time, sunset_time = _weather_snapshot
            connected = _net_connected
            _forecast_data = _forecast_snapshot
            playback_snap = _playback_snapshot

            # Sleep/wake transitions are handled here, in the single thread
            # that owns the framebuffer - the encoder's button callback only
            # ever flips the `sleeping` flag, it never draws anything itself.
            if sleeping and not prev_sleeping_state:
                # Pause on a side thread so the animation starts right away
                # instead of waiting on Spotify. If the pause doesn't land
                # (network blip), the network worker notices the radio still
                # playing once it's asleep and sends it again.
                threading.Thread(target=_pause_radio_if_playing, daemon=True,
                                 name="sleep-pause").start()
                try:
                    play_shutdown_sequence(fonts_dict, is_night_mode(sunrise_time, sunset_time), needle.value)
                except Exception as e:
                    print(f"Sleep animation failed: {e}")
                prev_sleeping_state = True

            if not sleeping and prev_sleeping_state:
                wake_snap = _playback_snapshot
                playing_since_sleep = (wake_snap[3] > _sleep_entered_ts
                                       and _believable_playback(wake_snap, time.time()) is not None)
                if not playing_since_sleep:
                    # The encoder is continuous with no end stops, so its
                    # position tells us nothing about the real volume - come
                    # back at a known, modest level rather than wherever it
                    # happened to be before sleeping. (Side thread, so the
                    # wake animation doesn't wait on Spotify.)
                    threading.Thread(target=_apply_startup_volume, daemon=True,
                                     name="wake-volume").start()
                # Otherwise music is playing through the radio, confirmed by a
                # reading taken AFTER this sleep began (someone sent it here
                # while it slept, which is what woke it) - leave the volume
                # alone; forcing the startup level would yank it down
                # mid-song. The network worker keeps _current_volume matched
                # to the real level. (A reading from before the sleep doesn't
                # count - that music was paused by the sleep itself.)
                # Sleep/wake stays in the same process, so a manually
                # browsed theme (hold-and-twist) would otherwise sit there
                # until its own sunrise/sunset expiry - which could be
                # hours away. Every wake is a clean slate: drop back to
                # whatever theme actually applies right now, same as a
                # real cold boot already does (these globals start at None
                # anyway). No more digging back through the whole cycle by
                # hand to get "normal" back.
                _theme_override = None
                _night_override = None
                _theme_override_expires_at = None
                try:
                    wake_target = weather_temp if weather_temp is not None else 65.0
                    play_boot_sequence(fonts_dict, is_night_mode(sunrise_time, sunset_time), wake_target)
                    needle = NeedlePhysics(wake_target)
                except Exception as e:
                    print(f"Wake animation failed: {e}")
                prev_sleeping_state = False

            if sleeping:
                # Dark until the knob is held again - or until music starts
                # playing on the radio (the network worker keeps a slow
                # Spotify poll going while asleep, to notice exactly that).
                show_frame(Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)))
                time.sleep(0.1)
                continue

            if (_theme_override_expires_at is not None
                    and datetime.datetime.now() >= _theme_override_expires_at):
                # A manually-browsed theme (and/or forced day/night look) has
                # run its course - back to normal auto behavior until the
                # knob is used again.
                print("Theme preview expired - back to auto")
                _theme_override = None
                _night_override = None
                _theme_override_expires_at = None

            # Only music actually playing through the radio shows the playing
            # screen, and short network hiccups don't flash it back to the
            # clock (see _believable_playback).
            radio_playback = _believable_playback(playback_snap, now_ts)
            is_playing = radio_playback is not None

            current_night_mode = is_night_mode(sunrise_time, sunset_time)
            if current_night_mode != prev_night_mode and not transitioning:
                transitioning = True
                transition_start = now_ts
                transition_from = night_progress
                transition_to = 1.0 if current_night_mode else 0.0
                reappearing = False
                prev_night_mode = current_night_mode

            if transitioning:
                elapsed = now_ts - transition_start
                frac = min(1.0, elapsed / MODE_TRANSITION_SECONDS)
                night_progress = transition_from + (transition_to - transition_from) * smoothstep(0, 1, frac)
                gauge_alpha = max(0.0, 1.0 - frac ** 0.45)
                if frac >= 1.0:
                    transitioning = False
                    reappearing = True
                    reappear_start = now_ts
            elif reappearing:
                elapsed = now_ts - reappear_start
                frac = min(1.0, elapsed / GAUGE_REAPPEAR_SECONDS)
                gauge_alpha = smoothstep(0, 1, frac)
                if frac >= 1.0:
                    reappearing = False
                    gauge_alpha = 1.0
            else:
                gauge_alpha = 1.0

            current_minute = datetime.datetime.now().strftime("%M")
            if current_minute != prev_minute and not digit_roll_active:
                digit_roll_active = True
                digit_roll_start = now_ts
                digit_roll_old_minute = prev_minute
                prev_minute = current_minute

            digit_roll_progress = None
            if digit_roll_active:
                elapsed = now_ts - digit_roll_start
                digit_roll_progress = min(1.0, elapsed / 0.28)
                if digit_roll_progress >= 1.0:
                    digit_roll_active = False
                    digit_roll_progress = None

            # Quantized to discrete steps. The raw lamp value is a pair of
            # slow sines, so it lands on a slightly different number every
            # single frame - and since it's applied as a brightness multiply
            # across the WHOLE image, that nudged every pixel by a unit or
            # two and made the entire screen read as "changed" to the
            # dirty-row diff in show_frame(). Snapping it to ~0.004 steps is
            # far below the visible threshold (about 1 level out of 255) but
            # means the full-screen repaint only happens when the glow
            # actually crosses a step, not 15 times a second.
            lamp_level = round(lamp.level(t, dt) / 0.004) * 0.004
            bulb_level = bulb_breathe(t)

            if weather_temp is not None:
                needle_value = needle.step(weather_temp, dt)
            else:
                needle_value = needle.value
            needle_energy = min(abs(needle.velocity) / 15.0, 1.0)

            _prof_render_start = time.perf_counter()
            if is_playing:
                track = radio_playback['item']
                # Song change is a clean cut - straight to the next track's
                # artwork. No static blip, no dissolve.

                duration_ms = track.get('duration_ms') or 1
                # Advance the last real reading by however long ago we took it.
                progress_ms = playback_snap[1] + (now_ts - playback_snap[2]) * 1000.0
                if progress_ms >= duration_ms:
                    # Track has run out - clamp the bar and ask the worker for
                    # a fresh poll right away, so the song change lands
                    # promptly instead of up to a full interval late.
                    # Asked ONCE per reading: this runs every frame, and when
                    # Spotify keeps reporting the finished song (end of a
                    # playlist, or a stale reading during an outage) asking
                    # every frame turned into a poll every second, nonstop.
                    progress_ms = duration_ms
                    # Only when Spotify's own reading was still short of the
                    # end (so it's really our clock that ran out), and only
                    # once per reading.
                    if (_end_poll_asked_for != playback_snap[2]
                            and playback_snap[1] < duration_ms - 1000):
                        _end_poll_asked_for = playback_snap[2]
                        _request_spotify_poll()
                blink_on = int(t * 2) % 2 == 0
                frame = draw_album_art(fonts_dict, track, int(progress_ms), duration_ms, blink_on, t)
            else:
                _now = datetime.datetime.now()
                _hour_str = _now.strftime("%I").lstrip("0") or "12"
                _minute_str = _now.strftime("%M")
                _forecast_showing = time.time() < _forecast_display_until

                _needs_render = (
                    _cached_clock_frame is None
                    or transitioning
                    or reappearing
                    or digit_roll_active
                    or _minute_str != _cached_minute_str
                    or connected != _cached_connected
                    or _forecast_showing != _cached_forecast_showing
                    or abs(needle_value - (_cached_needle_value or 0)) > NEEDLE_DIRTY_THRESHOLD
                    or abs(bulb_level - (_cached_bulb_level or 0)) > BULB_DIRTY_THRESHOLD
                    or abs(lamp_level - (_cached_lamp_level or 0)) > LAMP_DIRTY_THRESHOLD
                )

                # Gauge fades out (not just visually hidden - genuinely not
                # drawn) whenever the forecast overlay is showing, using
                # the exact same gauge_alpha mechanism that already handles
                # the gauge's dissolve during day/night transitions -
                # reused rather than adding a new "suppress" parameter.
                _effective_gauge_alpha = 0.0 if _forecast_showing else gauge_alpha

                if _needs_render:
                    frame = render_frame(t, night_progress, _effective_gauge_alpha, needle_value, lamp_level, bulb_level,
                                          digit_roll_progress=digit_roll_progress,
                                          old_minute=digit_roll_old_minute if digit_roll_active else None,
                                          new_minute=_minute_str, hour_str=_hour_str,
                                          connected=connected, needle_energy=needle_energy)
                    _cached_clock_frame = frame
                    _cached_needle_value = needle_value
                    _cached_bulb_level = bulb_level
                    _cached_lamp_level = lamp_level
                    _cached_connected = connected
                    _cached_minute_str = _minute_str
                    _cached_forecast_showing = _forecast_showing
                else:
                    frame = _cached_clock_frame

                if _forecast_showing:
                    frame = frame.copy()
                    draw_forecast_overlay(frame, current_night_mode, _forecast_data)

            _prof_render_total += time.perf_counter() - _prof_render_start

            if holiday_active():
                # Drawn here rather than inside render_frame so the cached
                # clock frame isn't mutated - the string twinkles every
                # frame, the face underneath usually doesn't.
                frame = frame.copy()
                holiday.draw(frame, t, dt, current_night_mode)
                draw_holiday_trees(frame, current_night_mode)

            if spooky_active():
                frame = frame.copy()
                web = _get_web_sprite(current_night_mode)
                frame.paste(web, (0, 0), web)
                draw_jackolanterns(frame, current_night_mode, t)

                _now_ts = time.time()
                spider.maybe_start(_now_ts, other_active=bats.active)
                spider.step(dt)
                spider.draw(frame, current_night_mode, t)

                bats.maybe_start(_now_ts, other_active=spider.active())
                bats.step(dt)
                bats.draw(frame, current_night_mode, t)

            if thanksgiving_active():
                frame = frame.copy()
                garland = _get_garland_sprite(current_night_mode)
                frame.paste(garland, (0, 0), garland)
                draw_harvest_display(frame, current_night_mode, t)

                _now_ts2 = time.time()
                turkey.maybe_start(_now_ts2)
                turkey.step(dt)
                turkey.draw(frame, current_night_mode, t)

            if valentine_active():
                frame = frame.copy()
                banner = _get_banner_sprite(current_night_mode)
                frame.paste(banner, (0, 0), banner)
                draw_valentine_display(frame, current_night_mode, t)

                _now_ts3 = time.time()
                heart_burst.maybe_start(_now_ts3)
                heart_burst.step(dt)
                heart_burst.draw(frame, current_night_mode, t)

            if july4_active():
                frame = frame.copy()
                bunting = _get_bunting_sprite(current_night_mode)
                frame.paste(bunting, (0, 0), bunting)
                draw_july4_flags(frame, current_night_mode, t)

                _now_ts4 = time.time()
                firework.maybe_start(_now_ts4)
                firework.step(dt)
                firework.draw(frame, current_night_mode, t)

            if stpats_active():
                frame = frame.copy()
                garland = _get_stpats_garland_sprite(current_night_mode)
                frame.paste(garland, (0, 0), garland)
                draw_stpats_display(frame, current_night_mode, t)

                _now_ts5 = time.time()
                stpats_rainbow.maybe_start(_now_ts5)
                stpats_rainbow.step(dt)
                stpats_rainbow.draw(frame, current_night_mode, t)

            if easter_active():
                frame = frame.copy()
                bunting = _get_easter_bunting_sprite(current_night_mode)
                frame.paste(bunting, (0, 0), bunting)
                draw_easter_display(frame, current_night_mode, t)

                _now_ts6 = time.time()
                easter_bunny.maybe_start(_now_ts6)
                easter_bunny.step(dt)
                easter_bunny.draw(frame, current_night_mode, t)

            _bday = _active_birthday()
            if _bday is not None:
                frame = frame.copy()
                bunting = _get_party_bunting_sprite(current_night_mode)
                frame.paste(bunting, (0, 0), bunting)
                draw_birthday_display(frame, current_night_mode, t, _bday[0])

                _now_ts7 = time.time()
                confetti.maybe_start(_now_ts7)
                confetti.step(dt)
                confetti.draw(frame, current_night_mode, t)

            volume_needle_value = volume_needle.step(_current_volume, dt, stiffness=1.6)
            _vol_elapsed = time.time() - _volume_last_change_ts if _volume_last_change_ts > 0 else 999.0
            _vol_brightness = max(0.0, 1.0 - _vol_elapsed / VOLUME_GAUGE_ACTIVE_SECONDS)
            frame = draw_volume_gauge(frame, volume_needle_value, _vol_brightness, current_night_mode)

            if _last_tap_ts and (now_ts - _last_tap_ts) < TAP_PULSE_DURATION:
                _tap_p = (now_ts - _last_tap_ts) / TAP_PULSE_DURATION
                _tap_alpha = int(200 * (1.0 - _tap_p))
                if _tap_alpha > 4:
                    frame = frame.copy()
                    _tap_glow = _radial_glow(TAP_PULSE_RADIUS * 2, TAP_PULSE_RADIUS * 2,
                                              TAP_PULSE_RADIUS, TAP_PULSE_RADIUS, TAP_PULSE_RADIUS,
                                              TAP_PULSE_COLOR, _tap_alpha)
                    frame.paste(_tap_glow, (int(_last_tap_x - TAP_PULSE_RADIUS),
                                             int(_last_tap_y - TAP_PULSE_RADIUS)), _tap_glow)

            _prof_write_start = time.perf_counter()
            show_frame(frame)
            _prof_write_total += time.perf_counter() - _prof_write_start
            _prof_count += 1
            if PROFILING and now_ts - _prof_last_print >= 3.0 and _prof_count > 0:
                print(f"[profile] avg render: {(_prof_render_total/_prof_count)*1000:.2f} ms | "
                      f"avg show_frame: {(_prof_write_total/_prof_count)*1000:.2f} ms | "
                      f"{_prof_count} frames ({_prof_count/(now_ts-_prof_last_print):.1f} fps)")
                _tot_writes = _fb_write_calls + _fb_skipped_frames
                if _tot_writes > 0:
                    _avg_rows = (_fb_rows_written / _fb_write_calls) if _fb_write_calls else 0
                    print(f"[profile-fb] avg rows written: {_avg_rows:.0f}/{HEIGHT} "
                          f"({_avg_rows/HEIGHT*100:.0f}% of screen) | "
                          f"{_fb_skipped_frames} frames skipped entirely (no change)")
                    _fb_rows_written = 0
                    _fb_write_calls = 0
                    _fb_skipped_frames = 0
                if _render_section_count > 0:
                    breakdown = " | ".join(
                        f"{name}: {(total/_render_section_count)*1000:.2f}ms"
                        for name, total in _render_section_times.items()
                    )
                    print(f"[profile-detail] {breakdown}")
                    _render_section_times.clear()
                    _render_section_count = 0
                _prof_render_total = 0.0
                _prof_write_total = 0.0
                _prof_count = 0
                _prof_last_print = now_ts

            # Adaptive pacing: sleep only what's left of the frame budget.
            # If the frame already took longer than the budget, don't sleep
            # at all - previously this always slept a flat 150ms on top of
            # the frame's real cost regardless of how long it took.
            _frame_elapsed = time.time() - now_ts
            time.sleep(max(0.0, TARGET_FRAME_SECONDS - _frame_elapsed))

        except KeyboardInterrupt:
            print("Stopped.")
            break
        except Exception as e:
            print(f"Loop error (continuing): {e}")
            time.sleep(2)


if __name__ == "__main__":
    main_loop()
