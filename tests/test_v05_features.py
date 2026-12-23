from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from anil_bot.agent.loop import HierarchicalAgent
from anil_bot.agent.memory import AgentInbox, AgentMemory
from anil_bot.agent.tools import AgentToolbox
from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.models import MapGrid
from anil_bot.pathfinding import BIT_DOWN, BIT_LEFT, BIT_RIGHT, BIT_UP, compute_reachable, find_path
from anil_bot.server import create_app
from anil_bot.skills.menu import MenuSkills

ALL_DIRS = BIT_UP | BIT_DOWN | BIT_LEFT | BIT_RIGHT


@dataclass
class _FakeStep:
    type: str
    name: str = ""
    arguments: dict[str, Any] | None = None
    id: str = "fc_1"


@dataclass
class _FakeInteraction:
    id: str
    steps: list[_FakeStep]
    output_text: str | None = None


class _FakeGenAICapture:
    def __init__(self, script_text: str = "") -> None:
        self.calls: list[dict[str, Any]] = []
        self.script_text = script_text
        self.interactions = self

    def create(self, **kwargs: Any) -> _FakeInteraction:
        self.calls.append(kwargs)
        model = kwargs["model"]
        if "hydrogen" in model or "neon" in model:
            return _FakeInteraction(
                id="plan_1",
                steps=[],
                output_text='{"current_goal": "Seguir pista", "subgoals": ["Cumplir directiva"], "quest_journal": ["Ir al norte"], "advice": "Obedecer directiva"}',
            )
        return _FakeInteraction(
            id="tac_1",
            steps=[_FakeStep(type="function_call", name="complete_directive", arguments={"summary": "Hecho"})],
            output_text=self.script_text,
        )


class FakeMenuServer:
    """Loopback server simulating Pause menu, Party 2-column menu, Bag out-of-battle, Save, and Forget Move."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self.lock = threading.Lock()

        self.mode = "overworld"
        self.pause_commands = ["Pokédex", "Pokémon", "Mochila", "Guardar", "Opciones"]
        self.pause_cursor = 0
        self.party = [
            {"slot": 0, "name": "gato", "species": "SPRIGATITO", "level": 8, "hp": 10, "total_hp": 26, "status": "NONE", "fainted": False, "item": "", "moves": []},
            {"slot": 1, "name": "Pidgey", "species": "PIDGEY", "level": 5, "hp": 18, "total_hp": 18, "status": "NONE", "fainted": False, "item": "", "moves": []},
        ]
        self.party_cursor = 0
        self.party_switching = False
        self.switch_source_slot: int | None = None
        self.bag_pocket = 1
        self.bag_cursor = 0
        self.pockets: dict[int, list[dict[str, Any]]] = {
            1: [{"index": 0, "id": "WISEGLASSES", "name": "Gafas Especiales", "quantity": 1}],
            2: [{"index": 0, "id": "POTION", "name": "Poción", "quantity": 3}],
            3: [{"index": 0, "id": "POKEBALL", "name": "Poké Ball", "quantity": 5}],
        }
        self.pending_action: str | None = None
        self.choice_commands: list[str] = []
        self.choice_cursor = 0
        self.choice_context = ""
        self.dialogue_text: str | None = None
        self.saved_count = 0
        self.forget_cursor = 0
        self.forgot_slot: int | None = None
        self.used_items: list[tuple[str, str, int | None]] = []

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
            for it in self.pockets[p]:
                out.append({"id": it["id"], "name": it["name"], "pocket": p, "quantity": it["quantity"]})
        return out

    def _state_payload(self) -> dict[str, Any]:
        pause_menu = None
        party_menu = None
        bag_menu = None
        forget_move = None
        dialogue = {"active": False, "text": None, "choices": None, "recent": []}

        if self.mode == "pause_menu":
            pause_menu = {"cursor_index": self.pause_cursor, "commands": self.pause_commands}
        elif self.mode == "party_menu":
            party_menu = {"cursor_index": self.party_cursor, "switching": self.party_switching, "party_size": len(self.party)}
        elif self.mode == "bag":
            cur_items = self.pockets.get(self.bag_pocket, [])
            bag_menu = {
                "pocket": self.bag_pocket,
                "pocket_name": {1: "Objetos", 2: "Medicinas", 3: "Poké Balls"}[self.bag_pocket],
                "cursor_index": self.bag_cursor,
                "current_item": cur_items[self.bag_cursor]["id"] if self.bag_cursor < len(cur_items) else None,
                "ball_pocket": 3,
                "items": cur_items,
            }
        elif self.mode == "forget_move":
            forget_move = {
                "pokemon_name": "gato",
                "cursor_index": self.forget_cursor,
                "current_moves": [
                    {"slot": 0, "id": "SCRATCH", "name": "Arañazo", "type": "NORMAL", "category": "physical", "power": 40, "pp": 35},
                    {"slot": 1, "id": "TAILWHIP", "name": "Látigo", "type": "NORMAL", "category": "status", "power": 0, "pp": 30},
                    {"slot": 2, "id": "LEAFAGE", "name": "Follaje", "type": "GRASS", "category": "physical", "power": 40, "pp": 40},
                    {"slot": 3, "id": "BITE", "name": "Mordisco", "type": "DARK", "category": "physical", "power": 60, "pp": 25},
                ],
                "new_move": {"slot": 4, "id": "SEEDBOMB", "name": "Bomba Germen", "type": "GRASS", "category": "physical", "power": 80, "pp": 15},
            }
        elif self.mode == "choice":
            dialogue = {
                "active": True,
                "text": self.dialogue_text or "Elige opción",
                "choices": {"commands": self.choice_commands, "default": self.choice_cursor, "cancel": len(self.choice_commands)},
                "recent": [],
            }
        elif self.mode == "dialogue":
            dialogue = {"active": True, "text": self.dialogue_text or "OK", "choices": None, "recent": []}

        return {
            "bridge_version": "0.5.0",
            "frame": 900,
            "scene": "Scene_Map",
            "mode": self.mode,
            "player": {
                "map_id": 4,
                "map_name": "Ciudad Verde",
                "x": 10,
                "y": 10,
                "direction": 2,
                "dir_name": "down",
                "moving": False,
                "money": 2000,
                "badges": 0,
                "level_cap": 15,
                "in_event": False,
            },
            "party": self.party,
            "bag": self._flat_bag(),
            "dialogue": dialogue,
            "nearby_events": [],
            "battle": None,
            "pause_menu": pause_menu,
            "party_menu": party_menu,
            "bag_menu": bag_menu,
            "forget_move": forget_move,
        }

    def _handle_button(self, btn: str) -> None:
        if self.mode == "overworld" and btn == "ACTION":
            self.mode = "pause_menu"
            self.pause_cursor = 0
            return

        if self.mode == "pause_menu":
            if btn == "DOWN":
                self.pause_cursor = (self.pause_cursor + 1) % len(self.pause_commands)
            elif btn == "UP":
                self.pause_cursor = (self.pause_cursor - 1) % len(self.pause_commands)
            elif btn == "BACK":
                self.mode = "overworld"
            elif btn == "USE":
                sel = self.pause_commands[self.pause_cursor]
                if sel == "Pokémon":
                    self.mode = "party_menu"
                    self.party_cursor = 0
                    self.party_switching = False
                elif sel == "Mochila":
                    self.mode = "bag"
                    self.bag_cursor = 0
                elif sel == "Guardar":
                    self.mode = "choice"
                    self.choice_context = "save"
                    self.choice_commands = ["Sí", "No"]
                    self.choice_cursor = 0
            return

        if self.mode == "party_menu":
            if btn == "RIGHT":
                self.party_cursor = min(len(self.party) - 1, self.party_cursor + 1)
            elif btn == "LEFT":
                self.party_cursor = max(0, self.party_cursor - 1)
            elif btn == "DOWN":
                self.party_cursor = min(len(self.party) - 1, self.party_cursor + 2)
            elif btn == "UP":
                self.party_cursor = max(0, self.party_cursor - 2)
            elif btn == "BACK":
                self.mode = "pause_menu"
            elif btn == "USE":
                if self.party_switching and self.switch_source_slot is not None:
                    a, b = self.switch_source_slot, self.party_cursor
                    self.party[a], self.party[b] = self.party[b], self.party[a]
                    self.party_switching = False
                    self.switch_source_slot = None
                elif self.pending_action in ("use", "give"):
                    cur_item = self.pockets[self.bag_pocket][self.bag_cursor]["id"]
                    self.used_items.append((cur_item, self.pending_action, self.party_cursor))
                    if self.pending_action == "give":
                        self.party[self.party_cursor]["item"] = cur_item
                    self.pending_action = None
                    self.mode = "dialogue"
                    self.dialogue_text = "Objeto aplicado."
                else:
                    self.mode = "choice"
                    self.choice_context = "party"
                    self.choice_commands = ["Datos", "Cambiar", "Objeto", "Cancelar"]
                    self.choice_cursor = 0
            return

        if self.mode == "bag":
            order = [1, 2, 3]
            if btn == "RIGHT":
                self.bag_pocket = order[(order.index(self.bag_pocket) + 1) % len(order)]
                self.bag_cursor = 0
            elif btn == "LEFT":
                self.bag_pocket = order[(order.index(self.bag_pocket) - 1) % len(order)]
                self.bag_cursor = 0
            elif btn == "DOWN":
                self.bag_cursor = min(len(self.pockets[self.bag_pocket]), self.bag_cursor + 1)
            elif btn == "UP":
                self.bag_cursor = max(0, self.bag_cursor - 1)
            elif btn == "BACK":
                self.mode = "pause_menu"
            elif btn == "USE":
                self.mode = "choice"
                self.choice_context = "bag"
                self.choice_commands = ["Usar", "Dar", "Tirar", "Cancelar"]
                self.choice_cursor = 0
            return

        if self.mode == "choice":
            if btn == "DOWN":
                self.choice_cursor = min(len(self.choice_commands) - 1, self.choice_cursor + 1)
            elif btn == "UP":
                self.choice_cursor = max(0, self.choice_cursor - 1)
            elif btn == "USE":
                lbl = self.choice_commands[self.choice_cursor]
                if self.choice_context == "party":
                    if lbl == "Cambiar":
                        self.mode = "party_menu"
                        self.party_switching = True
                        self.switch_source_slot = self.party_cursor
                    else:
                        self.mode = "party_menu"
                elif self.choice_context == "bag":
                    if lbl == "Usar":
                        self.pending_action = "use"
                        self.mode = "party_menu"
                        self.party_cursor = 0
                    elif lbl == "Dar":
                        self.pending_action = "give"
                        self.mode = "party_menu"
                        self.party_cursor = 0
                    else:
                        self.mode = "bag"
                elif self.choice_context == "save":
                    if lbl == "Sí":
                        self.saved_count += 1
                        self.mode = "dialogue"
                        self.dialogue_text = "¡Has guardado la partida!"
                    else:
                        self.mode = "pause_menu"
            elif btn == "BACK":
                self.mode = "pause_menu"
            return

        if self.mode == "dialogue" and btn in ("USE", "BACK"):
            self.mode = "overworld"
            self.dialogue_text = None
            return

        if self.mode == "forget_move":
            if btn == "DOWN":
                self.forget_cursor = min(4, self.forget_cursor + 1)
            elif btn == "UP":
                self.forget_cursor = max(0, self.forget_cursor - 1)
            elif btn == "BACK":
                self.forgot_slot = -1
                self.mode = "overworld"
            elif btn == "USE":
                self.forgot_slot = self.forget_cursor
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
                buf = ""
                while not self._stop.is_set():
                    try:
                        chunk = conn.recv(4096)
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
                                    resp = {"id": req["id"], "ok": True, "data": {"pong": True, "version": "0.5.0"}}
                                elif cmd == "get_state":
                                    resp = {"id": req["id"], "ok": True, "data": self._state_payload()}
                                elif cmd == "press_button":
                                    self._handle_button(str(req["button"]))
                                    resp = {"id": req["id"], "ok": True, "data": {"pressed": req["button"]}}
                                elif cmd == "get_map_grid":
                                    resp = {"id": req["id"], "ok": False, "error": "No map grid in menu mock"}
                                else:
                                    resp = {"id": req["id"], "ok": True, "data": {}}
                            conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
                    except TimeoutError:
                        continue
                    except OSError:
                        break


def test_inbox_not_overwritten_by_memory_save_and_tactical_sees_directive(tmp_path: Path) -> None:
    state_file = tmp_path / "agent_state.json"
    inbox = AgentInbox(tmp_path / "agent_inbox.json")
    mem = AgentMemory(turn_count=10, current_goal="Anterior", subgoals=["a"])
    mem.save(state_file)

    # Enqueue hint into separate inbox, then simulate mid-turn memory.save()
    inbox.enqueue_hint("Sal hacia el este por Ruta 22", reset_goal=True)
    mem.turn_count = 11
    mem.save(state_file)

    # Hint must still be intact in inbox!
    snap = inbox.get_snapshot()
    assert snap["pending_hints_count"] == 1

    srv = FakeMenuServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    fake_genai = _FakeGenAICapture()
    toolbox = AgentToolbox(client=bridge, memory=mem, guide_search=GuideSearch(pages=[]), poll_interval=0.002, inbox=inbox)
    agent = HierarchicalAgent(
        genai_client=fake_genai,
        toolbox=toolbox,
        memory=mem,
        state_file=state_file,
        inbox=inbox,
    )
    try:
        res = agent.run_turn()
        assert res["planner"] is not None
        # Both Planner AND Tactical calls must have received active_directive!
        planner_input = json.loads(fake_genai.calls[0]["input"])
        tactical_input = json.loads(fake_genai.calls[1]["input"])
        assert planner_input["active_directive"] == "Sal hacia el este por Ruta 22"
        assert tactical_input["active_directive"] == "Sal hacia el este por Ruta 22"
        assert mem.quest_journal == ["Ir al norte"]
        # complete_directive cleared it
        assert mem.active_directive is None
    finally:
        bridge.close()
        srv.stop()


def test_ask_user_roundtrip_via_inbox(tmp_path: Path) -> None:
    inbox = AgentInbox(tmp_path / "agent_inbox.json")
    srv = FakeMenuServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    mem = AgentMemory()
    toolbox = AgentToolbox(
        client=bridge,
        memory=mem,
        guide_search=GuideSearch(pages=[]),
        poll_interval=0.002,
        inbox=inbox,
        ask_user_timeout=3.0,
    )

    def _answer_later() -> None:
        for _ in range(40):
            pq = inbox.get_snapshot()["pending_question"]
            if pq is not None:
                inbox.submit_answer("Ve primero al Centro Pokémon", question_id=pq["id"])
                return
            time.sleep(0.02)

    t = threading.Thread(target=_answer_later, daemon=True)
    t.start()
    try:
        out = toolbox.execute("ask_user", {"question": "¿Qué hago ahora?", "reason": "bloqueo"})
        assert out["answered"] is True
        assert out["answer"] == "Ve primero al Centro Pokémon"
        assert mem.active_directive == "Ve primero al Centro Pokémon"
    finally:
        t.join(timeout=2.0)
        bridge.close()
        srv.stop()


def test_pathfinding_ledge_two_tile_jump_one_way() -> None:
    # 3x4 grid: row 1 is a Ledge facing DOWN (jump from y=0 to y=2, cannot go UP from y=2)
    passable = [
        [ALL_DIRS, ALL_DIRS, ALL_DIRS],
        [0, BIT_DOWN, 0],  # Ledge tile at (1, 1)
        [ALL_DIRS, ALL_DIRS, ALL_DIRS],
        [ALL_DIRS, ALL_DIRS, ALL_DIRS],
    ]
    terrain = [
        [None, None, None],
        [None, "Ledge", None],
        [None, None, None],
        [None, None, None],
    ]
    grid = MapGrid(
        map_id=5,
        map_name="Ruta 22",
        width=3,
        height=4,
        origin_x=0,
        origin_y=0,
        grid_w=3,
        grid_h=4,
        player_x=1,
        player_y=0,
        passable=passable,
        terrain=terrain,
        events=[],
    )
    # Jumping DOWN from (1, 0) over Ledge (1, 1) reaches (1, 2) in 1 step
    path_down = find_path(grid, (1, 0), (1, 2))
    assert path_down == ["DOWN"]
    reachable, _ = compute_reachable(grid, (1, 0))
    assert (1, 2) in reachable
    assert (1, 1) not in reachable

    # Going UP from (1, 2) is blocked by Ledge (1, 1)
    assert find_path(grid, (1, 2), (1, 0)) is None


def test_menu_skills_swap_use_give_save_and_forget_move(tmp_path: Path) -> None:
    srv = FakeMenuServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    menu = MenuSkills(bridge, poll_interval=0.002)
    try:
        # 1. Swap party lead slot 1 -> slot 0
        sw = menu.swap_party_lead(1)
        assert sw.success is True
        assert srv.party[0]["name"] == "Pidgey"

        # 2. Use Potion on slot 1 (gato)
        up = menu.use_bag_item_out_of_battle("POTION", party_slot=1, action="use")
        assert up.success is True
        assert ("POTION", "use", 1) in srv.used_items

        # 3. Give Wise Glasses to slot 0
        gv = menu.use_bag_item_out_of_battle("Gafas Especiales", party_slot=0, action="give")
        assert gv.success is True
        assert srv.party[0]["item"] == "WISEGLASSES"

        # 4. Save game
        sv = menu.save_game()
        assert sv.success is True
        assert srv.saved_count == 1

        # 5. Forget move slot 1
        srv.mode = "forget_move"
        fm = menu.choose_move_to_forget(1)
        assert fm.success is True
        assert srv.forgot_slot == 1

        # 6. Server HTTP endpoints /agent/hint, /agent/answer, /skills/menu/save
        app = create_app(client=bridge, poll_interval=0.002, state_file=tmp_path / "agent_state.json")
        http = TestClient(app)
        h_resp = http.post("/agent/hint", json={"hint": "Prueba", "reset_goal": True})
        assert h_resp.status_code == 200 and h_resp.json()["ok"] is True
        a_resp = http.post("/agent/answer", json={"answer": "Vale"})
        assert a_resp.status_code == 200 and a_resp.json()["ok"] is True
        snap = http.get("/dashboard/snapshot").json()
        assert snap["inbox"]["pending_hints_count"] == 1
        s_resp = http.post("/skills/menu/save")
        assert s_resp.status_code == 200 and s_resp.json()["success"] is True
    finally:
        bridge.close()
        srv.stop()
