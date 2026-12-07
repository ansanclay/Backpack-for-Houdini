"""Moseng's Hassan — Redshift material network builder.

Receives material data from Moseng's Backpack over a local TCP socket
and builds a complete Redshift VOP network in the current scene.

Usage (Houdini shelf or 456.py):
    import hassan_hou
    hassan_hou.start()   # start listening
    hassan_hou.stop()    # stop
    hassan_hou.status()  # "running" | "stopped"
"""

from hassan_hou.server import get_server

__all__ = ["start", "stop", "status", "get_server"]


def start() -> None:
    get_server().start()


def stop() -> None:
    get_server().stop()


def status() -> str:
    return "running" if get_server().is_running() else "stopped"
