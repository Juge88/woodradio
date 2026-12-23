"""Daytona theme preview - the world: a tri-oval seen from the frontstretch stands.

World axes (metres): X along the frontstretch (+X toward turn 1, our right),
Y up, Z away from us across the infield. The camera sits in the frontstretch
grandstand at the tri-oval apex. A cylindrical projection (about +-80 degrees
across the screen) shows the whole frontstretch sweeping away into turns 1 and
4, with the backstretch on the horizon - the "bowl" you see from the stands.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SC = 2                              # the scene layer is 2x the 480x320 screen
W, H = 480 * SC, 320 * SC
CX = 240.0 * SC                     # straight ahead
HY = 176.0 * SC                     # horizon (just under the clock)
FA = 176.0 * SC                     # pixels per radian
CAM_Y = 14.0                        # eye height

# --- the track -------------------------------------------------------------
Z0 = 22.0                           # outer wall at the apex, in front of us
TRI = math.tan(math.radians(11.0))  # how hard each half of the frontstretch bends back
APEXR = 150.0                       # rounds off the tri-oval point
TW = 16.0                           # racing surface
APRON = 6.0
XE = 460.0                          # frontstretch meets turns 1 / 4
RT = 330.0                          # turn outer-wall radius
XSF = 48.0                          # start/finish line + flag stand
STAND_FRONT, STAND_SLOPE, STAND_DEPTH = 2.0, 0.5, 34.0
FONTS = "/usr/share/fonts/truetype/"
F_BLACK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"
F_BOLD = FONTS + "dejavu/DejaVuSans-Bold.ttf"


def zwall(ax):
    return Z0 + TRI * (np.sqrt(ax * ax + APEXR * APEXR) - APEXR)


def zslope(ax):
    return TRI * ax / np.sqrt(ax * ax + APEXR * APEXR)


_pz = float(zwall(XE))
_s = float(zslope(XE))
_nn = math.hypot(1.0, _s)
TCX = XE - RT * _s / _nn            # turn centre (mirror for turns 3-4)
TCZ = _pz + RT / _nn
ZB = TCZ + RT                       # backstretch outer wall
A1 = math.atan2(_pz - TCZ, XE - TCX)


def zpit(ax):
    """Pit wall (inside the tri-oval grass)."""
    return Z0 + TW + APRON + 44.0 + 0.055 * ax


def inward(X, Z):
    """Signed distance in from the outer wall: 0..TW racing surface, <0 outside it.
    Also returns True where the point belongs to the frontstretch part of the track."""
    ax = np.abs(X)
    fr = (Z - zwall(ax)) / np.sqrt(1 + zslope(ax) ** 2)
    turn = RT - np.hypot(ax - TCX, Z - TCZ)
    ang = np.arctan2(Z - TCZ, ax - TCX)
    back = ZB - Z
    in_turn = (ax > TCX) & (ang >= A1)
    in_front = ((ax <= TCX) & (Z <= TCZ)) | ((ax > TCX) & (ang < A1))
    n = np.where(in_turn, turn, np.where(in_front, fr, back))
    return n, in_front


def project(X, Y, Z):
    """World -> 2x screen (works on floats or numpy arrays)."""
    d = np.hypot(X, Z)
    return CX + FA * np.arctan2(X, Z), HY + FA * np.arctan2(CAM_Y - Y, d)


def proj(X, Y, Z):
    x, y = project(X, Y, Z)
    return float(x), float(y)


def px_per_m(X, Z):
    return FA / max(1e-6, math.hypot(X, Z))


def h32(a, b, s=0):
    a = np.asarray(a).astype(np.int64)
    b = np.asarray(b).astype(np.int64)
    v = (a * 73856093) ^ (b * 19349663) ^ (s * 83492791)
    v = (v ^ (v >> 13)) * 1274126177
    return (v ^ (v >> 16)) & 0xFFFF


def _sample(img, u, v):
    hh, ww = img.shape[:2]
    iu = np.clip((u * (ww - 1)).astype(int), 0, ww - 1)
    iv = np.clip((v * (hh - 1)).astype(int), 0, hh - 1)
    return img[iv, iu]


# --- infield paint: DAYTONA + two crossed checkered flags (generic) ----------
TXT = (-50.0, 50.0, 47.0, 66.0)     # X0, X1, Z near, Z far


def _text_mask():
    im = Image.new("L", (1400, 300), 0)
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(F_BLACK, 250)
    bb = d.textbbox((0, 0), "DAYTONA", font=f)
    d.text(((1400 - (bb[2] - bb[0])) / 2 - bb[0], (300 - (bb[3] - bb[1])) / 2 - bb[1]), "DAYTONA", font=f, fill=255)
    return np.asarray(im, dtype=np.float32) / 255.0


def _flags_img():
    """Two crossed checkered flags on poles - a plain racing motif."""
    im = Image.new("RGBA", (600, 360), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for sgn in (-1, 1):
        cx = 300 + sgn * 70
        pole_a = (300 - sgn * 40, 340)
        pole_b = (cx + sgn * 120, 30)
        d.line([pole_a, pole_b], fill=(236, 236, 236, 255), width=14)
        # flag cloth: a wavy quad off the top of the pole, outward
        ox, oy = pole_b
        cells = 6
        for r in range(4):
            for c in range(cells):
                x0 = ox + sgn * (c * 34)
                x1 = ox + sgn * ((c + 1) * 34)
                wob = lambda k: 10 * math.sin(k * 0.9)
                y0 = oy + r * 34 + wob(c)
                y1 = oy + (r + 1) * 34 + wob(c)
                y0b = oy + r * 34 + wob(c + 1)
                y1b = oy + (r + 1) * 34 + wob(c + 1)
                col = (22, 22, 24, 255) if (r + c) % 2 else (248, 248, 246, 255)
                d.polygon([(x0, y0), (x1, y0b), (x1, y1b), (x0, y1)], fill=col)
    return np.asarray(im, dtype=np.float32) / 255.0


_TM = _text_mask()
_FL = _flags_img()
FLAGS = (-112.0, -66.0, 50.0, 80.0)


# --- palettes ----------------------------------------------------------------
PAL = {
    False: dict(asph=(98, 100, 108), groove=(80, 82, 90), apron=(146, 148, 150), yellow=(238, 204, 52),
                white=(246, 246, 242), grass=(98, 160, 72), grass2=(114, 176, 86), pitwall=(236, 236, 238),
                pit=(112, 114, 120), stall=(150, 152, 156), garage=(166, 166, 168), lawn=(118, 158, 88),
                outside=(132, 150, 116), water=(98, 150, 198), water2=(150, 192, 226), haze=(196, 214, 228),
                seat=(150, 158, 174), seat2=(126, 134, 152), letters=(248, 248, 244)),
    True: dict(asph=(64, 66, 78), groove=(52, 54, 64), apron=(90, 92, 100), yellow=(206, 176, 52),
               white=(214, 216, 222), grass=(32, 70, 42), grass2=(38, 80, 48), pitwall=(178, 180, 188),
               pit=(62, 64, 74), stall=(80, 82, 92), garage=(70, 72, 82), lawn=(26, 46, 34),
               outside=(22, 30, 34), water=(16, 26, 50), water2=(30, 44, 78), haze=(18, 22, 40),
               seat=(52, 56, 70), seat2=(44, 48, 60), letters=(212, 220, 214)),
}


def _ground(X, Z, night, noise):
    p = PAL[night]
    A = lambda c: np.array(c, np.float32)
    ax = np.abs(X)
    n, front = inward(X, Z)
    d = np.hypot(X, Z)
    c = np.broadcast_to(A(p["outside"]), X.shape + (3,)).copy()
    inf = n > TW + APRON
    c[inf] = A(p["lawn"])
    trk = (n >= 0) & (n < TW)
    groove = trk & (n > 3.5) & (n < 11.0)
    c[trk] = A(p["asph"])
    c[groove] = A(p["groove"]) * 0.5 + A(p["asph"]) * 0.5
    apr = (n >= TW) & (n < TW + APRON)
    c[apr] = A(p["apron"])
    c[trk & (n > TW - 0.55)] = A(p["yellow"])
    # start/finish line
    c[trk & front & (np.abs(X - XSF) < 0.55)] = A(p["white"])
    # tri-oval grass, pit road, garage area (frontstretch side of the infield only)
    zp = zpit(ax)
    tri = front & inf & (Z < zp) & (ax < 430)
    stripe = (np.floor(X / 12.0) % 2).astype(bool)
    c[tri & stripe] = A(p["grass"])
    c[tri & ~stripe] = A(p["grass2"])
    pw = front & inf & (Z >= zp) & (Z < zp + 0.9) & (ax < 420)
    c[pw] = A(p["pitwall"])
    pr = front & inf & (Z >= zp + 0.9) & (Z < zp + 13.0) & (ax < 420)
    c[pr] = A(p["pit"])
    c[pr & ((X % 7.0) < 0.22)] = A(p["white"]) * 0.85 + A(p["pit"]) * 0.15
    st = front & inf & (Z >= zp + 13.0) & (Z < zp + 18.0) & (ax < 420)
    c[st] = A(p["stall"])
    ga = front & inf & (Z >= zp + 18.0) & (Z < zp + 80.0) & (ax < 380)
    c[ga] = A(p["garage"])
    # RVs + tents on the infield lawn, cars in the lots outside
    lawn = inf & ~(tri | pw | pr | st | ga)
    rv = lawn & (h32(np.floor(X / 6.0), np.floor(Z / 9.0), 5) % 5 == 0)
    c[rv] = A((206, 208, 204) if not night else (58, 62, 74))
    lot = (n < -4) & ~front & (h32(np.floor(X / 4.0), np.floor(Z / 6.0), 8) % 3 == 0)
    c[lot] = A((150, 152, 158) if not night else (40, 42, 50))
    # Lake Lloyd
    lake = inf & (((X + 60.0) / 250.0) ** 2 + ((Z - TCZ - 120.0) / 70.0) ** 2 < 1.0)
    t = np.clip((Z - (TCZ + 50)) / 140.0, 0, 1)[..., None]
    wcol = A(p["water"]) * (1 - t) + A(p["water2"]) * t
    c = np.where(lake[..., None], wcol, c)
    # DAYTONA in the grass
    x0, x1, zn, zf = TXT
    u = (X - x0) / (x1 - x0)
    v = (zf - Z) / (zf - zn)
    ins = tri & (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
    m = np.where(ins, _sample(_TM, u, v), 0.0)
    c = c * (1 - m[..., None]) + A(p["letters"]) * m[..., None]
    x0, x1, zn, zf = FLAGS
    u = (X - x0) / (x1 - x0)
    v = (zf - Z) / (zf - zn)
    ins = tri & (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
    fl = np.where(ins[..., None], _sample(_FL, u, v), 0.0)
    a = fl[..., 3:4] * (0.9 if night else 1.0)
    c = c * (1 - a) + fl[..., :3] * 255 * a
    # a touch of surface texture, then haze with distance
    c = c * (0.965 + 0.05 * noise[..., None])
    hz = np.clip((d - 160.0) / 900.0, 0, 0.72)[..., None]
    c = c * (1 - hz) + A(p["haze"]) * hz
    return c


def _stands(X, Z, Yh, night):
    """Grandstand seating (no crowd, just the rows) - the stands we're sitting in."""
    p = PAL[night]
    ax = np.abs(X)
    back = zwall(ax) - Z                       # how far back from the wall
    row = np.floor(back / 0.9)
    frac = (back / 0.9) - row
    c = np.where((row % 2 == 0)[..., None], np.array(p["seat"], np.float32), np.array(p["seat2"], np.float32))
    step = frac < 0.16
    c = np.where(step[..., None], c * 0.78, c)
    # aisles every 30 m
    aisle = (np.abs(((X + 15.0) % 30.0) - 15.0) < 0.7)
    c = np.where(aisle[..., None], c * 0.9 + 18, c)
    d = np.hypot(X, Z)
    hz = np.clip((d - 160.0) / 900.0, 0, 0.72)[..., None]
    return c * (1 - hz) + np.array(p["haze"], np.float32) * hz


def build_scene(night, ss=2):
    w, h = W * ss, H * ss
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
    xs = (xs + 0.5) / ss
    ys = (ys + 0.5) / ss
    th = (xs - CX) / FA
    ph = (ys - HY) / FA
    below = ph > 1e-4
    out = np.zeros((h, w, 4), np.float32)
    rng = np.random.default_rng(3)
    noise = rng.random((h, w)).astype(np.float32)

    tg = np.where(below, CAM_Y / np.tan(np.maximum(ph, 1e-4)), 0.0)
    X = tg * np.sin(th)
    Z = tg * np.cos(th)
    n, front = inward(X, Z)
    # rays that land outside the frontstretch wall hit the grandstand first
    hit_st = below & front & (n < 0)
    idx = np.nonzero(hit_st)
    if idx[0].size:
        t_hi = tg[idx].copy()
        t_lo = np.zeros_like(t_hi)
        sth, cth, tph = np.sin(th[idx]), np.cos(th[idx]), np.tan(ph[idx])
        for _ in range(26):
            tm = 0.5 * (t_lo + t_hi)
            xm, zm = tm * sth, tm * cth
            surf = STAND_FRONT + STAND_SLOPE * (zwall(np.abs(xm)) - zm)
            above = (CAM_Y - tm * tph) > surf
            t_lo = np.where(above, tm, t_lo)
            t_hi = np.where(above, t_hi, tm)
        Xs, Zs = t_hi * sth, t_hi * cth
        Ys = CAM_Y - t_hi * tph
    g = _ground(X, Z, night, noise)
    out[..., :3] = g
    out[..., 3] = np.where(below, 255, 0)
    if idx[0].size:
        sc = _stands(Xs, Zs, Ys, night)
        out[idx[0], idx[1], :3] = sc
    img = Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGBA").resize((W, H), Image.LANCZOS)
    _far_side(img, night)
    _garages(img, night)
    _wall_and_fence(img, night)
    _flag_stand(img, night)
    if night:
        _night_lights(img)
    return img


# --- vector dressing ----------------------------------------------------------
def _poly3(d, pts3, fill, outline=None, width=1):
    pts = [proj(*p) for p in pts3]
    d.polygon(pts, fill=fill, outline=outline, width=width)


def _far_side(img, night):
    d = ImageDraw.Draw(img)
    rng = random.Random(4)
    tree = (60, 96, 66) if not night else (12, 18, 26)
    tree2 = (72, 110, 76) if not night else (16, 22, 32)
    # tree line beyond the backstretch and around the turns
    x = -10.0
    while x < W + 10:
        hgt = rng.uniform(2.5, 6.5)
        r = rng.uniform(4, 8)
        d.ellipse([x - r, HY - hgt - r * 0.6, x + r, HY + 2], fill=tree if rng.random() < 0.6 else tree2)
        x += rng.uniform(4, 8)
    d.rectangle([0, HY - 2, W, HY + 2], fill=tree)
    # distant beach-side buildings
    bcol = [(226, 216, 200), (236, 230, 218), (212, 204, 194), (204, 210, 218)] if not night else [(30, 34, 52)] * 4
    for bx, bw, bh in ((56, 18, 16), (80, 12, 10), (640, 16, 13), (664, 26, 22), (700, 12, 9), (858, 20, 15),
                       (884, 14, 11)):
        c = bcol[bx % 4]
        d.rectangle([bx, HY - bh, bx + bw, HY + 1], fill=c)
        if night:
            for wy in range(int(HY - bh + 3), int(HY), 4):
                for wx in range(bx + 2, bx + bw - 1, 4):
                    if rng.random() < 0.45:
                        d.point((wx, wy), fill=(250, 214, 140))
    # light towers around the far side of the track
    pc = (128, 134, 148) if not night else (64, 70, 86)
    for X, Z in _light_spots():
        x0, y0 = proj(X, 0, Z)
        x1, y1 = proj(X, 42, Z)
        d.line([(x0, y0), (x1, y1)], fill=pc, width=1)
        d.rectangle([x1 - 2, y1 - 1, x1 + 2, y1 + 1], fill=(206, 210, 220) if not night else (255, 250, 226))


def _light_spots():
    pts = []
    for X in np.linspace(-TCX, TCX, 9):
        pts.append((float(X), ZB + 26))
    for sgn in (-1, 1):
        for a in np.linspace(A1 + 0.15, math.pi / 2 - 0.05, 6):
            r = RT + 26
            pts.append((sgn * (TCX + r * math.cos(a)), TCZ + r * math.sin(a)))
    return pts


def _garages(img, night):
    d = ImageDraw.Draw(img)
    wall = (232, 232, 236) if not night else (58, 62, 78)
    roof = (190, 196, 206) if not night else (74, 82, 104)
    edge = (150, 156, 170) if not night else (90, 98, 120)
    for (x0, x1, dz0, dz1) in ((-150, -40, 30, 44), (-20, 90, 30, 44), (110, 200, 30, 44),
                               (-130, -10, 56, 70), (20, 140, 56, 70)):
        z0 = float(zpit(abs((x0 + x1) / 2))) + dz0
        z1 = z0 + (dz1 - dz0)
        hgt = 5.0
        _poly3(d, [(x0, hgt, z0), (x1, hgt, z0), (x1, hgt, z1), (x0, hgt, z1)], roof)
        _poly3(d, [(x0, 0, z0), (x1, 0, z0), (x1, hgt, z0), (x0, hgt, z0)], wall, outline=edge)
        if night:
            for X in np.arange(x0 + 4, x1 - 2, 6):
                xa, ya = proj(X, 2.6, z0)
                d.rectangle([xa - 1, ya - 1, xa + 1, ya + 1], fill=(255, 214, 140))


def _wall_and_fence(img, night):
    """The white SAFER wall in front of us + the catch fence on top of it."""
    d = ImageDraw.Draw(img, "RGBA")
    xs = np.concatenate([np.linspace(-700, -160, 40), np.linspace(-160, 160, 160), np.linspace(160, 700, 40)])
    top = [proj(X, 1.25, float(zwall(abs(X)))) for X in xs]
    bot = [proj(X, 0.0, float(zwall(abs(X)))) for X in xs]
    face = (238, 238, 240, 255) if not night else (176, 180, 192, 255)
    d.polygon(top + bot[::-1], fill=face)
    d.line(bot, fill=(110, 112, 120, 255) if not night else (60, 62, 72, 255), width=2)
    d.line(top, fill=(196, 198, 204, 255) if not night else (130, 134, 146, 255), width=1)
    # fence posts every 6 m + the top cable; a very light mesh between
    ftop = [proj(X, 6.6, float(zwall(abs(X)))) for X in xs]
    mesh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(mesh).polygon(ftop + top[::-1], fill=(214, 220, 228, 16) if not night else (180, 190, 210, 18))
    img.alpha_composite(mesh)
    pc = (150, 156, 168, 200) if not night else (100, 106, 120, 200)
    for X in np.arange(-600, 601, 6.0):
        z = float(zwall(abs(X)))
        a = proj(X, 1.25, z)
        b = proj(X, 6.6, z)
        if -20 < a[0] < W + 20:
            d.line([a, b], fill=pc, width=1)
    d.line(ftop, fill=pc, width=1)


def _flag_stand(img, night):
    d = ImageDraw.Draw(img, "RGBA")
    z = float(zwall(XSF))
    col = (70, 74, 86, 255) if not night else (46, 50, 62, 255)
    face = (236, 238, 242, 255) if not night else (150, 156, 172, 255)
    # post on the wall, platform reaching out over the track
    a = proj(XSF, 1.25, z - 0.4)
    b = proj(XSF, 8.2, z - 0.4)
    d.line([a, b], fill=col, width=3)
    plat = [(XSF - 2.2, 8.2, z - 0.8), (XSF + 2.2, 8.2, z - 0.8), (XSF + 2.2, 8.2, z + 4.5), (XSF - 2.2, 8.2, z + 4.5)]
    _poly3(d, plat, col)
    front = [(XSF - 2.2, 7.2, z - 0.8), (XSF + 2.2, 7.2, z - 0.8), (XSF + 2.2, 8.2, z - 0.8), (XSF - 2.2, 8.2, z - 0.8)]
    _poly3(d, front, face, outline=col)
    # the light box under the platform (green lights)
    for k in range(3):
        X = XSF - 1.3 + k * 1.3
        x, y = proj(X, 7.7, z - 0.85)
        d.ellipse([x - 1.6, y - 1.6, x + 1.6, y + 1.6], fill=(70, 230, 110, 255))
    # railing
    r1 = proj(XSF - 2.2, 9.3, z - 0.8)
    r2 = proj(XSF + 2.2, 9.3, z - 0.8)
    d.line([r1, r2], fill=col, width=1)


def flagman(img, flag="checkered", night=False, wave=0.0):
    """The flagman on the stand (call after the scene so he can wave)."""
    d = ImageDraw.Draw(img, "RGBA")
    z = float(zwall(XSF))
    x, y = proj(XSF, 8.2, z + 1.6)
    s = px_per_m(XSF, z) * 1.25
    suit = (236, 236, 240, 255) if not night else (200, 202, 210, 255)
    ink = (20, 20, 24, 255)
    d.rounded_rectangle([x - 0.32 * s, y - 1.25 * s, x + 0.32 * s, y], radius=max(1, int(0.12 * s)), fill=suit, outline=ink)
    d.ellipse([x - 0.22 * s, y - 1.7 * s, x + 0.22 * s, y - 1.26 * s], fill=(214, 172, 136, 255), outline=ink)
    # arm + flag
    ax0, ay0 = x + 0.28 * s, y - 1.05 * s
    ang = math.radians(-60 + 30 * math.sin(wave))
    ax1, ay1 = ax0 + 0.9 * s * math.cos(ang), ay0 + 0.9 * s * math.sin(ang)
    d.line([(ax0, ay0), (ax1, ay1)], fill=suit, width=max(1, int(0.2 * s)))
    if flag:
        fw, fh = 1.3 * s, 0.9 * s
        cells = 4
        for r in range(3):
            for c in range(cells):
                if flag == "checkered":
                    col = (20, 20, 22, 255) if (r + c) % 2 else (250, 250, 248, 255)
                elif flag == "green":
                    col = (40, 180, 70, 255)
                else:
                    col = (250, 250, 248, 255)
                wob = 0.12 * s * math.sin(c * 1.4 + wave * 2)
                x0 = ax1 + c * fw / cells
                y0 = ay1 - fh + r * fh / 3 + wob
                d.rectangle([x0, y0, x0 + fw / cells + 0.5, y0 + fh / 3 + 0.5], fill=col)


def _night_lights(img):
    g = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    for X, Z in _light_spots():
        x, y = proj(X, 42, Z)
        gd.ellipse([x - 9, y - 6, x + 9, y + 6], fill=(255, 244, 210, 150))
    # a warm wash over the far side of the track and the infield
    gd.rectangle([0, HY - 6, W, HY + 10], fill=(255, 220, 160, 26))
    img.alpha_composite(g.filter(ImageFilter.GaussianBlur(5)))
