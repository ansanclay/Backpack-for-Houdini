"""Builds otls/hassan_biome.hda: SOP "Hassan Biome" (hassan::biome).

    hython tools/build_hassan_biome.py

Run it with Houdini 20.5. Hassan Biome turns a surface into one 0..1 point
mask per layer (grass, rocks, trees, …) from slope, height, noise and
painted masks; layers higher in the list take their space first. Each
plant's Hassan Scatter scatters by its layer (Use Density Attribute), and
__Connect Plants__ wires that up in the plants' Point Instancers.
"""

import os
import shutil

import hou

from build_hassan_pipeline import OTLS, _asset, _button, _p

VEX = r'''
// Hassan Biome: one mask per layer, from slope, height, noise and a painted mask.
float band(float v; float lo; float hi; float soft) {
    if (soft <= 0) return v >= lo && v <= hi;
    return smooth(lo - soft, lo, v) * (1 - smooth(hi, hi + soft, v));
}

vector up = normalize(chv("../up"));
vector nn = 0;
if (haspointattrib(0, "N")) {
    nn = v@N;
} else {
    foreach (int pr; pointprims(0, @ptnum)) nn += prim_normal(0, pr, {0.5, 0.5, 0});
}
nn = normalize(nn);
float slope = degrees(acos(clamp(dot(nn, up), -1.0, 1.0)));

float height = dot(@P, up);
if (chi("../height_mode") == 0) {
    float lo = detail(1, "__biome_hmin");
    float hi = detail(1, "__biome_hmax");
    height = hi > lo ? (height - lo) / (hi - lo) : 0;
}

int exclusive = chi("../exclusive");
float remaining = 1;
float best = 0;
string best_name = "";
int best_index = -1;
int count = chi("../layers");
for (int i = 1; i <= count; i++) {
    string s = itoa(i);
    string name = chs("../name" + s);
    if (!chi("../enable" + s) || name == "") continue;
    float w = band(slope, ch("../slopemin" + s), ch("../slopemax" + s), ch("../slopesoft" + s));
    w *= band(height, ch("../heightmin" + s), ch("../heightmax" + s), ch("../heightsoft" + s));
    float amount = ch("../noise" + s);
    if (amount > 0) {
        float n = noise(@P * ch("../noisefreq" + s) + ch("../noiseseed" + s) * 17.31);
        w *= 1 - amount + amount * smooth(0.5 - ch("../noisecontrast" + s) * 0.5,
                                          0.5 + ch("../noisecontrast" + s) * 0.5, n);
    }
    string mask = chs("../mask" + s);
    if (mask != "" && haspointattrib(0, mask)) {
        float m = point(0, mask, @ptnum);
        w *= chi("../maskinvert" + s) ? 1 - m : m;
    }
    w = clamp(w * ch("../density" + s), 0, 1);
    if (exclusive) {
        w *= remaining;
        remaining -= w;
    }
    setpointattrib(0, name, @ptnum, w);
    if (w > best) {
        best = w;
        best_name = name;
        best_index = i;
    }
}
s@biome = best_name;
if (chi("../visualize")) {
    vector c = best_index > 0 ? hsvtorgb(set(random(best_index * 0.618 + 0.13), 0.65, 0.95)) : {0.25, 0.25, 0.25};
    setpointattrib(0, "Cd", @ptnum, lerp({0.25, 0.25, 0.25}, c, best));
}
'''

RANGE_VEX = r'''
// Height range along Up, for relative heights.
vector up = normalize(chv("../up"));
float lo = 1e30, hi = -1e30;
for (int pt = 0; pt < npoints(0); pt++) {
    vector p = point(0, "P", pt);
    float h = dot(p, up);
    lo = min(lo, h);
    hi = max(hi, h);
}
f@__biome_hmin = lo;
f@__biome_hmax = hi;
'''

MODULE = '''def connect_plants(node):
    """For every layer with a Plant Instancer: feed this surface to the
    instancer's Hassan Scatter and scatter by the layer's mask."""
    done = []
    for i in range(1, node.evalParm("layers") + 1):
        name = node.evalParm("name%d" % i)
        inst = hou.node(node.evalParm("instancer%d" % i)) if node.evalParm("instancer%d" % i) else None
        if inst is None or not name:
            continue
        scatter = inst.node("hassan_scatter")
        if scatter is None:
            scatter = next((n for n in inst.allSubChildren() if n.type().name().startswith("backpack::plant_scatter")),
                           None)
        if scatter is None:
            raise hou.NodeError("%s has no Hassan Scatter" % inst.path())
        merge = scatter.parent().node("biome_surface") or scatter.parent().createNode("object_merge", "biome_surface")
        merge.parm("objpath1").set(node.path())
        scatter.setInput(0, merge)
        merge.moveToGoodPosition()
        scatter.parm("usedensityattrib").set(1)
        scatter.parm("densityattrib").set(name)
        done.append("%s -> %s" % (name, inst.path()))
    from hassan_hou import messages
    if done:
        messages.status("connected " + ", ".join(done), "Hassan Biome")
    else:
        messages.warning("No layer has a Plant Instancer.", "Hassan Biome")
    return done
'''

HELP = """= Hassan Biome =

#type: node
#context: sop
#internal: hassan::biome

\"\"\"Masks for plant layers from slope, height, noise and painting; feeds Hassan Scatter.\"\"\"

Each layer writes a 0..1 point attribute with its name (`f@grass`) and the
strongest layer's name goes to `s@biome`:

* __Slope__: degrees between the surface normal and Up (0 = flat), with a soft edge.
* __Height__: along Up, relative (0..1 of the surface's height range) or absolute.
* __Noise__: breaks the mask up (amount, frequency, contrast, seed).
* __Mask Attribute__: a painted 0..1 point attribute multiplies the layer (or its inverse).
* __Density__: scales the layer.

With __Exclusive__ on, layers higher in the list take their space first, so
two layers never fill the same spot.

__Connect Plants__: for each layer with a __Plant Instancer__ (a plant built
by Moseng's Hassan), the instancer's Hassan Scatter reads this surface and
scatters by the layer's attribute.
"""


def _parms():
    g = hou.ParmTemplateGroup()
    g.append(hou.FloatParmTemplate("up", "Up", 3, default_value=(0, 1, 0)))
    g.append(hou.MenuParmTemplate("height_mode", "Height", ("relative", "absolute"),
                                  ("Relative (0..1 of the surface)", "Absolute"), default_value=0))
    g.append(hou.ToggleParmTemplate("exclusive", "Exclusive", default_value=True,
                                    help="Layers higher in the list take their space first."))
    g.append(hou.ToggleParmTemplate("visualize", "Visualize (Cd)", default_value=True))
    g.append(_button("connect_plants", "Connect Plants", "connect_plants",
                     "Feed this surface to each layer's Plant Instancer and scatter by the layer."))
    layer = hou.FolderParmTemplate("layers", "Layers", folder_type=hou.folderType.MultiparmBlock,
                                   default_value=1)
    layer.addParmTemplate(hou.ToggleParmTemplate("enable#", "Enable", default_value=True))
    layer.addParmTemplate(hou.StringParmTemplate("name#", "Name", 1, default_value=("layer#",),
                                                 help="The point attribute this layer writes."))
    layer.addParmTemplate(hou.StringParmTemplate(
        "instancer#", "Plant Instancer", 1, string_type=hou.stringParmType.NodeReference,
        tags={"opfilter": "!!LOP!!", "oprelative": "/"},
        help="Optional: a plant's Point Instancer (Connect Plants)."))
    layer.addParmTemplate(hou.FloatParmTemplate("density#", "Density", 1, default_value=(1,), min=0, max=1))
    layer.addParmTemplate(hou.FloatParmTemplate("slopemin#", "Slope Min", 1, default_value=(0,), min=0, max=90))
    layer.addParmTemplate(hou.FloatParmTemplate("slopemax#", "Slope Max", 1, default_value=(35,), min=0, max=90))
    layer.addParmTemplate(hou.FloatParmTemplate("slopesoft#", "Slope Softness", 1, default_value=(5,), min=0,
                                                max=30))
    layer.addParmTemplate(hou.FloatParmTemplate("heightmin#", "Height Min", 1, default_value=(0,)))
    layer.addParmTemplate(hou.FloatParmTemplate("heightmax#", "Height Max", 1, default_value=(1,)))
    layer.addParmTemplate(hou.FloatParmTemplate("heightsoft#", "Height Softness", 1, default_value=(0.05,), min=0,
                                                max=1))
    layer.addParmTemplate(hou.FloatParmTemplate("noise#", "Noise", 1, default_value=(0,), min=0, max=1))
    layer.addParmTemplate(_p(hou.FloatParmTemplate, "noisefreq#", "Noise Frequency", 1, default_value=(0.2,),
                             min=0, max=5, disable_when="{ noise# == 0 }"))
    layer.addParmTemplate(_p(hou.FloatParmTemplate, "noisecontrast#", "Noise Contrast", 1, default_value=(0.4,),
                             min=0.01, max=1, disable_when="{ noise# == 0 }"))
    layer.addParmTemplate(_p(hou.IntParmTemplate, "noiseseed#", "Noise Seed", 1, default_value=(0,),
                             disable_when="{ noise# == 0 }"))
    layer.addParmTemplate(hou.StringParmTemplate("mask#", "Mask Attribute", 1,
                                                 help="A painted 0..1 point attribute (optional)."))
    layer.addParmTemplate(_p(hou.ToggleParmTemplate, "maskinvert#", "Invert Mask", default_value=False,
                             disable_when='{ mask# == "" }'))
    g.append(layer)
    return g


def build() -> str:
    geo = hou.node("/obj").createNode("geo", "build_hassan_biome")
    sub = geo.createNode("subnet", "hassan_biome")
    surface = sub.indirectInputs()[0]
    heights = sub.createNode("attribwrangle", "height_range")
    heights.parm("class").set("detail")
    heights.parm("snippet").set(RANGE_VEX.strip() + "\n")
    heights.setInput(0, surface)
    masks = sub.createNode("attribwrangle", "masks")
    masks.parm("class").set("point")
    masks.parm("snippet").set(VEX.strip() + "\n")
    masks.setInput(0, surface)
    masks.setInput(1, heights)
    sub.createNode("output", "output0").setInput(0, masks)
    sub.layoutChildren()
    path = _asset(sub, "hassan::biome", "hassan_biome.hda", "Hassan Biome", "SOP_scatter", _parms(), MODULE,
                  HELP, inputs=(1, 1))
    geo.destroy()
    return path


if __name__ == "__main__":
    print("wrote", build())
    shutil.rmtree(os.path.join(OTLS, "backup"), ignore_errors=True)
