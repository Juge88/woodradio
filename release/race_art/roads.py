"""The road courses, from the air: the whole lap in one look, with the place it's in round it."""
from scene import *


class Air(Track):
    """over a road course: the start/finish line stays where it really is, and there's only a rail along the edge. Buildings stand up straight (see stands.High)"""
    def __init__(s, name, bearing, width, reach, fit, smooth=5, **kw): Track.__init__(s, name, bearing, reach, width, (3, 3), fit=fit, smooth=smooth, line=MAPS[name]["finish"], **kw); s.right = 1
    P = High.P


def rails(s, col, base=(240, 243, 247), out=16):
    """the rail either side of the road"""
    t, k = s.t, s.k
    for o in (t.width/2+out, -t.width/2-out): q = t.flat(o, step=1); q += [q[0]]; k.line(q, base, 1.4); k.line([(x, y-.4) for x, y in q], col, .7)


def curbs(s, spans, cols=((206, 34, 44), (246, 246, 244)), wide=9., step=2):
    """painted curbs: [(from, to, which side)], how far round the lap"""
    t, k = s.t, s.k; hi = t.width/2
    for a, b, side in spans:
        i0, i1 = int(a*N), int(b*N)
        for n, i in enumerate(range(i0, i1, step)): f = lambda j, o: t.P(*t.at(j/N, side*(hi+o))[:3]); k.poly([f(i, 0), f(i+step, 0), f(i+step, wide), f(i, wide)], cols[n % len(cols)])


def road_track(s, inner=5, wall_h=4):
    s.inner = inner; s.t.surface(s.k, s.g, inner=inner, wall_h=wall_h); e = s.t.flat(-s.t.width/2-inner, step=1); c = s.k.c; c.save(); c.move_to(*e[0]); [c.line_to(*q) for q in e[1:]]; c.close_path(); c.clip(); s.inside = True


def band(s, a, b, side, o0, o1, col):
    """paint alongside the road: from one spot on the photo round to another, side +1 outside the lap or -1 inside, o0 to o1 feet off the edge"""
    t = s.t; at = lambda q: int(np.argmin(np.hypot(*(t.pts-np.array(s.A(*q))).T))); i0, i1 = at(a), at(b); i1 += N if i1 < i0 else 0; n = i1-i0; hi = t.width/2; fade = lambda i: min(1., (i-i0)/(n*.16+1), (i1-i)/(n*.16+1))
    e = lambda i, o: t.P(*t.at(i/N, side*(hi+o*fade(i)))[:3]); s.k.poly([e(i, o0) for i in range(i0, i1+1)]+[e(i, o1) for i in range(i1, i0-1, -1)], col)


Air.words = Stands.words


def cota(night=False, fall=False):
    """Austin from over turn one: up the hill, back through the esses, the tower with its red ribbons, and red, white and blue run-offs with stars on them"""
    t = Air("cota", 352, 92, .95, (8, 472, 182, 274)); road = (84, 86, 94); g = dict(verge=(184, 174, 124), back=(184, 174, 124), asph=road, grooves=[(.30, .70, (72, 74, 82))], apron=road, infield=(158, 170, 98), wall=(240, 240, 242), walltop=(250, 250, 250), curb=(158, 170, 98), lines=((.03, WHT, .5), (.97, WHT, .5))); s = Scene(t, g, night, fall, seed=60, low=(222, 230, 242)); A, k, r = t.A, s.k, s.r
    oak = ((92, 118, 66), (108, 132, 72), (78, 104, 62), (126, 140, 80)); red, white, blue = (206, 40, 46), (246, 246, 244), (34, 58, 128)
    s.hills((6, (150, 172, 190), 12, .5), (4.5, (150, 168, 140), 5, .9)); s.land((180, 172, 116)); s.city([(76, 6, 10, "box"), (82, 6, 17, "point"), (88, 6, 24, "step"), (94, 7, 14, "box"), (101, 6, 21, "box"), (107, 6, 29, "point"), (113, 7, 17, "box"), (120, 9, 11, "dome"), (130, 6, 13, "box")], s.h+2, (152, 170, 198))
    s.fields((8000, 11000, -20000, 20000, (170, 168, 108)), (5600, 6800, -9000, 1000, (194, 182, 126)), (4400, 5200, 0, 9000, (166, 166, 104)))
    for y0, y1, q in ((7600, 9200, 330), (5000, 5700, 230), (3300, 4200, 190)): s.belt(y0, y1, q, 1.5, .6, cols=oak)
    s.water(s.px((478, 128), (520, 78), (560, 116), (620, 124), (592, 150), (500, 142)), (92, 128, 128), (160, 154, 108)); s.water(s.px((290, 300), (298, 232), (346, 206), (364, 216), (346, 252), (326, 284)), (92, 128, 128), (160, 154, 108), lines=4)
    t.lot(k, s.px((570, 30), (830, -10), (860, 90), (650, 104)), r, gap=(70, 74), ground=(196, 186, 142), full=.5); s.haze(30, .34); s.wood(s.box(-4200, -2050, 200, 2600), 170, .55, 1.4, oak); s.wood(s.box(1950, 4200, -300, 2000), 170, .5, 1.4, oak); pylon(k)
    Y = lambda y: 450+(y-450)*.8667; far = [(829, 324), (866, 339), (893, 349), (929, 322), (954, 299), (988, 315), (1014, 323), (1083, 308), (1107, 294), (1196, 187), (1222, 155), (1225, 145), (1212, 138), (1194, 143), (1013, 195), (893, 221), (806, 235)]; s.road([A(x, Y(y)) for x, y in far], 84, (232, 232, 230)); s.road([A(x, Y(y)) for x, y in far], 66, (112, 114, 122))                                   # the rest of the full circuit
    s.camp(s.px((745, 470), (850, 430), (920, 500), (850, 590), (720, 570)), s.px((900, 500), (960, 480), (1000, 600), (920, 660)), gap=(80, 84), full=.75, big=1.5)
    road_track(s); s.pave(s.px((305, 420), (390, 382), (470, 440), (545, 520), (560, 590), (520, 580), (400, 500)), (168, 166, 162)); s.pave(s.px((640, 300), (740, 285), (760, 330), (740, 380), (690, 370), (670, 330)), (170, 168, 164))
    s.wood(s.px((470, 330), (520, 312), (540, 372), (500, 400), (452, 366)), 120, .35, 1.1, oak); s.pave(s.px((506, 402), (524, 386), (546, 394), (548, 420), (524, 426)), red); [s.pave(s.px((509+i*3, 404+i*3), (524+i, 390+i*3), (543-i, 397+i*3), (544-i*2, 416-i)), (226, 90, 84) if i % 2 else (176, 34, 42)) for i in range(4)]                      # the amphitheater
    f_ = lambda q, h, roof=(246, 247, 249), wall=(204, 210, 220): t.block(k, s.px(*q), h, roof, wall, line=(150, 156, 170))
    f_(((352, 455), (500, 545), (496, 558), (347, 468)), 60); f_(((400, 412), (430, 398), (446, 420), (416, 434)), 40, (224, 226, 232)); s.trucks(A(352, 432), A(494, 520), 20, long=84); s.trucks(A(400, 440), A(520, 516), 16, long=84); s.camp(s.px((470, 460), (530, 480), (560, 540), (520, 530)), gap=(70, 74), big=1.4)
    p = [A(x, Y(y)) for x, y in ((381, 373), (303, 415), (299, 426), (302, 438), (316, 451), (441, 549), (511, 604), (585, 660))]; s.pit(*p); t.path(k, p, (150, 152, 158), 46); n = 34; f0, f1 = A(322, Y(446)), A(505, Y(590)); crew(k, t, [(f0[0]+(f1[0]-f0[0])*i/(n-1), f0[1]+(f1[1]-f0[1])*i/(n-1)) for i in range(n)], r); s.inhabit(); k.c.restore()
    for (a, b), side in ((((604, 372), (470, 424)), 1), (((600, 520), (640, 500)), 1), (((716, 432), (800, 336)), 1), (((622, 502), (704, 452)), -1), (((690, 326), (640, 372)), 1), (((588, 640), (586, 560)), 1)):                                           # the run-offs: red, white and blue
        for o0, o1, c in ((3, 26, blue), (26, 40, white), (40, 72, red)): band(s, a, b, side, o0, o1, c)
    a_, b_ = t.view(*A(596, 262)); f5 = lambda u, v: t.unview(a_+u, b_+v); t.poly(k, [f5(-150, -40), f5(150, -40), f5(150, 130), f5(-150, 130)], blue); t.poly(k, [f5(-60+(62 if i % 2 == 0 else 25)*math.sin(i*math.pi/5), 45+(62 if i % 2 == 0 else 25)*math.cos(i*math.pi/5)) for i in range(10)], white); [t.poly(k, [f5(30+i*40, -40), f5(70+i*40, -40), f5(70+i*40, 130), f5(30+i*40, 130)], c) for i, c in enumerate((red, white, red))]                      # the star at turn twelve
    t.lines(k, g, inner=5); rails(s, (178, 186, 198));
    def stand(q, h, rows, seed):
        """people on a bank of seats: the low edge first, left to right"""
        a, b, c, d = s.px(*q); rr = random.Random(seed); k.poly([t.P(*a, 6), t.P(*b, 6), t.P(*c, h), t.P(*d, h)], (150, 154, 166)); L = lambda u, v: (a[0]+(b[0]-a[0])*u+(d[0]-a[0])*v, a[1]+(b[1]-a[1])*u+(d[1]-a[1])*v)
        for j in range(rows-1, -1, -1):
            v = (j+.5)/rows; x0, x1 = t.P(*L(0, v), 6+(h-6)*v), t.P(*L(1, v), 6+(h-6)*v); m = max(4, int(math.dist(x0, x1)/1.5))
            for i in range(m):
                if rr.random() < .9: x, y = x0[0]+(x1[0]-x0[0])*(i+.5)/m, x0[1]+(x1[1]-x0[1])*(i+.5)/m; CROWD["seats"].append((x-.7, y-1.8, x+.7, y+.7, None)); c_, f = rr.choice(CARS), rr.choice(SKIN); CROWD["in"] and (k.rr(x-.6, y-.7, 1.2, 1.4, .4, c_), k.el(x, y-1.2, .5, None, f))
    stand(((527, 344), (578, 402), (592, 396), (541, 338)), 46, 6, 3); stand(((800, 332), (846, 332), (846, 314), (800, 314)), 40, 5, 4); f_(((550, 262), (620, 258), (620, 274), (550, 278)), 50); f_(((626, 254), (706, 250), (706, 264), (626, 268)), 46)
    q = ((337, 506), (396, 546), (386, 562), (326, 522)); f_(q, 44, (214, 60, 56)); f_(((270, 412), (292, 398), (300, 410), (278, 424)), 50)
    # the tower: a white stair with a deck on top, and the ribbons coming down off it like tail lights
    x, y = t.P(*A(553, 437)); top = y-29; k.rr(x-1.4, top, 2.8, y-top, .4, (238, 240, 246), (128, 134, 150), .35); [k.line([(x-1.3, y-3-i*3.), (x+1.3, y-4.5-i*3.)], (150, 156, 170), .35) for i in range(8)]; k.poly([(x-5.4, top+2.8), (x+5.4, top+2.8), (x+4.4, top-1.2), (x-4.4, top-1.2)], (246, 247, 250), (128, 134, 150), .4); k.rr(x-4.6, top-3.4, 9.2, 2.4, .5, (110, 130, 160))
    for i, d in enumerate((-4.2, -2.8, -1.4, 0, 1.4)): k.curve((x+d*.7, top-3.6), [(x+d*.8-1.3, top+9, x+d-3., top+20, x+d*2.2-9., y-2)], None, red if i % 2 == 0 else (232, 70, 66), 1.)
    dry = [(184, 174, 124), (180, 172, 116)]; S = lambda *q: [s.spot(*p) for p in q]
    s.ferris(30, 252, 17); s.solid_.append(S((8, 256), (52, 256), (52, 232), (8, 232))); bleachers(k, r, 60, 243, 112, 262, 6, 1.7, 2.5); bleachers(k, r, 122, 196, 158, 191, 4, 1.7, 2.3); s.banks(S((250, 268), (290, 246), (330, 226), (396, 216), (404, 232), (330, 268)), S((400, 236), (482, 228), (482, 268), (330, 268)), grass=dry)
    s.fill(S((0, 268), (0, 236), (60, 246), (150, 268)), grass=dry, tall=17, mix_=(.2, .5, .3)); s.fill(S((70, 186), (200, 182), (200, 172), (70, 172)), grass=dry, tall=17, big=2.9); s.fill(S((300, 172), (482, 168), (482, 178), (300, 180)), grass=dry, tall=17, big=3.); s.wood(S((66, 186), (120, 180), (120, 172), (66, 172)), 170, .6, 1.4, oak)
    pic, _ = s.pic, s.pic.alpha_composite(k.out()); s.carts(); return t, pic, hillside(t, random.Random(61), grass=(172, 170, 100), rail=(206, 40, 46), hats="cowboy"), g


def sonoma(night=False, fall=False):
    """Wine country in July: gold hills with dark oaks on them, rows of vines, sheep up on the slope, and a road that climbs away and comes back down"""
    t = Air("sonoma", 212, 96, .86, (8, 472, 190, 268), smooth=5); road = (92, 94, 102); gold = (222, 190, 112); g = dict(verge=(206, 186, 112), back=(206, 186, 112), asph=road, grooves=[(.30, .70, (78, 80, 88))], apron=road, infield=(204, 188, 112), wall=(240, 240, 242), walltop=(250, 250, 250), curb=(204, 188, 112), lines=((.03, WHT, .5), (.97, WHT, .5))); s = Scene(t, g, night, fall, seed=62, low=(232, 232, 236), cloud=168, down_to=132); A, k, r = t.A, s.k, s.r; oak = ((62, 92, 54), (74, 104, 58), (54, 82, 50)); base = 196; k.poly([(-2, s.h-1), (482, s.h-1), (482, 322), (-2, 322)], (206, 190, 148))
    for x, b, w, h, c in ((90, 176, 260, 60, (196, 184, 146)), (250, 176, 300, 74, (204, 188, 146)), (420, 176, 280, 66, (196, 182, 142))): hump(k, x, b, w, h, c, much=.10)
    hills = ((40, base, 300, 74, gold), (176, base, 270, 60, (214, 180, 104)), (300, base, 290, 70, (226, 194, 116)), (440, base, 280, 82, (218, 184, 106)), (110, base, 210, 40, (228, 198, 122)), (236, base, 200, 34, (220, 188, 110)), (374, base, 220, 44, (230, 200, 124)), (480, base, 190, 46, (222, 190, 112)))
    for q in hills[:4]: hump(k, *q)
    def tree(x, y, z): k.el(x+z*.3, y, z*1.25, z*.35, (150, 120, 70), a=.5); k.el(x, y-z*.7, z, z*.78, mix(oak[2], (20, 40, 40), .25)); k.el(x-z*.18, y-z*.9, z*.74, z*.54, r.choice(oak))
    for _ in range(46): x, y = r.uniform(66, 482), r.uniform(140, 168); tree(x, y, r.uniform(1.2, 2.3))
    for q in hills[4:]: hump(k, *q)
   
    for q, tilt in ((((330, 184), (392, 160), (424, 168), (372, 190)), .5), (((84, 186), (122, 164), (150, 168), (124, 190)), -.5)):                                   # the vineyards
        c = k.c; k.poly(q, (170, 160, 96)); c.save(); c.move_to(*q[0]); [c.line_to(*a) for a in q[1:]]; c.close_path(); c.clip(); [k.line([(a, 200), (a+tilt*60, 150)], (70, 122, 58), 1.2) for a in np.arange(60, 460, 3.1)]; c.restore()
    for _ in range(30): x, y = r.uniform(66, 482), r.uniform(172, 189); tree(x, y, r.uniform(1.7, 3.))
    for _ in range(26): x, y = r.gauss(284, 20), r.gauss(177, 4); k.el(x, y, 1.15, .8, (250, 248, 242)); k.el(x+1.1, y-.3, .45, .4, (60, 56, 60))                                                                 # the sheep
    k.poly([(-2, 188), (482, 188), (482, 322), (-2, 322)], k.lg(186, 206, (0, (214, 186, 112, 0)), (1, (208, 188, 112, 255)))); s.haze(1, 0); pylon(k)
    s.pave(s.px((80, 40), (240, 120), (300, 60), (180, 0)), (190, 180, 158)); t.path(k, s.px((0, 430), (180, 540), (420, 560), (640, 640), (800, 712), (900, 720), (1040, 780)), (190, 182, 164), 60); s.wood(s.px((130, 270), (170, 380), (300, 470), (440, 560), (420, 580), (280, 500), (150, 400), (110, 280)), 80, .7, 1.2, ((74, 110, 62), (92, 126, 68)))
    s.camp(s.px((150, 460), (260, 540), (200, 560), (120, 490)), s.px((690, 700), (780, 720), (760, 770), (660, 740)), gap=(64, 68), full=.8, big=1.5); t.lot(k, s.px((840, 740), (1000, 780), (1030, 830), (900, 860)), r, gap=(28, 54), ground=(190, 184, 172), full=.8)
    road_track(s); old = (150, 150, 152); s.road(s.px((224, 292), (290, 264), (370, 268), (440, 306), (486, 360), (530, 402), (584, 410), (632, 380), (642, 340), (610, 306), (540, 272), (450, 228), (380, 190)), 62, old); s.road(s.px((290, 150), (420, 200), (560, 276), (700, 350), (760, 392), (820, 440), (1000, 552)), 74, (166, 166, 168))
    grass = (150, 172, 88); [s.pave(s.px(*q), grass) for q in (((240, 300), (330, 280), (420, 320), (460, 370), (400, 386), (300, 376)), ((500, 420), (560, 426), (610, 480), (580, 520), (540, 520), (450, 410)), ((350, 110), (420, 170), (560, 250), (520, 256), (400, 200)), ((620, 250), (690, 300), (860, 390), (830, 400), (640, 280)))]; s.wood(s.px((250, 170), (330, 190), (440, 240), (430, 252), (320, 214), (240, 190)), 60, .8, 1.1, ((92, 122, 66), (112, 136, 74)), (30, 48))
    s.pave(s.px((770, 480), (850, 500), (960, 570), (1030, 700), (1010, 740), (930, 700), (830, 620)), (178, 178, 178)); t.block(k, s.px((838, 505), (944, 571), (932, 590), (827, 522)), 34, (246, 247, 249), (200, 206, 216), line=(150, 156, 170)); s.trucks(A(836, 560), A(920, 620), 14, long=70); s.trucks(A(944, 604), A(990, 706), 14, long=64); t.block(k, s.px((966, 572), (982, 572), (1030, 706), (1014, 712)), 26, (120, 126, 140), (176, 180, 190)); t.block(k, s.px((740, 470), (770, 470), (770, 492), (740, 492)), 34, (206, 60, 52), (240, 238, 232))
    t.path(k, [tuple(p) for p in t.m["pit"]], (150, 152, 158), 42); s.stuffed = dict(grass=[(204, 188, 112), (150, 172, 88)], mix_=(.4, .4, .2)); n = 34; f0, f1 = A(868, 512), A(1008, 640); crew(k, t, [(f0[0]+(f1[0]-f0[0])*i/(n-1), f0[1]+(f1[1]-f0[1])*i/(n-1)) for i in range(n)], r); s.inhabit(); k.c.restore(); t.lines(k, g, inner=5); rails(s, (196, 204, 214))
    s.camp(s.px((560, 130), (700, 190), (860, 290), (900, 350), (820, 300), (680, 220)), gap=(66, 70), full=.7, big=1.5)
    dry = [(206, 186, 112), (208, 188, 112), (204, 188, 112), (211, 187, 112), (213, 186, 112)]; S = lambda *q: [s.spot(*p) for p in q]
    s.rows(S((78, 210), (112, 213), (112, 203), (84, 199)), 26, (170, 160, 96), (70, 122, 58), 1.1); s.fill(S((180, 219), (206, 218), (214, 204), (176, 206)), grass=dry, tall=9, mix_=(0, 1, 0)); s.banks(S((20, 196), (90, 192), (210, 206), (214, 194), (110, 188), (20, 188)), S((236, 186), (470, 196), (470, 188), (236, 180)), S((66, 246), (200, 250), (300, 262), (360, 256), (360, 270), (60, 270)), S((430, 262), (482, 266), (482, 216), (440, 206)), S((0, 214), (0, 268), (60, 268), (40, 226)), grass=dry)
    bleachers(k, r, 118, 212, 176, 217, 4, 1.7, 2.4, (170, 160, 130)); s.fill(S((300, 262), (420, 254), (430, 268), (300, 270)), grass=dry, tall=17, mix_=(.7, .2, .1))
    pic, _ = s.pic, s.pic.alpha_composite(k.out()); s.carts(); return t, pic, hillside(t, random.Random(63), grass=(212, 184, 106), rail=(120, 60, 110), hats="straw"), g


def carrier(s, at, way, long=1100, big=1., crew_=False):
    """an aircraft carrier tied up: at, a spot on the ground; way, a compass bearing for its bow"""
    t, k = s.t, s.k; b = math.radians(way); f = (math.sin(b), math.cos(b)); q = lambda a, c, h=0.: t.P(at[0]+f[0]*a*big+f[1]*c*big, at[1]+f[1]*a*big-f[0]*c*big, h*big); L = long/2; hull = (128, 138, 152); deck = (92, 98, 110)
    base = [(L*.97, 0), (L*.80, 56), (-L*.94, 62), (-L, 40), (-L, -40), (-L*.94, -62), (L*.80, -56)]; top = [(L, 22), (L*.94, 66), (L*.30, 78), (-L*.10, 132), (-L*.62, 128), (-L*.70, 88), (-L, 84), (-L, -78), (-L*.55, -100), (-L*.20, -104), (L*.02, -78), (L*.94, -62), (L, -34)]; H = 74
    n = len(base); c = (0, 0); sides = sorted(range(n), key=lambda i: -t.depth(*(at[j]+(f[0], f[1])[j]*(base[i][0]+base[(i+1) % n][0])/2*big for j in (0, 1))))
    for i in sides: p, w = base[i], base[(i+1) % n]; k.poly([q(*p, 0), q(*w, 0), q(*w, H*.72), q(*p, H*.72)], mix(hull, (30, 36, 50), .10+.10*(i % 2)))
    k.poly([q(a, c_, H-8) for a, c_ in top], mix(hull, (20, 26, 40), .45)); k.poly([q(a, c_, H) for a, c_ in top], deck, (166, 172, 184), .45); k.line([q(-L*.98, -20, H), q(L*.10, 100, H)], (236, 236, 236), .55); k.line([q(-L*.9, 40, H), q(L*.96, 10, H)], (250, 208, 60), .4)
    isle = [(-L*.10, -96), (-L*.30, -96), (-L*.30, -62), (-L*.10, -62)]; P0 = [(at[0]+(f[0]*a+f[1]*c_)*big, at[1]+(f[1]*a-f[0]*c_)*big) for a, c_ in isle]; t.block(k, P0, (H+96)*big, (206, 212, 222), (168, 176, 190), h0=H*big, line=(96, 104, 120)); m = q(-L*.2, -80, H+96); k.line([m, (m[0], m[1]-7*big)], (150, 158, 172), 1.); [k.line([(m[0]-2.2, m[1]-y), (m[0]+2.2, m[1]-y)], (150, 158, 172), .6) for y in (3, 5)]
    for (a, c_), (d, e) in zip(top[-7:]+top[:1], top[-6:]+top[:2]):
        if crew_: n = max(2, int(math.dist(q(a, c_, H), q(d, e, H))/1.5)); [(CROWD["seats"].append((*[v-1.4 for v in p], *[v+.4 for v in p], None)), CROWD["in"] and (k.rr(p[0]-.36, p[1]-1.35, .72, 1.4, .2, (252, 252, 252)), k.el(p[0], p[1]-1.65, .38, None, (150, 106, 80)))) for i in range(n) for p in [q(a+(d-a)*i/n, c_+(e-c_)*i/n, H)]]
    for a, c_ in ((L*.70, 40), (L*.52, 44), (L*.34, 50), (-L*.44, -72), (-L*.58, -70), (-L*.72, -62), (-L*.86, -56), (L*.60, -40)): x, y = q(a, c_, H); k.poly([(x-2.3, y+.5), (x+2.3, y-.2), (x-.4, y-1.)], (186, 194, 206), (70, 78, 94), .25); k.line([(x-1.8, y), (x-2., y-1.7)], (150, 158, 172), .6)


def ship(k, x, y, w, col=(150, 160, 176)):
    """a destroyer at anchor, w pixels long, bow to the left"""
    dk, lt = mix(col, (30, 40, 60), .32), mix(col, (255, 255, 255), .28); q = lambda *p: [(x+a*w, y-b*w) for a, b in p]; k.poly(q((-.52, .066), (.48, .050), (.46, 0), (-.42, 0)), dk); k.poly(q((-.20, .062), (.14, .058), (.12, .130), (-.15, .135)), col); k.poly(q((-.15, .13), (-.02, .128), (-.04, .200), (-.12, .202)), lt); k.rr(x+.16*w, y-.12*w, .12*w, .07*w, .3, col); k.line(q((-.08, .20), (-.08, .36)), dk, max(.5, w*.014)); k.line(q((-.115, .27), (-.045, .27)), dk, .5); k.line(q((-.13, .315), (-.03, .315)), dk, .4); k.rr(x+.02*w, y-.19*w, .05*w, .07*w, .2, dk); k.line(q((-.33, .085), (-.40, .098)), dk, .8); k.rr(x-.335*w, y-.090*w, .05*w, .035*w, .3, lt); k.line(q((-.50, .012), (.47, .006)), (230, 240, 248), .5)


def yacht(k, x, y, z):
    """somebody watching from out on the bay"""
    k.poly([(x-5*z, y-1.9*z), (x+5.6*z, y-2.2*z), (x+3.8*z, y), (x-4.4*z, y)], (252, 252, 252)); k.poly([(x-2.8*z, y-1.9*z), (x-1.8*z, y-4*z), (x+1.4*z, y-4*z), (x+2.8*z, y-2*z)], (224, 232, 242)); k.line([(x-1.8*z, y-3*z), (x+1.7*z, y-3*z)], (70, 96, 130), .7*z); k.line([(x-6*z, y+.4), (x+6*z, y+.4)], (160, 206, 228), .5)


def san_diego(night=False, fall=False):
    """The Navy base: carriers at the pier, jets parked on the ramp, palms, and downtown across the bay"""
    t = Air("san_diego", 24, 118, .74, (8, 472, 190, 274), smooth=6); road = (96, 98, 106); con = (198, 192, 178); g = dict(verge=con, back=con, asph=road, grooves=[(.30, .70, (82, 84, 92))], apron=road, infield=(190, 186, 176), wall=(240, 240, 242), walltop=(250, 250, 250), curb=(190, 186, 176), lines=((.03, WHT, .5), (.97, WHT, .5))); s = Scene(t, g, night, fall, seed=64, low=(224, 234, 244)); A, k, r = t.A, s.k, s.r; bay = (58, 128, 172)
    s.crags(60, 486, (3, 8, 5, 11, 8, 14, 9, 12, 6), (164, 164, 186), 9, s.h+2, 12, .08); s.land((186, 190, 158)); lo = s.h+9; k.poly([(-2, lo), (482, lo), (482, 322), (-2, 322)], bay); r2 = random.Random(8)
    for _ in range(130): x = r2.uniform(60, 482); k.rr(x, lo-r2.uniform(1, 6), r2.uniform(2, 5), r2.uniform(1.4, 3), .2, r2.choice(((236, 226, 208), (214, 206, 196), (226, 200, 176), (206, 212, 220))))
    s.city([(344, 6, 12, "box"), (350, 6, 20, "box"), (356, 7, 27, "box"), (363, 6, 23, "point"), (369, 7, 34, "box"), (376, 6, 26, "box"), (382, 7, 37, "point"), (389, 7, 30, "box"), (396, 6, 33, "box"), (402, 7, 24, "step"), (409, 7, 29, "twin"), (416, 7, 29, "twin"), (424, 8, 18, "box"), (432, 8, 14, "box"), (440, 9, 10, "box")], lo+.5, (150, 170, 198)); [k.line([(x, lo+y), (x+w, lo+y)], (120, 182, 214), .6, .8) for x, y, w in [(r.uniform(66, 470), r.uniform(1, 34), r.uniform(5, 22)) for _ in range(46)]]
    q = [(446+i*4, lo+1-7.5*math.sin(min(1, i/7)*1.57)) for i in range(10)]; k.line(q, (70, 120, 176), 1.4); [k.line([p, (p[0], lo+2)], (110, 146, 186), .6) for p in q[1:]]                                                     # the bridge to Coronado
    for x, y, h in ((112, 7, 8), (134, 14, 9), (348, 10, 8), (372, 17, 10), (92, 18, 10)): yy = lo+y; k.poly([(x-h*.42, yy), (x+h*.42, yy), (x+h*.26, yy+1.4), (x-h*.26, yy+1.4)], (250, 250, 250)); k.poly([(x-.2, yy-.5), (x-.2, yy-h), (x+h*.42, yy-.5)], (252, 252, 252)); k.poly([(x-.8, yy-.5), (x-.8, yy-h*.8), (x-h*.34, yy-.5)], r.choice(((250, 210, 80), (220, 70, 66), (250, 250, 250))))
    s.way("water", s.spot(66, lo+27), s.spot(340, lo+18)); s.haze(16, .24); land = s.px((-400, 330), (0, 372), (110, 282), (210, 214), (330, 166), (470, 140), (700, 138), (800, 148), (848, 160), (905, 196), (930, 222), (888, 330), (866, 366), (1000, 400), (1126, 446), (1300, 540), (1400, 1100), (-400, 1100)); t.poly(k, land, (214, 200, 166), line=(170, 178, 184), w=1.4); t.poly(k, [(x, y-24) for x, y in land], (188, 180, 160))
    [ship(k, x, lo+y, w) for x, y, w in ((103, 26, 25), (160, 21, 21))]; [yacht(k, x, lo+y, z) for x, y, z in ((78, 38, 1.), (124, 41, 1.1), (146, 38, .9), (187, 41, 1.1), (212, 38, .9), (236, 40, 1.), (262, 38, 1.1), (290, 40, .9), (312, 37, 1.))]; carrier(s, s.spot(424, lo+21), 100, big=2.1, crew_=True); carrier(s, s.spot(402, 191), 104, big=2.5, crew_=True); pylon(k)
    s.pave(s.px((270, 236), (300, 226), (180, 560), (110, 830), (70, 850), (150, 560)), (124, 126, 134)); s.pave(s.px((0, 470), (40, 480), (330, 620), (580, 770), (560, 800), (300, 650), (0, 500)), (124, 126, 134)); s.pave(s.px((330, 200), (480, 160), (560, 170), (560, 215), (440, 232), (390, 300), (400, 350), (320, 330)), (206, 200, 184)); s.pave(s.px((600, 420), (770, 430), (700, 500), (560, 720), (470, 700), (580, 470)), (206, 198, 180))
    s.pave(s.px((880, 640), (1100, 560), (1300, 640), (1300, 900), (820, 900)), (150, 170, 110)); s.wood(s.px((760, 480), (820, 500), (640, 720), (600, 700)), 120, .7, 1.2, ((70, 112, 66), (92, 132, 74)), (36, 60))
    road_track(s, inner=6); bl = lambda q, h, roof=(240, 240, 240), wall=(222, 214, 196): t.block(k, s.px(*q), h, roof, wall, line=(156, 150, 138)); green = (140, 172, 96); s.pave(s.px((650, 175), (720, 172), (724, 216), (650, 220)), green)
    for q in (((562, 170), (584, 170), (584, 216), (562, 216)), ((598, 268), (644, 266), (644, 290), (600, 290)), ((720, 308), (786, 306), (786, 342), (720, 342)), ((824, 286), (856, 286), (854, 328), (824, 328)), ((734, 358), (764, 356), (764, 396), (734, 396))): q = s.px(*q); bl_ = (240, 240, 240); t.block(k, q, 90, bl_, (226, 220, 206), line=(156, 150, 138)); s.windows(q, 86, 2, 7, (112, 136, 168), 8, size=(.5, .5)); s.solid_.append(q)
    for q in (((716, 240), (770, 238), (770, 252), (716, 254)), ((702, 224), (764, 220), (764, 230), (702, 234)), ((722, 148), (772, 156), (770, 172), (722, 168)), ((776, 158), (798, 162), (794, 180), (774, 176)), ((660, 262), (690, 262), (690, 274), (660, 274))): bl(q, 56, (196, 92, 66), (238, 230, 212)); s.solid_.append(s.px(*q))                                                                          # the old Spanish tile roofs
    S = lambda *q: [s.spot(*p) for p in q]; k2 = lambda x, y: t.scale(*s.spot(x, y))*s.m*1.25; busy = lambda x, y, w, h: s.solid_.append(S((x-w/2, y+2), (x+w/2, y+2), (x+w/2, y-h), (x-w/2, y-h)))
    for p in ([(652, 214), (640, 268), (610, 340), (560, 440), (520, 540)], [(500, 250), (640, 300), (780, 350), (850, 380)]): s.road(s.px(*p), 46, (142, 144, 152))                                    # the streets
    for x, y, w, c in ((112, 220, 31, (222, 226, 233)), (152, 216, 31, (206, 214, 226)), (191, 213, 29, (222, 226, 233)), (331, 221, 33, (206, 214, 226)), (371, 224, 32, (222, 226, 233))): hangar(k, r, x, y, w/120, deep=44. if x < 340 else 30., col=c, jet_=(150, 160, 176) if c[0] > 210 else (36, 70, 160)); busy(x, y, w+3, 20)                       # hangars, doors open
    for i, (x, y) in enumerate(((56, 243), (84, 240), (112, 237), (140, 234), (168, 231), (196, 228))): blue = i in (2, 3); fighter(k, x, y, .42, (30, 66, 168) if blue else (158, 168, 184), (250, 206, 40) if blue else (96, 104, 122)); busy(x, y, 25, 7); stood(k, r, x-6, y+2.6, 3.4, 3, 6)                                                                     # the flight line, with people round it
    for j in range(4): [(CROWD["seats"].append((x-.8, y-3, x+.8, y+.4, None)), CROWD["in"] and (k.rr(x-.5, y-2, 1., 2.1, .2, (252, 252, 252)), k.el(x, y-2.5, .52, None, (150, 106, 80)), k.rr(x-.5, y-3.1, 1., .5, .1, (252, 252, 252)))) for i in range(15) for x, y in [(212+i*2.3+j*.7, 198.5+j*2.1)]]; busy(230, 206, 40, 9)                                        # a company of sailors, in their whites
    fl = s.spot(253, 226); x, y = t.P(*fl); s.pole_flag(x, y, 27, "us", 15.); bleachers(k, r, 222, 243, 296, 238, 6, 1.8, 2.7, (120, 126, 142)); busy(259, 243, 78, 16)
    p = [tuple(q) for q in t.m["pit"]]; t.path(k, p, (156, 158, 164), 46); n = 34; f0, f1 = p[0], p[-1]; crew(k, t, [(f0[0]+(f1[0]-f0[0])*(.1+.8*i/(n-1)), f0[1]+(f1[1]-f0[1])*(.1+.8*i/(n-1))+70) for i in range(n)], r); s.trucks(s.spot(262, 252), s.spot(318, 233), 13, long=96, big=1.)
    s.stuffed = dict(grass=[(190, 186, 176), (206, 198, 180), (206, 200, 184), (124, 126, 134)], mix_=(.10, .72, .18), tall=9); s.inhabit(110)
    k.c.restore(); t.lines(k, g, inner=6); rails(s, (150, 158, 172), out=14)
    con = [(198, 192, 178), (188, 180, 160), (206, 198, 180), (150, 170, 110), (206, 200, 184)]
    bleachers(k, r, 62, 211, 146, 200, 4, 1.7, 2.3); s.fill(S((150, 200), (322, 190), (322, 184), (150, 192)), grass=con, tall=13, big=2.2, mix_=(0, 1, 0)); s.fill(S((380, 262), (380, 240), (482, 244), (482, 272)), grass=con, tall=17, mix_=(.25, .6, .15)); s.fill(S((0, 272), (0, 262), (110, 268), (220, 272)), grass=con, tall=17, mix_=(.1, .8, .1)); s.fill(S((410, 210), (482, 226), (482, 204), (420, 200)), grass=con, tall=17, mix_=(.1, .8, .1))
    for x, y, c in ((398, 250, (158, 168, 184)), (424, 246, (158, 168, 184)), (450, 243, (158, 168, 184))): fighter(k, x, y, .5, c, left=True)
    for x, y in ((430, 152), (490, 148), (560, 146), (610, 142), (660, 140), (705, 141), (760, 146), (820, 156), (900, 384), (960, 402), (1020, 420), (380, 164), (330, 182)): palm(k, *t.P(*A(x, y)), r.uniform(9, 12), lean=r.uniform(-.1, .1))
    for x, y, h, e in ((78, 214, 30, .1), (456, 224, 34, -.1), (470, 232, 42, .06)): palm(k, x, y, h, lean=e)
    pic, _ = s.pic, s.pic.alpha_composite(k.out()); s.carts(); return t, pic, hillside(t, random.Random(65), grass=(172, 176, 188), rail=(34, 58, 128)), g
