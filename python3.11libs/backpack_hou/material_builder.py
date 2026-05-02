"""Redshift material network builder.

Given a material name and a dict of { sub_type: abs_path }, creates a complete
Redshift VOP network inside /mat (or a specified parent).

Network topology
────────────────
  rsTexture_Albedo       ──►  RS_StandardMaterial.diffuse_color
  rsTexture_Normal       ──►  rsBumpMap.input  ──►  RS_StandardMaterial.bump_input
  rsTexture_Roughness    ──►  RS_StandardMaterial.refl_roughness
  rsTexture_Metallic     ──►  RS_StandardMaterial.refl_metalness
  rsTexture_Specular     ──►  RS_StandardMaterial.refl_color
  rsTexture_Emissive     ──►  RS_StandardMaterial.emission_color
  rsTexture_Opacity      ──►  RS_StandardMaterial.opacity_color
  rsTexture_AO           ──►  (connected to RS_StandardMaterial.overall_color)
  rsTexture_Displacement ──►  rsDisplacement.texMap  ──►  Material_Output[1]
  RS_StandardMaterial    ──►  Material_Output[0]
"""

import re

# ─────────────────────────────────────────────────────────────────────────────
# Mapping: sub_type → (rs_port_name | None, needs_bump_node, is_raw_linear)
#
#   rs_port_name   – named input on redshift::StandardMaterial, or None
#   needs_bump     – True  → route through redshift::BumpMap first
#   is_raw         – True  → set texture color space to RAW (non-color data)
# ─────────────────────────────────────────────────────────────────────────────
_MAP_CONFIG: dict[str, tuple[str | None, bool, bool]] = {
    "albedo"      : ("diffuse_color",    False, False),
    "normal"      : ("bump_input",       True,  True ),
    "bump"        : ("bump_input",       True,  True ),
    "roughness"   : ("refl_roughness",   False, True ),
    "metallic"    : ("refl_metalness",   False, True ),
    "specular"    : ("refl_color",       False, False),
    "emissive"    : ("emission_color",   False, False),
    "opacity"     : ("opacity_color",    False, True ),
    "ao"          : ("overall_color",    False, True ),
    "displacement": (None,               False, True ),   # handled separately
    "gloss"       : (None,               False, True ),   # no direct port
    "translucency": ("ms_amount",        False, True ),
}

# Column x-positions for visual layout
_COL_TEX   = -3.5
_COL_MID   = -1.5   # BumpMap, Displacement
_COL_MAT   =  0.5
_COL_OUT   =  2.5

_ROW_STEP  = 1.0    # vertical spacing between nodes


def build_rs_material(
    mat_name: str,
    maps: dict[str, str],
    parent_path: str = "/mat",
) -> None:
    """Build a Redshift VOP network for *mat_name* inside *parent_path*.

    Parameters
    ----------
    mat_name    Human-readable material name (e.g. "Rock_Mossy_01").
    maps        {sub_type: absolute_path_string}  e.g. {"albedo": "C:/..."}
    parent_path Houdini path to the Material Network node (default "/mat").
    """
    import hou

    # ── Find / create parent matnet ──────────────────────────────────────────
    parent = hou.node(parent_path)
    if parent is None:
        obj = hou.node("/obj")
        parent = obj.createNode("matnet", "backpack_materials")
        parent.moveToGoodPosition()

    # ── Safe Houdini node name ────────────────────────────────────────────────
    safe_name = re.sub(r"[^A-Za-z0-9_]", "_", mat_name).strip("_") or "Material"

    # Destroy any existing node with the same name (re-import)
    existing = parent.node(safe_name)
    if existing:
        existing.destroy()

    # ── Create redshift_vopnet ────────────────────────────────────────────────
    vopnet = parent.createNode("redshift_vopnet", safe_name)
    vopnet.setComment("Backpack: " + mat_name)
    vopnet.moveToGoodPosition()

    # ── Create RS Standard Material ───────────────────────────────────────────
    std_mat = _make_node(vopnet, "redshift::StandardMaterial", "RS_StandardMaterial")
    _place(std_mat, _COL_MAT, 0)

    # ── Create collect / output node ─────────────────────────────────────────
    collect = _make_node(vopnet, "collect", "Material_Output")
    _place(collect, _COL_OUT, 0)
    _connect(collect, 0, std_mat, 0)

    # ── Build texture nodes ───────────────────────────────────────────────────
    row        = 0
    disp_node  = None       # rsDisplacement (created lazily)

    for sub_type, abs_path in maps.items():
        cfg = _MAP_CONFIG.get(sub_type)
        if cfg is None:
            # Unknown sub_type — create a bare texture node, no wiring
            cfg = (None, False, True)

        rs_port, needs_bump, is_raw = cfg

        # ── rsTexture_<SubType> ───────────────────────────────────────────────
        tex_label = "rsTexture_" + sub_type.capitalize()
        tex = _make_node(vopnet, "redshift::TextureSampler", tex_label)
        _place(tex, _COL_TEX, row)

        # Set texture path
        _set_parm(tex, "tex0", abs_path)

        # Mark non-color data as RAW so Redshift doesn't apply gamma
        if is_raw:
            _set_parm_int(tex, "tex0_colorSpace", 1)   # 1 = Raw / Linear

        # ── Intermediate nodes ────────────────────────────────────────────────
        if sub_type in ("normal", "bump") and needs_bump:
            bump = _make_node(vopnet, "redshift::BumpMap", "rsBumpMap")
            _place(bump, _COL_MID, row)
            # inputType: 0=height/bump, 1=tangent-space normal, 2=object-space
            _set_parm_int(bump, "inputType", 1 if sub_type == "normal" else 0)
            _connect(bump, bump.inputIndex("input"), tex, 0)
            # Wire bump → StandardMaterial
            if rs_port:
                idx = _port_index(std_mat, rs_port)
                if idx >= 0:
                    _connect(std_mat, idx, bump, 0)

        elif sub_type == "displacement":
            if disp_node is None:
                disp_node = _make_node(vopnet, "redshift::Displacement", "rsDisplacement")
                _place(disp_node, _COL_MID, row)
                # Connect rsDisplacement → collect displacement port (port 1)
                _connect(collect, 1, disp_node, 0)
            _connect(disp_node, disp_node.inputIndex("texMap"), tex, 0)

        else:
            # Direct wire → StandardMaterial
            if rs_port:
                idx = _port_index(std_mat, rs_port)
                if idx >= 0:
                    _connect(std_mat, idx, tex, 0)

        row -= _ROW_STEP

    # ── Final layout ─────────────────────────────────────────────────────────
    vopnet.layoutChildren()

    # Select the vopnet so the user sees it
    try:
        vopnet.setSelected(True, clear_all_selected=True)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _make_node(parent, node_type: str, name: str):
    """Create a VOP node; return it."""
    import hou
    n = parent.createNode(node_type, name)
    return n


def _place(node, col: float, row: float) -> None:
    """Set node position in the network editor."""
    import hou
    try:
        node.setPosition(hou.Vector2(col, row))
    except Exception:
        pass


def _set_parm(node, parm_name: str, value) -> None:
    """Set a string parameter, silently skipping if it doesn't exist."""
    try:
        p = node.parm(parm_name)
        if p is not None:
            p.set(value)
    except Exception:
        pass


def _set_parm_int(node, parm_name: str, value: int) -> None:
    """Set an integer parameter, silently skipping if it doesn't exist."""
    try:
        p = node.parm(parm_name)
        if p is not None:
            p.set(value)
    except Exception:
        pass


def _port_index(node, port_name: str) -> int:
    """Return the numeric index of a named input port, or -1 if not found."""
    try:
        return node.inputIndex(port_name)
    except Exception:
        return -1


def _connect(dst, dst_port: int, src, src_port: int = 0) -> None:
    """Wire src→dst, ignoring errors (e.g. port not found)."""
    try:
        if dst_port >= 0:
            dst.setInput(dst_port, src, src_port)
    except Exception:
        pass
