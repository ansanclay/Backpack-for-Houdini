"""What Moseng's Hassan tells the artist (main thread for dialogs).

status(text)   the Hassan panel's last line (and the console)
error(text)    a popup (and the console with the traceback); printed only
               without a UI
"""

import bpy

TITLE = "Moseng's Hassan"
last = [""]


def _redraw() -> None:
    wm = getattr(bpy.context, "window_manager", None)
    for win in (wm.windows if wm else ()):
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def status(text: str) -> None:
    print("%s: %s" % (TITLE, text), flush=True)
    last[0] = text
    try:
        _redraw()
    except Exception:
        pass


def error(text: str, details: str = "") -> None:
    print("%s: ERROR: %s" % (TITLE, text) + ("\n" + details if details else ""), flush=True)
    last[0] = text
    wm = getattr(bpy.context, "window_manager", None)
    if bpy.app.background or wm is None or not wm.windows:
        return
    lines = [text[i:i + 90] for i in range(0, len(text), 90)] or [""]

    def draw(menu, _context):
        for line in lines:
            menu.layout.label(text=line)

    try:
        with bpy.context.temp_override(window=wm.windows[0]):
            wm.popup_menu(draw, title=TITLE, icon="ERROR")
    except Exception:
        pass
    _redraw()
