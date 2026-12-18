"""Application icon drawn with the same shield crest as the game.

Used for the window/taskbar icon at runtime and (via ``tools/make_icon.py``)
to generate ``add/xor.ico`` for the Windows executable.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

from . import tiles

SIZE = 512
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _c(color: str, alpha: float = 1.0) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def _spark(p: QPainter, cx: float, cy: float, r: float, color: str) -> None:
    path = QPainterPath()
    path.moveTo(cx, cy - r)
    path.quadTo(cx + r * 0.18, cy - r * 0.18, cx + r, cy)
    path.quadTo(cx + r * 0.18, cy + r * 0.18, cx, cy + r)
    path.quadTo(cx - r * 0.18, cy + r * 0.18, cx - r, cy)
    path.quadTo(cx - r * 0.18, cy - r * 0.18, cx, cy - r)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawPath(path)


def render_icon(size: int = SIZE) -> QImage:
    """Paint the icon in a 256x256 logical space, scaled to ``size`` pixels."""
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / 256.0, size / 256.0)

    # --- rounded tile ---------------------------------------------------
    body = QPainterPath()
    body.addRoundedRect(QRectF(7.0, 7.0, 242.0, 242.0), 58.0, 58.0)
    bg = QLinearGradient(10.0, 8.0, 240.0, 250.0)
    bg.setColorAt(0.0, QColor("#20356b"))
    bg.setColorAt(0.42, QColor("#111d3c"))
    bg.setColorAt(1.0, QColor("#060b17"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(bg))
    p.drawPath(body)

    # soft inner vignette
    shade = QRadialGradient(QPointF(128.0, 96.0), 190.0)
    shade.setColorAt(0.0, _c("#6fb6ff", 0.16))
    shade.setColorAt(0.55, _c("#6fb6ff", 0.0))
    shade.setColorAt(1.0, _c("#02040a", 0.45))
    p.setBrush(QBrush(shade))
    p.drawPath(body)

    # neon border
    border = QLinearGradient(18.0, 14.0, 238.0, 246.0)
    border.setColorAt(0.0, QColor("#7df3ff"))
    border.setColorAt(0.45, QColor("#3ea8ff"))
    border.setColorAt(1.0, QColor("#b18cff"))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QBrush(border), 6.0, Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(body)

    # top glass highlight
    p.setPen(QPen(QColor(220, 245, 255, 70), 2.0, Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(48.0, 13.5), QPointF(208.0, 13.5))

    # --- glow behind the crest ------------------------------------------
    glow = QRadialGradient(QPointF(128.0, 124.0), 112.0)
    glow.setColorAt(0.0, _c("#3ee6ff", 0.38))
    glow.setColorAt(0.55, _c("#3ea8ff", 0.14))
    glow.setColorAt(1.0, _c("#3ea8ff", 0.0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(glow))
    p.drawEllipse(QPointF(128.0, 124.0), 112.0, 112.0)

    # --- shield crest ----------------------------------------------------
    crest = 188.0
    p.save()
    p.translate(128.0 - crest / 2.0, 124.0 - crest / 2.0)
    p.scale(crest / 24.0, crest / 24.0)
    tiles.draw_shield(p, 0, active=True, t=0.0, letter="X")
    p.restore()

    # --- sparkles --------------------------------------------------------
    _spark(p, 50.0, 70.0, 8.0, "#9df6ff")
    _spark(p, 208.0, 182.0, 6.0, "#d9c6ff")
    _spark(p, 196.0, 62.0, 4.0, "#7df3ff")
    _spark(p, 58.0, 192.0, 3.6, "#c9a8ff")

    p.end()
    return img


def make_app_icon() -> QIcon:
    """Multi-resolution :class:`QIcon` for the window and taskbar."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(render_icon(size)))
    return icon
