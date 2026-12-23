import random, numpy as np, math, json, sim
from multiprocessing import Pool
def make(p):
    c = sim.field(); by = {k.num: k for k in c}; T0, V = sim.T0, sim.V; S = lambda s: s+sim.SHIFT-V*T0; ln = lambda a, b, t0, d=.7: (lambda t: a+(b-a)*(lambda u: u*u*(3-2*u))(min(1, max(0, (t-t0)/d))))
    by[18].spin = (T0, p["w"], p["vl"], p["k"]); by[9].p[0] = S(p["g9"]); by[9].p[1] = p["n9"]; by[9].lane = ln(p["n9"], p["n9b"], T0+.15, .6); by[9].brake = (T0+p["b9"], 8)
    by[20].p[0] = S(p["g20"]); by[20].p[1] = p["n20"]; by[20].lane = ln(p["n20"], p["n20b"], T0+.4, .7); by[20].brake = (T0+p["b20"], 9); return c
def draw(r): return dict(w=r.uniform(-4.2, -1.8), vl=r.uniform(-4, -.5), k=r.uniform(.25, .6), g9=r.uniform(-46, -41.5), n9=r.uniform(1.3, 2.8), n9b=r.uniform(1.2, 3.4), b9=r.uniform(.5, .9), g20=r.uniform(-58, -50), n20=r.uniform(2.6, 4.4), n20b=r.uniform(1.8, 4.6), b20=r.uniform(.5, .95))
def one(seed):
    r = random.Random(seed); p = draw(r); c = [k for k in make(p) if k.num in (18, 14, 9, 20)]; out, ev, _ = sim.run(c, T=5.6); T0 = sim.T0
    w = [(e[0], e[3]) for e in ev if e[1] == "wall" and e[5] == (18,) and e[3] > 5]; h = [(e[0], e[3], e[2][0]) for e in ev if e[1] == "car" and set(e[5]) == {18, 9}]; l = [(e[0], e[3]) for e in ev if e[1] == "car" and 20 in e[5]]
    if not w or not h: return -99, seed, p, ""
    tw = w[0][0]; H = [x for x in h if x[0] > tw]; 
    if not H: return -98, seed, p, ""
    b = max(H, key=lambda x: x[1]); L = max([x for x in l if x[0] > b[0]] or [(9, 0)], key=lambda x: x[1]); A = np.array([[f[0][1], f[0][2], f[0][3], f[0][4]] for f in out]); rot = abs(A[-1, 3]-A[0, 3])*57.3; z = A[:, 2].max()
    B = np.array([[f[1][1], f[1][2]] for f in out]); d14 = np.hypot(A[:, 0]-B[:, 0], (A[:, 1]-B[:, 1])*1.8); clash = (d14[int(T0*60)+20:] < 4.6).sum()
    sc = min(w[0][1], 9)*.4+min(b[1], 14)*1.0-abs(b[0]-tw-.45)*9+min(L[1], 8)*.8-max(0, L[0]-b[0]-.8)*4+min(z, .9)*6-max(0, z-1.4)*6-max(0, rot-300)*.03-max(0, 150-rot)*.03-max(0, A[-1, 0]-20)*.5-max(0, 4-A[-1, 0])*.3-max(0, A[-1, 1]-4.5)*1.0-clash*.25
    return sc, seed, p, f"wall {tw:.2f} J{w[0][1]:.1f} | 9 hits {b[0]:.2f} J{b[1]:.1f} s{b[2]:.0f} | 20 {L[0]:.2f} J{L[1]:.1f} | z{z:.1f} rot{rot:.0f} clash{clash} rest {A[-1,0]:.0f}/{A[-1,1]:.1f}"
if __name__ == "__main__":
    with Pool(2) as P: R = sorted(P.imap_unordered(one, range(3000, 4300), 6), key=lambda r: -r[0])
    for r in R[:12]: print(round(r[0], 1), r[1], r[3])
    json.dump([r[1:3] for r in R[:12]], open("best.json", "w"))
