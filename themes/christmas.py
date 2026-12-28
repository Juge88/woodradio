"""Christmas: C9 bulb string, the snowy treeline (lit at night), the big
tree that gets dressed a little more every day of December - lights,
ornaments, presents piling up underneath, with the star always on top -
the countdown on the date line, and Santa (who flies a lot more on
Christmas Eve and Christmas Day). On Christmas morning the presents are
open, with wrapping paper all over the snow."""

from PIL import Image, ImageChops, ImageDraw, ImageFilter
import numpy as np
import random
import math
import datetime
import threading
import time

from radio import state as _state
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from radio.gfx import LOGO_HOME_WIDTH
from themes.base import _theme_forced
from themes.drawkit import Pen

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

HOLIDAY_MODE = "auto"   # "auto" (Black Friday through 2 days after Christmas) | "on" (force) | "off"

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
SANTA_EVERY = (120, 240)          # Santa's sleigh
SANTA_EVERY_BIG_NIGHT = (35, 70)  # ...on Christmas Eve night and all of Christmas Day
FLURRY_EVERY = (90, 180)          # a snow flurry drifting through
TRAIN_EVERY = (110, 220)          # the toy train along the bottom
SLED_EVERY = (100, 200)           # kids on a toboggan
REINDEER_EVERY = (130, 260)       # a reindeer wandering out of the trees (Rudolph, at night)
JACK_EVERY = (120, 240)           # a present under the tree turns out to be a jack-in-the-box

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
SANTA_Y0, SANTA_CLIMB = 96, 34      # starts low on the right, climbs as it crosses


def holiday_active():
    forced = _theme_forced("christmas")
    if forced is not None:
        return forced
    if HOLIDAY_MODE == "on":
        return True
    if HOLIDAY_MODE == "off":
        return False
    return in_season(datetime.date.today())


DAYS_AFTER = 2          # how long it stays up once Christmas is over


def black_friday(year):
    """The day after Thanksgiving (the fourth Thursday of November) - when
    the tree goes up, so that's when Christmas starts."""
    first = datetime.date(year, 11, 1)
    return first + datetime.timedelta(days=(3 - first.weekday()) % 7 + 22)


def in_season(today):
    """Black Friday through two days after Christmas (DAYS_AFTER)."""
    return black_friday(today.year) <= today <= datetime.date(today.year, 12, 25) + datetime.timedelta(days=DAYS_AFTER)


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
    """One vintage C9 bulb at one brightness step, glow included. Flat style
    to match the rest of the face: a C9 silhouette in slightly see-through
    coloured glass with a warm glow behind it and a soft warm filament glow
    inside - no shading painted onto the shape itself. Drawn at 4x and
    averaged down, then cached; the twinkle only ever pastes these."""
    key = (color, level, night_mode)
    cached = _bulb_sprite_cache.get(key)
    if cached is not None:
        return cached

    S = 4
    bw, bh = 14, 21          # whole bulb (cap + glass), final pixels
    pad = BULB_SPRITE_PAD    # room for the glow
    w, h = (bw + pad * 2) * S, (bh + pad * 2) * S
    frac = level / float(BULB_BRIGHT_STEPS - 1)
    lit = 0.76 + 0.24 * frac
    glass = tuple(int(min(255, c * lit)) for c in color)
    cx = w / 2.0
    top = pad * S

    # C9 profile: narrow neck under the cap, widest about a third of the way
    # down, then a long taper to the classic pointed tip.
    cap_h, cap_w = 5 * S, 6.4 * S
    g_top, g_bot = top + cap_h - 1 * S, top + bh * S
    neck, widest = cap_w * 0.46, bw * S / 2.0
    pts_r = []
    n = 36
    for i in range(n + 1):
        t = i / n
        if t <= 0.36:
            half = neck + (widest - neck) * math.sin(t / 0.36 * math.pi / 2)
        else:
            half = widest * math.cos((t - 0.36) / 0.64 * math.pi / 2) ** 0.85
        pts_r.append((cx + half, g_top + (g_bot - g_top) * t))
    outline = pts_r + [(2 * cx - x, y) for x, y in reversed(pts_r)]

    # 1. warm glow behind the bulb (thrown light: the bulb's colour pushed
    #    toward incandescent warm, strongest at night)
    warm = (255, 190, 118)
    halo_col = tuple(min(255, int(glass[i] * 0.55 + warm[i] * 0.45 + 30)) for i in range(3))
    gy = g_top + (g_bot - g_top) * 0.42
    glow_r = (pad + bw * 0.45) * S * (0.80 + 0.20 * frac)
    peak = (245 if night_mode else 70) * (0.45 + 0.55 * frac)
    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.sqrt((xx - cx) ** 2 + ((yy - gy) * 0.9) ** 2)
    falloff = np.clip(1.0 - dist / glow_r, 0.0, 1.0) ** 2.0
    halo = Image.new("RGBA", (w, h), halo_col + (0,))
    halo.putalpha(Image.fromarray((falloff * peak).astype(np.uint8), mode="L"))
    sprite = halo

    # 2. the glass - a little see-through, so the glow shows through it
    glass_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glass_layer).polygon(outline, fill=glass + ((206,) if night_mode else (238,)))
    sprite = Image.alpha_composite(sprite, glass_layer)

    # 3. the lit filament: a soft warm core low in the glass
    core = Image.new("L", (w, h), 0)
    cr = bw * S * 0.22
    cy_core = g_top + (g_bot - g_top) * 0.48
    ImageDraw.Draw(core).ellipse([cx - cr, cy_core - cr * 1.25, cx + cr, cy_core + cr * 1.25], fill=255)
    core = core.filter(ImageFilter.GaussianBlur(cr * 0.9))
    core_alpha = (0.40 + 0.60 * frac) * (1.0 if night_mode else 0.45)
    core = core.point(lambda p: int(p * core_alpha))
    core_layer = Image.new("RGBA", (w, h), (255, 238, 200, 0))
    core_layer.putalpha(core)
    # keep the core inside the glass
    inside = Image.new("L", (w, h), 0)
    ImageDraw.Draw(inside).polygon(outline, fill=255)
    core_layer.putalpha(ImageChops.multiply(core_layer.split()[3], inside))
    sprite = Image.alpha_composite(sprite, core_layer)

    # 4. crisp edge: a darker shade of the glass itself, so the C9 shape reads
    #    at a glance without a heavy black line
    d = ImageDraw.Draw(sprite)
    edge = tuple(int(c * 0.52) for c in glass)
    d.line(outline + [outline[0]], fill=edge + (230,), width=int(1.1 * S), joint="curve")

    # 5. brass cap with two ribs
    cap_col = (176, 146, 92) if night_mode else (150, 120, 72)
    rib = tuple(int(c * 0.72) for c in cap_col)
    d.rounded_rectangle([cx - cap_w / 2, top, cx + cap_w / 2, top + cap_h],
                        radius=int(1.2 * S), fill=cap_col + (255,), outline=(70, 52, 30, 255),
                        width=int(0.8 * S))
    for fy in (0.38, 0.68):
        y = top + cap_h * fy
        d.line([(cx - cap_w / 2 + S, y), (cx + cap_w / 2 - S, y)], fill=rib + (255,), width=int(0.7 * S))

    sprite = sprite.convert("RGBa").reduce(S).convert("RGBA")
    _bulb_sprite_cache[key] = sprite
    return sprite


SANTA_W, SANTA_H = 156, 52
SANTA_FRAMES = 4          # gallop cycle


def _get_santa_sprite(night_mode, frame=0):
    """Easter egg: Santa's sleigh and team, flat colour with bold outlines
    (the same style as the rest of the theme). Crosses right to left, so
    everything faces left. frame = gallop step (legs + a small body bob);
    Rudolph's nose glows at night."""
    key = (bool(night_mode), frame % SANTA_FRAMES)
    cached = _santa_sprite_cache.get(key)
    if cached is not None:
        return cached
    s = 4
    im = Image.new("RGBA", (SANTA_W * s, SANTA_H * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    OUT = (40, 22, 16, 255)
    OW = max(1, int(0.8 * s))
    FUR = (120, 78, 46)
    FUR_D = (92, 56, 34)
    BELLY = (206, 170, 128)
    ANTLER = (228, 206, 160)
    RED = (200, 30, 36)
    RED_D = (150, 18, 26)
    GOLD = (236, 184, 60)
    WHITE = (250, 248, 242)
    SKIN = (242, 190, 160)
    SACK = (132, 84, 48)
    GREEN = (40, 122, 64)

    def P(pts, col, outline=True):
        d.polygon([(x * s, y * s) for x, y in pts], fill=col + (255,), outline=OUT if outline else None,
                  width=OW if outline else 0)

    def E(x0, y0, x1, y1, col, outline=True):
        d.ellipse([x0 * s, y0 * s, x1 * s, y1 * s], fill=col + (255,), outline=OUT if outline else None,
                  width=OW if outline else 0)

    def Ln(pts, col, w):
        d.line([(x * s, y * s) for x, y in pts], fill=col + (255,), width=max(1, int(w * s)), joint="curve")

    def leg(x, y, dx, dy, col):
        Ln([(x, y), (x + dx * 0.5, y + dy * 0.55), (x + dx, y + dy)], OUT[:3], 2.6)
        Ln([(x, y), (x + dx * 0.5, y + dy * 0.55), (x + dx, y + dy)], col, 1.4)

    def reindeer(ox, oy, phase, lead=False, far=False):
        body = (78, 48, 30) if far else FUR
        bob = (0, -1, 0, 1)[phase % 4]
        oy = oy + bob * 0.8
        # legs: gallop - fore and hind pairs reach and tuck in turn
        stride = [(-5, 7, 4, 6), (-2, 8, 1, 8), (3, 6, -4, 7), (0, 8, -1, 8)][phase % 4]
        leg(ox + 5, oy + 7, stride[0], stride[1], body)            # fore
        leg(ox + 17, oy + 7, stride[2], stride[3], body)           # hind
        leg(ox + 7, oy + 7, stride[0] * 0.6 + 1, stride[1], FUR_D)
        leg(ox + 19, oy + 7, stride[2] * 0.6 - 1, stride[3], FUR_D)
        E(ox + 1, oy, ox + 23, oy + 10, body)                      # body
        E(ox + 5, oy + 5, ox + 18, oy + 10, BELLY, outline=False)  # pale belly
        P([(ox + 22, oy + 1), (ox + 26, oy - 2), (ox + 24.5, oy + 3)], WHITE)   # tail
        P([(ox + 2, oy + 5), (ox + 6, oy + 2), (ox + 1, oy - 7), (ox - 3, oy - 5)], body)   # neck
        E(ox - 7, oy - 10, ox + 2, oy - 4, body)                   # head
        E(ox - 9.5, oy - 8.2, ox - 5, oy - 4.6, body)              # muzzle
        E(ox - 3.8, oy - 8.8, ox - 2.4, oy - 7.4, (20, 12, 8), outline=False)   # eye
        P([(ox + 0.5, oy - 9.5), (ox + 3.5, oy - 12), (ox + 2.5, oy - 8.5)], body)  # ear
        for pts in ([(ox - 2, oy - 10), (ox - 3, oy - 15), (ox - 6, oy - 18)],
                    [(ox - 2.6, oy - 13.4), (ox - 6.5, oy - 14)],
                    [(ox, oy - 10), (ox + 2, oy - 15), (ox + 1, oy - 19)],
                    [(ox + 1.8, oy - 14.5), (ox + 5, oy - 16)]):
            Ln(pts, OUT[:3], 2.0)
            Ln(pts, ANTLER, 0.9)
        # harness: red collar with a gold bell, strap round the chest
        Ln([(ox + 1.5, oy - 1), (ox + 5, oy + 2.5)], RED, 2.0)
        E(ox + 2.2, oy + 1.2, ox + 4.8, oy + 3.8, GOLD)
        Ln([(ox + 9, oy + 0.5), (ox + 9, oy + 9.5)], RED_D, 1.4)
        if lead:
            nx, ny = ox - 9.8, oy - 6.4
            if night_mode:
                glow = Image.new("L", im.size, 0)
                ImageDraw.Draw(glow).ellipse([(nx - 6) * s, (ny - 6) * s, (nx + 6) * s, (ny + 6) * s], fill=150)
                glow = glow.filter(ImageFilter.GaussianBlur(3 * s))
                layer = Image.new("RGBA", im.size, (255, 70, 60, 0))
                layer.putalpha(glow)
                im.alpha_composite(layer)
            E(nx - 2, ny - 2, nx + 2, ny + 2, (255, 60, 52) if night_mode else (220, 36, 36))
            E(nx - 1.1, ny - 1.3, nx, ny - 0.3, (255, 200, 190), outline=False)
        else:
            E(ox - 10.3, oy - 7, ox - 8, oy - 5, (40, 24, 18), outline=False)

    # --- the team: Rudolph out front, then two pairs (far deer set up and back) ---
    base_y = 22
    # traces first, so they run behind the deer
    for yy in (24, 27):
        Ln([(14, yy), (104, yy + 4)], OUT[:3], 1.6)
        Ln([(14, yy), (104, yy + 4)], RED_D, 0.8)
    for i, (ox, lead) in enumerate(((12, True), (44, False), (74, False))):
        ph = frame + i
        if not lead:
            reindeer(ox + 9, base_y - 3, ph + 2, far=True)
        reindeer(ox, base_y, ph, lead=lead)

    # --- the sleigh ---
    sy = 20 + (0, -0.6, 0, 0.6)[frame % 4]
    # runner: long ski with a big front curl
    Ln([(104, sy + 26), (150, sy + 26)], OUT[:3], 3.2)
    Ln([(104, sy + 26), (150, sy + 26)], GOLD, 1.8)
    d.arc([96 * s, (sy + 14) * s, 110 * s, (sy + 28) * s], start=90, end=300, fill=OUT, width=int(3.2 * s))
    d.arc([96 * s, (sy + 14) * s, 110 * s, (sy + 28) * s], start=92, end=298, fill=GOLD + (255,), width=int(1.8 * s))
    for xx in (116, 140):
        Ln([(xx, sy + 20), (xx, sy + 26)], OUT[:3], 2.2)
        Ln([(xx, sy + 20), (xx, sy + 26)], GOLD, 1.0)
    # Santa behind the front panel, gift sack piled behind him
    E(136, sy - 10, 154, sy + 10, SACK)                              # sack
    Ln([(140, sy - 8), (146, sy - 6)], OUT[:3], 1.2)
    P([(142, sy - 12), (147, sy - 17), (151, sy - 12)], (200, 40, 44))   # a present poking out
    P([(135, sy - 6), (139, sy - 13), (144, sy - 7)], GREEN)
    E(118, sy - 8, 138, sy + 12, RED)                                # Santa's body
    E(121, sy - 17, 132, sy - 6, SKIN)                               # face
    P([(120, sy - 11), (126, sy - 9), (132, sy - 11), (131, sy - 3), (126, sy + 1), (120, sy - 4)], WHITE)  # beard
    E(121.5, sy - 14.4, 123, sy - 12.9, (30, 20, 16), outline=False)  # eye
    E(119.5, sy - 12.8, 122, sy - 10.6, (232, 140, 130))             # nose
    P([(121, sy - 17), (127, sy - 26), (131, sy - 22), (133, sy - 16)], RED)   # hat, flopping back
    E(130, sy - 25, 134.5, sy - 20.5, WHITE)                          # bobble
    Ln([(120.5, sy - 16.5), (133.5, sy - 16)], OUT[:3], 3.2)          # fur brim
    Ln([(120.5, sy - 16.5), (133.5, sy - 16)], WHITE, 2.0)
    # waving arm (raised on alternate strides)
    if frame % 4 < 2:
        Ln([(124, sy - 2), (117, sy - 8), (114, sy - 16)], OUT[:3], 4.0)
        Ln([(124, sy - 2), (117, sy - 8), (114, sy - 16)], RED, 2.6)
        E(111.8, sy - 19.5, 116.5, sy - 14.8, WHITE)                  # mitten
    else:
        Ln([(124, sy - 2), (116, sy - 6), (111, sy - 12)], OUT[:3], 4.0)
        Ln([(124, sy - 2), (116, sy - 6), (111, sy - 12)], RED, 2.6)
        E(108.8, sy - 15.5, 113.5, sy - 10.8, WHITE)
    # sleigh body: curved red tub with gold trim, high scrolled back
    tub = [(106, sy + 2), (112, sy - 1), (146, sy - 1), (152, sy - 9), (156, sy - 8), (155, sy + 6),
           (150, sy + 18), (116, sy + 20), (108, sy + 14)]
    P(tub, RED)
    Ln([(108, sy + 3), (147, sy + 3)], GOLD, 1.4)                     # gold rail
    Ln([(112, sy + 16), (149, sy + 16)], RED_D, 1.2)
    d.arc([126 * s, (sy + 5) * s, 138 * s, (sy + 14) * s], 0, 360, fill=GOLD + (255,), width=int(1.2 * s))  # scroll
    Ln([(152, sy - 8), (155, sy - 6)], GOLD, 1.2)

    sprite = im.resize((SANTA_W, SANTA_H), Image.LANCZOS)
    _santa_sprite_cache[key] = sprite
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


BULB_LIGHT_GAP = 0.085   # boot: seconds between each bulb coming on


class HolidayString:
    def __init__(self):
        self.sway = StringSway()
        self.phases = [random.uniform(0, math.tau) for _ in range(BULB_COUNT)]
        self.rates = [random.uniform(0.16, 0.33) for _ in range(BULB_COUNT)]
        self.santa_x = None
        self.santa_next = time.time() + random.uniform(*SANTA_EVERY)
        self.light_from = None     # boot: bulbs come on one by one from this time

    def _maybe_santa(self, now_ts, night_mode):
        if self.santa_x is None and _big_night(night_mode) and self.santa_next > now_ts + SANTA_EVERY_BIG_NIGHT[1]:
            self.santa_next = now_ts + random.uniform(*SANTA_EVERY_BIG_NIGHT)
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

            if self.light_from is not None and time.time() < self.light_from + i * BULB_LIGHT_GAP:
                continue               # not lit yet (boot)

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
        if self.light_from is not None and now_ts > self.light_from + BULB_COUNT * BULB_LIGHT_GAP:
            self.light_from = None
        if self._maybe_santa(now_ts, night_mode):
            # a gentle climb from right to left with a slow bob, and a few
            # sparkles trailing off the runner
            x = self.santa_x
            prog = (WIDTH + 20 - x) / (WIDTH + 20 + SANTA_W)
            y = SANTA_Y0 - SANTA_CLIMB * prog + 3.0 * math.sin(now_ts * 2.2)
            gallop = int(now_ts * 7) % SANTA_FRAMES
            self._sparkles(canvas, x, y, now_ts, night_mode)
            santa = _get_santa_sprite(night_mode, gallop)
            canvas.paste(santa, (int(x), int(y)), santa)
            self.santa_x -= 62.0 * dt
            if self.santa_x < -SANTA_W - 10:
                self.santa_x = None
                self.santa_next = now_ts + random.uniform(*(SANTA_EVERY_BIG_NIGHT if _big_night(night_mode)
                                                            else SANTA_EVERY))

    def _sparkles(self, canvas, x, y, now_ts, night_mode):
        d = ImageDraw.Draw(canvas)
        col = (255, 236, 170) if night_mode else (214, 160, 40)
        for i in range(6):
            age = (now_ts * 1.8 + i / 6.0) % 1.0          # each sparkle drifts back and fades
            sx = x + SANTA_W - 4 + age * 36 + (i % 3) * 3
            sy = y + 46 + 8 * age + ((i * 7) % 5) - 2
            r = 1.8 * (1 - age)
            if r < 0.5 or sx > WIDTH:
                continue
            d.line([(sx - r * 1.8, sy), (sx + r * 1.8, sy)], fill=col, width=1)
            d.line([(sx, sy - r * 1.8), (sx, sy + r * 1.8)], fill=col, width=1)


# ======================================================================
# The Christmas look (Phase 3): pine green with warm gold digits at night,
# pine-green digits on cream by day, and a bold snowy treeline painted into
# the background behind the gauge - tall at the corners, dipping low through
# the middle so the needle, numbers and logo sit in a clear valley.
# ======================================================================
LOOK = {
    "night": dict(bg=(10, 24, 18), glow=(34, 62, 44), text=(240, 206, 138), dim=(186, 160, 112)),
    "day": dict(bg=(226, 220, 196), glow=(244, 238, 214), text=(26, 64, 42), dim=(66, 92, 70)),
}
_SCENE_COLORS = {
    True: dict(tree=(5, 14, 10), snow=(92, 110, 104), ground=(40, 54, 50), ground_hi=(70, 86, 82)),
    False: dict(tree=(158, 178, 152), snow=(250, 250, 244), ground=(246, 246, 238), ground_hi=(255, 255, 252)),
}


def _pine(d, cx, base_y, h, col, snow, tiers=4):
    """Flat stacked-triangle pine with snow on each tier's tips."""
    w = h * 0.62
    for i in range(tiers):
        f0 = i / tiers
        top = base_y - h + h * f0 * 0.78
        bot = base_y - (tiers - 1 - i) * h * 0.20
        half = w * (0.42 + 0.58 * (i + 1) / tiers) / 2
        d.polygon([(cx, top), (cx - half, bot), (cx + half, bot)], fill=col)
        d.polygon([(cx - half, bot), (cx - half * 0.55, bot - h * 0.05), (cx - half * 0.2, bot)], fill=snow)
        d.polygon([(cx + half, bot), (cx + half * 0.55, bot - h * 0.05), (cx + half * 0.2, bot)], fill=snow)
    d.polygon([(cx, base_y - h - h * 0.02), (cx - w * 0.07, base_y - h + h * 0.12),
               (cx + w * 0.07, base_y - h + h * 0.12)], fill=snow)


def _ground_y(xf):
    """The snow line (2x px) at a fraction of the width."""
    return SH - (10 + 16 * abs(xf - 0.5) * 2) * SCALE


_treeline_cache = {}


def _treeline():
    """The pines along the bottom: [(x, height)] in 2x px, tallest first
    (they're drawn back to front)."""
    if "trees" in _treeline_cache:
        return _treeline_cache["trees"]
    S = SCALE
    rng = random.Random(3)
    trees = []
    x = -20 * S
    while x < SW + 20 * S:
        xf = x / SW
        edge = abs(xf - 0.5) * 2          # 0 centre .. 1 edges
        h = (22 + 70 * edge ** 1.6) * S * rng.uniform(0.8, 1.15)
        if 0.36 < xf < 0.64:
            h *= 0.45                      # keep the logo zone clear
        trees.append((x, h))
        x += (16 + 10 * rng.random()) * S
    trees.sort(key=lambda t: -t[1])
    _treeline_cache["trees"] = trees
    return trees


# ---------------------------------------------------------------------------
# The advent calendar: how dressed the big tree is today
# ---------------------------------------------------------------------------
LIGHTS_FULL = 30            # bulbs on the big tree by Christmas Eve
ORNAMENTS_FULL = 18         # ornaments by Christmas Eve
PRESENTS_FULL = 7           # presents under it by Christmas Eve
OPENED, AFTER = 25, 26


def _advent():
    """1-24 = that December day (the tree gets a bit more each day), 25 =
    Christmas Day (presents opened), 26 = the days after. From Black
    Friday to the end of November the tree's just gone up (day 1).
    Previewing on the knob outside the season shows Christmas Eve's tree."""
    today = datetime.date.today()
    if today.month == 11 and in_season(today):
        return 1
    if today.month != 12:
        return 24
    return today.day if today.day <= 24 else (OPENED if today.day == 25 else AFTER)


def _big_night(night_mode):
    """Christmas Eve night, or any time on Christmas Day: Santa's busiest."""
    today = datetime.date.today()
    return today.month == 12 and (today.day == 25 or (today.day == 24 and bool(night_mode)))


def _how_many(full, day):
    if day >= 24:
        return full
    return max(1, int(round(full * day / 24.0)))


def scene_key():
    return (_advent(),)


def date_line():
    """The countdown, in place of the date: "DEC 19 - 6 DAYS TO CHRISTMAS"."""
    today = datetime.date.today()
    if today.month == 12 and today.day > 25:
        return None
    xmas = datetime.date(today.year, 12, 25)
    if today > xmas:
        xmas = datetime.date(today.year + 1, 12, 25)
    days = (xmas - today).days
    stamp = today.strftime("%b %d").upper()
    if days == 0:
        return (stamp, "MERRY CHRISTMAS")
    if days == 1:
        return (stamp, "CHRISTMAS EVE")
    if days == 2:
        return (stamp, "2 MORE SLEEPS")
    return (stamp, f"{days} DAYS TO CHRISTMAS")


# ---------------------------------------------------------------------------
# The big tree (left corner, in front of the treeline)
# ---------------------------------------------------------------------------
BIG_X, BIG_H = 52, 142            # its centre and height (screen px)
BIG_TIERS = 6
_BIG_COLORS = {
    True: dict(dark=(12, 38, 24), mid=(20, 54, 34), light=(30, 70, 44), snow=(96, 116, 110), ink=(4, 14, 9),
               trunk=(52, 34, 22), star=(255, 214, 110)),
    False: dict(dark=(40, 92, 56), mid=(56, 112, 70), light=(76, 134, 88), snow=(252, 252, 246), ink=(26, 56, 36),
                trunk=(110, 74, 46), star=(232, 176, 52)),
}


def _big_base():
    return _ground_y(BIG_X / WIDTH) / SCALE + 3


def _big_tiers():
    """(top y, bottom y, half width at the bottom) for each tier, screen px."""
    base = _big_base()
    top = base - BIG_H
    out = []
    for i in range(BIG_TIERS):
        f0, f1 = i / BIG_TIERS, (i + 1) / BIG_TIERS
        t_y = top + 6 + (BIG_H - 22) * f0 * 0.86
        b_y = top + 6 + (BIG_H - 22) * f1 + 3
        half = 9 + 34 * f1 ** 0.9
        out.append((t_y, b_y, half))
    return out


def _big_spots(kind):
    """Fixed spots on the tree for lights or ornaments, in the order they're
    added through December (screen px)."""
    key = ("spots", kind)
    if key in _treeline_cache:
        return _treeline_cache[key]
    rng = random.Random(17 if kind == "lights" else 29)
    spots = []
    for i, (t_y, b_y, half) in enumerate(_big_tiers()):
        per = (2 + i) if kind == "lights" else (1 + i * 2 // 3)
        y_band = (t_y + (b_y - t_y) * 0.45, b_y - 3)
        for j in range(per):
            fy = rng.uniform(0, 1)
            y = y_band[0] + (y_band[1] - y_band[0]) * fy
            # how wide the tier is at that height
            hw = half * ((y - t_y) / (b_y - t_y)) ** 0.85 * 0.8
            x = BIG_X + (-hw + 2 * hw * (j + rng.uniform(0.25, 0.75)) / per)
            spots.append((x, y, i))
    rng.shuffle(spots)
    # the first few of December go low and in front, where they're easy to see
    spots.sort(key=lambda p: 0 if p[2] >= 3 else 1)
    order = spots[:4] + sorted(spots[4:], key=lambda p: rng.random())
    _treeline_cache[key] = order
    return order


def _draw_big_tree(night, day):
    """The big tree (star always on top) as a 2x layer piece:
    returns (image, x, y) to paste into the scene."""
    c = _BIG_COLORS[bool(night)]
    base = _big_base()
    top = base - BIG_H
    x0, y0 = int(BIG_X - 56), int(top - 14)
    p = Pen(112, int(BIG_H + 20), x0, y0, ink=c["ink"])
    p.box(BIG_X - 4.5, base - 18, BIG_X + 4.5, base + 1, c["trunk"], r=1.0)
    for i, (t_y, b_y, half) in enumerate(_big_tiers()):
        teeth = 5 + i
        bottom = []
        for j in range(teeth + 1):
            fx = j / teeth
            bottom.append((BIG_X - half + 2 * half * fx, b_y - (2.6 if j % 2 else 0)))
        p.shape([(BIG_X, t_y)] + bottom, c["mid"] if i % 2 else c["dark"], w=0.9, it=1)
        # a lighter sweep down the left of each tier
        p.shape([(BIG_X, t_y + 2)] + [(x + 1.2, y - 1.2) for x, y in bottom[:len(bottom) // 2 + 1]] + [(BIG_X - 1, b_y - 3)],
                c["light"], line=None, it=1)
        # snow resting on the tips
        for sg in (-1, 1):
            tx = BIG_X + sg * half
            p.shape([(tx, b_y), (tx - sg * half * 0.42, b_y - 3.4), (tx - sg * half * 0.30, b_y - 0.4)], c["snow"],
                    line=None, it=1)
    # the star's always on top - it goes up with the tree on Black Friday
    sy = top + 2
    if night:
        p.glow(BIG_X, sy, 11, (255, 210, 120), 140)
    pts = []
    for k in range(10):
        ang = -math.pi / 2 + k * math.pi / 5
        r = 7.0 if k % 2 == 0 else 3.0
        pts.append((BIG_X + r * math.cos(ang), sy + r * math.sin(ang)))
    p.shape(pts, c["star"], line=(120, 80, 20), w=0.7, it=0)
    # ornaments
    for x, y, _i in _big_spots("ornaments")[:_how_many(ORNAMENTS_FULL, day)]:
        col = ORNAMENT_COLORS[int(x * 7 + y * 3) % len(ORNAMENT_COLORS)]
        if night:
            col = tuple(int(v * 0.78) for v in col)
        p.oval(x - 2.6, y - 2.6, x + 2.6, y + 2.6, col, w=0.6)
        p.oval(x - 1.4, y - 1.8, x - 0.3, y - 0.7, (255, 255, 255, 170), line=None)
    return p.out(scale=SCALE), x0 * SCALE, y0 * SCALE


_PRESENTS = (                     # x0, x1, height, box colour, ribbon colour - left to right, back to front
    (14, 34, 15, (200, 40, 44), (240, 206, 110)),
    (66, 90, 18, (36, 110, 70), (232, 226, 214)),
    (30, 52, 12, (226, 220, 206), (200, 40, 44)),
    (84, 100, 10, (60, 92, 168), (240, 206, 110)),
    (46, 66, 16, (232, 168, 56), (36, 110, 70)),
    (2, 18, 11, (130, 70, 150), (240, 206, 110)),
    (96, 112, 13, (200, 40, 44), (232, 226, 214)),
)


def _draw_presents(night, day):
    """The presents under the tree (one more every few days of December), or
    on Christmas morning, opened - boxes empty, lids off, paper everywhere."""
    if day > OPENED:
        return None
    base = _big_base() + 1
    p = Pen(130, 40, -4, base - 34, ink=(40, 26, 20) if not night else (10, 8, 8))
    k = 0.78 if night else 1.0
    dim = lambda c: tuple(int(v * k) for v in c)
    n = _how_many(PRESENTS_FULL, day) if day < OPENED else PRESENTS_FULL
    order = (1, 4, 0, 2, 3, 6, 5)                 # which ones arrive first
    shown = sorted(order[:n])
    rng = random.Random(5)
    if day == OPENED:
        for _ in range(26):                        # wrapping paper on the snow
            x, y = rng.uniform(-2, 124), base + rng.uniform(-3, 4)
            col = dim(rng.choice([c[3] for c in _PRESENTS]))
            pts = [(x + rng.uniform(-3, 3), y + rng.uniform(-2, 2)) for _ in range(5)]
            p.shape(pts, col, w=0.5, it=1)
    for i in shown:
        x0_, x1_, h, box, rib = _PRESENTS[i]
        y1_ = base - (i % 2) * 2
        y0_ = y1_ - h
        if day == OPENED:
            # open: an empty box, its lid tipped against it
            p.box(x0_, y0_ + 3, x1_, y1_, dim(box), r=0.8)
            p.box(x0_ + 1.5, y0_ + 3, x1_ - 1.5, y0_ + 5.5, dim(tuple(int(v * 0.6) for v in box)), line=None, r=0.4)
            p.shape([(x1_ - 1, y1_), (x1_ + 3, y0_ + 2), (x1_ + 6, y0_ + 3), (x1_ + 2.5, y1_ + 0.5)], dim(box), w=0.7, it=0)
            continue
        p.box(x0_, y0_, x1_, y1_, dim(box), r=0.8)
        mx = (x0_ + x1_) / 2
        p.box(mx - 1.4, y0_, mx + 1.4, y1_, dim(rib), w=0.4, r=0.2)
        p.box(x0_, (y0_ + y1_) / 2 - 1.2, x1_, (y0_ + y1_) / 2 + 1.2, dim(rib), w=0.4, r=0.2)
        for sg in (-1, 1):
            p.shape([(mx, y0_), (mx + sg * 3.4, y0_ - 3.2), (mx + sg * 4.6, y0_ - 0.6)], dim(rib), w=0.5, it=1)
    return p.out(scale=SCALE), -4 * SCALE, int((base - 34) * SCALE)


# ---------------------------------------------------------------------------
# The lights: on the treeline's tall pines and on the big tree. Most are part
# of the background (they cost nothing); every third one twinkles, drawn live.
# ---------------------------------------------------------------------------
LIGHT_COLORS = BULB_COLORS
LIGHT_LEVELS = 4                  # twinkle steps (3 = full)


def _light_sprite(color, level, night, scale=1):
    key = ("light", color, level, bool(night), scale)
    if key in _treeline_cache:
        return _treeline_cache[key]
    p = Pen(13, 13)
    f = level / (LIGHT_LEVELS - 1)
    if night:
        if f > 0:
            p.glow(6.5, 6.5, 4.6, tuple(min(255, int(c * 0.6 + 100)) for c in color), int(170 * f))
        core = tuple(min(255, int(c * (0.45 + 0.55 * f) + 60 * f)) for c in color)
        p.oval(5.2, 5.2, 7.8, 7.8, core, line=None)
        if f > 0.5:
            p.oval(6.0, 5.8, 6.9, 6.7, (255, 250, 236, int(220 * f)), line=None)
    else:
        p.oval(5.4, 5.4, 7.6, 7.6, color, line=None)
    _treeline_cache[key] = p.out(scale=scale)
    return _treeline_cache[key]


def _treeline_lights():
    """Light spots on the treeline's taller pines (screen px), only where they
    actually show (not hidden behind a nearer tree, or the big tree)."""
    if "tl_lights" in _treeline_cache:
        return _treeline_cache["tl_lights"]
    S = SCALE
    trees = _treeline()
    owner = Image.new("L", (SW, SH), 0)
    od = ImageDraw.Draw(owner)
    for n, (x, h) in enumerate(trees, start=1):
        _pine(od, x, _ground_y(x / SW) + 4 * S, h, n, n)
    # the big tree stands in front of them
    big, bx, by = _draw_big_tree(True, 24)
    owner.paste(0, (bx, by), big.split()[3].point(lambda v: 255 if v > 40 else 0))
    snow_line = [(_ground_y(xx / SW)) for xx in range(0, SW, 2)]
    rng = random.Random(41)
    spots = []
    for n, (x, h) in enumerate(trees, start=1):
        if h < 48 * S:
            continue
        base = _ground_y(x / SW) + 4 * S
        w = h * 0.62
        for i in range(1, 4):                       # tiers 1-3: a light or two each
            bot = base - (3 - i) * h * 0.20
            half = w * (0.42 + 0.58 * (i + 1) / 4) / 2
            for sg in ((-1, 1) if i > 1 else (rng.choice((-1, 1)),)):
                lx = x + sg * half * rng.uniform(0.3, 0.6)
                ly = bot - h * rng.uniform(0.06, 0.12)
                ix, iy = int(lx), int(ly)
                if not (0 <= ix < SW and 0 <= iy < SH) or owner.getpixel((ix, iy)) != n:
                    continue
                if iy >= snow_line[min(len(snow_line) - 1, ix // 2)] - 2 * S:
                    continue
                spots.append((lx / S, ly / S))
    _treeline_cache["tl_lights"] = spots
    return spots


def _all_lights(day):
    """[(x, y, colour, twinkles)] - the treeline's and today's on the big tree."""
    out = []
    for k, (x, y) in enumerate(_treeline_lights()):
        out.append((x, y, LIGHT_COLORS[k % len(LIGHT_COLORS)], k % 3 == 0))
    for k, (x, y, _i) in enumerate(_big_spots("lights")[:_how_many(LIGHTS_FULL, day)]):
        out.append((x, y, LIGHT_COLORS[(k + 2) % len(LIGHT_COLORS)], k % 3 == 1))
    return out


_scene_cache = {}


def scene(night_mode):
    """2x-size background layer: the snowy treeline and ground, the big tree,
    the presents, and the lights that don't twinkle."""
    key = (bool(night_mode),) + scene_key()
    if key in _scene_cache:
        return _scene_cache[key]
    day = key[1]
    c = _SCENE_COLORS[bool(night_mode)]
    S = SCALE
    lay = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for x, h in _treeline():                       # tall ones behind
        _pine(d, x, _ground_y(x / SW) + 4 * S, h, c["tree"] + (255,), c["snow"] + (255,))
    pts = [(i / 59 * SW, _ground_y(i / 59)) for i in range(60)]
    d.polygon(pts + [(SW, SH), (0, SH)], fill=c["ground"] + (255,))
    d.line(pts, fill=c["ground_hi"] + (255,), width=2 * S)
    big, bx, by = _draw_big_tree(night_mode, day)
    lay.alpha_composite(big, (bx, by))
    presents = _draw_presents(night_mode, day)
    if presents is not None:
        im, px, py = presents
        lay.alpha_composite(im, (max(0, px), py), (max(0, -px), 0))
    for x, y, col, twinkles in _all_lights(day):
        if twinkles and night_mode:
            continue                                # drawn live by the Decor
        spr = _light_sprite(col, LIGHT_LEVELS - 1, night_mode, scale=S)
        lay.alpha_composite(spr, (int(round(x * S - spr.width / 2)), int(round(y * S - spr.height / 2))))
    if len(_scene_cache) > 4:
        _scene_cache.clear()
    _scene_cache[key] = lay
    return lay


class TreeLights:
    """Every third light twinkles at night - each on its own slow, uneven
    schedule. (Not a timed 'moment': it never asks the screen to run faster.)"""

    def __init__(self):
        self.rng = random.Random()
        self.state = {}

    def draw(self, frame, night_mode, now):
        if not night_mode:
            return
        for x, y, col, twinkles in _all_lights(_advent()):
            if not twinkles:
                continue
            k = (x, y)
            lvl, until = self.state.get(k, (LIGHT_LEVELS - 1, 0.0))
            if now >= until:
                r = self.rng.random()
                lvl = 3 if r < 0.5 else 2 if r < 0.8 else 1 if r < 0.94 else 0
                until = now + self.rng.uniform(0.4, 1.8)
                self.state[k] = (lvl, until)
            spr = _light_sprite(col, lvl, True)
            frame.paste(spr, (int(round(x - spr.width / 2)), int(round(y - spr.height / 2))), spr)


# ---------------------------------------------------------------------------
# More going on: a snow flurry, a toy train, kids sledding, a reindeer, and a
# jack-in-the-box under the tree. The ground ones take turns (one at a time).
# ---------------------------------------------------------------------------
_xrng = random.Random()
_xsprites = {}


def _snow_line(x):
    """Top of the snow (screen px) at screen x."""
    return SH / SCALE - (10 + 32 * abs(x / WIDTH - 0.5))


def _flake(size, night):
    key = ("flake", size, night)
    if key not in _xsprites:
        p = Pen(8, 8, ink=(150, 160, 170))
        r = (1.0, 1.4, 1.9)[size]
        if not night:                       # by day a soft blue-grey rim, or white flakes vanish on the cream
            p.oval(4 - r - 0.7, 4 - r - 0.7, 4 + r + 0.7, 4 + r + 0.7, (128, 146, 168), line=None)
        p.oval(4 - r, 4 - r, 4 + r, 4 + r, (255, 255, 255), line=None)
        _xsprites[key] = p.out()
    return _xsprites[key]


class Flurry:
    SECONDS = 18.0

    def __init__(self):
        self.t0 = None
        self.flakes = []
        self.next_at = time.time() + _xrng.uniform(*FLURRY_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now):
        if self.t0 is None and now >= self.next_at:
            self.t0 = now
            self.flakes = [dict(x=_xrng.uniform(-30, WIDTH + 10), delay=_xrng.uniform(0, 9), vy=_xrng.uniform(18, 34),
                                vx=_xrng.uniform(4, 14), sway=_xrng.uniform(3, 9), ph=_xrng.uniform(0, 6.3),
                                size=_xrng.choice((0, 0, 1, 1, 2))) for _ in range(46)]

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > self.SECONDS:
            self.t0 = None
            self.next_at = now + _xrng.uniform(*FLURRY_EVERY)
            return
        for f in self.flakes:
            k = e - f["delay"]
            if k < 0:
                continue
            y = -6 + k * f["vy"]
            x = f["x"] + k * f["vx"] + f["sway"] * math.sin(k * 1.3 + f["ph"])
            if y > _snow_line(x) + 2:
                continue
            spr = _flake(f["size"], night)
            frame.paste(spr, (int(x) - 4, int(y) - 4), spr)


def _train_sprite(night, wheel):
    """The toy train: engine, a car of presents, a car with a little tree,
    and a caboose - facing right. (sprite, smokestack x)"""
    key = ("train", night, wheel)
    if key in _xsprites:
        return _xsprites[key]
    k = 0.72 if night else 1.0
    dim = lambda c: tuple(int(v * k) for v in c)
    ink = (30, 20, 16) if not night else (8, 6, 6)
    W, H = 124, 26
    p = Pen(W, H, ink=ink)
    b = H - 3                                                # top of the rails
    red, green, black, gold = dim((196, 46, 40)), dim((40, 110, 66)), dim((40, 40, 46)), dim((232, 180, 64))
    # caboose (left)
    p.box(2, b - 13, 26, b - 3, red, r=1.2)
    p.box(7, b - 18, 21, b - 12, red, r=1.0)
    p.box(5, b - 19.5, 23, b - 17.5, black, r=0.6, w=0.5)
    p.box(10, b - 16, 14, b - 13, dim((255, 220, 140)), r=0.4, w=0.4)
    # tree car
    p.box(32, b - 9, 56, b - 3, green, r=1.0)
    p.shape([(44, b - 22), (37, b - 9), (51, b - 9)], dim((30, 96, 56)), it=0)
    p.oval(43, b - 24, 45, b - 21.5, gold, line=None)
    # presents car
    p.box(62, b - 9, 86, b - 3, gold, r=1.0)
    for x0, x1, h, col in ((64, 73, 9, red), (73, 82, 7, dim((60, 92, 168))), (69, 77, 13, green)):
        p.box(x0, b - 9 - h, x1, b - 9, col, r=0.6, w=0.6)
        p.line([((x0 + x1) / 2, b - 9 - h), ((x0 + x1) / 2, b - 9)], gold, 0.9, it=0)
    # engine (right)
    p.box(92, b - 10, 116, b - 3, black, r=1.2)
    p.box(92, b - 18, 103, b - 9, red, r=1.0)
    p.box(90.5, b - 19.5, 104.5, b - 17.5, black, r=0.6, w=0.5)
    p.box(95, b - 16, 100, b - 12, dim((255, 220, 140)), r=0.4, w=0.4)
    p.box(109, b - 17, 113, b - 10, black, r=0.6)                 # smokestack
    p.box(107.5, b - 18.5, 114.5, b - 16.5, black, r=0.6)
    p.shape([(116, b - 3), (121, b - 3), (116, b - 8)], red, w=0.6, it=0)    # cow-catcher
    p.oval(115, b - 9, 118, b - 6, dim((255, 236, 170)), w=0.4)          # headlamp
    for x in (6, 20, 36, 52, 66, 82, 96, 105, 112):                  # wheels
        r = 2.6 if x not in (96, 105) else 3.4
        p.oval(x - r, b - 1.5 - r * 2 + 2.6, x + r, b + 1.1, black, w=0.5)
        a = wheel * math.pi / 2
        p.line([(x, b - 1.5 - r + 1.4), (x + math.cos(a) * r * 0.8, b - 1.5 - r + 1.4 + math.sin(a) * r * 0.8)],
               dim((180, 180, 180)), 0.6, it=0)
    for x0, x1 in ((26, 32), (56, 62), (86, 92)):                    # couplings
        p.line([(x0, b - 5), (x1, b - 5)], black, 1.0, it=0)
    spr = p.out()
    _xsprites[key] = (spr, 111)
    return _xsprites[key]


def _puff(level):
    key = ("puff", level)
    if key not in _xsprites:
        p = Pen(16, 16)
        r = 2.5 + level * 1.2
        p.oval(8 - r, 8 - r, 8 + r, 8 + r, (246, 246, 250, max(40, 200 - level * 40)), line=(206, 210, 218), w=0.4)
        _xsprites[key] = p.out()
    return _xsprites[key]


class Train:
    SPEED = 70.0      # px a second
    RAIL_Y = 317

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _xrng.uniform(*TRAIN_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, busy):
        if self.t0 is None and now >= self.next_at:
            if busy:
                self.next_at = now + 15
                return
            self.t0 = now

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        x = -130 + e * self.SPEED
        if x > WIDTH + 30:
            self.t0 = None
            self.next_at = now + _xrng.uniform(*TRAIN_EVERY)
            return
        spr, stack = _train_sprite(night, int(e * 8) % 4)
        y = self.RAIL_Y - spr.height + 3 - (1 if int(e * 6) % 2 else 0) * 0.0
        for i in range(4):                                  # puffs drifting back off the stack
            age = (e * 1.6 + i / 4) % 1.0
            px = x + stack - age * 26
            py = y + 2 - age * 18
            spr_p = _puff(min(3, int(age * 4)))
            frame.paste(spr_p, (int(px) - 8, int(py) - 8), spr_p)
        frame.paste(spr, (int(x), int(y)), spr)


def _sled_sprite(night, wave):
    """Two kids on a red toboggan, facing left. wave: the back kid's arm up or down."""
    key = ("sled", night, wave)
    if key in _xsprites:
        return _xsprites[key]
    k = 0.72 if night else 1.0
    dim = lambda c: tuple(int(v * k) for v in c)
    ink = (30, 20, 16) if not night else (8, 6, 6)
    p = Pen(44, 32, ink=ink)
    wood = dim((196, 52, 44))
    p.shape([(4, 26), (36, 26), (40, 28.5), (36, 30), (5, 30), (2, 28)], wood, it=1)     # the toboggan
    p.shape([(2, 28), (0, 24), (2.5, 22), (4.5, 25.5)], wood, it=1)                       # curled front
    for kx, coat, hat in ((13, dim((40, 92, 168)), dim((232, 180, 64))), (25, dim((40, 120, 70)), dim((214, 62, 48)))):
        p.shape([(kx - 5, 26), (kx - 4, 17), (kx + 4, 17), (kx + 5, 26)], coat, it=1)       # body
        p.oval(kx - 3.6, 9.6, kx + 3.6, 16.8, dim((246, 214, 186)), w=0.6)                  # face
        p.shape([(kx - 3.8, 12.4), (kx - 3, 8.4), (kx + 1, 6.6), (kx + 3.6, 9), (kx + 3.8, 12.4)], hat, it=1)
        p.oval(kx + 2.8, 5.4, kx + 5.4, 8, dim((250, 250, 246)), w=0.4)                     # bobble
        p.line([(kx - 3.6, 18.6), (kx + 3.6, 18.6)], dim((250, 250, 246)), 1.2, it=0)       # scarf
    if wave:
        p.line([(28, 19), (33, 12), (34, 9)], dim((40, 120, 70)), 2.0, it=1)
    else:
        p.line([(28, 19), (33, 21), (35, 23)], dim((40, 120, 70)), 2.0, it=1)
    p.line([(10, 20), (5, 23)], dim((40, 92, 168)), 2.0, it=1)                          # front kid holding the rope
    spr = p.out()
    _xsprites[key] = spr
    return spr


class Sled:
    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _xrng.uniform(*SLED_EVERY)
        self.x = None
        self.v = 0.0
        self.last = None

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, busy):
        if self.t0 is None and now >= self.next_at:
            if busy:
                self.next_at = now + 15
                return
            self.t0 = now
            self.last = now
            self.x = WIDTH + 30.0
            self.v = 80.0

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        dt = min(0.25, max(0.0, now - self.last))
        self.last = now
        # downhill on the right picks up speed; uphill on the left bleeds it off
        slope = 1 if self.x > WIDTH / 2 else -1
        self.v = max(46.0, min(190.0, self.v + slope * 120 * dt - 6 * dt))
        self.x -= self.v * dt
        if self.x < -50:
            self.t0 = None
            self.next_at = now + _xrng.uniform(*SLED_EVERY)
            return
        spr = _sled_sprite(night, int((now - self.t0) * 3) % 2)
        cx = self.x + 22
        y = _snow_line(cx) + 4 - spr.height
        tilt = 4.2 * (1 if self.x > WIDTH / 2 else -1)          # nose down on the way down, up on the way up
        spr = spr.rotate(-tilt, resample=Image.BICUBIC, expand=False) if abs(tilt) > 0.1 else spr
        frame.paste(spr, (int(self.x), int(y)), spr)
        if self.v > 110:                                        # snow kicked up behind
            d = ImageDraw.Draw(frame, "RGBA")
            for i in range(5):
                sx = self.x + 40 + i * 4 + _xrng.uniform(-1, 1)
                sy = _snow_line(sx) + _xrng.uniform(-5, 1)
                d.ellipse([sx - 1.2, sy - 1.2, sx + 1.2, sy + 1.2], fill=(255, 255, 255, 200))


def _reindeer_sprite(night, pose):
    """A reindeer facing left. pose 0/1 = trotting legs, 2 = head down in the
    snow, 3 = head up looking out. At night, a glowing red nose."""
    key = ("deer", night, pose)
    if key in _xsprites:
        return _xsprites[key]
    k = 0.7 if night else 1.0
    dim = lambda c: tuple(int(v * k) for v in c)
    ink = (36, 22, 14) if not night else (8, 6, 6)
    fur, dark, belly = dim((150, 100, 62)), dim((104, 66, 40)), dim((214, 186, 150))
    antler = dim((206, 178, 130))
    p = Pen(52, 62, oy=-14, ink=ink)          # (antlers reach above y=0 when the head's up)
    # legs
    legs = ((16, 30), (20, 30), (34, 30), (38, 30))
    for i, (lx, ly) in enumerate(legs):
        swing = (3 if (i + pose) % 2 else -3) if pose in (0, 1) else 0
        p.line([(lx, ly), (lx + swing, 44)], dark, 2.4, it=0)
    p.shape([(12, 30), (14, 22), (24, 19), (38, 19), (44, 23), (44, 31), (36, 34), (16, 34)], fur, it=2)   # body
    p.shape([(18, 31), (36, 31), (34, 34), (20, 34)], belly, line=None, it=1)
    p.shape([(42, 21), (46, 18), (48, 22), (45, 24)], belly, w=0.6, it=1)                                   # tail
    hy = {2: 12, 3: -5}.get(pose, 0)
    hx = -2 if pose == 2 else 0
    neck = [(14, 24), (9 + hx, 12 + hy), (14 + hx, 10 + hy), (20, 21)]
    p.shape(neck, fur, it=1)
    hd = [(4 + hx, 12 + hy), (8 + hx, 8 + hy), (15 + hx, 8 + hy), (16 + hx, 13 + hy), (9 + hx, 16 + hy), (3 + hx, 15 + hy)]
    p.shape(hd, fur, it=2)
    p.oval(9.5 + hx, 9.6 + hy, 11.3 + hx, 11.4 + hy, (20, 14, 10), line=None)
    p.shape([(14 + hx, 8 + hy), (17 + hx, 4 + hy), (17.5 + hx, 8 + hy)], dark, w=0.5, it=0)                # ear
    for sg in (0, 1):                                                                                       # antlers
        ax = 11 + hx + sg * 3
        p.line([(ax, 8 + hy), (ax + 2, 1 + hy), (ax + 6, -4 + hy)], antler, 1.3, it=1)
        p.line([(ax + 2, 3 + hy), (ax - 2, -1 + hy)], antler, 1.1, it=0)
        p.line([(ax + 4, -1.5 + hy), (ax + 3, -6 + hy)], antler, 1.0, it=0)
    nx, ny = 3.6 + hx, 13.6 + hy
    if night:
        p.glow(nx, ny, 5, (255, 60, 50), 170)
        p.oval(nx - 2, ny - 2, nx + 2, ny + 2, (255, 80, 64), line=None)
    else:
        p.oval(nx - 1.4, ny - 1.4, nx + 1.4, ny + 1.4, (40, 28, 24), line=None)
    spr = p.out()
    _xsprites[key] = spr
    return spr


class Reindeer:
    """Walks out of the trees on the right, stops, noses in the snow, looks up
    at you, then bounds back the way it came."""
    STOP_X = 362

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _xrng.uniform(*REINDEER_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, busy):
        if self.t0 is None and now >= self.next_at:
            if busy:
                self.next_at = now + 15
                return
            self.t0 = now

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        walk_in = (WIDTH + 10 - self.STOP_X) / 34.0
        flip = False
        if e < walk_in:
            x, pose = WIDTH + 10 - e * 34.0, int(e * 4) % 2
        elif e < walk_in + 2.6:
            x, pose = self.STOP_X, 2
        elif e < walk_in + 5.0:
            x, pose = self.STOP_X, 3
        elif e < walk_in + 5.0 + (WIDTH + 60 - self.STOP_X) / 110.0:
            k = e - walk_in - 5.0
            x, pose, flip = self.STOP_X + k * 110.0, int(k * 7) % 2, True
        else:
            self.t0 = None
            self.next_at = now + _xrng.uniform(*REINDEER_EVERY)
            return
        spr = _reindeer_sprite(night, pose)
        if flip:
            spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
        hop = 3 * abs(math.sin(e * 8)) if flip else 0
        y = _snow_line(x + 26) + 2 - (44 + 14) - hop          # hooves (y=44 in the sprite's own units) on the snow
        frame.paste(spr, (int(x), int(y)), spr)


class JackInTheBox:
    """One of the presents under the tree (the green one) springs open: the
    lid pops up, a jester bobs out on his spring, then ducks back in."""
    BOX = 1                      # which of _PRESENTS

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + _xrng.uniform(*JACK_EVERY)

    def active(self):
        return self.t0 is not None

    def _ok(self):
        return _advent() < OPENED

    def maybe_start(self, now, busy):
        if self.t0 is None and now >= self.next_at:
            if busy or not self._ok():
                self.next_at = now + (15 if busy else 600)
                return
            self.t0 = now

    def draw(self, frame, night, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e > 5.2:
            self.t0 = None
            self.next_at = now + _xrng.uniform(*JACK_EVERY)
            return
        x0, x1, h, box, rib = _PRESENTS[self.BOX]
        base = _big_base() + 1 - (self.BOX % 2) * 2
        top = base - h
        k = 0.78 if night else 1.0
        dim = lambda c: tuple(int(v * k) for v in c)
        # how far out: springs up fast, wobbles, sinks back at the end
        if e < 0.35:
            out = e / 0.35 * 1.25
        elif e < 4.4:
            out = 1.0 + 0.25 * math.exp(-(e - 0.35) * 1.6) * math.cos((e - 0.35) * 9)
        else:
            out = max(0.0, 1.0 - (e - 4.4) / 0.8)
        rise = 20 * out
        mx = (x0 + x1) / 2
        p = Pen(40, 56, ox=mx - 20, oy=top - 50, ink=(30, 20, 16) if not night else (8, 6, 6))
        if out > 0.02:
            p.box(x0 + 1, top - 0.5, x1 - 1, top + 2, dim((24, 24, 28)), line=None, r=0.3)        # the opening
            sway = 2.2 * math.sin(e * 6) * min(1.0, out)
            n = 6
            pts = [(mx + (2.2 if i % 2 else -2.2) + sway * i / n, top - rise * i / n) for i in range(n + 1)]
            p.line(pts, dim((190, 190, 196)), 0.9, it=0)                                          # the spring
            hx, hy = mx + sway, top - rise - 4
            for sg, col in ((-1, dim((200, 40, 44))), (1, dim((40, 110, 66)))):                   # jester's hat
                p.shape([(hx, hy - 3), (hx + sg * 6, hy - 9), (hx + sg * 4, hy - 2)], col, w=0.6, it=1)
                p.oval(hx + sg * 6 - 1.2, hy - 10.2, hx + sg * 6 + 1.2, hy - 7.8, dim((240, 206, 110)), w=0.4)
            p.oval(hx - 4, hy - 4, hx + 4, hy + 4, dim((248, 222, 196)), w=0.6)                    # face
            p.oval(hx - 2, hy - 1.2, hx - 0.8, hy, (30, 20, 16), line=None)
            p.oval(hx + 0.8, hy - 1.2, hx + 2, hy, (30, 20, 16), line=None)
            p.oval(hx - 0.9, hy + 0.4, hx + 0.9, hy + 2.2, dim((214, 62, 48)), line=None)
            p.shape([(hx - 5, hy + 4), (hx - 2, hy + 6), (hx, hy + 4), (hx + 2, hy + 6), (hx + 5, hy + 4)],
                    dim((240, 206, 110)), w=0.5, it=0)                                             # collar
        lid_up = min(1.0, out) * 9
        tilt = 0.9 * min(1.0, out)
        ly = top - lid_up
        p.shape([(x0 - 1, ly), (x1 + 1, ly - tilt * 3), (x1 + 1, ly - tilt * 3 + 3.5), (x0 - 1, ly + 3.5)], dim(box), w=0.6, it=0)
        p.line([(mx, ly - tilt * 1.5), (mx, ly - tilt * 1.5 + 3.5)], dim(rib), 2.4, it=0)
        spr = p.out()
        frame.paste(spr, (int(mx - 20), int(top - 50)), spr)


# ======================================================================
# How the radio uses this theme (the same four hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "christmas"
active = holiday_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "twinkle"
BOOT_TOUCH_SECONDS = 1.4


def boot_touch(decor, at, night_mode):
    """The bulbs light up one by one, left to right."""
    decor.string.light_from = at


class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.lights = TreeLights()
        self.string = HolidayString()
        self.flurry = Flurry()
        self.gust = self.flurry          # the snow flurry is Christmas's gust (the one thing over album art)
        self.train = Train()
        self.sled = Sled()
        self.reindeer = Reindeer()
        self.jack = JackInTheBox()
        self._warmed = None

    def draw(self, frame, night_mode, t, dt):
        if self._warmed != bool(night_mode):
            # draw Santa's four gallop pictures in the background now, so the
            # sleigh's first pass doesn't stutter while they're made
            self._warmed = bool(night_mode)
            threading.Thread(target=lambda n=bool(night_mode): [_get_santa_sprite(n, f) for f in range(SANTA_FRAMES)],
                             daemon=True, name="santa-warm").start()
        # (The two little trees that used to flank the logo are gone - the
        # treeline in the background does that job now, and the logo gets
        # its space back.)
        now = time.time()
        night = bool(night_mode)
        if _state.on_face:                 # the twinkles belong to the tree - not over album art
            self.lights.draw(frame, night_mode, now)
        # the ground moments (train, sled, reindeer, jack-in-the-box) take turns
        # (they belong to the snow scene, so only on the clock face - not over album art)
        ground = (self.train, self.sled, self.reindeer, self.jack)
        if _state.on_face:
            for part in ground:
                part.maybe_start(now, busy=any(o.active() for o in ground if o is not part))
            self.jack.draw(frame, night, now)
            self.reindeer.draw(frame, night, now)
            self.sled.draw(frame, night, now)
            self.train.draw(frame, night, now)
        else:
            for part in ground:
                if part.t0 is not None:
                    part.t0 = None
                    part.next_at = now + _xrng.uniform(20, 60)
        self.flurry.maybe_start(now)
        self.flurry.draw(frame, night, now)
        self.string.draw(frame, t, dt, night_mode)


def draw_pointer(poly, seg, circle):
    """This theme's skin for the fixed gauge pointer. Shapes are drawn in
    pointer space: tip at (0, 0), pointing along +x (see
    radio.face.draw_pointer_marker, which supplies poly/seg/circle).

    Candy cane in the flat, bold-outline style: one continuous centreline
    (straight shaft, then the crook) drawn as a dark outline, a white body,
    and red bands laid ALONG the same line - so the stripes follow the curve
    all the way round the crook instead of stopping at the shaft, and never
    poke out past the edges."""
    WHITE = (250, 246, 238)
    RED = (204, 38, 36)
    OUTLINE = (60, 30, 26)
    BODY_W, OUTLINE_W = 4.4, 6.2
    STRIPE = 3.0                       # length of one red band along the cane

    # centreline, sampled finely: shaft back from the tip, then the crook
    # curling round and back toward the tip on one side
    path = [(-0.6 - i * 0.5, 0.0) for i in range(28)]          # (-0.6 .. -14.1, 0)
    ccx, ccy, r = -14.1, -4.6, 4.6
    for i in range(1, 29):
        a_ = math.radians(90 + i * (235 / 28))
        path.append((ccx + r * math.cos(a_), ccy + r * math.sin(a_)))

    # cumulative length along the line, for placing the bands
    lens = [0.0]
    for (x0, y0), (x1, y1) in zip(path, path[1:]):
        lens.append(lens[-1] + math.hypot(x1 - x0, y1 - y0))

    circle(path[0][0], path[0][1], OUTLINE_W / 2, OUTLINE)
    circle(path[-1][0], path[-1][1], OUTLINE_W / 2, OUTLINE)
    seg(path, OUTLINE, OUTLINE_W)
    circle(path[0][0], path[0][1], BODY_W / 2, WHITE)
    circle(path[-1][0], path[-1][1], BODY_W / 2, WHITE)
    seg(path, WHITE, BODY_W)
    run = []
    for pt, ln in zip(path, lens):
        if int((ln + 0.8) / STRIPE) % 2 == 1:
            run.append(pt)
        elif run:
            if len(run) > 1:
                seg(run, RED, BODY_W)
            run = []
    if len(run) > 1:
        seg(run, RED, BODY_W)
