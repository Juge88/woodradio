"""Puts Dale's donuts into the radio's clip: python3 bake_dale.py <assets dir>"""
import sys, pickle
OUT_ = sys.argv[1]; sys.argv = ["bake.py", OUT_, "none"]; sys.path.insert(0, "/home/claude/live"); exec(open("/home/claude/live/bake.py").read().split('\nif __name__')[0])
sys.path.insert(0, "/home/claude/crash"); import dale as DA
ov = np.load("/home/claude/crash/ov_dale.npy").astype(np.float32); N, FPS = DA.N, DA.FPS; L = Look("day"); rest = L.rest
xs = np.interp(np.arange(N)/FPS, DA.TT, DA.scr(DA.M["S"], DA.M["N"])[0]); a0, a1 = DA.T1+.2, DA.T4+.9
def ex(t):
    """they rise as he rolls by, then the near side goes wild while he spins"""
    x_ = float(np.interp(t, np.arange(N)/FPS, xs))
    def f(x, lag):
        by = ss((90-abs(x-x_))/70)*ss((DA.T1-t)/.5)*.8 if (x*1.37) % 1 < .5 else 0; spin = ss((t-a0+lag*2)/.6)*ss((a1+1.2-t+lag)/.9)*(1 if x < 450 else 0)*(1 if ((x*7.3) % 1+t*.45) % 1 < .45 else 0); return max(by, spin)
    return f
slow = [L.people(i/FPS, ex(i/FPS)) for i in range(N)]; fr = []
for i in range(N):
    q = lag(slow, i, 10); o = ov[i]; f = L.idle.copy(); bare = L.bare[170:320].copy(); a_ = o[..., 3:4]; f[170:300] = f[170:300]*(1-a_)+o[..., :3]*255; bare[:130] = bare[:130]*(1-a_)+o[..., :3]*255
    mv = (np.abs(q-rest).max(-1) > .012); mv[:120] |= (a_[10:130, :, 0] > .02) & (np.maximum(q, rest)[:120, :, 3] > 0); mv = cv2.dilate(mv.astype(np.uint8), np.ones((3, 3)))[..., None]; f[180:320] = np.where(mv > 0, bare[10:]*(1-q[..., 3:4])+q[..., :3]*255, f[180:320])
    fr.append(f)
np.save("/home/claude/crash/frames_dale.npy", np.clip(np.stack(fr), 0, 255).astype(np.uint8)); bake("donuts", L, FPS, fr)
