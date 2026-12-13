X12 Compact | Blender editing kit

1. Extract the ZIP. Open X12_Compact.blend and use File > Save As to make a working copy.
2. In the Scripting workspace, select edit_x12.py from the Text Editor dropdown.
3. Change the values near the top. With the mouse in the text editor, press Alt+P or click Run Script.
4. Use frame 1 for the bow and frame 2 for the stern. F12 renders one view.
5. Save your working copy to keep the changes. Reopen the original to reset.

Three scripts are embedded in the .blend and also supplied separately. Blender's Python is sufficient. The embedded and external copies do not sync automatically. If you edit in VS Code, load the external file with Text > Open in Blender and run that copy.

edit_x12.py
For example, change ANTENNAS to (0.95, 0.85) and run. Dimensions are in metres. Both mounts and whips in collection 09 are recreated when REBUILD_ANTENNAS is True. Keep other objects out of that collection. Turn rebuilding off if you edited the antenna meshes by hand. Offsets, visibility, colours and lens settings are reapplied each run. Shared materials change several surfaces together.

hull_and_tubes.py
Optional. Edits the original vertices of 69 hull, rail, tube and pad meshes. Run in Object Mode before applying modifiers, changing topology or renaming objects. It overwrites manual vertex edits to those parts. Start with small changes. The deck, hardware, end caps and other nearby parts do not automatically follow hull or tube changes. Check clearances visually.

render_views.py
Writes two numbered transparent PNGs to a renders folder beside the current .blend. Use SCALE_PERCENT = 25 for a quick preview. Set DENOISE = False if your build lacks OpenImageDenoise. The earlier renders used external denoising so minor image differences are expected.

Scope
The scripts were reconstructed for the supplied compact model. They depend on its geometry, names, materials, cameras and collections. They do not generate the entire scene from an empty file. Remaining objects can be edited directly in Blender. The equipment is decorative.

Tested in Blender 4.3.2 with two low-resolution test renders and denoising off. Blender 5 was not tested.
