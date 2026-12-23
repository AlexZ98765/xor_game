"""Prototype library of independent XOR puzzle mechanisms.

This is deliberately **not** wired into :mod:`xorclone.generator` or the UI yet.
It is the first stage of a different generator architecture:

* ``MECHANISMS`` — seven independent logic contraptions.  Each one is a
  self-contained compact puzzle verified by the exact BFS solver, and each has
  its own causal graph (roles + cause/effect edges), not just different map
  coordinates.
* ``build_example(key)`` — builds the verified 32x32 map for one mechanism.
* ``verify_all()`` — checks every example with BFS, world rules, branch audit.
* ``combine_parallel(a, b)`` — builds an actual two-shield puzzle where shield
  B must solve mechanism ``a`` and shield A must solve mechanism ``b`` in a
  separate sealed room.  All masks from both rooms are global, so both
  mechanisms are mandatory.  The solver verifies the combined map.
* ``plan_combinations(size, seed)`` — enumerates 2-3 mechanism composition
  plans and rejects graphs already present in a novelty archive by canonical
  causal-graph signature.
* ``showcase_levels(seed)`` / ``export_showcase(path, seed)`` — the playable
  prototype pack: the strong relay ``teleport_unlock`` plus compact field /
  doll rooms synthesized by :mod:`xorclone.field_gen`.  Each synthesized room
  passed exact BFS, world-rule checks and the branching audit; derived RNG
  streams per showcase seed and per room keep packs distinct.

Mechanism ideas included here (none is a copy of the level-9 exit room):

1. ``doll_bridge`` — sliding doll is a movable bridge under a fish that is
   then pushed off a shelf onto a bomb.
2. ``chicken_stage`` — chicken is pushed vertically through blocker rows into a
   launch row; the support mask is a timing trap.
3. ``vbomb_row`` — V-bomb is pushed up/down; the chosen row decides whether it
   reaches an H-bomb (correct) or jams in a dead pocket (trap).
4. ``two_shields`` — two sealed chambers: one shield collects masks through a
   fish-on-field shaft lock, the other opens a V-field exit gate.  Both shields
   are required.
5. ``teleport_unlock`` — two-chamber relay: a doll bridge drops a fish onto a
   bomb that opens a vault with T1; in the second chamber a fish plugs the
   shaft under T2 and has to be dropped through an H-field, then the teleport
   leads into a V-field gateway with a fish to drop and push into a pit.
6. ``vfield_gate`` — V-field blocks a horizontal corridor; a fish dropped
   through it destroys the field and then must be pushed aside into a pit.
7. ``doll_parking`` — a doll is the left support of a chicken; the two push
   directions park the doll differently: one jams the mask corridor forever,
   the other opens the route to the bomb.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable, Iterable

from .engine import (
    H,
    W,
    GameState,
    STATUS_WON,
)
from .generator import (
    analyze_branches,
    analyze_first_events,
    analyze_object_pushes,
    analyze_solution,
)
from pathlib import Path

from .field_gen import generate_doll_contraptions, generate_field_contraptions
from .maps import Level
from .levelkit import renumber, save_map_file, validate_rows
from .solver import SWAP, apply_solution, solve

W32 = W
H32 = H


# ---------------------------------------------------------------------------
# Local map helpers (local coords are 1-based inside a boundary wall frame)
# ---------------------------------------------------------------------------
def _room(width: int, height: int) -> list[list[str]]:
    grid = [["#"] * (width + 2) for _ in range(height + 2)]
    for y in range(1, height + 1):
        for x in range(1, width + 1):
            grid[y][x] = "."
    return grid


def _rows(grid: list[list[str]]) -> tuple[str, ...]:
    return tuple("".join(row) for row in grid)


def _blank32() -> list[list[str]]:
    return [["#"] * W32 for _ in range(H32)]


def _paste(dst: list[list[str]], src: Iterable[str] | Iterable[Iterable[str]],
           ox: int, oy: int) -> None:
    for ly, row in enumerate(src):
        gy = oy + ly
        if not (0 <= gy < len(dst)):
            continue
        for lx, ch in enumerate(row):
            gx = ox + lx
            if 0 <= gx < len(dst[0]):
                dst[gy][gx] = ch


# ---------------------------------------------------------------------------
# M1: sliding doll bridge -> fish falls onto bomb vault
# ---------------------------------------------------------------------------
def _m1_local() -> tuple[str, ...]:
    g = _room(11, 11)
    g[4][2] = "#"
    g[4][3] = "m"
    g[3][3] = "s"
    g[4][6] = "d"
    g[8][5] = "#"
    g[8][6] = "#"
    for y in range(9, 12):
        for x in range(4, 7):
            g[y][x] = "#"
    g[10][5] = "G"
    g[10][7] = "b"
    g[11][7] = "#"
    g[1][1] = "B"
    return _rows(g)


# ---------------------------------------------------------------------------
# M2: staged chicken launcher through a blocker row into a bomb vault
# ---------------------------------------------------------------------------
def _m2_local() -> tuple[str, ...]:
    g = _room(11, 12)
    for y in range(9, 12):
        for x in range(3, 6):
            g[y][x] = "#"
    g[10][4] = "G"
    g[10][6] = "b"
    g[11][6] = "#"
    g[8][8] = "c"
    g[8][7] = "m"
    g[9][7] = "#"
    g[1][10] = "B"
    return _rows(g)


# ---------------------------------------------------------------------------
# M3: V-bomb row choice: down = run left into H-bomb, up = jam in dead pocket
# ---------------------------------------------------------------------------
def _m3_local() -> tuple[str, ...]:
    g = _room(12, 10)
    # 3x4 vault: interior (5,9)=G, (6,9)=mask; ring walls cols4..7 rows8..10
    for x in range(4, 8):
        g[8][x] = "#"
        g[10][x] = "#"
    g[9][4] = "#"
    g[9][7] = "#"
    g[9][5] = "G"
    g[9][6] = "m"
    # H-bomb directly right of vault wall
    g[9][8] = "b"
    g[10][8] = "#"
    # V-bomb on row8, supported left by a mask at (9,8); launch row is row9
    g[8][9] = "m"
    g[8][10] = "p"
    g[8][8] = "#"
    g[8][11] = "#"
    # dead pocket row7: walls x1..8, open x9..10; V-bomb jams at x9 and can't
    # be pushed out because cell below (9,8) is a mask? put wall below at (9,9)
    # so only correct downward push can work.
    for x in range(1, 9):
        g[7][x] = "#"
    g[10][9] = "#"
    g[10][10] = "#"
    g[2][2] = "B"
    return _rows(g)


# ---------------------------------------------------------------------------
# M4: two separated shields with independent jobs (mask shaft + V-field exit)
# ---------------------------------------------------------------------------
def _m4_local() -> tuple[str, ...]:
    width, height = 18, 8
    canvas = [["#"] * (width + 2) for _ in range(height + 2)]
    # Left room 6x6: masks behind fish-on-field shaft; active B
    left = _room(6, 6)
    left[3][1] = "#"
    left[3][3] = "#"
    left[4][1] = "#"
    left[4][3] = "#"
    left[1][1] = "m"
    left[2][2] = "m"
    left[4][2] = "s"
    left[5][2] = "g"
    for x in (1, 3, 4, 5, 6):
        left[6][x] = "#"
    left[5][4] = "B"
    _paste(canvas, _rows(left), 1, 1)
    # Right room 7x6: V-field gate to mask + exit; reserve shield A
    right = _room(7, 6)
    for x in range(1, 8):
        right[2][x] = "#"
    right[4][5] = "#"
    right[4][6] = "#"
    right[3][4] = "w"
    right[3][5] = "m"
    right[3][6] = "G"
    right[4][4] = "A"
    _paste(canvas, _rows(right), 10, 1)
    return _rows(canvas)


# ---------------------------------------------------------------------------
# M5: teleport locked by a fish blocking the landing neighbour
# ---------------------------------------------------------------------------
def _m5_local() -> tuple[str, ...]:
    """Strong relay: doll-bridge bomb -> T1 vault -> teleport -> field gateway."""
    width, height = 22, 11
    g = [["#"] * (width + 2) for _ in range(height + 2)]
    for y in range(1, height + 1):
        for x in range(1, width + 1):
            g[y][x] = "."
    # ---------- R1: trapped-doll shelf route ending in a bomb-opened vault ----------
    g[4][2] = "#"
    g[4][3] = "#"       # wall supports the upper fish
    g[3][3] = "s"
    g[4][6] = "d"
    g[5][4] = "#"       # seals the parked doll in a pocket after use
    g[5][3] = "m"       # mask M0 (blast-safe pocket)
    g[8][5] = "#"
    g[8][6] = "#"
    for y in (9, 10, 11):
        for x in (4, 5, 6):
            g[y][x] = "#"
    g[10][5] = "T"      # T1 replaces the vault exit; revealed by the bomb
    g[10][7] = "b"
    g[11][7] = "#"
    g[1][1] = "B"
    # ---------- hall and R2 teleport gateway ----------
    g[7][18] = "#"      # catches the fish pushed into the R2 pit
    g[7][13] = "#"      # wall below T2 shaft: fallen fish plugs it
    for y in range(1, 6):
        g[y][12] = "#"
    for y in range(1, 4):
        for x in range(13, 23):
            g[y][x] = "#"
    g[4][13] = "#"
    for x in (14, 15, 16):
        g[4][x] = "."
    g[4][17] = "g"
    for x in range(18, 23):
        g[4][x] = "#"
    for x in range(13, 17):
        g[5][x] = "."
    g[5][17] = "w"
    for x in range(18, 22):
        g[5][x] = "."
    g[5][22] = "#"
    for x in range(13, 23):
        g[6][x] = "#"
    g[6][13] = "g"      # shaft support for the landing-blocking fish
    g[6][18] = "."      # pit for the fish that clears the V-field
    g[6][12] = "."
    g[4][13] = "T"      # T2
    g[5][13] = "s"      # blocks T2 landing
    g[3][17] = "s"      # drops through g (17,4) and w (17,5)
    g[5][19] = "m"
    g[5][20] = "m"
    g[5][21] = "G"
    return _rows(g)


# ---------------------------------------------------------------------------
# M6: V-field corridor gate cleared by a fish falling through it, then fish
# pushed sideways into a pit so the corridor is free
# ---------------------------------------------------------------------------
def _m6_local() -> tuple[str, ...]:
    g = _room(10, 6)
    # row4: hall access to g; fish above g, V-field w below g in corridor row5
    g[4][5] = "g"
    g[3][5] = "s"
    g[2][5] = "#"
    g[4][6] = "#"
    g[5][5] = "w"
    g[6][5] = "#"
    # corridor row5 left side open; masks/exit right of w
    for x in range(1, 5):
        g[5][x] = "."
    g[5][6] = "."
    g[5][7] = "."
    g[5][8] = "m"
    g[5][9] = "m"
    g[5][10] = "G"
    g[6][6] = "."  # pit: fish pushed right from (5,5) falls here
    for x in range(1, 4):
        g[4][x] = "."
    g[4][1] = "."
    g[4][4] = "."
    g[4][2] = "B"
    # make top and irrelevant rows walls for a clean compact room
    for x in range(1, 11):
        if x != 5:
            g[1][x] = "#"
            g[2][x] = "#"
            g[3][x] = "#"
    for x in range(1, 11):
        if x not in (6,):
            g[6][x] = "#"
    return _rows(g)


# ---------------------------------------------------------------------------
# M7: doll as movable left support of a chicken; parking up jams mask corridor
# ---------------------------------------------------------------------------
def _m7_local() -> tuple[str, ...]:
    g = _room(9, 7)
    g[4][1] = "G"
    g[4][2] = "#"
    g[3][1] = "#"
    g[5][1] = "#"
    g[3][2] = "#"
    g[5][2] = "#"
    g[3][3] = "#"
    g[4][3] = "b"
    g[5][3] = "#"
    g[4][5] = "g"
    g[4][6] = "g"
    g[4][7] = "d"
    g[4][8] = "c"
    g[1][7] = "m"
    g[1][6] = "#"
    g[1][8] = "#"
    g[2][6] = "#"
    g[2][8] = "#"
    g[7][7] = "#"
    g[6][2] = "B"
    return _rows(g)


# ---------------------------------------------------------------------------
# Mechanism metadata & causal graphs
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Mechanism:
    key: str
    title: str
    idea: str
    roles: tuple[str, ...]
    causal_edges: tuple[tuple[str, str], ...]
    builder: Callable[[], tuple[str, ...]] = field(repr=False, compare=False)
    dual_shield: bool = False
    example_offset: tuple[int, int] = (3, 3)

    @property
    def exit_node(self) -> str:
        return "exit_ready"


MECHANISMS: dict[str, Mechanism] = {
    "doll_bridge": Mechanism(
        "doll_bridge",
        "Кукла-мостик",
        "Куклу сдвигают в карман-опору под рыбу; рыба проходит провал и дважды "
        "сбрасывается вниз, второй сброс попадает в бомбу у сейфа.",
        ("doll", "fish", "mask", "bomb"),
        (("doll:moves", "doll:bridges_gap"),
         ("doll:bridges_gap", "fish:crosses_gap"),
         ("fish:crosses_gap", "fish:falls"),
         ("fish:falls", "bomb:detonates"),
         ("bomb:detonates", "vault:opens"),
         ("mask:support_removed", "fish:can_move")),
        _m1_local,
        example_offset=(3, 3),
    ),
    "chicken_stage": Mechanism(
        "chicken_stage",
        "Курица со ступенями",
        "Курицу толкают вниз через ряд-ограничитель; только со второй ступени "
        "открывается ряд, по которому она бежит влево в бомбу. Ранний сбор "
        "маски-опоры уводит её на ложный ряд.",
        ("chicken", "mask", "bomb"),
        (("mask:support_removed", "chicken:launch_timing"),
         ("chicken:vertical_push", "chicken:runs"),
         ("chicken:runs", "bomb:detonates"),
         ("bomb:detonates", "vault:opens")),
        _m2_local,
        example_offset=(3, 3),
    ),
    "vbomb_row": Mechanism(
        "vbomb_row",
        "Выбор ряда V-бомбой",
        "V-бомбу толкают вверх или вниз. Верхний ряд — тупик, нижний ведёт "
        "её влево в H-бомбу, взрыв вскрывает сейф с маской и выходом.",
        ("vbomb", "bomb", "mask", "vfield", "vault"),
        (("vbomb:vertical_push", "vbomb:run_row"),
         ("vbomb:run_row", "bomb:detonates"),
         ("bomb:detonates", "vault:opens"),
         ("mask:support_removed", "vbomb:left_support")),
        _m3_local,
        example_offset=(3, 3),
    ),
    "two_shields": Mechanism(
        "two_shields",
        "Разделённые щиты",
        "Два непроходимых зала: Квестор собирает маски за стволом с рыбой на "
        "H-поле, Магус открывает V-полевой проход к своей маске и выходу. "
        "Оба щита обязательны, маски считаются общими.",
        ("shield_b", "shield_a", "fish", "mask", "vfield"),
        (("shield_b:field_destroy", "fish:falls"),
         ("fish:falls", "shaft:opens"),
         ("shaft:opens", "shield_b:masks"),
         ("shield_a:vertical_entry", "vfield:destroyed"),
         ("vfield:destroyed", "shield_a:exit"),
         ("shield_b:masks", "all_masks:complete"),
         ("shield_a:exit", "exit_ready")),
        _m4_local,
        dual_shield=True,
        example_offset=(2, 2),
    ),
    "teleport_unlock": Mechanism(
        "teleport_unlock",
        "Телепорт-эстафета",
        "Двухзальная эстафета. Кукла-мостик и рыба на бомбе открывают сейф "
        "с T1; отдельная рыба на поле под T2 затыкает шахту, освобождая "
        "площадку. После телепорта — V-полевой шлюз: рыбу роняют сквозь w, "
        "сталкивают в яму, собирают две маски и выходят.",
        ("doll", "fish", "bomb", "teleport", "vfield", "hfield", "mask"),
        (("doll:bridge_support", "fish:cross_gap"),
         ("fish:cross_gap", "fish:falls_on_bomb"),
         ("bomb:blast", "vault:T1_opens"),
         ("fish:landing_shaft", "teleport:landing_free"),
         ("teleport:works", "R2:entered"),
         ("hfield:destroyed", "fish:falls_through_vfield"),
         ("fish:falls_through_vfield", "vfield:destroyed"),
         ("vfield:destroyed", "corridor:opens"),
         ("fish:in_corridor", "fish:side_push"),
         ("fish:side_push", "pit:catches_fish")),
        _m5_local,
        example_offset=(3, 3),
    ),
    "vfield_gate": Mechanism(
        "vfield_gate",
        "V-полевой шлюз",
        "V-поле не пускает щита по горизонтали. Рыбу роняют сверху сквозь "
        "поле (она его разрушает), но рыба сама падает в коридор — её ещё "
        "надо столкнуть в боковую яму, чтобы пройти к маскам и выходу.",
        ("vfield", "hfield", "fish", "mask"),
        (("hfield:destroyed", "fish:falls"),
         ("fish:falls", "vfield:destroyed"),
         ("vfield:destroyed", "corridor:opens"),
         ("fish:in_corridor", "fish:side_push"),
         ("fish:side_push", "pit:catches_fish")),
        _m6_local,
        example_offset=(3, 3),
    ),
    "doll_parking": Mechanism(
        "doll_parking",
        "Кукла-парковка",
        "Кукла держит курицу слева. Толчок вниз паркует куклу в тупичке и "
        "освобождает курицу; толчок вверх заклинивает куклу в колонне с "
        "маской навсегда. Курица бежит через H-поля в бомбу у сейфа.",
        ("doll", "chicken", "mask", "bomb", "hfields"),
        (("doll:push_down", "doll:parks_bottom"),
         ("doll:parks_bottom", "chicken:released"),
         ("doll:push_up", "mask:corridor_blocked"),
         ("chicken:released", "chicken:runs"),
         ("chicken:runs", "bomb:detonates"),
         ("bomb:detonates", "vault:opens")),
        _m7_local,
        example_offset=(3, 3),
    ),
}


# ---------------------------------------------------------------------------
# Public builders and verification
# ---------------------------------------------------------------------------
def build_example(key: str) -> tuple[str, ...]:
    """Return the verified 32x32 example map for one mechanism."""
    mech = MECHANISMS[key]
    local = mech.builder()
    grid = _blank32()
    ox, oy = mech.example_offset
    _paste(grid, local, ox, oy)
    if not mech.dual_shield:
        # Second shield is parked in a remote wall niche; the active one is B.
        grid[28][28] = "A"
    return tuple("".join(row) for row in grid)


@dataclass(frozen=True)
class ExampleReport:
    key: str
    title: str
    masks: int
    moves: int
    logical_actions: int
    decisions: int
    trap_decisions: int
    traps: int
    pushes: int
    max_one_object: int
    doll_pushes: int
    state_count: int
    trace: tuple[str, ...]
    causal_edges: tuple[tuple[str, str], ...]


@lru_cache(maxsize=None)
def verify_example(key: str) -> ExampleReport:
    """Build and thoroughly verify one mechanism example (raises on failure)."""
    mech = MECHANISMS[key]
    rows = build_example(key)
    v = validate_rows(rows, check_gravity=True)
    if not v.ok:
        raise AssertionError(f"{key}: invalid map: {v.errors}")
    res = solve(rows, max_states=300000, max_depth=220)
    if not res.solved or res.min_moves is None or res.instant_wins:
        raise AssertionError(f"{key}: not solved by BFS")
    if apply_solution(rows, res.solution).status != STATUS_WON:
        raise AssertionError(f"{key}: solution does not win")
    analysis = analyze_solution(rows, res.solution)
    pushes = analyze_object_pushes(rows, res.solution)
    branch = analyze_branches(rows, res.solution, solve_cap=3500,
                              walk_cap=1600, event_cap=120)
    if branch is None:
        raise AssertionError(f"{key}: branch audit exceeded caps")
    initial = analyze_first_events(rows, check_win=False,
                                   walk_cap=1600, event_cap=120)
    if initial is None:
        raise AssertionError(f"{key}: first-event audit exceeded caps")
    return ExampleReport(
        key=key,
        title=mech.title,
        masks=sum(row.count("m") for row in rows),
        moves=res.min_moves,
        logical_actions=analysis.logical_actions,
        decisions=branch.decisions,
        trap_decisions=branch.trap_decisions,
        traps=branch.trap_branches,
        pushes=pushes.direct_pushes,
        max_one_object=pushes.max_one_object,
        doll_pushes=pushes.doll_pushes,
        state_count=res.states,
        trace=analysis.actions,
        causal_edges=mech.causal_edges,
    )


def verify_all() -> dict[str, ExampleReport]:
    return {key: verify_example(key) for key in MECHANISMS}


# ---------------------------------------------------------------------------
# Causal graph novelty planning (2-3 mechanisms)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GraphPlan:
    mechanisms: tuple[str, ...]  # ordered by role
    topology: str
    signature: tuple[tuple[str, ...], tuple[tuple[str, str], ...]]

    def describe(self) -> str:
        return f"{self.topology}: " + " + ".join(self.mechanisms)


def _mechanism_nodes(key: str) -> tuple[str, ...]:
    mech = MECHANISMS[key]
    return tuple(sorted(
        {x for edge in mech.causal_edges for x in edge} | {mech.exit_node}
    ))


def _colored_graph(key: str, prefix: str):
    """Return node/edge labels with prefix + mechanism key as graph color."""
    mech = MECHANISMS[key]
    p = f"{prefix}{key}::"
    nodes = tuple(p + n for n in _mechanism_nodes(key))
    edges = tuple(sorted((p + a, p + b) for a, b in mech.causal_edges))
    return nodes, edges


def _parallel_signature(keys: Iterable[str]):
    """Order-independent parallel causal graph signature.

    Each mechanism keeps its own colored causal graph; a shared global
    ``ALL_MASKS -> EXIT`` node is added by the composition.  Sorting by
    mechanism key makes the graph canonical for permutations of the same set.
    """
    parts = []
    for key in sorted(keys):
        nodes, edges = _colored_graph(key, "")
        parts.append((key, nodes, edges))
    return (
        "parallel",
        tuple(parts),
        (("ALL_MASKS_COMPLETE", "EXIT"),),
    )


def _chain_signature(keys: Iterable[str]):
    """Sequential causal graph: exit of mechanism k opens entry of k+1."""
    parts = []
    edges = []
    prev = "ENTRY"
    for idx, key in enumerate(keys):
        nodes, medges = _colored_graph(key, f"{idx}:")
        parts.append((idx, key, nodes))
        edges.extend(medges)
        edges.append((prev, f"{idx}:{key}::entry"))
        prev = f"{idx}:{key}::exit_ready"
    edges.append((prev, "EXIT"))
    return ("chain", tuple(parts), tuple(sorted(edges)))


def plan_combinations(size: int = 2, *, topology: str = "parallel",
                      seed: int = 0, limit: int = 12) -> list[GraphPlan]:
    """Create distinct causal graphs for combinations of 2-3 mechanisms.

    ``parallel`` joins independent mechanisms through the global "all masks"
    goal; ``chain`` is an abstract sequential plan (ordered, each exit opens
    the next entry).  Graphs already seen in the archive are rejected by
    canonical signature.
    """
    import itertools
    import random

    if size not in (2, 3):
        raise ValueError("size must be 2 or 3")
    keys = list(MECHANISMS)
    if topology == "parallel":
        combos = list(itertools.combinations(keys, size))
    elif topology == "chain":
        combos = list(itertools.permutations(keys, size))
    else:
        raise ValueError("topology must be 'parallel' or 'chain'")
    rng = random.Random(seed)
    rng.shuffle(combos)
    plans: list[GraphPlan] = []
    archive = set()
    for combo in combos:
        if topology == "parallel":
            sig = _parallel_signature(combo)
        else:
            sig = _chain_signature(combo)
        if sig in archive:
            continue
        archive.add(sig)
        keys_tuple = tuple(sorted(combo)) if topology == "parallel" else tuple(combo)
        plans.append(GraphPlan(keys_tuple, topology, sig))
        if len(plans) >= limit:
            break
    return plans


# ---------------------------------------------------------------------------
# Actual two-room composition for two single-shield mechanisms
# ---------------------------------------------------------------------------
def combine_parallel(a: str, b: str) -> tuple[str, ...]:
    """Compose two single-shield mechanism rooms into one two-shield map.

    Shield B is active in room ``a`` and shield A in room ``b``.  Rooms are
    separated by wall gaps; all masks from both mechanisms are global, so both
    must be solved before either local exit can win.
    """
    ma, mb = MECHANISMS[a], MECHANISMS[b]
    if ma.dual_shield or mb.dual_shield:
        raise ValueError("combine_parallel supports single-shield mechanisms only")
    la = ma.builder()
    lb = mb.builder()
    # recolour the second room's active B into A
    lb2 = []
    for row in lb:
        chars = list(row)
        for i, ch in enumerate(chars):
            if ch == "B":
                chars[i] = "A"
        lb2.append("".join(chars))
    w1 = len(la[0])
    w2 = len(lb2[0])
    h1, h2 = len(la), len(lb2)
    total_w = 1 + w1 + w2 + 1
    total_h = max(h1, h2) + 2
    if total_w > W32 or total_h > H32:
        raise ValueError("combined rooms do not fit 32x32")
    grid = _blank32()
    _paste(grid, la, 1, 1)
    _paste(grid, lb2, 1 + w1, 1)
    return tuple("".join(row) for row in grid)


def verify_combined(a: str, b: str, *, max_states: int = 350000) -> dict | None:
    """Return metrics if the combined two-room puzzle solves within the cap."""
    rows = combine_parallel(a, b)
    v = validate_rows(rows, check_gravity=True)
    if not v.ok:
        return None
    res = solve(rows, max_states=max_states, max_depth=260)
    if not res.solved or res.min_moves is None or res.instant_wins:
        return None
    analysis = analyze_solution(rows, res.solution)
    return {
        "rows": rows,
        "moves": res.min_moves,
        "states": res.states,
        "actions": analysis.logical_actions,
        "trace": analysis.actions,
        "masks": sum(r.count("m") for r in rows),
    }


def generate_verified_compositions(limit: int = 4, *, seed: int = 0,
                                   max_states: int = 150000) -> list[dict]:
    """Pick novel parallel plans and keep only those solved by BFS.

    This is a small proof of the composition stage: two independent ideas are
    joined through the global all-masks goal and verified as one map.  Pairs
    whose product state space does not fit ``max_states`` are skipped (the next
    stage needs shared-dependency gadgets to avoid that product blow-up).
    """
    plans = [p for p in plan_combinations(2, topology="parallel", seed=seed, limit=100)
             if not any(MECHANISMS[k].dual_shield for k in p.mechanisms)]
    # Try the cheapest independent products first (the exact state product is
    # a useful lower-bound heuristic; large pairs are skipped by max_states).
    plans.sort(key=lambda plan: (
        verify_example(plan.mechanisms[0]).state_count
        * verify_example(plan.mechanisms[1]).state_count
    ))
    out: list[dict] = []
    for plan in plans:
        a, b = plan.mechanisms
        rep = verify_combined(a, b, max_states=max_states)
        if rep is None:
            continue
        rep = dict(rep)
        rep["mechanisms"] = tuple(sorted((a, b)))
        rep["signature"] = plan.signature
        out.append(rep)
        if len(out) >= limit:
            break
    return out


def example_levels(keys: Iterable[str] | None = None) -> list[Level]:
    """Build playable Level objects for the verified mechanism examples."""
    use = list(MECHANISMS) if keys is None else list(keys)
    levels: list[Level] = []
    for idx, key in enumerate(use, 1):
        mech = MECHANISMS[key]
        levels.append(Level(idx, f"Идея · {mech.title} [{key}]", build_example(key)))
    return levels


def combined_levels(limit: int = 5, *, seed: int = 1,
                    max_states: int = 150000) -> list[Level]:
    """Build playable Level objects for verified two-mechanism compositions."""
    levels: list[Level] = []
    for rep in generate_verified_compositions(limit=limit, seed=seed,
                                              max_states=max_states):
        a, b = rep["mechanisms"]
        title = (f"Связка · {MECHANISMS[a].title} + {MECHANISMS[b].title} "
                 f"[{a} + {b}]")
        levels.append(Level(len(levels) + 1, title, rep["rows"]))
    return levels


def export_pack(path: str | Path, *, include_examples: bool = True,
                include_combos: bool = True, combo_limit: int = 5,
                seed: int = 1, max_states: int = 150000) -> Path:
    """Save examples and/or verified compositions as a custom map pack.

    The resulting JSON can be opened in the game with::

        python main.py --custom <path>
    """
    target = Path(path)
    levels: list[Level] = []
    if include_examples:
        levels.extend(example_levels())
    if include_combos:
        levels.extend(combined_levels(combo_limit, seed=seed,
                                      max_states=max_states))
    if not levels:
        raise ValueError("nothing to export")
    levels = renumber(levels)
    return save_map_file(target, levels, title="XOR · лаборатория идей")


def _derived_search_seed(seed: int, salt: int, attempt: int) -> int:
    """Independent RNG streams for showcase rooms derived from user seed."""
    return ((seed * 1_000_003) ^ (salt * 0x9E3779B1)
            ^ (attempt * 0x85EBCA6B)) & 0x7FFFFFFF


def showcase_levels(seed: int = 0, *, field_count: int = 2,
                    doll_count: int = 1, attempts: int = 6,
                    progress: Callable[[str], None] | None = None) -> list[Level]:
    """Stronger showcase pack: relay teleport + synthesized field/doll rooms.

    Field/doll rooms are found by randomized synthesis with BFS/branch audits.
    Every showcase seed drives its own derived RNG streams, so different
    seeds produce genuinely different map layouts and action patterns; within
    one pack action traces never repeat.
    """
    def note(msg: str) -> None:
        if progress is not None:
            progress(msg)

    levels: list[Level] = []
    tele = MECHANISMS["teleport_unlock"]
    levels.append(Level(1, f"Эстафета · {tele.title}",
                        build_example("teleport_unlock")))
    traces: set[tuple[str, ...]] = set()
    used_rows: set[tuple[str, ...]] = {levels[0].rows}

    def add(cand, kind: str) -> bool:
        if cand is None or cand.rows in used_rows:
            return False
        if cand.action_trace in traces:
            return False
        traces.add(cand.action_trace)
        used_rows.add(cand.rows)
        title = ("Полевая контрапция" if kind == "field"
                 else "Кукольная контрапция")
        levels.append(Level(
            len(levels) + 1,
            f"{title} · {cand.moves} ходов · {len(cand.object_kinds)} стихии",
            cand.rows,
        ))
        return True

    note(f"Поиск полевых комнат: {field_count}")
    for slot in range(field_count):
        for attempt in range(attempts):
            s = _derived_search_seed(seed, 1 + slot, attempt)
            cands = generate_field_contraptions(1, seed=s, max_tries=180,
                                                min_actions=8)
            if cands and add(cands[0], "field"):
                c = cands[0]
                note(f"  поле {slot + 1}: {c.moves} ходов, "
                     f"{c.logical_actions} действий, {c.traps} ложных веток")
                break
        else:
            note(f"  поле {slot + 1}: не найдено")

    note(f"Поиск кукольных комнат: {doll_count}")
    for slot in range(doll_count):
        for attempt in range(attempts):
            s = _derived_search_seed(seed, 17 + slot, attempt)
            cands = generate_doll_contraptions(1, seed=s, max_tries=180,
                                               min_actions=8)
            if cands and add(cands[0], "doll"):
                c = cands[0]
                note(f"  кукла {slot + 1}: {c.moves} ходов, "
                     f"{c.logical_actions} действий, {c.traps} ложных веток")
                break
        else:
            note(f"  кукла {slot + 1}: не найдено")
    return levels


def export_showcase(path: str | Path, *, seed: int = 0,
                    field_count: int = 2, doll_count: int = 1,
                    attempts: int = 6,
                    progress: Callable[[str], None] | None = None) -> Path:
    """Save the strong showcase pack (relay teleport + synthesized rooms)."""
    target = Path(path)
    levels = showcase_levels(seed, field_count=field_count,
                             doll_count=doll_count, attempts=attempts,
                             progress=progress)
    if not levels:
        raise ValueError("nothing to export")
    return save_map_file(target, renumber(levels),
                         title="XOR · сильные контрапции")


# ---------------------------------------------------------------------------
# CLI: print verified examples and novelty-planned compositions
# ---------------------------------------------------------------------------
def _main(argv: list[str] | None = None) -> int:
    import argparse
    import subprocess
    import sys

    parser = argparse.ArgumentParser(
        description="Prototype library of independent XOR mechanisms")
    parser.add_argument("--save", metavar="FILE",
                        help="export strong showcase pack as a map pack")
    parser.add_argument("--legacy", action="store_true",
                        help="export the old seven standalone examples + combos")
    parser.add_argument("--field-count", type=int, default=2,
                        help="synthesized field-lattice rooms in showcase (default 2)")
    parser.add_argument("--doll-count", type=int, default=1,
                        help="synthesized doll rooms in showcase (default 1)")
    parser.add_argument("--no-examples", action="store_true",
                        help="legacy export: omit the seven standalone mechanisms")
    parser.add_argument("--no-combos", action="store_true",
                        help="legacy export: omit two-room combinations")
    parser.add_argument("--combos", type=int, default=5,
                        help="legacy export: how many verified combos (default 5)")
    parser.add_argument("--seed", type=int, default=0,
                        help="seed for showcase synthesis / legacy combos (default 0)")
    parser.add_argument("--max-states", type=int, default=150000,
                        help="legacy combos: BFS state cap per combined map")
    parser.add_argument("--launch", action="store_true",
                        help="after saving, launch the game with --custom pack")
    args = parser.parse_args(argv)

    if args.save or args.launch:
        target = Path(args.save) if args.save else Path("_tmp/ideas_lab.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        if args.legacy:
            exported = export_pack(
                target,
                include_examples=not args.no_examples,
                include_combos=not args.no_combos,
                combo_limit=args.combos,
                seed=args.seed if args.seed else 1,
                max_states=args.max_states,
            )
        else:
            exported = export_showcase(
                target, seed=args.seed,
                field_count=args.field_count, doll_count=args.doll_count,
                progress=lambda msg: print(msg, file=sys.stderr, flush=True),
            )
        print(f"Сохранён набор для игры: {exported}")
        print(f"Запуск в игре: python main.py --custom \"{exported}\"")
        if args.launch:
            root = Path(__file__).resolve().parent.parent
            subprocess.Popen([sys.executable, str(root / "main.py"),
                              "--custom", str(exported.resolve())], cwd=str(root))
        return 0

    print("=== Independent mechanisms ===")
    for key in MECHANISMS:
        report = verify_example(key)
        print(f"- {key:16} {report.title}: masks={report.masks} moves={report.moves} "
              f"actions={report.logical_actions} decisions={report.decisions} "
              f"traps={report.traps} trace={report.trace}")
    print("\n=== Novel causal combinations (parallel plans, 2-3 mechanisms) ===")
    for size in (2, 3):
        for plan in plan_combinations(size, topology="parallel", limit=5):
            print(" ", plan.describe())
    print("\n=== Actual two-room combinations verified by BFS ===")
    for rep in generate_verified_compositions(limit=5, seed=1, max_states=150000):
        print(f"  {' + '.join(rep['mechanisms'])}: moves={rep['moves']} "
              f"states={rep['states']} masks={rep['masks']} actions={rep['actions']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
