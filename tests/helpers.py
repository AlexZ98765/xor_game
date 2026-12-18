"""Shared helpers for building tiny synthetic 32x32 maps for engine tests."""

from __future__ import annotations

from xorclone.engine import H, W


def make_rows(
    open_rects: tuple[tuple[int, int, int, int], ...] = (),
    placements: dict[tuple[int, int], str] | list[tuple[int, int, str]] | None = None,
) -> tuple[str, ...]:
    """Return a 32x32 map of walls with the given open rectangles and objects.

    ``open_rects`` are inclusive ``(x0, y0, x1, y1)`` rectangles filled with
    floor.  ``placements`` maps ``(x, y)`` to a map character (or is a list of
    ``(x, y, ch)`` triples).
    """
    rows = [["#"] * W for _ in range(H)]
    for x0, y0, x1, y1 in open_rects:
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                rows[y][x] = "."
    if isinstance(placements, dict):
        items = [(x, y, ch) for (x, y), ch in placements.items()]
    else:
        items = list(placements or [])
    for x, y, ch in items:
        rows[y][x] = ch
    return tuple("".join(row) for row in rows)


def room(
    rect: tuple[int, int, int, int] = (4, 4, 14, 14),
    placements: dict[tuple[int, int], str] | list[tuple[int, int, str]] | None = None,
) -> tuple[str, ...]:
    """A single open room surrounded by walls, with objects placed inside."""
    return make_rows((rect,), placements)


# The two shields are mandatory on every map; these helpers put them far away
# from the action unless a test explicitly places them.
DEFAULT_SHIELDS = {(2, 2): "B", (29, 29): "A"}
