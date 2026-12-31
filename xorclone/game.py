"""Game screen: playfield, sidebar HUD, on-screen controls and overlays."""

from __future__ import annotations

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
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import animations, config, level_messages, theme, tiles
from .audio import SoundEngine
from .board import BoardView
from .engine import (
    CHICKEN,
    DOLL,
    DOWN,
    FIREWORK,
    FISH,
    H_BOMB,
    ICON_TO_CHAR,
    LEFT,
    PETARDA,
    PLAYER0,
    PLAYER1,
    RIGHT,
    SPACE,
    STATUS_DEAD,
    STATUS_OUT_OF_MOVES,
    STATUS_PLAYING,
    STATUS_WON,
    UP,
    V_BOMB,
    W,
    H,
    GameState,
    grid_to_rows,
)
from .levelkit import gravity_support_problems
from .maps import LEVEL_COUNT, Level, show_all_levels
from .objects import object_name, object_short_name
from . import dialogs
from .overlay import Overlay
from .storage import SaveData

AMP = Qt.AlignmentFlag
NO_PEN = Qt.PenStyle.NoPen
ROUND_CAP = Qt.PenCapStyle.RoundCap

MOVE_MODE = config.MOVE_MODE
HOLD_DELAY_MS = config.HOLD_DELAY_MS
HOLD_REPEAT_MS = config.HOLD_REPEAT_MS

MINI_SHIELD_ACTIVE = "#ffffff"
MINI_SHIELD_INACTIVE = "#b8c0d0"

MINI_COLORS = {
    "g": "#3ee6ff",   # H-field: cyan (matches the H-field waves on the board)
    "w": "#7cff1a",   # V-field: neon lime (matches the V-field diamonds on the board)
    "m": "#ffd166",
    "s": "#6fb6ff",
    "c": "#ff9a62",
    "r": "#2fe0b0",   # swift (jade/emerald, distinct from the blue fish)
    "u": "#9b7bff",   # puffer-fish "Ёж" (violet)
    "b": "#ff9a4d",
    "p": "#c9a8ff",
    "h": "#ff6bcb",   # balloon ("Баллон")
    "q": "#a6e85a",   # reactive ("Реактив")
    "e": "#ff5c5c",   # petarda ("Петарда")
    "F": "#ff4fb8",   # firework ("Фейерверк"): bright magenta
    "d": "#ff7ad9",   # doll: pink
    "i": "#c3ccdf",   # stone idol
    "f": "#c89b6a",   # wattle fence
    "l": "#9fe8ff",   # glass fence
    "K": "#7df9ff",   # crystal
    "O": "#8b5cf6",   # obsidian: dark violet crystal
    "L": "#ffd166",   # lever
    "o": "#ffb347",   # pressure plate
    "n": "#ff8f6b",   # lever gate
    "N": "#7fd4ff",   # plate gate
    ">": "#3ee6ff",   # turnstiles
    "<": "#3ee6ff",
    "^": "#3ee6ff",
    "v": "#3ee6ff",
    "z": "#ff7a1a",   # black hole accretion glow
    "t": "#b18cff",
    "*": "#ffe08a",   # little sun: reveals the whole map
    "x": "#8f7bff",
    "G": "#5dffa0",
    "T": "#3b82f6",   # classic teleport: blue
    "P": "#ffb347",   # configurable teleport: warm base colour
    "X": "#f4f7ff",   # surprise: black box with white X
    "A": MINI_SHIELD_INACTIVE,
    "B": MINI_SHIELD_INACTIVE,
}

MINI_GATE_OPEN = "#5dffa0"

def _c(color: str | QColor, alpha: float = 1.0) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c

def _card_path(w: float, h: float, radius: float = 16.0) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), radius, radius)
    return path

def _paint_card(p: QPainter, w: float, h: float, accent: str | None = None,
                accent_alpha: float = 0.35) -> None:
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = _card_path(w, h)
    grad = QLinearGradient(0.0, 0.0, 0.0, h)
    grad.setColorAt(0.0, QColor("#141e38"))
    grad.setColorAt(1.0, QColor("#0b1224"))
    p.setBrush(QBrush(grad))
    p.setPen(QPen(_c(accent, 0.55) if accent else QColor(35, 49, 84, 230), 1.1))
    p.drawPath(path)
    p.setPen(QPen(QColor(150, 180, 255, 30), 1.0))
    p.drawLine(QPointF(18.0, 1.6), QPointF(w - 18.0, 1.6))

def _small_caps(p: QPainter, rect: QRectF, text: str, color: str,
                align=AMP.AlignLeft | AMP.AlignVCenter, px: int = 11) -> None:
    f = theme.ui_font(px, QFont.Weight.Bold, 1.6)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(rect, align, text)

def _bar(p: QPainter, rect: QRectF, fraction: float, color_from: str,
         color_to: str, radius: float | None = None) -> None:
    fraction = max(0.0, min(1.0, fraction))
    r = radius if radius is not None else rect.height() / 2.0
    p.setPen(NO_PEN)
    p.setBrush(QColor("#182340"))
    p.drawRoundedRect(rect, r, r)
    if fraction <= 0.0:
        return
    fill_w = max(rect.height(), rect.width() * fraction)
    fr = QRectF(rect.x(), rect.y(), min(rect.width(), fill_w), rect.height())
    grad = QLinearGradient(fr.left(), 0.0, fr.right(), 0.0)
    grad.setColorAt(0.0, QColor(color_from))
    grad.setColorAt(1.0, QColor(color_to))
    p.setBrush(QBrush(grad))
    p.drawRoundedRect(fr, r, r)

# ---------------------------------------------------------------------------
def _minimap_color(ch: str, state: GameState) -> str:
    """Colour for one minimap glyph: active shield is white, reserve is grey."""
    if ch == "A":
        return MINI_SHIELD_ACTIVE if state.cur == 0 else MINI_SHIELD_INACTIVE
    if ch == "B":
        return MINI_SHIELD_ACTIVE if state.cur == 1 else MINI_SHIELD_INACTIVE
    return MINI_COLORS.get(ch, "#8592b3")

def paint_minimap(p: QPainter, rect: QRectF, state: GameState) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    clip = QPainterPath()
    clip.addRoundedRect(rect, 12.0, 12.0)
    p.setClipPath(clip)
    p.fillRect(rect, QColor("#070d1c"))

    cell = rect.width() / 32.0
    grid = state.grid
    sun = bool(getattr(state, "sun_found", False))
    revealed = [sun or bool(state.have_map & (1 << i)) for i in range(4)]
    for gy in range(32):
        for gx in range(32):
            qi = (0 if gx < 16 else 1) + (0 if gy < 16 else 2)
            if not revealed[qi]:
                continue
            ch = ICON_TO_CHAR[grid[gy * 32 + gx]]
            x = rect.x() + gx * cell
            y = rect.y() + gy * cell
            if ch in ("#", "!"):
                p.fillRect(QRectF(x, y, cell + 0.35, cell + 0.35), QColor("#2c427c"))
            elif ch == ".":
                continue
            else:
                if ch in ("n", "N") and state.gate_open_at(gx, gy):
                    col = MINI_GATE_OPEN
                else:
                    col = _minimap_color(ch, state)
                inset = cell * (0.0 if ch in ("A", "B") else 0.16)
                p.fillRect(QRectF(x + inset, y + inset, cell - 2 * inset, cell - 2 * inset),
                           QColor(col))

    p.setPen(QPen(_c("#9ab4ff", 0.13), 1.0))
    cx = rect.x() + rect.width() / 2.0
    cy = rect.y() + rect.height() / 2.0
    p.drawLine(QPointF(cx, rect.top()), QPointF(cx, rect.bottom()))
    p.drawLine(QPointF(rect.left(), cy), QPointF(rect.right(), cy))

    half_w = rect.width() / 2.0
    half_h = rect.height() / 2.0
    quad_rects = [
        QRectF(rect.left(), rect.top(), half_w, half_h),
        QRectF(cx, rect.top(), half_w, half_h),
        QRectF(rect.left(), cy, half_w, half_h),
        QRectF(cx, cy, half_w, half_h),
    ]
    for qi, qr in enumerate(quad_rects):
        if revealed[qi]:
            continue
        p.fillRect(qr, QColor(7, 12, 25, 240))
        p.save()
        p.setClipRect(qr)
        pen = QPen(_c("#3b5189", 0.35), 1.0)
        p.setPen(pen)
        step = 7.0
        d = qr.width() + qr.height()
        k = -qr.height()
        while k < d:
            p.drawLine(QPointF(qr.left() + k, qr.top()),
                       QPointF(qr.left() + k + qr.height(), qr.bottom()))
            k += step
        p.restore()
        p.setFont(theme.mono_font(max(13, int(rect.width() * 0.13)), QFont.Weight.Bold))
        p.setPen(_c("#5c70a3", 0.85))
        p.drawText(qr, AMP.AlignCenter, "?")
        p.setPen(QPen(_c("#32477a", 0.8), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(qr)
    p.restore()

    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(_c("#4965a8", 0.75), 1.2))
    p.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), 12.0, 12.0)

# ---------------------------------------------------------------------------
class ShieldCard(QWidget):
    swap_requested = Signal()

    HEADER = 26.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(116)
        self.setMouseTracking(True)
        self.state: GameState | None = None
        self._hover = -1

    def set_state(self, state: GameState | None) -> None:
        self.state = state
        self.update()

    def _zone(self, idx: int) -> QRectF:
        w, h = float(self.width()), float(self.height())
        gap = 8.0
        zw = (w - 16.0 - gap) / 2.0
        return QRectF(8.0 + idx * (zw + gap), self.HEADER, zw, h - self.HEADER - 8.0)

    def _zone_at(self, pos: QPointF) -> int:
        for idx in (0, 1):
            if self._zone(idx).contains(pos):
                return idx
        return -1

    def _swappable(self, idx: int) -> bool:
        st = self.state
        return bool(st is not None and st.status == STATUS_PLAYING and idx != st.cur
                    and st.alive[idx])

    def mouseMoveEvent(self, event):
        idx = self._zone_at(QPointF(event.position()))
        hover = idx if self._swappable(idx) else -1
        self.setCursor(Qt.CursorShape.PointingHandCursor if hover >= 0
                       else Qt.CursorShape.ArrowCursor)
        if hover != self._hover:
            self._hover = hover
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._zone_at(QPointF(event.position()))
            if self._swappable(idx):
                self.swap_requested.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        _paint_card(p, w, h)
        _small_caps(p, QRectF(16.0, 6.0, 150.0, 18.0), "ЩИТЫ", theme.MUTED)
        _small_caps(p, QRectF(w - 220.0, 6.0, 204.0, 18.0), "ПРОБЕЛ — СМЕНА",
                    theme.DIM, AMP.AlignRight | AMP.AlignVCenter, 10)
        st = self.state
        if st is None:
            p.end()
            return
        for idx in (0, 1):
            zr = self._zone(idx)
            alive = bool(st.alive[idx])
            active = st.cur == idx
            path = QPainterPath()
            path.addRoundedRect(zr, 12.0, 12.0)
            if active:
                p.setBrush(_c("#3ee6ff", 0.10))
                p.setPen(QPen(_c("#3ee6ff", 0.55), 1.2))
            elif self._hover == idx:
                p.setBrush(_c("#4d6fd0", 0.20))
                p.setPen(QPen(_c("#8fb4ff", 0.55), 1.2))
            elif alive:
                p.setBrush(QColor(10, 17, 34, 170))
                p.setPen(QPen(_c("#2b3d68", 0.9), 1.0))
            else:
                p.setBrush(_c("#ff5c7a", 0.06))
                p.setPen(QPen(_c("#ff5c7a", 0.22), 1.0))
            p.drawPath(path)

            size = min(48.0, zr.height() - 14.0)
            ix = zr.x() + 10.0
            iy = zr.center().y() - size / 2.0
            p.save()
            p.translate(ix + size / 2.0, iy + size / 2.0)
            p.scale(size / 24.0, size / 24.0)
            p.translate(-12.0, -12.0)
            if alive:
                tiles.draw_shield(p, idx, active=active, t=0.0)
            else:
                p.setOpacity(0.28)
                tiles.draw_shield(p, idx, active=False, t=0.0)
            p.restore()

            tx = ix + size + 9.0
            tw = zr.right() - tx - 6.0
            name_font = theme.ui_font(14, QFont.Weight.Bold)
            p.setFont(name_font)
            p.setPen(QColor(theme.TEXT if alive else theme.DIM))
            p.drawText(QRectF(tx, zr.y() + 12.0, tw, 20.0),
                       AMP.AlignLeft | AMP.AlignVCenter,
                       object_short_name("A" if idx == 0 else "B"))
            if not alive:
                status, scol = "уничтожен", theme.RED
            elif active:
                status, scol = "активен", theme.CYAN
            else:
                status, scol = ("в резерве", theme.MUTED)
            p.setFont(theme.ui_font(12, QFont.Weight.DemiBold))
            p.setPen(QColor(scol))
            p.drawText(QRectF(tx, zr.y() + 34.0, tw, 18.0),
                       AMP.AlignLeft | AMP.AlignVCenter, status)
        p.end()

class RadarCard(QWidget):
    minimap_clicked = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(164)
        self.state: GameState | None = None
        self._disp_masks = 0.0
        self._disp_goal = 0.0
        self._anim_from = (0.0, 0.0)
        self._anim_to = (0.0, 0.0)
        self._anim_start = 0.0
        self._anim_dur = 0.0
        self._initialized = False
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(config.BOARD_TICK_MS)
        self._anim_timer.timeout.connect(self._tick_counter_anim)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def displayed_counts(self) -> tuple[int, int]:
        """Numbers currently shown by the animated masks counter."""
        return int(round(self._disp_masks)), int(round(self._disp_goal))

    def set_state(self, state: GameState | None) -> None:
        prev = self.state
        self.state = state
        if state is None:
            self._anim_timer.stop()
            self._disp_masks = self._disp_goal = 0.0
            self._anim_to = (0.0, 0.0)
            self._initialized = False
            self.update()
            return
        target = (float(state.masks_collected), float(state.mask_goal))
        if prev is not state or not self._initialized:
            self._anim_timer.stop()
            self._disp_masks, self._disp_goal = target
            self._anim_from = target
            self._anim_to = target
            self._initialized = True
        elif (abs(target[0] - self._anim_to[0]) > 1e-6
              or abs(target[1] - self._anim_to[1]) > 1e-6):
            self._anim_from = (self._disp_masks, self._disp_goal)
            self._anim_to = target
            self._anim_start = time.monotonic()
            self._anim_dur = max(0.0, float(config.MASK_COUNTER_ANIM_SEC))
            if self._anim_dur <= 0.0:
                self._disp_masks, self._disp_goal = target
                self._anim_timer.stop()
            else:
                self._anim_timer.start()
        self.update()

    def _tick_counter_anim(self) -> None:
        k = 1.0 if self._anim_dur <= 0.0 else min(
            1.0, (time.monotonic() - self._anim_start) / self._anim_dur
        )
        e = 1.0 - (1.0 - max(0.0, k)) ** 2.0
        (f0, f1), (t0, t1) = self._anim_from, self._anim_to
        self._disp_masks = f0 + (t0 - f0) * e
        self._disp_goal = f1 + (t1 - f1) * e
        if k >= 1.0:
            self._disp_masks, self._disp_goal = self._anim_to
            self._anim_timer.stop()
        self.update()

    def _mini_rect(self) -> QRectF:
        mini = 128.0
        return QRectF(self.width() - 16.0 - mini, 16.0, mini, mini)

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self.state is not None):
            rect = self._mini_rect()
            pos = QPointF(event.position())
            if rect.contains(pos):
                gx = (pos.x() - rect.x()) / rect.width() * W
                gy = (pos.y() - rect.y()) / rect.height() * H
                self.minimap_clicked.emit(gx, gy)
                event.accept()
                return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        _paint_card(p, w, h)
        st = self.state
        if st is not None:
            mini_rect = self._mini_rect()
            mini = mini_rect.width()
            paint_minimap(p, mini_rect, st)
            left_x = 16.0
            left_w = w - 32.0 - mini - 14.0

            _small_caps(p, QRectF(left_x, 12.0, left_w, 16.0), "МАСКИ", theme.MUTED)
            col = st.masks_collected
            total = st.mask_goal
            disp_col, disp_total = self.displayed_counts()
            destroyed = st.masks_destroyed
            done = col >= total
            num_font = theme.mono_font(26, QFont.Weight.Bold)
            p.setFont(num_font)
            fm = p.fontMetrics()
            num = str(disp_col)
            num_w = fm.horizontalAdvance(num)
            base_y = 30.0
            p.setPen(QColor(theme.GREEN if done else theme.AMBER))
            p.drawText(QRectF(left_x, base_y, num_w + 4.0, 32.0),
                       AMP.AlignLeft | AMP.AlignVCenter, num)
            rest_font = theme.mono_font(16, QFont.Weight.DemiBold)
            p.setFont(rest_font)
            fm_rest = p.fontMetrics()
            total_text = f"/ {disp_total}"
            total_w = fm_rest.horizontalAdvance(total_text)
            x_after = left_x + num_w + 6.0
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x_after, base_y, total_w + 4.0, 32.0),
                       AMP.AlignLeft | AMP.AlignVCenter, total_text)
            if destroyed > 0:
                destroyed_text = f"−{destroyed}"
                destroyed_w = fm_rest.horizontalAdvance(destroyed_text)
                p.setPen(QColor(theme.RED))
                p.drawText(QRectF(x_after + total_w + 6.0, base_y, destroyed_w + 4.0, 32.0),
                           AMP.AlignLeft | AMP.AlignVCenter, destroyed_text)
            frac = (disp_col / disp_total) if disp_total else 0.0
            _bar(p, QRectF(left_x, 68.0, left_w, 7.0), frac,
                 theme.AMBER, theme.GREEN)

            _small_caps(p, QRectF(left_x, 88.0, left_w * 0.6, 16.0), "КАРТА", theme.MUTED)
            sun = bool(getattr(st, "sun_found", False))
            pieces = 4 if sun else bin(st.have_map).count("1")
            _small_caps(p, QRectF(left_x + left_w * 0.5, 88.0, left_w * 0.5, 16.0),
                        f"{pieces} / 4", theme.DIM, AMP.AlignRight | AMP.AlignVCenter, 10)
            pip_w, pip_h, gap = 22.0, 9.0, 5.0
            for i in range(4):
                pr = QRectF(left_x + i * (pip_w + gap), 112.0, pip_w, pip_h)
                has = sun or bool(st.have_map & (1 << i))
                if has:
                    p.setPen(NO_PEN)
                    p.setBrush(_c("#ffd166" if sun else "#b18cff", 0.35))
                    p.drawRoundedRect(pr.adjusted(-2.0, -2.0, 2.0, 2.0), 6.0, 6.0)
                    grad = QLinearGradient(pr.left(), 0.0, pr.right(), 0.0)
                    if sun:
                        grad.setColorAt(0.0, QColor("#fff3b0"))
                        grad.setColorAt(1.0, QColor("#ffd166"))
                    else:
                        grad.setColorAt(0.0, QColor("#c7b6ff"))
                        grad.setColorAt(1.0, QColor("#7a5cff"))
                    p.setBrush(QBrush(grad))
                    p.drawRoundedRect(pr, 4.5, 4.5)
                else:
                    p.setBrush(QColor(15, 23, 44, 200))
                    p.setPen(QPen(_c("#33466f", 0.9), 1.0))
                    p.drawRoundedRect(pr, 4.5, 4.5)
            p.setFont(theme.ui_font(11, QFont.Weight.Normal))
            p.setPen(QColor(theme.DIM))
            if sun:
                p.drawText(QRectF(left_x, 130.0, left_w + 16.0, 20.0),
                           AMP.AlignLeft | AMP.AlignVCenter,
                           f"{object_name('*')} сняло всю тьму.")
            else:
                p.drawText(QRectF(left_x, 130.0, left_w + 16.0, 20.0),
                           AMP.AlignLeft | AMP.AlignVCenter,
                           "Собирайте фрагменты,")
                p.drawText(QRectF(left_x, 143.0, left_w + 16.0, 16.0),
                           AMP.AlignLeft | AMP.AlignVCenter,
                           "чтобы открыть карту.")
        p.end()

class MovesCard(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(98)
        self.state: GameState | None = None

    def set_state(self, state: GameState | None) -> None:
        self.state = state
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        _paint_card(p, w, h)
        st = self.state
        if st is not None:
            remaining = max(0, st.moves_remaining)
            used = st.moves_used
            ratio = remaining / st.max_moves if st.max_moves else 0.0
            if ratio > 0.5:
                col = theme.CYAN
            elif ratio > 0.2:
                col = theme.AMBER
            else:
                col = theme.RED
            _small_caps(p, QRectF(16.0, 10.0, 200.0, 16.0), "ОСТАЛОСЬ ХОДОВ", theme.MUTED)
            _small_caps(p, QRectF(w - 180.0, 10.0, 164.0, 16.0), f"СЧЁТ: {used}",
                        theme.MUTED, AMP.AlignRight | AMP.AlignVCenter, 11)
            big = theme.mono_font(27, QFont.Weight.Bold)
            p.setFont(big)
            fm = p.fontMetrics()
            txt = str(remaining)
            tw = fm.horizontalAdvance(txt)
            p.setPen(QColor(col))
            p.drawText(QRectF(16.0, 28.0, tw + 6.0, 34.0),
                       AMP.AlignLeft | AMP.AlignVCenter, txt)
            p.setFont(theme.ui_font(12, QFont.Weight.DemiBold))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(16.0 + tw + 9.0, 28.0, 120.0, 34.0),
                       AMP.AlignLeft | AMP.AlignVCenter, f"из {st.max_moves}")
            used_frac = used / st.max_moves if st.max_moves else 0.0
            _bar(p, QRectF(16.0, 72.0, w - 32.0, 8.0), used_frac, "#1fa5c9", col)
        p.end()

# ---------------------------------------------------------------------------
class GamePage(QWidget):
    levels_requested = Signal()
    menu_requested = Signal()
    help_requested = Signal()
    editor_requested = Signal(object)

    KEY_DIRS = {
        Qt.Key.Key_Left: LEFT,
        Qt.Key.Key_A: LEFT,
        Qt.Key.Key_Right: RIGHT,
        Qt.Key.Key_D: RIGHT,
        Qt.Key.Key_Up: UP,
        Qt.Key.Key_W: UP,
        Qt.Key.Key_Down: DOWN,
        Qt.Key.Key_S: DOWN,
    }

    SLIDE_ICONS = (FISH, CHICKEN, H_BOMB, V_BOMB, DOLL, PETARDA, FIREWORK)

    def __init__(self, levels: list[Level], save: SaveData, audio: SoundEngine, parent=None):
        super().__init__(parent)
        self.levels = list(levels)
        self.custom = False
        self.from_editor = False
        self.editor_return = False
        self.save = save
        self.audio = audio
        self.state: GameState | None = None
        self.level: Level | None = None
        self._overlay_token = 0
        self._overlay_primary = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 14, 22, 18)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(12)
        self.btn_back = QPushButton("‹  Уровни")
        self.btn_back.setProperty("kind", "back")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_back.clicked.connect(self._go_levels)
        header.addWidget(self.btn_back)

        self.btn_editor = QPushButton("Вернуться в редактор")
        self.btn_editor.setProperty("kind", "ghost")
        self.btn_editor.setToolTip("Закончить игру и вернуться в редактор карт")
        self.btn_editor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_editor.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_editor.clicked.connect(self._go_editor)
        self.btn_editor.setVisible(False)
        header.addWidget(self.btn_editor)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.lbl_title = QLabel("Уровень")
        self.lbl_title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 21px; font-weight: 800; letter-spacing: 0.2px;"
        )
        self.lbl_sub = QLabel("")
        self.lbl_sub.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 12px; font-weight: 600; letter-spacing: 0.3px;"
        )
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_sub)
        header.addLayout(title_col)
        header.addStretch(1)

        self.lbl_save = QLabel("")
        self.lbl_save.setStyleSheet(
            f"color: {theme.CYAN}; "
            f"background: rgba(62,230,255,0.10); "
            f"border: 1px solid rgba(62,230,255,0.35); "
            f"border-radius: 11px; "
            f"padding: 0px 12px; "
            f"font-size: 11px; font-weight: 700; letter-spacing: 0.5px;"
        )
        self.lbl_save.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.lbl_save.setFixedHeight(36)
        self.lbl_save.setVisible(False)
        header.addWidget(self.lbl_save)

        self.btn_sound = QPushButton("")
        self.btn_sound.setProperty("kind", "ghost")
        self.btn_sound.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sound.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_sound.clicked.connect(self._toggle_sound)
        header.addWidget(self.btn_sound)

        self.btn_anim = QPushButton("")
        self.btn_anim.setProperty("kind", "ghost")
        self.btn_anim.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_anim.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_anim.setToolTip("Переключить анимацию (вкл / выкл)")
        self.btn_anim.clicked.connect(self._toggle_animations)
        header.addWidget(self.btn_anim)

        self.btn_settings = QPushButton("⚙")
        self.btn_settings.setProperty("kind", "ghost")
        self.btn_settings.setFixedWidth(50)
        self.btn_settings.setToolTip("Настройки")
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_settings.clicked.connect(self._show_settings)
        header.addWidget(self.btn_settings)

        self.btn_help = QPushButton("?")
        self.btn_help.setProperty("kind", "ghost")
        self.btn_help.setFixedWidth(42)
        self.btn_help.setToolTip("Как играть и управление")
        self.btn_help.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_help.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_help.clicked.connect(self._show_pause)
        header.addWidget(self.btn_help)
        for btn in (self.btn_back, self.btn_editor, self.btn_sound,
                    self.btn_anim, self.btn_settings, self.btn_help):
            btn.setFixedHeight(36)
        root.addLayout(header)

        content = QHBoxLayout()
        content.setSpacing(18)
        self.board = BoardView()
        self.board.slide_ended.connect(self._on_slide_ended)
        self.board.cells_swapped.connect(self._on_board_cells_swapped)
        self.board.set_animations_enabled(self.save.animations_enabled())
        content.addWidget(self.board, 1)

        sidebar = QWidget()
        sidebar.setFixedWidth(364)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(12)

        self.shield_card = ShieldCard()
        self.shield_card.swap_requested.connect(self._try_swap)
        self.radar_card = RadarCard()
        self.radar_card.minimap_clicked.connect(self._on_minimap_clicked)
        self.moves_card = MovesCard()
        side.addWidget(self.shield_card)
        side.addWidget(self.radar_card)
        side.addWidget(self.moves_card)
        side.addSpacing(2)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        dpad = QWidget()
        dpad.setFixedSize(190, 178)
        grid = QGridLayout(dpad)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.btn_up = self._make_button("▲", "pad", "Вверх (W / ↑)", 58, 54,
                                        lambda: self._try_move(UP))
        self.btn_left = self._make_button("◀", "pad", "Влево (A / ←)", 58, 54,
                                          lambda: self._try_move(LEFT))
        self.btn_swap = self._make_button("⇄", "pad-swap", "Сменить щит (Пробел)", 58, 54,
                                          self._try_swap)
        self.btn_right = self._make_button("▶", "pad", "Вправо (D / →)", 58, 54,
                                           lambda: self._try_move(RIGHT))
        self.btn_down = self._make_button("▼", "pad", "Вниз (S / ↓)", 58, 54,
                                          lambda: self._try_move(DOWN))
        grid.addWidget(self.btn_up, 0, 1)
        grid.addWidget(self.btn_left, 1, 0)
        grid.addWidget(self.btn_swap, 1, 1)
        grid.addWidget(self.btn_right, 1, 2)
        grid.addWidget(self.btn_down, 2, 1)
        controls.addWidget(dpad)

        right_col = QVBoxLayout()
        right_col.setSpacing(8)
        self.btn_undo = self._make_button("↶  Отменить", "ghost", "Отменить ход (Z)", None, 54,
                                          self.undo)
        self.btn_restart = self._make_button("⟲  Заново", "ghost", "Начать уровень заново (R)",
                                             None, 54, self.restart)
        self.btn_walls = self._make_button("Стены: призрак", "ghost",
                                           "Переключить вид стен (V)", None, 54,
                                           self.toggle_walls)
        self.btn_zoom = self._make_button("⛶  Зум: выкл", "ghost",
                                          "Приблизить карту — окно 8×8 или 16×16 вокруг активного щита (X)",
                                          None, 54, self.toggle_zoom)
        right_col.addWidget(self.btn_restart)
        right_col.addWidget(self.btn_undo)
        right_col.addWidget(self.btn_zoom)
        right_col.addWidget(self.btn_walls)
        self.btn_walls.setVisible(False)
        controls.addLayout(right_col)
        side.addLayout(controls)

        self.btn_drag = QPushButton("✥  Перетаскивание объектов")
        self.btn_drag.setCheckable(True)
        self.btn_drag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_drag.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_drag.setFixedHeight(36)
        self.btn_drag.setStyleSheet(
            "QPushButton { color: #9fe8ff; background: rgba(62,230,255,0.07); "
            "border: 1px solid rgba(62,230,255,0.35); border-radius: 10px; "
            "padding: 0px 10px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(62,230,255,0.16); }"
            "QPushButton:checked { color: #04121c; background: qlineargradient("
            "x1:0,y1:0,x2:1,y2:0, stop:0 #3ee6ff, stop:1 #7fb2ff); "
            "border: 1px solid #d6fbff; }"
        )
        self.btn_drag.setToolTip(
            "Включить/выключить быстрое перетаскивание объектов на игровом поле"
        )
        self.btn_drag.toggled.connect(self._set_drag_mode)
        self.btn_drag.setVisible(False)
        side.addWidget(self.btn_drag)

        self.btn_hide_fog = QPushButton("Скрыть вуаль тьмы")
        self.btn_hide_fog.setCheckable(True)
        self.btn_hide_fog.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_hide_fog.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_hide_fog.setFixedHeight(36)
        self.btn_hide_fog.setStyleSheet(
            "QPushButton { color: #9fe8ff; background: rgba(62,230,255,0.07); "
            "border: 1px solid rgba(62,230,255,0.35); border-radius: 10px; "
            "padding: 0px 10px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(62,230,255,0.16); }"
            "QPushButton:checked { color: #04121c; background: qlineargradient("
            "x1:0,y1:0,x2:1,y2:0, stop:0 #3ee6ff, stop:1 #7fb2ff); "
            "border: 1px solid #d6fbff; }"
        )
        self.btn_hide_fog.setToolTip(
            "Скрыть отображение вуали тьмы на поле (сам туман и его логика сохраняются)"
        )
        self.btn_hide_fog.toggled.connect(self._set_fog_hidden)
        self.btn_hide_fog.setVisible(False)
        side.addWidget(self.btn_hide_fog)

        self.btn_reset_from_editor = QPushButton("Сброс к изначальному состоянию")
        self.btn_reset_from_editor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset_from_editor.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_reset_from_editor.setFixedHeight(36)
        self.btn_reset_from_editor.setStyleSheet(
            "QPushButton { color: #ffd0d8; background: rgba(255,92,122,0.08); "
            "border: 1px solid rgba(255,92,122,0.38); border-radius: 10px; "
            "padding: 0px 10px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(255,92,122,0.18); }"
            "QPushButton:pressed { background: rgba(255,92,122,0.28); }"
        )
        self.btn_reset_from_editor.setToolTip(
            "Безусловно откатить все изменения перетаскиванием и вернуть "
            "исходное состояние карты из редактора"
        )
        self.btn_reset_from_editor.clicked.connect(self._reset_from_editor)
        self.btn_reset_from_editor.setVisible(False)
        side.addWidget(self.btn_reset_from_editor)

        hint = QLabel("Стрелки / WASD — ход\nПробел — смена щита\n\nF5 - быстрое сохранение\nF9 - загрузка быстрого сохранения")
        hint.setAlignment(AMP.AlignHCenter)
        hint.setStyleSheet(f"color: {theme.DIM}; font-size: 11px;")
        side.addWidget(hint)
        side.addStretch(1)

        content.addWidget(sidebar, 0)
        root.addLayout(content, 1)

        self.overlay = Overlay(self)
        self.overlay.setGeometry(self.rect())
        self._sync_sound_button()
        self._sync_animation_button()
        self._sync_wall_button()
        self._sync_zoom_button()

        self._held_keys: list[int] = []
        self._swallowed_key: int | None = None
        self._hold_dir: int | None = None
        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._begin_autorepeat)
        self._repeat_timer = QTimer(self)
        self._repeat_timer.timeout.connect(self._autorepeat_step)
        # When a shield steps onto an active object (door, teleport, pickup,
        # ...) with a configured message, the shield first enters the cell,
        # then the message is shown, and only after it finishes does the
        # object's logic run.
        self._pending_move: tuple | None = None
        self._pending_move_timer = QTimer(self)
        self._pending_move_timer.setSingleShot(True)
        self._pending_move_timer.timeout.connect(self._finish_pending_move)

        self._quicksave: tuple | None = None
        self.hard_levels: dict[int, Level] = {}
        self.hard = False
        self._unlock_notice = None
        self._unlock_notice_shown = False
        self._long_slides_pending = 0
        self._drag_mode = False
        self._hide_fog = False
        self._edited_level_numbers: set[int] = set()
        self._editor_orig_rows: dict[int, tuple[str, ...]] = {}
        self._editor_orig_levels: dict[int, Level] = {}

    def set_hard_levels(self, levels: dict[int, Level] | None) -> None:
        self.hard_levels = dict(levels or {})

    def set_levels(self, levels: list[Level], custom: bool = False,
                   from_editor: bool = False,
                   editor_return: bool | None = None) -> None:
        """Switch the playable set (built-in 15 levels or a custom map pack).

        ``from_editor`` is only set when the pack was launched from the editor:
        it adds the "Вернуться в редактор" button to the game header.
        ``editor_return`` controls the same button inside the pause/result/win
        overlay menus; when omitted it follows ``from_editor``.  Packs opened
        from the main menu keep the overlay button but hide the header one.
        """
        self._cancel_pending_move()
        self.levels = list(levels)
        self.custom = bool(custom)
        self.hard = False
        self.from_editor = bool(from_editor) and bool(custom)
        if editor_return is None:
            self.editor_return = self.from_editor
        else:
            self.editor_return = bool(editor_return) and bool(custom)
        self._drag_mode = False
        self._hide_fog = False
        self._edited_level_numbers.clear()
        self._editor_orig_rows = {}
        self._editor_orig_levels = {}
        if hasattr(self, "btn_drag"):
            self.btn_drag.blockSignals(True)
            self.btn_drag.setChecked(False)
            self.btn_drag.blockSignals(False)
        if hasattr(self, "btn_hide_fog"):
            self.btn_hide_fog.blockSignals(True)
            self.btn_hide_fog.setChecked(False)
            self.btn_hide_fog.blockSignals(False)
        if hasattr(self, "board"):
            self.board.set_drag_mode(False)
            self.board.set_fog_hidden(False)
        self._sync_editor_button()
        self._quicksave = None
        self.state = None
        self.level = None
        self._overlay_token += 1
        self._overlay_primary = None
        self.overlay.hide()
        self.lbl_save.setVisible(False)
        self.board.set_state(None, reset=True)
        self._refresh_drag_validation()

    def _sync_editor_button(self) -> None:
        self.btn_editor.setVisible(bool(self.from_editor))
        if hasattr(self, "btn_drag"):
            if not self.from_editor:
                if self.btn_drag.isChecked():
                    self.btn_drag.blockSignals(True)
                    self.btn_drag.setChecked(False)
                    self.btn_drag.blockSignals(False)
                if self._drag_mode:
                    self._drag_mode = False
                    self.board.set_drag_mode(False)
                if hasattr(self, "board"):
                    self.board.set_issue_cells([])
                self.btn_drag.setToolTip(
                    "Включить/выключить быстрое перетаскивание объектов на игровом поле"
                )
            self.btn_drag.setVisible(bool(self.from_editor))
        if hasattr(self, "btn_hide_fog"):
            if not self.from_editor:
                self._hide_fog = False
            self.btn_hide_fog.blockSignals(True)
            self.btn_hide_fog.setChecked(bool(self._hide_fog and self.from_editor))
            self.btn_hide_fog.blockSignals(False)
            self.btn_hide_fog.setVisible(bool(self.from_editor))
            if hasattr(self, "board"):
                self.board.set_fog_hidden(bool(self._hide_fog and self.from_editor))
        if hasattr(self, "btn_reset_from_editor"):
            self.btn_reset_from_editor.setVisible(bool(self.from_editor))

    def _reset_from_editor(self) -> None:
        """Unconditionally roll back all in-game drag edits to the original map."""
        if not self.from_editor:
            return
        for number in list(self._edited_level_numbers):
            original = self._editor_orig_levels.get(number)
            if original is not None and 1 <= number <= len(self.levels):
                self.levels[number - 1] = original
        self._edited_level_numbers.clear()
        self._quicksave = None
        self.lbl_save.setVisible(False)
        self.audio.play("click")
        if self.level is not None:
            self.start_level(self.level.number, hard=self.hard)
        else:
            self.board.refresh()
            self.update_hud()
            self.setFocus()

    def _set_fog_hidden(self, hidden: bool) -> None:
        self._hide_fog = bool(hidden) and self.from_editor
        if hasattr(self, "board"):
            self.board.set_fog_hidden(self._hide_fog)
        if self._hide_fog:
            self.audio.play("click")
        self.setFocus()

    def _drag_gravity_problems(self) -> list[tuple[int, int, str]]:
        st = self.state
        if st is None:
            return []
        return gravity_support_problems(grid_to_rows(st.grid))

    def _refresh_drag_validation(self) -> list[tuple[int, int, str]]:
        if not self.from_editor or self.state is None:
            problems: list[tuple[int, int, str]] = []
        else:
            problems = self._drag_gravity_problems()
        if hasattr(self, "board"):
            self.board.set_issue_cells([(x, y) for x, y, _msg in problems])
        if hasattr(self, "btn_drag"):
            if problems:
                first = problems[0][2]
                extra = (f" (и ещё {len(problems) - 1})"
                         if len(problems) > 1 else "")
                self.btn_drag.setToolTip(
                    "Нельзя выключить перетаскивание, пока опоры неверны: "
                    + first + extra
                )
            else:
                self.btn_drag.setToolTip(
                    "Включить/выключить быстрое перетаскивание объектов на игровом поле"
                )
        return problems

    def _set_drag_mode(self, enabled: bool) -> None:
        if not enabled and self._drag_mode and self.from_editor:
            problems = self._refresh_drag_validation()
            if problems:
                if hasattr(self, "btn_drag"):
                    self.btn_drag.blockSignals(True)
                    self.btn_drag.setChecked(True)
                    self.btn_drag.blockSignals(False)
                self.audio.play("blocked")
                self.setFocus()
                return
        self._drag_mode = bool(enabled) and self.from_editor
        if hasattr(self, "board"):
            self.board.set_drag_mode(self._drag_mode)
        if hasattr(self, "btn_drag"):
            self.btn_drag.blockSignals(True)
            self.btn_drag.setChecked(self._drag_mode)
            self.btn_drag.blockSignals(False)
        if self._drag_mode:
            self._cancel_pending_move(rollback=True)
            self._stop_autorepeat()
            self._held_keys.clear()
            self.audio.play("click")
        self._refresh_drag_validation()
        self.update_hud()
        self.setFocus()

    def _on_board_cells_swapped(self, sx: int, sy: int,
                                tx: int, ty: int) -> None:
        st = self.state
        lvl = self.level
        if (not self.from_editor or st is None or lvl is None
                or not self._drag_mode):
            return
        si = sy * W + sx
        ti = ty * W + tx
        src_icon = st.grid[si]
        dst_icon = st.grid[ti]
        if not st.swap_map_cells(sx, sy, tx, ty):
            return
        self._apply_drag_to_layout(sx, sy, tx, ty, src_icon, dst_icon,
                                   st.settings)
        self._edited_level_numbers.add(lvl.number)
        self._refresh_drag_validation()
        self.board.refresh()
        self.update_hud()
        self.setFocus()

    def _apply_drag_to_layout(self, sx: int, sy: int, tx: int, ty: int,
                              src_icon: int, dst_icon: int,
                              settings) -> None:
        lvl = self.level
        if lvl is None:
            return
        rows = [list(r) for r in lvl.rows]
        shield_chars = {"A", "B"}
        src_shield = ICON_TO_CHAR.get(src_icon) if src_icon in (PLAYER0, PLAYER1) else None
        dst_shield = ICON_TO_CHAR.get(dst_icon) if dst_icon in (PLAYER0, PLAYER1) else None
        if src_shield or dst_shield:
            involved = {ch for ch in (src_shield, dst_shield) if ch}
            for row in rows:
                for x, ch in enumerate(row):
                    if ch in involved:
                        row[x] = "."
            if src_shield and not dst_shield:
                if dst_icon != SPACE:
                    rows[sy][sx] = ICON_TO_CHAR.get(dst_icon, ".")
                rows[ty][tx] = src_shield
            elif dst_shield and not src_shield:
                if src_icon != SPACE:
                    rows[ty][tx] = ICON_TO_CHAR.get(src_icon, ".")
                rows[sy][sx] = dst_shield
            else:
                rows[sy][sx] = dst_shield or "."
                rows[ty][tx] = src_shield or "."
        else:
            rows[sy][sx], rows[ty][tx] = rows[ty][tx], rows[sy][sx]
        new_lvl = Level(lvl.number, lvl.title,
                        tuple("".join(r) for r in rows), settings,
                        lvl.version)
        self.level = new_lvl
        if 0 <= lvl.number - 1 < len(self.levels):
            self.levels[lvl.number - 1] = new_lvl

    @staticmethod
    def _find_char_pos(rows, ch: str) -> tuple[int, int] | None:
        for y, row in enumerate(rows):
            if isinstance(row, str):
                x = row.find(ch)
            else:
                try:
                    x = row.index(ch)
                except ValueError:
                    x = -1
            if x >= 0:
                return x, y
        return None

    def _rows_with_restored_shields(self, rows, original_rows) -> tuple[str, ...]:
        grid = [list(r) for r in rows]
        original_pos = {}
        for ch in ("A", "B"):
            pos = self._find_char_pos(original_rows, ch)
            if pos is not None:
                original_pos[ch] = pos
        current_pos = {}
        for y, row in enumerate(grid):
            for x, ch in enumerate(row):
                if ch in ("A", "B"):
                    current_pos[ch] = (x, y)
                    row[x] = "."
        for ch, (ox, oy) in original_pos.items():
            displaced = grid[oy][ox]
            if displaced != "." and ch in current_pos:
                cx, cy = current_pos[ch]
                grid[cy][cx] = displaced
            grid[oy][ox] = ch
        for ch, (cx, cy) in current_pos.items():
            if ch not in original_pos and grid[cy][cx] == ".":
                grid[cy][cx] = ch
        return tuple("".join(r) for r in grid)

    def _rows_with_live_shields(self, rows, state) -> tuple[str, ...]:
        grid = [list(r) for r in rows]
        for idx, ch in ((0, "A"), (1, "B")):
            pos = state.player_pos(idx)
            if pos is None:
                continue
            old = self._find_char_pos(grid, ch)
            if old == pos:
                continue
            lx, ly = pos
            target_char = grid[ly][lx]
            if old is not None:
                ox, oy = old
                grid[oy][ox] = target_char if target_char != "." else "."
            grid[ly][lx] = ch
        return tuple("".join(r) for r in grid)

    def _ask_editor_save_choice(self) -> str | None:
        return dialogs.ask_choice(
            self,
            "Вернуться в редактор?",
            "В карте изменено расположение объектов. Что сделать с изменениями?",
            [
                ("Вернуться без сохранения",
                 "discard", "ghost"),
                ("Вернуть Щиты на место и сохранить новое расположение объектов",
                 "restore_shields", "primary"),
                ("Сохранить новое расположение объектов",
                 "save", "secondary"),
            ],
            default_key="discard",
            accept_text="Вернуться в редактор",
        )

    def _build_editor_payload(self, choice: str) -> dict | None:
        changes = []
        current_number = self.level.number if self.level is not None else None
        for number in sorted(self._edited_level_numbers):
            if not (1 <= number <= len(self.levels)):
                continue
            lv = self.levels[number - 1]
            rows = lv.rows
            if choice == "restore_shields":
                original = self._editor_orig_rows.get(number, lv.rows)
                rows = self._rows_with_restored_shields(rows, original)
            elif choice == "save" and number == current_number and self.state is not None:
                rows = self._rows_with_live_shields(rows, self.state)
            changes.append({
                "level_number": number,
                "rows": tuple(rows),
                "settings": lv.settings,
            })
        return {"changes": changes} if changes else None

    def _go_editor(self) -> None:
        payload = None
        if self.from_editor and self._edited_level_numbers:
            choice = self._ask_editor_save_choice()
            if choice is None:
                self.setFocus()
                return
            if choice != "discard":
                payload = self._build_editor_payload(choice)
        self._cancel_pending_move(rollback=True)
        self._stop_autorepeat()
        self._overlay_token += 1
        self._overlay_primary = None
        self.overlay.hide()
        self.editor_requested.emit(payload)

    def _make_button(self, text: str, kind: str, tooltip: str, w: int | None,
                     h: int, handler) -> QPushButton:
        btn = QPushButton(text)
        btn.setProperty("kind", kind)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if w is not None:
            btn.setFixedSize(w, h)
        else:
            btn.setFixedHeight(h)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.clicked.connect(lambda _checked=False: handler())
        return btn

    def start_level(self, level_number: int, hard: bool = False) -> None:
        self._cancel_pending_move()
        self._stop_autorepeat()
        self._held_keys.clear()
        self._long_slides_pending = 0
        if self._unlock_notice is not None:
            try:
                self._unlock_notice.close()
            except RuntimeError:
                pass
            self._unlock_notice = None
        self._unlock_notice_shown = False
        if not self.levels:
            return
        level_number = max(1, min(len(self.levels), int(level_number)))
        if not self.custom and not hard and not self.save.is_unlocked(level_number):
            return
        hard = bool(hard and not self.custom
                    and self.hard_levels.get(level_number) is not None
                    and (self.save.all_base_completed or show_all_levels()))
        self.hard = hard
        if (self.from_editor and not hard
                and level_number not in self._editor_orig_levels):
            original = self.levels[level_number - 1]
            self._editor_orig_levels[level_number] = original
            self._editor_orig_rows[level_number] = tuple(original.rows)
        self.level = (self.hard_levels[level_number] if hard
                      else self.levels[level_number - 1])
        self.state = GameState(self.level.rows, settings=self.level.settings)
        self._overlay_token += 1
        self._overlay_primary = None
        self.overlay.hide()
        self.board.reset_fog()
        self.board.set_zoomed(False)
        self.board.set_state(self.state, reset=True)
        if self.custom:
            self.lbl_title.setText(f"Карта {level_number:02d}  ·  {self.level.title}")
        elif hard:
            self.lbl_title.setText(
                f"Уровень {level_number:02d}  ·  {self.level.title}  ·  ★ усложнённый"
            )
        else:
            self.lbl_title.setText(f"Уровень {level_number:02d}  ·  {self.level.title}")
        self._sync_header()
        self._sync_editor_button()
        if hasattr(self, "btn_drag"):
            self.btn_drag.blockSignals(True)
            self.btn_drag.setChecked(bool(self._drag_mode and self.from_editor))
            self.btn_drag.blockSignals(False)
        self.board.set_drag_mode(bool(self._drag_mode and self.from_editor))
        self._refresh_drag_validation()
        self._sync_sound_button()
        self._sync_animation_button()
        self._sync_wall_button()
        self._sync_zoom_button()
        self._apply_animation_settings()
        self.update_hud()
        self.setFocus()
        self._show_start_message_if_any()

    def _level_subtitle(self) -> str:
        lvl = self.level
        if lvl is None:
            return ""
        if self.custom:
            return f"КАРТА {lvl.number:02d}  ·  {lvl.title.upper()}"
        if self.hard:
            return f"УРОВЕНЬ {lvl.number:02d}  ·  {lvl.title.upper()}  ·  ★"
        return f"УРОВЕНЬ {lvl.number:02d}  ·  {lvl.title.upper()}"

    def _show_start_message_if_any(self) -> None:
        if self.level is None:
            return
        text = self.level.settings.start_message
        if not text:
            return
        self._overlay_primary = self._dismiss_overlay
        self.overlay.setGeometry(self.rect())
        self.overlay.present(
            "Перед стартом",
            self._level_subtitle(),
            level_messages.render_message_html(text),
            [("OK", "primary", self._dismiss_overlay)],
            mode="start",
            on_escape=self._dismiss_overlay,
        )

    def _sync_header(self) -> None:
        lvl = self.level
        if lvl is None:
            return
        if self.custom:
            limit = (self.state.max_moves if self.state is not None
                     else GameState.MAX_MOVES)
            self.lbl_sub.setText(
                f"Пользовательская карта  ·  карт в наборе: {len(self.levels)}"
                f"     ·     Лимит: {limit} ходов"
            )
            return
        if self.hard:
            done = self.save.is_hard_completed(lvl.number)
            best = self.save.best_hard_moves(lvl.number)
            variant = "★ Усложнённый вариант"
        else:
            done = self.save.is_completed(lvl.number)
            best = self.save.best_moves(lvl.number)
            variant = ""
        status = (f"✓ Пройден  ·  лучший результат: {best} ходов"
                  if done and best is not None else
                  ("✓ Пройден" if done else "Не пройден"))
        parts = [part for part in (variant, status) if part]
        limit = (self.state.max_moves if self.state is not None
                 else GameState.MAX_MOVES)
        self.lbl_sub.setText(
            f"{'  ·  '.join(parts)}     ·     Лимит: {limit} ходов"
        )

    def _tick_time(self) -> float:
        return time.monotonic()

    # ------------------------------------------------------------------
    # Animation policy (see xorclone.animations.ANIMATIONS)
    # ------------------------------------------------------------------
    def _animations_enabled(self) -> bool:
        return self.save.animations_enabled()

    def _animation_on(self, name: str) -> bool:
        return animations.enabled(name, self._animations_enabled())

    def _apply_animation_settings(self) -> None:
        self.board.set_animations_enabled(self._animations_enabled())

    def update_hud(self) -> None:
        st = self.state
        self.shield_card.set_state(st)
        self.radar_card.set_state(st)
        self.moves_card.set_state(st)
        playing = bool(st is not None and st.status == STATUS_PLAYING)
        blocked = bool(self._drag_mode and self.from_editor)
        self.btn_undo.setEnabled(bool(st is not None and st.can_undo and not blocked))
        self._sync_wall_button()
        self._sync_zoom_button()
        for b in (self.btn_up, self.btn_down, self.btn_left, self.btn_right, self.btn_swap):
            b.setEnabled(playing and not blocked)
        self._sync_header()

    def _sync_wall_button(self) -> None:
        ghost = bool(self.state is not None and not self.state.wall_vis)
        self.btn_walls.setText("Стены: призрак" if ghost else "Стены: твёрдые")
        self.btn_walls.setToolTip(
            "Стены показаны призрачным контуром — нажмите, чтобы сделать их твёрдыми (V)"
            if ghost else
            "Стены показаны как обычно — нажмите, чтобы включить призрачный режим (V)"
        )

    def _sync_sound_button(self) -> None:
        on = bool(self.save.settings.get("sound", True))
        self.btn_sound.setText("♪  Звук: вкл" if on else "♪  Звук: выкл")

    def _sync_animation_button(self) -> None:
        on = self.save.animations_enabled()
        self.btn_anim.setText("Анимация: вкл" if on else "Анимация: выкл")

    def _sync_zoom_button(self) -> None:
        cells = int(self.board.zoom_cells()) if self.board is not None else 0
        levels = BoardView.ZOOM_LEVELS
        if cells in levels:
            idx = levels.index(cells)
            nxt = levels[idx + 1] if idx + 1 < len(levels) else None
            self.btn_zoom.setText(f"⛶  Зум {cells}×{cells}")
            self.btn_zoom.setToolTip(
                f"Окно {cells}×{cells} — нажмите, чтобы переключить на {nxt}×{nxt} (X)"
                if nxt is not None else
                f"Окно {cells}×{cells} — нажмите, чтобы вернуть полный вид карты (X)"
            )
        else:
            self.btn_zoom.setText("⛶  Зум: выкл")
            self.btn_zoom.setToolTip(
                "Приблизить карту — окно 8×8 или 16×16 вокруг активного щита (X)"
            )

    def _sync_save_badge(self) -> None:
        qs = self._quicksave
        if qs is None:
            self.lbl_save.setVisible(False)
            return
        lvl_num = qs[0].number
        prefix = "КАРТА" if qs[1] else "УР."
        saved_state = qs[3]
        moves_left = max(0, int(saved_state.moves_remaining))
        self.lbl_save.setText(
            f"● СОХРАНЕНО · {prefix} {lvl_num:02d} · "
            f"ОСТАЛОСЬ ХОДОВ: {moves_left} · F9"
        )
        self.lbl_save.setToolTip(
            f"Сохранение F5: {prefix.lower()} {lvl_num:02d}, "
            f"осталось ходов: {moves_left}. Загрузить — F9"
        )
        self.lbl_save.setVisible(True)

    def _on_minimap_clicked(self, gx: float, gy: float) -> None:
        if self.board.zoomed():
            self.board.pan_to_map_cell(int(gx), int(gy))

    def _try_move(self, direction: int) -> bool:
        if self._drag_mode and self.from_editor:
            return False
        st = self.state
        if st is None or st.status != STATUS_PLAYING or self.overlay.isVisible():
            return False
        if self._pending_move is not None:
            return False
        staged = None
        if st.settings.messages:
            staged = st.begin_active_move(direction)
        if staged is not None:
            messages, post, pre = staged
            suppressed = frozenset((int(ev[1]), int(ev[2])) for ev in messages)
            self._pending_move = (direction, suppressed, post, pre)
            # The shield has already stepped onto the object's cell: repaint
            # the board first so the message appears on top of that view.
            self.board.refresh()
            self.update_hud()
            self._show_event_popups(messages)
            # Board popups have a minimum lifetime of 0.3 s; wait until the
            # message has fully finished before running the object's logic.
            popup_sec = max(0.3, float(config.POPUP_DURATION_SEC))
            delay_ms = max(1, int(round((popup_sec + 0.05) * 1000)))
            self._pending_move_timer.start(delay_ms)
            self.setFocus()
            return False
        return self._perform_move(direction)

    def _finish_pending_move(self) -> None:
        pending = self._pending_move
        self._pending_move = None
        if pending is None:
            return
        _direction, suppressed, post, _pre = pending
        st = self.state
        if st is None or self.overlay.isVisible():
            return
        st.adopt_move_result(post)
        events = list(st.events)
        slides = self.board.notify_events(events)
        self._play_action_sounds(events, slides, True)
        self._show_event_popups(events, suppressed)
        self.update_hud()
        self.setFocus()
        self._after_action()

    def _cancel_pending_move(self, *, rollback: bool = False) -> None:
        if hasattr(self, "_pending_move_timer"):
            self._pending_move_timer.stop()
        pending = self._pending_move
        self._pending_move = None
        if rollback and pending is not None and self.state is not None:
            _direction, _suppressed, _post, pre = pending
            self.state.adopt_move_result(pre)
            self.board.clear_popups()
            self.board.refresh()
            self.update_hud()

    def _perform_move(self, direction: int,
                      suppress_message_cells=frozenset()) -> bool:
        st = self.state
        if st is None or st.status != STATUS_PLAYING or self.overlay.isVisible():
            return False
        before = st.moves_used
        st.do_move(direction)
        events = list(st.events)
        moved = st.moves_used > before
        slides = self.board.notify_events(events)
        self._play_action_sounds(events, slides, moved)
        self._show_event_popups(events, suppress_message_cells)
        self.update_hud()
        self.setFocus()
        self._after_action()
        return moved and st.status == STATUS_PLAYING

    def _show_event_popups(self, events: list[tuple],
                           suppress_message_cells=frozenset()) -> None:
        """Show floating popups for Surprise activations and object messages."""
        st = self.state
        for ev in events:
            if not ev:
                continue
            kind = ev[0]
            if kind == "surprise":
                x, y = int(ev[1]), int(ev[2])
                count = ev[3] if len(ev) > 3 else None
                extra = int(ev[4]) if len(ev) > 4 and ev[4] else 0
                if count is not None:
                    total = st.mask_total if st is not None else 0
                    self.board.show_popup(
                        "Количество масок выросло!",
                        "Теперь нужно собрать:",
                        x, y, kind="surprise", big_number=str(total),
                    )
                if extra > 0:
                    self.board.show_popup(
                        "Дополнительные ходы!",
                        "Ходов добавлено:",
                        x, y, kind="surprise", big_number=f"+{extra}",
                    )
                elif extra < 0:
                    self.board.show_popup(
                        "Потеря запаса ходов!",
                        "Ходов отнято:",
                        x, y, kind="surprise", big_number=f"{extra}",
                    )
            elif kind == "message":
                _, x, y, text = ev
                if (int(x), int(y)) in suppress_message_cells:
                    continue
                if text:
                    self.board.show_popup(text, "", x, y, kind="message")

    def _play_action_sounds(self, events: list[tuple],
                            slides: list[dict], moved: bool) -> None:
        names = [e[0] for e in events]
        if "explode" in names:
            self.audio.play("explode")
            return
        if "death" in names:
            self.audio.play("death")
            return
        if "teleport" in names:
            self.audio.play("teleport")
            return
        if "toggle" in names or "lever" in names:
            self.audio.play("toggle")
            return
        for e in events:
            if e[0] == "collect":
                self.audio.play("map" if e[1] in ("map", "sun") else "collect")
                break

        if "field_destroyed" in names:
            self.audio.play("sizzle")
        if any(n in names for n in ("fence_destroyed", "glass_destroyed",
                                    "crystal_destroyed", "obsidian_destroyed",
                                    "spikes_destroy", "wall_cracked",
                                    "wall_broken")):
            self.audio.play("impact")

        if slides:
            self.audio.play("slide")
            slide_anim = self._animation_on("board_slide")
            for s in slides:
                dist = s.get("dist", 1)
                # Without slide animation there is no delayed slide_ended
                # signal, so resolve every impact sound immediately.
                if dist <= 1 or not slide_anim:
                    self.audio.play("impact")
                else:
                    self._long_slides_pending += 1

        if moved:
            self.audio.play("move")
        elif not slides:
            self.audio.play("blocked")

    def _on_slide_ended(self) -> None:
        st = self.state
        if st is None or st.status != STATUS_PLAYING:
            return
        if self._long_slides_pending > 0:
            self._long_slides_pending -= 1
            self.audio.play("impact")

    def _begin_autorepeat(self) -> None:
        if MOVE_MODE != "continuous":
            return
        d = self._hold_dir
        st = self.state
        if d is None or st is None or st.status != STATUS_PLAYING or self.overlay.isVisible():
            return
        if not self._try_move(d):
            self._stop_autorepeat()
            return
        self._repeat_timer.start(HOLD_REPEAT_MS)

    def _autorepeat_step(self) -> None:
        d = self._hold_dir
        if d is None or not self._try_move(d):
            self._stop_autorepeat()

    def _stop_autorepeat(self) -> None:
        self._hold_timer.stop()
        self._repeat_timer.stop()
        self._hold_dir = None

    def _try_swap(self) -> None:
        self._stop_autorepeat()
        if self._drag_mode and self.from_editor:
            return
        st = self.state
        if (st is None or st.status != STATUS_PLAYING
                or self.overlay.isVisible() or self._pending_move is not None):
            return
        before = st.moves_used
        done = st.swap()
        events = list(st.events)
        if done or st.status != STATUS_PLAYING:
            self.board.notify_events(events)
            if done:
                self.audio.play("swap")
            self.update_hud()
            self._after_action()
        else:
            self.audio.play("blocked")
            self.shake_hint()
        self.setFocus()

    def shake_hint(self) -> None:
        self.board.update()

    def _after_action(self) -> None:
        st = self.state
        if st is None:
            return
        if st.status == STATUS_WON:
            self.audio.play("win")
            self._handle_win()
        elif st.status == STATUS_DEAD:
            self.audio.play("fail")
            self.update_hud()
            self._show_result(
                "Оба щита уничтожены",
                "Щиты пали",
                "Последний щит задел взрыв или опасность. Можно отменить ход "
                "или начать уровень заново.",
                mode="dead",
            )
        elif st.status == STATUS_OUT_OF_MOVES:
            self.audio.play("fail")
            self.update_hud()
            self._show_result(
                "Ходы закончились",
                f"Лимит {st.max_moves} ходов исчерпан",
                "Отмените ход, чтобы попробовать более короткий путь, "
                "или начните уровень заново.",
                mode="out",
            )

    def _show_result(self, title: str, subtitle: str, body: str, mode: str) -> None:
        self._stop_autorepeat()
        self._long_slides_pending = 0
        can_undo = bool(self.state is not None and self.state.can_undo)
        buttons: list[tuple] = []
        if can_undo:
            primary = self.undo
            buttons.append(("↶  Отменить ход (Z)", "primary", primary))
            buttons.append(("⟲  Начать заново", "secondary", self.restart))
        else:
            primary = self.restart
            buttons.append(("⟲  Начать заново", "primary", primary))
        self._overlay_primary = primary
        if self.editor_return:
            buttons.append(("Вернуться в редактор", "ghost", self._go_editor))
        buttons.append(("К уровням", "ghost", self._go_levels))
        buttons.append(("В меню", "ghost", self._go_menu))
        self.overlay.present(title, subtitle, body, buttons, mode=mode, accent=theme.RED)

    def quick_save(self) -> None:
        st = self.state
        lvl = self.level
        if (st is None or lvl is None or st.status != STATUS_PLAYING
                or self._pending_move is not None):
            self.audio.play("blocked")
            return
        self._quicksave = (lvl, self.custom, self.hard, st.clone(),
                            self.from_editor, self.editor_return,
                            self.board.fog_snapshot())
        self.audio.play("click")
        self._sync_save_badge()

    def quick_load(self) -> None:
        self._cancel_pending_move()
        self._stop_autorepeat()
        self._held_keys.clear()
        self._long_slides_pending = 0
        if self._quicksave is None:
            self.audio.play("blocked")
            return
        (saved_level, saved_custom, saved_hard, saved_state, saved_from_editor,
         saved_editor_return, saved_fog) = self._quicksave
        if (self.level is not saved_level or self.custom != saved_custom
                or self.hard != bool(saved_hard)):
            if saved_level not in self.levels:
                self.levels = list(self.levels)
            self.level = saved_level
            self.custom = saved_custom
            self.hard = bool(saved_hard) and not self.custom
            idx = self.level.number
            if self.custom:
                self.lbl_title.setText(f"Карта {idx:02d}  ·  {saved_level.title}")
            elif self.hard:
                self.lbl_title.setText(
                    f"Уровень {idx:02d}  ·  {saved_level.title}  ·  ★ усложнённый"
                )
            else:
                self.lbl_title.setText(f"Уровень {idx:02d}  ·  {saved_level.title}")
            self._sync_header()
        self.from_editor = bool(saved_from_editor) and self.custom
        self.editor_return = bool(saved_editor_return) and self.custom
        self._sync_editor_button()
        self._overlay_token += 1
        self._overlay_primary = None
        self.overlay.hide()
        self.state = saved_state.clone()
        self.board.set_state(self.state, reset=True)
        self.board.restore_fog_snapshot(saved_fog)
        self.board.refresh()
        self._refresh_drag_validation()
        self.audio.play("click")
        self.update_hud()
        self._sync_save_badge()
        self.setFocus()

    def _handle_win(self) -> None:
        st = self.state
        lvl = self.level
        if st is None or lvl is None:
            return
        moves_used = st.moves_used
        if not self.custom:
            if self.hard:
                self.save.record_hard_completion(lvl.number, moves_used,
                                                 version=lvl.version)
            else:
                self.save.record_completion(lvl.number, moves_used,
                                            version=lvl.version)
        self._sync_header()
        self._overlay_token += 1
        token = self._overlay_token
        state_ref = st
        delay_ms = config.WIN_OVERLAY_DELAY_MS if self._animation_on("win_overlay_delay") else 0
        if self.board._effect_animation_on("burst"):
            # Always let the shield enter the exit door before the window.
            delay_ms = max(delay_ms,
                           int(self.board.EXIT_ENTRY_DUR * 1000) + 60)
        if delay_ms > 0:
            QTimer.singleShot(
                delay_ms,
                lambda: self._show_win_message_or_overlay(token, state_ref),
            )
        else:
            self._show_win_message_or_overlay(token, state_ref)

    def _show_win_message_or_overlay(self, token: int,
                                     state_ref: GameState) -> None:
        if (token != self._overlay_token or self.state is not state_ref
                or self.level is None):
            return
        text = self.level.settings.final_message
        if text:
            self._show_final_message(token, state_ref, text)
        else:
            self._show_win_overlay(token, state_ref)

    def _show_final_message(self, token: int, state_ref: GameState,
                            text: str) -> None:
        if (token != self._overlay_token or self.state is not state_ref
                or self.level is None):
            return

        def on_ok() -> None:
            self._confirm_final_message(token, state_ref)

        self._overlay_primary = on_ok
        self.overlay.setGeometry(self.rect())
        self.overlay.present(
            "Финал уровня",
            self._level_subtitle(),
            level_messages.render_message_html(text),
            [("OK", "primary", on_ok)],
            mode="final",
            on_escape=on_ok,
        )

    def _confirm_final_message(self, token: int,
                               state_ref: GameState) -> None:
        if (token != self._overlay_token or self.state is not state_ref
                or self.level is None):
            return
        self._overlay_primary = None
        self.overlay.hide()
        self._show_win_overlay(token, state_ref)

    def _next_custom_level(self, number: int) -> int | None:
        nxt = number + 1
        return nxt if nxt <= len(self.levels) else None

    def _next_level_number(self) -> int | None:
        if self.level is None:
            return None
        if self.custom:
            return self._next_custom_level(self.level.number)
        if self.hard:
            for n in sorted(self.hard_levels):
                if n > self.level.number:
                    return n
            return None
        return self.save.next_level(self.level.number)

    def _show_win_overlay(self, token: int, state_ref: GameState) -> None:
        if token != self._overlay_token or self.state is not state_ref or self.level is None:
            return
        self._stop_autorepeat()
        self._long_slides_pending = 0
        self._overlay_primary = None
        st = self.state
        lvl = self.level
        moves_used = st.moves_used
        next_level = self._next_level_number()
        all_done = (not self.custom) and self.save.completed_count >= LEVEL_COUNT

        if self.custom:
            title = "Карта пройдена!"
            subtitle = f"КАРТА {lvl.number:02d}  ·  {lvl.title.upper()}"
            lines = [
                f"<div style='color:{theme.TEXT}; font-size:16px; font-weight:700'>"
                f"Ходов сделано: {moves_used}</div>",
                f"<div style='margin-top:8px; color:{theme.MUTED}; font-size:13px'>"
                f"Пользовательская карта · прогресс встроенных уровней не меняется.</div>",
            ]
            next_label = "Следующая карта"
        elif self.hard:
            title = "Усложнённый уровень пройден!"
            subtitle = f"УРОВЕНЬ {lvl.number:02d}  ·  {lvl.title.upper()}  ·  ★"
            lines = [
                f"<div style='color:{theme.TEXT}; font-size:16px; font-weight:700'>"
                f"Ходов сделано: {moves_used} &nbsp;·&nbsp; Счёт: {moves_used}</div>",
                f"<div style='margin-top:8px; color:{theme.AMBER}; font-size:13px'>"
                f"★ Усложнённый вариант пройден — золотая галочка в списке уровней.</div>",
            ]
            if (self.hard_levels
                    and self.save.hard_completed_count >= len(self.hard_levels)):
                lines.append(
                    f"<div style='margin-top:10px; color:{theme.GREEN}; font-size:13px'>"
                    f"Все доступные усложнённые варианты пройдены!</div>"
                )
            next_label = "Следующий усложнённый"
        else:
            title = "Победа!" if (all_done and lvl.number == LEVEL_COUNT) else "Уровень пройден!"
            subtitle = f"УРОВЕНЬ {lvl.number:02d}  ·  {lvl.title.upper()}"
            lines = [
                f"<div style='color:{theme.TEXT}; font-size:16px; font-weight:700'>"
                f"Ходов сделано: {moves_used} &nbsp;·&nbsp; Счёт: {moves_used}</div>",
            ]
            next_label = "Следующий уровень"
        body = "".join(lines)

        buttons: list[tuple] = []
        if next_level is not None:
            primary_cb = lambda n=next_level: self.start_level(n, hard=self.hard)
            buttons.append((f"{next_label}  ·  {next_level:02d}  →", "primary",
                            primary_cb))
        else:
            primary_cb = self._go_levels
            buttons.append(("К уровням", "primary", primary_cb))
        self._overlay_primary = primary_cb
        buttons.append(("⟲  Пройти ещё раз", "secondary", self.restart))
        if self.editor_return:
            buttons.append(("Вернуться в редактор", "ghost", self._go_editor))
        if next_level is not None:
            buttons.append(("К уровням", "ghost", self._go_levels))
        buttons.append(("В меню", "ghost", self._go_menu))
        self.overlay.present(title, subtitle, body, buttons, mode="win",
                             accent=theme.GREEN,
                             on_escape=self._escape_from_win)
        if (not self.custom and not self.hard
                and all_done and lvl.number == LEVEL_COUNT
                and not self._unlock_notice_shown):
            self._unlock_notice_shown = True
            from . import dialogs
            self._unlock_notice = dialogs.show_info_async(
                self,
                "Открыты новые уровни!",
                f"Поздравляем! Все {LEVEL_COUNT} уровней пройдены.\n\n"
                "Открылись новые возможности: в списке уровней у карточек "
                "появились усложнённые варианты уровней — теперь можно "
                "выбрать обычный или усложнённый вариант. А в редакторе и "
                "справке стали доступны новые объекты.",
            )

    def _escape_from_win(self) -> None:
        if self._next_level_number() is None:
            if self.editor_return:
                self._go_editor()
            else:
                self._go_levels()
        else:
            self._dismiss_overlay()

    def undo(self) -> None:
        if self._drag_mode and self.from_editor:
            return
        if self._pending_move is not None:
            self._cancel_pending_move(rollback=True)
            self.setFocus()
            return
        self._stop_autorepeat()
        self._long_slides_pending = 0
        st = self.state
        if st is None or not st.can_undo:
            self.audio.play("blocked")
            return
        self._overlay_token += 1
        self._overlay_primary = None
        self.overlay.hide()
        st.undo()
        self.board.pop_fog_undo()
        self.board.clear_effects()
        self.board.refresh()
        self.audio.play("undo")
        self.update_hud()
        self.setFocus()

    def restart(self) -> None:
        if self.level is None:
            return
        self.audio.play("click")
        self.start_level(self.level.number, hard=self.hard)

    def toggle_walls(self) -> None:
        st = self.state
        if st is None or st.status != STATUS_PLAYING:
            return
        st.wall_vis = not st.wall_vis
        self.board.refresh()
        self.audio.play("toggle")
        self._sync_wall_button()
        self.setFocus()

    def toggle_zoom(self) -> None:
        self._stop_autorepeat()
        self.board.cycle_zoom()
        self._sync_zoom_button()
        self.board.update()
        self.setFocus()

    def _show_settings(self) -> None:
        from .settings import SettingsDialog
        self._cancel_pending_move(rollback=True)
        self._stop_autorepeat()
        dlg = SettingsDialog(self.save, self.audio, self)
        dlg.exec()
        self._apply_animation_settings()
        self.audio.set_enabled(bool(self.save.settings.get("sound", True)))
        self._sync_sound_button()
        self._sync_animation_button()
        self.setFocus()

    def _toggle_animations(self) -> None:
        enabled = not self.save.animations_enabled()
        self.save.set_animations(enabled)
        self._apply_animation_settings()
        self._sync_animation_button()
        self.audio.play("click")
        self.setFocus()

    def _toggle_sound(self) -> None:
        enabled = not bool(self.save.settings.get("sound", True))
        self.save.set_sound(enabled)
        self.audio.set_enabled(enabled)
        self._sync_sound_button()
        if enabled:
            self.audio.play("click")
        self.setFocus()

    def _show_pause(self) -> None:
        self._cancel_pending_move(rollback=True)
        self._stop_autorepeat()
        st = self.state
        lvl = self.level
        if st is None or lvl is None or st.status != STATUS_PLAYING:
            return
        self._overlay_primary = None
        body = (
            f"<div style='text-align:left; line-height:1.6'>"
            f"<b style='color:{theme.TEXT}'>Движение:</b> стрелки или W A S D<br>"
            f"<b style='color:{theme.TEXT}'>Сменить щит:</b> Пробел / Tab &nbsp;·&nbsp; "
            f"<b style='color:{theme.TEXT}'>Отменить ход:</b> Z / Backspace<br>"
            f"<b style='color:{theme.TEXT}'>Заново:</b> R &nbsp;·&nbsp; "
            f"<b style='color:{theme.TEXT}'>Зум 8×8 / 16×16:</b> X<br>"
            f"<b style='color:{theme.TEXT}'>Быстрое сохр./загр.:</b> F5 / F9<br>"
            f"<b style='color:{theme.TEXT}'>Цель:</b> собрать все маски и дойти до выхода."
            f"</div>"
        )
        buttons = [
            ("Продолжить", "primary", self._dismiss_overlay),
            ("⟲  Начать заново", "secondary", self.restart),
        ]
        if self.editor_return:
            buttons.append(("Вернуться в редактор", "ghost", self._go_editor))
        buttons.extend([
            ("Как играть", "ghost", self.help_requested.emit),
            ("К уровням", "ghost", self._go_levels),
            ("В меню", "ghost", self._go_menu),
        ])
        self.overlay.present("Пауза", f"УРОВЕНЬ {lvl.number:02d}  ·  {lvl.title.upper()}",
                             body, buttons, mode="pause", on_escape=self._dismiss_overlay)

    def _dismiss_overlay(self) -> None:
        self._overlay_primary = None
        self.overlay.hide()
        self.setFocus()

    def _escape(self) -> None:
        if not self.overlay.isVisible():
            st = self.state
            if st is not None and st.status == STATUS_WON:
                self._show_win_message_or_overlay(self._overlay_token, st)
            else:
                self._show_pause()
            return
        mode = self.overlay.mode
        if mode == "pause":
            self._dismiss_overlay()
        elif mode == "win":
            self._escape_from_win()
        elif self.overlay._on_escape is not None:
            self.overlay._on_escape()

    def _go_levels(self) -> None:
        self._cancel_pending_move(rollback=True)
        self._hide_for_navigation()
        self.levels_requested.emit()

    def _go_menu(self) -> None:
        self._cancel_pending_move(rollback=True)
        self._hide_for_navigation()
        self.menu_requested.emit()

    def _hide_for_navigation(self) -> None:
        self._stop_autorepeat()
        self._overlay_token += 1
        self._overlay_primary = None
        self.overlay.hide()

    def resizeEvent(self, event):
        self.overlay.setGeometry(self.rect())
        super().resizeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_animation_settings()
        self.setFocus()

    def focusOutEvent(self, event):
        self._stop_autorepeat()
        self._held_keys.clear()
        super().focusOutEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        g = QRadialGradient(QPointF(self.width() * 0.15, 0.0), self.width() * 0.6)
        g.setColorAt(0.0, QColor(62, 230, 255, 22))
        g.setColorAt(0.5, QColor(77, 155, 255, 8))
        g.setColorAt(1.0, QColor(7, 11, 22, 0))
        p.fillRect(self.rect(), QBrush(g))
        p.end()

    def keyPressEvent(self, event):
        if not self.isVisible():
            super().keyPressEvent(event)
            return
        key = event.key()
        if self._swallowed_key is not None:
            if key == self._swallowed_key:
                event.accept()
                return
            self._swallowed_key = None
        if self.board.zoomed() and self.board.manual_camera():
            # After navigating the zoom via minimap clicks, the first key only
            # returns the camera to the active shield and does nothing else
            # (including its auto-repeats until released).
            self.board.recenter_on_active()
            self._sync_zoom_button()
            self._swallowed_key = key
            event.accept()
            return
        if self.overlay.isVisible():
            if key == Qt.Key.Key_Escape:
                self._escape()
            elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                focused = QApplication.focusWidget()
                clicked = False
                if (isinstance(focused, QPushButton) and focused.isEnabled()
                        and self.overlay.isAncestorOf(focused)):
                    focused.click()
                    clicked = True
                if not clicked:
                    if self.overlay.mode == "pause":
                        self._dismiss_overlay()
                    elif self._overlay_primary is not None:
                        self._overlay_primary()
            event.accept()
            return
        st = self.state
        if key == Qt.Key.Key_Escape:
            self._escape()
            event.accept()
            return
        if self._drag_mode and self.from_editor:
            if key in self.KEY_DIRS or key in (
                    Qt.Key.Key_Space, Qt.Key.Key_Tab, Qt.Key.Key_Backtab,
                    Qt.Key.Key_Z, Qt.Key.Key_Backspace):
                event.accept()
                return
        if st is not None and st.status == STATUS_WON:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self._show_win_message_or_overlay(self._overlay_token, st)
            event.accept()
            return
        if st is None or st.status != STATUS_PLAYING:
            event.accept()
            return
        if event.isAutoRepeat():
            event.accept()
            return
        if key in self.KEY_DIRS:
            d = self.KEY_DIRS[key]
            was_holding = self._hold_timer.isActive() or self._repeat_timer.isActive()
            if key in self._held_keys:
                self._held_keys.remove(key)
            self._held_keys.append(key)
            self._hold_dir = d
            self._hold_timer.stop()
            self._repeat_timer.stop()
            moved = self._try_move(d)
            if moved and MOVE_MODE == "continuous":
                if was_holding:
                    self._repeat_timer.start(HOLD_REPEAT_MS)
                else:
                    self._hold_timer.start(HOLD_DELAY_MS)
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self._try_swap()
        elif key in (Qt.Key.Key_Z, Qt.Key.Key_Backspace):
            self.undo()
        elif key == Qt.Key.Key_R:
            self.restart()
        elif key == Qt.Key.Key_X:
            self.toggle_zoom()
        elif key == Qt.Key.Key_F5:
            self.quick_save()
        elif key == Qt.Key.Key_F9:
            self.quick_load()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def keyReleaseEvent(self, event):
        if not self.isVisible():
            super().keyReleaseEvent(event)
            return
        if event.isAutoRepeat():
            event.accept()
            return
        key = event.key()
        if self._swallowed_key is not None and key == self._swallowed_key:
            self._swallowed_key = None
            event.accept()
            return
        if key in self.KEY_DIRS:
            if key not in self._held_keys:
                event.accept()
                return
            was_primary = (self._hold_dir == self.KEY_DIRS[key])
            self._held_keys.remove(key)
            if not was_primary:
                event.accept()
                return
            if self._held_keys:
                new_dir = self.KEY_DIRS[self._held_keys[-1]]
                self._hold_dir = new_dir
                self._hold_timer.stop()
                self._repeat_timer.stop()
                if MOVE_MODE == "continuous":
                    self._repeat_timer.start(HOLD_REPEAT_MS)
            else:
                self._stop_autorepeat()
            event.accept()
            return
        super().keyReleaseEvent(event)