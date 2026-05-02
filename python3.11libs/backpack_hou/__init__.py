"""Backpack for Houdini — Redshift material network builder.

Receives material data from Moseng Backpack over a local TCP socket
and builds a complete Redshift VOP network in the current scene.

Usage (Houdini shelf or 456.py):
    import backpack_hou
    backpack_hou.start()   # start listening
    backpack_hou.stop()    # stop
    backpack_hou.status()  # "running" | "stopped"
"""

from backpack_hou.server import get_server

__all__ = ["start", "stop", "status", "get_server"]


def start() -> None:
    get_server().start()


def stop() -> None:
    get_server().stop()


def status() -> str:
    return "running" if get_server().is_running() else "stopped"
