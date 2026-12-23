import sys; from film import *
from multiprocessing import Pool
N, TS = 176, .52; SEED = 3440
def clock(i): return TS+i*RATE/FPS
_w = None
def go(rng):
    global _w; _w = _w or Wreck(dict(json.load(open("best_a.json")))[SEED], T=7.0); return [_w.overlay(clock(i)).astype(np.float16) for i in rng]
if __name__ == "__main__":
    w = Wreck(dict(json.load(open("best_a.json")))[SEED], T=7.0); sim.table(w.out, w.ev, 24); pickle.dump(dict(A=w.A, nums=w.nums, ev=[e for e in w.ev if e[1] != "scrape"]), open("run.pkl", "wb")); sel = [list(range(k, min(N, k+11))) for k in range(0, N, 11)]
    with Pool(2) as p: r = p.map(go, sel, 1)
    np.save("ov.npy", np.stack([f for q in r for f in q]))
