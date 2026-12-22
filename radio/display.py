"""The physical screen: size constants and the framebuffer writer."""

from PIL import Image
import numpy as np
import mmap
import os as _os

from radio.look import CRISP

WIDTH, HEIGHT = 480, 320
SCALE = 2
SW, SH = WIDTH * SCALE, HEIGHT * SCALE

# The walnut window in the cabinet covers a few pixels along the top and the
# right side when the radio is seen from standing height (the screen sits a
# little way behind the face of the panel). Small text that hugs those edges
# (ON AIR, the health screen's header) stays this far inside them.
SAFE_TOP = 8
SAFE_RIGHT = 8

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


def downsample(img, size):
    """Shrink a 2x-supersampled drawing to screen pixels.

    Crisp look: an exact 2x2 average (Image.reduce). The classic look used a
    bilinear resize, which blends each output pixel from a 4x4 patch of the
    big drawing - it smears every edge (digits, ticks, text) across about two
    screen pixels, and on the Pi it was also the single slowest step of
    drawing the clock face. The 2x2 average is both sharper and much faster."""
    w, h = size
    if CRISP and hasattr(img, "reduce") and img.width == w * SCALE and img.height in (h * SCALE, h * SCALE - 1):
        if img.height != h * SCALE:
            img = img.crop((0, 0, img.width, img.height - img.height % SCALE))
            if img.height // SCALE != h:
                return img.resize(size, Image.BILINEAR)
        if img.mode == "RGBA":
            # average colour weighted by coverage, so edges don't pick up a
            # dark fringe from the transparent pixels around them
            return img.convert("RGBa").reduce(SCALE).convert("RGBA")
        return img.reduce(SCALE)
    return img.resize(size, Image.BILINEAR)


# Ordered dithering (crisp look). The panel only has 32 levels of red and
# blue (64 of green), so a smooth glow or vignette turns into visible
# stripes - "banding" - when each pixel is simply rounded down. Adding a tiny
# fixed 4x4 pattern before rounding trades those stripes for an even,
# invisible-at-arm's-length grain, the way good 16-bit screens are driven.
# It's a fixed pattern (not random), so an unchanged picture produces the
# exact same bytes every frame and the changed-rows-only writes still work.
_BAYER4 = np.array([[0, 8, 2, 10],
                    [12, 4, 14, 6],
                    [3, 11, 1, 9],
                    [15, 7, 13, 5]], dtype=np.uint16)
_DITHER_5 = np.tile(_BAYER4 // 2, (HEIGHT // 4 + 1, WIDTH // 4 + 1))[:HEIGHT, :WIDTH]  # 0..7
_DITHER_6 = np.tile(_BAYER4 // 4, (HEIGHT // 4 + 1, WIDTH // 4 + 1))[:HEIGHT, :WIDTH]  # 0..3


def _rows_to_rgb565(arr, y0=0):
    """RGB rows (h x w x 3, uint8) -> the panel's 16-bit pixels (white balance
    applied). y0 is where the first row sits on the screen, so the dither
    pattern lines up whether a whole frame or just a band of it is converted."""
    h, w = arr.shape[0], arr.shape[1]
    r = _RED_LUT[arr[:, :, 0]].astype(np.uint16)
    g = arr[:, :, 1].astype(np.uint16)
    b = _BLUE_LUT[arr[:, :, 2]].astype(np.uint16)
    if CRISP and w == WIDTH and y0 + h <= HEIGHT:
        r = np.minimum((r + _DITHER_5[y0:y0 + h]) >> 3, 31)
        g = np.minimum((g + _DITHER_6[y0:y0 + h]) >> 2, 63)
        b = np.minimum((b + _DITHER_5[y0:y0 + h]) >> 3, 31)
    else:
        r >>= 3
        g >>= 2
        b >>= 3
    return ((r << 11) | (g << 5) | b).astype("<u2")


def frame_to_rgb565(frame):
    """PIL frame -> the panel's 16-bit pixels (white balance applied)."""
    arr = np.asarray(frame.convert("RGB"), dtype=np.uint8)
    if arr.shape[0] != HEIGHT or arr.shape[1] != WIDTH:
        # an odd-sized picture: packed plainly, no dither (as it always was)
        r = _RED_LUT[arr[:, :, 0]].astype(np.uint16) >> 3
        g = arr[:, :, 1].astype(np.uint16) >> 2
        b = _BLUE_LUT[arr[:, :, 2]].astype(np.uint16) >> 3
        return ((r << 11) | (g << 5) | b).astype("<u2")
    return _rows_to_rgb565(arr, 0)


_prev_rgb = None          # the last frame shown, as plain RGB - to spot which rows changed
_prev_rgb565 = None       # the same frame as the panel's 16-bit pixels, for dirty-row diffing
_force_full_write = True  # first frame (and after any failure) writes everything

# Profiling counters for the partial-write path - main_loop prints these
# alongside the render numbers so we can see how much of the screen is
# actually being pushed each frame.
_fb_rows_written = 0
_fb_write_calls = 0
_fb_skipped_frames = 0


def _runs(rows, gap):
    """Sorted row numbers -> [(first, last + 1)] runs, joined where the
    untouched gap between two is small."""
    out = []
    start = end = int(rows[0])
    for row in rows[1:]:
        row = int(row)
        if row - end <= gap:
            end = row
        else:
            out.append((start, end + 1))
            start = end = row
    out.append((start, end + 1))
    return out


MERGE_GAP = 8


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
    no per-rectangle bookkeeping needed.

    And only those rows get converted to the panel's pixel format: turning
    the whole picture into 16-bit colour (white balance, dither, packing) used
    to happen for every frame, though an animation usually moves a strip of
    it. Changed rows are found by comparing the plain RGB first - a single
    cheap pass - and just those bands are converted. Same bytes on the
    screen as before; a good part of each animated frame's work saved."""
    global _prev_rgb, _prev_rgb565, _force_full_write
    global _fb_rows_written, _fb_write_calls, _fb_skipped_frames

    if not _init_framebuffer():
        return
    try:
        arr = np.asarray(frame if frame.mode == "RGB" else frame.convert("RGB"))
        if arr.shape[0] != HEIGHT or arr.shape[1] != WIDTH:
            rgb565 = frame_to_rgb565(frame)
            _fb_map.seek(0)
            _fb_map.write(rgb565.tobytes())
            _prev_rgb = _prev_rgb565 = None
            _force_full_write = True
            _fb_rows_written += rgb565.shape[0]
            _fb_write_calls += 1
            return

        if _force_full_write or _prev_rgb565 is None or _prev_rgb is None:
            rgb565 = _rows_to_rgb565(arr, 0)
            _fb_map.seek(0)
            _fb_map.write(rgb565.tobytes())
            _prev_rgb, _prev_rgb565 = arr, rgb565
            _force_full_write = False
            _fb_rows_written += rgb565.shape[0]
            _fb_write_calls += 1
            return

        rgb_rows = np.flatnonzero(np.any(arr.reshape(HEIGHT, -1) != _prev_rgb.reshape(HEIGHT, -1), axis=1))
        if rgb_rows.size == 0:
            # Nothing moved at all - skip the SPI transfer entirely.
            _fb_skipped_frames += 1
            return

        # Convert just the bands that changed, and note which of their rows
        # really differ on the panel (a change too small to survive the
        # 16-bit rounding isn't worth sending).
        changed = []
        for a, b in _runs(rgb_rows, MERGE_GAP):
            band = _rows_to_rgb565(arr[a:b], a)
            rows = np.flatnonzero(np.any(band != _prev_rgb565[a:b], axis=1))
            if rows.size:
                changed.append(rows + a)
                _prev_rgb565[a:b] = band
        _prev_rgb = arr
        if not changed:
            _fb_skipped_frames += 1
            return

        # Write each contiguous RUN of changed rows separately rather than
        # one min-to-max span - otherwise a change at the top (clock digits)
        # plus one at the bottom (logo/gauge) repaints everything between
        # them, even though the middle never moved. Runs are merged when the
        # untouched gap between them is small, since a handful of extra rows
        # is cheaper than the overhead of another seek+write.
        row_bytes = WIDTH * 2
        for y0, y1 in _runs(np.concatenate(changed), MERGE_GAP):
            _fb_map.seek(y0 * row_bytes)
            _fb_map.write(_prev_rgb565[y0:y1].tobytes())
            _fb_rows_written += (y1 - y0)
        _fb_write_calls += 1
    except Exception as e:
        # Any failure invalidates our idea of what's on screen, so the next
        # frame repaints in full rather than diffing against a stale copy.
        _force_full_write = True
        print(f"Frame write failed: {e}")
