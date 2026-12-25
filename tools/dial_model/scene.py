"""The radio's face as a real thing: 100 screen pixels = 1 unit, camera straight above, seen flat (no perspective),
so every part lands exactly where the face has it. Heights are true to the 3.5 inch screen (6.5 px = 1 mm)."""
import bpy, math, json, sys, os
import numpy as np
from mathutils import Vector
HERE = "/home/claude/dial_model"; FONT = "/root/.fonts/Aeroflow-Regular.ttf"
G = json.load(open(f"{HERE}/geom.json")); U = 100.0
X = lambda px: (px - 240) / U
Y = lambda py: (160 - py) / U

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene; s.render.engine = "CYCLES"; s.cycles.device = "CPU"
    s.render.threads_mode = "FIXED"; s.render.threads = 2
    s.cycles.max_bounces = 6; s.cycles.diffuse_bounces = 4; s.cycles.glossy_bounces = 3; s.cycles.transmission_bounces = 6
    s.cycles.sample_clamp_indirect = 4.0; s.cycles.use_adaptive_sampling = False
    w = bpy.data.worlds.new("w"); s.world = w; w.use_nodes = True
    return s

def world(col, k):
    bg = bpy.context.scene.world.node_tree.nodes["Background"]; bg.inputs[0].default_value = (*col, 1); bg.inputs[1].default_value = k

def cam(s, w=480, h=320, cx=240, cy=160, scale=2):
    c = bpy.data.cameras.new("c"); c.type = "ORTHO"; c.ortho_scale = max(w, h) / U; o = bpy.data.objects.new("c", c); o.location = (X(cx), Y(cy), 9); s.collection.objects.link(o); s.camera = o
    c.clip_end = 50; s.render.resolution_x, s.render.resolution_y = int(w * scale), int(h * scale); s.render.resolution_percentage = 100
    s.render.filter_size = 1.0

def lin(c): return tuple(((v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c)

def mat(name, col, rough=0.5, spec=0.5, coat=0.0, coat_rough=0.1, metal=0.0, emit=None, k=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True; b = m.node_tree.nodes["Principled BSDF"]; i = b.inputs
    i["Base Color"].default_value = (*lin(col), 1); i["Roughness"].default_value = rough; i["Specular IOR Level"].default_value = spec
    i["Coat Weight"].default_value = coat; i["Coat Roughness"].default_value = coat_rough; i["Metallic"].default_value = metal
    if emit: i["Emission Color"].default_value = (*lin(emit), 1); i["Emission Strength"].default_value = k
    return m

def paper(name="paper", col=(240, 229, 199), dark=(221, 203, 164), rough=0.62, bump=0.35, mottling=1.0):
    """Old dial card: a little uneven in color, with a fine tooth that only shows when light rakes across it."""
    m = mat(name, col, rough, 0.35); nt = m.node_tree; N, L = nt.nodes, nt.links; b = N["Principled BSDF"]
    co = N.new("ShaderNodeNewGeometry")
    def noise(scale, detail, rough_):
        n = N.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = scale; n.inputs["Detail"].default_value = detail; n.inputs["Roughness"].default_value = rough_
        L.new(co.outputs["Position"], n.inputs["Vector"]); return n.outputs[0]
    def math_(op, a, b_):
        n = N.new("ShaderNodeMath"); n.operation = op
        for s, v in zip(n.inputs, (a, b_)):
            if isinstance(v, (int, float)): s.default_value = v
            else: L.new(v, s)
        return n.outputs[0]
    big, mid, fine, fib = noise(0.9, 3, 0.55), noise(7, 4, 0.6), noise(45, 3, 0.65), noise(130, 2, 0.7)
    t = math_("ADD", math_("MULTIPLY", math_("SUBTRACT", big, 0.5), 0.9 * mottling), math_("MULTIPLY", math_("SUBTRACT", mid, 0.5), 0.42 * mottling))
    t = math_("ADD", t, math_("MULTIPLY", math_("SUBTRACT", fine, 0.5), 0.34)); t = math_("ADD", t, 0.22)
    mx = N.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.clamp_factor = True
    cols = [s for s in mx.inputs if s.type == "RGBA"]; L.new(t, mx.inputs[0]); cols[0].default_value = (*lin(col), 1); cols[1].default_value = (*lin(dark), 1)
    L.new([o for o in mx.outputs if o.type == "RGBA"][0], b.inputs["Base Color"])
    hgt = math_("ADD", math_("MULTIPLY", fine, 0.7), math_("MULTIPLY", fib, 0.5)); hgt = math_("ADD", hgt, math_("MULTIPLY", mid, 1.6))
    bp = N.new("ShaderNodeBump"); bp.inputs["Strength"].default_value = bump; bp.inputs["Distance"].default_value = 0.012; L.new(hgt, bp.inputs["Height"]); L.new(bp.outputs[0], b.inputs["Normal"])
    return m

def plate(m, size=9.0):
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, 0)); o = bpy.context.object; o.name = "plate"; o.data.materials.append(m); return o

def frame(m, z0=0.0, z1=0.30, gap=0.04):
    """The walnut around the window (out of the picture, but it throws its shadow on the dial)."""
    x, y, t = 2.4 + gap, 1.6 + gap, 3.0
    for cx, cy, sx, sy in ((0, y + t / 2, 2 * x + 2 * t, t), (0, -y - t / 2, 2 * x + 2 * t, t), (-x - t / 2, 0, t, 2 * y), (x + t / 2, 0, t, 2 * y)):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(cx, cy, (z0 + z1) / 2)); o = bpy.context.object; o.scale = (sx, sy, z1 - z0); o.data.materials.append(m)

_font = {}
def glyph(c, left, top, m, z=0.0, thick=0.05, bevel=0.006, name=None):
    """One digit whose drawing origin is at screen (left, top), matching the face's own type to a hundredth of a pixel."""
    cu = bpy.data.curves.new(name or c, "FONT"); cu.body = c; cu.font = bpy.data.fonts.load(FONT, check_existing=True); cu.size = 1.0; cu.resolution_u = 24
    o = bpy.data.objects.new(name or c, cu); bpy.context.scene.collection.objects.link(o); bpy.context.view_layer.update()
    bb = [Vector(v) for v in o.bound_box]; bx0, bx1 = min(v.x for v in bb), max(v.x for v in bb); by0, by1 = min(v.y for v in bb), max(v.y for v in bb)
    x0, y0, x1, y1, _ = G["glyph"][c]; sx, sy = (x1 - x0) / U / (bx1 - bx0), (y1 - y0) / U / (by1 - by0); sc = (sx + sy) / 2
    cu.size = sc; k = 1.0
    cu.extrude = thick / 2 - bevel; cu.bevel_depth = bevel; cu.bevel_resolution = 3; cu.offset = -bevel
    o.location = (X(left + x0) - bx0 * sc, Y(top + y1) - by0 * sc, z + thick / 2); o.data.materials.append(m)
    return o, (sx, sy)

def logo(m, z=0.0, thick=0.045, bevel=0.005):
    import cv2
    a = cv2.imread(f"{HERE}/logo_mask.png", 0); a = cv2.copyMakeBorder(a, 8, 8, 8, 8, cv2.BORDER_CONSTANT); K = 3
    a = cv2.GaussianBlur(cv2.resize(a, None, fx=K, fy=K, interpolation=cv2.INTER_CUBIC), (0, 0), 2.2)
    cs, hi = cv2.findContours((a > 127).astype("uint8"), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    x0, y0, w, h = G["logo"]; lw, lh = 1069, 260
    cu = bpy.data.curves.new("logo", "CURVE"); cu.dimensions = "2D"; cu.fill_mode = "BOTH"
    for c in cs:
        if cv2.contourArea(c) < 60 * K * K: continue
        p = c[:, 0, :].astype(np.float64); n = len(p)
        k = np.exp(-0.5 * (np.arange(-9, 10) / 3.5) ** 2); k /= k.sum()                      # smooth the stair-steps of the scan
        p = np.stack([np.convolve(np.concatenate([p[-9:, i], p[:, i], p[:9, i]]), k, "valid") for i in (0, 1)], 1)[::4]
        sp = cu.splines.new("POLY"); sp.points.add(len(p) - 1); sp.use_cyclic_u = True
        px = x0 + (p[:, 0] / K - 8) * w / lw; py = y0 + (p[:, 1] / K - 8) * h / lh
        sp.points.foreach_set("co", np.stack([(px - 240) / U, (160 - py) / U, 0 * px, 0 * px + 1], 1).ravel())
    cu.extrude = thick / 2 - bevel; cu.bevel_depth = bevel; cu.bevel_resolution = 2; cu.offset = -bevel
    o = bpy.data.objects.new("logo", cu); o.location = (0, 0, z + thick / 2); bpy.context.scene.collection.objects.link(o); cu.materials.append(m); return o

def needle(m, top, bottom, w0, w1, z=0.075, ridge=0.012, thick=0.008):
    """A slim folded-metal needle: a ridge down the middle, so each side takes the light differently."""
    x = 0.0; v, f = [], []
    n = 24
    for i in range(n + 1):
        t = i / n; py = top + (bottom - top) * t; hw = (w0 + (w1 - w0) * t) / 2 / U; y = Y(py); r = ridge * (0.35 + 0.65 * t)
        v += [(x - hw, y, z), (x, y, z + r), (x + hw, y, z), (x, y, z - thick)]
    for i in range(n):
        a, b = i * 4, (i + 1) * 4
        for j in range(4): f.append((a + j, a + (j + 1) % 4, b + (j + 1) % 4, b + j))
    f += [(0, 1, 2, 3), (n * 4 + 3, n * 4 + 2, n * 4 + 1, n * 4)]
    me = bpy.data.meshes.new("needle"); me.from_pydata(v, [], f); me.update(); o = bpy.data.objects.new("needle", me); bpy.context.scene.collection.objects.link(o); me.materials.append(m)
    import bmesh; bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
    return o

def area(loc, size, col, power, target=(0, 0, 0), size_y=None):
    l = bpy.data.lights.new("a", "AREA"); l.shape = "RECTANGLE"; l.size = size; l.size_y = size_y or size; l.color = lin(col); l.energy = power
    o = bpy.data.objects.new("a", l); o.location = loc; o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler(); bpy.context.scene.collection.objects.link(o); return o

def daylight(k=1.0):
    area((-4.6, 7.6, 10.2), 4.2, (255, 246, 230), 1750 * k, size_y=5.2)     # a window, up and to the left
    world(lin((214, 218, 226)), 0.46 * k)                                   # the rest of the room

def render(path, spp=64, denoise=True, transparent=False):
    s = bpy.context.scene; s.cycles.samples = spp; s.cycles.use_denoising = denoise; s.render.film_transparent = transparent
    if denoise: s.cycles.denoiser = "OPENIMAGEDENOISE"
    im = s.render.image_settings; im.file_format = "OPEN_EXR"; im.color_mode = "RGBA"; im.color_depth = "32"; s.render.filepath = path; bpy.ops.render.render(write_still=True)
    i = bpy.data.images.load(path, check_existing=False); w, h = i.size; a = np.empty(w * h * 4, np.float32); i.pixels.foreach_get(a); bpy.data.images.remove(i)
    np.save(path.replace(".exr", ".npy"), a.reshape(h, w, 4)[::-1]); print("rendered", path, (w, h), spp)

def clock_layout(h="7", m="45"):
    """Pen positions of each digit, as the face lays them out."""
    from PIL import ImageFont, ImageDraw, Image
    f = ImageFont.truetype(FONT, 260); d = ImageDraw.Draw(Image.new("L", (1, 1))); w = lambda s: (lambda b: b[2] - b[0])(d.textbbox((0, 0), s, font=f))
    x = 480 - (w(h) + w(":") + w(m)) / 2; pos = []
    for s in (h, ":", m):
        for i, c in enumerate(s): pos.append((c, (x + f.getlength(s[:i + 1]) - f.getlength(c)) / 2))
        x += w(s)
    return pos
