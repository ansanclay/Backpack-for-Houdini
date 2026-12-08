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
and a wedge's version folder gets wedge.json, what it was cooked with
(Moseng's Backpack shows it beside the version).
"""

import argparse
import json
import os
import sys

if __name__ == "__main__":
    # A work item's hython must not start the Moseng's Hassan server.
    os.environ.setdefault("HASSAN_NO_AUTOSTART", "1")
    os.environ.setdefault("BACKPACK_NO_AUTOSTART", "1")

import hou  # noqa: E402

from hassan_hou import backpack, messages, project  # noqa: E402

SIMULATION, FRAMES, SINGLE = 0, 1, 2
WEDGE_FILE = "wedge.json"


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


def output_path(node, wedge: int, frame: float) -> str:
    """The file that wedge `wedge` (-1: none) writes at `frame` — the
    node's Output File for that wedge and frame."""
    name = node.evalParm("name")
    suffix = "_w%02d" % wedge if wedge >= 0 and wedging(node) else ""
    version = node.evalParm("version")
    frame_part = "" if node.evalParm("mode") == SINGLE else ".%04d" % int(round(frame))
    return "%s/%s%s/v%d/%s%s_v%d%s%s" % (node.evalParm("cache_dir"), name, suffix, version, name, suffix, version,
                                         frame_part, node.parm("filetype").evalAsString())


def _ranges(node, wedge: int) -> list:
    """(start, end, inc) per work item of one wedge. With Skip Existing,
    frames already on disk are left out (Simulation: the whole wedge when
    every frame is there)."""
    mode = node.evalParm("mode")
    skip = node.evalParm("skipexisting")
    if mode == SINGLE:
        f = hou.frame()
        return [] if skip and os.path.exists(output_path(node, wedge, f)) else [(f, f, 1.0)]
    start, end, inc = node.evalParmTuple("f")
    inc = inc if inc > 0 else 1.0
    frames = []
    f = start
    while f <= end + 1e-6:
        frames.append(f)
        f += inc
    todo = [f for f in frames if not os.path.exists(output_path(node, wedge, f))] if skip else frames
    if mode == SIMULATION:
        return [(start, end, inc)] if todo else []
    # Runs of consecutive frames, at most Frames per Task long.
    per = max(1, node.evalParm("batch"))
    out, run = [], []
    for f in todo:
        if run and (abs(f - run[-1] - inc) > 1e-6 or len(run) == per):
            out.append((run[0], run[-1], inc))
            run = []
        run.append(f)
    if run:
        out.append((run[0], run[-1], inc))
    return out


def items(node) -> list:
    """The work items: one per wedge and frame range."""
    hip = hou.hipFile.path()
    wedges = range(node.evalParm("wedgecount")) if wedging(node) else [-1]
    return [{"hip": hip, "node": node.path(), "wedge": w, "start": a, "end": b, "inc": c,
             "label": ("w%02d " % w if w >= 0 else "") + ("%g" % a if a == b else "%g-%g" % (a, b))}
            for w in wedges for a, b, c in _ranges(node, w)]


# ── Wedge Linkers ──────────────────────────────────────────────────────────────

def linkers(node) -> list:
    """The Hassan Wedge Linkers that follow `node`."""
    t = hou.nodeType(hou.sopNodeTypeCategory(), "hassan::wedge_linker")
    if t is None:
        return []
    out = []
    for n in t.instances():
        path = n.evalParm("cache")
        if path and n.node(path) == node:
            out.append(n)
    return out


def _atof(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return 0.0


def _rand(x: float) -> float:
    """HScript's rand(), which the Linker's Random values use."""
    return hou.hscriptExpression("rand(%r)" % x)


def linker_values(linker, index: int, count: int) -> dict:
    """{channel name: value} of a Hassan Wedge Linker for wedge `index` of
    `count` (what its Value parameters show for that wedge)."""
    t = min(max(index, 0), count - 1) / (count - 1) if count > 1 else 0.0
    out = {}
    for i in range(1, linker.evalParm("channels") + 1):
        name = linker.evalParm("name%d" % i)
        if not name:
            continue
        mode = linker.parm("mode%d" % i).evalAsString()
        vector = linker.parm("type%d" % i).evalAsString() == "vector"
        size = 3 if vector else 1
        if mode == "list":
            values = [_atof(v) for v in linker.evalParm("values%d" % i).split()]
            k = (index % max(len(values) // size, 1)) * size
            value = [values[k + c] if k + c < len(values) else 0.0 for c in range(size)]
        else:
            if vector:
                a, b = linker.evalParmTuple("vstart%d" % i), linker.evalParmTuple("vend%d" % i)
            else:
                a, b = (linker.evalParm("start%d" % i),), (linker.evalParm("end%d" % i),)
            if mode == "random":
                seed = linker.evalParm("seed%d" % i)
                f = [_rand(index * 7.31 + seed * 101.3 + 0.17 + c * 13.7) for c in range(size)]
            else:
                f = [t] * size
            value = [a[c] + (b[c] - a[c]) * f[c] for c in range(size)]
        out[name] = value if vector else value[0]
    return out


def wedge_record(node, index: int) -> dict:
    """What changes in wedge `index`: {parameter / channel name: value},
    from the node's Wedge Parameters and the Linkers that follow it."""
    values = {}
    for parm, value in wedge_values(node, index):
        values[parm.name()] = value
    for linker in linkers(node):
        values.update(linker_values(linker, index, node.evalParm("wedgecount")))
    return values


def write_wedge_file(node, wedge: int) -> None:
    """<version folder>/wedge.json: which wedge of how many, and its values."""
    folder = os.path.dirname(output_path(node, wedge, hou.frame()))
    path = os.path.join(folder, WEDGE_FILE)
    text = json.dumps({"wedge": wedge, "count": node.evalParm("wedgecount"), "values": wedge_record(node, wedge),
                       "node": node.path(), "hip": hou.hipFile.path()}, indent=2)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return
    except OSError:
        pass
    os.makedirs(folder, exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:     # another work item of the wedge is writing it
        if os.path.exists(tmp):
            os.remove(tmp)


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
    _notify_when_cooked(node)
    node.node("topnet/cook").cookWorkItems(block=block)


def _notify_when_cooked(node) -> None:
    """When the cook ends: tell Moseng's Backpack (it reads the project
    again) and, in Houdini, show failed work items in an error dialog."""
    import pdg

    top = node.node("topnet/cook")
    context, pdg_node = top.getPDGGraphContext(), top.getPDGNode()
    if context is None:
        return
    name, version = node.evalParm("name"), node.evalParm("version")
    what = "Hassan Cache (TOPs): %s v%d" % (name, version)
    if wedging(node):
        what += ", %d wedges" % node.evalParm("wedgecount")
    defer = None
    if hou.isUIAvailable():
        import hdefereval
        defer = hdefereval.executeDeferred

    def done(handler, event):
        # A PDG thread: pdg only, no hou (the dialog waits for the main thread).
        handler.removeFromAllEmitters()
        items = list(pdg_node.workItems) if pdg_node is not None else []
        failed = [w for w in items if w.state == pdg.workItemState.CookedFail]
        if failed:
            backpack.notify("%s: %d of %d work items failed" % (what, len(failed), len(items)))
            if defer is not None:
                defer(messages.error, "%d of %d work items failed while cooking %s v%d. Their logs are in the "
                                      "TOP network (Show TOP Network)." % (len(failed), len(items), name, version),
                      "Hassan Cache (TOPs)", "\n".join(w.label or w.name for w in failed))
        elif any(w.state == pdg.workItemState.CookedCancel for w in items):
            backpack.notify(what + ": cancelled")
        else:
            backpack.notify(what + ": cooked")
            if defer is not None:
                defer(messages.status, "%s v%d cooked" % (name, version), "Hassan Cache (TOPs)")

    context.addEventHandler(done, pdg.EventType.CookComplete, True)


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
        if item["wedge"] >= 0:
            write_wedge_file(node, item["wedge"])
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
        write_wedge_file(node, wedge)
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
