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

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "themes", "race_assets")
TOP = 170                          # the first row anything on the track reaches
CLOSE = 1.10                       # how near two cars in one lane get, in car lengths
SLIDE = 0.55                       # how fast they change lanes (of the track's half width a second)
GIVE = 13.0                        # how fast a bunched-up car drops into its slot (pixels a second)
APRON = -1.45                      # the lane for a car that's in trouble: down off the banking

# Each number's car, near enough: its main colour, and its roof's. (The real ones change their paint most weeks.)
PAINT = {
    "1": ((30, 72, 156), (240, 240, 244)), "2": ((240, 240, 242), (206, 30, 40)), "3": ((30, 30, 34), (206, 176, 96)), "4": ((26, 62, 144), (250, 206, 40)),
    "5": ((22, 66, 170), (244, 244, 246)), "6": ((34, 50, 96), (206, 212, 222)), "7": ((22, 146, 96), (244, 244, 246)), "8": ((214, 40, 44), (244, 244, 246)),
    "9": ((18, 64, 156), (250, 206, 40)), "10": ((66, 154, 206), (244, 244, 246)), "11": ((244, 244, 246), (20, 92, 184)), "12": ((216, 246, 34), (28, 52, 190)),
    "16": ((240, 112, 30), (244, 244, 246)), "17": ((18, 96, 188), (230, 42, 48)), "19": ((40, 42, 48), (240, 122, 32)), "20": ((32, 134, 72), (244, 244, 246)),
    "21": ((244, 244, 246), (210, 34, 40)), "22": ((250, 196, 20), (214, 34, 38)), "23": ((196, 26, 38), (250, 206, 40)), "24": ((22, 44, 116), (232, 62, 52)),
    "33": ((34, 96, 66), (244, 244, 246)), "34": ((206, 36, 44), (250, 214, 60)), "35": ((32, 34, 38), (134, 216, 44)), "38": ((32, 114, 186), (250, 214, 60)),
    "41": ((206, 36, 44), (32, 34, 38)), "42": ((42, 154, 82), (244, 244, 246)), "43": ((100, 178, 224), (230, 52, 52)), "44": ((124, 128, 136), (32, 34, 38)),
    "45": ((34, 34, 40), (210, 32, 46)), "47": ((22, 84, 176), (244, 244, 246)), "48": ((100, 44, 146), (240, 72, 152)), "51": ((92, 172, 62), (32, 34, 38)),
    "54": ((40, 42, 46), (64, 184, 74)), "60": ((200, 42, 52), (26, 54, 116)), "67": ((240, 132, 32), (32, 34, 38)), "71": ((240, 142, 42), (26, 54, 116)),
    "77": ((18, 19, 24), (248, 248, 248)), "78": ((26, 144, 154), (244, 244, 246)), "84": ((42, 190, 220), (26, 54, 116)), "88": ((22, 40, 102), (228, 42, 62)),
    "97": ((114, 64, 204), (244, 244, 246)),
}
SPARE = [((186, 190, 198), (40, 60, 120)), ((60, 120, 90), (240, 240, 244)), ((170, 90, 50), (240, 240, 244)), ((90, 60, 130), (250, 210, 60)), ((230, 230, 232), (90, 94, 104))]
SWEEPER = (250, 250, 250), (244, 150, 30)
PAINT["pace car"] = (248, 248, 250), (32, 80, 190)
KEPT = 7000                        # how many finished cars to keep (the whole field, from every side)
PAINTED = ("12", "77")             # these two have pictures of their own: Blaney's yellow one and Hocevar's black one with the red 77
RED_ON_WHITE = ("77",)             # whose number's red with a white edge


def paint(number):
    got = PAINT.get(number)
    return got if got is not None else SPARE[sum(map(ord, number)) % len(SPARE)]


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


def number(text, tall):
    """A car's number, the way it's painted on, 8, 10 or 13 px high."""
    return lettering("".join(ch for ch in text if ch.isdigit()), "plate%d" % tall)


def plate(num, w, h, tall, edge=None):
    """A little number plate in the car's colours."""
    key = (num, w, h, tall, edge)
    if key not in _plates:
        body, roof = paint(num)
        bright = 0.30 * body[0] + 0.59 * body[1] + 0.11 * body[2]
        im = Image.new("RGB", (w, h), edge or ((104, 108, 122) if bright < 60 else tuple(int(v * 0.55) for v in body)))      # (a black car's plate has to show up on a black board)
        im.paste(body, (1, 1, w - 1, h - 1))
        m = number(num, tall)
        at = (w - m.width + 1) // 2, (h - m.height) // 2
        if num in RED_ON_WHITE:
            big = Image.new("L", (m.width + 2, m.height + 2), 0)
            big.paste(m, (1, 1))
            im.paste((255, 255, 255), (at[0] - 1, at[1] - 1), big.filter(ImageFilter.MaxFilter(3)))
            ink = (222, 22, 32)
        else:
            ink = (16, 17, 22) if bright > 150 else (252, 252, 250)
        im.paste(ink, at, m)
        _plates[key] = im
    return _plates[key]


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
        self.pictures = self._sheet("cars.png", m["pics"]["all"], 4)
        self.finished = {}                                     # cars all painted, by picture and number (see _finished)
        self.painted = {n: self._sheet("car_%s.png" % n, m["pics"][n], 2) for n in PAINTED if n in m["pics"]}

    def _sheet(self, name, places, parts):
        """[(its pictures, how far left and above its place on the track they start, (where its door is, and its lean) or None)]"""
        with Image.open(os.path.join(self.here, name)) as im:
            sheet = im.convert("RGBA")
        out = []
        for x, y, w, h, dx, dy, deep, *door in places:
            cut = [sheet.crop((x, y + j * deep, x + w, y + j * deep + h)) for j in range(parts)]
            if parts == 4:
                cut[1], cut[2] = cut[1].getchannel("A"), cut[2].getchannel("A")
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
        key = i, number if number is not None else colours
        got = self.finished.get(key)
        if got is None:
            mine = self.painted.get(number)
            cut, dx, dy, door = (mine or self.pictures)[i]
            im = cut[0].copy()
            if mine:
                for layer in cut[1:]:
                    im.alpha_composite(layer)
            else:
                layers = [(colours[0], cut[1]), (colours[1], cut[2]), (None, cut[3])]
                m = door_number(number, door[2]) if door is not None and number is not None else None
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
