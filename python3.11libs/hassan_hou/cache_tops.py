"""Hassan Cache (TOPs): a cache that cooks through its own TOP network.

Each work item runs this file in its own hython (the scene must be saved:
the work items load it from disk):

    hython cache_tops.py --hip <scene> --node <Hassan Cache (TOPs)> --wedge <i>
                         --start <f> --end <f> --inc <f>

loads the scene, applies wedge <i> (the parameters the node's Wedges set,
and the node's Wedge Index), and writes the frames. Modes:

    Simulation          one work item per wedge, every frame in order
    Frames in Parallel  a work item per <Frames per Task> frames
    Single Frame        one file per wedge, at the scene's frame

Outputs follow Hassan Cache, one product per wedge:
<Cache Folder>/<Name>[_w03]/v<N>/<Name>[_w03]_v<N>.$F4.bgeo.sc
"""

import argparse
import os
import sys

if __name__ == "__main__":
    # A work item's hython must not start the Moseng's Hassan server.
    os.environ.setdefault("HASSAN_NO_AUTOSTART", "1")
    os.environ.setdefault("BACKPACK_NO_AUTOSTART", "1")

import hou  # noqa: E402

from hassan_hou import project  # noqa: E402

SIMULATION, FRAMES, SINGLE = 0, 1, 2


def wedging(node) -> bool:
    return bool(node.evalParm("wedge")) and node.evalParm("wedgecount") > 0


def wedge_values(node, index: int) -> list:
    """[(parm, value)] that wedge `index` sets: each Wedge parameter goes
    linearly from its Start (first wedge) to its End (last wedge)."""
    count = node.evalParm("wedgecount")
    t = index / (count - 1) if count > 1 else 0.0
    out = []
    for i in range(1, node.evalParm("wedgeparms") + 1):
        path = node.evalParm("wedgeparm%d" % i).strip()
        if not path:
            continue
        parm = node.parm(path) or hou.parm(path)
        if parm is None:
            raise hou.OperationFailed("Hassan Cache (TOPs): no parameter %s" % path)
        start, end = node.evalParm("wedgestart%d" % i), node.evalParm("wedgeend%d" % i)
        value = start + (end - start) * t
        if parm.parmTemplate().type() == hou.parmTemplateType.Int:
            value = int(round(value))
        out.append((parm, value))
    return out


def apply_wedge(node, index: int) -> list:
    """Set wedge `index`; returns what to restore()."""
    saved = [(node.parm("wedge_index"), None, node.evalParm("wedge_index"))]
    for parm, value in wedge_values(node, index):
        keys = parm.keyframes()
        saved.append((parm, keys, None if keys else parm.eval()))
        parm.deleteAllKeyframes()
        parm.set(value)
    node.parm("wedge_index").set(index)
    return saved


def restore(saved: list) -> None:
    for parm, keys, value in reversed(saved):
        if keys:
            parm.setKeyframes(keys)
        else:
            parm.set(value)


def _ranges(node) -> list:
    """(start, end, inc) per work item of one wedge."""
    mode = node.evalParm("mode")
    if mode == SINGLE:
        return [(hou.frame(), hou.frame(), 1.0)]
    start, end, inc = node.evalParmTuple("f")
    inc = inc if inc > 0 else 1.0
    if mode == SIMULATION:
        return [(start, end, inc)]
    frames = []
    f = start
    while f <= end + 1e-6:
        frames.append(f)
        f += inc
    per = max(1, node.evalParm("batch"))
    return [(chunk[0], chunk[-1], inc) for chunk in (frames[i:i + per] for i in range(0, len(frames), per))]


def items(node) -> list:
    """The work items: one per wedge and frame range."""
    hip = hou.hipFile.path()
    wedges = range(node.evalParm("wedgecount")) if wedging(node) else [-1]
    return [{"hip": hip, "node": node.path(), "wedge": w, "start": a, "end": b, "inc": c,
             "label": ("w%02d " % w if w >= 0 else "") + ("%g" % a if a == b else "%g-%g" % (a, b))}
            for w in wedges for a, b, c in _ranges(node)]


def product_folders(node) -> list:
    base = node.evalParm("cache_dir") + "/" + node.evalParm("name")
    if not wedging(node):
        return [base]
    return [base + "_w%02d" % i for i in range(node.evalParm("wedgecount"))]


def _all_versions(node) -> list:
    found = set()
    for folder in product_folders(node):
        found.update(project.versions(folder))
    return sorted(found)


def version_up(node) -> None:
    """The next version after every one on disk (of every wedge)."""
    node.parm("version").set(max(_all_versions(node) + [node.evalParm("version") - 1]) + 1)


def latest(node) -> None:
    found = _all_versions(node)
    if found:
        node.parm("version").set(found[-1])


def status(node) -> str:
    found = _all_versions(node)
    return ", ".join("v%d" % v for v in found) if found else "none yet"


def cook(node, block: bool = False) -> None:
    """Cook every work item with the node's TOP network (in the background
    unless `block`). The work items load the saved scene."""
    if hou.hipFile.isNewFile():
        raise hou.OperationFailed("Save the scene first: the TOP work items load it from disk.")
    if hou.hipFile.hasUnsavedChanges():
        if hou.isUIAvailable() and hou.ui.displayMessage(
                "The TOP work items cook the saved scene. Save it now?", buttons=("Save and Cook", "Cancel"),
                close_choice=1, title="Hassan Cache (TOPs)") != 0:
            return
        hou.hipFile.save()
    node.node("topnet/items").dirtyAllWorkItems(False)
    node.node("topnet/cook").cookWorkItems(block=block)


def cancel(node) -> None:
    node.node("topnet/cook").cancelCook()


def write(node, start: float, end: float, inc: float) -> None:
    """Write frames start..end (the current frame for Single Frame)."""
    rop = node.node("write")
    hou.setFrame(start)
    if node.evalParm("mode") == SINGLE:
        rop.render()
    else:
        rop.render(frame_range=(start, end, inc))


def run_local(node) -> None:
    """Every work item in this process, one after another (Hassan Shot
    Task); the node's parameters are put back afterwards."""
    for item in items(node):
        saved = apply_wedge(node, item["wedge"]) if item["wedge"] >= 0 else []
        try:
            write(node, item["start"], item["end"], item["inc"])
        finally:
            restore(saved)


def job(hip: str, path: str, wedge: int, start: float, end: float, inc: float) -> str:
    """A work item: open `hip`, apply `wedge`, write the frames."""
    hou.hipFile.load(hip, suppress_save_prompt=True, ignore_load_warnings=True)
    project.ensure_variables()
    node = hou.node(path)
    if node is None:
        raise RuntimeError("no node %s in %s" % (path, hip))
    if wedge >= 0:
        apply_wedge(node, wedge)
    write(node, start, end, inc)
    return node.evalParm("output")


def main(argv) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hip", required=True)
    parser.add_argument("--node", required=True)
    parser.add_argument("--wedge", type=int, default=-1)
    parser.add_argument("--start", type=float, required=True)
    parser.add_argument("--end", type=float, required=True)
    parser.add_argument("--inc", type=float, default=1.0)
    args = parser.parse_args(argv)
    print("wrote", job(args.hip, args.node, args.wedge, args.start, args.end, args.inc))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
