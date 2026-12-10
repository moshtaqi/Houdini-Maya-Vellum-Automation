"""Push simulated cloth back out of the body, after the solve.

Vellum sometimes lets the body through the garment at its openings -- the
sleeve cuffs and the collar, where the cloth is a thin rim with little around
it to hold it out. The fix is a post-process rather than a re-solve: the
delivered cache is read, any cloth point sitting inside the body is moved
along the shortest way out, and a new cache is written. Nothing about the
drape the solver produced is otherwise altered.

Two things make the difference between a fix and a dent:

* **Blur the correction, not the geometry.** Moving only the buried points
  leaves a crease at the boundary between moved and unmoved. So the movement
  is stored as a vector attribute, smoothed across the surface, and only then
  applied. The correction spreads into the surrounding cloth and the garment
  keeps its shape.
* **Repeat it.** Smoothing pulls the deepest points back short of where they
  need to be, so a single pass leaves some cloth inside. Each pass measures
  again from the moved positions and corrects what is left.

The result is written beside the original rather than over it, and the network
is saved as its own .hip so it can be opened and inspected. No template is
read or modified.

Judge it by the report at the end, and by re-running the probe on the output:
the buried-point count should reach zero.

Usage (under hython):

    hython polish_penetration.py --sequence SQ01 --shot 04 \\
        --character CharacterA \\
        --sources D:/Production/SQ01/AlembicOut \\
        --sims D:/Production/SQ01/Sims \\
        --output D:/Production/SQ01/Sims/Polished \\
        --hip D:/Production/SQ01/Polish
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import sys
from pathlib import Path

try:
    import hou
except ImportError:  # pragma: no cover - only importable under hython
    hou = None


def log(message: str) -> None:
    print(message, flush=True)


def sim_for(sequence: str, shot: str, character: str,
            sim_dirs: list[Path]) -> Path | None:
    for directory in sim_dirs:
        candidate = directory / ("%s_Shot%s_%s.abc" % (sequence, shot, character))
        if candidate.is_file():
            return candidate
    return None


def source_for(sequence: str, shot: str, character: str,
               sources: Path) -> Path | None:
    found = sorted(sources.rglob("%s_Shot%s_%s_*F.abc" % (sequence, shot, character)))
    return found[0] if found else None


def end_frame(path: Path) -> int:
    match = re.search(r"_(\d+)F\.abc$", path.name)
    return int(match.group(1)) if match else 1


# Measure how far each point is inside the body, and how far it has to move.
MEASURE = """
// Negative is inside. The gradient of a signed distance field points away
// from the surface, so it is normally the shortest way out.
float depth = volumesample(1, "surface", @P);
f@depth = depth;
v@fix = {0, 0, 0};
if (depth < ch("clearance")) {
    vector away = volumegradient(1, "surface", @P);
    // In a crevice -- an armpit, where arm and torso nearly touch -- the
    // field has no clear downhill and the gradient collapses. Pushing along
    // nothing leaves the cloth where it is, which is why the first attempt
    // fixed cuffs and collars but not underarms. The cloth's own normal
    // still points out of the garment there, so use it as the way out.
    if (length(away) < 0.25) {
        away = normalize(@N);
    } else {
        away = normalize(away);
    }
    if (length(away) > 1e-6) {
        v@fix = away * (ch("clearance") - depth);
    }
}
"""

APPLY = """
@P += v@fix;
"""

REPORT = """
int buried = 0;
float worst = 0.0;
int n = npoints(0);
for (int i = 0; i < n; i++) {
    float d = point(0, "depth", i);
    if (d < 0.0) {
        buried += 1;
        if (d < worst) worst = d;
    }
}
i@buried = buried;
f@worst = worst;
"""


def build(cloth_cache: Path, body_cache: Path, clearance: float,
          voxel: float, passes: int, smoothing: int, band: int,
          body_pattern: str = "*Body_Geo*"):
    container = hou.node("/obj").createNode("geo", "polish")
    for child in container.children():
        child.destroy()

    cloth = container.createNode("alembic", "simulated_cloth")
    cloth.parm("fileName").set(cloth_cache.as_posix())
    cloth.parm("loadmode").set(1)

    extracted = container.createNode("alembic", "extracted_character")
    extracted.parm("fileName").set(body_cache.as_posix())
    extracted.parm("loadmode").set(1)

    # Only the body pushes cloth. Shoes and props sit outside the garment,
    # and colliding against them would move cloth that is not in trouble.
    body = container.createNode("blast", "body_only")
    body.setFirstInput(extracted)
    body.parm("group").set("@path=" + body_pattern)
    body.parm("grouptype").set(0)
    body.parm("negate").set(1)

    field = container.createNode("vdbfrompolygons", "body_distance_field")
    field.setFirstInput(body)
    field.parm("distancename").set("surface")
    field.parm("builddistance").set(1)
    field.parm("voxelsize").set(voxel)
    # Deep enough that a badly buried point still has a real distance to
    # read. Beyond the band the field flattens and its gradient vanishes.
    field.parm("interiorbandvoxels").set(band)

    normals = container.createNode("normal", "cloth_normals")
    normals.setFirstInput(cloth)
    normals.parm("type").set(0)          # point normals

    upstream = normals
    for index in range(passes):
        measure = container.createNode("attribwrangle",
                                       "measure_%d" % (index + 1))
        measure.setInput(0, upstream)
        measure.setInput(1, field)
        measure.parm("class").set(2)
        measure.parm("snippet").set(MEASURE)
        measure.addSpareParmTuple(
            hou.FloatParmTemplate("clearance", "Clearance", 1,
                                  default_value=(clearance,)))
        measure.parm("clearance").set(clearance)

        smooth = container.createNode("attribblur", "spread_%d" % (index + 1))
        smooth.setFirstInput(measure)
        smooth.parm("attributes").set("fix")
        smooth.parm("iterations").set(smoothing)

        apply_it = container.createNode("attribwrangle",
                                        "apply_%d" % (index + 1))
        apply_it.setFirstInput(smooth)
        apply_it.parm("class").set(2)
        apply_it.parm("snippet").set(APPLY)
        upstream = apply_it

    # Final measurement, for the report -- taken after the last correction.
    final = container.createNode("attribwrangle", "final_depth")
    final.setInput(0, upstream)
    final.setInput(1, field)
    final.parm("class").set(2)
    final.parm("snippet").set(MEASURE)
    final.addSpareParmTuple(
        hou.FloatParmTemplate("clearance", "Clearance", 1,
                              default_value=(clearance,)))
    final.parm("clearance").set(clearance)

    tally = container.createNode("attribwrangle", "report")
    tally.setFirstInput(final)
    tally.parm("class").set(0)
    tally.parm("snippet").set(REPORT)

    # Moving points leaves the solver's normals pointing the wrong way, so
    # they are rebuilt rather than shipped stale or dropped altogether.
    reshade = container.createNode("normal", "rebuild_normals")
    reshade.setFirstInput(tally)
    reshade.parm("type").set(1)          # vertex normals, as the cache had

    # The working attributes stay out of what ships.
    tidy = container.createNode("attribdelete", "tidy")
    tidy.setFirstInput(reshade)
    tidy.parm("ptdel").set("fix depth")
    tidy.parm("dtldel").set("buried worst")
    tidy.setDisplayFlag(True)
    tidy.setRenderFlag(True)

    container.layoutChildren()
    return container, tally, tidy


def run(args) -> int:
    if hou is None:
        log("ERROR: 'hou' not found. Run this script with hython.")
        return 2

    sources = Path(args.sources)
    sim_dirs = [Path(p) for p in args.sims]
    cloth_cache = sim_for(args.sequence, args.shot, args.character, sim_dirs)
    body_cache = source_for(args.sequence, args.shot, args.character, sources)
    if cloth_cache is None or body_cache is None:
        log("ERROR: no cache for shot %s %s" % (args.shot, args.character))
        return 1

    last = end_frame(body_cache)
    container, tally, tidy = build(cloth_cache, body_cache, args.clearance,
                                   args.voxel, args.passes, args.smoothing,
                                   args.band, args.body)

    log("Polishing %s" % cloth_cache.name)
    log("  body from   %s" % body_cache.name)
    log("  clearance %.3f, voxel %.2f, %d pass(es), %d smoothing iteration(s)"
        % (args.clearance, args.voxel, args.passes, args.smoothing))

    # What the correction achieves, sampled before writing anything.
    before_after = []
    step = max(1, last // 8)
    for frame in range(1, last + 1, step):
        hou.setFrame(frame)
        geometry = tally.geometry()
        before_after.append((frame, geometry.attribValue("buried"),
                             geometry.attribValue("worst")))
    remaining = sum(row[1] for row in before_after)
    log("  after polishing, sampled %d frame(s): %d point(s) still inside"
        % (len(before_after), remaining))
    if remaining:
        for frame, buried, worst in before_after:
            if buried:
                log("    frame %-4d %d point(s), deepest %.3f"
                    % (frame, buried, worst))

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    destination = output / cloth_cache.name

    writer = container.createNode("rop_alembic", "write_polished")
    writer.setFirstInput(tidy)
    writer.parm("filename").set(destination.as_posix())
    writer.parm("trange").set(1)
    writer.parm("f1").set(0)
    writer.parm("f2").set(last)
    writer.parm("build_from_path").set(1)
    writer.parm("path_attrib").set("path")

    if args.hip:
        hip_dir = Path(args.hip)
        hip_dir.mkdir(parents=True, exist_ok=True)
        hip_file = hip_dir / ("%s_Shot%s_%s_polish.hip"
                              % (args.sequence, args.shot, args.character))
        hou.hipFile.save(hip_file.as_posix())
        log("  network saved to %s" % hip_file)

    log("  writing %s, frames 0 to %d..." % (destination.name, last))
    writer.render(verbose=False)
    if not destination.is_file():
        log("ERROR: nothing was written")
        return 1
    log("  OK  %s (%.1f MB)"
        % (destination, destination.stat().st_size / (1024.0 * 1024.0)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequence", required=True,
                        help="Sequence prefix of the cache names, e.g. SQ01.")
    parser.add_argument("--shot", required=True)
    parser.add_argument("--character", required=True)
    parser.add_argument("--sources", required=True)
    parser.add_argument("--sims", nargs="+", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--body", default="*Body_Geo*",
                        help="Path pattern of the character's body mesh in "
                             "the extracted cache; only the body pushes cloth.")
    parser.add_argument("--hip", default=None,
                        help="Folder to save the polish network into, so it "
                             "can be opened and inspected. The character "
                             "templates are never read or written.")
    parser.add_argument("--clearance", type=float, default=0.10,
                        help="How far outside the body the cloth should end "
                             "up, in scene units.")
    parser.add_argument("--voxel", type=float, default=0.2,
                        help="Distance field resolution. Must be finer than "
                             "the clearance is small, or the push cannot aim.")
    parser.add_argument("--passes", type=int, default=3)
    parser.add_argument("--band", type=int, default=24,
                        help="Interior band of the distance field, in voxels. "
                             "Cloth buried deeper than this has no gradient to "
                             "follow and will not move.")
    parser.add_argument("--smoothing", type=int, default=6,
                        help="How far the correction spreads into the cloth "
                             "around it, in blur iterations.")
    return parser


if __name__ == "__main__":
    sys.exit(run(build_parser().parse_args()))
