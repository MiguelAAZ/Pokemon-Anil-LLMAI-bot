from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse

from anil_bot.agent.memory import AgentInbox, AgentMemory
from anil_bot.bridge_client import BridgeClient, BridgeError
from anil_bot.dashboard import DASHBOARD_HTML
from anil_bot.knowledge.guide_index import GuideSearch
from anil_bot.knowledge.type_chart import TypeChart
from anil_bot.models import (
    AdvanceDialogueRequest,
    AgentAnswerRequest,
    AgentHintRequest,
    BattleSwitchRequest,
    BattleThrowBallRequest,
    BattleUseItemRequest,
    BattleUseMoveRequest,
    BattleWaitMenuRequest,
    ChooseMoveToForgetRequest,
    EnterWarpRequest,
    GameState,
    HoldButtonsRequest,
    InteractEventRequest,
    MapGrid,
    MartBuyRequest,
    PressRequest,
    SelectChoiceRequest,
    SkillResult,
    StepRequest,
    SwapPartyLeadRequest,
    TurnRequest,
    UseBagItemRequest,
    WalkToRequest,
    WalkTowardsRequest,
)
from anil_bot.pathfinding import compute_reachable, find_path_adjacent, render_ascii_map
from anil_bot.skills.basic import BasicSkills
from anil_bot.skills.battle import BattleSkills
from anil_bot.skills.menu import MenuSkills


def _default_state_file() -> Path:
    return Path(__file__).resolve().parents[2] / "agent_state.json"


def create_app(
    client: BridgeClient | None = None,
    guide_search: GuideSearch | None = None,
    type_chart: TypeChart | None = None,
    poll_interval: float = 0.04,
    state_file: Path | None = None,
) -> FastAPI:
    bridge = client or BridgeClient(
        host=os.environ.get("ANIL_BRIDGE_HOST", "127.0.0.1"),
        port=int(os.environ.get("ANIL_AI_PORT", "4567")),
    )
    chart = type_chart or TypeChart()
    basic = BasicSkills(bridge, poll_interval=poll_interval)
    battle = BattleSkills(bridge, type_chart=chart, poll_interval=poll_interval)
    menu = MenuSkills(bridge, poll_interval=poll_interval)
    guides = guide_search if guide_search is not None else GuideSearch()
    agent_state_path = state_file or _default_state_file()
    inbox = AgentInbox(agent_state_path.with_name("agent_inbox.json"))

    app = FastAPI(
        title="Pokémon Añil AI Local Server",
        version="0.5.0",
        description="Local HTTP hub, live radar dashboard, movement/battle/menu skills, and guide search for Pokémon Añil v4.14.",
    )

    @app.get("/", response_class=HTMLResponse)
    def dashboard_page() -> HTMLResponse:
        return HTMLResponse(content=DASHBOARD_HTML)

    @app.get("/health")
    def health() -> dict[str, Any]:
        try:
            pong = bridge.ping()
            return {"ok": True, "bridge": pong, "guide_pages": guides.page_count}
        except BridgeError as exc:
            return {"ok": False, "error": str(exc), "guide_pages": guides.page_count}

    @app.get("/dashboard/snapshot")
    def dashboard_snapshot(radius: int = Query(default=14, ge=4, le=25)) -> dict[str, Any]:
        agent_data: dict[str, Any] | None = None
        if agent_state_path.exists():
            agent_data = AgentMemory.load(agent_state_path).model_dump()

        try:
            state = basic.get_state()
            if state.battle is not None:
                state.battle = chart.enrich_battle(state.battle)
        except BridgeError as exc:
            return {"ok": False, "error": str(exc), "agent": agent_data}

        ascii_map: str | None = None
        frontiers: dict[str, list[int]] = {}
        events_out: list[dict[str, Any]] = []
        if state.player is not None:
            try:
                grid = bridge.get_map_grid(radius=radius)
                ascii_map = render_ascii_map(grid)
                reachable_set, frontiers = compute_reachable(grid, (grid.player_x, grid.player_y))
                for ev in grid.events[:30]:
                    is_reach = (ev.x, ev.y) in reachable_set or (
                        find_path_adjacent(
                            grid,
                            (grid.player_x, grid.player_y),
                            (ev.x, ev.y),
                            blocked={(ev.x, ev.y)},
                            allow_counter=True,
                        )
                        is not None
                    )
                    events_out.append(
                        {
                            "id": ev.id,
                            "name": ev.name,
                            "x": ev.x,
                            "y": ev.y,
                            "warp": ev.is_warp,
                            "to_map": ev.target_map_id,
                            "trigger": "touch" if ev.trigger in (1, 2) else "action",
                            "reachable": is_reach,
                        }
                    )
            except BridgeError:
                pass

        return {
            "ok": True,
            "state": state.model_dump(),
            "ascii_map": ascii_map,
            "frontiers": frontiers,
            "events": events_out,
            "agent": agent_data,
            "inbox": inbox.get_snapshot(),
        }

    @app.post("/agent/hint")
    def post_agent_hint(req: AgentHintRequest) -> dict[str, Any]:
        entry = inbox.enqueue_hint(req.hint, reset_goal=req.reset_goal)
        return {
            "ok": True,
            "hint_id": entry["id"],
            "user_hint": entry["text"],
            "reset_goal": entry["reset_goal"],
        }

    @app.post("/agent/answer")
    def post_agent_answer(req: AgentAnswerRequest) -> dict[str, Any]:
        ans = inbox.submit_answer(req.answer, question_id=req.question_id)
        return {
            "ok": True,
            "question_id": ans["question_id"],
            "answer": ans["answer"],
        }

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

    @app.post("/bridge/press")
    def bridge_press(req: PressRequest) -> dict[str, Any]:
        try:
            return bridge.press_button(req.button, frames=req.frames)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/bridge/hold")
    def bridge_hold(req: HoldButtonsRequest) -> dict[str, Any]:
        try:
            return bridge.hold_buttons(list(req.buttons), frames=req.frames)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/bridge/release")
    def bridge_release() -> dict[str, Any]:
        try:
            return bridge.release_all()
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

    @app.post("/skills/walk-towards", response_model=SkillResult)
    def skill_walk_towards(req: WalkTowardsRequest) -> SkillResult:
        try:
            return basic.walk_towards(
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

    @app.post("/skills/mart/buy", response_model=SkillResult)
    def skill_mart_buy(req: MartBuyRequest) -> SkillResult:
        try:
            return basic.mart_buy(req.item_index, quantity=req.quantity)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/mart/exit", response_model=SkillResult)
    def skill_mart_exit() -> SkillResult:
        try:
            return basic.mart_exit()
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

    @app.post("/skills/battle/throw-ball", response_model=SkillResult)
    def battle_throw_ball_endpoint(req: BattleThrowBallRequest) -> SkillResult:
        try:
            return battle.battle_throw_ball(ball_id=req.ball_id)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/battle/use-item", response_model=SkillResult)
    def battle_use_item_endpoint(req: BattleUseItemRequest) -> SkillResult:
        try:
            return battle.battle_use_item(req.item_id, party_slot=req.party_slot)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/menu/swap-lead", response_model=SkillResult)
    def menu_swap_lead_endpoint(req: SwapPartyLeadRequest) -> SkillResult:
        try:
            return menu.swap_party_lead(req.party_slot)
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/menu/use-item", response_model=SkillResult)
    def menu_use_item_endpoint(req: UseBagItemRequest) -> SkillResult:
        try:
            return menu.use_bag_item_out_of_battle(
                req.item_id,
                party_slot=req.party_slot,
                action=req.action,
            )
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/menu/save", response_model=SkillResult)
    def menu_save_endpoint() -> SkillResult:
        try:
            return menu.save_game()
        except BridgeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/skills/menu/forget-move", response_model=SkillResult)
    def menu_forget_move_endpoint(req: ChooseMoveToForgetRequest) -> SkillResult:
        try:
            return menu.choose_move_to_forget(req.slot)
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
