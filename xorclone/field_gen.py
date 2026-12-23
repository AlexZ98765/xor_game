"""Prototype random synthesis of compact field-lattice XOR contraptions.

Inspired by the dense g/w field matrices of the later original levels
(especially 11-14), this module searches small two-dimensional layouts with
walls, H/V fields, masks, fish, chickens and dolls.  Every candidate is checked
with exact BFS, world rules and the branching audit; a novelty archive keeps
different action patterns in one generated batch.

Two synthesized families:

* **field** rooms (10x8) are denser: 3 fish, 2 chickens, 3 masks, 1 doll and
  many g/w field strokes; the doll is only optional in the solution;
* **doll** rooms (9x7) are lighter on fields and require the optimal solution
  to push at least one doll.

It is experimental lab code, deliberately not wired into the main generator
or UI yet.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from .engine import H, W
from .generator import analyze_branches, analyze_object_pushes, analyze_solution
from .levelkit import validate_rows
from .solver import solve

_W = W
_H = H


@dataclass(frozen=True)
class SynthContraption:
    rows: tuple[str, ...]
    seed: int
    index: int
    moves: int
    states: int
    logical_actions: int
    action_trace: tuple[str, ...]
    decisions: int
    trap_decisions: int
    traps: int
    object_kinds: tuple[str, ...]
    pushes: int
    doll_pushes: int
    masks: int
    title: str = "Полевая контрапция"


def _base_layout(rng: random.Random, *, w: int, h: int,
                 walls: tuple[int, int], wall_extra_prob: float,
                 fields: tuple[int, int], field_extra: tuple[int, int]):
    """Room floor with wall/field strokes, 3 masks, exit, start and helper."""
    g = [["#"] * _W for _ in range(_H)]
    ox = oy = 2
    for y in range(1, h + 1):
        for x in range(1, w + 1):
            g[oy + y][ox + x] = "."
    cells = [(x, y) for y in range(1, h + 1) for x in range(1, w + 1)]
    rng.shuffle(cells)
    used: set[tuple[int, int]] = set()

    def take():
        for p in cells:
            if p not in used:
                used.add(p)
                return p
        return None

    # wall islands / short wall strokes
    for _ in range(rng.randint(*walls)):
        p = take()
        if p is None:
            break
        x, y = p
        g[oy + y][ox + x] = "#"
        if rng.random() < wall_extra_prob:
            dx, dy = rng.choice(((1, 0), (0, 1)))
            nx, ny = x + dx, y + dy
            if 1 <= nx <= w and 1 <= ny <= h and (nx, ny) not in used:
                used.add((nx, ny))
                g[oy + ny][ox + nx] = "#"

    # field clusters / short g/w strokes
    for _ in range(rng.randint(*fields)):
        p = take()
        if p is None:
            break
        x, y = p
        g[oy + y][ox + x] = rng.choice("ggww")
        for _ in range(rng.randint(*field_extra)):
            dx, dy = rng.choice(((1, 0), (0, 1)))
            nx, ny = x + dx, y + dy
            if 1 <= nx <= w and 1 <= ny <= h and (nx, ny) not in used:
                used.add((nx, ny))
                g[oy + ny][ox + nx] = rng.choice("gw")

    # three masks, exit, start
    for _ in range(3):
        p = take()
        if p:
            x, y = p
            g[oy + y][ox + x] = "m"
    ex, ey = take()
    sx, sy = take()
    g[oy + ey][ox + ex] = "G"
    g[oy + sy][ox + sx] = "B"
    return g, cells, used, ox, oy, take


def _place_creatures(g, rng: random.Random, cells, used, ox: int, oy: int,
                     w: int, h: int, fish_n: int, chicken_n: int) -> None:
    """Place supported fish/chickens on free cells that satisfy world laws."""
    for ch, count in (("s", fish_n), ("c", chicken_n)):
        for _ in range(count):
            if ch == "s":
                cands = [(x, y) for (x, y) in cells
                         if (x, y) not in used and y + 1 <= h
                         and g[oy + y + 1][ox + x] not in ".w"]
            else:
                cands = [(x, y) for (x, y) in cells
                         if (x, y) not in used and x - 1 >= 1
                         and g[oy + y][ox + x - 1] not in ".g"]
            if not cands:
                break
            x, y = rng.choice(cands)
            used.add((x, y))
            g[oy + y][ox + x] = ch


def _make_field_layout(rng: random.Random, w: int = 10, h: int = 8):
    g, cells, used, ox, oy, take = _base_layout(
        rng, w=w, h=h, walls=(6, 9), wall_extra_prob=0.5,
        fields=(8, 12), field_extra=(0, 2),
    )
    _place_creatures(g, rng, cells, used, ox, oy, w, h,
                     fish_n=3, chicken_n=2)
    p = take()
    if p:
        x, y = p
        g[oy + y][ox + x] = "d"
    g[28][28] = "A"
    return tuple("".join(row) for row in g)


def _make_doll_layout(rng: random.Random, w: int = 9, h: int = 7):
    g, cells, used, ox, oy, take = _base_layout(
        rng, w=w, h=h, walls=(3, 5), wall_extra_prob=0.4,
        fields=(3, 6), field_extra=(0, 0),
    )
    _place_creatures(g, rng, cells, used, ox, oy, w, h,
                     fish_n=2, chicken_n=1)
    for _ in range(2):
        p = take()
        if p:
            x, y = p
            g[oy + y][ox + x] = "d"
    g[28][28] = "A"
    return tuple("".join(row) for row in g)


def _static_player_can_reach_all(rows: tuple[str, ...]) -> bool:
    """Cheap necessary condition: the exit and every mask are reachable by B.

    Treats moving objects/teleports as passable, but keeps the directional
    field rules.  If this fails the room is certainly unsolvable, so skipping
    it early avoids an expensive BFS on dead layouts.
    """
    start = goal = None
    masks: list[tuple[int, int]] = []
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch == "B":
                start = (x, y)
            elif ch == "G":
                goal = (x, y)
            elif ch == "m":
                masks.append((x, y))
    if start is None or goal is None:
        return False
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < _W and 0 <= ny < _H) or (nx, ny) in seen:
                continue
            ch = rows[ny][nx]
            if ch in "#!":
                continue
            if ch == "g" and dx == 0:
                continue
            if ch == "w" and dy == 0:
                continue
            seen.add((nx, ny))
            stack.append((nx, ny))
    return goal in seen and all(m in seen for m in masks)


def _evaluate(rows: tuple[str, ...], *, seed: int, index: int,
              require_doll_push: bool = False, min_actions: int = 6):
    if not validate_rows(rows, check_gravity=True).ok:
        return None
    if not _static_player_can_reach_all(rows):
        return None
    res = solve(rows, max_states=6000, max_depth=160)
    if not res.solved or res.min_moves is None or not (10 <= res.min_moves <= 60):
        return None
    an = analyze_solution(rows, res.solution)
    if an.logical_actions < min_actions:
        return None
    kinds = tuple(sorted(
        {t.split(":")[1] for t in an.actions
         if t.startswith(("push:", "fall:", "run:"))}
    ))
    if len(kinds) < 2:
        return None
    op = analyze_object_pushes(rows, res.solution)
    if require_doll_push and "push:d" not in an.actions:
        return None
    br = analyze_branches(rows, res.solution, solve_cap=1800)
    if br is None:
        return None
    if not (br.decisions >= 8 and br.trap_decisions >= 3
            and br.trap_branches >= 12):
        return None
    return SynthContraption(
        rows=rows,
        seed=seed,
        index=index,
        moves=res.min_moves,
        states=res.states,
        logical_actions=an.logical_actions,
        action_trace=an.actions,
        decisions=br.decisions,
        trap_decisions=br.trap_decisions,
        traps=br.trap_branches,
        object_kinds=kinds,
        pushes=op.direct_pushes,
        doll_pushes=op.doll_pushes,
        masks=sum(row.count("m") for row in rows),
    )


def generate_field_contraptions(count: int = 3, *, seed: int = 1,
                                max_tries: int = 300,
                                min_actions: int = 6) -> list[SynthContraption]:
    """Search random field-lattice rooms, keeping distinct action patterns."""
    rng = random.Random((seed * 0x9E3779B1 + 0x85EBCA6B) & 0xFFFFFFFF)
    out: list[SynthContraption] = []
    seen_traces: set[tuple[str, ...]] = set()
    for attempt in range(1, max_tries + 1):
        if len(out) >= count:
            break
        rows = _make_field_layout(rng)
        cand = _evaluate(rows, seed=seed, index=attempt,
                         min_actions=min_actions)
        if cand is None:
            continue
        if cand.action_trace in seen_traces:
            continue
        seen_traces.add(cand.action_trace)
        out.append(cand)
    return out


def generate_doll_contraptions(count: int = 1, *, seed: int = 5,
                               max_tries: int = 700,
                               min_actions: int = 6) -> list[SynthContraption]:
    """Search layouts whose solution directly pushes at least one doll."""
    rng = random.Random((seed * 0x9E3779B1 + 0x1234567B) & 0xFFFFFFFF)
    out: list[SynthContraption] = []
    seen_traces: set[tuple[str, ...]] = set()
    for attempt in range(1, max_tries + 1):
        if len(out) >= count:
            break
        rows = _make_doll_layout(rng)
        cand = _evaluate(rows, seed=seed, index=attempt,
                         require_doll_push=True, min_actions=min_actions)
        if cand is None:
            continue
        if cand.action_trace in seen_traces:
            continue
        seen_traces.add(cand.action_trace)
        out.append(cand)
    return out


__all__ = [
    "SynthContraption",
    "generate_doll_contraptions",
    "generate_field_contraptions",
]
