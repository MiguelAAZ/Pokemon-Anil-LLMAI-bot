from __future__ import annotations

import os
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query

from anil_bot.bridge_client import BridgeClient, BridgeError
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.models import (
    AdvanceDialogueRequest,
    GameState,
    InteractEventRequest,
    MapGrid,
    PressRequest,
    SelectChoiceRequest,
    SkillResult,
    StepRequest,
    TurnRequest,
    WalkToRequest,
)
from anil_bot.skills.basic import BasicSkills


def create_app(
    client: BridgeClient | None = None,
    guide_search: GuideSearch | None = None,
    poll_interval: float = 0.04,
) -> FastAPI:
    bridge = client or BridgeClient(
        host=os.environ.get("ANIL_BRIDGE_HOST", "127.0.0.1"),
        port=int(os.environ.get("ANIL_AI_PORT", "4567")),
    )
    skills = BasicSkills(bridge, poll_interval=poll_interval)
    guides = guide_search if guide_search is not None else GuideSearch()

    app = FastAPI(
        title="Pokémon Añil AI Local Server",
        version="0.1.0",
        description="Local HTTP bridge and basic movement skills for Pokémon Añil v4.14.",
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        try:
            pong = bridge.ping()
            return {"ok": True, "bridge": pong, "guide_pages": guides.page_count}
        except BridgeError as exc:
            return {"ok": False, "error": str(exc), "guide_pages": guides.page_count}

    @app.get("/state", response_model=GameState)
    def get_state() -> GameState:
        try:
            return skills.get_state()
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/map-grid", response_model=MapGrid)
    def get_map_grid(radius: int = Query(default=15, ge=1, le=25)) -> MapGrid:
        try:
            return bridge.get_map_grid(radius=radius)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/press", response_model=SkillResult)
    def skill_press(req: PressRequest) -> SkillResult:
        try:
            return skills.press_button(req.button, frames=req.frames)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/turn", response_model=SkillResult)
    def skill_turn(req: TurnRequest) -> SkillResult:
        try:
            return skills.turn(req.direction)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/step", response_model=SkillResult)
    def skill_step(req: StepRequest) -> SkillResult:
        try:
            return skills.step(req.direction, wait_timeout=req.wait_timeout)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/walk-to", response_model=SkillResult)
    def skill_walk_to(req: WalkToRequest) -> SkillResult:
        try:
            return skills.walk_to(
                req.x,
                req.y,
                max_steps=req.max_steps,
                radius=req.radius,
            )
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/interact-event", response_model=SkillResult)
    def skill_interact_event(req: InteractEventRequest) -> SkillResult:
        try:
            return skills.interact_event(req.event_id, max_steps=req.max_steps)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/advance-dialogue", response_model=SkillResult)
    def skill_advance_dialogue(req: AdvanceDialogueRequest) -> SkillResult:
        try:
            return skills.advance_dialogue(max_presses=req.max_presses)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/select-choice", response_model=SkillResult)
    def skill_select_choice(req: SelectChoiceRequest) -> SkillResult:
        try:
            return skills.select_choice(req.index)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/guide/search")
    def guide_search_endpoint(
        q: str = Query(min_length=1),
        limit: int = Query(default=5, ge=1, le=20),
    ) -> dict[str, Any]:
        hits = guides.search(q, limit=limit)
        return {"query": q, "total_indexed_pages": guides.page_count, "results": hits}

    return app


def main() -> None:
    host = os.environ.get("ANIL_SERVER_HOST", "127.0.0.1")
    port = int(os.environ.get("ANIL_SERVER_PORT", "8000"))
    uvicorn.run(create_app(), host=host, port=port)


if __name__ == "__main__":
    main()
