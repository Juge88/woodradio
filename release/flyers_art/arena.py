"""Draws the Flyers' arena from an upper-deck seat at center ice, in true perspective (feet in, screen pixels out):
   python3 release/flyers_art/arena.py   -> themes/flyers_assets/arena.png and arena_up.png (the crowd on its feet)
Needs cairocffi. The seat (F, HI, Y0, ZC) must match radio/rink.py, which puts the players on this ice."""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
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
def bowl(k, d0, h0, d1, h1, rows, seed, lit0, lit1, up=0., empty=.05):
    r = random.Random(seed); cols = [((255, 100, 30), 40), ((236, 80, 18), 14), ((34, 30, 34), 24), ((232, 230, 226), 9), ((110, 108, 116), 6), ((150, 70, 34), 7)]; C_, W_ = zip(*cols); skin = ((236, 190, 156), (198, 146, 110), (132, 92, 68))
    for j in range(rows-1, -1, -1):
        t = j/(rows-1); d, h = d0+(d1-d0)*t, h0+(h1-h0)*t; dd, dh = (d1-d0)/rows, (h1-h0)/rows; lit = lit0+(lit1-lit0)*t
        band(k, d, h-dh, d+dd, h, mix((6, 5, 8), (52, 46, 52), lit*.8)); per = 0.
        pts = ring(d, 2.35); per = 0
        for i, (X, Y) in enumerate(pts):
            per += 2.35
            if per % 46 < 3.4: continue
            if r.random() < empty: continue
            x, y = P(X+r.uniform(-.4, .4), Y, h+1.2); 
            if x < -4 or x > 484 or y > 325: continue
            s = F/(ZC+Y); side = 1-.22*abs(X)/200; q = lit*side*r.uniform(.72, 1.15); c = r.choices(C_, W_)[0]; hop = up*r.uniform(0, 1.6)*s
            k.el(x, y-hop, 1.02*s, 1.5*s, k=mix((7, 6, 9), c, q)); k.el(x, y-hop-2.0*s, .62*s, .74*s, k=mix((7, 6, 9), r.choice(skin), q*.95))
            if up and r.random() < .6: k.line([(x-.9*s, y-hop-.6*s), (x-1.2*s, y-hop-3.4*s)], mix((7, 6, 9), c, q), .5*s); k.line([(x+.9*s, y-hop-.6*s), (x+1.2*s, y-hop-3.4*s)], mix((7, 6, 9), c, q), .5*s)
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
    """the center-hung scoreboard: the clock's own frame, a header over it, the deep sides and an orange ring under it"""
    for x in (150, 210, 270, 330): k.line([(x, -4), (x, 34)], (58, 52, 58), 1.2)
    k.poly([(96, 62), (108, 58), (108, 217), (96, 207)], k.lg(0, 0, (0, (40, 24, 20)), (1, (20, 16, 18)), x0=96, x1=108), (10, 8, 9), .8); k.poly([(384, 62), (372, 58), (372, 217), (384, 207)], k.lg(0, 0, (0, (20, 16, 18)), (1, (40, 24, 20)), x0=372, x1=384), (10, 8, 9), .8)
    k.rr(132, 30, 216, 25, 3, (28, 24, 28), (10, 8, 9), 1.); k.rr(136, 33.5, 208, 18, 1.5, k.lg(33, 52, (0, (24, 13, 9)), (1, (14, 9, 8))), (104, 52, 28), .9)
    k.poly([(114, 55), (366, 55), (372, 61), (372, 214), (366, 220), (114, 220), (108, 214), (108, 61)], (32, 28, 32), (10, 8, 9), 1.2); k.rr(113, 60, 254, 155, 3, k.lg(60, 215, (0, (13, 10, 11)), (1, (26, 14, 10))), (84, 70, 68), 1.1)
    k.line([(122, 179), (358, 179)], (100, 50, 28), 1., .9); k.line([(116, 217.8), (364, 217.8)], O_, 1.6, .9); k.glow(240, 220, 130, O_, .16, ry=16)
def arena(up=0.):
    k = K(); k.pics = []; k.poly([(-5, -5), (485, -5), (485, 325), (-5, 325)], (7, 6, 9))
    # roof steel
    for Y, a in ((150, .5), (110, .65), (70, .8), (30, 1.)):
        q = [P(X, Y, 131) for X in range(-300, 301, 24)]; w = [P(X+12, Y, 124) for X in range(-300, 300, 24)]
        k.line(q, (50, 45, 52), 1., a); k.line(w, (50, 45, 52), 1., a); [(k.line([q[i], w[i]], (42, 38, 44), .7, a), k.line([w[i], q[i+1]], (42, 38, 44), .7, a)) for i in range(len(w))]
    bowl(k, 76, 58, 126, 99, 19, 11, .34, .17, up); 
    band(k, 126, 99, 127, 112, (12, 10, 14)); band(k, 74, 36, 74, 58, (16, 12, 14)); 
    pts = ring(73.8, 9)                                       # suites: two bands of lit boxes between the bowls
    for h0, h1, col in ((38, 43.5, (255, 196, 124)), (51.5, 56.5, (250, 178, 108))):
        r = random.Random(int(h0))
        for a, b in zip(pts, pts[1:]):
            u = r.uniform(.25, .75); f = lambda t: (a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t); k.poly([P(*f(.08), h0), P(*f(.92), h0), P(*f(.92), h1), P(*f(.08), h1)], mix((20, 13, 12), col, u))
            for _ in range(3): t = r.uniform(.15, .85); x, y = P(*f(t), h0+1.6); k.el(x, y, .9, 1.3, k=(22, 14, 14))
    band(k, 73, 45, 73, 50, (190, 62, 12)); line_(k, 73, 50, (255, 142, 66), .8); line_(k, 73, 45, (120, 36, 8), .8)
    for i, (X, Y) in enumerate(ring(72.9, 3)):
        if i % 8 < 4: a, b = P(X, Y, 46), P(X, Y, 49); k.line([a, b], (255, 196, 130) if i % 8 in (1, 2) else (255, 120, 40), 1.1, .9)
    bowl(k, 5, 5, 72, 37, 23, 5, .78, .42, up)
    # boards, glass, ice
    ice(k); band(k, 0, 0, 1.2, 3.6, (214, 210, 208)); r = random.Random(3); pts = ring(.6, 11)
    for a, b in zip(pts, pts[1:]):
        if r.random() < .55: k.poly([P(*a, .9), P(*b, .9), P(*b, 3), P(*a, 3)], r.choice(((236, 90, 26), (40, 36, 42), (60, 84, 150), (150, 40, 44), (120, 124, 132))), a=.7)
    line_(k, 0, .35, (240, 188, 44), 1.3); line_(k, 1.2, 3.6, (250, 104, 34), 1.2); G = [q for q in ring(1.2, 3) if q[1] > -16]; k.poly([P(*q, 3.6) for q in G]+[P(*q, 9.5) for q in G][::-1], (170, 196, 220), a=.10); k.line([P(*q, 9.5) for q in G], (196, 208, 220), .5, .45)
    for i, (X, Y) in enumerate(q for q in ring(1.2, 8) if q[1] > -16): k.line([P(X, Y, 3.6), P(X, Y, 9.5)], (190, 202, 214), .45, .35)
    nets(k)
    near = [(x, -y) for x, y in ring(0, 2) if y >= 0]; k.line([P(x, y, 3.6) for x, y in near if y < -10], (250, 104, 34), 1.8); k.line([P(x, y, 2.6) for x, y in near if y < -10], (214, 210, 208), 1.6, .9)
    # rafters: the Cups and the retired numbers
    for x, t, c in ((17, "1974", 1), (40, "1", 0), (59, "2", 0), (78, "4", 0), (402, "7", 0), (421, "16", 0), (440, "88", 0), (463, "1975", 1)): banner(k, x, 42, 25 if c else 14, 40 if c else 19, t, c)
    for X in (-150, -112, -74, 74, 112, 150):
        for Y in (60, 20):
            x, y = P(X, Y, 121)
            if x > 396: continue
            k.glow(x, y, 15, (255, 224, 190), .6); k.rr(x-3.4, y-1.1, 6.8, 2.2, 1, (255, 246, 226))
    board(k); return k
if __name__ == "__main__":
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "themes", "flyers_assets"); os.makedirs(here, exist_ok=True)
    for up, name in ((0., "arena.png"), (1., "arena_up.png")):
        k = arena(up); pic = k.out()
        for im, x, y, w, h in k.pics:
            im = im.resize((round(w*2), round(h*2)), Image.LANCZOS); pic.alpha_composite(im, (round(x*2), round(y*2)))
        pic.convert("RGB").save(os.path.join(here, name))
