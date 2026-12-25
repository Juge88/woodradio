"""Quick sketches of the plain face. Layers are drawn 4x and averaged down, then put together at screen size."""
import sys, math, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops
W, H, S = 480, 320, 4
FONT = "/root/.fonts/Aeroflow-Regular.ttf"
LOGO = "/home/juge88/woodradio/gwaltney_logo.png"
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

def blob(cx, cy, sx, sy, p=2.0):
    return np.exp(-0.5 * (np.abs((xx - cx) / sx) ** p + np.abs((yy - cy) / sy) ** p))

def noise(seed, gw, gh, blur):
    r = np.random.RandomState(seed).rand(gh, gw)
    im = Image.fromarray((r * 255).astype("uint8")).resize((W, H), Image.BICUBIC).filter(ImageFilter.GaussianBlur(blur))
    a = np.asarray(im, np.float32) / 255; a = (a - a.mean()) / (a.std() + 1e-6)
    return np.clip(a, -2.5, 2.5)

def mix(a, b, t):
    a, b = np.array(a, np.float32), np.array(b, np.float32); return a + (b - a) * t[..., None]

def mask(draw_fn, box=(0, 0, W, H)):
    x0, y0, x1, y1 = box; im = Image.new("L", ((x1 - x0) * S, (y1 - y0) * S), 0)
    draw_fn(ImageDraw.Draw(im), lambda x, y: ((x - x0) * S, (y - y0) * S)); im = im.reduce(S)
    out = Image.new("L", (W, H), 0); out.paste(im, (x0, y0)); return out

def over(img, m, col, k=1.0):
    a = np.asarray(m, np.float32) / 255 * k
    return img + (np.array(col, np.float32) - img) * a[..., None]

def add(img, m, col, k=1.0):          # light added on top (screen)
    a = np.asarray(m, np.float32) / 255 * k if isinstance(m, Image.Image) else m * k
    c = np.array(col, np.float32) / 255 * np.clip(a, 0, 1)[..., None]
    return 255 - (255 - img) * (1 - c)

def blur(m, r): return m.filter(ImageFilter.GaussianBlur(r))

def text_mask(items, stroke=0):
    def fn(d, P):
        for txt, x, y, size, anchor in items:
            d.text(P(x, y), txt, font=ImageFont.truetype(FONT, size * S), fill=255, anchor=anchor, stroke_width=stroke)
    return mask(fn)

_logo = None
def logo_mask(width=112, cy=H - 31):
    global _logo
    a = 255 - np.array(Image.open(LOGO).convert("L")).astype(np.int16); a[a < 40] = 0
    im = Image.fromarray(a.clip(0, 255).astype("uint8")); im = im.crop(im.point(lambda p: 255 if p > 60 else 0).getbbox()).filter(ImageFilter.MaxFilter(3))
    h = int(width * im.height / im.width); im = im.resize((width, h), Image.LANCZOS)
    out = Image.new("L", (W, H), 0); out.paste(im, (int(W / 2 - width / 2), int(cy - h / 2))); return out

# --- the gauge -----------------------------------------------------------
GX, GY, GR, PPD = W / 2, H / 2 + 100, 900.0, 20.0
def arc_pt(ang, r): return GX + r * math.sin(ang), GY + GR - r * math.cos(ang)

def scale_masks(value, majors=(0, 13, 2.0), minors=(0, 7, 1.15), halves=None, label_r=33, label_size=19, stroke=0):
    lab, tick = [], []
    span = int(0.32 / (PPD / GR)) + 1
    base = round(value)
    def fn(d, P):
        for i in range(-span * 2, span * 2 + 1):
            deg = base + i / 2
            whole = i % 2 == 0
            if not whole and halves is None: continue
            ang = (deg - value) * PPD / GR
            if abs(ang) > 0.30: continue
            r0, r1, w = majors if whole and deg % 5 == 0 else minors if whole else halves
            c, s = math.cos(ang), math.sin(ang)
            a, b = arc_pt(ang, GR + r0), arc_pt(ang, GR + r1); hw = w / 2
            d.polygon([P(a[0] - hw * c, a[1] - hw * s), P(a[0] + hw * c, a[1] + hw * s), P(b[0] + hw * c, b[1] + hw * s), P(b[0] - hw * c, b[1] - hw * s)], fill=255 if whole else 150)
    t = mask(fn)
    items = []
    for i in range(-span, span + 1):
        deg = base + i
        if deg % 5: continue
        ang = (deg - value) * PPD / GR
        if abs(ang) > 0.32: continue
        x, y = arc_pt(ang, GR + label_r); items.append((str(int(deg)), x, y, label_size, "mm"))
    return t, text_mask(items, stroke)

def rail(r, w, alpha=255):
    def fn(d, P):
        pts = [arc_pt(a, GR + r) for a in np.linspace(-0.30, 0.30, 200)]
        d.line([P(*p) for p in pts], fill=alpha, width=max(1, int(round(w * S))), joint="curve")
    return mask(fn)

def edge_fade(inner=130, outer=238, floor=0.0):
    t = np.clip((np.abs(xx - W / 2) - inner) / (outer - inner), 0, 1); t = t * t * (3 - 2 * t)
    return 1 - (1 - floor) * t

def mul(m, f): return Image.fromarray((np.asarray(m, np.float32) * f).clip(0, 255).astype("uint8"))

def needle_mask(top, bottom, w0, w1, tail=None):
    def fn(d, P):
        x = GX
        pts = [(x - w0 / 2, top + 1.2), (x, top), (x + w0 / 2, top + 1.2), (x + w1 / 2, bottom), (x - w1 / 2, bottom)]
        if tail: pts = [(x - w0 / 2, top + 1.2), (x, top), (x + w0 / 2, top + 1.2), (x + w1 / 2, tail), (x + 0.4, bottom), (x - 0.4, bottom), (x - w1 / 2, tail)]
        d.polygon([P(*p) for p in pts], fill=255)
    return mask(fn)

def clock_mask(h="7", m="45"):
    f = ImageFont.truetype(FONT, 130 * S); d = ImageDraw.Draw(Image.new("L", (1, 1)))
    bb = lambda s: d.textbbox((0, 0), s, font=f)
    hw, cw, mw = [bb(s)[2] - bb(s)[0] for s in (h, ":", m)]; th = bb(f"{h}:{m}"); th = th[3] - th[1]
    x = (W * S - hw - cw - mw) / 2; y = (H * S - th) / 2 - 60 * S
    im = Image.new("L", (W * S, H * S), 0); d = ImageDraw.Draw(im)
    d.text((x, y), h, font=f, fill=255); d.text((x + hw, y), ":", font=f, fill=255); d.text((x + hw + cw, y), m, font=f, fill=255)
    return im.reduce(S)

def date_mask(a="THU", b="DEC 24"):
    f = ImageFont.truetype(FONT, 26 * S); d = ImageDraw.Draw(Image.new("L", (1, 1)))
    b1, b2 = d.textbbox((0, 0), a, font=f), d.textbbox((0, 0), b, font=f); w1, w2 = b1[2] - b1[0], b2[2] - b2[0]; gap = 22 * S
    x = (W * S - w1 - gap - w2) / 2; y = (H / 2 + 26) * S
    im = Image.new("L", (W * S, H * S), 0); d = ImageDraw.Draw(im)
    d.text((x, y), a, font=f, fill=255, stroke_width=1); d.text((x + w1 + gap, y), b, font=f, fill=255, stroke_width=1)
    r = 2.2 * S; cx, cy = x + w1 + gap / 2, y + (b1[3] - b1[1]) / 2 + b1[1]; d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    return im.reduce(S)

def onair_masks():
    f = ImageFont.truetype(FONT, 13 * S); d = ImageDraw.Draw(Image.new("L", (1, 1)))
    rw = d.textbbox((0, 0), "OFF AIR", font=f); rw = rw[2] - rw[0]; r = 4 * S
    left = (W - 26) * S - rw - r * 2 - 6 * S; y = 24 * S; bb = d.textbbox((0, 0), "ON AIR", font=f)
    cx, cy = left + r, y + (bb[3] - bb[1]) / 2 + bb[1]
    a = Image.new("L", (W * S, H * S), 0); ImageDraw.Draw(a).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    b = Image.new("L", (W * S, H * S), 0); ImageDraw.Draw(b).text((left + r * 2 + 6 * S, y), "ON AIR", font=f, fill=255, stroke_width=1)
    return a.reduce(S), b.reduce(S), (cx / S, cy / S)

def out(img): return Image.fromarray(np.clip(img, 0, 255).astype("uint8"))
