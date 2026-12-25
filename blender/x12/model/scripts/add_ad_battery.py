"""Builds the compact X-12 we use from the supplied one: the hull fixes in fix_hull.py, and the rear air defence battery
(launcher deck and two trainable launchers) moved over from the old X-12 model, plus the foredeck weapon station in add_rws.py.

    npm run blender -- x12/model/scripts/add_ad_battery.py    # X12_Compact.blend + old glb -> X12_Compact_AD.blend

The battery sits on the stern deck, behind the aft pod. Each launcher keeps the old film rig, so it can be posed:
  rig_port_train / rig_starboard_train   rotation Z: train about the pedestal
  rig_port_elev / rig_starboard_elev     rotation Y: elevation about the trunnions (negative is up)
The source files are not changed.
"""
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import add_rws  # noqa: E402
import fix_hull  # noqa: E402

BOAT, ROOT = HERE.parent, HERE.parents[3]  # the .blend files' folder, the project
# the old X-12 is no longer kept here: it is built by goldfish-x12/build.py -- --autonomous in the SystemsAnalysisTool project
OLD = ROOT.parent / "SystemsAnalysisTool" / "models" / "assemblies" / "goldfish-x12" / "goldfish-x12-autonomous.glb"
SRC, DST = BOAT / "X12_Compact.blend", BOAT / "X12_Compact_AD.blend"

# in the old model's frame (bow +X): the deck's middle, its underside, and the launchers' pivots
OLD_X, OLD_DECK_Z, PIVOT_Y, PIVOT_Z, TRUNNION = -4.0, 0.48, 0.55, 0.61, 0.72
# in the new model's frame (bow -X, stern +X)
NEW_X, NEW_DECK_Z = 10.7, 0.87
TRAIN, ELEV = math.radians(15), math.radians(20)  # stowed: splayed outboard, tubes raised
MATERIALS = {"Haze grey": "Basalt ceramic", "Canister": "Night graphite", "Canister cap": "Obsidian", "Dark trim": "Charcoal trim",
             "Sensor window": "Optical window"}
PACK = {"Canister", "Canister cap", "Dark trim", "Sensor window"}  # these elevate, and whatever else is far out sideways

if not OLD.exists():
    raise SystemExit(f"the old X-12 model is needed for the battery: {OLD}")
bpy.ops.wm.open_mainfile(filepath=str(SRC), use_scripts=False)
scene = bpy.context.scene
boat = next(o for o in scene.objects if o.type == "EMPTY" and o.name.startswith("X12"))
fix_hull.apply()

before = set(bpy.data.objects)
bpy.ops.import_scene.gltf(filepath=str(OLD))
imported = [o for o in bpy.data.objects if o not in before]
bpy.context.view_layer.update()
wanted = {"Launcher deck": None, "Air defence launcher (port)": None, "Air defence launcher (starboard)": None}
for o in imported:
    name = o.name.split(".")[0]
    if name in wanted:
        wanted[name] = (o.data.copy(), o.matrix_world.copy())
for o in imported:
    bpy.data.objects.remove(o, do_unlink=True)
if None in wanted.values():
    raise RuntimeError(f"the old model is missing {[k for k, v in wanted.items() if v is None]}")

coll = bpy.data.collections.new("11 • Air defence battery")
scene.collection.children.link(coll)


def add(name, data, parent):
    o = bpy.data.objects.new(name, data)
    coll.objects.link(o)
    if parent is not None:
        o.parent = parent
    return o


def part(name, mesh, to_local, keep=None):
    """A copy of `mesh` in a rig stage's frame, holding the faces `keep(material name, centre)` accepts, in the boat's materials."""
    me = mesh.copy()
    me.name = name
    me.transform(to_local)
    if keep:
        names = [m.name.split(".")[0] for m in me.materials]
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if not keep(names[f.material_index], f.calc_center_median())], context="FACES")
        bm.to_mesh(me)
        bm.free()
    for i, m in enumerate(me.materials):
        me.materials[i] = bpy.data.materials[MATERIALS[m.name.split(".")[0]]]
    return me


# one empty holds the battery: turned end for end (the models' bows point opposite ways) and set on the stern deck
base = add("Air defence battery", None, boat)
base.matrix_parent_inverse = boat.matrix_world.inverted()
base.location = (NEW_X + OLD_X, 0.0, NEW_DECK_Z - OLD_DECK_Z)
base.rotation_euler.z = math.pi

mesh, mw = wanted["Launcher deck"]
add("Launcher deck", part("Launcher deck", mesh, mw), base)

for side, sign in (("port", 1), ("starboard", -1)):
    mesh, mw = wanted[f"Air defence launcher ({side})"]
    pivot = Vector((OLD_X, sign * PIVOT_Y, PIVOT_Z))
    train_m = Matrix.Translation(pivot) @ Matrix.Rotation(sign * TRAIN, 4, "Z")
    elev_m = train_m @ Matrix.Translation((0, 0, TRUNNION)) @ Matrix.Rotation(-ELEV, 4, "Y")
    train = add(f"rig_{side}_train", None, base)
    train.location, train.rotation_euler.z = pivot, sign * TRAIN
    elev = add(f"rig_{side}_elev", None, train)
    elev.location, elev.rotation_euler.y = (0, 0, TRUNNION), -ELEV
    train_names = [m.name.split(".")[0] for m in mesh.materials]
    into_train = train_m.inverted() @ mw
    into_elev = elev_m.inverted() @ mw
    # the split is judged in the train stage's frame; the pack's faces are then carried on into the elevation stage
    probe = mesh.copy()
    probe.transform(into_train)
    in_pack = [train_names[p.material_index] in PACK or abs(p.center.y) > 0.27 for p in probe.polygons]
    bpy.data.meshes.remove(probe)
    for label, parent, to_local, want in (("pedestal", train, into_train, False), ("pack", elev, into_elev, True)):
        me = mesh.copy()
        me.transform(to_local)
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if in_pack[f.index] != want], context="FACES")
        bm.to_mesh(me)
        bm.free()
        for i, m in enumerate(me.materials):
            me.materials[i] = bpy.data.materials[MATERIALS[m.name.split(".")[0]]]
        me.name = f"Air defence launcher ({side}) {label}"
        add(me.name, me, parent)

for block in list(bpy.data.materials):
    if block.name.split(".")[0] in MATERIALS and not block.users:
        bpy.data.materials.remove(block)
add_rws.add(boat)
bpy.ops.wm.save_as_mainfile(filepath=str(DST), copy=True)
print(f"saved {DST}")
