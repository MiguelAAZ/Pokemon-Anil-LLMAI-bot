from anil_bot.models import EventSummary, MapGrid
from anil_bot.pathfinding import (
    BIT_DOWN,
    BIT_LEFT,
    BIT_RIGHT,
    BIT_UP,
    compute_reachable,
    find_path,
    find_path_adjacent,
    render_ascii_map,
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


def test_render_ascii_map_and_frontiers() -> None:
    warp = EventSummary(id=1, name="Salida", x=2, y=3, is_warp=True, target_map_id=4)
    npc = EventSummary(id=2, name="Oak", x=1, y=1, is_warp=False)
    grid = make_grid(4, 4, events=[warp, npc])
    grid.player_x = 0
    grid.player_y = 1
    grid.passable[0][0] = 0
    grid.passable[0][1] &= ~BIT_LEFT
    grid.passable[1][0] &= ~BIT_UP
    grid.terrain = [[None for _ in range(4)] for _ in range(4)]
    grid.terrain[2][3] = "TallGrass"

    ascii_map = render_ascii_map(grid)
    assert "@" in ascii_map
    assert "W" in ascii_map
    assert "E" in ascii_map
    assert "G" in ascii_map
    assert "#" in ascii_map

    reachable, frontiers = compute_reachable(grid, (0, 1))
    assert (0, 0) not in reachable
    assert frontiers["east"][0] == 3
    assert frontiers["south"][1] == 3


def test_find_path_adjacent_over_counter() -> None:
    # Joy at (10, 6), solid counter at (10, 7), player at (10, 16)
    passable = [[ALL_DIRS for _ in range(21)] for _ in range(18)]
    # Block counter row y=7 completely and Joy tile (10, 6)
    for x in range(21):
        passable[7][x] = 0
        passable[6][x] &= ~BIT_DOWN
        passable[8][x] &= ~BIT_UP
    passable[6][10] = 0

    joy = EventSummary(id=6, name="Joy", x=10, y=6, through=False, is_warp=False)
    grid = MapGrid(
        map_id=31,
        map_name="Centro Pokémon",
        width=21,
        height=18,
        origin_x=0,
        origin_y=0,
        grid_w=21,
        grid_h=18,
        player_x=10,
        player_y=16,
        passable=passable,
        events=[joy],
    )
    res = find_path_adjacent(grid, (10, 16), (10, 6), blocked={(10, 6)}, allow_counter=True)
    assert res is not None
    steps, face_dir = res
    assert face_dir == "UP"
    assert len(steps) == 8  # (10, 16) -> (10, 8)
    assert all(s == "UP" for s in steps)
