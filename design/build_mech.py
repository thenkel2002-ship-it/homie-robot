"""build_mech.py - Homie as he will actually be built: true-size parts, real hardware, assembly steps.
Run:  D:\\Blender\\blender-5.3.0-windows-x64\\blender.exe -b -P build_mech.py
Writes viewer/mech.glb. Blender units = metres, Z up, robot front = -Y, robot's right = -X.
Every part carries glTF extras: step (assembly step), title, desc, ex (explode offset, Blender xyz).
Pivots (empties) the viewer rotates: sh_L/sh_R (X), el_L/el_R (X), horn_L/horn_R (X), pan (Z), tilt (X).
Rest pose: arms straight down, head level. Sizes from datasheets (DS3218, MG996R, 608/625 bearings,
Pi 3 B, PCA9685, Galaxy Tab E 8 SM-T377) and Thomas's Roomba 960 measurements.
"""
import bpy, bmesh, math, os
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "viewer")
MM = 0.001
IN = 0.0254
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

# ------------------------------------------------------------------ materials
MATS = {}
def mat(name, rgb, rough=0.5, metal=0.0, emit=0.0, alpha=1.0):
    if name in MATS: return MATS[name]
    m = bpy.data.materials.new(name); m.use_nodes = True; m.diffuse_color = (*rgb, alpha)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*rgb, 1); p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if emit: p.inputs["Emission Color"].default_value = (*rgb, 1); p.inputs["Emission Strength"].default_value = emit
    MATS[name] = m; return m

ROOMBA = mat("roomba_black", (0.035, 0.035, 0.04), 0.35)
ROOMBA_T = mat("roomba_deck", (0.12, 0.12, 0.13), 0.5)
TYRE = mat("tyre", (0.02, 0.02, 0.02), 0.85)
PETG = mat("petg_grey", (0.20, 0.22, 0.25), 0.45)          # structural prints
PETG2 = mat("petg_blue", (0.10, 0.30, 0.55), 0.45)         # second structural colour so pieces read apart
GUSSET = mat("petg_orange", (0.95, 0.45, 0.10), 0.45)
SKIN = mat("skin_white", (0.88, 0.89, 0.90), 0.35)         # PLA skins / head
STEEL = mat("steel", (0.72, 0.73, 0.75), 0.28, 0.95)
ZINC = mat("zinc", (0.80, 0.78, 0.65), 0.3, 0.9)
BRASS = mat("brass", (0.78, 0.6, 0.25), 0.3, 0.95)
ALU = mat("alu_horn", (0.55, 0.6, 0.68), 0.25, 0.9)
NYLON = mat("nylon_blue", (0.15, 0.3, 0.8), 0.5)
SERVO_D = mat("servo_black", (0.05, 0.05, 0.055), 0.4)
SERVO_B = mat("servo_blue", (0.08, 0.2, 0.62), 0.4)
PCBG = mat("pcb_green", (0.06, 0.38, 0.14), 0.5)
PCBB = mat("pcb_blue", (0.05, 0.16, 0.5), 0.5)
PCBP = mat("pcb_purple", (0.3, 0.1, 0.45), 0.5)
CHIP = mat("chip_black", (0.03, 0.03, 0.03), 0.3)
SCREEN = mat("screen", (0.01, 0.01, 0.015), 0.05)
FACE = mat("face_cyan", (0.0, 0.8, 0.9), 0.3, 0, 2.5)
RED = mat("red", (0.85, 0.05, 0.04), 0.35)
YEL = mat("yellow", (0.95, 0.75, 0.05), 0.4)
W_BLACK = mat("wire_black", (0.02, 0.02, 0.02), 0.6)
W_RED = mat("wire_red", (0.75, 0.05, 0.03), 0.5)
W_BLUE = mat("wire_blue", (0.1, 0.25, 0.85), 0.5)
W_SERVO = mat("wire_servo", (0.55, 0.35, 0.15), 0.5)
LOOM = mat("loom_black", (0.06, 0.06, 0.07), 0.7)
FAN = mat("fan_black", (0.07, 0.07, 0.08), 0.6)
BATT = mat("battery_orange", (1.0, 0.55, 0.1), 0.5)
LENS = mat("lens", (0.02, 0.02, 0.05), 0.05, 0.5)

# ------------------------------------------------------------------ primitive helpers (all baked to world-zero origin)
def _bake(o, m, bevel=0.0, seg=3):
    bpy.ops.object.select_all(action="DESELECT"); bpy.context.view_layer.objects.active = o; o.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if bevel:
        b = o.modifiers.new("bv", "BEVEL"); b.width = bevel; b.segments = seg; b.limit_method = "ANGLE"
        bpy.ops.object.modifier_apply(modifier="bv")
    o.data.materials.clear(); o.data.materials.append(m)
    return o

def B(size, loc, m, bevel=0.0, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.scale = size
    return _bake(o, m, bevel)

def C(r, h, loc, m, rot=(0, 0, 0), verts=32, r2=None, smooth=True):
    if r2 is None: bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=verts)
    else: bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, location=loc, rotation=rot, vertices=verts)
    o = _bake(bpy.context.object, m)
    if smooth:
        for p in o.data.polygons: p.use_smooth = True
    return o

def S(r, loc, m, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=20, ring_count=10)
    o = bpy.context.object; o.scale = scale; o = _bake(o, m)
    for p in o.data.polygons: p.use_smooth = True
    return o

def T(R_, r, loc, m, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=R_, minor_radius=r, location=loc, rotation=rot, major_segments=36, minor_segments=8)
    o = _bake(bpy.context.object, m)
    for p in o.data.polygons: p.use_smooth = True
    return o

def LATHE(profile, m, a0=0.0, a1=360.0, steps=64, cx=0.0, cy=0.0):
    """revolve a closed (r, z) profile around the Z axis through (cx, cy); a0..a1 in degrees (0 = +X, CCW)"""
    me = bpy.data.meshes.new("lathe"); bm = bmesh.new()
    vs = [bm.verts.new((r, 0, z)) for r, z in profile]
    f = bm.faces.new(vs)
    bmesh.ops.rotate(bm, verts=vs, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(a0), 3, "Z"))
    full = abs(a1 - a0) >= 359.9
    res = bmesh.ops.spin(bm, geom=vs + [f] + list(f.edges), cent=(0, 0, 0), axis=(0, 0, 1),
                         angle=math.radians(a1 - a0), steps=steps, use_duplicate=False)
    if full: bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new("lathe", me); sc.collection.objects.link(o); o.location = (cx, cy, 0)
    for p in me.polygons: p.use_smooth = True
    return _bake(o, m)

def POLY(pts2d, z0, z1, m, plane="XY"):
    """extrude a 2D polygon. plane XY: pts are (x, y), extruded z0..z1 along Z. plane YZ: pts are (y, z), extruded x=z0..z1."""
    me = bpy.data.meshes.new("poly"); bm = bmesh.new()
    def P(a, b, c):
        return (a, b, c) if plane == "XY" else (c, a, b)
    bot = [bm.verts.new(P(a, b, z0)) for a, b in pts2d]
    top = [bm.verts.new(P(a, b, z1)) for a, b in pts2d]
    bm.faces.new(bot[::-1]); bm.faces.new(top)
    n = len(pts2d)
    for i in range(n):
        j = (i + 1) % n; bm.faces.new((bot[i], bot[j], top[j], top[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me); bm.free()
    o = bpy.data.objects.new("poly", me); sc.collection.objects.link(o)
    return _bake(o, m)

def WIRE(pts, r, m):
    cu = bpy.data.curves.new("w", "CURVE"); cu.dimensions = "3D"; cu.bevel_depth = r; cu.bevel_resolution = 2
    sp = cu.splines.new("NURBS"); sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts): sp.points[i].co = (*p, 1)
    sp.use_endpoint_u = True; sp.order_u = min(4, len(pts))
    o = bpy.data.objects.new("w", cu); sc.collection.objects.link(o)
    bpy.ops.object.select_all(action="DESELECT"); bpy.context.view_layer.objects.active = o; o.select_set(True)
    bpy.ops.object.convert(target="MESH")
    o = bpy.context.object
    for p in o.data.polygons: p.use_smooth = True
    return _bake(o, m)

def CUT(o, cutter):
    bm_ = o.modifiers.new("cut", "BOOLEAN"); bm_.operation = "DIFFERENCE"; bm_.object = cutter; bm_.solver = "EXACT"
    bpy.ops.object.select_all(action="DESELECT"); bpy.context.view_layer.objects.active = o; o.select_set(True)
    bpy.ops.object.modifier_apply(modifier="cut")
    bpy.data.objects.remove(cutter, do_unlink=True)
    return o

# ------------------------------------------------------------------ part registry
def world_loc(o):
    v = Vector((0, 0, 0))
    while o is not None: v += o.location; o = o.parent
    return v

def EMPTY(name, loc, parent=None):
    e = bpy.data.objects.new(name, None); sc.collection.objects.link(e); e.location = loc
    if parent is not None:
        e.location = Vector(loc) - world_loc(parent); e.parent = parent
    return e

NAMES = set()
def PART(name, prims, step, title, desc, ex=(0, 0, 0), parent=None, label=False):
    """join primitives into one named object (origin stays at world zero, then re-parented without moving)"""
    prims = [p for p in prims if p is not None]
    bpy.ops.object.select_all(action="DESELECT")
    for p in prims: p.select_set(True)
    bpy.context.view_layer.objects.active = prims[0]
    if len(prims) > 1: bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    base = name; k = 2
    while name in NAMES: name = f"{base}_{k}"; k += 1
    NAMES.add(name); o.name = name; o.data.name = name
    lift = LIFT.get(step, 0.0)
    o["step"] = step; o["title"] = title; o["desc"] = desc
    o["ex"] = [ex[0], ex[1], ex[2] + lift]
    if label: o["label"] = 1
    if parent is not None:
        wp = world_loc(parent)
        o.parent = parent; o.location = -wp   # mesh is in world coords, so offset by the parent's world position
    return o

# exploded view: each assembly step also rises as a block so the stack spreads out
LIFT = {1: 0.0, 2: 0.10, 3: 0.16, 4: 0.26, 5: 0.36, 6: 0.50, 7: 0.56, 8: 0.62, 9: 0.72, 10: 0.84, 11: 0.0}

def fmt_in(m):
    return f"{m / IN:.2f}".rstrip("0").rstrip(".") + " in"

# ------------------------------------------------------------------ hardware builders (local, then placed)
def bolt(p, d, L, axis="-Z", head=True, m=STEEL):
    """socket-cap bolt, head at p, shank going along axis"""
    ax = {"-Z": (0, 0, -1), "+Z": (0, 0, 1), "+X": (1, 0, 0), "-X": (-1, 0, 0), "+Y": (0, 1, 0), "-Y": (0, -1, 0)}[axis]
    rot = {"-Z": (0, 0, 0), "+Z": (0, 0, 0), "+X": (0, math.pi / 2, 0), "-X": (0, math.pi / 2, 0),
           "+Y": (math.pi / 2, 0, 0), "-Y": (math.pi / 2, 0, 0)}[axis]
    hd = 0.8 * d * 1.0
    out = []
    if head: out.append(C(0.8 * d, hd, (p[0] - ax[0] * hd / 2, p[1] - ax[1] * hd / 2, p[2] - ax[2] * hd / 2), m, rot, 16))
    out.append(C(d / 2, L, (p[0] + ax[0] * L / 2, p[1] + ax[1] * L / 2, p[2] + ax[2] * L / 2), m, rot, 12))
    return out

def nylock(p, d, axis="Z"):
    rot = {"Z": (0, 0, 0), "X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0)}[axis]
    return [C(0.9 * d, 0.8 * d, p, ZINC, rot, 6, smooth=False),
            C(0.75 * d, 0.35 * d, (p[0], p[1], p[2] - 0.55 * d) if axis == "Z" else p, NYLON, rot, 16)]

def washer(p, d, axis="Z"):
    rot = {"Z": (0, 0, 0), "X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0)}[axis]
    return [C(1.0 * d, 0.0016, p, ZINC, rot, 20)]

def bearing(p, od, idd, w, axis="X"):
    rot = {"Z": (0, 0, 0), "X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0)}[axis]
    out = LATHE([(idd / 2, -w / 2), (od / 2, -w / 2), (od / 2, w / 2), (idd / 2, w / 2)], STEEL, steps=40)
    out.rotation_euler = rot; out.location = p
    out = _bake(out, STEEL)
    shield = LATHE([(idd / 2 + 0.0015, -w / 2 - 0.0002), (od / 2 - 0.0012, -w / 2 - 0.0002), (od / 2 - 0.0012, w / 2 + 0.0002),
                    (idd / 2 + 0.0015, w / 2 + 0.0002)], mat("bearing_shield", (0.12, 0.12, 0.14), 0.4), steps=40)
    shield.rotation_euler = rot; shield.location = p
    return [out, _bake(shield, MATS["bearing_shield"])]

def servo_prims(kind):
    """servo in local coords: output shaft at origin pointing +Z, body below. Returns prims + size note."""
    if kind == "DS3218":
        L, W, H, fl, flz, off, col = 0.040, 0.020, 0.0405, 0.0545, -0.0115, 0.010, SERVO_D
    else:  # MG996R
        L, W, H, fl, flz, off, col = 0.0407, 0.0197, 0.0429, 0.054, -0.0125, 0.0098, SERVO_B
    top = -0.004
    p = [B((L, W, H), (off, 0, top - H / 2), col, bevel=0.0012),
         B((fl, W, 0.0025), (off, 0, top + flz), col, bevel=0.0006),
         C(0.0065, 0.004, (0, 0, -0.002), col, verts=24),
         C(0.0029, 0.004, (0, 0, 0.0005), BRASS, verts=20)]
    for sx in (-1, 1):   # 4 flange holes look
        for sy in (-1, 1):
            p.append(C(0.0016, 0.0027, (off + sx * (fl / 2 - 0.004), sy * 0.005, top + flz), CHIP, verts=8))
    p.append(B((0.012, 0.0015, 0.004), (off + L / 2 - 0.006, W / 2 + 0.0007, top - H + 0.006), CHIP))   # cable exit
    return p

def place(prims, rot, loc):
    """rotate then move a list of local prims (rot = Euler XYZ radians)"""
    M = Matrix.Translation(loc) @ __import__("mathutils").Euler(rot, "XYZ").to_matrix().to_4x4()
    for o in prims:
        o.data.transform(M)
    return prims

def disc_horn(r=0.0125, t=0.003):
    return [C(r, t, (0, 0, t / 2), ALU, verts=32), C(0.004, 0.005, (0, 0, t + 0.0025), ALU, verts=16)]

def arm_horn(L=0.016, t=0.0025):
    """single-arm horn, shaft along +Z, arm pointing -Y"""
    return [C(0.006, t, (0, 0, t / 2), ALU, verts=24), B((0.0075, L, t), (0, -L / 2, t / 2), ALU, bevel=0.0008),
            C(0.0037, t, (0, -L, t / 2), ALU, verts=16)]

# elbow linkage: servo arm and elbow lever are the same length and stay parallel (a parallelogram), so the elbow copies
# the servo 1:1. At rest both point forward and down 60 degrees; over the 0-135 degree bend they never line up with
# the pushrod (that would jam), they swing from -60 to +75.
CRANK = 0.016
A0 = math.radians(60)                       # rotation about +X applied to a crank that points -Y
CRANK_D = Vector((0, -math.cos(A0), -math.sin(A0)))

def board(size, loc, m, chips=()):
    out = [B(size, loc, m, bevel=0.0005)]
    for (cx, cy, sx, sy, h, cm) in chips:
        out.append(B((sx, sy, h), (loc[0] + cx, loc[1] + cy, loc[2] + size[2] / 2 + h / 2), cm, bevel=0.0003))
    return out

# =================================================================== STEP 1: Roomba 960 (top cover off)
RR, RH = 0.175, 0.0915
OFF = -1.0 * IN                     # cone centre 1 in forward of the Roomba centre
DZ0, DT = RH, 0.008                 # printed deck sits on the rim, 5/16 in thick
DZ1 = DZ0 + DT

root = EMPTY("homie_mech", (0, 0, 0))
PART("roomba_body", [C(RR, RH - 0.012, (0, 0, (RH - 0.012) / 2 + 0.012), ROOMBA, verts=96),
                     C(RR - 0.012, 0.003, (0, 0, RH - 0.0015), ROOMBA_T, verts=96)], 1,
     "Roomba 960 (top cover off)", "13.8 in across, 3.6 in tall. Drive wheels, cliff sensors and battery stay. "
     "Top cover removed: the printed deck copies its shape and uses its screw holes.", parent=root, label=True)
PART("roomba_bumper", [LATHE([(0.17, 0.014), (0.1765, 0.014), (0.1765, RH - 0.004), (0.17, RH - 0.004)], ROOMBA, 190, 350, 48)], 1,
     "Bumper (front half)", "Moves back on a bump. Nothing printed may touch it: the deck stays inside its top lip.", parent=root)
for s, nm in ((1, "L"), (-1, "R")):
    PART(f"roomba_wheel_{nm}", [C(0.036, 0.022, (s * 0.117, 0, 0.036), TYRE, (0, math.pi / 2, 0), 32),
                                C(0.02, 0.024, (s * 0.117, 0, 0.036), PETG, (0, math.pi / 2, 0), 24)], 1,
         "Drive wheel", "2.8 in wheel on a spring arm. Wheel-drop switch stops the robot if lifted.", parent=root)
PART("roomba_nav_camera", [B((0.07, 0.06, 0.004), (0, 0.0, RH + 0.0005), mat("cam_recess", (0.02, 0.02, 0.025), 0.2)),
                           C(0.008, 0.003, (0, 0.0, RH + 0.002), LENS)], 1,
     "Roomba's own nav camera", "Looks straight up. Not used. Leave an air gap above it and never press on the ribbon.", parent=root)
PART("roomba_clean_button", [C(0.016, 0.004, (0, -0.105, RH + 0.002), mat("clean_grey", (0.4, 0.4, 0.42), 0.3), verts=32),
                             T(0.0175, 0.0012, (0, -0.105, RH + 0.003), FACE)], 1,
     "Clean button", "Wakes the Roomba. Reached through the front service door in ring 1.", parent=root)
PART("roomba_usb_port", [B((0.012, 0.008, 0.006), (-0.118, 0.118, RH + 0.001), STEEL),
                         B((0.012, 0.008, 0.022), (-0.118, 0.118, RH + 0.016), W_BLACK, bevel=0.002)], 1,
     "Roomba micro-USB + right-angle plug", "Rear right of the rim. Right-angle micro-USB DATA cable runs up to the Pi. "
     "A notch in deck piece 2 clears it.", parent=root, label=True)
PART("roomba_bin", [B((0.24, 0.07, 0.055), (0, 0.13, 0.045), mat("bin_grey", (0.15, 0.15, 0.17), 0.5), bevel=0.006),
                    B((0.06, 0.012, 0.012), (0, 0.168, 0.07), ROOMBA, bevel=0.003)], 1,
     "Dust bin (gutted)", "Stays in and still pops out the back. The deck leaves room for its handle.", parent=root)
for i, a in enumerate((-60, -25, 25, 60)):
    r_ = math.radians(270 + a)
    PART(f"roomba_cliff_{i}", [B((0.016, 0.016, 0.004), (0.15 * math.cos(r_), 0.15 * math.sin(r_), 0.003), mat("ir", (0.25, 0.1, 0.1)))], 1,
         "Cliff sensor", "Infrared, under the bumper. Keep tape and weights away from all 4.", parent=root)

# =================================================================== STEP 2: printed deck (copy of the top cover)
deck_pieces = [(0, 90), (90, 180), (180, 270), (270, 360)]
deck_names = ["rear left", "rear right", "front right", "front left"]
for i, (a0, a1) in enumerate(deck_pieces):
    prof = [(0.035, DZ0), (0.168, DZ0), (0.168, DZ1), (0.035, DZ1)]
    pr = [LATHE(prof, PETG if i % 2 == 0 else PETG2, a0 + 0.4, a1 - 0.4, 24)]
    rear = 0 <= a0 < 180
    if rear:   # rear flange drops over the outer rim where the bolts go
        pr.append(LATHE([(0.160, DZ0 - 0.010), (0.170, DZ0 - 0.010), (0.170, DZ0), (0.160, DZ0)], PETG if i % 2 == 0 else PETG2,
                        a0 + 0.4, a1 - 0.4, 24))
    mid = math.radians((a0 + a1) / 2)
    PART(f"deck_piece_{i + 1}", pr, 2, f"Printed deck, piece {i + 1} of 4 ({deck_names[i]})",
         "PETG or ASA, 5 walls, 40-50% infill, 5/16 in thick. Copies the top cover: same screw holes, clips and openings. "
         "The 4 pieces lock with lap joints and bolts.", ex=(0.07 * math.cos(mid), 0.07 * math.sin(mid), 0.0), parent=root,
         label=(i == 0))
# notch cover / service hatch over the USB plug
PART("deck_usb_hatch", [B((0.04, 0.034, 0.004), (-0.118, 0.118, DZ1 + 0.002), SKIN, bevel=0.001)], 2,
     "USB hatch", "Small snap-on lid over the USB plug notch, so the cable can be swapped without taking anything apart.",
     ex=(-0.02, 0.02, 0.06), parent=root)
# rear flange through-bolts with washers and nylock nuts (back half only: the bumper lip covers the front)
bolts, nuts = [], []
for k in range(14):
    a = math.radians(14 + k * (152 / 13))
    x, y = 0.164 * math.cos(a), 0.164 * math.sin(a)
    bolts += bolt((x, y, DZ1 + 0.003), 0.004, 0.024) + washer((x, y, DZ1 + 0.0008), 0.0045)
    nuts += washer((x, y, DZ0 - 0.016), 0.0045) + nylock((x, y, DZ0 - 0.0195), 0.004)
PART("deck_rear_bolts", bolts, 2, "14 x M4 bolts, 1 in long, with washers",
     "Through the rear flange holes. Check first that a nut and a small wrench fit under the rim at each hole.",
     ex=(0, 0.03, 0.12), parent=root, label=True)
PART("deck_rear_nuts", nuts, 2, "14 x M4 nylock nuts + washers",
     "Under the rim. Nylon insert keeps them from shaking loose.", ex=(0, 0.03, -0.06), parent=root)
scr = []
for k in range(10):
    a = math.radians(18 + k * 36)
    x, y = 0.085 * math.cos(a), 0.085 * math.sin(a)
    scr += bolt((x, y, DZ1 + 0.002), 0.003, 0.016, m=ZINC)
PART("deck_inner_screws", scr, 2, "10 inner-deck screws (originals + 1/4 in)",
     "The Roomba's own cover screw holes. Only 1/4 in longer than the original screws, so nothing below gets hit.",
     ex=(0, 0, 0.16), parent=root)

# =================================================================== STEP 3: slide-in gussets
CZ0, CZ1, CR0, CR1 = DZ1, 0.59, 0.145, 0.09
def cone_r(z): return CR0 + (CR1 - CR0) * (z - CZ0) / (CZ1 - CZ0)
gus = []
for k in range(6):
    a = math.radians(30 + k * 60)
    ca, sa = math.cos(a), math.sin(a)
    # triangle in the (radial, z) plane: along the deck from r=0.085 to the wall, up the wall 2.6 in
    r_in, r_out, h = 0.085, cone_r(CZ0) - 0.004, 0.066
    pts = [(r_in, CZ0), (r_out, CZ0), (cone_r(CZ0 + h) - 0.004, CZ0 + h)]
    o = POLY(pts, -0.0025, 0.0025, GUSSET, plane="YZ")   # built in y=r, z ; x=thickness
    o.data.transform(Matrix.Translation((0, OFF, 0)) @ Matrix.Rotation(a - math.pi / 2, 4, "Z"))
    # rotate so local +Y (radial) points along angle a, centred on the cone axis
    gus.append(o)
    gus.append(B((0.009, 0.05, 0.004), (0.11 * ca, 0.11 * sa + OFF, DZ1 + 0.002), PETG, rot=(0, 0, a - math.pi / 2)))   # slot rail
PART("deck_gussets", gus, 3, "6 slide-in gussets",
     "Your idea: after the deck is screwed down, 6 printed ribs slide into slots in the deck and up into ring 1. "
     "They brace the deck to the cone, so a shove at the head can't flex the deck.", ex=(0, 0, 0.10), parent=root, label=True)

# =================================================================== STEP 4-5: cone rings
ring_z = [CZ0, 0.22, 0.34, 0.465, CZ1]
for i in range(4):
    z0, z1 = ring_z[i], ring_z[i + 1]
    t = 0.003
    prof = [(cone_r(z0) - t, z0), (cone_r(z0), z0), (cone_r(z1), z1), (cone_r(z1) - t, z1)]
    pr = [LATHE(prof, SKIN, 0, 360, 72, 0, OFF)]
    # flanges with screw bosses (top + bottom), and an alignment lip on top
    for zz, sgn in ((z0, 1), (z1, -1)):
        rr = cone_r(zz)
        pr.append(LATHE([(rr - 0.016, zz), (rr - 0.002, zz), (rr - 0.002, zz + sgn * 0.005), (rr - 0.016, zz + sgn * 0.005)]
                        if sgn > 0 else
                        [(rr - 0.016, zz - 0.005), (rr - 0.002, zz - 0.005), (rr - 0.002, zz), (rr - 0.016, zz)], PETG, 0, 360, 72, 0, OFF))
    lipr = cone_r(z1) - 0.004
    pr.append(LATHE([(lipr - 0.003, z1), (lipr, z1), (lipr, z1 + 0.005), (lipr - 0.003, z1 + 0.005)], PETG, 0, 360, 72, 0, OFF))
    # 6 internal vertical load ribs
    for k in range(6):
        a = math.radians(k * 60)
        pts = [(cone_r(z0) - 0.022, z0), (cone_r(z0) - 0.002, z0), (cone_r(z1) - 0.002, z1), (cone_r(z1) - 0.022, z1)]
        o = POLY(pts, -0.002, 0.002, PETG, plane="YZ")
        o.data.transform(Matrix.Translation((0, OFF, 0)) @ Matrix.Rotation(a - math.pi / 2, 4, "Z"))
        pr.append(o)
    step = 4 if i == 0 else 5
    PART(f"cone_ring_{i + 1}", pr, step, f"Cone ring {i + 1} of 4",
         f"Printed shell, {fmt_in(z1 - z0)} tall, {fmt_in(2 * cone_r(z0))} wide at the bottom. 6 inside ribs carry the load. "
         "Top lip snaps into the next ring to line it up; 6 M3 screws into brass heat-set inserts hold it.",
         ex=(0, 0, 0.05 * i), parent=root, label=(i == 0))
    sc_ = []
    for k in range(6):
        a = math.radians(30 + k * 60)
        rr = cone_r(z1) - 0.009
        sc_ += bolt((rr * math.cos(a), rr * math.sin(a) + OFF, z1 + 0.003), 0.003, 0.012) + \
               [C(0.0025, 0.005, (rr * math.cos(a), rr * math.sin(a) + OFF, z1 - 0.0075), BRASS, verts=12)]
    PART(f"cone_ring_{i + 1}_screws", sc_, step, "6 x M3 screws + brass inserts",
         "Inserts are melted into the printed flange with a soldering iron, so the screws never strip the plastic.",
         ex=(0, 0, 0.05 * i + 0.05), parent=root)

# ring 1 contents: fan (rear), front service door, power bay
fz = 0.165
fan = [B((0.092, 0.025, 0.092), (0, 0, 0), FAN, bevel=0.004), C(0.044, 0.026, (0, 0, 0), mat("fan_blade", (0.1, 0.1, 0.11), 0.4),
       (math.pi / 2, 0, 0), 7, smooth=False), C(0.018, 0.027, (0, 0, 0), FAN, (math.pi / 2, 0, 0), 24)]
place(fan, (math.radians(-6.4), 0, 0), (0, OFF + cone_r(fz) - 0.022, fz))
PART("ring1_fan", fan, 4, "92 mm fan (your Technidyne, 12 V)",
     "Pulls cool air in low at the back; it rises past the electronics and out the torso top vents. "
     "Runs off a small 12 V converter, switched on by the Pi only when warm.", ex=(0, 0.08, 0), parent=root)
grille = [T(r, 0.0012, (0, 0, 0), SKIN, (math.pi / 2, 0, 0)) for r in (0.015, 0.027, 0.039)] + \
         [B((0.09, 0.003, 0.003), (0, 0, 0), SKIN), B((0.003, 0.003, 0.09), (0, 0, 0), SKIN)]
place(grille, (math.radians(-6.4), 0, 0), (0, OFF + cone_r(fz) + 0.001, fz))
PART("ring1_fan_grille", grille, 4, "Fan grille", "Printed, snaps over the fan opening.", ex=(0, 0.12, 0), parent=root)
door = [LATHE([(cone_r(0.16) + 0.0005, 0.12), (cone_r(0.16) + 0.0035, 0.12), (cone_r(0.20) + 0.0035, 0.20), (cone_r(0.20) + 0.0005, 0.20)],
              SKIN, 245, 295, 16, 0, OFF)]
PART("ring1_front_door", door, 4, "Front service door",
     "Magnet-latched door low on the front, so you can reach the Roomba's Clean button and the kill switch.",
     ex=(0, -0.1, 0), parent=root, label=True)
# power bay on the deck (front half of ring 1)
pb = []
pb += [B((0.04, 0.03, 0.03), (-0.045, OFF - 0.075, DZ1 + 0.015), PETG, bevel=0.002),
       B((0.014, 0.008, 0.02), (-0.045, OFF - 0.092, DZ1 + 0.02), RED, bevel=0.002)]
PART("bay_kill_switch", pb, 4, "Kill switch (inline)",
     "Cuts power to everything you add (Pi, servos, fan, tablet). The Roomba keeps its own power and protections.",
     ex=(-0.03, -0.06, 0.03), parent=root, label=True)
PART("bay_fuse", [B((0.045, 0.016, 0.026), (0.03, OFF - 0.075, DZ1 + 0.013), CHIP, bevel=0.002),
                  B((0.012, 0.004, 0.016), (0.03, OFF - 0.075, DZ1 + 0.03), YEL, bevel=0.001)], 4,
     "Fused battery tap (your call, not decided)",
     "Where the power for the add-ons would come from, with a blade fuse right at the source. Undecided: your call as the electrician.",
     ex=(0.03, -0.06, 0.03), parent=root)
PART("bay_buck_12v_fan", board((0.035, 0.022, 0.0016), (0.06, OFF + 0.02, DZ1 + 0.004), PCBB,
                               ((0, 0, 0.012, 0.012, 0.007, CHIP),)), 4, "12 V converter for the fan",
     "Small step-down board: battery (14-16.8 V) to 12 V for the fan.", ex=(0.06, 0.02, 0.03), parent=root)
PART("bay_spare_battery", [B((0.13, 0.05, 0.065), (0, OFF - 0.02, 0.255), BATT, bevel=0.004)], 5,
     "Optional extra battery (later)", "Space kept low in ring 2 for a bigger battery if you go that way. Low = stable.",
     ex=(0, 0, 0.05), parent=root)
PART("ring2_shelf", [C(cone_r(0.22) - 0.02, 0.004, (0, OFF, 0.222), PETG, verts=48)], 5, "Ring 2 shelf",
     "Printed shelf that drops onto the ribs. Holds the optional battery low.", ex=(0, 0, 0.03), parent=root)
PART("wire_trunk", [C(0.0115, CZ1 - 0.13, (0.0, OFF + 0.055, (CZ1 + 0.13) / 2), LOOM, verts=16),
                    C(0.0135, 0.004, (0.0, OFF + 0.055, 0.15), PETG, verts=16),
                    C(0.0135, 0.004, (0.0, OFF + 0.055, 0.46), PETG, verts=16)], 5,
     "Wire trunk (3/4 in split loom)",
     "Carries power up and USB + floor-sensor wires down, through a hole in each shelf. Clipped to a rib.",
     ex=(0, 0.03, 0.08), parent=root, label=True)

# =================================================================== STEP 6: torso frame + electronics
TX, TY, TZ0, TZ1 = 0.150, 0.110, 0.590, 0.955
tf = [B((2 * TX, 2 * TY, 0.006), (0, OFF, TZ0 + 0.003), PETG, bevel=0.002),            # bottom plate
      B((2 * TX, 2 * TY, 0.006), (0, OFF, TZ1 - 0.003), PETG, bevel=0.002)]             # top plate
for s in (1, -1):
    w = B((0.004, 2 * TY, TZ1 - TZ0), (s * (TX - 0.002), OFF, (TZ0 + TZ1) / 2), PETG2, bevel=0.0015)   # side walls
    hole = C(0.011, 0.02, (s * (TX - 0.002), OFF, 0.905), PETG, (0, math.pi / 2, 0), 32)
    tf.append(CUT(w, hole))
    tf.append(C(0.016, 0.006, (s * (TX - 0.007), OFF, 0.905), PETG2, (0, math.pi / 2, 0), 32))   # bearing boss
tf.append(B((2 * TX - 0.008, 0.004, TZ1 - TZ0 - 0.012), (0, OFF + TY - 0.002, (TZ0 + TZ1) / 2), PETG, bevel=0.0015))  # back wall
for s in (1, -1):
    for yy in (-1, 1):
        tf.append(B((0.012, 0.012, TZ1 - TZ0 - 0.012), (s * (TX - 0.01), OFF + yy * (TY - 0.008), (TZ0 + TZ1) / 2), PETG, bevel=0.002))
vent = []
PART("torso_frame", tf, 6, "Torso frame",
     "Printed box: bottom plate bolts to the cone's top flange, top plate carries the neck, side walls hold the shoulder bearings, "
     "back wall carries the electronics. 11.8 x 8.7 x 14.4 in.", ex=(0, 0, 0), parent=root, label=True)
# electronics on the back wall (inside)
ey = OFF + TY - 0.012
def on_back(name, size, x, z, m, chips, title, desc, ex):
    pr = board((size[0], size[1], 0.0016), (0, 0, 0), m, chips)
    place(pr, (math.pi / 2, 0, 0), (x, ey, z))
    return PART(name, pr, 6, title, desc, ex=ex, parent=root)
on_back("pi3b", (0.085, 0.056), 0.06, 0.70, PCBG,
        ((0.0, 0.0, 0.014, 0.014, 0.0012, CHIP), (0.035, 0.012, 0.021, 0.016, 0.014, STEEL), (0.035, -0.012, 0.021, 0.016, 0.014, STEEL),
         (-0.03, 0.022, 0.05, 0.005, 0.0085, CHIP)),
        "Raspberry Pi 3 B (the driver Pi)",
        "Drives the Roomba over USB, reads the floor lasers, runs the safety stops and the 6 servos. Up here so the servo board, "
        "camera and power wiring stay short. 3.3 x 2.2 in.", (0.0, 0.08, 0.0))
on_back("servo_board", (0.062, 0.025), -0.06, 0.70, PCBP,
        ((0.0, 0.0, 0.012, 0.012, 0.0012, CHIP), (0.0, -0.008, 0.05, 0.006, 0.011, CHIP)),
        "PCA9685 servo board", "Makes the 6 servo signals so the Pi doesn't have to. 2 wires to the Pi (I2C). 2.4 x 1 in.",
        (0.0, 0.08, 0.0))
on_back("buck_5v", (0.065, 0.04), -0.06, 0.79, PCBB, ((0, 0, 0.02, 0.02, 0.012, CHIP), (0.02, 0.01, 0.012, 0.012, 0.01, CHIP)),
        "5 V 5 A converter", "Battery to 5 V for the Pi and the tablet.", (0.0, 0.08, 0.0))
on_back("buck_6v_servo", (0.06, 0.035), 0.06, 0.79, PCBB, ((0, 0, 0.02, 0.02, 0.012, CHIP),),
        "6 V converter for the servos (separate)",
        "Servos get their own 6 V supply so a servo surge can't reboot the Pi. Ground tied to the Pi's ground.", (0.0, 0.08, 0.0))
PART("estop", [C(0.02, 0.014, (0.08, OFF + TY + 0.007, 0.88), RED, (math.pi / 2, 0, 0), 32),
               C(0.024, 0.006, (0.08, OFF + TY + 0.003, 0.88), YEL, (math.pi / 2, 0, 0), 32)], 6,
     "Stop button (back)", "Tells the Pi to stop the wheels and freeze the arms. Not a power cut: the kill switch is.",
     ex=(0, 0.06, 0), parent=root)
for s in (1, -1):
    PART(f"torso_vents_{'L' if s > 0 else 'R'}", [B((0.06, 0.004, 0.002), (s * 0.06, OFF + 0.05 + k * 0.008, TZ1 + 0.001), CHIP) for k in range(5)],
         6, "Top vents", "Hot air from the fan rises out here.", parent=root)

# =================================================================== STEP 7: shoulders
SHZ = 0.905
for s, nm in ((1, "L"), (-1, "R")):
    # bearing in the side wall
    PART(f"shoulder_bearing_{nm}", bearing((s * (TX - 0.004), OFF, SHZ), 0.022, 0.008, 0.007, "X"), 7,
         "608 bearing (skateboard bearing)",
         "Pressed into the torso side wall. It carries the arm's weight, so the servo only has to turn it. 7/8 in across.",
         ex=(s * 0.08, 0, 0), parent=root, label=(s > 0))
    sv = servo_prims("DS3218")
    # shaft points outward (+X for L), body inside the torso; long side along Y
    place(sv, (0, s * math.pi / 2, 0 if s > 0 else 0), (s * 0.120, OFF, SHZ))
    if s < 0:
        pass
    PART(f"shoulder_servo_{nm}", sv, 7, "Shoulder servo DS3218 (20 kg-cm, metal gear)",
         "Bolted to a printed bracket on the torso top plate. 1.6 x 0.8 x 1.6 in. About $15-20.",
         ex=(-s * 0.06, 0, 0), parent=root, label=(s > 0))
    PART(f"shoulder_bracket_{nm}", [B((0.008, 0.06, 0.06), (s * 0.112, OFF, SHZ - 0.012), PETG, bevel=0.0015),
                                    B((0.045, 0.06, 0.006), (s * 0.095, OFF, TZ1 - 0.009), PETG, bevel=0.0015)], 7,
         "Servo bracket", "Printed L bracket. Holds the servo by its 4 flange screws, hangs from the top plate.",
         ex=(-s * 0.04, 0, 0.03), parent=root)

# moving parts: pivots
for s, nm in ((1, "L"), (-1, "R")):
    sh = EMPTY(f"sh_{nm}", (s * 0.12, OFF, SHZ), root)
    hub = [C(0.0125, 0.004, (s * 0.1255, OFF, SHZ), ALU, (0, math.pi / 2, 0), 32)]            # aluminium disc horn
    hub += [C(0.016, 0.006, (s * 0.1305, OFF, SHZ), PETG2, (0, math.pi / 2, 0), 32),          # coupler disc
            C(0.004, 0.03, (s * 0.148, OFF, SHZ), STEEL, (0, math.pi / 2, 0), 16),           # 8 mm stub goes through the bearing
            C(0.022, 0.006, (s * 0.162, OFF, SHZ), PETG2, (0, math.pi / 2, 0), 40)]           # outer flange to the arm
    for k in range(4):
        a = math.radians(45 + 90 * k)
        hub += bolt((s * 0.1655, OFF + 0.016 * math.cos(a), SHZ + 0.016 * math.sin(a)), 0.003, 0.01, "-X" if s > 0 else "+X")
    PART(f"shoulder_hub_{nm}", hub, 7, "Shoulder hub",
         "Printed hub: bolts to the servo's aluminium horn on the inside, an 8 mm steel pin runs through the bearing, "
         "and the arm bolts to the outer flange with 4 M3 screws.", ex=(s * 0.12, 0, 0), parent=sh)
    # ---------------- STEP 8: arm
    AX = s * 0.19
    ua = [B((0.05, 0.05, 0.185), (AX, OFF, SHZ - 0.07), SKIN, bevel=0.012)]
    PART(f"upper_arm_{nm}", ua, 8, "Upper arm shell",
         "Hollow print, 2 x 2 x 7.3 in, PLA or PETG. Elbow servo inside the top, pushrod inside the front.",
         ex=(s * 0.16, 0, 0), parent=sh, label=(s > 0))
    HZ_ = SHZ - 0.045
    HX = AX + s * 0.021                     # servo shaft tip (horn plane)
    ev = servo_prims("MG996R")
    place(ev, (0, s * math.pi / 2, 0), (HX, OFF, HZ_))
    PART(f"elbow_servo_{nm}", ev, 8, "Elbow servo MG996R",
         "Lives in the top of the upper arm, close to the shoulder, so there's no weight hanging out at the elbow. About $8.",
         ex=(s * 0.16, 0, 0.05), parent=sh, label=(s > 0))
    hp = EMPTY(f"horn_{nm}", (HX, OFF, HZ_), sh)
    hn = arm_horn(CRANK)
    place(hn, (0, s * math.pi / 2, 0), (0, 0, 0))
    for o in hn: o.data.transform(Matrix.Translation((HX, OFF, HZ_)) @ Matrix.Rotation(A0, 4, "X"))
    PART(f"elbow_horn_{nm}", hn, 8, "Servo arm (horn)", "Aluminium single arm, 5/8 in. The pushrod clips to its end.",
         ex=(s * 0.16, 0, 0.05), parent=hp)
    tipA = Vector((HX + s * 0.002, OFF, HZ_)) + CRANK * CRANK_D
    EMPTY(f"rod_a_{nm}", tuple(tipA), hp)
    # elbow
    EZ = SHZ - 0.17
    el = EMPTY(f"el_{nm}", (AX, OFF, EZ), sh)
    PART(f"elbow_bolt_{nm}", bolt((AX - s * 0.027, OFF, EZ), 0.005, 0.054, "+X" if s > 0 else "-X") + nylock((AX + s * 0.028, OFF, EZ), 0.005, "X") +
         bearing((AX - s * 0.021, OFF, EZ), 0.016, 0.005, 0.005, "X") + bearing((AX + s * 0.021, OFF, EZ), 0.016, 0.005, 0.005, "X"), 8,
         "Elbow pin: M5 bolt + 2 small bearings (625)", "Smooth, no wobble. Nylock nut on the end.", ex=(s * 0.16, 0, -0.03), parent=sh)
    fa = [B((0.045, 0.045, 0.15), (AX, OFF, EZ - 0.085), SKIN, bevel=0.012),
          B((0.05, 0.036, 0.065), (AX, OFF - 0.003, EZ - 0.19), SKIN, bevel=0.012)]
    PART(f"forearm_{nm}", fa, 8, "Forearm + hand", "Hollow print. Simple hand shape, no fingers. Light is the goal.",
         ex=(s * 0.16, 0, -0.08), parent=el, label=(s > 0))
    LX = HX + s * 0.002
    mid = Vector((LX, OFF, EZ)) + (CRANK / 2) * CRANK_D
    lev = [C(0.006, 0.004, (LX, OFF, EZ), PETG2, (0, math.pi / 2, 0), 20),
           B((0.004, CRANK, 0.008), tuple(mid), PETG2, bevel=0.001, rot=(A0, 0, 0))]
    PART(f"elbow_lever_{nm}", lev, 8, "Elbow lever", "Printed into the forearm. Same length as the servo arm, so the elbow copies the servo 1 to 1.",
         ex=(s * 0.16, 0, -0.08), parent=el)
    EMPTY(f"rod_b_{nm}", tuple(Vector((LX, OFF, EZ)) + CRANK * CRANK_D), el)
    rod = [C(0.001, 1.0, (0, 0, 0.5), STEEL, verts=8),
           S(0.0032, (0, 0, 0.0), CHIP), S(0.0032, (0, 0, 1.0), CHIP)]
    r_ = PART(f"pushrod_{nm}", rod, 8, "Pushrod (2 mm steel + ball links)",
              "Runs inside the upper arm from the servo arm to the elbow lever. The viewer moves it live as the elbow bends. About $5 a set.",
              ex=(s * 0.16, 0, 0.0), parent=root)
    r_["rod"] = nm

# =================================================================== STEP 9: neck (turn + tilt)
NZ0 = TZ1
PART("neck_lazy_susan", [B((0.10, 0.10, 0.003), (0, OFF, NZ0 + 0.0015), STEEL, bevel=0.002),
                         B((0.10, 0.10, 0.003), (0, OFF, NZ0 + 0.0075), STEEL, bevel=0.002),
                         T(0.042, 0.0025, (0, OFF, NZ0 + 0.0045), STEEL)], 9,
     "4 in lazy-susan bearing", "Carries the head's weight. The turn servo only turns it. About $5.", ex=(0, 0, 0.04), parent=root, label=True)
pv = servo_prims("MG996R")
place(pv, (0, 0, math.pi / 2), (0, OFF, NZ0 - 0.006))
PART("neck_turn_servo", pv, 9, "Head-turn servo MG996R", "Hangs under the torso top plate, shaft up through the middle of the lazy susan.",
     ex=(0, 0, -0.05), parent=root)
pan = EMPTY("pan", (0, OFF, NZ0 + 0.009), root)
TZA = 1.075
nk = [C(0.024, 0.036, (0, OFF, NZ0 + 0.027), PETG2, verts=32),
      B((0.17, 0.04, 0.006), (0, OFF, NZ0 + 0.048), PETG2, bevel=0.002)]
for s in (1, -1):
    nk.append(B((0.006, 0.03, TZA - NZ0 - 0.04), (s * 0.082, OFF, (NZ0 + 0.045 + TZA + 0.015) / 2), PETG2, bevel=0.0015))
PART("neck_yoke", nk, 9, "Neck + tilt yoke", "Turns with the head. Its two arms reach up inside the head to the tilt hinge.",
     ex=(0, 0, 0.08), parent=pan, label=True)
tv = servo_prims("MG996R")
place(tv, (0, -math.pi / 2, 0), (0.073, OFF, TZA))
PART("neck_tilt_servo", tv, 9, "Head-tilt servo MG996R (new 6th servo)",
     "On the yoke's right arm. Tilts the head about 25 degrees up or down.", ex=(0.06, 0, 0.08), parent=pan)
PART("neck_tilt_bearing", bearing((-0.082, OFF, TZA), 0.022, 0.008, 0.007, "X"), 9, "608 bearing (tilt hinge)",
     "Other side of the hinge, so the servo isn't carrying the head.", ex=(-0.06, 0, 0.08), parent=pan)
tilt = EMPTY("tilt", (0, OFF, TZA), pan)

# =================================================================== STEP 10: head + tablet face
HZ, HW, HD, HH = 1.115, 0.27, 0.20, 0.19
hf = [B((0.004, 0.09, 0.12), (s * 0.072, OFF, TZA + 0.03), PETG, bevel=0.0015) for s in (1, -1)]
hf.append(B((0.15, 0.10, 0.004), (0, OFF - 0.02, TZA + 0.088), PETG, bevel=0.0015))
PART("head_chassis", hf, 10, "Head chassis", "Printed inner frame hung on the tilt hinge. The tablet tray and head shell bolt to it.",
     ex=(0, 0, 0.06), parent=tilt)
TAB_W, TAB_H, TAB_T = 0.2121, 0.1241, 0.0089
tab_y = OFF - HD / 2 + 0.004 + TAB_T / 2
PART("tablet_tray", [B((TAB_W + 0.008, 0.008, TAB_H + 0.008), (0, tab_y + TAB_T / 2 + 0.004, HZ), PETG, bevel=0.002)], 10,
     "Tablet tray", "Printed cradle the tablet clips into. Charging cable comes up through the neck with a slack loop.",
     ex=(0, 0.04, 0.06), parent=tilt)
PART("tablet", [B((TAB_W, TAB_T, TAB_H), (0, tab_y, HZ), mat("tab_black", (0.04, 0.04, 0.045), 0.2), bevel=0.004),
                B((0.172, 0.001, 0.108), (0, tab_y - TAB_T / 2 - 0.0002, HZ), SCREEN)], 10,
     "Galaxy Tab E 8 in (the face)", "8.4 x 4.9 x 0.35 in, about 3/4 lb. Shows the face and plays his voice. "
     "Sits sideways (landscape). Charged all the time from the 5 V converter.", ex=(0, -0.08, 0.06), parent=tilt, label=True)
face = [B((0.03, 0.001, 0.045), (sx * 0.045, tab_y - TAB_T / 2 - 0.0008, HZ + 0.008), FACE, bevel=0.006) for sx in (1, -1)]
face.append(B((0.06, 0.001, 0.008), (0, tab_y - TAB_T / 2 - 0.0008, HZ - 0.032), FACE))
PART("face_on_screen", face, 10, "Face (on the tablet screen)", "Drawn by a web page from the brain. Reacts while he talks.",
     ex=(0, -0.08, 0.06), parent=tilt)
shell = B((HW, HD, HH), (0, OFF, HZ), SKIN, bevel=0.03)
shell = CUT(shell, B((0.176, 0.05, 0.112), (0, OFF - HD / 2, HZ), SKIN))                  # screen window
shell = CUT(shell, B((HW - 0.01, HD - 0.01, HH - 0.01), (0, OFF, HZ), SKIN))               # hollow
shell = CUT(shell, B((0.18, 0.06, 0.03), (0, OFF, HZ - HH / 2), SKIN))                     # slot for the yoke
PART("head_shell", [shell], 10, "Head shell", "PLA is fine here (light, no load). 10.6 x 7.9 x 7.5 in. Front window frames the tablet screen.",
     ex=(0, 0, 0.14), parent=tilt, label=True)
PART("head_camera", board((0.025, 0.024, 0.001), (0, 0, 0), PCBG, ((0, 0, 0.0085, 0.0085, 0.005, CHIP),)), 10,
     "Pi Camera Module 3", "Above the screen, looking out a small hole. Ribbon cable down the neck to the Pi.",
     ex=(0, -0.06, 0.1), parent=tilt)
cam = bpy.data.objects["head_camera"]
cam.data.transform(Matrix.Translation((0, OFF - HD / 2 + 0.006, HZ + 0.078)) @ Matrix.Rotation(math.pi / 2, 4, "X"))
for s, nm in ((1, "L"), (-1, "R")):
    PART(f"head_ear_{nm}", [T(0.03, 0.008, (s * (HW / 2 + 0.002), OFF, HZ), FACE, (0, math.pi / 2, 0))], 10,
         "Ear light ring", "LED ring, lights up when he's listening.", ex=(s * 0.05, 0, 0.14), parent=tilt)

# =================================================================== STEP 11: torso skins
PART("torso_skin_front", [B((2 * TX + 0.004, 0.003, TZ1 - TZ0), (0, OFF - TY - 0.0015, (TZ0 + TZ1) / 2), SKIN, bevel=0.002),
                          B((0.17, 0.002, 0.17), (-0.03, OFF - TY - 0.004, 0.745), PETG, bevel=0.004),
                          B((0.15, 0.002, 0.012), (-0.03, OFF - TY - 0.004, 0.855), FACE)], 11,
     "Torso front skin", "Snap-on PLA panel with the chest grille and light bar. Pops off to reach the Pi.", ex=(0, -0.12, 0), parent=root)
PART("torso_skin_sides", [B((0.003, 2 * TY, TZ1 - TZ0), (s * (TX + 0.0015), OFF, (TZ0 + TZ1) / 2), SKIN, bevel=0.002) for s in (1, -1)], 11,
     "Torso side skins", "Thin PLA, with a round opening for the shoulder hub.", ex=(0, 0, 0.0), parent=root)
for o in list(bpy.data.objects):
    if o.name == "torso_skin_sides":
        for s in (1, -1):
            CUT(o, C(0.026, 0.03, (s * (TX + 0.0015), OFF, SHZ), SKIN, (0, math.pi / 2, 0)))

# =================================================================== wires (step 6, shown with electronics)
wires = [
    ("wire_usb_roomba", [(-0.118, 0.118, RH + 0.027), (-0.09, 0.09, 0.14), (-0.02, OFF + 0.055, 0.2), (-0.006, OFF + 0.055, 0.45),
                         (0.0, OFF + 0.07, 0.62), (0.03, OFF + 0.095, 0.68), (0.095, OFF + 0.098, 0.695)], 0.0018, W_BLACK,
     "USB: Roomba to Pi", "Right-angle micro-USB at the Roomba, up the trunk to the Pi. Drive commands and sensor data."),
    ("wire_power_up", [(0.03, OFF - 0.07, DZ1 + 0.03), (0.01, OFF + 0.03, 0.15), (0.006, OFF + 0.055, 0.45), (0.0, OFF + 0.07, 0.62),
                       (-0.03, OFF + 0.095, 0.75), (-0.06, OFF + 0.098, 0.79)], 0.0022, W_RED,
     "Battery power up (16 AWG)", "From the fused tap through the kill switch up to the 5 V and 6 V converters."),
    ("wire_floor_lasers", [(0.09, -0.15, RH + 0.01), (0.05, -0.08, DZ1 + 0.01), (0.0, OFF + 0.04, 0.18), (-0.004, OFF + 0.05, 0.45),
                           (0.02, OFF + 0.09, 0.66), (0.06, OFF + 0.098, 0.69)], 0.0012, W_BLUE,
     "Floor-laser wires (I2C)", "Twisted pair, about 3 ft, run slow. If it's flaky, the Arduino from that lot can read the lasers right at the bumper."),
]
for nm, pts, r, m, ti, de in wires:
    PART(nm, [WIRE(pts, r, m)], 6, ti, de, ex=(0, 0.05, 0), parent=root)
for s, nm in ((1, "L"), (-1, "R")):
    PART(f"wire_servo_{nm}", [WIRE([(-0.06, OFF + 0.098, 0.70), (s * 0.03, OFF + 0.07, 0.80), (s * 0.09, OFF + 0.02, 0.86), (s * 0.11, OFF, 0.88)],
                                   0.0011, W_SERVO)], 6, "Servo leads", "3-wire leads from each servo to the servo board.",
         ex=(0, 0.05, 0), parent=root)
for s, nm in ((1, "L"), (-1, "R")):
    PART(f"floor_laser_{nm}", [B((0.02, 0.014, 0.003), (s * 0.09, -0.15, RH + 0.006), PCBB),
                               B((0.006, 0.004, 0.003), (s * 0.09, -0.153, RH + 0.009), CHIP),
                               B((0.026, 0.02, 0.004), (s * 0.09, -0.149, RH + 0.002), PETG)], 4,
         "Floor laser VL53L1X (planned)", "Looks down and ahead for dark rugs and drops, since the Roomba's own cliff sensors "
         "mistake dark rugs for cliffs. On a small printed clip on the bumper.", ex=(0, -0.05, 0.03), parent=root)

# ------------------------------------------------------------------ scale aids: 5'10" silhouette outline + inch ruler
ru = EMPTY("ruler", (0, 0, 0))
rx = -0.40
PART("ruler_bar", [B((0.022, 0.004, 48 * IN), (rx, 0.2, 24 * IN), YEL)], 0, "Ruler", "48 in tall, marks every 6 in.", parent=ru)
ticks = []
for i in range(0, 49):
    w = 0.05 if i % 12 == 0 else (0.032 if i % 6 == 0 else 0.016)
    ticks.append(B((w, 0.005, 0.0012), (rx - 0.011 + w / 2 - 0.008, 0.198, i * IN), CHIP))
PART("ruler_ticks", ticks, 0, "Ruler", "Every inch; long ticks each foot.", parent=ru)

# ------------------------------------------------------------------ export
bpy.ops.object.select_all(action="DESELECT")
for o in bpy.data.objects: o.select_set(True)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, "mech.glb"), export_format="GLB", use_selection=True,
                          export_apply=True, export_extras=True, export_cameras=False, export_lights=False)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "homie_mech.blend"))
print("BUILT_MECH", len([o for o in bpy.data.objects if o.type == "MESH"]), "parts")
