from __future__ import annotations

import os
from typing import Any

from anil_bot.bridge_client import BridgeClient
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.models import DirectionName
from anil_bot.skills.basic import BasicSkills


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
    skills = BasicSkills(bridge)
    guides = GuideSearch()

    mcp = FastMCP("pokemon-anil-ai")

    @mcp.tool()
    def get_state() -> dict[str, Any]:
        """Get structured state of Pokémon Añil (player coords, map, party, dialogue, events)."""
        return skills.get_state().model_dump()

    @mcp.tool()
    def get_map_grid(radius: int = 15) -> dict[str, Any]:
        """Get local passability grid and nearby events around the player."""
        return bridge.get_map_grid(radius=radius).model_dump()

    @mcp.tool()
    def press_button(button: str, frames: int = 4) -> dict[str, Any]:
        """Press a virtual game button (UP, DOWN, LEFT, RIGHT, USE, BACK, ACTION, SPECIAL, AUX1, AUX2)."""
        return skills.press_button(button, frames=frames).model_dump()

    @mcp.tool()
    def turn(direction: DirectionName) -> dict[str, Any]:
        """Turn the player character to face UP, DOWN, LEFT, or RIGHT without walking."""
        return skills.turn(direction).model_dump()

    @mcp.tool()
    def step(direction: DirectionName) -> dict[str, Any]:
        """Take one tile step in direction UP, DOWN, LEFT, or RIGHT."""
        return skills.step(direction).model_dump()

    @mcp.tool()
    def walk_to(x: int, y: int, max_steps: int = 60) -> dict[str, Any]:
        """Pathfind with A* and walk to (x, y) on the current map."""
        return skills.walk_to(x, y, max_steps=max_steps).model_dump()

    @mcp.tool()
    def interact_event(event_id: int, max_steps: int = 40) -> dict[str, Any]:
        """Walk next to an event/NPC/door by event_id, face it, and press USE."""
        return skills.interact_event(event_id, max_steps=max_steps).model_dump()

    @mcp.tool()
    def advance_dialogue(max_presses: int = 30) -> dict[str, Any]:
        """Advance active dialogue boxes and return all captured text (stops on choices)."""
        return skills.advance_dialogue(max_presses=max_presses).model_dump()

    @mcp.tool()
    def select_choice(index: int) -> dict[str, Any]:
        """Select a 0-based option from the currently open dialogue choice menu."""
        return skills.select_choice(index).model_dump()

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
