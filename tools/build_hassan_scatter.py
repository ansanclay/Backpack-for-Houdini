"""Builds otls/hassan_scatter.hda (SOP "Hassan Scatter").

    hython tools/build_hassan_scatter.py

Run it with the oldest Houdini the plugin supports (20.5) so every newer
version can load the asset. The asset is a Scatter followed by one
wrangle that writes the attributes the plant's Point Instancer reads:

    s@variant          prototype prim name: "Var3", or "Var3_LOD2" when the
                       plant has "Load Every LOD" on
    s@variation        "Var3"
    i@variation_index  index into the plant's variations
    i@lod              the LOD: fixed, or by distance to a camera, raised
                       for points hidden behind geometry (occlusion)
    p@orient           up (world, the surface normal or a set vector),
                       random rotation around it, then the wind lean
    f@pscale           Scale * fit(rand ^ Power, Scale Min, Scale Max)
"""

import os
import shutil

import hou

TYPE = "backpack::plant_scatter"
LABEL = "Hassan Scatter"
HDA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "otls", "hassan_scatter.hda")

# The camera, read once per cook into detail attributes (dropped at the end).
CAMERA = r'''// Hassan Scatter: the camera for LOD / frustum / occlusion.
if (!chi("../lod_from_camera") && !chi("../frustum"))
    return;
matrix m = ident();
float focal = 50, hap = 41.4214, vap = 23.2995;
if (chi("../camera_source") == 0) {
    string st = "op:" + chs("../camera_lop_path");
    string prim = chs("../camera_prim");
    if (!usd_isprim(st, prim)) {
        warning("No camera prim %s on %s.", prim, chs("../camera_lop_path"));
        return;
    }
    m = usd_worldtransform(st, prim);
    focal = usd_attrib(st, prim, "focalLength");
    hap = usd_attrib(st, prim, "horizontalAperture");
    vap = usd_attrib(st, prim, "verticalAperture");
} else {
    string c = chs("../camera_obj_path");
    if (c == "") {
        warning("Set Camera Object.");
        return;
    }
    m = optransform(c);
    focal = chf(c + "/focal");
    hap = chf(c + "/aperture");
    vap = hap * chf(c + "/resy") / max(1e-6, chf(c + "/resx") * chf(c + "/aspect"));
}
4@__cam = m;
4@__cam_inv = invert(m);
// Half the view at distance 1 (the camera looks down -Z).
f@__cam_tanx = hap / max(1e-6, 2 * focal);
f@__cam_tany = vap / max(1e-6, 2 * focal);
i@__cam_ok = 1;
'''

# Read the plant through hidden parameters so the wrangle only does ch("../x").
PLANT = 'chs("plant")'

WRANGLE = r'''// Hassan Scatter: s@variant names the prototype prim.
string vars[] = split(chs("../variations"));
int n = len(vars);
if (n == 0) {
    warning("Set Plant to a Hassan plant (/stage/<Plant>).");
    return;
}
float seed = chf("../variation_seed");
float r = rand(set(@ptnum, seed, 0.618));
float v = r;
int mode = chi("../variation_mode");
if (mode == 1) {
    float nz = noise(@P * chf("../noise_freq") + chv("../noise_offset") + seed);
    v = lerp(clamp(fit(nz, 0.3, 0.7, 0, 1), 0, 1), r, chf("../jitter"));
} else if (mode == 2) {
    float a = point(0, chs("../variation_attrib"), @ptnum);
    v = lerp(clamp(a, 0, 1), r, chf("../jitter"));
}
int idx = clamp(int(floor(v * n)), 0, n - 1);
s@variation = vars[idx];
i@variation_index = idx;

int lod = chi("../lod");
int lod_min = chi("../lod_min"), lod_max = chi("../lod_max");
int cam_ok = detail(0, "__cam_ok");
if (cam_ok) {
    matrix m = detail(0, "__cam");
    vector cam = {0, 0, 0} * m;
    if (chi("../frustum")) {
        matrix inv = detail(0, "__cam_inv");
        vector pc = @P * inv;
        float pad = 1 + chf("../frustum_padding");
        float tanx = detail(0, "__cam_tanx"), tany = detail(0, "__cam_tany");
        int inside = pc.z < 0 && abs(pc.x) <= -pc.z * tanx * pad && abs(pc.y) <= -pc.z * tany * pad;
        if (!inside) {
            if (chi("../frustum_mode") == 0) {
                removepoint(0, @ptnum);
                return;
            }
            lod = lod_max;
        }
    }
    if (chi("../lod_from_camera")) {
        int far_lod = lod;
        lod = int(rint(fit(distance(@P, cam), chf("../near"), chf("../far"), lod_min, lod_max)));
        if (chi("../frustum") && chi("../frustum_mode") == 1)
            lod = max(lod, far_lod);
        if (chi("../occlusion")) {
            // Hidden behind geometry: the LOD grows with the distance from
            // where the camera's ray first meets geometry to the point.
            int occ = npoints(2) > 0 ? 2 : 1;
            vector d = @P - cam;
            float len = length(d);
            vector hit_p, hit_uvw;
            if (len > 0 && intersect(occ, cam, d * (1 - (1e-3 + len * 1e-4) / len), hit_p, hit_uvw) >= 0) {
                float depth = distance(@P, hit_p);
                lod = max(lod, int(rint(fit(depth, 0, chf("../occlusion_depth"), lod_min, lod_max))));
                i@occluded = 1;
            }
        }
    }
}
if (lod != chi("../lod") && !chi("../all_lods"))
    warning("Turn on Load Every LOD on the plant for a LOD per instance.");
i@lod = clamp(lod, 0, chi("../plant_max_lod"));
s@variant = chi("../all_lods") ? sprintf("%s_LOD%d", vars[idx], i@lod) : vars[idx];

// Orientation: up axis, random rotation around it, wind lean.
vector up = {0, 1, 0};
int up_mode = chi("../up_mode");
if (up_mode == 1) {
    // The input surface (input 2) at the point's source position.
    int sp = i@sourceprim;
    vector uvw = v@sourceprimuv;
    up = haspointattrib(1, "N") || hasvertexattrib(1, "N")
        ? primuv(1, "N", sp, uvw) : prim_normal(1, sp, uvw);
} else if (up_mode == 2) {
    up = chv("../up_vector");
}
up = length(up) > 1e-6 ? normalize(up) : {0, 1, 0};
float yaw = chi("../random_yaw") ? rand(set(@ptnum, chf("../rot_seed"), 7.31)) * 2 * PI : 0;
vector4 q = qmultiply(dihedral({0, 1, 0}, up), quaternion(yaw, {0, 1, 0}));
if (chi("../wind")) {
    // Lean from the up axis toward the wind, varied by noise.
    vector axis = cross(up, normalize(chv("../wind_dir")));
    if (length(axis) > 1e-6) {
        float nz = fit(noise(@P * chf("../wind_freq") + chf("../wind_seed")), 0.3, 0.7, -1, 1);
        float angle = chf("../wind_angle") * (1 + chf("../wind_variation") * nz);
        q = qmultiply(quaternion(radians(angle), normalize(axis)), q);
    }
}
p@orient = q;

float sr = pow(rand(set(@ptnum, chf("../scale_seed"), 3.17)), chf("../scale_power"));
f@pscale = chf("../scale") * fit01(sr, chf("../scale_min"), chf("../scale_max"));
'''

# A LOD per instance needs one prototype per LOD on the plant.
CAMERA_CALLBACK = (
    "n = kwargs['node']; p = hou.node(n.evalParm('plant')); "
    "p is not None and p.parm('all_lods') is not None and (n.evalParm('lod_from_camera') "
    "or (n.evalParm('frustum') and n.evalParm('frustum_mode') == 1)) and p.parm('all_lods').set(1)")

HELP = """= Hassan Scatter =

#type: node
#context: sop
#internal: backpack::plant_scatter

\"\"\"Scatters points for a Hassan plant's Point Instancer.\"\"\"

Scatters points on the input surface like the Scatter SOP, then writes
`s@variant` (the prototype prim name), `s@variation`, `i@variation_index`,
`i@lod`, `p@orient` and `f@pscale`.

Variations come from the plant (/stage/<Plant>), picked at random, by
noise, or by a painted point attribute (0..1 maps to the first..last
variation; paint it with Attribute Paint before this node).

Orientation: __Up__ is world Y, the input's normal (__Follow Object's
Normal__, uses N when the surface has it) or a __Set Normal__ vector; each
instance turns randomly around it (__Rotation Seed__) and leans toward the
__Wind__ direction by Angle, varied by noise. Scale: pscale =
Scale * fit(rand ^ Power, Scale Min, Scale Max); Power above 1 makes more
small instances.

Optimize tab: with __Set LOD From Camera__ on, instances near the camera
get LOD Min and instances at Far get LOD Max. __Occlusion LOD__ raises the
LOD of points hidden behind geometry (the surface, or the second input):
0 where the view is just blocked, LOD Max at Occlusion Depth behind it.
__Frustum__ removes points outside the camera view (plus Padding), or
gives them LOD Max. A LOD per instance turns on __Load Every LOD__ on the
plant, which loads one prototype per variation and LOD.
"""


def _p(cls, *args, hide_when=None, disable_when=None, **kwargs):
    """A parm template with optional hide / disable conditions."""
    t = cls(*args, **kwargs)
    if hide_when:
        t.setConditional(hou.parmCondType.HideWhen, hide_when)
    if disable_when:
        t.setConditional(hou.parmCondType.DisableWhen, disable_when)
    return t


def _parms() -> hou.ParmTemplateGroup:
    g = hou.ParmTemplateGroup()
    plant = _p(hou.StringParmTemplate, 
        "plant", "Plant", 1, string_type=hou.stringParmType.NodeReference,
        help="The Hassan plant subnet in /stage; its variations and LODs are read from it.")
    plant.setTags({"opfilter": "!!LOP!!", "oprelative": "/"})
    g.append(plant)
    hidden = (
        _p(hou.StringParmTemplate, "variations", "Variations", 1,
                               default_expression=('chs(%s + "/variations")' % PLANT,)),
        _p(hou.IntParmTemplate, "all_lods", "All LODs", 1,
                            default_expression=('ch(%s + "/all_lods")' % PLANT,)),
        _p(hou.IntParmTemplate, "plant_max_lod", "Plant Max LOD", 1,
                            default_expression=('ch(%s + "/max_lod")' % PLANT,)),
        _p(hou.StringParmTemplate, "camera_lop_path", "Camera LOP Path", 1,
                               default_expression=('opfullpath(chs("camera_lop"))',)),
        _p(hou.StringParmTemplate, "camera_obj_path", "Camera Object Path", 1,
                               default_expression=('opfullpath(chs("camera_obj"))',)),
    )
    for t in hidden:
        t.hide(True)
        g.append(t)

    scatter = hou.FolderParmTemplate("scatter_folder", "Scatter", (
        _p(hou.IntParmTemplate, "npts", "Count", 1, default_value=(1000,), min=0, max=100000,
                            help="Total number of points."),
        _p(hou.FloatParmTemplate, "seed", "Global Seed", 1, default_value=(0,), max=100),
        _p(hou.ToggleParmTemplate, "usedensityattrib", "Use Density Attribute", default_value=False,
                               help="Scatter more points where a point attribute (paint it) is higher."),
        _p(hou.StringParmTemplate, "densityattrib", "Density Attribute", 1, default_value=("density",),
                               disable_when="{ usedensityattrib == 0 }"),
        _p(hou.ToggleParmTemplate, "relaxpoints", "Relax Points", default_value=True),
        _p(hou.IntParmTemplate, "relaxiterations", "Relax Iterations", 1, default_value=(10,), max=100,
                            disable_when="{ relaxpoints == 0 }"),
    ), folder_type=hou.folderType.Tabs)

    variation = hou.FolderParmTemplate("variation_folder", "Variation", (
        _p(hou.MenuParmTemplate, "variation_mode", "Variation From", ("random", "noise", "attribute"),
                             ("Random", "Noise", "Painted Attribute"), default_value=0,
                             help="How each point picks a variation."),
        _p(hou.FloatParmTemplate, "variation_seed", "Seed", 1, default_value=(0,), max=100),
        _p(hou.FloatParmTemplate, "noise_freq", "Noise Frequency", 1, default_value=(0.2,), max=5,
                              hide_when="{ variation_mode != noise }",
                              help="Larger = smaller patches of one variation."),
        _p(hou.FloatParmTemplate, "noise_offset", "Noise Offset", 3, default_value=(0, 0, 0),
                              hide_when="{ variation_mode != noise }"),
        _p(hou.StringParmTemplate, "variation_attrib", "Attribute", 1, default_value=("variation_mask",),
                               hide_when="{ variation_mode != attribute }",
                               help="A float point attribute on the input, 0..1 = first..last variation."),
        _p(hou.FloatParmTemplate, "jitter", "Randomness", 1, default_value=(0.1,), min=0, max=1,
                              min_is_strict=True, max_is_strict=True,
                              hide_when="{ variation_mode == random }",
                              help="Mixes random choices into the noise or attribute."),
    ), folder_type=hou.folderType.Tabs)

    orient = hou.FolderParmTemplate("orient_folder", "Orientation", (
        _p(hou.MenuParmTemplate, "up_mode", "Up", ("world", "surface", "set"),
           ("World Up (Y)", "Follow Object's Normal", "Set Normal"), default_value=0,
           help="The axis instances stand on."),
        _p(hou.FloatParmTemplate, "up_vector", "Normal", 3, default_value=(0, 1, 0),
           hide_when="{ up_mode != set }"),
        _p(hou.ToggleParmTemplate, "random_yaw", "Random Rotation", default_value=True,
           help="Random rotation around the up axis."),
        _p(hou.FloatParmTemplate, "rot_seed", "Rotation Seed", 1, default_value=(0,), max=100,
           disable_when="{ random_yaw == 0 }"),
    ), folder_type=hou.folderType.Simple)
    wind = hou.FolderParmTemplate("wind_folder", "Wind", (
        _p(hou.ToggleParmTemplate, "wind", "Wind", default_value=False,
           help="Lean instances toward a direction."),
        _p(hou.FloatParmTemplate, "wind_dir", "Direction", 3, default_value=(1, 0, 0),
           disable_when="{ wind == 0 }"),
        _p(hou.FloatParmTemplate, "wind_angle", "Angle", 1, default_value=(10,), max=90,
           disable_when="{ wind == 0 }", help="Lean in degrees."),
        _p(hou.FloatParmTemplate, "wind_variation", "Variation", 1, default_value=(0.5,), min=0, max=1,
           disable_when="{ wind == 0 }", help="How much noise changes the angle (0 = the same everywhere)."),
        _p(hou.FloatParmTemplate, "wind_freq", "Noise Frequency", 1, default_value=(0.3,), max=5,
           disable_when="{ wind == 0 }"),
        _p(hou.FloatParmTemplate, "wind_seed", "Noise Seed", 1, default_value=(0,), max=100,
           disable_when="{ wind == 0 }"),
    ), folder_type=hou.folderType.Simple)
    scale = hou.FolderParmTemplate("scale_folder", "Scale (pscale)", (
        _p(hou.FloatParmTemplate, "scale", "Scale", 1, default_value=(1,), min=0, max=10,
           help="Multiplies every pscale."),
        _p(hou.FloatParmTemplate, "scale_min", "Scale Min", 1, default_value=(0.8,), max=2),
        _p(hou.FloatParmTemplate, "scale_max", "Scale Max", 1, default_value=(1.2,), max=2),
        _p(hou.FloatParmTemplate, "scale_power", "Power", 1, default_value=(1,), min=0.01, max=5,
           min_is_strict=True,
           help="Shapes the random spread: above 1 more instances near Scale Min, below 1 near Scale Max."),
        _p(hou.FloatParmTemplate, "scale_seed", "Scale Seed", 1, default_value=(0,), max=100),
    ), folder_type=hou.folderType.Simple)
    transform = hou.FolderParmTemplate("transform_folder", "Transform", (orient, wind, scale),
                                       folder_type=hou.folderType.Tabs)

    no_camera = "{ lod_from_camera == 0 frustum == 0 }"
    camera = hou.FolderParmTemplate("camera_folder", "Camera", (
        _p(hou.MenuParmTemplate, "camera_source", "Camera", ("lop", "obj"),
           ("Solaris Camera", "Object Camera"), default_value=0, hide_when=no_camera),
        _node_ref("camera_lop", "Camera Stage", "!!LOP!!",
                  "%s { camera_source != lop }" % no_camera,
                  "A LOP whose stage has the camera (not one downstream of this instancer)."),
        _p(hou.StringParmTemplate, "camera_prim", "Camera Prim", 1, default_value=("/cameras/camera1",),
           hide_when="%s { camera_source != lop }" % no_camera),
        _node_ref("camera_obj", "Camera Object", "!!OBJ/CAMERA!!",
                  "%s { camera_source != obj }" % no_camera, None),
    ), folder_type=hou.folderType.Simple)
    lod = hou.FolderParmTemplate("lod_box", "LOD", (
        _p(hou.IntParmTemplate, "lod", "LOD", 1, default_expression=('ch(%s + "/lod")' % PLANT,),
           min=0, max=8, disable_when="{ lod_from_camera == 1 }",
           help="LOD of every instance (with Load Every LOD on the plant)."),
        _p(hou.ToggleParmTemplate, "lod_from_camera", "Set LOD From Camera", default_value=False,
           script_callback=CAMERA_CALLBACK, script_callback_language=hou.scriptLanguage.Python,
           help="Near the camera LOD Min, at Far LOD Max. Turns on Load Every LOD on the plant."),
        _p(hou.FloatParmTemplate, "near", "Near", 1, default_value=(5,), max=100,
           hide_when="{ lod_from_camera == 0 }", help="Distance that gets LOD Min."),
        _p(hou.FloatParmTemplate, "far", "Far", 1, default_value=(100,), max=1000,
           hide_when="{ lod_from_camera == 0 }", help="Distance that gets LOD Max."),
        _p(hou.IntParmTemplate, "lod_min", "LOD Min", 1, default_value=(0,), max=8,
           hide_when="{ lod_from_camera == 0 }"),
        _p(hou.IntParmTemplate, "lod_max", "LOD Max", 1,
           default_expression=('ch(%s + "/max_lod")' % PLANT,), max=8,
           hide_when="{ lod_from_camera == 0 frustum == 0 }",
           help="Defaults to the plant's last LOD."),
        _p(hou.ToggleParmTemplate, "occlusion", "Occlusion LOD", default_value=False,
           hide_when="{ lod_from_camera == 0 }",
           help="Raise the LOD of points the camera can't see because geometry (the surface, "
                "or the second input) is in front of them."),
        _p(hou.FloatParmTemplate, "occlusion_depth", "Occlusion Depth", 1, default_value=(10,), max=100,
           hide_when="{ lod_from_camera == 0 }", disable_when="{ occlusion == 0 }",
           help="How far behind the blocking geometry a point reaches LOD Max "
                "(LOD Min where the view is just blocked)."),
    ), folder_type=hou.folderType.Simple)
    frustum = hou.FolderParmTemplate("frustum_box", "Frustum", (
        _p(hou.ToggleParmTemplate, "frustum", "Frustum", default_value=False,
           script_callback=CAMERA_CALLBACK, script_callback_language=hou.scriptLanguage.Python,
           help="Points outside the camera view."),
        _p(hou.MenuParmTemplate, "frustum_mode", "Outside", ("remove", "lod_max"),
           ("Remove Points", "Use LOD Max"), default_value=0, disable_when="{ frustum == 0 }",
           script_callback=CAMERA_CALLBACK, script_callback_language=hou.scriptLanguage.Python),
        _p(hou.FloatParmTemplate, "frustum_padding", "Padding", 1, default_value=(0.1,), max=1,
           disable_when="{ frustum == 0 }",
           help="Widens the view by this fraction, so instances at the edge stay."),
    ), folder_type=hou.folderType.Simple)
    optimize = hou.FolderParmTemplate("optimize_folder", "Optimize", (camera, lod, frustum),
                                      folder_type=hou.folderType.Tabs)

    for f in (scatter, variation, transform, optimize):
        g.append(f)
    return g


def _node_ref(name, label, opfilter, hide_when, help_text):
    t = _p(hou.StringParmTemplate, name, label, 1, string_type=hou.stringParmType.NodeReference,
           hide_when=hide_when, help=help_text)
    t.setTags({"opfilter": opfilter, "oprelative": "."})
    return t


def build() -> str:
    path = os.path.normpath(HDA)
    if os.path.exists(path):
        hou.hda.uninstallFile(path)
        os.remove(path)
    geo = hou.node("/obj").createNode("geo", "build_hassan_scatter")
    sub = geo.createNode("subnet", "hassan_scatter")
    sub.parm("label1").set("Surface")
    sub.parm("label2").set("Occluders (optional)")
    surface = sub.indirectInputs()[0]
    scatter = sub.createNode("scatter", "scatter")
    scatter.setInput(0, surface)
    for parm in ("npts", "seed", "usedensityattrib", "relaxpoints", "relaxiterations"):
        scatter.parm(parm).setExpression('ch("../%s")' % parm)
    scatter.parm("densityattrib").set('`chs("../densityattrib")`')
    # Where each point came from, for Follow Object's Normal.
    scatter.parm("useprimnumattrib").set(1)
    scatter.parm("useprimuvwattrib").set(1)
    camera = sub.createNode("attribwrangle", "camera")
    camera.parm("class").set("detail")
    camera.parm("snippet").set(CAMERA)
    camera.setInput(0, scatter)
    wrangle = sub.createNode("attribwrangle", "variants")
    wrangle.parm("snippet").set(WRANGLE)
    wrangle.setInput(0, camera)
    wrangle.setInput(1, surface)
    wrangle.setInput(2, sub.indirectInputs()[1])
    clean = sub.createNode("attribdelete", "clean")
    clean.parm("ptdel").set("sourceprim sourceprimuv")
    clean.parm("dtldel").set("__cam*")
    clean.setInput(0, wrangle)
    out = sub.createNode("output", "output0")
    out.setInput(0, clean)
    sub.layoutChildren()

    node = sub.createDigitalAsset(name=TYPE, hda_file_name=path, description=LABEL,
                                  min_num_inputs=1, max_num_inputs=2)
    d = node.type().definition()
    d.setParmTemplateGroup(_parms())
    d.addSection("Help", HELP)
    tools = d.sections().get("Tools.shelf")
    if tools is not None:
        tools.setContents(tools.contents().replace("Digital Assets", "Moseng's Hassan"))
    d.setIcon("SOP_scatter")
    d.save(path, node)
    geo.destroy()
    shutil.rmtree(os.path.join(os.path.dirname(path), "backup"), ignore_errors=True)
    return path


if __name__ == "__main__":
    print("wrote", build())
