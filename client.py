"""TCP client for ogc-server (JSON length-prefixed protocol + binary arrays)."""

from __future__ import annotations

import array
import base64
import json
import socket
import struct
from typing import Any, Sequence

PROTOCOL_VERSION = "0.1.1"
HEADER_STRUCT = struct.Struct("!I")
# Match ogc-server: large body animations need hundreds of MiB.
MAX_MESSAGE_BYTES = 2 * 1024 * 1024 * 1024
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9090

ENC_F32 = "f32le_b64"
ENC_I32 = "i32le_b64"
_V3 = struct.Struct("<3f")


class OCSClientError(Exception):
    """Transport or protocol error talking to ogc-server."""


def _encode_f32_verts(vertices: Sequence[Sequence[float]]) -> dict[str, Any]:
    """vertices: [V][3] → encoded blob."""
    v_count = len(vertices)
    buf = bytearray(v_count * 12)
    off = 0
    for vert in vertices:
        _V3.pack_into(buf, off, float(vert[0]), float(vert[1]), float(vert[2]))
        off += 12
    return {
        "encoding": ENC_F32,
        "shape": [v_count, 3],
        "data": base64.b64encode(buf).decode("ascii"),
    }


def _encode_f32_animation(animation: Sequence[Sequence[Sequence[float]]]) -> dict[str, Any]:
    """animation: [F][V][3] → encoded blob."""
    f_count = len(animation)
    if f_count == 0:
        return {"encoding": ENC_F32, "shape": [0, 0, 3], "data": ""}
    v_count = len(animation[0])
    buf = bytearray(f_count * v_count * 12)
    off = 0
    for frame in animation:
        if len(frame) != v_count:
            raise OCSClientError("animation frame vertex count mismatch")
        for vert in frame:
            _V3.pack_into(buf, off, float(vert[0]), float(vert[1]), float(vert[2]))
            off += 12
    return {
        "encoding": ENC_F32,
        "shape": [f_count, v_count, 3],
        "data": base64.b64encode(buf).decode("ascii"),
    }


def encode_f32_buffer(packed: bytes, shape: tuple[int, ...]) -> dict[str, Any]:
    """Wrap an already-packed little-endian float32 buffer."""
    return {
        "encoding": ENC_F32,
        "shape": list(shape),
        "data": base64.b64encode(packed).decode("ascii"),
    }


def _encode_i32(indices: Sequence[int]) -> dict[str, Any]:
    a = array.array("i", (int(x) for x in indices))
    # Ensure little-endian wire format on all hosts.
    if a.itemsize != 4:
        raise OCSClientError(f"unexpected array('i') itemsize {a.itemsize}")
    raw = a.tobytes()
    if sys_byteorder_is_big():
        raw = _swap_i32_endian(raw)
    return {
        "encoding": ENC_I32,
        "shape": [len(a)],
        "data": base64.b64encode(raw).decode("ascii"),
    }


def sys_byteorder_is_big() -> bool:
    import sys

    return sys.byteorder == "big"


def _swap_i32_endian(raw: bytes) -> bytes:
    a = array.array("i")
    a.frombytes(raw)
    a.byteswap()
    return a.tobytes()


def _decode_f32_blob(obj: Any) -> list:
    """Decode frames blob to nested list [F][V][3]."""
    if not isinstance(obj, dict) or "encoding" not in obj:
        return obj  # already nested lists
    enc = obj["encoding"]
    if enc != ENC_F32:
        raise OCSClientError(f"unsupported frames encoding: {enc}")
    shape = [int(x) for x in obj.get("shape") or []]
    raw = base64.b64decode(obj["data"])
    a = array.array("f")
    a.frombytes(raw)
    if sys_byteorder_is_big():
        a.byteswap()
    vals = a.tolist()
    n = len(vals)
    if not shape:
        return vals
    if len(shape) == 3:
        f_count, v_count, c = shape
        if c != 3 or f_count * v_count * c != n:
            raise OCSClientError(f"bad frames shape {shape} for {n} floats")
        out: list = []
        idx = 0
        for _ in range(f_count):
            frame = []
            for _ in range(v_count):
                frame.append([vals[idx], vals[idx + 1], vals[idx + 2]])
                idx += 3
            out.append(frame)
        return out
    if len(shape) == 2:
        v_count, c = shape
        out = []
        idx = 0
        for _ in range(v_count):
            out.append([vals[idx], vals[idx + 1], vals[idx + 2]])
            idx += 3
        return out
    return vals


class OCSClient:
    """Blocking client for one TCP session."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, *, timeout: float = 600.0) -> None:
        self.host = host
        self.port = int(port)
        self.timeout = float(timeout)
        self._sock: socket.socket | None = None

    def connect(self) -> None:
        self.close()
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(self.timeout)
        self._sock = sock

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def __enter__(self) -> OCSClient:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---- wire ----

    def _send(self, obj: dict[str, Any]) -> None:
        if self._sock is None:
            raise OCSClientError("not connected")
        payload = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(payload) > MAX_MESSAGE_BYTES:
            raise OCSClientError(
                f"request too large: {len(payload)} bytes "
                f"(limit {MAX_MESSAGE_BYTES}). Reduce frames or mesh density."
            )
        self._sock.sendall(HEADER_STRUCT.pack(len(payload)) + payload)

    def _recv_exact(self, n: int) -> bytes:
        assert self._sock is not None
        chunks: list[bytes] = []
        remaining = n
        while remaining > 0:
            chunk = self._sock.recv(min(remaining, 65536))
            if not chunk:
                raise OCSClientError("connection closed by server")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _recv(self) -> dict[str, Any]:
        header = self._recv_exact(HEADER_STRUCT.size)
        (length,) = HEADER_STRUCT.unpack(header)
        if length <= 0 or length > MAX_MESSAGE_BYTES:
            raise OCSClientError(f"invalid message length: {length}")
        raw = self._recv_exact(length)
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OCSClientError(f"invalid JSON from server: {exc}") from exc
        if not isinstance(obj, dict):
            raise OCSClientError("server response root must be an object")
        return obj

    def request(self, cmd: str, **kwargs: Any) -> dict[str, Any]:
        payload = {"cmd": cmd, **kwargs}
        self._send(payload)
        resp = self._recv()
        if not resp.get("ok"):
            raise OCSClientError(resp.get("error") or f"command {cmd} failed")
        return resp.get("result") or {}

    # ---- commands ----

    def ping(self) -> dict[str, Any]:
        return self.request("ping")

    def load_body(
        self,
        vertices: list[list[float]],
        faces: list[int],
        animation: list[list[list[float]]] | None = None,
        *,
        binary: bool = True,
        animation_packed: bytes | None = None,
        animation_shape: tuple[int, int, int] | None = None,
    ) -> dict[str, Any]:
        if binary:
            kwargs: dict[str, Any] = {
                "vertices": _encode_f32_verts(vertices),
                "faces": _encode_i32(faces),
            }
            if animation_packed is not None and animation_shape is not None:
                kwargs["animation"] = encode_f32_buffer(animation_packed, animation_shape)
            elif animation is not None:
                kwargs["animation"] = _encode_f32_animation(animation)
        else:
            kwargs = {"vertices": vertices, "faces": faces}
            if animation is not None:
                kwargs["animation"] = animation
        return self.request("load_body", **kwargs)

    def load_cloth(
        self,
        vertices: list[list[float]],
        faces: list[int],
        *,
        binary: bool = True,
    ) -> dict[str, Any]:
        if binary:
            return self.request(
                "load_cloth",
                vertices=_encode_f32_verts(vertices),
                faces=_encode_i32(faces),
            )
        return self.request("load_cloth", vertices=vertices, faces=faces)

    def set_params(self, params: dict[str, Any]) -> dict[str, Any]:
        return self.request("set_params", params=params)

    def run(self, *, num_frames: int | None = None) -> dict[str, Any]:
        kwargs: dict[str, Any] = {}
        if num_frames is not None:
            kwargs["num_frames"] = int(num_frames)
        return self.request("run", **kwargs)

    def get_result(
        self,
        *,
        include_faces: bool = False,
        start_frame: int | None = None,
        end_frame: int | None = None,
        binary: bool = True,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "include_faces": include_faces,
            "encoding": "f32le_b64" if binary else "json",
        }
        if start_frame is not None:
            kwargs["start_frame"] = int(start_frame)
        if end_frame is not None:
            kwargs["end_frame"] = int(end_frame)
        result = self.request("get_result", **kwargs)
        if "frames" in result:
            result["frames"] = _decode_f32_blob(result["frames"])
        return result

    def reset(self) -> dict[str, Any]:
        return self.request("reset")

    def status(self) -> dict[str, Any]:
        return self.request("status")
