from __future__ import annotations

import json
import socket
import threading
from typing import Any

from anil_bot.bridge_client import BridgeClient
from anil_bot.skills.battle import BattleSkills


class FakeCatchBattleServer:
    """Loopback server simulating battle command_menu, bag pockets, item confirmation, and party selection."""

    def __init__(self, wild: bool = True, start_pocket: int = 1, multi_party: bool = False) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self.lock = threading.Lock()

        self.wild = wild
        self.multi_party = multi_party
        self.mode = "battle"
        self.phase = "command_menu"
        self.cursor_index = 0
        self.bag_pocket = start_pocket
        self.bag_cursor = 0
        self.party_cursor = 0
        self.choice_cursor = 0
        self.thrown_ball: str | None = None
        self.used_item: tuple[str, int] | None = None

        self.pockets: dict[int, list[dict[str, Any]]] = {
            1: [{"index": 0, "id": "REPEL", "name": "Repelente", "quantity": 2}],
            2: [
                {"index": 0, "id": "ANTIDOTE", "name": "Antídoto", "quantity": 1},
                {"index": 1, "id": "POTION", "name": "Poción", "quantity": 3},
            ],
            3: [
                {"index": 0, "id": "MASTERBALL", "name": "Master Ball", "quantity": 1},
                {"index": 1, "id": "GREATBALL", "name": "Super Ball", "quantity": 2},
                {"index": 2, "id": "POKEBALL", "name": "Poké Ball", "quantity": 5},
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

    def _flat_bag(self) -> list[dict[str, Any]]:
        out = []
        for p in (3, 2, 1):
            for itm in self.pockets[p]:
                out.append({"id": itm["id"], "name": itm["name"], "pocket": p, "quantity": itm["quantity"]})
        return out

    def _state_payload(self) -> dict[str, Any]:
        battle = None
        bag_menu = None
        dialogue = {"active": False, "text": None, "choices": None, "recent": []}

        if self.mode == "battle":
            battle = {
                "in_battle": True,
                "phase": self.phase,
                "scene": "Battle::Scene",
                "wild": self.wild,
                "trainer": not self.wild,
                "turn_count": 2,
                "active_idx": 0,
                "can_cancel": self.phase != "command_menu",
                "cursor_index": self.cursor_index,
                "player_active": [
                    {
                        "index": 0,
                        "name": "gato",
                        "species": "SPRIGATITO",
                        "level": 6,
                        "hp": 12,
                        "total_hp": 26,
                        "hp_pct": 46.2,
                        "types": ["GRASS"],
                        "status": "NONE",
                        "fainted": False,
                        "stages": {},
                        "ability": "OVERGROW",
                        "item": "",
                        "moves": [
                            {"slot": 0, "id": "SCRATCH", "name": "Arañazo", "type": "NORMAL", "category": "physical", "power": 40, "accuracy": 100, "pp": 35, "total_pp": 35},
                        ],
                    }
                ],
                "opponent_active": [
                    {
                        "index": 1,
                        "name": "Nidoran♀",
                        "species": "NIDORANfE",
                        "level": 4,
                        "hp": 5,
                        "total_hp": 20,
                        "hp_pct": 25.0,
                        "types": ["POISON"],
                        "status": "NONE",
                        "fainted": False,
                        "stages": {},
                        "ability": "POISONPOINT",
                        "item": "",
                    }
                ],
            }

        if self.mode == "battle" and self.phase == "bag_menu":
            cur_items = self.pockets.get(self.bag_pocket, [])
            cur_item_id = cur_items[self.bag_cursor]["id"] if self.bag_cursor < len(cur_items) else None
            bag_menu = {
                "pocket": self.bag_pocket,
                "pocket_name": {1: "Objetos", 2: "Medicinas", 3: "Poké Balls"}.get(self.bag_pocket, "Otros"),
                "cursor_index": self.bag_cursor,
                "current_item": cur_item_id,
                "ball_pocket": 3,
                "items": cur_items,
            }
        elif self.mode == "choice":
            dialogue = {
                "active": True,
                "text": "Has seleccionado el objeto.",
                "choices": {"commands": ["Usar", "Cancelar"], "default": self.choice_cursor, "cancel": 2},
                "recent": [],
            }

        return {
            "bridge_version": "0.4.0",
            "frame": 600,
            "scene": "Battle::Scene" if self.mode == "battle" else "PokemonBag_Scene",
            "mode": self.mode,
            "player": {
                "map_id": 5,
                "map_name": "Ruta 22",
                "x": 20,
                "y": 15,
                "direction": 2,
                "dir_name": "down",
                "moving": False,
                "money": 1500,
                "badges": 0,
                "level_cap": 15,
                "in_event": False,
            },
            "party": [
                {"slot": 0, "name": "gato", "species": "SPRIGATITO", "level": 6, "hp": 12, "total_hp": 26, "status": "NONE", "fainted": False, "moves": []}
            ],
            "bag": self._flat_bag(),
            "dialogue": dialogue,
            "nearby_events": [],
            "battle": battle,
            "bag_menu": bag_menu,
        }

    def _handle_button(self, button: str) -> None:
        if self.mode == "choice":
            if button == "DOWN":
                self.choice_cursor = min(1, self.choice_cursor + 1)
            elif button == "UP":
                self.choice_cursor = max(0, self.choice_cursor - 1)
            elif button in ("USE", "C"):
                cur_items = self.pockets.get(self.bag_pocket, [])
                chosen = cur_items[self.bag_cursor]["id"] if self.bag_cursor < len(cur_items) else ""
                self.mode = "battle"
                if self.choice_cursor == 0:
                    if self.bag_pocket == 3:
                        self.thrown_ball = chosen
                        self.phase = "animating"
                    elif self.multi_party:
                        self.phase = "party_menu"
                        self.party_cursor = 0
                    else:
                        self.used_item = (chosen, 0)
                        self.phase = "animating"
                else:
                    self.phase = "bag_menu"
            elif button in ("BACK", "B"):
                self.mode = "battle"
                self.phase = "bag_menu"
            return

        if self.phase == "command_menu":
            if button == "RIGHT" and (self.cursor_index & 1) == 0:
                self.cursor_index += 1
            elif button == "LEFT" and (self.cursor_index & 1) == 1:
                self.cursor_index -= 1
            elif button == "DOWN" and (self.cursor_index & 2) == 0:
                self.cursor_index += 2
            elif button == "UP" and (self.cursor_index & 2) == 2:
                self.cursor_index -= 2
            elif button in ("USE", "C") and self.cursor_index == 1:
                self.phase = "bag_menu"
                self.bag_cursor = 0
            return

        if self.phase == "bag_menu":
            order = [1, 2, 3]
            if button == "RIGHT":
                self.bag_pocket = order[(order.index(self.bag_pocket) + 1) % len(order)]
                self.bag_cursor = 0
            elif button == "LEFT":
                self.bag_pocket = order[(order.index(self.bag_pocket) - 1) % len(order)]
                self.bag_cursor = 0
            elif button == "DOWN":
                max_i = len(self.pockets.get(self.bag_pocket, []))
                self.bag_cursor = min(max_i, self.bag_cursor + 1)
            elif button == "UP":
                self.bag_cursor = max(0, self.bag_cursor - 1)
            elif button in ("USE", "C"):
                self.mode = "choice"
                self.choice_cursor = 0
            elif button in ("BACK", "B"):
                self.phase = "command_menu"
                self.cursor_index = 1
            return

        if self.phase == "party_menu":
            if button == "RIGHT":
                self.party_cursor = min(5, self.party_cursor + 1)
            elif button == "LEFT":
                self.party_cursor = max(0, self.party_cursor - 1)
            elif button == "DOWN":
                self.party_cursor = min(5, self.party_cursor + 2)
            elif button == "UP":
                self.party_cursor = max(0, self.party_cursor - 2)
            elif button in ("USE", "C"):
                cur_items = self.pockets.get(self.bag_pocket, [])
                chosen = cur_items[self.bag_cursor]["id"] if self.bag_cursor < len(cur_items) else ""
                self.used_item = (chosen, self.party_cursor)
                self.phase = "animating"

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
                            elif cmd == "press_button":
                                self._handle_button(req["button"])
                                resp = {"id": req["id"], "ok": True, "data": {"pressed": req["button"]}}
                            else:
                                resp = {"id": req["id"], "ok": True, "data": {}}
                        conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))


def test_battle_throw_ball_auto_switches_pocket_and_skips_masterball() -> None:
    srv = FakeCatchBattleServer(wild=True, start_pocket=1)
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(bridge, poll_interval=0.002)
    try:
        res = skills.battle_throw_ball()
        assert res.success is True
        assert res.reason == "ball_thrown"
        # Should pick POKEBALL over MASTERBALL automatically
        assert res.data["ball_id"] == "POKEBALL"
        assert srv.thrown_ball == "POKEBALL"
    finally:
        bridge.close()
        srv.stop()


def test_battle_throw_ball_explicit_greatball() -> None:
    srv = FakeCatchBattleServer(wild=True, start_pocket=2)
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(bridge, poll_interval=0.002)
    try:
        res = skills.battle_throw_ball(ball_id="Super Ball")
        assert res.success is True
        assert res.data["ball_id"] == "GREATBALL"
        assert srv.thrown_ball == "GREATBALL"
    finally:
        bridge.close()
        srv.stop()


def test_battle_throw_ball_rejects_trainer_or_empty_bag() -> None:
    srv = FakeCatchBattleServer(wild=False, start_pocket=1)
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(bridge, poll_interval=0.002)
    try:
        res_trainer = skills.battle_throw_ball()
        assert res_trainer.success is False
        assert res_trainer.reason == "cannot_catch_trainer_pokemon"

        srv.wild = True
        srv.pockets[3] = [{"index": 0, "id": "MASTERBALL", "name": "Master Ball", "quantity": 1}]
        res_empty = skills.battle_throw_ball()
        assert res_empty.success is False
        assert res_empty.reason == "no_pokeballs_in_bag"
    finally:
        bridge.close()
        srv.stop()


def test_battle_use_item_potion_single_and_multi_party() -> None:
    srv = FakeCatchBattleServer(wild=True, start_pocket=1, multi_party=True)
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    skills = BattleSkills(bridge, poll_interval=0.002)
    try:
        res = skills.battle_use_item("POTION", party_slot=2)
        assert res.success is True
        assert res.reason == "item_used"
        assert srv.used_item == ("POTION", 2)
    finally:
        bridge.close()
        srv.stop()
