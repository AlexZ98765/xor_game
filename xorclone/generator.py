"""Reverse-constructed generator of XOR object puzzles (pure Python).

Design
------
1. **World rules respected by construction.**  Gravity objects rest on a firm
   support: fish and H-bombs stand on something solid below (never on floor or
   a V-field), chickens and V-bombs lean against something solid on their left
   (never floor or an H-field).  Every generated map is validated with
   ``validate_rows(..., check_gravity=True)``.

2. **Reverse dependency planning.**  A puzzle is assembled backwards from the
   goal: the exit is placed in the last vault, then each preceding chamber is
   prepended together with the *lock* that opens the next one and the *key
   mechanism* that opens that lock.  The solver then verifies the whole board
   and reports the true minimal solution.  Multi-chamber "chain" puzzles are
   built exactly this way: stage 3 vault <- chicken blast <- stage 1 ordered
   bomb/fish drop <- start.

3. **Non-obvious mechanics.**  Gravity objects only move when triggered (the
   shield leaves a cell, a support disappears, an object is pushed off its
   support).  Supports are real objects: masks, H/V-fields, dolls, ledges.
   Ordered setups punish the tempting wrong order: dropping the fish first
   detonates the charge at the wrong height, destroying the only bomb and fish
   and sealing the passage forever.  The solver frequently discovers surprising
   legitimate routes (e.g. parking a fish on the vault roof and later pushing
   it down onto the bomb).

Families
--------
``study``    one-move miniature.
``vault``    open hall with a sealed vault; fish on a support above a bomb
             next to the vault wall (simple or ordered bomb+fish drop).
``chicken``  H-bomb next to a sealed vault; a supported chicken is launched
             vertically into the bomb's row and runs left through H-fields.
``chain``    two or three chambers in a snake layout, each opened by a
             different mechanism; the three-chamber version has two ordered
             drop traps and a chicken launcher between them.
``duo``      vault mechanism for Questor (B) plus a sealed chamber with Magus
             (A) and the exit: after the masks are collected a shield swap is
             mandatory.

Difficulty is measured by logical actions in the BFS-optimal solution (direct
pushes, gravity falls/runs, blasts, destroyed fields, masks, swaps, exit), not
by walking steps.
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
        "easy", "Лёгкая · хранилище и куриный залп", "4–7", 10, 60, 4, 7,
        "«Хранилище»: зал с запечатанным сейфом; рыба лежит на опоре (маске, H-поле или кукле) "
        "над бомбой у стены сейфа. Уберите опору и отойдите в сторону — рыба упадёт на бомбу. "
        "«Куриный залп»: курица упирается слева в опору; толкните её в ряд с бомбой, и она "
        "пробежит влево сквозь H-поля прямо в бомбу.",
    ),
    "medium": Difficulty(
        "medium", "Средняя · порядок и опоры", "6–11", 20, 90, 6, 11,
        "Ловушка порядка в «Хранилище»: бомба и рыба висят на опорах над целью. Сначала "
        "уроните бомбу на пьедестал, потом рыбу — иначе взрыв прогремит не там. Или «Куриный "
        "залп» с маской на пути курицы и куклой-стражем у ниши.",
    ),
    "hard": Difficulty(
        "hard", "Сложная · цепь из двух залов", "8–15", 18, 130, 8, 15,
        "«Цепь»: из стартовой комнаты в правый зал ведёт взрыв бомбы, а из зала — ещё один "
        "взрыв (куриный залп) в верхнюю комнату с выходом. Или «Хранилище» с ловушкой порядка "
        "и дополнительными объектами, или простой «Дуэт щитов».",
    ),
    "expert": Difficulty(
        "expert", "Эксперт · цепь из трёх залов", "12+", 55, 150, 12, None,
        "«Цепь» из трёх залов: в стартовой комнате ловушка порядка (бомба и рыба на опорах), "
        "в правом зале куриный залп, а за ним — ещё одна ловушка порядка и внутренний сейф с "
        "выходом. Или усиленный «Дуэт щитов».",
    ),
    "mixed": Difficulty(
        "mixed", "Смешанный набор · этюды и головоломки", "микс", 1, 150, 1, None,
        "В наборе чередуются этюды в один ход и все семьи головоломок: хранилища, куриный "
        "залп, цепи и дуэты щитов.",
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
    "vault": "Хранилище",
    "chicken": "Куриный залп",
    "chain": "Цепь",
    "duo": "Дуэт щитов",
}

_STUDY_SUFFIX = {
    (1, 0): "вправо", (-1, 0): "влево", (0, 1): "вниз", (0, -1): "вверх",
}
_ADJECTIVES = (
    "Тихий", "Тёмный", "Забытый", "Сияющий", "Коварный", "Древний",
    "Хрустальный", "Полуночный", "Последний", "Тайный", "Гулкий", "Медный",
    "Ледяной", "Звёздный", "Изломанный", "Скрытый", "Отражённый", "Печальный",
    "Обратный", "Упрямый",
)
_NOUNS = (
    "механизм", "предел", "чертог", "узел", "каскад", "контур", "замок",
    "ларец", "шкатулка", "рубеж", "порог", "разлом", "гребень", "лабиринт",
    "приют", "обман", "отклик", "свод", "капкан", "довод",
)

_MAX_ATTEMPTS = 16
_SUPPORTS = ("mask", "g", "doll")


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

    A direct push is an object movement starting on the shield's new cell (the
    shield steps into the object's old cell).  Objects moved only by gravity
    produce ``fall:*`` (fish, H-bomb) or ``run:*`` (chicken, V-bomb) tags.
    Consecutive identical tags collapse into one action; a push split by an
    incidental field destruction merges back.  Walking adds no actions.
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
    """3x3 brick pillar with Magus inside, somewhere on free floor."""
    for _ in range(200):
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
    and opens the alcove.  Returns the occupied cells, or None.
    """
    for _ in range(120):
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
        for _try in range(80):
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


def _add_doll_shrine(g: list[list[str]], rng: random.Random, x0: int, y0: int, x1: int, y1: int,
                     protected: set[tuple[int, int]], count: int,
                     avoid_x: int | None = None) -> int:
    """Decorative 3x3 brick shrine with an immovable doll inside.

    The doll is walled in on all four sides, so it looks like a statue and
    never multiplies the solver's state space (unlike a free-roaming doll).
    """
    placed = 0
    for _ in range(count * 5):
        if placed >= count:
            break
        for _try in range(120):
            px = rng.randint(x0, x1 - 2)
            py = rng.randint(y0, y1 - 2)
            cells = [(px + dx, py + dy) for dx in range(3) for dy in range(3)]
            if any(g[y][x] != "." or (x, y) in protected for x, y in cells):
                continue
            if avoid_x is not None and px <= avoid_x <= px + 2:
                continue
            for x, y in cells:
                g[y][x] = "#"
            g[py + 1][px + 1] = "d"
            protected.update(cells)
            placed += 1
            break
    return placed


def _place_extra_fields(g: list[list[str]], rng: random.Random, x0: int, y0: int,
                        x1: int, y1: int, protected: set[tuple[int, int]], count: int,
                        avoid: Iterable[tuple[int, int]] = ()) -> int:
    bad = set(avoid)
    placed = 0
    for _ in range(count):
        for _try in range(80):
            x = rng.randint(x0 + 1, x1 - 1)
            y = rng.randint(y0 + 1, y1 - 1)
            if g[y][x] != "." or (x, y) in protected or (x, y) in bad:
                continue
            g[y][x] = rng.choice(["g", "w"])
            protected.add((x, y))
            placed += 1
            break
    return placed


def _place_open_masks(g: list[list[str]], rng: random.Random, cells: Iterable[tuple[int, int]],
                      protected: set[tuple[int, int]], count: int) -> int:
    cands = [(x, y) for x, y in cells
             if 0 <= x < W and 0 <= y < H and g[y][x] == "." and (x, y) not in protected]
    rng.shuffle(cands)
    placed = 0
    for x, y in cands:
        if placed >= count:
            break
        g[y][x] = "m"
        protected.add((x, y))
        placed += 1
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
            min_tokens: dict[str, int] | None = None,
            require_swap: bool = False, forbid_swap: bool = False,
            max_states: int = 120000, max_depth: int = 220) -> GeneratedLevel:
    """Validate (including world support rules), BFS-verify and package a map."""
    v = validate_rows(rows, check_gravity=True)
    if not v.ok:
        raise GenerationError(f"{family}: invalid map: {v.errors[:3]}")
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
    tokens = list(analysis.actions)
    token_set = set(tokens)
    for token in required:
        if token not in token_set:
            raise GenerationError(f"{family}: optimal solution lacks required action {token}")
    for alternatives in required_any:
        opts = tuple(alternatives)
        if not any(t in token_set for t in opts):
            raise GenerationError(f"{family}: optimal solution lacks any of {opts}")
    for token, minimum in (min_tokens or {}).items():
        if tokens.count(token) < minimum:
            raise GenerationError(
                f"{family}: optimal solution has {tokens.count(token)} {token!r}, need {minimum}"
            )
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
# Family "vault" (also builds "duo"): open hall + sealed vault block
# ---------------------------------------------------------------------------
def _build_vault(rng: random.Random, difficulty: str, diff: Difficulty,
                 title: str | None, seed: int, attempts: int, *,
                 ordered: bool, rich: bool, duo: bool = False) -> GeneratedLevel:
    g = _blank()
    if duo:
        hw = rng.randint(15, 18)
        hh = rng.randint(11, 14)
        k = 2
        want_niche = False
        bars = 0
        decoys = 0
        fields = 0
        support_options = ("g",) if ordered else ("mask", "g", "doll")
        mask_limit = 3
    else:
        hw = rng.randint(16, 22) if (rich or ordered) else rng.randint(14, 19)
        hh = rng.randint(12, 17) if (rich or ordered) else rng.randint(11, 15)
        k = rng.randint(2, 3)
        want_niche = rich and rng.random() < 0.65
        bars = rng.randint(1, 2) if rich else rng.randint(0, 1)
        decoys = 1 if rich else rng.randint(0, 1)
        fields = rng.randint(0, 2) if rich else rng.randint(0, 1)
        if ordered:
            support_options = ("mask", "g")
        else:
            support_options = ("mask", "mask", "g", "doll")
        # Keep the number of masks moderate: each extra mask multiplies BFS states.
        mask_limit = 4 if (rich and not ordered) else 3
    hx0 = 1 + rng.randint(0, 30 - hw)
    hy0 = 1 + rng.randint(0, 30 - hh)
    hx1, hy1 = hx0 + hw - 1, hy0 + hh - 1
    _fill(g, hx0, hy0, hx1, hy1)

    vault_left = rng.random() < 0.5
    sign = 1 if vault_left else -1
    vx = hx0 + 3 if vault_left else hx1 - 3
    vy = hy1 - k - 1
    if not (hx0 + 1 <= vx - 1 and vx + 1 <= hx1 - 1 and hy0 + 1 <= vy - 1 and vy + k <= hy1 - 1):
        raise _AttemptFailed
    for yy in range(vy - 1, vy + k + 1):
        for xx in range(vx - 1, vx + 2):
            g[yy][xx] = "#"
    for j in range(k):
        g[vy + j][vx] = "m" if (duo or j < k - 1) else "G"
    tx = vx + 2 * sign
    if not (hx0 + 1 <= tx <= hx1 - 1):
        raise _AttemptFailed
    g[vy + 1][tx] = "#"                  # pedestal beside the vault wall

    protected: set[tuple[int, int]] = set()
    for yy in range(vy - 2, vy + k + 2):
        for xx in range(vx - 2, vx + 3):
            protected.add((xx, yy))
    protected.add((tx, vy + 1))
    protected.add((tx, vy))

    def place(kind: str, x: int, y: int) -> None:
        g[y][x] = {"mask": "m", "g": "g", "doll": "d"}[kind]

    required_any: list[tuple[str, ...]] = []
    if ordered:
        b0 = vy - 3
        b_sup = b0 + 1
        f0 = b0 - 4
        f_sup = f0 + 1
        if f0 < hy0 + 1 or b_sup > vy - 2:
            raise _AttemptFailed
        sb = rng.choice(support_options)
        sf = rng.choice(support_options)
        base_masks = k if duo else k - 1
        while base_masks + (sb == "mask") + (sf == "mask") > mask_limit:
            if sf == "mask":
                sf = "g"
            elif sb == "mask":
                sb = "g"
            else:
                raise _AttemptFailed
        place(sb, tx, b_sup)
        g[b0][tx] = "b"
        place(sf, tx, f_sup)
        g[f0][tx] = "s"
        protected.update((tx, yy) for yy in range(f0 - 1, vy + 1))
        for yy in range(f_sup + 2, b0):
            g[yy][tx] = "."
        for yy in range(b_sup + 2, vy):
            g[yy][tx] = "."
        for srow in (f_sup, b_sup):
            protected.add((tx - 1, srow))
            protected.add((tx + 1, srow))
        required_any = [("fall:b", "push:b"), ("fall:s", "push:s")]
    else:
        f0 = vy - rng.randint(4, 5)
        f_sup = f0 + 1
        if f0 < hy0 + 1 or f_sup > vy - 2:
            raise _AttemptFailed
        sf = rng.choice(support_options)
        if duo and (k + (sf == "mask")) > mask_limit:
            sf = "g"
        g[vy][tx] = "b"
        place(sf, tx, f_sup)
        g[f0][tx] = "s"
        protected.update((tx, yy) for yy in range(f0 - 1, vy + 1))
        for yy in range(f_sup + 2, vy):
            g[yy][tx] = "."
        protected.add((tx - 1, f_sup))
        protected.add((tx + 1, f_sup))
        required_any = [("fall:s", "push:s")]
    # keep floor corridor next to the supports open (walking beside them)
    for yy in range(hy0, vy + 1):
        protected.add((tx - 1, yy))

    if duo:
        # Sealed 3x2 chamber in the top corner opposite the vault.
        cx0 = hx0 if vault_left else hx1 - 2
        cy0 = hy0
        cx1, cy1 = cx0 + 2, cy0 + 1
        ring_cells = {(xx, yy) for yy in range(cy0 - 1, cy1 + 2)
                      for xx in range(cx0 - 1, cx1 + 2)}
        if ring_cells & protected:
            raise _AttemptFailed
        if any(g[yy][xx] != "." for yy in range(cy0, cy1 + 1) for xx in range(cx0, cx1 + 1)):
            raise _AttemptFailed
        _fill(g, cx0, cy0, cx1, cy1)
        for xx in range(cx0 - 1, cx1 + 1):
            g[cy1 + 1][xx] = "#"
        side = cx1 + 1 if vault_left else cx0 - 1
        for yy in range(cy0 - 1, cy1 + 2):
            g[yy][side] = "#"
        g[cy0][cx1 if vault_left else cx0] = "A"
        g[cy1][cx0 if vault_left else cx1] = "G"
        protected |= ring_cells
    else:
        if not _put_a_pillar(g, rng, hx0, hy0, hx1, hy1, protected):
            raise _AttemptFailed

    niches = 0
    masks_now = sum(row.count("m") for row in g)
    if want_niche and masks_now < mask_limit:
        placed_cells = _place_mask_niche(g, rng, hx0, hy0, hx1, hy1, protected)
        if placed_cells is None:
            raise _AttemptFailed
        protected |= placed_cells
        niches = 1
        masks_now += 1
    _add_bar_walls(g, rng, hx0, hy0, hx1, hy1, protected, bars)

    mech_cells = {(x, y) for y in range(max(hy0, vy - 10), min(hy1, vy + 2) + 1)
                  for x in range(max(hx0, tx - 9), min(hx1, tx + 9) + 1)}
    room = max(0, mask_limit - masks_now)
    extra_masks = rng.randint(0, min(2, room)) if rich else 0
    placed = _place_open_masks(g, rng, mech_cells, protected, extra_masks)
    if placed != extra_masks:
        raise _AttemptFailed
    if fields:
        _place_extra_fields(g, rng, hx0, hy0, hx1, hy1, protected, fields)
    if decoys:
        _add_doll_shrine(g, rng, hx0, hy0, hx1, hy1, protected, decoys, avoid_x=tx)

    cands = [(x, yy) for yy in range(hy0, hy1 + 1) for x in range(hx0, hx1 + 1)
             if g[yy][x] == "." and (x, yy) not in protected and abs(x - tx) >= 3]
    if not cands:
        raise _AttemptFailed
    far = sorted(cands, key=lambda p: abs(p[0] - tx) + abs(p[1] - vy), reverse=True)
    px, py = rng.choice(far[:max(1, len(far) // 3)])
    g[py][px] = "B"

    rows = _rows(g)
    required = ["blast", "mask", "exit"]
    if niches:
        required.append("push:d")
    if duo:
        required.append("swap")
    family = "duo" if duo else "vault"
    return _finish(rows, family=family, difficulty=difficulty, diff=diff, title=title,
                   seed=seed, attempts=attempts, required=required,
                   required_any=required_any, require_swap=duo, forbid_swap=not duo,
                   max_states=150000 if duo else 90000,
                   max_depth=220 if duo else 170)


# ---------------------------------------------------------------------------
# Family "chicken": launched chicken runs left through H-fields into a bomb
# ---------------------------------------------------------------------------
def _build_chicken(rng: random.Random, difficulty: str, diff: Difficulty,
                   title: str | None, seed: int, attempts: int, *, rich: bool) -> GeneratedLevel:
    g = _blank()
    hw = rng.randint(19, 24) if rich else rng.randint(17, 22)
    hh = rng.randint(14, 18) if rich else rng.randint(12, 16)
    hx0 = 1 + rng.randint(0, 30 - hw)
    hy0 = 1 + rng.randint(0, 30 - hh)
    hx1, hy1 = hx0 + hw - 1, hy0 + hh - 1
    _fill(g, hx0, hy0, hx1, hy1)

    k = rng.randint(2, 3)
    vx = hx0 + rng.randint(4, hw - 9)
    vy = hy1 - k - 1
    if not (hx0 + 2 <= vx - 1 and vx + 1 <= hx1 - 3 and hy0 + 1 <= vy - 1 and vy + k <= hy1 - 1):
        raise _AttemptFailed
    for yy in range(vy - 1, vy + k + 1):
        for xx in range(vx - 1, vx + 2):
            g[yy][xx] = "#"
    for j in range(k):
        g[vy + j][vx] = "m" if j < k - 1 else "G"
    bx = vx + 2                           # H-bomb next to the right vault wall
    if bx + 4 > hx1 - 1:
        raise _AttemptFailed
    g[vy][bx] = "b"
    g[vy + 1][bx] = "#"                   # firm support for the H-bomb
    cx = bx + rng.randint(2, 4)
    cs = cx - 1                           # firm support on the chicken's left
    if cs < hx0 or cx > hx1 - 1:
        raise _AttemptFailed
    above = rng.random() < 0.5
    if above and vy - 2 < hy0 + 1:
        above = False
    cy = vy - 1 if above else vy + 1
    sy = cy - 1 if above else cy + 1
    if not (hy0 <= sy <= hy1 and hy0 <= cy <= hy1):
        raise _AttemptFailed

    protected: set[tuple[int, int]] = set()
    for yy in range(vy - 2, vy + k + 2):
        for xx in range(vx - 2, vx + 3):
            protected.add((xx, yy))
    protected |= {(bx, vy), (bx, vy + 1), (bx + 1, vy)}
    lane = [(x, vy) for x in range(bx + 1, cx)]
    protected |= set(lane)
    protected |= {(cx, cy), (cx, sy), (cx, vy), (cs, cy)}
    g[cy][cx] = "c"                      # the chicken leaning on its support

    # Chicken rests against a firm support on its left.
    mask_count = k - 1
    support_choices = ["wall", "wall", "w"]
    if mask_count < 4:
        support_choices.append("mask")
    support_kind = rng.choice(support_choices)
    if support_kind == "wall":
        g[cy][cs] = "#"
        extra_y = cy - 1 if above else cy + 1
        if hy0 <= extra_y <= hy1 and g[extra_y][cs] == "." and (cs, extra_y) not in protected:
            g[extra_y][cs] = "#"
            protected.add((cs, extra_y))
    elif support_kind == "mask":
        g[cy][cs] = "m"
        mask_count += 1
    elif support_kind == "doll":
        g[cy][cs] = "d"
    else:
        g[cy][cs] = "w"

    # H-fields on the lane are smashed by the running chicken; optionally a
    # mask lies on the lane and must be collected before launching.
    path_fields = rng.randint(1, min(3, len(lane))) if rich else 1
    lane_cells = list(lane)
    rng.shuffle(lane_cells)
    lane_mask = (len(lane_cells) > path_fields and mask_count < 4
                 and rng.random() < (0.75 if rich else 0.35))
    for x, yy in lane_cells[:path_fields]:
        g[yy][x] = "g"
    if lane_mask:
        mx, my = lane_cells[path_fields]
        g[my][mx] = "m"
        mask_count += 1

    if not _put_a_pillar(g, rng, hx0, hy0, hx1, hy1, protected):
        raise _AttemptFailed
    want_niche = rich and rng.random() < 0.6 and mask_count < 4
    niches = 0
    if want_niche:
        placed_cells = _place_mask_niche(g, rng, hx0, hy0, hx1, hy1, protected)
        if placed_cells is None:
            raise _AttemptFailed
        protected |= placed_cells
        niches = 1
        mask_count += 1
    bars = rng.randint(1, 2) if rich else rng.randint(0, 1)
    _add_bar_walls(g, rng, hx0, hy0, hx1, hy1, protected, bars)
    extra_masks = rng.randint(0, min(1, max(0, 4 - mask_count))) if rich else 0
    mech_cells = {(x, y) for y in range(max(hy0, vy - 9), min(hy1, vy + 5) + 1)
                  for x in range(hx0, hx1 + 1)}
    if _place_open_masks(g, rng, mech_cells, protected, extra_masks) != extra_masks:
        raise _AttemptFailed
    if rich and rng.random() < 0.6:
        _place_extra_fields(g, rng, hx0, hy0, hx1, hy1, protected, 1)
    _add_doll_shrine(g, rng, hx0, hy0, hx1, hy1, protected, 2 if rich else 1, avoid_x=bx)

    cands = [(x, yy) for yy in range(hy0, hy1 + 1) for x in range(hx0, hx1 + 1)
             if g[yy][x] == "." and (x, yy) not in protected and abs(x - bx) >= 3]
    if not cands:
        raise _AttemptFailed
    far = sorted(cands, key=lambda p: abs(p[0] - bx) + abs(p[1] - vy), reverse=True)
    px, py = rng.choice(far[:max(1, len(far) // 3)])
    g[py][px] = "B"

    rows = _rows(g)
    required = ["push:c", "field", "blast", "mask", "exit"]
    if niches:
        required.append("push:d")
    return _finish(rows, family="chicken", difficulty=difficulty, diff=diff, title=title,
                   seed=seed, attempts=attempts, required=required, forbid_swap=True,
                   max_states=90000, max_depth=190)


# ---------------------------------------------------------------------------
# Family "chain": reverse-planned snake of 2 or 3 chambers
# ---------------------------------------------------------------------------
def _chain_ordered_mechanism(g: list[list[str]], rng: random.Random, tx: int, target_y: int,
                             top_y: int, protected: set[tuple[int, int]],
                             mask_slots: int) -> int:
    """Place an ordered bomb/fish drop on column ``tx`` ending at ``target_y``.

    Bomb hangs on a removable support above the target cell and the fish hangs
    on its own support above the bomb.  Wrong order (fish first) is a dead end
    because the blast happens too high.  At most ``mask_slots`` supports become
    masks (other supports are H-fields, keeping the BFS state space small).
    Returns how many mask supports were used.
    """
    b0 = target_y - 3
    b_sup = b0 + 1
    f0 = target_y - 7
    f_sup = f0 + 1
    if f0 < top_y or b_sup > target_y - 2:
        raise _AttemptFailed
    used = 0

    def choose(kind: str) -> str:
        nonlocal used
        if kind == "mask" and used >= mask_slots:
            return "g"
        if kind == "mask":
            used += 1
        return kind

    sb = choose(rng.choice(("mask", "g")))
    sf = choose(rng.choice(("mask", "g")))
    g[target_y][tx] = "."                 # empty target for the falling bomb
    g[target_y + 1][tx] = "#"             # pedestal
    g[b0][tx] = "b"
    g[b_sup][tx] = {"mask": "m", "g": "g"}[sb]
    g[f0][tx] = "s"
    g[f_sup][tx] = {"mask": "m", "g": "g"}[sf]
    for yy in range(f_sup + 2, b0):
        g[yy][tx] = "."
    for yy in range(b_sup + 2, target_y):
        g[yy][tx] = "."
    protected.update((tx, yy) for yy in range(f0 - 1, target_y + 2))
    for srow in (f_sup, b_sup):
        protected.add((tx - 1, srow))
        protected.add((tx + 1, srow))
    protected.add((tx - 1, f_sup))
    return used


def _build_chain(rng: random.Random, difficulty: str, diff: Difficulty,
                 title: str | None, seed: int, attempts: int, *, stages: int) -> GeneratedLevel:
    """Three chambers in a snake: C0 (bottom-left) -> C1 (right hall) -> C2 (top-left).

    Reverse plan: the final vault/exit lives in C2; the chicken launcher in C1
    is placed to open the gate into C2; C0's ordered drop opens the gate into C1.
    """
    g = _blank()
    lx1 = rng.randint(12, 14)            # right edge of left chambers
    ty1 = rng.randint(12, 15)            # bottom edge of top-left chamber C2
    hx0 = lx1 + 3                        # right hall C1 starts here
    hx1 = 29
    top0 = ty1 + 3                       # C0 top row
    _fill(g, 2, 3, lx1, ty1)             # C2 (top-left)
    _fill(g, 2, top0, lx1, 28)           # C0 (bottom-left, start)
    _fill(g, hx0, 3, hx1, 28)            # C1 (right hall)
    # portal rows
    y1 = rng.randint(ty1 + 10, 27)       # C0 -> C1 gate row
    g[y1][lx1 + 2] = "."                 # doorway notch in the thick wall
    # ---- C0: ordered bomb/fish drop opening the gate at (lx1+1, y1)
    _MAX_MASKS = 3 if stages == 3 else 2
    support_slots = rng.randint(0, 2 if stages == 3 else 1)
    protected0: set[tuple[int, int]] = set()
    used0 = _chain_ordered_mechanism(g, rng, lx1, y1, top0, protected0, support_slots)
    slots_left = support_slots - used0

    # ---- C2: either an exit chamber (2 stages) or an inner ordered vault (3)
    protected2: set[tuple[int, int]] = set()
    y2: int | None = None
    if stages == 3:
        tvy = rng.randint(max(9, ty1 - 3), ty1 - 2)
        vx2 = lx1 - 1
        tx2 = vx2 - 2
        if tx2 - 1 < 2:
            raise _AttemptFailed
        # shell 3 wide x 4 tall, cavity column vx2 rows tvy..tvy+1
        for yy in range(tvy - 1, tvy + 3):
            for xx in range(vx2 - 1, vx2 + 2):
                g[yy][xx] = "#"
        g[tvy][vx2] = "m"
        g[tvy + 1][vx2] = "G"
        protected2 |= {(xx, yy) for yy in range(tvy - 2, tvy + 4)
                       for xx in range(vx2 - 2, vx2 + 3)}
        used2 = _chain_ordered_mechanism(g, rng, tx2, tvy, 3, protected2, slots_left)
        max_y2 = min(ty1 - 1, tvy - 2)
        if max_y2 < 4:
            raise _AttemptFailed
        y2 = rng.randint(4, max_y2)
    else:
        y2 = rng.randint(4, ty1 - 1)
    if y2 == y1:
        raise _AttemptFailed
    # protect portal cell and gate row (no random additions on C2 portal route)
    protected2 |= {(lx1, y2), (lx1 + 1, y2)}
    protected2.add((lx1, y2))
    # C1 -> C2 bomb sits in the doorway notch at row y2
    g[y2][lx1 + 2] = "b"
    protected1: set[tuple[int, int]] = {(lx1 + 2, y2), (lx1 + 1, y2), (lx1, y2)}

    # ---- C1: chicken launcher opening the gate (lx1+1, y2) into C2
    above = rng.random() < 0.5
    if above and y2 - 2 < 4:
        above = False
    cy = y2 - 1 if above else y2 + 1
    sy = cy - 1 if above else cy + 1
    if not (3 <= sy <= 28 and 3 <= cy <= 28):
        raise _AttemptFailed
    max_cx = min(hx1 - 2, hx0 + 8)
    min_cx = hx0 + 3
    if min_cx > max_cx:
        raise _AttemptFailed
    cx = rng.randint(min_cx, max_cx)
    cs = cx - 1                           # firm support on the chicken's left
    lane = [(x, y2) for x in range(lx1 + 3, cx)]
    protected1 |= set(lane) | {(cx, cy), (cx, sy), (cx, y2), (cs, cy)}
    g[cy][cx] = "c"
    support_choices = ["wall", "wall", "doll", "w"]
    if sum(row.count("m") for row in g) < _MAX_MASKS:
        support_choices.append("mask")
    support_kind = rng.choice(support_choices)
    if support_kind == "wall":
        g[cy][cs] = "#"
        extra_y = cy - 1 if above else cy + 1
        if 3 <= extra_y <= 28 and g[extra_y][cs] == "." and (cs, extra_y) not in protected1:
            g[extra_y][cs] = "#"
            protected1.add((cs, extra_y))
    elif support_kind == "mask":
        g[cy][cs] = "m"
    elif support_kind == "doll":
        g[cy][cs] = "d"
    else:
        g[cy][cs] = "w"
    path_fields = rng.randint(1, min(3, max(1, len(lane) - 1)))
    lane_cells = list(lane)
    rng.shuffle(lane_cells)
    lane_mask = (rng.random() < 0.5 and len(lane_cells) > path_fields
                 and sum(row.count("m") for row in g) < _MAX_MASKS)
    for x, yy in lane_cells[:path_fields]:
        g[yy][x] = "g"
    if lane_mask:
        mx, my = lane_cells[path_fields]
        g[my][mx] = "m"

    # ---- C2 finishing touches (stage 2: exit chamber; stage 3: inner vault room)
    if stages == 2:
        open_cells = [(x, yy) for yy in range(3, ty1 + 1) for x in range(2, lx1 + 1)
                      if g[yy][x] == "." and (x, yy) not in protected2
                      and (x, yy) != (lx1, y2)]
        rng.shuffle(open_cells)
        if len(open_cells) < 4:
            raise _AttemptFailed
        gx, gy = open_cells[0]
        g[gy][gx] = "G"
        protected2.add((gx, gy))
        existing = sum(row.count("m") for row in g)
        free_mask_room = _MAX_MASKS - existing
        c2_masks = min(rng.randint(1, 2), free_mask_room) if free_mask_room > 0 else 0
        if existing + c2_masks == 0:
            c2_masks = 1
        if _place_open_masks(g, rng, open_cells[1:], protected2, c2_masks) != c2_masks:
            raise _AttemptFailed
        c2_niches = 0
        if rng.random() < 0.7 and sum(row.count("m") for row in g) < _MAX_MASKS:
            placed_cells = _place_mask_niche(g, rng, 2, 3, lx1, ty1, protected2)
            if placed_cells is None:
                raise _AttemptFailed
            protected2 |= placed_cells
            c2_niches = 1
        _add_bar_walls(g, rng, 2, 3, lx1, ty1, protected2, rng.randint(0, 1))
    else:
        c2_niches = 0

    # ---- C0 extras
    c0_cells = [(x, yy) for yy in range(top0, 29) for x in range(2, lx1 + 1)
                if g[yy][x] == "." and (x, yy) not in protected0]
    if not c0_cells:
        raise _AttemptFailed
    px, py = rng.choice(c0_cells)
    g[py][px] = "B"
    protected0.add((px, py))

    # ---- C1 extras
    if not _put_a_pillar(g, rng, hx0, 3, 29, 28, protected1):
        raise _AttemptFailed
    c1_niche = rng.random() < 0.4 and sum(row.count("m") for row in g) < _MAX_MASKS
    c1_niches = 0
    if c1_niche:
        placed_cells = _place_mask_niche(g, rng, hx0, 3, 29, 28, protected1)
        if placed_cells is not None:
            protected1 |= placed_cells
            c1_niches = 1
    _add_bar_walls(g, rng, hx0, 3, 29, 28, protected1, rng.randint(1, 2))
    c1_mask_cells = [(x, yy) for yy in range(max(3, y2 - 8), min(28, y2 + 10) + 1)
                     for x in range(hx0, 29)]
    want_c1_masks = 1 if (stages == 3 and sum(row.count("m") for row in g) < _MAX_MASKS) else 0
    if _place_open_masks(g, rng, c1_mask_cells, protected1, want_c1_masks) != want_c1_masks:
        raise _AttemptFailed
    _add_doll_shrine(g, rng, hx0, 3, 29, 28, protected1, 2, avoid_x=lx1 + 2)

    rows = _rows(g)
    niches = c1_niches + (c2_niches if stages == 2 else 0)
    required = ["push:c", "field", "blast", "mask", "exit"]
    if niches:
        required.append("push:d")
    min_tokens = {"blast": stages}
    return _finish(rows, family="chain", difficulty=difficulty, diff=diff, title=title,
                   seed=seed, attempts=attempts, required=required,
                   required_any=(("fall:b", "push:b"), ("fall:s", "push:s")),
                   min_tokens=min_tokens, forbid_swap=True,
                   max_states=190000 if stages == 3 else 150000,
                   max_depth=260 if stages == 3 else 230)


# ---------------------------------------------------------------------------
# Difficulty -> builder selection
# ---------------------------------------------------------------------------
def _build_once(difficulty: str, rng: random.Random, seed: int, attempt: int,
                title: str | None) -> GeneratedLevel:
    diff = DIFFICULTIES[difficulty]
    if difficulty == "study":
        return _build_study(rng, difficulty, diff, title, seed, attempt)
    if difficulty == "easy":
        if rng.random() < 0.5:
            return _build_chicken(rng, difficulty, diff, title, seed, attempt, rich=False)
        return _build_vault(rng, difficulty, diff, title, seed, attempt,
                            ordered=False, rich=False)
    if difficulty == "medium":
        if rng.random() < 0.55:
            return _build_vault(rng, difficulty, diff, title, seed, attempt,
                                ordered=True, rich=False)
        return _build_chicken(rng, difficulty, diff, title, seed, attempt, rich=True)
    if difficulty == "hard":
        roll = rng.random()
        if roll < 0.62:
            return _build_chain(rng, difficulty, diff, title, seed, attempt, stages=2)
        if roll < 0.85:
            return _build_vault(rng, difficulty, diff, title, seed, attempt,
                                ordered=True, rich=True)
        return _build_vault(rng, difficulty, diff, title, seed, attempt,
                            ordered=True, rich=False, duo=True)
    if difficulty == "expert":
        return _build_chain(rng, difficulty, diff, title, seed, attempt, stages=3)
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
