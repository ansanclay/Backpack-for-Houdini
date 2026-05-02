"""pythonrc.py — runs when Houdini's Python interpreter initialises.

Adds python3.11libs/ to sys.path using the BACKPACK_HOU_ROOT env var
set by package.json.  Does NOT use __file__ (not defined in this context).
"""

import os
import sys

root = os.environ.get("BACKPACK_HOU_ROOT", "")
if root:
    libs = os.path.join(root, "python3.11libs")
    if os.path.isdir(libs) and libs not in sys.path:
        sys.path.insert(0, libs)
