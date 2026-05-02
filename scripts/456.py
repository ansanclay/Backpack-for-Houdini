"""456.py — runs after every Houdini scene load.

Auto-starts the Backpack for Houdini TCP server so Moseng Backpack can
send materials without pressing the shelf button manually.

Set BACKPACK_NO_AUTOSTART=1 in your environment to disable auto-start.
"""

import os
import sys

# ── Ensure backpack_hou is on sys.path (belt-and-suspenders) ─────────────────
_here = os.path.dirname(os.path.abspath(__file__))          # …/scripts/
_libs = os.path.normpath(os.path.join(_here, "..", "python3.11libs"))
if os.path.isdir(_libs) and _libs not in sys.path:
    sys.path.insert(0, _libs)

# ── Auto-start ────────────────────────────────────────────────────────────────
if not os.getenv("BACKPACK_NO_AUTOSTART"):
    try:
        import backpack_hou
        backpack_hou.start()
    except Exception as exc:
        print("[Backpack] Auto-start failed: %s" % exc)
