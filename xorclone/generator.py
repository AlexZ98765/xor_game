"""Constructive puzzle generator for XOR maps (pure Python).

The generator no longer carves mazes.  Every map is built around a short
chain of *substantive logical actions* involving the XOR objects, and the
finished board is verified with the exact breadth-first solver from
:mod:`xorclone.solver`.

Construction families
---------------------
``study``
    A one-move miniature: the active shield has exactly one legal move, into
    an open exit.  Useful as an introduction.

``doll``  (Кукла-стоппер)
    A hard-pushed doll blocks the corridor.  Pushing it forward jams the
    passage forever; the player must walk around a loop, get below/above the
    doll and push it sideways into a niche, then continue to the masks/exit.

``fish``  (Рыба-подрывник)
    A fish sits on a ledge over a shaft.  Push it off the ledge: it falls
    onto an H-bomb and the explosion blasts a wall out of the vault.

``chicken``  (Куриный заряд)
    A chicken is pushed off its perch; it runs through H-fields into a
    V-bomb, and the vertical explosion opens the vault below.

``duo``  (Дуэт щитов)
    Questor (B) has to solve the fish/bomb vault to collect the masks, then
    the player swaps to Magus (A), who is sealed in a separate corridor and
    reaches the exit.  The swap is a mandatory logical action.

``cascade``  (Каскад)
    A doll gate, a fish-bomb vault and an optional force field are chained in
    one room: push the doll into its niche, push the fish off the ledge, use
    the blast to enter the vault, collect the masks and leave through the exit.

Difficulty is defined by the number of logical actions (push / fall /
explosion / field destruction / mask pickup / shield swap / exit) extracted
from the solver's shortest solution — *not* by the raw number of shield
steps.  Walking along corridors does not count as a logical action.

===========  ==========================  ===========================
``study``    1 move                      1 logical action
``easy``     8–40 moves                  3–4 logical actions (doll)
``medium``   12–55 moves                 4–5 logical actions (fish/chicken)
``hard``     16–75 moves                 5–6 logical actions (duo/cascade)
``expert``   16–120 moves                6+ logical actions (field cascade / duo)
``mixed``    pack of studies + multi-move object puzzles
===========  ==========================  ===========================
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
from .levelkit import template_level, validate_rows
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
        "easy", "Лёгкая · 3–4 логических действия", "3–4", 8, 40, 3, 4,
        "Кукла-стоппер: бесполезно толкать её вперёд — обойдите петлю и задвиньте куклу в нишу, "
        "освободив путь к маскам и выходу.",
    ),
    "medium": Difficulty(
        "medium", "Средняя · 4–5 логических действий", "4–5", 12, 55, 4, 5,
        "Рыба или курица и бомба: подтолкните объект к краю, дайте ему упасть или пробежать "
        "в бомбу — взрыв откроет стену хранилища с масками.",
    ),
    "hard": Difficulty(
        "hard", "Сложная · 5–6 логических действий", "5–6", 16, 75, 5, 6,
        "Дуэт щитов или каскад: сначала объекты открывают хранилище с масками, затем ход "
        "тратится на смену щита (или на куклу перед подрывом).",
    ),
    "expert": Difficulty(
        "expert", "Эксперт · 6+ логических действий", "6+", 16, 120, 6, None,
        "Каскад с куклой, рыбой, полем и бомбой либо усиленный дуэт: несколько зависимых "
        "действий подряд, каждое из которых обязательно в оптимальном решении.",
    ),
    "mixed": Difficulty(
        "mixed", "Смешанный набор · этюды и объектные головоломки", "микс", 1, 120, 1, None,
        "В наборе чередуются этюды в один ход и головоломки с куклой, рыбой, курицей, "
        "бомбами, полями и сменой щита.",
    ),
}

DIFFICULTY_ORDER: tuple[str, ...] = ("study", "easy", "medium", "hard", "expert", "mixed")
MULTI_KEYS: tuple[str, ...] = ("easy", "medium", "hard", "expert")

_OBJECT_ICONS = frozenset({FISH, CHICKEN, H_BOMB, V_BOMB, DOLL})
_ACTION_TITLES: dict[str, str] = {
    "push:s": "толчок рыбы",
    "push:c": "толчок курицы",
    "push:b": "толчок бомбы",
    "push:p": "толчок бомбы",
    "push:d": "толчок куклы",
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
    "doll": "Кукла-стоппер",
    "fish": "Рыба-подрывник",
    "chicken": "Куриный заряд",
    "duo": "Дуэт щитов",
    "cascade": "Каскад",
}

_STUDY_SUFFIX = {
    (1, 0): "вправо", (-1, 0): "влево", (0, 1): "вниз", (0, -1): "вверх",
}
_ADJECTIVES = (
    "Тихий", "Тёмный", "Забытый", "Сияющий", "Коварный", "Древний",
    "Хрустальный", "Полуночный", "Последний", "Тайный", "Гулкий", "Медный",
    "Ледяной", "Звёздный", "Изломанный", "Скрытый",
)
_NOUNS = (
    "механизм", "предел", "чертог", "узел", "каскад", "контур", "замок",
    "ларец", "шкатулка", "рубеж", "порог", "разлом", "гребень", "лабиринт",
)

_DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))


class GenerationError(RuntimeError):
    """Raised when no verified map could be produced for the request."""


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

    Consecutive pushes of the same object count once; walking between two
    interactions adds no action.  An object push followed by an explosion in
    the same move yields two actions (push + blast), and a destroyed field is
    recorded separately.  Repeated pushes of the same object split by an
    incidental field destruction are merged back into one push action.
    """
    st = GameState(rows)
    actions = tuple(int(a) for a in solution)
    trace: list[str] = []
    for action in actions:
        if action == SWAP:
            st.swap()
        else:
            st.do_move(action)
        tags: list[str] = []
        for ev in st.events:
            kind = ev[0] if ev else ""
            tag = ""
            if kind == "move":
                icon = ev[1]
                if icon in _OBJECT_ICONS:
                    tag = f"push:{ICON_TO_CHAR[icon]}"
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
# Layout helper
# ---------------------------------------------------------------------------
class _Layout:
    """Small local canvas with walls everywhere except explicitly carved cells."""

    def __init__(self) -> None:
        self.cells: dict[tuple[int, int], str] = {}

    def floor_rect(self, x0: int, y0: int, x1: int, y1: int) -> None:
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.cells[(x, y)] = "."

    def put(self, x: int, y: int, ch: str) -> None:
        self.cells[(x, y)] = ch

    def bbox(self) -> tuple[int, int, int, int]:
        xs = [x for x, _ in self.cells]
        ys = [y for _, y in self.cells]
        return min(xs), min(ys), max(xs), max(ys)

    def render(self, rng: random.Random, *, flip_x: bool = False, flip_y: bool = False,
               reserve_a: bool = True) -> tuple[str, ...]:
        minx, miny, maxx, maxy = self.bbox()
        w, h = maxx - minx + 1, maxy - miny + 1
        if w > 27 or h > 27:
            raise GenerationError("layout does not fit the 32x32 board")
        ox = rng.randint(4, 31 - w)
        oy = rng.randint(4, 31 - h)
        grid = [["#"] * W for _ in range(H)]
        for (x, y), ch in self.cells.items():
            lx = (maxx - x) if flip_x else (x - minx)
            ly = (maxy - y) if flip_y else (y - miny)
            gx, gy = ox + lx, oy + ly
            if not (1 <= gx <= W - 2 and 1 <= gy <= H - 2):
                raise GenerationError("layout cell left the editable interior")
            grid[gy][gx] = ch
        if reserve_a:
            # Magus waits in an isolated 1-cell niche at (2, 2).
            for nx, ny in ((1, 2), (3, 2), (2, 1), (2, 3)):
                if grid[ny][nx] != "#":
                    raise GenerationError("reserved Magus niche was carved")
            grid[2][2] = "A"
        return tuple("".join(row) for row in grid)


def _title(rng: random.Random, prefix: str) -> str:
    name = f"{rng.choice(_ADJECTIVES)} {rng.choice(_NOUNS)}"
    return f"{prefix}: {name}"


def _count_masks(rows: Iterable[str]) -> int:
    return sum(row.count("m") for row in rows)


def _finish(rows: tuple[str, ...], *, family: str, difficulty: str, diff: Difficulty,
            title: str | None, seed: int, attempts: int,
            required_actions: Iterable[str] = (), require_swap: bool = False,
            forbid_swap: bool = True) -> GeneratedLevel:
    """Validate and BFS-verify a constructed map, then wrap it as GeneratedLevel."""
    v = validate_rows(rows)
    if not v.ok:
        raise GenerationError(f"invalid map: {v.errors}")
    res = solve(rows, max_states=60000, max_depth=90)
    if not res.solved or res.min_moves is None:
        raise GenerationError("solver did not find a winning solution")
    if not (diff.lo <= res.min_moves <= diff.hi):
        raise GenerationError(
            f"{family}: {res.min_moves} moves outside {diff.lo}..{diff.hi}"
        )
    analysis = analyze_solution(rows, res.solution)
    for token in required_actions:
        if token not in analysis.actions:
            raise GenerationError(f"{family}: solution lacks required action {token}")
    if require_swap and SWAP not in res.solution:
        raise GenerationError(f"{family}: optimal solution does not swap shields")
    if forbid_swap and not require_swap and SWAP in res.solution:
        raise GenerationError(f"{family}: unexpected shield swap in optimal solution")
    if analysis.logical_actions < diff.min_actions:
        raise GenerationError(
            f"{family}: only {analysis.logical_actions} logical actions, "
            f"need at least {diff.min_actions}"
        )
    if diff.max_actions is not None and analysis.logical_actions > diff.max_actions:
        raise GenerationError(
            f"{family}: {analysis.logical_actions} logical actions exceed "
            f"{diff.max_actions}"
        )
    masks = _count_masks(rows)
    if masks < 1:
        raise GenerationError(f"{family}: generated map has no masks")
    if family in ("fish", "chicken", "cascade", "duo") and "b" not in "".join(rows) \
            and family != "chicken":
        # fish/cascade/duo use an H-bomb; chicken uses a V-bomb checked below.
        raise GenerationError(f"{family}: missing bomb")
    if family == "chicken" and "p" not in "".join(rows):
        raise GenerationError("chicken: missing V-bomb")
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
# Study: unique one-move miniature
# ---------------------------------------------------------------------------
def _build_study(rng: random.Random, title: str | None, difficulty: str,
                 diff: Difficulty, seed: int, attempts: int) -> GeneratedLevel:
    grid = [["#"] * W for _ in range(H)]
    bx = rng.randint(8, 22)
    by = rng.randint(8, 22)
    dx, dy = rng.choice(_DIRS)
    gx, gy = bx + dx, by + dy

    grid[by][bx] = "B"
    grid[gy][gx] = "G"
    px, py = -dy, dx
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
    for k in (1, 2):
        for side in (-1, 1):
            cx = gx + dx * k + px * side * 2
            cy = gy + dy * k + py * side * 2
            if 1 <= cx < W - 1 and 1 <= cy < H - 1 and grid[cy][cx] == "#" and rng.random() < 0.5:
                grid[cy][cx] = "!"
    grid[2][2] = "A"

    rows = tuple("".join(r) for r in grid)
    res = solve(rows)
    ok = (
        res.solved and res.min_moves == 1 and len(res.instant_wins) == 1
        and res.solution == (res.instant_wins[0],)
        and _count_masks(rows) == 0
    )
    if not ok:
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
# Family: doll stopper (push the doll sideways into a niche)
# ---------------------------------------------------------------------------
def _make_doll_layout(rng: random.Random, with_field: bool) -> _Layout:
    lay = _Layout()
    niche_len = rng.randint(4, 5)
    loop_d = rng.randint(2, 3)
    x0 = 0
    doll_x = rng.randint(3, 4)
    corridor_w = rng.randint(11, 14)  # local x0 .. x1
    x1 = x0 + corridor_w - 1
    corr_y = niche_len  # niche occupies rows 0..corr_y-1, corridor at corr_y
    start_x = x0 + 1

    lay.floor_rect(x0, corr_y, x1, corr_y)             # main corridor
    lay.floor_rect(doll_x, corr_y - niche_len, doll_x, corr_y - 1)  # upper niche
    # Lower loop: down from the start column, across, then up below the doll.
    lay.floor_rect(start_x, corr_y + 1, start_x, corr_y + loop_d)
    lay.floor_rect(start_x, corr_y + loop_d, doll_x, corr_y + loop_d)
    if loop_d >= 2:
        lay.floor_rect(doll_x, corr_y + 1, doll_x, corr_y + loop_d - 1)

    lay.put(start_x, corr_y, "B")
    lay.put(doll_x, corr_y, "d")
    lay.put(x1, corr_y, "G")

    interior = list(range(doll_x + 2, x1))
    rng.shuffle(interior)
    mask_count = rng.randint(1, min(2, len(interior)))
    mask_xs = sorted(interior[:mask_count])
    for mx in mask_xs:
        lay.put(mx, corr_y, "m")
    if with_field:
        free = [x for x in range(x0 + 2, x1) if x not in mask_xs and x != doll_x]
        if free:
            fld = rng.choice(free)
            lay.put(fld, corr_y, "g")
    return lay


def _build_doll(rng: random.Random, difficulty: str, diff: Difficulty,
                title: str | None, seed: int, attempts: int,
                with_field: bool) -> GeneratedLevel:
    lay = _make_doll_layout(rng, with_field)
    rows = lay.render(rng, flip_x=rng.choice([False, True]),
                      flip_y=rng.choice([False, True]), reserve_a=True)
    required = ("push:d", "mask", "exit")
    if with_field:
        required += ("field",)
    return _finish(
        rows, family="doll", difficulty=difficulty, diff=diff, title=title,
        seed=seed, attempts=attempts, required_actions=required,
    )


# ---------------------------------------------------------------------------
# Family: fish + H-bomb vault
# ---------------------------------------------------------------------------
def _add_fish_vault(lay: _Layout, rng: random.Random, ledge_x: int, fish_x: int,
                    platform_x0: int, platform_y: int, *, with_field: bool,
                    with_exit: bool = True) -> None:
    """Carve platform, shaft, bomb, vault and masks on an existing layout."""
    bomb_y = platform_y + rng.randint(4, 5)
    vault_w = rng.randint(3, 4)
    lay.floor_rect(platform_x0, platform_y, ledge_x, platform_y)  # platform
    lay.floor_rect(ledge_x, platform_y + 1, ledge_x, bomb_y - 1)  # empty shaft
    vx0 = ledge_x + 2
    vx1 = ledge_x + 1 + vault_w
    lay.floor_rect(vx0, bomb_y - 2, vx1, bomb_y + 2)             # sealed vault
    lay.put(ledge_x, bomb_y, "b")
    if with_exit:
        lay.put(vx1, bomb_y, "G")
    mids = list(range(vx0 + 1, vx1))
    rng.shuffle(mids)
    mask_count = rng.randint(1, len(mids))
    for mx in sorted(mids[:mask_count]):
        lay.put(mx, bomb_y, "m")
    if with_field:
        candidates = [
            x for x in range(platform_x0 + 2, ledge_x)
            if x != fish_x and lay.cells.get((x, platform_y)) == "."
        ]
        # Prefer a field on the fish's push path, otherwise before the fish.
        after = [x for x in candidates if x > fish_x]
        if after:
            lay.put(rng.choice(after), platform_y, "g")
        elif candidates:
            lay.put(rng.choice(candidates), platform_y, "g")


def _make_fish_layout(rng: random.Random, with_field: bool,
                      with_exit: bool = True) -> _Layout:
    lay = _Layout()
    ledge_x = rng.randint(9, 11)
    fish_x = ledge_x - rng.randint(4, 6)
    if fish_x < 3:
        fish_x = 3
        ledge_x = max(ledge_x, fish_x + 4)
    _add_fish_vault(lay, rng, ledge_x, fish_x, 0, 0,
                    with_field=with_field, with_exit=with_exit)
    lay.put(1, 0, "B")
    lay.put(fish_x, 0, "s")
    return lay


def _build_fish(rng: random.Random, difficulty: str, diff: Difficulty,
                title: str | None, seed: int, attempts: int,
                with_field: bool) -> GeneratedLevel:
    lay = _make_fish_layout(rng, with_field)
    rows = lay.render(rng, flip_x=rng.choice([False, True]), flip_y=False, reserve_a=True)
    required = ("push:s", "blast", "mask", "exit")
    if with_field:
        required += ("field",)
    return _finish(
        rows, family="fish", difficulty=difficulty, diff=diff, title=title,
        seed=seed, attempts=attempts, required_actions=required,
    )


# ---------------------------------------------------------------------------
# Family: chicken + V-bomb vault
# ---------------------------------------------------------------------------
def _make_chicken_layout(rng: random.Random, with_field: bool) -> _Layout:
    lay = _Layout()
    bomb_x = 2
    run_len = rng.randint(4, 6)
    chicken_x = bomb_x + run_len
    start_delta = rng.randint(1, 3)
    start_x = chicken_x - start_delta

    lay.floor_rect(start_x, 0, chicken_x, 0)             # player perch
    lay.floor_rect(bomb_x + 1, 2, chicken_x, 2)          # run corridor
    top = 4
    side = rng.choice((1, -1))
    lay.floor_rect(bomb_x - 2, top, bomb_x + 2, top + 2)  # sealed vault

    lay.put(start_x, 0, "B")
    lay.put(chicken_x, 1, "c")
    lay.put(bomb_x, 2, "p")

    # Masks lie strictly on the path from the entry column to the exit.
    k_positions = [0, 1]
    rng.shuffle(k_positions)
    mask_count = rng.randint(1, 2)
    for k in sorted(k_positions[:mask_count]):
        lay.put(bomb_x + side * k, top + 1, "m")
    lay.put(bomb_x + side * 2, top + 1, "G")

    if with_field:
        candidates = list(range(bomb_x + 1, chicken_x))
        if candidates:
            lay.put(rng.choice(candidates), 2, "g")
    return lay


def _build_chicken(rng: random.Random, difficulty: str, diff: Difficulty,
                   title: str | None, seed: int, attempts: int,
                   with_field: bool) -> GeneratedLevel:
    lay = _make_chicken_layout(rng, with_field)
    rows = lay.render(rng, flip_x=False, flip_y=False, reserve_a=True)
    required = ("push:c", "blast", "mask", "exit")
    if with_field:
        required += ("field",)
    return _finish(
        rows, family="chicken", difficulty=difficulty, diff=diff, title=title,
        seed=seed, attempts=attempts, required_actions=required,
    )


# ---------------------------------------------------------------------------
# Family: duo of shields (B solves the vault, A reaches the exit after swap)
# ---------------------------------------------------------------------------
def _build_duo(rng: random.Random, difficulty: str, diff: Difficulty,
               title: str | None, seed: int, attempts: int,
               with_field: bool) -> GeneratedLevel:
    lay = _make_fish_layout(rng, with_field, with_exit=False)
    minx, miny, _maxx, _maxy = lay.bbox()
    a_row = miny - 3
    a_dist = rng.randint(2, 4)
    a_x0 = 0
    lay.floor_rect(a_x0, a_row, a_x0 + a_dist, a_row)
    lay.put(a_x0, a_row, "A")
    lay.put(a_x0 + a_dist, a_row, "G")
    rows = lay.render(rng, flip_x=rng.choice([False, True]), flip_y=False, reserve_a=False)
    required = ("push:s", "blast", "mask", "swap", "exit")
    if with_field:
        required += ("field",)
    return _finish(
        rows, family="duo", difficulty=difficulty, diff=diff, title=title,
        seed=seed, attempts=attempts, required_actions=required,
        require_swap=True,
    )


# ---------------------------------------------------------------------------
# Family: cascade (doll gate + fish/bomb vault + optional field)
# ---------------------------------------------------------------------------
def _make_cascade_layout(rng: random.Random, with_field: bool) -> _Layout:
    lay = _Layout()
    doll_x = rng.randint(2, 4)
    niche_len = rng.randint(3, 5)
    loop_d = rng.randint(2, 4)
    fish_x = doll_x + rng.randint(2, 4)
    ledge_x = fish_x + rng.randint(4, 6)
    corr_y = 0

    lay.floor_rect(0, corr_y, ledge_x, corr_y)  # corridor + fish platform
    # Niche above the doll, loop below around the doll.
    lay.floor_rect(doll_x, corr_y - niche_len, doll_x, corr_y - 1)
    lay.floor_rect(0, corr_y + 1, 0, corr_y + loop_d)
    lay.floor_rect(0, corr_y + loop_d, doll_x, corr_y + loop_d)
    if loop_d >= 2:
        lay.floor_rect(doll_x, corr_y + 1, doll_x, corr_y + loop_d - 1)

    _add_fish_vault(lay, rng, ledge_x, fish_x, 0, corr_y, with_field=with_field)
    lay.put(0, corr_y, "B")
    lay.put(doll_x, corr_y, "d")
    lay.put(fish_x, corr_y, "s")
    return lay


def _build_cascade(rng: random.Random, difficulty: str, diff: Difficulty,
                   title: str | None, seed: int, attempts: int,
                   with_field: bool) -> GeneratedLevel:
    lay = _make_cascade_layout(rng, with_field)
    rows = lay.render(rng, flip_x=rng.choice([False, True]), flip_y=False, reserve_a=True)
    required = ("push:d", "push:s", "blast", "mask", "exit")
    if with_field:
        required += ("field",)
    return _finish(
        rows, family="cascade", difficulty=difficulty, diff=diff, title=title,
        seed=seed, attempts=attempts, required_actions=required,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _generate_concrete(difficulty: str, seed: int, title: str | None) -> GeneratedLevel:
    rng = random.Random(seed)
    diff = DIFFICULTIES[difficulty]
    last_error: Exception | None = None
    for attempt in range(1, 41):
        try:
            if difficulty == "study":
                return _build_study(rng, title, difficulty, diff, seed, attempt)
            if difficulty == "easy":
                return _build_doll(rng, difficulty, diff, title, seed, attempt,
                                   with_field=rng.random() < 0.45)
            if difficulty == "medium":
                if rng.random() < 0.5:
                    return _build_fish(rng, difficulty, diff, title, seed, attempt,
                                       with_field=rng.random() < 0.5)
                return _build_chicken(rng, difficulty, diff, title, seed, attempt,
                                      with_field=rng.random() < 0.5)
            if difficulty == "hard":
                if rng.random() < 0.5:
                    return _build_duo(rng, difficulty, diff, title, seed, attempt,
                                      with_field=rng.random() < 0.45)
                return _build_cascade(rng, difficulty, diff, title, seed, attempt,
                                      with_field=rng.random() < 0.45)
            # expert
            if rng.random() < 0.5:
                return _build_cascade(rng, difficulty, diff, title, seed, attempt,
                                      with_field=True)
            return _build_duo(rng, difficulty, diff, title, seed, attempt,
                              with_field=True)
        except GenerationError as exc:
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
