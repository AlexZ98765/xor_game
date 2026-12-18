"""Fog of war — explored cells accumulate, unexplored render as night sky.

Public API:
  * :class:`FogOfWar` — трекер разведанных клеток (bytearray).
  * :func:`render_fog_main` — облачная текстура + drop shadow на разведанных
    клетках у границы с туманом (кэшируется по `revealed`).
  * :func:`render_fog_stars` — звёзды с медленным мерцанием (кэшируется по
    `revealed` + `t_bucket`).

Разведка — Чебышёв радиус 1 вокруг живого щита (3×3).  Разведанное
остаётся навсегда в пределах уровня (monotonic).  Миникарта
использует отдельный флаг ``have_map`` — она не связана с этим модулем.
"""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap, QRadialGradient

from .engine import W, H


class FogOfWar:
    """Трекер разведанных клеток уровня."""

    def __init__(self, width: int = W, height: int = H):
        self.width = width
        self.height = height
        self._revealed = bytearray(width * height)

    def reset(self) -> None:
        self._revealed = bytearray(self.width * self.height)

    def reveal_around(self, x: int, y: int, radius: int = 1) -> bool:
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
# Формат star: (rel_x, rel_y, brightness, r, g, b, twinkle_freq, twinkle_phase, twinkle_amp)
_CELL_CACHE: dict[
    tuple[int, int],
    tuple[float, list[tuple[float, float, float, int, int, int, float, float, float]]],
] = {}


def _cell_data(gx: int, gy: int):
    """Детерминированные (tint, stars) для клетки — кэшируется.

    Звёзды получают свои twinkle_freq (0.5..1.5 рад/с → период 4..12 c),
    phase (0..2π) и amp (0.2..0.4), чтобы мерцать вразнобой и медленно.
    """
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
        freq = 0.5 + rng.random() * 1.0        # рад/с → период 4..12 c
        phase = rng.random() * math.tau
        amp = 0.2 + rng.random() * 0.2         # ±20..40% яркости
        stars.append((sx, sy, bright, r, g, b, freq, phase, amp))
    data = (tint, stars)
    _CELL_CACHE[key] = data
    return data


# ---------------------------------------------------------------------------
# Cloud texture + shadows (cached by reveal only)
# ---------------------------------------------------------------------------
def render_fog_main(side: float, dpr: float, revealed: bytes,
                    width: int = W, height: int = H) -> QPixmap:
    """Pixmap: облачная подложка в fog-клетках + drop shadow на разведанных
    клетках у границы с туманом (8-направленно, многослойно)."""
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
            cloud = (
                math.sin(gx * 0.42 + 0.7)
                + math.sin(gy * 0.51 + 2.3)
                + math.sin((gx + gy) * 0.31 + 1.1)
                + math.sin((gx - gy) * 0.37 + 0.5)
            ) / 4.0
            tint = cloud * 0.5 + 0.5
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
                gr = cs * 0.95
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
# Twinkling stars (cached by reveal + time bucket)
# ---------------------------------------------------------------------------
def render_fog_stars(side: float, dpr: float, revealed: bytes, t: float = 0.0,
                     width: int = W, height: int = H) -> QPixmap:
    """Pixmap: звёзды с медленным мерцанием — только в fog-клетках,
    везде остальное прозрачно."""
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
            # Та же cloud-формула, что в render_fog_main — чтобы star_dim
            # совпадал с "освещённостью" участка.
            cloud = (
                math.sin(gx * 0.42 + 0.7)
                + math.sin(gy * 0.51 + 2.3)
                + math.sin((gx + gy) * 0.31 + 1.1)
                + math.sin((gx - gy) * 0.37 + 0.5)
            ) / 4.0
            tint = cloud * 0.5 + 0.5
            _, stars = _cell_data(gx, gy)
            star_dim = 0.4 + 0.6 * tint
            for sx_rel, sy_rel, bright, sr, sg, sb, freq, phase, amp in stars:
                twinkle = 1.0 + amp * math.sin(t * freq + phase)
                sx = x + sx_rel * cs
                sy = y + sy_rel * cs
                rad = max(0.5, cs * 0.03)
                alpha = int(max(0.0, min(1.0, bright * star_dim * twinkle)) * 255)
                p.setBrush(QColor(sr, sg, sb, alpha))
                p.drawEllipse(QPointF(sx, sy), rad, rad)

    p.end()
    return px