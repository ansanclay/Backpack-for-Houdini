"""The open scene's place in a Moseng's Backpack project.

A project is the nearest folder above the hip file with
cache/pipeline.json (written by Moseng's Backpack's Project Browser). Its
folder roles say where scenes, assets, caches and renders are; the shot or
asset is the folder right inside a scenes / assets role folder
(work/<shot>/0001/hip/<project>_<shot>_v001.hip). Mirrors
backpack-core/src/pipeline/config.rs.

Used by the Hassan Project and Hassan Cache HDAs.
"""

import json
import os

import hou

# config.rs defaults, used when pipeline.json leaves a role out.
SCENE_NAMES = ["work", "scenes", "scene", "02_Scenes", "hip"]
ASSET_NAMES = ["asset", "assets", "01_Assets"]
CACHE_NAMES = ["bake", "geo", "cache", "caches", "vdb", "sim", "rsProxy", "03_Caches", "06_Exports"]
RENDER_NAMES = ["render", "renders", "output", "04_Renders", "playblast", "flipbook"]

# Scene variables the Hassan Project node sets (saved with the hip file).
VARIABLES = ("JOB", "PROJECT", "ENTITY", "SHOT", "ASSET", "CACHE", "RENDER")


def _slash(path: str) -> str:
    return path.replace("\\", "/").rstrip("/")


def find_root(start: str):
    """The nearest folder at or above `start` with cache/pipeline.json."""
    path = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(path, "cache", "pipeline.json")):
            return _slash(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def load_config(root: str) -> dict:
    try:
        with open(os.path.join(root, "cache", "pipeline.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _role_folder(root: str, entries: list) -> str:
    """The first role folder that exists: a path entry (with "/") from the
    root, else a folder of that name right in the root. Falls back to the
    first entry (created on write)."""
    for entry in entries:
        if "/" in entry and os.path.isdir(os.path.join(root, entry)):
            return _slash(os.path.join(root, entry))
    names = {n.lower(): n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n))}
    for entry in entries:
        if "/" not in entry and entry.lower() in names:
            return _slash(os.path.join(root, names[entry.lower()]))
    return _slash(os.path.join(root, entries[0])) if entries else root


def _entity(rel_parts: list, scenes: list, assets: list):
    """("shot" | "asset", name) for the folder right inside a scenes /
    assets role folder, or ("", "")."""
    for kind, entries in (("shot", scenes), ("asset", assets)):
        paths = [e.strip("/").lower().split("/") for e in entries if "/" in e]
        names = {e.lower() for e in entries if "/" not in e}
        lower = [p.lower() for p in rel_parts]
        for i in range(len(rel_parts) - 1):   # the last part is the file
            if lower[i] in names or any(lower[i + 1 - len(p):i + 1] == p for p in paths if i + 1 >= len(p)):
                if i + 1 < len(rel_parts) - 1:
                    return kind, rel_parts[i + 1]
    return "", ""


def context(hip: str = None) -> dict:
    """Where the scene `hip` (default: the open one) sits in its project."""
    hip = _slash(hip or hou.hipFile.path())
    hip_dir = os.path.dirname(hip)
    root = find_root(hip_dir)
    if root is None:
        return {
            "root": "", "project": "", "kind": "", "entity": "",
            "cache": "$HIP/geo", "render": "$HIP/render",
            "fps": hou.fps(), "range": tuple(int(f) for f in hou.playbar.frameRange()),
            "resolution": (1920, 1080),
        }
    cfg = load_config(root)
    roles = cfg.get("roles", {})
    rel = os.path.relpath(hip, root).replace("\\", "/").split("/")
    kind, entity = _entity(rel, roles.get("scenes") or SCENE_NAMES, roles.get("assets") or ASSET_NAMES)
    cache = _role_folder(root, roles.get("caches") or CACHE_NAMES)
    render = _role_folder(root, roles.get("renders") or RENDER_NAMES)
    if entity:
        cache, render = cache + "/" + entity, render + "/" + entity
    info = (cfg.get("shots") if kind == "shot" else cfg.get("assets") if kind == "asset" else None) or {}
    frange = (info.get(entity) or {}).get("range") or cfg.get("frame_range") or (1001, 1100)
    return {
        "root": root,
        "project": os.path.basename(root),
        "kind": kind,
        "entity": entity,
        "cache": cache,
        "render": render,
        "fps": float(cfg.get("fps") or hou.fps()),
        "range": (int(frange[0]), int(frange[1])),
        "resolution": tuple(int(v) for v in (cfg.get("resolution") or (1920, 1080))),
    }


def variable(name: str):
    """A scene / environment variable's value, or None when unset."""
    expand = hou.text.expandString if hasattr(hou, "text") else hou.expandString
    value = expand("$" + name)
    return None if value in ("", "$" + name) else value


def set_variables(ctx: dict) -> dict:
    """$JOB / $PROJECT = the project, $ENTITY and $SHOT or $ASSET, $CACHE and
    $RENDER (the entity's cache and render folders). Scene variables
    (set -g) are saved with the hip file."""
    values = {
        "JOB": ctx["root"] or os.path.dirname(_slash(hou.hipFile.path())),
        "PROJECT": ctx["root"],
        "ENTITY": ctx["entity"],
        "SHOT": ctx["entity"] if ctx["kind"] == "shot" else "",
        "ASSET": ctx["entity"] if ctx["kind"] == "asset" else "",
        "CACHE": ctx["cache"],
        "RENDER": ctx["render"],
    }
    for name, value in values.items():
        if value:
            hou.hscript('set -g %s = "%s"' % (name, value.replace('"', '\\"')))
        else:
            hou.hscript("set -u %s" % name)
    hou.hscript("varchange")
    return values


def apply_timeline(fps: float, start: int, end: int) -> None:
    """Scene FPS and frame range (global and playback)."""
    if abs(hou.fps() - fps) > 1e-6:
        hou.setFps(fps)
    hou.playbar.setFrameRange(start, end)
    hou.playbar.setPlaybackRange(start, end)


def versions(folder: str) -> list:
    """The v<N> folders in `folder` as numbers, ascending."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    found = []
    for n in names:
        if n[:1] in "vV" and n[1:].isdigit() and os.path.isdir(os.path.join(folder, n)):
            found.append(int(n[1:]))
    return sorted(found)


def open_folder(path: str) -> None:
    path = os.path.normpath(path)
    while path and not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            return
        path = parent
    if hasattr(os, "startfile"):
        os.startfile(path)
    else:
        hou.ui.showInFileBrowser(path)
