"""Step 2 for a creature: a game mesh from the AI's film-scale one, its detail baked into a normal map.

    blender -b --factory-startup -P reduce.py -- dragon [triangles=40000] [bake_size=4096]

Reads <name>/source_tripo.glb. Welds the glTF's UV-seam splits (they stay seams in the UVs), copies the mesh and
collapses the copy to `triangles`, keeping its UVs, so the AI's own colour and roughness/metal maps still fit it.
Only the shape's detail is lost, so only the normal map is baked again: Cycles on the GPU, from the full mesh with
its own normal map (so the bake carries both the sculpted scales and the map's fine grain) onto the reduced one.
A sliced model is read as join.py made it (one mesh, the parts' maps in one atlas), and the reduced mesh is unwrapped
afresh and its colour baked from the full one as well (UNWRAP; any model can ask for it, "unwrap": true).

Writes, in <name>/build/ (made again by running it):
  <Name>_BaseColor.jpg, <Name>_RM.jpg   the AI's maps, unchanged (R unused, G roughness, B metal: glTF's packing)
  <Name>_Normal.png                     the baked tangent-space normals (OpenGL, Y+, as Unity wants)
  <name>_low.blend                      the reduced mesh with its material, for the rig (step 3)
and in <name>/checks/: reduce_compare.jpg (full left, reduced right, EEVEE, the same light), reduce_head_high/low.jpg
(the head close), reduce.json (triangles before and after, timings).
"""
import bmesh, bpy, json, math, os, sys, time
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
NAME = args[0]
TRIANGLES = int(args[1]) if len(args) > 1 else 40000
BAKE = int(args[2]) if len(args) > 2 else 4096
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place import Creature, pictures_as_jpeg, save_blend
C = Creature(NAME)
Title = C.title
report = {"triangles_target": TRIANGLES, "bake_size": BAKE}
t0 = time.time()

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=C.whole)
scene = bpy.context.scene
# A model that came as several meshes (a scatter of loose stones, each its own) is made one, each where it stood.
several = [o for o in scene.objects if o.type == "MESH"]
if len(several) > 1:
    bpy.ops.object.select_all(action="DESELECT")
    for o in several:
        o.select_set(True)
    bpy.context.view_layer.objects.active = several[0]
    bpy.ops.object.join()
    report["meshes_joined"] = len(several)
high = next(o for o in scene.objects if o.type == "MESH")
high.data.transform(high.matrix_world)       # the glTF's root baked in; the mesh stands on its own
# model.json "turn" (optional, degrees about Z, counter-clockwise from above): a model the AI faced elsewhere than -Y
# is turned to face it here, so every later step (landmarks, rig, clips, export) sees it straight. raven_2 faced -X
# (90); raven_1_fly came yawed (-14.5).
if C.spec.get("turn"):
    from mathutils import Matrix
    high.data.transform(Matrix.Rotation(math.radians(C.spec["turn"]), 4, "Z"))
# model.json "stretch" (optional, [across, along, up] factors, after the turn): a model made to fit something of
# Forge's is stretched to it here, so every later step sees it as it will be. The saddle (2026-12-05): 1.45 across,
# its inside to the horse's back, which is broader than the AI made the saddle for.
if C.spec.get("stretch"):
    from mathutils import Matrix
    high.data.transform(Matrix.Diagonal((*C.spec["stretch"], 1.0)))
high.parent = None
high.matrix_world.identity()
for o in list(scene.objects):
    if o is not high:
        bpy.data.objects.remove(o, do_unlink=True)
high.name = high.data.name = Title + "_High"

bm = bmesh.new(); bm.from_mesh(high.data)
bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
# A rock ("kind": "rock") is a shape alone: Forge's one rock material gives every rock its colour and grain by where
# its surface lies, so the AI's model comes without maps or UVs, and only its shape's detail is kept, baked into a
# normal map on UVs made here. It is closed first (model.json "close", a rock's default): the AI leaves a rock that
# stood on the ground open underneath, and a rock is turned any way up and sunk into the land, so every open rim is
# filled: each rim (the open edges that touch) gets a vertex at its middle and a triangle from every one of its edges
# to it, wound against the face the edge has, so the fill faces out as its neighbours do. (Blender's own hole filler
# gave up on a rim that touches itself: it left half of rock_crag's open.)
ROCK = C.spec.get("kind") == "rock"


def close_rims(bm, which=lambda rim: True):
    """Fills each open rim `which` takes (all of them by default); returns (open edges, rims, rims filled)."""
    open_edges = [e for e in bm.edges if e.is_boundary]
    rims, seen = [], set()
    for start in open_edges:
        if start in seen:
            continue
        rim, stack = [], [start]
        seen.add(start)
        while stack:
            edge = stack.pop(); rim.append(edge)
            for v in edge.verts:
                for other in v.link_edges:
                    if other.is_boundary and other not in seen:
                        seen.add(other); stack.append(other)
        rims.append(rim)
    filled = [rim for rim in rims if which(rim)]
    for rim in filled:
        corners = {v for e in rim for v in e.verts}
        middle = bm.verts.new(sum((v.co for v in corners), Vector()) / len(corners))
        for edge in rim:
            loop = edge.link_loops[0]                      # its one face runs loop.vert -> loop.link_loop_next.vert
            bm.faces.new((loop.link_loop_next.vert, loop.vert, middle))
    return len(open_edges), len(rims), len(filled)


if C.spec.get("close", ROCK):
    open_edges, rims, _ = close_rims(bm)
    report["closed"] = {"open_edges": open_edges, "rims": rims, "still_open": sum(1 for e in bm.edges if e.is_boundary)}
# model.json "drop_ground" (optional, true): the AI stands a plant on a disc of soil of its own, which would lie on
# Forge's ground as a patch of another colour. The disc is a shell apart from the plant's: one as wide as most of the
# footprint (GROUND's "wide" share of it, both ways) that ends low (under its "low" share of the height). It goes, and the plant
# stands on what is left (the export puts the lowest point on the pivot). A model without such a shell is refused.
# Its own measures in place of true ({"wide": 0, "low": 0.07}: every shell that ends in the lowest 7%, the patch and
# the tufts of grass round a tree's foot, spruce_4).
# A disc that is one skin with the tree (its roots run into it: the broadleaf trees of 2026-12-01) is cut away by
# "cut", a share of the height: everything under that level goes, the model sliced flat there, and each rim the slice
# leaves (a trunk's, a root's) is closed, so a tree on a slope shows no hole on its downhill side. The shells are then
# measured on what is left, and finding none to drop is no failure when the cut took the disc.
GROUND = {"wide": 0.6, "low": 0.25}
if C.spec.get("drop_ground"):
    if isinstance(C.spec["drop_ground"], dict):
        GROUND.update(C.spec["drop_ground"])
    if GROUND.get("cut"):
        bottom = min(v.co.z for v in bm.verts)
        level = bottom + GROUND["cut"] * (max(v.co.z for v in bm.verts) - bottom)
        faces_before = len(bm.faces)
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6,
                               plane_co=(0, 0, level), plane_no=(0, 0, 1), clear_inner=True)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        faces_cut = faces_before - len(bm.faces)
        on_cut = lambda rim: all(abs(v.co.z - level) < 1e-5 for e in rim for v in e.verts)
        _, _, capped = close_rims(bm, on_cut)
        report["ground_cut"] = {"at": GROUND["cut"], "faces": faces_cut, "rims_capped": capped}
    lo = Vector([min(v.co[i] for v in bm.verts) for i in range(3)])
    size = Vector([max(v.co[i] for v in bm.verts) for i in range(3)]) - lo
    seen, dropped = set(), []
    for start in bm.verts:
        if start in seen:
            continue
        shell, stack = [], [start]
        seen.add(start)
        while stack:
            a = stack.pop(); shell.append(a)
            for e in a.link_edges:
                b = e.other_vert(a)
                if b not in seen:
                    seen.add(b); stack.append(b)
        spans = [max(v.co[i] for v in shell) - min(v.co[i] for v in shell) for i in range(2)]
        if all(spans[i] >= GROUND["wide"] * size[i] for i in range(2)) and max(v.co.z for v in shell) - lo.z < GROUND["low"] * size.z:
            dropped.append(shell)
    if not dropped and not GROUND.get("cut"):
        raise RuntimeError(f'{NAME}: "drop_ground" found no wide, low shell to drop')
    report["ground_dropped"] = {"shells": len(dropped), "faces": len({f for shell in dropped for v in shell for f in v.link_faces})}
    bmesh.ops.delete(bm, geom=[v for shell in dropped for v in shell], context="VERTS")
# model.json "uv_seams" (a cost factor; absent: 0, the old collapse): the vertices on a UV seam are made dear to
# collapse, so the reduced faces don't span two of the AI's texture islands and stretch the colour across them (the
# viking_longhouse's shingle roof, cut into many small islands, smeared without it). The seams get half weight:
# at full weight Blender never collapses them at all (the longhouse stopped at 288k triangles of 40k asked).
SEAMS = float(C.spec.get("uv_seams", 0))
seam_verts = []
if SEAMS:
    uv = bm.loops.layers.uv.active
    seam_verts = [v.index for v in bm.verts
                  if len({(round(l[uv].uv.x, 5), round(l[uv].uv.y, 5)) for l in v.link_loops}) > 1]
    report["uv_seams"] = SEAMS
    report["seam_vertices"] = len(seam_verts)
bm.to_mesh(high.data); bm.free()
report["triangles_source"] = sum(len(f.vertices) - 2 for f in high.data.polygons)

# The AI's maps, saved beside the script under our names.
material = high.data.materials[0]
images = {n.image.name: n for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image}
def save(image, path, fmt):
    image.filepath_raw = path
    image.file_format = fmt
    image.save()
for name, node in images.items():
    if "basecolor" in name:
        save(node.image, C.build(f"{Title}_BaseColor.jpg"), "JPEG")
    elif "_rm" in name:
        save(node.image, C.build(f"{Title}_RM.jpg"), "JPEG")
# Absent for some models (elf_m_1 came with a colour map only): the bake then carries the sculpt alone.
normal_node = next((n for name, n in images.items() if "normal" in name), None)

# The reduced copy: collapse keeps the UVs, triangulated so Unity shades it exactly as it was baked.
low = high.copy(); low.data = high.data.copy()
low.name = low.data.name = Title
scene.collection.objects.link(low)
bpy.context.view_layer.objects.active = low
mod = low.modifiers.new("reduce", "DECIMATE")
mod.decimate_type = "COLLAPSE"
mod.ratio = TRIANGLES / report["triangles_source"]
mod.use_collapse_triangulate = True
if SEAMS:
    group = low.vertex_groups.new(name="uv_seams")
    group.add(seam_verts, 0.5, "REPLACE")
    mod.vertex_group = group.name
    mod.invert_vertex_group = True          # Blender's collapse: weight 1 is cheap, 0 dear; the seams are the dear ones
    mod.vertex_group_factor = SEAMS
t = time.time()
bpy.ops.object.modifier_apply(modifier=mod.name)
if SEAMS:
    low.vertex_groups.remove(low.vertex_groups["uv_seams"])
report["decimate_s"] = round(time.time() - t, 1)
report["triangles"] = sum(len(f.vertices) - 2 for f in low.data.polygons)


# A sliced model (join.py), or any whose model.json asks ("unwrap": true), gets UVs of its own instead of the AI's:
# the collapse keeps each vertex's UVs, but a face it stretches over one of the AI's UV islands' edges takes corners
# from two islands and smears what lies between across itself (the black gap, or another part's square of the atlas;
# woman_1: patches on the forearm, belly and hip). Keeping seams dear to the collapse ("uv_seams") folded faces over
# instead (woman_1: 200 faces turned against the surface, dark slivers in the light), and no choice of one island per
# face can map a face that truly lies across a seam. Unwrapped, the reduced mesh's own islands follow its own faces,
# and its colour is baked from the full mesh as its normals are (below), so nothing can smear.
UNWRAP = bool(C.spec.get("sliced") or C.spec.get("unwrap", ROCK))
# A model the AI gave no colour (a rock) has none to bake: its unwrapped mesh carries its normals alone.
COLOURED = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].is_linked
if UNWRAP:
    if any("_rm" in name for name in images):
        raise SystemExit("REDUCE unwrap: this model has a roughness/metal map, which isn't baked yet")
    for layer in list(low.data.uv_layers):
        low.data.uv_layers.remove(layer)
    low.data.uv_layers.new(name="UVMap")
    bpy.ops.object.select_all(action="DESELECT")
    low.select_set(True)
    bpy.context.view_layer.objects.active = low
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.002, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(rotate=True, margin=0.002)
    bpy.ops.object.mode_set(mode="OBJECT")
for f in low.data.polygons:
    f.use_smooth = True

# The low material: the AI's own, its normal map swapped for the bake once it is done.
low_mat = material.copy(); low_mat.name = Title
low.data.materials.clear(); low.data.materials.append(low_mat)
baked = bpy.data.images.new(f"{Title}_Normal", BAKE, BAKE, alpha=False)
baked.colorspace_settings.name = "Non-Color"
target = low_mat.node_tree.nodes.new("ShaderNodeTexImage")
target.image = baked
low_mat.node_tree.nodes.active = target

scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"; prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == "OPTIX"
scene.cycles.device = "GPU"
scene.cycles.samples = 1
size = max(high.dimensions)
bake = scene.render.bake
bake.use_selected_to_active = True
# Out past the reduced surface, so the rays start outside the full one, and back in: model.json "bake_reach" (share of
# the size; absent: 0.004, the ray 3x as long). Too far out, a ray starting across a narrow fold lands on the far side
# of it (woman_1 at 0.004: stripes in the cleavage and the groin); her reduced surface lies within ~0.0005 of the full.
REACH = float(C.spec.get("bake_reach", 0.004))
bake.cage_extrusion = REACH * size
bake.max_ray_distance = 3 * REACH * size
bake.margin = 8
bake.normal_space = "TANGENT"
bpy.ops.object.select_all(action="DESELECT")
high.select_set(True); low.select_set(True)
bpy.context.view_layer.objects.active = low
if UNWRAP and COLOURED:
    # The colour, as the full mesh shows it, at its atlas's size: the base colour alone (no light), margin round the
    # islands for the mipmaps. It replaces the AI's map as <Title>_BaseColor and on the reduced material.
    colour_node = next(n for n in low_mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].links[0].from_node
    side = colour_node.image.size[0]
    colour = bpy.data.images.new(f"{Title}_BaseColor", side, side, alpha=False)
    colour_target = low_mat.node_tree.nodes.new("ShaderNodeTexImage")
    colour_target.image = colour
    low_mat.node_tree.nodes.active = colour_target
    bake.margin = 16
    bake.use_pass_direct = bake.use_pass_indirect = False
    bake.use_pass_color = True
    t = time.time()
    bpy.ops.object.bake(type="DIFFUSE")
    report["colour_bake_s"] = round(time.time() - t, 1)
    save(colour, C.build(f"{Title}_BaseColor.jpg"), "JPEG")
    colour_node.image = colour
    low_mat.node_tree.nodes.remove(colour_target)
    low_mat.node_tree.nodes.active = target
    bake.margin = 8
t = time.time()
bpy.ops.object.bake(type="NORMAL")
report["bake_s"] = round(time.time() - t, 1)
save(baked, C.build(f"{Title}_Normal.png"), "PNG")
if normal_node:
    own_normal = next(n for n in low_mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image is normal_node.image)
    own_normal.image = baked
    low_mat.node_tree.nodes.remove(target)
else:
    # No map of its own to swap: the bake is wired in through a normal-map node, as the glTF importer would.
    nodes, links = low_mat.node_tree.nodes, low_mat.node_tree.links
    normal_map = nodes.new("ShaderNodeNormalMap")
    links.new(target.outputs["Color"], normal_map.inputs["Color"])
    links.new(normal_map.outputs["Normal"], next(n for n in nodes if n.type == "BSDF_PRINCIPLED").inputs["Normal"])

# Side by side: the full mesh left, the reduced right, in EEVEE under one light.
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x, scene.render.resolution_y = 1800, 900
pictures_as_jpeg(scene)
world = bpy.data.worlds.new("w"); scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.05, 0.06, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 4; sun.rotation_euler = (math.radians(50), 0, math.radians(30))
scene.collection.objects.link(sun)
offset = high.dimensions.x * 1.1
low.location.x = offset / 2; high.location.x = -offset / 2
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam); scene.camera = cam
cam.data.type = "ORTHO"; cam.data.clip_end = size * 20
def shoot(path, centre, scale, d):
    d = Vector(d).normalized()
    cam.location = centre + d * size * 4
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = scale
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
mid = Vector((0, 0, size * 0.28))
shoot(C.picture("reduce_compare"), mid, max(offset * 2.1, size * 1.7), (0.5, -1, 0.35))   # wide (wings) or long (a house)
# The head close: each dragon's own head, one above the other is not possible in one frame, so two shots.
head = max(high.data.vertices, key=lambda v: v.co.z - v.co.y * 0.5).co.copy()   # far up and forward: the horns
for which, obj in (("high", high), ("low", low)):
    for o in (high, low):
        o.hide_render = o is not obj
    shoot(C.picture(f"reduce_head_{which}"), obj.location + head - Vector((0, 0, size * 0.06)), size * 0.3, (0.6, -1, 0.15))
for o in (high, low):
    o.hide_render = False
low.location = (0, 0, 0)

# Keep only the reduced dragon for the rig.
bpy.data.objects.remove(high, do_unlink=True)
for o in (sun, cam):
    bpy.data.objects.remove(o, do_unlink=True)
for image in bpy.data.images:
    if image.filepath_raw:
        image.filepath = image.filepath_raw     # point at the saved files, not the glb's packed copies
bpy.ops.file.make_paths_relative()
save_blend(bpy, C.blend("low"))
report["total_s"] = round(time.time() - t0, 1)
json.dump(report, open(C.checks("reduce.json"), "w"), indent=1)
print("REDUCE", json.dumps(report))
