"""The physical screen: size constants and the framebuffer writer."""

from PIL import Image
import numpy as np
import mmap
import os as _os
import threading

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
MOST_RED = 195                 # any more red than this comes out the same on this panel, turned up as it is


def even_red(img):
    """The same picture on the panel, but with no more red in it than shows - so a shadow on something pale takes its red
    down along with the rest, instead of coming out pink."""
    return img.point([min(v, MOST_RED) for v in range(256)] + list(range(256)) * 2)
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

# ---------------------------------------------------------------------------
# Getting it onto the glass. Left to itself the screen's driver waits a 30th of
# a second for more changes, then sends EVERYTHING between the highest and the
# lowest changed row as one block - the colon at the top and the seconds at the
# bottom changing together cost a whole screen (0.11 s on this panel's wire),
# and anything drawn meanwhile has to wait for it. So the radio does the
# sending itself: each separate area goes on its own, straight away (fsync on
# the framebuffer makes the driver send now, and returns once it's on the
# glass), from a thread of its own while the next picture is being drawn.
# ---------------------------------------------------------------------------
SPLIT_GAP = 24            # areas closer together than this many rows still go as one

_last_frame = None        # the very picture object last shown (see show_frame's kept)
_shown = None             # its pixels (RGBX), to spot which rows changed
_panel = None             # what the panel holds, as 16-bit pixels
_changed = None
_native = None            # the small compiled converter, or False to do it with numpy
_can_sync = True


def _load_native():
    """radio/native/fastfb.c does the comparing and converting in one pass, some
    ten times quicker than numpy. Only used if it loads on this machine and
    gives exactly the same pixels in a trial run - otherwise it's numpy."""
    global _native
    if _native is not None:
        return _native
    _native = False
    if not CRISP:
        return False
    try:
        import ctypes
        import platform
        import struct
        machine = platform.machine()
        if struct.calcsize("P") == 4 and (machine.startswith("arm") or machine == "aarch64"):
            machine = "armv7l"
        path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "native", f"fastfb-{machine}.so")
        if not _os.path.exists(path):
            return False
        lib = ctypes.CDLL(path)
        lib.fastfb_diff.restype = ctypes.c_int
        lib.fastfb_diff.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        lib.fastfb_init.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        lib.fastfb_init(_RED_LUT.tobytes(), _BLUE_LUT.tobytes())
        x, y = np.meshgrid(np.arange(WIDTH), np.arange(HEIGHT))
        trial = np.stack([x % 256, (x * 7 + 31) % 256, (y + x * 3) % 256, 0 * x], axis=2).astype(np.uint8)
        prev, out, ch = np.zeros_like(trial), np.zeros((HEIGHT, WIDTH), np.uint16), np.zeros(HEIGHT, np.uint8)
        lib.fastfb_diff(trial.tobytes(), prev.ctypes.data, out.ctypes.data, ch.ctypes.data, 1)
        if np.array_equal(out, _rows_to_rgb565(trial[:, :, :3], 0)):
            _native = lib
        else:
            print("Fast screen converter gave different pixels - using the slower one.")
    except Exception as e:
        print(f"Fast screen converter not used ({e}).")
    return _native


def _push(y0, data):
    """One area onto the glass."""
    global _can_sync
    start = y0 * WIDTH * 2
    _fb_map[start:start + len(data)] = data
    if _can_sync:
        try:
            _os.fsync(_fb_handle)
        except OSError as e:
            _can_sync = False            # it will send by itself a moment later, like it always did
            print(f"Screen driver can't be told to send now ({e}) - leaving the timing to it.")


class _Pusher(threading.Thread):
    """Sends finished areas to the panel while the main loop draws the next
    picture. Two bare locks rather than Events: the shutdown signal can land in
    the middle of a hand-over, and its animation then comes through here too."""

    def __init__(self):
        super().__init__(daemon=True, name="screen")
        self._go, self._free = threading.Lock(), threading.Lock()
        self._go.acquire()
        self._jobs = ()
        self.failed = False

    def submit(self, jobs):
        if not self._free.acquire(timeout=2.0):
            return False                 # the panel isn't answering
        self._jobs = jobs
        self._go.release()
        return True

    def wait(self, timeout):
        """True once everything handed over so far is on the glass."""
        if self._free.acquire(timeout=timeout):
            self._free.release()
            return True
        return False

    def run(self):
        while True:
            self._go.acquire()
            jobs, self._jobs = self._jobs, ()
            try:
                for y0, data in jobs:
                    _push(y0, data)
            except Exception as e:
                self.failed = True
                print(f"Frame write failed: {e}")
            self._free.release()


_pusher = None


def _submit(jobs):
    global _pusher
    if _pusher is None:
        _pusher = _Pusher()
        _pusher.start()
    return _pusher.submit(jobs)


def flush(timeout=1.0):
    """Wait until the last picture is really on the glass (before exiting)."""
    if _pusher is not None:
        _pusher.wait(timeout)


def fresh_start():
    """For the shutdown signal, which can interrupt the main loop halfway
    through a hand-over: start again with a clean one, next picture in full."""
    global _pusher, _force_full_write, _last_frame
    flush(0.3)
    _pusher, _force_full_write, _last_frame = None, True, None


def show_frame(frame, kept=False):
    """Send one finished PIL frame to the physical display.

    Only the rows that changed since the last frame are converted to the
    panel's pixel format and sent, each separate area on its own.

    kept=True is a promise that the caller never draws on a picture it has
    already shown. Then handing over the very same one again costs nothing -
    most of the day, that's most of the frames."""
    global _last_frame, _shown, _panel, _changed, _force_full_write
    global _fb_rows_written, _fb_write_calls, _fb_skipped_frames

    if _pusher is not None and _pusher.failed:
        _pusher.failed, _force_full_write = False, True
    if kept and frame is _last_frame and not _force_full_write:
        _fb_skipped_frames += 1
        return
    if not _init_framebuffer():
        return
    try:
        rgb = frame if frame.mode == "RGB" else frame.convert("RGB")
        if rgb.size != (WIDTH, HEIGHT):
            rgb = rgb.resize((WIDTH, HEIGHT))
        if _shown is None:
            _shown = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
            _panel = np.zeros((HEIGHT, WIDTH), np.uint16)
            _changed = np.zeros(HEIGHT, np.uint8)
            _force_full_write = True
        force = _force_full_write
        _force_full_write = True                  # until this one has been handed over
        lib = _load_native()
        if lib:
            n = lib.fastfb_diff(rgb.tobytes("raw", "RGBX"), _shown.ctypes.data, _panel.ctypes.data,
                                _changed.ctypes.data, 1 if force else 0)
            rows = np.flatnonzero(_changed) if n else ()
        else:
            rows = _diff_with_numpy(np.asarray(rgb), force)
        jobs = [(a, _panel[a:b].tobytes()) for a, b in _runs(rows, SPLIT_GAP)] if len(rows) else ()
        if jobs and not _submit(jobs):
            return                                # not taken - the next picture goes out in full
        _force_full_write = False
        _last_frame = frame
        if not jobs:
            _fb_skipped_frames += 1
            return
        _fb_rows_written += sum(len(d) for _, d in jobs) // (WIDTH * 2)
        _fb_write_calls += 1
    except Exception as e:
        # Any failure invalidates our idea of what's on screen, so the next
        # frame repaints in full rather than diffing against a stale copy.
        _force_full_write = True
        _last_frame = None
        print(f"Frame write failed: {e}")


def _diff_with_numpy(arr, force):
    """What fastfb does, without it: update _shown and _panel, return the rows
    that differ on the panel (a change too small to survive the 16-bit
    rounding isn't worth sending)."""
    old = _shown[:, :, :3]
    if force:
        old[:] = arr
        _panel[:] = _rows_to_rgb565(arr, 0)
        return np.arange(HEIGHT)
    rows = np.flatnonzero(np.any(arr != old, axis=(1, 2)))
    out = []
    for a, b in (_runs(rows, MERGE_GAP) if rows.size else ()):
        band = _rows_to_rgb565(arr[a:b], a)
        r = np.flatnonzero(np.any(band != _panel[a:b], axis=1))
        if r.size:
            out.append(r + a)
            _panel[a:b] = band
        old[a:b] = arr[a:b]
    return np.concatenate(out) if out else ()
