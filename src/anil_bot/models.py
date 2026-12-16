from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


DirectionName = Literal["UP", "DOWN", "LEFT", "RIGHT"]


class MoveSummary(BaseModel):
    id: str
    name: str
    pp: int
    total_pp: int


class PokemonSummary(BaseModel):
    slot: int
    name: str
    species: str
    level: int
    hp: int
    total_hp: int
    status: str = "NONE"
    fainted: bool = False
    moves: list[MoveSummary] = Field(default_factory=list)


class ChoiceMenu(BaseModel):
    commands: list[str]
    default: int = 0
    cancel: int = 0


class DialogueState(BaseModel):
    active: bool = False
    text: str | None = None
    choices: ChoiceMenu | None = None
    recent: list[str] = Field(default_factory=list)


class EventSummary(BaseModel):
    id: int
    name: str = ""
    x: int
    y: int
    direction: int = 2
    trigger: int = 0
    through: bool = False
    is_warp: bool = False
    target_map_id: int | None = None


class PlayerState(BaseModel):
    map_id: int
    map_name: str = ""
    x: int
    y: int
    direction: int
    dir_name: str
    moving: bool = False
    money: int = 0
    badges: int = 0
    level_cap: int | None = None
    in_event: bool = False


class GameState(BaseModel):
    bridge_version: str = "0.1.0"
    frame: int = 0
    scene: str | None = None
    mode: str = "unknown"
    player: PlayerState | None = None
    party: list[PokemonSummary] = Field(default_factory=list)
    dialogue: DialogueState = Field(default_factory=DialogueState)
    nearby_events: list[EventSummary] = Field(default_factory=list)
    battle: dict[str, Any] | None = None


class MapGrid(BaseModel):
    map_id: int
    map_name: str = ""
    width: int
    height: int
    origin_x: int
    origin_y: int
    grid_w: int
    grid_h: int
    player_x: int
    player_y: int
    passable: list[list[int]]
    terrain: list[list[str | None]] = Field(default_factory=list)
    events: list[EventSummary] = Field(default_factory=list)


class SkillResult(BaseModel):
    success: bool
    reason: str
    steps_taken: int = 0
    state: GameState | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class PressRequest(BaseModel):
    button: str
    frames: int = Field(default=4, ge=1, le=120)


class TurnRequest(BaseModel):
    direction: DirectionName


class StepRequest(BaseModel):
    direction: DirectionName
    wait_timeout: float = Field(default=1.2, gt=0.1, le=5.0)


class WalkToRequest(BaseModel):
    x: int
    y: int
    max_steps: int = Field(default=60, ge=1, le=300)
    radius: int = Field(default=18, ge=1, le=25)


class InteractEventRequest(BaseModel):
    event_id: int
    max_steps: int = Field(default=40, ge=1, le=200)


class AdvanceDialogueRequest(BaseModel):
    max_presses: int = Field(default=30, ge=1, le=100)


class SelectChoiceRequest(BaseModel):
    index: int = Field(ge=0)
