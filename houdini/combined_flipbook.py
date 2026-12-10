"""One flipbook per shot, with every character in it at once.

The per-character flipbooks answer "is this character's cloth right?". They
cannot answer "does the shot read?", because when characters stand close
together the interesting failures -- one character's garment passing through
another's arm, two props occupying the same space -- only exist between them.

Each character is assembled the way the delivered work already splits it: the
extracted cache carries everything that was exported (body, accessories,
props), and the simulated cache carries the garments that were solved. So for
each character the extracted cache has the simulated meshes removed and the
simulated cache merged in its place.
Which meshes to remove is read from the simulation itself rather than named
here, so this needs no per-character configuration and no updating when a
character is added.

Nothing here writes to the delivered caches, and the scene is never saved.

**Judge this by its output, not by its exit code.** Once the OpenGL ROP has
run, a driver thread inside Houdini segfaults at an unpredictable moment, so
the process usually reports 139 for a render that finished perfectly -- the
frames are encoded and the file closed well before it happens. Exiting early
was tried and loses the race. The per-shot runner has the same crash and deals
with it the same way: look for the "OK" line and for the .mp4.

Usage (under hython):

    hython combined_flipbook.py --sequence SQ01 --shot 01 \\
        --sources D:/Production/SQ01/AlembicOut \\
        --sims D:/Production/SQ01/Sims \\
        --cameras D:/Production/SQ01/Camera \\
        --output D:/Production/SQ01/Flipbooks/Shots \\
        --ffmpeg ffmpeg
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import hou
except ImportError:  # pragma: no cover - only importable under hython
    hou = None

try:
    import flipbook_runner
except ImportError:  # pragma: no cover - imported as a package module
    from houdini import flipbook_runner


def log(message: str) -> None:
    print(message, flush=True)


def find_sims(shot: str, sim_dirs: list[Path],
              only: list[str] | None = None) -> dict[str, Path]:
    """``{character: simulated cache}`` for one shot.

    Several directories are searched, in the order given, and the first hit
    for a character wins. That ordering is what lets a polished cache stand
    in for the original wherever one exists, while a character that never
    needed polishing still renders from the cache it already had.
    """
    found: dict[str, Path] = {}
    pattern = re.compile(r"^(\w+?)_Shot%s_(\w+)\.abc$" % shot, re.IGNORECASE)
    for directory in sim_dirs:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.abc")):
            match = pattern.match(path.name)
            if not match or match.group(2) in found:
                continue
            if only and match.group(2) not in only:
                continue
            found[match.group(2)] = path
    return found


def find_source(shot: str, character: str, sources: Path) -> Path | None:
    """The extracted cache holding everything exported for this character."""
    matches = sorted(sources.rglob("*_Shot%s_%s_*F.abc" % (shot, character)))
    return matches[0] if matches else None


def mesh_paths(node) -> set[str]:
    """The ``path`` attribute values of whatever this SOP is holding."""
    geometry = node.geometry()
    attribute = (geometry.findPrimAttrib("path")
                 or geometry.findPrimAttrib("name")
                 or geometry.findPrimAttrib("abcPath"))
    if attribute is None:
        return set()
    return set(geometry.primStringAttribValues(attribute.name()))


def cloth_textures(characters: list[str], templates: Path,
                   cache: Path | None = None) -> dict[str, str]:
    """Each character's cloth texture, read from the template that shades it.

    The simulated caches carry a ``shop_materialpath`` pointing at a
    ``uvquickshade`` node inside the template that produced them, which
    resolves to nothing in any other scene -- which is why a combined render
    comes out grey. The texture behind that material is the portable part, so
    it is read here and reapplied.

    This loads each template in turn, so it has to finish before any of the
    combined scene is built -- and with many characters in a shot it is the
    slowest part of the job. The answer does not change between shots, so
    ``cache`` keeps it in a small JSON file and reads it back on later runs.
    """
    found: dict[str, str] = {}
    if cache is not None and cache.is_file():
        try:
            found = json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            log("  texture cache %s is unreadable; rebuilding" % cache.name)
            found = {}
        missing = [c for c in characters if c not in found]
        if not missing:
            log("  cloth textures read from %s" % cache.name)
            return found
        log("  texture cache is missing %s; rebuilding"
            % ", ".join(sorted(missing)))
        found = {}

    for character in characters:
        template = templates / ("%s.hip" % character)
        if not template.is_file():
            log("  %-14s no template; its cloth will render untextured"
                % character)
            continue
        hou.hipFile.load(template.as_posix(), suppress_save_prompt=True,
                         ignore_load_warnings=True)
        network = hou.node("/obj/alembic1")
        if network is None:
            continue
        for node in network.allSubChildren():
            if node.type().name() != "uvquickshade":
                continue
            parm = node.parm("texture")
            value = parm.eval() if parm is not None else ""
            if value:
                found[character] = value
                break
    hou.hipFile.clear(suppress_save_prompt=True)
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(found, indent=2, sort_keys=True),
                         encoding="utf-8")
        log("  cloth textures cached in %s" % cache.name)
    return found


def shader_for(texture: str, made: dict):
    """A principled shader for one texture, created once and shared."""
    if texture in made:
        return made[texture]
    materials = hou.node("/mat") or hou.node("/").createNode("matnet", "mat")
    shader = materials.createNode("principledshader::2.0",
                                  "cloth_%d" % (len(made) + 1))
    shader.parm("basecolor_useTexture").set(1)
    shader.parm("basecolor_texture").set(texture)
    # The flipbook is for reading shape and motion, so keep it matte rather
    # than adding speculars that hide the drape.
    for name, value in (("rough", 0.6), ("reflect", 0.05)):
        parm = shader.parm(name)
        if parm is not None:
            parm.set(value)
    made[texture] = shader
    return shader


def load(container, name: str, cache: Path):
    node = container.createNode("alembic", name)
    node.parm("fileName").set(cache.as_posix())
    return node


def build_character(container, character: str, source: Path, sim: Path,
                    texture: str = "", made: dict = None):
    """Body and props from the extraction, cloth from the simulation."""
    simulated = load(container, "%s_sim" % character, sim)
    cloth = mesh_paths(simulated)
    if not cloth:
        raise RuntimeError("%s: no path attribute on %s" % (character, sim.name))

    extracted = load(container, "%s_src" % character, source)
    without_cloth = container.createNode("blast", "%s_body" % character)
    without_cloth.setFirstInput(extracted)
    without_cloth.parm("group").set(
        " ".join("@path=%s" % value for value in sorted(cloth)))
    without_cloth.parm("grouptype").set(0)      # guess

    merged = container.createNode("merge", "%s_whole" % character)
    merged.setInput(0, without_cloth)
    merged.setInput(1, simulated)

    result = merged
    if texture:
        shaded = container.createNode("material", "%s_shade" % character)
        shaded.setFirstInput(merged)
        shaded.parm("num_materials").set(1)
        shaded.parm("group1").set(
            " ".join("@path=%s" % value for value in sorted(cloth)))
        shaded.parm("shop_materialpath1").set(
            shader_for(texture, made).path())
        result = shaded

    kept = len(mesh_paths(without_cloth))
    log("  %-14s %d cloth mesh(es) simulated, %d other mesh(es) kept%s"
        % (character, len(cloth), kept,
           "" if texture else "   (untextured)"))
    return result


def build_ensemble(shot: str, sources: Path, sim_dirs: list[Path],
                   templates: Path | None, cache: Path | None,
                   only: list[str] | None = None):
    sims = find_sims(shot, sim_dirs, only)
    if not sims:
        raise RuntimeError("No simulated caches found for shot %s" % shot)

    textures = (cloth_textures(sorted(sims), templates, cache)
                if templates else {})

    container = hou.node("/obj").createNode("geo", "ensemble_shot%s" % shot)
    for child in container.children():
        child.destroy()

    log("Shot %s: %d character(s)" % (shot, len(sims)))
    parts, made = [], {}
    for character in sorted(sims):
        source = find_source(shot, character, sources)
        if source is None:
            log("  %-14s no extracted cache; skipped" % character)
            continue
        parts.append(build_character(container, character, source,
                                     sims[character],
                                     textures.get(character, ""), made))

    if not parts:
        raise RuntimeError("Nothing to render for shot %s" % shot)

    everyone = container.createNode("merge", "everyone")
    for index, part in enumerate(parts):
        everyone.setInput(index, part)
    everyone.setDisplayFlag(True)
    everyone.setRenderFlag(True)
    container.layoutChildren()
    return everyone, len(parts)


def end_frame_for(shot: str, sources: Path) -> int:
    """The shot's last frame, from the ``##F`` token the caches carry."""
    frames = set()
    for path in sources.rglob("*_Shot%s_*F.abc" % shot):
        match = re.search(r"_(\d+)F\.abc$", path.name)
        if match:
            frames.add(int(match.group(1)))
    if not frames:
        raise RuntimeError("No extracted caches for shot %s" % shot)
    if len(frames) > 1:
        log("  [WARNING] caches disagree on the end frame: %s; using %d"
            % (sorted(frames), max(frames)))
    return max(frames)


def run(args) -> int:
    if hou is None:
        log("ERROR: 'hou' not found. Run this script with hython.")
        return 2

    sources = Path(args.sources)
    sim_dirs = [Path(p) for p in args.sims]
    end_frame = end_frame_for(args.shot, sources)

    templates = Path(args.templates) if args.templates else None
    cache = Path(args.texture_cache) if args.texture_cache else None
    everyone, count = build_ensemble(args.shot, sources, sim_dirs,
                                     templates, cache, args.character)

    camera_file = Path(args.cameras) / ("%s_Shot%s_Camera.fbx"
                                        % (args.sequence, args.shot))
    if not camera_file.is_file():
        wanted = camera_file.name.lower()
        matches = [p for p in Path(args.cameras).iterdir()
                   if p.is_file() and p.name.lower() == wanted]
        if not matches:
            raise RuntimeError("No camera named %s" % camera_file.name)
        camera_file = matches[0]
    camera = flipbook_runner.import_camera(camera_file)
    log("  Camera: %s" % camera.path())

    output = Path(args.output)
    if output.suffix.lower() != ".mp4":
        output = output / ("%s_Shot%s_AllCharacters.mp4"
                           % (args.sequence, args.shot))

    flipbook_runner.flipbook(
        camera, args.first_frame, end_frame, output, args.fps, args.ffmpeg,
        args.keep_frames, args.look, args.width, args.height,
        subject=everyone)
    log("  OK  %d character(s) -> %s" % (count, output))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shot", required=True, help="Shot number, e.g. 01")
    parser.add_argument("--sequence", required=True,
                        help="Sequence prefix of the cache names, e.g. SQ01.")
    parser.add_argument("--sources", required=True,
                        help="Root of the extracted Alembics")
    parser.add_argument("--sims", nargs="+", required=True,
                        help="One or more folders of simulated Alembics")
    parser.add_argument("--character", nargs="*", default=None,
                        help="Limit to these characters. With one name this "
                             "renders that character alone, which is how a "
                             "per-character clip is rebuilt from a cache "
                             "without simulating it again.")
    parser.add_argument("--cameras", required=True)
    parser.add_argument("--templates", default=None,
                        help="Folder of Character.hip files. Used only to read "
                             "each character's cloth texture, so the combined "
                             "render shades the same way the single-character "
                             "ones do.")
    parser.add_argument("--output", required=True,
                        help="An .mp4 path, or a folder to name one in")
    parser.add_argument("--texture-cache", default=None,
                        help="JSON file holding the character-to-texture map. "
                             "Written on the first run and read on later ones, "
                             "so a whole sequence does not reopen every "
                             "template for every shot.")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--look", default="bright",
                        choices=("none", "studio", "dark", "bright"))
    parser.add_argument("--width", type=int, default=0)
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--first-frame", type=int, default=1)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--keep-frames", action="store_true")
    return parser


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
