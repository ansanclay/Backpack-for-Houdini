"""Quixel 3D plants from Moseng's Backpack (main thread).

import_plant(msg) makes a collection <plant> with one child collection per
variation (<plant>_<Var>), each holding that variation's mesh at the chosen
LOD (the nearest one it has), side by side along X. The meshes get the Atlas
material; the billboard LOD gets the Billboard one. Use a variation's
collection (or the plant's) in a Collection Info node to scatter it.
"""

import os

import bpy

from . import materials, ops


def _lod_for(lod: int, lods: list) -> int:
    if not lods:
        return lod
    if lod in lods:
        return lod
    below = [x for x in lods if x <= lod]
    return max(below) if below else min(lods)


def import_plant(msg: dict) -> str:
    name = msg.get("name") or "Plant"
    lod = int(msg.get("lod") or 0)
    billboard_lod = msg.get("billboard_lod")
    variations = msg.get("variations") or []
    if not variations:
        raise ValueError("%s has no variations" % name)
    atlas = materials.build(name + "_Atlas", msg.get("maps") or {})
    billboard = None
    if msg.get("billboard") and billboard_lod is not None and lod >= int(billboard_lod):
        billboard = materials.build(name + "_Billboard", msg["billboard"])

    root = ops.new_collection(name)
    x = 0.0
    count = 0
    for var in variations:
        use = _lod_for(lod, var.get("lods") or [])
        path = (var.get("template") or "").replace("{lod}", str(use))
        if not os.path.isfile(path):
            raise FileNotFoundError("%s does not exist" % path)
        coll = ops.new_collection("%s_%s" % (name, var.get("name") or "Var"), root)
        with ops.importing_into(coll) as made:
            ops.import_file(path)
        mat = billboard if billboard is not None and billboard_lod is not None and use == int(billboard_lod) \
            else atlas
        meshes = [ob for ob in made if ob.type == "MESH"]
        for ob in meshes:
            ob.data.materials.clear()
            ob.data.materials.append(mat)
        # Side by side: shift the variation's top objects past the last one.
        tops = [ob for ob in made if ob.parent is None]
        width = max((max(ob.dimensions.x, ob.dimensions.y) for ob in meshes), default=1.0)
        for ob in tops:
            ob.location.x += x + width / 2
        x += width * 1.2
        count += 1
    bpy.context.view_layer.update()
    return "Imported %s: %d variations at LOD%d" % (root.name, count, lod)
