"""Hull fixes for the compact X-12, applied to the open file by add_ad_battery.py.

  steps   the four steps now cut only the inner bottom, fading out by the outer spray rail: chine, topsides and outer rails
          run unbroken, where each whole section used to jump and the hull read as stacked plates
  ends    every section's end face is triangulated as the U it is, so nothing closes over the cockpit (the black wedge)
  bow     a web from each hull edge into the tube closes the see-through slots beside the foredeck

The planing surfaces get new vertices here, so hull_and_tubes.py (which needs the original topology) no longer applies.
"""
import importlib.util
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import tessellate_polygon

sys.dont_write_bytecode = True
_spec = importlib.util.spec_from_file_location("hull_and_tubes", Path(__file__).resolve().parent / "hull_and_tubes.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

CUTS = [.218, 4.68, 6.02, 7.19, 8.48, 11.37]
FULL, NONE = .25, .64  # half-beam fractions: the step is full depth inside FULL and gone from NONE outward


def rise(t, along):
    """Height of the step at half-beam fraction `t`, `along` (0..1) its section."""
    return H.STEP_HEIGHT * (1 - along) * min(1.0, max(0.0, (NONE - t) / (NONE - FULL)))


def aft_section(x, along):
    """Port half of a planing section from the keel up and back down to the sole, as (y, z)."""
    y, z, k, c = H.station(x)
    bottom = [(t * y, k + (c - k) * .955 * (t - .018) / .822 + rise(t, along)) for t in (.018, FULL, NONE, .84)]
    return bottom + [(.934 * y, c - .025), (y, c - .027), (y + .003, z + .025), (.89 * y, z + .025), (.77 * y, min(z, .632))]


def loft(obj, rings, smooth):
    """Replace obj's mesh with one skin over `rings` (lists of (x, y, z) round each section) and triangulated ends.
    Two rings at the same x make a step's riser; where they coincide they weld away."""
    n = len(rings[0])
    verts = [p for ring in rings for p in ring]
    faces = [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for i in range(len(rings) - 1) for j in range(n)]
    for i in (0, len(rings) - 1):
        for tri in tessellate_polygon([[Vector((p[1], p[2], 0.0)) for p in rings[i]]]):
            faces.append(tuple(i * n + j for j in tri))
    me = obj.data
    obj.modifiers.clear()  # a bevel rounds each end into a groove across the hull
    me.clear_geometry()
    me.from_pydata(verts, [], faces)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    if smooth:
        me.set_sharp_from_angle(angle=math.radians(30))
    me.update()


def hull_sections():
    old = list(H.hull(0))  # the forebody keeps its shape; only its end faces are rebuilt
    n = len(old) // 161
    fore = bpy.data.objects["Forebody \u2022 continuous strakes"]
    loft(fore, [old[i:i + n] for i in range(0, len(old), n)], all(p.use_smooth for p in fore.data.polygons))
    rings = []
    for j in range(1, 5):
        a, b = CUTS[j], CUTS[j + 1]
        for i in range(61):
            x = a + (b - a) * i / 60
            half = aft_section(x, i / 60)
            rings.append([(x, u, v) for u, v in half + [(-u, v) for u, v in half[::-1]]])
    aft = bpy.data.objects["Planing surface 2"]
    loft(aft, rings, False)  # flat panels: smoothed normals smudge round the risers
    aft.name = aft.data.name = "Planing surfaces"
    for j in (3, 4, 5):
        bpy.data.objects.remove(bpy.data.objects[f"Planing surface {j}"], do_unlink=True)


def rails():
    for j in range(1, 5):
        a, b = CUTS[j], CUTS[j + 1]
        for index in range(4):
            side, t = (-1, 1)[index // 2], (.33, .64)[index % 2]
            obj = bpy.data.objects[f"Spray rail.{4 * j + index:03d}"]
            pts = []
            for i in range(45):
                x = a + (b - a) * i / 44
                y, z, k, c = H.station(x)
                u, v, d = y * t, k + 1.137 * t * (c - k) + rise(t, i / 44), .06
                pts += [(x, side * (u + du), v + dv) for du, dv in ((-d * .45, .012), (d, .07), (d, -.014), (-d * .45, -.014))]
            if len(pts) != len(obj.data.vertices):
                raise RuntimeError(f"{obj.name}: unexpected topology")
            for vert, p in zip(obj.data.vertices, pts):
                vert.co = p
            obj.modifiers.clear()
            obj.data.update()


def hull_edge(x):
    """Half-beam and height of the forebody's gunwale at x."""
    y, z, _, _ = H.station(x)
    return (H.width(x) - .05) * (1 - .987 * max(0, (2.55 - x) / 2.332) ** 2.65), z + .025


def tube_axis(x):
    """Half-beam and height of the tube's centre line at x, round the bow's arc forward of 0.87."""
    if x >= .87:
        return H.width(x), H.height(x)
    cos_a = math.sqrt(1 - ((.87 - x) / .62) ** 2)
    return H.width(.87) * cos_a, H.height(x)


def bow_webs():
    template = bpy.data.objects["Forebody • continuous strakes"]
    xs = [.252 + (3.2 - .252) * (i / 80) ** 1.6 for i in range(81)]
    for side, sign in (("port", -1), ("starboard", 1)):
        verts = []
        for x in xs:
            hy, hz = hull_edge(x)
            ty, tz = tube_axis(x)
            verts += [(x, sign * max(0.0, hy - .03), hz - .012), (x, sign * ty, min(tz, hz - .012))]
        faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(xs) - 1)]
        me = bpy.data.meshes.new(f"Bow web {side}")
        me.from_pydata(verts, [], [f if sign > 0 else f[::-1] for f in faces])
        me.materials.append(template.data.materials[0])
        obj = bpy.data.objects.new(me.name, me)
        template.users_collection[0].objects.link(obj)
        obj.parent, obj.matrix_parent_inverse = template.parent, template.matrix_parent_inverse.copy()
        obj.modifiers.new("Thickness", "SOLIDIFY").thickness = .012


def patches():
    """The wear patches lie on the tubes like bonded rubber: about 1 mm proud with no thickness, in a clearly lighter grey."""
    for tube in ("Fabric chamber", "Fabric chamber.001"):
        me = bpy.data.objects[tube].data
        surface = BVHTree.FromPolygons([v.co for v in me.vertices], [p.vertices for p in me.polygons])
        for obj in bpy.data.objects:
            if not obj.name.startswith("Grey square tread") or (obj.data.vertices[0].co.y > 0) != (me.vertices[len(me.vertices) // 2].co.y > 0):
                continue
            obj.modifiers.clear()
            for vert in obj.data.vertices:
                point, normal, _, _ = surface.find_nearest(vert.co)
                if normal.dot(vert.co - point) < 0:
                    normal.negate()
                vert.co = point + normal * .0012
            obj.data.update()
    shader = bpy.data.materials["Grey wear pads"].node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (.12, .15, .165, 1)  # the tube is (.0026, .0041, .0055)
    shader.inputs["Roughness"].default_value = .64
    bpy.data.materials["Grey wear pads"].diffuse_color = (.12, .15, .165, 1)


def apply():
    patches()
    hull_sections()
    rails()
    bow_webs()
    bpy.context.view_layer.update()
