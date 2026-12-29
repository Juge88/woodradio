"""The tracks from a seat in the stands: the front straight sweeping past below, the turns at either end of the screen and the backstretch
along the horizon - the same way round as his own Daytona (release/daytona_art), off the real maps."""
from tracks import *
RACE = "/home/juge88/.fonts/Aeroflow-Regular.ttf"            # the radio's own letters (as in radio/gfx.py)
HEAVY = 88                                                   # how much thicker they're painted on the ground (of 2048)
SKYS = ((146, 192, 232), (212, 230, 248))                        # his Daytona's own sky
STEEP = .80                                                       # how much of the turns' banking goes all the way round the far side. (The real backstretches are nearly flat, but then the wall dips between the turns, and drawn this much wider than life it looks like a dent)


def ground(t, u, v, inner=26.):
    """a spot by the front straight: u feet along from the line (right is +, whichever way they run), v feet in from the apron's edge -> map feet"""
    s = t.along(u); i = int(s*N) % N; x, y, *_ = t.at(s, 0); o = t.at(s, 0)[5]; d = t.width/2+inner+v; return x-o[0]*d, y-o[1]*d


class Stands(Track):
    """seat: (feet behind the front wall, feet right of the middle)"""
    def __init__(s, name, bearing, width, banks, seat, fit=(6, 474, 177, 292), smooth=10, sf=0., front=3., **kw):
        """front: how steep the straight in front of us is drawn (degrees) - the real thing leans away from the stands, and from up here you'd hardly see its surface"""
        Track.__init__(s, name, bearing, 1., width, banks, fit=fit, smooth=smooth, seat=seat, **kw); xy = np.array([s.rel(*p) for p in s.pts]); u = np.abs(np.degrees(np.arctan2(xy[:, 0], xy[:, 1]))); near = xy[:, 1] < np.median(xy[:, 1])
        k = np.clip((u-48)/26, 0, 1); k = np.where(near, k*k*(3-2*k), 1.); s.bank = s._soft(front+(banks[0]*STEEP-front)*k, 10); s._stands(seat, fit); s.square(sf)
    def square(s, sf):
        """the start/finish line straight in front of us, sf feet along to the right"""
        xy = np.array([s.rel(*p) for p in s.pts]); near = np.where(xy[:, 1] < np.median(xy[:, 1]), np.abs(xy[:, 0]-sf), 1e9); i = int(np.argmin(near)); s.pts, s.tan, s.out, s.bank, s.bend = (np.roll(v, -i, 0) for v in (s.pts, s.tan, s.out, s.bank, s.bend))
        s.right = 1 if s.view(*s.tan[0])[0] > 0 else -1             # +1: they go by left to right
    def along(s, u): return (s.right*u/s.length) % 1.
    def grass(s, k, u0, u1, v0, v1, col, step=30, inner=26., a=1.):
        """a patch of the ground between the front straight and the pits"""
        n = max(1, int(abs(u1-u0)/step)); us = [u0+(u1-u0)*i/n for i in range(n+1)]; k.poly([s.P(*ground(s, u, v0, inner)) for u in us]+[s.P(*ground(s, u, v1, inner)) for u in us[::-1]], col, a=a)
    def deep(s, u, side=22., inner=26.):
        """how far in from the apron the grass goes before pit road"""
        q = s.lane(); m = min(math.dist(ground(s, u, 0, inner), p) for p in q[::2]); return max(6., m-side)
    def grass_ends(s, u=0., least=9.):
        """how far along the grass between the straight and pit road goes, each way from u"""
        out = []
        for way in (-1, 1):
            q = u
            while abs(q-u) < 2600 and s.deep(q) > least: q += way*12
            out.append(q)
        return out
    def pits(s, k, r, boxes=40, a=.1, b=.9, lane=44., stall=26., wall=(236, 238, 242), road=(116, 119, 128), box=1.):
        """pit road, its stalls, the wall, and every team's box behind it"""
        q = s.lane(); n = len(q); tan = np.gradient(q, axis=0); tan /= np.hypot(*tan.T)[:, None]; o = np.c_[-tan[:, 1], tan[:, 0]]; mid = n//2; o *= 1 if s.away(*q[mid], o[mid]) > 0 else -1; off = lambda i, d: tuple(q[i]+o[i]*d); every = range(0, n, 3)
        strip = lambda d0, d1, col, i0=0, i1=n-1: k.poly([s.P(*off(i, d0)) for i in range(i0, i1+1, 3)]+[s.P(*off(i, d1)) for i in range(i0, i1+1, 3)][::-1], col)
        i0, i1 = int(n*a), int(n*b); strip(-lane/2, lane/2, road); strip(lane/2, lane/2+stall, (150, 153, 160), i0, i1); k.line([s.P(*off(i, -lane/2)) for i in every], (238, 238, 234), .6); k.line([s.P(*off(i, lane/2)) for i in range(i0, i1, 3)], YEL, .5)
        for e in range(boxes+1): i = int(i0+(i1-i0)*e/boxes); k.line([s.P(*off(i, lane/2)), s.P(*off(i, lane/2+stall))], (240, 240, 238), .45)
        top = [s.P(*off(i, lane/2+stall+2), 4) for i in range(i0, i1, 3)]; k.line(top, wall, 1.0); spots = []
        for e in range(boxes): i = int(i0+(i1-i0)*(e+.5)/boxes); spots.append((off(i, lane/2+stall+12), e))
        cols = ((250, 200, 40), (206, 34, 44), (34, 66, 160), (40, 134, 70), (240, 124, 32), (30, 30, 36), (244, 244, 242), (112, 62, 150), (90, 170, 210))
        for (x, y), e in sorted(spots, key=lambda p: -s.depth(*p[0])):
            z = s.scale(x, y)*box; px, py = s.P(x, y); c = cols[e*5 % len(cols)]; w, h = max(2.6, 15*z), max(2., 9*z); [(k.rr(px+d*z*1., py-max(2.2, 9.5*z), max(.9, 3.4*z), max(1.8, 8*z), .3, c), k.el(px+d*z+max(.45, 1.7*z), py-max(2.6, 11*z), max(.45, 1.7*z), None, r.choice(SKIN))) for d in (-17, 13, 19)]
            k.rr(px-w/2, py-h, w, h, .4, (62, 66, 78), (24, 26, 32), .3); k.poly([(px-w*.66, py-h-max(1.2, 4.6*z)), (px+w*.66, py-h-max(1.2, 4.6*z)), (px+w*.58, py-h+.2), (px-w*.58, py-h+.2)], c, mix(c, (20, 20, 26), .45), .3)
    def words(s, k, text, u, v0, v1, wide, col, font=RACE, inner=26., a=1.):
        """big letters painted on the grass, their feet towards us"""
        x = 0; marks = []
        from fontTools.ttLib import TTFont; from fontTools.pens.recordingPen import DecomposingRecordingPen
        tt = TTFont(font); gs, cm = tt.getGlyphSet(), tt.getBestCmap(); box = tt["glyf"][cm[ord("H")]]; up = box.yMax
        for ch in text: g = gs[cm[ord(ch)]]; pen = DecomposingRecordingPen(gs); g.draw(pen); marks.append((x, pen.value)); x += g.width
        q = lambda X, Y: s.P(*ground(s, u+(X/x-.5)*wide, v0+(v1-v0)*Y/up, inner)); c = k.c; c.new_path()
        for ox, ops in marks:
            last = (0, 0)
            for op, pts in ops:
                pts = [(px+ox, py) for px, py in pts]
                if op == "moveTo": last = pts[0]; c.move_to(*q(*last))
                elif op == "lineTo":
                    for e in range(1, 9): c.line_to(*q(last[0]+(pts[0][0]-last[0])*e/8, last[1]+(pts[0][1]-last[1])*e/8))
                    last = pts[0]
                elif op == "qCurveTo":
                    ctl = pts[:-1]; end = pts[-1]; seg = [(ctl[i], end if i == len(ctl)-1 else ((ctl[i][0]+ctl[i+1][0])/2, (ctl[i][1]+ctl[i+1][1])/2)) for i in range(len(ctl))]
                    for m, z in seg:
                        for e in range(1, 7): w = e/6; c.line_to(*q((1-w)**2*last[0]+2*w*(1-w)*m[0]+w*w*z[0], (1-w)**2*last[1]+2*w*(1-w)*m[1]+w*w*z[1]))
                        last = z
                elif op in ("closePath", "endPath"): c.close_path()
        c.set_source_rgba(col[0]/255, col[1]/255, col[2]/255, a); c.set_fill_rule(C.FILL_RULE_WINDING)
        if font != RACE: c.fill(); return
        (x0, y0), (x1, _), (_, y1) = q(x/2-50, up/2), q(x/2+50, up/2), q(x/2, up/2+50)                    # thin letters: a brush round them, as wide and as flat as the ground looks there
        c.push_group(); c.set_source_rgba(col[0]/255, col[1]/255, col[2]/255, 1); c.fill_preserve(); c.save(); c.scale(1, max(.05, abs(y1-y0)/max(1e-6, abs(x1-x0)))); c.set_line_width(HEAVY*abs(x1-x0)/100); c.set_line_join(C.LINE_JOIN_ROUND); c.stroke(); c.restore(); c.pop_group_to_source(); c.paint_with_alpha(a)
    def banner(s, k, kind, u, v0, v1, wide, lean=26., inner=26.):
        """one of the flags painted on the grass, on its pole"""
        rows, cols = 6, 14; wave = lambda i, j: (u-wide/2+wide*i/cols+lean*(j/rows-.5), v0+(v1-v0)*(j/rows)+5*math.sin(i/cols*6.3)); pt = lambda i, j: s.P(*ground(s, *wave(i, j), inner))
        base = {"green": (28, 160, 74), "yellow": (250, 208, 40), "red": (206, 30, 40), "white": (246, 246, 242), "black": (24, 24, 28), "blue": (28, 66, 156), "checkered": (246, 246, 242)}[kind]
        edge = [pt(i, 0) for i in range(cols+1)]+[pt(cols, j) for j in range(rows+1)]+[pt(i, rows) for i in range(cols, -1, -1)]+[pt(0, j) for j in range(rows, -1, -1)]; k.poly(edge, base, (30, 34, 40), .35)
        if kind == "checkered": [k.poly([pt(i, j), pt(i+1, j), pt(i+1, j+1), pt(i, j+1)], (24, 24, 28)) for i in range(cols) for j in range(rows) if (i+j) % 2]
        if kind == "blue": [k.poly([pt(i, j), pt(i+1, j), pt(i+1, j+1), pt(i, j+1)], (250, 208, 40)) for i in range(cols) for j in range(rows) if abs(i/cols-(1-j/rows)) < .17]
        a, b = s.P(*ground(s, u-wide/2-lean/2-4, v0-8, inner)), s.P(*ground(s, u-wide/2+lean/2+2, v1+6, inner)); k.line([a, b], (240, 240, 236), .7)


class High(Stands):
    """a straight look down from high over the front straight, no wide angle to it: for everywhere that isn't his Daytona. reach: how far back we are, against how wide the place is"""
    solid = True
    def __init__(s, name, bearing, width, banks, reach, fit=(8, 472, 186, 272), smooth=10, sf=0., front=None, **kw):
        Track.__init__(s, name, bearing, reach, width, banks, fit=fit, smooth=smooth, **kw)
        b = np.array([s.view(*p)[1] for p in s.pts]); k = np.clip(((b-b.min())/np.ptp(b)-.10)/.52, 0, 1); front = min(3., banks[0]) if front is None else front; s.bank = s._soft(front+(banks[0]*STEEP-front)*k*k*(3-2*k), 10); s._camera(reach, fit, 0.)
        s.square(sf)
    def rel(s, x, y): a, b = s.view(x, y); return a-s.mid[0], b-s.mid[1]
    def P(s, x, y, h=0.):
        """(looking down like this, anything tall at the sides of the picture would lean outwards: they're stood up nearly straight)"""
        X, Y = Track.P(s, x, y, h)
        if h: g = Track.P(s, x, y)[0]; X = g+(X-g)*.2
        return X, Y


PYLON = (10, 22, 64)                                               # left, top, right of the scoring pylon; its foot goes down behind the trees
def pylon(k, foot=176.):
    """the scoring pylon, unlit: its numbers are put on by themes/raceday.py"""
    x0, y0, x1 = PYLON
    if foot == 176.: k.el((x0+x1)/2+5, foot+2.4, (x1-x0)*.62, 2.6, (24, 40, 30), a=.34); [k.rr(x, foot-3, 6, 6, .6, (40, 44, 56), (18, 20, 27), .5) for x in (x0+7, x1-13)]          # its feet, and its shadow on the grass
    k.rr(x0, y0, x1-x0, foot-y0, 3, k.lg(0, 0, (0, (74, 80, 96)), (.10, (46, 51, 64)), (.88, (34, 38, 49)), (1, (22, 25, 33)), x0=x0, x1=x1), (16, 18, 25), .9)
    k.rr(x0+2.5, y0+2.5, x1-x0-5, 144, 1.6, (14, 16, 22), (62, 68, 82), .6); [k.line([(x, y0+148.5), (x, foot)], (20, 23, 31), .7) for x in (x0+13, x0+27, x0+41)]


def haze(k, t, deep=36, much=.5, tone=(212, 228, 243)):
    """the far country paler the further off it is, so the clock stays easy to read over it"""
    h = t.horizon+2; k.c.save(); k.c.rectangle(-2, h, 484, deep); g = k.lg(h, h+deep, (0, tone+(255*much,)), (.5, tone+(255*much*.38,)), (1, tone+(0,))); k.c.set_source(g); k.c.fill(); k.c.restore()


def garage(t, k, q, h, r, roof=(226, 230, 237), wall=(204, 209, 219), bay=32.):
    """a row of garage stalls: a long low building with its doors open and cars in them"""
    t.block(k, q, h, roof, wall, line=(150, 156, 170)); n = len(q); c = (sum(p[0] for p in q)/n, sum(p[1] for p in q)/n); face = None
    for i in range(n):
        a, b = q[i], q[(i+1) % n]; m = ((a[0]+b[0])/2, (a[1]+b[1])/2); w = abs(t.P(*a)[0]-t.P(*b)[0])
        if t.away(*m, (m[0]-c[0], m[1]-c[1])) < 0 and (face is None or w > face[0]): face = w, a, b
    if face is None: return
    _, a, b = face; m = max(2, int(math.dist(a, b)/bay)); f = lambda u, z: t.P(a[0]+(b[0]-a[0])*u, a[1]+(b[1]-a[1])*u, z)
    for i in range(m):
        u0, u1 = (i+.14)/m, (i+.86)/m; k.poly([f(u0, 0), f(u1, 0), f(u1, h*.66), f(u0, h*.66)], (64, 68, 82))
        if r.random() < .85: x, y = f((u0+u1)/2, 0); w = abs(f(u1, 0)[0]-f(u0, 0)[0])*.70; k.rr(x-w/2, y-max(1., w*.40), w, max(1., w*.44), .25, r.choice(CARS))
def tents(t, k, area, r, gap=60., big=1.6):
    for x, y in t.scatter(area, gap, r, .2):
        z = t.scale(x, y)*big; px, py = t.P(x, y); w, h = 26*z, 12*z; c = r.choice(((250, 250, 250), (250, 250, 250), (214, 40, 46), (36, 74, 170), (250, 206, 60), (250, 250, 250))); k.poly([(px-w/2, py-h*.55), (px, py-h*1.35), (px+w/2, py-h*.55), (px+w/2, py), (px-w/2, py)], mix(c, (90, 96, 112), .22)); k.poly([(px-w/2, py-h*.55), (px, py-h*1.35), (px+w/2, py-h*.55)], c)
CARS = ((206, 40, 46), (34, 66, 160), (250, 200, 40), (246, 246, 244), (40, 134, 70), (28, 28, 34), (240, 124, 32), (112, 62, 150), (90, 170, 210))


def rv_flags(k, t, spots, r, chance=.3, tall=30.):
    """flags over the campers, the Stars and Stripes among them"""
    for x, y in spots:
        if r.random() > chance: continue
        z = t.scale(x, y); px, py = t.P(x, y); h = max(3.4, tall*z*1.5); w, q = max(2.6, h*.62), max(1.8, h*.40); kind = r.choice("uuurkyc"); k.line([(px, py), (px, py-h)], (226, 228, 232), .45); top = py-h
        if kind == "u": k.rr(px, top, w, q, .1, (236, 236, 236)); [k.rr(px, top+q*e/5, w, q/9, .05, (206, 34, 44)) for e in (0, 2, 4)]; k.rr(px, top, w*.45, q*.55, .05, (34, 58, 130))
        elif kind == "c": k.rr(px, top, w, q, .1, (246, 246, 244)); [k.rr(px+w*(i/4), top+q*(j/2), w/4, q/2, .02, (24, 24, 28)) for i in range(4) for j in range(2) if (i+j) % 2]
        else: k.rr(px, top, w, q, .1, {"r": (206, 34, 44), "k": (28, 28, 34), "y": (250, 206, 40)}[kind])


def seats(f, t, r, aisle=55., cols=None, wall=5., top=.44, big=.66, rows=22, keep=lambda x, y: True, fill=.96, hats=None):
    """the stands we're in: the steps down the middle, people either side of them, and more of them round to each end"""
    lo = {}
    e = [t.P(*t.at(i/N, t.width/2+6)[:3]) if t.away(*t.pts[i], t.out[i]) < .15 else None for i in range(N)]
    for p, q in zip(e, e[1:]+e[:1]):
        if p and q:
            for x in range(math.floor(min(p[0], q[0])), math.ceil(max(p[0], q[0]))+1): y = p[1]+(q[1]-p[1])*max(0., min(1., (x-p[0])/(q[0]-p[0]))) if abs(q[0]-p[0]) > .01 else max(p[1], q[1]); lo[x] = max(y, lo.get(x, 0))
    xs = sorted(lo); ys = np.interp(np.arange(-20, 501), xs, [lo[q] for q in xs]); soft = lambda n: np.convolve(np.r_[[ys[0]]*(n//2), ys, [ys[-1]]*(n//2)], np.ones(n)/n, "valid"); ys = np.maximum(soft(19), soft(5)); at = lambda x: float(np.interp(x, np.arange(-20, 501), ys)); arc = [(x, at(x)) for x in range(-6, 487, 3)]
    f.poly(arc+[(488, 324), (-8, 324)], (148, 153, 170)); deep = max(y for _, y in arc)
    for j in range(1, 9): d = j*8.5; f.line([(x, y+wall+d*(.35+.65*(y-t.horizon)/(deep-t.horizon))) for x, y in arc], (128, 133, 152) if j % 2 else (164, 169, 186), 2.2, .7)
    for j in range(9): y = deep+5+j*4.6; w = aisle*.62+j*2.2; f.rr(240-w, y, 2*w, 2.3, .5, (176, 180, 194) if j % 2 else (158, 162, 178))                    # the steps
    sp = []
    for j in range(rows):
        x = -8+r.random()*6
        while x < 488:
            y0 = at(x); near = (y0-t.horizon)/(deep-t.horizon); z = top+big*near+.018*j; y = y0+wall+2+j*7.6*z+r.uniform(-1., 1.)
            if y < 330 and abs(x-240) > aisle+j*2.2+r.uniform(-3, 3) and keep(x, y) and r.random() < fill: sp.append((x+r.uniform(-1.4, 1.4)*z, y, z))
            x += 8.6*z
    sp.sort(key=lambda p: p[1]); wavers(t, r, sp); fans(f, r, sp, cols=cols, hats=hats, clear=lambda x, y: y-at(x) > 15); return at


def wavers(t, r, sp, n=9):
    """which of them have a flag to wave (the radio waves them: radio/passing.py): [(x, y, how big, which flag)]"""
    good = [q for q in sp if 268 < q[1] < 306 and (14 < q[0] < 172 or 308 < q[0] < 466)]; r.shuffle(good); out = []
    for x, y, z in good:
        if all(abs(x-a)+abs(y-b)*1.5 > 34 for a, b, *_ in out): out.append((round(x+2.6*z, 1), round(y-1.5*z, 1), round(z, 2), len(out)))
        if len(out) == n: break
    t.__dict__.setdefault("ways", {})["wavers"] = out


def after_dark(pic, at, near=(.80, .79, .82), far=(.30, .32, .45), over=70.):
    """our own stands at night: lit off the track down by the wall, and dark behind us. at: how far down the screen the wall is at each x"""
    a = np.asarray(pic).astype(np.float32); foot = np.array([at(x/2) for x in range(960)]); d = np.clip((np.arange(640)[:, None]/2-foot[None])/over, 0, 1)[..., None]**.75; a[..., :3] *= np.array(near)*(1-d)+np.array(far)*d; return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")


def in_front(t, g, night, r, h=8, fence=22, stand={}, **kw):
    """what the cars go behind: the wall and its fence, the flagman, and everybody in our stand"""
    f = K(); at = seats(f, t, r, **kw); people = f.out(); w = K(); t.wall(w, g, True, h=h, fence=fence); t.hand = flag_stand(w, t, **stand); w = w.out()
    if night: people = after_dark(people, at); a = np.asarray(w).astype(np.float32); a[..., :3] *= np.array([.90, .90, .92]); w = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
    people.alpha_composite(w); return people


def flag_stand(f, t, u=0., out=2., tall=26., big=1.):
    """the flagman's perch over the line, and where his hand is"""
    x, y, h, *_ = t.at(t.along(u), t.width/2+out); a, b = t.P(x, y, h), t.P(x, y, h+tall); w = 13*big; X, Y = b; f.line([a, (X, Y)], (96, 102, 116), 2.6*big); f.poly([(X-w, Y-9*big), (X+w, Y-9*big), (X+w*1.12, Y), (X-w*1.12, Y)], (66, 71, 84), (24, 26, 32), .5)
    f.rr(X-w*1.12, Y, w*2.24, 4.6*big, .5, (240, 241, 244), (24, 26, 32), .5); [f.el(X+d*big, Y+2.3*big, .95*big, None, (58, 200, 96)) for d in (-6.5, 0, 6.5)]
    f.line([(X-w, Y-13.5*big), (X+w, Y-13.5*big)], (150, 156, 168), .6); [f.line([(X+d*w, Y-13.5*big), (X+d*w, Y-8.6*big)], (150, 156, 168), .6) for d in (-1, -.5, .5, 1)]
    f.rr(X-2.6*big, Y-16*big, 5.2*big, 9.5*big, 1.2, (246, 247, 249), (26, 28, 34), .5); f.el(X, Y-18.4*big, 2.3*big, None, (224, 178, 142), (26, 28, 34), .4); f.c.save(); f.c.rectangle(X-3*big, Y-22*big, 6*big, 3.4*big); f.c.clip(); f.el(X, Y-18.7*big, 2.45*big, None, (206, 34, 44)); f.c.restore()
    return X+2.2*big, Y-13.6*big


def far_trees(k, h, r, cols=((60, 96, 66), (72, 110, 76)), tall=(1.4, 3.4)):
    x = -4.
    while x < 486: q = r.uniform(*tall); w = r.uniform(2.2, 4.2); k.el(x, h-q*.35, w, q, cols[0] if r.random() < .6 else cols[1]); x += r.uniform(2, 4)
    k.rr(-2, h-1.2, 484, 3.2, .1, cols[0])


def daytona(night=False):
    """His own Daytona - the seat over the line, the name in the grass, the flags, the campers - off the real map, from a few rows higher up"""
    t = Stands("daytona", 126.5, 112, (31, 8), (250, 0), fit=(6, 474, 177, 277)); A = t.A; r = random.Random(5); h = t.horizon
    g = dict(verge=(112, 166, 88), back=(108, 160, 90), asph=(94, 97, 106), grooves=[(.12, .62, (80, 83, 92))], apron=(140, 143, 150), infield=(96, 172, 72), wall=(240, 241, 244), walltop=(252, 252, 252), lines=((.03, YEL, .9), (.965, (240, 240, 238), .4)))
    k = K(); heaven = dark_sky(K(), h, random.Random(31)) if night else None; sky(k, *SKYS, h); pic = k.out(); pic.alpha_composite(clouds(round(177-h))); pic = Image.new("RGBA", pic.size, (0, 0, 0, 0)) if night else pic; k = K()
    k.poly([(-2, h), (482, h), (482, 322), (-2, 322)], (122, 172, 104))
    for x, w, q in ((28, 9, 8), (40, 6, 5), (320, 8, 6.5), (332, 13, 11), (350, 6, 4.5), (429, 10, 7.5), (442, 7, 5.5)): k.rr(x, h-q, w, q+1, .2, ((226, 216, 200), (236, 230, 218), (212, 204, 194), (204, 210, 218))[int(x) % 4])
    pylon(k, h+2); far_trees(k, h, r)
    from scene import dress; dress(t, k, g, r, night=night).boards(.36, .64); t.surface(k, g); e = t.flat(-t.width/2-26); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()                                              # the infield
    pave = (160, 163, 170); t.poly(k, [A(655, 300), A(770, 238), A(842, 282), A(846, 318), A(742, 420), A(660, 520), A(600, 590), A(560, 500), A(566, 470), A(600, 430)], pave)
    for q in t.m["roads"]: t.path(k, [tuple(p) for p in q], (146, 149, 156), 42)
    lake = [A(866, 326), A(903, 350), A(884, 392), A(835, 455), A(790, 520), A(745, 590), A(727, 622), A(690, 612), A(664, 600), A(700, 550), A(745, 470), A(790, 415), A(830, 365)]; t.poly(k, lake, (222, 214, 186), line=(222, 214, 186), w=1.2); t.poly(k, lake, (84, 150, 204)); t.poly(k, [A(858, 345), A(880, 358), A(800, 470), A(748, 545), A(735, 540), A(790, 455)], (120, 182, 222))
    lots = [([A(782, 236), A(850, 205), A(930, 252), A(934, 306), A(872, 318), A(836, 286)], (58, 60)), ([A(905, 335), A(925, 325), A(912, 372), A(890, 392)], (56, 60)), ([A(712, 344), A(748, 316), A(802, 350), A(764, 392)], (50, 52)), ([A(640, 548), A(700, 470), A(724, 486), A(664, 566)], (58, 60)), ([A(545, 610), A(600, 640), A(690, 650), A(700, 664), A(620, 690), A(556, 660)], (60, 60)), ([A(560, 520), A(590, 500), A(640, 560), A(600, 620), A(556, 590)], (60, 60)), ([A(690, 300), A(770, 252), A(800, 268), A(720, 330)], (60, 60))]
    from scene import dress; s = dress(t, k, g, r, night=night); s.m = .85; s.inside = True; s.solid_.append(lake); s.pave([A(655, 300), A(770, 238), A(842, 282), A(846, 318), A(742, 420), A(660, 520), A(600, 590), A(560, 500), A(566, 470), A(600, 430)], pave, .42); [t.path(k, [tuple(p) for p in q], (146, 149, 156), 42) for q in t.m["roads"]]; s.camp(*[q for q, _ in lots])
    tents(t, k, [A(700, 330), A(760, 290), A(790, 300), A(735, 345)], r); tents(t, k, [A(600, 470), A(640, 440), A(660, 470), A(610, 520)], r, gap=70)
    for q, a in (([A(668, 362), A(677, 370), A(640, 420), A(630, 411)], 24), ([A(742, 256), A(754, 268), A(712, 318), A(700, 306)], 30), ([A(644, 402), A(652, 409), A(628, 440), A(619, 432)], 24), ([A(606, 402), A(614, 408), A(588, 438), A(579, 431)], 26)): garage(t, k, q, a, r)
    haulers(k, t, (A(584, 446), A(626, 392)), r, 14, big=.95); haulers(k, t, (A(676, 446), A(742, 346)), r, 20, big=.95); haulers(k, t, (A(776, 300), A(822, 262)), r, 12, big=.95)
    t.pits(k, r, boxes=40, a=.10, b=.86)
    for i in range(-46, 46): u0 = i*34*1.; v = [t.deep(u0+d) for d in (0, 17, 34)]; k.poly([t.P(*ground(t, u0+d, 0)) for d in (0, 17, 34)]+[t.P(*ground(t, u0+d, q)) for d, q in ((34, v[2]), (17, v[1]), (0, v[0]))], (112, 186, 82) if i % 2 else (98, 172, 70), a=1.)       # his stripes
    name = lambda q, c: t.words(q, "DAYTONA", 0, 22, 112, 760, c); name(k, (250, 250, 246))
    for kind, u, v0, v1, w in (("checkered", -486, 14, 50, 92), ("red", -604, 12, 44, 100), ("yellow", -738, 12, 46, 112), ("green", -894, 14, 54, 132), ("white", 486, 14, 50, 92), ("blue", 604, 12, 44, 100), ("black", 738, 12, 46, 112), ("checkered", 894, 14, 54, 132)): t.banner(k, kind, u, v0, v1, w)
    s.roads = [([tuple(p) for p in q], 42, (146, 149, 156)) for q in t.m["roads"]]; s.trucks_out((.22, "ambulance"), (.24, "tow"), (.76, "fire"), (.78, "dryer")); s.stuffed = dict(full=.62); s.screened = False; s.inhabit(70)
    c.restore(); t.lines(k, g); t.wall(k, g, False)
    posts = (.15, .20, .25, .30, .36, .43, .50, .57, .64, .70, .75, .80, .85)
    for f_ in posts: x, y, *_ = t.at(f_, t.width/2+60); pole(k, t, x, y, 110, w=.5)
    pic.alpha_composite(k.out())
    s.pic = pic; s.carts()
    if night: pic = lights(t, pic, infield=.70); heaven.alpha_composite(pic); pic = heaven; k = K(); s.lamps(k); [f(k) for f in s.lit]; name(k, (224, 227, 236)); [k.glow(*t.P(*t.at(f_, t.width/2+60)[:2], 110), 9, (255, 240, 206), .75) for f_ in posts]; pic.alpha_composite(k.out())
    return t, pic, in_front(t, g, night, random.Random(9), hats="straw"), g


def talladega(night=False, fall=False):
    """Bigger and greener than Daytona: the long tri-oval with yellow at either end of the grass, the garages' white roofs, campers as far as you can see, and the hills behind"""
    t = High("talladega", 77.5, 200, (33, 2), .52, (8, 472, 186, 272), sf=1000); A = t.A; r = random.Random(8); h = t.horizon
    leaf = ((62, 108, 58), (84, 128, 62), (104, 140, 66), (176, 142, 62), (190, 112, 52), (156, 84, 48)) if fall else ((44, 100, 54), (62, 122, 60), (84, 142, 70))
    g = dict(verge=(126, 160, 88), back=(122, 154, 88), asph=(100, 102, 108), grooves=[(.12, .64, (84, 86, 93))], apron=(148, 150, 154), infield=(116, 164, 78), wall=(238, 239, 242), walltop=(252, 252, 252), lines=((.03, YEL, .9), (.965, (240, 240, 238), .4)))
    k = K(); sky(k, *SKYS, h); pic = k.out(); pic.alpha_composite(clouds(round(184-h))); k = K()
    ridge(k, h+1, 13, (150, 172, 198), 4); ridge(k, h+2, 8.5, (122, 150, 164), 9, rough=.8); ridge(k, h+3, 5, (120, 142, 128), 12, rough=1.2); k.poly([(-2, h+2), (482, h+2), (482, 322), (-2, 322)], (146, 178, 108))
    for y0, y1, x0, x1, q in ((9000, 13000, -26000, 26000, (158, 188, 120)), (6400, 8200, -9000, 2500, (184, 188, 124)), (5000, 6000, -26000, 26000, (152, 184, 106)), (3700, 4500, 1500, 9000, (178, 182, 114))): k.poly([t.V(x0, y0), t.V(x1, y0), t.V(x1, y1), t.V(x0, y1)], q)
    for y0, y1, gp, bg in ((8200, 9000, 300, 2.1), (6000, 6500, 240, 1.8), (4550, 4900, 190, 1.6)): t.trees(k, [t.unview(x+t.mid[0], y+t.mid[1]) for x, y in ((-15000, y0), (15000, y0), (15000, y1), (-15000, y1))], r, gap=gp, cols=leaf, tall=(52, 84), big=bg, full=.8)
    for a_, b_, w in (((975, 598), (1146, 382), 120), ((945, 585), (1110, 280), 90), ((905, 250), (1030, 470), 80)): t.path(k, [A(*a_), A(*b_)], (184, 186, 188), w)                               # the town's airport, right behind the backstretch
    t.block(k, [A(1030, 330), A(1078, 296), A(1084, 308), A(1036, 342)], 60, (240, 242, 246), (180, 188, 200)); t.block(k, [A(895, 170), A(935, 160), A(938, 205), A(900, 215)], 50, (242, 244, 248), (184, 192, 204)); t.block(k, [A(1070, 330), A(1085, 322), A(1088, 330), A(1074, 340)], 45, (206, 70, 60), (150, 60, 56))
    for q, gp, f in (([A(1000, 640), A(1146, 520), A(1146, 700), A(960, 860), A(930, 760)], 330, .9), ([A(990, 20), A(1140, 0), A(1130, 120), A(1000, 100)], 330, .8), ([A(890, 480), A(925, 470), A(915, 640), A(890, 620)], 170, 1.), ([A(820, 760), A(900, 700), A(940, 770), A(860, 860)], 210, .9)): t.trees(k, q, r, gap=gp*.55, cols=leaf, tall=(52, 84), big=1.5, full=f)
    from scene import dress; s = dress(t, k, g, r, night=night); s.camp([A(700, 10), A(850, 5), A(850, 75), A(700, 90)], [A(870, 60), A(900, 40), A(1000, 130), A(900, 150)], [A(900, 540), A(980, 600), A(930, 700), A(900, 650)])
    t.lot(k, [A(790, 165), A(850, 172), A(858, 215), A(815, 232)], r, gap=(26, 60), ground=(186, 188, 190)); t.lot(k, [A(815, 262), A(845, 262), A(858, 300), A(826, 300)], r, gap=(26, 60), ground=(186, 188, 190)); haze(k, t); pylon(k)
    s.corners(deep=.46); s.boards(); t.surface(k, g); e = t.flat(-t.width/2-26); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip(); s.inside = True
    pave, dirt = (170, 171, 172), (206, 190, 150)
    for a, b, w in (((752, 285), (740, 705), 58), ((773, 290), (812, 530), 60), ((752, 575), (835, 515), 40)): t.path(k, [A(*a), A(*b)], (190, 189, 180), w)                 # the old airfield's runways
    for q in ([A(566, 310), A(628, 303), A(634, 432), A(690, 446), A(712, 470), A(694, 575), A(655, 590), A(585, 550), A(560, 440)],): s.pave(q, pave)
    for q in ([(632, 180), (742, 192)], [(640, 240), (738, 250)], [(690, 185), (680, 290)], [(760, 640), (850, 560)], [(690, 655), (850, 660)], [(715, 340), (735, 420)], [(700, 610), (790, 700)]): s.road([A(*p) for p in q], 26, dirt)
    lots = (([A(628, 172), A(690, 158), A(748, 182), A(742, 296), A(690, 292), A(630, 262)], (60, 64)), ([A(708, 330), A(738, 322), A(738, 430), A(712, 425)], (62, 66)), ([A(766, 600), A(820, 545), A(852, 560), A(856, 640), A(820, 690), A(760, 702)], (62, 66)), ([A(658, 648), A(735, 612), A(735, 698), A(700, 690)], (62, 66)), ([A(760, 320), A(772, 312), A(800, 520), A(764, 565)], (66, 72)), ([A(645, 318), A(700, 312), A(700, 425), A(652, 425)], (60, 64)), ([A(782, 330), A(806, 420), A(826, 500), A(818, 505)], (70, 74)))
    s.camp(*[q for q, _ in lots])
    haulers(k, t, (A(604, 312), A(612, 428)), r, 16, long=80, wide=16, big=1.0, gap=1.2); haulers(k, t, (A(672, 460), A(684, 560)), r, 14, long=80, wide=16, big=1.0, gap=1.2)
    for q, a in (([A(700, 452), A(712, 452), A(708, 560), A(696, 560)], 22), ([A(606, 520), A(630, 514), A(634, 540), A(612, 546)], 30), ([A(566, 326), A(577, 326), A(578, 392), A(567, 392)], 26), ([A(584, 430), A(596, 428), A(600, 470), A(588, 474)], 24)): garage(t, k, q, a, r, roof=(246, 247, 249), wall=(206, 210, 218))
    tents(t, k, [A(584, 480), A(602, 478), A(606, 512), A(590, 514)], r, gap=60)
    t.pits(k, r, boxes=40, a=.12, b=.88)
    for i in range(-50, 50): u0 = i*36.; v = [t.deep(u0+d) for d in (0, 18, 36)]; k.poly([t.P(*ground(t, u0+d, 0)) for d in (0, 18, 36)]+[t.P(*ground(t, u0+d, q)) for d, q in ((36, v[2]), (18, v[1]), (0, v[0]))], (124, 176, 84) if i % 2 else (112, 164, 76))
    u0, u1 = t.grass_ends(-1000)
    for a, b in ((u0, u0+.15*(u1-u0)), (u1-.15*(u1-u0), u1)):                                                                       # the yellow at either end of the grass
        us = [a+(b-a)*i/6 for i in range(7)]; k.poly([t.P(*ground(t, u, 1)) for u in us]+[t.P(*ground(t, u, max(2, t.deep(u)-1))) for u in us[::-1]], (250, 206, 40))
    d = t.deep((u0+u1)/2); t.words(k, "TALLADEGA", (u0+u1)/2, d*.14, d*.84, 880, (250, 250, 246))
    s.trucks_out((.205, "ambulance"), (.225, "tow"), (.775, "fire"), (.795, "dryer"), (.50, "tow")); s.inhabit()
    c.restore(); t.lines(k, g); t.wall(k, g, False)
    for f_ in (.16, .24, .32, .40, .50, .60, .68, .76, .84): x, y, *_ = t.at(f_, t.width/2+60); pole(k, t, x, y, 90, w=.45)
    pic.alpha_composite(k.out()); s.pic = pic; s.carts(); return t, pic, in_front(t, g, night, random.Random(4), h=20, fence=60, stand=dict(tall=40, big=.62)), g


def bowl(k, t, foot, rows, rise, deep, r, dark=0., haze=None, struct=(150, 154, 166), h0=10., dots=3.6, least=1.25, aisle=52., lo=-.55, cols=None, fill=.95):
    """a deck of seats going round the far side and both ends, seen from across the track: foot feet out from the wall, going up `rise` feet over `deep`. Returns its top edge on the screen, left to right"""
    cols = cols or ((206, 40, 46), (34, 66, 160), (246, 246, 244), (246, 246, 244), (28, 28, 34), (250, 200, 40), (40, 134, 70), (240, 124, 32), (126, 188, 226), (112, 62, 150), (236, 128, 168)); tone = lambda c, a=1.: mix(mix(c, haze[0], haze[1]) if haze else c, (10, 12, 26), dark*a)
    ids = [i for i in range(0, N, 3) if t.away(*t.pts[i], t.out[i]) > lo]; ids.sort(key=lambda i: t.P(*(t.pts[i]+t.out[i]*(t.width/2+foot)))[0]); spot = lambda i, d: t.pts[i]+t.out[i]*(t.width/2+foot+d); P = lambda i, v: t.P(*spot(i, deep*v), h0+rise*v)
    low, top = [P(i, 0) for i in ids], [P(i, 1) for i in ids]; k.poly(low+top[::-1], tone(struct)); base = [t.P(*spot(i, 0)) for i in ids]; k.poly(base+low[::-1], tone((214, 216, 222)))
    run = [0]+list(np.cumsum([math.dist(spot(a, 0), spot(b, 0)) for a, b in zip(ids, ids[1:])]))
    for j in range(rows-1, -1, -1):
        v = (j+.5)/rows; ln = [P(i, v) for i in ids]; d = [0]+list(np.cumsum([math.dist(p, q) for p, q in zip(ln, ln[1:])])); x = r.random()*2
        while x < d[-1]:
            u = float(np.interp(x, d, range(len(ln)))); a = int(min(u, len(ln)-2)); e = u-a; px, py = ln[a][0]+(ln[a+1][0]-ln[a][0])*e, ln[a][1]+(ln[a+1][1]-ln[a][1])*e; z = t.scale(*spot(ids[a], deep*v)); s_ = max(least, dots*z); w = float(np.interp(u, range(len(run)), run)) % aisle
            if 3 < w < aisle-3 and r.random() < fill:
                shirt, face, q = r.choice(cols), r.choice(SKIN), r.uniform(.75, 1.1); CROWD["seats"].append((px-s_*.5, py-s_*1.35, px+s_*.5, py+s_*.5, None))
                if CROWD["in"]: k.rr(px-s_*.42, py-s_*.55, s_*.84, s_, s_*.3, tone(shirt, q)); k.el(px, py-s_*.95, s_*.36, s_*.38, tone(face, q))
            x += s_*1.12
    return top


def bristol(night=False):
    """Down in the bowl: people all the way round and up to the suites on the rim, concrete, high banks, black pit road, and the haulers packed into the middle"""
    t = High("bristol", 60.5, 74, (28, 8), .56, (10, 470, 188, 272), smooth=3, front=4.); r = random.Random(11); h = t.horizon; dk = .50 if night else 0.; air = None if night else ((206, 220, 238), .34)
    g = dict(verge=(120, 122, 130), back=(150, 152, 158), asph=(198, 194, 186), grooves=[(.08, .50, (154, 151, 146)), (.60, .86, (176, 172, 165))], apron=(50, 52, 60), infield=(206, 203, 196), wall=(240, 240, 242), walltop=(214, 40, 46), curb=(246, 246, 244), lines=((.03, WHT, .7), (.97, (240, 240, 238), .4)))
    k = K(); pic = None
    if night: heaven = dark_sky(K(), h, random.Random(33))
    else: sky(k, *SKYS, h); pic = k.out(); pic.alpha_composite(clouds(round(190-h))); k = K()
    ridge(k, h-4, 12, (22, 26, 44) if night else (146, 172, 176), 6); ridge(k, h, 8, (18, 22, 36) if night else (124, 158, 136), 16); k.poly([(-2, h), (482, h), (482, 322), (-2, 322)], (20, 24, 38) if night else (132, 166, 122))
    not night and haze(k, t, 14, .5)
    rim = bowl(k, t, 122, 13, 74, 84, random.Random(41), dark=dk*.92, haze=air, struct=(140, 140, 150), h0=74, least=1.3)
    suite, glass = ((232, 234, 239), (112, 130, 156)) if not night else ((112, 118, 138), (250, 226, 170)); up = lambda q, d: [(x, y-d*max(.55, min(1.7, (y-h+64)/40+.6))) for x, y in q]
    k.poly(rim+up(rim, 7.5)[::-1], suite); k.line(up(rim, 3.6), glass, 1.6, .9); k.line(up(rim, 7.5), (252, 252, 252) if not night else (170, 176, 198), .8)
    lamps, feet = up(rim, 11.5)[4::9], up(rim, 7.5)[4::9]; [k.line([p, q], (150, 154, 166) if not night else (90, 96, 114), .55) for p, q in zip(lamps, feet)]; [k.rr(x-2.2, y-1.3, 4.4, 2.1, .4, (246, 246, 240)) for x, y in lamps]
    bowl(k, t, 14, 15, 60, 96, random.Random(42), dark=dk*.72, haze=air, struct=(150, 134, 134), least=1.35); pylon(k)
    t.surface(k, g, inner=36, wall_h=14); e = t.flat(-t.width/2-36); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()
    q = [t.unview(a+t.mid[0], b+t.mid[1]) for a, b in ((-330, -78), (330, -78), (372, 0), (330, 78), (-330, 78), (-372, 0))]; Vv = lambda a, b: t.unview(a+t.mid[0], b+t.mid[1]); t.poly(k, q, (66, 69, 79))
    for a, b in ((-300, 300),): [t.path(k, [Vv(a, y), Vv(b, y)], (236, 206, 90), 1.2, least=.25) for y in (-66, -22, 22, 66)]
    haulers(k, t, (Vv(-292, 44), Vv(292, 44)), r, 21, long=62, big=1., gap=1.16); haulers(k, t, (Vv(-306, -34), Vv(306, -34)), r, 22, long=62, big=1., gap=1.16)
    def boxes(y, big=1.):
        for i, x in enumerate(np.linspace(-318, 318, 22)):
            p = Vv(x, y); z = t.scale(*p)*big; px, py = t.P(*p); q_ = CARS[(i*5+int(abs(y))) % len(CARS)]; w, h_ = max(2.4, 13*z), max(1.8, 8*z); k.rr(px-w/2, py-h_, w, h_, .4, (62, 66, 78), (24, 26, 32), .3); k.poly([(px-w*.66, py-h_-max(1., 3.6*z)), (px+w*.66, py-h_-max(1., 3.6*z)), (px+w*.58, py-h_+.2), (px-w*.58, py-h_+.2)], q_, mix(q_, (20, 20, 26), .45), .3)
            for d in (-13, 12, 17): k.rr(px+d*z, py-max(1.8, 6.6*z), max(.8, 2.6*z), max(1.5, 5.6*z), .3, q_); k.el(px+d*z+max(.4, 1.3*z), py-max(2.1, 7.6*z), max(.4, 1.3*z), None, r.choice(SKIN))
    boxes(104)
    for x0, x1, roof in ((-404, -336, (238, 240, 244)), (338, 408, (206, 60, 52))): t.block(k, [Vv(x0, -36), Vv(x1, -36), Vv(x1, 34), Vv(x0, 34)], 24, roof, (184, 190, 202), line=(130, 136, 150))
    boxes(-116); from scene import dress, stood; s = dress(t, k, g, r, night=night); s.inside = True; s.inner = 36; s.stuffed = None; s.life(40); s.roads = [([Vv(-330, y), Vv(330, y)], 20, (66, 69, 79)) for y in (-70, 4, 74)]; c.restore()
    t.words(k, "BRISTOL", 0, 5, 31, 330, (250, 250, 248), inner=0.); t.lines(k, g, inner=36); t.wall(k, g, False, h=9, fence=18)
    pic_ = k.out(); s.pic = pic_; s.carts()
    def colossus(k, dark=False):
        """hung from the rim on cables: four screens and a ring under them. (The radio puts whoever's leading on the one that faces us)"""
        x, y, w, h = 240, 190, 34, 17; edge, ring = ((44, 48, 60), (206, 210, 220)) if not dark else ((22, 25, 36), (110, 116, 136)); far = min(q[1] for q in rim)
        [k.line([(x+d*w*.55, y+(3 if j else 1)), (240+d*e, f_)], (96, 102, 118) if not dark else (64, 70, 90), .55) for d in (-1, 1) for j, (e, f_) in enumerate(((236, 163), (122, 146)))]
        for d in (-1, 1): k.poly([(x+d*w/2, y), (x+d*(w/2+7), y-2.2), (x+d*(w/2+7), y+h-4.), (x+d*w/2, y+h)], mix((36, 74, 160), (10, 12, 26), .35 if not dark else .5), edge, .7)
        k.poly([(x-w/2, y), (x-w/2-7, y-2.2), (x+w/2+7, y-2.2), (x+w/2, y)], edge); k.rr(x-w/2-.8, y-.8, w+1.6, h+1.6, .5, edge); k.rr(x-w/2, y, w, h, .2, (34, 70, 160)); k.poly([(x-w/2-1, y+h+1), (x+w/2+1, y+h+1), (x+w/2-4, y+h+4.4), (x-w/2+4, y+h+4.4)], ring, edge, .4); [k.rr(x-w/2+3+i*4.6, y+h+1.8, 3., 1.5, .2, (250, 206, 60) if i % 2 else (206, 40, 46)) for i in range(6)]
    t.__dict__.setdefault("ways", {})["screens"] = [(223, 190, 34, 17, 1)]
    if night:
        a = np.asarray(pic_).astype(np.float32); from PIL import ImageDraw; m = Image.new("L", (960, 640), 0); ImageDraw.Draw(m).polygon([(x*2, y*2) for x, y in t.edge(t.width/2)], fill=255); m = np.asarray(m.filter(ImageFilter.GaussianBlur(5)), np.float32)[..., None]/255; a[..., :3] = a[..., :3]*(np.array([.74, .76, .92])*(1-m)+np.array([.97, .96, .94])*m); pic_ = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA"); heaven.alpha_composite(pic_); pic = heaven
        k = K(); [k.glow(x, y, 9, (255, 242, 212), .62) for x, y in lamps if x > PYLON[2]+5]; pic.alpha_composite(k.out())
    else: pic.alpha_composite(pic_)
    k = K(); night and k.glow(240, 198, 46, (150, 190, 255), .30, ry=22); colossus(k, night); up = k.out(); pic.alpha_composite(up); front = in_front(t, g, night, random.Random(6), h=7, fence=16, stand=dict(tall=9, big=.70)); front.paste(Image.alpha_composite(up, front), (0, 0)); t.pit_at = .68, .30, -t.width/2-18; return t, pic, front, g


def part_bowl(k, t, a, b, foot, rows, rise, deep, r, **kw):
    """a stand along part of the way round (a to b), the same as bowl()"""
    keep = t.out.copy(), t.pts.copy(); f = (np.arange(N)/N); hide = ~((f >= a) & (f <= b)); t.out = t.out.copy(); away = t.away
    try: t.away = lambda x, y, v: -9. if hide[int(np.argmin(np.hypot(*(t.pts-np.array([x, y])).T)))] else away(x, y, v); return bowl(k, t, foot, rows, rise, deep, r, **kw)
    finally: del t.away; t.out, t.pts = keep


FALL = ((70, 112, 56), (118, 136, 58), (206, 164, 54), (222, 124, 44), (188, 72, 44), (232, 178, 62), (92, 122, 60)); GREEN = ((46, 104, 54), (62, 126, 60), (86, 146, 70))
def straighten(q, near, far, half=390):
    """the two long sides dead straight: near and far are how far from the middle they run"""
    out = []; mid = ((min(a for a, _ in q)+max(a for a, _ in q))/2, (min(b for _, b in q)+max(b for _, b in q))/2)
    for i, (a, b) in enumerate(q):
        a, b = a-mid[0], b-mid[1]
        if abs(a) < half and abs(b) > .7*max(abs(near), abs(far)): b = near if b < 0 else far
        out.append((a+mid[0], b+mid[1]))
    return out


def hotdogs(s, at, big):
    """the best thing about Martinsville: a stand with one on its roof, and the line for it"""
    from scene import stood
    t, k, r = s.t, s.k, s.r; x, y = t.P(*at); z = t.scale(*at)*big; w, h = 40*z, 17*z; k.rr(x-w/2, y-h, w, h, .4, (246, 246, 242), (120, 60, 60), .4); k.rr(x-w*.40, y-h*.66, w*.80, h*.36, .2, (62, 66, 82)); n = 8; [k.poly([(x-w*.5+w*i/n, y-h), (x-w*.5+w*(i+1)/n, y-h), (x-w*.54+w*1.08*(i+1)/n, y-h*.66), (x-w*.54+w*1.08*i/n, y-h*.66)], (214, 40, 46) if i % 2 else (250, 250, 250)) for i in range(n)]
    k.rr(x-w*.40, y-h-10.4*z, w*.80, 10*z, 4.6*z, (232, 176, 98), (150, 96, 48), .4); k.rr(x-w*.47, y-h-13*z, w*.94, 7.4*z, 3.7*z, (226, 62, 70), (150, 30, 40), .4); k.line([(x-w*.40+w*.80*i/12, y-h-(10.8 if i % 2 else 8.4)*z) for i in range(13)], (250, 216, 60), max(.6, 1.6*z)); [stood(k, r, x+w*.10+i*7.5*z, y+(1.5+i % 2*1.5)*z, 11*z, 1, 1.) for i in range(9)]


def martinsville(night=False, fall=True):
    """The paper clip: two drag strips and two hairpins with concrete in them, trucks parked down the middle, the railroad behind the backstretch and the hills in color"""
    t = High("martinsville", 112.2, 66, (12, 0), .44, (8, 472, 194, 272), smooth=3, front=2., fix=lambda q: straighten(q, -182, 190)); A = t.A; r = random.Random(3); h = t.horizon; leaf = FALL if fall else GREEN; Vv = lambda a, b: t.unview(a+t.mid[0], b+t.mid[1])
    g = dict(verge=(116, 158, 84), back=(140, 144, 150), asph=(118, 120, 127), grooves=[(.10, .56, (100, 102, 110))], apron=(150, 151, 156), infield=(74, 77, 86), wall=(241, 241, 243), walltop=(252, 252, 252), curb=(246, 246, 244), lines=((.03, WHT, .7), (.97, (240, 240, 238), .4)))
    k = K(); heaven = dark_sky(K(), h, random.Random(32)) if night else None; sky(k, *SKYS, h); pic = k.out(); pic.alpha_composite(clouds(round(190-h))); pic = Image.new("RGBA", pic.size, (0, 0, 0, 0)) if night else pic; k = K()
    ridge(k, h+1, 15, (150, 172, 192), 7); ridge(k, h+2, 11, (134, 150, 140) if not fall else (158, 142, 122), 2); k.poly([(-2, h), (482, h), (482, 322), (-2, 322)], (138, 172, 92))
    wood = lambda q, gp, f=1., tall=(44, 72), big=1.: t.trees(k, q, r, gap=gp, cols=leaf, tall=tall, big=big, full=f)
    wood([Vv(-9000, 2500), Vv(9000, 2500), Vv(9000, 3600), Vv(-9000, 3600)], 120, tall=(70, 120), big=1.35); wood([Vv(-5200, 1500), Vv(5200, 1500), Vv(5200, 2100), Vv(-5200, 2100)], 74, tall=(54, 84), big=1.1)
    from scene import dress; s = dress(t, k, g, r, night=night); s.camp([Vv(-1350, 1000), Vv(150, 960), Vv(300, 1360), Vv(-1500, 1440)], [Vv(-820, 640), Vv(300, 600), Vv(330, 860), Vv(-900, 900)], big=2.9)
    haze(k, t, 26, .42); wood([Vv(-3200, 420), Vv(-1100, 560), Vv(-1100, 900), Vv(-3200, 900)], 60); wood([Vv(900, 520), Vv(3200, 380), Vv(3200, 900), Vv(900, 900)], 60)
    rail = [A(1040, 0), A(1012, 38), A(985, 82), A(955, 138), A(925, 192), A(902, 240), A(880, 292), A(855, 345), A(830, 400), A(811, 450), A(796, 500), A(785, 550), A(779, 600), A(782, 660), A(792, 720), A(808, 790), A(830, 864)]; t.__dict__.setdefault("ways", {})["rail"] = sorted(rail, key=lambda q: t.P(*q)[0]); t.path(k, rail, (164, 152, 134), 40, least=1.6); t.path(k, rail, (96, 88, 82), 15, least=.7)
    t.poly(k, [A(818, 250), A(846, 256), A(773, 446), A(745, 435)], (66, 69, 78)); haulers(k, t, (A(832, 262), A(764, 432)), r, 26, long=52, big=1.05, gap=1.2)
    pylon(k)
    part_bowl(k, t, .20, .335, 12, 13, 56, 84, random.Random(51), dots=3.4, least=1.4, aisle=40.); part_bowl(k, t, .665, .80, 12, 13, 56, 84, random.Random(52), dots=3.4, least=1.4, aisle=40.); part_bowl(k, t, .40, .53, 10, 4, 16, 24, random.Random(53), dots=3.4, least=1.35, aisle=40.)
    t.surface(k, g, inner=34, wall_h=12); b = t.bend/np.percentile(t.bend, 90)                                                      # the concrete in the turns
    for i in range(0, N, 2):
        v = min(1., max(0., (b[i]-.35)/.3))
        if v > .05: j = i+2.4; p = lambda e, o: t.P(*t.at(e/N, -t.width/2+t.width*o)[:3]); k.poly([p(i, .0), p(j, .0), p(j, .60*v), p(i, .60*v)], (214, 209, 198)); k.poly([p(i, .12), p(j, .12), p(j, .40*v), p(i, .40*v)], (188, 183, 174)) if v > .4 else None
    e = t.flat(-t.width/2-34); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()
    for y in (-52, 48): t.path(k, [Vv(-400, y), Vv(400, y)], (240, 210, 90), 1.2, least=.25)
    t.block(k, [Vv(-300, 40), Vv(330, 40), Vv(330, 62), Vv(-300, 62)], 13, (206, 210, 218), (150, 156, 168), line=(120, 126, 140))                                                   # the long garage down the back
    haulers(k, t, (Vv(-388, 14), Vv(-66, 14)), r, 14, long=44, big=.9, gap=1.18); haulers(k, t, (Vv(66, 14), Vv(388, 14)), r, 14, long=44, big=.9, gap=1.18); t.block(k, [Vv(-46, -8), Vv(48, -8), Vv(48, 34), Vv(-46, 34)], 34, (240, 242, 246), (164, 172, 188), line=(130, 136, 150)); w_ = Vv(1, -8); x0, y0 = t.P(*w_, 8); x1, _ = t.P(*Vv(40, -8), 8); z = t.scale(*w_); [k.rr(x0+(i-2)*9*z*1.7, y0-11*z, 9*z, 8*z, .3, (92, 112, 142)) for i in range(5)]
    for i, x in enumerate(np.linspace(-372, 372, 26)):
        p_ = Vv(x, -56); z = t.scale(*p_); px, py = t.P(*p_); q_ = CARS[i*5 % len(CARS)]; w, h_ = 13*z, 8*z; k.rr(px-w/2, py-h_, w, h_, .4, (62, 66, 78), (24, 26, 32), .3); k.poly([(px-w*.66, py-h_-3.6*z), (px+w*.66, py-h_-3.6*z), (px+w*.58, py-h_+.2), (px-w*.58, py-h_+.2)], q_, mix(q_, (20, 20, 26), .45), .3)
        for d in (-13, 12, 17): k.rr(px+d*z, py-6.6*z, 2.6*z, 5.6*z, .3, q_); k.el(px+d*z+1.3*z, py-7.6*z, 1.3*z, None, r.choice(SKIN))
    s.inside = True; s.inner = 34; s.stuffed = None; hotdogs(s, Vv(205, -66), 1.); hotdogs(s, Vv(-250, -66), 1.); s.pave([Vv(-150, -92), Vv(150, -92), Vv(150, -66), Vv(-150, -66)], (74, 77, 86), .5); s.life(56); s.roads = [([Vv(-400, y), Vv(400, y)], 20, (74, 77, 86)) for y in (-26, 78)]; c.restore(); t.lines(k, g, inner=34); t.wall(k, g, False, h=9, fence=16)
    masts = (.24, .31, .42, .50, .58, .69, .77); [pole(k, t, *(t.at(f_, t.width/2+118)[:2]), 84) for f_ in masts]; pic.alpha_composite(k.out()); s.pic = pic; s.carts()
    if night: pic = lights(t, pic, inner=34., near=.52, infield=.72); heaven.alpha_composite(pic); pic = heaven; k = K(); s.lamps(k); [k.glow(*t.P(*t.at(f_, t.width/2+118)[:2], 84), 12, (255, 240, 206), .8) for f_ in masts]; pic.alpha_composite(k.out())
    t.pit_at = .534, .428, -t.width/2-17; return t, pic, in_front(t, g, night, random.Random(12), h=7, fence=16, stand=dict(tall=9, big=.70), hats="wool"), g


def watkins_glen(night=False, fall=False):
    """The road course from the air, over the hill by the front straight, looking east: The 90, up through the Esses, the bus stop, the carousel and back, with its blue rails, in the woods and hills"""
    t = Track("watkins_glen", 94, .5, 92, (2, 2), smooth=5, fit=(8, 472, 185, 271)); A = t.A; line = A(642, 170); i = int(np.argmin(np.hypot(*(t.pts-np.array(line)).T))); t.pts, t.tan, t.out, t.bank, t.bend = (np.roll(v, -i, 0) for v in (t.pts, t.tan, t.out, t.bank, t.bend)); r = random.Random(7)
    leaf = ((46, 104, 56), (58, 118, 60), (76, 134, 66), (98, 148, 74), (52, 110, 74))
    g = dict(verge=(112, 168, 84), back=(112, 168, 84), asph=(92, 95, 104), grooves=[(.30, .70, (78, 81, 90))], apron=(92, 95, 104), infield=(112, 172, 82), wall=(104, 172, 222), walltop=(150, 204, 240), curb=(112, 172, 82), lines=((.02, WHT, .5), (.98, WHT, .5)))
    k = K(); h = t.horizon; sky(k, *SKYS, h); pic = k.out(); pic.alpha_composite(clouds(round(186-h))); k = K(); Vv = lambda a, b: t.unview(a+t.mid[0], b+t.mid[1])
    ridge(k, h+1, 13, (150, 174, 194), 21); ridge(k, h+2, 8, (116, 154, 146), 14); ridge(k, h+3.5, 4.5, (84, 134, 88), 5); k.poly([(-2, h+3), (482, h+3), (482, 322), (-2, 322)], (126, 174, 92))
    for j, (a, b, x0, x1, c) in enumerate(((9000, 12000, -26000, 26000, (146, 186, 100)), (6600, 7800, -9000, 2000, (190, 188, 112)), (4700, 5600, -1500, 9000, (156, 190, 102)), (3300, 4000, -8000, -2200, (186, 184, 108)), (2500, 3100, 1500, 6000, (150, 188, 98)))): k.poly([t.V(x0, a), t.V(x1, a), t.V(x1, b), t.V(x0, b)], c)
    wood = lambda q, gp=110, f=1., big=1.25: t.trees(k, q, r, gap=gp, cols=leaf, tall=(52, 84), big=big, full=f)
    for y0, y1, gp in ((7800, 8900, 330), (5700, 6500, 260), (4100, 4600, 200)): wood([Vv(-14000, y0), Vv(14000, y0), Vv(14000, y1), Vv(-14000, y1)], gp, .85, 1.7)
    wood([Vv(-5200, 1750), Vv(-1500, 1850), Vv(-1500, 3100), Vv(-6200, 3100)], 150); wood([Vv(700, 1900), Vv(2300, 1850), Vv(2700, 2450), Vv(700, 2450)], 140); wood([Vv(2700, 1500), Vv(5600, 1500), Vv(6000, 3000), Vv(3100, 2900)], 160)
    for x, y in ((970, 216), (973, 231)): p = A(x, y); w = 38; t.block(k, [(p[0]+w*math.cos(a), p[1]+w*math.sin(a)) for a in [i*math.pi/5 for i in range(10)]], 62, (206, 230, 246), (120, 178, 220))                   # the two water tanks
    wood([A(735, 575), A(765, 580), A(830, 665), A(870, 690), A(880, 800), A(740, 780), A(728, 700)], 66); wood([A(930, 330), A(1000, 330), A(1010, 580), A(945, 580)], 90); wood([A(560, 600), A(640, 560), A(650, 760), A(560, 780)], 110)
    for q in t.m["roads"]: q = [tuple(p) for p in q]; t.path(k, q, (226, 230, 226), 66); t.path(k, q, (112, 115, 123), 52)
    wood([A(690, 500), A(780, 522), A(764, 540), A(716, 540)], 70, 1.); wood([A(668, 500), A(712, 520), A(712, 720), A(676, 720)], 150, .45)
    from scene import dress; s = dress(t, k, g, r); s.camp([A(600, 345), A(622, 345), A(630, 430), A(600, 430)], [A(662, 352), A(752, 356), A(770, 440), A(704, 420)], [A(870, 690), A(930, 690), A(945, 800), A(910, 810)])
    for p in ((880, 60), (905, 90), (940, 130), (955, 170)): wood([A(p[0], p[1]), A(p[0]+26, p[1]), A(p[0]+26, p[1]+26), A(p[0], p[1]+26)], 80)
    haze(k, t); pylon(k)
    t.surface(k, g, inner=5, wall_h=4); e = t.flat(-t.width/2-5, step=1); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip(); s.inside = True; s.inner = 5
    pave = (92, 95, 104); t.poly(k, [A(680, 76), A(740, 76), A(744, 214), A(680, 212)], pave); t.poly(k, [A(660, 220), A(748, 214), A(750, 278), A(676, 282)], pave); t.poly(k, [A(645, 288), A(748, 284), A(772, 312), A(700, 318), A(648, 318)], (158, 161, 164))
    t.poly(k, [A(694, 316), A(745, 313), A(768, 332), A(740, 340), A(690, 336)], (216, 202, 162)); s.road([A(747, 30), A(748, 215)], 34, (176, 178, 180)); s.road([A(630, 292), A(915, 272)], 38, (176, 178, 180))
    for q in ([A(790, 120), A(816, 116), A(826, 150), A(798, 150)], [A(845, 215), A(888, 222), A(902, 264), A(850, 266)], [A(860, 285), A(902, 285), A(904, 430), A(866, 430)], [A(808, 420), A(862, 430), A(868, 600), A(836, 590)], [A(866, 600), A(896, 580), A(896, 640), A(866, 648)], [A(752, 100), A(780, 100), A(784, 145), A(752, 145)]): s.camp(q)
    wood([A(836, 236), A(850, 236), A(856, 410), A(842, 410)], 62, 1.); wood([A(812, 60), A(850, 92), A(858, 150), A(840, 142), A(822, 92)], 66, 1.); wood([A(766, 60), A(800, 60), A(806, 90), A(770, 92)], 66, 1.)
    t.poly(k, [A(890, 518), A(916, 514), A(922, 592), A(898, 590)], (150, 153, 158))
    for n, col in enumerate(((44, 104, 190), (246, 246, 244), (208, 40, 46))): t.poly(k, [A(894, 526+n*12), A(912, 524+n*12), A(913, 533+n*12), A(895, 535+n*12)], col)                    # the painted runoff at the bus stop
    haulers(k, t, (A(698, 86), A(700, 205)), r, 15, long=86, wide=16, big=1.6, gap=1.2); haulers(k, t, (A(725, 86), A(727, 205)), r, 15, long=86, wide=16, big=1.6, gap=1.2)
    for q, a in (([A(666, 232), A(676, 229), A(708, 262), A(699, 271)], 34), ([A(818, 160), A(826, 157), A(838, 180), A(831, 184)], 28), ([A(757, 184), A(774, 184), A(774, 198), A(757, 198)], 30), ([A(768, 318), A(778, 330), A(790, 354), A(778, 356)], 34)): t.block(k, q, a*1.5, (244, 246, 248), (166, 180, 198))
    pit = [tuple(p) for p in t.m["pit"]]; t.path(k, pit, (150, 153, 158), 46); n = 34; f0, f1 = A(655, 96), A(650, 236); crew(k, t, [q for q in [(f0[0]+(f1[0]-f0[0])*i/(n-1), f0[1]+(f1[1]-f0[1])*i/(n-1)) for i in range(n)] if not 176 < t.P(*q)[0] < 300], r); s.inhabit(60); c.restore(); t.lines(k, g, inner=5)
    for o in (t.width/2+20, -t.width/2-20): q = t.flat(o, step=1); k.line(q+[q[0]], (236, 240, 244), 1.5); k.line([(x, y-.5) for x, y in q+[q[0]]], (84, 158, 214), 1.)                              # the sky-blue rails
    from scene import bleachers; S = lambda *q: [s.spot(*p) for p in q]; lawn = [(112, 168, 84), (126, 174, 92)]
    s.camp(S((70, 196), (180, 178), (250, 172), (250, 166), (70, 170)), big=2.7); s.fill(S((352, 236), (482, 246), (482, 268), (346, 268)), grass=lawn, tall=17, mix_=(.75, .15, .10)); s.fill(S((372, 200), (482, 212), (482, 236), (372, 232)), grass=lawn, tall=17, mix_=(.8, .1, .1))
    s.banks(S((0, 262), (0, 226), (118, 196), (250, 172), (262, 178), (120, 208), (30, 246)), S((60, 262), (330, 258), (346, 270), (40, 271)), grass=lawn); bleachers(k, r, 66, 217, 122, 200, 4, 1.7, 2.4, (120, 150, 180)); [wood(S((x, y), (x+w, y+2), (x+w, y-6), (x, y-7)), 80, 1., 1.4) for x, y, w in ((66, 186, 40), (118, 176, 34), (410, 264, 60), (376, 208, 30), (440, 214, 42))]
    pic.alpha_composite(k.out()); s.pic = pic; s.carts(); return t, pic, hillside(t, random.Random(31)), g


def hillside(t, r, top=278, grass=(104, 160, 78), rail=(84, 158, 214), hats=None):
    """what's in front of the cars where there's no grandstand: a fence, and everybody on the grass bank behind it"""
    f = K(); arc = lambda x: top+7*((x-240)/240)**2*-1+3; pts = [(x, arc(x)) for x in range(-6, 488, 6)]; f.poly(pts+[(488, 324), (-8, 324)], grass)
    for j in range(5): f.line([(x, y+9+j*8.5) for x, y in pts], mix(grass, (255, 255, 230) if j % 2 else (40, 80, 50), .10), 3.4, .7)
    f.line([(x, y-6.5) for x, y in pts], (206, 214, 222), .5, .8); [f.line([(x, arc(x)-6.5), (x, arc(x)+.5)], (190, 198, 208), .55, .9) for x in range(-2, 486, 11)]; f.line([(x, y-1.4) for x, y in pts], (240, 243, 247), 2.4); f.line([(x, y-1.4) for x, y in pts], rail, 1.1)
    sp = []
    for j in range(8):
        x = -6+r.random()*8
        while x < 488:
            z = .80+.045*j; y = arc(x)+5+j*6.6+r.uniform(-1.6, 1.6)
            if y < 330 and abs(x-240) > 62+j*2.4+r.uniform(-5, 5) and r.random() < .78: sp.append((x+r.uniform(-2, 2), y, z))
            x += 8.8*z
    sp.sort(key=lambda p: p[1]); wavers(t, r, sp); fans(f, r, sp, hats=hats); i = int(np.argmin(np.hypot(*(np.array([t.P(*p) for p in t.pts])-np.array([t.P(*t.pts[0])])).T))); X, Y = t.P(*t.at(0, t.width/2+14)[:3]); big = .62; w = 13*big
    f.line([(X, Y+5), (X, Y-6)], (96, 102, 116), 1.4); f.poly([(X-w, Y-6-6*big), (X+w, Y-6-6*big), (X+w, Y-4), (X-w, Y-4)], (66, 71, 84), (24, 26, 32), .4); f.rr(X-w, Y-6, w*2, 2.6, .4, (240, 241, 244), (24, 26, 32), .4)
    f.rr(X-2.4*big, Y-6-15*big, 4.8*big, 9.5*big, .8, (246, 247, 249), (26, 28, 34), .4); f.el(X, Y-6-17*big, 2.2*big, None, (224, 178, 142), (26, 28, 34), .3); t.hand = (X+2*big, Y-6-12.6*big); return f.out()


if __name__ == "__main__":
    todo = [(n, l) for n in (sys.argv[1:] or ["daytona"]) for l in (False, True)]; got = []
    for n, night in todo:
        if night and n in ("talladega", "watkins_glen"): continue
        t, pic, front, *_ = globals()[n](night); pic = pic.copy(); pic.alpha_composite(front); got.append(pic.convert("RGB")); print(n, "horizon %.0f"%t.horizon)
    o = Image.new("RGB", (960, 645*len(got))); [o.paste(q, (0, 645*i)) for i, q in enumerate(got)]; o.save("/tmp/ds.png")
