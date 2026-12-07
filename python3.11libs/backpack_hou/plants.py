"""Quixel 3D plants in Solaris, ready for point instancing.

import_plant(msg) builds, after the /stage display node:

  /stage/<Plant>                  subnet LOP, parameter "lod" (all variations)
      variations                  SOP Create: every Var<N> FBX at the LOD,
                                  scaled cm → m, one prim per variation at
                                  /<Plant>/protos/Var<N>
      materials                   Material Library: <Plant> (Atlas maps) and
                                  <Plant>_billboard (when the last LOD is a
                                  billboard), prims under /<Plant>/materials
      assign                      Assign Material: the billboard material
                                  when "lod" is the billboard LOD
  /stage/<Plant>_instancer        Point Instancer at /<Plant>_instances:
                                  prototypes /<Plant>/protos/*, picked by the
                                  point attribute s@variant ("Var3"); its
                                  internal SOP has example points (grid →
                                  scatter → variant / orient / pscale) to
                                  replace with your own.

msg keys: name, lod, max_lod, billboard_lod (or None), variations
[{name, template ("…/Var1_LOD{lod}.fbx"), lods}], maps, billboard,
renderer.
"""

import hou

from backpack_hou import stage_materials
from backpack_hou.pipeline_ops import _unique, add_to_stage, safe_name

# Quixel FBX files are in centimetres.
FBX_SCALE = 0.01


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
    sub.setComment("Backpack: Quixel plant, %d variations" % len(variations))
    _add_parms(sub, max_lod, billboard_lod)
    sub.parm("lod").set(min(int(msg.get("lod", 0)), max_lod))

    geo = _variations(sub, root, variations)
    lib = sub.createNode("materiallibrary", "materials")
    lib.setInput(0, geo)
    lib.parm("matpathprefix").set(root + "/materials/")
    atlas = stage_materials.build_in(lib, name, msg.get("maps", {}), renderer, foliage=True)
    atlas_prim = root + "/materials/" + hou.node(atlas).name()
    material = atlas_prim
    if billboard_lod is not None and billboard:
        board = stage_materials.build_in(lib, name + "_billboard", billboard, renderer, foliage=True)
        board_prim = root + "/materials/" + hou.node(board).name()
        material = '`ifs(ch("../lod") >= ch("../billboard_lod"), "%s", "%s")`' % (board_prim, atlas_prim)

    assign = sub.createNode("assignmaterial", "assign")
    assign.setInput(0, lib)
    assign.parm("primpattern1").set(root + "/protos/*")
    assign.parm("matspecpath1").set(material)
    sub.node("output0").setInput(0, assign)
    sub.layoutChildren()
    add_to_stage(sub)

    _instancer(stage, sub, name, root, [v["name"] for v in variations])
    sub.setSelected(True, clear_all_selected=True)
    return sub.path()


def _add_parms(sub, max_lod: int, billboard_lod) -> None:
    group = sub.parmTemplateGroup()
    lod = hou.IntParmTemplate(
        "lod", "LOD", 1, default_value=(0,), min=0, max=max_lod,
        min_is_strict=True, max_is_strict=True,
        help="Level of detail of every variation (0 = full detail).")
    board = hou.IntParmTemplate(
        "billboard_lod", "Billboard LOD", 1,
        default_value=(billboard_lod if billboard_lod is not None else -1,),
        help="The LOD that is a billboard and uses the billboard material (-1: none).")
    folder = hou.FolderParmTemplate("backpack", "Backpack Plant", (lod, board))
    group.append(folder)
    sub.setParmTemplateGroup(group)


def _variations(sub, root: str, variations: list):
    """SOP Create with every variation as its own prim under root/protos."""
    sc = sub.createNode("sopcreate", "variations")
    sc.setInput(0, sub.indirectInputs()[0])
    sc.parm("primpath").set(root + "/protos")
    sc.parm("enable_pathprefix").set(1)
    sc.parm("pathprefix").set(root + "/protos/")
    sc.parm("topologyhandling").set("static")
    net = sc.node("sopnet/create")
    merge = net.createNode("merge", "variations")
    # File SOP → … create → sopnet → variations (SOP Create) → the subnet
    lod_parm = "../../../../lod"
    for i, var in enumerate(variations):
        top = max(int(l) for l in var["lods"])
        expr = '`min(ch("%s"), %d)`' % (lod_parm, top)
        reader = net.createNode("file", var["name"])
        reader.parm("file").set(var["template"].replace("{lod}", expr))
        tag = net.createNode("attribwrangle", "name_" + var["name"])
        tag.parm("class").set("primitive")
        tag.parm("snippet").set('s@name = "%s";' % var["name"])
        tag.setInput(0, reader)
        merge.setInput(i, tag)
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


def _instancer(stage, sub, name: str, root: str, var_names: list):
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
    scatter = inst.createNode("scatter", "scatter")
    scatter.parm("npts").set(100)
    scatter.setInput(0, grid)
    attrs = inst.createNode("attribwrangle", "instance_attributes")
    attrs.parm("snippet").set(
        "// s@variant picks the prototype (its prim name); orient and pscale\n"
        "// place each instance.\n"
        "string variants[] = {%s};\n"
        "s@variant = variants[int(rand(@ptnum + 0.618) * len(variants))];\n"
        "p@orient = quaternion(radians(rand(@ptnum + 7.31) * 360), {0, 1, 0});\n"
        "f@pscale = fit01(rand(@ptnum + 3.17), 0.8, 1.2);\n"
        % ", ".join('"%s"' % n for n in var_names))
    attrs.setInput(0, scatter)
    out = inst.createNode("null", "OUT_points")
    out.setInput(0, attrs)
    out.setDisplayFlag(True)
    out.setRenderFlag(True)
    inst.layoutChildren()
    inst.moveToGoodPosition()
    inst.setDisplayFlag(True)
    return inst
