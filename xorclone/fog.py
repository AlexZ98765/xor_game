"""Fog of war — explored cells accumulate, unexplored render as night sky.

Public API:
  * :class:`FogOfWar` — трекер разведанных клеток (bytearray).
  * :func:`render_fog` — рисует pixmap-маску: прозрачная на разведанных
    клетках (с мягкой тенью у границы), ночное небо с облачной текстурой
    и звёздами на неразведанных.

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
    """Вернуть (tint, stars) для клетки.

    ``tint`` — вариация базового цвета (0..1), ``stars`` — список
    (rel_x, rel_y, brightness, r, g, b).  Кэшируется: звёзды в клетке
    не мигают и не переезжают между рендерами.
    """
    key = (gx, gy)
    data = _CELL_CACHE.get(key)
    if data is not None:
        return data

    rng = random.Random(gx * 1000003 + gy * 1000033)
    tint = rng.random()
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

    Прозрачная на разведанных клетках (но с мягкой тенью у границы с
    неразведанными — эффект «облако нависает»), на неразведанных —
    облачная подложка: синевато-чёрный с крупной текстурой + звёзды.
    """
    px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
    px.setDevicePixelRatio(dpr)
    px.fill(Qt.GlobalColor.transparent)

    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)

    cs = side / width

    # ---- Pass 1: fog cells — облачная текстура + звёзды ----
    for gy in range(height):
        for gx in range(width):
            if revealed[gy * width + gx]:
                continue

            x = gx * cs
            y = gy * cs

            # Крупная «облачная» текстура: 4 низкочастотных синуса дают
            # пышную неоднородность.  tint ∈ [0, 1]:
            #   0 = тёмная сердцевина облака
            #   1 = более светлый «освещённый» край
            cloud = (
                math.sin(gx * 0.42 + 0.7)
                + math.sin(gy * 0.51 + 2.3)
                + math.sin((gx + gy) * 0.31 + 1.1)
                + math.sin((gx - gy) * 0.37 + 0.5)
            ) / 4.0
            tint = cloud * 0.5 + 0.5

            r = int(3 + tint * 10)     # 3..13
            g = int(6 + tint * 14)     # 6..20
            b = int(15 + tint * 25)    # 15..40

            p.fillRect(QRectF(x, y, cs + 0.5, cs + 0.5), QColor(r, g, b))

            # Звёзды: ярче на «освещённых» участках облака, тусклее в тени.
            _, stars = _cell_data(gx, gy)
            star_dim = 0.4 + 0.6 * tint
            for sx_rel, sy_rel, bright, sr, sg, sb in stars:
                sx = x + sx_rel * cs
                sy = y + sy_rel * cs
                rad = max(0.5, cs * 0.03)
                p.setBrush(QColor(sr, sg, sb, int(bright * 255 * star_dim)))
                p.drawEllipse(QPointF(sx, sy), rad, rad)

    # ---- Pass 2: drop shadow на разведанных клетках у границы с туманом ----
    # Создаёт эффект «облако нависает над доской».  Для каждой разведанной
    # клетки, соседней с туманом, рисуем мягкую радиальную тень, направленную
    # внутрь разведанной клетки.
    for gy in range(height):
        for gx in range(width):
            if not revealed[gy * width + gx]:
                continue

            x = gx * cs
            y = gy * cs

            for ddx, ddy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = gx + ddx, gy + ddy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                if revealed[ny * width + nx]:
                    continue

                # Центр тени — на границе клетки с туманом
                edge_x = x + cs * 0.5 + ddx * cs * 0.5
                edge_y = y + cs * 0.5 + ddy * cs * 0.5

                gr = cs * 0.85
                grad = QRadialGradient(QPointF(edge_x, edge_y), gr)
                grad.setColorAt(0.0, QColor(2, 5, 14, 140))
                grad.setColorAt(0.45, QColor(2, 5, 14, 70))
                grad.setColorAt(1.0, QColor(2, 5, 14, 0))
                p.setBrush(QBrush(grad))
                p.save()
                p.setClipRect(QRectF(x, y, cs, cs))
                p.drawEllipse(QPointF(edge_x, edge_y), gr, gr)
                p.restore()

    p.end()
    return px