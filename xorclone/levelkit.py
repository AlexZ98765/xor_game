"""Map validation, templates and file formats (pure Python, no Qt).

Used by the map editor and the generator:

* :func:`validate_rows` checks a 32x32 map before it is launched or exported;
* :func:`template_level` returns a small valid starting map;
* :func:`save_map_file` / :func:`load_map_file` read and write map packs in
  JSON (``.json``/``.xormap``), as Python modules with ``LEVEL_MAPS``
  (``.py``, the same shape as :mod:`xorclone.level_data`) or as plain 32-line
  text maps.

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
from .maps import Level

MAP_FORMAT = "xorclone-map-pack"
MAP_VERSION = 1

# Characters in the order they are shown in the editor palette.
TILE_ORDER: tuple[str, ...] = (
    ".", "#", "!", "m", "x", "t", "*", "G", "g", "w",
    "s", "c", "r", "u", "b", "p", "h", "q", "d", "i",
    "L", "o", "n", "N", ">", "<", "^", "v", "z", "f", "l",
    "T", "A", "B",
)

TILE_NAMES: dict[str, str] = {
    ".": "Пол (пусто)",
    "#": "Кирпичная стена",
    "!": "Сломанная стена",
    "m": "Счастливая маска",
    "x": "Маска-переключатель",
    "t": "Фрагмент карты",
    "*": "Солнышко (снимает всю тьму)",
    "G": "Выход",
    "g": "H-поле (голубое)",
    "w": "V-поле (зелёное)",
    "s": "Рыба",
    "c": "Курица",
    "r": "Стриж",
    "u": "Воздушный шарик",
    "b": "H-бомба",
    "p": "V-бомба",
    "h": "Хлопушка",
    "q": "Петарда",
    "d": "Кукла",
    "i": "Каменный истукан",
    "L": "Рычаг",
    "o": "Нажимная плита",
    "n": "Ворота рычага",
    "N": "Ворота плиты",
    ">": "Турникет вправо",
    "<": "Турникет влево",
    "^": "Турникет вверх",
    "v": "Турникет вниз",
    "z": "Ёжик (шипы)",
    "f": "Плетень",
    "l": "Стеклянный забор",
    "T": "Телепорт",
    "A": "Магус (A)",
    "B": "Квестор (B)",
}

VALID_CHARS = frozenset(TILE_NAMES)
WALL_CHARS = frozenset("#!")

# World rule for resting gravity objects (editor/generator authoring rule;
# embedded maps from the original game are validated without it by default):
#   * fish (s) and H-bombs (b) fall down  -> need firm support below;
#   * chickens (c) and V-bombs (p) run left -> need firm support on their left;
#   * swifts (r) and right-bombs (q) fly right -> support on their right;
#   * balloons (u) and up-bombs (h) rise up -> support above.
# Fields and destroyable/passable floor tiles that the object would fly
# through do not count as support in the corresponding direction.
DOWN_GRAVITY_CHARS = frozenset({"s", "b"})
LEFT_GRAVITY_CHARS = frozenset({"c", "p"})
RIGHT_GRAVITY_CHARS = frozenset({"r", "q"})
UP_GRAVITY_CHARS = frozenset({"u", "h"})

# Characters that do not support a mover coming from that side.  Turnstiles
# only pass their own arrow direction; fences and glass are broken by
# self-moving objects; levers/plates are passable floor devices.
_FIELD_PASS_DOWN = frozenset({".", "w", "L", "o", "v", "f", "l"})
_FIELD_PASS_LEFT = frozenset({".", "g", "L", "o", "<", "f", "l"})
_FIELD_PASS_RIGHT = frozenset({".", "g", "L", "o", ">", "f", "l"})
_FIELD_PASS_UP = frozenset({".", "w", "L", "o", "^", "f", "l"})

# Backwards-compatible aliases (old names for the original two directions).
DOWN_UNSUPPORTED = frozenset({".", "w"})
LEFT_UNSUPPORTED = frozenset({".", "g"})

# Hard limits for special tiles on a map.
MAX_TELEPORTS = 2
MAX_MAP_PIECES = 4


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
        return self.counts.get("B", 0), self.counts.get("A", 0)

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
    the left, swifts / right-bombs on the right, balloons / up-bombs above.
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
                    name = "Рыба" if ch == "s" else "H-бомба"
                    if below == ".":
                        what = "висит в воздухе"
                    elif below == "w":
                        what = "висит над V-полем (оно пропускает вниз)"
                    else:
                        what = "не стоит на твёрдой опоре снизу"
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора снизу "
                        "(стена, H-поле, кукла, маска, щит…)",
                    ))
            elif ch in UP_GRAVITY_CHARS:
                above = row_list[y - 1][x]
                if above in _FIELD_PASS_UP:
                    name = "Воздушный шарик" if ch == "u" else "Хлопушка"
                    if above == ".":
                        what = "висит в воздухе"
                    elif above == "w":
                        what = "висит под V-полем (оно пропускает вверх)"
                    else:
                        what = "не имеет твёрдой опоры сверху"
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора сверху "
                        "(стена, H-поле, кукла, маска, щит…)",
                    ))
            elif ch in LEFT_GRAVITY_CHARS:
                left = row_list[y][x - 1]
                if left in _FIELD_PASS_LEFT:
                    name = "Курица" if ch == "c" else "V-бомба"
                    if left == ".":
                        what = "не упирается слева"
                    elif left == "g":
                        what = "упирается в H-поле (оно пропускает влево)"
                    else:
                        what = "не имеет твёрдой опоры слева"
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора слева "
                        "(стена, V-поле, кукла, маска, щит…)",
                    ))
            elif ch in RIGHT_GRAVITY_CHARS:
                right = row_list[y][x + 1]
                if right in _FIELD_PASS_RIGHT:
                    name = "Стриж" if ch == "r" else "Петарда"
                    if right == ".":
                        what = "не упирается справа"
                    elif right == "g":
                        what = "упирается в H-поле (оно пропускает вправо)"
                    else:
                        what = "не имеет твёрдой опоры справа"
                    out.append((
                        x, y,
                        f"{name} в ({x + 1}, {y + 1}) {what}: нужна твёрдая опора справа "
                        "(стена, V-поле, кукла, маска, щит…)",
                    ))
    return out


def gravity_support_errors(rows: Iterable[str] | Level) -> list[str]:
    """Human-readable gravity-support errors (see :func:`gravity_support_problems`)."""
    return [msg for _x, _y, msg in gravity_support_problems(rows)]


def validate_rows(rows: Iterable[str] | Level, *, check_gravity: bool = False) -> Validation:
    """Check geometry, legend characters, borders and mandatory objects.

    With ``check_gravity=True`` the editor's world rule is enforced as well:
    fish / H-bombs must rest on a firm surface below, chickens / V-bombs on
    the left, swifts / right-bombs on the right, balloons / up-bombs above.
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

    if counts.get("B", 0) != 1:
        v.errors.append(f"Нужен ровно один щит Квестор (B), сейчас {counts.get('B', 0)}")
    if counts.get("A", 0) != 1:
        v.errors.append(f"Нужен ровно один щит Магус (A), сейчас {counts.get('A', 0)}")
    if counts.get("G", 0) < 1:
        v.errors.append("Нужен хотя бы один выход (G)")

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

    teleports = counts.get("T", 0)
    if teleports > MAX_TELEPORTS:
        v.errors.append(
            f"Телепортов не может быть больше {MAX_TELEPORTS}, а сейчас {teleports}"
        )
    elif teleports == 1:
        v.warnings.append("Один телепорт не работает: нужно 0 или 2")
    pieces = counts.get("t", 0)
    if pieces > MAX_MAP_PIECES:
        v.errors.append(
            f"Фрагментов карты не может быть больше {MAX_MAP_PIECES}, а сейчас {pieces}"
        )
    elif pieces not in (0, MAX_MAP_PIECES):
        v.warnings.append(
            f"Фрагментов карты обычно {MAX_MAP_PIECES} — они открывают четыре четверти миникарты"
        )

    if not v.errors:
        try:
            GameState(row_list)
        except Exception as exc:  # pragma: no cover - defensive
            v.errors.append(f"Движок отклонил карту: {exc}")
    return v


def validate_level(level: Level) -> Validation:
    return validate_rows(level.rows)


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
        (9, 15): "B",
        (9, 19): "A",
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
        elif isinstance(entry, (list, tuple, str)):
            title = f"{default_title} {i}"
            rows = _coerce_rows(entry, f"Карта {i}")
        else:
            raise MapFileError(f"Карта {i}: неожиданный формат записи")
        levels.append(Level(number=i, title=title, rows=rows))
    return levels


def levels_from_json(text: str, default_title: str = "Карта") -> list[Level]:
    try:
        data = json.loads(text)
    except Exception as exc:
        raise MapFileError(f"Некорректный JSON: {exc}") from exc
    return levels_from_data(data, default_title=default_title)


def pack_to_json(levels: Sequence[Level], title: str = "") -> str:
    payload = {
        "format": MAP_FORMAT,
        "version": MAP_VERSION,
        "title": title,
        "maps": [
            {"title": lv.title, "rows": list(lv.rows)} for lv in levels
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def render_python_module(levels: Sequence[Level], title: str = "") -> str:
    """Render levels as a Python module in the shape of ``level_data.py``."""
    lines: list[str] = [
        '"""Карты XOR, экспортированные из редактора."""',
        "",
        f"PACK_TITLE = {title!r}",
        "LEVEL_TITLES = [",
    ]
    for lv in levels:
        lines.append(f"    {lv.title!r},")
    lines.append("]")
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
    for i, key in enumerate(keys, start=1):
        rows = _coerce_rows(maps[key], f"Карта {i}")
        if isinstance(titles, dict):
            title = str(titles.get(key) or titles.get(str(key)) or f"{default_title} {i}")
        elif isinstance(titles, (list, tuple)) and i - 1 < len(titles):
            title = str(titles[i - 1])
        else:
            title = f"{default_title} {i}"
        levels.append(Level(number=i, title=title, rows=rows))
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
    return [Level(number=i, title=lv.title, rows=tuple(lv.rows))
            for i, lv in enumerate(levels, start=1)]


def pack_title(levels: Sequence[Level], custom: bool = False) -> str:
    if custom:
        return f"Пользовательский набор · {len(levels)} карт"
    return f"{len(levels)} карт из встроенного набора"
