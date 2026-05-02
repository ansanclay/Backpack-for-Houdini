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
  rsTexture_AO           ──►  RS_StandardMaterial.overall_color
  rsTexture_Displacement ──►  rsDisplacement.texMap ──►  Material_Output[disp]
  RS_StandardMaterial    ──►  Material_Output[surface]
"""

import re

# ─────────────────────────────────────────────────────────────────────────────
# Mapping: sub_type → (rs_port_name | None, needs_bump_node, is_raw_linear)
#
#   rs_port_name  – named input on redshift::StandardMaterial (or None)
#   needs_bump    – True → route through redshift::BumpMap first
#   is_raw        – True → set texture color space to RAW (non-color data)
# ─────────────────────────────────────────────────────────────────────────────
_MAP_CONFIG: dict[str, tuple[str | None, bool, bool]] = {
    "albedo"      : ("diffuse_color",  False, False),
    "normal"      : ("bump_input",     True,  True ),
    "bump"        : ("bump_input",     True,  True ),
    "roughness"   : ("refl_roughness", False, True ),
    "metallic"    : ("refl_metalness", False, True ),
    "specular"    : ("refl_color",     False, False),
    "emissive"    : ("emission_color", False, False),
    "opacity"     : ("opacity_color",  False, True ),
    "ao"          : ("overall_color",  False, True ),
    "displacement": (None,             False, True ),  # handled separately
    "gloss"       : (None,             False, True ),  # no direct RS port
    "translucency": ("ms_amount",      False, True ),
}

# ── Build order — ensures predictable vertical layout ─────────────────────────
_PREFERRED_ORDER = [
    "albedo", "normal", "bump", "roughness", "metallic",
    "specular", "ao", "emissive", "opacity", "translucency",
    "displacement", "gloss",
]

# Column x-positions for the network editor layout
_COL_TEX  = -4.0
_COL_MID  = -2.0   # BumpMap, rsDisplacement
_COL_MAT  =  0.0
_COL_OUT  =  2.0
_ROW_STEP =  1.1   # vertical spacing


def build_rs_material(
    mat_name: str,
    maps: dict[str, str],
    parent_path: str = "/mat",
) -> str:
    """Build a Redshift VOP network for *mat_name* inside *parent_path*.

    Parameters
    ----------
    mat_name    Human-readable material name (e.g. "Rock_Mossy_01").
    maps        {sub_type: absolute_path_string}
    parent_path Houdini path to a Material Network node (default "/mat").

    Returns
    -------
    str  The Houdini node path of the created redshift_vopnet.
    """
    import hou

    # ── Resolve / create parent matnet ───────────────────────────────────────
    parent = hou.node(parent_path)
    if parent is None:
        # Try /mat (exists in most scenes), otherwise create one under /obj
        parent = hou.node("/mat")
    if parent is None:
        obj    = hou.node("/obj") or hou.node("/")
        parent = obj.createNode("matnet", "backpack_materials")
        parent.moveToGoodPosition()

    # ── Safe Houdini node name ────────────────────────────────────────────────
    safe_name = re.sub(r"[^A-Za-z0-9_]", "_", mat_name).strip("_") or "Material"

    # Re-import: destroy existing node with same name
    existing = parent.node(safe_name)
    if existing:
        existing.destroy()

    # ── Create the redshift_vopnet ────────────────────────────────────────────
    vopnet = parent.createNode("redshift_vopnet", safe_name)
    vopnet.setComment("Backpack: " + mat_name)
    vopnet.moveToGoodPosition()

    # ── RS Standard Material ──────────────────────────────────────────────────
    std_mat = _make_node(vopnet, "redshift::StandardMaterial", "RS_StandardMaterial")
    _place(std_mat, _COL_MAT, 0)

    # ── Output / collect node ─────────────────────────────────────────────────
    collect = _make_node(vopnet, "collect", "Material_Output")
    _place(collect, _COL_OUT, 0)
    # Surface → collect port 0
    _connect_named(collect, "surface", std_mat, 0)

    # ── Texture nodes — sorted by preferred order then alphabetical ───────────
    ordered_maps = _sort_maps(maps)
    row       = 0.0
    disp_node = None   # rsDisplacement (created lazily)

    for sub_type, abs_path in ordered_maps:
        cfg = _MAP_CONFIG.get(sub_type, (None, False, True))
        rs_port, needs_bump, is_raw = cfg

        # rsTexture_<SubType>
        tex_label = "rsTexture_" + sub_type.capitalize()
        tex       = _make_node(vopnet, "redshift::TextureSampler", tex_label)
        _place(tex, _COL_TEX, row)
        _set_parm(tex, "tex0", abs_path)
        if is_raw:
            # tex0_colorSpace: 1 = Raw/Linear  (avoids gamma double-apply)
            _set_parm_int(tex, "tex0_colorSpace", 1)

        # ── Route through intermediate node or wire directly ─────────────────
        if sub_type in ("normal", "bump") and needs_bump:
            bump = _get_or_create_bump(vopnet, sub_type, row)
            _connect_index(bump, bump.inputIndex("input"), tex, 0)
            if rs_port:
                _connect_named(std_mat, rs_port, bump, 0)

        elif sub_type == "displacement":
            if disp_node is None:
                disp_node = _make_node(vopnet, "redshift::Displacement", "rsDisplacement")
                _place(disp_node, _COL_MID, row)
                # Displacement → collect "displacement" port
                _connect_named(collect, "displacement", disp_node, 0)
            _connect_named(disp_node, "texMap", tex, 0)

        else:
            if rs_port:
                _connect_named(std_mat, rs_port, tex, 0)

        row -= _ROW_STEP

    # ── Auto-layout then navigate ─────────────────────────────────────────────
    vopnet.layoutChildren()
    _navigate_to(vopnet)

    _notify("Material ready: %s  →  %s" % (mat_name, vopnet.path()))
    return vopnet.path()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _sort_maps(maps: dict[str, str]) -> list[tuple[str, str]]:
    """Return map entries in preferred PBR order."""
    ordered, extras = [], []
    for key in _PREFERRED_ORDER:
        if key in maps:
            ordered.append((key, maps[key]))
    for key, val in maps.items():
        if key not in _PREFERRED_ORDER:
            extras.append((key, val))
    return ordered + sorted(extras)


def _get_or_create_bump(vopnet, sub_type: str, row: float):
    """Return existing rsBumpMap or create one."""
    existing = vopnet.node("rsBumpMap")
    if existing:
        return existing
    import hou
    bump = vopnet.createNode("redshift::BumpMap", "rsBumpMap")
    _place(bump, _COL_MID, row)
    # inputType: 0=Height/Bump, 1=Tangent-space Normal, 2=Object-space Normal
    _set_parm_int(bump, "inputType", 1 if sub_type == "normal" else 0)
    return bump


def _make_node(parent, node_type: str, name: str):
    return parent.createNode(node_type, name)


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


def _connect_named(dst, dst_port_name: str, src, src_port: int = 0) -> None:
    """Connect src → dst by named port on dst. Silently skips on failure."""
    try:
        idx = dst.inputIndex(dst_port_name)
        if idx >= 0:
            dst.setInput(idx, src, src_port)
    except Exception:
        pass


def _connect_index(dst, dst_idx: int, src, src_port: int = 0) -> None:
    """Connect src → dst by numeric port index. Silently skips on failure."""
    try:
        if dst_idx >= 0:
            dst.setInput(dst_idx, src, src_port)
    except Exception:
        pass


def _navigate_to(node) -> None:
    """Select the node and try to jump the network editor to it."""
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
    """Show a non-modal status bar message in Houdini."""
    try:
        import hou
        hou.ui.setStatusMessage(
            "[Backpack] " + msg,
            severity=hou.severityType.Message,
        )
    except Exception:
        pass
    print("[Backpack] " + msg)
