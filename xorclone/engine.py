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

W = 32
H = 32
SIZE = W * H

# ---------------------------------------------------------------------------
# Icons
# ---------------------------------------------------------------------------
SPACE = 0
WALL = 1
H_FIELD = 2      # allows horizontal movement, blocks vertical
V_FIELD = 3      # allows vertical movement, blocks horizontal
MASK = 4
FISH = 5
CHICKEN = 6
H_BOMB = 7       # falls down, explodes horizontally
V_BOMB = 8       # runs left, explodes vertically
DOLL = 9
SWITCH = 10      # sad mask: toggles wall visibility
MAP_PIECE = 11
EXIT = 12
TELEPORT = 13
PLAYER0 = 14     # Questor (tile 'B' in XOR.png)
PLAYER1 = 15     # Magus   (tile 'A' in XOR.png)

PLAYER_NAMES = {0: "Questor", 1: "Magus"}

# The characters used by the extractor in maps.py
CHAR_TO_ICON = {
    ".": SPACE,
    "#": WALL,
    "!": WALL,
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
    "B": PLAYER0,
    "A": PLAYER1,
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
    PLAYER0: "B",
    PLAYER1: "A",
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

# icon -> (mvini, cont, mvi_dir, cont_dir)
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
}

STATUS_PLAYING = "playing"
STATUS_WON = "won"
STATUS_DEAD = "dead"
STATUS_OUT_OF_MOVES = "out_of_moves"


class Move:
    """One entry in a gravity chain (mirrors the original ``xor_move``)."""

    __slots__ = (
        "from_x",
        "from_y",
        "from_obj",
        "dir",
        "to_x",
        "to_y",
        "to_obj",
        "moves_count",
        "chain",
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

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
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
    """Doubly linked list of chains with a 'current' cursor."""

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
        self.last.next = lnk  # type: ignore[union-attr]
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
            self.first.prev = None  # type: ignore[union-attr]
            return xmv
        if lnk is self.last:
            if self.current is lnk:
                self.current = self.first
            self.last = lnk.prev
            self.last.next = None  # type: ignore[union-attr]
            return xmv
        tmp = lnk.next
        if self.current is lnk:
            self.current = tmp
        tmp.prev = lnk.prev  # type: ignore[union-attr]
        lnk.prev.next = lnk.next  # type: ignore[union-attr]
        return xmv

    def contains_coord(self, x: int, y: int, stop_at: Optional[_Link] = None) -> bool:
        """True if (x, y) is covered by a cell of any chain in the list."""
        tmp = self.current
        self.current = self.first
        found = False
        while self.current is not None and self.current is not stop_at:
            xmv = self.current.xmv
            if xmv.dir == LEFT:
                if xmv.from_y == y and xmv.from_x <= x:
                    node: Optional[Move] = xmv
                    while node is not None:
                        if node.from_x == x:
                            found = True
                            break
                        node = node.chain
            elif xmv.dir == DOWN:
                if xmv.from_x == x and xmv.from_y <= y:
                    node = xmv
                    while node is not None:
                        if node.from_y == y:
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
            except KeyError as exc:  # pragma: no cover - defensive
                raise ValueError(f"unknown map character {ch!r} at ({x},{y})") from exc
        count += 1
    if count != H:
        raise ValueError(f"map has {count} rows, expected {H}")
    return grid


def grid_to_rows(grid: bytearray) -> list[str]:
    return ["".join(ICON_TO_CHAR[grid[y * W + x]] for x in range(W)) for y in range(H)]


class GameState:
    """Complete mutable state of one level plus the rules to advance it."""

    MAX_MOVES = 2000

    def __init__(self, rows: Iterable[str], max_moves: int = MAX_MOVES):
        self.initial_rows = list(rows)
        self.grid = rows_to_grid(self.initial_rows)
        self.max_moves = max_moves

        grid = self.grid
        self.mask_total = grid.count(MASK)
        self.players: list[Optional[tuple[int, int]]] = [None, None]
        self.teleports: list[tuple[int, int]] = []
        self.map_pieces: list[tuple[int, int]] = []
        for idx, icon in enumerate(grid):
            x = idx % W
            y = idx // W
            if icon == PLAYER0:
                self.players[0] = (x, y)
            elif icon == PLAYER1:
                self.players[1] = (x, y)
            elif icon == TELEPORT:
                self.teleports.append((x, y))
            elif icon == MAP_PIECE:
                self.map_pieces.append((x, y))
        if self.players[0] is None or self.players[1] is None:
            raise ValueError("map must contain both shields (A and B)")

        self.mask_count = self.mask_total
        self.masks_collected = 0
        self.moves_remaining = max_moves
        self.cur = 0               # Questor (tile 'B') starts active, like the ZX original
        self.alive = [True, True]
        self.wall_vis = True
        self.have_map = 0
        self.status = STATUS_PLAYING

        self.events: list[tuple] = []
        self._undo_stack: list[tuple] = []
        self._mvlist: Optional[_MoveList] = None
        self._pmv = [
            Move(self.players[0][0], self.players[0][1], PLAYER0, 0),
            Move(self.players[1][0], self.players[1][1], PLAYER1, 0),
        ]

    # ------------------------------------------------------------------
    # Introspection helpers
    # ------------------------------------------------------------------
    def clone(self) -> "GameState":
        """Return an independent copy with the same position and undo history."""
        other = GameState.__new__(GameState)
        other.initial_rows = self.initial_rows
        other.grid = bytearray(self.grid)
        other.max_moves = self.max_moves
        other.mask_total = self.mask_total
        other.mask_count = self.mask_count
        other.players = list(self.players)
        other.teleports = list(self.teleports)
        other.map_pieces = list(self.map_pieces)
        other.masks_collected = self.masks_collected
        other.moves_remaining = self.moves_remaining
        other.cur = self.cur
        other.alive = list(self.alive)
        other.wall_vis = self.wall_vis
        other.have_map = self.have_map
        other.status = self.status
        other.events = []
        other._undo_stack = list(self._undo_stack)
        other._mvlist = None
        other._pmv = [
            Move(self._pmv[0].from_x, self._pmv[0].from_y, PLAYER0, 0),
            Move(self._pmv[1].from_x, self._pmv[1].from_y, PLAYER1, 0),
        ]
        return other

    def icon_at(self, x: int, y: int) -> int:
        return self.grid[y * W + x]

    def player_pos(self, p: int) -> Optional[tuple[int, int]]:
        """Current board position of player ``p`` (None when dead)."""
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
    # Snapshots / undo
    # ------------------------------------------------------------------
    def _snapshot(self) -> tuple:
        return (
            bytes(self.grid),
            self.cur,
            self.alive[0],
            self.alive[1],
            self.masks_collected,
            self.moves_remaining,
            self.wall_vis,
            self.have_map,
            self.status,
        )

    def _restore(self, snap: tuple) -> None:
        (
            grid_bytes,
            self.cur,
            alive0,
            alive1,
            self.masks_collected,
            self.moves_remaining,
            self.wall_vis,
            self.have_map,
            self.status,
        ) = snap
        self.grid = bytearray(grid_bytes)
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
        """Undo the last recorded action.  Returns True if something changed."""
        if not self._undo_stack or self.status == STATUS_WON:
            return False
        self._restore(self._undo_stack.pop())
        self.events = [("undo",)]
        return True

    # ------------------------------------------------------------------
    # Low-level movement predicates
    # ------------------------------------------------------------------
    def _move_object_init(self, mv: Move) -> int:
        grid = self.grid
        mv.to_x = mv.from_x + DELTA_X[mv.dir]
        mv.to_y = mv.from_y + DELTA_Y[mv.dir]
        ti = mv.to_y * W + mv.to_x
        fi = mv.from_y * W + mv.from_x
        mv.from_obj = grid[fi]
        mv.to_obj = grid[ti]
        _, cont, _, cont_dir = ACTIONS[mv.to_obj]

        if cont == CT_BLOCK or cont == CT_PASS:
            return cont
        if mv.from_obj == DOLL:
            return CT_BLOCK
        if cont == CT_FILTER:
            return CT_PASS if (cont_dir & mv.dir) else CT_BLOCK
        if ACTIONS[mv.from_obj][0] == MVI_PLAYER:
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
            if head is None:
                head = node
            if tail is not None:
                tail.chain = node
            tail = node
            if direction == DOWN:
                y -= 1
            else:
                x += 1

    def _create_gravity_chain(self, x: int, y: int, direction: int) -> Optional[Move]:
        """Build a chain of gravity objects starting at (x, y) scanning backwards.

        Falls (``DOWN``) scan upwards from the cell; left-movers (``LEFT``) scan
        to the right.  Only contiguous objects of the same kind are chained.
        """
        return self._create_gravity_chain_xydir(x, y, direction)

    def _move_unchain_blocked_bomb(self, lnk: _Link) -> Optional[Move]:
        xmv: Optional[Move] = lnk.xmv
        if xmv.moves_count == 0:
            return None
        bomb_type = H_BOMB if xmv.dir == DOWN else V_BOMB
        while xmv is not None:
            if xmv.from_obj == bomb_type:
                nxt = xmv.chain
                if nxt is not None:
                    xmv.chain = None
                    lnk.xmv = nxt
                    return nxt
                return None
            xmv = xmv.chain
        return None

    # ------------------------------------------------------------------
    # Gravity
    # ------------------------------------------------------------------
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
                if ACTIONS[cmv.to_obj][0] == MVI_PLAYER and cmv.moves_count > 0:
                    self._player_death(cmv.to_obj, cmv.to_x, cmv.to_y)
                    cont = CT_PASS

                if cont == CT_EXPLODE:
                    self._explode_process_detonator(ml.current)
                    cmv = cmv_next
                elif cont == CT_PASS:
                    tmpx, tmpy = cmv.from_x, cmv.from_y
                    icon = cmv.from_obj
                    grid[tmpy * W + tmpx] = SPACE
                    grid[cmv.to_y * W + cmv.to_x] = icon
                    events.append(("move", icon, tmpx, tmpy, cmv.to_x, cmv.to_y))
                    cmv.from_x = cmv.to_x
                    cmv.from_y = cmv.to_y
                    cmv.moves_count += 1

                    if cmv_next is not None:
                        cmv = cmv_next
                    else:
                        if cmv.dir == DOWN:
                            new_chain = self._create_gravity_chain_xydir(tmpx + 1, tmpy, LEFT)
                        else:
                            new_chain = self._create_gravity_chain_xydir(tmpx, tmpy - 1, DOWN)
                        if new_chain is not None:
                            ml.append(new_chain)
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
    # Explosions
    # ------------------------------------------------------------------
    def _explode_process_detonator(self, detlnk: _Link) -> None:
        detmv = detlnk.xmv
        bombx, bomby = detmv.to_x, detmv.to_y
        bomb = self.grid[bomby * W + bombx]
        exp_x = [detmv.from_x, bombx, 0, 0]
        exp_y = [detmv.from_y, bomby, 0, 0]
        exp = [True, True, True, True]
        detdir = detmv.dir

        if bomb == H_BOMB:
            exp_x[2] = bombx - 1
            exp_y[2] = bomby
            if detdir == LEFT:
                exp[3] = False
            else:
                exp_x[3] = bombx + 1
                exp_y[3] = bomby
        elif bomb == V_BOMB:
            if detdir == DOWN:
                exp[2] = False
            else:
                exp_x[2] = bombx
                exp_y[2] = bomby - 1
            exp_x[3] = bombx
            exp_y[3] = bomby + 1
        else:
            # Not a bomb: nothing to detonate.
            return

        cells: list[tuple[int, int, int]] = []  # (x, y, destroyed_icon)
        dead: list[int] = []
        for i in range(4):
            if not exp[i]:
                continue
            x, y = exp_x[i], exp_y[i]
            if x <= 0 or x > W - 2 or y <= 0 or y > H - 2:
                continue
            idx = y * W + x
            icon = self.grid[idx]
            self.grid[idx] = SPACE
            cells.append((x, y, icon))
            if ACTIONS[icon][0] == MVI_PLAYER:
                dead.append(icon)
            elif icon == SWITCH:
                self._toggle_walls(x, y)
            elif icon == MASK:
                self.events.append(("mask_destroyed", x, y))

        self.events.append(("explode", bomb, bombx, bomby, tuple(cells), detdir))

        if dead:
            for icon in dead[:2]:
                self._player_death(icon, bombx, bomby)
            # Positions of dead players are not on the grid any more.
            for p in (0, 1):
                if not self.alive[p]:
                    self.players[p] = None

        # Prune the chain at the detonator.
        if detmv.chain is not None:
            detlnk.xmv = detmv.chain
        else:
            self._mvlist.unlink(detlnk)  # type: ignore[union-attr]

        if bomb == H_BOMB:
            self._explode_process_h_blast(bombx, bomby, detdir)
        else:
            self._explode_process_v_blast(bombx, bomby, detdir)

    def _spawn_blast_chains(self, specs: Iterable[tuple[int, int, int]]) -> None:
        ml = self._mvlist
        if ml is None:
            return
        for cx, cy, direction in specs:
            if 0 < cx < W - 1 and 0 < cy < H - 1:
                if not ml.contains_coord(cx, cy, None):
                    chain = self._create_gravity_chain_xydir(cx, cy, direction)
                    if chain is not None:
                        ml.append(chain)

    def _explode_process_h_blast(self, bombx: int, bomby: int, detdir: int) -> None:
        specs = [
            (bombx + 1, bomby - 1, DOWN),
            (bombx + 1, bomby - 1, LEFT),
        ]
        if detdir == DOWN:
            specs.append((bombx + 2, bomby, LEFT))
        else:
            specs.append((bombx, bomby - 1, DOWN))
        specs.append((bombx - 1, bomby - 1, DOWN))
        self._spawn_blast_chains(specs)

    def _explode_process_v_blast(self, bombx: int, bomby: int, detdir: int) -> None:
        specs = [
            (bombx + 1, bomby - 1, LEFT),
            (bombx + 1, bomby - 1, DOWN),
        ]
        if detdir == LEFT:
            specs.append((bombx, bomby - 2, DOWN))
        else:
            specs.append((bombx + 1, bomby, LEFT))
        specs.append((bombx + 1, bomby + 1, LEFT))
        self._spawn_blast_chains(specs)

    # ------------------------------------------------------------------
    # Dolls, pushes, vacated cells
    # ------------------------------------------------------------------
    def _move_hard_push_doll(self, omv: Move) -> None:
        grid = self.grid
        while True:
            nx = omv.from_x + DELTA_X[omv.dir]
            ny = omv.from_y + DELTA_Y[omv.dir]
            if grid[ny * W + nx] != SPACE:
                return
            grid[omv.from_y * W + omv.from_x] = SPACE
            grid[ny * W + nx] = DOLL
            self.events.append(("move", DOLL, omv.from_x, omv.from_y, nx, ny))
            omv.from_x, omv.from_y = nx, ny

    def _pushed_process_new_pos(self, omv: Move) -> None:
        if omv.from_obj != DOLL:
            omv.dir = ACTIONS[omv.from_obj][2]
        omv.from_x, omv.from_y = omv.to_x, omv.to_y
        if self._move_object_init(omv) == CT_PASS:
            if omv.from_obj == DOLL:
                self._move_hard_push_doll(omv)
            else:
                chain = self._create_gravity_chain(omv.from_x, omv.from_y, omv.dir)
                if chain is not None:
                    self._move_gravity_process(chain)

    def _process_push(self, pmv: Move) -> bool:
        omv = Move(pmv.to_x, pmv.to_y, 0, pmv.dir)
        if self._move_object_init(omv) != CT_PASS:
            return False

        grid = self.grid
        obj = omv.from_obj
        # The pushed object moves one cell.
        grid[omv.to_y * W + omv.to_x] = obj
        grid[omv.from_y * W + omv.from_x] = SPACE
        self.events.append(("move", obj, omv.from_x, omv.from_y, omv.to_x, omv.to_y))
        # The player follows into the vacated cell.
        grid[pmv.to_y * W + pmv.to_x] = pmv.from_obj
        grid[pmv.from_y * W + pmv.from_x] = SPACE
        self.events.append(("move", pmv.from_obj, pmv.from_x, pmv.from_y, pmv.to_x, pmv.to_y))

        omv.from_x, omv.from_y = omv.to_x, omv.to_y
        self._pushed_process_new_pos(omv)
        self._process_old_pos(pmv)
        self.players[self.cur] = (pmv.to_x, pmv.to_y)
        pmv.from_obj = pmv.to_obj
        pmv.from_x, pmv.from_y = pmv.to_x, pmv.to_y
        return True

    def _process_old_pos(self, pmv: Move) -> None:
        if pmv.dir & HORIZ:
            check1, check2 = UP, RIGHT
        else:
            check1, check2 = RIGHT, UP
        gdir1 = DOWN if check1 == UP else LEFT
        gdir2 = DOWN if check2 == UP else LEFT

        x = pmv.from_x + (1 if check1 == RIGHT else 0)
        y = pmv.from_y - (1 if check1 == UP else 0)
        chain = self._create_gravity_chain_xydir(x, y, gdir1)
        if chain is not None:
            self._move_gravity_process(chain)

        x = pmv.from_x + (1 if check2 == RIGHT else 0)
        y = pmv.from_y - (1 if check2 == UP else 0)
        chain = self._create_gravity_chain_xydir(x, y, gdir2)
        if chain is not None:
            self._move_gravity_process(chain)

    # ------------------------------------------------------------------
    # Pickups, teleports
    # ------------------------------------------------------------------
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

    def _teleport_index(self, x: int, y: int) -> int:
        for i, pos in enumerate(self.teleports):
            if pos == (x, y):
                return i
        return 99

    def _player_teleport(self, pmv: Move) -> bool:
        entry = self._teleport_index(pmv.to_x, pmv.to_y)
        if entry > 1:
            return False
        t = entry ^ 1
        if t >= len(self.teleports):
            return False
        grid = self.grid
        ox, oy = pmv.from_x, pmv.from_y
        # Leaving the entry pad (it stays intact).
        grid[oy * W + ox] = SPACE

        tx, ty = self.teleports[t]
        if grid[ty * W + tx] == TELEPORT:
            for dx, dy in ((1, 0), (0, -1), (-1, 0), (0, 1)):
                px, py = tx + dx, ty + dy
                if 0 <= px < W and 0 <= py < H and grid[py * W + px] == SPACE:
                    grid[py * W + px] = pmv.from_obj
                    self._process_old_pos(pmv)
                    pmv.from_x = pmv.to_x = px
                    pmv.from_y = pmv.to_y = py
                    self.players[self.cur] = (px, py)
                    self.events.append(("teleport", pmv.from_obj, ox, oy, px, py))
                    return True

        # Teleport failed (exit pad destroyed or blocked): stay where we were.
        grid[oy * W + ox] = pmv.from_obj
        pmv.to_x = pmv.from_x
        pmv.to_y = pmv.from_y
        self.events.append(("teleport_fail", pmv.from_obj, ox, oy, pmv.dir))
        return False

    # ------------------------------------------------------------------
    # Public actions
    # ------------------------------------------------------------------
    def do_move(self, direction: int) -> str:
        """Try to move the active shield one cell.  Returns the new status."""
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
            return self.status

        if cont == CT_EXIT:
            if self.masks_collected == self.mask_total:
                # Winning does not need an undo snapshot: the exit animation
                # plays from the current grid state.
                self.moves_remaining -= 1
                self.status = STATUS_WON
                self.events.append(
                    ("won", p, pmv.from_x, pmv.from_y, pmv.to_x, pmv.to_y, direction)
                )
            return self.status

        recorded = False
        if cont == CT_TELEPORT:
            recorded = self._player_teleport(pmv)
        else:
            if cont & CT_PICKUP:
                self._process_collect(pmv)
            if cont & (CT_PUSH | CT_HARDPUSH):
                recorded = self._process_push(pmv)
            if not recorded and cont not in (CT_PUSH, CT_HARDPUSH):
                # Plain step into empty space / onto a pickup.
                grid = self.grid
                grid[pmv.to_y * W + pmv.to_x] = pmv.from_obj
                grid[pmv.from_y * W + pmv.from_x] = SPACE
                self.events.append(
                    ("move", pmv.from_obj, pmv.from_x, pmv.from_y, pmv.to_x, pmv.to_y)
                )
                self._process_old_pos(pmv)
                self.players[p] = (pmv.to_x, pmv.to_y)
                pmv.from_obj = pmv.to_obj
                pmv.from_x, pmv.from_y = pmv.to_x, pmv.to_y
                recorded = True

        if recorded:
            self.undo_stack_push(snap)
            self.moves_remaining -= 1
            self._finish_action()
        return self.status

    def swap(self) -> bool:
        """Swap active shield.  Counts as a move when it succeeds."""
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

    def undo_stack_push(self, snap: tuple) -> None:
        self._undo_stack.append(snap)

    def _finish_action(self) -> None:
        if not self.alive[0] and not self.alive[1]:
            self.status = STATUS_DEAD
        elif self.moves_remaining <= 0:
            self.status = STATUS_OUT_OF_MOVES
            self.events.append(("out_of_moves",))

    # ------------------------------------------------------------------
    # Level analysis helpers (used by tests / hints)
    # ------------------------------------------------------------------
    def clone_for_analysis(self) -> "GameState":
        return self.clone()
