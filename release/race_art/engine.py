"""Draws a race track from a seat way up top, from its real map (maps.json, feet), in true perspective: feet in, screen pixels (480x320) out.
The camera is worked out so the whole lap fits between the clock's board and the foot of the screen. The banking is the real thing;
the track itself is drawn wider than life at the big places, or the cars couldn't be seen."""
import json, math, os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "flyers_art"))
from kit import *
import numpy as np
from scipy.interpolate import splprep, splev
MAPS = json.load(open(os.path.join(HERE, "maps.json")))
N = 960                                                            # steps round the lap
CROWD = {"in": True, "seats": []}                                  # in: False draws the place with nobody in it. seats: where everybody sits (left, top, right, bottom, on the screen; and when they get there, 0-1, or None for any time)


class Track:
    solid = False                                                   # whether the wall on our side is drawn as one (from high up over a road course it's only a line)
    def __init__(s, name, bearing, reach, width, banks, fit=(10, 470, 217, 317), smooth=4., line=None, shift=0., lanes=3, seat=None, fix=None):
        """bearing: which way we're looking (compass degrees). banks: degrees in the turns and on the straights. line: a map spot (feet) by
        the start/finish line. seat: (feet behind the front wall, feet along to the right of the middle) - then it's the view from the stands,
        all the way round from one end to the other, so the front straight sweeps by below us the way it does in his Daytona; how high up is
        worked out from fit (left, right, the backstretch's row, the front wall's). Without a seat it's from up in the air, and reach is how
        far back, against how wide the track looks from there."""
        m = MAPS[name]; s.name, s.m, s.width, s.lanes = name, m, width, lanes; b = math.radians(bearing); s.u, s.r = (math.sin(b), math.cos(b)), (math.cos(b), -math.sin(b))
        p = np.array(m["lap"], float)
        if fix: p = np.array([s.unview(*q) for q in fix([s.view(*q) for q in p])])                     # (the map's points, right and away, put straight where the real thing's straighter than they are)
        p = np.r_[p, p[:1]]; gap = 200 if np.hypot(*np.diff(p, axis=0).T).sum() > 6000 else 50; keep = [0]+[i for i in range(1, len(p)) if math.dist(p[i], p[i-1]) > 3]; p = p[keep]; p[-1] = p[0]
        q = []                                                      # long straights get points of their own, so the curve can't bow
        for a, c in zip(p, p[1:]): n = max(1, int(math.dist(a, c)//gap)); q += [a+(c-a)*i/n for i in range(n)]
        q = np.array(q+[p[0]]); tck, _ = splprep(q.T, s=smooth**2*len(q), per=True); t = np.linspace(0, 1, 20001); c = np.array(splev(t, tck)).T; d = np.r_[0, np.cumsum(np.hypot(*np.diff(c, axis=0).T))]
        s.length = d[-1]; s.pts = np.array([np.interp(np.linspace(0, s.length, N, endpoint=False), d, c[:, k]) for k in (0, 1)]).T
        if line is not None: i = int(np.argmin(np.hypot(*(s.pts-np.array(line)).T))); s.pts = np.roll(s.pts, -i, 0)
        tan = np.roll(s.pts, -4, 0)-np.roll(s.pts, 4, 0); tan /= np.hypot(*tan.T)[:, None]; s.tan = tan
        area = np.sum(s.pts[:, 0]*np.roll(s.pts[:, 1], -1)-np.roll(s.pts[:, 0], -1)*s.pts[:, 1]); s.hand = 1 if area > 0 else -1          # +1: they turn left
        s.out = np.c_[tan[:, 1], -tan[:, 0]]*s.hand                 # towards the outside of the lap
        h = np.unwrap(np.arctan2(tan[:, 1], tan[:, 0])); w = max(6, int(N*.012)); bend = np.abs(np.roll(h, -w)-np.roll(h, w)); bend = np.where(bend > 3, np.abs(bend-2*math.pi), bend); s.bend = s._soft(bend, w)
        k = np.clip(s.bend/np.percentile(s.bend, 82), 0, 1); s.bank = s._soft(banks[1]+(banks[0]-banks[1])*k, w)
        s.seat = seat; s._stands(seat, fit) if seat else s._camera(reach, fit, shift)

    @staticmethod
    def _soft(v, w):
        k = np.ones(2*w+1)/(2*w+1)
        for _ in range(2): v = np.convolve(np.r_[v[-w:], v, v[:w]], k, "valid")
        return v

    # -- the seat --------------------------------------------------------
    def _camera(s, reach, fit, shift):
        xy = np.array([s.view(*p) for p in s.pts]); s.mid = ((xy[:, 0].min()+xy[:, 0].max())/2, (xy[:, 1].min()+xy[:, 1].max())/2); wide = np.ptp(xy[:, 0]); s.R = reach*wide; s.cx = 240+shift; s.F = 260.; s.cy = 260.
        def box():
            e = np.array([s.P(*s.at(i/N, o)[:3]) for o in (-s.width/2, s.width/2) for i in range(0, N, 6)]); return e[:, 0].min(), e[:, 0].max(), e[:, 1].min(), e[:, 1].max()
        lo, hi = math.radians(8), math.radians(80)
        for _ in range(40):
            s.phi = (lo+hi)/2
            for _ in range(3): a, b, c, d = box(); s.F *= (fit[1]-fit[0])/(b-a); a, b, c, d = box(); s.cx += (fit[0]+fit[1])/2-(a+b)/2; s.cy += (fit[2]+fit[3])/2-(c+d)/2
            if d-c > fit[3]-fit[2]: hi = s.phi
            else: lo = s.phi
        s.horizon = s.cy-s.F*math.tan(s.phi)

    def _stands(s, seat, fit):
        xy = np.array([s.view(*p) for p in s.pts]); s.mid = ((xy[:, 0].min()+xy[:, 0].max())/2, (xy[:, 1].min()+xy[:, 1].max())/2); d, along = seat; s.F, s.cx, s.horizon, s.phi = 200., 240., 160., .35
        near = xy[np.abs(xy[:, 0]-s.mid[0]-along) < s.length*.02+20][:, 1].min()-s.width/2; s.eye = (s.mid[0]+along, near-d); s.H = 100.; box = lambda: (lambda e: (e[:, 0].min(), e[:, 0].max(), e[:, 1].min(), e[:, 1].max()))(np.array([s.P(*s.at(i/N, o)[:3]) for o in (-s.width/2, s.width/2) for i in range(0, N, 4)]))
        lo, hi = 10., 3000.
        for _ in range(30):
            s.H = math.sqrt(lo*hi)
            for _ in range(3): a, b, c, e = box(); s.F *= (fit[1]-fit[0])/(b-a); a, b, c, e = box(); s.cx += (fit[0]+fit[1])/2-(a+b)/2; s.horizon += fit[3]-e
            a, b, c, e = box(); lo, hi = (s.H, hi) if c > fit[2] else (lo, s.H)

    def rel(s, x, y): a, b = s.view(x, y); return a-s.eye[0], b-s.eye[1]            # from our seat: (right, away)
    def away(s, x, y, v):
        """how much this map direction points away from us, at this spot (-1 to 1)"""
        a, b = s.view(*v)
        if not s.seat: return b
        c, d = s.rel(x, y); m = math.hypot(c, d) or 1.; return (a*c+b*d)/m
    def view(s, x, y): return x*s.r[0]+y*s.r[1], x*s.u[0]+y*s.u[1]                  # map feet -> (right, away)
    def unview(s, a, b): return a*s.r[0]+b*s.u[0], a*s.r[1]+b*s.u[1]
    def depth(s, x, y, h=0.):
        if s.seat: return max(1., math.hypot(*s.rel(x, y)))
        a, b = s.view(x, y); return s.R+(b-s.mid[1])*math.cos(s.phi)-h*math.sin(s.phi)
    def P(s, x, y, h=0.):
        if s.seat: a, b = s.rel(x, y); return s.cx+s.F*math.atan2(a, b), s.horizon+s.F*(s.H-h)/max(1., math.hypot(a, b))
        a, b = s.view(x, y); a -= s.mid[0]; b -= s.mid[1]; z = max(1., s.R+b*math.cos(s.phi)-h*math.sin(s.phi)); return s.cx+s.F*a/z, s.cy-s.F*(b*math.sin(s.phi)+h*math.cos(s.phi))/z
    def scale(s, x, y, h=0.): return s.F/max(1., s.depth(x, y, h))
    def V(s, a, b, h=0.): return s.P(*s.unview(a+s.mid[0], b+s.mid[1]), h)            # a spot given as (feet right, feet away) of the middle of the track
    def A(s, px, py):
        """a spot read off the aerial photo (its pixels) -> map feet"""
        (x0, y0), (x1, y1) = s.m["aerial"]; a, b, c, d = s.m["aerial_px"]; return x0+(x1-x0)*(px-a)/(c-a), y0+(y1-y0)*(py-b)/(d-b)

    # -- the banking -----------------------------------------------------
    def at(s, f, off=0., up=0.):
        """f of the way round (0-1), off feet out from the middle -> x, y, height, which way it's going, lean, which way is out"""
        u = (f % 1.)*N; i = int(u) % N; t = u-int(u); j = (i+1) % N; mixv = lambda v: v[i]+(v[j]-v[i])*t; x, y = mixv(s.pts); o = mixv(s.out); lean = math.radians(mixv(s.bank)); c = math.cos(lean)
        return x+o[0]*off*c, y+o[1]*off*c, max(0., off+s.width/2)*math.sin(lean)+up, tuple(mixv(s.tan)), lean, tuple(o)
    def edge(s, off, up=0., step=2): return [s.P(*s.at(i/N, off, up)[:3]) for i in range(0, N, step)]
    def flat(s, off, step=2):
        """the ground, off feet out from the middle of the track (past the banking's foot or its back)"""
        e = []
        for i in range(0, N, step): x, y = s.pts[i]; o = s.out[i]; e.append(s.P(x+o[0]*off, y+o[1]*off))
        return e

    def lane(s):
        """pit road as spots a few feet apart"""
        if not hasattr(s, "_lane"): p = [tuple(q) for q in s.m["pit"]]; d = [0]+list(np.cumsum([math.dist(a, b) for a, b in zip(p, p[1:])])); s._lane = np.array([(float(np.interp(e, d, [q[0] for q in p])), float(np.interp(e, d, [q[1] for q in p]))) for e in np.linspace(0, d[-1], 400)])
        return s._lane
    def turning(s):
        """how sharply the track turns at each step (radians a foot)"""
        h = np.unwrap(np.arctan2(s.tan[:, 1], s.tan[:, 0])); d = s.length/N; w = max(3, int(N*.006)); turn = np.abs(np.roll(h, -w)-np.roll(h, w)); return s._soft(np.where(turn > 3, np.abs(turn-2*math.pi), turn)/(2*w*d), w)
    def pace(s, grip, top, push, stop):
        """how far into the lap's time a car is at each step round it: as fast as the corners let it, braking before them (feet, seconds)"""
        d = s.length/N; turn = s.turning(); v = np.minimum(top, np.sqrt(grip/np.maximum(turn, 1e-6)))
        for _ in range(3):
            for i in range(N): v[i] = min(v[i], math.sqrt(v[i-1]**2+2*push*(1-.55*(v[i-1]/top)**2)*d))
            for i in range(N-1, -1, -1): v[i] = min(v[i], math.sqrt(v[(i+1) % N]**2+2*stop*d))
        t = np.r_[0, np.cumsum(d/((v+np.roll(v, -1))/2))]; s.lap_time = t[-1]; return t/t[-1]

    # -- drawing helpers -------------------------------------------------
    def fine(s, spots, step=None):
        """the same outline with points of its own along the long sides (seen from the stands, straight lines aren't)"""
        if not s.seat: return spots
        out = []
        for p, q in zip(spots, list(spots[1:])+[spots[0]]): n = max(1, int(math.dist(p, q)/(step or 90))); n = min(n, 400); out += [(p[0]+(q[0]-p[0])*i/n, p[1]+(q[1]-p[1])*i/n) for i in range(n)]
        return out
    def poly(s, k, spots, col, h=0., line=None, w=.5, a=1.): k.poly([s.P(x, y, h) for x, y in s.fine(spots)], col, line, w, a)
    def path(s, k, spots, col, feet, h=0., a=1., least=.5):
        """a road or a line on the ground, feet wide, so it narrows with distance"""
        for p, q in zip(spots, spots[1:]):
            n = max(1, int(math.dist(p, q)//(100 if s.seat else 400)))
            for i in range(n):
                m, o = [tuple(p[c]+(q[c]-p[c])*(i+e)/n for c in (0, 1)) for e in (0, 1)]; k.line([s.P(*m, h), s.P(*o, h)], col, max(least, feet*(s.scale(*m)+s.scale(*o))/2), a)
    def block(s, k, spots, h, roof, wall, h0=0., line=None):
        """a building: its corners on the ground, and how tall"""
        n = len(spots); c = (sum(p[0] for p in spots)/n, sum(p[1] for p in spots)/n)
        for i in sorted(range(n), key=lambda i: -s.depth((spots[i][0]+spots[(i+1) % n][0])/2, (spots[i][1]+spots[(i+1) % n][1])/2)):
            a, b = spots[i], spots[(i+1) % n]; m = ((a[0]+b[0])/2, (a[1]+b[1])/2)
            if s.away(*m, (m[0]-c[0], m[1]-c[1])) < 0: f = math.sqrt(max(0., 1-(s.away(*m, (b[0]-a[0], b[1]-a[1]))/(math.dist(a, b)+1e-6))**2)); k.poly([s.P(*a, h0), s.P(*b, h0), s.P(*b, h), s.P(*a, h)], mix(mix(wall, (0, 0, 0), .28), wall, f), line, .4)
        k.poly([s.P(*p, h) for p in spots], roof, line, .4)
    def inside(s, x, y, spots):
        n = False
        for (a, b), (c, d) in zip(spots, spots[1:]+spots[:1]):
            if (b > y) != (d > y) and x < (c-a)*(y-b)/(d-b)+a: n = not n
        return n
    def scatter(s, spots, gap, r, jitter=.3, row=None):
        """places in an area, in rows square to the seat (or along `row`, a bearing), the far ones first"""
        b = [s.view(*p) for p in spots]; x0, x1, y0, y1 = min(p[0] for p in b), max(p[0] for p in b), min(p[1] for p in b), max(p[1] for p in b); out = []; gx, gy = gap if isinstance(gap, tuple) else (gap, gap); y = y1
        while y > y0:
            x = x0
            while x < x1:
                q = s.unview(x+r.uniform(-jitter, jitter)*gx, y+r.uniform(-jitter, jitter)*gy); s.inside(*q, spots) and out.append(q); x += gx
            y -= gy
        return out
    def campers(s, k, spots, r, gap=(62, 60), full=.85, big=1.5, cols=None):
        cols = cols or ((248, 246, 240),)*6+((232, 226, 210), (214, 222, 230), (190, 200, 214), (206, 60, 56), (70, 112, 184), (250, 206, 66), (58, 140, 92))
        for x, y in s.scatter(spots, gap, r, .12):
            if r.random() > full: continue
            z = s.scale(x, y)*big; w, h = r.uniform(24, 36)*z, 12*z; px, py = s.P(x, y); c = r.choice(cols); d = 9*z*math.sin(s.phi)
            k.poly([(px-w/2, py-h-d), (px+w/2, py-h-d), (px+w/2, py-h), (px-w/2, py-h)], c); k.poly([(px-w/2, py-h), (px+w/2, py-h), (px+w/2, py), (px-w/2, py)], mix(c, (40, 44, 60), .30)); 
            if z > .10: k.line([(px-w*.36, py-h*.58), (px+w*.30, py-h*.58)], (70, 84, 104), max(.35, h*.22))
            if r.random() < .30: k.line([(px+w*.42, py-h), (px+w*.42, py-h-20*z)], (230, 230, 232), .4); k.poly([(px+w*.42, py-h-20*z), (px+w*.42+9*z, py-h-17*z), (px+w*.42, py-h-14*z)], r.choice(((214, 34, 44), (30, 70, 170), (250, 206, 40), (28, 28, 32), (246, 246, 244))))
    def trees(s, k, spots, r, gap=70, cols=((44, 96, 56), (60, 118, 62), (78, 134, 66)), tall=(38, 62), big=1.25, full=1., floor=True):
        """a wood: dark underneath, then every tree in it, the far ones first"""
        base = mix(tuple(sum(c[i] for c in cols)/len(cols) for i in range(3)), (22, 44, 40), .42); spots = s.scatter(spots, gap, r, .62)
        if floor:
            for x, y in spots: z = s.scale(x, y)*big; px, py = s.P(x, y); k.el(px, py, max(gap*s.scale(x, y)*.62, 1.), max(1., tall[0]*z*.24), base)
        for x, y in spots:
            if r.random() > full: continue
            z = s.scale(x, y)*big; t = r.uniform(*tall)*z; px, py = s.P(x, y); c = mix(r.choice(cols), r.choice(cols), r.random()*.5); w = t*r.uniform(.36, .50); dk = mix(c, (20, 40, 42), .36)
            k.el(px, py-t*.40, w, t*.48, dk); k.el(px-w*.10, py-t*.56, w*.78, t*.40, c)
            if w > 1.3: k.el(px-w*.30, py-t*.70, w*.42, t*.22, mix(c, (255, 248, 196), .24)); k.el(px+w*.36, py-t*.46, w*.34, t*.22, mix(c, dk, .5))
    def lot(s, k, spots, r, gap=(17, 38), full=.86, ground=(150, 152, 156), big=1.8):
        """a car park, full"""
        s.poly(k, spots, ground)
        for x, y in s.scatter(spots, gap, r, .05):
            if r.random() > full: continue
            z = s.scale(x, y)*big; px, py = s.P(x, y); w, h = 8*z, 7*z; k.poly([(px-w/2, py-h), (px+w/2, py-h), (px+w/2, py), (px-w/2, py)], r.choice(((206, 44, 46), (242, 242, 240), (44, 66, 136), (32, 34, 40), (156, 160, 168), (236, 196, 60), (92, 132, 182), (214, 214, 212), (120, 30, 40), (60, 110, 80))))
    def surface(s, k, g, inner=26., wall_h=22.):
        """the banking's back, the asphalt with its groove, the lines and the inside of the wall"""
        W = s.width; hi = W/2; k.poly(s.flat(hi+W*.42), g["verge"])
        for i in range(0, N, 2):                                                       # the back of the banking, where we can see it
            j = (i+2) % N; a, b = s.at(i/N, hi+3, wall_h*.6), s.at(j/N, hi+3, wall_h*.6); o = s.out[i]; back = max(4., s.at(i/N, hi)[2]*.55)
            p, q = s.pts[i]+o*(hi*math.cos(a[4])+back), s.pts[j]+s.out[j]*(hi*math.cos(b[4])+back); c = mix(g["back"], (255, 255, 255), .10*(1+s.away(*s.pts[i], o))); k.poly([s.P(*a[:3]), s.P(*b[:3]), s.P(*q), s.P(*p)], c, c, .4)
        k.poly(s.edge(hi), g["asph"]); 
        for u0, u1, c in g["grooves"]: a, b = s.edge(-hi+W*u1), s.edge(-hi+W*u0); k.poly(a, c); k.poly(b, g["asph"])
        k.poly(s.edge(-hi), g["apron"]); k.poly(s.flat(-hi-inner), g["infield"])
    def lines(s, k, g, inner=26.):
        W = s.width
        for off, c, w in g["lines"]: q = s.edge(-W/2+W*off); k.line(q+[q[0]], c, w)
        q = s.flat(-W/2-inner); k.line(q+[q[0]], g.get("curb", (236, 236, 230)), .5)
        n = 10
        for a in range(2):
            for b in range(n):
                f = lambda i, j: s.P(*s.at(((a+i)*W*.085-W*.085)/s.length, -W/2+W*(b+j)/n)[:3]); k.poly([f(0, 0), f(0, 1), f(1, 1), f(1, 0)], (250, 250, 248) if (a+b) % 2 else (24, 24, 28))
    def wall(s, k, g, near, h=22., fence=60.):
        """the outside wall: its inside face on the far side (near False), or its top and the fence in front of us (near True)"""
        hi = s.width/2; run = []
        for i in range(0, N+2, 2):
            i %= N; side = s.away(*s.pts[i], s.out[i]) < (0. if s.seat else -.10)
            if side == near: run.append(i)
            elif run: s._wall(k, g, run, near, h, fence); run = []
        run and s._wall(k, g, run, near, h, fence)
    def _wall(s, k, g, run, near, h, fence):
        if len(run) < 2: return
        hi = s.width/2; a, b, t = ([s.P(*s.at(i/N, hi+o, u)[:3]) for i in run] for o, u in ((0, 0), (2, h), (2, h+fence)))
        if near and s.solid and fence: ok = [n for n, i in enumerate(run) if s.away(*s.pts[i], s.out[i]) < -.6]; fb, ft = [b[n] for n in ok], [t[n] for n in ok]
        else: fb, ft = b, t
        if fence and len(fb) > 1: k.poly(fb+ft[::-1], (196, 208, 220), a=.13); [k.line([fb[i], ft[i]], (214, 220, 226), .4, .6) for i in range(0, len(fb), 6)]; k.line(ft, (228, 232, 236), .45, .7)
        if not near: k.poly(a+b[::-1], g["wall"]); k.line(b, g["walltop"], .8)
        elif s.seat or s.solid: k.poly(a+b[::-1], g["wall"]); k.line(a, mix(g["wall"], (70, 74, 86), .55), .7); k.line(b, g["walltop"], .8)          # (from the stands it's the back of it we see, and it hides the foot of whatever's right up against it)
        else: k.line(b, mix(g["wall"], (120, 124, 134), .35), 1.7); k.line([(x, y-.5) for x, y in b], g["walltop"], .9)


SHIRTS = ((34, 66, 160), (200, 30, 44), (250, 200, 40), (40, 134, 70), (240, 124, 32), (28, 28, 34), (246, 246, 244), (126, 188, 226), (112, 62, 150), (236, 128, 168), (86, 92, 104))
FACES = ((236, 190, 156), (198, 146, 110), (140, 96, 70))
def fans(k, r, spots, size=6.4, cols=None, hats=None, clear=None):
    """people close by, seen from behind, the way they are in his Daytona: [(x, y, how big)], the far ones first. Some have their arms up, or a foam finger, a scanner on, a drink, a sign for one of
    his two, or somebody small on their shoulders. hats: "cowboy", "straw" or "wool", for the places where that's what they'd have on. clear(x, y): whether there's room over them (the wall covers what's held up in the front row)"""
    cols = cols or SHIRTS; hair = ((40, 28, 24), (96, 62, 38), (214, 176, 96), (28, 24, 26)); ph = [r.uniform(0, 6.3) for _ in range(3)]
    when = lambda i, x: max(0., min(1., .60*(1-i/len(spots))+.40*(.5+.26*math.sin(x/37+ph[0])+.16*math.sin(x/17+ph[1])+.14*math.sin(x/71+ph[2]))))        # some sections fill up sooner than others; in any one of them the front row's in first (they'd cover up part of anyone behind)
    for i, (x, y, z) in enumerate(spots):
        c = r.choice(cols); w, h = size*z, size*1.5*z; face = r.choice(FACES); q = r.random(); hat = r.choice(hair if q < .5 else cols) if q < .78 else None; own = r.random() < .30 and hats; e, side, extra = r.random() if clear is None or clear(x, y) else r.random()*0+1, r.choice((-1, 1)), r.choice(((206, 34, 44), (30, 70, 170), (40, 150, 74), (216, 246, 34), (250, 206, 40)))
        CROWD["seats"].append((x-w/2-1-(2.4*z if e < .16 else 0), y-(5 if e > .16 else 10.5)*z, x+w/2+1+(2.4*z if e < .16 else 0), y+h+1, when(i, x)))
        if not CROWD["in"]: continue
        dk = mix(c, (0, 0, 0), .45); arm = lambda s_, up=5.2: (k.line([(x+s_*w*.40, y+1.5*z), (x+s_*w*.60, y-1.2*z), (x+s_*w*.56, y-up*z)], dk, 2.0*z), k.line([(x+s_*w*.40, y+1.5*z), (x+s_*w*.60, y-1.2*z), (x+s_*w*.56, y-up*z)], face, 1.3*z))
        if e < .05: arm(-1); arm(1)
        elif e < .075: arm(side, 4.4); X, Y = x+side*w*.60, y-6.4*z; k.rr(X-1.6*z, Y-1.6*z, 3.2*z, 3.6*z, .9*z, extra, mix(extra, (0, 0, 0), .4), .35); k.rr(X-.6*z, Y-4.4*z, 1.4*z, 3.4*z, .6*z, extra, mix(extra, (0, 0, 0), .4), .35)                                       # a foam finger
        elif e < .10: arm(side, 3.6); X, Y = x+side*w*.56, y-4.6*z; k.poly([(X-1.1*z, Y-1.6*z), (X+1.1*z, Y-1.6*z), (X+.8*z, Y+1.2*z), (X-.8*z, Y+1.2*z)], (246, 246, 246) if side > 0 else (206, 34, 44), (90, 90, 100), .3)
        elif e < .112: arm(-1, 5.); arm(1, 5.); own12 = extra[0] > 120; k.rr(x-5.2*z, y-11.*z, 10.4*z, 6.4*z, .6, (216, 246, 34) if own12 else (24, 25, 31), (40, 42, 50), .4); _placard(k, x, y-7.8*z, "12" if own12 else "77", 4.4*z, (18, 19, 24) if own12 else (236, 36, 46))
        elif e < .122: k.rr(x-w*.32, y-6.4*z, w*.64, 4.6*z, 1.*z, extra, mix(extra, (0, 0, 0), .45), .4); k.el(x, y-7.8*z, 1.9*z, 2.*z, face, (40, 30, 30), .3); k.el(x, y-8.3*z, 1.9*z, 1.4*z, r_hair(face))                                                                  # a little one, up on somebody's shoulders
        k.rr(x-w/2, y, w, h, 1.4*z, c, dk, .5); k.el(x, y-1.6*z, 2.5*z, 2.7*z, face, (40, 30, 30), .35)
        if own and hats == "wool": k.c.save(); k.c.rectangle(x-4*z, y-5.4*z, 8*z, 4.*z); k.c.clip(); k.el(x, y-1.8*z, 2.7*z, 2.9*z, extra); k.c.restore(); k.line([(x-2.5*z, y-1.7*z), (x+2.5*z, y-1.7*z)], mix(extra, (255, 255, 255), .55), .9*z); k.el(x, y-4.9*z, .9*z, None, (250, 250, 250))
        elif own: b = ((206, 176, 126), (246, 240, 226), (92, 66, 48), (40, 36, 38)) if hats == "cowboy" else ((232, 210, 150), (240, 222, 170)); b = b[int(e*997) % len(b)]; k.el(x, y-2.5*z, 4.3*z, 1.25*z, b, mix(b, (0, 0, 0), .4), .3); k.rr(x-1.9*z, y-5.*z, 3.8*z, 2.7*z, 1.1*z, b); k.line([(x-1.9*z, y-2.9*z), (x+1.9*z, y-2.9*z)], mix(b, (60, 30, 20), .6), .5*z)
        elif hat: k.c.save(); k.c.rectangle(x-4*z, y-5.2*z, 8*z, 3.3*z); k.c.clip(); k.el(x, y-1.8*z, 2.6*z, 2.8*z, hat); k.c.restore()
        if .122 < e < .17: k.line([(x-2.6*z, y-1.6*z), (x-2.2*z, y-3.9*z), (x, y-4.7*z), (x+2.2*z, y-3.9*z), (x+2.6*z, y-1.6*z)], (34, 36, 44), .55*z); [k.rr(x+d*2.7*z-.7*z, y-2.6*z, 1.4*z, 2.2*z, .5*z, (34, 36, 44)) for d in (-1, 1)]                                            # listening in on the teams
def r_hair(face): return (96, 62, 38) if face[0] > 200 else (34, 26, 24)
def _placard(k, x, y, text, tall, col):
    k.c.select_font_face("DejaVu Sans", 0, 1); k.c.set_font_size(tall*1.36); e = k.c.text_extents(text); k.col(col); k.c.move_to(x-e[2]/2-e[0], y-e[3]/2-e[1]); k.c.show_text(text); k.c.new_path()
def folk(k, t, spots, r, big=2.0, cols=SHIRTS):
    """people on their feet, further off: a shirt and a head each"""
    for x, y in sorted(spots, key=lambda p: -t.depth(*p)):
        z = t.scale(x, y)*big; h = max(1.5, 6.4*z); w = max(.75, h*.46); px, py = t.P(x, y); c, f = r.choice(cols), r.choice(FACES); CROWD["seats"].append((px-w, py-h*1.3, px+w, py+.5, None))
        if CROWD["in"]: k.rr(px-w/2, py-h*.72, w, h*.74, w*.3, c); k.el(px, py-h*.92, w*.40, w*.46, f)


# ======================================================================
# the cars: a stock car's real proportions, drawn big enough to see, for wherever it is on the lap
# ======================================================================
def car(k, t, f, off, long, part, turn=0., paint=None):
    """one car. part: "shade" (its shadow), "body", "front", "roof" or "trim" (these four in white, to be coloured in later), "glass" (the windows, the wheels and the dark sides) or
    "painted" (the whole thing in its own colours: one of LIVERIES). turn: spun round this far (radians). Returns where its door is on the screen, and how it slopes, if we can see it"""
    x, y, h, (tx, ty), lean, (nx, ny) = t.at(f, off); c_, s_ = math.cos(turn), math.sin(turn); tx, ty, nx, ny = tx*c_+nx*s_, ty*c_+ny*s_, nx*c_-tx*s_, ny*c_-ty*s_; lean *= turn == 0.; cl, sl = math.cos(lean), math.sin(lean); L, w = long/2, long*.205; u = long/118.; z = t.scale(x, y)*u
    def q(a, b, c): c *= u*.90; return t.P(x+tx*a+nx*b*cl-nx*c*sl, y+ty*a+ny*b*cl-ny*c*sl, h+b*sl+c*cl)
    ahead = t.away(x, y, (tx, ty)); right = t.away(x, y, (nx, ny)); side = -1 if right > 0 else 1; end = 1 if ahead < 0 else -1; S = lambda *p: [q(a, side*w*b, c) for a, b, c in p]
    B, K_ = (255, 255, 255), (16, 18, 24); A0, A1, R0, R1 = L*.34, L*.05, -L*.36, -L*.72                                             # the foot and the top of the windscreen, the back of the roof, the foot of the back window
    hood = [q(A0, -w*.92, 21.5), q(A0, w*.92, 21.5), q(L*.90, w*.86, 17), q(L*1.0, w*.55, 14.5), q(L*1.0, -w*.55, 14.5), q(L*.90, -w*.86, 17)]; deck = [q(R1, -w*.92, 24), q(R1, w*.92, 24), q(-L, w*.90, 23), q(-L, -w*.90, 23)]
    flank = S((-L*.98, 1, 5), (L*.95, .96, 4), (L*.97, .90, 14), (L*.86, .96, 18), (A0, 1, 22), (R1, 1, 24), (-L, .96, 23)); tall = 14.5 if end > 0 else 23; nose = [q(end*L, -w*.88, 4), q(end*L, w*.88, 4), q(end*L, w*.88, tall), q(end*L, -w*.88, tall)]
    top = [q(A1, -w*.66, 36), q(A1, w*.66, 36), q(R0, w*.66, 35.5), q(R0, -w*.66, 35.5)]; waist = [q(A0, -w*.92, 21.5), q(A0, w*.92, 21.5), q(R1, w*.92, 24), q(R1, -w*.92, 24)]; posts = [[q(A0, e*w*.86, 22), q(A1, e*w*.66, 36), q(R0, e*w*.66, 35.5), q(R1, e*w*.86, 24)] for e in (-1, 1)]
    a_, b_ = q(-L*.40, side*w, 15.5), q(L*.28, side*w, 15.5); door = ((a_[0]+b_[0])/2, (a_[1]+b_[1])/2, b_[0]-a_[0], b_[1]-a_[1])
    if part == "shade": k.poly([q(-L-5, -w-6, 0), q(L+6, -w-6, 0), q(L+6, w+6, 0), q(-L-5, w+6, 0)], K_, a=.42); return door
    if part == "body":
        for p in (nose, flank, hood, deck, waist, *posts): k.poly(p, B, B, .15)
        return door
    if part == "front":                                                                                                              # the nose, the hood and the front wings
        if end > 0: k.poly(nose, B, B, .15)
        k.poly(S((L*.04, 1.005, 4.6), (L*.95, .965, 4), (L*.97, .905, 14), (L*.86, .965, 18), (A0, 1.005, 22), (L*.24, 1.005, 22.4)), B, B, .15); k.poly(hood, B, B, .15); return door
    if part == "roof": k.poly(top, B, B, .1); return door
    if part == "trim":
        k.poly([q(L*.44, -w*.30, 21), q(L*.44, w*.30, 21), q(L*.98, w*.22, 15), q(L*.98, -w*.22, 15)], B); k.poly(S((-L*.96, 1.01, 6), (L*.92, .97, 5), (L*.92, .97, 8.5), (-L*.96, 1.01, 9.5)), B, a=.9); return door
    if part == "painted":
        body, bonnet, roof, tail, skirt, line, extra = (paint[n] for n in ("body", "hood", "roof", "tail", "skirt", "line", "extra")); F_ = lambda c: mix(c, K_, .14)
        k.poly(nose, F_(bonnet if end > 0 else tail)); k.poly(flank, F_(body)); k.poly(hood, bonnet); k.poly(deck, body); k.poly(waist, body); [k.poly(p, F_(body)) for p in posts]; k.poly(top, roof)
        if paint.get("edge"): [k.poly([q(L*.40, e*w*.90, 21.4), q(L*.40, e*w*.56, 21.4), q(L*.94, e*w*.44, 16.6), q(L*.92, e*w*.80, 17)], paint["edge"]) for e in (-1, 1)]; [k.poly([q(A1, e*w*.66, 36), q(A1, e*w*.42, 36), q(R0, e*w*.42, 35.6), q(R0, e*w*.66, 35.6)], paint["edge"]) for e in (-1, 1)]
        if paint.get("nose"): k.poly(S((L*.60, 1, 4.6), (L*.95, .96, 4), (L*.97, .90, 14), (L*.86, .96, 18), (L*.52, .99, 20.5)), F_(paint["nose"]))
        k.poly(S((-L*.98, 1.01, 5), (-L*.64, 1.01, 5), (-L*.74, 1.01, 14), (-L*.99, .98, 16)), F_(tail)); k.poly(S((-L*.98, 1.01, 4.6), (L*.94, .97, 3.8), (L*.94, .97, 8), (-L*.98, 1.01, 9)), F_(skirt)); k.poly(S((-L*.98, 1.02, 9), (L*.92, .98, 8), (L*.92, .98, 10.2), (-L*.98, 1.02, 11.4)), line[0]) if line else None
        for c, (a0, a1, z0, z1) in extra: k.poly(S((L*a0, 1.02, z0), (L*a1, 1.02, z0), (L*a1, 1.02, z1), (L*a0, 1.02, z1)), c)
    else: k.poly(nose, K_, a=.40 if end > 0 else .48); k.poly(flank, K_, a=.20)                                                       # the sides away from the light
    k.poly([q(A0, -w*.82, 21.8), q(A0, w*.82, 21.8), q(A1, w*.62, 35.6), q(A1, -w*.62, 35.6)], (52, 62, 80)); k.poly([q(R1, -w*.80, 24), q(R1, w*.80, 24), q(R0, w*.62, 35.2), q(R0, -w*.62, 35.2)], (34, 40, 52))
    k.poly(S((L*.27, .84, 23.2), (-L*.56, .84, 25), (R0*.92, .70, 34.2), (L*.06, .70, 34.4)), (28, 32, 42)); k.line(S((-L*.17, .86, 24), (-L*.17, .70, 34)), (150, 154, 164), max(.25, 1.6*z), .7)
    k.poly([q(-L, -w*.92, 23), q(-L, w*.92, 23), q(-L*1.01, w*.92, 29.5), q(-L*1.01, -w*.92, 29.5)], K_, a=.88)                          # the spoiler
    for a in (L*.62, -L*.60):
        p = q(a, side*w*1.0, 7.6); rx = max(.5, math.dist(q(a-L*.135, side*w, 7), q(a+L*.135, side*w, 7))/2); ry = max(.5, 7.4*z); k.el(*p, rx, ry, K_, a=.96)
        if ry > 1.1: k.el(*p, rx*.46, ry*.46, (164, 168, 178), a=.9)
    return door


# His two, in the colours they're known by (seen from up here it's the colours and the number that tell you who it is)
NEON, BLUE, RED_, INK = (216, 246, 34), (28, 52, 190), (226, 24, 34), (18, 19, 24)
LIVERIES = {"12": dict(body=NEON, hood=NEON, roof=NEON, tail=INK, skirt=INK, line=(RED_,), edge=RED_, nose=None, number=(INK, None), extra=[((250, 250, 250), (-.66, -.42, 16.5, 21))]),
            "77": dict(body=INK, hood=(248, 248, 248), roof=(248, 248, 248), tail=INK, skirt=(250, 250, 250), line=(RED_,), edge=RED_, nose=None, number=(RED_, (255, 255, 255)), extra=[((232, 26, 36), (-.64, -.46, 13, 20)), ((118, 190, 60), (-.72, -.64, 15, 21))])}
# numbers small enough to go on a door
SMALL = {"0": "01101001100110010110", "1": "01001100010001001110", "2": "11100001011010001111", "3": "11100001011000011110", "4": "10011001111100010001", "5": "11111000111000011110", "6": "01111000111010010110", "7": "11110001001001000100", "8": "01101001011010010110", "9": "01101001011100011110"}
def door_number(im, num, at, slope, ink, rim=None):
    """a car number, 4 by 5 pixels a figure, on a door: it leans the way the car does"""
    px = im.load(); wide = len(num)*5-1; x0, y0 = round(at[0]-wide/2), round(at[1]-2.5); on = []
    for i, ch in enumerate(num): on += [(i*5+c, r+round((i*5+2-wide/2)*slope)) for r in range(5) for c in range(4) if SMALL[ch][r*4+c] == "1"]
    spots = {(x0+c, y0+r) for c, r in on}
    if rim: [px.__setitem__((x+a, y+b), rim+(255,)) for x, y in spots for a in (-1, 0, 1) for b in (-1, 0, 1) if (a == 0 or b == 0) and 0 <= x+a < im.width and 0 <= y+b < im.height and px[x+a, y+b][3] > 90]
    [px.__setitem__(q, ink+(255,)) for q in spots if 0 <= q[0] < im.width and 0 <= q[1] < im.height]


def longs(t, near, power=.45):
    """how long to draw a car (feet) at each step of the lap, so that it's `near` pixels at its closest and shrinks only this much of the way it really would - or the far side would be dots"""
    z = np.array([t.scale(*p) for p in t.pts]); m = z.max(); return near*(z/m)**power/z


class Road:
    """pit road, for the car pictures: it looks like a track to car()"""
    def __init__(s, t, spots): s.t, s.q = t, np.array(spots, float); s.P, s.scale, s.away = t.P, t.scale, t.away
    def at(s, f, off=0., up=0.):
        u = max(0., min(1., f))*(len(s.q)-1); i = min(int(u), len(s.q)-2); a, b = s.q[i], s.q[i+1]; d = b-a; d = d/np.hypot(*d); x, y = a+(b-a)*(u-i); return x+d[1]*off, y-d[0]*off, up, (d[0], d[1]), 0., (d[1], -d[0])


def car_pictures(t, spots, box=(56, 40), up=4, spin=None, livery=None):
    """the car at each of these spots - (how far round, how long to draw it) - or, with spin=(where, how long, how many), turned right round at that one: [(pictures, where the door is)], box px each, its place on the
    track at (box/2, .66 of the way down). The pictures are (shade, body, front, roof, trim, glass) - or, for one of LIVERIES, (shade, the whole car)"""
    bw, bh = box; out = []; paint = LIVERIES.get(livery)
    for i in range(spin[2] if spin else len(spots)):
        f, long = spin[:2] if spin else spots[i]; cx, cy = t.P(*t.at(f, 0)[:3]); four = []
        for part in ("shade", "painted") if paint else ("shade", "body", "front", "roof", "trim", "glass"):
            sf = C.ImageSurface(C.FORMAT_ARGB32, bw*up, bh*up); k = K.__new__(K); k.sf = sf; k.c = C.Context(sf); k.c.scale(up, up); k.c.translate(bw/2-cx, bh*.66-cy); k.c.set_line_join(C.LINE_JOIN_ROUND); door = car(k, t, f, 0, long, part, 2*math.pi*i/spin[2] if spin else 0., paint)
            a = np.frombuffer(sf.get_data(), np.uint8).reshape(bh*up, bw*up, 4).astype(np.float32); a = a.reshape(bh, up, bw, up, 4).mean((1, 3)); al = a[..., 3:]; rgb = np.where(al > 0, a[..., 2::-1]*255/np.maximum(al, 1e-3), 0).clip(0, 255); four.append(Image.fromarray(np.dstack([rgb, al]).round().astype(np.uint8), "RGBA").copy())
        x, y, dx, dy = door; wide, slope = abs(dx), dy/dx if abs(dx) > 1 else 9; seen = wide > (6.8 if paint else 8.2) and abs(slope) < .62
        if paint and seen: door_number(four[1], livery, (x-cx+bw/2, y-cy+bh*.66), slope, *paint["number"])
        out.append((four, [round(x-cx, 2), round(y-cy, 2), round(slope, 3)] if seen else None))
    return out


# ======================================================================
# after dark
# ======================================================================
def lights(t, pic, infield=.60, near=.44, far=.25, inner=26.):
    """the track lit up bright, the infield less, and everything else falling away"""
    from PIL import ImageDraw
    def area(pts, blur): m = Image.new("L", (960, 640), 0); ImageDraw.Draw(m).polygon([(x*2, y*2) for x, y in pts], fill=255); return np.asarray(m.filter(ImageFilter.GaussianBlur(blur)), np.float32)[..., None]/255
    a = np.asarray(pic).astype(np.float32); outer, mid, glow = area(t.edge(t.width/2, 8), 5), area(t.flat(-t.width/2-inner), 5), area(t.flat(t.width*.9), 46); road = np.clip(outer-mid, 0, 1)
    k = (far+(near-far)*glow)*(1-outer)+outer*(infield*mid+.97*road)/np.maximum(mid+road, 1e-3); warm = np.clip((k-.25)/.72, 0, 1); a[..., :3] = a[..., :3]*k*(np.array([.70, .76, 1.08])*(1-warm)+np.array([1.02, 1., .96])*warm)
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
def dim_front(pic, k=(.62, .64, .84), row=420):
    a = np.asarray(pic).astype(np.float32); a[..., :3] *= np.where(np.arange(640)[:, None, None] > row, np.array(k), 1.); return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
