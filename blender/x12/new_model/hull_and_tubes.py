"""Optional geometry editor for the included X12. Updates vertices in place.
Keep the original mesh topology and names. Run before applying any modifiers.
"""
import bpy
from math import pi,sin,cos
from mathutils import Vector

# ---- EDIT HERE (metres, except counts and angles) -----------------------
TUBE_RADIUS = .350
BOW_RISE = .218
KEEL_HEIGHT = -.065
STEP_HEIGHT = .075
PATCH_LENGTH = .49
PATCH_SPACING = .53
PATCH_START = 4.15
PATCH_ANGLES = (.76,2.19)   # radians
# ------------------------------------------------------------------------
def height(x):
    return .64+.046*(11.65-x)+BOW_RISE*max(0,1-x/5)**2

def width(x):
    return 1.45-.96*max(0,1-x/5.8)**2

def radius(x):
    return TUBE_RADIUS-.157*max(0,(x-11.56)/.69)-.10*max(0,1-x/5)**2

def ease(t):
    t=min(1,max(0,t))
    return t*t*(3-2*t)

def station(x,step=0):
    y=(width(x)-.05)*min(1,max(.006,1-(max(0,1.45-x)/1.26)**1.1))
    z=height(x)
    k=KEEL_HEIGHT+1.36*max(0,1-x/2.6)**2.4+step
    return y,z,k,z-.206+step

def bow(x):
    y,z,k,c=station(x)
    y=(width(x)-.05)*(1-.987*max(0,(2.55-x)/2.332)**2.65)
    q=ease((x-.218)/1.9)
    sec=[(.018*y,k)]
    for t in (.33,.64):
        u=t*y
        v=k+(c-k)*.955*(t-.018)/.822
        d=.00015+.05985*ease((x-1.42)/1.73)
        sec += [(u-.45*d,v-.233*d),(u+d,v-.233*d),
                (u+d*1.025,v+(c-k)*.955*1.025*d/(.822*y))]
    return sec+[(.84*y,k+.955*(c-k)),((.84+.094*q)*y,c-.025*q),
                (y,c-.027*q),(y+.003,z+.025),(.88*y,z+.025),
                (.73*y,.632+.598*(1-ease((x-.33)/1.88)))]

def hull(j):
    cuts=[.218,4.68,6.02,7.19,8.48,11.37]
    a,h=cuts[j:j+2]
    steps=60 if j else 160
    for i in range(steps+1):
        x=a+(h-a)*i/steps
        y,z,k,c=station(x,STEP_HEIGHT*(1-i/steps))
        sec=bow(x) if not j else [(.018*y,k),(.84*y,k+.955*(c-k)),(.934*y,c-.025),
            (y,c-.027),(y+.003,z+.025),(.89*y,z+.025),(.77*y,min(z,.632))]
        for u,v in sec+[(-u,v) for u,v in sec[::-1]]:
            yield x,u,v

def rail(j,side,t):
    cuts=[.218,4.68,6.02,7.19,8.48,11.37]
    a,h=cuts[j:j+2]
    for i in range(45):
        x=a+(h-a)*i/44
        y,z,k,c=station(x,STEP_HEIGHT*(1-i/44))
        u,v,d=y*t,k+1.137*t*(c-k),.06
        for du,dv in [(-d*.45,.012),(d,.07),(d,-.014),(-d*.45,-.014)]:
            yield x,side*(u+du),v+dv

def point(x,t,d,side):
    if x<.87:
        a=(.87-x)/.87*pi/2
        X,Y,n,g=.87-.62*sin(a),width(.87)*cos(a),-sin(a),cos(a)
    else:
        X,Y,n,g=x,width(x),0,1
    r=radius(X)+d
    return X+n*r*cos(t),side*(Y+g*r*cos(t)),height(X)+r*sin(t)

def run():
    scene=bpy.context.scene
    if not scene.objects.get('Forebody • continuous strakes'):
        raise ValueError('Open X12_Compact.blend first.')
    changes=[]
    def queue(name,points):
        mesh=scene.objects[name].data
        coords=list(points)
        if len(coords)!=len(mesh.vertices):
            raise ValueError('Topology has changed for '+name)
        changes.append((mesh,coords))
    def ordered(name,i):
        return name if not i else f'{name}.{i:03d}'
    queue('Forebody • continuous strakes',hull(0))
    for j in range(1,5):
        queue('Planing surface '+str(j+1),hull(j))
        for index in range(4):
            queue(ordered('Spray rail',4*j+index),
                  rail(j,(-1,1)[index//2],(.33,.64)[index%2]))
    xs=[.87*i/48 for i in range(48)]+[.87+10.69*i/160 for i in range(161)]+[11.57,12.23,12.25]
    for i,side in enumerate((-1,1)):
        queue(ordered('Fabric chamber',i),
              (point(x,k*pi/48,0,side) for x in xs for k in range(96)))
        def strip(name,xx,a,b,d):
            queue(name,(point(x,a+(b-a)*k/24,d,side) for x in xx for k in range(25)))
        for j,(t,h,d) in enumerate([(0,.17,.009),(0,.106,.018),(.086,.012,.022),(-.086,.012,.022)]):
            strip(ordered('Continuous bumper',4*i+j),xs,t-h,t+h,d)
        for j,x in enumerate([.87,2.92,4.11,6.47,8.83,10.35,11.56,12.21]):
            strip(ordered('Panel seam',8*i+j),[x-.017,x,x+.017],-pi,pi,.0028)
        for j in range(11):
            x=PATCH_START+j*PATCH_SPACING
            strip(ordered(f'Grey square tread {j+1:02d}',i),
                  [x+k*PATCH_LENGTH/10 for k in range(11)],*PATCH_ANGLES,.007)
    for mesh,coords in changes:
        for v,p in zip(mesh.vertices,coords):
            v.co=p
        mesh.update()
    bpy.context.view_layer.update()
    print('Updated',len(changes),'X12 meshes.')

if __name__=='__main__':
    run()
