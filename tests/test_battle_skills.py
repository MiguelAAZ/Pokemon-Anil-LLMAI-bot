from __future__ import annotations

import json
import socket
import threading
from typing import Any

from anil_bot.bridge_client import BridgeClient
from anil_bot.skills.battle import BattleSkills


class FakeBattleServer:
    """Loopback TCP server simulating battle menus (command_menu, fight_menu, party_menu)."""

    def __init__(self, wild: bool = True) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self.lock = threading.Lock()

        self.wild = wild
        self.mode = "battle"
        self.phase = "command_menu"
        self.cursor_index = 0
        self.party_cursor = 0
        self.last_used_move: int | None = None
        self.switched_to_slot: int | None = None
        self.ran_away = False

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
        battle = None
        if self.mode == "battle":
            battle = {
                "in_battle": True,
                "phase": self.phase,
                "scene": "Battle::Scene",
                "wild": self.wild,
                "trainer": not self.wild,
                "turn_count": 1,
                "active_idx": 0,
                "can_cancel": self.phase != "command_menu",
                "cursor_index": self.cursor_index,
                "player_active": [
                    {
                        "index": 0,
                        "name": "Squirtle",
                        "species": "SQUIRTLE",
                        "level": 12,
                        "hp": 34,
                        "total_hp": 34,
                        "hp_pct": 100.0,
                        "types": ["WATER"],
                        "status": "NONE",
                        "fainted": False,
                        "stages": {},
                        "ability": "TORRENT",
                        "item": "",
                        "moves": [
                            {"slot": 0, "id": "TACKLE", "name": "Placaje", "type": "NORMAL", "category": "physical", "power": 40, "accuracy": 100, "pp": 35, "total_pp": 35},
                            {"slot": 1, "id": "TAILWHIP", "name": "Látigo", "type": "NORMAL", "category": "status", "power": 0, "accuracy": 100, "pp": 30, "total_pp": 30},
                            {"slot": 2, "id": "WATERGUN", "name": "Pistola Agua", "type": "WATER", "category": "special", "power": 40, "accuracy": 100, "pp": 25, "total_pp": 25},
                            {"slot": 3, "id": "BITE", "name": "Mordisco", "type": "DARK", "category": "physical", "power": 60, "accuracy": 100, "pp": 0, "total_pp": 25},
                        ],
                    }
                ],
                "opponent_active": [
                    {
                        "index": 1,
                        "name": "Geodude",
                        "species": "GEODUDE",
                        "level": 11,
                        "hp": 30,
                        "total_hp": 30,
                        "hp_pct": 100.0,
                        "types": ["ROCK", "GROUND"],
                        "status": "NONE",
                        "fainted": False,
                        "stages": {},
                        "ability": "ROCKHEAD",
                        "item": "",
                    }
                ],
            }
        return {
            "bridge_version": "0.2.0",
            "frame": 500,
            "scene": "Battle::Scene" if self.mode == "battle" else "Scene_Map",
            "mode": self.mode,
            "player": {
                "map_id": 5,
                "map_name": "Mt. Moon",
                "x": 4,
                "y": 4,
                "direction": 2,
                "dir_name": "down",
                "moving": False,
                "money": 2000,
                "badges": 1,
                "level_cap": 20,
                "in_event": False,
            },
            "party": [],
            "bag": [{"id": "POTION", "name": "Poción", "pocket": 2, "quantity": 5}],
            "dialogue": {"active": False, "text": None, "choices": None, "recent": []},
            "nearby_events": [],
            "battle": battle,
        }

    def _handle_button(self, button: str) -> None:
        if self.phase in ("command_menu", "fight_menu"):
            if button == "LEFT" and (self.cursor_index & 1) == 1:
                self.cursor_index -= 1
            elif button == "RIGHT" and (self.cursor_index & 1) == 0:
                self.cursor_index += 1
            elif button == "UP" and (self.cursor_index & 2) == 2:
                self.cursor_index -= 2
            elif button == "DOWN" and (self.cursor_index & 2) == 0:
                self.cursor_index += 2
            elif button in ("USE", "C"):
                if self.phase == "command_menu":
                    if self.cursor_index == 0:
                        self.phase = "fight_menu"
                        self.cursor_index = 0
                    elif self.cursor_index == 2:
                        self.phase = "party_menu"
                        self.party_cursor = 0
                    elif self.cursor_index == 3 and self.wild:
                        self.ran_away = True
                        self.mode = "overworld"
                        self.phase = "idle"
                elif self.phase == "fight_menu":
                    self.last_used_move = self.cursor_index
                    self.phase = "animating"
            elif button in ("BACK", "B") and self.phase == "fight_menu":
                self.phase = "command_menu"
                self.cursor_index = 0
        elif self.phase == "party_menu":
            if button == "RIGHT":
                self.party_cursor += 1
            elif button == "LEFT":
                self.party_cursor = max(0, self.party_cursor - 1)
            elif button == "DOWN":
                self.party_cursor += 2
            elif button == "UP":
                self.party_cursor = max(0, self.party_cursor - 2)
            elif button in ("USE", "C"):
                self.switched_to_slot = self.party_cursor
                self.phase = "animating"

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
            return {"id": req_id, "ok": True, "data": {"pong": True, "version": "0.2.0"}}
        if cmd == "get_state":
            return {"id": req_id, "ok": True, "data": self._state_payload()}
        if cmd == "press_button":
            self._handle_button(str(req.get("button")))
            return {"id": req_id, "ok": True, "data": {"queued": req.get("button")}}
        return {"id": req_id, "ok": False, "error": f"Unsupported in test: {cmd}"}


def test_battle_status_and_use_move() -> None:
    srv = FakeBattleServer(wild=True)
    srv.start()
    client = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(client, poll_interval=0.005)
    try:
        st = skills.battle_status()
        assert st.success is True
        water_gun = st.state.battle.player_active[0].moves[2]
        assert water_gun.stab is True
        assert water_gun.effectiveness == 4.0

        # Slot 3 has 0 PP
        no_pp = skills.battle_use_move(3)
        assert no_pp.success is False
        assert no_pp.reason == "move_no_pp"

        # Reset back to command_menu and use slot 2 (Pistola Agua)
        srv.phase = "command_menu"
        srv.cursor_index = 0
        res = skills.battle_use_move(2)
        assert res.success is True
        assert res.reason == "move_selected"
        assert srv.last_used_move == 2
    finally:
        client.close()
        srv.stop()


def test_battle_run_and_trainer_restriction() -> None:
    srv = FakeBattleServer(wild=False)
    srv.start()
    client = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(client, poll_interval=0.005)
    try:
        denied = skills.battle_run()
        assert denied.success is False
        assert denied.reason == "cannot_run_from_trainer_battle"

        srv.wild = True
        ok = skills.battle_run()
        assert ok.success is True
        assert srv.ran_away is True
    finally:
        client.close()
        srv.stop()


def test_battle_switch_party_slot() -> None:
    srv = FakeBattleServer(wild=False)
    srv.start()
    client = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(client, poll_interval=0.005)
    try:
        res = skills.battle_switch(2)
        assert res.success is True
        assert srv.switched_to_slot == 2
    finally:
        client.close()
        srv.stop()


def test_wait_for_battle_menu_advances_animating_text() -> None:
    srv = FakeBattleServer(wild=True)
    srv.phase = "animating"
    anim_counter = {"uses": 0}
    orig_handle = srv._handle_button

    def handle_anim(button: str) -> None:
        if srv.phase == "animating" and button in ("USE", "C"):
            anim_counter["uses"] += 1
            if anim_counter["uses"] >= 2:
                srv.phase = "command_menu"
            return
        orig_handle(button)

    srv._handle_button = handle_anim  # type: ignore[method-assign]
    srv.start()
    client = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(client, poll_interval=0.005)
    try:
        st = skills.wait_for_battle_menu(timeout=2.0)
        assert st.mode == "battle"
        assert st.battle is not None
        assert st.battle.phase == "command_menu"
        assert anim_counter["uses"] >= 2
    finally:
        client.close()
        srv.stop()
