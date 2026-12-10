"""Build and install the garment layer polish HDA.

Pushes each garment back outside the garments it is worn over, after the
point-deformed hi-res has been polished against the body. The proxy sim keeps
the layers apart, but the hi-res deformed onto it does not: a T-shirt over
pants lets the waistband through wherever the two proxies ran close.

Input 1 is the body, the innermost layer, which never moves. Inputs 2 to 5 are
the garments from the inside out, and each comes out on its own output. What
carries the result:

* **Only the layer that belongs on top moves, and only outward.** Where the
  pants come through the T-shirt it is the T-shirt that is lifted over them,
  never the pants pressed in. Moving outward cannot put cloth into the body,
  and the inner layer -- already polished against the body -- is left alone.
* **Outward is decided by the body, not by the cloth's normals.** Garments
  arrive with normals facing every way (on Captain, 12% of the pants' faced the
  body), so each layer's surface normal is turned to point away from the body
  before anything is measured against it.
* **Only where one layer lies over the other.** Past the edge of a layer the
  nearest point on it is on the rim, and the offset runs along the cloth
  rather than through it; those points are left alone, so a shirt hem below
  the waistband is not pulled onto it.
* **Tucked in reverses it.** A mask on a garment (Tuck Mask) marks where it is
  tucked under the layers inside it; there the inner layer is the one lifted.
* **Blur the push, not the geometry, and repeat** -- as the penetration polish
  does. Each pass measures again from the corrected layers.

Run under hython:  hython build_layer_polish_hda.py [install_dir]
"""

from __future__ import annotations

import os
import re
import sys

import hou

NAME = "cloth_layer_polish"
LABEL = "Cloth Layer Polish"
VERSION = "1.0"
MAX_LAYERS = 4
MAX_PASSES = 8

# Every distance on the interface is in centimetres. This is what they are
# multiplied by to reach the geometry's own units.
SCALE = 'detail("../unit_scale", "lp_unit_scale", 0)'

# --- the network -----------------------------------------------------------

BODY_FILTER = """
// Keep only the body. A collider carries what is worn over the clothes too --
// Captain's belt sits outside the pants -- and "away from the nearest body"
// measured from a belt points into the pants, which turns every garment under
// it inside out. A body without paths is taken whole.
if (!hasprimattrib(0, "path")) return;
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
// across is in template space. Measured over the points the polygons use, so
// a blasted collider's leftover points do not count.
if (nprimitives(0) == 0) {
    error("No body on input 1: nothing there, or nothing matching Body "
          "Pattern '%s'. The body decides which way is out, so the layers "
          "cannot be ordered without it.", chs("../body_pattern"));
}
int nv = nvertices(0);
vector lo = set(1e30, 1e30, 1e30);
vector hi = -lo;
for (int i = 0; i < nv; i++) {
    vector p = point(0, "P", vertexpoint(0, i));
    lo = min(lo, p);
    hi = max(hi, p);
}
int mode = chi("../units");
float scale = 1.0;
if (mode == 2) {
    scale = 0.01;
} else if (mode == 0) {
    vector size = hi - lo;
    scale = max(size) < 10.0 ? 0.01 : 1.0;
}
f@lp_unit_scale = scale;
"""

PACKED = """
// Alembics load packed or unpacked depending on the reader. Unpacking is only
// done when needed: the Unpack SOP warns on every cook of plain geometry.
string kind = nprimitives(0) > 0 ? primintrinsic(0, "typename", 0) : "";
i@lp_packed = startswith(kind, "Packed") || kind == "AlembicRef";
"""

NORMAL_CLASS = """
// Remember where the garment kept its normals, so they are rebuilt the same
// way and a garment without normals does not gain any.
i@lp_nclass = hasvertexattrib(0, "N") ? 2 : (haspointattrib(0, "N") ? 1 : 0);
"""

TAG_PRIMS = """
i@lp_layer = chi("layer");
"""

TAG_POINTS = """
i@lp_lay = chi("layer");
v@lp_rest = @P;
// Tucked: a float attribute or a point group of that name. Where it is set,
// this garment goes under the layers inside it instead of over them.
string mask = chs("../tuck_mask");
f@lp_tuck = 0.0;
if (mask != "") {
    if (haspointattrib(0, mask)) {
        f@lp_tuck = point(0, mask, @ptnum);
    } else {
        f@lp_tuck = inpointgroup(0, mask, @ptnum);
    }
}
"""

MEASURE = """
// A surface of another layer, turned to face away from the body.
vector facing_out(vector at; int prim; vector uv) {
    vector up = prim_normal(1, prim, uv.x, uv.y);
    int bprim;
    vector buv;
    xyzdist(2, at, bprim, buv);
    if (dot(up, at - primuv(2, "P", bprim, buv)) < 0.0) up = -up;
    return up;
}

// Walk a ray through one layer, counting the surfaces that face along it
// (sense 1: ones the start is underneath) or against it (sense -1: ones it
// is above). With tucked set, only where that layer is tucked in counts:
// an outer layer is only to be gone over there. Returns the distance to the
// last of them, or with first set to the first; -1 when there is none.
float underneath(string layer; vector from; vector dir; float reach;
                 float eps; int first; float sense; int tucked) {
    float found = -1.0;
    float travelled = eps;
    for (int step = 0; step < 32; step++) {
        float left = reach - travelled;
        if (left <= 0.0) break;
        vector hit, uvw;
        int prim = intersect(1, layer, from + dir * travelled, dir * left,
                             hit, uvw);
        if (prim < 0) break;
        float t = distance(from, hit);
        int counts = !tucked || primuv(1, "lp_tuck", prim, uvw) >= 0.5;
        if (counts && sense * dot(facing_out(hit, prim, uvw), dir) > 0.0) {
            found = t;
            if (first) break;
        }
        travelled = t + eps;
    }
    return found;
}

int me = chi("layer");
float gap = chf("gap");
float reach = chf("max_depth");
float eps = chf("eps");

// 0 clear, 1 behind another layer, 2 in front but closer than the gap.
i@lp_state = 0;
i@lp_me = me;
f@lp_s = 1e9;
v@lp_fix = {0, 0, 0};

// Out, for this point: its own normal, turned away from the body.
vector out = v@lp_N;
if (length(out) < 1e-6) return;
out = normalize(out);
int bprim;
vector buv;
xyzdist(2, @P, bprim, buv);
if (dot(out, @P - primuv(2, "P", bprim, buv)) < 0.0) out = -out;

float need = 0.0;
for (int other = 1; other <= %(layers)d; other++) {
    if (other == me) continue;
    string layer = sprintf("@lp_layer=%%d", other);

    // The outer of the two belongs outside, unless it is tucked in. That is
    // decided where the two meet, not by whichever of its points is nearest:
    // near the edge of a tuck, the shirt hanging loose above is not to be
    // climbed over just because the tucked part is close by.
    if (other < me && f@lp_tuck >= 0.5) continue;    // tucked under it here
    int tucked = other > me;                          // over it only where tucked

    // Every surface of that layer the ray out passes through on its way is
    // one this point is underneath -- a waistband lining as much as the
    // waistband -- so it goes past the last of them. Surfaces facing the
    // point, like a thigh beside a sleeve, say it is in front, and do not
    // count.
    float behind = underneath(layer, @P, out, reach, eps, 0, 1.0, tucked);
    vector lift = out;
    if (behind < 0.0) {
        // A ray can pass beside something narrow -- a belt loop -- so the
        // nearest point of that layer gets the last word. Only where this
        // point lies over it: past its edge the offset runs along the cloth.
        int prim;
        vector uv;
        float dist = xyzdist(1, layer, @P, prim, uv, reach);
        if (prim >= 0 && (!tucked || primuv(1, "lp_tuck", prim, uv) >= 0.5)) {
            vector at = primuv(1, "P", prim, uv);
            vector up = facing_out(at, prim, uv);
            float depth = -dot(@P - at, up);
            if (depth > eps && depth >= chf("over") * dist) {
                behind = depth;
                lift = up;
            }
        }
    }
    // Something narrow can come through the middle of a face with every
    // corner clear of it. Any edge that passes through the other layer is
    // such a crossing; how far that layer stands proud of the edge there is
    // how far this end of it has to rise. Each point takes the half of the
    // edge nearest it, so every edge is looked at once from each end.
    foreach (int next; neighbours(0, @ptnum)) {
        vector half = (vector(point(0, "P", next)) - @P) * 0.5;
        float along = 0.0;
        for (int step = 0; step < 4; step++) {
            vector hit, uvw;
            int prim = intersect(1, layer, @P + half * along, half * (1.0 - along),
                                 hit, uvw);
            if (prim < 0) break;
            along = min(1.0, distance(@P, hit) / max(length(half), 1e-9) + 0.01);
            if (tucked && primuv(1, "lp_tuck", prim, uvw) < 0.5) {
                if (along >= 1.0) break;
                continue;
            }
            // A single sheet standing out from the layer -- a belt loop --
            // has nothing above the hit to walk to, so its own points say
            // how far it stands above this one.
            float proud = underneath(layer, hit, out, reach, eps, 0, 1.0,
                                     tucked);
            if (proud >= 0.0) proud += dot(hit - @P, out);
            foreach (int near; pcfind(1, "P", hit, chf("near"), 64)) {
                if (point(1, "lp_lay", near) != other) continue;
                if (tucked && float(point(1, "lp_tuck", near)) < 0.5) continue;
                proud = max(proud, dot(vector(point(1, "P", near)) - @P, out));
            }
            if (proud > eps && proud > behind) {
                behind = proud;
                lift = out;
            }
            if (along >= 1.0) break;
        }
    }

    float amount = 0.0;
    int state = 0;
    float s = 1e9;
    if (behind >= 0.0) {
        amount = behind + gap;
        state = 1;
        s = -behind;
    } else if (gap > 0.0) {
        // In front: is that layer closer beneath it than the gap?
        float below = underneath(layer, @P, -out, gap, eps, 1, -1.0, tucked);
        if (below < 0.0) continue;
        amount = gap - below;
        state = 2;
        s = below;
    } else {
        continue;
    }
    f@lp_s = min(f@lp_s, s);
    if (amount > need) {
        need = amount;
        v@lp_fix = (state == 1 ? lift : out) * amount;
        i@lp_state = state;
    }
}
"""

APPLY = """
// Never further than Max Move from where the garment came in. Two layers
// that each belong on top somewhere -- either side of a tuck boundary that
// does not follow the waistband -- can lift each other pass after pass.
vector moved = @P + v@lp_fix - v@lp_rest;
float most = chf("max_move");
if (length(moved) > most) moved = normalize(moved) * most;
@P = v@lp_rest + moved;
v@lp_fix = {0, 0, 0};
"""

COUNT = """
// Over every layer: points behind a layer they belong outside, points in
// front but inside the gap, and how far behind the worst one is.
int n = npoints(0);
int behind = 0;
int close = 0;
float deepest = 0.0;
int by_layer[] = array(0, 0, 0, 0);
for (int i = 0; i < n; i++) {
    int state = point(0, "lp_state", i);
    if (state == 1) {
        behind += 1;
        deepest = max(deepest, -point(0, "lp_s", i));
        int layer = point(0, "lp_me", i);
        if (layer >= 1 && layer <= 4) by_layer[layer - 1] += 1;
    }
    close += state == 2;
}
"""

REPORT_BEFORE = COUNT + """
i@lp_behind_before = behind;
i@lp_close_before = close;
f@lp_deepest_before = deepest;
i[]@lp_behind_before_by_layer = by_layer;
"""

REPORT_AFTER = COUNT + """
int moved = 0;
float largest = 0.0;
float eps = chf("eps");
for (int i = 0; i < n; i++) {
    vector now = point(0, "P", i);
    vector was = point(1, "P", i);
    float move = length(now - was);
    if (move > eps) moved += 1;
    largest = max(largest, move);
}
i@lp_behind_after = behind;
i@lp_close_after = close;
f@lp_deepest_after = deepest;
i[]@lp_behind_after_by_layer = by_layer;
i@lp_moved = moved;
f@lp_max_move = largest;
i@lp_points = n;
i@lp_layers = nuniqueval(0, "primitive", "lp_layer");
f@lp_unit_scale = chf("unit_scale");
// Carried over from the first pass, so the report is one place.
i@lp_behind_before = detail(2, "lp_behind_before", 0);
i@lp_close_before = detail(2, "lp_close_before", 0);
f@lp_deepest_before = detail(2, "lp_deepest_before", 0);
i[]@lp_behind_before_by_layer = detail(2, "lp_behind_before_by_layer");
"""

DIAGNOSTICS = """
// Every output carries the whole report, so any one of them can be checked.
if (!chi("../keep_diagnostics")) return;
foreach (string name; split("lp_behind_before lp_behind_after lp_close_before "
                            "lp_close_after lp_moved lp_points lp_layers")) {
    int value = detail(1, name, 0);
    setdetailattrib(0, name, value);
}
foreach (string name; split("lp_deepest_before lp_deepest_after lp_max_move "
                            "lp_unit_scale")) {
    float value = detail(1, name, 0);
    setdetailattrib(0, name, value);
}
i[]@lp_behind_before_by_layer = detail(1, "lp_behind_before_by_layer");
i[]@lp_behind_after_by_layer = detail(1, "lp_behind_after_by_layer");
"""

HIGHLIGHT = """
// Red: still behind a layer it belongs outside. Yellow: moved. Grey: untouched.
vector was = point(1, "P", @ptnum);
float move = length(@P - was);
if (i@lp_state == 1) {
    v@Cd = {1, 0, 0};
} else if (move > chf("eps")) {
    v@Cd = {1, 0.85, 0};
} else {
    v@Cd = {0.6, 0.6, 0.6};
}
"""

WORKING_POINT_ATTRIBS = ("lp_N lp_lay lp_rest lp_tuck lp_fix lp_state lp_s "
                         "lp_me")


def wrangle(parent, name, snippet, run_over, *inputs):
    node = parent.createNode("attribwrangle", name)
    for index, source in enumerate(inputs):
        if source is not None:
            node.setInput(index, source)
    node.parm("class").set(run_over)     # 0 detail, 1 primitive, 2 point
    node.parm("snippet").set(snippet)
    return node


def spare_float(node, name, expression):
    group = node.parmTemplateGroup()
    group.append(hou.FloatParmTemplate(name, name, 1))
    node.setParmTemplateGroup(group)
    node.parm(name).setExpression(expression, hou.exprLanguage.Hscript)


def spare_int(node, name, value):
    group = node.parmTemplateGroup()
    group.append(hou.IntParmTemplate(name, name, 1))
    node.setParmTemplateGroup(group)
    node.parm(name).set(value)


def unpack_if_packed(container, name, source):
    check = wrangle(container, "%s_packed" % name, PACKED, 0, source)
    unpack = container.createNode("unpack", "unpack_%s" % name)
    unpack.setFirstInput(check)
    pick = container.createNode("switch", "%s_geometry" % name)
    pick.setInput(0, check)
    pick.setInput(1, unpack)
    pick.parm("input").setExpression(
        'detail("../%s_packed", "lp_packed", 0)' % name,
        hou.exprLanguage.Hscript)
    return pick


def merge_all(container, name, sources):
    merge = container.createNode("merge", name)
    for index, source in enumerate(sources):
        merge.setInput(index, source)
    return merge


def measure_node(container, name, layer, source, reference, body):
    # The point's own normal says which way is out for it; the body only
    # turns it the right way round. Under its own name, so the garment's N
    # is not overwritten on the way through, and the override is what makes
    # the Normal SOP use the name.
    normals = container.createNode("normal", "normals_%s" % name)
    normals.setFirstInput(source)
    normals.parm("type").set(0)
    normals.parm("overridenormal").set(1)
    normals.parm("normalattrib").set("lp_N")
    measure = wrangle(container, name, MEASURE % {"layers": MAX_LAYERS}, 2,
                      normals, reference, body)
    spare_int(measure, "layer", layer)
    spare_float(measure, "gap", 'ch("../gap") * %s' % SCALE)
    spare_float(measure, "max_depth", 'ch("../max_depth") * %s' % SCALE)
    spare_float(measure, "eps", "0.02 * %s" % SCALE)
    # How much of the offset to the nearest point must run through the other
    # layer, rather than along it, for the point to count as over that layer.
    spare_float(measure, "over", "0.8")
    # How far round an edge crossing the other layer's points are read to
    # find how far it stands proud there.
    spare_float(measure, "near", "2 * %s" % SCALE)
    return measure


def build(container):
    """Wire the asset's guts. Expressions refer to the asset's parameters."""
    indirect = container.indirectInputs()
    body_in = indirect[0]

    # --- the body: units, and which way is out ----------------------------
    body = unpack_if_packed(container, "body", body_in)
    body = wrangle(container, "body_only", BODY_FILTER, 1, body)
    scale = wrangle(container, "unit_scale", UNIT_SCALE, 0, body)

    # --- the garments, tagged with their place in the stack ---------------
    tagged = []
    classes = []
    for layer in range(1, MAX_LAYERS + 1):
        name = "layer%d" % layer
        garment = unpack_if_packed(container, name, indirect[layer])
        nclass = wrangle(container, "%s_normal_class" % name, NORMAL_CLASS, 0,
                         garment)
        prims = wrangle(container, "%s_tag" % name, TAG_PRIMS, 1, nclass)
        spare_int(prims, "layer", layer)
        points = wrangle(container, "%s_tuck" % name, TAG_POINTS, 2, prims)
        spare_int(points, "layer", layer)
        tagged.append(points)
        classes.append(nclass)

    # --- the passes ---------------------------------------------------------
    streams = list(tagged)
    for index in range(1, MAX_PASSES + 1):
        # Every layer is measured against where the others stood at the end
        # of the last pass.
        reference = merge_all(container, "layers_%d" % index, streams)
        moved = []
        measures = []
        for layer in range(1, MAX_LAYERS + 1):
            name = "layer%d_%d" % (layer, index)
            measure = measure_node(container, "measure_%s" % name, layer,
                                   streams[layer - 1], reference, scale)
            measures.append(measure)
            blur = container.createNode("attribblur", "spread_%s" % name)
            blur.setFirstInput(measure)
            blur.parm("attributes").set("lp_fix")
            blur.parm("iterations").setExpression('ch("../smoothing")',
                                                  hou.exprLanguage.Hscript)
            apply_fix = wrangle(container, "apply_%s" % name, APPLY, 2, blur)
            spare_float(apply_fix, "max_move", 'ch("../max_move") * %s' % SCALE)
            if index == 1:
                moved.append(apply_fix)
                continue
            # Passes past the requested count are switched around, so they
            # cost nothing: a switch only cooks the input it selects.
            gate = container.createNode("switch", "pass_%s" % name)
            gate.setInput(0, streams[layer - 1])
            gate.setInput(1, apply_fix)
            gate.parm("input").setExpression('ch("../passes") >= %d' % index,
                                             hou.exprLanguage.Hscript)
            moved.append(gate)
        if index == 1:
            report_before = wrangle(
                container, "report_before", REPORT_BEFORE, 0,
                merge_all(container, "measured_1", measures))
        streams = moved

    # --- verification: measured again, moving nothing ----------------------
    reference = merge_all(container, "layers_final", streams)
    finals = [measure_node(container, "final_measure_layer%d" % layer, layer,
                           streams[layer - 1], reference, scale)
              for layer in range(1, MAX_LAYERS + 1)]
    report_after = wrangle(container, "report_after", REPORT_AFTER, 0,
                           merge_all(container, "measured_final", finals),
                           merge_all(container, "layers_before", tagged))
    spare_float(report_after, "eps", "0.01 * %s" % SCALE)
    spare_float(report_after, "unit_scale", SCALE)
    report_after.setInput(2, report_before)

    # Warnings raised inside an asset stay inside it unless they come from a
    # node listed in the asset's Message Nodes. Every output reads the report
    # through this node, so it cooks whichever output is used.
    after = 'detail("../report_after", "%s", 0)'
    messages = (
        ("warn", "%s == 0" % (after % "lp_layers"),
         "No garments are wired. Inputs 2 to 5 take the garments, from the "
         "inside out."),
        ("warn", "%s > 0" % (after % "lp_behind_after"),
         "`%s` point(s) are still behind a layer they belong outside. Raise "
         "Passes or Max Depth, or lower Smoothing."
         % (after % "lp_behind_after")),
    )
    guards = container.createNode("error", "guards")
    guards.setFirstInput(report_after)
    guards.parm("numerror").set(len(messages))
    for number, (severity, condition, text) in enumerate(messages, 1):
        guards.parm("severity%d" % number).set(severity)
        guards.parm("enable%d" % number).setExpression(
            condition, hou.exprLanguage.Hscript)
        guards.parm("errormsg%d" % number).set(text)

    # --- delivery: one output per garment -----------------------------------
    for layer in range(1, MAX_LAYERS + 1):
        name = "layer%d" % layer
        final = finals[layer - 1]
        colour = wrangle(container, "highlight_%s" % name, HIGHLIGHT, 2,
                         final, tagged[layer - 1])
        spare_float(colour, "eps", "0.01 * %s" % SCALE)
        show = container.createNode("switch", "show_highlight_%s" % name)
        show.setInput(0, final)
        show.setInput(1, colour)
        show.parm("input").setExpression('ch("../highlight")',
                                         hou.exprLanguage.Hscript)

        point_normals = container.createNode("normal",
                                             "point_normals_%s" % name)
        point_normals.setFirstInput(show)
        point_normals.parm("type").set(0)
        vertex_normals = container.createNode("normal",
                                              "vertex_normals_%s" % name)
        vertex_normals.setFirstInput(show)
        vertex_normals.parm("type").set(1)
        normals = container.createNode("switch", "rebuild_normals_%s" % name)
        normals.setInput(0, show)
        normals.setInput(1, point_normals)
        normals.setInput(2, vertex_normals)
        normals.parm("input").setExpression(
            'detail("../%s_normal_class", "lp_nclass", 0)' % name,
            hou.exprLanguage.Hscript)

        tidy = container.createNode("attribdelete", "tidy_%s" % name)
        tidy.setFirstInput(normals)
        tidy.parm("ptdel").set(WORKING_POINT_ATTRIBS)
        tidy.parm("primdel").set("lp_layer")
        tidy.parm("dtldel").set("lp_*")

        report = wrangle(container, "diagnostics_%s" % name, DIAGNOSTICS, 0,
                         tidy, guards)

        output = container.createNode("output", "output_%s" % name)
        output.setFirstInput(report)
        output.parm("outputidx").set(layer - 1)
        if layer == 1:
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
             "1. Only the body: a belt or anything else worn over the "
             "clothes would turn the garments under it inside out. Use * if "
             "input 1 is already the body. Matching nothing is an error."))
    polish.addParmTemplate(hou.FloatParmTemplate(
        "gap", "Gap (cm)", 1, default_value=(0.2,), min=0.0, max=2.0,
        help="How far outside the layer beneath a garment ends up. Points "
             "in front but closer than this are lifted too."))
    polish.addParmTemplate(hou.FloatParmTemplate(
        "max_depth", "Max Depth (cm)", 1, default_value=(3.0,),
        min=0.5, max=10.0,
        help="How far behind another layer a point is still taken as having "
             "come through it. Further than this, the two are treated as "
             "unrelated cloth and left alone."))
    polish.addParmTemplate(hou.FloatParmTemplate(
        "max_move", "Max Move (cm)", 1, default_value=(2.0,),
        min=0.1, max=10.0,
        help="The furthest any point may end up from where it came in. A "
             "guard: two layers that each belong on top somewhere -- either "
             "side of a Tuck Mask that does not end at the waistband -- can "
             "lift each other pass after pass."))
    polish.addParmTemplate(hou.IntParmTemplate(
        "passes", "Passes", 1, default_value=(6,), min=1, max=MAX_PASSES,
        min_is_strict=True, max_is_strict=True,
        help="Each pass measures again from the corrected layers. Blurring "
             "pulls the deepest points short, so one pass never finishes."))
    polish.addParmTemplate(hou.IntParmTemplate(
        "smoothing", "Smoothing", 1, default_value=(4,), min=0, max=20,
        help="How far the lift spreads into the cloth around it, in blur "
             "iterations. Too little leaves a crease."))
    polish.addParmTemplate(hou.StringParmTemplate(
        "tuck_mask", "Tuck Mask", 1, default_value=("tucked",),
        help="A float point attribute or point group on a garment. Where it "
             "is set (over 0.5), that garment is tucked under the layers "
             "inside it, and they are lifted over it instead. Paint it on "
             "the part of the shirt inside the pants, ending at the "
             "waistband: a boundary out on the fabric leaves the two layers "
             "lifting each other."))
    group.append(polish)

    output = hou.FolderParmTemplate("output_folder", "Output",
                                    folder_type=hou.folderType.Tabs)
    output.addParmTemplate(hou.ToggleParmTemplate(
        "keep_diagnostics", "Keep Diagnostics", 1,
        help="Detail attributes on every output: lp_behind_before/after "
             "(and _by_layer), lp_close_before/after, "
             "lp_deepest_before/after, lp_moved, lp_max_move, lp_layers, "
             "lp_unit_scale."))
    output.addParmTemplate(hou.ToggleParmTemplate(
        "highlight", "Highlight Points", 0,
        help="Colours each garment: red still behind a layer it belongs "
             "outside, yellow moved, grey untouched. Overwrites Cd -- for "
             "review."))
    group.append(output)

    notes = hou.FolderParmTemplate("notes_folder", "Notes",
                                   folder_type=hou.folderType.Tabs)
    notes.addParmTemplate(hou.LabelParmTemplate(
        "notes", "",
        column_labels=(
            "Input 1: the body. Inputs 2-5: garments, inside out.",
            "Output N is the garment from input N+1.",
            "",
            "Put it after Cloth Penetration Polish: the body comes first.",
            "",
            "Only the layer that belongs on top moves, and only outward.",
            "Each frame is fixed on its own; v is left as it came in.",
        )))
    group.append(notes)

    asset.setParmTemplateGroup(group)


HELP = """= Cloth Layer Polish =

\"\"\"Pushes each garment back outside the garments it is worn over.\"\"\"

The proxy sim keeps the layers apart; the hi-res deformed onto it does not.
Where an inner garment comes through an outer one, the outer one is lifted
over it, by the Gap. The inner garment never moves, and nothing moves inward.

@inputs

Body:
    The body, or the whole collider: Body Pattern picks the body out of it by
    path. It never moves; it decides which way is out.

Layer 1 - 4:
    The garments, from the inside out: pants before the T-shirt.

@outputs

Layer 1 - 4:
    Each garment, corrected, in the order it came in.

@parameters

Gap:
    How far outside the layer beneath a garment ends up.

Max Depth:
    How far behind another layer a point can be and still count as having
    come through it.

Tuck Mask:
    Where a garment carries this attribute or group, it is tucked under the
    layers inside it, and they are lifted over it instead.

== Diagnostics ==

Detail attributes on every output: `lp_behind_before`, `lp_behind_after`,
`lp_behind_before_by_layer`, `lp_behind_after_by_layer`, `lp_close_before`,
`lp_close_after`, `lp_deepest_before`, `lp_deepest_after`, `lp_moved`,
`lp_max_move`, `lp_layers`, `lp_unit_scale`.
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

    # A subnet has four inputs until it is an asset, and this one needs the
    # body and four layers, so the asset comes first and is built inside.
    asset = container.createDigitalAsset(
        name=NAME, hda_file_name=destination, description=LABEL,
        min_num_inputs=2, max_num_inputs=MAX_LAYERS + 1, version=VERSION,
        ignore_external_references=True)
    asset.allowEditingOfContents()
    interface(asset)
    build(asset)

    definition = asset.type().definition()
    definition.setMaxNumOutputs(MAX_LAYERS)
    definition.updateFromNode(asset)
    definition.setParmTemplateGroup(asset.parmTemplateGroup())
    definition.addSection("Help", HELP)
    # Warnings from inside an asset only reach the asset node from the nodes
    # listed here.
    definition.addSection("MessageNodes", "guards")

    # Input and output labels live only in the dialog script.
    script = definition.sections()["DialogScript"]
    text = re.sub(r"\s*(inputlabel|outputlabel)\s+\d+\s+\"[^\"]*\"", "",
                  script.contents())
    labels = '    inputlabel\t1\t"Body"\n'
    for layer in range(1, MAX_LAYERS + 1):
        labels += '    inputlabel\t%d\t"Layer %d%s"\n' % (
            layer + 1, layer, " (innermost)" if layer == 1 else "")
        labels += '    outputlabel\t%d\t"Layer %d"\n' % (layer, layer)
    text = text.replace("    help {", labels + "    help {", 1)
    script.setContents(text)

    print("built %s" % destination)
    print("  name    %s" % NAME)
    print("  label   %s" % LABEL)
    print("  inputs  body, layer 1-%d (inside out)" % MAX_LAYERS)
    print("  outputs layer 1-%d" % MAX_LAYERS)
    return destination


if __name__ == "__main__":
    main()
