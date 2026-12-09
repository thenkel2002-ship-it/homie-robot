"""build_v2.py - Homie v2 for the function viewer: moving joints, internal parts, 2 people for scale.
Run:  D:\\Blender\\blender-5.3.0-windows-x64\\blender.exe -b -P build_v2.py
Writes viewer/homie.glb (robot + ruler) and viewer/people.glb, and homie_v2.blend.
Robot front faces -Y. Rest pose: arms down, head straight (the viewer animates the joints).
Node names are used by the viewer: keep them free of spaces, dots and colons.
"""
import bpy, bmesh, math, os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "viewer")
IN = 0.0254

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.unit_settings.system = "IMPERIAL"

MATS = {}
def mat(name, rgb, emit=0.0, rough=0.55, metal=0.0):
    if name not in MATS:
        m = bpy.data.materials.new(name); m.diffuse_color = (*rgb, 1.0); m.use_nodes = True
        p = m.node_tree.nodes.get("Principled BSDF")
        p.inputs["Base Color"].default_value = (*rgb, 1.0)
        p.inputs["Roughness"].default_value = rough
        p.inputs["Metallic"].default_value = metal
        if emit:
            p.inputs["Emission Color"].default_value = (*rgb, 1.0)
            p.inputs["Emission Strength"].default_value = emit
        MATS[name] = m
    return MATS[name]

WHITE = mat("shell_white", (0.86, 0.87, 0.88), rough=0.35)
GREY = mat("joint_grey", (0.32, 0.34, 0.37), rough=0.45, metal=0.3)
DARK = mat("roomba_black", (0.03, 0.03, 0.035), rough=0.35)
SCREEN = mat("screen_black", (0.005, 0.005, 0.008), rough=0.08)
CYAN = mat("accent_cyan", (0.0, 0.75, 0.85), emit=2.0)
RED = mat("stop_red", (0.8, 0.04, 0.03), rough=0.3)
PCB = mat("pcb_green", (0.05, 0.35, 0.12), rough=0.5)
PCBB = mat("pcb_blue", (0.05, 0.15, 0.5), rough=0.5)
SERVO = mat("servo_blue", (0.08, 0.18, 0.55), rough=0.4)
METAL = mat("metal", (0.7, 0.7, 0.72), rough=0.3, metal=0.9)
COPPER = mat("wire_bundle", (0.75, 0.25, 0.1), rough=0.5)
FANM = mat("fan_black", (0.06, 0.06, 0.07), rough=0.6)
BATT = mat("battery_grey", (0.18, 0.18, 0.2), rough=0.5)
OPT = mat("optional_orange", (1.0, 0.55, 0.1), rough=0.5)
TYRE = mat("tyre", (0.02, 0.02, 0.02), rough=0.8)
HUB = mat("hub_green", (0.2, 0.75, 0.3), rough=0.5)
TEXT = mat("label", (0.08, 0.08, 0.10))
RULE = mat("ruler_yellow", (0.95, 0.78, 0.05))
P1 = mat("person_blue", (0.55, 0.6, 0.7), rough=0.7)
P2 = mat("person_warm", (0.72, 0.62, 0.55), rough=0.7)

def link(o):
    for c in o.users_collection: c.objects.unlink(o)
    sc.collection.objects.link(o)
    return o

def finish(o, name, m, parent, bevel=0.0, smooth=False):
    o.name = name; link(o)
    if m: o.data.materials.append(m)
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL"); b.width = bevel; b.segments = 4
    if smooth: bpy.ops.object.shade_smooth()
    if parent is not None: set_parent(o, parent)
    return o

def set_parent(o, parent):
    # parents never rotate at rest, so keeping world position = subtract the parent's world location
    wp = world_loc(parent)
    o.parent = parent
    o.location = (o.location[0] - wp[0], o.location[1] - wp[1], o.location[2] - wp[2])

def world_loc(o):
    x = y = z = 0.0
    while o is not None:
        x += o.location[0]; y += o.location[1]; z += o.location[2]; o = o.parent
    return (x, y, z)

def empty(name, loc, parent):
    e = bpy.data.objects.new(name, None); sc.collection.objects.link(e); e.location = loc
    if parent is not None: set_parent(e, parent)
    return e

def box(name, size, loc, m, parent, bevel=0.0, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.scale = size; bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, name, m, parent, bevel)

def cyl(name, r, h, loc, m, parent, rot=(0, 0, 0), verts=48, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=verts)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, location=loc, rotation=rot, vertices=verts)
    return finish(bpy.context.object, name, m, parent, smooth=True)

def sphere(name, r, loc, m, parent, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=24, ring_count=12)
    o = bpy.context.object; o.scale = scale; bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, name, m, parent, smooth=True)

def torus(name, R_, r, loc, m, parent, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=R_, minor_radius=r, location=loc, rotation=rot,
                                     major_segments=40, minor_segments=10)
    return finish(bpy.context.object, name, m, parent, smooth=True)

def arc_band(name, r_in, r_out, z0, z1, a0, a1, m, parent):
    """band (part of a ring) between angles a0..a1 (degrees, 0 = +X, CCW)"""
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    prof = [bm.verts.new((r_in, 0, z0)), bm.verts.new((r_out, 0, z0)), bm.verts.new((r_out, 0, z1)), bm.verts.new((r_in, 0, z1))]
    f = bm.faces.new(prof)
    bmesh.ops.rotate(bm, verts=prof, cent=(0, 0, 0), matrix=__import__("mathutils").Matrix.Rotation(math.radians(a0), 3, "Z"))
    bmesh.ops.spin(bm, geom=prof + [f] + list(f.edges), cent=(0, 0, 0), axis=(0, 0, 1),
                   angle=math.radians(a1 - a0), steps=48, use_duplicate=False)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); o.data.materials.append(m)
    for p in me.polygons: p.use_smooth = True
    if parent is not None: set_parent(o, parent)
    return o

def label(text, loc, size, m, parent, align="CENTER"):
    bpy.ops.object.text_add(location=loc, rotation=(math.radians(90), 0, 0))
    o = bpy.context.object; o.data.body = text; o.data.size = size; o.data.align_x = align; o.data.extrude = 0.001
    o.name = "label_" + text.replace(" ", "_").replace("(", "").replace(")", ""); link(o); o.data.materials.append(m)
    bpy.ops.object.select_all(action="DESELECT"); bpy.context.view_layer.objects.active = o; o.select_set(True)
    bpy.ops.object.convert(target="MESH")
    if parent is not None: set_parent(o, parent)
    return o

FWD = -1.0
OFF = FWD * 1.0 * IN   # body 1 in forward of the Roomba centre (balance rule)

# ================================================================== ROBOT
root = empty("homie", (0, 0, 0), None)

# ---- Roomba 960 base (13.8 in round, 3.5 in tall)
cyl("shell_roomba_body", 0.172, 0.082, (0, 0, 0.047), DARK, root)
arc_band("roomba_bumper", 0.166, 0.177, 0.012, 0.082, 180, 360, DARK, root)   # front half (-Y) moves
cyl("roomba_top_trim", 0.165, 0.006, (0, 0, 0.091), DARK, root)
cyl("ir_receiver_puck", 0.012, 0.012, (0, FWD * 0.158, 0.1), DARK, root)
box("clean_button", (0.03, 0.03, 0.004), (0, FWD * 0.11, 0.095), GREY, root, bevel=0.004)
for s, nm in ((1, "L"), (-1, "R")):
    w = empty(f"wheel_{nm}", (s * 0.117, 0.0, 0.036), root)
    cyl(f"wheel_{nm}_tyre", 0.036, 0.022, (s * 0.117, 0, 0.036), TYRE, w, rot=(0, math.radians(90), 0), verts=32)
    box(f"wheel_{nm}_spoke", (0.024, 0.05, 0.012), (s * 0.117 + s * 0.006, 0, 0.036), HUB, w)
sphere("front_caster", 0.012, (0, FWD * 0.14, 0.012), GREY, root)
for i, a in enumerate((-60, -25, 25, 60)):   # Roomba's 4 cliff sensors (under the bumper)
    r = math.radians(270 + a)
    box(f"cliff_sensor_{i}", (0.015, 0.015, 0.004), (0.15 * math.cos(r), 0.15 * math.sin(r), 0.004), CYAN, root)
for s, nm in ((1, "L"), (-1, "R")):   # downward laser floor sensors (VL53L1X) on the bumper top
    box(f"floor_laser_{nm}", (0.02, 0.014, 0.012), (s * 0.09, FWD * 0.15, 0.1), PCBB, root)
box("int_roomba_battery", (0.13, 0.06, 0.04), (0, FWD * 0.065, 0.028), BATT, root, bevel=0.004)
box("int_small_pi", (0.085, 0.056, 0.022), (0.02, 0.125, 0.055), PCB, root, bevel=0.002)   # in the gutted bin
box("int_bin_box", (0.27, 0.07, 0.06), (0, 0.13, 0.05), mat("bin_clear", (0.3, 0.3, 0.32), rough=0.6), root)
cyl("int_usb_cable", 0.003, 0.06, (0.1, 0.1, 0.07), mat("cable_black", (0.02, 0.02, 0.02)), root, rot=(0, math.radians(70), 0), verts=8)

# ---- base plate floating 3/4 in above, on printed standoffs
cyl("shell_base_plate", 0.152, 0.008, (0, OFF, 0.111), GREY, root)
for i in range(6):
    a = math.radians(30 + i * 60)
    cyl(f"standoff_{i}", 0.006, 0.019, (0.12 * math.cos(a), 0.12 * math.sin(a) + OFF, 0.0975), GREY, root, verts=12)

# ---- cone body (4.5 to 23 in up)
z0, z1 = 0.115, 0.59
cyl("shell_cone", 0.145, z1 - z0, (0, OFF, (z0 + z1) / 2), WHITE, root, r2=0.09, verts=64)
for z in (0.235, 0.355, 0.475):
    rr = 0.145 + (0.09 - 0.145) * (z - z0) / (z1 - z0)
    torus(f"ring_seam_{int(z * 1000)}", rr + 0.001, 0.0025, (0, OFF, z), GREY, root)
cyl("fan_grille", 0.047, 0.004, (0, -FWD * 0.137 + OFF, 0.18), GREY, root, rot=(math.radians(-83.4), 0, 0))
box("rear_service_hatch", (0.11, 0.004, 0.07), (0.0, -FWD * 0.123 + OFF, 0.30), GREY, root, bevel=0.0015,
    rot=(math.radians(6.6), 0, 0))
# inside the bottom ring: front = power, back = fan
box("int_fan_92mm", (0.092, 0.025, 0.092), (0, 0.105 + OFF, 0.18), FANM, root, bevel=0.004)
box("int_kill_switch", (0.03, 0.025, 0.035), (-0.06, OFF - 0.1, 0.16), RED, root, bevel=0.003)
box("int_fused_tap", (0.05, 0.02, 0.03), (0.04, OFF - 0.105, 0.15), mat("fuse_holder", (0.1, 0.1, 0.1)), root, bevel=0.003)
box("int_buck_5v_5a", (0.065, 0.04, 0.02), (0.0, OFF - 0.07, 0.205), PCBB, root)
box("int_buck_6v_servo", (0.06, 0.035, 0.02), (0.0, OFF - 0.06, 0.245), PCBB, root)
box("int_buck_12v_fan", (0.04, 0.025, 0.015), (0.045, OFF - 0.055, 0.28), PCBB, root)
box("int_extra_battery_optional", (0.14, 0.05, 0.07), (0, OFF - 0.055, 0.34), OPT, root, bevel=0.004)
box("int_shelf_ring", (0.2, 0.2, 0.004), (0, OFF, 0.225), GREY, root)
cyl("int_wire_trunk", 0.012, 0.47, (0, OFF + 0.03, 0.36), COPPER, root, verts=12)

# ---- torso (23.4 to 37.6 in; 11.8 x 8.7 x 14.2 in)
tz = 0.775
box("shell_torso", (0.30, 0.22, 0.36), (0, OFF, tz), WHITE, root, bevel=0.03)
box("chest_speaker_grille", (0.17, 0.01, 0.17), (-0.03, OFF + FWD * 0.112, tz - 0.03), GREY, root, bevel=0.005)
box("chest_light", (0.15, 0.01, 0.012), (-0.03, OFF + FWD * 0.113, tz + 0.08), CYAN, root)
for s, nm in ((1, "L"), (-1, "R")):
    cyl(f"chest_laser_{nm}", 0.008, 0.006, (0.10 + s * 0.02, OFF + FWD * 0.113, tz + 0.12), PCBB, root,
        rot=(math.radians(90), 0, 0), verts=16)
cyl("estop_button", 0.022, 0.02, (0.08, OFF - FWD * 0.12, tz + 0.10), RED, root, rot=(math.radians(90), 0, 0))
box("top_vents", (0.16, 0.06, 0.006), (0, OFF, tz + 0.18), GREY, root)
cyl("int_speaker", 0.06, 0.04, (-0.03, OFF - 0.075, tz - 0.03), mat("speaker", (0.12, 0.12, 0.13)), root,
    rot=(math.radians(90), 0, 0))
box("int_big_pi", (0.085, 0.022, 0.056), (0.06, OFF + 0.06, tz + 0.03), PCB, root, bevel=0.002)
box("int_servo_board", (0.062, 0.02, 0.025), (-0.06, OFF + 0.06, tz - 0.06), PCBB, root)
box("int_amp", (0.03, 0.015, 0.025), (0.07, OFF + 0.06, tz - 0.08), PCB, root)
for s, nm in ((1, "L"), (-1, "R")):
    box(f"int_shoulder_servo_{nm}", (0.04, 0.055, 0.02), (s * 0.12, OFF, tz + 0.13), SERVO, root)
    box(f"int_elbow_servo_{nm}", (0.04, 0.02, 0.055), (s * 0.1, OFF + 0.04, tz + 0.08), SERVO, root)
box("int_head_servo", (0.04, 0.02, 0.055), (0, OFF, tz + 0.15), SERVO, root, rot=(math.radians(90), 0, 0))

# ---- arms (2 joints each: shoulder swings fwd/back, elbow bends). Rest pose straight down.
def arm(s, nm):
    sh = empty(f"shoulder_{nm}", (s * 0.178, OFF, tz + 0.13), root)
    cyl(f"shoulder_joint_{nm}", 0.035, 0.05, (s * 0.178, OFF, tz + 0.13), GREY, sh, rot=(0, math.radians(90), 0))
    box(f"upper_arm_{nm}", (0.05, 0.05, 0.17), (s * 0.19, OFF, tz + 0.03), WHITE, sh, bevel=0.015)
    cyl(f"int_pushrod_{nm}", 0.003, 0.17, (s * 0.19, OFF + 0.018, tz + 0.03), METAL, sh, verts=8)
    el = empty(f"elbow_{nm}", (s * 0.19, OFF, tz - 0.065), sh)
    cyl(f"elbow_joint_{nm}", 0.024, 0.055, (s * 0.19, OFF, tz - 0.065), GREY, el, rot=(0, math.radians(90), 0))
    box(f"forearm_{nm}", (0.045, 0.045, 0.15), (s * 0.19, OFF, tz - 0.155), WHITE, el, bevel=0.014)
    box(f"hand_{nm}", (0.05, 0.035, 0.06), (s * 0.19, OFF, tz - 0.26), WHITE, el, bevel=0.012)
arm(1, "L")
arm(-1, "R")

# ---- neck + head on a pan servo (37.6 to 48 in; head 10.6 x 7.9 x 7.5 in)
cyl("neck_bearing", 0.045, 0.012, (0, OFF, 0.961), GREY, root)
hp = empty("head_pan", (0, OFF, 0.967), root)
hz = 1.115
cyl("neck", 0.02, 0.05, (0, OFF, 0.985), GREY, hp)
box("shell_head", (0.27, 0.20, 0.19), (0, OFF, hz), WHITE, hp, bevel=0.035)
box("face_screen", (0.19, 0.008, 0.12), (0, OFF + FWD * 0.101, hz - 0.01), SCREEN, hp, bevel=0.004)
for s, nm in ((1, "L"), (-1, "R")):
    box(f"eye_{nm}", (0.03, 0.004, 0.045), (s * 0.045, OFF + FWD * 0.106, hz + 0.005), CYAN, hp, bevel=0.008)
box("mouth", (0.06, 0.004, 0.008), (0, OFF + FWD * 0.106, hz - 0.045), CYAN, hp)
cyl("camera", 0.008, 0.006, (0, OFF + FWD * 0.102, hz + 0.072), DARK, hp, rot=(math.radians(90), 0, 0), verts=16)
cyl("mic_array", 0.03, 0.006, (0, OFF, hz + 0.098), GREY, hp)
for s, nm in ((1, "L"), (-1, "R")):
    torus(f"ear_ring_{nm}", 0.03, 0.009, (s * 0.137, OFF, hz), CYAN, hp, rot=(0, math.radians(90), 0))
box("int_screen_board", (0.16, 0.012, 0.09), (0, OFF - 0.07, hz - 0.01), PCB, hp)

# ---- height ruler (separate root so it can be hidden)
ru = empty("ruler", (0, 0, 0), None)
rx = -0.42
box("ruler_bar", (0.025, 0.006, 1.3), (rx, FWD * 0.05, 0.65), RULE, ru)
for i in range(0, 9):
    z = i * 6 * IN
    box(f"tick_{i}", (0.06 if i % 2 == 0 else 0.035, 0.008, 0.004), (rx - 0.01, FWD * 0.054, z), TEXT, ru)
    if i % 2 == 0:
        label(f"{i // 2} ft", (rx - 0.05, FWD * 0.055, z - 0.015), 0.045, TEXT, ru, align="RIGHT")
label("4 ft (48 in)", (rx - 0.05, FWD * 0.055, 48 * IN + 0.03), 0.04, TEXT, ru, align="RIGHT")

# ================================================================== PEOPLE (simple mannequins, real heights)
def person(name, H, x, y, m):
    k = H / 1.778
    p = empty(name, (x, y, 0), None)
    for s in (-1, 1):
        cyl(f"{name}_thigh_{s}", 0.068 * k, 0.43 * k, (x + s * 0.09 * k, y, 0.52 * H - 0.215 * k), m, p, r2=0.055 * k, verts=20)
        cyl(f"{name}_calf_{s}", 0.052 * k, 0.43 * k, (x + s * 0.09 * k, y, 0.27 * H - 0.12 * k), m, p, r2=0.04 * k, verts=20)
        box(f"{name}_foot_{s}", (0.09 * k, 0.25 * k, 0.06 * k), (x + s * 0.09 * k, y - 0.05 * k, 0.03 * k), m, p, bevel=0.02 * k)
        cyl(f"{name}_upperarm_{s}", 0.045 * k, 0.3 * k, (x + s * 0.215 * k, y, 0.815 * H - 0.16 * k), m, p, r2=0.038 * k, verts=16)
        cyl(f"{name}_forearm_{s}", 0.037 * k, 0.27 * k, (x + s * 0.225 * k, y, 0.815 * H - 0.45 * k), m, p, r2=0.03 * k, verts=16)
        sphere(f"{name}_hand_{s}", 0.045 * k, (x + s * 0.228 * k, y, 0.815 * H - 0.62 * k), m, p, scale=(0.7, 0.9, 1.3))
        sphere(f"{name}_shoulder_{s}", 0.055 * k, (x + s * 0.2 * k, y, 0.815 * H), m, p)
    box(f"{name}_hips", (0.33 * k, 0.2 * k, 0.16 * k), (x, y, 0.53 * H), m, p, bevel=0.06 * k)
    t = cyl(f"{name}_chest", 0.15 * k, 0.5 * k, (x, y, 0.58 * H + 0.22 * k), m, p, r2=0.19 * k, verts=28)
    t.scale = (1, 0.62, 1)
    cyl(f"{name}_neck", 0.05 * k, 0.1 * k, (x, y, 0.85 * H + 0.03 * k), m, p, verts=16)
    sphere(f"{name}_head", 0.058 * H, (x, y, H - 0.065 * H), m, p, scale=(0.88, 0.98, 1.12))
    return p

person("person_5ft10", 70 * IN, -0.95, 0.05, P1)
person("person_5ft7", 67 * IN, 0.62, -0.05, P2)

# ================================================================== export
def export(roots, fname):
    bpy.ops.object.select_all(action="DESELECT")
    for r in roots:
        r.select_set(True)
        for c in r.children_recursive: c.select_set(True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, fname), export_format="GLB", use_selection=True,
                              export_apply=True, export_cameras=False, export_lights=False)

export([root, ru], "homie.glb")
export([bpy.data.objects["person_5ft10"], bpy.data.objects["person_5ft7"]], "people.glb")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "homie_v2.blend"))
print("BUILT_V2")
