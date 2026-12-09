"""Batch work over a Moseng's Backpack project, for the Hassan TOP nodes.

    shots(root, ...)         the latest Houdini scene of each shot / asset
    library_models(...)      library 3D asset folders without a thumbnail

and, run by a TOP work item in its own hython:

    hython batch.py --hip <scene> --task caches|renders|flipbooks
                    [--nodes <pattern>] [--version-up] [--save]

opens the scene and saves every Hassan Cache (and Hassan Cache (TOPs)) /
renders every Hassan Render / Hassan Flipbook whose name matches <pattern>.
"""

import argparse
import fnmatch
import os
import sys

# A batch hython must not start the Moseng's Hassan server (port 29700
# belongs to the artist's Houdini).
os.environ.setdefault("HASSAN_NO_AUTOSTART", "1")
os.environ.setdefault("BACKPACK_NO_AUTOSTART", "1")

import hou  # noqa: E402

from hassan_hou import backpack, cache_tops, project, versions  # noqa: E402

HIP_EXTS = (".hip", ".hiplc", ".hipnc")
MODEL_EXTS = (".obj", ".fbx", ".abc", ".usd", ".usda", ".usdc", ".usdz", ".bgeo")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".tga", ".bmp", ".exr", ".hdr")
_SKIP_DIRS = {"backup", "cache", ".git", "__pycache__"}
TASKS = {"caches": ("hassan::cache", "hassan::cache_tops"), "renders": ("hassan::render",),
         "flipbooks": ("hassan::flipbook",)}


def _version_key(path: str):
    m = versions._parse(versions._stem(path))
    if not m:
        return (0, 0, path)
    return (int(m["major"]), int(m["minor"] or 0), path)


def shots(root: str, kind: str = "shot", pattern: str = "*", scene_pattern: str = "*") -> list:
    """[{entity, kind, task, hip, label, range, cache, render}] — the latest
    version of every Houdini scene group of each shot (or asset) whose
    name matches `pattern`, newest scene file per group."""
    cfg = project.load_config(root)
    roles = cfg.get("roles", {})
    entries = (roles.get("scenes") or project.SCENE_NAMES) if kind == "shot" \
        else (roles.get("assets") or project.ASSET_NAMES)
    base = project._role_folder(root, entries)
    info = cfg.get("shots" if kind == "shot" else "assets") or {}
    cache_root = project._role_folder(root, roles.get("caches") or project.CACHE_NAMES)
    render_root = project._role_folder(root, roles.get("renders") or project.RENDER_NAMES)
    out = []
    try:
        names = sorted(n for n in os.listdir(base) if os.path.isdir(os.path.join(base, n)))
    except OSError:
        return out
    for entity in names:
        if entity.startswith(".") or not fnmatch.fnmatch(entity.lower(), pattern.lower()):
            continue
        groups = {}
        for folder, dirs, files in os.walk(os.path.join(base, entity)):
            dirs[:] = [d for d in dirs if d.lower() not in _SKIP_DIRS and not d.startswith(".")]
            for f in files:
                if os.path.splitext(f)[1].lower() not in HIP_EXTS or not fnmatch.fnmatch(f.lower(),
                                                                                           scene_pattern.lower()):
                    continue
                if "_bak" in f.lower():
                    continue
                path = os.path.join(folder, f).replace("\\", "/")
                key = (folder, versions.group_of(path))
                if key not in groups or _version_key(path) > _version_key(groups[key]):
                    groups[key] = path
        frange = (info.get(entity) or {}).get("range") or cfg.get("frame_range") or (1001, 1100)
        for (folder, _), hip in sorted(groups.items()):
            out.append({
                "entity": entity,
                "kind": kind,
                "task": os.path.relpath(folder, os.path.join(base, entity)).replace("\\", "/"),
                "hip": hip,
                "label": versions.label_of(hip),
                "range": (int(frange[0]), int(frange[1])),
                "cache": cache_root + "/" + entity,
                "render": render_root + "/" + entity,
            })
    return out


def _has_preview(folder: str, files: list) -> bool:
    name = os.path.basename(folder).lower()
    for f in files:
        stem, ext = os.path.splitext(f)
        if ext.lower() in IMAGE_EXTS and (stem.lower() == name or "preview" in stem.lower()
                                          or "thumb" in stem.lower()):
            return True
    return False


def library_models(folder: str, missing_only: bool = True) -> list:
    """[(asset folder, mesh file)] for the 3D asset folders under `folder`
    (a folder with a mesh file directly in it), those without a preview
    image when `missing_only`."""
    out = []
    for path, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in ("cache", "__macosx"))
        meshes = sorted(f for f in files if os.path.splitext(f)[1].lower() in MODEL_EXTS)
        if not meshes:
            continue
        dirs[:] = []    # a mesh file makes this the asset folder
        if missing_only and _has_preview(path, files):
            continue
        name = os.path.basename(path).lower()
        meshes.sort(key=lambda f: (os.path.splitext(f)[0].lower() != name, not f.lower().endswith(".usd"), f))
        out.append((path.replace("\\", "/"), os.path.join(path, meshes[0]).replace("\\", "/")))
    return out


def _folder_key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _writes(node) -> list:
    """The product folders a Hassan Cache / Hassan Cache (TOPs) writes."""
    if node.type().name().startswith("hassan::cache_tops"):
        return cache_tops.product_folders(node)
    return [node.evalParm("cache_dir") + "/" + node.evalParm("name")]


def _upstream(node, writers: dict) -> set:
    """sessionIds of the nodes above `node`: through inputs, Object
    Merges, and the cache that writes what a Hassan Cache Load reads."""
    seen, todo = set(), list(node.inputs())
    while todo:
        n = todo.pop()
        if n is None or n.sessionId() in seen:
            continue
        seen.add(n.sessionId())
        todo.extend(n.inputs())
        name = n.type().name()
        if name == "object_merge":
            for i in range(1, n.evalParm("numobj") + 1):
                path = n.evalParm("objpath%d" % i)
                target = n.node(path) if path else None
                if target is not None and target.type().category() == hou.objNodeTypeCategory():
                    target = target.displayNode()
                todo.append(target)
        elif name.startswith("hassan::cache_load"):
            todo.append(writers.get(_folder_key(n.evalParm("cache_dir") + "/" + n.evalParm("product"))))
    return seen


def caches_above(node, caches: list) -> list:
    """The nodes of `caches` above `node`."""
    above = _upstream(node, {_folder_key(folder): n for n in caches for folder in _writes(n)})
    return [n for n in caches if n.sessionId() in above and n != node]


def cache_order(nodes: list) -> list:
    """`nodes` with every cache after the caches above it (sim → mesh →
    VDB), otherwise in scene order."""
    writers = {_folder_key(folder): n for n in nodes for folder in _writes(n)}
    ids = {n.sessionId() for n in nodes}
    above = {n.sessionId(): (_upstream(n, writers) & ids) - {n.sessionId()} for n in nodes}
    ordered, done = [], set()
    while len(ordered) < len(nodes):
        ready = [n for n in nodes if n.sessionId() not in done and above[n.sessionId()] <= done]
        if not ready:       # a loop: go on in scene order
            ready = [next(n for n in nodes if n.sessionId() not in done)]
        for n in ready:
            ordered.append(n)
            done.add(n.sessionId())
    return ordered


def reload_loaders(node) -> None:
    """Hassan Cache Loads that follow the latest version of what `node`
    wrote read it again."""
    t = hou.nodeType(hou.sopNodeTypeCategory(), "hassan::cache_load")
    if t is None:
        return
    folders = {_folder_key(f) for f in _writes(node)}
    for loader in t.instances():
        if loader.evalParm("version") in ("", "latest") and \
                _folder_key(loader.evalParm("cache_dir") + "/" + loader.evalParm("product")) in folders:
            loader.hdaModule().resolve(loader)


def frames(start: float, end: float, inc: float) -> list:
    out, f = [], start
    while f <= end + 1e-6:
        out.append(f)
        f += inc
    return out


def expected(node) -> list:
    """The files a Hassan Cache / Cache (TOPs) / Render / Flipbook writes
    when run (a Hassan Cache (TOPs): those of its work items, so Skip
    Existing leaves out what is on disk)."""
    if node.type().name().startswith("hassan::cache_tops"):
        return sorted({cache_tops.output_path(node, it["wedge"], f)
                       for it in cache_tops.items(node) for f in frames(it["start"], it["end"], it["inc"])})
    timedependent = node.parm("timedependent")
    if node.evalParm("trange") == 0 or (timedependent is not None and not timedependent.eval()):
        return [node.evalParm("output")]
    start, end, inc = node.evalParmTuple("f")
    return sorted({node.parm("output").evalAtFrame(f) for f in frames(start, end, inc if inc > 0 else 1.0)})


def _mtime(path: str):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def stamps(paths: list) -> dict:
    """{path: modification time, None when missing}, taken before writing."""
    return {p: _mtime(p) for p in paths}


def check_written(before: dict) -> None:
    """A File Cache or ROP that fails to cook does not raise in hython:
    fail when a file that should have been written is missing, or still
    the one that was there before (`before`, from stamps())."""
    missing = [p for p, t in sorted(before.items()) if _mtime(p) in (None, t)]
    if missing:
        raise RuntimeError("%d of %d files were not written (the node's errors are above):\n  %s"
                           % (len(missing), len(before), "\n  ".join(missing[:10])))


def run_task(hip: str, task: str, pattern: str = "*", version_up: bool = False, save: bool = False) -> list:
    """Open `hip` and run `task` on its matching nodes; returns their paths.
    Caches go upstream first, and once saved each is read from disk by what
    comes after it; at the end each keeps the Load from Disk its own save
    left (a Hassan Cache turns it on, as Save to Disk does). Fails, and
    tells Moseng's Backpack, when a node fails or does not write every
    file it should; the nodes after it are not run."""
    hou.hipFile.load(hip, suppress_save_prompt=True, ignore_load_warnings=True)
    project.ensure_variables()
    types = TASKS[task]
    nodes = []
    for node in hou.node("/").allSubChildren(recurse_in_locked_nodes=False):
        name = node.type().name()
        if not any(name == t or name.startswith(t + "::") for t in types) or not fnmatch.fnmatch(node.name(), pattern):
            continue
        if getattr(node, "isBypassed", lambda: False)():
            continue
        nodes.append(node)
    if task == "caches":
        nodes = cache_order(nodes)
    done, loaded = [], []
    for node in nodes:
        module = node.hdaModule()
        if version_up:
            module.version_up(node)
        before = stamps(expected(node))
        try:
            module.run(node)
            check_written(before)
        except Exception as e:
            reason = (str(e).splitlines() or [type(e).__name__])[0].split(" (")[0]
            backpack.notify("Hassan Shot Task failed: %s, %s: %s" % (os.path.basename(hip), node.path(), reason))
            raise
        print("%s: %s -> %s" % (task, node.path(), node.evalParm("output")))
        done.append(node.path())
        if task == "caches":
            loaded.append((node, node.evalParm("loadfromdisk")))
            node.parm("loadfromdisk").set(1)
            reload_loaders(node)
    for node, value in loaded:
        node.parm("loadfromdisk").set(value)
    if save and version_up and done:
        hou.hipFile.save()
    if done:
        backpack.notify("Hassan Shot Task: %s, %d %s" % (os.path.basename(hip), len(done),
                                                         task if len(done) > 1 else task[:-1]))
    return done


def main(argv) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hip", required=True)
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    parser.add_argument("--nodes", default="*")
    parser.add_argument("--version-up", action="store_true")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args(argv)
    done = run_task(args.hip, args.task, args.nodes, args.version_up, args.save)
    if not done:
        print("no %s nodes matching %r in %s" % (" / ".join(TASKS[args.task]), args.nodes, args.hip))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
