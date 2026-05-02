"""pythonrc.py — runs when Houdini's Python interpreter initialises.

Ensures backpack_hou is importable by adding python3.11libs/ to sys.path
before any other code runs (failsafe for cases where PYTHONPATH from
package.json hasn't propagated yet).
"""

import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))          # …/scripts/
_libs = os.path.normpath(os.path.join(_here, "..", "python3.11libs"))

if os.path.isdir(_libs) and _libs not in sys.path:
    sys.path.insert(0, _libs)
