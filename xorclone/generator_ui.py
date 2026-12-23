"""Generator screen: pick a puzzle difficulty, generate verified maps, play/edit."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import dialogs, theme
from .audio import SoundEngine
from .editor import (
    CARD_STYLE,
    COMBO_STYLE,
    EditorBoard,
    INPUT_STYLE,
    LIST_STYLE,
    _caps,
    _ensure_suffix,
    _label,
)
from .generator import (
    DIFFICULTIES,
    DIFFICULTY_ORDER,
    FAMILY_TITLES,
    GeneratedLevel,
    GenerationError,
    describe_difficulty,
    generate_pack,
    levels_of,
)
from .levelkit import renumber, save_map_file
from .maps import Level
from .menu import paint_backdrop

SPIN_STYLE = (
    f"QSpinBox {{ color: {theme.TEXT}; background: rgba(7, 12, 25, 0.9); "
    f"border: 1px solid {theme.BORDER}; border-radius: 9px; padding: 6px 10px; "
    "font-size: 13px; font-weight: 600; }"
    f"QSpinBox:focus {{ border-color: {theme.CYAN}; }}"
)
class GeneratorPage(QWidget):
    back_requested = Signal()
    play_levels_requested = Signal(object, int)  # (list[Level], 0-based start index)
    edit_levels_requested = Signal(object, int)

    def __init__(self, audio: SoundEngine, parent=None):
        super().__init__(parent)
        self.audio = audio
        self.generated: list[GeneratedLevel] = []
        self.current = 0
        self.last_seed: int | None = None
        self._last_dir = str(Path.cwd())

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
        title = QLabel("Генератор карт")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 23px; font-weight: 800; letter-spacing: 0.2px;"
        )
        self.lbl_sub = QLabel(
            "Пять разных семейств контрапций: каскады масок, кукла/курица → второй зал, BFS-аудит"
        )
        self.lbl_sub.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 500;")
        tcol.addWidget(title)
        tcol.addWidget(self.lbl_sub)
        header.addLayout(tcol)
        header.addStretch(1)
        root.addLayout(header)

        # --------------------------------------------------------------- body
        body = QHBoxLayout()
        body.setSpacing(14)

        # Left: controls
        panel_left = QFrame()
        panel_left.setObjectName("panel")
        panel_left.setFixedWidth(336)
        left = QVBoxLayout(panel_left)
        left.setContentsMargins(16, 14, 16, 14)
        left.setSpacing(8)

        left.addWidget(_caps("СЛОЖНОСТЬ ГОЛОВОЛОМКИ"))
        self.combo_difficulty = QComboBox()
        self.combo_difficulty.setStyleSheet(COMBO_STYLE)
        for key in DIFFICULTY_ORDER:
            self.combo_difficulty.addItem(DIFFICULTIES[key].title, key)
        self.combo_difficulty.setCurrentIndex(DIFFICULTY_ORDER.index("mixed"))
        self.combo_difficulty.currentIndexChanged.connect(self._on_difficulty_changed)
        left.addWidget(self.combo_difficulty)

        self.lbl_difficulty = _label("", theme.MUTED, 12, 500)
        self.lbl_difficulty.setWordWrap(True)
        left.addWidget(self.lbl_difficulty)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(_label("Карт в наборе", theme.TEXT, 12, 600))
        row.addStretch(1)
        self.spin_count = QSpinBox()
        self.spin_count.setRange(1, 15)
        self.spin_count.setValue(5)
        self.spin_count.setFixedWidth(84)
        self.spin_count.setStyleSheet(SPIN_STYLE)
        self.spin_count.setButtonSymbols(QSpinBox.ButtonSymbols.UpDownArrows)
        row.addWidget(self.spin_count)
        left.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        row2.addWidget(_label("Зерно", theme.TEXT, 12, 600))
        self.edit_seed = QLineEdit()
        self.edit_seed.setStyleSheet(INPUT_STYLE)
        self.edit_seed.setPlaceholderText("пусто — случайно")
        self.edit_seed.setToolTip("Одно и то же зерно и сложность дают одинаковый набор карт")
        row2.addWidget(self.edit_seed, 1)
        left.addLayout(row2)

        left.addSpacing(4)
        self.btn_generate = QPushButton("✨  Сгенерировать")
        self.btn_generate.setProperty("kind", "primary")
        self.btn_generate.setFixedHeight(48)
        self.btn_generate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_generate.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_generate.clicked.connect(self._on_generate_clicked)
        left.addWidget(self.btn_generate)

        self.lbl_gen_status = _label("", theme.MUTED, 12, 600)
        self.lbl_gen_status.setWordWrap(True)
        left.addWidget(self.lbl_gen_status)

        left.addSpacing(6)
        left.addWidget(_caps("КАК УСТРОЕНА ГЕНЕРАЦИЯ"))
        logic = _label(
            "• Пять семейств комнат: «каскад масок» (рыбы на H-полях, стопки масок, куры, "
            "сдвигающиеся после снятия опоры), «кукла → каскад», «курица → каскад», "
            "«кукла → курица» и «курица → кукла». Пять арен в наборе — пять разных семейств.\n"
            "• В каскаде масок рыба падает на стопку масок, вторая рыба — на неё же; стопку "
            "рыб потом опускают, убрав поле, куриц сдвигают и убирают вверх, а левый щит-рыба "
            "открывает шахту к выходу. Ранний сбор маски или неверный толчок — тупик.\n"
            "• В комнате с куклой её нужно задвинуть в карман-опору под рыбу; не туда — "
            "заклинит навсегда. В комнате с курицей её толкают вниз через ряд-ограничитель "
            "до линии запуска; ранний сбор маски-опоры уводит её на ложный ряд.\n"
            "• В каждом состоянии оптимального пути перечисляются все правдоподобные первые "
            "действия; каждое альтернативное проверяется BFS. Так считаются «развилки» "
            "(можно выиграть иначе) и «ложные ветки» (альтернатива ведёт в тупик).\n"
            "• Порог: лёгкая — 8+ действий, 3+ маски, 8+ развилок, 12+ ложных веток; средняя — "
            "9+, 9 развилок, 15 ложных; сложная — 10+, 10 развилок, 18 ложных; эксперт — 11+, "
            "3+ маски, 11+ развилок, 22+ ложных ветки и кукла/взрывы/поля.\n"
            "• Соблюдаются законы мира: рыба и H-бомба стоят на опоре снизу, курица и V-бомба "
            "упираются слева; BFS подтверждает минимум ходов.",
            theme.MUTED, 11, 500,
        )
        logic.setWordWrap(True)
        left.addWidget(logic)
        left.addStretch(1)
        body.addWidget(panel_left, 0)

        # Centre: preview
        centre = QVBoxLayout()
        centre.setSpacing(8)
        self.board = EditorBoard()
        self.board.set_read_only(True)
        centre.addWidget(self.board, 1)
        self.lbl_preview = _label("", theme.CYAN, 12, 700)
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        centre.addWidget(self.lbl_preview)
        self.lbl_solution = _label("", theme.MUTED, 11, 600)
        self.lbl_solution.setWordWrap(True)
        self.lbl_solution.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.lbl_solution.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        centre.addWidget(self.lbl_solution)
        body.addLayout(centre, 1)

        # Right: results
        panel_right = QFrame()
        panel_right.setObjectName("panel")
        panel_right.setFixedWidth(330)
        right = QVBoxLayout(panel_right)
        right.setContentsMargins(16, 14, 16, 14)
        right.setSpacing(8)

        right.addWidget(_caps("СГЕНЕРИРОВАННЫЙ НАБОР"))
        self.list_results = QListWidget()
        self.list_results.setStyleSheet(LIST_STYLE)
        self.list_results.setMinimumHeight(160)
        self.list_results.setWordWrap(True)
        self.list_results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_results.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.list_results.currentRowChanged.connect(self._on_select_result)
        right.addWidget(self.list_results, 1)

        self.btn_play = QPushButton("▶  Играть выбранную")
        self.btn_play.setProperty("kind", "primary")
        self.btn_play.setFixedHeight(44)
        self.btn_play_set = QPushButton("▶  Играть весь набор")
        self.btn_play_set.setProperty("kind", "secondary")
        self.btn_play_set.setFixedHeight(38)
        self.btn_edit = QPushButton("✎  Открыть в редакторе")
        self.btn_edit.setProperty("kind", "ghost")
        self.btn_edit.setFixedHeight(36)
        self.btn_save = QPushButton("Сохранить набор…")
        self.btn_save.setProperty("kind", "ghost")
        self.btn_save.setFixedHeight(36)
        for btn in (self.btn_play, self.btn_play_set, self.btn_edit, self.btn_save):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setEnabled(False)
            right.addWidget(btn)
        self.btn_play.clicked.connect(self._on_play)
        self.btn_play_set.clicked.connect(self._on_play_set)
        self.btn_edit.clicked.connect(self._on_edit)
        self.btn_save.clicked.connect(self._on_save)
        hint = _label("Сохранение — в JSON или Python-модуль LEVEL_MAPS. "
                      "Готовый набор можно открыть в редакторе или запустить без пересборки.",
                      theme.DIM, 11, 500)
        hint.setWordWrap(True)
        right.addWidget(hint)
        body.addWidget(panel_right, 0)

        root.addLayout(body, 1)

        self._on_difficulty_changed(self.combo_difficulty.currentIndex())
        self._refresh_buttons()
        self._show_empty_preview()

    # ------------------------------------------------------------------ helpers
    def difficulty_key(self) -> str:
        return str(self.combo_difficulty.currentData())

    def _on_difficulty_changed(self, _index: int) -> None:
        self.lbl_difficulty.setText(describe_difficulty(self.difficulty_key()))

    def _show_empty_preview(self) -> None:
        self.lbl_preview.setText("Нажмите «Сгенерировать» — здесь появится превью карты")
        self.lbl_solution.setText("")
        self.board.set_rows(["#" * 32 for _ in range(32)])

    def _refresh_buttons(self) -> None:
        has = bool(self.generated)
        self.btn_play.setEnabled(has)
        self.btn_play_set.setEnabled(has)
        self.btn_edit.setEnabled(has)
        self.btn_save.setEnabled(has)

    def _refresh_result_list(self) -> None:
        self.list_results.blockSignals(True)
        self.list_results.clear()
        for i, gen in enumerate(self.generated):
            family = gen.family_title
            head = gen.title if gen.title.startswith(family) else f"[{family}] {gen.title}"
            moves_word = "ход" if gen.min_moves == 1 else "ходов"
            item = QListWidgetItem(
                f"{i + 1:02d} · {head}\n"
                f"      {gen.motif_title}\n"
                f"      минимум {gen.min_moves} {moves_word} · действий: {gen.logical_actions} · "
                f"типов: {gen.object_kinds}\n"
                f"      развилок: {gen.decisions} · ложных веток: {gen.traps} · "
                f"толчков: {gen.pushes} (макс. {gen.max_object_pushes})"
            )
            item.setToolTip(gen.summary() + "\n" + gen.actions_text)
            self.list_results.addItem(item)
        if self.generated:
            self.list_results.setCurrentRow(0)
        self.list_results.blockSignals(False)

    def _on_select_result(self, row: int) -> None:
        if row < 0 or row >= len(self.generated):
            return
        self.current = row
        self._show_generated(self.generated[row])

    def _show_generated(self, gen: GeneratedLevel) -> None:
        self.board.set_rows(gen.rows)
        family = gen.family_title
        head = gen.title if gen.title.startswith(family) else f"{gen.title}  ·  {family}"
        self.lbl_preview.setText(
            f"Карта {self.current + 1:02d} · {head}  ·  {gen.motif_title}\n"
            f"минимум {gen.min_moves} ход(ов)  ·  действий: {gen.logical_actions}  ·  "
            f"развилок: {gen.decisions}  ·  ложных веток: {gen.traps}  ·  "
            f"типов: {gen.object_kinds}  ·  толчков: {gen.pushes}"
        )
        self.lbl_solution.setText(
            f"Оптимальное решение (проверено решателем): {gen.solution_text}\n"
            f"Логические действия: {gen.actions_text}    ·    "
            f"первых действий: {gen.first_events}\n"
            f"Толчков: {gen.pushes} (макс. серия {gen.max_object_pushes}, кукол {gen.doll_pushes})"
            f"  ·  развилок: {gen.decisions}  ·  ложных веток: {gen.traps}  ·  "
            f"BFS: {gen.solver_states}  ·  зерно: {gen.seed}"
        )

    def levels(self) -> list[Level]:
        return levels_of(self.generated)

    # ------------------------------------------------------------------ public API
    def generate(self, count: int | None = None, difficulty: str | None = None,
                 seed_text: str | None = None) -> list[GeneratedLevel]:
        """Generate a pack programmatically (used by the button and by tests)."""
        if count is not None:
            self.spin_count.setValue(max(1, min(15, int(count))))
        if difficulty is not None:
            idx = self.combo_difficulty.findData(difficulty)
            if idx >= 0:
                self.combo_difficulty.setCurrentIndex(idx)
        if seed_text is not None:
            self.edit_seed.setText(str(seed_text))
        seed: int | None = None
        raw_seed = self.edit_seed.text().strip()
        if raw_seed:
            try:
                seed = int(raw_seed, 0) & 0xFFFFFFFF
            except ValueError as exc:
                raise ValueError("Зерно должно быть целым числом (например, 42 или 0x2A)") from exc
        t0 = time.perf_counter()
        generated = generate_pack(self.spin_count.value(), self.difficulty_key(), seed)
        elapsed = time.perf_counter() - t0
        self.generated = generated
        self.current = 0
        self.last_seed = generated[0].seed if generated else seed
        self._refresh_result_list()
        if generated:
            self._on_select_result(0)
        self._refresh_buttons()
        studies = sum(1 for g in generated if g.family == "study")
        multi = len(generated) - studies
        if studies and multi:
            mix = f" (этюдов в 1 ход: {studies}, арен: {multi})"
        elif studies:
            mix = " (все — этюды в 1 ход)"
        else:
            acts = [g.logical_actions for g in generated]
            moves = [g.min_moves for g in generated]
            mix = (f" (логических действий: {min(acts)}–{max(acts)}, "
                   f"ходов: {min(moves)}–{max(moves)})")
        self.lbl_gen_status.setText(
            f"✓ Готово: {len(generated)} карт{mix}. Все проверены решателем за {elapsed:.2f} с."
        )
        self.lbl_gen_status.setStyleSheet(
            f"color: {theme.GREEN}; font-size: 12px; font-weight: 600; "
            "background: transparent; border: none;"
        )
        return generated

    def save_pack(self, path: str | Path) -> Path:
        if not self.generated:
            raise GenerationError("Сначала сгенерируйте набор карт")
        dest = save_map_file(path, self.levels(), title=Path(path).stem)
        self.audio.play("click")
        self.lbl_sub.setText(f"Сохранено: {Path(path).name}  ·  карт: {len(self.generated)}")
        return dest

    def pack_levels(self) -> list[Level]:
        """Backwards-friendly alias returning numbered levels."""
        return renumber(self.levels())

    # ------------------------------------------------------------------ slots
    def _on_generate_clicked(self) -> None:
        self.audio.play("click")
        self.lbl_gen_status.setText("Генерация и проверка карт решателем…")
        self.lbl_gen_status.setStyleSheet(
            f"color: {theme.CYAN}; font-size: 12px; font-weight: 600; "
            "background: transparent; border: none;"
        )
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            self.generate()
        except ValueError as exc:
            self._set_error(str(exc))
        except GenerationError as exc:
            self._set_error(f"Не удалось сгенерировать набор: {exc}")
        finally:
            QApplication.restoreOverrideCursor()

    def _set_error(self, text: str) -> None:
        self.lbl_gen_status.setText("✕ " + text)
        self.lbl_gen_status.setStyleSheet(
            f"color: {theme.RED}; font-size: 12px; font-weight: 600; "
            "background: transparent; border: none;"
        )
        self.audio.play("blocked")

    def _on_play(self) -> None:
        if not self.generated:
            return
        self.audio.play("click")
        self.play_levels_requested.emit(self.levels(), self.current)

    def _on_play_set(self) -> None:
        if not self.generated:
            return
        self.audio.play("click")
        self.play_levels_requested.emit(self.levels(), 0)

    def _on_edit(self) -> None:
        if not self.generated:
            return
        self.audio.play("click")
        self.edit_levels_requested.emit(self.levels(), self.current)

    def _on_save(self) -> None:
        if not self.generated:
            return
        path, selected = QFileDialog.getSaveFileName(
            self, "Сохранить сгенерированный набор",
            str(Path(self._last_dir) / "xor_generated_pack.json"),
            "Набор карт XOR (*.json *.xormap);;Python-модуль (*.py)",
        )
        if not path:
            return
        path = _ensure_suffix(path, selected)
        self._last_dir = str(Path(path).parent)
        try:
            self.save_pack(path)
        except Exception as exc:
            dialogs.show_warning(self, "Не удалось сохранить", str(exc))

    def _on_back(self) -> None:
        self.audio.play("click")
        self.back_requested.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        paint_backdrop(p, float(self.width()), float(self.height()), 0.0)
        p.end()
