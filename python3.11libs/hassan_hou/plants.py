"""Quixel 3D plants in Solaris, ready for point instancing.

import_plant(msg) builds, after the /stage display node:

  /stage/<Plant>                  subnet LOP, parameters "lod" (all
                                  variations) and "all_lods"
      variations                  SOP Create: every Var<N> FBX at the LOD,
                                  scaled cm → m, one prim per variation at
                                  /<Plant>/protos/Var<N> — or, with
                                  "all_lods", one per variation and LOD at
                                  /<Plant>/protos/Var<N>_LOD<k> (for LOD by
                                  camera distance); prim attributes
                                  variation, variation_index, lod
      materials                   Material Library: <Plant> (Atlas maps) and
                                  <Plant>_billboard (when the last LOD is a
                                  billboard), prims under /<Plant>/materials
      assign                      Assign Material: the billboard material
                                  on the billboard LOD — a material that
                                  specializes <Plant> and only swaps its
                                  textures (the "billboard_<type>"
                                  parameters), so edits to <Plant>'s network
                                  carry over (Redshift: a separate material)
  /stage/<Plant>_instancer        Point Instancer at /<Plant>_instances:
                                  prototypes /<Plant>/protos/*, picked by the
                                  point attribute s@variant ("Var3" or
                                  "Var3_LOD2"); its internal SOP is a grid
                                  (replace it with your surface) → Hassan
                                  Scatter (otls/hassan_scatter.hda).

msg keys: name, lod, max_lod, billboard_lod (or None), variations
[{name, template ("…/Var1_LOD{lod}.fbx"), lods}], maps, billboard,
renderer.
"""

import os

import hou

from hassan_hou import stage_materials
from hassan_hou.pipeline_ops import _unique, add_to_stage, safe_name

# Quixel FBX files are in centimetres.
FBX_SCALE = 0.01

SCATTER_TYPE = "backpack::plant_scatter"
SCATTER_HDA = os.path.join(os.path.dirname(__file__), "..", "..", "otls", "hassan_scatter.hda")


def import_plant(msg: dict) -> str:
    renderer = msg.get("renderer", "karma")
    stage_materials.check_renderer(renderer)
    variations = [v for v in msg.get("variations", []) if v.get("lods")]
    if not variations:
        raise RuntimeError("The plant has no Var<N>_LOD<k> meshes.")
    stage = hou.node("/stage")
    name = _unique(stage, safe_name(msg.get("name", ""), "plant"))
    root = "/" + name
    max_lod = int(msg.get("max_lod", 0))
    billboard_lod = msg.get("billboard_lod")
    billboard = msg.get("billboard") or {}

    sub = stage.createNode("subnet", name)
    try:
        return _build(stage, sub, name, root, msg, renderer, variations, max_lod, billboard_lod, billboard)
    except Exception:
        sub.destroy()   # no half-built plant left behind
        raise


def _build(stage, sub, name, root, msg, renderer, variations, max_lod, billboard_lod, billboard) -> str:
    sub.setComment("Hassan: Quixel plant, %d variations" % len(variations))
    _add_parms(sub, max_lod, billboard_lod, [v["name"] for v in variations])
    sub.parm("lod").set(min(int(msg.get("lod", 0)), max_lod))

    geo = _variations(sub, root, variations)
    lib = sub.createNode("materiallibrary", "materials")
    lib.setInput(0, geo)
    lib.parm("matpathprefix").set(root + "/materials/")
    atlas = stage_materials.build_in(lib, name, msg.get("maps", {}), renderer, foliage=True)
    atlas_prim = root + "/materials/" + hou.node(atlas).name()
    assign = sub.createNode("assignmaterial", "assign")
    assign.setInput(0, lib)
    assign.parm("primpattern1").set(root + "/protos/*")
    assign.parm("matspecpath1").set(atlas_prim)
    if billboard_lod is not None and billboard:
        # Later assignments win: the billboard LOD prims, or every prim
        # when the one loaded LOD is the billboard.
        assign.parm("nummaterials").set(2)
        assign.parm("primpattern2").set(
            '`ifs(ch("../all_lods"), "{0}/protos/*_LOD{1}", ifs(ch("../lod") >= {1}, "{0}/protos/*", ""))`'
            .format(root, billboard_lod))
        if stage_materials.can_promote_files(renderer):
            _billboard_override(sub, assign, atlas, atlas_prim, root, billboard)
        else:
            board = stage_materials.build_in(lib, name + "_billboard", billboard, renderer, foliage=True)
            assign.parm("matspecpath2").set(root + "/materials/" + hou.node(board).name())
    sub.node("output0").setInput(0, assign)
    sub.layoutChildren()
    add_to_stage(sub)

    _instancer(stage, sub, name, root)
    sub.setSelected(True, clear_all_selected=True)
    return sub.path()


def _billboard_override(sub, assign, atlas: str, atlas_prim: str, root: str, billboard: dict) -> None:
    """The billboard material specializes the atlas one and swaps only the
    textures it has a billboard version of; the paths are the subnet's
    "billboard_<type>" parameters."""
    promoted = stage_materials.promote_files(atlas)
    types = [t for t in promoted if t in billboard]
    group = sub.parmTemplateGroup()
    folder = group.find("backpack")
    for t in types:
        folder.addParmTemplate(hou.StringParmTemplate(
            "billboard_" + t, "Billboard " + t.capitalize(), 1,
            string_type=hou.stringParmType.FileReference))
    group.replace("backpack", folder)
    sub.setParmTemplateGroup(group)
    for t in types:
        sub.parm("billboard_" + t).set(billboard[t])
    assign.parm("matspecpath2").set(atlas_prim)
    assign.parm("matparentpath2").set(root + "/materials")
    assign.parm("parmsovermethod2").set("vexpr")
    assign.parm("parmsovervexpr2").set("".join(
        's@%s_file = chs("../billboard_%s");\n' % (t, t) for t in types))


def _add_parms(sub, max_lod: int, billboard_lod, var_names: list) -> None:
    group = sub.parmTemplateGroup()
    lod = hou.IntParmTemplate(
        "lod", "LOD", 1, default_value=(0,), min=0, max=max_lod,
        min_is_strict=True, max_is_strict=True,
        help="Level of detail of every variation (0 = full detail).")
    lod.setConditional(hou.parmCondType.DisableWhen, "{ all_lods == 1 }")
    all_lods = hou.ToggleParmTemplate(
        "all_lods", "Load Every LOD", default_value=False,
        help="One prototype per variation and LOD (Var3_LOD2), so a scatter "
             "can pick the LOD per instance, e.g. by camera distance.")
    board = hou.IntParmTemplate(
        "billboard_lod", "Billboard LOD", 1,
        default_value=(billboard_lod if billboard_lod is not None else -1,),
        help="The LOD that is a billboard and uses the billboard material (-1: none).")
    # Read by Hassan Scatter.
    top = hou.IntParmTemplate("max_lod", "Max LOD", 1, default_value=(max_lod,))
    top.hide(True)
    names = hou.StringParmTemplate("variations", "Variations", 1, default_value=(" ".join(var_names),))
    names.hide(True)
    folder = hou.FolderParmTemplate("backpack", "Hassan Plant", (lod, all_lods, board, top, names))
    group.append(folder)
    sub.setParmTemplateGroup(group)


def _variations(sub, root: str, variations: list):
    """SOP Create with every variation (and, with all_lods, every LOD of it)
    as its own prim under root/protos."""
    sc = sub.createNode("sopcreate", "variations")
    sc.setInput(0, sub.indirectInputs()[0])
    sc.parm("primpath").set(root + "/protos")
    sc.parm("enable_pathprefix").set(1)
    sc.parm("pathprefix").set(root + "/protos/")
    sc.parm("topologyhandling").set("static")
    net = sc.node("sopnet/create")
    merge = net.createNode("merge", "variations")
    # File SOP → … create → sopnet → variations (SOP Create) → the subnet
    plant = "../../../.."
    for i, var in enumerate(variations):
        merge.setInput(i, _variation(net, plant, var, i, max(int(l) for l in var["lods"])))
    clean = net.createNode("attribdelete", "clean")
    clean.parm("ptdel").set("fbx_*")
    clean.parm("primdel").set("shop_materialpath")
    clean.parm("dtldel").set("varmap")
    clean.setInput(0, merge)
    scale = net.createNode("xform", "cm_to_m")
    scale.parm("scale").set(FBX_SCALE)
    scale.setInput(0, clean)
    out = net.createNode("null", "OUT_variations")
    out.setInput(0, scale)
    out.setDisplayFlag(True)
    out.setRenderFlag(True)
    net.layoutChildren()
    return sc


def _variation(net, plant: str, var: dict, index: int, top: int):
    """A For-Each over the LODs of one variation: one pass (the plant's
    "lod") or, with all_lods, max_lod + 1 passes. LODs past the
    variation's own last one reuse that one."""
    v = var["name"]
    begin = net.createNode("block_begin", "each_lod_" + v)
    begin.parm("method").set("metadata")
    end = net.createNode("block_end", "end_" + v)
    end.parm("itermethod").set("count")
    end.parm("method").set("merge")
    end.parm("iterations").setExpression(
        'if(ch("%s/all_lods"), ch("%s/max_lod") + 1, 1)' % (plant, plant))
    begin.parm("blockpath").set("../" + end.name())
    end.parm("blockpath").set("../" + begin.name())
    end.parm("templatepath").set("../" + begin.name())
    lod = 'if(ch("{0}/all_lods"), detail("../{1}", "iteration", 0), ch("{0}/lod"))'.format(plant, begin.name())
    reader = net.createNode("file", v)
    reader.parm("file").set(var["template"].replace("{lod}", "`min(%s, %d)`" % (lod, top)))
    tag = net.createNode("attribwrangle", "tag_" + v)
    tag.parm("class").set("primitive")
    tag.parm("snippet").set(
        'int all = chi("{plant}/all_lods");\n'
        'int lod = all ? detail(1, "iteration") : chi("{plant}/lod");\n'
        's@variation = "{v}";\n'
        'i@variation_index = {index};\n'
        'i@lod = min(lod, {top});\n'
        's@name = all ? sprintf("{v}_LOD%d", lod) : "{v}";\n'
        .format(plant=plant, v=v, index=index, top=top))
    tag.setInput(0, reader)
    tag.setInput(1, begin)
    end.setInput(0, tag)
    return end


def _scatter_type() -> str:
    """The Hassan Scatter SOP, installed from the plugin's otls/
    when Houdini has not loaded the package's HDAs."""
    if hou.nodeType(hou.sopNodeTypeCategory(), SCATTER_TYPE) is None:
        hou.hda.installFile(os.path.normpath(SCATTER_HDA))
    return SCATTER_TYPE


def _instancer(stage, sub, name: str, root: str):
    inst = stage.createNode("instancer", _unique(stage, name + "_instancer"))
    inst.setInput(0, sub)
    inst.parm("primpath").set("%s_instances" % root)
    inst.parm("protosourcemode").set("first")
    inst.parm("protopattern").set(root + "/protos/*")
    inst.parm("protoindexsrc").set("nameattr")
    inst.parm("nameattr").set("variant")
    inst.parm("transformsourcemode").set("intsop")
    # Example points: replace the grid with your own surface.
    grid = inst.createNode("grid", "replace_with_your_surface")
    grid.parm("sizex").set(10)
    grid.parm("sizey").set(10)
    scatter = inst.createNode(_scatter_type(), "hassan_scatter")
    scatter.parm("plant").set(sub.path())
    scatter.parm("npts").set(100)
    scatter.setInput(0, grid)
    out = inst.createNode("null", "OUT_points")
    out.setInput(0, scatter)
    out.setDisplayFlag(True)
    out.setRenderFlag(True)
    inst.layoutChildren()
    inst.moveToGoodPosition()
    inst.setDisplayFlag(True)
    return inst
