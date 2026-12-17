from __future__ import annotations

import time

from anil_bot.bridge_client import BridgeClient
from anil_bot.models import DirectionName, GameState, MapGrid, SkillResult
from anil_bot.pathfinding import compute_reachable, find_path, find_path_adjacent

DIR_TO_NAME: dict[str, str] = {
    "UP": "up",
    "DOWN": "down",
    "LEFT": "left",
    "RIGHT": "right",
}

DIR_DELTA: dict[str, tuple[int, int]] = {
    "UP": (0, -1),
    "DOWN": (0, 1),
    "LEFT": (-1, 0),
    "RIGHT": (1, 0),
}


class BasicSkills:
    """Mineflayer-style basic movement & interaction primitives over BridgeClient."""

    def __init__(self, client: BridgeClient, poll_interval: float = 0.04) -> None:
        self.client = client
        self.poll_interval = poll_interval

    def get_state(self) -> GameState:
        return self.client.get_state()

    def press_button(self, button: str, frames: int = 4) -> SkillResult:
        self.client.press_button(button, frames=frames)
        time.sleep(min(0.25, self.poll_interval * max(1, frames)))
        state = self.client.get_state()
        return SkillResult(success=True, reason="pressed", state=state, data={"button": button, "frames": frames})

    def _wait_until_settled(self, timeout: float = 1.0) -> GameState:
        deadline = time.monotonic() + timeout
        state = self.client.get_state()
        while time.monotonic() < deadline:
            if state.mode != "overworld" or state.player is None or not state.player.moving:
                return state
            time.sleep(self.poll_interval)
            state = self.client.get_state()
        return state

    def turn(self, direction: DirectionName) -> SkillResult:
        state = self.client.get_state()
        if state.mode != "overworld" or state.player is None:
            return SkillResult(
                success=False,
                reason=f"cannot_turn_in_mode_{state.mode}",
                state=state,
            )
        target_name = DIR_TO_NAME[direction]
        if state.player.dir_name == target_name:
            return SkillResult(success=True, reason="already_facing", state=state)

        self.client.press_button(direction, frames=2)
        time.sleep(self.poll_interval * 3)
        after = self.client.get_state()
        return SkillResult(
            success=True,
            reason="turned",
            state=after,
            data={"direction": direction},
        )

    def step(self, direction: DirectionName, wait_timeout: float = 1.2) -> SkillResult:
        state = self._wait_until_settled(timeout=0.5)
        if state.mode != "overworld" or state.player is None:
            return SkillResult(
                success=False,
                reason=f"cannot_step_in_mode_{state.mode}",
                state=state,
            )

        start_map = state.player.map_id
        start_pos = (state.player.x, state.player.y)

        self.client.press_button(direction, frames=8)
        deadline = time.monotonic() + wait_timeout
        moved = False

        while time.monotonic() < deadline:
            time.sleep(self.poll_interval)
            cur = self.client.get_state()
            if cur.mode != "overworld" or cur.player is None:
                return SkillResult(
                    success=moved,
                    reason=f"interrupted_by_{cur.mode}",
                    steps_taken=1 if moved else 0,
                    state=cur,
                )
            if cur.player.map_id != start_map:
                return SkillResult(
                    success=True,
                    reason="map_changed",
                    steps_taken=1,
                    state=cur,
                )
            cur_pos = (cur.player.x, cur.player.y)
            if cur_pos != start_pos:
                moved = True
                if not cur.player.moving:
                    return SkillResult(
                        success=True,
                        reason="stepped",
                        steps_taken=1,
                        state=cur,
                    )

        final_state = self.client.get_state()
        if final_state.player and (final_state.player.x, final_state.player.y) != start_pos:
            return SkillResult(success=True, reason="stepped", steps_taken=1, state=final_state)
        return SkillResult(success=False, reason="blocked", steps_taken=0, state=final_state)

    @staticmethod
    def _blocked_warp_tiles(
        grid: MapGrid,
        target: tuple[int, int] | None = None,
    ) -> set[tuple[int, int]]:
        blocked: set[tuple[int, int]] = set()
        for ev in grid.events:
            if not ev.is_warp or ev.trigger not in (1, 2):
                continue
            pos = (ev.x, ev.y)
            if target is not None and pos == target:
                continue
            blocked.add(pos)
        return blocked

    def walk_to(
        self,
        target_x: int,
        target_y: int,
        max_steps: int = 60,
        radius: int = 18,
        avoid_warps: bool = False,
    ) -> SkillResult:
        state = self._wait_until_settled(timeout=0.5)
        if state.mode != "overworld" or state.player is None:
            return SkillResult(
                success=False,
                reason=f"cannot_walk_in_mode_{state.mode}",
                state=state,
            )

        start_map = state.player.map_id
        steps_taken = 0
        consecutive_blocked = 0

        for _ in range(max_steps):
            state = self.client.get_state()
            if state.mode != "overworld" or state.player is None:
                return SkillResult(
                    success=False,
                    reason=f"interrupted_by_{state.mode}",
                    steps_taken=steps_taken,
                    state=state,
                )
            if state.player.map_id != start_map:
                return SkillResult(
                    success=True,
                    reason="map_changed",
                    steps_taken=steps_taken,
                    state=state,
                )
            cur_pos = (state.player.x, state.player.y)
            if cur_pos == (target_x, target_y):
                return SkillResult(
                    success=True,
                    reason="arrived",
                    steps_taken=steps_taken,
                    state=state,
                )

            grid = self.client.get_map_grid(radius=radius)
            blocked = self._blocked_warp_tiles(grid, (target_x, target_y)) if avoid_warps else set()
            path = find_path(grid, cur_pos, (target_x, target_y), blocked=blocked or None)
            if not path and blocked:
                # Allow crossing a warp only if target is directly adjacent (distance <= 1) to that warp
                near_target = any(
                    abs(bx - target_x) + abs(by - target_y) <= 1 for bx, by in blocked
                )
                if near_target:
                    path = find_path(grid, cur_pos, (target_x, target_y))
            if not path:
                return SkillResult(
                    success=False,
                    reason="no_path",
                    steps_taken=steps_taken,
                    state=state,
                )

            step_res = self.step(path[0])  # type: ignore[arg-type]
            if step_res.reason == "map_changed":
                return SkillResult(
                    success=True,
                    reason="map_changed",
                    steps_taken=steps_taken + 1,
                    state=step_res.state,
                )
            if step_res.reason.startswith("interrupted_by_"):
                return SkillResult(
                    success=False,
                    reason=step_res.reason,
                    steps_taken=steps_taken + step_res.steps_taken,
                    state=step_res.state,
                )
            if step_res.success:
                steps_taken += 1
                consecutive_blocked = 0
            else:
                consecutive_blocked += 1
                if consecutive_blocked >= 2:
                    return SkillResult(
                        success=False,
                        reason="blocked",
                        steps_taken=steps_taken,
                        state=step_res.state,
                    )

        final_state = self.client.get_state()
        arrived = (
            final_state.player is not None
            and (final_state.player.x, final_state.player.y) == (target_x, target_y)
        )
        return SkillResult(
            success=arrived,
            reason="arrived" if arrived else "max_steps_reached",
            steps_taken=steps_taken,
            state=final_state,
        )

    def walk_towards(
        self,
        target_x: int,
        target_y: int,
        max_steps: int = 60,
        radius: int = 18,
        avoid_warps: bool = True,
    ) -> SkillResult:
        """Walk toward (target_x, target_y) even when outside the local MapGrid window."""
        state = self._wait_until_settled(timeout=0.5)
        if state.mode != "overworld" or state.player is None:
            return SkillResult(
                success=False,
                reason=f"cannot_walk_in_mode_{state.mode}",
                state=state,
            )

        start_map = state.player.map_id
        remaining_steps = max_steps
        total_steps = 0

        for _segment in range(5):
            if remaining_steps <= 0:
                break
            cur_state = self.client.get_state()
            if cur_state.mode != "overworld" or cur_state.player is None:
                return SkillResult(
                    success=False,
                    reason=f"interrupted_by_{cur_state.mode}",
                    steps_taken=total_steps,
                    state=cur_state,
                )
            if cur_state.player.map_id != start_map:
                return SkillResult(
                    success=True,
                    reason="map_changed",
                    steps_taken=total_steps,
                    state=cur_state,
                )

            cur_pos = (cur_state.player.x, cur_state.player.y)
            cur_dist = abs(cur_pos[0] - target_x) + abs(cur_pos[1] - target_y)
            if cur_pos == (target_x, target_y):
                return SkillResult(
                    success=True,
                    reason="arrived",
                    steps_taken=total_steps,
                    state=cur_state,
                )

            grid = self.client.get_map_grid(radius=radius)
            blocked = self._blocked_warp_tiles(grid, (target_x, target_y)) if avoid_warps else set()
            direct = find_path(grid, cur_pos, (target_x, target_y), blocked=blocked or None)
            if direct is not None:
                res = self.walk_to(
                    target_x,
                    target_y,
                    max_steps=remaining_steps,
                    radius=radius,
                    avoid_warps=avoid_warps,
                )
                total_steps += res.steps_taken
                return SkillResult(
                    success=res.success,
                    reason=res.reason,
                    steps_taken=total_steps,
                    state=res.state,
                    data={"target": [target_x, target_y]},
                )

            reachable, _frontiers = compute_reachable(grid, cur_pos, blocked=blocked or None)
            candidates = reachable - {cur_pos}
            if not candidates and blocked:
                reachable, _frontiers = compute_reachable(grid, cur_pos)
                candidates = reachable - {cur_pos}

            if cur_dist <= 1 and (target_x, target_y) not in reachable:
                return SkillResult(
                    success=True,
                    reason="arrived_adjacent",
                    steps_taken=total_steps,
                    state=cur_state,
                    data={"target": [target_x, target_y], "distance_remaining": cur_dist},
                )

            if not candidates:
                return SkillResult(
                    success=total_steps > 0,
                    reason="partial_progress" if total_steps > 0 else "no_progress",
                    steps_taken=total_steps,
                    state=cur_state,
                    data={"target": [target_x, target_y], "distance_remaining": cur_dist},
                )

            best_tile = min(
                candidates,
                key=lambda p: (
                    abs(p[0] - target_x) + abs(p[1] - target_y),
                    -(abs(p[0] - cur_pos[0]) + abs(p[1] - cur_pos[1])),
                ),
            )
            best_dist = abs(best_tile[0] - target_x) + abs(best_tile[1] - target_y)
            if best_dist >= cur_dist:
                if cur_dist <= 1:
                    return SkillResult(
                        success=True,
                        reason="arrived_adjacent",
                        steps_taken=total_steps,
                        state=cur_state,
                        data={"target": [target_x, target_y], "distance_remaining": cur_dist},
                    )
                return SkillResult(
                    success=total_steps > 0,
                    reason="partial_progress" if total_steps > 0 else "no_progress",
                    steps_taken=total_steps,
                    state=cur_state,
                    data={"target": [target_x, target_y], "distance_remaining": cur_dist},
                )

            seg_res = self.walk_to(
                best_tile[0],
                best_tile[1],
                max_steps=remaining_steps,
                radius=radius,
                avoid_warps=avoid_warps,
            )
            total_steps += seg_res.steps_taken
            remaining_steps -= seg_res.steps_taken
            if seg_res.reason == "map_changed":
                return SkillResult(
                    success=True,
                    reason="map_changed",
                    steps_taken=total_steps,
                    state=seg_res.state,
                )
            if seg_res.reason.startswith("interrupted_by_"):
                return SkillResult(
                    success=False,
                    reason=seg_res.reason,
                    steps_taken=total_steps,
                    state=seg_res.state,
                )
            if not seg_res.success and seg_res.steps_taken == 0:
                break

        final_state = self.client.get_state()
        rem_dist = (
            abs(final_state.player.x - target_x) + abs(final_state.player.y - target_y)
            if final_state.player
            else None
        )
        return SkillResult(
            success=(rem_dist == 0),
            reason="arrived" if rem_dist == 0 else ("partial_progress" if total_steps > 0 else "no_progress"),
            steps_taken=total_steps,
            state=final_state,
            data={"target": [target_x, target_y], "distance_remaining": rem_dist},
        )

    def enter_warp(self, event_id: int, max_steps: int = 40) -> SkillResult:
        state = self._wait_until_settled(timeout=0.5)
        if state.mode != "overworld" or state.player is None:
            return SkillResult(
                success=False,
                reason=f"cannot_enter_warp_in_mode_{state.mode}",
                state=state,
            )

        start_map = state.player.map_id
        grid = self.client.get_map_grid(radius=20)
        target_ev = next((ev for ev in grid.events if ev.id == event_id), None)
        if target_ev is None:
            return SkillResult(
                success=False,
                reason="event_not_found",
                state=state,
                data={"event_id": event_id},
            )

        walk_res = self.walk_to(target_ev.x, target_ev.y, max_steps=max_steps)
        if walk_res.reason == "map_changed" or (
            walk_res.state and walk_res.state.player and walk_res.state.player.map_id != start_map
        ):
            return SkillResult(
                success=True,
                reason="map_changed",
                steps_taken=walk_res.steps_taken,
                state=walk_res.state,
                data={"event_id": event_id, "event_name": target_ev.name},
            )

        if walk_res.success:
            self.client.press_button("USE", frames=4)
            time.sleep(self.poll_interval * 5)
            after = self.client.get_state()
            reason = (
                "map_changed"
                if (after.player and after.player.map_id != start_map)
                else "warp_activated"
            )
            return SkillResult(
                success=True,
                reason=reason,
                steps_taken=walk_res.steps_taken,
                state=after,
                data={"event_id": event_id, "event_name": target_ev.name},
            )

        if walk_res.reason != "no_path":
            return SkillResult(
                success=False,
                reason=walk_res.reason,
                steps_taken=walk_res.steps_taken,
                state=walk_res.state,
                data={"event_id": event_id},
            )

        # Solid door/warp tile: walk adjacent, face it, and step into it
        cur_pos = (state.player.x, state.player.y)
        adj_result = find_path_adjacent(
            grid,
            cur_pos,
            (target_ev.x, target_ev.y),
            blocked={(target_ev.x, target_ev.y)},
            allow_counter=False,
        )
        if adj_result is None:
            return SkillResult(
                success=False,
                reason="warp_unreachable",
                state=state,
                data={"event_id": event_id},
            )

        path, face_dir = adj_result
        steps_taken = 0
        if path:
            adj_x, adj_y = cur_pos
            for s in path:
                dx, dy = DIR_DELTA[s]
                adj_x += dx
                adj_y += dy
            adj_walk = self.walk_to(adj_x, adj_y, max_steps=max_steps)
            steps_taken = adj_walk.steps_taken
            if not adj_walk.success:
                return SkillResult(
                    success=False,
                    reason=adj_walk.reason,
                    steps_taken=steps_taken,
                    state=adj_walk.state,
                    data={"event_id": event_id},
                )

        self.turn(face_dir)  # type: ignore[arg-type]
        step_res = self.step(face_dir)  # type: ignore[arg-type]
        steps_taken += step_res.steps_taken
        after = step_res.state or self.client.get_state()
        if after.player and after.player.map_id != start_map:
            return SkillResult(
                success=True,
                reason="map_changed",
                steps_taken=steps_taken,
                state=after,
                data={"event_id": event_id, "event_name": target_ev.name},
            )

        if after.mode == "overworld":
            self.client.press_button("USE", frames=4)
            time.sleep(self.poll_interval * 5)
            after = self.client.get_state()

        changed = bool(after.player and after.player.map_id != start_map)
        return SkillResult(
            success=changed or after.mode != "overworld",
            reason="map_changed" if changed else f"after_warp_{after.mode}",
            steps_taken=steps_taken,
            state=after,
            data={"event_id": event_id, "event_name": target_ev.name},
        )

    def interact_event(self, event_id: int, max_steps: int = 40) -> SkillResult:
        state = self._wait_until_settled(timeout=0.5)
        if state.mode != "overworld" or state.player is None:
            return SkillResult(
                success=False,
                reason=f"cannot_interact_in_mode_{state.mode}",
                state=state,
            )

        grid = self.client.get_map_grid(radius=20)
        target_ev = next((ev for ev in grid.events if ev.id == event_id), None)
        if target_ev is None:
            return SkillResult(
                success=False,
                reason="event_not_found",
                state=state,
                data={"event_id": event_id},
            )

        if target_ev.is_warp and target_ev.trigger == 1:
            return self.enter_warp(event_id, max_steps=max_steps)

        cur_pos = (state.player.x, state.player.y)
        adj_result = find_path_adjacent(
            grid,
            cur_pos,
            (target_ev.x, target_ev.y),
            blocked={(target_ev.x, target_ev.y)},
            allow_counter=True,
        )
        if adj_result is None:
            return SkillResult(
                success=False,
                reason="event_unreachable",
                state=state,
                data={"event_id": event_id},
            )

        path, face_dir = adj_result
        steps_taken = 0
        if path:
            adj_x, adj_y = cur_pos
            for s in path:
                dx, dy = DIR_DELTA[s]
                adj_x += dx
                adj_y += dy
            walk_res = self.walk_to(adj_x, adj_y, max_steps=max_steps)
            steps_taken = walk_res.steps_taken
            if not walk_res.success:
                return SkillResult(
                    success=False,
                    reason=walk_res.reason,
                    steps_taken=steps_taken,
                    state=walk_res.state,
                    data={"event_id": event_id},
                )

        self.turn(face_dir)  # type: ignore[arg-type]
        self.client.press_button("USE", frames=4)
        time.sleep(self.poll_interval * 5)
        after = self.client.get_state()
        return SkillResult(
            success=True,
            reason="interacted",
            steps_taken=steps_taken,
            state=after,
            data={"event_id": event_id, "event_name": target_ev.name},
        )

    def advance_dialogue(self, max_presses: int = 30) -> SkillResult:
        texts: list[str] = []
        state = self.client.get_state()
        if state.dialogue.text and state.dialogue.text not in texts:
            texts.append(state.dialogue.text)

        if state.mode == "choice":
            return SkillResult(
                success=True,
                reason="reached_choice",
                state=state,
                data={
                    "texts": texts,
                    "choices": state.dialogue.choices.model_dump() if state.dialogue.choices else None,
                },
            )

        if state.mode not in ("dialogue", "item_popup"):
            return SkillResult(
                success=True,
                reason="no_active_dialogue",
                state=state,
                data={"texts": texts},
            )

        presses = 0
        while state.mode in ("dialogue", "item_popup") and presses < max_presses:
            self.client.press_button("USE", frames=4)
            presses += 1
            time.sleep(self.poll_interval * 4)
            state = self.client.get_state()
            if state.dialogue.text and state.dialogue.text not in texts:
                texts.append(state.dialogue.text)

        if state.mode == "choice":
            reason = "reached_choice"
            ok = True
        elif state.mode not in ("dialogue", "item_popup"):
            reason = "dialogue_finished"
            ok = True
        else:
            reason = "max_presses_reached"
            ok = False

        return SkillResult(
            success=ok,
            reason=reason,
            steps_taken=presses,
            state=state,
            data={
                "texts": texts,
                "choices": state.dialogue.choices.model_dump() if state.dialogue.choices else None,
            },
        )

    def select_choice(self, index: int) -> SkillResult:
        state = self.client.get_state()
        choices = state.dialogue.choices
        if state.mode != "choice" or choices is None:
            return SkillResult(
                success=False,
                reason=f"no_active_choice_in_mode_{state.mode}",
                state=state,
            )
        if index < 0 or index >= len(choices.commands):
            return SkillResult(
                success=False,
                reason="choice_index_out_of_range",
                state=state,
                data={"index": index, "commands": choices.commands},
            )

        delta = index - choices.default
        nav_btn = "DOWN" if delta > 0 else "UP"
        for _ in range(abs(delta)):
            self.client.press_button(nav_btn, frames=2)
            time.sleep(self.poll_interval * 3)

        self.client.press_button("USE", frames=4)
        presses = 1
        time.sleep(self.poll_interval * 4)
        after = self.client.get_state()

        # Retry USE up to 2 times if letter-by-letter text absorbed the first confirmation (e.g. PokeMart pbConfirm)
        retries = 0
        while (
            retries < 2
            and after.mode == "choice"
            and after.dialogue.choices is not None
            and after.dialogue.choices.commands == choices.commands
        ):
            self.client.press_button("USE", frames=4)
            presses += 1
            retries += 1
            time.sleep(self.poll_interval * 4)
            after = self.client.get_state()

        return SkillResult(
            success=True,
            reason="choice_selected",
            steps_taken=abs(delta) + presses,
            state=after,
            data={"selected_index": index, "selected_label": choices.commands[index]},
        )

    def mart_buy(self, item_index: int, quantity: int = 1) -> SkillResult:
        state = self.client.get_state()
        if state.mode != "mart" or state.mart is None or state.mart.phase != "buy_list":
            return SkillResult(
                success=False,
                reason=f"not_in_mart_buy_list_{state.mode}",
                state=state,
            )
        if state.mart.stock and item_index >= len(state.mart.stock):
            return SkillResult(
                success=False,
                reason="mart_item_index_out_of_range",
                state=state,
                data={"item_index": item_index, "stock_len": len(state.mart.stock)},
            )

        steps_taken = 0
        delta = item_index - state.mart.cursor_index
        nav_btn = "DOWN" if delta > 0 else "UP"
        for _ in range(abs(delta)):
            self.client.press_button(nav_btn, frames=2)
            steps_taken += 1
            time.sleep(self.poll_interval * 3)

        self.client.press_button("USE", frames=4)
        steps_taken += 1
        time.sleep(self.poll_interval * 5)
        cur = self.client.get_state()

        if cur.mode == "mart" and cur.mart and cur.mart.phase == "quantity":
            target_qty = max(1, quantity)
            if cur.mart.max_quantity and cur.mart.max_quantity > 0:
                target_qty = min(target_qty, cur.mart.max_quantity)
            rem = target_qty - 1
            while rem >= 10:
                self.client.press_button("RIGHT", frames=2)
                steps_taken += 1
                rem -= 10
                time.sleep(self.poll_interval * 2)
            for _ in range(rem):
                self.client.press_button("UP", frames=2)
                steps_taken += 1
                time.sleep(self.poll_interval * 2)
            self.client.press_button("USE", frames=4)
            steps_taken += 1
            time.sleep(self.poll_interval * 5)
            cur = self.client.get_state()

        if cur.mode == "choice" and cur.dialogue.choices:
            sel = self.select_choice(0)
            steps_taken += sel.steps_taken
            cur = sel.state or self.client.get_state()

        if cur.mode in ("dialogue", "item_popup"):
            dlg = self.advance_dialogue(max_presses=10)
            steps_taken += dlg.steps_taken
            cur = dlg.state or self.client.get_state()

        return SkillResult(
            success=True,
            reason="mart_bought",
            steps_taken=steps_taken,
            state=cur,
            data={"item_index": item_index, "quantity": quantity},
        )

    def mart_exit(self, max_steps: int = 10) -> SkillResult:
        state = self.client.get_state()
        steps_taken = 0
        for _ in range(max_steps):
            if state.mode == "overworld":
                return SkillResult(
                    success=True,
                    reason="mart_exited",
                    steps_taken=steps_taken,
                    state=state,
                )
            if state.mode in ("dialogue", "item_popup"):
                dlg = self.advance_dialogue(max_presses=10)
                steps_taken += dlg.steps_taken
                state = dlg.state or self.client.get_state()
                continue
            if state.mode == "choice" and state.dialogue.choices:
                last_idx = max(0, len(state.dialogue.choices.commands) - 1)
                sel = self.select_choice(last_idx)
                steps_taken += sel.steps_taken
                state = sel.state or self.client.get_state()
                continue
            if state.mode == "mart":
                self.client.press_button("BACK", frames=4)
                steps_taken += 1
                time.sleep(self.poll_interval * 5)
                state = self.client.get_state()
                continue
            break

        return SkillResult(
            success=(state.mode == "overworld"),
            reason="mart_exited" if state.mode == "overworld" else f"still_in_mode_{state.mode}",
            steps_taken=steps_taken,
            state=state,
        )
