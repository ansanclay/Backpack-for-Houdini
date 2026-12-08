"""Hassan Wedge Compare: the wedges of a Hassan Cache (TOPs) side by side
on a grid, labelled with what changes per wedge, and a contact sheet of
them (an OpenGL flipbook that Moseng's Backpack lists as media).

Each wedge is a Packed Disk Primitive of its file at the current frame,
so even heavy caches stay light in the viewport.
"""

import math
import os

import hou

from hassan_hou import cache_tops, media, project


def _is_cache(n) -> bool:
    return n is not None and n.type().name().startswith("hassan::cache_tops")


def cache(node):
    path = node.evalParm("cache")
    target = node.node(path) if path else None
    return target if _is_cache(target) else None


def find_cache(node):
    """The first Hassan Cache (TOPs) beside this node."""
    for n in node.parent().children():
        if _is_cache(n):
            node.parm("cache").set(node.relativePathTo(n))
            return n
    return None


def wedges(node, c) -> list:
    """The wedges to show: Wedges is `*` or numbers and ranges (`0-3 5`);
    [-1] when the cache does not wedge."""
    if not cache_tops.wedging(c):
        return [-1]
    count = c.evalParm("wedgecount")
    text = node.evalParm("wedges").replace(",", " ").strip()
    if text in ("", "*"):
        return list(range(count))
    out = []
    for part in text.split():
        a, _, b = part.partition("-")
        for w in range(int(a), int(b or a) + 1):
            if 0 <= w < count and w not in out:
                out.append(w)
    return out


def _number(v) -> str:
    return " ".join("%.3g" % x for x in v) if isinstance(v, list) else "%.3g" % v


def label(c, wedge: int, values: bool) -> str:
    """`w02` and, with `values`, a line per value that changes per wedge."""
    lines = ["w%02d" % wedge if wedge >= 0 else c.evalParm("name")]
    if values and wedge >= 0:
        try:
            record = cache_tops.wedge_record(c, wedge)
        except hou.OperationFailed:
            record = {}
        lines += ["%s %s" % (k, _number(v)) for k, v in record.items()]
    return "\n".join(lines)


def _text(text: str, size: float) -> hou.Geometry:
    verb = hou.sopNodeTypeCategory().nodeVerb("font")
    verb.setParms({"text": text, "fontsize": size, "halign": 1})
    geo = hou.Geometry()
    verb.execute(geo, [])
    return geo


def cook(sop) -> None:
    """The Python SOP inside the asset."""
    node = sop.parent()
    geo = sop.geometry()
    c = cache(node)
    if c is None:
        raise hou.NodeError("Pick a Hassan Cache (TOPs) (Find Cache).")
    try:
        shown_wedges = wedges(node, c)
    except ValueError:
        raise hou.NodeError("Wedges: * or numbers and ranges (0-3 5).")
    frame = node.evalParm("frame")
    xy = node.parm("layout").evalAsString() == "xy"
    geo.addAttrib(hou.attribType.Prim, "wedge", -1)
    prims, missing = [], []
    union = hou.BoundingBox()
    for w in shown_wedges:
        path = cache_tops.output_path(c, w, frame)
        if not os.path.exists(path):
            missing.append(w)
            continue
        prim = geo.createPacked("PackedDisk")
        prim.setIntrinsicValue("unexpandedfilename", path)
        prim.setAttribValue("wedge", w)
        b = prim.intrinsicValue("bounds")
        union.enlargeToContain(hou.BoundingBox(b[0], b[2], b[4], b[1], b[3], b[5]))
        prims.append((w, prim))
    if prims:
        _layout(node, c, geo, prims, union, xy)
    if missing:
        message = "Not on disk at frame %g: %s" % (frame, ", ".join("w%02d" % w if w >= 0 else "the cache"
                                                                   for w in missing))
        if hasattr(sop, "addWarning"):
            sop.addWarning(message)
        else:
            raise hou.NodeWarning(message)


# How far above the ground the contact sheet camera looks down on a
# Grid on the Ground; rows are far enough apart that a wedge never hides
# the label lying in front of the wedge behind it.
ELEVATION = 55.0


def _layout(node, c, geo, prims, union, xy) -> None:
    size = union.sizevec()
    across = max(size[0], 1e-3)
    deep = max(size[1] if xy else size[2], 1e-3)
    spacing = max(node.evalParm("spacing"), 1.0)
    gap = 0.1 * max(across, deep)
    labels = []
    if node.evalParm("labels"):
        text_size = node.evalParm("labelsize") * max(across, deep)
        for w, _ in prims:
            text = _text(label(c, w, node.evalParm("label_values")), text_size)
            if not xy:      # lying on the ground, read from the front (+Z)
                text.transform(hou.hmath.buildRotate(-90, 0, 0))
            labels.append(text)
    room = max((t.boundingBox().sizevec()[1 if xy else 2] for t in labels), default=0.0) + gap if labels else 0.0
    step_x = across * spacing
    step_r = deep * spacing + room
    if labels and not xy:
        # The wedge in front hides the ground up to height / tan(elevation) behind it.
        shadow = size[1] / math.tan(math.radians(ELEVATION))
        step_r = max(step_r, deep + room + shadow + gap)
    cols = node.evalParm("columns") or int(math.ceil(math.sqrt(len(prims))))
    center = union.center()
    for k, (w, prim) in enumerate(prims):
        row, col = divmod(k, cols)
        offset = hou.Vector3(col * step_x, -row * step_r, 0) if xy else hou.Vector3(col * step_x, 0, row * step_r)
        prim.vertex(0).point().setPosition(offset)
        if labels:
            text = labels[k]
            tb = text.boundingBox()
            if xy:      # below the wedge
                at = hou.Vector3(center[0], union.minvec()[1] - gap - tb.maxvec()[1], center[2])
            else:       # on the ground in front of the wedge
                at = hou.Vector3(center[0], union.minvec()[1], union.maxvec()[2] + gap - tb.minvec()[2])
            text.transform(hou.hmath.buildTranslate(at + offset - hou.Vector3(tb.center()[0], 0, 0)))
            group = text.createPrimGroup("labels")
            group.add(text.prims())
            geo.merge(text)


def status(node) -> str:
    """What the grid shows at the current frame (for the Status parameter)."""
    c = cache(node)
    if c is None:
        return "No Hassan Cache (TOPs): pick one or Find Cache"
    try:
        shown = wedges(node, c)
    except ValueError:
        return "Wedges: * or numbers and ranges (0-3 5)"
    missing = [w for w in shown if not os.path.exists(cache_tops.output_path(c, w, hou.frame()))]
    text = "%d of %d on disk at frame %g" % (len(shown) - len(missing), len(shown), hou.frame())
    if missing:
        text += "; missing " + ", ".join("w%02d" % w if w >= 0 else c.name() for w in missing)
    return text


# ── Contact sheet ──────────────────────────────────────────────────────────────

def sheet_folder(node) -> str:
    """<render folder>/<cache name>_wedges: a media item in Moseng's Backpack."""
    c = cache(node)
    render = project.variable("RENDER") or project.context()["render"]
    return render + "/" + (c.evalParm("name") if c is not None else node.name()) + "_wedges"


def _frame_camera(cam, bbox, xy: bool, aspect: float) -> None:
    """Aim `cam` at `bbox` from the front (XY) or from the front and above,
    as close as the box's corners allow."""
    center = bbox.center()
    elevation = 0.0 if xy else ELEVATION
    e = math.radians(elevation)
    up = hou.Vector3(0, math.cos(e), -math.sin(e))
    back = hou.Vector3(0, math.sin(e), math.cos(e))     # from the box towards the camera
    tan_h = cam.evalParm("aperture") * 0.5 / cam.evalParm("focal")
    tan_v = tan_h / aspect
    lo, hi = bbox.minvec(), bbox.maxvec()
    dist = 1e-3
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                p = hou.Vector3(x, y, z) - center
                depth = p.dot(back)
                dist = max(dist, depth + abs(p[0]) / tan_h, depth + abs(p.dot(up)) / tan_v)
    dist *= 1.06
    cam.parmTuple("t").set(tuple(center + back * dist))
    cam.parmTuple("r").set((-elevation, 0, 0))
    cam.parm("far").set(max(cam.evalParm("far"), dist * 4))


def contact_sheet(node) -> str:
    """Draw the grid with an OpenGL ROP into <sheet folder>/v###/ (plus an
    MP4 for a frame range); returns the version folder."""
    c = cache(node)
    if c is None:
        raise hou.OperationFailed("Pick a Hassan Cache (TOPs) first.")
    if node.parm("sheet_range").evalAsString() == "range" and c.parm("mode").evalAsString() != "single":
        start, end = (int(round(v)) for v in c.evalParmTuple("f")[:2])
    else:
        start = end = int(round(hou.frame()))
    folder = sheet_folder(node)
    name = os.path.basename(folder)
    out_dir = "%s/v%03d" % (folder, project.next_version(folder))
    res = node.evalParmTuple("res")
    xy = node.parm("layout").evalAsString() == "xy"
    bbox = hou.BoundingBox()
    for f in sorted({start, end}):
        bbox.enlargeToContain(node.geometryAtFrame(f).boundingBox())
    made = []
    try:
        holder = hou.node("/obj").createNode("geo", "__hassan_wedge_sheet")
        made.append(holder)
        holder.createNode("object_merge").parm("objpath1").set(node.path())
        cam = hou.node("/obj").createNode("cam", "__hassan_wedge_sheet_cam")
        made.append(cam)
        cam.parm("resx").set(res[0])
        cam.parm("resy").set(res[1])
        _frame_camera(cam, bbox, xy, res[0] / float(res[1]))
        rop = hou.node("/out").createNode("opengl", "__hassan_wedge_sheet")
        made.append(rop)
        rop.parm("camera").set(cam.path())
        rop.parm("picture").set(out_dir + "/" + name + ".$F4.jpg")
        rop.parm("tres").set(1)
        rop.parm("res1").set(res[0])
        rop.parm("res2").set(res[1])
        rop.parm("vobjects").set(holder.path())
        os.makedirs(out_dir, exist_ok=True)
        if start == end:
            rop.parm("trange").set(0)
            hou.setFrame(start)
            rop.render()
        else:
            rop.parm("trange").set(1)
            rop.render(frame_range=(start, end, 1))
    finally:
        for n in reversed(made):
            n.destroy()
    if end > start and node.evalParm("movie"):
        media.make_movie(out_dir, name, start)
    return out_dir
