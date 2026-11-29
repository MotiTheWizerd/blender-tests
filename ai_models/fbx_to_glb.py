"""Step 0b: a Tripo export saved as FBX (its colour beside it in <file>.fbm/) made into the GLB every step reads, its
maps packed inside, so the recipe runs on it unchanged.

    blender -b --factory-startup -P fbx_to_glb.py -- spruce_1 C:/Users/User/Downloads/tripo/model.fbx

Writes <name>/source_tripo.glb (private, not in git, as every source is). The FBX is imported by its absolute path, or
its maps don't load.
"""
import bpy, os, sys
args = sys.argv[sys.argv.index("--") + 1:]
NAME, FBX = args[0], os.path.abspath(args[1])
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place import Creature
C = Creature(NAME)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=FBX)
missing = [i.name for i in bpy.data.images if not i.has_data and i.source == "FILE"]
if missing:
    raise RuntimeError(f"maps not found beside {FBX}: {missing}")
bpy.ops.export_scene.gltf(filepath=C.source, export_format="GLB", export_image_format="AUTO", export_apply=True)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
print("SOURCE", C.source, "meshes", len(meshes), "triangles", sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons),
      "maps", [(i.name, tuple(i.size)) for i in bpy.data.images if i.has_data])
