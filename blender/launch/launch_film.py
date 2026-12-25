"""The launch film (site/src/launch/main.js, index.html) rendered in Cycles: twilight on the pad, ignition, liftoff, the climb into
sunlight, staging, fairing separation and orbit, with real smoke and steam, engine plumes as glowing volumes, floodlit haze,
and the Earth from altitude.

    node video/launch/assets.js                      # sky-free assets: Earth maps (CC BY 4.0, Solar System Scope), pad scans (CC0)
    npm run blender -- launch/launch_film.py         # -> video/out/work/launch/frames/NNNN.png (24 fps, about 142 s)
    bash video/tools/render-server.sh blender/launch/launch_film.py video/out/work/launch/frames     # on a GPU server

Nothing is baked from the page: its mission is a set of pure functions (trajectory, staging, camera shots, the playback warp)
and they are ported here as they are. The page draws particles at random; here every smoke puff is born from a seeded list and
placed in closed form, so any frame renders on its own. Units: the page works in km in three.js's frame (+y up at the pad,
+x downrange east); here metres, Blender's frame (x, -z, y). The scene keeps its origin on the rocket (everything else rides
an empty that moves the other way), so the vehicle stays precise 1500 km downrange.

Environment: LAUNCH_SAMPLES, _DEVICE, _SIZE, _FRAMES, _TIMES, _OUT, _DEBUG as in film_kit.py, and
    LAUNCH_EXPOSURE   added to the per-shot exposure (default 0)
    LAUNCH_NOHAZE     leave out the night haze (quicker tests)
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shared"))
from film_kit import (Lobes, Smoke, Tree, bake_keys, box3, cycles_settings, cylinder3, emissive_material, empty, film_size,  # noqa: E402
                      key_node_value, key_prop, key_transform, lv, merge, mesh_object, new_material, principled, render_film,
                      simple_material, sphere_object, with_cut_keys)

ROOT = Path(__file__).resolve().parent.parent.parent
WORK = ROOT / "video" / "out" / "work" / "launch"
ASSETS = WORK / "assets"
WIDE, HIGH = film_size("LAUNCH")
FPS = 24
RNG = np.random.default_rng(20261212)

# ================================================================ the page's mission (three.js frame, km, s)
R = 6371.0
DEG = math.pi / 180
UP3, ZAX3 = Vector((0, 1, 0)), Vector((0, 0, 1))
EC3 = Vector((0, -R, 0))
SUN3 = Vector((math.cos(-7 * DEG), math.sin(-7 * DEG), 0.14)).normalized()  # 7 deg below the eastern horizon
DECK = 8.0  # m: the rocket stands on an open launch table this far over the pad, so its flame has somewhere to go
T_START, T_IGN, T_MAXQ, T_MECO, T_SEP, T_SES, T_FAIR, T_SECO, T_END = -10, -3, 62, 150, 153, 158, 200, 520, 560


def smooth(a, b, x):
    u = min(1.0, max(0.0, (x - a) / (b - a)))
    return u * u * (3 - 2 * u)


def hs(t):
    if t <= 0:
        return 0.0, 0.0
    if t <= T_MECO:
        u = t / T_MECO
        return 70 * u * u, 90 * u ** 3.5
    if t <= T_SECO:
        u = (t - T_MECO) / (T_SECO - T_MECO)
        return 70 + 130 * (1 - (1 - u) ** 2), 90 + 370 * (2.1 * u + 1.9 * u ** 3)
    return 200.0, 90 + 370 * 4 + 7.8 * (t - T_SECO)


def pos3(t):
    h, s = hs(t)
    ph, r = s / R, R + h
    return Vector((r * math.sin(ph), r * math.cos(ph) - R, 0.0))


def vel3(t):
    t0 = max(t, 0.02)
    return (pos3(t0 + 0.02) - pos3(t0 - 0.02)) / 0.04


def dir3(t):
    v = vel3(t)
    return UP3.copy() if t <= 0.05 or v.length_squared < 1e-12 else v.normalized()


def radial(p):
    return (p - EC3).normalized()


def density(h):
    return math.exp(-h / 7)


def thrust1(t):
    if t < T_IGN or t > T_MECO:
        return 0.0
    if t < 0:
        return smooth(T_IGN, T_IGN + 1.6, t) * 0.92
    return 0.72 + 0.28 * (1 - smooth(50, 55, t) + smooth(71, 76, t)) if 50 < t < 76 else 1.0


def thrust2(t):
    return 0.0 if t < T_SES or t > T_SECO else smooth(T_SES, T_SES + 1.2, t)


WARP = [[-99, 1], [12, 1], [40, 5], [60, 5], [64, 2.5], [72, 6], [138, 6], [147, 1], [162, 1], [180, 5], [195, 2], [205, 2],
        [225, 28], [505, 28], [516, 2], [T_SECO + 2, 1], [999, 1]]


def warp_at(t):
    for i in range(1, len(WARP)):
        if t < WARP[i][0]:
            (t0, r0), (t1, r1) = WARP[i - 1], WARP[i]
            return r0 + (r1 - r0) * (t - t0) / (t1 - t0)
    return 1.0


# film time (real playback seconds) -> mission time, as the page plays it
_dr = 1 / 960
_sim, _t = [T_START], T_START
while _t < T_END:
    _t += warp_at(_t) * _dr
    _sim.append(_t)
SIM = np.array(_sim)
REAL_END = (len(SIM) - 1) * _dr
NF = int(REAL_END * FPS)


def sim_at(real):
    return float(np.interp(real / _dr, np.arange(len(SIM)), SIM))


def snapshot(t):
    p, v, d = pos3(t), vel3(t), dir3(t)
    return dict(p=p, v=v, d=d, q=UP3.rotation_difference(d))


SEP, FSEP = snapshot(T_SEP), snapshot(T_FAIR)


def vehicle(t):
    """placeVehicle(): the stack, the first stage after separation (ballistic, flipping) and the fairing halves; km, three frame"""
    p, v, d = pos3(t), vel3(t), dir3(t)
    q = UP3.rotation_difference(d)
    st = dict(rk=(p, q), p=p, v=v, d=d)
    if t < T_SEP:
        st["s1"] = (p, q)
    else:
        dt = t - T_SEP
        down = -radial(SEP["p"])
        c = SEP["p"] + SEP["d"] * 0.024 + SEP["v"] * dt + down * (0.5 * 0.0078 * dt * dt) + SEP["d"] * (-0.0015 * dt - 0.5 * 0.009 * max(0, t - T_SES) ** 2)
        q1 = Quaternion(ZAX3, smooth(T_SEP + 3, T_SEP + 18, t) * math.pi * 0.92 + dt * 0.004) @ SEP["q"]
        st["s1"] = (c - q1 @ Vector((0, 0.024, 0)), q1)
    fair = []
    for i in range(2):
        sgn = 1 if i == 0 else -1
        if t < T_FAIR:
            fair.append((p + d * 0.0612, q))
            continue
        dt = t - T_FAIR
        side = FSEP["q"] @ Vector((sgn, 0, 0))
        fp = FSEP["p"] + FSEP["d"] * 0.0612 + FSEP["v"] * dt + side * (0.004 * dt) + FSEP["d"] * (-0.5 * 0.008 * dt * dt) + radial(FSEP["p"]) * (-0.5 * 0.0085 * dt * dt)
        axis = FSEP["q"] @ Vector((0, 0, 1))
        fair.append((fp, Quaternion(axis, -sgn * min(dt * 0.45 + dt * dt * 0.02, 2.6)) @ FSEP["q"]))
    st["fair"] = fair
    return st


ASPECT = WIDE / HIGH


def look_at(eye, target, up):
    z = (eye - target).normalized()
    x = up.cross(z)
    if x.length < 1e-9:
        x = Vector((1, 0, 0)).cross(z)
    x.normalize()
    y = z.cross(x)
    return Matrix((x, y, z)).transposed()


def camera(t, real, st):
    """shot() plus the page's framing: aim at the vehicle, back off until it fits, keep 2 m over the ground, shake"""
    rPos, rDir = st["p"], st["d"]
    th1, h = thrust1(t), hs(t)[0]
    p = density(h)
    ph = t - T_START
    up = UP3.copy()
    if t < T_IGN - 0.5:
        a = -2.35 + ph * 0.028
        pos, tgt, fov, shake, sid = Vector((math.cos(a) * 0.3, 0.022 + ph * 0.001, math.sin(a) * 0.3)), Vector((-0.003, 0.036, 0)), 34, 0, 0
    elif t < 3.2:
        pos, tgt, fov, shake, sid = Vector((0.055, 0.004, 0.075)), Vector((0, 0.014 + max(0, t) * 0.004, 0)), 46, 1, 1
    elif t < 17:
        pos, tgt, fov, shake, sid = Vector((-0.55, 0.012, 0.8)), rPos + rDir * 0.03, 26 - smooth(3, 17, t) * 14, 0.35, 2
    elif t < 100:
        up = radial(rPos)
        dd = 0.11 + (t - 17) * 0.0004
        pos, tgt, fov, shake, sid = rPos + ZAX3 * dd - rDir * 0.05 - up * 0.012, rPos + rDir * 0.03, 38, 0.25 * th1, 3
    elif t < 146:
        pos, tgt, fov, shake, sid = Vector((-25, 0.6, 38)), rPos - rDir * 2.5, 16 - smooth(100, 146, t) * 4, 0, 4
    elif t < 172:
        up = radial(SEP["p"])
        pos = SEP["p"] + SEP["v"] * (t - T_SEP) + ZAX3 * 0.075 + SEP["d"] * 0.03 + up * 0.01
        s1p = st["s1"][0]
        tgt, fov, shake, sid = s1p.lerp(rPos, 0.65) + SEP["d"] * 0.03, 40, 0, 5
    elif t < 222:
        up = radial(rPos)
        pos, tgt, fov, shake, sid = rPos + ZAX3 * 0.055 + rDir * 0.045 + up * 0.012, rPos + rDir * 0.058, 42, 0, 6
    else:
        up = radial(rPos)
        pull = 0.5 if t < T_SECO else 0.5 * math.exp((t - T_SECO) * 0.2)
        pos, tgt, fov, shake, sid = rPos + ZAX3 * pull - rDir * (pull * 0.7) + up * (pull * 0.25), rPos + rDir * 0.02, 44, 0, 7
    lo, hi = (0.0 if t < T_SEP else 0.045), 0.076
    rad = (hi - lo) / 2 + 0.003
    tgt = rPos + rDir * ((lo + hi) / 2)
    half_v = fov * math.pi / 360
    half = min(half_v, math.atan(math.tan(half_v) * ASPECT))
    off = pos - tgt
    off.length = max(off.length, 1.15 * rad / math.sin(half))
    eye = tgt + off
    g_alt = (eye - EC3).length - R
    if g_alt < 0.002 - DECK / 1000:
        eye += radial(eye) * (0.002 - DECK / 1000 - g_alt)
    noz = st["s1"][0] + st["s1"][1] @ Vector((0, -0.008, 0))
    if shake > 0:
        amp = shake * th1 * p * 0.0009 * min(1, 0.15 / max((eye - noz).length, 1e-6))
        eye = eye + Vector((amp * (math.sin(real * 47) + math.sin(real * 91) * 0.5), amp * (math.sin(real * 53 + 1) + math.sin(real * 79) * 0.5), 0))
    return dict(eye=eye, rot=look_at(eye, tgt, up), fov=fov, shot=sid, tgt=tgt, noz=noz)


# ================================================================ three.js (km) -> Blender (m)
C3 = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))


def bm(p3):
    """a three.js point in km as Blender metres"""
    return C3 @ (p3 * 1000.0)


def brot(q3):
    return C3 @ q3.to_matrix() @ C3.transposed()


# ================================================================ per-frame state of the whole film
print(f"launch film: {REAL_END:.1f} s, {NF} frames at {FPS} fps", flush=True)
FR = []
for f in range(NF):
    real = f / FPS
    t = sim_at(real)
    st = vehicle(t)
    cam = camera(t, real, st)
    FR.append(dict(t=t, real=real, st=st, cam=cam))
SHOT = np.array([d["cam"]["shot"] for d in FR])
CUTS = [f for f in range(1, NF) if SHOT[f] != SHOT[f - 1]]
ORIGIN = [bm(d["st"]["p"]) for d in FR]  # the scene's origin rides on the rocket
print(f"cuts at frames {CUTS}", flush=True)

# ================================================================ scene
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = FPS
scene.frame_start, scene.frame_end = 0, NF - 1
WORLD = empty("world (moves against the rocket)")
key_transform(WORLD, [-o for o in ORIGIN], [(1, 0, 0, 0)] * NF, CUTS)
SUN_B = (C3 @ SUN3).normalized()

# ---------------------------------------------------------------- sky: physical, seen from wherever the camera is
world = bpy.data.worlds.new("sky")
scene.world = world
world.use_nodes = True
world.node_tree.nodes.clear()
wt = Tree(world.node_tree)
wtc = wt.new("ShaderNodeTexCoord").outputs["Generated"]
wmap = wt.new("ShaderNodeMapping")
wmap.name = "turn"
wt.set(wmap.inputs["Vector"], wtc)
sky = wt.new("ShaderNodeTexSky", sky_type="MULTIPLE_SCATTERING")
sky.name = "sky"
sky.sun_disc = True
sky.sun_size = math.radians(0.545)
sky.sun_intensity = 1.0
sky.air_density, sky.aerosol_density, sky.ozone_density = 1.0, 1.4, 1.0
wt.set(sky.inputs[0], wmap.outputs[0])
# stars and the Milky Way, only where the sky is dark, and only for the camera (they would only add noise as light)
vor = wt.new("ShaderNodeTexVoronoi", {"Vector": wtc, "Scale": 380.0, "Randomness": 1.0}, feature="F1")
star = wt.mul(wt.pw(wt.sub(1.0, wt.ss(0.0, 0.06, vor.outputs["Distance"])), 6.0), wt.pw(wt.new("ShaderNodeTexWhiteNoise", {"Vector": vor.outputs["Position"]}).outputs["Value"], 18.0))
band = wt.math("EXPONENT", wt.mul(-1.0, wt.pw(wt.mul(wt.vm("DOT_PRODUCT", wtc, (0.35, 0.76, 0.55)), 4.5), 2.0)))
mw = wt.mul(wt.mul(band, wt.noise(wt.vm("SCALE", wtc, scale=5.0), 1.0, 6.0, 0.6)), 0.012)
sky_lum = wt.vm("DOT_PRODUCT", sky.outputs[0], (0.2126, 0.7152, 0.0722))
dark = wt.sub(1.0, wt.ss(0.0004, 0.01, sky_lum))
stars = wt.mul(wt.add(wt.mul(star, 0.9), mw), wt.mul(dark, wt.new("ShaderNodeLightPath").outputs["Is Camera Ray"]))
scol = wt.rgb(1.0, sky.outputs[0], wt.xyz(stars, stars, wt.mul(stars, 1.15)), "ADD")
bg = wt.new("ShaderNodeBackground", {"Color": scol, "Strength": wt.value(1.0, "strength")})
wt.set(wt.new("ShaderNodeOutputWorld").inputs["Surface"], bg.outputs[0])
world.cycles.sampling_method = "MANUAL"
world.cycles.sample_map_resolution = 2048

# the sky texture assumes +Z up: turn it so the camera's local vertical is up, and set the sun's angles in that frame
sky_rot, sun_el, sun_az, sky_alt = [], [], [], []
for d in FR:
    eye = d["cam"]["eye"]
    upc = (C3 @ radial(eye)).normalized()
    q = upc.rotation_difference(Vector((0, 0, 1)))
    sky_rot.append(q.to_euler("XYZ"))
    s = q @ SUN_B
    sun_el.append(math.asin(max(-1, min(1, s.z))))
    sun_az.append(math.atan2(s.x, s.y))
    sky_alt.append(min(max(((eye - EC3).length - R) * 1000, 0), 99000))
bake_keys(world.node_tree, 'nodes["turn"].inputs[2].default_value', np.array([tuple(e) for e in sky_rot]), np.arange(NF, dtype=float))
bake_keys(world.node_tree, 'nodes["sky"].sun_elevation', np.array(sun_el), np.arange(NF, dtype=float))
bake_keys(world.node_tree, 'nodes["sky"].sun_rotation', np.unwrap(np.array(sun_az)), np.arange(NF, dtype=float))
bake_keys(world.node_tree, 'nodes["sky"].altitude', np.array(sky_alt), np.arange(NF, dtype=float))

# in daylight the sky texture outshines the sun lamp below many times over: bring the two back into balance as the sun comes up
bake_keys(world.node_tree, 'nodes["strength"].outputs[0].default_value', np.array([1.0 - 0.9 * smooth(-4 * DEG, 1 * DEG, e) for e in sun_el]), np.arange(NF, dtype=float))

# the sun itself: blocked by the Earth's geometry while it is below the horizon; reddened along the grazing path (page: sunLight)
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
scene.collection.objects.link(sun)
sun.data.angle = math.radians(0.545)
sun.data.energy = 4.0
sun.rotation_euler = SUN_B.to_track_quat("Z", "Y").to_euler()
cols = []
for d in FR:
    P = d["st"]["p"] - EC3
    perp = (P - SUN3 * P.dot(SUN3)).length
    cols.append((1.0, 0.55 + 0.4 * smooth(R + 40, R + 160, perp), 0.35 + 0.55 * smooth(R + 40, R + 200, perp)))
bake_keys(sun.data, "color", np.array(cols), np.arange(NF, dtype=float))

# up high the only other light is the Earth's: faint, blue, from below
shine = bpy.data.objects.new("earthshine", bpy.data.lights.new("earthshine", "SUN"))
scene.collection.objects.link(shine)
shine.data.color, shine.data.angle, shine.data.use_shadow = (0.5, 0.68, 1.0), math.radians(60), False
shine.rotation_euler = (math.pi, 0, 0)
bake_keys(shine.data, "energy", np.array([0.10 * smooth(50, 100, hs(d["t"])[0]) for d in FR]), np.arange(NF, dtype=float))

# ---------------------------------------------------------------- the Earth: a globe for altitude, a fine disc round the pad
LAT0, LON0 = math.radians(28.56), math.radians(-80.58)  # the Space Coast; the page's coast lies 3 km east of the pad
U0 = Vector((math.cos(LAT0) * math.cos(LON0), math.cos(LAT0) * math.sin(LON0), math.sin(LAT0)))
E0 = Vector((-math.sin(LON0), math.cos(LON0), 0))
N0 = U0.cross(E0)
RM = R * 1000.0
earth_m, et, eout = new_material("earth")
eco = et.vm("NORMALIZE", et.new("ShaderNodeTexCoord").outputs["Object"])
ex, ey, ez = et.sep(eco)
ecef = [et.add(et.add(et.mul(ex, E0[i]), et.mul(ey, N0[i])), et.mul(ez, U0[i])) for i in range(3)]
lon = et.math("ARCTAN2", ecef[1], ecef[0])
lat = et.math("ARCSINE", ecef[2])
euv = et.xyz(et.add(et.div(lon, 2 * math.pi), 0.5), et.add(et.div(lat, math.pi), 0.5), 0.0)
day = et.image(ASSETS / "8k_earth_daymap.jpg", euv, ext="EXTEND")
night = et.image(ASSETS / "8k_earth_nightmap.jpg", euv, ext="EXTEND")
geo = et.new("ShaderNodeNewGeometry")
ndl = et.vm("DOT_PRODUCT", geo.outputs["Normal"], tuple(SUN_B))
dayc = et.rgb(1.0, day, (0.85, 0.85, 0.85, 1), "MULTIPLY")
blue = et.vm("DOT_PRODUCT", day, (-0.4, -0.2, 1.0))
ocean = et.ss(0.02, 0.08, blue)
eb = et.new("ShaderNodeBsdfPrincipled", {"Base Color": dayc, "Roughness": et.lerp(0.85, 0.32, ocean), "Specular IOR Level": et.lerp(0.2, 0.6, ocean)})
lights = et.mul(et.ss(0.05, -0.12, ndl), 1.0)
et.set(eb.inputs["Emission Color"], et.rgb(1.0, night, (1.0, 0.62, 0.3, 1), "MULTIPLY"))
et.set(eb.inputs["Emission Strength"], et.mul(lights, 0.6))
# aerial haze over the globe: thicker the lower the camera (page: haze = 1 - exp(-d 0.012 exp(-alt/8)))
cd = et.new("ShaderNodeCameraData")
haze_k = et.value(0.012, "haze_k")
haze = et.sub(1.0, et.math("EXPONENT", et.mul(-1.0, et.mul(et.div(cd.outputs["View Distance"], 1000.0), haze_k))))
hcol = et.rgb(et.ss(-0.15, 0.3, ndl), (0.006, 0.012, 0.03, 1), (0.07, 0.11, 0.18, 1))
he = et.new("ShaderNodeEmission", {"Color": hcol, "Strength": 1.0})
et.set(eout.inputs["Surface"], et.shmix(haze, eb.outputs[0], he.outputs[0]))
key_node_value(earth_m, "haze_k", [0.012 * math.exp(-max(((d["cam"]["eye"] - EC3).length - R), 0) / 8) for d in FR])
globe = sphere_object("earth", 1024, 512, RM - 4.0 - DECK, earth_m, WORLD)
globe.location = (0, 0, -RM)
# clouds: the cloud map on a shell 7 km up, none within 40 km of the pad (page)
cl_m, ct, cout = new_material("clouds")
ceco = ct.vm("NORMALIZE", ct.new("ShaderNodeTexCoord").outputs["Object"])
cx, cy, cz = ct.sep(ceco)
cecef = [ct.add(ct.add(ct.mul(cx, E0[i]), ct.mul(cy, N0[i])), ct.mul(cz, U0[i])) for i in range(3)]
cuv = ct.xyz(ct.add(ct.div(ct.math("ARCTAN2", cecef[1], cecef[0]), 2 * math.pi), 0.5), ct.add(ct.div(ct.math("ARCSINE", cecef[2]), math.pi), 0.5), 0.0)
cmap = ct.image(ASSETS / "8k_earth_clouds.jpg", cuv, non_color=True, ext="EXTEND")
dpad = ct.mul(ct.math("ARCCOSINE", cz), RM / 1000)  # km from the pad along the ground
cov = ct.mul(ct.ss(0.15, 0.75, ct.sep(cmap)[0]), ct.ss(40.0, 260.0, dpad))
cb_ = ct.new("ShaderNodeBsdfPrincipled", {"Base Color": (0.9, 0.9, 0.92, 1), "Roughness": 1.0, "Alpha": ct.mul(cov, 0.9)})
ct.set(cout.inputs["Surface"], cb_.outputs[0])
cloud_shell = sphere_object("clouds", 512, 256, RM + 7000, cl_m, WORLD)
cloud_shell.location = (0, 0, -RM)


def pad_ground_material():
    """the page's ground canvas, as masks in metres: scrub, the concrete apron and pad square, the flame trench running north (away from
    the ground cameras, so its steam rises behind the rocket),
    the crawlerway south, the road north-west, a beach and the Atlantic 3 km east. Blender x east, y north (-three z)."""
    m, t, out = new_material("pad ground")
    co = t.new("ShaderNodeTexCoord").outputs["Object"]
    x, y, _ = t.sep(co)
    d = t.vm("LENGTH", t.xyz(x, y, 0.0))

    def tex(stem, tile):
        uv = t.vm("SCALE", co, scale=1.0 / tile)
        return (t.image(ASSETS / f"{stem}_diffuse_4k.jpg", uv), t.image(ASSETS / f"{stem}_nor_gl_4k.jpg", uv, True),
                t.image(ASSETS / f"{stem}_rough_4k.jpg", uv, True))
    conc, scrub, sand = tex("concrete_floor_worn_001", 4.0), tex("aerial_grass_rock", 15.0), tex("coast_sand_01", 6.0)
    scrub_far = t.image(ASSETS / "aerial_grass_rock_diffuse_4k.jpg", t.vm("SCALE", co, scale=1 / 140.0))
    patch = t.ss(0.35, 0.65, t.noise(co, 0.004, 4.0, 0.6))
    sc = t.rgb(0.5, scrub[0], scrub_far, "MIX")
    sc = t.rgb(patch, sc, t.rgb(1.0, sc, (0.55, 0.5, 0.42, 1), "MULTIPLY"))
    coast = t.add(3000.0, t.add(t.mul(200.0, t.math("SINE", t.mul(y, 0.0013))), t.mul(60.0, t.math("SINE", t.mul(y, 0.0071)))))
    sea = t.ss(-4.0, 4.0, t.sub(x, coast))
    beach = t.ss(-75.0, -55.0, t.sub(x, coast))
    apron = t.sub(1.0, t.ss(128.0, 132.0, d))
    square = t.mul(t.sub(1.0, t.ss(59.0, 61.0, t.math("ABSOLUTE", x))), t.sub(1.0, t.ss(59.0, 61.0, t.math("ABSOLUTE", y))))
    trench = t.mul(t.mul(t.sub(1.0, t.ss(6.5, 7.5, t.math("ABSOLUTE", x))), t.ss(-14.0, -10.0, y)), t.sub(1.0, t.ss(136.0, 140.0, y)))
    pit = t.mul(t.mul(t.sub(1.0, t.ss(10.5, 11.5, t.math("ABSOLUTE", x))), t.ss(136.0, 140.0, y)), t.sub(1.0, t.ss(166.0, 170.0, y)))
    crawl = t.mul(t.ss(-150.0, -160.0, y), t.mx(t.sub(1.0, t.ss(4.0, 5.0, t.math("ABSOLUTE", t.add(x, 45.0)))), t.sub(1.0, t.ss(4.0, 5.0, t.math("ABSOLUTE", t.add(x, 70.0))))))
    # the road: distance to the segment (0,0)-(-1500,400)
    ux, uy = -1500.0 / 1552.4, 400.0 / 1552.4
    along = t.math("MULTIPLY_ADD", x, ux, t.mul(y, uy))
    across = t.math("ABSOLUTE", t.sub(t.mul(x, uy), t.mul(y, ux)))
    road = t.mul(t.sub(1.0, t.ss(3.0, 3.6, across)), t.mul(t.ss(120.0, 130.0, along), t.sub(1.0, t.ss(1540.0, 1560.0, along))))
    c = sc
    c = t.rgb(beach, c, sand[0])
    c = t.rgb(t.mx(crawl, road), c, t.rgb(1.0, conc[0], (0.55, 0.53, 0.5, 1), "MULTIPLY"))
    c = t.rgb(apron, c, t.rgb(1.0, conc[0], (0.8, 0.78, 0.74, 1), "MULTIPLY"))
    c = t.rgb(square, c, conc[0])
    c = t.rgb(t.mx(trench, pit), c, (0.012, 0.011, 0.01, 1))
    hard = t.mx(t.mx(apron, crawl), road)
    rough = t.lerp(t.lerp(t.sep(scrub[2])[0], t.sep(sand[2])[0], beach), t.sep(conc[2])[0], hard)
    nrm = t.rgb(beach, scrub[1], sand[1])
    nrm = t.rgb(hard, nrm, conc[1])
    nm = t.new("ShaderNodeNormalMap", {"Color": nrm, "Strength": 1.0})
    land = t.new("ShaderNodeBsdfPrincipled", {"Base Color": c, "Roughness": rough, "Normal": nm.outputs[0]})
    # the sea: dark and glossy, wind ripples as bump, so the floodlights and the flame lie on it in streaks
    ripple = t.new("ShaderNodeBump", {"Strength": 0.35, "Distance": 0.05, "Height": t.noise(t.vm("MULTIPLY", co, (0.25, 0.8, 1.0)), 1.6, 6.0, 0.55)})
    water = t.new("ShaderNodeBsdfPrincipled", {"Base Color": (0.004, 0.012, 0.016, 1), "Roughness": 0.06, "IOR": 1.33, "Normal": ripple.outputs[0]})
    t.set(out.inputs["Surface"], t.shmix(sea, land.outputs[0], water.outputs[0]))
    return m


def pad_disc():
    """a polar grid 30 km across, rings closer near the pad, curved to the Earth"""
    rings = np.concatenate([[0.0], np.geomspace(0.6, 30000.0, 170)])
    seg = 720
    vs = [(0.0, 0.0, 0.0)]
    for r in rings[1:]:
        z = -(r * r) / (2 * RM) + 0.25 - DECK
        for k in range(seg):
            a = 2 * math.pi * k / seg
            vs.append((r * math.cos(a), r * math.sin(a), z))
    vs[0] = (0.0, 0.0, 0.25 - DECK)
    fs = [(0, 1 + k, 1 + (k + 1) % seg) for k in range(seg)]
    for j in range(len(rings) - 2):
        a0, a1 = 1 + j * seg, 1 + (j + 1) * seg
        for k in range(seg):
            k2 = (k + 1) % seg
            fs.append((a0 + k, a1 + k, a1 + k2, a0 + k2))
    return mesh_object("pad ground", vs, fs, pad_ground_material(), WORLD)


pad_disc()

# ---------------------------------------------------------------- the launch complex (page: metres in the pad's frame)
tower_m, ttt, tto = new_material("tower steel")
tco = ttt.new("ShaderNodeTexCoord").outputs["Object"]
rust = ttt.ss(0.45, 0.75, ttt.noise(tco, 0.6, 6.0, 0.65))
principled(ttt, tto, ttt.rgb(rust, (0.16, 0.15, 0.14, 1), (0.2, 0.09, 0.04, 1)), ttt.lerp(0.55, 0.85, rust), ttt.lerp(0.6, 0.1, rust))
concrete_m = simple_material("mount concrete", (0.32, 0.31, 0.29), 0.85)
beams, lamps, reds = [], [], []
TX, TH, TW = -12, 84, 6
for sx, sz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
    beams.append((TX + sx * TW / 2, (TH - DECK) / 2, sz * TW / 2, 0.6, TH + DECK, 0.6))
diag = math.atan2(5, TW)
for y in range(0, TH + 1, 5):
    beams += [(TX, y, -TW / 2, TW, 0.35, 0.35), (TX, y, TW / 2, TW, 0.35, 0.35), (TX - TW / 2, y, 0, 0.35, 0.35, TW), (TX + TW / 2, y, 0, 0.35, 0.35, TW)]
    if y < TH:
        L_ = math.hypot(5, TW)
        beams += [(TX, y + 2.5, -TW / 2, L_, 0.25, 0.25, 0, 0, diag), (TX, y + 2.5, TW / 2, L_, 0.25, 0.25, 0, 0, -diag),
                  (TX - TW / 2, y + 2.5, 0, 0.25, 0.25, L_, diag, 0, 0), (TX + TW / 2, y + 2.5, 0, 0.25, 0.25, L_, -diag, 0, 0)]
    if y % 10 == 0 and y > 0:
        lamps += [(TX + TW / 2 + 0.3, y + 0.8, -TW / 2 + 0.6, 0.5, 0.4, 0.5), (TX - TW / 2 - 0.3, y + 0.8, TW / 2 - 0.6, 0.5, 0.4, 0.5)]
beams += [(TX, TH + 2, 0, TW + 2, 4, TW + 2), (TX + 6.5, 63, 0, 7, 2.6, 1.6), (TX + 5.5, 52, 1.2, 9, 0.8, 0.8)]
reds += [(TX + 3, TH + 4.4, 3, 0.7, 0.7, 0.7), (TX - 3, TH + 4.4, -3, 0.7, 0.7, 0.7)]
for a in (0.6, 2.7, 4.6):
    px_, pz_ = math.cos(a) * 115, math.sin(a) * 115
    beams.append((px_, 56, pz_, 1.2, 128, 1.2))
    reds.append((px_, 120.8, pz_, 1.1, 1.1, 1.1))
mesh_object("tower", *merge([box3(*b[:6], *(b[6:9] if len(b) > 6 else (0, 0, 0))) for b in beams]), tower_m, WORLD)
# the launch table: a deck with a 5.4 m opening under the engines, on four legs
table = [box3(s_ * 5.1, -1.0, 0, 4.8, 1.8, 15) for s_ in (-1, 1)] + [box3(0, -1.0, s_ * 5.1, 5.4, 1.8, 4.8) for s_ in (-1, 1)]
table += [box3(a_ * 6, -5, b_ * 6, 1.8, 6.6, 1.8) for a_ in (-1, 1) for b_ in (-1, 1)]
table += [box3(math.cos(k * math.pi / 2 + 0.785) * 2.3, -0.4, math.sin(k * math.pi / 2 + 0.785) * 2.3, 0.7, 1.2, 0.7) for k in range(4)]  # hold-downs
mesh_object("launch table", *merge(table), concrete_m, WORLD)
lamp_m, _ = emissive_material("tower lamps", (1.0, 0.77, 0.5), 40.0)
mesh_object("tower lamps", *merge([box3(*b) for b in lamps]), lamp_m, WORLD)
red_m, red_e = emissive_material("red beacons", (1.0, 0.04, 0.025), 60.0)
mesh_object("red beacons", *merge([box3(*b) for b in reds]), red_m, WORLD)
bake_keys(red_m.node_tree, 'nodes["Emission"].inputs[1].default_value',
          np.array([60.0 if math.sin(d["real"] * 3.4) > 0.2 else 4.0 for d in FR]), np.arange(NF, dtype=float), 0)
# floodlights at 170 m, aimed 38 m up the vehicle, and the night haze their beams show up in
head_m, _ = emissive_material("flood heads", (0.86, 0.9, 1.0), 120.0)
heads = []
for a in (0.2, 1.9, 3.5, 5.1):
    p = Vector((math.cos(a) * 170, 3, math.sin(a) * 170))
    aim = Vector((0, 38, 0))
    pb, ab = Vector(lv(*p)), Vector(lv(*aim))
    sl = bpy.data.objects.new(f"flood {a}", bpy.data.lights.new(f"flood {a}", "SPOT"))
    scene.collection.objects.link(sl)
    sl.parent = WORLD
    sl.location = pb
    sl.rotation_euler = (ab - pb).to_track_quat("-Z", "Y").to_euler()
    sl.data.energy = 3.5e6
    sl.data.color = (0.87, 0.91, 1.0)
    sl.data.spot_size = 0.36
    sl.data.spot_blend = 0.6
    sl.data.shadow_soft_size = 1.2
    heads.append(box3(p.x, p.y, p.z, 2.4, 1.6, 2.4))
mesh_object("flood heads", *merge(heads), head_m, WORLD)
haze_m, hzt, hzo = new_material("night haze")
hco = hzt.new("ShaderNodeTexCoord").outputs["Object"]
hx, hy, hz = hzt.sep(hco)
hr = hzt.vm("LENGTH", hzt.xyz(hx, hy, 0.0))
hden = hzt.mul(hzt.mul(hzt.math("EXPONENT", hzt.div(hz, -140.0)), hzt.sub(1.0, hzt.ss(900.0, 1400.0, hr))), 0.00022)
hv = hzt.new("ShaderNodeVolumePrincipled", {"Density Attribute": "", "Color": (0.8, 0.84, 0.9, 1), "Density": hden, "Anisotropy": 0.55})
hzt.set(hzo.inputs["Volume"], hv.outputs[0])
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=1400, depth=500, location=(0, 0, 250))
haze_ob = bpy.context.active_object
haze_ob.name = "night haze"
haze_ob.data.materials.append(haze_m)
haze_ob.parent = WORLD
haze_ob.visible_shadow = False
haze_ob.hide_render = bool(os.environ.get("LAUNCH_NOHAZE"))
# a few sodium lamps along the roads, for the night
sod_m, _ = emissive_material("road lamps", (1.0, 0.55, 0.2), 200.0)
road_lamps = []
for k in range(1, 26):
    road_lamps.append(box3(-45 - 12, 0.25 + 6, 150 + k * 55, 0.5, 0.3, 0.5))
    road_lamps.append(box3(-1500 * k / 26, 6.25, -400 * k / 26 - 8, 0.5, 0.3, 0.5))
mesh_object("road lamps", *merge(road_lamps), sod_m, WORLD)

# ---------------------------------------------------------------- the vehicle (page: metres along the stack, base at 0)
RB = 1.83
paint_m, pt, po = new_material("white paint")
pco = pt.new("ShaderNodeTexCoord").outputs["Object"]
_, _, pzz = pt.sep(pco)
seam = pt.ss(0.94, 0.985, pt.math("ABSOLUTE", pt.math("SINE", pt.mul(pzz, math.pi / 2.4))))
grime = pt.mul(pt.ss(0.42, 0.7, pt.noise(pt.vm("MULTIPLY", pco, (1.0, 1.0, 0.08)), 1.4, 6.0, 0.6)), pt.sub(1.0, pt.ss(2.0, 14.0, pzz)))
pcol = pt.rgb(pt.add(pt.mul(seam, 0.25), pt.mul(grime, 0.35)), (0.82, 0.82, 0.8, 1), (0.42, 0.4, 0.37, 1))
principled(pt, po, pcol, pt.add(0.32, pt.mul(grime, 0.3)), 0.0, **{"Coat Weight": 0.25, "Coat Roughness": 0.2})
black_m = simple_material("carbon black", (0.018, 0.018, 0.02), 0.5, 0.0, **{"Sheen Weight": 0.15})
fin_m = simple_material("grid fins", (0.42, 0.42, 0.44), 0.45, 0.9)
steel_m, st_, so_ = new_material("engine bells")
gco = st_.new("ShaderNodeTexCoord").outputs["Generated"]
heat = st_.sep(gco)[2]
bcol = st_.rgb(st_.ss(0.2, 0.9, heat), (0.32, 0.2, 0.1, 1), (0.55, 0.52, 0.5, 1))
bb = principled(st_, so_, bcol, 0.3, 1.0)
gold_m = simple_material("payload adapter", (0.8, 0.6, 0.25), 0.28, 1.0)
mvac_m, mvt, mvo = new_material("vacuum nozzle")
mvb = principled(mvt, mvo, (0.16, 0.15, 0.14), 0.4, 0.8)
mvt.set(mvb.inputs["Emission Color"], (1.0, 0.27, 0.06, 1))
glow_node = mvt.value(0.0, "glow")
mvt.set(mvb.inputs["Emission Strength"], glow_node)

S1 = empty("stage 1")
RK = empty("stage 2")
FAIR = [empty("fairing a"), empty("fairing b")]
mesh_object("skirt", *cylinder3(RB, RB + 0.08, 1.4, 2.0, 96), black_m, S1, True)
mesh_object("tank", *cylinder3(RB, RB, 41, 23.2, 128), paint_m, S1, True)
mesh_object("interstage", *cylinder3(RB, RB, 6, 46.2, 128), black_m, S1, True)
mesh_object("heat shield", *cylinder3(RB - 0.02, RB - 0.02, 0.06, 1.33, 96), black_m, S1)
bells = [(0.0, 0.0)] + [(math.cos(i * math.pi / 4) * 1.25, math.sin(i * math.pi / 4) * 1.25) for i in range(8)]
for k, (bx, bz) in enumerate(bells):
    vs, fs = cylinder3(0.2, 0.46, 1.3, 0.65, 40, True, bx, bz)
    mesh_object(f"bell {k}", vs, fs, steel_m, S1, True)
for i in range(4):
    a = i * math.pi / 2 + math.pi / 4
    mesh_object(f"leg {i}", *box3(math.cos(a) * (RB + 0.1), 8, math.sin(a) * (RB + 0.1), 0.5, 11, 0.3, 0, -a + math.pi / 2, 0), black_m, S1)
    mesh_object(f"grid fin {i}", *box3(math.cos(a) * (RB + 0.7), 47.5, math.sin(a) * (RB + 0.7), 1.4, 1.6, 0.12, 0, -a + math.pi / 2, 0), fin_m, S1)
mesh_object("second stage", *cylinder3(RB, RB, 12, 55.2, 128), paint_m, RK, True)
mesh_object("vacuum nozzle", *cylinder3(0.34, 1.2, 3.4, 47.0, 64, True), mvac_m, RK, True)
mesh_object("vacuum engine", *cylinder3(0.5, 0.34, 1.2, 49.3, 40), steel_m, RK, True)
mesh_object("payload adapter", *cylinder3(1.3, 1.5, 3.2, 63.4, 8), gold_m, RK)
prof = [(RB, 0.0), (2.6, 1.2), (2.6, 7.8)] + [(max(2.6 * math.sqrt(1 - (i / 12) ** 2) * (1 - 0.08 * i / 12), 0.001), 7.8 + i / 12 * 6) for i in range(1, 13)]
for i, F in enumerate(FAIR):
    vs, fs, seg = [], [], 32
    for k in range(seg + 1):
        ph = i * math.pi + math.pi * k / seg
        for r, y in prof:
            vs.append(lv(r * math.sin(ph), y, r * math.cos(ph)))
    n = len(prof)
    for k in range(seg):
        for j in range(n - 1):
            a0, a1 = k * n + j, (k + 1) * n + j
            fs.append((a0, a1, a1 + 1, a0 + 1))
    ob = mesh_object(f"fairing half {i}", vs, fs, paint_m, F, True)
    ob.modifiers.new("shell", "SOLIDIFY").thickness = 0.04
for ob in list(S1.children) + list(RK.children):
    if ob.type == "MESH" and len(ob.data.polygons) > 20:
        bv = ob.modifiers.new("edge", "BEVEL")
        bv.width, bv.segments, bv.limit_method = 0.015, 2, "ANGLE"


def place(entry):
    p, q = entry
    return bm(p), brot(q).to_quaternion()


def key_group(ob, entries, visible=None):
    locs, quats = [], []
    for f, e in enumerate(entries):
        b, q = place(e)
        locs.append(b - ORIGIN[f])
        quats.append(tuple(q))
    key_transform(ob, locs, quats, CUTS)
    if visible is not None:
        for o in [ob, *ob.children_recursive]:
            bake_keys(o, "hide_render", 1 - np.asarray(visible, float), np.arange(NF, dtype=float), 0)


key_group(RK, [d["st"]["rk"] for d in FR])
key_group(S1, [d["st"]["s1"] for d in FR], [d["t"] < T_SEP + 70 for d in FR])
for i, F in enumerate(FAIR):
    key_group(F, [d["st"]["fair"][i] for d in FR], [d["t"] < T_FAIR + 60 for d in FR])
key_node_value(mvac_m, "glow", [(smooth(T_SES, T_SES + 30, d["t"]) * (math.exp(-(d["t"] - T_SECO) * 0.1) if d["t"] > T_SECO else 1.0) * 6.0) if d["t"] > T_SES else 0.0 for d in FR])

# ---------------------------------------------------------------- engine plumes: glowing volumes on a unit cylinder below each stage
def plume_material(name):
    """In the domain's own coordinates (a unit cylinder from z = 0 down to -1, scaled per frame to the plume's length and its
    widest radius): the page's flared profile r(t) = R0 (1 + t spread + 0.22 sin(pi t)), a white-hot core with shock diamonds
    at sea level, a cooler orange sheath, flicker. Strength and shape come from the object's keyed custom properties."""
    m, t, out = new_material(name)
    co = t.new("ShaderNodeTexCoord").outputs["Object"]
    x, y, z = t.sep(co)
    u = t.mx(t.mn(t.mul(z, -1.0), 1.0), 0.0)
    rr = t.vm("LENGTH", t.xyz(x, y, 0.0))
    k0, sp, core_k = t.attr("r0k"), t.attr("spread"), t.attr("corek")
    prof_o = t.mul(k0, t.add(t.add(1.0, t.mul(u, sp)), t.mul(0.22, t.math("SINE", t.mul(u, math.pi)))))
    prof_c = t.mul(prof_o, core_k)
    flick = t.noise(t.xyz(t.mul(x, 3.0), t.mul(y, 3.0), t.mul(u, 9.0)), 2.0, 3.0, 0.6, w=t.mul(t.attr("clock"), 9.0))
    edge_o = t.sub(1.0, t.ss(0.55, 1.0, t.div(rr, t.mx(prof_o, 1e-4))))
    edge_c = t.sub(1.0, t.ss(0.4, 1.0, t.div(rr, t.mx(prof_c, 1e-4))))
    axis = t.sub(1.0, t.ss(0.1, 0.75, t.div(rr, t.mx(k0, 1e-4))))  # shock diamonds sit on the axis, no wider than the nozzles
    dia = t.mul(t.mul(t.mul(t.pw(t.add(0.5, t.mul(0.5, t.math("COSINE", t.mul(u, 2 * math.pi * 7)))), 8.0), t.sub(1.0, u)), axis), t.attr("dia"))
    thin = t.pw(t.add(1.0, t.mul(u, sp)), -1.3)  # the same gas over a wider plume glows less per metre
    a_o = t.mul(t.mul(t.mul(t.pw(t.sub(1.0, u), 1.3), edge_o), t.add(0.45, t.mul(1.1, flick))), t.attr("io"))
    a_c = t.mul(t.mul(t.pw(t.sub(1.0, u), 2.2), edge_c), t.attr("ic"))
    temp = t.add(t.add(1500.0, t.mul(t.pw(t.sub(1.0, u), 3.0), 1300.0)), t.mul(a_c, 600.0))
    bbn = t.new("ShaderNodeBlackbody", {"Temperature": temp})
    em = t.add(t.mul(t.mul(t.add(a_o, t.mul(a_c, 3.0)), thin), t.attr("gain")), t.mul(dia, t.mul(t.attr("ic"), t.attr("gain"))))
    pv = t.new("ShaderNodeVolumePrincipled", {"Density Attribute": "", "Color": (0.3, 0.25, 0.22, 1), "Density": t.mul(a_o, t.attr("smoke")), "Emission Color": t.rgb(t.ss(0.0, 0.6, dia), bbn.outputs[0], (0.75, 0.85, 1.0, 1)), "Emission Strength": em})
    t.set(out.inputs["Volume"], pv.outputs[0])
    return m


def plume_domain(name, parent_group, y0, mat):
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=1.0, depth=1.0, location=(0, 0, -0.5))
    ob = bpy.context.active_object
    ob.name = name
    bpy.ops.object.transform_apply(location=True)
    ob.data.materials.append(mat)
    ob.visible_shadow = False
    ob["y0"] = y0
    return ob


plume_m = plume_material("plume")
P1 = plume_domain("stage 1 plume", S1, 0.0, plume_m)
P2 = plume_domain("stage 2 plume", RK, 45.3, plume_m)


def key_plume(ob, group_key, y0, specs):
    """specs(t): (length m, widest radius m, r0 as a share of it, core share, outer, core, diamonds, smoke, on)"""
    locs, quats, scales, props = [], [], [], {k: [] for k in ("r0k", "spread", "corek", "io", "ic", "dia", "gain", "smoke", "clock")}
    for f, d in enumerate(FR):
        p3, q3 = d["st"][group_key]
        b, q = bm(p3), brot(q3)
        base = b + q @ Vector(lv(0, y0, 0)) - ORIGIN[f]
        Lp, R0, spread, io, ic, dia = specs(d["t"])
        wid = R0 * (1 + spread + 0.22)
        locs.append(base)
        quats.append(tuple(q.to_quaternion()))
        scales.append((max(wid, 0.01), max(wid, 0.01), max(Lp, 0.01)))
        props["r0k"].append(R0 / max(wid, 1e-6))
        props["spread"].append(spread)
        props["corek"].append(0.8)
        props["io"].append(io)
        props["ic"].append(ic)
        props["dia"].append(dia)
        props["gain"].append(14.0)
        props["smoke"].append(0.004)
        props["clock"].append(d["real"])
    key_transform(ob, locs, quats, CUTS, scales)
    for k, v in props.items():
        key_prop(ob, k, v)
    on = np.array([1.0 if max(io_ic) > 1e-4 else 0.0 for io_ic in zip(props["io"], props["ic"])])
    bake_keys(ob, "hide_render", 1 - on, np.arange(NF, dtype=float), 0)


def stage1_plume(t):
    th1, h = thrust1(t), hs(t)[0]
    p = density(h)
    e = 1 - p
    return 42 * (1 + e * 2.5), 2.1, 0.12 + e * 9, th1 * (1 - e * 0.55), th1 * (1 - e * 0.4), p


def stage2_plume(t):
    th2 = thrust2(t)
    return 70.0, 1.2, 7.0, th2 * 0.5, th2 * 0.9, 0.0


key_plume(P1, "s1", 0.0, stage1_plume)
key_plume(P2, "rk", 45.3, stage2_plume)
# ---- the exhaust in near-vacuum: a translucent fan kilometres wide, dark until it climbs into sunlight (the "jellyfish" of
# twilight launches). One smooth volume: particles that far apart would read as popcorn
fan_m, ft, fo = new_material("vacuum fan")
fx, fy, fz = ft.sep(ft.new("ShaderNodeTexCoord").outputs["Object"])
fu = ft.mx(ft.mn(ft.mul(fz, -1.0), 1.0), 0.0001)
fprof = ft.pw(fu, 0.55)
frr = ft.div(ft.vm("LENGTH", ft.xyz(fx, fy, 0.0)), fprof)
streak = ft.noise(ft.xyz(ft.div(fx, fprof), ft.div(fy, fprof), ft.mul(fu, 0.7)), 3.2, 4.0, 0.55, w=ft.mul(ft.attr("clock"), 0.12))
wall = ft.mul(ft.add(0.25, ft.mul(0.75, ft.ss(0.45, 0.85, frr))), ft.sub(1.0, ft.ss(0.82, 1.0, frr)))
fden = ft.mul(ft.mul(ft.mul(wall, ft.mul(ft.sub(1.0, ft.ss(0.35, 1.0, fu)), ft.ss(0.0, 0.03, fu))), ft.add(0.4, ft.mul(1.2, ft.ss(0.3, 0.7, streak)))), ft.div(ft.attr("thick"), ft.mx(fprof, 0.05)))
ft.set(fo.inputs["Volume"], ft.new("ShaderNodeVolumePrincipled", {"Density Attribute": "", "Color": (0.86, 0.91, 1.0, 1), "Density": fden, "Anisotropy": 0.2}).outputs[0])
FAN = plume_domain("vacuum fan", S1, 0.0, fan_m)
fan_l, fan_q, fan_s, fan_k = [], [], [], []
for f, d in enumerate(FR):
    h, t = hs(min(d["t"], T_MECO))[0], d["t"]
    long_ = 1500 + 21000 * smooth(20, 70, h)
    wide = long_ * 0.38
    q = brot(d["st"]["s1"][1] if t < T_SEP else SEP["q"])
    fan_l.append(bm(d["st"]["s1"][0] if t < T_SEP else SEP["p"] + SEP["v"] * (t - T_SEP) * 0.6) - ORIGIN[f])
    fan_q.append(tuple(q.to_quaternion()))
    fan_s.append((wide, wide, long_))
    fan_k.append(0.5 / wide * smooth(20, 34, h) * (math.exp(-max(0.0, t - T_MECO) / 5) if t > 0 else 0))
key_transform(FAN, fan_l, fan_q, CUTS, fan_s)
key_prop(FAN, "thick", fan_k)
key_prop(FAN, "clock", [d["real"] for d in FR])
bake_keys(FAN, "hide_render", np.array([1.0 if k < 1e-7 or d["t"] > T_SEP + 18 else 0.0 for k, d in zip(fan_k, FR)]), np.arange(NF, dtype=float), 0)

# the flame's light on the pad, the smoke and the vehicle (page: flameLight, 8 m below the engines)
flame = bpy.data.objects.new("flame light", bpy.data.lights.new("flame light", "POINT"))
scene.collection.objects.link(flame)
flame.data.color = (1.0, 0.55, 0.22)
flame.data.shadow_soft_size = 6.0
fl_loc, fl_e = [], []
for f, d in enumerate(FR):
    t = d["t"]
    noz = d["cam"]["noz"]
    lp_ = bm(noz)
    if lp_.z < 60:
        lp_.z = max(lp_.z, 3.0 - DECK)  # on the pad the flame's light comes from where it splashes on the ground
    fl_loc.append(lp_ - ORIGIN[f])
    th1, p = thrust1(t), density(hs(t)[0])
    fl_e.append(th1 * p * 6.0e6 * (1 - 0.75 * smooth(0.15, 1.0, hs(t)[0])) * (0.9 + 0.2 * math.sin(d["real"] * 37.0) * math.sin(d["real"] * 23.0)))
key_transform(flame, fl_loc, [(1, 0, 0, 0)] * NF, CUTS)
bake_keys(flame.data, "energy", np.array(fl_e), np.arange(NF, dtype=float))

# ---------------------------------------------------------------- smoke and steam: seeded puffs in closed form (page: emit())
def rnd(n=None):
    return RNG.uniform(-1, 1, n)


PUFFS = []  # birth, p0 (km, three), v0 (km/s), life, s0, s1, a0, drag, rise, kind (0 steam, 1 exhaust)


def add(tb, p, v, life, s0, s1, a0, drag, rise, kind):
    PUFFS.append((tb, p[0], p[1], p[2], v[0], v[1], v[2], life, s0, s1, a0, drag, rise, kind))


# 1. the exhaust hitting the pad: billows roll out, most of it down the north trench, for as long as the rocket is low
tt = T_IGN
while tt < 20:
    dt = 1 / 60
    th1, h = thrust1(tt), hs(tt)[0]
    ground = th1 * math.exp(-h / 0.12)
    for _ in range(RNG.poisson(ground * 260 * dt)):
        tb = tt + RNG.uniform(0, dt)
        if RNG.uniform() < 0.55:
            add(tb, (rnd() * 0.004, -0.005, -0.02 - RNG.uniform() * 0.03), (rnd() * 0.02, 0.01 + RNG.uniform() * 0.02, -0.12 - RNG.uniform() * 0.1), 10 + RNG.uniform() * 12, 0.012, 0.09 + RNG.uniform() * 0.06, 0.4, 0.35, 0.002, 0)
        else:
            a, sp = RNG.uniform(0, 2 * math.pi), 0.05 + RNG.uniform() * 0.11
            add(tb, (math.cos(a) * 0.012, -0.005, math.sin(a) * 0.012), (math.cos(a) * sp, 0.004 + RNG.uniform() * 0.012, math.sin(a) * sp), 9 + RNG.uniform() * 14, 0.01, 0.07 + RNG.uniform() * 0.05, 0.3, 0.4, 0.0025, 0)
    tt += dt
# 2. the trail, born along the path the nozzle travelled: fast-expanding and sunlit up high, where the air thins
tt, last = 0.0, None
while tt < T_MECO:
    w = warp_at(tt)
    dt = w / 60
    st = vehicle(tt)
    noz = st["s1"][0]
    if last is not None and hs(tt)[0] < 26:  # higher up the exhaust no longer makes a trail but a fan (below)
        h = hs(tt)[0]
        p = density(h)
        e = 1 - p
        rv, rd = st["v"], st["d"]
        for _ in range(9):
            fpos = RNG.uniform()
            pp = last.lerp(noz, fpos) + Vector(rnd(3) * 0.004)
            bk, lat = 0.25 + 1.0 * e, 0.22 * e * e
            vv = rv * e - rd * bk + Vector(rnd(3) * lat)
            add(tt - (1 - fpos) * dt, pp, vv, (28 if h > 25 else 45) + RNG.uniform() * 20, 0.006 + e * 0.1, 0.05 + e * e * 1.1,
                0.3 if h > 25 else 0.55, 2.5 * p + 0.02, 0.0, 1)
    last = noz
    tt += dt
# 3. separation and fairing puffs, the first stage's cold-gas thrusters
for _ in range(90):
    pp = SEP["p"] + SEP["d"] * 0.047
    add(T_SEP, pp, SEP["v"] + Vector(rnd(3) * 0.012), 2.5, 0.001, 0.02, 0.5, 0.0, 0.0, 0)
tt = T_SEP + 2
while tt < T_SEP + 16:
    if RNG.uniform() < 0.35:
        s1p, s1q = vehicle(tt)["s1"]
        base = s1p + s1q @ Vector((0, 0.046, 0))
        sd = (s1q @ Vector((rnd(), 0, rnd())).normalized())
        for _ in range(6):
            add(tt, base, SEP["v"] + sd * 0.04 + Vector(rnd(3) * 0.004), 0.8, 0.0008, 0.012, 0.45, 0.0, 0.0, 0)
    tt += 1 / 60
for _ in range(40):
    add(T_FAIR, FSEP["p"] + FSEP["d"] * 0.063, FSEP["v"] + Vector(rnd(3) * 0.008), 1.5, 0.001, 0.012, 0.4, 0.0, 0.0, 0)
PUFFS = np.array(PUFFS)
print(f"smoke: {len(PUFFS)} puffs", flush=True)


LOBES = Lobes(RNG, len(PUFFS))


def puffs_at(t):
    """positions (Blender m, world frame), radii (m), extinction (1/m) and kinds of the puffs alive at mission time t"""
    tau = t - PUFFS[:, 0]
    life = PUFFS[:, 7]
    live = (tau >= 0) & (tau < life)
    P = PUFFS[live]
    tau = tau[live]
    k = P[:, 11]
    with np.errstate(divide="ignore", invalid="ignore"):
        fac = np.where(k > 1e-6, (1 - np.exp(-k * tau)) / np.maximum(k, 1e-9), tau)
        rise = np.where(k > 1e-6, P[:, 12] * (tau - fac) / np.maximum(k, 1e-9), 0.5 * P[:, 12] * tau * tau)
    pos = P[:, 1:4] + P[:, 4:7] * fac[:, None]
    pos[:, 1] += rise
    u = tau / P[:, 7]
    size = P[:, 8] + (P[:, 9] - P[:, 8]) * (1 - np.exp(-4 * u))
    alpha = P[:, 10] * np.minimum(1, u * 8) * (1 - u) ** 1.2
    # the exhaust only condenses into smoke behind the flame; born at the nozzle at full strength it would hide it
    alpha = np.where(P[:, 13] == 1, alpha * np.clip((tau - 0.12) / 0.5, 0, 1) ** 2, alpha)
    radius = 0.42 * size * 1000.0
    sigma = -np.log(1 - np.minimum(alpha, 0.95)) * 1.4 / (2 * np.maximum(radius, 0.5))
    # up high thousands of faint puffs lie over one another; the page adds them up, a volume only keeps the densest
    sigma = sigma * (1 + 2.5 * np.clip((radius - 60) / 400, 0, 1))
    posb = np.stack([pos[:, 0], -pos[:, 2], pos[:, 1]], 1) * 1000.0
    low = P[:, 0] < 20  # smoke made near the pad rolls on the ground instead of sinking into it
    posb[low, 2] = np.maximum(posb[low, 2], 0.45 * radius[low] - DECK)
    return LOBES.split(live, posb, radius, sigma, P[:, 13].astype(int))


SMOKE = Smoke({0: ("steam", (0.92, 0.92, 0.93, 1), 0.45), 1: ("exhaust", (0.62, 0.6, 0.56, 1), 0.35)}, WORLD)


# ---------------------------------------------------------------- the camera
cam_data = bpy.data.cameras.new("camera")
CAM = bpy.data.objects.new("camera", cam_data)
scene.collection.objects.link(CAM)
scene.camera = CAM
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 24.0
cam_data.sensor_width = 24.0 * ASPECT
cam_data.clip_start, cam_data.clip_end = 0.5, 2.0e7
cam_data.dof.use_dof = True
cam_data.dof.aperture_blades = 9
c_loc, c_rot, lens, focus, fst, clip = [], [], [], [], [], []
for f, d in enumerate(FR):
    c = d["cam"]
    c_loc.append(bm(c["eye"]) - ORIGIN[f])
    c_rot.append(tuple((C3 @ c["rot"]).to_quaternion()))
    lens.append(12.0 / math.tan(math.radians(c["fov"]) / 2))
    dist = (c["tgt"] - c["eye"]).length * 1000.0
    focus.append(dist)
    fst.append(4.0 if c["shot"] in (1,) else 8.0 if dist < 400 else 11.0)
    clip.append(0.5 if dist < 2000 else 10.0)
key_transform(CAM, c_loc, c_rot, CUTS)
for path, vals in (("lens", lens), ("dof.focus_distance", focus), ("dof.aperture_fstop", fst), ("clip_start", clip)):
    fr2, v2 = with_cut_keys(np.arange(NF, dtype=float), np.array(vals), CUTS)
    bake_keys(cam_data, path, v2, fr2)

# exposure per shot, as a camera operator would ride it: open on the floodlit pad, stopped down for the flame, open again
# for the sunlit plume over a dark Earth
EXPO = {0: 1.6, 1: -0.4, 2: 0.0, 3: 0.2, 4: 1.0, 5: -0.9, 6: -0.9, 7: -0.6}
ex = np.array([EXPO[d["cam"]["shot"]] - (1.7 * thrust1(d["t"]) if d["cam"]["shot"] == 1 else 0) for d in FR]) + float(os.environ.get("LAUNCH_EXPOSURE", "0"))
bake_keys(scene, "view_settings.exposure", ex, np.arange(NF, dtype=float))

cycles_settings("LAUNCH")


def update(f):
    d = FR[f]
    SMOKE.fill(*puffs_at(d["t"]), eye=bm(d["cam"]["eye"]), fov=d["cam"]["fov"], clock=d["real"])


render_film("LAUNCH", NF, FPS, "video/out/work/launch/frames", update, lambda f: f", T{FR[f]['t']:+.1f} s, shot {SHOT[f]}")
