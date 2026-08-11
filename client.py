"""TCP client for ogc-server (JSON length-prefixed protocol)."""

from __future__ import annotations

import json
import socket
import struct
from typing import Any

PROTOCOL_VERSION = "0.1.0"
HEADER_STRUCT = struct.Struct("!I")
MAX_MESSAGE_BYTES = 256 * 1024 * 1024
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9090


class OCSClientError(Exception):
    """Transport or protocol error talking to ogc-server."""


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
            raise OCSClientError(f"request too large: {len(payload)} bytes")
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
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"vertices": vertices, "faces": faces}
        if animation is not None:
            kwargs["animation"] = animation
        return self.request("load_body", **kwargs)

    def load_cloth(self, vertices: list[list[float]], faces: list[int]) -> dict[str, Any]:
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
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"include_faces": include_faces}
        if start_frame is not None:
            kwargs["start_frame"] = int(start_frame)
        if end_frame is not None:
            kwargs["end_frame"] = int(end_frame)
        return self.request("get_result", **kwargs)

    def reset(self) -> dict[str, Any]:
        return self.request("reset")

    def status(self) -> dict[str, Any]:
        return self.request("status")
