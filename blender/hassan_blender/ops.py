"""Scene and cache operations for Moseng's Backpack's pipeline (main thread).

session_info()               what is open: .blend path, version, unsaved changes
save_scene(path)             save as `path` (a new version; never overwrites)
open_scene(path)             open a .blend (asks first when there are unsaved changes)
import_cache(path, name)     a cache / export (frame as $F4) into a new collection
"""

import contextlib
import os
import re

import bpy

# Houdini-only formats: Blender reads none of them.
_HOUDINI_ONLY = (".bgeo", ".bgeo.sc", ".bgeo.gz", ".geo", ".geo.sc", ".vdb.sc", ".sim", ".simdata")
_FRAME = re.compile(r"\$F(\d*)")


def basename(path: str) -> str:
    return os.path.basename(path.replace("\\", "/"))


def ext_of(path: str) -> str:
    low = path.lower()
    for compound in (".bgeo.sc", ".bgeo.gz", ".geo.sc", ".vdb.sc"):
        if low.endswith(compound):
            return compound
    return os.path.splitext(low)[1]


@contextlib.contextmanager
def window():
    """A context with a window, as operators called from a timer need."""
    wm = bpy.context.window_manager
    if wm.windows:
        win = wm.windows[0]
        area = next((a for a in win.screen.areas if a.type == "VIEW_3D"), None)
        with bpy.context.temp_override(window=win, screen=win.screen, area=area):
            yield
    else:
        yield


def session_info() -> dict:
    path = bpy.data.filepath
    return {
        "app": "blender",
        "hip": path,
        "name": os.path.basename(path) or "untitled.blend",
        "blender": bpy.app.version_string,
        "unsaved": bool(bpy.data.is_dirty),
    }


def save_scene(path: str) -> str:
    path = os.path.normpath(path)
    if os.path.exists(path):
        raise FileExistsError("%s already exists" % path)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with window():
        bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False)
    return bpy.data.filepath


def open_scene(path: str) -> str:
    path = os.path.normpath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError("%s does not exist" % path)
    if bpy.data.is_dirty and not bpy.app.background:
        with window():
            bpy.ops.hassan.open_scene("INVOKE_DEFAULT", filepath=path)
        return "Asked to open %s" % basename(path)
    with window():
        bpy.ops.wm.open_mainfile(filepath=path)
    return "Opened %s" % basename(path)


class HASSAN_OT_open_scene(bpy.types.Operator):
    """Open a scene sent by Moseng's Backpack, after a confirmation"""

    bl_idname = "hassan.open_scene"
    bl_label = "Open Scene from Moseng's Backpack"
    bl_options = {"INTERNAL"}

    filepath: bpy.props.StringProperty()

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Open %s?" % basename(self.filepath),
            message="The open scene has unsaved changes; they will be lost.", confirm_text="Open")

    def execute(self, context):
        path = self.filepath

        def load():
            # Not from inside this operator: loading a file frees it.
            with window():
                bpy.ops.wm.open_mainfile(filepath=path)

        bpy.app.timers.register(load)
        return {"FINISHED"}


# ── Caches ──────────────────────────────────────────────────────────────────

def frame_files(path: str) -> list:
    """The files of a `$F4` / `$F` sequence, by frame; [path] for one file."""
    if not _FRAME.search(path):
        return [path] if os.path.isfile(path) else []
    folder, name = os.path.split(path)
    parts = _FRAME.split(name)  # text, pad, text, pad, …, text
    pattern = "".join(re.escape(p) if i % 2 == 0 else r"(-?\d+)" for i, p in enumerate(parts))
    rx = re.compile("^%s$" % pattern, re.IGNORECASE)
    found = []
    try:
        names = os.listdir(folder or ".")
    except OSError:
        return []
    for n in names:
        m = rx.match(n)
        if m:
            found.append((int(m.group(1)), os.path.join(folder, n)))
    return [p for _, p in sorted(found)]


def new_collection(name: str, parent=None):
    coll = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(coll)
    return coll


def _layer_collection(layer, coll):
    if layer.collection == coll:
        return layer
    for child in layer.children:
        found = _layer_collection(child, coll)
        if found is not None:
            return found
    return None


@contextlib.contextmanager
def importing_into(coll):
    """Objects made meanwhile end up in `coll` (only there); yields the
    list they are collected in."""
    view_layer = bpy.context.view_layer
    before_active = view_layer.active_layer_collection
    before = set(bpy.data.objects)
    layer = _layer_collection(view_layer.layer_collection, coll)
    if layer is not None:
        view_layer.active_layer_collection = layer
    made = []
    try:
        yield made
    finally:
        view_layer.active_layer_collection = before_active
        for ob in bpy.data.objects:
            if ob in before:
                continue
            made.append(ob)
            if coll not in ob.users_collection:
                coll.objects.link(ob)
            for other in list(ob.users_collection):
                if other != coll:
                    other.objects.unlink(ob)


def import_file(path: str, files=None) -> None:
    """Import one file by its format (`files`: a whole sequence, for VDB and
    Alembic)."""
    ext = ext_of(path)
    with window():
        if ext == ".abc":
            bpy.ops.wm.alembic_import(filepath=path, is_sequence=bool(files and len(files) > 1),
                                      as_background_job=False)
        elif ext in (".usd", ".usda", ".usdc", ".usdz"):
            bpy.ops.wm.usd_import(filepath=path)
        elif ext == ".vdb":
            seq = files or [path]
            bpy.ops.object.volume_import(filepath=path, directory=os.path.dirname(path) + os.sep,
                                         files=[{"name": os.path.basename(f)} for f in seq])
        elif ext == ".obj":
            bpy.ops.wm.obj_import(filepath=path)
        elif ext == ".ply":
            bpy.ops.wm.ply_import(filepath=path)
        elif ext == ".stl":
            bpy.ops.wm.stl_import(filepath=path)
        elif ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=path)
        elif ext in (".gltf", ".glb"):
            bpy.ops.import_scene.gltf(filepath=path)
        elif ext in _HOUDINI_ONLY:
            raise ValueError("Blender can't read %s files: write the cache as Alembic, USD or VDB" % ext)
        else:
            raise ValueError("Blender can't import %s files" % (ext or os.path.basename(path)))


def import_cache(path: str, name: str) -> str:
    """Bring `path` (frame as $F4 for sequences) into a new collection `name`.
    Alembic and VDB sequences play; for other formats the frame at the
    current frame (else the first) is imported."""
    files = frame_files(path)
    if not files:
        raise FileNotFoundError("No files for %s" % path)
    ext = ext_of(files[0])
    first = files[0]
    if len(files) > 1 and ext not in (".abc", ".vdb"):
        current = bpy.context.scene.frame_current
        wanted = _FRAME.sub(lambda m: str(current).zfill(int(m.group(1) or 0)), path)
        first = next((f for f in files if os.path.normcase(f) == os.path.normcase(wanted)), files[0])
    coll = new_collection(name)
    try:
        with importing_into(coll) as made:
            import_file(first, files)
    except Exception:
        bpy.data.collections.remove(coll)
        raise
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob in made)
    if made:
        bpy.context.view_layer.objects.active = made[0]
    return "Imported %s (%d objects)" % (coll.name, len(made))
