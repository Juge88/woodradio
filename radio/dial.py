"""The plain face (no holiday on), made to look like the real thing: an ivory
dial card with raised black numbers, printed ink, a red needle standing off the
card and a small glass ON AIR lamp. After dark the same card is lit by two
little bulbs under its bottom edge, and the numbers glow from inside.

The parts were photographed from a 3D model of the face (see dialparts/) and
are put together here. Everything keeps its old place, size and lettering.

Whatever stands still is put together once and kept: a new minute only sets the
minute down again, and a new temperature only redraws the scale's own rows.

Light adds up. At night a number's glow has to land on the card and on its
neighbour's glow the way real light does, so night pictures are added together
as squares of their brightness (close to real light) and turned back at the end.
"""

import datetime
import math
import os

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

import themes
from radio.display import HEIGHT, PANEL_RED_GAIN, WIDTH
from radio.gfx import FONT, LOGO_HOME_CY, LOGO_HOME_WIDTH, ease_out_back
from radio.look import CRISP

PARTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dialparts")
FINE = 4                       # lettering and tick marks are drawn this much bigger, then averaged down

# Where things sit (the same spots as before)
GAUGE_X, GAUGE_Y = WIDTH / 2.0, HEIGHT / 2.0 + 100      # the top of the scale's curve
GAUGE_R = 900.0                # the curve's radius
PX_PER_DEGREE = 20.0
STRIP = (212, 304)             # the only rows the scale and needle touch
LABEL_UP = 29                  # the numbers' middles, above the curve
CLOCK_PT, DATE_PT, LABEL_PT = 130, 26, 19
DATE_GAP = 22                  # between "THU" and "DEC 24"
FILAMENT = (2.0, 2.7, 3.6)     # how fast red, green and blue drop away as a lit digit dims
ROLL_SECONDS = 0.42            # how long a minute takes to roll over
DIGIT_ROLL = 0.62              # how far a minute digit travels as it rolls (of the type size)

# A tick: how far below and above the curve it runs, and its width
TICK_5, TICK_1, TICK_HALF = (0, 13, 2.2), (0, 7.5, 1.45), (0, 4, 1.0)
TICK_HALF_INK = 150            # the half-degree marks are printed lighter
RAIL_INK = 215                 # and so is the thin line they stand on
FADE_FROM, FADE_TO, FADE_FLOOR = 140, 240, 0.10         # the scale fades into the edges of the dial

INK = (58, 47, 36)             # printed ink, on card this colour:
CARD = (240, 230, 205)
LIT = (255, 222, 178)          # lettering lit from behind
LIT_LEVEL = 1.25
LIT_TICK, LIT_LABEL, LIT_DATE = 0.62, 0.85, 0.80        # how brightly each is lit
# How much of the light round everything lit at night is kept (1 is all of what
# the parts were made with). The lettering itself stays just as bright.
NIGHT_GLOW = 0.72
GLOW = tuple((far, strong * NIGHT_GLOW) for far, strong in ((1.5, 0.16), (4.0, 0.09), (11.0, 0.045)))   # the light round it
GLOW_TINT = (1.0, 0.74, 0.42)
COLOUR_GLOW = (1.0, 0.92, 0.80)                         # (a coloured lamp's glow keeps its colour)
STRIP_GLOW = 2.4               # the two nearer glows as one, for the scale (it's redrawn the most)
HALO_STRETCH = [min(255, int(v / 0.35 + 0.5)) for v in range(256)]
STRIP_LIGHT = (72, 47, 23)     # how bright the card is behind the scale at night, on the whole
SHOULDER = 0.45                # above this, bright light rolls off instead of clipping

DAYLIGHT_GONE, LAMPS_FROM = 0.80, 0.30                  # dusk: when the daylight's gone, when the lamps start
# The name: red enamel by day, lit from behind at night. It's always drawn from
# the radio's own logo file, so it's in none of the pictures.
NAME_PAD = 16                  # room round it for its shadow and glow
NAME_ENAMEL, NAME_SHADE = (168, 43, 34), (45, 2, 2)
NAME_SHADOW = (1.05, 1.35, 0.66, 0.60)                  # how far right and down, how soft, how dark
NAME_EDGE = (0.36, 0.39, 0.15)                          # the enamel's rounded edge: width, its light side, its dark side
NAME_FULL = 1.12               # (the file's black isn't quite solid)
NAME_LAMP = (251, 244, 222)    # at night: the lettering itself,
NAME_GLOW = ((1.2, 0.274), (3.5, 0.113), (9.0, 0.094))  # and the light round it: (how far, how strong)
NAME_GLOW_LIGHT, NAME_GLOW_TINT = 3.35 * NIGHT_GLOW, (1.0, 0.953, 0.786)

CARD_RED = 248                 # how red the card is at its brightest (see _for_the_glass)
# How warm the light on the card is by day: how much of its red, green and blue
# gets through. The rest of the radio is warmed by the screen's red being turned
# up (display.PANEL_RED_GAIN), but a card this light has no red left to turn up,
# so by day the warmth has to come from holding back some green and blue instead.
DAY_LIGHT = (1.0, 0.82, 0.67)

DIGITS = "0123456789:"
DAY_CELL, DAY_HOME = (120, 150), (20, 10)               # a digit's tile, and where its drawing origin sits in it
NIGHT_CELL, NIGHT_HOME = (210, 200), (70, 34)
DIGIT_EDGE = (100, 205)        # a lit digit's green: only glow below the first, only the digit itself above the second
CORNER = (364, 0)              # the ON AIR corner's own pictures go here
NEEDLE_AT = (150, 204)
PLATE_WIDTHS = tuple(range(140, 461, 40))               # the notes' plates (radio/dialpops.py)

_parts = {}
_fonts = {}
_stills = {}
_kept = {}
_pen_places = {}


def ready():
    """Is the plain face showing, with everything it needs in place?"""
    return CRISP and themes.look_theme() is None and have_parts()


def have_parts():
    """Are the dial's parts there to use? (The song screen is lit with them whatever theme's on.)"""
    if "ok" not in _parts:
        try:
            _load()
            _parts["ok"] = True
        except Exception as e:
            _parts["ok"] = False
            print(f"The new plain face can't be shown ({e}) - using the drawn one.")
    return _parts["ok"]


# ----------------------------------------------------------------------
# Getting the parts ready
# ----------------------------------------------------------------------

def _linear(v):
    v = np.asarray(v, np.float64)
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def _shown(v):
    """Real light -> how bright it's drawn (bright light rolls off gently)."""
    v = np.asarray(v, np.float64)
    s = SHOULDER
    v = np.where(v < s, v, s + (1 - s) * (1 - np.exp(-(v - s) / (1 - s))))
    return np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(np.maximum(v, 0), 1 / 2.4) - 0.055)


def open_part(name, mode):
    with Image.open(os.path.join(PARTS, name)) as im:
        im = im.convert(mode)
    return _for_the_glass(im) if "day" in name else im


def _red_share():
    return min(1.0, 255.0 / (CARD_RED * PANEL_RED_GAIN))


def _for_the_glass(im):
    """By day the card is so light that the screen's red is already turned up all
    the way (display.PANEL_RED_GAIN), so a soft shadow on it would lose its
    green and blue but none of its red - and come out pink. Bringing the red
    down to just where the screen tops out leaves the card's red exactly as it
    was, and lets its shadows and grey ink darken evenly. The day's warm light
    (DAY_LIGHT) falls on everything here too."""
    red, green, blue = _day_levels()
    return im.point(red + green + blue + (list(range(256)) if len(im.getbands()) == 4 else []))


def _day_levels():
    """What each level of red, green and blue is sent as, by day."""
    if "day levels" not in _parts:
        out = []
        for share, most in zip(DAY_LIGHT, (_red_share(), 1.0, 1.0)):
            v = _linear(np.arange(256) / 255.0) * share
            v = np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)
            out.append([int(round(255 * x * most)) for x in v])
        _parts["day levels"] = out
    return _parts["day levels"]


def _load():
    p = _parts
    for mode in ("day", "night"):
        p[mode] = open_part(f"{mode}.png", "RGB")
        if p[mode].size != (WIDTH, HEIGHT):
            raise ValueError(f"{mode}.png is the wrong size")
        p[mode, "needle"] = open_part(f"needle_{mode}.png", "RGBA")
        p[mode, "volume needle"] = open_part(f"volneedle_{mode}.png", "RGBA")
        for w in PLATE_WIDTHS:
            if not os.path.exists(os.path.join(PARTS, f"plate_{mode}_{w}.png")):
                raise ValueError(f"plate_{mode}_{w}.png is missing")
        for lit in (True, False):
            p[mode, lit] = open_part(f"corner_{mode}_{'on' if lit else 'off'}.png", "RGB")
    p["inked"] = coloured_ink(INK)
    sheet = open_part("digits_day.png", "RGBA")
    cw, ch = DAY_CELL
    p["day", "digits"] = {c: sheet.crop(((i % 4) * cw, (i // 4) * ch, (i % 4) * cw + cw, (i // 4) * ch + ch))
                          for i, c in enumerate(DIGITS)}
    sheet = np.asarray(open_part("digits_night.png", "RGB"), dtype=np.uint32)
    cw, ch = NIGHT_CELL
    p["night", "digits"] = {c: _trim(_less_glow(sheet[(i // 4) * ch:(i // 4) * ch + ch, (i % 4) * cw:(i % 4) * cw + cw]))
                            for i, c in enumerate(DIGITS)}
    p["root"] = np.sqrt(np.arange(65026)).round().astype(np.uint8)       # square -> brightness again
    p["lit"], p["halo"] = _lamp(LIT)
    p["fade"], p["rail"] = _fade_mask(), _rail_mask()
    # the same, as plain see-through colour over the strip's usual brightness (see draw_gauge)
    for name, level in (("tick", LIT_TICK), ("label", LIT_LABEL), ("near", GLOW[0][1] + GLOW[1][1]), ("wide", GLOW[2][1])):
        p[name, "level"] = [int(v * level + 0.5) for v in range(256)]
    p["tick", "laid"], p["label", "laid"] = _laid(p["lit"], LIT_TICK), _laid(p["lit"], LIT_LABEL)
    p["halo", "laid"] = _laid(p["halo"], 0.35)         # (the glow never gets near full strength)
    _set_name()


def _set_name():
    """Set the name on the card, and keep its lettering by to go over the
    needle, which rises from behind it."""
    from radio import face                              # (it knows the logo; it also uses this module)
    p = _parts
    big = face.get_logo_mask()
    w, h = LOGO_HOME_WIDTH, int(LOGO_HOME_WIDTH * (big.height / big.width))
    size = (w + 2 * NAME_PAD, h + 2 * NAME_PAD)
    at = (int(WIDTH / 2 - w / 2) - NAME_PAD, int(face.logo_top_for_centre(w, LOGO_HOME_CY)) - NAME_PAD)
    letters = Image.new("L", size, 0)
    letters.paste(big.resize((w, h), Image.LANCZOS), (NAME_PAD, NAME_PAD))
    letters = letters.point([min(255, int(round(v * NAME_FULL))) for v in range(256)])
    fine = Image.new("L", (size[0] * FINE, size[1] * FINE), 0)
    fine.paste(big.resize((w * FINE, h * FINE), Image.LANCZOS), (NAME_PAD * FINE, NAME_PAD * FINE))

    def moved(m, dx, dy):
        return ImageChops.offset(m, int(round(dx * FINE)), int(round(dy * FINE)))

    def share(m):
        return np.asarray(m.reduce(FINE), dtype=np.float64)[..., None] / 255.0
    # day: a soft shadow on the card, then the enamel with its light and dark edges
    right, down, soft, dark = NAME_SHADOW
    shadow = moved(fine.filter(ImageFilter.GaussianBlur(soft * FINE)), right, down).reduce(FINE)
    p["day"].paste(for_the_glass_colour(NAME_SHADE), at, shadow.point([int(v * dark + 0.5) for v in range(256)]))
    edge, light_side, dark_side = NAME_EDGE
    lit = share(ImageChops.subtract(fine, moved(fine, edge, edge * 1.5)))
    unlit = share(ImageChops.subtract(fine, moved(fine, -edge, -edge * 1.5)))
    red = np.array(NAME_ENAMEL, dtype=np.float64)
    enamel = np.clip(red * (1 - dark_side * unlit) + (255 - red) * light_side * lit, 0, 255)
    enamel = _for_the_glass(Image.fromarray(np.round(enamel).astype(np.uint8)))
    p["day"].paste(enamel, at, letters)
    # night: its glow on the card, then the lettering, lit from behind
    glow = sum(np.asarray(letters.filter(ImageFilter.GaussianBlur(r)), dtype=np.float64) * k for r, k in NAME_GLOW) / 255.0
    colour = _linear(np.array(LIT) / 255.0) * NAME_GLOW_LIGHT * np.array(NAME_GLOW_TINT)
    light = np.round((255 * _shown(glow[..., None] * colour)) ** 2).astype(np.uint32)
    x0, y0 = at
    box = (x0, y0, min(WIDTH, x0 + size[0]), min(HEIGHT, y0 + size[1]))
    add_light(p["night"], at, light[:box[3] - y0, :box[2] - x0])
    p["night"].paste(NAME_LAMP, at, letters)
    # going over the needle, by day just the enamel; at night its near glow too, so the needle fades into it
    near = letters.filter(ImageFilter.GaussianBlur(2.4)).point([min(255, int(v * 1.9)) for v in range(256)])
    over = ImageChops.lighter(letters, near).crop((0, 0, box[2] - x0, box[3] - y0))
    p["day", "name"], p["night", "name"] = (enamel, letters), (p["night"].crop(box), over)
    p["name at"] = at


def part(*name):
    """One of the parts put away by _load()."""
    return _parts[name if len(name) > 1 else name[0]]


def coloured_ink(colour):
    """The whole card printed over in one colour of ink: the card's own light
    and tooth, only darker. Lay it on through a mask to print a shape."""
    key = ("ink", tuple(colour))
    if key not in _parts:
        tint = _linear(np.array(colour) / 255.0) / _linear(np.array(CARD) / 255.0)
        lut = []
        for k in range(3):
            v = _linear(np.arange(256) / 255.0) * tint[k]
            lut += [int(round(255 * x)) for x in np.where(v <= 0.0031308, 12.92 * v, 1.055 * np.power(v, 1 / 2.4) - 0.055)]
        _parts[key] = _parts["day"].point(lut)
    return _parts[key]


def _lamp(colour):
    """How much light (as squares) a mark lit this colour gives off, and the
    glow round it, by how much of the pixel it covers."""
    key = ("lamp", tuple(colour))
    if key not in _parts:
        ramp = np.arange(256) / 255.0
        lit = _linear(np.array(colour) / 255.0) * LIT_LEVEL
        halo = lit * (GLOW_TINT if tuple(colour) == LIT else COLOUR_GLOW)
        _parts[key] = tuple([np.round((255 * _shown(ramp * c[k])) ** 2).astype(np.uint32) for k in range(3)] for c in (lit, halo))
    return _parts[key]


def for_the_glass_colour(colour):
    """A colour for the day's face, as it has to be sent (see _for_the_glass)."""
    return tuple(level[v] for level, v in zip(_day_levels(), colour))


def _less_glow(tile):
    """A lit digit's light (squares), with the glow round it brought down to
    NIGHT_GLOW and the digit itself left alone."""
    a, b = DIGIT_EDGE
    t = np.clip((tile[..., 1:2].astype(np.float64) - a) / (b - a), 0, 1)
    keep = NIGHT_GLOW + (1 - NIGHT_GLOW) * t * t * (3 - 2 * t)
    return np.round(tile.astype(np.float64) ** 2 * keep).astype(np.uint32)


def _trim(light):
    """Just the part of a digit's tile its glow reaches: (light, left, top)
    from its drawing origin."""
    on = light.max(axis=2) > 1
    rows, cols = np.flatnonzero(on.any(axis=1)), np.flatnonzero(on.any(axis=0))
    y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    return np.ascontiguousarray(light[y0:y1, x0:x1]), int(x0) - NIGHT_HOME[0], int(y0) - NIGHT_HOME[1]


def _laid(squares, level=1.0):
    """Light that adds up, as one colour laid on: (the colour, how solid it is
    for each mask level) to end up as bright over the card behind the scale.
    level: how brightly it's lit."""
    under = np.array(STRIP_LIGHT, dtype=np.float64)
    steps = np.round(np.arange(256) * level).astype(int)
    bright = np.sqrt(np.minimum(np.stack(squares, axis=1)[steps] + under ** 2, 65025.0))
    full = bright[255]
    solid = ((bright - under) / np.maximum(full - under, 1.0)).mean(axis=1)
    return tuple(int(round(v)) for v in full), [int(round(255 * min(1.0, max(0.0, v)))) for v in solid]


def font(size):
    f = _fonts.get(size)
    if f is None:
        f = _fonts[size] = ImageFont.truetype(FONT, size)
    return f


def _on_curve(angle, up):
    r = GAUGE_R + up
    return GAUGE_X + r * math.sin(angle), GAUGE_Y + GAUGE_R - r * math.cos(angle)


def _fade_mask():
    x = np.abs(np.arange(WIDTH) - GAUGE_X)
    t = np.clip((x - FADE_FROM) / (FADE_TO - FADE_FROM), 0, 1)
    t = t * t * (3 - 2 * t)
    row = np.round(255 * (1 - (1 - FADE_FLOOR) * t)).astype(np.uint8)
    return Image.fromarray(np.repeat(row[None, :], STRIP[1] - STRIP[0], axis=0))


def _rail_mask():
    """The thin line the tick marks stand on."""
    im = Image.new("L", (WIDTH * FINE, (STRIP[1] - STRIP[0]) * FINE), 0)
    pts = [_on_curve(-0.30 + 0.60 * i / 200.0, -0.5) for i in range(201)]
    ImageDraw.Draw(im).line([(x * FINE, (y - STRIP[0]) * FINE) for x, y in pts], fill=RAIL_INK,
                            width=int(round(1.1 * FINE)), joint="curve")
    return im.reduce(FINE)


# ----------------------------------------------------------------------
# The scale
# ----------------------------------------------------------------------

def _scale_masks(value):
    """The tick marks and the numbers for a reading: (marks, numbers), the
    strip's own rows only, smooth-edged at any position."""
    size = (WIDTH * FINE, (STRIP[1] - STRIP[0]) * FINE)
    marks, numbers = Image.new("L", size, 0), Image.new("L", size, 0)
    dm, dn = ImageDraw.Draw(marks), ImageDraw.Draw(numbers)
    type_ = font(LABEL_PT * FINE)
    per = PX_PER_DEGREE / GAUGE_R
    near = int(round(value))
    for i in range(-28, 29):
        deg = near + i / 2.0
        angle = (deg - value) * per
        if abs(angle) > 0.30:
            continue
        whole = i % 2 == 0
        down, up, width = TICK_HALF if not whole else TICK_5 if int(deg) % 5 == 0 else TICK_1
        c, s = math.cos(angle) * width / 2, math.sin(angle) * width / 2
        (x0, y0), (x1, y1) = _on_curve(angle, down), _on_curve(angle, up)
        dm.polygon([(x * FINE, (y - STRIP[0]) * FINE) for x, y in
                    ((x0 - c, y0 - s), (x0 + c, y0 + s), (x1 + c, y1 + s), (x1 - c, y1 - s))],
                   fill=255 if whole else TICK_HALF_INK)
    for deg in range(near - 16, near + 17):
        angle = (deg - value) * per
        if deg % 5 == 0 and abs(angle) <= 0.32:
            x, y = _on_curve(angle, LABEL_UP)
            dn.text((x * FINE, (y - STRIP[0]) * FINE), str(deg), font=type_, fill=255, anchor="mm", stroke_width=2)
    fade = _parts["fade"]
    marks = ImageChops.multiply(ImageChops.lighter(marks.reduce(FINE), _parts["rail"]), fade)
    return marks, ImageChops.multiply(numbers.reduce(FINE), fade)


def light_of(mask, colour=LIT):
    """What a lit mask adds to the card, as squares of brightness (h x w x 3)."""
    m = np.asarray(mask)
    lit, halo = _lamp(colour)
    # the wide glow is soft enough to work out small and stretch back
    w, h = mask.size
    wide = mask.resize((w // 4, h // 4), Image.BOX).filter(ImageFilter.GaussianBlur(GLOW[2][0] / 4.0)).resize((w, h), Image.BILINEAR)
    glow = sum(np.asarray(g, dtype=np.float32) * k for g, k in (
        (mask.filter(ImageFilter.GaussianBlur(GLOW[0][0])), GLOW[0][1]),
        (mask.filter(ImageFilter.GaussianBlur(GLOW[1][0])), GLOW[1][1]), (wide, GLOW[2][1])))
    glow = np.minimum(glow + 0.5, 255).astype(np.uint8)
    return np.stack([lit[k][m] + halo[k][glow] for k in range(3)], axis=2)


def add_light(frame, box, light):
    """Add light (squares) to one area of a picture."""
    x0, y0 = box
    h, w = light.shape[:2]
    area = np.array(frame.crop((x0, y0, x0 + w, y0 + h)), dtype=np.uint32)
    area *= area
    area += light
    np.minimum(area, 65025, out=area)
    frame.paste(Image.fromarray(_parts["root"][area]), (x0, y0))


def draw_gauge(frame, value, night_mode):
    """The scale at this reading, and the needle over it, onto a finished face."""
    marks, numbers = _scale_masks(value)
    at = (0, STRIP[0])
    if night_mode:
        # the same light as light_of() gives, worked out for the strip's usual
        # brightness so it can simply be laid on: this runs for every step of a sweep
        lit = ImageChops.lighter(marks.point(_parts["tick", "level"]), numbers.point(_parts["label", "level"]))
        w, h = lit.size
        wide = lit.reduce(4).filter(ImageFilter.GaussianBlur(GLOW[2][0] / 4.0)).resize((w, h), Image.BILINEAR)
        near = lit.filter(ImageFilter.GaussianBlur(STRIP_GLOW))
        glow = ImageChops.add(near.point(_parts["near", "level"]), wide.point(_parts["wide", "level"]))
        for mask, name in ((glow.point(HALO_STRETCH), "halo"), (marks, "tick"), (numbers, "label")):
            colour, solid = _parts[name, "laid"]
            frame.paste(colour, at + (w, STRIP[0] + h), mask.point(solid))
    else:
        ink = ImageChops.lighter(marks, numbers)
        frame.paste(_parts["inked"].crop((0, STRIP[0], WIDTH, STRIP[1])), at, ink)
    mode = "night" if night_mode else "day"
    needle = _parts[mode, "needle"]
    frame.paste(needle, NEEDLE_AT, needle)
    name, letters = _parts[mode, "name"]                # it rises from behind the name
    frame.paste(name, _parts["name at"], letters)
    return frame


# ----------------------------------------------------------------------
# The rest of the face
# ----------------------------------------------------------------------

def _date_parts():
    now = datetime.datetime.now()
    return now.strftime("%a").upper(), now.strftime("%b %d").upper()


def _date_mask(part1, part2):
    type_ = font(DATE_PT * FINE)
    y0, y1 = HEIGHT // 2 + 14, HEIGHT // 2 + 66
    im = Image.new("L", (WIDTH * FINE, (y1 - y0) * FINE), 0)
    d = ImageDraw.Draw(im)
    b1, b2 = d.textbbox((0, 0), part1, font=type_), d.textbbox((0, 0), part2, font=type_)
    w1, w2, gap = b1[2] - b1[0], b2[2] - b2[0], DATE_GAP * FINE
    x, y = (WIDTH * FINE - w1 - gap - w2) / 2.0, (HEIGHT / 2.0 + 26 - y0) * FINE
    d.text((x, y), part1, font=type_, fill=255, stroke_width=2)
    d.text((x + w1 + gap, y), part2, font=type_, fill=255, stroke_width=2)
    r, cx, cy = 2.2 * FINE, x + w1 + gap / 2.0, y + (b1[3] - b1[1]) / 2.0 + b1[1]
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    return im.reduce(FINE), y0


def _still(night_mode, connected, date):
    """The card with the date and the ON AIR corner on it."""
    key = (night_mode, connected, date)
    img = _stills.get(key)
    if img is None:
        if len(_stills) > 6:
            _stills.clear()
        mode = "night" if night_mode else "day"
        img = _parts[mode].copy()
        img.paste(_parts[mode, bool(connected)], CORNER)
        mask, y0 = _date_mask(*date)
        if night_mode:
            add_light(img, (0, y0), light_of(mask.point(lambda v: int(v * LIT_DATE + 0.5))))
        else:
            img.paste(_parts["inked"].crop((0, y0, WIDTH, y0 + mask.height)), (0, y0), mask)
        _stills[key] = img
    return img


def _pens(hour, minute):
    """Where each digit's drawing origin goes: (hour and colon, minute, top),
    the first two each [(digit, x)]."""
    hit = _pen_places.get((hour, minute))
    if hit is None:
        if len(_pen_places) > 40:
            _pen_places.clear()
        hit = _pen_places[hour, minute] = _work_out_pens(hour, minute)
    return hit


def _work_out_pens(hour, minute):
    f = font(CLOCK_PT * 2)
    d = ImageDraw.Draw(Image.new("L", (1, 1)))

    def width(s):
        b = d.textbbox((0, 0), s, font=f)
        return b[2] - b[0]
    x = WIDTH - (width(hour) + width(":") + width(minute)) / 2.0
    out = []
    for text in (hour, ":", minute):
        out.append([(c, int(round((x + f.getlength(text[:i + 1]) - f.getlength(c)) / 2.0))) for i, c in enumerate(text)])
        x += width(text)
    sample = d.textbbox((0, 0), f"{hour}:{minute}", font=f)
    top = int(round(((HEIGHT * 2 - (sample[3] - sample[1])) / 2.0 - 120) / 2.0))
    return out[0] + out[1], out[2], top


def _set_digits(frame, digits, night_mode):
    """Set digits down on the card. Each is (digit, x, y, level) - where its
    drawing origin goes, and how solid (or how brightly lit) it is, for a
    minute that's rolling over."""
    digits = [d for d in digits if d[3] > 0.0]
    if not night_mode:
        for c, x, y, level in digits:
            spr = _parts["day", "digits"][c]
            if level < 1.0:
                spr = spr.copy()
                spr.putalpha(spr.getchannel("A").point([int(v * level) for v in range(256)]))
            frame.paste(spr, (x - DAY_HOME[0], y - DAY_HOME[1]), spr)
        return
    placed = []
    for c, x, y, level in digits:
        light, dx, dy = _parts["night", "digits"][c]
        # only the part of it that's on the screen
        x0, y0, h, w = x + dx, y + dy, light.shape[0], light.shape[1]
        a, b, t, u = max(0, x0), min(WIDTH, x0 + w), max(0, y0), min(HEIGHT, y0 + h)
        if b > a and u > t:
            placed.append((a, t, b, u, light[t - y0:u - y0, a - x0:b - x0], level))
    if not placed:
        return
    left, up = min(p[0] for p in placed), min(p[1] for p in placed)
    total = np.zeros((max(p[3] for p in placed) - up, max(p[2] for p in placed) - left, 3), dtype=np.uint32)
    for a, t, b, u, light, level in placed:
        if level < 1.0:
            # going out (or coming on) like a filament: the dimmer, the more amber
            light = light * np.array([int(256 * level ** k) for k in FILAMENT], dtype=np.uint32)
            light >>= 8
        total[t - up:u - up, a - left:b - left] += light
    add_light(frame, (left, up), total)


def _face(night_mode, hour, minute, connected, value, gauge, roll, old_minute):
    date = _date_parts()
    if roll is not None and old_minute is not None:
        img = _still(night_mode, connected, date).copy()
        _roll_over(img, night_mode, hour, old_minute, minute, min(1.0, max(0.0, roll)))
    else:
        # everything but the scale, kept until the minute (or the rest of it) changes
        key = (night_mode, connected, date, hour, minute)
        held = _kept.get(night_mode)
        if held is None or held[0] != key:
            img = _still(night_mode, connected, date).copy()
            fixed, moving, top = _pens(hour, minute)
            _set_digits(img, [(c, x, top, 1.0) for c, x in fixed + moving], night_mode)
            held = _kept[night_mode] = (key, img)
        img = held[1].copy()
    if gauge:
        draw_gauge(img, value, night_mode)
    return img


def _roll_over(img, night_mode, hour, old_minute, minute, roll):
    """The minute part way through rolling over: the old one goes up and out as
    the new one comes up behind it, with a small settle. A new minute can be
    wider or narrower than the last, so the hour glides over to its new place
    meanwhile rather than jumping there."""
    _, was, _ = _pens(hour, old_minute)
    fixed, now, top = _pens(hour, minute)
    over = was[0][1] - now[0][1]                      # how far the whole line still has to go
    left = int(round(over * (1.0 - _ease(0.0, 1.0, roll))))
    eased = ease_out_back(roll, overshoot=1.3)
    travel = CLOCK_PT * DIGIT_ROLL
    up, below = int(round(top - eased * travel)), int(round(top + (1.0 - eased) * travel))
    _set_digits(img, [(c, x + left, top, 1.0) for c, x in fixed]
                + [(c, x + left - over, up, max(0.0, 1.0 - roll * 1.8)) for c, x in was]
                + [(c, x + left, below, min(1.0, roll * 1.6)) for c, x in now], night_mode)


def _ease(a, b, x):
    x = min(1.0, max(0.0, (x - a) / (b - a)))
    return x * x * (3 - 2 * x)


def _dusk(day, night, progress):
    """Part way from day to night: the daylight goes first, then the dial's
    lamps warm up (and at dawn the other way round)."""
    daylight = 1.0 - _ease(0.0, DAYLIGHT_GONE, progress)
    lamps = _ease(LAMPS_FROM, 1.0, progress)
    d, n = np.asarray(day, dtype=np.uint32), np.asarray(night, dtype=np.uint32)
    warm = np.array([int(256 * lamps ** k) for k in FILAMENT], dtype=np.uint32)
    light = (d * d * int(256 * daylight * daylight) + n * n * warm) >> 8
    return Image.fromarray(_parts["root"][np.minimum(light, 65025)])


def render(night_progress, value, hour, minute, connected=True, lamp_level=1.0, gauge=True,
           roll=None, old_minute=None):
    """The whole face. night_progress: 0 day, 1 night, in between the room's
    light goes down as the dial's own comes up."""
    def face(night_mode):
        return _face(night_mode, hour, minute, connected, value, gauge, roll, old_minute)
    if night_progress <= 0.0:
        img = face(False)
    elif night_progress >= 1.0:
        img = face(True)
    else:
        img = _dusk(face(False), face(True), float(night_progress))
    if abs(lamp_level - 1.0) > 0.001:
        img = ImageEnhance.Brightness(img).enhance(lamp_level)
    return img
