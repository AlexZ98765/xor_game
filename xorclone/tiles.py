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
            crack = QPainterPath()
            crack.moveTo(13.6, 2.6)
            crack.lineTo(11.6, 7.0)
            crack.lineTo(14.0, 9.8)
            crack.lineTo(11.8, 13.4)
            crack.lineTo(13.2, 17.0)
            p.setPen(_pen("#ffb86b", 1.0, 0.55))
            p.drawPath(crack)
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
        crack = QPainterPath()
        crack.moveTo(13.8, 1.6)
        crack.lineTo(11.5, 6.6)
        crack.lineTo(14.2, 9.6)
        crack.lineTo(11.7, 13.4)
        crack.lineTo(13.3, 17.6)
        crack.lineTo(12.2, 22.2)
        p.setBrush(NO_BRUSH)
        p.setPen(_pen("#2a1602", 1.7, 0.55))
        p.drawPath(crack)
        p.setPen(_pen("#ffc078", 1.05, 0.92))
        p.drawPath(crack)


# ---------------------------------------------------------------------------
# Force fields
# ---------------------------------------------------------------------------
# H-field (g): horizontal cyan waves — passes horizontal movement.
# V-field (w): vertical green diamond threads — passes vertical movement.
def _draw_vfield(p: QPainter, t: float) -> None:
    pulse = 0.5 + 0.5 * math.sin(t * 3.0)
    _glow(p, 12.0, 12.0, 11.6, "#5dffa0", 0.16 + 0.12 * pulse)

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
            c_hi = QColor(int(0x8a + (0x6a - 0x8a) * s), 255,
                          int(0xbf + (0xf4 - 0xbf) * s))
            c_lo = QColor(int(0x5d + (0x30 - 0x5d) * s),
                          int(0xff + (0xd6 - 0xff) * s),
                          int(0xa0 + (0xdc - 0xa0) * s))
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
            p.setPen(_pen("#b6ffd9", 0.95, 0.72 * bright))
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
    p.setBrush(_c("#f0fff8", 0.70))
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
    _glow(p, 12.0, 12.0, 12.2, "#b18cff", 0.32)
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffb3ea", 0.95))
    for pts in (
        ((12.0, 1.2), (9.4, 4.1), (14.6, 4.1)),
        ((12.0, 22.8), (9.4, 19.9), (14.6, 19.9)),
    ):
        p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))
    _draw_bomb_common(p, 12.0, 12.0, 5.0, "#d4b8ff", (16.3, 4.5), t + 0.4)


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

def _draw_map_piece(p: QPainter, t: float) -> None:
    pulse = 0.5 + 0.5 * math.sin(t * 2.6)
    _glow(p, 12.0, 12.0, 12.0, "#8f7bff", 0.30 + 0.10 * pulse)

    # Кусок пазла: левая и нижняя стороны плоские (прямой угол внизу-слева),
    # сверху — впадина (r=2.8), справа — выступ (r=2.8).
    body = QPainterPath()
    body.addRoundedRect(QRectF(4.6, 6.0, 12.0, 12.0), 1.0, 1.0)

    # Впадина сверху
    blank = QPainterPath()
    blank.addEllipse(QPointF(10.6, 7.0), 3.0, 3.0)
    body = body.subtracted(blank)

    # Впадина слева
    blank = QPainterPath()
    blank.addEllipse(QPointF(6.0, 12.0), 3.0, 3.0)
    body = body.subtracted(blank)

    # Выступ справа
    tab = QPainterPath()
    tab.addEllipse(QPointF(18.6, 12.0), 2.6, 2.6)
    body = body.united(tab)

    # Градиент — тот же пурпурный
    grad = QLinearGradient(4.0, 5.0, 19.0, 19.0)
    grad.setColorAt(0.0, QColor("#d1c5ff"))
    grad.setColorAt(1.0, QColor("#6a4dff"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#ece5ff", 1.0, 0.8))
    p.drawPath(body)

    # Компас-звезда в центре тела
    star = QLinearGradient(0.0, 9.0, 0.0, 15.0)
    star.setColorAt(0.0, QColor("#fff8d6"))
    star.setColorAt(1.0, QColor("#ffd166"))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(star))
    cx, cy = 12.6, 14.0
    p.drawPolygon(QPolygonF([
        QPointF(cx, cy - 2.4), QPointF(cx + 0.7, cy - 0.7),
        QPointF(cx + 2.4, cy), QPointF(cx + 0.7, cy + 0.7),
        QPointF(cx, cy + 2.4), QPointF(cx - 0.7, cy + 0.7),
        QPointF(cx - 2.4, cy), QPointF(cx - 0.7, cy - 0.7),
    ]))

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


def _draw_teleport(p: QPainter, t: float) -> None:
    pulse = 0.5 + 0.5 * math.sin(t * 3.4 + 0.7)
    _glow(p, 12.0, 12.0, 11.8, "#8f7bff", 0.24 + 0.12 * pulse)
    p.save()
    p.translate(12.0, 12.0)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#b7a9ff", 1.5, 0.9))
    p.drawEllipse(QPointF(0.0, 0.0), 8.1, 8.1)
    p.rotate(math.degrees(t * 1.5))
    pen = _pen("#3ee6ff", 1.45, 0.92, DASH)
    pen.setDashPattern([3.0, 2.4])
    p.setPen(pen)
    p.drawEllipse(QPointF(0.0, 0.0), 5.7, 5.7)
    p.restore()
    p.setPen(NO_PEN)
    p.setBrush(_c("#effcff", 0.96))
    p.drawEllipse(QPointF(12.0, 12.0), 1.75 + 0.35 * pulse, 1.75 + 0.35 * pulse)
    p.setBrush(QColor("#3ee6ff"))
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
    """The swift flies right (mirror image of the chicken's flight)."""
    bob = 0.35 * math.sin(t * 5.0)
    _glow(p, 12.0, 12.0, 12.0, "#4fc3ff", 0.30)
    p.save()
    p.translate(0.0, bob)

    # swept swallow wings
    p.setPen(NO_PEN)
    p.setBrush(_c("#3f8cff", 0.95))
    wing_top = QPainterPath()
    wing_top.moveTo(9.6, 11.2)
    wing_top.quadTo(7.0, 4.0, 2.2, 2.8)
    wing_top.quadTo(5.4, 6.6, 6.6, 12.2)
    wing_top.closeSubpath()
    p.drawPath(wing_top)
    p.setBrush(_c("#5aa7ff", 0.95))
    wing_bot = QPainterPath()
    wing_bot.moveTo(9.8, 12.8)
    wing_bot.quadTo(7.2, 19.6, 2.4, 21.2)
    wing_bot.quadTo(5.6, 17.4, 6.8, 12.0)
    wing_bot.closeSubpath()
    p.drawPath(wing_bot)

    # forked tail on the left
    p.setBrush(QColor("#2f6fe0"))
    p.drawPolygon(QPolygonF([
        QPointF(6.6, 12.0), QPointF(1.4, 8.8), QPointF(4.2, 12.0),
        QPointF(1.4, 15.4),
    ]))

    # streamlined body
    grad = QLinearGradient(0.0, 8.5, 0.0, 15.5)
    grad.setColorAt(0.0, QColor("#b9e7ff"))
    grad.setColorAt(1.0, QColor("#2d6fd8"))
    body = QPainterPath()
    body.addEllipse(QPointF(11.8, 12.0), 6.2, 3.3)
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#dff5ff", 0.85, 0.65))
    p.drawPath(body)

    # head and beak pointing right
    head = QPainterPath()
    head.addEllipse(QPointF(17.2, 11.2), 2.75, 2.75)
    hg = QLinearGradient(0.0, 8.4, 0.0, 14.0)
    hg.setColorAt(0.0, QColor("#d8f2ff"))
    hg.setColorAt(1.0, QColor("#3d82e8"))
    p.setBrush(QBrush(hg))
    p.setPen(_pen("#e8f8ff", 0.85, 0.7))
    p.drawPath(head)
    p.setPen(NO_PEN)
    p.setBrush(QColor("#ffb020"))
    p.drawPolygon(QPolygonF([
        QPointF(19.6, 10.8), QPointF(23.2, 11.7), QPointF(19.6, 12.5),
    ]))
    # eye
    p.setBrush(QColor("#0a1b3a"))
    p.drawEllipse(QPointF(18.1, 10.7), 0.75, 0.75)
    p.setBrush(_c("#ffffff", 0.9))
    p.drawEllipse(QPointF(18.35, 10.45), 0.27, 0.27)
    # breast hint
    p.setBrush(_c("#ffd6a0", 0.85))
    p.drawEllipse(QPointF(15.2, 13.4), 1.9, 1.25)
    p.restore()


def _draw_balloon(p: QPainter, t: float) -> None:
    bob = 0.55 * math.sin(t * 3.2)
    _glow(p, 12.0, 9.0 + bob, 11.8, "#ff7fae", 0.28)
    p.save()
    # rising motion chevrons (small, translucent)
    p.setBrush(NO_BRUSH)
    for k, y0 in enumerate((20.4, 22.6)):
        a = 0.55 - 0.22 * k
        p.setPen(_pen("#ffb3d1", 1.1, a))
        p.drawLine(QPointF(4.6, y0 - 1.2), QPointF(6.2, y0 - 2.6))
        p.drawLine(QPointF(6.2, y0 - 2.6), QPointF(7.8, y0 - 1.2))
        p.drawLine(QPointF(16.2, y0 - 1.2), QPointF(17.8, y0 - 2.6))
        p.drawLine(QPointF(17.8, y0 - 2.6), QPointF(19.4, y0 - 1.2))

    # balloon envelope
    envelope = QPainterPath()
    envelope.addEllipse(QPointF(12.0, 8.6 + bob), 6.2, 7.6)
    grad = QRadialGradient(QPointF(9.6, 5.8 + bob), 11.0)
    grad.setColorAt(0.0, QColor("#ffe0ec"))
    grad.setColorAt(0.35, QColor("#ff8fb6"))
    grad.setColorAt(1.0, QColor("#c93a72"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#ffd0e2", 1.05, 0.85))
    p.drawPath(envelope)

    # glossy highlight
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffffff", 0.45))
    p.drawEllipse(QPointF(9.3, 5.6 + bob), 1.7, 2.5)

    # knot
    p.setBrush(QColor("#ffd166"))
    p.drawPolygon(QPolygonF([
        QPointF(11.1, 16.1 + bob), QPointF(12.9, 16.1 + bob),
        QPointF(12.0, 17.6 + bob),
    ]))
    # wavy string
    string = QPainterPath()
    string.moveTo(12.0, 17.4 + bob)
    string.cubicTo(14.4, 19.0 + bob, 9.6, 20.6, 12.2, 22.8 + bob)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffe6a6", 1.0, 0.9))
    p.drawPath(string)
    p.restore()


def _draw_dynamite_stick(p: QPainter, x: float, top: float, bottom: float,
                         w: float, light: str, dark: str, outline: str) -> None:
    """One cardboard dynamite stick with a cylindrical gradient."""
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
    p.setBrush(_c("#ffffff", 0.24))
    p.drawRoundedRect(QRectF(x + w * 0.22, top + 0.9, w * 0.16, bottom - top - 2.0),
                      w * 0.08, w * 0.08)
    # dark top cap
    p.setBrush(_c(outline, 0.35))
    p.drawEllipse(QPointF(x + w * 0.5, top + 0.75), w * 0.32, 0.7)


def _draw_dynamite_bundle(p: QPainter, t: float, light: str, dark: str,
                          outline: str, strap: str, fuse_color: str,
                          fuse_end: tuple[float, float]) -> None:
    """A bundle of three dynamite sticks with a cord hanging from below."""
    # side sticks first, the middle one slightly in front
    _draw_dynamite_stick(p, 4.9, 5.8, 17.1, 4.4, light, dark, outline)
    _draw_dynamite_stick(p, 14.7, 6.0, 17.1, 4.4, light, dark, outline)
    _draw_dynamite_stick(p, 9.8, 4.8, 17.5, 4.4, light, dark, outline)

    # two binding straps around the bundle
    for sy in (8.3, 13.4):
        p.setBrush(_c(strap, 0.96))
        p.setPen(_pen(outline, 1.0, 0.9))
        p.drawRoundedRect(QRectF(4.5, sy, 15.0, 1.95), 0.75, 0.75)
        p.setPen(NO_PEN)
        p.setBrush(_c("#ffffff", 0.35))
        p.drawRoundedRect(QRectF(5.3, sy + 0.45, 13.4, 0.38), 0.18, 0.18)
        # small buckle on the central stick
        p.setBrush(_c(outline, 0.85))
        p.drawRoundedRect(QRectF(11.05, sy - 0.25, 1.9, 2.45), 0.45, 0.45)
        p.setBrush(_c(strap, 0.95))
        p.drawRoundedRect(QRectF(11.55, sy + 0.3, 0.9, 1.35), 0.25, 0.25)

    # cord from the bottom of the bundle
    ex, ey = fuse_end
    fuse = QPainterPath()
    fuse.moveTo(12.0, 17.5)
    fuse.cubicTo(12.0, 19.6, ex, 19.2, ex, ey)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen(outline, 2.4, 0.9))
    p.drawPath(fuse)
    p.setPen(_pen(fuse_color, 1.3, 0.96))
    p.drawPath(fuse)
    flick = 0.85 + 0.15 * math.sin(t * 16.0)
    _spark(p, ex, ey, 2.0 * flick, "#ffe08a", 1.0)


def _draw_upbomb(p: QPainter, t: float) -> None:
    """Хлопушка: связка динамитных шашек со шнуром снизу, взрывается влево-вправо."""
    _glow(p, 12.0, 11.8, 12.2, "#ff6b7a", 0.32)
    # horizontal blast markers
    p.setPen(NO_PEN)
    p.setBrush(_c("#ffd0a8", 0.95))
    for pts in (
        ((1.2, 12.1), (4.1, 9.5), (4.1, 14.7)),
        ((22.8, 12.1), (19.9, 9.5), (19.9, 14.7)),
    ):
        p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))
    # upward motion chevron above the bundle
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffe0c2", 1.3, 0.9))
    p.drawLine(QPointF(10.2, 3.5), QPointF(12.0, 1.4))
    p.drawLine(QPointF(12.0, 1.4), QPointF(13.8, 3.5))
    _draw_dynamite_bundle(
        p, t, "#ff9a8a", "#b82636", "#4d0f1c", "#ffd166", "#ffe6a6",
        (8.6, 22.4),
    )


def _draw_rightbomb(p: QPainter, t: float) -> None:
    """Петарда: связка динамитных шашек со шнуром снизу, взрывается вверх-вниз."""
    _glow(p, 12.0, 11.8, 12.2, "#5de8a4", 0.30)
    # vertical blast markers on the left margin
    p.setPen(NO_PEN)
    p.setBrush(_c("#c8ffd9", 0.95))
    p.drawPolygon(QPolygonF([
        QPointF(2.3, 6.2), QPointF(0.7, 9.6), QPointF(3.9, 9.6),
    ]))
    p.drawPolygon(QPolygonF([
        QPointF(2.3, 17.8), QPointF(0.7, 14.4), QPointF(3.9, 14.4),
    ]))
    _draw_dynamite_bundle(
        p, t, "#8af2c8", "#137a5e", "#073828", "#d8ff9a", "#e8ffb8",
        (15.4, 22.4),
    )


def _draw_fence(p: QPainter, t: float) -> None:
    """Wattle fence: woven sticks that stop only dolls."""
    _glow(p, 12.0, 12.0, 11.6, "#d9a36a", 0.18)
    # vertical stakes with dark outline
    for sx in (5.4, 12.0, 18.6):
        p.setPen(_pen("#3c2410", 2.5, 0.85))
        p.drawLine(QPointF(sx, 3.4), QPointF(sx, 21.4))
        p.setPen(_pen("#d9a36a", 1.35, 0.95))
        p.drawLine(QPointF(sx, 3.6), QPointF(sx, 21.2))
    # woven horizontal bands (gentle sine wave over/under stakes)
    for i, y0 in enumerate((7.4, 12.0, 16.6)):
        path = QPainterPath()
        x = 2.4
        first = True
        while x <= 21.61:
            y = y0 + 1.15 * math.sin((x - 2.4) * 0.9 + i * math.pi)
            if first:
                path.moveTo(x, y)
                first = False
            else:
                path.lineTo(x, y)
            x += 0.7
        p.setBrush(NO_BRUSH)
        p.setPen(_pen("#4a2c12", 2.6, 0.9))
        p.drawPath(path)
        p.setPen(_pen("#efbf82", 1.35, 0.95))
        p.drawPath(path)
        # little knots at the stakes
        p.setPen(NO_PEN)
        p.setBrush(_c("#ffe0b0", 0.75))
        for sx in (5.4, 12.0, 18.6):
            yy = y0 + 1.15 * math.sin((sx - 2.4) * 0.9 + i * math.pi)
            p.drawEllipse(QPointF(sx, yy), 0.75, 0.75)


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
    # diagonal highlights
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#ffffff", 1.25, 0.55))
    p.drawLine(QPointF(6.2, 8.4), QPointF(10.8, 4.6))
    p.drawLine(QPointF(8.6, 8.4), QPointF(11.0, 6.4))
    p.setPen(_pen("#ffffff", 0.9, 0.32))
    p.drawLine(QPointF(15.2, 18.4), QPointF(18.2, 15.4))
    # sparkle
    sx, sy = 16.6, 7.6
    p.setPen(_pen("#ffffff", 1.0, 0.75 + 0.2 * pulse))
    p.drawLine(QPointF(sx - 1.3, sy), QPointF(sx + 1.3, sy))
    p.drawLine(QPointF(sx, sy - 1.3), QPointF(sx, sy + 1.3))


def _draw_ram(p: QPainter, t: float) -> None:
    """Stone idol (ram): a regular octagon with a slightly turned face."""
    _glow(p, 12.0, 12.0, 12.4, "#b9c6e0", 0.22)
    cx = cy = 12.0
    radius = 9.5

    def _octagon(r: float) -> QPolygonF:
        pts = []
        for i in range(8):
            ang = math.radians(22.5 + i * 45.0)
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
    for i in (7, 0, 1):
        ang_a = math.radians(22.5 + i * 45.0)
        ang_b = math.radians(22.5 + ((i + 1) % 8) * 45.0)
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
    """Two-post gate; ``emblem`` is 'lever' or 'plate'."""
    _glow(p, 12.0, 12.0, 11.8, accent, 0.16 if open_ else 0.24)
    # posts
    p.setPen(NO_PEN)
    p.setBrush(_c("#040812", 0.55))
    p.drawRoundedRect(QRectF(2.2, 2.4, 4.4, 19.8), 1.4, 1.4)
    p.drawRoundedRect(QRectF(17.4, 2.4, 4.4, 19.8), 1.4, 1.4)
    for px in (3.0, 18.2):
        pg = QLinearGradient(0.0, 2.4, 0.0, 22.0)
        pg.setColorAt(0.0, QColor("#7189c4"))
        pg.setColorAt(1.0, QColor("#24345c"))
        p.setBrush(QBrush(pg))
        p.setPen(_pen(accent, 0.9, 0.75))
        p.drawRoundedRect(QRectF(px, 2.8, 2.8, 18.8), 1.1, 1.1)

    if open_:
        # retracted bars hidden in the posts, faint threshold and arrow
        p.setBrush(NO_BRUSH)
        pen = _pen(accent, 0.8, 0.45, DASH)
        pen.setDashPattern([2.2, 2.0])
        p.setPen(pen)
        p.drawLine(QPointF(6.6, 4.4), QPointF(6.6, 20.0))
        p.drawLine(QPointF(17.4, 4.4), QPointF(17.4, 20.0))
        p.setPen(NO_PEN)
        p.setBrush(_c(accent, 0.28))
        p.drawRoundedRect(QRectF(7.4, 20.3, 9.2, 1.5), 0.7, 0.7)
        return

    # closed gate bars
    for by in (6.8, 12.0, 17.2):
        p.setBrush(NO_BRUSH)
        p.setPen(_pen("#0a1022", 3.0, 0.8))
        p.drawLine(QPointF(5.2, by), QPointF(18.8, by))
        p.setPen(_pen(accent, 1.6, 0.95))
        p.drawLine(QPointF(5.2, by), QPointF(18.8, by))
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
    _draw_gate(p, t, open_, "#ffb86b", "lever")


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


def _draw_spikes(p: QPainter, t: float) -> None:
    """Hedgehog: destroys moving/pushed objects and kills a shield entering."""
    pulse = 0.5 + 0.5 * math.sin(t * 4.2)
    # cool teal forest glow instead of the old hot solar orange
    _glow(p, 12.0, 12.4, 12.2, "#5fd6a0", 0.20 + 0.07 * pulse)
    cx, cy = 12.0, 12.5
    # spines
    p.setPen(NO_PEN)
    n = 14
    for i in range(n):
        ang = math.tau * i / n + 0.12 * math.sin(t * 2.0 + i)
        tip_r = 9.3 + (0.45 if i % 2 == 0 else 0.0)
        left = ang - 0.20
        right = ang + 0.20
        p.setBrush(QColor("#2f9e8f" if i % 2 == 0 else "#6fe0c0"))
        p.drawPolygon(QPolygonF([
            QPointF(cx + 5.2 * math.cos(left), cy + 5.2 * math.sin(left)),
            QPointF(cx + tip_r * math.cos(ang), cy + tip_r * math.sin(ang)),
            QPointF(cx + 5.2 * math.cos(right), cy + 5.2 * math.sin(right)),
        ]))
    # body
    body = QPainterPath()
    body.addEllipse(QPointF(cx, cy), 5.6, 5.2)
    grad = QRadialGradient(QPointF(cx - 1.4, cy - 1.8), 7.6)
    grad.setColorAt(0.0, QColor("#f0e2c8"))
    grad.setColorAt(0.55, QColor("#b58c68"))
    grad.setColorAt(1.0, QColor("#5f4634"))
    p.setBrush(QBrush(grad))
    p.setPen(_pen("#f4e8d0", 0.95, 0.75))
    p.drawPath(body)
    # face
    p.setPen(NO_PEN)
    p.setBrush(QColor("#1e1a22"))
    p.drawEllipse(QPointF(10.2, 11.2), 0.75, 0.85)
    p.drawEllipse(QPointF(13.8, 11.2), 0.75, 0.85)
    p.setBrush(QColor("#fff5e6"))
    p.drawEllipse(QPointF(10.0, 10.9), 0.26, 0.26)
    p.drawEllipse(QPointF(13.6, 10.9), 0.26, 0.26)
    p.setBrush(QColor("#8a5a4a"))
    p.drawEllipse(QPointF(12.0, 13.6), 0.95, 0.75)
    p.setBrush(NO_BRUSH)
    p.setPen(_pen("#4a3528", 0.85, 0.85))
    p.drawArc(QRectF(10.3, 13.6, 3.4, 2.2), 200 * 16, 140 * 16)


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
    "B": lambda p, t, active=True, **k: draw_shield(p, 0, active, t),
    "A": lambda p, t, active=True, **k: draw_shield(p, 1, active, t),
    "r": lambda p, t, **k: _draw_swift(p, t),
    "u": lambda p, t, **k: _draw_balloon(p, t),
    "h": lambda p, t, **k: _draw_upbomb(p, t),
    "q": lambda p, t, **k: _draw_rightbomb(p, t),
    "f": lambda p, t, **k: _draw_fence(p, t),
    "l": lambda p, t, **k: _draw_glass(p, t),
    "i": lambda p, t, **k: _draw_ram(p, t),
    "L": lambda p, t, lever_on=False, **k: _draw_lever(p, t, lever_on),
    "o": lambda p, t, **k: _draw_plate(p, t),
    "n": lambda p, t, open_=False, **k: _draw_gate_lever(p, t, open_),
    "N": lambda p, t, open_=False, **k: _draw_gate_plate(p, t, open_),
    ">": lambda p, t, **k: _draw_turnstile(p, t, 0.0),
    "<": lambda p, t, **k: _draw_turnstile(p, t, 180.0),
    "^": lambda p, t, **k: _draw_turnstile(p, t, -90.0),
    "v": lambda p, t, **k: _draw_turnstile(p, t, 90.0),
    "z": lambda p, t, **k: _draw_spikes(p, t),
}


def draw_tile(p: QPainter, x: float, y: float, size: float, ch: str,
              t: float = 0.0, wall_vis: bool = True, exit_open: bool = True,
              active: bool = True, open_: bool = False,
              lever_on: bool = False) -> None:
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
    if ch in ("#", "!"):
        _draw_wall(p, cracked=(ch == "!"), ghost=not wall_vis)
    else:
        handler(p, t, exit_open=exit_open, active=active,
                open_=open_, lever_on=lever_on)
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
