from __future__ import annotations

import json
import socket
import threading
from typing import Any

import httpx

from anil_bot.models import GameState, MapGrid


class BridgeError(RuntimeError):
    """Raised when communication with AnilAIBridge fails or returns an error."""


class BridgeClient:
    """Thread-safe JSON-Lines TCP client for the AnilAIBridge Ruby plugin."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 4567,
        timeout: float = 3.0,
    ) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._recv_buf = b""
        self._req_id = 0

    def close(self) -> None:
        with self._lock:
            self._close_unlocked()

    def _close_unlocked(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self._recv_buf = b""

    def _connect_unlocked(self) -> socket.socket:
        if self._sock is not None:
            return self._sock
        try:
            sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
            sock.settimeout(self.timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._sock = sock
            self._recv_buf = b""
            return sock
        except OSError as exc:
            raise BridgeError(
                f"Cannot connect to AnilAIBridge at {self.host}:{self.port} ({exc})"
            ) from exc

    def _read_line_unlocked(self, sock: socket.socket) -> bytes:
        while True:
            nl = self._recv_buf.find(b"\n")
            if nl != -1:
                line = self._recv_buf[:nl]
                self._recv_buf = self._recv_buf[nl + 1 :]
                return line
            chunk = sock.recv(65536)
            if not chunk:
                raise ConnectionResetError("Bridge closed the connection")
            self._recv_buf += chunk

    def _send_command(self, cmd: str, **params: Any) -> Any:
        with self._lock:
            last_err: Exception | None = None
            for attempt in range(2):
                try:
                    sock = self._connect_unlocked()
                    self._req_id += 1
                    req = {"id": self._req_id, "cmd": cmd, **params}
                    payload = (json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8")
                    sock.sendall(payload)
                    raw_line = self._read_line_unlocked(sock)
                    resp = json.loads(raw_line.decode("utf-8"))
                    if not resp.get("ok", False):
                        raise BridgeError(resp.get("error") or f"Bridge error on {cmd}")
                    return resp.get("data")
                except (OSError, json.JSONDecodeError) as exc:
                    last_err = exc
                    self._close_unlocked()
                    if attempt == 0:
                        continue
            raise BridgeError(f"Bridge command '{cmd}' failed: {last_err}") from last_err

    def ping(self) -> dict[str, Any]:
        return dict(self._send_command("ping"))

    def get_state(self) -> GameState:
        data = self._send_command("get_state")
        return GameState.model_validate(data)

    def get_map_grid(self, radius: int = 15) -> MapGrid:
        data = self._send_command("get_map_grid", radius=radius)
        return MapGrid.model_validate(data)

    def press_button(self, button: str, frames: int = 4) -> dict[str, Any]:
        return dict(self._send_command("press_button", button=button, frames=frames))

    def hold_buttons(self, buttons: list[str], frames: int = 4) -> dict[str, Any]:
        return dict(self._send_command("hold_buttons", buttons=buttons, frames=frames))

    def release_all(self) -> dict[str, Any]:
        return dict(self._send_command("release_all"))


class HttpBridgeClient:
    """BridgeClient-compatible proxy talking to the local FastAPI server hub."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        timeout: float = 5.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(base_url=self.base_url, timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            resp = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise BridgeError(f"HTTP hub request {method} {path} failed: {exc}") from exc

        if resp.status_code >= 400:
            detail = resp.text
            try:
                body = resp.json()
                if isinstance(body, dict) and "detail" in body:
                    detail = str(body["detail"])
            except ValueError:
                pass
            raise BridgeError(f"HTTP hub error {resp.status_code} on {path}: {detail}")

        try:
            return resp.json()
        except ValueError as exc:
            raise BridgeError(f"Invalid JSON response from {path}") from exc

    def ping(self) -> dict[str, Any]:
        data = self._request("GET", "/health")
        if not data.get("ok"):
            raise BridgeError(data.get("error") or "Bridge disconnected at server hub")
        return dict(data.get("bridge") or {"pong": True})

    def get_state(self) -> GameState:
        return GameState.model_validate(self._request("GET", "/state"))

    def get_map_grid(self, radius: int = 15) -> MapGrid:
        return MapGrid.model_validate(self._request("GET", "/map-grid", params={"radius": radius}))

    def press_button(self, button: str, frames: int = 4) -> dict[str, Any]:
        return dict(
            self._request("POST", "/bridge/press", json={"button": button, "frames": frames})
        )

    def hold_buttons(self, buttons: list[str], frames: int = 4) -> dict[str, Any]:
        return dict(
            self._request("POST", "/bridge/hold", json={"buttons": buttons, "frames": frames})
        )

    def release_all(self) -> dict[str, Any]:
        return dict(self._request("POST", "/bridge/release"))
