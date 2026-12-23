from __future__ import annotations

import os
from typing import Any

from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import ButtonName, DirectionName
from anil_bot.skills.basic import BasicSkills
from anil_bot.skills.battle import BattleSkills
from anil_bot.skills.menu import MenuSkills


def create_mcp_server():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(
            "The 'mcp' package is not installed. Install with: pip install -e '.[mcp]'"
        ) from exc

    bridge = BridgeClient(
        host=os.environ.get("ANIL_BRIDGE_HOST", "127.0.0.1"),
        port=int(os.environ.get("ANIL_AI_PORT", "4567")),
    )
    chart = TypeChart()
    basic = BasicSkills(bridge)
    battle = BattleSkills(bridge, type_chart=chart)
    menu = MenuSkills(bridge)
    guides = GuideSearch()

    mcp = FastMCP("pokemon-anil-ai")

    @mcp.tool()
    def get_state() -> dict[str, Any]:
        """Get structured state of Pokémon Añil (player coords, map, party, bag, dialogue, events, battle)."""
        state = basic.get_state()
        if state.battle is not None:
            state.battle = chart.enrich_battle(state.battle)
        return state.model_dump()

    @mcp.tool()
    def get_map_grid(radius: int = 15) -> dict[str, Any]:
        """Get local passability grid and nearby events around the player."""
        return bridge.get_map_grid(radius=radius).model_dump()

    @mcp.tool()
    def press_button(button: ButtonName = "USE", frames: int = 4) -> dict[str, Any]:
        """Press a virtual game button (UP, DOWN, LEFT, RIGHT, USE, BACK, ACTION, SPECIAL, AUX1, AUX2)."""
        return basic.press_button(button, frames=frames).model_dump()

    @mcp.tool()
    def turn(direction: DirectionName) -> dict[str, Any]:
        """Turn the player character to face UP, DOWN, LEFT, or RIGHT without walking."""
        return basic.turn(direction).model_dump()

    @mcp.tool()
    def step(direction: DirectionName) -> dict[str, Any]:
        """Take one tile step in direction UP, DOWN, LEFT, or RIGHT."""
        return basic.step(direction).model_dump()

    @mcp.tool()
    def walk_to(x: int, y: int, max_steps: int = 60) -> dict[str, Any]:
        """Pathfind with A* and walk to (x, y) on the current map."""
        return basic.walk_to(x, y, max_steps=max_steps).model_dump()

    @mcp.tool()
    def walk_towards(x: int, y: int, max_steps: int = 60) -> dict[str, Any]:
        """Walk toward distant coordinates (x, y) across multiple local windows, avoiding accidental warps."""
        return basic.walk_towards(x, y, max_steps=max_steps).model_dump()

    @mcp.tool()
    def interact_event(event_id: int, max_steps: int = 40) -> dict[str, Any]:
        """Walk next to an event/NPC/door by event_id (even over counters), face it, and press USE."""
        return basic.interact_event(event_id, max_steps=max_steps).model_dump()

    @mcp.tool()
    def enter_warp(event_id: int, max_steps: int = 40) -> dict[str, Any]:
        """Walk onto a warp/door/exit event (or step into solid doors) to change map."""
        return basic.enter_warp(event_id, max_steps=max_steps).model_dump()

    @mcp.tool()
    def advance_dialogue(max_presses: int = 30) -> dict[str, Any]:
        """Advance active dialogue boxes and return all captured text (stops on choices)."""
        return basic.advance_dialogue(max_presses=max_presses).model_dump()

    @mcp.tool()
    def select_choice(index: int) -> dict[str, Any]:
        """Select a 0-based option from the currently open dialogue choice menu."""
        return basic.select_choice(index).model_dump()

    @mcp.tool()
    def mart_buy(item_index: int, quantity: int = 1) -> dict[str, Any]:
        """Buy quantity units of item_index from the open Poké Mart buy list."""
        return basic.mart_buy(item_index, quantity=quantity).model_dump()

    @mcp.tool()
    def mart_exit() -> dict[str, Any]:
        """Exit the Poké Mart / clerk dialog back to overworld."""
        return basic.mart_exit().model_dump()

    @mcp.tool()
    def battle_status() -> dict[str, Any]:
        """Get active battle state enriched with type effectiveness and STAB."""
        return battle.battle_status().model_dump()

    @mcp.tool()
    def wait_for_battle_menu(timeout: float = 8.0) -> dict[str, Any]:
        """Advance battle dialogue/animations until the battle command/fight/party menu is ready."""
        return battle.wait_for_battle_menu(timeout=timeout).model_dump()

    @mcp.tool()
    def battle_use_move(slot: int) -> dict[str, Any]:
        """Use a move in battle by 0-based slot (0..3)."""
        return battle.battle_use_move(slot).model_dump()

    @mcp.tool()
    def battle_switch(party_slot: int) -> dict[str, Any]:
        """Switch active Pokémon in battle to 0-based party_slot (0..5)."""
        return battle.battle_switch(party_slot).model_dump()

    @mcp.tool()
    def battle_run() -> dict[str, Any]:
        """Attempt to flee from a wild battle."""
        return battle.battle_run().model_dump()

    @mcp.tool()
    def battle_throw_ball(ball_id: str | None = None) -> dict[str, Any]:
        """Throw a Poké Ball (or specified ball_id) in a wild battle."""
        return battle.battle_throw_ball(ball_id=ball_id).model_dump()

    @mcp.tool()
    def battle_use_item(item_id: str, party_slot: int = 0) -> dict[str, Any]:
        """Use a bag medicine/item in battle (optionally selecting party_slot)."""
        return battle.battle_use_item(item_id, party_slot=party_slot).model_dump()

    @mcp.tool()
    def swap_party_lead(party_slot: int) -> dict[str, Any]:
        """Out of battle, swap party_slot (1..5) into the lead position (slot 0)."""
        return menu.swap_party_lead(party_slot).model_dump()

    @mcp.tool()
    def use_bag_item(item_id: str, party_slot: int | None = None, action: str = "use") -> dict[str, Any]:
        """Out of battle, use a bag item or give a held item ('use' or 'give')."""
        return menu.use_bag_item_out_of_battle(item_id, party_slot=party_slot, action=action).model_dump()

    @mcp.tool()
    def save_game() -> dict[str, Any]:
        """Out of battle, save the game via Pause -> Guardar."""
        return menu.save_game().model_dump()

    @mcp.tool()
    def choose_move_to_forget(slot: int) -> dict[str, Any]:
        """When forgetting a move (0..3 to replace, or -1 to keep existing moves)."""
        return menu.choose_move_to_forget(slot).model_dump()

    @mcp.tool()
    def search_guide(query: str, limit: int = 5) -> dict[str, Any]:
        """Search the extracted Pokémon Añil Modo Completo & Preguntas guides."""
        return {"query": query, "results": guides.search(query, limit=limit)}

    return mcp


def main() -> None:
    mcp = create_mcp_server()
    mcp.run()


if __name__ == "__main__":
    main()
