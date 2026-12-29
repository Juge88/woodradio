"""The plain face's pop-ups, made of the same stuff as the face itself (see
radio/dial.py): the volume dial, the five-day forecast and the little notes.

By day they're printed on the card, or stand in front of it; after dark they're
lit from behind like everything else on the dial. The holiday faces and the
song screen have the same volume dial (volume_over), and their own of the rest.
"""

import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from radio import dial, needles
from radio.dial import FINE, LIT, PLATE_WIDTHS
from radio.display import even_red, HEIGHT, SAFE_RIGHT, WIDTH
from radio.gfx import ease_out_back

# ----------------------------------------------------------------------
# Printing and lighting any shape, in any colour
# ----------------------------------------------------------------------

INK_LIGHT = 0.62               # small print that shouldn't shout (the day's low, the rules)


def _printed(frame, box, mask, colour=None):
    """Print a shape on the card (day). No colour means the dial's black ink."""
    x, y = box
    size = (x, y, x + mask.width, y + mask.height)
    if colour is None:
        frame.paste(dial.part("inked").crop(size), box, mask)
    else:
        frame.paste(dial.coloured_ink(colour).crop(size), box, mask)


def _glowing(mask, colour=LIT, level=1.0):
    """The light a shape gives off when it's lit from behind (night), glow and all."""
    return dial.light_of(mask.point([int(v * level + 0.5) for v in range(256)]), colour)


# ----------------------------------------------------------------------
# The volume dial: a printed wheel turning past its own small needle
# ----------------------------------------------------------------------
VOL_X, VOL_Y = 46, HEIGHT // 2                  # the wheel's rim, level with its middle
VOL_R = 160.0
VOL_PER = 0.01                                  # radians for each step of volume
VOL_BOX = (0, 60, 124, 260)
VOL_TICK_25, VOL_TICK_5 = (12, 2.2), (7, 1.45)  # how far out a mark runs, and its width
VOL_LABEL_OUT, VOL_LABEL_PT = 18, 19
VOL_FADE = (0.30, 0.49)                         # the wheel turns away into the card past here
VOL_IN, VOL_OUT = 0.16, 0.45                    # seconds to come and go
VOL_LEAVES_AT = 0.25                            # the main loop's brightness when it's time to go
VOL_NEEDLE_AT = (0, 105)
VOL_NEEDLE_TUCK = 64                            # how far the needle draws back off the edge

_vol = {"level": 0.0, "at": 0.0}


def _rim(angle, out=0.0):
    r = VOL_R + out
    return VOL_X - VOL_R + r * math.cos(angle), VOL_Y - r * math.sin(angle)


def _vol_mask(value):
    x0, y0, x1, y1 = VOL_BOX
    im = Image.new("L", ((x1 - x0) * FINE, (y1 - y0) * FINE), 0)
    d = ImageDraw.Draw(im)
    font = dial.font(VOL_LABEL_PT * FINE)

    def at(p):
        return (p[0] - x0) * FINE, (p[1] - y0) * FINE

    def ink(angle):
        t = min(1.0, max(0.0, (abs(angle) - VOL_FADE[0]) / (VOL_FADE[1] - VOL_FADE[0])))
        return int(255 * (1 - t * t * (3 - 2 * t)))
    # the line round the rim, only as far as the numbers go
    a0, a1 = max(-VOL_FADE[1], (0 - value) * VOL_PER), min(VOL_FADE[1], (100 - value) * VOL_PER)
    n = 48
    for i in range(n):
        a, b = a0 + (a1 - a0) * i / n, a0 + (a1 - a0) * (i + 1) / n
        d.line([at(_rim(a)), at(_rim(b))], fill=ink((a + b) / 2) * dial.RAIL_INK // 255, width=int(round(1.1 * FINE)))
    for v in range(0, 101, 5):
        angle = (v - value) * VOL_PER
        k = ink(angle)
        if k <= 0:
            continue
        out, width = VOL_TICK_25 if v % 25 == 0 else VOL_TICK_5
        c, s = math.cos(angle) * width / 2, math.sin(angle) * width / 2
        (ax, ay), (bx, by) = _rim(angle), _rim(angle, out)
        d.polygon([at(p) for p in ((ax - s, ay - c), (ax + s, ay + c), (bx + s, by + c), (bx - s, by - c))], fill=k)
        if v % 25 == 0:
            d.text(at(_rim(angle, VOL_LABEL_OUT)), str(v), font=font, fill=k, anchor="lm", stroke_width=2)
    return im.reduce(FINE)


def _vol_level(brightness, now):
    """How far up the dial is, 0 to 1. brightness is the main loop's countdown since the last turn (1 down to 0)."""
    dt = min(0.25, max(0.0, now - _vol["at"]))
    _vol["at"] = now
    if brightness > VOL_LEAVES_AT:
        _vol["level"] = min(1.0, _vol["level"] + dt / VOL_IN) if _vol["level"] > 0 else 0.35
    else:
        _vol["level"] = max(0.0, _vol["level"] - dt / VOL_OUT) if brightness > 0 else 0.0
    return _vol["level"]


def _tucked(level):
    """How far the needle's still drawn back off the edge."""
    return int(round((1 - level * level * (3 - 2 * level)) * VOL_NEEDLE_TUCK))


PLATE_FAR, PLATE_SOLID = 3.2, 0.66            # the soft plate behind the scale where there's a picture: how soft, how solid
OVER_PALE = ((34, 28, 24), (250, 246, 236))   # over artwork: (lettering, plate) where it's pale...
OVER_DARK = ((250, 240, 220), (12, 11, 12))   # ...and where it's dark
_own_needle = {}


def volume_over(frame, value, brightness, night_mode, now, holiday, palette):
    """The same dial over a holiday's face, in its colours (palette), or over a song's artwork (palette None).
    holiday: whose needle it gets (radio/needles.py), or None for the plain red one."""
    was = _vol["level"]
    level = _vol_level(brightness, now)
    if level <= 0.01:
        return frame
    frame = frame.convert("RGB") if frame.mode != "RGB" else frame.copy()
    x0, y0, x1, y1 = VOL_BOX
    look = holiday, palette is None, night_mode
    if was <= 0.01 or _vol.get("look") != look:          # (made up once each time it comes up, or it could flicker between the two)
        r, g, b = np.asarray(frame.crop((0, 90, 100, 230)).resize((8, 8), Image.BOX), np.float32).mean((0, 1))
        _vol.update(look=look, dark=0.30 * r + 0.59 * g + 0.11 * b < 112, red=r > g + 60)
    dark = _vol["dark"]                                  # (the Flyers' arena is dark in the daytime too)
    if palette is None:
        ink, plate = OVER_DARK if dark else OVER_PALE
    else:
        ink = palette["cream"] if dark else palette["ink"]
        plate = (palette["halo_night"] or OVER_DARK[1]) if dark else (palette["halo_day"] or OVER_PALE[1])
    mask = _vol_mask(value)
    wide = mask.filter(ImageFilter.MaxFilter(5))
    needle = needles.across(holiday, dark)
    if needle is None:
        key = "night" if dark and not _vol["red"] else "day"        # (lit up red, it'd be lost on a red cover)
        if key not in _own_needle:
            im = dial.open_part(f"volneedle_{key}.png", "RGBA")
            _own_needle[key] = im, VOL_X + 2 - VOL_NEEDLE_AT[0], VOL_Y - VOL_NEEDLE_AT[1]
        needle = _own_needle[key]
    im, tip, middle = needle
    at = VOL_X + 2 - tip - _tucked(level), VOL_Y - middle
    if palette is None:                                  # (a red needle on a red cover)
        m = Image.new("L", mask.size, 0)
        m.paste(im.getchannel("A").point([255 if v > 150 else 0 for v in range(256)]), (at[0] - x0, at[1] - y0))
        wide = ImageChops.lighter(wide, m)
    soft = wide.resize((wide.width // 2, wide.height // 2), Image.BOX).filter(ImageFilter.GaussianBlur(PLATE_FAR / 2)).resize(wide.size, Image.BILINEAR)
    frame.paste(even_red(frame.crop((x0, y0, x1, y1))), (x0, y0))
    plate = (min(plate[0], 195),) + tuple(plate[1:])
    frame.paste(plate, (x0, y0, x1, y1), soft.point([min(255, int(v * 1.9)) * PLATE_SOLID * level for v in range(256)]))
    frame.paste(tuple(ink), (x0, y0, x1, y1), mask.point([int(v * level) for v in range(256)]))
    frame.paste(im, at, im)
    return frame


def volume(frame, value, brightness, night_mode, now):
    """The volume dial, while the knob's being turned: the scale comes up and
    its needle slides in from the edge, and both go again."""
    level = _vol_level(brightness, now)
    if level <= 0.01:
        return frame
    frame = frame.copy()
    mask = _vol_mask(value)
    if level < 1.0:
        mask = mask.point([int(v * level) for v in range(256)])
    if night_mode:
        dial.add_light(frame, VOL_BOX[:2], _glowing(mask, level=0.85))
    else:
        _printed(frame, VOL_BOX[:2], mask)
    needle = dial.part("night" if night_mode else "day", "volume needle")
    frame.paste(needle, (VOL_NEEDLE_AT[0] - _tucked(level), VOL_NEEDLE_AT[1]), needle)
    return frame


# ----------------------------------------------------------------------
# The forecast: a weather card, in the scale's place
# ----------------------------------------------------------------------
FC_TOP, FC_BOTTOM = 214, 272
FC_LEFT, FC_RIGHT = 7, WIDTH - SAFE_RIGHT - 3            # clear of the edge the cabinet hides
FC_ICON = 31                   # the icons' size
FC_ICON_AT, FC_TEXT_AT = 3, 37            # from the left of a day's column
FC_LABEL_PT, FC_TEMP_PT = 25, 20
FC_LABEL_Y, FC_TEMP_Y = 231, 254          # the middles of the two lines
FC_LINE = 2.1                  # the icons' lines are as heavy as the lettering's

# printed (day) and lit (night) colours for the parts of an icon
SUN, DROP, BOLT, FLAKE, PLAIN = "sun", "drop", "bolt", "flake", None
FC_INKS = {SUN: (186, 92, 26), DROP: (52, 92, 132), BOLT: (196, 60, 30), FLAKE: (74, 110, 140)}
FC_LAMPS = {SUN: (255, 176, 62), DROP: (150, 200, 240), BOLT: (255, 196, 70), FLAKE: (206, 226, 244)}

_fc = {}
_icons = {}


class _Sketch:
    """One icon, drawn big: a mask for each colour in it."""

    def __init__(self, size, k=6):
        self.k = k * size / 32.0                    # icons are laid out on a 32-unit square
        self.px = size * k
        self.size = size
        self.masks = {}

    def _mask(self, what):
        if what not in self.masks:
            self.masks[what] = Image.new("L", (self.px, self.px), 0)
        return self.masks[what]

    def line(self, points, what=PLAIN, width=FC_LINE):
        d, k = ImageDraw.Draw(self._mask(what)), self.k
        pts = [(x * k, y * k) for x, y in points]
        w = width * 32.0 / self.size * k
        d.line(pts, fill=255, width=int(round(w)), joint="curve")
        for x, y in (pts[0], pts[-1]):
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=255)

    def ring(self, cx, cy, r, what=PLAIN, width=FC_LINE):
        d, k = ImageDraw.Draw(self._mask(what)), self.k
        w = width * 32.0 / self.size
        d.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k], fill=255)
        d.ellipse([(cx - r + w) * k, (cy - r + w) * k, (cx + r - w) * k, (cy + r - w) * k], fill=0)

    def shape(self, points, what=PLAIN):
        ImageDraw.Draw(self._mask(what)).polygon([(x * self.k, y * self.k) for x, y in points], fill=255)

    def keep_clear(self, points, gap, what=PLAIN):
        """Rub out `what` under a shape and a little way round it."""
        d, k = ImageDraw.Draw(self._mask(what)), self.k
        pts = [(x * k, y * k) for x, y in points]
        d.polygon(pts, fill=0)
        d.line(pts + pts[:2], fill=0, width=int(round(2 * gap * k)), joint="curve")

    def cloud(self, cx, cy, s=1.0, clear=()):
        """A cloud's outline. `clear`: colours it stands in front of."""
        k, w = self.k, FC_LINE * 32.0 / self.size
        puffs = [(cx - 7.2 * s, cy + 1.6 * s, 5.2 * s), (cx + 0.2 * s, cy - 3.0 * s, 7.4 * s), (cx + 7.6 * s, cy + 1.2 * s, 5.6 * s)]
        base = cy + 6.8 * s

        def solid(inset, value, onto):
            d = ImageDraw.Draw(onto)
            for x, y, r in puffs:
                q = r - inset
                d.ellipse([(x - q) * k, (y - q) * k, (x + q) * k, (y + q) * k], fill=value)
            d.rectangle([puffs[0][0] * k, (cy - 1) * k, puffs[2][0] * k, (base - inset) * k], fill=value)
            # below the puffs' own bottoms the base is flat
        whole = Image.new("L", (self.px, self.px), 0)
        solid(0, 255, whole)
        ImageDraw.Draw(whole).rectangle([0, base * k, self.px, self.px], fill=0)
        inner = Image.new("L", (self.px, self.px), 0)
        solid(w, 255, inner)
        ImageDraw.Draw(inner).rectangle([0, (base - w) * k, self.px, self.px], fill=0)
        for what in clear:
            solid(-1.1, 0, self._mask(what))
            ImageDraw.Draw(self._mask(what)).rectangle([(puffs[0][0] - puffs[0][2]) * k, cy * k, (puffs[2][0] + puffs[2][2]) * k,
                                                        (base + 1.1) * k], fill=0)
        self.masks[PLAIN] = ImageChops.lighter(self._mask(PLAIN), ImageChops.subtract(whole, inner))

    def out(self):
        k = self.px // self.size
        return {what: m.reduce(k) for what, m in self.masks.items()}


def _icon(condition, night_mode):
    """The weather in a few lines, as {colour: mask}. Each is only drawn once."""
    key = ((condition or "").lower(), bool(night_mode))
    if key not in _icons:
        _icons[key] = _draw_icon(*key)
    return _icons[key]


def _draw_icon(c, night_mode):
    p = _Sketch(FC_ICON)

    def sun(cx, cy, r, rays=8, reach=3.4, gap=2.2):
        p.ring(cx, cy, r, SUN)
        for i in range(rays):
            a = i * 2 * math.pi / rays
            p.line([(cx + math.cos(a) * (r + gap), cy + math.sin(a) * (r + gap)),
                    (cx + math.cos(a) * (r + gap + reach), cy + math.sin(a) * (r + gap + reach))], SUN)

    def moon(cx, cy, r):
        # a crescent: the big circle's edge, and a second one bitten out of it
        outer = [(cx + r * math.cos(a), cy + r * math.sin(a)) for a in np.linspace(math.radians(-62), math.radians(-62 - 250), 60)]
        (x0, y0), (x1, y1) = outer[0], outer[-1]
        bite = []
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        nx, ny = cx - mx, cy - my
        far = math.hypot(nx, ny) or 1.0
        for t in np.linspace(0, 1, 40):
            bow = math.sin(math.pi * t) * r * 0.62
            bite.append((x1 + (x0 - x1) * t + nx / far * bow, y1 + (y0 - y1) * t + ny / far * bow))
        p.line(outer + bite + [outer[0]], SUN)

    def falling(kind, y=24.2):
        for i, x in enumerate((9.5, 16.2, 22.9)):
            top = y + (1.6 if i == 1 else 0)
            if kind == "rain":
                p.line([(x + 1.0, top), (x - 1.0, top + 4.6)], DROP)
            elif kind == "drizzle":
                p.line([(x + 0.3, top + 0.6), (x - 0.3, top + 2.0)], DROP)
            else:
                for a in (90, 30, 150):
                    a = math.radians(a)
                    p.line([(x - math.cos(a) * 2.3, top + 2.4 - math.sin(a) * 2.3),
                            (x + math.cos(a) * 2.3, top + 2.4 + math.sin(a) * 2.3)], FLAKE, FC_LINE * 0.62)

    if "thunder" in c:
        p.cloud(16, 12.6, 0.98)
        bolt = [(17.6, 17.2), (11.8, 25.2), (15.6, 25.2), (13.4, 31.2), (20.6, 22.6), (16.6, 22.6), (19.6, 17.2)]
        p.keep_clear(bolt, 1.2)                     # the cloud's base stops short of the bolt
        p.shape(bolt, BOLT)
    elif "drizzle" in c:
        p.cloud(16, 13.2, 0.98)
        falling("drizzle")
    elif "rain" in c:
        p.cloud(16, 12.4, 0.98)
        falling("rain", 22.8)
    elif "snow" in c or "sleet" in c:
        p.cloud(16, 12.0, 0.98)
        falling("snow", 22.4)
    elif "clear" in c or "sun" in c:
        if night_mode:
            moon(16.5, 16, 10.6)
        else:
            sun(16, 16, 6.6)
    elif "cloud" in c:
        if night_mode:
            p.cloud(16, 16.4, 1.06)
        else:
            sun(22.2, 10.8, 5.0, reach=2.6, gap=1.9)
            p.cloud(14.2, 19.0, 0.95, clear=(SUN,))
    else:                                           # fog, mist, haze, smoke...
        for i, (a, b) in enumerate(((7, 25), (3.5, 21), (10, 28.5), (5.5, 23.5))):
            p.line([(a, 8 + i * 5.4), (b, 8 + i * 5.4)])
    return p.out()


def _forecast_layers(forecast, night_mode):
    """Everything on the card, as {colour: mask}, plus the lighter print."""
    h = FC_BOTTOM - FC_TOP
    words, quiet = Image.new("L", (WIDTH, h), 0), Image.new("L", (WIDTH, h), 0)
    big, small = dial.font(FC_LABEL_PT * FINE), dial.font(FC_TEMP_PT * FINE)

    def write(sheet, x, y, text, font, weight):
        """A few letters, middle-left at (x, y): drawn big on a scrap and brought down to size."""
        w, tall = int(font.getlength(text) / FINE) + 6, 30
        left, top = int(x) - 2, int(y - FC_TOP) - tall // 2
        scrap = Image.new("L", (w * FINE, tall * FINE), 0)
        ImageDraw.Draw(scrap).text(((x - left) * FINE, (y - FC_TOP - top) * FINE), text, font=font, fill=255, anchor="lm", stroke_width=weight)
        scrap = scrap.reduce(FINE)
        at = (left, top)
        sheet.paste(ImageChops.lighter(sheet.crop(at + (left + w, top + tall)), scrap), at)
    # five days fill the card; fewer keep the same width and sit in the middle
    col = (FC_RIGHT - FC_LEFT) / float(max(5, len(forecast)))
    first = (FC_LEFT + FC_RIGHT - col * len(forecast)) / 2.0
    icons = {}
    for i, day in enumerate(forecast):
        left = first + col * i
        x = left + FC_TEXT_AT
        write(words, x, FC_LABEL_Y, str(day["label"]), big, 2)
        high, low = f"{day['high']}", f"/{day['low']}"
        write(words, x, FC_TEMP_Y, high, small, 2)
        write(quiet, x + small.getlength(high) / FINE + 0.6, FC_TEMP_Y, low, small, 1)
        if i:                                       # a fine rule between the days
            ImageDraw.Draw(quiet).line([(int(round(left)), 7), (int(round(left)), h - 9)], fill=130)
        for what, m in _icon(day.get("condition"), night_mode).items():
            layer = icons.setdefault(what, Image.new("L", (WIDTH, h), 0))
            at = (int(round(left + FC_ICON_AT)), (FC_LABEL_Y + FC_TEMP_Y) // 2 - FC_TOP - FC_ICON // 2)
            layer.paste(ImageChops.lighter(layer.crop(at + (at[0] + m.width, at[1] + m.height)), m), at)
    icons[PLAIN] = ImageChops.lighter(icons.get(PLAIN, Image.new("L", (WIDTH, h), 0)), words)
    return icons, quiet


def forecast(frame, night_mode, days):
    """The five-day forecast, onto a face without its scale. Worked out once
    for each new forecast, then only laid on."""
    if not days:
        return
    key = (night_mode, tuple((d["label"], d.get("condition"), d["high"], d["low"]) for d in days))
    if _fc.get("key") != key:
        layers, quiet = _forecast_layers(days, night_mode)
        if night_mode:
            light = _glowing(quiet, level=0.42)
            for what, mask in layers.items():
                light = light + _glowing(mask, FC_LAMPS.get(what, LIT), 0.9)
            _fc.update(key=key, light=light)
        else:
            _fc.update(key=key, layers=layers, quiet=quiet.point([int(v * INK_LIGHT) for v in range(256)]))
    at = (0, FC_TOP)
    if night_mode:
        dial.add_light(frame, at, _fc["light"])
        return
    _printed(frame, at, _fc["quiet"])
    for what, mask in _fc["layers"].items():
        _printed(frame, at, mask, FC_INKS.get(what))


# ----------------------------------------------------------------------
# Notes: an engraved plate that comes up from the bottom edge, like the flag
# in an old gauge, and drops away again
# ----------------------------------------------------------------------
PLATE_TOP, PLATE_MIDDLE = 170, 284.5            # where a plate's picture starts, and its lettering's line
PLATE_MARGIN = 25                               # clear of the screws at each end
NOTE_PT = 21
NOTE_PAINT = (238, 228, 206)
NOTE_TRAVEL = 60
NOTE_IN, NOTE_OUT = 0.50, 0.30

_note = {"text": None, "since": 0.0, "going": None, "drawn": None, "key": None}


def _fit(text, font, room):
    if font.getlength(text) <= room:
        return text
    while text and font.getlength(text + "...") > room:
        text = text[:-1]
    return text.rstrip() + "..."


def _plate(text, night_mode):
    """A plate with this on it, ready to lay on the face: (picture, left)."""
    key = (text, night_mode)
    if _note["key"] == key:
        return _note["drawn"]
    font = dial.font(NOTE_PT * FINE)
    text = _fit(text, font, (PLATE_WIDTHS[-1] - 2 * PLATE_MARGIN) * FINE)
    need = font.getlength(text) / FINE + 2 * PLATE_MARGIN
    width = next((w for w in PLATE_WIDTHS if w >= need), PLATE_WIDTHS[-1])
    mode = "night" if night_mode else "day"
    im = dial.open_part(f"plate_{mode}_{width}.png", "RGBA").copy()
    words = Image.new("L", (im.width * FINE, im.height * FINE), 0)
    ImageDraw.Draw(words).text((im.width * FINE / 2.0, (PLATE_MIDDLE - PLATE_TOP) * FINE), text, font=font, fill=255,
                               anchor="mm", stroke_width=1 if night_mode else 2)
    if night_mode:
        solid = im.getchannel("A")
        words = words.reduce(FINE)
        lit = Image.new("RGB", im.size, (0, 0, 0))
        lit.paste(im.convert("RGB"), (0, 0))
        dial.add_light(lit, (0, 0), _glowing(words, level=0.95))
        im = Image.merge("RGBA", lit.split() + (solid,))
    else:
        # cut into the plate: the top-left edge of each stroke is in shadow, the paint sits below
        cut = ImageChops.offset(words, -2, -2).reduce(FINE)
        im.paste((0, 0, 0, 255), (0, 0, im.width, im.height), cut.point([int(v * 0.8) for v in range(256)]))
        im.paste(dial.for_the_glass_colour(NOTE_PAINT) + (255,), (0, 0, im.width, im.height), words.reduce(FINE))
    _note.update(key=key, drawn=(im, (WIDTH - im.width) // 2))
    return _note["drawn"]


def note(frame, text, night_mode, now):
    """Show a note (None for no note): call it for every picture, so a plate
    that's finished with can drop away."""
    if text:
        if _note["text"] is None or _note["going"] is not None:
            # get the plate ready first, and only start it moving on the next
            # picture - making it takes the Pi a moment, which came off the rise
            _plate(text, night_mode)
            _note.update(text=text, since=None, going=None)
            return frame
        if _note["since"] is None:
            _note["since"] = now                    # up it comes
        _note["text"] = text
    elif _note["text"] is not None and _note["going"] is None:
        _note["going"] = now
        if _note["since"] is None:                  # over before it began
            forget_note()
    if _note["text"] is None:
        return frame
    if _note["going"] is not None:
        t = (now - _note["going"]) / NOTE_OUT
        if t >= 1.0:
            _note["text"] = _note["going"] = None
            return frame
        down = max(0.0, t) ** 2
    else:
        t = min(1.0, max(0.0, (now - _note["since"]) / NOTE_IN))
        down = 1.0 - ease_out_back(t, overshoot=1.1)
    im, left = _plate(_note["text"], night_mode)
    frame = frame.copy()
    frame.paste(im, (left, PLATE_TOP + int(round(down * NOTE_TRAVEL))), im)
    return frame


def forget_note():
    """The song screen's up: no plate left half way."""
    _note["text"] = _note["going"] = None


def busy(now):
    """Is a plate on its way up or down?"""
    if _note["text"] is None:
        return False
    return _note["going"] is not None or _note["since"] is None or now - _note["since"] < NOTE_IN + 0.1

