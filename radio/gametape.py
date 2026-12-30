"""Lines the real game up with the TV, for the little rink to act out.

The NHL's play list (radio/nhl.py) says what happened, where on the ice, and
what the game clock read. This works out when each play is due on the radio:
its time by the game clock plus the goal delay, so it comes up as it does on
the TV. Nothing here draws anything or touches the network.

  Runs    the clock runs from each faceoff to the next whistle. Within one run
          "when it was read + what it said" is the same number for every
          reading, so a reading or two pins the whole run down, and with it
          every play in it - however late the NHL was to list it.
  Lag     a goal reaches the score a little after the game clock's gone past
          it, and the goal delay was set by eye against goals. So every other
          play waits that little bit longer too. How long is learned from each
          goal and kept in cache/ for the next game.
  Goals   go off exactly when they always have: when the score changed, plus
          the delay. The rest of the tape's eased along to meet them.

When the list stops coming, or the delay's too short to hear about plays before
they're due, look() says None and the rink goes back to making hockey up.
"""

import collections
import json
import os
import statistics
import threading

from radio import nhl

CHANGE_ENDS = 40.0                     # seconds after the horn: the next lot of play's from the other ends
AHEAD = 45.0                   # how far ahead the rink hears about a play (seconds)
SHORTEST = 20.0                # with less time in hand than this, plays would turn up after they're due
LAG_GUESS = 12.0               # until there's been a goal to learn it from (a shade late beats spoiling it)
LAG_FILE = os.path.join(nhl.CACHE_DIR, "nhl_goal_lag.json")
EASE = 0.2                     # how fast the tape's eased along (seconds a second)

# What look() gives: script [(when it's due, Play)], left (seconds on the clock), running, shots (us, them),
# up (see nhl.Play) and way (+1 if we shoot at the right-hand net).
Look = collections.namedtuple("Look", "script left running shots up way")


class _Run:
    """The clock running, from a faceoff (at `top` seconds left) to wherever it next stopped (`end`, or None)."""

    def __init__(self, name, period, top):
        self.name, self.period, self.top, self.end = name, period, top, None
        self.plays = []
        self.zero = None               # when the clock would reach 0:00, going by the readings


def _runs(plays, clocks, settled):
    """settled: the runs already pinned down (faceoff's name -> zero); the clock readings only go back a few minutes."""
    runs, cur = [], None
    for p in plays:
        if p.kind == "faceoff":
            if cur is not None and cur.end is None:
                cur.end = p.left if p.period == cur.period else 0
            cur = _Run(p.name, p.period, p.left)
            runs.append(cur)
        elif cur is None or p.period != cur.period:
            continue
        elif p.kind in ("whistle", "goal", "penalty", "end"):
            cur.end = p.left
        cur.plays.append(p)
    before = None
    for r in runs:
        if r.name in settled:
            r.zero = settled[r.name]
        else:
            _pin_down(r, clocks)
            if r.zero is not None and before is not None and before.period == r.period:
                r.zero = max(r.zero, before.zero + 3.0)
        if r.zero is not None:
            before = r
    for r, after in zip(runs, runs[1:]):
        if r.zero is not None and after.zero is not None and r.end is not None and clocks[-1][0] - (r.zero - r.end) > 60:
            settled[r.name] = r.zero
    return runs


def _pin_down(r, clocks):
    on = [seen + left for seen, period, left, going in clocks
          if going and period == r.period and left < r.top and (r.end is None or left > r.end)]
    if on:
        r.zero = min(on)
        return
    # over between two readings: somewhere between the last one before it and the first one after
    early = [seen for seen, period, left, going in clocks if period == r.period and left == r.top and not going]
    late = next((i for i, (seen, period, left, going) in enumerate(clocks)
                 if r.end is not None and (period > r.period or period == r.period and left <= r.end)), 0)
    a = max(early) + r.top if early else None
    b = clocks[late][0] + r.end if late else None        # (the very first reading says nothing about when it got there)
    if a is not None and b is not None:
        r.zero = (a + b) / 2 if b >= a else b
    elif b is not None:
        r.zero = b - 2.5
    elif a is not None:
        r.zero = a + 5.0


class Tape:
    def __init__(self):
        self.game = self.key = self.lag = None
        self.runs, self.settled = [], {}
        self.then = 0.0
        self.goals = {}                # the goals on their way: name -> how long after its clock time the score had it
        try:
            with open(LAG_FILE) as f:
                self.learned = [float(v) for v in json.load(f)][-12:]
        except (OSError, ValueError, TypeError):
            self.learned = []

    def _learn(self, lag):
        self.learned = (self.learned + [round(lag, 1)])[-12:]
        words = json.dumps(self.learned)

        def save():
            try:
                os.makedirs(os.path.dirname(LAG_FILE), exist_ok=True)
                with open(LAG_FILE + ".tmp", "w") as f:
                    f.write(words)
                os.replace(LAG_FILE + ".tmp", LAG_FILE)
            except OSError:
                pass
        threading.Thread(target=save, daemon=True, name="goal-lag").start()

    def _goal(self, team, n):
        """The team's nth goal: (its run, the play), or None if the list hasn't got it yet."""
        for r in self.runs:
            for p in r.plays:
                if p.kind == "goal" and p.team == team:
                    n -= 1
                    if n == 0:
                        return (r, p) if r.zero is not None else None
        return None

    def look(self, now, delay, game_id, goals):
        """What's going on in the real game at the moment the TV's showing, or None.
        goals: the ones the score has and the delay's still holding back: [(due, team, (.., .., which))]."""
        got = nhl.play_list(game_id)
        if got is None or not got[1]:
            return None
        read, plays, clocks = got
        if game_id != self.game:
            self.game, self.key, self.lag, self.goals, self.settled = game_id, None, None, {}, {}
        key = (read, clocks[-1] if clocks else None)
        if key != self.key:
            self.key, self.runs = key, _runs(plays, clocks, self.settled) if clocks else []

        exact, extra, meet = {}, [], None
        for due, team, name in goals:
            found = self._goal(team, name[2])
            if found is None:
                extra.append((due, nhl.Play(("goal",) + tuple(name), None, None, "goal", team, None, None, None, None, "")))
                continue
            run, play = found
            lag = due - delay - (run.zero - play.left)
            if -15 <= lag <= 60:
                self.goals[name] = lag
                exact[play.name] = due
                meet = lag if meet is None else meet
        coming = {name for _, _, name in goals}
        for name in [n for n in self.goals if n not in coming]:
            self._learn(self.goals.pop(name))
        want = meet if meet is not None else statistics.median(self.learned) if self.learned else LAG_GUESS
        if self.lag is None or abs(want - self.lag) > 15:
            self.lag = want
        else:
            step = EASE * min(1.0, max(0.0, now - self.then))
            self.lag += max(-step, min(step, want - self.lag))
        self.then = now

        behind = delay + self.lag
        shown = now - behind                   # the moment that's on, by the NHL's clock
        if behind < SHORTEST or shown > read + 6:
            return None
        cur, waiting = None, False
        for r in self.runs:
            if r.zero is not None and r.zero - r.top <= shown:
                cur = r
        if cur is None:                        # the first faceoff's still to come
            cur, waiting = next((r for r in self.runs if r.zero is not None), None), True
            if cur is None or cur.zero - cur.top > shown + AHEAD:
                return None
        script, shots, last, up_next = [], [0, 0], None, None
        past = True                            # still among the runs before this one
        for r in self.runs:
            past = past and r is not cur
            for p in r.plays:
                if r.zero is None:
                    when = now - 999 if past else None
                else:
                    when = exact.get(p.name, r.zero - p.left + behind)
                if when is None:
                    continue
                if when <= now:
                    last = p
                    if p.kind in ("save", "goal"):
                        shots[p.team] += 1
                if now - 3 <= when <= now + AHEAD:
                    script.append((when, p))
        script = sorted(script + extra, key=lambda s: s[0])
        for when, p in script:
            if when > now and p.up is not None:
                up_next = p.up if when - now < 12 else None
                break
        left = cur.zero - shown
        running = not waiting and (cur.end is None or left > cur.end)
        left = max(cur.end or 0, min(cur.top, left))
        way, over = cur.plays[0].way, cur.plays[-1].kind == "end" and shown - (cur.zero - cur.end) > CHANGE_ENDS
        if over:                               # that period's done with: they come back out at the other ends
            after = next((r for r in self.runs if r.period > cur.period and r.plays), None)
            way = after.plays[0].way if after is not None else -way
        return Look(script, left, running, tuple(shots), up_next or (last or cur.plays[0]).up or (5, True, 5, True), way)
