from __future__ import annotations

import heapq

from anil_bot.models import MapGrid

BIT_UP = 1
BIT_DOWN = 2
BIT_LEFT = 4
BIT_RIGHT = 8

DIRECTIONS: list[tuple[str, int, int, int]] = [
    ("UP", 0, -1, BIT_UP),
    ("DOWN", 0, 1, BIT_DOWN),
    ("LEFT", -1, 0, BIT_LEFT),
    ("RIGHT", 1, 0, BIT_RIGHT),
]

OPPOSITE_DIR: dict[str, str] = {
    "UP": "DOWN",
    "DOWN": "UP",
    "LEFT": "RIGHT",
    "RIGHT": "LEFT",
}


def _in_grid(grid: MapGrid, x: int, y: int) -> bool:
    return (
        grid.origin_x <= x < grid.origin_x + grid.grid_w
        and grid.origin_y <= y < grid.origin_y + grid.grid_h
    )


def _pass_mask(grid: MapGrid, x: int, y: int) -> int:
    row = y - grid.origin_y
    col = x - grid.origin_x
    return grid.passable[row][col]


def solid_event_tiles(
    grid: MapGrid,
    exclude_event_id: int | None = None,
) -> set[tuple[int, int]]:
    """Return coordinates occupied by non-passable events in the grid."""
    blocked: set[tuple[int, int]] = set()
    for ev in grid.events:
        if exclude_event_id is not None and ev.id == exclude_event_id:
            continue
        if not ev.through and not ev.is_warp:
            blocked.add((ev.x, ev.y))
    return blocked


def find_path(
    grid: MapGrid,
    start: tuple[int, int],
    goal: tuple[int, int],
    blocked: set[tuple[int, int]] | None = None,
) -> list[str] | None:
    """Compute an A* path of direction names within the local MapGrid window."""
    if not _in_grid(grid, start[0], start[1]) or not _in_grid(grid, goal[0], goal[1]):
        return None
    if start == goal:
        return []

    blocked_tiles = blocked or set()
    if goal in blocked_tiles:
        return None

    def h(x: int, y: int) -> int:
        return abs(x - goal[0]) + abs(y - goal[1])

    counter = 0
    open_heap: list[tuple[int, int, int, int, int]] = [
        (h(start[0], start[1]), 0, counter, start[0], start[1])
    ]
    best_g: dict[tuple[int, int], int] = {start: 0}
    came_from: dict[tuple[int, int], tuple[tuple[int, int], str]] = {}

    while open_heap:
        _f, g, _c, cx, cy = heapq.heappop(open_heap)
        cur = (cx, cy)
        if cur == goal:
            steps: list[str] = []
            while cur != start:
                prev, move_dir = came_from[cur]
                steps.append(move_dir)
                cur = prev
            steps.reverse()
            return steps

        if g > best_g.get(cur, 1_000_000_000):
            continue

        mask = _pass_mask(grid, cx, cy)
        for dir_name, dx, dy, bit in DIRECTIONS:
            if (mask & bit) == 0:
                continue
            nx, ny = cx + dx, cy + dy
            nxt = (nx, ny)
            if not _in_grid(grid, nx, ny):
                continue
            if nxt in blocked_tiles:
                continue

            ng = g + 1
            if ng < best_g.get(nxt, 1_000_000_000):
                best_g[nxt] = ng
                came_from[nxt] = (cur, dir_name)
                counter += 1
                heapq.heappush(open_heap, (ng + h(nx, ny), ng, counter, nx, ny))

    return None


def find_path_adjacent(
    grid: MapGrid,
    start: tuple[int, int],
    target: tuple[int, int],
    blocked: set[tuple[int, int]] | None = None,
) -> tuple[list[str], str] | None:
    """Find the shortest path to any tile orthogonally adjacent to target.

    Returns (steps, face_direction_towards_target), or None if unreachable.
    """
    candidates: list[tuple[list[str], str]] = []
    blocked_tiles = blocked or set()

    for dir_name, dx, dy, _bit in DIRECTIONS:
        adj = (target[0] + dx, target[1] + dy)
        if not _in_grid(grid, adj[0], adj[1]):
            continue
        if adj != start and adj in blocked_tiles:
            continue
        path = find_path(grid, start, adj, blocked=blocked_tiles)
        if path is not None:
            face_dir = OPPOSITE_DIR[dir_name]
            candidates.append((path, face_dir))

    if not candidates:
        return None
    candidates.sort(key=lambda item: len(item[0]))
    return candidates[0]
