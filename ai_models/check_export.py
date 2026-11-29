"""Step 4b: the exported FBX read back, to look at: checks/export_colliders.jpg (the hulls, each its own colour, over
the see-through LOD0) and export_lods.jpg (its levels, LOD0 on, side by side).

    blender -b --factory-startup -P check_export.py -- dragon
"""
import bpy, os, sys
from mathutils import Vector
NAME = sys.argv[sys.argv.index("--") + 1]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place import Creature, pictures_as_jpeg, save_blend
C = Creature(NAME); Title = C.title
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=C.build("forge", Title, f"{Title}.fbx"))
scene = bpy.context.scene
objs = {o.name: o for o in scene.objects if o.type == "MESH"}
lods = [objs[f"{Title}_LOD{i}"] for i in range(len(objs)) if f"{Title}_LOD{i}" in objs]
cols = [o for n, o in objs.items() if n.endswith("_COL")]
scene.render.engine = "BLENDER_WORKBENCH"; sh = scene.display.shading; sh.light = "STUDIO"
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
pictures_as_jpeg(scene)
scene.world = bpy.data.worlds.new("w")
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scene.collection.objects.link(cam); scene.camera = cam
cam.data.type = "ORTHO"; cam.data.clip_end = 500
def shoot(path, centre, scale, d=(0.8, -1, 0.5)):
    d = Vector(d).normalized(); cam.location = centre + d * 60
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler(); cam.data.ortho_scale = scale
    scene.render.filepath = path; bpy.ops.render.render(write_still=True)
print("DIMS", [round(x, 2) for x in lods[0].dimensions], "LOCATION", [round(x, 2) for x in lods[0].location])
# Framed by the model's own size (an 18 m tree as a 7 m dragon): its middle, and room for all of it.
size = lods[0].dimensions
middle = Vector((0, 0, size.z / 2))
for o in lods[1:]: o.hide_render = True
sh.color_type = "RANDOM"; sh.show_xray = True; sh.xray_alpha = 0.6
for o in cols: o.display_type = "SOLID"
shoot(C.picture("export_colliders"), middle, max(size) * 2.0)
for o in cols: o.hide_render = True
sh.show_xray = False; sh.color_type = "SINGLE"
step = max(size.x, size.y) * 1.15
for i, o in enumerate(lods): o.hide_render = False; o.location.x += (i - (len(lods) - 1) / 2) * step
shoot(C.picture("export_lods"), middle, max(step * len(lods), size.z * 1.6) * 1.1, (0, -1, 0.25))
