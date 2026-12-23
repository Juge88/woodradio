"""Daytona theme preview - stock cars.

Each car is a small textured 3D model: a smooth side profile (rocker, fenders,
hood, deck), a greenhouse with tumblehome, a spoiler (Gen-4, 1998-2004) or wing
+ splitter (2009 Car of Tomorrow), and four wheels. The paint scheme is painted
onto side / top / front / rear textures, which are warped onto the model faces
with back-face culling and a painter's sort, then the whole car gets a bold ink
outline like the radio's other theme art.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import dt3_world as Wd

F_BLACK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"
F_POP = "/usr/share/fonts/truetype/google-fonts/Poppins-BoldItalic.ttf"
F_POPB = "/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf"
F_DVB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

YMAX = 0.27        # side texture covers y 0..YMAX (fractions of car length)
ZMAX = 0.39        # top texture covers z 0..ZMAX
FYMAX = 0.12
SIDE_SZ = (1400, 378)
TOP_SZ = (1400, 546)
END_SZ = (546, 168)
INK = (18, 18, 22)

# ---------------------------------------------------------------------------
# Body styles
# ---------------------------------------------------------------------------
GEN4 = dict(
    W=0.382,
    BELT=[(0.0, 0.150), (0.012, 0.166), (0.03, 0.174), (0.06, 0.177), (0.10, 0.178), (0.17, 0.180),
          (0.40, 0.181), (0.655, 0.180), (0.70, 0.175), (0.75, 0.170), (0.80, 0.164), (0.85, 0.157),
          (0.90, 0.148), (0.93, 0.140), (0.955, 0.130), (0.975, 0.117), (0.99, 0.102), (1.0, 0.088)],
    BOT=[(0.0, 0.052), (0.012, 0.044), (0.03, 0.038), (0.5, 0.036), (0.93, 0.032), (0.97, 0.026),
         (0.99, 0.030), (1.0, 0.040)],
    CAB=[(0.17, 0.180), (0.20, 0.197), (0.24, 0.217), (0.28, 0.235), (0.31, 0.246), (0.335, 0.252),
         (0.38, 0.256), (0.43, 0.2575), (0.48, 0.256), (0.525, 0.252), (0.56, 0.239), (0.59, 0.224),
         (0.62, 0.206), (0.64, 0.192), (0.655, 0.180)],
    ROOF=(0.335, 0.525), RGLASS=(0.172, 0.333), WSHIELD=(0.527, 0.652),
    WHEELS=[(0.205, 0.066, 0.066), (0.770, 0.066, 0.066)],
    DOOR_GLASS=[(0.372, 0.186), (0.586, 0.186), (0.531, 0.249), (0.372, 0.252)],
    QTR_GLASS=[(0.262, 0.188), (0.356, 0.188), (0.356, 0.250), (0.333, 0.250), (0.300, 0.241)],
    BPILLAR=(0.356, 0.372),
    INSET=(0.022, 0.060),
    AERO="spoiler",
)
COT = dict(
    W=0.39,
    BELT=[(0.0, 0.168), (0.012, 0.182), (0.03, 0.188), (0.10, 0.190), (0.18, 0.191), (0.40, 0.193),
          (0.64, 0.191), (0.70, 0.185), (0.75, 0.179), (0.80, 0.172), (0.85, 0.164), (0.90, 0.154),
          (0.94, 0.144), (0.965, 0.132), (0.985, 0.114), (1.0, 0.094)],
    BOT=[(0.0, 0.056), (0.03, 0.041), (0.5, 0.038), (0.95, 0.034), (1.0, 0.040)],
    CAB=[(0.18, 0.191), (0.22, 0.211), (0.26, 0.229), (0.30, 0.246), (0.33, 0.258), (0.36, 0.264),
         (0.42, 0.2665), (0.48, 0.265), (0.52, 0.262), (0.555, 0.250), (0.59, 0.232), (0.62, 0.213),
         (0.64, 0.199), (0.65, 0.191)],
    ROOF=(0.36, 0.52), RGLASS=(0.182, 0.357), WSHIELD=(0.523, 0.648),
    WHEELS=[(0.200, 0.068, 0.068), (0.765, 0.068, 0.068)],
    DOOR_GLASS=[(0.380, 0.198), (0.585, 0.198), (0.536, 0.258), (0.380, 0.262)],
    QTR_GLASS=[(0.272, 0.200), (0.364, 0.200), (0.364, 0.260), (0.334, 0.258), (0.302, 0.248)],
    BPILLAR=(0.364, 0.380),
    INSET=(0.022, 0.062),
    AERO="wing",
)


def _f(pts, x):
    return float(np.interp(x, [p[0] for p in pts], [p[1] for p in pts]))


def _zin(st, y):
    b0 = _f(st["BELT"], 0.4)
    top = max(p[1] for p in st["CAB"])
    i0, i1 = st["INSET"]
    t = min(1.0, max(0.0, (y - b0) / max(1e-6, top - b0)))
    return i0 + (i1 - i0) * t


def side_uv(x, y):
    return x * (SIDE_SZ[0] - 1), (YMAX - y) / YMAX * (SIDE_SZ[1] - 1)


def top_uv(x, z):
    return x * (TOP_SZ[0] - 1), z / ZMAX * (TOP_SZ[1] - 1)


def end_uv(z, y):
    return z / ZMAX * (END_SZ[0] - 1), (FYMAX - y) / FYMAX * (END_SZ[1] - 1)


_mesh_cache = {}


def build_mesh(st):
    key = id(st)
    if key in _mesh_cache:
        return _mesh_cache[key]
    Wn = st["W"]
    B, D = st["BELT"], st["BOT"]
    c0, c1 = st["CAB"][0][0], st["CAB"][-1][0]
    xs = sorted(set([p[0] for p in B] + [p[0] for p in D] + [p[0] for p in st["CAB"]] +
                    list(np.round(np.linspace(0, 1, 41), 4))))
    faces = []

    def add(tex, pts, uv, two=False, kind="body"):
        faces.append(dict(tex=tex, p=pts, uv=uv, two=two, kind=kind))

    for x0, x1 in zip(xs[:-1], xs[1:]):
        b0, b1 = _f(B, x0), _f(B, x1)
        d0, d1 = _f(D, x0), _f(D, x1)
        for tex, z in (("sideR", 0.0), ("sideL", Wn)):
            pts = [(x0, d0, z), (x1, d1, z), (x1, b1, z), (x0, b0, z)]
            add(tex, pts, [side_uv(p[0], p[1]) for p in pts])
        if x1 <= c0 + 1e-9 or x0 >= c1 - 1e-9:
            pts = [(x0, b0, 0.0), (x1, b1, 0.0), (x1, b1, Wn), (x0, b0, Wn)]
            add("top", pts, [top_uv(p[0], p[2]) for p in pts])
        else:
            zi0, zi1 = _zin(st, b0), _zin(st, b1)
            for pts in ([(x0, b0, 0.0), (x1, b1, 0.0), (x1, b1, zi1), (x0, b0, zi0)],
                        [(x0, b0, Wn - zi0), (x1, b1, Wn - zi1), (x1, b1, Wn), (x0, b0, Wn)]):
                add("top", pts, [top_uv(p[0], p[2]) for p in pts])
    cab = st["CAB"]
    for (x0, y0), (x1, y1) in zip(cab[:-1], cab[1:]):
        b0, b1 = _f(B, x0), _f(B, x1)
        zb0, zb1 = _zin(st, b0), _zin(st, b1)
        zc0, zc1 = _zin(st, y0), _zin(st, y1)
        pr = [(x0, b0, zb0), (x1, b1, zb1), (x1, y1, zc1), (x0, y0, zc0)]
        add("sideR", pr, [side_uv(p[0], p[1]) for p in pr], kind="cab")
        pl = [(x, y, Wn - z) for x, y, z in pr]
        add("sideL", pl, [side_uv(p[0], p[1]) for p in pl], kind="cab")
        pt = [(x0, y0, zc0), (x1, y1, zc1), (x1, y1, Wn - zc1), (x0, y0, Wn - zc0)]
        add("top", pt, [top_uv(p[0], p[2]) for p in pt], kind="cab")
    bf, df = _f(B, 1.0), _f(D, 1.0)
    pf = [(1.0, df, 0.0), (1.0, df, Wn), (1.0, bf, Wn), (1.0, bf, 0.0)]
    add("front", pf, [end_uv(p[2], p[1]) for p in pf])
    br, dr = _f(B, 0.0), _f(D, 0.0)
    pr_ = [(0.0, dr, 0.0), (0.0, br, 0.0), (0.0, br, Wn), (0.0, dr, Wn)]
    add("rear", pr_, [end_uv(p[2], p[1]) for p in pr_])
    if st["AERO"] == "spoiler":
        yb = _f(B, 0.016)
        sp = [(0.016, yb, 0.012), (0.016, yb, Wn - 0.012), (-0.002, 0.191, Wn - 0.012), (-0.002, 0.191, 0.012)]
        add("aero", sp, [(0, 60), (199, 60), (199, 0), (0, 0)], two=True)
    else:
        yb = _f(B, 0.04)
        for z in (0.016, Wn - 0.016):
            ep = [(0.0, yb - 0.004, z), (0.075, yb, z), (0.068, 0.247, z), (-0.004, 0.247, z)]
            add("aero", ep, [(0, 60), (199, 60), (199, 0), (0, 0)], two=True, kind="endplate")
        wg = [(-0.002, 0.245, 0.016), (0.066, 0.238, 0.016), (0.066, 0.238, Wn - 0.016), (-0.002, 0.245, Wn - 0.016)]
        add("aero", wg, [(0, 60), (199, 60), (199, 0), (0, 0)], two=True)
        sp = [(0.982, 0.029, -0.004), (1.032, 0.026, -0.004), (1.032, 0.026, Wn + 0.004), (0.982, 0.029, Wn + 0.004)]
        add("splitter", sp, [(0, 60), (199, 60), (199, 0), (0, 0)], two=True)
    _mesh_cache[key] = faces
    return faces


# ---------------------------------------------------------------------------
# Paint
# ---------------------------------------------------------------------------
def glyph(text, fill, outlines=(), font=F_BLACK, skew=0.0, size=360, squeeze=1.0):
    """A racing number: fill + stacked outlines (outer first, widths as a fraction of size)."""
    f = ImageFont.truetype(font, size)
    tmp = Image.new("RGBA", (int(size * (len(text) * 0.9 + 1.2)), int(size * 1.8)), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    bb = d.textbbox((0, 0), text, font=f)
    x = (tmp.width - (bb[2] - bb[0])) / 2 - bb[0]
    y = (tmp.height - (bb[3] - bb[1])) / 2 - bb[1]
    for wfrac, col in outlines:
        d.text((x, y), text, font=f, fill=col + (255,), stroke_width=max(1, int(wfrac * size)), stroke_fill=col + (255,))
    d.text((x, y), text, font=f, fill=fill + (255,))
    if skew:
        cy = tmp.height / 2
        tmp = tmp.transform(tmp.size, Image.AFFINE, (1, skew, -skew * cy, 0, 1, 0), Image.BICUBIC)
    tmp = tmp.crop(tmp.getbbox())
    if squeeze != 1.0:
        tmp = tmp.resize((max(1, int(tmp.width * squeeze)), tmp.height), Image.LANCZOS)
    return tmp


def star_pts(cx, cy, r, rot=-math.pi / 2):
    pts = []
    for k in range(10):
        rr = r if k % 2 == 0 else r * 0.42
        a = rot + k * math.pi / 5
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


class Paint:
    """Canvases for one car + drawing helpers in car units (x along, y up, z across)."""

    def __init__(self, st, body, night=False):
        self.st, self.W = st, st["W"]
        self.body = body
        self.side = Image.new("RGBA", SIDE_SZ, body + (255,))
        self.top = Image.new("RGBA", TOP_SZ, body + (255,))
        self.front = Image.new("RGBA", END_SZ, body + (255,))
        self.rear = Image.new("RGBA", END_SZ, body + (255,))
        self.aero = Image.new("RGBA", (200, 61), (28, 28, 32, 255))
        self.splitter = Image.new("RGBA", (200, 61), (24, 24, 26, 255))
        self.ds = ImageDraw.Draw(self.side)
        self.dt = ImageDraw.Draw(self.top)
        self.df = ImageDraw.Draw(self.front)
        self.dr = ImageDraw.Draw(self.rear)
        self.side_glyphs = []          # (img, cx, cy, h)  - pasted on both sides (mirrored on the left)
        self.banner = (30, 30, 34)
        self.rims = [(26, 26, 28)] * 4
        self.rim_ring = None
        self.night = night
        self.window_net = True

    # coordinate helpers
    def S(self, x, y):
        return side_uv(x, y)

    def T(self, x, z):
        return top_uv(x, z)

    def E(self, z, y):
        return end_uv(z, y)

    def spoly(self, pts, col):
        self.ds.polygon([self.S(*p) for p in pts], fill=col + (255,) if len(col) == 3 else col)

    def tpoly(self, pts, col):
        self.dt.polygon([self.T(*p) for p in pts], fill=col + (255,) if len(col) == 3 else col)

    def sline(self, pts, col, w):
        self.ds.line([self.S(*p) for p in pts], fill=col + (255,), width=max(1, int(w / YMAX * SIDE_SZ[1])), joint="curve")

    def tline(self, pts, col, w):
        self.dt.line([self.T(*p) for p in pts], fill=col + (255,), width=max(1, int(w / ZMAX * TOP_SZ[1])), joint="curve")

    def sband(self, y0, y1, col, x0=0.0, x1=1.0):
        self.spoly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col)

    def sellipse(self, cx, cy, rx, ry, col, outline=None, w=0.003):
        a, b = self.S(cx - rx, cy + ry), self.S(cx + rx, cy - ry)
        self.ds.ellipse([a, b], fill=col + (255,) if col else None,
                        outline=(outline + (255,)) if outline else None,
                        width=max(1, int(w / YMAX * SIDE_SZ[1])))

    def srect(self, x0, y0, x1, y1, col, r=0.004, outline=None):
        a, b = self.S(x0, y1), self.S(x1, y0)
        self.ds.rounded_rectangle([a, b], radius=int(r / YMAX * SIDE_SZ[1]), fill=col + (255,),
                                  outline=(outline + (255,)) if outline else None, width=2)

    def trect(self, x0, z0, x1, z1, col, r=0.006, outline=None, w=0.006):
        a, b = self.T(x0, z0), self.T(x1, z1)
        self.dt.rounded_rectangle([a, b], radius=int(r / ZMAX * TOP_SZ[1]), fill=col + (255,),
                                  outline=(outline + (255,)) if outline else None,
                                  width=max(1, int(w / ZMAX * TOP_SZ[1])))

    def tstars(self, x0, x1, z0, z1, n, col, rmin, rmax, seed=1):
        rng = random.Random(seed)
        for _ in range(n):
            x, z = rng.uniform(x0, x1), rng.uniform(z0, z1)
            r = rng.uniform(rmin, rmax)
            cx, cy = self.T(x, z)
            rp = r / ZMAX * TOP_SZ[1]
            self.dt.polygon(star_pts(cx, cy, rp, rot=rng.uniform(0, 1)), fill=col + (255,))

    def sstars(self, x0, x1, y0, y1, n, col, rmin, rmax, seed=1):
        rng = random.Random(seed)
        for _ in range(n):
            x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            r = rng.uniform(rmin, rmax)
            cx, cy = self.S(x, y)
            rp = r / YMAX * SIDE_SZ[1]
            self.ds.polygon(star_pts(cx, cy, rp, rot=rng.uniform(0, 1)), fill=col + (255,))

    def swash(self, x0, x1, yc, h, col, edge=None, lean=0.25):
        """A long script-like swoosh (stands in for a sponsor script)."""
        n = 24
        top, bot = [], []
        for k in range(n + 1):
            t = k / n
            x = x0 + (x1 - x0) * t
            th = h * (0.35 + 0.65 * math.sin(math.pi * min(1.0, t * 1.15)) ** 0.7)
            y = yc + (h * 0.35) * math.sin(t * math.pi * 1.6) * lean
            top.append((x, y + th / 2))
            bot.append((x, y - th / 2))
        pts = top + bot[::-1]
        if edge:
            self.ds.line([self.S(*p) for p in pts + [pts[0]]], fill=edge + (255,), width=10, joint="curve")
        self.spoly(pts, col)

    def side_number(self, text, cx, cy, h, fill, outlines=(), font=F_BLACK, skew=0.12, squeeze=1.0):
        g = glyph(text, fill, outlines, font, skew, squeeze=squeeze)
        self.side_glyphs.append((g, cx, cy, h))

    def roof_number(self, text, cx, cz, h, fill, outlines=(), font=F_BLACK, skew=0.0, squeeze=1.0):
        g = glyph(text, fill, outlines, font, skew, squeeze=squeeze)
        hp = h / ZMAX * TOP_SZ[1]
        g = g.resize((max(1, int(g.width * hp / g.height)), int(hp)), Image.LANCZOS)
        g = g.transpose(Image.FLIP_TOP_BOTTOM)          # reads from the right side of the car
        px, py = self.T(cx, cz)
        self.top.alpha_composite(g, (int(px - g.width / 2), int(py - g.height / 2)))

    def hood_glyph(self, img, cx, cz, h):
        hp = h / ZMAX * TOP_SZ[1]
        g = img.resize((max(1, int(img.width * hp / img.height)), int(hp)), Image.LANCZOS).transpose(Image.FLIP_TOP_BOTTOM)
        px, py = self.T(cx, cz)
        self.top.alpha_composite(g, (int(px - g.width / 2), int(py - g.height / 2)))

    # ------------------------------------------------------------------
    def common(self, contingency_seed=7):
        st, Wn = self.st, self.W
        glass = (40, 50, 66) if not self.night else (22, 28, 40)
        glass_hi = (98, 118, 140) if not self.night else (60, 70, 92)
        # wheel wells
        for xw, yw, rw in st["WHEELS"]:
            self.sellipse(xw, yw + 0.004, rw * 1.18, rw * 1.18, (14, 14, 16))
        # side glass + B pillar + roof rail line
        for poly in (st["DOOR_GLASS"], st["QTR_GLASS"]):
            self.spoly(poly, glass)
            ys = [p[1] for p in poly]
            xs = [p[0] for p in poly]
            # a light reflection stripe across the glass
            x0 = min(xs) + (max(xs) - min(xs)) * 0.30
            self.spoly([(x0, min(ys)), (x0 + 0.030, min(ys)), (x0 + 0.010, max(ys)), (x0 - 0.020, max(ys))], glass_hi)
            self.ds.line([self.S(*p) for p in poly + [poly[0]]], fill=(14, 14, 18, 255), width=5)
        b0, b1 = st["BPILLAR"]
        yb = _f(st["BELT"], 0.4) + 0.004
        self.spoly([(b0, yb), (b1, yb), (b1, 0.255), (b0, 0.255)], (20, 20, 24))
        # contingency decals behind the front wheel + a couple ahead of the rear wheel
        rng = random.Random(contingency_seed)
        pal = [(250, 250, 248), (244, 206, 40), (210, 34, 40), (34, 70, 170), (24, 24, 26), (196, 200, 206),
               (240, 120, 30), (40, 140, 70)]
        xa = st["WHEELS"][1][0] - 0.112
        for r in range(4):
            for c in range(3):
                x0 = xa + c * 0.026
                y0 = 0.052 + r * 0.019
                col = rng.choice(pal)
                self.srect(x0, y0, x0 + 0.023, y0 + 0.016, col, r=0.002)
                if col in ((250, 250, 248), (244, 206, 40)):
                    self.sline([(x0 + 0.004, y0 + 0.008), (x0 + 0.019, y0 + 0.008)], rng.choice(pal[2:5]), 0.004)
        xr = st["WHEELS"][0][0] + 0.090
        for c in range(2):
            self.srect(xr + c * 0.026, 0.052, xr + c * 0.026 + 0.023, 0.068, rng.choice(pal), r=0.002)
        # top: rear glass, windshield (+ banner), roof rails, roof flaps
        r0, r1 = st["RGLASS"]
        w0, w1 = st["WSHIELD"]
        zi = st["INSET"][0] + 0.010
        self.tpoly([(r0, zi), (r1, zi), (r1, Wn - zi), (r0, Wn - zi)], glass)
        self.tpoly([(w0, zi), (w1, zi), (w1, Wn - zi), (w0, Wn - zi)], glass)
        for z0 in (0.30, 0.62):
            self.tpoly([(r0 + 0.03, Wn * z0), (r0 + 0.06, Wn * z0), (r1 - 0.02, Wn * (z0 + 0.08)), (r1 - 0.05, Wn * (z0 + 0.08))], glass_hi)
            self.tpoly([(w0 + 0.03, Wn * z0), (w0 + 0.05, Wn * z0), (w1 - 0.02, Wn * (z0 + 0.07)), (w1 - 0.04, Wn * (z0 + 0.07))], glass_hi)
        self.tpoly([(w0, zi), (w0 + 0.022, zi), (w0 + 0.022, Wn - zi), (w0, Wn - zi)], self.banner)
        ro0, ro1 = st["ROOF"]
        zr = st["INSET"][1] + 0.008
        self.tline([(ro0 + 0.004, zr), (ro1 - 0.004, zr)], (30, 30, 34), 0.005)
        self.tline([(ro0 + 0.004, Wn - zr), (ro1 - 0.004, Wn - zr)], (30, 30, 34), 0.005)
        # nose: headlight decals + grille; tail: taillight decals
        hl = (214, 218, 224) if not self.night else (240, 236, 210)
        for z0, z1 in ((0.035, 0.115), (Wn - 0.115, Wn - 0.035)):
            self.tpoly([(0.958, z0), (0.992, z0 + 0.008), (0.992, z1 - 0.008), (0.958, z1)], hl)
            self.dt.line([self.T(0.958, z0), self.T(0.992, z0 + 0.008), self.T(0.992, z1 - 0.008), self.T(0.958, z1),
                          self.T(0.958, z0)], fill=(20, 20, 24, 255), width=4)
        self.tpoly([(0.972, Wn * 0.36), (0.997, Wn * 0.38), (0.997, Wn * 0.62), (0.972, Wn * 0.64)], (22, 22, 26))
        for z0, z1 in ((0.025, 0.105), (Wn - 0.105, Wn - 0.025)):
            self.tpoly([(0.0, z0), (0.022, z0), (0.022, z1), (0.0, z1)], (200, 30, 30))
        # front air dam + rear bumper lower
        self.df.rectangle([self.E(0, 0.050), self.E(ZMAX, 0.0)], fill=(18, 18, 20, 255))
        self.dr.rectangle([self.E(0, 0.062), self.E(ZMAX, 0.0)], fill=(22, 22, 24, 255))
        # hood + deck pins
        for z in (0.06, Wn - 0.06):
            for x in (0.94, 0.03):
                cx, cy = self.T(x, z)
                self.dt.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(170, 174, 180, 255), outline=(30, 30, 34, 255))

    def finish(self):
        """Gloss, then the numbers on both sides; returns the texture set."""
        st = self.st
        # soft highlight along the top of the sides and down the middle of the hood/roof
        hl = Image.new("RGBA", SIDE_SZ, (0, 0, 0, 0))
        hd = ImageDraw.Draw(hl)
        yb = _f(st["BELT"], 0.4)
        for k in range(12):
            y = yb - 0.002 - k * 0.0025
            a = int(34 * (1 - k / 12))
            hd.line([self.S(0.03, y), self.S(0.96, y)], fill=(255, 255, 255, a), width=8)
        self.side.alpha_composite(hl)
        sideL = self.side.copy()
        for g, cx, cy, h in self.side_glyphs:
            hp = h / YMAX * SIDE_SZ[1]
            gi = g.resize((max(1, int(g.width * hp / g.height)), int(hp)), Image.LANCZOS)
            px, py = self.S(cx, cy)
            self.side.alpha_composite(gi, (int(px - gi.width / 2), int(py - gi.height / 2)))
            gl = gi.transpose(Image.FLIP_LEFT_RIGHT)
            sideL.alpha_composite(gl, (int(px - gl.width / 2), int(py - gl.height / 2)))
        # driver's side: window net over the door glass, fuel filler on the quarter
        if self.window_net:
            dl = ImageDraw.Draw(sideL)
            poly = st["DOOR_GLASS"]
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            for k in range(9):
                x = min(xs) + 0.012 + k * 0.016
                if x < max(xs) - 0.03:
                    dl.line([self.S(x, min(ys) + 0.004), self.S(x, max(ys) - 0.006)], fill=(10, 10, 12, 255), width=4)
            for k in range(4):
                y = min(ys) + 0.012 + k * 0.014
                dl.line([self.S(min(xs) + 0.004, y), self.S(min(xs) + 0.14, y)], fill=(10, 10, 12, 255), width=4)
        cx, cy = self.S(0.12, _f(st["BELT"], 0.12) - 0.018)
        ImageDraw.Draw(sideL).ellipse([cx - 13, cy - 13, cx + 13, cy + 13], fill=(30, 30, 34, 255))
        tx = dict(sideR=self.side, sideL=sideL, top=self.top, front=self.front, rear=self.rear, aero=self.aero,
                  splitter=self.splitter)
        return tx


# ---------------------------------------------------------------------------
# The cars
# ---------------------------------------------------------------------------
RED_BUD = (204, 22, 36)
NAVY = (22, 34, 92)
WHITE = (246, 246, 244)
BLACK = (16, 16, 18)


def _red_top_line(P, yr, col, edge=None):
    poly = [(x, y) for x, y in yr] + [(1.0, 0.30), (0.0, 0.30)]
    P.spoly(poly, col)
    if edge:
        P.sline(yr, edge, 0.0035)


def car_8_bod(night=False):
    """Dale Jr., 2004 Daytona 500 winner - the Born On Date Bud car: white body, red top,
    big red 8 (white + navy outline) with navy speed lines toward the nose."""
    P = Paint(GEN4, WHITE, night)
    P.top.paste(RED_BUD + (255,), (0, 0, TOP_SZ[0], TOP_SZ[1]))
    yr = [(0.0, 0.116), (0.03, 0.132), (0.08, 0.150), (0.15, 0.166), (0.22, 0.171), (0.62, 0.171), (0.70, 0.160),
          (0.80, 0.142), (0.88, 0.126), (0.93, 0.114), (0.97, 0.097), (1.0, 0.082)]
    _red_top_line(P, yr, RED_BUD, NAVY)
    P.front.paste(RED_BUD + (255,), (0, 0, END_SZ[0], int(END_SZ[1] * 0.35)))
    P.rear.paste(RED_BUD + (255,), (0, 0, END_SZ[0], int(END_SZ[1] * 0.25)))
    P.aero.paste(RED_BUD + (255,), (0, 0, 200, 61))
    P.banner = RED_BUD
    P.common(contingency_seed=8)
    # rear quarter: red script swash (no lettering) over white
    P.swash(0.055, 0.315, 0.116, 0.034, RED_BUD, edge=WHITE, lean=0.5)
    P.sline([(0.065, 0.098), (0.30, 0.098)], NAVY, 0.003)
    # small associate decals
    P.srect(0.38, 0.043, 0.43, 0.057, RED_BUD, r=0.002)
    P.sellipse(0.322, 0.074, 0.016, 0.011, (30, 64, 168), outline=WHITE)
    P.srect(0.090, 0.056, 0.150, 0.084, (18, 18, 20), r=0.003)
    # navy speed lines ahead of the 8 (drawn first so the number sits on top)
    for y in (0.074, 0.108, 0.142):
        P.spoly([(0.500, y - 0.0068), (0.600, y - 0.0068), (0.600, y + 0.0068), (0.500, y + 0.0068)], NAVY)
    P.sellipse(0.600, 0.108, 0.021, 0.0408, None, outline=NAVY, w=0.0125)
    P.spoly([(0.575, 0.058), (0.600, 0.058), (0.600, 0.158), (0.575, 0.158)], WHITE)
    for y in (0.074, 0.108, 0.142):
        P.spoly([(0.572, y - 0.0068), (0.602, y - 0.0068), (0.602, y + 0.0068), (0.572, y + 0.0068)], NAVY)
    P.side_number("8", 0.452, 0.108, 0.126, RED_BUD, [(0.11, NAVY), (0.055, WHITE)], F_BLACK, skew=0.14)
    # hood: the Born On Date label - a white rounded panel, navy border, red block, navy date rule
    P.trect(0.715, 0.105, 0.875, 0.277, WHITE, r=0.012, outline=NAVY, w=0.007)
    P.trect(0.735, 0.135, 0.800, 0.247, RED_BUD, r=0.008)
    P.tline([(0.818, 0.135), (0.818, 0.247)], NAVY, 0.008)
    P.tline([(0.838, 0.150), (0.838, 0.232)], RED_BUD, 0.006)
    P.roof_number("8", 0.430, P.W / 2, 0.165, WHITE, [(0.10, NAVY)])
    P.rims = [(22, 22, 24)] * 4
    P.rim_ring = RED_BUD
    return P


def car_3_98(night=False):
    """Dale Sr., 1998 - black Goodwrench car, white 3 with red outline, red left-front wheel."""
    P = Paint(GEN4, BLACK, night)
    P.aero.paste((12, 12, 14, 255), (0, 0, 200, 61))
    P.banner = (210, 30, 36)
    P.sband(0.149, 0.154, (206, 30, 36))
    P.sband(0.047, 0.052, (186, 190, 198))
    P.common(contingency_seed=3)
    P.swash(0.06, 0.30, 0.118, 0.026, (196, 200, 208), edge=(206, 30, 36), lean=0.6)
    # hood: a red script swoosh over a short white bar (stands in for the hood script)
    P.trect(0.735, 0.12, 0.79, 0.26, (236, 236, 240), r=0.01)
    pts = []
    for k in range(30):
        t = k / 29
        pts.append((0.80 + 0.11 * t, P.W / 2 + 0.08 * math.sin(t * math.pi * 2.2) * (1 - 0.4 * t)))
    P.tline(pts, (206, 30, 36), 0.028)
    P.side_number("3", 0.468, 0.108, 0.120, WHITE, [(0.075, (206, 30, 36))], F_POP, skew=0.10)
    P.roof_number("3", 0.430, P.W / 2, 0.170, WHITE, [(0.075, (206, 30, 36))], F_POP)
    # rims: rear-right, front-right, rear-left, front-left (driver's front is red)
    P.rims = [(24, 24, 26), (24, 24, 26), (24, 24, 26), (214, 30, 36)]
    return P


def car_8_01(night=False):
    """Dale Jr., July 2001 - the white baseball Bud car."""
    P = Paint(GEN4, WHITE, night)
    P.sband(0.036, 0.060, RED_BUD)
    P.sband(0.150, 0.155, RED_BUD)
    P.aero.paste(RED_BUD + (255,), (0, 0, 200, 61))
    P.banner = RED_BUD
    P.common(contingency_seed=81)
    P.swash(0.06, 0.32, 0.116, 0.032, RED_BUD, edge=(20, 20, 24), lean=0.5)
    # a baseball on the quarter
    P.sellipse(0.20, 0.140, 0.016, 0.016, (250, 250, 250), outline=(140, 140, 140), w=0.002)
    for sgn in (-1, 1):
        cx, cy = P.S(0.20 + sgn * 0.009, 0.140)
        r = 0.012 / YMAX * SIDE_SZ[1]
        P.ds.arc([cx - r, cy - r, cx + r, cy + r], 120 if sgn < 0 else -60, 240 if sgn < 0 else 60, fill=(210, 30, 36, 255), width=3)
    P.trect(0.72, 0.11, 0.88, 0.272, RED_BUD, r=0.012, outline=WHITE, w=0.006)
    P.trect(0.745, 0.15, 0.855, 0.232, (250, 250, 248), r=0.008)
    P.side_number("8", 0.462, 0.108, 0.118, RED_BUD, [(0.10, (18, 18, 20)), (0.05, WHITE)], F_BLACK, skew=0.14)
    P.roof_number("8", 0.430, P.W / 2, 0.165, RED_BUD, [(0.09, (18, 18, 20))])
    P.rims = [(22, 22, 24)] * 4
    return P


def car_15_01(night=False):
    """Michael Waltrip, July 2001 - the navy NAPA stars car."""
    NV = (20, 30, 86)
    P = Paint(GEN4, NV, night)
    P.sband(0.036, 0.050, (206, 34, 40))
    P.sband(0.050, 0.057, WHITE)
    P.sband(0.057, 0.062, (232, 118, 36))
    P.aero.paste((236, 196, 40, 255), (0, 0, 200, 61))
    P.banner = (240, 200, 40)
    P.tstars(0.66, 0.99, 0.02, P.W - 0.02, 26, WHITE, 0.010, 0.020, seed=15)
    P.tstars(0.34, 0.52, 0.07, P.W - 0.07, 6, WHITE, 0.008, 0.013, seed=16)
    P.tstars(0.0, 0.16, 0.02, P.W - 0.02, 10, WHITE, 0.008, 0.016, seed=17)
    P.sstars(0.66, 0.97, 0.07, 0.16, 9, WHITE, 0.006, 0.011, seed=18)
    P.common(contingency_seed=15)
    # hood: the yellow lozenge (no lettering), blue border
    cx, cz = 0.80, P.W / 2
    loz = [(cx - 0.075, cz), (cx - 0.045, cz - 0.075), (cx + 0.045, cz - 0.075), (cx + 0.075, cz),
           (cx + 0.045, cz + 0.075), (cx - 0.045, cz + 0.075)]
    P.tpoly(loz, (32, 60, 160))
    loz2 = [(cx - 0.062, cz), (cx - 0.037, cz - 0.062), (cx + 0.037, cz - 0.062), (cx + 0.062, cz),
            (cx + 0.037, cz + 0.062), (cx - 0.037, cz + 0.062)]
    P.tpoly(loz2, (246, 200, 40))
    P.swash(0.06, 0.30, 0.118, 0.026, (246, 200, 40), edge=(32, 60, 160), lean=0.3)
    P.side_number("15", 0.470, 0.108, 0.112, WHITE, [(0.10, (240, 196, 40)), (0.05, (206, 34, 40))], F_BLACK, skew=0.10,
                  squeeze=0.9)
    P.roof_number("15", 0.430, P.W / 2, 0.150, WHITE, [(0.08, (206, 34, 40))], squeeze=0.9)
    P.rims = [(22, 22, 24)] * 4
    return P


# --- 2004 field (best guesses until reference photos arrive) -------------------
def car_24_04(night=False):
    NV = (16, 28, 84)
    P = Paint(GEN4, NV, night)
    P.aero.paste((16, 28, 84, 255), (0, 0, 200, 61))
    P.banner = (240, 200, 40)
    flame_cols = [(210, 36, 28), (238, 112, 28), (250, 204, 50)]
    # flames licking back from the nose on the sides and over the hood
    rng = random.Random(24)
    for layer, col in enumerate(flame_cols):
        sc = 1.0 - layer * 0.22
        pts = [(1.0, 0.04)]
        x = 1.0
        k = 0
        while x > 0.60 + layer * 0.06:
            x -= 0.035
            tip = x - rng.uniform(0.04, 0.10) * sc
            pts.append((tip, 0.10 + 0.05 * math.sin(k * 1.7) * sc))
            pts.append((x - 0.01, 0.09 + 0.02 * (k % 2)))
            k += 1
        pts.append((x, 0.04))
        P.spoly(pts, col)
        tp = [(1.0, 0.02)]
        x = 1.0
        k = 0
        while x > 0.70 + layer * 0.05:
            x -= 0.03
            tp.append((x - rng.uniform(0.03, 0.08) * sc, 0.06 + k * 0.045))
            tp.append((x, 0.08 + k * 0.045))
            k += 1
            if k > 6:
                break
        tp.append((1.0, P.W - 0.02))
        P.tpoly(tp, col)
    P.common(contingency_seed=24)
    P.side_number("24", 0.462, 0.108, 0.112, (250, 210, 40), [(0.10, NV), (0.06, (210, 36, 28))], F_BLACK,
                  skew=0.10, squeeze=0.88)
    P.roof_number("24", 0.430, P.W / 2, 0.150, (250, 210, 40), [(0.08, (210, 36, 28))], squeeze=0.9)
    P.rims = [(30, 30, 34)] * 4
    return P


def car_48_04(night=False):
    BL = (26, 70, 168)
    P = Paint(GEN4, BL, night)
    P.sband(0.036, 0.085, (196, 202, 210))
    P.sline([(0.0, 0.085), (1.0, 0.085)], (255, 255, 255), 0.004)
    P.aero.paste((196, 202, 210, 255), (0, 0, 200, 61))
    P.banner = (250, 250, 250)
    P.common(contingency_seed=48)
    P.trect(0.72, 0.10, 0.88, 0.28, (196, 202, 210), r=0.01)
    P.trect(0.74, 0.13, 0.86, 0.25, BL, r=0.008)
    P.side_number("48", 0.468, 0.110, 0.112, WHITE, [(0.10, (18, 18, 22))], F_BLACK, skew=0.12, squeeze=0.9)
    P.roof_number("48", 0.430, P.W / 2, 0.150, WHITE, [(0.08, (18, 18, 22))], squeeze=0.9)
    return P


def car_20_04(night=False):
    OR = (240, 116, 26)
    P = Paint(GEN4, OR, night)
    P.sband(0.036, 0.062, (20, 20, 22))
    P.sband(0.062, 0.068, WHITE)
    P.aero.paste(OR + (255,), (0, 0, 200, 61))
    P.banner = WHITE
    P.common(contingency_seed=20)
    P.trect(0.73, 0.12, 0.87, 0.262, WHITE, r=0.006)
    P.trect(0.745, 0.135, 0.855, 0.247, OR, r=0.004)
    P.side_number("20", 0.468, 0.110, 0.112, WHITE, [(0.10, (20, 20, 22))], F_BLACK, skew=0.12, squeeze=0.9)
    P.roof_number("20", 0.430, P.W / 2, 0.150, WHITE, [(0.08, (20, 20, 22))], squeeze=0.9)
    return P


def car_17_04(night=False):
    YE = (246, 198, 28)
    P = Paint(GEN4, YE, night)
    P.sband(0.036, 0.075, (20, 20, 22))
    P.top.paste((20, 20, 22, 255), (int(TOP_SZ[0] * 0.66), 0, TOP_SZ[0], TOP_SZ[1]))
    P.aero.paste((20, 20, 22, 255), (0, 0, 200, 61))
    P.banner = YE
    P.common(contingency_seed=17)
    P.trect(0.74, 0.13, 0.86, 0.25, YE, r=0.006)
    P.side_number("17", 0.468, 0.112, 0.112, (20, 20, 22), [(0.08, WHITE)], F_BLACK, skew=0.12, squeeze=0.9)
    P.roof_number("17", 0.430, P.W / 2, 0.150, (20, 20, 22), [(0.06, WHITE)], squeeze=0.9)
    return P


def car_6_04(night=False):
    BL = (36, 88, 190)
    P = Paint(GEN4, BL, night)
    pts = [(x, 0.085 + 0.02 * math.sin(x * 9)) for x in np.linspace(0, 1, 30)]
    P.spoly(pts + [(1.0, 0.036), (0.0, 0.036)], (130, 178, 236))
    P.aero.paste(BL + (255,), (0, 0, 200, 61))
    P.banner = WHITE
    P.common(contingency_seed=6)
    P.trect(0.73, 0.11, 0.87, 0.27, (130, 178, 236), r=0.02)
    P.side_number("6", 0.468, 0.112, 0.116, WHITE, [(0.10, (16, 30, 80))], F_BLACK, skew=0.12)
    P.roof_number("6", 0.430, P.W / 2, 0.160, WHITE, [(0.08, (16, 30, 80))])
    return P


def car_49_04(night=False):
    P = Paint(GEN4, WHITE, night)
    P.sband(0.036, 0.080, (28, 70, 160))
    P.sband(0.080, 0.086, (206, 34, 40))
    P.aero.paste((28, 70, 160, 255), (0, 0, 200, 61))
    P.banner = (28, 70, 160)
    P.common(contingency_seed=49)
    P.trect(0.72, 0.11, 0.87, 0.27, (28, 70, 160), r=0.01)
    P.side_number("49", 0.468, 0.115, 0.108, (28, 70, 160), [(0.08, (246, 200, 40))], F_BLACK, skew=0.12, squeeze=0.9)
    P.roof_number("49", 0.430, P.W / 2, 0.150, (28, 70, 160), [(0.06, (246, 200, 40))], squeeze=0.9)
    return P


def car_2_04(night=False):
    NV = (20, 36, 96)
    P = Paint(GEN4, NV, night)
    P.sband(0.120, 0.160, WHITE, x0=0.0, x1=1.0)
    P.aero.paste(NV + (255,), (0, 0, 200, 61))
    P.banner = WHITE
    P.common(contingency_seed=2)
    P.trect(0.72, 0.11, 0.88, 0.27, WHITE, r=0.012)
    P.side_number("2", 0.468, 0.100, 0.112, (236, 196, 72), [(0.10, (20, 20, 24))], F_BLACK, skew=0.12)
    P.roof_number("2", 0.430, P.W / 2, 0.160, (236, 196, 72), [(0.08, (20, 20, 24))])
    return P


# --- 2009 Coke Zero 400 (from Kevin's photos) ------------------------------------
def car_18_09(night=False):
    GR = (70, 192, 60)
    P = Paint(COT, GR, night)
    P.sband(0.036, 0.058, (18, 40, 20))
    # dark green lightning streaks along the side and hood
    rng = random.Random(18)
    for k in range(7):
        x = rng.uniform(0.04, 0.9)
        y = rng.uniform(0.07, 0.17)
        pts = [(x, y), (x + 0.05, y + 0.012), (x + 0.035, y + 0.002), (x + 0.10, y + 0.018), (x + 0.07, y - 0.004),
               (x + 0.02, y - 0.012)]
        P.spoly(pts, (28, 120, 40))
        P.sline([(x + 0.01, y + 0.004), (x + 0.07, y + 0.014)], (214, 230, 60), 0.0025)
    for k in range(5):
        x = rng.uniform(0.66, 0.92)
        z = rng.uniform(0.05, 0.30)
        P.tpoly([(x, z), (x + 0.06, z + 0.02), (x + 0.04, z + 0.03), (x + 0.09, z + 0.06), (x + 0.01, z + 0.02)], (28, 120, 40))
    P.aero.paste((16, 16, 18, 255), (0, 0, 200, 61))
    P.banner = (24, 80, 30)
    P.common(contingency_seed=18)
    P.swash(0.07, 0.31, 0.140, 0.020, (250, 250, 248), edge=(18, 40, 20), lean=0.2)
    P.side_number("18", 0.470, 0.112, 0.118, (222, 30, 30), [(0.12, (16, 16, 18)), (0.07, (250, 214, 40))], F_BLACK,
                  skew=0.14, squeeze=0.9)
    P.roof_number("18", 0.440, P.W / 2, 0.160, (222, 30, 30), [(0.10, (16, 16, 18)), (0.06, (250, 214, 40))], squeeze=0.9)
    return P


def car_9_09(night=False):
    RD = (200, 22, 32)
    P = Paint(COT, RD, night)
    P.sband(0.036, 0.056, (16, 16, 18))
    P.aero.paste((16, 16, 18, 255), (0, 0, 200, 61))
    P.banner = WHITE
    P.common(contingency_seed=9)
    P.swash(0.06, 0.32, 0.130, 0.034, WHITE, edge=(16, 16, 18), lean=0.5)
    pts = [(0.70 + 0.2 * t, P.W / 2 + 0.07 * math.sin(t * 5)) for t in np.linspace(0, 1, 25)]
    P.tline(pts, WHITE, 0.03)
    P.side_number("9", 0.470, 0.112, 0.122, WHITE, [(0.10, (16, 16, 18))], F_BLACK, skew=0.14)
    P.roof_number("9", 0.440, P.W / 2, 0.165, WHITE, [(0.09, (16, 16, 18))])
    return P


def car_20_09(night=False):
    OR = (240, 112, 24)
    P = Paint(COT, OR, night)
    P.sband(0.036, 0.060, (16, 16, 18))
    P.spoly([(0.05, 0.125), (0.95, 0.140), (0.95, 0.152), (0.05, 0.139)], WHITE)
    P.sline([(0.05, 0.123), (0.95, 0.138)], (16, 16, 18), 0.003)
    P.aero.paste((16, 16, 18, 255), (0, 0, 200, 61))
    P.banner = OR
    P.common(contingency_seed=29)
    P.trect(0.72, 0.12, 0.86, 0.27, WHITE, r=0.006)
    P.trect(0.735, 0.135, 0.845, 0.255, OR, r=0.004)
    P.side_number("20", 0.470, 0.100, 0.112, WHITE, [(0.10, (16, 16, 18))], F_BLACK, skew=0.12, squeeze=0.9)
    P.roof_number("20", 0.440, P.W / 2, 0.155, WHITE, [(0.09, (16, 16, 18))], squeeze=0.9)
    return P


def car_39_09(night=False):
    BK = (24, 24, 22)
    GO = (198, 162, 82)
    P = Paint(COT, BK, night)
    P.sband(0.060, 0.066, GO)
    P.sband(0.072, 0.075, GO)
    P.aero.paste((14, 14, 14, 255), (0, 0, 200, 61))
    P.banner = GO
    P.common(contingency_seed=39)
    cx, cy = P.T(0.80, P.W / 2)
    r = 0.07 / ZMAX * TOP_SZ[1]
    P.dt.polygon(star_pts(cx, cy, r, rot=0), outline=GO + (255,), width=10)
    P.swash(0.06, 0.30, 0.130, 0.022, GO, lean=0.2)
    P.side_number("39", 0.470, 0.112, 0.112, (212, 176, 92), [(0.07, WHITE)], F_BLACK, skew=0.12, squeeze=0.88)
    P.roof_number("39", 0.440, P.W / 2, 0.150, (212, 176, 92), [(0.06, WHITE)], squeeze=0.88)
    return P


def car_14_09(night=False):
    P = Paint(COT, WHITE, night)
    P.sband(0.036, 0.070, (24, 58, 152))
    P.sband(0.070, 0.077, (210, 28, 36))
    P.aero.paste((16, 16, 18, 255), (0, 0, 200, 61))
    P.banner = (24, 58, 152)
    P.common(contingency_seed=14)
    P.trect(0.72, 0.12, 0.87, 0.27, (246, 186, 44), r=0.04)
    P.tline([(0.73, 0.14), (0.86, 0.14)], (210, 28, 36), 0.02)
    P.tline([(0.73, 0.25), (0.86, 0.25)], (24, 58, 152), 0.02)
    P.side_number("14", 0.470, 0.115, 0.112, (24, 58, 152), [(0.10, (210, 28, 36)), (0.05, WHITE)], F_BLACK, skew=0.12,
                  squeeze=0.9)
    P.roof_number("14", 0.440, P.W / 2, 0.150, (24, 58, 152), [(0.08, (210, 28, 36))], squeeze=0.9)
    return P


def car_6_09(night=False):
    BR = (66, 44, 28)
    GO = (232, 172, 52)
    P = Paint(COT, BR, night)
    P.sband(0.036, 0.058, (22, 18, 14))
    P.spoly([(0.08, 0.140), (0.95, 0.150), (0.95, 0.158), (0.08, 0.148)], GO)
    P.aero.paste((16, 16, 18, 255), (0, 0, 200, 61))
    P.banner = GO
    P.common(contingency_seed=66)
    P.trect(0.73, 0.13, 0.86, 0.26, GO, r=0.03)
    P.side_number("6", 0.470, 0.108, 0.118, GO, [(0.08, WHITE)], F_BLACK, skew=0.12)
    P.roof_number("6", 0.440, P.W / 2, 0.160, GO, [(0.07, WHITE)])
    return P


def car_78_09(night=False):
    P = Paint(COT, (20, 20, 24), night)
    P.sband(0.036, 0.080, (34, 76, 176))
    P.aero.paste((16, 16, 18, 255), (0, 0, 200, 61))
    P.banner = (34, 76, 176)
    P.common(contingency_seed=78)
    P.side_number("78", 0.470, 0.115, 0.112, (226, 34, 40), [(0.10, WHITE)], F_BLACK, skew=0.14, squeeze=0.88)
    P.roof_number("78", 0.440, P.W / 2, 0.150, (226, 34, 40), [(0.08, WHITE)], squeeze=0.88)
    return P


CARS = dict(c8_04=car_8_bod, c24_04=car_24_04, c48_04=car_48_04, c20_04=car_20_04, c17_04=car_17_04,
            c6_04=car_6_04, c49_04=car_49_04, c2_04=car_2_04, c3_98=car_3_98, c8_01=car_8_01, c15_01=car_15_01,
            c18_09=car_18_09, c9_09=car_9_09, c20_09=car_20_09, c39_09=car_39_09, c14_09=car_14_09,
            c6_09=car_6_09, c78_09=car_78_09)
_tex_cache = {}


def textures(name, night):
    key = (name, night)
    if key not in _tex_cache:
        P = CARS[name](night)
        tx = P.finish()
        _tex_cache[key] = dict(tx=tx, P=P, mips={})
    return _tex_cache[key]


def _mip(entry, scale):
    lvl = 1.0
    while lvl / 2 >= scale and lvl > 1 / 32:
        lvl /= 2
    if lvl not in entry["mips"]:
        if lvl == 1.0:
            entry["mips"][lvl] = entry["tx"]
        else:
            entry["mips"][lvl] = {k: v.resize((max(2, int(v.width * lvl)), max(2, int(v.height * lvl))), Image.LANCZOS)
                                  for k, v in entry["tx"].items()}
    return lvl, entry["mips"][lvl]


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------
def _persp_coeffs(dst, src):
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); B.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); B.append(v)
    try:
        return np.linalg.solve(np.array(A, float), np.array(B, float))
    except np.linalg.LinAlgError:
        return None


LIGHT = np.array([-0.30, 1.0, -0.55])
LIGHT = LIGHT / np.linalg.norm(LIGHT)


def render_car(dst, name, X, Z, heading, E=2.4, night=False, lift=0.0, roll=0.0, pitch=0.0, K=4,
               shadow=True, outline=0.75, dim=1.0, extra_ink=None):
    """Draw car `name` onto the 2x scene layer `dst`. X/Z = car centre on the ground (m),
    heading in radians (0 = toward +X, i.e. left to right down the frontstretch)."""
    ent = textures(name, night)
    st = ent["P"].st
    Wn = st["W"]
    Lm = 5.1 * E
    fx, fz = math.cos(heading), math.sin(heading)
    rx, rz = math.sin(heading), -math.cos(heading)        # car's right side direction
    cq, sq_ = math.cos(roll), math.sin(roll)
    cp, sp_ = math.cos(pitch), math.sin(pitch)

    def world(x, y, z):
        a = (x - 0.5) * Lm
        b = y * Lm
        c = (z - Wn / 2) * Lm
        b, c = b * cq - c * sq_, b * sq_ + c * cq
        a, b = a * cp - b * sp_, a * sp_ + b * cp
        return np.array([X + a * fx - c * rx, b + lift, Z + a * fz - c * rz])

    faces = build_mesh(st)
    cam = np.array([0.0, Wd.CAM_Y, 0.0])
    ctr = world(0.5, 0.12, Wn / 2)
    items = []
    for f in faces:
        wp = [world(*p) for p in f["p"]]
        n = np.cross(wp[1] - wp[0], wp[3] - wp[0])
        if np.linalg.norm(n) < 1e-9:
            n = np.cross(wp[2] - wp[0], wp[3] - wp[0])
        nn = np.linalg.norm(n)
        if nn < 1e-12:
            continue
        n = n / nn
        fc = sum(wp) / 4.0
        if np.dot(n, fc - ctr) < 0:
            n = -n
        facing = np.dot(n, cam - fc)
        if facing <= 0 and not f["two"]:
            continue
        if f["two"] and facing < 0:
            n = -n
        items.append((float(np.linalg.norm(fc - cam)), "face", f, wp, n))
    for i, (xw, yw, rw) in enumerate(st["WHEELS"] * 2):
        side = 0 if i < 2 else 1
        z = -0.006 if side == 0 else Wn + 0.006
        cw = world(xw, yw, z)
        nrm = np.array([rx, 0.0, rz]) * (1 if side == 0 else -1)
        if np.dot(nrm, cam - cw) <= 0:
            continue
        ring = [world(xw + rw * math.cos(t), yw + rw * math.sin(t), z) for t in np.linspace(0, 2 * math.pi, 28, endpoint=False)]
        items.append((float(np.linalg.norm(cw - cam)) - 0.06 * Lm, "wheel", (i, xw, yw, rw, z), ring, nrm))
    if not items:
        return
    # screen box
    allw = [world(x, y, z) for x in (-0.02, 1.04) for y in (0.0, 0.27) for z in (-0.01, Wn + 0.01)]
    pts = [Wd.project(*p) for p in allw]
    minx = min(p[0] for p in pts) - 4
    maxx = max(p[0] for p in pts) + 4
    miny = min(p[1] for p in pts) - 4
    maxy = max(p[1] for p in pts) + 4
    if maxx < 0 or minx > Wd.W or maxy < 0 or miny > Wd.H:
        return
    ox, oy = math.floor(minx), math.floor(miny)
    bw, bh = int(math.ceil(maxx - ox)) + 1, int(math.ceil(maxy - oy)) + 1
    lay = Image.new("RGBA", (bw * K, bh * K), (0, 0, 0, 0))

    def S(p):
        x, y = Wd.project(*p)
        return ((x - ox) * K, (y - oy) * K)

    fpx = S(world(1.0, 0.1, Wn / 2))
    rpx = S(world(0.0, 0.1, Wn / 2))
    car_len_px = max(8.0, math.hypot(fpx[0] - rpx[0], fpx[1] - rpx[1]) + 0.3 * bw * K)
    lvl, tx = _mip(ent, min(1.0, 2.2 * car_len_px / SIDE_SZ[0]))
    items.sort(key=lambda t: -t[0])
    for dist, kind, f, wp, n in items:
        if kind == "face":
            sp = [S(p) for p in wp]
            xs = [p[0] for p in sp]
            ys = [p[1] for p in sp]
            area = 0.5 * abs(sum(xs[i] * ys[(i + 1) % 4] - xs[(i + 1) % 4] * ys[i] for i in range(4)))
            if area < 2.0:
                continue
            x0, y0 = int(math.floor(min(xs))) - 1, int(math.floor(min(ys))) - 1
            x1, y1 = int(math.ceil(max(xs))) + 1, int(math.ceil(max(ys))) + 1
            w, h = x1 - x0, y1 - y0
            if w < 1 or h < 1:
                continue
            src = [(u * lvl, v * lvl) for u, v in f["uv"]]
            cf = _persp_coeffs([(x - x0, y - y0) for x, y in sp], src)
            if cf is None:
                continue
            tex = tx[f["tex"]]
            patch = tex.transform((w, h), Image.PERSPECTIVE, tuple(cf), Image.BILINEAR)
            shade = (0.64 + 0.38 * max(0.0, float(np.dot(n, LIGHT)))) * dim
            if night:
                shade *= 0.93
            if f["kind"] == "cab" and f["tex"] == "top":
                shade *= 1.02
            arr = np.asarray(patch).astype(np.float32)
            arr[..., :3] *= shade
            patch = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
            m = Image.new("L", (w, h), 0)
            ImageDraw.Draw(m).polygon([(x - x0, y - y0) for x, y in sp], fill=255, outline=255, width=2)
            lay.paste(patch, (x0, y0), m)
        else:
            i, xw, yw, rw, z = f
            ring = [S(p) for p in wp]
            d = ImageDraw.Draw(lay)
            tire = (26, 26, 28, 255)
            d.polygon(ring, fill=tire)
            cxy = S(world(xw, yw, z))
            def sub(r):
                return [S(world(xw + r * math.cos(t), yw + r * math.sin(t), z)) for t in np.linspace(0, 2 * math.pi, 24, endpoint=False)]
            d.polygon(sub(rw * 0.90), fill=(40, 40, 44, 255))
            P = ent["P"]
            rim = P.rims[i % 4]
            if P.rim_ring:
                d.polygon(sub(rw * 0.66), fill=P.rim_ring + (255,))
                d.polygon(sub(rw * 0.56), fill=rim + (255,))
            else:
                d.polygon(sub(rw * (0.70 if sum(rim) > 120 else 0.62)), fill=rim + (255,))
            d.polygon(sub(rw * 0.24), fill=tuple(max(0, c - 14) for c in rim) + (255,))
            rr = abs(ring[0][0] - cxy[0]) + abs(ring[7][1] - cxy[1])
            if rr > 30:
                for k in range(5):
                    t = k * 2 * math.pi / 5
                    lp = S(world(xw + rw * 0.40 * math.cos(t), yw + rw * 0.40 * math.sin(t), z))
                    d.ellipse([lp[0] - 2, lp[1] - 2, lp[0] + 2, lp[1] + 2], fill=(200, 200, 204, 255))
    # crisp edges along the belt line + roofline on whichever side faces us
    d = ImageDraw.Draw(lay)
    for zside, nrm in ((0.0, np.array([rx, 0, rz])), (Wn, -np.array([rx, 0, rz]))):
        mid = world(0.5, 0.12, zside)
        if np.dot(nrm, cam - mid) > 0:
            belt = [S(world(x, _f(st["BELT"], x), zside)) for x in np.linspace(0.0, 1.0, 40)]
            d.line(belt, fill=INK + (120,), width=max(1, int(K * 0.6)), joint="curve")
    # outline
    a = lay.getchannel("A")
    ow = max(3, int(round(outline * Wd.SC * K / 2)) * 2 + 1)
    dil = a.filter(ImageFilter.MaxFilter(ow))
    ink = Image.new("RGBA", lay.size, INK + (255,))
    base = Image.new("RGBA", lay.size, (0, 0, 0, 0))
    base.paste(ink, (0, 0), dil)
    base.alpha_composite(lay)
    if extra_ink:
        extra_ink(base, S, world)
    small = base.resize((bw, bh), Image.LANCZOS)
    if shadow:
        sh = Image.new("RGBA", dst.size, (0, 0, 0, 0))
        foot = [Wd.project(*world(x, -lift / Lm, z)) for x, z in ((-0.01, -0.03), (1.01, -0.03), (1.01, Wn + 0.03), (-0.01, Wn + 0.03))]
        foot = [(float(p[0]), float(p[1])) for p in foot]
        ImageDraw.Draw(sh).polygon(foot, fill=(0, 0, 0, 90 if not night else 120))
        dst.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2)))
    dst.alpha_composite(small, (ox, oy))
