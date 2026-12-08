"""456.py — runs after every Houdini scene load.

Auto-starts the Moseng's Hassan TCP server.
Set HASSAN_NO_AUTOSTART=1 to disable.

Path strategy
-------------
`"path": "$PACKAGE"` in package.json reliably adds the package root to
HOUDINI_PATH.  We search hou.houdiniPath() for a directory that contains
python3.11libs/hassan_hou/ and insert it into sys.path.
This avoids __file__ (not defined here) and env-var expansion issues.
"""

import os
import sys


def _ensure_backpack_on_path():
    """Search Houdini's path for the hassan_hou package libs directory."""
    # hou is always available in 456.py (runs after Houdini Python is ready)
    try:
        import hou
        for p in hou.houdiniPath():
            for lib_dir in ("python3.11libs", "python3.10libs", "python_libs"):
                candidate = os.path.join(p, lib_dir)
                if os.path.isdir(os.path.join(candidate, "hassan_hou")):
                    if candidate not in sys.path:
                        sys.path.insert(0, candidate)
                    return True
    except Exception as e:
        print("[Hassan] Path search warning: %s" % e)
    return False


_ensure_backpack_on_path()

if not os.getenv("HASSAN_NO_AUTOSTART"):
    try:
        import hassan_hou
        from hassan_hou import messages
        with messages.quiet():      # a busy port: the status bar, not a dialog per scene load
            hassan_hou.start()
    except Exception as exc:
        import hou
        if hou.isUIAvailable():
            hou.ui.displayMessage("Moseng's Hassan could not start: %s" % exc, severity=hou.severityType.Error,
                                  title="Moseng's Hassan")
        else:
            print("[Hassan] Auto-start failed: %s" % exc)
