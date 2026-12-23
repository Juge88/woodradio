"""Draws the simulated wreck with the approved car art, straight onto the speedway picture."""
import math, random, numpy as np, cv2, sys
from PIL import Image, ImageDraw
sys.path.insert(0, '/home/claude/crash')
import dt3_world as Wd, dt3_car as C
Wd.XSF = 0.0; E = 2.05; W, H = 960, 640; Y0, Y1 = 340, 600; P2 = Wd.project
_X = np.linspace(-460, 460, 9201); _S = np.concatenate([[0], np.cumsum(np.hypot(np.diff(_X), np.diff(Wd.zwall(_X))))]); _S -= np.interp(0, _X, _S)
def track(s, n):
    X = np.interp(np.asarray(s, float)*E, _S, _X); z, sl = Wd.zwall(X), Wd.zslope(X); q = np.sqrt(1+sl*sl); n = np.asarray(n, float)*E; return X-sl*n/q, z+n/q, np.arctan(sl)
def scr(s, n, h=0.0): X, Z, _ = track(s, n); return P2(X, np.asarray(h, float)*E, Z)
def dist(s, n): X, Z, _ = track(s, n); return float(np.hypot(X, Z))
def ppm(s, n): return Wd.FA*E/dist(s, n)               # canvas pixels per car-metre
# everything on the track is behind the outside wall as we look down at it
_x, _y = P2(_X, 0.95, Wd.zwall(_X)); WALLTOP = np.interp(np.arange(W), _x, _y)
CLIP = np.clip(WALLTOP[None]-np.arange(Y0, Y1)[:, None]+.5, 0, 1).astype(np.float32)
_mesh = C.build_mesh; DENT = []; WnC = C.COT["W"]
def bent(st):
    f = _mesh(st)
    if not any(q["kind"] == "floor" for q in f):         # a dark belly, for when one gets off the ground
        w_ = st["W"]; f.append(dict(tex="aero", p=[(.02, .036, 0), (.98, .03, 0), (.98, .03, w_), (.02, .036, w_)], uv=[(4, 4), (10, 4), (10, 10), (4, 10)], two=False, kind="floor"))
    if not DENT: return f
    out = []; Wn = st["W"]
    def mv(p):
        a, z = (p[0]-.5)*5.2, (p[2]-Wn/2)*5.2; dx = dz = 0.0; y = p[1]
        for lx, lz, dep, nx, nz, sd in DENT:
            g = math.exp(-(((a-lx)/.85)**2+((z-lz)/.75)**2)); w = 1+.45*math.sin(a*9+y*70+sd)*math.cos(z*7+sd*2); dx += nx*dep*g*w; dz += nz*dep*g*w; y += .055*dep*g*math.sin(a*6+z*5+sd)*(1 if y > .08 else 0)
        return ((a+dx)/5.2+.5, y, (z+dz)/5.2+Wn/2)
    for q in f: r = dict(q); r["p"] = [mv(p) for p in q["p"]]; out.append(r)
    return out
C.build_mesh = bent
def car(lay, name, st, dents):
    """st: s, n, z, a, roll, pitch"""
    global DENT; s, n, z, a, roll, pitch = st; X, Z, h = track(s, n); DENT = dents
    C.render_car(lay, name, float(X), float(Z), float(h)+a, E=E*5.2/5.1, night=True, lift=float(z)*E, roll=roll, pitch=pitch); DENT = []
def car_layer(name, sts, dents):
    """a car averaged over the shutter; returns premultiplied float rgba of the band, and its box"""
    acc = None
    for st in sts:
        l = Image.new("RGBA", (W, H), (0, 0, 0, 0)); car(l, name, st, dents); bb = l.getbbox()
        if not bb: continue
        a = np.asarray(l)[Y0:Y1].astype(np.float32)/255; a = np.concatenate([a[..., :3]*a[..., 3:4], a[..., 3:4]], -1); acc = a if acc is None else acc+a
    return None if acc is None else acc/len(sts)
def over(dst, src, k=None): dst *= (1-src[..., 3:4]); dst += src
# ---- smoke: soft billows with a lit top, drawn at half size
def _puffs():
    out = []; r = np.random.default_rng(7); yy, xx = np.mgrid[-1:1:64j, -1:1:64j]
    for k in range(10):
        nz = sum(cv2.resize(r.random((g, g)).astype(np.float32), (64, 64), interpolation=cv2.INTER_CUBIC)*w for g, w in ((4, .5), (8, .32), (15, .18))); rr = np.hypot(xx, yy)+(nz-.5)*.75; a = np.clip((.86-rr)/.55, 0, 1); a = a*a*(3-2*a); a *= np.clip((1-np.hypot(xx, yy))/.12, 0, 1)
        light = np.clip(.80-.30*yy-.10*xx+(nz-.5)*.55, .45, 1.12); out.append((a.astype(np.float32), light.astype(np.float32)))
    return out
PUFF = _puffs()
def puff(hl, x, y, r, al, tone, k):
    """hl: half-size premultiplied band"""
    x, y, r = x/2, (y-Y0)/2, r/2; d = int(max(3, r*2)); x0, y0 = int(round(x-d/2)), int(round(y-d/2)); X0, X1, Y_0, Y_1 = max(0, x0), min(hl.shape[1], x0+d), max(0, y0), min(hl.shape[0], y0+d)
    if X1 <= X0 or Y_1 <= Y_0: return
    a, l = PUFF[k % 10]
    if k & 16: a, l = a[:, ::-1], l[:, ::-1]
    a = cv2.resize(a, (d, d), interpolation=cv2.INTER_AREA if d < 64 else cv2.INTER_LINEAR)[Y_0-y0:Y_1-y0, X0-x0:X1-x0]*al; l = cv2.resize(l, (d, d), interpolation=cv2.INTER_LINEAR)[Y_0-y0:Y_1-y0, X0-x0:X1-x0]
    t = hl[Y_0:Y_1, X0:X1]; t *= (1-a[..., None]); t[..., :3] += (l*a)[..., None]*tone; t[..., 3] += a
