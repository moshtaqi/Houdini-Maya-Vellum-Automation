"""A review look for flipbooks: lights, backdrop and ground, built per shot.

Everything here is built relative to the camera or derived from the subject's
bounding box, never placed at fixed world coordinates. That matters: characters
in this show sit hundreds of units apart between shots and their feet are not
even at a constant height, so a rig positioned for one shot would be pointing
at empty ground in the next. Built this way there is nothing to adjust per
shot.

The tradeoff is that this is a *review* look, not a lighting check. It shows
silhouette, fold motion and ground contact. It says nothing about how the shot
is actually lit.

Run under hython.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import hou


# Key/fill/rim as rotations relative to the camera, so the character is lit
# consistently from the viewer's point of view in every shot.
LIGHT_RIG = (
    #  name,   rotation (deg),        intensity, shadows
    ("key",   (-35.0,  35.0, 0.0),    1.15,      True),
    ("fill",  (-10.0, -50.0, 0.0),    0.35,      False),
    ("rim",   ( 20.0, 165.0, 0.0),    0.85,      False),
)

STYLES = {
    # backdrop grey, ground grey, checker grey, environment intensity
    "studio": (0.20, 0.26, 0.22, 0.32),
    "dark":   (0.06, 0.10, 0.08, 0.18),
    "bright": (0.42, 0.50, 0.45, 0.55),
}


def _obj() -> "hou.Node":
    return hou.node("/obj")


# Nodes this module created, so a rebuild removes its own work and nothing
# else. Matching on a name prefix instead would delete a node in someone's
# template that happened to be called review_something.
_CREATED: list = []


def _remember(node: "hou.Node") -> "hou.Node":
    _CREATED.append(node)
    return node


def clear_review_nodes() -> None:
    """Remove only what a previous call to :func:`apply` created."""
    while _CREATED:
        node = _CREATED.pop()
        try:
            node.destroy()
        except (hou.ObjectWasDeleted, hou.OperationFailed):
            pass


def subject_bounds(subject: "hou.Node", start: int, end: int,
                   samples: int = 5) -> "hou.BoundingBox":
    """Bounding box of the subject across the shot, not just one pose."""
    box = hou.BoundingBox()
    frames = {start, end}
    if samples > 2 and end > start:
        step = (end - start) / float(samples - 1)
        frames.update(int(round(start + step * i)) for i in range(samples))
    first = True
    for frame in sorted(frames):
        hou.setFrame(frame)
        try:
            geo = subject.geometry()
        except hou.Error:
            continue
        if geo is None:
            continue
        current = geo.boundingBox()
        if first:
            box = current
            first = False
        else:
            box.enlargeToContain(current)
    return box


def build_lights(camera: "hou.Node", environment: float) -> list:
    """A camera-relative three-point rig plus ambient fill.

    Distant lights carry direction only, so parenting them to the camera gives
    the same relative lighting in every shot with no position to maintain.
    """
    # Object parenting works through inputs, which requires both nodes to live
    # in the same network -- and the imported camera sits inside its FBX subnet.
    net = camera.parent()
    made = []
    env = _remember(net.createNode("envlight", "review_env"))
    env.parm("light_intensity").set(environment)
    made.append(env)

    for name, rotation, intensity, shadows in LIGHT_RIG:
        light = _remember(net.createNode("hlight", f"review_{name}"))
        # Input 0 on an object is its parent transform.
        light.setInput(0, camera)
        light.parm("light_type").set("distant")
        light.parmTuple("r").set(rotation)
        light.parm("light_intensity").set(intensity)
        shadow_parm = light.parm("shadow_type")
        if shadow_parm is not None:
            shadow_parm.set("depthmap" if shadows else "off")
        made.append(light)
    return made


def build_backdrop(camera: "hou.Node", box: "hou.BoundingBox",
                   grey: float) -> "hou.Node":
    """A card parented to the camera, always filling frame behind the subject."""
    centre = box.center()
    cam_pos = camera.worldTransform().extractTranslates()
    to_subject = (hou.Vector3(centre) - hou.Vector3(cam_pos)).length()
    # Well behind the subject rather than just behind it. Sitting close puts the
    # card inside the key light's shadow map range, which paints a second, ghost
    # copy of the character onto the backdrop.
    distance = max(to_subject * 2.5, to_subject + box.sizevec().length() * 8.0, 10.0)

    # Size the card to more than cover the frustum at that distance.
    focal = camera.parm("focal").eval() if camera.parm("focal") else 50.0
    aperture = camera.parm("aperture").eval() if camera.parm("aperture") else 41.4
    resx = camera.parm("resx").eval() if camera.parm("resx") else 1920
    resy = camera.parm("resy").eval() if camera.parm("resy") else 1080
    half_fov = math.atan((aperture * 0.5) / max(focal, 0.001))
    width = 2.0 * distance * math.tan(half_fov) * 1.6
    height = width * (float(resy) / max(float(resx), 1.0)) * 1.6

    geo = _remember(camera.parent().createNode("geo", "review_backdrop"))
    geo.setInput(0, camera)
    geo.parmTuple("t").set((0.0, 0.0, -distance))

    grid = geo.createNode("grid")
    grid.parm("orient").set("xy")
    grid.parmTuple("size").set((width, height))
    grid.parm("rows").set(2)
    grid.parm("cols").set(2)

    colour = geo.createNode("color")
    colour.setInput(0, grid)
    colour.parmTuple("color").set((grey, grey, grey * 1.04))
    colour.setDisplayFlag(True)
    colour.setRenderFlag(True)
    geo.layoutChildren()
    return geo


def build_ground(box: "hou.BoundingBox", grey: float, checker_grey: float,
                 camera: "hou.Node" = None) -> "hou.Node":
    """A checkered floor at the subject's lowest point.

    Placed from the bounding box rather than at y=0, because the feet in this
    show are not at a constant height between characters. Sized from the
    camera distance as well as the subject, so a wide shot does not show the
    floor running out mid-frame.
    """
    centre = box.center()
    size = max(box.sizevec().length(), 1.0)
    extent = size * 14.0
    if camera is not None:
        cam_pos = camera.worldTransform().extractTranslates()
        distance = (hou.Vector3(centre) - hou.Vector3(cam_pos)).length()
        extent = max(extent, distance * 2.5)

    # Cells stay roughly character-sized whatever the floor's extent, so the
    # checker reads as motion reference rather than as abstract stripes.
    cell_size = max(size * 0.5, 0.001)
    cells = int(min(max(round(extent / cell_size), 20), 160))
    cells += cells % 2  # even, so the pattern alternates cleanly

    geo = _remember(_obj().createNode("geo", "review_ground"))
    grid = geo.createNode("grid")
    grid.parm("orient").set("zx")
    grid.parmTuple("size").set((extent, extent))
    # rows/cols count points, so this yields exactly cells x cells primitives.
    grid.parm("rows").set(cells + 1)
    grid.parm("cols").set(cells + 1)

    transform = geo.createNode("xform")
    transform.setInput(0, grid)
    # A hair below the lowest point so shoes never z-fight with the floor.
    transform.parmTuple("t").set((centre[0], box.minvec()[1] - size * 0.005, centre[2]))

    # A checker gives motion reference: on a plain floor a sliding foot is
    # invisible. Coloured per primitive so each cell reads flat.
    wrangle = geo.createNode("attribwrangle", "checker")
    wrangle.setInput(0, transform)
    wrangle.parm("class").set(1)
    wrangle.parm("snippet").set(
        "int row = @primnum / {cells};\n"
        "int col = @primnum % {cells};\n"
        "@Cd = ((row + col) % 2 == 0) ? {a} : {b};".format(
            cells=cells, a=grey, b=checker_grey)
    )
    wrangle.setDisplayFlag(True)
    wrangle.setRenderFlag(True)
    geo.layoutChildren()
    return geo


# Optional per-character review colours, kept out of the code because they are
# production data. The local file is not committed; see
# review_colours.example.json for the format.
REVIEW_COLOURS_FILE = Path(__file__).with_name("review_colours.json")


def load_colour_rules(path: Path = REVIEW_COLOURS_FILE) -> dict:
    """Read the review colour rules, or return none when there is no file."""
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def colour_snippet(colours: dict) -> str:
    """Build the VEX that paints each garment path prefix a flat colour."""
    branches = []
    for prefix, rgb in colours.items():
        r, g, b = (float(c) for c in rgb)
        branches.append(
            f'if (startswith(s@path, "{prefix}")) {{\n'
            f"    v@Cd = set({r}, {g}, {b});\n"
            f'    s@shop_materialpath = "";\n'
            "}"
        )
    return "\n".join(branches) + "\n"


def garment_colours(subject: "hou.Node", rules: dict | None = None) -> None:
    """Apply review-only garment colours for templates that have a rule.

    A rule is keyed by the template's file name (lower case, no extension) and
    only applies when the loaded Alembic's name contains ``source_contains``.
    Every coloured garment must be present, so a wrong cache fails loudly
    instead of rendering uncoloured.
    """
    rules = load_colour_rules() if rules is None else rules
    template = hou.hipFile.name().replace("\\", "/").split("/")[-1].lower()
    rule = rules.get(template.rsplit(".", 1)[0])
    if not rule:
        return
    source = hou.node("/obj/alembic1/alembic1")
    needle = rule.get("source_contains", "").lower()
    if source is None or needle not in source.parm("fileName").eval().lower():
        return
    geo = subject.geometry()
    if geo.findPrimAttrib("path") is None:
        raise RuntimeError(f"{template} review colour: missing primitive path attribute")
    paths = set(geo.primStringAttribValues("path"))
    colours = rule["colours"]
    for prefix in colours:
        if not any(prefix in p for p in paths):
            raise RuntimeError(f"{template} review colour: missing {prefix}")
    colour = _remember(subject.parent().createNode("attribwrangle", "review_garment_colours"))
    colour.setInput(0, subject)
    colour.parm("class").set(1)
    colour.parm("snippet").set(colour_snippet(colours))
    colour.setDisplayFlag(True)
    colour.setRenderFlag(True)
    colour.geometry()  # Compile and cook before starting the render.


def apply(camera: "hou.Node", subject: "hou.Node", start: int, end: int,
          style: str = "studio") -> dict:
    """Build the whole review look and report what it decided."""
    if style not in STYLES:
        raise ValueError(f"Unknown style {style!r}; expected one of {sorted(STYLES)}")
    backdrop_grey, ground_grey, checker_grey, environment = STYLES[style]

    clear_review_nodes()
    garment_colours(subject)
    box = subject_bounds(subject, start, end)
    build_lights(camera, environment)
    build_backdrop(camera, box, backdrop_grey)
    build_ground(box, ground_grey, checker_grey, camera)

    return {
        "style": style,
        "bbox_min": tuple(round(v, 2) for v in box.minvec()),
        "bbox_max": tuple(round(v, 2) for v in box.maxvec()),
        "ground_y": round(box.minvec()[1], 2),
    }
