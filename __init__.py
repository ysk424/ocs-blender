"""OCS — Blender client for ogc-server (Offset Geometric Contact cloth solver)."""

from __future__ import annotations

# Must be set before importing submodules that read package attributes
# (e.g. ui imports __version__). Otherwise Blender reports:
#   cannot import name '__version__' from partially initialized module
__version__ = "0.1.2"

import traceback

import bpy
from bpy.props import (
    BoolProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import Operator, PropertyGroup, Scene

from . import client as ocs_client
from . import mesh_io, ui


def _poll_mesh(_self, obj) -> bool:
    return obj is not None and obj.type == "MESH"


def _format_connect_error(host: str, port: int, exc: BaseException, *, action: str) -> str:
    """Human-readable message when ogc-server is unreachable."""
    text = str(exc)
    refused = (
        "10061" in text
        or "Connection refused" in text
        or "接続を拒否" in text
        or "拒否された" in text
    )
    if refused:
        return (
            f"{action} failed: nothing is listening on {host}:{port}. "
            "Start ogc-server first, e.g. "
            f'`py -3.13 -m server.main -v --host {host} --port {port}` '
            f"in the ogc-server repo. ({exc})"
        )
    return f"{action} failed: {exc}"


class OCSSettings(PropertyGroup):
    host: StringProperty(
        name="Host",
        default="127.0.0.1",
        description="ogc-server host",
    )
    port: IntProperty(
        name="Port",
        default=9090,
        min=1,
        max=65535,
        description="ogc-server TCP port",
    )
    body: PointerProperty(
        name="Body",
        type=bpy.types.Object,
        poll=_poll_mesh,
        description="Kinematic body collider mesh",
    )
    clothes: PointerProperty(
        name="Clothes",
        type=bpy.types.Object,
        poll=_poll_mesh,
        description="Deformable cloth mesh",
    )
    frame_start: IntProperty(name="Start", default=1, min=0)
    frame_end: IntProperty(name="End", default=30, min=0)
    export_body_animation: BoolProperty(
        name="Export body animation",
        default=True,
        description="Sample body mesh each frame and send as kinematic animation",
    )
    substeps: IntProperty(name="Substeps", default=8, min=1, max=64)
    iterations: IntProperty(name="Iterations", default=8, min=1, max=64)
    add_ground: BoolProperty(name="Add ground", default=True)
    gravity_x: FloatProperty(name="Gravity X", default=0.0)
    gravity_y: FloatProperty(name="Gravity Y", default=0.0)
    gravity_z: FloatProperty(name="Gravity Z", default=-9.81)
    density: FloatProperty(name="Density", default=0.2, min=1e-6)
    particle_radius: FloatProperty(name="Particle radius", default=0.01, min=1e-5)
    tri_ke: FloatProperty(name="Stretch (tri_ke)", default=1.0e3, min=0.0)
    tri_ka: FloatProperty(name="Area (tri_ka)", default=1.0e3, min=0.0)
    edge_ke: FloatProperty(name="Bend (edge_ke)", default=1.0e1, min=0.0)
    last_status: StringProperty(name="Last status", default="")
    runtime_status: StringProperty(name="Runtime", default="")


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------


class OCS_OT_pick_body(Operator):
    bl_idname = "ocs.pick_body"
    bl_label = "Pick Body"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Select a mesh object for body")
            return {"CANCELLED"}
        context.scene.ocs_settings.body = obj
        return {"FINISHED"}


class OCS_OT_pick_clothes(Operator):
    bl_idname = "ocs.pick_clothes"
    bl_label = "Pick Clothes"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Select a mesh object for clothes")
            return {"CANCELLED"}
        context.scene.ocs_settings.clothes = obj
        return {"FINISHED"}


class OCS_OT_use_scene_range(Operator):
    bl_idname = "ocs.use_scene_range"
    bl_label = "Use Scene Range"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.ocs_settings
        s.frame_start = context.scene.frame_start
        s.frame_end = context.scene.frame_end
        return {"FINISHED"}


class OCS_OT_ping(Operator):
    bl_idname = "ocs.ping"
    bl_label = "Ping Server"
    bl_options = {"REGISTER"}

    def execute(self, context):
        s = context.scene.ocs_settings
        try:
            with ocs_client.OCSClient(s.host, s.port, timeout=10.0) as cli:
                result = cli.ping()
            msg = (
                f"pong  server={result.get('server_version')}  "
                f"proto={result.get('protocol_version')}  "
                f"status={result.get('status')}"
            )
            s.last_status = msg
            self.report({"INFO"}, msg)
            return {"FINISHED"}
        except Exception as exc:  # noqa: BLE001
            s.last_status = _format_connect_error(s.host, s.port, exc, action="ping")
            self.report({"ERROR"}, s.last_status)
            return {"CANCELLED"}


class OCS_OT_reset_server(Operator):
    bl_idname = "ocs.reset_server"
    bl_label = "Reset Server Session"
    bl_options = {"REGISTER"}

    def execute(self, context):
        s = context.scene.ocs_settings
        try:
            with ocs_client.OCSClient(s.host, s.port, timeout=30.0) as cli:
                cli.reset()
            s.last_status = "server session reset"
            self.report({"INFO"}, s.last_status)
            return {"FINISHED"}
        except Exception as exc:  # noqa: BLE001
            s.last_status = f"reset failed: {exc}"
            self.report({"ERROR"}, s.last_status)
            return {"CANCELLED"}


class OCS_OT_clear_result(Operator):
    bl_idname = "ocs.clear_result"
    bl_label = "Clear OCS Result"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.ocs_settings
        if s.clothes is None:
            self.report({"ERROR"}, "Clothes not set")
            return {"CANCELLED"}
        n = mesh_io.clear_ocs_result(s.clothes)
        s.runtime_status = f"removed {n} OCS shape keys"
        self.report({"INFO"}, s.runtime_status)
        return {"FINISHED"}


class OCS_OT_run_simulation(Operator):
    bl_idname = "ocs.run_simulation"
    bl_label = "Run OCS Simulation"
    bl_description = "Send body + clothes to ogc-server, run SolverVBD, apply result shape keys"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.ocs_settings
        scene = context.scene

        if s.body is None:
            self.report({"ERROR"}, "Body mesh is not set")
            return {"CANCELLED"}
        if s.clothes is None:
            self.report({"ERROR"}, "Clothes mesh is not set")
            return {"CANCELLED"}
        if s.frame_end < s.frame_start:
            self.report({"ERROR"}, "frame_end must be >= frame_start")
            return {"CANCELLED"}

        num_frames = int(s.frame_end) - int(s.frame_start) + 1
        s.runtime_status = "exporting meshes..."
        # Force UI redraw of status (best-effort).
        for area in context.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()

        try:
            # --- export ---
            body_anim_packed = None
            body_anim_shape = None
            if s.export_body_animation:
                s.runtime_status = (
                    f"sampling body frames {s.frame_start}..{s.frame_end} "
                    f"(binary pack; large meshes take time)..."
                )
                body_rest, body_faces, body_anim_packed, body_anim_shape = (
                    mesh_io.extract_body_animation_packed(
                        s.body, s.frame_start, s.frame_end, scene=scene
                    )
                )
            else:
                body_rest, body_faces = mesh_io.extract_mesh_world(s.body)

            s.runtime_status = "exporting clothes rest pose..."
            cloth_verts, cloth_faces = mesh_io.extract_cloth_rest(
                s.clothes, s.frame_start, scene=scene
            )

            params = {
                "num_frames": num_frames,
                "fps": float(scene.render.fps) / float(scene.render.fps_base or 1.0),
                "substeps": int(s.substeps),
                "iterations": int(s.iterations),
                "add_ground": bool(s.add_ground),
                "gravity": [float(s.gravity_x), float(s.gravity_y), float(s.gravity_z)],
                "density": float(s.density),
                "particle_radius": float(s.particle_radius),
                "tri_ke": float(s.tri_ke),
                "tri_ka": float(s.tri_ka),
                "edge_ke": float(s.edge_ke),
            }

            # --- server ---
            s.runtime_status = f"connecting {s.host}:{s.port}..."
            with ocs_client.OCSClient(s.host, s.port, timeout=3600.0) as cli:
                cli.ping()
                cli.reset()
                s.runtime_status = (
                    f"load_body (V={len(body_rest)}, "
                    f"anim_bytes={0 if body_anim_packed is None else len(body_anim_packed)})..."
                )
                cli.load_body(
                    body_rest,
                    body_faces,
                    animation_packed=body_anim_packed,
                    animation_shape=body_anim_shape,
                )
                s.runtime_status = f"load_cloth (V={len(cloth_verts)})..."
                cli.load_cloth(cloth_verts, cloth_faces)
                s.runtime_status = "set_params..."
                cli.set_params(params)
                s.runtime_status = f"run ({num_frames} frames)..."
                run_info = cli.run(num_frames=num_frames)
                s.runtime_status = "get_result..."
                result = cli.get_result(include_faces=False, binary=True)

            frames = result.get("frames") or []
            if not frames:
                raise RuntimeError("server returned no frames")

            s.runtime_status = "applying shape keys..."
            applied = mesh_io.apply_cloth_animation(
                s.clothes,
                frames,
                start_frame=int(s.frame_start),
                scene=scene,
            )

            s.runtime_status = (
                f"done: {applied} frames, "
                f"V={result.get('num_vertices')}, "
                f"server={run_info.get('status')}"
            )
            s.last_status = s.runtime_status
            self.report({"INFO"}, s.runtime_status)
            return {"FINISHED"}

        except Exception as exc:  # noqa: BLE001
            text = str(exc)
            refused = "10061" in text or "Connection refused" in text or "拒否" in text
            if refused:
                s.runtime_status = _format_connect_error(s.host, s.port, exc, action="run")
            else:
                s.runtime_status = f"error: {exc}"
            s.last_status = s.runtime_status
            print(f"[OCS] run failed:\n{traceback.format_exc()}")
            self.report({"ERROR"}, s.runtime_status)
            return {"CANCELLED"}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

_CLASSES = (
    OCSSettings,
    OCS_OT_pick_body,
    OCS_OT_pick_clothes,
    OCS_OT_use_scene_range,
    OCS_OT_ping,
    OCS_OT_reset_server,
    OCS_OT_clear_result,
    OCS_OT_run_simulation,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    Scene.ocs_settings = PointerProperty(type=OCSSettings)
    ui.register()


def unregister():
    ui.unregister()
    if hasattr(Scene, "ocs_settings"):
        del Scene.ocs_settings
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
