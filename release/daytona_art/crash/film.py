import json, os, pickle, time
from draw import *
import sim, search
NAME = {18: "c18_09", 14: "c14_09", 9: "c9_09", 20: "c20_09", 6: "c6_09", 78: "c78_09", 48: "c48_04", 39: "c39_09"}
COL = {18: (70, 192, 60), 9: (200, 22, 32), 20: (240, 112, 24), 6: (90, 60, 40), 78: (40, 40, 48), 48: (26, 70, 168), 39: (40, 40, 38), 14: (230, 230, 230)}
RATE, FPS = .70, 20; TONE = np.array([.74, .75, .80], np.float32)
class Wreck:
    def __init__(s, params, T=6.6):
        s.cars = search.make(params); s.out, s.ev, s.dents = sim.run(s.cars, T=T); s.nums = [r[0] for r in s.out[0]]; s.A = np.array([[r[1:8] for r in f] for f in s.out], float); s.loose = np.array([[r[8] for r in f] for f in s.out]); s.T = T; s.fx()
    def st(s, i, t):
        q = min(len(s.A)-1.001, max(0, t*60)); k = int(q); u = q-k; return s.A[k, i, :6]*(1-u)+s.A[k+1, i, :6]*u
    def fx(s):
        r = random.Random(5); s.puffs = []; s.sparks = []; s.bits = []; s.marks = []
        v = lambda i, k: (s.A[min(k+1, len(s.A)-1), i, :2]-s.A[max(0, k-1), i, :2])*30
        for i, num in enumerate(s.nums):
            prev = None
            for k in range(len(s.A)):
                S, N, z, a, ro, pi, sl = s.A[k, i]; vv = v(i, k); sp = np.hypot(*vv); f = np.array([math.cos(a), math.sin(a)]); l = np.array([-f[1], f[0]]); P = np.array([S, N]); wh = [P+f*q*sim.HX*.62+l*w*.80 for q, w in ((1, 1), (1, -1), (-1, 1), (-1, -1))]
                side = abs(vv@l); on = z < .06 and sp > 1.5 and (side > 2.6 or (sl > 2 and sp > 3))
                if on and prev: s.marks += [(k/60, p, q, min(1, .35+side/14)) for p, q in zip(prev, wh)]
                prev = wh if on else None
                if on and r.random() < min(.8, .10+side/20):
                    w = wh[r.choice((2, 3, 2, 3, 0, 1))]; s.puffs.append([k/60, *w, .15, *(vv*r.uniform(.16, .42)+np.array([r.gauss(0, .9), r.gauss(0, .7)])), r.uniform(.5, 1.3), r.uniform(.55, .85), r.uniform(1.6, 2.9), r.uniform(1.4, 3.0), r.uniform(.20, .42)*min(1, .45+side/12), r.randrange(32), 1.0])
        scr_ = 0
        for t, kind, q, J, vv, who in s.ev:
            if kind == "scrape":
                scr_ += J*.42
                while scr_ > 1: scr_ -= 1; s.sparks.append([t, q[0], .06, r.uniform(.15, .6), vv[0]*r.uniform(.05, .8), r.uniform(.2, 5), r.uniform(.3, 4.2), r.uniform(.12, .42)])
                continue
            for _ in range(int(min(46, J*J*.9))): s.sparks.append([t, q[0], max(.05, q[1]), r.uniform(.15, .7), vv[0]*r.uniform(.2, 1.05)+r.gauss(0, 6), vv[1]*.5+r.gauss(0, 4.6)+(2 if kind == "wall" else 0), abs(r.gauss(0, 4.4))+.5, r.uniform(.12, .55)])
            if J > 2.2:
                for _ in range(int(min(12, J*1.5))): c = COL[r.choice(who)] if r.random() < .55 else (18, 18, 20); s.bits.append([t, q[0], max(.1, q[1]), r.uniform(.2, .8), vv[0]*r.uniform(.45, 1.02)+r.gauss(0, 3), vv[1]*.4+r.gauss(0, 2.6)+(1.4 if kind == "wall" else 0), r.uniform(.5, 5.0), r.uniform(.07, .24), c, r.uniform(0, 3.1), r.uniform(-14, 14)])
                for _ in range(int(min(9, J))): s.puffs.append([t, q[0]+r.gauss(0, .5), max(.1, q[1]+r.gauss(0, .4)), .4, vv[0]*r.uniform(.2, .5)+r.gauss(0, 2), r.gauss(.5, 1.4), r.uniform(.6, 2), r.uniform(.5, .8), r.uniform(1.5, 2.3), r.uniform(.8, 1.5), r.uniform(.2, .36), r.randrange(32), .82])
        s.puffs.sort(key=lambda p: p[0]); s.paths = [s.fly(b) for b in s.bits]; s.marks.sort(key=lambda m: m[0]); s.ground = np.zeros((Y1-Y0, W), np.float32); s.mi = 0; s.gt = -1
    def fly(s, b):
        t0, S, N, h, vs, vn, vh = b[:7]; out = []; dt = 1/60; ang = b[9]; wa = b[10]
        for k in range(int((s.T+1-t0)*60)):
            out.append((S, N, h, ang)); vh -= 11*dt; S += vs*dt; N += vn*dt; h += vh*dt; ang += wa*dt
            if N < .05: N = .05; vn = abs(vn)*.4
            if h < .03: h = .03; vh = -vh*.32 if vh < -.8 else 0; vs *= .82 if vh else .955; vn *= .82 if vh else .955; wa *= .8
        return out
    def skid(s, t):
        """black lines go down as the tyres lay them"""
        if t < s.gt: s.ground[:] = 0; s.mi = 0
        s.gt = t; new = np.zeros_like(s.ground, np.uint8)
        while s.mi < len(s.marks) and s.marks[s.mi][0] <= t:
            _, p, q, k = s.marks[s.mi]; s.mi += 1; a, b = scr(*p), scr(*q); w = .15*ppm(*p); tmp = max(1, int(round(w)))
            cv2.line(new, (int(a[0]*16), int((a[1]-Y0)*16)), (int(b[0]*16), int((b[1]-Y0)*16)), int(118*k*min(1, w/tmp)), tmp, cv2.LINE_AA, 4)
        s.ground = np.maximum(s.ground, new.astype(np.float32)/255); return s.ground
    def overlay(s, t, fine=True):
        """everything on the track at sim time t: premultiplied rgba, 1x, rows 170..300"""
        F = np.zeros((Y1-Y0, W, 4), np.float32); F[..., 3] = s.skid(t)*1.0; F[..., :3] = F[..., 3:4]*.045; sh = RATE/FPS*.55; items = []
        for i, num in enumerate(s.nums):
            st = s.st(i, t); 
            if abs(st[0]) > 150: continue
            p0, p1 = s.st(i, t-sh), st; m = float(np.hypot(*(np.array(scr(p1[0], p1[1]))-np.array(scr(p0[0], p0[1]))))); n = int(min(6, max(1, math.ceil(m/2.6)))) if fine else 1
            dn = [(lx, lz, dep, nx, nz, k) for k, (td, (lx, lz), dep, (nx, nz)) in enumerate(s.dents[num]) if td <= t]; items.append((dist(st[0], st[1]), 0, (num, [s.st(i, t-sh*q/n) for q in range(n)], dn)))
        for p in s.puffs:
            if p[0] > t: break
            ag = t-p[0]; life = p[8]
            if ag > life: continue
            dr = (1-math.exp(-1.6*ag))/1.6; S = p[1]+p[4]*dr-.35*ag; N = max(.2, p[2]+p[5]*dr+.25*ag); h = p[3]+p[6]*(1-math.exp(-.9*ag))/.9; R = p[7]+(p[9]-p[7])*(1-math.exp(-2.0*ag)); u = ag/life; al = p[10]*min(1, ag/.10)*(1-u)**1.3; items.append((dist(S, N)-.8, 1, (S, N, h+R*.25, R, al, p[11], p[12])))
        for b, path in zip(s.bits, s.paths):
            if b[0] > t: continue
            q = path[min(len(path)-1, int((t-b[0])*60))]; items.append((dist(q[0], q[1]), 2, (q, b[7], b[8])))
        items.sort(key=lambda q: -q[0]); hl = np.zeros(((Y1-Y0)//2, W//2, 4), np.float32); dirty = False
        def flush():
            nonlocal hl, dirty
            if dirty: over(F, cv2.resize(hl, (W, Y1-Y0), interpolation=cv2.INTER_LINEAR)); hl = np.zeros_like(hl); dirty = False
        for d, kind, q in items:
            if kind == 1:
                S, N, h, R, al, k, tn = q; x, y = scr(S, N, h); puff(hl, x, y, R*ppm(S, N), al, TONE*tn, k); dirty = True
            elif kind == 0:
                flush(); l = car_layer(NAME[q[0]], q[1], q[2])
                if l is not None: over(F, l)
            else:
                flush(); (S, N, h, an), sz, c = q; x, y = scr(S, N, h); r = max(.9, sz*ppm(S, N)); pts = np.array([[x+math.cos(an+g)*r*m, y-Y0+math.sin(an+g)*r*m*.6] for g, m in ((0, 1), (1.7, .7), (3.1, .9), (4.6, .6))]); bx = np.zeros((Y1-Y0, W), np.uint8); cv2.fillPoly(bx, [(pts*16).astype(np.int32)], 255, cv2.LINE_AA, 4); a = bx.astype(np.float32)[..., None]/255; F *= 1-a; F += a*np.array([*(np.array(c)/255*.85), 1], np.float32)
        flush(); g = np.zeros((Y1-Y0, W), np.uint8); g2 = np.zeros_like(g)
        for t0, S, N, h, vs, vn, vh, life in s.sparks:
            ag = t-t0
            if not 0 <= ag < life: continue
            def at(q): z = h+vh*q-5.5*q*q; k = 1-.5*q; return scr(S+vs*q*k, max(.05, N+vn*q), max(.03, z))
            a, b = at(ag), at(max(0, ag-.022)); u = 1-ag/life; cv2.line(g, (int(a[0]*16), int((a[1]-Y0)*16)), (int(b[0]*16), int((b[1]-Y0)*16)), int(255*min(1, .35+u)), 2, cv2.LINE_AA, 4)
        if g.any(): a = g.astype(np.float32)[..., None]/255; gl = cv2.GaussianBlur(a, (0, 0), 5)[..., None]; F[..., :3] += gl*np.array([.55, .26, .06], np.float32)*1.1; F *= 1-a; F += a*np.array([1, .80, .42, 1], np.float32)
        F *= CLIP[..., None]; return cv2.resize(F, (W//2, (Y1-Y0)//2), interpolation=cv2.INTER_AREA)
