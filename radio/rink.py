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
SHORT = ("C", "LD", "LW", "RD", "RW", "X")       # who's on when there aren't five of them; X is the extra one for a pulled goalie
FIVE = (5, True, 5, True)                       # our skaters, our goalie in, theirs, their goalie in
GATE = 39.2                                     # where they come and go: the far boards, behind the scoreboard
STEER = 9.0                                     # how long before a real play they start working towards it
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
        self.on, self.leaving = role != "X", False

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
    """Two teams and a puck. Team 0 is the Flyers; way = +1 if they shoot at the right-hand net.

    With follow() it's the real game: each play in the NHL's list (radio/gametape.py
    says when it's due) done by the right side, on the right spot, at the right
    moment. What they do in between is made up, but it's heading for the next one.
    Without a list the whole thing's made up, except the goals."""

    def __init__(self, seed=None):
        self.dice = random.Random(seed)
        self.way = 1
        self.t = 0.0
        self.goals = []                         # [(when, team, name)] still to be scored
        self.done = set()                       # the names of the ones they've scored
        self.set_up = False
        self.scored = None                      # (when, team, scorer) while they celebrate
        self.script = None                      # the real plays coming up: [(when, nhl.Play)]
        self.acted = set()                      # the ones they've done
        self.up, self.running = FIVE, True
        self.dead = self.held = False           # between a whistle and a faceoff; frozen under the goalie
        self.since = 0.0                        # when that last changed
        self.actor = self.foe = self.cast = None        # who the next play's for, who's against him, and which play that is
        self.reset()

    def reset(self):
        self.players = [Player(t, r, *self._lineup(t, r, (0, 0))) for t in (0, 1) for r in ROLES + ("X",)]
        self.puck = [0.0, 0.0]
        self.owner = None
        self.flight = None                      # a pass or a shot on its way: (from, to, left, all, kind, who)
        self.faceoff((0, 0))

    def ends(self, way):
        """Who's at which end. When it changes they're all simply there: they did their skating in the break."""
        if way == self.way:
            return
        self.way = way
        for p in self.players:
            p.x, p.vx, p.face = -p.x, -p.vx, -p.face
        if self.scored is None:
            self.owner = self.flight = self.actor = self.foe = self.cast = None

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
        off = {"C": (-3.2, 0), "LW": (-4, 15), "RW": (-4, -15), "LD": (-20, 9), "RD": (-20, -9), "X": (-11, 3)}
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
        return [p for p in self.players if p.team == team and p.on and not p.leaving and (goalie or p.role != "G")]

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
        self._changes(dt)
        if self.script is not None:
            self._real(dt)
        elif self.scored is not None:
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

    def _skate(self, dt, coming, side=None, focus=None, busy=None):
        """Everybody but the puck. focus: what they form up round (the puck, or where it's going);
        busy: {player: (x, y, speed)}, the ones with something of their own to do."""
        px, py = focus or self.puck
        busy = busy or {}
        if side is None:
            side = self.owner.team if self.owner else (self.flight[5].team if self.flight and self.flight[5] else 0)
        a = self.attack(side)
        in_zone = a * px > 26
        for p in self._side(side):
            wob = math.sin(self.t * 0.7 + p.drift) * 5
            if p in busy:
                p.go(*busy[p][:2], dt, busy[p][2])
                continue
            if p is self.owner:
                tx = a * (66 if not in_zone else 60 + 14 * math.sin(self.t * 0.6 + p.drift))
                ty = self.weave if not in_zone else self.weave * 0.9 + 8 * math.sin(self.t * 0.9 + p.drift)
                p.go(tx, ty, dt, TOP_SPEED)
                continue
            if in_zone:
                tx, ty = {"C": (a * 66, -py * 0.5 - 6), "LW": (a * 79, 15), "RW": (a * 80, -29), "LD": (a * 34, 12), "RD": (a * 36, -26), "X": (a * 84, 7)}[p.role]
            else:
                tx, ty = {"C": (px + a * 16, -py * 0.4 - 4), "LW": (px + a * 30, 21), "RW": (px + a * 28, -32),
                          "LD": (px - a * 24, 10), "RD": (px - a * 32, -20), "X": (px + a * 8, 6)}[p.role]
                if a * tx > 23:
                    tx = a * 23                                     # onside
            p.go(tx + wob, ty + wob * 0.6, dt, TOP_SPEED * 0.92)
        foes = self._side(1 - side)
        chaser = min((p for p in foes if p not in busy), key=lambda p: math.hypot(p.x - px, p.y - py) + (0 if p.role in ("C", "LW", "RW") else 14), default=None)
        for p in foes:
            wob = math.sin(self.t * 0.8 + p.drift) * 4
            if p in busy:
                p.go(*busy[p][:2], dt, busy[p][2])
                continue
            if p is chaser:
                p.go(px + a * 4, py, dt, TOP_SPEED * (0.72 if coming else 0.9))
                continue
            deep = max(px * a, -30)
            tx, ty = {"C": (deep + 18, -py * 0.3 - 4), "LW": (deep * 0.6 + 10, -29), "RW": (deep * 0.6 + 8, 14),
                      "LD": (max(deep + 24, 44), -18 + py * 0.2), "RD": (max(deep + 32, 58), 8 + py * 0.2), "X": (deep + 6, 4)}[p.role]
            p.go(a * min(82, tx) + wob, ty + wob, dt, TOP_SPEED * 0.85)
        for p in self.players:
            if p.role == "G" and p.on and not p.leaving:
                net = -self.attack(p.team)
                if abs(net * 84.5 - p.x) > 8:                       # on his way back from the bench
                    p.go(net * 84.5, 0, dt, TOP_SPEED)
                    continue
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
        if self.script is not None:
            return
        if past > 9.0:
            self.scored = None
            self.set_up = False
            self.faceoff((0, 0))

    def _hand(self, p):
        """It's his - once it's got to him."""
        far = math.hypot(p.x - self.puck[0], p.y - self.puck[1]) if self.puck else 0
        if far > 8:
            self._send(p, max(55, far / 0.5), "pass")
        else:
            self._give(p)

    # -- the real game ---------------------------------------------------
    def follow(self, script, up=FIVE, running=True):
        """The real plays coming up, by this game's own clock: [(when, nhl.Play)], handed in afresh
        each time; who's on the ice; and whether the clock's going. script None: make it up."""
        if script is not None and self.script is None:              # picking it up: whatever's gone by is history
            self.acted = {p.name for when, p in script if when <= self.t}
            self.cast = self.scored = None
            self.held, self.dead, self.since = False, not running, self.t
            if self.dead:
                self.owner = self.flight = None
            elif self.owner is None:
                self._give(self.dice.choice(self._side(0) + self._side(1)))
        elif script is None and self.script is not None:            # and putting it down
            self.scored = self.cast = None
            up = FIVE
            self.stage = "play"
            if self.owner is None or self.dead:
                x, y = self.puck or (0, 0)
                self.faceoff(min(DOTS, key=lambda q: math.hypot(q[0] - x, q[1] - y)))
            self.dead = self.held = False
        self.script, self.up, self.running = script, up, running

    def _changes(self, dt):
        """Penalties, overtime and pulled goalies: the right number of men on the ice."""
        for p in self.players:
            men, goalie = self.up[2 * p.team], self.up[2 * p.team + 1]
            wanted = goalie if p.role == "G" else p.role in SHORT[:max(3, min(6, men))]
            gate = -self.attack(p.team) * 14
            if wanted:
                if not p.on:
                    p.on, p.x, p.y, p.vx, p.vy = True, gate, GATE, 0.0, 0.0
                p.leaving = False
            elif p.on:
                p.leaving = True
                if self.owner is p:
                    self._give(self._nearest(p.team, p.x, p.y))
                p.go(gate, GATE + 4, dt, 19)
                if p.y > GATE - 1.5 and abs(p.x - gate) < 6:
                    p.on = p.leaving = False

    def _jobs(self):
        """What's to be done, in order: [(when, name, kind, team who has the puck for it, where, play)]."""
        out = []
        for i, (when, p) in enumerate(self.script):
            if p.name in self.acted:
                continue
            kind, team, where = p.kind, p.team, None if p.x is None else (p.x, p.y)
            if kind == "block":                                     # it was hit from further out, and stopped there
                a = self.attack(team)
                dx, dy = p.x - a * 89, p.y
                d = math.hypot(dx, dy) or 1.0
                where = _inside(p.x + dx / d * 22, p.y + dy / d * 22, 4)
            elif kind in ("hit", "takeaway"):
                team = 1 - team                                     # listed under the one who did it, not the one who had the puck
            elif kind == "goal" and where is None:
                where = (self.attack(team) * 72, 6)
            elif kind == "whistle":
                spot = next((q for _, q in self.script[i + 1:] if q.kind == "faceoff"), None)
                if spot is not None and spot.x and p.why in ("icing", "offside"):
                    end = 1 if spot.x > 0 else -1
                    if p.why == "icing" and ("iced", p.name) not in self.acted:         # sent down from the end it comes back to
                        out.append((when - 2.2, ("iced", p.name), "ice", 0 if self.attack(0) == -end else 1, (end * 24, self.puck[1] * 0.6 if self.puck else 0), p))
                    elif p.why == "offside" and ("over", p.name) not in self.acted:
                        out.append((when - 0.1, ("over", p.name), "over", 0 if self.attack(0) == end else 1, (end * 29, spot.y), p))
            if where is not None and kind != "faceoff":
                where = _inside(*where, 2.5)
            out.append((when, p.name, kind, team, where, p))
        return out

    def _real(self, dt):
        jobs = self._jobs()
        while jobs and jobs[0][0] < self.t - 1.5:                   # gone by before the radio heard about it
            when, name, kind, team, where, play = jobs.pop(0)
            self.acted.add(name)
            if kind in ("whistle", "penalty", "end", "goal"):
                self._whistle()
            elif kind == "faceoff":
                self._drop(play)
        for when, name, kind, team, where, play in jobs:            # whistles and faceoffs that have come
            if when > self.t or kind not in ("whistle", "penalty", "end", "faceoff"):
                break
            self.acted.add(name)
            self._drop(play) if kind == "faceoff" else self._whistle()
        jobs = [j for j in jobs if j[1] not in self.acted]
        if self.dead:
            drop = next((j for j in jobs if j[2] == "faceoff"), None)
            if jobs and jobs[0][2] not in ("faceoff", "whistle", "penalty", "end") and jobs[0][0] - self.t < 3:      # they're playing: the faceoff got by us
                self.dead = False
                self._hand(self._nearest(jobs[0][3], *jobs[0][4]))
            elif self.scored is not None and self.t - self.scored[0] < 12 and (drop is None or drop[0] - self.t > 7):
                self._celebrate(dt)
                return
            elif self.running and self.t - self.since > 2.5 and (drop is None or drop[0] - self.t > 4):           # so's this: the clock's going
                self.dead, self.scored = False, None
                x, y = self.puck or (0, 0)
                self._hand(min(self._side(0) + self._side(1), key=lambda p: math.hypot(p.x - x, p.y - y)))
            else:
                self.scored = None
                self._gather(dt, drop)
                return
        self._work(dt, jobs)

    def _whistle(self):
        self.dead, self.held, self.since = True, False, self.t
        self.owner = self.flight = self.cast = None

    def _drop(self, play):
        """The puck's down: back to the winner's point man."""
        self.dead, self.held, self.since = False, False, self.t
        self.scored = self.cast = None
        self.puck = [play.x, play.y]
        men = [p for p in self._side(play.team) if p.role[1:] == "D"] or self._side(play.team)
        self._send(self.dice.choice(men), 42, "pass")

    def _gather(self, dt, drop):
        """Between a whistle and a faceoff: over to the dot, once they know which."""
        left = drop[0] - self.t if drop else 99.0
        near = left < 16
        for i, p in enumerate(self.players):
            if not p.on or p.leaving:
                continue
            own = -self.attack(p.team)
            if near or p.role == "G":
                x, y = self._lineup(p.team, p.role, drop[4] or (0, 0)) if drop else (own * 84.5, 0)
            else:                                                   # over by the benches
                x, y = own * (16 + 9 * (i % 7)), 24 - 6 * (i % 3)
            p.go(x, y, dt, 17 if left < 7 else 11)
            if math.hypot(p.vx, p.vy) < 3 and p.role != "G":
                p.view, p.face = "side", float(self.attack(p.team))
        self.puck = list(drop[4]) if drop and drop[4] and left < 1.5 else None

    def _work(self, dt, jobs):
        """Playing, with the next play in mind."""
        job = next((j for j in jobs if j[4] is not None and j[2] != "faceoff"), None)
        stop = next((j for j in jobs if j[2] in ("whistle", "penalty", "end", "faceoff")), None)
        if job is not None and stop is not None and stop[0] < job[0]:
            job = None                                              # there's a whistle first
        left = job[0] - self.t if job else 99.0
        if not self.running and left > 6 and (stop is None or stop[2] == "faceoff") and self.t - self.since > 3:
            return self._whistle()                                  # the clock's stopped, whatever the list says
        while job is not None and job[2] in ("hit", "giveaway", "takeaway") and self.cast != job[1] and left < STEER and self._too_far(job, left):
            self.acted.add(job[1])                                  # the list was slow with it: let it go
            jobs = [j for j in jobs if j is not job]
            job = next((j for j in jobs if j[4] is not None and j[2] != "faceoff"), None)
            if job is not None and stop is not None and stop[0] < job[0]:
                job = None
            left = job[0] - self.t if job else 99.0
        if job is not None and left < STEER and self.cast != job[1]:
            self._choose(job)
        elif job is None or left >= STEER:
            self.actor = self.foe = self.cast = None
        if self.puck is None:
            self.puck = [self.owner.x, self.owner.y] if self.owner else [0.0, 0.0]
        if self.flight is not None:
            self._fly(dt, job, left, stop)
            if self.scored is not None:
                return
        o = self.owner
        if o is not None:
            v = math.hypot(o.vx, o.vy)
            hx, hy = (o.vx / v, o.vy / v) if v > 3 else (o.face, 0)
            self.puck = [o.x + hx * 4.5, o.y + hy * 3.2 - 0.4]
        side = o.team if o else self.flight[5].team if self.flight and self.flight[5] else None
        focus, busy = tuple(self.puck), {}
        if self.actor is not None:
            when, name, kind, team, (x, y), play = job
            lead = 0.34 if kind == "goal" else 0.0
            if left <= lead and self.flight is None or left <= 0:
                self._act(job, jobs, max(0.12, left))
                o = self.owner
                left = 99.0
            else:
                A = self.actor
                far = math.hypot(A.x - x, A.y - y)
                busy[A] = (x, y, max(6.0, min(27.0, far / max(0.2, left - 0.25))))
                if self.foe is not None:
                    fx, fy = (play.x, play.y) if kind == "block" else (x + (3 if x < 0 else -3), y - math.copysign(3, y))
                    gap = math.hypot(self.foe.x - fx, self.foe.y - fy)
                    if left < 0.6 + gap / 18:
                        busy[self.foe] = (fx, fy, max(6.0, min(27.0, gap / max(0.2, left - 0.1))))
                reach = math.hypot(A.x - self.puck[0], A.y - self.puck[1])
                if o is None and self.flight is None and (not self.held or left < 3):
                    self.held = False
                    self._hand(self._nearest(team, *self.puck))
                elif o is not None and o.team != team and left < 6.0:            # it has to change hands first
                    self._send(A if left < 2.6 else self._nearest(team, *self.puck), max(48, reach / max(0.3, left - 0.5)), "pass")
                elif o is not None and o is not A and o.team == team and left < reach / 62 + 1.3:
                    self._send(A, max(62, reach / max(0.2, left - 0.4)), "pass")
                elif o is not None and o is not A and o.team == team and self.t >= self.act_at and left > 3.5:
                    self._pass(o, self.attack(team), sure=True)
                k = max(0.0, min(1.0, 1.0 - (left - 1.0) / 6.0)) * 0.8
                focus = (self.puck[0] + (x - self.puck[0]) * k, self.puck[1] + (y - self.puck[1]) * k)
                side = team if left < 4 else side
        elif o is not None:                                         # nothing listed for a while: they pass it about
            if self.t >= self.act_at:
                self._pass(o, self.attack(o.team))
            else:
                foe = self._nearest(1 - o.team, o.x, o.y)
                if math.hypot(foe.x - o.x, foe.y - o.y) < 5 and self.dice.random() < 0.25 * dt:
                    self._hand(foe)
        elif self.flight is None and not self.held:
            self._hand(min(self._side(0) + self._side(1), key=lambda p: math.hypot(p.x - self.puck[0], p.y - self.puck[1])))
        coming = (job[0], job[3], job[1]) if job is not None and job[2] == "goal" and left < SETUP else None
        self._skate(dt, coming, side if side is not None else (job[3] if job else 0), focus, busy)

    def _too_far(self, job, left):
        x, y = job[4]
        px, py = self.puck or (0, 0)
        nearest = min(math.hypot(p.x - x, p.y - y) for p in self._side(job[3]))
        return left < 0.4 + math.hypot(px - x, py - y) / 60 or left < nearest / 24

    def _choose(self, job):
        """Whose play it's going to be: the one who can get there, and the nearest of the others."""
        when, name, kind, team, (x, y), play = job
        self.cast = name
        self.actor = min(self._side(team), key=lambda p: math.hypot(p.x - x, p.y - y) - (14 if p is self.owner else 0))
        self.foe = self._nearest(1 - team, x, y) if kind in ("hit", "giveaway", "takeaway", "block") else None

    def _act(self, job, jobs, left):
        when, name, kind, team, (x, y), play = job
        self.acted.add(name)
        a, at, o = self.attack(team), tuple(self.puck), self.actor
        after = next((j for j in jobs if j[1] != name and j[3] is not None and j[4] is not None), None)

        def fly(to, speed, how, secs=None):
            secs = secs or max(0.14, math.hypot(to[0] - at[0], to[1] - at[1]) / speed)
            self.flight, self.owner = [at, to, secs, secs, how, o], None
        if kind == "save":
            fly((a * 86.0, max(-3.0, min(3.0, at[1] * 0.12)) + self.dice.uniform(-1, 1)), 115, "shot")
        elif kind == "miss":
            side = math.copysign(1.0, at[1] or 1.0) * (-1 if "right" in play.why and a > 0 or "left" in play.why and a < 0 else 1)
            if "post" in play.why:
                fly((a * 88.5, side * 3.2), 115, "shot")
            elif play.why == "short":
                fly((a * 76.0, at[1] * 0.4), 80, "wide")
            else:
                fly((a * 97.0, side * self.dice.uniform(6, 11) if "wide" in play.why else at[1] * 0.2), 115, "wide")
        elif kind == "goal":
            fly((a * 91.0, self.dice.choice((-1, 1)) * 2.4), 115, "goal", left)
        elif kind == "block":
            fly((play.x, play.y), 100, "blocked")
        elif kind == "ice":
            fly((a * 95.0, self.dice.choice((-1, 1)) * self.dice.uniform(12, 26)), 75, "iced", 1.9)
        elif kind in ("giveaway", "takeaway") and self.foe is not None:
            self._send(self.foe, 60, "pass")
        elif kind == "hit" and self.foe is not None:
            for p in (o, self.foe):
                p.vx, p.vy = p.vx * 0.15, p.vy * 0.15
            if after is not None and after[3] == 1 - team and after[0] - self.t < 12:
                self._hand(self.foe)
        self.actor = self.foe = None

    def _fly(self, dt, job, left, stop):
        a, b, secs, whole, kind, who = self.flight
        secs -= dt
        self.flight[2] = secs
        u = 1.0 - max(0.0, secs) / whole
        if kind == "pass":
            b = self.flight[1] = (b[0] + (who.x - b[0]) * min(1, dt * 6), b[1] + (who.y - b[1]) * min(1, dt * 6))
        self.puck = [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u]
        if secs > 0:
            return
        self.flight = None
        if kind == "pass":
            self._hand(who)
        elif kind == "goal":
            self.scored = (self.t, who.team, who)
            self.dead, self.owner, self.cast, self.since = True, None, None, self.t
        elif kind == "iced" or kind == "shot" and stop is not None and stop[0] - self.t < 6 and (job is None):
            self.held = True                                        # frozen: the whistle's coming
        elif kind == "loose":
            near = self._side(job[3]) if job is not None and left < 6 else self._side(0) + self._side(1)
            self._hand(min(near, key=lambda p: math.hypot(p.x - b[0], p.y - b[1])))
        else:                                                       # off the goalie, a shin pad or the end boards
            if job is not None and left < 4.5:
                to, secs = job[4], max(0.2, min(1.4, left - 0.35))
            else:
                end = math.copysign(1.0, b[0])
                to = _inside(end * self.dice.uniform(66, 92), math.copysign(1.0, b[1] or 1.0) * self.dice.uniform(14, 34))
                secs = max(0.4, math.hypot(to[0] - b[0], to[1] - b[1]) / 42)
            self.flight = [tuple(b), to, secs, secs, "loose", None]

    def _spread(self, dt):
        """Nobody skates through anybody."""
        room = 9.0
        men = [p for p in self.players if p.role != "G" and p.on]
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
        for p in self.players:
            if p.role == "X":
                continue
            own = -self.attack(p.team)
            if p.role == "G":
                p.x, p.y = own * 84.5, math.sin(self.t * 0.8) * 2
                continue
            turn = (self.t * 0.42 + ROLES.index(p.role) * 1.2566) * (1 if p.team else -1)
            p.go(own * 52 + 30 * math.cos(turn), 25 * math.sin(turn), dt, 17)
        self.puck = None

    def come_out(self):
        """Both teams at the gate, about to come out."""
        for i, p in enumerate(self.players):
            p.x, p.y, p.vx, p.vy = -self.attack(p.team) * (14 + 2.5 * (i % 7)), GATE, 0.0, 0.0
        self.puck = None

    def line_up(self, dt, anthem=True):
        """Along the blue lines for the anthem - or round the dot, waiting for the puck."""
        self.t += dt
        self.puck = None
        for i, p in enumerate(self.players):
            if p.role == "X":
                continue
            own = -self.attack(p.team)
            x, y = (own * 27, 29 - 11.5 * (i % 7)) if anthem else self._lineup(p.team, p.role, (0, 0))
            p.go(x, y, dt, 17)
            if math.hypot(p.vx, p.vy) < 3 and p.role != "G":
                p.view, p.face = "side", -own

    def still(self):
        return all(math.hypot(p.vx, p.vy) < 0.6 for p in self.players if p.on)

    def star(self, team, goalie=False):
        return next(q for q in self.players if q.team == team and q.role == ("G" if goalie else "C"))

    def bow(self, dt, u, p):
        """One of the three stars: out to center ice, round once, and in again (u: 0 to 1)."""
        self.t += dt
        self.puck = None
        gate = (-self.attack(p.team) * 14, GATE)
        if u < 0.02:
            p.x, p.y, p.vx, p.vy = gate[0], gate[1], 0.0, 0.0
        turn = (u - 0.2) / 0.55 * 6.283
        x, y = (15 * math.sin(turn), -8 + 13 * math.cos(turn)) if 0.2 < u < 0.75 else (0, 5) if u <= 0.2 else (gate[0], GATE + 3)
        p.on = True
        p.go(x, y, dt, 24)

    def salute(self, dt):
        """After a win: the Flyers round center ice, sticks up to the crowd; the others have gone in."""
        self.t += dt
        self.puck, self.scored = None, None
        for i, p in enumerate(q for q in self.players if q.team == 0 and q.role != "X"):
            turn = i * 1.0472 + self.t * 0.10
            p.go(26 * math.cos(turn), -6 + 17 * math.sin(turn), dt, 9)
            if p.role == "G":
                p.x += (26 * math.cos(turn) - p.x) * min(1, dt)
                p.y += (-6 + 17 * math.sin(turn) - p.y) * min(1, dt)

    # -- onto the screen -------------------------------------------------
    def draw(self, frame, kits, top=0, teams=(0, 1), only=None):
        """The players, the far ones first, and the puck. frame is the screen from row `top` down."""
        things = [(p.y, p) for p in self.players if p.team in teams and p.on and only in (None, p)]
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
