"""Puts the simulated 2009 finish into the radio's crash clip: python3 bake_crash.py <assets dir>"""
import sys, pickle
OUT_ = sys.argv[1]; sys.argv = ["bake.py", OUT_, "none"]; sys.path.insert(0, "/home/claude/live"); exec(open("/home/claude/live/bake.py").read().split('\nif __name__')[0])
sys.path.insert(0, "/home/claude/crash"); from ov import clock, N, FPS; from draw import scr, track
ov = np.load("/home/claude/crash/ov.npy").astype(np.float32); R = pickle.load(open("/home/claude/crash/run.pkl", "rb")); A = R["A"]; nums = R["nums"]; L = Look("night"); i14, i18 = nums.index(14), nums.index(18)
xs = np.array([max(float(scr(A[k, i, 0], A[k, i, 1])[0]) for i in (i14, i18)) for k in range(len(A))]); xs = np.maximum.accumulate(xs); T_ = np.arange(len(A))/60; big = [e[0] for e in R["ev"] if set(e[5]) == {18, 9}][0]
sim_t = lambda t: clock(t*FPS); arr = lambda x: np.interp(x, xs, T_)
def ex(t):
    """on their feet as the leaders come by; the ones by the wreck stay up, arms out, until it stops"""
    u = sim_t(t)
    def f(x, lag):
        a = u-arr(x-40)+lag*.45; go = ss((a+.2)/.25)*ss((1.0-a)/.5); b = u-big-abs(x-470)/900+lag*.6; stay = ss(b/.3)*ss((3.3-b)/.7)*(.85 if 240 < x < 860 else 0)*(1 if (x*3.71) % 1 < .55 else 0); return max(go, stay)
    return f
def checker(t, amt):
    c = C(110, 100, 8, ox=425, oy=390); a_ = -.10+math.sin(t*9)*.60*amt; hx, hy = 486, 477; ln = 31*amt+4; tx, ty = hx+math.sin(a_)*ln, hy-math.cos(a_)*ln; ink = L.crowd.ink
    c.line([(484, 484), (hx, hy)], ink, 4.2, smooth=False); c.line([(484, 484), (hx, hy)], (190, 192, 196), 2.8, smooth=False); c.line([(hx, hy), (tx, ty)], ink, 1.6, smooth=False)
    dx, dy = math.sin(a_), -math.cos(a_); px, py = dy, -dx; dr = -1 if math.cos(t*9) > 0 else 1; Lg, wd = 34, 21
    P_ = lambda f, g: (lambda wv: (tx-px*dr*Lg*f-dx*wd*g+dx*wv, ty-py*dr*Lg*f-dy*wd*g+dy*wv+2.2*f))(3.2*f*math.sin(f*6-t*17)); e = [i/8 for i in range(9)]
    c.path([P_(f, 0) for f in e]+[P_(f, 1) for f in e[::-1]], True, False).fill((226, 226, 224), line=ink, lw=.9)
    for i in range(5):
        for j in range(3):
            if (i+j) % 2 == 0: c.path([P_(i/5, j/3), P_((i+1)/5, j/3), P_((i+1)/5, (j+1)/3), P_(i/5, (j+1)/3)], True, False).fill((22, 22, 26))
    return reduce(c.np(), 16)
t14 = float(np.interp(0, A[:, i14, 0], T_)); print("Stewart crosses at", round(t14, 2), "Kahne hits at", round(big, 2)); flag = lambda u: ss((u-t14+.75)/.4)*ss((t14+2.6-u)/.6)
slow = [L.people(i/FPS, ex(i/FPS)) for i in range(N)]; fr = []; rest = L.rest
for i in range(N):
    q = lag(slow, i, 9); o = ov[i]; f = L.idle.copy(); bare = L.bare[170:320].copy(); a_ = o[..., 3:4]; f[170:300] = f[170:300]*(1-a_)+o[..., :3]*255; bare[:130] = bare[:130]*(1-a_)+o[..., :3]*255
    mv = (np.abs(q-rest).max(-1) > .012); mv[:120] |= (a_[10:130, :, 0] > .02) & (np.maximum(q, rest)[:120, :, 3] > 0); mv = cv2.dilate(mv.astype(np.uint8), np.ones((3, 3)))[..., None]; f[180:320] = np.where(mv > 0, bare[10:]*(1-q[..., 3:4])+q[..., :3]*255, f[180:320])
    j = i-i % 2; k = flag(clock(j))
    if k > .05: g = checker(j/FPS, k); s_ = np.s_[195:195+g.shape[0], 212:212+g.shape[1]]; f[s_] = f[s_]*(1-g[..., 3:4])+g[..., :3]*255
    fr.append(f)
np.save("/home/claude/crash/frames.npy", np.clip(np.stack(fr), 0, 255).astype(np.uint8)); bake("crash", L, FPS, fr)
