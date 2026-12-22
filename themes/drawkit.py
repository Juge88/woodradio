"""A small drawing kit for the themes' scenes and sprites.

Everything is drawn at 4x in screen-pixel coordinates and scaled down, and
shapes are smoothed with Chaikin corner-cutting so they come out round and
hand-drawn rather than blocky. Outlines are one bold ink line, like the
flat, bold-outline art the themes are drawn in.
"""

from PIL import Image, ImageDraw, ImageFilter

K = 4                      # supersample
INK = (26, 34, 24)         # default outline colour (a theme can pass its own to Pen)
_INK = object()            # "use the pen's ink" marker for the outline argument


def smooth(pts, it=3, closed=True):
    for _ in range(it):
        n = len(pts)
        new = []
        rng_ = range(n) if closed else range(n - 1)
        for i in rng_:
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
            new += [(0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1), (0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1)]
        pts = new if closed else [pts[0]] + new + [pts[-1]]
    return pts


class Pen:
    """Drawing on a 4x RGBA layer, in screen-pixel coordinates offset by (ox, oy)."""

    def __init__(self, w, h, ox=0, oy=0, ink=INK):
        self.w, self.h, self.ox, self.oy, self.ink = w, h, ox, oy, ink
        self.im = Image.new("RGBA", (int(w * K), int(h * K)), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def _p(self, pts):
        return [((x - self.ox) * K, (y - self.oy) * K) for x, y in pts]

    def shape(self, pts, fill, line=_INK, w=0.9, it=3):
        line = self.ink if line is _INK else line
        pts = smooth(pts, it) if it else pts
        self.d.polygon(self._p(pts), fill=fill + (255,) if len(fill) == 3 else fill)
        if line is not None:
            self.d.line(self._p(pts + [pts[0]]), fill=line + (255,), width=max(1, int(w * K)), joint="curve")

    def oval(self, x0, y0, x1, y1, fill, line=_INK, w=0.9):
        line = self.ink if line is _INK else line
        self.d.ellipse([(x0 - self.ox) * K, (y0 - self.oy) * K, (x1 - self.ox) * K, (y1 - self.oy) * K],
                       fill=(fill + (255,)) if fill and len(fill) == 3 else fill,
                       outline=(line + (255,)) if line else None, width=max(1, int(w * K)) if line else 0)

    def box(self, x0, y0, x1, y1, fill, line=_INK, w=0.9, r=1.0):
        line = self.ink if line is _INK else line
        self.d.rounded_rectangle([(x0 - self.ox) * K, (y0 - self.oy) * K, (x1 - self.ox) * K, (y1 - self.oy) * K],
                                 radius=int(r * K), fill=fill + (255,) if len(fill) == 3 else fill,
                                 outline=(line + (255,)) if line else None, width=max(1, int(w * K)) if line else 0)

    def line(self, pts, col, w, it=2):
        pts = smooth(pts, it, closed=False) if it and len(pts) > 2 else pts
        self.d.line(self._p(pts), fill=col + (255,) if len(col) == 3 else col, width=max(1, int(w * K)), joint="curve")

    def blobs(self, circles, fill, line=_INK, w=0.9):
        """Union of circles with one clean outline around the whole thing (wool, beards, clouds)."""
        line = self.ink if line is _INK else line
        m = Image.new("L", self.im.size, 0)
        md = ImageDraw.Draw(m)
        for x, y, r in circles:
            md.ellipse([(x - r - self.ox) * K, (y - r - self.oy) * K, (x + r - self.ox) * K, (y + r - self.oy) * K], fill=255)
        if line is not None:
            grow = int(w * K)
            edge = m.filter(ImageFilter.MaxFilter(2 * grow + 1))
            self.im.paste(Image.new("RGBA", self.im.size, line + (255,)), (0, 0), edge)
        self.im.paste(Image.new("RGBA", self.im.size, fill + (255,)), (0, 0), m)
        self.d = ImageDraw.Draw(self.im)
        return m

    def union(self, rects, fill, line=_INK, w=0.8):
        """Rounded rectangles (x0, y0, x1, y1, radius) merged into one shape with a
        single outline - frosting with drips, that kind of thing."""
        line = self.ink if line is _INK else line
        m = Image.new("L", self.im.size, 0)
        md = ImageDraw.Draw(m)
        for x0, y0, x1, y1, r in rects:
            md.rounded_rectangle([(x0 - self.ox) * K, (y0 - self.oy) * K, (x1 - self.ox) * K, (y1 - self.oy) * K],
                                 radius=int(r * K), fill=255)
        if line is not None:
            g = int(w * K)
            self.im.paste(Image.new("RGBA", self.im.size, line + (255,)), (0, 0), m.filter(ImageFilter.MaxFilter(2 * g + 1)))
        self.im.paste(Image.new("RGBA", self.im.size, fill + (255,)), (0, 0), m)
        self.d = ImageDraw.Draw(self.im)

    def glow(self, cx, cy, r, col, a=100):
        g = Image.new("L", self.im.size, 0)
        ImageDraw.Draw(g).ellipse([(cx - r - self.ox) * K, (cy - r - self.oy) * K, (cx + r - self.ox) * K, (cy + r - self.oy) * K], fill=a)
        g = g.filter(ImageFilter.GaussianBlur(r * K * 0.45))
        lay = Image.new("RGBA", self.im.size, col + (0,)); lay.putalpha(g)
        self.im.alpha_composite(lay)
        self.d = ImageDraw.Draw(self.im)

    def paste(self, other):
        self.im.alpha_composite(other.im, (int((other.ox - self.ox) * K), int((other.oy - self.oy) * K)))
        self.d = ImageDraw.Draw(self.im)

    def out(self, scale=1):
        return self.im.resize((int(self.w * scale), int(self.h * scale)), Image.LANCZOS)
