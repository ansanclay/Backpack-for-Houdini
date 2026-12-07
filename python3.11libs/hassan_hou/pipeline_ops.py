"""Scene and cache operations for Moseng's Backpack's pipeline (protocol 2).

Everything here runs on Houdini's main thread (the server defers to it).

session_info()                  what is open: hip path, version, unsaved changes
save_scene(path)                save the current scene as `path` (a new version)
open_scene(path)                open a scene file
import_cache(path, name, kind, context)
    bring a cache / export in:
      context "obj"   → /obj/<name> geo with a File / Alembic / USD Import SOP
      context "stage" → Solaris: a Reference LOP (USD, Alembic, bgeo), a
                        Volume LOP (VDB) or a SOP Create LOP (anything else),
                        appended after the /stage display node
import_material_stage(name, maps, renderer)
    a Redshift / Karma / MaterialX / Arnold material in the Material
    Library LOP the user has active (stage_materials.py)
add_to_stage(node)              append a LOP after the display node
"""

import os
import re

import hou

USD_EXTS = (".usd", ".usda", ".usdc", ".usdz")


def safe_name(name: str, fallback: str = "backpack") -> str:
    s = re.sub(r"[^A-Za-z0-9_]", "_", name or "").strip("_")
    if not s:
        s = fallback
    if s[0].isdigit():
        s = "_" + s
    return s


def session_info() -> dict:
    return {
        "hip": hou.hipFile.path(),
        "name": hou.hipFile.basename(),
        "houdini": hou.applicationVersionString(),
        "unsaved": hou.hipFile.hasUnsavedChanges(),
    }


def save_scene(path: str) -> str:
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    if os.path.exists(path):
        raise FileExistsError("%s already exists" % path)
    hou.hipFile.save(path)
    return hou.hipFile.path()


def open_scene(path: str) -> str:
    hou.hipFile.load(path, suppress_save_prompt=False)
    return hou.hipFile.path()


def _ext(path: str) -> str:
    low = path.lower()
    for compound in (".bgeo.sc", ".bgeo.gz", ".vdb.sc"):
        if low.endswith(compound):
            return compound
    return os.path.splitext(low)[1]


def add_to_stage(node) -> None:
    """Wire `node` after the /stage display node and make it the display."""
    stage = node.parent()
    current = None
    for n in stage.children():
        # hou.Node compares by node (`is` compares Python wrappers).
        # Only LOPs have a display flag (/stage can also hold ROPs).
        if n != node and isinstance(n, hou.LopNode) and n.isDisplayFlagSet():
            current = n
            break
    if current is not None and len(node.inputConnectors()) > 0:
        node.setInput(0, current)
    node.moveToGoodPosition()
    node.setDisplayFlag(True)


def _unique(parent, name: str) -> str:
    base, i = name, 1
    while parent.node(name) is not None:
        i += 1
        name = "%s%d" % (base, i)
    return name


def import_cache(path: str, name: str, kind: str = "", context: str = "obj") -> str:
    """Bring `path` (frame number as $F4 for sequences) into the scene.
    Returns the new node's path."""
    name = safe_name(name, "cache")
    ext = _ext(path.replace("$F4", "0001").replace("$F", "1"))
    if context == "stage":
        stage = hou.node("/stage")
        if ext == ".vdb" or ext == ".vdb.sc":
            node = stage.createNode("volume", _unique(stage, name))
            node.parm("filepath1").set(path)
            node.parm("primpath").set("/" + name)
        elif ext in USD_EXTS or ext in (".abc", ".bgeo", ".bgeo.sc", ".bgeo.gz"):
            node = stage.createNode("reference", _unique(stage, name))
            node.parm("filepath1").set(path)
            node.parm("primpath1").set("/" + name)
        else:
            node = stage.createNode("sopcreate", _unique(stage, name))
            node.parm("primpath").set("/" + name)
            inner = node.node("sopnet/create")
            reader = inner.createNode("file", "import")
            reader.parm("file").set(path)
            reader.setDisplayFlag(True)
            reader.setRenderFlag(True)
        add_to_stage(node)
    else:
        obj = hou.node("/obj")
        geo = obj.createNode("geo", _unique(obj, name), run_init_scripts=False)
        if ext == ".abc":
            reader = geo.createNode("alembic", "import")
            reader.parm("fileName").set(path)
        elif ext in USD_EXTS:
            reader = geo.createNode("usdimport", "import")
            reader.parm("filepath1").set(path)
        else:
            reader = geo.createNode("file", "import")
            reader.parm("file").set(path)
        reader.setDisplayFlag(True)
        reader.setRenderFlag(True)
        geo.moveToGoodPosition()
        node = geo
    node.setSelected(True, clear_all_selected=True)
    return node.path()


def import_material_stage(name: str, maps: dict, renderer: str = "redshift") -> str:
    """Build the material for `renderer` in the active Material Library LOP."""
    import importlib
    from hassan_hou import stage_materials

    importlib.reload(stage_materials)
    return stage_materials.build_stage_material(name, maps, renderer)
