"""Main menu and level-select screen."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import animations, config, theme
from .audio import SoundEngine
from .maps import (
    LEVEL_COUNT,
    Level,
    next_available_level,
    show_all_levels,
)
from .storage import SaveData

AMP = Qt.AlignmentFlag
NO_PEN = Qt.PenStyle.NoPen

def _c(color: str | QColor, alpha: float = 1.0) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c

def _glow(p: QPainter, cx: float, cy: float, radius: float, color: str,
          alpha: float) -> None:
    g = QRadialGradient(QPointF(cx, cy), radius)
    g.setColorAt(0.0, _c(color, alpha))
    g.setColorAt(0.45, _c(color, alpha * 0.42))
    g.setColorAt(1.0, _c(color, 0.0))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(g))
    p.drawEllipse(QPointF(cx, cy), radius, radius)

def paint_backdrop(p: QPainter, w: float, h: float, t: float = 0.0) -> None:
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    grad = QLinearGradient(0.0, 0.0, 0.0, h)
    grad.setColorAt(0.0, QColor("#081023"))
    grad.setColorAt(0.5, QColor("#070c18"))
    grad.setColorAt(1.0, QColor("#04070f"))
    p.fillRect(QRectF(0.0, 0.0, w, h), QBrush(grad))

    sx = math.sin(t * 0.33) * 26.0
    sy = math.cos(t * 0.27) * 18.0
    _glow(p, w * 0.16 + sx, h * 0.22 + sy, w * 0.46, "#3ee6ff", 0.17)
    _glow(p, w * 0.86 - sx * 0.8, h * 0.32 - sy, w * 0.40, "#8f7bff", 0.16)
    _glow(p, w * 0.62 + sx * 0.5, h * 0.94 + sy * 0.4, w * 0.32, "#ff5fc8", 0.055)
    _glow(p, w * 0.08, h * 0.92, w * 0.26, "#4d9bff", 0.07)

    p.setPen(QPen(QColor(120, 155, 230, 11), 1.0))
    step = 54.0
    x = (w % step) / 2.0
    while x < w:
        p.drawLine(QPointF(x, 0.0), QPointF(x, h))
        x += step
    y = (h % step) / 2.0
    while y < h:
        p.drawLine(QPointF(0.0, y), QPointF(w, y))
        y += step

    edge = QRadialGradient(QPointF(w * 0.5, h * 0.45), max(w, h) * 0.72)
    edge.setColorAt(0.55, QColor(4, 7, 15, 0))
    edge.setColorAt(1.0, QColor(4, 7, 15, 170))
    p.setPen(NO_PEN)
    p.setBrush(QBrush(edge))
    p.drawRect(QRectF(0.0, 0.0, w, h))

class MenuPage(QWidget):
    play_requested = Signal()
    levels_requested = Signal()
    help_requested = Signal()
    editor_requested = Signal()
    open_requested = Signal()
    quit_requested = Signal()

    def __init__(self, save: SaveData, audio: SoundEngine, parent=None,
                 hard_levels=None):
        super().__init__(parent)
        self.save = save
        self.audio = audio
        self.hard_levels = dict(hard_levels or {})
        self._t0 = time.monotonic()
        self._time = 0.0
        self._last = self._t0
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 388, 0, 22)
        root.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        col = QVBoxLayout()
        col.setSpacing(11)

        self.btn_play = QPushButton("▶  Играть")
        self.btn_play.setProperty("kind", "primary")
        self.btn_play.setFixedHeight(58)
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.clicked.connect(self._on_play)
        col.addWidget(self.btn_play)

        self.btn_levels = QPushButton("Выбор уровня")
        self.btn_levels.setProperty("kind", "secondary")
        self.btn_levels.setFixedHeight(52)
        self.btn_levels.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_levels.clicked.connect(self._on_levels)
        col.addWidget(self.btn_levels)

        self.btn_help = QPushButton("Как играть")
        self.btn_help.setProperty("kind", "secondary")
        self.btn_help.setFixedHeight(52)
        self.btn_help.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_help.clicked.connect(self._on_help)
        col.addWidget(self.btn_help)

        tools = QHBoxLayout()
        tools.setSpacing(10)
        self.btn_editor = QPushButton("✎  Редактор карт")
        self.btn_editor.setProperty("kind", "ghost")
        self.btn_editor.setFixedHeight(42)
        self.btn_editor.setToolTip("Создавать и редактировать карты 32×32, сохранять наборы и играть их")
        self.btn_editor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_editor.clicked.connect(self._on_editor)
        tools.addWidget(self.btn_editor, 1)
        self.btn_open = QPushButton("Открыть")
        self.btn_open.setProperty("kind", "ghost")
        self.btn_open.setFixedHeight(42)
        self.btn_open.setToolTip(
            "Открыть сохранённый набор пользовательских карт "
            "(JSON, Python-модуль или текстовая карта) и играть его"
        )
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.clicked.connect(self._on_open)
        tools.addWidget(self.btn_open, 1)
        col.addLayout(tools)

        self.btn_settings = QPushButton("⚙  Настройки")
        self.btn_settings.setProperty("kind", "ghost")
        self.btn_settings.setFixedHeight(46)
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.clicked.connect(self._on_settings)
        col.addWidget(self.btn_settings)
        col.addSpacing(8)

        self.btn_quit = QPushButton("Выход")
        self.btn_quit.setProperty("kind", "ghost")
        self.btn_quit.setFixedHeight(46)
        self.btn_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quit.clicked.connect(self._on_quit)
        col.addWidget(self.btn_quit)

        self.lbl_progress = QLabel("")
        self.lbl_progress.setAlignment(AMP.AlignHCenter)
        self.lbl_progress.setStyleSheet(
            f"color: {theme.DIM}; font-size: 12px; font-weight: 600; letter-spacing: 0.4px;"
        )
        self.lbl_progress.setContentsMargins(0, 6, 0, 0)
        col.addWidget(self.lbl_progress)

        holder = QWidget()
        # Wide enough for the editor and "Открыть" buttons side by side
        # without squeezing their captions.
        holder.setFixedWidth(436)
        holder.setLayout(col)
        row.addWidget(holder)
        row.addStretch(1)
        root.addLayout(row)
        root.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(config.MENU_BACKDROP_TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._backdrop_anim_on = self._backdrop_animation_on()

    def _backdrop_animation_on(self) -> bool:
        return animations.enabled("menu_backdrop", self.save.animations_enabled())

    def _sync_backdrop_timer(self) -> None:
        """Start/stop the menu backdrop clock according to the animation policy."""
        self._backdrop_anim_on = self._backdrop_animation_on()
        if self._backdrop_anim_on and self.isVisible():
            if not self._timer.isActive():
                self._last = time.monotonic()
                self._timer.start()
        elif self._timer.isActive():
            self._timer.stop()

    def hard_row_visible(self) -> bool:
        """Whether the advanced (hard) progress row is unlocked."""
        return bool(self.hard_levels) and (
            self.save.all_base_completed or show_all_levels()
        )

    def refresh(self) -> None:
        done = self.save.completed_count
        if done:
            self.btn_play.setText("▶  Продолжить игру")
        else:
            self.btn_play.setText("▶  Играть")
        text = f"Пройдено {done} из {LEVEL_COUNT} уровней"
        if self.save.all_base_completed:
            text = f"Все {LEVEL_COUNT} уровней пройдены"
        self.lbl_progress.setText(text)
        self._sync_backdrop_timer()
        self.update()

    def _click(self, signal) -> None:
        self.audio.play("menu_click")
        signal.emit()

    def _on_play(self) -> None:
        self._click(self.play_requested)

    def _on_levels(self) -> None:
        self._click(self.levels_requested)

    def _on_help(self) -> None:
        self._click(self.help_requested)

    def _on_editor(self) -> None:
        self._click(self.editor_requested)

    def _on_open(self) -> None:
        self._click(self.open_requested)

    def _on_settings(self) -> None:
        from .settings import SettingsDialog
        self.audio.play("menu_click")
        dlg = SettingsDialog(self.save, self.audio, self)
        dlg.exec()
        self._sync_backdrop_timer()
        self.update()

    def _on_quit(self) -> None:
        self.audio.play("menu_click")
        self.quit_requested.emit()

    def showEvent(self, event):
        self.refresh()
        self._last = time.monotonic()
        self._sync_backdrop_timer()
        self.btn_play.setFocus()
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        if not self._backdrop_anim_on:
            self._timer.stop()
            return
        now = time.monotonic()
        self._time += min(0.1, now - self._last)
        self._last = now
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        w, h = float(self.width()), float(self.height())
        paint_backdrop(p, w, h, self._time if self._backdrop_anim_on else 0.0)

        p.setFont(theme.ui_font(12, QFont.Weight.Bold, 3.0))
        p.setPen(QColor(theme.SKY))
        p.drawText(QRectF(0.0, 54.0, w, 22.0), AMP.AlignHCenter | AMP.AlignVCenter,
                   "ЛЕГЕНДАРНАЯ ГОЛОВОЛОМКА · НОВОЕ ПРОЧТЕНИЕ")

        main_px = int(max(120, min(172, w * 0.125)))
        font = theme.ui_font(main_px, QFont.Weight.Black, 16.0)
        main_path = QPainterPath()
        main_path.addText(0.0, 0.0, font, "XOR")
        main_br = main_path.boundingRect()
        sup_font = theme.ui_font(max(42, int(main_px * 0.48)),
                                 QFont.Weight.Black, 4.0)
        sup_path = QPainterPath()
        sup_path.addText(0.0, 0.0, sup_font, "2")
        sup_br = sup_path.boundingRect()
        gap = max(2.0, main_px * 0.03)
        total_w = main_br.width() + gap + sup_br.width()
        start_x = (w - total_w) / 2.0
        top = 86.0
        main_path.translate(start_x - main_br.left(), top - main_br.top())
        sup_path.translate(start_x + main_br.width() + gap - sup_br.left(),
                           top - sup_br.top() + max(0.0, main_br.height() * 0.02))
        path = QPainterPath(main_path)
        path.addPath(sup_path)
        placed = path.boundingRect()

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_c("#3ee6ff", 0.10), 22.0, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.setPen(QPen(_c("#8f7bff", 0.10), 12.0, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)

        grad = QLinearGradient(placed.left(), 0.0, placed.right(), placed.bottom())
        grad.setColorAt(0.0, QColor("#7df3ff"))
        grad.setColorAt(0.35, QColor("#3ee6ff"))
        grad.setColorAt(0.68, QColor("#6f8cff"))
        grad.setColorAt(1.0, QColor("#b18cff"))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(_c("#e8fbff", 0.55), 1.4))
        p.drawPath(path)

        sub_y = placed.bottom() + 16.0
        p.setFont(theme.ui_font(13, QFont.Weight.Bold, 3.2))
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(0.0, sub_y, w, 22.0), AMP.AlignHCenter | AMP.AlignVCenter,
                   "СОБЕРИТЕ МАСКИ · НАЙДИТЕ ВЫХОД · ПРОЙДИТЕ ВСЕ УРОВНИ")
        p.setFont(theme.ui_font(12, QFont.Weight.Normal, 0.3))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0.0, sub_y + 24.0, w, 20.0), AMP.AlignHCenter | AMP.AlignVCenter,
                   "Современный ремейк культовой головоломки с ZX Spectrum")

        tile_h, gap = 33.0, 6.0
        count = max(1, LEVEL_COUNT)
        tile_w = min(29.0, max(10.0, (w - 80.0 - (count - 1) * gap) / count))
        total_w = count * tile_w + (count - 1) * gap
        x0 = (w - total_w) / 2.0
        ly = sub_y + 54.0
        number_font_px = 15 if count <= 15 else max(9, int(tile_w * 0.55))
        current_no = next_available_level(self.save.completed.keys())
        for i in range(count):
            level_no = i + 1
            completed = self.save.is_completed(level_no)
            current = (not completed and level_no == current_no)
            x = x0 + i * (tile_w + gap)
            r = QRectF(x, ly, tile_w, tile_h)
            if completed:
                p.setPen(QPen(_c(theme.GREEN, 0.65), 1.2))
                p.setBrush(_c(theme.GREEN, 0.10))
            elif current:
                p.setPen(QPen(_c(theme.CYAN, 0.95), 1.6))
                p.setBrush(_c(theme.CYAN, 0.12))
            else:
                p.setPen(QPen(_c(theme.BORDER, 0.9), 1.0))
                p.setBrush(_c("#0e1629", 0.85))
            p.drawRoundedRect(r, 7.0, 7.0)
            # Level number stays in the background; the current level number
            # is highlighted so it does not look inactive among locked ones.
            p.setFont(theme.mono_font(number_font_px, QFont.Weight.Bold))
            p.setPen(QColor(theme.CYAN) if current else QColor("#2f4068"))
            p.drawText(r, AMP.AlignCenter, str(level_no))
            if completed:
                p.setFont(theme.ui_font(14, QFont.Weight.Bold))
                p.setPen(QColor(theme.GREEN))
                p.drawText(r, AMP.AlignCenter, "✓")

        # Once the advanced set is open, show its own progress strip under the
        # base levels; missing hard variants are dim placeholders.
        show_hard = self.hard_row_visible()
        hard_ly = ly + tile_h + 5.0
        if show_hard:
            for i in range(count):
                level_no = i + 1
                x = x0 + i * (tile_w + gap)
                r = QRectF(x, hard_ly, tile_w, tile_h)
                has_hard = level_no in self.hard_levels
                hard_done = has_hard and self.save.is_hard_completed(level_no)
                if not has_hard:
                    p.setPen(QPen(_c(theme.BORDER, 0.50), 1.0))
                    p.setBrush(_c("#0a1020", 0.70))
                    p.drawRoundedRect(r, 7.0, 7.0)
                    p.setFont(theme.ui_font(11, QFont.Weight.Bold))
                    p.setPen(_c(theme.DIM, 0.55))
                    p.drawText(r, AMP.AlignCenter, "—")
                    continue
                if hard_done:
                    p.setPen(QPen(_c(theme.AMBER, 0.90), 1.3))
                    p.setBrush(_c(theme.AMBER, 0.15))
                else:
                    p.setPen(QPen(_c(theme.AMBER, 0.58), 1.1))
                    p.setBrush(_c(theme.AMBER, 0.065))
                p.drawRoundedRect(r, 7.0, 7.0)
                p.setFont(theme.mono_font(number_font_px, QFont.Weight.Bold))
                p.setPen(QColor("#7b6431") if hard_done else QColor(theme.AMBER))
                p.drawText(r, AMP.AlignCenter, str(level_no))
                if hard_done:
                    p.setFont(theme.ui_font(14, QFont.Weight.Bold))
                    p.setPen(QColor(theme.AMBER))
                    p.drawText(r, AMP.AlignCenter, "✓")

        p.setFont(theme.ui_font(11, QFont.Weight.Normal, 0.4))
        p.setPen(QColor(theme.DIM))
        hint = "Зелёная галочка — пройден; голубая рамка — текущий уровень"
        if show_hard:
            hint += " · золотая строка — усложнённые уровни"
        hint_y = (hard_ly + tile_h if show_hard else ly + tile_h) + 6.0
        p.drawText(QRectF(0.0, hint_y, w, 18.0),
                   AMP.AlignHCenter | AMP.AlignVCenter, hint)
        p.end()

class LevelCard(QWidget):
    clicked = Signal(int, bool)  # (level number, hard variant)

    def __init__(self, level: Level, parent=None):
        super().__init__(parent)
        self.level = level
        self.completed = False
        self.best_moves: int | None = None
        self.locked = False
        self.required: int | None = None
        self.custom = False
        # Optional hard (advanced) variant for this base level.
        self.hard_level: Level | None = None
        self.hard_exists = False
        self.hard_completed = False
        self.hard_best_moves: int | None = None
        self.hard_unlocked = False
        # Extra hard-variant cell is only shown after all 15 base levels
        # have been completed (no advance hints in the card before that).
        self.hard_visible = False
        self.current = False
        self._hover = False
        self._hover_zone: str | None = None
        self._pressed = False
        self._press_zone: str | None = None
        counts = level.counts()
        self._masks = counts.get("m", 0)
        self._pieces = counts.get("t", 0)
        self.setMinimumSize(206, 168)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def _badge_rects(self) -> tuple[QRectF, QRectF]:
        """Return (hard_badge, base_badge) rectangles in card coordinates."""
        base = QRectF(float(self.width()) - 22.0 - 40.0, 20.0, 40.0, 40.0)
        hard = QRectF(base.left() - 48.0, 20.0, 40.0, 40.0)
        return hard, base

    def _zone_at(self, pos: QPointF) -> str:
        if self.custom or not self.hard_visible:
            return "base"
        hard, _base = self._badge_rects()
        return "hard" if hard.contains(pos) else "base"

    def refresh(self, save: SaveData, custom: bool = False) -> None:
        n = self.level.number
        self.custom = bool(custom)
        if self.custom:
            # Custom maps are never locked and never written into the built-in
            # progress table (numbers would collide with the 15 original levels).
            self.completed = False
            self.best_moves = None
            self.locked = False
            self.required = None
            self.hard_exists = False
            self.hard_completed = False
            self.hard_best_moves = None
            self.hard_unlocked = False
            self.hard_visible = False
            self.current = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(f"Пользовательская карта {n:02d} · {self.level.title}")
            self.update()
            return
        # Sequential base progression: completed levels and the next one are
        # open, all remaining future levels are locked.  SHOW_ALL_LEVELS
        # force-opens everything including the hard variants.
        force_all = show_all_levels()
        self.completed = save.is_completed(n)
        self.best_moves = save.best_moves(n)
        self.locked = False if force_all else not save.is_unlocked(n)
        self.current = bool(not self.locked and not self.completed)
        self.required = (n - 1) if self.locked and n > 1 else None
        all_base_done = bool(save.all_base_completed) or force_all
        self.hard_visible = all_base_done
        self.hard_exists = self.hard_level is not None
        self.hard_unlocked = bool(self.hard_exists and all_base_done)
        self.hard_completed = bool(self.hard_unlocked
                                   and save.is_hard_completed(n))
        self.hard_best_moves = (save.best_hard_moves(n)
                                if self.hard_completed else None)
        lines = [f"Уровень {n:02d} · {self.level.title}"]
        if self.locked:
            lines.append(
                f"Откроется после прохождения уровня {self.required}"
                if self.required else "Уровень заблокирован"
            )
            self.setToolTip("\n".join(lines))
            self.setCursor(Qt.CursorShape.ForbiddenCursor)
            self.update()
            return
        lines.append(
            ("✓ Пройден" +
             (f" ({self.best_moves} ходов)" if self.best_moves else ""))
            if self.completed else "Не пройден"
        )
        if all_base_done:
            if not self.hard_exists:
                lines.append("Усложнённый вариант: отсутствует")
            elif self.hard_completed:
                lines.append(
                    "Усложнённый вариант: ✓ пройден" +
                    (f" ({self.hard_best_moves} ходов)"
                     if self.hard_best_moves else "")
                )
            else:
                lines.append("Усложнённый вариант: ★ не пройден")
        self.setToolTip("\n".join(lines))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._hover_zone = None
        self._pressed = False
        self._press_zone = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event):
        if self.custom:
            super().mouseMoveEvent(event)
            return
        if self.locked:
            self._hover_zone = None
            self.setCursor(Qt.CursorShape.ForbiddenCursor)
            self.update()
            super().mouseMoveEvent(event)
            return
        zone = self._zone_at(QPointF(event.position()))
        self._hover_zone = zone
        if zone == "hard":
            clickable = self.hard_visible and self.hard_exists
            self.setCursor(Qt.CursorShape.PointingHandCursor if clickable
                           else Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.locked:
            self._pressed = True
            self._press_zone = self._zone_at(QPointF(event.position()))
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            zone = self._zone_at(QPointF(event.position()))
            self._press_zone = None
            self.update()
            if self.locked or not self.rect().contains(event.position().toPoint()):
                return
            if zone == "hard":
                if self.hard_visible and self.hard_exists:
                    self.clicked.emit(self.level.number, True)
            else:
                self.clicked.emit(self.level.number, False)

    def _draw_padlock(self, p: QPainter, cx: float, cy: float, color: QColor) -> None:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(cx - 6.0, cy - 10.0, 12.0, 13.0), 0, 180 * 16)
        p.setPen(NO_PEN)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(cx - 8.5, cy - 2.0, 17.0, 13.0), 3.0, 3.0)
        p.setBrush(QColor("#0a1020"))
        p.drawEllipse(QPointF(cx, cy + 3.6), 1.8, 1.8)
        p.drawRoundedRect(QRectF(cx - 0.9, cy + 4.0, 1.8, 3.8), 0.8, 0.8)

    def _draw_holo_badge(self, p: QPainter, badge: QRectF, *,
                         color: QColor, fill: QColor, border_alpha: float,
                         fill_alpha: float, glyph: str | None = None,
                         glyph_font: QFont | None = None,
                         padlock: bool = False) -> None:
        bp = QPainterPath()
        bp.addRoundedRect(badge, 11.0, 11.0)
        p.setPen(QPen(_c(color, border_alpha), 1.2))
        p.setBrush(_c(fill, fill_alpha))
        p.drawPath(bp)
        if padlock:
            self._draw_padlock(p, badge.center().x(), badge.center().y() + 1.0,
                               _c(color, 0.85))
        elif glyph:
            if glyph_font is not None:
                p.setFont(glyph_font)
            p.setPen(color)
            p.drawText(badge, AMP.AlignCenter, glyph)

    def _number_color(self) -> QColor:
        if self.locked:
            return QColor(theme.DIM)
        if self.hard_completed:
            return QColor(theme.AMBER)
        if self.completed:
            return QColor(theme.GREEN)
        return QColor(theme.CYAN)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        r = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        path = QPainterPath()
        path.addRoundedRect(r, 20.0, 20.0)
        lvl = self.level
        n = lvl.number

        if not self.locked and self._hover:
            p.setPen(QPen(_c(theme.CYAN, 0.28), 6.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

        grad = QLinearGradient(0.0, 0.0, 0.0, h)
        if self.locked:
            grad.setColorAt(0.0, QColor("#0c1325"))
            grad.setColorAt(1.0, QColor("#090f1e"))
            border = QPen(_c(theme.BORDER, 0.55), 1.0)
        elif self._hover:
            grad.setColorAt(0.0, QColor("#1a2848"))
            grad.setColorAt(1.0, QColor("#0f1931"))
            border = QPen(_c(theme.CYAN, 0.75), 1.4)
        elif self.current:
            grad.setColorAt(0.0, QColor("#182b4d"))
            grad.setColorAt(1.0, QColor("#0e1a33"))
            border = QPen(_c(theme.CYAN, 0.6), 1.3)
        elif self.completed:
            grad.setColorAt(0.0, QColor("#15213b"))
            grad.setColorAt(1.0, QColor("#0d1529"))
            border = QPen(_c("#3c5a8f", 0.9), 1.1)
        else:
            grad.setColorAt(0.0, QColor("#131d36"))
            grad.setColorAt(1.0, QColor("#0c1325"))
            border = QPen(_c(theme.BORDER, 1.0), 1.0)
        p.setBrush(QBrush(grad))
        p.setPen(border)
        p.drawPath(path)
        if self._pressed and not self.locked:
            p.setPen(NO_PEN)
            p.setBrush(QColor(4, 8, 18, 70))
            p.drawPath(path)

        p.setPen(QPen(QColor(160, 190, 255, 28), 1.0))
        p.drawLine(QPointF(22.0, 2.2), QPointF(w - 22.0, 2.2))

        p.setOpacity(1.0 if not self.locked else 0.62)

        p.setFont(theme.ui_font(10, QFont.Weight.Bold, 1.8))
        p.setPen(QColor(theme.DIM))
        caption = "CUSTOM MAP" if self.custom else "LEVEL"
        p.drawText(QRectF(22.0, 16.0, 120.0, 16.0), AMP.AlignLeft | AMP.AlignVCenter, caption)
        p.setFont(theme.mono_font(34, QFont.Weight.Bold))
        p.setPen(self._number_color())
        p.drawText(QRectF(21.0, 28.0, 120.0, 42.0),
                   AMP.AlignLeft | AMP.AlignVCenter, f"{n:02d}")

        hard_badge, base_badge = self._badge_rects()
        check_font = theme.ui_font(18, QFont.Weight.Bold)
        star_font = theme.ui_font(17, QFont.Weight.Bold)
        if self.custom:
            # Custom pack: single decorative star badge, no progress tracking.
            self._draw_holo_badge(
                p, base_badge, color=QColor(theme.CYAN),
                fill=QColor(theme.CYAN), border_alpha=0.7,
                fill_alpha=0.12, glyph="✦", glyph_font=star_font)
        else:
            # Right badge = original (base) level.
            if self.locked:
                self._draw_holo_badge(
                    p, base_badge, color=QColor(theme.DIM),
                    fill=QColor("#0e1629"), border_alpha=0.7,
                    fill_alpha=0.9, padlock=True)
            elif self.completed:
                self._draw_holo_badge(
                    p, base_badge, color=QColor(theme.GREEN),
                    fill=QColor(theme.GREEN), border_alpha=0.85,
                    fill_alpha=0.13, glyph="✓", glyph_font=check_font)
            else:
                self._draw_holo_badge(
                    p, base_badge, color=QColor(theme.GREEN),
                    fill=QColor(theme.GREEN), border_alpha=0.48,
                    fill_alpha=0.05, glyph="•", glyph_font=check_font)

            # Extra hard-variant cell appears only after all 15 base levels
            # are completed; before that the card has a single badge.
            if self.hard_visible:
                if not self.hard_exists:
                    # Grey disabled slot: this level has no hard variant.
                    self._draw_holo_badge(
                        p, hard_badge, color=QColor("#46536f"),
                        fill=QColor("#0b1220"), border_alpha=0.7,
                        fill_alpha=1.0, glyph="—", glyph_font=star_font)
                elif self.hard_completed:
                    # Completed hard variant: gold check.
                    self._draw_holo_badge(
                        p, hard_badge, color=QColor(theme.AMBER),
                        fill=QColor(theme.AMBER), border_alpha=0.9,
                        fill_alpha=0.17, glyph="✓", glyph_font=check_font)
                else:
                    # Available hard variant, not completed yet: gold star.
                    self._draw_holo_badge(
                        p, hard_badge, color=QColor(theme.AMBER),
                        fill=QColor(theme.AMBER), border_alpha=0.78,
                        fill_alpha=0.09, glyph="★", glyph_font=star_font)
                if (self._hover_zone == "hard" and self.hard_exists
                        and not self.locked):
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(_c(theme.AMBER, 0.55), 2.0))
                    p.drawRoundedRect(
                        hard_badge.adjusted(-1.5, -1.5, 1.5, 1.5), 12.0, 12.0)
            if self._hover_zone == "base" and not self.locked:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_c(theme.GREEN, 0.45), 2.0))
                p.drawRoundedRect(base_badge.adjusted(-1.5, -1.5, 1.5, 1.5), 12.0, 12.0)

        p.setFont(theme.ui_font(15, QFont.Weight.Bold))
        p.setPen(QColor(theme.TEXT if not self.locked else theme.MUTED))
        title_rect = QRectF(22.0, 82.0, w - 44.0, 44.0)
        p.drawText(title_rect, AMP.AlignLeft | AMP.AlignTop | Qt.TextFlag.TextWordWrap, lvl.title)

        p.setFont(theme.ui_font(11, QFont.Weight.DemiBold, 0.3))
        p.setPen(QColor(theme.DIM))
        p.drawText(QRectF(22.0, 128.0, w - 44.0, 18.0),
                   AMP.AlignLeft | AMP.AlignVCenter,
                   f"{self._masks} масок  ·  {self._pieces} фрагмента карты")

        by = h - 36.0
        p.setPen(QPen(_c(theme.BORDER, 0.55), 1.0))
        p.drawLine(QPointF(22.0, by - 4.0), QPointF(w - 22.0, by - 4.0))
        p.setFont(theme.ui_font(12, QFont.Weight.DemiBold))
        if self.locked:
            text, color = (f"Откроется после уровня {self.required}"
                           if self.required else "Заблокирован"), theme.DIM
        elif self.custom:
            text, color = "Пользовательская карта", theme.CYAN
        elif self.completed:
            text, color = f"✓ Пройден  ·  {self.best_moves} ходов", theme.GREEN
        elif self.current:
            text, color = "Текущий уровень · не пройден", theme.CYAN
        else:
            text, color = "Не пройден", theme.MUTED
        p.setPen(QColor(color))
        p.drawText(QRectF(22.0, h - 30.0, w - 44.0, 20.0),
                   AMP.AlignLeft | AMP.AlignVCenter, text)
        p.setOpacity(1.0)
        p.end()


class LevelSelectPage(QWidget):
    back_requested = Signal()
    level_chosen = Signal(int, bool)  # (level number, hard variant)

    def __init__(self, levels: list[Level], save: SaveData,
                 audio: SoundEngine, parent=None, hard_levels=None):
        super().__init__(parent)
        self.levels = list(levels)
        self.custom = False
        self.save = save
        self.audio = audio
        self.hard_levels = dict(hard_levels or {})
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(46, 24, 46, 26)
        root.setSpacing(18)

        header = QHBoxLayout()
        header.setSpacing(16)
        self.btn_back = QPushButton("‹  В меню")
        self.btn_back.setProperty("kind", "back")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_back.clicked.connect(self._on_back)
        header.addWidget(self.btn_back)

        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        title = QLabel("Выбор уровня")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 27px; font-weight: 800; letter-spacing: 0.2px;"
        )
        self.lbl_sub = QLabel(f"{LEVEL_COUNT} карт из встроенного набора XOR  ·  прогресс и рекорды сохраняются автоматически")
        self.lbl_sub.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; font-weight: 500;")
        tcol.addWidget(title)
        tcol.addWidget(self.lbl_sub)
        header.addLayout(tcol)
        header.addStretch(1)

        self.lbl_progress = QLabel("")
        self.lbl_progress.setStyleSheet(
            f"color: {theme.CYAN}; background: rgba(62,230,255,0.08); "
            f"border: 1px solid rgba(62,230,255,0.30); border-radius: 13px; "
            f"padding: 8px 16px; font-size: 13px; font-weight: 700;"
        )
        header.addWidget(self.lbl_progress)
        root.addLayout(header)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(16)
        self.cards: list[LevelCard] = []
        self._fill_cards()
        root.addLayout(self.grid, 1)

    def _fill_cards(self) -> None:
        for card in self.cards:
            self.grid.removeWidget(card)
            card.deleteLater()
        self.cards = []
        cols = min(5, max(1, len(self.levels)))
        for idx, level in enumerate(self.levels):
            card = LevelCard(level)
            if not self.custom:
                card.hard_level = self.hard_levels.get(level.number)
            card.clicked.connect(self._on_card)
            self.grid.addWidget(card, idx // 5, idx % 5)
            self.cards.append(card)
        for col in range(5):
            self.grid.setColumnStretch(col, 1 if col < cols else 0)
        rows = (len(self.levels) + 4) // 5
        for row in range(3):
            self.grid.setRowStretch(row, 1 if row < rows else 0)

    def set_levels(self, levels: list[Level], custom: bool = False) -> None:
        """Rebuild the card grid for the built-in set or a custom pack."""
        self.levels = list(levels)
        self.custom = bool(custom)
        self._fill_cards()
        if self.custom:
            self.lbl_sub.setText(
                f"Пользовательский набор · {len(self.levels)} карт  ·  "
                "все карты открыты, прогресс встроенных уровней не меняется"
            )
        else:
            self.lbl_sub.setText(
                f"{len(self.levels)} карт из встроенного набора XOR  ·  "
                "прогресс и рекорды сохраняются автоматически"
            )
        self.refresh()

    def refresh(self) -> None:
        for card in self.cards:
            card.refresh(self.save, custom=self.custom)
        if self.custom:
            self.lbl_progress.setText(f"Пользовательский набор · {len(self.levels)} карт")
        else:
            done = self.save.completed_count
            self.lbl_progress.setText(f"Пройдено {done} / {LEVEL_COUNT}")
        self.update()

    def showEvent(self, event):
        self.refresh()
        super().showEvent(event)

    def _on_back(self) -> None:
        self.audio.play("click")
        self.back_requested.emit()

    def _on_card(self, number: int, hard: bool = False) -> None:
        if self.custom:
            self.audio.play("click")
            self.level_chosen.emit(number, False)
            return
        card = next((c for c in self.cards if c.level.number == number), None)
        if card is None:
            return
        if hard:
            if not (card.hard_visible and card.hard_exists):
                return
        elif card.locked or not self.save.is_unlocked(number):
            return
        self.audio.play("click")
        self.level_chosen.emit(number, bool(hard))

    def paintEvent(self, event):
        p = QPainter(self)
        paint_backdrop(p, float(self.width()), float(self.height()), 0.0)
        p.end()