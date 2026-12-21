"""Procedural puzzle generator for XOR maps (pure Python).

Generation logic
----------------
A generator that just scatters objects on a grid mostly produces unsolvable
or trivial boards.  This generator works the other way around: it *constructs
a clean intended solution first*, then verifies the finished map with the
exact breadth-first solver from :mod:`xorclone.solver`.  A map is accepted
only when the solver confirms that the solver-optimal number of moves falls
into the requested difficulty band.

Three construction families are used:

``study`` (этюд, 1 ход)
    Zero masks; the active shield stands in a tiny chamber with the open exit
    as its only passable neighbour.  The unique winning move takes exactly one
    move (``SolveResult.instant_wins`` contains exactly that direction).

``maze`` (лабиринт)
    A perfect maze carved by randomized depth-first search.  The shield starts
    in one cell and walks the unique corridor path to the exit, collecting
    masks placed on the path.  For more interesting routing, extra masks sit
    at the ends of side branches, so the player has to detour and come back.
    Straight corridor tiles on the route can become H/V force fields matching
    the direction of travel, which the shield breaks through on its way.

``duo`` (дуэт щитов)
    Two disconnected mini-mazes.  Questor (B) collects all masks in the first
    one, then the player has to swap to Magus (A) who reaches the exit in the
    second one.  The swap move is therefore part of every optimal solution.

Difficulty bands (minimum number of moves, verified by BFS):

===========  =========================
``study``    1 (unique winning move)
``easy``     2–6
``medium``   7–12
``hard``     13–20
``expert``   21–36
``mixed``    pack with studies + multi-move maps
===========  =========================
"""

from __future__ import annotations

import random
import secrets
from collections import deque
from dataclasses import dataclass
from typing import Iterable

from .engine import H, W
from .levelkit import template_level, validate_rows
from .maps import Level
from .solver import solve


@dataclass(frozen=True)
class Difficulty:
    key: str
    title: str
    short: str
    lo: int
    hi: int
    description: str


DIFFICULTIES: dict[str, Difficulty] = {
    "study": Difficulty(
        "study", "Этюд · решение в 1 ход", "1 ход", 1, 1,
        "Изящная миниатюра: единственный верный ход сразу приводит щит к открытому выходу.",
    ),
    "easy": Difficulty(
        "easy", "Лёгкая · 2–6 ходов", "2–6", 2, 6,
        "Небольшой лабиринт или дуэт щитов: пара масок и короткий путь.",
    ),
    "medium": Difficulty(
        "medium", "Средняя · 7–12 ходов", "7–12", 7, 12,
        "Лабиринт с боковыми карманами или два щита, которые действуют по очереди.",
    ),
    "hard": Difficulty(
        "hard", "Сложная · 13–20 ходов", "13–20", 13, 20,
        "Длинный маршрут с несколькими масками, полями и обязательной сменой щита.",
    ),
    "expert": Difficulty(
        "expert", "Эксперт · 21–36 ходов", "21–36", 21, 36,
        "Большой лабиринт или дуэт щитов с длинным оптимальным решением.",
    ),
    "mixed": Difficulty(
        "mixed", "Смешанный набор · 1 ход + многоходовые", "микс", 1, 36,
        "В наборе чередуются этюды с решением в один ход и многоходовые головоломки.",
    ),
}

DIFFICULTY_ORDER: tuple[str, ...] = ("study", "easy", "medium", "hard", "expert", "mixed")
MULTI_KEYS: tuple[str, ...] = ("easy", "medium", "hard", "expert")

_DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_STUDY_SUFFIX = {
    (1, 0): "вправо", (-1, 0): "влево", (0, 1): "вниз", (0, -1): "вверх",
}
_ADJECTIVES = (
    "Тихий", "Тёмный", "Забытый", "Сияющий", "Коварный", "Древний",
    "Хрустальный", "Полуночный", "Последний", "Тайный", "Гулкий", "Медный",
    "Ледяной", "Звёздный", "Изломанный", "Скрытый",
)
_NOUNS = (
    "лабиринт", "предел", "чертог", "механизм", "шёпот", "лаз", "каскад",
    "узел", "контур", "порог", "зеркало", "разлом", "гребень", "коридор",
)


class GenerationError(RuntimeError):
    """Raised when no verified map could be produced for the request."""


@dataclass(frozen=True)
class GeneratedLevel:
    """A generated map together with the solver's verdict."""

    level: Level
    difficulty: str
    family: str
    min_moves: int
    solution: tuple[int, ...]
    instant_wins: tuple[int, ...]
    masks: int
    seed: int
    attempts: int = 1
    solver_states: int = 0

    @property
    def title(self) -> str:
        return self.level.title

    @property
    def rows(self) -> tuple[str, ...]:
        return self.level.rows

    @property
    def solution_text(self) -> str:
        from .solver import ACTION_ARROWS

        return " ".join(ACTION_ARROWS[a] for a in self.solution)

    def summary(self) -> str:
        family = {"study": "этюд", "maze": "лабиринт", "duo": "дуэт щитов"}.get(
            self.family, self.family
        )
        return (
            f"{self.title} · {family} · минимум {self.min_moves} ход(ов) · "
            f"масок: {self.masks}"
        )


def normalize_difficulty(difficulty: str | int) -> str:
    if isinstance(difficulty, int):
        keys = DIFFICULTY_ORDER
        if not 1 <= difficulty <= len(keys):
            raise ValueError(f"unknown difficulty index: {difficulty}")
        return keys[difficulty - 1]
    key = str(difficulty).strip().lower()
    if key not in DIFFICULTIES:
        raise ValueError(f"unknown difficulty: {difficulty!r}")
    return key


# ---------------------------------------------------------------------------
# Grid helpers
# ---------------------------------------------------------------------------
def _empty_grid() -> list[list[str]]:
    return [["#"] * W for _ in range(H)]


def _grid_to_rows(grid: list[list[str]]) -> tuple[str, ...]:
    return tuple("".join(row) for row in grid)


def _put_a_niche(grid: list[list[str]]) -> None:
    """Place the reserve Magus shield in an enclosed 1-tile niche at (2, 2)."""
    grid[2][2] = "A"


def _title(rng: random.Random, prefix: str = "") -> str:
    name = f"{rng.choice(_ADJECTIVES)} {rng.choice(_NOUNS)}"
    return f"{prefix}{name}" if not prefix else f"{prefix}: {name}"


# ---------------------------------------------------------------------------
# Random perfect maze on a cell grid
# ---------------------------------------------------------------------------
def _random_maze(rng: random.Random, cw: int, ch: int) -> dict[tuple[int, int], list[tuple[int, int]]]:
    adj: dict[tuple[int, int], list[tuple[int, int]]] = {
        (x, y): [] for x in range(cw) for y in range(ch)
    }
    start = (rng.randrange(cw), rng.randrange(ch))
    visited = {start}
    stack = [start]
    while stack:
        x, y = stack[-1]
        nbrs = [
            (x + dx, y + dy) for dx, dy in _DIRS
            if 0 <= x + dx < cw and 0 <= y + dy < ch and (x + dx, y + dy) not in visited
        ]
        if not nbrs:
            stack.pop()
            continue
        nx, ny = rng.choice(nbrs)
        adj[(x, y)].append((nx, ny))
        adj[(nx, ny)].append((x, y))
        visited.add((nx, ny))
        stack.append((nx, ny))
    return adj


def _cell_distances(adj: dict, start: tuple[int, int]) -> dict[tuple[int, int], int]:
    dist = {start: 0}
    q = deque([start])
    while q:
        cur = q.popleft()
        for nxt in adj[cur]:
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                q.append(nxt)
    return dist


def _cell_path(adj: dict, start: tuple[int, int], goal: tuple[int, int]) -> list[tuple[int, int]]:
    parent: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            break
        for nxt in adj[cur]:
            if nxt not in parent:
                parent[nxt] = cur
                q.append(nxt)
    path = [goal]
    while parent[path[-1]] is not None:
        path.append(parent[path[-1]])
    path.reverse()
    return path


def _paint_maze(grid: list[list[str]], adj: dict, cw: int, ch: int,
                ox: int, oy: int, rng: random.Random) -> None:
    """Carve the maze into ``grid`` at tile offset ``(ox, oy)``."""
    for cy in range(ch):
        for cx in range(cw):
            tx, ty = ox + 2 * cx + 1, oy + 2 * cy + 1
            grid[ty][tx] = "."
            for nx, ny in adj[(cx, cy)]:
                if nx > cx:
                    grid[ty][tx + 1] = "."
                elif ny > cy:
                    grid[ty + 1][tx] = "."
    # A few cracked bricks inside the maze block make the walls less uniform.
    tw, th = 2 * cw + 1, 2 * ch + 1
    for ty in range(oy + 1, oy + th - 1):
        for tx in range(ox + 1, ox + tw - 1):
            if grid[ty][tx] == "#" and rng.random() < 0.055:
                grid[ty][tx] = "!"


def _cell_center(ox: int, oy: int, cell: tuple[int, int]) -> tuple[int, int]:
    return ox + 2 * cell[0] + 1, oy + 2 * cell[1] + 1


def _tile_path_from_cells(cells: list[tuple[int, int]], ox: int, oy: int) -> list[tuple[int, int]]:
    """Convert a cell path into tile coordinates (cell centres + midpoints)."""
    tiles: list[tuple[int, int]] = []
    for i, cell in enumerate(cells):
        cx, cy = _cell_center(ox, oy, cell)
        if i == 0:
            tiles.append((cx, cy))
        else:
            px, py = _cell_center(ox, oy, cells[i - 1])
            tiles.append(((px + cx) // 2, (py + cy) // 2))
            tiles.append((cx, cy))
    return tiles


def _tile_distances(floor: set[tuple[int, int]], sources: Iterable[tuple[int, int]]) -> tuple[
        dict[tuple[int, int], int], dict[tuple[int, int], tuple[int, int] | None]]:
    """BFS over corridor tiles; returns distances and parents (forest roots)."""
    dist: dict[tuple[int, int], int] = {}
    parent: dict[tuple[int, int], tuple[int, int] | None] = {}
    q: deque[tuple[int, int]] = deque()
    for s in sources:
        if s in floor and s not in dist:
            dist[s] = 0
            parent[s] = None
            q.append(s)
    while q:
        x, y = q.popleft()
        for dx, dy in _DIRS:
            nb = (x + dx, y + dy)
            if nb in floor and nb not in dist:
                dist[nb] = dist[(x, y)] + 1
                parent[nb] = (x, y)
                q.append(nb)
    return dist, parent


def _straight_dir(prev: tuple[int, int], cur: tuple[int, int],
                  nxt: tuple[int, int]) -> str | None:
    if prev[0] == nxt[0] and prev[0] == cur[0] and prev[1] != cur[1] != nxt[1]:
        return "w"  # vertical travel -> V-field (cyan)
    if prev[1] == nxt[1] and prev[1] == cur[1] and prev[0] != cur[0] != nxt[0]:
        return "g"  # horizontal travel -> H-field (green)
    return None


def _decorate_fields(grid: list[list[str]], path: list[tuple[int, int]],
                     rng: random.Random, probability: float,
                     skip: set[tuple[int, int]]) -> None:
    for i in range(1, len(path) - 1):
        tx, ty = path[i]
        if (tx, ty) in skip or grid[ty][tx] != ".":
            continue
        field = _straight_dir(path[i - 1], path[i], path[i + 1])
        if field is not None and rng.random() < probability:
            grid[ty][tx] = field


# ---------------------------------------------------------------------------
# Construction family 1: one-move study
# ---------------------------------------------------------------------------
def _build_study(rng: random.Random, title: str, **_) -> GeneratedLevel:
    grid = _empty_grid()
    bx = rng.randint(8, 22)
    by = rng.randint(8, 22)
    dx, dy = rng.choice(_DIRS)
    gx, gy = bx + dx, by + dy

    # Only the exit is reachable from the shield; the other three neighbours
    # stay solid walls, so there is exactly one legal (and winning) move.
    grid[by][bx] = "B"
    grid[gy][gx] = "G"

    # A tiny decorative chamber around the exit (perpendicular / beyond it).
    px, py = -dy, dx  # perpendicular axis
    for k in (1, 2):
        for side in (-1, 0, 1):
            cx = gx + dx * k + px * side
            cy = gy + dy * k + py * side
            if 1 <= cx < W - 1 and 1 <= cy < H - 1:
                grid[cy][cx] = "."
    for side in (-1, 1):
        cx, cy = gx + px * side, gy + py * side
        if 1 <= cx < W - 1 and 1 <= cy < H - 1 and (cx, cy) != (bx, by):
            grid[cy][cx] = "."
    grid[gy][gx] = "G"
    # Crack the walls in the chamber corners for a hand-drawn look.
    for k in (1, 2):
        for side in (-1, 1):
            cx = gx + dx * k + px * side * 2
            cy = gy + dy * k + py * side * 2
            if 1 <= cx < W - 1 and 1 <= cy < H - 1 and grid[cy][cx] == "#" and rng.random() < 0.5:
                grid[cy][cx] = "!"
    _put_a_niche(grid)

    rows = _grid_to_rows(grid)
    res = solve(rows)
    ok = (
        res.solved and res.min_moves == 1 and len(res.instant_wins) == 1
        and res.solution == (res.instant_wins[0],)
        and sum(row.count("m") for row in rows) == 0
    )
    if not ok:
        raise GenerationError("study did not verify as a unique one-move puzzle")
    if title is None:
        title = f"Этюд: один ход {_STUDY_SUFFIX[(dx, dy)]}"
    return GeneratedLevel(
        level=Level(number=1, title=title, rows=rows),
        difficulty="study",
        family="study",
        min_moves=1,
        solution=res.solution,
        instant_wins=res.instant_wins,
        masks=0,
        seed=0,
        solver_states=res.states,
    )


# ---------------------------------------------------------------------------
# Construction family 2: single-shield maze
# ---------------------------------------------------------------------------
_MAZE_SIZES = {
    # difficulty: (cell columns range, cell rows range)
    "easy": ((3, 4), (3, 4)),
    "medium": ((4, 5), (4, 5)),
    "hard": ((5, 6), (5, 5)),
    "expert": ((5, 7), (5, 6)),
}
_MASKS_DESIRED = {
    "easy": (1, 2), "medium": (2, 4), "hard": (3, 6), "expert": (4, 8),
}
_FIELD_CHANCE = {"easy": 0.10, "medium": 0.18, "hard": 0.24, "expert": 0.28}


def _pick_cell_with_distance(adj: dict, want: int, rng: random.Random) -> tuple[
        tuple[int, int], tuple[int, int]] | None:
    cells = list(adj.keys())
    rng.shuffle(cells)
    best = None
    for start in cells[:10]:
        dist = _cell_distances(adj, start)
        exact = [c for c, d in dist.items() if d == want]
        if exact:
            return start, rng.choice(exact)
        for end, d in dist.items():
            if best is None or abs(d - want) < abs(best[2] - want):
                best = (start, end, d)
    if best is not None and abs(best[2] - want) <= 1:
        return best[0], best[1]
    return None


def _build_maze(rng: random.Random, difficulty: str, diff: Difficulty,
                title: str | None) -> GeneratedLevel:
    lo, hi = diff.lo, diff.hi
    (cw_lo, cw_hi), (ch_lo, ch_hi) = _MAZE_SIZES[difficulty]

    # Even path lengths only (a perfect maze path between cell centres has
    # 2 * d tiles).  Pick an even target inside the band.
    evens = [n for n in range(lo, hi + 1) if n % 2 == 0]
    target = rng.choice(evens)
    want_cells = target // 2
    # Sometimes ask for a shorter main path and fill the rest with side
    # branches: that is what turns the walk into a small route puzzle.
    branch_room = rng.random() < 0.55 and want_cells > 2
    if branch_room:
        main_cells = rng.randint(max(1, want_cells - 3), want_cells)
    else:
        main_cells = want_cells

    # Outer margins keep the (2,2) Magus niche isolated.
    cw = rng.randint(cw_lo, cw_hi)
    ch = rng.randint(ch_lo, ch_hi)
    tw, th = 2 * cw + 1, 2 * ch + 1
    ox = rng.randint(5, max(5, W - 1 - tw - 1))
    oy = rng.randint(5, max(5, H - 1 - th - 1))
    ox = min(ox, W - 1 - tw - 1)
    oy = min(oy, H - 1 - th - 1)

    for _ in range(12):
        adj = _random_maze(rng, cw, ch)
        picked = _pick_cell_with_distance(adj, main_cells, rng)
        if picked is None:
            continue
        start, goal = picked
        cells_path = _cell_path(adj, start, goal)
        main_len = 2 * (len(cells_path) - 1)
        if main_len > hi:
            cw = max(3, cw - 1)
            ch = max(3, ch - 1)
            tw, th = 2 * cw + 1, 2 * ch + 1
            ox = min(ox, W - 1 - tw - 1)
            oy = min(oy, H - 1 - th - 1)
            continue

        grid = _empty_grid()
        _paint_maze(grid, adj, cw, ch, ox, oy, rng)
        path_tiles = _tile_path_from_cells(cells_path, ox, oy)
        # The cracked-brick decoration never replaces floor cells, so all
        # corridor tiles are exactly the cells that are not walls.
        floor = {
            (ox + x, oy + y)
            for y in range(th) for x in range(tw)
            if grid[oy + y][ox + x] not in ("#", "!")
        }
        path_set = set(path_tiles)

        # Reserve start and exit; put B and G only after decorations.
        start_t, goal_t = path_tiles[0], path_tiles[-1]
        grid[start_t[1]][start_t[0]] = "B"
        grid[goal_t[1]][goal_t[0]] = "G"

        dist_from_path, parent = _tile_distances(floor, path_tiles)
        k_desired = rng.randint(*_MASKS_DESIRED[difficulty])
        budget_units = max(0, (hi - main_len) // 2)

        branch_masks: list[tuple[int, int]] = []
        union_extra: set[tuple[int, int]] = set()
        candidates = [
            t for t in floor
            if t not in path_set and t != start_t and t != goal_t
            and 1 <= dist_from_path.get(t, 0) <= 4
        ]
        rng.shuffle(candidates)
        max_branch = min(2, max(0, k_desired - 1))
        for cand in candidates:
            if len(branch_masks) >= max_branch or budget_units <= 0:
                break
            # Reconstruct the branch route from the main path to cand.
            route: list[tuple[int, int]] = []
            cur: tuple[int, int] | None = cand
            while cur is not None and cur not in path_set:
                route.append(cur)
                cur = parent.get(cur)
            new_tiles = [t for t in route if t not in union_extra]
            if not new_tiles or len(new_tiles) > budget_units:
                continue
            # Avoid selecting a tile already behind another selected mask.
            if any(t in union_extra for t in route):
                continue
            union_extra.update(new_tiles)
            budget_units -= len(new_tiles)
            branch_masks.append(cand)

        for bx, by in branch_masks:
            grid[by][bx] = "m"

        k_along = max(1, k_desired - len(branch_masks))
        interior = path_tiles[1:-1]
        rng.shuffle(interior)
        along_pick = interior[:k_along]
        # Deterministic visual order is not needed; sort only for repeatable
        # spacing in the exported map.
        along_pick.sort(key=lambda t: path_tiles.index(t))

        # Fields go on straight free tiles; masks go on their own tiles.
        field_skip = set(along_pick) | path_set_endpoints(path_tiles) | set(branch_masks)
        _decorate_fields(grid, path_tiles, rng, _FIELD_CHANCE[difficulty], field_skip)
        for tx, ty in along_pick:
            if grid[ty][tx] == ".":
                grid[ty][tx] = "m"
            elif grid[ty][tx] in ("g", "w"):
                pass  # extremely unlikely: field_skip protects the tile
        _put_a_niche(grid)

        rows = _grid_to_rows(grid)
        v = validate_rows(rows)
        if not v.ok:
            continue
        res = solve(rows)
        if not res.solved or res.min_moves is None:
            continue
        if not (lo <= res.min_moves <= hi):
            continue
        if any(a == 0 for a in res.solution):
            continue  # a single-shield maze should not need a swap
        masks = sum(r.count("m") for r in rows)
        if masks < 1:
            continue
        if title is None:
            title = _title(rng)
        return GeneratedLevel(
            level=Level(number=1, title=title, rows=rows),
            difficulty=difficulty,
            family="maze",
            min_moves=res.min_moves,
            solution=res.solution,
            instant_wins=res.instant_wins,
            masks=masks,
            seed=0,
            solver_states=res.states,
        )
    raise GenerationError("maze construction did not converge")


def path_set_endpoints(path: list[tuple[int, int]]) -> set[tuple[int, int]]:
    return {path[0], path[-1]} if path else set()


# ---------------------------------------------------------------------------
# Construction family 3: two-shield duo
# ---------------------------------------------------------------------------
def _maze_dims_for_distance(want_cells: int) -> list[tuple[int, int]]:
    if want_cells <= 4:
        return [(3, 3), (3, 4), (4, 3)]
    if want_cells <= 8:
        return [(4, 4), (4, 5), (5, 4)]
    if want_cells <= 13:
        return [(5, 5), (5, 6), (6, 5)]
    return [(6, 6), (6, 7), (7, 6)]


def _make_maze_with_path(rng: random.Random, want_cells: int) -> tuple[
        dict, int, int, list[tuple[int, int]]] | None:
    """Random maze + start/end pair at exactly ``want_cells`` graph distance."""
    dims = list(_maze_dims_for_distance(want_cells))
    rng.shuffle(dims)
    for cw, ch in dims:
        for _ in range(10):
            adj = _random_maze(rng, cw, ch)
            picked = _pick_cell_with_distance(adj, want_cells, rng)
            if picked is None:
                continue
            start, goal = picked
            cells_path = _cell_path(adj, start, goal)
            if len(cells_path) - 1 != want_cells:
                continue
            return adj, cw, ch, cells_path
    return None


def _build_duo(rng: random.Random, difficulty: str, diff: Difficulty,
               title: str | None) -> GeneratedLevel:
    lo, hi = diff.lo, diff.hi
    # Both shields need at least one corridor cell (2 moves each) plus the
    # swap, so the smallest possible duo puzzle takes 5 moves.
    odds = [n for n in range(max(lo, 5), hi + 1) if n % 2 == 1]
    if not odds:
        raise GenerationError("duo needs an odd total in the difficulty band")
    target = rng.choice(odds)
    half = (target - 1) // 2  # db_cells + da_cells, both >= 1
    # Questor (B) gets the longer/equal route, Magus (A) the exit route.
    db_cells = rng.randint(max(1, half // 2), half - 1)
    da_cells = half - db_cells

    made_b = _make_maze_with_path(rng, db_cells)
    made_a = _make_maze_with_path(rng, da_cells)
    if made_b is None or made_a is None:
        raise GenerationError("could not build mini-mazes for duo")

    adj_b, bw, bh, path_b_cells = made_b
    adj_a, aw, ah, path_a_cells = made_a
    btw, bth = 2 * bw + 1, 2 * bh + 1
    atw, ath = 2 * aw + 1, 2 * ah + 1
    if btw + atw + 4 > W - 2:
        raise GenerationError("duo mazes do not fit side by side")

    grid = _empty_grid()
    ox_b, oy_b = 3, 3
    ox_a = ox_b + btw + 2
    oy_a = min(H - 2 - ath, oy_b + rng.randint(0, 4))
    if oy_a < 2:
        oy_a = 2
    _paint_maze(grid, adj_b, bw, bh, ox_b, oy_b, rng)
    _paint_maze(grid, adj_a, aw, ah, ox_a, oy_a, rng)

    path_b = _tile_path_from_cells(path_b_cells, ox_b, oy_b)
    path_a = _tile_path_from_cells(path_a_cells, ox_a, oy_a)

    # Shield B at one end of its path.  The last tile of the path always holds
    # a mask, so Questor has to walk the whole corridor (2 * db_cells moves)
    # before swapping; the remaining masks are spread over the interior.
    sx, sy = path_b[0]
    grid[sy][sx] = "B"
    k_desired = rng.randint(*_MASKS_DESIRED[difficulty])
    far_end = path_b[-1]
    interior_b = [t for t in path_b[1:-1] if t != far_end]
    rng.shuffle(interior_b)
    extra = max(0, min(k_desired - 1, len(interior_b)))
    picked = [far_end] + interior_b[:extra]
    # Fields on straight segments of both mazes.
    _decorate_fields(grid, path_b, rng, _FIELD_CHANCE[difficulty],
                     set(picked) | path_set_endpoints(path_b))
    for tx, ty in picked:
        grid[ty][tx] = "m"

    # Shield A starts at one end of its own maze, the exit waits at the other.
    ax, ay = path_a[0]
    gx, gy = path_a[-1]
    grid[ay][ax] = "A"
    grid[gy][gx] = "G"
    _decorate_fields(grid, path_a, rng, _FIELD_CHANCE[difficulty],
                     path_set_endpoints(path_a))

    rows = _grid_to_rows(grid)
    v = validate_rows(rows)
    if not v.ok:
        raise GenerationError(f"duo map invalid: {v.errors}")
    res = solve(rows)
    if not res.solved or res.min_moves is None or res.min_moves != target:
        raise GenerationError(
            f"duo verification failed: target {target}, got {res.min_moves}"
        )
    if 0 not in res.solution:
        raise GenerationError("duo solution does not use the shield swap")
    masks = sum(r.count("m") for r in rows)
    if masks < 1:
        raise GenerationError("duo map has no masks")
    if title is None:
        title = _title(rng)
    return GeneratedLevel(
        level=Level(number=1, title=title, rows=rows),
        difficulty=difficulty,
        family="duo",
        min_moves=res.min_moves,
        solution=res.solution,
        instant_wins=res.instant_wins,
        masks=masks,
        seed=0,
        solver_states=res.states,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _generate_concrete(difficulty: str, seed: int, title: str | None) -> GeneratedLevel:
    rng = random.Random(seed)
    diff = DIFFICULTIES[difficulty]
    if difficulty == "study":
        gen = _build_study(rng, title)  # type: ignore[arg-type]
        gen = GeneratedLevel(**{**gen.__dict__, "seed": seed})
        return gen

    if difficulty == "easy":
        duo_prob = 0.25
    elif difficulty == "medium":
        duo_prob = 0.40
    elif difficulty == "hard":
        duo_prob = 0.45
    else:
        duo_prob = 0.45

    last_error: Exception | None = None
    for attempt in range(1, 31):
        try:
            if rng.random() < duo_prob:
                gen = _build_duo(rng, difficulty, diff, title)
            else:
                gen = _build_maze(rng, difficulty, diff, title)
        except GenerationError as exc:
            last_error = exc
            continue
        gen = GeneratedLevel(**{**gen.__dict__, "seed": seed, "attempts": attempt})
        return gen
    raise GenerationError(f"не удалось сгенерировать карту ({difficulty}): {last_error}")


def generate_level(difficulty: str | int = "medium", seed: int | None = None,
                   title: str | None = None) -> GeneratedLevel:
    """Generate one verified map for the given difficulty."""
    key = normalize_difficulty(difficulty)
    if seed is None:
        seed = secrets.randbits(32)
    seed = int(seed) & 0xFFFFFFFF
    if key == "mixed":
        rng = random.Random(seed ^ 0x5EED1234)
        if rng.random() < 0.35:
            key = "study"
        else:
            key = rng.choice(MULTI_KEYS)
    return _generate_concrete(key, seed, title)


def generate_pack(count: int = 5, difficulty: str | int = "mixed",
                  seed: int | None = None) -> list[GeneratedLevel]:
    """Generate ``count`` verified maps as a reusable custom pack."""
    count = max(1, min(30, int(count)))
    key = normalize_difficulty(difficulty)
    if seed is None:
        seed = secrets.randbits(32)
    seed = int(seed) & 0xFFFFFFFF
    master = random.Random(seed)
    out: list[GeneratedLevel] = []
    multi_index = 0
    for index in range(count):
        child_seed = master.getrandbits(32)
        if key == "mixed":
            if index % 3 == 0:
                sub = "study"
            else:
                # Two maps of each multi-move band: easy, medium, hard, expert.
                order = ("easy", "medium", "hard", "expert")
                sub = order[(multi_index // 2) % len(order)]
                multi_index += 1
        else:
            sub = key
        gen = _generate_concrete(sub, child_seed, None)
        out.append(gen)
    return out


def levels_of(generated: Iterable[GeneratedLevel]) -> list[Level]:
    """Turn generated entries into a numbered Level list for the game."""
    from .levelkit import renumber

    return renumber([g.level for g in generated])


def describe_difficulty(key: str | int) -> str:
    d = DIFFICULTIES[normalize_difficulty(key)]
    return f"{d.title}. {d.description}"
