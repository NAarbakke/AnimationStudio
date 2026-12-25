"""Presentation renders of the compact X-12 with softboxes in the studio and the film's photographed sky at sea.

    npm run blender -- x12/model/scripts/render_studio.py      # -> x12/model/renders/studio/*.png

Two settings: on blocks on a studio floor, and lying still on the water. Needs the HDRI from node video/x12/assets.js.
Environment: X12_SIZE (1920x1080), X12_SAMPLES (96), X12_OUT, X12_VIEWS (comma-separated names; default all).
Set X12_MODEL=X12_Compact to render the original to renders/X12_Compact/ instead.
"""
import math
import os
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

BOAT = Path(__file__).resolve().parent.parent  # the .blend files' folder
HDRI = BOAT.parents[2] / "video" / "out" / "work" / "x12" / "assets" / "table_mountain_1_puresky_8k.hdr"
MODEL = os.environ.get("X12_MODEL", "X12_Compact_AD")
if MODEL not in ("X12_Compact_AD", "X12_Compact"):
    raise ValueError("X12_MODEL must be X12_Compact or X12_Compact_AD")
OUT = Path(os.environ.get("X12_OUT", BOAT / "renders" / ("studio" if MODEL == "X12_Compact_AD" else MODEL))).resolve()
WIDE, HIGH = (int(v) for v in os.environ.get("X12_SIZE", "1920x1080").split("x"))
FLOOR, WATERLINE = -0.52, 0.36
CENTRE = Vector((6.1, 0.0, 0.85))

# name: setting, camera degrees round from the bow (+ port) and up, distance m, lens mm, sun degrees round from the camera
VIEWS = {
    "1-studio-bow-quarter": ("studio", 38, 15, 27, 70, 48),
    "2-studio-stern-quarter": ("studio", 140, 24, 27, 70, -48),
    "3-studio-side": ("studio", 90, 9, 34, 80, 40),
    "4-water-bow-quarter": ("water", 34, 8, 27, 70, 55),
    "5-water-stern-quarter": ("water", -138, 15, 28, 70, 60),
}

bpy.ops.wm.open_mainfile(filepath=str(BOAT / f"{MODEL}.blend"), use_scripts=False)
scene = bpy.context.scene
scene.timeline_markers.clear()  # they would override the camera
for o in list(scene.objects):
    if o.type in ("LIGHT", "CAMERA"):
        bpy.data.objects.remove(o, do_unlink=True)


def material(name, colour, rough, metal=0.0, ior=1.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*colour, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    p.inputs["IOR"].default_value = ior
    return m


def solid(name, verts, faces, mat):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o)
    return o


def plane(name, z, half, mat):
    return solid(name, [(-half, -half, z), (half, -half, z), (half, half, z), (-half, half, z)], [(0, 1, 2, 3)], mat)


def softbox(name, offset, size, energy, tint):
    data = bpy.data.lights.new(name, "AREA")
    data.shape = "RECTANGLE"
    data.size, data.size_y = size
    data.energy, data.color = energy, tint
    lamp = bpy.data.objects.new(name, data)
    scene.collection.objects.link(lamp)
    lamp.location = CENTRE + Vector(offset)
    lamp.rotation_euler = (-Vector(offset)).to_track_quat("-Z", "Y").to_euler()
    return lamp


def hull_finish(mat, rough, variation, coat):
    # Retain the source colour and fine fabric bump. Break up broad highlights
    # across adjoining panels with one continuous field in scene metres.
    tree = mat.node_tree
    p = tree.nodes["Principled BSDF"]
    pos = tree.nodes.new("ShaderNodeNewGeometry").outputs["Position"]
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.2
    noise.inputs["Detail"].default_value = 5
    tree.links.new(pos, noise.inputs["Vector"])
    gloss = tree.nodes.new("ShaderNodeMapRange")
    gloss.inputs["To Min"].default_value = rough - variation
    gloss.inputs["To Max"].default_value = rough + variation
    tree.links.new(noise.outputs["Fac"], gloss.inputs["Value"])
    tree.links.new(gloss.outputs[0], p.inputs["Roughness"])
    # A narrow damp band fades out above the water. The dry view uses the
    # same material with the water level moved below the hull.
    xyz = tree.nodes.new("ShaderNodeSeparateXYZ")
    tree.links.new(pos, xyz.inputs[0])
    edge = tree.nodes.new("ShaderNodeMath")
    edge.operation = "MULTIPLY_ADD"
    edge.inputs[1].default_value = 0.09
    tree.links.new(noise.outputs["Fac"], edge.inputs[0])
    tree.links.new(xyz.outputs["Z"], edge.inputs[2])
    wet = tree.nodes.new("ShaderNodeMapRange")
    wet.interpolation_type = "SMOOTHSTEP"
    wet.inputs["To Min"].default_value = 0.85
    wet.inputs["To Max"].default_value = coat
    tree.links.new(edge.outputs[0], wet.inputs["Value"])
    tree.links.new(wet.outputs[0], p.inputs["Coat Weight"])
    p.inputs["Coat Roughness"].default_value = 0.17
    return wet


finishes = {
    "Slate panels": (0.44, 0.21, 0.16), "Basalt ceramic": (0.42, 0.15, 0.09),
    "Black Hypalon": (0.61, 0.28, 0.025), "Rubbing strake": (0.50, 0.22, 0.04),
    "Nitrile": (0.46, 0.20, 0.02), "Grey wear pads": (0.69, 0.19, 0.01),
}
wet_bands = [hull_finish(m, *finishes[m.name]) for m in bpy.data.materials if m.users and m.name in finishes]

# ---- the two settings
studio = [
    plane("floor", FLOOR, 600, material("floor", (0.20, 0.225, 0.255), 0.42)),
    softbox("Overhead silk", (-2, -5, 8), (11, 5), 3200, (1, 0.95, 0.88)),
    softbox("Edge strip", (1, 5, 5), (13, 1.6), 2600, (0.76, 0.88, 1)),
    softbox("Bow fill", (-8, -3, 3), (4, 4), 650, (0.85, 0.94, 1)),
]
timber = material("block", (0.045, 0.047, 0.05), 0.7)
for x in (4.0, 9.8):
    top = -0.04
    ring = lambda z, hx, hy: [(x - hx, -hy, z), (x + hx, -hy, z), (x + hx, hy, z), (x - hx, hy, z)]
    studio.append(solid("keel block", ring(FLOOR, .28, .5) + ring(top, .2, .22),
                        [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], timber))

sea = material("sea", (0.004, 0.018, 0.022), 0.06, ior=1.333)
nt = sea.node_tree
coord = nt.nodes.new("ShaderNodeNewGeometry")
height = None
for scale, weight in ((0.35, 1.0), (1.3, 0.28), (5.0, 0.05)):  # swell, ripples, wind texture
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = scale, 3.0
    nt.links.new(coord.outputs["Position"], noise.inputs["Vector"])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY_ADD"
    mul.inputs[1].default_value = weight
    nt.links.new(noise.outputs["Fac"], mul.inputs[0])
    if height is not None:
        nt.links.new(height, mul.inputs[2])
    height = mul.outputs[0]
bump = nt.nodes.new("ShaderNodeBump")
bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.55, 0.22
nt.links.new(height, bump.inputs["Height"])
nt.links.new(bump.outputs["Normal"], nt.nodes["Principled BSDF"].inputs["Normal"])
water = [plane("water", WATERLINE, 3000, sea),
         softbox("Sky fill", (0, -4, 9), (13, 9), 850, (0.78, 0.90, 1))]

# ---- the sky: it lights both settings; the studio camera sees a plain backdrop instead of it
img = bpy.data.images.load(str(HDRI))
probe = img.copy()
probe.scale(512, 256)
px = np.empty(512 * 256 * 4, np.float32)
probe.pixels.foreach_get(px)
lum = px.reshape(256, 512, 4)[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
_, column = np.unravel_index(np.argmax(lum), lum.shape)
sun_az = (0.5 - (column + 0.5) / 512) * 2 * math.pi
bpy.data.images.remove(probe)

world = bpy.data.worlds.new("sky")
scene.world = world
world.use_nodes = True
wt = world.node_tree
wt.nodes.clear()
tc, mapping = wt.nodes.new("ShaderNodeTexCoord"), wt.nodes.new("ShaderNodeMapping")
env = wt.nodes.new("ShaderNodeTexEnvironment")
env.image = img
light, backdrop = wt.nodes.new("ShaderNodeBackground"), wt.nodes.new("ShaderNodeBackground")
backdrop.inputs["Color"].default_value = (0.42, 0.44, 0.47, 1)
path, mix, out = wt.nodes.new("ShaderNodeLightPath"), wt.nodes.new("ShaderNodeMixShader"), wt.nodes.new("ShaderNodeOutputWorld")
wt.links.new(tc.outputs["Generated"], mapping.inputs["Vector"])
wt.links.new(mapping.outputs[0], env.inputs["Vector"])
wt.links.new(env.outputs[0], light.inputs["Color"])
wt.links.new(light.outputs[0], mix.inputs[1])
wt.links.new(backdrop.outputs[0], mix.inputs[2])
wt.links.new(mix.outputs[0], out.inputs["Surface"])

cam_data = bpy.data.cameras.new("cam")
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

scene.render.engine = "CYCLES"
scene.cycles.samples = int(os.environ.get("X12_SAMPLES", "96"))
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = WIDE, HIGH, 100
scene.render.film_transparent = False
scene.render.image_settings.file_format = "PNG"
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"

OUT.mkdir(parents=True, exist_ok=True)
wanted = os.environ.get("X12_VIEWS")
for name, (setting, az, el, dist, lens, sun) in VIEWS.items():
    if wanted and name not in wanted.split(","):
        continue
    on_water = setting == "water"
    for band in wet_bands:
        level = WATERLINE if on_water else FLOOR
        band.inputs["From Min"].default_value = level + 0.07
        band.inputs["From Max"].default_value = level + 0.19
    for o in studio:
        o.hide_render = on_water
    for o in water:
        o.hide_render = not on_water
    # the bow points to -X and port to -Y
    bearing = math.pi + math.radians(az)
    e = math.radians(el)
    cam.location = CENTRE + Vector((math.cos(bearing) * math.cos(e), math.sin(bearing) * math.cos(e), math.sin(e))) * dist
    cam.rotation_euler = (CENTRE - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.lens = lens
    mapping.inputs["Rotation"].default_value = (0, 0, sun_az - (bearing + math.radians(sun)))
    # on the water the camera sees the sky itself
    for link in list(mix.inputs[0].links):
        wt.links.remove(link)
    mix.inputs[0].default_value = 0.0
    if not on_water:
        wt.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    light.inputs["Strength"].default_value = 1.0 if on_water else 0.10
    scene.view_settings.exposure = 1.1 if on_water else 0.9
    scene.render.filepath = str(OUT / f"{name}.png")
    bpy.ops.render.render(write_still=True)
    print(f"rendered {name}", flush=True)
