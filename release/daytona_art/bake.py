"""Bakes the Daytona art for the radio: the pictures, and clips stored as only the strips that change."""
import io, json, os, sys
ARGS = sys.argv[1:]
exec(open('/home/claude/live/live.py').read().split('\nif __name__')[0])
OUT = ARGS[0]; ONLY = ARGS[1:]; os.makedirs(OUT, exist_ok=True); BAND = 4
def scene_png(look):
    a = P.base(look).astype(np.float32)/255; al = a[..., 3:4]; pm = np.concatenate([a[..., :3]*al, al], -1); q = reduce(P.Crowd(look).layer(0), 2); pm[360:640] = pm[360:640]*(1-q[..., 3:4])+q
    if look == "day":
        c, l, st, _ = cv2.connectedComponentsWithStats((a[:300, :, 3] > .03).astype(np.uint8))
        for i in range(1, c):
            x, y, w, h, n = st[i]
            if 60 < w < 80 and h < 40 and 600 < x < 760:
                mk = l[y:y+h, x:x+w] == i; cut = pm[y:y+h, x:x+w]*mk[..., None]; pm[y:y+h, x:x+w][mk] = 0; cut = cut[:h//2*2, :w//2*2]; to_pil(reduce(cut.astype(np.float32), 2)).save(f"{OUT}/blimp.png")
    to_pil(pm).save(f"{OUT}/scene_{look}.png")
def plain(im, night):
    D._scene_cache.clear(); D._scene_cache[night] = im; F._theme_bg_cache.clear(); D._bg_cache.clear(); return D._plain_background(night).astype(np.float32)
class Look:
    def __init__(s, look):
        s.look, s.night = look, look == "night"; s.idle = plain(Image.open(f"{OUT}/scene_{look}.png").convert("RGBA"), s.night); s.bare = plain(Image.fromarray(P.base(look)), s.night)
        s.crowd = P.Crowd(look); s.rest = reduce(s.crowd.layer(0), 4); s.world = None
        r = s.bare[180:320]*(1-s.rest[..., 3:4])+s.rest[..., :3]*255; s.stand = r
    def people(s, t, ex): return reduce(s.crowd.layer(t, ex), 4)
    def compose(s, q=None, clip=None):
        f = s.idle.copy()
        if clip is not None:
            old = CLEAN[s.look]; d = np.abs(clip-old).max(-1); crowd = np.zeros((320, 480), bool); crowd[180:320] = s.rest[..., 3] > .15; thr = np.where(crowd, 95, 9); mk = np.clip(cv2.GaussianBlur((d > thr).astype(np.float32), (0, 0), .5)*1.6, 0, 1)[..., None]; mk[:178] = 0; f = f*(1-mk)+clip*mk
        if q is not None:
            mv = (np.abs(q-s.rest).max(-1) > .012).astype(np.uint8); mv = cv2.dilate(mv, np.ones((3, 3)))[..., None]; under = s.bare[180:320].copy()
            if clip is not None: under = under*(1-mk[180:320])+clip[180:320]*mk[180:320]
            f[180:320] = np.where(mv > 0, under*(1-q[..., 3:4])+q[..., :3]*255, f[180:320])
        return f
def bake(name, look, fps, frames, flat=True):
    """frames: list of 320x480x3 floats, each what the plain background looks like then"""
    if not name.startswith("idle"):                  # ease in from, and back out to, the quiet scene
        n_ = len(frames); frames = [look.idle+(f-look.idle)*min(1, (i+1)/6, (n_-1-i)/9) for i, f in enumerate(frames)]
    frames = [np.clip(f, 0, 255).astype(np.uint8) for f in frames]; pal = None
    if flat:                                         # one set of 256 colours for the clip: nothing to decompress on the radio
        smp = []; idl = np.clip(look.idle, 0, 255).astype(np.uint8)
        for f in frames[::3]: m = np.abs(f.astype(int)-idl).max(-1) > 9; smp.append(f[m])
        smp = np.concatenate(smp).astype(np.float32); cr = idl[180:320].reshape(-1, 3).astype(np.float32); rg = np.random.default_rng(1); smp = np.concatenate([smp[rg.choice(len(smp), min(len(smp), 60000), False)], cr[rg.choice(len(cr), 26000, False)]])
        _, _, pal = cv2.kmeans(smp, 256, None, (3, 14, .6), 1, cv2.KMEANS_PP_CENTERS); pal = np.clip(pal+.5, 0, 255).astype(np.uint8); g = np.stack(np.meshgrid(*[np.arange(64)]*3, indexing='ij'), -1).reshape(-1, 3).astype(np.float32)*4+2
        LUT = np.concatenate([np.argmin(((g[k:k+4096, None]-pal[None].astype(np.float32))**2*np.float32([.9, 1.4, .7])).sum(-1), 1) for k in range(0, len(g), 4096)]).astype(np.uint8)
    idle = np.clip(look.idle, 0, 255).astype(np.uint8); prev = idle.copy(); buf = b""; TH = 9 if flat else 3; tiles = []; born = []; live = {}; show = []
    for f in frames:
        n = 320//BAND; ch = [b for b in range(n) if np.abs(f[b*BAND:(b+1)*BAND].astype(int)-prev[b*BAND:(b+1)*BAND]).max() > TH]
        runs = []
        for b in ch:
            back = np.abs(f[b*BAND:(b+1)*BAND].astype(int)-idle[b*BAND:(b+1)*BAND]).max() <= TH
            if runs and runs[-1][1] == b and runs[-1][2] == back: runs[-1][1] = b+1
            else: runs.append([b, b+1, back])
        for a, b, back in runs:
            k = len(tiles)
            if back: tiles.append([a*BAND, b*BAND, -1, 0])
            elif flat: q_ = f[a*BAND:b*BAND].astype(int)//4; v = LUT[q_[..., 0]*4096+q_[..., 1]*64+q_[..., 2]].tobytes(); tiles.append([a*BAND, b*BAND, len(buf), len(v)]); buf += v
            else: o = io.BytesIO(); Image.fromarray(f[a*BAND:b*BAND]).save(o, "JPEG", quality=88, subsampling=0, optimize=True); v = o.getvalue(); tiles.append([a*BAND, b*BAND, len(buf), len(v)]); buf += v
            for q in range(a, b): live[q] = k; prev[q*BAND:(q+1)*BAND] = f[q*BAND:(q+1)*BAND]
        show.append(sorted({k for k in live.values() if tiles[k][2] >= 0} | {k for k in live.values() if tiles[k][2] < 0 and any(True for _ in [0]) and k >= len(tiles)-len(runs)-60}))
    ys = [t for t in tiles]; meta = dict(night=look.night, fps=fps, frames=len(frames), y0=min(t[0] for t in ys), y1=max(t[1] for t in ys), file=f"clip_{name}.bin", tiles=tiles, show=show, version=3, **({'palette': pal.reshape(-1).tolist()} if flat else {}))
    open(f"{OUT}/clip_{name}.bin", "wb").write(buf)
    J = json.load(open(f"{OUT}/clips.json")) if os.path.exists(f"{OUT}/clips.json") else {}; J[name] = meta; json.dump(J, open(f"{OUT}/clips.json", "w"), separators=(",", ":"))
    seen = -1; new = 0
    for sh in show: new += sum(tiles[k][1]-tiles[k][0] for k in sh if k > seen); seen = max(sh+[seen])
    print(f"{name:13s} {len(frames)} frames, {new/len(frames):5.1f} rows/frame = {new/len(frames)*min(20, fps):5.0f} rows/s, {len(buf)/1e6:.1f} MB", flush=True)
def lag(slow, i, n):
    """slow-moving layer, refreshed one strip in n per frame (nobody's more than a blink behind)"""
    out = slow[i].copy() if slow[i] is not None else None
    for b in range(out.shape[0]//BAND+1): k = i-((i+b//3) % n); out[b*BAND:(b+1)*BAND] = slow[max(0, k)][b*BAND:(b+1)*BAND]
    return out
def flag_patch(look, t, amt):
    c = C(100, 90, 8, ox=430, oy=400); sw = math.sin(t*7.5)*.62*amt; hx, hy = 486, 477; a_ = -.15+sw; tx, ty = hx+math.sin(a_)*(31*amt+4), hy-math.cos(a_)*(31*amt+4); ink = look.crowd.ink
    c.line([(484, 484), (hx, hy)], ink, 4.2, smooth=False); c.line([(484, 484), (hx, hy)], (244, 244, 240) if not look.night else (190, 192, 196), 2.8, smooth=False); c.line([(hx, hy), (tx, ty)], ink, 1.6, smooth=False)
    dx, dy = math.sin(a_), -math.cos(a_); px, py = dy, -dx; dr = -1 if math.cos(t*7.5) > 0 else 1; L, wd = 33, 19; top, bot = [], []
    for i in range(9): f = i/8; wv = 3.0*f*math.sin(f*6-t*17); ox, oy = -px*dr*L*f, -py*dr*L*f; top.append((tx+ox+dx*wv, ty+oy+dy*wv+2.2*f)); bot.append((tx-dx*wd+ox+dx*wv, ty-dy*wd+oy+dy*wv+2.2*f))
    c.path(top+bot[::-1], True, False).fill((34, 150, 66) if not look.night else (30, 132, 60), line=ink, lw=.9); return reduce(c.np(), 16)
def cars(name, look, src, ex, n=4, flag=None):
    L = look; N = O.J[src]["frames"]; fps = O.J[src]["fps"]; slow = [L.people(i/fps, ex(i/fps)) for i in range(N)]; fr = []
    for i in range(N):
        f = L.compose(lag(slow, i, n), O.frame(src, i)[0].astype(np.float32))
        if flag and flag((i-i%3)/fps) > .05: q = flag_patch(L, (i-i%3)/fps, flag((i-i%3)/fps)); f[200:200+q.shape[0], 215:215+q.shape[1]] = f[200:200+q.shape[0], 215:215+q.shape[1]]*(1-q[..., 3:4])+q[..., :3]*255
        fr.append(f)
    bake(name, L, fps, fr)
def wave(k, hold=1.0):
    """the cheer travels with the leaders: up as they arrive, back down about a second later"""
    n = O.J[k]["frames"]; ref = CLEAN["night" if O.J[k]["night"] else "day"]; hi = []
    for i in range(n): d = np.abs(O.frame(k, i)[0].astype(np.float32)-ref).max(-1)[186:290] > 26; xs = np.nonzero(d.sum(0) > 3)[0]; hi.append(xs.max()*2 if len(xs) else -1)
    X = np.arange(0, 961, 20); arr = [next((i for i in range(n) if hi[i] >= x-60), n)/25 for x in X]
    return lambda t: (lambda x, lag: (lambda u: ss((u+.25)/.3)*ss((hold-u)/.45))(t-np.interp(x, X, arr)+lag*.5))
def sky_over(look, draw):
    """run a sky effect against the real background and bring it down to screen size"""
    base = np.asarray(Image.fromarray(np.clip(look.idle, 0, 255).astype(np.uint8)).resize((960, 640), Image.BICUBIC)).astype(np.float32)/255; im = base.copy(); draw(im)
    return cv2.resize((im-base)[:352], (480, 176), interpolation=cv2.INTER_AREA)*255
def blend_sky(f, d): d = np.where(np.abs(d).max(-1, keepdims=True) > 2.5, d, 0); f[:176] = f[:176]+d; return f
SHOTS = [(.9, 190, 112, 100, 0, "peony"), (1.6, 770, 96, 98, 1, "crackle"), (2.5, 480, 112, 112, 2, "willow"), (3.6, 240, 92, 80, 5, "ring"), (4.0, 710, 120, 98, 4, "peony"), (5.2, 160, 120, 96, 3, "crackle"), (5.5, 830, 104, 96, 6, "peony"), (6.6, 350, 104, 112, 2, "willow"), (6.8, 640, 96, 112, 2, "willow"), (7.0, 490, 86, 104, 0, "peony")]
SHOTS_C = [(.7, 180, 96, 96, 0, "peony"), (1.5, 790, 104, 96, 3, "peony"), (2.4, 520, 92, 100, 1, "crackle"), (3.3, 230, 104, 104, 2, "willow"), (4.2, 740, 92, 96, 0, "peony"), (5.0, 420, 96, 92, 3, "crackle")]
def some(look, share, ex):
    """only a share of the fans join in, so fewer strips move"""
    keep = [p["arms"] for p in look.crowd.p]
    return ex
def want(k): return not ONLY or k in ONLY
wave1 = lambda a, b: (lambda t: ss((t-a)/.5)*ss((b-t)/.6))
CN = int(os.environ.get('CN', 8))
if __name__ == "__main__":
    if want("scenes"): scene_png("day"); scene_png("night")
    d, n = Look("day"), Look("night")
    if want("field"): cars("field", d, "field", wave("field"), n=CN, flag=wave1(1.0, 4.2))
    if want("nightfield04"): cars("nightfield04", n, "nightfield04", wave("nightfield04", .8), n=12, flag=wave1(1.0, 4.2))
    if want("nightfield"): cars("nightfield", n, "nightfield", wave("nightfield"), n=CN, flag=wave1(1.0, 4.2))

    if want("donuts"): cars("donuts", d, "donuts", lambda t: (lambda x, l: (1 if x < 420 else 0)*ss((t-3.0+l*2)/.5)*ss((9.0-t)/.7)*(1 if ((x*7.3) % 1+t*.5) % 1 < .45 else 0)), n=10)
    if want("crash"): cars("crash", n, "crash", wave("crash", .9), n=9)
    if want("celebrate"):
        fw = Fireworks(SHOTS_C); N, fps = 90, 15; fr = []; cheer = lambda t: (lambda x, l: .8*ss((t-.6+l*2)/.5)*ss((5.4-t)/.5)*(1 if 250 < x < 400 or 560 < x < 720 else 0)); slow = [n.people(i/fps, cheer(i/fps)) for i in range(N)]
        for i in range(N): old = O.frame("celebrate", min(119, round(i*20/15)))[0].astype(np.float32); old[:178] = CLEAN["night"][:178]; fr.append(blend_sky(n.compose(lag(slow, i, 8), old), sky_over(n, lambda im: fw.draw(im, i/fps))))
        bake("celebrate", n, fps, fr, flat=False)
    if want("fireworks"):
        fw = Fireworks(SHOTS); N, fps = 142, 15; bake("fireworks", n, fps, [blend_sky(n.compose(), sky_over(n, lambda im: fw.draw(im, i/fps))) for i in range(N)], flat=False)
    if want("flyover"):
        fps, N = 18, 160; look = d; J_ = Jets(); smoke = []; jets_ = []
        for i in range(N): t = i/fps; smoke.append(sky_over(d, lambda im: J_.smoke(im, t))); jets_.append(lambda im, t=t: J_.jets(im, t))
        fr = []
        for i in range(N):
            f = d.compose(); L_ = np.zeros((176, 480, 3), np.float32)
            for b in range(44): L_[b*4:b*4+4] = smoke[max(0, i-((i+b//2) % 6))][b*4:b*4+4]
            f = blend_sky(f, L_); im = np.asarray(Image.fromarray(np.clip(f, 0, 255).astype(np.uint8)).resize((960, 640), Image.BICUBIC)).astype(np.float32)/255; b0 = im.copy(); jets_[i](im); f = blend_sky(f, cv2.resize((im-b0)[:352], (480, 176), interpolation=cv2.INTER_AREA)*255); fr.append(f)
        bake("flyover", d, fps, fr, flat=False)
    for lk, nm in ((d, "idle_day"), (n, "idle_night")):          # between moments: one or two fans at a time stretch, stand, wave
        if want("idle"):
            r_ = random.Random(6); T_ = 48; acts = []; P_ = [p for p in lk.crowd.p if 375 < p["y"] < 600]
            for k in range(0, T_-6, 3): p = r_.choice(P_); acts += [(q, k+r_.choice((0, 1)), r_.choice((4, 5))) for q in P_ if abs(q["y"]-p["y"]) < 7 and r_.random() < .3][:4]
            fr = []
            for i in range(T_):
                for q in lk.crowd.p: q["act"] = 0
                for q, a, ln in acts:
                    if a < i < a+ln: q["act"] = max(q["act"], math.sin(math.pi*(i-a)/ln))
                fr.append(lk.compose(lk.people(i*.45, lambda x, l: 0)))
            for q in lk.crowd.p: q["act"] = 0
            bake(nm, lk, 2, fr)
