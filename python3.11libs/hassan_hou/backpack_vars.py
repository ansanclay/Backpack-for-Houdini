"""$BACKPACK: files from the Backpack library are linked through a variable.

Moseng's Backpack sends the library root with each material / texture ("library").
link() makes $BACKPACK point at it — as a scene variable (`set -g`, saved
with the hip file like $JOB), unless $BACKPACK already expands to that
folder (e.g. set in houdini.env) — and rewrites paths inside the library
as $BACKPACK/<rest>. Paths outside it are left as they are.
"""

import os

import hou

VAR = "BACKPACK"


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)).replace("\\", "/").rstrip("/")


def ensure_var(library: str) -> bool:
    """Point $BACKPACK at `library`; False if there is no library."""
    if not library:
        return False
    if _norm(hou.expandString("$" + VAR) or "") != _norm(library):
        hou.hscript('set -g %s = "%s"' % (VAR, library.replace("\\", "/")))
    return True


def linked(path: str, library: str) -> str:
    """`path` as $BACKPACK/<rest> when it is inside `library`."""
    if not library or not path:
        return path
    root, p = _norm(library), _norm(path)
    if p.startswith(root + "/"):
        rest = os.path.normpath(path).replace("\\", "/")[len(root) + 1:]
        return "$%s/%s" % (VAR, rest)
    return path


def link_maps(maps: dict, library: str) -> dict:
    if not ensure_var(library):
        return maps
    return {k: linked(v, library) for k, v in maps.items()}


def link_path(path: str, library: str) -> str:
    if not ensure_var(library):
        return path
    return linked(path, library)
