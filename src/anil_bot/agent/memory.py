from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from anil_bot.models import GameState

DEFAULT_GOAL = "Avanzar en Pokémon Añil (Modo Completo) hablando con NPCs, leyendo pistas y explorando salidas nuevas."


class AgentMemory(BaseModel):
    """Persistent short-term & strategic memory for the hierarchical agent."""

    current_goal: str = DEFAULT_GOAL
    subgoals: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    recent_actions: list[dict[str, Any]] = Field(default_factory=list)
    dialogue_log: list[dict[str, Any]] = Field(default_factory=list)
    talked_events: list[str] = Field(default_factory=list)
    visited_warps: dict[str, str] = Field(default_factory=dict)
    user_hint: str | None = None
    turns_on_current_goal: int = 0
    pending_clue_replan: bool = False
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
        self.turns_on_current_goal += 1

        if self.turn_count == 0 and not self.subgoals:
            triggers.append("initial")

        if self.user_hint:
            triggers.append("user_hint")

        if self.pending_clue_replan:
            triggers.append("new_clue_dialogue")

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

        if self.turns_on_current_goal >= 12:
            triggers.append("stale_goal")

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
        self.notes.append(clean[:400])
        if len(self.notes) > 15:
            self.notes = self.notes[-15:]

    def record_dialogue(self, map_id: int, map_name: str, texts: list[str]) -> bool:
        cleaned = [str(t).strip() for t in texts if str(t).strip()]
        if not cleaned:
            return False
        if self.dialogue_log and self.dialogue_log[-1].get("texts") == cleaned:
            return False
        self.dialogue_log.append(
            {
                "turn": self.turn_count,
                "map_id": map_id,
                "map_name": map_name,
                "texts": cleaned,
            }
        )
        if len(self.dialogue_log) > 40:
            self.dialogue_log = self.dialogue_log[-40:]
        joined_len = sum(len(t) for t in cleaned)
        if joined_len >= 25:
            self.pending_clue_replan = True
            return True
        return False

    def mark_talked(self, map_id: int, event_id: int) -> None:
        key = f"{map_id}:{event_id}"
        if key not in self.talked_events:
            self.talked_events.append(key)
            if len(self.talked_events) > 100:
                self.talked_events = self.talked_events[-100:]

    def has_talked(self, map_id: int, event_id: int) -> bool:
        return f"{map_id}:{event_id}" in self.talked_events

    def record_warp(
        self,
        from_map_id: int,
        event_id: int,
        to_map_id: int,
        to_map_name: str,
    ) -> None:
        key = f"{from_map_id}:{event_id}"
        self.visited_warps[key] = f"{to_map_name} (#{to_map_id})"

    def known_warp_dest(self, map_id: int, event_id: int) -> str | None:
        return self.visited_warps.get(f"{map_id}:{event_id}")

    def reset_goal(self, new_hint: str | None = None) -> None:
        self.current_goal = DEFAULT_GOAL
        self.subgoals = []
        self.notes = []
        self.turns_on_current_goal = 0
        self.stuck_counter = 0
        self.pending_clue_replan = False
        if new_hint is not None:
            clean = new_hint.strip()
            self.user_hint = clean or None
