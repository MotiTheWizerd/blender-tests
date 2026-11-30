"""How a plant moves in the wind, painted into its vertices for Forge's foliage shader (unity-game-test
Shaders/ForgeWind.hlsl, which reads the same two units).

model.json "wind": {"bend": metres, "flutter": metres}: how far the top leans and how far the tips of its branches
(fronds, twigs) bob, in a fresh breeze (Forge's reference wind, 6 m/s; a lighter wind moves it less, a gust more).
Each vertex carries its own share of both, as a colour (the attribute "Wind", linear, exported as it is):

    R   the lean: `bend` at the top, by the square of the height (a trunk is stiff low down), in BEND_UNIT metres
    G   the bob: `flutter` at the tips, by how far out from the trunk's axis it is, none at the foot (roots and the
        trunk's flare don't move), in FLUTTER_UNIT metres
    B   unused (0); A 1

Every level of a model is painted with the same height and reach (the full mesh's), so a level changing in the
distance doesn't change how it moves.
"""
import numpy as np

ATTRIBUTE = "Wind"
BEND_UNIT = 1.0      # metres of lean a full R stands for
FLUTTER_UNIT = 0.5   # metres of bob a full G stands for
FOOT, LOOSE = 0.03, 0.15   # shares of the height: no bob below the first, the whole of it above the second


def shape_of(mesh, axis=None):
    """What `paint` measures a model by: its height, the axis it stands on (x, y) and how far out it reaches from it.
    The axis is `axis` (a tree's trunk), else the middle of what stands in its lowest 6%."""
    co = np.empty(len(mesh.vertices) * 3); mesh.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    height = float(co[:, 2].max())
    if axis is None:
        foot = co[co[:, 2] < 0.06 * height]
        axis = foot[:, :2].mean(0) if len(foot) else np.zeros(2)
    axis = np.asarray(axis, float)
    return {"height": height, "axis": axis, "reach": float(np.linalg.norm(co[:, :2] - axis, axis=1).max())}


def paint(mesh, wind, shape):
    """Paints `mesh` (standing on its pivot, in metres) with model.json's `wind`, measured by `shape` (shape_of the
    full mesh). Returns the most lean and bob it painted, in metres."""
    bend, flutter = float(wind.get("bend", 0.0)), float(wind.get("flutter", 0.0))
    if bend > BEND_UNIT or flutter > FLUTTER_UNIT:
        raise ValueError(f'"wind": a bend over {BEND_UNIT} m or a flutter over {FLUTTER_UNIT} m does not fit the colour')
    co = np.empty(len(mesh.vertices) * 3); mesh.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    up = np.clip(co[:, 2] / max(shape["height"], 1e-6), 0.0, 1.0)
    out = np.clip(np.linalg.norm(co[:, :2] - shape["axis"], axis=1) / max(shape["reach"], 1e-6), 0.0, 1.0)
    loose = np.clip((up - FOOT) / (LOOSE - FOOT), 0.0, 1.0)
    loose = loose * loose * (3.0 - 2.0 * loose)
    colour = np.zeros((len(co), 4), np.float32)
    colour[:, 0] = bend * up ** 2 / BEND_UNIT
    colour[:, 1] = flutter * out ** 1.5 * loose / FLUTTER_UNIT
    colour[:, 3] = 1.0
    for old in list(mesh.color_attributes):
        mesh.color_attributes.remove(old)
    attribute = mesh.color_attributes.new(ATTRIBUTE, "FLOAT_COLOR", "CORNER")
    corners = np.empty(len(mesh.loops), np.int32); mesh.loops.foreach_get("vertex_index", corners)
    attribute.data.foreach_set("color", colour[corners].ravel())
    mesh.color_attributes.active_color = attribute
    mesh.color_attributes.render_color_index = 0
    return {"bend_m": round(float(colour[:, 0].max()) * BEND_UNIT, 3), "flutter_m": round(float(colour[:, 1].max()) * FLUTTER_UNIT, 3)}
