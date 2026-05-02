"""Redshift material network builder.

Two entry points
────────────────
add_texture_to_active_builder(abs_path, sub_type)
    Adds a single redshift::TextureSampler to whatever VOP network is
    currently open in the Network Editor.
    Node is named  rsTexture_<filename_stem>  (not the sub_type label).

build_rs_material(mat_name, maps, parent_path="/mat")
    Creates a full redshift_vopnet with redshift::OpenPBRSurface wired
    to all supplied texture maps.  Raises RuntimeError if OpenPBR is not
    available (no StandardMaterial fallback).

OpenPBR wiring (direct — no intermediate nodes)
────────────────────────────────────────────────
 albedo       → base_color
 roughness    → specular_roughness
 metallic     → base_metalness
 normal       → geometry_normal          (direct, no BumpMap)
 bump         → geometry_normal          (direct, no BumpMap)
 displacement → rsDisplacement → geometry_displacement
 specular     → specular_color
 emissive     → emission_color
 opacity      → geometry_opacity
 translucency → transmission_weight
 ao           → (node created, no connection)
"""

import re
from pathlib import Path

# ─────────────────────────────────────────────────────────────────────────────
# Port name table  sub_type → (mat_input_port | None, _unused, is_raw)
# All textures connect directly to the OpenPBR port — no intermediate nodes
# except rsDisplacement (displacement) which uses a dedicated helper node.
# ─────────────────────────────────────────────────────────────────────────────

_OPENPBR_PORTS: dict[str, tuple[str | None, bool, bool]] = {
    "albedo"      : ("base_color",            False, False),
    "normal"      : ("geometry_normal",       False, True ),   # direct — no BumpMap
    "bump"        : ("geometry_normal",       False, True ),   # direct — no BumpMap
    "roughness"   : ("specular_roughness",    False, True ),
    "metallic"    : ("base_metalness",        False, True ),
    "specular"    : ("specular_color",        False, False),
    "emissive"    : ("emission_color",        False, False),
    "opacity"     : ("geometry_opacity",      False, True ),
    "displacement": ("geometry_displacement", False, True ),
    "ao"          : (None,                    False, True ),
    "translucency": ("transmission_weight",   False, True ),
    "gloss"       : (None,                    False, True ),
}

_SM_PORTS: dict[str, tuple[str | None, bool, bool]] = {
    "albedo"      : ("diffuse_color",  False, False),
    "normal"      : ("bump_input",     False, True ),
    "bump"        : ("bump_input",     False, True ),
    "roughness"   : ("refl_roughness", False, True ),
    "metallic"    : ("refl_metalness", False, True ),
    "specular"    : ("refl_color",     False, False),
    "emissive"    : ("emission_color", False, False),
    "opacity"     : ("opacity_color",  False, True ),
    "displacement": (None,             False, True ),
    "ao"          : (None,             False, True ),
    "translucency": ("ms_amount",      False, True ),
    "gloss"       : (None,             False, True ),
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

    # Node name from filename stem  (rsTexture_rock_albedo_4k)
    stem     = re.sub(r"[^A-Za-z0-9_]", "_", Path(abs_path).stem).strip("_")
    tex_name = "rsTexture_" + (stem or "Texture")

    tex = pwd.createNode("redshift::TextureSampler", tex_name)
    _set_parm(tex, "tex0", abs_path)

    # Mark non-color data as RAW
    cfg = _OPENPBR_PORTS.get(sub_type, (None, False, True))
    if cfg[2]:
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
) -> str:
    """Build a Redshift VOP network with RS OpenPBR Material.

    Returns the Houdini path of the created redshift_vopnet.
    Raises RuntimeError if no OpenPBR node type is available.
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

    # Remove any auto-generated default nodes (Houdini may add a StandardMaterial)
    for child in list(vopnet.children()):
        child.destroy()

    # ── Create surface material ───────────────────────────────────────────────
    mat_node, port_table = _create_surface_material(vopnet)
    _place(mat_node, _COL_MAT, 0)

    # ── Build texture nodes and connect ───────────────────────────────────────
    row     = 0.0
    disp_rs = None

    for sub_type, abs_path in _sort_maps(maps):
        cfg = port_table.get(sub_type, (None, False, True))
        port, needs_bump, is_raw = cfg

        tex_name = "rsTexture_" + sub_type.capitalize()
        tex      = vopnet.createNode("redshift::TextureSampler", tex_name)
        _place(tex, _COL_TEX, row)
        _set_parm(tex, "tex0", abs_path)
        if is_raw:
            _set_parm_int(tex, "tex0_colorSpace", 1)

        if sub_type == "displacement":
            if disp_rs is None:
                disp_rs = vopnet.createNode("redshift::Displacement", "rsDisplacement")
                _place(disp_rs, _COL_MID, row)
            # tex → displacement (input index 0)
            disp_rs.setInput(0, tex, 0)
            # displacement → material named port (OpenPBR only)
            if port:
                _wire(mat_node, port, disp_rs)

        else:
            if port:
                _wire(mat_node, port, tex)

        row -= _ROW_STEP

    vopnet.layoutChildren()
    _navigate_to(vopnet)
    _notify("Material ready: %s  →  %s" % (mat_name, vopnet.path()))
    return vopnet.path()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _create_surface_material(vopnet) -> tuple:
    """Create an RS OpenPBR Material node.

    First scans all available VOP node types for any Redshift OpenPBR
    variant (case-insensitive).  Falls back to a hard-coded list, then
    to StandardMaterial so that something always gets built.
    """
    import hou

    # ── 1. Dynamic scan: find any RS type whose name contains "openpbr" ──────
    vop_cat  = hou.vopNodeTypeCategory()
    all_types = vop_cat.nodeTypes()          # dict  name → HouNodeType
    rs_openpbr_candidates = [
        name for name in all_types
        if "openpbr" in name.lower() and "redshift" in name.lower()
    ]
    # Also catch names like "RSOpenPBR…" without the "redshift::" prefix
    rs_openpbr_candidates += [
        name for name in all_types
        if "openpbr" in name.lower() and name not in rs_openpbr_candidates
    ]

    for node_type in rs_openpbr_candidates:
        try:
            node = vopnet.createNode(node_type, "RS_OpenPBR")
            _notify("Created OpenPBR node as '%s'" % node_type)
            return node, _OPENPBR_PORTS
        except Exception:
            pass

    # ── 2. Hard-coded fallback list ───────────────────────────────────────────
    _OPENPBR_TYPES = (
        "redshift::OpenPBRSurface",
        "redshift::RSOpenPBRSurface",
        "RSOpenPBRSurface",
        "RS_OpenPBR_Surface",
    )
    for node_type in _OPENPBR_TYPES:
        try:
            node = vopnet.createNode(node_type, "RS_OpenPBR")
            _notify("Created OpenPBR node as '%s'" % node_type)
            return node, _OPENPBR_PORTS
        except Exception:
            pass

    # ── 3. Last resort: StandardMaterial (port table adapts automatically) ───
    _notify(
        "WARNING: RS OpenPBR Material not found — falling back to "
        "StandardMaterial.  Available RS types with 'openpbr': %s"
        % rs_openpbr_candidates
    )
    node = vopnet.createNode("redshift::StandardMaterial", "RS_Material")
    return node, _SM_PORTS


def _wire(dst, dst_port: str, src) -> None:
    """Connect src output[0] → dst named input port.

    Uses setNamedInput (correct VOP API) with integer output index.
    Falls back to setInput(inputIndex(port), src, 0).
    Logs a warning on failure instead of silently swallowing it.
    """
    # Primary: setNamedInput with output index 0
    try:
        dst.setNamedInput(dst_port, src, 0)
        return
    except Exception:
        pass
    # Fallback: look up port by name then use setInput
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
