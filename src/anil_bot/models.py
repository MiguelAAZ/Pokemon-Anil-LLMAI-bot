from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DirectionName = Literal["UP", "DOWN", "LEFT", "RIGHT"]
ButtonName = Literal[
    "UP",
    "DOWN",
    "LEFT",
    "RIGHT",
    "USE",
    "BACK",
    "ACTION",
    "SPECIAL",
    "AUX1",
    "AUX2",
    "C",
    "B",
    "A",
    "X",
    "Y",
    "Z",
    "L",
    "R",
]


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
    item: str = ""
    moves: list[MoveSummary] = Field(default_factory=list)


class BagItemSummary(BaseModel):
    id: str
    name: str
    pocket: int = 1
    quantity: int = 1


class BagMenuItemSummary(BaseModel):
    index: int
    id: str
    name: str
    quantity: int = 1


class BagMenuState(BaseModel):
    pocket: int = 1
    pocket_name: str = ""
    cursor_index: int = 0
    current_item: str | None = None
    ball_pocket: int = 3
    items: list[BagMenuItemSummary] = Field(default_factory=list)


class PauseMenuState(BaseModel):
    cursor_index: int = 0
    commands: list[str] = Field(default_factory=list)


class PartyMenuState(BaseModel):
    cursor_index: int = 0
    switching: bool = False
    party_size: int = 0


class ForgetMoveEntry(BaseModel):
    slot: int
    id: str
    name: str
    type: str = "NORMAL"
    category: str = "physical"
    power: int = 0
    pp: int = 0


class ForgetMoveState(BaseModel):
    pokemon_name: str = ""
    cursor_index: int = 0
    current_moves: list[ForgetMoveEntry] = Field(default_factory=list)
    new_move: ForgetMoveEntry | None = None


class BattleMoveSummary(BaseModel):
    slot: int
    id: str
    name: str
    type: str = "NORMAL"
    category: str = "physical"
    power: int = 0
    accuracy: int = 100
    pp: int = 0
    total_pp: int = 0
    effectiveness: float | None = None
    stab: bool = False


class BattlerSummary(BaseModel):
    index: int
    name: str
    species: str
    level: int
    hp: int
    total_hp: int
    hp_pct: float = 100.0
    types: list[str] = Field(default_factory=list)
    status: str = "NONE"
    fainted: bool = False
    stages: dict[str, int] = Field(default_factory=dict)
    ability: str = ""
    item: str = ""
    moves: list[BattleMoveSummary] = Field(default_factory=list)


class BattleState(BaseModel):
    in_battle: bool = True
    phase: str = "animating"
    scene: str | None = None
    wild: bool = False
    trainer: bool = False
    turn_count: int = 0
    active_idx: int = 0
    can_cancel: bool = False
    cursor_index: int = 0
    player_active: list[BattlerSummary] = Field(default_factory=list)
    opponent_active: list[BattlerSummary] = Field(default_factory=list)


class ChoiceMenu(BaseModel):
    commands: list[str]
    default: int = 0
    cancel: int = 0


class MartItemSummary(BaseModel):
    index: int
    id: str
    name: str
    price: int = 0


class MartState(BaseModel):
    phase: str = "buy_list"
    cursor_index: int = 0
    money: int = 0
    stock: list[MartItemSummary] = Field(default_factory=list)
    text: str | None = None
    item: str | None = None
    max_quantity: int | None = None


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
    has_graphic: bool = True
    has_commands: bool = True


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
    bridge_version: str = "0.2.0"
    frame: int = 0
    scene: str | None = None
    mode: str = "unknown"
    player: PlayerState | None = None
    party: list[PokemonSummary] = Field(default_factory=list)
    bag: list[BagItemSummary] = Field(default_factory=list)
    dialogue: DialogueState = Field(default_factory=DialogueState)
    nearby_events: list[EventSummary] = Field(default_factory=list)
    battle: BattleState | None = None
    mart: MartState | None = None
    bag_menu: BagMenuState | None = None
    pause_menu: PauseMenuState | None = None
    party_menu: PartyMenuState | None = None
    forget_move: ForgetMoveState | None = None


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
    data: dict[str, object] = Field(default_factory=dict)


class PressRequest(BaseModel):
    button: ButtonName = "USE"
    frames: int = Field(default=4, ge=1, le=120)


class HoldButtonsRequest(BaseModel):
    buttons: list[ButtonName] = Field(min_length=1)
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


class WalkTowardsRequest(BaseModel):
    x: int
    y: int
    max_steps: int = Field(default=60, ge=1, le=300)
    radius: int = Field(default=18, ge=1, le=25)


class InteractEventRequest(BaseModel):
    event_id: int
    max_steps: int = Field(default=40, ge=1, le=200)


class EnterWarpRequest(BaseModel):
    event_id: int
    max_steps: int = Field(default=40, ge=1, le=200)


class AdvanceDialogueRequest(BaseModel):
    max_presses: int = Field(default=30, ge=1, le=100)


class SelectChoiceRequest(BaseModel):
    index: int = Field(ge=0)


class BattleUseMoveRequest(BaseModel):
    slot: int = Field(ge=0, le=3)


class BattleSwitchRequest(BaseModel):
    party_slot: int = Field(ge=0, le=5)


class BattleWaitMenuRequest(BaseModel):
    timeout: float = Field(default=8.0, gt=0.2, le=30.0)


class AgentHintRequest(BaseModel):
    hint: str = Field(min_length=1, max_length=400)
    reset_goal: bool = True


class MartBuyRequest(BaseModel):
    item_index: int = Field(ge=0)
    quantity: int = Field(default=1, ge=1, le=99)


class BattleThrowBallRequest(BaseModel):
    ball_id: str | None = None


class BattleUseItemRequest(BaseModel):
    item_id: str = Field(min_length=1)
    party_slot: int = Field(default=0, ge=0, le=5)


class AgentAnswerRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=400)
    question_id: str | None = None


class SwapPartyLeadRequest(BaseModel):
    party_slot: int = Field(ge=1, le=5)


class UseBagItemRequest(BaseModel):
    item_id: str = Field(min_length=1)
    party_slot: int | None = Field(default=None, ge=0, le=5)
    action: Literal["use", "give"] = "use"


class ChooseMoveToForgetRequest(BaseModel):
    slot: int = Field(ge=-1, le=3)
