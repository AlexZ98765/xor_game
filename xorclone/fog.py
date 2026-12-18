"""Fog of war — explored cells accumulate, unexplored render as night sky.

Public API:
  * :class:`FogOfWar` — трекер разведанных клеток (bytearray).
  * :func:`render_fog` — рисует pixmap-маску: прозрачная на разведанных
    клетках, ночное небо (синевато-чёрный + звёзды) на неразведанных.

Разведка — Чебышёв радиус 1 вокруг живого щита (3×3).  Разведанное
остаётся навсегда в пределах уровня (monotonic).  Миникарта
использует отдельный флаг ``have_map`` — она не связана с этим модулем.
"""

from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap

from .engine import W, H


class FogOfWar:
    """Трекер разведанных клеток уровня."""

    def __init__(self, width: int = W, height: int = H):
        self.width = width
        self.height = height
        self._revealed = bytearray(width * height)

    def reset(self) -> None:
        """Очистить все разведанные клетки (вызывать на старте уровня)."""
        self._revealed = bytearray(self.width * self.height)

    def reveal_around(self, x: int, y: int, radius: int = 1) -> bool:
        """Разведать клетки в Чебышёв радиусе от (x, y).

        Возвращает True, если открылась хотя бы одна новая клетка
        (сигнал к сбросу кэша pixmap у BoardView).
        """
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
        """Снимок для ключа кэша."""
        return bytes(self._revealed)


# ---------------------------------------------------------------------------
# Star field — детерминированно по клетке, кэшируется между рендерами.
# ---------------------------------------------------------------------------
_CELL_CACHE: dict[
    tuple[int, int],
    tuple[float, list[tuple[float, float, float, int, int, int]]],
] = {}


def _cell_data(gx: int, gy: int):
    """Вернуть (tint, stars) для клетки.  ``tint`` — вариация базового цвета,
    ``stars`` — список (rel_x, rel_y, brightness, r, g, b).
    """
    key = (gx, gy)
    data = _CELL_CACHE.get(key)
    if data is not None:
        return data

    rng = random.Random(gx * 1000003 + gy * 1000033)
    tint = rng.random()          # 0..1 → вариация оттенка «неба»
    n = 2 + rng.randint(0, 1)    # 2–3 звезды на клетку
    stars: list[tuple[float, float, float, int, int, int]] = []
    for _ in range(n):
        sx = 0.12 + rng.random() * 0.76
        sy = 0.12 + rng.random() * 0.76
        bright = 0.35 + rng.random() * 0.65
        r = 170 + int(rng.random() * 60)   # холодный бело-голубой
        g = 190 + int(rng.random() * 50)
        b = 230 + int(rng.random() * 25)
        stars.append((sx, sy, bright, r, g, b))
    data = (tint, stars)
    _CELL_CACHE[key] = data
    return data


def render_fog(side: float, dpr: float, revealed: bytes,
               width: int = W, height: int = H) -> QPixmap:
    """Нарисовать pixmap-маску тумана.

    Прозрачная на разведанных клетках, на неразведанных — ночное небо
    (синевато-чёрная подложка с вариацией оттенка по клетке + россыпь
    мелких звёзд).  Вызывающий код обрезает по форме доски и блитит в
    ``(bx, by)``.
    """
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

            tint, stars = _cell_data(gx, gy)

            # Синевато-чёрная подложка.  Лёгкая вариация по клетке —
            # «небо» не выглядит однотонным.
            bg_r = int(4 + tint * 4)    # 4..8
            bg_g = int(8 + tint * 6)    # 8..14
            bg_b = int(18 + tint * 12)  # 18..30
            p.fillRect(QRectF(x, y, cs + 0.5, cs + 0.5),
                       QColor(bg_r, bg_g, bg_b))

            # Звёзды — мелкие точки с переменной яркостью.
            for sx_rel, sy_rel, bright, r, g, b in stars:
                sx = x + sx_rel * cs
                sy = y + sy_rel * cs
                sr = max(0.5, cs * 0.03)   # ~0.75 px на 25-пиксельной клетке
                p.setBrush(QColor(r, g, b, int(bright * 255)))
                p.drawEllipse(QPointF(sx, sy), sr, sr)

    p.end()
    return px