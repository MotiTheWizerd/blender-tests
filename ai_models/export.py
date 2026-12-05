"""Step 4: the files Forge's model contract wants, so it stands in the world (a still model; Forge has no moving
creatures yet). A creature's colliders follow its skeleton's regions; a building's (model.json "kind": "building",
read from build/<name>_low.blend, no rig) are slabs of its height cut at its "hulls"; a tree's ("kind": "tree", read
as a building is, sized by its "height" in metres rather than its length) is one tapered column round its trunk, so
what walks into a tree stops at the trunk and passes under the branches. model.json "roughness" (and "metallic")
says how the surface takes the light over the AI's own map: a tree's needles matte.

    blender -b --factory-startup -P export.py -- dragon [length=12]

Reads build/<name>_rig.blend (step 3: the reduced mesh, its maps, its skeleton's weights). Writes build/forge/<Name>/,
ready to copy to unity-game-test Assets/_Project/Content/Models/<Name>/:
  <Name>.fbx     metres, `length` long front to back, standing on its pivot at its footprint's middle; meshes
                 <Name>_LOD0/1/2 (the reduced mesh, 40% and 12% of it) and <Name>_<Region>_COL, a convex hull for each
                 region of the skeleton (the vertices its bones move most), so the colliders hug the body and leave the
                 air between the wings empty
  <Name>_BaseColor.jpg, <Name>_Normal.png (OpenGL), <Name>_MetallicSmoothness.png (metal R, smoothness A), at 2048
  CREDITS.md
"""
import bmesh, bpy, json, os, sys
import numpy as np
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index("--") + 1:]
NAME = args[0]
LENGTH = float(args[1]) if len(args) > 1 else 12.0
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from place import Creature, save_blend
C = Creature(NAME)
Title = C.title
OUT = C.build("forge", Title)
os.makedirs(OUT, exist_ok=True)
MAPS = 2048
# The coarser levels, each a share of the reduced mesh; model.json "lods" says otherwise (a tree's branch slabs break
# apart below about a third: a tree with far cards keeps none, "lods": []).
LODS = tuple(C.spec.get("lods", (0.4, 0.12)))
# Which bones make each collider: a region is the vertices whose strongest bone starts with one of its prefixes.
REGIONS = {
    "Body": ["spine_"], "Neck": ["neck_"], "Head": ["head_"],
    "TailBase": ["tail_0", "tail_1", "tail_2"], "TailMid": ["tail_3", "tail_4", "tail_5"],
    "TailEnd": ["tail_6", "tail_7", "tail_8", "tail_9"],
    "ArmL": ["arm_*.L"], "ArmR": ["arm_*.R"], "LegL": ["leg_*.L"], "LegR": ["leg_*.R"],
    "WingL": ["wing_*.L", "finger"], "WingR": ["wing_*.R", "finger"],
}

# "still" (a creature standing as it was made, no rig: the ravens) and "tree" take the building's path.
TREE = C.spec.get("kind") == "tree"
# A rock: a still that is a shape alone. Forge's one rock material draws every rock, so it goes out with its normal
# map and no colour or surface map of its own, and its <Name>.json says "rock".
ROCK = C.spec.get("kind") == "rock"
BUILDING = C.spec.get("kind") in ("building", "still", "tree", "rock")
bpy.ops.wm.open_mainfile(filepath=C.blend("low" if BUILDING else "rig"))
scene = bpy.context.scene
body = next(o for o in scene.objects if o.type == "MESH")
mesh = body.data.copy()
mesh.transform(body.matrix_world)          # (model.json "turn" was applied by reduce.py)

# Size and pivot: `length` along Y (front to back), or model.json "height" along Z where it says one (a tree, a
# plant), the lowest point on the pivot, the footprint centred on it.
co = np.empty(len(mesh.vertices) * 3); mesh.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
k = C.spec["height"] / (co[:, 2].max() - co[:, 2].min()) if "height" in C.spec else LENGTH / (co[:, 1].max() - co[:, 1].min())
centre = (co.min(0) + co.max(0)) / 2
mesh.transform(Matrix.Scale(k, 4) @ Matrix.Translation((-centre[0], -centre[1], -co[:, 2].min())))
# model.json "pivot" (optional, [across, along, up] metres from there, as sized): where its pivot goes instead, for a
# thing whose pivot says where it is held or worn. Forge stands every model on its footprint's middle whatever its
# pivot (Build Models) and holds it by its pivot (ModelGrip): a saddle's is the top of its underside under the middle
# of its seat, which lies on its horse's back where the rider sits.
if C.spec.get("pivot"):
    mesh.transform(Matrix.Translation([-p for p in C.spec["pivot"]]))
mesh.update()

if TREE:
    # One column round the trunk, as thick as the trunk is just above its root flare (the median reach of what stands
    # 2-6% up, so a low branch tip can't swell it; model.json "trunk_radius" in metres over it), up to "trunk" of the
    # height (default 0.6: well into the crown, where nothing walks), tapering to half. model.json "trunk_band" [from,
    # to] (shares of the height) measures it higher, where roots spread to one side pull the axis off the trunk (the
    # gnarled oak's and the leaning gnarled pine's).
    placed = np.empty(len(mesh.vertices) * 3); mesh.vertices.foreach_get("co", placed); placed = placed.reshape(-1, 3)
    height = placed[:, 2].max()
    low, high = C.spec.get("trunk_band", (0.02, 0.06))
    band = placed[(placed[:, 2] > low * height) & (placed[:, 2] < high * height)]
    axis = band[:, :2].mean(0) if len(band) else np.zeros(2)
    radius = C.spec.get("trunk_radius") or (float(np.median(np.linalg.norm(band[:, :2] - axis, axis=1))) if len(band) else 0.02 * height)
    top = C.spec.get("trunk", 0.6) * height
    ring = [(np.cos(a), np.sin(a)) for a in np.linspace(0.0, 2.0 * np.pi, 12, endpoint=False)]
    points = {"Trunk": [Vector((axis[0] + c * r, axis[1] + s * r, z)) for z, r in ((0.0, radius), (top, radius * 0.5)) for c, s in ring]}
elif BUILDING:
    # A building has no skeleton: its hulls are slabs of its height, cut at model.json's "hulls" (fractions of the
    # height, bottom up); none, one hull (a longhouse is near enough an A-frame prism).
    height = (co[:, 2].max() - co[:, 2].min()) * k
    cuts = [f * height for f in C.spec.get("hulls", [])]
    bounds = [-1e9] + cuts + [1e9]
    points = {("Body" if not cuts else f"Part{i}"): [v.co.copy() for v in mesh.vertices if bounds[i] <= v.co.z <= bounds[i + 1]]
              for i in range(len(bounds) - 1)}
    # model.json "hull_trim" (optional, a share of the vertices): the thin things that stand off a body (a fallen
    # log's dead twigs) would swell its hull into the air round it, so the vertices past that share at each end of
    # each axis are left out of it: the hull wraps the body, and the twigs are walked through.
    trim = C.spec.get("hull_trim")
    if trim:
        for region, pts in points.items():
            p = np.array(pts)
            lo, hi = np.quantile(p, trim, axis=0), np.quantile(p, 1 - trim, axis=0)
            points[region] = [Vector(c) for c in p[((p >= lo) & (p <= hi)).all(axis=1)]]
else:
    # The regions, from the weights (on the same vertices: the copy keeps their order).
    names = {g.index: g.name for g in body.vertex_groups}
    def region_of(bone):
        for region, prefixes in REGIONS.items():
            for p in prefixes:
                stem, _, side = p.partition("*")
                if bone.startswith(stem) and bone.endswith(side) and (region[-1] not in "LR" or bone.endswith("." + region[-1])):
                    return region
        return "Body"
    points = {r: [] for r in REGIONS}
    for v, src in zip(mesh.vertices, body.data.vertices):
        strongest = max(src.groups, key=lambda g: g.weight, default=None)
        points[region_of(names[strongest.group]) if strongest else "Body"].append(v.co.copy())

for o in list(scene.objects):
    bpy.data.objects.remove(o, do_unlink=True)


def link(label, data):
    o = bpy.data.objects.new(label, data)
    scene.collection.objects.link(o)
    return o


lod0 = link(f"{Title}_LOD0", mesh); mesh.name = lod0.name
material = mesh.materials[0]
mesh.materials.clear()
drawn = [lod0]
for level, ratio in enumerate(LODS, start=1):
    o = link(f"{Title}_LOD{level}", mesh.copy())
    m = o.modifiers.new("lod", "DECIMATE"); m.ratio = ratio; m.use_collapse_triangulate = True
    data = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    o.modifiers.clear(); old = o.data; o.data = data; bpy.data.meshes.remove(old)
    data.name = o.name
    drawn.append(o)


def hull(label, verts):
    """A convex hull of at most 250 faces (PhysX cooks at most 255): a larger one is collapsed and wrapped again."""
    hb = bmesh.new()
    for c in verts:
        hb.verts.new(c)
    bmesh.ops.convex_hull(hb, input=hb.verts)
    bmesh.ops.delete(hb, geom=[v for v in hb.verts if not v.link_faces], context="VERTS")
    data = bpy.data.meshes.new(label); hb.to_mesh(data); hb.free()
    h = link(label, data)
    while len(data.polygons) > 250:
        m = h.modifiers.new("fit", "DECIMATE"); m.ratio = 240 / len(data.polygons)
        coarse = bpy.data.meshes.new_from_object(h.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        h.modifiers.clear()
        hb = bmesh.new()
        for v in coarse.vertices:
            hb.verts.new(v.co)
        bpy.data.meshes.remove(coarse)
        bmesh.ops.convex_hull(hb, input=hb.verts)
        bmesh.ops.delete(hb, geom=[v for v in hb.verts if not v.link_faces], context="VERTS")
        hb.to_mesh(data); hb.free()
    return h


cols = [hull(f"{Title}_{r}_COL", p) for r, p in points.items() if len(p) >= 4]

# model.json "wind" ({"bend": metres, "flutter": metres}; wind.py): how the plant moves in a fresh breeze, painted into
# every level's vertices for Forge's foliage shader. Measured on the full mesh, round a tree's trunk.
extras = {}
forge = {}      # what the model's <Name>.json tells Forge's Build Models
WIND = C.spec.get("wind")
if WIND:
    import wind
    shape = wind.shape_of(lod0.data, axis if TREE else None)
    extras["wind"] = {o.name: wind.paint(o.data, WIND, shape) for o in drawn}
    forge["foliage"] = True

# model.json "walk_through": true: what stands in nobody's way (grass, a bush, flowers, ivy, a heap of leaves). Its
# hull is exported as every model's is; Forge keeps it as a trigger, which its editor's picks meet and whoever walks,
# looks, strikes or shoots passes through. A tree says nothing: its trunk stops what walks into it.
if C.spec.get("walk_through"):
    if TREE or ROCK:
        raise RuntimeError(f'{NAME}: a {C.spec["kind"]} stands in the way: it is not "walk_through"')
    forge["walkThrough"] = True

# model.json "seat": true: something ridden on (a saddle, its pivot where it lies on its mount's back). How far over
# its pivot its rider sits, the top of its seat straight above the pivot, goes to Forge, which seats the rider that much
# higher on a mount wearing it.
if C.spec.get("seat"):
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons([v.co for v in lod0.data.vertices], [p.vertices for p in lod0.data.polygons])
    top = max(v.co.z for v in lod0.data.vertices) + 1.0
    hit = tree.ray_cast(Vector((0.0, 0.0, top)), Vector((0.0, 0.0, -1.0)))[0]
    if hit is None or hit.z <= 0.0:
        raise RuntimeError(f'{NAME}: "seat", but nothing of it stands above its pivot')
    forge["seat"] = round(hit.z, 3)
    extras["seat"] = forge["seat"]

# model.json "cards": true (far_cards.py): the tree's last level, six flat pictures of it, which only lean with the
# wind ("cards_atlas": the size of their maps, 1024 unless it says). A plant that is no tree has them too (2026-12-02):
# Forge's ground cover grows plants by the hundred, a few triangles each past the first meters; it says its own
# "lod_heights", since CARD_HEIGHTS are a forest's. "lod_heights": the share of the screen's height under which each level gives way to the next (the last is
# culled as every model is); a tree with cards steps down sooner than Forge's own spread, since a forest is thousands
# of them. CARD_HEIGHTS, by how many levels it has: with its full mesh alone ("lods": []) the cards take over under
# half the screen's height; with a coarser mesh between, that one from 0.6 and the cards under a quarter.
CARD_HEIGHTS = {2: [0.5], 3: [0.6, 0.25]}
if C.spec.get("cards"):
    import far_cards
    bsdf = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    smooth = 1.0 - C.spec.get("roughness", bsdf.inputs["Roughness"].default_value)
    cards, extras["cards"] = far_cards.bake(scene, lod0, bsdf.inputs["Base Color"].links[0].from_node.image, Title, len(drawn), OUT,
                                             smooth, preview=C.checks("export_cards.png"),
                                             size=C.spec.get("cards_atlas", far_cards.ATLAS))
    if WIND:
        wind.paint(cards.data, {"bend": WIND.get("bend", 0.0)}, shape)
    drawn.append(cards)
    forge["cardParts"] = [far_cards.PART]
    forge["lodHeights"] = C.spec.get("lod_heights", CARD_HEIGHTS.get(len(drawn), []))
    if len(forge["lodHeights"]) != len(drawn) - 1:
        raise RuntimeError(f'{NAME}: "lod_heights" names {len(forge["lodHeights"])} of {len(drawn)} levels: one for each but the last')

# Maps at Forge's size, in its packing (glTF's rm: roughness G, metal B -> URP: metal R, smoothness A).
def image_in(socket_name):
    bsdf = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    node = bsdf.inputs[socket_name].links[0].from_node
    while node.type != "TEX_IMAGE":
        node = next(i for i in node.inputs if i.is_linked).links[0].from_node
    return node.image
def pixels(image):
    image = image.copy(); image.scale(MAPS, MAPS)
    a = np.empty(MAPS * MAPS * 4, np.float32); image.pixels.foreach_get(a)
    return a.reshape(MAPS, MAPS, 4)
def save(array, label, alpha, colour):
    image = bpy.data.images.new(label, MAPS, MAPS, alpha=alpha)
    image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    image.pixels.foreach_set(np.ascontiguousarray(array, np.float32).ravel())
    settings = scene.render.image_settings
    settings.file_format, settings.color_mode = ("PNG", "RGBA" if alpha else "RGB") if not colour else ("JPEG", "RGB")
    settings.compression, settings.quality = 100, 92
    image.save_render(os.path.join(OUT, label + (".jpg" if colour else ".png")), scene=scene)
bsdf = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
if not ROCK:
    save(pixels(image_in("Base Color")), f"{Title}_BaseColor", alpha=False, colour=True)
if bsdf.inputs["Normal"].is_linked:
    save(pixels(image_in("Normal")), f"{Title}_Normal", alpha=False, colour=False)
if ROCK:
    rm = None
    forge["rock"] = True
elif "roughness" in C.spec:   # model.json says how the surface takes the light, over the AI's own (a tree's needles: matte)
    rm = np.zeros((MAPS, MAPS, 4), np.float32)
    rm[..., 1] = C.spec["roughness"]
    rm[..., 2] = C.spec.get("metallic", 0.0)
elif bsdf.inputs["Roughness"].is_linked:
    rm = pixels(image_in("Roughness"))
else:   # no rm map (raven_cloak came with colour and normal only): the material's own roughness and metal, flat
    rm = np.zeros((MAPS, MAPS, 4), np.float32)
    rm[..., 1] = bsdf.inputs["Roughness"].default_value
    rm[..., 2] = bsdf.inputs["Metallic"].default_value
if rm is not None:
    ms = np.zeros_like(rm); ms[..., 0] = rm[..., 2]; ms[..., 3] = 1.0 - rm[..., 1]
    save(ms, f"{Title}_MetallicSmoothness", alpha=True, colour=False)

bpy.ops.object.select_all(action="DESELECT")
for o in drawn + cols:
    o.select_set(True)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT, f"{Title}.fbx"), use_selection=True, object_types={"MESH"},
                         apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", axis_forward="-Z", axis_up="Y",
                         bake_space_transform=True, mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="STRIP",
                         colors_type="LINEAR")
# What Forge's Build Models reads beside the model; a model that says nothing has no file (one left by an older run goes).
settings = os.path.join(OUT, f"{Title}.json")
if forge:
    json.dump(forge, open(settings, "w"))
elif os.path.exists(settings):
    os.remove(settings)
# Who made the model: Tripo, unless model.json says otherwise ("made_by": the Semantix 3D editor's agent's rocks).
MADE_BY = C.spec.get("made_by", "Generated by Tripo AI (tripo3d.ai" + ("" if ROCK else ", 4K PBR")
                     + ") on Moti's Tripo Pro plan (private models, commercial use).")
open(os.path.join(OUT, "CREDITS.md"), "w").write(
    f"# {Title}\n\n{MADE_BY}\n"
    "Reduced, baked and exported by blender-tests/ai_models (Moti + Claude).\n")
dims = [round(float(d), 2) for d in (co.max(0) - co.min(0)) * k]
report = {"length": LENGTH, "scale": round(k, 3), "size_m": dims,
          "triangles": {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in drawn},
          "colliders": {c.name: len(c.data.polygons) for c in cols}, **extras}
json.dump(report, open(C.checks("export.json"), "w"), indent=1)
print("EXPORT", json.dumps(report))
