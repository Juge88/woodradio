"""Which look the radio draws.

"crisp" (the default) is the sharpened look: sharper scaling, smooth colour
gradients on the 16-bit panel, slightly heavier small text and soft text
shadows. "classic" is exactly the look from before that pass. To compare the
two on the real screen, add this line to config.py and restart:

    LOOK = "classic"

Delete the line (or set LOOK = "crisp") to go back.
"""

try:
    from config import LOOK
except ImportError:
    LOOK = "crisp"

CRISP = str(LOOK).strip().lower() != "classic"

# The board the forecast goes on over a busy scene. Kept here, not in radio/forecast.py: the race
# theme needs it too, and forecast.py loads the themes - each would be waiting for the other at start-up.
PLATE = (7, 215, 473, 269)
PLATE_LOOK = {True: ((74, 80, 98), (14, 16, 24)), False: ((132, 146, 168), (238, 243, 249))}         # night or day: its edge, and what it's filled with
