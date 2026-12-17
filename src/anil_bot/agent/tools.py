from __future__ import annotations

import json
from typing import Any

from anil_bot.agent.memory import AgentMemory
from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import GameState
from anil_bot.pathfinding import compute_reachable, find_path_adjacent, render_ascii_map
from anil_bot.skills.basic import BasicSkills
from anil_bot.skills.battle import BattleSkills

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
    ) -> None:
        self.bridge = client
        self.memory = memory
        self.chart = type_chart or TypeChart()
        self.basic = BasicSkills(client, poll_interval=poll_interval)
        self.battle = BattleSkills(client, type_chart=self.chart, poll_interval=poll_interval)
        self.guides = guide_search if guide_search is not None else GuideSearch()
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
                }
                for p in state.party
            ]
        if state.nearby_events and state.mode == "overworld":
            cur_map = state.player.map_id if state.player else -1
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
                res = self.basic.walk_to(
                    int(args["x"]),
                    int(args["y"]),
                    max_steps=int(args.get("max_steps", 60)),
                )
                return {"success": res.success, "reason": res.reason, "steps_taken": res.steps_taken}
            if name == "step":
                res = self.basic.step(args["direction"])
                return {"success": res.success, "reason": res.reason}
            if name == "turn":
                res = self.basic.turn(args["direction"])
                return {"success": res.success, "reason": res.reason}
            if name == "interact_event":
                ev_id = int(args["event_id"])
                pre_map = self.memory.last_map_id or -1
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
                        self.memory.record_dialogue(cur_map, cur_map_name, [res.state.dialogue.text])
                        self.last_captured_dialogue.append(res.state.dialogue.text)
                return {"success": res.success, "reason": res.reason, "data": res.data}
            if name == "enter_warp":
                ev_id = int(args["event_id"])
                pre_state = self.basic.get_state()
                from_map_id = pre_state.player.map_id if pre_state.player else (self.memory.last_map_id or -1)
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
                    )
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
            return {"error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    @staticmethod
    def summarize_result(result: dict[str, Any]) -> str:
        return json.dumps(result, ensure_ascii=False)[:240]
