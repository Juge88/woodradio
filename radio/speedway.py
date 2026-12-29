"""A race track the way the radio draws it: the real place from a seat in the stands, and little
stock cars wherever the real ones are.

The pictures and the shape of each track are made by release/race_art/bake.py, off real maps;
here they're only looked up, so forty cars cost the Pi about what the hockey players do.
Where on the lap everybody is comes from radio/race.py. The lanes are made up: NASCAR's feed
doesn't say who's high or low, so they go wherever there's room.
"""

import functools
import json
import os

from PIL import Image, ImageFilter

from radio import badges, entries

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "themes", "race_assets")
TOP = 170                          # the first row anything on the track reaches
CLOSE = 1.10                       # how near two cars in one lane get, in car lengths
SLIDE = 0.55                       # how fast they change lanes (of the track's half width a second)
GIVE = 13.0                        # how fast a bunched-up car drops into its slot (pixels a second)
APRON = -1.45                      # the lane for a car that's in trouble: down off the banking

# Each number's car, in the paint its main sponsor gave it most of 2026 (seen in NASCAR's own previews of the season's
# races): the back and sides, the roof, the nose and hood, and the stripes. (The real ones change their paint most weeks.)
WHITE, BLACK = (242, 243, 247), (26, 27, 32)
PAINT = {
    "1": (WHITE, WHITE, (94, 134, 184), (28, 58, 108)),                                    # Busch Light
    "2": (WHITE, BLACK, WHITE, (208, 32, 42)),                                             # Discount Tire
    "3": (BLACK, BLACK, (184, 188, 196), (244, 112, 32)),                                  # Bass Pro Shops / Winchester
    "4": (BLACK, BLACK, (242, 184, 34), (214, 34, 44)),                                    # Rush Truck Centers
    "5": (WHITE, (28, 66, 158), (28, 66, 158), (222, 40, 48)),                             # HendrickCars.com
    "6": (WHITE, (0, 138, 74), (0, 138, 74), (222, 36, 46)),                               # Castrol
    "7": ((62, 104, 212), BLACK, (62, 104, 212), (112, 204, 56)),                          # Freeway Insurance
    "8": ((30, 42, 110), (92, 196, 60), (92, 196, 60), (250, 226, 60)),                    # Zone
    "9": (WHITE, (34, 48, 140), (34, 48, 140), (250, 202, 44)),                            # NAPA
    "10": (BLACK, (216, 36, 44), (216, 36, 44), (216, 36, 44)),                            # Grizzly
    "11": (WHITE, WHITE, (34, 46, 98), (206, 36, 54)),                                     # National Debt Relief
    "12": ((216, 246, 34), (216, 246, 34), (216, 246, 34), BLACK),                         # Menards
    "16": (BLACK, (70, 214, 74), (70, 214, 74), (70, 214, 74)),                            # Grizzly
    "17": (BLACK, BLACK, (246, 134, 34), (246, 134, 34)),                                  # Body Guard by Fastenal
    "19": ((62, 60, 58), (228, 74, 42), (228, 74, 42), (232, 206, 90)),                    # Bass Pro Shops
    "20": ((254, 194, 14), BLACK, (254, 194, 14), BLACK),                                  # DeWalt
    "21": (WHITE, (216, 48, 42), WHITE, (30, 86, 176)),                                    # Motorcraft / Quick Lane
    "22": ((252, 206, 20), (252, 206, 20), (224, 42, 36), (224, 42, 36)),                  # Shell Pennzoil
    "23": ((74, 40, 146), (74, 40, 146), (74, 40, 146), (164, 126, 226)),                  # Xfinity
    "24": (BLACK, BLACK, (226, 54, 34), (244, 214, 34)),                                   # Axalta
    "33": ((34, 96, 66), WHITE, (34, 96, 66), WHITE),
    "34": ((254, 208, 22), (254, 208, 22), (254, 208, 22), (222, 48, 40)),                 # Love's
    "35": (BLACK, BLACK, BLACK, (146, 222, 36)),                                           # Monster Energy
    "38": ((36, 82, 186), WHITE, (36, 82, 186), (134, 212, 70)),                           # Aaron's
    "41": ((146, 150, 160), (214, 40, 48), (214, 40, 48), BLACK),                          # Haas
    "42": (WHITE, (16, 142, 74), WHITE, (16, 142, 74)),                                    # Dollar Tree
    "43": (WHITE, WHITE, (32, 132, 200), (126, 202, 72)),                                  # AdventHealth
    "44": ((134, 26, 38), (134, 26, 38), BLACK, (206, 208, 214)),                          # Built To Work
    "45": (BLACK, BLACK, BLACK, (238, 32, 86)),                                            # Chumba Casino
    "47": ((246, 128, 34), BLACK, (246, 128, 34), WHITE),
    "48": ((98, 46, 158), (98, 46, 158), (98, 46, 158), (224, 226, 60)),                   # Ally
    "51": (WHITE, WHITE, (52, 82, 188), (52, 82, 188)),                                    # Jacob
    "54": (BLACK, BLACK, BLACK, (118, 214, 62)),                                           # Monster Energy
    "60": ((24, 82, 150), WHITE, (24, 82, 150), (72, 172, 224)),                           # Kroger
    "67": ((214, 240, 48), (214, 240, 48), (214, 240, 48), BLACK),                         # Robinhood
    "71": ((226, 58, 52), (226, 58, 52), (38, 52, 136), WHITE),                            # Modo Casino
    "77": ((18, 19, 24), (248, 248, 248), (248, 248, 248), (226, 24, 34)),                 # Chili's
    "78": ((26, 144, 154), WHITE, (26, 144, 154), WHITE),
    "84": ((40, 142, 222), (40, 142, 222), (40, 142, 222), (218, 220, 48)),                # Carvana
    "88": ((24, 40, 92), (24, 40, 92), (24, 40, 92), (254, 206, 24)),                      # Red Bull
    "97": ((24, 40, 92), (24, 40, 92), (210, 30, 52), (254, 206, 24)),                     # Red Bull
}
SPARE = [((186, 190, 198), (40, 60, 120)), ((60, 120, 90), (240, 240, 244)), ((170, 90, 50), (240, 240, 244)), ((90, 60, 130), (250, 210, 60)), ((230, 230, 232), (90, 94, 104))]
SWEEPER = (250, 250, 250), (244, 150, 30)
PAINT["pace car"] = (248, 248, 250), (32, 80, 190)
KEPT = 7000                        # how many finished cars to keep (the whole field, from every side)
PAINTED = ("12", "77")             # these two have pictures of their own: Blaney's yellow one and Hocevar's black one with the red 77
INKS = {"77": (226, 24, 34)}       # whose number's in a colour of ours, not the team's own: red, to go with the car Hocevar's in

# Who each of those was painted for: the driver (and anybody who's stood in for him), with the number NASCAR knows him by, and
# the team. With anybody else in it, or the same driver for another team, the paint's no good (see theirs()). New paint in PAINT
# means looking at the line here as well.
PAINTED_FOR = {
    "1": ("Trackhouse Racing", ("Ross Chastain", 4001)), "2": ("Team Penske", ("Austin Cindric", 4180)), "3": ("Richard Childress Racing", ("Austin Dillon", 3873)),
    "4": ("Front Row Motorsports", ("Noah Gragson", 4224)), "5": ("Hendrick Motorsports", ("Kyle Larson", 4030)), "6": ("RFK Racing", ("Brad Keselowski", 1816)),
    "7": ("Spire Motorsports", ("Daniel Suarez", 4113)), "8": ("Richard Childress Racing", ("Kyle Busch", 454)), "9": ("Hendrick Motorsports", ("Chase Elliott", 4062)),
    "10": ("Kaulig Racing", ("Ty Dillon", 4013)), "11": ("Joe Gibbs Racing", ("Denny Hamlin", 1361)), "12": ("Team Penske", ("Ryan Blaney", 4023)),
    "16": ("Kaulig Racing", ("AJ Allmendinger", 3774)), "17": ("RFK Racing", ("Chris Buescher", 3989)), "19": ("Joe Gibbs Racing", ("Chase Briscoe", 4228)),
    "20": ("Joe Gibbs Racing", ("Christopher Bell", 4153)), "21": ("Wood Brothers Racing", ("Josh Berry", 4123)), "22": ("Team Penske", ("Joey Logano", 3859)),
    "23": ("23XI Racing", ("Bubba Wallace", 4025)), "24": ("Hendrick Motorsports", ("William Byron", 4184)), "33": ("Richard Childress Racing", ("Austin Hill", None), ("Jesse Love", None)),
    "34": ("Front Row Motorsports", ("Todd Gilliland", 4231)), "35": ("23XI Racing", ("Riley Herbst", 4269)), "38": ("Front Row Motorsports", ("Zane Smith", 4272)),
    "41": ("Haas Factory Team", ("Cole Custer", 4104)), "42": ("Legacy Motor Club", ("John Hunter Nemechek", 4092)), "43": ("Legacy Motor Club", ("Erik Jones", 4059)),
    "44": ("NY Racing Team", ("JJ Yeley", 3669), ("Joey Gase", None)), "45": ("23XI Racing", ("Tyler Reddick", 4065)), "47": ("HYAK Motorsports", ("Ricky Stenhouse Jr", 3888)),
    "48": ("Hendrick Motorsports", ("Alex Bowman", 4045), ("Anthony Alfredo", 4301), ("Justin Allgaier", 34)), "51": ("Rick Ware Racing", ("Cody Ware", 4125)), "54": ("Joe Gibbs Racing", ("Ty Gibbs", 4368)),
    "60": ("RFK Racing", ("Ryan Preece", 4070)), "67": ("23XI Racing", ("Corey Heim", 4387)), "71": ("Spire Motorsports", ("Michael McDowell", 3832)), "77": ("Spire Motorsports", ("Carson Hocevar", 4326)),
    "78": ("Live Fast Motorsports", ("BJ McLeod", 3973), ("Katherine Legge", None), ("Daniel Dye", None)), "84": ("Legacy Motor Club", ("Jimmie Johnson", 1717)),
    "88": ("Trackhouse Racing", ("Connor Zilisch", 4481)), "97": ("Trackhouse Racing", ("Shane Van Gisbergen", 4469)),
}

_there = {}                        # who's in which car in the race that's on show: number -> (his name, NASCAR's number for him)
_now_on = False                    # whether that's a race being run now, and not a preview of an old one
_seen = [None, 0.0]                # what that was read from, and when
_changes = 0                       # how many times it's changed
_made_from = [None]                # what everything painted so far was painted from: see stamp()


def on_show(cars, live, now):
    """Told every frame whose race it is that's being drawn. cars: number -> race.Car, or None if NASCAR hasn't said. An old
    race goes by who was in the car that day; one that's on now, by who's in it now."""
    global _there, _now_on, _changes
    if cars is _seen[0] and live == _now_on and 0 <= now - _seen[1] < 1.0:
        return
    _seen[:] = cars, now
    there = {n: (c.name, c.driver) for n, c in (cars or {}).items() if c.name or c.driver}
    if there != _there or live != _now_on:
        _there, _now_on, _changes = there, live, _changes + 1


def stamp():
    """Changes whenever a number or a car could look different from before."""
    return badges.stamp, entries.stamp, _changes


def _fresh():
    now = stamp()
    if _made_from[0] != now:
        _made_from[0] = now
        for f in (_coat, _ink, _theirs, _his):
            f.cache_clear()
        _plates.clear()


def _is(him, name, driver):
    """Whether that's him: by NASCAR's number for him if both are known, or else by name."""
    return him[1] == driver if him[1] and driver else entries.same_name(him[0], name)


def theirs(number):
    """Whether the paint we've got for this number is for whoever's in the car: the same driver, for the same team."""
    _fresh()
    return _theirs(number)


def his():
    """The numbers Blaney and Hocevar are in: in the race that's on show, or else as far as anybody knows."""
    _fresh()
    return _his()


@functools.lru_cache(maxsize=None)
def _theirs(number):
    if number not in PAINT:
        return False
    team, *drivers = PAINTED_FOR.get(number) or (None,)
    now_in, known = _there.get(number), entries.who(number)
    name, driver = now_in or (known[:2] if known and (_now_on or not _there) else (None, None))
    if not name and not driver or not drivers:
        return True                                           # nobody's said otherwise
    if not any(_is(him, name, driver) for him in drivers):
        return False
    if _now_on and known and known[2] and _is((known[0], known[1]), name, driver):
        return entries.same_team(known[2], team)
    return True


@functools.lru_cache(maxsize=None)
def _his():
    out = []
    for him in entries.HIS:
        n = next((n for n, (name, driver) in _there.items() if _is(him, name, driver)), None)
        if n is None:
            n = entries.number_of(*him)
            if n in _there:                                   # (somebody else is in that one here)
                n = None
        if n:
            out.append(n)
    return tuple(out)


def real(number):
    """His car's real number (radio/badges.py), in our colour if it goes with paint of ours that's on the car. None if there isn't one."""
    return badges.badge(number, INKS[number] if number in INKS and theirs(number) else None)


def paint(number):
    """The two main colours: his car, and its roof."""
    return coat(number)[:2]


def coat(number):
    """All four: the back and sides, the roof, the nose and hood, the stripes."""
    _fresh()
    return _coat(number)


@functools.lru_cache(maxsize=None)
def _coat(number):
    if not number.isdigit() or theirs(number):
        return four(PAINT[number])
    colour = badges.main_colour(number)                       # nobody's looked up what this one's like yet: a plain car, in the colour of its number
    return four((colour, colour) if colour else (SPARE[sum(map(ord, number)) % len(SPARE)][0],) * 2)


def four(colours):
    return tuple(colours) if len(colours) == 4 else (colours[0], colours[1], colours[0], colours[1])


@functools.lru_cache(maxsize=None)
def tracks():
    """The ones that have been drawn."""
    try:
        return sorted(n for n in os.listdir(ASSETS) if os.path.exists(os.path.join(ASSETS, n, "track.json")))
    except OSError:
        return []


# ---------------------------------------------------------------------------
# Car numbers
# ---------------------------------------------------------------------------
_letters, _plates = {}, {}


def lettering(text, row, gap=0):
    """Words or numbers as a mask, in one of the cuts and sizes in letters.png (release/race_art/bake.py has the list)."""
    key = (text, row, gap)
    if key not in _letters:
        if "sheet" not in _letters:
            with Image.open(os.path.join(ASSETS, "letters.png")) as im:
                _letters["sheet"] = im.convert("L")
            with open(os.path.join(ASSETS, "letters.json")) as f:
                _letters["at"] = json.load(f)
        cut = _letters["at"][row]
        tall, marks = cut["tall"], [cut["at"].get(ch) for ch in text]
        im = Image.new("L", (max(1, sum(m[1] - 1 + gap if m else 3 for m in marks) + 1 - gap), tall + 2), 0)
        x = 0
        for m in marks:
            if m is None:                    # a space
                x += 3
                continue
            one = _letters["sheet"].crop((m[0], cut["top"], m[0] + m[1], cut["top"] + tall + 2))
            im.paste(255, (x, 0), one)
            x += m[1] - 1 + gap
        _letters[key] = im
    return _letters[key]


def red(num):
    """Whether his number's drawn red with a white edge, till the real one's been fetched."""
    return num in INKS and theirs(num)


def number(text, tall):
    """A car's number, the way it's painted on, 8, 10 or 13 px high."""
    return lettering("".join(ch for ch in text if ch.isdigit()), "plate%d" % tall)


def _light(c):
    return 0.30 * c[0] + 0.59 * c[1] + 0.11 * c[2]


def _apart(im, back):
    """How well a picture shows up on a colour."""
    dots = [(c, c[3]) for c in im.getdata() if c[3] > 90]
    return sum(a * (0.7 * abs(_light(c) - _light(back)) + 0.1 * sum(abs(c[i] - back[i]) for i in range(3))) for c, a in dots) / max(1, sum(a for _, a in dots))


BOARD = (14, 16, 22), (240, 241, 244)          # what a real number can go on, when his car's own colours would hide it
STANDS_OUT = 78                                # how different it has to be from what's behind it


def _fitted(im, w, h):
    k = min(w / im.width, h / im.height)
    return im.convert("RGBa").resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS).convert("RGBA")


def real_number(num, w, h, on=None):
    """The car's real number in a box this big, on whichever of his colours, black and white shows it up - or None
    while there isn't one (radio/badges.py)."""
    _fresh()
    picture = real(num)
    if picture is None:
        return None
    key = ("real", num, w, h, on)
    got = _plates.get(key)                                    # (held on to: the other thread may clear them all)
    if got is None:
        im = _fitted(picture, w - 2, h)
        apart = functools.partial(_apart, im)
        back = on
        if back is None:
            body, roof, nose, _ = coat(num)
            back = max((nose, body, roof), key=apart)
            if apart(back) < STANDS_OUT:
                back = max(BOARD, key=apart)
        out = Image.new("RGB", (w, h), back)
        out.paste(im, ((w - im.width) // 2, (h - im.height) // 2), im)
        got = _plates[key] = out, back
    return got[0]


def plate(num, w, h, tall, edge=None):
    """A little number plate in the car's colours: his real number, or one drawn in the board's lettering."""
    picture = real_number(num, w, h)
    if picture is not None:
        if edge is None:
            return picture
        key = (num, w, h, "real", edge)
        im = _plates.get(key)
        if im is None:
            im = Image.new("RGB", (w, h), edge)
            im.paste(real_number(num, w - 2, h - 2) or picture.resize((w - 2, h - 2)), (1, 1))
            _plates[key] = im
        return im
    key = (num, w, h, tall, edge)
    im = _plates.get(key)
    if im is None:
        body, roof = paint(num)
        bright = 0.30 * body[0] + 0.59 * body[1] + 0.11 * body[2]
        im = Image.new("RGB", (w, h), edge or ((104, 108, 122) if bright < 60 else tuple(int(v * 0.55) for v in body)))      # (a black car's plate has to show up on a black board)
        im.paste(body, (1, 1, w - 1, h - 1))
        m = number(num, tall)
        at = (w - m.width + 1) // 2, (h - m.height) // 2
        if red(num):
            big = Image.new("L", (m.width + 2, m.height + 2), 0)
            big.paste(m, (1, 1))
            im.paste((255, 255, 255), (at[0] - 1, at[1] - 1), big.filter(ImageFilter.MaxFilter(3)))
            ink = (222, 22, 32)
        else:
            ink = (16, 17, 22) if bright > 150 else (252, 252, 250)
        im.paste(ink, at, m)
        _plates[key] = im
    return im


# numbers small enough to go on a car's door: 4 by 5 pixels a figure
SMALL = {"0": (6, 9, 9, 9, 6), "1": (4, 12, 4, 4, 14), "2": (14, 1, 6, 8, 15), "3": (14, 1, 6, 1, 14), "4": (9, 9, 15, 1, 1),
         "5": (15, 8, 14, 1, 14), "6": (7, 8, 14, 9, 6), "7": (15, 1, 2, 4, 4), "8": (6, 9, 6, 9, 6), "9": (6, 9, 7, 1, 14)}


@functools.lru_cache(maxsize=400)
def door_number(num, lean):
    """A car's number for its door, leaning the way the car does (rows down for every 16 pixels along)."""
    figures = [SMALL[ch] for ch in num if ch in SMALL]
    if not figures:
        return None
    wide = len(figures) * 5 - 1
    drop = [int(round((i * 5 + 2 - wide / 2) * lean / 16.0)) for i in range(len(figures))]          # (a whole figure at a time, or they come out crooked)
    top = min(drop)
    im = Image.new("L", (wide, 5 + max(drop) - top), 0)
    for i, rows in enumerate(figures):
        for r, bits in enumerate(rows):
            for c in range(4):
                if bits >> (3 - c) & 1:
                    im.putpixel((i * 5 + c, r + drop[i] - top), 235)
    return im


@functools.lru_cache(maxsize=None)
def _ink(num):
    """What colour the number on his door is: whichever of white and black shows up, unless his roof's colour does."""
    body, roof = paint(num)
    light = lambda c: 0.30 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    if abs(light(body) - light(roof)) > 90:
        return roof
    return (18, 19, 24) if light(body) > 140 else (250, 250, 250)


def on_the_door(num, wide, tall, lean):
    """The car's real number for his door, no bigger than this, leaning the way the car does - or None. If the paint
    would hide it, it gets an edge of whichever of white and black shows it up."""
    picture = real(num)
    if picture is None:
        return None
    im = _fitted(picture, wide, tall)
    drop = int(round(im.width * abs(lean) / 16.0))
    out = Image.new("RGBA", (im.width + 2, im.height + drop + 2), (0, 0, 0, 0))
    for x in range(im.width):                                                 # a column at a time
        out.paste(im.crop((x, 0, x + 1, im.height)), (x + 1, 1 + int(round((x if lean > 0 else im.width - 1 - x) * abs(lean) / 16.0))))
    body, _, nose, _ = coat(num)                                              # (it reaches onto the front of the car)
    if min(_apart(im, body), _apart(im, nose)) < STANDS_OUT:
        edge = Image.new("RGBA", out.size, max(((250, 250, 250), (14, 15, 20)), key=functools.partial(_apart, im)) + (0,))
        edge.putalpha(out.getchannel("A").filter(ImageFilter.MaxFilter(3)).point(lambda v: int(v * 0.9)))
        edge.alpha_composite(out)
        out = edge
    return out


class Speedway:
    def __init__(self, name):
        self.here = os.path.join(ASSETS, name)
        with open(os.path.join(self.here, "track.json")) as f:
            m = json.load(f)
        self.name, self.lines, self.when, self.lanes = name, m["lines"], m["when"], m["lanes"]
        self.steps, self.turns, self.pits, self.spins = len(m["lines"][0]), m["turns"], m["pits"], m["spins"]
        self.longs, self.px = m["long"], m["px"]               # a car's length at each step round it, as a share of the lap and on the screen
        self.long = self.longs[0]                              # ...and at the line
        self.reach = int(max(p[1] + 0.5 * self.px[i] for line in self.lines for i, p in enumerate(line))) + 3          # the lowest row of the screen any car gets to
        self.which, self.which_pit = m["which"], m["which_pit"]
        self.pit, self.pit_f, self.lap, self.show, self.ways = m["pit"], m["pit_f"], m["lap"], m["show"], m.get("ways") or {}
        self.horizon, self.at, self.flag = m["horizon"], m["at"], m["flag"]
        self.pit_time = self.time_at(self.pit_f[0]), self.time_at(self.pit_f[-1])       # where pit road leaves and joins, as shares of a lap's time
        self.pictures = self._sheet("cars.png", m["pics"]["all"], 6)
        self.finished = {}                                     # cars all painted, by picture and number (see _finished)
        self.finished_from = None                              # what stamp() was when they were painted
        self.painted = {n: self._sheet("car_%s.png" % n, m["pics"][n], 2) for n in PAINTED if n in m["pics"]}

    def _sheet(self, name, places, parts):
        """[(its pictures, how far left and above its place on the track they start, (where its door is, and its lean) or None)]"""
        with Image.open(os.path.join(self.here, name)) as im:
            sheet = im.convert("RGBA")
        out = []
        for x, y, w, h, dx, dy, deep, *door in places:
            cut = [sheet.crop((x, y + j * deep, x + w, y + j * deep + h)) for j in range(parts)]
            if parts == 6:
                cut[1:5] = [c.getchannel("A") for c in cut[1:5]]
            out.append((cut, dx, dy, (door[0], door[1], int(round(door[2] * 16))) if door else None))
        return out

    def long_at(self, f):
        """How much of the lap a car's length takes up, f of the way round it."""
        return self.longs[int(f % 1.0 * self.steps)]

    def size(self, f):
        """...and how many pixels long it's drawn there."""
        return self.px[int(f % 1.0 * self.steps)]

    def line_up(self, lead, count, gap):
        """Two by two, nose to tail behind a car this far round (laps): where each row is. The rows are `gap` of a car's length
        apart as they're drawn there, so they string out as they get further off - or they'd run into each other."""
        rows = [lead]
        while len(rows) < (count + 1) // 2:
            rows.append(rows[-1] - gap * self.long_at(rows[-1]))
        return rows

    def along(self, share):
        """How far round the lap (0 to 1) a car is when this share of its lap time has gone."""
        share %= 1.0
        lo, hi = 0, self.steps
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.when[mid] <= share:
                lo = mid
            else:
                hi = mid
        a, b = self.when[lo], self.when[hi]
        return (lo + (share - a) / (b - a if b > a else 1)) / self.steps

    def time_at(self, f):
        """The other way: the share of the lap's time that's gone by this far round."""
        u = f % 1.0 * self.steps
        i = int(u)
        return self.when[i] + (self.when[i + 1] - self.when[i]) * (u - i)

    def gone(self, laps):
        """Laps gone by the clock (as radio/race.py has them) -> laps gone along the track."""
        whole = laps // 1.0
        return whole + self.along(laps - whole)

    def spot(self, f, lane=0.0):
        """Screen position f of the way round. lane: -1 the bottom of the track, 1 up against the wall."""
        u = f % 1.0 * self.steps
        i = int(u) % self.steps
        t, j = u - int(u), (i + 1) % self.steps
        a, b, k = (self.lines[0], self.lines[1], lane + 1.0) if lane < 0 else (self.lines[1], self.lines[2], lane)
        p, q, r, s = a[i], a[j], b[i], b[j]
        x0, y0 = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        x1, y1 = r[0] + (s[0] - r[0]) * t, r[1] + (s[1] - r[1]) * t
        return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k

    def pit_spot(self, s):
        """s of the way down pit road (0 to 1): the screen position, and which place on the lap it's beside."""
        u = max(0.0, min(1.0, s)) * (len(self.pit) - 1)
        i = min(int(u), len(self.pit) - 2)
        t, p, q = u - i, self.pit[i], self.pit[i + 1]
        x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        a, b = self.pit_f[i], self.pit_f[i + 1]
        f = (a + ((b - a + 0.5) % 1.0 - 0.5) * t) % 1.0
        for end, far in ((0.0, s), (1.0, 1.0 - s)):             # peeling off the track, and blending back on
            if far < 0.07:
                k = (1.0 - far / 0.07) ** 1.5
                x1, y1 = self.spot(self.pit_f[0] if end == 0.0 else self.pit_f[-1], -1.0)
                x, y = x + (x1 - x) * k, y + (y1 - y) * k
        return x, y, f

    def _finished(self, i, colours, number):
        """A car as it's drawn in picture i, all painted: (it, how far left and above its place on the track it starts). They're
        kept, so that after a lap or so everybody's been painted from every side and there's only putting them down left to do."""
        if self.finished_from != stamp():                     # another car's real number has come in, or somebody's in a different one
            self.finished_from = stamp()
            self.finished.clear()
            _fresh()
        key = i, number if number is not None else colours
        got = self.finished.get(key)
        if got is None:
            mine = self.painted.get(number) if number is not None and theirs(number) else None
            cut, dx, dy, door = (mine or self.pictures)[i]
            im = cut[0].copy()
            picture = on_the_door(number, 15, 8, door[2]) if door is not None and number is not None else None
            if mine:
                for layer in cut[1:]:
                    im.alpha_composite(layer)
            else:
                body, roof, nose, trim = coat(number) if number is not None else four(colours)
                layers = [(body, cut[1]), (nose, cut[2]), (roof, cut[3]), (trim, cut[4]), (None, cut[5])]
                m = door_number(number, door[2]) if door is not None and number is not None and picture is None else None
                if m is not None:
                    where = Image.new("L", im.size, 0)
                    where.paste(m, (int(round(door[0] - dx - m.width / 2)), int(round(door[1] - dy - m.height / 2))))
                    layers.append((_ink(number), where))
                for colour, mask in layers:
                    layer = mask
                    if colour is not None:
                        layer = Image.new("RGBA", im.size, tuple(colour) + (0,))
                        layer.putalpha(mask)
                    im.alpha_composite(layer)
            if picture is not None:
                x, y = door[0] - dx, door[1] - dy
                if mine:                                      # (theirs have a little one painted on already)
                    im.paste(paint(number)[0] + (255,), (int(round(x - 5)), int(round(y - 3)), int(round(x + 5)), int(round(y + 3))))
                im.alpha_composite(picture, (max(0, int(round(x - picture.width / 2))), max(0, int(round(y - picture.height / 2)))))
            if len(self.finished) >= KEPT:
                self.finished.clear()
            got = self.finished[key] = im, dx, dy
        return got

    def _put(self, pic, i, x, y, colours, number=None):
        im, dx, dy = self._finished(i, colours, number)
        pic.paste(im, (int(round(x + dx)), int(round(y - TOP + dy))), im)

    def car(self, pic, x, y, f, colours, number=None):
        """A car facing the way the track goes f of the way round it, onto a picture whose first row is TOP."""
        self._put(pic, self.which[int(f % 1.0 * self.steps)], x, y, colours, number)

    def pit_car(self, pic, x, y, s, colours, number=None):
        """...or the way pit road does, s of the way down it."""
        self._put(pic, self.turns + self.which_pit[int(max(0.0, min(1.0, s)) * (len(self.which_pit) - 1))], x, y, colours, number)

    def spin(self, pic, x, y, turned, colours, number=None):
        """...or out on the front stretch, turned this far round (1 = all the way)."""
        self._put(pic, self.turns + self.pits + int(turned % 1.0 * self.spins + 0.5) % self.spins, x, y, colours, number)


class Field:
    """Everybody on the track. Hand it where each car really is; it gets them there smoothly - a car's
    place is only corrected by its going a bit faster or slower, never by jumping - and finds them room."""

    def __init__(self, track):
        self.track = track
        self.pos, self.last = {}, {}           # car -> laps gone along the track, and where it was wanted last time
        self.rate = {}                         # ...and how fast that's moving (laps a second)
        self.lane, self.back = {}, {}          # car -> which lane it's in now, and how far back it's been squeezed (laps)

    def chase(self, want, dt, usual):
        """want: {number: laps gone along the track}; usual: laps a second. Returns where they are now."""
        for n in [n for n in self.pos if n not in want]:
            self.forget(n)
        for n, w in want.items():
            have = self.pos.get(n)
            if have is None or abs(w - have) > 0.45 or dt <= 0:
                self.pos[n] = w
            else:
                going = self.rate.get(n, usual)                                             # how fast his real place is moving
                going += (max(0.0, min(1.5 * usual, (w - self.last.get(n, w)) / dt)) - going) * min(1.0, dt * 3)
                self.rate[n] = going
                self.pos[n] = have + max(0.25 * going, min(max(1.4 * usual, 1.3 * going), going + (w - have) / 2.5)) * dt
            self.last[n] = w
        return self.pos

    def forget(self, n):
        for d in (self.pos, self.last, self.rate, self.lane, self.back):
            d.pop(n, None)

    def place(self, cars, dt):
        """cars: {number: laps gone, as a decimal}. Returns [(number, how far round, lane)], the far ones first."""
        t = self.track
        order = sorted(cars, key=lambda n: -(cars[n] % 1.0))
        if not order:
            return []
        gaps = [((cars[order[i - 1]] - cars[order[i]]) % 1.0, i) for i in range(len(order))]      # start behind the biggest gap
        start = max(gaps)[1]
        order = order[start:] + order[:start]
        first = cars[order[0]] % 1.0
        ends = [None] * len(t.lanes)           # the back of the last car in each lane, going backwards from the first
        out = []
        for n in order:
            true = (first - cars[n]) % 1.0     # how far behind the first of them
            if true > 0.999:
                true = 0.0
            was = self.lane.get(n)
            long = t.long_at(first - true)     # (they're drawn bigger than life, and the more so the further off they are)
            need, best = long * CLOSE, None
            for i, lane in enumerate(t.lanes):
                room = true if ends[i] is None else max(true, ends[i] + CLOSE * t.long_at(first - ends[i]))
                cost = (room - true) / need + (0.0 if was is None else abs(lane - was) * 0.22) + (0.10 * i if was is None else 0.03 * i)
                if best is None or cost < best[0]:
                    best = cost, i, room
            _, i, room = best
            ends[i] = room
            back, want = self.back.get(n), room - true
            quick = dt >= 1 or back is None
            give = GIVE * dt * long / t.size(first - true)
            back = want if quick else back + max(-give, min(give, want - back))
            lane = t.lanes[i] if was is None or dt >= 1 else was + max(-SLIDE * dt, min(SLIDE * dt, t.lanes[i] - was))
            self.back[n], self.lane[n] = back, lane
            out.append((n, (first - true - back) % 1.0, lane))
        for n in [n for n in self.lane if n not in cars]:
            self.lane.pop(n), self.back.pop(n, None)
        return sorted(out, key=lambda c: t.spot(c[1], c[2])[1])
