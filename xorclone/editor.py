"""Map editor screen: paint a 32x32 board, validate, load/save, export, play."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme, tiles
from .audio import SoundEngine
from .engine import H, W
from .levelkit import (
    TILE_NAMES,
    TILE_ORDER,
    MapFileError,
    Validation,
    export_embedded_maps,
    load_map_file,
    renumber,
    save_map_file,
    template_level,
    validate_rows,
)
from .maps import LEVEL_COUNT, Level, embedded_levels
from .menu import paint_backdrop

AMP = Qt.AlignmentFlag
NO_PEN = Qt.PenStyle.NoPen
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


# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
class TilePalette(QWidget):
    """Clickable grid of all 17 map symbols rendered with the real tile art."""

    tile_changed = Signal(str)

    COLS = 3
    CELL = 56
    GAP = 6

    def __init__(self, tile: str = "m", parent=None):
        super().__init__(parent)
        self._tile = tile if tile in TILE_ORDER else "."
        self._hover = -1
        rows = (len(TILE_ORDER) + self.COLS - 1) // self.COLS
        self.setFixedSize(
            self.COLS * self.CELL + (self.COLS - 1) * self.GAP + 20,
            rows * self.CELL + (rows - 1) * self.GAP + 20,
        )
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    @property
    def tile(self) -> str:
        return self._tile

    def set_tile(self, ch: str) -> None:
        if ch in TILE_ORDER and ch != self._tile:
            self._tile = ch
            self.update()

    def _cell_rect(self, idx: int) -> QRectF:
        col, row = idx % self.COLS, idx // self.COLS
        return QRectF(10 + col * (self.CELL + self.GAP),
                      10 + row * (self.CELL + self.GAP),
                      self.CELL, self.CELL)

    def _index_at(self, pos: QPointF) -> int:
        for idx in range(len(TILE_ORDER)):
            if self._cell_rect(idx).contains(pos):
                return idx
        return -1

    def mouseMoveEvent(self, event):
        idx = self._index_at(QPointF(event.position()))
        if idx != self._hover:
            self._hover = idx
            if idx >= 0:
                self.setToolTip(TILE_NAMES[TILE_ORDER[idx]])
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
                ch = TILE_ORDER[idx]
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
        for idx, ch in enumerate(TILE_ORDER):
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
    """Interactive 32x32 map canvas.  LMB paints the selected tile, RMB erases."""

    cell_changed = Signal(int, int, str)

    PAD = 8.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(430, 430)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._rows: list[list[str]] = [list(r) for r in template_level().rows]
        self._tile = "."
        self._read_only = False
        self._hover: tuple[int, int] | None = None
        self._painting = False
        self._paint_char = "."
        self._pixmap: QPixmap | None = None
        self._pix_surface: tuple[float, float] | None = None
        self._pix_grid: bytes | None = None

    # -- model -------------------------------------------------------------
    def set_rows(self, rows) -> None:
        parsed = [list(str(r)) for r in rows]
        while len(parsed) < H:
            parsed.append(["#"] * W)
        for y in range(H):
            row = parsed[y]
            if len(row) < W:
                row.extend(["#"] * (W - len(row)))
            elif len(row) > W:
                del row[W:]
            for x in range(W):
                if row[x] not in TILE_NAMES:
                    row[x] = "#"
        self._rows = parsed[:H]
        self._invalidate()
        self.update()

    def rows(self) -> tuple[str, ...]:
        return tuple("".join(row) for row in self._rows)

    def set_tile(self, ch: str) -> None:
        self._tile = ch if ch in TILE_NAMES else "."

    def set_read_only(self, on: bool) -> None:
        self._read_only = bool(on)
        self.setCursor(Qt.CursorShape.ArrowCursor if self._read_only
                       else Qt.CursorShape.CrossCursor)
        self._painting = False

    def read_only(self) -> bool:
        return self._read_only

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

    def apply_cell(self, x: int, y: int, ch: str) -> bool:
        """Programmatic edit — handy for tests and for the generator hand-off."""
        if self._read_only or not (0 <= x < W and 0 <= y < H) or ch not in TILE_NAMES:
            return False
        if self._rows[y][x] == ch:
            return False
        self._rows[y][x] = ch
        self._patch_cell(x, y, ch)
        self.cell_changed.emit(x, y, ch)
        self.update()
        return True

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

    def _render_full(self, side: float, dpr: float) -> QPixmap:
        px = QPixmap(max(1, int(round(side * dpr))), max(1, int(round(side * dpr))))
        px.setDevicePixelRatio(dpr)
        px.fill(QColor("#050913"))
        p = QPainter(px)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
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

        if self._hover is not None and not self._read_only:
            gx, gy = self._hover
            cs = side / W
            hr = QRectF(rect.x() + gx * cs, rect.y() + gy * cs, cs, cs)
            p.setPen(QPen(QColor(125, 243, 255, 230), 2.0))
            p.setBrush(QColor(62, 230, 255, 28))
            p.drawRect(hr)
        p.end()

    # -- mouse -------------------------------------------------------------
    def _stop_paint(self) -> None:
        self._painting = False

    def mousePressEvent(self, event):
        if self._read_only:
            return
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            cell = self.cell_at(QPointF(event.position()))
            if cell is not None:
                ch = self._tile if event.button() == Qt.MouseButton.LeftButton else "."
                self._painting = True
                self._paint_char = ch
                self.apply_cell(cell[0], cell[1], ch)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = QPointF(event.position())
        cell = self.cell_at(pos)
        if cell != self._hover:
            self._hover = cell
            self.update()
        if self._painting and cell is not None and not self._read_only:
            self.apply_cell(cell[0], cell[1], self._paint_char)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._painting = False
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        self._hover = None
        self._painting = False
        self.update()
        super().leaveEvent(event)


# ---------------------------------------------------------------------------
# Editor page
# ---------------------------------------------------------------------------
class EditorPage(QWidget):
    back_requested = Signal()
    play_requested = Signal(object, int)  # (list[Level], 0-based index)

    def __init__(self, audio: SoundEngine, parent=None):
        super().__init__(parent)
        self.audio = audio
        self.levels: list[Level] = [template_level()]
        self.current = 0
        self.dirty = False
        self._syncing = False

        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setStyleSheet(CARD_STYLE)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 14, 24, 16)
        root.setSpacing(12)

        # ------------------------------------------------------------- header
        header = QHBoxLayout()
        header.setSpacing(10)
        self.btn_back = QPushButton("‹  В меню")
        self.btn_back.setProperty("kind", "back")
        self.btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_back.clicked.connect(self._on_back)
        header.addWidget(self.btn_back)

        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        title = QLabel("Редактор карт")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 23px; font-weight: 800; letter-spacing: 0.2px;"
        )
        self.lbl_sub = QLabel("32×32  ·  ЛКМ — рисовать, ПКМ — стирать  ·  изменения сохраняются в файл или запускаются сразу")
        self.lbl_sub.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 500;")
        tcol.addWidget(title)
        tcol.addWidget(self.lbl_sub)
        header.addLayout(tcol)
        header.addStretch(1)

        self.btn_open = QPushButton("Открыть…")
        self.btn_open.setProperty("kind", "ghost")
        self.btn_open.setToolTip("Загрузить набор карт из JSON, Python-модуля или текстовой карты")
        self.btn_save = QPushButton("Сохранить…")
        self.btn_save.setProperty("kind", "ghost")
        self.btn_save.setToolTip("Сохранить текущий набор карт в файл")
        self.btn_export_set = QPushButton("Экспорт набора…")
        self.btn_export_set.setProperty("kind", "ghost")
        self.btn_export_set.setToolTip("Экспортировать набор в JSON или в Python-модуль LEVEL_MAPS")
        self.btn_export_builtin = QPushButton("Экспорт встроенных…")
        self.btn_export_builtin.setProperty("kind", "ghost")
        self.btn_export_builtin.setToolTip("Выгрузить 15 встроенных карт в файл (JSON или Python-модуль)")
        for btn in (self.btn_open, self.btn_save, self.btn_export_set, self.btn_export_builtin):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFixedHeight(36)
            header.addWidget(btn)
        self.btn_open.clicked.connect(self._on_open)
        self.btn_save.clicked.connect(self._on_save)
        self.btn_export_set.clicked.connect(self._on_export_set)
        self.btn_export_builtin.clicked.connect(self._on_export_builtin)
        root.addLayout(header)

        # --------------------------------------------------------------- body
        body = QHBoxLayout()
        body.setSpacing(14)

        # Left: palette
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(_caps("ПАЛИТРА"))
        self.palette = TilePalette("m")
        self.palette.tile_changed.connect(self._on_tile_changed)
        left.addWidget(self.palette)
        self.lbl_tile = _label(f"Кисть: {TILE_NAMES['m']}", theme.CYAN, 12, 700)
        self.lbl_tile.setWordWrap(True)
        left.addWidget(self.lbl_tile)
        tip = _label("Щёлкните символ, затем рисуйте по полю.\nПравая кнопка мыши — стереть в пол.",
                     theme.DIM, 11, 500)
        tip.setWordWrap(True)
        left.addWidget(tip)
        left.addStretch(1)
        left_holder = QWidget()
        left_holder.setFixedWidth(204)
        left_holder.setLayout(left)
        left_holder.setStyleSheet("background: transparent;")
        body.addWidget(left_holder, 0)

        # Centre: board
        self.board = EditorBoard()
        self.board.set_tile(self.palette.tile)
        self.board.cell_changed.connect(self._on_board_changed)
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
        self.btn_play = QPushButton("▶  Играть карту")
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
        insp.addWidget(_caps("НАБОР КАРТ"))
        self.list_maps = QListWidget()
        self.list_maps.setStyleSheet(LIST_STYLE)
        self.list_maps.setMinimumHeight(120)
        self.list_maps.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.list_maps.currentRowChanged.connect(self._on_select_row)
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
        self.combo_builtin.addItem("— выбрать карту 1–15 —", 0)
        for lv in embedded_levels():
            self.combo_builtin.addItem(f"{lv.number:02d} · {lv.title}", lv.number)
        self.combo_builtin.activated.connect(self._on_builtin_picked)
        insp.addWidget(self.combo_builtin)

        body.addWidget(panel, 0)
        root.addLayout(body, 1)

        self._refresh_list()
        self._load_into_ui(0)
        self._refresh_validation()

    # ------------------------------------------------------------------ model
    def _current_title(self) -> str:
        title = self.edit_title.text().strip()
        return title or f"Карта {self.current + 1}"

    def _draft_from_ui(self) -> Level:
        return Level(
            number=self.current + 1,
            title=self._current_title(),
            rows=self.board.rows(),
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
        self.edit_title.setText(lv.title)
        self.list_maps.setCurrentRow(index)
        self._syncing = False
        self._refresh_validation()

    def _refresh_list(self) -> None:
        self._syncing = True
        self.list_maps.clear()
        for i, lv in enumerate(self.levels):
            item = QListWidgetItem(f"{i + 1:02d} · {lv.title}")
            self.list_maps.addItem(item)
        if self.levels:
            self.list_maps.setCurrentRow(min(self.current, len(self.levels) - 1))
        self._syncing = False

    def _update_list_item(self) -> None:
        item = self.list_maps.item(self.current)
        if item is not None:
            item.setText(f"{self.current + 1:02d} · {self._current_title()}")

    def _mark_dirty(self) -> None:
        self.dirty = True

    def _on_board_changed(self, _x: int, _y: int, _ch: str) -> None:
        if self._syncing:
            return
        self._sync_current()
        self._mark_dirty()
        self._refresh_validation()

    def _on_title_edited(self, _text: str) -> None:
        if self._syncing:
            return
        self._sync_current()
        self._mark_dirty()
        self._update_list_item()

    def _on_tile_changed(self, ch: str) -> None:
        self.board.set_tile(ch)
        self.lbl_tile.setText(f"Кисть: {TILE_NAMES[ch]}")
        self.audio.play("menu_click")

    def _refresh_validation(self) -> None:
        lv = self._draft_from_ui()
        v: Validation = validate_rows(lv.rows)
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
            f"Щит B: {c.get('B', 0)}  ·  Щит A: {c.get('A', 0)}  ·  Телепорты: {c.get('T', 0)}"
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
        return validate_rows(self.levels[index].rows)

    # ------------------------------------------------------------------ public API
    def set_pack(self, levels, index: int = 0, source: str = "") -> None:
        """Replace the working set (e.g. after loading a file or from generator)."""
        lvls = renumber([Level(number=i + 1, title=lv.title, rows=tuple(lv.rows))
                         for i, lv in enumerate(levels)])
        if not lvls:
            lvls = [template_level()]
        self.levels = lvls
        self.current = max(0, min(len(lvls) - 1, int(index)))
        self.dirty = False
        self._refresh_list()
        self._load_into_ui(self.current)
        if source:
            self.lbl_sub.setText(f"Загружено: {source}")
        else:
            self.lbl_sub.setText("32×32  ·  ЛКМ — рисовать, ПКМ — стирать  ·  изменения сохраняются в файл или запускаются сразу")

    def current_level(self) -> Level:
        self._sync_current()
        return self.levels[self.current]

    def load_builtin(self, number: int) -> Level:
        """Append a copy of embedded level ``number`` (1..15) and select it."""
        number = max(1, min(LEVEL_COUNT, int(number)))
        src = embedded_levels()[number - 1]
        self._sync_current()
        self.levels.append(Level(number=len(self.levels) + 1,
                                 title=f"{src.title} · копия", rows=src.rows))
        self._refresh_list()
        self._load_into_ui(len(self.levels) - 1)
        self._mark_dirty()
        return self.levels[-1]

    def load_pack(self, path: str | Path) -> list[Level]:
        levels = load_map_file(path)
        self.set_pack(levels, 0, source=Path(path).name)
        self.audio.play("click")
        return self.levels

    def load_template(self) -> None:
        self.set_pack([template_level()], 0)

    def save_pack(self, path: str | Path) -> Path:
        self._sync_current()
        dest = save_map_file(path, self.levels, title=Path(path).stem)
        self.dirty = False
        self.lbl_sub.setText(f"Сохранено: {Path(path).name}  ·  карт: {len(self.levels)}")
        self.audio.play("click")
        return dest

    def export_embedded(self, path: str | Path) -> Path:
        dest = export_embedded_maps(path)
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
        self.load_builtin(int(number))
        self.combo_builtin.setCurrentIndex(0)

    def _on_new(self) -> None:
        self._sync_current()
        self.levels.append(template_level(f"Карта {len(self.levels) + 1}"))
        self._refresh_list()
        self._load_into_ui(len(self.levels) - 1)
        self._mark_dirty()
        self.audio.play("click")

    def _on_duplicate(self) -> None:
        self._sync_current()
        src = self.levels[self.current]
        copy = Level(number=len(self.levels) + 1, title=f"{src.title} (копия)", rows=src.rows)
        self.levels.insert(self.current + 1, copy)
        self._refresh_list()
        self._load_into_ui(self.current + 1)
        self._mark_dirty()
        self.audio.play("click")

    def _on_delete(self) -> None:
        if len(self.levels) <= 1:
            # Keep one draft so the editor always has something to show.
            self.set_pack([template_level("Новая карта")], 0)
            self._mark_dirty()
            return
        idx = self.current
        del self.levels[idx]
        self.current = min(idx, len(self.levels) - 1)
        self._refresh_list()
        self._load_into_ui(self.current)
        self._mark_dirty()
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
            QMessageBox.warning(self, "Не удалось открыть карты", str(exc))

    def _on_save(self) -> None:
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
            QMessageBox.warning(self, "Не удалось сохранить", str(exc))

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
            QMessageBox.warning(self, "Не удалось экспортировать", str(exc))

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
            QMessageBox.warning(self, "Не удалось экспортировать", str(exc))

    def _on_play(self) -> None:
        self._sync_current()
        v = validate_rows(self.levels[self.current].rows)
        if not v.ok:
            QMessageBox.warning(self, "Карта не готова", "\n".join(v.errors))
            return
        self.audio.play("click")
        self._emit_play(self.current)

    def _on_play_set(self) -> None:
        self._sync_current()
        broken = [f"{i + 1}. {self.levels[i].title}: {validate_rows(self.levels[i].rows).errors[0]}"
                  for i in range(len(self.levels)) if not validate_rows(self.levels[i].rows).ok]
        if broken:
            QMessageBox.warning(
                self, "В наборе есть некорректные карты",
                "Исправьте карты перед запуском:\n" + "\n".join(broken[:5]),
            )
            return
        self.audio.play("click")
        self._emit_play(0)

    def _on_back(self) -> None:
        if self.dirty:
            answer = QMessageBox.question(
                self, "Выйти из редактора?",
                "В наборе есть несохранённые изменения. Выйти в меню без сохранения?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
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
