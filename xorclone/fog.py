"""Fog of war — explored cells accumulate, unexplored render as night sky."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap, QRadialGradient

from . import config
from .engine import W, H

class FogOfWar:
    """Трекер разведанных клеток уровня."""

    def __init__(self, width: int = W, height: int = H):
        self.width = width
        self.height = height
        self._revealed = bytearray(width * height)

    def reset(self) -> None:
        self._revealed = bytearray(self.width * self.height)

    def restore(self, data: bytes | bytearray) -> None:
        if len(data) == self.width * self.height:
            self._revealed = bytearray(data)
        else:
            self._revealed = bytearray(self.width * self.height)

    def reveal_all(self) -> bool:
        """Lift the fog from every cell of the board (irreversible)."""
        if all(self._revealed):
            return False
        self._revealed = bytearray(b"\x01" * (self.width * self.height))
        return True

    def reveal_around(self, x: int, y: int, radius: int | None = None) -> bool:
        if radius is None:
            radius = config.FOG_DEFAULT_RADIUS
        changed = False
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                nx, ny = x + dx, y + dy
                if 0 <= nx < self.width and 0 <= ny < self.height:
                    idx = ny * self.width + nx
                    if not self._revealed[idx]:
                        self._revealed[idx] = 1
                        changed = True
        return changed

    def is_revealed(self, x: int, y: int) -> bool:
        if 0 <= x < self.width and 0 <= y < self.height:
            return bool(self._revealed[y * self.width + x])
        return False

    def revealed_bytes(self) -> bytes:
        return bytes(self._revealed)

# ---------------------------------------------------------------------------
# Deterministic star field
# ---------------------------------------------------------------------------
_CELL_CACHE: dict[
    tuple[int, int],
    tuple[float, list[tuple[float, float, float, int, int, int, float, float, float]]],
] = {}

def _cell_data(gx: int, gy: int):
    """Детерминированные (tint, stars) для клетки — кэшируется."""
    key = (gx, gy)
    data = _CELL_CACHE.get(key)
    if data is not None:
        return data

    rng = random.Random(gx * 1000003 + gy * 1000033)
    tint = rng.random()
    n = 2 + rng.randint(0, 1)
    stars: list[tuple[float, float, float, int, int, int, float, float, float]] = []
    for _ in range(n):
        sx = 0.12 + rng.random() * 0.76
        sy = 0.12 + rng.random() * 0.76
        bright = 0.35 + rng.random() * 0.65
        r = 170 + int(rng.random() * 60)
        g = 190 + int(rng.random() * 50)
        b = 230 + int(rng.random() * 25)
        freq = 0.5 + rng.random() * 1.0
        phase = rng.random() * math.tau
        amp = 0.2 + rng.random() * 0.2
        stars.append((sx, sy, bright, r, g, b, freq, phase, amp))
    data = (tint, stars)
    _CELL_CACHE[key] = data
    return data

# ---------------------------------------------------------------------------
# Fractional-camera view (zoom pan): renders an 8x8- or 16x16-cell viewport
# whose top-left corner may sit between cells, using full-board revealed bytes.
# ---------------------------------------------------------------------------
def render_fog_view(side: float, dpr: float, revealed: bytes,
                    view_x: float, view_y: float, view_cells: float,
                    width: int = W, height: int = H) -> QPixmap:
    """Fog clouds and drop shadows for a fractional viewport over the board.

    Unlike :func:`render_fog_main` (which draws a local slice filling the whole
    pixmap), this keeps the cell size fixed at ``side / view_cells`` and shifts
    all cells by ``view_x``/``view_y``, so the fog pans together with the
    zoomed board.
    """
    px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)

    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    cs = side / float(view_cells)
    vx, vy = float(view_x), float(view_y)
    x0 = max(0, int(math.floor(vx)))
    y0 = max(0, int(math.floor(vy)))
    x1 = min(width, int(math.ceil(vx + view_cells)))
    y1 = min(height, int(math.ceil(vy + view_cells)))

    # ---- Cloud cells ----
    for gy in range(y0, y1):
        for gx in range(x0, x1):
            if revealed[gy * width + gx]:
                continue
            tint = _cloud_tint(gx, gy)
            c = QColor(int(3 + tint * 10), int(6 + tint * 14),
                       int(15 + tint * 25))
            p.fillRect(QRectF((gx - vx) * cs, (gy - vy) * cs,
                              cs + 0.5, cs + 0.5), c)

    # ---- Drop shadow on revealed cells adjacent to fog ----
    dirs = ((1, 0), (-1, 0), (0, 1), (0, -1),
            (1, 1), (1, -1), (-1, 1), (-1, -1))
    for gy in range(y0, y1):
        for gx in range(x0, x1):
            if not revealed[gy * width + gx]:
                continue
            x = (gx - vx) * cs
            y = (gy - vy) * cs
            for ddx, ddy in dirs:
                nx, ny = gx + ddx, gy + ddy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                if revealed[ny * width + nx]:
                    continue
                edge_x = x + cs * 0.5 + ddx * cs * 0.5
                edge_y = y + cs * 0.5 + ddy * cs * 0.5
                gr = cs * 0.6
                grad = QRadialGradient(QPointF(edge_x, edge_y), gr)
                grad.setColorAt(0.0, QColor(0, 1, 5, 200))
                grad.setColorAt(0.35, QColor(0, 1, 5, 120))
                grad.setColorAt(0.70, QColor(0, 1, 5, 40))
                grad.setColorAt(1.0, QColor(0, 1, 5, 0))
                p.setBrush(QBrush(grad))
                p.save()
                p.setClipRect(QRectF(x, y, cs, cs))
                p.drawEllipse(QPointF(edge_x, edge_y), gr, gr)
                p.restore()

    p.end()
    return px


def render_fog_stars_view(side: float, dpr: float, revealed: bytes,
                          view_x: float, view_y: float, view_cells: float,
                          t: float = 0.0, width: int = W,
                          height: int = H) -> QPixmap:
    """Static stars in fog cells for a fractional viewport (see render_fog_view)."""
    px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)

    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    cs = side / float(view_cells)
    vx, vy = float(view_x), float(view_y)
    x0 = max(0, int(math.floor(vx)))
    y0 = max(0, int(math.floor(vy)))
    x1 = min(width, int(math.ceil(vx + view_cells)))
    y1 = min(height, int(math.ceil(vy + view_cells)))

    for gy in range(y0, y1):
        for gx in range(x0, x1):
            if revealed[gy * width + gx]:
                continue
            x = (gx - vx) * cs
            y = (gy - vy) * cs
            tint = _cloud_tint(gx, gy)
            _, stars = _cell_data(gx, gy)
            star_dim = 0.4 + 0.6 * tint
            for sx_rel, sy_rel, bright, sr, sg, sb, freq, phase, amp in stars:
                sx = x + sx_rel * cs
                sy = y + sy_rel * cs
                rad = max(0.5, cs * 0.03)
                alpha = int(max(0.0, min(1.0, bright * star_dim)) * 255)
                p.setBrush(QColor(sr, sg, sb, alpha))
                p.drawEllipse(QPointF(sx, sy), rad, rad)

    p.end()
    return px


# ---------------------------------------------------------------------------
# Cloud texture + shadows (cached by reveal only)
# ---------------------------------------------------------------------------
def _cloud_tint(gx: int, gy: int) -> float:
    cloud = (
        math.sin(gx * 0.42 + 0.7)
        + math.sin(gy * 0.51 + 2.3)
        + math.sin((gx + gy) * 0.31 + 1.1)
        + math.sin((gx - gy) * 0.37 + 0.5)
    ) / 4.0
    return cloud * 0.5 + 0.5

def render_fog_main(side: float, dpr: float, revealed: bytes,
                    width: int = W, height: int = H,
                    offset_x: int = 0, offset_y: int = 0) -> QPixmap:
    """Pixmap: облачная подложка в fog-клетках + drop shadow на разведанных
    клетках у границы с туманом (8-направленно, многослойно).

    ``offset_x``/``offset_y`` — глобальные координаты левой верхней клетки
    переданного фрагмента (для зум-режима), чтобы рисунок тумана не «прыгал»
    при приближении.
    """
    px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)

    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    cs = side / width

    # ---- Cloud cells ----
    for gy in range(height):
        for gx in range(width):
            if revealed[gy * width + gx]:
                continue
            x = gx * cs
            y = gy * cs
            tint = _cloud_tint(gx + offset_x, gy + offset_y)
            r = int(3 + tint * 10)
            g = int(6 + tint * 14)
            b = int(15 + tint * 25)
            p.fillRect(QRectF(x, y, cs + 0.5, cs + 0.5), QColor(r, g, b))

    # ---- Drop shadow on revealed cells adjacent to fog ----
    # 8 направлений (включая диагонали) для равномерного покрытия.
    dirs = ((1, 0), (-1, 0), (0, 1), (0, -1),
            (1, 1), (1, -1), (-1, 1), (-1, -1))
    for gy in range(height):
        for gx in range(width):
            if not revealed[gy * width + gx]:
                continue
            x = gx * cs
            y = gy * cs
            for ddx, ddy in dirs:
                nx, ny = gx + ddx, gy + ddy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                if revealed[ny * width + nx]:
                    continue
                edge_x = x + cs * 0.5 + ddx * cs * 0.5
                edge_y = y + cs * 0.5 + ddy * cs * 0.5
                gr = cs * 0.6
                grad = QRadialGradient(QPointF(edge_x, edge_y), gr)
                grad.setColorAt(0.0, QColor(0, 1, 5, 200))
                grad.setColorAt(0.35, QColor(0, 1, 5, 120))
                grad.setColorAt(0.70, QColor(0, 1, 5, 40))
                grad.setColorAt(1.0, QColor(0, 1, 5, 0))
                p.setBrush(QBrush(grad))
                p.save()
                p.setClipRect(QRectF(x, y, cs, cs))
                p.drawEllipse(QPointF(edge_x, edge_y), gr, gr)
                p.restore()

    p.end()
    return px

# ---------------------------------------------------------------------------
# Static stars (БЕЗ мерцания — рисуется один раз)
# ---------------------------------------------------------------------------
def render_fog_stars(side: float, dpr: float, revealed: bytes, t: float = 0.0,
                     width: int = W, height: int = H,
                     offset_x: int = 0, offset_y: int = 0) -> QPixmap:
    """Pixmap: статичные звёзды в fog-клетках. Без мерцания для производительности."""
    px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)

    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    cs = side / width

    for gy in range(height):
        for gx in range(width):
            if revealed[gy * width + gx]:
                continue
            x = gx * cs
            y = gy * cs
            global_x, global_y = gx + offset_x, gy + offset_y
            tint = _cloud_tint(global_x, global_y)
            _, stars = _cell_data(global_x, global_y)
            star_dim = 0.4 + 0.6 * tint
            for sx_rel, sy_rel, bright, sr, sg, sb, freq, phase, amp in stars:
                # БЕЗ мерцания — используем постоянную яркость
                sx = x + sx_rel * cs
                sy = y + sy_rel * cs
                rad = max(0.5, cs * 0.03)
                alpha = int(max(0.0, min(1.0, bright * star_dim)) * 255)
                p.setBrush(QColor(sr, sg, sb, alpha))
                p.drawEllipse(QPointF(sx, sy), rad, rad)

    p.end()
    return px