from __future__ import annotations

import time

from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import BattleState, GameState, SkillResult


class BattleSkills:
    """High-level combat skills for Pokémon Añil (Essentials v21.1 + DBK)."""

    def __init__(
        self,
        client: BridgeClient,
        type_chart: TypeChart | None = None,
        poll_interval: float = 0.04,
    ) -> None:
        self.client = client
        self.type_chart = type_chart or TypeChart()
        self.poll_interval = poll_interval

    def _enrich_state(self, state: GameState) -> GameState:
        if state.battle is not None:
            state.battle = self.type_chart.enrich_battle(state.battle)
        return state

    def battle_status(self) -> SkillResult:
        state = self._enrich_state(self.client.get_state())
        if state.mode != "battle" or state.battle is None:
            return SkillResult(
                success=False,
                reason=f"not_in_battle_mode_{state.mode}",
                state=state,
            )
        return SkillResult(
            success=True,
            reason=state.battle.phase,
            state=state,
            data={"battle": state.battle.model_dump()},
        )

    def wait_for_battle_menu(self, timeout: float = 8.0) -> GameState:
        deadline = time.monotonic() + timeout
        confirm_interval = (
            max(self.poll_interval * 4, 0.35)
            if self.poll_interval >= 0.02
            else self.poll_interval * 2
        )
        last_confirm = 0.0
        state = self._enrich_state(self.client.get_state())
        while time.monotonic() < deadline:
            if state.mode == "choice":
                return state
            if state.mode == "dialogue":
                self.client.press_button("USE", frames=4)
                last_confirm = time.monotonic()
                time.sleep(self.poll_interval * 3)
                state = self._enrich_state(self.client.get_state())
                continue
            if state.mode != "battle":
                return state
            if state.battle and state.battle.phase in ("command_menu", "fight_menu", "party_menu"):
                return state
            now = time.monotonic()
            if state.battle and state.battle.phase in ("animating", "intro"):
                if (now - last_confirm) >= confirm_interval:
                    self.client.press_button("USE", frames=4)
                    last_confirm = now
            time.sleep(self.poll_interval)
            state = self._enrich_state(self.client.get_state())
        return state

    def _navigate_2x2(self, current_idx: int, target_idx: int) -> int:
        steps = 0
        cur_col = current_idx & 1
        cur_row = (current_idx >> 1) & 1
        tgt_col = target_idx & 1
        tgt_row = (target_idx >> 1) & 1

        if cur_col != tgt_col:
            btn = "RIGHT" if tgt_col > cur_col else "LEFT"
            self.client.press_button(btn, frames=2)
            time.sleep(self.poll_interval * 2)
            steps += 1
        if cur_row != tgt_row:
            btn = "DOWN" if tgt_row > cur_row else "UP"
            self.client.press_button(btn, frames=2)
            time.sleep(self.poll_interval * 2)
            steps += 1

        self.client.press_button("USE", frames=2)
        time.sleep(self.poll_interval * 3)
        return steps + 1

    def _wait_phase(self, desired_phases: set[str], timeout: float = 2.5) -> GameState:
        deadline = time.monotonic() + timeout
        state = self._enrich_state(self.client.get_state())
        while time.monotonic() < deadline:
            if state.mode != "battle":
                return state
            if state.battle and state.battle.phase in desired_phases:
                return state
            time.sleep(self.poll_interval)
            state = self._enrich_state(self.client.get_state())
        return state

    def battle_use_move(self, slot: int) -> SkillResult:
        if slot < 0 or slot > 3:
            return SkillResult(success=False, reason="invalid_move_slot")

        state = self.wait_for_battle_menu(timeout=8.0)
        if state.mode != "battle" or state.battle is None:
            return SkillResult(
                success=False,
                reason=f"not_in_battle_mode_{state.mode}",
                state=state,
            )

        steps_taken = 0
        if state.battle.phase == "command_menu":
            steps_taken += self._navigate_2x2(state.battle.cursor_index, 0)
            state = self._wait_phase({"fight_menu"}, timeout=2.5)

        if state.mode != "battle" or state.battle is None or state.battle.phase != "fight_menu":
            return SkillResult(
                success=False,
                reason=f"expected_fight_menu_got_{state.battle.phase if state.battle else state.mode}",
                steps_taken=steps_taken,
                state=state,
            )

        # Validate move slot & PP if battler moves are available
        active = next(
            (b for b in state.battle.player_active if b.index == state.battle.active_idx),
            state.battle.player_active[0] if state.battle.player_active else None,
        )
        if active and active.moves:
            mv = next((m for m in active.moves if m.slot == slot), None)
            if mv is None:
                return SkillResult(
                    success=False,
                    reason="move_slot_empty",
                    steps_taken=steps_taken,
                    state=state,
                    data={"slot": slot},
                )
            if mv.pp <= 0:
                return SkillResult(
                    success=False,
                    reason="move_no_pp",
                    steps_taken=steps_taken,
                    state=state,
                    data={"slot": slot, "move": mv.id},
                )

        steps_taken += self._navigate_2x2(state.battle.cursor_index, slot)
        time.sleep(self.poll_interval * 4)
        after = self._enrich_state(self.client.get_state())
        return SkillResult(
            success=True,
            reason="move_selected",
            steps_taken=steps_taken,
            state=after,
            data={"slot": slot},
        )

    def battle_run(self) -> SkillResult:
        state = self.wait_for_battle_menu(timeout=8.0)
        if state.mode != "battle" or state.battle is None:
            return SkillResult(
                success=False,
                reason=f"not_in_battle_mode_{state.mode}",
                state=state,
            )

        if not state.battle.wild:
            return SkillResult(
                success=False,
                reason="cannot_run_from_trainer_battle",
                state=state,
            )

        steps_taken = 0
        if state.battle.phase == "fight_menu":
            self.client.press_button("BACK", frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 3)
            state = self._wait_phase({"command_menu"}, timeout=2.0)

        if state.battle is None or state.battle.phase != "command_menu":
            return SkillResult(
                success=False,
                reason=f"expected_command_menu_got_{state.battle.phase if state.battle else state.mode}",
                steps_taken=steps_taken,
                state=state,
            )

        steps_taken += self._navigate_2x2(state.battle.cursor_index, 3)
        time.sleep(self.poll_interval * 5)
        after = self._enrich_state(self.client.get_state())
        return SkillResult(
            success=True,
            reason="run_selected",
            steps_taken=steps_taken,
            state=after,
        )

    def battle_switch(self, party_slot: int) -> SkillResult:
        if party_slot < 0 or party_slot > 5:
            return SkillResult(success=False, reason="invalid_party_slot")

        state = self.wait_for_battle_menu(timeout=8.0)
        if state.mode != "battle" or state.battle is None:
            return SkillResult(
                success=False,
                reason=f"not_in_battle_mode_{state.mode}",
                state=state,
            )

        steps_taken = 0
        if state.battle.phase == "fight_menu":
            self.client.press_button("BACK", frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 3)
            state = self._wait_phase({"command_menu"}, timeout=2.0)

        if state.battle and state.battle.phase == "command_menu":
            steps_taken += self._navigate_2x2(state.battle.cursor_index, 2)
            state = self._wait_phase({"party_menu"}, timeout=3.0)

        if state.mode != "battle" or state.battle is None or state.battle.phase != "party_menu":
            return SkillResult(
                success=False,
                reason=f"expected_party_menu_got_{state.battle.phase if state.battle else state.mode}",
                steps_taken=steps_taken,
                state=state,
            )

        for _ in range(party_slot):
            self.client.press_button("DOWN", frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 2)

        # Select Pokémon -> "Cambiar" (first command)
        self.client.press_button("USE", frames=2)
        steps_taken += 1
        time.sleep(self.poll_interval * 4)
        self.client.press_button("USE", frames=2)
        steps_taken += 1
        time.sleep(self.poll_interval * 4)

        after = self._enrich_state(self.client.get_state())
        return SkillResult(
            success=True,
            reason="switch_selected",
            steps_taken=steps_taken,
            state=after,
            data={"party_slot": party_slot},
        )
