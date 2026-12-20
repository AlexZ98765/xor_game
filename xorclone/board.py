"""The 32x32 playfield widget: cached board art + lightweight animations."""

from __future__ import annotations

import math
import random
import time
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from . import theme, tiles
from .engine import (
    CHICKEN,
    DOLL,
    EXIT,
    FISH,
    H_BOMB,
    H_FIELD,
    ICON_TO_CHAR,
    MASK,
    PLAYER0,
    PLAYER1,
    TELEPORT,
    V_BOMB,
    V_FIELD,
    GameState,
    W,
    H,
)
from .fog import FogOfWar, render_fog_main, render_fog_stars

AMP = Qt.AlignmentFlag
NO_PEN = Qt.PenStyle.NoPen

def _c(color: str | QColor, alpha: float = 1.0) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c

def _ease_out(k: float) -> float:
    k = max(0.0, min(1.0, k))
    return 1.0 - (1.0 - k) ** 2.4

def _blend(c1: str | QColor, c2: str | QColor, t: float) -> QColor:
    a = QColor(c1)
    b = QColor(c2)
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )

def _particles(seed: int, n: int, speed_lo: float, speed_hi: float,
               size_lo: float, size_hi: float, colors: list[str]):
    rng = random.Random(seed)
    return [(rng.uniform(0.0, math.tau), rng.uniform(speed_lo, speed_hi),
             rng.uniform(size_lo, size_hi), colors[rng.randrange(len(colors))]) for _ in range(n)]

class BoardView(QWidget):
    slide_ended = Signal()

    PAD = 8.0
    SLIDE_PER_CELL = 0.05
    SLIDE_MIN_DUR = 0.05

    ZOOM_CELLS = 8
    ZOOM_MARGIN = 1

    ANIM_CACHE_INTERVAL = 0.1  # 100мс = 10 FPS для анимированных объектов
    FOG_CACHE_INTERVAL = 9999.0

    def __init__(self, parent=None, settings_getter: Callable[[], dict] | None = None):
        super().__init__(parent)
        self.setMinimumSize(420, 420)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.state: GameState | None = None
        self._settings_getter = settings_getter or (lambda: {})

        # Кэш отдельных тайлов
        self._tile_cache: dict[tuple, QPixmap] = {}
        self._last_cache_settings = None

        # Два слоя
        self._floor_layer: QPixmap | None = None
        self._floor_layer_key = None
        self._tiles_layer: QPixmap | None = None
        self._tiles_layer_key = None
        self._base: QPixmap | None = None  # Для режима без кэша (оригинал)
        self._base_key = None

        self._fields: list[tuple[int, int, str]] = []
        self._teleports: list[tuple[int, int]] = []
        self._exits: list[tuple[int, int]] = []
        self._effects: list[dict] = []
        self._time = 0.0
        self._last_wall = time.monotonic()
        self._seed = 1
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._animating_cells: set[tuple[int, int]] = set()

        # Fog of war
        self._fog = FogOfWar()
        self._fog_main_pixmap: QPixmap | None = None
        self._fog_main_key = None
        self._fog_stars_pixmap: QPixmap | None = None
        self._fog_stars_key = None

        # Zoom
        self._zoomed = False
        self._cam_x = 0
        self._cam_y = 0

        # Anim cache
        self._anim_cache: QPixmap | None = None
        self._anim_cache_key = None

        # Shield cache
        self._shield_cache: QPixmap | None = None
        self._shield_cache_key = None

    # ------------------------------------------------------------------
    # Zoom controls (public)
    # ------------------------------------------------------------------
    def zoomed(self) -> bool:
        return self._zoomed

    def clear_tile_cache(self) -> None:
        self._tile_cache.clear()
        self._floor_layer = self._floor_layer_key = None
        self._tiles_layer = self._tiles_layer_key = None
        self._base = self._base_key = None
        self._last_cache_settings = None

    def set_zoomed(self, on: bool) -> None:
        on = bool(on)
        if on == self._zoomed:
            return
        self._zoomed = on
        self._invalidate()
        self._fog_main_pixmap = None
        self._fog_main_key = None
        self._fog_stars_pixmap = None
        self._fog_stars_key = None
        self._anim_cache = None
        self._anim_cache_key = None
        self._shield_cache = None
        self._shield_cache_key = None
        self._center_camera_on_active()
        self.update()

    def _center_camera_on_active(self) -> None:
        st = self.state
        if st is None or not self._zoomed:
            self._cam_x = 0
            self._cam_y = 0
            return
        pos = st.player_pos(st.cur)
        if pos is None:
            for p in (0, 1):
                if st.alive[p]:
                    pos = st.player_pos(p)
                    if pos is not None:
                        break
        if pos is None:
            self._cam_x = 0
            self._cam_y = 0
            return
        px, py = pos
        win = self.ZOOM_CELLS
        m = self.ZOOM_MARGIN
        cx = px - win // 2
        cy = py - win // 2
        cx = max(0, min(W - win, cx))
        cy = max(0, min(H - win, cy))
        if px - cx < m:
            cx = max(0, px - m)
        if px - cx > win - 1 - m:
            cx = min(W - win, px - (win - 1 - m))
        if py - cy < m:
            cy = max(0, py - m)
        if py - cy > win - 1 - m:
            cy = min(H - win, py - (win - 1 - m))
        cx = max(0, min(W - win, cx))
        cy = max(0, min(H - win, cy))
        self._cam_x = cx
        self._cam_y = cy

    def _update_camera(self) -> bool:
        if not self._zoomed:
            if self._cam_x or self._cam_y:
                self._cam_x = 0
                self._cam_y = 0
                return True
            return False
        old = (self._cam_x, self._cam_y)
        self._center_camera_on_active()
        return (self._cam_x, self._cam_y) != old

    def _in_view(self, gx: int, gy: int) -> bool:
        if not self._zoomed:
            return True
        return (self._cam_x <= gx < self._cam_x + self.ZOOM_CELLS
                and self._cam_y <= gy < self._cam_y + self.ZOOM_CELLS)

    def _cell_size(self, side: float) -> float:
        if self._zoomed:
            return side / self.ZOOM_CELLS
        return side / W

    # ------------------------------------------------------------------
    # State / lifecycle
    # ------------------------------------------------------------------
    def set_state(self, state: GameState | None, reset: bool = False) -> None:
        self.state = state
        if reset:
            self._effects.clear()
            self._animating_cells.clear()
        self._invalidate()
        self._reveal_fog_around_players()
        self._update_camera()
        self.update()

    def refresh(self) -> None:
        self._invalidate()
        self._reveal_fog_around_players()
        self._update_camera()
        self.update()

    def clear_effects(self) -> None:
        self._effects.clear()
        self._animating_cells.clear()
        self._invalidate()
        self._reveal_fog_around_players()
        self._update_camera()
        self.update()

    def reset_fog(self) -> None:
        self._fog.reset()
        self._fog_main_pixmap = None
        self._fog_main_key = None
        self._fog_stars_pixmap = None
        self._fog_stars_key = None
        self._anim_cache = None
        self._anim_cache_key = None
        self._shield_cache = None
        self._shield_cache_key = None
        self.update()

    def _invalidate(self) -> None:
        self.clear_tile_cache()
        self._anim_cache = None
        self._anim_cache_key = None
        self._shield_cache = None
        self._shield_cache_key = None
        self._scan_dynamic()

    def _reveal_fog_around_players(self) -> None:
        st = self.state
        if st is None:
            return
        changed = False
        for p in range(2):
            if st.alive[p]:
                pos = st.player_pos(p)
                if pos is not None:
                    if self._fog.reveal_around(pos[0], pos[1], 3):
                        changed = True
        if changed:
            self._fog_main_pixmap = None
            self._fog_main_key = None
            self._fog_stars_pixmap = None
            self._fog_stars_key = None

    def _scan_dynamic(self) -> None:
        self._fields = []
        self._teleports = []
        self._exits = []
        st = self.state
        if st is None:
            return
        grid = st.grid
        for idx, icon in enumerate(grid):
            if icon == H_FIELD:
                self._fields.append((idx % W, idx // W, "g"))
            elif icon == V_FIELD:
                self._fields.append((idx % W, idx // W, "w"))
            elif icon == TELEPORT:
                self._teleports.append((idx % W, idx // W))
            elif icon == EXIT:
                self._exits.append((idx % W, idx // W))

    def showEvent(self, event):
        self._last_wall = time.monotonic()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.1, now - self._last_wall)
        self._last_wall = now
        self._time += dt
        if self._effects:
            before = len(self._effects)
            slides_before = sum(1 for e in self._effects if e["kind"] == "slide")
            self._effects = [e for e in self._effects
                             if self._time - e["t0"] <= e["dur"]]
            if len(self._effects) != before:
                self._rebuild_animating_cells()
                self._invalidate()
                slides_after = sum(1 for e in self._effects if e["kind"] == "slide")
                for _ in range(slides_before - slides_after):
                    self.slide_ended.emit()
        self.update()

    def _rebuild_animating_cells(self) -> None:
        self._animating_cells.clear()
        for e in self._effects:
            if e["kind"] == "slide":
                self._animating_cells.add((e["fx"], e["fy"]))
                self._animating_cells.add((e["tx"], e["ty"]))

    # ------------------------------------------------------------------
    def notify_events(self, events: list[tuple],
                      moves_used: int | None = None) -> list[dict]:
        self._invalidate()
        t0 = self._time
        for ev in events:
            if not ev:
                continue
            kind = ev[0]
            self._seed += 1
            seed = self._seed * 7919
            if kind == "explode":
                _, bomb, bx, by, cells, _detdir = ev
                cell_xy = [(c[0], c[1]) for c in cells]
                if not cell_xy and 0 < bx < W and 0 < by < H:
                    cell_xy = [(bx, by)]
                has_mask = any(c[2] == MASK for c in cells)
                self._effects.append({
                    "kind": "explosion",
                    "t0": t0,
                    "dur": 0.60,
                    "cells": cell_xy,
                    "bx": bx,
                    "by": by,
                    "has_mask": has_mask,
                    "embers": _particles(seed, 16, 2.0, 6.2, 1.4, 3.4,
                                         ["#fff1b8", "#ffd166", "#ff9a4d", "#ff6b3d"]),
                })
            elif kind == "collect":
                _, what, x, y = ev
                if what == "mask":
                    color, label = "#ffd166", "+1"
                    pal = ["#fff4c2", "#ffd166", "#ffb347"]
                else:
                    color, label = "#a892ff", "MAP"
                    pal = ["#ffffff", "#d1c5ff", "#8f7bff", "#3ee6ff"]
                self._effects.append({
                    "kind": "burst", "t0": t0, "dur": 0.75, "x": x, "y": y,
                    "color": color, "label": label,
                    "particles": _particles(seed, 14, 0.7, 2.5, 1.3, 3.2, pal),
                })
            elif kind == "teleport":
                _, _icon, ox, oy, px, py = ev
                self._effects.append({"kind": "beam", "t0": t0, "dur": 0.5,
                                      "x": ox, "y": oy, "color": "#3ee6ff"})
                self._effects.append({"kind": "beam", "t0": t0 + 0.05, "dur": 0.55,
                                      "x": px, "y": py, "color": "#b18cff"})
                self._effects.append({
                    "kind": "burst", "t0": t0 + 0.05, "dur": 0.7, "x": px, "y": py,
                    "color": "#b18cff", "label": None,
                    "particles": _particles(seed, 16, 0.8, 2.8, 1.2, 3.0,
                                            ["#ffffff", "#d1c5ff", "#8f7bff", "#3ee6ff"]),
                })
            elif kind == "teleport_fail":
                _, _icon, x, y, _d = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.3,
                                      "x": x, "y": y, "color": "#ff5c7a",
                                      "max_cells": 0.75, "width": 0.11})
            elif kind == "death":
                _, _p, x, y = ev
                self._effects.append({
                    "kind": "burst", "t0": t0, "dur": 0.65, "x": x, "y": y,
                    "color": "#ff5c7a", "label": None,
                    "particles": _particles(seed, 16, 1.0, 3.4, 1.5, 3.6,
                                            ["#ffd6de", "#ff5c7a", "#ff8f6b"]),
                })
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.45,
                                      "x": x, "y": y, "color": "#ff5c7a",
                                      "max_cells": 1.9, "width": 0.14})
            elif kind == "mask_destroyed":
                _, x, y = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.3,
                                      "x": x, "y": y, "color": "#ff9a4d",
                                      "max_cells": 0.7, "width": 0.09})
            elif kind == "field_destroyed":
                _, x, y, icon = ev
                color = "#5dffa0" if icon == H_FIELD else "#3ee6ff"
                self._effects.append({
                    "kind": "burst", "t0": t0, "dur": 0.3, "x": x, "y": y,
                    "color": color, "label": None,
                    "scale": 0.4,
                    "particles": _particles(seed, 4, 0.4, 1.6, 0.7, 1.0,
                                            ["#ffffff", color]),
                })
            elif kind == "toggle":
                _, _vis, x, y = ev
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.45,
                                      "x": x, "y": y, "color": "#d1c5ff",
                                      "max_cells": 1.35, "width": 0.10})
            elif kind == "swap":
                if self.state is not None:
                    pos = self.state.player_pos(self.state.cur)
                    if pos is not None:
                        self._effects.append({"kind": "ring", "t0": t0, "dur": 0.35,
                                              "x": pos[0], "y": pos[1], "color": "#3ee6ff",
                                              "max_cells": 1.15, "width": 0.10})
            elif kind == "won":
                _, _p, _fx, _fy, tx, ty, _d = ev
                self._effects.append({"kind": "beam", "t0": t0, "dur": 0.9,
                                      "x": tx, "y": ty, "color": "#5dffa0"})
                self._effects.append({
                    "kind": "burst", "t0": t0, "dur": 1.0, "x": tx, "y": ty,
                    "color": "#5dffa0", "label": None,
                    "particles": _particles(seed, 26, 1.0, 4.2, 1.4, 3.6,
                                            ["#ffffff", "#b6ffd9", "#5dffa0", "#ffd166"]),
                })
                self._effects.append({"kind": "ring", "t0": t0, "dur": 0.75,
                                      "x": tx, "y": ty, "color": "#5dffa0",
                                      "max_cells": 2.6, "width": 0.14})

        slides: list[dict] = []
        prev: dict | None = None
        for ev in events:
            if not ev or ev[0] != "move":
                if prev is not None:
                    slides.append(prev)
                    prev = None
                continue
            _, icon, fx, fy, tx, ty = ev
            if icon not in (FISH, CHICKEN, H_BOMB, V_BOMB, DOLL):
                if prev is not None:
                    slides.append(prev)
                    prev = None
                continue
            if (prev is not None and prev["icon"] == icon
                    and prev["tx"] == fx and prev["ty"] == fy):
                prev["tx"] = tx
                prev["ty"] = ty
            else:
                if prev is not None:
                    slides.append(prev)
                prev = {"icon": icon, "fx": fx, "fy": fy, "tx": tx, "ty": ty}
        if prev is not None:
            slides.append(prev)
        for s in slides:
            dist = abs(s["tx"] - s["fx"]) + abs(s["ty"] - s["fy"])
            s["dist"] = dist
            dur = max(self.SLIDE_MIN_DUR, dist * self.SLIDE_PER_CELL)
            self._effects.append({
                "kind": "slide",
                "t0": t0,
                "dur": dur,
                **s,
            })
        if slides:
            self._rebuild_animating_cells()

        if len(self._effects) > 40:
            self._effects = self._effects[-40:]

        self._reveal_fog_around_players()
        self._update_camera()
        self.update()
        return slides

    def _effect_visible(self, eff: dict) -> bool:
        kind = eff["kind"]
        if kind == "explosion":
            if self._fog.is_revealed(eff.get("bx", -1), eff.get("by", -1)):
                return True
            for cell in eff.get("cells", ()):
                if self._fog.is_revealed(cell[0], cell[1]):
                    return True
            return False
        if kind == "slide":
            if self._fog.is_revealed(eff.get("fx", -1), eff.get("fy", -1)):
                return True
            if self._fog.is_revealed(eff.get("tx", -1), eff.get("ty", -1)):
                return True
            return False
        return self._fog.is_revealed(eff.get("x", -1), eff.get("y", -1))

    # ------------------------------------------------------------------
    def board_rect(self) -> QRectF:
        side = max(64.0, min(self.width(), self.height()) - 2.0 * self.PAD)
        x = (self.width() - side) / 2.0
        y = (self.height() - side) / 2.0
        return QRectF(x, y, side, side)

    def _rounded_path(self, rect: QRectF, radius: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        return path

    # ------------------------------------------------------------------
    # ЛОГИКА КЭШИРОВАНИЯ (БЫСТРАЯ + HiDPI КАЧЕСТВО)
    # ------------------------------------------------------------------
    def _get_cache_settings(self):
        settings = self._settings_getter()
        return bool(settings.get("cache_tiles", False)), str(settings.get("cache_quality", "high"))

    def _check_cache_invalidation(self):
        current = self._get_cache_settings()
        if current != self._last_cache_settings:
            self.clear_tile_cache()

    def _get_cached_tile(self, ch: str, cs: float, dpr: float, t: float, wall_vis: bool, exit_open: bool) -> QPixmap:
        """Возвращает кэшированный QPixmap для тайла с идеальным качеством HiDPI."""
        cache_enabled, quality = self._get_cache_settings()
        t_bucket = int(t / self.ANIM_CACHE_INTERVAL) if ch in ("g", "w", "T", "G") else 0
        key = (ch, round(cs, 2), round(dpr, 3), t_bucket, wall_vis, exit_open, quality)

        if key in self._tile_cache:
            return self._tile_cache[key]

        # Создаем pixmap физического размера для идеального качества на HiDPI
        px_size = int(round(cs * dpr))
        px = QPixmap(px_size, px_size)
        px.setDevicePixelRatio(dpr)  # Ключевой момент: Qt знает реальный размер
        px.fill(Qt.GlobalColor.transparent)

        p = QPainter(px)
        # Для высокого качества включаем сглаживание, для низкого - выключаем
        p.setRenderHint(QPainter.RenderHint.Antialiasing, quality == "high")
        # Рисуем в логических координатах 0, 0, cs, cs
        tiles.draw_tile(p, 0, 0, cs, ch, t=t, wall_vis=wall_vis, exit_open=exit_open)
        p.end()

        self._tile_cache[key] = px
        return px

    def _get_cached_floor(self, gx: int, gy: int, cs: float, dpr: float) -> QPixmap:
        """Возвращает кэшированный QPixmap для пола с идеальным качеством HiDPI."""
        cache_enabled, quality = self._get_cache_settings()
        key = ("floor", gx, gy, round(cs, 2), round(dpr, 3), quality)

        if key in self._tile_cache:
            return self._tile_cache[key]

        px_size = int(round(cs * dpr))
        px = QPixmap(px_size, px_size)
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)

        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, quality == "high")
        tiles.draw_floor_cell(p, 0, 0, cs, gx, gy)
        p.end()

        self._tile_cache[key] = px
        return px

    # ------------------------------------------------------------------
    def _render_base_original(self, side: float, dpr: float) -> QPixmap:
        """Оригинальный метод отрисовки (используется, если кэш выключен)"""
        st = self.state
        grid_bytes = bytes(st.grid) if st is not None else b""
        wall_vis = st.wall_vis if st is not None else True
        exit_open = bool(st is not None and st.masks_collected >= st.mask_total)
        anim = frozenset(self._animating_cells)
        cam = (self._cam_x, self._cam_y) if self._zoomed else (0, 0)
        key = (round(side, 2), round(dpr, 3), grid_bytes, wall_vis, exit_open, anim, cam)
        if self._base is not None and self._base_key == key:
            return self._base

        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = side * 0.024
        p.setClipPath(self._rounded_path(QRectF(0, 0, side, side), radius))

        bg = QLinearGradient(0, 0, side, side)
        bg.setColorAt(0.0, QColor("#091120"))
        bg.setColorAt(0.5, QColor("#070d1a"))
        bg.setColorAt(1.0, QColor("#050913"))
        p.fillRect(QRectF(0, 0, side, side), QBrush(bg))

        cs = self._cell_size(side)
        x0, y0 = (self._cam_x, self._cam_y) if self._zoomed else (0, 0)
        x1 = min(W, x0 + self.ZOOM_CELLS) if self._zoomed else W
        y1 = min(H, y0 + self.ZOOM_CELLS) if self._zoomed else H

        for gy in range(y0, y1):
            for gx in range(x0, x1):
                tx = (gx - x0) * cs
                ty = (gy - y0) * cs
                tiles.draw_floor_cell(p, tx, ty, cs, gx, gy)

        if st is not None:
            anim_lookup = self._animating_cells
            for gy in range(y0, y1):
                base = gy * W
                for gx in range(x0, x1):
                    if (gx, gy) in anim_lookup:
                        continue
                    ch = ICON_TO_CHAR[st.grid[base + gx]]
                    if ch in (".", "g", "w", "G", "T", "A", "B", "?"):
                        continue
                    tx = (gx - x0) * cs
                    ty = (gy - y0) * cs
                    tiles.draw_tile(p, tx, ty, cs, ch, t=0.0,
                                    wall_vis=wall_vis, exit_open=exit_open)
        p.end()
        self._base = px
        self._base_key = key
        return px

    def _render_floor_layer(self, side: float, dpr: float) -> QPixmap:
        """Рендерит только пол — кэшируется до изменения размера/зума."""
        self._check_cache_invalidation()
        cache_enabled, _ = self._get_cache_settings()
        cam = (self._cam_x, self._cam_y) if self._zoomed else (0, 0)
        key = (round(side, 2), round(dpr, 3), cam)
        if self._floor_layer is not None and self._floor_layer_key == key:
            return self._floor_layer

        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = side * 0.024
        p.setClipPath(self._rounded_path(QRectF(0, 0, side, side), radius))

        bg = QLinearGradient(0, 0, side, side)
        bg.setColorAt(0.0, QColor("#091120"))
        bg.setColorAt(0.5, QColor("#070d1a"))
        bg.setColorAt(1.0, QColor("#050913"))
        p.fillRect(QRectF(0, 0, side, side), QBrush(bg))

        cs = self._cell_size(side)
        if self._zoomed:
            x0, y0 = self._cam_x, self._cam_y
            x1 = min(W, x0 + self.ZOOM_CELLS)
            y1 = min(H, y0 + self.ZOOM_CELLS)
        else:
            x0, y0, x1, y1 = 0, 0, W, H

        for gy in range(y0, y1):
            for gx in range(x0, x1):
                tx = (gx - x0) * cs
                ty = (gy - y0) * cs
                if cache_enabled:
                    floor_tile = self._get_cached_floor(gx, gy, cs, dpr)
                    # QPointF гарантирует корректную отрисовку с учетом DevicePixelRatio
                    p.drawPixmap(QPointF(tx, ty), floor_tile)
                else:
                    tiles.draw_floor_cell(p, tx, ty, cs, gx, gy)

        p.end()
        self._floor_layer = px
        self._floor_layer_key = key
        return px

    def _render_tiles_layer(self, side: float, dpr: float) -> QPixmap:
        """Рендерит статичные тайлы — кэшируется до изменения карты."""
        self._check_cache_invalidation()
        cache_enabled, _ = self._get_cache_settings()
        st = self.state
        grid_bytes = bytes(st.grid) if st is not None else b""
        wall_vis = st.wall_vis if st is not None else True
        exit_open = bool(st is not None and st.masks_collected >= st.mask_total)
        cam = (self._cam_x, self._cam_y) if self._zoomed else (0, 0)

        # ВАЖНО: 'anim' НАМЕРЕННО ИСКЛЮЧЁН из ключа. Это предотвращает перерисовку 1024 клеток при анимации.
        key = (round(side, 2), round(dpr, 3), grid_bytes, wall_vis, exit_open, cam)
        if self._tiles_layer is not None and self._tiles_layer_key == key:
            return self._tiles_layer

        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = side * 0.024
        p.setClipPath(self._rounded_path(QRectF(0, 0, side, side), radius))

        cs = self._cell_size(side)
        if self._zoomed:
            x0, y0 = self._cam_x, self._cam_y
            x1 = min(W, x0 + self.ZOOM_CELLS)
            y1 = min(H, y0 + self.ZOOM_CELLS)
        else:
            x0, y0, x1, y1 = 0, 0, W, H

        if st is not None:
            grid = st.grid
            anim_lookup = self._animating_cells  # ЭТО УБИРАЕТ ДВОЕНИЕ!
            for gy in range(y0, y1):
                base = gy * W
                for gx in range(x0, x1):
                    if (gx, gy) in anim_lookup:
                        continue  # Пропускаем анимируемые клетки, они рисуются в эффектах
                    ch = ICON_TO_CHAR[grid[base + gx]]
                    if ch in (".", "g", "w", "G", "T", "A", "B", "?"):
                        continue
                    tx = (gx - x0) * cs
                    ty = (gy - y0) * cs
                    if cache_enabled:
                        tile = self._get_cached_tile(ch, cs, dpr, 0.0, wall_vis, exit_open)
                        p.drawPixmap(QPointF(tx, ty), tile)
                    else:
                        tiles.draw_tile(p, tx, ty, cs, ch, t=0.0,
                                        wall_vis=wall_vis, exit_open=exit_open)
        p.end()
        self._tiles_layer = px
        self._tiles_layer_key = key
        return px

    # ------------------------------------------------------------------
    def _render_fog(self, side: float, dpr: float) -> tuple[QPixmap | None, QPixmap | None]:
        revealed = self._fog.revealed_bytes()
        if all(revealed):
            return None, None

        if self._zoomed:
            cam_x, cam_y = self._cam_x, self._cam_y
            w, h = self.ZOOM_CELLS, self.ZOOM_CELLS

            slice_bytes = bytearray()
            for gy in range(cam_y, cam_y + h):
                start_idx = gy * W + cam_x
                slice_bytes.extend(revealed[start_idx : start_idx + w])
            slice_revealed = bytes(slice_bytes)

            main_key = (round(side, 2), round(dpr, 3), slice_revealed, "zoom")
            if self._fog_main_pixmap is None or self._fog_main_key != main_key:
                self._fog_main_pixmap = render_fog_main(side, dpr, slice_revealed, width=w, height=h)
                self._fog_main_key = main_key

            t_bucket = 0
            stars_key = (round(side, 2), round(dpr, 3), slice_revealed, t_bucket, "zoom")
            if self._fog_stars_pixmap is None or self._fog_stars_key != stars_key:
                self._fog_stars_pixmap = render_fog_stars(side, dpr, slice_revealed, t=self._time, width=w, height=h)
                self._fog_stars_key = stars_key
        else:
            main_key = (round(side, 2), round(dpr, 3), revealed)
            if self._fog_main_pixmap is None or self._fog_main_key != main_key:
                self._fog_main_pixmap = render_fog_main(side, dpr, revealed)
                self._fog_main_key = main_key
            t_bucket = 0
            stars_key = (round(side, 2), round(dpr, 3), revealed, t_bucket)
            if self._fog_stars_pixmap is None or self._fog_stars_key != stars_key:
                self._fog_stars_pixmap = render_fog_stars(side, dpr, revealed, t=self._time)
                self._fog_stars_key = stars_key

        return self._fog_main_pixmap, self._fog_stars_pixmap

    # ------------------------------------------------------------------
    def _render_anim_cache(self, side: float, dpr: float,
                           cs: float, cam_x: int, cam_y: int, t: float,
                           exit_open: bool) -> QPixmap:
        """Рендерит анимированные объекты (поля, телепорты, выходы) в pixmap."""
        self._check_cache_invalidation()
        cache_enabled, _ = self._get_cache_settings()
        t_bucket = int(t / self.ANIM_CACHE_INTERVAL)
        key = (round(side, 2), round(dpr, 3), t_bucket, cam_x, cam_y,
               self._zoomed, exit_open,
               tuple(self._fields), tuple(self._teleports), tuple(self._exits))
        if self._anim_cache is not None and self._anim_cache_key == key:
            return self._anim_cache

        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for gx, gy, ch in self._fields:
            if self._zoomed and not self._in_view(gx, gy):
                continue
            x = (gx - cam_x) * cs
            y = (gy - cam_y) * cs
            if cache_enabled:
                tile = self._get_cached_tile(ch, cs, dpr, t, True, exit_open)
                p.drawPixmap(QPointF(x, y), tile)
            else:
                tiles.draw_tile(p, x, y, cs, ch, t=t)
        for gx, gy in self._teleports:
            if self._zoomed and not self._in_view(gx, gy):
                continue
            x = (gx - cam_x) * cs
            y = (gy - cam_y) * cs
            if cache_enabled:
                tile = self._get_cached_tile("T", cs, dpr, t, True, exit_open)
                p.drawPixmap(QPointF(x, y), tile)
            else:
                tiles.draw_tile(p, x, y, cs, "T", t=t)
        for gx, gy in self._exits:
            if self._zoomed and not self._in_view(gx, gy):
                continue
            x = (gx - cam_x) * cs
            y = (gy - cam_y) * cs
            if cache_enabled:
                tile = self._get_cached_tile("G", cs, dpr, t, True, exit_open)
                p.drawPixmap(QPointF(x, y), tile)
            else:
                tiles.draw_tile(p, x, y, cs, "G", t=t, exit_open=exit_open)

        p.end()
        self._anim_cache = px
        self._anim_cache_key = key
        return px

    # ------------------------------------------------------------------
    def _render_shield_cache(self, side: float, dpr: float, cs: float,
                             cam_x: int, cam_y: int, t: float) -> QPixmap:
        st = self.state
        if st is None:
            return QPixmap()

        positions = [st.player_pos(0), st.player_pos(1)]
        active_pos = positions[st.cur] if st.cur in (0, 1) else None

        key = (round(side, 2), round(dpr, 3), cs, cam_x, cam_y,
               self._zoomed, positions[0], positions[1], st.cur,
               tuple(st.alive))

        if self._shield_cache is not None and self._shield_cache_key == key:
            return self._shield_cache

        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        for idx in (0, 1):
            pos = positions[idx]
            if pos is None or idx == st.cur:
                continue
            if self._zoomed and not self._in_view(*pos):
                continue
            x = (pos[0] - cam_x) * cs
            y = (pos[1] - cam_y) * cs
            p.save()
            p.translate(x + cs / 2.0, y + cs / 2.0)
            p.scale(cs / 24.0, cs / 24.0)
            p.translate(-12.0, -12.0)
            tiles.draw_shield(p, idx, active=False, t=t)
            p.restore()

        if active_pos is not None and (not self._zoomed or self._in_view(*active_pos)):
            x = (active_pos[0] - cam_x) * cs
            y = (active_pos[1] - cam_y) * cs
            p.save()
            p.translate(x + cs / 2.0, y + cs / 2.0)
            p.scale(cs / 24.0, cs / 24.0)
            p.translate(-12.0, -12.0)
            tiles.draw_shield(p, st.cur, active=True, t=t)
            p.restore()

        p.end()
        self._shield_cache = px
        self._shield_cache_key = key
        return px

    # ------------------------------------------------------------------
    # Painting
    # ------------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        st = self.state
        if st is None:
            p.end()
            return
        rect = self.board_rect()
        side = rect.width()
        dpr = self.devicePixelRatioF()
        bx, by = rect.x(), rect.y()
        t = self._time
        cs = self._cell_size(side)

        glow = QRadialGradient(rect.center(), side * 0.72)
        glow.setColorAt(0.0, QColor(62, 230, 255, 26))
        glow.setColorAt(0.62, QColor(77, 155, 255, 12))
        glow.setColorAt(1.0, QColor(7, 11, 22, 0))
        p.setPen(NO_PEN)
        p.setBrush(QBrush(glow))
        p.drawRoundedRect(rect.adjusted(-10, -10, 10, 10), 26, 26)

        cache_enabled, _ = self._get_cache_settings()
        board_path = self._rounded_path(rect, side * 0.024)
        p.save()
        p.setClipPath(board_path)

        if cache_enabled:
            p.drawPixmap(QPointF(bx, by), self._render_floor_layer(side, dpr))
            p.drawPixmap(QPointF(bx, by), self._render_tiles_layer(side, dpr))
        else:
            p.drawPixmap(QPointF(bx, by), self._render_base_original(side, dpr))

        exit_open = st.masks_collected >= st.mask_total
        cam_x = self._cam_x if self._zoomed else 0
        cam_y = self._cam_y if self._zoomed else 0

        # Анимированные объекты (поля, телепорты, выходы) должны рисоваться ВСЕГДА
        if cache_enabled:
            p.drawPixmap(QPointF(bx, by), self._render_anim_cache(side, dpr, cs, cam_x, cam_y, t, exit_open))
        else:
            for gx, gy, ch in self._fields:
                if self._zoomed and not self._in_view(gx, gy): continue
                x, y = bx + (gx - cam_x) * cs, by + (gy - cam_y) * cs
                tiles.draw_tile(p, x, y, cs, ch, t=t)
            for gx, gy in self._teleports:
                if self._zoomed and not self._in_view(gx, gy): continue
                x, y = bx + (gx - cam_x) * cs, by + (gy - cam_y) * cs
                tiles.draw_tile(p, x, y, cs, "T", t=t)
            for gx, gy in self._exits:
                if self._zoomed and not self._in_view(gx, gy): continue
                x, y = bx + (gx - cam_x) * cs, by + (gy - cam_y) * cs
                tiles.draw_tile(p, x, y, cs, "G", t=t, exit_open=exit_open)

        fog_main, fog_stars = self._render_fog(side, dpr)
        if fog_main is not None: p.drawPixmap(QPointF(bx, by), fog_main)
        if fog_stars is not None: p.drawPixmap(QPointF(bx, by), fog_stars)

        # Slide effects — ПЕРЕД щитами
        for eff in self._effects:
            if eff["kind"] != "slide": continue
            age = t - eff["t0"]
            if age < 0.0 or (k := age / eff["dur"]) > 1.25 or not self._effect_visible(eff): continue
            self._paint_effect(p, eff, min(1.0, k), bx, by, cs, cam_x, cam_y)

        # Щиты должны рисоваться ВСЕГДА
        if cache_enabled:
            p.drawPixmap(QPointF(bx, by), self._render_shield_cache(side, dpr, cs, cam_x, cam_y, t))
        else:
            positions = [st.player_pos(0), st.player_pos(1)]
            active_pos = positions[st.cur] if st.cur in (0, 1) else None
            for idx in (0, 1):
                pos = positions[idx]
                if pos is None or idx == st.cur: continue
                if self._zoomed and not self._in_view(*pos): continue
                x, y = bx + (pos[0] - cam_x) * cs, by + (pos[1] - cam_y) * cs
                p.save()
                p.translate(x + cs / 2.0, y + cs / 2.0)
                p.scale(cs / 24.0, cs / 24.0)
                p.translate(-12.0, -12.0)
                tiles.draw_shield(p, idx, active=False, t=t)
                p.restore()

            if active_pos is not None and (not self._zoomed or self._in_view(*active_pos)):
                x, y = bx + (active_pos[0] - cam_x) * cs, by + (active_pos[1] - cam_y) * cs
                p.save()
                p.translate(x + cs / 2.0, y + cs / 2.0)
                p.scale(cs / 24.0, cs / 24.0)
                p.translate(-12.0, -12.0)
                tiles.draw_shield(p, st.cur, active=True, t=t)
                p.restore()

        # Остальные эффекты — ПОСЛЕ щитов
        for eff in self._effects:
            if eff["kind"] == "slide": continue
            age = t - eff["t0"]
            if age < 0.0 or (k := age / eff["dur"]) > 1.25 or not self._effect_visible(eff): continue
            self._paint_effect(p, eff, min(1.0, k), bx, by, cs, cam_x, cam_y)
        p.restore()

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_c("#5c7cd0", 0.42), 1.4))
        p.drawRoundedRect(rect.adjusted(0.7, 0.7, -0.7, -0.7), side * 0.024, side * 0.024)
        p.setPen(QPen(_c("#3ee6ff", 0.16), 3.0))
        p.drawRoundedRect(rect.adjusted(-2.5, -2.5, 2.5, 2.5), side * 0.024 + 2, side * 0.024 + 2)
        p.end()

    def _paint_effect(self, p: QPainter, eff: dict, k: float,
                      bx: float, by: float, cs: float,
                      cam_x: int = 0, cam_y: int = 0) -> None:
        def sx(gx: float) -> float:
            return bx + (gx - cam_x) * cs

        def sy(gy: float) -> float:
            return by + (gy - cam_y) * cs

        kind = eff["kind"]
        fade = max(0.0, 1.0 - k)
        if kind == "ring":
            cx = sx(eff["x"] + 0.5)
            cy = sy(eff["y"] + 0.5)
            radius = cs * (0.25 + eff["max_cells"] * _ease_out(k))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(eff["color"], 0.85 * fade), max(1.4, cs * eff.get("width", 0.1)),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
            return

        if kind == "burst":
            scale = eff.get("scale", 1.0)
            cx = sx(eff["x"] + 0.5)
            cy = sy(eff["y"] + 0.5)
            radius = cs * (0.2 + 1.15 * _ease_out(k)) * scale
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(eff["color"], 0.75 * fade), max(1.2, cs * 0.085),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
            glow_r = cs * 1.3 * (0.4 + 0.6 * k) * scale
            gr = QRadialGradient(QPointF(cx, cy), glow_r)
            gr.setColorAt(0.0, _c(eff["color"], 0.30 * fade))
            gr.setColorAt(1.0, _c(eff["color"], 0.0))
            p.setPen(NO_PEN)
            p.setBrush(QBrush(gr))
            p.drawEllipse(QPointF(cx, cy), glow_r, glow_r)
            eo = _ease_out(k)
            for ang, speed, size, col in eff.get("particles", ()):
                dist = cs * speed * eo * scale
                px = cx + math.cos(ang) * dist
                py = cy + math.sin(ang) * dist + cs * 0.35 * k * k
                r = cs * 0.11 * size * (0.45 + 0.55 * fade)
                p.setPen(NO_PEN)
                p.setBrush(_c(col, 0.30 * fade))
                p.drawEllipse(QPointF(px, py), r * 2.1, r * 2.1)
                p.setBrush(_c(col, min(1.0, 0.95 * (0.35 + 0.65 * fade))))
                p.drawEllipse(QPointF(px, py), r, r)
            label = eff.get("label")
            if label:
                p.setFont(theme.ui_font(max(11, int(cs * 0.62)), QFont.Weight.Black))
                ly = cy - cs * 0.5 - cs * 0.95 * _ease_out(k) * (0.55 if label == "MAP" else 1.0)
                p.setPen(_c("#03101d", 0.65 * fade))
                p.drawText(QRectF(cx - cs * 2.0 + 1.0, ly - cs * 0.55 + 1.2, cs * 4.0, cs * 1.2),
                           AMP.AlignCenter, label)
                p.setPen(_c(eff["color"] if label != "+1" else "#ffe08a", fade))
                p.drawText(QRectF(cx - cs * 2.0, ly - cs * 0.55, cs * 4.0, cs * 1.2),
                           AMP.AlignCenter, label)
            return

        if kind == "beam":
            cx = sx(eff["x"] + 0.5)
            cy = sy(eff["y"] + 0.5)
            width = cs * 0.34 * (0.45 + 0.55 * fade)
            top = sy(eff["y"])
            gr = QLinearGradient(0.0, top, 0.0, top + cs)
            col = eff["color"]
            gr.setColorAt(0.0, _c(col, 0.0))
            gr.setColorAt(0.25, _c(col, 0.75 * fade))
            gr.setColorAt(0.5, _c("#ffffff", 0.95 * fade))
            gr.setColorAt(0.75, _c(col, 0.75 * fade))
            gr.setColorAt(1.0, _c(col, 0.0))
            p.save()
            p.setClipRect(QRectF(bx, by, cs * W, cs * H))
            p.setPen(NO_PEN)
            p.setBrush(QBrush(gr))
            p.drawRoundedRect(QRectF(cx - width / 2.0, top - cs * 0.15, width, cs * 1.3),
                              width / 2.0, width / 2.0)
            halo = QRadialGradient(QPointF(cx, cy), cs * 1.6)
            halo.setColorAt(0.0, _c(col, 0.45 * fade))
            halo.setColorAt(1.0, _c(col, 0.0))
            p.setBrush(QBrush(halo))
            p.drawEllipse(QPointF(cx, cy), cs * 1.6, cs * 1.6)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(col, 0.8 * fade), max(1.2, cs * 0.08)))
            rr = cs * (0.2 + 1.5 * _ease_out(k))
            p.drawEllipse(QPointF(cx, cy), rr, rr)
            p.restore()
            return

        if kind == "explosion":
            cells = eff["cells"]
            has_mask = eff.get("has_mask", False)
            bcx = sx(eff["bx"] + 0.5)
            bcy = sy(eff["by"] + 0.5)
            shock = cs * (0.5 + 3.0 * _ease_out(k))
            if has_mask:
                t_red = max(0.0, min(1.0, (k - 0.15) / 0.85))
                col_shock = _blend("#ffd166", "#ff2244", t_red)
                col_center = _blend("#fffbe8", "#ffe0e0", t_red)
                col_28 = _blend("#ffd166", "#ff3355", t_red)
                col_62 = _blend("#ff7a3d", "#cc0033", t_red)
                col_inner = _blend("#fff1c2", "#ff8899", t_red)
            else:
                col_shock = QColor("#ffd166")
                col_center = QColor("#fffbe8")
                col_28 = QColor("#ffd166")
                col_62 = QColor("#ff7a3d")
                col_inner = QColor("#fff1c2")

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(col_shock, 0.55 * fade * fade), max(1.2, cs * 0.10)))
            p.drawEllipse(QPointF(bcx, bcy), shock, shock)
            for gx, gy in cells:
                cx = sx(gx + 0.5)
                cy = sy(gy + 0.5)
                eo = _ease_out(k)
                rad = cs * (0.45 + 1.15 * eo)
                a = fade ** 0.8
                gr = QRadialGradient(QPointF(cx, cy), rad)
                gr.setColorAt(0.0, _c(col_center, 0.95 * a))
                gr.setColorAt(0.28, _c(col_28, 0.88 * a))
                gr.setColorAt(0.62, _c(col_62, 0.55 * a))
                gr.setColorAt(1.0, _c("#ff4d2e", 0.0))
                p.setPen(NO_PEN)
                p.setBrush(QBrush(gr))
                p.drawEllipse(QPointF(cx, cy), rad, rad)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_c(col_inner, 0.65 * a), max(1.0, cs * 0.075)))
                p.drawEllipse(QPointF(cx, cy), cs * (0.25 + 0.95 * eo), cs * (0.25 + 0.95 * eo))
            eo = _ease_out(k)
            for ang, speed, size, col in eff.get("embers", ()):
                dist = cs * speed * eo
                px = bcx + math.cos(ang) * dist
                py = bcy + math.sin(ang) * dist + cs * 0.6 * k * k
                r = cs * 0.085 * size * (0.4 + 0.6 * fade)
                p.setPen(NO_PEN)
                p.setBrush(_c(col, 0.35 * fade))
                p.drawEllipse(QPointF(px, py), r * 2.0, r * 2.0)
                p.setBrush(_c(col, 0.95 * fade))
                p.drawEllipse(QPointF(px, py), r, r)
            return

        if kind == "slide":
            eo = _ease_out(k)
            x = eff["fx"] + (eff["tx"] - eff["fx"]) * eo
            y = eff["fy"] + (eff["ty"] - eff["fy"]) * eo
            cx = sx(x)
            cy = sy(y)
            ch = ICON_TO_CHAR.get(eff["icon"], ".")
            tiles.draw_tile(p, cx, cy, cs, ch, t=self._time,
                            wall_vis=True, exit_open=False)
            return