from __future__ import annotations

import time

from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import BagMenuItemSummary, BattleState, GameState, SkillResult

AUTO_BALL_PRIORITY: list[str] = [
    "POKEBALL",
    "GREATBALL",
    "ULTRABALL",
    "PREMIERBALL",
    "HEALBALL",
    "NESTBALL",
    "NETBALL",
    "REPEATBALL",
    "TIMERBALL",
    "LUXURYBALL",
    "DUSKBALL",
    "QUICKBALL",
]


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
            if state.mode in ("dialogue", "item_popup"):
                self.client.press_button("USE", frames=4)
                last_confirm = time.monotonic()
                time.sleep(self.poll_interval * 3)
                state = self._enrich_state(self.client.get_state())
                continue
            if state.mode != "battle":
                return state
            if state.battle and state.battle.phase in (
                "command_menu",
                "fight_menu",
                "party_menu",
                "bag_menu",
            ):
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
            if (
                ("bag_menu" in desired_phases and state.bag_menu is not None)
                or (state.battle and state.battle.phase in desired_phases)
            ):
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

    def _select_party_slot(self, state: GameState, party_slot: int) -> tuple[GameState, int]:
        """Navigate Essentials' 2-column Party UI using RIGHT/LEFT (+1/-1, not DOWN which jumps +2)."""
        steps_taken = 0
        if state.party_menu is not None:
            for _ in range(10):
                pm = state.party_menu
                if pm is None or pm.cursor_index == party_slot:
                    break
                btn = "RIGHT" if party_slot > pm.cursor_index else "LEFT"
                self.client.press_button(btn, frames=2)
                steps_taken += 1
                time.sleep(self.poll_interval * 2)
                state = self._enrich_state(self.client.get_state())
            return state, steps_taken

        for _ in range(party_slot):
            self.client.press_button("RIGHT", frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 2)
        state = self._enrich_state(self.client.get_state())
        return state, steps_taken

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

        state, sel_steps = self._select_party_slot(state, party_slot)
        steps_taken += sel_steps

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

    def _open_battle_bag(self, state: GameState) -> tuple[GameState, int]:
        steps_taken = 0
        if state.battle and state.battle.phase == "fight_menu":
            self.client.press_button("BACK", frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 3)
            state = self._wait_phase({"command_menu"}, timeout=2.0)

        if state.battle and state.battle.phase == "command_menu":
            steps_taken += self._navigate_2x2(state.battle.cursor_index, 1)
            state = self._wait_phase({"bag_menu"}, timeout=3.0)

        return state, steps_taken

    @staticmethod
    def _match_bag_item(
        items: list[BagMenuItemSummary],
        preferred_ids: list[str] | None = None,
        match_any_pokeball: bool = False,
    ) -> BagMenuItemSummary | None:
        if preferred_ids:
            for query in preferred_ids:
                q_norm = query.strip().casefold()
                for entry in items:
                    if entry.quantity <= 0:
                        continue
                    if entry.id.casefold() == q_norm or entry.name.casefold() == q_norm:
                        return entry
                for entry in items:
                    if entry.quantity <= 0:
                        continue
                    if q_norm in entry.id.casefold() or q_norm in entry.name.casefold():
                        return entry
        if match_any_pokeball:
            for entry in items:
                if entry.quantity <= 0:
                    continue
                if entry.id.casefold() != "masterball":
                    return entry
        return None

    def _select_item_in_bag(
        self,
        state: GameState,
        target_pocket: int | None,
        preferred_ids: list[str] | None = None,
        match_any_pokeball: bool = False,
    ) -> tuple[bool, str, BagMenuItemSummary | None, GameState, int]:
        steps_taken = 0
        if state.bag_menu is None:
            return False, "bag_menu_not_open", None, state, steps_taken

        visited_pockets: set[int] = set()
        target_item: BagMenuItemSummary | None = None
        for _ in range(10):
            bm = state.bag_menu
            if bm is None:
                break
            visited_pockets.add(bm.pocket)
            in_desired_pocket = target_pocket is None or bm.pocket == target_pocket
            if in_desired_pocket:
                target_item = self._match_bag_item(
                    bm.items,
                    preferred_ids=preferred_ids,
                    match_any_pokeball=match_any_pokeball,
                )
                if target_item is not None or target_pocket is not None:
                    break
            self.client.press_button("RIGHT", frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 3)
            state = self._enrich_state(self.client.get_state())
            if state.bag_menu and state.bag_menu.pocket in visited_pockets and target_pocket is None:
                break

        if target_item is None or state.bag_menu is None:
            # Close bag cleanly if open
            if state.bag_menu is not None:
                self.client.press_button("BACK", frames=2)
                steps_taken += 1
                time.sleep(self.poll_interval * 3)
                state = self._enrich_state(self.client.get_state())
            return False, "item_not_found_in_bag", None, state, steps_taken

        for _ in range(40):
            bm = state.bag_menu
            if bm is None:
                break
            if bm.cursor_index == target_item.index:
                break
            btn = "DOWN" if target_item.index > bm.cursor_index else "UP"
            self.client.press_button(btn, frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 2)
            state = self._enrich_state(self.client.get_state())

        if state.bag_menu is None or state.bag_menu.cursor_index != target_item.index:
            return False, "failed_to_focus_item_in_bag", target_item, state, steps_taken

        # Open item subcommands ("Usar" / "Cancelar")
        self.client.press_button("USE", frames=3)
        steps_taken += 1
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            time.sleep(self.poll_interval * 2)
            state = self._enrich_state(self.client.get_state())
            if state.mode == "choice" or state.bag_menu is None:
                break

        if state.mode == "choice":
            self.client.press_button("USE", frames=3)
            steps_taken += 1
            time.sleep(self.poll_interval * 4)
            state = self._enrich_state(self.client.get_state())
            # Retry once if letter-by-letter prompt absorbed the first press
            if state.mode == "choice":
                self.client.press_button("USE", frames=3)
                steps_taken += 1
                time.sleep(self.poll_interval * 4)
                state = self._enrich_state(self.client.get_state())

        return True, "item_confirmed", target_item, state, steps_taken

    def battle_throw_ball(self, ball_id: str | None = None) -> SkillResult:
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
                reason="cannot_catch_trainer_pokemon",
                state=state,
            )

        # Verify at least one matching Poké Ball exists before opening the bag
        if state.bag_menu is None:
            ball_items = [
                b for b in state.bag
                if b.quantity > 0 and (b.pocket == 3 or "ball" in b.id.casefold())
            ]
            if ball_id:
                q = ball_id.strip().casefold()
                if not any(
                    q == b.id.casefold() or q == b.name.casefold() or q in b.id.casefold() or q in b.name.casefold()
                    for b in ball_items
                ):
                    return SkillResult(
                        success=False,
                        reason="requested_ball_not_in_bag",
                        state=state,
                        data={"ball_id": ball_id},
                    )
            elif not any(b.id.casefold() != "masterball" for b in ball_items):
                return SkillResult(
                    success=False,
                    reason="no_pokeballs_in_bag",
                    state=state,
                )

        steps_taken = 0
        if state.bag_menu is None:
            state, open_steps = self._open_battle_bag(state)
            steps_taken += open_steps

        if state.bag_menu is None:
            return SkillResult(
                success=False,
                reason=f"expected_bag_menu_got_{state.battle.phase if state.battle else state.mode}",
                steps_taken=steps_taken,
                state=state,
            )

        target_pocket = state.bag_menu.ball_pocket if state.bag_menu.ball_pocket > 0 else 3
        preferred = [ball_id] if ball_id else AUTO_BALL_PRIORITY
        ok, reason, chosen, state, sel_steps = self._select_item_in_bag(
            state,
            target_pocket=target_pocket,
            preferred_ids=preferred,
            match_any_pokeball=(ball_id is None),
        )
        steps_taken += sel_steps
        if not ok or chosen is None:
            return SkillResult(
                success=False,
                reason=reason,
                steps_taken=steps_taken,
                state=state,
                data={"ball_id": ball_id},
            )

        return SkillResult(
            success=True,
            reason="ball_thrown",
            steps_taken=steps_taken,
            state=state,
            data={"ball_id": chosen.id, "ball_name": chosen.name},
        )

    def battle_use_item(self, item_id: str, party_slot: int = 0) -> SkillResult:
        if party_slot < 0 or party_slot > 5:
            return SkillResult(success=False, reason="invalid_party_slot")

        state = self.wait_for_battle_menu(timeout=8.0)
        if state.mode != "battle" or state.battle is None:
            return SkillResult(
                success=False,
                reason=f"not_in_battle_mode_{state.mode}",
                state=state,
            )

        target_pocket: int | None = None
        if state.bag_menu is None:
            q = item_id.strip().casefold()
            match = next(
                (
                    b
                    for b in state.bag
                    if b.quantity > 0
                    and (b.id.casefold() == q or b.name.casefold() == q or q in b.id.casefold() or q in b.name.casefold())
                ),
                None,
            )
            if match is None:
                return SkillResult(
                    success=False,
                    reason="item_not_in_bag",
                    state=state,
                    data={"item_id": item_id},
                )
            target_pocket = match.pocket

        steps_taken = 0
        if state.bag_menu is None:
            state, open_steps = self._open_battle_bag(state)
            steps_taken += open_steps

        if state.bag_menu is None:
            return SkillResult(
                success=False,
                reason=f"expected_bag_menu_got_{state.battle.phase if state.battle else state.mode}",
                steps_taken=steps_taken,
                state=state,
            )

        ok, reason, chosen, state, sel_steps = self._select_item_in_bag(
            state,
            target_pocket=target_pocket,
            preferred_ids=[item_id],
            match_any_pokeball=False,
        )
        steps_taken += sel_steps
        if not ok or chosen is None:
            return SkillResult(
                success=False,
                reason=reason,
                steps_taken=steps_taken,
                state=state,
                data={"item_id": item_id},
            )

        # If using medicine on multi-member party, party_menu opens
        if state.mode == "battle" and state.battle and state.battle.phase == "party_menu":
            state, p_steps = self._select_party_slot(state, party_slot)
            steps_taken += p_steps
            self.client.press_button("USE", frames=3)
            steps_taken += 1
            time.sleep(self.poll_interval * 4)
            state = self._enrich_state(self.client.get_state())

        return SkillResult(
            success=True,
            reason="item_used",
            steps_taken=steps_taken,
            state=state,
            data={"item_id": chosen.id, "item_name": chosen.name, "party_slot": party_slot},
        )
