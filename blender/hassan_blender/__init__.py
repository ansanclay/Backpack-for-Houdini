"""Moseng's Hassan for Blender: the Blender side of Moseng's Backpack.

Backpack sends materials, textures, caches, Quixel plants and scene
requests (save a new version, open a version) to 127.0.0.1:29701; the
Houdini Hassan listens on 29700, so both can run at once. The server starts
with Blender (Preferences) or from the Hassan tab of the 3D View's sidebar.
"""

import bpy

from . import messages, ops, server


def _tick():
    server.pump()
    return 0.05


def _prefs():
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


class HassanPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    autostart: bpy.props.BoolProperty(
        name="Start with Blender", default=True,
        description="Listen for Moseng's Backpack as soon as Blender starts")

    def draw(self, context):
        self.layout.prop(self, "autostart")


class HASSAN_OT_start(bpy.types.Operator):
    """Listen for Moseng's Backpack"""

    bl_idname = "hassan.start"
    bl_label = "Start Hassan"

    def execute(self, context):
        server.get().start()
        return {"FINISHED"}


class HASSAN_OT_stop(bpy.types.Operator):
    """Stop listening for Moseng's Backpack"""

    bl_idname = "hassan.stop"
    bl_label = "Stop Hassan"

    def execute(self, context):
        server.get().stop()
        return {"FINISHED"}


class HASSAN_PT_panel(bpy.types.Panel):
    bl_label = "Moseng's Hassan"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Hassan"

    def draw(self, context):
        layout = self.layout
        srv = server.get()
        row = layout.row()
        if srv.running():
            row.label(text="Listening on port %d" % srv.port, icon="CHECKMARK")
            layout.operator("hassan.stop", icon="PAUSE")
        else:
            row.label(text="Stopped", icon="RADIOBUT_OFF")
            layout.operator("hassan.start", icon="PLAY")
        if messages.last[0]:
            col = layout.column()
            col.scale_y = 0.8
            col.label(text=messages.last[0])


_CLASSES = (HassanPreferences, ops.HASSAN_OT_open_scene, HASSAN_OT_start, HASSAN_OT_stop, HASSAN_PT_panel)


def _autostart():
    prefs = _prefs()
    if prefs is None or prefs.autostart:
        server.get().start()


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, persistent=True)
    if not bpy.app.background:
        # After start-up, once the preferences are readable.
        bpy.app.timers.register(_autostart, first_interval=0.5)


def unregister():
    server.get().stop()
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
