"""Build and install the post-sim cloth folds HDA.

Adds fold and wrinkle detail to already-simulated cloth without re-solving.
Two decisions carry the whole thing; the rest is presentation:

* **Folds come from compression, not curvature and not plain noise.** Cloth
  wrinkles where it has more material than space. So each point's edges are
  compared against a reference shape, and only the compressed ones fold. That
  is what makes wrinkles appear and flatten with the motion instead of sitting
  there permanently.
* **The pattern is evaluated in rest space.** Sampling noise at world position
  means the fabric slides through a static field and the wrinkles boil. Sampled
  at the point's reference position, the pattern is glued to the material and
  travels with it.

Folds run *across* the direction of compression, so the direction matters as
much as the amount: for every point the most-compressed edge direction is
found, and the wave runs along it, putting ridges perpendicular to it.

Run under hython:  hython build_fold_hda.py [install_dir]
"""

from __future__ import annotations

import os
import sys

import hou

NAME = "cloth_post_folds"
LABEL = "Cloth Post Folds"
VERSION = "1.0"

# --- the network -----------------------------------------------------------

REFERENCE = """
// Bring the reference shape onto the cloth as an attribute, so every later
// stage can compare against it without a second input.
if (npoints(1) == npoints(0)) {
    v@rest = point(1, "P", @ptnum);
} else {
    // No usable reference: fall back to the cloth itself, which yields zero
    // compression everywhere and therefore no folds. Better a no-op than
    // folds driven by nonsense.
    v@rest = @P;
    if (@ptnum == 0) {
        warning("Reference geometry has %d points but the cloth has %d. "
                "They must match. No folds will be produced.",
                npoints(1), npoints(0));
    }
}
"""

STRAIN = """
// Compression is measured per edge against the reference, then reduced to
// two things: how much this point is compressed, and along which direction
// the compression is worst. Folds will run across that direction.
int nb[] = neighbours(0, @ptnum);
float total = 0.0;
int counted = 0;
float worst = 0.0;
vector worst_dir = {0, 0, 0};

foreach (int other; nb) {
    vector now = point(0, "P", other) - @P;
    vector was = point(0, "rest", other) - v@rest;
    float len_was = length(was);
    if (len_was < 1e-6) continue;
    float strain = (length(now) - len_was) / len_was;
    total += strain;
    counted += 1;
    if (strain < worst) {
        worst = strain;
        worst_dir = normalize(was);
    }
}

f@strain = counted > 0 ? total / float(counted) : 0.0;
f@compress = max(0.0, -f@strain);
v@folddir = worst_dir;
"""

FOLDS = """
float amount = f@compress * ch("gain");
float onset = ch("onset");
// Fade in over a small band so a fold grows out of the surface instead of
// switching on, which would pop as compression crosses the threshold.
float weight = smooth(onset, onset + max(ch("falloff"), 1e-4), amount);
f@foldmask = weight;
if (weight <= 0.0 || length(v@folddir) < 1e-6) return;

vector reference = v@rest * ch("scale");
float along = dot(reference, normalize(v@folddir));

// A wave along the compression direction puts ridges across it, which is how
// fabric actually bunches.
float ridge = sin(along * 6.2831853);

// Pure sine reads as corduroy, so break the regularity up in rest space.
float variation = noise(reference * ch("variation_scale")) * 2.0 - 1.0;
ridge *= 1.0 - ch("variation") + ch("variation") * (0.5 + 0.5 * variation);

if (ch("second_octave") > 0.0) {
    float finer = along * ch("octave_ratio");
    ridge += sin(finer * 6.2831853) * ch("second_octave");
}

float push = ch("amplitude") * weight * ridge;
float limit = ch("max_offset");
if (limit > 0.0) push = clamp(push, -limit, limit);

f@folddepth = push;
@P += normalize(@N) * push;
"""


# Every ch() a wrangle's VEX refers to needs a matching parameter on the node.
# The UI creates those with its "Create Parameters" button; building the asset
# in script means adding them by hand or the expressions have nothing to bind.
WRANGLE_PARMS = ("amplitude", "scale", "variation", "variation_scale",
                 "second_octave", "octave_ratio", "gain", "onset",
                 "falloff", "max_offset")


def add_spare_floats(node, names):
    group = node.parmTemplateGroup()
    for name in names:
        if node.parm(name) is None:
            group.append(hou.FloatParmTemplate(name, name, 1,
                                               default_value=(0.0,)))
    node.setParmTemplateGroup(group)


def build(container):
    """Wire the asset's guts. Returns the output node."""
    # A subnet exposes its inputs as indirect inputs rather than as nodes.
    indirect = container.indirectInputs()
    cloth_in, rest_in = indirect[0], indirect[1]

    # A second input is the better reference when one exists with matching
    # point order, but it often does not: a template that subdivides before
    # solving leaves the simulated cache with four times the points of the
    # garment it came from. So the default reference is a frame of the cloth
    # itself, which always matches.
    held = container.createNode("timeshift", "reference_frame")
    held.setFirstInput(cloth_in)
    held.parm("frame").deleteAllKeyframes()

    pick = container.createNode("switch", "reference_source")
    pick.setInput(0, held)
    pick.setInput(1, rest_in)

    reference = container.createNode("attribwrangle", "carry_reference")
    reference.setInput(0, cloth_in)
    reference.setInput(1, pick)
    reference.parm("class").set(2)
    reference.parm("snippet").set(REFERENCE)

    normals = container.createNode("normal", "surface_normals")
    normals.setFirstInput(reference)
    normals.parm("type").set(0)

    strain = container.createNode("attribwrangle", "measure_compression")
    strain.setFirstInput(normals)
    strain.parm("class").set(2)
    strain.parm("snippet").set(STRAIN)

    # Compression from a single frame is noisy at the polygon scale; a little
    # blur turns it into the broad areas of bunching that actually fold.
    calm = container.createNode("attribblur", "spread_compression")
    calm.setFirstInput(strain)
    calm.parm("attributes").set("compress folddir")
    calm.parm("iterations").set(3)

    folds = container.createNode("attribwrangle", "apply_folds")
    folds.setFirstInput(calm)
    folds.parm("class").set(2)
    folds.parm("snippet").set(FOLDS)
    add_spare_floats(folds, WRANGLE_PARMS)

    relax = container.createNode("smooth", "relax")
    relax.setFirstInput(folds)

    reshade = container.createNode("normal", "rebuild_normals")
    reshade.setFirstInput(relax)
    reshade.parm("type").set(1)

    tidy = container.createNode("attribdelete", "tidy")
    tidy.setFirstInput(reshade)
    tidy.parm("ptdel").set("rest strain folddir")

    output = container.createNode("output", "output")
    output.setFirstInput(tidy)
    output.setDisplayFlag(True)
    output.setRenderFlag(True)
    container.layoutChildren()
    return folds, calm, relax, tidy, held, pick


def interface(asset):
    """The parameters, grouped so the order matches how it gets dialled in."""
    group = hou.ParmTemplateGroup()

    shape = hou.FolderParmTemplate("shape_folder", "Fold Shape",
                                   folder_type=hou.folderType.Tabs)
    shape.addParmTemplate(hou.FloatParmTemplate(
        "amplitude", "Amplitude", 1, default_value=(0.05,),
        min=0.0, max=0.5,
        help="How far a fold lifts off the surface, in scene units."))
    shape.addParmTemplate(hou.FloatParmTemplate(
        "scale", "Fold Scale", 1, default_value=(0.25,), min=0.01, max=2.0,
        help="Ridges per unit across the cloth. Higher is finer wrinkles."))
    shape.addParmTemplate(hou.FloatParmTemplate(
        "variation", "Irregularity", 1, default_value=(0.5,), min=0.0, max=1.0,
        help="Breaks up the regularity. At zero the folds read as corduroy."))
    shape.addParmTemplate(hou.FloatParmTemplate(
        "variation_scale", "Irregularity Scale", 1, default_value=(0.1,),
        min=0.01, max=1.0))
    shape.addParmTemplate(hou.FloatParmTemplate(
        "second_octave", "Fine Detail", 1, default_value=(0.25,),
        min=0.0, max=1.0,
        help="Strength of a second, finer set of wrinkles laid over the first."))
    shape.addParmTemplate(hou.FloatParmTemplate(
        "octave_ratio", "Fine Detail Ratio", 1, default_value=(3.0,),
        min=1.0, max=8.0))
    group.append(shape)

    source = hou.FolderParmTemplate("source_folder", "Reference",
                                    folder_type=hou.folderType.Tabs)
    source.addParmTemplate(hou.MenuParmTemplate(
        "reference_source", "Compare Against",
        ("0", "1"), ("A frame of the cloth", "Second input"),
        default_value=0,
        help="Compression is measured against this. The second input needs "
             "matching point order, which a subdivided solve will not have."))
    source.addParmTemplate(hou.FloatParmTemplate(
        "reference_frame", "Reference Frame", 1, default_value=(1.0,),
        min=1.0, max=200.0,
        help="Which frame of the cloth to treat as uncompressed."))
    group.append(source)

    where = hou.FolderParmTemplate("where_folder", "Where They Form",
                                   folder_type=hou.folderType.Tabs)
    where.addParmTemplate(hou.FloatParmTemplate(
        "gain", "Compression Gain", 1, default_value=(8.0,), min=0.0, max=40.0,
        help="Multiplies measured compression. Raise it if the cloth barely "
             "compresses and you still want folds."))
    where.addParmTemplate(hou.FloatParmTemplate(
        "onset", "Onset", 1, default_value=(0.05,), min=0.0, max=1.0,
        help="Compression below this produces no fold at all."))
    where.addParmTemplate(hou.FloatParmTemplate(
        "falloff", "Onset Softness", 1, default_value=(0.25,),
        min=0.001, max=1.0,
        help="Width of the fade above onset. Too narrow and folds pop on."))
    where.addParmTemplate(hou.IntParmTemplate(
        "compression_blur", "Compression Blur", 1, default_value=(3,),
        min=0, max=20,
        help="Smooths the compression measurement into broad areas of "
             "bunching. Raw per-edge compression is too noisy to fold on."))
    group.append(where)

    limits = hou.FolderParmTemplate("limits_folder", "Limits",
                                    folder_type=hou.folderType.Tabs)
    limits.addParmTemplate(hou.FloatParmTemplate(
        "max_offset", "Max Offset", 1, default_value=(0.0,), min=0.0, max=1.0,
        help="Clamp on displacement, in scene units. Zero means no clamp."))
    limits.addParmTemplate(hou.FloatParmTemplate(
        "relax", "Relax", 1, default_value=(0.2,), min=0.0, max=1.0,
        help="Smooths the result, taking the edge off faceting introduced "
             "by the displacement. Zero leaves it untouched."))
    limits.addParmTemplate(hou.ToggleParmTemplate(
        "keep_attribs", "Keep Working Attributes", 0,
        help="Leaves strain, compress and folddir on the geometry for "
             "inspection. Off for delivery."))
    group.append(limits)

    note = hou.FolderParmTemplate("note_folder", "Notes",
                                  folder_type=hou.folderType.Tabs)
    note.addParmTemplate(hou.LabelParmTemplate(
        "note1", "",
        column_labels=(
            "Input 1 is the cloth. Input 2 is a reference shape with matching",
            "point order -- the same garment without the cloth solve.",
            "",
            "Displacing cloth can push it into the body. Run the penetration",
            "polish after this, not before.",
        )))
    group.append(note)

    asset.setParmTemplateGroup(group)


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
    folds, calm, relax, tidy, held, pick = build(container)

    asset = container.createDigitalAsset(
        name=NAME, hda_file_name=destination, description=LABEL,
        min_num_inputs=1, max_num_inputs=2, version=VERSION,
        ignore_external_references=True)
    definition = asset.type().definition()
    definition.setExtraFileOption("OnCreated/IsPython", True)

    interface(asset)

    # Point the guts at the interface.
    inside = {n.name(): n for n in asset.children()}
    for parm in WRANGLE_PARMS:
        inside["apply_folds"].parm(parm).setExpression(
            'ch("../%s")' % parm, hou.exprLanguage.Hscript)
    inside["spread_compression"].parm("iterations").setExpression(
        'ch("../compression_blur")', hou.exprLanguage.Hscript)
    inside["relax"].parm("strength").setExpression(
        'ch("../relax")', hou.exprLanguage.Hscript)
    inside["reference_frame"].parm("frame").setExpression(
        'ch("../reference_frame")', hou.exprLanguage.Hscript)
    inside["reference_source"].parm("input").setExpression(
        'ch("../reference_source")', hou.exprLanguage.Hscript)
    inside["tidy"].parm("ptdel").setExpression(
        'ch("../keep_attribs") ? "" : "rest strain folddir"',
        hou.exprLanguage.Hscript)

    # The interface has to be stored on the definition, not just on the
    # instance in this session, or a freshly created node has no parameters.
    asset.type().definition().updateFromNode(asset)
    asset.type().definition().setParmTemplateGroup(asset.parmTemplateGroup())

    print("built %s" % destination)
    print("  name    %s" % NAME)
    print("  label   %s" % LABEL)
    print("  inputs  cloth, reference shape")
    print("  parms   %d in %d tabs"
          % (sum(1 for p in asset.parms()), 4))
    return destination


if __name__ == "__main__":
    main()
