"""Build and install the post-sim penetration polish HDA.

Pushes simulated cloth back out of the body after the solve, without
re-simulating. It is houdini/polish_penetration.py as a node: the same
measure / blur / apply passes that polished SQ25 and SQ14, with the parts that
script hardcoded made into parameters and its guards built in.

What carries the result, and is therefore not exposed:

* **The push is stored, blurred, then applied.** Moving buried points directly
  leaves a crease where moved meets unmoved. Spreading the correction into the
  cloth around it is what makes it read as cloth.
* **Every pass re-measures** from the corrected positions, because blurring
  pulls the deepest points short of clear.

What the script got wrong or left implicit, and the asset handles:

* **Units.** Delivered caches are in centimetres; templates solve at 0.01
  scale. Every distance on the interface is in centimetres and converted, with
  the space detected from the body's size unless it is set.
* **Which mesh is the body** is a path pattern, and matching nothing is an
  error. An empty body would polish nothing and still report clean.
* **Normals.** The input's own normals are rebuilt in the class it had them;
  the working normals never overwrite them.
* **Diagnostics are detail attributes**, so a batch can verify a result
  without anyone looking: buried points before and after, deepest point,
  points moved, cloth beyond the field's reach, and optionally jitter.

Run under hython:  hython build_polish_hda.py [install_dir]
"""

from __future__ import annotations

import os
import re
import sys

import hou

NAME = "cloth_penetration_polish"
LABEL = "Cloth Penetration Polish"
VERSION = "1.0"
MAX_PASSES = 8

# Every distance on the interface is in centimetres. This is what they are
# multiplied by to reach the geometry's own units.
SCALE = 'detail("../unit_scale", "polish_unit_scale", 0)'

# --- the network -----------------------------------------------------------

BODY_FILTER = """
// Keep only the body. Shoes, medals and chairs sit outside the garment, and
// pushing cloth away from them would move cloth that is not in trouble.
string patterns[] = split(chs("../body_pattern"));
string path = prim(0, "path", @primnum);
int keep = len(patterns) == 0;
foreach (string pattern; patterns) {
    if (match(pattern, path)) {
        keep = 1;
        break;
    }
}
if (!keep) removeprim(0, @primnum, 1);
"""

UNIT_SCALE = """
// The delivered caches are in centimetres and the templates solve at a
// hundredth of that. A body is ~180 cm tall, so anything under 10 units
// across is in template space.
if (nprimitives(0) == 0) {
    error("Body Pattern '%s' matched nothing on input 2. An empty body would "
          "polish nothing and still report the cloth clean.",
          chs("../body_pattern"));
}
int mode = chi("../units");
float scale = 1.0;
if (mode == 2) {
    scale = 0.01;
} else if (mode == 0) {
    scale = max(getbbox_size(0)) < 10.0 ? 0.01 : 1.0;
}
f@polish_unit_scale = scale;
"""

PACKED = """
// Alembics load packed or unpacked depending on the reader. Unpacking is only
// done when needed: the Unpack SOP warns on every cook of plain geometry,
// which would bury the warnings that matter.
string kind = nprimitives(0) > 0 ? primintrinsic(0, "typename", 0) : "";
i@polish_packed = startswith(kind, "Packed") || kind == "AlembicRef";
"""

NORMAL_CLASS = """
// Remember where the input kept its normals, so they are rebuilt the same way
// and a cache without normals does not gain any.
i@polish_nclass = hasvertexattrib(0, "N") ? 2 : (haspointattrib(0, "N") ? 1 : 0);
"""

MEASURE = """
// Negative is inside. The gradient of a signed distance field points away
// from the surface, so it is normally the shortest way out.
float clearance = chf("clearance");
float depth = volumesample(1, "surface", @P);
f@polish_depth = depth;
v@polish_fix = {0, 0, 0};
i@polish_beyond = depth <= -chf("band_depth");
if (depth < clearance) {
    vector away = volumegradient(1, "surface", @P);
    // In a crevice -- an armpit, where arm and torso nearly touch -- the
    // field has no clear downhill and the gradient collapses. The cloth's own
    // normal still points out of the garment there.
    if (length(away) < 0.25) {
        if (!chi("../crevice_fallback")) return;
        away = v@polish_N;
    }
    away = normalize(away);
    if (length(away) > 1e-6) {
        v@polish_fix = away * (clearance - depth);
    }
}
"""

APPLY = """
@P += v@polish_fix;
"""

REPORT_BEFORE = """
int n = npoints(0);
int buried = 0;
int beyond = 0;
float worst = 0.0;
for (int i = 0; i < n; i++) {
    float d = point(0, "polish_depth", i);
    if (d < 0.0) {
        buried += 1;
        worst = min(worst, d);
    }
    beyond += point(0, "polish_beyond", i);
}
i@polish_buried_before = buried;
f@polish_worst_before = worst;
i@polish_beyond_band = beyond;
"""

FINAL_DEPTH = """
f@polish_depth = volumesample(1, "surface", @P);
"""

REPORT_AFTER = """
int n = npoints(0);
int buried = 0;
int moved = 0;
float worst = 0.0;
float largest = 0.0;
float eps = chf("eps");
for (int i = 0; i < n; i++) {
    float d = point(0, "polish_depth", i);
    if (d < 0.0) {
        buried += 1;
        worst = min(worst, d);
    }
    vector now = point(0, "P", i);
    vector was = point(1, "P", i);
    float move = length(now - was);
    if (move > eps) moved += 1;
    largest = max(largest, move);
}
i@polish_buried_after = buried;
f@polish_worst_after = worst;
i@polish_moved = moved;
f@polish_max_move = largest;
i@polish_points = n;
f@polish_unit_scale = chf("unit_scale");
"""

HIGHLIGHT = """
// Red: still inside the body. Yellow: moved by the polish. Grey: untouched.
vector was = point(1, "P", @ptnum);
float move = length(@P - was);
if (f@polish_depth < 0.0) {
    v@Cd = {1, 0, 0};
} else if (move > chf("eps")) {
    v@Cd = {1, 0.85, 0};
} else {
    v@Cd = {0.6, 0.6, 0.6};
}
"""

OFFSET = """
vector was = point(1, "P", @ptnum);
v@polish_offset = @P - was;
"""

TEMPORAL = """
// Each frame is corrected on its own, so how the correction changes from the
// previous frame is what would show as shimmer, and what velocity lacks.
if (npoints(1) != npoints(0)) return;
vector before = point(1, "polish_offset", @ptnum);
vector change = v@polish_offset - before;
v@polish_change = change;
if (chi("../update_v") && haspointattrib(0, "v")) {
    vector velocity = point(0, "v", @ptnum);
    setpointattrib(0, "v", @ptnum, velocity + change * chf("fps"));
}
"""

JITTER = """
// Measured absolutely, against the size of the correction -- not as a ratio
// against how far the cloth moved, which manufactures alarm in any frame
// where the character is nearly still. Over points corrected by more than
// 0.02 cm, as SQ25 was measured, so the numbers compare.
int n = npoints(0);
int moved = 0;
float changed = 0.0;
float corrected = 0.0;
float eps = chf("eps");
for (int i = 0; i < n; i++) {
    vector correction = point(0, "polish_offset", i);
    float offset = length(correction);
    if (offset <= eps) continue;
    moved += 1;
    corrected += offset;
    vector change = point(0, "polish_change", i);
    changed += length(change);
}
f@polish_jitter = moved > 0 ? changed / moved : 0.0;
f@polish_jitter_ratio = corrected > 0.0 ? changed / corrected : 0.0;
"""

WORKING_POINT_ATTRIBS = ("polish_depth polish_fix polish_N polish_beyond "
                         "polish_offset polish_change")


def wrangle(parent, name, snippet, run_over, first=None, second=None):
    node = parent.createNode("attribwrangle", name)
    if first is not None:
        node.setInput(0, first)
    if second is not None:
        node.setInput(1, second)
    node.parm("class").set(run_over)     # 0 detail, 1 primitive, 2 point
    node.parm("snippet").set(snippet)
    return node


def spare_float(node, name, expression):
    group = node.parmTemplateGroup()
    group.append(hou.FloatParmTemplate(name, name, 1))
    node.setParmTemplateGroup(group)
    node.parm(name).setExpression(expression, hou.exprLanguage.Hscript)


def unpack_if_packed(container, name, source):
    check = wrangle(container, "%s_packed" % name, PACKED, 0, source)
    unpack = container.createNode("unpack", "unpack_%s" % name)
    unpack.setFirstInput(check)
    pick = container.createNode("switch", "%s_geometry" % name)
    pick.setInput(0, check)
    pick.setInput(1, unpack)
    pick.parm("input").setExpression(
        'detail("../%s_packed", "polish_packed", 0)' % name,
        hou.exprLanguage.Hscript)
    return pick


def build(container):
    """Wire the asset's guts. Expressions refer to the asset's parameters."""
    indirect = container.indirectInputs()
    cloth_in, character_in = indirect[0], indirect[1]

    # --- the body and its distance field --------------------------------
    body = wrangle(container, "body_only", BODY_FILTER, 1, character_in)
    unpack_body = unpack_if_packed(container, "body", body)
    scale = wrangle(container, "unit_scale", UNIT_SCALE, 0, unpack_body)

    field = container.createNode("vdbfrompolygons", "body_distance_field")
    field.setFirstInput(scale)
    field.parm("builddistance").set(1)
    field.parm("distancename").set("surface")
    field.parm("voxelsize").setExpression(
        'ch("../voxel") * %s' % SCALE, hou.exprLanguage.Hscript)
    # Deep enough that a badly buried point still has a distance to read.
    field.parm("interiorbandvoxels").setExpression(
        'ch("../band")', hou.exprLanguage.Hscript)
    # Outside, the field only has to reach past the clearance.
    field.parm("exteriorbandvoxels").setExpression(
        'max(3, ceil(ch("../clearance") / ch("../voxel")) + 2)',
        hou.exprLanguage.Hscript)

    # The report is checked against a field twice as fine, so a coarse field
    # cannot grade its own work. Same reach inside, so twice the voxels.
    fine = container.createNode("vdbfrompolygons", "check_field")
    fine.setFirstInput(scale)
    fine.parm("builddistance").set(1)
    fine.parm("distancename").set("surface")
    fine.parm("voxelsize").setExpression(
        '0.5 * ch("../voxel") * %s' % SCALE, hou.exprLanguage.Hscript)
    fine.parm("interiorbandvoxels").setExpression(
        '2 * ch("../band")', hou.exprLanguage.Hscript)
    fine.parm("exteriorbandvoxels").setExpression(
        'max(3, 2 * ceil(ch("../clearance") / ch("../voxel")) + 2)',
        hou.exprLanguage.Hscript)

    check = container.createNode("switch", "check_against")
    check.setInput(0, field)
    check.setInput(1, fine)
    check.parm("input").setExpression('ch("../verify_fine")',
                                      hou.exprLanguage.Hscript)

    # --- the cloth ------------------------------------------------------
    unpack_cloth = unpack_if_packed(container, "cloth", cloth_in)
    nclass = wrangle(container, "normal_class", NORMAL_CLASS, 0, unpack_cloth)

    # Working normals under their own name: the crevice fallback needs them,
    # and the input's own N must not be overwritten on the way through.
    working_normals = container.createNode("normal", "working_normals")
    working_normals.setFirstInput(nclass)
    working_normals.parm("type").set(0)
    working_normals.parm("normalattrib").set("polish_N")

    upstream = working_normals
    report_before = None
    for index in range(1, MAX_PASSES + 1):
        measure = wrangle(container, "measure_%d" % index, MEASURE, 2,
                          upstream, field)
        spare_float(measure, "clearance", 'ch("../clearance") * %s' % SCALE)
        spare_float(measure, "band_depth",
                    '(ch("../band") - 0.5) * ch("../voxel") * %s' % SCALE)
        stage = measure
        if index == 1:
            report_before = wrangle(container, "report_before", REPORT_BEFORE,
                                    0, measure)
            stage = report_before

        blur = container.createNode("attribblur", "spread_%d" % index)
        blur.setFirstInput(stage)
        blur.parm("attributes").set("polish_fix")
        blur.parm("iterations").setExpression('ch("../smoothing")',
                                              hou.exprLanguage.Hscript)

        apply_fix = wrangle(container, "apply_%d" % index, APPLY, 2, blur)

        if index == 1:
            upstream = apply_fix
            continue
        # Passes past the requested count are switched around, so they cost
        # nothing: a switch only cooks the input it selects.
        gate = container.createNode("switch", "pass_%d" % index)
        gate.setInput(0, upstream)
        gate.setInput(1, apply_fix)
        gate.parm("input").setExpression('ch("../passes") >= %d' % index,
                                         hou.exprLanguage.Hscript)
        upstream = gate

    # --- verification ---------------------------------------------------
    final = wrangle(container, "final_depth", FINAL_DEPTH, 2, upstream, check)
    report_after = wrangle(container, "report_after", REPORT_AFTER, 0,
                           final, unpack_cloth)
    spare_float(report_after, "eps", "0.001 * %s" % SCALE)
    spare_float(report_after, "unit_scale", SCALE)

    colour = wrangle(container, "highlight", HIGHLIGHT, 2, report_after,
                     unpack_cloth)
    spare_float(colour, "eps", "0.001 * %s" % SCALE)
    show = container.createNode("switch", "show_highlight")
    show.setInput(0, report_after)
    show.setInput(1, colour)
    show.parm("input").setExpression('ch("../highlight")',
                                     hou.exprLanguage.Hscript)

    offset = wrangle(container, "offset", OFFSET, 2, show, unpack_cloth)
    previous = container.createNode("timeshift", "previous_frame")
    previous.setFirstInput(offset)
    previous.parm("frame").deleteAllKeyframes()
    previous.parm("frame").setExpression("$FF - 1", hou.exprLanguage.Hscript)
    temporal = wrangle(container, "temporal", TEMPORAL, 2, offset, previous)
    spare_float(temporal, "fps", "$FPS")
    jitter = wrangle(container, "jitter", JITTER, 0, temporal)
    spare_float(jitter, "eps", "0.02 * %s" % SCALE)
    # The previous frame costs a second cook of everything above, so it is
    # only taken when something asks for it.
    use_time = container.createNode("switch", "use_previous_frame")
    use_time.setInput(0, offset)
    use_time.setInput(1, jitter)
    use_time.parm("input").setExpression(
        'ch("../update_v") || ch("../measure_jitter")',
        hou.exprLanguage.Hscript)

    # --- delivery -------------------------------------------------------
    point_normals = container.createNode("normal", "rebuild_point_normals")
    point_normals.setFirstInput(use_time)
    point_normals.parm("type").set(0)
    vertex_normals = container.createNode("normal", "rebuild_vertex_normals")
    vertex_normals.setFirstInput(use_time)
    vertex_normals.parm("type").set(1)
    normals = container.createNode("switch", "rebuild_normals")
    normals.setInput(0, use_time)
    normals.setInput(1, point_normals)
    normals.setInput(2, vertex_normals)
    normals.parm("input").setExpression(
        'detail("../normal_class", "polish_nclass", 0)',
        hou.exprLanguage.Hscript)

    tidy = container.createNode("attribdelete", "tidy")
    tidy.setFirstInput(normals)
    tidy.parm("ptdel").set(WORKING_POINT_ATTRIBS)
    tidy.parm("dtldel").setExpression(
        'ifs(ch("../keep_diagnostics"), "polish_nclass polish_packed", "polish_*")',
        hou.exprLanguage.Hscript)

    # Warnings raised inside an asset stay inside it unless they come from a
    # node listed in the asset's Message Nodes, so they are raised here.
    guards = container.createNode("error", "guards")
    guards.setFirstInput(tidy)
    guards.parm("numerror").set(2)
    guards.parm("severity1").set("warn")
    guards.parm("enable1").setExpression(
        'ch("../voxel") > 2 * ch("../clearance")', hou.exprLanguage.Hscript)
    guards.parm("errormsg1").set(
        "Voxel Size is more than twice the Clearance. A coarse field rounds "
        "off the body and misreports which cloth is buried.")
    guards.parm("severity2").set("warn")
    guards.parm("enable2").setExpression(
        'detail("../report_before", "polish_beyond_band", 0) > 0',
        hou.exprLanguage.Hscript)
    guards.parm("errormsg2").set(
        '`detail("../report_before", "polish_beyond_band", 0)` cloth point(s) '
        "are buried deeper than the distance field reaches, so they have no "
        "way out and will not move. Raise Interior Band.")

    output = container.createNode("output", "output")
    output.setFirstInput(guards)
    output.setDisplayFlag(True)
    output.setRenderFlag(True)
    container.layoutChildren()


def interface(asset):
    """The parameters, in the order they get dialled in."""
    group = hou.ParmTemplateGroup()

    polish = hou.FolderParmTemplate("polish_folder", "Polish",
                                    folder_type=hou.folderType.Tabs)
    polish.addParmTemplate(hou.MenuParmTemplate(
        "units", "Geometry Is In",
        ("auto", "world", "template"),
        ("Auto (from the body's size)", "World units (cm)",
         "Template space (x0.01)"),
        default_value=0,
        help="Every distance below is in centimetres. Delivered caches are in "
             "centimetres; the templates solve at 0.01 scale. Auto reads it "
             "from the body: under 10 units across is template space."))
    polish.addParmTemplate(hou.StringParmTemplate(
        "body_pattern", "Body Pattern", 1,
        default_value=("*Body_Geo* *Sticky_Main_Bl* *fullbody_geo*",),
        help="Path patterns, space separated, picking the body out of input "
             "2. Only the body pushes cloth. Hero's body is Sticky_Main_Bl "
             "and the goalkeeper's fullbody_geo. Use * if input 2 is already "
             "the body. Matching nothing is an error."))
    polish.addParmTemplate(hou.FloatParmTemplate(
        "clearance", "Clearance (cm)", 1, default_value=(0.1,),
        min=0.0, max=1.0,
        help="How far outside the body cloth lands. Cloth closer than this is "
             "pushed out too."))
    polish.addParmTemplate(hou.IntParmTemplate(
        "passes", "Passes", 1, default_value=(3,), min=1, max=MAX_PASSES,
        min_is_strict=True, max_is_strict=True,
        help="Each pass re-measures from the corrected cloth. Blurring pulls "
             "the deepest points short of clear, so one pass never finishes."))
    polish.addParmTemplate(hou.IntParmTemplate(
        "smoothing", "Smoothing", 1, default_value=(6,), min=0, max=20,
        help="How far the correction spreads into the cloth around it, in "
             "blur iterations. Too little leaves a crease where moved cloth "
             "meets unmoved."))
    polish.addParmTemplate(hou.ToggleParmTemplate(
        "crevice_fallback", "Crevice Fallback", 1,
        help="Where the field has no clear way out (armpits), push along the "
             "cloth's normal. Measured on SQ25 it barely helps; crevices "
             "remain the known gap."))
    group.append(polish)

    field = hou.FolderParmTemplate("field_folder", "Distance Field",
                                   folder_type=hou.folderType.Tabs)
    field.addParmTemplate(hou.FloatParmTemplate(
        "voxel", "Voxel Size (cm)", 1, default_value=(0.2,),
        min=0.02, max=1.0,
        help="Resolution of the body's distance field. Warns above twice the "
             "clearance: at 0.4 the field reported -0.52 cm still buried "
             "where the truth was -0.01."))
    field.addParmTemplate(hou.IntParmTemplate(
        "band", "Interior Band (voxels)", 1, default_value=(24,),
        min=4, max=100,
        help="How deep inside the body the field reaches. Cloth buried deeper "
             "has no way out and does not move; the node warns when any is."))
    field.addParmTemplate(hou.ToggleParmTemplate(
        "verify_fine", "Check Result On A Finer Field", 1,
        help="Grades the result against a field at half the voxel size, so a "
             "coarse field cannot report its own mistakes as clean."))
    group.append(field)

    output = hou.FolderParmTemplate("output_folder", "Output",
                                    folder_type=hou.folderType.Tabs)
    output.addParmTemplate(hou.ToggleParmTemplate(
        "keep_diagnostics", "Keep Diagnostics", 1,
        help="Detail attributes: polish_buried_before/after, "
             "polish_worst_before/after, polish_moved, polish_max_move, "
             "polish_beyond_band, polish_unit_scale, and polish_jitter / "
             "polish_jitter_ratio when measured."))
    output.addParmTemplate(hou.ToggleParmTemplate(
        "highlight", "Highlight Points", 0,
        help="Colours the cloth: red still inside, yellow moved, grey "
             "untouched. Overwrites Cd -- for review, not delivery."))
    output.addParmTemplate(hou.ToggleParmTemplate(
        "update_v", "Update Velocity", 0,
        help="Adds the correction's change since the previous frame to v, so "
             "motion blur agrees with the moved cloth. Cooks the previous "
             "frame as well."))
    output.addParmTemplate(hou.ToggleParmTemplate(
        "measure_jitter", "Measure Jitter", 0,
        help="polish_jitter: how far the correction moves per frame, in "
             "scene units, over points corrected by more than 0.02 cm. "
             "polish_jitter_ratio: that against the correction's own size. "
             "Judge the absolute number against what a pixel covers at the "
             "camera. Cooks the previous frame as well."))
    group.append(output)

    notes = hou.FolderParmTemplate("notes_folder", "Notes",
                                   folder_type=hou.folderType.Tabs)
    notes.addParmTemplate(hou.LabelParmTemplate(
        "notes", "",
        column_labels=(
            "Input 1: the simulated cloth. Input 2: the character; the body",
            "is picked out of it by Body Pattern.",
            "",
            "Known gaps:",
            " - Crevices (armpits) are not fixed: the field has no way out.",
            " - It is cosmetic: corrected cloth no longer obeys the solver.",
            " - v goes stale unless Update Velocity is on.",
            "",
            "Hidden meshes: load the character with hidden meshes on when",
            "the body is hidden in Maya (the goalkeeper's is).",
            "",
            "Run folds before this, not after: folds can push cloth back in.",
        )))
    group.append(notes)

    asset.setParmTemplateGroup(group)


HELP = """= Cloth Penetration Polish =

\"\"\"Pushes simulated cloth back out of the body after the solve.\"\"\"

Vellum lets the body through the garment at its openings -- cuffs, collars,
shoulder caps. This moves cloth that is inside the body, or closer than the
clearance, out along the shortest way, without re-simulating.

The correction is stored, blurred into the surrounding cloth, then applied,
and the whole thing repeats for each pass. Moving buried points directly would
leave a crease.

@inputs

Cloth:
    The simulated garments. Every point may move.

Character:
    The character, or just the body. Body Pattern picks the body by path.

@parameters

Geometry Is In:
    Every distance is given in centimetres. Delivered caches are in
    centimetres; templates solve at 0.01 scale.

Body Pattern:
    Matching nothing is an error, not a silent no-op.

Voxel Size:
    Warns above twice the clearance.

Interior Band:
    Warns when cloth is buried deeper than the field reaches.

== Diagnostics ==

Detail attributes, so a batch can check the result: `polish_buried_before`,
`polish_buried_after`, `polish_worst_before`, `polish_worst_after`,
`polish_moved`, `polish_max_move`, `polish_beyond_band`, `polish_unit_scale`,
and with Measure Jitter on, `polish_jitter` and `polish_jitter_ratio`.

== Known gaps ==

* Crevices (armpits) are not fixed.
* It is cosmetic: corrected cloth no longer obeys the solver.
* `v` goes stale unless Update Velocity is on.
"""


def main():
    install_dir = (sys.argv[1] if len(sys.argv) > 1
                   else os.path.join(os.path.expanduser("~"), "Documents", "houdini22.0", "otls"))
    if not os.path.isdir(install_dir):
        os.makedirs(install_dir)
    destination = os.path.join(install_dir, "%s.hda" % NAME).replace("\\", "/")

    geo = hou.node("/obj").createNode("geo", "hda_build")
    for child in geo.children():
        child.destroy()
    container = geo.createNode("subnet", NAME)
    for child in container.children():
        child.destroy()
    build(container)

    asset = container.createDigitalAsset(
        name=NAME, hda_file_name=destination, description=LABEL,
        min_num_inputs=2, max_num_inputs=2, version=VERSION,
        ignore_external_references=True)
    interface(asset)

    definition = asset.type().definition()
    definition.updateFromNode(asset)
    definition.setParmTemplateGroup(asset.parmTemplateGroup())
    definition.addSection("Help", HELP)
    # Warnings from inside an asset only reach the asset node from the nodes
    # listed here.
    definition.addSection("MessageNodes", "guards")

    # Input labels live only in the dialog script.
    script = definition.sections()["DialogScript"]
    text = re.sub(r"\s*inputlabel\s+\d+\s+\"[^\"]*\"", "", script.contents())
    text = text.replace(
        "    help {",
        '    inputlabel\t1\t"Cloth"\n'
        '    inputlabel\t2\t"Character (body picked by Body Pattern)"\n'
        "    help {", 1)
    script.setContents(text)

    print("built %s" % destination)
    print("  name    %s" % NAME)
    print("  label   %s" % LABEL)
    print("  inputs  cloth, character")
    return destination


if __name__ == "__main__":
    main()
