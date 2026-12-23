from __future__ import annotations

import re
import time
import unicodedata

from anil_bot.bridge_client import BridgeClient
from anil_bot.models import GameState, SkillResult


def _norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).strip().casefold()


class MenuSkills:
    """Out-of-battle Pause Menu, Party, Bag, Save, and Move-Forget skills."""

    def __init__(self, client: BridgeClient, poll_interval: float = 0.04) -> None:
        self.client = client
        self.poll_interval = poll_interval

    def _wait_mode(self, modes: set[str], timeout: float = 2.5) -> GameState:
        deadline = time.monotonic() + timeout
        state = self.client.get_state()
        while time.monotonic() < deadline:
            if state.mode in modes:
                return state
            if "pause_menu" in modes and state.pause_menu is not None:
                return state
            if "party_menu" in modes and state.party_menu is not None:
                return state
            if "bag" in modes and state.bag_menu is not None:
                return state
            if "forget_move" in modes and state.forget_move is not None:
                return state
            time.sleep(self.poll_interval)
            state = self.client.get_state()
        return state

    def _close_to_overworld(self, max_presses: int = 8) -> tuple[GameState, int]:
        steps = 0
        state = self.client.get_state()
        for _ in range(max_presses):
            if state.mode == "overworld":
                return state, steps
            if state.mode in ("dialogue", "item_popup"):
                self.client.press_button("USE", frames=3)
            else:
                self.client.press_button("BACK", frames=3)
            steps += 1
            time.sleep(self.poll_interval * 4)
            state = self.client.get_state()
        return state, steps

    def _open_pause_menu(self) -> tuple[GameState, int]:
        steps = 0
        state = self.client.get_state()
        if state.mode == "pause_menu" or state.pause_menu is not None:
            return state, steps
        if state.mode != "overworld":
            return state, steps
        self.client.press_button("ACTION", frames=4)
        steps += 1
        time.sleep(self.poll_interval * 4)
        state = self._wait_mode({"pause_menu"}, timeout=2.5)
        return state, steps

    def _select_pause_option(self, keywords: tuple[str, ...]) -> tuple[bool, str, GameState, int]:
        state, steps = self._open_pause_menu()
        if state.pause_menu is None:
            return False, f"expected_pause_menu_got_{state.mode}", state, steps

        pm = state.pause_menu
        target_idx: int | None = None
        for idx, label in enumerate(pm.commands):
            nl = _norm(label)
            if any(kw in nl for kw in keywords):
                target_idx = idx
                break
        if target_idx is None:
            state, c_steps = self._close_to_overworld()
            return False, "pause_option_not_found", state, steps + c_steps

        for _ in range(20):
            cur_pm = state.pause_menu
            if cur_pm is None or cur_pm.cursor_index == target_idx:
                break
            btn = "DOWN" if target_idx > cur_pm.cursor_index else "UP"
            self.client.press_button(btn, frames=2)
            steps += 1
            time.sleep(self.poll_interval * 2)
            state = self.client.get_state()

        self.client.press_button("USE", frames=4)
        steps += 1
        time.sleep(self.poll_interval * 5)
        state = self.client.get_state()
        return True, "selected", state, steps

    @staticmethod
    def _find_choice_index(commands: list[str], keywords: tuple[str, ...]) -> int | None:
        for idx, label in enumerate(commands):
            nl = _norm(label)
            if any(kw in nl for kw in keywords):
                return idx
        return None

    def _select_choice_at(self, state: GameState, target_idx: int) -> tuple[GameState, int]:
        steps = 0
        choices = state.dialogue.choices
        default_idx = choices.default if choices else 0
        delta = target_idx - default_idx
        btn = "DOWN" if delta > 0 else "UP"
        for _ in range(abs(delta)):
            self.client.press_button(btn, frames=2)
            steps += 1
            time.sleep(self.poll_interval * 2)
        self.client.press_button("USE", frames=4)
        steps += 1
        time.sleep(self.poll_interval * 4)
        return self.client.get_state(), steps

    def _move_party_cursor(self, state: GameState, target_slot: int) -> tuple[GameState, int]:
        steps = 0
        if state.party_menu is None:
            for _ in range(target_slot):
                self.client.press_button("RIGHT", frames=2)
                steps += 1
                time.sleep(self.poll_interval * 2)
            return self.client.get_state(), steps

        for _ in range(12):
            pm = state.party_menu
            if pm is None or pm.cursor_index == target_slot:
                break
            btn = "RIGHT" if target_slot > pm.cursor_index else "LEFT"
            self.client.press_button(btn, frames=2)
            steps += 1
            time.sleep(self.poll_interval * 2)
            state = self.client.get_state()
        return state, steps

    def swap_party_lead(self, party_slot: int) -> SkillResult:
        if party_slot < 1 or party_slot > 5:
            return SkillResult(success=False, reason="invalid_party_slot")

        state = self.client.get_state()
        if state.mode != "overworld":
            return SkillResult(
                success=False,
                reason=f"cannot_swap_lead_in_mode_{state.mode}",
                state=state,
            )
        if state.party and party_slot >= len(state.party):
            return SkillResult(
                success=False,
                reason="party_slot_empty",
                state=state,
                data={"party_slot": party_slot, "party_size": len(state.party)},
            )

        ok, reason, state, steps = self._select_pause_option(("pokemon", "equipo"))
        if not ok:
            return SkillResult(success=False, reason=reason, steps_taken=steps, state=state)

        state = self._wait_mode({"party_menu"}, timeout=2.5)
        if state.party_menu is None and state.mode != "party_menu":
            state, c_steps = self._close_to_overworld()
            return SkillResult(
                success=False,
                reason=f"expected_party_menu_got_{state.mode}",
                steps_taken=steps + c_steps,
                state=state,
            )

        state, m_steps = self._move_party_cursor(state, party_slot)
        steps += m_steps
        self.client.press_button("USE", frames=4)
        steps += 1
        time.sleep(self.poll_interval * 4)
        state = self._wait_mode({"choice"}, timeout=2.0)

        if state.mode != "choice" or state.dialogue.choices is None:
            state, c_steps = self._close_to_overworld()
            return SkillResult(
                success=False,
                reason="party_commands_not_opened",
                steps_taken=steps + c_steps,
                state=state,
            )

        sw_idx = self._find_choice_index(state.dialogue.choices.commands, ("cambiar", "mover", "switch"))
        if sw_idx is None:
            state, c_steps = self._close_to_overworld()
            return SkillResult(
                success=False,
                reason="switch_option_not_found",
                steps_taken=steps + c_steps,
                state=state,
                data={"commands": state.dialogue.choices.commands},
            )

        state, ch_steps = self._select_choice_at(state, sw_idx)
        steps += ch_steps
        state = self._wait_mode({"party_menu"}, timeout=2.0)
        state, m2_steps = self._move_party_cursor(state, 0)
        steps += m2_steps
        self.client.press_button("USE", frames=4)
        steps += 1
        time.sleep(self.poll_interval * 5)

        state, c_steps = self._close_to_overworld()
        steps += c_steps
        return SkillResult(
            success=True,
            reason="party_lead_swapped",
            steps_taken=steps,
            state=state,
            data={"party_slot": party_slot},
        )

    def use_bag_item_out_of_battle(
        self,
        item_id: str,
        party_slot: int | None = None,
        action: str = "use",
    ) -> SkillResult:
        state = self.client.get_state()
        if state.mode != "overworld":
            return SkillResult(
                success=False,
                reason=f"cannot_open_bag_in_mode_{state.mode}",
                state=state,
            )

        q = _norm(item_id)
        bag_match = next(
            (
                b
                for b in state.bag
                if b.quantity > 0 and (_norm(b.id) == q or _norm(b.name) == q or q in _norm(b.id) or q in _norm(b.name))
            ),
            None,
        )
        if bag_match is None:
            return SkillResult(
                success=False,
                reason="item_not_in_bag",
                state=state,
                data={"item_id": item_id},
            )

        ok, reason, state, steps = self._select_pause_option(("mochila", "bag"))
        if not ok:
            return SkillResult(success=False, reason=reason, steps_taken=steps, state=state)

        state = self._wait_mode({"bag"}, timeout=2.5)
        if state.bag_menu is None:
            state, c_steps = self._close_to_overworld()
            return SkillResult(
                success=False,
                reason=f"expected_bag_got_{state.mode}",
                steps_taken=steps + c_steps,
                state=state,
            )

        # Switch to item's pocket
        target_pocket = bag_match.pocket
        for _ in range(10):
            if state.bag_menu is None or state.bag_menu.pocket == target_pocket:
                break
            self.client.press_button("RIGHT", frames=2)
            steps += 1
            time.sleep(self.poll_interval * 3)
            state = self.client.get_state()

        if state.bag_menu is None or state.bag_menu.pocket != target_pocket:
            state, c_steps = self._close_to_overworld()
            return SkillResult(
                success=False,
                reason="target_pocket_not_reached",
                steps_taken=steps + c_steps,
                state=state,
            )

        target_item = next(
            (
                it
                for it in state.bag_menu.items
                if it.quantity > 0 and (_norm(it.id) == q or _norm(it.name) == q or q in _norm(it.id) or q in _norm(it.name))
            ),
            None,
        )
        if target_item is None:
            state, c_steps = self._close_to_overworld()
            return SkillResult(
                success=False,
                reason="item_not_found_in_pocket",
                steps_taken=steps + c_steps,
                state=state,
                data={"item_id": item_id, "pocket": target_pocket},
            )

        for _ in range(40):
            bm = state.bag_menu
            if bm is None or bm.cursor_index == target_item.index:
                break
            btn = "DOWN" if target_item.index > bm.cursor_index else "UP"
            self.client.press_button(btn, frames=2)
            steps += 1
            time.sleep(self.poll_interval * 2)
            state = self.client.get_state()

        self.client.press_button("USE", frames=4)
        steps += 1
        time.sleep(self.poll_interval * 4)
        state = self._wait_mode({"choice", "dialogue", "item_popup"}, timeout=2.0)

        if state.mode == "choice" and state.dialogue.choices is not None:
            cmds = state.dialogue.choices.commands
            if action == "give":
                opt_idx = self._find_choice_index(cmds, ("dar", "give"))
            else:
                opt_idx = self._find_choice_index(cmds, ("usar", "use", "ensenar", "enseñar", "abrir"))
                if opt_idx is None:
                    # Fallback to first option that isn't give/toss/register/cancel
                    for idx, lbl in enumerate(cmds):
                        nl = _norm(lbl)
                        if not any(bad in nl for bad in ("dar", "tirar", "cancelar", "cerrar", "registrar")):
                            opt_idx = idx
                            break
            if opt_idx is None:
                state, c_steps = self._close_to_overworld()
                return SkillResult(
                    success=False,
                    reason=f"bag_action_{action}_not_available",
                    steps_taken=steps + c_steps,
                    state=state,
                    data={"commands": cmds},
                )
            state, ch_steps = self._select_choice_at(state, opt_idx)
            steps += ch_steps

        # Wait briefly to see if a party screen opened for selecting the target Pokémon
        state = self._wait_mode({"party_menu", "dialogue", "item_popup", "choice", "overworld"}, timeout=2.0)
        if state.mode == "party_menu" or state.party_menu is not None:
            slot = 0 if party_slot is None else party_slot
            state, m_steps = self._move_party_cursor(state, slot)
            steps += m_steps
            self.client.press_button("USE", frames=4)
            steps += 1
            time.sleep(self.poll_interval * 4)
            state = self.client.get_state()

        # Handle possible confirmation (e.g. replacing held item) and resulting dialogue
        for _ in range(10):
            if state.mode == "choice" and state.dialogue.choices is not None:
                yes_idx = self._find_choice_index(state.dialogue.choices.commands, ("si", "yes", "cambiar"))
                state, ch_steps = self._select_choice_at(state, yes_idx if yes_idx is not None else 0)
                steps += ch_steps
                continue
            if state.mode in ("dialogue", "item_popup"):
                self.client.press_button("USE", frames=3)
                steps += 1
                time.sleep(self.poll_interval * 4)
                state = self.client.get_state()
                continue
            break

        state, c_steps = self._close_to_overworld()
        steps += c_steps
        return SkillResult(
            success=True,
            reason=f"bag_item_{action}_done",
            steps_taken=steps,
            state=state,
            data={"item_id": target_item.id, "item_name": target_item.name, "action": action, "party_slot": party_slot},
        )

    def save_game(self) -> SkillResult:
        state = self.client.get_state()
        if state.mode != "overworld":
            return SkillResult(
                success=False,
                reason=f"cannot_save_in_mode_{state.mode}",
                state=state,
            )

        ok, reason, state, steps = self._select_pause_option(("guardar", "save"))
        if not ok:
            return SkillResult(success=False, reason=reason, steps_taken=steps, state=state)

        for _ in range(12):
            if state.mode == "overworld":
                break
            if state.mode == "choice" and state.dialogue.choices is not None:
                yes_idx = self._find_choice_index(state.dialogue.choices.commands, ("si", "yes"))
                state, ch_steps = self._select_choice_at(state, yes_idx if yes_idx is not None else 0)
                steps += ch_steps
                continue
            if state.mode in ("dialogue", "item_popup"):
                self.client.press_button("USE", frames=3)
                steps += 1
                time.sleep(self.poll_interval * 4)
                state = self.client.get_state()
                continue
            time.sleep(self.poll_interval * 3)
            state = self.client.get_state()

        state, c_steps = self._close_to_overworld()
        steps += c_steps
        return SkillResult(
            success=(state.mode == "overworld"),
            reason="game_saved" if state.mode == "overworld" else f"save_left_in_mode_{state.mode}",
            steps_taken=steps,
            state=state,
        )

    def choose_move_to_forget(self, slot: int) -> SkillResult:
        if slot < -1 or slot > 3:
            return SkillResult(success=False, reason="invalid_forget_slot")

        state = self.client.get_state()
        if state.mode != "forget_move" or state.forget_move is None:
            return SkillResult(
                success=False,
                reason=f"not_in_forget_move_mode_{state.mode}",
                state=state,
            )

        steps = 0
        if slot == -1:
            self.client.press_button("BACK", frames=4)
            steps += 1
            time.sleep(self.poll_interval * 4)
            after = self.client.get_state()
            return SkillResult(
                success=True,
                reason="kept_existing_moves",
                steps_taken=steps,
                state=after,
                data={"slot": -1},
            )

        for _ in range(10):
            fm = state.forget_move
            if fm is None or fm.cursor_index == slot:
                break
            btn = "DOWN" if slot > fm.cursor_index else "UP"
            self.client.press_button(btn, frames=2)
            steps += 1
            time.sleep(self.poll_interval * 2)
            state = self.client.get_state()

        self.client.press_button("USE", frames=4)
        steps += 1
        time.sleep(self.poll_interval * 5)
        after = self.client.get_state()
        return SkillResult(
            success=True,
            reason="forgot_move_slot",
            steps_taken=steps,
            state=after,
            data={"slot": slot},
        )
