"""Snow on the plain face - the one bit of live weather that shows up on the
dial itself, and only when it's actually snowing outside.

A couple dozen flakes drift down with a gentle sideways sway. Positions step
a few times a second rather than every frame: each step dirties only the rows
the flakes sit on, and a slow fall doesn't need more than that. Holiday and
game-day faces keep their own scenes, so this only runs on the plain face.
"""

import math
import random

from PIL import ImageDraw

from radio.display import HEIGHT, WIDTH

SNOW_MODE = "auto"       # "auto" (when the weather says snow) | "on" (always, for a look) | "off"
FLAKES = 26
STEPS_PER_SECOND = 6


def snowing(condition):
    if SNOW_MODE == "on":
        return True
    if SNOW_MODE == "off":
        return False
    return "snow" in (condition or "").lower()


class Snowfall:
    def __init__(self):
        rng = random.Random()
        self.flakes = [dict(x=rng.uniform(0, WIDTH), y=rng.uniform(0, HEIGHT), v=rng.uniform(8, 17),
                            sway=rng.uniform(3, 9), ph=rng.uniform(0, 6.3), r=rng.uniform(1.2, 2.4),
                            a=rng.uniform(120, 210)) for _ in range(FLAKES)]

    def draw(self, frame, night_mode, now):
        t = int(now * STEPS_PER_SECOND) / float(STEPS_PER_SECOND)
        d = ImageDraw.Draw(frame, "RGBA")
        span = HEIGHT + 12
        for f in self.flakes:
            y = (f["y"] + f["v"] * t) % span - 6
            x = (f["x"] + f["sway"] * math.sin(t * 0.7 + f["ph"])) % WIDTH
            r = f["r"]
            a = int(f["a"])
            # white at night; a soft grey-blue by day so it shows on the cream dial
            col = (255, 255, 255, a) if night_mode else (132, 156, 200, min(255, a + 40))
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
