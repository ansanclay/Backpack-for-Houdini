"""Moseng's Hassan for Blender, end to end through its socket.

    blender -b --factory-startup --python blender/tests/test_hassan_blender.py

Starts the server on a free port, sends what Moseng's Backpack sends (from a
thread, as Backpack's would arrive) while the main thread pumps, and checks
the scene. Exits 1 on a failure.
"""

import os
import socket
import sys
import tempfile
import threading
import time
import traceback

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0))
    os.environ["HASSAN_BLENDER_PORT"] = str(_s.getsockname()[1])

import hassan_blender  # noqa: E402
from hassan_blender import protocol, server  # noqa: E402

TMP = tempfile.mkdtemp(prefix="hassan_blender_")
FAILURES = []


def check(ok, what):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        FAILURES.append(what)


def send(payload, timeout=6.0):
    with socket.create_connection(("127.0.0.1", protocol.port()), timeout=timeout) as s:
        s.sendall(protocol.encode_message(payload))
        return protocol.recv_message(s)


def run_client(steps):
    """Send `steps` from a thread while the main thread pumps; their replies."""
    replies = []

    def client():
        try:
            for payload in steps:
                replies.append(send(payload))
        except Exception:
            traceback.print_exc()
            replies.append(None)

    t = threading.Thread(target=client)
    t.start()
    while t.is_alive():
        server.pump()
        time.sleep(0.01)
    server.pump()  # what was acknowledged and deferred
    return replies


# ── Fixtures ────────────────────────────────────────────────────────────────

def image(name, color):
    img = bpy.data.images.new(name, 8, 8)
    img.pixels = list(color) * 64
    path = os.path.join(TMP, "tex", name + ".png")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)
    return path.replace("\\", "/")


def export_selected(path, op):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    op(path)


def mesh_files():
    """Fixture meshes from a temporary cube (removed afterwards)."""
    bpy.ops.mesh.primitive_cube_add(size=1)
    cube = bpy.context.active_object
    cache = os.path.join(TMP, "cache")
    for f in (1, 2):
        export_selected(os.path.join(cache, "cube.%04d.obj" % f),
                        lambda p: bpy.ops.wm.obj_export(filepath=p, export_selected_objects=True,
                                                        export_materials=False))
    export_selected(os.path.join(cache, "cube.abc"),
                    lambda p: bpy.ops.wm.alembic_export(filepath=p, selected=True, as_background_job=False))
    open(os.path.join(cache, "fire.0001.bgeo.sc"), "wb").close()
    plant = os.path.join(TMP, "Plant_abc")
    has_fbx = hasattr(bpy.ops.export_scene, "fbx")
    ext = ".fbx" if has_fbx else ".obj"
    for var, lods in (("Var1", (0, 1)), ("Var2", (0,))):
        for lod in lods:
            p = os.path.join(plant, var, "%s_LOD%d%s" % (var, lod, ext))
            if has_fbx:
                export_selected(p, lambda p: bpy.ops.export_scene.fbx(filepath=p, use_selection=True))
            else:
                export_selected(p, lambda p: bpy.ops.wm.obj_export(filepath=p, export_selected_objects=True))
    bpy.data.objects.remove(cube)
    return cache.replace("\\", "/"), plant.replace("\\", "/"), ext


def main():
    hassan_blender.register()
    check(server.get().start(), "server starts on port %d" % protocol.port())

    maps = {k: image(k, c) for k, c in (
        ("albedo", (0.8, 0.5, 0.3, 1)), ("ao", (0.9, 0.9, 0.9, 1)), ("roughness", (0.6, 0.6, 0.6, 1)),
        ("normal", (0.5, 0.5, 1, 1)), ("displacement", (0.5, 0.5, 0.5, 1)), ("opacity", (1, 1, 1, 1)))}
    emissive = image("emissive", (1, 0, 0, 1))
    cache, plant, mesh_ext = mesh_files()

    cube = bpy.data.objects["Cube"]
    for ob in bpy.context.view_layer.objects:
        ob.select_set(ob == cube)
    bpy.context.view_layer.objects.active = cube

    pong, built, tex, seq, abc, bgeo, plant_r, unknown = run_client([
        {"version": 2, "action": "ping"},
        {"version": 2, "action": "import_material", "name": "Rock Mossy", "maps": maps, "preview": "",
         "context": "stage", "renderer": "karma", "library": TMP},
        {"version": 1, "action": "send_image", "path": emissive, "sub_type": "emissive", "name": "emissive.png"},
        {"version": 2, "action": "import_cache", "path": cache + "/cube.$F4.obj", "name": "cube_seq",
         "kind": "obj", "context": "obj"},
        {"version": 2, "action": "import_cache", "path": cache + "/cube.abc", "name": "cube_abc", "kind": "abc"},
        {"version": 2, "action": "import_cache", "path": cache + "/fire.$F4.bgeo.sc", "name": "fire",
         "kind": "bgeo.sc"},
        {"version": 2, "action": "import_plant", "name": "Fern", "lod": 1, "max_lod": 1, "billboard_lod": None,
         "variations": [
             {"name": "Var1", "template": plant + "/Var1/Var1_LOD{lod}" + mesh_ext, "lods": [0, 1]},
             {"name": "Var2", "template": plant + "/Var2/Var2_LOD{lod}" + mesh_ext, "lods": [0]}],
         "maps": {"albedo": maps["albedo"], "opacity": maps["opacity"]}, "billboard": {}, "renderer": "karma"},
        {"action": "nonsense"},
    ])

    check(pong and pong["status"] == "pong" and pong["protocol"] == 2 and pong["app"] == "blender"
          and pong["hip"] == "" and pong["blender"] == bpy.app.version_string, "ping: %s" % pong)

    check(built and built["status"] == "built", "import_material: %s" % built)
    mat = bpy.data.materials.get("Rock Mossy")
    check(mat is not None and cube.active_material == mat, "material assigned to the selected cube")
    if mat is not None:
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
        out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
        linked = {s.name for s in bsdf.inputs if s.is_linked}
        check({"Base Color", "Roughness", "Normal", "Alpha", "Emission Color"} <= linked,
              "wired inputs: %s" % sorted(linked))
        base = bsdf.inputs["Base Color"].links[0].from_node
        check(base.type == "MIX" and base.blend_type == "MULTIPLY", "albedo × ao")
        check(out.inputs["Displacement"].is_linked, "displacement")
        rough = next(n for n in nt.nodes if n.type == "TEX_IMAGE" and n.label == "Roughness")
        check(rough.image.colorspace_settings.name == "Non-Color", "data maps are Non-Color")
        check(all(n.inputs["Vector"].is_linked for n in nt.nodes if n.type == "TEX_IMAGE"), "shared mapping")

    check(tex and tex["status"] == "built" and "(wired)" in tex.get("node", ""), "send_image: %s" % tex)

    check(seq and seq["status"] == "received", "import_cache seq: %s" % seq)
    coll = bpy.data.collections.get("cube_seq")
    check(coll is not None and len(coll.objects) == 1, "obj sequence → collection with one mesh")
    coll = bpy.data.collections.get("cube_abc")
    check(coll is not None and len(coll.objects) >= 1, "alembic → collection")
    check(bgeo and bgeo["status"] == "received" and bpy.data.collections.get("fire") is None,
          "bgeo refused (no collection left behind)")

    check(plant_r and plant_r["status"] == "received", "import_plant: %s" % plant_r)
    fern = bpy.data.collections.get("Fern")
    check(fern is not None and [c.name for c in fern.children] == ["Fern_Var1", "Fern_Var2"], "plant collections")
    if fern is not None:
        meshes = [ob for c in fern.children for ob in c.objects if ob.type == "MESH"]
        check(len(meshes) == 2 and all(ob.active_material.name == "Fern_Atlas" for ob in meshes),
              "plant meshes use the Atlas material")
        xs = sorted(ob.matrix_world.translation.x for ob in meshes)
        check(len(xs) == 2 and xs[1] - xs[0] > 0.5, "variations side by side: %s" % xs)

    check(unknown and unknown["status"] == "error", "unknown action → error")

    # Scenes: save a version, refuse to overwrite it, open another.
    v1 = os.path.join(TMP, "work", "Shot_01", "Shot_01_v001.blend").replace("\\", "/")
    other = os.path.join(TMP, "other.blend")
    bpy.ops.wm.save_as_mainfile(filepath=other, copy=True)
    saved, again, ping2 = run_client([
        {"version": 2, "action": "save_scene", "path": v1},
        {"version": 2, "action": "save_scene", "path": v1},
        {"version": 2, "action": "ping"},
    ])
    check(saved and saved["status"] == "saved" and os.path.samefile(saved["path"], v1), "save_scene: %s" % saved)
    check(again and again["status"] == "error" and "exists" in again["message"], "no overwrite: %s" % again)
    check(ping2 and os.path.samefile(ping2["hip"], v1) and ping2["name"] == "Shot_01_v001.blend"
          and ping2["unsaved"] is False, "ping after saving: %s" % ping2)

    opened, = run_client([{"version": 2, "action": "open_scene", "path": other}])
    check(opened and opened["status"] == "received", "open_scene: %s" % opened)
    check(os.path.samefile(bpy.data.filepath, other), "opened %s" % bpy.data.filepath)
    pong3, = run_client([{"action": "ping"}])
    check(pong3 and os.path.samefile(pong3["hip"], other), "server survives loading a file")

    # Blender busy: a ping goes unanswered (Backpack reads it as busy).
    with socket.create_connection(("127.0.0.1", protocol.port()), timeout=3) as s:
        s.sendall(protocol.encode_message({"action": "ping"}))
        check(protocol.recv_message(s) is None, "busy Blender leaves a ping unanswered")
    server.pump()  # the cancelled ping is skipped

    hassan_blender.unregister()
    check(not server.get().running(), "server stops")


try:
    main()
except Exception:
    traceback.print_exc()
    FAILURES.append("exception")
print("\n%d failures" % len(FAILURES) if FAILURES else "\nall passed")
sys.stdout.flush()
os._exit(1 if FAILURES else 0)
