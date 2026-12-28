"""Makes themes/race_assets/race_font.ttf, the track names' lettering: Goldman Bold (open licence, see the README) leaned over, capitals and figures only.
     python3 release/race_art/font.py <goldman-latin-700-normal.woff2>"""
import os, sys
from fontTools import subset
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
HERE = os.path.dirname(os.path.abspath(__file__)); LEAN = .20

f = TTFont(sys.argv[1]); f.flavor = None; o = subset.Options(); o.layout_features = ["kern"]; o.name_IDs = ["*"]; o.notdef_outline = True; o.hinting = False
s = subset.Subsetter(o); s.populate(text="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,:'-/&!#+"); s.subset(f)
gs = f.getGlyphSet(); new = {}
for n in f.getGlyphOrder(): pen, whole = TTGlyphPen(None), DecomposingRecordingPen(gs); gs[n].draw(whole); whole.replay(TransformPen(pen, (1, 0, LEAN, 1, 0, 0))); new[n] = pen.glyph()
for n, g in new.items(): f["glyf"][n] = g; g.recalcBounds(f["glyf"]); f["hmtx"][n] = (f["hmtx"][n][0], getattr(g, "xMin", 0) or 0)
for r in f["name"].names:
    if r.nameID in (1, 4, 6, 16): r.string = "RaceDayLean" if r.nameID == 6 else "Race Day Lean"
    if r.nameID in (2, 17): r.string = "Bold Italic"
out = os.path.join(HERE, "..", "..", "themes", "race_assets", "race_font.ttf"); f.save(out); print(os.path.getsize(out), "bytes,", len(new), "glyphs, capitals", f["OS/2"].sCapHeight, "of", f["head"].unitsPerEm)
