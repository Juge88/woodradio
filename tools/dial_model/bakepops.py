"""The pop-ups' small pictures for the radio."""
from bake import *
from face2 import *
WIDTHS = list(range(140, 461, 40))
def full(crop, x, y, fill):
    o = fill.copy(); h, w = crop.shape[:2]; o[y:y + h, x:x + w] = crop; return o
def lay_ratio(base, w_, n, a, x, y, m=10, soft=0.6, keep=1.0):
    img = base.copy(); h, w = a.shape[:2]; r = gb(np.clip(w_ / np.maximum(n, 1e-4), 0, 1.02), soft); r = 1 + (r - 1) * feather(h, w, m) * keep
    img[y:y + h, x:x + w] = img[y:y + h, x:x + w] * r * (1 - a) + w_ * a; return img
def run_pops(only=None):
    D, N = Day(), Night()
    bd = blank_day(D, False); D.lay(bd, 150, 204, D.ndl, D.bot, D.md); D.lay(bd, 150, 204, D.name, D.bot, D.mn); bdv = dev_day(bd)
    bn = N.pG.copy(); N.add(bn, 150, 204, N.ndl); bn[204:320, 150:330] *= 1 - N.mn * 0.95; N.add(bn, 150, 204, N.name, m=28); bnv = dev_night(bn)
    for w in only or WIDTHS:
        cw = min(480, w + 70); x = (480 - cw) // 2; a = ld(f"mask_note{w}", 3, np.s_[3:4]); r = np.s_[170:320, x:x + cw]
        for mode, base, bv, dev, keep in (("day", bd, bdv, dev_day, 1.0), ("night", bn, bnv, dev_night, 0.85)):
            nb = ld(f"{mode}_nbase", 3)[:, x:x + cw]; W_ = lay_ratio(base, ld(f"{mode}_note{w}", 3), nb, a, x, 170, keep=keep)
            save(lift(dev(W_)[r], bv[r], a), f"plate_{mode}_{w}.png")
    a = ld("mask_vneedle", 4, np.s_[3:4]); r = np.s_[105:215, 0:130]
    W_ = D.plate.copy(); base = D.plate.copy(); h, w = a.shape[:2]
    rt = gb(np.clip(ld("day_vneedle", 4) / np.maximum(ld("day_vbase", 4), 1e-4), 0, 1.02), 0.6); f = feather(h, w + 60, 10)[:, 30:30 + w]; rt = 1 + (rt - 1) * f
    W_[r] = W_[r] * rt * (1 - a) + ld("day_vneedle", 4) * a; save(lift(dev_day(W_)[r], dev_day(base)[r], a), "volneedle_day.png")
    base = N.pL.copy(); W_ = base.copy(); fe = feather(h, w + 60, 24)[:, 60:60 + w]; W_[r] += ld("night_vneedle", 4) * fe; save(lift(dev_night(W_)[r], dev_night(base)[r], a), "volneedle_night.png")
if __name__ == "__main__": run_pops([int(v) for v in sys.argv[1:]] or None)
