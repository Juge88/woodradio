"""Halloween: the gnarled trees and the moon, jack-o'-lanterns in the fog,
an owl on a branch across the moon, and the moments - a spider drop, bats
across the moon, a ghost that loops out from behind the big tree and sinks
into the fog, and (now and then) Snoopy peeking up from behind a pumpkin.
On Halloween night itself they come round one after another."""

from PIL import Image, ImageChops, ImageDraw, ImageFilter
import numpy as np
import os
import random
import math
import datetime
import threading
import time

from radio import state as _state
from radio.display import HEIGHT, SCALE, SH, SW, WIDTH
from radio.gfx import LOGO_HOME_WIDTH
from themes.gust import Gust
from themes.base import _theme_forced
from themes.drawkit import Pen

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

# How often each animation comes around (seconds, picked at random between the two).
# When the theme first shows up - at boot, on wake, or flipped to with the knob - the
# first one starts within a few seconds instead (see themes.kick_decor).
SPIDER_EVERY = (120, 240)         # the spider drop
BATS_EVERY = (120, 240)           # the bats across the moon
GHOST_EVERY = (150, 300)          # the ghost's loop
SNOOPY_EVERY = (300, 600)         # Snoopy peeking up from behind a pumpkin - a small surprise, not a regular
OWL_BLINK_EVERY = (3.0, 9.0)      # the owl blinks...
OWL_LOOK_EVERY = (25.0, 60.0)     # ...and now and then turns its head to look around
HALLOWEEN_NIGHT_GAP = (4.0, 10.0) # Halloween night: seconds between one moment and the next

WEB_COLOR_NIGHT = (214, 210, 196)   # pale thread - has to read against near-black
WEB_COLOR_DAY = (64, 54, 42)        # dusky thread - has to read against cream

PUMPKIN_BASE_DAY = (162, 74, 26)
PUMPKIN_BASE_NIGHT = (150, 70, 28)
PUMPKIN_GLOW = (255, 208, 96)        # yellow, not orange - has to contrast against the
                                      # shell, not just look like a lighter version of it
JACKOLANTERN_FLICKER_STEPS = 5
JACKOLANTERN_MAX_HEIGHT = 54         # matches TREE_MAX_HEIGHT's job - fits the same slot
JACK_PAD_BOTTOM = 12                 # glow margin under the pumpkin in its sprite (screen px)

BAT_COLOR_NIGHT = (8, 4, 10)      # silhouettes - they read against the moon
BAT_COLOR_DAY = (70, 52, 62)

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


def _get_jackolantern_sprite(night_mode, seed, flicker_level, px_scale=1):
    """A jack-o'-lantern in the flat, clean-outline style (like the C9 bulbs
    and the pie slice): one flat orange body with a bold outline and simple
    rib lines, a stem, and a carved face. At night the face is lit from
    inside - warm yellow cuts with light spilling onto the rind and a soft
    halo around the whole pumpkin. By day the candle's out: dark cuts, no
    glow. px_scale=2 returns it at the face's 2x drawing size."""
    key = (night_mode, seed, flicker_level, px_scale)
    cached = _jackolantern_sprite_cache.get(key)
    if cached is not None:
        return cached

    S = 4
    body_w, body_h = 40 * S, 31 * S
    pad = 12 * S
    stem_h = 8 * S
    w, h = body_w + pad * 2, body_h + pad * 2 + stem_h
    cx = w / 2.0
    body_top = pad + stem_h
    body_bot = body_top + body_h
    lit = 0.6 + 0.4 * (flicker_level / float(JACKOLANTERN_FLICKER_STEPS - 1))

    if night_mode:
        body_col, rib_col = (204, 92, 28), (150, 58, 16)
    else:
        body_col, rib_col = (228, 112, 34), (182, 78, 22)
    outline_col = (74, 30, 10)

    # body = five overlapping lobes, as one flat shape. Outlines/insets are
    # drawn as grown/shrunk copies of the shapes (much cheaper than image
    # max/min filters, which were most of this sprite's build time).
    lobes = [(-0.36, 0.30), (-0.18, 0.34), (0.0, 0.36), (0.18, 0.34), (0.36, 0.30)]

    def lobe_mask(grow):
        m = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(m)
        for fx, fw in lobes:
            lx = cx + fx * body_w
            md.ellipse([lx - fw * body_w - grow, body_top - grow, lx + fw * body_w + grow, body_bot + grow],
                       fill=255)
        return m

    body = lobe_mask(0)
    outline_mask = lobe_mask(1.1 * S)
    body_inset = lobe_mask(-1.6 * S)

    # stem
    stem_pts = [(cx - 2.6 * S, body_top + 2 * S), (cx + 2.2 * S, body_top + 2 * S),
                (cx + 4.2 * S, body_top - stem_h + 1 * S), (cx + 0.6 * S, body_top - stem_h)]
    stem = Image.new("L", (w, h), 0)
    ImageDraw.Draw(stem).polygon(stem_pts, fill=255)
    stem_outline = Image.new("L", (w, h), 0)
    ImageDraw.Draw(stem_outline).polygon(stem_pts, fill=255, outline=255, width=int(2 * S))

    # carved face (same classic layout as before: eyes, nose, jagged grin)
    shapes = []
    eye_y = body_top + body_h * 0.36
    for sign in (-1, 1):
        ex = cx + sign * body_w * 0.19
        shapes.append([(ex - 4.4 * S, eye_y + 4 * S), (ex + sign * 1.2 * S, eye_y - 4.6 * S),
                       (ex + 4.4 * S, eye_y + 4 * S)])
    nose_y = body_top + body_h * 0.53
    shapes.append([(cx - 3 * S, nose_y - 2.6 * S), (cx + 3 * S, nose_y - 2.6 * S), (cx, nose_y + 2.8 * S)])
    mouth_y = body_top + body_h * 0.66
    mw = body_w * 0.56
    top_pts = [(cx - mw / 2, mouth_y)]
    for i in range(1, 6):
        fx = i / 6
        top_pts.append((cx - mw / 2 + mw * fx, mouth_y + (3.2 * S if i % 2 else 0)))
    top_pts.append((cx + mw / 2, mouth_y))
    bot_pts = [(cx + mw * 0.42, mouth_y + 7.5 * S), (cx, mouth_y + 9.5 * S), (cx - mw * 0.42, mouth_y + 7.5 * S)]
    shapes.append(top_pts + bot_pts)

    def face_mask(grow):
        m = Image.new("L", (w, h), 0)
        md = ImageDraw.Draw(m)
        for pts in shapes:
            if grow > 0:
                md.polygon(pts, fill=255, outline=255, width=int(grow * 2))
            else:
                md.polygon(pts, fill=255)
        return ImageChops.multiply(m, body)

    feat = face_mask(0)
    feat_rim = face_mask(0.8 * S)
    feat_gap = face_mask(1.4 * S)

    layers = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    def fill(mask, col, alpha=255):
        nonlocal layers
        lay = Image.new("RGBA", (w, h), col + (0,))
        lay.putalpha(mask.point(lambda p: int(p * alpha / 255)))
        layers = Image.alpha_composite(layers, lay)

    if night_mode:
        halo = body.filter(ImageFilter.GaussianBlur(7 * S))
        fill(halo, (255, 150, 60), int(120 * lit))
    fill(stem_outline, outline_col)
    fill(stem, (108, 122, 52))
    fill(outline_mask, outline_col)
    fill(body, body_col)
    # rib lines: the inner lobe edges, kept inside the body
    ribs = Image.new("L", (w, h), 0)
    rd = ImageDraw.Draw(ribs)
    for fx, fw in lobes[1:4]:
        lx = cx + fx * body_w
        rd.ellipse([lx - fw * body_w * 0.62, body_top + 1.5 * S, lx + fw * body_w * 0.62, body_bot - 1.5 * S],
                   outline=255, width=int(1.2 * S))
    ribs = ImageChops.multiply(ribs, body_inset)
    ribs = ImageChops.subtract(ribs, feat_gap)
    fill(ribs, rib_col, 200)
    if night_mode:
        spill = feat_gap.filter(ImageFilter.GaussianBlur(3.2 * S))
        fill(ImageChops.multiply(spill, body), (255, 196, 90), int(170 * lit))
        fill(feat_rim, (122, 44, 10))
        fill(feat, tuple(min(255, int(c * (0.82 + 0.18 * lit))) for c in PUMPKIN_GLOW))
    else:
        fill(feat_rim, outline_col)
        fill(feat, (64, 26, 8))

    sprite = layers.convert("RGBa").reduce(S // px_scale).convert("RGBA")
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


class SpiderDrop:
    """Drops from the web on a single thread, hangs a moment, climbs back
    up. Kept shallow on purpose - see the note at the top of this section
    on why a tall drop is more expensive than it looks."""

    DROP_DEPTH = 72
    ANCHOR_X = 112          # hangs from a limb of the big tree, just past the moon
    ANCHOR_Y = 22

    def __init__(self):
        self.state = "idle"
        self.y = 0.0
        self.next_at = time.time() + random.uniform(*SPIDER_EVERY)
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
                self.next_at = time.time() + random.uniform(*SPIDER_EVERY)

    def active(self):
        return self.state != "idle"

    def draw(self, canvas, night_mode, t):
        if not self.active():
            return
        d = ImageDraw.Draw(canvas)
        col = WEB_COLOR_NIGHT if night_mode else WEB_COLOR_DAY
        x = self.ANCHOR_X + 3 * math.sin(t * 2.2)
        top_y = self.ANCHOR_Y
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
        self.next_at = time.time() + random.uniform(*BATS_EVERY)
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
            self.next_at = time.time() + random.uniform(*BATS_EVERY)

    def draw(self, canvas, night_mode, t):
        if not self.active:
            return
        for i in range(self.COUNT):
            p = self.progress - self.lags[i]
            if p < -0.2 or p > 1.2:
                continue
            # up and across the moon: a curve from behind the big tree,
            # through the moon, out over the top of the clock
            (x0, y0), (x1, y1), (x2, y2) = BAT_PATH
            q = 1.0 - p
            x = q * q * x0 + 2 * q * p * x1 + p * p * x2
            y = q * q * y0 + 2 * q * p * y1 + p * p * y2
            y += self.offsets[i] * 0.6 + 7 * math.sin(t * 2.6 + self.phases[i])
            wing_up = int(t * 9 + i) % 2 == 0
            bat = _get_bat_sprite(night_mode, wing_up)
            canvas.paste(bat, (int(x - bat.width / 2), int(y - bat.height / 2)), bat)


# ======================================================================
# The Halloween look (Phase 3): purple-black with pumpkin-orange digits at
# night, parchment by day, and a bold scene behind the gauge - a gnarled
# tree arching over a full moon on the left, a smaller one on the right, a
# crooked fence and jack-o'-lanterns sitting in the corners. The moon is
# what the bats fly across.
# ======================================================================
LOOK = {
    "night": dict(bg=(13, 8, 19), glow=(46, 26, 50), text=(255, 150, 54), dim=(214, 136, 78)),
    "day": dict(bg=(229, 216, 192), glow=(246, 238, 218), text=(36, 24, 30), dim=(98, 72, 60),
                logo=(196, 88, 30)),
}
_SCENE_COLORS = {
    True: dict(sil=(7, 3, 10), ground=(10, 5, 14), fence=(9, 4, 12), moon=(238, 224, 186)),
    False: dict(sil=(180, 164, 166), ground=(172, 156, 160), fence=(176, 160, 162), moon=None),
}
MOON = (66, 74, 34)                                  # centre x, y, radius (screen px)
BAT_PATH = ((-25, 138), (78, 62), (252, -34))        # start, bend, end (screen px)
OWL = (68, 79)                                       # where the owl's feet grip the branch across the moon (screen px)
JACKS = ((58, 1.0), (112, 0.72), (402, 0.72), (440, 1.0))   # the jack-o'-lanterns in the scene: x, size
SNOOPY_JACK = 3                                      # Snoopy peeks up from behind this one (the big one on the right)


def _ground_y2(xf):
    """The ground line in the scene (2x px) at a fraction of the width."""
    return SH - (10 + 18 * abs(xf - 0.5) * 2) * SCALE


def _owl(d, col):
    """The owl's silhouette, sitting on the branch across the moon (2x px).
    Its eyes are drawn live by the Decor, so they can blink and look around."""
    S = SCALE
    x, y = OWL

    def E(x0, y0, x1, y1):
        d.ellipse([(x + x0) * S, (y + y0) * S, (x + x1) * S, (y + y1) * S], fill=col)

    def P(pts):
        d.polygon([((x + a) * S, (y + b) * S) for a, b in pts], fill=col)

    P([(-2.6, -1), (2.6, -1), (1.6, 5.5), (-1.6, 5.5)])            # tail feathers, hanging below the branch
    E(-6.6, -15.5, 6.6, 0.8)                                       # body
    E(-6.2, -21.5, 6.2, -9.5)                                      # head
    for sg in (-1, 1):                                             # ear tufts
        P([(sg * 2.2, -20.2), (sg * 5.8, -20.8), (sg * 7.0, -26.0)])
    for sg in (-1, 1):                                             # feet curled over the branch
        E(sg * 2.6 - 1.5, -1.2, sg * 2.6 + 1.5, 1.6)


def _branch(d, x, y, ang, length, width, depth, rng, col, inside):
    """Gnarled branch: a slightly wandering line that forks as it thins.
    Thick limbs bend back toward 'up' at the edge of their patch of sky;
    thin twigs just stop, which leaves a natural ragged edge."""
    pts = [(x, y)]
    steps = 5
    a = ang
    for _ in range(steps):
        a += rng.uniform(-0.18, 0.18)
        tries = 4 if width >= 4 * SCALE else 1
        nxt = None
        for _try in range(tries):
            nx = x + math.cos(a) * length / steps
            ny = y + math.sin(a) * length / steps
            if inside(nx, ny):
                nxt = (nx, ny)
                break
            a += (-math.pi / 2 - a) * 0.45
        if nxt is None:
            break
        x, y = nxt
        pts.append((x, y))
    if len(pts) < 2:
        return
    d.line(pts, fill=col, width=max(1, int(width)), joint="curve")
    for px, py in pts[1:]:
        r = width / 2
        d.ellipse([px - r, py - r, px + r, py + r], fill=col)
    if depth <= 0 or width < 1.3 * SCALE:
        return
    n = 2 if rng.random() < 0.65 else 3
    for i in range(n):
        spread = rng.uniform(0.28, 0.7) * (1 if i % 2 == 0 else -1)
        _branch(d, x, y, a + spread, length * rng.uniform(0.66, 0.80), width * 0.66,
                depth - 1, rng, col, inside)


def scene(night_mode):
    """2x-size background layer: moon, trees, fence, ground, jack-o'-lanterns."""
    c = _SCENE_COLORS[bool(night_mode)]
    S = SCALE
    lay = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    if c["moon"]:
        mx, my, mr = MOON[0] * S, MOON[1] * S, MOON[2] * S
        # glow built on a small tile around the moon (blurring the whole
        # screen-size layer for it was the slowest step of the whole scene)
        half = int(mr * 3.4)
        glow = Image.new("L", (half * 2, half * 2), 0)
        ImageDraw.Draw(glow).ellipse([half - mr * 1.9, half - mr * 1.9, half + mr * 1.9, half + mr * 1.9], fill=70)
        glow = glow.filter(ImageFilter.GaussianBlur(mr * 0.6))
        gl = Image.new("RGBA", glow.size, c["moon"] + (0,))
        gl.putalpha(glow)
        lay.alpha_composite(gl, (int(mx - half), int(my - half)) if mx - half >= 0 and my - half >= 0 else (0, 0),
                            (0, 0) if mx - half >= 0 and my - half >= 0 else (int(half - mx), int(half - my)))
        d = ImageDraw.Draw(lay)
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=c["moon"] + (255,))
        crater = tuple(int(v * 0.9) for v in c["moon"]) + (255,)
        for dx, dy, r in ((-10, -8, 7), (9, 6, 5), (-3, 14, 4)):
            d.ellipse([mx + (dx - r) * S, my + (dy - r) * S, mx + (dx + r) * S, my + (dy + r) * S], fill=crater)
    d = ImageDraw.Draw(lay)
    col = c["sil"] + (255,)
    # the big tree owns the left column plus the strip above the clock
    left = lambda x, y: (x <= 124 * S and y >= 6 * S) or (6 * S <= y <= 50 * S and x <= 236 * S)
    _branch(d, 34 * S, SH + 4 * S, -math.pi / 2 + 0.22, 300 * S * 0.34, 15 * S, 8,
            random.Random(29), col, left)
    right = lambda x, y: 362 * S <= x <= SW + 40 * S and y >= 60 * S
    _branch(d, 452 * S, SH + 4 * S, -math.pi / 2 - 0.22, 200 * S * 0.34, 10 * S, 5,
            random.Random(8), col, right)
    _owl(d, col)

    def ground_y(xf):
        return SH - (10 + 18 * abs(xf - 0.5) * 2) * S

    pts = [(i / 59 * SW, ground_y(i / 59)) for i in range(60)]
    d.polygon(pts + [(SW, SH), (0, SH)], fill=c["ground"] + (255,))
    fc = c["fence"] + (255,)
    for x0, x1 in ((96, 176), (310, 382)):
        xs = list(range(x0, x1, 12))
        rng = random.Random(x0)
        tops = []
        for x in xs:
            base = ground_y(x * S / SW) + 3 * S
            ht = rng.uniform(15, 20) * S
            tilt = rng.uniform(-3, 3) * S
            pw = 4.2 * S
            d.polygon([(x * S - pw / 2, base), (x * S + pw / 2, base), (x * S + pw / 2 + tilt, base - ht),
                       (x * S + tilt, base - ht - 3 * S), (x * S - pw / 2 + tilt, base - ht)], fill=fc)
            tops.append((x * S + tilt, base - ht * 0.72))
        d.line([(xs[0] * S - 6 * S, tops[0][1] + 2 * S), (xs[-1] * S + 6 * S, tops[-1][1])],
               fill=fc, width=int(3 * S))
    # fog first, so the pumpkins stand IN it rather than vanishing under it
    lay = Image.alpha_composite(lay, _fog_layer(night_mode, ground_y, 55, 0.42 if night_mode else 0.60))
    top_level = JACKOLANTERN_FLICKER_STEPS - 1
    big = _get_jackolantern_sprite(night_mode, 3, top_level, px_scale=2)
    small = big.resize((int(big.width * 0.72), int(big.height * 0.72)), Image.LANCZOS)
    for jx, k in JACKS:
        im = big if k == 1.0 else small
        # the sprite has 12px of glow margin under the pumpkin; sit the body
        # itself a couple of pixels INTO the ground so it doesn't float
        base = ground_y(jx * S / SW) + (JACK_PAD_BOTTOM * k + 2.5) * S
        lay.alpha_composite(im, (int(jx * S - im.width / 2), int(base - im.height)))
    # a thin wisp across their bases, so they sit down in the mist
    return Image.alpha_composite(lay, _fog_layer(night_mode, ground_y, 7, 0.22 if night_mode else 0.30))


def _fog_layer(night_mode, ground_y, height, peak):
    """Low fog hugging the ground: thickest at the ground line, thinning out
    `height` px up, broken into soft lumps so it reads as drifting mist rather
    than a gradient. Part of the static background (behind the gauge), so it
    costs nothing per frame. Lilac-grey at night, white morning mist by day."""
    S = SCALE
    colour = (140, 118, 156) if night_mode else (252, 250, 246)
    top = max(0, int(SH - (28 + height + 4) * S))      # nothing above this is foggy
    yy, xx = np.mgrid[top:SH, 0:SW].astype(np.float32)
    gy = SH - (10 + 18 * np.abs(xx / SW - 0.5) * 2) * S
    above = (gy - yy) / (height * S)
    a = np.clip(1.0 - above, 0.0, 1.0) ** 1.7
    rng = np.random.RandomState(5)
    # soft noise made small and smoothed there, then scaled up - same look
    # as blurring at full size for a fraction of the cost
    small = (SW // 8, SH // 8)
    lumps = Image.fromarray((rng.rand(5, 14) * 255).astype(np.uint8), mode="L")
    lumps = lumps.resize(small, Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.3)).resize((SW, SH), Image.BICUBIC)
    wisps = Image.fromarray((rng.rand(12, 6) * 255).astype(np.uint8), mode="L")
    wisps = wisps.resize(small, Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.8)).resize((SW, SH), Image.BICUBIC)
    n = (np.asarray(lumps, dtype=np.float32)[top:] * 0.6 + np.asarray(wisps, dtype=np.float32)[top:] * 0.4) / 255.0
    a *= np.clip(0.35 + 0.95 * n, 0.0, 1.0)
    alpha = np.zeros((SH, SW), dtype=np.uint8)
    alpha[top:] = (np.clip(a * peak, 0, 1) * 255).astype(np.uint8)
    fog = Image.new("RGBA", (SW, SH), colour + (0,))
    fog.putalpha(Image.fromarray(alpha, mode="L"))
    return fog


# ======================================================================
# The newer moments: the candles flicker, the owl, the ghost, and Snoopy.
# Same rules as everything above - sprites made once and cached, and only
# small parts of the screen touched each frame.
# ======================================================================
_cache = {}
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "halloween_assets")


def _aligned_2x(img_2x, x2, y2):
    """A 2x-scale image placed at (x2, y2) in the scene, brought down to screen
    pixels exactly the way the face does it - returns (screen image, screen box)."""
    ex, ey = x2 - x2 % 2, y2 - y2 % 2
    w = img_2x.width + (x2 - ex)
    h = img_2x.height + (y2 - ey)
    w += w % 2
    h += h % 2
    canvas = Image.new(img_2x.mode, (w, h), 0)
    canvas.paste(img_2x, (x2 - ex, y2 - ey))
    small = canvas.reduce(SCALE)
    return small, (ex // 2, ey // 2, ex // 2 + small.width, ey // 2 + small.height)


def _jack_layout(night_mode):
    """For each pumpkin in the scene: (x2, y2, day sprite, night sprite) at 2x."""
    key = ("layout", bool(night_mode))
    if key in _cache:
        return _cache[key]
    S = SCALE
    top = JACKOLANTERN_FLICKER_STEPS - 1
    out = []
    for jx, k in JACKS:
        sprites = []
        for night in (False, True):
            im = _get_jackolantern_sprite(night, 3, top, px_scale=2)
            if k != 1.0:
                im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
            sprites.append(im)
        im = sprites[1] if night_mode else sprites[0]
        base = _ground_y2(jx * S / SW) + (JACK_PAD_BOTTOM * k + 2.5) * S
        out.append((int(jx * S - im.width / 2), int(base - im.height), sprites[0], sprites[1]))
    _cache[key] = out
    return out


def _lum_over_black(rgba):
    a = np.asarray(rgba, dtype=np.float32)
    return (a[..., 0] * 0.3 + a[..., 1] * 0.59 + a[..., 2] * 0.11) * (a[..., 3] / 255.0)


CANDLE_DIPS = (0.0, 0.14, 0.27, 0.40)       # how far a candle can gutter (the lit parts dim by this much)


def _candle_factors():
    """Per pumpkin: (screen box, [RGB multiply image per dip]). The dimming only
    touches what the candle lights - the carved face, the light spilling onto the
    rind and the glow around it - worked out as the difference between the lit
    (night) pumpkin and the unlit (day) one."""
    if "candles" in _cache:
        return _cache["candles"]
    out = []
    for x2, y2, day, night in _jack_layout(True):
        light = np.clip(_lum_over_black(night) - _lum_over_black(day), 0, None)
        light /= max(1.0, float(light.max()))
        m2 = Image.fromarray((light * 255).astype(np.uint8), "L")
        m, box = _aligned_2x(m2, x2, y2)
        mf = np.asarray(m, dtype=np.float32) / 255.0
        facs = [None]
        for dip in CANDLE_DIPS[1:]:
            # a lower flame is a deeper orange, not a duller yellow: green and
            # blue drop away faster than red
            chans = [Image.fromarray((255 * (1.0 - dip * w * mf)).clip(0, 255).astype(np.uint8), "L")
                     for w in (0.45, 1.0, 1.25)]
            facs.append(Image.merge("RGB", chans))
        out.append((box, facs))
    _cache["candles"] = out
    return out


class PumpkinCandles:
    """Every jack-o'-lantern's candle flickers on its own at night - mostly
    steady with small dips, now and then a deeper gutter. (Not a timed
    'moment': it never asks the screen to run faster.)"""

    def __init__(self):
        self.level = [0] * len(JACKS)
        self.change_at = [0.0] * len(JACKS)
        self.rng = random.Random()

    def draw(self, frame, night_mode, now):
        if not night_mode:
            return
        for i, (box, facs) in enumerate(_candle_factors()):
            if now >= self.change_at[i]:
                r = self.rng.random()
                self.level[i] = 0 if r < 0.45 else 1 if r < 0.78 else 2 if r < 0.94 else 3
                self.change_at[i] = now + self.rng.uniform(0.12, 0.55)
            lvl = self.level[i]
            if lvl:
                frame.paste(ImageChops.multiply(frame.crop(box), facs[lvl]), box)


def _fog_mask(night_mode):
    """How thick the ground fog is in front of anything at each pixel (0..1,
    screen px) - so the ghost and Snoopy sit IN the mist, not on top of it."""
    key = ("fog", bool(night_mode))
    if key in _cache:
        return _cache[key]
    a1 = np.asarray(_fog_layer(night_mode, None, 55, 0.42 if night_mode else 0.60).split()[3], dtype=np.float32) / 255
    a2 = np.asarray(_fog_layer(night_mode, None, 7, 0.22 if night_mode else 0.30).split()[3], dtype=np.float32) / 255
    a = 1.0 - (1.0 - a1) * (1.0 - a2)
    small = np.asarray(Image.fromarray((a * 255).astype(np.uint8), "L").reduce(SCALE), dtype=np.float32) / 255
    _cache[key] = small
    return small


def _behind(frame, before, box, extra=None, fog=None, fog_strength=1.8):
    """Put back the parts of `before` (the frame under `box` before something
    was drawn there) that sit in front of it: the fog, and `extra` (a 0..1
    mask, e.g. a pumpkin's shape)."""
    x0, y0, x1, y1 = box
    x0c, y0c, x1c, y1c = max(0, x0), max(0, y0), min(WIDTH, x1), min(HEIGHT, y1)
    if x1c <= x0c or y1c <= y0c:
        return
    m = np.zeros((y1c - y0c, x1c - x0c), dtype=np.float32)
    if fog is not None:
        m = np.maximum(m, np.clip(fog[y0c:y1c, x0c:x1c] * fog_strength, 0, 1))
    if extra is not None:
        m = np.maximum(m, extra[y0c - y0:y1c - y0, x0c - x0:x1c - x0])
    if m.max() <= 0.01:
        return
    mask = Image.fromarray((m * 255).astype(np.uint8), "L")
    frame.paste(before.crop((x0c - x0, y0c - y0, x1c - x0, y1c - y0)), (x0c, y0c), mask)


# --- the owl -------------------------------------------------------------

def _owl_eye(night_mode):
    key = ("owl_eye", bool(night_mode))
    if key in _cache:
        return _cache[key]
    p = Pen(9, 9)
    if night_mode:
        p.glow(4.5, 4.5, 3.0, (255, 170, 60), 120)
        p.oval(3.0, 3.0, 6.0, 6.0, (255, 206, 92), line=None)
        p.oval(4.1, 4.1, 4.9, 4.9, (40, 20, 10), line=None)
    else:
        p.oval(3.3, 3.3, 5.7, 5.7, (120, 100, 106), line=None)
    _cache[key] = p.out()
    return _cache[key]


class Owl:
    """The owl on the branch across the moon: blinks every few seconds and now
    and then turns its head to look one way, then the other."""

    def __init__(self):
        now = time.time()
        self.rng = random.Random()
        self.blink_at = now + self.rng.uniform(*OWL_BLINK_EVERY)
        self.blink_until = 0.0
        self.next_at = now + self.rng.uniform(*OWL_LOOK_EVERY)     # the next look-around
        self.look = []                                              # [(until, dx)]

    def active(self):
        return time.time() < self.blink_until

    def draw(self, frame, night_mode, now):
        if now >= self.blink_at:
            self.blink_until = now + 0.15
            # a quick double blink now and then
            self.blink_at = now + (0.32 if self.rng.random() < 0.2 else self.rng.uniform(*OWL_BLINK_EVERY))
        if now >= self.next_at:
            first = self.rng.choice((-1, 1))
            t = now
            self.look = []
            for dx, hold in ((first, self.rng.uniform(1.2, 2.0)), (-first, self.rng.uniform(1.0, 1.8))):
                t += hold
                self.look.append((t, dx * 1.6))
            self.next_at = t + self.rng.uniform(*OWL_LOOK_EVERY)
        if now < self.blink_until:
            return                                    # eyes shut: just the silhouette
        dx = 0.0
        for until, d in self.look:
            if now < until:
                dx = d
                break
        eye = _owl_eye(night_mode)
        for sg in (-1, 1):
            ex = OWL[0] + sg * 2.6 + dx
            ey = OWL[1] - 15.4
            frame.paste(eye, (int(round(ex - eye.width / 2)), int(round(ey - eye.height / 2))), eye)


# --- the ghost -----------------------------------------------------------
GHOST_W, GHOST_H = 32, 38
GHOST_PAD = 8                     # room around it for its faint glow
GHOST_SCALE = 1.25                # drawn in 32x38 units, shown a quarter bigger


def _ghost_sprite(night_mode, step, fade):
    """A little sheet ghost, flat with a clean outline, a bit see-through.
    step = which way its hem is rippling (0-2); fade = 0..10 (tenths)."""
    key = ("ghost", bool(night_mode), step, fade)
    if key in _cache:
        return _cache[key]
    base_key = ("ghost", bool(night_mode), step, 10)
    if base_key not in _cache:
        ink = (92, 74, 110) if night_mode else (58, 40, 64)
        body = (244, 240, 248) if night_mode else (250, 248, 244)
        p = Pen(GHOST_W + 2 * GHOST_PAD, GHOST_H + 2 * GHOST_PAD, -GHOST_PAD, -GHOST_PAD, ink=ink)
        cx = GHOST_W / 2
        if night_mode:
            p.glow(cx, 19, 13, (200, 190, 232), 60)
        for sg in (-1, 1):                                   # little arms, out to the sides
            p.shape([(cx + sg * 8, 16), (cx + sg * 14.5, 13.5), (cx + sg * 15, 17.5), (cx + sg * 9, 21)], body, it=2)
        pts = []
        for i in range(0, 181, 12):                          # round head
            a = math.radians(180 + i)
            pts.append((cx + 10 * math.cos(a), 14 + 11 * math.sin(a)))
        pts.append((cx + 11.5, 25))
        for j in range(9):                                   # the hem, rippling
            x = cx + 11.5 - j * 23.0 / 8
            y = 31.5 + 2.6 * math.sin(j * math.pi / 2 + step * 2 * math.pi / 3)
            pts.append((x, y))
        pts.append((cx - 11.5, 25))
        p.shape(pts, body, it=2)
        eye = (40, 28, 52)
        p.oval(cx - 5.4, 10.5, cx - 2.0, 15.5, eye, line=None)
        p.oval(cx + 2.0, 10.5, cx + 5.4, 15.5, eye, line=None)
        p.oval(cx - 1.5, 17.8, cx + 1.5, 21.4, eye, line=None)
        im = p.out(scale=GHOST_SCALE)
        a = np.asarray(im.split()[3], dtype=np.float32) * (0.80 if night_mode else 0.88)
        im.putalpha(Image.fromarray(a.astype(np.uint8), "L"))
        _cache[base_key] = im
    im = _cache[base_key]
    if fade < 10:
        im = im.copy()
        a = np.asarray(im.split()[3], dtype=np.float32) * (fade / 10.0)
        im.putalpha(Image.fromarray(a.astype(np.uint8), "L"))
    _cache[key] = im
    return im


class Ghost:
    """Drifts out from behind the big tree, swoops round in a loop under the
    moon, then sinks down into the ground fog and is gone."""
    LOOP = 7.5
    SINK = 2.8

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + random.uniform(*GHOST_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and not other_active:
            self.t0 = now

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        e = now - self.t0
        if e < self.LOOP:
            s_ = e / self.LOOP
            x = 24 + 141 * s_ + 46 * math.sin(2 * math.pi * s_)
            y = 178 + 40 * math.cos(2 * math.pi * s_) + 2.5 * math.sin(e * 3.1)
            fade = min(1.0, e / 1.3)                              # coming out from behind the trunk
        elif e < self.LOOP + self.SINK:
            u = (e - self.LOOP) / self.SINK
            x = 165 + 4 * u
            y = 218 + 80 * u ** 1.4
            fade = max(0.0, 1.0 - u ** 1.3)
        else:
            self.t0 = None
            self.next_at = now + random.uniform(*GHOST_EVERY)
            return
        spr = _ghost_sprite(night_mode, int(now * 5) % 3, int(round(fade * 10)))
        x0, y0 = int(round(x - spr.width / 2)), int(round(y - spr.height / 2))
        box = (x0, y0, x0 + spr.width, y0 + spr.height)
        before = frame.crop(box)
        frame.paste(spr, (x0, y0), spr)
        _behind(frame, before, box, fog=_fog_mask(night_mode))


# --- Snoopy ----------------------------------------------------------------
SNOOPY_H = 46                     # how tall he is on the screen (px)


def _snoopy_sprite(night_mode):
    """Kevin's Snoopy picture, sized to the pumpkins and given the scene's light:
    moonlit at night with the jack-o'-lantern's warm glow on him from below,
    a touch of warm daylight by day. Nothing about him is redrawn."""
    key = ("snoopy", bool(night_mode))
    if key in _cache:
        return _cache[key]
    path = os.path.join(ASSETS, "snoopy.png")
    try:
        with Image.open(path) as src:
            im = src.convert("RGBA")
    except Exception:
        _cache[key] = None
        return None
    w = max(1, round(im.width * SNOOPY_H / im.height))
    im = im.resize((w, SNOOPY_H), Image.LANCZOS)
    a = np.asarray(im, dtype=np.float32)
    rgb = a[..., :3]
    if night_mode:
        rgb = rgb * np.array([0.84, 0.79, 0.86], dtype=np.float32)        # moonlight
        fy = np.linspace(0, 1, im.height, dtype=np.float32)[:, None]
        warm = np.clip((fy - 0.35) / 0.65, 0, 1) ** 1.4 * 0.55            # candle light from the pumpkin in front
        rgb = rgb * (1 - warm[..., None]) + rgb * np.array([1.06, 0.74, 0.44], dtype=np.float32) * warm[..., None]
    else:
        rgb = rgb * np.array([1.0, 0.97, 0.91], dtype=np.float32)
    a[..., :3] = rgb.clip(0, 255)
    out = Image.fromarray(a.astype(np.uint8), "RGBA")
    _cache[key] = out
    return out


def _snoopy_stage(night_mode):
    """Where he comes up: (pumpkin's screen box, its shape as a 0..1 mask with
    the top lip cleared so his paws can rest on it, the rim row, the row
    below which the ground hides him)."""
    key = ("snoopy_stage", bool(night_mode))
    if key in _cache:
        return _cache[key]
    x2, y2, day, night = _jack_layout(night_mode)[SNOOPY_JACK]
    sil, box = _aligned_2x(day.split()[3], x2, y2)
    m = np.asarray(sil, dtype=np.float32) / 255.0
    widths = (m > 0.5).sum(axis=1)
    rim = int(np.flatnonzero(widths > widths.max() * 0.5)[0])
    bottom = int(np.flatnonzero(widths > 0)[-1])
    occ = m.copy()
    occ[max(0, rim - 1):rim + 3, :] = np.where(widths[max(0, rim - 1):rim + 3, None] > widths.max() * 0.3, 0.0,
                                               occ[max(0, rim - 1):rim + 3, :])
    _cache[key] = (box, occ, box[1] + rim, box[1] + bottom - 3)
    return _cache[key]


def _ease_out_back(u, k=1.3):
    u -= 1.0
    return 1.0 + (k + 1) * u ** 3 + k * u ** 2


class SnoopyPeek:
    """Snoopy comes up from behind the big pumpkin on the right, rests his
    paws on top of it for a few seconds, and drops back out of sight."""
    RISE, HOLD, SINK = 1.0, 3.8, 0.8

    def __init__(self):
        self.t0 = None
        self.next_at = time.time() + random.uniform(*SNOOPY_EVERY)

    def active(self):
        return self.t0 is not None

    def maybe_start(self, now, other_active=False):
        if self.t0 is None and now >= self.next_at and not other_active:
            self.t0 = now

    def draw(self, frame, night_mode, now):
        if self.t0 is None:
            return
        spr = _snoopy_sprite(night_mode)
        e = now - self.t0
        total = self.RISE + self.HOLD + self.SINK
        if spr is None or e > total:
            self.t0 = None
            self.next_at = now + random.uniform(*SNOOPY_EVERY)
            return
        if e < self.RISE:
            up = _ease_out_back(e / self.RISE)
        elif e < self.RISE + self.HOLD:
            up = 1.0
        else:
            u = (e - self.RISE - self.HOLD) / self.SINK
            up = 1.0 - u * u
        (bx0, by0, bx1, by1), occ, rim_y, ground_y = _snoopy_stage(night_mode)
        rest_bottom = rim_y + 3                       # paws on the rim
        hidden_bottom = rim_y + 2 + spr.height        # head just under the rim
        bottom = hidden_bottom + (rest_bottom - hidden_bottom) * up
        cx = (bx0 + bx1) / 2.0
        x0 = int(round(cx - spr.width / 2))
        y0 = int(round(bottom - spr.height))
        keep = int(ground_y - y0)                     # nothing below the ground line
        if keep <= 0:
            return
        part = spr.crop((0, 0, spr.width, min(spr.height, keep)))
        box = (min(x0, bx0), min(y0, by0), max(x0 + part.width, bx1), max(y0 + part.height, by1))
        before = frame.crop(box)
        frame.paste(part, (x0, y0), part)
        extra = np.zeros((box[3] - box[1], box[2] - box[0]), dtype=np.float32)
        ox, oy = bx0 - box[0], by0 - box[1]
        extra[oy:oy + occ.shape[0], ox:ox + occ.shape[1]] = occ
        _behind(frame, before, box, extra=extra, fog=_fog_mask(night_mode), fog_strength=1.2)


def _halloween_night(night_mode):
    """Halloween itself, after dark: the moments come round one after another."""
    today = datetime.date.today()
    return bool(night_mode) and today.month == 10 and today.day == 31


# ======================================================================
# How the radio uses this theme (the same four hooks in every theme file -
# see themes/__init__.py).
# ======================================================================
NAME = "halloween"
active = spooky_active


# ---------------------------------------------------------------------------
# Boot: how the dial lamp comes on (see radio.sequences.LAMP_STYLES) and the
# one small thing this theme does as it does. boot_touch() only schedules the
# theme's own animation to start at `at`; the main loop carries it on after.
# ---------------------------------------------------------------------------
LAMP = "eerie"
BOOT_TOUCH_SECONDS = 1.2


def boot_touch(decor, at, night_mode):
    """The bats take off across the moon."""
    decor.bats.next_at = at


def _running(part):
    a = getattr(part, "active", None)
    return a() if callable(a) else bool(a)



def _offstage(frame):
    """Where a scene-only piece draws while album art is showing: a hidden
    scratch picture - so a moment that's already running still plays out and
    finishes on time, it just isn't seen over the art."""
    global _OFFSTAGE
    if _state.on_face:
        return frame
    if _OFFSTAGE is None or _OFFSTAGE.size != frame.size:
        _OFFSTAGE = Image.new("RGB", frame.size)
    return _OFFSTAGE


_OFFSTAGE = None


class Decor:
    """This theme's running animations, drawn over the face every frame."""

    def __init__(self):
        self.gust = Gust([("maple", (200, 86, 30)), ("maple", (120, 60, 140)), ("oak", (120, 72, 40)), ("oak", (200, 86, 30)), ("candycorn", None), ("candycorn", None)])      # blows across the screen - and the one thing over album art
        self.candles = PumpkinCandles()
        self.owl = Owl()
        self.snoopy = SnoopyPeek()
        self.ghost = Ghost()
        self.spider = SpiderDrop()
        self.bats = BatFlock()
        self.last_running = None      # Halloween night: the moment that just finished
        self.lined_up = False
        self.warmed = False

    def _warm_up(self, night_mode):
        """Make the new pieces' pictures in the background the first time the
        theme shows, so the first ghost or Snoopy doesn't hitch while they're made."""
        def run():
            try:
                _candle_factors()
                _fog_mask(night_mode)
                _snoopy_stage(night_mode)
                _snoopy_sprite(night_mode)
                for step in range(3):
                    _ghost_sprite(night_mode, step, 10)
                _fog_mask(not night_mode)
            except Exception as e:
                print(f"Halloween warm-up: {e}")
        threading.Thread(target=run, daemon=True, name="halloween-warm").start()

    def _moments(self):
        return (self.spider, self.bats, self.ghost, self.snoopy)

    def draw(self, frame, night_mode, t, dt):
        # (The corner webs and the jack-o'-lanterns beside the logo are gone:
        # the tree took the top corner - the web sat on top of ON AIR - and
        # the jack-o'-lanterns live in the scene now, behind the gauge.)
        now_ts = time.time()
        if not self.warmed:
            self.warmed = True
            self._warm_up(night_mode)
        moments = self._moments()
        current = next((m for m in moments if _running(m)), None)
        if _halloween_night(night_mode):
            # Halloween night: one moment after another, a few seconds apart,
            # in a shuffled order (never the same one twice in a row)
            if current is None and (self.last_running is not None or not self.lined_up):
                order = [m for m in moments if m is not self.last_running]
                random.shuffle(order)
                if self.last_running is not None:
                    order.append(self.last_running)
                at = now_ts + random.uniform(*HALLOWEEN_NIGHT_GAP)
                for k, m in enumerate(order):
                    m.next_at = at + k * 0.5
                self.lined_up = True
        else:
            self.lined_up = False
        self.last_running = current if current is not None else (None if self.lined_up else self.last_running)

        # only one of the moments at a time - a ghost through a bat flock
        # would look like a mistake, not two moments
        # (whichever has been waiting longest goes first, so the spider and
        # bats - which come round often - can't crowd out the ghost and Snoopy)
        if current is None:
            due = [m for m in moments if now_ts >= m.next_at]
            if not _state.on_face:            # over album art only the ghost and the bats (they fly)
                due = [m for m in due if m is self.ghost or m is self.bats]
            if due:
                min(due, key=lambda m: m.next_at).maybe_start(now_ts)

        # the pumpkins' candles, the owl, Snoopy and the spider belong to the
        # scene (they'd hang in mid-air over album art); the ghost and the bats
        # fly, so they carry over to the playing screen
        scene = _offstage(frame)              # (the scene's own pieces: hidden over album art)
        for part, target in ((self.candles, scene), (self.owl, scene), (self.snoopy, scene), (self.ghost, frame)):
            try:
                part.draw(target, night_mode, now_ts)
            except Exception as e:
                print(f"Halloween {type(part).__name__}: {e}")

        self.spider.step(dt)
        self.spider.draw(scene, night_mode, t)
        self.bats.step(dt)
        self.bats.draw(frame, night_mode, t)
        self.gust.maybe_start(now_ts)
        self.gust.draw(frame, night_mode, now_ts)


def draw_pointer(poly, seg, circle):
    """This theme's skin for the fixed gauge pointer. Shapes are drawn in
    pointer space: tip at (0, 0), pointing along +x (see
    radio.face.draw_pointer_marker, which supplies poly/seg/circle).

    A little ghost, flat with a clean outline: round head away from the
    scale, wavy hem touching it. On the temperature gauge (pointing down)
    it floats upright over the numbers."""
    BODY = (246, 242, 236)
    OUTLINE = (58, 40, 64)
    EYES = (40, 24, 46)
    hx, r = -13.0, 6.4                              # head centre + radius
    shape = []
    for i in range(19):                             # the back of the head
        a = math.radians(90 + i * 10)
        shape.append((hx + r * math.cos(a), r * math.sin(a)))
    # sides down to the wavy hem at the tip
    shape += [(-2.0, -r), (1.2, -4.6), (-0.6, -2.4), (1.4, 0.0), (-0.6, 2.4), (1.2, 4.6), (-2.0, r)]
    seg(shape + [shape[0]], OUTLINE, 2.2)
    poly(shape, BODY)
    circle(hx + 0.4, -2.3, 1.35, EYES)
    circle(hx + 0.4, 2.3, 1.35, EYES)
    circle(hx + 4.2, 0.0, 1.0, EYES)                # little "oo" mouth
