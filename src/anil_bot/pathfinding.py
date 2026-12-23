from __future__ import annotations

import heapq
from collections import deque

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


def _terrain_at(grid: MapGrid, x: int, y: int) -> str | None:
    row = y - grid.origin_y
    col = x - grid.origin_x
    if 0 <= row < len(grid.terrain) and 0 <= col < len(grid.terrain[row]):
        return grid.terrain[row][col]
    return None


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


def compute_reachable(
    grid: MapGrid,
    start: tuple[int, int],
    blocked: set[tuple[int, int]] | None = None,
) -> tuple[set[tuple[int, int]], dict[str, list[int]]]:
    """Run BFS from start across MapGrid passability bitmasks.

    Returns (reachable_tiles, frontiers_dict).
    """
    if not _in_grid(grid, start[0], start[1]):
        return set(), {}

    blocked_tiles = blocked or set()
    visited: set[tuple[int, int]] = {start}
    queue: deque[tuple[int, int]] = deque([start])

    while queue:
        cx, cy = queue.popleft()
        mask = _pass_mask(grid, cx, cy)
        for _dir_name, dx, dy, bit in DIRECTIONS:
            if (mask & bit) == 0:
                continue
            nx, ny = cx + dx, cy + dy
            if not _in_grid(grid, nx, ny):
                continue
            if _terrain_at(grid, nx, ny) == "Ledge":
                if (_pass_mask(grid, nx, ny) & bit) == 0:
                    continue
                lx, ly = cx + 2 * dx, cy + 2 * dy
                if not _in_grid(grid, lx, ly):
                    continue
                if _pass_mask(grid, lx, ly) == 0:
                    continue
                nxt = (lx, ly)
            else:
                nxt = (nx, ny)
            if nxt in visited or nxt in blocked_tiles:
                continue
            visited.add(nxt)
            queue.append(nxt)

    north = min(visited, key=lambda p: (p[1], abs(p[0] - start[0])))
    south = max(visited, key=lambda p: (p[1], -abs(p[0] - start[0])))
    west = min(visited, key=lambda p: (p[0], abs(p[1] - start[1])))
    east = max(visited, key=lambda p: (p[0], -abs(p[1] - start[1])))
    frontiers = {
        "north": [north[0], north[1]],
        "south": [south[0], south[1]],
        "west": [west[0], west[1]],
        "east": [east[0], east[1]],
    }
    return visited, frontiers


def render_ascii_map(grid: MapGrid) -> str:
    """Render a compact ASCII map of the MapGrid window with coordinate headers."""
    end_x = grid.origin_x + grid.grid_w - 1
    end_y = grid.origin_y + grid.grid_h - 1
    ev_by_pos: dict[tuple[int, int], tuple[bool, bool]] = {}
    for ev in grid.events:
        prev = ev_by_pos.get((ev.x, ev.y))
        is_warp = ev.is_warp or (prev[0] if prev else False)
        ev_by_pos[(ev.x, ev.y)] = (is_warp, True)

    lines: list[str] = [
        f"x={grid.origin_x}..{end_x}, y={grid.origin_y}..{end_y}",
        "    " + "".join(str(x % 10) for x in range(grid.origin_x, end_x + 1)),
    ]
    for ry in range(grid.grid_h):
        y = grid.origin_y + ry
        row_chars: list[str] = []
        for rx in range(grid.grid_w):
            x = grid.origin_x + rx
            if (x, y) == (grid.player_x, grid.player_y):
                row_chars.append("@")
                continue
            ev_info = ev_by_pos.get((x, y))
            if ev_info is not None:
                row_chars.append("W" if ev_info[0] else "E")
                continue
            terr = None
            if ry < len(grid.terrain) and rx < len(grid.terrain[ry]):
                terr = grid.terrain[ry][rx]
            if terr in ("Grass", "TallGrass"):
                row_chars.append("G")
                continue
            if terr in ("Water", "StillWater", "DeepWater", "Waterfall"):
                row_chars.append("~")
                continue
            if terr == "Ledge":
                row_chars.append("L")
                continue
            mask = grid.passable[ry][rx]
            row_chars.append("." if mask > 0 else "#")
        lines.append(f"{y:3d} {''.join(row_chars)}")
    return "\n".join(lines)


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
            if not _in_grid(grid, nx, ny):
                continue
            if _terrain_at(grid, nx, ny) == "Ledge":
                if (_pass_mask(grid, nx, ny) & bit) == 0:
                    continue
                lx, ly = cx + 2 * dx, cy + 2 * dy
                if not _in_grid(grid, lx, ly):
                    continue
                if _pass_mask(grid, lx, ly) == 0:
                    continue
                nxt = (lx, ly)
            else:
                nxt = (nx, ny)
            if nxt in blocked_tiles:
                continue

            ng = g + 1
            if ng < best_g.get(nxt, 1_000_000_000):
                best_g[nxt] = ng
                came_from[nxt] = (cur, dir_name)
                counter += 1
                heapq.heappush(open_heap, (ng + h(nxt[0], nxt[1]), ng, counter, nxt[0], nxt[1]))

    return None


def find_path_adjacent(
    grid: MapGrid,
    start: tuple[int, int],
    target: tuple[int, int],
    blocked: set[tuple[int, int]] | None = None,
    allow_counter: bool = True,
) -> tuple[list[str], str] | None:
    """Find the shortest path to a tile adjacent to target (or across a 1-tile counter).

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

    if not candidates and allow_counter:
        for dir_name, dx, dy, _bit in DIRECTIONS:
            mid = (target[0] + dx, target[1] + dy)
            adj = (target[0] + 2 * dx, target[1] + 2 * dy)
            if not _in_grid(grid, mid[0], mid[1]) or not _in_grid(grid, adj[0], adj[1]):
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
