"""456.py — runs after every Houdini scene load.

Auto-starts the Backpack for Houdini TCP server.
Set BACKPACK_NO_AUTOSTART=1 to disable.

Path strategy
-------------
`"path": "$PACKAGE"` in package.json reliably adds the package root to
HOUDINI_PATH.  We search hou.houdiniPath() for a directory that contains
python3.11libs/backpack_hou/ and insert it into sys.path.
This avoids __file__ (not defined here) and env-var expansion issues.
"""

import os
import sys


def _ensure_backpack_on_path():
    """Search Houdini's path for the backpack_hou package libs directory."""
    # hou is always available in 456.py (runs after Houdini Python is ready)
    try:
        import hou
        for p in hou.houdiniPath():
            for lib_dir in ("python3.11libs", "python3.10libs", "python_libs"):
                candidate = os.path.join(p, lib_dir)
                if os.path.isdir(os.path.join(candidate, "backpack_hou")):
                    if candidate not in sys.path:
                        sys.path.insert(0, candidate)
                    return True
    except Exception as e:
        print("[Backpack] Path search warning: %s" % e)
    return False


_ensure_backpack_on_path()

if not os.getenv("BACKPACK_NO_AUTOSTART"):
    try:
        import backpack_hou
        backpack_hou.start()
    except Exception as exc:
        print("[Backpack] Auto-start failed: %s" % exc)
