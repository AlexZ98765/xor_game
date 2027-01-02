"""Level layouts for the XOR clone.

The built-in levels are embedded in :mod:`xorclone.level_data` as a JSON map
pack (the exact format saved by the editor), so the application (including a
PyInstaller ``--onefile`` build) needs no external map file at runtime.  That
module is generated from the canonical map sheet ``XOR.png`` by
``tools/export_levels.py`` and can be replaced with any saved pack.

:func:`extract_levels` can still parse ``XOR.png`` directly; it is used by the
export script, by the tests and by the optional ``python main.py --map`` mode.

The sheet is a 5 x 3 grid of 768x768 maps.  The surrounding frame is 32 px of
black between maps, so map ``i`` starts at::

    x0 = 1 + 832 * (i % 5)
    y0 = 35 + 832 * (i // 5)

Every map is a 32x32 grid of 24x24 pixel tiles.  Each distinct tile is
identified by the MD5 digest of its raw RGB bytes.  The digest table below was
produced from the 17 unique tiles found in XOR.png; the tiles are then mapped
to the characters understood by :mod:`xorclone.engine`.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from . import config, level_data
from .level_messages import normalize_message_macros

TILE = 24
GRID = 32
MAP_PX = TILE * GRID          # 768
STRIDE = MAP_PX + 64          # 832
ORIGIN_X = 1
ORIGIN_Y = 35
COLS = 5
ROWS = 3
SHEET_LEVEL_COUNT = COLS * ROWS  # maps on the canonical XOR.png sheet

# The built-in pack is stored in level_data.py as the exact JSON format used
# by map files saved from the editor (format/version/title/maps).  Keeping the
# count dynamic lets a saved pack of any size replace the standard one.
_EMBEDDED_PACK = getattr(level_data, "LEVEL_PACK", None)
if _EMBEDDED_PACK is None and hasattr(level_data, "LEVEL_PACK_JSON"):
    _EMBEDDED_PACK = json.loads(level_data.LEVEL_PACK_JSON)
if (not isinstance(_EMBEDDED_PACK, dict)
        or not isinstance(_EMBEDDED_PACK.get("maps"), list)
        or not _EMBEDDED_PACK["maps"]):
    raise ValueError("level_data.py: LEVEL_PACK должен содержать непустой список maps")
_EMBEDDED_MAPS = _EMBEDDED_PACK["maps"]
LEVEL_COUNT = len(_EMBEDDED_MAPS)
PACK_TITLE = str(_EMBEDDED_PACK.get("title") or "")

# MD5(cell_rgb_bytes)[:8] -> map character
TILE_HASHES: dict[str, str] = {
    "feed547d": "#",   # red brick wall
    "484932a8": "!",   # cracked red brick wall (still solid wall)
    "442f447d": ".",   # empty floor
    "a4fb7be3": "m",   # happy mask (collect)
    "c5d68d9c": "s",   # fish (falls, pushed sideways)
    "ae365f9f": "c",   # chicken (runs left, pushed up/down)
    "2887ef57": "g",   # horizontal force field (green diamonds)
    "25af0898": "w",   # vertical force field (cyan waves)
    "11be5b1e": "b",   # H-bomb: falls, explodes horizontally
    "bd50879c": "p",   # V-bomb: runs left, explodes vertically
    "cbc4865c": "d",   # doll (slides when pushed)
    "85a734af": "x",   # sad mask switch (toggles walls)
    "7c070157": "t",   # map piece
    "202a65da": "G",   # exit door
    "78aa273c": "T",   # "Beam Me Up Scotty" teleport
    "614d701b": "B",   # Magus shield
    "d794ffa3": "A",   # Questor shield (starts active)
}

SHEET_TITLES: list[str] = [
    "Dots and Waves",
    "Something Fishy",
    "Chicken Supreme",
    "Explosive Mixture",
    "Henry's Anguish",
    "The Dolls' House",
    "Dolly's Revenge",
    "Enlightenment",
    "The Challenge",
    "Patience Pending",
    "Razor Edge",
    "The Happy Hour",
    "Deja Vu",
    "Penultimate",
    "The Decoder",
]

LEVEL_TITLES: list[str] = [
    str(entry.get("title") or f"Карта {i}")
    if isinstance(entry, dict) else f"Карта {i}"
    for i, entry in enumerate(_EMBEDDED_MAPS, start=1)
]

DEFAULT_IMAGE = Path(__file__).resolve().parent.parent / "XOR.png"


def new_objects_visible(save=None) -> bool:
    """Whether the extended (new) objects may be shown right now.

    ``config.SHOW_NEW_OBJECTS = True`` exposes them immediately (handy for
    development).  When False they unlock only after all 15 base levels are
    completed.
    """
    if getattr(config, "SHOW_NEW_OBJECTS", False):
        return True
    return bool(save is not None
                and getattr(save, "all_base_completed", False))


def hard_levels() -> dict[int, Level]:
    """Return hard variants keyed by base level number (1..LEVEL_COUNT).

    Entries are read from :mod:`xorclone.hard_level_data`; ``null`` slots
    simply mean that the corresponding base level has no hard variant yet.
    """
    from . import hard_level_data
    from .levelkit import levels_from_data

    try:
        data = json.loads(hard_level_data.HARD_LEVELS_JSON)
    except Exception as exc:
        raise ValueError(f"hard_level_data.py: некорректный JSON: {exc}") from exc
    entries = data.get("maps") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("hard_level_data.py: нет списка maps")
    result: dict[int, Level] = {}
    for number, entry in enumerate(entries[:LEVEL_COUNT], start=1):
        if not isinstance(entry, dict):
            continue
        fallback = (f"{LEVEL_TITLES[number - 1]} — усложнённый"
                    if number - 1 < len(LEVEL_TITLES)
                    else f"Уровень {number} — усложнённый")
        entry = dict(entry)
        entry.setdefault("title", fallback)
        try:
            parsed = levels_from_data({"maps": [entry]},
                                      default_title=fallback)[0]
        except Exception as exc:
            raise ValueError(
                f"hard_level_data.py: уровень {number}: {exc}"
            ) from exc
        result[number] = Level(number=number, title=parsed.title,
                               rows=parsed.rows, settings=parsed.settings,
                               version=parsed.version)
    return result

class MapImageError(RuntimeError):
    """Raised when XOR.png cannot be parsed as the expected sheet."""


@dataclass(frozen=True)
class LevelSettings:
    """Необязательные настройки объектов карты (хранятся отдельно от rows).

    ``messages``: ``(x, y, text)`` — сообщения, всплывающие при ударе/уничтожении
    неподвижного объекта в клетке.
    ``min_masks``: ``(x, y, counter)`` — счётчик минимального количества масок
    для выхода у объекта «Сюрприз» (``X``); 0/отсутствие — не настроен.
    ``extra_moves``: ``(x, y, moves)`` — изменение ходов при активации
    «Сюрприза»: положительное число прибавляется к оставшимся ходам и лимиту,
    отрицательное уменьшает оставшиеся ходы; 0/отсутствие — не настроено.
    ``teleports``: ``(x, y, teleport_id, entry_only)`` — настройки новых
    телепортов ``P``: идентификатор пары (0 — стандартная пара без ID)
    и флаг «только вход».
    ``device_ids``: ``(x, y, device_id)`` — числовые идентификаторы объектов
    «Рычаг» ``L``, «Ворота» ``n``, «Выключатель» ``o`` и «Барьер» ``N``
    (0/отсутствие — идентификатор по умолчанию).  Одинаковый ID связывает
    рычаги с воротами, а выключатели — с барьером; один ID может быть у
    любого количества объектов.
    ``dense_fog``: ``(x, y)`` — клетки густого тумана (оверлей поверх любого
    объекта, не меняющий саму карту).
    ``messages``, ``start_message`` и ``final_message`` поддерживают
    макросы-картинки; в конфигурации карты хранится только идентификатор
    объекта вида ``[s]`` (старые макросы по имени вроде ``[Рыба]`` при
    загрузке преобразуются в идентификатор).  ``start_message`` /
    ``final_message`` показываются перед стартом уровня и после его
    завершения.
    """

    messages: tuple[tuple[int, int, str], ...] = ()
    min_masks: tuple[tuple[int, int, int], ...] = ()
    teleports: tuple[tuple[int, int, int, bool], ...] = ()
    dense_fog: tuple[tuple[int, int], ...] = ()
    start_message: str = ""
    final_message: str = ""
    extra_moves: tuple[tuple[int, int, int], ...] = ()
    device_ids: tuple[tuple[int, int, int], ...] = ()

    def __post_init__(self) -> None:
        msgs = tuple(sorted(
            (int(x), int(y), normalize_message_macros(str(text).strip()))
            for x, y, text in self.messages if str(text).strip()
        ))
        mins = tuple(sorted(
            (int(x), int(y), int(count))
            for x, y, count in self.min_masks if int(count) > 0
        ))
        tels: dict[tuple[int, int], tuple[int, bool]] = {}
        for x, y, tid, only in self.teleports:
            x, y = int(x), int(y)
            tid = max(0, int(tid))
            only = bool(only)
            if tid > 0 or only:
                tels[(x, y)] = (tid, only)
            else:
                tels.pop((x, y), None)
        teleports = tuple(
            (x, y, tid, only)
            for (x, y), (tid, only) in sorted(tels.items())
        )
        fog = tuple(sorted({
            (int(x), int(y)) for x, y in self.dense_fog
        }))
        start_message = ("" if self.start_message is None else
                         normalize_message_macros(str(self.start_message).strip()))
        final_message = ("" if self.final_message is None else
                         normalize_message_macros(str(self.final_message).strip()))
        extras = tuple(sorted(
            (int(x), int(y), int(moves))
            for x, y, moves in self.extra_moves if int(moves) != 0
        ))
        device_map: dict[tuple[int, int], int] = {}
        for x, y, did in self.device_ids:
            x, y = int(x), int(y)
            did = max(0, int(did))
            if did > 0:
                device_map[(x, y)] = did
            else:
                device_map.pop((x, y), None)
        devices = tuple(
            (x, y, did)
            for (x, y), did in sorted(device_map.items())
        )
        object.__setattr__(self, "messages", msgs)
        object.__setattr__(self, "min_masks", mins)
        object.__setattr__(self, "teleports", teleports)
        object.__setattr__(self, "dense_fog", fog)
        object.__setattr__(self, "start_message", start_message)
        object.__setattr__(self, "final_message", final_message)
        object.__setattr__(self, "extra_moves", extras)
        object.__setattr__(self, "device_ids", devices)

    def __bool__(self) -> bool:
        return bool(self.messages or self.min_masks or self.extra_moves
                    or self.teleports or self.dense_fog or self.start_message
                    or self.final_message or self.device_ids)

    @property
    def is_empty(self) -> bool:
        return not (self.messages or self.min_masks or self.extra_moves
                    or self.teleports or self.dense_fog or self.start_message
                    or self.final_message or self.device_ids)

    def message_at(self, x: int, y: int) -> str | None:
        for mx, my, text in self.messages:
            if mx == x and my == y:
                return text
        return None

    def min_masks_at(self, x: int, y: int) -> int | None:
        for mx, my, count in self.min_masks:
            if mx == x and my == y:
                return count
        return None

    def extra_moves_at(self, x: int, y: int) -> int | None:
        for mx, my, moves in self.extra_moves:
            if mx == x and my == y:
                return moves
        return None

    def configured_cells(self) -> set[tuple[int, int]]:
        """Cells carrying per-object settings (message, Surprise, teleport)."""
        cells = {(x, y) for x, y, _text in self.messages}
        cells.update((x, y) for x, y, _count in self.min_masks)
        cells.update((x, y) for x, y, _moves in self.extra_moves)
        cells.update((x, y) for x, y, _tid, _only in self.teleports)
        cells.update((x, y) for x, y, _did in self.device_ids)
        return cells

    def message_map(self) -> dict[tuple[int, int], str]:
        return {(x, y): text for x, y, text in self.messages}

    def min_masks_map(self) -> dict[tuple[int, int], int]:
        return {(x, y): count for x, y, count in self.min_masks}

    def extra_moves_map(self) -> dict[tuple[int, int], int]:
        return {(x, y): moves for x, y, moves in self.extra_moves}

    def teleport_at(self, x: int, y: int) -> tuple[int, bool]:
        """Return ``(teleport_id, entry_only)`` for a cell (default 0, False)."""
        for tx, ty, tid, only in self.teleports:
            if tx == x and ty == y:
                return tid, only
        return 0, False

    def device_id_at(self, x: int, y: int) -> int:
        """Return the object identifier for a cell (default 0)."""
        for dx, dy, did in self.device_ids:
            if dx == x and dy == y:
                return did
        return 0

    # Aliases with more explicit names for callers.
    def object_id_at(self, x: int, y: int) -> int:
        return self.device_id_at(x, y)

    def identifier_at(self, x: int, y: int) -> int:
        return self.device_id_at(x, y)

    def device_id_map(self) -> dict[tuple[int, int], int]:
        return {(x, y): did for x, y, did in self.device_ids}

    def dense_fog_set(self) -> set[tuple[int, int]]:
        return {(x, y) for x, y in self.dense_fog}

    def with_dense_fog(self, x: int, y: int, present: bool = True) -> "LevelSettings":
        data = self.dense_fog_set()
        point = (int(x), int(y))
        if present:
            data.add(point)
        else:
            data.discard(point)
        fog = tuple(sorted(data))
        return LevelSettings(messages=self.messages,
                             min_masks=self.min_masks,
                             teleports=self.teleports, dense_fog=fog,
                             start_message=self.start_message,
                             final_message=self.final_message,
                             extra_moves=self.extra_moves,
                             device_ids=self.device_ids)

    def with_message(self, x: int, y: int, text: str | None) -> "LevelSettings":
        data = self.message_map()
        x, y = int(x), int(y)
        text = "" if text is None else str(text).strip()
        if text:
            data[(x, y)] = text
        else:
            data.pop((x, y), None)
        msgs = tuple((mx, my, t) for (mx, my), t in sorted(data.items()))
        return LevelSettings(messages=msgs, min_masks=self.min_masks,
                             teleports=self.teleports,
                             dense_fog=self.dense_fog,
                             start_message=self.start_message,
                             final_message=self.final_message,
                             extra_moves=self.extra_moves,
                             device_ids=self.device_ids)

    def with_min_masks(self, x: int, y: int, count: int | None) -> "LevelSettings":
        data = self.min_masks_map()
        x, y = int(x), int(y)
        try:
            n = 0 if count is None else int(count)
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            data[(x, y)] = n
        else:
            data.pop((x, y), None)
        mins = tuple((mx, my, c) for (mx, my), c in sorted(data.items()))
        return LevelSettings(messages=self.messages, min_masks=mins,
                             teleports=self.teleports,
                             dense_fog=self.dense_fog,
                             start_message=self.start_message,
                             final_message=self.final_message,
                             extra_moves=self.extra_moves,
                             device_ids=self.device_ids)

    def with_extra_moves(self, x: int, y: int,
                         moves: int | None) -> "LevelSettings":
        data = self.extra_moves_map()
        x, y = int(x), int(y)
        try:
            n = 0 if moves is None else int(moves)
        except (TypeError, ValueError):
            n = 0
        if n != 0:
            data[(x, y)] = n
        else:
            data.pop((x, y), None)
        extras = tuple((mx, my, m)
                       for (mx, my), m in sorted(data.items()))
        return LevelSettings(messages=self.messages, min_masks=self.min_masks,
                             teleports=self.teleports,
                             dense_fog=self.dense_fog,
                             start_message=self.start_message,
                             final_message=self.final_message,
                             extra_moves=extras,
                             device_ids=self.device_ids)

    def with_swapped_cells(self, a: tuple[int, int],
                           b: tuple[int, int]) -> "LevelSettings":
        """Swap per-cell object settings between two cells (not dense fog)."""
        ax, ay = int(a[0]), int(a[1])
        bx, by = int(b[0]), int(b[1])
        a = (ax, ay)
        b = (bx, by)

        def swap_map(mapping: dict) -> None:
            va = mapping.pop(a, None)
            vb = mapping.pop(b, None)
            if va is not None:
                mapping[b] = va
            if vb is not None:
                mapping[a] = vb

        messages = self.message_map()
        min_masks = self.min_masks_map()
        extra_moves = self.extra_moves_map()
        teleports = {(x, y): (tid, only)
                     for x, y, tid, only in self.teleports}
        device_ids = self.device_id_map()
        swap_map(messages)
        swap_map(min_masks)
        swap_map(extra_moves)
        swap_map(teleports)
        swap_map(device_ids)
        return LevelSettings(
            messages=tuple((x, y, text)
                           for (x, y), text in sorted(messages.items())),
            min_masks=tuple((x, y, count)
                            for (x, y), count in sorted(min_masks.items())),
            extra_moves=tuple((x, y, moves)
                              for (x, y), moves in sorted(extra_moves.items())),
            teleports=tuple((x, y, tid, only)
                            for (x, y), (tid, only) in sorted(teleports.items())),
            device_ids=tuple((x, y, did)
                             for (x, y), did in sorted(device_ids.items())),
            dense_fog=self.dense_fog,
            start_message=self.start_message,
            final_message=self.final_message,
        )

    def with_teleport(self, x: int, y: int, teleport_id: int = 0,
                      entry_only: bool = False) -> "LevelSettings":
        data = {(tx, ty): (tid, only)
                for tx, ty, tid, only in self.teleports}
        x, y = int(x), int(y)
        try:
            tid = max(0, int(teleport_id or 0))
        except (TypeError, ValueError):
            tid = 0
        only = bool(entry_only)
        if tid > 0 or only:
            data[(x, y)] = (tid, only)
        else:
            data.pop((x, y), None)
        tels = tuple((tx, ty, t_id, flag)
                     for (tx, ty), (t_id, flag) in sorted(data.items()))
        return LevelSettings(messages=self.messages,
                             min_masks=self.min_masks, teleports=tels,
                             dense_fog=self.dense_fog,
                             start_message=self.start_message,
                             final_message=self.final_message,
                             extra_moves=self.extra_moves,
                             device_ids=self.device_ids)

    def with_device_id(self, x: int, y: int,
                       device_id: int = 0) -> "LevelSettings":
        data = self.device_id_map()
        x, y = int(x), int(y)
        try:
            did = max(0, int(device_id or 0))
        except (TypeError, ValueError):
            did = 0
        if did > 0:
            data[(x, y)] = did
        else:
            data.pop((x, y), None)
        devices = tuple((dx, dy, did_value)
                        for (dx, dy), did_value in sorted(data.items()))
        return LevelSettings(messages=self.messages,
                             min_masks=self.min_masks,
                             teleports=self.teleports,
                             dense_fog=self.dense_fog,
                             start_message=self.start_message,
                             final_message=self.final_message,
                             extra_moves=self.extra_moves,
                             device_ids=devices)

    def with_object_id(self, x: int, y: int,
                       device_id: int = 0) -> "LevelSettings":
        return self.with_device_id(x, y, device_id)

    def with_identifier(self, x: int, y: int,
                        device_id: int = 0) -> "LevelSettings":
        return self.with_device_id(x, y, device_id)

    def with_start_message(self, text: str | None) -> "LevelSettings":
        text = "" if text is None else str(text).strip()
        return LevelSettings(messages=self.messages, min_masks=self.min_masks,
                             teleports=self.teleports,
                             dense_fog=self.dense_fog,
                             start_message=text,
                             final_message=self.final_message,
                             extra_moves=self.extra_moves,
                             device_ids=self.device_ids)

    def with_final_message(self, text: str | None) -> "LevelSettings":
        text = "" if text is None else str(text).strip()
        return LevelSettings(messages=self.messages, min_masks=self.min_masks,
                             teleports=self.teleports,
                             dense_fog=self.dense_fog,
                             start_message=self.start_message,
                             final_message=text,
                             extra_moves=self.extra_moves,
                             device_ids=self.device_ids)

    def to_dict(self) -> dict:
        """Сериализация в отдельный блок ``settings`` карты."""
        out: dict = {}
        if self.start_message:
            out["start_message"] = self.start_message
        if self.final_message:
            out["final_message"] = self.final_message
        if self.messages:
            out["message"] = [
                {"obj_coords": [x, y], "message_text": text}
                for x, y, text in self.messages
            ]
        if self.min_masks:
            out["min_mask_count"] = [
                {"obj_coords": [x, y], "counter": count}
                for x, y, count in self.min_masks
            ]
        if self.extra_moves:
            out["extra_moves"] = [
                {"obj_coords": [x, y], "moves": moves}
                for x, y, moves in self.extra_moves
            ]
        if self.teleports:
            out["teleport"] = [
                {"obj_coords": [x, y], "id": tid, "entry_only": only}
                for x, y, tid, only in self.teleports
            ]
        if self.device_ids:
            out["device_ids"] = [
                {"obj_coords": [x, y], "id": did}
                for x, y, did in self.device_ids
            ]
        if self.dense_fog:
            out["dense_fog"] = [[x, y] for x, y in self.dense_fog]
        return out

    @classmethod
    def from_data(cls, data) -> "LevelSettings":
        """Разобрать настройки из JSON/Python-словаря.

        Принимает как одиночный объект (как в примере формата), так и список
        объектов для нескольких клеток; координаты — ``[x, y]`` или ``(x, y)``.
        """
        if not data:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("Блок настроек карты должен быть объектом")
        messages: dict[tuple[int, int], str] = {}
        mins: dict[tuple[int, int], int] = {}
        extras: dict[tuple[int, int], int] = {}

        def _coords(raw) -> tuple[int, int]:
            if not isinstance(raw, (list, tuple)) or len(raw) != 2:
                raise ValueError("obj_coords должен быть парой координат (x, y)")
            x, y = int(raw[0]), int(raw[1])
            if not (0 <= x < GRID and 0 <= y < GRID):
                raise ValueError(f"координаты объекта вне карты: ({x}, {y})")
            return x, y

        def _entries(value):
            if isinstance(value, list):
                return value
            if isinstance(value, tuple):
                return list(value)
            if isinstance(value, dict):
                return [value]
            if value is None:
                return []
            raise ValueError("Настройки объекта должны быть объектом или списком")

        msg_raw = data.get("message", data.get("messages"))
        for entry in _entries(msg_raw):
            if not isinstance(entry, dict):
                raise ValueError("Запись message должна быть объектом")
            x, y = _coords(entry.get("obj_coords", entry.get("coords")))
            text = entry.get("message_text", entry.get("text", entry.get("message", "")))
            text = "" if text is None else str(text).strip()
            if text:
                messages[(x, y)] = text

        min_raw = data.get("min_mask_count", data.get("min_masks"))
        for entry in _entries(min_raw):
            if not isinstance(entry, dict):
                raise ValueError("Запись min_mask_count должна быть объектом")
            x, y = _coords(entry.get("obj_coords", entry.get("coords")))
            raw_count = entry.get(
                "counter", entry.get("count", entry.get("min_masks", entry.get("min_mask_count", 0)))
            )
            try:
                count = int(raw_count or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError("counter должен быть целым числом") from exc
            if count > 0:
                mins[(x, y)] = count

        extra_raw = data.get("extra_moves", data.get("extra_move_count",
                            data.get("bonus_moves")))
        for entry in _entries(extra_raw):
            if not isinstance(entry, dict):
                raise ValueError("Запись extra_moves должна быть объектом")
            x, y = _coords(entry.get("obj_coords", entry.get("coords")))
            raw_moves = entry.get(
                "moves", entry.get("extra_moves", entry.get("bonus_moves",
                entry.get("count", entry.get("counter", 0))))
            )
            try:
                moves = int(raw_moves or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError("moves должен быть целым числом") from exc
            if moves != 0:
                extras[(x, y)] = moves

        teleports: dict[tuple[int, int], tuple[int, bool]] = {}
        tel_raw = data.get("teleport", data.get("teleports"))
        for entry in _entries(tel_raw):
            if not isinstance(entry, dict):
                raise ValueError("Запись teleport должна быть объектом")
            x, y = _coords(entry.get("obj_coords", entry.get("coords")))
            raw_id = entry.get(
                "id", entry.get("teleport_id", entry.get("group",
                entry.get("pair", 0)))
            )
            try:
                tid = int(raw_id or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError("id телепорта должен быть целым числом") from exc
            if tid < 0:
                raise ValueError("id телепорта не может быть отрицательным")
            raw_only = entry.get(
                "entry_only", entry.get("only_entry",
                entry.get("input_only", False))
            )
            if isinstance(raw_only, str):
                only = raw_only.strip().lower() in ("1", "true", "yes", "да")
            else:
                only = bool(raw_only)
            if tid > 0 or only:
                teleports[(x, y)] = (tid, only)
            else:
                teleports.pop((x, y), None)

        device_ids: dict[tuple[int, int], int] = {}
        dev_raw = data.get(
            "device_ids", data.get("device_id",
            data.get("object_ids", data.get("object_id",
            data.get("identifiers", data.get("ids")))))
        )
        for entry in _entries(dev_raw):
            if not isinstance(entry, dict):
                raise ValueError("Запись device_ids должна быть объектом")
            x, y = _coords(entry.get("obj_coords", entry.get("coords")))
            raw_id = entry.get(
                "id", entry.get("device_id", entry.get("object_id",
                entry.get("identifier", 0)))
            )
            try:
                did = int(raw_id or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError("id объекта должен быть целым числом") from exc
            if did < 0:
                raise ValueError("id объекта не может быть отрицательным")
            if did > 0:
                device_ids[(x, y)] = did
            else:
                device_ids.pop((x, y), None)

        fog: set[tuple[int, int]] = set()
        fog_raw = data.get("dense_fog", data.get("dense_fog_cells"))
        for entry in _entries(fog_raw):
            if isinstance(entry, dict):
                x, y = _coords(entry.get("obj_coords", entry.get("coords")))
            elif isinstance(entry, (list, tuple)):
                x, y = _coords(entry)
            else:
                raise ValueError("Запись dense_fog должна быть парой координат")
            fog.add((x, y))

        raw_start = data.get("start_message", data.get("start"))
        raw_final = data.get("final_message", data.get("final"))
        start_message = "" if raw_start is None else str(raw_start).strip()
        final_message = "" if raw_final is None else str(raw_final).strip()

        return cls(
            messages=tuple((x, y, text) for (x, y), text in sorted(messages.items())),
            min_masks=tuple((x, y, count) for (x, y), count in sorted(mins.items())),
            teleports=tuple(
                (x, y, tid, only)
                for (x, y), (tid, only) in sorted(teleports.items())
            ),
            dense_fog=tuple(sorted(fog)),
            start_message=start_message,
            final_message=final_message,
            extra_moves=tuple((x, y, moves)
                              for (x, y), moves in sorted(extras.items())),
            device_ids=tuple((x, y, did)
                             for (x, y), did in sorted(device_ids.items())),
        )


@dataclass(frozen=True)
class Level:
    number: int          # 1..LEVEL_COUNT for built-in levels
    title: str
    rows: tuple[str, ...]
    settings: LevelSettings = field(default_factory=LevelSettings)
    version: int = 1     # map revision; bump to invalidate old save completions

    @property
    def text(self) -> str:
        return "\n".join(self.rows)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for row in self.rows:
            for ch in row:
                out[ch] = out.get(ch, 0) + 1
        return out


def map_origin(index: int) -> tuple[int, int]:
    """Top-left pixel of 0-based map ``index`` in XOR.png."""
    return ORIGIN_X + STRIDE * (index % COLS), ORIGIN_Y + STRIDE * (index // COLS)


def _cell_digest(rgb: bytes, width: int, x: int, y: int) -> str:
    return hashlib.md5(rgb).hexdigest()[:8]


def embedded_levels() -> list[Level]:
    """Return the built-in pack stored in :mod:`xorclone.level_data`.

    ``level_data.py`` embeds the same JSON map-pack format that the editor
    saves (``format``/``version``/``title``/``maps`` with per-map ``title``,
    ``version``, ``rows`` and ``settings``), so replacing ``LEVEL_PACK_JSON`` with a saved
    pack swaps all built-in maps, their titles and all object settings.
    The parser is the same :func:`xorclone.levelkit.levels_from_data` used for
    saved map files.  The application uses this at startup, so it keeps
    working inside a PyInstaller one-file bundle without external files.
    """
    from .levelkit import levels_from_data

    pack = getattr(level_data, "LEVEL_PACK", None)
    if pack is None and hasattr(level_data, "LEVEL_PACK_JSON"):
        pack = json.loads(level_data.LEVEL_PACK_JSON)
    return levels_from_data(pack, default_title="Карта")


def load_levels(image_path: str | Path | None = None) -> list[Level]:
    """Load levels for the application.

    Without ``image_path`` the embedded dictionary is used (no external files
    needed).  With a path, ``XOR.png`` is parsed directly (``--map`` mode).
    """
    if image_path is None:
        return embedded_levels()
    return extract_levels(image_path)


def extract_levels(image_path: str | Path = DEFAULT_IMAGE) -> list[Level]:
    """Parse XOR.png and return its 15 levels in reading order."""
    path = Path(image_path)
    if not path.is_file():
        raise MapImageError(f"Map sheet not found: {path}")
    try:
        from PIL import Image
    except ImportError as exc:  # only needed for the optional --map mode
        raise MapImageError(
            "Pillow is required to read XOR.png directly: pip install pillow"
        ) from exc
    with Image.open(path) as im:
        rgb_im = im.convert("RGB")
        if rgb_im.size[0] < 5 * STRIDE - 64 or rgb_im.size[1] < 3 * STRIDE - 64:
            raise MapImageError(
                f"XOR.png is {rgb_im.size[0]}x{rgb_im.size[1]}, expected at least "
                f"{5 * STRIDE - 64}x{3 * STRIDE - 64}"
            )
        buf = rgb_im.tobytes()
        width, height = rgb_im.size

    levels: list[Level] = []
    for index in range(SHEET_LEVEL_COUNT):
        ox, oy = map_origin(index)
        rows: list[str] = []
        unknown: dict[str, tuple[int, int]] = {}
        for ty in range(GRID):
            chars: list[str] = []
            for tx in range(GRID):
                cell = bytearray()
                x0 = ox + tx * TILE
                y0 = oy + ty * TILE
                for row in range(TILE):
                    start = ((y0 + row) * width + x0) * 3
                    cell += buf[start:start + TILE * 3]
                digest = hashlib.md5(cell).hexdigest()[:8]
                ch = TILE_HASHES.get(digest)
                if ch is None:
                    unknown[digest] = (tx, ty)
                    ch = "?"
                chars.append(ch)
            rows.append("".join(chars))
        if unknown:
            sample = ", ".join(f"{d} at {pos}" for d, pos in list(unknown.items())[:4])
            raise MapImageError(
                f"Unrecognised tile in map {index + 1}: {sample}. "
                "Make sure XOR.png is the unmodified 4500x2468 map sheet."
            )
        title = (SHEET_TITLES[index] if index < len(SHEET_TITLES)
                 else f"Уровень {index + 1}")
        levels.append(Level(number=index + 1, title=title, rows=tuple(rows)))
    return levels


def next_available_level(completed: Iterable[int]) -> int | None:
    """First level that has not been completed yet (the only next open one)."""
    done = set(completed)
    for number in range(1, LEVEL_COUNT + 1):
        if number not in done:
            return number
    return None


def show_all_levels() -> bool:
    """Whether ``config.SHOW_ALL_LEVELS`` forces every level/variant open."""
    return bool(getattr(config, "SHOW_ALL_LEVELS", False))


def is_unlocked(level_number: int, completed: Iterable[int] = ()) -> bool:
    """Completed levels stay open; of the rest only the next one is available."""
    if show_all_levels():
        try:
            number = int(level_number)
        except (TypeError, ValueError):
            return False
        return 1 <= number <= LEVEL_COUNT
    done = set(completed)
    if level_number in done:
        return True
    return level_number == next_available_level(done)
