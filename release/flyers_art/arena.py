"""Draws the Flyers' arena from an upper-deck seat at center ice, in true perspective (feet in, screen pixels out):
   python3 release/flyers_art/arena.py   -> in themes/flyers_assets: arena.png, arena_up.png (the crowd on its feet), arena_empty.png
                                            (nobody in yet) and crowd.png (who's where: each one's place in the line at the doors, 1-255)
Needs cairocffi. The seat (F, HI, Y0, ZC) must match radio/rink.py, which puts the players on this ice."""
import math, os, random, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *
F, HI, Y0, ZC = 322., 120., 37., 179.5
O_ = (250, 92, 24)
def P(X, Y, h=0.): Z = ZC+Y; return 240+F*X/Z, Y0+F*(HI-h)/Z
def ring(d, step=2.0, y_min=-60):
    """the rink's outline, d feet outside the boards: left-near round the far side to right-near"""
    a, b, r = 100+d, 42.5+d, 28+d; m = int(r*math.pi/2/step); p = [(-(a-r)-r*math.sin(t*math.pi/2/m), -(b-r)-r*math.cos(t*math.pi/2/m)) for t in range(m)]; p = [q for q in p if q[1] > -118]; Y = -(b-r)
    while Y < b-r: p.append((-a, Y)); Y += step
    n = int(r*math.pi/2/step); p += [(-(a-r)-r*math.cos(t*math.pi/2/n), (b-r)+r*math.sin(t*math.pi/2/n)) for t in range(n)]
    X = -(a-r)
    while X < a-r: p.append((X, b)); X += step
    p += [((a-r)+r*math.sin(t*math.pi/2/n), (b-r)+r*math.cos(t*math.pi/2/n)) for t in range(n)]; Y = b-r
    while Y > -(b-r): p.append((a, Y)); Y -= step
    return p+[q for q in [((a-r)+r*math.cos(t*math.pi/2/m), -(b-r)-r*math.sin(t*math.pi/2/m)) for t in range(m)] if q[1] > -118]
def band(k, d0, h0, d1, h1, col, a=1.):
    k.poly([P(x, y, h0) for x, y in ring(d0, 4)]+[P(x, y, h1) for x, y in ring(d1, 4)][::-1], col, a=a)
def line_(k, d, h, col, w, a=1.): k.line([P(x, y, h) for x, y in ring(d, 3)], col, w, a)
def aisle(X, Y, d):
    """how far (feet) this seat is from the nearest aisle: they run straight up from the ice, like the real ones"""
    ax, ay = abs(X), Y-14.5
    if ax <= 72 and Y > 0: return min(abs(ax-a) for a in (12, 36, 60))
    if ay <= 0: return min(abs(Y-a) for a in (-9, 9))
    t = math.degrees(math.atan2(ax-72, ay)); return min(abs(t-a) for a in (14, 38, 62, 84))*math.pi/180*(28+d)
def bowl(k, d0, h0, d1, h1, rows, seed, lit0, lit1, up=0., empty=.05, who="people"):
    r = random.Random(seed); line = random.Random(seed+99); cols = [((255, 100, 30), 38), ((236, 80, 18), 14), ((34, 30, 34), 27), ((232, 230, 226), 9), ((110, 108, 116), 6), ((150, 70, 34), 6)]; C_, W_ = zip(*cols); skin = ((236, 190, 156), (198, 146, 110), (132, 92, 68))
    for j in range(rows-1, -1, -1):
        t = j/(rows-1); d, h = d0+(d1-d0)*t, h0+(h1-h0)*t; dd, dh = (d1-d0)/rows, (h1-h0)/rows; lit = lit0+(lit1-lit0)*t
        if who != "line": band(k, d, h-dh, d+dd, h, mix((6, 5, 8), (46, 43, 48), lit*.8))  # black seats, since 2019
        for X, Y in ring(d, 1.1) if who != "line" else ():                                                         # the steps
            if aisle(X, Y, d) < 1.7:
                x, y = P(X, Y, h-dh*.35); s = F/(ZC+Y); k.el(x, y, .8*s, .30*s, k=mix((7, 6, 9), (196, 184, 170), lit*(1-.22*abs(X)/200)*.72))
        for i, (X, Y) in enumerate(ring(d, 2.35)):
            if aisle(X, Y, d) < 2.5: continue
            if r.random() < empty: continue
            x, y = P(X+r.uniform(-.4, .4), Y, h+1.2); 
            if x < -4 or x > 484 or y > 325: continue
            s = F/(ZC+Y); side = 1-.22*abs(X)/200; q = lit*side*r.uniform(.72, 1.15); c = r.choices(C_, W_)[0]; hop = up*r.uniform(0, 1.6)*s
            if who == "none":                                             # an empty seat, its back catching the light
                k.line([(x-.75*s, y+.2*s), (x+.75*s, y+.2*s)], mix((7, 6, 9), (92, 86, 92), lit*side*.7), .55*s); r.choice(skin); continue
            if who == "line": v = line.randint(1, 255); k.el(x, y, 1.02*s+.3, 1.5*s+.3, k=(v, v, v)); k.el(x, y-2.0*s, .62*s+.3, .74*s+.3, k=(v, v, v)); r.choice(skin); continue
            k.el(x, y-hop, 1.02*s, 1.5*s, k=mix((7, 6, 9), c, q)); k.el(x, y-hop-2.0*s, .62*s, .74*s, k=mix((7, 6, 9), r.choice(skin), q*.95))
            if up and r.random() < .6: k.line([(x-.9*s, y-hop-.6*s), (x-1.2*s, y-hop-3.4*s)], mix((7, 6, 9), c, q), .5*s); k.line([(x+.9*s, y-hop-.6*s), (x+1.2*s, y-hop-3.4*s)], mix((7, 6, 9), c, q), .5*s)
def doors(k, at, d, h, lit):
    """the ways out to the concourse, at the foot of an aisle (degrees round the corner), with the light coming through"""
    for t in at:
        for side in (-1, 1):
            n, m = math.sin(math.radians(t)), math.cos(math.radians(t)); q = lambda u, v: P(side*(72+(28+d)*n+u*m), 14.5+(28+d)*m-u*n, h+v)
            k.poly([q(-3.6, 0), q(3.6, 0), q(3.6, 8.5), q(-3.6, 8.5)], (12, 10, 13), (66, 58, 62), .6); k.poly([q(-2.5, 0), q(2.5, 0), q(2.5, 6.6), q(-2.5, 6.6)], mix((10, 8, 10), (255, 214, 160), lit)); k.line([q(-2, 9.6), q(2, 9.6)], (232, 54, 34), 1., .9)
class Wall:
    """a wall right round the building, measured along it in feet"""
    def __init__(s, d): s.p = ring(d, .5); s.at = [0.]; [s.at.append(s.at[-1]+math.dist(a, b)) for a, b in zip(s.p, s.p[1:])]
    def spot(s, u, h):
        import bisect; i = max(1, min(len(s.at)-1, bisect.bisect_left(s.at, u))); a, b = s.p[i-1], s.p[i]; t = (u-s.at[i-1])/max(1e-6, s.at[i]-s.at[i-1]); return P(a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t, h)
def ribbon(k, d, h0, h1, first, off=0.):
    """a ribbon board: black, with the words going round it, an orange panel every other time"""
    band(k, d+.1, h0, d+.1, h1, (11, 10, 13)); w = Wall(d); c = k.c; cap = (h1-h0)*.56; t = C.Context(C.ImageSurface(C.FORMAT_ARGB32, 8, 8)); t.select_font_face("DejaVu Sans", C.FONT_SLANT_NORMAL, C.FONT_WEIGHT_BOLD); t.set_font_size(cap/.729); u = off
    while u < w.at[-1]:
        words = WORDS[0 if first else 1]; n = t.text_extents(words)[4]+7
        if first:
            U = [u+n*i/24 for i in range(25)]; k.poly([w.spot(v, h0+.35) for v in U]+[w.spot(v, h1-.35) for v in U[::-1]], (216, 72, 16)); k.poly([w.spot(v, h0+.35) for v in U]+[w.spot(v, h0*.6+h1*.4) for v in U[::-1]], (176, 50, 10), a=.6)
        t.move_to(3.5, 0); t.text_path(words); base = (h0+h1)/2-cap/2
        for kind, pt in t.copy_path_flat():
            if kind == C.PATH_MOVE_TO: c.move_to(*w.spot(u+pt[0], base-pt[1]))
            elif kind == C.PATH_LINE_TO: c.line_to(*w.spot(u+pt[0], base-pt[1]))
            elif kind == C.PATH_CLOSE_PATH: c.close_path()
        t.new_path(); k.col((26, 12, 8) if first else (244, 238, 230), .95); c.fill(); u += n; first = not first
    line_(k, d, h1, (74, 66, 70), .5); line_(k, d, h0, (74, 66, 70), .5)
WORDS = ("PHILADELPHIA", "LET'S GO FLYERS")
def pl(k, pts, col, w=1., a=1.): k.line([P(*p) for p in pts], col, w, a)
def circ(X, Y, r, n=48): return [(X+r*math.cos(i*2*math.pi/n), Y+r*math.sin(i*2*math.pi/n)) for i in range(n+1)]
def ice(k):
    R = [P(x, y) for x, y in ring(0, 2) if y >= 0]+[P(x, y) for x, y in reversed([(x, -y) for x, y in ring(0, 2) if y >= 0])]
    c = k.c; c.save(); c.move_to(*R[0]); [c.line_to(*p) for p in R[1:]]; c.close_path(); c.clip()
    k.poly([(-5, 190), (485, 190), (485, 325), (-5, 325)], k.lg(204, 318, (0, (124, 134, 154)), (.45, (104, 114, 136)), (1, (74, 82, 102))))
    for X in range(-90, 91, 30): x, y = P(X, 26); k.glow(x, y, 40, (255, 236, 214), .20, ry=9)
    x, y = P(0, 30); k.glow(x, y, 130, (255, 120, 50), .30, ry=20)
    for X, col, w in ((0, (206, 44, 46), 1.1), (-25, (44, 92, 190), 1.1), (25, (44, 92, 190), 1.1), (-89, (206, 44, 46), .4), (89, (206, 44, 46), .4)): k.poly([P(X-w, -44), P(X+w, -44), P(X+w, 44), P(X-w, 44)], col, a=.80)
    pl(k, circ(0, 0, 15), (44, 92, 190), 1.2, .9)
    for X in (-69, 69):
        for Y in (-22, 22): pl(k, circ(X, Y, 15), (206, 44, 46), 1., .75); x, y = P(X, Y); k.el(x, y, 1.8, 1.0, k=(206, 44, 46), a=.8)
    for X in (-20, 20):
        for Y in (-22, 22): x, y = P(X, Y); k.el(x, y, 1.7, .9, k=(206, 44, 46), a=.8)
    for s in (-1, 1): k.poly([P(s*(89-6*math.cos(t/12*math.pi-math.pi/2)), 6*math.sin(t/12*math.pi-math.pi/2)) for t in range(13)], (96, 160, 214), (206, 44, 46), .7, a=.85)
    c.restore()
def nets(k):
    for s in (-1, 1):
        q = 1.35; G = 89*s; B = (89+4.2)*s
        for i in range(7): Y = (-3+i)*q; pl(k, [(G, Y, 4*q), (B, Y, 0)], (226, 230, 238), .4, .6)
        for i in range(1, 5): t = i/5; pl(k, [(G+(B-G)*t, -3*q, 4*q*(1-t)), (G+(B-G)*t, 3*q, 4*q*(1-t))], (226, 230, 238), .4, .6)
        pl(k, [(G, -3*q, 0), (B, -3*q, 0), (B, 3*q, 0), (G, 3*q, 0)], (150, 24, 26), .9); pl(k, [(G, -3*q, 0), (G, -3*q, 4*q), (G, 3*q, 4*q), (G, 3*q, 0)], (232, 40, 38), 1.5)
def banner(k, x, y, w, h, t, cup=False):
    k.line([(x-w/2, y), (x+w/2, y)], (90, 84, 88), 1.); k.poly([(x-w/2+.6, y+.6), (x+w/2-.6, y+.6), (x+w/2-.6, y+h), (x, y+h+(0 if cup else 2.2)), (x-w/2+.6, y+h)], (240, 92, 26) if cup else (226, 222, 214), (20, 10, 8), .6)
    if cup:                                                   # Kevin's own drawing of the Cup
        im = Image.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cup.png")).convert("RGBA"); hh = h*.70; ww = hh*im.width/im.height
        k.poly([(x-w/2+1.6, y+1.6), (x+w/2-1.6, y+1.6), (x+w/2-1.6, y+h-1.2), (x-w/2+1.6, y+h-1.2)], (22, 14, 14)); k.pics.append((im, x-ww/2, y+2.2, ww, hh)); k.text(x, y+h*.865, t, 7.4, (255, 236, 214), "DejaVu Sans")
    else: k.poly([(x-w/2+.9, y+.9), (x+w/2-.9, y+.9), (x+w/2-.9, y+4.2), (x-w/2+.9, y+4.2)], (240, 92, 26)); k.text(x, y+h*.62, t, 9.2 if len(t) < 2 else 8, (28, 20, 20), "DejaVu Sans")
def board(k):
    """the center-hung scoreboard: the clock's own frame, a header over it and the deep sides. It stops right under the score line,
    so nearly the whole sheet of ice shows (Kevin's call: no ring round its foot, no flared screen). BOARD in themes/flyers.py has the same outline."""
    for x in (150, 210, 270, 330): k.line([(x, -4), (x, 34)], (58, 52, 58), 1.2)
    k.poly([(96, 62), (108, 58), (108, 210), (96, 202)], k.lg(0, 0, (0, (40, 24, 20)), (1, (20, 16, 18)), x0=96, x1=108), (10, 8, 9), .8); k.poly([(384, 62), (372, 58), (372, 210), (384, 202)], k.lg(0, 0, (0, (20, 16, 18)), (1, (40, 24, 20)), x0=372, x1=384), (10, 8, 9), .8)
    k.rr(132, 30, 216, 25, 3, (28, 24, 28), (10, 8, 9), 1.); k.rr(136, 33.5, 208, 18, 1.5, k.lg(33, 52, (0, (24, 13, 9)), (1, (14, 9, 8))), (104, 52, 28), .9)
    k.glow(240, 214, 130, O_, .16, ry=14); k.poly([(114, 55), (366, 55), (372, 61), (372, 209), (367, 213.4), (113, 213.4), (108, 209), (108, 61)], (32, 28, 32), (10, 8, 9), 1.2); k.rr(113, 60, 254, 151, 3, k.lg(60, 211, (0, (13, 10, 11)), (1, (26, 14, 10))), (84, 70, 68), 1.1)
    k.line([(122, 179), (358, 179)], (100, 50, 28), 1., .9); k.line([(115, 212.9), (365, 212.9)], O_, 1.2, .9)
    for x in (99.5, 104.5, 375.5, 380.5): k.rr(x-1.7, 203.6, 3.4, 3.8, .7, (56, 50, 54), (10, 8, 9), .6)       # the flame throwers, at the bottom corners
def arena(up=0., who="people"):
    k = K(); k.pics = []; k.poly([(-5, -5), (485, -5), (485, 325), (-5, 325)], (7, 6, 9))
    # roof steel
    for Y, a in ((150, .5), (110, .65), (70, .8), (30, 1.)):
        q = [P(X, Y, 131) for X in range(-300, 301, 24)]; w = [P(X+12, Y, 124) for X in range(-300, 300, 24)]
        k.line(q, (50, 45, 52), 1., a); k.line(w, (50, 45, 52), 1., a); [(k.line([q[i], w[i]], (42, 38, 44), .7, a), k.line([w[i], q[i+1]], (42, 38, 44), .7, a)) for i in range(len(w))]
    bowl(k, 76, 58, 126, 99, 19, 11, .34, .17, up, who=who); doors(k, (38, 62), 90, 70, .5)
    band(k, 126, 99, 127, 112, (12, 10, 14)); band(k, 74, 36, 74, 58, (16, 12, 14)); 
    pts = ring(73.8, 9)                                       # the suites, lit up, between two ribbon boards
    for h0, h1, col in ((46.5, 51.5, (255, 200, 130)),):
        r = random.Random(int(h0))
        for a, b in zip(pts, pts[1:]):
            u = r.uniform(.35, .85); f = lambda t: (a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t); k.poly([P(*f(.08), h0), P(*f(.92), h0), P(*f(.92), h1), P(*f(.08), h1)], mix((20, 13, 12), col, u))
            for _ in range(3): t = r.uniform(.15, .85); x, y = P(*f(t), h0+1.6); k.el(x, y, .9, 1.3, k=(22, 14, 14))
    ribbon(k, 73.4, 52.6, 58, True, 6.); ribbon(k, 73, 40, 45.4, False)
    bowl(k, 5, 5, 72, 37, 23, 5, .78, .42, up, who=who); doors(k, (62,), 47, 25.5, .55)
    # boards, glass, ice
    ice(k); band(k, 0, 0, 1.2, 3.6, (214, 210, 208)); r = random.Random(3); pts = ring(.6, 11)
    for a, b in zip(pts, pts[1:]):
        if r.random() < .55: k.poly([P(*a, .9), P(*b, .9), P(*b, 3), P(*a, 3)], r.choice(((236, 90, 26), (40, 36, 42), (60, 84, 150), (150, 40, 44), (120, 124, 132))), a=.7)
    line_(k, 0, .35, (240, 188, 44), 1.3); line_(k, 1.2, 3.6, (224, 52, 34), 1.2); G = [q for q in ring(1.2, 3) if q[1] > -16]; k.poly([P(*q, 3.6) for q in G]+[P(*q, 9.5) for q in G][::-1], (170, 196, 220), a=.10); k.line([P(*q, 9.5) for q in G], (196, 208, 220), .5, .45)
    for i, (X, Y) in enumerate(q for q in ring(1.2, 8) if q[1] > -16): k.line([P(X, Y, 3.6), P(X, Y, 9.5)], (190, 202, 214), .45, .35)
    nets(k)
    near = [(x, -y) for x, y in ring(0, 2) if y >= 0]; k.line([P(x, y, 3.6) for x, y in near if y < -10], (224, 52, 34), 1.8); k.line([P(x, y, 2.6) for x, y in near if y < -10], (214, 210, 208), 1.6, .9)
    # rafters: the Cups and the retired numbers
    for x, t, c in ((17, "1974", 1), (40, "1", 0), (59, "2", 0), (78, "4", 0), (402, "7", 0), (421, "16", 0), (440, "88", 0), (463, "1975", 1)): banner(k, x, 42, 25 if c else 14, 40 if c else 19, t, c)
    for X in (-150, -112, -74, 74, 112, 150):
        for Y in (60, 20):
            x, y = P(X, Y, 121)
            if x > 396: continue
            k.glow(x, y, 15, (255, 224, 190), .6); k.rr(x-3.4, y-1.1, 6.8, 2.2, 1, (255, 246, 226))
    board(k); return k
def crowd_line():
    """each one's place in the line at the doors, a pixel of the radio's screen at a time (0 where nobody's near). The floor and the
    steps round them, and the light they catch, go with whoever's nearest."""
    k = K(); k.c.set_antialias(C.ANTIALIAS_NONE); bowl(k, 76, 58, 126, 99, 19, 11, .34, .17, who="line"); bowl(k, 5, 5, 72, 37, 23, 5, .78, .42, who="line")
    line = np.asarray(k.out().convert("RGBA"))[..., 0]*(np.asarray(k.out())[..., 3] > 0); line = np.asarray(Image.fromarray(line.astype(np.uint8)).filter(ImageFilter.MaxFilter(3)))
    line = line.reshape(320, 2, 480, 2).max((1, 3))
    from scipy.ndimage import distance_transform_edt
    away, at = distance_transform_edt(line == 0, return_indices=True); return Image.fromarray(np.where(away < 14, line[at[0], at[1]], 0).astype(np.uint8))
if __name__ == "__main__":
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "themes", "flyers_assets"); os.makedirs(here, exist_ok=True); done = {}
    for up, who, name in ((0., "people", "arena.png"), (1., "people", "arena_up.png"), (0., "none", "arena_empty.png")):
        k = arena(up, who); pic = k.out()
        for im, x, y, w, h in k.pics:
            im = im.resize((round(w*2), round(h*2)), Image.LANCZOS); pic.alpha_composite(im, (round(x*2), round(y*2)))
        done[name] = pic; pic.convert("RGB").save(os.path.join(here, name))
    crowd_line().save(os.path.join(here, "crowd.png"))
