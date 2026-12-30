"""Macro parsing, storage and rich-text rendering for editable game messages.

A message is plain text with inline object macros.  In saved maps/configuration
a macro stores only the object identifier: ``[s]``.  In the editor it is shown
as ``[s: Рыба]`` (identifier and current name from :mod:`xorclone.objects`).
For backwards compatibility old ``[Рыба]`` name macros are still resolved when
parsing/rendering or when old maps are loaded, and are normalized to ``[s]``.
A macro renders as an inline tile picture inside the text; line breaks happen
only where the author put them.
"""

from __future__ import annotations

import base64
import functools
import html
import re

from .objects import OBJECTS, OBJECTS_BY_ID, object_name

MACRO_RE = re.compile(r"\[([^\[\]\n]+)\]")


def _macro_aliases() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for obj in OBJECTS:
        name = object_name(obj.id).strip()
        if not name:
            continue
        mapping[name.casefold()] = obj.id
        if " (" in name:
            short = name.split(" (", 1)[0].strip()
            if short:
                mapping.setdefault(short.casefold(), obj.id)
    return mapping


def resolve_macro_id(token: str) -> str | None:
    """Return the object identifier for a macro token, or ``None``."""
    raw = str(token).strip()
    if not raw:
        return None
    # Canonical stored macro: [s]
    if raw in OBJECTS_BY_ID:
        return raw
    # Visible editor macro: [s: Рыба], [s — Рыба] or [s - Рыба].
    for sep in (":", "—", "–"):
        if sep in raw:
            ident = raw.split(sep, 1)[0].strip()
            if ident in OBJECTS_BY_ID:
                return ident
    # Legacy name macro: [Рыба] / [H-поле] etc.
    return _macro_aliases().get(raw.casefold())


def resolve_macro_name(name: str) -> str | None:
    """Backward-compatible alias returning the object identifier."""
    return resolve_macro_id(name)


def canonical_macro(ident: str) -> str:
    """Stored form of a macro token (identifier only)."""
    return f"[{ident}]"


def visible_macro(ident: str) -> str:
    """Editor form of a macro token: identifier and current object name."""
    return f"[{ident}: {object_name(ident)}]"


def macro_insert_text(ident: str) -> str:
    """Text inserted into a message from the macro dropdown."""
    if ident not in OBJECTS_BY_ID:
        return ""
    return visible_macro(ident)


def normalize_message_macros(text: str | None) -> str:
    """Convert every recognized macro in ``text`` to its stored ``[id]`` form."""
    raw = "" if text is None else str(text)

    def repl(match: re.Match[str]) -> str:
        ident = resolve_macro_id(match.group(1))
        return canonical_macro(ident) if ident is not None else match.group(0)

    return MACRO_RE.sub(repl, raw)


def display_message_macros(text: str | None) -> str:
    """Expand stored ``[id]`` macros for editing as ``[id: Имя]``."""
    raw = "" if text is None else str(text)

    def repl(match: re.Match[str]) -> str:
        ident = resolve_macro_id(match.group(1))
        return visible_macro(ident) if ident is not None else match.group(0)

    return MACRO_RE.sub(repl, raw)


def parse_message(text: str | None) -> list[tuple[str, str]]:
    """Split a message into ``("text", str)`` and ``("icon", id)`` tokens."""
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
        ident = resolve_macro_id(match.group(1))
        if ident is not None:
            tokens.append(("icon", ident))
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
