"""456.py — runs after every Houdini scene load.

Auto-starts the Backpack for Houdini TCP server so Moseng Backpack can
send materials without pressing the shelf button manually.

Set BACKPACK_NO_AUTOSTART=1 in your environment to disable auto-start.
Does NOT use __file__ (not defined in Houdini's script execution context).
"""

import os
import sys

# Belt-and-suspenders: add python3.11libs/ via the env var from package.json
root = os.environ.get("BACKPACK_HOU_ROOT", "")
if root:
    libs = os.path.join(root, "python3.11libs")
    if os.path.isdir(libs) and libs not in sys.path:
        sys.path.insert(0, libs)

# Auto-start the server
if not os.getenv("BACKPACK_NO_AUTOSTART"):
    try:
        import backpack_hou
        backpack_hou.start()
    except Exception as exc:
        print("[Backpack] Auto-start failed: %s" % exc)
