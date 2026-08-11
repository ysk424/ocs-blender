"""OCS — 3D View N-panel."""

from __future__ import annotations

import bpy
from bpy.types import Panel


def _package_version() -> str:
    # Avoid circular import at package load time; fall back if needed.
    try:
        from . import __version__ as ver

        return ver
    except Exception:  # noqa: BLE001
        return "?"


def _label(layout, text: str, *, icon: str = "NONE") -> None:
    layout.label(text=text, icon=icon, translate=False)


def _prop(layout, data, name: str, *, text: str | None = None) -> None:
    kwargs: dict = {"translate": False}
    if text is not None:
        kwargs["text"] = text
    layout.prop(data, name, **kwargs)


class OCS_PT_main(Panel):
    bl_idname = "OCS_PT_main"
    bl_label = "OCS"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "OCS"

    def draw(self, context):
        layout = self.layout
        s = context.scene.ocs_settings
        _label(layout, f"OCS  v{_package_version()}")

        box = layout.box()
        _label(box, "Server")
        row = box.row(align=True)
        _prop(row, s, "host", text="Host")
        _prop(row, s, "port", text="Port")
        row = box.row(align=True)
        row.operator("ocs.ping", icon="URL", translate=False)
        row.operator("ocs.reset_server", icon="FILE_REFRESH", translate=False)
        if s.last_status:
            _label(box, s.last_status, icon="INFO")

        box = layout.box()
        _label(box, "Objects")
        row = box.row(align=True)
        _prop(row, s, "body", text="Body")
        row.operator("ocs.pick_body", text="", icon="EYEDROPPER", translate=False)
        row = box.row(align=True)
        _prop(row, s, "clothes", text="Clothes")
        row.operator("ocs.pick_clothes", text="", icon="EYEDROPPER", translate=False)

        box = layout.box()
        _label(box, "Frames")
        row = box.row(align=True)
        _prop(row, s, "frame_start", text="Start")
        _prop(row, s, "frame_end", text="End")
        row = box.row(align=True)
        row.operator("ocs.use_scene_range", text="Use Scene Range", translate=False)
        _prop(box, s, "export_body_animation", text="Body animation")

        box = layout.box()
        _label(box, "Simulation")
        _prop(box, s, "substeps")
        _prop(box, s, "iterations")
        _prop(box, s, "add_ground")
        col = box.column(align=True)
        _prop(col, s, "gravity_x", text="Gravity X")
        _prop(col, s, "gravity_y", text="Gravity Y")
        _prop(col, s, "gravity_z", text="Gravity Z")
        col = box.column(align=True)
        _prop(col, s, "density")
        _prop(col, s, "particle_radius")
        _prop(col, s, "tri_ke")
        _prop(col, s, "tri_ka")
        _prop(col, s, "edge_ke")

        box = layout.box()
        _label(box, "Run")
        col = box.column(align=True)
        col.scale_y = 1.2
        col.operator("ocs.run_simulation", icon="PLAY", translate=False)
        row = box.row(align=True)
        row.operator("ocs.clear_result", icon="TRASH", translate=False)
        if s.runtime_status:
            _label(box, s.runtime_status, icon="TIME")


classes = (OCS_PT_main,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
