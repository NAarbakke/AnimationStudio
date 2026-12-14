"""A remote weapon station on the foredeck of the compact X-12, added by add_ad_battery.py. A generic, decorative design:
faceted deck plate, turntable and yoke, a heavy machine gun with its ammunition box to port and a sight to starboard.

Rig, posed like the launchers:
  rig_rws_train   rotation Z: train
  rig_rws_elev    rotation Y: elevation about the trunnions (negative is up)
Kept low: the top of the sight stays under the EO/IR turret's lenses, so the turret looks forward over it.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

# the mount's place on the foredeck (bow -X); DECK_Z is the deck under its centre
X, DECK_Z = 2.3, 1.11
TRUNNION = 0.49  # above DECK_Z: the bore clears the tubes, the sight stays below the turret behind


def add(boat):
    coll = bpy.data.collections.new("12 • Remote weapon station")
    bpy.context.scene.collection.children.link(coll)
    mat = bpy.data.materials.__getitem__
    hull, dark, black, trim = mat("Basalt ceramic"), mat("Night graphite"), mat("Obsidian"), mat("Charcoal trim")
    gun, metal, glass = mat("Anodised aluminium"), mat("Parkerised hardware"), mat("Optical coating")

    def empty(name, parent, loc=(0, 0, 0)):
        o = bpy.data.objects.new(name, None)
        coll.objects.link(o)
        o.parent, o.location = parent, loc
        return o

    def mesh(name, parent, verts, faces, material, bevel):
        me = bpy.data.meshes.new(name)
        me.from_pydata(verts, [], faces)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(material)
        for p in me.polygons:
            p.use_smooth = True
        o = bpy.data.objects.new(name, me)
        coll.objects.link(o)
        o.parent = parent
        mod = o.modifiers.new("Edge radius", "BEVEL")
        mod.width, mod.segments, mod.harden_normals = bevel, 3, True
        o.modifiers.new("Surface normals", "WEIGHTED_NORMAL")
        return o

    def prism(name, parent, bottom, top, material, bevel):
        """A solid between two rings of the same number of points."""
        n = len(bottom)
        faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        return mesh(name, parent, bottom + top, faces, material, bevel)

    def box(name, parent, x0, x1, y0, y1, z0, z1, material, bevel=0.008):
        ring = lambda z: [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]
        return prism(name, parent, ring(z0), ring(z1), material, bevel)

    def octagon(name, parent, hx, hy, cut, z0, z1, material, bevel=0.01, taper=1.0):
        ring = lambda z, k: [(a * k, b * k, z) for a, b in ((hx - cut, -hy), (hx, -hy + cut), (hx, hy - cut), (hx - cut, hy),
                                                            (-hx + cut, hy), (-hx, hy - cut), (-hx, -hy + cut), (-hx + cut, -hy))]
        return prism(name, parent, ring(z0, 1.0), ring(z1, taper), material, bevel)

    def rod(name, parent, start, end, radius, material, n=24):
        start, end = Vector(start), Vector(end)
        turn = (end - start).to_track_quat("Z", "Y").to_matrix()
        ring = lambda z: [tuple(start + turn @ Vector((radius * math.cos(i * 2 * math.pi / n), radius * math.sin(i * 2 * math.pi / n), z)))
                          for i in range(n)]
        return prism(name, parent, ring(0.0), ring((end - start).length), material, min(radius * 0.15, 0.004))

    # local +X is forward (the bow), +Y to port
    root = empty("Remote weapon station", boat, (X, 0, DECK_Z))
    root.matrix_parent_inverse = boat.matrix_world.inverted()
    root.rotation_euler.z = math.pi
    octagon("RWS deck plate", root, .44, .40, .14, -.08, .07, hull, .012, .92)
    octagon("RWS plate inset", root, .34, .30, .11, .068, .082, trim, .004)
    rod("RWS bearing", root, (0, 0, .07), (0, 0, .135), .27, black, 48)
    for i in range(12):
        a = (i + .5) * math.pi / 6
        rod("RWS bolt", root, (.305 * math.cos(a), .305 * math.sin(a), .07), (.305 * math.cos(a), .305 * math.sin(a), .094), .011, metal, 12)

    train = empty("rig_rws_train", root)
    rod("RWS turntable", train, (0, 0, .135), (0, 0, .195), .245, hull, 48)
    octagon("RWS pedestal", train, .20, .19, .07, .195, .33, dark, .012, .78)
    for s in (1, -1):
        y0, y1 = sorted((s * .100, s * .140))
        ring_b = [(-.14, y0, .30), (.14, y0, .30), (.14, y1, .30), (-.14, y1, .30)]
        ring_t = [(-.075, y0, TRUNNION + .045), (.075, y0, TRUNNION + .045), (.075, y1, TRUNNION + .045), (-.075, y1, TRUNNION + .045)]
        prism("RWS yoke cheek", train, ring_b, ring_t, hull, .012)
        rod("RWS trunnion cap", train, (0, s * .138, TRUNNION), (0, s * .158, TRUNNION), .042, metal)

    elev = empty("rig_rws_elev", train, (0, 0, TRUNNION))  # parts below are measured from the trunnions
    rod("RWS trunnion", elev, (0, -.32, 0), (0, .12, 0), .028, gun)
    box("RWS cradle", elev, -.20, .26, -.085, .085, -.045, .012, dark)
    box("RWS receiver", elev, -.38, .30, -.058, .058, .012, .125, gun, .01)
    box("RWS feed cover", elev, -.20, .12, -.052, .052, .125, .148, black, .006)
    box("RWS back plate", elev, -.41, -.38, -.05, .05, .025, .115, black, .006)
    for s in (1, -1):
        rod("RWS grip", elev, (-.41, s * .034, .09), (-.44, s * .034, .035), .012, black, 12)
    bore = .068
    rod("RWS barrel jacket", elev, (.30, 0, bore), (.60, 0, bore), .034, dark)
    for i in range(5):
        rod("RWS cooling collar", elev, (.34 + i * .055, 0, bore), (.355 + i * .055, 0, bore), .040, black)
    rod("RWS barrel", elev, (.60, 0, bore), (1.14, 0, bore), .019, gun)
    rod("RWS muzzle brake", elev, (1.14, 0, bore), (1.23, 0, bore), .031, black, 16)
    rod("RWS muzzle bore", elev, (1.229, 0, bore), (1.232, 0, bore), .012, trim, 16)
    # ammunition box to port, with the belt chute over to the feed cover
    box("RWS ammunition box", elev, -.19, .13, .165, .315, -.10, .085, dark, .014)
    box("RWS ammunition lid", elev, -.195, .135, .16, .32, .085, .105, hull, .006)
    box("RWS box bracket", elev, -.12, .06, .085, .17, -.07, -.04, metal, .004)
    prism("RWS feed chute", elev, [(-.07, .05, .10), (.03, .05, .10), (.03, .19, .105), (-.07, .19, .105)],
          [(-.07, .05, .138), (.03, .05, .138), (.03, .19, .14), (-.07, .19, .14)], black, .008)
    # sight to starboard: day and thermal lenses and a rangefinder under a short hood
    box("RWS sight body", elev, -.16, .13, -.34, -.16, -.07, .165, hull, .022)
    box("RWS sight hood", elev, .06, .175, -.345, -.155, .165, .19, dark, .006)
    box("RWS sight face", elev, .13, .142, -.325, -.175, -.05, .15, black, .004)
    for y, z, r in ((-.28, .085, .042), (-.208, .10, .026), (-.215, .005, .022)):
        rod("RWS lens ring", elev, (.138, y, z), (.166, y, z), r + .009, trim)
        rod("RWS lens", elev, (.150, y, z), (.168, y, z), r, glass)
    box("RWS sight bracket", elev, -.08, .05, -.165, -.085, -.04, .03, metal, .004)
    return coll
