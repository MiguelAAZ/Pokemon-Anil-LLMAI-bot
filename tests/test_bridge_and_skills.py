from __future__ import annotations

import json
import socket
import threading
from typing import Any

from anil_bot.bridge_client import BridgeClient
from anil_bot.pathfinding import BIT_DOWN, BIT_LEFT, BIT_RIGHT, BIT_UP
from anil_bot.skills.basic import BasicSkills

ALL_DIRS = BIT_UP | BIT_DOWN | BIT_LEFT | BIT_RIGHT


class FakeAnilGameServer:
    """Loopback TCP server emulating the AnilAIBridge Ruby plugin protocol."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self.lock = threading.Lock()

        self.map_id = 1
        self.map_name = "Pueblo Paleta"
        self.x = 1
        self.y = 1
        self.direction = 2
        self.mode = "overworld"
        self.dialogue_queue: list[str] = []
        self.active_choices: dict[str, Any] | None = None
        self.battle_trigger_tile: tuple[int, int] | None = None
        self.selected_choice_index: int | None = None
        self.choice_cursor = 0
        self.events = [
            {
                "id": 5,
                "name": "Mama",
                "x": 3,
                "y": 1,
                "direction": 4,
                "trigger": 0,
                "through": False,
                "is_warp": False,
                "target_map_id": None,
            }
        ]
        self.pressed_history: list[str] = []

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)

    def _dir_name(self) -> str:
        return {2: "down", 4: "left", 6: "right", 8: "up"}[self.direction]

    def _state_payload(self) -> dict[str, Any]:
        active_text = self.dialogue_queue[0] if self.mode in ("dialogue", "choice") and self.dialogue_queue else None
        return {
            "bridge_version": "0.1.0",
            "frame": 100,
            "scene": "Scene_Battle" if self.mode == "battle" else "Scene_Map",
            "mode": self.mode,
            "player": {
                "map_id": self.map_id,
                "map_name": self.map_name,
                "x": self.x,
                "y": self.y,
                "direction": self.direction,
                "dir_name": self._dir_name(),
                "moving": False,
                "money": 3000,
                "badges": 0,
                "level_cap": 15,
                "in_event": self.mode in ("dialogue", "choice"),
            },
            "party": [],
            "dialogue": {
                "active": self.mode in ("dialogue", "choice"),
                "text": active_text,
                "choices": self.active_choices if self.mode == "choice" else None,
                "recent": [],
            },
            "nearby_events": self.events,
            "battle": {"in_battle": True, "scene": "Scene_Battle"} if self.mode == "battle" else None,
        }

    def _grid_payload(self) -> dict[str, Any]:
        w, h = 6, 6
        passable = [[ALL_DIRS for _ in range(w)] for _ in range(h)]
        # Make borders impassable outwards
        for row in range(h):
            passable[row][0] &= ~BIT_LEFT
            passable[row][w - 1] &= ~BIT_RIGHT
        for col in range(w):
            passable[0][col] &= ~BIT_UP
            passable[h - 1][col] &= ~BIT_DOWN
        return {
            "map_id": self.map_id,
            "map_name": self.map_name,
            "width": w,
            "height": h,
            "origin_x": 0,
            "origin_y": 0,
            "grid_w": w,
            "grid_h": h,
            "player_x": self.x,
            "player_y": self.y,
            "passable": passable,
            "terrain": [[None for _ in range(w)] for _ in range(h)],
            "events": self.events,
        }

    def _handle_button(self, button: str, frames: int) -> None:
        self.pressed_history.append(button)
        if self.mode == "overworld":
            move_map = {
                "UP": (0, -1, 8),
                "DOWN": (0, 1, 2),
                "LEFT": (-1, 0, 4),
                "RIGHT": (1, 0, 6),
            }
            if button in move_map:
                dx, dy, new_dir = move_map[button]
                self.direction = new_dir
                if frames >= 4:
                    nx, ny = self.x + dx, self.y + dy
                    occupied = any(ev["x"] == nx and ev["y"] == ny and not ev["through"] for ev in self.events)
                    if 0 <= nx < 6 and 0 <= ny < 6 and not occupied:
                        self.x, self.y = nx, ny
                        if self.battle_trigger_tile == (self.x, self.y):
                            self.mode = "battle"
            elif button in ("USE", "C"):
                dx, dy = {2: (0, 1), 4: (-1, 0), 6: (1, 0), 8: (0, -1)}[self.direction]
                fx, fy = self.x + dx, self.y + dy
                for ev in self.events:
                    if ev["x"] == fx and ev["y"] == fy:
                        self.mode = "dialogue"
                        self.dialogue_queue = ["Hola hijo!", "Cuida a tu Pokemon."]
                        break
        elif self.mode == "dialogue":
            if button in ("USE", "C"):
                if len(self.dialogue_queue) > 1:
                    self.dialogue_queue.pop(0)
                else:
                    if self.active_choices is not None:
                        self.mode = "choice"
                        self.choice_cursor = self.active_choices.get("default", 0)
                    else:
                        self.dialogue_queue.clear()
                        self.mode = "overworld"
        elif self.mode == "choice":
            if button == "DOWN" and self.active_choices:
                self.choice_cursor = min(len(self.active_choices["commands"]) - 1, self.choice_cursor + 1)
            elif button == "UP" and self.active_choices:
                self.choice_cursor = max(0, self.choice_cursor - 1)
            elif button in ("USE", "C"):
                self.selected_choice_index = self.choice_cursor
                self.active_choices = None
                self.dialogue_queue.clear()
                self.mode = "overworld"

    def _serve(self) -> None:
        self.sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(0.2)
                buf = b""
                while not self._stop.is_set():
                    try:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            if not line.strip():
                                continue
                            req = json.loads(line.decode("utf-8"))
                            with self.lock:
                                resp = self._dispatch(req)
                            conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
                    except TimeoutError:
                        continue
                    except OSError:
                        break

    def _dispatch(self, req: dict[str, Any]) -> dict[str, Any]:
        req_id = req.get("id")
        cmd = req.get("cmd")
        if cmd == "ping":
            return {"id": req_id, "ok": True, "data": {"pong": True, "version": "0.1.0"}}
        if cmd == "get_state":
            return {"id": req_id, "ok": True, "data": self._state_payload()}
        if cmd == "get_map_grid":
            return {"id": req_id, "ok": True, "data": self._grid_payload()}
        if cmd == "press_button":
            self._handle_button(str(req.get("button")), int(req.get("frames", 4)))
            return {"id": req_id, "ok": True, "data": {"queued": req.get("button")}}
        if cmd == "release_all":
            return {"id": req_id, "ok": True, "data": {"released": True}}
        return {"id": req_id, "ok": False, "error": f"Unknown cmd: {cmd}"}


def test_walk_to_and_interact_and_dialogue() -> None:
    srv = FakeAnilGameServer()
    srv.start()
    client = BridgeClient(port=srv.port, timeout=2.0)
    skills = BasicSkills(client, poll_interval=0.005)
    try:
        ping = client.ping()
        assert ping["pong"] is True

        # Walk to (4, 4) around NPC at (3, 1)
        walk_res = skills.walk_to(4, 4, max_steps=20)
        assert walk_res.success is True
        assert walk_res.reason == "arrived"
        assert walk_res.state is not None
        assert (walk_res.state.player.x, walk_res.state.player.y) == (4, 4)

        # Interact with NPC event_id=5 at (3, 1)
        inter_res = skills.interact_event(5, max_steps=20)
        assert inter_res.success is True
        assert inter_res.state is not None
        assert inter_res.state.mode == "dialogue"

        # Advance dialogue until finished
        dlg_res = skills.advance_dialogue(max_presses=10)
        assert dlg_res.success is True
        assert dlg_res.reason == "dialogue_finished"
        assert dlg_res.data["texts"] == ["Hola hijo!", "Cuida a tu Pokemon."]
        assert dlg_res.state is not None
        assert dlg_res.state.mode == "overworld"
    finally:
        client.close()
        srv.stop()


def test_walk_interrupted_by_battle() -> None:
    srv = FakeAnilGameServer()
    srv.battle_trigger_tile = (1, 2)
    srv.start()
    client = BridgeClient(port=srv.port, timeout=2.0)
    skills = BasicSkills(client, poll_interval=0.005)
    try:
        res = skills.walk_to(1, 4, max_steps=20)
        assert res.success is False
        assert res.reason == "interrupted_by_battle"
        assert res.state is not None
        assert res.state.mode == "battle"
    finally:
        client.close()
        srv.stop()


def test_dialogue_stops_on_choice_and_selects_option() -> None:
    srv = FakeAnilGameServer()
    srv.mode = "dialogue"
    srv.dialogue_queue = ["Elige tu inicial:"]
    srv.active_choices = {"commands": ["Bulbasaur", "Charmander", "Squirtle"], "default": 0, "cancel": 0}
    srv.start()
    client = BridgeClient(port=srv.port, timeout=2.0)
    skills = BasicSkills(client, poll_interval=0.005)
    try:
        dlg = skills.advance_dialogue(max_presses=10)
        assert dlg.success is True
        assert dlg.reason == "reached_choice"

        sel = skills.select_choice(2)
        assert sel.success is True
        assert sel.data["selected_label"] == "Squirtle"
        assert srv.selected_choice_index == 2
        assert sel.state is not None
        assert sel.state.mode == "overworld"
    finally:
        client.close()
        srv.stop()
