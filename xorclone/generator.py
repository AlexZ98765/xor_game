"""Constructive generator of XOR object puzzles (pure Python).

The generator builds *rooms with a mechanism*, not corridors.  Every family
starts from an open chamber (a large hall or a compact locked room) with a
handful of interacting objects, and the final board is verified by the exact
breadth-first solver :func:`xorclone.solver.solve`.

Families
--------
``study``
    One-move miniature: the only legal move steps straight into the exit.

``trap``  (Колодец)
    You are locked in a small room.  The exit lies above the ceiling in a
    chimney sealed by a force field, next to a fish resting in a hole in the
    ceiling.  Walk horizontally through the field under the fish, step aside
    so the fish drops into the room, climb into the now empty hole, break the
    field from the side and escape.  Variants add masks in doll-guarded
    alcoves, interior force fields and wall bars.

``escape``  (Побег)
    You are sealed inside a room whose only way out is a corridor behind a
    brick wall.  A bomb hangs above a pedestal next to that wall, a fish hangs
    above the bomb, and a mask is hidden in a tiny cavity behind the wall the
    blast will open.  Triggering gravity (walking under an object and stepping
    away) drops the bomb onto the pedestal, then the fish onto the bomb;
    the blast opens both the hidden cavity and the exit.

``chicken``  (Куриный залп)
    A sealed vault in an open hall; its wall can only be breached from the
    right side by an H-bomb sitting next to it.  The bomb cannot be pushed,
    but a chicken placed nearby can: push the chicken vertically so it runs
    left along the bomb's row, smashing through H-fields into the bomb.  The
    blast opens the vault with masks and the exit.

``vault``  (Хранилище)
    An open hall with a sealed vault at one end.  A bomb and a fish hang high
    above a pedestal next to the vault; the player has to work out how to
    bring the bomb down to the right cell and drop the fish onto it.  The
    shortest solution is often surprisingly indirect (pushing the bomb and
    fish sideways, parking one on the vault roof, circling around).

``duo``  (Дуэт щитов)
    The vault mechanism is solved by Questor (B) to collect the masks, while
    Magus (A) waits in a separate sealed chamber holding the exit.  After the
    blast the player must spend a move on swapping shields and walk A to the
    exit.

Difficulty is measured by the number of *logical actions* extracted from
the solver's optimal solution (direct pushes, drops/runs, blasts, destroyed
fields, masks, swaps, exit), not by the number of shield steps.
"""

from __future__ import annotations

import random
import secrets
from dataclasses import dataclass
from typing import Iterable

from .engine import (
    CHICKEN,
    DOLL,
    FISH,
    H,
    H_BOMB,
    ICON_TO_CHAR,
    V_BOMB,
    W,
    GameState,
)
from .levelkit import validate_rows
from .maps import Level
from .solver import ACTION_ARROWS, SWAP, solve


@dataclass(frozen=True)
class Difficulty:
    key: str
    title: str
    short: str
    lo: int
    hi: int
    min_actions: int
    max_actions: int | None
    description: str


DIFFICULTIES: dict[str, Difficulty] = {
    "study": Difficulty(
        "study", "Этюд · 1 ход", "1 ход", 1, 1, 1, 1,
        "Миниатюра для разминки: единственный верный ход сразу ведёт к открытому выходу.",
    ),
    "easy": Difficulty(
        "easy", "Лёгкая · колодец", "4–6", 10, 40, 4, 7,
        "«Колодец»: вы заперты в комнате, а выход — наверху в узкой шахте за H-полем. "
        "Разберитесь с полем под рыбой, уроните рыбу и выберитесь через её лунку.",
    ),
    "medium": Difficulty(
        "medium", "Средняя · побег и куриный залп", "5–8", 18, 55, 5, 8,
        "«Побег»: замурованная комната, из которой можно выйти только через стену, "
        "взорванную бомбой с рыбой. «Куриный залп»: курицу толкают в нужный ряд, "
        "и она бежит в бомбу сквозь H-поля.",
    ),
    "hard": Difficulty(
        "hard", "Сложная · хранилище и ловушки", "6–9", 20, 70, 6, 10,
        "«Хранилище» в открытом зале: бомба и рыба висят над пьедесталом у стены сейфа, "
        "и к нужной клетке их ещё надо подвести. «Побег» с куклой-стражем у ниши, "
        "«Колодец» с куклой и дополнительными полями.",
    ),
    "expert": Difficulty(
        "expert", "Эксперт · дуэт щитов", "6+", 18, 90, 6, None,
        "«Дуэт щитов»: Квестор (B) добывает маски взрывом в хранилище, затем обязательная "
        "смена щита, и Магус (A) идёт к выходу из своей камеры. Или хранилище / куриный "
        "залп с дополнительными объектами и полями.",
    ),
    "mixed": Difficulty(
        "mixed", "Смешанный набор · этюды и головоломки", "микс", 1, 80, 1, None,
        "В наборе чередуются этюды в один ход и все семьи головоломок: колодцы, побеги, "
        "куриный залп, хранилища и дуэты щитов.",
    ),
}

DIFFICULTY_ORDER: tuple[str, ...] = ("study", "easy", "medium", "hard", "expert", "mixed")
MULTI_KEYS: tuple[str, ...] = ("easy", "medium", "hard", "expert")

_OBJECT_ICONS = frozenset({FISH, CHICKEN, H_BOMB, V_BOMB, DOLL})
_LEFT_GRAVITY = frozenset({CHICKEN, V_BOMB})
_ACTION_TITLES: dict[str, str] = {
    "push:s": "толчок рыбы",
    "push:c": "толчок курицы",
    "push:b": "толчок бомбы",
    "push:p": "толчок бомбы",
    "push:d": "толчок куклы",
    "fall:s": "падение рыбы",
    "fall:b": "падение бомбы",
    "fall:p": "падение бомбы",
    "run:c": "бег курицы",
    "run:p": "скольжение бомбы",
    "blast": "взрыв",
    "field": "разрушение поля",
    "mask": "сбор маски",
    "swap": "смена щита",
    "teleport": "телепорт",
    "switch": "переключатель",
    "death": "гибель щита",
    "exit": "выход",
}

FAMILY_TITLES: dict[str, str] = {
    "study": "Этюд",
    "trap": "Колодец",
    "escape": "Побег",
    "chicken": "Куриный залп",
    "vault": "Хранилище",
    "duo": "Дуэт щитов",
}

_STUDY_SUFFIX = {
    (1, 0): "вправо", (-1, 0): "влево", (0, 1): "вниз", (0, -1): "вверх",
}
_ADJECTIVES = (
    "Тихий", "Тёмный", "Забытый", "Сияющий", "Коварный", "Древний",
    "Хрустальный", "Полуночный", "Последний", "Тайный", "Гулкий", "Медный",
    "Ледяной", "Звёздный", "Изломанный", "Скрытый", "Отражённый", "Печальный",
)
_NOUNS = (
    "механизм", "предел", "чертог", "узел", "каскад", "контур", "замок",
    "ларец", "шкатулка", "рубеж", "порог", "разлом", "гребень", "лабиринт",
    "приют", "обман", "отклик", "свод",
)

_MAX_ATTEMPTS = 16


class GenerationError(RuntimeError):
    """Raised when no verified map could be produced for the request."""


class _AttemptFailed(Exception):
    """Internal: a construction trial hit a dead end; just resample."""


@dataclass(frozen=True)
class ActionAnalysis:
    """Logical actions extracted from a solution (walking steps are ignored)."""

    logical_actions: int
    actions: tuple[str, ...]
    moves: int

    @property
    def actions_text(self) -> str:
        return ", ".join(_ACTION_TITLES.get(a, a) for a in self.actions)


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
    logical_actions: int = 0
    action_trace: tuple[str, ...] = ()

    @property
    def title(self) -> str:
        return self.level.title

    @property
    def rows(self) -> tuple[str, ...]:
        return self.level.rows

    @property
    def solution_text(self) -> str:
        return " ".join(ACTION_ARROWS[a] for a in self.solution)

    @property
    def actions_text(self) -> str:
        return ", ".join(_ACTION_TITLES.get(a, a) for a in self.action_trace)

    @property
    def family_title(self) -> str:
        return FAMILY_TITLES.get(self.family, self.family)

    def summary(self) -> str:
        return (
            f"{self.title} · {self.family_title.lower()} · минимум {self.min_moves} ход(ов) · "
            f"логических действий: {self.logical_actions} · масок: {self.masks}"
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
# Solution analysis: logical actions vs. shield steps
# ---------------------------------------------------------------------------
def analyze_solution(rows: Iterable[str], solution: Iterable[int]) -> ActionAnalysis:
    """Replay ``solution`` and extract substantive actions.

    A direct push is an object movement that starts on the shield's new cell
    (the shield steps into the object's old cell).  Objects moved only by
    gravity (a fall, a chicken run, a blast chain) produce ``fall:*`` or
    ``run:*`` tags instead.  Consecutive identical tags collapse into one
    logical action; an object push split by an incidental field destruction
    is merged back.  Plain walking adds no actions.
    """
    st = GameState(rows)
    actions = tuple(int(a) for a in solution)
    trace: list[str] = []
    for action in actions:
        mover = st.cur
        if action == SWAP:
            st.swap()
            new_pos = None
        else:
            st.do_move(action)
            new_pos = st.player_pos(mover)
        tags: list[str] = []
        moved: dict[int, str] = {}
        for ev in st.events:
            kind = ev[0] if ev else ""
            tag = ""
            if kind == "move":
                icon = ev[1]
                if icon in _OBJECT_ICONS:
                    pushed = new_pos is not None and (ev[2], ev[3]) == tuple(new_pos)
                    if icon == DOLL or pushed:
                        tag = f"push:{ICON_TO_CHAR[icon]}"
                        moved[icon] = tag
                    elif icon not in moved:
                        verb = "run" if icon in _LEFT_GRAVITY else "fall"
                        tag = f"{verb}:{ICON_TO_CHAR[icon]}"
                        moved[icon] = tag
                    # Further motion of an already tagged object in the same
                    # move is part of that push / fall / run.
            elif kind == "explode":
                tag = "blast"
            elif kind == "field_destroyed":
                tag = "field"
            elif kind == "collect" and len(ev) > 1 and ev[1] == "mask":
                tag = "mask"
            elif kind in ("swap", "teleport", "switch", "death", "won"):
                tag = "exit" if kind == "won" else kind
            if tag and tag not in tags:
                tags.append(tag)
        for tag in tags:
            if trace and trace[-1] == tag:
                continue
            if tag.startswith("push:") and trace:
                j = len(trace) - 1
                while j >= 0 and trace[j] == "field":
                    j -= 1
                if j >= 0 and trace[j] == tag:
                    continue
            trace.append(tag)
    return ActionAnalysis(logical_actions=len(trace), actions=tuple(trace), moves=len(actions))


# ---------------------------------------------------------------------------
# Grid helpers
# ---------------------------------------------------------------------------
def _blank() -> list[list[str]]:
    return [["#"] * W for _ in range(H)]


def _fill(g: list[list[str]], x0: int, y0: int, x1: int, y1: int, ch: str = ".") -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            g[y][x] = ch


def _rows(g: list[list[str]]) -> tuple[str, ...]:
    return tuple("".join(row) for row in g)


def _place_a_niche(g: list[list[str]]) -> bool:
    """Turn a wall cell fully surrounded by walls into Magus's sealed niche."""
    for y in range(2, H - 2):
        for x in range(2, W - 2):
            if g[y][x] != "#":
                continue
            if all(
                g[y + dy][x + dx] == "#"
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                if (dx or dy)
            ):
                g[y][x] = "A"
                return True
    return False


def _put_a_pillar(g: list[list[str]], rng: random.Random, x0: int, y0: int, x1: int, y1: int,
                  avoid: set[tuple[int, int]]) -> bool:
    """3x3 brick pillar with Magus inside, somewhere on free hall floor."""
    for _ in range(160):
        px = rng.randint(x0, x1 - 2)
        py = rng.randint(y0, y1 - 2)
        cells = [(px + dx, py + dy) for dx in range(3) for dy in range(3)]
        if any(g[y][x] != "." or (x, y) in avoid for x, y in cells):
            continue
        for x, y in cells:
            g[y][x] = "#"
        g[py + 1][px + 1] = "A"
        return True
    return False


def _place_mask_niche(g: list[list[str]], rng: random.Random, x0: int, y0: int,
                      x1: int, y1: int, protected: set[tuple[int, int]]
                      ) -> set[tuple[int, int]] | None:
    """Mask in a walled alcove with a doll sitting directly below it.

    The doll must be pushed sideways from an open neighbour; it slides away
    and opens the alcove.  Returns the cells the gadget occupies, or None.
    """
    for _ in range(100):
        mx = rng.randint(x0 + 2, x1 - 2)
        my = rng.randint(y0 + 2, y1 - 2)
        walls = [(mx - 1, my), (mx + 1, my), (mx, my - 1)]
        sides = [(mx - 1, my + 1), (mx + 1, my + 1), (mx, my + 2)]
        involved = {(mx, my), (mx, my + 1), *walls, *sides}
        if involved & protected:
            continue
        if any(g[y][x] != "." for x, y in involved):
            continue
        for x, y in walls:
            g[y][x] = "#"
        g[my][mx] = "m"
        g[my + 1][mx] = "d"
        return involved
    return None


def _add_bar_walls(g: list[list[str]], rng: random.Random, x0: int, y0: int, x1: int, y1: int,
                   protected: set[tuple[int, int]], count: int) -> int:
    placed = 0
    for _ in range(count):
        for _try in range(60):
            horizontal = rng.random() < 0.5
            length = rng.randint(2, 3)
            x = rng.randint(x0 + 1, x1 - 1)
            y = rng.randint(y0 + 1, y1 - 1)
            cells = ([(x + k, y) for k in range(length)] if horizontal
                     else [(x, y + k) for k in range(length)])
            if any(not (x0 < cx < x1 and y0 < cy < y1) for cx, cy in cells):
                continue
            if any((cx, cy) in protected or g[cy][cx] != "." for cx, cy in cells):
                continue
            for cx, cy in cells:
                g[cy][cx] = "#"
            placed += 1
            break
    return placed


def _scatter_objects(g: list[list[str]], rng: random.Random, x0: int, y0: int, x1: int, y1: int,
                     protected: set[tuple[int, int]], count: int,
                     avoid_x: int | None = None) -> int:
    """Put decoy movable objects on free floor away from the critical column."""
    placed = 0
    for _ in range(count):
        for _try in range(100):
            x = rng.randint(x0, x1)
            y = rng.randint(y0, y1)
            if g[y][x] != "." or (x, y) in protected:
                continue
            if avoid_x is not None and abs(x - avoid_x) <= 3:
                continue
            g[y][x] = rng.choice(["d", "c"])
            protected.add((x, y))
            placed += 1
            break
    return placed


def _title(rng: random.Random, prefix: str) -> str:
    name = f"{rng.choice(_ADJECTIVES)} {rng.choice(_NOUNS)}"
    return f"{prefix}: {name}"


def _count_masks(rows: Iterable[str]) -> int:
    return sum(row.count("m") for row in rows)


def _finish(rows: tuple[str, ...], *, family: str, difficulty: str, diff: Difficulty,
            title: str | None, seed: int, attempts: int,
            required: Iterable[str] = (),
            required_any: Iterable[Iterable[str]] = (),
            require_swap: bool = False, forbid_swap: bool = False,
            max_states: int = 60000, max_depth: int = 120) -> GeneratedLevel:
    """Validate, BFS-verify and package a constructed map."""
    v = validate_rows(rows)
    if not v.ok:
        raise GenerationError(f"{family}: invalid map: {v.errors}")
    if require_swap and forbid_swap:
        raise GenerationError("internal: swap requirements conflict")
    res = solve(rows, max_states=max_states, max_depth=max_depth)
    if not res.solved or res.min_moves is None:
        raise GenerationError(
            f"{family}: solver gave up after {res.states} states (exhausted={res.exhausted})"
        )
    if res.instant_wins:
        raise GenerationError(f"{family}: trivial instant win exists")
    if not (diff.lo <= res.min_moves <= diff.hi):
        raise GenerationError(f"{family}: {res.min_moves} moves outside {diff.lo}..{diff.hi}")
    analysis = analyze_solution(rows, res.solution)
    tokens = set(analysis.actions)
    for token in required:
        if token not in tokens:
            raise GenerationError(f"{family}: optimal solution lacks required action {token}")
    for alternatives in required_any:
        opts = tuple(alternatives)
        if not any(t in tokens for t in opts):
            raise GenerationError(f"{family}: optimal solution lacks any of {opts}")
    if require_swap and SWAP not in res.solution:
        raise GenerationError(f"{family}: optimal solution does not swap shields")
    if forbid_swap and SWAP in res.solution:
        raise GenerationError(f"{family}: unexpected shield swap in optimal solution")
    if analysis.logical_actions < diff.min_actions:
        raise GenerationError(
            f"{family}: only {analysis.logical_actions} logical actions, need {diff.min_actions}"
        )
    if diff.max_actions is not None and analysis.logical_actions > diff.max_actions:
        raise GenerationError(
            f"{family}: {analysis.logical_actions} logical actions exceed {diff.max_actions}"
        )
    masks = _count_masks(rows)
    if masks < 1:
        raise GenerationError(f"{family}: generated map has no masks")
    if title is None:
        title = _title(random.Random(seed ^ 0x9E3779B9), FAMILY_TITLES[family])
    return GeneratedLevel(
        level=Level(number=1, title=title, rows=rows),
        difficulty=difficulty,
        family=family,
        min_moves=res.min_moves,
        solution=res.solution,
        instant_wins=res.instant_wins,
        masks=masks,
        seed=seed,
        attempts=attempts,
        solver_states=res.states,
        logical_actions=analysis.logical_actions,
        action_trace=analysis.actions,
    )


# ---------------------------------------------------------------------------
# Study: unique one-move miniature (the only floor besides B is the exit)
# ---------------------------------------------------------------------------
def _build_study(rng: random.Random, difficulty: str, diff: Difficulty,
                 title: str | None, seed: int, attempts: int) -> GeneratedLevel:
    grid = _blank()
    dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
    bx = rng.randint(7, 24)
    by = rng.randint(7, 24)
    gx, gy = bx + dx, by + dy
    grid[by][bx] = "B"
    grid[gy][gx] = "G"
    grid[2][2] = "A"
    rows = _rows(grid)
    res = solve(rows)
    if not (res.solved and res.min_moves == 1 and len(res.instant_wins) == 1
            and res.solution == (res.instant_wins[0],)):
        raise GenerationError("study did not verify as a unique one-move puzzle")
    if title is None:
        title = f"Этюд: один ход {_STUDY_SUFFIX[(dx, dy)]}"
    analysis = analyze_solution(rows, res.solution)
    return GeneratedLevel(
        level=Level(number=1, title=title, rows=rows),
        difficulty=difficulty,
        family="study",
        min_moves=1,
        solution=res.solution,
        instant_wins=res.instant_wins,
        masks=0,
        seed=seed,
        attempts=attempts,
        solver_states=res.states,
        logical_actions=analysis.logical_actions,
        action_trace=analysis.actions,
    )


# ---------------------------------------------------------------------------
# Family "trap": sealed room + ceiling field/fish chimney (lvl-9 style)
# ---------------------------------------------------------------------------
def _build_trap(rng: random.Random, difficulty: str, diff: Difficulty,
                title: str | None, seed: int, attempts: int, *, rich: bool) -> GeneratedLevel:
    g = _blank()
    rw = rng.randint(12, 17) if rich else rng.randint(11, 16)
    rh = rng.randint(8, 11)
    rx0 = rng.randint(4, 29 - rw)
    ry0 = rng.randint(10, 29 - rh)
    rx1, ry1 = rx0 + rw - 1, ry0 + rh - 1
    _fill(g, rx0, ry0, rx1, ry1)
    mx = rx0 + rng.randint(2, rw - 3)
    field_left = rng.random() < 0.5
    fx, ox = (mx, mx + 1) if field_left else (mx + 1, mx)
    cy = ry0 - 1
    g[cy][fx] = "g"
    g[cy][ox] = "s"
    limit = (fx - 2) if field_left else (29 - fx)
    clen = rng.randint(3, max(3, min(6, limit)))
    xa, xb = (fx - clen, fx) if field_left else (fx, fx + clen)
    _fill(g, xa, cy - 2, xb, cy - 1)
    g[cy - 1][ox] = "#"
    g[cy - 2][xb if field_left else xa] = "G"
    g[ry0][ox] = "g"                       # field directly under the fish
    protected: set[tuple[int, int]] = {(fx, cy), (ox, cy), (fx, cy - 1), (fx, cy - 2), (ox, ry0)}
    for x in range(rx0, rx1 + 1):
        protected.add((x, ry0))            # keep the top row clear for the side pass
    for x in range(xa, xb + 1):
        protected.add((x, cy - 2))
        protected.add((x, cy - 1))

    want_niches = 1 if rich else 0
    masks = rng.randint(2, 3) if rich else rng.randint(1, 2)
    extra_fields = rng.randint(0, 1)
    wall_bars = rng.randint(1, 2) if rich else rng.randint(0, 1)

    niches = 0
    for _ in range(want_niches):
        res_cells = _place_mask_niche(g, rng, rx0, ry0, rx1, ry1, protected)
        if res_cells is None:
            raise _AttemptFailed
        protected |= res_cells
        niches += 1

    bx, by = rx0 + rng.randint(0, rw - 1), ry1 - rng.randint(0, min(1, rh - 1))
    if g[by][bx] != ".":
        raise _AttemptFailed
    g[by][bx] = "B"
    protected.add((bx, by))
    _add_bar_walls(g, rng, rx0, ry0, rx1, ry1, protected, wall_bars)

    free = [(x, y) for y in range(ry0 + 1, ry1 + 1) for x in range(rx0, rx1 + 1)
            if g[y][x] == "." and (x, y) not in protected]
    rng.shuffle(free)
    if len(free) < masks + extra_fields:
        raise _AttemptFailed
    for x, y in free[:masks]:
        g[y][x] = "m"
        protected.add((x, y))
    for x, y in free[masks:masks + extra_fields]:
        g[y][x] = rng.choice(["g", "w"])
        protected.add((x, y))
    if not _place_a_niche(g):
        raise _AttemptFailed
    rows = _rows(g)
    required = ["fall:s", "field", "mask", "exit"]
    if niches:
        required.append("push:d")
    return _finish(rows, family="trap", difficulty=difficulty, diff=diff, title=title,
                   seed=seed, attempts=attempts, required=required,
                   forbid_swap=True, max_states=60000, max_depth=110)


# ---------------------------------------------------------------------------
# Family "escape": locked room, blast a wall to get out and expose a mask
# ---------------------------------------------------------------------------
def _build_escape(rng: random.Random, difficulty: str, diff: Difficulty,
                  title: str | None, seed: int, attempts: int, *, rich: bool) -> GeneratedLevel:
    g = _blank()
    rw = rng.randint(13, 18)
    rh = rng.randint(11, 14)
    corridor_len = rng.randint(3, 6)
    right = rng.random() < 0.5
    if right:
        rx0 = rng.randint(3, 30 - rw - corridor_len)
    else:
        rx0 = rng.randint(2 + corridor_len, 30 - rw)
    ry0 = rng.randint(7, 28 - rh)
    rx1, ry1 = rx0 + rw - 1, ry0 + rh - 1
    _fill(g, rx0, ry0, rx1, ry1)
    y = ry1 - rng.randint(2, 3)
    max_gap = y - ry0 - 1
    if max_gap < 5:
        raise _AttemptFailed
    bomb_gap = rng.randint(3, min(4, max_gap - 2))
    fish_gap = bomb_gap + rng.randint(2, min(3, max_gap - bomb_gap))

    sign = 1 if right else -1
    if right:
        bx = rx1
        cx0, cx1 = rx1 + 2, rx1 + 1 + corridor_len
    else:
        bx = rx0
        cx0, cx1 = rx0 - 1 - corridor_len, rx0 - 2
    mx = bx - 2 * sign                 # hidden cavity with a mask
    wallx = bx - sign                  # wall cell between cavity and bomb
    b0 = y - bomb_gap
    f0 = y - fish_gap
    inward = -sign                       # offsets move the object one cell into the room
    offs = [0, 0, 0, inward, inward]
    if not (rx0 + 1 <= bx + 2 * inward <= rx1 - 1):
        offs = [0]
    b_off = rng.choice(offs)
    f_off = rng.choice(offs)
    g[y + 1][bx] = "#"                 # pedestal
    g[y][mx] = "m"
    for wx, wy in ((mx - sign, y), (mx, y - 1), (mx, y + 1), (wallx, y)):
        g[wy][wx] = "#"
    g[b0][bx + b_off] = "b"
    g[f0][bx + f_off] = "s"
    _fill(g, cx0, y, cx1, y)
    g[y][cx1 if right else cx0] = "G"

    protected: set[tuple[int, int]] = {(bx, yy) for yy in range(f0, ry1 + 1)}
    protected |= {(bx + b_off, b0), (bx + 2 * b_off, b0),
                  (bx + f_off, f0), (bx + 2 * f_off, f0)}
    protected |= {(mx, y), (wallx, y), (bx, y + 1), (bx, y - 1),
                  (mx - sign, y), (mx, y - 1), (mx, y + 1)}
    for x in range(min(cx0, cx1), max(cx0, cx1) + 1):
        protected.add((x, y))

    cands = [(x, yy) for yy in range(ry0, ry1 + 1) for x in range(rx0, rx1 + 1)
             if g[yy][x] == "." and (x, yy) not in protected and abs(x - bx) >= 2]
    if not cands:
        raise _AttemptFailed
    px, py = rng.choice(cands)
    g[py][px] = "B"
    protected.add((px, py))

    want_niches = 1 if rich else 0
    masks = rng.randint(1, 2) if rich else 1
    extra_fields = rng.randint(0, 1)
    wall_bars = rng.randint(1, 2) if rich else rng.randint(0, 1)
    niches = 0
    for _ in range(want_niches):
        res_cells = _place_mask_niche(g, rng, rx0, ry0, rx1, ry1, protected)
        if res_cells is None:
            raise _AttemptFailed
        protected |= res_cells
        niches += 1
    _add_bar_walls(g, rng, rx0, ry0, rx1, ry1, protected, wall_bars)

    free = [(x, yy) for yy in range(ry0, ry1 + 1) for x in range(rx0, rx1 + 1)
            if g[yy][x] == "." and (x, yy) not in protected]
    rng.shuffle(free)
    if len(free) < masks + extra_fields:
        raise _AttemptFailed
    for x, yy in free[:masks]:
        g[yy][x] = "m"
        protected.add((x, yy))
    for x, yy in free[masks:masks + extra_fields]:
        g[yy][x] = rng.choice(["g", "w"])
        protected.add((x, yy))
    if not _place_a_niche(g):
        raise _AttemptFailed
    rows = _rows(g)
    required = ["blast", "mask", "exit"]
    if niches:
        required.append("push:d")
    return _finish(rows, family="escape", difficulty=difficulty, diff=diff, title=title,
                   seed=seed, attempts=attempts, required=required,
                   required_any=(("fall:b", "push:b"), ("fall:s", "push:s")),
                   forbid_swap=True, max_states=60000, max_depth=120)


# ---------------------------------------------------------------------------
# Family "chicken": a chicken runs left into the bomb next to a sealed vault
# ---------------------------------------------------------------------------
def _build_chicken(rng: random.Random, difficulty: str, diff: Difficulty,
                   title: str | None, seed: int, attempts: int, *, decorated: bool) -> GeneratedLevel:
    g = _blank()
    hw = rng.randint(20, 25)
    hh = rng.randint(15, 19)
    hx0 = 1 + rng.randint(0, 30 - hw)
    hy0 = 1 + rng.randint(0, 30 - hh)
    hx1, hy1 = hx0 + hw - 1, hy0 + hh - 1
    _fill(g, hx0, hy0, hx1, hy1)
    k = rng.randint(2, 3)
    vx = hx1 - 6
    vy = hy1 - k - 1
    if vx - 1 < hx0 + 3:
        raise _AttemptFailed
    for yy in range(vy - 1, vy + k + 1):
        for xx in range(vx - 1, vx + 2):
            g[yy][xx] = "#"
    for j in range(k):
        g[vy + j][vx] = "m" if j < k - 1 else "G"
    bx = vx + 2
    cx = bx + rng.randint(2, 3)
    if cx > hx1 - 1:
        raise _AttemptFailed
    above = rng.random() < 0.5
    cy = vy - 1 if above else vy + 1
    sy = cy - 1 if above else cy + 1
    if not (hy0 <= sy <= hy1 and hy0 <= cy <= hy1):
        raise _AttemptFailed
    path = [(x, vy) for x in range(bx + 1, cx + 1)]
    for x, yy in path:
        g[yy][x] = "."
    g[cy][cx] = "c"
    protected: set[tuple[int, int]] = {*path, (bx, vy), (cx, cy), (cx, sy),
                                       (bx - 1, vy), (bx, vy - 1), (bx, vy + 1),
                                       (bx + 1, vy - 1), (bx + 1, vy + 1)}
    g[vy][vx + 1] = "#"                # opening wall stays solid until the blast
    g[vy][bx] = "b"
    path_fields = rng.randint(1, 2) if decorated else 1
    field_positions = list(path[1:-1])
    rng.shuffle(field_positions)
    if len(field_positions) < path_fields:
        raise _AttemptFailed
    for x, yy in field_positions[:path_fields]:
        g[yy][x] = "g"
    for x, yy in field_positions[path_fields:]:
        g[yy][x] = "."

    cands = [(x, yy) for yy in range(hy0, hy1 + 1) for x in range(hx0, hx1 + 1)
             if g[yy][x] == "." and (x, yy) not in protected]
    if not cands:
        raise _AttemptFailed
    px, py = rng.choice(cands)
    g[py][px] = "B"
    protected.add((px, py))
    if not _put_a_pillar(g, rng, hx0, hy0, hx1, hy1, protected):
        raise _AttemptFailed
    wall_bars = rng.randint(1, 2) if decorated else rng.randint(0, 1)
    _add_bar_walls(g, rng, hx0, hy0, hx1, hy1, protected, wall_bars)
    if decorated:
        _scatter_objects(g, rng, hx0, hy0, hx1, hy1, protected, 1, avoid_x=bx)
    cands = [(x, yy) for yy in range(max(hy0, vy - 8), min(hy1, vy + 4) + 1)
             for x in range(hx0, hx1 + 1)
             if g[yy][x] == "." and (x, yy) not in protected]
    rng.shuffle(cands)
    if not cands:
        raise _AttemptFailed
    mx, my = cands[0]
    g[my][mx] = "m"
    rows = _rows(g)
    required = ["push:c", "blast", "mask", "exit"]
    if path_fields:
        required.append("field")
    return _finish(rows, family="chicken", difficulty=difficulty, diff=diff, title=title,
                   seed=seed, attempts=attempts, required=required,
                   forbid_swap=True, max_states=40000, max_depth=120)


# ---------------------------------------------------------------------------
# Families "vault" and "duo": open hall with a sealed vault, bomb and fish
# ---------------------------------------------------------------------------
def _build_vault(rng: random.Random, difficulty: str, diff: Difficulty,
                 title: str | None, seed: int, attempts: int, *,
                 duo: bool, decorated: bool) -> GeneratedLevel:
    g = _blank()
    if duo:
        hw = rng.randint(15, 18)
        hh = rng.randint(11, 14)
        k = 2
        open_masks = 0
        extra_fields = 0
        wall_bars = 0
        decoys = 0
    else:
        hw = rng.randint(17, 23)
        hh = rng.randint(13, 18)
        k = rng.randint(2, 3)
        open_masks = 1
        extra_fields = rng.randint(0, 1) if decorated else 0
        wall_bars = rng.randint(1, 2) if decorated else rng.randint(0, 1)
        decoys = 1 if decorated else rng.randint(0, 1)
    hx0 = 1 + rng.randint(0, 30 - hw)
    hy0 = 1 + rng.randint(0, 30 - hh)
    hx1, hy1 = hx0 + hw - 1, hy0 + hh - 1
    _fill(g, hx0, hy0, hx1, hy1)
    right_vault = rng.random() < 0.5
    vx = hx0 + 3 if right_vault else hx1 - 3
    vy = hy1 - k - 1
    for yy in range(vy - 1, vy + k + 1):
        for xx in range(vx - 1, vx + 2):
            g[yy][xx] = "#"
    for j in range(k):
        g[vy + j][vx] = "m" if (duo or j < k - 1) else "G"
    sign = 1 if right_vault else -1
    tx = vx + 2 * sign
    if not (hx0 <= tx <= hx1):
        raise _AttemptFailed
    g[vy + 1][tx] = "#"                # pedestal
    b0 = vy - rng.randint(3, 4)
    f0 = b0 - rng.randint(2, 3)
    if f0 <= hy0 + 1:
        raise _AttemptFailed
    # Bomb and fish hang either straight above the target column or one
    # column aside, where they must first be pushed sideways into the column.
    def pick_offset() -> int:
        for _ in range(20):
            off = rng.choice([0, 0, 0, 1, -1, 1, -1])
            if off == 0:
                return 0
            if hx0 + 1 <= tx + 2 * off <= hx1 - 1:
                return off
        return 0

    b_off = pick_offset()
    f_off = pick_offset()
    g[b0][tx + b_off] = "b"
    g[f0][tx + f_off] = "s"
    protected: set[tuple[int, int]] = {(tx, yy) for yy in range(f0, vy + 2)}
    protected |= {(tx + b_off, b0), (tx + 2 * b_off, b0),
                  (tx + f_off, f0), (tx + 2 * f_off, f0)}
    protected |= {(xx, yy) for yy in range(vy - 2, vy + k + 1)
                  for xx in range(vx - 2, vx + 3)}

    if duo:
        # Sealed 3x2 chamber in the top corner diagonally opposite the vault.
        cw, ch = 3, 2
        cx0 = hx0 if not right_vault else hx1 - cw + 1
        cy0 = hy0
        cx1, cy1 = cx0 + cw - 1, cy0 + ch - 1
        if {(cx0, cy0), (cx1, cy1)} & protected:
            raise _AttemptFailed
        _fill(g, cx0, cy0, cx1, cy1)
        for xx in range(cx0 - 1, cx1 + 1):
            g[cy1 + 1][xx] = "#"
        side = cx1 + 1 if not right_vault else cx0 - 1
        for yy in range(cy0 - 1, cy1 + 2):
            g[yy][side] = "#"
        g[cy0][cx0 if not right_vault else cx1] = "A"
        g[cy1][cx1 if not right_vault else cx0] = "G"
        for xx in range(cx0 - 1, cx1 + 2):
            for yy in range(cy0 - 1, cy1 + 2):
                protected.add((xx, yy))
    else:
        if not _put_a_pillar(g, rng, hx0, hy0, hx1, hy1, protected):
            raise _AttemptFailed

    cands = [(x, yy) for yy in range(hy0, hy1 + 1) for x in range(hx0, hx1 + 1)
             if g[yy][x] == "." and (x, yy) not in protected]
    if not cands:
        raise _AttemptFailed
    px, py = rng.choice(cands)
    g[py][px] = "B"
    protected.add((px, py))
    _add_bar_walls(g, rng, hx0, hy0, hx1, hy1, protected, wall_bars)

    if open_masks:
        cands = [(x, yy) for yy in range(max(hy0, vy - 10), min(hy1, vy + 2) + 1)
                 for x in range(max(hx0, tx - 8), min(hx1, tx + 8) + 1)
                 if g[yy][x] == "." and (x, yy) not in protected]
        rng.shuffle(cands)
        if len(cands) < open_masks:
            raise _AttemptFailed
        for x, yy in cands[:open_masks]:
            g[yy][x] = "m"
            protected.add((x, yy))
    if extra_fields:
        cands = [(x, yy) for yy in range(max(hy0, vy - 9), min(hy1, vy + 1) + 1)
                 for x in range(hx0, hx1 + 1)
                 if g[yy][x] == "." and (x, yy) not in protected]
        rng.shuffle(cands)
        for x, yy in cands[:extra_fields]:
            g[yy][x] = rng.choice(["g", "w"])
            protected.add((x, yy))
    if decoys:
        _scatter_objects(g, rng, hx0, hy0, hx1, hy1, protected, decoys, avoid_x=tx)
    rows = _rows(g)
    required = ["blast", "mask", "exit"]
    if duo:
        required.append("swap")
    return _finish(rows, family="duo" if duo else "vault", difficulty=difficulty, diff=diff,
                   title=title, seed=seed, attempts=attempts, required=required,
                   required_any=(("fall:b", "push:b"), ("fall:s", "push:s")),
                   require_swap=duo, forbid_swap=not duo,
                   max_states=80000 if duo else 60000, max_depth=120)


# ---------------------------------------------------------------------------
# Difficulty -> family builder selection
# ---------------------------------------------------------------------------
def _build_once(difficulty: str, rng: random.Random, seed: int, attempt: int,
                title: str | None) -> GeneratedLevel:
    diff = DIFFICULTIES[difficulty]
    if difficulty == "study":
        return _build_study(rng, difficulty, diff, title, seed, attempt)
    if difficulty == "easy":
        if rng.random() < 0.2:
            return _build_escape(rng, difficulty, diff, title, seed, attempt, rich=False)
        return _build_trap(rng, difficulty, diff, title, seed, attempt, rich=False)
    if difficulty == "medium":
        roll = rng.random()
        if roll < 0.35:
            return _build_escape(rng, difficulty, diff, title, seed, attempt, rich=False)
        if roll < 0.75:
            return _build_chicken(rng, difficulty, diff, title, seed, attempt, decorated=False)
        return _build_trap(rng, difficulty, diff, title, seed, attempt, rich=True)
    if difficulty == "hard":
        roll = rng.random()
        if roll < 0.4:
            return _build_vault(rng, difficulty, diff, title, seed, attempt,
                                duo=False, decorated=True)
        if roll < 0.7:
            return _build_escape(rng, difficulty, diff, title, seed, attempt, rich=True)
        if roll < 0.85:
            return _build_trap(rng, difficulty, diff, title, seed, attempt, rich=True)
        return _build_chicken(rng, difficulty, diff, title, seed, attempt, decorated=True)
    if difficulty == "expert":
        roll = rng.random()
        if roll < 0.55:
            return _build_vault(rng, difficulty, diff, title, seed, attempt,
                                duo=True, decorated=False)
        if roll < 0.85:
            return _build_vault(rng, difficulty, diff, title, seed, attempt,
                                duo=False, decorated=True)
        return _build_chicken(rng, difficulty, diff, title, seed, attempt, decorated=True)
    raise ValueError(f"unknown concrete difficulty: {difficulty}")


def _generate_concrete(difficulty: str, seed: int, title: str | None) -> GeneratedLevel:
    last_error: Exception | None = None
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        rng = random.Random((seed * 0x9E3779B1 + attempt * 0x85EBCA6B) & 0xFFFFFFFF)
        try:
            return _build_once(difficulty, rng, seed, attempt, title)
        except (GenerationError, _AttemptFailed) as exc:
            last_error = exc
            continue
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
        if rng.random() < 0.34:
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
                order = ("easy", "medium", "hard", "expert")
                sub = order[(multi_index // 2) % len(order)]
                multi_index += 1
        else:
            sub = key
        out.append(_generate_concrete(sub, child_seed, None))
    return out


def levels_of(generated: Iterable[GeneratedLevel]) -> list[Level]:
    """Turn generated entries into a numbered Level list for the game."""
    from .levelkit import renumber

    return renumber([g.level for g in generated])


def describe_difficulty(key: str | int) -> str:
    d = DIFFICULTIES[normalize_difficulty(key)]
    return f"{d.title}. {d.description}"


__all__ = [
    "ActionAnalysis",
    "DIFFICULTIES",
    "DIFFICULTY_ORDER",
    "FAMILY_TITLES",
    "GeneratedLevel",
    "GenerationError",
    "MULTI_KEYS",
    "analyze_solution",
    "describe_difficulty",
    "generate_level",
    "generate_pack",
    "levels_of",
    "normalize_difficulty",
]
