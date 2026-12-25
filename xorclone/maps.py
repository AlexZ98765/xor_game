"""Level layouts for the XOR clone.

The 15 levels are embedded in :mod:`xorclone.level_data` as a plain dictionary,
so the application (including a PyInstaller ``--onefile`` build) needs no
external map file at runtime.  That module is generated from the canonical map
sheet ``XOR.png`` by ``tools/export_levels.py``.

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
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

TILE = 24
GRID = 32
MAP_PX = TILE * GRID          # 768
STRIDE = MAP_PX + 64          # 832
ORIGIN_X = 1
ORIGIN_Y = 35
COLS = 5
ROWS = 3
LEVEL_COUNT = 15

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
    "614d701b": "A",   # Magus shield (starts active)
    "d794ffa3": "B",   # Questor shield
}

LEVEL_TITLES: list[str] = [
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

# Letters revealed as levels are completed (Spectrum version).
# Missing letters of the final anagram are shown as dots.
LEVEL_LETTERS: list[str] = [
    "L", "·", "U", "F", "·", "T", "·", "I", "·", "E", "C", "·", "E", "·", "D",
]
FINAL_WORD = "DECEITFUL"

# Which levels are gated behind another one (level numbers are 1-based).
UNLOCK_RULES: dict[int, int] = {11: 10, 13: 12, 15: 14}

DEFAULT_IMAGE = Path(__file__).resolve().parent.parent / "XOR.png"

class MapImageError(RuntimeError):
    """Raised when XOR.png cannot be parsed as the expected sheet."""


@dataclass(frozen=True)
class Level:
    number: int          # 1..15
    title: str
    rows: tuple[str, ...]

    @property
    def letter(self) -> str:
        # Custom/generated maps use numbers beyond 15 and have no secret letter.
        if 1 <= self.number <= len(LEVEL_LETTERS):
            return LEVEL_LETTERS[self.number - 1]
        return "·"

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
    """Return the 15 levels stored in :mod:`xorclone.level_data`.

    The application uses these by default, so it starts without touching the
    filesystem and keeps working inside a PyInstaller one-file bundle.
    """
    from . import level_data

    levels: list[Level] = []
    for number in range(1, LEVEL_COUNT + 1):
        rows = tuple(level_data.LEVEL_MAPS[number])
        levels.append(Level(number=number, title=LEVEL_TITLES[number - 1], rows=rows))
    return levels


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
    for index in range(LEVEL_COUNT):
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
        levels.append(
            Level(number=index + 1, title=LEVEL_TITLES[index], rows=tuple(rows))
        )
    return levels


def next_available_level(completed: Iterable[int]) -> int | None:
    """First level that has not been completed yet (the only next open one)."""
    done = set(completed)
    for number in range(1, LEVEL_COUNT + 1):
        if number not in done:
            return number
    return None


def is_unlocked(level_number: int, completed: Iterable[int]) -> bool:
    """Completed levels stay open; of the rest only the next one is available."""
    done = set(completed)
    if level_number in done:
        return True
    return level_number == next_available_level(done)
