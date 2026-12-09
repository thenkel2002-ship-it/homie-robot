"""build_homie.py - Homie concept sketch in Blender, real size, with household props for scale.
Run:  D:\\Blender\\blender-5.3.0-windows-x64\\blender.exe -b -P build_homie.py
Saves homie_design.blend and renders PNGs next to this file. Units shown in feet/inches.
Robot front faces -Y (toward the front camera). Sizes below in metres (1 in = 0.0254 m).
"""
import bpy, math, os
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
IN = 0.0254

# ---------------------------------------------------------------- reset scene
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.unit_settings.system = "IMPERIAL"
sc.unit_settings.length_unit = "INCHES"

COLS = {}
def col(name):
    if name not in COLS:
        c = bpy.data.collections.new(name); sc.collection.children.link(c); COLS[name] = c
    return COLS[name]

MATS = {}
def mat(name, rgb):
    if name not in MATS:
        m = bpy.data.materials.new(name); m.diffuse_color = (*rgb, 1.0); MATS[name] = m
    return MATS[name]

def place(obj, m, c, bevel=0.0):
    for cc in obj.users_collection: cc.objects.unlink(obj)
    col(c).objects.link(obj)
    obj.data.materials.append(m)
    if bevel:
        b = obj.modifiers.new("bevel", "BEVEL"); b.width = bevel; b.segments = 4
    return obj

def box(name, size, loc, m, c, bevel=0.0, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    return place(o, m, c, bevel)

def cyl(name, r, h, loc, m, c, rot=(0, 0, 0), verts=64, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=verts)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, location=loc, rotation=rot, vertices=verts)
    o = bpy.context.object; o.name = name
    bpy.ops.object.shade_smooth()
    return place(o, m, c)

def sphere(name, r, loc, m, c, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=32, ring_count=16)
    o = bpy.context.object; o.name = name; o.scale = scale
    bpy.ops.object.shade_smooth()
    return place(o, m, c)

def label(text, loc, size, c, m, rot=(math.radians(90), 0, 0), align="CENTER"):
    bpy.ops.object.text_add(location=loc, rotation=rot)
    o = bpy.context.object; o.data.body = text; o.data.size = size
    o.data.align_x = align; o.data.extrude = 0.001
    return place(o, m, c)

WHITE = mat("body white", (0.86, 0.87, 0.88))
GREY = mat("joint grey", (0.35, 0.37, 0.40))
DARK = mat("roomba black", (0.05, 0.05, 0.06))
SCREEN = mat("screen black", (0.01, 0.01, 0.015))
CYAN = mat("accent cyan", (0.0, 0.75, 0.85))
RED = mat("stop red", (0.8, 0.05, 0.03))
FLOOR = mat("wood floor", (0.45, 0.30, 0.18))
WALL = mat("wall", (0.90, 0.89, 0.86))
COUCH = mat("couch", (0.35, 0.38, 0.45))
WOOD = mat("table wood", (0.55, 0.38, 0.22))
SKIN = mat("person", (0.62, 0.62, 0.66))
TEXT = mat("label", (0.08, 0.08, 0.10))
RULE = mat("ruler yellow", (0.95, 0.78, 0.05))

R = "Homie"
FWD = -1.0                  # front is -Y
OFF = FWD * 1.0 * IN        # body sits 1 in forward of the Roomba centre (balance rule)

# ---------------------------------------------------------------- Roomba 960 (13.8 in x 3.5 in)
cyl("Roomba body", 0.175, 0.084, (0, 0, 0.042 + 0.004), DARK, R)
cyl("Roomba bumper lip", 0.177, 0.03, (0, 0, 0.06), DARK, R)
cyl("IR receiver puck", 0.012, 0.012, (0, FWD * 0.158, 0.094), DARK, R)
for s in (-1, 1):   # downward floor laser sensors on the bumper top
    box(f"floor laser {s}", (0.02, 0.014, 0.012), (s * 0.09, FWD * 0.15, 0.094), GREY, R)

# ---------------------------------------------------------------- base plate floating 3/4 in above
cyl("base plate (printed, ribbed)", 0.152, 0.008, (0, OFF, 0.088 + 0.019 + 0.004), GREY, R)
for i in range(6):   # printed standoffs
    a = math.radians(30 + i * 60)
    cyl(f"standoff {i}", 0.006, 0.019, (0.12 * math.cos(a), 0.12 * math.sin(a) + OFF, 0.088 + 0.0095), GREY, R, verts=16)

# ---------------------------------------------------------------- cone body (4 in to 23 in up, 11.4 in to 7 in wide)
z0, z1 = 0.115, 0.59
cyl("cone body (printed rings)", 0.145, z1 - z0, (0, OFF, (z0 + z1) / 2), WHITE, R, r2=0.09)
for z in (0.235, 0.355, 0.475):   # ring seams every ~4.7 in
    rr = 0.145 + (0.09 - 0.145) * (z - z0) / (z1 - z0)
    bpy.ops.mesh.primitive_torus_add(major_radius=rr + 0.001, minor_radius=0.0025, location=(0, OFF, z))
    o = bpy.context.object; o.name = f"ring seam {z:.2f}"; place(o, GREY, R)
# fan grille at the back of the bottom ring (3.6 in fan)
cyl("fan grille (92 mm fan behind)", 0.047, 0.004, (0, -FWD * 0.137 + OFF, 0.18), GREY, R,
    rot=(math.radians(-83.4), 0, 0))
# rear hatch (Clean button / USB / electronics access)
box("rear service hatch", (0.11, 0.004, 0.07), (0.0, -FWD * 0.123 + OFF, 0.30), GREY, R, bevel=0.0015,
    rot=(math.radians(6.6), 0, 0))

# ---------------------------------------------------------------- torso (23-37.5 in, 12 x 14 x 8.7 in)
tz = 0.775
box("torso", (0.30, 0.22, 0.36), (0, OFF, tz), WHITE, R, bevel=0.03)
box("chest speaker grille", (0.17, 0.01, 0.17), (-0.03, OFF + FWD * 0.112, tz - 0.03), GREY, R, bevel=0.005)
box("chest light strip", (0.15, 0.01, 0.012), (-0.03, OFF + FWD * 0.113, tz + 0.08), CYAN, R)
for s in (-1, 1):
    cyl(f"chest laser sensor {s}", 0.008, 0.006, (0.10 + s * 0.02, OFF + FWD * 0.113, tz + 0.12), DARK, R,
        rot=(math.radians(90), 0, 0), verts=16)
cyl("E-stop button (back)", 0.022, 0.02, (0.08, OFF - FWD * 0.12, tz + 0.10), RED, R, rot=(math.radians(90), 0, 0))
box("top vents", (0.16, 0.06, 0.006), (0, OFF, tz + 0.18), GREY, R)

# ---------------------------------------------------------------- arms (15.4 in long, rest pose; right arm waving)
def arm(side, shoulder_deg, elbow_deg):
    piv = bpy.data.objects.new(f"shoulder pivot {side}", None); col(R).objects.link(piv)
    piv.location = (side * 0.178, OFF, tz + 0.13); piv.rotation_euler = (math.radians(-shoulder_deg) * FWD * -1, 0, 0)
    parts = []
    parts.append(cyl(f"shoulder joint {side}", 0.035, 0.05, (0, 0, 0), GREY, R, rot=(0, math.radians(90), 0)))
    parts.append(box(f"upper arm {side}", (0.05, 0.05, 0.17), (side * 0.012, 0, -0.10), WHITE, R, bevel=0.015))
    elb = bpy.data.objects.new(f"elbow pivot {side}", None); col(R).objects.link(elb)
    elb.location = (side * 0.012, 0, -0.195); elb.parent = piv
    elb.rotation_euler = (math.radians(-elbow_deg) * FWD * -1, 0, 0)
    sub = [cyl(f"elbow joint {side}", 0.024, 0.055, (0, 0, 0), GREY, R, rot=(0, math.radians(90), 0)),
           box(f"forearm {side}", (0.045, 0.045, 0.15), (0, 0, -0.09), WHITE, R, bevel=0.014),
           box(f"hand {side}", (0.05, 0.035, 0.06), (0, 0, -0.195), WHITE, R, bevel=0.012)]
    for p in parts: p.parent = piv
    for p in sub: p.parent = elb

arm(+1, 0, 8)
arm(-1, 120, 35)   # robot's right arm up in a wave

# ---------------------------------------------------------------- neck + head (37.5-48 in; head 10.6 x 7.5 x 7.9 in)
cyl("neck bearing", 0.045, 0.012, (0, OFF, 0.955 + 0.006), GREY, R)
cyl("neck", 0.02, 0.05, (0, OFF, 0.985), GREY, R)
hz = 1.115
box("head", (0.27, 0.20, 0.19), (0, OFF, hz), WHITE, R, bevel=0.035)
box("face screen (7 in)", (0.19, 0.008, 0.12), (0, OFF + FWD * 0.101, hz - 0.01), SCREEN, R, bevel=0.004)
for s in (-1, 1):   # eyes on the screen
    box(f"eye {s}", (0.03, 0.004, 0.045), (s * 0.045, OFF + FWD * 0.106, hz + 0.005), CYAN, R, bevel=0.008)
box("mouth", (0.06, 0.004, 0.008), (0, OFF + FWD * 0.106, hz - 0.045), CYAN, R)
cyl("camera", 0.008, 0.006, (0, OFF + FWD * 0.102, hz + 0.072), DARK, R, rot=(math.radians(90), 0, 0), verts=16)
cyl("mic array (top)", 0.03, 0.006, (0, OFF, hz + 0.098), GREY, R)
for s in (-1, 1):
    bpy.ops.mesh.primitive_torus_add(major_radius=0.03, minor_radius=0.009, location=(s * 0.137, OFF, hz),
                                     rotation=(0, math.radians(90), 0))
    o = bpy.context.object; o.name = f"ear ring {s}"; place(o, CYAN, R)

# ---------------------------------------------------------------- room + props for scale
P = "Props"
box("floor (wood)", (8, 8, 0.01), (0, 0.5, -0.005), FLOOR, "Room")
box("back wall", (8, 0.1, 2.6), (0, 2.5, 1.3), WALL, "Room")
# door 32 x 80 in, light switch at 48 in
box("door", (32 * IN, 0.04, 80 * IN), (1.3, 2.43, 40 * IN), WOOD, P, bevel=0.005)
cyl("door knob", 0.03, 0.05, (1.3 + 12 * IN, 2.40, 36 * IN), GREY, P, rot=(math.radians(90), 0, 0))
box("light switch (48 in)", (0.07, 0.01, 0.115), (1.3 + 26 * IN, 2.445, 48 * IN), WALL, P, bevel=0.003)
# couch: seat 18 in, back 34 in, 84 x 36 in
cx, cy = -1.7, 1.2
box("couch seat", (84 * IN, 36 * IN, 18 * IN), (cx, cy, 9 * IN), COUCH, P, bevel=0.04)
box("couch back", (84 * IN, 10 * IN, 16 * IN), (cx, cy + 13 * IN, 26 * IN), COUCH, P, bevel=0.05)
for s in (-1, 1):
    box(f"couch arm {s}", (8 * IN, 36 * IN, 25 * IN), (cx + s * 38 * IN, cy, 12.5 * IN), COUCH, P, bevel=0.05)
# coffee table 18 in, dining table 30 in
box("coffee table top", (40 * IN, 20 * IN, 1.5 * IN), (-1.7, 0.15, 17.25 * IN), WOOD, P, bevel=0.005)
for sx in (-1, 1):
    for sy in (-1, 1):
        box("coffee leg", (1.5 * IN, 1.5 * IN, 16.5 * IN), (-1.7 + sx * 18 * IN, 0.15 + sy * 8 * IN, 8.25 * IN), WOOD, P)
box("dining table top", (48 * IN, 30 * IN, 1.5 * IN), (1.75, -0.2, 29.25 * IN), WOOD, P, bevel=0.005)
for sx in (-1, 1):
    for sy in (-1, 1):
        box("dining leg", (2 * IN, 2 * IN, 28.5 * IN), (1.75 + sx * 22 * IN, -0.2 + sy * 13 * IN, 14.25 * IN), WOOD, P)
# 5 ft 10 in person (simple mannequin)
px, py, H = 0.75, 0.35, 70 * IN
for s in (-1, 1):
    cyl("leg", 0.06, 0.84, (px + s * 0.09, py, 0.42), SKIN, "Person", r2=0.05, verts=24)
cyl("torso", 0.15, 0.58, (px, py, 0.84 + 0.29), SKIN, "Person", r2=0.18, verts=24).scale = (1, 0.6, 1)
cyl("neck", 0.05, 0.08, (px, py, 1.46), SKIN, "Person", verts=16)
for s in (-1, 1):
    cyl("arm", 0.04, 0.6, (px + s * 0.215, py, 1.12), SKIN, "Person", r2=0.035, verts=16)
sphere("head", 0.11, (px, py, H - 0.11), SKIN, "Person", scale=(0.9, 0.95, 1.1))
# Roomba dock against the wall
box("Roomba dock", (0.16, 0.1, 0.1), (-0.25, 2.4, 0.05), DARK, P, bevel=0.01)

# ---------------------------------------------------------------- height ruler with foot/6 in marks
rx = -0.42
box("ruler", (0.025, 0.006, 1.3), (rx, FWD * 0.05, 0.65), RULE, "Ruler")
for i in range(0, 9):   # every 6 in up to 4 ft
    z = i * 6 * IN
    box(f"tick {i}", (0.06 if i % 2 == 0 else 0.035, 0.008, 0.004), (rx - 0.01, FWD * 0.054, z), TEXT, "Ruler")
    if i % 2 == 0:
        label(f"{i // 2} ft", (rx - 0.05, FWD * 0.055, z - 0.015), 0.045, "Ruler", TEXT, align="RIGHT")
label("4 ft (48 in)", (rx - 0.05, FWD * 0.055, 48 * IN + 0.03), 0.04, "Ruler", TEXT, align="RIGHT")

# ---------------------------------------------------------------- render setup (clean "sketch" look)
sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light = "STUDIO"; sh.color_type = "MATERIAL"
sh.show_shadows = True; sh.show_cavity = True; sh.show_object_outline = True
sh.object_outline_color = (0.1, 0.1, 0.1)
sc.display.render_aa = "16"
w = bpy.data.worlds.new("World"); w.color = (0.94, 0.94, 0.95); sc.world = w
sc.render.film_transparent = False

def camera(name, loc, target=None, rot=None, ortho=None, lens=45):
    cd = bpy.data.cameras.new(name)
    if ortho: cd.type = "ORTHO"; cd.ortho_scale = ortho
    else: cd.lens = lens
    o = bpy.data.objects.new(name, cd); sc.collection.objects.link(o); o.location = loc
    if rot: o.rotation_euler = [math.radians(a) for a in rot]
    if target:
        t = bpy.data.objects.new(name + " target", None); sc.collection.objects.link(t); t.location = target
        c = o.constraints.new("TRACK_TO"); c.target = t
    return o

def show(names_hidden):
    for n, c in COLS.items():
        hide = n in names_hidden
        for o in c.all_objects: o.hide_render = hide

def render(cam, fname, res, hidden=()):
    show(hidden)
    sc.camera = cam; sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.filepath = os.path.join(HERE, fname)
    bpy.ops.render.render(write_still=True)

c1 = camera("Cam room 3-4 view", (2.9, -3.4, 1.55), target=(-0.1, 0.5, 0.55), lens=32)
c2 = camera("Cam front (to scale)", (0, -5, 0.66), rot=(90, 0, 0), ortho=1.55)
c3 = camera("Cam side (to scale)", (5, OFF, 0.66), rot=(90, 0, 90), ortho=1.55)
c4 = camera("Cam close 3-4", (1.3, -1.9, 1.15), target=(0, 0, 0.62), lens=40)

render(c1, "homie_room.png", (1600, 1000))
render(c2, "homie_front.png", (1000, 1100), hidden=("Props", "Room", "Person"))
render(c3, "homie_side.png", (1000, 1100), hidden=("Props", "Room", "Ruler", "Person"))
render(c4, "homie_close.png", (1100, 1200), hidden=("Ruler", "Person"))
show(())
sc.camera = c1
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "homie_design.blend"))
print("DONE")
