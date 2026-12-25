"""Clean cut-out shapes of each part (no lighting)."""
import sys; sys.path.insert(0, "/home/claude/dial_model")
from parts import *
for what in ("tray", "name", "needle", "on"):
    s = reset(); s.cycles.max_bounces = 0; w = lambda n="w": mat(n, (255, 255, 255), emit=(255, 255, 255), k=1.0)
    if what == "tray":
        cam(s, w=480, h=450, cx=240, cy=225, scale=2)
        for i, ch in enumerate("0123456789:"): glyph(ch, (i % 4) * 120 + 20, (i // 4) * 150 + 10, w(), thick=0.055, bevel=0.026, name="g" + ch)
    elif what == "on": cam(s, w=90, h=62, cx=G["dot"][0], cy=G["dot"][1], scale=4); jewel(True, False)
    else: cam(s, w=180, h=116, cx=240, cy=262, scale=4); name_(w()) if what == "name" else needle_(w())
    render(f"{OUT}/mask_{what}.exr", 64, denoise=False, transparent=True)
