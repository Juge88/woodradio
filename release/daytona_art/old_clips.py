import sys, io, json, numpy as np
sys.path.insert(0, "/home/claude/woodradio")
from PIL import Image, ImageDraw
A = "/home/claude/dt_old/themes/daytona_assets/"; J = json.load(open(A+"clips.json"))
bg = {n: np.asarray(Image.open(A+f"scene_{'night' if n else 'day'}.png").convert("RGB").resize((480, 320), Image.LANCZOS)) for n in (True, False)}
_b = {}
def frame(k, i):
    m = J[k]; buf = _b.setdefault(k, open(A+m["file"], "rb").read()); a = bg[m["night"]].copy(); rows = 0
    for y0, y1, off, size in m["runs"][i]: a[y0:y1] = np.asarray(Image.open(io.BytesIO(buf[off:off+size])).convert("RGB")); rows += y1-y0
    return a, rows
if __name__ == "__main__":
    o = Image.new("RGB", (480*4, 160*8)); d = ImageDraw.Draw(o)
    for r, k in enumerate(J):
        n = J[k]["frames"]; y = 0 if k in ("flyover", "fireworks", "celebrate") else 160
        for c in range(4): i = int(n*(.18+.2*c)); a, rows = frame(k, i); o.paste(Image.fromarray(a[y:y+160]), (480*c, 160*r)); d.text((480*c+4, 160*r+4), f"{k} {i}", fill="yellow")
        print(k, "avg rows", round(np.mean([frame(k, i)[1] for i in range(0, n, 5)])), "avg KB", round(J[k]["frames"] and sum(s for f in J[k]["runs"] for *_, s in f)/n/1024, 1))
    o.save("oldclips.png")
    for n in (0, 1): s = Image.open(A+f"scene_{'night' if n else 'day'}.png"); print(s.size, s.mode); s.convert("RGB").crop((0, 340, 960, 640)).resize((1440, 450)).save(f"oldscene{n}.png")
