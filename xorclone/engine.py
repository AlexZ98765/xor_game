"""Pure-Python rules engine for the XOR clone.

No Qt imports live here so the rules can be unit-tested and driven
headlessly.  The ordering of gravity, pushes, explosions and teleports follows
the original game's logic (as documented by the XorCurses project) so that the
maps extracted from ``XOR.png`` play like the ZX Spectrum original.

Coordinates are ``(x, y)`` with ``x`` growing to the right and ``y`` growing
downwards, both in ``0..31``.  The map is stored as a flat ``bytearray`` of
32*32 icon codes.
"""

from __future__ import annotations

from typing import Iterable, Optional

from . import config
from .maps import LevelSettings

W = 32
H = 32
SIZE = W * H

# ---------------------------------------------------------------------------
# Icons
# ---------------------------------------------------------------------------
SPACE = 0
WALL = 1
H_FIELD = 2
V_FIELD = 3
MASK = 4
FISH = 5
CHICKEN = 6
H_BOMB = 7
V_BOMB = 8
DOLL = 9
SWITCH = 10
MAP_PIECE = 11
EXIT = 12
TELEPORT = 13
PLAYER0 = 14
PLAYER1 = 15
# Extended tile set (new objects).
CRACKED_WALL = 16   # "!" — damaged wall, one more ram hit breaks it
SWIFT = 17          # "r" — swift: rises upward (beak up)
BALLOON = 18        # "u" — "Ёж": puffer-fish with spines, flies right
UP_BOMB = 19        # "h" — "баллон": rises up, explodes horizontally
RIGHT_BOMB = 20     # "q" — "реактив": flies right, explodes vertically
FENCE = 21          # "f" — wattle fence: stops only dolls, breaks from anything else
GLASS = 22          # "l" — glass fence: breaks only from self-moving objects/explosion
RAM = 23            # "i" — stone idol: slides like a doll, breaks walls
LEVER = 24          # "L" — floor lever toggling lever-gates
PLATE = 25          # "o" — pressure plate holding plate-gates open
LEVER_GATE = 26     # "n" — gate controlled by levers
PLATE_GATE = 27     # "N" — gate controlled by pressure plates
TURN_R = 28         # ">" — one-way turnstile allowing rightward entry
TURN_L = 29         # "<" — leftward
TURN_U = 30         # "^" — upward
TURN_D = 31         # "v" — downward
SPIKES = 32         # "z" — hedgehog: destroys pushed/moving objects, kills shield
SUN = 33            # "*" — little sun: permanently clears the whole fog of war
SURPRISE = 34       # "X" — surprise box: configurable minimum masks for the exit
PETARDA = 35        # "e" — petarda: slides like a doll, explodes in its own cell on an active hit
FIREWORK = 36       # "F" — firework: slides like a doll; explodes on explosives/shields
CRYSTAL = 37        # "K" — crystal: holds resting movers like a shield, shatters on hit
CUSTOM_TELEPORT = 38  # "P" — configurable teleport paired by numeric ID
OBSIDIAN = 39        # "O" — obsidian: dark crystal, broken only by the idol or a moving bomb

PLAYER_NAMES = {0: "Questor", 1: "Magus"}

CHAR_TO_ICON = {
    ".": SPACE,
    "#": WALL,
    "!": CRACKED_WALL,
    "g": H_FIELD,
    "w": V_FIELD,
    "m": MASK,
    "s": FISH,
    "c": CHICKEN,
    "b": H_BOMB,
    "p": V_BOMB,
    "d": DOLL,
    "x": SWITCH,
    "t": MAP_PIECE,
    "G": EXIT,
    "T": TELEPORT,
    "A": PLAYER0,
    "B": PLAYER1,
    "r": SWIFT,
    "u": BALLOON,
    "h": UP_BOMB,
    "q": RIGHT_BOMB,
    "f": FENCE,
    "l": GLASS,
    "i": RAM,
    "L": LEVER,
    "o": PLATE,
    "n": LEVER_GATE,
    "N": PLATE_GATE,
    ">": TURN_R,
    "<": TURN_L,
    "^": TURN_U,
    "v": TURN_D,
    "z": SPIKES,
    "*": SUN,
    "X": SURPRISE,
    "e": PETARDA,
    "F": FIREWORK,
    "K": CRYSTAL,
    "O": OBSIDIAN,
    "P": CUSTOM_TELEPORT,
}

ICON_TO_CHAR = {
    SPACE: ".",
    WALL: "#",
    H_FIELD: "g",
    V_FIELD: "w",
    MASK: "m",
    FISH: "s",
    CHICKEN: "c",
    H_BOMB: "b",
    V_BOMB: "p",
    DOLL: "d",
    SWITCH: "x",
    MAP_PIECE: "t",
    EXIT: "G",
    TELEPORT: "T",
    PLAYER0: "A",
    PLAYER1: "B",
    CRACKED_WALL: "!",
    SWIFT: "r",
    BALLOON: "u",
    UP_BOMB: "h",
    RIGHT_BOMB: "q",
    FENCE: "f",
    GLASS: "l",
    RAM: "i",
    LEVER: "L",
    PLATE: "o",
    LEVER_GATE: "n",
    PLATE_GATE: "N",
    TURN_R: ">",
    TURN_L: "<",
    TURN_U: "^",
    TURN_D: "v",
    SPIKES: "z",
    SUN: "*",
    SURPRISE: "X",
    PETARDA: "e",
    FIREWORK: "F",
    CRYSTAL: "K",
    OBSIDIAN: "O",
    CUSTOM_TELEPORT: "P",
}

# ---------------------------------------------------------------------------
# Directions (bit flags, like the original)
# ---------------------------------------------------------------------------
LEFT = 1
RIGHT = 2
UP = 4
DOWN = 8
HORIZ = LEFT | RIGHT
VERT = UP | DOWN
ANY = HORIZ | VERT

DELTA = {LEFT: (-1, 0), RIGHT: (1, 0), UP: (0, -1), DOWN: (0, 1)}
DELTA_X = {LEFT: -1, RIGHT: 1, UP: 0, DOWN: 0}
DELTA_Y = {LEFT: 0, RIGHT: 0, UP: -1, DOWN: 1}
DIR_NAMES = {LEFT: "L", RIGHT: "R", UP: "U", DOWN: "D"}

TURN_DIR = {TURN_L: LEFT, TURN_R: RIGHT, TURN_U: UP, TURN_D: DOWN}
DEVICE_ICONS = frozenset({
    LEVER, PLATE, LEVER_GATE, PLATE_GATE, TURN_L, TURN_R, TURN_U, TURN_D,
})
BOMB_ICONS = frozenset({H_BOMB, V_BOMB, UP_BOMB, RIGHT_BOMB})
EXPLOSIVE_ICONS = BOMB_ICONS | {PETARDA, FIREWORK}
FIREWORK_TRIGGERS = EXPLOSIVE_ICONS | {PLAYER0, PLAYER1}
HORIZONTAL_BOMBS = frozenset({H_BOMB, UP_BOMB})
VERTICAL_BOMBS = frozenset({V_BOMB, RIGHT_BOMB})
# Gravity movers that fly on their own (break glass, are destroyed by spikes).
GRAVITY_MOVERS = frozenset({
    FISH, CHICKEN, H_BOMB, V_BOMB, SWIFT, BALLOON, UP_BOMB, RIGHT_BOMB,
})

# ---------------------------------------------------------------------------
# Contact / movement flags
# ---------------------------------------------------------------------------
MVI_NONE = 0
MVI_PLAYER = 1
MVI_GRAVITY = 2

CT_BLOCK = 0x000
CT_PASS = 0x001
CT_FILTER = 0x002
CT_PICKUP = 0x004
CT_PUSH = 0x008
CT_HARDPUSH = 0x010
CT_EXPLODE = 0x020
CT_TELEPORT = 0x040
CT_PDEATH = 0x080
CT_EXIT = 0x100
CT_ERROR = 0x400
CT_DESTROY = 0x800   # moving/pushed object is destroyed by a hazard (spikes)

ACTIONS = {
    SPACE: (MVI_NONE, CT_PASS, 0, 0),
    WALL: (MVI_NONE, CT_BLOCK, 0, 0),
    H_FIELD: (MVI_NONE, CT_FILTER, 0, HORIZ),
    V_FIELD: (MVI_NONE, CT_FILTER, 0, VERT),
    MASK: (MVI_NONE, CT_PICKUP, 0, 0),
    FISH: (MVI_GRAVITY, CT_PUSH | CT_PDEATH, DOWN, HORIZ),
    CHICKEN: (MVI_GRAVITY, CT_PUSH | CT_PDEATH, LEFT, VERT),
    H_BOMB: (MVI_GRAVITY, CT_PUSH | CT_EXPLODE | CT_PDEATH, DOWN, HORIZ),
    V_BOMB: (MVI_GRAVITY, CT_PUSH | CT_EXPLODE | CT_PDEATH, LEFT, VERT),
    DOLL: (MVI_NONE, CT_HARDPUSH, 0, ANY),
    SWITCH: (MVI_NONE, CT_PICKUP, 0, 0),
    MAP_PIECE: (MVI_NONE, CT_PICKUP, 0, 0),
    EXIT: (MVI_NONE, CT_EXIT, 0, 0),
    TELEPORT: (MVI_NONE, CT_TELEPORT, 0, 0),
    PLAYER0: (MVI_PLAYER, CT_BLOCK, 0, 0),
    PLAYER1: (MVI_PLAYER, CT_BLOCK, 0, 0),
    CRACKED_WALL: (MVI_NONE, CT_BLOCK, 0, 0),
    SWIFT: (MVI_GRAVITY, CT_PUSH | CT_PDEATH, UP, HORIZ),
    BALLOON: (MVI_GRAVITY, CT_PUSH | CT_PDEATH, RIGHT, VERT),
    UP_BOMB: (MVI_GRAVITY, CT_PUSH | CT_EXPLODE | CT_PDEATH, UP, HORIZ),
    RIGHT_BOMB: (MVI_GRAVITY, CT_PUSH | CT_EXPLODE | CT_PDEATH, RIGHT, VERT),
    FENCE: (MVI_NONE, CT_PASS, 0, 0),
    GLASS: (MVI_NONE, CT_BLOCK, 0, 0),
    CRYSTAL: (MVI_NONE, CT_BLOCK, 0, 0),
    OBSIDIAN: (MVI_NONE, CT_BLOCK, 0, 0),
    RAM: (MVI_NONE, CT_HARDPUSH, 0, ANY),
    LEVER: (MVI_NONE, CT_PASS, 0, 0),
    PLATE: (MVI_NONE, CT_PASS, 0, 0),
    LEVER_GATE: (MVI_NONE, CT_BLOCK, 0, 0),
    PLATE_GATE: (MVI_NONE, CT_BLOCK, 0, 0),
    TURN_R: (MVI_NONE, CT_BLOCK, 0, 0),
    TURN_L: (MVI_NONE, CT_BLOCK, 0, 0),
    TURN_U: (MVI_NONE, CT_BLOCK, 0, 0),
    TURN_D: (MVI_NONE, CT_BLOCK, 0, 0),
    SPIKES: (MVI_NONE, CT_BLOCK, 0, 0),
    SUN: (MVI_NONE, CT_PICKUP, 0, 0),
    SURPRISE: (MVI_NONE, CT_PICKUP, 0, 0),
    PETARDA: (MVI_NONE, CT_HARDPUSH, 0, 0),
    FIREWORK: (MVI_NONE, CT_HARDPUSH, 0, 0),
    CUSTOM_TELEPORT: (MVI_NONE, CT_TELEPORT, 0, 0),
}

STATUS_PLAYING = "playing"
STATUS_WON = "won"
STATUS_DEAD = "dead"
STATUS_OUT_OF_MOVES = "out_of_moves"


class Move:
    __slots__ = (
        "from_x", "from_y", "from_obj", "dir",
        "to_x", "to_y", "to_obj", "moves_count", "chain", "gravity",
    )

    def __init__(self, from_x=0, from_y=0, from_obj=0, direction=0):
        self.from_x = from_x
        self.from_y = from_y
        self.from_obj = from_obj
        self.dir = direction
        self.to_x = 0
        self.to_y = 0
        self.to_obj = 0
        self.moves_count = 0
        self.chain: Optional["Move"] = None
        self.gravity = False

    def __repr__(self) -> str:
        return (
            f"Move(obj={self.from_obj} from=({self.from_x},{self.from_y}) "
            f"to=({self.to_x},{self.to_y}) dir={self.dir} n={self.moves_count})"
        )


class _Link:
    __slots__ = ("xmv", "prev", "next")

    def __init__(self, xmv: Move):
        self.xmv = xmv
        self.prev: Optional["_Link"] = None
        self.next: Optional["_Link"] = None


class _MoveList:
    def __init__(self) -> None:
        self.first: Optional[_Link] = None
        self.last: Optional[_Link] = None
        self.current: Optional[_Link] = None

    def append(self, xmv: Move) -> _Link:
        lnk = _Link(xmv)
        if self.first is None:
            self.first = self.last = self.current = lnk
            return lnk
        lnk.prev = self.last
        self.last.next = lnk
        self.last = lnk
        return lnk

    def first_(self) -> Optional[_Link]:
        self.current = self.first
        return self.current

    def cycle_next(self) -> Optional[_Link]:
        if self.current is None:
            return None
        if self.current is self.last:
            self.current = self.first
        else:
            self.current = self.current.next
        return self.current

    def unlink(self, lnk: _Link) -> Move:
        xmv = lnk.xmv
        if lnk is self.first:
            if self.first is self.last:
                self.first = self.last = self.current = None
                return xmv
            if self.current is lnk:
                self.current = lnk.next
            self.first = lnk.next
            self.first.prev = None
            return xmv
        if lnk is self.last:
            if self.current is lnk:
                self.current = self.first
            self.last = lnk.prev
            self.last.next = None
            return xmv
        tmp = lnk.next
        if self.current is lnk:
            self.current = tmp
        tmp.prev = lnk.prev
        lnk.prev.next = lnk.next
        return xmv

    def contains_coord(self, x: int, y: int, stop_at: Optional[_Link] = None) -> bool:
        tmp = self.current
        self.current = self.first
        found = False
        while self.current is not None and self.current is not stop_at:
            node: Optional[Move] = self.current.xmv
            while node is not None:
                if node.from_x == x and node.from_y == y:
                    found = True
                    break
                node = node.chain
            if found or self.current.next is None:
                break
            self.current = self.current.next
        self.current = tmp
        return found


def rows_to_grid(rows: Iterable[str]) -> bytearray:
    grid = bytearray(SIZE)
    count = 0
    for y, row in enumerate(rows):
        if y >= H:
            break
        if len(row) != W:
            raise ValueError(f"row {y} has length {len(row)}, expected {W}")
        for x, ch in enumerate(row):
            try:
                grid[y * W + x] = CHAR_TO_ICON[ch]
            except KeyError as exc:
                raise ValueError(f"unknown map character {ch!r} at ({x},{y})") from exc
        count += 1
    if count != H:
        raise ValueError(f"map has {count} rows, expected {H}")
    return grid


def grid_to_rows(grid: bytearray) -> list[str]:
    return ["".join(ICON_TO_CHAR[grid[y * W + x]] for x in range(W)) for y in range(H)]


class GameState:
    MAX_MOVES = config.MAX_MOVES

    def __init__(self, rows: Iterable[str], max_moves: int = MAX_MOVES,
                 settings: LevelSettings | None = None):
        self.initial_rows = list(rows)
        self.grid = rows_to_grid(self.initial_rows)
        self.max_moves = max_moves
        self.settings = settings if isinstance(settings, LevelSettings) else LevelSettings()

        grid = self.grid
        self.mask_total = grid.count(MASK)
        self.mask_goal = self._initial_mask_goal()
        self._triggered_messages: set[tuple[int, int]] = set()
        self.players: list[Optional[tuple[int, int]]] = [None, None]
        self.teleports: list[tuple[int, int]] = []
        self.teleport_partner: dict[tuple[int, int], tuple[int, int]] = {}
        self.teleport_entry_only: dict[tuple[int, int], bool] = {}
        self.map_pieces: list[tuple[int, int]] = []
        self._underlay: dict[int, int] = {}
        self._lever_groups: dict[int, bool] = {}
        self._open_gates: set[int] = set()
        self._pending_open_gates: list[int] = []
        for idx, icon in enumerate(grid):
            x = idx % W
            y = idx // W
            if icon == PLAYER0:
                self.players[0] = (x, y)
            elif icon == PLAYER1:
                self.players[1] = (x, y)
            elif icon in (TELEPORT, CUSTOM_TELEPORT):
                self.teleports.append((x, y))
            elif icon == MAP_PIECE:
                self.map_pieces.append((x, y))
            elif icon in DEVICE_ICONS:
                self._underlay[idx] = icon
        if self.players[0] is None or self.players[1] is None:
            raise ValueError("map must contain both shields (A and B)")
        self._build_teleport_links()
        self.dense_fog: set[tuple[int, int]] = {
            (int(x), int(y)) for x, y in self.settings.dense_fog
            if 0 <= int(x) < W and 0 <= int(y) < H
        }

        self.mask_count = self.mask_goal
        self.masks_collected = 0
        self.moves_remaining = max_moves
        self.cur = 0
        self.alive = [True, True]
        self.wall_vis = True
        self.have_map = 0
        self.sun_found = False
        self.status = STATUS_PLAYING

        self.events: list[tuple] = []
        self._undo_stack: list[tuple] = []
        self.record_history = True
        self._clear_dense_fog_near_players(emit=False)
        self._mvlist: Optional[_MoveList] = None
        self._pmv = [
            Move(self.players[0][0], self.players[0][1], PLAYER0, 0),
            Move(self.players[1][0], self.players[1][1], PLAYER1, 0),
        ]

    # ------------------------------------------------------------------
    def clone(self, *, light: bool = False) -> "GameState":
        """Copy the state.

        ``light=True`` is used by the BFS solver: undo history and event
        snapshots are skipped and read-only object lists are shared, which
        makes search clones considerably cheaper.
        """
        other = GameState.__new__(GameState)
        other.initial_rows = self.initial_rows
        other.grid = bytearray(self.grid)
        other._underlay = dict(self._underlay)
        other._lever_groups = dict(self._lever_groups)
        other._open_gates = set(self._open_gates)
        other._pending_open_gates = []
        other.max_moves = self.max_moves
        other.settings = self.settings
        other.dense_fog = set(self.dense_fog)
        other.mask_total = self.mask_total
        other.mask_goal = self.mask_goal
        other.mask_count = self.mask_count
        other._triggered_messages = set(self._triggered_messages)
        other.players = list(self.players)
        other.masks_collected = self.masks_collected
        other.moves_remaining = self.moves_remaining
        other.cur = self.cur
        other.alive = list(self.alive)
        other.wall_vis = self.wall_vis
        other.have_map = self.have_map
        other.sun_found = self.sun_found
        other.status = self.status
        other.events = []
        if light:
            other.record_history = False
            other._undo_stack = []
            other.teleports = self.teleports
            other.map_pieces = self.map_pieces
        else:
            other.record_history = self.record_history
            other._undo_stack = list(self._undo_stack)
            other.teleports = list(self.teleports)
            other.map_pieces = list(self.map_pieces)
        other.teleport_partner = dict(self.teleport_partner)
        other.teleport_entry_only = dict(self.teleport_entry_only)
        other._mvlist = None
        other._pmv = [
            Move(self._pmv[0].from_x, self._pmv[0].from_y, PLAYER0, 0),
            Move(self._pmv[1].from_x, self._pmv[1].from_y, PLAYER1, 0),
        ]
        return other

    def _initial_mask_goal(self) -> int:
        """Exit goal before any surprise is triggered.

        A configured Surprise (``X`` tile with a positive ``min_masks``
        entry) lowers the required mask count to the smallest such counter.
        Unconfigured boxes do not change the usual "all masks" goal.
        """
        counters: list[int] = []
        for x, y, count in self.settings.min_masks:
            if 0 <= x < W and 0 <= y < H and count > 0:
                if self.grid[y * W + x] == SURPRISE:
                    counters.append(int(count))
        return min(counters) if counters else self.mask_total

    @property
    def masks_required(self) -> int:
        return self.mask_goal

    def icon_at(self, x: int, y: int) -> int:
        return self.grid[y * W + x]

    def player_pos(self, p: int) -> Optional[tuple[int, int]]:
        icon = PLAYER0 + p
        try:
            idx = self.grid.index(icon)
        except ValueError:
            return None
        return idx % W, idx // W

    def masks_left(self) -> int:
        return self.mask_total - self.masks_collected

    @property
    def moves_used(self) -> int:
        return self.max_moves - self.moves_remaining

    @property
    def masks_destroyed(self) -> int:
        """Сколько масок уничтожено взрывом (не собрано).

        Считается по разнице: всего − собрано − ещё лежит на поле.
        Автоматически корректно после undo (grid восстанавливается).
        """
        return self.mask_total - self.masks_collected - self.grid.count(MASK)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack) and self.status != STATUS_WON

    def active_pos(self) -> tuple[int, int]:
        pos = self.player_pos(self.cur)
        if pos is None:
            raise RuntimeError("active player is not on the board")
        return pos

    def to_rows(self) -> list[str]:
        return grid_to_rows(self.grid)

    # ------------------------------------------------------------------
    def _snapshot(self) -> Optional[tuple]:
        if not self.record_history:
            return None
        return (
            bytes(self.grid),
            self.cur,
            self.alive[0],
            self.alive[1],
            self.masks_collected,
            self.moves_remaining,
            self.max_moves,
            self.wall_vis,
            self.have_map,
            self.status,
            dict(self._underlay),
            self.sun_found,
            self.mask_goal,
            tuple(sorted(self._triggered_messages)),
            tuple(sorted(self.dense_fog)),
            dict(self._lever_groups),
        )

    def _restore(self, snap: tuple) -> None:
        (
            grid_bytes,
            self.cur,
            alive0,
            alive1,
            self.masks_collected,
            self.moves_remaining,
            max_moves,
            self.wall_vis,
            self.have_map,
            self.status,
            underlay,
            sun_found,
            mask_goal,
            triggered_messages,
            dense_fog,
            lever_groups,
        ) = snap
        self.max_moves = int(max_moves)
        self.grid = bytearray(grid_bytes)
        self._underlay = dict(underlay)
        self._lever_groups = {
            int(k): bool(v) for k, v in dict(lever_groups).items()
        }
        self._normalize_lever_groups()
        self.mask_goal = int(mask_goal)
        self.mask_count = self.mask_goal
        self._triggered_messages = set(triggered_messages)
        self.dense_fog = set(dense_fog)
        # Undo restores the gate baseline without triggering gravity: an
        # opened gate must not start moving objects just because time went
        # backwards.
        self._open_gates = self._collect_open_gates()
        self._pending_open_gates = []
        # Undo also returns the little sun tile and the fog of war that it
        # lifted (the veil is restored by the board's fog undo stack).
        self.sun_found = sun_found
        self.alive = [alive0, alive1]
        self.events = []
        self._mvlist = None
        for p in (0, 1):
            pos = self.player_pos(p)
            if pos is not None:
                self._pmv[p].from_x, self._pmv[p].from_y = pos
                self._pmv[p].from_obj = PLAYER0 + p
                self._pmv[p].to_x = self._pmv[p].to_y = 0
                self._pmv[p].chain = None
                self._pmv[p].moves_count = 0

    def undo(self) -> bool:
        if not self._undo_stack or self.status == STATUS_WON:
            return False
        self._restore(self._undo_stack.pop())
        self.events = [("undo",)]
        return True

    def swap_map_cells(self, sx: int, sy: int, tx: int, ty: int) -> bool:
        """Swap two interior cells of the live map (in-game drag editing)."""
        if not (0 < sx < W - 1 and 0 < sy < H - 1
                and 0 < tx < W - 1 and 0 < ty < H - 1):
            return False
        if (sx, sy) == (tx, ty):
            return False
        si = sy * W + sx
        ti = ty * W + tx
        src_icon = self.grid[si]
        if src_icon == SPACE:
            return False
        dst_icon = self.grid[ti]
        self.grid[si], self.grid[ti] = dst_icon, src_icon
        self.settings = self.settings.with_swapped_cells((sx, sy), (tx, ty))

        # A visible floor device travels with its cell; a device hidden under
        # another object stays as floor terrain unless the top object is moved
        # away (handled by the SPACE restore below).
        src_dev = self._underlay.get(si, SPACE)
        dst_dev = self._underlay.get(ti, SPACE)
        src_is_dev = src_icon in DEVICE_ICONS and src_dev == src_icon
        dst_is_dev = dst_icon in DEVICE_ICONS and dst_dev == dst_icon
        if src_is_dev:
            self._underlay.pop(si, None)
        if dst_is_dev:
            self._underlay.pop(ti, None)
        if src_is_dev:
            self._underlay[ti] = src_icon
        if dst_is_dev:
            self._underlay[si] = dst_icon
        for idx in (si, ti):
            if self.grid[idx] == SPACE and idx in self._underlay:
                self.grid[idx] = self._underlay[idx]

        for p, icon in ((0, PLAYER0), (1, PLAYER1)):
            try:
                idx = self.grid.index(icon)
            except ValueError:
                self.players[p] = None
                continue
            pos = (idx % W, idx // W)
            self.players[p] = pos
            pmv = self._pmv[p]
            pmv.from_x = pmv.to_x = pos[0]
            pmv.from_y = pmv.to_y = pos[1]

        self.teleports = [
            (idx % W, idx // W) for idx, icon in enumerate(self.grid)
            if icon in (TELEPORT, CUSTOM_TELEPORT)
        ]
        self._build_teleport_links()

        def moved(pos: tuple[int, int]) -> tuple[int, int]:
            if pos == (sx, sy):
                return tx, ty
            if pos == (tx, ty):
                return sx, sy
            return pos

        self.map_pieces = [moved(pos) for pos in self.map_pieces]
        self._sync_open_gates()
        return True

    # ------------------------------------------------------------------
    # Static floor devices (levers, plates, gates, turnstiles)
    # ------------------------------------------------------------------
    def _normalize_lever_groups(self) -> None:
        for did in [k for k, v in self._lever_groups.items() if not v]:
            self._lever_groups.pop(did, None)

    @property
    def lever_on(self) -> bool:
        """Backward-compatible state of the default (ID 0) lever group."""
        return bool(self._lever_groups.get(0, False))

    @lever_on.setter
    def lever_on(self, value: bool) -> None:
        self._lever_groups.pop(0, None)
        if value:
            self._lever_groups[0] = True

    def _device_id_at(self, x: int, y: int) -> int:
        return int(self.settings.device_id_at(x, y))

    def lever_state_at(self, x: int, y: int) -> bool:
        """True when the lever group matching cell ``(x, y)`` is on."""
        if not (0 <= x < W and 0 <= y < H):
            return False
        return bool(self._lever_groups.get(self._device_id_at(x, y), False))

    def _vacate_cell(self, x: int, y: int) -> None:
        """Clear an occupied cell, restoring a floor device underneath it."""
        idx = y * W + x
        self.grid[idx] = self._underlay.get(idx, SPACE)

    def _enter_cell(self, x: int, y: int) -> None:
        """React to any actor/object entering a cell (lever toggle)."""
        idx = y * W + x
        if self._underlay.get(idx) == LEVER:
            did = self._device_id_at(x, y)
            state = not self._lever_groups.get(did, False)
            self._lever_groups.pop(did, None)
            if state:
                self._lever_groups[did] = True
            self.events.append(("lever", x, y, state))

    def _plate_pressed(self, device_id: int = 0) -> bool:
        for idx, icon in self._underlay.items():
            if icon != PLATE or self.grid[idx] == PLATE:
                continue
            if self._device_id_at(idx % W, idx // W) == int(device_id):
                return True
        return False

    def _any_plate_pressed(self) -> bool:
        for idx, icon in self._underlay.items():
            if icon == PLATE and self.grid[idx] != PLATE:
                return True
        return False

    def _gate_open(self, icon: int, device_id: int = 0) -> bool:
        if icon == LEVER_GATE:
            return bool(self._lever_groups.get(int(device_id), False))
        if icon == PLATE_GATE:
            return self._plate_pressed(int(device_id))
        return False

    def _destroy_device(self, idx: int) -> None:
        self._underlay.pop(idx, None)

    def device_at(self, x: int, y: int) -> int:
        """Static floor device under cell ``(x, y)`` or ``SPACE``."""
        return self._underlay.get(y * W + x, SPACE)

    def gate_open_at(self, x: int, y: int) -> bool:
        """True when a lever-gate or plate-gate at ``(x, y)`` is open."""
        if not (0 <= x < W and 0 <= y < H):
            return False
        dev = self._underlay.get(y * W + x, SPACE)
        if dev in (LEVER_GATE, PLATE_GATE):
            return self._gate_open(dev, self._device_id_at(x, y))
        return False

    def _collect_open_gates(self) -> set[int]:
        return {
            idx for idx, icon in self._underlay.items()
            if icon in (LEVER_GATE, PLATE_GATE)
            and self._gate_open(icon, self._device_id_at(idx % W, idx // W))
        }

    def _device_signature(self) -> tuple:
        """Dynamic device state used by render caches.

        Maps without custom identifiers keep the historical
        ``(lever_on, any_plate_pressed)`` shape; maps with IDs include every
        lever group and open gate so one group's change repaints all of it.
        """
        if not any(int(did) != 0 for _x, _y, did in self.settings.device_ids):
            return (bool(self.lever_on), bool(self._plate_pressed(0)))
        return (
            tuple(sorted(self._lever_groups.items())),
            tuple(sorted(self._collect_open_gates())),
        )

    def _sync_open_gates(self) -> None:
        current = self._collect_open_gates()
        newly_opened = current - self._open_gates
        self._open_gates = current
        if newly_opened:
            self._pending_open_gates.extend(sorted(newly_opened))

    def _resolve_opened_gates(self) -> None:
        """Wake gravity objects resting on gates that have just opened.

        A closed gate supports fish, balloons, swifts, chickens and bombs
        from any of its four sides.  When the gate opens, those objects must
        be able to start moving through it; chains opened by their motion are
        processed in the same action.
        """
        if self._mvlist is not None:
            return
        self._sync_open_gates()
        while self._pending_open_gates:
            gates = self._pending_open_gates
            self._pending_open_gates = []
            for idx in gates:
                if idx not in self._open_gates:
                    continue
                gx, gy = idx % W, idx // W
                specs = (
                    (gx, gy - 1, DOWN),
                    (gx, gy + 1, UP),
                    (gx - 1, gy, RIGHT),
                    (gx + 1, gy, LEFT),
                )
                for nx, ny, gdir in specs:
                    if 0 <= nx < W and 0 <= ny < H:
                        chain = self._create_gravity_chain_xydir(nx, ny, gdir)
                        if chain is not None:
                            self._move_gravity_process(chain)
            self._sync_open_gates()

    # ------------------------------------------------------------------
    def _move_object_init(self, mv: Move) -> int:
        grid = self.grid
        mv.to_x = mv.from_x + DELTA_X[mv.dir]
        mv.to_y = mv.from_y + DELTA_Y[mv.dir]
        ti = mv.to_y * W + mv.to_x
        fi = mv.from_y * W + mv.from_x
        mv.from_obj = grid[fi]
        mv.to_obj = grid[ti]
        from_obj = mv.from_obj
        to = mv.to_obj

        # A turnstile is a one-way cell: once on it, you can only continue
        # in the direction of its arrow and cannot turn back.
        under_from = self._underlay.get(fi)
        if under_from in TURN_DIR and mv.dir != TURN_DIR[under_from]:
            return CT_BLOCK

        # Extended solid barriers / destructible fences / hazards.
        if to in (WALL, CRACKED_WALL):
            return CT_BLOCK
        if to == FENCE:
            return CT_BLOCK if from_obj in (DOLL, PETARDA, FIREWORK) else CT_PASS
        if to == CRYSTAL:
            # Resting or just-pushed objects are held like by a shield: the
            # crystal stays intact.  A gravity mover that already travelled
            # in this action smashes into it and breaks it like a fence
            # (without detonating bombs).  The shield itself and sliders are
            # simply blocked; the stone idol still breaks it.
            if from_obj == RAM:
                return CT_PASS
            if from_obj in GRAVITY_MOVERS and mv.moves_count > 0:
                return CT_PASS
            return CT_BLOCK
        if to == OBSIDIAN:
            # Dark crystal: holds resting or pushed objects exactly like the
            # ordinary crystal.  Only the stone idol and bombs that are
            # already travelling break through it; fish, birds and all other
            # movers just stop against it and leave it intact.
            if from_obj == RAM:
                return CT_PASS
            if from_obj in BOMB_ICONS and mv.moves_count > 0:
                return CT_PASS
            return CT_BLOCK
        if to == GLASS:
            if from_obj == RAM:
                return CT_PASS
            return CT_PASS if (mv.gravity and from_obj in GRAVITY_MOVERS) else CT_BLOCK
        if to == SPIKES:
            return CT_DESTROY
        if to == PETARDA:
            if from_obj in (PLAYER0, PLAYER1):
                return CT_HARDPUSH
            if from_obj in GRAVITY_MOVERS:
                return CT_EXPLODE
            return CT_BLOCK
        # Any explosive (gravity bomb or sliding petarda/firework) or any
        # active moving object that runs into a firework makes it detonate.
        # Gravity movers that did not move in this action (moves_count == 0)
        # only rest against it and are filtered out by the caller.
        if to == FIREWORK and (from_obj in GRAVITY_MOVERS
                               or from_obj in EXPLOSIVE_ICONS):
            return CT_EXPLODE
        if to in TURN_DIR:
            return CT_PASS if TURN_DIR[to] == mv.dir else CT_BLOCK
        if to in (LEVER, PLATE):
            return CT_PASS
        if to in (LEVER_GATE, PLATE_GATE):
            return (CT_PASS if self._gate_open(
                to, self._device_id_at(mv.to_x, mv.to_y)
            ) else CT_BLOCK)
        # The stone idol smashes force fields just like the self-moving
        # gravity objects do (in any direction of its slide).
        if from_obj == RAM and to in (H_FIELD, V_FIELD):
            return CT_PASS

        _, cont, _, cont_dir = ACTIONS[to]
        if cont == CT_BLOCK or cont == CT_PASS:
            return cont
        if from_obj in (DOLL, PETARDA, FIREWORK):
            return CT_BLOCK
        if cont == CT_FILTER:
            return CT_PASS if (cont_dir & mv.dir) else CT_BLOCK
        if ACTIONS[from_obj][0] == MVI_PLAYER:
            if cont in (CT_EXIT, CT_PICKUP, CT_HARDPUSH, CT_TELEPORT):
                return cont
            if cont & CT_PUSH:
                return CT_PUSH if (cont_dir & mv.dir) else CT_BLOCK
            return CT_ERROR
        return CT_EXPLODE if (cont & CT_EXPLODE) else CT_BLOCK

    def _create_gravity_chain_xydir(self, x: int, y: int, direction: int) -> Optional[Move]:
        head: Optional[Move] = None
        tail: Optional[Move] = None
        grid = self.grid
        while True:
            icon = grid[y * W + x]
            mvini, _, mvi_dir, _ = ACTIONS[icon]
            if mvini != MVI_GRAVITY or mvi_dir != direction:
                return head
            node = Move(x, y, icon, direction)
            node.gravity = True
            if head is None:
                head = node
            if tail is not None:
                tail.chain = node
            tail = node
            if direction == DOWN:
                y -= 1
            elif direction == UP:
                y += 1
            elif direction == LEFT:
                x += 1
            else:
                x -= 1

    def _create_gravity_chain(self, x: int, y: int, direction: int) -> Optional[Move]:
        return self._create_gravity_chain_xydir(x, y, direction)

    def _move_unchain_blocked_bomb(self, lnk: _Link) -> Optional[Move]:
        xmv: Optional[Move] = lnk.xmv
        if xmv.moves_count == 0:
            return None
        while xmv is not None:
            if xmv.from_obj in BOMB_ICONS:
                nxt = xmv.chain
                if nxt is not None:
                    xmv.chain = None
                    lnk.xmv = nxt
                    return nxt
                return None
            xmv = xmv.chain
        return None

    # ------------------------------------------------------------------
    def _spawn_chains_after_vacated(self, ml: _MoveList, x: int, y: int,
                                     moved_dir: int) -> None:
        """Wake gravity chains that can move into the freshly vacated cell.

        All four directions are checked: besides perpendicular movers an
        opposite-direction mover (e.g. a swift flying right into a cell just
        vacated by a chicken running left) can enter the hole as well.
        """
        specs = (
            (x, y - 1, DOWN),
            (x, y + 1, UP),
            (x + 1, y, LEFT),
            (x - 1, y, RIGHT),
        )
        for nx, ny, gdir in specs:
            if 0 <= nx < W and 0 <= ny < H:
                if ml.contains_coord(nx, ny, None):
                    continue
                new_chain = self._create_gravity_chain_xydir(nx, ny, gdir)
                if new_chain is not None:
                    ml.append(new_chain)

    def _move_gravity_process(self, head: Move) -> None:
        ml = _MoveList()
        self._mvlist = ml
        ml.append(head)
        ml.first_()
        events = self.events
        grid = self.grid

        while ml.current is not None:
            xmv = ml.current.xmv
            cmv: Optional[Move] = xmv
            while cmv is not None:
                cmv_next = cmv.chain
                cont = self._move_object_init(cmv)
                if (cont == CT_EXPLODE and cmv.to_obj == FIREWORK
                        and cmv.moves_count == 0):
                    cont = CT_BLOCK
                if ACTIONS[cmv.to_obj][0] == MVI_PLAYER and cmv.moves_count > 0:
                    self._player_death(cmv.to_obj, cmv.to_x, cmv.to_y)
                    cont = CT_PASS

                if cont == CT_DESTROY:
                    # Spikes destroy the moving object without letting it enter.
                    events.append(("spikes_destroy", cmv.from_obj,
                                   cmv.from_x, cmv.from_y, cmv.to_x, cmv.to_y))
                    old_x, old_y = cmv.from_x, cmv.from_y
                    self._vacate_cell(old_x, old_y)
                    if cmv.chain is not None:
                        # Only the leading object is destroyed; the rest of
                        # the chain keeps moving into the freed cell and is
                        # consumed by the spikes one by one as well.
                        nxt_node = cmv.chain
                        cmv.chain = None
                        ml.current.xmv = nxt_node
                        self._spawn_chains_after_vacated(ml, old_x, old_y,
                                                         cmv.dir)
                        cmv = xmv = nxt_node
                    else:
                        self._spawn_chains_after_vacated(ml, old_x, old_y,
                                                         cmv.dir)
                        tmplnk = ml.current
                        nxt = ml.cycle_next()
                        if nxt is not None and nxt is not tmplnk:
                            cmv = xmv = ml.current.xmv
                        else:
                            cmv = xmv = None
                        ml.unlink(tmplnk)
                elif cont == CT_EXPLODE:
                    if cmv.to_obj == PETARDA:
                        self._explode_petarda(ml.current, cmv)
                    elif cmv.to_obj == FIREWORK:
                        self._explode_firework(cmv.to_x, cmv.to_y, cmv.dir)
                        if cmv.chain is not None:
                            ml.current.xmv = cmv.chain
                        else:
                            ml.unlink(ml.current)
                    else:
                        self._explode_process_detonator(ml.current)
                    cmv = cmv_next
                elif cont == CT_PASS:
                    tmpx, tmpy = cmv.from_x, cmv.from_y
                    icon = cmv.from_obj
                    destroyed = cmv.to_obj
                    self._vacate_cell(tmpx, tmpy)
                    grid[cmv.to_y * W + cmv.to_x] = icon
                    events.append(("move", icon, tmpx, tmpy, cmv.to_x, cmv.to_y))
                    if destroyed in (H_FIELD, V_FIELD):
                        events.append(("field_destroyed", cmv.to_x, cmv.to_y, destroyed))
                    elif destroyed == FENCE:
                        events.append(("fence_destroyed", cmv.to_x, cmv.to_y))
                    elif destroyed == GLASS:
                        events.append(("glass_destroyed", cmv.to_x, cmv.to_y))
                    elif destroyed == CRYSTAL:
                        events.append(("crystal_destroyed", cmv.to_x, cmv.to_y))
                    elif destroyed == OBSIDIAN:
                        events.append(("obsidian_destroyed", cmv.to_x, cmv.to_y))
                    self._enter_cell(cmv.to_x, cmv.to_y)
                    cmv.from_x = cmv.to_x
                    cmv.from_y = cmv.to_y
                    cmv.moves_count += 1

                    if cmv_next is not None:
                        cmv = cmv_next
                    else:
                        self._spawn_chains_after_vacated(ml, tmpx, tmpy, cmv.dir)
                        ml.cycle_next()
                        if ml.current is not None:
                            cmv = ml.current.xmv
                            xmv = cmv
                        else:
                            cmv = None
                else:
                    newx = self._move_unchain_blocked_bomb(ml.current)
                    if newx is not None:
                        xmv = cmv = newx
                    else:
                        tmplnk = ml.current
                        nxt = ml.cycle_next()
                        if nxt is not None and nxt is not tmplnk:
                            cmv = xmv = ml.current.xmv
                        else:
                            cmv = xmv = None
                        ml.unlink(tmplnk)
        self._mvlist = None

    def _player_death(self, icon: int, x: int, y: int) -> None:
        p = icon - PLAYER0
        if p not in (0, 1):
            return
        self.alive[p] = False
        self.players[p] = None
        if p == self.cur and self.alive[1 - p]:
            self.cur = 1 - p
        self.events.append(("death", p, x, y))

    def _toggle_walls(self, x: int, y: int) -> None:
        self.wall_vis = not self.wall_vis
        self.events.append(("toggle", self.wall_vis, x, y))

    # ------------------------------------------------------------------
    def _explode_firework(self, fx: int, fy: int, direction: int) -> None:
        """Firework blast: own cell + 1 up/down/left/right.

        Other explosives caught in the cross (including bombs) are simply
        destroyed and do not detonate themselves.  Shields in the cross die.
        """
        grid = self.grid
        cells: list[tuple[int, int, int]] = []
        cleared: list[tuple[int, int]] = []
        dead: list[int] = []
        blast = ((fx, fy), (fx, fy - 1), (fx, fy + 1),
                 (fx - 1, fy), (fx + 1, fy))
        for bx, by in blast:
            if bx <= 0 or bx > W - 2 or by <= 0 or by > H - 2:
                continue
            idx = by * W + bx
            icon = grid[idx]
            self._destroy_device(idx)
            grid[idx] = SPACE
            cells.append((bx, by, icon))
            cleared.append((bx, by))
            if icon in (PLAYER0, PLAYER1):
                dead.append(icon)
            elif icon == SWITCH:
                self._toggle_walls(bx, by)
            elif icon == MASK:
                self.events.append(("mask_destroyed", bx, by))
            elif icon == SURPRISE:
                self._activate_surprise(bx, by)
            elif icon == CRYSTAL:
                self.events.append(("crystal_destroyed", bx, by))
            elif icon == OBSIDIAN:
                self.events.append(("obsidian_destroyed", bx, by))
        self.events.append((
            "explode", FIREWORK, fx, fy, tuple(cells), direction,
        ))
        if dead:
            for icon in dead[:2]:
                self._player_death(icon, fx, fy)
            for p in (0, 1):
                if not self.alive[p]:
                    self.players[p] = None
        specs: list[tuple[int, int, int]] = []
        for cx, cy in cleared:
            specs.extend((
                (cx, cy - 1, DOWN),
                (cx, cy + 1, UP),
                (cx - 1, cy, RIGHT),
                (cx + 1, cy, LEFT),
            ))
        self._spawn_blast_chains(specs)

    def _explode_petarda(self, detlnk: _Link, detmv: Move) -> None:
        """Petarda blast: only its own cell and the object that hit it."""
        px, py = detmv.to_x, detmv.to_y
        ax, ay = detmv.from_x, detmv.from_y
        attacker = detmv.from_obj
        # The attacking moving object is consumed (not left behind).
        self._vacate_cell(ax, ay)
        pidx = py * W + px
        self._destroy_device(pidx)
        self.grid[pidx] = SPACE
        self.events.append((
            "explode", PETARDA, px, py, ((px, py, PETARDA),), detmv.dir,
        ))
        if detmv.chain is not None:
            detlnk.xmv = detmv.chain
        else:
            self._mvlist.unlink(detlnk)
        # Sanity: the attacker tile is gone from the origin cell as well.
        if self.icon_at(ax, ay) == attacker and attacker not in (PLAYER0, PLAYER1):
            self.grid[ay * W + ax] = SPACE
        # Movers resting on the petarda (or on the consumed attacker) lose
        # their support and must continue moving in the same action.
        specs: list[tuple[int, int, int]] = []
        for cx, cy in ((px, py), (ax, ay)):
            specs.extend((
                (cx, cy - 1, DOWN),
                (cx, cy + 1, UP),
                (cx - 1, cy, RIGHT),
                (cx + 1, cy, LEFT),
            ))
        self._spawn_blast_chains(specs)

    def _explode_process_detonator(self, detlnk: _Link | None,
                                   detmv: Move | None = None
                                   ) -> list[tuple[int, int, int]]:
        if detmv is None:
            detmv = detlnk.xmv
        bombx, bomby = detmv.to_x, detmv.to_y
        bomb = self.grid[bomby * W + bombx]
        exp_x = [detmv.from_x, bombx, 0, 0]
        exp_y = [detmv.from_y, bomby, 0, 0]
        exp = [True, True, True, True]
        detdir = detmv.dir

        if bomb in HORIZONTAL_BOMBS:
            exp_x[2] = bombx - 1
            exp_y[2] = bomby
            if detdir == LEFT:
                exp[3] = False
            else:
                exp_x[3] = bombx + 1
                exp_y[3] = bomby
        elif bomb in VERTICAL_BOMBS:
            if detdir == DOWN:
                exp[2] = False
            else:
                exp_x[2] = bombx
                exp_y[2] = bomby - 1
            exp_x[3] = bombx
            exp_y[3] = bomby + 1
        else:
            return []

        cells: list[tuple[int, int, int]] = []
        cleared: list[tuple[int, int]] = []
        dead: list[int] = []
        seen: set[int] = set()
        for i in range(4):
            if not exp[i]:
                continue
            x, y = exp_x[i], exp_y[i]
            if x <= 0 or x > W - 2 or y <= 0 or y > H - 2:
                continue
            idx = y * W + x
            if idx in seen:
                continue
            seen.add(idx)
            icon = self.grid[idx]
            self._destroy_device(idx)
            self.grid[idx] = SPACE
            cells.append((x, y, icon))
            cleared.append((x, y))
            if ACTIONS[icon][0] == MVI_PLAYER:
                dead.append(icon)
            elif icon == SWITCH:
                self._toggle_walls(x, y)
            elif icon == MASK:
                self.events.append(("mask_destroyed", x, y))
            elif icon == SURPRISE:
                self._activate_surprise(x, y)
            elif icon == CRYSTAL:
                self.events.append(("crystal_destroyed", x, y))
            elif icon == OBSIDIAN:
                self.events.append(("obsidian_destroyed", x, y))

        self.events.append(("explode", bomb, bombx, bomby, tuple(cells), detdir))

        if dead:
            for icon in dead[:2]:
                self._player_death(icon, bombx, bomby)
            for p in (0, 1):
                if not self.alive[p]:
                    self.players[p] = None

        if detlnk is not None:
            if detmv.chain is not None:
                detlnk.xmv = detmv.chain
            else:
                self._mvlist.unlink(detlnk)

        # Every cleared cell may now be entered by any gravity object from any
        # of its four sides (falling, rising, running left or flying right).
        specs: list[tuple[int, int, int]] = []
        for cx, cy in cleared:
            specs.extend((
                (cx, cy - 1, DOWN),
                (cx, cy + 1, UP),
                (cx - 1, cy, RIGHT),
                (cx + 1, cy, LEFT),
            ))
        if detlnk is None:
            # Standalone blast (e.g. pushed idol hit a bomb): let the caller
            # place the shield first, then wake falling chains.
            return specs
        self._spawn_blast_chains(specs)
        return []

    def _spawn_blast_chains(self, specs: Iterable[tuple[int, int, int]]) -> None:
        """Wake gravity movers next to cells cleared by an explosion.

        Inside an active gravity chain the new chains are appended to the
        current move list.  When an explosion happens outside gravity
        processing (e.g. a pushed firework or petarda), start standalone
        gravity chains instead of silently dropping them.
        """
        ml = self._mvlist
        if ml is None:
            for cx, cy, direction in specs:
                if 0 < cx < W - 1 and 0 < cy < H - 1:
                    chain = self._create_gravity_chain_xydir(cx, cy, direction)
                    if chain is not None:
                        self._move_gravity_process(chain)
            return
        for cx, cy, direction in specs:
            if 0 < cx < W - 1 and 0 < cy < H - 1:
                if not ml.contains_coord(cx, cy, None):
                    chain = self._create_gravity_chain_xydir(cx, cy, direction)
                    if chain is not None:
                        ml.append(chain)

    def _wake_perpendicular_movers(self, x: int, y: int, moved_dir: int) -> None:
        """Wake gravity chains that can move into a vacated cell after an
        object disappears (spikes, wall break, doll sliding away)."""
        specs = (
            (x, y - 1, DOWN),
            (x, y + 1, UP),
            (x + 1, y, LEFT),
            (x - 1, y, RIGHT),
        )
        for nx, ny, gdir in specs:
            if 0 <= nx < W and 0 <= ny < H:
                chain = self._create_gravity_chain_xydir(nx, ny, gdir)
                if chain is not None:
                    self._move_gravity_process(chain)

    # ------------------------------------------------------------------
    def _slide_doll(self, omv: Move) -> None:
        """Continue sliding a pushed doll/petarda/firework until blocked."""
        grid = self.grid
        obj = omv.from_obj
        while True:
            if obj == FIREWORK:
                tx = omv.from_x + DELTA_X[omv.dir]
                ty = omv.from_y + DELTA_Y[omv.dir]
                if 0 <= tx < W and 0 <= ty < H:
                    if grid[ty * W + tx] in FIREWORK_TRIGGERS:
                        self._explode_firework(omv.from_x, omv.from_y,
                                               omv.dir)
                        return
            elif obj == PETARDA:
                tx = omv.from_x + DELTA_X[omv.dir]
                ty = omv.from_y + DELTA_Y[omv.dir]
                if (0 <= tx < W and 0 <= ty < H
                        and grid[ty * W + tx] == FIREWORK):
                    self._explode_firework(tx, ty, omv.dir)
                    return
            res = self._move_object_init(omv)
            if res == CT_PASS:
                nx, ny = omv.to_x, omv.to_y
                destroyed = omv.to_obj
                self._vacate_cell(omv.from_x, omv.from_y)
                grid[ny * W + nx] = obj
                self.events.append(("move", obj, omv.from_x, omv.from_y, nx, ny))
                if destroyed == FENCE:
                    self.events.append(("fence_destroyed", nx, ny))
                elif destroyed == CRYSTAL:
                    self.events.append(("crystal_destroyed", nx, ny))
                elif destroyed == OBSIDIAN:
                    self.events.append(("obsidian_destroyed", nx, ny))
                self._enter_cell(nx, ny)
                omv.from_x, omv.from_y = nx, ny
            elif res == CT_DESTROY:
                self.events.append(("spikes_destroy", obj, omv.from_x, omv.from_y,
                                    omv.to_x, omv.to_y))
                old_x, old_y = omv.from_x, omv.from_y
                self._vacate_cell(old_x, old_y)
                if obj == PETARDA:
                    self._petarda_fizzle(old_x, old_y, omv.dir)
                self._wake_perpendicular_movers(old_x, old_y, omv.dir)
                return
            else:
                return

    def _petarda_fizzle(self, x: int, y: int, direction: int) -> None:
        """Petarda destroyed without an attacker (e.g. pushed into spikes)."""
        self.events.append((
            "explode", PETARDA, x, y, ((x, y, PETARDA),), direction,
        ))

    def _is_border_cell(self, x: int, y: int) -> bool:
        return x <= 0 or y <= 0 or x >= W - 1 or y >= H - 1

    def _move_hard_push_ram(self, pmv: Move) -> bool:
        """Push the stone idol; it slides, breaks destructibles and shatters walls."""
        grid = self.grid
        ram_x0, ram_y0 = pmv.to_x, pmv.to_y
        omv = Move(ram_x0, ram_y0, 0, pmv.dir)
        moved = False
        wake_cells: list[tuple[int, int]] = []
        blast_specs: list[tuple[int, int, int]] = []
        while True:
            res = self._move_object_init(omv)
            if res == CT_PASS:
                nx, ny = omv.to_x, omv.to_y
                destroyed = omv.to_obj
                self._vacate_cell(omv.from_x, omv.from_y)
                grid[ny * W + nx] = RAM
                self.events.append(("move", RAM, omv.from_x, omv.from_y, nx, ny))
                if destroyed in (H_FIELD, V_FIELD):
                    self.events.append(("field_destroyed", nx, ny, destroyed))
                elif destroyed == FENCE:
                    self.events.append(("fence_destroyed", nx, ny))
                elif destroyed == GLASS:
                    self.events.append(("glass_destroyed", nx, ny))
                elif destroyed == CRYSTAL:
                    self.events.append(("crystal_destroyed", nx, ny))
                elif destroyed == OBSIDIAN:
                    self.events.append(("obsidian_destroyed", nx, ny))
                if destroyed in (H_FIELD, V_FIELD, FENCE, GLASS, CRYSTAL,
                                 OBSIDIAN):
                    if (nx, ny) not in wake_cells:
                        wake_cells.append((nx, ny))
                self._enter_cell(nx, ny)
                omv.from_x, omv.from_y = nx, ny
                moved = True
                continue
            if res == CT_EXPLODE and omv.to_obj in BOMB_ICONS:
                # The idol triggers a bomb: the explosion consumes the idol
                # and bomb; the shield still advances into the idol's old cell.
                blast_specs = self._explode_process_detonator(None, omv)
                moved = True
                break
            if res == CT_DESTROY:
                self.events.append(("spikes_destroy", RAM, omv.from_x, omv.from_y,
                                    omv.to_x, omv.to_y))
                self._vacate_cell(omv.from_x, omv.from_y)
                self._wake_perpendicular_movers(omv.from_x, omv.from_y, pmv.dir)
                moved = True
                break
            tx, ty = omv.to_x, omv.to_y
            target = omv.to_obj
            if target in (WALL, CRACKED_WALL) and not self._is_border_cell(tx, ty):
                ti = ty * W + tx
                if target == WALL:
                    grid[ti] = CRACKED_WALL
                    self.events.append(("wall_cracked", tx, ty))
                else:
                    grid[ti] = SPACE
                    self.events.append(("wall_broken", tx, ty))
                    if (tx, ty) not in wake_cells:
                        wake_cells.append((tx, ty))
                self._vacate_cell(omv.from_x, omv.from_y)
                self._wake_perpendicular_movers(omv.from_x, omv.from_y, pmv.dir)
                moved = True
                break
            # Anything else (border, another object, closed gate...) stops
            # the idol.  A push that cannot move it even one step fails.
            if not moved:
                return False
            break

        # The shield moves into the idol's original cell.
        self._vacate_cell(pmv.from_x, pmv.from_y)
        grid[ram_y0 * W + ram_x0] = pmv.from_obj
        self.events.append(("move", pmv.from_obj, pmv.from_x, pmv.from_y,
                            ram_x0, ram_y0))
        self._enter_cell(ram_x0, ram_y0)
        if blast_specs:
            self._spawn_blast_chains(blast_specs)
        self._process_old_pos(pmv)
        self.players[self.cur] = (ram_x0, ram_y0)
        pmv.from_obj = pmv.to_obj
        pmv.from_x, pmv.from_y = ram_x0, ram_y0
        # Support tiles smashed by the idol release any movers resting on
        # them; wake them after the idol/shield movement has settled.
        for wx, wy in wake_cells:
            if (wx, wy) == (omv.from_x, omv.from_y):
                continue
            self._wake_perpendicular_movers(wx, wy, pmv.dir)
        return True

    def _pushed_process_new_pos(self, omv: Move) -> None:
        if omv.from_obj not in (DOLL, PETARDA, FIREWORK):
            omv.dir = ACTIONS[omv.from_obj][2]
        omv.from_x, omv.from_y = omv.to_x, omv.to_y
        if omv.from_obj in (DOLL, PETARDA, FIREWORK):
            self._slide_doll(omv)
            return
        if omv.from_obj == RAM:
            return
        omv.gravity = True
        res = self._move_object_init(omv)
        if res == CT_EXPLODE and omv.to_obj == FIREWORK:
            self._explode_firework(omv.to_x, omv.to_y, omv.dir)
        elif res == CT_PASS:
            chain = self._create_gravity_chain(omv.from_x, omv.from_y, omv.dir)
            if chain is not None:
                self._move_gravity_process(chain)
        elif res == CT_DESTROY:
            self.events.append(("spikes_destroy", omv.from_obj,
                                omv.from_x, omv.from_y, omv.to_x, omv.to_y))
            self._vacate_cell(omv.from_x, omv.from_y)

    def _process_push(self, pmv: Move) -> bool:
        omv = Move(pmv.to_x, pmv.to_y, 0, pmv.dir)
        res = self._move_object_init(omv)
        obj = omv.from_obj
        if obj == FIREWORK and omv.to_obj in FIREWORK_TRIGGERS:
            self._explode_firework(omv.from_x, omv.from_y, omv.dir)
            return True
        if (res == CT_EXPLODE and omv.to_obj == FIREWORK
                and (obj in GRAVITY_MOVERS or obj in EXPLOSIVE_ICONS)):
            self._explode_firework(omv.to_x, omv.to_y, omv.dir)
            return True
        if obj == RAM:
            return self._move_hard_push_ram(pmv)

        grid = self.grid
        if res == CT_DESTROY:
            # Pushed object is destroyed by spikes; the shield steps into its cell.
            self.events.append(("spikes_destroy", obj, omv.from_x, omv.from_y,
                                omv.to_x, omv.to_y))
            if obj == PETARDA:
                self._petarda_fizzle(omv.from_x, omv.from_y, omv.dir)
            self._vacate_cell(omv.from_x, omv.from_y)
            self._vacate_cell(pmv.from_x, pmv.from_y)
            grid[pmv.to_y * W + pmv.to_x] = pmv.from_obj
            self.events.append(("move", pmv.from_obj, pmv.from_x, pmv.from_y,
                                pmv.to_x, pmv.to_y))
            self._enter_cell(pmv.to_x, pmv.to_y)
            self._process_old_pos(pmv)
            self.players[self.cur] = (pmv.to_x, pmv.to_y)
            pmv.from_obj = pmv.to_obj
            pmv.from_x, pmv.from_y = pmv.to_x, pmv.to_y
            return True
        if res != CT_PASS:
            return False

        destroyed = omv.to_obj
        self._vacate_cell(omv.from_x, omv.from_y)
        grid[omv.to_y * W + omv.to_x] = obj
        self.events.append(("move", obj, omv.from_x, omv.from_y, omv.to_x, omv.to_y))
        if destroyed in (H_FIELD, V_FIELD):
            self.events.append(("field_destroyed", omv.to_x, omv.to_y, destroyed))
        elif destroyed == FENCE:
            self.events.append(("fence_destroyed", omv.to_x, omv.to_y))
        elif destroyed == CRYSTAL:
            self.events.append(("crystal_destroyed", omv.to_x, omv.to_y))
        elif destroyed == OBSIDIAN:
            self.events.append(("obsidian_destroyed", omv.to_x, omv.to_y))
        self._enter_cell(omv.to_x, omv.to_y)
        self._vacate_cell(pmv.from_x, pmv.from_y)
        grid[pmv.to_y * W + pmv.to_x] = pmv.from_obj
        self.events.append(("move", pmv.from_obj, pmv.from_x, pmv.from_y, pmv.to_x, pmv.to_y))
        self._enter_cell(pmv.to_x, pmv.to_y)

        omv.from_x, omv.from_y = omv.to_x, omv.to_y
        pusher = pmv.from_obj
        pusher_idx = pusher - PLAYER0 if pusher in (PLAYER0, PLAYER1) else None
        self._pushed_process_new_pos(omv)
        self._process_old_pos(pmv)
        if pusher_idx is None or (self.alive[pusher_idx]
                                  and self.cur == pusher_idx):
            self.players[self.cur] = (pmv.to_x, pmv.to_y)
        pmv.from_obj = pmv.to_obj
        pmv.from_x, pmv.from_y = pmv.to_x, pmv.to_y
        return True

    def _process_old_pos(self, pmv: Move) -> None:
        # A vacated cell lets any adjacent gravity object move into it.
        if pmv.dir & HORIZ:
            specs = (
                (pmv.from_x, pmv.from_y - 1, DOWN),
                (pmv.from_x + 1, pmv.from_y, LEFT),
                (pmv.from_x, pmv.from_y + 1, UP),
                (pmv.from_x - 1, pmv.from_y, RIGHT),
            )
        else:
            specs = (
                (pmv.from_x + 1, pmv.from_y, LEFT),
                (pmv.from_x, pmv.from_y - 1, DOWN),
                (pmv.from_x, pmv.from_y + 1, UP),
                (pmv.from_x - 1, pmv.from_y, RIGHT),
            )
        for x, y, gdir in specs:
            if 0 <= x < W and 0 <= y < H:
                chain = self._create_gravity_chain_xydir(x, y, gdir)
                if chain is not None:
                    self._move_gravity_process(chain)

    # ------------------------------------------------------------------
    def _clear_dense_fog_near_players(self, emit: bool = True) -> bool:
        """Reveal dense fog in the 3x3 area around every living shield."""
        if not self.dense_fog:
            return False
        cleared: set[tuple[int, int]] = set()
        for p in (0, 1):
            if not self.alive[p]:
                continue
            pos = self.player_pos(p)
            if pos is None:
                continue
            px, py = pos
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    cell = (px + dx, py + dy)
                    if cell in self.dense_fog:
                        cleared.add(cell)
        if not cleared:
            return False
        for x, y in sorted(cleared):
            self.dense_fog.discard((x, y))
            if emit:
                self.events.append(("dense_fog_cleared", x, y))
        return True

    def _activate_surprise(self, x: int, y: int) -> None:
        """Configured Surprise raises the mask goal and/or adjusts moves."""
        count = self.settings.min_masks_at(x, y)
        extra = self.settings.extra_moves_at(x, y)
        mask_count = (int(count)
                      if count is not None and int(count) > 0 else None)
        extra_moves = (int(extra)
                       if extra is not None and int(extra) != 0 else 0)
        if mask_count is None and extra_moves == 0:
            return
        if mask_count is not None:
            self.mask_goal = self.mask_total
            self.mask_count = self.mask_goal
        if extra_moves > 0:
            self.moves_remaining += extra_moves
            self.max_moves += extra_moves
        elif extra_moves < 0:
            # A negative value is a penalty: only the remaining moves are
            # reduced (the level's move limit stays the same), never below 0.
            self.moves_remaining = max(0, self.moves_remaining + extra_moves)
        if extra_moves != 0:
            self.events.append(("surprise", x, y, mask_count, extra_moves))
        else:
            self.events.append(("surprise", x, y, mask_count))

    def _trigger_message(self, x: int, y: int) -> None:
        if not (0 <= x < W and 0 <= y < H):
            return
        key = (x, y)
        if key in self._triggered_messages:
            return
        text = self.settings.message_at(x, y)
        if not text:
            return
        self._triggered_messages.add(key)
        self.events.append(("message", x, y, text))

    def _trigger_messages_from_events(self) -> None:
        """Convert hit/destruction events into one-shot popup messages."""
        for ev in list(self.events):
            if not ev:
                continue
            kind = ev[0]
            if kind in ("mask_destroyed", "wall_cracked", "wall_broken",
                        "fence_destroyed", "glass_destroyed", "field_destroyed",
                        "crystal_destroyed", "obsidian_destroyed"):
                self._trigger_message(ev[1], ev[2])
            elif kind == "toggle":
                self._trigger_message(ev[2], ev[3])
            elif kind == "lever":
                self._trigger_message(ev[1], ev[2])
            elif kind == "collect":
                self._trigger_message(ev[2], ev[3])
            elif kind == "surprise":
                self._trigger_message(ev[1], ev[2])
            elif kind == "move":
                self._trigger_message(ev[4], ev[5])
            elif kind == "teleport":
                self._trigger_message(ev[2], ev[3])
                self._trigger_message(ev[4], ev[5])
            elif kind == "teleport_fail":
                self._trigger_message(ev[2], ev[3])
            elif kind == "spikes_destroy":
                self._trigger_message(ev[4], ev[5])
            elif kind == "death":
                self._trigger_message(ev[2], ev[3])
            elif kind == "won":
                self._trigger_message(ev[4], ev[5])
            elif kind == "explode":
                for cell in ev[4]:
                    self._trigger_message(cell[0], cell[1])

    def _process_collect(self, pmv: Move) -> None:
        to = pmv.to_obj
        x, y = pmv.to_x, pmv.to_y
        if to == MASK:
            self.masks_collected += 1
            self.grid[y * W + x] = SPACE
            self.events.append(("collect", "mask", x, y))
        elif to == MAP_PIECE:
            for i, pos in enumerate(self.map_pieces):
                if pos == (x, y):
                    self.have_map |= 1 << i
                    break
            self.events.append(("collect", "map", x, y))
        elif to == SWITCH:
            self._toggle_walls(x, y)
        elif to == SUN:
            self.sun_found = True
            self.grid[y * W + x] = SPACE
            self.events.append(("collect", "sun", x, y))
            if self.dense_fog:
                for fx, fy in sorted(self.dense_fog):
                    self.events.append(("dense_fog_cleared", fx, fy))
                self.dense_fog.clear()
        elif to == SURPRISE:
            self.grid[y * W + x] = SPACE
            self.events.append(("collect", "surprise", x, y))
            self._activate_surprise(x, y)

    def _build_teleport_links(self) -> None:
        """Pair classic T pads as one fixed pair; pair P pads by numeric ID."""
        self.teleport_partner = {}
        self.teleport_entry_only = {}
        classic: list[tuple[int, int]] = []
        groups: dict[tuple[str, int], list[tuple[int, int]]] = {}
        for pos in self.teleports:
            x, y = pos
            icon = self.grid[y * W + x]
            if icon == CUSTOM_TELEPORT:
                tid, only = self.settings.teleport_at(x, y)
                tid = max(0, int(tid))
                self.teleport_entry_only[pos] = bool(only)
                groups.setdefault(("P", tid), []).append(pos)
            else:
                self.teleport_entry_only[pos] = False
                classic.append(pos)
        if len(classic) == 2:
            a, b = classic
            self.teleport_partner[a] = b
            self.teleport_partner[b] = a
        for members in groups.values():
            if len(members) == 2:
                a, b = members[0], members[1]
                self.teleport_partner[a] = b
                self.teleport_partner[b] = a

    def _teleport_index(self, x: int, y: int) -> int:
        for i, pos in enumerate(self.teleports):
            if pos == (x, y):
                return i
        return 99

    def _player_teleport(self, pmv: Move) -> bool:
        source = (pmv.to_x, pmv.to_y)
        target = self.teleport_partner.get(source)
        if target is None:
            return False
        # «Только вход» запрещает появляться (выходить) на этой площадке:
        # шаг на парную площадку переносит только в сторону обычного выхода.
        if self.teleport_entry_only.get(target, False):
            self.events.append(("teleport_fail", pmv.from_obj,
                                pmv.from_x, pmv.from_y, pmv.dir))
            return False
        grid = self.grid
        ox, oy = pmv.from_x, pmv.from_y
        self._vacate_cell(ox, oy)

        tx, ty = target
        if grid[ty * W + tx] in (TELEPORT, CUSTOM_TELEPORT):
            for dx, dy in ((1, 0), (0, -1), (-1, 0), (0, 1)):
                px, py = tx + dx, ty + dy
                if (0 <= px < W and 0 <= py < H
                        and grid[py * W + px] == SPACE):
                    grid[py * W + px] = pmv.from_obj
                    self._process_old_pos(pmv)
                    pmv.from_x = pmv.to_x = px
                    pmv.from_y = pmv.to_y = py
                    self.players[self.cur] = (px, py)
                    self.events.append(("teleport", pmv.from_obj, ox, oy, px, py))
                    return True

        grid[oy * W + ox] = pmv.from_obj
        pmv.to_x = pmv.from_x
        pmv.to_y = pmv.from_y
        self.events.append(("teleport_fail", pmv.from_obj, ox, oy, pmv.dir))
        return False

    # ------------------------------------------------------------------
    def do_move(self, direction: int) -> str:
        self.events = []
        if self.status != STATUS_PLAYING:
            return self.status
        if self.moves_remaining <= 0:
            self.status = STATUS_OUT_OF_MOVES
            return self.status
        if direction not in DELTA:
            return self.status

        snap = self._snapshot()
        p = self.cur
        pmv = self._pmv[p]
        pmv.dir = direction
        cont = self._move_object_init(pmv)

        if cont == CT_BLOCK or cont == CT_ERROR:
            if cont == CT_BLOCK:
                self._trigger_message(pmv.to_x, pmv.to_y)
            self._trigger_messages_from_events()
            return self.status

        if cont == CT_DESTROY:
            # Shield entered the hedgehog: it dies, the spike tile stays.
            self._vacate_cell(pmv.from_x, pmv.from_y)
            self._player_death(pmv.from_obj, pmv.to_x, pmv.to_y)
            self.undo_stack_push(snap)
            self.moves_remaining -= 1
            self._resolve_opened_gates()
            self._finish_action()
            self._trigger_message(pmv.to_x, pmv.to_y)
            self._trigger_messages_from_events()
            return self.status

        if cont == CT_EXIT:
            if self.masks_collected >= self.mask_goal:
                # The exit-door message is shown before the winning action.
                self._trigger_message(pmv.to_x, pmv.to_y)
                self.moves_remaining -= 1
                self.status = STATUS_WON
                self._clear_dense_fog_near_players()
                self.events.append(
                    ("won", p, pmv.from_x, pmv.from_y, pmv.to_x, pmv.to_y, direction)
                )
            else:
                self._trigger_message(pmv.to_x, pmv.to_y)
                self._trigger_messages_from_events()
            return self.status

        recorded = False
        if cont == CT_TELEPORT:
            # A message configured on the teleport pad is shown before the
            # teleport logic runs (and marked as triggered for this action).
            self._trigger_message(pmv.to_x, pmv.to_y)
            recorded = self._player_teleport(pmv)
        else:
            if cont & CT_PICKUP:
                self._process_collect(pmv)
            if cont & (CT_PUSH | CT_HARDPUSH):
                recorded = self._process_push(pmv)
            if not recorded and cont not in (CT_PUSH, CT_HARDPUSH):
                grid = self.grid
                destroyed = pmv.to_obj
                grid[pmv.to_y * W + pmv.to_x] = pmv.from_obj
                self._vacate_cell(pmv.from_x, pmv.from_y)
                self.events.append(
                    ("move", pmv.from_obj, pmv.from_x, pmv.from_y, pmv.to_x, pmv.to_y)
                )
                if destroyed in (H_FIELD, V_FIELD):
                    self.events.append(("field_destroyed", pmv.to_x, pmv.to_y, destroyed))
                elif destroyed == FENCE:
                    self.events.append(("fence_destroyed", pmv.to_x, pmv.to_y))
                elif destroyed == CRYSTAL:
                    self.events.append(("crystal_destroyed", pmv.to_x, pmv.to_y))
                elif destroyed == OBSIDIAN:
                    self.events.append(("obsidian_destroyed", pmv.to_x, pmv.to_y))
                self._enter_cell(pmv.to_x, pmv.to_y)
                self._process_old_pos(pmv)
                self.players[p] = (pmv.to_x, pmv.to_y)
                pmv.from_obj = pmv.to_obj
                pmv.from_x, pmv.from_y = pmv.to_x, pmv.to_y
                recorded = True

        if recorded:
            self.undo_stack_push(snap)
            self.moves_remaining = max(0, self.moves_remaining - 1)
            self._resolve_opened_gates()
            self._finish_action()
            self._trigger_messages_from_events()
        return self.status

    def preview_move(self, direction: int) -> tuple[bool, list[tuple]]:
        """Probe a move on a clone without changing this state.

        Returns ``(changes_state, message_events)``.  The UI uses this to
        show configured messages first and only then execute the object's
        logic (door, teleport, pickup, lever, gate, ...).
        """
        if self.status != STATUS_PLAYING or self.moves_remaining <= 0:
            return False, []
        if direction not in DELTA or not self.settings.messages:
            return False, []
        probe = self.clone()
        probe.do_move(direction)
        changed = (probe.moves_used != self.moves_used
                   or probe.status != self.status
                   or probe.grid != self.grid)
        messages = [ev for ev in probe.events
                    if ev and ev[0] == "message"]
        return changed, messages

    def begin_active_move(self, direction: int):
        """Step the shield onto an active object and stop before its effect.

        Returns ``(messages, post_state, pre_state)`` when the adjacent cell
        is an active object with an untriggered configured message and the
        move would change the state.  ``self`` is left in the intermediate
        state: the shield has already stepped onto the object's cell (one
        move is counted), but pickups/teleport/door/gate/lever/spikes/etc.
        have not fired yet.  Call :meth:`adopt_move_result` with ``post_state``
        after the message has been shown to apply the object's logic.

        Returns ``None`` when the move is not such an interaction.
        """
        if self.status != STATUS_PLAYING or self.moves_remaining <= 0:
            return None
        if direction not in DELTA or not self.settings.messages:
            return None
        pos = self.player_pos(self.cur)
        if pos is None:
            return None
        px, py = pos
        tx = px + DELTA_X[direction]
        ty = py + DELTA_Y[direction]
        if not (0 <= tx < W and 0 <= ty < H):
            return None
        if (tx, ty) in self._triggered_messages:
            return None
        if not self.settings.message_at(tx, ty):
            return None
        target_idx = ty * W + tx
        target_icon = self.grid[target_idx]
        if target_icon == SPACE:
            return None
        pre = self.clone()
        post = self.clone()
        post.do_move(direction)
        changed = (post.moves_used != self.moves_used
                   or post.status != self.status
                   or post.grid != self.grid)
        if not changed:
            return None
        messages = [ev for ev in post.events
                    if ev and ev[0] == "message"
                    and int(ev[1]) == tx and int(ev[2]) == ty]
        if not messages:
            return None
        # On winning exit the normal engine does not write the shield into
        # the door cell; for the staged interaction it stays on the door.
        if target_icon == EXIT and post.status == STATUS_WON:
            post._vacate_cell(px, py)
            post.grid[target_idx] = PLAYER0 + self.cur
            post.players[self.cur] = (tx, ty)
            post._pmv[self.cur].from_x = post._pmv[self.cur].to_x = tx
            post._pmv[self.cur].from_y = post._pmv[self.cur].to_y = ty
        # Intermediate state: only the shield's step onto the object.
        moving_obj = self.grid[py * W + px]
        self._vacate_cell(px, py)
        self.grid[target_idx] = moving_obj
        self.players[self.cur] = (tx, ty)
        self.moves_remaining = post.moves_remaining
        self.max_moves = post.max_moves
        self._undo_stack = list(post._undo_stack)
        self._triggered_messages.add((tx, ty))
        self._clear_dense_fog_near_players(emit=False)
        self.events = []
        return messages, post, pre

    def adopt_move_result(self, other: "GameState") -> None:
        """Replace this state with the completed staged move result."""
        self.__dict__.clear()
        self.__dict__.update(other.__dict__)

    def swap(self) -> bool:
        self.events = []
        if self.status != STATUS_PLAYING:
            return False
        if self.moves_remaining <= 0:
            self.status = STATUS_OUT_OF_MOVES
            return False
        other = 1 - self.cur
        if not self.alive[other]:
            return False
        snap = self._snapshot()
        self.cur = other
        self.undo_stack_push(snap)
        self.moves_remaining -= 1
        self.events.append(("swap", self.cur))
        self._finish_action()
        return True

    def undo_stack_push(self, snap: Optional[tuple]) -> None:
        if snap is not None:
            self._undo_stack.append(snap)

    def _finish_action(self) -> None:
        self._clear_dense_fog_near_players()
        if not self.alive[0] and not self.alive[1]:
            self.status = STATUS_DEAD
        elif self.moves_remaining <= 0:
            self.status = STATUS_OUT_OF_MOVES
            self.events.append(("out_of_moves",))

    def clone_for_analysis(self) -> "GameState":
        return self.clone()