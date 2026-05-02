"""456.py — runs after every Houdini scene load.

Auto-starts the Backpack for Houdini server so Moseng Backpack can send
materials without needing to manually press the shelf button first.

To disable auto-start, set the environment variable:
    BACKPACK_NO_AUTOSTART=1
"""

import os

if not os.getenv("BACKPACK_NO_AUTOSTART"):
    try:
        import backpack_hou
        backpack_hou.start()
    except Exception as exc:
        print("[Backpack] Auto-start failed: %s" % exc)
