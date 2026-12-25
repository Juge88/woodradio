"""Where everything sits on today's face, in screen pixels (measured at 16x), plus the logo's outline."""
import json, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
FONT = "/root/.fonts/Aeroflow-Regular.ttf"; W, H = 480, 320
f2 = ImageFont.truetype(FONT, 260); d = ImageDraw.Draw(Image.new("L", (1, 1)))
bb = lambda s: d.textbbox((0, 0), s, font=f2)
out = {}
sample = bb("7:45"); time_h = sample[3] - sample[1]; out["time_y"] = ((H * 2 - time_h) / 2 - 120) / 2
F = 16; f = ImageFont.truetype(FONT, 130 * F)
gl = {}
for c in "0123456789:":
    im = Image.new("L", (130 * F, 170 * F), 0); ImageDraw.Draw(im).text((20 * F, 0), c, font=f, fill=255)
    x0, y0, x1, y1 = im.point(lambda p: 255 if p > 127 else 0).getbbox(); gl[c] = [x0 / F - 20, y0 / F, x1 / F - 20, y1 / F, f.getlength(c) / F]
out["glyph"] = gl
for t in ("45", "00", "11", "28", "7", "12", "10"): print(t, bb(t), round(f.getlength(t) / F, 2), [round(gl[c][4], 2) for c in t])
print("time_y", out["time_y"], sample); print({k: [round(v, 2) for v in g] for k, g in gl.items()})
logo = 255 - np.array(Image.open("/home/juge88/woodradio/gwaltney_logo.png").convert("L")).astype(np.int16); print("logo file", logo.shape)
logo[logo < 40] = 0; im = Image.fromarray(logo.clip(0, 255).astype("uint8")); im = im.crop(im.point(lambda p: 255 if p > 60 else 0).getbbox()).filter(ImageFilter.MaxFilter(3)); print("lettering", im.size)
im.save("logo_mask.png"); h = int(112 * im.height / im.width); out["logo"] = [int(240 - 56), int((320 - 31) - int(112 * (im.height / im.width)) / 2.0), 112, h]; print("logo box", out["logo"])
json.dump(out, open("geom.json", "w"))
