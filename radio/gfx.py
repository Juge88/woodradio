"""Shared look: fonts, colours, textures, glow text, easing and small drawing helpers."""

from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps
import numpy as np
import random
import math
import time

from radio.display import HEIGHT, SCALE, SH, SW
from radio.look import CRISP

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

# ======================================================================
# Crisp 1x text (crisp look) - for text drawn straight onto the finished
# screen-size frame (now-playing screen, forecast) rather than the 2x face.
# Rendered at 2x and averaged down like the face, with the same half-pixel of
# extra weight on small sizes, and optionally a soft shadow: the old hard 1px
# black copy read as a jagged double outline; a small blurred shadow lifts the
# text off busy album art the way printed lettering on glass does. Each
# (text, font, colour, shadow) is rendered once and cached, so the running
# clock and timers cost a paste per frame, not a blur.
# ======================================================================
SHADOW_BLUR = 1.6
SHADOW_STRENGTH = 0.9
_crisp_text_cache = {}
_font_2x_cache = {}


def _font_2x(font):
    big = _font_2x_cache.get(id(font))
    if big is None:
        big = ImageFont.truetype(font.path, font.size * 2)
        _font_2x_cache[id(font)] = big
    return big


def _crisp_text_sprite(text, font, fill, shadow):
    key = (text, id(font), tuple(fill), shadow)
    hit = _crisp_text_cache.get(key)
    if hit is not None:
        return hit
    x0, y0, x1, y1 = font.getbbox(text)
    pad = 5
    w, h = (x1 - x0) + pad * 2, (y1 - y0) + pad * 2
    ox, oy = pad - x0, pad - y0
    mask2 = Image.new("L", (w * 2, h * 2), 0)
    weight = {"stroke_width": 1, "stroke_fill": 255} if font.size < 40 else {}
    ImageDraw.Draw(mask2).text((ox * 2, oy * 2), text, font=_font_2x(font), fill=255, **weight)
    mask = mask2.reduce(2) if hasattr(mask2, "reduce") else mask2.resize((w, h), Image.BOX)
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if shadow:
        soft = mask.filter(ImageFilter.GaussianBlur(SHADOW_BLUR))
        soft = soft.point(lambda p: min(255, int(p * SHADOW_STRENGTH * 1.6)))
        sprite.paste((0, 0, 0, 255), (0, 1), soft.crop((0, 0, w, h - 1)))
    face_layer = Image.new("RGBA", (w, h), tuple(fill) + (0,))
    face_layer.putalpha(mask)
    sprite = Image.alpha_composite(sprite, face_layer)
    if len(_crisp_text_cache) > 200:
        _crisp_text_cache.clear()
    _crisp_text_cache[key] = (sprite, ox, oy)
    return sprite, ox, oy


def draw_crisp_text(canvas, pos, text, font, fill, shadow=False):
    """Draw text at `pos` (same meaning as ImageDraw.text's xy) on a 1x image."""
    sprite, ox, oy = _crisp_text_sprite(text, font, fill, shadow)
    canvas.paste(sprite, (int(round(pos[0] - ox)), int(round(pos[1] - oy))), sprite)


# Crisp look: small text gets a touch more weight. Aeroflow is a thin face -
# at the small sizes (ON AIR, gauge numbers, date) its strokes land around
# one screen pixel and wash out on this panel, especially viewed off-angle.
# A 1px outline in the SAME colour, drawn at 2x, thickens each stroke by
# about half a screen pixel without changing the letter shapes.
SMALL_TEXT_STROKE = 1 if CRISP else 0


def small_text_weight(color):
    """Extra keyword args for ImageDraw.text() on 2x-supersampled small text."""
    if not SMALL_TEXT_STROKE:
        return {}
    if len(color) == 3:
        color = tuple(color) + (255,)
    return {"stroke_width": SMALL_TEXT_STROKE, "stroke_fill": color}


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

    fade_out_alpha = max(0, int(255 * (1 - progress * 1.8)))
    fade_in_alpha = max(0, min(255, int(255 * (progress * 1.6))))

    # Each number is blended onto the picture on its own. Drawn together on
    # one see-through layer, the incoming digits REPLACED the outgoing ones
    # wherever they overlapped - a nearly invisible "03" cut its shape out of
    # the bottom of the "02".
    for text, offset, alpha in ((old_text, old_offset, fade_out_alpha),
                                (new_text, new_offset, fade_in_alpha)):
        if alpha > 0:
            layer = Image.new("RGBA", canvas.size, color + (0,))
            ImageDraw.Draw(layer).text((x, y + offset), text, font=font, fill=color + (alpha,))
            canvas.paste(layer, (0, 0), layer)


# ======================================================================
# Main frame renderer - handles a continuous "night_progress" 0..1 so
# day<->night can crossfade instead of hard-cutting.
# ======================================================================


# Add `PROFILING = True` to config.py (then restart) to get frame timing in
# the journal every 3s - no code edit needed. Remove it again afterwards:
#   [profile]        overall render / show_frame cost and the resulting fps
#   [profile-fb]     how much of the screen is actually being pushed over SPI
#   [profile-detail] render_frame broken down by section
# Left in (rather than deleted) because it's how every performance problem in
# this project has actually been diagnosed - guessing at them went badly.
# Off by default so the journal stays readable and real errors stand out.
try:
    from config import PROFILING
except ImportError:
    PROFILING = False

_render_section_times = {}
_render_section_count = 0


def _rf_mark(name, t_prev):
    if not PROFILING:
        return t_prev
    now = time.perf_counter()
    _render_section_times[name] = _render_section_times.get(name, 0.0) + (now - t_prev)
    return now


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


# Boot/shutdown are built from PARTIAL-screen motion (a travelling logo, a
# wipe) rather than full-screen crossfades. That's a hard constraint, not a
# style choice: a full-screen change is ~307KB over SPI, which is ~102ms at
# 24MHz no matter how fast the render is - about 10fps, which is what made
# the old fades look like a slideshow. Motion that only touches part of the
# screen writes proportionally fewer rows (see show_frame's dirty-row
# diffing) and so actually runs smoothly. The CRT collapse always looked
# good for exactly this reason - it only ever changes a narrow band.
LOGO_BIG_WIDTH = 280
LOGO_HOME_WIDTH = 112          # the logo on the face (was 95, when its crop still carried
                               # a lot of empty margin - see face.get_logo_mask)
LOGO_HOME_CY = HEIGHT - 31     # the centre of the lettering on the face
