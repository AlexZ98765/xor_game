"""The 32x32 playfield widget: cached board art + lightweight animations."""

from __future__ import annotations

import math
import random
import time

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
    out = []
    for _ in range(n):
        out.append((
            rng.uniform(0.0, math.tau),
            rng.uniform(speed_lo, speed_hi),
            rng.uniform(size_lo, size_hi),
            colors[rng.randrange(len(colors))],
        ))
    return out


class BoardView(QWidget):
    slide_ended = Signal()

    PAD = 8.0
    SLIDE_PER_CELL = 0.05
    SLIDE_MIN_DUR = 0.05

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 420)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.state: GameState | None = None
        self._base: QPixmap | None = None
        self._base_key = None
        self._floor: QPixmap | None = None
        self._floor_key = None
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
        # Fog of war — два независимых кэша (main + stars)
        self._fog = FogOfWar()
        self._fog_main_pixmap: QPixmap | None = None
        self._fog_main_key = None
        self._fog_stars_pixmap: QPixmap | None = None
        self._fog_stars_key = None

    # ------------------------------------------------------------------
    def set_state(self, state: GameState | None, reset: bool = False) -> None:
        self.state = state
        if reset:
            self._effects.clear()
            self._animating_cells.clear()
        self._invalidate()
        self._reveal_fog_around_players()
        self.update()

    def refresh(self) -> None:
        self._invalidate()
        self._reveal_fog_around_players()
        self.update()

    def clear_effects(self) -> None:
        self._effects.clear()
        self._animating_cells.clear()
        self._invalidate()
        self._reveal_fog_around_players()
        self.update()

    def reset_fog(self) -> None:
        self._fog.reset()
        self._fog_main_pixmap = None
        self._fog_main_key = None
        self._fog_stars_pixmap = None
        self._fog_stars_key = None
        self.update()

    def _invalidate(self) -> None:
        self._base = None
        self._base_key = None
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
                    if self._fog.reveal_around(pos[0], pos[1], 3):  # set radius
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

    def _render_floor(self, side: float, dpr: float) -> QPixmap:
        key = (round(side, 2), round(dpr, 3))
        if self._floor is not None and self._floor_key == key:
            return self._floor
        px = QPixmap(int(round(side * dpr)), int(round(side * dpr)))
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = side * 0.024
        path = self._rounded_path(QRectF(0, 0, side, side), radius)
        p.setClipPath(path)
        bg = QLinearGradient(0, 0, side, side)
        bg.setColorAt(0.0, QColor("#091120"))
        bg.setColorAt(0.5, QColor("#070d1a"))
        bg.setColorAt(1.0, QColor("#050913"))
        p.fillRect(QRectF(0, 0, side, side), QBrush(bg))
        cs = side / W
        for gy in range(H):
            for gx in range(W):
                tiles.draw_floor_cell(p, gx * cs, gy * cs, cs, gx, gy)
        p.end()
        self._floor = px
        self._floor_key = key
        return px

    def _render_base(self, side: float, dpr: float) -> QPixmap:
        st = self.state
        grid_bytes = bytes(st.grid) if st is not None else b""
        wall_vis = st.wall_vis if st is not None else True
        exit_open = bool(st is not None and st.masks_collected >= st.mask_total)
        anim = frozenset(self._animating_cells)
        key = (round(side, 2), round(dpr, 3), grid_bytes, wall_vis, exit_open, anim)
        if self._base is not None and self._base_key == key:
            return self._base
        floor = self._render_floor(side, dpr)
        px = QPixmap(floor.size())
        px.setDevicePixelRatio(dpr)
        px.fill(Qt.GlobalColor.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = side * 0.024
        p.setClipPath(self._rounded_path(QRectF(0, 0, side, side), radius))
        p.drawPixmap(0, 0, floor)
        if st is not None:
            cs = side / W
            grid = st.grid
            anim_lookup = self._animating_cells
            for gy in range(H):
                base = gy * W
                for gx in range(W):
                    if (gx, gy) in anim_lookup:
                        continue
                    ch = ICON_TO_CHAR[grid[base + gx]]
                    if ch in (".", "g", "w", "G", "T", "A", "B", "?"):
                        continue
                    tiles.draw_tile(p, gx * cs, gy * cs, cs, ch, t=0.0,
                                    wall_vis=wall_vis, exit_open=exit_open)
        p.end()
        self._base = px
        self._base_key = key
        return px

    def _render_fog(self, side: float, dpr: float) -> tuple[QPixmap | None, QPixmap | None]:
        """Вернуть (main, stars). main кэшируется по reveal, stars — по reveal + t_bucket."""
        revealed = self._fog.revealed_bytes()
        if all(revealed):
            return None, None
        # main
        main_key = (round(side, 2), round(dpr, 3), revealed)
        if self._fog_main_pixmap is None or self._fog_main_key != main_key:
            self._fog_main_pixmap = render_fog_main(side, dpr, revealed)
            self._fog_main_key = main_key
        # stars (0.25 s bucket — 4 Гц, плавно и дёшево)
        t_bucket = int(self._time * 4) / 4
        stars_key = (round(side, 2), round(dpr, 3), revealed, t_bucket)
        if self._fog_stars_pixmap is None or self._fog_stars_key != stars_key:
            self._fog_stars_pixmap = render_fog_stars(side, dpr, revealed, t=self._time)
            self._fog_stars_key = stars_key
        return self._fog_main_pixmap, self._fog_stars_pixmap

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
        cs = side / W
        dpr = self.devicePixelRatioF()
        bx, by = rect.x(), rect.y()
        t = self._time

        glow = QRadialGradient(rect.center(), side * 0.72)
        glow.setColorAt(0.0, QColor(62, 230, 255, 26))
        glow.setColorAt(0.62, QColor(77, 155, 255, 12))
        glow.setColorAt(1.0, QColor(7, 11, 22, 0))
        p.setPen(NO_PEN)
        p.setBrush(QBrush(glow))
        p.drawRoundedRect(rect.adjusted(-10, -10, 10, 10), 26, 26)

        base = self._render_base(side, dpr)
        board_path = self._rounded_path(rect, side * 0.024)
        p.save()
        p.setClipPath(board_path)
        p.drawPixmap(QPointF(bx, by), base)

        exit_open = st.masks_collected >= st.mask_total

        def cell_xy(gx: int, gy: int) -> tuple[float, float]:
            return bx + gx * cs, by + gy * cs

        # Animated terrain
        for gx, gy, ch in self._fields:
            x, y = cell_xy(gx, gy)
            tiles.draw_tile(p, x, y, cs, ch, t=t)
        for gx, gy in self._teleports:
            x, y = cell_xy(gx, gy)
            tiles.draw_tile(p, x, y, cs, "T", t=t)
        for gx, gy in self._exits:
            x, y = cell_xy(gx, gy)
            tiles.draw_tile(p, x, y, cs, "G", t=t, exit_open=exit_open)

        # Fog: main (clouds + shadows), then stars (twinkling).
        fog_main, fog_stars = self._render_fog(side, dpr)
        if fog_main is not None:
            p.drawPixmap(QPointF(bx, by), fog_main)
        if fog_stars is not None:
            p.drawPixmap(QPointF(bx, by), fog_stars)

        # Shields (over fog — они разведчики).
        positions = [st.player_pos(0), st.player_pos(1)]
        active_pos = positions[st.cur] if st.cur in (0, 1) else None
        for idx in (0, 1):
            pos = positions[idx]
            if pos is None or idx == st.cur:
                continue
            x, y = cell_xy(*pos)
            p.save()
            p.translate(x + cs / 2.0, y + cs / 2.0)
            p.scale(cs / 24.0, cs / 24.0)
            p.translate(-12.0, -12.0)
            tiles.draw_shield(p, idx, active=False, t=t)
            p.restore()
        if active_pos is not None:
            x, y = cell_xy(*active_pos)
            p.save()
            p.translate(x + cs / 2.0, y + cs / 2.0)
            p.scale(cs / 24.0, cs / 24.0)
            p.translate(-12.0, -12.0)
            tiles.draw_shield(p, st.cur, active=True, t=t)
            p.restore()

        # Effects — только видимые (якорь в разведанной клетке).
        for eff in self._effects:
            age = t - eff["t0"]
            if age < 0.0:
                continue
            k = age / eff["dur"]
            if k > 1.25:
                continue
            if not self._effect_visible(eff):
                continue
            self._paint_effect(p, eff, min(1.0, k), bx, by, cs)
        p.restore()

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_c("#5c7cd0", 0.42), 1.4))
        p.drawRoundedRect(rect.adjusted(0.7, 0.7, -0.7, -0.7), side * 0.024, side * 0.024)
        p.setPen(QPen(_c("#3ee6ff", 0.16), 3.0))
        p.drawRoundedRect(rect.adjusted(-2.5, -2.5, 2.5, 2.5), side * 0.024 + 2, side * 0.024 + 2)
        p.end()

    def _paint_effect(self, p: QPainter, eff: dict, k: float,
                      bx: float, by: float, cs: float) -> None:
        kind = eff["kind"]
        fade = max(0.0, 1.0 - k)
        if kind == "ring":
            cx = bx + (eff["x"] + 0.5) * cs
            cy = by + (eff["y"] + 0.5) * cs
            radius = cs * (0.25 + eff["max_cells"] * _ease_out(k))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(eff["color"], 0.85 * fade), max(1.4, cs * eff.get("width", 0.1)),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawEllipse(QPointF(cx, cy), radius, radius)
            return

        if kind == "burst":
            scale = eff.get("scale", 1.0)
            cx = bx + (eff["x"] + 0.5) * cs
            cy = by + (eff["y"] + 0.5) * cs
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
            cx = bx + (eff["x"] + 0.5) * cs
            cy = by + (eff["y"] + 0.5) * cs
            width = cs * 0.34 * (0.45 + 0.55 * fade)
            top = by + eff["y"] * cs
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
            bcx = bx + (eff["bx"] + 0.5) * cs
            bcy = by + (eff["by"] + 0.5) * cs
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
                cx = bx + (gx + 0.5) * cs
                cy = by + (gy + 0.5) * cs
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
            cx = bx + x * cs
            cy = by + y * cs
            ch = ICON_TO_CHAR.get(eff["icon"], ".")
            tiles.draw_tile(p, cx, cy, cs, ch, t=self._time,
                            wall_vis=True, exit_open=False)
            return