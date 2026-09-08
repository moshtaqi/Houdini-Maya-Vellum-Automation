"""Headless Houdini/Vellum batch runner.

This keeps the behavior of the original ``houdini_automator.Worker`` while
making it callable from the unified PyQt application through ``hython``.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

try:
    import hou
except ImportError:
    hou = None

try:  # hython runs this as a script, with its folder on sys.path
    import template_state
except ImportError:  # pragma: no cover - imported as houdini.headless_runner instead
    try:
        from . import template_state
    except ImportError:
        template_state = None


def log(message: str) -> None:
    print(message, flush=True)


def progress(value: int) -> None:
    print(f"PROGRESS:{max(0, min(100, int(value)))}", flush=True)


def parse_filename(filename: str) -> tuple[str, str, str, int] | None:
    """Parse the same filename formats supported by the original worker."""
    name_parts = Path(filename).stem.split("_")
    if len(name_parts) < 3:
        return None

    seq = name_parts[0]
    shot = name_parts[1]
    last_part = name_parts[-1]
    frame_match = re.search(r"(\d+)F$", last_part, re.IGNORECASE)

    if frame_match:
        end_frame = int(frame_match.group(1))
        if re.match(r"^\d+F$", last_part, re.IGNORECASE):
            char_name = "_".join(name_parts[2:-1])
        else:
            char_name = "_".join(name_parts[2:])
            char_name = re.sub(rf"{end_frame}F$", "", char_name, flags=re.IGNORECASE)
    elif last_part.isdigit():
        end_frame = int(last_part)
        char_name = "_".join(name_parts[2:-1])
    else:
        return None

    if not char_name:
        return None
    return seq, shot, char_name, end_frame


def find_template(templates_dir: Path, character: str) -> Path | None:
    direct = templates_dir / f"{character}.hip"
    if direct.exists():
        return direct
    expected = direct.name.lower()
    for candidate in templates_dir.iterdir():
        if candidate.is_file() and candidate.name.lower() == expected:
            return candidate
    return None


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


def process_file(
    abc_path: Path,
    templates_dir: Path,
    output_dir: Path,
    dry_run: bool,
    start_frame: int,
) -> bool:
    parsed = parse_filename(abc_path.name)
    if not parsed:
        log(f"  [WARNING] Could not parse sequence, shot, character, and frame. Skipping.")
        return False

    seq, shot, character, end_frame = parsed
    log(f"  Parsed: Seq={seq}, Shot={shot}, Char={character}, Frame={end_frame}")

    template_path = find_template(templates_dir, character)
    if template_path is None:
        log(f"  [ERROR] Template not found for character: {character}")
        return False

    log(f"  Loading template: {template_path}")
    try:
        hou.hipFile.load(
            str(template_path),
            suppress_save_prompt=True,
            ignore_load_warnings=True,
        )
    except hou.LoadWarning as warning:
        log(f"  [WARNING] Loaded with warnings: {warning}")
    except Exception as exc:
        log(f"  [ERROR] Failed to load template: {exc}")
        return False

    target_end_frame = end_frame - 40 if dry_run else end_frame
    if dry_run:
        log(f"  Dry Run: Reducing end frame to {target_end_frame}")
    if target_end_frame < 1:
        target_end_frame = 1
        log("  [WARNING] Adjusted end frame to 1 (was less than 1).")

    template_bypass = template_state.bypass_snapshot() if template_state else {}

    try:
        hou.setFrame(start_frame)
        abc_node = require_node("/obj/alembic1/alembic1")
        require_parm(abc_node, "fileName").set(str(abc_path))
        hou.setFrame(start_frame)

        hou.playbar.setFrameRange(start_frame, target_end_frame)
        hou.playbar.setPlaybackRange(start_frame, target_end_frame)

        vellum_io = hou.node("/obj/alembic1/vellumio1")
        if vellum_io is not None:
            execute = vellum_io.parm("execute")
            if execute is not None:
                log("  Caching simulation (vellumio1)...")
                try:
                    execute.pressButton()
                    log("  Caching complete.")
                except hou.Error as exc:
                    log(f"  [ERROR] Caching failed: {exc}")
            else:
                log("  [WARNING] 'execute' (Save to Disk) button not found on vellumio1.")
                names = [parm.name() for parm in vellum_io.parms()]
                log(f"  Available parameters: {', '.join(names[:20])}...")
        else:
            log("  [WARNING] Node '/obj/alembic1/vellumio1' not found. Skipping cache step.")

        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = (output_dir / f"{seq}_{shot}_{character}.abc").as_posix()
        rop_node = require_node("/obj/alembic1/rop_alembic1")
        require_parm(rop_node, "filename").set(output_path)

        hou.setFrame(0)
        hou.setFrame(start_frame)
        blendshapes = hou.node("/obj/alembic1/blendshapes1")
        if blendshapes is not None:
            # Toggling forces a recook, but the template's own setting has to
            # come back. Some characters ship this node deliberately bypassed;
            # forcing it on silently thickens the delivered cloth.
            was_bypassed = blendshapes.isBypassed()
            blendshapes.bypass(not was_bypassed)
            blendshapes.bypass(was_bypassed)
        else:
            log("  [WARNING] Node '/obj/alembic1/blendshapes1' not found; refresh skipped.")

        # A disturbed template must not reach the export; see
        # docs/TEMPLATE_STATE_GUARD.md.
        if template_state is not None and template_bypass:
            template_state.assert_restored(template_bypass)

        require_parm(rop_node, "trange").set(1)
        require_parm(rop_node, "f1").set(start_frame)
        require_parm(rop_node, "f2").set(target_end_frame)

        log(f"  Starting simulation/export to {output_path}...")
        require_parm(rop_node, "execute").pressButton()
        log("  Export complete.")
        return True
    except hou.Error as exc:
        log(f"  [ERROR] Houdini operation failed: {exc}")
    except Exception as exc:
        log(f"  [ERROR] Unexpected error processing {abc_path.name}: {exc}")
    return False


def run(args: argparse.Namespace) -> int:
    if hou is None:
        log("ERROR: Houdini 'hou' module was not found. Run this script with hython.")
        return 2

    input_dir = Path(args.input).expanduser().resolve()
    templates_dir = Path(args.templates).expanduser().resolve()
    output_dir = Path(args.output).expanduser().resolve()

    for label, directory in (
        ("Input", input_dir),
        ("Templates", templates_dir),
    ):
        if not directory.is_dir():
            log(f"ERROR: {label} directory does not exist: {directory}")
            return 2

    files = sorted(
        path for path in input_dir.iterdir()
        if path.is_file() and path.suffix.lower() == ".abc"
    )
    if not files:
        log("No .abc files found in input directory.")
        progress(100)
        return 0

    log(f"Found {len(files)} Alembic file(s).")
    successes = 0
    failures = 0
    for index, abc_path in enumerate(files, start=1):
        log(f"Processing: {abc_path.name}")
        if process_file(
            abc_path,
            templates_dir,
            output_dir,
            args.dry_run,
            args.start_frame,
        ):
            successes += 1
        else:
            failures += 1
        progress(index / len(files) * 100)

    log(f"Processing finished. Success: {successes}, Failed/Skipped: {failures}")
    return 0 if failures == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Headless Houdini Vellum automation")
    parser.add_argument("--input", required=True, help="Folder containing Alembic files")
    parser.add_argument("--templates", required=True, help="Folder containing HIP templates")
    parser.add_argument("--output", required=True, help="Simulation output folder")
    parser.add_argument("--dry-run", action="store_true", help="Reduce each end frame by 40")
    parser.add_argument("--start-frame", type=int, default=-100)
    return parser


if __name__ == "__main__":
    raise SystemExit(run(build_parser().parse_args()))
