"""The hidden 5-day forecast overlay (tap the gauge)."""

from PIL import Image, ImageDraw
import math

from radio.display import WIDTH
from radio.gfx import CREAM, CREAM_DIM, draw_crisp_text, fonts, INK_BLACK, INK_DIM
from radio.look import CRISP
import themes

_forecast_icon_cache = {}


ICON_SIZE = 26
ICON_INK = (46, 40, 36)
SUN, SUN_D, SUN_HI = (252, 196, 50), (214, 136, 20), (255, 236, 150)
DROP = (70, 150, 230)
FLAKE = (120, 170, 230)
BOLT = (252, 204, 40)


def _get_forecast_icon(condition, night_mode):
    """Full-colour weather icon in the same flat, bold-outline style as the
    holiday art: a sun (a crescent moon at night), a puffy two-tone cloud,
    rain drops, a storm cloud with a bolt, snowflakes. Drawn at 4x and
    cached per condition/mode since these repeat across days constantly."""
    key = (condition, night_mode)
    cached = _forecast_icon_cache.get(key)
    if cached is not None:
        return cached
    from themes.drawkit import K, Pen
    size = ICON_SIZE
    s = size / 30.0                                    # drawn on a 30-unit grid
    p = Pen(size, size, ink=ICON_INK)
    c = (condition or "").lower()
    cloud_col = (250, 250, 252) if not night_mode else (196, 200, 212)
    cloud_sh = (206, 214, 226) if not night_mode else (150, 156, 172)

    def cloud(cx, cy, k=1.0, col=None, sh=None):
        circ = [(cx - 7 * k, cy + 2 * k, 5.4 * k), (cx - 1 * k, cy - 3 * k, 7 * k), (cx + 6 * k, cy + 0.5 * k, 5.6 * k),
                (cx + 9.4 * k, cy + 3.6 * k, 3.8 * k), (cx - 10.4 * k, cy + 4.4 * k, 3.4 * k), (cx, cy + 4 * k, 5 * k)]
        p.blobs([(x * s, y * s, r * s) for x, y, r in circ], col or cloud_col, w=0.9)
        p.line([((cx - 9) * s, (cy + 6.6 * k) * s), ((cx + 9) * s, (cy + 6.6 * k) * s)], sh or cloud_sh, 1.2 * s, it=0)

    def sun(cx, cy, r):
        for i in range(8):
            a = i * math.pi / 4
            p.line([((cx + math.cos(a) * (r + 2)) * s, (cy + math.sin(a) * (r + 2)) * s),
                    ((cx + math.cos(a) * (r + 5.4)) * s, (cy + math.sin(a) * (r + 5.4)) * s)], SUN_D, 1.8 * s, it=0)
        p.oval((cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s, SUN, w=0.9)
        p.oval((cx - r * 0.55) * s, (cy - r * 0.6) * s, (cx - r * 0.05) * s, (cy - r * 0.15) * s, SUN_HI, line=None)

    def moon():
        m = Image.new("L", p.im.size, 0)
        md = ImageDraw.Draw(m)
        md.ellipse([8 * s * K, 6 * s * K, 24 * s * K, 22 * s * K], fill=255)
        md.ellipse([13 * s * K, 3 * s * K, 29 * s * K, 19 * s * K], fill=0)
        from PIL import ImageFilter
        p.im.paste(Image.new("RGBA", p.im.size, ICON_INK + (255,)), (0, 0), m.filter(ImageFilter.MaxFilter(7)))
        p.im.paste(Image.new("RGBA", p.im.size, (246, 236, 196, 255)), (0, 0), m)

    if "clear" in c or "sun" in c:
        if night_mode:
            moon()
        else:
            sun(15, 15, 7)
    elif "thunder" in c:
        cloud(15, 11, 1.0, col=(150, 156, 172) if not night_mode else (120, 124, 140), sh=(110, 116, 132))
        p.shape([(16 * s, 16 * s), (11.4 * s, 23.4 * s), (14.8 * s, 23.4 * s), (12.4 * s, 29 * s), (19.6 * s, 20.6 * s),
                 (16 * s, 20.6 * s), (18.6 * s, 16 * s)], BOLT, w=0.8, it=0)
    elif "rain" in c or "drizzle" in c:
        cloud(15, 11)
        for dx in (-5.5, 0.5, 6.5):
            x, y = 15 + dx, 22
            p.shape([(x * s, y * s), ((x + 1.8) * s, (y + 3.6) * s), ((x + 0.2) * s, (y + 5.4) * s),
                     ((x - 1.6) * s, (y + 3.8) * s)], DROP, w=0.6, it=2)
    elif "snow" in c:
        cloud(15, 11)
        for dx, dy in ((-6, 23), (1, 25.5), (7.5, 22.5)):
            x, y = 15 + dx, dy
            for a in range(3):
                ang = a * math.pi / 3
                p.line([((x - math.cos(ang) * 2.4) * s, (y - math.sin(ang) * 2.4) * s),
                        ((x + math.cos(ang) * 2.4) * s, (y + math.sin(ang) * 2.4) * s)], FLAKE, 1.0 * s, it=0)
    elif "cloud" in c and not night_mode:
        sun(20, 10, 5.4)                                # a sun peeking out from behind
        cloud(15, 16, 0.92)
    else:                                               # clouds at night, mist, fog, haze, fallback
        cloud(15, 14)
    icon = p.out()
    _forecast_icon_cache[key] = icon
    return icon


FORECAST_DISPLAY_SECONDS = 10
_small_icon_cache = {}


def _small_icon(icon, condition, night_mode, size):
    """The inline-size icon, resized once instead of every frame."""
    key = (condition, night_mode, size, id(icon))
    small = _small_icon_cache.get(key)
    if small is None:
        small = icon.resize((size, size), Image.LANCZOS)
        _small_icon_cache[key] = small
    return small


PLATE = (7, 215, WIDTH - 7, 269)
PLATE_LOOK = {True: ((74, 80, 98), (14, 16, 24)), False: ((132, 146, 168), (238, 243, 249))}         # night or day: its edge, and what it's filled with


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
    if getattr(themes.look_theme(), "FORECAST_PLATE", False):      # a busy, bright scene: a board of its own to go on
        x0, y0, x1, y1 = PLATE
        edge, fill = PLATE_LOOK[bool(night_mode)]
        d.rounded_rectangle([x0, y0, x1 - 1, y1 - 1], radius=6, fill=fill, outline=edge)
        d.line([x0 + 8, y0 + 1, x1 - 9, y0 + 1], fill=edge)
    col_dim = CREAM_DIM if night_mode else INK_DIM
    col_main = CREAM if night_mode else INK_BLACK
    label_font = fonts["status"]
    temp_font = fonts["forecast_temp"]

    n = len(forecast)
    col_w = WIDTH / n
    y_row1 = 222     # day label + icon, side by side on one line
    y_temp = 244     # raised well clear of the logo below
    icon_size = ICON_SIZE

    for i, day in enumerate(forecast):
        cx = col_w * (i + 0.5)

        # Day label + icon share one line now, side by side, rather than
        # stacked as separate rows - this is the actual space-saving move.
        lb = d.textbbox((0, 0), day['label'], font=label_font)
        label_w = lb[2] - lb[0]
        icon = _get_forecast_icon(day['condition'], night_mode)
        icon_small = _small_icon(icon, day['condition'], night_mode, icon_size)
        gap = 3
        row1_w = label_w + gap + icon_size
        row1_x = cx - row1_w / 2
        if CRISP:
            draw_crisp_text(canvas, (row1_x, y_row1), day['label'], label_font, col_dim)
        else:
            d.text((row1_x, y_row1), day['label'], font=label_font, fill=col_dim)
        canvas.paste(icon_small, (int(row1_x + label_w + gap), y_row1 - 8), icon_small)

        # Degree mark dropped entirely per feedback - plain "high/low" reads
        # fine on its own and was the simplest way to remove it, rather
        # than keep the manually-drawn ring from the previous pass.
        temp_text = f"{day['high']}/{day['low']}"
        tb = d.textbbox((0, 0), temp_text, font=temp_font)
        tx = cx - (tb[2] - tb[0]) / 2
        tx = max(4, min(tx, WIDTH - (tb[2] - tb[0]) - 4))
        if CRISP:
            draw_crisp_text(canvas, (tx, y_temp), temp_text, temp_font, col_main)
        else:
            d.text((tx, y_temp), temp_text, font=temp_font, fill=col_main)
