import cairocffi as C, math, random, numpy as np
from PIL import Image, ImageFilter
class K:
    """draws in screen pixels (480x320) onto a 2x see-through layer"""
    def __init__(s):
        s.sf = C.ImageSurface(C.FORMAT_ARGB32, 960, 640); s.c = C.Context(s.sf); s.c.scale(2, 2); s.c.set_line_join(C.LINE_JOIN_ROUND); s.c.set_line_cap(C.LINE_CAP_ROUND)
    def col(s, k, a=1.): s.c.set_source_rgba(k[0]/255, k[1]/255, k[2]/255, k[3]/255 if len(k) > 3 else a)
    def done(s, k, line=None, w=.8, a=1.):
        if k is not None:
            if isinstance(k, C.Pattern): s.c.set_source(k)
            else: s.col(k, a)
            s.c.fill_preserve()
        if line: s.col(line); s.c.set_line_width(w); s.c.stroke_preserve()
        s.c.new_path()
    def poly(s, p, k, line=None, w=.8, a=1., close=True):
        s.c.move_to(*p[0]); [s.c.line_to(*q) for q in p[1:]]; close and s.c.close_path(); s.done(k, line, w, a)
    def curve(s, start, segs, k=None, line=None, w=.8, a=1., close=False):
        s.c.move_to(*start); [s.c.curve_to(*q) if len(q) == 6 else s.c.line_to(*q) for q in segs]; close and s.c.close_path(); s.done(k, line, w, a)
    def line(s, p, k, w=1., a=1.): s.c.move_to(*p[0]); [s.c.line_to(*q) for q in p[1:]]; s.col(k, a); s.c.set_line_width(w); s.c.stroke()
    def el(s, x, y, rx, ry=None, k=None, line=None, w=.8, a=1.):
        s.c.save(); s.c.translate(x, y); s.c.scale(rx, ry or rx); s.c.arc(0, 0, 1, 0, 2*math.pi); s.c.restore(); s.done(k, line, w, a)
    def rr(s, x, y, w_, h, r, k=None, line=None, w=.8, a=1.):
        c = s.c; c.new_sub_path(); c.arc(x+w_-r, y+r, r, -math.pi/2, 0); c.arc(x+w_-r, y+h-r, r, 0, math.pi/2); c.arc(x+r, y+h-r, r, math.pi/2, math.pi); c.arc(x+r, y+r, r, math.pi, 1.5*math.pi); c.close_path(); s.done(k, line, w, a)
    def heart(s, x, y, w_, k, line=None, w=.8, a=1., rot=0):
        c = s.c; c.save(); c.translate(x, y); c.rotate(rot); u = w_/2; c.move_to(0, u*.95); c.curve_to(-u*1.15, u*.1, -u*1.05, -u*.85, -u*.5, -u*.85); c.curve_to(-u*.2, -u*.85, 0, -u*.6, 0, -u*.4)
        c.curve_to(0, -u*.6, u*.2, -u*.85, u*.5, -u*.85); c.curve_to(u*1.05, -u*.85, u*1.15, u*.1, 0, u*.95); c.close_path(); c.restore(); s.done(k, line, w, a)
    def glow(s, x, y, r, k, a=.5, ry=None, mid=.4):
        s.c.save(); s.c.translate(x, y); s.c.scale(1, (ry or r)/r); g = C.RadialGradient(0, 0, 0, 0, 0, r); f = [v/255 for v in k[:3]]
        for t in (0, .12, .25, .4, .55, .7, .85, 1): g.add_color_stop_rgba(t, *f, a*(1-t)**2.2)
        s.c.set_source(g); s.c.arc(0, 0, r, 0, 7); s.c.fill(); s.c.restore()
    def lg(s, y0, y1, *st, x0=0, x1=0):
        g = C.LinearGradient(x0, y0, x1, y1)
        for t, k in st: g.add_color_stop_rgba(t, *[v/255 for v in k[:3]], k[3]/255 if len(k) > 3 else 1)
        return g
    def text(s, x, y, t, size, k, face="DejaVu Serif", bold=True):
        s.c.select_font_face(face, C.FONT_SLANT_NORMAL, C.FONT_WEIGHT_BOLD if bold else 0); s.c.set_font_size(size); e = s.c.text_extents(t); s.col(k); s.c.move_to(x-e[2]/2-e[0], y-e[3]/2-e[1]); s.c.show_text(t); s.c.new_path()
    def out(s):
        a = np.frombuffer(s.sf.get_data(), np.uint8).reshape(640, 960, 4)[..., [2, 1, 0, 3]].astype(np.float32); al = a[..., 3:]; rgb = np.where(al > 0, a[..., :3]*255/np.maximum(al, 1), 0)
        return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), al]).astype(np.uint8), "RGBA")
def mix(a, b, t): t = max(0, min(1, t)); return tuple(a[i]+(b[i]-a[i])*t for i in range(3))
