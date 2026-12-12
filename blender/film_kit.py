"""What the Cycles films share (launch/launch_film.py, burevestnik/conops_film.py): node and mesh helpers, keyframes in bulk with
hard cuts, smoke as volumes built from particles, render settings and the render loop.

The render loop's settings come from environment variables under each film's own prefix (LAUNCH_, CONOPS_):
    _SAMPLES    Cycles samples per pixel (default 128, adaptive and denoised)
    _DEVICE     auto (default: OptiX, CUDA, HIP, oneAPI, Metal, else CPU) or one of those names
    _SIZE       WxH (default 1920x1080)
    _FRAMES     "all" (default), "N-M", "every:K", or a list ("0,300,620")
    _TIMES      film seconds instead ("6,14,30"), for stills
    _OUT        output folder, relative to the repo
    _DEBUG      print each frame's smoke volumes
Frames already on disk are skipped and a frame being rendered is claimed with a .lock file, so a stopped render resumes and
several processes (one per GPU) can share one folder.
"""
from __future__ import annotations

import math
import os
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent


def lv(x, y, z):
    """a three.js local vector (metres) in Blender's local frame"""
    return (x, -z, y)


# ================================================================ helpers: nodes, meshes, keys
class Tree:
    def __init__(self, nt):
        self.nt, self.n, self.l = nt, nt.nodes, nt.links

    def set(self, s, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.l.new(v, s)
        elif v is not None:
            s.default_value = v

    def new(self, typ, ins=None, **props):
        node = self.n.new(typ)
        for k, v in props.items():
            setattr(node, k, v)
        for k, v in (ins or {}).items():
            self.set(node.inputs[k], v)
        return node

    def math(self, op, a, b=0.0, c=0.0, clamp=False):
        node = self.new("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.set(node.inputs[0], a)
        self.set(node.inputs[1], b)
        self.set(node.inputs[2], c)
        return node.outputs[0]

    def add(self, a, b): return self.math("ADD", a, b)
    def sub(self, a, b): return self.math("SUBTRACT", a, b)
    def mul(self, a, b): return self.math("MULTIPLY", a, b)
    def div(self, a, b): return self.math("DIVIDE", a, b)
    def mx(self, a, b): return self.math("MAXIMUM", a, b)
    def mn(self, a, b): return self.math("MINIMUM", a, b)
    def pw(self, a, b): return self.math("POWER", a, b)

    def vm(self, op, a, b=(0, 0, 0), scale=None):
        node = self.new("ShaderNodeVectorMath", operation=op)
        self.set(node.inputs[0], a)
        self.set(node.inputs[1], b)
        if scale is not None:
            self.set(node.inputs["Scale"], scale)
        return node.outputs["Value" if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else "Vector"]

    def xyz(self, x=0.0, y=0.0, z=0.0):
        node = self.new("ShaderNodeCombineXYZ")
        for i, v in enumerate((x, y, z)):
            self.set(node.inputs[i], v)
        return node.outputs[0]

    def sep(self, v):
        node = self.new("ShaderNodeSeparateXYZ")
        self.set(node.inputs[0], v)
        return node.outputs

    def ss(self, e0, e1, x):
        node = self.new("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP", clamp=True)
        for i, v in enumerate((x, e0, e1, 0.0, 1.0)):
            self.set(node.inputs[i], v)
        return node.outputs[0]

    def lerp(self, a, b, u):
        return self.math("MULTIPLY_ADD", self.sub(b, a), u, a)

    def rgb(self, fac, a, b, blend="MIX"):
        node = self.new("ShaderNodeMix", data_type="RGBA", blend_type=blend, clamp_result=False)
        self.set(node.inputs[0], fac)
        self.set(node.inputs[6], a)
        self.set(node.inputs[7], b)
        return node.outputs[2]

    def shmix(self, fac, a, b):
        node = self.new("ShaderNodeMixShader")
        self.set(node.inputs[0], fac)
        self.set(node.inputs[1], a)
        self.set(node.inputs[2], b)
        return node.outputs[0]

    def noise(self, vec, scale, detail=2.0, rough=0.5, w=None):
        node = self.new("ShaderNodeTexNoise", noise_dimensions="4D" if w is not None else "3D")
        self.set(node.inputs["Vector"], vec)
        self.set(node.inputs["Scale"], scale)
        self.set(node.inputs["Detail"], detail)
        self.set(node.inputs["Roughness"], rough)
        if w is not None:
            self.set(node.inputs["W"], w)
        return node.outputs["Fac"]

    def value(self, v, name):
        node = self.new("ShaderNodeValue")
        node.outputs[0].default_value = v
        node.name = node.label = name
        return node.outputs[0]

    def attr(self, name, kind="OBJECT"):
        return self.new("ShaderNodeAttribute", attribute_type=kind, attribute_name=name).outputs["Fac"]

    def image(self, path, vec, non_color=False, ext="REPEAT"):
        img = bpy.data.images.load(str(path), check_existing=True)
        if non_color:
            img.colorspace_settings.name = "Non-Color"
        node = self.new("ShaderNodeTexImage", image=img, extension=ext, interpolation="Linear")
        self.set(node.inputs[0], vec)
        return node.outputs["Color"]


def new_material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    t = Tree(m.node_tree)
    return m, t, t.new("ShaderNodeOutputMaterial", target="CYCLES")


def principled(t, out, colour, rough=0.5, metal=0.0, **extra):
    b = t.new("ShaderNodeBsdfPrincipled")
    t.set(b.inputs["Base Color"], colour if not isinstance(colour, tuple) or len(colour) == 4 else (*colour, 1))
    t.set(b.inputs["Roughness"], rough)
    t.set(b.inputs["Metallic"], metal)
    for k, v in extra.items():
        t.set(b.inputs[k.replace("_", " ")], v)
    t.set(out.inputs["Surface"], b.outputs[0])
    return b


def simple_material(name, colour, rough=0.5, metal=0.0, **extra):
    m, t, out = new_material(name)
    principled(t, out, colour, rough, metal, **extra)
    return m


def emissive_material(name, colour, strength):
    m, t, out = new_material(name)
    e = t.new("ShaderNodeEmission", {"Color": (*colour, 1), "Strength": strength})
    t.set(out.inputs["Surface"], e.outputs[0])
    return m, e


def mesh_object(name, verts, faces, mat=None, parent=None, smooth_=False, coll=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.validate()
    if len(faces) and name != "pad ground":
        import bmesh
        bmm = bmesh.new()
        bmm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bmm, faces=bmm.faces)
        bmm.to_mesh(me)
        bmm.free()
    if smooth_:
        me.shade_smooth()
    if mat is not None:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    (coll or bpy.context.scene.collection).objects.link(ob)
    if parent is not None:
        ob.parent = parent
    return ob


def sphere_object(name, seg, rings, radius, mat, parent):
    """a UV sphere built with numpy (the primitive operator takes minutes at this size); poles on z"""
    th = np.linspace(0, math.pi, rings + 1)[1:-1]
    ph = np.arange(seg) * 2 * math.pi / seg
    ring = np.stack([np.outer(np.sin(th), np.cos(ph)), np.outer(np.sin(th), np.sin(ph)), np.outer(np.cos(th), np.ones(seg))], -1).reshape(-1, 3)
    co = np.concatenate([[[0, 0, 1]], ring, [[0, 0, -1]]]) * radius
    k, k2 = np.arange(seg), (np.arange(seg) + 1) % seg
    j = 1 + np.arange(rings - 2)[:, None] * seg
    quads = np.stack([j + k, j + seg + k, j + seg + k2, j + k2], -1).reshape(-1, 4)
    last = 1 + (rings - 2) * seg
    tris = np.concatenate([np.stack([np.zeros(seg, int), 1 + k, 1 + k2], -1), np.stack([np.full(seg, len(co) - 1), last + k2, last + k], -1)])
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", co.astype(np.float32).ravel())
    loops = np.concatenate([quads.ravel(), tris.ravel()])
    me.loops.add(len(loops))
    me.loops.foreach_set("vertex_index", loops.astype(np.int32))
    me.polygons.add(len(quads) + len(tris))
    me.polygons.foreach_set("loop_start", np.concatenate([np.arange(len(quads)) * 4, len(quads) * 4 + np.arange(len(tris)) * 3]).astype(np.int32))
    me.update(calc_edges=True)
    me.shade_smooth()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


def empty(name, parent=None):
    ob = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    return ob


def cylinder3(rt, rb, h, yc, seg=64, open_=False, x0=0.0, z0=0.0):
    """three's CylinderGeometry (axis +y, centred) at (x0, yc, z0), as Blender-local verts and faces"""
    vs, fs = [], []
    for k in range(seg):
        a = 2 * math.pi * k / seg
        for y, r in ((yc + h / 2, rt), (yc - h / 2, rb)):
            vs.append(lv(x0 + r * math.sin(a), y, z0 + r * math.cos(a)))
    for k in range(seg):
        a, b = 2 * k, 2 * ((k + 1) % seg)
        fs.append((a, a + 1, b + 1, b))
    if not open_:
        fs.append(tuple(2 * k for k in range(seg))[::-1])
        fs.append(tuple(2 * k + 1 for k in range(seg)))
    return vs, fs


def box3(cx, cy, cz, sx, sy, sz, rx=0.0, ry=0.0, rz=0.0):
    """three's unit BoxGeometry scaled, rotated (Euler XYZ, three's order) and placed; Blender-local verts and faces"""
    m = Euler3((rx, ry, rz))
    vs = []
    for dx in (-0.5, 0.5):
        for dy in (-0.5, 0.5):
            for dz in (-0.5, 0.5):
                v = m @ Vector((dx * sx, dy * sy, dz * sz))
                vs.append(lv(cx + v.x, cy + v.y, cz + v.z))
    fs = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return vs, fs


def Euler3(e):
    """three's Euler 'XYZ' is Rx Ry Rz, which is Blender's 'ZYX' order"""
    from mathutils import Euler
    return Euler(e, "ZYX").to_matrix()


def merge(parts):
    V, F = [], []
    for vs, fs in parts:
        o = len(V)
        V += vs
        F += [tuple(i + o for i in f) for f in fs]
    return V, F


def bake_keys(idb, path, values, frames, interp=1):
    """Key `path` on `idb` at every given frame in one go: values (n, k); interp 0 constant, 1 linear."""
    from bpy_extras import anim_utils
    values = np.asarray(values, float).reshape(len(frames), -1)
    k = values.shape[1]
    for i in range(k):
        idb.keyframe_insert(path, index=i if k > 1 else -1, frame=float(frames[0]))
    cb = anim_utils.action_get_channelbag_for_slot(idb.animation_data.action, idb.animation_data.action_slot)
    for i in range(k):
        fc = cb.fcurves.find(path, index=i if k > 1 else 0)
        kp = fc.keyframe_points
        kp.clear()
        kp.add(len(frames))
        co = np.empty(2 * len(frames))
        co[0::2], co[1::2] = frames, values[:, i]
        kp.foreach_set("co", co)
        kp.foreach_set("interpolation", np.full(len(frames), interp, dtype=np.int32))
        fc.update()


def with_cut_keys(frames, values, cuts):
    """values on every frame, plus a half-frame key before each cut that carries the last frame's motion on, so the shutter
    (open on the frame, for 0.4 of it) never reaches into the next shot"""
    values = np.asarray(values, float)
    extra = [c for c in cuts if 2 <= c < len(values)]
    if not extra:
        return np.asarray(frames, float), values
    ef = np.array([c - 0.5 for c in extra])
    ev = np.array([values[c - 1] + 0.5 * (values[c - 1] - values[c - 2]) for c in extra])
    order = np.argsort(np.concatenate([frames, ef]), kind="stable")
    return np.concatenate([frames, ef])[order], np.concatenate([values, ev])[order]


def key_transform(ob, locs, quats, cuts, scales=None):
    fr = np.arange(len(locs), dtype=float)
    qs = np.array(quats, float)
    for i in range(1, len(qs)):
        if np.dot(qs[i], qs[i - 1]) < 0:
            qs[i] = -qs[i]
    f2, L = with_cut_keys(fr, np.array(locs, float), cuts)
    _, Q = with_cut_keys(fr, qs, cuts)
    Q /= np.linalg.norm(Q, axis=1, keepdims=True)
    ob.rotation_mode = "QUATERNION"
    bake_keys(ob, "location", L, f2)
    bake_keys(ob, "rotation_quaternion", Q, f2)
    if scales is not None:
        _, S_ = with_cut_keys(fr, np.array(scales, float), cuts)
        bake_keys(ob, "scale", S_, f2)


def key_prop(ob, name, values, interp=1):
    ob[name] = float(values[0])
    bake_keys(ob, f'["{name}"]', np.asarray(values, float), np.arange(len(values), dtype=float), interp)


def key_node_value(mat_or_world, node_name, values):
    nt = mat_or_world.node_tree
    bake_keys(nt, f'nodes["{node_name}"].outputs[0].default_value', np.asarray(values, float), np.arange(len(values), dtype=float))


# ================================================================ smoke: particles -> one volume per kind and size class
R_EDGES = [0.0, 1.2, 6.0, 30.0, 150.0, 750.0, 1e9]


def points_gn(name, levels, material, r_mid):
    """Points -> soft density grids, one per density level -> edges eaten away by noise, so the cloud ends in cauliflower lobes
    instead of a blur -> added up into one volume. One volume matters: rays pay for every overlapping volume at every step.
    The noise is worked out here, once per voxel, for the same reason."""
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    t = Tree(ng)
    gi, go = t.new("NodeGroupInput"), t.new("NodeGroupOutput")
    rad = t.new("GeometryNodeInputNamedAttribute", {"Name": "radius"}, data_type="FLOAT").outputs["Attribute"]
    lev = t.new("GeometryNodeInputNamedAttribute", {"Name": "level"}, data_type="FLOAT").outputs["Attribute"]
    voxel = t.value(1.0, "voxel")
    nz = t.noise(t.new("GeometryNodeInputPosition").outputs[0], 1.6 / r_mid, 4.0, 0.6, w=t.value(0.0, "time"))
    bite = t.mul(t.ss(0.3, 0.7, nz), 1.35)
    total, volume = None, None
    for j, dens in enumerate(levels):
        sel = t.mul(t.math("GREATER_THAN", lev, j - 0.5), t.math("LESS_THAN", lev, j + 0.5))
        pts = t.new("GeometryNodeMeshToPoints", {"Mesh": gi.outputs[0], "Selection": sel, "Radius": rad})
        p2v = t.new("GeometryNodePointsToVolume", {"Points": pts.outputs[0], "Density": 1.0, "Voxel Size": voxel, "Radius": rad})
        p2v.inputs["Resolution Mode"].default_value = "Size"
        gg = t.new("GeometryNodeGetNamedGrid", {"Volume": p2v.outputs[0], "Name": "density", "Remove": True}, data_type="FLOAT")
        blur = t.new("GeometryNodeGridMean", {"Grid": gg.outputs["Grid"], "Width": 1, "Iterations": 2}, data_type="FLOAT")
        part = t.mul(t.ss(0.0, 0.3, t.sub(t.mul(blur.outputs[0], 1.5), bite)), 1.7 * dens)
        total = part if total is None else t.add(total, part)
        volume = volume or gg.outputs["Volume"]
    geo = t.new("GeometryNodeStoreNamedGrid", {"Volume": volume, "Name": "density", "Grid": total}, data_type="FLOAT").outputs[0]
    t.set(go.inputs[0], t.new("GeometryNodeSetMaterial", {"Geometry": geo, "Material": material}).outputs[0])
    return ng


def smoke_material(name, colour, aniso, glow=0.0):
    m, t, out = new_material(name)
    pv = t.new("ShaderNodeVolumePrincipled", {"Color": colour, "Density": 1.0, "Density Attribute": "density", "Anisotropy": aniso})
    if glow:
        t.set(pv.inputs["Emission Color"], colour)
        t.set(pv.inputs["Emission Strength"], t.mul(t.new("ShaderNodeVolumeInfo").outputs["Density"], glow))
    t.set(out.inputs["Volume"], pv.outputs[0])
    return m


class Smoke:
    """Smoke volumes refilled every frame. `kinds`: {number: (name, colour, anisotropy[, glow])}; everything in metres, in `parent`'s frame."""

    def __init__(self, kinds, parent=None):
        self.objs = {}
        for kind, (name, *look) in kinds.items():
            mat = smoke_material(name, *look)
            for b in range(len(R_EDGES) - 1):
                r_mid = math.sqrt(max(R_EDGES[b], 0.3) * min(R_EDGES[b + 1], 3000.0))
                levels = [0.7 / (2 * r_mid) * s for s in (0.12, 0.35, 1.0)]  # a lobe is about half its puff, whose sigma it keeps
                ob = bpy.data.objects.new(f"{name} {b}", bpy.data.meshes.new(f"{name} {b}"))
                bpy.context.scene.collection.objects.link(ob)
                ob.parent = parent
                ob.modifiers.new("volume", "NODES").node_group = points_gn(ob.name, levels, mat, r_mid)
                self.objs[(kind, b)] = (ob, np.array(levels))

    def fill(self, pos, rad, sig, kind, eye, fov, clock, floor=0.5):
        """puffs: positions, radii, extinctions (1/m), kinds; eye and vertical fov (deg) set how fine the voxels need to be"""
        bucket = np.clip(np.searchsorted(R_EDGES, rad, side="right") - 1, 0, len(R_EDGES) - 2)
        px = 2 * math.tan(math.radians(fov) / 2) / 1080
        far = np.linalg.norm(pos - np.asarray(eye), axis=1)
        for (k, b), (ob, levels) in self.objs.items():
            sel = (kind == k) & (bucket == b) & (sig > levels[0] * 0.3)
            me = ob.data
            me.clear_geometry()
            n = int(sel.sum())
            if n < len(levels):
                n = 0
            if n:
                me.vertices.add(n)
                me.vertices.foreach_set("co", pos[sel].astype(np.float32).ravel())
                lev = np.abs(np.log(sig[sel])[:, None] - np.log(levels)[None, :]).argmin(1)
                for j in set(range(len(levels))) - set(lev.tolist()):  # a level without points has no grid, and adding no grid empties the sum
                    lev[np.bincount(lev, minlength=len(levels))[lev].argmax()] = j
                for name, v in (("radius", rad[sel]), ("level", lev)):  # clear_geometry drops the attributes
                    (me.attributes.get(name) or me.attributes.new(name, "FLOAT", "POINT")).data.foreach_set("value", v.astype(np.float32))
                nodes = ob.modifiers[0].node_group.nodes
                nodes["time"].outputs[0].default_value = clock * 0.06
                # voxels no finer than 3 px of a 1080p frame where the cloud is near, nor than a fifth of its typical lobe
                vox = max(3 * px * float(np.percentile(far[sel], 10)), float(np.median(rad[sel])) / 5, floor)
                nodes["voxel"].outputs[0].default_value = vox
                if DEBUG:
                    print(f"smoke {ob.name}: {n} points, voxel {vox:.2f} m", flush=True)
            ob.hide_render = n == 0
            me.update()


class Lobes:
    """Each puff is a cluster: a core and lobes round it, which is what gives smoke its cauliflower shape."""

    def __init__(self, rng, count, lobes=14):
        g = rng.normal(size=(count, lobes, 3))
        self.dir = g / np.linalg.norm(g, axis=2, keepdims=True)
        self.r = rng.uniform(0.22, 0.55, (count, lobes))  # share of the puff's radius
        self.n = lobes

    def split(self, live, pos, rad, sig, kind):
        lr = self.r[live]
        lobes = (pos[:, None] + self.dir[live] * (rad[:, None] * (1.12 - lr))[..., None]).reshape(-1, 3)
        rep = [np.repeat(a, self.n) for a in (sig, kind)]
        return (np.concatenate([pos, lobes]), np.concatenate([rad * 0.62, (rad[:, None] * lr).ravel()]),
                np.concatenate([sig, rep[0]]), np.concatenate([kind, rep[1]]))


# ================================================================ render
DEBUG = False


def film_size(prefix):
    return tuple(int(v) for v in os.environ.get(prefix + "_SIZE", "1920x1080").split("x"))


def cycles_settings(prefix, shutter=0.4):
    global DEBUG
    DEBUG = bool(os.environ.get(prefix + "_DEBUG"))
    scene = bpy.context.scene
    wide, high = film_size(prefix)
    samples = int(os.environ.get(prefix + "_SAMPLES", "128"))
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    want = os.environ.get(prefix + "_DEVICE", "auto").upper()
    device = "CPU"
    for kind in (["OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"] if want == "AUTO" else ([] if want == "CPU" else [want])):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        (prefs.refresh_devices if hasattr(prefs, "refresh_devices") else prefs.get_devices)()
        devs = [x for x in prefs.devices if x.type == kind]
        if devs:
            for x in prefs.devices:
                x.use = x.type == kind
            scene.cycles.device = "GPU"
            device = f"{kind}: {', '.join(x.name for x in devs)}"
            break
    cy = scene.cycles
    cy.samples = samples
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.015
    cy.use_denoising = True
    cy.denoiser = "OPENIMAGEDENOISE"
    try:
        cy.denoising_use_gpu = True
    except AttributeError:
        pass
    cy.use_animated_seed = True
    cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces, cy.transparent_max_bounces, cy.volume_bounces = 8, 3, 3, 16, 1
    cy.sample_clamp_indirect = 8
    cy.volume_biased = True  # ray marching; null scattering is several times slower with this many overlapping clouds
    cy.volume_step_rate = 2.0
    cy.volume_max_steps = 128
    scene.render.use_persistent_data = True
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = shutter
    scene.render.motion_blur_position = "START"
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = wide, high, 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "16"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    for m in bpy.data.materials:  # light comes from the lamps and the sky, not from every glowing surface
        m.cycles.emission_sampling = "NONE"
    print(f"device {device}; {samples} spp at {wide}x{high}", flush=True)


def frame_list(prefix, nf, fps):
    spec = os.environ.get(prefix + "_TIMES")
    if spec:
        return sorted({min(nf - 1, round(float(s) * fps)) for s in spec.split(",")})
    spec = os.environ.get(prefix + "_FRAMES", "all")
    if spec == "all":
        return list(range(nf))
    if spec.startswith("every:"):
        return list(range(0, nf, int(spec[6:])))
    if "-" in spec and "," not in spec:
        a, b = spec.split("-")
        return list(range(int(a), min(nf - 1, int(b)) + 1))
    return [int(s) for s in spec.split(",")]


def render_film(prefix, nf, fps, default_out, update, describe=lambda f: ""):
    """Render every asked-for frame that is neither on disk nor claimed; update(f) refills what is not keyed."""
    out = ROOT / os.environ.get(prefix + "_OUT", default_out)
    out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    for f in frame_list(prefix, nf, fps):
        png, lock, tmp = out / f"{f:04d}.png", out / f"{f:04d}.lock", out / f"{f:04d}.tmp.png"
        if png.exists():
            continue
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            continue
        try:
            t0 = time.time()
            scene.frame_set(f)
            update(f)
            bpy.context.view_layer.update()  # builds the smoke grids here, so the times below tell building from rendering
            t1 = time.time()
            scene.render.filepath = str(tmp)
            bpy.ops.render.render(write_still=True)
            os.replace(tmp, png)
            print(f"frame {f} (film {f / fps:.2f} s{describe(f)}): setup {t1 - t0:.1f} s, render {time.time() - t1:.1f} s", flush=True)
        finally:
            lock.unlink(missing_ok=True)


# ================================================================ outdoors: a photographed sky and the haze that goes with it
def hdri_world(path, target_az, strength=1.0):
    """The HDRI as world, turned so its sun stands at `target_az` (radians from +x, in Blender's frame); its own elevation is kept.
    Returns the sun's direction and the horizon's colour away from and toward it, for haze that meets the sky."""
    scene = bpy.context.scene
    hdr = bpy.data.images.load(str(path), check_existing=True)
    probe = hdr.copy()
    probe.scale(512, 256)
    px = np.empty(512 * 256 * 4, np.float32)
    probe.pixels.foreach_get(px)
    px = px.reshape(256, 512, 4)[..., :3]
    lum = px @ np.array([0.2126, 0.7152, 0.0722])
    vj, ui = np.unravel_index(np.argmax(lum), lum.shape)
    az, el = (0.5 - (ui + 0.5) / 512) * 2 * math.pi, ((vj + 0.5) / 256 - 0.5) * math.pi
    band = px[int(256 * 0.505):int(256 * 0.55)]
    horizon, sunward = band.reshape(-1, 3).mean(0), band[:, max(0, ui - 20):ui + 20].reshape(-1, 3).mean(0)
    bpy.data.images.remove(probe)
    world = bpy.data.worlds.new("sky")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes.clear()
    t = Tree(world.node_tree)
    m = t.new("ShaderNodeMapping", {"Rotation": (0, 0, az - target_az)})
    t.set(m.inputs["Vector"], t.new("ShaderNodeTexCoord").outputs["Generated"])
    env = t.new("ShaderNodeTexEnvironment", image=hdr, interpolation="Cubic")
    t.set(env.inputs[0], m.outputs[0])
    bg = t.new("ShaderNodeBackground", {"Color": env.outputs[0], "Strength": strength})
    t.set(t.new("ShaderNodeOutputWorld").inputs["Surface"], bg.outputs[0])
    world.cycles.sampling_method = "MANUAL"
    world.cycles.sample_map_resolution = 4096
    sun = Vector((math.cos(el) * math.cos(target_az), math.cos(el) * math.sin(target_az), math.sin(el)))
    print(f"sky: sun {math.degrees(el):.1f} deg up, peak {lum.max():.0f}, horizon {horizon.round(3)}", flush=True)
    return sun, horizon, sunward


def haze_over(t, shader, sun, horizon, sunward, reach):
    """Mix a surface toward the horizon sky with distance (`reach` metres for 1/e), brighter toward the sun."""
    geo = t.new("ShaderNodeNewGeometry")
    h = t.sub(1.0, t.math("EXPONENT", t.mul(t.new("ShaderNodeCameraData").outputs["View Distance"], -1.0 / reach)))
    toward = t.pw(t.mx(t.vm("DOT_PRODUCT", t.vm("SCALE", geo.outputs["Incoming"], scale=-1.0), tuple(sun)), 0.0), 6.0)
    em = t.new("ShaderNodeEmission", {"Color": t.rgb(toward, (*map(float, horizon), 1), (*(float(v) * 1.15 for v in sunward), 1)), "Strength": 1.0})
    return t.shmix(h, shader, em.outputs[0])
