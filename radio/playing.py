"""The now-playing screen: album art cache and layout.

The cover fills the screen, and along the bottom it sinks into the plain dial's own card, lamps and all.
The clock, the song and the times are lit from behind like the dial's lettering (radio/dial.py), and
so is the part of the progress bar that's been played.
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
    if CRISP and dial.have_parts():
        canvas = _lit_base(track, _art_key(track), art_version, art_img, breathe_q)
    else:
        canvas = _printed_base(fonts_dict, track, art_img, breathe_q)
    _album_base_key = key
    _album_base_cache = canvas
    return canvas


def _names_of(track):
    """The song, and every credited artist, not just the first."""
    return track.get('name') or '', ", ".join(a.get('name', '') for a in track.get('artists', []) if a.get('name'))


# ----------------------------------------------------------------------
# Lit like the dial
# ----------------------------------------------------------------------
FINE = dial.FINE
NAME_PT, ARTIST_PT, TIME_PT, CLOCK_PT = 28, 21, 18, 62
NAME_Y, ARTIST_Y, CLOCK_Y = HEIGHT - 86, HEIGHT - 57, 45       # their middles
BAR_Y = HEIGHT - 20
DIM = 0.62                     # the artist and the times are lit less than the song
CARD_FROM, CARD_FULL, CARD_MOST = 188, 262, 0.93               # the rows the cover sinks into the card over, and how far
CARD_LEVEL = 0.80
HEAD_ROWS, HEAD_DARK = 96, 0.62                                # it's darker behind the clock too
BAR_AHEAD = 22                 # how brightly the part still to come is lit, of 255
AIR = 30                       # room round a word for its glow
_foot = None
_ground = (None, None)         # this song's picture with the lettering's light kept apart, so breathing costs little
_words = {}                    # lettering already worked out: what it says -> its light


def _smooth(a, b, x):
    x = np.clip((x - a) / float(b - a), 0, 1)
    return x * x * (3 - 2 * x)


def _the_foot():
    """The bottom of the dial's card at night without the name on it, and how much of it shows in each row; and
    how much of the cover is left in each."""
    global _foot
    if _foot is None:
        card = np.asarray(dial.part("night").convert("RGB"), np.float32)
        x0, x1 = 168, 314                                       # the name: borrow the card either side of it
        t = np.linspace(0, 1, x1 - x0, dtype=np.float32)[None, :, None]
        card = card.copy()
        card[258:, x0:x1] = card[258:, x0 - 1:x0] * (1 - t) + card[258:, x1:x1 + 1] * t
        card = np.asarray(Image.fromarray(card.astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)), np.float32) * CARD_LEVEL
        y = np.arange(HEIGHT, dtype=np.float32)[:, None, None]
        much = _smooth(CARD_FROM, CARD_FULL, y) * CARD_MOST
        _foot = card * much, (1 - much) * (1 - HEAD_DARK * (1 - _smooth(0, HEAD_ROWS, y)))
    return _foot


def _word(text, pt, level=1.0, stroke=2):
    """A line of lettering: (its mask, its light, its width), worked out once. The first two have AIR all round."""
    key = (text, pt, level)
    got = _words.get(key)
    if got is None:
        type_ = dial.font(pt * FINE)
        w = type_.getlength(text) / FINE
        size = (int(math.ceil(w / 4.0)) * 4 + 2 * AIR + 4, int(pt * 1.4) // 4 * 4 + 2 * AIR // 4 * 4)
        m = Image.new("L", (size[0] * FINE, size[1] * FINE), 0)
        ImageDraw.Draw(m).text((AIR * FINE, size[1] * FINE // 2), text, font=type_, fill=int(255 * level), anchor="lm", stroke_width=stroke)
        m = m.reduce(FINE)
        if len(_words) > 40:
            _words.pop(next(iter(_words)))
        got = _words[key] = m, dial.light_of(m), w
    return got


def _light_up(img, light, x, y):
    """Add some light at a spot, cut to fit the picture."""
    x, y = int(round(x)), int(round(y))
    a, b = max(0, -x), max(0, -y)
    cut = light[b:HEIGHT - y, a:WIDTH - x]
    if cut.size:
        dial.add_light(img, (x + a, y + b), cut)


def _fit(text, pt, most):
    """Trimmed with a trailing ellipsis until it fits (three periods - Aeroflow has no ... of its own)."""
    type_ = dial.font(pt * FINE)
    if type_.getlength(text) <= most * FINE:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if type_.getlength(text[:mid].rstrip() + "...") <= most * FINE else (lo, mid - 1)
    return text[:lo].rstrip() + "..."


def _shade_behind(img, mask, x, y, dark):
    """A breath of shadow behind the lettering, so a pale cover doesn't wash it out."""
    soft = mask.filter(ImageFilter.GaussianBlur(5)).point([min(255, int(v * 2.4 * dark)) for v in range(256)])
    img.paste((14, 8, 5), (int(round(x)), int(round(y))), soft)


def _lit_base(track, art_key, art_version, art, breathe_q):
    global _ground
    if _ground[0] != (art_key, art_version):
        card, left = _the_foot()
        img = Image.fromarray(np.clip(np.asarray(even_red(art), np.float32) * left + card, 0, 255).astype(np.uint8))
        song, artist = _names_of(track)
        lines = []
        for text, pt, y, level in ((song, NAME_PT, NAME_Y, 1.0), (artist, ARTIST_PT, ARTIST_Y, DIM)):
            if text:
                mask, light, w = _word(_fit(text, pt, WIDTH - 32), pt, level)
                at = (WIDTH - w) / 2.0 - AIR, y - mask.height // 2
                _shade_behind(img, mask, at[0], at[1], 0.5)
                lines.append((light, at))
        _ground = (art_key, art_version), (img, lines)
    img, lines = _ground[1]
    canvas = ImageEnhance.Brightness(img).enhance(breathe_q)
    for light, at in lines:
        _light_up(canvas, light, *at)
    return canvas


_clock_crop = (None, None)     # the clock on this base, colon on and off


def _lit_clock(canvas, base_key, hour, minute, colon):
    """The clock, onto the picture. Worked out once for each half of the colon's blink."""
    global _clock_crop
    key = (base_key, hour, minute)
    if _clock_crop[0] != key:
        _clock_crop = key, {}
    got = _clock_crop[1].get(colon)
    if got is None:
        type_ = dial.font(CLOCK_PT * FINE)
        x = WIDTH / 2.0 - type_.getlength(hour + ":" + minute) / FINE / 2.0
        w, h = WIDTH // 2, 96
        m = Image.new("L", (w * FINE, h * FINE), 0)
        d = ImageDraw.Draw(m)
        for text, before in ((hour, ""), (minute, hour + ":")) + (((":", hour),) if colon else ()):
            d.text(((x - w // 2) * FINE + type_.getlength(before), CLOCK_Y * FINE), text, font=type_, fill=255, anchor="lm", stroke_width=3)
        m = m.reduce(FINE)
        area = canvas.crop((w // 2, 0, w // 2 + w, h))
        _shade_behind(area, m, 0, 0, 0.7)
        dial.add_light(area, (0, 0), dial.light_of(m))
        got = _clock_crop[1][colon] = area
    canvas.paste(got, (WIDTH // 4, 0))


_bar_lights = {}               # (its ends) -> the light of the whole bar, played right through


def _bar_light(left, right, level=255):
    line = Image.new("L", (WIDTH, 40), 0)
    ImageDraw.Draw(line).rectangle([left, 20, right, 21], fill=level)
    return dial.light_of(line)


def _lit_bar(canvas, elapsed, remaining, bar_left, bar_right, fill_x):
    """The progress bar: a printed line, lit as far as the song's got, with the times either side."""
    ends = bar_left, bar_right
    if ends not in _bar_lights:
        if len(_bar_lights) > 6:
            _bar_lights.clear()
        _bar_lights[ends] = _bar_light(bar_left, bar_right), _bar_light(bar_left, bar_right, BAR_AHEAD)
    whole, ahead = _bar_lights[ends]
    light = ahead.copy()
    if fill_x is not None and fill_x > bar_left:
        if fill_x - bar_left < 2 * AIR:
            played = _bar_light(bar_left, fill_x)
        else:                                                   # as much of the whole one as has been played, ending the way it starts
            played = np.zeros_like(whole)
            played[:, :fill_x - AIR] = whole[:, :fill_x - AIR]
            end = whole[:, bar_left - AIR:bar_left + AIR + 1][:, ::-1][:, :WIDTH - (fill_x - AIR)]
            played[:, fill_x - AIR:fill_x - AIR + end.shape[1]] = end
        light = np.maximum(light, played)
    _light_up(canvas, light, 0, BAR_Y - 20)
    for text, right in ((elapsed, False), (remaining, True)):
        mask, light, w = _word(text, TIME_PT, DIM)
        _light_up(canvas, light, (WIDTH - BAR_EDGE - w if right else BAR_EDGE) - AIR, BAR_Y + 1 - mask.height // 2)


# ----------------------------------------------------------------------
# Printed plainly: if the dial's own parts can't be had
# ----------------------------------------------------------------------
def _printed_base(fonts_dict, track, art_img, breathe_q):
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
    draw_text_with_shadow(draw, ((WIDTH - (bbox[2]-bbox[0])) / 2, HEIGHT - 84),
                          track_name, fonts_dict["name"], CREAM)
    bbox2 = draw.textbbox((0, 0), artist_name, font=fonts_dict["artist"])
    draw_text_with_shadow(draw, ((WIDTH - (bbox2[2]-bbox2[0])) / 2, HEIGHT - 54),
                          artist_name, fonts_dict["artist"], CREAM_DIM)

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
    if CRISP and dial.have_parts():
        _lit_clock(canvas, _album_base_key, hour_str, minute_str, bool(blink_on))
        _lit_bar(canvas, elapsed_str, remaining_str, bar_left, bar_right, fill_x)
        _playing_key, _playing_frame = key, canvas
        return canvas

    draw = ImageDraw.Draw(canvas)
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
    edge = BAR_EDGE
    bar_y = HEIGHT - 20
    draw.line([(bar_left, bar_y), (bar_right, bar_y)], fill=(90, 70, 50), width=2)
    if fill_x is not None:
        draw.line([(bar_left, bar_y), (fill_x, bar_y)], fill=CREAM, width=2)

    b_el = draw.textbbox((0, 0), elapsed_str, font=time_font)
    el_y = bar_y - (b_el[1] + b_el[3]) / 2
    draw_text_with_shadow(draw, (edge, el_y), elapsed_str, time_font, CREAM_DIM)

    b_rem = draw.textbbox((0, 0), remaining_str, font=time_font)
    rem_y = bar_y - (b_rem[1] + b_rem[3]) / 2
    draw_text_with_shadow(draw, (WIDTH - edge - (b_rem[2] - b_rem[0]), rem_y),
                           remaining_str, time_font, CREAM_DIM)

    _playing_key, _playing_frame = key, canvas
    return canvas
