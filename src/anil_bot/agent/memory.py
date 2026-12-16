from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from anil_bot.models import GameState


class AgentMemory(BaseModel):
    """Persistent short-term & strategic memory for the hierarchical agent."""

    current_goal: str = "Completar la intro, conseguir el primer Pokémon y avanzar según la guía del Modo Completo."
    subgoals: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    recent_actions: list[dict[str, Any]] = Field(default_factory=list)
    last_signature: str | None = None
    stuck_counter: int = 0
    last_map_id: int | None = None
    last_badges: int | None = None
    last_in_trainer_battle: bool = False
    turn_count: int = 0

    @classmethod
    def load(cls, path: Path) -> AgentMemory:
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls.model_validate(data)
        except (OSError, json.JSONDecodeError, ValueError):
            return cls()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def build_signature(state: GameState) -> str:
        map_id = state.player.map_id if state.player else -1
        x = state.player.x if state.player else -1
        y = state.player.y if state.player else -1
        dlg = (state.dialogue.text or "")[:30]
        phase = state.battle.phase if state.battle else ""
        return f"{state.mode}:{phase}:{map_id}:{x}:{y}:{dlg}"

    def observe_state(self, state: GameState) -> list[str]:
        """Update trackers from observed state and return planner triggers."""
        triggers: list[str] = []
        if self.turn_count == 0 and not self.subgoals:
            triggers.append("initial")

        if state.player is not None:
            if self.last_map_id is not None and state.player.map_id != self.last_map_id:
                triggers.append("map_changed")
            self.last_map_id = state.player.map_id

            if self.last_badges is not None and state.player.badges > self.last_badges:
                triggers.append("badge_gained")
            self.last_badges = state.player.badges

        in_trainer = bool(state.mode == "battle" and state.battle and state.battle.trainer)
        if in_trainer and not self.last_in_trainer_battle:
            triggers.append("trainer_battle")
        self.last_in_trainer_battle = in_trainer

        sig = self.build_signature(state)
        if sig == self.last_signature:
            self.stuck_counter += 1
        else:
            self.stuck_counter = 0
        self.last_signature = sig

        if self.stuck_counter >= 3:
            triggers.append("stuck")

        return triggers

    def record_action(self, tool_name: str, args: dict[str, Any], result_summary: str) -> None:
        self.recent_actions.append(
            {
                "turn": self.turn_count,
                "tool": tool_name,
                "args": args,
                "result": result_summary[:240],
            }
        )
        if len(self.recent_actions) > 12:
            self.recent_actions = self.recent_actions[-12:]

    def add_note(self, note: str) -> None:
        clean = note.strip()
        if not clean:
            return
        self.notes.append(clean[:240])
        if len(self.notes) > 15:
            self.notes = self.notes[-15:]
