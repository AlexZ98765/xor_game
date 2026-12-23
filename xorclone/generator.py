"""Generator of compact multi-stage XOR contraptions (pure Python).

The aim is a room like the tricky right-hand chamber of original level 9:
several masks, fish supported by H-fields, stacked masks, chickens that shift
when their supporting mask is removed, fields that block or open passages, and
a long chain of order-dependent moves where a wrong push loses a key object.

Five different room families are generated (a pack cycles through all five,
so five cards in a pack never share the same layout):

* ``stackgate`` — a standalone level-9-style chamber: fish fall onto stacked
  masks, a sink fish stack is built and later lowered by destroying its field,
  chickens shift and are pushed up through a shaft, and a fish-on-field exit
  shaft opens the way out.  Parameters vary mask stacks, upper masks, number of
  chickens, field/doll blockers, support type and left-chamber mask.
* ``doll_to_stack`` — a doll/fish shelf room (the doll must be slid into a
  pocket to bridge a gap; the wrong direction jams it forever) whose bomb opens
  a gate into a stackgate chamber.
* ``chicken_to_stack`` — a staged vertical chicken launcher whose bomb opens a
  gate into a stackgate chamber.  The chicken must be pushed down through a
  blocker row into the launch row; collecting its support mask early is a trap.
* ``doll_to_chicken`` — the doll/fish room opens a gate into the chicken room;
  the chicken's blast opens the exit vault.
* ``chicken_to_doll`` — the chicken room opens a gate into the doll/fish room
  with the exit vault.

Every candidate is checked by the exact BFS solver.  Along the entire optimal
solution each distinct world state is audited: all first world-changing actions
reachable by walking are enumerated, the optimal action is marked winning and
every alternative is tested by BFS.  Alternatives that can still win are forks;
alternatives that cannot win within the branch budget are false leads (traps).
A candidate is accepted only with enough decision states, trap decisions,
traps, masks, pushes and object kinds.  ``seed`` makes generation deterministic.
World rules are validated with ``validate_rows(..., check_gravity=True)`` and the
``mixed`` pack still interleaves one-move studies with generated arenas.
"""
from __future__ import annotations

import random
import secrets
from collections import Counter, deque
from dataclasses import dataclass
from typing import Iterable

from .engine import (
    CHICKEN,
    DOLL,
    DOWN,
    FISH,
    H,
    H_BOMB,
    ICON_TO_CHAR,
    LEFT,
    RIGHT,
    SPACE,
    STATUS_PLAYING,
    STATUS_WON,
    UP,
    V_BOMB,
    W,
    GameState,
)
from .levelkit import validate_rows
from .maps import Level
from .solver import ACTION_ARROWS, DIRECTION_ACTIONS, SWAP, solve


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
        "easy", "Лёгкая · каскад и развилки", "8+", 15, 105, 8, 18,
        "Компактная арена-контрапция в духе сложных комнат оригинала: несколько "
        "масок, рыбы на H-полях, стопки масок, курицы, сдвигающиеся после снятия "
        "опоры, и тупиковые неверные толчки. Даже лёгкая карта требует нескольких "
        "этапов и содержит подтверждённые ложные ветки.",
    ),
    "medium": Difficulty(
        "medium", "Средняя · порядок и ловушки", "9+", 18, 115, 9, 20,
        "Более длинная цепочка превращений: стопка рыб и масок, обязательная "
        "перестановка куклы или дополнительная маска за левым щитом-рыбой. "
        "Поиск подтверждает не менее девяти развилок и пятнадцати ложных веток.",
    ),
    "hard": Difficulty(
        "hard", "Сложная · многозвенные контрапции", "10+", 20, 125, 10, 22,
        "Многоходовая комната или связка из двух залов: несколько типов опор, "
        "повторные толчки, стопки объектов и не менее восемнадцати тупиковых "
        "веток. Неправильный первый шаг часто уничтожает единственный нужный "
        "объект или навсегда запирает его в тупике.",
    ),
    "expert": Difficulty(
        "expert", "Эксперт · двухзальные каскады", "11+", 22, 135, 11, 24,
        "Самые насыщенные контрапции: либо расширенная одиночная комната с "
        "несколькими масками-стопками, куклой и V-полем, либо два зала, где "
        "первый механизм открывает проход ко второму. Не менее двадцати двух "
        "ложных веток, трёх масок и комбинации из куклы, взрывов и полей.",
    ),
    "mixed": Difficulty(
        "mixed", "Смешанный набор · этюды и арены", "микс", 1, 135, 1, 24,
        "В наборе чередуются этюды в один ход и арены всех уровней сложности; "
        "пять арен в наборе всегда относятся к разным семействам комнат.",
    ),
}
DIFFICULTY_ORDER: tuple[str, ...] = ("study", "easy", "medium", "hard", "expert", "mixed")
MULTI_KEYS: tuple[str, ...] = ("easy", "medium", "hard", "expert")
MOTIFS: tuple[str, ...] = (
    "stackgate", "doll_to_stack", "chicken_to_stack",
    "doll_to_chicken", "chicken_to_doll",
)
MOTIF_TITLES: dict[str, str] = {
    "study": "Этюд",
    "stackgate": "Каскад масок",
    "doll_to_stack": "Кукла → каскад масок",
    "chicken_to_stack": "Курица → каскад масок",
    "doll_to_chicken": "Кукла → курица",
    "chicken_to_doll": "Курица → кукла",
}

_OBJECT_ICONS = frozenset({FISH, CHICKEN, H_BOMB, V_BOMB, DOLL})
_OBJECT_CHARS = ("s", "c", "b", "p", "d")
_PUSHABLE_ICONS = frozenset({FISH, CHICKEN, H_BOMB, V_BOMB, DOLL})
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
    "arena": "Арена",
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

# Branch-audit limits for finalists.  An alternative is called a trap when it
# is not solved within ``branch_cap`` expanded states / the depth limit.
_BRANCH_CAP_DEFAULT = 3500
_BRANCH_SOLVE_DEPTH = 200
_BRANCH_WALK_CAP = 600
_BRANCH_EVENT_CAP = 60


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
class BranchAnalysis:
    """Decision/trap audit along the optimal solution."""

    decisions: int
    fork_decisions: int
    trap_decisions: int
    alternatives: int
    winnable_branches: int
    trap_branches: int
    max_events: int
    trap_kinds: tuple[str, ...]


@dataclass(frozen=True)
class ObjectPushAnalysis:
    """Direct pushes tracked per concrete object over the optimal trace."""

    direct_pushes: int
    max_one_object: int
    objects_pushed_multiple: int
    direction_changes: int
    distinct_objects: int
    pushes_by_kind: tuple[tuple[str, int], ...]

    @property
    def distinct_kinds(self) -> int:
        return len(self.pushes_by_kind)

    @property
    def doll_pushes(self) -> int:
        return dict(self.pushes_by_kind).get("d", 0)


@dataclass(frozen=True)
class GeneratedLevel:
    """A generated arena together with the solver's verdict and quality metrics."""

    level: Level
    difficulty: str
    family: str
    min_moves: int
    solution: tuple[int, ...]
    instant_wins: tuple[int, ...]
    masks: int
    seed: int
    motif: str = "stackgate"
    attempts: int = 1
    solver_states: int = 0
    logical_actions: int = 0
    action_trace: tuple[str, ...] = ()
    traps: int = 0
    trap_decisions: int = 0
    decisions: int = 0
    object_kinds: int = 0
    first_events: int = 0
    pushes: int = 0
    max_object_pushes: int = 0
    doll_pushes: int = 0
    winnable_branches: int = 0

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

    @property
    def motif_title(self) -> str:
        return MOTIF_TITLES.get(self.motif, self.motif)

    def summary(self) -> str:
        return (
            f"{self.title} · {self.motif_title} · минимум {self.min_moves} ход(ов) · "
            f"действий: {self.logical_actions} · развилок: {self.decisions} · "
            f"ложных веток: {self.traps} · толчков: {self.pushes} "
            f"(макс. серия {self.max_object_pushes}) · типов: {self.object_kinds} · "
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
# Object-level push tracking
# ---------------------------------------------------------------------------
def analyze_object_pushes(rows: Iterable[str], solution: Iterable[int]) -> ObjectPushAnalysis:
    """Track direct pushes per concrete object along ``solution``.

    This distinguishes ``push fish right, then later push the same fish left``
    from pushing two different fish once.  Doll slides are a single push.
    """
    st = GameState(rows)
    pos_to_obj: dict[tuple[int, int], tuple[str, int]] = {}
    next_id = 0
    for y in range(H):
        for x in range(W):
            ch = ICON_TO_CHAR[st.grid[y * W + x]]
            if ch in _OBJECT_CHARS:
                pos_to_obj[(x, y)] = (ch, next_id)
                next_id += 1
    push_counts: Counter[int] = Counter()
    push_dirs: dict[int, set[int]] = {}
    pushes_by_kind: Counter[str] = Counter()
    for act in solution:
        mover = st.cur
        if act == SWAP:
            st.swap()
            continue
        st.do_move(act)
        new_pos = st.player_pos(mover)
        pushed_this: set[int] = set()
        for ev in st.events:
            if ev[0] == "move" and ev[1] in _PUSHABLE_ICONS:
                icon, fx, fy, tx, ty = ev[1], ev[2], ev[3], ev[4], ev[5]
                ch = ICON_TO_CHAR[icon]
                rec = pos_to_obj.pop((fx, fy), None)
                if rec is None:
                    rec = (ch, next_id)
                    next_id += 1
                ch = rec[0]
                oid = rec[1]
                pos_to_obj[(tx, ty)] = rec
                if new_pos is not None and (fx, fy) == tuple(new_pos) and oid not in pushed_this:
                    pushed_this.add(oid)
                    push_counts[oid] += 1
                    pushes_by_kind[ch] += 1
                    if tx != fx:
                        direction = RIGHT if tx > fx else LEFT
                    else:
                        direction = DOWN if ty > fy else UP
                    push_dirs.setdefault(oid, set()).add(direction)
            elif ev[0] == "explode":
                for cx, cy, _old in ev[4]:
                    pos_to_obj.pop((cx, cy), None)
    max_same = max(push_counts.values(), default=0)
    multi = sum(1 for c in push_counts.values() if c >= 2)
    dir_changes = sum(1 for d in push_dirs.values() if len(d) >= 2)
    return ObjectPushAnalysis(
        direct_pushes=sum(push_counts.values()),
        max_one_object=max_same,
        objects_pushed_multiple=multi,
        direction_changes=dir_changes,
        distinct_objects=len(push_counts),
        pushes_by_kind=tuple(sorted(pushes_by_kind.items())),
    )


# ---------------------------------------------------------------------------
# World-state walking closure and branching audit
# ---------------------------------------------------------------------------
def _world_key_of(st: GameState):
    """Canonical world state ignoring shield positions and active shield."""
    grid = bytearray(st.grid)
    for p in (0, 1):
        pos = st.player_pos(p)
        if pos is not None:
            grid[pos[1] * W + pos[0]] = SPACE
    return bytes(grid), st.masks_collected, bool(st.alive[0]), bool(st.alive[1])


def _state_key_of(st: GameState) -> bytes:
    return bytes(st.grid) + bytes((
        st.cur,
        min(255, st.masks_collected),
        1 if st.alive[0] else 0,
        1 if st.alive[1] else 0,
    ))


def _event_tags(events) -> set[str]:
    tags: set[str] = set()
    for ev in events:
        kind = ev[0] if ev else ""
        if kind == "move":
            if ICON_TO_CHAR.get(ev[1]) in _OBJECT_CHARS:
                tags.add("object")
        elif kind == "explode":
            tags.add("explode")
        elif kind == "field_destroyed":
            tags.add("field")
        elif kind == "collect" and len(ev) > 1 and ev[1] == "mask":
            tags.add("mask")
        elif kind == "death":
            tags.add("death")
    return tags


def _first_events_from_state(st: GameState, *, walk_cap: int, event_cap: int):
    """All first world-changing transitions reachable by walking/swapping.

    Walking (and swapping shields) does not touch masks, fields, objects or
    walls.  From every state in that walking closure we try all directional
    moves; a move that changes the world is recorded as one plausible first
    action, a move that does not is queued for further walking.
    """
    start_world = _world_key_of(st)
    seen = {_state_key_of(st)}
    queue: deque[GameState] = deque([st])
    events: dict[bytes, tuple[GameState, set[str], str]] = {}
    while queue:
        cur = queue.popleft()
        world = _world_key_of(cur)
        if cur.alive[1 - cur.cur]:
            nxt = cur.clone(light=True)
            if nxt.swap():
                key = _state_key_of(nxt)
                if key not in seen:
                    seen.add(key)
                    if len(seen) > walk_cap:
                        return None
                    queue.append(nxt)
        for direction in DIRECTION_ACTIONS:
            nxt = cur.clone(light=True)
            nxt.do_move(direction)
            if nxt.status not in (STATUS_PLAYING, STATUS_WON, "dead"):
                continue
            nxt_world = _world_key_of(nxt)
            if nxt_world == world:
                if nxt.status == STATUS_PLAYING:
                    key = _state_key_of(nxt)
                    if key not in seen:
                        seen.add(key)
                        if len(seen) > walk_cap:
                            return None
                        queue.append(nxt)
                continue
            key = _state_key_of(nxt)
            if key not in events:
                events[key] = (nxt, _event_tags(nxt.events), nxt.status)
                if len(events) > event_cap:
                    return None
    return events


def _next_solution_world_key(st: GameState, solution: tuple[int, ...], start: int):
    probe = st.clone(light=True)
    for action in solution[start:]:
        before = _world_key_of(probe)
        nxt = probe.clone(light=True)
        if action == SWAP:
            nxt.swap()
        else:
            nxt.do_move(action)
        if _world_key_of(nxt) != before:
            return _state_key_of(nxt)
        probe = nxt
    return None


def analyze_first_events(rows: Iterable[str], *, walk_cap: int = 500, event_cap: int = 60,
                         solve_cap: int = 3000, solve_depth: int = 110,
                         check_win: bool = True, solution=None) -> dict | None:
    """Classify plausible first world-changing actions from the start state."""
    st = GameState(rows)
    solution_good_key = None
    if solution:
        probe = st.clone(light=True)
        for act in solution:
            before = _world_key_of(probe)
            nxt = probe.clone(light=True)
            if act == SWAP:
                nxt.swap()
            else:
                nxt.do_move(act)
            if _world_key_of(nxt) != before:
                solution_good_key = _state_key_of(nxt)
                break
            probe = nxt
    events = _first_events_from_state(st, walk_cap=walk_cap, event_cap=event_cap)
    if events is None:
        return None
    if not events:
        return {"events": 0, "good": 0, "bad": 0, "object_events": 0,
                "object_good": 0, "object_bad": 0, "kinds": set()}
    object_events = object_good = bad = 0
    kinds: set[str] = set()
    for key, (nxt, tags, status) in events.items():
        is_obj = bool(tags & {"object", "explode", "field"})
        kinds |= tags
        winnable = False
        if status == STATUS_WON:
            winnable = True
        elif check_win:
            if solution_good_key is not None and key == solution_good_key:
                winnable = True
            else:
                rr = solve(nxt, max_states=solve_cap, max_depth=solve_depth)
                winnable = rr.solved
        if check_win and not winnable:
            bad += 1
        if is_obj:
            object_events += 1
            if check_win and winnable:
                object_good += 1
    return {
        "events": len(events), "good": len(events) - bad, "bad": bad,
        "object_events": object_events, "object_good": object_good,
        "object_bad": object_events - object_good, "kinds": kinds,
    }


def analyze_branches(rows: Iterable[str], solution: Iterable[int], *,
                     solve_cap: int = _BRANCH_CAP_DEFAULT,
                     solve_depth: int = _BRANCH_SOLVE_DEPTH,
                     walk_cap: int = _BRANCH_WALK_CAP,
                     event_cap: int = _BRANCH_EVENT_CAP,
                     max_macro: int = 40) -> BranchAnalysis | None:
    """Audit decisions and false leads at every macro state of the solution.

    Consecutive walking steps keep the same world state, so each such state is
    audited once.  At each state we enumerate all plausible first world-changing
    actions; the transition chosen by the optimal solution is marked winning by
    construction, every other transition is tested with the exact solver.  A
    transition that cannot win within the branch BFS budget is a confirmed trap.
    """
    st = GameState(rows)
    sol = tuple(solution)
    total = len(sol)
    decisions = fork_decisions = trap_decisions = 0
    alternatives = max_events = 0
    trap_kinds: Counter[str] = Counter()
    trap_seen: set[bytes] = set()
    win_seen: set[bytes] = set()
    cache: dict[bytes, bool] = {}
    last_world = None
    index = 0
    macro_states = 0
    while index < total:
        world = _world_key_of(st)
        if world != last_world:
            last_world = world
            macro_states += 1
            if macro_states > max_macro:
                return None
            events = _first_events_from_state(st, walk_cap=walk_cap, event_cap=event_cap)
            if events is None:
                return None
            max_events = max(max_events, len(events))
            good_key = _next_solution_world_key(st, sol, index)
            if len(events) >= 2:
                decisions += 1
                has_fork = has_trap = False
                for key, (nxt, tags, status) in events.items():
                    if key == good_key:
                        continue
                    alternatives += 1
                    if status == STATUS_WON:
                        win = True
                    elif status != STATUS_PLAYING:
                        win = False
                    elif key in cache:
                        win = cache[key]
                    else:
                        rr = solve(nxt, max_states=solve_cap, max_depth=solve_depth)
                        win = rr.solved
                        cache[key] = win
                    if win:
                        has_fork = True
                        win_seen.add(key)
                    else:
                        has_trap = True
                        trap_seen.add(key)
                        trap_kinds.update(tags or {"unknown"})
                if has_fork:
                    fork_decisions += 1
                if has_trap:
                    trap_decisions += 1
        action = sol[index]
        if action == SWAP:
            st.swap()
        else:
            st.do_move(action)
        index += 1
    return BranchAnalysis(
        decisions=decisions,
        fork_decisions=fork_decisions,
        trap_decisions=trap_decisions,
        alternatives=alternatives,
        winnable_branches=len(win_seen),
        trap_branches=len(trap_seen),
        max_events=max_events,
        trap_kinds=tuple(sorted(trap_kinds)),
    )


# ---------------------------------------------------------------------------
# Parameterized branching blueprints
# ---------------------------------------------------------------------------
def _local_grid(width: int, height: int) -> list[list[str]]:
    grid = [["#"] * (width + 2) for _ in range(height + 2)]
    for y in range(1, height + 1):
        for x in range(1, width + 1):
            grid[y][x] = "."
    return grid


def _put_vault(grid: list[list[str]], xb: int, y: int, *, exit_centre: bool = True) -> None:
    """3x3 walled vault immediately left of bomb column ``xb`` at row ``y``."""
    for yy in range(y - 1, y + 2):
        for xx in range(xb - 3, xb):
            grid[yy][xx] = "#"
    if exit_centre:
        grid[y][xb - 2] = "G"


def _pick_start(grid: list[list[str]], candidates: list[tuple[int, int]],
                rng: random.Random) -> tuple[int, int]:
    open_cells = [p for p in candidates if grid[p[1]][p[0]] == "."]
    if not open_cells:
        open_cells = [(x, y) for y, row in enumerate(grid)
                      for x, ch in enumerate(row) if ch == "."]
    return rng.choice(open_cells)


def _embed(local: list[list[str]], ox: int, oy: int,
           start: tuple[int, int]) -> tuple[str, ...]:
    """Place local arena into 32x32 walls; put active shield at ``start``."""
    grid = [["#"] * W for _ in range(H)]
    for ly, row in enumerate(local):
        gy = oy + ly
        if not (0 <= gy < H):
            continue
        for lx, ch in enumerate(row):
            gx = ox + lx
            if 0 <= gx < W:
                grid[gy][gx] = ch
    grid[oy + start[1]][ox + start[0]] = "B"
    # Remote wall niche for the second shield; no interaction with the arena.
    grid[28][28] = "A"
    return tuple("".join(row) for row in grid)


def _place_fields(grid: list[list[str]], cells: list[tuple[int, int]],
                  count: int, rng: random.Random) -> None:
    if count <= 0 or not cells:
        return
    for x, y in rng.sample(cells, min(count, len(cells))):
        grid[y][x] = "g"


def _stackgate_local(rng: random.Random, *, mstack: int = 2,
                     upper_masks: int = 2, upper_mode: str = "both",
                     left_mask: int = 0, left_lock: str = "g",
                     nc: int = 2, blocker: str = "g",
                     entry_left: bool = False, entry_right: bool = False):
    """Build the local level-9-style contraption (1-based interior)."""
    sink_x = 7
    stack_x = sink_x + 1
    ch_start = sink_x + 2
    path_x = sink_x + nc
    width = max(11, path_x + 2)
    corridor_y = 5
    bottom_wall = max(corridor_y + 3, corridor_y + mstack + 1)
    height = bottom_wall - 1
    grid = [["#"] * (width + 2) for _ in range(height + 2)]
    for y in range(1, height + 1):
        for x in range(1, width + 1):
            grid[y][x] = "."

    def wall(x: int, y: int) -> None:
        if 0 <= x < len(grid[0]) and 0 <= y < len(grid):
            grid[y][x] = "#"

    # Exit chamber at the top of the left shaft.
    grid[1][3] = "G"
    for x in range(4, width + 1):
        wall(x, 1)
    grid[1][1] = "."
    grid[1][2] = "."
    # Left chamber and walls separating it from the right mechanism.
    for y in range(2, 5):
        for x in range(4, 7):
            wall(x, y)
    if upper_masks >= 1 and upper_mode in ("both", "above"):
        grid[2][sink_x] = "m"
    grid[3][sink_x] = "s"
    if upper_masks >= 2 or (upper_masks == 1 and upper_mode == "left"):
        grid[3][sink_x - 1] = "m"
    else:
        wall(sink_x - 1, 3)
    wall(sink_x - 2, 3)
    for x in range(4, sink_x - 1):
        wall(x, 4)
    grid[4][sink_x] = "g"
    grid[4][stack_x] = "s"
    for x in range(stack_x + 1, width + 1):
        wall(x, 4)
    wall(1, 5)
    wall(2, 5)
    grid[5][3] = "s"
    wall(4, 5)
    for x in range(path_x + 1, width + 1):
        wall(x, 5)
    grid[5][8] = "g"
    wall(1, 6)
    grid[6][3] = "m" if left_lock == "mask" else "g"
    wall(4, 6)
    wall(6, 6)
    for k in range(mstack):
        yy = corridor_y + 1 + k
        if yy <= height:
            grid[yy][stack_x] = "m"
    for i in range(nc):
        cx = ch_start + i
        if cx <= width:
            grid[6][cx] = "c"
    for x in range(ch_start + nc, width + 1):
        wall(x, 6)
    wall(1, 7)
    wall(6, 7)
    grid[7][sink_x] = "g"
    for x in range(sink_x + 2, path_x):
        grid[7][x] = "."
    if blocker == "doll":
        grid[7][path_x] = "d"
        if path_x + 1 <= width:
            grid[7][path_x + 1] = "."
        for x in range(path_x + 2, width + 1):
            wall(x, 7)
    else:
        grid[7][path_x] = "w" if blocker == "w" else "g"
        for x in range(path_x + 1, width + 1):
            wall(x, 7)
    if mstack < 2:
        grid[7][stack_x] = "."
    if corridor_y + 3 <= height:
        for x in range(1, width + 1):
            if grid[corridor_y + 3][x] == ".":
                wall(x, corridor_y + 3)
        if mstack >= 3:
            grid[corridor_y + 3][stack_x] = "m"
    if left_mask:
        cells = [(1, 2), (2, 2), (1, 3), (2, 3)]
        lx, ly = rng.choice(cells)
        if grid[ly][lx] == ".":
            grid[ly][lx] = "m"
    if entry_left:
        grid[7][0] = "."
        grid[7][1] = "."
    if entry_right:
        for x in range(path_x + 1, width + 1):
            grid[5][x] = "."
        grid[5][width + 1] = "."
    return grid, width, height


def _build_stackgate(rng: random.Random, ox: int, oy: int,
                     stack_kw: dict) -> tuple[str, ...]:
    local, _width, _height = _stackgate_local(rng, **stack_kw)
    start = _pick_start(local, [(5, 5), (6, 5), (7, 5)], rng)
    return _embed(local, ox, oy, start)


def _draw_p1_zone(grid: list[list[str]], bomb_x: int, p1_mid: int,
                  *, extra_mask: bool, trap_doll: bool) -> None:
    """Draw the fish/doll shelf route in the left zone (coords 1-based)."""
    if trap_doll:
        # No mask under the fish: a wall holds it and the used doll ends in a
        # sealed one-cell pocket, so no movable leftovers remain after the blast.
        grid[4][2] = "#"
        grid[4][3] = "#"
        grid[3][3] = "s"
        grid[4][6] = "d"
        grid[5][4] = "#"
        if extra_mask:
            grid[5][3] = "m"
    else:
        grid[4][2] = "#"
        grid[4][3] = "m"
        grid[3][3] = "s"
        grid[4][6] = "d"
        if extra_mask:
            grid[5][3] = "m"
    for x in range(5, 5 + p1_mid):
        grid[8][x] = "#"


def _build_p1_stack(rng: random.Random, ox: int, oy: int, *,
                    p1_mid: int, stack_kw: dict) -> tuple[str, ...]:
    """Doll/fish room opens a gate into a stackgate chamber."""
    stack, stack_w, stack_h = _stackgate_local(rng, entry_left=True, **stack_kw)
    bomb_x = 5 + p1_mid
    barrier = bomb_x + 1
    width = barrier + stack_w + 1
    height = max(12, 3 + stack_h + 1)
    grid = [["#"] * (width + 2) for _ in range(height + 2)]
    for y in range(1, 13):
        for x in range(1, bomb_x + 1):
            grid[y][x] = "."
    _draw_p1_zone(grid, bomb_x, p1_mid, extra_mask=True, trap_doll=True)
    grid[10][bomb_x] = "b"
    grid[11][bomb_x] = "#"
    # Paste the stackgate room so its bottom corridor row 7 sits on row 10.
    for ly, row in enumerate(stack):
        gy = 3 + ly
        if not (0 <= gy < len(grid)):
            continue
        for lx, ch in enumerate(row):
            gx = barrier + lx
            if 0 <= gx < len(grid[0]):
                grid[gy][gx] = ch
    for y in range(1, height + 1):
        grid[y][barrier] = "#"
    start = _pick_start(grid, [(1, 1), (bomb_x, 1)], rng)
    return _embed(grid, ox, oy, start)


def _build_p3_stack(rng: random.Random, ox: int, oy: int, *,
                    p3_pushes: int, p3_gap: int, fields: int, gate_y: int,
                    stack_kw: dict) -> tuple[str, ...]:
    """Staged chicken launcher blasts a gate into a stackgate chamber."""
    stack, stack_w, stack_h = _stackgate_local(rng, entry_right=True, **stack_kw)
    barrier = stack_w + 1
    bomb_x = barrier + 1
    chicken_x = bomb_x + p3_gap
    right_x = chicken_x + 1
    width = right_x
    stack_oy = gate_y - 5
    height = max(12, stack_oy + stack_h + 1, gate_y + 1)
    grid = [["#"] * (width + 2) for _ in range(height + 2)]
    for ly, row in enumerate(stack):
        gy = stack_oy + ly
        if not (0 <= gy < len(grid)):
            continue
        for lx, ch in enumerate(row):
            gx = lx
            if 0 <= gx < len(grid[0]):
                grid[gy][gx] = ch
    for y in range(1, height + 1):
        grid[y][barrier] = "#"
    start_y = gate_y - p3_pushes
    # Compact carved P3 chamber: two vertical columns + launch corridor.
    for yy in range(1, gate_y + 2):
        grid[yy][chicken_x] = "."
        grid[yy][right_x] = "."
    for xx in range(bomb_x + 1, chicken_x + 1):
        grid[gate_y][xx] = "."
        if start_y - 1 >= 1:
            grid[start_y - 1][xx] = "."
    grid[gate_y][bomb_x] = "b"
    grid[gate_y + 1][bomb_x] = "#"
    grid[start_y][chicken_x] = "c"
    grid[start_y][chicken_x - 1] = "m"
    for k in range(1, p3_pushes):
        grid[start_y + k][chicken_x - 1] = "#"
    _place_fields(grid, [(x, gate_y) for x in range(bomb_x + 1, chicken_x)],
                  fields, rng)
    start = _pick_start(grid, [(right_x, 1), (chicken_x, 1)], rng)
    return _embed(grid, ox, oy, start)


def _build_combined_p3p1(rng: random.Random, p1_mid: int, p3_pushes: int,
                         p3_gap: int, gate_y: int, fields: int,
                         ox: int, oy: int) -> tuple[str, ...]:
    """Chicken chamber opens a gate into the fish/doll/exit chamber."""
    bomb_x = 5 + p1_mid
    barrier = bomb_x + 1
    gate_bomb_x = barrier + 1
    chicken_x = gate_bomb_x + p3_gap
    width = chicken_x
    height = max(gate_y + 2, 12)
    grid = _local_grid(width, height)
    for y in range(1, height + 1):
        grid[y][barrier] = "#"
    _draw_p1_zone(grid, bomb_x, p1_mid, extra_mask=True, trap_doll=False)
    _put_vault(grid, bomb_x, 10)
    grid[10][bomb_x] = "b"
    grid[11][bomb_x] = "#"
    start_y = gate_y - p3_pushes
    grid[gate_y][gate_bomb_x] = "b"
    grid[gate_y + 1][gate_bomb_x] = "#"
    grid[start_y][chicken_x] = "c"
    grid[start_y][chicken_x - 1] = "m"
    for k in range(1, p3_pushes):
        grid[start_y + k][chicken_x - 1] = "#"
    _place_fields(grid, [(x, gate_y) for x in range(gate_bomb_x + 1, chicken_x)],
                  fields, rng)
    start = _pick_start(grid, [(width, 1), (barrier + 2, 1)], rng)
    return _embed(grid, ox, oy, start)


def _build_combined_p1p3(rng: random.Random, p1_mid: int, p3_pushes: int,
                         p3_gap: int, fields: int, ox: int, oy: int) -> tuple[str, ...]:
    """Fish/doll chamber opens a gate into the chicken/exit chamber."""
    bomb_x = 5 + p1_mid
    barrier = bomb_x + 1
    exit_bomb_x = barrier + 5
    chicken_x = exit_bomb_x + p3_gap
    width = max(chicken_x, exit_bomb_x + 2)
    height = 12
    launch_y = 10
    grid = _local_grid(width, height)
    for y in range(1, height + 1):
        grid[y][barrier] = "#"
    _draw_p1_zone(grid, bomb_x, p1_mid, extra_mask=True, trap_doll=False)
    grid[10][bomb_x] = "b"
    grid[11][bomb_x] = "#"
    _put_vault(grid, exit_bomb_x, launch_y)
    grid[launch_y][exit_bomb_x] = "b"
    grid[launch_y + 1][exit_bomb_x] = "#"
    start_y = launch_y - p3_pushes
    grid[start_y][chicken_x] = "c"
    grid[start_y][chicken_x - 1] = "m"
    for k in range(1, p3_pushes):
        grid[start_y + k][chicken_x - 1] = "#"
    _place_fields(grid, [(x, launch_y) for x in range(exit_bomb_x + 1, chicken_x)],
                  fields, rng)
    start = _pick_start(grid, [(1, 1), (bomb_x, 1)], rng)
    return _embed(grid, ox, oy, start)


def _stack_params(profile: str, rng: random.Random, *,
                  for_combo: bool = False) -> dict:
    if profile == "easy":
        if for_combo:
            return dict(mstack=1, upper_masks=2, upper_mode="both",
                        left_mask=rng.randint(0, 1),
                        left_lock=rng.choice(("g", "mask")),
                        nc=2, blocker=rng.choice(("g", "w")))
        return dict(mstack=2, upper_masks=2, upper_mode="both",
                    left_mask=rng.randint(0, 1),
                    left_lock=rng.choice(("g", "mask")),
                    nc=2, blocker=rng.choice(("g", "w")))
    if profile == "medium":
        upper = rng.choice((1, 2))
        return dict(mstack=1 if for_combo and rng.random() < 0.45 else 2,
                    upper_masks=upper,
                    upper_mode="left" if upper == 1 else "both",
                    left_mask=rng.randint(0, 1),
                    left_lock=rng.choice(("g", "mask")),
                    nc=2,
                    blocker=rng.choice(("g", "w", "doll")))
    if profile == "hard":
        upper = rng.choice((1, 2))
        return dict(mstack=rng.choice((2, 3)),
                    upper_masks=upper,
                    upper_mode="left" if upper == 1 else "both",
                    left_mask=rng.randint(0, 1),
                    left_lock=rng.choice(("g", "mask")),
                    nc=2 if for_combo else rng.choice((2, 3)),
                    blocker=rng.choice(("w", "doll", "doll")))
    # expert
    return dict(mstack=rng.choice((2, 3)), upper_masks=2, upper_mode="both",
                left_mask=1, left_lock=rng.choice(("g", "mask")),
                nc=2 if for_combo else rng.choice((2, 3)), blocker="doll")


def _p3_stack_params(profile: str, rng: random.Random) -> dict:
    """Lighter stackgate configs for the expensive chicken->stack combo."""
    if profile == "easy":
        return dict(mstack=1, upper_masks=1, upper_mode="left",
                    left_mask=rng.randint(0, 1),
                    left_lock=rng.choice(("g", "mask")), nc=2, blocker="g")
    if profile == "medium":
        upper = rng.choice((1, 2))
        return dict(mstack=1, upper_masks=upper,
                    upper_mode="left" if upper == 1 else "both",
                    left_mask=rng.randint(0, 1),
                    left_lock=rng.choice(("g", "mask")), nc=2,
                    blocker=rng.choice(("g", "w")))
    if profile == "hard":
        return dict(mstack=1, upper_masks=2, upper_mode="both",
                    left_mask=rng.randint(0, 1),
                    left_lock=rng.choice(("g", "mask")), nc=2,
                    blocker=rng.choice(("g", "w")))
    return dict(mstack=1, upper_masks=2, upper_mode="both",
                left_mask=1, left_lock=rng.choice(("g", "mask")),
                nc=2, blocker="w")


def _make_candidate(rng: random.Random, profile: str,
                    family: str) -> tuple[str, ...]:
    ox = rng.randint(0, 3)
    oy = rng.randint(0, 2)
    if family == "stackgate":
        return _build_stackgate(rng, ox, oy, _stack_params(profile, rng))
    if family == "doll_to_stack":
        stack_kw = _stack_params(profile, rng, for_combo=True)
        if profile == "easy":
            p1_mid = 2
        elif profile in ("medium", "hard"):
            p1_mid = 2
        else:
            p1_mid = rng.choice((2, 3))
        return _build_p1_stack(rng, ox, oy, p1_mid=p1_mid, stack_kw=stack_kw)
    if family == "chicken_to_stack":
        stack_kw = _p3_stack_params(profile, rng)
        pushes = 2
        gap = rng.choice((2, 3))
        fields = rng.randint(0, min(2, gap - 1))
        gate_y = rng.choice((6, 7, 8))
        return _build_p3_stack(rng, ox, oy, p3_pushes=pushes, p3_gap=gap,
                               fields=fields, gate_y=gate_y,
                               stack_kw=stack_kw)
    if family == "doll_to_chicken":
        if profile in ("easy", "medium", "hard"):
            p1_mid = 2
            pushes = 1 if profile == "easy" else rng.choice((1, 2))
        else:
            p1_mid = 3
            pushes = 2
        return _build_combined_p1p3(
            rng, p1_mid=p1_mid, p3_pushes=pushes, p3_gap=2,
            fields=1 if profile == "expert" else rng.randint(0, 1),
            ox=ox, oy=oy,
        )
    if family == "chicken_to_doll":
        if profile in ("easy", "medium", "hard"):
            p1_mid = 2
            pushes = 2 if profile == "easy" else rng.choice((1, 2))
        else:
            p1_mid = rng.choice((3, 3))
            pushes = 2
        gap = rng.choice((2, 3))
        fields = (min(2, gap - 1) if profile == "expert"
                  else rng.randint(0, min(2, gap - 1)))
        return _build_combined_p3p1(
            rng, p1_mid=p1_mid, p3_pushes=pushes, p3_gap=gap,
            gate_y=rng.choice((6, 7, 8, 9)),
            fields=fields, ox=ox, oy=oy,
        )
    raise ValueError(f"unknown family: {family}")


# ---------------------------------------------------------------------------
# Candidate verification & search
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class _ProfileRule:
    max_states: int
    max_depth: int
    branch_cap: int
    pushes_min: int
    max_one_min: int
    masks_min: int
    kinds_min: int
    features_min: int
    decisions_min: int
    trap_decisions_min: int
    traps_min: int


_PROFILE_RULES: dict[str, _ProfileRule] = {
    "easy": _ProfileRule(
        max_states=260000, max_depth=200, branch_cap=3500,
        pushes_min=2, max_one_min=2, masks_min=3, kinds_min=2,
        features_min=0, decisions_min=8, trap_decisions_min=6, traps_min=12,
    ),
    "medium": _ProfileRule(
        max_states=280000, max_depth=210, branch_cap=3500,
        pushes_min=2, max_one_min=2, masks_min=3, kinds_min=2,
        features_min=0, decisions_min=9, trap_decisions_min=7, traps_min=15,
    ),
    "hard": _ProfileRule(
        max_states=300000, max_depth=220, branch_cap=3500,
        pushes_min=3, max_one_min=2, masks_min=3, kinds_min=2,
        features_min=1, decisions_min=10, trap_decisions_min=8, traps_min=18,
    ),
    "expert": _ProfileRule(
        max_states=320000, max_depth=230, branch_cap=3500,
        pushes_min=3, max_one_min=2, masks_min=3, kinds_min=2,
        features_min=2, decisions_min=11, trap_decisions_min=7, traps_min=22,
    ),
}


def _meets_cheap(profile: str, pushes: ObjectPushAnalysis, kinds: set[str],
                 masks: int, blasts: int, fields: int) -> bool:
    rule = _PROFILE_RULES[profile]
    features = (int(pushes.doll_pushes > 0) + int(blasts > 0)
                + int(fields > 0))
    return (
        pushes.direct_pushes >= rule.pushes_min
        and pushes.max_one_object >= rule.max_one_min
        and len(kinds) >= rule.kinds_min
        and masks >= rule.masks_min
        and features >= rule.features_min
    )


def _meets_branches(profile: str, branch: BranchAnalysis) -> bool:
    rule = _PROFILE_RULES[profile]
    return (
        branch.decisions >= rule.decisions_min
        and branch.trap_decisions >= rule.trap_decisions_min
        and branch.trap_branches >= rule.traps_min
    )


def _evaluate_candidate(rows: tuple[str, ...], profile: str, diff: Difficulty):
    if not validate_rows(rows, check_gravity=True).ok:
        return None
    rule = _PROFILE_RULES[profile]
    res = solve(rows, max_states=rule.max_states, max_depth=rule.max_depth)
    if not res.solved or res.min_moves is None or res.instant_wins:
        return None
    if not (diff.lo <= res.min_moves <= diff.hi):
        return None
    analysis = analyze_solution(rows, res.solution)
    if not (diff.min_actions <= analysis.logical_actions):
        return None
    if diff.max_actions is not None and analysis.logical_actions > diff.max_actions:
        return None
    pushes = analyze_object_pushes(rows, res.solution)
    kinds = {t.split(":")[1] for t in analysis.actions
             if t.startswith(("push:", "fall:", "run:"))}
    blasts = sum(1 for t in analysis.actions if t == "blast")
    fields = sum(1 for t in analysis.actions if t == "field")
    masks = sum(row.count("m") for row in rows)
    if not _meets_cheap(profile, pushes, kinds, masks, blasts, fields):
        return None
    initial = analyze_first_events(rows, check_win=False, walk_cap=500, event_cap=60)
    if initial is None:
        return None
    branch = analyze_branches(
        rows, res.solution, solve_cap=rule.branch_cap,
        solve_depth=_BRANCH_SOLVE_DEPTH,
        walk_cap=_BRANCH_WALK_CAP, event_cap=_BRANCH_EVENT_CAP,
    )
    if branch is None or not _meets_branches(profile, branch):
        return None
    return {
        "rows": rows, "res": res, "analysis": analysis, "pushes": pushes,
        "kinds": kinds, "masks": masks, "blasts": blasts, "fields": fields,
        "branch": branch, "first_events": initial["object_events"],
    }


def _package(rec: dict, *, profile: str, family: str, seed: int,
             attempt: int, title: str | None) -> GeneratedLevel:
    rows = rec["rows"]
    res = rec["res"]
    analysis = rec["analysis"]
    pushes = rec["pushes"]
    branch = rec["branch"]
    if title is None:
        title = (f"Арена: {random.Random(seed ^ 0x9E3779B9).choice(_ADJECTIVES)} "
                 f"{random.Random(seed ^ 0x51ED270B).choice(_NOUNS)}")
    return GeneratedLevel(
        level=Level(number=1, title=title, rows=rows),
        difficulty=profile,
        family="arena",
        min_moves=res.min_moves,
        solution=res.solution,
        instant_wins=res.instant_wins,
        masks=rec["masks"],
        seed=seed,
        motif=family,
        attempts=attempt,
        solver_states=res.states,
        logical_actions=analysis.logical_actions,
        action_trace=analysis.actions,
        traps=branch.trap_branches,
        trap_decisions=branch.trap_decisions,
        decisions=branch.decisions,
        object_kinds=len(rec["kinds"]),
        first_events=rec["first_events"],
        pushes=pushes.direct_pushes,
        max_object_pushes=pushes.max_one_object,
        doll_pushes=pushes.doll_pushes,
        winnable_branches=branch.winnable_branches,
    )


def _search_arena(rng: random.Random, profile: str, diff: Difficulty,
                  seed: int, title: str | None, family: str) -> GeneratedLevel | None:
    """Try randomized instances of ``family`` until one passes all audits."""
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        rows = _make_candidate(rng, profile, family)
        rec = _evaluate_candidate(rows, profile, diff)
        if rec is not None:
            return _package(rec, profile=profile, family=family, seed=seed,
                            attempt=attempt, title=title)
    return None

# ---------------------------------------------------------------------------
# Study: unique one-move miniature
# ---------------------------------------------------------------------------
def _blank() -> list[list[str]]:
    return [["#"] * W for _ in range(H)]


def _rows_of(grid: list[list[str]]) -> tuple[str, ...]:
    return tuple("".join(row) for row in grid)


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
    rows = _rows_of(grid)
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
        motif="study",
        attempts=attempts,
        solver_states=res.states,
        logical_actions=analysis.logical_actions,
        action_trace=analysis.actions,
    )


# ---------------------------------------------------------------------------
# Difficulty -> search
# ---------------------------------------------------------------------------
def _generate_concrete(difficulty: str, seed: int, title: str | None,
                       family: str | None = None) -> GeneratedLevel:
    diff = DIFFICULTIES[difficulty]
    rng = random.Random((seed * 0x9E3779B1 + 0x85EBCA6B) & 0xFFFFFFFF)
    if difficulty == "study":
        return _build_study(rng, difficulty, diff, title, seed, 1)
    if family is None:
        family = rng.choice(MOTIFS)
    result = _search_arena(rng, difficulty, diff, seed, title, family)
    if result is None:
        raise GenerationError(
            f"не удалось сгенерировать карту ({difficulty}, {family}): "
            "поиск исчерпал попытки, не найдя контрапцию с нужными развилками и ложными ветками"
        )
    return result


def generate_level(difficulty: str | int = "medium", seed: int | None = None,
                   title: str | None = None) -> GeneratedLevel:
    """Generate one verified compact branching puzzle for the given difficulty."""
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
    if key == "study":
        return _generate_concrete(key, seed, title)
    pick = random.Random(seed ^ 0xA5A5A5A5).choice(MOTIFS)
    return _generate_concrete(key, seed, title, pick)


def generate_pack(count: int = 5, difficulty: str | int = "mixed",
                  seed: int | None = None) -> list[GeneratedLevel]:
    """Generate ``count`` verified maps as a reusable custom pack.

    Arena cards draw from a shuffled queue of all five room families, so a
    five-card pack always contains five structurally different contraptions.
    """
    count = max(1, min(30, int(count)))
    key = normalize_difficulty(difficulty)
    if seed is None:
        seed = secrets.randbits(32)
    seed = int(seed) & 0xFFFFFFFF
    master = random.Random(seed)
    out: list[GeneratedLevel] = []
    multi_index = 0
    motif_queue: list[str] = []
    last_motif: str | None = None
    for index in range(count):
        child_seed = master.getrandbits(32)
        if key == "mixed":
            if index % 3 == 0:
                out.append(_generate_concrete("study", child_seed, None))
                continue
            order = ("easy", "medium", "hard", "expert")
            sub = order[(multi_index // 2) % len(order)]
            multi_index += 1
        else:
            sub = key
        if not motif_queue:
            motif_queue = list(MOTIFS)
            master.shuffle(motif_queue)
        if len(motif_queue) > 1 and motif_queue[0] == last_motif:
            motif_queue[0], motif_queue[-1] = motif_queue[-1], motif_queue[0]
        family = motif_queue.pop(0)
        last_motif = family
        out.append(_generate_concrete(sub, child_seed, None, family))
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
    "BranchAnalysis",
    "DIFFICULTIES",
    "DIFFICULTY_ORDER",
    "FAMILY_TITLES",
    "GeneratedLevel",
    "GenerationError",
    "MOTIFS",
    "MOTIF_TITLES",
    "MULTI_KEYS",
    "ObjectPushAnalysis",
    "analyze_branches",
    "analyze_first_events",
    "analyze_object_pushes",
    "analyze_solution",
    "describe_difficulty",
    "generate_level",
    "generate_pack",
    "levels_of",
    "normalize_difficulty",
]
