"""Redshift material network builder.

Two entry points
────────────────
add_texture_to_active_builder(abs_path, sub_type)
    Adds a single redshift::TextureSampler to whatever VOP network is
    currently open in the Network Editor.
    Node is named  rsTexture_<filename_stem>  (not the sub_type label).

build_rs_material(mat_name, maps, parent_path="/mat")
    Creates a full redshift_vopnet with RS OpenPBR Material wired to all
    supplied texture maps.

Network layout (matches RS Material Builder reference)
───────────────────────────────────────────────────────
 rsTexture_Albedo ─┐
                   ├─ RSColorComposite (Multiply) ──→ base_color
 rsTexture_Ao ─────┘
 rsTexture_Roughness ──────────────────────────────→ specular_roughness
 rsTexture_Metallic  ──────────────────────────────→ base_metalness
 rsTexture_Normal ──→ rsBumpMap (tangent) ─────────→ geometry_normal
 rsTexture_Displacement ──→ rsDisplacement ────────→ geometry_displacement
 rsTexture_Specular ────────────────────────────────→ specular_color
 rsTexture_Emissive ────────────────────────────────→ emission_color
 rsTexture_Opacity ─────────────────────────────────→ geometry_opacity
 OpenPBR.outColor ──────────────────────────────────→ redshift_material.Surface
"""

import re
from pathlib import Path

# ─────────────────────────────────────────────────────────────────────────────
# Port name table  sub_type → (mat_input_port | None, is_raw)
# ─────────────────────────────────────────────────────────────────────────────

_OPENPBR_PORTS: dict[str, tuple[str | None, bool]] = {
    "albedo"      : ("base_color",            False),
    "normal"      : ("geometry_normal",       True ),   # via rsBumpMap
    "bump"        : ("geometry_normal",       True ),   # via rsBumpMap
    "roughness"   : ("specular_roughness",    True ),
    "metallic"    : ("base_metalness",        True ),
    "specular"    : ("specular_color",        False),
    "emissive"    : ("emission_color",        False),
    "opacity"     : ("geometry_opacity",      True ),
    "displacement": (None,                    True ),   # rsDisplacement → output node
    "ao"          : (None,                    True ),   # composited with albedo
    "translucency": ("transmission_weight",   True ),
    "gloss"       : (None,                    True ),
}

_SM_PORTS: dict[str, tuple[str | None, bool]] = {
    "albedo"      : ("diffuse_color",  False),
    "normal"      : ("bump_input",     True ),
    "bump"        : ("bump_input",     True ),
    "roughness"   : ("refl_roughness", True ),
    "metallic"    : ("refl_metalness", True ),
    "specular"    : ("refl_color",     False),
    "emissive"    : ("emission_color", False),
    "opacity"     : ("opacity_color",  True ),
    "displacement": (None,             True ),
    "ao"          : (None,             True ),
    "translucency": ("ms_amount",      True ),
    "gloss"       : (None,             True ),
}

_PREFERRED_ORDER = [
    "albedo", "ao", "normal", "bump", "roughness", "metallic",
    "specular", "emissive", "opacity", "translucency",
    "displacement", "gloss",
]

_COL_TEX    = -4.0
_COL_MID    = -2.0
_COL_MAT    =  0.0
_COL_OUT    =  2.0
_ROW_STEP   =  1.1


# ─────────────────────────────────────────────────────────────────────────────
# 1.  Add a single texture node to the active RS Material Builder
# ─────────────────────────────────────────────────────────────────────────────

def add_texture_to_active_builder(abs_path: str, sub_type: str = "") -> str:
    """Create one redshift::TextureSampler in the active VOP network.

    The node is named  rsTexture_<filename_stem>  (e.g. rsTexture_rock_albedo_4k).
    Raises RuntimeError if no RS Material Builder is open in the Network Editor.
    """
    import hou

    editor = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
    if editor is None:
        raise RuntimeError(
            "No Network Editor pane is open.\n"
            "Navigate inside an RS Material Builder first."
        )
    pwd = editor.pwd()
    if pwd is None or pwd.childTypeCategory() != hou.vopNodeTypeCategory():
        raise RuntimeError(
            "Active network '%s' is not a VOP / material builder.\n"
            "Navigate inside an RS Material Builder first."
            % (pwd.path() if pwd else "?")
        )

    stem     = re.sub(r"[^A-Za-z0-9_]", "_", Path(abs_path).stem).strip("_")
    tex_name = "rsTexture_" + (stem or "Texture")

    tex = pwd.createNode("redshift::TextureSampler", tex_name)
    _set_parm(tex, "tex0", abs_path)

    cfg = _OPENPBR_PORTS.get(sub_type)
    is_raw = cfg[1] if cfg else True
    if is_raw:
        _set_parm_int(tex, "tex0_colorSpace", 1)

    tex.moveToGoodPosition()
    tex.setSelected(True, clear_all_selected=True)
    tex.setCurrent(True)

    _notify("Added %s  →  %s" % (tex_name, pwd.path()))
    return tex.path()


# ─────────────────────────────────────────────────────────────────────────────
# 2.  Build a full material network in /mat
# ─────────────────────────────────────────────────────────────────────────────

def build_rs_material(
    mat_name: str,
    maps: dict[str, str],
    parent_path: str = "/mat",
    foliage: bool = False,
) -> str:
    """Build a Redshift VOP network matching the RS Material Builder layout.

    Returns the Houdini path of the created redshift_vopnet.
    """
    import hou

    # ── Resolve parent ────────────────────────────────────────────────────────
    parent = hou.node(parent_path) or hou.node("/mat")
    if parent is None:
        obj    = hou.node("/obj") or hou.node("/")
        parent = obj.createNode("matnet", "backpack_materials")
        parent.moveToGoodPosition()

    safe_name = re.sub(r"[^A-Za-z0-9_]", "_", mat_name).strip("_") or "Material"

    existing = parent.node(safe_name)
    if existing:
        existing.destroy()

    # ── Create vopnet ─────────────────────────────────────────────────────────
    vopnet = parent.createNode("redshift_vopnet", safe_name)
    vopnet.setComment("Backpack: " + mat_name)
    vopnet.moveToGoodPosition()

    # Destroy auto-generated children but preserve any output/collect node
    # (redshift_material in /mat, redshift_usd_material in a Solaris
    # Material Library — both take Surface and Displacement).
    out_node = None
    for child in list(vopnet.children()):
        type_name = child.type().name().lower()
        is_output = "redshift_material" in type_name or "redshift_usd_material" in type_name
        if is_output and "surface" not in type_name:
            out_node = child   # keep the output node
        else:
            child.destroy()

    # ── Create / locate the redshift_material output node ────────────────────
    if out_node is None:
        out_node = _create_output_node(vopnet)
    if out_node:
        _place(out_node, _COL_OUT, 0)

    # ── Create OpenPBR surface material ──────────────────────────────────────
    mat_node, port_table = _create_surface_material(vopnet)
    _place(mat_node, _COL_MAT, 0)

    # Connect OpenPBR → output node Surface
    if out_node:
        _wire(out_node, "Surface", mat_node)

    # ── Pass 1: create all texture nodes ─────────────────────────────────────
    tex_nodes: dict[str, object] = {}   # sub_type → hou.Node
    tex_rows:  dict[str, float] = {}
    row = 0.0
    for sub_type, abs_path in _sort_maps(maps):
        cfg     = port_table.get(sub_type)
        is_raw  = cfg[1] if cfg else True
        if foliage and sub_type == "translucency":
            is_raw = False   # a colour (subsurface), not data
        tex_name = "rsTexture_" + sub_type.capitalize()
        tex      = vopnet.createNode("redshift::TextureSampler", tex_name)
        _place(tex, _COL_TEX, row)
        _set_parm(tex, "tex0", abs_path)
        if is_raw:
            _set_parm_int(tex, "tex0_colorSpace", 1)
        tex_nodes[sub_type] = tex
        tex_rows[sub_type]  = row
        row -= _ROW_STEP

    # ── Pass 2: wire textures → material ─────────────────────────────────────
    disp_rs = None

    for sub_type, tex in tex_nodes.items():
        cfg  = port_table.get(sub_type)
        port = cfg[0] if cfg else None
        r    = tex_rows[sub_type]

        # ── AO is composited with albedo; skip standalone ─────────────────
        if sub_type == "ao":
            continue

        # ── Albedo: composite with AO if present ─────────────────────────
        if sub_type == "albedo":
            if "ao" in tex_nodes:
                comp = _create_ao_composite(vopnet, tex, tex_nodes["ao"], r)
                if port:
                    _wire(mat_node, port, comp)
            else:
                if port:
                    _wire(mat_node, port, tex)
            continue

        # ── Normal → rsBumpMap (tangent-space, takes priority over bump) ───
        if sub_type == "normal":
            bump = vopnet.createNode("redshift::BumpMap", "rsBumpMap")
            _place(bump, _COL_MID, r)
            _set_parm_int(bump, "inputType", 1)   # 1 = Tangent-Space Normal
            bump.setInput(0, tex, 0)
            _wire(mat_node, "geometry_normal", bump)
            continue

        # ── Bump (height map) — only used when NO normal map present ─────
        if sub_type == "bump":
            if "normal" in tex_nodes:
                continue   # normal map takes priority; skip bump entirely
            existing_bump = vopnet.node("rsBumpMap")
            if existing_bump is None:
                existing_bump = vopnet.createNode("redshift::BumpMap", "rsBumpMap")
                _place(existing_bump, _COL_MID, r)
                _set_parm_int(existing_bump, "inputType", 0)   # 0 = Height/Bump
            existing_bump.setInput(0, tex, 0)
            _wire(mat_node, "geometry_normal", existing_bump)
            continue

        # ── Displacement → rsDisplacement → output node Displacement ─────
        if sub_type == "displacement":
            if disp_rs is None:
                disp_rs = vopnet.createNode("redshift::Displacement", "rsDisplacement")
                _place(disp_rs, _COL_MID, r)
            disp_rs.setInput(0, tex, 0)
            # Wire to output node's Displacement port (not OpenPBR)
            if out_node:
                _wire(out_node, "Displacement", disp_rs)
            continue

        # ── Foliage: translucency lights thin leaves from behind ─────────
        if sub_type == "translucency" and foliage and port_table is _OPENPBR_PORTS:
            _wire(mat_node, "subsurface_color", tex)
            _set_parm(mat_node, "subsurface_weight", 0.5)
            _set_parm_int(mat_node, "geometry_thin_walled", 1)
            continue

        # ── Everything else: direct wire ─────────────────────────────────
        if port:
            _wire(mat_node, port, tex)

    vopnet.layoutChildren()
    _navigate_to(vopnet)
    _notify("Material ready: %s  →  %s" % (mat_name, vopnet.path()))
    return vopnet.path()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _create_surface_material(vopnet) -> tuple:
    """Scan available VOP types for any Redshift OpenPBR variant.

    Falls back to StandardMaterial so something always gets built.
    """
    import hou
    vop_cat   = hou.vopNodeTypeCategory()
    all_types = vop_cat.nodeTypes()

    # Dynamic scan — catches any RS OpenPBR name variant
    candidates = [
        n for n in all_types
        if "openpbr" in n.lower()
    ]
    # Prefer names that also contain "redshift"
    candidates.sort(key=lambda n: (0 if "redshift" in n.lower() else 1))

    for node_type in candidates:
        try:
            node = vopnet.createNode(node_type, "RS_OpenPBR")
            _notify("OpenPBR node created: '%s'" % node_type)
            return node, _OPENPBR_PORTS
        except Exception:
            pass

    # Hard-coded fallback list
    for node_type in (
        "redshift::OpenPBRSurface",
        "redshift::OpenPBRMaterial",
        "redshift::RSOpenPBRSurface",
        "RSOpenPBRSurface",
    ):
        try:
            node = vopnet.createNode(node_type, "RS_OpenPBR")
            _notify("OpenPBR node created: '%s'" % node_type)
            return node, _OPENPBR_PORTS
        except Exception:
            pass

    # Last resort: StandardMaterial
    _notify("WARNING: OpenPBR not found, using StandardMaterial. "
            "Run 'RS Node Diag' on the shelf to see available types.")
    node = vopnet.createNode("redshift::StandardMaterial", "RS_Material")
    return node, _SM_PORTS


def _create_output_node(vopnet):
    """Create the redshift_material output/collect node inside the vopnet."""
    for type_name in ("redshift_material", "redshift::redshift_material"):
        try:
            node = vopnet.createNode(type_name, "redshift_material1")
            return node
        except Exception:
            pass
    _notify("Note: could not create redshift_material output node — RS may "
            "locate the surface material automatically.")
    return None


def _create_ao_composite(vopnet, albedo_tex, ao_tex, row):
    """Create RSColorComposite (Multiply) blending albedo × AO."""
    comp = None
    for type_name in ("redshift::RSColorComposite", "RSColorComposite",
                      "redshift::ColorComposite"):
        try:
            comp = vopnet.createNode(type_name, "rsAO_Composite")
            break
        except Exception:
            pass
    if comp is None:
        _notify("WARNING: RSColorComposite node not available — "
                "wiring albedo directly without AO composite.")
        return albedo_tex

    _place(comp, _COL_MID, row)

    # Input 0 = base_color (albedo), Input 1 = blend_color (ao)
    try:
        comp.setNamedInput("base_color",  albedo_tex, 0)
        comp.setNamedInput("blend_color", ao_tex,     0)
    except Exception:
        try:
            comp.setInput(0, albedo_tex, 0)
            comp.setInput(1, ao_tex,     0)
        except Exception:
            pass

    # Composite mode — Multiply.  Parameter name varies by RS version;
    # try the most common ones.  Typical index: 3 = Multiply.
    for parm_name in ("compositingMode", "blendMode", "compositeMode", "mode"):
        p = comp.parm(parm_name)
        if p is not None:
            p.set(3)   # 3 = Multiply in most RS versions
            break

    return comp


def _wire(dst, dst_port: str, src) -> None:
    """Connect src output[0] → dst named input port."""
    try:
        dst.setNamedInput(dst_port, src, 0)
        return
    except Exception:
        pass
    try:
        idx = dst.inputIndex(dst_port)
        if idx >= 0:
            dst.setInput(idx, src, 0)
            return
    except Exception:
        pass
    print("[Backpack] WARN: could not connect %s → %s.%s"
          % (src.name(), dst.name(), dst_port))


def _sort_maps(maps: dict[str, str]) -> list[tuple[str, str]]:
    ordered, extras = [], []
    for key in _PREFERRED_ORDER:
        if key in maps:
            ordered.append((key, maps[key]))
    for key, val in maps.items():
        if key not in _PREFERRED_ORDER:
            extras.append((key, val))
    return ordered + sorted(extras)


def _place(node, col: float, row: float) -> None:
    import hou
    try:
        node.setPosition(hou.Vector2(col, row))
    except Exception:
        pass


def _set_parm(node, name: str, value) -> None:
    try:
        p = node.parm(name)
        if p is not None:
            p.set(value)
    except Exception:
        pass


def _set_parm_int(node, name: str, value: int) -> None:
    try:
        p = node.parm(name)
        if p is not None:
            p.set(value)
    except Exception:
        pass


def _navigate_to(node) -> None:
    try:
        node.setSelected(True, clear_all_selected=True)
        node.setCurrent(True)
    except Exception:
        pass
    try:
        import hou
        editor = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
        if editor:
            editor.setCurrentNode(node)
            editor.frameSelection()
    except Exception:
        pass


def _notify(msg: str) -> None:
    try:
        import hou
        hou.ui.setStatusMessage(
            "[Backpack] " + msg,
            severity=hou.severityType.Message,
        )
    except Exception:
        pass
    print("[Backpack] " + msg)
