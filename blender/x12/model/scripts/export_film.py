"""Exports the compact X-12 (X12_Compact_AD.blend) for the X-12 film: site/public/models/x12-compact.glb.

    npm run blender -- x12/model/scripts/export_film.py

The film (site/src/x12/main.js) reads the boat in its own frame: three.js, Y up, bow +X, starboard +Z, the hull's middle at
x = 0 and the waterline at y = 0. Each top-level node is one part the film can name and highlight (its label is in the node's
extras: three.js turns spaces in names into underscores). Modifiers are applied and every mesh is baked into its part's frame,
so the parts carry no rotation or scale. The moving parts keep a rig the film poses, at rest (0) pointing at the bow:
  rig_gim / rig_gim_tilt                        EO/IR head: pan about Y, tilt about Z
  rig_port_train / rig_port_elev (and starboard) launchers: train about Y, elevation about Z
  rig_rws_train / rig_rws_elev                  remote weapon station: the same
The .blend is not changed.
"""
import math
import re
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SRC = HERE.parent / "X12_Compact_AD.blend"
OUT = ROOT / "site" / "public" / "models" / "x12-compact.glb"

# the film frame in the model's: the hull's middle (bow tube at x = 0, stern at 12.2), the waterline, bow turned to +X
ORIGIN_X, WATERLINE = 6.1, 0.36
FILM = (Matrix.Translation((ORIGIN_X, 0, WATERLINE)) @ Matrix.Rotation(math.pi, 4, "Z")).inverted()

# the EO/IR head: the pan axis through the cradle, the tilt axis through the hubs
GIM_X, GIM_Z = 5.595, 1.825
GIM_PAN = {"Camera cradle", "Cheek", "Cap", "Hub"}
GIM_FIXED = {"Optics foot", "Optics band"}
DRIVE = {"Anti ventilation plate", "Bellows", "Duo prop", "Lower leg", "Prop hub", "Stern drive", "Torpedo", "Transom shield",
         "Trim cylinder", "Trim ram"}
RADAR = {"Faceted crown", "Inset", "Lower fairing", "Upper mount", "Service panel"}


def base(name):
    return re.sub(r"\.\d+$", "", name.removeprefix(SRC_MARK))


SRC_MARK = "src: "  # the model's own objects are renamed so the exported ones get their names


def label_of(ob, coll):
    """The film part an object belongs to, by its collection and name."""
    n, c = base(ob.name), coll[:2]
    if c == "01":
        return "Hull"
    if c == "02":
        return "Tube collar"
    if c == "03":
        return "Foredeck"
    if c == "04":
        return "Sensor mast"
    if c == "05":
        return "Lidar units" if n.startswith(("LiDAR", "Crossbar")) else "EO/IR turret"
    if c == "06":
        return "Stern drive" if n in DRIVE else "Engine cover"
    if c == "08":
        return "Surveillance radar" if n in RADAR else "Sensor mast"
    if c == "09":
        return "Comms antennas"
    if c == "10":
        return "Foredeck" if n in ("Flush deck access", "Lift tab", "Pull") else "Mission pod"
    if c == "11":
        if "(port)" in n:
            return "Air defence launcher (port)"
        if "(starboard)" in n:
            return "Air defence launcher (starboard)"
        return "Launcher deck"
    if c == "12":
        return "Remote weapon station"
    return None


bpy.ops.wm.open_mainfile(filepath=str(SRC), use_scripts=False)
scene = bpy.context.scene
O = bpy.data.objects

# the rigs at rest: launchers and weapon station pointing at the bow, level
for n in ("rig_port_train", "rig_port_elev", "rig_starboard_train", "rig_starboard_elev", "rig_rws_train", "rig_rws_elev"):
    O[n].rotation_euler = (0, 0, 0)
bpy.context.view_layer.update()

coll_of = {}
for c in scene.collection.children:
    for ob in c.all_objects:
        coll_of[ob] = c.name

# rig frames in the model's world (rest pose), each with its parent rig in the output
rigs = {}  # name -> (world matrix, parent name or part label)
for side in ("port", "starboard"):
    label = f"Air defence launcher ({side})"
    rigs[f"rig_{side}_train"] = (O[f"rig_{side}_train"].matrix_world.copy(), label)
    rigs[f"rig_{side}_elev"] = (O[f"rig_{side}_elev"].matrix_world.copy(), f"rig_{side}_train")
rigs["rig_rws_train"] = (O["rig_rws_train"].matrix_world.copy(), "Remote weapon station")
rigs["rig_rws_elev"] = (O["rig_rws_elev"].matrix_world.copy(), "rig_rws_train")
gim = FILM.inverted() @ Matrix.Translation(FILM @ Vector((GIM_X, 0, GIM_Z))) @ Matrix.Rotation(math.pi, 4, "Z")
rigs["rig_gim"] = (gim, "EO/IR turret")
rigs["rig_gim_tilt"] = (gim.copy(), "rig_gim")
# a rig node's own frame: its place in the film frame, without rotation (rest pose is aligned with the boat)
rig_local = {n: Matrix.Translation((FILM @ m).translation) for n, (m, _) in rigs.items()}


def rig_for(ob, label):
    """The innermost rig an object moves with, or None."""
    names = set()
    p = ob
    while p is not None:
        names.add(base(p.name))
        p = p.parent
    for r in ("rig_port_elev", "rig_port_train", "rig_starboard_elev", "rig_starboard_train", "rig_rws_elev", "rig_rws_train"):
        if r in names:
            return r
    if label == "EO/IR turret":
        n = base(ob.name)
        if n in GIM_FIXED:
            return None
        return "rig_gim" if n in GIM_PAN else "rig_gim_tilt"
    return None


for ob in list(bpy.data.objects):
    ob.name = SRC_MARK + ob.name
deps = bpy.context.evaluated_depsgraph_get()
out = bpy.data.collections.new("Film export")
scene.collection.children.link(out)
nodes = {}


def node(name, label=None):
    if name in nodes:
        return nodes[name]
    e = bpy.data.objects.new(name, None)
    out.objects.link(e)
    if label:
        e["label"] = label
    nodes[name] = e
    return e


# parts, then rig nodes under them
labels = sorted({label_of(ob, coll_of[ob]) for ob in scene.objects if ob.type == "MESH" and ob in coll_of} - {None})
for lb in labels:
    node(lb, lb)
for n in ("rig_port_train", "rig_port_elev", "rig_starboard_train", "rig_starboard_elev", "rig_rws_train", "rig_rws_elev", "rig_gim",
          "rig_gim_tilt"):
    _, parent = rigs[n]
    e = node(n)
    e.parent = nodes[parent]
    pm = rig_local[parent] if parent in rig_local else Matrix.Identity(4)
    e.matrix_parent_inverse = Matrix.Identity(4)
    e.matrix_basis = pm.inverted() @ rig_local[n]

count = 0
for ob in list(scene.objects):
    if ob.type != "MESH" or ob not in coll_of or not ob.visible_get():
        continue
    label = label_of(ob, coll_of[ob])
    if label is None:
        continue
    r = rig_for(ob, label)
    frame = rig_local[r] if r else Matrix.Identity(4)
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
    me.transform(frame.inverted() @ FILM @ ob.matrix_world)
    if (frame.inverted() @ FILM @ ob.matrix_world).determinant() < 0:
        me.flip_normals()
    nob = bpy.data.objects.new(base(ob.name), me)
    out.objects.link(nob)
    nob.parent = nodes[r] if r else nodes[label]
    count += 1

# only the export collection goes out
for c in list(scene.collection.children):
    if c is not out:
        scene.collection.children.unlink(c)
for ob in list(scene.collection.objects):
    scene.collection.objects.unlink(ob)

OUT.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(OUT), export_format="GLB", use_visible=False, use_renderable=False, export_extras=True,
                          export_apply=False, export_yup=True, export_cameras=False, export_lights=False, export_animations=False)
print(f"wrote {OUT} ({count} meshes in {len(labels)} parts)")
for n in rig_local:
    t = rig_local[n].translation
    print(f"  {n}: film ({t.x:.3f}, {t.z:.3f}, {-t.y:.3f})")  # Blender (x, y, z) is three.js (x, z, -y)
