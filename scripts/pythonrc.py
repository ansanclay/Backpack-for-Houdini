"""pythonrc.py — runs when Houdini's Python interpreter initialises.

hou may not be available yet here, so we fall back to the HOUDINI_PATH
environment variable (populated by "path": "$PACKAGE" in package.json).
"""

import os
import sys


def _ensure_backpack_on_path():
    # HOUDINI_PATH on Windows uses ";" separator and ends with ";&"
    raw = os.environ.get("HOUDINI_PATH", "")
    for p in raw.replace(";&", "").split(";"):
        p = p.strip()
        if not p:
            continue
        for lib_dir in ("python3.11libs", "python3.10libs", "python_libs"):
            candidate = os.path.join(p, lib_dir)
            if os.path.isdir(os.path.join(candidate, "backpack_hou")):
                if candidate not in sys.path:
                    sys.path.insert(0, candidate)
                return


_ensure_backpack_on_path()
