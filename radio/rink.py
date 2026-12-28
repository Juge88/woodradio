"""Hockey on the Flyers face: two little teams playing on the arena's ice, seen
from an upper-deck seat at center ice, and the resurfacer between periods.

Everything here is worked out in feet on a real 200 x 85 rink (x to the right,
y away from us, 0,0 at center ice) and put on the screen by spot(). The
players only follow the puck about: it's a picture of a hockey game, not the
real plays - except goals. The NHL's feed gives a goal away before the TV
shows it, and the radio holds it back by the goal delay; goal_coming() uses
that head start to have the team that scored win the puck, set the play up and
put it in the net at the very moment the light goes on.
"""

import math
import random

from PIL import Image, ImageDraw

# the seat: how the arena picture was drawn (release/flyers_art/arena.py)
FOCAL, SEAT_UP, HORIZON, CENTER_AWAY = 322.0, 120.0, 37.0, 179.5
BIGGER = 1.42                       # players are drawn this much over life size, to read at arm's length

# (main colour, second colour) of every sweater
TEAMS = {
    "PHI": ((250, 92, 22), (22, 20, 22)), "ANA": ((252, 76, 2), (20, 20, 20)), "BOS": ((24, 22, 22), (255, 184, 28)),
    "BUF": ((0, 48, 135), (255, 184, 28)), "CGY": ((210, 0, 28), (250, 175, 25)), "CAR": ((206, 17, 38), (24, 22, 24)),
    "CHI": ((207, 10, 44), (24, 22, 22)), "COL": ((111, 38, 61), (35, 97, 146)), "CBJ": ((0, 38, 100), (206, 17, 38)),
    "DAL": ((0, 104, 71), (24, 24, 26)), "DET": ((206, 17, 38), (246, 244, 240)), "EDM": ((255, 90, 20), (4, 30, 80)),
    "FLA": ((200, 16, 46), (4, 30, 66)), "LAK": ((24, 24, 26), (162, 170, 173)), "MIN": ((2, 90, 60), (165, 25, 46)),
    "MTL": ((175, 30, 45), (25, 33, 104)), "NSH": ((255, 184, 28), (4, 30, 66)), "NJD": ((206, 17, 38), (24, 22, 22)),
    "NYI": ((0, 83, 155), (244, 125, 48)), "NYR": ((0, 56, 168), (206, 17, 38)), "OTT": ((218, 26, 50), (24, 22, 22)),
    "PIT": ((24, 22, 22), (252, 181, 20)), "SJS": ((0, 109, 117), (24, 22, 22)), "SEA": ((0, 22, 40), (153, 217, 217)),
    "STL": ((0, 47, 135), (252, 181, 20)), "TBL": ((0, 40, 104), (246, 244, 240)), "TOR": ((0, 32, 91), (246, 244, 240)),
    "UTA": ((105, 179, 231), (22, 22, 24)), "VAN": ((0, 32, 91), (0, 132, 61)), "VGK": ((180, 151, 90), (51, 63, 72)),
    "WSH": ((200, 16, 46), (4, 30, 66)), "WPG": ((4, 30, 66), (172, 22, 44)),
}
WHITE, DARK, SKIN = (240, 238, 234), (22, 20, 24), (222, 178, 146)


def _dark(c):
    return max(c) < 70


def _strength(c):
    """How much of a colour a colour is: 0 for black, grey and white."""
    return max(c) - min(c)


def sweater(team, home):
    """What a side wears: (sweater, shoulders, stripes, helmet, socks, pants).
    The home side is in its main colour with its second colour's helmet. The
    visitors are in white, with everything else in their two colours - and the
    brighter of the two on their heads and legs, so Boston is black and gold
    from across the room and not just black and white."""
    main, second = TEAMS.get(team) or ((120, 124, 132), (30, 30, 34))
    if home:
        stripe = second if not (_dark(main) and _dark(second)) else WHITE
        if team == "PHI":
            return main, main, WHITE, DARK, main, DARK
        return main, main, stripe, second, main if not _dark(main) else second, DARK
    bright = second if _dark(main) or (_strength(second) > 90 and _strength(main) < 60) else main
    other = main if bright is second else second
    if other == bright or min(other) > 200:                 # (a white second colour: Toronto, Tampa, Detroit)
        other = main
    ours = TEAMS["PHI"][0]
    if team != "PHI" and sum(abs(a - b) for a, b in zip(bright, ours)) < 90:
        return WHITE, bright, other, other, WHITE, other    # Anaheim and Edmonton: not in orange helmets next to the Flyers
    return WHITE, main, bright if _dark(main) else other, bright, bright, DARK if not _dark(main) else main


def spot(x, y, up=0.0):
    """Feet on the rink -> (screen x, screen y, pixels to a foot there)."""
    away = CENTER_AWAY + y
    return 240 + FOCAL * x / away, HORIZON + FOCAL * (SEAT_UP - up) / away, FOCAL / away


# ----------------------------------------------------------------------
# The players' pictures: drawn big in each team's colours, then shrunk
# ----------------------------------------------------------------------
_sprites = {}
FINE = 8
STRIDE = {0: ((0.7, 0.0), (-0.7, 0.0)), 1: ((1.0, 0.0), (-2.2, 0.7)), 2: ((-1.6, 0.35), (1.3, 0.0))}


def _figure(kit, view, pose, px):
    """One player. view: side (facing right) / away / near / goalie. px: pixels to a foot."""
    shirt, yoke, trim, helmet, socks, pants = kit
    k = px * FINE
    w, h, foot = 16.0, 10.0, 1.2
    im = Image.new("RGBA", (int(w * k), int(h * k)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    edge = tuple(int(c * 0.26) for c in (shirt if shirt != WHITE else yoke))

    def at(p):
        return (p[0] + w / 2) * k, (h - foot - p[1]) * k

    def limb(points, colour, thick, line=True):
        if line:
            limb(points, edge, thick + 0.55, False)
        pts = [at(p) for p in points]
        d.line(pts, fill=colour, width=max(1, int(thick * k)), joint="curve")
        for x, y in (pts[0], pts[-1]):
            r = thick * k / 2
            d.ellipse([x - r, y - r, x + r, y + r], fill=colour)

    def ball(p, r, colour):
        for grow, c in ((0.28, edge), (0, colour)):
            x, y = at(p)
            q = (r + grow) * k
            d.ellipse([x - q, y - q, x + q, y + q], fill=c)
    x0, y0 = at((-2.6, 0.45))
    x1, y1 = at((2.8, -0.55))
    d.ellipse([x0, y0, x1, y1], fill=(16, 18, 28, 110))
    if view == "goalie":
        pad = WHITE
        limb([(-1.1, 2.6), (-1.7, 0.4)], pad, 1.7)
        limb([(1.1, 2.6), (1.7, 0.4)], pad, 1.7)
        limb([(-1.6, 1.4), (-1.65, 1.2)], socks, 1.5, False)
        limb([(1.6, 1.4), (1.65, 1.2)], socks, 1.5, False)
        limb([(0, 3.0), (0, 4.6)], shirt, 3.1)
        limb([(-1.3, 4.3), (-2.6, 3.0)], shirt, 1.2)
        limb([(1.3, 4.3), (2.6, 3.0)], shirt, 1.2)
        limb([(-0.9, 2.75), (0.9, 2.75)], trim, 0.8, False)
        limb([(-0.9, 4.95), (0.9, 4.95)], yoke, 0.8, False)
        ball((-2.8, 2.8), 0.8, pad)
        ball((2.8, 2.8), 0.7, DARK)
        limb([(2.8, 2.8), (0.8, 0.1), (-0.7, 0.1)], (214, 176, 122), 0.5, False)
        ball((0, 6.0), 0.95, helmet)
        ball((0.05, 5.75), 0.42, (200, 204, 210))
        return _shrink(im)
    front, back = STRIDE[pose]
    if view == "side":
        limb([(-0.2, 2.7), (back[0] * 0.45 - 0.1, 1.5), (back[0], back[1] + 0.5)], socks, 0.95)
        limb([(back[0] - 0.7, back[1] + 0.12), (back[0] + 0.8, back[1] + 0.12)], DARK, 0.5, False)
        limb([(1.0, 4.6), (2.5, 3.0), (5.0, 0.2), (6.1, 0.25)], (196, 150, 98), 0.42, False)
        limb([(4.9, 0.22), (6.1, 0.27)], DARK, 0.6, False)
        limb([(0.1, 2.7), (front[0] * 0.6 + 0.4, 1.5), (front[0], front[1] + 0.5)], socks, 1.05)
        limb([(front[0] - 0.7, front[1] + 0.12), (front[0] + 0.9, front[1] + 0.12)], DARK, 0.5, False)
        limb([(-0.35, 3.0), (0.25, 2.2)], pants, 1.9)
        limb([(-0.1, 3.5), (0.9, 4.9)], shirt, 2.15)
        limb([(0.45, 5.35), (1.35, 4.95)], yoke, 0.80, False)
        limb([(-0.80, 3.45), (0.70, 3.0)], trim, 0.80, False)
        limb([(1.0, 4.7), (1.7, 3.7), (2.4, 3.1)], shirt, 0.95)
        limb([(1.05, 4.85), (1.15, 4.65)], yoke, 0.90, False)
        limb([(1.70, 3.72), (2.1, 3.35)], trim, 0.98, False)
        ball((2.45, 3.0), 0.5, DARK)
        ball((1.75, 5.75), 0.62, SKIN)
        ball((1.55, 6.15), 0.80, helmet)
    else:
        near = view == "near"
        s = 1 if pose != 2 else -1
        spread = 0.9 if pose == 0 else 1.7
        limb([(-0.5, 2.6), (-spread if s > 0 else -0.6, 0.5 + (0.5 if s > 0 and pose else 0))], socks, 1.0)
        limb([(0.5, 2.6), (spread if s < 0 else 0.6, 0.5 + (0.5 if s < 0 and pose else 0))], socks, 1.0)
        limb([(-0.55, 2.9), (0.55, 2.9)], pants, 1.7)
        if near:
            limb([(0.9, 3.2), (3.2, 0.2), (4.2, 0.2)], (196, 150, 98), 0.42, False)
        limb([(0, 3.7), (0, 4.8)], shirt, 2.7)
        limb([(-1.0, 3.25), (1.0, 3.25)], trim, 0.80, False)
        limb([(-1.3, 4.7), (-1.9, 3.4)], shirt, 0.95)
        limb([(1.3, 4.7), (1.9, 3.4)], shirt, 0.95)
        limb([(-1.2, 5.1), (1.2, 5.1)], yoke, 0.70, False)
        for q in (-1, 1):
            limb([(q * 1.68, 3.85), (q * 1.8, 3.6)], trim, 0.95, False)
        if not near:
            limb([(1.9, 3.3), (3.4, 0.4), (4.2, 0.35)], (196, 150, 98), 0.42, False)
        if near:
            ball((0, 5.85), 0.62, SKIN)
        ball((0, 6.25), 0.82, helmet)
    return _shrink(im)


def _shrink(im):
    return im.resize((max(1, im.width // FINE), max(1, im.height // FINE)), Image.LANCZOS)


def warm_up_pictures(kits, rest=None):
    """Draw every picture these two sides can need, off the drawing loop."""
    away, near = 322.0 / (CENTER_AWAY + 40), 322.0 / (CENTER_AWAY - 40)
    sizes = sorted({round(px * BIGGER * 5) / 5.0 for px in [away + (near - away) * i / 24.0 for i in range(25)]})
    for kit in kits:
        for size in sizes:
            for view, poses in (("side", 3), ("away", 3), ("near", 3), ("goalie", 1)):
                for pose in range(poses):
                    for flip in (False, True):
                        player_picture(kit, view, pose, flip, size / BIGGER)
                    if rest:
                        rest()


def player_picture(kit, view, pose, flip, px):
    size = round(px * BIGGER * 5) / 5.0
    key = (kit, view, pose, flip, size)
    im = _sprites.get(key)
    if im is None:
        im = _figure(kit, view, pose, size)
        if flip:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        if len(_sprites) > 700:
            _sprites.clear()
        _sprites[key] = im
    return im, size


# ----------------------------------------------------------------------
# The game
# ----------------------------------------------------------------------
ROLES = ("C", "LW", "RW", "LD", "RD", "G")
TOP_SPEED, PUSH = 21.0, 30.0                    # feet a second, and how hard they can turn or stop
SETUP = 9.0                                     # how long before a goal its play starts coming together
DOTS = [(0, 0), (-69, 22), (-69, -22), (69, 22), (69, -22), (-20, 22), (-20, -22), (20, 22), (20, -22)]


def _toward(a, b, most):
    d = math.hypot(b[0] - a[0], b[1] - a[1])
    k = 1.0 if d <= most or d == 0 else most / d
    return (b[0] - a[0]) * k, (b[1] - a[1]) * k


def _inside(x, y, by=3.0):
    """Keep a spot on the ice, corners and all."""
    a, b, r = 100 - by, 42.5 - by, 28 - by
    x, y = max(-a, min(a, x)), max(-b, min(b, y))
    cx, cy = abs(x) - (a - r), abs(y) - (b - r)
    if cx > 0 and cy > 0:
        d = math.hypot(cx, cy)
        if d > r:
            x, y = math.copysign(a - r + cx * r / d, x), math.copysign(b - r + cy * r / d, y)
    return x, y


class Player:
    def __init__(self, team, role, x, y):
        self.team, self.role = team, role
        self.x, self.y, self.vx, self.vy = x, y, 0.0, 0.0
        self.face = 1.0 if team == 0 else -1.0
        self.stride = random.random() * 3
        self.view = "goalie" if role == "G" else "side"
        self.drift = random.uniform(0, 6.28)

    def go(self, tx, ty, dt, speed):
        tx, ty = _inside(tx, ty)
        wx, wy = _toward((self.x, self.y), (tx, ty), 9.0)
        wx, wy = wx / 9.0 * speed, wy / 9.0 * speed
        ax, ay = _toward((self.vx, self.vy), (wx, wy), PUSH * dt)
        self.vx += ax
        self.vy += ay
        self.x, self.y = _inside(self.x + self.vx * dt, self.y + self.vy * dt)
        v = math.hypot(self.vx, self.vy)
        self.stride += dt * (0.4 + v / 9.0) if v > 4 else 0
        if self.role != "G" and v > 3.5:
            if abs(self.vy) > 1.5 * abs(self.vx):
                self.view = "away" if self.vy > 0 else "near"
            elif abs(self.vx) > 0.85 * abs(self.vy):
                self.view = "side"
            if abs(self.vx) > 2.5:
                self.face = math.copysign(1.0, self.vx)

    def pose(self):
        v = math.hypot(self.vx, self.vy)
        return 0 if v < 5 else (1, 0, 2, 0)[int(self.stride * 2) % 4]


class Game:
    """Two teams and a puck. Team 0 is the Flyers; way = +1 if they shoot at the right-hand net."""

    def __init__(self, seed=None):
        self.dice = random.Random(seed)
        self.way = 1
        self.t = 0.0
        self.goals = []                         # [(when, team, name)] still to be scored
        self.done = set()                       # the names of the ones they've scored
        self.set_up = False
        self.scored = None                      # (when, team, scorer) while they celebrate
        self.reset()

    def reset(self):
        self.players = [Player(t, r, *self._lineup(t, r, (0, 0))) for t in (0, 1) for r in ROLES]
        self.puck = [0.0, 0.0]
        self.owner = None
        self.flight = None                      # a pass or a shot on its way: (from, to, left, all, kind, who)
        self.faceoff((0, 0))

    def attack(self, team):
        return self.way if team == 0 else -self.way

    def goals_coming(self, goals):
        """Every goal on its way: [(when, team, name)], when by this game's own clock. Handed
        in afresh each time, so one that's taken back (offside, a high stick) is forgotten."""
        self.goals = sorted(g for g in goals if g[2] not in self.done)

    def goal_now(self, team):
        """A goal nobody saw coming (no delay set, or the picture's only just come up)."""
        if self.scored is not None and self.t - self.scored[0] < 3:
            return
        a = self.attack(team)
        self.flight = self.owner = None
        self.scored = (self.t, team, max(self._side(team), key=lambda p: a * p.x))

    def _lineup(self, team, role, dot):
        a = self.attack(team)
        off = {"C": (-3.2, 0), "LW": (-4, 15), "RW": (-4, -15), "LD": (-20, 9), "RD": (-20, -9)}
        if role == "G":
            return -a * 84.5, 0.0
        dx, dy = off[role]
        return _inside(dot[0] + a * dx, dot[1] + dy, 4)

    def faceoff(self, dot):
        self.dot = dot
        self.owner = self.flight = None
        self.drop_at = None
        self.stage = "lining up"
        self.stage_t = self.t
        self.next_whistle = self.t + self.dice.uniform(45, 80)

    def _side(self, team, goalie=False):
        return [p for p in self.players if p.team == team and (goalie or p.role != "G")]

    def _nearest(self, team, x, y, skip=None):
        return min((p for p in self._side(team) if p is not skip), key=lambda p: math.hypot(p.x - x, p.y - y))

    def _give(self, p):
        self.owner, self.flight = p, None
        self.act_at = self.t + self.dice.uniform(0.9, 2.3)
        self.weave = self.dice.uniform(-30, 16)

    def _send(self, to, speed, kind, who=None):
        a = (self.puck[0], self.puck[1])
        x, y = (to.x + to.vx * 0.35, to.y + to.vy * 0.35) if kind == "pass" else to
        secs = max(0.12, math.hypot(x - a[0], y - a[1]) / speed)
        self.flight = [a, (x, y), secs, secs, kind, to if kind == "pass" else who]
        self.owner = None

    # -- one step ------------------------------------------------------
    def step(self, dt):
        self.t += dt
        if self.scored is not None:
            self._celebrate(dt)
        elif self.stage == "lining up":
            self._line_up(dt)
        else:
            self._play(dt)
        self._spread(dt)

    def _line_up(self, dt):
        far = 0.0
        for p in self.players:
            x, y = self._lineup(p.team, p.role, self.dot)
            p.go(x, y, dt, 15.0)
            far = max(far, math.hypot(p.x - x, p.y - y))
            if math.hypot(p.vx, p.vy) < 3 and p.role != "G":
                p.view, p.face = "side", float(self.attack(p.team))
        self.puck = [self.dot[0], self.dot[1]]
        if self.drop_at is None and (far < 3.0 or self.t - self.stage_t > 6):
            self.drop_at = self.t + 1.0
        soon = self.goals and self.goals[0][0] - self.t < SETUP
        if (self.drop_at is not None and self.t >= self.drop_at) or soon:
            self.stage = "play"
            team = self.goals[0][1] if soon else self.dice.randint(0, 1)
            self._give(self.dice.choice([p for p in self._side(team) if p.role[1:] == "D"]))

    def _play(self, dt):
        coming = self.goals[0] if self.goals and self.goals[0][0] - self.t < SETUP else None
        left = coming[0] - self.t if coming else None
        if coming and left < -1.5:                      # missed it (the picture wasn't up): let it go
            self.done.add(coming[2])
            return
        # the puck
        if self.flight is not None:
            a, b, secs, whole, kind, who = self.flight
            secs -= dt
            self.flight[2] = secs
            u = 1.0 - max(0.0, secs) / whole
            if kind == "pass":
                b = self.flight[1] = (b[0] + (who.x - b[0]) * min(1, dt * 6), b[1] + (who.y - b[1]) * min(1, dt * 6))
            self.puck = [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u]
            if secs <= 0:
                if kind == "pass":
                    self._give(who)
                elif kind == "goal":
                    if coming:
                        self.done.add(coming[2])
                    self.scored = (self.t, who.team, who)
                    self.flight = None
                    return
                else:                                   # a save: covered now and then, or a rebound
                    shot_at = 1 if b[0] > 0 else -1
                    if self.dice.random() < 0.35 and not coming:
                        return self.faceoff((69 * shot_at, self.dice.choice((-22, 22))))
                    corner = (shot_at * self.dice.uniform(66, 88), self.dice.choice((-1, 1)) * self.dice.uniform(14, 32))
                    team = coming[1] if coming else self.dice.choice((0, 1, 1 if self.attack(0) == shot_at else 0))
                    self._send(self._nearest(team, *corner), 48, "pass")
        o = self.owner
        if o is not None:
            a = self.attack(o.team)
            v = math.hypot(o.vx, o.vy)
            hx, hy = (o.vx / v, o.vy / v) if v > 3 else (o.face, 0)
            self.puck = [o.x + hx * 4.5, o.y + hy * 3.2 - 0.4]
            if coming and o.team != coming[1]:
                self._give(self._nearest(coming[1], o.x, o.y))      # they win it back
                o = self.owner
                a = self.attack(o.team)
            deep = a * o.x
            if coming:
                if left < 0.62:
                    corner = self.dice.choice((-1, 1)) * 2.4
                    self._send((a * 91.0, corner), 1, "goal", o)
                    self.flight[2] = self.flight[3] = max(0.12, left)
                elif left < 2.4 and self.t >= self.act_at - 0.4 and not self.set_up:
                    self.set_up = True
                    slot = min((p for p in self._side(o.team) if p is not o), key=lambda p: math.hypot(p.x - a * 66, p.y))
                    self._send(slot, 80, "pass")
                elif left > 3 and self.t >= self.act_at:
                    self._pass(o, a, sure=True)
            elif self.t >= self.act_at:
                self.set_up = False
                if deep > 48 and self.dice.random() < 0.42:
                    self._send((a * 85.0, self.dice.uniform(-2, 2)), 95, "shot", o)
                else:
                    self._pass(o, a)
            elif self.t > self.next_whistle and self.dice.random() < dt:
                return self.faceoff(min(DOTS, key=lambda q: math.hypot(q[0] - o.x, q[1] - o.y)))
            else:
                foe = self._nearest(1 - o.team, o.x, o.y)
                if math.hypot(foe.x - o.x, foe.y - o.y) < 5 and self.dice.random() < 0.30 * dt:
                    self._give(foe)                                 # poked away
        self._skate(dt, coming)

    def _pass(self, o, a, sure=False):
        mates = [p for p in self._side(o.team) if p is not o and 12 < math.hypot(p.x - o.x, p.y - o.y) < 75]
        if not mates:
            self.act_at = self.t + 0.5
            return
        best = max(mates, key=lambda p: a * (p.x - o.x) * 0.5 + self.dice.uniform(0, 32)
                   + min(14, math.hypot(*(lambda f: (f.x - p.x, f.y - p.y))(self._nearest(1 - o.team, p.x, p.y)))))
        if not sure and self.dice.random() < 0.20:
            best = self._nearest(1 - o.team, (o.x + best.x) / 2, (o.y + best.y) / 2)    # picked off
        self._send(best, 62, "pass")

    def _skate(self, dt, coming):
        px, py = self.puck
        side = self.owner.team if self.owner else (self.flight[5].team if self.flight and self.flight[5] else 0)
        a = self.attack(side)
        in_zone = a * px > 26
        for p in self._side(side):
            wob = math.sin(self.t * 0.7 + p.drift) * 5
            if p is self.owner:
                tx = a * (66 if not in_zone else 60 + 14 * math.sin(self.t * 0.6 + p.drift))
                ty = self.weave if not in_zone else self.weave * 0.9 + 8 * math.sin(self.t * 0.9 + p.drift)
                p.go(tx, ty, dt, TOP_SPEED)
                continue
            if in_zone:
                tx, ty = {"C": (a * 66, -py * 0.5 - 6), "LW": (a * 79, 15), "RW": (a * 80, -29), "LD": (a * 34, 12), "RD": (a * 36, -26)}[p.role]
            else:
                tx, ty = {"C": (px + a * 16, -py * 0.4 - 4), "LW": (px + a * 30, 21), "RW": (px + a * 28, -32),
                          "LD": (px - a * 24, 10), "RD": (px - a * 32, -20)}[p.role]
                if a * tx > 23:
                    tx = a * 23                                     # onside
            p.go(tx + wob, ty + wob * 0.6, dt, TOP_SPEED * 0.92)
        foes = self._side(1 - side)
        chaser = min(foes, key=lambda p: math.hypot(p.x - px, p.y - py) + (0 if p.role in ("C", "LW", "RW") else 14))
        for p in foes:
            wob = math.sin(self.t * 0.8 + p.drift) * 4
            if p is chaser:
                p.go(px + a * 4, py, dt, TOP_SPEED * (0.72 if coming else 0.9))
                continue
            deep = max(px * a, -30)
            tx, ty = {"C": (deep + 18, -py * 0.3 - 4), "LW": (deep * 0.6 + 10, -29), "RW": (deep * 0.6 + 8, 14),
                      "LD": (max(deep + 24, 44), -18 + py * 0.2), "RD": (max(deep + 32, 58), 8 + py * 0.2)}[p.role]
            p.go(a * min(82, tx) + wob, ty + wob, dt, TOP_SPEED * 0.85)
        for p in self.players:
            if p.role == "G":
                net = -self.attack(p.team)
                ty = max(-3.2, min(3.2, py * 0.12))
                if coming and p.team != coming[1] and self.flight and self.flight[4] == "goal":
                    ty = -math.copysign(4.0, self.flight[1][1])     # goes the wrong way
                p.x += (net * 84.5 - p.x) * min(1, dt * 3)
                p.y += (ty - p.y) * min(1, dt * 4)

    def _celebrate(self, dt):
        when, team, scorer = self.scored
        past = self.t - when
        a = self.attack(team)
        hx, hy = a * 76, -20
        for p in self._side(team):
            if p is scorer:
                p.go(hx, hy, dt, 20)
            else:
                turn = p.drift + self.t * 0.6
                p.go(scorer.x + 5 * math.cos(turn), scorer.y + 4 * math.sin(turn), dt, 19)
        for p in self._side(1 - team):
            x, y = self._lineup(p.team, p.role, (0, 0))
            p.go(x, y, dt, 9)
        if past > 9.0:
            self.scored = None
            self.set_up = False
            self.faceoff((0, 0))

    def _spread(self, dt):
        """Nobody skates through anybody."""
        room = 9.0
        men = [p for p in self.players if p.role != "G"]
        for i, p in enumerate(men):
            for q in men[i + 1:]:
                dx, dy = q.x - p.x, q.y - p.y
                d = math.hypot(dx, dy) or 0.1
                if d < room:
                    k = (room - d) / d * min(1.0, dt * 5) * 0.5
                    p.x, p.y, q.x, q.y = p.x - dx * k, p.y - dy * k, q.x + dx * k, q.y + dy * k

    def warm_up(self, dt):
        """Before the game: each side circles its own end."""
        self.t += dt
        for i, p in enumerate(self.players):
            own = -self.attack(p.team)
            if p.role == "G":
                p.x, p.y = own * 84.5, math.sin(self.t * 0.8) * 2
                continue
            turn = (self.t * 0.42 + ROLES.index(p.role) * 1.2566) * (1 if p.team else -1)
            p.go(own * 52 + 30 * math.cos(turn), 25 * math.sin(turn), dt, 17)
        self.puck = None

    def salute(self, dt):
        """After a win: the Flyers round center ice, sticks up to the crowd; the others have gone in."""
        self.t += dt
        self.puck, self.scored = None, None
        for i, p in enumerate(q for q in self.players if q.team == 0):
            turn = i * 1.0472 + self.t * 0.10
            p.go(26 * math.cos(turn), -6 + 17 * math.sin(turn), dt, 9)
            if p.role == "G":
                p.x += (26 * math.cos(turn) - p.x) * min(1, dt)
                p.y += (-6 + 17 * math.sin(turn) - p.y) * min(1, dt)

    # -- onto the screen -------------------------------------------------
    def draw(self, frame, kits, top=0, teams=(0, 1)):
        """The players, the far ones first, and the puck. frame is the screen from row `top` down."""
        things = [(p.y, p) for p in self.players if p.team in teams]
        if self.puck is not None and self.scored is None:
            things.append((self.puck[1], None))
        for _, p in sorted(things, key=lambda v: -v[0]):
            if p is None:
                x, y, px = spot(self.puck[0], self.puck[1])
                y -= top
                ImageDraw.Draw(frame).ellipse([x - 1.6, y - 1.1, x + 1.6, y + 0.9], fill=(12, 11, 14))
                continue
            x, y, px = spot(p.x, p.y)
            y -= top
            view = p.view
            im, size = player_picture(kits[p.team], view, 0 if view == "goalie" else p.pose(), p.face < 0, px)
            frame.paste(im, (int(round(x - im.width / 2)), int(round(y - im.height + 1.2 * size))), im)


# ----------------------------------------------------------------------
# Between periods: the resurfacer laps the rink, outside in, and leaves the
# ice shining behind it. It pulls off at the end boards as the puck drops.
# ----------------------------------------------------------------------
LAPS = (5.5, 13.0, 20.5, 28.0, 35.5)            # how far in from the boards each lap runs
SWATH = 9.0
FRESH_STEPS = 240                               # how finely the clean ice is worked out (it's redrawn at each)
_laps = {}


def _lap(inset):
    a, b, r = 100 - inset, 42.5 - inset, max(6.0, 28 - inset)
    r = min(r, b)
    pts = [(a, -(b - r) - 0.01), (a, b - r)]
    pts += [(a - r + r * math.cos(t), b - r + r * math.sin(t)) for t in [i * math.pi / 16 for i in range(1, 8)]]
    pts += [(a - r, b), (-(a - r), b)]
    pts += [(-(a - r) - r * math.sin(t), b - r + r * math.cos(t)) for t in [i * math.pi / 16 for i in range(1, 8)]]
    pts += [(-a, b - r), (-a, -(b - r))]
    pts += [(-(a - r) - r * math.cos(t), -(b - r) - r * math.sin(t)) for t in [i * math.pi / 16 for i in range(1, 8)]]
    pts += [(-(a - r), -b), (a - r, -b)]
    pts += [(a - r + r * math.sin(t), -(b - r) - r * math.cos(t)) for t in [i * math.pi / 16 for i in range(1, 8)]]
    return pts


def _route():
    """The whole drive: [(x, y, how far along)], and its length."""
    if "route" not in _laps:
        pts = [p for inset in LAPS for p in _lap(inset)] + [(60, 0), (-60, 0), (-80, 0)]
        out, far = [(pts[0][0], pts[0][1], 0.0)], 0.0
        for a, b in zip(pts, pts[1:]):
            far += math.hypot(b[0] - a[0], b[1] - a[1])
            out.append((b[0], b[1], far))
        _laps["route"] = out
    return _laps["route"], _laps["route"][-1][2]


def machine_at(progress):
    """Where the resurfacer is and which way it's going: (x, y, dx, dy)."""
    route, whole = _route()
    want = max(0.0, min(1.0, progress)) * whole
    for a, b in zip(route, route[1:]):
        if b[2] >= want:
            leg = max(1e-6, b[2] - a[2])
            u = (want - a[2]) / leg
            return a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, (b[0] - a[0]) / leg, (b[1] - a[1]) / leg
    return route[-1][0], route[-1][1], -1.0, 0.0


def fresh_ice(progress):
    """The part of the ice it's been over, as a mask of the whole screen."""
    step = int(max(0.0, min(1.0, progress)) * FRESH_STEPS)
    if _laps.get("fresh step") != step:
        route, whole = _route()
        want = step / float(FRESH_STEPS) * whole
        im = Image.new("L", (960, 640), 0)
        d = ImageDraw.Draw(im)
        for a, b in zip(route, route[1:]):
            if a[2] >= want:
                break
            u = min(1.0, (want - a[2]) / max(1e-6, b[2] - a[2]))
            x, y = a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u
            leg = math.hypot(x - a[0], y - a[1]) or 1.0
            nx, ny = -(y - a[1]) / leg * SWATH / 2, (x - a[0]) / leg * SWATH / 2
            d.polygon([tuple(2 * v for v in spot(*p)[:2]) for p in ((a[0] + nx, a[1] + ny), (x + nx, y + ny), (x - nx, y - ny), (a[0] - nx, a[1] - ny))], fill=255)
            cx, cy, px = spot(x, y)
            d.ellipse([2 * cx - SWATH * px, 2 * cy - SWATH * px * 0.62, 2 * cx + SWATH * px, 2 * cy + SWATH * px * 0.62], fill=255)
        _laps["fresh step"], _laps["fresh"] = step, im.reduce(2)
    return _laps["fresh"]
