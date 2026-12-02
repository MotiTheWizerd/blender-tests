"""A tree's far level: flat cards carrying pictures of it, for when it stands too far off for its branches to matter.

model.json "cards": true (a tree; since 2026-12-02 a plant too, which Forge's ground cover grows by the hundred:
"cards_atlas": 512 for one knee-high). The tree is pictured from six sides (every 60 degrees round its axis), straight on,
with no light of its own: its colour as painted, in its own shade where its branches close it in, cut out of nothing
(alpha), and the normals each picture is lit by. Each picture goes on a card through the tree's axis, facing where it was taken from; the three planes each
carry two cards, back to back, so a card is drawn from its front alone (Forge's "cardParts": cut out, one face) and
shows that side of the tree, lit as that side is. 12 triangles in place of thousands.

    <Name>_Cards_LOD<n>                    the six cards, in the FBX as the tree's last level (Forge's part "Cards")
    <Name>_Cards_BaseColor.png             the six pictures in one map (ATLAS px, 3 x 2), alpha where the tree isn't
    <Name>_Cards_Normal.png                their normals (OpenGL: X to the card's right, Y up, Z out of it)
    <Name>_Cards_MetallicSmoothness.png    as flat as the tree's own surface, so both take the light alike

The colour is bled into the empty texels round the tree (so a coarser mip doesn't mix the tree's edge with black),
and each picture keeps a margin, so its neighbour never shows on a card's edge.
"""
import math
import os

import bpy
import numpy as np
from mathutils import Vector

PART = "Cards"
VIEWS = 6
COLUMNS, ROWS = 3, 2
ATLAS = 1024
MARGIN = 0.03        # of the picture's height, left empty round the tree
SAMPLES = 32
BLEED = 24           # texels the colour is carried out from the tree's edge (in an atlas of ATLAS; fewer in a smaller)
ROUND = 0.7          # how much of a card's normal is the tree's shape as a whole, the rest its surface's own
LIFT = 0.4           # how far the whole's normal tips up from level (a cone's side)
SHADE = 0.85         # how much of the tree's own shade is painted into its cards' colour
REACH = 0.25         # how far that shade is looked for, as a share of the tree's half-width


def _emission(name, wire):
    """A material that shows what `wire` plugs into it, unlit."""
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    out, emission = tree.nodes.new("ShaderNodeOutputMaterial"), tree.nodes.new("ShaderNodeEmission")
    tree.links.new(emission.outputs["Emission"], out.inputs["Surface"])
    wire(tree, emission.inputs["Color"])
    return material


def _colour_material(image, reach):
    """The tree's colour as painted, darkened where its own branches close it in (SHADE of what an open sky would
    lose there, looked for REACH of the tree's width away): the full tree stands in its own shade in the game, and
    a card showing every needle in full light reads lighter than the tree it stands in for."""
    def wire(tree, colour):
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.image = image
        closed = tree.nodes.new("ShaderNodeAmbientOcclusion")
        closed.samples, closed.only_local = 16, True
        closed.inputs["Distance"].default_value = REACH * reach
        shaded = tree.nodes.new("ShaderNodeMix")
        shaded.data_type, shaded.blend_type = "RGBA", "MULTIPLY"
        shaded.inputs[0].default_value = SHADE                         # Factor
        tree.links.new(texture.outputs["Color"], shaded.inputs[6])    # A (colour)
        tree.links.new(closed.outputs["AO"], shaded.inputs[7])        # B (colour)
        tree.links.new(shaded.outputs[2], colour)                     # Result (colour)
    return _emission("card_colour", wire)


def _normal_material():
    """The normal a card is lit by, as the camera sees it (X right, Y up, Z toward it), as a colour: 0.5 + 0.5 n.
    Mostly the tree's shape as a whole (ROUND of it: out from its axis and a little up, as a cone's side faces), so a
    far tree is lit as one soft body, with the rest the surface's own normal (a face seen from behind turned to face
    the camera), which alone is a noise of branch tops and undersides too fine for a card."""
    def wire(tree, colour):
        def scaled(vector, by):
            node = tree.nodes.new("ShaderNodeVectorMath"); node.operation = "SCALE"
            tree.links.new(vector, node.inputs[0])
            if isinstance(by, float):
                node.inputs["Scale"].default_value = by
            else:
                tree.links.new(by, node.inputs["Scale"])
            return node.outputs[0]

        def combined(operation, a, b=None):
            node = tree.nodes.new("ShaderNodeVectorMath"); node.operation = operation
            tree.links.new(a, node.inputs[0])
            if isinstance(b, tuple):
                node.inputs[1].default_value = b
            elif b is not None:
                tree.links.new(b, node.inputs[1])
            return node.outputs[0]

        geometry = tree.nodes.new("ShaderNodeNewGeometry")
        facing = tree.nodes.new("ShaderNodeMath"); facing.operation = "MULTIPLY_ADD"     # 1 - 2 * backfacing
        tree.links.new(geometry.outputs["Backfacing"], facing.inputs[0])
        facing.inputs[1].default_value, facing.inputs[2].default_value = -2.0, 1.0
        own = scaled(geometry.outputs["Normal"], facing.outputs[0])
        outward = combined("NORMALIZE", combined("MULTIPLY", geometry.outputs["Position"], (1.0, 1.0, 0.0)))
        whole = combined("NORMALIZE", combined("ADD", outward, (0.0, 0.0, LIFT)))
        lit = combined("NORMALIZE", combined("ADD", scaled(own, 1.0 - ROUND), scaled(whole, ROUND)))
        seen = tree.nodes.new("ShaderNodeVectorTransform")
        seen.vector_type, seen.convert_from, seen.convert_to = "NORMAL", "WORLD", "CAMERA"
        tree.links.new(lit, seen.inputs[0])
        packed = tree.nodes.new("ShaderNodeVectorMath"); packed.operation = "MULTIPLY_ADD"
        tree.links.new(seen.outputs[0], packed.inputs[0])
        packed.inputs[1].default_value, packed.inputs[2].default_value = (0.5, 0.5, 0.5), (0.5, 0.5, 0.5)
        tree.links.new(packed.outputs[0], colour)
    return _emission("card_normal", wire)


def _read(path, width, height):
    image = bpy.data.images.load(path)
    pixels = np.empty(width * height * 4, np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)


def _bleed(values, filled, texels=BLEED):
    """Carries `values` out from the texels that are `filled` into those that aren't, `texels` far."""
    values, filled = values.copy(), filled.copy()
    for _ in range(texels):
        total, count = np.zeros_like(values), np.zeros(filled.shape, np.float32)
        for axis in (0, 1):
            for step in (-1, 1):
                near = np.roll(filled, step, axis)
                total += np.roll(values, step, axis) * near[..., None]
                count += near
        fresh = ~filled & (count > 0)
        values[fresh] = total[fresh] / count[fresh][..., None]
        filled |= fresh
    return values


def _save(array, path, colour):
    """An 8-bit PNG of `array` (rows bottom up, as Blender keeps them), written as it is: no colour management."""
    height, width = array.shape[:2]
    image = bpy.data.images.new(os.path.basename(path), width, height, alpha=True)
    image.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    image.alpha_mode = "STRAIGHT"
    image.pixels.foreach_set(np.ascontiguousarray(np.clip(array, 0.0, 1.0), np.float32).ravel())
    image.filepath_raw, image.file_format = path, "PNG"
    image.save()
    bpy.data.images.remove(image)


def _srgb(linear):
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1.0 / 2.4) - 0.055)


def bake(scene, tree, colour_image, title, level, out, smoothness, preview=None, size=ATLAS):
    """Pictures `tree` (an object standing on its pivot, its footprint centred on it, in metres) and makes its cards.

    Writes the three maps into `out` (`size` px square: model.json "cards_atlas", for a plant too small to want ATLAS)
    and, with `preview`, a picture of the colour map over grey to look at. Returns the
    cards (an object named for Forge, linked to `scene`, to export with the tree's other levels) and what was made.
    """
    co = np.empty(len(tree.data.vertices) * 3); tree.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    height = float(co[:, 2].max())
    ways = [Vector((math.sin(a), -math.cos(a), 0.0)) for a in (i * 2.0 * math.pi / VIEWS for i in range(VIEWS))]
    rights = [Vector((0, 0, 1)).cross(way) for way in ways]
    # One half-width for every card: the farthest the tree reaches to a side in any of the pictures.
    reach = float(max(np.abs(co @ np.array(right)).max() for right in rights))
    tile_w, tile_h = size // COLUMNS, size // ROWS
    frame_h = max(height, 2.0 * reach * tile_h / tile_w) / (1.0 - 2.0 * MARGIN)
    frame_w = frame_h * tile_w / tile_h
    foot = MARGIN * frame_h                      # the frame's lower edge lies this far under the pivot

    hidden = {o: o.hide_render for o in scene.objects}
    for o in scene.objects:
        o.hide_render = o is not tree
    camera = bpy.data.objects.new("card_camera", bpy.data.cameras.new("card_camera"))
    scene.collection.objects.link(camera)
    camera.data.type, camera.data.clip_start, camera.data.clip_end = "ORTHO", 0.1, 20.0 * max(height, reach) + 100.0
    camera.data.ortho_scale = max(frame_w, frame_h)
    render = scene.render
    kept = (scene.camera, render.engine, render.resolution_x, render.resolution_y, render.resolution_percentage,
            render.film_transparent, render.filepath, render.image_settings.file_format, render.image_settings.color_mode,
            render.image_settings.color_depth, scene.cycles.samples, scene.cycles.use_denoising)
    # Cycles: it alone finds how closed in a place is (the colour's shade) without lights or a world.
    scene.camera, render.engine = camera, "CYCLES"
    render.resolution_x, render.resolution_y, render.resolution_percentage = tile_w, tile_h, 100
    render.film_transparent = True
    render.image_settings.file_format, render.image_settings.color_mode, render.image_settings.color_depth = "OPEN_EXR", "RGBA", "32"
    scene.cycles.samples, scene.cycles.use_denoising = SAMPLES, False

    passes = {"colour": _colour_material(colour_image, reach), "normal": _normal_material()}
    atlas = {name: np.zeros((size, size, 4), np.float32) for name in passes}
    materials = list(tree.data.materials)
    scratch = os.path.join(out, "_card.exr")
    try:
        for name, material in passes.items():
            tree.data.materials.clear()
            tree.data.materials.append(material)
            for view, way in enumerate(ways):
                camera.location = Vector((0.0, 0.0, frame_h / 2.0 - foot)) + way * (10.0 * max(height, reach) + 50.0)
                camera.rotation_euler = (-way).to_track_quat("-Z", "Y").to_euler()
                render.filepath = scratch
                bpy.ops.render.render(write_still=True)
                column, row = view % COLUMNS, view // COLUMNS
                atlas[name][row * tile_h:(row + 1) * tile_h, column * tile_w:(column + 1) * tile_w] = _read(scratch, tile_w, tile_h)
    finally:
        tree.data.materials.clear()
        for material in materials:
            tree.data.materials.append(material)
        for material in passes.values():
            bpy.data.materials.remove(material)
        (scene.camera, render.engine, render.resolution_x, render.resolution_y, render.resolution_percentage,
         render.film_transparent, render.filepath, render.image_settings.file_format, render.image_settings.color_mode,
         render.image_settings.color_depth, scene.cycles.samples, scene.cycles.use_denoising) = kept
        bpy.data.objects.remove(camera, do_unlink=True)
        for o, was in hidden.items():
            o.hide_render = was
        if os.path.exists(scratch):
            os.remove(scratch)

    # The renders are scene-linear and premultiplied: the tree's own values where it covers a texel at all.
    alpha = np.clip(atlas["colour"][..., 3], 0.0, 1.0)
    covered = alpha > 1e-3
    safe = np.where(covered, alpha, 1.0)[..., None]
    plain = np.where(covered[..., None], atlas["colour"][..., :3] / safe, 0.0)
    bleed = max(BLEED * size // ATLAS, 4)
    colour = _srgb(_bleed(plain, covered, bleed))
    normal = np.where(covered[..., None], atlas["normal"][..., :3] / safe, 0.5) * 2.0 - 1.0
    # Blender's camera looks down its own -Z or the shader's +Z, by version: what faces the camera must come out +Z.
    if float(normal[..., 2][covered].mean()) < 0.0:
        normal[..., 2] *= -1.0
    normal[..., 2] = np.maximum(normal[..., 2], 0.05)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    flat = np.broadcast_to(np.array([0.0, 0.0, 1.0], np.float32), normal.shape)
    normal = _bleed(np.where(covered[..., None], normal, flat), covered, bleed) * 0.5 + 0.5

    stem = os.path.join(out, f"{title}_{PART}")
    _save(np.dstack([colour, alpha]), stem + "_BaseColor.png", colour=True)
    _save(np.dstack([normal, np.ones_like(alpha)]), stem + "_Normal.png", colour=False)
    surface = np.zeros((4, 4, 4), np.float32); surface[..., 3] = smoothness      # metal R (none), smoothness A
    _save(surface, stem + "_MetallicSmoothness.png", colour=False)
    if preview:
        _save(np.dstack([_srgb(plain) * alpha[..., None] + 0.22 * (1.0 - alpha[..., None]), np.ones_like(alpha)]), preview, colour=True)

    # The cards: one for each picture, through the axis, facing where the picture was taken from.
    verts, faces, uvs = [], [], []
    half_u, low_v, high_v = reach / frame_w, foot / frame_h, (foot + height) / frame_h
    for view, (way, right) in enumerate(zip(ways, rights)):
        column, row = view % COLUMNS, view // COLUMNS
        start = len(verts)
        for side, lift in ((-1, 0.0), (1, 0.0), (1, height), (-1, height)):
            verts.append(tuple(right * (side * reach) + Vector((0.0, 0.0, lift))))
            u = (column + 0.5 + side * half_u) * tile_w / size
            v = (row + (high_v if lift else low_v)) * tile_h / size
            uvs.append((u, v))
        faces.append((start, start + 1, start + 2, start + 3))
    mesh = bpy.data.meshes.new(f"{title}_{PART}_LOD{level}")
    mesh.from_pydata(verts, [], faces)
    layer = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        layer.data[loop.index].uv = uvs[loop.vertex_index]
    mesh.update()
    cards = bpy.data.objects.new(mesh.name, mesh)
    scene.collection.objects.link(cards)

    # The side of the tree to a picture's left faces left: the pictures' normals read the right way round.
    left = np.zeros_like(covered)
    for view in range(VIEWS):
        column, row = view % COLUMNS, view // COLUMNS
        left[row * tile_h:(row + 1) * tile_h, column * tile_w:column * tile_w + tile_w // 2] = True
    packed_x = normal[..., 0] * 2.0 - 1.0
    report = {"views": VIEWS, "atlas": size, "triangles": 2 * VIEWS, "size_m": [round(2.0 * reach, 2), round(height, 2)],
              "covered": round(float(covered.mean()), 3),
              "normal_x_left_right": [round(float(packed_x[covered & left].mean()), 3), round(float(packed_x[covered & ~left].mean()), 3)]}
    return cards, report
