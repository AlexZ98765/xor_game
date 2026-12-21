"""Breadth-first solver for XOR maps.

The solver drives the real rules engine (:class:`xorclone.engine.GameState`),
so its answers are exact: it finds the minimum number of moves needed to win
and a move sequence that achieves it.  It is used by the map generator to
verify every generated puzzle and by the editor to show a hint about the
shortest solution.

No Qt imports live here — the solver is pure Python and easy to test.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Iterable

from .engine import (
    ACTIONS,
    DOLL,
    DOWN,
    EXIT,
    H_FIELD,
    HORIZ,
    LEFT,
    RIGHT,
    SPACE,
    STATUS_PLAYING,
    STATUS_WON,
    UP,
    VERT,
    V_FIELD,
    WALL,
    GameState,
)

# Pseudo-action "swap shields".  Real directions are the engine bit flags
# LEFT=1, RIGHT=2, UP=4, DOWN=8, so 0 never collides with them.
SWAP = 0

# Search order also defines the preferred solution when several shortest
# solutions exist: straight moves first, swap only when it helps.
SEARCH_ACTIONS: tuple[int, ...] = (RIGHT, DOWN, LEFT, UP, SWAP)

ACTION_ARROWS = {
    LEFT: "←",
    RIGHT: "→",
    UP: "↑",
    DOWN: "↓",
    SWAP: "⇄",
}
ACTION_LETTERS = {
    LEFT: "L",
    RIGHT: "R",
    UP: "U",
    DOWN: "D",
    SWAP: "S",
}
LETTER_TO_ACTION = {v: k for k, v in ACTION_LETTERS.items()}
DIRECTION_ACTIONS = (RIGHT, DOWN, LEFT, UP)


@dataclass(frozen=True)
class SolveResult:
    """Result of :func:`solve`."""

    solved: bool
    min_moves: int | None
    solution: tuple[int, ...]
    instant_wins: tuple[int, ...]
    states: int
    exhausted: bool = False

    def solution_text(self, arrows: bool = True) -> str:
        table = ACTION_ARROWS if arrows else ACTION_LETTERS
        return " ".join(table[a] for a in self.solution)


def _state_key(st: GameState) -> bytes:
    # masks_collected and the active shield are the only non-grid bits that
    # influence future moves.  have_map/wall_vis/moves_remaining are either
    # cosmetic or bounded by the 2000-move limit far above any shortest path.
    return bytes(st.grid) + bytes((st.cur, min(255, st.masks_collected)))


def _clone_light(st: GameState) -> GameState:
    """Clone without carrying the undo history (much lighter for BFS)."""
    return st.clone(light=True)


def _move_possible(st: GameState, p: int, action: int) -> bool:
    """Cheap legality pre-check for one shield's step (skips clone on walls)."""
    pos = st.player_pos(p)
    if pos is None:
        return False
    dx, dy = _DELTA[action]
    tx, ty = pos[0] + dx, pos[1] + dy
    if not (0 <= tx < 32 and 0 <= ty < 32):
        return False
    target = st.grid[ty * 32 + tx]
    if target == WALL:
        return False
    if target == EXIT and st.masks_collected < st.mask_total:
        return False
    if target in (H_FIELD, V_FIELD):
        allowed = HORIZ if target == H_FIELD else VERT
        return bool(allowed & action)
    if target == SPACE:
        return True
    if ACTIONS[target][0] == 0 and target != DOLL:  # pickup / exit / teleport
        return True
    # Pushable object: only along its push axis and with a receiver cell behind.
    cont_dir = ACTIONS[target][3]
    if not (cont_dir & action):
        return False
    bx, by = tx + dx, ty + dy
    if not (0 <= bx < 32 and 0 <= by < 32):
        return False
    beyond = st.grid[by * 32 + bx]
    if target == DOLL:
        return beyond == SPACE
    if beyond == SPACE:
        return True
    if beyond in (H_FIELD, V_FIELD):
        return bool((HORIZ if beyond == H_FIELD else VERT) & action)
    return False


def _action_possible(st: GameState, action: int) -> bool:
    if action == SWAP:
        other = 1 - st.cur
        if not st.alive[other]:
            return False
        # Swapping to a shield that cannot make a single step can never help
        # a shortest solution: the only way out would be swapping straight back.
        return any(_move_possible(st, other, d) for d in DIRECTION_ACTIONS)
    return _move_possible(st, st.cur, action)


_DELTA = {LEFT: (-1, 0), RIGHT: (1, 0), UP: (0, -1), DOWN: (0, 1)}


def visit_action(state: GameState, action: int) -> GameState | None:
    """Return the state after ``action`` (or ``None`` if the action is illegal).

    The returned state is a clone and never shares mutable data with ``state``.
    """
    if not _action_possible(state, action):
        return None
    nxt = _clone_light(state)
    if action == SWAP:
        if not nxt.swap():
            return None
    else:
        nxt.do_move(action)
    nxt._undo_stack.clear()
    return nxt


def instant_wins(rows: Iterable[str] | GameState) -> tuple[int, ...]:
    """Directions that win the level immediately on the very first move."""
    st = rows if isinstance(rows, GameState) else GameState(rows)
    wins: list[int] = []
    for action in DIRECTION_ACTIONS:
        nxt = visit_action(st, action)
        if nxt is not None and nxt.status == STATUS_WON:
            wins.append(action)
    return tuple(wins)


def _reconstruct(parents: dict[bytes, tuple[bytes, int] | None],
                 parent_key: bytes, last_action: int) -> tuple[int, ...]:
    actions = [last_action]
    key = parent_key
    while True:
        entry = parents[key]
        if entry is None:
            break
        key, action = entry
        actions.append(action)
    actions.reverse()
    return tuple(actions)


def solve(rows: Iterable[str] | GameState, *, max_states: int = 80000,
          max_depth: int = 80) -> SolveResult:
    """Find a shortest winning sequence for ``rows``.

    BFS explores all states reachable in ``k`` moves before ``k + 1``, so the
    first winning state gives the true minimum.  ``max_states``/``max_depth``
    guard against pathological maps: if the search is cut short,
    ``exhausted`` is set and ``solved`` tells whether a solution was found.
    """
    start = _clone_light(rows) if isinstance(rows, GameState) else GameState(rows)
    start._undo_stack.clear()
    instant = instant_wins(start)

    start_key = _state_key(start)
    parents: dict[bytes, tuple[bytes, int] | None] = {start_key: None}
    queue: deque[tuple[bytes, GameState, int]] = deque([(start_key, start, 0)])
    explored = 0
    exhausted = False

    while queue:
        key, st, depth = queue.popleft()
        explored += 1
        if depth >= max_depth:
            exhausted = True
            continue
        for action in SEARCH_ACTIONS:
            if action == SWAP and not st.alive[1 - st.cur]:
                continue
            nxt = visit_action(st, action)
            if nxt is None:
                continue
            if nxt.status == STATUS_WON:
                path = _reconstruct(parents, key, action)
                return SolveResult(
                    solved=True,
                    min_moves=len(path),
                    solution=path,
                    instant_wins=instant,
                    states=explored,
                )
            if nxt.status != STATUS_PLAYING:
                continue
            nk = _state_key(nxt)
            if nk in parents:
                continue
            if len(parents) >= max_states:
                exhausted = True
                continue
            parents[nk] = (key, action)
            queue.append((nk, nxt, depth + 1))

    return SolveResult(
        solved=False,
        min_moves=None,
        solution=(),
        instant_wins=instant,
        states=explored,
        exhausted=exhausted,
    )


def min_moves(rows: Iterable[str] | GameState, **kwargs) -> int | None:
    """Shortest solution length, or ``None`` if the level is not solvable."""
    return solve(rows, **kwargs).min_moves


def parse_solution(text: str) -> tuple[int, ...]:
    """Convert a compact string like ``"RRD S"`` into action ints."""
    out: list[int] = []
    for ch in text.upper():
        if ch in LETTER_TO_ACTION:
            out.append(LETTER_TO_ACTION[ch])
    return tuple(out)


def apply_solution(rows: Iterable[str], actions: Iterable[int]) -> GameState:
    """Replay ``actions`` on ``rows`` and return the final state."""
    st = GameState(rows)
    for action in actions:
        if action == SWAP:
            st.swap()
        else:
            st.do_move(action)
    return st
