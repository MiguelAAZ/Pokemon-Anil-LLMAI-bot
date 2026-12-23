from __future__ import annotations

import json
import time
from typing import Any

from anil_bot.agent.memory import AgentInbox, AgentMemory
from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import GameState
from anil_bot.pathfinding import compute_reachable, find_path_adjacent, render_ascii_map
from anil_bot.skills.basic import BasicSkills
from anil_bot.skills.battle import BattleSkills
from anil_bot.skills.menu import MenuSkills

READ_ONLY_TOOLS = {
    "get_state",
    "get_map_grid",
    "battle_status",
    "search_guide",
    "update_goal",
}

TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "get_state",
        "description": "Read the current structured game state (mode, player coords, party, dialogue, events, battle).",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "get_map_grid",
        "description": "Read local passability bitmasks, terrain tags, and events around the player for navigation.",
        "parameters": {
            "type": "object",
            "properties": {
                "radius": {"type": "integer", "description": "Grid radius from 1 to 25 (default 15)."}
            },
        },
    },
    {
        "type": "function",
        "name": "walk_to",
        "description": "Pathfind with A* and walk to (x, y) on the current map.",
        "parameters": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "Target X tile coordinate."},
                "y": {"type": "integer", "description": "Target Y tile coordinate."},
                "max_steps": {"type": "integer", "description": "Maximum steps (default 60)."},
            },
            "required": ["x", "y"],
        },
    },
    {
        "type": "function",
        "name": "walk_towards",
        "description": "Walk toward distant coordinates (x, y) on the current map even if outside the local 18-tile grid, avoiding accidental doors/warps.",
        "parameters": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "Target X tile coordinate."},
                "y": {"type": "integer", "description": "Target Y tile coordinate."},
                "max_steps": {"type": "integer", "description": "Maximum total steps (default 60)."},
            },
            "required": ["x", "y"],
        },
    },
    {
        "type": "function",
        "name": "navigate_to_place",
        "description": "Follow known routes in world_graph toward a previously visited map or landmark (e.g. 'Centro Pokémon', 'Ciudad Verde', 'Ruta 22') without guessing doors.",
        "parameters": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Destination map name, map_id (e.g. '31'), or landmark label."},
                "max_steps": {"type": "integer", "description": "Maximum steps for this leg (default 60)."},
            },
            "required": ["target"],
        },
    },
    {
        "type": "function",
        "name": "remember_landmark",
        "description": "Save the player's current coordinates as a named landmark on the current map.",
        "parameters": {
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "Short landmark name (e.g. 'Entrada Bosque Verde')."},
            },
            "required": ["label"],
        },
    },
    {
        "type": "function",
        "name": "step",
        "description": "Take a single tile step in direction UP, DOWN, LEFT, or RIGHT.",
        "parameters": {
            "type": "object",
            "properties": {
                "direction": {"type": "string", "enum": ["UP", "DOWN", "LEFT", "RIGHT"]},
            },
            "required": ["direction"],
        },
    },
    {
        "type": "function",
        "name": "turn",
        "description": "Turn to face UP, DOWN, LEFT, or RIGHT without moving.",
        "parameters": {
            "type": "object",
            "properties": {
                "direction": {"type": "string", "enum": ["UP", "DOWN", "LEFT", "RIGHT"]},
            },
            "required": ["direction"],
        },
    },
    {
        "type": "function",
        "name": "interact_event",
        "description": "Walk adjacent to an event/NPC by event_id (also works over 1-tile counters like Nurse Joy), face it, and press USE.",
        "parameters": {
            "type": "object",
            "properties": {
                "event_id": {"type": "integer", "description": "Event ID from nearby_events or map grid."},
                "max_steps": {"type": "integer", "description": "Max steps (default 40)."},
            },
            "required": ["event_id"],
        },
    },
    {
        "type": "function",
        "name": "enter_warp",
        "description": "Enter a door, exit mat, stairs, or map transition event (warp=true or trigger='touch').",
        "parameters": {
            "type": "object",
            "properties": {
                "event_id": {"type": "integer", "description": "Warp/door event ID from nearby_events or map grid."},
                "max_steps": {"type": "integer", "description": "Max steps (default 40)."},
            },
            "required": ["event_id"],
        },
    },
    {
        "type": "function",
        "name": "advance_dialogue",
        "description": "Advance active dialogue boxes until dialogue ends or a choice menu appears.",
        "parameters": {
            "type": "object",
            "properties": {
                "max_presses": {"type": "integer", "description": "Max USE presses (default 30)."}
            },
        },
    },
    {
        "type": "function",
        "name": "select_choice",
        "description": "Select a 0-based option from the currently active choice menu.",
        "parameters": {
            "type": "object",
            "properties": {
                "index": {"type": "integer", "description": "0-based option index."}
            },
            "required": ["index"],
        },
    },
    {
        "type": "function",
        "name": "mart_buy",
        "description": "Buy quantity units of item_index from the currently open Poké Mart buy list.",
        "parameters": {
            "type": "object",
            "properties": {
                "item_index": {"type": "integer", "description": "0-based index in mart.stock."},
                "quantity": {"type": "integer", "description": "Units to buy (default 1)."},
            },
            "required": ["item_index"],
        },
    },
    {
        "type": "function",
        "name": "mart_exit",
        "description": "Exit the Poké Mart menu and clerk dialog cleanly back to overworld.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "press_button",
        "description": "Press a raw button (USE, BACK, UP, DOWN, LEFT, RIGHT, ACTION, SPECIAL, AUX1, AUX2).",
        "parameters": {
            "type": "object",
            "properties": {
                "button": {
                    "type": "string",
                    "enum": ["USE", "BACK", "UP", "DOWN", "LEFT", "RIGHT", "ACTION", "SPECIAL", "AUX1", "AUX2"],
                },
                "frames": {"type": "integer", "description": "Frames to hold button (default 4)."},
            },
            "required": ["button"],
        },
    },
    {
        "type": "function",
        "name": "battle_status",
        "description": "Read enriched battle state (HP%, types, opponent, moves with STAB and effectiveness).",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "wait_for_battle_menu",
        "description": "Advance battle text/animations until command_menu, fight_menu, or party_menu is ready.",
        "parameters": {
            "type": "object",
            "properties": {
                "timeout": {"type": "number", "description": "Seconds to wait (default 8.0)."}
            },
        },
    },
    {
        "type": "function",
        "name": "battle_use_move",
        "description": "Use a battle move by 0-based slot (0..3).",
        "parameters": {
            "type": "object",
            "properties": {
                "slot": {"type": "integer", "description": "Move slot 0..3."}
            },
            "required": ["slot"],
        },
    },
    {
        "type": "function",
        "name": "battle_switch",
        "description": "Switch active Pokémon in battle to 0-based party_slot (0..5).",
        "parameters": {
            "type": "object",
            "properties": {
                "party_slot": {"type": "integer", "description": "Party slot 0..5."}
            },
            "required": ["party_slot"],
        },
    },
    {
        "type": "function",
        "name": "battle_run",
        "description": "Flee from a wild Pokémon battle.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "battle_throw_ball",
        "description": "Throw a Poké Ball in a wild battle to catch the opposing Pokémon. Optionally specify ball_id (e.g. 'POKEBALL', 'GREATBALL').",
        "parameters": {
            "type": "object",
            "properties": {
                "ball_id": {"type": "string", "description": "Optional specific ball ID/name; omit to auto-pick best standard Poké Ball."}
            },
        },
    },
    {
        "type": "function",
        "name": "battle_use_item",
        "description": "Use a bag item (such as 'POTION', 'SUPERPOTION', 'ANTIDOTE') during battle.",
        "parameters": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string", "description": "Item ID or name from medicines/bag."},
                "party_slot": {"type": "integer", "description": "0-based party slot if item targets a party member (default 0)."},
            },
            "required": ["item_id"],
        },
    },
    {
        "type": "function",
        "name": "search_guide",
        "description": "Search the Pokémon Añil Modo Completo guide and FAQ for walkthrough help.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keywords (location, gym leader, item, event)."},
                "limit": {"type": "integer", "description": "Max snippets (default 3)."},
            },
            "required": ["query"],
        },
    },
    {
        "type": "function",
        "name": "update_goal",
        "description": "Update the agent's current goal or add a short note to persistent memory.",
        "parameters": {
            "type": "object",
            "properties": {
                "current_goal": {"type": "string", "description": "Updated goal description."},
                "note": {"type": "string", "description": "Short note to remember."},
            },
        },
    },
    {
        "type": "function",
        "name": "swap_party_lead",
        "description": "Out of battle, open Pause -> Pokémon and swap the Pokémon at party_slot (1..5) into slot 0 (lead).",
        "parameters": {
            "type": "object",
            "properties": {
                "party_slot": {"type": "integer", "description": "1-based slot (1..5) to promote to lead."}
            },
            "required": ["party_slot"],
        },
    },
    {
        "type": "function",
        "name": "use_bag_item",
        "description": "Out of battle, open Pause -> Mochila and use a medicine/TM/key item or give a held item to a Pokémon.",
        "parameters": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string", "description": "Item ID or name from bag."},
                "party_slot": {"type": "integer", "description": "Optional 0-based party slot target."},
                "action": {"type": "string", "enum": ["use", "give"], "description": "'use' (default) or 'give' (equip held item)."},
            },
            "required": ["item_id"],
        },
    },
    {
        "type": "function",
        "name": "save_game",
        "description": "Out of battle, open Pause -> Guardar and save the game.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "choose_move_to_forget",
        "description": "When mode == 'forget_move', choose move slot 0..3 to forget for the new move, or -1 to keep existing moves.",
        "parameters": {
            "type": "object",
            "properties": {
                "slot": {"type": "integer", "description": "0..3 to replace that move, or -1 to cancel learning."}
            },
            "required": ["slot"],
        },
    },
    {
        "type": "function",
        "name": "complete_directive",
        "description": "Mark the user's active_directive as completed once you have carried it out.",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "Short confirmation of what was done."}
            },
        },
    },
    {
        "type": "function",
        "name": "ask_user",
        "description": "Optionally ask the human user a question via the Dashboard and pause until they answer. Use honestly when genuinely blocked or needing clarification.",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Clear, concise question in Spanish."},
                "reason": {"type": "string", "description": "Brief explanation of why you are asking."},
            },
            "required": ["question"],
        },
    },
]


class AgentToolbox:
    """Dispatches Gemini function calls to BasicSkills, BattleSkills, GuideSearch, and Memory."""

    def __init__(
        self,
        client: BridgeClient,
        memory: AgentMemory,
        guide_search: GuideSearch | None = None,
        type_chart: TypeChart | None = None,
        poll_interval: float = 0.04,
        inbox: AgentInbox | None = None,
        ask_user_timeout: float = 120.0,
    ) -> None:
        self.bridge = client
        self.memory = memory
        self.chart = type_chart or TypeChart()
        self.basic = BasicSkills(client, poll_interval=poll_interval)
        self.battle = BattleSkills(client, type_chart=self.chart, poll_interval=poll_interval)
        self.menu = MenuSkills(client, poll_interval=poll_interval)
        self.guides = guide_search if guide_search is not None else GuideSearch()
        self.inbox = inbox
        self.ask_user_timeout = ask_user_timeout
        self.last_captured_dialogue: list[str] = []

    def get_enriched_state(self) -> GameState:
        state = self.basic.get_state()
        if state.battle is not None:
            state.battle = self.chart.enrich_battle(state.battle)
        return state

    def compact_state_dict(self, state: GameState) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": state.mode,
            "scene": state.scene,
        }
        if state.player:
            payload["player"] = {
                "map_id": state.player.map_id,
                "map_name": state.player.map_name,
                "x": state.player.x,
                "y": state.player.y,
                "dir": state.player.dir_name,
                "badges": state.player.badges,
                "level_cap": state.player.level_cap,
                "money": state.player.money,
                "in_event": state.player.in_event,
            }
        if state.dialogue.active or state.dialogue.choices:
            payload["dialogue"] = {
                "text": state.dialogue.text,
                "choices": state.dialogue.choices.model_dump() if state.dialogue.choices else None,
            }
            if state.dialogue.text:
                map_id = state.player.map_id if state.player else -1
                map_name = state.player.map_name if state.player else ""
                self.memory.record_dialogue(map_id, map_name, [state.dialogue.text])
        if state.party:
            payload["party"] = [
                {
                    "slot": p.slot,
                    "name": p.name,
                    "lvl": p.level,
                    "hp": f"{p.hp}/{p.total_hp}",
                    "status": p.status,
                    "item": p.item,
                }
                for p in state.party
            ]
        if state.mode == "overworld" and state.bag:
            payload["bag"] = [
                {"id": b.id, "name": b.name, "pocket": b.pocket, "qty": b.quantity}
                for b in state.bag[:20]
            ]
        if state.nearby_events and state.mode == "overworld":
            cur_map = state.player.map_id if state.player else -1
            cur_map_name = state.player.map_name if state.player else ""
            if cur_map >= 0:
                self.memory.observe_map_events(cur_map, cur_map_name, state.nearby_events)
            payload["nearby_events"] = [
                {
                    "id": e.id,
                    "name": e.name,
                    "x": e.x,
                    "y": e.y,
                    "warp": e.is_warp,
                    "to_map": e.target_map_id,
                    "trigger": "touch" if e.trigger in (1, 2) else "action",
                    "active": e.has_commands,
                    "talked": self.memory.has_talked(cur_map, e.id),
                    "known_dest": self.memory.known_warp_dest(cur_map, e.id),
                }
                for e in state.nearby_events[:15]
            ]
        if state.battle is not None:
            payload["battle"] = state.battle.model_dump()
        if state.mode in ("battle", "mart") and state.bag:
            payload["pokeballs"] = [
                {"id": b.id, "name": b.name, "qty": b.quantity}
                for b in state.bag
                if b.quantity > 0 and (b.pocket == 3 or "ball" in b.id.casefold())
            ]
            payload["medicines"] = [
                {"id": b.id, "name": b.name, "qty": b.quantity}
                for b in state.bag
                if b.quantity > 0 and b.pocket == 2
            ][:10]
        if state.mode == "battle":
            payload["party_count"] = len(state.party)
            payload["party_species"] = [p.species for p in state.party]
        if state.bag_menu is not None:
            payload["bag_menu"] = state.bag_menu.model_dump()
        if state.pause_menu is not None:
            payload["pause_menu"] = state.pause_menu.model_dump()
        if state.party_menu is not None:
            payload["party_menu"] = state.party_menu.model_dump()
        if state.forget_move is not None:
            payload["forget_move"] = state.forget_move.model_dump()
        if state.mart is not None:
            payload["mart"] = state.mart.model_dump()
        return payload

    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        try:
            if name == "get_state":
                return self.compact_state_dict(self.get_enriched_state())
            if name == "get_map_grid":
                radius = int(args.get("radius", 15))
                grid = self.bridge.get_map_grid(radius=radius)
                self.memory.observe_map_events(grid.map_id, grid.map_name, grid.events)
                reachable_set, frontiers = compute_reachable(grid, (grid.player_x, grid.player_y))
                events_out = []
                for e in grid.events[:30]:
                    is_reach = (e.x, e.y) in reachable_set or (
                        find_path_adjacent(
                            grid,
                            (grid.player_x, grid.player_y),
                            (e.x, e.y),
                            blocked={(e.x, e.y)},
                            allow_counter=True,
                        )
                        is not None
                    )
                    events_out.append(
                        {
                            "id": e.id,
                            "name": e.name,
                            "x": e.x,
                            "y": e.y,
                            "warp": e.is_warp,
                            "to_map": e.target_map_id,
                            "trigger": "touch" if e.trigger in (1, 2) else "action",
                            "reachable": is_reach,
                            "has_commands": e.has_commands,
                            "talked": self.memory.has_talked(grid.map_id, e.id),
                            "known_dest": self.memory.known_warp_dest(grid.map_id, e.id),
                        }
                    )
                return {
                    "map_id": grid.map_id,
                    "map_name": grid.map_name,
                    "origin_x": grid.origin_x,
                    "origin_y": grid.origin_y,
                    "grid_w": grid.grid_w,
                    "grid_h": grid.grid_h,
                    "player": [grid.player_x, grid.player_y],
                    "legend": "@=player .=walkable #=blocked W=warp E=event G=grass ~=water L=ledge",
                    "ascii_map": render_ascii_map(grid),
                    "reachable_frontiers": frontiers,
                    "events": events_out,
                }
            if name == "walk_to":
                pre = self.basic.get_state()
                res = self.basic.walk_to(
                    int(args["x"]),
                    int(args["y"]),
                    max_steps=int(args.get("max_steps", 60)),
                )
                if res.reason == "map_changed" and pre.player and res.state and res.state.player:
                    self.memory.record_border_transition(
                        pre.player.map_id,
                        pre.player.map_name,
                        pre.player.x,
                        pre.player.y,
                        res.state.player.map_id,
                        res.state.player.map_name,
                    )
                return {"success": res.success, "reason": res.reason, "steps_taken": res.steps_taken}
            if name == "walk_towards":
                pre = self.basic.get_state()
                res = self.basic.walk_towards(
                    int(args["x"]),
                    int(args["y"]),
                    max_steps=int(args.get("max_steps", 60)),
                )
                if res.reason == "map_changed" and pre.player and res.state and res.state.player:
                    self.memory.record_border_transition(
                        pre.player.map_id,
                        pre.player.map_name,
                        pre.player.x,
                        pre.player.y,
                        res.state.player.map_id,
                        res.state.player.map_name,
                    )
                return {
                    "success": res.success,
                    "reason": res.reason,
                    "steps_taken": res.steps_taken,
                    "data": res.data,
                }
            if name == "navigate_to_place":
                target = str(args["target"])
                max_steps = int(args.get("max_steps", 60))
                return self._navigate_to_place(target, max_steps=max_steps)
            if name == "remember_landmark":
                st = self.basic.get_state()
                if st.player is None:
                    return {"success": False, "reason": "no_player_state"}
                label = str(args["label"])
                self.memory.record_landmark(
                    st.player.map_id,
                    st.player.map_name,
                    label,
                    st.player.x,
                    st.player.y,
                    kind="agent_note",
                )
                return {
                    "success": True,
                    "map_id": st.player.map_id,
                    "x": st.player.x,
                    "y": st.player.y,
                    "label": label,
                }
            if name == "step":
                pre = self.basic.get_state()
                res = self.basic.step(args["direction"])
                if res.reason == "map_changed" and pre.player and res.state and res.state.player:
                    self.memory.record_border_transition(
                        pre.player.map_id,
                        pre.player.map_name,
                        pre.player.x,
                        pre.player.y,
                        res.state.player.map_id,
                        res.state.player.map_name,
                    )
                return {"success": res.success, "reason": res.reason}
            if name == "turn":
                res = self.basic.turn(args["direction"])
                return {"success": res.success, "reason": res.reason}
            if name == "interact_event":
                ev_id = int(args["event_id"])
                pre_state = self.basic.get_state()
                pre_map = pre_state.player.map_id if pre_state.player else (self.memory.last_map_id or -1)
                pre_ev = next((e for e in pre_state.nearby_events if e.id == ev_id), None)
                res = self.basic.interact_event(
                    ev_id,
                    max_steps=int(args.get("max_steps", 40)),
                )
                if res.success:
                    cur_map = (
                        res.state.player.map_id
                        if res.state and res.state.player
                        else pre_map
                    )
                    cur_map_name = (
                        res.state.player.map_name
                        if res.state and res.state.player
                        else ""
                    )
                    self.memory.mark_talked(cur_map, ev_id)
                    if res.state and res.state.dialogue.text:
                        dlg_text = res.state.dialogue.text
                        self.memory.record_dialogue(cur_map, cur_map_name, [dlg_text])
                        self.last_captured_dialogue.append(dlg_text)
                        if pre_ev is not None:
                            self._maybe_record_sign_landmark(
                                cur_map, cur_map_name, dlg_text, pre_ev.x, pre_ev.y
                            )
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "enter_warp":
                ev_id = int(args["event_id"])
                pre_state = self.basic.get_state()
                from_map_id = pre_state.player.map_id if pre_state.player else (self.memory.last_map_id or -1)
                from_map_name = pre_state.player.map_name if pre_state.player else ""
                ev_info = next((e for e in pre_state.nearby_events if e.id == ev_id), None)
                if ev_info is not None:
                    wx, wy, wname = ev_info.x, ev_info.y, ev_info.name
                else:
                    wg_warp = (
                        self.memory.world_graph.get(str(from_map_id), {})
                        .get("warps", {})
                        .get(str(ev_id), {})
                    )
                    wx = wg_warp.get("x")
                    wy = wg_warp.get("y")
                    wname = str(wg_warp.get("name", ""))
                res = self.basic.enter_warp(
                    ev_id,
                    max_steps=int(args.get("max_steps", 40)),
                )
                if res.reason == "map_changed" and res.state and res.state.player:
                    self.memory.record_warp(
                        from_map_id,
                        ev_id,
                        res.state.player.map_id,
                        res.state.player.map_name,
                        x=wx,
                        y=wy,
                        event_name=wname,
                        from_map_name=from_map_name,
                    )
                elif res.state and res.state.player and res.state.player.map_id == from_map_id:
                    blk_text = res.state.dialogue.text or ""
                    if blk_text and any(
                        kw in blk_text.casefold()
                        for kw in ("gimnasio", "fuera", "bebida", "bloqueado", "cerrado", "más tarde", "mas tarde")
                    ):
                        self.memory.record_warp_blocked(from_map_id, ev_id, blk_text, map_name=from_map_name)
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "advance_dialogue":
                res = self.basic.advance_dialogue(max_presses=int(args.get("max_presses", 30)))
                texts = list(res.data.get("texts") or []) if isinstance(res.data, dict) else []
                if texts:
                    cur_map = (
                        res.state.player.map_id
                        if res.state and res.state.player
                        else (self.memory.last_map_id or -1)
                    )
                    cur_map_name = (
                        res.state.player.map_name
                        if res.state and res.state.player
                        else ""
                    )
                    self.memory.record_dialogue(cur_map, cur_map_name, texts)
                    self.last_captured_dialogue.extend(texts)
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "select_choice":
                res = self.basic.select_choice(int(args["index"]))
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "mart_buy":
                res = self.basic.mart_buy(int(args["item_index"]), quantity=int(args.get("quantity", 1)))
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "mart_exit":
                res = self.basic.mart_exit()
                return {"success": res.success, "reason": res.reason}
            if name == "press_button":
                res = self.basic.press_button(str(args["button"]), frames=int(args.get("frames", 4)))
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "battle_status":
                res = self.battle.battle_status()
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "wait_for_battle_menu":
                st = self.battle.wait_for_battle_menu(timeout=float(args.get("timeout", 8.0)))
                return self.compact_state_dict(st)
            if name == "battle_use_move":
                res = self.battle.battle_use_move(int(args["slot"]))
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "battle_switch":
                res = self.battle.battle_switch(int(args["party_slot"]))
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "battle_run":
                res = self.battle.battle_run()
                return {"success": res.success, "reason": res.reason}
            if name == "battle_throw_ball":
                ball_id = args.get("ball_id")
                res = self.battle.battle_throw_ball(ball_id=str(ball_id) if ball_id else None)
                return {
                    "success": res.success,
                    "reason": res.reason,
                    "steps_taken": res.steps_taken,
                    "data": res.data,
                }
            if name == "battle_use_item":
                res = self.battle.battle_use_item(
                    str(args["item_id"]),
                    party_slot=int(args.get("party_slot", 0)),
                )
                return {
                    "success": res.success,
                    "reason": res.reason,
                    "steps_taken": res.steps_taken,
                    "data": res.data,
                }
            if name == "search_guide":
                q = str(args["query"])
                limit = int(args.get("limit", 3))
                return {"query": q, "results": self.guides.search(q, limit=limit)}
            if name == "update_goal":
                if "current_goal" in args and args["current_goal"]:
                    self.memory.current_goal = str(args["current_goal"])
                if "note" in args and args["note"]:
                    self.memory.add_note(str(args["note"]))
                return {"ok": True, "current_goal": self.memory.current_goal}
            if name == "swap_party_lead":
                res = self.menu.swap_party_lead(int(args["party_slot"]))
                return {"success": res.success, "reason": res.reason, "steps_taken": res.steps_taken, "data": res.data}
            if name == "use_bag_item":
                party_slot = int(args["party_slot"]) if args.get("party_slot") is not None else None
                action = str(args.get("action") or "use")
                res = self.menu.use_bag_item_out_of_battle(
                    str(args["item_id"]),
                    party_slot=party_slot,
                    action=action,
                )
                return {"success": res.success, "reason": res.reason, "steps_taken": res.steps_taken, "data": res.data}
            if name == "save_game":
                res = self.menu.save_game()
                return {"success": res.success, "reason": res.reason, "steps_taken": res.steps_taken}
            if name == "choose_move_to_forget":
                res = self.menu.choose_move_to_forget(int(args["slot"]))
                return {"success": res.success, "reason": res.reason, "steps_taken": res.steps_taken, "data": res.data}
            if name == "complete_directive":
                summary = str(args.get("summary") or "Directiva completada")
                self.memory.clear_directive()
                self.memory.add_thought("tactical", f"Directiva completada: {summary}")
                return {"ok": True, "summary": summary}
            if name == "ask_user":
                return self._handle_ask_user(
                    str(args["question"]),
                    str(args.get("reason") or ""),
                )
            return {"error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    def _handle_ask_user(self, question: str, reason: str) -> dict[str, Any]:
        if self.inbox is None:
            return {"answered": False, "reason": "inbox_not_configured"}
        q = self.inbox.post_question(question, reason, self.memory.turn_count)
        print(f"\n  [Pregunta al usuario] {question} (motivo: {reason or '-'})")
        print("  Responde desde el Dashboard (http://127.0.0.1:8000/)...")
        self.memory.add_thought("ask_user", f"Preguntó: {question}")
        deadline = time.monotonic() + self.ask_user_timeout
        while time.monotonic() < deadline:
            ans = self.inbox.consume_answer(q["id"])
            if ans is not None:
                print(f"  [Respuesta del usuario] {ans}")
                self.memory.set_directive(ans, turns=8, reset_goal=False)
                self.memory.add_thought("user_answer", f"Respuesta: {ans}")
                return {"answered": True, "question": question, "answer": ans}
            time.sleep(min(0.25, max(0.02, self.basic.poll_interval * 5)))
        return {"answered": False, "reason": "timeout_waiting_for_user", "question": question}

    def _maybe_record_sign_landmark(
        self, map_id: int, map_name: str, text: str, x: int, y: int
    ) -> None:
        clean = " ".join(text.split())
        if len(clean) > 70:
            return
        lower = clean.casefold()
        prefixes = ("centro pokémon", "centro pokemon", "escuela", "casa de", "recepción", "recepcion", "norte:", "este:", "oeste:", "sur:", "ciudad ", "pueblo ", "ruta ")
        if any(lower.startswith(p) or p in lower for p in prefixes):
            self.memory.record_landmark(map_id, map_name, clean, x, y, kind="sign")

    def _navigate_to_place(self, target: str, max_steps: int = 60) -> dict[str, Any]:
        state = self.basic.get_state()
        if state.mode != "overworld" or state.player is None:
            return {"success": False, "reason": f"cannot_navigate_in_mode_{state.mode}"}

        from_map = state.player.map_id
        from_name = state.player.map_name
        route = self.memory.find_route(from_map, target)
        if route is None:
            return {
                "success": False,
                "reason": "destination_not_in_world_graph",
                "known_places": [
                    f"{n.get('name')} (#{k})" for k, n in self.memory.world_graph.items()
                ],
            }

        if route["kind"] == "already_there":
            return {
                "success": True,
                "reason": "already_at_target",
                "map_id": from_map,
                "map_name": from_name,
            }

        if route["kind"] == "landmark":
            lx, ly = int(route["x"]), int(route["y"])
            walk_res = self.basic.walk_towards(lx, ly, max_steps=max_steps, avoid_warps=True)
            cur_st = walk_res.state or self.basic.get_state()
            if walk_res.reason == "map_changed" and cur_st.player and cur_st.player.map_id != from_map:
                self.memory.record_border_transition(
                    from_map,
                    from_name,
                    state.player.x,
                    state.player.y,
                    cur_st.player.map_id,
                    cur_st.player.map_name,
                )
            return {
                "success": walk_res.success,
                "reason": walk_res.reason,
                "steps_taken": walk_res.steps_taken,
                "landmark": route["label"],
                "target": [lx, ly],
            }

        hops = route.get("hops") or []
        if not hops:
            return {"success": False, "reason": "empty_route"}
        hop = hops[0]
        hx, hy = hop.get("x"), hop.get("y")
        ev_id = hop.get("event_id")
        if hx is None or hy is None:
            return {
                "success": False,
                "reason": "warp_coords_unknown_yet",
                "hop": hop,
                "hops_remaining": len(hops),
            }

        hx, hy = int(hx), int(hy)
        dist = abs(state.player.x - hx) + abs(state.player.y - hy)
        total_steps = 0
        cur_state = state

        if dist > 12:
            walk_res = self.basic.walk_towards(hx, hy, max_steps=max_steps, avoid_warps=True)
            total_steps += walk_res.steps_taken
            cur_state = walk_res.state or self.basic.get_state()
            if cur_state.player and cur_state.player.map_id != from_map:
                self.memory.record_border_transition(
                    from_map,
                    from_name,
                    state.player.x,
                    state.player.y,
                    cur_state.player.map_id,
                    cur_state.player.map_name,
                )
                return {
                    "success": True,
                    "reason": "map_changed",
                    "steps_taken": total_steps,
                    "current_map": f"{cur_state.player.map_name} (#{cur_state.player.map_id})",
                    "hops_remaining": max(0, len(hops) - 1),
                    "arrived_at_target": cur_state.player.map_id == route["target_map_id"],
                }

        if cur_state.player is None:
            return {"success": False, "reason": "no_player_state", "steps_taken": total_steps}

        dist = abs(cur_state.player.x - hx) + abs(cur_state.player.y - hy)
        if ev_id is not None and dist <= 12:
            w_res = self.basic.enter_warp(int(ev_id), max_steps=30)
            total_steps += w_res.steps_taken
            after = w_res.state or self.basic.get_state()
            if w_res.reason == "map_changed" and after.player:
                self.memory.record_warp(
                    from_map,
                    int(ev_id),
                    after.player.map_id,
                    after.player.map_name,
                    x=hx,
                    y=hy,
                    event_name=str(hop.get("name", "")),
                    from_map_name=from_name,
                )
                return {
                    "success": True,
                    "reason": "map_changed",
                    "steps_taken": total_steps,
                    "current_map": f"{after.player.map_name} (#{after.player.map_id})",
                    "hops_remaining": max(0, len(hops) - 1),
                    "arrived_at_target": after.player.map_id == route["target_map_id"],
                }
            if after.player and after.player.map_id == from_map:
                blk_text = after.dialogue.text or ""
                if blk_text and any(
                    kw in blk_text.casefold()
                    for kw in ("gimnasio", "fuera", "bebida", "bloqueado", "cerrado", "más tarde", "mas tarde")
                ):
                    self.memory.record_warp_blocked(from_map, int(ev_id), blk_text, map_name=from_name)
                return {
                    "success": False,
                    "reason": f"warp_failed_{w_res.reason}",
                    "steps_taken": total_steps,
                    "hop": hop,
                    "hops_remaining": len(hops),
                }
        else:
            # Synthetic border transition without explicit event_id: walk right onto (hx, hy)
            w_res = self.basic.walk_towards(hx, hy, max_steps=max_steps, avoid_warps=False)
            total_steps += w_res.steps_taken
            after = w_res.state or self.basic.get_state()
            if after.player and after.player.map_id != from_map:
                self.memory.record_border_transition(
                    from_map,
                    from_name,
                    cur_state.player.x,
                    cur_state.player.y,
                    after.player.map_id,
                    after.player.map_name,
                )
                return {
                    "success": True,
                    "reason": "map_changed",
                    "steps_taken": total_steps,
                    "current_map": f"{after.player.map_name} (#{after.player.map_id})",
                    "hops_remaining": max(0, len(hops) - 1),
                    "arrived_at_target": after.player.map_id == route["target_map_id"],
                }

        return {
            "success": True,
            "reason": "approaching_hop",
            "steps_taken": total_steps,
            "hop": hop,
            "distance_remaining": dist,
            "hops_remaining": len(hops),
            "arrived_at_target": False,
        }

    @staticmethod
    def summarize_result(result: dict[str, Any]) -> str:
        return json.dumps(result, ensure_ascii=False)[:240]
