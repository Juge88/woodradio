"""Dale, February 15 1998: in from the right, two sets of donuts, and a 3 left in the grass."""
import sys, time; import draw; draw.E = 2.3
from draw import *
from scipy.optimize import brentq
from multiprocessing import Pool
FPS, N = 20, 252; T = N/FPS; HZ = 120; K = int(T*HZ)+HZ; TT = np.arange(K)/HZ
RX, FX_, WY = 1.49, 1.49, .80; A_, B_ = .95, 1.05     # the spin centre sits this far ahead / left of the car's middle
T1, D1, GAP, D2 = 3.15, 3.10, .05, 2.75               # start of first spin, how long, breather, second
def ramp(t, t0, d, r=.45):
    """0..1 with a soft start and stop (steady turning in between)"""
    x = np.clip(t-t0, 0, d); k = 1/(d-r); return np.where(x < r, k*x*x/(2*r), np.where(x > d-r, 1-k*(d-x)**2/(2*r), k*(x-r/2)))
def wob(t, seed, f, a): r = random.Random(seed); return sum(a/(i+1)*np.sin(t*f*(1+.63*i)*2*np.pi+r.uniform(0, 6.28)) for i in range(3))
def bump(t, a, b, w=.25): S = lambda u: np.clip(u, 0, 1)**2*(3-2*np.clip(u, 0, 1)); return S((t-a)/w)*S((b-t)/w)
T3 = T1+D1+GAP; T4 = T3+D2
def path(push, u_in=34.5):
    t = TT; th = math.pi+2*math.pi*(2.30*ramp(t, T1, D1)+1.70*ramp(t, T3, D2))
    spin = np.gradient(th, 1/HZ); th = th-.13*(1-np.clip(t/(T1-.5), 0, 1)**2)+wob(t, 1, .9, .035)*bump(t, .2, T1, .5)-.20*np.exp(-((t-T1+.15)/.28)**2)+.34*np.exp(-((t-T4-.18)/.26)**2)*np.sin((t-T4)*9)+.10*wob(t, 4, 1.1, .5)*bump(t, T4+.3, 99, .3)
    surge = 1+wob(t, 2, .55, .10); u = u_in*(1-.55*np.clip(t/T1, 0, 1))*(1-ramp(t, T1-.55, 1.15)); mid = T1+D1+GAP/2; u += push*np.exp(-((t-mid)/.24)**2); u += 32*np.clip((t-T4+.12)/2.0, 0, 1)**1.2
    vx = u+np.maximum(spin, 0)*B_*surge; vy = -spin*A_*(1+wob(t, 3, .7, .10)); vy = vy+1.2*np.exp(-((t-T4-.25)/.25)**2)
    c, s = np.cos(th), np.sin(th); vs, vn = vx*c-vy*s, vx*s+vy*c; S = np.cumsum(vs)/HZ; Nn = np.cumsum(vn)/HZ; cs, cn = S+c*A_-s*B_, Nn+s*A_+c*B_
    return dict(th=th, spin=np.gradient(th, 1/HZ), S=S, N=Nn, cs=cs, cn=cn, vx=vx, vy=vy, vs=vs, vn=vn)
i1, i2 = int((T1+.62*D1)*HZ), int((T3+.5*D2)*HZ); SEP = 4.7
push = brentq(lambda p: (lambda q: q["cn"][i1-30:i1+30].mean()-q["cn"][i2-30:i2+30].mean()-SEP)(path(p)), 0, 60); M = path(push)
CS, CN = -15.0, (47.6-23.0)/draw.E                       # the lower loop's centre
ds, dn = CS-(M["cs"][i1-30:i1+30].mean()+M["cs"][i2-30:i2+30].mean())/2, CN-M["cn"][i2-30:i2+30].mean()
for k in ("S", "cs"): M[k] = M[k]+ds
for k in ("N", "cn"): M[k] = M[k]+dn
C1 = np.array([M["cs"][i1-30:i1+30].mean(), M["cn"][i1-30:i1+30].mean()]); C2 = np.array([M["cs"][i2-30:i2+30].mean(), M["cn"][i2-30:i2+30].mean()])
# the body rides on springs: leans out of the turn, squats on the gas, shakes over the turf
def spring(target, w=11.0, z=.32):
    x = v = 0.0; out = []
    for q in target: v += (w*w*(q-x)-2*z*w*v)/HZ; x += v/HZ; out.append(x)
    return np.array(out)
acc_l = M["vx"]*M["spin"]; acc_f = np.gradient(M["vx"], 1/HZ); rough = np.clip(np.hypot(M["vx"], M["vy"])/9, 0, 1)
ROLL = spring(np.clip(-.0058*acc_l, -.12, .12)+wob(TT, 7, 2.6, .018)*rough); PITCH = spring(np.clip(.0040*acc_f, -.06, .06)+.022*np.clip(M["spin"]/5, 0, 1)+wob(TT, 8, 3.1, .014)*rough); HOP = np.maximum(0, spring(.03*rough*np.sin(TT*31)+.02*rough*np.sin(TT*47+1), 26, .4))
GAS = np.clip(M["spin"]/4.2, 0, 1)*(1+wob(TT, 9, 1.3, .16))+.9*bump(TT, T4-.1, T4+1.3, .3)+.7*np.exp(-((TT-T1-D1)/.3)**2)
def at(a, t): return np.interp(t, TT, a)
def wheel(k, rear, side): c, s = math.cos(M["th"][k]), math.sin(M["th"][k]); x, y = (-RX if rear else FX_), side*WY; return M["S"][k]+c*x-s*y, M["N"][k]+s*x+c*y
def carve(p):
    """how deep he digs here: hard on the gas round the outside, easing off by the open side of the 3"""
    p = np.asarray(p); c = C1 if abs(p[1]-C1[1]) < abs(p[1]-C2[1]) else C2; a = abs(math.degrees(math.atan2(p[1]-c[1], -(p[0]-c[0])))); lim = 50
    return .03+.97*min(1, max(0, (a-lim)/14))
class Dale:
    def __init__(s):
        r = random.Random(33); s.puffs, s.clods = [], []; wh = lambda k: M["vs"][k]
        for k in range(0, K-1):
            t = TT[k]; g = GAS[k]; c, q = math.cos(M["th"][k]), math.sin(M["th"][k]); mv = np.array([M["vs"][k], M["vn"][k]]); sp = np.hypot(*mv)
            slide = min(1, abs(M["vy"][k])/3.5)
            for side in (-1, 1):
                w = np.array(wheel(k, True, side))
                if r.random() < (.80*g+.05*(sp > 5))*.62:      # turf off the back tyres
                    v = r.uniform(3.5, 11)*(.45+.55*g); ang = r.gauss(0, .30); f = np.array([math.cos(M["th"][k]+ang), math.sin(M["th"][k]+ang)]); vel = mv*.45-f*v
                    s.clods.append([t, *w, .05, *vel, r.uniform(1.0, 5.6)*(.5+.5*g), r.choice((.05, .07, .09, .12, .17)), r.choice([(58, 112, 40), (74, 132, 50), (44, 88, 32), (96, 70, 40), (72, 52, 30), (110, 84, 50)]), r.uniform(0, 3), r.uniform(-16, 16)])
                if r.random() < .16*g+.05*slide+.012*(sp > 6):
                    f = np.array([c, q]); vel = mv*.22-f*r.uniform(.8, 3.6)*g+np.array([r.gauss(0, .5), r.gauss(0, .4)]); s.puffs.append([t, *w, .2, *vel, r.uniform(.35, 1.0), r.uniform(.40, .7), r.uniform(1.5, 2.9)*(.5+.5*min(1, g+.2)), r.uniform(1.2, 2.5), r.uniform(.12, .26)*(.35+.65*min(1, g+slide*.4)), r.randrange(32), r.uniform(.92, 1.03)])
        s.fl = []
        for b in s.clods:
            t0, S, Q, h, vs, vn, vh = b[:7]; an, wa = b[9], b[10]; out = []; dt = 1/60
            for _ in range(int((T-t0)*60)+3):
                out.append((S, Q, h, an))
                if h <= .02 and abs(vh) < .5: break
                vh -= 11*dt; S += vs*dt; Q += vn*dt; h += vh*dt; an += wa*dt; vs *= .985; vn *= .985
                if h < .02: h = .02; vh = -vh*.18; vs *= .3; vn *= .3; wa *= .2
            s.fl.append(out)
        s.dig = np.zeros((Y1-Y0, W), np.float32); s.scuff = np.zeros_like(s.dig); s.k = 0; s.grit = (cv2.GaussianBlur(np.random.default_rng(2).random((Y1-Y0, W)).astype(np.float32), (0, 0), .9)-.5)*3.2
    def ground(s, t):
        """torn turf: every pass takes a bit more"""
        k1 = min(K-2, int(t*HZ))
        while s.k < k1:
            k = s.k; s.k = min(k1, k+3); g = min(1.1, GAS[k]); sp = np.hypot(M["vs"][k], M["vn"][k])
            for side in (-1, 1):
                a, b = wheel(k, True, side), wheel(s.k, True, side); spinning = T1+.35 < TT[k] < T4; d = g*(carve(a) if spinning else .10); w = max(1.0, (.40 if spinning else .34)*ppm(*a)*.95); buf = np.zeros_like(s.dig, np.uint8); p, q = scr(*a), scr(*b); x0, x1 = int(min(p[0], q[0])-9), int(max(p[0], q[0])+9)
                if x1 < 2 or x0 > W-2: continue
                cv2.line(buf, (int(p[0]*16), int((p[1]-Y0)*16)), (int(q[0]*16), int((q[1]-Y0)*16)), 255, max(1, int(round(w))), cv2.LINE_AA, 4); sl = np.s_[:, max(0, x0):min(W, x1)]
                s.dig[sl] = np.maximum(s.dig[sl], np.minimum(1.15, s.dig[sl]+buf[sl].astype(np.float32)/255*d*.15)); s.scuff[sl] = np.maximum(s.scuff[sl], buf[sl].astype(np.float32)/255*(.30 if spinning else .24)*min(1, .3+g))
        d = np.clip(s.dig*(1+.75*s.grit), 0, 1); a = np.clip(d*1.35, 0, .96); a2 = np.maximum(a, np.clip(s.scuff*(1+.4*s.grit), 0, .5)); u = np.clip((d-.35)/.65, 0, 1)[..., None]; col = np.array([.50, .37, .21], np.float32)*(1-u)+np.array([.30, .205, .115], np.float32)*u
        col = np.where((s.scuff*1.0 > a)[..., None], np.array([.30, .34, .15], np.float32), col); return np.concatenate([col*a2[..., None], a2[..., None]], -1).astype(np.float32)
    def bits(s, F, lst):
        if not lst: return
        L = np.zeros((Y1-Y0, W, 4), np.uint8)
        for (S, Q, h, an), sz, c in lst:
            x, y = scr(S, Q, h); r = max(.75, sz*ppm(S, Q)*1.25); pts = np.array([[x+math.cos(an+g)*r*m, y-Y0+math.sin(an+g)*r*m*.7] for g, m in ((0, 1), (1.7, .7), (3.1, .9), (4.6, .6))]); cv2.fillPoly(L, [(pts*16).astype(np.int32)], (*c, 255), cv2.LINE_AA, 4)
        over(F, L.astype(np.float32)/255)
    def overlay(s, t):
        F = s.ground(t).copy(); st = [at(M[k], t) for k in ("S", "N")]; dc = dist(*st); far, near, rest = [], [], []
        for b, o in zip(s.clods, s.fl):
            if b[0] > t: continue
            j = int((t-b[0])*60); landed = j >= len(o)-1; q = o[min(j, len(o)-1)]
            tgt = (rest if t-b[0]-len(o)/60 < .4+b[7]*5 else None) if landed else (far if dist(q[0], q[1]) > dc else near)
            if tgt is not None: tgt.append((q, b[7]*(max(.1, .8-(t-b[0]-len(o)/60)*.6) if landed else 1), b[8]))
        s.bits(F, rest); pf, pn = [], []
        for p in s.puffs:
            if p[0] > t: break
            ag = t-p[0]; life = p[8]
            if ag > life: continue
            dr = (1-math.exp(-1.9*ag))/1.9; S = p[1]+p[4]*dr+.55*ag; Q = p[2]+p[5]*dr+.2*ag; h = p[3]+p[6]*(1-math.exp(-.9*ag))/.9; R = p[7]+(p[9]-p[7])*(1-math.exp(-2.1*ag)); u = ag/life; al = p[10]*min(1, ag/.09)*(1-u)**1.25; d = dist(S, Q); (pf if d > dc-.4 else pn).append((d, S, Q, h+R*.2, R, al, p[11], p[12]))
        def cloud(l):
            if not l: return
            hl = np.zeros(((Y1-Y0)//2, W//2, 4), np.float32)
            for d, S, Q, h, R, al, k, tn in sorted(l, key=lambda q: -q[0]): x, y = scr(S, Q, h); puff(hl, x, y, R*ppm(S, Q), al, np.array([.97, .905, .775], np.float32)*tn, k)
            over(F, cv2.resize(hl, (W, Y1-Y0), interpolation=cv2.INTER_LINEAR))
        cloud(pf); s.bits(F, far)
        if abs(math.degrees(math.atan2(*reversed([1, 0])))) >= 0 and scr(*st)[0] > -40:
            acc = None; n = 4 if (abs(at(M["spin"], t)) > .8 or np.hypot(at(M["vs"], t), at(M["vn"], t)) > 7) else 2
            for j in range(n):
                q = t-.026*j/n; X, Z, h = track(at(M["S"], q), at(M["N"], q)); l = Image.new("RGBA", (W, H), (0, 0, 0, 0)); C.render_car(l, "c3_98", float(X), float(Z), float(h)+at(M["th"], q), E=draw.E*5.2/5.1, night=False, lift=float(at(HOP, q))*draw.E, roll=float(at(ROLL, q)), pitch=float(at(PITCH, q)))
                a = np.asarray(l)[Y0:Y1].astype(np.float32)/255; a = np.concatenate([a[..., :3]*a[..., 3:4], a[..., 3:4]], -1); acc = a if acc is None else acc+a
            over(F, acc/n)
        s.bits(F, near); cloud(pn); F *= CLIP[..., None]; return cv2.resize(F, (W//2, (Y1-Y0)//2), interpolation=cv2.INTER_AREA)
_d = None
def go(rng):
    global _d; _d = _d or Dale(); return [_d.overlay(i/FPS).astype(np.float16) for i in rng]
if __name__ == "__main__":
    print("push %.1f  loops at" % push, C1.round(1), C2.round(1), "end", M["S"][int(T*HZ)-1].round(1), "start", M["S"][0].round(1), "off left at", next((TT[k] for k in range(int(T4*HZ), K) if scr(M["S"][k], M["N"][k])[0] < -30), None))
    if len(sys.argv) > 1:
        import sys as _s; _s.path.insert(0, '/home/claude/dayt'); import old_clips as O; bg = O.bg[False].astype(np.float32); d = Dale(); print(len(d.clods), len(d.puffs)); t0 = time.time(); ims = []
        for t in [float(a) for a in sys.argv[1].split(",")]: o = d.overlay(t); f = bg.copy(); f[170:300] = f[170:300]*(1-o[..., 3:4])+o[..., :3]*255; ims.append(cv2.resize(f[182:282, 20:420].clip(0, 255).astype(np.uint8), None, fx=1.7, fy=1.7, interpolation=cv2.INTER_CUBIC))
        print("s/frame", (time.time()-t0)/len(ims)); Image.fromarray(np.concatenate([np.concatenate(ims[i:i+3], 1) for i in range(0, len(ims), 3)], 0)).save("look.png")
    else:
        with Pool(2) as p: r = p.map(go, [list(range(k, min(N, k+114))) for k in range(0, N, 114)], 1)
        np.save("ov_dale.npy", np.stack([f for q in r for f in q]))
