from __future__ import annotations

import json
import socket
import threading
from pathlib import Path
from typing import Any

from anil_bot.agent.memory import AgentMemory
from anil_bot.agent.tools import AgentToolbox
from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.models import EventSummary
from anil_bot.pathfinding import BIT_DOWN, BIT_LEFT, BIT_RIGHT, BIT_UP
from anil_bot.skills.basic import BasicSkills

ALL_DIRS = BIT_UP | BIT_DOWN | BIT_LEFT | BIT_RIGHT


class FakeLongCorridorServer:
    """Loopback server with a 30x7 map corridor, an unwanted School warp, and multi-map transitions."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self.lock = threading.Lock()

        self.map_id = 4
        self.map_name = "Ciudad Verde"
        self.x = 2
        self.y = 3
        self.direction = 6
        self.mode = "overworld"
        # Trap School warp right on the direct path (10, 3), and Center door at (28, 2)
        self.school_entered = False
        self.warps_by_map: dict[int, list[dict[str, Any]]] = {
            4: [
                {
                    "id": 45,
                    "name": "Escuela",
                    "x": 10,
                    "y": 3,
                    "direction": 8,
                    "trigger": 1,
                    "through": False,
                    "is_warp": True,
                    "target_map_id": 32,
                },
                {
                    "id": 44,
                    "name": "CentroPokemon",
                    "x": 28,
                    "y": 2,
                    "direction": 8,
                    "trigger": 1,
                    "through": False,
                    "is_warp": True,
                    "target_map_id": 31,
                },
            ],
            31: [
                {
                    "id": 2,
                    "name": "SalidaCP",
                    "x": 5,
                    "y": 5,
                    "direction": 2,
                    "trigger": 1,
                    "through": False,
                    "is_warp": True,
                    "target_map_id": 4,
                }
            ],
        }

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)

    def _state_payload(self) -> dict[str, Any]:
        return {
            "bridge_version": "0.4.0",
            "frame": 200,
            "scene": "Scene_Map",
            "mode": self.mode,
            "player": {
                "map_id": self.map_id,
                "map_name": self.map_name,
                "x": self.x,
                "y": self.y,
                "direction": self.direction,
                "dir_name": {2: "down", 4: "left", 6: "right", 8: "up"}[self.direction],
                "moving": False,
                "money": 1000,
                "badges": 0,
                "level_cap": 15,
                "in_event": False,
            },
            "party": [],
            "bag": [],
            "dialogue": {"active": False, "text": None, "choices": None, "recent": []},
            "nearby_events": self.warps_by_map.get(self.map_id, []),
            "battle": None,
        }

    def _grid_payload(self, radius: int) -> dict[str, Any]:
        w, h = 32, 7
        ox = max(0, self.x - radius)
        oy = max(0, self.y - radius)
        ex = min(w - 1, self.x + radius)
        ey = min(h - 1, self.y + radius)
        gw = ex - ox + 1
        gh = ey - oy + 1
        passable: list[list[int]] = []
        terrain: list[list[str | None]] = []
        for ty in range(oy, ey + 1):
            row_m: list[int] = []
            row_t: list[str | None] = []
            for tx in range(ox, ex + 1):
                mask = ALL_DIRS
                if tx == 0:
                    mask &= ~BIT_LEFT
                if tx == w - 1:
                    mask &= ~BIT_RIGHT
                if ty == 0:
                    mask &= ~BIT_UP
                if ty == h - 1:
                    mask &= ~BIT_DOWN
                row_m.append(mask)
                row_t.append(None)
            passable.append(row_m)
            terrain.append(row_t)

        evs = [
            ev
            for ev in self.warps_by_map.get(self.map_id, [])
            if ox <= ev["x"] <= ex and oy <= ev["y"] <= ey
        ]
        return {
            "map_id": self.map_id,
            "map_name": self.map_name,
            "width": w,
            "height": h,
            "origin_x": ox,
            "origin_y": oy,
            "grid_w": gw,
            "grid_h": gh,
            "player_x": self.x,
            "player_y": self.y,
            "passable": passable,
            "terrain": terrain,
            "events": evs,
        }

    def _handle_button(self, btn: str) -> None:
        deltas = {"UP": (0, -1, 8), "DOWN": (0, 1, 2), "LEFT": (-1, 0, 4), "RIGHT": (1, 0, 6)}
        if btn in deltas:
            dx, dy, d = deltas[btn]
            self.direction = d
            nx, ny = self.x + dx, self.y + dy
            if 0 <= nx < 32 and 0 <= ny < 7:
                self.x, self.y = nx, ny
                for ev in self.warps_by_map.get(self.map_id, []):
                    if ev["x"] == self.x and ev["y"] == self.y and ev["is_warp"]:
                        if ev["target_map_id"] == 32:
                            self.school_entered = True
                            self.map_id = 32
                            self.map_name = "Escuela"
                            self.x, self.y = 3, 3
                        elif ev["target_map_id"] == 31:
                            self.map_id = 31
                            self.map_name = "Centro Pokémon"
                            self.x, self.y = 5, 4
                        elif ev["target_map_id"] == 4:
                            self.map_id = 4
                            self.map_name = "Ciudad Verde"
                            self.x, self.y = 28, 3

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _addr = self.sock.accept()
            except OSError:
                break
            with conn:
                buf = ""
                while not self._stop.is_set():
                    try:
                        chunk = conn.recv(4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    buf += chunk.decode("utf-8")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        if not line.strip():
                            continue
                        req = json.loads(line)
                        cmd = req.get("cmd")
                        with self.lock:
                            if cmd == "ping":
                                resp = {"id": req["id"], "ok": True, "data": {"pong": True}}
                            elif cmd == "get_state":
                                resp = {"id": req["id"], "ok": True, "data": self._state_payload()}
                            elif cmd == "get_map_grid":
                                resp = {"id": req["id"], "ok": True, "data": self._grid_payload(int(req.get("radius", 15)))}
                            elif cmd == "press_button":
                                self._handle_button(req["button"])
                                resp = {"id": req["id"], "ok": True, "data": {"pressed": req["button"]}}
                            else:
                                resp = {"id": req["id"], "ok": True, "data": {}}
                        conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))


def test_world_graph_route_search_and_strict_route_numbers(tmp_path: Path) -> None:
    mem = AgentMemory(
        visited_warps={
            "5:8": "Ciudad Verde (#4)",
            "4:66": "Ruta 22 (#5)",
            "4:44": "Centro Pokémon (#31)",
        }
    )
    state_file = tmp_path / "agent_state.json"
    mem.save(state_file)
    loaded = AgentMemory.load(state_file)

    assert "5" in loaded.world_graph
    assert "4" in loaded.world_graph
    assert "31" in loaded.world_graph

    # Route 2 must NOT falsely match Ruta 22
    assert loaded.find_route(4, "Ruta 2") is None
    r22 = loaded.find_route(4, "Ruta 22")
    assert r22 is not None and r22["target_map_id"] == 5

    # Multi-hop BFS from Ruta 22 (#5) -> Ciudad Verde (#4) -> Centro Pokémon (#31)
    route_cp = loaded.find_route(5, "Centro Pokemon")
    assert route_cp is not None
    assert route_cp["kind"] == "map_route"
    assert [h["to_map"] for h in route_cp["hops"]] == [4, 31]

    # Blocked warp must be excluded from BFS
    loaded.record_warp_blocked(4, 44, "Cerrado temporalmente", map_name="Ciudad Verde")
    assert loaded.find_route(5, "Centro Pokémon") is None

    # Landmark match on same map
    loaded.record_landmark(4, "Ciudad Verde", "Paso Norte", 25, 0, kind="sign")
    lm_route = loaded.find_route(4, "Paso Norte")
    assert lm_route is not None
    assert lm_route["kind"] == "landmark"
    assert (lm_route["x"], lm_route["y"]) == (25, 0)


def test_world_graph_border_transition_recording() -> None:
    mem = AgentMemory()
    mem.observe_map_events(
        4,
        "Ciudad Verde",
        [
            EventSummary(id=66, name="SalidaOeste", x=0, y=30, is_warp=True, target_map_id=5),
        ],
    )
    mem.record_border_transition(4, "Ciudad Verde", 1, 30, 5, "Ruta 22")
    warp_entry = mem.world_graph["4"]["warps"]["66"]
    assert warp_entry["to_map"] == 5
    assert warp_entry["to_name"] == "Ruta 22"

    # Border transition far from known warp events creates synthetic border edge
    mem.record_border_transition(4, "Ciudad Verde", 20, 0, 2, "Ruta 2")
    route = mem.find_route(4, "Ruta 2")
    assert route is not None
    assert route["hops"][0]["to_map"] == 2
    assert route["hops"][0]["x"] == 20


def test_walk_towards_long_distance_avoids_trap_warp() -> None:
    srv = FakeLongCorridorServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    skills = BasicSkills(bridge, poll_interval=0.002)
    try:
        # Target is at x=28 (beyond radius=8 local window) and warp id=45 ("Escuela") sits directly at (10, 3)
        res = skills.walk_towards(28, 3, max_steps=60, radius=8, avoid_warps=True)
        assert res.success is True
        assert res.reason == "arrived"
        assert srv.school_entered is False
        assert (srv.x, srv.y) == (28, 3)
    finally:
        bridge.close()
        srv.stop()


def test_navigate_to_place_multi_hop_with_world_graph() -> None:
    srv = FakeLongCorridorServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    memory = AgentMemory()
    # Pre-seed world_graph as if player previously discovered Centro Pokémon warp at (28, 2)
    memory.observe_map_events(
        4,
        "Ciudad Verde",
        [
            EventSummary(id=44, name="CentroPokemon", x=28, y=2, is_warp=True, target_map_id=31),
        ],
    )
    memory.record_warp(4, 44, 31, "Centro Pokémon", x=28, y=2, event_name="CentroPokemon", from_map_name="Ciudad Verde")
    toolbox = AgentToolbox(
        client=bridge,
        memory=memory,
        guide_search=GuideSearch(pages=[]),
        poll_interval=0.002,
    )
    try:
        # From (2, 3) to Centro Pokémon door at (28, 2), avoiding Escuela warp at (10, 3)
        out = toolbox.execute("navigate_to_place", {"target": "Centro Pokémon", "max_steps": 60})
        assert out["success"] is True
        assert out["reason"] == "map_changed"
        assert out["arrived_at_target"] is True
        assert srv.map_id == 31
        assert srv.school_entered is False
    finally:
        bridge.close()
        srv.stop()
