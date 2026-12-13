"""Run in Blender to export transparent PNGs next to the saved project."""
import bpy
from pathlib import Path

WIDTH = 2880
HEIGHT = 1620
SAMPLES = 32
SCALE_PERCENT = 100      # Try 25 for previews
DENOISE = True           # Switch off on Blender builds without OpenImageDenoise

def render():
    if not bpy.data.filepath:
        raise RuntimeError('Save your .blend file first.')
    path=Path(bpy.data.filepath)
    folder=path.parent/'renders'
    folder.mkdir(exist_ok=True)
    i=1
    while any((folder/f'{path.stem}_{name}_{i:03d}.png').exists() for name in ('Bow','Stern')):
        i+=1
    scene=bpy.context.scene
    r=scene.render
    prev_frame,prev_cam=scene.frame_current,scene.camera
    settings=[(r,dict(engine='CYCLES',resolution_x=WIDTH,resolution_y=HEIGHT,
                      resolution_percentage=SCALE_PERCENT,film_transparent=True,
                      use_file_extension=True,filepath=r.filepath)),
              (r.image_settings,dict(file_format='PNG',color_mode='RGBA')),
              (scene.cycles,dict(samples=SAMPLES,use_denoising=DENOISE))]
    old=[(obj,{k:getattr(obj,k) for k in vals}) for obj,vals in settings]
    try:
        for obj,vals in settings:
            for k,v in vals.items():
                setattr(obj,k,v)
        for frame,name in enumerate(('Bow','Stern'),1):
            scene.frame_set(frame)
            scene.camera=scene.objects[name]
            r.filepath=str(folder/f'{path.stem}_{name}_{i:03d}.png')
            bpy.ops.render.render(write_still=True)
    finally:
        for obj,vals in old:
            for k,v in vals.items():
                setattr(obj,k,v)
        scene.frame_set(prev_frame)
        scene.camera=prev_cam

if __name__=='__main__':
    render()
