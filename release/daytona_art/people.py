import numpy as np, cv2, sys
from PIL import Image
sys.path.insert(0, "/home/claude/xmas"); from kit import *
A = "/home/claude/dt_old/themes/daytona_assets/"
SC = {n: np.asarray(Image.open(A+f"scene_{n}.png").convert("RGBA")) for n in ("day", "night")}
SH = [(20, 20, 24), (244, 244, 240), (40, 132, 70), (64, 70, 82), (32, 66, 160), (206, 26, 38), (236, 120, 30), (244, 200, 40), (90, 60, 140), (120, 186, 220), (150, 156, 168), (226, 120, 150)]
HD = [(196, 160, 106)]*3+[(124, 86, 52)]*3+[(52, 36, 24)]*4+[(20, 20, 24)]*3+[(94, 96, 100)]*2+[(206, 26, 38)]*2+[(32, 66, 160)]*2+[(244, 244, 240)]*3
W, H = 960, 640
def edges():
    rgb = SC["day"][..., :3].astype(int); wall = (rgb.min(-1) > 222) & (rgb.max(-1)-rgb.min(-1) < 12)
    X, Y = [], []
    for x in range(20, 940, 3):
        if abs(x-480) < 40: continue
        ys = np.nonzero(wall[380:, x])[0]+380; ex = 545-(abs(x-480)/480)**2*160
        br = [b for b in np.split(ys, np.nonzero(np.diff(ys) > 1)[0]+1) if len(b) >= 5 and abs(b[-1]-ex) < 45]
        if br: b = max(br, key=len); X.append(abs(x-480)); Y.append(b[-1]+1)
    c = np.polyfit(X, Y, 5)
    for _ in range(4): r = np.array(Y)-np.polyval(c, X); k = np.abs(r) < 4; c = np.polyfit(np.array(X)[k], np.array(Y)[k], 5)
    wl = np.polyval(c, np.abs(np.arange(W)-480))
    X, Y = [], []
    conc = lambda v: (np.abs(v-np.array([[126, 134, 152]])).max(-1) < 34) & (v[:, 2] >= v[:, 0]+4)
    for x in range(6, 954, 4):
        col = rgb[int(wl[x])+6:, x]; ok = ~conc(col); ys = np.nonzero(ok)[0]
        if len(ys) and abs(x-480) > 70: X.append(abs(x-480)); Y.append(ys[-1]+int(wl[x])+6)
    b = np.array([[u, max(y for q, y in zip(X, Y) if abs(q-u) < 10)] for u in range(75, 470, 10)]); lo = np.interp(np.abs(np.arange(W)-480), b[:, 0], b[:, 1]); return wl, cv2.GaussianBlur(lo.astype(np.float32).reshape(1, -1), (0, 0), 6)[0]
WALL, LOW = edges()
def base(look):
    """his picture with the old, frozen people lifted out of the stands"""
    a = SC[look].copy(); rgb = SC["day"][..., :3].astype(int); conc = (np.abs(rgb-np.array([126, 134, 152])).max(-1) < 34) & (rgb[..., 2] >= rgb[..., 0]+4); f = a[600, 480] if False else np.array([*(np.median(a[620:636, 470:490, :3], axis=(0, 1))*.72), 255]).astype(np.uint8)
    yy = np.arange(H)[:, None]; m = (yy > WALL[None]+1) & (yy < LOW[None]+3) & ~conc & (np.abs(np.arange(W)-480)[None] > 46); m = cv2.dilate(m.astype(np.uint8), np.ones((3, 3))).astype(bool) & (yy > WALL[None]+1); a[m] = f; return a
class Crowd:
    def __init__(s, look):
        r = random.Random(12); s.p = []; s.ink = (30, 30, 36) if look == "day" else (12, 12, 18); dim = np.array([1, 1, 1]) if look == "day" else np.array([.46, .46, .52]); t_ = lambda c: tuple(int(v) for v in np.array(c)*dim)
        d = np.gradient(WALL); nrm = np.hypot(1, d)
        for k in range(20):
            x = -4.0+r.uniform(0, 8)
            while x < W+4:
                xi = int(min(W-1, max(0, x))); off = 2+k*10.6; px = x-d[xi]/nrm[xi]*off*(1)+r.uniform(-2, 2); py = WALL[xi]+off/nrm[xi]+r.uniform(-2.5, 2.5); x += 13.2/nrm[xi]**.35
                if not -6 < px < W+6: continue
                pi = int(min(W-1, max(0, px))); h = r.uniform(24, 32)
                if py+h > LOW[pi]+5 or abs(px-480) < 64+r.uniform(0, 14) or py < WALL[pi]-1: continue
                if r.random() < .04: continue
                f = 1-.10*min(1, abs(px-480)/470); skin = r.choice([(232, 190, 150), (232, 190, 150), (196, 150, 110), (124, 86, 52)])
                s.p.append(dict(x=px, y=py, r=4.35*f, w=7.2*f, shirt=t_(r.choice(SH)), head=t_(r.choice(HD)), bot=py+h, skin=t_(skin), ph=r.uniform(0, 6.28), sp=r.uniform(.8, 1.3), arms=r.random(), keen=r.uniform(.5, 1.1), lag=r.uniform(-.25, .35), wig=r.random()))
        s.p.sort(key=lambda p: p["y"])
    def layer(s, t, excite=lambda x, l: 0):
        c = C(W, 280, 2, oy=360); ink = s.ink
        for p in s.p:
            e = min(1.0, max(0.0, excite(p["x"], p["lag"]))*p["keen"]); tt = t*p["sp"]; w, R_ = p["w"], p["r"]
            act = p.get("act", 0.0)                          # one fan doing something on their own (0..1), between moments
            sway = e*1.2*math.sin(tt*6.5+p["ph"])+act*.8*math.sin(t*3+p["ph"]); up = act*3.2+e*(5+3.6*abs(math.sin(tt*5.4+p["ph"]))); x, y = p["x"]+sway, p["y"]-up; top = y+R_+.4
            c.box(p["x"]-w, top, p["x"]+w, p["bot"], p["shirt"], line=ink, lw=.8, r=2.4); c.oval(x, y, R_, R_, p["head"], line=ink, lw=.7)
            lone = act > .35 and p["wig"] < .6
            if (e > .2 and p["arms"] < .55) or lone:
                k = min(1, (e-.2)*3) if not lone else .85
                for sg in ((-1, 1) if p["arms"] < .32 else ((-1,) if p["arms"] < .45 else (1,))):
                    a = sg*(.28+.30*math.sin(tt*7+p["ph"]+sg)); L = 12.5*k; x0, y0 = p["x"]+sg*(w-1.4), top+5; x1, y1 = x0+math.sin(a)*L+sg*1.2, y0-math.cos(a)*L
                    c.line([(x0, y0), (x1, y1)], ink, 3.3, smooth=False); c.line([(x0, y0), (x1, y1)], p["skin"], 2.0, smooth=False)
        return c.np()
def put(b, l):
    """crowd layer (4x) over a 2x float image, in place"""
    q = reduce(l, 2); b[360:640] = b[360:640]*(1-q[..., 3:4])+q[..., :3]
if __name__ == "__main__":
    o = []
    for look in ("day", "night"):
        k = Crowd(look); print(len(k.p)); b = base(look)[..., :3].astype(np.float32)/255
        if look == "day": o.append(SC[look][380:, :, :3].astype(np.float32)/255)
        for ex in ((lambda x, l: 0), (lambda x, l: 1 if 150 < x < 420 else 0)): a = b.copy(); put(a, k.layer(1.3, ex)); o.append(a[380:])
    Image.fromarray((np.clip(np.concatenate(o[:4], 0), 0, 1)*255).astype(np.uint8)).save("z.png")
