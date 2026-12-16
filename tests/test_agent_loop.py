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
