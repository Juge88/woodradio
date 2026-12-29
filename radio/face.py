"""The idle clock face: logo, ON AIR lamp, temperature and volume gauges, render_frame()."""

from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter, ImageChops
import numpy as np
import math
import random
import datetime
import hashlib
import os
import time

from radio.display import downsample, even_red, HEIGHT, SAFE_RIGHT, SAFE_TOP, SCALE, SH, SW, WIDTH
from radio.gfx import (_rf_mark, blend_color, build_diffuse_illumination_field, CREAM,
    CREAM_DIM, draw_embossed_text, draw_fine_grain_texture, draw_linen_texture,
    draw_glow_text, draw_rolling_digit, FONT, fonts, get_cached_background, INK_BLACK,
    INK_DIM, INK_HIGHLIGHT, LOGO_HOME_CY, LOGO_HOME_WIDTH, LOGO_PATH, LOGO_RED_DAY, NEEDLE_RED, ON_AIR_RED,
    small_text_weight, smoothstep)
from radio.look import CRISP
import radio.gfx as gfx
import themes
from radio import dial, needles, snowpack

# ======================================================================
# Logo
# ======================================================================

_logo_mask_cache = None
_logo_resize_cache = {}


LOGO_SPECK_FLOOR = 40     # the logo file has faint specks and a stray edge line - ignore anything this light
LOGO_CROP_LEVEL = 60      # crop to where the actual lettering is
LOGO_BOLD = 3             # thicken the strokes a touch so the script holds up small


def get_logo_mask():
    """New Gwaltney logo ships as dark strokes on a flat white background
    (no real transparency), so build the mask from inverted luminance.

    Cropped to the lettering itself: the file carries faint specks and an
    edge line, and cropping at the old faint threshold kept a box about three
    times taller than the letters - so the logo drew small and sat off from
    where the layout meant it to be."""
    global _logo_mask_cache
    if _logo_mask_cache is not None:
        return _logo_mask_cache
    logo = Image.open(LOGO_PATH).convert("L")
    arr = 255 - np.array(logo).astype(np.int16)
    arr[arr < LOGO_SPECK_FLOOR] = 0
    alpha_img = Image.fromarray(arr.clip(0, 255).astype(np.uint8), mode="L")
    bbox = alpha_img.point(lambda p: 255 if p > LOGO_CROP_LEVEL else 0).getbbox()
    alpha = alpha_img.crop(bbox)
    if LOGO_BOLD > 1:
        alpha = alpha.filter(ImageFilter.MaxFilter(LOGO_BOLD))
    _logo_mask_cache = alpha
    return alpha


def logo_top_for_centre(width, centre_y):
    """draw_logo() takes the logo's TOP edge - this finds it for a centre."""
    mask = get_logo_mask()
    return centre_y - int(width * (mask.height / mask.width)) / 2.0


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


# ======================================================================
# Holiday looks. A theme file can give the whole face its own colours
# (LOOK) and a scene painted into the background behind the gauge
# (scene()). Nothing here draws decorations - those come from the theme's
# Decor, over the finished face. See themes/__init__.py.
# ======================================================================
_theme_bg_cache = {}
THEME_BG_CACHE_MAX = 16          # enough for every theme's day and night while browsing on the knob
_field_cache = {}
SCENE_DISK_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "themes", "scene_cache")
_scene_hash_cache = {}


def _field_image(night_mode):
    """The face's soft background lighting. The same every time for day and for
    night, so it's worked out once (it was the slowest part of a theme's look)."""
    img = _field_cache.get(bool(night_mode))
    if img is None:
        field = build_diffuse_illumination_field(seed=11 if night_mode else 7)
        img = _field_cache[bool(night_mode)] = Image.fromarray((field * 255).astype(np.uint8), mode="L")
    return img


def _scene_disk_path(theme, night_mode):
    """Where a theme's finished scene is kept on disk, or None. Only for scenes
    that never change (no scene_key); the name carries a fingerprint of the
    theme's drawing code, so an update that redraws it never reuses a stale one."""
    if (getattr(theme, "scene_key", None) is not None or not getattr(theme, "__file__", None)
            or getattr(theme, "SCENE_DISK_CACHE", True) is False):
        return None
    name = getattr(theme, "NAME", None)
    if not name:
        return None
    fp = _scene_hash_cache.get(name)
    if fp is None:
        h = hashlib.sha1()
        here = os.path.dirname(os.path.abspath(theme.__file__))
        for f in (theme.__file__, os.path.join(here, "drawkit.py"), os.path.join(here, "base.py")):
            try:
                with open(f, "rb") as fh:
                    h.update(fh.read())
            except OSError:
                pass
        fp = _scene_hash_cache[name] = h.hexdigest()[:10]
    return os.path.join(SCENE_DISK_DIR, f"{name}_{'night' if night_mode else 'day'}_{fp}.png")


def theme_scene(theme, night_mode):
    """The theme's scene layer. Big scenes take seconds to draw on the Pi (the
    birthday table was the worst), so a finished one is saved to disk and
    simply loaded after that - including the copies that come with an update."""
    path = _scene_disk_path(theme, night_mode)
    if path is not None:
        try:
            with Image.open(path) as im:
                img = im.convert("RGBA")
            if img.size == (SW, SH):
                return img
        except Exception:
            pass
    img = theme.scene(night_mode)
    if path is not None:
        try:
            os.makedirs(SCENE_DISK_DIR, exist_ok=True)
            prefix = os.path.basename(path).rsplit("_", 1)[0] + "_"
            for old in os.listdir(SCENE_DISK_DIR):
                if old.startswith(prefix) and old.endswith(".png"):
                    os.remove(os.path.join(SCENE_DISK_DIR, old))
            tmp = path + ".tmp"
            img.save(tmp, "PNG")
            os.replace(tmp, path)
        except Exception as e:
            print(f"Couldn't save the {getattr(theme, 'NAME', '?')} scene: {e}")
    return img


def face_palette():
    """The face's colours right now - the active holiday's, or the stock look."""
    theme = themes.look_theme()
    look = getattr(theme, "LOOK", None) or {}
    day, night = look.get("day", {}), look.get("night", {})
    has_scene = hasattr(theme, "scene")
    return {
        "ink": day.get("text", INK_BLACK),
        "ink_dim": day.get("dim", INK_DIM),
        "cream": night.get("text", CREAM),
        "cream_dim": night.get("dim", CREAM_DIM),
        "logo_day": day.get("logo", LOGO_RED_DAY),
        "logo_night": night.get("logo", night.get("text", CREAM)),
        # a soft plate behind the gauge numbers, only when a scene is
        # painted behind them (it keeps them readable over trees etc.)
        "halo_day": day.get("bg") if has_scene else None,
        "halo_night": night.get("bg") if has_scene else None,
    }


def _snow_shown(theme, night_mode):
    """Which depth of piled-up snow this theme's background has (0 for none)."""
    name = getattr(theme, "NAME", None)
    if name not in snowpack.THEMES or getattr(theme, "scene", None) is None:
        return 0
    try:
        return snowpack.layer_for(name, night_mode, lambda: theme_scene(theme, night_mode))[1]
    except Exception:
        return 0


def face_background(night_mode):
    """The 2x background for the face: stock, or the active holiday's colours
    with its scene painted in. Built once per theme and look, then copied."""
    theme = themes.look_theme()
    look = getattr(theme, "LOOK", None)
    if not look:
        return get_cached_background(night_mode)
    key_fn = getattr(theme, "scene_key", None)
    key = (getattr(theme, "NAME", id(theme)), night_mode, key_fn() if key_fn else None, _snow_shown(theme, night_mode))
    cached = _theme_bg_cache.get(key)
    if cached is None:
        spec = look["night" if night_mode else "day"]
        img = Image.composite(Image.new("RGB", (SW, SH), spec["glow"]),
                              Image.new("RGB", (SW, SH), spec["bg"]), _field_image(night_mode))
        if getattr(theme, "scene", None) is not None:
            scene = theme_scene(theme, night_mode)
            img = Image.alpha_composite(img.convert("RGBA"), scene)
            snow, _ = snowpack.layer_for(getattr(theme, "NAME", None), night_mode, scene)
            if snow is not None:                       # snow piled up on the scene (radio/snowpack.py)
                img = Image.alpha_composite(img, snow)
            img = img.convert("RGB")
        if getattr(theme, "SMOOTH", False):            # a bright scene: the weave would show in the sky
            pass
        elif night_mode:
            img = draw_linen_texture(img, opacity=22)
        else:
            state = random.getstate()
            random.seed(7)          # same grain every time the look is rebuilt
            img = draw_fine_grain_texture(img, intensity=6)
            random.setstate(state)
        if len(_theme_bg_cache) >= THEME_BG_CACHE_MAX:
            _theme_bg_cache.clear()
        _theme_bg_cache[key] = cached = even_red(img)
    return cached.copy()


def face_content_key():
    """Changes whenever something the face shows changes outside the usual
    clock/needle/lamp inputs: the look switching theme, its background being
    rebuilt (scene_key), or a theme's date-line text (a live score). The main
    loop re-renders the face when this changes."""
    theme = themes.look_theme()
    if theme is None:
        return None
    key_fn = getattr(theme, "scene_key", None)
    line_fn = getattr(theme, "date_line", None)
    try:
        line = line_fn() if line_fn else None
    except Exception:
        line = None
    return (getattr(theme, "NAME", None), key_fn() if key_fn else None, line,
            snowpack.shown_key(getattr(theme, "NAME", None)))


def draw_on_air_indicator(draw, canvas, right_edge_x, y, font, connected, night_mode, bulb_level):
    dot_r = 4 * SCALE
    text = "ON AIR" if connected else "OFF AIR"
    pal = face_palette()
    text_color = pal["cream_dim"] if night_mode else pal["ink_dim"]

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

    draw.text((block_left_x + dot_r * 2 + 6 * SCALE, y), text, font=font, fill=text_color,
              **small_text_weight(text_color))


def bulb_breathe(t):
    """The ON AIR bulb's level. It used to breathe slowly, but the change was
    too small to see and every step forced a full face rebuild - now steady."""
    return 0.91


# ======================================================================
# Compass gauge
# ======================================================================


# Needle silhouette lighting. The needle shape is drawn slightly enlarged into
# a small tile, blurred, and cached - giving a halo (night) or a shadow (day)
# that follows the needle's outline. Cached because the shape never changes;
# only the alpha is scaled per frame to track needle motion. This is also far
# cheaper than blurring a full-canvas layer every frame.
_needle_light_cache = {}


def _skin_light_tile(theme, colour, blur_px, spread, intensity):
    """Glow/shadow tile traced from a themed pointer's own silhouette.
    Same return contract as get_needle_light_tile()."""
    key = ("skin", "plain-meter" if theme is None else getattr(theme, "NAME", id(theme)), colour, round(blur_px, 2),
           round(spread, 3), round(intensity, 2))
    hit = _needle_light_cache.get(key)
    if hit is not None:
        return hit
    top_ext, bot_ext, half = 34 * SCALE, 30 * SCALE, 16 * SCALE     # room below for the meter needle and the lowered stick
    pad = int(blur_px * 3) + 3 * SCALE
    w, h = int(half * 2 + pad * 2), int(top_ext + bot_ext + pad * 2)
    tcx, ty = w / 2.0, pad + top_ext
    src = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw_pointer_marker(ImageDraw.Draw(src), (tcx, ty - 4 * SCALE), math.pi / 2, SCALE)
    sil = src.split()[3]
    if spread > 1.0:
        # grow the outline a touch (the plain arrow's glow is scaled up the
        # same way) so the light reads as a rim around the shape
        grow = max(1, int(round((spread - 1.0) * 20 * SCALE))) | 1
        sil = sil.filter(ImageFilter.MaxFilter(min(grow, 7)))
    sil = sil.filter(ImageFilter.GaussianBlur(blur_px))
    if intensity != 1.0:
        sil = sil.point(lambda p: min(255, int(p * intensity)))
    tile = Image.new("RGBA", (w, h), colour + (0,))
    tile.putalpha(sil)
    out = (tile, -tcx, -ty)
    _needle_light_cache[key] = out
    return out


def get_needle_light_tile(colour, blur_px, spread, intensity=1.0):
    """Returns (tile, offset_x, offset_y) relative to (needle_cx, top_y).

    The silhouette is scaled about the needle's own vertical centre, not about
    top_y (which sits at the needle's base) - otherwise the halo grows upward
    only and reads as a smudge floating above the needle."""
    theme = themes.pointer_theme()
    if getattr(theme, "draw_pointer", None) is not None:
        # A themed pointer (candy cane, broomstick...) gets its glow/shadow
        # from ITS OWN outline. Building it from the plain arrow's shape left
        # a round blob of light or shadow under the skin that didn't match it.
        return _skin_light_tile(theme, colour, blur_px, spread, intensity)
    if PLAIN_POINTER == "meter":
        return _skin_light_tile(None, colour, blur_px, spread, intensity)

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
# scale slides past it; it never rotates itself). Each holiday theme can
# reskin it with its own draw_pointer() (candy cane, Cupid's arrow,
# broomstick...) - see themes/. The plain red arrow below is the original
# look, used whenever no theme is active.
#
# Both call sites just draw a hardcoded triangle+circle in their own local
# coordinates (temp gauge points down, volume gauge points right). Rather
# than duplicate five shapes twice in two different orientations, this
# builds each shape once in "pointer space" - tip at the origin, forward
# (tail-to-tip) along +x - then rotates/translates into whatever direction
# and pixel scale the caller actually needs.
# ======================================================================


# The plain face's pointer: "meter" = a slim red meter needle rising up
# through the ticks from a pivot hidden behind the logo; "arrow" = the
# original triangle + circle marker. The volume gauge always keeps the arrow.
PLAIN_POINTER = "meter"
METER_BASE = 24          # how far below the tip the needle runs - to the top of the logo's lettering


def _meter_needle(poly, seg, circle):
    """Slim red meter needle, pointing UP: pointer space +x runs down the
    screen here, and (0, 0) sits just above the dial's baseline - so the tip
    is up among the ticks (-x) and the base runs down to the logo (+x)."""
    OUT = (60, 22, 18)
    RED, RED_HI = (200, 36, 32), (236, 96, 84)
    body = [(-27, 0), (-20, -0.8), (METER_BASE, -2.1), (METER_BASE, 2.1), (-20, 0.8)]
    seg(body + [body[0]], OUT, 1.2)
    poly(body, RED)
    seg([(-24, -0.2), (METER_BASE - 3, -1.1)], RED_HI, 0.5)


def draw_pointer_marker(draw, tip, angle, scale, plain=None):
    """Draws the fixed pointer/needle marker at `tip` (a world (x, y) pair),
    pointing along `angle` (radians, standard atan2 convention: 0 = +x,
    pi/2 = +y). `scale` is the caller's own pixel-per-unit factor (SCALE for
    the temp gauge, PATCH_SCALE for the volume gauge) so each keeps its
    existing on-screen size. Picks its look from themes.pointer_theme()."""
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

    theme = themes.pointer_theme()
    skin = getattr(theme, "draw_pointer", None)
    if skin is not None:
        # Each theme's pointer lives in its own file - see themes/*.py.
        skin(poly, seg, circle)
    elif (plain or PLAIN_POINTER) == "meter":
        _meter_needle(poly, seg, circle)
    else:
        # OG look - unchanged from the original triangle + circle.
        poly([(-18, -6), (-18, 6), (0, 0)], NEEDLE_RED)
        circle(1, 0, 5, NEEDLE_RED)


def draw_compass_gauge_layer(cx, top_y, radius, needle_display_value, ppd_at_top,
                              label_font, tick_color, label_color, size,
                              night_mode=False, needle_energy=0.0, label_halo=None):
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
    if CRISP:
        # even, so the boot sweep's band (shrunk on its own) lines up pixel for
        # pixel with the full face shrunk in one go - no 1px hop at the handoff
        band_top -= band_top % SCALE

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
            if label_halo is not None:
                # soft plate in the background colour so the number stays
                # readable over whatever the holiday scene puts behind it
                draw.text((lx, ly), label, font=label_font, fill=label_halo + (150,),
                          stroke_width=5, stroke_fill=label_halo + (150,))
            draw.text((lx, ly), label, font=label_font, fill=label_color + (255,),
                      **small_text_weight(label_color))

    # Needle depth. Both the night glow and the day shadow are built from the
    # needle's OWN silhouette rather than a generic blob, so the light hugs the
    # shape tightly instead of washing the whole area. Small blur radii keep it
    # close in - a broad soft halo reads as ambient haze and disappears.
    needle_cx = cx
    themed = needles.picture(getattr(themes.pointer_theme(), "NAME", None), bool(night_mode), SCALE)       # a holiday's own (radio/needles.py)
    if themed is not None:
        im, (ax, ay) = themed
        layer.paste(im, (int(round(cx)) - ax, int(round(local_top_y - 4 * SCALE)) - ay), im)
        return layer, band_top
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

    themed = needles.picture(getattr(themes.pointer_theme(), "NAME", None), False, PATCH_SCALE, shade=False)
    over = left_x - 26 if themed is not None else 0          # (a holiday's needle comes in from the edge of the screen)
    patch_w, patch_h = 100 + over, 180
    patch_origin_x, patch_origin_y = left_x - 26 - over, cy - patch_h // 2

    layer = Image.new("RGBA", (patch_w * PATCH_SCALE, patch_h * PATCH_SCALE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    def to_local(x, y):
        return ((x - patch_origin_x) * PATCH_SCALE, (y - patch_origin_y) * PATCH_SCALE)

    pal = face_palette()
    dim = pal["cream_dim"] if night_mode else pal["ink_dim"]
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
    if themed is not None:
        im, (ax, ay) = themed
        im = im.transpose(Image.Transpose.ROTATE_270)         # (what was up points right)
        tx, ty = to_local(left_x - 2, cy)
        tip = im.width - (ay + int(needles.TIP * PATCH_SCALE))
        x, y = int(round(tx - tip)), int(round(ty - ax))
        im = im.crop((max(0, -x), 0, im.width, im.height))
        layer.alpha_composite(im, (max(0, x), y))
    else:
        draw_pointer_marker(draw, to_local(left_x - 4, cy), 0.0, PATCH_SCALE, plain="arrow")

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
# The holiday faces' clock numbers
#
# The numbers go onto a finished face, last of all. The face without them is
# kept, so a minute rolling over only moves numbers about - rebuilding the
# whole face (~140ms on the Pi) for each step left a roll two or three steps.
# After dark they're lit from inside like the plain face's (radio/dial.py),
# each in its theme's own colour.
# ======================================================================
LIT_GLOW = ((1.4, 0.30), (4.5, 0.26), (13.0, 0.24))     # the light round a number: (how far, how strong)
LIT_LOGO_GLOW = ((1.2, 0.22), (3.5, 0.16), (9.0, 0.16))  # and round the name
LIT_CORE, LIT_WHITE = 0.42, (255, 246, 222)              # how far a lit number's own colour goes toward (warm) white
LIT_DEPTH = 1.7                # the glow is this much deeper a colour than the number
LIT_PAD = 38                   # room for the glow
ROLL_NEEDLE = 0.35             # the needle can be this far on from the kept face while a minute rolls

_kept_face = {}
_lit_logo = {}
_ROOT = np.sqrt(np.arange(65026)).round().astype(np.uint8)


def _clock_places(hour, minute):
    """Where the hour, colon and minute go on the 2x face: [(text, x)], the
    top, and where they end."""
    font = fonts["clock_big"]
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))

    def width(s):
        b = d.textbbox((0, 0), s, font=font)
        return b[2] - b[0]
    b = d.textbbox((0, 0), f"{hour}:{minute}", font=font)
    top = (SH - (b[3] - b[1])) / 2 - 60 * SCALE
    wh, wc, wm = width(hour), width(":"), width(minute)
    x = SW / 2 - (wh + wc + wm) / 2
    return [(hour, x), (":", x + wh), (minute, x + wh + wc)], top, x + wh + wc + wm


def _clock_mask(hour, minute, roll=None, old_minute=None, pad=0):
    """The numbers as a mask on the screen's own pixels: (mask, left, top).
    Mid-roll the old minute goes up and out as the new one comes up behind it,
    and the hour glides over if the new minute is wider or narrower."""
    font = fonts["clock_big"]
    parts, top, right = _clock_places(hour, minute)
    if roll is None or old_minute is None:
        words, travel = [(s, x, 0.0, 1.0) for s, x in parts], 0.0
        left = parts[0][1]
    else:
        roll = min(1.0, max(0.0, roll))
        was, _, was_right = _clock_places(hour, old_minute)
        over = was[0][1] - parts[0][1]
        glide = over * (1.0 - smoothstep(0, 1, roll))
        eased, travel = gfx.ease_out_back(roll, overshoot=1.3), font.size * dial.DIGIT_ROLL
        words = [(s, x + glide, 0.0, 1.0) for s, x in parts[:2]]
        words += [(old_minute, was[2][1] - over + glide, -eased * travel, max(0.0, 1.0 - roll * 1.8)),
                  (minute, parts[2][1] + glide, (1.0 - eased) * travel, min(1.0, roll * 1.6))]
        left, right = min(parts[0][1], was[0][1]), max(right, was_right)
    box = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), "0123456789:", font=font)
    x0 = max(0, int(left / SCALE) - 8 - pad)
    x1 = min(WIDTH, int(right / SCALE) + 12 + pad)
    y0 = max(0, int((top + box[1] - travel * 1.15) / SCALE) - 3 - pad)
    y1 = min(HEIGHT, int((top + box[3] + travel) / SCALE) + 4 + pad)
    mask = None
    for text, x, dy, level in words:
        if level <= 0.0:
            continue
        m = Image.new("L", ((x1 - x0) * SCALE, (y1 - y0) * SCALE), 0)
        # (whole steps of the 2x picture: a part step above the edge trims the letters' tops)
        ImageDraw.Draw(m).text((round(x) - x0 * SCALE, round(top + dy) - y0 * SCALE), text, font=font, fill=int(255 * level))
        mask = m if mask is None else ImageChops.lighter(mask, m)
    return mask.reduce(SCALE), x0, y0


def _glow_light(mask, colour, glow, level):
    """The light round a lit shape, as squares of brightness (squares add up
    much as real light does)."""
    w, h = mask.size
    total = np.zeros((h, w), dtype=np.float32)
    for far, strong in glow:
        less = 4 if far > 8 else 2 if far > 3 else 1    # the softer it is, the smaller it can be worked out
        if less > 1:
            small = mask.resize((max(1, w // less), max(1, h // less)), Image.BOX).filter(ImageFilter.GaussianBlur(far / less))
            blurred = small.resize((w, h), Image.BILINEAR)
        else:
            blurred = mask.filter(ImageFilter.GaussianBlur(far))
        total += np.asarray(blurred, dtype=np.float32) * strong
    peak = float(max(colour)) or 1.0
    deep = np.array([(c / peak) ** (2 * LIT_DEPTH) for c in colour], dtype=np.float32) * 255.0 * level * dial.NIGHT_GLOW
    return (total[..., None] * deep).astype(np.uint32)


def _add_light(img, at, light):
    x, y = at
    h, w = light.shape[:2]
    area = np.array(img.crop((x, y, x + w, y + h)), dtype=np.uint32)
    area *= area
    area += light
    np.minimum(area, 65025, out=area)
    img.paste(Image.fromarray(_ROOT[area]), at)


def _dimmed(colour, lamp_level):
    return tuple(min(255, int(c * lamp_level)) for c in colour)


def _paleness(colour):
    """1 for a pale colour, less for a strong one: orange mixed with white goes
    salmon, so the Flyers' and Halloween's numbers keep nearly all their own."""
    pale = min(1.0, sorted(colour)[1] / float(max(colour) or 1))
    return max(0.12, smoothstep(0.35, 0.80, pale))


def _set_clock(face, night_progress, text_color, lamp_level, hour, minute, roll=None, old_minute=None):
    """The numbers onto a finished face (which is left as it was)."""
    img = face.copy()
    rolling = roll is not None and old_minute is not None
    if night_progress > 0.5:
        lit = min(1.0, (night_progress - 0.5) * 2)
        mask, x, y = _clock_mask(hour, minute, roll, old_minute, pad=LIT_PAD)
        _add_light(img, (x, y), _glow_light(mask, text_color, LIT_GLOW, lit * lamp_level ** 2))
        img.paste(_dimmed(blend_color(text_color, LIT_WHITE, LIT_CORE * lit * _paleness(text_color)), lamp_level), (x, y), mask)
    elif rolling:
        mask, x, y = _clock_mask(hour, minute, roll, old_minute)
        img.paste(_dimmed(INK_HIGHLIGHT, lamp_level), (x - 1, y - 1), mask.point([v // 3 for v in range(256)]))
        img.paste(_dimmed(text_color, lamp_level), (x, y), mask)
    else:
        # printed on the 2x background and brought down with it, as ever
        parts, top, right = _clock_places(hour, minute)
        font = fonts["clock_big"]
        d = ImageDraw.Draw(Image.new("L", (1, 1)))
        b = d.textbbox((0, 0), f"{hour}:{minute}", font=font)
        box = (max(0, int(parts[0][1] / SCALE) - 8), max(0, int(top / SCALE) - 2),    # (from above the type's own top line)
               min(WIDTH, int(right / SCALE) + 12), min(HEIGHT, int((top + b[3]) / SCALE) + 4))
        big = _day_card().crop(tuple(v * SCALE for v in box))
        d = ImageDraw.Draw(big)
        for text, x in parts:
            draw_embossed_text(d, (x - box[0] * SCALE, top - box[1] * SCALE), text, font, text_color, INK_HIGHLIGHT)
        img.paste(ImageEnhance.Brightness(big.reduce(SCALE)).enhance(lamp_level), box[:2])
    return img


def _day_card():
    return face_background(False)


def _light_logo(img, colour, lamp_level, lit):
    """The name's glow at night, to go under it."""
    if _lit_logo.get("key") != colour:
        w = LOGO_HOME_WIDTH
        big = get_logo_mask()
        h, pad = int(w * (big.height / big.width)), 30
        m = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
        m.paste(big.resize((w, h), Image.LANCZOS), (pad, pad))
        x, y = int(WIDTH / 2 - w / 2) - pad, int(logo_top_for_centre(w, LOGO_HOME_CY)) - pad
        light = _glow_light(m, colour, LIT_LOGO_GLOW, 1.0)[:HEIGHT - y]
        _lit_logo.update(key=colour, light=light, at=(x, y))
    light, k = _lit_logo["light"], int(256 * lit * lamp_level ** 2)
    _add_light(img, _lit_logo["at"], light if k == 256 else light * k >> 8)


def _keep_key(night_progress, gauge_alpha, connected):
    return (face_content_key(), night_progress, round(gauge_alpha, 3), connected, datetime.date.today())


def render_frame(t, night_progress, gauge_alpha, needle_value, lamp_level, bulb_level,
                  digit_roll_progress=None, old_minute=None, new_minute="45", hour_str="8",
                  connected=True, needle_energy=0.0, show_gauge=None):
    """night_progress: 0 = full day, 1 = full night (drives background/text crossfade).
    gauge_alpha: independent 0..1 - dissolves during the transition, then fades back
    in afterward once night mode has settled, using night-mode colors.
    show_gauge: the plain face only (radio/dial.py) - whether the gauge is there at
    all. Its gauge stays put at dusk and dawn, while the light changes round it."""
    if dial.ready():
        return dial.render(smoothstep(0, 1, night_progress), needle_value, hour_str, new_minute, connected, lamp_level,
                           gauge=gauge_alpha > 0.02 if show_gauge is None else show_gauge,
                           roll=digit_roll_progress, old_minute=old_minute)
    _t0 = time.perf_counter()
    if getattr(themes.look_theme(), "NO_GAUGE", False):      # race day: the dial's put away
        gauge_alpha = 0.0

    pal = face_palette()
    settled = CRISP and (night_progress <= 0.0 or night_progress >= 1.0)
    if digit_roll_progress is not None and old_minute is not None and settled:
        kept = _kept_face
        if (kept.get("key") == _keep_key(night_progress, gauge_alpha, connected) and kept["lamp"] == lamp_level
                and abs(kept["needle"] - needle_value) < ROLL_NEEDLE):
            return _set_clock(kept["face"], night_progress, pal["cream"] if night_progress >= 1.0 else pal["ink"],
                              lamp_level, hour_str, new_minute, digit_roll_progress, old_minute)
    clock_last = settled or (CRISP and night_progress > 0.5)      # see _set_clock()
    bg_blend_t = smoothstep(0, 1, night_progress)
    # only mix the day and night backgrounds while it's actually changing over
    # (dusk/dawn) - the rest of the time one of them is all there is
    if bg_blend_t <= 0.0:
        img = face_background(False)
    elif bg_blend_t >= 1.0:
        img = face_background(True)
    else:
        img = Image.blend(face_background(False), face_background(True), bg_blend_t)
    _t0 = _rf_mark("bg_blend", _t0)

    text_color = blend_color(pal["ink"], pal["cream"], bg_blend_t)
    dim_color = blend_color(pal["ink_dim"], pal["cream_dim"], bg_blend_t)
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

    if clock_last:
        pass
    elif night_progress > 0.5:
        glow_alpha = int(160 * min(1.0, (night_progress - 0.5) * 2))
        draw_glow_text(img, (start_x, time_y), hour_display, time_font, text_color, glow_alpha=glow_alpha)
        draw_glow_text(img, (start_x + hour_w, time_y), ":", time_font, text_color, glow_alpha=glow_alpha)
    else:
        draw = ImageDraw.Draw(img)
        highlight = blend_color(INK_HIGHLIGHT, pal["cream"], bg_blend_t)
        draw_embossed_text(draw, (start_x, time_y), hour_display, time_font, text_color, highlight)
        draw_embossed_text(draw, (start_x + hour_w, time_y), ":", time_font, text_color, highlight)

    # Minute - either static or mid-roll
    if clock_last:
        pass
    elif digit_roll_progress is not None and old_minute is not None:
        draw_rolling_digit(img, start_x + hour_w + colon_w, time_y, old_minute, new_minute,
                            time_font, text_color, digit_roll_progress, night_progress > 0.5)
    else:
        if night_progress > 0.5:
            glow_alpha = int(160 * min(1.0, (night_progress - 0.5) * 2))
            draw_glow_text(img, (start_x + hour_w + colon_w, time_y), new_minute, time_font,
                            text_color, glow_alpha=glow_alpha)
        else:
            draw = ImageDraw.Draw(img)
            highlight = blend_color(INK_HIGHLIGHT, pal["cream"], bg_blend_t)
            draw_embossed_text(draw, (start_x + hour_w + colon_w, time_y), new_minute, time_font,
                                text_color, highlight)

    _t0 = _rf_mark("clock_text", _t0)

    draw = ImageDraw.Draw(img)

    _now_for_date = datetime.datetime.now()
    part1, part2 = _now_for_date.strftime("%a").upper(), _now_for_date.strftime("%b %d").upper()
    # a theme can put its own two-part line in the date's place (Flyers game
    # days: puck drop / score); any problem there just leaves the date
    line_fn = getattr(themes.look_theme(), "date_line", None)
    if line_fn is not None:
        try:
            parts = line_fn()
        except Exception:
            parts = None
        if parts:
            part1, part2 = parts
    # ...or letter it itself, somewhere else (race day has the track's name up over the clock)
    letter = getattr(themes.look_theme(), "paint_date_line", None)
    if letter is None or not letter(draw, part1, part2):
        gap = 22 * SCALE
        date_font = fonts["date"]
        bbox_p1 = draw.textbbox((0, 0), part1, font=date_font)
        bbox_p2 = draw.textbbox((0, 0), part2, font=date_font)
        w1 = bbox_p1[2] - bbox_p1[0]
        w2 = bbox_p2[2] - bbox_p2[0]
        total_w2 = w1 + gap + w2
        start_x2 = (SW - total_w2) / 2
        date_y = SH / 2 + 26 * SCALE
        draw.text((start_x2, date_y), part1, font=date_font, fill=dim_color, **small_text_weight(dim_color))
        draw.text((start_x2 + w1 + gap, date_y), part2, font=date_font, fill=dim_color,
                  **small_text_weight(dim_color))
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
                                                (SW, SH), night_mode=(night_progress > 0.5), needle_energy=needle_energy,
                                                label_halo=pal["halo_night"] if night_progress > 0.5 else pal["halo_day"])
        img = composite_gauge_with_fade(img, gauge_layer, gauge_alpha, gauge_dy)
        draw = ImageDraw.Draw(img)

    _t0 = _rf_mark("gauge", _t0)

    draw_on_air_indicator(draw, img, SW - (18 + SAFE_RIGHT) * SCALE, (16 + SAFE_TOP) * SCALE, fonts["status"],
                           connected, night_progress > 0.5, bulb_level)

    _t0 = _rf_mark("on_air", _t0)

    img = downsample(img, (WIDTH, HEIGHT))
    _t0 = _rf_mark("resize", _t0)
    img = ImageEnhance.Brightness(img).enhance(lamp_level)
    _t0 = _rf_mark("brightness", _t0)

    logo_color = blend_color(pal["logo_day"], pal["logo_night"], bg_blend_t)
    if CRISP and night_progress > 0.5:
        _light_logo(img, tuple(logo_color), lamp_level, min(1.0, (night_progress - 0.5) * 2))
    draw_logo(img, WIDTH / 2, logo_top_for_centre(LOGO_HOME_WIDTH, LOGO_HOME_CY), LOGO_HOME_WIDTH, logo_color,
              night_progress > 0.5, alpha_mult=lamp_level)
    _t0 = _rf_mark("logo", _t0)

    img = apply_edge_light(img, bg_blend_t)
    _t0 = _rf_mark("edge_light", _t0)
    if clock_last:
        if settled:
            _kept_face.update(key=_keep_key(night_progress, gauge_alpha, connected), face=img, lamp=lamp_level, needle=needle_value)
        img = _set_clock(img, night_progress, text_color, lamp_level, hour_str, new_minute, digit_roll_progress, old_minute)
        _t0 = _rf_mark("clock_last", _t0)
    gfx._render_section_count += 1

    return img
