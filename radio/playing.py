"""The now-playing screen: album art cache and layout.

The cover fills the screen, darkened a little top and bottom, with the clock, the song and the progress bar
over it in cream. They glow warmly, like the plain clock at night; the cover itself is left alone.
"""

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps
import numpy as np
import random
import math
import requests
from io import BytesIO
import datetime
import time

from radio import dial
from radio.display import even_red, HEIGHT, WIDTH
from radio.face import draw_logo
from radio.gfx import CREAM, CREAM_DIM, draw_crisp_text, get_cached_background
from radio.look import CRISP
from radio.logs import _log_recovered, _log_throttled, _net_error_text
from radio.sequences import _logo_top_for_centre

ART_RETRY_SECONDS = 30.0             # retry a failed album-art download this often


def ms_to_mmss(ms):
    total_seconds = int(ms / 1000)
    return f"{total_seconds // 60}:{total_seconds % 60:02d}"


def draw_text_with_shadow(draw, pos, text, font, fill):
    x, y = pos
    canvas = getattr(draw, "_image", None)   # the image this ImageDraw paints on
    if CRISP and canvas is not None:
        draw_crisp_text(canvas, pos, text, font, fill, shadow=True)
        return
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
    img = even_red(apply_glow_gradient(img))         # (or the corners of a pale cover darken to pink)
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
    canvas = _draw_base(fonts_dict, track, art_img, breathe_q)
    _album_base_key = key
    _album_base_cache = canvas
    return canvas


def _names_of(track):
    """The song, and every credited artist, not just the first."""
    return track.get('name') or '', ", ".join(a.get('name', '') for a in track.get('artists', []) if a.get('name'))


# ----------------------------------------------------------------------
# The glow
# ----------------------------------------------------------------------
GLOW = ((1.8, 0.45), (5.0, 0.63), (13.0, 0.93))      # (how far, how strong)
GLOW_COLOUR = (255, 190, 112)
INK = (255, 240, 212)          # the lettering itself, a touch warmer than CREAM
DIM = 150                      # how brightly the artist and the times glow, of 255
BAR_GLOW = 1.5                 # the bar's thin, so it's given more
AIR = 40                       # room round a word for its glow
_halos = {}                    # glows already worked out
_clock_crop = (None, None)     # the clock on this base, colon on and off


def _glows():
    return CRISP and dial.have_parts()


def _halo(mask, strong=1.0):
    """The light round some lettering, as squares of brightness (see dial.add_light)."""
    much = sum(np.asarray(mask.filter(ImageFilter.GaussianBlur(far)), np.float32) * k for far, k in GLOW) * (strong / 255.0)
    return np.minimum(much[..., None] * np.square(np.array(GLOW_COLOUR, np.float32)), 65025).astype(np.uint32)


def _keep(key, make):
    """A glow that's been worked out before, or a new one."""
    got = _halos.get(key)
    if got is None:
        if len(_halos) > 40:
            _halos.pop(next(iter(_halos)))
        got = _halos[key] = make()
    return got


def _light_up(img, light, x, y):
    """Add some light at a spot, cut to fit the picture."""
    a, b = max(0, -x), max(0, -y)
    cut = light[b:max(0, img.height - y), a:max(0, img.width - x)]
    if cut.size:
        dial.add_light(img, (x + a, y + b), cut)


def _say(img, xy, text, font, fill):
    """A line of lettering with its shadow, and its glow."""
    draw = ImageDraw.Draw(img)
    draw_text_with_shadow(draw, xy, text, font, fill)
    if not text or not _glows():
        return
    bright = fill == CREAM
    x, y = int(xy[0]), int(xy[1])
    part = round(xy[0] - x, 2), round(xy[1] - y, 2)

    def make():
        box = draw.textbbox(part, text, font=font)
        m = Image.new("L", (int(box[2]) + 2 * AIR, int(box[3]) + 2 * AIR), 0)
        ImageDraw.Draw(m).text((AIR + part[0], AIR + part[1]), text, font=font, fill=255 if bright else DIM)
        return _halo(m)
    _light_up(img, _keep((text, id(font), bright, part), make), x - AIR, y - AIR)
    draw.text(xy, text, font=font, fill=INK if bright else fill)


def _draw_clock(canvas, font, base_key, hour, minute, colon):
    """The clock, onto the picture. Worked out once for each half of the colon's blink."""
    global _clock_crop
    key = base_key, hour, minute
    if _clock_crop[0] != key:
        _clock_crop = key, {}
    left = WIDTH // 6
    got = _clock_crop[1].get(colon)
    if got is None:
        draw = ImageDraw.Draw(canvas)
        boxes = [draw.textbbox((0, 0), text, font=font) for text in (hour, ":", minute)]
        wide = [box[2] - box[0] for box in boxes]
        x = WIDTH / 2 - sum(wide) / 2 - left
        got = _clock_crop[1][colon] = canvas.crop((left, 0, WIDTH - left, 130))
        for text, w in zip((hour, ":" if colon else "", minute), wide):
            if text:
                _say(got, (x, 12), text, font, CREAM)
            x += w
    canvas.paste(got, (left, 0))


def _bar_halo(left, right):
    m = Image.new("L", (WIDTH, 2 * AIR), 0)
    ImageDraw.Draw(m).line([(left, AIR), (right, AIR)], fill=255, width=2)
    return _halo(m, BAR_GLOW)


def _draw_bar(canvas, bar_left, bar_right, fill_x):
    """The progress bar: a thin line, bright as far as the song's got."""
    bar_y = HEIGHT - 20
    draw = ImageDraw.Draw(canvas)
    draw.line([(bar_left, bar_y), (bar_right, bar_y)], fill=(90, 70, 50), width=2)
    if fill_x is None:
        return
    if _glows() and fill_x > bar_left:
        if fill_x - bar_left < 2 * AIR:
            light = _bar_halo(bar_left, fill_x)
        else:                                          # the whole bar's, cut short and ending the way it starts
            whole = _keep(("bar", bar_left, bar_right), lambda: _bar_halo(bar_left, bar_right))
            light = np.zeros_like(whole)
            cut = fill_x - AIR
            light[:, :cut] = whole[:, :cut]
            end = whole[:, bar_left - AIR:bar_left + AIR + 1][:, ::-1][:, :WIDTH - cut]
            light[:, cut:cut + end.shape[1]] = end
        _light_up(canvas, light, 0, bar_y - AIR)
        draw = ImageDraw.Draw(canvas)
    draw.line([(bar_left, bar_y), (fill_x, bar_y)], fill=INK if _glows() else CREAM, width=2)


def _draw_base(fonts_dict, track, art_img, breathe_q):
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

    track_name, artist_name = _names_of(track)
    track_name = fit_text(draw, track_name, fonts_dict["name"], WIDTH - 32)
    artist_name = fit_text(draw, artist_name, fonts_dict["artist"], WIDTH - 32)

    bbox = draw.textbbox((0, 0), track_name, font=fonts_dict["name"])
    _say(canvas, ((WIDTH - (bbox[2]-bbox[0])) / 2, HEIGHT - 84), track_name, fonts_dict["name"], CREAM)
    bbox2 = draw.textbbox((0, 0), artist_name, font=fonts_dict["artist"])
    _say(canvas, ((WIDTH - (bbox2[2]-bbox2[0])) / 2, HEIGHT - 54), artist_name, fonts_dict["artist"], CREAM_DIM)

    return canvas


_playing_key = None
_playing_frame = None         # the finished playing screen, kept until something on it changes
_bar_ends = {}                # (time label shapes) -> where the progress bar starts and ends
BAR_EDGE, BAR_GAP = 16, 12


def _bar_span(draw, time_font, elapsed_str, remaining_str):
    """Measure all-zeros strings of the same shape so the bar's ends don't
    twitch as the digits tick over. Same shapes, same answer - so measured once."""
    shape = tuple("".join("0" if ch.isdigit() else ch for ch in s) for s in (elapsed_str, remaining_str))
    if shape not in _bar_ends:
        el, rem = (draw.textbbox((0, 0), s, font=time_font) for s in shape)
        _bar_ends[shape] = (BAR_EDGE + (el[2] - el[0]) + BAR_GAP, WIDTH - BAR_EDGE - (rem[2] - rem[0]) - BAR_GAP)
    return _bar_ends[shape]


def draw_album_art(fonts_dict, track, progress_ms, duration_ms, blink_on, t):
    """The playing screen. Returns the same picture object until something on
    it changes (the colon, the seconds, a pixel of the bar, the art) - don't
    draw on it, copy it first."""
    global _playing_key, _playing_frame
    breathe = 1.0 + 0.012 * math.sin(t * 0.23 + 2.1)
    breathe_q = round(breathe / ALBUM_BREATHE_STEP) * ALBUM_BREATHE_STEP

    now = datetime.datetime.now()
    hour_str = now.strftime("%I").lstrip("0") or "12"
    minute_str = now.strftime("%M")
    elapsed_str = ms_to_mmss(progress_ms)
    remaining_str = ms_to_mmss(max(0, duration_ms - progress_ms))
    base = _album_base_frame(fonts_dict, track, breathe_q)
    bar_left, bar_right = _bar_span(ImageDraw.Draw(base), fonts_dict["time_label"], elapsed_str, remaining_str)
    fill_x = bar_left + int((bar_right - bar_left) * min(progress_ms / duration_ms, 1.0)) if duration_ms > 0 else None
    key = (_album_base_key, hour_str, minute_str, bool(blink_on), elapsed_str, remaining_str, fill_x)
    if key == _playing_key and _playing_frame is not None:
        return _playing_frame

    canvas = base.copy()
    _draw_clock(canvas, fonts_dict["clock_playing"], _album_base_key, hour_str, minute_str, bool(blink_on))
    # the times go beside the bar, not over it, centred on its line like a real transport readout
    font = fonts_dict["time_label"]
    for text, right in ((elapsed_str, False), (remaining_str, True)):
        box = ImageDraw.Draw(canvas).textbbox((0, 0), text, font=font)
        _say(canvas, (WIDTH - BAR_EDGE - (box[2] - box[0]) if right else BAR_EDGE, HEIGHT - 20 - (box[1] + box[3]) / 2), text, font, CREAM_DIM)
    _draw_bar(canvas, bar_left, bar_right, fill_x)

    _playing_key, _playing_frame = key, canvas
    return canvas
