"""Materials for Solaris, built in the Material Library LOP the user has active.

active_material_library()            the library to build in (never created)
build_stage_material(name, maps, renderer)
    renderer "redshift" → RS material builder (material_builder.build_rs_material)
             "karma"    → Karma Material Builder (MaterialX standard surface)
             "mtlx"     → MaterialX Builder
             "arnold_mtlx" → USD MaterialX Builder (Arnold), as HtoA's tool makes it,
                             with an Arnold MtlX Color Correct after the albedo
                             (× AO) and, for foliage, a referenced copy after the
                             translucency
             "arnold"   → Arnold Material Builder (standard_surface)

Map keys are Moseng's Backpack sub-types (albedo, ao, normal, bump, roughness,
metallic, specular, emissive, opacity, translucency, displacement).
"""

import re

import hou

RENDERERS = ("redshift", "karma", "mtlx", "arnold", "arnold_mtlx")

# sub-type → (standard surface input, image type, colour data)
_MTLX_PORTS = {
    "albedo": ("base_color", "color3", True),
    "roughness": ("specular_roughness", "default", False),
    "metallic": ("metalness", "default", False),
    "specular": ("specular_color", "color3", True),
    "emissive": ("emission_color", "color3", True),
    "opacity": ("opacity", "color3", False),
    "translucency": ("transmission", "default", False),
}
_ARNOLD_PORTS = {
    "albedo": ("base_color", True),
    "roughness": ("specular_roughness", False),
    "metallic": ("metalness", False),
    "specular": ("specular_color", True),
    "emissive": ("emission_color", True),
    "opacity": ("opacity", False),
    "translucency": ("transmission", False),
}
# Single-channel inputs read the image's red channel.
_ARNOLD_FLOAT = {"specular_roughness", "metalness", "transmission"}

_ORDER = ("albedo", "ao", "normal", "bump", "roughness", "metallic", "specular",
          "emissive", "opacity", "translucency", "displacement")


def _is_library(node) -> bool:
    return node is not None and node.type().name() == "materiallibrary"


def active_material_library():
    """The Material Library LOP the user is working in: the one open in the
    Network Editor (or containing it), else the current / selected one,
    else the only one in /stage. None if there is no clear choice."""
    candidates = []
    if hou.isUIAvailable():
        editor = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
        if editor is not None:
            node = editor.pwd()
            while node is not None:
                candidates.append(node)
                node = node.parent()
            candidates.append(editor.currentNode())
    candidates.extend(hou.selectedNodes())
    for node in candidates:
        if _is_library(node):
            return node
    stage = hou.node("/stage")
    libs = [n for n in stage.allSubChildren() if _is_library(n)] if stage else []
    return libs[0] if len(libs) == 1 else None


def build_stage_material(name: str, maps: dict, renderer: str = "redshift") -> str:
    """Build the material in the active Material Library; returns its path."""
    if renderer not in RENDERERS:
        raise ValueError("unknown renderer %r" % renderer)
    lib = active_material_library()
    if lib is None:
        raise RuntimeError(
            "No active Material Library: select a Material Library LOP "
            "in /stage (or dive into one) and send again."
        )
    path = build_in(lib, name, maps, renderer)
    node = hou.node(path)
    node.setSelected(True, clear_all_selected=True)
    return path


def check_renderer(renderer: str) -> None:
    """Raise if `renderer` is unknown or not installed in this Houdini."""
    if renderer not in RENDERERS:
        raise ValueError("unknown renderer %r" % renderer)
    vop = hou.vopNodeTypeCategory()
    if renderer == "redshift" and hou.nodeType(vop, "redshift_vopnet") is None:
        raise RuntimeError("Redshift is not available in this Houdini.")
    if renderer == "arnold" and hou.nodeType(vop, "arnold_materialbuilder") is None:
        raise RuntimeError("Arnold (HtoA) is not available in this Houdini.")


def build_in(lib, name: str, maps: dict, renderer: str, foliage: bool = False) -> str:
    """Build the material inside `lib` (a Material Library LOP or matnet).

    `foliage`: translucency lights thin leaves from behind (thin-walled
    subsurface) instead of making them transmissive."""
    check_renderer(renderer)
    if renderer == "redshift":
        from hassan_hou.material_builder import build_rs_material
        return build_rs_material(name, maps, parent_path=lib.path(), foliage=foliage)
    if renderer == "arnold":
        return _build_arnold(lib, name, maps, foliage)
    return _build_mtlx(lib, name, maps, renderer, foliage)


def can_promote_files(renderer: str) -> bool:
    """Whether promote_files works: Redshift's texture path is not an input."""
    return renderer != "redshift"


def promote_files(material_path: str) -> list:
    """Expose each texture's file path (img_<type>) as the material input
    "<type>_file", so a material that specializes this one can swap the
    textures and keep the rest of the network. Returns the types."""
    mat = hou.node(material_path)
    promoted = []
    for img in mat.children():
        if not img.name().startswith("img_"):
            continue
        sub_type = img.name()[len("img_"):]
        parm = "filename" if img.type().name() == "arnold::image" else "file"
        gen = img.insertParmGenerator(parm, hou.vopParmGenType.Parameter, False)
        gen.parm("parmname").set(sub_type + "_file")
        gen.parm("parmlabel").set(sub_type.capitalize() + " File")
        promoted.append(sub_type)
    mat.layoutChildren()
    return promoted


def _thin_leaf(surface, color_node) -> None:
    """Translucent thin leaves: subsurface colour from the map, thin-walled."""
    surface.setNamedInput("subsurface_color", color_node, 0)
    for parm, value in (("subsurface", 0.5), ("thin_walled", 1)):
        p = surface.parm(parm)
        if p is not None:
            p.set(value)


def _sorted(maps: dict):
    return sorted(maps.items(), key=lambda kv: _ORDER.index(kv[0]) if kv[0] in _ORDER else len(_ORDER))


def _node_name(lib, name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_]", "_", name or "").strip("_") or "Material"
    if base[0].isdigit():
        base = "_" + base
    unique, i = base, 1
    while lib.node(unique) is not None:
        i += 1
        unique = "%s%d" % (base, i)
    return unique


# ── MaterialX / Karma / Arnold MaterialX ──────────────────────────────────────

def _build_mtlx(lib, name: str, maps: dict, renderer: str, foliage: bool = False) -> str:
    import voptoolutils

    node_name = _node_name(lib, name)
    sub = lib.createNode("subnet", node_name)
    if renderer == "karma":
        voptoolutils._setupMtlXBuilderSubnet(
            subnet_node=sub, name=node_name, mask=voptoolutils.KARMAMTLX_TAB_MASK,
            folder_label="Karma Material Builder", render_context="kma")
    elif renderer == "arnold_mtlx":
        # Same as HtoA's "USD MaterialX Builder (Arnold)" tool.
        voptoolutils._setupMtlXBuilderSubnet(
            subnet_node=sub, name=node_name, mask="ArnoldMaterialX " + voptoolutils.MTLX_TAB_MASK,
            folder_label="USD MaterialX Builder (Arnold)", render_context="mtlx")
        folder = sub.parm("folder1")
        if folder is not None:
            folder.set(1)
    else:
        voptoolutils._setupMtlXBuilderSubnet(
            subnet_node=sub, name=node_name, mask=voptoolutils.MTLX_TAB_MASK,
            folder_label="MaterialX Builder", render_context="mtlx")
    sub.setComment("Hassan: " + name)
    surface = sub.node("mtlxstandard_surface")
    displace = sub.node("mtlxdisplacement")
    corrections = []   # Arnold MtlX Color Corrects; later ones reference the first

    def correct(node, label):
        if renderer != "arnold_mtlx":
            return node
        cc = sub.createNode("arnold::mtlxcolor_correct", "color_correct" + label)
        cc.setNamedInput("input", node, 0)
        if corrections:
            first = corrections[0]
            for parm in first.parms():
                own = cc.parm(parm.name())
                if own is not None and parm.name() != "signature" and not parm.name().startswith("input"):
                    own.set(parm)   # channel reference
        corrections.append(cc)
        return cc

    def image(sub_type, path, signature, color):
        img = sub.createNode("mtlximage", "img_" + sub_type)
        img.parm("signature").set(signature)
        img.parm("file").set(path)
        img.parm("filecolorspace").set("srgb_texture" if color else "Raw")
        return img

    for sub_type, path in _sorted(maps):
        if sub_type == "ao":
            continue
        if sub_type == "albedo":
            img = image("albedo", path, "color3", True)
            if "ao" in maps:
                ao = image("ao", maps["ao"], "color3", False)
                mul = sub.createNode("mtlxmultiply", "albedo_x_ao")
                mul.parm("signature").set("color3")
                mul.setNamedInput("in1", img, 0)
                mul.setNamedInput("in2", ao, 0)
                img = mul
            surface.setNamedInput("base_color", correct(img, ""), 0)
        elif sub_type == "normal":
            img = image("normal", path, "vector3", False)
            nmap = sub.createNode("mtlxnormalmap", "normalmap")
            nmap.setNamedInput("in", img, 0)
            surface.setNamedInput("normal", nmap, 0)
        elif sub_type == "bump":
            if "normal" in maps:
                continue   # a normal map takes priority
            img = image("bump", path, "default", False)
            bump = sub.createNode("mtlxbump", "bump")
            bump.setNamedInput("height", img, 0)
            surface.setNamedInput("normal", bump, 0)
        elif sub_type == "displacement":
            if displace is not None:
                displace.setNamedInput("displacement", image("displacement", path, "default", False), 0)
        elif sub_type == "translucency" and foliage:
            _thin_leaf(surface, correct(image("translucency", path, "color3", True), "_translucency"))
        elif sub_type in _MTLX_PORTS:
            port, signature, color = _MTLX_PORTS[sub_type]
            surface.setNamedInput(port, image(sub_type, path, signature, color), 0)
            if sub_type == "emissive":
                surface.parm("emission").set(1.0)
    sub.layoutChildren()
    return sub.path()


# ── Arnold ───────────────────────────────────────────────────────────────────

def _build_arnold(lib, name: str, maps: dict, foliage: bool = False) -> str:
    builder = lib.createNode("arnold_materialbuilder", _node_name(lib, name))
    builder.setComment("Hassan: " + name)
    out = builder.node("OUT_material")
    surface = builder.createNode("arnold::standard_surface", "standard_surface")
    out.setNamedInput("surface", surface, 0)

    def image(sub_type, path, color):
        img = builder.createNode("arnold::image", "img_" + sub_type)
        img.parm("filename").set(path)
        if not color:
            img.parm("color_space").set("Raw")
        return img

    for sub_type, path in _sorted(maps):
        if sub_type == "ao":
            continue
        if sub_type == "albedo":
            img = image("albedo", path, True)
            if "ao" in maps:
                mul = builder.createNode("arnold::multiply", "albedo_x_ao")
                mul.setNamedInput("input1", img, 0)
                mul.setNamedInput("input2", image("ao", maps["ao"], False), 0)
                img = mul
            surface.setNamedInput("base_color", img, 0)
        elif sub_type == "normal":
            nmap = builder.createNode("arnold::normal_map", "normal_map")
            nmap.setNamedInput("input", image("normal", path, False), 0)
            surface.setNamedInput("normal", nmap, 0)
        elif sub_type == "bump":
            if "normal" in maps:
                continue
            bump = builder.createNode("arnold::bump2d", "bump2d")
            bump.setNamedInput("bump_map", image("bump", path, False), 1)   # r
            surface.setNamedInput("normal", bump, 0)
        elif sub_type == "displacement":
            out.setNamedInput("displacement", image("displacement", path, False), 1)   # r
        elif sub_type == "translucency" and foliage:
            _thin_leaf(surface, image("translucency", path, True))
        elif sub_type in _ARNOLD_PORTS:
            port, color = _ARNOLD_PORTS[sub_type]
            output = 1 if port in _ARNOLD_FLOAT else 0   # r, or rgba
            surface.setNamedInput(port, image(sub_type, path, color), output)
            if sub_type == "emissive":
                surface.parm("emission").set(1.0)
    builder.layoutChildren()
    return builder.path()
