"""The whole face from its parts, in real light values, then developed like a photo."""
import sys, math, json, os; sys.path.insert(0, "/home/claude/dial_model"); sys.path.insert(0, "/home/claude/dial_model")
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageChops
from tone import *
import p1
B = os.environ.get("PARTS", "/home/claude/dial_model/b"); G = json.load(open("/home/claude/dial_model/geom.json")); W, H = 480, 320; FONT = p1.FONT; CHARS = "0123456789:"
yy = np.arange(H, dtype=np.float32)[:, None, None]; xx = np.arange(W, dtype=np.float32)[None, :, None]
def ld(n, k, ch=np.s_[:3]): a = np.load(f"{B}/{n}.npy")[..., ch]; return down(a, k)
def tex(c): return lin(np.array(c, np.float32) / 255)
def L(m): return (np.asarray(m, np.float32) / 255)[..., None]
def gb(a, r): o = cv2.GaussianBlur(a, (0, 0), r, borderType=cv2.BORDER_REPLICATE); return o if o.ndim == 3 else o[..., None]
def feather(h, w, m): y, x = np.mgrid[0:h, 0:w].astype(np.float32); d = np.minimum(np.minimum(x + .5, w - x - .5), np.minimum(y + .5, h - y - .5)); t = np.clip(d / m, 0, 1); return (t * t * (3 - 2 * t))[..., None]
def pen(h, m):
    f = ImageFont.truetype(FONT, 260); d = ImageDraw.Draw(Image.new("L", (1, 1))); w = lambda s: (lambda b: b[2] - b[0])(d.textbbox((0, 0), s, font=f)); x = 480 - (w(h) + w(":") + w(m)) / 2; out = []
    for s in (h, ":", m):
        for i, c in enumerate(s): out.append((c, int(round((x + f.getlength(s[:i + 1]) - f.getlength(c)) / 2))))
        x += w(s)
    return out
def air_mask(t):
    f = ImageFont.truetype(FONT, 52); im = Image.new("L", (W * 4, H * 4), 0); ImageDraw.Draw(im).text((G["air_x"] * 4, 96), t, font=f, fill=255, stroke_width=2); return im.reduce(4)
def date_mask(a, b, st=2):
    f = ImageFont.truetype(FONT, 104); d = ImageDraw.Draw(Image.new("L", (1, 1))); b1, b2 = d.textbbox((0, 0), a, font=f), d.textbbox((0, 0), b, font=f); w1, w2 = b1[2] - b1[0], b2[2] - b2[0]; g = 88
    x = (W * 4 - w1 - g - w2) / 2; y = (H / 2 + 26) * 4; im = Image.new("L", (W * 4, H * 4), 0); d = ImageDraw.Draw(im); d.text((x, y), a, font=f, fill=255, stroke_width=st); d.text((x + w1 + g, y), b, font=f, fill=255, stroke_width=st)
    r = 8.8; cx, cy = x + w1 + g / 2, y + (b1[3] - b1[1]) / 2 + b1[1]; d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255); return im.reduce(4)
def scale(value, halves=True, rail=True):
    f = p1.edge_fade(140, 240, 0.10); tk, lb = p1.scale_masks(value, majors=(0, 13, 2.2), minors=(0, 7.5, 1.45), halves=(0, 4, 1.0) if halves else None, label_r=29, stroke=2)
    if rail: tk = ImageChops.lighter(tk, p1.rail(-0.5, 1.1, 215))
    return p1.mul(tk, f), p1.mul(lb, f)
DAY = dict(gain=0.95, wb=(1.0, 0.966, 0.900), age=0.13, edge=0.20, sh=0.80)
NIGHT = dict(gain=1.10, sh=0.45, bloom=0.05)
def dev_day(img, o=DAY):
    ex = np.clip(np.maximum(np.abs(xx - 240) / 240, np.abs(yy - 160) / 160), 0, 1) ** 3
    img = img * o["gain"] * np.array(o["wb"], np.float32) * (1 - o["age"] * ex * np.array([0.35, 0.50, 1.0], np.float32))
    img = img * (1 - o["edge"] * np.exp(-(yy + 1) / 10.0)) * (1 - o["edge"] * 0.5 * np.exp(-(xx + 1) / 9.0)); return srgb(film(img, 0, o["sh"]))
def dev_night(img, o=NIGHT):
    img = img * o["gain"]; c = np.minimum(img, 2.5); img = img + o["bloom"] * gb(c, 3.0) + o["bloom"] * 0.8 * gb(c, 11.0); return srgb(film(img, 0, o["sh"]))
class Day:
    def __init__(s):
        s.plate = ld("day_plate", 2); s.tray, s.tray0, s.mt = ld("day_tray", 2), ld("day_tray0", 2), ld("mask_tray", 2, np.s_[3:4]); s.bot, s.name, s.ndl = ld("day_bottom", 4), ld("day_name", 4), ld("day_needle", 4)
        s.mn, s.md = ld("mask_name", 4, np.s_[3:4]), ld("mask_needle", 4, np.s_[3:4]); s.on = s.off = None
        if os.path.exists(f"{B}/day_on.npy"): s.on, s.off, s.cor, s.mj = ld("day_on", 4), ld("day_off", 4), ld("day_corner", 4), ld("mask_on", 4, np.s_[3:4])
    def lay(s, img, x, y, w_, n, a, keep=1.0):
        h, w = a.shape[:2]; x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h); sl = np.s_[y0 - y:y1 - y, x0 - x:x1 - x]; d = img[y0:y1, x0:x1]
        r = gb(np.clip(w_ / np.maximum(n, 1e-4), 0, 1.02), 0.6); r = 1 + (r - 1) * feather(h, w, 6); a, r, w_ = a[sl], r[sl], w_[sl]; img[y0:y1, x0:x1] = d * r * (1 - a) + w_ * a
    def shot(s, value=52, h="7", m="45", on=True, date=("THU", "DEC 24"), gauge=True, **k):
        img = s.plate.copy(); tk, lb = scale(value, **k) if gauge else (Image.new("L", (W, H)),) * 2; ink = tex((58, 47, 36)) / tex((240, 230, 205))
        for mk, q in ((tk, .97), (lb, .98), (date_mask(*date), .98), (air_mask("ON AIR" if on else "OFF AIR"), .96)): a = L(mk) * q; img = img * (1 - a) + img * ink * a
        for c, x in pen(h, m): i = CHARS.index(c); sl = np.s_[(i // 4) * 150:(i // 4) * 150 + 150, (i % 4) * 120:(i % 4) * 120 + 120]; s.lay(img, x - 20, int(round(G["time_y"] - 10)), s.tray[sl], s.tray0[sl], s.mt[sl])
        if gauge: s.lay(img, 150, 204, s.ndl, s.bot, s.md)
        s.lay(img, 150, 204, s.name, s.bot, s.mn)
        if s.on is not None: s.lay(img, int(round(G["dot"][0] - 45)), int(round(G["dot"][1] - 31)), s.on if on else s.off, s.cor, s.mj)
        return img
class Night:
    def __init__(s):
        s.pG = ld("night_plateG", 2); s.pL = ld("night_plate", 2) if os.path.exists(f"{B}/night_plate.npy") else s.pG; s.g = {}
        for c in CHARS:
            p = f"night_g{'c' if c == ':' else c}"
            if os.path.exists(f"{B}/{p}.npy"): s.g[c] = ld(p, 2)
        s.name, s.ndl, s.on = ld("night_name", 4), ld("night_needle", 4), ld("night_on", 4); s.off = ld("night_off", 4) if os.path.exists(f"{B}/night_off.npy") else None
        s.cor = ld("night_corner", 4) if os.path.exists(f"{B}/night_corner.npy") else None; s.mn, s.md = ld("mask_name", 4, np.s_[3:4]), ld("mask_needle", 4, np.s_[3:4])
    def add(s, img, x, y, l, m=14):
        h, w = l.shape[:2]; l = l * feather(h, w, m); x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h); img[y0:y1, x0:x1] += l[y0 - y:y1 - y, x0 - x:x1 - x]
    def shot(s, value=52, h="7", m="45", on=True, date=("THU", "DEC 24"), gauge=True, **k):
        P = s.pG if gauge else s.pL; img = P.copy(); tk, lb = scale(value, **k) if gauge else (Image.new("L", (W, H)),) * 2
        lit = np.maximum(np.maximum(L(tk) * 0.62, L(lb) * 0.85), np.maximum(L(date_mask(*date)) * 0.80, L(air_mask("ON AIR" if on else "OFF AIR")) * 0.62)); c = tex((255, 222, 178)) * 1.25
        tooth = P / np.maximum(gb(P, 12), 1e-5); glow = sum(q * gb(lit, r) for r, q in ((1.5, 0.16), (4.0, 0.09), (11, 0.045))); img = img + glow * c * np.array([1.0, .74, .42], np.float32) * tooth; img = img * (1 - lit) + c * lit
        for ch, x in pen(h, m):
            if ch in s.g: s.add(img, x - 70, int(round(G["time_y"] - 34)), s.g[ch])
        if gauge: s.add(img, 150, 204, s.ndl)
        if gauge: img[204:320, 150:330] *= 1 - s.mn * 0.95                       # the lettering sits in front of the needle
        s.add(img, 150, 204, s.name); jx, jy = int(round(G["dot"][0] - 45)), int(round(G["dot"][1] - 31))
        if on: s.add(img, jx, jy, s.on)
        elif s.off is not None: s.add(img, jx, jy, np.clip(s.off - s.cor, 0, None))
        return img
def pair(a, b, path, k=2):
    o = Image.new("RGB", (W * k * 2 + 24, H * k), (80, 80, 84)); o.paste(a.resize((W * k, H * k), Image.LANCZOS), (0, 0)); o.paste(b.resize((W * k, H * k), Image.LANCZOS), (W * k + 24, 0)); o.save(path)
