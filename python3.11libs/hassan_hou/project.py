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
REFERENCE_NAMES = ["ref", "refs", "reference", "references", "05_References"]
DEPARTMENTS = ["Layout", "Anim", "FX", "Lighting", "Comp"]
# Where a scene goes in its shot / asset folder (config.rs DEFAULT_SCENE_PATTERN).
SCENE_PATTERN = "0001/{dcc}/{project}_{entity}_{version}.{ext}"
HIP_EXTS = (".hip", ".hiplc", ".hipnc")

# Scene variables the Hassan Project node sets (saved with the hip file).
VARIABLES = ("JOB", "PROJECT", "ENTITY", "SHOT", "ASSET", "ASSETS", "CACHE", "RENDER")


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
    names = {n.lower(): n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n))} \
        if os.path.isdir(root) else {}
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
            "assets": "$HIP/asset", "cache": "$HIP/geo", "render": "$HIP/render",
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
        "assets": _role_folder(root, roles.get("assets") or ASSET_NAMES),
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
    """$JOB / $PROJECT = the project, $ENTITY and $SHOT or $ASSET, $ASSETS
    (the project's asset folder), $CACHE and $RENDER (the entity's cache
    and render folders). Scene variables (set -g) are saved with the hip
    file."""
    values = {
        "JOB": ctx["root"] or os.path.dirname(_slash(hou.hipFile.path())),
        "PROJECT": ctx["root"],
        "ENTITY": ctx["entity"],
        "SHOT": ctx["entity"] if ctx["kind"] == "shot" else "",
        "ASSET": ctx["entity"] if ctx["kind"] == "asset" else "",
        "ASSETS": ctx.get("assets", ""),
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


def ensure_variables() -> None:
    """$JOB / $CACHE / $RENDER as Hassan Project sets them, when the open
    scene does not carry them (a batch hython has no artist environment)."""
    ctx = context()
    if ctx["root"] and os.path.normcase(os.path.normpath(variable("JOB") or "")) != \
            os.path.normcase(os.path.normpath(ctx["root"])):
        set_variables(ctx)


def apply_timeline(fps: float, start: int, end: int) -> None:
    """Scene FPS and frame range (global and playback)."""
    if abs(hou.fps() - fps) > 1e-6:
        hou.setFps(fps)
    hou.playbar.setFrameRange(start, end)
    hou.playbar.setPlaybackRange(start, end)


def settings() -> dict:
    """The open scene's FPS, frame range, resolution, renderer and shutter
    (in frames): its Hassan Project node's (the first one) when it has
    one, else the project's (cache/pipeline.json; no renderer / shutter)."""
    ctx = context()
    out = {"fps": ctx["fps"], "range": ctx["range"], "resolution": ctx["resolution"], "renderer": "",
           "shutter": None}
    kind = hou.nodeType(hou.objNodeTypeCategory(), "hassan::project")
    for node in kind.instances() if kind is not None else ():
        out.update(fps=node.evalParm("fps"), range=tuple(node.evalParmTuple("frange")),
                   resolution=tuple(node.evalParmTuple("res")), renderer=node.evalParm("renderer"),
                   shutter=node.evalParm("shutter_angle") / 360.0)
        break
    return out


def hip_ext() -> str:
    """The extension this Houdini's license saves: hip, hiplc (Indie) or hipnc."""
    lic = hou.licenseCategory()
    if lic == hou.licenseCategoryType.Indie:
        return "hiplc"
    if lic in (getattr(hou.licenseCategoryType, n, None) for n in ("Apprentice", "ApprenticeHD", "Education")):
        return "hipnc"
    return "hip"


def entity_folder(root: str, kind: str, entity: str = "", cfg: dict = None) -> str:
    """Where the project's shots (`kind` "shot") or assets are: the first
    scenes / assets role folder; with `entity`, that one's folder."""
    cfg = load_config(root) if cfg is None else cfg
    roles = cfg.get("roles", {})
    entries = (roles.get("scenes") or SCENE_NAMES) if kind == "shot" else (roles.get("assets") or ASSET_NAMES)
    base = _role_folder(root, entries)
    return base + "/" + entity if entity else base


def entities(root: str, kind: str) -> list:
    """The project's shots or assets: those in its settings, then the
    other folders in the scenes / assets folder."""
    cfg = load_config(root)
    names = list((cfg.get("shots" if kind == "shot" else "assets") or {}).keys())
    base = entity_folder(root, kind, cfg=cfg)
    try:
        found = sorted(n for n in os.listdir(base) if os.path.isdir(os.path.join(base, n)) and n[:1] != ".")
    except OSError:
        found = []
    return names + [n for n in found if n not in names]


def scene_file(root: str, kind: str, entity: str, work: str = "0001", version: int = 1, ext: str = "") -> str:
    """`entity`'s scene `version` by the project's scene pattern
    (config.rs scene_path): <shot folder>/0001/hip/<project>_<shot>_v001.hip.
    `work` takes the place of the pattern's first folder when that is a
    number (0001)."""
    cfg = load_config(root)
    pattern = cfg.get("scene_pattern") or SCENE_PATTERN
    first, sep, rest = pattern.partition("/")
    if sep and first.isdigit() and work:
        pattern = work + "/" + rest
    rel = (pattern.replace("{project}", os.path.basename(root)).replace("{entity}", entity)
           .replace("{department}", "main").replace("{dcc}", "hip").replace("{ext}", ext or hip_ext())
           .replace("{version}", "v%03d" % version))
    return entity_folder(root, kind, entity, cfg) + "/" + rel


def _new_config(root: str, fps, resolution, frange) -> dict:
    """The settings Moseng's Backpack guesses for `root` (config.rs
    PipelineConfig::detect, field order kept): the scenes / assets roles
    start with the folders the project has."""
    top = {n.lower() for n in os.listdir(root) if os.path.isdir(os.path.join(root, n))} \
        if os.path.isdir(root) else set()

    def narrow(names):
        found = [n for n in names if n.lower() in top]
        return found + [n for n in names if n not in found]

    return {
        "version": 1,
        "roles": {"scenes": narrow(SCENE_NAMES), "assets": narrow(ASSET_NAMES), "caches": list(CACHE_NAMES),
                  "renders": list(RENDER_NAMES), "references": list(REFERENCE_NAMES)},
        "departments": list(DEPARTMENTS),
        "scene_pattern": SCENE_PATTERN,
        "fps": float(fps or 24.0),
        "resolution": [int(v) for v in (resolution or (1920, 1080))],
        "frame_range": [int(v) for v in (frange or (1001, 1100))],
        "shots": {},
        "assets": {},
    }


def register(root: str, kind: str, entity: str, frange=None, fps=None, resolution=None) -> str:
    """Make `root` a Moseng's Backpack project (cache/pipeline.json) if it is
    not one, with `fps`, `resolution` and `frange` as its defaults, and list
    `entity` in its shots (with `frange`) or assets, as the Project Browser
    does (mod.rs create_entity). Returns "project", "entity" or "" (nothing
    to do; a pipeline.json that does not parse is left alone)."""
    path = os.path.join(root, "cache", "pipeline.json")
    created = not os.path.isfile(path)
    cfg = _new_config(root, fps, resolution, frange) if created else load_config(root)
    if not cfg:
        return ""
    table = cfg.get("shots" if kind == "shot" else "assets")
    if not isinstance(table, dict):
        table = cfg["shots" if kind == "shot" else "assets"] = {}
    added = entity not in table
    if added:
        table[entity] = {"range": [int(frange[0]), int(frange[1])]} if kind == "shot" and frange else {}
    if not (created or added):
        return ""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:   # as serde_json's to_string_pretty
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    return "project" if created else "entity"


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


def next_version(folder: str) -> int:
    """The version after every v<N> folder in `folder` (1 when none)."""
    found = versions(folder)
    return found[-1] + 1 if found else 1


# Compound extensions first (Backpack: names.rs full_ext / geo cache_suffix).
_COMPOUND = (".bgeo.sc", ".bgeo.gz", ".vdb.sc")
PRODUCT_EXTS = (".bgeo.sc", ".bgeo.gz", ".bgeo", ".geo", ".vdb", ".vdb.sc", ".abc", ".usd", ".usda", ".usdc",
                ".usdz", ".fbx", ".obj", ".rs", ".ass", ".ply")


def full_ext(name: str) -> str:
    low = name.lower()
    for ext in _COMPOUND:
        if low.endswith(ext):
            return ext
    return os.path.splitext(low)[1]


def split_frame(name: str):
    """fire.1001.bgeo.sc → ("fire.", "1001", ".bgeo.sc"), or None (names.rs
    split_frame: 2+ digits right before the extension, not a version)."""
    ext = full_ext(name)
    head = name[:len(name) - len(ext)]
    digits = len(head) - len(head.rstrip("0123456789"))
    if digits < 2:
        return None
    prefix = head[:-digits]
    if prefix.lower().endswith("v") and len(prefix) > 1 and prefix[-2] in "._-":
        return None   # shot_v003.hip
    return prefix, head[-digits:], ext


def sequence_pattern(folder: str, name: str = "", exts=PRODUCT_EXTS):
    """The file (or frame sequence, as `prefix$F4.ext`) in `folder` to load;
    one whose prefix starts with `name` first. None when there is none."""
    try:
        files = sorted(os.listdir(folder))
    except OSError:
        return None
    found = []
    for f in files:
        if f.startswith(".") or full_ext(f) not in exts or not os.path.isfile(os.path.join(folder, f)):
            continue
        parts = split_frame(f)
        if parts:
            prefix, digits, ext = parts
            pattern = "%s$F%d%s" % (prefix, len(digits), ext) if len(digits) > 1 else prefix + "$F" + ext
        else:
            pattern = f
        if pattern not in found:
            found.append(pattern)
    if not found:
        return None
    found.sort(key=lambda p: (not p.lower().startswith(name.lower()), p) if name else p)
    return _slash(folder) + "/" + found[0]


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
