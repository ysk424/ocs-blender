"""Extract Blender meshes for ogc-server and apply cloth vertex animation."""

from __future__ import annotations

from typing import Sequence

import bpy
from mathutils import Matrix, Vector

SHAPE_KEY_PREFIX = "OCS_"


class MeshIOError(Exception):
    """Invalid mesh / topology / animation for OCS."""


def _evaluated_mesh(obj: bpy.types.Object, depsgraph: bpy.types.Depsgraph):
    eval_obj = obj.evaluated_get(depsgraph)
    mesh = eval_obj.to_mesh()
    return eval_obj, mesh


def extract_mesh_world(
    obj: bpy.types.Object,
    *,
    depsgraph: bpy.types.Depsgraph | None = None,
    evaluated: bool = True,
) -> tuple[list[list[float]], list[int]]:
    """Return triangle mesh in world space: (vertices[V][3], flat faces).

    When *evaluated* is True (default), armature / modifiers are applied.
    Use evaluated=False for clothes so vertex counts match the editable mesh
    (shape keys target the original mesh datablock).
    """
    if obj is None or obj.type != "MESH":
        raise MeshIOError("mesh object required")

    if evaluated:
        deps = depsgraph or bpy.context.evaluated_depsgraph_get()
        eval_obj, mesh = _evaluated_mesh(obj, deps)
        try:
            return _mesh_to_world_lists(mesh, eval_obj.matrix_world, obj.name)
        finally:
            eval_obj.to_mesh_clear()

    mesh = obj.data
    return _mesh_to_world_lists(mesh, obj.matrix_world, obj.name)


def _mesh_to_world_lists(mesh, matrix_world: Matrix, name: str) -> tuple[list[list[float]], list[int]]:
    mesh.calc_loop_triangles()
    vertices = [[*(matrix_world @ v.co)] for v in mesh.vertices]
    faces: list[int] = []
    for tri in mesh.loop_triangles:
        faces.extend(int(i) for i in tri.vertices)
    if not vertices:
        raise MeshIOError(f"{name}: no vertices")
    if not faces:
        raise MeshIOError(f"{name}: no triangles (need faces)")
    return vertices, faces


def extract_body_animation(
    body: bpy.types.Object,
    frame_start: int,
    frame_end: int,
    *,
    scene: bpy.types.Scene | None = None,
) -> tuple[list[list[float]], list[int], list[list[list[float]]]]:
    """Sample body mesh each frame in [frame_start, frame_end] (inclusive).

    Topology (faces + vertex count) is taken from *frame_start* and must stay
    constant. Returns (rest_vertices, faces, animation[F][V][3]).

    Warning: full nested lists are memory-heavy for large meshes; prefer
    :func:`extract_body_animation_packed` for production sizes.
    """
    rest, faces, packed, shape = extract_body_animation_packed(
        body, frame_start, frame_end, scene=scene
    )
    # Unpack only when caller needs lists (tests / small demos).
    f_count, v_count, _ = shape
    anim: list[list[list[float]]] = []
    import struct as _struct

    v3 = _struct.Struct("<3f")
    off = 0
    for _ in range(f_count):
        frame = []
        for _ in range(v_count):
            frame.append(list(v3.unpack_from(packed, off)))
            off += 12
        anim.append(frame)
    return rest, faces, anim


def extract_body_animation_packed(
    body: bpy.types.Object,
    frame_start: int,
    frame_end: int,
    *,
    scene: bpy.types.Scene | None = None,
) -> tuple[list[list[float]], list[int], bytes, tuple[int, int, int]]:
    """Sample body animation into a contiguous float32 LE buffer.

    Returns ``(rest_vertices, faces, packed_bytes, (F, V, 3))``.
    Peak memory stays near one evaluated mesh + the packed buffer.
    """
    import struct as _struct

    if body is None or body.type != "MESH":
        raise MeshIOError("body must be a mesh object")
    if frame_end < frame_start:
        raise MeshIOError(f"invalid frame range {frame_start}..{frame_end}")

    scn = scene or bpy.context.scene
    current = scn.frame_current
    faces: list[int] | None = None
    rest: list[list[float]] | None = None
    vcount: int | None = None
    chunks: list[bytes] = []
    v3 = _struct.Struct("<3f")
    f_count = 0

    try:
        for frame in range(int(frame_start), int(frame_end) + 1):
            scn.frame_set(frame)
            deps = bpy.context.evaluated_depsgraph_get()
            verts, f = extract_mesh_world(body, depsgraph=deps, evaluated=True)
            if faces is None:
                faces = f
                rest = verts
                vcount = len(verts)
            elif len(verts) != vcount:
                raise MeshIOError(
                    f"body vertex count changed at frame {frame}: "
                    f"{len(verts)} != {vcount} (modifiers / topology must be stable)"
                )
            buf = bytearray(len(verts) * 12)
            off = 0
            for vert in verts:
                v3.pack_into(buf, off, float(vert[0]), float(vert[1]), float(vert[2]))
                off += 12
            chunks.append(bytes(buf))
            f_count += 1
    finally:
        scn.frame_set(current)

    assert rest is not None and faces is not None and vcount is not None
    return rest, faces, b"".join(chunks), (f_count, vcount, 3)


def extract_cloth_rest(
    cloth: bpy.types.Object,
    frame: int,
    *,
    scene: bpy.types.Scene | None = None,
) -> tuple[list[list[float]], list[int]]:
    """Cloth rest pose at *frame* (world space, original mesh datablock).

    Uses non-evaluated geometry so result shape keys can be written back.
    """
    if cloth is None or cloth.type != "MESH":
        raise MeshIOError("clothes must be a mesh object")
    scn = scene or bpy.context.scene
    current = scn.frame_current
    try:
        scn.frame_set(int(frame))
        return extract_mesh_world(cloth, evaluated=False)
    finally:
        scn.frame_set(current)


def _clear_ocs_shape_keys(obj: bpy.types.Object) -> None:
    mesh = obj.data
    if mesh.shape_keys is None:
        return
    keys = [kb for kb in mesh.shape_keys.key_blocks if kb.name.startswith(SHAPE_KEY_PREFIX)]
    # Remove from last to first; skip Basis.
    for kb in reversed(keys):
        obj.shape_key_remove(kb)


def apply_cloth_animation(
    cloth: bpy.types.Object,
    frames: Sequence[Sequence[Sequence[float]]],
    *,
    start_frame: int,
    scene: bpy.types.Scene | None = None,
) -> int:
    """Apply world-space cloth frames as OCS_* shape keys + value keyframes.

    Returns the number of frames applied.
    """
    if cloth is None or cloth.type != "MESH":
        raise MeshIOError("clothes must be a mesh object")
    if not frames:
        raise MeshIOError("empty animation")

    scn = scene or bpy.context.scene
    mesh = cloth.data
    inv_world = cloth.matrix_world.inverted()
    n_verts = len(mesh.vertices)
    n_frames = len(frames)

    if len(frames[0]) != n_verts:
        raise MeshIOError(
            f"result vertex count {len(frames[0])} != clothes mesh vertices {n_verts}. "
            "Run on the same mesh that was sent (no remesh / topology change)."
        )

    # Ensure Basis exists from current rest.
    if mesh.shape_keys is None:
        cloth.shape_key_add(name="Basis", from_mix=False)
    else:
        _clear_ocs_shape_keys(cloth)

    key_blocks: list[bpy.types.ShapeKey] = []
    for i, frame_pos in enumerate(frames):
        if len(frame_pos) != n_verts:
            raise MeshIOError(f"frame {i}: vertex count {len(frame_pos)} != {n_verts}")
        kb = cloth.shape_key_add(name=f"{SHAPE_KEY_PREFIX}{i:04d}", from_mix=False)
        for vi in range(n_verts):
            local = inv_world @ Vector(frame_pos[vi])
            kb.data[vi].co = local
        key_blocks.append(kb)

    # Keyframe mutually exclusive shape-key weights.
    for fi, kb in enumerate(key_blocks):
        f = int(start_frame) + fi
        for other in key_blocks:
            other.value = 1.0 if other is kb else 0.0
            other.keyframe_insert(data_path="value", frame=f)

    # Scene frame range convenience
    scn.frame_start = min(scn.frame_start, int(start_frame))
    scn.frame_end = max(scn.frame_end, int(start_frame) + n_frames - 1)
    scn.frame_set(int(start_frame))
    return n_frames


def clear_ocs_result(cloth: bpy.types.Object) -> int:
    """Remove OCS shape keys from *cloth*. Returns number removed."""
    if cloth is None or cloth.type != "MESH":
        return 0
    mesh = cloth.data
    if mesh.shape_keys is None:
        return 0
    keys = [kb for kb in mesh.shape_keys.key_blocks if kb.name.startswith(SHAPE_KEY_PREFIX)]
    n = len(keys)
    for kb in reversed(keys):
        cloth.shape_key_remove(kb)
    return n
