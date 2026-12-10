"""Drive flipbook_runner over a set of shots, one Houdini process each.

Houdini's OpenGL ROP cannot render twice in a single process, and it segfaults
during teardown even when the render itself succeeded, so each shot gets its
own hython and success is judged by the runner's own "OK" line rather than by
the exit code.

Run with ordinary Python; it launches hython itself.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RUNNER = Path(__file__).with_name("flipbook_runner.py")

# The runner prints this once everything for a shot has landed on disk.
SUCCESS_MARKER = "OK"

# How long to let a finished process exit on its own before killing it.
GRACE_AFTER_SUCCESS = 45


def log(message: str) -> None:
    print(message, flush=True)


def progress(value: float) -> None:
    """The marker the Command Deck's Simulate screen reads."""
    print(f"PROGRESS:{max(0, min(100, int(value)))}", flush=True)


def find_alembics(input_root: Path, characters: list[str] | None) -> list[Path]:
    """Extracted Alembics, for the named characters or for every one present.

    Searched recursively: the Maya stage preserves each shot's folder, so the
    caches sit in per-shot subfolders rather than flat.
    """
    if characters:
        alternatives = "|".join(re.escape(c) for c in characters)
        pattern = rf"_(?:{alternatives})_\d+F\.abc$"
    else:
        pattern = r"_.+_\d+F\.abc$"
    return [
        path for path in sorted(input_root.rglob("*.abc"))
        if re.search(pattern, path.name, re.IGNORECASE)
    ]


def template_for(abc_name: str, templates_dir: Path) -> Path | None:
    """The HIP named after the character token, matched case-insensitively."""
    match = re.match(r"^[^_]+_[^_]+_(.+?)_\d+F\.abc$", abc_name, re.IGNORECASE)
    if not match:
        return None
    character = match.group(1)
    direct = templates_dir / f"{character}.hip"
    if direct.is_file():
        return direct
    wanted = direct.name.lower()
    for path in templates_dir.iterdir():
        if path.is_file() and path.name.lower() == wanted:
            return path
    return None


def camera_for(abc_name: str, camera_dir: Path) -> Path | None:
    """``SQ01_Shot01_CharacterA_120F.abc`` -> ``SQ01_Shot01_Camera.fbx``."""
    match = re.match(r"^([^_]+)_([^_]+)_", abc_name)
    if not match:
        return None
    candidate = camera_dir / f"{match.group(1)}_{match.group(2)}_Camera.fbx"
    if candidate.is_file():
        return candidate
    wanted = candidate.name.lower()
    for path in camera_dir.iterdir():
        if path.is_file() and path.name.lower() == wanted:
            return path
    return None


def run_shot(hython: Path, abc: Path, template: Path, camera: Path,
             sim_output: Path, flipbook_output: Path, ffmpeg: str,
             start_frame: int, first_frame: int, fps: int,
             look: str, width: int, height: int,
             timeout_minutes: int = 0) -> tuple[bool, str]:
    command = [
        str(hython), str(RUNNER),
        "--abc", str(abc),
        "--template", str(template),
        "--camera", str(camera),
        "--sim-output", str(sim_output),
        "--flipbook-output", str(flipbook_output),
        "--ffmpeg", ffmpeg,
        "--start-frame", str(start_frame),
        "--first-frame", str(first_frame),
        "--fps", str(fps),
        "--look", look,
    ]
    if width and height:
        command += ["--width", str(width), "--height", str(height)]

    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", bufsize=1)

    lines: list[str] = []
    grace: threading.Timer | None = None
    overall: threading.Timer | None = None
    timed_out = threading.Event()

    def give_up():
        timed_out.set()
        process.kill()

    if timeout_minutes > 0:
        overall = threading.Timer(timeout_minutes * 60, give_up)
        overall.daemon = True
        overall.start()

    try:
        for raw in process.stdout:
            line = raw.rstrip("\n")
            lines.append(line)
            if line.strip() == SUCCESS_MARKER and grace is None:
                # Every output for this shot is on disk by the time OK prints.
                # Houdini then segfaults in teardown and can sit in its crash
                # handler indefinitely, burning CPU and holding a worker slot,
                # so allow a short grace period and then end it.
                grace = threading.Timer(GRACE_AFTER_SUCCESS, process.kill)
                grace.daemon = True
                grace.start()
    finally:
        for timer in (grace, overall):
            if timer is not None:
                timer.cancel()
        process.wait()

    # Ignore the crash-handler stack Houdini prints on teardown; the render
    # itself has already succeeded by then.
    body = [line for line in lines
            if not line.startswith(("+0x", "OTHER THREAD", "CURRENT THREAD"))]
    succeeded = any(line.strip() == SUCCESS_MARKER for line in body)
    if timed_out.is_set() and not succeeded:
        body.append(f"[driver] killed after {timeout_minutes} min without finishing.")
    return succeeded, "\n".join(body)


def run(args: argparse.Namespace) -> int:
    hython = Path(args.hython)
    if not hython.is_file():
        log(f"ERROR: hython not found: {hython}")
        return 2

    input_root = Path(args.input).expanduser().resolve()
    templates_dir = Path(args.templates).expanduser().resolve()
    camera_dir = Path(args.cameras).expanduser().resolve()
    sim_output = Path(args.sim_output).expanduser().resolve()
    flipbook_output = Path(args.flipbook_output).expanduser().resolve()

    for label, directory in (("Input", input_root), ("Templates", templates_dir)):
        if not directory.is_dir():
            log(f"ERROR: {label} directory does not exist: {directory}")
            return 2
    if args.look != "none" and not camera_dir.is_dir():
        log(f"ERROR: camera directory does not exist: {camera_dir}")
        return 2

    alembics = find_alembics(input_root, args.character)
    if args.shots:
        keep = {s.lower().lstrip("0") for s in args.shots}
        alembics = [
            a for a in alembics
            if (m := re.match(r"^[^_]+_[Ss]hot(\d+)_", a.name))
            and m.group(1).lstrip("0") in keep
        ]
    if not alembics:
        log("No matching Alembics found.")
        progress(100)
        return 1

    subject = ", ".join(args.character) if args.character else "all characters"
    log(f"{len(alembics)} shot(s) for {subject}:")
    for abc in alembics:
        log(f"  {abc.name}")
    log("")
    progress(0)

    # Each shot is a separate hython, so work is parallelised by running
    # several of those at once rather than by threading inside Houdini. The
    # threads here only wait on subprocesses.
    workers = max(1, args.workers)
    total = len(alembics)
    results: list = [None] * total
    done = 0
    lock = threading.Lock()

    def process(index: int, abc: Path):
        nonlocal done
        template = template_for(abc.name, templates_dir)
        if template is None:
            with lock:
                results[index] = (abc.name, False, "no template")
                log(f"[{index + 1}/{total}] {abc.name}: NO TEMPLATE -- skipped")
            return

        camera = camera_for(abc.name, camera_dir) if camera_dir.is_dir() else None
        if camera is None:
            # Without a camera there is nothing to render through, so the shot
            # is skipped rather than flipbooked from an arbitrary viewpoint.
            with lock:
                results[index] = (abc.name, False, "no camera")
                log(f"[{index + 1}/{total}] {abc.name}: NO CAMERA FBX -- skipped")
            return

        with lock:
            log(f"[{index + 1}/{total}] start {abc.name}  <-  "
                f"{template.name}, {camera.name}")
        started = time.time()
        ok, output = run_shot(hython, abc, template, camera, sim_output,
                              flipbook_output, args.ffmpeg, args.start_frame,
                              args.first_frame, args.fps, args.look,
                              args.width, args.height, args.shot_timeout)
        elapsed = time.time() - started
        with lock:
            results[index] = (abc.name, ok, f"{elapsed / 60:.1f} min")
            # Held together so interleaved workers do not shred each other's
            # output in the log.
            log(f"[{index + 1}/{total}] {'OK' if ok else 'FAILED'} {abc.name} "
                f"in {elapsed / 60:.1f} min")
            for line in output.splitlines():
                if line.strip():
                    log(f"      {line}")
            log("")

    log(f"Running {total} shot(s) across {workers} worker(s).")
    log("")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process, i, abc) for i, abc in enumerate(alembics)]
        for future in futures:
            future.result()
            done += 1
            progress(done / total * 100)

    results = [r for r in results if r is not None]

    log("=" * 70)
    log("SUMMARY")
    log("=" * 70)
    for name, ok, note in results:
        log(f"  {'OK  ' if ok else 'FAIL'}  {name:<44} {note}")
    failures = sum(1 for _, ok, _ in results if not ok)
    log(f"\n{len(results) - failures}/{len(results)} shots completed.")
    progress(100)
    return 0 if failures == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Batch simulate and flipbook shots, one Houdini process each")
    parser.add_argument("--input", required=True, help="Root of the extracted Alembics")
    parser.add_argument("--templates", required=True, help="Folder of CharacterName.hip files")
    parser.add_argument("--cameras", required=True, help="Folder of shot camera FBX files")
    parser.add_argument("--sim-output", required=True)
    parser.add_argument("--flipbook-output", required=True)
    parser.add_argument("--hython", required=True)
    parser.add_argument("--character", nargs="*", default=None,
                        help="Limit to these characters, e.g. --character "
                             "CharacterA CharacterB (default: all)")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--look", default="bright",
                        choices=["none", "studio", "dark", "bright"])
    parser.add_argument("--width", type=int, default=0)
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--start-frame", type=int, default=-50)
    parser.add_argument("--first-frame", type=int, default=1)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--shot-timeout", type=int, default=0,
                        help="Kill a shot that has not finished within this "
                             "many minutes (default: 0, no limit)")
    parser.add_argument("--workers", type=int, default=1,
                        help="Shots to run at once, each its own Houdini "
                             "(default: 1). Every worker is a full Vellum "
                             "solve, so watch memory before raising this.")
    parser.add_argument("--shots", nargs="*", default=None,
                        help="Limit to these shot numbers, e.g. --shots 05 07 11")
    return parser


if __name__ == "__main__":
    raise SystemExit(run(build_parser().parse_args()))
