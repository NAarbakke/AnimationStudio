"""The Burevestnik ConOps film (site/src/conops/main.js, conops.html) rendered in Cycles: 180 s from the launch site on Novaya
Zemlya to the cruise over the far coast, with a photographed sky, scanned rock, snow and concrete, real smoke volumes, glowing
exhaust, and the cutaway of the notional engine.

    node video/x12/assets.js && node video/launch/assets.js     # CC0 scans and sky, shared with those films
    node video/conops/bake.js                                   # the film's choreography -> video/out/work/conops/bake
    npm run blender -- burevestnik/conops_film.py               # -> video/out/work/conops/frames/NNNN.png (24 fps)
    node video/tools/cycles-finish.js conops                          # HUD, callouts and cards over the frames, encoded

The choreography, vehicle and launch site are the page's own, read back frame by frame; the terrain is the page's height function
with finer relief on top, the smoke is its puffs as volumes. Environment: CONOPS_SAMPLES, _DEVICE, _SIZE, _FRAMES, _TIMES, _OUT,
_DEBUG as in film_kit.py, and CONOPS_EXPOSURE (default 0.5). The scene's origin rides on the missile, which flies 31 km.
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shared"))
from film_kit import (Lobes, ROOT, Smoke, bake_keys, cycles_settings, empty, film_size, haze_over, hdri_world,  # noqa: E402
                      key_node_value, key_prop, key_transform, new_material, principled, render_film, with_cut_keys)

BAKE = ROOT / "video" / "out" / "work" / "conops" / "bake"
SCANS = ROOT / "video" / "out" / "work" / "x12" / "assets"
CONCRETE = ROOT / "video" / "out" / "work" / "launch" / "assets"
S = json.loads((BAKE / "scene.json").read_text())
FPS, NF, LAY = S["fps"], S["frames"], S["layout"]
FR = np.fromfile(BAKE / "frames.bin", np.float32).reshape(NF, S["frameFloats"]).astype(float)
WIDE, HIGH = film_size("CONOPS")
RNG = np.random.default_rng(913)
X2 = S["X2"]
CUTS = [round(t * FPS) for t in (7.5, 15.5, 23.5, 37, 52, 66, 76, 86, 104, 135, 150, 158, 165)]
FRAMES = np.arange(NF, dtype=float)


def col(key, n=1):
    return FR[:, LAY[key]] if n == 1 else FR[:, LAY[key]:LAY[key] + n]


def b3(p):
    """three.js points (Y up) -> Blender (Z up)"""
    p = np.asarray(p, float)
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)


C4 = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def m4(e):
    return Matrix([[e[r + 4 * c] for c in range(4)] for r in range(4)])


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = FPS
scene.frame_start, scene.frame_end = 0, NF - 1
POS = b3(col("pos", 3))
WORLD = empty("world (moves against the missile)")
key_transform(WORLD, -POS, [(1, 0, 0, 0)] * NF, CUTS)
sun3 = S["sun"]
SKY = hdri_world(SCANS / "table_mountain_1_puresky_8k.hdr", math.atan2(-sun3[2], sun3[0]))
REACH = 21000.0

# ---------------------------------------------------------------- vehicle and launch site
raw = (BAKE / "meshes.bin").read_bytes()
MOVERS = []
for i, name in enumerate(S["movers"]):
    ob = empty(name)
    ms = [C4 @ m4(FR[f, LAY["movers"] + 16 * i:LAY["movers"] + 16 * i + 16]) @ C4.inverted() for f in range(NF)]
    key_transform(ob, [np.array(m.translation) - POS[f] for f, m in enumerate(ms)], [tuple(m.to_quaternion()) for m in ms], CUTS)
    MOVERS.append(ob)
VEHICLE = MOVERS[0]
CUTAWAY = {"skin", "nozzle", "black", "duct", "blade", "hot", "vessel", "shield", "fuel", "payload", "avionics"}
MATS = {}


def vehicle_material(key):
    if key in MATS:
        return MATS[key]
    m, t, out = new_material(key)
    spec = S["colours"].get(key, {"color": [0.003, 0.0035, 0.004], "rough": 0.6, "metal": 0.0})
    base, rough, metal = spec["color"], spec["rough"], spec["metal"]
    co = t.new("ShaderNodeTexCoord").outputs["Object"]
    vcol = t.new("ShaderNodeAttribute", attribute_name="Col").outputs["Color"]
    if key == "booster":
        base = [v * 1.9 for v in base]  # the page paints the pods darker, for its own exposure
    c = t.rgb(1.0, vcol, (*base, 1), "MULTIPLY")
    if key in ("skin", "wing", "booster", "kicker"):  # satin paint: faint mottling, fine orange peel, dust toward the tail
        n = t.noise(co, 3.0, 6.0, 0.65)
        c = t.rgb(t.mul(t.ss(0.45, 0.8, n), 0.22), c, (0.16, 0.13, 0.11, 1))
        peel = t.new("ShaderNodeBump", {"Strength": 0.08, "Distance": 0.001, "Height": t.noise(co, 220.0, 2.0)})
        b = principled(t, out, c, t.add(rough * 0.75, t.mul(n, 0.2)), metal, Normal=peel.outputs[0])
        t.set(b.inputs["Coat Weight"], 0.15)
        t.set(b.inputs["Coat Roughness"], 0.35)
    elif key in ("site", "rock"):  # painted steel, concrete and stone, by vertex colour; weathered in the shader
        n = t.noise(co, 1.3 if key == "site" else 2.5, 8.0, 0.65)
        c = t.rgb(t.mul(t.ss(0.5, 0.8, n), 0.35), c, (0.09, 0.07, 0.055, 1))
        bump = t.new("ShaderNodeBump", {"Strength": 0.25 if key == "site" else 0.9, "Distance": 0.004 if key == "site" else 0.08, "Height": t.noise(co, 14.0 if key == "site" else 4.0, 8.0, 0.7)})
        if key == "rock":
            c = t.rgb(1.0, c, (0.55, 0.55, 0.56, 1), "MULTIPLY")
        b = principled(t, out, c, t.add(rough - 0.12, t.mul(n, 0.24)), metal, Normal=bump.outputs[0])
    else:
        b = principled(t, out, c, rough, metal)
    if key == "fuel":
        t.set(b.inputs["Emission Color"], (1.0, 0.195, 0.023, 1))
        t.set(b.inputs["Emission Strength"], t.value(0.0, "glow"))
        key_node_value(m, "glow", np.where(col("fuel") > 0, col("fuel") * 5.5 - 0.41, 0.0))  # the page's glow is set for its own exposure
    if key == "nozGlow":
        e = t.new("ShaderNodeEmission", {"Color": (1.0, 0.36, 0.09, 1), "Strength": t.value(0.0, "glow")})
        t.set(out.inputs["Surface"], e.outputs[0])
        key_node_value(m, "glow", col("nozGlow", 3)[:, 0] * 12)
    if key in CUTAWAY:  # everything on the vehicle's right of the plane is cut away (the film's clipping plane)
        side = t.sep(t.new("ShaderNodeTexCoord", object=VEHICLE).outputs["Object"])[1]
        gone = t.math("GREATER_THAN", t.mul(side, -1.0), t.value(0.6, "cut"))
        key_node_value(m, "cut", col("cut"))
        surf = out.inputs["Surface"].links[0].from_socket
        t.set(out.inputs["Surface"], t.shmix(gone, surf, t.new("ShaderNodeBsdfTransparent").outputs[0]))
    MATS[key] = m
    return m


def baked_mesh(i, d):
    n, ni, o = d["verts"], d["inds"], d["offset"]
    P, N, K = (b3(np.frombuffer(raw, np.float32, n * 3, o + 12 * n * j).reshape(-1, 3)) if j < 2 else np.frombuffer(raw, np.float32, n * 3, o + 24 * n).reshape(-1, 3) for j in range(3))
    idx = np.frombuffer(raw, np.uint32, ni, o + 36 * n).astype(np.int32)
    me = bpy.data.meshes.new(f"{d['name']} {i}")
    me.vertices.add(n)
    me.vertices.foreach_set("co", P.astype(np.float32).ravel())
    me.loops.add(ni)
    me.loops.foreach_set("vertex_index", idx)
    me.polygons.add(ni // 3)
    me.polygons.foreach_set("loop_start", np.arange(0, ni, 3, dtype=np.int32))
    me.update(calc_edges=True)
    me.shade_smooth()
    if d["mat"] != "rock":
        me.normals_split_custom_set_from_vertices(N.tolist())
    ca = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    ca.data.foreach_set("color", np.concatenate([K, np.ones((n, 1))], 1).astype(np.float32).ravel())
    me.materials.append(vehicle_material(d["mat"]))
    return me


inner_hidden = (col("cut") > 0.598).astype(float)
ROCK_MESH = {}
for i, d in enumerate(S["meshes"]):
    me = baked_mesh(i, d)
    if d["mat"] == "rock":
        ROCK_MESH[i] = me
        continue
    ob = bpy.data.objects.new(me.name, me)
    scene.collection.objects.link(ob)
    ob.parent = WORLD if d["mover"] < 0 else MOVERS[d["mover"]]
    if d["inner"]:
        bake_keys(ob, "hide_render", inner_hidden, FRAMES, 0)


# ---------------------------------------------------------------- terrain: the film's height function (arctic.js) with finer relief
def ss(a, b, x):
    u = np.clip((x - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def shore1(z):
    return 1150 + 260 * np.sin(z * 0.0011) + 130 * np.sin(z * 0.0037 + 1) + 32 * np.sin(z * 0.013)


def shore2(z):
    return X2 + 800 * np.sin(z * 0.0006 + 0.5) + 300 * np.sin(z * 0.0021) + 65 * np.sin(z * 0.008)


def ridges(x, z):
    warp = np.sin(z * 0.00053 + np.sin(x * 0.00031)) * 0.8
    a = 0.5 + 0.5 * np.sin(x * 0.00071 + z * 0.00036 + warp + 0.8)
    b = 0.5 + 0.5 * np.sin(z * 0.0011 - x * 0.00024 + np.sin(x * 0.0009) * 0.7)
    return 0.16 + a * a * 0.6 + b * b * 0.2 + np.sin(x * 0.0031 + z * 0.0022) * np.sin(z * 0.0043 - x * 0.0015) * 0.04


def film_h(x, z):
    h1 = (12 + 5 * np.sin(x * 0.002 + 1.3) * np.sin(z * 0.003) + 2.4 * np.sin(x * 0.009 + z * 0.005) + 1.2 * np.sin(z * 0.025 - x * 0.018)
          + (ss(300, 4800, -x) * 750 + ss(1500, 5200, np.abs(z)) * 620) * ridges(x, z))
    r = np.clip((x - shore2(z)) / 2500, 0, 1)
    h2 = (8 + r * (60 + 55 * np.sin(x * 0.0011 + z * 0.0007) * np.sin(z * 0.0013 - x * 0.0004) + 22 * np.sin(x * 0.0047 + 0.7) * np.sin(z * 0.0051))
          + 6 * r * np.sin(x * 0.017 + z * 0.013) + r * ss(1800, 5800, np.abs(z)) * 900 * ridges(x, z))
    h = -22 + (h1 + 22) * (1 - ss(-38, 38, x - shore1(z)))
    h = h + (h2 - h) * ss(-48, 48, x - shore2(z))
    return h + (6 - h) * (1 - ss(85, 180, np.hypot(x + 15, z)))


LATTICE = np.random.default_rng(7).random((512, 512))


def vnoise(x, z):
    """smooth value noise, 0..1, one unit per lattice cell"""
    i, j = np.floor(x).astype(int), np.floor(z).astype(int)
    u, v = x - i, z - j
    u, v = u ** 3 * (u * (u * 6 - 15) + 10), v ** 3 * (v * (v * 6 - 15) + 10)
    g = lambda a, b: LATTICE[a % 512, b % 512]  # noqa: E731
    return (g(i, j) * (1 - u) + g(i + 1, j) * u) * (1 - v) + (g(i, j + 1) * (1 - u) + g(i + 1, j + 1) * u) * v


def relief(x, z, h):
    """what the page's smooth height function leaves out: hummocks on the flats, ridges and gullies on the mountains"""
    land = ss(0.5, 8, h) * ss(95, 260, np.hypot(x + 15, z))
    hum = sum(0.5 ** k * (vnoise(x * 2 ** k / 46 + 9 * k, z * 2 ** k / 46) - 0.5) for k in range(4)) * 1.6
    rid = np.zeros_like(h)
    amp, sharp = 1.0, np.ones_like(h)
    for k in range(6):  # ridged multifractal: each octave weighted by the last, so detail gathers on the crests
        n = (1 - np.abs(2 * vnoise(x * 2 ** k / 1100 + 31 * k, z * 2 ** k / 1100 + 17 * k) - 1)) ** 2 * sharp
        rid, sharp, amp = rid + n * amp, np.clip(n * 1.6, 0, 1), amp * 0.5
    return land * (hum + (rid - 0.75) * 0.42 * np.maximum(h - 70, 0) * ss(70, 350, h))


def height(x, z):
    h = film_h(x, z)
    return h + relief(x, z, h)


def spaced(knots):
    """positions whose spacing is interpolated between (position, step) knots"""
    out = [knots[0][0]]
    ks, st = np.array([k[0] for k in knots]), np.array([k[1] for k in knots])
    while out[-1] < ks[-1]:
        out.append(out[-1] + float(np.interp(out[-1], ks, st)))
    return np.array(out)


gx = spaced([(-11000, 60), (-2000, 22), (-250, 4), (250, 4), (1600, 10), (3500, 120), (19500, 120), (20800, 8), (24200, 5), (24900, 5), (32000, 9), (40000, 60), (62000, 150)])
half = spaced([(0, 4), (220, 4), (700, 12), (2500, 30), (6000, 55), (16000, 160)])
gz = np.concatenate([-half[:0:-1], half])
path_z = np.interp(gx, np.maximum.accumulate(col("pos", 3)[:, 0]), col("pos", 3)[:, 2])  # the fine strip follows the flight path
X, Z = gx[:, None] + 0 * gz[None, :], path_z[:, None] + gz[None, :]
H = height(X, Z)
nx, nz = H.shape
ii, jj = np.meshgrid(np.arange(nx - 1), np.arange(nz - 1), indexing="ij")
q = (ii * nz + jj).ravel()
quads = np.stack([q, q + 1, q + nz + 1, q + nz], -1)  # z3 grows toward -y: this order faces up
quads = quads[H.ravel()[quads].max(1) > -6]
used = np.unique(quads)
remap = np.full(nx * nz, -1, np.int32)
remap[used] = np.arange(len(used))
co = np.stack([X.ravel(), -Z.ravel(), H.ravel()], -1)[used]


def grid_object(name, co_, quads_, mat):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co_))
    me.vertices.foreach_set("co", co_.astype(np.float32).ravel())
    me.loops.add(quads_.size)
    me.loops.foreach_set("vertex_index", quads_.astype(np.int32).ravel())
    me.polygons.add(len(quads_))
    me.polygons.foreach_set("loop_start", np.arange(0, quads_.size, 4, dtype=np.int32))
    me.update(calc_edges=True)
    me.shade_smooth()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    ob.parent = WORLD
    return ob


def ground_material():
    """scanned rock, scree, tundra and snow by height and slope; the concrete apron and access road of the launch site"""
    m, t, out = new_material("arctic ground")
    co_ = t.new("ShaderNodeTexCoord").outputs["Object"]
    x, y, z = t.sep(co_)
    up = t.sep(t.new("ShaderNodeNewGeometry").outputs["Normal"])[2]
    dist = t.new("ShaderNodeCameraData").outputs["View Distance"]
    near = t.ss(450.0, 60.0, dist)

    def scan(folder, stem, tile, kind="diffuse"):
        node = t.new("ShaderNodeTexImage", image=bpy.data.images.load(str(folder / f"{stem}_{kind}_4k.jpg"), check_existing=True), projection="BOX" if stem == "rock_face_03" else "FLAT")
        node.projection_blend = 0.25
        if kind != "diffuse":
            node.image.colorspace_settings.name = "Non-Color"
        t.set(node.inputs[0], t.vm("SCALE", co_, scale=1.0 / tile))
        return node.outputs["Color"]

    grey = lambda c, sat, val: t.new("ShaderNodeHueSaturation", {"Saturation": sat, "Value": val, "Color": c}).outputs["Color"]  # noqa: E731
    n_big, n_mid, n_sm = t.noise(co_, 1 / 420.0, 4.0, 0.55), t.noise(co_, 1 / 60.0, 5.0, 0.6), t.noise(co_, 1 / 7.0, 5.0, 0.62)
    scree = t.rgb(near, grey(scan(SCANS, "aerial_rocks_04", 60.0), 0.4, 0.75), t.rgb(0.5, grey(scan(SCANS, "aerial_rocks_04", 60.0), 0.4, 0.75), grey(scan(SCANS, "aerial_rocks_04", 7.0), 0.4, 0.8)))
    face = t.rgb(0.5, grey(scan(SCANS, "aerial_rocks_04", 170.0), 0.35, 0.7), grey(scan(SCANS, "rock_face_03", 16.0), 0.35, 0.8), "OVERLAY")
    tundra = t.new("ShaderNodeHueSaturation", {"Hue": 0.47, "Saturation": 0.5, "Value": 0.5, "Color": t.rgb(near, scan(SCANS, "aerial_grass_rock", 97.0), scan(SCANS, "aerial_grass_rock", 14.0))}).outputs["Color"]
    c = t.rgb(t.mul(t.ss(0.42, 0.62, n_mid), t.ss(170.0, 60.0, z)), scree, tundra)
    c = t.rgb(t.ss(0.86, 0.66, up), c, face)
    # wind-combed snow: in the hollows low down, wider on the tops, none on the faces
    lie = t.add(t.add(t.mul(n_big, 0.9), t.mul(n_sm, 0.28)), t.mul(t.mn(z, 600.0), 0.0007))
    snow = t.mul(t.ss(0.60, 0.72, lie), t.ss(0.70, 0.90, up))
    c = t.rgb(snow, c, t.rgb(t.ss(120.0, 900.0, dist), scan(SCANS, "snow_field_aerial", 70.0), (0.62, 0.66, 0.71, 1)))
    wet = t.ss(3.2, 0.6, z)
    c = t.rgb(t.mul(wet, 0.75), c, (0.03, 0.032, 0.035, 1))
    # launch site (page: the apron round x = -8, the road running inland)
    pad = t.mul(t.ss(21.0, 19.6, t.math("ABSOLUTE", t.add(x, 8.0))), t.ss(15.0, 13.6, t.math("ABSOLUTE", y)))
    road = t.mul(t.ss(3.5, 3.0, t.math("ABSOLUTE", t.add(y, t.mul(4.0, t.math("SINE", t.mul(x, 0.004)))))), t.ss(-25.0, -27.0, x))
    hard = t.mx(pad, road)
    slab = t.mn(t.math("PINGPONG", x, 2.4), t.math("PINGPONG", y, 2.4))
    conc = t.rgb(t.mul(t.ss(0.03, 0.0, slab), 0.7), t.rgb(1.0, scan(CONCRETE, "concrete_floor_worn_001", 4.0), (0.62, 0.63, 0.64, 1), "MULTIPLY"), (0.03, 0.03, 0.03, 1))
    conc = t.rgb(t.mul(t.ss(0.5, 0.7, n_sm), 0.35), conc, t.rgb(1.0, scree, (0.7, 0.7, 0.7, 1), "MULTIPLY"))
    c = t.rgb(hard, c, conc)
    grain = t.add(t.mul(t.new("ShaderNodeRGBToBW", {"Color": c}).outputs[0], 0.5), t.mul(n_sm, 0.8))
    bump = t.new("ShaderNodeBump", {"Strength": t.lerp(t.lerp(0.6, 0.15, snow), 0.12, hard), "Distance": 0.5, "Height": grain})
    b = t.new("ShaderNodeBsdfPrincipled", {"Base Color": c, "Roughness": t.lerp(t.lerp(0.9, 0.35, wet), 0.6, snow), "Normal": bump.outputs[0]})
    t.set(out.inputs["Surface"], haze_over(t, b.outputs[0], *SKY, REACH))
    return m


grid_object("novaya zemlya", co, remap[quads], ground_material())
print(f"terrain: {len(co)} vertices, {len(quads)} faces", flush=True)

# the scattered rocks of the film, sat on the finer relief
rk = np.fromfile(BAKE / "rocks.bin", np.float32).astype(float)
at = 0
for r in S["rocks"]:
    M_, c_ = rk[at:at + 16 * r["count"]].reshape(-1, 16), rk[at + 16 * r["count"]:at + 17 * r["count"]]
    at += 17 * r["count"]
    lift = relief(M_[:, 12], M_[:, 14], film_h(M_[:, 12], M_[:, 14]))
    for e, dy in zip(M_, lift):
        ob = bpy.data.objects.new("rock", ROCK_MESH[r["mesh"]])
        scene.collection.objects.link(ob)
        e[13] += dy
        ob.parent = WORLD
        ob.matrix_local = C4 @ m4(e) @ C4.inverted()


# ---------------------------------------------------------------- the Barents and Kara seas
def sea_material():
    m, t, out = new_material("sea")
    co_ = t.new("ShaderNodeTexCoord").outputs["Object"]
    d = t.new("ShaderNodeCameraData").outputs["View Distance"]
    w = t.value(0.0, "time")
    key_node_value(m, "time", col("m") * 0.35)
    along = t.vm("MULTIPLY", co_, (1.0, 0.55, 1.0))  # crests lie across the wind
    swell, chop, fine = t.noise(along, 1 / 38.0, 3.0, 0.5, w=t.mul(w, 0.6)), t.noise(along, 1 / 7.0, 4.0, 0.55, w=w), t.noise(co_, 1 / 1.1, 3.0, 0.6, w=t.mul(w, 2.5))
    hgt = t.add(t.add(t.mul(swell, 2.2), t.mul(t.mul(chop, 0.75), t.ss(9000.0, 1500.0, d))), t.mul(t.mul(fine, 0.09), t.ss(700.0, 60.0, d)))
    bump = t.new("ShaderNodeBump", {"Strength": 1.0, "Distance": 1.0, "Height": hgt})
    # waves too small to see still spread the reflection: rougher with distance
    water = t.new("ShaderNodeBsdfPrincipled", {"Base Color": (0.006, 0.017, 0.022, 1), "IOR": 1.33, "Roughness": t.lerp(0.07, 0.3, t.ss(150.0, 7000.0, d)), "Normal": bump.outputs[0]})
    caps = t.mul(t.ss(0.60, 0.69, t.add(t.mul(chop, 0.75), t.mul(swell, 0.28))), t.ss(0.42, 0.62, t.noise(co_, 1.2, 5.0, 0.7, w=w)))
    foam = t.new("ShaderNodeBsdfDiffuse", {"Color": (0.72, 0.76, 0.78, 1)})
    t.set(out.inputs["Surface"], haze_over(t, t.shmix(t.mul(caps, 0.8), water.outputs[0], foam.outputs[0]), *SKY, REACH))
    return m


sx, sy = np.linspace(-60000, 120000, 61), np.linspace(-80000, 80000, 55)
SX, SY = np.meshgrid(sx, sy, indexing="ij")
i_, j_ = np.meshgrid(np.arange(60), np.arange(54), indexing="ij")
q = (i_ * 55 + j_).ravel()
grid_object("sea", np.stack([SX.ravel(), SY.ravel(), 0 * SX.ravel()], -1), np.stack([q, q + 55, q + 56, q + 1], -1), sea_material())


# ---------------------------------------------------------------- exhaust: glowing volumes along each nozzle's -x (page: makePlume)
def plume_material():
    m, t, out = new_material("exhaust")
    x, y, z = t.sep(t.new("ShaderNodeTexCoord").outputs["Object"])
    u = t.mn(t.mx(t.mul(x, -1.0), 0.0), 1.0)
    prof = t.div(t.add(0.55, t.mul(1.7, t.pw(u, 0.7))), 2.4)
    r = t.div(t.vm("LENGTH", t.xyz(y, z, 0.0)), prof)
    flick = t.noise(t.xyz(t.mul(y, 2.5), t.mul(z, 2.5), t.mul(u, 7.0)), 1.6, 3.0, 0.6, w=t.mul(t.attr("clock"), 40.0))
    fall = t.mul(t.math("EXPONENT", t.mul(u, -2.8)), t.ss(1.0, 0.55, u))
    body = t.mul(t.mul(t.sub(1.0, t.ss(0.35, 1.0, r)), fall), t.add(0.45, t.mul(flick, 1.1)))
    colour = t.rgb(t.math("EXPONENT", t.mul(u, -7.0)), (1.0, 0.36, 0.1, 1), (1.0, 0.78, 0.52, 1))
    em = t.new("ShaderNodeEmission", {"Color": colour, "Strength": t.mul(t.mul(body, t.attr("power")), t.attr("gain"))})
    t.set(out.inputs["Volume"], em.outputs[0])
    return m


flame_m = plume_material()


def plume(name, parent, x0, length, rad, power, gain):
    n = 32
    vs = [(x_, math.cos(2 * math.pi * k / n), math.sin(2 * math.pi * k / n)) for k in range(n) for x_ in (0.0, -1.0)]
    fs = [(2 * k, 2 * ((k + 1) % n), 2 * ((k + 1) % n) + 1, 2 * k + 1) for k in range(n)] + [tuple(2 * k for k in range(n))[::-1], tuple(2 * k + 1 for k in range(n))]
    me = bpy.data.meshes.new(name)
    me.from_pydata(vs, [], fs)
    bm_ = bmesh.new()  # a volume needs every face pointing out
    bm_.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm_, faces=bm_.faces)
    bm_.to_mesh(me)
    bm_.free()
    me.materials.append(flame_m)
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    ob.parent = parent
    ob.location = (x0, 0, 0)
    ob.visible_shadow = False
    wide = rad * 2.4
    bake_keys(ob, "scale", np.stack([length, np.full(NF, wide), np.full(NF, wide)], 1), FRAMES)
    key_prop(ob, "power", power)
    key_prop(ob, "clock", col("m"))
    ob["gain"] = gain / rad
    bake_keys(ob, "hide_render", (power < 0.004).astype(float), FRAMES, 0)


const = lambda v: np.full(NF, float(v))  # noqa: E731
plume("kicker flame", MOVERS[6], -1.78, const(8), 0.26, col("kick"), 22.0)
plume("booster flame a", MOVERS[7], -2.72, const(7), 0.14, col("srb0"), 22.0)
plume("booster flame b", MOVERS[8], -2.72, const(7), 0.14, col("srb1"), 22.0)
plume("jet", VEHICLE, -9.51 / 2 - 0.2, col("jetLen"), 0.15, col("jet"), 5.0)
lamp = bpy.data.objects.new("flame light", bpy.data.lights.new("flame light", "POINT"))
scene.collection.objects.link(lamp)
lamp.data.color, lamp.data.shadow_soft_size = (1.0, 0.6, 0.3), 0.5
key_transform(lamp, b3(col("glowPos", 3)) - POS, [(1, 0, 0, 0)] * NF, CUTS)
bake_keys(lamp.data, "energy", col("glow") * 1800.0, FRAMES)

# ---------------------------------------------------------------- smoke: the film's puffs (page: puffs, smoke.update)
PUFFS = np.fromfile(BAKE / "puffs.bin", np.float32).reshape(-1, 14).astype(float)
# the page's trail puffs are born metres apart at speed, which a billboard hides and a volume does not: fill in between them
_a, _b = PUFFS[:-1], PUFFS[1:]
_next = ((_a[:, 12] == 1) | (_a[:, 13] > 1.2)) & (_a[:, 12] == _b[:, 12]) & (_a[:, 13] == _b[:, 13]) & (_b[:, 0] - _a[:, 0] > 0.01) & (_b[:, 0] - _a[:, 0] < 0.05) & (np.linalg.norm(_b[:, 1:4] - _a[:, 1:4], axis=1) < 16)
PUFFS = np.concatenate([PUFFS, *(_a[_next] + (_b - _a)[_next] * k / 5 for k in range(1, 5))])
LOBES = Lobes(RNG, len(PUFFS), 12)
WIND = np.array(S["wind"])
SMOKE = Smoke({0: ("smoke", (0.88, 0.87, 0.86, 1), 0.4), 1: ("dust", (0.55, 0.47, 0.38, 1), 0.3), 2: ("activation gas", (0.6, 0.38, 1.0, 1), 0.2, 1.2)}, WORLD)


def puffs_at(m):
    """positions (m, Blender), radii, extinctions and kinds of the puffs alive at mission time m"""
    age = m - PUFFS[:, 0]
    live = (age >= 0) & (age <= PUFFS[:, 10])
    P, age = PUFFS[live], age[live]
    tau, s0, grow, life, a, tint = P[:, 7], P[:, 8], P[:, 9], P[:, 10], P[:, 11], P[:, 13]
    pos = P[:, 1:4] + P[:, 4:7] * (tau * (1 - np.exp(-age / tau)))[:, None] + WIND * (age * np.where(tint > 1.2, 0.2, 1.0))[:, None]
    pos[:, 1] += age * 0.5
    size = s0 + grow * np.sqrt(age) + 0.25 * age
    if len(P):
        pos[:, 1] = np.maximum(pos[:, 1], height(pos[:, 0], pos[:, 2]) + size * 0.45)
    alpha = a * ss(0.02, 0.16, age)  # condenses behind the flame rather than in it
    alpha *= (1 - ss(life * 0.45, life, age))
    rad = size * 0.62
    sig = -np.log(1 - np.minimum(alpha, 0.95)) * 1.5 / (2 * rad) * np.where(tint > 1.2, 1.1, 1.0)
    kind = np.where(tint > 1.2, 2, np.where(tint > 0.5, 1, 0))
    return LOBES.split(live, b3(pos), rad, sig, kind)


# ---------------------------------------------------------------- camera
cam_data = bpy.data.cameras.new("camera")
CAM = bpy.data.objects.new("camera", cam_data)
scene.collection.objects.link(CAM)
scene.camera = CAM
cam_data.sensor_fit, cam_data.sensor_height, cam_data.sensor_width = "VERTICAL", 24.0, 24.0 * WIDE / HIGH
cam_data.clip_end = 90000
cams = [C4 @ m4(FR[f, LAY["cam"]:LAY["cam"] + 16]) for f in range(NF)]
EYE = np.array([m.translation for m in cams])
key_transform(CAM, EYE - POS, [tuple(m.to_quaternion()) for m in cams], CUTS)
fov = col("fov")
subject = np.where((FRAMES / FPS < 15.5)[:, None], b3([0, 9.4, 0]), POS)  # the canister until the shot that sees it leave
dist = np.linalg.norm(subject - EYE, axis=1)
cam_data.dof.use_dof = True
cam_data.dof.aperture_blades = 7
for path, v in (("lens", 12.0 / np.tan(np.radians(fov) / 2)), ("dof.focus_distance", dist), ("clip_start", np.minimum(col("near"), 1.0)),
                ("dof.aperture_fstop", np.where(dist < 60, 5.6, 11.0))):
    f2, v2 = with_cut_keys(FRAMES, v, CUTS)
    bake_keys(cam_data, path, v2, f2)

cycles_settings("CONOPS")
scene.view_settings.exposure = float(os.environ.get("CONOPS_EXPOSURE", "0.5"))
scene.cycles.transparent_max_bounces = 32


def update(f):
    SMOKE.fill(*puffs_at(FR[f, LAY["m"]]), eye=EYE[f], fov=fov[f], clock=f / FPS, floor=0.15)


render_film("CONOPS", NF, FPS, "video/out/work/conops/frames", update, lambda f: f", mission {FR[f, LAY['m']]:+.2f} s")
