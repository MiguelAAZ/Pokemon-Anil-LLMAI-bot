from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anil_bot.agent.loop import HierarchicalAgent
from anil_bot.agent.memory import AgentMemory
from anil_bot.agent.tools import AgentToolbox
from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from tests.test_bridge_and_skills import FakeAnilGameServer


@dataclass
class FakeStep:
    type: str
    name: str = ""
    arguments: dict[str, Any] | None = None
    id: str = "fc_1"


@dataclass
class FakeInteraction:
    id: str
    steps: list[FakeStep]
    output_text: str | None = None


class FakeInteractionsResource:
    def __init__(self, script: list[dict[str, Any]]) -> None:
        self.calls: list[dict[str, Any]] = []
        self._script = script

    def create(self, **kwargs: Any) -> FakeInteraction:
        self.calls.append(kwargs)
        model = kwargs["model"]
        if "hydrogen" in model or "neon" in model:
            return FakeInteraction(
                id="int_plan",
                steps=[],
                output_text='{"current_goal": "Hablar con Mama", "subgoals": ["Avanzar dialogo"], "advice": "Usa USE"}',
            )
        idx = sum(1 for c in self.calls if c["model"] == model) - 1
        item = self._script[min(idx, len(self._script) - 1)]
        return FakeInteraction(
            id=f"int_tac_{idx}",
            steps=item.get("steps", []),
            output_text=item.get("output_text"),
        )


class FakeGenAIClient:
    def __init__(self, script: list[dict[str, Any]]) -> None:
        self.interactions = FakeInteractionsResource(script)


def test_hierarchical_agent_planner_tactical_and_stuck_replan(tmp_path: Path) -> None:
    srv = FakeAnilGameServer()
    srv.mode = "dialogue"
    srv.dialogue_queue = ["Bienvenido a Pueblo Paleta!"]
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    memory = AgentMemory()
    guides = GuideSearch(
        pages=[{"source": "modo_completo", "page": 1, "text": "En Pueblo Paleta habla con Mama y sal a la Ruta 1."}]
    )
    toolbox = AgentToolbox(client=bridge, memory=memory, guide_search=guides, poll_interval=0.005)

    # First tactical call advances dialogue; next 3 turns do nothing (no-op get_state) to trigger 'stuck'
    fake_genai = FakeGenAIClient(
        script=[
            {"steps": [FakeStep(type="function_call", name="advance_dialogue", arguments={"max_presses": 5})]},
            {"steps": [FakeStep(type="function_call", name="press_button", arguments={"button": "BACK"})]},
            {"steps": [FakeStep(type="function_call", name="press_button", arguments={"button": "BACK"})]},
            {"steps": [FakeStep(type="function_call", name="press_button", arguments={"button": "BACK"})]},
            {"steps": [FakeStep(type="function_call", name="press_button", arguments={"button": "BACK"})]},
        ]
    )
    state_file = tmp_path / "agent_state.json"
    agent = HierarchicalAgent(
        genai_client=fake_genai,
        toolbox=toolbox,
        memory=memory,
        state_file=state_file,
    )

    try:
        turn1 = agent.run_turn()
        assert turn1["planner"] is not None
        assert "initial" in turn1["planner"]["triggers"]
        assert memory.current_goal == "Hablar con Mama"
        assert turn1["executed"][0]["tool"] == "advance_dialogue"
        assert srv.mode == "overworld"
        assert state_file.exists()

        # Turns 2..5 stay on same coords -> turn 5 triggers planner with 'stuck'
        agent.run_turn()
        agent.run_turn()
        agent.run_turn()
        turn5 = agent.run_turn()
        assert turn5["planner"] is not None
        assert "stuck" in turn5["planner"]["triggers"]
    finally:
        bridge.close()
        srv.stop()


def test_agent_dry_run_does_not_mutate_game() -> None:
    srv = FakeAnilGameServer()
    srv.mode = "dialogue"
    srv.dialogue_queue = ["Texto inicial"]
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    memory = AgentMemory()
    toolbox = AgentToolbox(client=bridge, memory=memory, guide_search=GuideSearch(pages=[]), poll_interval=0.005)
    fake_genai = FakeGenAIClient(
        script=[{"steps": [FakeStep(type="function_call", name="advance_dialogue", arguments={"max_presses": 5})]}]
    )
    agent = HierarchicalAgent(
        genai_client=fake_genai,
        toolbox=toolbox,
        memory=memory,
        dry_run=True,
    )
    try:
        res = agent.run_turn()
        assert res["executed"][0]["result"]["dry_run"] is True
        assert srv.mode == "dialogue"
        assert srv.pressed_history == []
    finally:
        bridge.close()
        srv.stop()


def test_dialogue_log_triggers_new_clue_and_tracks_talked_and_warps(tmp_path: Path) -> None:
    srv = FakeAnilGameServer()
    srv.events.append(
        {
            "id": 9,
            "name": "SalidaNorte",
            "x": 2,
            "y": 0,
            "direction": 8,
            "trigger": 1,
            "through": False,
            "is_warp": True,
            "target_map_id": 12,
        }
    )
    orig_handle = srv._handle_button

    def handle_custom(button: str, frames: int) -> None:
        orig_handle(button, frames)
        if srv.mode == "dialogue" and srv.dialogue_queue == ["Hola hijo!", "Cuida a tu Pokemon."]:
            srv.dialogue_queue = ["El profesor Oak te espera en el Bosque Verde al norte de Ciudad Verde."]
        if (srv.x, srv.y) == (2, 0):
            srv.map_id = 12
            srv.map_name = "Ruta 2"

    srv._handle_button = handle_custom  # type: ignore[method-assign]
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    state_file = tmp_path / "agent_state.json"
    memory = AgentMemory()
    toolbox = AgentToolbox(client=bridge, memory=memory, guide_search=GuideSearch(pages=[]), poll_interval=0.005)
    fake_genai = FakeGenAIClient(
        script=[
            {"steps": [FakeStep(type="function_call", name="interact_event", arguments={"event_id": 5})]},
            {"steps": [FakeStep(type="function_call", name="advance_dialogue", arguments={"max_presses": 5})]},
            {"steps": [FakeStep(type="function_call", name="enter_warp", arguments={"event_id": 9})]},
        ]
    )
    agent = HierarchicalAgent(
        genai_client=fake_genai,
        toolbox=toolbox,
        memory=memory,
        state_file=state_file,
    )
    try:
        # Turn 1: interact_event(5) -> talks to Mama and records dialogue clue
        t1 = agent.run_turn()
        assert t1["executed"][0]["tool"] == "interact_event"
        assert memory.has_talked(1, 5) is True

        # Turn 2: advance_dialogue reads full clue; pending_clue_replan was already True from turn 1 dialogue text
        t2 = agent.run_turn()
        assert t2["planner"] is not None
        assert "new_clue_dialogue" in t2["planner"]["triggers"]
        assert len(memory.dialogue_log) >= 1
        assert any("Bosque Verde" in txt for entry in memory.dialogue_log for txt in entry["texts"])

        # Turn 3: enter_warp(9) -> records visited_warps["1:9"] = "Ruta 2 (#12)"
        t3 = agent.run_turn()
        assert t3["executed"][0]["result"]["reason"] == "map_changed"
        assert memory.known_warp_dest(1, 9) == "Ruta 2 (#12)"
    finally:
        bridge.close()
        srv.stop()


def test_stale_goal_and_external_user_hint(tmp_path: Path) -> None:
    srv = FakeAnilGameServer()
    srv.start()
    bridge = BridgeClient(port=srv.port, timeout=2.0)
    state_file = tmp_path / "agent_state.json"
    memory = AgentMemory(
        current_goal="Objetivo viejo",
        subgoals=["Paso viejo"],
        turns_on_current_goal=11,
        turn_count=20,
    )
    memory.save(state_file)
    toolbox = AgentToolbox(client=bridge, memory=memory, guide_search=GuideSearch(pages=[]), poll_interval=0.005)
    fake_genai = FakeGenAIClient(
        script=[
            {"steps": [FakeStep(type="function_call", name="step", arguments={"direction": "DOWN"})]},
            {"steps": [FakeStep(type="function_call", name="step", arguments={"direction": "RIGHT"})]},
        ]
    )
    agent = HierarchicalAgent(
        genai_client=fake_genai,
        toolbox=toolbox,
        memory=memory,
        state_file=state_file,
    )
    try:
        t1 = agent.run_turn()
        assert t1["planner"] is not None
        assert "stale_goal" in t1["planner"]["triggers"]

        # Simulate external hint written to agent_state.json (like from POST /agent/hint)
        ext = AgentMemory.load(state_file)
        ext.reset_goal("Ve al norte hacia Ruta 2")
        ext.save(state_file)

        t2 = agent.run_turn()
        assert t2["planner"] is not None
        assert "user_hint" in t2["planner"]["triggers"]
        assert memory.user_hint is None  # Consumed after planning
    finally:
        bridge.close()
        srv.stop()
