from anil_bot.models import EventSummary, MapGrid
from anil_bot.pathfinding import (
    BIT_DOWN,
    BIT_LEFT,
    BIT_RIGHT,
    BIT_UP,
    find_path,
    find_path_adjacent,
    solid_event_tiles,
)

ALL_DIRS = BIT_UP | BIT_DOWN | BIT_LEFT | BIT_RIGHT


def make_grid(
    width: int,
    height: int,
    passable: list[list[int]] | None = None,
    events: list[EventSummary] | None = None,
) -> MapGrid:
    if passable is None:
        passable = [[ALL_DIRS for _ in range(width)] for _ in range(height)]
    return MapGrid(
        map_id=1,
        map_name="Test Map",
        width=width,
        height=height,
        origin_x=0,
        origin_y=0,
        grid_w=width,
        grid_h=height,
        player_x=0,
        player_y=0,
        passable=passable,
        events=events or [],
    )


def test_find_path_around_wall() -> None:
    grid = make_grid(5, 5)
    # Vertical wall at x=2 for y=0..3 (must go around via y=4)
    for y in range(4):
        grid.passable[y][1] &= ~BIT_RIGHT
        grid.passable[y][2] = 0
        grid.passable[y][3] &= ~BIT_LEFT

    path = find_path(grid, (0, 0), (4, 0))
    assert path is not None
    # Verify simulation lands on (4, 0)
    x, y = 0, 0
    deltas = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
    for step in path:
        dx, dy = deltas[step]
        x += dx
        y += dy
        assert (x, y) not in {(2, 0), (2, 1), (2, 2), (2, 3)}
    assert (x, y) == (4, 0)


def test_one_way_ledge() -> None:
    grid = make_grid(3, 3)
    # Ledge at y=1: can go DOWN from y=0 to y=1 and y=1 to y=2, but CANNOT go UP from y=2 to y=1
    grid.passable[2][0] &= ~BIT_UP
    grid.passable[2][1] &= ~BIT_UP
    grid.passable[2][2] &= ~BIT_UP

    assert find_path(grid, (1, 0), (1, 2)) == ["DOWN", "DOWN"]
    assert find_path(grid, (1, 2), (1, 0)) is None


def test_find_path_adjacent_avoids_solid_event() -> None:
    npc = EventSummary(id=7, name="Prof. Oak", x=2, y=2, through=False, is_warp=False)
    rock = EventSummary(id=8, name="Rock", x=1, y=2, through=False, is_warp=False)
    grid = make_grid(4, 4, events=[npc, rock])
    blocked = solid_event_tiles(grid, exclude_event_id=7)

    result = find_path_adjacent(grid, (0, 2), (2, 2), blocked=blocked)
    assert result is not None
    steps, face_dir = result
    assert len(steps) == 3  # e.g. UP, RIGHT, RIGHT -> (2, 1) facing DOWN
    assert face_dir in {"UP", "DOWN", "LEFT", "RIGHT"}


def test_unreachable_goal_returns_none() -> None:
    grid = make_grid(3, 3)
    grid.passable[0][1] = 0
    grid.passable[1][1] = 0
    grid.passable[2][1] = 0
    grid.passable[0][0] &= ~BIT_RIGHT
    grid.passable[1][0] &= ~BIT_RIGHT
    grid.passable[2][0] &= ~BIT_RIGHT

    assert find_path(grid, (0, 0), (2, 0)) is None
