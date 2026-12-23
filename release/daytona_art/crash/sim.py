"""The 2009 finish as a small physics simulation. Track laid out straight: s = metres along (0 = the
start/finish line, + is the way they race), n = metres in from the outside wall."""
import math, random, numpy as np
L, WD = 5.2, 2.0; HX, HY = L/2, WD/2; IN = (L*L+WD*WD)/12; DT = 1/600; MU18 = 1.7; G = 11.0
class Car:
    def __init__(c, num, s, n, v, lane=None, brake=None, spin=None, mu=1.0):
        c.num, c.p, c.v, c.a, c.w = num, np.array([s, n], float), np.array([v, 0.0]), 0.0, 0.0; c.v0, c.lane, c.brake, c.spin = v, lane or (lambda t: n), brake, spin
        c.loose = False; c.z = c.vz = 0.0; c.roll = c.pitch = c.wr = c.wp = 0.0; c.dents = []; c.mu = mu; c.slip = 0.0; c.hist = []; c.t_loose = None; c.flew = False
    def ax(c): return np.array([math.cos(c.a), math.sin(c.a)]), np.array([-math.sin(c.a), math.cos(c.a)])
    def corners(c): f, l = c.ax(); return [c.p+f*HX*i+l*HY*j for i, j in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
    def vel(c, q): r = q-c.p; return c.v+c.w*np.array([-r[1], r[0]])
    def hit(c, q, J, t):
        r = q-c.p; c.v = c.v+J; c.w += (r[0]*J[1]-r[1]*J[0])/IN; m = np.linalg.norm(J)
        if m > 1.2:
            c.loose = True; c.t_loose = c.t_loose or t
            f, l = c.ax(); loc = np.array([r@f, r@l]); c.dents.append((t, loc, min(.55, .035*m), (J/m@f, J/m@l)))
    def step(c, t):
        f, l = c.ax()
        if c.spin and t >= c.spin[0] and not c.loose: c.loose = True; c.t_loose = t; c.w += c.spin[1]; c.v = c.v+l*c.spin[2]
        if c.z > 0 or c.vz > .1:
            c.vz -= G*DT; c.z += c.vz*DT; c.roll += c.wr*DT; c.pitch += c.wp*DT; c.wr -= c.roll*9*DT; c.wp -= c.pitch*9*DT
            if c.z <= 0: c.mu = 1.0 if c.num != 18 else MU18; c.z = 0; c.vz = -c.vz*.24 if c.vz < -1.2 else 0; c.wr *= -.3; c.wp *= -.3
        else: c.roll += c.wr*DT; c.pitch += c.wp*DT; c.wr += (-90*c.roll-11*c.wr)*DT; c.wp += (-90*c.pitch-11*c.wp)*DT
        c.slip = 0
        if not c.loose:
            tn = c.lane(t); want = max(-.12, min(.12, (tn-c.p[1])*.16)); c.a += (want-c.a)*3.2*DT; sp = np.linalg.norm(c.v)
            if c.brake and t > c.brake[0]: sp = max(c.brake[2] if len(c.brake) > 2 else 0, sp-c.brake[1]*DT); c.slip = 6 if sp > 3 else 0; c.wp += (-1.5)*DT
            c.v = np.array([math.cos(c.a), math.sin(c.a)])*sp; c.w = 0
        elif c.z <= .05:
            F = np.zeros(2); T = 0; kick = c.spin and t-c.t_loose < c.spin[3]; wreck = bool(c.dents)
            for i, j in ((.55, .8), (.55, -.8), (-.55, .8), (-.55, -.8)):
                r = f*HX*i+l*HY*j; u = c.v+c.w*np.array([-r[1], r[0]]); sp = np.linalg.norm(u); 
                if sp < .05: continue
                uf, ul = u@f, u@l; k = c.mu*17/4*min(1, sp/1.2)*(.15 if kick and i < 0 else 1); a = -k*(f*uf*(.9 if wreck else .5)+l*ul)/sp; F += a; T += r[0]*a[1]-r[1]*a[0]; c.slip += abs(ul)/4+.35*abs(uf)/4
            F[1] -= .0030*c.v[0]**2/(1+(c.p[0]/70)**2)**1.5; c.v = c.v+F*DT; c.w += T/IN*DT; c.wr += (F@l)*.10*DT*8
        c.p = c.p+c.v*DT; c.a += c.w*DT
def collide(a, b, t, ev):
    if 14 in (a.num, b.num): return                    # Stewart gets through clean
    if np.linalg.norm(a.p-b.p) > 5.7 or abs(a.z-b.z) > 1.1: return
    best = None
    for A, B in ((a, b), (b, a)):
        f, l = A.ax(); 
        for ax, h in ((f, HX), (l, HY)):
            d = [(q-A.p)@ax for q in B.corners()]; s = 1 if (B.p-A.p)@ax > 0 else -1; pen = h-min(s*x for x in d)
            if pen <= 0: return
            if best is None or pen < best[0]: qs = B.corners(); k = min(range(4), key=lambda i: s*d[i]); near = [qs[i] for i in range(4) if s*d[i] < s*d[k]+.35]; best = (pen, ax*s if A is a else -ax*s, np.mean(near, 0))
    pen, n, q = best; a.p = a.p-n*pen*.5; b.p = b.p+n*pen*.5; rv = b.vel(q)-a.vel(q); vn = rv@n
    if vn >= 0: return
    cr = lambda r, d: r[0]*d[1]-r[1]*d[0]; ra, rb = q-a.p, q-b.p; tg = np.array([-n[1], n[0]]); k = 2+cr(ra, n)**2/IN+cr(rb, n)**2/IN; J = -(1+.18)*vn/k; kt = 2+cr(ra, tg)**2/IN+cr(rb, tg)**2/IN; Jt = max(-.35*J, min(.35*J, -(rv@tg)/kt)); im = n*J+tg*Jt
    a.hit(q, -im, t); b.hit(q, im, t)
    if J > .5: ev.append((t, "car", q.copy(), J, (a.v+b.v)/2, (a.num, b.num)))
    if J > 4.4:                                      # a big one picks a car up
        for c, o, r in ((a, b, ra), (b, a, rb)):
            f, l = c.ax(); big = c.num == 18 and not c.flew; c.flew = c.flew or c.num == 18; lift = (.74 if big else .16)*J; c.vz += min(4.7, lift); c.wr += -.17*lift*np.sign((im if c is b else -im)@l+1e-6)*abs(n@l); c.wp += .09*lift*np.sign(r@f)*abs(n@f)
def wall(c, t, ev, end=False):
    qs = [q for q in c.corners() if q[1] < 0]
    if not qs or c.z > 1.6: return
    q = min(qs, key=lambda q: q[1]); c.p = c.p+np.array([0, -q[1]]); u = c.vel(q); r = q-c.p; n = np.array([0, 1.0]); tg = np.array([1.0, 0])
    if u[1] < 0:
        cr = lambda d: r[0]*d[1]-r[1]*d[0]; J = -(1+.30)*u[1]/(1+cr(n)**2/IN); Jt = max(-.55*J, min(.55*J, -u[0]/(1+cr(tg)**2/IN))); c.hit(q, n*J+tg*Jt, t)
        if J > .4: ev.append((t, "wall", q.copy(), J, c.v.copy(), (c.num,)))
        if J > 5: c.vz += .13*J; c.wp += -.10*J*np.sign(r@c.ax()[0]); c.wr += .05*J
    if abs(u[0]) > 3: ev.append((t, "scrape", q.copy(), abs(u[0])*DT*4, c.v.copy(), (c.num,)))
def run(cars, T=9.0, fps=20, sub=3):
    ev = []; out = []; n = int(T/DT); every = int(1/(fps*sub)/DT)
    for i in range(n):
        t = i*DT
        for c in cars: c.step(t)
        for _ in range(2):
            for i_, a in enumerate(cars):
                for b in cars[i_+1:]: collide(a, b, t, ev)
        for c in cars: wall(c, t, ev)
        if i % every == 0: out.append([(c.num, c.p[0], c.p[1], c.z, c.a, c.roll, c.pitch, c.slip, c.loose, tuple(c.v), len(c.dents)) for c in cars])
    return out, ev, {c.num: c.dents for c in cars}
SHIFT = 1.5; V = 37.0; T0 = 1.5                                    # T0: when Stewart catches Busch's right rear
def field():
    S = lambda s: s+SHIFT-V*T0; ln = lambda a, b, t0, d=.7: (lambda t: a+(b-a)*(lambda u: u*u*(3-2*u))(min(1, max(0, (t-t0)/d))))
    return [Car(18, S(-32), 3.6, V, lane=ln(4.3, 3.2, .75, .7), spin=(T0, -3.4, -1.2, .55)), Car(14, S(-37.7), 4.6, V+.3, lane=ln(4.7, 6.0, T0+.02, .5)),
        Car(9, S(-42.5), 2.1, V, lane=ln(2.1, 1.9, T0+.2), brake=(T0+.6, 8)), Car(20, S(-51.5), 3.4, V, lane=ln(3.4, 2.9, T0+.5, .6), brake=(T0+.65, 10)),
        Car(6, S(-70), 1.9, V, brake=(T0+.75, 13), spin=(T0+1.25, 2.6, 1.0, .4)), Car(78, S(-66), 5.0, V, brake=(T0+.7, 13), spin=(T0+1.15, -2.4, -.6, .4)), Car(48, S(-77), 6.4, V, lane=ln(6.0, 9.4, T0+.75, 1.3), brake=(T0+.7, 6, 27)),
        Car(39, S(-83), 3.6, V, brake=(T0+.85, 13), spin=(T0+1.6, 2.4, -.8, .4))]
def table(out, ev, step=15):
    print(*[(round(t, 2), k, "s%.0f n%.1f J%.1f" % (q[0], q[1], J), who) for t, k, q, J, v, who in ev if k != "scrape" and J > 1.5][:30], sep="\n")
    for i, r in enumerate(out[0]): print(r[0], " ".join("%.0f/%.1f%s/%.0f" % (f[i][1], f[i][2], "^%.1f" % f[i][3] if f[i][3] > .05 else "", math.degrees(f[i][4])) for f in out[int(T0*60)::step]))
if __name__ == "__main__": table(*run(field(), T=6.0)[:2])
