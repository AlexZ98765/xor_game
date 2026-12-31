"""Vector tile art for the modern XOR look.

All tiles are painted with QPainter in a 24x24 logical space and scaled to
whatever cell size the caller needs.  Nothing here touches game state: pass a
map character (the same alphabet used by :mod:`xorclone.maps`) and the
functions draw it.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)

from . import theme

SOLID = Qt.PenStyle.SolidLine
DASH = Qt.PenStyle.DashLine
ROUND_CAP = Qt.PenCapStyle.RoundCap
ROUND_JOIN = Qt.PenJoinStyle.RoundJoin
NO_PEN = Qt.PenStyle.NoPen
NO_BRUSH = Qt.BrushStyle.NoBrush


def _c(color: str | QColor, alpha: float = 1.0) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def _pen(color: str | QColor, width: float, alpha: float = 1.0,
         style: Qt.PenStyle = SOLID, cap: Qt.PenCapStyle = ROUND_CAP,
         join: Qt.PenJoinStyle = ROUND_JOIN) -> QPen:
    pen = QPen(_c(color, alpha), width, style, cap, join)
    return pen


def _glow(p: QPainter, cx: float, cy: float, r: float, color: str | QColor,
          alpha: float = 0.35) -> None:
    g = QRadialGradient(QPointF(cx, cy), r)
    g.setColorAt(0.0, _c(color, alpha))
    g.setColorAt(0.5, _c(color, alpha * 0.38))
    g.setColorAt(1.0, _c(color, 0.0))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(g))
    p.drawEllipse(QPointF(cx, cy), r, r)


def _spark(p: QPainter, cx: float, cy: float, r: float, color: str,
           alpha: float = 1.0) -> None:
    _glow(p, cx, cy, r * 2.6, color, alpha * 0.75)
    p.setPen(_pen("#fff8dc", max(0.6, r * 0.5), alpha))
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        p.drawLine(QPointF(cx + dx * r * 0.45, cy + dy * r * 0.45),
                   QPointF(cx + dx * r, cy + dy * r))
    p.setPen(NO_PEN)
    p.setBrush(_c("#fffbe8", alpha))
    p.drawEllipse(QPointF(cx, cy), max(0.55, r * 0.42), max(0.55, r * 0.42))


# ---------------------------------------------------------------------------
# Floor and walls
# ---------------------------------------------------------------------------
def draw_floor_cell(p: QPainter, x: float, y: float, size: float,
                    gx: int, gy: int) -> None:
    """A single floor tile: rounded dark slab with a faint centre dot."""
    r = QRectF(x + 0.55, y + 0.55, size - 1.1, size - 1.1)
    base = "#0b1327" if ((gx + gy) & 1) == 0 else "#0d1731"
    rad = max(2.0, size * 0.16)
    p.setPen(NO_PEN)
    p.setBrush(QColor(base))
    p.drawRoundedRect(r, rad, rad)
    # soft top highlight so slabs read as glass keys
    p.setPen(_pen("#8fb0ff", 1.0, 0.07))
    p.drawLine(QPointF(r.left() + rad, r.top() + 1.0),
               QPointF(r.right() - rad, r.top() + 1.0))
    p.setPen(NO_PEN)
    p.setBrush(_c("#7ea0ec", 0.10))
    dot = max(0.7, size * 0.038)
    p.drawEllipse(QPointF(x + size / 2.0, y + size / 2.0), dot, dot)


_CRACK_PATHS: tuple[tuple[QPainterPath, float], ...] | None = None


def _wall_crack_paths() -> tuple[tuple[QPainterPath, float], ...]:
    """Masonry-seam crack (chosen variant 3): fractures follow brick joints."""
    global _CRACK_PATHS
    if _CRACK_PATHS is not None:
        return _CRACK_PATHS
    raw = (
        ([(16.2, 1.2), (15.4, 3.6), (16.4, 5.2), (15.6, 6.8),
          (16.2, 8.3)], 1.0),
        ([(16.2, 8.3), (14.6, 7.7), (13.2, 8.6), (11.4, 8.0),
          (10.1, 9.4)], 1.0),
        ([(12.2, 8.3), (11.5, 10.4), (12.8, 12.0), (11.5, 13.8),
          (12.2, 16.0)], 1.0),
        ([(12.2, 16.0), (10.8, 15.5), (9.4, 16.4), (8.2, 16.0)], 0.95),
        ([(8.2, 16.0), (7.4, 18.0), (8.8, 19.6), (8.2, 21.2),
          (8.8, 22.3)], 0.95),
        ([(18.3, 11.1), (19.2, 13.0), (18.4, 14.6), (19.4, 16.0)], 0.78),
        ([(4.1, 16.0), (5.2, 17.1), (4.6, 18.6)], 0.72),
        ([(8.2, 8.3), (7.3, 6.9), (8.0, 5.4)], 0.72),
    )
    paths = []
    for points, width in raw:
        path = QPainterPath()
        path.moveTo(QPointF(*points[0]))
        for pt in points[1:]:
            path.lineTo(QPointF(*pt))
        paths.append((path, width))
    _CRACK_PATHS = tuple(paths)
    return _CRACK_PATHS


def _draw_wall(p: QPainter, cracked: bool = False, ghost: bool = False) -> None:
    if ghost:
        r = QRectF(1.0, 1.0, 22.0, 22.0)
        path = QPainterPath()
        # path.addRoundedRect(r, 3.4, 3.4)
        p.setPen(NO_PEN)
        p.setBrush(_c("#5f7ac8", 0.045 if not cracked else 0.075))
        p.drawPath(path)
        pen = _pen("#7f9cf0", 0.95, 0.30 if not cracked else 0.48, DASH)
        pen.setDashPattern([2.4, 2.2])
        p.setPen(pen)
        p.setBrush(NO_BRUSH)
        p.drawPath(path)
        if cracked:
            p.setBrush(NO_BRUSH)
            for path, width in _wall_crack_paths():
                p.setPen(_pen("#ffb86b", width * 0.9, 0.48))
                p.drawPath(path)
        return

    p.setPen(NO_PEN)
    p.setBrush(_c("#02050c", 0.55))
    p.drawRoundedRect(QRectF(1.0, 2.3, 22.0, 22.0), 3.6, 3.6)

    rect = QRectF(0.8, 0.6, 22.4, 22.4)
    path = QPainterPath()
    path.addRoundedRect(rect, 3.5, 3.5)
    grad = QLinearGradient(0.0, 0.6, 0.0, 23.0)
    grad.setColorAt(0.0, QColor("#3d5899"))
    grad.setColorAt(0.45, QColor("#283e73"))
    grad.setColorAt(1.0, QColor("#152347"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#7ba0f2", 0.8, 0.35))
    p.drawPath(path)

    p.save()
    p.setClipPath(path)
    mortar = QPen(_c("#091126", 0.72), 1.05, SOLID, Qt.PenCapStyle.FlatCap)
    p.setPen(mortar)
    p.drawLine(QPointF(0.8, 8.3), QPointF(23.2, 8.3))
    p.drawLine(QPointF(0.8, 16.0), QPointF(23.2, 16.0))
    for x in (8.2, 16.2):
        p.drawLine(QPointF(x, 0.6), QPointF(x, 8.3))
    for x in (4.1, 12.2, 20.3):
        p.drawLine(QPointF(x, 8.3), QPointF(x, 16.0))
    for x in (8.2, 16.2):
        p.drawLine(QPointF(x, 16.0), QPointF(x, 23.0))

    # tiny glass highlight on the first row of bricks
    hl = _pen("#b9d0ff", 0.8, 0.20)
    p.setPen(hl)
    p.drawLine(QPointF(1.7, 2.3), QPointF(7.3, 2.3))
    p.drawLine(QPointF(9.1, 2.3), QPointF(15.3, 2.3))
    p.drawLine(QPointF(17.1,2.3), QPointF(22.4, 2.3))
    hl2 = _pen("#b9d0ff", 0.8, 0.10)
    p.setPen(hl2)
    p.drawLine(QPointF(1.7, 10.0), QPointF(3.2, 10.0))
    p.drawLine(QPointF(5.0, 10.0), QPointF(11.2, 10.0))
    p.drawLine(QPointF(13.1,10.0), QPointF(19.3, 10.0))
    p.drawLine(QPointF(21.1,10.0), QPointF(22.4, 10.0))
    p.restore()

    if cracked:
        paths = _wall_crack_paths()
        p.setBrush(NO_BRUSH)
        for path, width in paths:
            p.setPen(_pen("#2a1602", width + 0.65, 0.50))
            p.drawPath(path)
        for path, width in paths:
            p.setPen(_pen("#ffc078", width, 0.92))
            p.drawPath(path)


# ---------------------------------------------------------------------------
# Force fields
# ---------------------------------------------------------------------------
# H-field (g): horizontal cyan waves — passes horizontal movement.
# V-field (w): vertical neon-lime diamond threads — passes vertical movement.
def _draw_vfield(p: QPainter, t: float) -> None:
    pulse = 0.5 + 0.5 * math.sin(t * 3.0)
    _glow(p, 12.0, 12.0, 11.6, "#7cff1a", 0.16 + 0.12 * pulse)

    # Три вертикальные «нити» из вытянутых по вертикали ромбов.
    # Каждая колонна покачивается по вертикали своей фазой —
    # колонны «дышат» вразнобой, но ромбы внутри одной колонны
    # движутся синхронно (нить остаётся цельной).
    cols = (4.8, 12.0, 19.2)
    rows = (5.0, 12.0, 19.0)
    rx, ry = 2.5, 3.3
    fill_alpha = 0.72   # прозрачность заливки: 0.72 от прежнего

    # Вертикальное покачивание колонн — фаза по колонне, амплитуда ±0.8
    col_dy = [0.8 * math.sin(t * 2.2 + i * 2.1) for i in range(3)]

    for j, cy in enumerate(rows):
        for i, cx in enumerate(cols):
            # фаза по вертикали — перелив бежит сверху вниз вдоль «нити»
            phase = t * 1.8 + j * 0.9 + i * 0.15
            s = 0.5 + 0.5 * math.sin(phase)
            c_hi = QColor(int(0x9e + (0xd4 - 0x9e) * s), 255,
                          int(0x3d + (0x7a - 0x3d) * s))
            c_lo = QColor(int(0x35 + (0x6f - 0x35) * s),
                          int(0xc5 + (0xea - 0xc5) * s),
                          int(0x1a + (0x2c - 0x1a) * s))
            bright = 1.0 if i == 1 else 0.85

            cy_actual = cy + col_dy[i]

            path = QPainterPath()
            path.moveTo(cx, cy_actual - ry)
            path.lineTo(cx + rx, cy_actual)
            path.lineTo(cx, cy_actual + ry)
            path.lineTo(cx - rx, cy_actual)
            path.closeSubpath()

            a = bright * fill_alpha
            grad = QLinearGradient(0.0, cy_actual - ry, 0.0, cy_actual + ry)
            grad.setColorAt(0.0, _c(c_hi, a))
            grad.setColorAt(0.5, _c(c_lo, a))
            grad.setColorAt(1.0, _c(c_hi, a))
            p.setBrush(QBrush(grad))
            p.setPen(_pen("#c8ff8a", 0.95, 0.72 * bright))
            p.drawPath(path)

    # Вертикальный блик на средней «нити» — подчёркивает вертикаль,
    # движется вместе со средней колонной
    dy_mid = col_dy[1]
    glint = QPainterPath()
    glint.moveTo(12.0, 10.0 + dy_mid)
    glint.lineTo(13.3, 12.0 + dy_mid)
    glint.lineTo(12.0, 14.0 + dy_mid)
    glint.lineTo(10.7, 12.0 + dy_mid)
    glint.closeSubpath()
    p.setPen(NO_PEN)
    p.setBrush(_c("#f7ffe8", 0.70))
    p.drawPath(glint)


def _draw_hfield(p: QPainter, t: float) -> None:
    pulse = 0.5 + 0.5 * math.sin(t * 3.0 + 1.0)
    _glow(p, 12.0, 12.0, 11.6, "#3ee6ff", 0.16 + 0.12 * pulse)
    p.setBrush(NO_BRUSH)
    for i, y0 in enumerate((6.7, 12.0, 17.3)):
        path = QPainterPath()
        x = 3.6
        first = True
        while x <= 20.401:
            y = y0 + 1.65 * math.sin((x - 3.6) * 0.52 + t * 3.2 + i * 0.85)
            if first:
                path.moveTo(x, y)
                first = False
            else:
                path.lineTo(x, y)
            x += 0.8
        a = (0.62 + 0.3 * pulse) if i == 1 else 0.60
        p.setPen(_pen("#8df1ff" if i == 1 else "#3ee6ff", 1.65, a))
        p.drawPath(path)


# ---------------------------------------------------------------------------
# Masks, fish, chickens, bombs, dolls, map pieces
# ---------------------------------------------------------------------------
def _draw_mask(p: QPainter, happy: bool, t: float = 0.0) -> None:
    if happy:
        pulse = 0.5 + 0.5 * math.sin(t * 2.4)
        _glow(p, 12.0, 12.0, 12.0, "#ffd166", 0.26 + 0.10 * pulse)
        top, bottom, stroke, ink = "#ffe391", "#ff9a4d", "#fff4cf", "#4a2a05"
    else:
        _glow(p, 12.0, 12.0, 12.0, "#8f7bff", 0.34)
        top, bottom, stroke, ink = "#d3c4ff", "#7354ff", "#efe9ff", "#1d1048"

    face = QPainterPath()
    face.addRoundedRect(QRectF(4.4, 3.2, 15.2, 17.6), 7.4, 7.4)
    grad = QLinearGradient(0.0, 3.2, 0.0, 20.8)
    grad.setColorAt(0.0, QColor(top))
    grad.setColorAt(1.0, QColor(bottom))
    p.setBrush(QBrush(grad))
    p.setPen(_pen(stroke, 1.0, 0.6))
    p.drawPath(face)

    # glossy highlight
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.26))
    p.drawEllipse(QRectF(6.8, 4.6, 5.2, 2.4))

    p.setBrush(NO_BRUSH)
    p.setPen(_pen(ink, 1.85, 0.92))
    if happy:
        # closed happy eyes (arcs) and a big smile
        p.drawArc(QRectF(6.2, 7.2, 4.6, 5.2), 20 * 16, 140 * 16)
        p.drawArc(QRectF(13.2, 7.2, 4.6, 5.2), 20 * 16, 140 * 16)
        p.drawArc(QRectF(7.0, 9.4, 10.0, 8.0), 200 * 16, 140 * 16)
    else:
        # X eyes and a frown
        for cx in (8.5, 15.5):
            p.drawLine(QPointF(cx - 1.55, 8.2), QPointF(cx + 1.55, 11.3))
            p.drawLine(QPointF(cx + 1.55, 8.2), QPointF(cx - 1.55, 11.3))
        p.drawArc(QRectF(7.2, 11.9, 9.6, 8.2), 20 * 16, 140 * 16)


def _draw_switch_badge(p: QPainter) -> None:
    """Small brick glyph in the corner to hint that the sad mask toggles walls."""
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffd166", 0.95))
    for i, (bx, by) in enumerate(((15.8, 15.0), (18.9, 15.0), (17.35, 18.2))):
        p.drawRoundedRect(QRectF(bx, by, 2.7, 2.6), 0.7, 0.7)
    p.setPen(_pen("#1d1048", 0.7, 0.85))
    p.setBrush(NO_BRUSH)
    p.drawRoundedRect(QRectF(15.6, 14.8, 6.6, 6.2), 0.9, 0.9)


def _draw_fish(p: QPainter, t: float) -> None:
    wob = 0.6 * math.sin(t * 4.0)

    # --- поворот: нос вниз ---
    p.save()
    p.translate(12.5, 12.5)   # центр bbox рыбы (было 11.5, 12.0)
    p.rotate(-90)              # -90° → «влево» превращается в «вниз»
    p.translate(-12.5, -12.5)

    _glow(p, 11.5, 12.0, 11.8, "#4d9bff", 0.28)
    tail = QPolygonF([
        QPointF(17.0, 12.0), QPointF(22.2 + wob, 7.3),
        QPointF(20.3 + wob, 12.0), QPointF(22.2 + wob, 16.7),
    ])
    p.setPen(NO_PEN)
    p.setBrush(QColor("#3f8cff"))
    p.drawPolygon(tail)

    fin = QPainterPath()
    fin.moveTo(8.8, 8.0)
    fin.quadTo(11.6, 3.4, 14.2, 8.0)
    fin.closeSubpath()
    p.setBrush(_c("#7cc4ff", 0.95))
    p.drawPath(fin)

    grad = QLinearGradient(0.0, 7.4, 0.0, 16.6)
    grad.setColorAt(0.0, QColor("#b5e7ff"))
    grad.setColorAt(1.0, QColor("#3f8cff"))
    body = QPainterPath()
    body.addEllipse(QPointF(11.0, 12.0), 7.2, 4.6)
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#d8f3ff", 0.9, 0.7))
    p.drawPath(body)

    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#1c4a9c", 1.0, 0.55))
    p.drawArc(QRectF(8.2, 9.2, 4.8, 5.4), 105 * 16, 130 * 16)

    p.setPen(NO_PEN)
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(QPointF(6.9, 11.2), 1.45, 1.45)
    p.setBrush(QColor("#0b1a3a"))
    p.drawEllipse(QPointF(6.55, 11.2), 0.72, 0.72)

    p.restore()   # --- конец поворота ---


def _draw_chicken(p: QPainter, t: float) -> None:
    bob = 0.35 * math.sin(t * 5.0)
    _glow(p, 12.0, 12.5, 12.0, "#ff8f6b", 0.28)
    p.save()
    p.translate(0.0, bob)
    # legs
    p.setPen(_pen("#ffc857", 1.15, 0.95))
    p.drawLine(QPointF(12.6, 18.4), QPointF(12.2, 21.6))
    p.drawLine(QPointF(15.2, 18.2), QPointF(15.6, 21.4))
    p.drawLine(QPointF(10.8, 21.6), QPointF(13.6, 21.6))
    p.drawLine(QPointF(14.2, 21.4), QPointF(17.0, 21.4))

    # comb
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ff5c7a"))
    for cx, cy, rr in ((8.2, 5.9, 1.35), (9.9, 5.0, 1.55), (11.6, 5.7, 1.3)):
        p.drawEllipse(QPointF(cx, cy), rr, rr)

    # tail — small fan of two feathers on the back (drawn before body so
    # the body covers their roots and they look attached)
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffb069", 0.95))
    tail_up = QPainterPath()
    tail_up.moveTo(18.4, 12.4)
    tail_up.quadTo(20.4, 9.6, 22.8, 9.0)
    tail_up.quadTo(21.2, 12.0, 19.4, 13.2)
    tail_up.closeSubpath()
    p.drawPath(tail_up)

    p.setBrush(_c("#ff9648", 0.95))
    tail_low = QPainterPath()
    tail_low.moveTo(19.0, 13.8)
    tail_low.quadTo(21.6, 12.8, 22.4, 13.6)
    tail_low.quadTo(21.4, 15.2, 19.4, 15.2)
    tail_low.closeSubpath()
    p.drawPath(tail_low)

    p.setBrush(_c("#ffa858", 0.95))
    tail_mid = QPainterPath()
    tail_mid.moveTo(18.8, 13.0)
    tail_mid.quadTo(21.8, 11.4, 23.2, 11.4)
    tail_mid.quadTo(21.2, 13.6, 19.2, 14.0)
    tail_mid.closeSubpath()
    p.drawPath(tail_mid)

    # body
    grad = QLinearGradient(0.0, 9.0, 0.0, 19.0)
    grad.setColorAt(0.0, QColor("#ffd08a"))
    grad.setColorAt(1.0, QColor("#ff8659"))
    body = QPainterPath()
    body.addEllipse(QPointF(13.8, 14.2), 5.7, 4.8)
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#ffe6c2", 0.9, 0.65))
    p.drawPath(body)

    # wing
    p.setBrush(_c("#ffe0a8", 0.55))
    p.setPen(_pen("#c2552f", 0.95, 0.55))
    p.drawArc(QRectF(12.2, 12.2, 6.0, 4.6), 190 * 16, 150 * 16)

    # head
    head = QPainterPath()
    head.addEllipse(QPointF(9.7, 9.3), 3.15, 3.15)
    hg = QLinearGradient(0.0, 6.0, 0.0, 12.5)
    hg.setColorAt(0.0, QColor("#ffe2a6"))
    hg.setColorAt(1.0, QColor("#ff9a62"))
    p.setBrush(QBrush(hg))
    p.setPen(_pen("#ffe9cc", 0.9, 0.7))
    p.drawPath(head)

    # beak, wattle, eye
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ffb020"))
    p.drawPolygon(QPolygonF([
        QPointF(6.9, 8.9), QPointF(3.6, 10.1), QPointF(6.9, 11.1),
    ]))
    p.setBrush(QColor("#ff5c7a"))
    p.drawEllipse(QPointF(8.7, 12.1), 1.0, 1.15)
    p.setBrush(QColor("#13203f"))
    p.drawEllipse(QPointF(9.1, 8.7), 0.78, 0.78)
    p.setBrush(_c("#ffffff", 0.9))
    p.drawEllipse(QPointF(8.86, 8.45), 0.28, 0.28)
    p.restore()


def _draw_bomb_common(p: QPainter, cx: float, cy: float, r: float,
                      rim: str, fuse_end: tuple[float, float], t: float) -> None:
    # fuse
    fuse = QPainterPath()
    fuse.moveTo(cx + 0.4, cy - r + 0.4)
    fuse.quadTo(cx + 1.6, cy - r - 2.4, fuse_end[0] - 0.6, fuse_end[1] + 0.4)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffe08a", 1.35, 0.95))
    p.drawPath(fuse)
    flick = 0.85 + 0.15 * math.sin(t * 16.0)
    _spark(p, fuse_end[0], fuse_end[1], 1.9 * flick, "#ffd166", 1.0)

    # dark glass sphere with a bright rim
    g = QRadialGradient(QPointF(cx - 1.9, cy - 2.0), r * 1.75)
    g.setColorAt(0.0, QColor("#7e8bb3"))
    g.setColorAt(0.35, QColor("#2b3658"))
    g.setColorAt(1.0, QColor("#0a1022"))
    p.setBrush(QBrush(g))
    p.setPen(_pen(rim, 1.15, 0.9))
    p.drawEllipse(QPointF(cx, cy), r, r)
    # specular highlight
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.30))
    p.drawEllipse(QPointF(cx - r * 0.34, cy - r * 0.38), r * 0.26, r * 0.18)


def _draw_hbomb(p: QPainter, t: float) -> None:
    _glow(p, 12.0, 12.6, 12.2, "#ff9a4d", 0.32)
    # explosion chevrons: left and right
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffd166", 0.95))
    for pts in (
        ((1.3, 13.0), (4.2, 10.4), (4.2, 15.6)),
        ((22.7, 13.0), (19.8, 10.4), (19.8, 15.6)),
    ):
        p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))
    _draw_bomb_common(p, 12.0, 13.1, 5.3, "#ffb86b", (16.4, 4.7), t)


def _draw_vbomb(p: QPainter, t: float) -> None:
    """Динамит: компактная связка динамитных шашек, взрывается вверх-вниз."""
    _glow(p, 12.0, 12.0, 12.2, "#ff6b7a", 0.30)
    # vertical blast arrows (up and down)
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffd0a8", 0.95))
    p.drawPolygon(QPolygonF([
        QPointF(12.0, 1.0), QPointF(8.8, 4.6), QPointF(15.2, 4.6),
    ]))
    p.drawPolygon(QPolygonF([
        QPointF(12.0, 23.0), QPointF(8.8, 19.4), QPointF(15.2, 19.4),
    ]))
    _draw_dynamite_bundle(
        p, t, "#ff9a8a", "#b82636", "#4d0f1c", "#ffd166", "#ffe6a6",
        (7.4, 20.7), compact=True, spark_r=1.55,
    )


# def _draw_doll(p: QPainter, t: float) -> None:
#     _glow(p, 12.0, 12.4, 12.0, "#3fe0c4", 0.26)
#     # body
#     bg = QLinearGradient(0.0, 9.5, 0.0, 22.5)
#     bg.setColorAt(0.0, QColor("#a6fbe3"))
#     bg.setColorAt(1.0, QColor("#1f9d8c"))
#     body = QPainterPath()
#     body.addEllipse(QPointF(12.0, 16.3), 5.3, 6.0)
#     p.setBrush(QBrush(bg))
#     p.setPen(_pen("#d8fff4", 0.9, 0.6))
#     p.drawPath(body)
#     # head
#     hg = QLinearGradient(0.0, 4.0, 0.0, 12.0)
#     hg.setColorAt(0.0, QColor("#c2ffef"))
#     hg.setColorAt(1.0, QColor("#35bfa8"))
#     head = QPainterPath()
#     head.addEllipse(QPointF(12.0, 8.1), 3.7, 3.7)
#     p.setBrush(QBrush(hg))
#     p.drawPath(head)
#     # scarf knot
#     p.setPen(NO_PEN)
#     p.setBrush(QColor("#ffd166"))
#     p.drawEllipse(QPointF(12.0, 11.7), 2.2, 1.05)
#     # face
#     p.setBrush(QColor("#0d3b3c"))
#     p.drawEllipse(QPointF(10.7, 8.0), 0.55, 0.62)
#     p.drawEllipse(QPointF(13.3, 8.0), 0.55, 0.62)
#     p.setBrush(NO_BRUSH)
#     p.setPen(_pen("#0d3b3c", 0.85, 0.9))
#     p.drawArc(QRectF(10.7, 8.4, 2.6, 2.2), 200 * 16, 140 * 16)
#     # body stripe
#     p.setPen(_pen("#0e6f66", 1.0, 0.45))
#     p.drawArc(QRectF(8.6, 16.2, 6.8, 4.6), 200 * 16, 140 * 16)


def _draw_doll(p: QPainter, t: float) -> None:
    sway = 0.5 * math.sin(t * 3.0)
    _glow(p, 12.0, 12.0, 12.0, "#a86bff", 0.30)
    p.save()
    p.translate(0.0, sway * 0.15)

    # legs (behind dress)
    p.setPen(_pen("#ffd9b8", 1.6, 0.95))
    p.drawLine(QPointF(10.4, 17.4), QPointF(10.4, 20.6))
    p.drawLine(QPointF(13.6, 17.4), QPointF(13.6, 20.6))
    # shoes
    p.setPen(NO_PEN)
    p.setBrush(QColor("#8f5cff"))
    p.drawEllipse(QPointF(9.9, 20.9), 1.4, 0.85)
    p.drawEllipse(QPointF(14.1, 20.9), 1.4, 0.85)

    # pigtails (behind head)
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ff9966"))
    p.drawEllipse(QPointF(7.1, 9.0 + sway * 0.4), 1.7, 2.1)
    p.drawEllipse(QPointF(16.9, 9.0 + sway * 0.4), 1.7, 2.1)

    # dress (bell shape)
    grad = QLinearGradient(0.0, 10.8, 0.0, 18.0)
    grad.setColorAt(0.0, QColor("#cba8ff"))
    grad.setColorAt(1.0, QColor("#8b5cf6"))
    dress = QPainterPath()
    dress.moveTo(9.5, 11.0)
    dress.lineTo(14.5, 11.0)
    dress.lineTo(17.5, 17.5)
    dress.quadTo(12.0, 18.8, 6.5, 17.5)
    dress.closeSubpath()
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#efe0ff", 0.9, 0.75))
    p.drawPath(dress)

    # dress decorations
    p.setPen(NO_PEN)
    p.setBrush(_c("#fff5b8", 0.95))
    p.drawEllipse(QPointF(12.0, 14.5), 0.9, 0.9)
    p.setBrush(_c("#ffffff", 0.9))
    p.drawEllipse(QPointF(9.8, 15.8), 0.6, 0.6)
    p.drawEllipse(QPointF(14.2, 15.8), 0.6, 0.6)

    # arms (from shoulders, over dress)
    p.setPen(_pen("#ffd9b8", 1.6, 0.95))
    p.drawLine(QPointF(9.4, 12.6), QPointF(5.6, 14.6 + sway * 0.35))
    p.drawLine(QPointF(14.6, 12.6), QPointF(18.4, 14.6 - sway * 0.35))
    # hands
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ffcaa0"))
    p.drawEllipse(QPointF(5.4, 14.8 + sway * 0.35), 1.0, 1.0)
    p.drawEllipse(QPointF(18.6, 14.8 - sway * 0.35), 1.0, 1.0)

    # neck
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ffcaa0"))
    p.drawRect(QRectF(11.0, 9.8, 2.0, 1.4))

    # head
    head = QPainterPath()
    head.addEllipse(QPointF(12.0, 7.4), 3.5, 3.5)
    hg = QLinearGradient(0.0, 3.8, 0.0, 11.0)
    hg.setColorAt(0.0, QColor("#fff0dc"))
    hg.setColorAt(1.0, QColor("#ffc69c"))
    p.setBrush(QBrush(hg))
    p.setPen(_pen("#ffe5cc", 0.9, 0.75))
    p.drawPath(head)

    # fringe (hair on top of head)
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ff9966"))
    fringe = QPainterPath()
    fringe.moveTo(8.5, 7.2)
    fringe.quadTo(8.4, 3.9, 12.0, 3.9)
    fringe.quadTo(15.6, 3.9, 15.5, 7.2)
    fringe.quadTo(14.6, 6.4, 13.2, 6.8)
    fringe.quadTo(12.0, 6.1, 10.8, 6.8)
    fringe.quadTo(9.4, 6.4, 8.5, 7.2)
    fringe.closeSubpath()
    p.drawPath(fringe)

    # hair ties (at pigtail roots)
    p.setPen(NO_PEN)
    p.setBrush(QColor("#fff5b8"))
    p.drawEllipse(QPointF(8.4, 8.6), 0.55, 0.55)
    p.drawEllipse(QPointF(15.6, 8.6), 0.55, 0.55)

    # face
    p.setBrush(QColor("#3a2456"))
    p.drawEllipse(QPointF(10.4, 8.6), 0.62, 0.75)
    p.drawEllipse(QPointF(13.6, 8.6), 0.62, 0.75)
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(QPointF(10.62, 8.34), 0.22, 0.22)
    p.drawEllipse(QPointF(13.82, 8.34), 0.22, 0.22)
    p.setBrush(_c("#ffa8c4", 0.75))
    p.drawEllipse(QPointF(9.1, 9.8), 0.85, 0.55)
    p.drawEllipse(QPointF(14.9, 9.8), 0.85, 0.55)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#c74a6b", 1.0, 0.9))
    p.drawArc(QRectF(10.4, 9.4, 3.2, 1.7), 200 * 16, 140 * 16)

    p.restore()
    

# def _draw_map_piece(p: QPainter, t: float) -> None:
#     pulse = 0.5 + 0.5 * math.sin(t * 2.6)
#     _glow(p, 12.0, 12.0, 12.0, "#8f7bff", 0.30 + 0.10 * pulse)
#     path = QPainterPath()
#     path.addRoundedRect(QRectF(4.2, 5.4, 12.2, 12.6), 2.8, 2.8)
#     path.addEllipse(QPointF(16.4, 11.7), 3.1, 3.1)
#     path = path.simplified()
#     grad = QLinearGradient(4.0, 5.0, 18.0, 19.0)
#     grad.setColorAt(0.0, QColor("#d1c5ff"))
#     grad.setColorAt(1.0, QColor("#6a4dff"))
#     p.setBrush(QBrush(grad))
#     p.setPen(_pen("#ece5ff", 1.0, 0.8))
#     p.drawPath(path)
#     # top notch (a bite out of the piece)
#     p.setPen(NO_PEN)
#     p.setBrush(QColor("#0c1428"))
#     p.drawEllipse(QPointF(10.6, 6.6), 2.15, 2.15)
#     p.setPen(_pen("#8f7bff", 0.8, 0.7))
#     p.setBrush(NO_BRUSH)
#     p.drawArc(QRectF(8.45, 4.45, 4.3, 4.3), 180 * 16, 180 * 16)
#     # compass star
#     star = QLinearGradient(0.0, 10.0, 0.0, 17.0)
#     star.setColorAt(0.0, QColor("#fff8d6"))
#     star.setColorAt(1.0, QColor("#ffd166"))
#     p.setPen(NO_PEN)
#     p.setBrush(QBrush(star))
#     cx, cy = 10.9, 14.2
#     p.drawPolygon(QPolygonF([
#         QPointF(cx, cy - 2.9), QPointF(cx + 0.85, cy - 0.85),
#         QPointF(cx + 2.9, cy), QPointF(cx + 0.85, cy + 0.85),
#         QPointF(cx, cy + 2.9), QPointF(cx - 0.85, cy + 0.85),
#         QPointF(cx - 2.9, cy), QPointF(cx - 0.85, cy - 0.85),
#     ]))

def _smooth_closed_path(path: QPainterPath, iterations: int = 1,
                        scale: float = 1.0) -> QPainterPath:
    """Round sharp joints of a filled path with Chaikin corner cutting."""
    poly = path.toFillPolygon()
    pts = [(pt.x(), pt.y()) for pt in poly]
    if (len(pts) > 1
            and abs(pts[0][0] - pts[-1][0]) < 1e-6
            and abs(pts[0][1] - pts[-1][1]) < 1e-6):
        pts.pop()
    for _ in range(iterations):
        nxt: list[tuple[float, float]] = []
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            nxt.append((0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1))
            nxt.append((0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1))
        pts = nxt
    if scale != 1.0 and pts:
        cx = sum(x for x, _y in pts) / len(pts)
        cy = sum(y for _x, y in pts) / len(pts)
        pts = [(cx + (x - cx) * scale, cy + (y - cy) * scale)
               for x, y in pts]
    out = QPainterPath()
    out.addPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
    out.closeSubpath()
    return out


_MAP_PIECE_PATH: QPainterPath | None = None


def _map_piece_path() -> QPainterPath:
    """Smooth puzzle-piece silhouette for the map-fragment tile."""
    global _MAP_PIECE_PATH
    if _MAP_PIECE_PATH is not None:
        return _MAP_PIECE_PATH
    body = QPainterPath()
    body.addRoundedRect(QRectF(4.6, 6.0, 12.0, 12.0), 0.55, 0.55)
    # Top and left sockets use the same circle/offset as the right tab.
    blank = QPainterPath()
    blank.addEllipse(QPointF(10.6, 8.0), 2.6, 2.6)
    body = body.subtracted(blank)
    blank = QPainterPath()
    blank.addEllipse(QPointF(6.6, 12.0), 2.6, 2.6)
    body = body.subtracted(blank)
    tab = QPainterPath()
    tab.addEllipse(QPointF(18.6, 12.0), 2.6, 2.6)
    body = body.united(tab)
    _MAP_PIECE_PATH = _smooth_closed_path(body, 1, scale=1.015)
    return _MAP_PIECE_PATH


def _draw_map_piece(p: QPainter, t: float) -> None:
    """Фрагмент карты: неоновая голограмма-пазл с плавными краями."""
    pulse = 0.5 + 0.5 * math.sin(t * 2.6)
    _glow(p, 12.0, 12.0, 12.0, "#63f2ff", 0.15 + 0.07 * pulse)
    _glow(p, 13.4, 12.2, 8.0, "#ff5cd6", 0.08 + 0.04 * pulse)
    body = _map_piece_path()
    grad = QLinearGradient(4.0, 5.0, 19.0, 19.0)
    grad.setColorAt(0.0, QColor("#34478e"))
    grad.setColorAt(0.52, QColor("#1d2860"))
    grad.setColorAt(1.0, QColor("#10163a"))

    def rainbow(alpha: float = 1.0) -> QConicalGradient:
        rg = QConicalGradient(QPointF(12.0, 12.0), 90.0)
        stops = (
            (0.00, "#ff5a5a"),  # red
            (0.14, "#ffa64d"),  # orange
            (0.28, "#fff06b"),  # yellow
            (0.42, "#63ff9d"),  # green
            (0.56, "#4fe8ff"),  # cyan
            (0.70, "#6f9aff"),  # blue
            (0.84, "#c98bff"),  # violet
            (0.95, "#ff7ad9"),  # magenta
            (1.00, "#ff5a5a"),
        )
        for pos, color in stops:
            rg.setColorAt(pos, _c(color, alpha))
        return rg

    border_pen = QPen(QBrush(rainbow()), 0.80,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin)
    p.setBrush(QBrush(grad))
    p.setPen(border_pen)
    p.drawPath(body)

    p.save()
    p.setClipPath(body)
    # Thin matching rainbow inner rim.
    p.setBrush(NO_BRUSH)
    rim_pen = QPen(QBrush(rainbow(0.34)), 1.0,
                   Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                   Qt.PenJoinStyle.RoundJoin)
    p.setPen(rim_pen)
    p.drawPath(body)
    # Holographic grid clipped to the piece.
    for color, alpha in (("#63f2ff", 0.27), ("#ff5cd6", 0.22)):
        p.setPen(_pen(color, 0.40, alpha))
        for k in range(-2, 5):
            off = k * 4.0
            p.drawLine(QPointF(4.0 + off, 5.0), QPointF(8.0 + off, 21.0))
        for k in range(0, 5):
            off = k * 3.2
            p.drawLine(QPointF(4.0, 7.0 + off), QPointF(20.0, 4.5 + off))
    p.restore()

    # Glowing holographic compass star.
    star_cx, star_cy = 12.6, 13.6
    _glow(p, star_cx, star_cy, 5.1, "#ff5cd6", 0.36)

    def draw_star(outer: float, inner: float, rotate: float,
                  top: str, bottom: str) -> None:
        points = []
        for i in range(8):
            ang = -math.pi / 2.0 + rotate + math.tau * i / 8.0
            radius = outer if i % 2 == 0 else inner
            points.append(QPointF(star_cx + radius * math.cos(ang),
                                  star_cy + radius * math.sin(ang)))
        star_grad = QLinearGradient(0.0, star_cy - outer, 0.0, star_cy + outer)
        star_grad.setColorAt(0.0, QColor(top))
        star_grad.setColorAt(1.0, QColor(bottom))
        p.setBrush(QBrush(star_grad))
        p.drawPolygon(QPolygonF(points))

    p.setPen(_pen("#7a2aa0", 0.55, 0.7))
    draw_star(3.0, 0.84, 0.0, "#fff4ff", "#ff5cd6")
    p.setPen(NO_PEN)
    draw_star(1.48, 0.40, math.pi / 4.0, "#ffffff", "#9af7ff")
    p.setBrush(_c("#ffffff", 0.96))
    p.drawEllipse(QPointF(star_cx, star_cy), 0.42, 0.42)

# ---------------------------------------------------------------------------
# Exit, teleport, shields
# ---------------------------------------------------------------------------
def exit_shape() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(5.2, 21.2)
    path.lineTo(5.2, 10.8)
    path.cubicTo(5.2, 6.0, 8.0, 3.2, 12.0, 3.2)
    path.cubicTo(16.0, 3.2, 18.8, 6.0, 18.8, 10.8)
    path.lineTo(18.8, 21.2)
    path.closeSubpath()
    return path


def _draw_exit(p: QPainter, t: float, open_: bool) -> None:
    pulse = 0.5 + 0.5 * math.sin(t * 4.0)
    if open_:
        _glow(p, 12.0, 13.0, 12.6, "#5dffa0", 0.32 + 0.16 * pulse)
    else:
        _glow(p, 12.0, 13.0, 12.0, "#4b5b8f", 0.18)
    path = exit_shape()
    grad = QLinearGradient(0.0, 3.2, 0.0, 21.2)
    if open_:
        grad.setColorAt(0.0, QColor("#3fe69a"))
        grad.setColorAt(1.0, QColor("#0d6a55"))
    else:
        grad.setColorAt(0.0, QColor("#4a5684"))
        grad.setColorAt(1.0, QColor("#1a2342"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#c9ffe3" if open_ else "#9aa8d6", 1.05, 0.85 if open_ else 0.5))
    p.drawPath(path)

    # inner opening
    inner = QRectF(7.9, 7.6, 8.2, 13.0)
    ipath = QPainterPath()
    ipath.addRoundedRect(inner, 4.1, 4.1)
    igrad = QLinearGradient(0.0, 7.6, 0.0, 20.6)
    if open_:
        igrad.setColorAt(0.0, QColor("#eafff5"))
        igrad.setColorAt(0.45, QColor("#7dffc0"))
        igrad.setColorAt(1.0, QColor("#0f9c78"))
    else:
        igrad.setColorAt(0.0, QColor("#101833"))
        igrad.setColorAt(1.0, QColor("#060b1b"))
    p.setBrush(QBrush(igrad))
    p.setPen(_pen("#d8ffee" if open_ else "#66739e", 0.85, 0.65 if open_ else 0.45))
    p.drawPath(ipath)

    if open_:
        # rising chevrons in the portal
        p.setBrush(NO_BRUSH)
        dy = (t * 5.0) % 4.0
        for k in range(2):
            y = 16.8 - k * 4.2 - dy * 0.9
            a = 0.85 if k == 0 else 0.5
            p.setPen(_pen("#045c47", 1.5, a))
            p.drawLine(QPointF(9.6, y + 1.6), QPointF(12.0, y - 0.6))
            p.drawLine(QPointF(12.0, y - 0.6), QPointF(14.4, y + 1.6))
    else:
        # little padlock
        p.setBrush(NO_BRUSH)
        p.setPen(_pen("#ffd166", 1.25, 0.9))
        p.drawArc(QRectF(10.1, 10.0, 3.8, 4.4), 0, 180 * 16)
        p.setPen(NO_PEN)
        p.setBrush(_c("#ffd166", 0.92))
        p.drawRoundedRect(QRectF(9.2, 12.3, 5.6, 4.4), 1.1, 1.1)
        p.setBrush(QColor("#3a2a06"))
        p.drawEllipse(QPointF(12.0, 14.1), 0.62, 0.62)
        p.drawRect(QRectF(11.65, 14.2, 0.7, 1.35))

    # threshold
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff" if open_ else "#8e9dd0", 0.18 + (0.12 * pulse if open_ else 0.0)))
    p.drawRoundedRect(QRectF(4.0, 20.6, 16.0, 1.3), 0.65, 0.65)


def teleport_palette(teleport_id: int = 0) -> tuple[str, str, str, str]:
    """Deterministic colour palette for a configurable teleport pair."""
    tid = max(0, int(teleport_id))
    hue = (28 + tid * 47) % 360
    glow = QColor.fromHsv(hue, 185, 255).name()
    ring = QColor.fromHsv(hue, 92, 255).name()
    accent = QColor.fromHsv((hue + 38) % 360, 205, 255).name()
    core = QColor.fromHsv(hue, 22, 255).name()
    return glow, ring, accent, core


def _draw_teleport(p: QPainter, t: float, *, custom: bool = False,
                   teleport_id: int = 0, animated: bool = True) -> None:
    tt = float(t or 0.0) if animated else 0.0
    pulse = 0.5 + 0.5 * math.sin(tt * 3.4 + 0.7)
    if custom:
        glow, ring, accent, core = teleport_palette(teleport_id)
    else:
        glow, ring, accent, core = (
            "#8f7bff", "#b7a9ff", "#3ee6ff", "#effcff"
        )
    _glow(p, 12.0, 12.0, 11.8, glow, 0.24 + 0.12 * pulse)
    p.save()
    p.translate(12.0, 12.0)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen(ring, 1.5, 0.9))
    p.drawEllipse(QPointF(0.0, 0.0), 8.1, 8.1)
    p.rotate(math.degrees(tt * 1.5))
    pen = _pen(accent, 1.45, 0.92, DASH)
    pen.setDashPattern([3.0, 2.4])
    p.setPen(pen)
    p.drawEllipse(QPointF(0.0, 0.0), 5.7, 5.7)
    p.restore()
    p.setPen(NO_PEN)
    p.setBrush(_c(core, 0.96))
    p.drawEllipse(QPointF(12.0, 12.0), 1.75 + 0.35 * pulse, 1.75 + 0.35 * pulse)
    p.setBrush(QColor(accent))
    for dx, dy in ((0.0, -8.1), (0.0, 8.1), (-8.1, 0.0), (8.1, 0.0)):
        p.drawEllipse(QPointF(12.0 + dx, 12.0 + dy), 1.2, 1.2)


def shield_path() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(5.8, 4.6)
    path.lineTo(18.2, 4.6)
    path.lineTo(18.2, 12.2)
    path.cubicTo(18.2, 16.9, 15.2, 19.7, 12.0, 21.5)
    path.cubicTo(8.8, 19.7, 5.8, 16.9, 5.8, 12.2)
    path.closeSubpath()
    return path


SHIELD_COLORS = {
    0: ("#b8f5ff", "#3ea8ff", "#1b49bd", "#3ee6ff", "Q"),
    1: ("#f0dcff", "#a377ff", "#5127c9", "#b18cff", "M"),
}


def draw_shield(p: QPainter, player: int, active: bool = True,
                t: float = 0.0, letter: str | None = None) -> None:
    """Draw one of the two shield crests in 24x24 space.

    ``letter`` overrides the crest letter (used by the application icon).
    """
    light, mid, dark, accent, default_letter = SHIELD_COLORS[player]
    letter = default_letter if letter is None else letter
    pulse = 0.5 + 0.5 * math.sin(t * 3.0 + player)
    if active:
        _glow(p, 12.0, 12.4, 15.5, accent, 0.34 + 0.14 * pulse)
        p.setBrush(NO_BRUSH)
        p.setPen(_pen(accent, 1.15, 0.28 + 0.25 * pulse))
        p.drawEllipse(QPointF(12.0, 12.4), 11.2, 11.2)

    path = shield_path()
    grad = QLinearGradient(5.0, 4.0, 19.0, 22.0)
    grad.setColorAt(0.0, QColor(light))
    grad.setColorAt(0.45, QColor(mid))
    grad.setColorAt(1.0, QColor(dark))
    if not active:
        p.setOpacity(0.56)
    p.setBrush(QBrush(grad))
    if active:
        p.setPen(_pen("#ffffff", 1.25, 0.92))
    else:
        pen = _pen("#c7d4f5", 0.95, 0.55, DASH)
        pen.setDashPattern([2.2, 1.8])
        p.setPen(pen)
    p.drawPath(path)

    # inner bevel
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffffff", 0.8, 0.35 if active else 0.2))
    inner = QPainterPath()
    inner.moveTo(7.5, 6.2)
    inner.lineTo(16.5, 6.2)
    inner.lineTo(16.5, 12.0)
    inner.cubicTo(16.5, 15.8, 14.1, 18.1, 12.0, 19.4)
    inner.cubicTo(9.9, 18.1, 7.5, 15.8, 7.5, 12.0)
    inner.closeSubpath()
    p.drawPath(inner)

    if active:
        f = theme.ui_font(10, QFont.Weight.Black)
        p.setFont(f)
        p.setPen(_c("#061229", 0.88))
        p.drawText(QRectF(4.0, 5.4, 16.0, 12.6), Qt.AlignmentFlag.AlignCenter, letter)
    p.setOpacity(1.0)


# ---------------------------------------------------------------------------
# Extended objects: swift, balloon, reversed bombs, fences, devices, hazards
# ---------------------------------------------------------------------------
def _draw_swift(p: QPainter, t: float) -> None:
    """The swift rises upward, its beak pointing up (jade/emerald, unlike the blue fish)."""
    bob = 0.35 * math.sin(t * 5.0)
    # Soft blue outer aura behind the usual jade glow.
    _glow(p, 12.0, 12.0, 13.5, "#1565c0", 0.26)
    _glow(p, 12.0, 12.0, 12.0, "#2fe0b0", 0.28)
    p.save()
    p.translate(0.0, bob)
    # turn the right-facing bird so its beak points upward
    p.translate(12.0, 12.0)
    p.rotate(-90.0)
    p.translate(-12.0, -12.0)

    # swept swallow wings
    p.setPen(NO_PEN)
    wing_top = QPainterPath()
    wing_top.moveTo(9.6, 11.2)
    wing_top.quadTo(7.0, 4.0, 2.2, 2.8)
    wing_top.quadTo(5.4, 6.6, 6.6, 12.2)
    wing_top.closeSubpath()
    wing_bot = QPainterPath()
    wing_bot.moveTo(9.8, 12.8)
    wing_bot.quadTo(7.2, 19.6, 2.4, 21.2)
    wing_bot.quadTo(5.6, 17.4, 6.8, 12.0)
    wing_bot.closeSubpath()

    # bright cyan-blue wings with deep-blue/black tips
    wt = QLinearGradient(9.8, 11.6, 2.2, 2.8)
    wt.setColorAt(0.0, QColor("#1fd1c0"))
    wt.setColorAt(0.42, QColor("#24a8e6"))
    wt.setColorAt(0.80, QColor("#1d5fc8"))
    wt.setColorAt(0.92, QColor("#123a8c"))
    wt.setColorAt(1.0, QColor("#071631"))
    p.setBrush(QBrush(wt))
    p.drawPath(wing_top)

    wb = QLinearGradient(9.8, 12.8, 2.4, 21.2)
    wb.setColorAt(0.0, QColor("#32dfc9"))
    wb.setColorAt(0.42, QColor("#2fb4f0"))
    wb.setColorAt(0.80, QColor("#2264cc"))
    wb.setColorAt(0.92, QColor("#123a8c"))
    wb.setColorAt(1.0, QColor("#071631"))
    p.setBrush(QBrush(wb))
    p.drawPath(wing_bot)

    # iridescent accent lines on the wings
    shine = QPainterPath()
    shine.moveTo(8.4, 9.4)
    shine.quadTo(5.8, 5.4, 3.2, 3.6)
    p.setPen(_pen("#a6e0ff", 0.70, 0.62,
                  cap=Qt.PenCapStyle.FlatCap,
                  join=Qt.PenJoinStyle.MiterJoin))
    p.drawPath(shine)
    shine2 = QPainterPath()
    shine2.moveTo(8.4, 14.6)
    shine2.quadTo(6.0, 18.2, 3.4, 20.0)
    p.setPen(_pen("#82ccff", 0.65, 0.54,
                  cap=Qt.PenCapStyle.FlatCap,
                  join=Qt.PenJoinStyle.MiterJoin))
    p.drawPath(shine2)

    # forked tail on the left
    tg = QLinearGradient(6.6, 12.0, 1.4, 12.0)
    tg.setColorAt(0.0, QColor("#19b8b0"))
    tg.setColorAt(0.40, QColor("#1d9be0"))
    tg.setColorAt(0.78, QColor("#1d5fc9"))
    tg.setColorAt(0.92, QColor("#123a8c"))
    tg.setColorAt(1.0, QColor("#071631"))
    p.setBrush(QBrush(tg))
    p.drawPolygon(QPolygonF([
        QPointF(6.6, 12.0), QPointF(1.4, 8.8), QPointF(4.2, 12.0),
        QPointF(1.4, 15.4),
    ]))

    # streamlined body
    grad = QLinearGradient(0.0, 8.5, 0.0, 15.5)
    grad.setColorAt(0.0, QColor("#d8fff4"))
    grad.setColorAt(0.55, QColor("#2fd0ad"))
    grad.setColorAt(0.86, QColor("#11806f"))
    grad.setColorAt(1.0, QColor("#0a2540"))
    body = QPainterPath()
    body.addEllipse(QPointF(11.8, 12.0), 6.2, 3.3)
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#e8fff8", 0.85, 0.65))
    p.drawPath(body)
    # Navy sheen on the lower side of the body (under the jade gradient).
    bg = QLinearGradient(0.0, 11.6, 0.0, 15.6)
    bg.setColorAt(0.0, _c("#08152c", 0.0))
    bg.setColorAt(0.55, _c("#08152c", 0.24))
    bg.setColorAt(1.0, _c("#050b18", 0.52))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(bg))
    p.drawPath(body)
    # Restore the pale body outline above the sheen.
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#e8fff8", 0.85, 0.62))
    p.drawPath(body)

    # head and beak pointing right
    head = QPainterPath()
    head.addEllipse(QPointF(17.2, 11.2), 2.75, 2.75)
    hg = QLinearGradient(0.0, 8.4, 0.0, 14.0)
    hg.setColorAt(0.0, QColor("#e0fff8"))
    hg.setColorAt(1.0, QColor("#0d6b78"))
    p.setBrush(QBrush(hg))
    p.setPen(_pen("#effffb", 0.85, 0.7))
    p.drawPath(head)
    # cool navy shadow under the head, main jade highlight untouched
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#0b2a52", 0.8, 0.35))
    p.drawArc(QRectF(14.55, 8.55, 5.3, 5.3), 200 * 16, 140 * 16)
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ffb020"))
    p.drawPolygon(QPolygonF([
        QPointF(19.6, 10.8), QPointF(23.2, 11.7), QPointF(19.6, 12.5),
    ]))
    # eye
    p.setBrush(QColor("#08261f"))
    p.drawEllipse(QPointF(18.1, 10.7), 0.75, 0.75)
    p.setBrush(_c("#ffffff", 0.9))
    p.drawEllipse(QPointF(18.35, 10.45), 0.27, 0.27)
    # warm breast hint
    p.setBrush(_c("#ffe3b0", 0.85))
    p.drawEllipse(QPointF(15.2, 13.4), 1.9, 1.25)
    p.restore()


def _draw_hedgehog_fish(p: QPainter, t: float) -> None:
    """Ёж: красно-коралловая рыба-шар с тёмными плавниками и кремовым брюхом."""
    pulse = 0.5 + 0.5 * math.sin(t * 2.6)
    puff = 0.28 + 0.72 * pulse
    cx, cy = 12.2, 12.0
    body_r = 5.45 + 0.45 * puff
    s = body_r / 5.8
    p.save()
    p.translate(1.40, 0.33)
    _glow(p, 12.0, 12.1, 12.2, "#ff5a5f", 0.22 + 0.08 * pulse)

    # wavy dark-brown tail on the left
    tail = QPainterPath()
    tail.moveTo(7.5, 12.2)
    tail.cubicTo(6.3, 11.0, 4.9, 8.6, 4.0, 7.2)
    tail.cubicTo(3.3, 6.2, 2.2, 6.5, 1.9, 7.7)
    tail.cubicTo(1.7, 8.8, 2.4, 9.7, 3.4, 10.6)
    tail.cubicTo(2.2, 10.3, 1.1, 11.0, 1.2, 12.1)
    tail.cubicTo(1.3, 13.1, 2.4, 13.5, 3.4, 13.4)
    tail.cubicTo(2.4, 14.3, 1.7, 15.7, 2.0, 16.8)
    tail.cubicTo(2.4, 17.8, 3.6, 17.7, 4.3, 16.7)
    tail.cubicTo(5.2, 15.4, 6.2, 14.1, 7.5, 13.4)
    tail.closeSubpath()
    tg = QLinearGradient(1.5, 6.5, 7.5, 17.5)
    tg.setColorAt(0.0, QColor("#6b302b"))
    tg.setColorAt(1.0, QColor("#4a1e1e"))
    p.setBrush(QBrush(tg))
    p.setPen(_pen("#3d181b", 0.42, 0.8))
    p.drawPath(tail)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#8a4a40", 0.45, 0.62))
    for ex, ey in ((3.0, 8.0), (3.1, 16.0)):
        p.drawLine(QPointF(6.8, 12.7), QPointF(ex, ey))

    # wavy dorsal fin behind the top of the body
    dorsal = QPainterPath()
    dorsal.moveTo(6.8, 9.5)
    dorsal.cubicTo(5.6, 8.1, 5.6, 6.4, 6.7, 5.7)
    dorsal.cubicTo(7.3, 5.3, 7.9, 5.5, 8.4, 6.05)
    dorsal.cubicTo(8.9, 4.7, 10.0, 3.75, 11.4, 3.75)
    dorsal.cubicTo(12.9, 3.75, 14.2, 4.7, 15.0, 6.25)
    dorsal.cubicTo(13.2, 5.8, 11.3, 6.15, 9.9, 7.2)
    dorsal.cubicTo(8.8, 8.05, 7.9, 8.95, 7.5, 10.0)
    dorsal.closeSubpath()
    dg = QLinearGradient(6.0, 4.0, 14.5, 9.5)
    dg.setColorAt(0.0, QColor("#6a302b"))
    dg.setColorAt(1.0, QColor("#4b1f1f"))
    p.setBrush(QBrush(dg))
    p.setPen(_pen("#3d181b", 0.42, 0.8))
    p.drawPath(dorsal)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#8a4a40", 0.42, 0.58))
    p.drawLine(QPointF(7.4, 8.2), QPointF(6.9, 6.4))
    p.drawLine(QPointF(8.4, 7.5), QPointF(9.8, 5.0))

    # short round spines: coral above, warm cream below
    n = 12
    for i in range(n):
        ang = math.tau * i / n + 0.045 * math.sin(t * 1.5 + i)
        half = 0.132
        r0 = body_r - 0.35
        r1 = body_r + 1.35 + 0.45 * puff + (0.26 if i % 2 == 0 else 0.0)
        if math.sin(ang) > 0.32:
            col = "#e8c184" if i % 2 == 0 else "#d8aa6e"
        else:
            col = "#d85b60" if i % 2 == 0 else "#e77b79"
        p.setBrush(QColor(col))
        p.drawPolygon(QPolygonF([
            QPointF(cx + r0 * math.cos(ang - half),
                    cy + r0 * math.sin(ang - half)),
            QPointF(cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)),
            QPointF(cx + r0 * math.cos(ang + half),
                    cy + r0 * math.sin(ang + half)),
        ]))

    # round body: coral top, cream belly
    body = QPainterPath()
    body.addEllipse(QPointF(cx, cy), body_r + 0.18, body_r)
    bg = QRadialGradient(QPointF(cx - 1.8 * s, cy - 2.0 * s), body_r * 2.15)
    bg.setColorAt(0.0, QColor("#ec8179"))
    bg.setColorAt(0.42, QColor("#d95f61"))
    bg.setColorAt(0.80, QColor("#c64f57"))
    bg.setColorAt(1.0, QColor("#ae3e4c"))
    p.setBrush(QBrush(bg))
    p.setPen(_pen("#ffb2a2", 0.62, 0.55))
    p.drawPath(body)

    p.save()
    p.setClipPath(body)

    # cream lower belly with a wavy top edge
    belly = QPainterPath()
    belly.moveTo(cx - body_r - 0.6, cy + 2.4)
    belly.cubicTo(cx - 3.5, cy + 1.5, cx - 1.6, cy + 1.25,
                  cx + 0.1, cy + 1.75)
    belly.cubicTo(cx + 2.1, cy + 2.35, cx + 3.6, cy + 1.35,
                  cx + body_r + 0.7, cy + 0.35)
    belly.lineTo(cx + body_r + 0.8, cy + body_r + 0.8)
    belly.lineTo(cx - body_r - 0.8, cy + body_r + 0.8)
    belly.closeSubpath()
    blg = QLinearGradient(0.0, cy + 1.0, 0.0, cy + body_r)
    blg.setColorAt(0.0, QColor("#f0d29c"))
    blg.setColorAt(1.0, QColor("#d9ad6e"))
    p.setBrush(QBrush(blg))
    p.setPen(NO_PEN)
    p.drawPath(belly)

    # lighter pink blotches on the red upper body
    p.setPen(NO_PEN)
    p.setBrush(_c("#f0938e", 0.55))
    for dx, dy, rx, ry, rot in (
        (-2.05, -1.55, 1.55, 0.82, -28.0),
        (-0.15, -0.55, 0.95, 0.55, -18.0),
    ):
        p.save()
        p.translate(cx + dx * s, cy + dy * s)
        p.rotate(rot)
        p.drawEllipse(QPointF(0.0, 0.0), rx * s, ry * s)
        p.restore()

    # short dark strokes across the body and belly
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#5a2624", 0.42, 0.72))
    for x0, y0, x1, y1 in (
        (-4.25, -1.35, -4.75, -1.85),
        (-2.90, -3.05, -2.95, -3.70),
        (-0.65, -3.55, -0.45, -4.10),
        (2.45, -3.00, 2.95, -3.45),
        (3.85, -1.35, 4.45, -1.10),
        (3.65, 1.42, 4.20, 1.62),
        (-3.75, 1.35, -4.35, 1.72),
    ):
        p.drawLine(QPointF(cx + x0 * s, cy + y0 * s),
                   QPointF(cx + x1 * s, cy + y1 * s))
    p.setPen(_pen("#6b3a2e", 0.40, 0.62))
    for x0, y0, x1, y1 in (
        (-2.65, 3.10, -3.00, 3.65),
        (1.15, 3.55, 1.35, 4.08),
        (2.70, 2.70, 3.08, 3.20),
    ):
        p.drawLine(QPointF(cx + x0 * s, cy + y0 * s),
                   QPointF(cx + x1 * s, cy + y1 * s))

    p.restore()

    # dark pectoral fin on the side
    fin = QPainterPath()
    fin.moveTo(cx - 2.45 * s, cy - 0.05 * s)
    fin.cubicTo(cx - 1.25 * s, cy - 0.65 * s, cx - 0.10 * s, cy - 0.05 * s,
                cx + 0.08 * s, cy + 0.95 * s)
    fin.cubicTo(cx - 0.38 * s, cy + 2.12 * s, cx - 1.75 * s, cy + 2.38 * s,
                cx - 2.80 * s, cy + 1.55 * s)
    fin.closeSubpath()
    fg = QLinearGradient(cx - 2.5 * s, cy - 0.3 * s,
                         cx - 0.2 * s, cy + 2.0 * s)
    fg.setColorAt(0.0, QColor("#6a302b"))
    fg.setColorAt(1.0, QColor("#4a1e1e"))
    p.setBrush(QBrush(fg))
    p.setPen(_pen("#3d181b", 0.36, 0.82))
    p.drawPath(fin)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#d0837b", 0.38, 0.58))
    p.drawLine(QPointF(cx - 1.55 * s, cy + 0.45 * s),
               QPointF(cx - 0.30 * s, cy + 1.15 * s))
    p.drawLine(QPointF(cx - 1.75 * s, cy + 0.78 * s),
               QPointF(cx - 0.72 * s, cy + 1.80 * s))

    # big eye with a dark eyebrow
    ex, ey = cx + 2.75 * s, cy - 1.72 * s
    p.setPen(NO_PEN)
    p.setBrush(QColor("#fff1d9"))
    p.drawEllipse(QPointF(ex, ey), 1.50 * s, 1.50 * s)
    p.setBrush(QColor("#102b34"))
    p.drawEllipse(QPointF(ex + 0.20 * s, ey + 0.08 * s), 0.86 * s, 0.86 * s)
    p.setBrush(_c("#ffffff", 0.95))
    p.drawEllipse(QPointF(ex - 0.10 * s, ey - 0.22 * s), 0.29 * s, 0.29 * s)
    brow = QPainterPath()
    brow.moveTo(ex - 1.25 * s, ey - 1.65 * s)
    brow.cubicTo(ex - 0.45 * s, ey - 2.20 * s,
                 ex + 0.65 * s, ey - 2.15 * s,
                 ex + 1.35 * s, ey - 1.55 * s)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#4b211f", 0.82 * s, 0.95))
    p.drawPath(brow)

    # round open mouth with rosy lips on the right
    mx, my = cx + body_r + 0.02, cy + 0.82 * s
    p.setPen(_pen("#b94a58", 0.45, 0.65))
    p.setBrush(QColor("#d96572"))
    p.drawEllipse(QPointF(mx, my), 1.05, 1.42)
    p.setPen(_pen("#ff9ca1", 0.45, 0.45))
    p.setBrush(QColor("#0f2a33"))
    p.drawEllipse(QPointF(mx + 0.06, my), 0.62, 0.94)
    p.restore()


def _draw_dynamite_stick(p: QPainter, x: float, top: float, bottom: float,
                         w: float, light: str, dark: str, outline: str,
                         back: bool = False) -> None:
    """One cardboard dynamite stick with a cylindrical gradient."""
    if back:
        light = QColor(light).darker(132).name()
        dark = QColor(dark).darker(124).name()
    grad = QLinearGradient(x, 0.0, x + w, 0.0)
    grad.setColorAt(0.0, QColor(dark))
    grad.setColorAt(0.34, QColor(light))
    grad.setColorAt(0.62, QColor(light))
    grad.setColorAt(1.0, QColor(dark))
    p.setBrush(QBrush(grad))
    p.setPen(_pen(outline, 0.95, 0.9))
    p.drawRoundedRect(QRectF(x, top, w, bottom - top), w * 0.34, w * 0.34)
    # glossy stripe
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.22 if back else 0.28))
    p.drawRoundedRect(QRectF(x + w * 0.22, top + 0.9, w * 0.16, bottom - top - 2.0),
                      w * 0.08, w * 0.08)
    # dark top cap
    p.setBrush(_c(outline, 0.35))
    p.drawEllipse(QPointF(x + w * 0.5, top + 0.75), w * 0.32, 0.7)


def _draw_dynamite_bundle(p: QPainter, t: float, light: str, dark: str,
                          outline: str, strap: str, fuse_color: str,
                          fuse_end: tuple[float, float],
                          compact: bool = False,
                          spark_r: float = 2.1) -> None:
    """A voluminous bundle of five dynamite sticks with a cord hanging below."""
    if compact:
        p.save()
        p.translate(12.0, 11.6)
        p.scale(0.84, 0.84)
        p.translate(-12.0, -11.4)
    # back row of three (slightly darker) sticks
    for x, top, bottom, w in (
        (4.3, 4.5, 17.6, 4.3),
        (9.85, 4.75, 17.9, 4.3),
        (15.4, 4.5, 17.6, 4.3),
    ):
        _draw_dynamite_stick(p, x, top, bottom, w, light, dark, outline, back=True)
    # front row of two bigger sticks overlapping the gaps of the back row
    for x, top, bottom, w in (
        (6.95, 5.1, 18.2, 4.6),
        (12.45, 5.1, 18.2, 4.6),
    ):
        _draw_dynamite_stick(p, x, top, bottom, w, light, dark, outline)

    # two binding straps around the whole bundle
    for sy in (8.25, 13.7):
        p.setBrush(_c(strap, 0.96))
        p.setPen(_pen(outline, 1.05, 0.9))
        p.drawRoundedRect(QRectF(3.9, sy, 16.2, 2.05), 0.8, 0.8)
        p.setPen(NO_PEN)
        p.setBrush(_c("#ffffff", 0.35))
        p.drawRoundedRect(QRectF(4.8, sy + 0.45, 14.4, 0.42), 0.2, 0.2)
        # buckle in the middle of the bundle
        p.setBrush(_c(outline, 0.85))
        p.drawRoundedRect(QRectF(10.9, sy - 0.3, 2.2, 2.65), 0.5, 0.5)
        p.setBrush(_c(strap, 0.95))
        p.drawRoundedRect(QRectF(11.45, sy + 0.3, 1.1, 1.45), 0.3, 0.3)
    if compact:
        p.restore()

    # cord from the bottom of the bundle (the compact variant starts a little higher)
    ex, ey = fuse_end
    start_y = 17.25 if compact else 18.1
    fuse = QPainterPath()
    fuse.moveTo(12.0, start_y)
    fuse.cubicTo(10.6, start_y + 1.7, ex + 0.4, 19.8, ex, ey)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen(outline, 2.5, 0.9))
    p.drawPath(fuse)
    p.setPen(_pen(fuse_color, 1.35, 0.96))
    p.drawPath(fuse)
    flick = 0.85 + 0.15 * math.sin(t * 16.0)
    _spark(p, ex, ey, spark_r * flick, "#ffe08a", 1.0)


def _draw_hydrogen_balloon(p: QPainter, t: float) -> None:
    """Баллон: маджентовый шарик с водородом и химической формулой H₂."""
    bob = 0.5 * math.sin(t * 3.0)
    _glow(p, 12.0, 9.0 + bob, 12.0, "#ff5ac8", 0.26)
    # horizontal blast markers (explodes left/right)
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffc4ec", 0.92))
    for pts in (
        ((0.8, 12.2), (3.8, 9.6), (3.8, 14.8)),
        ((23.2, 12.2), (20.2, 9.6), (20.2, 14.8)),
    ):
        p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))

    # hydrogen balloon envelope (magenta)
    envelope = QPainterPath()
    envelope.addEllipse(QPointF(12.0, 8.7 + bob), 6.2, 7.3)
    grad = QRadialGradient(QPointF(9.6, 5.8 + bob), 11.0)
    grad.setColorAt(0.0, QColor("#ffe6f6"))
    grad.setColorAt(0.38, QColor("#ff6bd0"))
    grad.setColorAt(1.0, QColor("#8e1f78"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#ffd6f2", 1.05, 0.88))
    p.drawPath(envelope)

    # glossy highlight
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.42))
    p.drawEllipse(QPointF(9.2, 5.6 + bob), 1.6, 2.3)

    # small chemical formula H₂, shifted a little to the right
    font_h = theme.ui_font(8, QFont.Weight.Black)
    font_2 = theme.ui_font(5, QFont.Weight.Black)
    p.setFont(font_h)
    h_w = float(p.fontMetrics().horizontalAdvance("H"))
    p.setFont(font_2)
    two_w = float(p.fontMetrics().horizontalAdvance("2"))
    gap = 0.15
    total_w = h_w + gap + two_w
    x0 = 13.25 - total_w / 2.0
    base_y = 11.25 + bob
    for dx, dy, color, alpha in (
        (0.45, 0.5, "#4a0a3f", 0.72),
        (0.0, 0.0, "#ffffff", 0.96),
    ):
        p.setPen(_c(color, alpha))
        p.setFont(font_h)
        p.drawText(QPointF(x0 + dx, base_y + dy), "H")
        p.setFont(font_2)
        p.drawText(QPointF(x0 + h_w + gap + dx, base_y + 1.65 + dy), "2")

    # knot
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ffd166"))
    p.drawPolygon(QPolygonF([
        QPointF(11.1, 16.0 + bob), QPointF(12.9, 16.0 + bob),
        QPointF(12.0, 17.5 + bob),
    ]))
    # wavy string
    string = QPainterPath()
    string.moveTo(12.0, 17.3 + bob)
    string.cubicTo(14.4, 18.9 + bob, 9.6, 20.6, 12.2, 22.8 + bob)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffe6a6", 1.0, 0.9))
    p.drawPath(string)


def _draw_chemical_flask(p: QPainter, t: float) -> None:
    """Реактив: чуть наклонённая колба с ядовитой жёлто-зелёной жидкостью."""
    pulse = 0.5 + 0.5 * math.sin(t * 3.0)
    _glow(p, 12.0, 12.0, 12.2, "#c8f23a", 0.24 + 0.08 * pulse)
    # vertical blast markers on the left margin
    p.setPen(NO_PEN)
    p.setBrush(_c("#e8ff9a", 0.95))
    p.drawPolygon(QPolygonF([
        QPointF(1.5, 5.6), QPointF(0.35, 8.9), QPointF(2.65, 8.9),
    ]))
    p.drawPolygon(QPolygonF([
        QPointF(1.5, 18.4), QPointF(0.35, 15.1), QPointF(2.65, 15.1),
    ]))

    p.save()
    p.translate(12.0, 13.0)
    p.rotate(-15.0)
    p.translate(-12.0, -12.6)

    # glass neck and lip
    p.setPen(NO_PEN)
    p.setBrush(_c("#c8ffe0", 0.22))
    p.drawRoundedRect(QRectF(9.6, 3.8, 4.8, 8.4), 1.4, 1.4)
    p.setBrush(_c("#e8fff2", 0.55))
    p.drawRoundedRect(QRectF(8.8, 2.8, 6.4, 2.0), 0.9, 0.9)
    # rubber stopper
    p.setBrush(QColor("#3f8f6f"))
    p.drawRoundedRect(QRectF(10.1, 1.4, 3.8, 2.0), 0.8, 0.8)

    # round glass bulb
    bulb = QPainterPath()
    bulb.addEllipse(QPointF(12.0, 14.3), 6.2, 6.0)
    grad_glass = QRadialGradient(QPointF(9.6, 11.8), 8.5)
    grad_glass.setColorAt(0.0, _c("#ffffff", 0.34))
    grad_glass.setColorAt(0.55, _c("#9fe8c8", 0.16))
    grad_glass.setColorAt(1.0, _c("#1b6b55", 0.40))
    p.setBrush(QBrush(grad_glass))
    p.setPen(_pen("#c8ffd9", 1.15, 0.88))
    p.drawPath(bulb)

    # glowing poisonous yellow-green liquid, clipped to the bulb
    p.save()
    p.setClipPath(bulb)
    liquid = QLinearGradient(0.0, 13.0, 0.0, 20.4)
    liquid.setColorAt(0.0, QColor("#f2ff6a"))
    liquid.setColorAt(0.42, QColor("#b8ea24"))
    liquid.setColorAt(1.0, QColor("#4f8c0c"))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(liquid))
    p.drawRect(QRectF(4.5, 13.5, 15.0, 8.0))
    # liquid surface
    p.setBrush(_c("#fbffc4", 0.72))
    p.drawEllipse(QPointF(12.0, 13.5), 5.6, 0.75)
    # bubbles
    p.setBrush(_c("#ffffd6", 0.78))
    for bx, by, br in ((9.8, 16.2, 0.55), (12.3, 15.4, 0.45),
                       (14.2, 17.1, 0.6), (11.2, 18.4, 0.4)):
        p.drawEllipse(QPointF(bx, by), br, br)
    p.restore()

    # re-outline the bulb and glass highlights
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#d8ffe9", 1.1, 0.85))
    p.drawPath(bulb)
    p.setPen(_pen("#ffffff", 1.0, 0.55))
    p.drawArc(QRectF(7.4, 9.8, 7.0, 8.8), 115 * 16, 75 * 16)
    # gradient/measurement ticks on the neck
    p.setPen(_pen("#e8fff2", 0.8, 0.65))
    for ty in (6.3, 8.1, 9.9):
        p.drawLine(QPointF(9.9, ty), QPointF(11.2, ty))

    p.restore()


def _draw_barrier_closed(p: QPainter, t: float) -> None:
    """Барьер ``N`` закрыт: энергетический крест с разрядами."""
    tt = t or 0.0
    pulse = 0.5 + 0.5 * math.sin(tt * 5.2)
    surge = 0.5 + 0.5 * math.sin(tt * 8.0 + 1.2)
    beat = 0.5 + 0.5 * math.sin(tt * 3.4 + 0.5)
    _glow(p, 12.0, 12.0, 11.5, "#ff7a3d", 0.14 + 0.24 * pulse)
    panel = QRectF(2.4, 2.4, 19.2, 19.2)
    grad = QLinearGradient(0.0, 2.4, 0.0, 21.6)
    grad.setColorAt(0.0, QColor("#191426"))
    grad.setColorAt(1.0, QColor("#0b0a16"))
    p.setPen(_pen("#9c4b52", 0.8 + 0.25 * beat, 0.35 + 0.6 * beat))
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(panel, 3.2, 3.2)
    _glow(p, 12.0, 12.0, 8.5 + 1.5 * pulse, "#ff4d3d", 0.06 + 0.18 * pulse)

    # Four jagged energy arms meeting at a bright, throbbing core.
    arms = (
        ((4.9, 4.9), (7.8, 6.2), (9.5, 9.0), 0.0),
        ((19.1, 4.9), (16.0, 6.5), (14.4, 9.2), 1.7),
        ((4.9, 19.1), (7.4, 16.4), (9.3, 14.7), 3.4),
        ((19.1, 19.1), (16.3, 16.0), (14.6, 14.0), 5.1),
    )
    for (ox, oy), (x1, y1), (x2, y2), phase in arms:
        j1 = 0.46 * math.sin(tt * 7.0 + phase)
        j2 = 0.38 * math.sin(tt * 8.8 + phase + 0.9)
        path = QPainterPath()
        path.moveTo(ox, oy)
        path.lineTo(x1 + j1, y1 - j1 * 0.6)
        path.lineTo(x2 - j2, y2 + j2 * 0.8)
        path.lineTo(12.0, 12.0)
        p.setBrush(NO_BRUSH)
        p.setPen(_pen("#ff4d3d", 3.2 + 0.8 * beat, 0.16 + 0.34 * pulse))
        p.drawPath(path)
        p.setPen(_pen("#ff7a3d", 1.75 + 0.35 * pulse, 0.7 + 0.3 * surge))
        p.drawPath(path)
        p.setPen(_pen("#fff0c2", 0.65 + 0.25 * pulse, 0.55 + 0.45 * surge))
        p.drawPath(path)
        flick = 0.5 + 0.5 * math.sin(tt * 9.0 + phase)
        _glow(p, ox, oy, 1.7 + 1.3 * flick, "#ffb347", 0.35 + 0.4 * flick)
        p.setPen(NO_PEN)
        p.setBrush(_c("#fffbe8", 0.62 + 0.38 * flick))
        r = 0.42 + 0.28 * flick
        p.drawEllipse(QPointF(ox, oy), r, r)

    # Charged core with a breathing halo and rotating crossing glints.
    core_r = 3.1 + 1.45 * pulse
    core = QRadialGradient(QPointF(12.0, 12.0), core_r)
    core.setColorAt(0.0, _c("#ffffff", 0.96))
    core.setColorAt(0.38, _c("#ffd166", 0.55 + 0.3 * surge))
    core.setColorAt(1.0, _c("#ff4d3d", 0.0))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(core))
    p.drawEllipse(QPointF(12.0, 12.0), core_r, core_r)
    arm_len = 1.9 + 1.0 * pulse
    angle = tt * 1.9
    p.setPen(_pen("#fff3c4", 0.85, 0.65 + 0.35 * surge))
    for k in range(2):
        ang = angle + k * math.pi / 2.0
        dx = arm_len * math.cos(ang)
        dy = arm_len * math.sin(ang)
        p.drawLine(QPointF(12.0 - dx, 12.0 - dy), QPointF(12.0 + dx, 12.0 + dy))
    diag = 0.8 + 0.9 * surge
    p.setPen(_pen("#ffd166", 0.6, 0.35 + 0.6 * surge))
    ang2 = -angle * 0.7 + math.pi / 4.0
    for k in range(2):
        a = ang2 + k * math.pi / 2.0
        dx = diag * math.cos(a)
        dy = diag * math.sin(a)
        p.drawLine(QPointF(12.0 - dx, 12.0 - dy), QPointF(12.0 + dx, 12.0 + dy))
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.95))
    p.drawEllipse(QPointF(12.0, 12.0), 0.9 + 0.5 * pulse, 0.9 + 0.5 * pulse)

    # Two energy motes orbiting the core, plus flickering sparks.
    for phase, col in ((0.0, "#3ee6ff"), (math.pi, "#ff4fb8")):
        a = tt * 2.3 + phase
        ox = 12.0 + 6.4 * math.cos(a)
        oy = 12.0 + 6.4 * math.sin(a)
        _glow(p, ox, oy, 2.6, col, 0.55)
        p.setPen(NO_PEN)
        p.setBrush(_c("#fffbe8", 0.95))
        p.drawEllipse(QPointF(ox, oy), 0.55, 0.55)
    for sx, sy, col, phase in (
        (8.0, 8.0, "#3ee6ff", 0.0), (16.2, 8.3, "#ff4fb8", 1.1),
        (8.3, 16.4, "#ffd166", 2.2), (16.0, 16.2, "#3ee6ff", 3.3),
        (12.0, 5.2, "#fff0c2", 4.4), (12.0, 18.9, "#fff0c2", 5.5),
    ):
        fl = 0.5 + 0.5 * math.sin(tt * 8.0 + phase)
        p.setPen(NO_PEN)
        p.setBrush(_c(col, 0.2 + 0.8 * fl))
        rr = 0.2 + 0.38 * fl
        p.drawEllipse(
            QPointF(sx + 0.3 * math.sin(tt * 5.5 + phase),
                    sy + 0.3 * math.cos(tt * 6.3 + phase)),
            rr, rr,
        )


def _draw_barrier_open(p: QPainter, t: float) -> None:
    """Барьер ``N`` открыт: лучи исчезли, на угловых столбиках искрят разряды."""
    tt = t or 0.0
    pulse = 0.5 + 0.5 * math.sin(tt * 3.4 + 0.4)
    _glow(p, 12.0, 12.0, 11.6, "#ffb347", 0.09 + 0.04 * pulse)
    posts = (
        (4.9, 4.9, -1.0, -1.0),
        (19.1, 4.9, 1.0, -1.0),
        (4.9, 19.1, -1.0, 1.0),
        (19.1, 19.1, 1.0, 1.0),
    )
    for idx, (cx, cy, sx, sy) in enumerate(posts):
        flick = 0.5 + 0.5 * math.sin(tt * 8.5 + idx * 1.7)
        # Corner post.
        p.setPen(_pen("#0d111c", 0.75, 0.88))
        p.setBrush(QColor("#2b3659"))
        p.drawRoundedRect(QRectF(cx - 2.05, cy - 2.05, 4.1, 4.1), 1.0, 1.0)
        p.setPen(_pen("#ffd166", 0.85, 0.72 + 0.2 * flick))
        p.setBrush(NO_BRUSH)
        p.drawRoundedRect(QRectF(cx - 1.55, cy - 1.55, 3.1, 3.1), 0.75, 0.75)
        p.setPen(NO_PEN)
        p.setBrush(_c("#fff0c2", 0.78 + 0.2 * flick))
        p.drawEllipse(QPointF(cx, cy), 0.72, 0.72)
        # Two tiny crackling arcs around the post.
        for j, (px, py, length, phase) in enumerate((
            (-sx * 0.707, -sy * 0.707, 1.55, 0.0),
            (sy * 0.9, -sx * 0.9, 1.25, 1.5),
        )):
            cr = 0.5 + 0.5 * math.sin(tt * (9.0 + j * 1.0)
                                     + idx * 1.4 + phase)
            if cr < 0.12:
                continue
            ux, uy = px, py
            vx, vy = -uy, ux
            bx, by = cx + ux * 0.75, cy + uy * 0.75
            amp = 0.34 * math.sin(tt * 11.0 + idx * 2.1 + j)
            p1 = (bx + ux * length * 0.35 + vx * amp,
                  by + uy * length * 0.35 + vy * amp)
            p2 = (bx + ux * length * 0.68 - vx * amp * 0.8,
                  by + uy * length * 0.68 - vy * amp * 0.8)
            p3 = (bx + ux * length, by + uy * length)
            arc = QPainterPath()
            arc.moveTo(bx, by)
            arc.lineTo(*p1)
            arc.lineTo(*p2)
            arc.lineTo(*p3)
            area = (0.22 + 0.78 * cr)
            p.setBrush(NO_BRUSH)
            p.setPen(_pen("#ff7a3d", 1.15, 0.35 * area))
            p.drawPath(arc)
            p.setPen(_pen("#fff0c2", 0.62, 0.45 + 0.5 * area))
            p.drawPath(arc)
            p.setPen(NO_PEN)
            p.setBrush(_c("#ffd166", 0.5 + 0.5 * area))
            p.drawEllipse(QPointF(*p3), 0.38 + 0.2 * cr, 0.38 + 0.2 * cr)


def _draw_barrier(p: QPainter, t: float, open_: bool = False) -> None:
    if open_:
        _draw_barrier_open(p, t)
    else:
        _draw_barrier_closed(p, t)


def _draw_fence(p: QPainter, t: float) -> None:
    """X-поле ``f``: аварийная крестовина с вращающимся крестиком в центре."""
    tt = t or 0.0
    _glow(p, 12.0, 12.0, 11.5, "#ffb347", 0.20)
    panel = QRectF(2.4, 2.4, 19.2, 19.2)
    grad = QLinearGradient(0.0, 2.4, 0.0, 21.6)
    grad.setColorAt(0.0, QColor("#182238"))
    grad.setColorAt(1.0, QColor("#0a0f1e"))
    p.setPen(_pen("#d9a23c", 0.8, 0.75))
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(panel, 3.2, 3.2)

    # Yellow-black striped crossed beams.
    for angle in (45.0, -45.0):
        p.save()
        p.translate(12.0, 12.0)
        p.rotate(angle)
        beam = QPainterPath()
        beam.addRoundedRect(QRectF(-9.2, -2.0, 18.4, 4.0), 1.3, 1.3)
        p.setPen(_pen("#0d111c", 1.0, 0.95))
        p.setBrush(QColor("#ffd166"))
        p.drawPath(beam)
        p.save()
        p.setClipPath(beam)
        p.setPen(NO_PEN)
        p.setBrush(QColor("#202742"))
        for sx in (-8.6, -5.0, -1.4, 2.2, 5.8):
            stripe = QPainterPath()
            stripe.moveTo(sx, -2.4)
            stripe.lineTo(sx + 1.5, -2.4)
            stripe.lineTo(sx - 0.4, 2.4)
            stripe.lineTo(sx - 1.9, 2.4)
            stripe.closeSubpath()
            p.drawPath(stripe)
        p.restore()
        p.setPen(_pen("#fff3c4", 0.55, 0.65))
        p.setBrush(NO_BRUSH)
        p.drawRoundedRect(QRectF(-9.0, -1.8, 18.0, 3.6), 1.1, 1.1)
        p.restore()

    # Central steel hub with a spinning cross in the middle.
    hub = QPolygonF([
        QPointF(12.0, 7.9), QPointF(16.1, 12.0),
        QPointF(12.0, 16.1), QPointF(7.9, 12.0),
    ])
    p.setPen(_pen("#fff3c4", 1.0, 0.95))
    p.setBrush(QColor("#3a4767"))
    p.drawPolygon(hub)
    p.setPen(_pen("#b9c6e0", 0.8, 0.9))
    p.setBrush(QColor("#7f8fb3"))
    p.drawEllipse(QPointF(12.0, 12.0), 1.7, 1.7)

    p.save()
    p.translate(12.0, 12.0)
    p.rotate(math.degrees((tt * 2.0) % math.tau))
    p.setPen(_pen("#fff3c4", 0.68, 0.95))
    p.setBrush(NO_BRUSH)
    p.drawLine(QPointF(-1.12, 0.0), QPointF(1.12, 0.0))
    p.drawLine(QPointF(0.0, -1.12), QPointF(0.0, 1.12))
    p.restore()

    # Corner bolts.
    p.setPen(_pen("#0d111c", 0.7, 0.9))
    p.setBrush(QColor("#c3ccdf"))
    for cx, cy in ((5.0, 5.0), (19.0, 5.0), (5.0, 19.0), (19.0, 19.0)):
        p.drawEllipse(QPointF(cx, cy), 1.15, 1.15)
        p.setBrush(QColor("#4e5a78"))
        p.drawEllipse(QPointF(cx, cy), 0.45, 0.45)
        p.setBrush(QColor("#c3ccdf"))


def _draw_glass(p: QPainter, t: float) -> None:
    """Glass fence: only self-moving objects shatter it."""
    pulse = 0.5 + 0.5 * math.sin(t * 2.8)
    _glow(p, 12.0, 12.0, 12.0, "#8fe8ff", 0.20 + 0.08 * pulse)
    # side posts
    p.setPen(NO_PEN)
    p.setBrush(QColor("#3d5a80"))
    p.drawRoundedRect(QRectF(2.4, 2.6, 2.4, 18.8), 1.0, 1.0)
    p.drawRoundedRect(QRectF(19.2, 2.6, 2.4, 18.8), 1.0, 1.0)
    p.setPen(_pen("#b9e8ff", 0.8, 0.6))
    p.drawLine(QPointF(3.3, 4.0), QPointF(3.3, 20.0))
    p.drawLine(QPointF(20.1, 4.0), QPointF(20.1, 20.0))
    # pane
    pane = QPainterPath()
    pane.addRoundedRect(QRectF(4.6, 3.8, 14.8, 16.4), 1.6, 1.6)
    grad = QLinearGradient(0.0, 3.8, 0.0, 20.2)
    grad.setColorAt(0.0, _c("#e8fcff", 0.62))
    grad.setColorAt(0.5, _c("#8fdcff", 0.34))
    grad.setColorAt(1.0, _c("#4da6e0", 0.48))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#d6f7ff", 1.15, 0.9))
    p.drawPath(pane)
    # Running diagonal glint, parallel to the static strokes on the pane.
    cycle = ((t or 0.0) / 2.0) % 1.0
    x_center = -10.0 + cycle * 44.0
    skew = (20.8 - 12.0) * (4.6 / 3.8)
    x_bot = x_center - skew
    x_top = x_center + skew
    dx_line, dy_line = x_top - x_bot, 3.2 - 20.8
    length = math.hypot(dx_line, dy_line)
    nx, ny = -dy_line / length, dx_line / length
    p.save()
    p.setClipPath(pane)
    p.setPen(NO_PEN)
    for half, color, alpha in (
        (2.1, "#eaffff", 0.30 + 0.10 * pulse),
        (0.55, "#ffffff", 0.52 + 0.12 * pulse),
    ):
        band = QPolygonF([
            QPointF(x_bot - nx * half, 20.8 - ny * half),
            QPointF(x_bot + nx * half, 20.8 + ny * half),
            QPointF(x_top + nx * half, 3.2 + ny * half),
            QPointF(x_top - nx * half, 3.2 - ny * half),
        ])
        g = QLinearGradient(x_center - nx * half, 12.0 - ny * half,
                            x_center + nx * half, 12.0 + ny * half)
        g.setColorAt(0.0, _c(color, 0.0))
        g.setColorAt(0.5, _c(color, alpha))
        g.setColorAt(1.0, _c(color, 0.0))
        p.setBrush(QBrush(g))
        p.drawPolygon(band)
    p.restore()
    # diagonal highlights
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffffff", 1.25, 0.55))
    p.drawLine(QPointF(6.2, 8.4), QPointF(10.8, 4.6))
    p.drawLine(QPointF(8.6, 8.4), QPointF(11.0, 6.4))
    p.setPen(_pen("#ffffff", 0.9, 0.32))
    p.drawLine(QPointF(15.2, 18.4), QPointF(18.4, 15.8))
    # sparkle
    sx, sy = 16.6, 7.6
    p.setPen(_pen("#ffffff", 1.0, 0.75 + 0.2 * pulse))
    p.drawLine(QPointF(sx - 1.3, sy), QPointF(sx + 1.3, sy))
    p.drawLine(QPointF(sx, sy - 1.3), QPointF(sx, sy + 1.3))


def _draw_crystal(p: QPainter, t: float) -> None:
    """Кристалл ``K``: симметричный гранёный кристалл-ромб."""
    tt = t or 0.0
    pulse = 0.5 + 0.5 * math.sin(tt * 3.2)
    _glow(p, 12.0, 12.0, 11.5, "#7fe8ff", 0.18 + 0.08 * pulse)
    _glow(p, 12.0, 12.0, 7.0, "#8d8cff", 0.16 + 0.06 * pulse)

    top = (12.0, 2.2)
    right = (20.4, 12.0)
    bottom = (12.0, 21.8)
    left = (3.6, 12.0)
    center = (12.0, 12.0)
    faces = (
        (top, right, "#f2ffff", "#6fd4ff", 12.0, 2.2, 20.4, 12.0),
        (right, bottom, "#78d4ff", "#5e6cff", 20.4, 12.0, 12.0, 21.8),
        (bottom, left, "#6b6dff", "#a58cff", 12.0, 21.8, 3.6, 12.0),
        (left, top, "#c7f1ff", "#f2ffff", 3.6, 12.0, 12.0, 2.2),
    )
    for a, b, col_a, col_b, gx1, gy1, gx2, gy2 in faces:
        path = QPainterPath()
        path.moveTo(QPointF(*center))
        path.lineTo(QPointF(*a))
        path.lineTo(QPointF(*b))
        path.closeSubpath()
        g = QLinearGradient(QPointF(gx1, gy1), QPointF(gx2, gy2))
        g.setColorAt(0.0, QColor(col_a))
        g.setColorAt(1.0, QColor(col_b))
        p.setBrush(QBrush(g))
        p.setPen(_pen("#f0feff", 0.85, 0.95))
        p.drawPath(path)

    # Внутренняя огранка и яркое ядро.
    inner = ((12.0, 7.0), (16.4, 12.0), (12.0, 17.0), (7.6, 12.0))
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffffff", 0.55, 0.42))
    p.drawPolygon(QPolygonF([QPointF(*pt) for pt in inner]))
    for ix, iy in inner:
        p.drawLine(QPointF(ix, iy), QPointF(12.0, 12.0))

    core = QRadialGradient(QPointF(12.0, 12.0),
                           4.6 + 0.25 * math.sin(tt * 4.0))
    core.setColorAt(0.0, _c("#ffffff", 0.95))
    core.setColorAt(0.4, _c("#c9f6ff", 0.45))
    core.setColorAt(1.0, _c("#ffffff", 0.0))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(core))
    p.drawEllipse(QPointF(12.0, 12.0), 4.6, 4.6)

    p.setPen(_pen("#f4feff", 1.0, 0.95))
    p.setBrush(NO_BRUSH)
    p.drawPolygon(QPolygonF([QPointF(*pt)
                             for pt in (top, right, bottom, left)]))

    # Три золотистых блика на рёбрах кристалла: центр лежит на ребре,
    # а лучи расходятся и внутрь, и наружу. Размер и частота мигания разные.
    for sx, sy, base_r, speed, phase in (
        (7.8, 7.1, 4.80, 3.4, 0.4),
        (16.2, 7.1, 2.80, 7.0, 2.1),
        (16.2, 16.9, 3.60, 5.1, 4.2),
    ):
        tw = 0.5 + 0.5 * math.sin(tt * speed + phase)
        a = 0.10 + 0.90 * tw
        r = base_r * (0.84 + 0.16 * tw)
        _glow(p, sx, sy, r * 1.30, "#ffd166", 0.32 * a)
        spark = QPainterPath()
        w = max(0.18, r * 0.088)
        for dx, dy in ((1.0, 0.0), (-1.0, 0.0),
                       (0.0, 1.0), (0.0, -1.0)):
            px, py = -dy, dx
            spark.moveTo(sx + dx * r, sy + dy * r)
            spark.lineTo(sx + px * w, sy + py * w)
            spark.lineTo(sx - px * w, sy - py * w)
            spark.closeSubpath()
        spark.setFillRule(Qt.FillRule.WindingFill)
        grad = QRadialGradient(QPointF(sx, sy), r)
        grad.setColorAt(0.0, _c("#ffffff", a))
        grad.setColorAt(0.16, _c("#fffbe6", 0.98 * a))
        grad.setColorAt(0.42, _c("#ffe7a0", 0.80 * a))
        grad.setColorAt(0.74, _c("#ffd166", 0.36 * a))
        grad.setColorAt(1.0, _c("#ffb347", 0.0))
        p.setPen(NO_PEN)
        p.setBrush(QBrush(grad))
        p.drawPath(spark)
        p.setBrush(_c("#ffffff", 0.95 * a))
        core = max(0.28, r * 0.15)
        p.drawEllipse(QPointF(sx, sy), core, core)


def _draw_obsidian(p: QPainter, t: float) -> None:
    """Обсидиан ``O``: тёмный гранёный кристалл с фиолетовыми гранями."""
    tt = t or 0.0
    pulse = 0.5 + 0.5 * math.sin(tt * 2.8)
    _glow(p, 12.0, 12.0, 11.8, "#8b5cf6", 0.20 + 0.08 * pulse)
    _glow(p, 12.0, 12.0, 7.2, "#4c1d95", 0.26 + 0.08 * pulse)

    top = (12.0, 2.2)
    right = (20.4, 12.0)
    bottom = (12.0, 21.8)
    left = (3.6, 12.0)
    center = (12.0, 12.0)
    faces = (
        (top, right, "#6d5bd0", "#2a1b5e", 12.0, 2.2, 20.4, 12.0),
        (right, bottom, "#3a2a78", "#120a26", 20.4, 12.0, 12.0, 21.8),
        (bottom, left, "#1a1033", "#4a2a86", 12.0, 21.8, 3.6, 12.0),
        (left, top, "#4f3b9e", "#9a86e8", 3.6, 12.0, 12.0, 2.2),
    )
    for a, b, col_a, col_b, gx1, gy1, gx2, gy2 in faces:
        path = QPainterPath()
        path.moveTo(QPointF(*center))
        path.lineTo(QPointF(*a))
        path.lineTo(QPointF(*b))
        path.closeSubpath()
        g = QLinearGradient(QPointF(gx1, gy1), QPointF(gx2, gy2))
        g.setColorAt(0.0, QColor(col_a))
        g.setColorAt(1.0, QColor(col_b))
        p.setBrush(QBrush(g))
        p.setPen(_pen("#b9a7ff", 0.9, 0.9))
        p.drawPath(path)

    # Тёмная внутренняя огранка и холодное фиолетовое ядро.
    inner = ((12.0, 7.0), (16.4, 12.0), (12.0, 17.0), (7.6, 12.0))
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#d8ccff", 0.5, 0.45))
    p.drawPolygon(QPolygonF([QPointF(*pt) for pt in inner]))
    for ix, iy in inner:
        p.drawLine(QPointF(ix, iy), QPointF(12.0, 12.0))

    core = QRadialGradient(QPointF(12.0, 12.0),
                           4.2 + 0.3 * math.sin(tt * 3.8))
    core.setColorAt(0.0, _c("#f5f0ff", 0.95))
    core.setColorAt(0.35, _c("#b79cff", 0.50))
    core.setColorAt(1.0, _c("#3b1878", 0.0))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(core))
    p.drawEllipse(QPointF(12.0, 12.0), 4.2, 4.2)

    # Тёмный блик как у стекла пробегает по двум верхним граням обсидиана
    # по очереди: сначала по верхне-левой, затем по верхне-правой.
    left_face = QPainterPath()
    left_face.addPolygon(QPolygonF([QPointF(*pt)
                                    for pt in (center, left, top)]))
    left_face.closeSubpath()
    right_face = QPainterPath()
    right_face.addPolygon(QPolygonF([QPointF(*pt)
                                     for pt in (center, top, right)]))
    right_face.closeSubpath()
    cycle = (tt / 2.6) % 1.0
    phase = int(cycle * 2.0)
    local = (cycle * 2.0) % 1.0
    face_path = left_face if phase == 0 else right_face
    x_center = -1.0 + local * 24.0
    skew = (21.8 - 12.0) * (4.6 / 3.8)
    x_bot = x_center - skew
    x_top = x_center + skew
    dx_line, dy_line = x_top - x_bot, 2.2 - 21.8
    length = math.hypot(dx_line, dy_line)
    nx, ny = -dy_line / length, dx_line / length
    p.save()
    p.setClipPath(face_path)
    p.setPen(NO_PEN)
    for half, color, alpha in (
        (2.6, "#05020c", 0.30 + 0.10 * pulse),
        (0.75, "#000000", 0.52 + 0.12 * pulse),
    ):
        band = QPolygonF([
            QPointF(x_bot - nx * half, 21.8 - ny * half),
            QPointF(x_bot + nx * half, 21.8 + ny * half),
            QPointF(x_top + nx * half, 2.2 + ny * half),
            QPointF(x_top - nx * half, 2.2 - ny * half),
        ])
        g = QLinearGradient(x_center - nx * half, 12.0 - ny * half,
                            x_center + nx * half, 12.0 + ny * half)
        g.setColorAt(0.0, _c(color, 0.0))
        g.setColorAt(0.5, _c(color, alpha))
        g.setColorAt(1.0, _c(color, 0.0))
        p.setBrush(QBrush(g))
        p.drawPolygon(band)
    p.restore()

    p.setPen(_pen("#d4c8ff", 1.0, 0.9))
    p.setBrush(NO_BRUSH)
    p.drawPolygon(QPolygonF([QPointF(*pt)
                             for pt in (top, right, bottom, left)]))


def _draw_ram(p: QPainter, t: float) -> None:
    """Stone idol (ram): a regular octagon with a slightly turned face."""
    _glow(p, 12.0, 12.0, 12.4, "#b9c6e0", 0.22)
    cx = cy = 12.0
    radius = 9.5
    # Tilt the regular octagon a little so it does not rest on a flat side.
    tilt = 12.0
    base_angle = 22.5 + tilt

    def _octagon(r: float) -> QPolygonF:
        pts = []
        for i in range(8):
            ang = math.radians(base_angle + i * 45.0)
            pts.append(QPointF(cx + r * math.cos(ang), cy + r * math.sin(ang)))
        return QPolygonF(pts)

    outer = QPainterPath()
    outer.addPolygon(_octagon(radius))
    outer.closeSubpath()
    grad = QLinearGradient(3.2, 3.0, 20.8, 21.0)
    grad.setColorAt(0.0, QColor("#e8eef8"))
    grad.setColorAt(0.45, QColor("#a6b2c8"))
    grad.setColorAt(0.8, QColor("#7a869e"))
    grad.setColorAt(1.0, QColor("#586379"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#f2f6ff", 1.15, 0.82))
    p.drawPath(outer)

    # beveled inner octagon gives the regular stone block its chiselled edge
    inner = QPainterPath()
    inner.addPolygon(_octagon(7.7))
    inner.closeSubpath()
    p.setBrush(_c("#ffffff", 0.05))
    p.setPen(_pen("#f4f8ff", 0.8, 0.32))
    p.drawPath(inner)

    # right and bottom bevel facets in slightly darker stone
    p.setPen(NO_PEN)
    p.setBrush(_c("#2f3a52", 0.20))
    for i in (7, 0, 1, 2):
        ang_a = math.radians(base_angle + i * 45.0)
        ang_b = math.radians(base_angle + ((i + 1) % 8) * 45.0)
        pa = QPointF(cx + radius * math.cos(ang_a), cy + radius * math.sin(ang_a))
        pb = QPointF(cx + radius * math.cos(ang_b), cy + radius * math.sin(ang_b))
        qa = QPointF(cx + 7.7 * math.cos(ang_a), cy + 7.7 * math.sin(ang_a))
        qb = QPointF(cx + 7.7 * math.cos(ang_b), cy + 7.7 * math.sin(ang_b))
        p.drawPolygon(QPolygonF([pa, pb, qb, qa]))

    # slightly slanted/turned face (rotated a little and shifted right)
    p.save()
    p.translate(12.0, 12.0)
    p.rotate(-9.0)
    p.translate(-12.6, -11.8)
    # brow shadow
    p.setPen(NO_PEN)
    p.setBrush(_c("#3a4358", 0.85))
    p.drawRoundedRect(QRectF(8.4, 7.2, 7.6, 1.3), 0.65, 0.65)
    # eye sockets: the far eye is a little smaller because the face is turned
    p.setBrush(QColor("#2a3142"))
    p.drawEllipse(QPointF(9.9, 10.1), 1.2, 0.95)
    p.drawEllipse(QPointF(14.0, 10.1), 1.0, 0.85)
    p.setBrush(_c("#8fe8ff", 0.55))
    p.drawEllipse(QPointF(9.7, 9.9), 0.36, 0.36)
    p.drawEllipse(QPointF(13.85, 9.9), 0.30, 0.30)
    # long nose
    nose = QPainterPath()
    nose.moveTo(11.3, 9.6)
    nose.lineTo(12.7, 9.6)
    nose.lineTo(13.4, 14.5)
    nose.lineTo(10.7, 14.5)
    nose.closeSubpath()
    p.setBrush(QColor("#8a96ad"))
    p.setPen(_pen("#465066", 0.75, 0.7))
    p.drawPath(nose)
    # mouth
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#343d52", 1.2, 0.9))
    p.drawLine(QPointF(9.6, 16.9), QPointF(14.5, 16.9))
    p.drawLine(QPointF(10.3, 18.0), QPointF(13.8, 18.0))
    p.restore()


def _draw_lever(p: QPainter, t: float, lever_on: bool = False) -> None:
    """Floor lever: walking onto it toggles the lever-gates."""
    accent = "#7dffb0" if lever_on else "#ffb86b"
    _glow(p, 12.0, 14.0, 11.8, accent, 0.20 + (0.08 if lever_on else 0.0))
    # base plate
    p.setPen(NO_PEN)
    p.setBrush(_c("#040812", 0.55))
    p.drawRoundedRect(QRectF(4.6, 15.4, 14.8, 5.8), 1.8, 1.8)
    p.setBrush(QColor("#233255"))
    p.setPen(_pen(accent, 0.9, 0.65))
    p.drawRoundedRect(QRectF(4.2, 15.0, 15.6, 6.2), 2.0, 2.0)
    # pivot
    p.setPen(NO_PEN)
    p.setBrush(QColor("#0d1630"))
    p.drawEllipse(QPointF(12.0, 17.3), 1.8, 1.8)
    p.setBrush(_c(accent, 0.95))
    p.drawEllipse(QPointF(12.0, 17.3), 0.85, 0.85)
    # handle
    knob_x = 17.2 if lever_on else 6.8
    knob_y = 6.6
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#0a1022", 3.3, 0.85))
    p.drawLine(QPointF(12.0, 16.8), QPointF(knob_x, knob_y))
    p.setPen(_pen(accent, 2.0, 0.96))
    p.drawLine(QPointF(12.0, 16.8), QPointF(knob_x, knob_y))
    # knob
    p.setPen(_pen("#fff6df", 1.0, 0.9))
    p.setBrush(QColor(accent))
    p.drawEllipse(QPointF(knob_x, knob_y), 2.2, 2.2)
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.55))
    p.drawEllipse(QPointF(knob_x - 0.6, knob_y - 0.6), 0.65, 0.65)
    # state lamp
    p.setBrush(QColor("#7dffb0" if lever_on else "#ff7a7a"))
    p.drawEllipse(QPointF(6.4, 18.1), 0.75, 0.75)


def _draw_plate(p: QPainter, t: float) -> None:
    """Pressure plate: plate-gates stay open while any plate is occupied."""
    _glow(p, 12.0, 12.0, 11.8, "#ffd166", 0.20)
    # outer frame
    p.setPen(NO_PEN)
    p.setBrush(_c("#040812", 0.5))
    p.drawRoundedRect(QRectF(3.9, 5.9, 16.2, 13.2), 2.2, 2.2)
    grad = QLinearGradient(0.0, 5.5, 0.0, 19.0)
    grad.setColorAt(0.0, QColor("#3d5486"))
    grad.setColorAt(1.0, QColor("#1b2847"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#ffd166", 1.0, 0.75))
    p.drawRoundedRect(QRectF(3.6, 5.6, 16.8, 13.0), 2.4, 2.4)
    # inner plate
    inner = QLinearGradient(0.0, 7.8, 0.0, 16.4)
    inner.setColorAt(0.0, QColor("#fff0b8"))
    inner.setColorAt(1.0, QColor("#d99c2b"))
    p.setBrush(QBrush(inner))
    p.setPen(_pen("#fff6d6", 0.9, 0.8))
    p.drawRoundedRect(QRectF(6.2, 7.8, 11.6, 8.6), 2.0, 2.0)
    # downward arrow emblem
    p.setPen(NO_PEN)
    p.setBrush(_c("#5a3a06", 0.82))
    p.drawPolygon(QPolygonF([
        QPointF(12.0, 14.3), QPointF(8.7, 10.4), QPointF(10.5, 10.4),
        QPointF(10.5, 8.8), QPointF(13.5, 8.8), QPointF(13.5, 10.4),
        QPointF(15.3, 10.4),
    ]))
    # corner bolts
    p.setBrush(_c("#c7d4f5", 0.75))
    for bx, by in ((5.2, 7.2), (18.8, 7.2), (5.2, 17.0), (18.8, 17.0)):
        p.drawEllipse(QPointF(bx, by), 0.55, 0.55)


def _draw_gate(p: QPainter, t: float, open_: bool, accent: str, emblem: str) -> None:
    """Four corner supports instead of side columns; ``emblem`` is 'lever' or 'plate'."""
    _glow(p, 12.0, 12.0, 11.8, accent, 0.20 if open_ else 0.24)
    if open_:
        # subtle lit floor inside the open gate
        p.setPen(NO_PEN)
        p.setBrush(_c(accent, 0.07))
        p.drawRoundedRect(QRectF(5.2, 5.2, 13.6, 13.6), 3.0, 3.0)

    # four corner supports (posts only in the corners, all sides passable)
    for cx, cy in ((2.2, 2.2), (18.0, 2.2), (2.2, 18.0), (18.0, 18.0)):
        p.setPen(NO_PEN)
        p.setBrush(_c("#040812", 0.55))
        p.drawRoundedRect(QRectF(cx - 0.7, cy - 0.7, 6.2, 6.2), 1.7, 1.7)
        pg = QLinearGradient(cx, cy, cx + 4.8, cy + 4.8)
        pg.setColorAt(0.0, QColor("#7a93cf" if open_ else "#7189c4"))
        pg.setColorAt(1.0, QColor("#24345c"))
        p.setBrush(QBrush(pg))
        p.setPen(_pen(accent, 1.05, 0.95 if open_ else 0.75))
        p.drawRoundedRect(QRectF(cx, cy, 4.8, 4.8), 1.3, 1.3)
        p.setPen(NO_PEN)
        p.setBrush(_c(accent, 0.95 if open_ else 0.55))
        p.drawEllipse(QPointF(cx + 2.4, cy + 2.4), 0.95, 0.95)
        p.setBrush(_c("#ffffff", 0.35))
        p.drawEllipse(QPointF(cx + 1.55, cy + 1.45), 0.42, 0.42)

    if open_:
        # open gate: dashed frame between the four supports + centre latch ring
        pen = _pen(accent, 0.85, 0.58, DASH)
        pen.setDashPattern([2.0, 1.8])
        p.setBrush(NO_BRUSH)
        p.setPen(pen)
        p.drawRoundedRect(QRectF(5.6, 5.6, 12.8, 12.8), 2.4, 2.4)
        # small retracted-bar stubs near the corner supports
        p.setPen(_pen(accent, 1.4, 0.55))
        for sx, ex in ((6.9, 9.3), (14.7, 17.1)):
            for sy in (9.4, 14.6):
                p.drawLine(QPointF(sx, sy), QPointF(ex, sy))
        p.setPen(_pen(accent, 1.0, 0.62))
        p.setBrush(NO_BRUSH)
        p.drawEllipse(QPointF(12.0, 12.0), 2.2, 2.2)
        p.setPen(NO_PEN)
        p.setBrush(_c(accent, 0.78))
        p.drawEllipse(QPointF(12.0, 12.0), 0.85, 0.85)
        return

    # closed gate bars stretched between the corner supports
    for by in (6.7, 12.0, 17.3):
        p.setBrush(NO_BRUSH)
        p.setPen(_pen("#0a1022", 3.0, 0.82))
        p.drawLine(QPointF(5.8, by), QPointF(18.2, by))
        p.setPen(_pen(accent, 1.6, 0.95))
        p.drawLine(QPointF(5.8, by), QPointF(18.2, by))
    # center lock medallion
    p.setPen(_pen("#0a1022", 1.3, 0.85))
    p.setBrush(QColor("#1a2747"))
    p.drawEllipse(QPointF(12.0, 12.0), 3.2, 3.2)
    p.setPen(_pen(accent, 1.0, 0.95))
    p.setBrush(NO_BRUSH)
    p.drawEllipse(QPointF(12.0, 12.0), 3.2, 3.2)
    p.setPen(NO_PEN)
    p.setBrush(QColor(accent))
    if emblem == "lever":
        # tiny tilted lever inside the medallion
        p.setPen(_pen(accent, 1.4, 0.95))
        p.drawLine(QPointF(10.6, 13.6), QPointF(13.4, 10.4))
        p.setPen(NO_PEN)
        p.drawEllipse(QPointF(13.5, 10.3), 1.0, 1.0)
        p.drawEllipse(QPointF(10.5, 13.7), 0.65, 0.65)
    else:
        # tiny pressure plate inside the medallion
        p.drawRoundedRect(QRectF(9.9, 11.2, 4.2, 2.6), 0.8, 0.8)
        p.drawPolygon(QPolygonF([
            QPointF(12.0, 10.4), QPointF(10.3, 8.6), QPointF(13.7, 8.6),
        ]))


def _draw_gate_lever(p: QPainter, t: float, open_: bool = False, **k) -> None:
    if open_:
        # Open lever gate uses the former plate-gate blue palette.
        _draw_gate(p, t, True, "#7fd4ff", "plate")
    else:
        _draw_gate(p, t, False, "#ffb86b", "lever")


def _draw_gate_plate(p: QPainter, t: float, open_: bool = False, **k) -> None:
    _draw_gate(p, t, open_, "#7fd4ff", "plate")


def _draw_turnstile(p: QPainter, t: float, angle: float) -> None:
    """One-way floor turnstile: rotate the arrow to the allowed direction."""
    _glow(p, 12.0, 12.0, 11.6, "#3ee6ff", 0.20)
    # floor pad
    p.setPen(NO_PEN)
    p.setBrush(_c("#040812", 0.5))
    p.drawRoundedRect(QRectF(2.8, 2.8, 18.4, 18.4), 4.0, 4.0)
    grad = QLinearGradient(0.0, 3.0, 0.0, 21.0)
    grad.setColorAt(0.0, QColor("#22365f"))
    grad.setColorAt(1.0, QColor("#0d1730"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#3ee6ff", 1.0, 0.75))
    p.drawRoundedRect(QRectF(3.2, 3.2, 17.6, 17.6), 3.6, 3.6)
    # corner studs
    p.setPen(NO_PEN)
    p.setBrush(_c("#b9f4ff", 0.7))
    for bx, by in ((5.2, 5.2), (18.8, 5.2), (5.2, 18.8), (18.8, 18.8)):
        p.drawEllipse(QPointF(bx, by), 0.65, 0.65)
    # arrow
    p.save()
    p.translate(12.0, 12.0)
    p.rotate(angle)
    p.translate(-12.0, -12.0)
    arrow = QPainterPath()
    arrow.moveTo(4.8, 10.1)
    arrow.lineTo(12.4, 10.1)
    arrow.lineTo(12.4, 6.6)
    arrow.lineTo(19.4, 12.0)
    arrow.lineTo(12.4, 17.4)
    arrow.lineTo(12.4, 13.9)
    arrow.lineTo(4.8, 13.9)
    arrow.closeSubpath()
    ag = QLinearGradient(4.8, 6.6, 19.4, 17.4)
    ag.setColorAt(0.0, QColor("#d8fbff"))
    ag.setColorAt(1.0, QColor("#3ee6ff"))
    p.setBrush(QBrush(ag))
    p.setPen(_pen("#f0feff", 0.9, 0.85))
    p.drawPath(arrow)
    p.restore()


def _draw_black_hole(p: QPainter, t: float) -> None:
    """Black hole: destroys moving/pushed objects and kills a shield entering."""
    pulse = 0.5 + 0.5 * math.sin(t * 3.0)
    # warm accretion glow like the first black-hole photographs
    _glow(p, 12.0, 12.0, 11.8, "#ff9a3d", 0.22 + 0.10 * pulse)
    # faint outer halo diamond
    halo = QPolygonF([
        QPointF(12.0, 1.8), QPointF(22.2, 12.0),
        QPointF(12.0, 22.2), QPointF(1.8, 12.0),
    ])
    p.setBrush(_c("#ff8a2a", 0.05 + 0.04 * pulse))
    p.setPen(_pen("#ff9a3d", 1.2, 0.30 + 0.12 * pulse))
    p.drawPolygon(halo)

    # outer diamond (the old single-diamond field shape) with a glowing ring
    outer = QPolygonF([
        QPointF(12.0, 3.0), QPointF(21.0, 12.0),
        QPointF(12.0, 21.0), QPointF(3.0, 12.0),
    ])
    grad = QRadialGradient(QPointF(12.0, 12.0), 10.5)
    grad.setColorAt(0.0, QColor("#000000"))
    grad.setColorAt(0.46, QColor("#050303"))
    grad.setColorAt(0.66, QColor("#341306"))
    grad.setColorAt(0.82, QColor("#c95816"))
    grad.setColorAt(1.0, QColor("#ffb347"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#ffb45a", 1.5, 0.82 + 0.18 * pulse))
    p.drawPolygon(outer)

    # tilted accretion-disk arcs
    p.save()
    p.translate(12.0, 12.0)
    p.rotate(-18.0)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffe0a3", 1.15, 0.72))
    p.drawArc(QRectF(-6.6, -3.2, 13.2, 6.4), 20 * 16, 140 * 16)
    p.setPen(_pen("#ff8a2a", 0.95, 0.55))
    p.drawArc(QRectF(-6.0, -3.8, 12.0, 7.6), 200 * 16, 140 * 16)
    p.restore()

    # event horizon: the inner diamond from the old field drawing
    inner = QPolygonF([
        QPointF(12.0, 8.2), QPointF(15.8, 12.0),
        QPointF(12.0, 15.8), QPointF(8.2, 12.0),
    ])
    p.setBrush(QColor("#000000"))
    p.setPen(_pen("#ffe0a3", 1.05, 0.9))
    p.drawPolygon(inner)
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffd98a", 0.8))
    p.drawEllipse(QPointF(12.0, 12.0), 0.85, 0.85)

    # four short ticks from the old field drawing
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffb45a", 1.4, 0.8))
    for x1, y1, x2, y2 in (
        (1.2, 12.0, 3.0, 12.0), (21.0, 12.0, 22.8, 12.0),
        (12.0, 1.2, 12.0, 3.0), (12.0, 21.0, 12.0, 22.8),
    ):
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _draw_petarda(p: QPainter, t: float) -> None:
    """Петарда ``e``: красная дымовая шашка со шнуром, аналог куклы."""
    tt = t or 0.0
    # искра на конце шнура
    sx, sy = 18.2, 6.2 + 0.35 * math.sin(tt * 9.0)
    _glow(p, sx, sy, 5.0, "#ffb347", 0.45 + 0.12 * math.sin(tt * 13.0))
    # корпус шашки (слегка наклонён)
    p.save()
    p.translate(11.4, 13.6)
    p.rotate(-18.0)
    grad = QLinearGradient(-4.6, 0.0, 4.6, 0.0)
    grad.setColorAt(0.0, QColor("#ff8a5c"))
    grad.setColorAt(0.42, QColor("#d92b45"))
    grad.setColorAt(1.0, QColor("#7c1024"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#ffb894", 1.0, 0.85))
    p.drawRoundedRect(QRectF(-4.6, -6.3, 9.2, 13.2), 3.4, 3.4)
    # золотые обручи
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffd166", 0.90))
    p.drawRoundedRect(QRectF(-4.6, -2.7, 9.2, 1.9), 0.9, 0.9)
    p.drawRoundedRect(QRectF(-4.6, 1.5, 9.2, 1.9), 0.9, 0.9)
    # тёмный колпачок
    p.setBrush(_c("#2c1a21", 0.96))
    p.setPen(_pen("#7d5a66", 0.8, 0.85))
    p.drawRoundedRect(QRectF(-2.9, -8.3, 5.8, 2.7), 1.2, 1.2)
    # блик
    p.setPen(_pen("#ffd2c0", 0.9, 0.5))
    p.drawLine(QPointF(-2.8, -5.6), QPointF(-2.8, 4.8))
    p.restore()
    # шнур и искра
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#e8d8b0", 1.3, 0.92))
    fuse = QPainterPath()
    fuse.moveTo(13.2, 5.8)
    fuse.cubicTo(15.4, 4.2, 15.1, 7.4, 17.4, 6.5)
    p.drawPath(fuse)
    _spark(p, sx, sy, 1.8 + 0.25 * math.sin(tt * 11.0), "#ffe08a")


def _draw_firework(p: QPainter, t: float) -> None:
    """Фейерверк ``F``: разноцветная вспышка-звезда из восьми лучей."""
    tt = t or 0.0
    flick = math.sin(tt * 5.0)
    _glow(p, 12.0, 12.0, 11.5, "#ffd166", 0.20 + 0.04 * flick)

    p.save()
    p.translate(12.0, 12.0)
    breath = 1.0 + 0.025 * math.sin(tt * 4.0)
    p.scale(breath, breath)
    p.rotate(5.0 * math.sin(tt * 1.7))

    # Пунктирная орбита вокруг вспышки.
    pen = _pen("#9ad7ff", 0.42, 0.28, DASH)
    pen.setDashPattern([1.2, 2.0])
    p.setPen(pen)
    p.setBrush(NO_BRUSH)
    p.drawEllipse(QPointF(0.0, 0.0), 9.6, 9.6)

    rays = (
        (0.0, 9.4, 8.6, "#ff4fb8"),
        (45.0, 6.7, 5.8, "#3ee6ff"),
        (90.0, 9.4, 8.6, "#ffd166"),
        (135.0, 6.7, 5.8, "#8d4dff"),
        (180.0, 9.4, 8.6, "#ff9b54"),
        (225.0, 6.7, 5.8, "#3ee6ff"),
        (270.0, 9.4, 8.6, "#ff4fb8"),
        (315.0, 6.7, 5.8, "#ffd166"),
    )
    for ang, length, width, col in rays:
        p.save()
        p.rotate(ang)
        ray = QPainterPath()
        ray.moveTo(1.0, 0.0)
        ray.cubicTo(length * 0.4, -width * 0.55,
                    length * 0.78, -width * 0.26, length, 0.0)
        ray.cubicTo(length * 0.78, width * 0.26,
                    length * 0.4, width * 0.55, 1.0, 0.0)
        ray.closeSubpath()
        grad = QLinearGradient(1.0, 0.0, length, 0.0)
        grad.setColorAt(0.0, _c("#ffffff", 0.96))
        grad.setColorAt(0.28, QColor(col).lighter(140))
        grad.setColorAt(1.0, QColor(col))
        p.setBrush(QBrush(grad))
        p.setPen(_pen("#fff3d6", 0.48, 0.85))
        p.drawPath(ray)
        p.restore()
        rad = math.radians(ang)
        tx = (length + 0.35) * math.cos(rad)
        ty = (length + 0.35) * math.sin(rad)
        _glow(p, tx, ty, 1.7, col, 0.55 + 0.08 * flick)
        p.setPen(NO_PEN)
        p.setBrush(_c("#fffbe8", 0.96))
        p.drawEllipse(QPointF(tx, ty), 0.42, 0.42)

    # Мелкие искры между лучами.
    for ang, col in ((22.5, "#ffd166"), (67.5, "#ff4fb8"),
                     (112.5, "#3ee6ff"), (157.5, "#ff9b54"),
                     (202.5, "#ffd166"), (247.5, "#ff4fb8"),
                     (292.5, "#3ee6ff"), (337.5, "#8d4dff")):
        rad = math.radians(ang)
        x = 7.0 * math.cos(rad)
        y = 7.0 * math.sin(rad)
        _glow(p, x, y, 1.5, col, 0.5)
        p.setPen(NO_PEN)
        p.setBrush(_c("#fffbe8", 0.9))
        dot = 0.34 + 0.06 * math.sin(tt * 6.0 + ang)
        p.drawEllipse(QPointF(x, y), dot, dot)

    # Яркое ядро вспышки.
    core = QRadialGradient(QPointF(-0.4, -0.6), 3.4)
    core.setColorAt(0.0, _c("#ffffff", 1.0))
    core.setColorAt(0.42, _c("#fff0a8", 0.96))
    core.setColorAt(1.0, _c("#ffb347", 0.0))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(core))
    p.drawEllipse(QPointF(0.0, 0.0), 3.4, 3.4)
    p.setPen(_pen("#8d4dff", 0.65, 0.55))
    p.setBrush(NO_BRUSH)
    p.drawEllipse(QPointF(0.0, 0.0), 2.15, 2.15)
    p.setPen(NO_PEN)
    p.setBrush(_c("#fffbe8", 0.98))
    p.drawEllipse(QPointF(0.0, 0.0), 1.15, 1.15)
    p.restore()


def _draw_sun(p: QPainter, t: float) -> None:
    """Little sun: picking it up permanently lifts the whole fog of war."""
    pulse = 0.5 + 0.5 * math.sin(t * 2.6)
    _glow(p, 12.0, 12.0, 12.4, "#ffd166", 0.30 + 0.10 * pulse)
    cx = cy = 12.0
    # rays
    p.setPen(NO_PEN)
    for i in range(12):
        ang = math.tau * i / 12.0 + 0.08 * math.sin(t * 2.0 + i * 0.7)
        tip = 9.5 if i % 2 == 0 else 8.4
        half = 0.155
        p.setBrush(QColor("#ffcf4d" if i % 2 == 0 else "#ffe58a"))
        p.drawPolygon(QPolygonF([
            QPointF(cx + 5.0 * math.cos(ang - half), cy + 5.0 * math.sin(ang - half)),
            QPointF(cx + 9.3 * math.cos(ang), cy + 9.3 * math.sin(ang)),
            QPointF(cx + 5.0 * math.cos(ang + half), cy + 5.0 * math.sin(ang + half)),
        ]))
        # extend even rays a bit further using the chosen tip
        if i % 2 == 0:
            p.setBrush(QColor("#ffcf4d"))
            p.drawPolygon(QPolygonF([
                QPointF(cx + 8.6 * math.cos(ang - 0.08), cy + 8.6 * math.sin(ang - 0.08)),
                QPointF(cx + tip * math.cos(ang), cy + tip * math.sin(ang)),
                QPointF(cx + 8.6 * math.cos(ang + 0.08), cy + 8.6 * math.sin(ang + 0.08)),
            ]))
    # central orb
    orb = QPainterPath()
    orb.addEllipse(QPointF(cx, cy), 5.6, 5.6)
    grad = QRadialGradient(QPointF(10.2, 10.0), 8.2)
    grad.setColorAt(0.0, QColor("#fff6c2"))
    grad.setColorAt(0.55, QColor("#ffd24d"))
    grad.setColorAt(1.0, QColor("#f59a1c"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#fff3c4", 1.0, 0.9))
    p.drawPath(orb)
    # highlight
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.45))
    p.drawEllipse(QPointF(9.9, 9.4), 1.5, 1.1)
    # face
    p.setBrush(QColor("#6b3a0a"))
    p.drawEllipse(QPointF(10.2, 11.9), 0.62, 0.72)
    p.drawEllipse(QPointF(13.8, 11.9), 0.62, 0.72)
    p.setBrush(_c("#ff8a5c", 0.55))
    p.drawEllipse(QPointF(8.6, 13.7), 0.9, 0.55)
    p.drawEllipse(QPointF(15.4, 13.7), 0.9, 0.55)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#6b3a0a", 1.0, 0.9))
    p.drawArc(QRectF(9.9, 12.4, 4.2, 3.4), 195 * 16, 150 * 16)


def _draw_surprise(p: QPainter, t: float) -> None:
    """Black mystery box with a white X (the Surprise counter object)."""
    # soft outer shadow
    p.setPen(NO_PEN)
    p.setBrush(_c("#000000", 0.50))
    p.drawRoundedRect(QRectF(2.6, 3.4, 19.0, 18.4), 3.6, 3.6)
    # black glossy body
    grad = QLinearGradient(0.0, 2.4, 0.0, 21.6)
    grad.setColorAt(0.0, QColor("#242a36"))
    grad.setColorAt(0.22, QColor("#0b0d13"))
    grad.setColorAt(1.0, QColor("#020305"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#596174", 1.0, 0.90))
    p.drawRoundedRect(QRectF(2.2, 2.6, 19.6, 18.8), 3.8, 3.8)
    # bevel highlight
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#9aa3b8", 0.8, 0.55))
    p.drawLine(QPointF(4.6, 4.0), QPointF(19.2, 4.0))
    p.setPen(_pen("#000000", 1.0, 0.65))
    p.drawLine(QPointF(4.6, 20.1), QPointF(19.4, 20.1))
    # white X with a faint glow
    for width, color, alpha in ((3.4, "#ffffff", 0.20), (2.0, "#ffffff", 0.98)):
        p.setPen(_pen(color, width, alpha, cap=ROUND_CAP, join=ROUND_JOIN))
        p.drawLine(QPointF(7.6, 7.6), QPointF(16.4, 16.4))
        p.drawLine(QPointF(16.4, 7.6), QPointF(7.6, 16.4))


def _draw_dense_fog(p: QPainter, t: float) -> None:
    """Полупрозрачный густой туман для палитры и оверлея редактора."""
    shift = math.sin(t * 2.3) * 0.8 if t else 0.0
    grad = QLinearGradient(0.0, 0.0, 0.0, 24.0)
    grad.setColorAt(0.0, QColor(10, 18, 42, 152))
    grad.setColorAt(0.52, QColor(12, 23, 48, 136))
    grad.setColorAt(1.0, QColor(6, 12, 28, 166))
    p.setPen(_pen("#6b91d6", 0.85, 0.34))
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(QRectF(0.8, 0.8, 22.4, 22.4), 4.4, 4.4)
    # soft cloud billows
    for cx, cy, r, alpha in (
        (6.4, 8.0, 5.4, 0.24), (12.6 + shift, 10.0, 6.6, 0.22),
        (9.0, 15.6 + shift * 0.4, 6.2, 0.18), (17.0, 16.0, 4.8, 0.18),
        (16.4, 5.6, 4.2, 0.16),
    ):
        _glow(p, cx, cy, r, "#9fc0ff", alpha)
    # wispy curls
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#bed8ff", 1.0, 0.26))
    w1 = QPainterPath()
    w1.moveTo(3.0, 8.6)
    w1.cubicTo(6.5, 6.0 + shift, 10.5, 9.8, 14.0, 7.8)
    w1.cubicTo(17.0, 6.2, 19.4, 8.2, 21.0, 7.0)
    p.drawPath(w1)
    w2 = QPainterPath()
    w2.moveTo(3.2, 15.6)
    w2.cubicTo(7.0, 13.4, 10.4, 17.4, 14.6, 15.2 + shift * 0.3)
    w2.cubicTo(17.4, 13.8, 19.6, 15.6, 21.2, 14.8)
    p.drawPath(w2)
    # tiny stars hidden in the dense mist
    p.setPen(NO_PEN)
    for sx, sy, r in ((5.2, 4.8, 0.58), (17.8, 8.6, 0.50),
                      (7.4, 19.0, 0.52), (14.6, 3.4, 0.46)):
        p.setBrush(_c("#eef6ff", 0.82))
        p.drawEllipse(QPointF(sx, sy), r, r)
        p.setBrush(_c("#ffffff", 0.35))
        p.drawEllipse(QPointF(sx, sy), r * 0.45, r * 0.45)


# ---------------------------------------------------------------------------
# Public dispatcher
# ---------------------------------------------------------------------------
HANDLERS = {
    "g": lambda p, t, **k: _draw_hfield(p, t),   # H-field: cyan horizontal waves
    "w": lambda p, t, **k: _draw_vfield(p, t),   # V-field: green vertical diamonds
    "m": lambda p, t, **k: _draw_mask(p, True, t),
    "x": lambda p, t, **k: (_draw_mask(p, False, t), _draw_switch_badge(p)),
    "s": lambda p, t, **k: _draw_fish(p, t),
    "c": lambda p, t, **k: _draw_chicken(p, t),
    "b": lambda p, t, **k: _draw_hbomb(p, t),
    "p": lambda p, t, **k: _draw_vbomb(p, t),
    "d": lambda p, t, **k: _draw_doll(p, t),
    "t": lambda p, t, **k: _draw_map_piece(p, t),
    "*": lambda p, t, **k: _draw_sun(p, t),
    "G": lambda p, t, exit_open=True, **k: _draw_exit(p, t, exit_open),
    "T": lambda p, t, **k: _draw_teleport(p, t),
    "P": lambda p, t, teleport_id=0, teleport_animated=True, **k:
        _draw_teleport(p, t, custom=True, teleport_id=teleport_id,
                       animated=teleport_animated),
    "A": lambda p, t, active=True, **k: draw_shield(p, 0, active, t),
    "B": lambda p, t, active=True, **k: draw_shield(p, 1, active, t),
    "r": lambda p, t, **k: _draw_swift(p, t),
    "u": lambda p, t, **k: _draw_hedgehog_fish(p, t),
    "h": lambda p, t, **k: _draw_hydrogen_balloon(p, t),
    "q": lambda p, t, **k: _draw_chemical_flask(p, t),
    "f": lambda p, t, **k: _draw_fence(p, t),
    "l": lambda p, t, **k: _draw_glass(p, t),
    "K": lambda p, t, **k: _draw_crystal(p, t),
    "O": lambda p, t, **k: _draw_obsidian(p, t),
    "i": lambda p, t, **k: _draw_ram(p, t),
    "L": lambda p, t, lever_on=False, **k: _draw_lever(p, t, lever_on),
    "o": lambda p, t, **k: _draw_plate(p, t),
    "n": lambda p, t, open_=False, **k: _draw_gate_lever(p, t, open_),
    "N": lambda p, t, open_=False, **k: _draw_barrier(p, t, open_),
    ">": lambda p, t, **k: _draw_turnstile(p, t, 0.0),
    "<": lambda p, t, **k: _draw_turnstile(p, t, 180.0),
    "^": lambda p, t, **k: _draw_turnstile(p, t, -90.0),
    "v": lambda p, t, **k: _draw_turnstile(p, t, 90.0),
    "z": lambda p, t, **k: _draw_black_hole(p, t),
    "X": lambda p, t, **k: _draw_surprise(p, t),
    "e": lambda p, t, **k: _draw_petarda(p, t),
    "F": lambda p, t, **k: _draw_firework(p, t),
    "~": lambda p, t, **k: _draw_dense_fog(p, t),
}


def draw_tile(p: QPainter, x: float, y: float, size: float, ch: str,
              t: float = 0.0, wall_vis: bool = True, exit_open: bool = True,
              active: bool = True, open_: bool = False,
              lever_on: bool = False, teleport_id: int = 0,
              teleport_animated: bool = True) -> None:
    """Draw map character ``ch`` at pixel rect ``(x, y, size, size)``."""
    if ch == "." or ch == "?":
        return
    if ch in ("#", "!"):
        handler = None
    else:
        handler = HANDLERS.get(ch)
        if handler is None:
            return
    p.save()
    p.translate(x, y)
    p.scale(size / 24.0, size / 24.0)
    # Never let glows/sparks/cords bleed into neighbouring cells: a dirty-rect
    # repaint of this cell must be sufficient to remove the whole tile.
    p.setClipRect(QRectF(0.0, 0.0, 24.0, 24.0),
                  Qt.ClipOperation.IntersectClip)
    if ch in ("#", "!"):
        _draw_wall(p, cracked=(ch == "!"), ghost=not wall_vis)
    else:
        handler(p, t, exit_open=exit_open, active=active,
                open_=open_, lever_on=lever_on, teleport_id=teleport_id,
                teleport_animated=teleport_animated)
    p.restore()


def draw_swatch(p: QPainter, rect: QRectF, ch: str, t: float = 0.0,
                wall_vis: bool = True, exit_open: bool = True) -> None:
    """Draw a tile on its own little floor slab (for legends and previews)."""
    p.save()
    path = QPainterPath()
    path.addRoundedRect(rect, rect.width() * 0.2, rect.width() * 0.2)
    p.setClipPath(path)
    p.fillRect(rect, QColor("#0a1122"))
    draw_floor_cell(p, rect.x(), rect.y(), rect.width(), 0, 0)
    draw_tile(p, rect.x(), rect.y(), rect.width(), ch, t=t,
              wall_vis=wall_vis, exit_open=exit_open)
    p.restore()
    p.setBrush(NO_BRUSH)
    p.setPen(_pen(theme.BORDER, 1.0, 0.9))
    p.drawPath(path)
