"""Map validation, templates and file formats (pure Python, no Qt).

Used by the map editor and the generator:

* :func:`validate_rows` checks a 32x32 map before it is launched or exported;
* :func:`template_level` returns a small valid starting map;
* :func:`save_map_file` / :func:`load_map_file` read and write map packs in
  JSON (``.json``/``.xormap``), as Python modules with ``LEVEL_MAPS``
  (``.py``) or as plain 32-line text maps.  :mod:`xorclone.level_data` embeds
  the JSON map-pack format directly in a Python module.

A *map pack* is simply a list of :class:`xorclone.maps.Level` objects.  The
same format is used for custom levels launched from the editor/generator and
for exporting the embedded levels.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from .engine import GameState, H, W
from .maps import Level, LevelSettings
from .objects import (OBJECT_IDS as TILE_ORDER, OBJECT_NAMES as TILE_NAMES,
                      object_name, object_short_name)

MAP_FORMAT = "xorclone-map-pack"
MAP_VERSION = 1

# TILE_ORDER / TILE_NAMES are aliases of the single object registry in
# xorclone/objects.py; names must be changed only there.
VALID_CHARS = frozenset(TILE_NAMES)
WALL_CHARS = frozenset("#!")
SURPRISE_CHAR = "X"
DENSE_FOG_CHAR = "~"   # editor-only overlay brush (not a map-row symbol)
# The 16 original XOR tiles vs. the extended set added by this remake.
ORIGINAL_TILE_CHARS = frozenset(".#mGtxgwTscbpdAB")
NEW_OBJECT_CHARS = (frozenset(TILE_NAMES) - ORIGINAL_TILE_CHARS) | {DENSE_FOG_CHAR}
# Chars of stationary objects that may carry a custom popup message.  Moving
# objects (fish, chicken, bombs, swift, hedgehog, doll, petarda, firework,
# idol, shields) and empty floor are excluded.
MOVING_OBJECT_CHARS = frozenset("scbprhuqediABF")
# Classic teleport T is intentionally non-configurable (no message dialog).
MESSAGE_STATIC_CHARS = frozenset(TILE_NAMES) - MOVING_OBJECT_CHARS - {".", "T"}
# Objects that accept a numeric identifier linking lever/gate and plate/barrier.
DEVICE_ID_CHARS = frozenset("LonN")

# World rule for resting gravity objects (editor/generator authoring rule;
# embedded maps from the original game are validated without it by default):
#   * fish (s) and H-bombs (b) fall down  -> need firm support below;
#   * chickens (c) and V-bombs (p) run left -> need firm support on their left;
#   * hedgehogs (u) and right-bombs (q) fly right -> support on their right;
#   * swifts (r) and up-bombs (h) rise up -> support above.
# Fields and destroyable/passable floor tiles that the object would fly
# through do not count as support in the corresponding direction.
DOWN_GRAVITY_CHARS = frozenset({"s", "b"})
LEFT_GRAVITY_CHARS = frozenset({"c", "p"})
RIGHT_GRAVITY_CHARS = frozenset({"u", "q"})
UP_GRAVITY_CHARS = frozenset({"r", "h"})

# Characters that do not support a mover coming from that side.  Turnstiles
# only pass their own arrow direction; fences and glass are broken by
# self-moving objects; levers/plates are passable floor devices.  A crystal
# (K) and obsidian (O) are firm supports in every direction, like a shield.
_FIELD_PASS_DOWN = frozenset({".", "w", "L", "o", "v", "f", "l"})
_FIELD_PASS_LEFT = frozenset({".", "g", "L", "o", "<", "f", "l"})
_FIELD_PASS_RIGHT = frozenset({".", "g", "L", "o", ">", "f", "l"})
_FIELD_PASS_UP = frozenset({".", "w", "L", "o", "^", "f", "l"})

# Backwards-compatible aliases (old names for the original two directions).
DOWN_UNSUPPORTED = frozenset({".", "w"})
LEFT_UNSUPPORTED = frozenset({".", "g"})

# Hard limits for special tiles on a map.  MAX_TELEPORTS ограничивает пару
# классических телепортов T; новые настраиваемые телепорты P задаются ID в
# настройках и этим пределом не ограничены.
MAX_TELEPORTS = 2
MAX_MAP_PIECES = 4
MAX_SURPRISES = 1


class MapFileError(ValueError):
    """Raised when a map pack file cannot be parsed."""


@dataclass
class Validation:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def shields(self) -> tuple[int, int]:
        return self.counts.get("A", 0), self.counts.get("B", 0)

    def summary(self) -> str:
        if self.errors:
            return "Ошибки: " + "; ".join(self.errors)
        return "Карта корректна"


def _as_rows(rows: Iterable[str] | Level) -> list[str]:
    if isinstance(rows, Level):
        rows = rows.rows
    return [str(r) for r in rows]


def gravity_support_problems(rows: Iterable[str] | Level) -> list[tuple[int, int, str]]:
    """Check the resting-support world rule.

    Returns ``(x, y, message)`` tuples in 0-based board coordinates for every
    gravity object that does not rest against a firm surface in the direction
    opposite to its own movement: fish / H-bombs below, chickens / V-bombs on
    the left, hedgehogs / right-bombs on the right, swifts / up-bombs above.
    """
    row_list = _as_rows(rows)
    if len(row_list) != H or any(len(r) != W for r in row_list):
        return []
    out: list[tuple[int, int, str]] = []
    for y in range(1, H - 1):
        for x in range(1, W - 1):
            ch = row_list[y][x]
            if ch in DOWN_GRAVITY_CHARS:
                below = row_list[y + 1][x]
                if below in _FIELD_PASS_DOWN:
                    name = object_name(ch)
                    if below == ".":
                        what = "висит в воздухе"
                    elif below == "w":
                        what = f"висит над {object_name('w')} (оно пропускает вниз)"
                    else:
                        what = "не стоит на твёрдой опоре снизу"
                    supports = ", ".join((
                        object_name("#"), object_name("g"), object_name("d"),
                        object_name("m"), object_name("K"), object_name("O"),
                    ))
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора снизу "
                        f"({supports}…)",
                    ))
            elif ch in UP_GRAVITY_CHARS:
                above = row_list[y - 1][x]
                if above in _FIELD_PASS_UP:
                    name = object_name(ch)
                    if above == ".":
                        what = "висит в воздухе"
                    elif above == "w":
                        what = f"висит под {object_name('w')} (оно пропускает вверх)"
                    else:
                        what = "не имеет твёрдой опоры сверху"
                    supports = ", ".join((
                        object_name("#"), object_name("g"), object_name("d"),
                        object_name("m"), object_name("K"), object_name("O"),
                    ))
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора сверху "
                        f"({supports}…)",
                    ))
            elif ch in LEFT_GRAVITY_CHARS:
                left = row_list[y][x - 1]
                if left in _FIELD_PASS_LEFT:
                    name = object_name(ch)
                    if left == ".":
                        what = "не упирается слева"
                    elif left == "g":
                        what = (f"упирается в {object_name('g')} "
                                "(оно пропускает влево)")
                    else:
                        what = "не имеет твёрдой опоры слева"
                    supports = ", ".join((
                        object_name("#"), object_name("w"), object_name("d"),
                        object_name("m"), object_name("K"), object_name("O"),
                    ))
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора слева "
                        f"({supports}…)",
                    ))
            elif ch in RIGHT_GRAVITY_CHARS:
                right = row_list[y][x + 1]
                if right in _FIELD_PASS_RIGHT:
                    name = object_name(ch)
                    if right == ".":
                        what = "не упирается справа"
                    elif right == "g":
                        what = (f"упирается в {object_name('g')} "
                                "(оно пропускает вправо)")
                    else:
                        what = "не имеет твёрдой опоры справа"
                    supports = ", ".join((
                        object_name("#"), object_name("w"), object_name("d"),
                        object_name("m"), object_name("K"), object_name("O"),
                    ))
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора справа "
                        f"({supports}…)",
                    ))
    return out


def gravity_support_errors(rows: Iterable[str] | Level) -> list[str]:
    """Human-readable gravity-support errors (see :func:`gravity_support_problems`)."""
    return [msg for _x, _y, msg in gravity_support_problems(rows)]


def validate_rows(rows: Iterable[str] | Level, *, check_gravity: bool = False) -> Validation:
    """Check geometry, legend characters, borders and mandatory objects.

    With ``check_gravity=True`` the editor's world rule is enforced as well:
    fish / H-bombs must rest on a firm surface below, chickens / V-bombs on
    the left, hedgehogs / right-bombs on the right, swifts / up-bombs above.
    The rule is optional because some maps embedded from the original game
    predate it.
    """
    row_list = _as_rows(rows)
    v = Validation()

    if len(row_list) != H:
        v.errors.append(f"Нужно ровно {H} строк, а не {len(row_list)}")
    for y, row in enumerate(row_list):
        if len(row) != W:
            v.errors.append(f"Строка {y + 1} длиной {len(row)}, нужна {W}")
        for x, ch in enumerate(row):
            if ch not in VALID_CHARS:
                v.errors.append(f"Неизвестный символ {ch!r} в ({x + 1}, {y + 1})")
                break

    counts: dict[str, int] = {}
    for row in row_list:
        for ch in row:
            counts[ch] = counts.get(ch, 0) + 1
    v.counts = counts

    if counts.get("A", 0) != 1:
        v.errors.append(
            f"Нужен ровно один щит {object_name('A')}, сейчас {counts.get('A', 0)}")
    if counts.get("B", 0) != 1:
        v.errors.append(
            f"Нужен ровно один щит {object_name('B')}, сейчас {counts.get('B', 0)}")
    if counts.get("G", 0) < 1:
        v.errors.append(f"Нужен хотя бы один {object_name('G').lower()} (G)")

    # The engine addresses the grid without bounds checks; a non-wall border
    # would let a shield wrap around to the opposite side of the map.
    if len(row_list) == H and all(len(r) == W for r in row_list):
        leak = False
        for row in row_list:
            if row[0] not in WALL_CHARS or row[-1] not in WALL_CHARS:
                leak = True
        if set(row_list[0]) - WALL_CHARS or set(row_list[-1]) - WALL_CHARS:
            leak = True
        if leak:
            v.errors.append("Внешняя рамка карты должна целиком состоять из стен (# или !)")
        if check_gravity:
            v.errors.extend(gravity_support_errors(row_list))

    pieces = counts.get("t", 0)
    if pieces > MAX_MAP_PIECES:
        v.errors.append(
            f"Фрагментов карты не может быть больше {MAX_MAP_PIECES}, а сейчас {pieces}"
        )
    elif pieces not in (0, MAX_MAP_PIECES):
        v.warnings.append(
            f"Фрагментов карты обычно {MAX_MAP_PIECES} — они открывают четыре четверти миникарты"
        )
    surprises = counts.get("X", 0)
    if surprises > MAX_SURPRISES:
        v.errors.append(
            f"{object_name('X')}: не может быть больше {MAX_SURPRISES}, "
            f"а сейчас {surprises}"
        )

    if not v.errors:
        try:
            GameState(row_list)
        except Exception as exc:  # pragma: no cover - defensive
            v.errors.append(f"Движок отклонил карту: {exc}")
    return v


def validate_level(level: Level, *, check_gravity: bool = False) -> Validation:
    v = validate_rows(level.rows, check_gravity=check_gravity)
    rows = tuple(level.rows)
    if len(rows) == H and all(len(r) == W for r in rows):
        total_masks = sum(r.count("m") for r in rows)
        for x, y, text in level.settings.messages:
            if not (0 <= x < W and 0 <= y < H):
                v.errors.append(f"Сообщение в ({x}, {y}) вне карты")
                continue
            ch = rows[y][x]
            if ch not in MESSAGE_STATIC_CHARS:
                if ch == ".":
                    what = "пустая клетка"
                elif ch in ("A", "B"):
                    what = "щит"
                else:
                    what = "перемещаемый объект"
                v.errors.append(
                    f"Сообщение в ({x + 1}, {y + 1}): {what} ({ch}) — "
                    "сообщение можно привязать только к неподвижному объекту"
                )
        for x, y, count in level.settings.min_masks:
            if not (0 <= x < W and 0 <= y < H):
                v.errors.append(f"Счётчик масок в ({x}, {y}) вне карты")
                continue
            ch = rows[y][x]
            if ch != SURPRISE_CHAR:
                v.errors.append(
                    f"Счётчик масок в ({x + 1}, {y + 1}) привязан к клетке "
                    f"«{ch}», а не к объекту {object_name(SURPRISE_CHAR)} "
                    f"({SURPRISE_CHAR})"
                )
            elif count > total_masks:
                v.errors.append(
                    f"{object_name(SURPRISE_CHAR)} в ({x + 1}, {y + 1}): "
                    f"нужно {count} масок, а на карте всего {total_masks}"
                )
        for x, y, _moves in level.settings.extra_moves:
            if not (0 <= x < W and 0 <= y < H):
                v.errors.append(f"Дополнительные ходы в ({x}, {y}) вне карты")
                continue
            ch = rows[y][x]
            if ch != SURPRISE_CHAR:
                v.errors.append(
                    f"Дополнительные ходы в ({x + 1}, {y + 1}) привязаны к клетке "
                    f"«{ch}», а не к объекту {object_name(SURPRISE_CHAR)} "
                    f"({SURPRISE_CHAR})"
                )

        for x, y, did in level.settings.device_ids:
            if not (0 <= x < W and 0 <= y < H):
                v.errors.append(f"Идентификатор объекта в ({x}, {y}) вне карты")
                continue
            if rows[y][x] not in DEVICE_ID_CHARS:
                v.errors.append(
                    f"Идентификатор объекта в ({x + 1}, {y + 1}) привязан к клетке "
                    f"«{rows[y][x]}», а не к рычагу, воротам, выключателю или барьеру"
                )
            elif did <= 0:
                v.errors.append(
                    f"Идентификатор объекта в ({x + 1}, {y + 1}) должен быть "
                    "положительным числом"
                )

        for x, y in level.settings.dense_fog:
            if not (0 <= x < W and 0 <= y < H):
                v.errors.append(f"Густой туман в ({x}, {y}) вне карты")

        # Classic teleport T is a single fixed non-configurable pair.
        classic_tel = [(x, y) for y in range(H) for x in range(W)
                       if rows[y][x] == "T"]
        if len(classic_tel) == 1:
            mx, my = classic_tel[0]
            v.warnings.append(
                f"{object_name('T')} в ({mx + 1}, {my + 1}) "
                "не имеет пары и не работает"
            )
        elif len(classic_tel) > 2:
            v.errors.append(
                f"{object_name('T')} (T): {len(classic_tel)} — "
                "их можно разместить только парой (ровно два)"
            )

        # Configurable new teleports P are paired by numeric ID; context
        # settings (ID, «только вход») are allowed only on P.
        for x, y, _tid, _only in level.settings.teleports:
            if not (0 <= x < W and 0 <= y < H):
                v.errors.append(f"Настройка телепорта в ({x}, {y}) вне карты")
                continue
            if rows[y][x] != "P":
                v.errors.append(
                    f"Настройка {object_short_name('P')} в ({x + 1}, {y + 1}) "
                    f"привязана к клетке «{rows[y][x]}», а не к объекту "
                    f"{object_name('P')} (P)"
                )
        groups: dict[int, list[tuple[int, int, bool]]] = {}
        for y in range(H):
            for x in range(W):
                if rows[y][x] != "P":
                    continue
                tid, only = level.settings.teleport_at(x, y)
                groups.setdefault(tid, []).append((x, y, only))
        for tid, members in sorted(groups.items()):
            if len(members) == 1:
                mx, my, _only = members[0]
                suffix = "" if tid == 0 else f" с ID {tid}"
                v.warnings.append(
                    f"{object_name('P')} в ({mx + 1}, {my + 1}){suffix} "
                    "не имеет пары и не работает"
                )
            elif len(members) > 2:
                if tid == 0:
                    v.errors.append(
                        f"{object_name('P')} без идентификатора: {len(members)} — "
                        "укажите одинаковый числовой ID для каждой пары "
                        "(или оставьте два)"
                    )
                else:
                    v.errors.append(
                        f"{object_short_name('P')}: идентификатор пары {tid} "
                        f"указан у {len(members)} объектов — он должен быть ровно у двух"
                    )
            else:
                only_a, only_b = members[0][2], members[1][2]
                if only_a and only_b:
                    label = ("без идентификатора" if tid == 0
                             else f"с ID {tid}")
                    v.errors.append(
                        f"{object_short_name('P')} ({label}): режим «только вход» "
                        "указан у обоих — оставьте его только у одного"
                    )
    return v


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
def blank_rows() -> list[str]:
    """32x32 walls only (invalid until shields/exit are placed)."""
    return ["#" * W for _ in range(H)]


def is_border_cell(x: int, y: int) -> bool:
    """True for the immutable one-cell outer wall frame."""
    return x <= 0 or x >= W - 1 or y <= 0 or y >= H - 1


def enforce_border_walls(rows: Iterable[str]) -> tuple[str, ...]:
    """Return 32 rows with the outer one-cell frame forced to walls.

    Non-wall characters on the border are replaced with ``#``; existing wall
    variants (``!``) are preserved.  Rows are padded/truncated to 32x32.
    """
    out: list[str] = []
    for y, raw in enumerate(list(rows)[:H]):
        row = list(str(raw)[:W])
        if len(row) < W:
            row.extend("#" * (W - len(row)))
        for x in (0, W - 1):
            if row[x] not in WALL_CHARS:
                row[x] = "#"
        if y in (0, H - 1):
            for x in range(W):
                if row[x] not in WALL_CHARS:
                    row[x] = "#"
        out.append("".join(row))
    while len(out) < H:
        out.append("#" * W)
    return tuple(out)


def template_level(title: str = "Новая карта") -> Level:
    """A clean open arena: only the one-cell wall frame, no inner walls.

    The whole 30x30 interior is open floor with the two shields, three masks
    and the exit placed on it; the player is free to sculpt any layout.
    """
    rows = [["#"] * W for _ in range(H)]
    for y in range(1, H - 1):
        for x in range(1, W - 1):
            rows[y][x] = "."
    placements = {
        (9, 15): "A",
        (9, 19): "B",
        (13, 15): "m",
        (16, 15): "m",
        (19, 15): "m",
        (23, 15): "G",
    }
    for (x, y), ch in placements.items():
        rows[y][x] = ch
    return Level(number=1, title=title, rows=tuple("".join(r) for r in rows))


# ---------------------------------------------------------------------------
# JSON / Python / text formats
# ---------------------------------------------------------------------------
def _coerce_rows(raw, context: str = "map") -> tuple[str, ...]:
    if isinstance(raw, str):
        lines = raw.replace("\r\n", "\n").replace("\r", "\n").strip("\n").split("\n")
        # Also accept a map pasted as one 1024-character blob.
        if len(lines) == 1 and len(lines[0]) == W * H:
            blob = lines[0]
            lines = [blob[y * W:(y + 1) * W] for y in range(H)]
    elif isinstance(raw, (list, tuple)):
        lines = [str(line).rstrip("\r") for line in raw]
    else:
        raise MapFileError(f"{context}: поле rows должно быть строкой или списком строк")
    return tuple(lines)


def _coerce_version(raw, context: str = "map") -> int:
    """Parse the per-map revision integer; missing means version 1."""
    if raw is None:
        return 1
    if isinstance(raw, bool):
        raise MapFileError(f"{context}: поле version должно быть целым числом")
    try:
        return int(raw)
    except (TypeError, ValueError):
        raise MapFileError(f"{context}: поле version должно быть целым числом") from None


def levels_from_data(data, default_title: str = "Карта") -> list[Level]:
    """Build levels from already parsed JSON-like data."""
    entries = None
    if isinstance(data, dict):
        if "maps" in data:
            entries = data["maps"]
        elif "rows" in data or "map" in data:
            entries = [data]
        else:
            raise MapFileError("В файле нет списка карт (maps)")
    elif isinstance(data, list):
        entries = data
    else:
        raise MapFileError("Корень файла карт должен быть объектом или списком")
    if not isinstance(entries, list) or not entries:
        raise MapFileError("Список карт пуст")

    levels: list[Level] = []
    for i, entry in enumerate(entries, start=1):
        if isinstance(entry, dict):
            title = str(entry.get("title") or f"{default_title} {i}")
            raw = entry.get("rows", entry.get("map"))
            if raw is None:
                raise MapFileError(f"Карта {i}: нет поля rows")
            rows = _coerce_rows(raw, f"Карта {i}")
            version = _coerce_version(entry.get("version"), f"Карта {i}")
            settings_raw = entry.get("settings", entry.get("level_settings"))
            try:
                settings = LevelSettings.from_data(settings_raw)
            except ValueError as exc:
                raise MapFileError(f"Карта {i}: {exc}") from exc
        elif isinstance(entry, (list, tuple, str)):
            title = f"{default_title} {i}"
            rows = _coerce_rows(entry, f"Карта {i}")
            settings = LevelSettings()
            version = 1
        else:
            raise MapFileError(f"Карта {i}: неожиданный формат записи")
        levels.append(Level(number=i, title=title, rows=rows,
                            settings=settings, version=version))
    return levels


def levels_from_json(text: str, default_title: str = "Карта") -> list[Level]:
    try:
        data = json.loads(text)
    except Exception as exc:
        raise MapFileError(f"Некорректный JSON: {exc}") from exc
    return levels_from_data(data, default_title=default_title)


def _is_coord_pair(value: object) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(item, int) and not isinstance(item, bool) for item in value)
    )


def _pretty_json(value: object, indent: int = 0) -> str:
    """Pretty-print JSON while keeping ``[x,y]`` coordinate pairs inline."""
    if isinstance(value, dict):
        if not value:
            return "{}"
        pad = " " * (indent + 2)
        items = [
            f"{pad}{json.dumps(str(key), ensure_ascii=False)}: "
            f"{_pretty_json(item, indent + 2)}"
            for key, item in value.items()
        ]
        return "{\n" + ",\n".join(items) + "\n" + " " * indent + "}"
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        if _is_coord_pair(value):
            return json.dumps(list(value), ensure_ascii=False, separators=(",", ":"))
        pad = " " * (indent + 2)
        items = [f"{pad}{_pretty_json(item, indent + 2)}" for item in value]
        return "[\n" + ",\n".join(items) + "\n" + " " * indent + "]"
    return json.dumps(value, ensure_ascii=False)


def pack_to_json(levels: Sequence[Level], title: str = "") -> str:
    maps = []
    for lv in levels:
        entry = {"title": lv.title, "version": int(lv.version),
                 "rows": list(lv.rows)}
        if not lv.settings.is_empty:
            entry["settings"] = lv.settings.to_dict()
        maps.append(entry)
    payload = {
        "format": MAP_FORMAT,
        "version": MAP_VERSION,
        "title": title,
        "maps": maps,
    }
    return _pretty_json(payload)


def render_python_module(levels: Sequence[Level], title: str = "", *,
                         docstring: str | None = None,
                         preamble: Sequence[str] = ()) -> str:
    """Render levels as an embeddable Python map-pack module.

    The output always defines the same five top-level names
    (``PACK_TITLE``, ``LEVEL_TITLES``, ``LEVEL_MAPS``, ``LEVEL_SETTINGS``,
    ``LEVEL_VERSIONS``), so a saved ``.py`` pack can be pasted into any
    project using these constants without reformatting the map block.
    """
    lines: list[str] = [
        docstring or '"""Карты XOR, экспортированные из редактора."""',
        "",
    ]
    for extra in preamble:
        lines.append(str(extra))
    if preamble:
        lines.append("")
    lines.extend([
        f"PACK_TITLE = {title!r}",
        "LEVEL_TITLES = [",
    ])
    for lv in levels:
        lines.append(f"    {lv.title!r},")
    lines.append("]")
    lines.append("")
    lines.append("LEVEL_VERSIONS = {")
    for number, lv in enumerate(levels, start=1):
        lines.append(f"    {number}: {int(lv.version)},")
    lines.append("}")
    lines.append("")
    lines.append("# number (1-based) -> 32 rows of 32 map characters")
    lines.append("LEVEL_MAPS: dict[int, tuple[str, ...]] = {")
    for number, lv in enumerate(levels, start=1):
        lines.append(f"    {number}: (")
        for row in lv.rows:
            lines.append(f"        {row!r},")
        lines.append("    ),")
    lines.append("}")
    lines.append("")
    lines.append("# Дополнительные настройки объектов по уровням (не меняют карту)")
    if any(not lv.settings.is_empty for lv in levels):
        lines.append("LEVEL_SETTINGS = {")
        for number, lv in enumerate(levels, start=1):
            if not lv.settings.is_empty:
                lines.append(f"    {number}: {lv.settings.to_dict()!r},")
        lines.append("}")
    else:
        lines.append("LEVEL_SETTINGS = {}")
    lines.append("")
    return "\n".join(lines)


def _levels_from_python_source(text: str, default_title: str = "Карта") -> list[Level]:
    namespace: dict = {}
    try:
        exec(compile(text, "<map-pack>", "exec"), {"__name__": "xor_map_pack"}, namespace)
    except Exception as exc:
        raise MapFileError(f"Не удалось прочитать Python-модуль карт: {exc}") from exc
    maps = namespace.get("LEVEL_MAPS")
    if not isinstance(maps, dict) or not maps:
        raise MapFileError("В Python-файле нет словаря LEVEL_MAPS")
    titles = namespace.get("LEVEL_TITLES") or []
    try:
        keys = sorted(maps, key=lambda k: int(k))
    except Exception:
        keys = list(maps.keys())
    levels: list[Level] = []
    settings_by_key = (namespace.get("LEVEL_SETTINGS")
                       or namespace.get("level_settings") or {})
    if not isinstance(settings_by_key, dict):
        raise MapFileError("LEVEL_SETTINGS должен быть словарём")
    versions = namespace.get("LEVEL_VERSIONS") or namespace.get("level_versions") or {}
    for i, key in enumerate(keys, start=1):
        rows = _coerce_rows(maps[key], f"Карта {i}")
        if isinstance(titles, dict):
            title = str(titles.get(key) or titles.get(str(key)) or f"{default_title} {i}")
        elif isinstance(titles, (list, tuple)) and i - 1 < len(titles):
            title = str(titles[i - 1])
        else:
            title = f"{default_title} {i}"
        raw_settings = settings_by_key.get(key, settings_by_key.get(str(key)))
        try:
            settings = LevelSettings.from_data(raw_settings)
        except ValueError as exc:
            raise MapFileError(f"Карта {i}: {exc}") from exc
        raw_version = None
        if isinstance(versions, dict):
            raw_version = versions.get(key, versions.get(str(key)))
        elif isinstance(versions, (list, tuple)) and i - 1 < len(versions):
            raw_version = versions[i - 1]
        version = _coerce_version(raw_version, f"Карта {i}")
        levels.append(Level(number=i, title=title, rows=rows,
                            settings=settings, version=version))
    return levels


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".xormap-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def dump_map_text(levels: Sequence[Level], suffix: str = ".json",
                  title: str = "") -> str:
    suffix = suffix.lower()
    if suffix == ".py":
        return render_python_module(levels, title)
    if suffix in (".txt", ".map"):
        if len(levels) != 1:
            raise MapFileError("В текстовый файл можно сохранить только одну карту")
        if not levels[0].settings.is_empty:
            raise MapFileError(
                "Настройки объектов сохраняются только в JSON или Python-модуль"
            )
        return "\n".join(levels[0].rows) + "\n"
    return pack_to_json(levels, title)


def save_map_file(path: str | os.PathLike, levels: Sequence[Level],
                  title: str = "") -> Path:
    """Save a map pack.  ``.py`` writes a Python module, ``.txt``/``.map`` a
    single plain map, everything else JSON."""
    dest = Path(path)
    text = dump_map_text(levels, dest.suffix, title)
    _atomic_write_text(dest, text)
    return dest


def load_map_text(text: str, suffix: str = ".json", path: Path | None = None) -> list[Level]:
    """Parse a map pack from text; falls back to a plain 32-line map."""
    default_title = path.stem if path is not None else "Карта"
    if suffix.lower() == ".py":
        return _levels_from_python_source(text, default_title)
    try:
        return levels_from_json(text, default_title=default_title)
    except MapFileError as json_exc:
        lines = [ln.rstrip("\r") for ln in text.replace("\r\n", "\n").strip("\n").split("\n")]
        if len(lines) == H and all(len(line) == W for line in lines):
            return [Level(number=1, title=default_title, rows=tuple(lines))]
        raise json_exc


def load_map_file(path: str | os.PathLike) -> list[Level]:
    """Load a map pack from JSON, Python module or plain-text map."""
    src = Path(path)
    if not src.is_file():
        raise MapFileError(f"Файл не найден: {src}")
    try:
        text = src.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise MapFileError(f"Не удалось прочитать файл: {exc}") from exc
    levels = load_map_text(text, src.suffix, src)
    if not levels:
        raise MapFileError("В файле нет карт")
    return levels


def export_embedded_maps(path: str | os.PathLike, levels: Sequence[Level] | None = None,
                         title: str = "Встроенные карты XOR") -> Path:
    """Export the embedded 15 levels (or ``levels``) to ``path``."""
    if levels is None:
        from .maps import embedded_levels

        levels = embedded_levels()
    return save_map_file(path, levels, title=title)


def renumber(levels: Sequence[Level]) -> list[Level]:
    return [Level(number=i, title=lv.title, rows=tuple(lv.rows),
                  settings=lv.settings, version=lv.version)
            for i, lv in enumerate(levels, start=1)]


def pack_title(levels: Sequence[Level], custom: bool = False) -> str:
    if custom:
        return f"Пользовательский набор · {len(levels)} карт"
    return f"{len(levels)} карт из встроенного набора"
