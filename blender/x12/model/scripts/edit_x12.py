"""Open the supplied X12_Compact.blend, then run this file in Blender's Text Editor.
Change the values below and run again. Nothing is saved automatically.
"""
import bpy
from math import pi, sin, cos
from mathutils import Vector

# ---- EDIT THESE VALUES -------------------------------------------------
# Length of each aerial assembly in metres, including the mount.
ANTENNAS = (1.210, 1.055)    # positive Y, negative Y
LEAN_AFT = 0.054            # horizontal offset per metre of height
LEAN_OUT = 0.012
SHAFT_SCALE = 1.0
# Rebuilding replaces the contents of collection 09. Turn this off to keep manual edits.
REBUILD_ANTENNAS = True

# Distances in metres from the original positions. Positive X moves aft.
TOWER_OFFSET = 0.0
AFT_POD_OFFSET = 0.0
SHOW_AFT_POD = True
SHOW_ANTENNAS = True
SHOW_GREY_PATCHES = True

# Colours in hexadecimal. Use None for a material you want to leave alone.
COLOURS = {
    'Black Hypalon': '111518',
    'Grey wear pads': '474f52',
    'Slate panels': '303a3f',       # hull and some matching panels
    'Basalt ceramic': '394448',     # superstructure
    'Graphite non-slip': '22292d',
    'Night graphite': '1f282e',
}

BOW_LENS_MM = 71
STERN_LENS_MM = 64
EXPOSURE = 0.22
# -----------------------------------------------------------------------

def collection(number):
    return next(c for c in bpy.context.scene.collection.children
                if c.name.startswith(f'{number:02d} '))

def move(o, offset):
    if 'x12_start_x' not in o:
        o['x12_start_x'] = o.location.x
    o.location.x = o['x12_start_x'] + offset

def visible(o, show):
    o.hide_render = o.hide_viewport = not show

def colour(name, value):
    if value is None:
        return
    mat = bpy.data.materials[name]
    rgba = tuple((v/255)**2.2 for v in bytes.fromhex(value.lstrip('#'))) + (1,)
    mat.diffuse_color = rgba
    mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = rgba

def build_antennas(root):
    target = collection(9)
    if len(ANTENNAS) != 2 or min(ANTENNAS) < .27 or SHAFT_SCALE <= 0:
        raise ValueError('Use two heights above 0.27 m and a positive shaft scale.')
    black, edge, dark, gun = [bpy.data.materials[n] for n in
        ('Obsidian','Parkerised hardware','Night graphite','Anodised aluminium')]

    def solid(name, bottom, top, material, bevel):
        n = len(bottom)
        faces = [tuple(reversed(range(n))), tuple(range(n,2*n))]
        faces.extend((i,(i+1)%n,n+(i+1)%n,n+i) for i in range(n))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(bottom+top, [], faces)
        mesh.update()
        o = bpy.data.objects.new(name,mesh)
        target.objects.link(o)
        o.parent = root
        mesh.materials.append(material)
        mod = o.modifiers.new('Edge radius','BEVEL')
        mod.width = bevel
        mod.segments = 4
        mod.harden_normals = True
        o.modifiers.new('Surface normals','WEIGHTED_NORMAL')
        return o

    def box(name,center,size,material,bevel):
        a,b,c = (d/2 for d in size)
        rows = [[(-a,-b,h),(a,-b,h),(a,b,h),(-a,b,h)] for h in (-c,c)]
        solid(name,*rows,material,bevel).location = center

    def rod(name,start,end,r,material,r2=None):
        delta = Vector(end)-Vector(start)
        rows = [[(rad*cos(i*pi/16),rad*sin(i*pi/16),z) for i in range(32)]
                for rad,z in [(r,0),(r if r2 is None else r2,delta.length)]]
        o = solid(name,*rows,material,min(r*.12,.003))
        o.location = start
        o.rotation_euler = delta.to_track_quat('Z','Y').to_euler()

    for o in list(target.objects):
        mesh = o.data
        bpy.data.objects.remove(o,do_unlink=True)
        if isinstance(mesh,bpy.types.Mesh) and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for s,h in zip((1,-1),ANTENNAS):
        x,y,z = 7.423,s*.482,1.373
        box('Gasket',(x,y,z+.006),(.172,.128,.016),black,.007)
        box('Foot',(x,y,z+.022),(.159,.118,.021),gun,.008)
        for a in [-1,1]:
            for c in [-1,1]:
                u,v = x+a*.061,y+c*.041
                rod('Fixing',(u,v,z+.032),(u,v,z+.038),.008,edge)
                box('Slot',(u,v,z+.038),(.009,.002,.0015),black,.0004)
            box('Pivot ear',(x,y+a*.032,z+.061),(.074,.014,.071),dark,.006)
        rod('Joint',(x,y-.045,z+.077),(x,y+.045,z+.077),.027,gun)
        for a in [-1,1]:
            rod('Pin cap',(x,y+a*.045,z+.077),(x,y+a*.05,z+.077),.014,edge)
        def pos(t):
            return x+LEAN_AFT*(t-.077),y+s*LEAN_OUT*(t-.077),z+t
        for a,d,r,t,m in [(.077,.119,.024,.024,gun),(.119,.133,.026,.026,edge),
                          (.133,.21,.025,.014,black),(.21,.229,.014,.014,gun),
                          (.229,h-.019,.0115,.0045,dark),(h-.019,h,.0055,.005,black)]:
            scale = SHAFT_SCALE if a >= .229 else 1
            rod('Tapered whip' if a==.229 else 'Fitting',pos(a),pos(d),r*scale,m,t*scale)
        for i in range(4):
            t = .14+i*.012
            rod('Boot ring',pos(t),pos(t+.005),.026-i*.0017,black)

def apply():
    scene = bpy.context.scene
    root = next((o for o in scene.objects if o.type=='EMPTY' and o.name.startswith('X12')),None)
    if not root or not collection(9).name.endswith('Compact aerials'):
        raise RuntimeError('Open X12_Compact.blend first.')
    if REBUILD_ANTENNAS:
        build_antennas(root)
    for i in (4,5,8,9):
        for o in collection(i).objects:
            move(o,TOWER_OFFSET)
            if i==9:
                visible(o,SHOW_ANTENNAS)
    for o in collection(10).objects:
        if not o.name.startswith(('Flush deck','Lift tab','Pull')):
            move(o,AFT_POD_OFFSET)
            visible(o,SHOW_AFT_POD)
    for o in collection(2).objects:
        if o.name.startswith('Grey square tread'):
            visible(o,SHOW_GREY_PATCHES)
    for name,value in COLOURS.items():
        colour(name,value)
    scene.objects['Bow'].data.lens = BOW_LENS_MM
    scene.objects['Stern'].data.lens = STERN_LENS_MM
    scene.view_settings.exposure = EXPOSURE
    bpy.context.view_layer.update()
    print('X12 edits applied. Use Save As to keep a copy.')

if __name__ == '__main__':
    apply()
