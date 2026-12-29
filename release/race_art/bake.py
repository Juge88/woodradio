"""Makes what the radio needs to run a race at each track -> themes/race_assets/<track>/:
     day.jpg / night.jpg    the place with its people in and nothing on the track (2x)      gone_day.png ...    what changes when they've gone home
     front_day.png ...      what's in front of the cars (2x, from row TOP down)             gone_front_day.png  the same, with nobody there
     line.png               everyone's place in the line at the gate (1x; 0 = nobody there)
     cars.png               the car all the way round the lap, down pit road, and turned right round on the front stretch (see engine.car_pictures), packed tight
     track.json             where the track and pit road are on the screen, how fast each bit of it is, how big a car looks there, and where in cars.png it is
     finish.json            how the last race there really ended (NASCAR's feed), for the preview
   and themes/race_assets/letters.png, the car numbers and the pylon's lettering.      python3 release/race_art/bake.py [track ...]"""
import json, random, sys
import imagequant
import ovals, roads, stands
from stands import *
from PIL import ImageDraw, ImageFont
OUT = os.path.join(HERE, "..", "..", "themes", "race_assets"); TOP = 170; STEPS = 480; TURNS = 150; PITS = 36; SPINS = 32
DAY, NIGHT, FALLS = ("day", {}), ("night", dict(night=True)), ("day_fall", dict(fall=True))                     # the pictures there can be, and what to ask for to get them
#   near: how many pixels long a car is at its closest. mph: in the corners, and flat out; or grip and top (feet a second) as they are. push, stop: how it speeds up and slows down (both feet a second a second).
#   lanes: how many can run side by side. at: latitude, longitude. lap: seconds for a real one. (No night picture where there are no lights.)
THREE, TWO = (-.50, .06, .58), (-.38, .38)
def oval(mph, at, lap, when=(DAY, NIGHT), near=26, **kw): return dict(dict(near=near, power=.6, mph=mph, push=11, stop=24, lanes=THREE, when=when, at=at, lap=lap), **kw)
def road(mph, at, lap, near=19, **kw): return dict(dict(near=near, power=.5, mph=mph, push=14, stop=36, lanes=TWO, when=(DAY,), at=at, lap=lap), **kw)
PLAN = {"daytona": dict(near=34, grip=1e9, top=285, push=9, stop=20, lanes=THREE, when=(DAY, NIGHT), at=(29.19, -81.07), lap=47.),
        "talladega": dict(near=24, power=.6, grip=1e9, top=285, push=9, stop=20, lanes=THREE, when=(DAY, FALLS), at=(33.57, -86.07), lap=49.),
        "bristol": dict(near=29, power=.6, grip=75, top=190, push=14, stop=28, lanes=THREE, when=(DAY, NIGHT), at=(36.52, -82.26), lap=15.8, show=.045),
        "martinsville": dict(near=28, power=.6, grip=41, top=178, push=15, stop=32, lanes=THREE, when=(DAY, FALLS, ("night", dict(night=True, fall=True))), at=(36.63, -79.85), lap=20.6, show=.045),
        "watkins_glen": dict(near=20, grip=44, top=268, push=14, stop=36, lanes=TWO, when=(DAY,), at=(42.34, -76.93), lap=73., power=.5),
        "atlanta": oval((184, 192), (33.38, -84.32), 30.5), "phoenix": oval((112, 150), (33.375, -112.31), 27.6, show=.02), "las_vegas": oval((168, 192), (36.27, -115.01), 29.8), "darlington": oval((142, 178), (34.30, -79.91), 30.4),
        "texas": oval((162, 191), (33.04, -97.28), 29.2), "kansas": oval((168, 190), (39.12, -94.83), 30.6, (DAY, FALLS, NIGHT)), "dover": oval((140, 168), (39.19, -75.53), 23.9, (DAY,), 27, show=.02), "n_wilkesboro": oval((88, 128), (36.14, -81.07), 19.0, near=28, push=15, stop=30, show=.045),
        "charlotte": oval((168, 192), (35.35, -80.68), 30.2, (DAY, FALLS, NIGHT)), "nashville": oval((142, 178), (36.05, -86.41), 30.8), "pocono": oval((130, 206), (41.05, -75.51), 54.6, (DAY,), 24), "michigan": oval((175, 201), (42.07, -84.24), 38.9, (DAY,), 25),
        "chicagoland": oval((160, 186), (41.47, -88.06), 30.6), "iowa": oval((126, 156), (41.67, -93.01), 23.9, near=27, show=.025), "indianapolis": oval((158, 203), (39.80, -86.23), 50.6, (DAY,), 24), "gateway": oval((112, 166), (38.65, -90.14), 33.4, near=27),
        "richmond": oval((96, 136), (37.59, -77.42), 23.4, near=28, push=13, stop=28, show=.03), "new_hampshire": oval((102, 156), (43.36, -71.46), 30.4, (("day", dict(fall=True)),), 27, show=.02), "homestead": oval((150, 183), (25.45, -80.41), 32.8),
        "cota": road((52, 152), (30.13, -97.64), 99.), "sonoma": road((50, 138), (38.16, -122.45), 78.), "san_diego": road((48, 150), (32.70, -117.20), 120.)}
DRAW = {n: next(getattr(m, n) for m in (stands, ovals, roads) if hasattr(m, n)) for n in PLAN}


def keep(im, name):
    """a see-through picture in 256 colours: a quarter of the size, and you can't tell"""
    imagequant.quantize_pil_image(im.convert("RGBA"), dithering_level=.5, max_colors=256).save(name, optimize=True)


def changed(full, empty):
    """the empty one, only where it differs"""
    a, b = np.asarray(full).astype(int), np.asarray(empty).astype(int); d = np.abs(a[..., :3]-b[..., :3]).max(-1) > 2; o = np.zeros(a.shape[:2]+(4,), np.uint8); o[d, :3] = b[d][:, :3]; o[d, 3] = 255; return Image.fromarray(o, "RGBA")


def evenly(t, n, path):
    """n places along a path (a function 0-1 -> screen spot), the same distance apart on the screen"""
    q = [path(i/1920) for i in range(1921)]; d = np.r_[0, np.cumsum([math.dist(a, b) for a, b in zip(q, q[1:])])]; return [float(np.interp(d[-1]*i/n, d, np.arange(1921)/1920)) for i in range(n)]


HIS, HIS_SIZE = ("12", "77"), 1.12                                 # Blaney's and Hocevar's get pictures of their own, painted, and a touch bigger


def pack(pictures, box):
    """each picture cut down to what's in it, side by side in one sheet -> (the sheet, [x, y, w, h, how far left of its place on the track it starts, how far above, how far down the sheet to its next part, then where its door is and how that slopes])"""
    bw, bh = box; cut = []
    for parts, door in pictures:
        b = [im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox() for im in parts]; b = [q for q in b if q]; x0, y0, x1, y1 = min(q[0] for q in b), min(q[1] for q in b), max(q[2] for q in b), max(q[3] for q in b); cut.append(([im.crop((x0, y0, x1, y1)) for im in parts], x0-bw/2, y0-bh*.66, door or []))
    n = len(pictures[0][0]); rows, at, x, y, tall = [], [], 0, 0, 0
    for parts, dx, dy, door in cut:
        w, h = parts[0].size
        if x+w > 960: x, y, tall = 0, y+n*tall, 0
        at.append([x, y, w, h, round(dx, 2), round(dy, 2), 0]+door); rows.append((parts, x, y)); x += w; tall = max(tall, h)
    line = {}; [line.__setitem__(a[1], max(line.get(a[1], 0), a[3])) for a in at]; sheet = Image.new("RGBA", (960, y+n*tall), (0, 0, 0, 0))
    for (parts, x, y), a in zip(rows, at):
        a[6] = line[y]
        for j, im in enumerate(parts): sheet.paste(Image.merge("RGBA", (im.getchannel("A"),)*4) if n == 6 and j in (1, 2, 3, 4) else im, (x, y+j*line[y]))
    return sheet, at


PLACES = ("rail", "road", "oval", "water")                          # ways given as spots on the map; everything else is on the screen already
def for_the_radio(name, v, t=None):
    """one of a track's ways (see scene.py), as the radio wants it"""
    if name in PLACES: return [[round(a, 2) for a in t.P(*q)]+[round(t.scale(*q), 4)] for q in v]
    if isinstance(v, (list, tuple)): return [for_the_radio("", q) for q in v]
    return round(v, 3) if isinstance(v, float) else v


def everyone(here):
    """everybody's place in the line at the gate"""
    r = random.Random(77); line = Image.new("L", (480, 320), 0); d = ImageDraw.Draw(line); [d.rectangle([math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1)], fill=r.randint(1, 255) if at is None else 1+int(at*254)) for x0, y0, x1, y1, at in CROWD["seats"]]; line.save(os.path.join(here, "line.png"))


def bake(name, cars_only=False):
    p = PLAN[name]; here = os.path.join(OUT, name); os.makedirs(here, exist_ok=True); [os.remove(os.path.join(here, f)) for f in os.listdir(here) if not cars_only]; t = DRAW[name]()[0] if cars_only else None; done = {}
    for light, ask in p["when"] if not cars_only else ():
        got = []
        for people in (True, False):
            CROWD["in"] = people; CROWD["seats"].clear(); t, pic, front, g = DRAW[name](**ask); got.append((pic.convert("RGB"), front.crop((0, TOP*2, 960, 640)), front))
        (full, near, fr), (empty, near0, fr0) = got; full.save(os.path.join(here, light+".jpg"), quality=93, subsampling=0); keep(changed(full, empty), os.path.join(here, f"gone_{light}.png")); same = light.endswith("_fall") and "day" in done and all(np.array_equal(np.asarray(a), np.asarray(b)) for a, b in zip((near, near0), done["day"])); done[light] = near, near0
        if not same: keep(near, os.path.join(here, f"front_{light}.png")); keep(near0, os.path.join(here, f"gone_front_{light}.png"))                      # (if it's no different in the fall, the day's is used)
    if not cars_only: everyone(here)
    CROWD["in"] = True
    L = longs(t, p["near"], p.get("power", .45)); long_at = lambda f: float(L[int(f*N+.5) % N]); W = t.width/2*.88; mph = p.get("mph"); grip, top = (p["grip"], p["top"]) if not mph else ((mph[0]*1.467)**2*float(np.percentile(t.turning(), 96)), mph[1]*1.467); pace = t.pace(grip, top, p["push"], p["stop"])
    pit = np.array(t.m["pit"], float); seg = np.r_[0, np.cumsum(np.hypot(*np.diff(pit, axis=0).T))]; pit = np.array([np.interp(np.linspace(0, seg[-1], 80), seg, pit[:, c]) for c in (0, 1)]).T; f = [int(np.argmin(np.hypot(*(t.pts-q).T)))/N for q in pit]; go = sum(1 if (b-a+.5) % 1-.5 > 0 else -1 for a, b in zip(f, f[1:]))
    if go < 0: pit, f = pit[::-1], f[::-1]
    if getattr(t, "pit_at", None): f0, f1, off = t.pit_at; f = [(f0+(f1-f0) % 1*i/79) % 1 for i in range(80)]; pit = np.array([t.pts[int(q*N) % N]+t.out[int(q*N) % N]*off for q in f])       # (the short tracks' runs right round the inside)
    # the pictures: round the lap, down pit road, and spinning
    fs = evenly(t, TURNS, lambda u: t.P(*t.at(u, 0)[:3])); road = Road(t, pit); ps = evenly(t, PITS, lambda u: t.P(*road.at(u)[:2])); near = max(t.scale(*q) for q in t.pts); show = p.get("show", .012); box = (int(p["near"]*1.9), int(p["near"]*1.4))
    small = lambda u: p["near"]*(t.scale(*road.at(u)[:2])/near)**p.get("power", .45)/t.scale(*road.at(u)[:2]); pics = {}
    for who, big in ((None, 1.),)+tuple((n, HIS_SIZE) for n in HIS):
        sheet, pics[who or "all"] = pack(car_pictures(t, [(u, long_at(u)*big) for u in fs], box, livery=who)+car_pictures(road, [(u, small(u)*big) for u in ps], box, livery=who)+car_pictures(t, None, box, spin=(show, long_at(show)*big, SPINS), livery=who), box); keep(sheet, os.path.join(here, f"car_{who}.png" if who else "cars.png"))
    which = [int(np.argmin([abs((i/STEPS-u+.5) % 1-.5) for u in fs])) for i in range(STEPS)]; which2 = [int(np.argmin([abs(i/79-u) for u in ps])) for i in range(80)]
    xy = lambda q, z=0: [round(v, 2) for v in t.P(*q)]+([round(t.scale(*q), 4)] if z else [])
    json.dump(dict(name=name, length=round(t.length), lanes=p["lanes"], show=show, lap=p["lap"], at=p["at"], lines=[[[round(v, 2) for v in t.P(*t.at(i/STEPS, W*o)[:3])] for i in range(STEPS)] for o in (-1, 0, 1)], when=[round(float(np.interp(i/STEPS, np.arange(N+1)/N, pace)), 5) for i in range(STEPS+1)],
                   long=[round(long_at(i/STEPS)/t.length, 6) for i in range(STEPS)], px=[round(long_at(i/STEPS)*t.scale(*t.at(i/STEPS)[:2]), 1) for i in range(STEPS)], pics=pics, turns=TURNS, pits=PITS, spins=SPINS, which=which, which_pit=which2,
                   pit=[xy(q) for q in pit], pit_f=[round(v, 4) for v in f], horizon=round(t.horizon, 1), flag=[round(v, 1) for v in getattr(t, "hand", (0, 0))], ways={k: for_the_radio(k, v, t) for k, v in getattr(t, "ways", {}).items()}), open(os.path.join(here, "track.json"), "w"), separators=(",", ":"))
    sys.path.insert(0, "/home/claude/realrace")
    try:
        from finishes import RACES
        if name in RACES: rows, laps, usual, title, rid = RACES[name]; json.dump(dict(id=rid, name=title, year=2026, laps=laps, cars=[[r_[1], r_[2], r_[4], round(r_[5], 3), round(r_[6], 3), r_[7], r_[8]] for r_ in rows]), open(os.path.join(here, "finish.json"), "w"), separators=(",", ":"))
    except ImportError: print("(no finish.json: the real finishes aren't here)")
    print(name, "%.0f ft round" % t.length, "| made-up lap %.1f s" % t.lap_time, "| pit road %.3f to %.3f" % (f[0], f[-1]), "| car %.0f px down to %.0f" % (p["near"], min(L*np.array([t.scale(*q) for q in t.pts]))), "|", " ".join(f"{q} {os.path.getsize(os.path.join(here, q))//1024}K" for q in sorted(os.listdir(here))))


# row: (which cut of the font, how tall, what's in it). The slanted heavy one's for car numbers.
ROWS = {"plate8": ("800-italic", 8, "0123456789"), "plate10": ("800-italic", 10, "0123456789"), "plate13": ("800-italic", 13, "0123456789"),
        "small": ("600-normal", 7, "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:.'-"), "mid": ("700-normal", 9, "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:.'-"), "big": ("700-normal", 14, "0123456789:")}
def letters():
    """The numbers the way they're painted on a door, and the pylon's own lettering (Barlow Condensed, open licence)"""
    from fontTools.ttLib import TTFont; rows, meta, y = [], {}, 0
    for key, (cut, tall, what) in ROWS.items():
        f = TTFont(f"/tmp/fnt/package/files/barlow-condensed-latin-{cut}.woff2"); f.flavor = None; f.save("/tmp/fnt/cut.ttf"); up = 8; font = ImageFont.truetype("/tmp/fnt/cut.ttf", round(tall*up/.70)); at, x, ims = {}, 0, []
        for ch in what:
            b = font.getbbox(ch, anchor="ls"); w = math.ceil((b[2]-b[0])/up)+1; im = Image.new("L", (w*up, (tall+2)*up)); ImageDraw.Draw(im).text((-b[0]+up*.4, (tall+1)*up), ch, font=font, fill=255, anchor="ls"); ims.append((im.reduce(up), x)); at[ch] = [x, w]; x += w+1
        row = Image.new("L", (400, tall+2)); [row.paste(im, (x_, 0)) for im, x_ in ims]; rows.append((row, y)); meta[key] = dict(top=y, tall=tall, at=at); y += tall+2
    sheet = Image.new("L", (400, y)); [sheet.paste(r, (0, y_)) for r, y_ in rows]; sheet.save(os.path.join(OUT, "letters.png")); json.dump(meta, open(os.path.join(OUT, "letters.json"), "w"), separators=(",", ":"))


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True); names = [a for a in sys.argv[1:] if a in DRAW]
    if not names: letters()                                                                                                          # (with a name or two it's just those tracks)
    for n in names or DRAW: bake(n, "--cars" in sys.argv)
