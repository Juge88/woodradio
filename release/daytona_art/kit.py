import math, random
import cairocffi as cairo
import numpy as np, cv2
from PIL import Image

def rgb(c, a=1.0): return (c[0]/255, c[1]/255, c[2]/255, a)

class C:
    """cairo canvas in screen px, supersampled by k."""
    def __init__(s, w, h, k=4, ox=0, oy=0):
        s.w, s.h, s.k = w, h, k
        s.sf = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(w*k), int(h*k))
        s.c = cairo.Context(s.sf); s.c.scale(k, k); s.c.translate(-ox, -oy)
        s.c.set_line_cap(cairo.LINE_CAP_ROUND); s.c.set_line_join(cairo.LINE_JOIN_ROUND)
    def path(s, pts, closed=True, smooth=True, t=0.5):
        c = s.c; c.new_path(); n = len(pts); c.move_to(*pts[0])
        if not smooth:
            for p in pts[1:]: c.line_to(*p)
        else:
            for i in range(n if closed else n-1):
                g = (lambda j: pts[j % n]) if closed else (lambda j: pts[max(0, min(n-1, j))])
                p0, p1, p2, p3 = g(i-1), g(i), g(i+1), g(i+2)
                f = t/1.5
                c.curve_to(p1[0]+(p2[0]-p0[0])*f/2*1.0, p1[1]+(p2[1]-p0[1])*f/2, p2[0]-(p3[0]-p1[0])*f/2, p2[1]-(p3[1]-p1[1])*f/2, *p2)
        if closed: c.close_path()
        return s
    def fill(s, col, a=1.0, line=None, lw=0.7, la=1.0):
        s.c.set_source_rgba(*rgb(col, a))
        if line is None: s.c.fill()
        else:
            s.c.fill_preserve(); s.c.set_source_rgba(*rgb(line, la)); s.c.set_line_width(lw); s.c.stroke()
        return s
    def stroke(s, col, w, a=1.0):
        s.c.set_source_rgba(*rgb(col, a)); s.c.set_line_width(w); s.c.stroke(); return s
    def blob(s, pts, col, line=None, lw=0.7, **k): return s.path(pts, True, True, 1.0).fill(col, line=line, lw=lw, **k)
    def poly(s, pts, col, line=None, lw=0.7, **k): return s.path(pts, True, False).fill(col, line=line, lw=lw, **k)
    def line(s, pts, col, w, a=1.0, smooth=True): return s.path(pts, False, smooth and len(pts) > 2, 1.0).stroke(col, w, a)
    def oval(s, cx, cy, rx, ry, col, line=None, lw=0.7, rot=0, **k):
        s.c.save(); s.c.translate(cx, cy); s.c.rotate(rot); s.c.scale(rx, ry); s.c.new_path(); s.c.arc(0, 0, 1, 0, 2*math.pi); s.c.restore()
        return s.fill(col, line=line, lw=lw, **k)
    def box(s, x0, y0, x1, y1, col, line=None, lw=0.7, r=0.8, **k):
        c = s.c; r = min(r, (x1-x0)/2, (y1-y0)/2); c.new_path()
        c.arc(x1-r, y0+r, r, -math.pi/2, 0); c.arc(x1-r, y1-r, r, 0, math.pi/2)
        c.arc(x0+r, y1-r, r, math.pi/2, math.pi); c.arc(x0+r, y0+r, r, math.pi, 1.5*math.pi); c.close_path()
        return s.fill(col, line=line, lw=lw, **k)
    def limb(s, pts, col, w, line=None, lw=0.7):
        if line: s.line(pts, line, w+2*lw)
        return s.line(pts, col, w)
    def np(s):
        """float premultiplied RGBA 0..1"""
        s.sf.flush()
        a = np.frombuffer(s.sf.get_data(), np.uint8).reshape(s.sf.get_height(), s.sf.get_stride()//4, 4)
        return a[..., [2, 1, 0, 3]].astype(np.float32)/255

def reduce(a, f): return cv2.resize(a, (a.shape[1]//f, a.shape[0]//f), interpolation=cv2.INTER_AREA)
def over(dst, src): return src + dst*(1-src[..., 3:4])
def blur(a, s): return cv2.GaussianBlur(a, (0, 0), s)
def to_pil(a):
    al = a[..., 3:4]; rgb_ = np.where(al > 1e-4, a[..., :3]/np.maximum(al, 1e-4), 0)
    return Image.fromarray((np.clip(np.concatenate([rgb_, al], -1), 0, 1)*255+.5).astype(np.uint8), "RGBA")
def rim(a, dx, dy, col, k=1.0, soft=1.0):
    """light catching the edge that faces (dx, dy)"""
    m = a[..., 3]; M = np.float32([[1, 0, -dx], [0, 1, -dy]])
    sh = cv2.warpAffine(m, M, (m.shape[1], m.shape[0]))
    r = blur(np.clip(m-sh, 0, 1), soft)*m*k
    out = a.copy(); out[..., :3] += r[..., None]*np.array(col, np.float32)/255*m[..., None]
    out[..., :3] = np.minimum(out[..., :3], out[..., 3:4]); return out
