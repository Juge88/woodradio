"""The pop-ups' parts: the volume dial's own small needle, and the engraved plate the notes come up on.
pops.py <samples> <mode.part> ...   parts: vneedle, vbase, note<width>, nbase, and mask versions."""
import sys; sys.path.insert(0, "/home/claude/dial_model")
from parts import *
WIDTHS = list(range(140, 461, 40)); PY0, PY1 = 264, 305               # the plate's top and bottom edge when it's up
def vneedle(m, z_tip=0.050):
    """The temperature needle's little brother, coming in from the left edge."""
    x0, x1, n = -8.0, 57.0, 22; v, f = [], []
    for i in range(n + 1):
        t = i / n; px = x1 + (x0 - x1) * t; hw = (1.7 + (4.4 - 1.7) * t) / 2 / U; y = Y(160); z = 0.010 + (z_tip - 0.010) * (1 - t); r = 0.012 * (0.35 + 0.65 * t)
        v += [(X(px), y - hw, z), (X(px), y, z + r), (X(px), y + hw, z), (X(px), y, z - 0.004)]
    for i in range(n):
        a, b = i * 4, (i + 1) * 4
        for j in range(4): f.append((a + j, a + (j + 1) % 4, b + (j + 1) % 4, b + j))
    f += [(0, 1, 2, 3), (n * 4 + 3, n * 4 + 2, n * 4 + 1, n * 4)]
    me = bpy.data.meshes.new("vn"); me.from_pydata(v, [], f); me.update(); o = bpy.data.objects.new("vn", me); bpy.context.scene.collection.objects.link(o); me.materials.append(m)
    import bmesh; bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free(); return o
def rounded(w, h, r, thick, bevel, m, cx, cy, z):
    cu = bpy.data.curves.new("plate", "CURVE"); cu.dimensions = "2D"; cu.fill_mode = "BOTH"; pts = []
    for qx, qy, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for k in range(13): a = math.radians(a0 + k * 7.5); pts.append(((qx + r * math.cos(a)) / U, (qy + r * math.sin(a)) / U))
    sp = cu.splines.new("POLY"); sp.points.add(len(pts) - 1); sp.use_cyclic_u = True
    for p, q in zip(sp.points, pts): p.co = (q[0], q[1], 0, 1)
    cu.extrude = thick / 2 - bevel; cu.bevel_depth = bevel; cu.bevel_resolution = 4; cu.offset = -bevel
    o = bpy.data.objects.new("plate", cu); o.location = (X(cx), Y(cy), z + thick / 2); bpy.context.scene.collection.objects.link(o); cu.materials.append(m); return o
def screw(px, py, z, brass, dark, turn):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=3.7 / U, location=(X(px), Y(py), z)); b = bpy.context.object; b.scale = (1, 1, 0.38); bpy.ops.object.shade_smooth(); b.data.materials.append(brass)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(X(px), Y(py), z + 0.0125)); s = bpy.context.object; s.scale = (7.0 / U, 1.15 / U, 0.012); s.rotation_euler = (0, 0, math.radians(turn)); s.data.materials.append(dark)
def note_plate(w, mask=None):
    z = 0.088; m = mask or mat("bakelite2", (13, 11, 10), 0.26, 0.5); cy = (PY0 + PY1) / 2
    rounded(w, PY1 - PY0, 7, 0.060, 0.017, m, 240, cy, z)
    if mask is None:
        # a fine cream line cut round the edge, as on old engraved labels
        brass, dark = mat("brass", (196, 152, 84), 0.28, 0.5, metal=1.0), mat("slot", (18, 14, 10), 0.6, 0.3)
        for s, t in ((-1, 24), (1, -38)): screw(240 + s * (w / 2 - 12), cy, z + 0.060, brass, dark, t)
def go(part, spp):
    mode, what = part.split("."); night = mode == "night"; s = reset(); mask = mode == "mask"
    if what.startswith("v"): cam(s, w=130, h=110, cx=65, cy=160, scale=4)
    elif what.startswith("note"): cam(s, w=min(480, int(what[4:]) + 70), h=150, cx=240, cy=245, scale=3)
    else: cam(s, w=480, h=150, cx=240, cy=245, scale=3)
    if mask:
        s.cycles.max_bounces = 0; w = mat("w", (255, 255, 255), emit=(255, 255, 255), k=1.0)
        vneedle(w) if what == "vneedle" else note_plate(int(what[4:]), mask=w)
        render(f"{OUT}/{mode}_{what}.exr", 48, denoise=False, transparent=True); print(part, "s"); return
    plate(card(), size=16)
    if what.startswith("v"):
        if night: world((0, 0, 0), 0.0)
        else: day_light()
        if what == "vneedle": vneedle(mat("nl", (200, 20, 12), 0.35, 0.5, emit=(255, 44, 20), k=0.95) if night else mat("red", (214, 22, 14), 0.30, 0.5, coat=0.4))
    else:
        if night: world((0.0125, 0.0108, 0.0095), 2.4); lamps(k=0.85, soft=0.30); name_(mat("n", (30, 26, 22), 0.5, 0.3)); needle_(mat("r", (150, 14, 8), 0.4, 0.4))
        else: day_light(); name_(enamel()); needle_(mat("red", (214, 22, 14), 0.30, 0.5, coat=0.4))
        if what.startswith("note"): note_plate(int(what[4:]))
    t = time.time(); render(f"{OUT}/{mode}_{what}.exr", spp, denoise=True); print(part, round(time.time() - t), "s", flush=True)
if __name__ == "__main__":
    for p in sys.argv[2:]: go(p, int(sys.argv[1]))
