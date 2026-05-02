"""Redshift material network builder.

Two entry points
────────────────
add_texture_to_active_builder(abs_path, sub_type)
    Adds a single redshift::TextureSampler to whatever RS Material Builder
    network is currently open in the Network Editor.

build_rs_material(mat_name, maps, parent_path="/mat")
    Creates a full redshift_vopnet with redshift::OpenPBRSurface wired to
    all supplied texture maps.

OpenPBR wiring
──────────────
  rsTexture_Albedo       ──►  OpenPBR.base_color
  rsTexture_Metallic     ──►  OpenPBR.base_metalness
  rsTexture_Roughness    ──►  OpenPBR.specular_roughness
  rsTexture_Specular     ──►  OpenPBR.specular_color
  rsTexture_Normal       ──►  rsBumpMap(tangent) ──►  OpenPBR.geometry_normal
  rsTexture_Bump         ──►  rsBumpMap(height)  ──►  OpenPBR.geometry_normal
  rsTexture_Emissive     ──►  OpenPBR.emission_color
  rsTexture_Opacity      ──►  OpenPBR.geometry_opacity
  rsTexture_Translucency ──►  OpenPBR.transmission_weight
  rsTexture_Displacement ──►  rsDisplacement  ──►  OpenPBR.geometry_displacement
  rsTexture_AO           ──►  (created, not wired — no direct OpenPBR port)
"""

import re

# ─────────────────────────────────────────────────────────────────────────────
# OpenPBR port map: sub_type → (port_name|None, needs_bump, is_raw)
# ─────────────────────────────────────────────────────────────────────────────
_OPENPBR_CONFIG: dict[str, tuple[str | None, bool, bool]] = {
    "albedo"      : ("base_color",             False, False),
    "normal"      : ("geometry_normal",        True,  True ),  # via BumpMap tangent
    "bump"        : ("geometry_normal",        True,  True ),  # via BumpMap height
    "roughness"   : ("specular_roughness",     False, True ),
    "metallic"    : ("base_metalness",         False, True ),
    "specular"    : ("specular_color",         False, False),
    "emissive"    : ("emission_color",         False, False),
    "opacity"     : ("geometry_opacity",       False, True ),
    "displacement": ("geometry_displacement",  False, True ),  # via rsDisplacement
    "ao"          : (None,                     False, True ),  # no direct OpenPBR port
    "translucency": ("transmission_weight",    False, True ),
    "gloss"       : (None,                     False, True ),
}

_PREFERRED_ORDER = [
    "albedo", "normal", "bump", "roughness", "metallic",
    "specular", "ao", "emissive", "opacity", "translucency",
    "displacement", "gloss",
]

_COL_TEX  = -4.0
_COL_MID  = -2.0
_COL_MAT  =  0.0
_ROW_STEP =  1.1


# ─────────────────────────────────────────────────────────────────────────────
# 1.  Add a single texture to the active RS Material Builder
# ─────────────────────────────────────────────────────────────────────────────

def add_texture_to_active_builder(abs_path: str, sub_type: str = "") -> str:
    """Create a redshift::TextureSampler in the currently active VOP network.

    Raises RuntimeError if the active pane is not inside an RS Material Builder.
    Returns the created node's Houdini path.
    """
    import hou

    # Find the Network Editor that is currently in the foreground
    editor = hou.ui.paneTabOfType(hou.paneTabType.NetworkEditor)
    if editor is None:
        raise RuntimeError(
            "No Network Editor pane is open.\n"
            "Open an RS Material Builder and navigate inside it first."
        )

    pwd = editor.pwd()
    if pwd is None:
        raise RuntimeError("Network Editor has no current network.")

    # Accept any VOP-category network (redshift_vopnet, rs_usd_material_builder, …)
    if pwd.childTypeCategory() != hou.vopNodeTypeCategory():
        raise RuntimeError(
            "Active network '%s' is not a VOP / material builder.\n"
            "Navigate inside an RS Material Builder first." % pwd.path()
        )

    cfg      = _OPENPBR_CONFIG.get(sub_type, (None, False, True))
    is_raw   = cfg[2]
    tex_name = "rsTexture_" + (sub_type.capitalize() or "Texture")
    tex      = pwd.createNode("redshift::TextureSampler", tex_name)
    _set_parm(tex, "tex0", abs_path)
    if is_raw:
        _set_parm_int(tex, "tex0_colorSpace", 1)   # Raw / Linear

    tex.moveToGoodPosition()
    tex.setSelected(True, clear_all_selected=True)
    tex.setCurrent(True)

    _notify("Added %s  →  %s" % (tex_name, pwd.path()))
    return tex.path()


# ─────────────────────────────────────────────────────────────────────────────
# 2.  Build a full OpenPBR material network in /mat
# ─────────────────────────────────────────────────────────────────────────────

def build_rs_material(
    mat_name: str,
    maps: dict[str, str],
    parent_path: str = "/mat",
) -> str:
    """Build a Redshift VOP network with OpenPBR material for *mat_name*.

    Returns the Houdini path of the created redshift_vopnet.
    """
    import hou

    # ── Resolve parent material network ───────────────────────────────────────
    parent = hou.node(parent_path) or hou.node("/mat")
    if parent is None:
        obj    = hou.node("/obj") or hou.node("/")
        parent = obj.createNode("matnet", "backpack_materials")
        parent.moveToGoodPosition()

    # ── Safe node name ────────────────────────────────────────────────────────
    safe_name = re.sub(r"[^A-Za-z0-9_]", "_", mat_name).strip("_") or "Material"

    existing = parent.node(safe_name)
    if existing:
        existing.destroy()

    # ── Create redshift_vopnet ────────────────────────────────────────────────
    vopnet = parent.createNode("redshift_vopnet", safe_name)
    vopnet.setComment("Backpack: " + mat_name)
    vopnet.moveToGoodPosition()

    # ── OpenPBR surface material ──────────────────────────────────────────────
    # Try OpenPBR first; fall back to StandardMaterial for older RS builds
    openpbr = _try_create_openpbr(vopnet)
    _place(openpbr, _COL_MAT, 0)

    # ── Texture nodes ─────────────────────────────────────────────────────────
    row      = 0.0
    disp_rs  = None      # rsDisplacement node (lazy)

    for sub_type, abs_path in _sort_maps(maps):
        cfg = _OPENPBR_CONFIG.get(sub_type, (None, False, True))
        port, needs_bump, is_raw = cfg

        tex_name = "rsTexture_" + sub_type.capitalize()
        tex      = _make_node(vopnet, "redshift::TextureSampler", tex_name)
        _place(tex, _COL_TEX, row)
        _set_parm(tex, "tex0", abs_path)
        if is_raw:
            _set_parm_int(tex, "tex0_colorSpace", 1)

        # ── Route ─────────────────────────────────────────────────────────────
        if sub_type in ("normal", "bump") and needs_bump:
            bump_node = _get_or_create_bump(vopnet, sub_type, row)
            _connect_named(bump_node, "input", tex, 0)
            if port:
                _connect_named(openpbr, port, bump_node, 0)

        elif sub_type == "displacement" and port:
            if disp_rs is None:
                disp_rs = _make_node(vopnet, "redshift::Displacement", "rsDisplacement")
                _place(disp_rs, _COL_MID, row)
            _connect_named(disp_rs, "texMap", tex, 0)
            _connect_named(openpbr, port, disp_rs, 0)

        else:
            if port:
                _connect_named(openpbr, port, tex, 0)

        row -= _ROW_STEP

    # ── Layout & navigate ─────────────────────────────────────────────────────
    vopnet.layoutChildren()
    _navigate_to(vopnet)
    _notify("Material ready: %s  →  %s" % (mat_name, vopnet.path()))
    return vopnet.path()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _try_create_openpbr(vopnet):
    """Try redshift::OpenPBRSurface; fall back to redshift::StandardMaterial."""
    for node_type in ("redshift::OpenPBRSurface", "redshift::StandardMaterial"):
        try:
            return vopnet.createNode(node_type, "RS_OpenPBR")
        except Exception:
            pass
    raise RuntimeError("Cannot create OpenPBR or StandardMaterial node.")


def _sort_maps(maps: dict[str, str]) -> list[tuple[str, str]]:
    ordered, extras = [], []
    for key in _PREFERRED_ORDER:
        if key in maps:
            ordered.append((key, maps[key]))
    for key, val in maps.items():
        if key not in _PREFERRED_ORDER:
            extras.append((key, val))
    return ordered + sorted(extras)


def _get_or_create_bump(vopnet, sub_type: str, row: float):
    existing = vopnet.node("rsBumpMap")
    if existing:
        return existing
    import hou
    bump = vopnet.createNode("redshift::BumpMap", "rsBumpMap")
    _place(bump, _COL_MID, row)
    # inputType: 0=Height/Bump  1=Tangent-space Normal  2=Object-space Normal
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
    """Connect src → dst via named input port. Silent on failure."""
    try:
        idx = dst.inputIndex(dst_port_name)
        if idx >= 0:
            dst.setInput(idx, src, src_port)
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
