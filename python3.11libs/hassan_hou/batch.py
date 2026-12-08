"""Batch work over a Moseng's Backpack project, for the Hassan TOP nodes.

    shots(root, ...)         the latest Houdini scene of each shot / asset
    library_models(...)      library 3D asset folders without a thumbnail

and, run by a TOP work item in its own hython:

    hython batch.py --hip <scene> --task caches|renders|flipbooks
                    [--nodes <pattern>] [--version-up] [--save]

opens the scene and saves every Hassan Cache / renders every Hassan Render
/ Hassan Flipbook whose name matches <pattern>.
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

from hassan_hou import project, versions  # noqa: E402

HIP_EXTS = (".hip", ".hiplc", ".hipnc")
MODEL_EXTS = (".obj", ".fbx", ".abc", ".usd", ".usda", ".usdc", ".usdz", ".bgeo")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".tga", ".bmp", ".exr", ".hdr")
_SKIP_DIRS = {"backup", "cache", ".git", "__pycache__"}
TASKS = {"caches": "hassan::cache", "renders": "hassan::render", "flipbooks": "hassan::flipbook"}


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


def run_task(hip: str, task: str, pattern: str = "*", version_up: bool = False, save: bool = False) -> list:
    """Open `hip` and run `task` on its matching nodes; returns their paths."""
    hou.hipFile.load(hip, suppress_save_prompt=True, ignore_load_warnings=True)
    # $JOB / $CACHE / $RENDER as Hassan Project sets them, when the scene
    # does not carry them (a batch hython has no artist environment).
    ctx = project.context()
    if ctx["root"] and os.path.normcase(os.path.normpath(project.variable("JOB") or "")) !=             os.path.normcase(os.path.normpath(ctx["root"])):
        project.set_variables(ctx)
    type_name = TASKS[task]
    done = []
    for node in hou.node("/").allSubChildren(recurse_in_locked_nodes=False):
        name = node.type().name()
        if (name != type_name and not name.startswith(type_name + "::")) or not fnmatch.fnmatch(node.name(), pattern):
            continue
        if getattr(node, "isBypassed", lambda: False)():
            continue
        module = node.hdaModule()
        if version_up:
            module.version_up(node)
        module.run(node)
        print("%s: %s -> %s" % (task, node.path(), node.evalParm("output")))
        done.append(node.path())
    if save and version_up and done:
        hou.hipFile.save()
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
        print("no %s nodes matching %r in %s" % (TASKS[args.task], args.nodes, args.hip))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
