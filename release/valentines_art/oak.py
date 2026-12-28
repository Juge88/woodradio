"""Draws the Valentine's scene (the old oak, the cottage across the field), night and day:
   python3 release/valentines_art/oak.py   -> themes/valentines_assets/oak_night.png, oak_day.png   (needs cairocffi)
The low branch, the carved heart and the ground sit where themes/valentines.py expects them: the cardinals
perch on that branch, the swing hangs from it and the squirrel runs up the trunk's right side."""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *
NIGHT = dict(line=(22, 6, 12), hills=[(58, 20, 38), (44, 13, 28), (32, 9, 20)], pines=(44, 14, 30), wall=(92, 40, 48), roof=(48, 16, 30), chimney=(72, 30, 40), pane=(255, 204, 128), door=(150, 40, 46), path=(86, 36, 46),
    bark=[(46, 18, 20), (92, 44, 38), (58, 24, 24)], groove=(34, 12, 14), leaves=[(58, 14, 32), (150, 46, 74), (255, 138, 120)], fallen=(168, 54, 78), puff=(255, 170, 176), string=(150, 92, 84))
DAY = dict(line=(92, 44, 44), hills=[(238, 214, 206), (228, 194, 188), (214, 172, 168)], pines=(204, 158, 156), wall=(252, 240, 228), roof=(170, 74, 80), chimney=(196, 126, 116), pane=(255, 232, 178), door=(188, 44, 58), path=(246, 226, 208),
    bark=[(110, 68, 54), (176, 122, 94), (128, 82, 64)], groove=(92, 54, 44), leaves=[(222, 134, 150), (247, 200, 206), (255, 236, 230)], fallen=(216, 118, 138), puff=(226, 104, 124), string=(120, 74, 66))
def hill(k, step, ys, col, line=None):
    pts = [(-5+step*i, y) for i, y in enumerate(ys)]; k.curve(pts[0], [(a[0]+step*.5, a[1], a[0]+step*.5, b[1], b[0], b[1]) for a, b in zip(pts, pts[1:])]+[(490, 325), (-5, 325)], col, close=True)
def oak(night):
    c = NIGHT if night else DAY; OUT = c["line"]; k = K(); r = random.Random(4)
    if night:
        for _ in range(60):
            x, y = r.uniform(4, 476), r.uniform(4, 190)
            if 120 < x < 360 and 70 < y < 210: continue
            k.el(x, y, r.choice((.5, .6, .8)), k=(255, 214, 206), a=r.uniform(.35, .85))
        k.glow(408, 100, 92, (255, 170, 150), .42); k.el(408, 100, 27, k=(255, 226, 204)); [k.el(x, y, q, k=(244, 200, 180)) for x, y, q in ((400, 92, 5), (416, 106, 6.5), (405, 112, 3), (420, 90, 2.6))]
    else:
        k.glow(420, 96, 80, (255, 214, 190), .8)
        for x, y, s in ((408, 92, 1.), (446, 130, .62)):
            for dx, dy, q in ((-17, 3, 9), (-6, -3, 12), (8, -1, 11), (19, 4, 8)): k.el(x+dx*s, y+dy*s, q*s, q*s*.82, k=(255, 252, 248))
            k.poly([(x-26*s, y+5*s), (x+27*s, y+5*s), (x+22*s, y+11*s), (x-21*s, y+11*s)], (255, 252, 248)); k.line([(x-21*s, y+11*s), (x+22*s, y+11*s)], (244, 220, 216), 1.2)
    hill(k, 97, (228, 232, 226, 216, 222, 214), c["hills"][0])
    for x, h in ((300, 13), (311, 18), (322, 14), (440, 17), (452, 24), (464, 18), (476, 26)): k.poly([(x, 222-h), (x-5.5, 224), (x+5.5, 224)], c["pines"])
    if night: k.glow(371, 214, 44, (255, 160, 96), .38)
    k.poly([(352, 206), (352, 226), (392, 226), (392, 206)], c["wall"], OUT, .7); k.poly([(347, 208), (359, 191), (386, 191), (397, 208)], c["roof"], OUT, .8); k.rr(379, 184, 5, 9, .5, c["chimney"], OUT, .6)
    for x in (357, 380): k.rr(x, 211, 7, 7, .6, c["pane"], OUT, .7); k.line([(x+3.5, 211), (x+3.5, 218)], OUT, .5)
    k.rr(368, 212, 7, 14, .8, c["door"], OUT, .7); [k.heart(x, y, s, c["puff"], a=a) for x, y, s, a in ((382, 177, 5, .7), (386, 167, 6.5, .5), (382, 155, 8, .32))]
    hill(k, 97, (262, 250, 262, 246, 240, 244), c["hills"][1]); hill(k, 97, (286, 284, 292, 280, 284, 284), c["hills"][2])
    k.curve((372, 227), [(376, 240, 340, 246, 330, 262), (322, 276, 250, 280, 150, 290), (112, 290), (200, 276, 300, 268, 316, 256), (330, 244, 366, 238, 366, 227)], c["path"], a=.75 if night else .95, close=True)
    # the oak: roots, trunk, the great limb over the clock, and the low branch
    B = k.lg(0, 0, (0, c["bark"][0]), (.55, c["bark"][1]), (1, c["bark"][2]), x0=36, x1=94)
    k.curve((84, 200.5), [(98, 194, 108, 190, 118, 189), (132, 187.4, 146, 186.4, 158, 184.4), (159, 181.2), (146, 181.6, 130, 181.8, 116, 183), (104, 184, 94, 188, 83, 192)], c["bark"][1], OUT, .9, close=True)
    k.curve((18, 292), [(38, 284, 42, 262, 43, 236), (44, 208, 42, 186, 30, 160), (22, 140, 4, 126, -8, 116), (-8, 106), (10, 112, 30, 126, 42, 142), (46, 120, 40, 96, 28, 74), (36, 70), (52, 92, 60, 116, 62, 138),
        (74, 112, 104, 92, 140, 72), (190, 46, 250, 38, 306, 40), (306, 43), (250, 45, 200, 56, 150, 84), (118, 104, 92, 128, 87, 160), (83, 190, 84, 214, 87, 238), (90, 262, 96, 282, 118, 292)], B, OUT, 1., close=True)
    k.poly([(80, 190), (92, 189), (92, 196), (80, 201)], c["bark"][1])
    for p in ([(52, 284), (54, 252), (53, 214), (49, 184)], [(66, 286), (66, 256), (66, 226)], [(76, 280), (75, 250), (76, 204), (79, 170)], [(60, 160), (62, 148)], [(84, 142), (98, 122), (120, 104)]): k.curve(p[0], p[1:], None, c["groove"], .9)
    L = [(108, 126, 46, .75), (20, 148, 44, .7), (206, 66, 38, .75), (266, 60, 36, .7), (150, 84, 26, .4), (66, 170, 40, .35)] if night else [(60, -20, 120, .5), (180, -20, 90, .5), (290, -6, 50, .5)]
    # boughs running up into the crown, then the leaves on them: along both sides of the great limb,
    # round the forks and out to the tips, so everything green - well, pink - is growing on something
    for p, w in (([(34, 82), (30, 56), (18, 30), (10, -4)], 6), ([(62, 122), (72, 92), (74, 50), (84, -4)], 7), ([(104, 96), (116, 66), (128, 34), (134, -4)], 6), ([(172, 62), (184, 42), (194, 20), (198, -4)], 4.5), ([(236, 48), (246, 34), (256, 16), (258, -4)], 3.6), ([(2, 112), (-2, 96), (-6, 80), (-10, 60)], 5), ([(150, 78), (160, 62), (176, 54), (190, 34)], 3.4)): k.curve(p[0], [(*p[1], *p[2], *p[3])], None, c["bark"][1], w)
    spots = [(20, 44, 44), (70, 32, 44), (-8, 84, 34), (30, 92, 32), (4, 112, 20), (52, 104, 22), (92, 74, 30), (72, 110, 16), (112, 92, 17), (120, 34, 38), (130, 64, 23), (150, 56, 20), (160, 26, 32), (172, 55, 16), (194, 18, 28), (196, 46, 16), (222, 40, 16), (228, 16, 25), (248, 38, 14), (258, 16, 22), (272, 34, 14), (286, 20, 19), (296, 36, 13), (312, 34, 14), (308, 22, 13), (156, 180, 8), (146, 183, 5)]
    q = random.Random(3); M = []; T = c["leaves"]
    for cx, cy, rad in spots:
        rad > 12 and k.el(cx, cy, rad*.74, rad*.64, k=T[0])
        for _ in range(int(max(9, 50*rad*rad/900))): a, d = q.uniform(0, 6.283), rad*1.06*math.sqrt(q.random()); M.append((cx+math.cos(a)*d, cy+math.sin(a)*d*.86, cy, rad))
    M.sort(key=lambda t: -t[1]+q.uniform(-9, 9))
    for x, y, cy, rad in M:
        t = .10+.32*((cy-y)/rad*.5+.5)+q.uniform(-.10, .10); lit = sum(max(0, 1-math.hypot(x-lx, y-ly)/lr)**1.6*ls for lx, ly, lr, ls in L)
        k.heart(x, y, q.uniform(5, 9) if rad > 9 else q.uniform(4, 6), mix(mix(T[0], T[1], t*(1.7 if night else 2.3)), T[2], lit), rot=q.uniform(-.9, .9))
    for x, y, top in ((108, 127, 104), (20, 148, 126), (206, 66, 50), (266, 61, 44)):
        k.line([(x, top), (x, y-5)], c["string"], .8); night and k.glow(x, y, 34, (255, 96, 92), .5)
        k.heart(x, y, 13, (232, 58, 70) if night else (214, 44, 62), (92, 14, 28), .8); k.heart(x, y+.4, 8.4, (255, 132, 112) if night else (236, 92, 100)); k.heart(x, y+.8, 4, (255, 214, 170) if night else (255, 170, 160))
    x, y, w = 65, 180, 35; night and k.glow(x, y, w*1.5, (255, 140, 100), .5)
    k.heart(x, y, w, (44, 14, 14) if night else (84, 48, 38)); k.heart(x, y+.3, w-3.4, (240, 160, 122) if night else (236, 200, 158)); k.text(x, y-w*.06, "A+K", w*.29, (70, 20, 20) if night else (112, 34, 38))
    q = random.Random(5); [k.heart(q.uniform(4, 170), q.uniform(290, 314), q.uniform(2.6, 4), c["fallen"], a=.8, rot=q.uniform(-2, 2)) for _ in range(34)]
    return k.out()
if __name__ == "__main__":
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "themes", "valentines_assets"); os.makedirs(here, exist_ok=True)
    for n in (True, False): oak(n).save(os.path.join(here, f"oak_{'night' if n else 'day'}.png"))
