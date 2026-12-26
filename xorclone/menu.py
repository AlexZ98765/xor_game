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
    FINAL_WORD,
    LEVEL_COUNT,
    LEVEL_LETTERS,
    Level,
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

    def __init__(self, save: SaveData, audio: SoundEngine, parent=None):
        super().__init__(parent)
        self.save = save
        self.audio = audio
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

    def refresh(self) -> None:
        done = self.save.completed_count
        if done:
            self.btn_play.setText("▶  Продолжить игру")
        else:
            self.btn_play.setText("▶  Играть")
        self.lbl_progress.setText(
            f"Пройдено {done} из {LEVEL_COUNT} уровней  ·  секретное слово: {FINAL_WORD}"
        )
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

        font = theme.ui_font(int(max(120, min(172, w * 0.125))), QFont.Weight.Black, 16.0)
        path = QPainterPath()
        path.addText(0.0, 0.0, font, "XOR")
        br = path.boundingRect()
        tx = (w - br.width()) / 2.0 - br.left()
        ty = 86.0 - br.top()
        path.translate(tx, ty)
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
                   "СОБЕРИТЕ МАСКИ · НАЙДИТЕ ВЫХОД · РАЗГАДАЙТЕ СЛОВО")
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
        for i in range(count):
            letter = LEVEL_LETTERS[i] if i < len(LEVEL_LETTERS) else "·"
            completed = self.save.is_completed(i + 1)
            revealed = completed and letter != "·"
            x = x0 + i * (tile_w + gap)
            r = QRectF(x, ly, tile_w, tile_h)
            if revealed:
                p.setPen(QPen(_c(theme.AMBER, 0.75), 1.2))
                p.setBrush(_c(theme.AMBER, 0.14))
            elif completed:
                p.setPen(QPen(_c(theme.GREEN, 0.55), 1.1))
                p.setBrush(_c(theme.GREEN, 0.10))
            else:
                p.setPen(QPen(_c(theme.BORDER, 0.9), 1.0))
                p.setBrush(_c("#0e1629", 0.85))
            p.drawRoundedRect(r, 7.0, 7.0)
            p.setFont(theme.mono_font(16, QFont.Weight.Bold))
            if revealed:
                p.setPen(QColor(theme.AMBER))
                p.drawText(r, AMP.AlignCenter, letter)
            elif completed:
                p.setPen(QColor(theme.GREEN))
                p.setFont(theme.ui_font(14, QFont.Weight.Bold))
                p.drawText(r, AMP.AlignCenter, "✓")
            else:
                p.setPen(QColor("#44557e"))
                p.drawText(r, AMP.AlignCenter, "·")
        p.setFont(theme.ui_font(11, QFont.Weight.Normal, 0.4))
        p.setPen(QColor(theme.DIM))
        p.drawText(QRectF(0.0, ly + tile_h + 6.0, w, 18.0),
                   AMP.AlignHCenter | AMP.AlignVCenter,
                   "Буквы открываются за пройденные уровни и складываются в секретное слово")
        p.end()

class LevelCard(QWidget):
    clicked = Signal(int)

    def __init__(self, level: Level, parent=None):
        super().__init__(parent)
        self.level = level
        self.completed = False
        self.best_moves: int | None = None
        self.locked = False
        self.required: int | None = None
        self.custom = False
        self._hover = False
        self._pressed = False
        self._padlock = False
        counts = level.counts()
        self._masks = counts.get("m", 0)
        self._pieces = counts.get("t", 0)
        self.setMinimumSize(206, 168)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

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
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(f"Пользовательская карта {n:02d} · {self.level.title}")
            self.update()
            return
        self.completed = save.is_completed(n)
        self.best_moves = save.best_moves(n)
        self.locked = not save.is_unlocked(n)
        self.required = (n - 1) if self.locked and n > 1 else None
        if self.locked:
            self.setCursor(Qt.CursorShape.ForbiddenCursor)
            self.setToolTip(
                f"Уровень откроется после прохождения уровня {self.required}"
                if self.required else "Уровень заблокирован"
            )
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(f"Уровень {n:02d} · {self.level.title}")
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            self.update()
            if self.rect().contains(event.position().toPoint()) and not self.locked:
                self.clicked.emit(self.level.number)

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
        if self.locked:
            p.setPen(QColor(theme.DIM))
        elif self.completed:
            p.setPen(QColor(theme.AMBER))
        else:
            p.setPen(QColor(theme.CYAN))
        p.drawText(QRectF(21.0, 28.0, 120.0, 42.0),
                   AMP.AlignLeft | AMP.AlignVCenter, f"{n:02d}")

        badge = QRectF(w - 22.0 - 40.0, 20.0, 40.0, 40.0)
        bp = QPainterPath()
        bp.addRoundedRect(badge, 11.0, 11.0)
        letter = lvl.letter
        if self.locked:
            p.setBrush(_c("#0e1629", 0.9))
            p.setPen(QPen(_c(theme.BORDER, 0.7), 1.0))
            p.drawPath(bp)
            self._draw_padlock(p, badge.center().x(), badge.center().y() + 1.0, QColor(theme.DIM))
        elif self.custom and not self.completed:
            p.setPen(QPen(_c(theme.CYAN, 0.7), 1.2))
            p.setBrush(_c(theme.CYAN, 0.12))
            p.drawPath(bp)
            p.setFont(theme.ui_font(18, QFont.Weight.Bold))
            p.setPen(QColor(theme.CYAN))
            p.drawText(badge, AMP.AlignCenter, "✦")
        elif self.completed and letter != "·" and not self.custom:
            p.setPen(QPen(_c(theme.AMBER, 0.7), 1.2))
            p.setBrush(_c(theme.AMBER, 0.14))
            p.drawPath(bp)
            p.setFont(theme.mono_font(19, QFont.Weight.Bold))
            p.setPen(QColor(theme.AMBER))
            p.drawText(badge, AMP.AlignCenter, letter)
        elif self.completed:
            p.setPen(QPen(_c(theme.GREEN, 0.6), 1.2))
            p.setBrush(_c(theme.GREEN, 0.10))
            p.drawPath(bp)
            p.setFont(theme.ui_font(18, QFont.Weight.Bold))
            p.setPen(QColor(theme.GREEN))
            p.drawText(badge, AMP.AlignCenter, "✓")
        else:
            p.setPen(QPen(_c("#3a5088", 0.9), 1.0))
            p.setBrush(_c("#0d162b", 0.85))
            p.drawPath(bp)
            p.setPen(NO_PEN)
            p.setBrush(_c("#4f679f", 0.9))
            p.drawEllipse(badge.center(), 3.2, 3.2)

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
        else:
            text, color = "Не пройден", theme.MUTED
        p.setPen(QColor(color))
        p.drawText(QRectF(22.0, h - 30.0, w - 44.0, 20.0),
                   AMP.AlignLeft | AMP.AlignVCenter, text)
        p.setOpacity(1.0)
        p.end()

class LevelSelectPage(QWidget):
    back_requested = Signal()
    level_chosen = Signal(int)

    def __init__(self, levels: list[Level], save: SaveData, audio: SoundEngine, parent=None):
        super().__init__(parent)
        self.levels = list(levels)
        self.custom = False
        self.save = save
        self.audio = audio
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

    def _on_card(self, number: int) -> None:
        if self.custom or self.save.is_unlocked(number):
            self.audio.play("click")
            self.level_chosen.emit(number)

    def paintEvent(self, event):
        p = QPainter(self)
        paint_backdrop(p, float(self.width()), float(self.height()), 0.0)
        p.end()