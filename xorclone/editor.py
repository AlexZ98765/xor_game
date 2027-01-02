"""Map editor screen: paint a 32x32 board, validate, load/save, export, play."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import dialogs, theme, tiles
from .audio import SoundEngine
from .engine import H, W
from .levelkit import (
    DENSE_FOG_CHAR,
    DEVICE_ID_CHARS,
    NEW_OBJECT_CHARS,
    MAX_MAP_PIECES,
    MAX_SURPRISES,
    MAX_TELEPORTS,
    MESSAGE_STATIC_CHARS,
    SURPRISE_CHAR,
    TILE_NAMES,
    TILE_ORDER,
    MapFileError,
    Validation,
    enforce_border_walls,
    export_embedded_maps,
    gravity_support_problems,
    is_border_cell,
    load_map_file,
    renumber,
    save_map_file,
    template_level,
    validate_level,
    validate_rows,
)
from .level_messages import (display_message_macros, macro_insert_text,
                             normalize_message_macros)
from .maps import (LEVEL_COUNT, Level, LevelSettings, embedded_levels,
                   hard_levels, new_objects_visible, show_all_levels)
from .menu import paint_backdrop
from .objects import OBJECTS, object_choice_label, object_name, object_short_name

AMP = Qt.AlignmentFlag
NO_PEN = Qt.PenStyle.NoPen
BUILTIN_HARD_ROLE = int(Qt.ItemDataRole.UserRole) + 1
MAP_DIRTY_ROLE = int(Qt.ItemDataRole.UserRole) + 2
MAP_ERROR_ROLE = int(Qt.ItemDataRole.UserRole) + 3
MAP_STAR_PREFIX = "★ "
CARD_STYLE = (
    "QFrame#panel { background: rgba(13, 20, 38, 0.88); "
    "border: 1px solid rgba(48, 66, 110, 0.85); border-radius: 16px; }"
)
INPUT_STYLE = (
    f"QLineEdit {{ color: {theme.TEXT}; background: rgba(7, 12, 25, 0.9); "
    f"border: 1px solid {theme.BORDER}; border-radius: 9px; padding: 7px 10px; "
    "font-size: 13px; font-weight: 600; selection-background-color: #1f6f85; }"
    f"QLineEdit:focus {{ border-color: {theme.CYAN}; }}"
)
COMBO_STYLE = (
    f"QComboBox {{ color: {theme.TEXT}; background: rgba(7, 12, 25, 0.9); "
    f"border: 1px solid {theme.BORDER}; border-radius: 9px; padding: 6px 10px; "
    "font-size: 12px; font-weight: 600; }"
    f"QComboBox:focus {{ border-color: {theme.CYAN}; }}"
    "QComboBox::drop-down { border: none; width: 22px; }"
    "QComboBox QAbstractItemView { background: #101a30; color: #eaf0ff; "
    "border: 1px solid #233154; selection-background-color: #1c4a66; outline: none; }"
)
LIST_STYLE = (
    f"QListWidget {{ color: {theme.TEXT}; background: rgba(7, 12, 25, 0.9); "
    f"border: 1px solid {theme.BORDER}; border-radius: 10px; padding: 5px; "
    "font-size: 13px; font-weight: 600; outline: none; }"
    "QListWidget::item { padding: 7px 8px; border-radius: 7px; margin: 1px 0; }"
    "QListWidget::item:selected { background: rgba(62, 230, 255, 0.18); "
    f"color: {theme.TEXT}; border: 1px solid rgba(62, 230, 255, 0.45); }}"
    "QListWidget::item:hover { background: rgba(44, 66, 122, 0.45); }"
)


_UNSET = object()
PALETTE_ORDER = (*TILE_ORDER, DENSE_FOG_CHAR)
PALETTE_NAMES = {**TILE_NAMES, DENSE_FOG_CHAR: object_name(DENSE_FOG_CHAR)}


def _populate_macro_combo(combo: QComboBox) -> None:
    """Fill a macro dropdown from the central object registry."""
    for obj in OBJECTS:
        combo.addItem(object_choice_label(obj.id), obj.id)


def _label(text: str, color: str = theme.MUTED, size: int = 12,
           weight: int = 600, spacing: float = 0.0) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"color: {color}; font-size: {size}px; font-weight: {weight}; "
        f"letter-spacing: {spacing}px; background: transparent; border: none;"
    )
    return lbl


def _caps(text: str, color: str = theme.MUTED) -> QLabel:
    return _label(text, color, 10, 700, 1.4)


class MapListDelegate(QStyledItemDelegate):
    """Paint colored status stars before a map's number in the pack list."""

    def paint(self, painter, option, index):
        dirty = bool(index.data(MAP_DIRTY_ROLE))
        error = bool(index.data(MAP_ERROR_ROLE))
        if not dirty and not error:
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        text = opt.text or ""
        for _ in range(int(dirty) + int(error)):
            if text.startswith(MAP_STAR_PREFIX):
                text = text[len(MAP_STAR_PREFIX):]
        opt.text = ""
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem,
                          opt, painter, widget)
        rect = opt.rect.adjusted(9, 0, -8, 0)
        if rect.width() <= 0:
            return
        metrics = QFontMetrics(opt.font)
        x = float(rect.left())
        y = rect.center().y() + (metrics.ascent() - metrics.descent()) / 2.0
        painter.save()
        painter.setClipRect(opt.rect)
        painter.setFont(opt.font)
        if dirty:
            painter.setPen(QColor(theme.SKY))
            painter.drawText(QPointF(x, y), "★")
            x += metrics.horizontalAdvance(MAP_STAR_PREFIX)
        if error:
            painter.setPen(QColor(theme.RED))
            painter.drawText(QPointF(x, y), "★")
            x += metrics.horizontalAdvance(MAP_STAR_PREFIX)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QPointF(x, y), text)
        painter.restore()


class MapListWidget(QListWidget):
    """Map-pack list whose rows can be reordered by dragging them.

    The drag is handled in-widget (instead of QListWidget's internal DnD) so
    the editor stays the single source of truth for the pack order: the list
    only paints a drop line and emits ``reorder_requested(source, target)``.
    """

    reorder_requested = Signal(int, int)  # (source row, target row)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._press_row: int | None = None
        self._press_pos: QPointF | None = None
        self._drag_row: int | None = None
        self._drop_slot: int | None = None
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setItemDelegate(MapListDelegate(self))
        self.viewport().setMouseTracking(True)

    def _slot_for_pos(self, pos: QPointF) -> int:
        """Insertion slot (0..count) under the cursor."""
        pt = pos.toPoint()
        index = self.indexAt(pt)
        if index.isValid():
            row = index.row()
            rect = self.visualItemRect(self.item(row))
            return row + 1 if pt.y() > rect.center().y() else row
        if self.count() == 0:
            return 0
        first = self.visualItemRect(self.item(0))
        if pt.y() < first.top():
            return 0
        return self.count()

    def _target_for_slot(self, source: int, slot: int) -> int:
        # Removing the dragged row shifts every later insertion point left.
        target = slot - 1 if slot > source else slot
        return max(0, min(self.count() - 1, target))

    def _drop_line_y(self, slot: int) -> float:
        if self.count() == 0:
            return 2.0
        slot = max(0, min(self.count(), slot))
        if slot < self.count():
            y = float(self.visualItemRect(self.item(slot)).top())
        else:
            y = float(self.visualItemRect(self.item(self.count() - 1)).bottom() + 1)
        h = float(self.viewport().height())
        return max(2.0, min(max(2.0, h - 2.0), y))

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drag_row is None or self._drop_slot is None:
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        y = self._drop_line_y(self._drop_slot)
        x0, x1 = 3.0, float(max(4, self.viewport().width() - 3))
        pen = QPen(QColor(theme.CYAN), 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
        p.setPen(NO_PEN)
        p.setBrush(QColor(theme.CYAN))
        p.drawEllipse(QPointF(x0 + 1.0, y), 3.0, 3.0)
        p.drawEllipse(QPointF(x1 - 1.0, y), 3.0, 3.0)
        p.end()

    def mousePressEvent(self, event):
        self._reset_drag()
        if event.button() == Qt.MouseButton.LeftButton:
            row = self.indexAt(event.position().toPoint()).row()
            if row >= 0:
                self._press_row = row
                self._press_pos = event.position()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._press_row is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            pos = event.position()
            if self._drag_row is None and self._press_pos is not None:
                delta = pos - self._press_pos
                if abs(delta.x()) + abs(delta.y()) >= QApplication.startDragDistance():
                    self._drag_row = self._press_row
                    self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._drag_row is not None:
                self._auto_scroll(pos)
                self._drop_slot = self._slot_for_pos(pos)
                self.viewport().update()
                event.accept()
                return
        super().mouseMoveEvent(event)

    def _auto_scroll(self, pos: QPointF) -> None:
        bar = self.verticalScrollBar()
        if bar is None or bar.maximum() <= 0:
            return
        margin = 14.0
        if pos.y() < margin:
            bar.setValue(max(bar.minimum(), bar.value() - 18))
        elif pos.y() > self.viewport().height() - margin:
            bar.setValue(min(bar.maximum(), bar.value() + 18))

    def _reset_drag(self) -> None:
        self._press_row = None
        self._press_pos = None
        self._drag_row = None
        self._drop_slot = None
        self.viewport().unsetCursor()
        self.viewport().update()

    def finish_drop(self, source: int, pos: QPointF) -> bool:
        """Complete an internal drag at ``pos``; True when the order changed."""
        if self.count() < 2 or not (0 <= source < self.count()):
            return False
        target = self._target_for_slot(source, self._slot_for_pos(pos))
        if target == source:
            return False
        self.reorder_requested.emit(source, target)
        return True

    def mouseReleaseEvent(self, event):
        if (self._drag_row is not None
                and event.button() == Qt.MouseButton.LeftButton):
            source = self._drag_row
            slot = self._drop_slot
            self._reset_drag()
            if slot is not None:
                target = self._target_for_slot(source, slot)
                if target != source:
                    self.reorder_requested.emit(source, target)
            event.accept()
            return
        self._reset_drag()
        super().mouseReleaseEvent(event)


class ObjectSettingsDialog(QDialog):
    """Non-blocking modal dialog for per-cell message / Surprise counter."""

    def __init__(self, x: int, y: int, ch: str, settings: LevelSettings,
                 total_masks: int, parent=None, teleport_cells=None):
        super().__init__(parent)
        self.x = int(x)
        self.y = int(y)
        self.char = ch
        self._teleport_cells = list(teleport_cells or ())
        self.setWindowTitle("Настройки объекта")
        self.setModal(True)
        self.is_teleport = (ch == "P")
        self.is_surprise = (ch == SURPRISE_CHAR)
        self.is_device = (ch in DEVICE_ID_CHARS)
        self.resize(460, 452 if self.is_teleport
                    else (492 if self.is_surprise
                          else (444 if self.is_device else 342)))
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.BG}; color: {theme.TEXT}; }}"
            f"QLabel {{ color: {theme.TEXT}; font-size: 12px; }}"
            + INPUT_STYLE
            + f"QCheckBox {{ color: {theme.TEXT}; font-size: 12px; font-weight: 600; spacing: 8px; }}"
            + f"QSpinBox {{ color: {theme.TEXT}; background: rgba(7, 12, 25, 0.9); "
              f"border: 1px solid {theme.BORDER}; border-radius: 9px; padding: 6px 9px; "
              "font-size: 13px; font-weight: 600; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        title = QLabel(f"Клетка ({x + 1}, {y + 1})  ·  {object_name(ch, ch)}")
        title.setStyleSheet(f"color: {theme.TEXT}; font-size: 16px; font-weight: 800;")
        lay.addWidget(title)

        self.spin_min_masks = None
        self.spin_extra_moves = None
        self.spin_teleport_id = None
        self.spin_device_id = None
        self.chk_entry_only = None
        if self.is_surprise:
            cap = QLabel(
                "Минимальное количество масок для выхода (0 — не настроено). "
                f"На карте масок: {int(total_masks)}. "
                "При активации счётчик вырастет до полного количества масок."
            )
            cap.setWordWrap(True)
            cap.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
            lay.addWidget(cap)
            self.spin_min_masks = QSpinBox()
            self.spin_min_masks.setRange(0, 999)
            self.spin_min_masks.setSpecialValueText("не настроено")
            self.spin_min_masks.setSuffix(" масок")
            self.spin_min_masks.setValue(int(settings.min_masks_at(x, y) or 0))
            lay.addWidget(self.spin_min_masks)
            extra_cap = QLabel(
                "Изменение ходов при активации (0 — не настроено). "
                "Положительное число прибавляет ходы и увеличивает лимит, "
                "отрицательное — уменьшает оставшиеся ходы."
            )
            extra_cap.setWordWrap(True)
            extra_cap.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
            lay.addWidget(extra_cap)
            self.spin_extra_moves = QSpinBox()
            self.spin_extra_moves.setRange(-9999, 9999)
            self.spin_extra_moves.setSuffix(" ходов")
            self.spin_extra_moves.setValue(
                int(settings.extra_moves_at(x, y) or 0)
            )
            lay.addWidget(self.spin_extra_moves)
        if self.is_device:
            cap = QLabel(
                "Числовой идентификатор объекта. Одинаковый ID связывает рычаг "
                "с воротами (L/n) или выключатель с барьером (o/N); один ID "
                "может быть у нескольких объектов. 0 — без ID (по умолчанию)."
            )
            cap.setWordWrap(True)
            cap.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
            lay.addWidget(cap)
            self.spin_device_id = QSpinBox()
            self.spin_device_id.setRange(0, 9999)
            self.spin_device_id.setSpecialValueText("без ID (0)")
            self.spin_device_id.setValue(int(settings.device_id_at(x, y)))
            lay.addWidget(self.spin_device_id)
        if self.is_teleport:
            tid, only = settings.teleport_at(x, y)
            cap = QLabel(
                f"{object_name('P')}: одинаковый числовой ID у двух площадок "
                "спаривает их. 0 — стандартная пара без идентификатора (две площадки)."
            )
            cap.setWordWrap(True)
            cap.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
            lay.addWidget(cap)
            self.spin_teleport_id = QSpinBox()
            self.spin_teleport_id.setRange(0, 9999)
            self.spin_teleport_id.setSpecialValueText("без ID (0)")
            self.spin_teleport_id.setValue(int(tid))
            lay.addWidget(self.spin_teleport_id)
            self.chk_entry_only = QCheckBox(
                "Только вход — с него можно войти, но появиться в нём из пары нельзя"
            )
            self.chk_entry_only.setChecked(bool(only))
            self.spin_teleport_id.valueChanged.connect(
                lambda _value: self._sync_entry_only_availability()
            )
            self._sync_entry_only_availability()
            lay.addWidget(self.chk_entry_only)

        msg_cap = QLabel("Сообщение при ударе или уничтожении объекта")
        msg_cap.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; font-weight: 700;")
        lay.addWidget(msg_cap)
        self.edit_message = QPlainTextEdit()
        self.edit_message.setPlaceholderText(
            f"Пусто — без сообщения. Например: {macro_insert_text('s')}; "
            "в конфигурации карты сохранится только идентификатор."
        )
        self.edit_message.setFixedHeight(78)
        self.edit_message.setPlainText(
            display_message_macros(settings.message_at(x, y) or "")
        )
        lay.addWidget(self.edit_message)

        macro_row = QHBoxLayout()
        macro_row.setSpacing(6)
        macro_lbl = QLabel("Макрос:")
        macro_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; font-weight: 700;")
        self.combo_macro = QComboBox()
        self.combo_macro.setStyleSheet(COMBO_STYLE)
        _populate_macro_combo(self.combo_macro)
        self.btn_insert_macro = QPushButton("Вставить")
        self.btn_insert_macro.setProperty("kind", "ghost")
        self.btn_insert_macro.setFixedHeight(32)
        self.btn_insert_macro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert_macro.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_insert_macro.clicked.connect(self._insert_macro)
        macro_row.addWidget(macro_lbl)
        macro_row.addWidget(self.combo_macro, 1)
        macro_row.addWidget(self.btn_insert_macro)
        lay.addLayout(macro_row)
        lay.addStretch(1)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        ok = box.button(QDialogButtonBox.StandardButton.Ok)
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        if ok is not None:
            ok.setText("Сохранить")
            ok.setProperty("kind", "primary")
            ok.setCursor(Qt.CursorShape.PointingHandCursor)
        if cancel is not None:
            cancel.setText("Отмена")
            cancel.setProperty("kind", "ghost")
            cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def _insert_macro(self) -> None:
        ident = str(self.combo_macro.currentData() or "")
        text = macro_insert_text(ident)
        if not text:
            return
        cursor = self.edit_message.textCursor()
        cursor.insertText(text)
        self.edit_message.setTextCursor(cursor)
        self.edit_message.setFocus()

    def _sync_entry_only_availability(self) -> None:
        if self.chk_entry_only is None or self.spin_teleport_id is None:
            return
        tid = int(self.spin_teleport_id.value())
        partner_has_entry = any(
            (px, py) != (self.x, self.y)
            and int(ptid) == tid and bool(ponly)
            for px, py, ptid, ponly in self._teleport_cells
        )
        self.chk_entry_only.setEnabled(not partner_has_entry)
        if partner_has_entry:
            self.chk_entry_only.setChecked(False)
            self.chk_entry_only.setToolTip(
                "На парной площадке уже выбран режим «Только вход» — "
                "на ней анимация выключена, а здесь вход отметить нельзя."
            )
        else:
            self.chk_entry_only.setToolTip(
                "Только вход: с этой площадки можно войти, "
                "но появиться на ней из пары нельзя."
            )

    def values(self) -> tuple[str, int | None]:
        message = normalize_message_macros(self.edit_message.toPlainText().strip())
        count = int(self.spin_min_masks.value()) if self.spin_min_masks is not None else None
        return message, count

    def extra_moves_value(self) -> int | None:
        return (int(self.spin_extra_moves.value())
                if self.spin_extra_moves is not None else None)

    def teleport_values(self) -> tuple[int, bool]:
        tid = int(self.spin_teleport_id.value()) if self.spin_teleport_id is not None else 0
        only = bool(self.chk_entry_only.isChecked()) if self.chk_entry_only is not None else False
        return tid, only

    def device_id_value(self) -> int:
        return (int(self.spin_device_id.value())
                if self.spin_device_id is not None else 0)


class LevelMessageDialog(QDialog):
    """Non-blocking modal dialog for the per-level start/final message."""

    def __init__(self, kind: str, text: str, parent=None):
        super().__init__(parent)
        self.kind = "start" if kind == "start" else "final"
        is_start = self.kind == "start"
        title_text = "Стартовое сообщение" if is_start else "Финальное сообщение"
        self.setWindowTitle(title_text)
        self.setModal(True)
        self.resize(540, 440)
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.BG}; color: {theme.TEXT}; }}"
            f"QLabel {{ color: {theme.TEXT}; font-size: 12px; }}"
            + INPUT_STYLE
            + f"QPlainTextEdit {{ color: {theme.TEXT}; background: rgba(7, 12, 25, 0.9); "
              f"border: 1px solid {theme.BORDER}; border-radius: 9px; padding: 7px; "
              "font-size: 13px; font-weight: 600; selection-background-color: #1f6f85; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        title = QLabel(title_text)
        title.setStyleSheet(f"color: {theme.TEXT}; font-size: 16px; font-weight: 800;")
        lay.addWidget(title)
        if is_start:
            when = "Показывается перед стартом уровня; кнопка OK начинает игру."
        else:
            when = "Показывается после завершения уровня; кнопка OK продолжает."
        examples = ", ".join(macro_insert_text(i) for i in ("s", "c", "b", "d", "K"))
        cap = QLabel(
            when + " Пусто — без сообщения.\n"
            f"Можно вставлять макросы-картинки вида {macro_insert_text('s')} — "
            "идентификатор и имя объекта из реестра (например, "
            f"{examples}). В конфигурации карты хранится только идентификатор: "
            f"{macro_insert_text('s')} сохраняется как [s]. Макросы встраиваются "
            "прямо в текст; перенос строки ставьте сами."
        )
        cap.setWordWrap(True)
        cap.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        lay.addWidget(cap)
        self.edit_message = QPlainTextEdit()
        self.edit_message.setPlaceholderText(
            "Пусто — без сообщения. Например: Привет! "
            f"{macro_insert_text('s')} Не дай ей упасть..."
        )
        self.edit_message.setPlainText(display_message_macros(text or ""))
        lay.addWidget(self.edit_message, 1)

        macro_row = QHBoxLayout()
        macro_row.setSpacing(6)
        macro_lbl = QLabel("Макрос:")
        macro_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; font-weight: 700;")
        self.combo_macro = QComboBox()
        self.combo_macro.setStyleSheet(COMBO_STYLE)
        _populate_macro_combo(self.combo_macro)
        self.btn_insert_macro = QPushButton("Вставить")
        self.btn_insert_macro.setProperty("kind", "ghost")
        self.btn_insert_macro.setFixedHeight(32)
        self.btn_insert_macro.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_insert_macro.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_insert_macro.clicked.connect(self._insert_macro)
        macro_row.addWidget(macro_lbl)
        macro_row.addWidget(self.combo_macro, 1)
        macro_row.addWidget(self.btn_insert_macro)
        lay.addLayout(macro_row)

        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        ok = box.button(QDialogButtonBox.StandardButton.Ok)
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        if ok is not None:
            ok.setText("Сохранить")
            ok.setProperty("kind", "primary")
            ok.setCursor(Qt.CursorShape.PointingHandCursor)
        if cancel is not None:
            cancel.setText("Отмена")
            cancel.setProperty("kind", "ghost")
            cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def _insert_macro(self) -> None:
        ident = str(self.combo_macro.currentData() or "")
        text = macro_insert_text(ident)
        if not text:
            return
        cursor = self.edit_message.textCursor()
        cursor.insertText(text)
        self.edit_message.setTextCursor(cursor)
        self.edit_message.setFocus()

    def text(self) -> str:
        return normalize_message_macros(self.edit_message.toPlainText().strip())


class EditorHelpDialog(QDialog):
    """Separate scrollable help window opened by the [?] button in editor."""

    def __init__(self, visible_new_objects: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Справка по редактору")
        self.resize(840, 580)
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.BG}; color: {theme.TEXT}; }}"
            f"QLabel {{ color: {theme.TEXT}; }}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)
        title = QLabel("Справка по редактору карт")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 20px; font-weight: 800;"
        )
        lay.addWidget(title)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(False)
        browser.setStyleSheet(
            f"QTextBrowser {{ background-color: rgba(11, 19, 39, 235); "
            f"border: 1px solid {theme.BORDER}; border-radius: 12px; "
            f"padding: 12px; color: {theme.TEXT}; font-size: 13px; }}"
        )
        browser.setHtml(self._html(visible_new_objects))
        lay.addWidget(browser, 1)
        btn = QPushButton("Понятно")
        btn.setProperty("kind", "primary")
        btn.setFixedHeight(36)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn)
        lay.addLayout(row)

    @staticmethod
    def _html(visible_new_objects: bool) -> str:
        def low(ident: str) -> str:
            name = object_short_name(ident)
            return name[:1].lower() + name[1:]

        extra_settings = (f"{object_short_name('P')}, и счётчик {object_short_name('X')}"
                          if visible_new_objects else "")
        gravity = (
            f"{low('s')} и {low('b')} — снизу, {low('c')} и {low('p')} — слева"
            + (f", {low('u')} и {low('q')} — справа, "
               f"{low('r')} и {low('h')} — сверху"
               if visible_new_objects else "")
            + "."
        )
        fog_name = object_name(DENSE_FOG_CHAR)
        macro_example = macro_insert_text("s")
        parts = [
            "<h3 style='color:#eaf0ff'>Карта и кисти</h3><ul>"
            "<li><b>ЛКМ</b> — рисовать выбранной кистью, <b>ПКМ</b> — стирать в пол.</li>"
            "<li>Внешняя рамка 32×32 заблокирована; клетки рамки не меняются.</li>"
            "<li><b>Перетащите объект мышью</b>, чтобы перенести его на свободную "
            "клетку; при переносе на занятую клетку объекты меняются местами вместе "
            "с настройками и густым туманом. Отпускание на рамке отменяет перенос.</li>"
            "<li><b>Shift+ЛКМ</b> или режим «Выделить» — выделить область. "
            "<b>Ctrl+C / Ctrl+X / Ctrl+V</b> — копировать / вырезать / вставить "
            "вместе со всеми настройками и туманом; <b>Delete</b> — очистить "
            "выделение; <b>Esc</b> — снять выделение.</li>"
            f"<li><b>Двойной клик</b> по объекту — настроить его сообщение, "
            f"идентификатор и направление для {extra_settings}. "
            "Объекты с настроенными параметрами помечаются красным уголком в правом "
            "верхнем углу клетки; координаты клетки под курсором показаны внизу слева.</li>"
            "<li>Кнопки <b>«Стартовое сообщение…»</b> и <b>«Финальное сообщение…»</b> "
            "задают текст перед стартом и после завершения уровня. В любых "
            "сообщениях, включая сообщения объектов, можно использовать "
            f"макросы-картинки вида <b>{macro_example}</b> — идентификатор и имя "
            "объекта из реестра; в конфигурации карты хранится только идентификатор. "
            "Макросы встраиваются в строку; перенос строки ставьте сами.</li>"
            "<li><b>Ctrl+Z / Ctrl+Y</b> — отменить / повторить изменение.</li>"
            "</ul>",
            "<h3 style='color:#eaf0ff'>Проверка карты и опора</h3><ul>"
            "<li>Инспектор справа показывает ошибки карты; кнопка «Играть» доступна "
            "только для корректной карты.</li>"
            f"<li>Законы опоры: {gravity}</li>"
            "<li>В списке «Добавить из встроенных» и при экспорте встроенных карт "
            "доступны только полностью пройденные уровни.</li>"
            "</ul>",
            "<h3 style='color:#eaf0ff'>Файлы</h3><ul>"
            "<li><b>Открыть… / Сохранить…</b> — загрузить и сохранить набор карт "
            "в JSON, Python-модуле или текстовом файле.</li>"
            "<li><b>Экспорт…</b> — выгрузить текущий набор или пройденные встроенные "
            "карты в JSON/Python.</li>"
            "</ul>",
        ]
        if visible_new_objects:
            parts.append(
                f"<p><b>{object_short_name('X')}:</b> двойной клик по нему открывает "
                "настройки счётчика масок и изменения ходов. Отрицательное число "
                "ходов уменьшает оставшиеся ходы при активации.</p>"
            )
            parts.append(
                f"<h3 style='color:#eaf0ff'>{fog_name}</h3>"
                f"<p>Кисть «{fog_name}» кладёт полупрозрачный слой поверх любой "
                "клетки и объекта, не меняя саму карту. Галочка «Скрыть густой туман» "
                "временно убирает оверлей с поля, чтобы удобнее редактировать "
                "объекты; сами клетки тумана сохраняются. При выборе кисти тумана "
                "галочка снимается автоматически.</p>"
            )
        return (
            "<html><body style='color:#eaf0ff; font-family:Segoe UI,Arial;'>"
            + "".join(parts)
            + "</body></html>"
        )


# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
class TilePalette(QWidget):
    """Clickable grid of the editor's map symbols rendered with the real tile art."""

    tile_changed = Signal(str)

    COLS = 5
    CELL = 37
    GAP = 4

    def __init__(self, tile: str = "m", parent=None, order=None):
        super().__init__(parent)
        self._order = tuple(order) if order else PALETTE_ORDER
        self._tile = tile if tile in self._order else "."
        self._hover = -1
        self._resize_to_order()
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _resize_to_order(self) -> None:
        rows = max(1, (len(self._order) + self.COLS - 1) // self.COLS)
        self.setFixedSize(
            self.COLS * self.CELL + (self.COLS - 1) * self.GAP + 20,
            rows * self.CELL + (rows - 1) * self.GAP + 20,
        )

    @property
    def tile(self) -> str:
        return self._tile

    def order(self) -> tuple[str, ...]:
        return self._order

    def set_order(self, order) -> None:
        order = tuple(order)
        if order == self._order:
            return
        self._order = order
        if self._tile not in self._order:
            self._tile = "." if "." in self._order else self._order[0]
        self._hover = -1
        self._resize_to_order()
        self.update()

    def set_tile(self, ch: str) -> None:
        if ch in self._order and ch != self._tile:
            self._tile = ch
            self.update()

    def _cell_rect(self, idx: int) -> QRectF:
        col, row = idx % self.COLS, idx // self.COLS
        return QRectF(10 + col * (self.CELL + self.GAP),
                      10 + row * (self.CELL + self.GAP),
                      self.CELL, self.CELL)

    def _index_at(self, pos: QPointF) -> int:
        for idx in range(len(self._order)):
            if self._cell_rect(idx).contains(pos):
                return idx
        return -1

    def mouseMoveEvent(self, event):
        idx = self._index_at(QPointF(event.position()))
        if idx != self._hover:
            self._hover = idx
            if idx >= 0:
                self.setToolTip(object_name(self._order[idx], self._order[idx]))
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._index_at(QPointF(event.position()))
            if idx >= 0:
                ch = self._order[idx]
                if ch != self._tile:
                    self._tile = ch
                    self.tile_changed.emit(ch)
                    self.update()
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        path = QPainterPath()
        path.addRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), 16.0, 16.0)
        p.fillPath(path, QColor(11, 18, 35, 228))
        p.setPen(QPen(QColor(48, 66, 110, 210), 1.1))
        p.drawPath(path)
        for idx, ch in enumerate(self._order):
            rect = self._cell_rect(idx)
            selected = ch == self._tile
            hovered = idx == self._hover
            swatch = rect.adjusted(2.0, 2.0, -2.0, -2.0)
            tiles.draw_swatch(p, swatch, ch, t=0.0, wall_vis=True, exit_open=True)
            if selected:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(62, 230, 255, 235), 2.4))
                p.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), 12.0, 12.0)
            elif hovered:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(160, 190, 255, 120), 1.4))
                p.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), 12.0, 12.0)
        p.end()


# ---------------------------------------------------------------------------
# Board
# ---------------------------------------------------------------------------
class EditorBoard(QWidget):
    """Interactive 32x32 map canvas with a locked outer wall frame.

    LMB paints the selected tile and RMB erases.  Shift+LMB (or ordinary LMB
    while selection mode is on) drags a rectangular selection inside the
    editable 30x30 interior; the outer one-cell border is always walls.
    """

    cell_changed = Signal(int, int, str)
    content_changed = Signal()
    selection_changed = Signal()
    edit_started = Signal()
    edit_finished = Signal()
    cell_double_clicked = Signal(int, int, str)
    dense_fog_changed = Signal(int, int, bool)
    cells_swapped = Signal(int, int, int, int)
    hover_cell_changed = Signal(object)

    PAD = 8.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(430, 430)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._rows: list[list[str]] = [list(r) for r in template_level().rows]
        self._dense_fog: set[tuple[int, int]] = set()
        self._fog_hidden = False
        self._fog_paint_value: bool | None = None
        self._tile = "."
        self._read_only = False
        self._hover: tuple[int, int] | None = None
        self._painting = False
        self._paint_char = "."
        # Drag-and-drop of an existing object (grab with LMB, drop on a cell).
        self._drag_source: tuple[int, int] | None = None
        self._drag_char: str | None = None
        self._drag_hover: tuple[int, int] | None = None
        self._drag_active = False
        self._selection: tuple[int, int, int, int] | None = None
        self._selection_mode = False
        self._selecting = False
        self._sel_anchor: tuple[int, int] | None = None
        self._pixmap: QPixmap | None = None
        self._pix_surface: tuple[float, float] | None = None
        self._pix_grid: bytes | None = None
        self._stroke_edit = False
        self._issue_cells: set[tuple[int, int]] = set()
        self._setting_cells: set[tuple[int, int]] = set()
        # A click that overwrites an existing object is delayed briefly so a
        # double click can open the object settings without painting first.
        self._mouse_down = False
        self._pending: tuple[int, int, str] | None = None
        self._pending_timer = QTimer(self)
        self._pending_timer.setSingleShot(True)
        self._pending_timer.timeout.connect(self._on_pending_timeout)

    # -- model -------------------------------------------------------------
    def _cancel_pending(self) -> None:
        self._pending_timer.stop()
        self._pending = None

    def _flush_pending(self, *, as_stroke: bool) -> None:
        pending = self._pending
        self._pending_timer.stop()
        self._pending = None
        if pending is None or self._read_only:
            return
        x, y, ch = pending
        if as_stroke:
            self._stroke_edit = True
            self.edit_started.emit()
            self._painting = True
            self._paint_char = ch
            self._apply_cell_raw(x, y, ch)
        else:
            self.edit_started.emit()
            self._apply_cell_raw(x, y, ch)
            self._painting = False
            self.edit_finished.emit()

    def _on_pending_timeout(self) -> None:
        if self._pending is None:
            return
        if self._drag_source is not None and self._mouse_down:
            # The button is still held on an object: wait for a possible drag
            # (or flush the click overwrite on release).
            return
        self._flush_pending(as_stroke=self._mouse_down)

    def _cancel_drag(self) -> None:
        self._drag_source = None
        self._drag_char = None
        self._drag_hover = None
        self._drag_active = False

    def set_rows(self, rows) -> None:
        self._cancel_pending()
        self._cancel_drag()
        self._mouse_down = False
        self._fog_paint_value = None
        self._dense_fog = set()
        raw = [list(str(r)) for r in rows]
        while len(raw) < H:
            raw.append(["#"] * W)
        for y in range(H):
            row = raw[y]
            if len(row) < W:
                row.extend(["#"] * (W - len(row)))
            elif len(row) > W:
                del row[W:]
            for x in range(W):
                if row[x] not in TILE_NAMES:
                    row[x] = "#"
        rows_locked = enforce_border_walls("".join(r) for r in raw[:H])
        self._rows = [list(r) for r in rows_locked]
        self._selection = None
        self._selecting = False
        self._sel_anchor = None
        self._invalidate()
        self.selection_changed.emit()
        self.update()

    def rows(self) -> tuple[str, ...]:
        return tuple("".join(row) for row in self._rows)

    def dense_fog(self) -> tuple[tuple[int, int], ...]:
        return tuple(sorted(self._dense_fog))

    def fog_hidden(self) -> bool:
        return self._fog_hidden

    def set_fog_hidden(self, hidden: bool) -> None:
        """Toggle only the editor's dense-fog overlay visibility."""
        hidden = bool(hidden)
        if hidden != self._fog_hidden:
            self._fog_hidden = hidden
            self._invalidate()
            self.update()

    def set_dense_fog(self, cells) -> None:
        """Set the editor's dense-fog overlay cells (independent of rows)."""
        new = {(int(x), int(y)) for x, y in cells
               if 0 <= int(x) < W and 0 <= int(y) < H}
        if new != self._dense_fog:
            self._dense_fog = new
            self._invalidate()
            self.update()

    def set_tile(self, ch: str) -> None:
        self._tile = ch if ch in PALETTE_ORDER else "."

    def set_read_only(self, on: bool) -> None:
        self._read_only = bool(on)
        if self._read_only:
            self._cancel_pending()
            self._cancel_drag()
            self._mouse_down = False
            self._fog_paint_value = None
        self._painting = False
        self._selecting = False
        self._sel_anchor = None
        if self._stroke_edit:
            self._stroke_edit = False
            self.edit_finished.emit()
        if self._read_only:
            self._selection_mode = False
            self._selection = None
            self.selection_changed.emit()
        self._update_cursor()
        self.update()

    def read_only(self) -> bool:
        return self._read_only

    def selection_mode(self) -> bool:
        return self._selection_mode

    def set_selection_mode(self, on: bool) -> None:
        if self._read_only:
            on = False
        self._selection_mode = bool(on)
        self._painting = False
        self._update_cursor()
        self.update()

    def selection(self) -> tuple[int, int, int, int] | None:
        return self._selection

    def set_selection(self, rect: tuple[int, int, int, int] | None) -> None:
        new: tuple[int, int, int, int] | None = None
        if rect is not None and not self._read_only:
            x0, y0, x1, y1 = (int(v) for v in rect)
            x0, x1 = sorted((x0, x1))
            y0, y1 = sorted((y0, y1))
            x0 = max(1, min(W - 2, x0))
            x1 = max(1, min(W - 2, x1))
            y0 = max(1, min(H - 2, y0))
            y1 = max(1, min(H - 2, y1))
            if x0 <= x1 and y0 <= y1:
                new = (x0, y0, x1, y1)
        if new != self._selection:
            self._selection = new
            self.selection_changed.emit()
            self.update()

    def clear_selection(self) -> None:
        self.set_selection(None)

    def selection_rows(self) -> tuple[str, ...] | None:
        """Characters inside the current selection (never border cells)."""
        if self._selection is None:
            return None
        x0, y0, x1, y1 = self._selection
        return tuple("".join(self._rows[y][x0:x1 + 1]) for y in range(y0, y1 + 1))

    def swap_cells(self, sx: int, sy: int, tx: int, ty: int) -> bool:
        """Move/swap two interior cells (tile + dense-fog overlay) as one edit.

        Dropping a dragged object on an empty cell moves it; dropping it on
        another object swaps the two cells so nothing is lost.
        """
        if self._read_only:
            return False
        coords = (sx, sy, tx, ty)
        if any(not isinstance(v, int) for v in coords):
            return False
        sx, sy, tx, ty = coords
        if not (0 <= sx < W and 0 <= sy < H and 0 <= tx < W and 0 <= ty < H):
            return False
        if is_border_cell(sx, sy) or is_border_cell(tx, ty):
            return False
        if (sx, sy) == (tx, ty):
            return False
        src = (sx, sy)
        dst = (tx, ty)
        grouped = not self._stroke_edit
        if grouped:
            self.edit_started.emit()
        self._rows[sy][sx], self._rows[ty][tx] = (
            self._rows[ty][tx], self._rows[sy][sx]
        )
        src_fog = src in self._dense_fog
        dst_fog = dst in self._dense_fog
        if src_fog != dst_fog:
            if src_fog:
                self._dense_fog.discard(src)
                self._dense_fog.add(dst)
            else:
                self._dense_fog.discard(dst)
                self._dense_fog.add(src)
        self._patch_cell(sx, sy, self._rows[sy][sx])
        self._patch_cell(tx, ty, self._rows[ty][tx])
        self.cells_swapped.emit(sx, sy, tx, ty)
        self.content_changed.emit()
        self.update()
        if grouped:
            self.edit_finished.emit()
        return True

    def apply_block(self, block, x0: int, y0: int) -> tuple[int, int, int, int] | None:
        """Paste ``block`` with its top-left at ``(x0, y0)``, clipped to interior.

        Returns the rectangle actually covered (in board coordinates), or
        ``None`` if nothing could be pasted.  The locked border is never
        touched.  The whole paste is one undoable edit.
        """
        rect, _accepted = self.apply_block_data(block, x0, y0)
        return rect

    def apply_block_data(self, block, x0: int, y0: int, *,
                         fog_cells=None, emit: bool = True):
        """Paste rows (and optionally dense-fog cells) as one atomic edit.

        Returns ``(rect, accepted)`` where ``accepted`` lists every covered
        cell as ``(tx, ty, dx, dy, ch)``.  ``fog_cells`` is an optional set of
        source-relative ``(dx, dy)`` offsets: accepted cells in it receive the
        dense-fog overlay, the rest have it cleared.  ``emit=False`` lets
        :class:`EditorPage` update object settings in the same undo step.
        """
        if self._read_only or not block:
            return None, []
        src = [str(r) for r in block]
        changes: list[tuple[int, int, str]] = []
        accepted: list[tuple[int, int, int, int, str]] = []
        counts = {"t": sum(row.count("t") for row in self._rows),
                  "X": sum(row.count("X") for row in self._rows)}
        counts["T"] = sum(row.count("T") for row in self._rows)
        limits = {"t": MAX_MAP_PIECES, "X": MAX_SURPRISES,
                  "T": MAX_TELEPORTS}
        min_x = min_y = 10 ** 6
        max_x = max_y = -1
        for dy, row in enumerate(src):
            ty = int(y0) + dy
            if ty <= 0 or ty >= H - 1:
                continue
            for dx, ch in enumerate(row):
                tx = int(x0) + dx
                if tx <= 0 or tx >= W - 1 or ch not in TILE_NAMES:
                    continue
                old = self._rows[ty][tx]
                if old != ch and ch in limits:
                    # Placing another teleport/map piece beyond the limit is
                    # simply skipped (the rest of the pasted block still fits).
                    if counts[ch] >= limits[ch]:
                        continue
                accepted.append((tx, ty, dx, dy, ch))
                min_x, max_x = min(min_x, tx), max(max_x, tx)
                min_y, max_y = min(min_y, ty), max(max_y, ty)
                if old != ch:
                    changes.append((tx, ty, ch))
                    if old in counts:
                        counts[old] -= 1
                    if ch in counts:
                        counts[ch] += 1
        if max_x < 0:
            return None, []
        fog_changes: list[tuple[int, int, bool]] = []
        if fog_cells is not None:
            for tx, ty, dx, dy, _ch in accepted:
                want = (dx, dy) in fog_cells
                cell = (tx, ty)
                have = cell in self._dense_fog
                if want and not have:
                    self._dense_fog.add(cell)
                    fog_changes.append((tx, ty, True))
                elif not want and have:
                    self._dense_fog.discard(cell)
                    fog_changes.append((tx, ty, False))
        if changes or fog_changes:
            grouped = bool(emit and not self._stroke_edit)
            if grouped:
                self.edit_started.emit()
            for tx, ty, ch in changes:
                self._rows[ty][tx] = ch
            self._invalidate()
            self.update()
            if emit:
                for tx, ty, present in fog_changes:
                    self.dense_fog_changed.emit(tx, ty, present)
                if changes:
                    self.content_changed.emit()
            if grouped:
                self.edit_finished.emit()
        return (min_x, min_y, max_x, max_y), accepted

    def erase_selection(self) -> bool:
        """Erase the selected interior rectangle to floor; returns True if changed."""
        if self._selection is None or self._read_only:
            return False
        x0, y0, x1, y1 = self._selection
        block = tuple("." * (x1 - x0 + 1) for _ in range(y1 - y0 + 1))
        before = self.rows()
        self.apply_block(block, x0, y0)
        return self.rows() != before

    def is_locked(self, x: int, y: int) -> bool:
        return is_border_cell(x, y)

    def _update_cursor(self) -> None:
        if self._read_only:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        elif self._drag_active:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._selection_mode:
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif self._hover is not None and is_border_cell(*self._hover):
            self.setCursor(Qt.CursorShape.ForbiddenCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def cell_at(self, pos: QPointF) -> tuple[int, int] | None:
        rect = self.board_rect()
        if not rect.contains(pos):
            return None
        cs = rect.width() / W
        gx = int((pos.x() - rect.x()) / cs)
        gy = int((pos.y() - rect.y()) / cs)
        if 0 <= gx < W and 0 <= gy < H:
            return gx, gy
        return None

    @staticmethod
    def _clamp_interior(x: int, y: int) -> tuple[int, int]:
        return max(1, min(W - 2, x)), max(1, min(H - 2, y))

    def count_char(self, ch: str) -> int:
        """How many times ``ch`` occurs on the current 32x32 board."""
        return sum(row.count(ch) for row in self._rows)

    def can_place(self, x: int, y: int, ch: str) -> bool:
        """True if placing ``ch`` at ``(x, y)`` respects the tile-count limits."""
        if ch == "t":
            limit = MAX_MAP_PIECES
        elif ch == "X":
            limit = MAX_SURPRISES
        elif ch == "T":
            limit = MAX_TELEPORTS
        else:
            return True
        if self._rows[y][x] == ch:
            return True
        return self.count_char(ch) < limit

    def _apply_cell_raw(self, x: int, y: int, ch: str) -> bool:
        if self._read_only or not (0 <= x < W and 0 <= y < H) or ch not in TILE_NAMES:
            return False
        if is_border_cell(x, y) or self._rows[y][x] == ch:
            return False
        if not self.can_place(x, y, ch):
            return False
        self._rows[y][x] = ch
        self._patch_cell(x, y, ch)
        self.cell_changed.emit(x, y, ch)
        self.update()
        return True

    def _apply_dense_fog_raw(self, x: int, y: int, present: bool) -> bool:
        if self._read_only or not (0 <= x < W and 0 <= y < H):
            return False
        cell = (x, y)
        if bool(present) == (cell in self._dense_fog):
            return False
        if present:
            self._dense_fog.add(cell)
        else:
            self._dense_fog.discard(cell)
        self._patch_cell(x, y, self._rows[y][x])
        self.dense_fog_changed.emit(x, y, bool(present))
        self.update()
        return True

    def apply_cell(self, x: int, y: int, ch: str) -> bool:
        """Edit one cell.  Standalone edits are undo steps; a mouse stroke is
        grouped into a single undo step via ``edit_started``/``edit_finished``.

        Placing more than two teleports or more than four map pieces is
        rejected (returns False, the board is left untouched).
        """
        if self._read_only or not (0 <= x < W and 0 <= y < H):
            return False
        if ch == DENSE_FOG_CHAR:
            if self._stroke_edit:
                return self._apply_dense_fog_raw(x, y, True)
            self.edit_started.emit()
            changed = self._apply_dense_fog_raw(x, y, True)
            self.edit_finished.emit()
            return changed
        if ch not in TILE_NAMES:
            return False
        if is_border_cell(x, y) or self._rows[y][x] == ch:
            return False
        if not self.can_place(x, y, ch):
            return False
        if self._stroke_edit:
            return self._apply_cell_raw(x, y, ch)
        self.edit_started.emit()
        changed = self._apply_cell_raw(x, y, ch)
        self.edit_finished.emit()
        return changed

    def set_issue_cells(self, cells) -> None:
        """Highlight cells that currently violate map rules (e.g. no support)."""
        new = {(int(x), int(y)) for x, y in cells if 0 <= int(x) < W and 0 <= int(y) < H}
        if new != self._issue_cells:
            self._issue_cells = new
            self.update()

    def set_setting_cells(self, cells) -> None:
        """Mark cells whose object has configured settings with a red corner."""
        new = {(int(x), int(y)) for x, y in cells
               if 0 <= int(x) < W and 0 <= int(y) < H}
        if new != self._setting_cells:
            self._setting_cells = new
            self.update()

    def setting_cells(self) -> tuple[tuple[int, int], ...]:
        return tuple(sorted(self._setting_cells))

    def _set_hover(self, cell: tuple[int, int] | None) -> None:
        if cell != self._hover:
            self._hover = cell
            self.hover_cell_changed.emit(cell)

    # -- geometry / rendering ----------------------------------------------
    def board_rect(self) -> QRectF:
        side = max(64.0, min(self.width(), self.height()) - 2.0 * self.PAD)
        return QRectF((self.width() - side) / 2.0, (self.height() - side) / 2.0, side, side)

    def _invalidate(self) -> None:
        self._pixmap = None
        self._pix_surface = None
        self._pix_grid = None

    def _grid_bytes(self) -> bytes:
        return bytes(ord(ch) for row in self._rows for ch in row)

    def _draw_cell(self, p: QPainter, gx: int, gy: int, ch: str, cs: float) -> None:
        x, y = gx * cs, gy * cs
        tiles.draw_floor_cell(p, x, y, cs, gx, gy)
        if ch not in (".",):
            tiles.draw_tile(p, x, y, cs, ch, t=0.0, wall_vis=True, exit_open=True)
        if not self._fog_hidden and (gx, gy) in self._dense_fog:
            # Semi-transparent overlay: the object underneath stays visible
            # in the editor, even though in game the fog hides it.
            tiles.draw_tile(p, x, y, cs, DENSE_FOG_CHAR,
                            t=((gx * 3 + gy * 5) % 7) * 0.11,
                            wall_vis=True, exit_open=True)

    def _paint_board_content(self, p: QPainter, side: float) -> None:
        """Draw the clean 32x32 map picture (without editor overlays)."""
        cs = side / W
        radius = side * 0.024
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, side, side), radius, radius)
        p.setClipPath(clip)
        for gy in range(H):
            for gx in range(W):
                self._draw_cell(p, gx, gy, self._rows[gy][gx], cs)
        # Grid + 8x8 quadrant guides.
        p.setPen(QPen(QColor(150, 180, 255, 16), 1.0))
        for i in range(1, W):
            pos = i * cs
            p.drawLine(QPointF(pos, 0.0), QPointF(pos, side))
            p.drawLine(QPointF(0.0, pos), QPointF(side, pos))
        p.setPen(QPen(QColor(62, 230, 255, 46), 1.0))
        for i in (8, 16, 24):
            pos = i * cs
            p.drawLine(QPointF(pos, 0.0), QPointF(pos, side))
            p.drawLine(QPointF(0.0, pos), QPointF(side, pos))

    def screenshot_pixmap(self, title: str = "", side: int = 1024) -> QPixmap:
        """Return a clean map picture with a one-cell frame and title bar."""
        cell = side / float(W)
        frame = max(1, int(round(cell)))
        title_h = max(1, int(round(cell * 2.0)))
        total_w = side + 2 * frame
        total_h = title_h + side + 2 * frame
        px = QPixmap(total_w, total_h)
        px.fill(QColor("#050913"))
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Title bar above the framed map.
        title_rect = QRectF(0.0, 0.0, float(total_w), float(title_h))
        p.fillRect(title_rect, QColor("#081127"))
        if title:
            font = QFont()
            font.setPixelSize(max(10, int(round(cell * 0.92))))
            font.setBold(True)
            p.setFont(font)
            p.setPen(QColor(theme.TEXT))
            shown = QFontMetrics(font).elidedText(
                str(title), Qt.TextElideMode.ElideRight,
                max(1, total_w - 2 * frame),
            )
            p.drawText(title_rect, int(Qt.AlignmentFlag.AlignCenter), shown)
        p.setPen(QPen(QColor(62, 230, 255, 55), 1.0))
        p.drawLine(QPointF(0.0, float(title_h)), QPointF(float(total_w), float(title_h)))

        # Frame exactly one map cell wide around the map.
        frame_rect = QRectF(0.0, float(title_h), float(total_w),
                            float(total_h - title_h))
        p.fillRect(frame_rect, QColor("#0b1730"))
        p.setPen(QPen(QColor(62, 230, 255, 35), 1.0))
        for i in range(1, W + 2):
            x = i * cell
            if x < total_w:
                p.drawLine(QPointF(x, float(title_h)), QPointF(x, float(total_h)))
            y = title_h + i * cell
            if y < total_h:
                p.drawLine(QPointF(0.0, y), QPointF(float(total_w), y))

        # The map itself.
        p.save()
        p.translate(float(frame), float(title_h + frame))
        self._paint_board_content(p, float(side))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(92, 124, 208, 170), 1.5))
        p.drawRect(QRectF(frame, title_h + frame, side, side))
        p.setPen(QPen(QColor(62, 230, 255, 80), 1.5))
        p.drawRect(QRectF(0.75, title_h + 0.75,
                          total_w - 1.5, total_h - title_h - 1.5))
        p.end()
        return px

    def _render_full(self, side: float, dpr: float) -> QPixmap:
        px = QPixmap(max(1, int(round(side * dpr))), max(1, int(round(side * dpr))))
        px.setDevicePixelRatio(dpr)
        px.fill(QColor("#050913"))
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self._paint_board_content(p, side)
        p.end()
        self._pixmap = px
        self._pix_surface = (round(side, 2), round(dpr, 3))
        self._pix_grid = self._grid_bytes()
        return px

    def _patch_cell(self, gx: int, gy: int, ch: str) -> None:
        rect = self.board_rect()
        side = rect.width()
        dpr = self.devicePixelRatioF()
        surface = (round(side, 2), round(dpr, 3))
        if self._pixmap is None or self._pix_surface != surface:
            self._invalidate()
            return
        cs = side / W
        p = QPainter(self._pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, side, side), side * 0.024, side * 0.024)
        p.setClipPath(clip)
        self._draw_cell(p, gx, gy, ch, cs)
        # Restore grid lines over the repainted cell.
        p.setPen(QPen(QColor(150, 180, 255, 16), 1.0))
        x, y = gx * cs, gy * cs
        for i in (0, 1):
            pos_y = y + i * cs
            p.drawLine(QPointF(x, pos_y), QPointF(x + cs, pos_y))
            p.drawLine(QPointF(x + i * cs, y), QPointF(x + i * cs, y + cs))
        if gx in (7, 8, 15, 16, 23, 24) or gy in (7, 8, 15, 16, 23, 24):
            p.setPen(QPen(QColor(62, 230, 255, 46), 1.0))
            if gx in (7, 15, 23):
                p.drawLine(QPointF(x + cs, y), QPointF(x + cs, y + cs))
            if gy in (7, 15, 23):
                p.drawLine(QPointF(x, y + cs), QPointF(x + cs, y + cs))
        if gx == 31:
            p.drawLine(QPointF(x + cs, y), QPointF(x + cs, y + cs))
        if gy == 31:
            p.drawLine(QPointF(x, y + cs), QPointF(x + cs, y + cs))
        p.end()
        self._pix_grid = self._grid_bytes()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.board_rect()
        side = rect.width()
        dpr = self.devicePixelRatioF()
        surface = (round(side, 2), round(dpr, 3))
        grid_bytes = self._grid_bytes()
        if (self._pixmap is None or self._pix_surface != surface
                or self._pix_grid != grid_bytes
                or self._pixmap.width() != max(1, int(round(side * dpr)))):
            self._render_full(side, dpr)
        # Soft halo behind the board.
        halo = QRectF(rect.x() - 6.0, rect.y() - 6.0, side + 12.0, side + 12.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(62, 230, 255, 26), 6.0))
        p.drawRoundedRect(halo, side * 0.03 + 3.0, side * 0.03 + 3.0)
        p.drawPixmap(rect.topLeft(), self._pixmap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(92, 124, 208, 110), 1.4))
        p.drawRoundedRect(rect, side * 0.024, side * 0.024)

        cs = side / W
        # Locked outer frame overlay: a dim band and an inner cyan guide.
        band = QColor(4, 8, 18, 90)
        p.fillRect(QRectF(rect.x(), rect.y(), side, cs), band)
        p.fillRect(QRectF(rect.x(), rect.bottom() - cs, side, cs), band)
        p.fillRect(QRectF(rect.x(), rect.y() + cs, cs, side - 2 * cs), band)
        p.fillRect(QRectF(rect.right() - cs, rect.y() + cs, cs, side - 2 * cs), band)
        inner = rect.adjusted(cs, cs, -cs, -cs)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(120, 160, 255, 90), 1.2, Qt.PenStyle.DashLine))
        p.drawRect(inner)
        # Tiny corner "wall bolts" make the lock affordance visible without text.
        bolt = max(2.0, cs * 0.22)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(140, 180, 255, 150))
        for bx in (rect.x() + cs * 0.5, rect.right() - cs * 0.5):
            for by in (rect.y() + cs * 0.5, rect.bottom() - cs * 0.5):
                p.drawEllipse(QPointF(bx, by), bolt, bolt)

        if self._issue_cells:
            for gx, gy in self._issue_cells:
                ir = QRectF(rect.x() + gx * cs, rect.y() + gy * cs, cs, cs)
                p.fillRect(ir, QColor(255, 92, 122, 60))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(255, 92, 122, 235), 2.0))
                p.drawRect(ir.adjusted(1.5, 1.5, -1.5, -1.5))

        if self._selection is not None:
            sx0, sy0, sx1, sy1 = self._selection
            sr = QRectF(rect.x() + sx0 * cs, rect.y() + sy0 * cs,
                        (sx1 - sx0 + 1) * cs, (sy1 - sy0 + 1) * cs)
            p.setPen(QPen(QColor(125, 243, 255, 235), 2.0))
            p.setBrush(QColor(62, 230, 255, 38))
            p.drawRect(sr)
            # Bright corner ticks for the marquee.
            tick = max(3.0, cs * 0.45)
            p.setPen(QPen(QColor(220, 252, 255, 255), 2.4))
            for cx, cy, dx, dy in (
                (sr.left(), sr.top(), 1, 1), (sr.right(), sr.top(), -1, 1),
                (sr.left(), sr.bottom(), 1, -1), (sr.right(), sr.bottom(), -1, -1),
            ):
                p.drawLine(QPointF(cx, cy), QPointF(cx + dx * tick, cy))
                p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * tick))

        if self._drag_active and self._drag_source is not None:
            dsx, dsy = self._drag_source
            src_rect = QRectF(rect.x() + dsx * cs, rect.y() + dsy * cs, cs, cs)
            p.setPen(QPen(QColor(255, 196, 86, 230), 2.0, Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 196, 86, 26))
            p.drawRect(src_rect)
            if self._drag_hover is not None and self._drag_char:
                hx, hy = self._drag_hover
                if not is_border_cell(hx, hy):
                    dst_rect = QRectF(rect.x() + hx * cs, rect.y() + hy * cs,
                                      cs, cs)
                    p.setPen(QPen(QColor(125, 243, 255, 235), 2.0))
                    p.setBrush(QColor(62, 230, 255, 28))
                    p.drawRect(dst_rect)
                    if (hx, hy) != (dsx, dsy):
                        p.save()
                        p.setOpacity(0.72)
                        tiles.draw_tile(p, dst_rect.x(), dst_rect.y(), cs,
                                        self._drag_char, t=0.0,
                                        wall_vis=True, exit_open=True)
                        p.restore()

        if (self._hover is not None and not self._read_only
                and not is_border_cell(*self._hover)):
            gx, gy = self._hover
            hr = QRectF(rect.x() + gx * cs, rect.y() + gy * cs, cs, cs)
            p.setPen(QPen(QColor(125, 243, 255, 230), 2.0))
            p.setBrush(QColor(62, 230, 255, 28))
            p.drawRect(hr)
        # Excel-style note marker: red triangle in the cell's top-right corner.
        if self._setting_cells:
            tri = max(5.0, cs * 0.28)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 38, 38, 255))
            for gx, gy in self._setting_cells:
                right = rect.x() + (gx + 1) * cs
                top = rect.y() + gy * cs
                path = QPainterPath()
                path.moveTo(right, top)
                path.lineTo(right - tri, top)
                path.lineTo(right, top + tri)
                path.closeSubpath()
                p.drawPath(path)
        p.end()

    # -- mouse -------------------------------------------------------------
    def _stop_paint(self) -> None:
        self._painting = False

    def mousePressEvent(self, event):
        if self._read_only:
            return
        if self._pending is not None:
            self._flush_pending(as_stroke=False)
            self._stroke_edit = False
        self._cancel_drag()
        cell = self.cell_at(QPointF(event.position()))
        if cell is None:
            super().mousePressEvent(event)
            return
        left = event.button() == Qt.MouseButton.LeftButton
        right = event.button() == Qt.MouseButton.RightButton
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        self._fog_paint_value = None
        if left and (self._selection_mode or shift):
            ax, ay = self._clamp_interior(*cell)
            self._selecting = True
            self._sel_anchor = (ax, ay)
            self._painting = False
            self.set_selection((ax, ay, ax, ay))
        elif left:
            self._mouse_down = True
            x, y = cell
            if self._tile == DENSE_FOG_CHAR:
                # Dense fog is an overlay: it never changes the map row and
                # can be painted over any object, including the outer wall.
                self._stroke_edit = True
                self.edit_started.emit()
                self._fog_paint_value = True
                self._apply_dense_fog_raw(x, y, True)
            else:
                old = self._rows[y][x]
                if not is_border_cell(x, y) and old != ".":
                    # Existing object: it can be dragged to another cell.
                    # A single click with a different brush still overwrites
                    # it after the double-click delay (so dblclick opens its
                    # settings and the object remains untouched).
                    self._drag_source = (x, y)
                    self._drag_char = old
                    self._drag_hover = (x, y)
                    self._drag_active = False
                    if old != self._tile:
                        self._pending = (x, y, self._tile)
                        self._pending_timer.start(
                            max(40, QApplication.doubleClickInterval())
                        )
                else:
                    self._stroke_edit = True
                    self.edit_started.emit()
                    self._painting = True
                    self._paint_char = self._tile
                    self._apply_cell_raw(x, y, self._tile)
        elif right:
            if self._selection_mode:
                self.clear_selection()
            elif self._tile == DENSE_FOG_CHAR:
                self._stroke_edit = True
                self.edit_started.emit()
                self._fog_paint_value = False
                self._apply_dense_fog_raw(cell[0], cell[1], False)
            else:
                self._stroke_edit = True
                self.edit_started.emit()
                self._painting = True
                self._paint_char = "."
                self._apply_cell_raw(cell[0], cell[1], ".")
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = QPointF(event.position())
        cell = self.cell_at(pos)
        if (self._drag_source is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            if cell is not None and cell != self._drag_source:
                if not self._drag_active:
                    self._cancel_pending()
                    self._drag_active = True
                    self._painting = False
                    self._fog_paint_value = None
                self._drag_hover = cell
                self._set_hover(cell)
                self._update_cursor()
                self.update()
                super().mouseMoveEvent(event)
                return
            if not self._drag_active:
                self._set_hover(cell)
                self.update()
                super().mouseMoveEvent(event)
                return
            self._drag_hover = cell
            self._set_hover(cell)
            self._update_cursor()
            self.update()
            super().mouseMoveEvent(event)
            return
        if (self._pending is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            if cell == (self._pending[0], self._pending[1]):
                super().mouseMoveEvent(event)
                return
            # Dragging away starts the deferred paint as one continuous stroke.
            self._flush_pending(as_stroke=True)
        if cell != self._hover:
            self._set_hover(cell)
            self._update_cursor()
            self.update()
        if self._fog_paint_value is not None:
            if cell is not None and not self._read_only:
                self._apply_dense_fog_raw(cell[0], cell[1],
                                          self._fog_paint_value)
        elif self._selecting and self._sel_anchor is not None:
            if cell is not None:
                cx, cy = self._clamp_interior(*cell)
                ax, ay = self._sel_anchor
                self.set_selection((ax, ay, cx, cy))
        elif self._painting and cell is not None and not self._read_only:
            self._apply_cell_raw(cell[0], cell[1], self._paint_char)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        drag_active = self._drag_active
        drag_source = self._drag_source
        self._mouse_down = False
        self._painting = False
        self._fog_paint_value = None
        self._selecting = False
        self._sel_anchor = None
        self._cancel_drag()
        if drag_active and drag_source is not None:
            target = self.cell_at(QPointF(event.position()))
            if (target is not None and target != drag_source
                    and not is_border_cell(*target)
                    and not is_border_cell(*drag_source)):
                self.swap_cells(drag_source[0], drag_source[1],
                                target[0], target[1])
            self._cancel_pending()
            self._stroke_edit = False
            self._update_cursor()
            self.update()
            super().mouseReleaseEvent(event)
            return
        if self._pending is not None and not self._pending_timer.isActive():
            self._flush_pending(as_stroke=False)
        if self._stroke_edit:
            self._stroke_edit = False
            self.edit_finished.emit()
        self._update_cursor()
        self.update()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._read_only:
            return
        if self._tile == DENSE_FOG_CHAR:
            event.accept()
            return
        self._cancel_drag()
        cell = self.cell_at(QPointF(event.position()))
        if cell is None or event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return
        x, y = cell
        if self._pending is not None:
            if (x, y) == (self._pending[0], self._pending[1]):
                # The first click was deferred: discard it, the object stays.
                self._cancel_pending()
                self._mouse_down = False
                self._painting = False
                self._stroke_edit = False
                ch = self._rows[y][x]
                self.cell_double_clicked.emit(x, y, ch)
                event.accept()
                return
            self._flush_pending(as_stroke=False)
            self._stroke_edit = False
        self._mouse_down = False
        self._painting = False
        ch = self._rows[y][x]
        if ch != ".":
            self.cell_double_clicked.emit(x, y, ch)
        event.accept()

    def leaveEvent(self, event):
        self._set_hover(None)
        self._painting = False
        self._fog_paint_value = None
        if self._drag_active:
            self._drag_hover = None
        else:
            self._cancel_drag()
        if self._stroke_edit and self._pending is None:
            self._stroke_edit = False
            self.edit_finished.emit()
        self._update_cursor()
        self.update()
        super().leaveEvent(event)


# ---------------------------------------------------------------------------
# Editor page
# ---------------------------------------------------------------------------
# DEFAULT_EDITOR_HINT = "32×32 · рамка заблокирована"
# EDITOR_MOUSE_HINT = (
#     "ЛКМ — рисовать, ПКМ — стереть. Потяните объект мышью, чтобы "
#     "перенести его (на занятую клетку — поменять местами). "
#     f"Двойной клик по объекту — настроить сообщение или счётчик "
#     f"{object_short_name('X')}."
# )
# EDITOR_MOUSE_HINT_LOCKED = (
#     "ЛКМ — рисовать, ПКМ — стереть. Потяните объект мышью, чтобы "
#     "перенести его (на занятую клетку — поменять местами). "
#     "Двойной клик по объекту — настроить его сообщение."
# )
DEFAULT_EDITOR_HINT = ""
EDITOR_MOUSE_HINT = (
    ""
)
EDITOR_MOUSE_HINT_LOCKED = (
    ""
)


class EditorPage(QWidget):
    back_requested = Signal()
    play_requested = Signal(object, int)  # (list[Level], 0-based index)

    def __init__(self, audio: SoundEngine, parent=None, save=None):
        super().__init__(parent)
        self.audio = audio
        self.save = save
        self.levels: list[Level] = [template_level()]
        self.current = 0
        self._dirty = False
        self._dirty_maps: set[int] = set()
        self.file_path: Path | None = None
        self._syncing = False
        # Clipboard belongs to the editor page, not to a map, so it survives
        # switching maps, loading another pack or navigating to the menu.
        self.clipboard: tuple[str, ...] | None = None
        self.clipboard_settings: dict | None = None
        # Undo/redo history: snapshots of the whole working set (cheap: a few KB).
        self._undo_stack: list[dict] = []
        self._redo_stack: list[dict] = []
        self._edit_snapshot: dict | None = None
        self._in_board_edit = False
        self._title_edit_open = False
        self._max_history = 120
        self._settings_dialog: ObjectSettingsDialog | None = None
        self._level_msg_dialog: LevelMessageDialog | None = None
        self._help_dialog: EditorHelpDialog | None = None

        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setStyleSheet(CARD_STYLE)
        # The page owns the keyboard shortcuts (Ctrl+C/X/V/A, Delete, Esc).
        # Focus is pulled back here whenever the user clicks anything except
        # the title field, so the shortcuts do not interrupt text editing.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 14, 24, 16)
        root.setSpacing(12)

        # ------------------------------------------------------------- header
        header = QHBoxLayout()
        header.setSpacing(10)
        self.btn_back = QPushButton("‹  В меню")
        self.btn_back.setProperty("kind", "back")
        self.btn_back.setFixedHeight(36)
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_back.clicked.connect(self._on_back)
        header.addWidget(self.btn_back)

        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        title = QLabel("Редактор карт")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 21px; font-weight: 800; letter-spacing: 0.2px;"
        )
        tcol.addWidget(title)
        header.addLayout(tcol)
        header.addStretch(1)

        self.btn_open = QPushButton("Открыть…")
        self.btn_open.setProperty("kind", "ghost")
        self.btn_open.setToolTip("Загрузить набор карт из JSON, Python-модуля или текстовой карты")
        self.btn_save = QPushButton("Сохранить…")
        self.btn_save.setProperty("kind", "ghost")
        self.btn_save.setToolTip("Сохранить текущий набор карт в файл")
        self.btn_export = QPushButton("Экспорт…")
        self.btn_export.setProperty("kind", "ghost")
        self.btn_export.setToolTip(f"Экспортировать текущий набор или {LEVEL_COUNT} встроенных карт в JSON / Python")
        self.btn_export.setFixedHeight(36)
        self.btn_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        export_menu = QMenu(self.btn_export)
        export_menu.setStyleSheet(
            f"QMenu {{ background: #101a30; color: {theme.TEXT}; border: 1px solid #233154; "
            "padding: 6px; font-size: 12px; font-weight: 600; }"
            "QMenu::item { padding: 7px 16px; border-radius: 6px; }"
            "QMenu::item:selected { background: rgba(62, 230, 255, 0.18); }"
        )
        self.act_export_set = export_menu.addAction("Текущий набор…")
        self.act_export_set.setToolTip("Сохранить набор в JSON, Python-модуль LEVEL_MAPS или текст")
        self.act_export_builtin = export_menu.addAction(f"Встроенные {LEVEL_COUNT} карт…")
        self.act_export_builtin.setToolTip(f"Выгрузить {LEVEL_COUNT} встроенных карт в JSON или Python-модуль")
        self.act_export_set.triggered.connect(self._on_export_set)
        self.act_export_builtin.triggered.connect(self._on_export_builtin)
        self.btn_export.setMenu(export_menu)
        self.btn_screenshot = QPushButton("Скриншот")
        self.btn_screenshot.setProperty("kind", "ghost")
        self.btn_screenshot.setToolTip(
            "Скопировать игровое поле как изображение в буфер обмена"
        )
        self.btn_screenshot.setFixedHeight(36)
        self.btn_screenshot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_screenshot.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_screenshot.clicked.connect(self._on_screenshot)
        self.btn_help = QPushButton("?")
        self.btn_help.setProperty("kind", "ghost")
        self.btn_help.setFixedWidth(42)
        self.btn_help.setToolTip("Справка по редактору карт")
        for btn in (self.btn_open, self.btn_save, self.btn_export,
                    self.btn_screenshot, self.btn_help):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFixedHeight(36)
            header.addWidget(btn)
        self.btn_open.clicked.connect(self._on_open)
        self.btn_save.clicked.connect(self._on_save)
        self.btn_help.clicked.connect(self._on_editor_help)
        root.addLayout(header)

        # Bar with the path of the currently opened file and a close button.
        self.file_bar = QFrame()
        self.file_bar.setObjectName("fileBar")
        self.file_bar.setStyleSheet(
            "QFrame#fileBar { background: rgba(62, 230, 255, 0.08); "
            "border: 1px solid rgba(62, 230, 255, 0.30); border-radius: 9px; }"
            "QFrame#fileBar QLabel { color: #b9f4ff; font-size: 11px; "
            "font-weight: 600; background: transparent; border: none; }"
        )
        file_row = QHBoxLayout(self.file_bar)
        file_row.setContentsMargins(12, 5, 6, 5)
        file_row.setSpacing(8)
        self.lbl_file_path = QLabel("")
        self.lbl_file_path.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.lbl_file_path.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.btn_close_file = QPushButton("Закрыть файл")
        self.btn_close_file.setProperty("kind", "ghost")
        self.btn_close_file.setToolTip(
            "Закрыть открытый файл и начать с чистой карты"
        )
        self.btn_close_file.setFixedHeight(26)
        self.btn_close_file.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_file.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_close_file.setStyleSheet(
            "padding: 3px 10px; font-size: 11px; border-radius: 7px;"
        )
        self.btn_close_file.clicked.connect(self._on_close_file)
        file_row.addWidget(self.lbl_file_path, 1)
        file_row.addWidget(self.btn_close_file, 0)
        self.file_bar.setVisible(False)
        root.addWidget(self.file_bar)

        # --------------------------------------------------------------- body
        body = QHBoxLayout()
        body.setSpacing(14)

        # Left: palette
        left = QVBoxLayout()
        left.setSpacing(5)
        left.addWidget(_caps("ПАЛИТРА"))
        self.palette = TilePalette("m")
        self.palette.tile_changed.connect(self._on_tile_changed)
        left.addWidget(self.palette)
        left.addSpacing(10)
        self.lbl_tile = _label(f"Кисть: {object_name('m')}", theme.CYAN, 12, 700)
        self.lbl_tile.setWordWrap(True)
        left.addWidget(self.lbl_tile)

        left.addSpacing(15)
        left.addWidget(_caps("ОТОБРАЖЕНИЕ"))
        self.chk_hide_fog = QCheckBox("Скрыть густой туман")
        self.chk_hide_fog.setToolTip(
            "Скрыть полупрозрачный слой густого тумана на поле редактора, "
            "чтобы удобнее редактировать объекты под ним. Сами клетки тумана "
            "сохраняются."
        )
        self.chk_hide_fog.setStyleSheet(
            f"QCheckBox {{ color: {theme.CYAN}; font-size: 12px; font-weight: 700; "
            "spacing: 8px; background-color: rgba(62, 230, 255, 0.10); "
            "border: 1px solid rgba(62, 230, 255, 0.38); border-radius: 9px; "
            "padding: 7px 10px; }"
            f"QCheckBox:hover {{ background-color: rgba(62, 230, 255, 0.18); "
            f"border-color: {theme.CYAN}; }}"
            f"QCheckBox:checked {{ color: {theme.TEXT}; "
            "background-color: rgba(255, 209, 102, 0.16); "
            "border-color: rgba(255, 209, 102, 0.70); }}"
            "QCheckBox::indicator { width: 16px; height: 16px; }"
        )
        self.chk_hide_fog.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_hide_fog.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.chk_hide_fog.toggled.connect(self._on_hide_fog_toggled)
        left.addWidget(self.chk_hide_fog)

        left.addSpacing(15)
        left.addWidget(_caps("ВЫДЕЛЕНИЕ И БУФЕР"))
        compact_btn = (
            "padding: 6px 4px; font-size: 11px; border-radius: 8px;"
        )
        self.btn_select = QPushButton("Выделить")
        self.btn_select.setCheckable(True)
        self.btn_select.setFixedHeight(30)
        self.btn_select.setToolTip("Режим выделения: тяните ЛКМ по полю (или Shift+ЛКМ в обычном режиме)")
        self.btn_select.setStyleSheet(compact_btn)
        self.btn_select.toggled.connect(self._on_select_mode_toggled)
        left.addWidget(self.btn_select)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(6)
        self.btn_copy = QPushButton("Копировать")
        self.btn_copy.setToolTip("Скопировать выделенную область (Ctrl+C)")
        self.btn_cut = QPushButton("Вырезать")
        self.btn_cut.setToolTip("Скопировать выделение и стереть его в пол (Ctrl+X)")
        for btn in (self.btn_copy, self.btn_cut):
            btn.setProperty("kind", "ghost")
            btn.setStyleSheet(compact_btn)
            btn.setFixedHeight(30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            sel_row.addWidget(btn)
        left.addLayout(sel_row)

        paste_row = QHBoxLayout()
        paste_row.setSpacing(6)
        self.btn_paste = QPushButton("Вставить")
        self.btn_paste.setToolTip("Вставить из буфера в левый верхний угол выделения (Ctrl+V)")
        self.btn_match = QPushButton("Снять")
        self.btn_match.setToolTip("Снять выделение (Esc)")
        for btn in (self.btn_paste, self.btn_match):
            btn.setProperty("kind", "ghost")
            btn.setStyleSheet(compact_btn)
            btn.setFixedHeight(30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            paste_row.addWidget(btn)
        left.addLayout(paste_row)

        self.lbl_selection = _label("Выделение: нет  ·  буфер: пуст", theme.DIM, 11, 500)
        self.lbl_selection.setWordWrap(True)
        left.addWidget(self.lbl_selection)

        left.addSpacing(15)
        left.addWidget(_caps("ИСТОРИЯ ИЗМЕНЕНИЙ"))
        undo_row = QHBoxLayout()
        undo_row.setSpacing(6)
        self.btn_undo = QPushButton("↶ Отменить")
        self.btn_undo.setToolTip("Отменить последнее изменение карты (Ctrl+Z)")
        self.btn_redo = QPushButton("↷ Повторить")
        self.btn_redo.setToolTip("Повторить отменённое изменение (Ctrl+Y / Ctrl+Shift+Z)")
        for btn in (self.btn_undo, self.btn_redo):
            btn.setProperty("kind", "ghost")
            btn.setStyleSheet(compact_btn)
            btn.setFixedHeight(30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setEnabled(False)
            undo_row.addWidget(btn)
        self.btn_undo.clicked.connect(self._on_undo_clicked)
        self.btn_redo.clicked.connect(self._on_redo_clicked)
        left.addLayout(undo_row)
        left.addSpacing(2)
        self.lbl_mouse_hint = _label(EDITOR_MOUSE_HINT, theme.MUTED, 10, 500)
        self.lbl_mouse_hint.setWordWrap(True)
        left.addWidget(self.lbl_mouse_hint)
        self.lbl_sub = QLabel(DEFAULT_EDITOR_HINT)
        self.lbl_sub.setWordWrap(True)
        self.lbl_sub.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; font-weight: 500;")
        left.addWidget(self.lbl_sub)
        left.addStretch(1)
        self.lbl_cell_coords = QLabel("Клетка: —")
        self.lbl_cell_coords.setFixedHeight(32)
        self.lbl_cell_coords.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.lbl_cell_coords.setStyleSheet(
            f"color: {theme.CYAN}; background: rgba(62, 230, 255, 0.08); "
            f"border: 1px solid rgba(62, 230, 255, 0.30); border-radius: 9px; "
            f"padding: 0px 10px; font-size: 11px; font-weight: 700;"
        )
        left.addWidget(self.lbl_cell_coords)
        left_holder = QWidget()
        left_holder.setFixedWidth(232)
        left_holder.setLayout(left)
        left_holder.setStyleSheet("background: transparent;")
        body.addWidget(left_holder, 0)

        # Centre: board
        self.board = EditorBoard()
        self.board.set_tile(self.palette.tile)
        self.board.cell_changed.connect(self._on_board_changed)
        self.board.content_changed.connect(self._on_board_content_changed)
        self.board.selection_changed.connect(self._on_selection_changed)
        self.board.edit_started.connect(self._on_board_edit_started)
        self.board.edit_finished.connect(self._on_board_edit_finished)
        self.board.cell_double_clicked.connect(self._on_board_double_click)
        self.board.dense_fog_changed.connect(self._on_dense_fog_changed)
        self.board.cells_swapped.connect(self._on_cells_swapped)
        self.board.hover_cell_changed.connect(self._on_board_hover_changed)
        self.btn_copy.clicked.connect(self._on_copy_clicked)
        self.btn_cut.clicked.connect(self._on_cut_clicked)
        self.btn_paste.clicked.connect(self._on_paste_clicked)
        self.btn_match.clicked.connect(self._on_clear_selection)
        body.addWidget(self.board, 1)

        # Right: inspector
        panel = QFrame()
        panel.setObjectName("panel")
        panel.setFixedWidth(304)
        insp = QVBoxLayout(panel)
        insp.setContentsMargins(16, 14, 16, 14)
        insp.setSpacing(8)

        insp.addWidget(_caps("НАЗВАНИЕ КАРТЫ"))
        self.edit_title = QLineEdit(self.levels[0].title)
        self.edit_title.setStyleSheet(INPUT_STYLE)
        self.edit_title.setMaxLength(64)
        self.edit_title.textEdited.connect(self._on_title_edited)
        insp.addWidget(self.edit_title)

        insp.addSpacing(4)
        insp.addWidget(_caps("ПРОВЕРКА КАРТЫ"))
        self.lbl_status = _label("", theme.GREEN, 13, 700)
        self.lbl_status.setWordWrap(True)
        insp.addWidget(self.lbl_status)
        self.lbl_details = _label("", theme.MUTED, 11, 600)
        self.lbl_details.setWordWrap(True)
        self.lbl_details.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        insp.addWidget(self.lbl_details)
        self.lbl_notes = _label("", theme.AMBER, 11, 600)
        self.lbl_notes.setWordWrap(True)
        insp.addWidget(self.lbl_notes)

        insp.addSpacing(6)
        self.btn_play = QPushButton("▶  Запустить карту")
        self.btn_play.setProperty("kind", "primary")
        self.btn_play.setFixedHeight(46)
        self.btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_play.clicked.connect(self._on_play)
        insp.addWidget(self.btn_play)

        self.btn_play_set = QPushButton("▶  Играть весь набор")
        self.btn_play_set.setProperty("kind", "secondary")
        self.btn_play_set.setFixedHeight(40)
        self.btn_play_set.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_play_set.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_play_set.clicked.connect(self._on_play_set)
        insp.addWidget(self.btn_play_set)

        insp.addSpacing(4)
        insp.addWidget(_caps("СООБЩЕНИЯ УРОВНЯ"))
        self.btn_start_msg = QPushButton("Стартовое сообщение…")
        self.btn_final_msg = QPushButton("Финальное сообщение…")
        for btn in (self.btn_start_msg, self.btn_final_msg):
            btn.setProperty("kind", "ghost")
            btn.setFixedHeight(32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            insp.addWidget(btn)
        macro_example = macro_insert_text("s")
        self.btn_start_msg.setToolTip(
            f"Текст перед стартом уровня (можно с макросами вида {macro_example})"
        )
        self.btn_final_msg.setToolTip(
            f"Текст после завершения уровня (можно с макросами вида {macro_example})"
        )
        self.btn_start_msg.clicked.connect(self._on_edit_start_message)
        self.btn_final_msg.clicked.connect(self._on_edit_final_message)

        insp.addSpacing(4)
        insp.addWidget(_caps("НАБОР КАРТ"))
        self.list_maps = MapListWidget()
        self.list_maps.setStyleSheet(LIST_STYLE)
        self.list_maps.setMinimumHeight(120)
        self.list_maps.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.list_maps.setToolTip("Перетаскивайте карты мышью, чтобы менять их порядок в наборе")
        self.list_maps.currentRowChanged.connect(self._on_select_row)
        self.list_maps.reorder_requested.connect(self._on_list_reorder)
        insp.addWidget(self.list_maps, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_new = QPushButton("＋ Новая")
        self.btn_new.setProperty("kind", "ghost")
        self.btn_dup = QPushButton("Копия")
        self.btn_dup.setProperty("kind", "ghost")
        self.btn_del = QPushButton("Удалить")
        self.btn_del.setProperty("kind", "danger")
        for btn in (self.btn_new, self.btn_dup, self.btn_del):
            btn.setFixedHeight(34)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            row.addWidget(btn)
        self.btn_new.clicked.connect(self._on_new)
        self.btn_dup.clicked.connect(self._on_duplicate)
        self.btn_del.clicked.connect(self._on_delete)
        insp.addLayout(row)

        insp.addSpacing(2)
        insp.addWidget(_caps("ДОБАВИТЬ ИЗ ВСТРОЕННЫХ"))
        self.combo_builtin = QComboBox()
        self.combo_builtin.setStyleSheet(COMBO_STYLE)
        self.combo_builtin.addItem(f"— выбрать карту 1–{LEVEL_COUNT} —", 0)
        for lv in embedded_levels():
            self.combo_builtin.addItem(f"{lv.number:02d} · {lv.title}", lv.number)
        self.combo_builtin.activated.connect(self._on_builtin_picked)
        insp.addWidget(self.combo_builtin)

        body.addWidget(panel, 0)
        root.addLayout(body, 1)

        # Keep keyboard focus on the page (not on buttons/board), but never
        # steal it from the title field or the built-in level combo box.
        for child in self.findChildren(QWidget):
            if not isinstance(child, (QLineEdit, QComboBox)):
                child.installEventFilter(self)
        self.list_maps.viewport().installEventFilter(self)
        # Watch focus loss on the title field to close a title-typing undo step
        # (mouse presses are explicitly ignored for the title field in the filter).
        self.edit_title.installEventFilter(self)

        self._refresh_list()
        self._load_into_ui(0)
        self._refresh_validation()
        self._update_selection_ui()
        self._update_history_ui()
        self.refresh_visibility()

    # ------------------------------------------------------------------ model
    def _take_snapshot(self, *, sync: bool = True) -> dict:
        """Capture the whole working set (levels, selection index, dirty flag)."""
        if sync:
            self._sync_current()
        return {
            "levels": [(lv.title, tuple(lv.rows), lv.settings, lv.version)
                       for lv in self.levels],
            "current": self.current,
            "dirty": self.dirty,
            "dirty_maps": set(self._dirty_maps),
        }

    @staticmethod
    def _same_document(a: dict, b: dict) -> bool:
        return a["levels"] == b["levels"] and a["current"] == b["current"]

    def _push_undo(self, snap: dict) -> None:
        self._undo_stack.append(snap)
        if len(self._undo_stack) > self._max_history:
            del self._undo_stack[0]
        self._redo_stack.clear()
        self._update_history_ui()

    def _commit_page_edit(self, snap: dict) -> bool:
        current = self._take_snapshot()
        if self._same_document(snap, current):
            return False
        self._push_undo(snap)
        return True

    def _update_history_ui(self) -> None:
        if hasattr(self, "btn_undo"):
            self.btn_undo.setEnabled(bool(self._undo_stack))
            self.btn_redo.setEnabled(bool(self._redo_stack))

    def clear_undo_history(self) -> None:
        """Drop the editor's undo/redo history (on application close)."""
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._edit_snapshot = None
        self._in_board_edit = False
        self._update_history_ui()

    def _restore_snapshot(self, snap: dict) -> None:
        self._syncing = True
        self._title_edit_open = False
        self.levels = []
        for i, entry in enumerate(snap["levels"]):
            title, rows = entry[0], entry[1]
            settings = entry[2] if len(entry) >= 3 else LevelSettings()
            version = entry[3] if len(entry) >= 4 else 1
            self.levels.append(Level(number=i + 1, title=title,
                                     rows=tuple(rows), settings=settings,
                                     version=version))
        if not self.levels:
            self.levels = [template_level()]
        self.current = max(0, min(len(self.levels) - 1, int(snap["current"])))
        self.dirty = bool(snap["dirty"])
        self._dirty_maps = set(snap.get("dirty_maps", ()))
        self._refresh_list()
        self._syncing = False
        self._load_into_ui(self.current)
        self._update_selection_ui()
        self._update_history_ui()
        self.lbl_sub.setText(DEFAULT_EDITOR_HINT)

    def undo(self) -> bool:
        """Revert the last map/pack edit; returns True if something was undone."""
        if not self._undo_stack:
            return False
        self._title_edit_open = False
        current = self._take_snapshot()
        snap = self._undo_stack.pop()
        self._redo_stack.append(current)
        self._restore_snapshot(snap)
        return True

    def redo(self) -> bool:
        """Reapply the last undone edit; returns True if something was redone."""
        if not self._redo_stack:
            return False
        self._title_edit_open = False
        current = self._take_snapshot()
        target = self._redo_stack.pop()
        self._undo_stack.append(current)
        self._restore_snapshot(target)
        return True

    def _on_undo_clicked(self) -> None:
        if self.undo():
            self.audio.play("menu_click")
        else:
            self.audio.play("blocked")

    def _on_redo_clicked(self) -> None:
        if self.redo():
            self.audio.play("menu_click")
        else:
            self.audio.play("blocked")

    def _on_board_edit_started(self) -> None:
        if self._syncing or self._in_board_edit:
            return
        self._in_board_edit = True
        self._title_edit_open = False
        self._edit_snapshot = self._take_snapshot()

    def _on_board_edit_finished(self) -> None:
        if not self._in_board_edit:
            return
        self._in_board_edit = False
        snap = self._edit_snapshot
        self._edit_snapshot = None
        if snap is not None:
            self._commit_page_edit(snap)
    def _current_title(self) -> str:
        title = self.edit_title.text().strip()
        return title or f"Карта {self.current + 1}"

    def _draft_from_ui(self) -> Level:
        settings = LevelSettings()
        version = 1
        if self.levels and 0 <= self.current < len(self.levels):
            current = self.levels[self.current]
            settings = current.settings
            version = current.version
        return Level(
            number=self.current + 1,
            title=self._current_title(),
            rows=self.board.rows(),
            settings=settings,
            version=version,
        )

    def _sync_current(self) -> None:
        if not self.levels:
            return
        self.levels[self.current] = self._draft_from_ui()

    def _load_into_ui(self, index: int) -> None:
        if not self.levels:
            return
        index = max(0, min(len(self.levels) - 1, index))
        self._syncing = True
        self.current = index
        lv = self.levels[index]
        self.board.set_rows(lv.rows)
        self.board.set_dense_fog(lv.settings.dense_fog)
        self.edit_title.setText(lv.title)
        self.list_maps.setCurrentRow(index)
        self._syncing = False
        self._refresh_validation()
        self._refresh_level_message_buttons()

    def _refresh_list_item(self, index: int, *, title: str | None = None,
                           error: bool | None = None) -> None:
        item = self.list_maps.item(index)
        if item is None or not (0 <= index < len(self.levels)):
            return
        dirty = index in self._dirty_maps
        if error is None:
            error = bool(item.data(MAP_ERROR_ROLE))
        if title is None:
            title = self.levels[index].title
        item.setData(MAP_DIRTY_ROLE, dirty)
        item.setData(MAP_ERROR_ROLE, bool(error))
        stars = MAP_STAR_PREFIX * (int(dirty) + int(bool(error)))
        item.setText(f"{stars}{index + 1:02d} · {title}")

    def _refresh_list_statuses(self) -> None:
        for i in range(min(self.list_maps.count(), len(self.levels))):
            self._refresh_list_item(i)

    @property
    def dirty(self) -> bool:
        return self._dirty

    @dirty.setter
    def dirty(self, value: bool) -> None:
        self._dirty = bool(value)
        if not self._dirty:
            self._dirty_maps.clear()
            if hasattr(self, "list_maps"):
                self._refresh_list_statuses()

    def _refresh_list(self) -> None:
        self._syncing = True
        try:
            self.list_maps.clear()
            for i, lv in enumerate(self.levels):
                item = QListWidgetItem()
                item.setFlags(item.flags()
                               | Qt.ItemFlag.ItemIsDragEnabled
                               | Qt.ItemFlag.ItemIsDropEnabled)
                self.list_maps.addItem(item)
                error = not validate_level(lv, check_gravity=True).ok
                self._refresh_list_item(i, title=lv.title, error=error)
            if self.levels:
                self.list_maps.setCurrentRow(
                    min(self.current, len(self.levels) - 1)
                )
        finally:
            self._syncing = False

    def _update_list_item(self) -> None:
        self._refresh_list_item(self.current, title=self._current_title())

    def _on_list_reorder(self, source: int, target: int) -> None:
        if self.move_level(source, target):
            self.audio.play("click")

    def _sync_list_order(self, source: int, target: int) -> None:
        """Reorder the visual list items to mirror ``self.levels``."""
        self._syncing = True
        try:
            item = self.list_maps.takeItem(source)
            if item is not None:
                self.list_maps.insertItem(target, item)
            for i in range(self.list_maps.count()):
                if i < len(self.levels):
                    self._refresh_list_item(i, title=self.levels[i].title)
            if self.list_maps.count():
                self.list_maps.setCurrentRow(
                    max(0, min(self.list_maps.count() - 1, self.current))
                )
        finally:
            self._syncing = False

    def _mark_dirty(self) -> None:
        self._dirty = True
        if self.levels and 0 <= self.current < len(self.levels):
            self._dirty_maps.add(self.current)
            self._refresh_list_item(self.current, title=self._current_title())

    def _on_board_changed(self, _x: int, _y: int, _ch: str) -> None:
        if self._syncing:
            return
        self._sync_current()
        self._prune_current_settings()
        self._mark_dirty()
        self._refresh_validation()

    def _on_dense_fog_changed(self, x: int, y: int, present: bool) -> None:
        if self._syncing or not self.levels:
            return
        self._sync_current()
        lv = self.levels[self.current]
        settings = lv.settings.with_dense_fog(x, y, present)
        if settings == lv.settings:
            return
        self.levels[self.current] = Level(lv.number, lv.title, lv.rows,
                                          settings, lv.version)
        self._mark_dirty()
        self._update_fog_checkbox_visibility()
        self._refresh_validation()

    @staticmethod
    def _swap_cell_settings(settings: LevelSettings,
                            a: tuple[int, int],
                            b: tuple[int, int]) -> LevelSettings:
        messages = settings.message_map()
        min_masks = settings.min_masks_map()
        extra_moves = settings.extra_moves_map()
        teleports = {(x, y): (tid, only)
                     for x, y, tid, only in settings.teleports}
        device_ids = settings.device_id_map()
        fog = settings.dense_fog_set()

        def swap(mapping: dict) -> None:
            va = mapping.pop(a, None)
            vb = mapping.pop(b, None)
            if va is not None:
                mapping[b] = va
            if vb is not None:
                mapping[a] = vb

        swap(messages)
        swap(min_masks)
        swap(extra_moves)
        swap(teleports)
        swap(device_ids)
        a_fog = a in fog
        b_fog = b in fog
        if a_fog != b_fog:
            if a_fog:
                fog.discard(a)
                fog.add(b)
            else:
                fog.discard(b)
                fog.add(a)
        return LevelSettings(
            messages=tuple((x, y, text)
                           for (x, y), text in sorted(messages.items())),
            min_masks=tuple((x, y, count)
                            for (x, y), count in sorted(min_masks.items())),
            extra_moves=tuple((x, y, moves)
                              for (x, y), moves in sorted(extra_moves.items())),
            teleports=tuple((x, y, tid, only)
                            for (x, y), (tid, only) in sorted(teleports.items())),
            device_ids=tuple((x, y, did)
                             for (x, y), did in sorted(device_ids.items())),
            dense_fog=tuple(sorted(fog)),
            start_message=settings.start_message,
            final_message=settings.final_message,
        )

    def _on_cells_swapped(self, sx: int, sy: int, tx: int, ty: int) -> None:
        if self._syncing or not self.levels:
            return
        self._sync_current()
        lv = self.levels[self.current]
        settings = self._swap_cell_settings(lv.settings, (sx, sy), (tx, ty))
        if settings != lv.settings:
            self.levels[self.current] = Level(lv.number, lv.title, lv.rows,
                                              settings, lv.version)
        self._mark_dirty()
        self._refresh_validation()

    def _on_board_content_changed(self) -> None:
        if self._syncing:
            return
        self._sync_current()
        self._prune_current_settings()
        self._mark_dirty()
        self._refresh_validation()
        self._update_selection_ui()

    def _prune_current_settings(self) -> None:
        """Drop settings whose object was overwritten, moved or erased."""
        if not self.levels or not (0 <= self.current < len(self.levels)):
            return
        rows = self.board.rows()
        lv = self.levels[self.current]
        settings = lv.settings
        for x, y, _text in settings.messages:
            ch = rows[y][x] if 0 <= x < W and 0 <= y < H else "."
            if ch not in MESSAGE_STATIC_CHARS:
                settings = settings.with_message(x, y, None)
        for x, y, _count in settings.min_masks:
            ch = rows[y][x] if 0 <= x < W and 0 <= y < H else "."
            if ch != SURPRISE_CHAR:
                settings = settings.with_min_masks(x, y, None)
        for x, y, _moves in settings.extra_moves:
            ch = rows[y][x] if 0 <= x < W and 0 <= y < H else "."
            if ch != SURPRISE_CHAR:
                settings = settings.with_extra_moves(x, y, None)
        for x, y, _tid, _only in settings.teleports:
            ch = rows[y][x] if 0 <= x < W and 0 <= y < H else "."
            if ch != "P":
                settings = settings.with_teleport(x, y, 0, False)
        for x, y, _did in settings.device_ids:
            ch = rows[y][x] if 0 <= x < W and 0 <= y < H else "."
            if ch not in DEVICE_ID_CHARS:
                settings = settings.with_device_id(x, y, 0)
        if settings != lv.settings:
            self.levels[self.current] = Level(
                lv.number, lv.title, lv.rows, settings, lv.version
            )

    def _on_board_double_click(self, x: int, y: int, ch: str) -> None:
        if self.board.read_only():
            return
        if ch in (".", "T"):
            return
        if ch != SURPRISE_CHAR and ch not in MESSAGE_STATIC_CHARS:
            dialogs.show_warning(
                self, "Настройки объекта",
                "Сообщение можно привязать только к неподвижному объекту.\n"
                "Перемещаемые объекты и щиты для сообщения недоступны.",
            )
            return
        self.open_object_settings(x, y)

    def open_object_settings(self, x: int, y: int) -> ObjectSettingsDialog | None:
        """Open the per-cell settings dialog (double click in the editor)."""
        self._sync_current()
        if not (0 <= x < W and 0 <= y < H) or not self.levels:
            return None
        lv = self.levels[self.current]
        ch = lv.rows[y][x]
        if ch == ".":
            return None
        if ch != SURPRISE_CHAR and ch not in MESSAGE_STATIC_CHARS:
            return None
        if self._settings_dialog is not None:
            try:
                self._settings_dialog.close()
                self._settings_dialog.deleteLater()
            except RuntimeError:
                pass
            self._settings_dialog = None
        total_masks = sum(row.count("m") for row in lv.rows)
        teleport_cells = []
        if ch == "P":
            for py in range(H):
                for px in range(W):
                    if lv.rows[py][px] == "P":
                        tid, only = lv.settings.teleport_at(px, py)
                        teleport_cells.append((px, py, tid, only))
        dlg = ObjectSettingsDialog(x, y, ch, lv.settings, total_masks, self,
                                   teleport_cells=teleport_cells)
        dlg.accepted.connect(lambda d=dlg: self._apply_object_dialog(d))
        dlg.finished.connect(lambda _result, d=dlg: self._clear_settings_dialog(d))
        self._settings_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def _clear_settings_dialog(self, dlg) -> None:
        if self._settings_dialog is dlg:
            self._settings_dialog = None
            self.setFocus()

    def _on_edit_start_message(self) -> None:
        self.open_level_message_dialog("start")

    def _on_edit_final_message(self) -> None:
        self.open_level_message_dialog("final")

    def open_level_message_dialog(self, kind: str) -> LevelMessageDialog | None:
        """Open the dialog for the map's start or final message."""
        self._sync_current()
        if not self.levels or kind not in ("start", "final"):
            return None
        if self._level_msg_dialog is not None:
            try:
                self._level_msg_dialog.close()
                self._level_msg_dialog.deleteLater()
            except RuntimeError:
                pass
            self._level_msg_dialog = None
        lv = self.levels[self.current]
        text = (lv.settings.start_message if kind == "start"
                else lv.settings.final_message)
        dlg = LevelMessageDialog(kind, text, self)
        dlg.accepted.connect(lambda d=dlg: self._apply_level_msg_dialog(d))
        dlg.finished.connect(
            lambda _result, d=dlg: self._clear_level_msg_dialog(d)
        )
        self._level_msg_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def _clear_level_msg_dialog(self, dlg) -> None:
        if self._level_msg_dialog is dlg:
            self._level_msg_dialog = None
            self.setFocus()

    def _apply_level_msg_dialog(self, dlg: LevelMessageDialog) -> None:
        self.edit_level_message(dlg.kind, dlg.text())

    def edit_level_message(self, kind: str, text: str | None) -> bool:
        """Set/clear the per-level start/final message as one undo step."""
        if not self.levels or kind not in ("start", "final"):
            return False
        snap = self._take_snapshot()
        self._title_edit_open = False
        lv = self.levels[self.current]
        if kind == "start":
            settings = lv.settings.with_start_message(text)
        else:
            settings = lv.settings.with_final_message(text)
        if settings == lv.settings:
            return False
        self.levels[self.current] = Level(lv.number, lv.title, lv.rows,
                                          settings, lv.version)
        self._mark_dirty()
        self._refresh_validation()
        self._refresh_level_message_buttons()
        self._commit_page_edit(snap)
        return True

    def _refresh_level_message_buttons(self) -> None:
        if not hasattr(self, "btn_start_msg"):
            return
        settings = (self.levels[self.current].settings
                    if self.levels and 0 <= self.current < len(self.levels)
                    else LevelSettings())
        self.btn_start_msg.setText(
            "Стартовое сообщение  ✓" if settings.start_message
            else "Стартовое сообщение…"
        )
        self.btn_final_msg.setText(
            "Финальное сообщение  ✓" if settings.final_message
            else "Финальное сообщение…"
        )

    def _apply_object_dialog(self, dlg: ObjectSettingsDialog) -> None:
        message, count = dlg.values()
        if dlg.char == SURPRISE_CHAR:
            self.edit_object_settings(dlg.x, dlg.y, message=message,
                                      min_masks=count,
                                      extra_moves=dlg.extra_moves_value())
        elif dlg.char == "P":
            tid, only = dlg.teleport_values()
            self.edit_object_settings(dlg.x, dlg.y, message=message,
                                      teleport_id=tid, entry_only=only)
        elif dlg.char in DEVICE_ID_CHARS:
            self.edit_object_settings(dlg.x, dlg.y, message=message,
                                      device_id=dlg.device_id_value())
        else:
            self.edit_object_settings(dlg.x, dlg.y, message=message)

    def edit_object_settings(self, x: int, y: int, *, message=_UNSET,
                             min_masks=_UNSET, extra_moves=_UNSET,
                             teleport_id=_UNSET, entry_only=_UNSET,
                             device_id=_UNSET) -> bool:
        """Set/clear a cell's popup message and/or Surprise settings.

        Implemented as one undo step.  Returns False when nothing changed or
        the target cell cannot carry the requested property.
        """
        if not self.levels or not (0 <= x < W and 0 <= y < H):
            return False
        snap = self._take_snapshot()
        self._title_edit_open = False
        lv = self.levels[self.current]
        ch = lv.rows[y][x]
        settings = lv.settings
        if message is not _UNSET:
            text = "" if message is None else str(message).strip()
            if text and ch not in MESSAGE_STATIC_CHARS:
                return False
            settings = settings.with_message(x, y, text)
        if min_masks is not _UNSET:
            try:
                count = 0 if min_masks is None else int(min_masks)
            except (TypeError, ValueError):
                count = 0
            if count > 0 and ch != SURPRISE_CHAR:
                return False
            settings = settings.with_min_masks(x, y, count)
        if extra_moves is not _UNSET:
            try:
                moves = 0 if extra_moves is None else int(extra_moves)
            except (TypeError, ValueError):
                moves = 0
            if moves != 0 and ch != SURPRISE_CHAR:
                return False
            settings = settings.with_extra_moves(x, y, moves)
        if teleport_id is not _UNSET or entry_only is not _UNSET:
            old_id, old_only = settings.teleport_at(x, y)
            if teleport_id is _UNSET:
                new_id = old_id
            else:
                try:
                    new_id = max(0, int(teleport_id or 0))
                except (TypeError, ValueError):
                    new_id = 0
            new_only = old_only if entry_only is _UNSET else bool(entry_only)
            if (new_id > 0 or new_only) and ch != "P":
                return False
            if new_only and ch == "P":
                for py in range(H):
                    for px in range(W):
                        if (px, py) == (x, y) or lv.rows[py][px] != "P":
                            continue
                        otid, oonly = settings.teleport_at(px, py)
                        if otid == new_id and oonly:
                            return False
            settings = settings.with_teleport(x, y, new_id, new_only)
        if device_id is not _UNSET:
            try:
                new_did = max(0, int(device_id or 0))
            except (TypeError, ValueError):
                new_did = 0
            if new_did > 0 and ch not in DEVICE_ID_CHARS:
                return False
            if ch in DEVICE_ID_CHARS:
                settings = settings.with_device_id(x, y, new_did)
        if settings == lv.settings:
            return False
        self.levels[self.current] = Level(lv.number, lv.title, lv.rows,
                                          settings, lv.version)
        self._mark_dirty()
        self._refresh_validation()
        self._commit_page_edit(snap)
        return True

    def _on_board_hover_changed(self, cell) -> None:
        if not hasattr(self, "lbl_cell_coords"):
            return
        if cell is None:
            self.lbl_cell_coords.setText("Клетка: —")
            return
        x, y = cell
        self.lbl_cell_coords.setText(f"Клетка: ({int(x) + 1}, {int(y) + 1})")

    def _on_selection_changed(self) -> None:
        self._update_selection_ui()

    def _update_selection_ui(self) -> None:
        sel = self.board.selection()
        if sel is None:
            sel_text = "нет"
        else:
            x0, y0, x1, y1 = sel
            sel_text = f"{x1 - x0 + 1}×{y1 - y0 + 1} @ {x0},{y0}"
        if self.clipboard:
            clip_text = f"{len(self.clipboard[0])}×{len(self.clipboard)}"
        else:
            clip_text = "пуст"
        if hasattr(self, "lbl_selection"):
            self.lbl_selection.setText(f"Выделение: {sel_text}  ·  буфер: {clip_text}")
        if hasattr(self, "btn_copy"):
            self.btn_copy.setEnabled(sel is not None)
            self.btn_cut.setEnabled(sel is not None)
            self.btn_paste.setEnabled(bool(self.clipboard))
            self.btn_match.setEnabled(sel is not None)

    def _on_hide_fog_toggled(self, hidden: bool) -> None:
        self.board.set_fog_hidden(bool(hidden))
        self.audio.play("menu_click")

    def _on_select_mode_toggled(self, on: bool) -> None:
        self.board.set_selection_mode(bool(on))
        self.btn_select.setStyleSheet(
            "padding: 6px 4px; font-size: 11px; border-radius: 8px;"
            + (" background: rgba(62, 230, 255, 0.24); border-color: #3ee6ff;"
               if on else "")
        )
        self.audio.play("menu_click")

    def _on_clear_selection(self) -> None:
        self.clear_selection()
        self.audio.play("menu_click")

    def _on_delete_selection(self) -> None:
        if self.board.erase_selection():
            self.audio.play("menu_click")

    # ------------------------------------------------------- selection/clipboard
    @staticmethod
    def _rect_contains(rect: tuple[int, int, int, int], x: int, y: int) -> bool:
        x0, y0, x1, y1 = rect
        return x0 <= x <= x1 and y0 <= y <= y1

    @classmethod
    def _settings_in_rect(cls, settings: LevelSettings,
                          rect: tuple[int, int, int, int]) -> dict:
        """Copy all per-cell settings inside ``rect`` as relative offsets."""
        x0, y0, _x1, _y1 = rect
        messages: dict[tuple[int, int], str] = {}
        min_masks: dict[tuple[int, int], int] = {}
        extra_moves: dict[tuple[int, int], int] = {}
        teleports: dict[tuple[int, int], tuple[int, bool]] = {}
        device_ids: dict[tuple[int, int], int] = {}
        dense_fog: set[tuple[int, int]] = set()
        for x, y, text in settings.messages:
            if cls._rect_contains(rect, x, y):
                messages[(x - x0, y - y0)] = text
        for x, y, count in settings.min_masks:
            if cls._rect_contains(rect, x, y):
                min_masks[(x - x0, y - y0)] = count
        for x, y, moves in settings.extra_moves:
            if cls._rect_contains(rect, x, y):
                extra_moves[(x - x0, y - y0)] = moves
        for x, y, tid, only in settings.teleports:
            if cls._rect_contains(rect, x, y):
                teleports[(x - x0, y - y0)] = (tid, only)
        for x, y, did in settings.device_ids:
            if cls._rect_contains(rect, x, y):
                device_ids[(x - x0, y - y0)] = did
        for x, y in settings.dense_fog:
            if cls._rect_contains(rect, x, y):
                dense_fog.add((x - x0, y - y0))
        return {
            "messages": messages,
            "min_masks": min_masks,
            "extra_moves": extra_moves,
            "teleports": teleports,
            "device_ids": device_ids,
            "dense_fog": dense_fog,
        }

    @classmethod
    def _settings_without_rect(cls, settings: LevelSettings,
                               rect: tuple[int, int, int, int]) -> LevelSettings:
        outside = lambda x, y: not cls._rect_contains(rect, x, y)
        return LevelSettings(
            messages=tuple((x, y, text) for x, y, text in settings.messages
                           if outside(x, y)),
            min_masks=tuple((x, y, count) for x, y, count in settings.min_masks
                            if outside(x, y)),
            extra_moves=tuple((x, y, moves) for x, y, moves in settings.extra_moves
                              if outside(x, y)),
            teleports=tuple((x, y, tid, only)
                            for x, y, tid, only in settings.teleports
                            if outside(x, y)),
            device_ids=tuple((x, y, did)
                             for x, y, did in settings.device_ids
                             if outside(x, y)),
            dense_fog=tuple((x, y) for x, y in settings.dense_fog
                            if outside(x, y)),
            start_message=settings.start_message,
            final_message=settings.final_message,
        )

    @staticmethod
    def _settings_after_paste(settings: LevelSettings, accepted, clip: dict) -> LevelSettings:
        """Replace destination-cell settings with the copied source settings."""
        messages = settings.message_map()
        min_masks = settings.min_masks_map()
        extra_moves = settings.extra_moves_map()
        teleports = {(x, y): (tid, only)
                     for x, y, tid, only in settings.teleports}
        device_ids = settings.device_id_map()
        dense_fog = settings.dense_fog_set()
        clip_messages = clip.get("messages", {})
        clip_min_masks = clip.get("min_masks", {})
        clip_extra_moves = clip.get("extra_moves", {})
        clip_teleports = clip.get("teleports", {})
        clip_device_ids = clip.get("device_ids", {})
        clip_fog = clip.get("dense_fog", set())
        for tx, ty, dx, dy, _ch in accepted:
            dest = (tx, ty)
            src = (dx, dy)
            messages.pop(dest, None)
            min_masks.pop(dest, None)
            extra_moves.pop(dest, None)
            teleports.pop(dest, None)
            device_ids.pop(dest, None)
            dense_fog.discard(dest)
            if src in clip_messages:
                messages[dest] = clip_messages[src]
            if src in clip_min_masks:
                min_masks[dest] = clip_min_masks[src]
            if src in clip_extra_moves:
                extra_moves[dest] = clip_extra_moves[src]
            if src in clip_teleports:
                teleports[dest] = clip_teleports[src]
            if src in clip_device_ids:
                device_ids[dest] = clip_device_ids[src]
            if src in clip_fog:
                dense_fog.add(dest)
        return LevelSettings(
            messages=tuple((x, y, text) for (x, y), text in sorted(messages.items())),
            min_masks=tuple((x, y, count) for (x, y), count in sorted(min_masks.items())),
            extra_moves=tuple((x, y, moves)
                              for (x, y), moves in sorted(extra_moves.items())),
            teleports=tuple((x, y, tid, only)
                            for (x, y), (tid, only) in sorted(teleports.items())),
            device_ids=tuple((x, y, did)
                             for (x, y), did in sorted(device_ids.items())),
            dense_fog=tuple(sorted(dense_fog)),
            start_message=settings.start_message,
            final_message=settings.final_message,
        )

    def copy_selection(self) -> bool:
        """Copy the selected interior rectangle and its settings into the clipboard."""
        self._sync_current()
        block = self.board.selection_rows()
        rect = self.board.selection()
        if not block or rect is None:
            return False
        self.clipboard = tuple(block)
        lv = self.levels[self.current]
        self.clipboard_settings = self._settings_in_rect(lv.settings, rect)
        self._update_selection_ui()
        return True

    def cut_selection(self) -> bool:
        """Copy the selection, then erase its tiles, fog and settings to floor."""
        rect = self.board.selection()
        if rect is None or not self.copy_selection():
            return False
        snap = self._take_snapshot()
        self._title_edit_open = False
        x0, y0, x1, y1 = rect
        block = tuple("." * (x1 - x0 + 1) for _ in range(y1 - y0 + 1))
        self.board.apply_block_data(block, x0, y0, fog_cells=set(), emit=False)
        lv = self.levels[self.current]
        settings = self._settings_without_rect(lv.settings, rect)
        self.levels[self.current] = Level(lv.number, lv.title,
                                          self.board.rows(), settings,
                                          lv.version)
        self._mark_dirty()
        self._refresh_validation()
        self._update_selection_ui()
        self._commit_page_edit(snap)
        return True

    def paste_clipboard(self) -> bool:
        """Paste the clipboard (tiles, dense fog and settings) at the selection."""
        if not self.clipboard:
            return False
        self._sync_current()
        sel = self.board.selection()
        if sel is not None:
            x0, y0 = sel[0], sel[1]
        elif self.board._hover is not None:
            hx, hy = self.board._hover
            x0, y0 = self.board._clamp_interior(hx, hy)
        else:
            w = len(self.clipboard[0])
            h = len(self.clipboard)
            x0 = max(1, (W - w) // 2)
            y0 = max(1, (H - h) // 2)
        x0, y0 = self.board._clamp_interior(x0, y0)
        clip = self.clipboard_settings or {
            "messages": {}, "min_masks": {}, "extra_moves": {},
            "teleports": {}, "device_ids": {}, "dense_fog": set(),
        }
        snap = self._take_snapshot()
        self._title_edit_open = False
        rect, accepted = self.board.apply_block_data(
            self.clipboard, x0, y0,
            fog_cells=clip.get("dense_fog", set()), emit=False,
        )
        if rect is None:
            return False
        lv = self.levels[self.current]
        settings = self._settings_after_paste(lv.settings, accepted, clip)
        self.levels[self.current] = Level(lv.number, lv.title,
                                          self.board.rows(), settings,
                                          lv.version)
        self.board.set_selection(rect)
        self._mark_dirty()
        self._refresh_validation()
        self._update_selection_ui()
        self._commit_page_edit(snap)
        return True

    def select_all_interior(self) -> None:
        self.board.set_selection((1, 1, W - 2, H - 2))

    def clear_selection(self) -> None:
        self.board.clear_selection()

    def _on_copy_clicked(self) -> None:
        if self.copy_selection():
            self.audio.play("menu_click")

    def _on_cut_clicked(self) -> None:
        if self.cut_selection():
            self.audio.play("menu_click")

    def _on_paste_clicked(self) -> None:
        if self.paste_clipboard():
            self.audio.play("menu_click")

    def _on_screenshot(self) -> None:
        self._sync_current()
        title = ""
        if self.levels and 0 <= self.current < len(self.levels):
            title = self.levels[self.current].title
        pixmap = self.board.screenshot_pixmap(title=title)
        clipboard = QApplication.clipboard()
        if clipboard is not None and not pixmap.isNull():
            clipboard.setPixmap(pixmap)
            self.audio.play("menu_click")

    def _on_editor_help(self) -> None:
        self.audio.play("menu_click")
        self.open_editor_help()

    def _clear_help_dialog(self, dlg) -> None:
        if self._help_dialog is dlg:
            self._help_dialog = None
        self.setFocus()

    def open_editor_help(self) -> EditorHelpDialog:
        if self._help_dialog is not None:
            try:
                self._help_dialog.close()
                self._help_dialog.deleteLater()
            except RuntimeError:
                pass
            self._help_dialog = None
        dlg = EditorHelpDialog(new_objects_visible(self.save), self)
        dlg.finished.connect(lambda _r, d=dlg: self._clear_help_dialog(d))
        self._help_dialog = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        return dlg

    def showEvent(self, event):
        self.refresh_visibility()
        super().showEvent(event)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress and obj is not self.edit_title:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        elif event.type() == QEvent.Type.FocusOut and obj is self.edit_title:
            self._title_edit_open = False
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        key = event.key()
        if event.matches(QKeySequence.StandardKey.Save):
            self._on_save()
            event.accept()
            return
        if event.matches(QKeySequence.StandardKey.Undo) and not shift:
            if self.undo():
                event.accept()
                return
        elif (event.matches(QKeySequence.StandardKey.Redo)
              or (ctrl and key == Qt.Key.Key_Y)
              or (ctrl and shift and key == Qt.Key.Key_Z)):
            if self.redo():
                event.accept()
                return
        if event.matches(QKeySequence.StandardKey.Copy):
            if self.copy_selection():
                event.accept()
                return
        elif event.matches(QKeySequence.StandardKey.Cut):
            if self.cut_selection():
                event.accept()
                return
        elif event.matches(QKeySequence.StandardKey.Paste):
            if self.paste_clipboard():
                event.accept()
                return
        elif event.matches(QKeySequence.StandardKey.SelectAll):
            self.select_all_interior()
            event.accept()
            return
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._on_delete_selection()
            event.accept()
            return
        elif event.key() == Qt.Key.Key_Escape:
            if self.btn_select.isChecked():
                self.btn_select.setChecked(False)
            self.clear_selection()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_title_edited(self, _text: str) -> None:
        if self._syncing:
            return
        if not self._title_edit_open:
            # self.levels still holds the old title here, so the snapshot is taken
            # without syncing the title field; the whole typing burst is one step.
            self._push_undo(self._take_snapshot(sync=False))
            self._title_edit_open = True
        self._sync_current()
        self._mark_dirty()
        self._update_list_item()

    def _on_tile_changed(self, ch: str) -> None:
        if ch not in self.palette.order():
            return
        self.board.set_tile(ch)
        if ch == DENSE_FOG_CHAR and self.chk_hide_fog.isChecked():
            self.chk_hide_fog.setChecked(False)
        self.lbl_tile.setText(f"Кисть: {object_name(ch, ch)}")
        self.audio.play("menu_click")

    def _completed_builtin_levels(self) -> list[Level]:
        if self.save is None:
            return []
        return [lv for lv in embedded_levels()
                if self.save.is_completed(lv.number)]

    def _completed_hard_levels(self) -> list[Level]:
        if self.save is None:
            return []
        return [lv for number, lv in sorted(hard_levels().items())
                if self.save.is_hard_completed(number)]

    def _builtin_add_levels(self) -> list[tuple[Level, bool]]:
        """Return ``(level, hard)`` entries available in the add picker."""
        if show_all_levels():
            hard = hard_levels()
            available: list[tuple[Level, bool]] = []
            for lv in embedded_levels():
                available.append((lv, False))
                hard_lv = hard.get(lv.number)
                if hard_lv is not None:
                    available.append((hard_lv, True))
            return available
        available = [(lv, False) for lv in self._completed_builtin_levels()]
        available.extend((lv, True) for lv in self._completed_hard_levels())
        return available

    def _refresh_builtin_combo(self) -> None:
        if not hasattr(self, "combo_builtin"):
            return
        completed = self._completed_builtin_levels()
        available = self._builtin_add_levels()
        show_all = show_all_levels()
        self.combo_builtin.blockSignals(True)
        self.combo_builtin.clear()
        if available:
            placeholder = (f"— выбрать карту 1–{LEVEL_COUNT} —"
                           if show_all else "— выбрать пройденную карту —")
            self.combo_builtin.addItem(placeholder, 0)
            for lv, hard in available:
                label = f"{lv.number:02d} · {lv.title}"
                if hard:
                    label += " ★ усложнённый"
                self.combo_builtin.addItem(label, lv.number)
                if hard:
                    self.combo_builtin.setItemData(
                        self.combo_builtin.count() - 1, True, BUILTIN_HARD_ROLE
                    )
        else:
            self.combo_builtin.addItem("— нет пройденных карт —", 0)
        self.combo_builtin.setEnabled(bool(available))
        self.combo_builtin.blockSignals(False)
        if hasattr(self, "act_export_builtin"):
            self.act_export_builtin.setEnabled(bool(completed))

    def refresh_visibility(self) -> None:
        """Show/hide the new objects based on progress and config flag."""
        if not hasattr(self, "palette"):
            return
        visible = new_objects_visible(self.save)
        order = (PALETTE_ORDER if visible else
                 tuple(ch for ch in PALETTE_ORDER
                       if ch not in NEW_OBJECT_CHARS))
        self.palette.set_order(order)
        tile = self.palette.tile
        self.board.set_tile(tile)
        self.lbl_tile.setText(f"Кисть: {object_name(tile, tile)}")
        self._update_fog_checkbox_visibility()
        self._refresh_builtin_combo()
        if hasattr(self, "lbl_mouse_hint"):
            self.lbl_mouse_hint.setText(
                EDITOR_MOUSE_HINT if visible else EDITOR_MOUSE_HINT_LOCKED
            )

    def _update_fog_checkbox_visibility(self) -> None:
        """Hide «Скрыть густой туман» with locked new objects, unless this map has fog."""
        if not hasattr(self, "chk_hide_fog"):
            return
        allowed = new_objects_visible(self.save)
        has_fog = bool(self.board.dense_fog()) if hasattr(self, "board") else False
        if (not has_fog and self.levels
                and 0 <= self.current < len(self.levels)):
            has_fog = bool(self.levels[self.current].settings.dense_fog)
        show = bool(allowed or has_fog)
        self.chk_hide_fog.setVisible(show)
        if not show and self.chk_hide_fog.isChecked():
            self.chk_hide_fog.blockSignals(True)
            self.chk_hide_fog.setChecked(False)
            self.chk_hide_fog.blockSignals(False)
            self.board.set_fog_hidden(False)

    def _refresh_validation(self) -> None:
        lv = self._draft_from_ui()
        self._update_fog_checkbox_visibility()
        problems = gravity_support_problems(lv.rows)
        self.board.set_issue_cells([(x, y) for x, y, _msg in problems])
        self.board.set_setting_cells(lv.settings.configured_cells())
        v: Validation = validate_level(lv, check_gravity=True)
        self._refresh_list_item(self.current, title=self._current_title(),
                                error=not v.ok)
        c = v.counts
        if v.ok:
            self.lbl_status.setText("✓ Карта корректна — можно играть")
            self.lbl_status.setStyleSheet(f"color: {theme.GREEN}; font-size: 13px; font-weight: 700; background: transparent; border: none;")
        else:
            n = len(v.errors)
            word = "ошибка" if n == 1 else ("ошибки" if n < 5 else "ошибок")
            self.lbl_status.setText(f"✕ {n} {word} — запуск недоступен")
            self.lbl_status.setStyleSheet(f"color: {theme.RED}; font-size: 13px; font-weight: 700; background: transparent; border: none;")
        self.lbl_details.setText(
            f"Маски: {c.get('m', 0)}  ·  Выходы: {c.get('G', 0)}  ·  Фрагменты: {c.get('t', 0)}\n"
            f"Щит A: {c.get('A', 0)}  ·  Щит B: {c.get('B', 0)}  ·  "
            f"Телепорты T: {c.get('T', 0)}  ·  P: {c.get('P', 0)}"
        )
        notes: list[str] = []
        if v.errors:
            notes.extend("• " + e for e in v.errors[:3])
            if len(v.errors) > 3:
                notes.append(f"• …и ещё {len(v.errors) - 3}")
        notes.extend("• " + w for w in v.warnings)
        self.lbl_notes.setText("\n".join(notes))
        self.lbl_notes.setVisible(bool(notes))
        self.lbl_notes.setStyleSheet(
            f"color: {theme.AMBER if not v.errors else theme.RED}; font-size: 11px; "
            "font-weight: 600; background: transparent; border: none;"
        )
        self.btn_play.setEnabled(v.ok)
        self.btn_play_set.setEnabled(bool(self.levels))

    def _all_levels(self) -> list[Level]:
        self._sync_current()
        return renumber(self.levels)

    def validation_of(self, index: int) -> Validation:
        if index == self.current:
            return validate_level(self._draft_from_ui(), check_gravity=True)
        return validate_level(self.levels[index], check_gravity=True)

    # ------------------------------------------------------------------ public API
    def _set_file_path(self, path: str | Path | None) -> None:
        self.file_path = Path(path).resolve() if path is not None else None
        self._refresh_file_bar()

    def _refresh_file_bar(self) -> None:
        if not hasattr(self, "file_bar"):
            return
        path = self.file_path
        if path is None:
            self.file_bar.setVisible(False)
            self.lbl_file_path.setText("")
            self.lbl_file_path.setToolTip("")
            if hasattr(self, "btn_save"):
                self.btn_save.setText("Сохранить…")
                self.btn_save.setToolTip("Сохранить текущий набор карт в файл")
            return
        self.lbl_file_path.setText(f"Открыт файл:  {path}")
        self.lbl_file_path.setToolTip(str(path))
        self.file_bar.setVisible(True)
        if hasattr(self, "btn_save"):
            self.btn_save.setText("Сохранить")
            self.btn_save.setToolTip(f"Сохранить изменения в {path.name}")

    def set_pack(self, levels, index: int = 0, source: str = "", *,
                 file_path: str | Path | None = None,
                 record: bool = True) -> None:
        """Replace the working set (e.g. after loading a file or from generator).

        By default the previous working set is put on the undo stack, so an
        accidental load can be rolled back.
        """
        snap = self._take_snapshot() if record else None
        self._title_edit_open = False
        lvls = renumber([Level(number=i + 1, title=lv.title,
                               rows=enforce_border_walls(lv.rows),
                               settings=lv.settings, version=lv.version)
                         for i, lv in enumerate(levels)])
        if not lvls:
            lvls = [template_level()]
            lvls[0] = Level(1, lvls[0].title, enforce_border_walls(lvls[0].rows))
        self.levels = lvls
        self.current = max(0, min(len(lvls) - 1, int(index)))
        self._dirty = False
        self._dirty_maps.clear()
        self._set_file_path(file_path)
        self._refresh_list()
        self._load_into_ui(self.current)
        # if source:
        #     self.lbl_sub.setText(f"Загружено: {source}")
        # else:
        #     self.lbl_sub.setText(DEFAULT_EDITOR_HINT)
        self._update_selection_ui()
        if snap is not None:
            self._commit_page_edit(snap)
        self._update_history_ui()

    def apply_game_layouts(self, changes) -> bool:
        """Apply object layouts edited in-game back to the editor (one undo step)."""
        if not self.levels or not changes:
            return False
        snap = self._take_snapshot()
        self._title_edit_open = False
        updated = False
        target_index = self.current
        for change in changes:
            try:
                number = int(change.get("level_number", 0))
            except (AttributeError, TypeError, ValueError):
                continue
            if not (1 <= number <= len(self.levels)):
                continue
            idx = number - 1
            lv = self.levels[idx]
            raw_rows = change.get("rows", lv.rows)
            rows = tuple(str(r) for r in raw_rows)
            if len(rows) != H or any(len(r) != W for r in rows):
                continue
            rows = enforce_border_walls(rows)
            settings = change.get("settings")
            if not isinstance(settings, LevelSettings):
                settings = lv.settings
            new_lv = Level(lv.number, lv.title, rows, settings, lv.version)
            if new_lv != lv:
                self.levels[idx] = new_lv
                self._dirty_maps.add(idx)
                updated = True
                target_index = idx
        if not updated:
            return False
        self.current = target_index
        self._dirty = True
        self._refresh_list()
        self._load_into_ui(self.current)
        self._commit_page_edit(snap)
        return True

    def current_level(self) -> Level:
        self._sync_current()
        return self.levels[self.current]

    def move_level(self, source: int, target: int) -> bool:
        """Move a map inside the pack (drag-and-drop reorder); one undo step."""
        try:
            source = int(source)
            target = int(target)
        except (TypeError, ValueError):
            return False
        n = len(self.levels)
        if n < 2 or source == target:
            return False
        if not (0 <= source < n and 0 <= target < n):
            return False
        snap = self._take_snapshot()
        self._title_edit_open = False
        old_current = self.current
        moving = self.levels.pop(source)
        self.levels.insert(target, moving)
        self.levels = renumber(self.levels)

        def moved(i: int) -> int:
            if i == source:
                return target
            if source < i <= target:
                return i - 1
            if target <= i < source:
                return i + 1
            return i

        self._dirty_maps = {moved(i) for i in self._dirty_maps}
        if old_current == source:
            cur = target
        elif source < old_current <= target:
            cur = old_current - 1
        elif target <= old_current < source:
            cur = old_current + 1
        else:
            cur = old_current
        self.current = max(0, min(len(self.levels) - 1, cur))
        self.dirty = True
        self._sync_list_order(source, target)
        changed = self._commit_page_edit(snap)
        if not changed:
            self._dirty = bool(snap["dirty"])
            self._dirty_maps = set(snap.get("dirty_maps", ()))
            self._refresh_list_statuses()
        self._refresh_validation()
        return True

    def load_builtin(self, number: int, hard: bool = False) -> Level | None:
        """Append a copy of an available embedded level and select it."""
        number = max(1, min(LEVEL_COUNT, int(number)))
        if hard:
            if not show_all_levels() and (
                    self.save is None
                    or not self.save.is_hard_completed(number)):
                return None
            src = hard_levels().get(number)
            if src is None:
                return None
        else:
            if not show_all_levels() and (
                    self.save is None or not self.save.is_completed(number)):
                return None
            src = embedded_levels()[number - 1]
        snap = self._take_snapshot()
        self._title_edit_open = False
        self.levels.append(Level(number=len(self.levels) + 1,
                                 title=f"{src.title} · копия", rows=src.rows,
                                 settings=src.settings,
                                 version=src.version))
        self._refresh_list()
        self._load_into_ui(len(self.levels) - 1)
        self._mark_dirty()
        self._commit_page_edit(snap)
        return self.levels[-1]

    def load_pack(self, path: str | Path) -> list[Level]:
        source_path = Path(path)
        levels = load_map_file(source_path)
        self.set_pack(levels, 0, source=source_path.name,
                      file_path=source_path)
        self._last_dir = str(source_path.parent)
        self.audio.play("click")
        return self.levels

    def load_template(self) -> None:
        self.set_pack([template_level()], 0)

    def save_pack(self, path: str | Path) -> Path:
        self._sync_current()
        target = Path(path)
        dest = save_map_file(target, self.levels, title=target.stem)
        self._dirty = False
        self._dirty_maps.clear()
        self._refresh_list_statuses()
        self._set_file_path(dest)
        self._last_dir = str(Path(dest).parent)
        # self.lbl_sub.setText(f"Сохранено: {Path(dest).name}  ·  карт: {len(self.levels)}")
        save_time = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
        self.lbl_file_path.setText(f"Открыт файл:  {path}     -     Сохранено: {Path(dest).name}  {save_time}   ·  карт: {len(self.levels)}")
        self.audio.play("click")
        return dest

    def export_embedded(self, path: str | Path) -> Path:
        levels = self._completed_builtin_levels()
        if not levels:
            raise MapFileError("Нет пройденных встроенных карт для экспорта")
        dest = export_embedded_maps(path, levels=levels,
                                    title="Встроенные карты XOR")
        self.audio.play("click")
        self.lbl_sub.setText(f"Встроенные карты экспортированы: {Path(path).name}")
        return dest

    def export_set(self, path: str | Path) -> Path:
        self._sync_current()
        dest = save_map_file(path, self.levels, title=Path(path).stem)
        self.audio.play("click")
        self.lbl_sub.setText(f"Набор экспортирован: {Path(path).name}  ·  карт: {len(self.levels)}")
        return dest

    def _emit_play(self, index: int) -> None:
        self._sync_current()
        self.play_requested.emit(self._all_levels(), index)

    # ------------------------------------------------------------------ slots
    def _on_select_row(self, row: int) -> None:
        if self._syncing or row < 0 or row == self.current or row >= len(self.levels):
            return
        self._sync_current()
        self.audio.play("menu_click")
        self._load_into_ui(row)

    def _on_builtin_picked(self, idx: int) -> None:
        if idx <= 0:
            return
        number = self.combo_builtin.itemData(idx)
        hard = bool(self.combo_builtin.itemData(idx, BUILTIN_HARD_ROLE))
        self.load_builtin(int(number), hard=hard)
        self.combo_builtin.setCurrentIndex(0)

    def _on_new(self) -> None:
        snap = self._take_snapshot()
        self._title_edit_open = False
        self.levels.append(template_level(f"Карта {len(self.levels) + 1}"))
        self._refresh_list()
        self._load_into_ui(len(self.levels) - 1)
        self._mark_dirty()
        self._commit_page_edit(snap)
        self.audio.play("click")

    def _on_duplicate(self) -> None:
        snap = self._take_snapshot()
        self._title_edit_open = False
        src = self.levels[self.current]
        copy = Level(number=len(self.levels) + 1, title=f"{src.title} (копия)",
                     rows=src.rows, settings=src.settings,
                     version=src.version)
        insert_at = self.current + 1
        self.levels.insert(insert_at, copy)
        self._dirty_maps = {i + 1 if i >= insert_at else i
                            for i in self._dirty_maps}
        self._refresh_list()
        self._load_into_ui(self.current + 1)
        self._mark_dirty()
        self._commit_page_edit(snap)
        self.audio.play("click")

    def _on_delete(self) -> None:
        snap = self._take_snapshot()
        self._title_edit_open = False
        if len(self.levels) <= 1:
            # Keep one draft so the editor always has something to show.
            self.set_pack([template_level("Новая карта")], 0,
                          file_path=self.file_path, record=False)
            self._mark_dirty()
            self._commit_page_edit(snap)
            self.audio.play("click")
            return
        idx = self.current
        del self.levels[idx]
        self._dirty_maps = {i - 1 if i > idx else i
                            for i in self._dirty_maps if i != idx}
        self.current = min(idx, len(self.levels) - 1)
        self._refresh_list()
        self._load_into_ui(self.current)
        self._dirty = True
        self._commit_page_edit(snap)
        self.audio.play("click")

    def _on_open(self) -> None:
        start_dir = getattr(self, "_last_dir", str(Path.cwd()))
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть карты XOR", start_dir,
            "Карты XOR (*.json *.xormap *.py *.txt *.map);;Все файлы (*)",
        )
        if not path:
            return
        self._last_dir = str(Path(path).parent)
        try:
            self.load_pack(path)
        except MapFileError as exc:
            dialogs.show_warning(self, "Не удалось открыть карты", str(exc))

    def _on_save(self) -> None:
        if self.file_path is not None:
            try:
                self.save_pack(self.file_path)
            except Exception as exc:
                dialogs.show_warning(self, "Не удалось сохранить", str(exc))
            return
        start_dir = getattr(self, "_last_dir", str(Path.cwd()))
        path, selected = QFileDialog.getSaveFileName(
            self, "Сохранить карты XOR", str(Path(start_dir) / "my_maps.json"),
            "Набор карт XOR (*.json *.xormap);;Python-модуль (*.py);;Текстовая карта (*.txt)",
        )
        if not path:
            return
        path = _ensure_suffix(path, selected)
        self._last_dir = str(Path(path).parent)
        try:
            self.save_pack(path)
        except Exception as exc:
            dialogs.show_warning(self, "Не удалось сохранить", str(exc))

    def _on_close_file(self) -> None:
        if self.file_path is None:
            return
        if self.dirty:
            close_file = dialogs.ask_confirm(
                self, "Закрыть файл?",
                f"В файле «{self.file_path.name}» есть несохранённые изменения.\n"
                "Закрыть его без сохранения?",
                accept_text="Закрыть без сохранения", reject_text="Остаться",
                accept_kind="danger",
            )
            if not close_file:
                return
        self.audio.play("click")
        self._title_edit_open = False
        self.clear_undo_history()
        self.set_pack([template_level()], 0, record=False)
        self._update_history_ui()

    def _on_export_set(self) -> None:
        start_dir = getattr(self, "_last_dir", str(Path.cwd()))
        path, selected = QFileDialog.getSaveFileName(
            self, "Экспорт набора карт", str(Path(start_dir) / "xor_custom_pack.json"),
            "Набор карт XOR (*.json *.xormap);;Python-модуль (*.py);;Текстовая карта (*.txt)",
        )
        if not path:
            return
        path = _ensure_suffix(path, selected)
        self._last_dir = str(Path(path).parent)
        try:
            self.export_set(path)
        except Exception as exc:
            dialogs.show_warning(self, "Не удалось экспортировать", str(exc))

    def _on_export_builtin(self) -> None:
        start_dir = getattr(self, "_last_dir", str(Path.cwd()))
        path, selected = QFileDialog.getSaveFileName(
            self, "Экспорт встроенных карт", str(Path(start_dir) / "xor_embedded_maps.json"),
            "Набор карт XOR (*.json *.xormap);;Python-модуль (*.py)",
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".py" if ".py" in selected else ".json"
        self._last_dir = str(Path(path).parent)
        try:
            self.export_embedded(path)
        except Exception as exc:
            dialogs.show_warning(self, "Не удалось экспортировать", str(exc))

    def _on_play(self) -> None:
        self._sync_current()
        v = validate_level(self.levels[self.current], check_gravity=True)
        if not v.ok:
            dialogs.show_warning(self, "Карта не готова", "\n".join(v.errors))
            return
        self.audio.play("click")
        self._emit_play(self.current)

    def _on_play_set(self) -> None:
        self._sync_current()
        broken = []
        for i in range(len(self.levels)):
            validation = validate_level(self.levels[i], check_gravity=True)
            if not validation.ok:
                broken.append(f"{i + 1}. {self.levels[i].title}: {validation.errors[0]}")
        if broken:
            dialogs.show_warning(
                self, "В наборе есть некорректные карты",
                "Исправьте карты перед запуском:\n" + "\n".join(broken[:5]),
            )
            return
        self.audio.play("click")
        self._emit_play(0)

    def confirm_discard_changes(self, parent=None, *,
                                closing_app: bool = False,
                                force: bool = False) -> bool:
        """Ask before leaving unsaved editor changes; True means discard.

        ``force`` asks even when the editor's own ``dirty`` flag is clear, e.g.
        for unsaved drag edits made in a map launched from the editor.
        """
        if not self.dirty and not force:
            return True
        if closing_app:
            title = "Закрыть приложение?"
            text = ("В наборе есть несохранённые изменения.\n"
                    "Закрыть приложение без сохранения?")
            accept_text = "Закрыть без сохранения"
        else:
            title = "Выйти из редактора?"
            text = ("В наборе есть несохранённые изменения.\n"
                    "Выйти в меню без сохранения?")
            accept_text = "Выйти без сохранения"
        return dialogs.ask_confirm(
            parent if parent is not None else self, title, text,
            accept_text=accept_text, reject_text="Остаться",
            accept_kind="danger",
        )

    def _on_back(self) -> None:
        if self.dirty and not self.confirm_discard_changes():
            return
        self.audio.play("click")
        self.back_requested.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        paint_backdrop(p, float(self.width()), float(self.height()), 0.0)
        p.end()


def _ensure_suffix(path: str, selected_filter: str) -> str:
    if Path(path).suffix:
        return path
    flt = selected_filter.lower()
    if ".py" in flt:
        return path + ".py"
    if ".txt" in flt:
        return path + ".txt"
    return path + ".json"
