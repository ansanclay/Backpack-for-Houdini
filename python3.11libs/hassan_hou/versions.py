"""Saving the scene as its next version with a note, the way Moseng's
Backpack's Project Browser does (backpack-core pipeline/scenes.rs): the
note goes to <project>/cache/versions/<scene folder>/<group>.json, where
the browser shows it next to the version.

    Shot_010_v003.hip → Shot_010_v004.hip, note under "v004" in
    cache/versions/work/Shot_010/0001/hip/Shot_010_#v#.json
"""

import getpass
import json
import os
import re
import time

import hou

from hassan_hou import project

# names.rs VERSION: the last v<digits> token, an optional _<minor>, then the rest.
_VERSION = re.compile(r"(?i)^(?P<pre>.*?)(?P<sep>[._\-]?)v(?P<major>\d{1,5})"
                      r"(?:(?P<msep>[._\-])(?P<minor>\d{1,4}))?(?P<post>(?:[._\-\s].*)?)$")


def _parse(stem: str):
    m = _VERSION.match(stem)
    if not m:
        return None
    if not m["sep"] and m["pre"] and m["pre"][-1].isalnum():
        return None   # "Rev2" is a word
    return m


def _label(m, major: int, minor) -> str:
    s = "v%0*d" % (len(m["major"]), major)
    if minor is not None:
        s += "%s%0*d" % (m["msep"], len(m["minor"]), minor)
    return s


def label_of(path: str) -> str:
    """v003 for …_v003.hip, "" without a version."""
    m = _parse(_stem(path))
    if not m:
        return ""
    return _label(m, int(m["major"]), int(m["minor"]) if m["minor"] else None)


def group_of(path: str) -> str:
    """Shot_010_{v} for Shot_010_v003.hip (scenes.rs group_of)."""
    stem = _stem(path)
    m = _parse(stem)
    return "%s%s{v}%s" % (m["pre"], m["sep"], m["post"]) if m else stem


def _stem(path: str) -> str:
    name = os.path.basename(path)
    return name[:len(name) - len(project.full_ext(name))]


def next_path(path: str) -> str:
    """The file after `path` (minor if it has one, else major; padding kept);
    `<stem>_v001` when it has no version (scenes.rs next_version_path)."""
    folder, name = os.path.split(path)
    ext = project.full_ext(name)
    stem = name[:len(name) - len(ext)]
    m = _parse(stem)
    if not m:
        return os.path.join(folder, stem + "_v001" + ext).replace("\\", "/")
    minor = int(m["minor"]) + 1 if m["minor"] else None
    major = int(m["major"]) + (0 if minor is not None else 1)
    return os.path.join(folder, "%s%s%s%s%s" % (m["pre"], m["sep"], _label(m, major, minor), m["post"], ext)) \
        .replace("\\", "/")


def info_path(root: str, path: str) -> str:
    """<project>/cache/versions/<scene folder rel>/<group with {} → #>.json"""
    rel = os.path.relpath(os.path.dirname(path), root)
    safe = group_of(path).replace("{", "#").replace("}", "#")
    return os.path.normpath(os.path.join(root, "cache", "versions", rel, safe + ".json")).replace("\\", "/")


def record(path: str, comment: str, from_label: str = "") -> bool:
    """Write the note for the version `path`; False outside a project."""
    root = project.find_root(os.path.dirname(path))
    label = label_of(path)
    if root is None or not label:
        return False
    target = info_path(root, path)
    try:
        with open(target, encoding="utf-8") as f:
            infos = json.load(f)
    except (OSError, ValueError):
        infos = {}
    info = {"comment": comment, "user": os.environ.get("USERNAME") or os.environ.get("USER") or getpass.getuser(),
            "time": time.time()}
    if from_label:
        info["from"] = from_label
    infos[label] = info
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(infos, f, indent=2, ensure_ascii=False)
    return True


def save_next(comment: str = "") -> str:
    """Save the open scene as its next version (never over an existing
    file) and record `comment`. Returns the new path."""
    current = hou.hipFile.path()
    target = next_path(current)
    while os.path.exists(target):
        target = next_path(target)
    hou.hipFile.save(target)
    record(target, comment, label_of(current))
    return target


def number_of(path: str) -> int:
    """3 for …_v003.hip (…_v003_02.hip too), 0 without a version."""
    m = _parse(_stem(path))
    return int(m["major"]) if m else 0


def siblings(path: str) -> dict:
    """{version number: file} of the Houdini scenes of `path`'s version
    group in its folder (Shot_010_v001.hip, Shot_010_v002.hiplc, …; the
    first file of a number, backups left out). `path` need not exist."""
    found = {}
    if not path:
        return found
    folder = os.path.dirname(path)
    group = group_of(path)
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return found
    for name in names:
        if project.full_ext(name) not in project.HIP_EXTS or "_bak" in name.lower():
            continue
        if group_of(name) == group and number_of(name):
            found.setdefault(number_of(name), folder + "/" + name)
    return dict(sorted(found.items()))


def notes(path: str) -> dict:
    """Every recorded note of `path`'s group: {label: info}."""
    root = project.find_root(os.path.dirname(path))
    if root is None:
        return {}
    try:
        with open(info_path(root, path), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}
