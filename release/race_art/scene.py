"""What the rest of the tracks are put together from (ovals.py, roads.py): the sky, the far country, whatever each place is known by, and the
order it's all painted in. Places are map feet (see engine.py); landmarks on the skyline are screen pixels, clear of the clock's numbers."""
from stands import *
PINE = ((44, 88, 62), (54, 102, 68), (66, 116, 74), (50, 94, 78))


LAID_OUT = {}                                                        # what's gone where at each track: worked out the first time it's drawn, and the same in every picture of it after that (full or empty, day or night), because the radio's told where some of it is
class Scene:
    """one picture of a place. Build it from the back: land() and what's far off, track(), what's inside it, then done()"""
    def __init__(s, t, g, night=False, fall=False, seed=1, top=SKYS[0], low=SKYS[1], cloud=187, down_to=None):
        """down_to: how far down the sky goes, where hills hide the real horizon"""
        s.t, s.g, s.night, s.fall, s.r, s.h, s.A, s.lit = t, g, night, fall, random.Random(seed), down_to or t.horizon, t.A, []; s.tall, s.tall_lit, s.solid_, s.grills, s.roads, s.glows = [], [], [], [], [], []; s.inside = False
        s.heaven = dark_sky(K(), s.h, random.Random(30+seed)) if night else None; k = K(); sky(k, top, low, s.h); s.pic = k.out(); s.pic.alpha_composite(clouds(round(cloud-s.h)))
        if night: s.pic = Image.new("RGBA", s.pic.size, (0, 0, 0, 0))
        s.k = K(); xy = np.array([t.view(*p) for p in t.pts]); s.W = float(np.ptp(xy[:, 0])); s.D = float(np.ptp(xy[:, 1])); s.m = max(.72, min(2.1, s.W/2600))

    turn_ = 0
    def once(s, work_out):
        """whatever was decided the first time this track got this far"""
        key = s.t.name, s.turn_; s.turn_ += 1
        if key not in LAID_OUT: LAID_OUT[key] = work_out(random.Random(f"{key}"))
        return LAID_OUT[key]

    # -- where things are ------------------------------------------------
    def v(s, a, b): return s.t.unview(a+s.t.mid[0], b+s.t.mid[1])                             # feet right and away from the middle of the place
    def box(s, x0, x1, y0, y1): return [s.v(x0, y0), s.v(x1, y0), s.v(x1, y1), s.v(x0, y1)]
    def px(s, *spots): return [s.A(*p) for p in spots]                                       # spots on the aerial photo
    def rect(s, x0, y0, x1, y1): return s.px((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    def P(s, a, b, h=0.): return s.t.P(*s.v(a, b), h)
    def spot(s, x, y):
        """the place on the ground at this point of the screen"""
        t = s.t; e = (t.cy-y)/t.F; b = e*t.R/(math.sin(t.phi)-e*math.cos(t.phi)); return s.v((x-t.cx)*(t.R+b*math.cos(t.phi))/t.F, b)
    def way(s, name, *spots):
        """where something moves along, for the radio (radio/passing.py)"""
        s.t.__dict__.setdefault("ways", {})[name] = list(spots)

    # -- the land --------------------------------------------------------
    def land(s, col): s.k.poly([(-2, s.h), (482, s.h), (482, 322), (-2, 322)], col)
    def strip(s, y0, y1, x0, x1, col): s.k.poly([s.t.V(x0, y0), s.t.V(x1, y0), s.t.V(x1, y1), s.t.V(x0, y1)], col)
    def fields(s, *rows): [s.strip(*q) for q in rows]
    def hills(s, *rows):
        """[(how tall, colour, seed, how rough)], the furthest first"""
        for i, (amp, col, seed, rough) in enumerate(rows): ridge(s.k, s.h+1+i, amp, col, seed, rough=rough)
    def crags(s, x0, x1, top, col, seed, foot=None, step=7, shade=.16):
        """bare rocky hills, with a lit side and a shaded side to every rise. top: how high (pixels) at each of a few places along"""
        r = random.Random(seed); foot = s.h+3 if foot is None else foot; xs = list(np.arange(x0, x1+step, step)); n = len(top)-1; at = lambda x: float(np.interp((x-x0)/(x1-x0)*n, range(n+1), top)); ys = [foot-max(0, at(x)*(1+r.uniform(-.16, .16))) for x in xs]
        s.k.poly([(xs[0], foot)]+list(zip(xs, ys))+[(xs[-1], foot)], col)
        for i in range(1, len(xs)-1):
            if ys[i] < ys[i-1] and ys[i] <= ys[i+1]+1.5: w = r.uniform(.8, 1.7)*step; s.k.poly([(xs[i], ys[i]), (xs[i+1], ys[i+1]), (xs[i]+w*1.5, foot), (xs[i]+w*.2, foot)], mix(col, (54, 44, 70), shade)); s.k.poly([(xs[i], ys[i]), (xs[i]+w*.2, foot), (xs[i]-w*.5, foot)], mix(col, (255, 238, 206), shade*.8))
        return lambda x: float(np.interp(x, xs, ys))
    def belt(s, y0, y1, gap, big=1.7, full=.8, x0=-16000, x1=16000, cols=GREEN, tall=(52, 84)): s.t.trees(s.k, s.box(x0, x1, y0, y1), s.r, gap=gap, cols=cols, tall=tall, big=big, full=full)
    def wood(s, q, gap=110, full=.9, big=1.4, cols=GREEN, tall=(52, 84)): s.t.trees(s.k, q, s.r, gap=gap, cols=cols, tall=tall, big=big, full=full)
    def pines(s, q, gap=110, full=.9, big=1.4, cols=PINE, tall=(64, 104)):
        """evergreens: pointed ones"""
        t, k, r = s.t, s.k, s.r; spots = t.scatter(q, gap, r, .62); base = mix(cols[0], (22, 40, 40), .45)
        for x, y in spots: z = t.scale(x, y); k.el(*t.P(x, y), max(gap*z*.60, 1.), max(1., tall[0]*z*big*.20), base)
        for x, y in spots:
            if r.random() > full: continue
            z = t.scale(x, y)*big; h = r.uniform(*tall)*z; px, py = t.P(x, y); w = h*r.uniform(.24, .32); c = r.choice(cols)
            if h < 4: k.poly([(px-w, py), (px, py-h), (px+w, py)], c); continue
            for j, (a, b, e) in enumerate(((0, .55, 1.), (.26, .78, .76), (.52, 1., .50))): k.poly([(px-w*e, py-h*a), (px, py-h*b), (px+w*e, py-h*a)], mix(c, (22, 44, 44), .34-.12*j)); k.poly([(px-w*e, py-h*a), (px, py-h*b), (px+w*e*.10, py-h*a)], mix(c, (255, 250, 214), .05*j))
    def water(s, q, col=(92, 150, 190), shore=(176, 170, 140), shine=(150, 196, 222), lines=7):
        t, k, r = s.t, s.k, s.r; s.solid_.append(list(q)); t.poly(k, q, shore, line=shore, w=1.4); t.poly(k, q, col); p = [t.P(*a) for a in t.fine(q)]; y0, y1, x0, x1 = min(a[1] for a in p), max(a[1] for a in p), min(a[0] for a in p), max(a[0] for a in p); c = k.c
        c.save(); c.move_to(*p[0]); [c.line_to(*a) for a in p[1:]]; c.close_path(); c.clip()
        for _ in range(lines): x, y, w = r.uniform(x0, x1), y0+(y1-y0)*r.random()**1.3, (x1-x0)*r.uniform(.05, .22); k.line([(x, y), (x+w, y)], shine, max(.5, min(1.3, (y1-y0)*.10)), .8)
        c.restore()
    def rows(s, q, gap, col, line, w=.5, a=.8, across=False):
        """a planted field: its rows run away from us (or across)"""
        t, k = s.t, s.k; t.poly(k, q, col); b = [t.view(*p) for p in q]; x0, x1, y0, y1 = min(p[0] for p in b), max(p[0] for p in b), min(p[1] for p in b), max(p[1] for p in b); c = k.c; p = [t.P(*a_) for a_ in t.fine(q)]; c.save(); c.move_to(*p[0]); [c.line_to(*a_) for a_ in p[1:]]; c.close_path(); c.clip()
        if across: [k.line([t.P(*t.unview(x0, y)), t.P(*t.unview(x1, y))], line, w, a) for y in np.arange(y0, y1, gap)]
        else: [k.line([t.P(*t.unview(x, y0)), t.P(*t.unview(x, y1))], line, w, a) for x in np.arange(x0, x1, gap)]
        c.restore()
    def haze(s, deep=30, much=.42, tone=(212, 228, 243)): s.night or haze(s.k, s.t, deep, much, tone)

    # -- what's inside ---------------------------------------------------
    def people(s, q, n, big=3.2, ok=None):
        """n of them on their feet, stood about in twos and threes and more, anywhere in this area there's nothing in the way (ok: and nothing else against it)"""
        t = s.t; q = list(q)
        def work_out(r):
            b = [t.view(*p) for p in q]; x0, x1, y0, y1 = min(p[0] for p in b), max(p[0] for p in b), min(p[1] for p in b), max(p[1] for p in b); out = []
            for _ in range(n*3):
                if len(out) >= n: break
                c = r.uniform(x0, x1), r.uniform(y0, y1); m = 1.9/t.scale(*t.unview(*c))
                for _ in range(r.choice((1, 2, 2, 3, 3, 4, 5, 7))):
                    p = t.unview(r.gauss(c[0], m), r.gauss(c[1], m*1.1))
                    if t.inside(*p, q) and not any(t.inside(*p, w) for w in s.solid_) and (ok is None or ok(p)): out.append(p)
            return out
        folk(s.k, t, s.once(work_out), random.Random(n), big*s.m)
    def off_limits(s, side=46.):
        """a test for where nobody'd stand with a race on: pit road, and the grass between it and the track"""
        t = s.t; e = t.lane()[::4] if len(t.m["pit"]) > 1 else None
        if e is None: return lambda p: True
        if not t.solid and not t.seat: return lambda p: np.hypot(*(e-np.array(p)).T).min() > side*1.3
        tan = np.gradient(e, axis=0); o = np.c_[-tan[:, 1], tan[:, 0]]; o /= np.hypot(*o.T)[:, None]; m = len(e)//2; o *= 1 if t.away(*e[m], o[m]) > 0 else -1; road = t.pts[::4]
        def ok(p):
            d = np.hypot(*(e-np.array(p)).T); i = int(np.argmin(d))
            if d[i] < side: return False
            return i in (0, len(e)-1) or float(np.dot(np.array(p)-e[i], o[i])) > 0 or np.hypot(*(road-np.array(p)).T).min() > 5*side
        return ok
    def corners(s, lots=True, tarmac=None, deep=.62):
        """round either end of the place: cars parked as far as the stands, souvenir trailers with a crowd at every one, and people walking in. deep: how far back the cars go (there may be woods)"""
        t, k, r = s.t, s.k, s.r; h, d = s.W/2+t.width/2, s.D
        for e in (-1, 1):
            x = lambda a: e*(h+a*s.W); q = [s.v(x(.10), -.62*d), s.v(x(.09), .06*d), s.v(x(.02), deep*.84*d), s.v(x(.52), deep*d), s.v(x(.62), -.62*d)]
            if tarmac: t.poly(k, q, tarmac)
            if lots: parked(k, t, q, r, gap=(38*s.m, 72*s.m), big=2.8*s.m)
            trailers(k, t, [s.v(x(-.035+.027*i), (.47-.135*i)*d) for i in range(5)], r, 3.*s.m); s.people([s.v(x(-.03), .52*d), s.v(x(.06), .52*d), s.v(x(.16), -.4*d), s.v(x(.04), -.4*d)], 40)
    def boards(s, f0=.30, f1=.70, wide=None, tall=None, out=16):
        """billboards all along behind the wall. (Nobody's in particular.)"""
        t, k, r = s.t, s.k, random.Random(s.r.randrange(9999)); wide = wide or s.W*.036; tall = tall or wide*.30; gap = wide*.16; n = int((f1-f0)*t.length/(wide+gap)); lit = []
        for i in range(n):
            a = f0+i*(wide+gap)/t.length; b = a+wide/t.length; lift = t.at(a, t.width/2)[2]+s.wall_h*.8; p = lambda u, v: t.P(*t.at(a+(b-a)*u, t.width/2+out)[:2], lift+tall*v); one = r.randrange(len(BOARDS)), r.randrange(6); board(k, p, *one); lit.append((p, one, a, b))
        if s.night: s.lit.append(lambda k: [board(k, (lambda u, v, a=a, b=b: t.P(*t.at(a+(b-a)*u, t.width/2+out)[:2], t.at(a, t.width/2)[2]+s.wall_h*.8+tall*v)), *one, dim=.62) for _, one, a, b in lit])
    def trucks_out(s, *spots):
        """the safety crews, waiting just off the track: (how far round the lap, what)"""
        t, k = s.t, s.k; m = s.m*1.5
        for f, what in sorted(spots, key=lambda q: -t.depth(*t.at(q[0], -t.width/2)[:2])):
            x, y, _, (tx, ty), _, (nx, ny) = t.at(f, -t.width/2-s.inner*.9-8*m); long, half, h, c, top = {"ambulance": (34, 8, 17, (250, 250, 250), (206, 34, 44)), "fire": (44, 9, 18, (206, 34, 44), (246, 246, 246)), "tow": (40, 8, 13, (250, 206, 40), (40, 42, 50)), "dryer": (52, 8, 13, (240, 124, 32), (246, 246, 246))}[what]; long, half, h = long*m, half*m, h*m
            q = [(x+tx*a+nx*b, y+ty*a+ny*b) for a, b in ((-long/2, -half), (long/2, -half), (long/2, half), (-long/2, half))]; t.block(k, q, h, c, mix(c, (30, 34, 50), .12), line=(70, 74, 88)); q2 = [(x+tx*a+nx*b, y+ty*a+ny*b) for a, b in ((long*.18, -half), (long*.30, -half), (long*.30, half), (long*.18, half))]; t.block(k, q2, h*1.22, top, top, h0=h); s.t.__dict__.setdefault("ways", {}).setdefault("beacons", []).append((*[round(v, 1) for v in t.P(x+tx*long*.24, y+ty*long*.24, h*1.3)], round(t.scale(x, y), 3), 0))
    def tv(s, q, n=5):
        """the television trucks, with their dishes up"""
        t, k = s.t, s.k; (x0, y0), (x1, y1) = [t.view(*p) for p in q]; m = s.W/2600
        for i in range(n):
            a, b = x0+(x1-x0)*i/max(1, n-1), y0+(y1-y0)*i/max(1, n-1); t.block(k, [t.unview(a+u*m, b+v*m) for u, v in ((-24, -8), (24, -8), (24, 8), (-24, 8))], 15*m, (244, 246, 249), (206, 212, 222), line=(120, 128, 144)); px, py = t.P(*t.unview(a, b), 26*m); z = t.scale(*t.unview(a, b))*m
            if i % 2 == 0: k.line([t.P(*t.unview(a, b), 15*m), (px, py)], (120, 128, 144), .6); k.el(px, py, max(1.1, 8*z), max(.9, 6*z), (250, 250, 252), (130, 138, 154), .35); k.line([(px, py), (px+max(.8, 5*z), py-max(.6, 3*z))], (130, 138, 154), .4)
    def life(s, n=90):
        """what fills the middle: people everywhere there'd be some, the crews behind the wall, and somewhere for the golf carts to go"""
        t, k, r = s.t, s.k, s.r; q = [tuple(t.pts[i]+t.out[i]*-(t.width/2+s.inner+16)) for i in range(0, N, 8)]; s.people(q, n, ok=s.off_limits())
    def fill(s, where=None, grass=None, full=.88, mix_=(.60, .28, .12), big=2.6, gap=1.16, keep=(), rows=31., bare=True, tall=6., kinds=("camp", "party", "lawn")):
        """whatever grass there still is, inside the track (or `where`): filled up with campers, old buses, tents, tables and tailgates, some places one thing and some another. grass: the colours that count as bare ground (bare=False: anywhere in `where`, whatever's there). keep: areas to leave alone"""
        t, k, m = s.t, s.k, s.m*big; q = where or [tuple(t.pts[i]+t.out[i]*-(t.width/2+s.inner+20)) for i in range(0, N, 6)]
        def work_out(r):
            a = np.asarray(k.out().convert("RGB")).astype(int); cols = [np.array(c) for c in (grass or (s.g["infield"],))]; free = np.min([np.abs(a-c).max(-1) for c in cols], 0) < 12 if bare else np.ones(a.shape[:2], bool); ok = s.off_limits(52.) if where is None else (lambda p: True); out = []
            b = [t.view(*p) for p in q]; x0, x1, y0, y1 = min(p[0] for p in b), max(p[0] for p in b), min(p[1] for p in b), max(p[1] for p in b); w1, w2, w3 = [r.uniform(0, 6.3) for _ in range(3)]; y = y1; edge = np.cumsum(mix_)/sum(mix_)
            while y > y0:
                x = x0+r.uniform(0, 20)*m
                while x < x1:
                    f = .5+.24*(math.sin(x/(330*s.m)+w1)+math.sin(y/(210*s.m)+w2)+.7*math.sin((x-y)/(420*s.m)+w3)); kind = kinds[int(np.searchsorted(edge, max(0., min(.999, f))))]; make, _, wide = r.choices(KINDS[kind], [e[1] for e in KINDS[kind]])[0]; w = wide*m; p = t.unview(x+w/2, y+r.uniform(-3, 3)*m); x += w*gap*(1 if kind != "lawn" else 1.7)
                    if r.random() > full or not t.inside(*p, q) or any(t.inside(*p, z_) for z_ in keep) or any(t.inside(*p, z_) for z_ in s.solid_) or not ok(p): continue
                    px, py = t.P(*p); z = t.scale(*p)*m; i0, i1, j0, j1 = int((py-tall*z)*2), int((py+1.5*z)*2)+1, int((px-wide*.5*z)*2), int((px+wide*.5*z)*2)+1
                    if i0 < 0 or j0 < 0 or i1 > 640 or j1 > 960 or free[i0:i1, j0:j1].mean() < .86: continue
                    out.append((make, r.randrange(10**6), px, py, z, p, r.random() < .5))
                y -= rows*m*r.uniform(.94, 1.08)
            return out
        for make, seed, px, py, z, p, lamp in s.once(work_out):
            make(k, random.Random(seed), px, py, z); make is smoker and s.grills.append(p)
            if s.night and lamp: s.glows.append((px, py-6*z, z))
    def banks(s, *spots, grass=None, big=2.4, full=.9, tall=17., rows=15., **kw):
        """people on blankets on the grass, wherever there's any in these places"""
        for q in spots: s.fill(q, grass=grass, big=big, full=full, tall=tall, rows=rows, kinds=("bank",)*3, gap=1.05, **kw)
    def carts(s):
        """the roads that golf carts can be seen going along: [[(x, y, how big, whether it's in sight there)]]. (Whether it is, off the finished picture: if there's anything but road there, it's behind something)"""
        s.t.__dict__.setdefault("ways", {})["carts"] = s.once(lambda r: s.in_sight())
    def in_sight(s):
        t = s.t; a = np.asarray(s.pic.convert("RGB")).astype(int); out = []; cols = [np.array(c) for _, _, c in s.roads]
        for spots, wide, col in s.roads:
            d = [0]+list(np.cumsum([math.dist(p, q) for p, q in zip(spots, spots[1:])])); m = max(8, min(90, int(d[-1]*t.scale(*spots[len(spots)//2])/1.6))); q = [(float(np.interp(e, d, [p[0] for p in spots])), float(np.interp(e, d, [p[1] for p in spots]))) for e in np.linspace(0, d[-1], m)]; way = []
            for p in q: x, y = t.P(*p); i, j = int(round(y*2)), int(round(x*2)); way.append((round(x, 1), round(y, 1), round(t.scale(*p), 3), int(0 <= i < 640 and 0 <= j < 960 and any(np.abs(a[i, j]-c).max() < 9 for c in cols))))
            if sum(e[3] for e in way) >= 8 and max(math.dist(way[0][:2], e[:2]) for e in way) > 26: out.append(way)
        out.sort(key=lambda w: -sum(e[3] for e in w)); return out[:4]
    screened = True                                                 # whether there's to be a big screen in the middle (if there's room)
    def room_for_a_screen(s, w=21, h=12, up=5):
        """the best piece of open ground in the middle for one, off to a side"""
        spot = s.once(lambda r: s.where_for_a_screen(w, h, up))
        if spot: x, y = spot; s.fan_screen(x, y, w, h, up); s.solid_.append([s.spot(x+a_, y+b_) for a_, b_ in ((-w*.7, 3), (w*.7, 3), (w*.7, -9), (-w*.7, -9))])
    def where_for_a_screen(s, w, h, up):
        a = np.asarray(s.k.out().convert("RGB")).astype(int); cols = [np.array(c) for c in ((s.stuffed or {}).get("grass") or (s.g["infield"],))]; free = (np.min([np.abs(a-c).max(-1) for c in cols], 0) < 12).astype(float); ok = s.off_limits(52.); best = None; edge = [tuple(s.t.pts[i]-s.t.out[i]*(s.t.width/2+s.inner+4)) for i in range(0, N, 6)]; within = lambda x, y: s.t.inside(*s.spot(x, y), edge)
        for y in range(204, 236, 3):
            for x in range(92, 392, 6):
                if 196 < x < 284 or not ok(s.spot(x, y)) or not all(within(x+e*(w/2+2), y+q) for e in (-1, 1) for q in (1, -up-h-2)): continue
                v = free[(y-7)*2:(y+2)*2, (x-w//2-1)*2:(x+w//2+1)*2].mean(); back = a[(y-up-h-2)*2:(y-up)*2, (x-w//2)*2:(x+w//2)*2].mean(); v -= abs(y-216)*.004
                if v > .72 and (best is None or v > best[0]): best = v, x, y
        return best and best[1:]
    def ferris(s, x, foot, r_=15):
        """where the big wheel goes (the radio turns it): only its legs are here"""
        k = s.k; [k.line([(x+d*r_*.55, foot), (x, foot-r_-2)], (120, 128, 146), 1.) for d in (-1, 1)]; s.t.__dict__.setdefault("ways", {})["ferris"] = [(round(x, 1), round(foot-r_-2., 1), r_)]
    stuffed = dict()                                                # how the bare grass is filled (see fill); None leaves it alone
    def track(s, inner=26., wall_h=22., corners=True, boards=(.30, .70), **kw):
        """the track, and from here on everything's inside it"""
        s.wall_h = wall_h; corners and s.corners(**kw); boards and s.boards(*boards)
        s.inner = inner; s.t.surface(s.k, s.g, inner=inner, wall_h=wall_h); e = s.t.flat(-s.t.width/2-inner); c = s.k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip(); s.inside = True
    def pave(s, q, col=(170, 171, 173), cars=None):
        """tarmac, or anything else painted on the ground. Inside the track, tarmac has cars left all over it (cars: how much of it, if not the usual)"""
        t, r = s.t, s.r; t.poly(s.k, q, col); cars = (.46 if s.inside and max(col)-min(col) < 46 else 0.) if cars is None else cars
        if cars:
            a, b, c = [r.uniform(0, 6.3) for _ in range(3)]; m = s.m; ok = lambda p: math.sin(p[0]/(90*m)+a)+math.sin(p[1]/(74*m)+b)+.6*math.sin((p[0]+p[1])/(140*m)+c) > .1; spots = [p for p in t.scatter(q, (34*m, 66*m), r, .06) if ok(t.view(*p)) and r.random() < cars*1.7]; parked(s.k, t, spots, r, None, big=2.7*m); folk(s.k, t, [p for p in t.scatter(q, (100*m, 120*m), r, .5) if r.random() < .5], r, 3.2*m)
    def ring(s, spots, wide, col): s.t.path(s.k, list(spots)+[spots[0]], col, wide)
    def road(s, spots, wide, col=(150, 153, 159)): s.t.path(s.k, spots, col, wide); s.inside and s.roads.append((list(spots), wide, col))
    def camp(s, *lots, gap=None, big=2.6, full=.94, mix_=(1., 0., 0.), **_):
        """campers, old school buses, and everything that goes on round them"""
        for q in sorted(lots, key=lambda l: -s.t.depth(*l[0])): s.fill(q, big=big, full=full, mix_=mix_, bare=False)
    def trucks(s, p, q, n, long=78, big=1., gap=1.2): haulers(s.k, s.t, (p, q), s.r, n, long=long, big=big, gap=gap)
    def garage(s, q, h=26, roof=(240, 242, 246), wall=(206, 210, 218)): s.solid_.append(list(q)); garage(s.t, s.k, q, h, s.r, roof=roof, wall=wall)
    def pit(s, *spots):
        """pit road, if the map hasn't got (all of) it: before track()"""
        s.t.m = dict(s.t.m, pit=[tuple(p) for p in spots]); s.t.__dict__.pop("_lane", None)
    def trim_pit(s, f0, f1):
        """some of the maps run pit road half way round the inside: only from here to here round the lap"""
        t = s.t; q = [tuple(p) for p in t.m["pit"]]; d = [0]+list(np.cumsum([math.dist(a, b) for a, b in zip(q, q[1:])])); q = [(float(np.interp(e, d, [p[0] for p in q])), float(np.interp(e, d, [p[1] for p in q]))) for e in np.linspace(0, d[-1], 240)]
        f = [int(np.argmin(np.hypot(*(t.pts-np.array(p)).T)))/N for p in q]; s.pit(*[p for p, a in zip(q, f) if (a-f0) % 1 <= (f1-f0) % 1])
    def stripes(s, a, b, wide=34., reach=46, side=22., most=None):
        """the grass between the front straight and pit road, mown in stripes"""
        t = s.t
        for i in range(-reach, reach):
            u0 = i*wide; v = [min(most or 9e9, t.deep(u0+d, side, s.inner)) for d in (0, wide/2, wide)]; k0 = [(0, v[0]), (wide/2, v[1]), (wide, v[2])]
            if max(v) > 7: s.k.poly([t.P(*ground(t, u0+d, 0, s.inner)) for d, _ in k0]+[t.P(*ground(t, u0+d, q, s.inner)) for d, q in k0[::-1]], a if i % 2 else b)
    def name(s, text, wide, v0=None, v1=None, col=(250, 250, 248), u=0., a=1., glow=None):
        """the place's name painted on the ground, in the radio's letters: v0 and v1, feet in from the apron"""
        d = s.t.deep(u, 22., s.inner); v0, v1 = d*.16 if v0 is None else v0, d*.86 if v1 is None else v1; s.t.words(s.k, text, u, v0, v1, wide, col, RACE, s.inner, a)
        if s.night: s.lit.append(lambda k: s.t.words(k, text, u, v0, v1, wide, glow or mix(col, (40, 44, 70), .10), RACE, s.inner, a))
    def inhabit(s, n=90):
        """everybody and everything that's come for the race, on whatever's left of the ground in the middle; and where the smoke comes from"""
        s.screened and s.room_for_a_screen(); s.stuffed is not None and s.fill(**s.stuffed); s.life(n); r, t = random.Random(3), s.t; g = list(s.grills); r.shuffle(g); got = []
        for p in g:
            x, y = t.P(*p)
            if y > 178 and len(got) < 8 and all(abs(x-q[0]) > 24 for q in got): got.append((round(x, 1), round(y, 1), round(t.scale(*p)*s.m, 3), round(r.uniform(0, 6), 1)))
        t.__dict__.setdefault("ways", {})["grills"] = got
    def close(s, wall=dict(), poles=(), out=60., tall=90., lamp=.45):
        """back outside: the lines, the wall and the light poles"""
        s.t.solid and s.trucks_out((.205, "ambulance"), (.225, "tow"), (.775, "fire"), (.795, "dryer"), (.50, "tow")); s.inhabit()
        s.k.c.restore(); s.t.lines(s.k, s.g, inner=s.inner); s.t.wall(s.k, s.g, False, **wall); s.poles, s.pole_at = poles, (out, tall)
        for f in poles: pole(s.k, s.t, *s.t.at(f, s.t.width/2+out)[:2], tall, w=lamp)

    # -- landmarks (screen pixels, on the skyline) -------------------------
    def city(s, spec, base=None, col=(150, 172, 200), seed=5, lights=.42, vary=.10):
        """a skyline a long way off: [(left, wide, tall, what kind)]"""
        k, r = s.k, random.Random(seed); base = s.h+1.5 if base is None else base
        for x, w, h, kind in spec:
            c = mix(col, (255, 255, 255) if r.random() < .5 else (96, 120, 156), r.uniform(0, vary)*2); y = base-h; dk = mix(c, (70, 92, 130), .22)
            if kind == "tower": k.poly([(x+w*.42, base), (x+w*.46, y+h*.22), (x+w*.54, y+h*.22), (x+w*.58, base)], c); k.poly([(x+w*.22, y+h*.18), (x+w*.78, y+h*.18), (x+w*.64, y+h*.30), (x+w*.36, y+h*.30)], c); k.rr(x+w*.18, y+h*.13, w*.64, h*.06, .4, dk); k.line([(x+w*.5, y+h*.14), (x+w*.5, y)], c, .8)
            elif kind == "wheel": q = h/2; k.el(x+q, base-q, q-.6, None, None, c, 1.1); [k.line([(x+q, base-q), (x+q+(q-1)*math.cos(a), base-q+(q-1)*math.sin(a))], c, .3) for a in np.arange(0, 6.28, .52)]; k.poly([(x+q-q*.5, base), (x+q, base-q), (x+q+q*.5, base)], None, c, .8)
            elif kind == "ball": k.el(x+w/2, base-w*.46, w/2, None, c)
            elif kind == "pyramid": k.poly([(x, base), (x+w/2, y), (x+w, base)], mix(c, (60, 70, 96), .45)); k.poly([(x+w/2, y), (x+w, base), (x+w*.62, base)], mix(c, (60, 70, 96), .25))
            elif kind == "arch": q = [(x+w/2+w/2*u, base-h*(1-(math.cosh(2.6*u)-1)/(math.cosh(2.6)-1))) for u in np.linspace(-1, 1, 41)]; k.line(q, (112, 126, 150), 2.7); k.line(q, (222, 230, 242), 1.5)
            elif kind == "dome": k.rr(x, base-h*.5, w, h*.5+1, .3, c); k.el(x+w/2, base-h*.5, w*.34, h*.36, c); k.line([(x+w/2, base-h*.8), (x+w/2, y)], c, .7)
            elif kind == "step": [k.rr(x+w*a, base-h*b, w*(1-2*a), h*b+1, .2, c) for a, b in ((0, .56), (.16, .80), (.30, .94))]; k.line([(x+w/2, y+h*.08), (x+w/2, y-h*.10)], c, .7)
            else:
                k.rr(x, y, w, h+1, .3, c); k.rr(x+w*.62, y, w*.38, h+1, .3, dk)
                if kind == "spire": k.line([(x+w/2, y), (x+w/2, y-h*.22)], c, .8)
                if kind == "horns": k.poly([(x, y+.5), (x+w*.04, y-h*.12), (x+w*.30, y+.5)], c); k.poly([(x+w*.70, y+.5), (x+w*.96, y-h*.12), (x+w, y+.5)], dk); [k.line([(x+w*e, y-h*.10), (x+w*e, y-h*.30)], c, .7) for e in (.05, .95)]
                if kind == "twin": [k.line([(x+w*e, y), (x+w*e, y-h*.24)], c, .8) for e in (.28, .72)]
                if kind == "point": k.poly([(x, y+.4), (x+w/2, y-w*.7), (x+w, y+.4)], c)
            if kind in ("box", "spire", "horns", "twin", "point", "step"):
                a, b = np.meshgrid(np.arange(x+1.1, x+w-.6, 1.7), np.arange(y+(h*.46 if kind == "step" else 1.6), base-.8, 2.3)); spots = [(p, q) for p, q in zip(a.ravel(), b.ravel())]
                if s.night: on = [(p, q, r.choice(((255, 224, 160), (255, 236, 196), (214, 228, 255)))) for p, q in spots if r.random() < lights]; s.lit.append(lambda k, on=on: [k.rr(p, q, .75, .95, .1, c_, a=.92) for p, q, c_ in on])
                else: [k.rr(p, q, .7, .9, .1, mix(c, (74, 98, 138), .34)) for p, q in spots if r.random() < .8]
    def windows(s, q, h, floors, cols, glass=(120, 146, 178), h0=0., on=.55, size=(.62, .52)):
        """rows of windows on whichever sides of a building face us"""
        t, k, r = s.t, s.k, s.r; n = len(q); c = (sum(p[0] for p in q)/n, sum(p[1] for p in q)/n); lit = []
        for i in range(n):
            a, b = q[i], q[(i+1) % n]; m = ((a[0]+b[0])/2, (a[1]+b[1])/2)
            if t.away(*m, (m[0]-c[0], m[1]-c[1])) >= 0: continue
            f = lambda u, z: t.P(a[0]+(b[0]-a[0])*u, a[1]+(b[1]-a[1])*u, h0+(h-h0)*z); wide = math.dist(a, b); cn = max(1, round(cols*wide/max(math.dist(q[j], q[(j+1) % n]) for j in range(n))))
            for j in range(floors):
                for e in range(cn): p = [f((e+.5+d*size[0]/2)/cn, (j+.5+g_*size[1]/2)/floors) for d, g_ in ((-1, -1), (1, -1), (1, 1), (-1, 1))]; k.poly(p, glass); r.random() < on and lit.append(p)
        if s.night: s.lit.append(lambda k, lit=lit: [k.poly(p, (255, 226, 164), a=.9) for p in lit])
    def screen(s, spot, wide, tall, up, paint, frame=(44, 48, 60), glow=(150, 190, 255)):
        """one of those giant screens, square to us. paint(k, x, y, w, h) puts the picture on it"""
        t = s.t; a, b = t.view(*spot); f = lambda u, z: t.P(*t.unview(a+u, b), z); x0, y0 = f(-wide/2, up+tall); x1, y1 = f(wide/2, up); [s.k.line([f(u, 0), f(u, up)], frame, 1.5) for u in (-wide*.36, -wide*.12, wide*.12, wide*.36)]; s.k.rr(x0-1.4, y0-1.4, x1-x0+2.8, y1-y0+2.8, .6, frame); paint(s.k, x0, y0, x1-x0, y1-y0)
        if s.night: s.lit.append(lambda k: (k.glow((x0+x1)/2, (y0+y1)/2, (x1-x0)*.95, glow, .40, ry=(y1-y0)*1.5), k.rr(x0-1.4, y0-1.4, x1-x0+2.8, y1-y0+2.8, .6, (16, 18, 26)), paint(k, x0, y0, x1-x0, y1-y0)))
        return x0, y0, x1-x0, y1-y0
    def fan_screen(s, x, foot, w=20, h=12, up=5, col=(58, 64, 78)):
        """a big screen on legs, square to us (screen pixels): the radio puts whoever's leading on it"""
        k = s.k; x0, y0 = round(x-w/2), round(foot-up-h); [k.line([(x+d*w*.32, foot), (x+d*w*.32, foot-up)], col, 1.2) for d in (-1, 1)]; k.rr(x0-1.2, y0-1.2, w+2.4, h+2.4, .6, (24, 26, 34), col, .4); k.rr(x0, y0, w, h, .1, (34, 66, 150)); s.t.__dict__.setdefault("ways", {}).setdefault("screens", []).append((x0, y0, w, h, 0))
        if s.night: s.lit.append(lambda k: (k.glow(x, y0+h/2, w*.95, (150, 190, 255), .34, ry=h*1.3), k.rr(x0-1.2, y0-1.2, w+2.4, h+2.4, .6, (12, 14, 20)), k.rr(x0, y0, w, h, .1, (34, 66, 150))))
    def pole_flag(s, x, foot, tall, kind, w=15.):
        """a big flag on its pole"""
        k = s.k; top = foot-tall; h = w*.62; k.line([(x, foot), (x, top-1)], (206, 210, 218), 1.); k.el(x, top-1.4, .9, None, (240, 206, 90)); wave = lambda u, v: (x+u*w, top+v*h+math.sin(u*5.2+.6)*h*.10); q = lambda u0, u1, v0, v1, c: k.poly([wave(u0+(u1-u0)*i/8, v0) for i in range(9)]+[wave(u1-(u1-u0)*i/8, v1) for i in range(9)], c)
        star = lambda u, v, r_, c: k.poly([(wave(u, v)[0]+r_*(1 if i % 2 == 0 else .42)*math.sin(i*math.pi/5), wave(u, v)[1]-r_*(1 if i % 2 == 0 else .42)*math.cos(i*math.pi/5)) for i in range(10)], c)
        if kind == "us": [q(0, 1, i/7, (i+1)/7, (200, 34, 46) if i % 2 == 0 else (246, 246, 246)) for i in range(7)]; q(0, .42, 0, .56, (36, 56, 124)); [k.el(*wave(.05+.08*i, .08+.13*j), .42, None, (250, 250, 250)) for i in range(5) for j in range(4)]
        if kind == "tx": q(0, .34, 0, 1, (22, 50, 122)); q(.34, 1, 0, .5, (248, 248, 248)); q(.34, 1, .5, 1, (196, 28, 42)); star(.17, .5, w*.125, (250, 250, 250))
        if kind == "az": [k.poly([wave(.5, .5), wave(*(lambda a: (.5+.62*math.cos(a), .5+.95*math.sin(a)))(math.pi+i*math.pi/13)), wave(*(lambda a: (.5+.62*math.cos(a), .5+.95*math.sin(a)))(math.pi+(i+1)*math.pi/13))], (190, 32, 44) if i % 2 == 0 else (250, 208, 54)) for i in range(13)]; q(0, 1, .5, 1, (20, 44, 110)); star(.5, .5, w*.17, (196, 112, 56))
        if kind == "chi": q(0, 1, 0, 1, (248, 248, 248)); q(0, 1, .16, .33, (120, 192, 232)); q(0, 1, .67, .84, (120, 192, 232)); [star(.2+.2*i, .5, w*.085, (214, 30, 46)) for i in range(4)]
        if kind == "ca": q(0, 1, 0, 1, (248, 246, 238)); q(0, 1, .84, 1, (196, 32, 44)); star(.14, .22, w*.09, (196, 32, 44)); k.el(*wave(.52, .52), w*.19, w*.09, (120, 78, 50)); k.el(*wave(.72, .46), w*.075, w*.065, (120, 78, 50))
        if kind == "sc": q(0, 1, 0, 1, (24, 50, 104)); a, b = wave(.5, .5); palm(k, a, b+h*.34, h*.66, (248, 248, 248), (248, 248, 248)); k.el(*wave(.18, .22), w*.07, None, (248, 248, 248)); k.el(*wave(.215, .18), w*.06, None, (24, 50, 104))
        if s.night: s.lit.append(lambda k: k.glow(x+w*.5, top+h*.5, w*.9, (255, 244, 216), .22))

    # -- the last of it --------------------------------------------------
    def lamps(s, k):
        """the lights left on at the campers"""
        for x, y, z in s.glows: k.glow(x, y, max(3., 13*z), (255, 190, 104), .50, ry=max(2., 8*z)); k.el(x, y, max(.4, 1.1*z), None, (255, 232, 180))
    def done(s, infield=.70, near=.44, far=.25, wall=dict(), front=None, stand=dict(), seed=None, **kw):
        """put together: dark if it's night, whatever's lit up drawn back over it, and everybody in front of us"""
        t, k = s.t, s.k; s.pic.alpha_composite(k.out()); s.carts()
        if s.night:
            s.pic = lights(t, s.pic, infield=infield, near=near, far=far, inner=s.inner); s.heaven.alpha_composite(s.pic); s.pic = s.heaven; k = K(); s.lamps(k); [f(k) for f in s.lit]; [k.glow(*t.P(*t.at(f, t.width/2+s.pole_at[0])[:2], s.pole_at[1]), 11, (255, 240, 206), .78) for f in s.poles]; s.pic.alpha_composite(k.out())
        if front is None: front = in_front(t, s.g, s.night, random.Random(seed or 9), **dict(dict(h=14, fence=44, stand=dict(dict(tall=24, big=.64), **stand)), **wall, **kw))
        if s.tall:                                                    # anything in the middle tall enough to stand up in front of the backstretch goes over the cars too
            k = K(); [f(k) for f in s.tall]; up = k.out()
            if s.night: a = np.asarray(up).astype(np.float32); a[..., :3] *= np.array([.74, .76, .86]); up = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA"); k = K(); [f(k) for f in s.tall_lit]; up.alpha_composite(k.out())
            s.pic.alpha_composite(up); front.paste(Image.alpha_composite(up, front), (0, 0))
        return t, s.pic, front, s.g


BOARDS = (((206, 34, 44), (250, 250, 250)), ((250, 206, 40), (24, 26, 34)), ((28, 62, 152), (250, 206, 40)), ((250, 250, 250), (206, 34, 44)), ((24, 26, 34), (232, 236, 242)), ((40, 138, 74), (250, 250, 250)), ((240, 124, 32), (24, 26, 34)), ((250, 250, 250), (28, 62, 152)), ((96, 44, 140), (250, 214, 90)), ((30, 146, 190), (250, 250, 250)))
def dress(t, k, g, r, inner=26., wall_h=22., night=False):
    """a Scene round one of the places that were drawn before there were any (stands.py), so it can have the same crowds, tents and trailers"""
    s = Scene.__new__(Scene); s.t, s.k, s.g, s.r, s.night, s.fall, s.inner, s.wall_h, s.A, s.h = t, k, g, r, night, False, inner, wall_h, t.A, t.horizon; s.lit, s.tall, s.tall_lit, s.solid_, s.grills, s.roads, s.glows, s.inside = [], [], [], [], [], [], [], False; xy = np.array([t.view(*p) for p in t.pts]); s.W, s.D = float(np.ptp(xy[:, 0])), float(np.ptp(xy[:, 1])); s.m = max(.72, min(2.1, s.W/2600)); return s
def board(k, p, which, kind, dim=1.):
    """one billboard. p(across, up) says where on the screen"""
    a, b = [mix((16, 18, 30), c, dim) for c in BOARDS[which]]; q = lambda x0, y0, x1, y1, c: k.poly([p(x0, y0), p(x1, y0), p(x1, y1), p(x0, y1)], c); q(0, 0, 1, 1, a)
    if kind == 0: q(.08, .30, .92, .70, b)
    elif kind == 1: q(.10, .22, .30, .78, b); q(.38, .52, .92, .76, b); q(.38, .22, .78, .40, b)
    elif kind == 2: k.poly([p(0, 0), p(.34, 0), p(.54, 1), p(.20, 1)], b)
    elif kind == 3: [q(.66+.085*i, j/3., .66+.085*(i+1), (j+1)/3., b) for i in range(4) for j in range(3) if (i+j) % 2]; q(.07, .28, .56, .72, b)
    elif kind == 4: [k.poly([p(.14+.2*i, 0), p(.22+.2*i, 0), p(.34+.2*i, 1), p(.26+.2*i, 1)], b) for i in range(3)]
    else: q(.05, .14, .95, .86, b); q(.16, .34, .84, .66, a)
# what there is on the grass: each one stands at x, y on the screen, z pixels to the foot
SOLIDS = ((214, 40, 46), (36, 74, 170), (250, 206, 60), (246, 246, 246), (40, 138, 74), (240, 124, 32), (28, 28, 34), (112, 62, 150), (90, 170, 210))
def stood(k, r, x, y, h, n=1, wide=0.):
    """people, h pixels tall"""
    for _ in range(n): a, w, c, f = x+r.uniform(-wide, wide), max(.75, h*.46), r.choice(SHIRTS), r.choice(FACES); CROWD["seats"].append((a-w, y-h*1.3, a+w, y+.5, None)); CROWD["in"] and (k.rr(a-w/2, y-h*.72, w, h*.74, w*.3, c), k.el(a, y-h*.92, w*.40, w*.46, f))
def bus(k, r, x, y, z):
    """an old school bus somebody's painted, with a deck up on the roof"""
    w, h = 42*z, 13*z; far = h < 4.4; c = r.choice(((250, 200, 30), (250, 200, 30), (206, 34, 44), (36, 74, 170), (28, 30, 38), (216, 246, 34), (244, 244, 242))); dk = mix(c, (20, 22, 34), .30); k.rr(x-w/2, y-h, w, h*.94, 2*z, dk); k.rr(x-w/2, y-h, w, h*.40, 1.4*z, c); [k.rr(x-w*.44+i*w*.125, y-h*.66, w*.095, h*.24, .1, (70, 88, 112)) for i in range(6)]; [k.el(x+e*w, y-.8*z, 1.9*z, None, (24, 26, 32)) for e in (-.30, .30)]
    if far: stood(k, r, x, y-h+.3, max(1.8, 7*z), 2, w*.3); return
    if r.random() < .5: [k.rr(x-w*.44+i*w*.11, y-h*.36, w*.055, h*.16, .1, (250, 250, 250) if sum(c) < 520 else (24, 26, 32)) for i in range(8)]
    k.line([(x-w*.46, y-h-3.4*z), (x+w*.40, y-h-3.4*z)], (226, 228, 232), .45); [k.line([(x+e*w, y-h), (x+e*w, y-h-3.4*z)], (226, 228, 232), .4) for e in (-.46, -.18, .12, .40)]; stood(k, r, x-w*.04, y-h+.3, 8.5*z, r.choice((2, 3, 4)), w*.34); flagged(k, r, x+w*.46, y-h, 17*z)
def flagged(k, r, x, y, tall, kind=None):
    """a flag or two on a pole"""
    k.line([(x, y), (x, y-tall)], (226, 228, 232), .5); w, h = tall*.62, tall*.36
    for j, q in enumerate(kind or r.choice(("u", "u", "uc", "ur", "k", "y", "c", "ug"))):
        top = y-tall+j*h*1.15
        if q == "u": k.rr(x, top, w, h, .1, (240, 240, 240)); [k.rr(x, top+h*e/5, w, h/5.4, .05, (206, 34, 44)) for e in (0, 2, 4)]; k.rr(x, top, w*.45, h*.55, .05, (34, 58, 130))
        elif q == "c": k.rr(x, top, w, h, .1, (246, 246, 244)); [k.rr(x+w*i/4, top+h*e/2, w/4, h/2, .02, (24, 24, 28)) for i in range(4) for e in range(2) if (i+e) % 2]
        else: k.rr(x, top, w, h, .1, {"r": (206, 34, 44), "k": (28, 28, 34), "y": (250, 206, 40), "g": (216, 246, 34)}[q])
def marquee(k, r, x, y, z):
    """a big party tent: white peaks in a row, and people under it"""
    n = r.choice((2, 3, 3, 4)); w, h = 17*z, 9*z; x0 = x-n*w/2; c = r.choice(((250, 250, 250), (250, 250, 250), (250, 250, 250), (232, 60, 60), (60, 104, 196), (250, 210, 80)))
    k.rr(x0, y-h*.62, n*w, h*.60, .1, (92, 98, 116)); stood(k, r, x, y+.2*z, 7*z, n*2, n*w*.46)
    for i in range(n): a = x0+i*w; k.poly([(a-.6*z, y-h*.50), (a+w*.30, y-h*1.02), (a+w/2, y-h*1.75), (a+w*.70, y-h*1.02), (a+w+.6*z, y-h*.50), (a+w+.6*z, y-h*.38), (a-.6*z, y-h*.38)], c); k.poly([(a+w/2, y-h*1.75), (a+w*.70, y-h*1.02), (a+w+.6*z, y-h*.50), (a+w+.6*z, y-h*.38), (a+w*.56, y-h*.38)], mix(c, (90, 104, 140), .20)); k.line([(a+w/2, y-h*1.75), (a+w/2, y-h*2.15)], (120, 126, 140), .4); k.poly([(a+w/2, y-h*2.2), (a+w/2+3*z, y-h*2.05), (a+w/2, y-h*1.9)], r.choice(SOLIDS))
def popup(k, r, x, y, z):
    """a pop-up canopy, with somebody's lunch going on under it"""
    w, h = 15*z, 11*z; c = r.choice(SOLIDS); [k.line([(x+d*w*.48, y), (x+d*w*.48, y-h*.6)], (214, 218, 226), max(.3, z)) for d in (-1, 1)]; k.rr(x-w*.30, y-h*.26, w*.60, h*.10, .1, (240, 240, 236)); stood(k, r, x, y, 7*z, 2, w*.40); k.poly([(x-w*.56, y-h*.55), (x, y-h*1.25), (x+w*.56, y-h*.55), (x+w*.50, y-h*.42), (x-w*.50, y-h*.42)], c); k.poly([(x, y-h*1.25), (x+w*.56, y-h*.55), (x+w*.50, y-h*.42), (x+w*.10, y-h*.42)], mix(c, (20, 24, 40), .18))
def umbrellas(k, r, x, y, z):
    """tables with umbrellas"""
    for i, j in ((-1, 1), (0, 1.1), (1, 1), (-.5, 0), (.55, .05)):
        a, b = x+i*9*z, y-j*6*z; c = r.choice(((214, 40, 46), (250, 206, 60), (36, 74, 170), (40, 138, 74), (250, 250, 250))); stood(k, r, a, b+1.4*z, 5.6*z, 2, 4*z); k.line([(a, b), (a, b-6*z)], (230, 232, 236), .4); k.el(a, b-6*z, 4.4*z, 1.9*z, c); k.el(a-1.*z, b-6.5*z, 2.4*z, 1.*z, mix(c, (255, 255, 255), .35))
def johns(k, r, x, y, z):
    """the row of blue ones"""
    n = r.choice((5, 6, 8)); c = r.choice(((40, 110, 180), (40, 110, 180), (60, 150, 90))); [(k.rr(x+(i-n/2)*4.6*z, y-8.6*z, 4.1*z, 8.6*z, .1, c), k.rr(x+(i-n/2)*4.6*z, y-9.6*z, 4.1*z, 1.7*z, .1, (240, 242, 246))) for i in range(n)]; stood(k, r, x+n*2.4*z, y+z, 7*z, 3, 5*z)
def castle(k, r, x, y, z):
    """a bounce house"""
    c, d = r.choice((((230, 60, 70), (250, 206, 60)), ((60, 120, 210), (240, 90, 70)), ((120, 80, 170), (90, 200, 160)))); w, h = 20*z, 13*z; k.rr(x-w/2, y-h*.42, w, h*.42, z, c); k.rr(x-w*.34, y-h*.80, w*.68, h*.42, .3, mix(c, (255, 255, 255), .55)); stood(k, r, x, y-h*.36, 5*z, 2, w*.2); [(k.rr(x+e*w-2.2*z, y-h, 4.4*z, h, 1.4*z, d), k.poly([(x+e*w-2.8*z, y-h*.96), (x+e*w, y-h*1.36), (x+e*w+2.8*z, y-h*.96)], c)) for e in (-.42, .42)]
def pickup(k, r, x, y, z):
    """a truck backed in, tailgate down"""
    c = r.choice(((206, 34, 44), (28, 62, 152), (40, 42, 50), (242, 242, 240), (120, 124, 134), (40, 110, 80))); w, h = 22*z, 8*z; k.rr(x-w/2, y-h*.66, w, h*.56, z, c); k.rr(x-w*.06, y-h*1.12, w*.36, h*.54, z, c); k.rr(x-.2*z, y-h*1.02, w*.26, h*.30, .1, (110, 132, 160)); [k.el(x+e*w, y-1.2*z, 2.1*z, None, (24, 26, 32)) for e in (-.30, .30)]; stood(k, r, x-w*.28, y-h*.5, 7*z, 2, w*.15); stood(k, r, x-w*.62, y+.4*z, 7*z, r.choice((1, 2)), 2*z); r.random() < .6 and flagged(k, r, x-w*.46, y-h*.5, 15*z)
def smoker(k, r, x, y, z): k.rr(x-8*z, y-6.4*z, 13*z, 4.6*z, 2.2*z, (40, 42, 50)); k.line([(x+3*z, y-6*z), (x+3*z, y-12*z)], (40, 42, 50), 1.3*z); [k.el(x+e*z, y-.9*z, 1.3*z, None, (24, 26, 32)) for e in (-5, 2)]; stood(k, r, x+8*z, y+.4*z, 7*z, 2, 3*z)
def camper(k, r, x, y, z):
    """a camper with its awning out and the chairs in front"""
    c = r.choice(((248, 246, 240),)*5+((232, 226, 210), (214, 222, 230), (190, 200, 214), (206, 60, 56), (70, 112, 184))); w, h = r.uniform(30, 42)*z, 13*z; far = h < 4.4
    if far: k.rr(x-w/2, y-h, w, h*.92, .3, mix(c, (40, 44, 60), .24)); k.rr(x-w/2, y-h, w, h*.46, .3, c); k.line([(x-w*.34, y-h*.38), (x+w*.30, y-h*.38)], (84, 98, 120), max(.4, h*.16)); r.random() < .30 and flagged(k, r, x+w*.44, y-h, max(4., 15*z)); r.random() < .5 and stood(k, r, x-w*.1, y+.8*z, max(1.8, 6.4*z), 1, w*.3); return
    st = r.choice(((206, 34, 44), (36, 74, 170), (120, 126, 140), (40, 138, 74), (240, 124, 32))); k.rr(x-w/2, y-h, w, h*.92, 1.2*z, mix(c, (40, 44, 60), .16)); k.rr(x-w/2, y-h, w, h*.34, 1.*z, c); k.line([(x-w*.48, y-h*.40), (x+w*.48, y-h*.40)], st, max(.4, 1.5*z)); [k.rr(x+e*w, y-h*.80, w*.13, h*.26, .1, (76, 92, 116)) for e in (-.40, -.20, .24)]; [k.el(x+e*w, y-.9*z, 1.6*z, None, (24, 26, 32)) for e in (-.26, .20)]
    a = r.choice(SOLIDS); k.poly([(x-w*.40, y-h*.90), (x+w*.16, y-h*.90), (x+w*.22, y-h*.46), (x-w*.46, y-h*.46)], a); [k.poly([(x-w*.40+w*.56*(i+.5)/4, y-h*.90), (x-w*.40+w*.56*(i+1)/4, y-h*.90), (x-w*.46+w*.68*(i+1)/4, y-h*.46), (x-w*.46+w*.68*(i+.5)/4, y-h*.46)], (250, 250, 250)) for i in range(4)] if r.random() < .55 else None; stood(k, r, x-w*.1, y+1.2*z, 6.4*z, r.choice((1, 2, 3)), w*.32)
    if r.random() < .34: stood(k, r, x-w*.05, y-h+.2, 7*z, 2, w*.3)
    if r.random() < .45: flagged(k, r, x+w*.44, y-h, 17*z)
def picnic(k, r, x, y, z):
    """a blanket on the bank, and whoever's on it"""
    w = r.uniform(11, 16)*z; c = r.choice(SOLIDS); k.poly([(x-w/2, y-2.6*z), (x+w/2, y-2.6*z), (x+w*.58, y+.6*z), (x-w*.58, y+.6*z)], c); r.random() < .3 and k.line([(x, y-2.6*z), (x, y+.4*z)], (250, 250, 250), .5*z); stood(k, r, x, y-.4*z, 5.6*z, r.choice((2, 3, 3, 4)), w*.42)
    if r.random() < .16: q = r.choice(SOLIDS); k.line([(x+w*.3, y), (x+w*.3, y-9*z)], (230, 232, 236), .4); k.el(x+w*.3, y-9*z, 5*z, 2.2*z, q); k.el(x+w*.3-1.1*z, y-9.6*z, 2.6*z, 1.1*z, mix(q, (255, 255, 255), .35))
def fighter(k, x, y, z, col=(150, 160, 176), trim=(92, 100, 118), left=False):
    """a jet parked nose out, z pixels to the foot (they're about 50 long)"""
    d = -1 if left else 1; q = lambda *p: [(x+d*a*z, y-b*z) for a, b in p]; k.el(x, y+.6*z, 24*z, 3.2*z, (60, 64, 80), a=.26); k.poly(q((-4, 5), (8, 5.4), (-6, 13.5), (-13, 13.5)), trim); k.poly(q((-25, 4.4), (-22, 7.6), (6, 9), (13, 8.4), (26, 4.8), (12, 2.6), (-20, 2.4)), col, mix(col, (20, 24, 40), .5), .35); k.poly(q((-6, 4), (7, 4.4), (-7, -4.4), (-15, -4.4)), mix(col, (255, 255, 255), .16), mix(col, (20, 24, 40), .5), .3)
    for e in (0, 3.2): k.poly(q((-22+e, 6.4), (-14+e, 7), (-20+e, 16), (-25+e, 16)), mix(trim, col, .3*(e > 0)), mix(col, (20, 24, 40), .5), .3)
    k.poly(q((6, 8.6), (10, 11.2), (15, 10.4), (18, 7.4)), (70, 96, 128)); [k.line(q((e, 2.6), (e, -.4)), (70, 76, 90), .7*z) for e in (-9, 15)]
def hangar(k, r, x, y, z, wide=120., deep=130., col=(222, 226, 233), door=(206, 196, 172), jet_=(150, 160, 176), n=11):
    """a great arched hangar, its doors open and a jet in it"""
    w, h, back = wide*z, wide*.42*z, deep*z*.42; arch = lambda yy, e=1.: [(x-w/2*e, yy)]+[(x-w/2*e*math.cos(a), yy-h*e*(.30+.70*math.sin(a))) for a in np.linspace(0, math.pi, 25)]+[(x+w/2*e, yy)]
    for i in range(n, 0, -1): k.poly(arch(y-back*i/n), mix(mix(col, (110, 124, 150), .34 if i % 2 else .22), (255, 255, 255), .10*(1-i/n)))
    k.poly(arch(y), door, (120, 124, 138), .4); k.poly([(x-w*.40, y), (x-w*.40, y-h*.52), (x-w*.26, y-h*.72), (x+w*.26, y-h*.72), (x+w*.40, y-h*.52), (x+w*.40, y)], (52, 58, 76)); [k.line([(x+e*w, y), (x+e*w, y-h*.52)], (92, 100, 120), .4) for e in (-.36, .36)]; fighter(k, x, y-.6*z, z*wide/120*1.3, jet_)
def bleachers(k, r, x0, y0, x1, y1, rows, up, size=2.2, col=(150, 154, 168), fill=.95):
    """a stand full of people facing us: its bottom edge on the screen from left to right, how many rows, and how many pixels each one goes up"""
    k.poly([(x0, y0), (x1, y1), (x1, y1-rows*up-1), (x0, y0-rows*up-1)], col); k.poly([(x0, y0), (x1, y1), (x1, y1+up*1.1), (x0, y0+up*1.1)], (214, 216, 224)); m = int(math.dist((x0, y0), (x1, y1))/(size*.66))
    for j in range(rows-1, -1, -1):
        for i in range(m):
            e = (i+.5+r.uniform(-.2, .2))/m; a, b = x0+(x1-x0)*e, y0+(y1-y0)*e-j*up-.3
            if r.random() < fill and i % 21: stood(k, r, a, b, size, 1, 0)
def stage(k, r, x, y, z):
    """somebody playing, and everybody down the front"""
    w, h = 38*z, 24*z; k.rr(x-w/2, y-h, w, h*.80, .3, (30, 32, 42)); k.rr(x-w*.56, y-h*1.06, w*1.12, h*.12, .3, (120, 126, 142)); [k.rr(x+e*w-1.1*z, y-h, 2.2*z, h, .2, (96, 102, 118)) for e in (-.53, .53)]; k.rr(x-w*.32, y-h*.84, w*.64, h*.34, .2, r.choice(((206, 40, 60), (60, 90, 200), (140, 60, 170)))); [k.el(x-w*.42+w*.84*i/6, y-h*.96, 1.3*z, None, ((255, 220, 110), (255, 120, 120), (140, 200, 255))[i % 3]) for i in range(7)]
    k.rr(x-w*.5, y-h*.24, w, h*.18, .1, (70, 74, 88)); stood(k, r, x, y-h*.24, 8*z, 4, w*.3); [stood(k, r, x, y+j*2.6*z, 6.6*z, 11, w*.62) for j in range(3)]
def peach_tower(k, x, y, h):
    """the water tower, painted like what they're known for"""
    w = h*.50; [k.line([(x+d*w*.34, y), (x+d*w*.24, y-h*.60)], (170, 178, 190), .8) for d in (-1, 1)]; k.line([(x, y), (x, y-h*.60)], (186, 194, 204), 1.5); cy = y-h*.74; k.el(x, cy, w*.62, w*.60, (244, 150, 84)); k.el(x+w*.18, cy+w*.02, w*.42, w*.50, (232, 104, 74), a=.45); k.el(x-w*.20, cy-w*.18, w*.24, w*.22, (255, 206, 140), a=.8); k.curve((x+w*.03, cy-w*.58), [(x-w*.10, cy-w*.2, x-w*.10, cy+w*.2, x+w*.02, cy+w*.56)], None, (206, 88, 60), .7); k.line([(x, cy-w*.56), (x+.6, cy-w*.86)], (110, 78, 50), 1.); k.poly([(x+.4, cy-w*.74), (x+w*.36, cy-w*.98), (x+w*.58, cy-w*.72), (x+w*.26, cy-w*.60)], (84, 148, 70))
def still(k, x, y, z):
    """nobody's supposed to know about this one: a copper pot, its worm, and the jugs"""
    c, d = (206, 122, 66), (150, 82, 44); k.rr(x-5*z, y-7*z, 9*z, 7*z, 2.*z, c); k.poly([(x-4*z, y-6.6*z), (x-.6*z, y-10.4*z), (x+2.8*z, y-6.6*z)], c); k.line([(x-.6*z, y-10.2*z), (x+5*z, y-9.4*z), (x+8.4*z, y-5*z)], d, 1.1*z); k.rr(x+6.4*z, y-6*z, 5*z, 6*z, .4, (134, 98, 66)); k.line([(x+6.4*z, y-4*z), (x+11.4*z, y-4*z)], (96, 70, 48), .5); k.rr(x-5*z, y-1.6*z, 9*z, 1.8*z, .3, (250, 150, 50)); [k.rr(x+(12.6+i*2.6)*z, y-2.6*z, 2*z, 2.6*z, .5*z, (236, 230, 214)) for i in range(3)]
def longhorn(k, x, y, z, col, left=False):
    d = -1 if left else 1; k.el(x, y-3.4*z, 4*z, 1.9*z, col); [k.line([(x+e*z, y-2.6*z), (x+e*z, y)], mix(col, (30, 20, 20), .3), .8*z) for e in (-2.8, -1.8, 2., 2.9)]; hx, hy = x+d*5*z, y-4.6*z; k.el(hx, hy, 1.5*z, 1.2*z, col); k.curve((hx-3.4*z, hy-2.4*z), [(hx-2.4*z, hy-.6*z, hx+2.4*z, hy-.6*z, hx+3.4*z, hy-2.4*z)], None, (240, 232, 210), .7*z)
KINDS = {"bank": ((picnic, 9, 17), (popup, 1, 18), (umbrellas, .6, 28)), "camp": ((camper, 9, 40), (bus, 3, 44), (popup, 4, 18), (pickup, 3, 26), (smoker, 1.4, 22), (johns, .7, 34)), "party": ((marquee, 3, 52), (stage, .5, 48), (umbrellas, 4, 28), (popup, 4, 18), (castle, .8, 24), (johns, .8, 34), (smoker, 1.5, 22), (pickup, 1, 26)), "lawn": ((popup, 2, 18), (umbrellas, 1, 28), (pickup, 1, 26))}
def canopies(k, t, spots, r, big=1.6):
    """pop-up tents, with their four corners pulled down"""
    for x, y in sorted(spots, key=lambda p: -t.depth(*p)):
        z = t.scale(x, y)*big; px, py = t.P(x, y); w, h = 15*z, 11*z; c = r.choice(((214, 40, 46), (36, 74, 170), (250, 206, 60), (246, 246, 246), (40, 138, 74), (240, 124, 32), (28, 28, 34)))
        [k.line([(px+d*w*.48, py), (px+d*w*.48, py-h*.6)], (214, 218, 226), max(.3, 1*z)) for d in (-1, 1)]; k.poly([(px-w*.56, py-h*.55), (px, py-h*1.25), (px+w*.56, py-h*.55), (px+w*.50, py-h*.42), (px-w*.50, py-h*.42)], c); k.poly([(px, py-h*1.25), (px+w*.56, py-h*.55), (px+w*.50, py-h*.42), (px+w*.10, py-h*.42)], mix(c, (20, 24, 40), .18))
def parked(k, t, q, r, gap=(22, 46), full=.82, big=1.75):
    """a field full of cars (or, without a gap, just these ones)"""
    for x, y in t.scatter(q, gap, r, .10) if gap else sorted(q, key=lambda p: -t.depth(*p)):
        if gap and r.random() > full: continue
        z = t.scale(x, y)*big; px, py = t.P(x, y); w, h = 8.4*z, 6*z; c = r.choice(((206, 44, 46), (242, 242, 240), (44, 66, 136), (36, 38, 46), (156, 160, 168), (92, 132, 182), (222, 222, 220), (120, 30, 40), (60, 110, 80), (186, 190, 198))); k.rr(px-w/2, py-h, w, h, w*.18, mix(c, (30, 34, 48), .30)); k.rr(px-w/2, py-h, w, h*.52, w*.18, c); k.rr(px-w*.34, py-h*.80, w*.68, h*.24, .1, (96, 116, 144)) if h > 2 else None
def trailers(k, t, spots, r, big=1.5):
    """the drivers' souvenir trailers: one side up for an awning, and the shirts hung out"""
    for x, y in sorted(spots, key=lambda p: -t.depth(*p)):
        z = t.scale(x, y)*big; px, py = t.P(x, y); w, h = 44*z, 15*z; c = r.choice(((206, 34, 44), (28, 62, 152), (250, 206, 40), (28, 30, 38), (216, 246, 34), (112, 62, 150), (240, 124, 32), (40, 138, 74), (90, 170, 210))); a = r.choice(((250, 250, 250), (250, 206, 40), (206, 34, 44)))
        k.rr(px-w/2, py-h, w, h, .4, c, mix(c, (20, 22, 30), .5), .35); k.rr(px-w*.42, py-h*.66, w*.84, h*.52, .2, (44, 48, 62)); [k.rr(px-w*.40+w*.80*i/9, py-h*.62, w*.055, h*.30, .1, r.choice(SHIRTS)) for i in range(9)]; k.poly([(px-w*.44, py-h*.70), (px+w*.44, py-h*.70), (px+w*.50, py-h*.40), (px-w*.50, py-h*.40)], a, a=.92); k.rr(px-w*.34, py-h*1.02, w*.68, h*.26, .1, mix(c, (255, 255, 255), .75))
        e = big/2.3; folk(k, t, [t.unview(a_+r.uniform(-28, 28)*e, b_-r.uniform(9, 26)*e) for a_, b_ in [t.view(x, y)] for _ in range(r.choice((5, 7, 9)))], r, 2.*e)


# ======================================================================
# things that stand up by themselves (screen pixels: x, where its foot is, how tall)
# ======================================================================
def palm(k, x, y, h, leaf=(64, 126, 74), trunk=(150, 122, 92), lean=.10):
    tx = x+h*lean; k.curve((x, y), [(x+h*lean*.1, y-h*.4, x+h*lean*.6, y-h*.7, tx, y-h)], None, trunk, max(.5, h*.055))
    for i, a in enumerate((-2.95, -2.35, -1.85, -1.25, -.75, -.15, .30, 2.85)): l = h*(.36 if i < 6 else .28); ex, ey = tx+l*math.cos(a), y-h+l*math.sin(a)*.62+l*.34; mx, my = tx+l*.55*math.cos(a), y-h+l*.62*math.sin(a)-l*.10; k.curve((tx, y-h), [(mx, my-h*.03, mx, my, ex, ey), (mx, my+h*.09, mx, my+h*.05, tx, y-h+h*.03)], mix(leaf, (20, 50, 50), .10+.10*(i % 3)))
def saguaro(k, x, y, h, col=(82, 122, 86), arms=2):
    w = max(.9, h*.13); dk, lt = mix(col, (30, 50, 50), .35), mix(col, (240, 250, 200), .22)
    for c, d, q in ((dk, 0, 1.), (col, -w*.12, .74), (lt, -w*.24, .20)):
        k.line([(x+d, y), (x+d, y-h)], c, w*q); arms > 0 and k.curve((x+d, y-h*.38), [(x+d+h*.20, y-h*.38, x+d+h*.25, y-h*.42, x+d+h*.25, y-h*.74)], None, c, w*.72*q); arms > 1 and k.curve((x+d, y-h*.50), [(x+d-h*.18, y-h*.50, x+d-h*.22, y-h*.54, x+d-h*.22, y-h*.80)], None, c, w*.66*q)
def turbine(k, x, y, h, turn=None, col=(250, 251, 253), edge=(134, 152, 178)):
    """turn: None leaves its blades off (the radio turns them)"""
    k.poly([(x-h*.020-.3, y), (x-.35, y-h), (x+.35, y-h), (x+h*.020+.3, y)], col, edge, .45); turn is not None and [k.poly([(x, y-h), (x+h*.50*math.cos(a)+h*.02*math.sin(a), y-h+h*.50*math.sin(a)-h*.02*math.cos(a)), (x+h*.16*math.cos(a+.20), y-h+h*.16*math.sin(a+.20))], col, edge, .4) for a in (turn, turn+2.094, turn+4.189)]; k.el(x, y-h, max(.5, h*.022), None, (214, 220, 228))
def barn(k, x, y, w, col=(178, 48, 42), roof=(214, 218, 224)):
    h = w*.46; k.rr(x-w/2, y-h, w, h, .2, col); k.poly([(x-w*.56, y-h+.2), (x-w*.40, y-h-w*.22), (x-w*.10, y-h-w*.34), (x+w*.42, y-h-w*.34), (x+w*.56, y-h+.2)], roof); k.poly([(x-w*.50, y-h+.1), (x-w*.37, y-h-w*.19), (x-w*.12, y-h-w*.29), (x+w*.10, y-h-w*.18), (x+w*.18, y-h+.1)], mix(col, (255, 255, 255), .06)); k.rr(x-w*.30, y-h*.74, w*.30, h*.74, .1, (246, 246, 242)); k.rr(x-w*.27, y-h*.66, w*.24, h*.66, .1, mix(col, (40, 10, 10), .3)); k.line([(x-w*.27, y-h*.66), (x-w*.03, y)], (246, 246, 242), .5); k.line([(x-w*.03, y-h*.66), (x-w*.27, y)], (246, 246, 242), .5)
def silo(k, x, y, w, h, col=(206, 212, 220)): k.rr(x, y-h, w, h, w*.2, k.lg(0, 0, (0, mix(col, (255, 255, 255), .5)), (.45, col), (1, mix(col, (70, 80, 100), .4)), x0=x, x1=x+w)); k.el(x+w/2, y-h+.3, w/2, w*.42, mix(col, (255, 255, 255), .35)); [k.line([(x+.3, y-h+e*2.6+2), (x+w-.3, y-h+e*2.6+2)], mix(col, (90, 100, 120), .35), .3) for e in range(int(h/2.6)-1)]
def water_tower(k, x, y, h, col=(238, 242, 246), band=None):
    w = h*.46; [k.line([(x+d*w*.34, y), (x+d*w*.24, y-h*.66)], (170, 178, 190), .7) for d in (-1, 1)]; k.line([(x, y), (x, y-h*.66)], (186, 194, 204), 1.4); k.el(x, y-h*.78, w*.62, h*.18, col); k.el(x+w*.16, y-h*.76, w*.44, h*.15, mix(col, (110, 130, 160), .22)); k.rr(x-w*.62, y-h*.80, w*1.24, h*.035, .2, mix(col, (90, 110, 140), .45))
    if band: k.rr(x-w*.60, y-h*.86, w*1.20, h*.07, .2, band)
def church(k, x, y, h, col=(250, 250, 248)):
    w = h*.46; k.rr(x-w/2, y-h*.34, w, h*.34, .1, col); k.poly([(x-w*.62, y-h*.33), (x, y-h*.56), (x+w*.62, y-h*.33)], (122, 128, 142)); k.rr(x-w*.17, y-h*.70, w*.34, h*.40, .1, col); k.poly([(x-w*.20, y-h*.69), (x, y-h), (x+w*.20, y-h*.69)], (122, 128, 142)); [k.rr(x+d*w-.4, y-h*.26, .9, h*.13, .1, (120, 140, 168)) for d in (-.3, 0, .3)]
def hump(k, x, base, w, h, col, light=(255, 244, 196), dark=(120, 84, 60), much=.22):
    """one rolling hill, lit from the left"""
    k.curve((x-w/2, base), [(x-w*.30, base-h*.10, x-w*.22, base-h, x, base-h), (x+w*.22, base-h, x+w*.30, base-h*.10, x+w/2, base)], k.lg(0, 0, (0, mix(col, light, much)), (.48, col), (1, mix(col, dark, much)), x0=x-w*.42, x1=x+w*.44)); [k.curve((x+w*a, base-h*.92), [(x+w*(a+.05), base-h*.6, x+w*(a+.12), base-h*.35, x+w*(a+.17), base)], None, mix(col, dark, much*1.2), .7, ) for a in (.04, .13)]
