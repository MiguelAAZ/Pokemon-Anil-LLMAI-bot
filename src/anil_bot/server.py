from __future__ import annotations

import os
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query

from anil_bot.bridge_client import BridgeClient, BridgeError
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import (
    AdvanceDialogueRequest,
    BattleSwitchRequest,
    BattleUseMoveRequest,
    BattleWaitMenuRequest,
    EnterWarpRequest,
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
from anil_bot.skills.battle import BattleSkills


def create_app(
    client: BridgeClient | None = None,
    guide_search: GuideSearch | None = None,
    type_chart: TypeChart | None = None,
    poll_interval: float = 0.04,
) -> FastAPI:
    bridge = client or BridgeClient(
        host=os.environ.get("ANIL_BRIDGE_HOST", "127.0.0.1"),
        port=int(os.environ.get("ANIL_AI_PORT", "4567")),
    )
    chart = type_chart or TypeChart()
    basic = BasicSkills(bridge, poll_interval=poll_interval)
    battle = BattleSkills(bridge, type_chart=chart, poll_interval=poll_interval)
    guides = guide_search if guide_search is not None else GuideSearch()

    app = FastAPI(
        title="Pokémon Añil AI Local Server",
        version="0.2.0",
        description="Local HTTP bridge, basic movement skills, battle control, and guide search for Pokémon Añil v4.14.",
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
            state = basic.get_state()
            if state.battle is not None:
                state.battle = chart.enrich_battle(state.battle)
            return state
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
            return basic.press_button(req.button, frames=req.frames)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/turn", response_model=SkillResult)
    def skill_turn(req: TurnRequest) -> SkillResult:
        try:
            return basic.turn(req.direction)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/step", response_model=SkillResult)
    def skill_step(req: StepRequest) -> SkillResult:
        try:
            return basic.step(req.direction, wait_timeout=req.wait_timeout)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/walk-to", response_model=SkillResult)
    def skill_walk_to(req: WalkToRequest) -> SkillResult:
        try:
            return basic.walk_to(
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
            return basic.interact_event(req.event_id, max_steps=req.max_steps)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/enter-warp", response_model=SkillResult)
    def skill_enter_warp(req: EnterWarpRequest) -> SkillResult:
        try:
            return basic.enter_warp(req.event_id, max_steps=req.max_steps)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/advance-dialogue", response_model=SkillResult)
    def skill_advance_dialogue(req: AdvanceDialogueRequest) -> SkillResult:
        try:
            return basic.advance_dialogue(max_presses=req.max_presses)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/select-choice", response_model=SkillResult)
    def skill_select_choice(req: SelectChoiceRequest) -> SkillResult:
        try:
            return basic.select_choice(req.index)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/battle/status", response_model=SkillResult)
    def battle_status_endpoint() -> SkillResult:
        try:
            return battle.battle_status()
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/battle/wait-menu", response_model=GameState)
    def battle_wait_menu_endpoint(req: BattleWaitMenuRequest) -> GameState:
        try:
            return battle.wait_for_battle_menu(timeout=req.timeout)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/battle/use-move", response_model=SkillResult)
    def battle_use_move_endpoint(req: BattleUseMoveRequest) -> SkillResult:
        try:
            return battle.battle_use_move(req.slot)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/battle/switch", response_model=SkillResult)
    def battle_switch_endpoint(req: BattleSwitchRequest) -> SkillResult:
        try:
            return battle.battle_switch(req.party_slot)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/battle/run", response_model=SkillResult)
    def battle_run_endpoint() -> SkillResult:
        try:
            return battle.battle_run()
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
