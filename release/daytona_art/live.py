import sys; exec(open('/home/claude/dayt/face.py').read().split('if __name__')[0])
sys.path[:0] = ["/home/claude/live", "/home/claude/dayt"]
import subprocess, math, numpy as np, cv2
D.LOOK["day"].update(bg=(146, 192, 232), logo=(200, 30, 40))
import people as P, old_clips as O
from kit import *
from radio.face import face_background
ss = lambda v: (lambda u: u*u*(3-2*u))(min(1, max(0, v)))
class World:
    def __init__(s, look):
        s.look, s.night = look, look == "night"; D._scene_cache.clear(); F._theme_bg_cache.clear()
        s.face = np.asarray(face(s.night).convert("RGB")).astype(np.float32); D._bg_cache.clear(); s.bg1 = D._plain_background(s.night).astype(np.float32)
        s.diff = s.face-s.bg1; s.m = np.clip((np.abs(s.diff).max(-1)-28)/42, 0, 1)[..., None]
        keep = D.scene; D.scene = lambda n: Image.new("RGBA", (960, 640), (0, 0, 0, 0)); F._theme_bg_cache.clear(); s.sky = np.asarray(face_background(s.night).convert("RGB")).astype(np.float32)/255; D.scene = keep; F._theme_bg_cache.clear()
        a = P.base(look).astype(np.float32)/255; al = a[..., 3].copy(); s.parts = []
        if not s.night:                                    # lift the clouds and the blimp off so they can drift
            c, l, st, _ = cv2.connectedComponentsWithStats((al[:300] > .03).astype(np.uint8)); r = random.Random(3)
            for i in range(1, c):
                x, y, w, h, n = st[i]
                if n < 60 or w > 700 or y+h >= 299: continue
                cut = np.zeros((h, w, 4), np.float32); mk = l[y:y+h, x:x+w] == i; cut[mk] = a[y:y+h, x:x+w][mk]; cut[..., :3] *= cut[..., 3:4]; s.parts.append((x, y, cut, 60 < w < 80 and h < 40 and 600 < x < 760, r.uniform(2.2, 4.2))); a[y:y+h, x:x+w][mk] = 0
            s.parts.sort(key=lambda p: p[3])
        s.a = a; s.crowd = P.Crowd(look); s.under = s.sky*(1-a[..., 3:4]); s.over_ = a[..., :3]*a[..., 3:4]
        s.fl = random.Random(9); s.flash = []
    def put(s, im, spr, x, y, rot=0):
        h, w = spr.shape[:2]; M = cv2.getRotationMatrix2D((w/2, h/2), rot, 1); M[0, 2] += x; M[1, 2] += y; q = cv2.warpAffine(spr, M, (960, 330), flags=cv2.INTER_LINEAR); im[:330] = im[:330]*(1-q[..., 3:4])+q[..., :3]
    def frame(s, t, excite, clip=None, sky=None, flag=0, glow=None, crowd_flash=0):
        im = s.sky.copy()
        for x, y, spr, blimp, v in s.parts:
            if blimp: s.put(im, spr, x-60+t*7.0, y+3.2*math.sin(t*.8), 1.6*math.sin(t*.55))
            else: s.put(im, spr, x+t*v, y)
        if sky: sky(im)
        im = im*(1-s.a[..., 3:4])+s.over_ 
        f1 = reduce(im, 2)
        if clip is not None:
            old = O.bg[s.night].astype(np.float32); d = np.abs(clip-CLEAN[s.look]).max(-1); mk = cv2.GaussianBlur(((d > 9)*1.0).astype(np.float32), (0, 0), .5)[..., None]; mk = np.clip(mk*1.6, 0, 1); mk[:178] = 0; f1 = f1*(1-mk)+clip/255*mk
        q = reduce(s.crowd.layer(t, excite), 4); f1[180:320] = f1[180:320]*(1-q[..., 3:4])+q[..., :3]
        if flag > .02:                                     # the flagman, waving
            c = C(100, 90, 8, ox=430, oy=400); sw = math.sin(t*7.5)*.62*flag; hx, hy = 486, 477; a_ = -.15+sw; tx, ty = hx+math.sin(a_)*(31*flag+4), hy-math.cos(a_)*(31*flag+4); ink = s.crowd.ink
            c.line([(484, 484), (hx, hy)], ink, 4.2, smooth=False); c.line([(484, 484), (hx, hy)], (244, 244, 240) if not s.night else (190, 192, 196), 2.8, smooth=False); c.line([(hx, hy), (tx, ty)], ink, 1.6, smooth=False)
            dx, dy = math.sin(a_), -math.cos(a_); px, py = dy, -dx; dr = -1 if math.cos(t*7.5) > 0 else 1; L, wd = 33, 19; top, bot = [], []
            for i in range(9): f = i/8; wv = 3.0*f*math.sin(f*6-t*17); ox, oy = -px*dr*L*f, -py*dr*L*f; top.append((tx+ox+dx*wv, ty+oy+dy*wv+2.2*f)); bot.append((tx-dx*wd+ox+dx*wv, ty-dy*wd+oy+dy*wv+2.2*f))
            c.path(top+bot[::-1], True, False).fill((34, 150, 66) if not s.night else (30, 132, 60), line=ink, lw=.9); q = reduce(c.np(), 16); y0, x0 = 200, 215
            f1[y0:y0+q.shape[0], x0:x0+q.shape[1]] = f1[y0:y0+q.shape[0], x0:x0+q.shape[1]]*(1-q[..., 3:4])+q[..., :3]
        if glow is not None: g = np.array(glow, np.float32); f1[176:] = f1[176:]*(1+g*1.1)+g*.035
        if s.night:                                        # camera flashes in the stands
            if s.fl.random() < .16+crowd_flash:
                if s.fl.random() < .55: p = s.fl.choice(s.crowd.p); s.flash.append([p["x"]/2, p["y"]/2-1, 0, 1.0])
                else: s.flash.append([s.fl.uniform(165, 318), s.fl.uniform(173, 178), 0, .55])
            for f in s.flash:
                k = (1, .8, .3)[f[2]]*f[3]; g = np.zeros((320, 480), np.float32); cv2.circle(g, (int(f[0]*16), int(f[1]*16)), 14, k, -1, cv2.LINE_AA, 4); L = 5*f[3]
                for ax, ay in ((L, 0), (0, L)): cv2.line(g, (int((f[0]-ax)*16), int((f[1]-ay)*16)), (int((f[0]+ax)*16), int((f[1]+ay)*16)), k*.6, 1, cv2.LINE_AA, 4)
                g += cv2.GaussianBlur(g, (0, 0), 2.6)*1.8; f1 += g[..., None]*np.float32([.95, .98, 1]); f[2] += 1
            s.flash = [f for f in s.flash if f[2] < 3]
        c1 = np.clip(f1, 0, 1)*255; return (np.clip(c1+s.diff, 0, 255)*(1-s.m)+s.face*s.m).astype(np.uint8)
def passing(k):
    """when the field reaches and leaves each spot in the stands"""
    n = O.J[k]["frames"]; night = O.J[k]["night"]; lo, hi = [], []; ref = CLEAN["night" if night else "day"]
    for i in range(n):
        d = np.abs(O.frame(k, i)[0].astype(np.float32)-ref).max(-1)[186:290] > 26; xs = np.nonzero(d.sum(0) > 3)[0]; lo.append(xs.min()*2 if len(xs) else None); hi.append(xs.max()*2 if len(xs) else None)
    arr, dep = {}, {}
    for x in range(0, 961, 20):
        a = next((i for i in range(n) if hi[i] is not None and hi[i] >= x-70), n); b = max([i for i in range(n) if lo[i] is not None and lo[i] <= x+30 and i > a] or [n]); arr[x], dep[x] = a/25, b/25
    X = sorted(arr); return lambda t: (lambda x, lag: ss((t-np.interp(x, X, [arr[q] for q in X])+lag+.2)/.35)*ss((np.interp(x, X, [dep[q] for q in X])+.7+lag-t)/.8))
CLEAN = {k: O.bg[k == "night"].astype(np.float32) for k in ("day", "night")}

# ---- the jets: a diamond sweeping up across the sky, trailing smoke
def jet():
    c = C(92, 50, 6, ox=-46, oy=-25); nv, dk, yl, ink = (24, 40, 92), (14, 24, 58), (246, 200, 50), (10, 14, 28)
    c.poly([(-20, 2), (-33, 15), (-25, 15), (2, 5)], dk, line=ink, lw=.9); c.poly([(-26, 14), (-31, 15), (-25, 15), (-20, 11)], yl)
    c.path([(41, 0), (31, -3.4), (20, -5.6), (6, -5.4), (-14, -5), (-30, -4), (-37, -2.4), (-37, 3), (-20, 4.6), (4, 5), (22, 3.6), (33, 1.8)], True, True, .6).fill(nv, line=ink, lw=1)
    c.path([(26, -4.4), (20, -8.2), (12, -8.4), (5, -5.4)], True, True, .7).fill((150, 196, 226), line=ink, lw=.9); c.line([(15.5, -8.3), (16, -5)], ink, .8, smooth=False)
    c.poly([(-16, -4.6), (-29, -17), (-35, -17), (-31, -4)], nv, line=ink, lw=1); c.poly([(-27, -14.6), (-29, -17), (-35, -17), (-34.2, -14.6)], yl)
    c.line([(34, .2), (-34, 1)], yl, 1.5, smooth=False); c.poly([(6, 1.5), (-15, 20), (-24, 20), (-13, 1.5)], nv, line=ink, lw=1); c.poly([(-11.6, 17), (-15, 20), (-24, 20), (-22.6, 17)], yl); c.oval(-37.4, .4, 1.6, 2.4, (255, 190, 90)); return reduce(c.np(), 3)
JET = None
class Jets:
    D_ = 5.0; OFF = ((0, 0), (-62, -27), (-58, 30), (-122, 2)); SM = ((250, 250, 250), (214, 40, 48), (40, 74, 170), (250, 250, 250))
    def __init__(s): global JET; JET = JET if JET is not None else jet(); s.puff = []; s.last = None; s.r = random.Random(4)
    def pos(s, t, k=0):
        u = t/s.D_; x = -120+1260*(u**1.12); y = 262-228*ss(u*.92+.02)-26*math.sin(u*math.pi); sc = .42+.68*u; return x, y, sc
    def smoke(s, im, t):
        for q in np.arange(s.last if s.last is not None else t-.04, t, .012):
            if q < 0 or q > s.D_: continue
            for k, (ox, oy) in enumerate(s.OFF):
                x, y, sc, an = s.one(q, k); s.puff.append([x-math.cos(an)*38*sc, y+math.sin(an)*38*sc, q, sc, s.SM[k], s.r.uniform(-1, 1), s.r.uniform(-1, 1)])
        s.last = t; c = C(960, 330, 1)
        for x, y, q, sc, col, a, b in s.puff:
            g = t-q; 
            if g > 4.2: continue
            r = sc*(2.6+4.6*(1-math.exp(-g*.9))+1.0*g); c.oval(x-g*5+a*g*2.6*sc, y+g*2.4+b*(1.2+g*2.6)*sc, r, r, col, a=.34*(1-g/4.2)**1.3)
        l = blur(c.np(), 1.1); im[:330] = im[:330]*(1-l[..., 3:4])+l[..., :3]
    def jets(s, im, t):
        for k in (3, 1, 2, 0):
            x, y, sc, an = s.one(t, k)
            if -80 < x < 1040: h, w = JET.shape[:2]; f = sc/2*1.0; M = cv2.getRotationMatrix2D((w/2, h/2), math.degrees(an), f); M[0, 2] += x-w/2; M[1, 2] += y-h/2; q = cv2.warpAffine(cv2.GaussianBlur(JET, (0, 0), max(.01, .32/f)), M, (960, 330), flags=cv2.INTER_LINEAR); im[:330] = im[:330]*(1-q[..., 3:4])+q[..., :3]
    def draw(s, im, t): s.smoke(im, t); s.jets(im, t)
    def one(s, t, k):
        x, y, sc = s.pos(t); x2, y2, _ = s.pos(t+.05); an = math.atan2(-(y2-y), x2-x); ox, oy = s.OFF[k]; ox += 2.6*math.sin(t*1.7+k*2); oy += 1.8*math.sin(t*2.3+k); return x+(ox*math.cos(an)+oy*math.sin(an))*sc, y+(-ox*math.sin(an)+oy*math.cos(an))*sc, sc, an

class Fireworks:
    COL = [(255, 92, 84), (120, 170, 255), (255, 206, 110), (236, 240, 255), (120, 236, 150), (214, 130, 255), (255, 150, 70)]
    def __init__(s, shots): s.shots = shots; r = np.random.default_rng(2); s.v = []; s.r = r
        # each shot: (time of burst, x, y, size, colour, kind)
    def draw(s, im, t):
        L = np.zeros((360, 960, 3), np.float32); g = np.zeros(3, np.float32)
        for n, (t0, x, y, size, ci, kind) in enumerate(s.shots):
            a = t-t0; col = np.float32(s.COL[ci])/255
            if -1.0 < a < 0:                               # going up
                q = lambda k: (x+(1-(1+k))*0+18*math.sin(n)*(-k), y+(352-y)*(-k)**1.9)
                for j in range(9): p1, p2 = q(max(-1, a-j*.02)), q(max(-1, a-(j+1)*.02)); cv2.line(L, tuple(int(v*16) for v in p1), tuple(int(v*16) for v in p2), tuple(float(v) for v in np.float32([1, .86, .6])*(1-j/9)*.9), 2 if j < 3 else 1, cv2.LINE_AA, 4)
            life = {"willow": 3.0, "peony": 2.0, "crackle": 2.3, "ring": 1.7}[kind]
            if 0 <= a < life:
                rg = np.random.default_rng(n+5); N = {"willow": 90, "peony": 150, "crackle": 120, "ring": 46}[kind]
                th = rg.uniform(0, 2*np.pi, N); z = rg.uniform(-1, 1, N); rad = np.sqrt(1-z*z) if kind != "ring" else np.ones(N); th = np.arange(N)/N*2*np.pi if kind == "ring" else th; sp = size*rg.uniform(.86, 1.06, N)*(1 if kind != "ring" else .8)
                vx, vy = np.cos(th)*rad*sp, np.sin(th)*rad*sp*(1 if kind != "ring" else .42); k = {"willow": 1.5, "peony": 2.3, "crackle": 2.0, "ring": 2.2}[kind]; G = 26 if kind == "willow" else 17
                pos = lambda b: (x+vx*(1-np.exp(-k*b))/k*2.3, y+vy*(1-np.exp(-k*b))/k*2.3+G*b*b); tail = {"willow": .34, "peony": .11, "crackle": .09, "ring": .08}[kind]; fade = (1-a/life)**(1.1 if kind == "willow" else 1.5); hot = math.exp(-a*5); cc = col*(1-hot)+np.float32([1, .97, .9])*hot
                seg = 4 if kind == "willow" else 2; tw = np.ones(N) if a < life*.5 or kind == "willow" else (rg.random(N)+(t*11+np.arange(N)*.37) % 1 > .95).astype(float)
                if kind == "crackle" and a > life*.45: tw = (np.random.default_rng(int(t*25)*31+n).random(N) < .28)*2.0; cc = np.float32([1, .93, .72])
                pts = [pos(max(0, a-tail*j/seg)) for j in range(seg+1)]
                for j in range(seg-1, -1, -1):
                    (xa, ya), (xb, yb) = pts[j], pts[j+1]; w = fade*(1-j/seg)**1.2
                    for i in np.nonzero(tw > 0)[0]: cv2.line(L, (int(xa[i]*16), int(ya[i]*16)), (int(xb[i]*16), int(yb[i]*16)), tuple(float(v) for v in cc*w*tw[i]), 2, cv2.LINE_AA, 4)
                if a < .45: fl = np.zeros((360, 960), np.float32); cv2.circle(fl, (int(x), int(y)), int(size*.35), 1, -1); L += cv2.GaussianBlur(cv2.resize(fl, (240, 90)), (0, 0), size*.09).repeat(4, 0).repeat(4, 1)[..., None]*cc*.55*(1-a/.45)
                g += col*max(0, 1-a/1.1)**2*min(1, size/110)
        im[:360] = im[:360]+(L*1.15+cv2.GaussianBlur(L, (0, 0), 3)*.55+cv2.resize(cv2.GaussianBlur(cv2.resize(L, (240, 90)), (0, 0), 3.5), (960, 360))*.25)*np.linspace(1, .55, 360)[:, None, None]; s.glow = np.minimum(g, 1)*.6
if __name__ == "__main__":
    test = "test" in sys.argv
    out = "z" if test else None
