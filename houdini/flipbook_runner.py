"""Simulate one shot and render a camera flipbook for it.

This handles a single Alembic per invocation, on purpose. Houdini's OpenGL ROP
segfaults on the second render inside one process, so the batch driver spawns a
fresh hython for every shot rather than looping in here.

What it does, in the order a person would do it by hand:

1. Load the character's HIP template.
2. Drop any camera subnets the template was saved with, then import this shot's
   camera FBX so exactly one camera is present.
3. Point ``/obj/alembic1/alembic1`` at the extracted Alembic and set the
   playbar to the simulation range, which is what drives the Vellum cache --
   ``vellumio1``'s frame parameters are ``$FSTART``/``$FEND`` expressions.
4. Cache the Vellum solve, then execute the final Alembic ROP.
5. Turn on the display flag of the ``FlipBook`` null, render through the shot
   camera with an OpenGL ROP, and encode the frames to H.264.

A true viewport flipbook needs a GUI session. The OpenGL ROP is the headless
equivalent: same shaded-viewport image through the same camera, minus the
viewport HUD and any interactive display options.

Run with hython.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import hou
except ImportError:  # pragma: no cover - only importable under hython
    hou = None

try:  # hython runs this as a script, with its folder on sys.path
    import review_look
except ImportError:  # pragma: no cover - imported as houdini.flipbook_runner instead
    try:
        from . import review_look
    except ImportError:
        review_look = None

try:  # hython runs this as a script, with its folder on sys.path
    import template_state
except ImportError:  # pragma: no cover - imported as houdini.flipbook_runner instead
    try:
        from . import template_state
    except ImportError:
        template_state = None


def log(message: str) -> None:
    print(message, flush=True)


def parse_abc_name(name: str):
    """``SQ13_Shot01_Player01_24F.abc`` -> ``("SQ13", "Shot01", "Player01", 24)``."""
    stem = Path(name).stem
    match = re.match(r"^([^_]+)_([^_]+)_(.+?)_(\d+)F$", stem, re.IGNORECASE)
    if not match:
        return None
    return match.group(1), match.group(2), match.group(3), int(match.group(4))


def require_node(path: str):
    node = hou.node(path)
    if node is None:
        raise RuntimeError(f"Node '{path}' not found.")
    return node


def require_parm(node, name: str):
    parm = node.parm(name)
    if parm is None:
        raise RuntimeError(f"Parameter '{name}' not found on {node.path()}.")
    return parm


def camera_subnets():
    """Object-level subnets that contain a camera -- how an FBX import lands."""
    found = []
    for child in hou.node("/obj").children():
        if child.type().name() != "subnet":
            continue
        if any(c.type().name() in ("cam", "stereocam") for c in child.children()):
            found.append(child)
    return found


def drop_existing_cameras() -> None:
    """Remove cameras the template was saved with.

    Templates in this show carry leftovers from whichever shot was open when
    they were last saved, and a stale camera is easy to render through by
    mistake.
    """
    for subnet in camera_subnets():
        log(f"  Removing camera left in the template: {subnet.path()}")
        subnet.destroy()
    for node in hou.node("/obj").children():
        if node.type().name() in ("cam", "stereocam"):
            log(f"  Removing camera left in the template: {node.path()}")
            node.destroy()


def import_camera(fbx_path: Path):
    """Import the shot camera and return its camera node."""
    before = {n.path() for n in hou.node("/obj").children()}
    result = hou.hipFile.importFBX(
        str(fbx_path),
        suppress_save_prompt=True,
        import_cameras=True,
        import_joints_and_skin=False,
        import_geometry=False,
        import_lights=False,
        import_animation=True,
        import_materials=False,
    )
    del result
    new = [n for n in hou.node("/obj").children() if n.path() not in before]
    cameras = []
    for node in new:
        if node.type().name() in ("cam", "stereocam"):
            cameras.append(node)
        cameras.extend(
            c for c in node.allSubChildren()
            if c.type().name() in ("cam", "stereocam")
        )
    if not cameras:
        raise RuntimeError(f"No camera found after importing {fbx_path.name}")
    if len(cameras) > 1:
        log(f"  [WARNING] {len(cameras)} cameras in the FBX; using {cameras[0].name()}")

    # importFBX names the subnet after the whole path, which gives something
    # like Z__AutomationTest_SQ13_Camera_SQ13_Shot01_Camera_fbx. Rename it to
    # match what importing the file by hand produces.
    for node in new:
        if node.type().name() == "subnet":
            try:
                node.setName(f"{fbx_path.stem}_fbx", unique_name=True)
            except hou.OperationFailed:
                pass
            break
    return cameras[0]


def simulate(abc_path: Path, sim_output: Path, seq: str, shot: str,
             character: str, start_frame: int, end_frame: int,
             template_bypass: dict | None = None) -> Path:
    """Cache the Vellum solve and write the simulated Alembic."""
    alembic = require_node("/obj/alembic1/alembic1")
    require_parm(alembic, "fileName").set(abc_path.as_posix())

    # vellumio1's f1/f2 are $FSTART/$FEND, so the playbar is what actually sets
    # the cached range. The pre-roll before frame 1 is what settles the cloth.
    hou.playbar.setFrameRange(start_frame, end_frame)
    hou.playbar.setPlaybackRange(start_frame, end_frame)
    hou.setFrame(start_frame)

    vellum = hou.node("/obj/alembic1/vellumio1")
    if vellum is not None:
        basename = vellum.parm("basename")
        if basename is not None:
            # Templates ship with whatever character was last cached, so every
            # shot would otherwise share one cache name and overwrite it.
            basename.set(f"{seq}_{shot}_{character}.vellumio1")
        cachename = vellum.parm("cachename")
        if cachename is not None:
            log(f"  Vellum cache: {cachename.eval()}")
        execute = vellum.parm("execute")
        if execute is None:
            raise RuntimeError("vellumio1 has no 'execute' (Save to Disk) button.")
        log(f"  Caching Vellum, frames {start_frame} to {end_frame}...")
        execute.pressButton()
        log("  Cache complete.")
    else:
        log("  [WARNING] /obj/alembic1/vellumio1 not found; skipping cache.")

    blendshapes = hou.node("/obj/alembic1/blendshapes1")
    if blendshapes is not None:
        # Toggling forces the node to recook, but the template's own setting
        # has to come back. Some characters ship this node deliberately
        # bypassed; leaving it enabled silently thickens the delivered cloth,
        # and the flipbook is far enough away that it still looks right.
        was_bypassed = blendshapes.isBypassed()
        blendshapes.bypass(not was_bypassed)
        blendshapes.bypass(was_bypassed)
        log("  blendshapes1 refreshed (bypassed=%s, as the template has it)"
            % was_bypassed)

    # Nothing the runner touches should have moved a node's bypass flag
    # except the refresh above, which puts its own back. Checked before the
    # export, so a disturbed template fails loudly instead of shipping.
    if template_state is not None and template_bypass:
        template_state.assert_restored(template_bypass)
        log("  Template state verified against the file as loaded.")

    sim_output.mkdir(parents=True, exist_ok=True)
    out_path = sim_output / f"{seq}_{shot}_{character}.abc"
    rop = require_node("/obj/alembic1/rop_alembic1")
    require_parm(rop, "filename").set(out_path.as_posix())
    # f1/f2 are left as the template author set them (f1 is a deliberate 0, f2
    # is $FEND). Overwriting f1 with the pre-roll start would put 50 frames of
    # settling into the delivered cache.
    log(f"  Exporting simulated Alembic to {out_path}...")
    require_parm(rop, "execute").pressButton()
    log("  Export complete.")
    return out_path


def resolve_subject():
    """The node the flipbook should show, and how it was chosen.

    Only the newer templates carry a FlipBook null. Where one exists it is the
    author's explicit statement of what a flipbook should contain -- on the
    Player rigs it merges the simulated cloth with the collision body, so the
    character is whole. Several of those templates are nonetheless saved with
    the display flag on a working node instead, which is why the null is
    preferred over whatever happens to be displayed.

    Older templates have no such null. There the current display node is the
    honest fallback: it is exactly what a viewport flipbook would show today.
    """
    book = hou.node("/obj/alembic1/FlipBook")
    if book is not None:
        return book, "FlipBook null"

    geo = hou.node("/obj/alembic1")
    if geo is None:
        raise RuntimeError("Node '/obj/alembic1' not found.")
    display = geo.displayNode()
    if display is None:
        raise RuntimeError("/obj/alembic1 has no FlipBook null and nothing displayed.")
    return display, "template's display node (no FlipBook null present)"


def flipbook(camera, first_frame: int, end_frame: int, mp4_path: Path,
             fps: int, ffmpeg: str, keep_frames: bool,
             look: str = "none", width: int = 0, height: int = 0,
             subject=None) -> Path:
    """Render the subject through the camera and encode it to H.264.

    ``subject`` overrides the usual search of the template for its FlipBook
    node, so a caller that has assembled its own geometry -- every character
    in a shot together, say -- can render it through this same path instead
    of repeating the ROP settings and the ffmpeg call.
    """
    if subject is not None:
        book, how = subject, "supplied by the caller"
    else:
        book, how = resolve_subject()
    # This is the visibility flag: it is what the viewport, and therefore the
    # OpenGL ROP, actually draws.
    book.setDisplayFlag(True)
    if hasattr(book, "setRenderFlag"):
        book.setRenderFlag(True)
    log(f"  Rendering {book.path()} -- {how}")

    if look != "none":
        if review_look is None:
            raise RuntimeError("review_look module not importable; cannot apply a look.")
        # Built only now, after the simulation has been cached and the final
        # Alembic written, so nothing here can reach the delivered result. The
        # scene is never saved, so the template on disk stays untouched.
        info = review_look.apply(camera, book, first_frame, end_frame, look)
        log(f"  Review look '{look}': ground at y={info['ground_y']}")

    frames_dir = Path(tempfile.mkdtemp(prefix="flipbook_"))
    pattern = (frames_dir / "frame.$F4.jpg").as_posix()

    rop = hou.node("/out").createNode("opengl", "flipbook_render")
    try:
        rop.parm("camera").set(camera.path())
        rop.parm("trange").set(1)
        rop.parmTuple("f").set((first_frame, end_frame, 1))
        rop.parm("picture").set(pattern)
        settings = [("aamode", 1), ("usehdr", 0)]
        if look != "none":
            # Shadows and higher-quality lighting only matter once there are
            # lights to cast them.
            settings += [("shadows", 1), ("hqlighting", 1), ("shadowquality", 3)]
        if width and height:
            settings += [("tres", 1), ("res1", width), ("res2", height)]
        for name, value in settings:
            parm = rop.parm(name)
            if parm is not None:
                try:
                    parm.set(value)
                except hou.Error:
                    log(f"  [WARNING] could not set OpenGL ROP parm {name}")
        log(f"  Rendering flipbook through {camera.path()}, "
            f"frames {first_frame} to {end_frame}...")
        rop.render(verbose=False)
    finally:
        try:
            rop.destroy()
        except hou.Error:
            pass

    frames = sorted(frames_dir.glob("frame.*.jpg"))
    if not frames:
        raise RuntimeError("The OpenGL ROP produced no frames.")
    log(f"  Rendered {len(frames)} frames.")

    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-y",
        "-framerate", str(fps),
        "-start_number", str(first_frame),
        "-i", (frames_dir / "frame.%04d.jpg").as_posix(),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "18",
        "-movflags", "+faststart",
        mp4_path.as_posix(),
    ]
    log(f"  Encoding {mp4_path.name} at {fps} fps...")
    completed = subprocess.run(command, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
    if completed.returncode != 0:
        tail = "\n".join(completed.stdout.splitlines()[-8:])
        raise RuntimeError(f"ffmpeg failed ({completed.returncode}):\n{tail}")

    if not keep_frames:
        shutil.rmtree(frames_dir, ignore_errors=True)
    else:
        log(f"  Frames kept in {frames_dir}")
    return mp4_path


def run(args: argparse.Namespace) -> int:
    if hou is None:
        log("ERROR: 'hou' not found. Run this script with hython.")
        return 2

    abc_path = Path(args.abc).expanduser().resolve()
    template = Path(args.template).expanduser().resolve()
    camera_fbx = Path(args.camera).expanduser().resolve()
    for label, path in (("Alembic", abc_path), ("Template", template),
                        ("Camera", camera_fbx)):
        if not path.is_file():
            log(f"ERROR: {label} not found: {path}")
            return 2

    # Checked before any Houdini work: discovering a bad encoder path after a
    # multi-minute solve and a full render wastes the expensive part.
    resolved = shutil.which(args.ffmpeg) or (
        str(Path(args.ffmpeg)) if Path(args.ffmpeg).is_file() else None)
    if resolved is None:
        log(f"ERROR: no usable ffmpeg at {args.ffmpeg!r}. "
            "Pass --ffmpeg with a path to an ffmpeg that has libx264.")
        return 2
    args.ffmpeg = resolved

    parsed = parse_abc_name(abc_path.name)
    if not parsed:
        log(f"ERROR: could not read sequence/shot/character/frame from {abc_path.name}")
        return 2
    seq, shot, character, end_frame = parsed
    log(f"{seq} {shot} {character}, end frame {end_frame}")

    log(f"  Loading template {template.name}...")
    try:
        hou.hipFile.load(str(template), suppress_save_prompt=True,
                         ignore_load_warnings=True)
    except hou.LoadWarning as warning:
        log(f"  [WARNING] Template loaded with warnings: {warning}")

    # Snapshot before anything is touched, so the comparison covers the
    # camera import as well as the simulation.
    template_bypass = template_state.bypass_snapshot() if template_state else {}

    drop_existing_cameras()
    camera = import_camera(camera_fbx)
    log(f"  Camera: {camera.path()}")

    simulate(abc_path, Path(args.sim_output).expanduser().resolve(),
             seq, shot, character, args.start_frame, end_frame,
             template_bypass)

    mp4 = Path(args.flipbook_output).expanduser().resolve() / \
        f"{seq}_{shot}_{character}.mp4"
    flipbook(camera, args.first_frame, end_frame, mp4,
             args.fps, args.ffmpeg, args.keep_frames,
             args.look, args.width, args.height)
    log(f"  Flipbook: {mp4}")
    log("OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Simulate one shot and render its camera flipbook to MP4")
    parser.add_argument("--abc", required=True, help="Extracted Alembic for this shot")
    parser.add_argument("--template", required=True, help="Character HIP template")
    parser.add_argument("--camera", required=True, help="Shot camera FBX")
    parser.add_argument("--sim-output", required=True, help="Folder for the simulated .abc")
    parser.add_argument("--flipbook-output", required=True, help="Folder for the .mp4")
    parser.add_argument("--start-frame", type=int, default=-50,
                        help="Simulation start, i.e. the pre-roll (default: -50)")
    parser.add_argument("--first-frame", type=int, default=1,
                        help="First frame in the flipbook (default: 1, skipping pre-roll)")
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--ffmpeg", default="ffmpeg", help="Path to an ffmpeg with libx264")
    parser.add_argument("--keep-frames", action="store_true",
                        help="Leave the rendered frames on disk")
    parser.add_argument("--look", default="none",
                        choices=["none", "studio", "dark", "bright"],
                        help="Review look: lights, backdrop and ground (default: none)")
    parser.add_argument("--width", type=int, default=0,
                        help="Override render width (default: the camera's)")
    parser.add_argument("--height", type=int, default=0,
                        help="Override render height (default: the camera's)")
    return parser


if __name__ == "__main__":
    raise SystemExit(run(build_parser().parse_args()))
