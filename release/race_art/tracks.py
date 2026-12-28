"""The tracks themselves: what's round each one, and in the middle of it. Read off maps and aerial photos, drawn the way his Daytona is."""
from engine import *
import numpy as np
HIS = os.path.join(HERE, "..", "..", "themes", "daytona_assets", "scene_day.png")
YEL, WHT = (250, 208, 50), (246, 246, 244)
SKIN = ((236, 190, 156), (198, 146, 110), (140, 96, 70))
FLAGS = ((214, 34, 44), (30, 70, 170), (250, 206, 40), (28, 28, 32), (246, 246, 244), (40, 150, 74))


def dark_sky(k, horizon, r):
    sky(k, (9, 11, 26), (34, 36, 66), horizon); [k.el(r.uniform(0, 480), r.uniform(0, min(150, horizon-20)), r.uniform(.3, .7), k=(226, 230, 246), a=r.uniform(.4, .9)) for _ in range(80)]; p = k.out(); return p
def sky(k, top, low, horizon):                                # (bluer than they look: his panel turns the red up)
    k.poly([(-2, -2), (482, -2), (482, horizon+2), (-2, horizon+2)], k.lg(0, horizon, (0, top), (1, low)))
def clouds(lift, seed=None, only=None):
    """the clouds out of his own Daytona (the feet of the low ones, which the stands hide there, melt into the haze)"""
    im = Image.open(HIS).convert("RGBA").crop((0, 0, 960, 338)); a = np.asarray(im).copy(); a[..., 3] = (a[..., 3]*np.clip((334-np.arange(338))/46., 0, 1)[:, None]**.8).astype(np.uint8); im = Image.fromarray(a, "RGBA"); out = Image.new("RGBA", (960, 640)); out.paste(im, (0, -lift*2)) if lift <= 0 else out.paste(im.crop((0, lift*2, 960, 338)), (0, 0)); return out
def ridge(k, y, amp, col, seed, step=9, rough=.35):
    r = random.Random(seed); ph = [r.uniform(0, 6.3) for _ in range(5)]; f = lambda x: y-amp*(.55+.30*math.sin(x/71+ph[0])+.22*math.sin(x/33+ph[1])+.10*math.sin(x/14.+ph[2])*rough*2)
    k.poly([(-4, y+60)]+[(x, f(x)) for x in range(-4, 490, step//2)]+[(486, y+60)], col); return f
def bumps(k, y, h, col, seed, wide=7., x0=-6, x1=486):
    """a line of trees a long way off"""
    r = random.Random(seed); x = x0
    while x < x1: w = r.uniform(.6, 1.4)*wide; k.el(x, y, w, h*r.uniform(.6, 1.25), mix(col, (30, 70, 60), r.random()*.35)); x += w*.8
def pole(k, t, x, y, tall, lamps=(236, 238, 240), glow=None, w=.7):
    a, b = t.P(x, y), t.P(x, y, tall); k.line([a, b], (148, 152, 160), w); z = t.scale(x, y)
    k.rr(b[0]-26*z-.6, b[1]-9*z-.6, 52*z+1.2, 14*z+1.2, .4, lamps)
    if glow: k.glow(b[0], b[1], 13, glow, .8)
def crew(k, t, spots, r):
    for (x, y) in spots:
        px, py = t.P(x, y); z = t.scale(x, y); w, h = max(2.2, 46*z), max(2.2, 34*z); c = r.choice(((250, 200, 40), (200, 30, 44), (34, 66, 160), (40, 134, 70), (240, 124, 32), (28, 28, 34), (246, 246, 244), (112, 62, 150), (90, 170, 210))); k.poly([(px-w/2, py-h), (px+w/2, py-h), (px+w/2, py), (px-w/2, py)], c, mix(c, (20, 20, 30), .5), .3)
def haulers(k, t, spots, r, n, long=74, wide=16, tall=15, big=1., gap=1.25):
    """the teams' trucks, nose to tail in a row from one spot to another"""
    (x0, y0), (x1, y1) = spots; d = math.dist(*spots); ux, uy = (x1-x0)/d, (y1-y0)/d; nx, ny = -uy, ux; order = sorted(range(n), key=lambda i: -t.depth(x0+(x1-x0)*(i+.5)/n, y0+(y1-y0)*(i+.5)/n))
    for i in order:
        cx, cy = x0+(x1-x0)*(i+.5)/n, y0+(y1-y0)*(i+.5)/n; w, l = d/n/gap/2, long*big/2; c = r.choice(((206, 40, 46), (34, 66, 160), (246, 246, 244), (28, 28, 34), (250, 200, 40), (40, 134, 70), (240, 124, 32), (246, 246, 244), (112, 62, 150), (90, 170, 210)))
        q = [(cx-ux*w-nx*l, cy-uy*w-ny*l), (cx+ux*w-nx*l, cy+uy*w-ny*l), (cx+ux*w+nx*l, cy+uy*w+ny*l), (cx-ux*w+nx*l, cy-uy*w+ny*l)]; t.block(k, q, tall*big, mix(c, (255, 255, 255), .42), c, line=mix(c, (20, 20, 30), .55))
def crowd_stand(k, t, base, rows, rise, deep, r, dark=.0, dots=3.4, struct=(150, 154, 164), cols=None, fill=.93, least=.62, aisles=9):
    """a stand full of people, seen from across the track. base: the foot of it, [(x, y)] in map feet, left to right; it goes back `deep` feet and up `rise`"""
    cols = cols or ((206, 40, 46), (34, 66, 160), (246, 246, 244), (246, 246, 244), (28, 28, 34), (250, 200, 40), (40, 134, 70), (240, 124, 32), (126, 188, 226), (112, 62, 150), (236, 128, 168))
    n = len(base); back = []
    for i, (x, y) in enumerate(base):
        a, b = base[max(0, i-1)], base[min(n-1, i+1)]; tx, ty = b[0]-a[0], b[1]-a[1]; m = math.hypot(tx, ty) or 1; o = (-ty/m, tx/m); o = o if t.view(*o)[1] > t.view(*(-o[0], -o[1]))[1] or True else (-o[0], -o[1]); back.append(o)
    L = lambda u, j: tuple(base[int(u)][c]+(base[min(n-1, int(u)+1)][c]-base[int(u)][c])*(u-int(u))+(back[int(u)][c]+(back[min(n-1, int(u)+1)][c]-back[int(u)][c])*(u-int(u)))*deep*j for c in (0, 1))
    pts = [i*(n-1)/72 for i in range(73)]; pts[-1] -= 1e-6; lo, hi = [t.P(*L(u, 0), 8) for u in pts], [t.P(*L(u, 1), 8+rise) for u in pts]; k.poly(lo+hi[::-1], mix(struct, (10, 12, 24), dark)); k.poly([t.P(*L(u, 0)) for u in pts]+lo[::-1], mix((206, 208, 214), (10, 12, 24), dark))
    for a in range(1, aisles):                                       # the steps
        u = a/aisles*(n-1); k.line([t.P(*L(u, v/6), 8+rise*v/6) for v in range(7)], mix((216, 214, 208), (10, 12, 24), dark), .9)
    for j in range(rows-1, -1, -1):
        v = (j+.5)/rows; ln = [t.P(*L(u, v), 8+rise*v) for u in pts]; tot = sum(math.dist(p, q) for p, q in zip(ln, ln[1:])); z = t.scale(*L(pts[36], v)); s = max(least, dots*z); x = r.random()*s
        while x < tot:
            u = x/tot*(n-1)*.99999; m = (u*aisles/(n-1)) % 1
            if .045 < m < .955 and r.random() < fill:
                px, py = t.P(*L(u, v), 8+rise*v); f = dark*r.uniform(.75, 1.1); shirt, face = r.choice(cols), r.choice(SKIN); CROWD["seats"].append((px-s*.5, py-s*1.35, px+s*.5, py+s*.5, None))
                if CROWD["in"]: k.rr(px-s*.42, py-s*.55, s*.84, s*1.0, s*.3, mix(shirt, (10, 12, 24), f)); k.el(px, py-s*.95, s*.36, s*.38, mix(face, (10, 12, 24), f))
            x += s*1.12
    k.line(hi, mix((236, 238, 242), (10, 12, 24), dark*.6), .7); return hi


# ======================================================================
def daytona(night=False):
    """From above the start/finish line, looking southeast: Lake Lloyd along the backstretch, the airport right behind it, the ocean on the skyline."""
    t = Track("daytona", 126.5, .60, 158, (31, 3), smooth=10); xy = np.array([t.view(*p) for p in t.pts]); i = int(np.argmin(xy[:, 1])); t.pts, t.tan, t.out, t.bank, t.bend = (np.roll(v, -i, 0) for v in (t.pts, t.tan, t.out, t.bank, t.bend)); A = t.A; r = random.Random(5)
    g = dict(verge=(120, 176, 92), back=(118, 170, 96), asph=(94, 97, 106), grooves=[(.14, .66, (78, 81, 90))], apron=(150, 153, 158), infield=(98, 174, 72), wall=(236, 238, 242), walltop=(250, 250, 250), lines=((.035, YEL, .9), (.965, (240, 240, 238), .5)))
    k = K(); h = t.horizon; heaven = dark_sky(K(), h, random.Random(31)) if night else None; sky(k, (101, 178, 234), (177, 234, 252), h); pic = k.out(); pic.alpha_composite(clouds(177-round(h))); pic = Image.new("RGBA", pic.size, (0, 0, 0, 0)) if night else pic; k = K()
    k.poly([(-2, h), (482, h), (482, 322), (-2, 322)], (126, 178, 100)); k.poly([(-2, h-2.2), (300, h-2.2), (330, h+.4), (-2, h+1.4)], (88, 156, 204)); k.line([(-2, h+1.4), (300, h+1.2)], (240, 230, 200), .7)          # the ocean, and the beach
    for x, w, q in ((14, 5, 9), (24, 7, 6), (40, 4, 12), (52, 8, 7), (66, 5, 10), (82, 6, 6), (392, 7, 5), (410, 5, 8), (436, 9, 5), (458, 6, 7)): k.rr(x, h+1-q, w, q+1, .4, r.choice(((240, 230, 210), (250, 244, 232), (226, 210, 188), (206, 218, 228)))); [k.line([(x+.8, h-q+2.2+e*1.8), (x+w-.8, h-q+2.2+e*1.8)], (150, 172, 190), .4) for e in range(int(q/2.2))]
    bumps(k, h+3.4, 2.6, (70, 124, 82), 3)
    for a, b in ((8200, 9200), (5600, 6400), (4300, 4700)): k.poly([t.V(-26000, a), t.V(26000, a), t.V(26000, b), t.V(-26000, b)], (114, 168, 92))
    for a, b, w in (((700, 775), (1290, 520), 210), ((845, 850), (1290, 660), 170), ((560, 905), (1290, 700), 90)): t.path(k, [A(*a), A(*b)], (190, 192, 194), w)                         # the airport
    t.path(k, [A(700, 775), A(1290, 520)], (246, 246, 244), 12, least=.25); t.runway = [A(1010, 641), A(700, 775)]
    t.block(k, [A(1000, 440), A(1055, 446), A(1052, 470), A(998, 464)], 60, (246, 248, 250), (196, 206, 218)); t.block(k, [A(1015, 470), A(1030, 472), A(1024, 520), A(1012, 518)], 44, (240, 243, 247), (190, 200, 214))
    for x, y in ((985, 500), (1040, 505), (1062, 480), (960, 540)): px, py = t.P(*A(x, y)); k.line([(px-3.2, py-.8), (px+3.2, py-.8)], (250, 250, 250), 1.2); k.line([(px+2.6, py-.8), (px+3.4, py-3)], (60, 110, 190), 1.1)
    t.lot(k, [A(905, 445), A(944, 472), A(918, 592), A(800, 662), A(756, 640)], r, gap=(20, 60), ground=(182, 184, 186)); t.lot(k, [A(1000, 385), A(1115, 380), A(1125, 435), A(1010, 440)], r, ground=(172, 174, 178)); t.lot(k, [A(560, 730), A(655, 720), A(690, 745), A(575, 780)], r, gap=(24, 60), ground=(182, 184, 186))
    for q in ([A(700, 735), A(795, 684), A(803, 700), A(706, 748)], [A(812, 690), A(925, 640), A(958, 572), A(984, 620), A(930, 665), A(820, 700)]): t.poly(k, q, (74, 136, 178))
    for q in ([A(1010, 200), A(1060, 190), A(1080, 300), A(1000, 320)], [A(960, 90), A(1120, 40), A(1129, 160), A(985, 160)]): t.lot(k, q, r, gap=(40, 60), ground=(120, 172, 98), full=.6)
    out = [A(740, 205), A(770, 150), A(850, 120), A(940, 130), A(1000, 260), A(985, 380), A(955, 470), A(930, 600), A(820, 690), A(700, 760), A(560, 790), A(470, 640), A(500, 520)]
    t.trees(k, [A(955, 330), A(975, 330), A(965, 470), A(945, 460)], r, gap=62); t.trees(k, [A(980, 150), A(1010, 160), A(1010, 330), A(985, 330)], r, gap=90); t.trees(k, [A(470, 650), A(500, 640), A(560, 760), A(520, 770)], r, gap=90); t.trees(k, [A(640, 740), A(700, 750), A(690, 800), A(620, 790)], r, gap=100)
    t.surface(k, g); near = [t.V(a, -t.view(*t.pts[0])[1]*0-1500+300) for a in (0,)]
    e = t.flat(-t.width/2-26); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()                                                                   # the infield
    for a in range(-32, 32, 2): k.poly([t.V(a*95, -1500), t.V(a*95+95, -1500), t.V(a*95+95, -640), t.V(a*95, -640)], (112, 188, 84))
    pave = (166, 169, 173); t.poly(k, [A(655, 300), A(770, 238), A(842, 282), A(846, 318), A(742, 420), A(660, 520), A(600, 590), A(560, 500), A(566, 470), A(600, 430)], pave)
    for q in t.m["roads"]: t.path(k, [tuple(p) for p in q], (150, 153, 158), 42)
    t.poly(k, [A(640, 420), A(700, 385), A(722, 400), A(690, 450), A(605, 535), A(592, 520)], (104, 180, 78))
    lake = [A(866, 326), A(903, 350), A(884, 392), A(835, 455), A(790, 520), A(745, 590), A(727, 622), A(690, 612), A(664, 600), A(700, 550), A(745, 470), A(790, 415), A(830, 365)]; t.poly(k, lake, (222, 214, 186), line=(222, 214, 186), w=1.6); t.poly(k, lake, (72, 146, 198)); t.poly(k, [A(858, 345), A(880, 358), A(800, 470), A(748, 545), A(735, 540), A(790, 455)], (112, 178, 218))
    t.campers(k, [A(782, 236), A(850, 205), A(930, 252), A(934, 306), A(872, 318), A(836, 286)], r, gap=(74, 62)); t.campers(k, [A(905, 335), A(925, 325), A(912, 372), A(890, 392)], r, gap=(70, 62)); t.campers(k, [A(712, 344), A(748, 316), A(802, 350), A(764, 392)], r, gap=(56, 54)); t.campers(k, [A(640, 548), A(700, 470), A(724, 486), A(664, 566)], r, gap=(74, 66)); t.campers(k, [A(545, 610), A(600, 640), A(690, 650), A(700, 664), A(620, 690), A(556, 660)], r, gap=(80, 66))
    for q, a in (([A(668, 362), A(677, 370), A(640, 420), A(630, 411)], 26), ([A(644, 402), A(652, 409), A(628, 440), A(619, 432)], 26), ([A(742, 256), A(754, 268), A(712, 318), A(700, 306)], 34), ([A(606, 402), A(614, 408), A(588, 438), A(579, 431)], 30)): t.block(k, q, a*1.3, (238, 240, 244), (168, 176, 190))
    pit = [tuple(p) for p in t.m["pit"]]; t.path(k, pit, (206, 208, 212), 78); mid = pit[2:-2]; off = [(x-t.u[0]*52, y-t.u[1]*52) for x, y in mid]; t.path(k, off, (246, 246, 244), 12, least=.8)
    n = 40; tot = [0]+list(np.cumsum([math.dist(p, q) for p, q in zip(pit, pit[1:])])); spots = [(np.interp(tot[-1]*(.12+.70*i/(n-1)), tot, [p[0] for p in pit])+t.u[0]*46, np.interp(tot[-1]*(.12+.70*i/(n-1)), tot, [p[1] for p in pit])+t.u[1]*46) for i in range(n)]; crew(k, t, sorted([q for q in spots if not 176 < t.P(*q)[0] < 300], key=lambda p: -t.depth(*p)), r)
    c.restore(); t.lines(k, g); t.wall(k, g, False)
    for f in (.20, .27, .34, .41, .48, .55, .62, .69, .76): x, y, *_ = t.at(f, t.width/2+70); pole(k, t, x, y, 230)
    pic.alpha_composite(k.out())
    if night:
        pic = lights(t, pic); heaven.alpha_composite(pic); pic = heaven; k = K(); [k.glow(*t.P(*t.at(f_, t.width/2+70)[:2], 230), 12, (255, 240, 206), .75) for f_ in (.20, .27, .34, .41, .48, .55, .62, .69, .76)]; w = random.Random(2)
        for x, z, q_ in ((14, 5, 9), (24, 7, 6), (40, 4, 12), (52, 8, 7), (66, 5, 10), (82, 6, 6), (392, 7, 5), (410, 5, 8), (436, 9, 5), (458, 6, 7)): [k.rr(x+w.uniform(.6, z-1.2), h-q_+w.uniform(1.6, q_), .8, .8, .1, (255, 222, 150), a=.95) for _ in range(5)]
        pic.alpha_composite(k.out())
    f = K(); t.wall(f, g, True); q = random.Random(9); sp = []
    for side in (-1, 1):
        for j in range(8):
            for i in range(15+j): u = i/14.; x = 240+side*(246-u*118); y = 285+j*7.4+20*u**1.3+q.uniform(-1.2, 1.2); y < 330 and sp.append((x+q.uniform(-2, 2), y, .94+.03*j))
    fans(f, q, sorted(sp, key=lambda p: p[1])); return t, pic, dim_front(f.out()) if night else f.out(), g


def talladega(night=False, fall=True):
    """Looking east over the tri-oval: campers everywhere, the old airfield's runways in the infield, the garages, and the mountains behind."""
    t = Track("talladega", 77.5, .60, 168, (33, 2), smooth=10); xy = np.array([t.view(*p) for p in t.pts]); i = (int(np.argmin(xy[:, 1]))+int(1320/t.length*N)) % N; t.pts, t.tan, t.out, t.bank, t.bend = (np.roll(v, -i, 0) for v in (t.pts, t.tan, t.out, t.bank, t.bend)); A = t.A; r = random.Random(8)
    leaf = ((62, 108, 58), (84, 128, 62), (104, 140, 66), (176, 142, 62), (190, 112, 52), (156, 84, 48)) if fall else ((44, 100, 54), (62, 122, 60), (84, 142, 70))
    g = dict(verge=(134, 172, 92), back=(128, 160, 92), asph=(98, 100, 107), grooves=[(.14, .68, (82, 84, 92))], apron=(156, 158, 162), infield=(118, 172, 78), wall=(236, 238, 242), walltop=(250, 250, 250), lines=((.035, YEL, .9), (.965, (240, 240, 238), .5)))
    k = K(); h = t.horizon; sky(k, (94, 170, 230), (185, 236, 248), h); pic = k.out(); pic.alpha_composite(clouds(196-round(h))); k = K()
    ridge(k, h+1, 15, (140, 166, 196), 4); ridge(k, h+3, 10, (108, 142, 162), 9, rough=.8); ridge(k, h+6, 6, (92, 128, 112) if not fall else (112, 124, 96), 12, rough=1.2); k.poly([(-2, h+4), (482, h+4), (482, 322), (-2, 322)], (144, 178, 100))
    for j, (y0, y1) in enumerate(((9000, 14000), (6200, 7400), (4600, 5300))): bumps(k, t.V(0, y0)[1], (2.2, 2.8, 3.4)[j], leaf[1+j % 3], 20+j, wide=(5, 7, 9)[j])
    for a, b in ((7600, 8800), (5500, 6100), (3900, 4400)): k.poly([t.V(-26000, a), t.V(26000, a), t.V(26000, b), t.V(-26000, b)], (166, 172, 104) if fall else (150, 186, 108))
    for a, b, w in (((975, 598), (1146, 382), 120), ((945, 585), (1110, 280), 90), ((905, 250), (1030, 470), 80)): t.path(k, [A(*a), A(*b)], (178, 180, 184), w)
    t.block(k, [A(1030, 330), A(1078, 296), A(1084, 308), A(1036, 342)], 60, (236, 238, 242), (176, 184, 196)); t.block(k, [A(895, 170), A(935, 160), A(938, 205), A(900, 215)], 50, (240, 242, 246), (180, 188, 200)); t.block(k, [A(1070, 330), A(1085, 322), A(1088, 330), A(1074, 340)], 45, (206, 70, 60), (150, 60, 56))
    for q, gp, f in (([A(1000, 640), A(1146, 520), A(1146, 700), A(960, 860), A(930, 760)], 330, .9), ([A(990, 20), A(1140, 0), A(1130, 120), A(1000, 100)], 330, .8), ([A(890, 480), A(925, 470), A(915, 640), A(890, 620)], 170, 1.), ([A(820, 760), A(900, 700), A(940, 770), A(860, 860)], 210, .9)): t.trees(k, q, r, gap=gp*.55, cols=leaf, tall=(52, 84), big=1.5, full=f)
    for q in ([A(700, 10), A(850, 5), A(850, 75), A(700, 90)], [A(870, 60), A(900, 40), A(1000, 130), A(900, 150)], [A(900, 540), A(980, 600), A(930, 700), A(900, 650)]): t.campers(k, q, r, gap=(110, 120), big=2.0)
    t.lot(k, [A(790, 165), A(850, 172), A(858, 215), A(815, 232)], r, gap=(26, 60), ground=(186, 188, 190)); t.lot(k, [A(815, 262), A(845, 262), A(858, 300), A(826, 300)], r, gap=(26, 60), ground=(186, 188, 190))
    haulers(k, t, (A(846, 440), A(874, 552)), r, 9, long=60, wide=60, big=1.7, gap=1.12); t.trees(k, [A(470, 700), A(620, 760), A(640, 840), A(470, 860)], r, gap=190, cols=leaf, big=1.5)
    t.surface(k, g); e = t.flat(-t.width/2-26); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()
    for a in range(-34, 34, 2): k.poly([t.V(a*100, -1700), t.V(a*100+100, -1700), t.V(a*100+100, -880), t.V(a*100, -880)], (130, 184, 88))
    dirt = (206, 188, 146); pave = (164, 167, 171)
    for a, b, w in (((752, 285), (740, 705), 58), ((773, 290), (812, 530), 60), ((752, 575), (835, 515), 40)): t.path(k, [A(*a), A(*b)], (196, 194, 184), w)
    for q in ([A(566, 310), A(628, 303), A(634, 432), A(690, 446), A(712, 470), A(694, 575), A(655, 590), A(585, 550), A(560, 440)],): t.poly(k, q, pave, line=pave, w=2.)
    t.poly(k, [A(652, 520), A(668, 514), A(660, 585), A(646, 574)], (130, 184, 88)); haulers(k, t, (A(604, 312), A(612, 428)), r, 13, long=80, wide=16, big=1.5, gap=1.2); haulers(k, t, (A(672, 460), A(684, 560)), r, 11, long=80, wide=16, big=1.5, gap=1.2)
    for q in ([(632, 180), (742, 192)], [(640, 240), (738, 250)], [(690, 185), (680, 290)], [(760, 640), (850, 560)], [(690, 655), (850, 660)], [(715, 340), (735, 420)], [(700, 610), (790, 700)]): t.path(k, [A(*p) for p in q], dirt, 26)
    for q, gp in (([A(628, 172), A(690, 158), A(748, 182), A(742, 296), A(690, 292), A(630, 262)], (72, 76)), ([A(708, 330), A(738, 322), A(738, 430), A(712, 425)], (74, 78)), ([A(766, 600), A(820, 545), A(852, 560), A(856, 640), A(820, 690), A(760, 702)], (72, 76)), ([A(658, 648), A(735, 612), A(735, 698), A(700, 690)], (76, 78)), ([A(760, 320), A(772, 312), A(800, 520), A(764, 565)], (84, 92)), ([A(645, 318), A(700, 312), A(700, 425), A(652, 425)], (88, 92)), ([A(782, 330), A(806, 420), A(826, 500), A(818, 505)], (84, 92))): t.campers(k, q, r, gap=gp, big=1.75)
    for x, y in ((700, 230), (725, 380), (800, 610), (690, 660), (668, 200), (830, 600), (660, 370)):                                             # flags up on the campers
        a, b = t.P(*A(x, y)), t.P(*A(x, y), 150); z = t.scale(*A(x, y)); k.line([a, b], (240, 240, 240), .5); k.poly([b, (b[0]+88*z, b[1]+10*z), (b[0]+86*z, b[1]+52*z), (b[0], b[1]+44*z)], r.choice(FLAGS[:4]))
    for q, a in (([A(566, 326), A(577, 326), A(578, 392), A(567, 392)], 34), ([A(606, 520), A(630, 514), A(634, 540), A(612, 546)], 40)): t.block(k, q, a*1.35, (244, 246, 248), (172, 182, 196))
    pit = [tuple(p) for p in t.m["pit"]]; t.path(k, pit, (208, 210, 214), 82); t.path(k, [(x-t.u[0]*56, y-t.u[1]*56) for x, y in pit[1:-1]], WHT, 12, least=.8); tot = [0]+list(np.cumsum([math.dist(p, q) for p, q in zip(pit, pit[1:])])); n = 40; f = lambda i, c: np.interp(tot[-1]*(.14+.72*i/(n-1)), tot, [p[c] for p in pit])+t.u[c]*50
    crew(k, t, sorted([q for q in [(f(i, 0), f(i, 1)) for i in range(n)] if not 176 < t.P(*q)[0] < 300], key=lambda p: -t.depth(*p)), r); c.restore(); t.lines(k, g); t.wall(k, g, False)
    pic.alpha_composite(k.out()); f = K(); t.wall(f, g, True); q = random.Random(4); sp = []
    for side in (-1, 1):
        for j in range(8):
            for i in range(15+j): u = i/14.; x = 240+side*(246-u*112); y = 284+j*7.4+21*u**1.3+q.uniform(-1.2, 1.2); y < 330 and sp.append((x+q.uniform(-2, 2), y, .94+.03*j))
    fans(f, q, sorted(sp, key=lambda p: p[1])); return t, pic, f.out(), g


def bristol(night=True):
    """Inside the bowl: concrete, high banks, trucks packed into the infield, and people all the way round. The clock's on the big screen that hangs over the middle."""
    t = Track("bristol", 60.5, .60, 58, (28, 8), smooth=3, fit=(26, 454, 219, 314)); xy = np.array([t.view(*p) for p in t.pts]); near = [i for i in range(N) if xy[i, 1] < xy[:, 1].min()+26]; i = min(near, key=lambda i: abs(xy[i, 0]-t.mid[0])); t.pts, t.tan, t.out, t.bank, t.bend = (np.roll(v, -i, 0) for v in (t.pts, t.tan, t.out, t.bank, t.bend)); r = random.Random(11); d = .42 if night else 0.
    g = dict(verge=(92, 94, 102), back=(150, 152, 158), asph=(204, 201, 194), grooves=[(.10, .52, (168, 165, 160)), (.62, .84, (186, 183, 177))], apron=(120, 122, 128), infield=(74, 77, 86), wall=(240, 240, 242), walltop=(214, 40, 46), curb=(246, 246, 244), lines=((.03, WHT, .8), (.975, (240, 240, 238), .5)))
    k = K(); h = t.horizon; top = 74
    if night: sky(k, (8, 11, 30), (28, 36, 70), 190); [k.el(r.uniform(0, 480), r.uniform(0, 110), r.uniform(.3, .7), k=(226, 230, 246), a=r.uniform(.4, .9)) for _ in range(70)]
    else: sky(k, (101, 178, 234), (177, 234, 252), 190); day = k.out(); day.alpha_composite(clouds(64)); k = K()
    ridge(k, top+4, 16, (22, 26, 46) if night else (112, 150, 134), 6); not night and ridge(k, top+22, 13, (92, 134, 100), 16); k.poly([(-2, top+44), (482, top+44), (482, 210), (-2, 210)], (22, 26, 46) if night else (92, 134, 100)); k.poly([(-2, 205), (482, 205), (482, 322), (-2, 322)], (66, 70, 90) if night else (134, 138, 150))
    def ringat(o, step=8, lo=-.35):
        """the stands' foot, o feet outside the track, left to right round the far side"""
        ids = [i for i in range(0, N, 4) if t.view(*t.out[i])[1] > lo]; ids = sorted(ids, key=lambda i: (i-ids[0]) % N); br = max(range(len(ids)), key=lambda j: (ids[j]-ids[j-1]) % N); ids = ids[br:]+ids[:br]; q = [tuple(t.pts[i]+t.out[i]*(t.width/2+o)) for i in ids]; return q if t.view(*q[0])[0] < t.view(*q[-1])[0] else q[::-1]
    base = ringat(26); peak = crowd_stand(k, t, base, 21, 168, 170, r, dark=d*.62, dots=5.2, struct=(116, 120, 134), least=1.5, aisles=15); up = ringat(214); hi = crowd_stand(k, t, [(x, y) for x, y in up], 1, 40, 6, r, dark=d*.5, dots=5, struct=(168, 172, 186), least=1.5, fill=0., aisles=1); hi = crowd_stand2(k, t, ringat(222), 13, 150, 150, 110, r, d*.80)
    rim = [(x, y) for x, y in hi]; k.poly(rim+[(x, y-5.5) for x, y in rim][::-1], (226, 229, 236) if not night else (150, 156, 176)); k.line([(x, y-5.5) for x, y in rim], (250, 250, 252) if not night else (214, 220, 240), .9)
    for a in range(3, len(rim)-3, 5): x, y = rim[a]; k.line([(x, y-5), (x, y-13)], (190, 194, 204), .5); k.poly([(x, y-13), (x+5, y-12), (x+4.6, y-9), (x, y-9.6)], FLAGS[a % 6])
    for (x0, x1) in ((22, 60), (420, 458)): pass
    t.surface(k, g, inner=12, wall_h=14); e = t.flat(-t.width/2-12); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()
    pit = [tuple(p) for p in t.m["pit"]]; t.path(k, pit, (116, 118, 126), 46); t.path(k, pit, (226, 224, 218), 20); q = lambda a, b, h_=0.: t.V(a, b, h_); Vv = lambda a, b: t.unview(a+t.mid[0], b+t.mid[1])
    t.poly(k, [Vv(-352, -118), Vv(352, -118), Vv(400, 0), Vv(352, 112), Vv(-352, 112), Vv(-400, 0)], (58, 61, 70))
    haulers(k, t, (Vv(-300, 66), Vv(300, 66)), r, 21, long=66, big=1., gap=1.18); haulers(k, t, (Vv(-318, -20), Vv(318, -20)), r, 22, long=66, big=1., gap=1.18)
    t.block(k, [Vv(-392, -30), Vv(-340, -34), Vv(-340, 34), Vv(-392, 30)], 26, (236, 238, 242), (178, 186, 200)); t.block(k, [Vv(336, -36), Vv(392, -30), Vv(392, 28), Vv(336, 34)], 26, (236, 238, 242), (178, 186, 200))
    n = 34; crew(k, t, [p for p in [Vv(-330+660*i/(n-1), 134) for i in range(n)]], r); c.restore(); t.lines(k, g, inner=12); t.wall(k, g, False, h=11, fence=20)
    pic = k.out()
    if not night: day.alpha_composite(pic); pic = day
    if night:                                                          # the lights: the concrete glows, the rest falls away
        a = np.asarray(pic).astype(np.float32); m = Image.new("L", (960, 640), 0); from PIL import ImageDraw; ImageDraw.Draw(m).polygon([(x*2, y*2) for x, y in t.edge(t.width/2)], fill=255); m = np.asarray(m.filter(ImageFilter.GaussianBlur(5)), np.float32)[..., None]/255; low = np.array([.70, .72, .92]); a[..., :3] = a[..., :3]*(low*(1-m)+np.array([.96, .95, .93])*m); pic = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
    f = K(); t.wall(f, g, True, h=11, fence=18)
    for x0, sx in ((14, 1), (466, -1)):                                # two of the four masts the screen hangs from, and its cables
        f.line([(x0-3, 206), (x0-1.2*sx, 22)], (96, 102, 122), .8); f.line([(x0+3, 206), (x0+1.2*sx, 22)], (96, 102, 122), .8); [f.line([(x0-3+(1.6*a/12), 206-184*a/12), (x0+3-(1.6*a/12), 206-184*(a+1)/12)], (96, 102, 122), .5) for a in range(12)]
        for tx, ty in ((240-sx*108, 30), (240-sx*133, 57)): f.line([(x0, 24), (tx, ty)], (120, 126, 148), .7)
        for a in range(3): f.rr(x0-7+a*5, 15, 4, 4, .6, (250, 246, 226)); night and f.glow(x0-5+a*5, 17, 15, (255, 240, 206), .55)
    q = random.Random(6); sp = []
    for side in (-1, 1):
        for j in range(8):
            for i in range(14+j): u = i/13.; x = 240+side*(246-u*104); y = 282+j*7.4+22*u**1.3+q.uniform(-1.2, 1.2); y < 330 and sp.append((x+q.uniform(-2, 2), y, .94+.03*j))
    fans(f, q, sorted(sp, key=lambda p: p[1])); fr = f.out()
    if night: a = np.asarray(fr).astype(np.float32); a[..., :3] *= np.where(np.arange(640)[:, None, None] > 420, np.array([.62, .64, .84]), 1.); fr = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
    return t, pic, fr, g


def crowd_stand2(k, t, base, rows, foot, rise, deep, r, dark):
    """the upper deck: a stand that starts `foot` feet up"""
    P = t.P; t.P = lambda x, y, h=0.: P(x, y, h+foot)
    try: return crowd_stand(k, t, base, rows, rise, deep, r, dark=dark, dots=5.2, struct=(100, 104, 120), least=1.45, aisles=15)
    finally: del t.P


def martinsville(night=False, fall=True):
    """The paper clip: long straights, tight flat turns with concrete in them, the railroad right behind the backstretch and the hills in color."""
    t = Track("martinsville", 112.2, .66, 56, (12, 0), smooth=3, fit=(24, 456, 219, 315)); xy = np.array([t.view(*p) for p in t.pts]); near = [i for i in range(N) if xy[i, 1] < xy[:, 1].min()+20]; i = min(near, key=lambda i: abs(xy[i, 0]-t.mid[0])); t.pts, t.tan, t.out, t.bank, t.bend = (np.roll(v, -i, 0) for v in (t.pts, t.tan, t.out, t.bank, t.bend)); A = t.A; r = random.Random(3); Vv = lambda a, b: t.unview(a+t.mid[0], b+t.mid[1])
    leaf = ((70, 112, 56), (118, 136, 58), (206, 164, 54), (222, 124, 44), (188, 72, 44), (232, 178, 62), (92, 122, 60)) if fall else ((46, 104, 54), (62, 126, 60), (86, 146, 70))
    g = dict(verge=(116, 158, 84), back=(140, 144, 150), asph=(112, 114, 121), grooves=[(.10, .55, (96, 98, 106))], apron=(130, 132, 138), infield=(78, 81, 89), wall=(240, 240, 242), walltop=(250, 250, 250), curb=(246, 246, 244), lines=((.03, WHT, .7), (.975, (240, 240, 238), .5)))
    k = K(); h = t.horizon; heaven = dark_sky(K(), h+4, random.Random(32)) if night else None; sky(k, (99, 176, 232), (184, 236, 250), h); pic = k.out(); pic.alpha_composite(clouds(226-round(h))) if h > 60 else None; pic = Image.new("RGBA", pic.size, (0, 0, 0, 0)) if night else pic; k = K()
    ridge(k, h+3, 9, (146, 170, 190), 7); ridge(k, h+9, 9, (124, 146, 140) if not fall else (156, 138, 112), 2); k.poly([(-2, h+8), (482, h+8), (482, 322), (-2, 322)], (136, 170, 92))
    for y0, y1, gp, bg in ((4300, 6200, 150, 1.5), (2900, 3700, 104, 1.3)): wood2 = [Vv(-9000, y0), Vv(9000, y0), Vv(9000, y1), Vv(-9000, y1)]; t.trees(k, wood2, r, gap=gp, cols=leaf, tall=(50, 80), big=bg)
    wood = lambda q, gp=46, f=1.: t.trees(k, q, r, gap=gp, cols=leaf, tall=(44, 72), big=1.0, full=f)
    wood([Vv(-3600, 1560), Vv(3600, 1560), Vv(4200, 2350), Vv(-4200, 2350)], 66); t.poly(k, [Vv(-1500, 1000), Vv(300, 960), Vv(500, 1460), Vv(-1700, 1560)], (158, 184, 100)); t.campers(k, [Vv(-1350, 1060), Vv(150, 1010), Vv(300, 1400), Vv(-1500, 1480)], r, gap=(96, 92), full=.72, big=1.25)
    wood([Vv(420, 900), Vv(2600, 700), Vv(2700, 1580), Vv(560, 1560)], 46); wood([Vv(-2400, 800), Vv(-1500, 900), Vv(-1700, 1580), Vv(-2700, 1580)], 46)
    t.campers(k, [Vv(-820, 640), Vv(300, 600), Vv(330, 860), Vv(-900, 900)], r, gap=(66, 70), full=.85, big=1.15)
    rail = [A(1040, 0), A(1012, 38), A(985, 82), A(955, 138), A(925, 192), A(902, 240), A(880, 292), A(855, 345), A(830, 400), A(811, 450), A(796, 500), A(785, 550), A(779, 600), A(782, 660), A(792, 720), A(808, 790), A(830, 864)]; t.path(k, rail, (158, 146, 130), 34); t.path(k, rail, (96, 88, 82), 15); [t.path(k, [(x+t.u[0]*o, y+t.u[1]*o) for x, y in rail], (206, 208, 214), 1.6, least=.35) for o in (-4, 4)]
    t.rail = rail; wood([A(878, 332), A(900, 300), A(830, 470), A(812, 520), A(800, 600), A(792, 600), A(800, 505), A(840, 410)], 40)
    t.poly(k, [A(818, 250), A(846, 256), A(773, 446), A(745, 435)], (66, 69, 78)); haulers(k, t, (A(832, 262), A(764, 432)), r, 26, long=52, big=1.05, gap=1.2)
    t.lot(k, [A(470, 100), A(690, 85), A(700, 110), A(640, 180), A(560, 175), A(480, 140)], r, gap=(13, 26), ground=(158, 160, 162), big=1.3); t.lot(k, [A(500, 640), A(630, 625), A(650, 715), A(560, 705)], r, gap=(13, 26), ground=(158, 160, 162), big=1.3); t.lot(k, [A(622, 625), A(718, 622), A(738, 690), A(660, 750)], r, gap=(13, 26), ground=(150, 152, 156), big=1.3)
    outw = lambda a, b, o: [tuple(t.pts[i % N]+t.out[i % N]*(t.width/2+o)) for i in range(int(a*N), int(b*N), 5)]
    crowd_stand(k, t, outw(.215, .335, 14)[::-1], 13, 60, 84, r, dots=4.2, least=1.4, aisles=7); crowd_stand(k, t, outw(.665, .80, 14)[::-1], 13, 60, 84, r, dots=4.2, least=1.4, aisles=7); crowd_stand(k, t, outw(.40, .60, 12)[::-1], 4, 16, 24, r, dots=4, least=1.35, aisles=12)
    t.surface(k, g, inner=10, wall_h=12)
    b = t.bend/np.percentile(t.bend, 90)                             # the concrete in the turns
    for i in range(0, N, 2):
        v = min(1., max(0., (b[i]-.35)/.3))
        if v > .05: j = i+2.4; p = lambda e, o: t.P(*t.at(e/N, -t.width/2+t.width*o)[:3]); k.poly([p(i, .0), p(j, .0), p(j, .60*v), p(i, .60*v)], (210, 205, 194)); k.poly([p(i, .12), p(j, .12), p(j, .40*v), p(i, .40*v)], (186, 181, 172)) if v > .4 else None
    e = t.flat(-t.width/2-10); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()
    pit = [tuple(p) for p in t.m["pit"]]; t.path(k, pit, (126, 128, 135), 40); t.path(k, [(x+t.u[0]*17, y+t.u[1]*17) for x, y in pit[14:-3]], (214, 212, 206), 9); t.poly(k, [Vv(-392, -58), Vv(360, -58), Vv(420, 0), Vv(392, 62), Vv(-392, 62), Vv(-430, 0)], (62, 65, 74))
    haulers(k, t, (Vv(-372, 26), Vv(-60, 26)), r, 13, long=46, big=.95, gap=1.18); haulers(k, t, (Vv(70, 26), Vv(372, 26)), r, 13, long=46, big=.95, gap=1.18); t.block(k, [Vv(-44, 4), Vv(50, 4), Vv(50, 46), Vv(-44, 46)], 40, (238, 240, 244), (150, 160, 178)); haulers(k, t, (Vv(-388, -36), Vv(-130, -36)), r, 11, long=34, big=.85, gap=1.2); haulers(k, t, (Vv(120, -36), Vv(388, -36)), r, 11, long=34, big=.85, gap=1.2)
    c.restore(); t.lines(k, g, inner=10); t.wall(k, g, False, h=9, fence=16); [pole(k, t, *(t.at(f_, t.width/2+118)[:2]), 120) for f_ in (.24, .31, .42, .50, .58, .69, .77)]; pic.alpha_composite(k.out())
    if night: pic = lights(t, pic, inner=10., near=.52); heaven.alpha_composite(pic); pic = heaven; k = K(); [k.glow(*t.P(*t.at(f_, t.width/2+118)[:2], 120), 15, (255, 240, 206), .8) for f_ in (.24, .31, .42, .50, .58, .69, .77)]; pic.alpha_composite(k.out())
    f = K(); t.wall(f, g, True, h=9, fence=16); q = random.Random(12); sp = []
    for side in (-1, 1):
        for j in range(8):
            for i in range(14+j): u = i/13.; x = 240+side*(246-u*104); y = 283+j*7.4+22*u**1.3+q.uniform(-1.2, 1.2); y < 330 and sp.append((x+q.uniform(-2, 2), y, .94+.03*j))
    fans(f, q, sorted(sp, key=lambda p: p[1])); return t, pic, dim_front(f.out()) if night else f.out(), g


def watkins_glen(night=False, fall=False):
    """The road course, looking east from the front straight: The 90, up through the Esses, the bus stop, the carousel and back, in the woods and hills."""
    t = Track("watkins_glen", 94, .74, 104, (5, 0), smooth=5, fit=(12, 470, 219, 315)); A = t.A; line = A(642, 170); i = int(np.argmin(np.hypot(*(t.pts-np.array(line)).T))); t.pts, t.tan, t.out, t.bank, t.bend = (np.roll(v, -i, 0) for v in (t.pts, t.tan, t.out, t.bank, t.bend)); r = random.Random(7)
    leaf = ((46, 104, 56), (58, 118, 60), (76, 134, 66), (98, 148, 74), (52, 110, 74))
    g = dict(verge=(112, 168, 84), back=(112, 168, 84), asph=(92, 95, 104), grooves=[(.30, .70, (78, 81, 90))], apron=(92, 95, 104), infield=(112, 172, 82), wall=(104, 172, 222), walltop=(150, 204, 240), curb=(112, 172, 82), lines=((.02, WHT, .5), (.98, WHT, .5)))
    k = K(); h = t.horizon; sky(k, (97, 174, 232), (182, 236, 250), h); pic = k.out(); pic.alpha_composite(clouds(196-round(h))); k = K(); Vv = lambda a, b: t.unview(a+t.mid[0], b+t.mid[1])
    ridge(k, h+2, 11, (134, 166, 186), 21); ridge(k, h+5, 9, (104, 146, 134), 14); ridge(k, h+9, 7, (84, 134, 88), 5); k.poly([(-2, h+8), (482, h+8), (482, 322), (-2, 322)], (126, 174, 92))
    k.poly([(-2, h+3.5), (64, h+3.8), (92, h+5.6), (-2, h+8.2)], (96, 160, 206))                                                  # Seneca Lake
    for j, (a, b, x0, x1, c) in enumerate(((9000, 12000, -26000, 26000, (146, 186, 100)), (6600, 7800, -9000, 2000, (190, 188, 112)), (4700, 5600, -1500, 9000, (156, 190, 102)), (3300, 4000, -8000, -2200, (186, 184, 108)), (2500, 3100, 1500, 6000, (150, 188, 98)))): k.poly([t.V(x0, a), t.V(x1, a), t.V(x1, b), t.V(x0, b)], c)
    wood = lambda q, gp=110, f=1., big=1.25: t.trees(k, q, r, gap=gp, cols=leaf, tall=(52, 84), big=big, full=f)
    for y0, y1, gp in ((7800, 8900, 330), (5700, 6500, 260), (4100, 4600, 200)): wood([Vv(-14000, y0), Vv(14000, y0), Vv(14000, y1), Vv(-14000, y1)], gp, .85, 1.7)
    wood([Vv(-5200, 1750), Vv(-1500, 1850), Vv(-1500, 3100), Vv(-6200, 3100)], 150); wood([Vv(700, 1900), Vv(2300, 1850), Vv(2700, 2450), Vv(700, 2450)], 140); wood([Vv(2700, 1500), Vv(5600, 1500), Vv(6000, 3000), Vv(3100, 2900)], 160)
    for x, y in ((970, 216), (973, 231)): p = A(x, y); w = 38; t.block(k, [(p[0]+w*math.cos(a), p[1]+w*math.sin(a)) for a in [i*math.pi/5 for i in range(10)]], 62, (206, 230, 246), (120, 178, 220))                   # the two water tanks
    wood([A(735, 575), A(765, 580), A(830, 665), A(870, 690), A(880, 800), A(740, 780), A(728, 700)], 66); wood([A(930, 330), A(1000, 330), A(1010, 580), A(945, 580)], 90); wood([A(560, 600), A(640, 560), A(650, 760), A(560, 780)], 110)
    for q in t.m["roads"]: q = [tuple(p) for p in q]; t.path(k, q, (226, 230, 226), 66); t.path(k, q, (112, 115, 123), 52)
    wood([A(690, 500), A(780, 522), A(764, 540), A(716, 540)], 70, 1.); wood([A(668, 500), A(712, 520), A(712, 720), A(676, 720)], 150, .45)
    t.campers(k, [A(600, 345), A(622, 345), A(630, 430), A(600, 430)], r, gap=(80, 84), big=1.7); t.campers(k, [A(662, 352), A(752, 356), A(770, 440), A(704, 420)], r, gap=(80, 84), full=.8, big=1.7); t.campers(k, [A(870, 690), A(930, 690), A(945, 800), A(910, 810)], r, gap=(80, 84), big=1.7)
    for p in ((880, 60), (905, 90), (940, 130), (955, 170)): wood([A(p[0], p[1]), A(p[0]+26, p[1]), A(p[0]+26, p[1]+26), A(p[0], p[1]+26)], 80)
    t.surface(k, g, inner=5, wall_h=4); e = t.flat(-t.width/2-5, step=1); c = k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip()
    pave = (92, 95, 104); t.poly(k, [A(680, 76), A(740, 76), A(744, 214), A(680, 212)], pave); t.poly(k, [A(660, 220), A(748, 214), A(750, 278), A(676, 282)], pave); t.poly(k, [A(645, 288), A(748, 284), A(772, 312), A(700, 318), A(648, 318)], (158, 161, 164))
    t.poly(k, [A(694, 316), A(745, 313), A(768, 332), A(740, 340), A(690, 336)], (216, 202, 162)); t.path(k, [A(747, 30), A(748, 215)], (176, 178, 180), 34); t.path(k, [A(630, 292), A(915, 272)], (176, 178, 180), 38)
    for q in ([A(790, 120), A(816, 116), A(826, 150), A(798, 150)], [A(845, 215), A(888, 222), A(902, 264), A(850, 266)], [A(860, 285), A(902, 285), A(904, 430), A(866, 430)], [A(808, 420), A(862, 430), A(868, 600), A(836, 590)], [A(866, 600), A(896, 580), A(896, 640), A(866, 648)], [A(752, 100), A(780, 100), A(784, 145), A(752, 145)]): t.campers(k, q, r, gap=(80, 84), full=.85, big=1.7)
    wood([A(836, 236), A(850, 236), A(856, 410), A(842, 410)], 62, 1.); wood([A(812, 60), A(850, 92), A(858, 150), A(840, 142), A(822, 92)], 66, 1.); wood([A(766, 60), A(800, 60), A(806, 90), A(770, 92)], 66, 1.)
    t.poly(k, [A(890, 518), A(916, 514), A(922, 592), A(898, 590)], (150, 153, 158))
    for n, col in enumerate(((44, 104, 190), (246, 246, 244), (208, 40, 46))): t.poly(k, [A(894, 526+n*12), A(912, 524+n*12), A(913, 533+n*12), A(895, 535+n*12)], col)                    # the painted runoff at the bus stop
    haulers(k, t, (A(698, 86), A(700, 205)), r, 15, long=86, wide=16, big=1.6, gap=1.2); haulers(k, t, (A(725, 86), A(727, 205)), r, 15, long=86, wide=16, big=1.6, gap=1.2)
    for q, a in (([A(666, 232), A(676, 229), A(708, 262), A(699, 271)], 34), ([A(818, 160), A(826, 157), A(838, 180), A(831, 184)], 28), ([A(757, 184), A(774, 184), A(774, 198), A(757, 198)], 30), ([A(768, 318), A(778, 330), A(790, 354), A(778, 356)], 34)): t.block(k, q, a*1.5, (244, 246, 248), (166, 180, 198))
    pit = [tuple(p) for p in t.m["pit"]]; t.path(k, pit, (150, 153, 158), 46); n = 34; f0, f1 = A(655, 96), A(650, 236); crew(k, t, [q for q in [(f0[0]+(f1[0]-f0[0])*i/(n-1), f0[1]+(f1[1]-f0[1])*i/(n-1)) for i in range(n)] if not 176 < t.P(*q)[0] < 300], r); c.restore(); t.lines(k, g, inner=5)
    for o in (t.width/2+20, -t.width/2-20): q = t.flat(o, step=1); k.line(q+[q[0]], (236, 240, 244), 1.5); k.line([(x, y-.5) for x, y in q+[q[0]]], (84, 158, 214), 1.)                              # the sky-blue rails
    pic.alpha_composite(k.out()); f = K(); q = random.Random(31); sp = []
    for side in (-1, 1):
        for j in range(7):
            for i in range(11+j): u = i/11.; x = 240+side*(246-u*(74 if side < 0 else 120)); y = (292 if side < 0 else 290)+j*7.4+20*u**1.3+q.uniform(-1.2, 1.2); y < 330 and sp.append((x+q.uniform(-2, 2), y, .94+.03*j))
    fans(f, q, sorted(sp, key=lambda p: p[1])); return t, pic, f.out(), g


ALL = {"daytona": daytona, "talladega": talladega, "bristol": bristol, "martinsville": martinsville, "watkins_glen": watkins_glen}
