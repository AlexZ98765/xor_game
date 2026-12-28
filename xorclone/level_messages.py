"""Macro parsing and rich-text rendering for editable game messages.

A message is plain text; ``[Рыба]``-style macros are resolved by the object
name shown in the editor palette (case-insensitive, short names without a
parenthetical suffix also work).  A macro renders as an inline tile picture
inside the text; line breaks happen only where the author put them.
"""

from __future__ import annotations

import base64
import functools
import html
import re

from .levelkit import TILE_NAMES

MACRO_RE = re.compile(r"\[([^\[\]\n]+)\]")


@functools.lru_cache(maxsize=1)
def _macro_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for ch, label in TILE_NAMES.items():
        name = str(label).strip()
        if not name:
            continue
        mapping[name.casefold()] = ch
        if " (" in name:
            short = name.split(" (", 1)[0].strip()
            if short:
                mapping.setdefault(short.casefold(), ch)
        # Also accept the raw tile symbol for convenience, e.g. [K].
        mapping.setdefault(ch.casefold(), ch)
    return mapping


def resolve_macro_name(name: str) -> str | None:
    """Return the tile character for macro ``name`` or ``None`` if unknown."""
    key = str(name).strip().casefold()
    if not key:
        return None
    return _macro_map().get(key)


def parse_message(text: str | None) -> list[tuple[str, str]]:
    """Split a message into ``("text", str)`` and ``("icon", char)`` tokens."""
    raw = "" if text is None else str(text)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    tokens: list[tuple[str, str]] = []

    def add_text(value: str) -> None:
        if not value:
            return
        if tokens and tokens[-1][0] == "text":
            tokens[-1] = ("text", tokens[-1][1] + value)
        else:
            tokens.append(("text", value))

    pos = 0
    for match in MACRO_RE.finditer(raw):
        if match.start() > pos:
            add_text(raw[pos:match.start()])
        ch = resolve_macro_name(match.group(1))
        if ch is not None:
            tokens.append(("icon", ch))
        else:
            add_text(match.group(0))
        pos = match.end()
    if pos < len(raw):
        add_text(raw[pos:])
    return tokens


@functools.lru_cache(maxsize=256)
def icon_data_uri(ch: str, px: int = 48) -> str:
    """Render a tile character as a PNG data URI for rich text."""
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage, QPainter

    from . import tiles

    size = max(8, int(px))
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.scale(size / 24.0, size / 24.0)
        if ch == ".":
            tiles.draw_floor_cell(p, 0.0, 0.0, 24.0, 0, 0)
        else:
            tiles.draw_tile(p, 0.0, 0.0, 24.0, ch, t=0.0)
    finally:
        p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    encoded = base64.b64encode(bytes(data)).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def render_message_html(text: str | None, *, icon_px: int = 40) -> str:
    """Render a message to HTML with inline tile pictures.

    Macros are inserted directly into the text flow; only explicit ``\\n``
    characters in the source message become line breaks.
    """
    tokens = parse_message(text)
    parts: list[str] = []
    for kind, value in tokens:
        if kind == "text":
            parts.append(html.escape(value, quote=False).replace("\n", "<br>"))
        else:
            uri = icon_data_uri(value, 48)
            size = int(icon_px)
            parts.append(
                f'<img src="{uri}" width="{size}" height="{size}" '
                'style="vertical-align: middle;">'
            )
    return "".join(parts)
