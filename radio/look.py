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
