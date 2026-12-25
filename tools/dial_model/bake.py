"""Turn the photographed parts into the small pictures the radio carries (radio/dialparts/)."""
import sys, os; sys.path.insert(0, "/home/claude/dial_model")
from face2 import *
OUT = os.environ.get("PARTSOUT", "/home/claude/dial_model/out"); os.makedirs(OUT, exist_ok=True)
NONE = ("", "")
def q(a): return np.clip(np.round(a * 255), 0, 255)
def lift(W_, N, solid):
    """The see-through picture that turns N into W_ when it's set down on it. `solid` is where the part really is."""
    W_, N = np.clip(W_, 0, 1) * 255.0, np.clip(N, 0, 1) * 255.0
    a = np.where(W_ < N, 1 - W_ / np.maximum(N, 1e-3), (W_ - N) / np.maximum(255 - N, 1e-3)).max(2, keepdims=True)
    a = np.clip(np.maximum(a, solid), 0, 1); a = np.where(a < 0.012, 0, a); c = np.where(a > 0, N + (W_ - N) / np.maximum(a, 1e-3), 0)
    return Image.fromarray(np.dstack([np.clip(np.round(c), 0, 255), np.round(a * 255)]).astype("uint8"), "RGBA")
def save(im, n): im.save(f"{OUT}/{n}"); print(n, im.size, os.path.getsize(f"{OUT}/{n}") // 1024, "KB")
def blank_day(S, name=True):
    img = S.plate.copy()
    if name: S.lay(img, 150, 204, S.name, S.bot, S.mn)
    return img
def run():
    D, N = Day(), Night()
    # --- day
    # (no logo in any of these: the radio sets it on the card itself, from its own file)
    base = blank_day(D, name=False); bd = dev_day(base); save(im8(bd), "day.png")
    w = D.plate.copy(); D.lay(w, 150, 204, D.ndl, D.bot, D.md); r = np.s_[204:320, 150:330]
    save(lift(dev_day(w)[r], bd[r], D.md), "needle_day.png")
    sheet = Image.new("RGBA", (480, 450)); cx, cy = 180, int(round(G["time_y"])) - 10; r = np.s_[cy:cy + 150, cx:cx + 120]
    for i, c in enumerate(CHARS):
        sl = np.s_[(i // 4) * 150:(i // 4) * 150 + 150, (i % 4) * 120:(i % 4) * 120 + 120]; w = base.copy(); D.lay(w, cx, cy, D.tray[sl], D.tray0[sl], D.mt[sl]); sheet.paste(lift(dev_day(w)[r], bd[r], D.mt[sl]), ((i % 4) * 120, (i // 4) * 150))
    save(sheet, "digits_day.png")
    jx, jy = int(round(G["dot"][0] - 45)), int(round(G["dot"][1] - 31)); ink = tex((58, 47, 36)) / tex((240, 230, 205)); cr = np.s_[0:72, 364:480]
    for on in (True, False):
        w = base.copy(); a = L(air_mask("ON AIR" if on else "OFF AIR")) * .96; w = w * (1 - a) + w * ink * a; D.lay(w, jx, jy, D.on if on else D.off, D.cor, D.mj); save(im8(dev_day(w)[cr]), f"corner_day_{'on' if on else 'off'}.png")
    # --- night
    base = ld("night_bare", 2); bn = dev_night(base); save(im8(bn), "night.png")
    b0 = dev_night(N.pL); w = N.pG.copy(); N.add(w, 150, 204, N.ndl); r = np.s_[204:320, 150:330]; fe = feather(116, 180, 26)
    W_ = dev_night(w)[r]; W_ = b0[r] + (W_ - b0[r]) * fe; save(lift(W_, b0[r], N.md), "needle_night.png")
    sheet = np.zeros((600, 840, 3)); gx, gy = 135, int(round(G["time_y"])) - 34; r = np.s_[gy:gy + 200, gx:gx + 210]; fe = feather(200, 210, 46)
    for i, c in enumerate(CHARS):
        w = base.copy(); N.add(w, gx, gy, N.g[c]); d = np.clip(np.clip(dev_night(w), 0, 1)[r] ** 2 - np.clip(bn, 0, 1)[r] ** 2, 0, 1) * fe; sheet[(i // 4) * 200:(i // 4) * 200 + 200, (i % 4) * 210:(i % 4) * 210 + 210] = np.sqrt(d)
    save(Image.fromarray(q(sheet).astype("uint8")), "digits_night.png")
    tooth = N.pL / np.maximum(gb(N.pL, 12), 1e-5); col = tex((255, 222, 178)) * 1.25
    for on in (True, False):
        w = base.copy(); lit = L(air_mask("ON AIR" if on else "OFF AIR")) * 0.62; glow = sum(k * gb(lit, rr) for rr, k in ((1.5, 0.16), (4.0, 0.09), (11, 0.045))); w = w + glow * col * np.array([1.0, .74, .42], np.float32) * tooth; w = w * (1 - lit) + col * lit
        N.add(w, jx, jy, N.on if on else np.clip(N.off - N.cor, 0, None), m=20); save(im8(dev_night(w)[cr]), f"corner_night_{'on' if on else 'off'}.png")
if __name__ == "__main__": run()
