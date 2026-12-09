"""export_glb.py - export homie_design.blend to two GLB files for the web viewer.
Run: blender.exe -b homie_design.blend -P export_glb.py
  viewer/homie.glb : the robot + ruler
  viewer/room.glb  : room, props, person
"""
import bpy, os
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "viewer"); os.makedirs(OUT, exist_ok=True)

# glTF reads Principled BSDF colours: copy each material's viewport colour into one
for m in bpy.data.materials:
    m.use_nodes = True
    nt = m.node_tree
    p = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if p is None:
        p = nt.nodes.new("ShaderNodeBsdfPrincipled")
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        nt.links.new(p.outputs[0], out.inputs[0])
    p.inputs["Base Color"].default_value = m.diffuse_color
    p.inputs["Roughness"].default_value = 0.55
    if m.name == "accent cyan":
        p.inputs["Emission Color"].default_value = m.diffuse_color
        p.inputs["Emission Strength"].default_value = 1.5

# text labels -> meshes (glTF can't carry text objects)
for o in list(bpy.data.objects):
    if o.type == "FONT":
        bpy.ops.object.select_all(action="DESELECT")
        bpy.context.view_layer.objects.active = o; o.select_set(True)
        bpy.ops.object.convert(target="MESH")

def export(colls, name):
    bpy.ops.object.select_all(action="DESELECT")
    for cn in colls:
        for o in bpy.data.collections[cn].all_objects:
            o.hide_set(False); o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, name), export_format="GLB", use_selection=True,
                              export_apply=True, export_cameras=False, export_lights=False)

export(["Homie", "Ruler"], "homie.glb")
export(["Room", "Props", "Person"], "room.glb")
print("EXPORTED")
