"""The finished parts list.  parts.py <samples> <part> [...]   (each part is shot alone; light simply adds up)"""
import sys, time; sys.path.insert(0, "/home/claude/dial_model")
from scene import *
OUT = "/home/claude/dial_model/b"; os.makedirs(OUT, exist_ok=True)
def card(): return paper(col=(243, 235, 213), dark=(226, 211, 177), bump=0.24, mottling=0.75)
def day_light():
    """A window up and to the left, and a room that's bright around the sides but dim straight overhead (so black stays black)."""
    area((-6.0, 9.6, 15.0), 7.0, (255, 247, 234), 3350, size_y=8.0)
    nt = bpy.context.scene.world.node_tree; N, L = nt.nodes, nt.links; bg = N["Background"]; bg.inputs[0].default_value = (*lin((230, 229, 230)), 1)
    tc, sx, mr = N.new("ShaderNodeTexCoord"), N.new("ShaderNodeSeparateXYZ"), N.new("ShaderNodeMapRange"); mr.interpolation_type = "SMOOTHSTEP"
    L.new(tc.outputs["Generated"], sx.inputs[0]); L.new(sx.outputs[2], mr.inputs[0])
    for k, v in zip(("From Min", "From Max", "To Min", "To Max"), (0.70, 0.97, 0.80, 0.16)): mr.inputs[k].default_value = v
    L.new(mr.outputs[0], bg.inputs[1])
def lamps(k=1.0, soft=0.11):
    for px, py, e in ((142, 347, 1.0), (330, 344, 0.84)):
        l = bpy.data.lights.new("b", "POINT"); l.energy = 7.4 * e * k; l.color = lin((255, 180, 100)); l.shadow_soft_size = soft
        o = bpy.data.objects.new("b", l); o.location = (X(px), Y(py), 0.44); bpy.context.scene.collection.objects.link(o)
def lit(name="lit", core=(255, 222, 178), rim=(255, 150, 66), k=2.0, uneven=0.22):
    """Milky glass with a bulb behind it: brightest looking straight in, deeper amber where it curves away, never perfectly even."""
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; N, L = nt.nodes, nt.links; N.clear()
    out, em = N.new("ShaderNodeOutputMaterial"), N.new("ShaderNodeEmission"); L.new(em.outputs[0], out.inputs[0])
    lw = N.new("ShaderNodeLayerWeight"); lw.inputs[0].default_value = 0.42; mx = N.new("ShaderNodeMix"); mx.data_type = "RGBA"; L.new(lw.outputs["Facing"], mx.inputs[0])
    cs = [s for s in mx.inputs if s.type == "RGBA"]; cs[0].default_value = (*lin(core), 1); cs[1].default_value = (*[v * 0.55 for v in lin(rim)], 1); L.new([o for o in mx.outputs if o.type == "RGBA"][0], em.inputs[0])
    ge, no = N.new("ShaderNodeNewGeometry"), N.new("ShaderNodeTexNoise"); no.inputs["Scale"].default_value = 1.7; no.inputs["Detail"].default_value = 1.0; L.new(ge.outputs["Position"], no.inputs["Vector"])
    a, b = N.new("ShaderNodeMath"), N.new("ShaderNodeMath"); a.operation, b.operation = "MULTIPLY_ADD", "MULTIPLY"; L.new(no.outputs[0], a.inputs[0]); a.inputs[1].default_value = 2 * uneven; a.inputs[2].default_value = 1 - uneven
    L.new(a.outputs[0], b.inputs[0]); b.inputs[1].default_value = k; L.new(b.outputs[0], em.inputs[1]); return m
def black(): return mat("bakelite", (12, 10, 9), 0.24, 0.5)
def enamel(): return mat("enamel", (166, 31, 22), 0.28, 0.5, coat=0.5, coat_rough=0.08)
NB = 294.0
def needle_(m, z_tip=0.062):
    nd = needle(m, 243, NB, 1.9, 4.9, z=0.0, ridge=0.013, thick=0.004)
    for v in nd.data.vertices:
        t = (NB - (160 - v.co.y * 100)) / (NB - 243); v.co.z += 0.010 + (z_tip - 0.010) * t
    return nd
def name_(m, z=0.0, thick=0.021): return logo(m, z=z, thick=thick, bevel=0.0036)
def jewel(on, night):
    cx, cy, r = G["dot"][0], G["dot"][1], 4.4 / U
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=r, location=(X(cx), Y(cy), 0.004)); b = bpy.context.object; b.scale = (1, 1, 0.62); bpy.ops.object.shade_smooth()
    b.data.materials.append(mat("jewel", (170, 10, 8) if on or not night else (90, 8, 6), 0.08, 0.6, coat=1.0, coat_rough=0.03, emit=(255, 34, 18) if on else None, k=(2.6 if night else 0.75) if on else 0.0))
    bpy.ops.mesh.primitive_torus_add(major_radius=r + 0.006, minor_radius=0.0085, major_segments=72, minor_segments=16, location=(X(cx), Y(cy), 0.006)); t = bpy.context.object; bpy.ops.object.shade_smooth(); t.data.materials.append(mat("ring", (62, 52, 42), 0.3, 0.5, metal=0.9))
GW, GH = 210, 200                     # a night digit's tile; its drawing origin sits at (70, 34)
def run(part, SPP, tag="", scale=None, denoise=None, **kw):
    mode, what = part.split("."); night = mode == "night"; s = reset(); dark = (0, 0, 0); base = what.rstrip("0123456789:") if what.startswith("g") else what
    if base == "g" and night: cam(s, w=GW, h=GH, cx=240, cy=122, scale=scale or 2)
    elif base == "tray": cam(s, w=480, h=450, cx=240, cy=225, scale=scale or 2)
    elif base in ("name", "needle", "bottom"): cam(s, w=180, h=116, cx=240, cy=262, scale=scale or 4)
    elif base in ("on", "off", "corner"): cam(s, w=90, h=62, cx=G["dot"][0], cy=G["dot"][1], scale=scale or 4)
    else: cam(s, scale=scale or 2)
    c = None if kw.get("nocard") else plate(card(), size=16)
    if not night: day_light()
    else: world(dark, 0.0)
    if base in ("plate", "plateG", "bare"):
        if night:
            world((0.0105, 0.0105, 0.0125), 0.30); lamps(); None if base == "bare" else name_(mat("n", (30, 26, 22), 0.5, 0.3))
            if base == "plateG": needle_(mat("r", (150, 14, 8), 0.4, 0.4))
    elif base == "tray":
        if not kw.get("empty"):
            for i, ch in enumerate("0123456789:"): glyph(ch, (i % 4) * 120 + 20, (i // 4) * 150 + 10, black(), thick=0.055, bevel=0.026, name="g" + ch)
    elif base == "g": glyph(what[1:], 240 - GW / 2 + 70, 122 - GH / 2 + 34, lit(k=kw.get("k", 2.0)), thick=0.055, bevel=0.026)
    elif base == "name": name_(lit("ln", k=kw.get("k", 1.7), uneven=0.12) if night else enamel())
    elif base == "needle": needle_(mat("nl", (200, 20, 12), 0.35, 0.5, emit=(255, 44, 20), k=1.0) if night else mat("red", (214, 22, 14), 0.30, 0.5, coat=0.4))
    elif base in ("on", "off"): (lamps() if night and base == "off" else None); jewel(base == "on", night)
    if part.startswith("night") and base == "corner": lamps()
    t = time.time(); render(f"{OUT}/{mode}_{what.replace(':', 'c')}{tag}.exr", SPP, denoise=SPP < 200 if denoise is None else denoise); print(part, round(time.time() - t), "s", flush=True)
if __name__ == "__main__":
    for p in sys.argv[2:]: run(p, int(sys.argv[1]))
