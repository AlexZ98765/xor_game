"""Headless UI tests for the map editor, generator and custom map launch."""

from __future__ import annotations

import atexit
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP_ROOT = Path(tempfile.mkdtemp(prefix="xorclone-editor-"))
atexit.register(shutil.rmtree, _TMP_ROOT, ignore_errors=True)
os.environ.setdefault("XORCLONE_DATA_DIR", str(_TMP_ROOT))

from PySide6.QtCore import QEventLoop, QPoint, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QSignalSpy, QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from tests.helpers import room  # noqa: E402
from xorclone import config  # noqa: E402
from xorclone.app import MainWindow, _extract_option  # noqa: E402
from xorclone.audio import SoundEngine  # noqa: E402
from xorclone.editor import (  # noqa: E402
    MAP_DIRTY_ROLE,
    MAP_ERROR_ROLE,
    EditorBoard,
    EditorPage,
)
from xorclone.generator_ui import GeneratorPage  # noqa: E402
from xorclone.levelkit import (  # noqa: E402
    MapFileError,
    load_map_file,
    save_map_file,
    template_level,
)
from xorclone.maps import (  # noqa: E402
    LEVEL_COUNT,
    Level,
    LevelSettings,
    embedded_levels,
    hard_levels,
)
from xorclone.solver import SWAP, parse_solution  # noqa: E402
from xorclone.storage import SaveData  # noqa: E402
from xorclone.theme import apply_theme  # noqa: E402

MICRO_ROWS = room((4, 4, 8, 8), {(4, 5): "A", (5, 5): "m", (6, 5): "G", (4, 7): "B"})
STUDY_ROWS = room((4, 4, 8, 8), {(4, 5): "A", (5, 5): "G", (4, 7): "B"})


def _pump(ms: int = 60) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _key(widget, key) -> None:
    QTest.keyClick(widget, key)
    _pump(30)


def _buttons(overlay) -> dict[str, QPushButton]:
    out: dict[str, QPushButton] = {}
    for btn in overlay.card.findChildren(QPushButton):
        if btn.isVisible():
            out[btn.text()] = btn
    return out


def _custom_pack() -> list[Level]:
    return [
        Level(1, "Alpha", MICRO_ROWS),
        Level(2, "Beta", MICRO_ROWS),
    ]


class QtCase(unittest.TestCase):
    app: QApplication

    @classmethod
    def setUpClass(cls):
        app = QApplication.instance()
        if app is None:
            app = QApplication(["xor-editor-tests"])
            apply_theme(app)
        cls.app = app

    @classmethod
    def tearDownClass(cls):
        cls.app.processEvents()

    def setUp(self):
        # Development flag SHOW_ALL_LEVELS may be enabled in config.py;
        # built-in progression checks below assume sequential unlocking.
        patcher = mock.patch.object(config, "SHOW_ALL_LEVELS", False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._case_dir = Path(tempfile.mkdtemp(prefix="case-", dir=_TMP_ROOT))
        self.save = SaveData(self._case_dir / "save.json")
        self.audio = SoundEngine(enabled=False)
        self.widgets = []

    def tearDown(self):
        with mock.patch("xorclone.dialogs.ask_confirm", return_value=True):
            for widget in self.widgets:
                widget.close()
                widget.deleteLater()
            _pump(30)
        shutil.rmtree(self._case_dir, ignore_errors=True)

    def track(self, widget):
        self.widgets.append(widget)
        return widget

    def make_editor(self, *, unlocked: bool = True) -> EditorPage:
        save = SaveData(self._case_dir / f"editor_{len(self.widgets)}.json")
        if unlocked:
            # Most editor tests exercise the full palette (new objects too).
            save.completed = {
                n: {"moves": 1, "score": 1}
                for n in range(1, LEVEL_COUNT + 1)
            }
        page = EditorPage(self.audio, save=save)
        page.resize(1280, 880)
        page.show()
        _pump(60)
        self.track(page)
        return page

    def make_generator(self) -> GeneratorPage:
        page = GeneratorPage(self.audio)
        page.resize(1280, 880)
        page.show()
        _pump(60)
        self.track(page)
        return page

    def make_window(self, levels=None, **kwargs) -> MainWindow:
        win = MainWindow(levels=levels, save=self.save, audio=self.audio, **kwargs)
        win.move(-4000, -4000)
        win.show()
        _pump(60)
        self.track(win)
        return win

    def _micro_builtin(self) -> list[Level]:
        return [Level(n, f"Micro {n}", MICRO_ROWS) for n in range(1, LEVEL_COUNT + 1)]


class TestEditorBoard(QtCase):
    def test_paint_erase_and_coordinates(self):
        board = EditorBoard()
        board.resize(560, 560)
        board.set_rows(template_level().rows)
        board.set_tile("m")
        board.show()
        _pump(40)
        self.track(board)
        rect = board.board_rect()
        cs = rect.width() / 32.0

        def point(gx, gy):
            return QPoint(int(rect.x() + (gx + 0.5) * cs), int(rect.y() + (gy + 0.5) * cs))

        self.assertEqual(board.cell_at(QPointF(point(10, 10))), (10, 10))
        self.assertIsNone(board.cell_at(QPointF(1.0, 1.0)))
        self.assertEqual(board.rows()[10][10], ".")

        QTest.mouseClick(board, Qt.MouseButton.LeftButton, pos=point(10, 10))
        _pump(20)
        self.assertEqual(board.rows()[10][10], "m")
        # drag painting
        QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=point(10, 10))
        QTest.mouseMove(board, point(11, 10))
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=point(11, 10))
        _pump(20)
        self.assertEqual(board.rows()[10][11], "m")
        # right button erases to floor
        QTest.mouseClick(board, Qt.MouseButton.RightButton, pos=point(10, 10))
        _pump(20)
        self.assertEqual(board.rows()[10][10], ".")

    def test_resize_rebuilds_cached_pixmap(self):
        board = EditorBoard()
        board.resize(480, 480)
        board.set_rows(template_level().rows)
        board.show()
        _pump(40)
        self.track(board)
        board.grab()
        self.assertEqual(board._pixmap.width(), int(round(board.board_rect().width())))
        board.resize(640, 640)
        _pump(40)
        board.grab()
        self.assertEqual(board._pixmap.width(), int(round(board.board_rect().width())))
        self.assertEqual(board._pix_surface[0], round(board.board_rect().width(), 2))

    def test_apply_cell_respects_read_only_and_bounds(self):
        board = EditorBoard()
        board.set_rows(template_level().rows)
        self.track(board)
        self.assertTrue(board.apply_cell(10, 10, "m"))
        self.assertFalse(board.apply_cell(10, 10, "m"))
        self.assertFalse(board.apply_cell(-1, 0, "m"))
        self.assertFalse(board.apply_cell(40, 0, "m"))
        self.assertFalse(board.apply_cell(10, 10, "Z"))
        board.set_read_only(True)
        self.assertFalse(board.apply_cell(11, 10, "m"))
        self.assertEqual(board.rows()[10][10], "m")

    def test_outer_frame_is_locked(self):
        board = EditorBoard()
        board.set_rows(template_level().rows)
        self.track(board)
        before = board.rows()
        for y in range(32):
            for x in range(32):
                if x in (0, 31) or y in (0, 31):
                    self.assertTrue(board.is_locked(x, y))
                    self.assertFalse(board.apply_cell(x, y, "m"))
                    self.assertFalse(board.apply_cell(x, y, "."))
                    self.assertEqual(board.rows()[y][x], before[y][x])
                else:
                    self.assertFalse(board.is_locked(x, y))
        # the editable interior is still paintable
        self.assertTrue(board.apply_cell(10, 10, "m"))
        self.assertEqual(board.rows()[10][10], "m")

    def test_set_rows_forces_a_closed_border(self):
        original = template_level().rows
        rows = [list(r) for r in original]
        rows[0] = ["."] * 32
        rows[31] = ["G"] * 32
        for y in range(1, 31):
            rows[y][0] = "."
            rows[y][31] = "A"
        board = EditorBoard()
        self.track(board)
        board.set_rows(["".join(r) for r in rows])
        out = board.rows()
        self.assertEqual(len(out), 32)
        self.assertTrue(all(len(r) == 32 for r in out))
        self.assertTrue(set(out[0]) <= {"#", "!"})
        self.assertTrue(set(out[31]) <= {"#", "!"})
        for y in range(32):
            self.assertIn(out[y][0], "#!")
            self.assertIn(out[y][-1], "#!")
        # interior cells were not touched by the border repair
        for y in range(1, 31):
            self.assertEqual(out[y][1:31], original[y][1:31])
        # malformed, short rows are sanitised to a valid 32x32 frame
        board.set_rows(["....", "A"])
        short = board.rows()
        self.assertEqual(len(short), 32)
        self.assertTrue(all(len(r) == 32 for r in short))
        self.assertTrue(set(short[0]) <= {"#", "!"})
        self.assertTrue(set(short[31]) <= {"#", "!"})

    def test_mouse_painting_and_erasing_cannot_touch_border(self):
        board = EditorBoard()
        board.resize(520, 520)
        board.set_rows(template_level().rows)
        board.set_tile("m")
        board.show()
        self.track(board)
        _pump(40)
        rect = board.board_rect()
        cs = rect.width() / 32.0

        def point(gx, gy):
            return QPoint(int(rect.x() + (gx + 0.5) * cs), int(rect.y() + (gy + 0.5) * cs))

        before = board.rows()
        for gx, gy in ((0, 0), (31, 0), (0, 15), (31, 15), (15, 0), (15, 31), (0, 31), (31, 31)):
            QTest.mouseClick(board, Qt.MouseButton.LeftButton, pos=point(gx, gy))
            _pump(10)
            QTest.mouseClick(board, Qt.MouseButton.RightButton, pos=point(gx, gy))
            _pump(10)
        self.assertEqual(board.rows(), before)
        # dragging from the interior across the border only changes interior cells
        QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=point(10, 10))
        QTest.mouseMove(board, point(10, 9))
        QTest.mouseMove(board, point(10, 0))  # border cell: ignored
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=point(10, 0))
        _pump(20)
        after = board.rows()
        self.assertEqual(after[10][10], "m")
        self.assertEqual(after[9][10], "m")
        self.assertEqual(after[0], before[0])
        self.assertEqual(after[15][0], before[15][0])
        self.assertEqual(after[15][31], before[15][31])

    def test_shift_and_selection_mode_drag_clamp_to_interior(self):
        board = EditorBoard()
        board.resize(520, 520)
        board.set_rows(template_level().rows)
        board.set_tile("m")
        board.show()
        self.track(board)
        _pump(40)
        rect = board.board_rect()
        cs = rect.width() / 32.0

        def point(gx, gy):
            return QPoint(int(rect.x() + (gx + 0.5) * cs), int(rect.y() + (gy + 0.5) * cs))

        # plain LMB paints and never selects
        QTest.mouseClick(board, Qt.MouseButton.LeftButton, pos=point(12, 12))
        _pump(10)
        self.assertIsNone(board.selection())
        self.assertEqual(board.rows()[12][12], "m")
        painted = board.rows()
        # Shift+drag started on the border is clamped to the 30x30 interior
        QTest.mousePress(board, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier,
                         pos=point(0, 0))
        _pump(10)
        QTest.mouseMove(board, point(31, 31))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier,
                           pos=point(31, 31))
        _pump(10)
        self.assertEqual(board.selection(), (1, 1, 30, 30))
        self.assertEqual(board.rows(), painted)
        # selection mode: ordinary LMB drags a selection instead of painting
        board.clear_selection()
        board.set_selection_mode(True)
        QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=point(3, 4))
        _pump(10)
        QTest.mouseMove(board, point(7, 6))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=point(7, 6))
        _pump(10)
        self.assertEqual(board.selection(), (3, 4, 7, 6))
        self.assertEqual(board.rows(), painted)
        # RMB clears the selection in selection mode instead of erasing floor
        QTest.mouseClick(board, Qt.MouseButton.RightButton, pos=point(12, 12))
        _pump(10)
        self.assertIsNone(board.selection())
        self.assertEqual(board.rows(), painted)
        # overlapping border coordinates are clipped when set programmatically
        board.set_selection((-5, -5, 100, 100))
        self.assertEqual(board.selection(), (1, 1, 30, 30))

    def test_teleport_and_map_piece_limits_on_board(self):
        board = EditorBoard()
        board.set_rows(template_level().rows)
        self.track(board)
        # at most four map pieces
        for x in range(1, 5):
            self.assertTrue(board.apply_cell(x, 2, "t"))
        self.assertEqual(board.count_char("t"), 4)
        self.assertFalse(board.apply_cell(5, 2, "t"))
        self.assertFalse(board.can_place(5, 2, "t"))
        self.assertEqual(board.rows()[2][5], ".")
        self.assertIsNone(board.apply_block(("tt",), 6, 2))
        self.assertEqual(board.count_char("t"), 4)
        # erasing one piece frees a slot
        self.assertTrue(board.apply_cell(1, 2, "."))
        self.assertTrue(board.apply_cell(5, 2, "t"))
        self.assertEqual(board.count_char("t"), 4)
        # Classic T pair: only two pads can be placed.
        self.assertTrue(board.apply_cell(1, 3, "T"))
        self.assertTrue(board.apply_cell(2, 3, "T"))
        self.assertFalse(board.apply_cell(3, 3, "T"))
        self.assertEqual(board.count_char("T"), 2)
        # New configurable P teleports are unlimited; pairs are defined by ID.
        for x in range(1, 6):
            self.assertTrue(board.apply_cell(x, 4, "P"))
        self.assertEqual(board.count_char("P"), 5)
        rect = board.apply_block(("PP",), 6, 4)
        self.assertEqual(rect, (6, 4, 7, 4))
        self.assertEqual(board.rows()[4][6:8], "PP")
        self.assertEqual(board.count_char("P"), 7)
        # the outer frame is still intact
        self.assertEqual(board.rows()[0], "#" * 32)
        self.assertEqual(board.rows()[31], "#" * 32)

    def test_apply_block_and_erase_selection(self):
        board = EditorBoard()
        board.set_rows(template_level().rows)
        self.track(board)
        before = board.rows()
        board.set_selection((6, 8, 7, 9))
        block = board.selection_rows()
        self.assertEqual(len(block), 2)
        self.assertTrue(all(len(r) == 2 for r in block))
        # paste at the bottom-right corner: only interior cells are covered
        rect = board.apply_block(tuple("mmmm" for _ in range(4)), 29, 29)
        self.assertEqual(rect, (29, 29, 30, 30))
        out = board.rows()
        for y in range(29, 31):
            for x in range(29, 31):
                self.assertEqual(out[y][x], "m")
        for y in range(32):
            self.assertEqual(out[y][0], before[y][0])
            self.assertEqual(out[y][31], before[y][31])
        self.assertTrue(set(out[0]) <= {"#", "!"})
        self.assertTrue(set(out[31]) <= {"#", "!"})
        # completely on the border / outside: nothing is pasted
        self.assertIsNone(board.apply_block(("m",), 0, 5))
        self.assertIsNone(board.apply_block(("m",), 5, 31))
        self.assertIsNone(board.apply_block(("m",), 5, 0))
        # unknown characters are skipped: ("Z", ".", "m") is a 1x3 column
        rect = board.apply_block(("Z", ".", "m"), 10, 10)
        self.assertEqual(rect, (10, 11, 10, 12))
        self.assertEqual(board.rows()[10][10], before[10][10])
        self.assertEqual(board.rows()[11][10], ".")
        self.assertEqual(board.rows()[12][10], "m")
        # erase_selection only affects the interior rectangle
        board.set_selection((10, 12, 10, 12))
        self.assertTrue(board.erase_selection())
        self.assertEqual(board.rows()[12][10], ".")
        self.assertFalse(board.erase_selection())
        # read-only: no selection, no block edits, no erase
        board.set_read_only(True)
        board.set_selection((2, 2, 3, 3))
        self.assertIsNone(board.selection())
        self.assertIsNone(board.apply_block(("m",), 10, 10))
        self.assertFalse(board.erase_selection())
        self.assertEqual(board.rows()[10][10], before[10][10])


class TestEditorPage(QtCase):
    def test_initial_state_and_validation_feedback(self):
        editor = self.make_editor()
        self.assertEqual(len(editor.levels), 1)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertIn("корректна", editor.lbl_status.text())
        self.assertTrue(editor.btn_play.isEnabled())
        self.assertEqual(editor.list_maps.count(), 1)

        bad = template_level("Bad")
        rows = [r.replace("A", ".") for r in bad.rows]
        editor.set_pack([Level(1, "Bad", tuple(rows))])
        self.assertFalse(editor.btn_play.isEnabled())
        self.assertIn("ошибка", editor.lbl_status.text())
        self.assertIn("Квестор", editor.lbl_notes.text())

        # painting a new shield B fixes the map and re-enables Play
        editor.palette.set_tile("A")
        editor._on_tile_changed("A")
        editor.board.apply_cell(10, 10, "A")
        _pump(20)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertTrue(editor.btn_play.isEnabled())
        self.assertIn("Кисть", editor.lbl_tile.text())

    def test_map_list_status_stars_for_unsaved_changes_and_errors(self):
        editor = self.make_editor()
        good = template_level("Good")
        bad = template_level("Bad")
        bad_rows = tuple(r.replace("A", ".") for r in bad.rows)
        editor.set_pack([
            good,
            Level(2, "Bad", bad_rows),
        ], 0)

        def item(i: int):
            return editor.list_maps.item(i)

        self.assertFalse(item(0).data(MAP_DIRTY_ROLE))
        self.assertFalse(item(0).data(MAP_ERROR_ROLE))
        self.assertNotIn("★", item(0).text())
        self.assertFalse(item(1).data(MAP_DIRTY_ROLE))
        self.assertTrue(item(1).data(MAP_ERROR_ROLE))
        self.assertTrue(item(1).text().startswith("★ 02"))

        # Editing only the first map stars only that map blue.
        editor.board.apply_cell(11, 11, "m")
        _pump(20)
        self.assertTrue(item(0).data(MAP_DIRTY_ROLE))
        self.assertFalse(item(0).data(MAP_ERROR_ROLE))
        self.assertTrue(item(0).text().startswith("★ 01"))
        self.assertFalse(item(1).data(MAP_DIRTY_ROLE))
        self.assertTrue(item(1).data(MAP_ERROR_ROLE))
        self.assertEqual(item(1).text().count("★"), 1)

        # Saving clears the unsaved star but keeps the red error star.
        path = self._case_dir / "status_stars.json"
        editor.save_pack(path)
        self.assertFalse(item(0).data(MAP_DIRTY_ROLE))
        self.assertFalse(item(0).data(MAP_ERROR_ROLE))
        self.assertNotIn("★", item(0).text())
        self.assertTrue(item(1).data(MAP_ERROR_ROLE))
        self.assertTrue(item(1).text().startswith("★ 02"))

        # Fixing the error removes the red star; the edit still gets a blue one.
        editor.list_maps.setCurrentRow(1)
        _pump(20)
        editor.board.apply_cell(10, 10, "A")
        _pump(20)
        self.assertTrue(editor.validation_of(1).ok)
        self.assertFalse(item(1).data(MAP_ERROR_ROLE))
        self.assertTrue(item(1).data(MAP_DIRTY_ROLE))
        self.assertTrue(item(1).text().startswith("★ 02"))
        self.assertEqual(item(1).text().count("★"), 1)

        editor.save_pack(path)
        self.assertFalse(item(1).data(MAP_DIRTY_ROLE))
        self.assertFalse(item(1).data(MAP_ERROR_ROLE))
        self.assertNotIn("★", item(1).text())

    def test_painting_updates_model_title_and_list(self):
        editor = self.make_editor()
        editor.palette.set_tile("m")
        editor._on_tile_changed("m")
        self.assertTrue(editor.board.apply_cell(11, 11, "m"))
        _pump(20)
        self.assertEqual(editor.current_level().rows[11][11], "m")
        self.assertTrue(editor.dirty)
        self.assertEqual(editor.current_level().number, 1)

        editor.edit_title.setText("Alpha")
        editor._on_title_edited("Alpha")
        self.assertEqual(editor.current_level().title, "Alpha")
        self.assertIn("Alpha", editor.list_maps.item(0).text())
        # clearing the title falls back to a generated name in the model
        editor.edit_title.setText("")
        editor._on_title_edited("")
        self.assertEqual(editor.current_level().title, "Карта 1")

    def test_new_duplicate_delete_and_builtin_copy(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        self.assertEqual([lv.title for lv in editor.levels], ["Alpha", "Beta"])

        editor._on_new()
        self.assertEqual(len(editor.levels), 3)
        self.assertEqual(editor.current, 2)
        self.assertTrue(editor.validation_of(2).ok)

        editor._on_duplicate()
        self.assertEqual(len(editor.levels), 4)
        self.assertEqual(editor.current, 3)
        self.assertIn("копия", editor.levels[3].title)

        editor._on_delete()
        self.assertEqual(len(editor.levels), 3)
        self.assertEqual(editor.current, 2)

        before = len(editor.levels)
        lv = editor.load_builtin(1)
        self.assertEqual(len(editor.levels), before + 1)
        self.assertEqual(editor.current_level().number, len(editor.levels))
        self.assertEqual(lv.rows, embedded_levels()[0].rows)
        self.assertIn("Dots and Waves", lv.title)
        self.assertIn("копия", lv.title)
        # out-of-range builtin number is clamped
        lv2 = editor.load_builtin(999)
        self.assertEqual(lv2.rows, embedded_levels()[-1].rows)

        # deleting down to one and then deleting the last keeps a valid draft
        while len(editor.levels) > 1:
            editor._on_delete()
        editor._on_delete()
        self.assertEqual(len(editor.levels), 1)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertTrue(editor.btn_play.isEnabled())

    def test_list_selection_commits_current_edits(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        self.assertEqual(editor.board.rows()[7][5], ".")
        editor.board.apply_cell(5, 7, "m")
        _pump(20)
        editor.list_maps.setCurrentRow(1)  # emits currentRowChanged -> slot
        _pump(20)
        self.assertEqual(editor.current, 1)
        self.assertEqual(editor.current_level().title, "Beta")
        self.assertEqual(editor.levels[0].rows[7][5], "m")
        self.assertEqual(editor.board.rows()[7][5], ".")
        editor.list_maps.setCurrentRow(0)
        _pump(20)
        self.assertEqual(editor.board.rows()[7][5], "m")

    def test_drag_reorders_maps_with_undo_save_and_play_order(self):
        editor = self.make_editor()
        editor.set_pack([template_level("Alpha"), template_level("Beta"),
                         template_level("Gamma")], 0)
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        lst = editor.list_maps
        vp = lst.viewport()

        def rect(row: int):
            return lst.visualItemRect(lst.item(row))

        def drag(row_from: int, pos_to: QPoint) -> None:
            p0 = rect(row_from).center()
            QTest.mousePress(vp, Qt.MouseButton.LeftButton, pos=p0)
            _pump(15)
            QTest.mouseMove(vp, QPoint(p0.x(), p0.y() + 12))
            _pump(15)
            QTest.mouseMove(vp, pos_to)
            _pump(25)
            self.assertIsNotNone(lst._drag_row)
            self.assertIsNotNone(lst._drop_slot)
            # The drop-line indicator paints on top of the list while dragging.
            self.assertFalse(vp.grab().isNull())
            QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, pos=pos_to)
            _pump(30)

        # Dropping onto your own position is a no-op: no undo step, still clean.
        r1 = rect(1)
        drag(0, QPoint(r1.center().x(), r1.top() + 2))
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Alpha", "Beta", "Gamma"])
        self.assertFalse(editor.dirty)
        self.assertEqual(len(editor._undo_stack), 0)
        self.assertEqual(lst.currentRow(), 0)

        # Drag the active Alpha (row 0) past the last map.
        r2 = rect(2)
        drag(0, QPoint(r2.center().x(), r2.bottom() - 2))
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Beta", "Gamma", "Alpha"])
        self.assertEqual([lv.number for lv in editor.levels], [1, 2, 3])
        self.assertEqual(editor.current, 2)
        self.assertEqual(lst.currentRow(), 2)
        self.assertEqual([lst.item(i).text() for i in range(3)],
                         ["01 · Beta", "02 · Gamma", "03 · Alpha"])
        self.assertEqual(editor.current_level().title, "Alpha")
        self.assertEqual(editor.edit_title.text(), "Alpha")
        self.assertTrue(editor.dirty)
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertTrue(editor.btn_undo.isEnabled())
        self.assertIsNone(lst._drag_row)
        self.assertIsNone(lst._drop_slot)

        # Undo/redo restore both the order and the active map.
        self.assertTrue(editor.undo())
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Alpha", "Beta", "Gamma"])
        self.assertEqual(editor.current, 0)
        self.assertEqual([lst.item(i).text() for i in range(3)],
                         ["01 · Alpha", "02 · Beta", "03 · Gamma"])
        self.assertFalse(editor.dirty)
        self.assertTrue(editor.redo())
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Beta", "Gamma", "Alpha"])
        self.assertEqual(editor.current, 2)
        self.assertEqual(lst.currentRow(), 2)

        # Saving writes maps in the new order.
        out = self._case_dir / "reordered.json"
        editor.save_pack(out)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual([m["title"] for m in payload["maps"]],
                         ["Beta", "Gamma", "Alpha"])
        self.assertFalse(editor.dirty)

        # Drag Gamma (row 1) to the very top: it becomes the active map.
        r0 = rect(0)
        drag(1, QPoint(r0.center().x(), r0.top() + 2))
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Gamma", "Beta", "Alpha"])
        self.assertEqual(editor.current, 0)
        self.assertEqual(editor.current_level().title, "Gamma")
        self.assertEqual([lst.item(i).text() for i in range(3)],
                         ["01 · Gamma", "02 · Beta", "03 · Alpha"])
        self.assertTrue(editor.dirty)
        self.assertTrue(editor.undo())
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Beta", "Gamma", "Alpha"])
        self.assertEqual(editor.current, 1)
        self.assertEqual(editor.current_level().title, "Gamma")

        # Playing the pack keeps the edited order and current index.
        spy = QSignalSpy(editor.play_requested)
        editor._on_play()
        _pump(30)
        self.assertEqual(spy.count(), 1)
        levels_arg, index_arg = spy.at(0)
        self.assertEqual([lv.title for lv in levels_arg],
                         ["Beta", "Gamma", "Alpha"])
        self.assertEqual(int(index_arg), 1)

    def test_move_level_keeps_active_map_and_rejects_bad_moves(self):
        editor = self.make_editor()
        editor.set_pack([template_level("Alpha"), template_level("Beta"),
                         template_level("Gamma")], 1)
        self.assertEqual(editor.current_level().title, "Beta")
        # Active Beta stays active when another map moves past it.
        self.assertTrue(editor.move_level(0, 2))
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Beta", "Gamma", "Alpha"])
        self.assertEqual(editor.current, 0)
        self.assertEqual(editor.current_level().title, "Beta")
        self.assertEqual([lv.number for lv in editor.levels], [1, 2, 3])
        self.assertEqual([editor.list_maps.item(i).text() for i in range(3)],
                         ["01 · Beta", "02 · Gamma", "03 · Alpha"])
        self.assertTrue(editor.move_level(2, 0))
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Alpha", "Beta", "Gamma"])
        self.assertEqual(editor.current, 1)
        self.assertEqual(editor.current_level().title, "Beta")
        self.assertEqual([editor.list_maps.item(i).text() for i in range(3)],
                         ["01 · Alpha", "02 · Beta", "03 · Gamma"])
        # No-op and out-of-range moves do nothing.
        self.assertFalse(editor.move_level(1, 1))
        self.assertFalse(editor.move_level(-1, 0))
        self.assertFalse(editor.move_level(0, 3))
        self.assertFalse(editor.move_level(0, "bad"))
        self.assertEqual([lv.title for lv in editor.levels],
                         ["Alpha", "Beta", "Gamma"])
        # A single-map pack has nothing to reorder.
        editor.set_pack([template_level("Solo")], 0)
        self.assertFalse(editor.move_level(0, 0))

    def test_teleport_settings_dialog_pairing_entry_only_and_roundtrip(self):
        from PySide6.QtCore import QPoint

        editor = self.make_editor()
        rows = [list(r) for r in template_level("Teleports").rows]
        for x in (5, 6, 10, 11):
            rows[10][x] = "P"
        rows = tuple("".join(r) for r in rows)
        editor.set_pack([Level(1, "Teleports", rows)], 0)
        # Four new pads without IDs are not paired: validation blocks Play.
        self.assertFalse(editor.validation_of(0).ok)
        self.assertFalse(editor.btn_play.isEnabled())
        self.assertTrue(any("без идентификатора" in e
                            for e in editor.validation_of(0).errors))
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        editor.dirty = False

        def cell_pos(x: int, y: int) -> QPoint:
            rect = editor.board.board_rect()
            cs = rect.width() / 32.0
            return QPoint(int(rect.x() + (x + 0.5) * cs),
                          int(rect.y() + (y + 0.5) * cs))

        # Double click on P opens its settings: ID + «только вход» + message.
        QTest.mouseDClick(editor.board, Qt.MouseButton.LeftButton,
                          pos=cell_pos(5, 10))
        _pump(60)
        dlg = editor._settings_dialog
        self.assertIsNotNone(dlg)
        self.assertTrue(dlg.is_teleport)
        self.assertEqual(dlg.char, "P")
        self.assertIsNotNone(dlg.spin_teleport_id)
        self.assertIsNotNone(dlg.chk_entry_only)
        dlg.spin_teleport_id.setValue(1)
        dlg.chk_entry_only.setChecked(True)
        dlg.edit_message.setPlainText("Вход в телепорт")
        dlg.accept()
        _pump(60)
        settings = editor.current_level().settings
        self.assertEqual(settings.teleport_at(5, 10), (1, True))
        self.assertEqual(settings.message_at(5, 10), "Вход в телепорт")
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertEqual(editor.board.rows()[10][5], "P")

        # Pair the second pad with the same ID; the other two form the
        # default pair without IDs -> the map becomes valid.
        self.assertTrue(editor.edit_object_settings(6, 10, teleport_id=1))
        self.assertEqual(editor.current_level().settings.teleport_at(6, 10),
                         (1, False))
        self.assertTrue(editor.validation_of(0).ok, editor.validation_of(0).errors)
        self.assertTrue(editor.btn_play.isEnabled())
        self.assertFalse(any("телепорт" in w.lower()
                             for w in editor.validation_of(0).warnings))

        # The partner of an entry-only pad cannot be marked entry-only:
        # the dialog checkbox is disabled and the API rejects it.
        QTest.mouseDClick(editor.board, Qt.MouseButton.LeftButton,
                          pos=cell_pos(6, 10))
        _pump(60)
        dlg = editor._settings_dialog
        self.assertIsNotNone(dlg)
        self.assertFalse(dlg.chk_entry_only.isEnabled())
        self.assertFalse(dlg.chk_entry_only.isChecked())
        dlg.reject()
        _pump(30)
        self.assertFalse(editor.edit_object_settings(6, 10, entry_only=True))
        self.assertEqual(editor.current_level().settings.teleport_at(6, 10),
                         (1, False))
        self.assertTrue(editor.validation_of(0).ok)

        # Non-teleport cells cannot receive teleport settings.
        self.assertFalse(editor.edit_object_settings(7, 10, teleport_id=1))
        self.assertFalse(editor.edit_object_settings(7, 10, entry_only=True))

        # Settings persist in the separate JSON block and reload.
        expected = editor.current_level().settings
        path = self._case_dir / "teleports.json"
        editor.save_pack(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        tels = {tuple(t["obj_coords"]): (t["id"], t["entry_only"])
                for t in payload["maps"][0]["settings"]["teleport"]}
        self.assertEqual(tels, {(5, 10): (1, True), (6, 10): (1, False)})
        editor.set_pack([template_level("Other")], 0)
        loaded = editor.load_pack(path)
        self.assertEqual(loaded[0].settings, expected)
        self.assertEqual(editor.current_level().settings.teleport_at(5, 10),
                         (1, True))

        # Erasing a configured teleport drops its settings (prune).
        editor.board.apply_cell(6, 10, ".")
        _pump(30)
        self.assertEqual(editor.current_level().settings.teleport_at(6, 10),
                         (0, False))
        self.assertEqual(editor.board.rows()[10][5], "P")
        # The remaining ID-1 pad is unpaired -> warning, not a hard error.
        self.assertTrue(editor.validation_of(0).ok)
        self.assertTrue(any("не имеет пары" in w
                            for w in editor.validation_of(0).warnings))

    def test_device_identifier_dialog_copy_paste_prune_and_roundtrip(self):
        editor = self.make_editor()
        base = [list(r) for r in template_level("Devices").rows]
        base[10][10] = "L"
        base[10][12] = "n"
        base[10][14] = "o"
        base[10][16] = "N"
        rows = tuple("".join(r) for r in base)
        editor.set_pack([Level(1, "Devices", rows)], 0)

        # IDs can be set only on L/n/o/N cells.
        self.assertFalse(editor.edit_object_settings(10, 11, device_id=5))
        self.assertFalse(editor.edit_object_settings(1, 1, device_id=5))

        # The dialog opens for each device type and shows the stored ID.
        dlg = editor.open_object_settings(10, 10)
        self.assertIsNotNone(dlg)
        self.assertTrue(dlg.is_device)
        self.assertIsNotNone(dlg.spin_device_id)
        dlg.spin_device_id.setValue(7)
        dlg.accept()
        _pump(40)
        settings = editor.current_level().settings
        self.assertEqual(settings.device_id_at(10, 10), 7)
        self.assertEqual(settings.device_ids, ((10, 10, 7),))

        self.assertTrue(editor.edit_object_settings(12, 10, device_id=7))
        self.assertTrue(editor.edit_object_settings(14, 10, device_id=7))
        self.assertTrue(editor.edit_object_settings(16, 10, device_id=7))
        self.assertEqual(editor.current_level().settings.device_ids, (
            (10, 10, 7), (12, 10, 7), (14, 10, 7), (16, 10, 7),
        ))
        self.assertTrue(editor.validation_of(0).ok, editor.validation_of(0).errors)
        dlg = editor.open_object_settings(12, 10)
        self.assertEqual(dlg.spin_device_id.value(), 7)
        dlg.reject()
        _pump(20)

        # Zero clears the identifier.
        self.assertTrue(editor.edit_object_settings(10, 10, device_id=0))
        self.assertEqual(editor.current_level().settings.device_id_at(10, 10), 0)
        self.assertTrue(editor.edit_object_settings(10, 10, device_id=7))

        # Undo/redo keeps the identifier edits.
        self.assertTrue(editor.edit_object_settings(10, 10, device_id=8))
        self.assertTrue(editor.undo())
        self.assertEqual(editor.current_level().settings.device_id_at(10, 10), 7)
        self.assertTrue(editor.redo())
        self.assertEqual(editor.current_level().settings.device_id_at(10, 10), 8)
        self.assertTrue(editor.edit_object_settings(10, 10, device_id=7))

        # Swapping cells follows device identifiers.
        swapped = editor._swap_cell_settings(
            editor.current_level().settings, (10, 10), (12, 10))
        self.assertEqual(swapped.device_id_at(10, 10), 7)
        self.assertEqual(swapped.device_id_at(12, 10), 7)
        swapped = editor._swap_cell_settings(
            swapped, (10, 10), (11, 10))
        self.assertEqual(swapped.device_id_at(10, 10), 0)
        self.assertEqual(swapped.device_id_at(11, 10), 7)

        # Save/load persists identifiers in the settings block.
        expected = editor.current_level().settings
        path = self._case_dir / "devices.json"
        editor.save_pack(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        ids = {tuple(item["obj_coords"]): item["id"]
               for item in payload["maps"][0]["settings"]["device_ids"]}
        self.assertEqual(ids, {(10, 10): 7, (12, 10): 7,
                               (14, 10): 7, (16, 10): 7})
        editor.set_pack([template_level("Other")], 0)
        loaded = editor.load_pack(path)
        self.assertEqual(loaded[0].settings, expected)

        # Clipboard copies the identifier and prunes it when erased.
        editor.set_pack([Level(1, "Devices", rows, expected)], 0)
        editor.board.set_selection((10, 10, 10, 10))
        _pump(10)
        self.assertTrue(editor.copy_selection())
        self.assertEqual(editor.clipboard_settings["device_ids"], {(0, 0): 7})
        editor.board.set_selection((20, 20, 20, 20))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        _pump(20)
        self.assertEqual(editor.board.rows()[20][20], "L")
        self.assertEqual(editor.current_level().settings.device_id_at(20, 20), 7)
        self.assertTrue(editor.board.apply_cell(20, 20, "."))
        _pump(20)
        self.assertEqual(editor.current_level().settings.device_id_at(20, 20), 0)
        self.assertEqual(editor.current_level().settings.device_id_at(10, 10), 7)

    def test_classic_teleport_is_not_configurable_and_limited_to_pair(self):
        editor = self.make_editor()
        rows = [list(r) for r in template_level("Classic T").rows]
        rows[10][10] = rows[10][11] = "T"
        editor.set_pack([Level(1, "Classic T",
                               tuple("".join(r) for r in rows))], 0)
        rect = editor.board.board_rect()
        cs = rect.width() / 32.0
        pos = QPoint(int(rect.x() + 10.5 * cs),
                     int(rect.y() + 10.5 * cs))
        QTest.mouseDClick(editor.board, Qt.MouseButton.LeftButton, pos=pos)
        _pump(60)
        self.assertIsNone(editor._settings_dialog)
        self.assertFalse(editor.edit_object_settings(10, 10, teleport_id=7))
        self.assertFalse(editor.edit_object_settings(10, 10, entry_only=True))
        self.assertEqual(editor.current_level().settings.teleport_at(10, 10),
                         (0, False))
        self.assertFalse(editor.board.apply_cell(12, 10, "T"))
        self.assertTrue(editor.validation_of(0).ok)

    def test_dense_fog_overlay_palette_object_undo_and_roundtrip(self):
        from PySide6.QtCore import QPoint
        from xorclone.editor import PALETTE_NAMES, PALETTE_ORDER
        from xorclone.levelkit import DENSE_FOG_CHAR

        editor = self.make_editor()
        rows = template_level("Fog").rows
        editor.set_pack([Level(1, "Fog", rows)], 0)
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        editor.dirty = False

        self.assertIn(DENSE_FOG_CHAR, PALETTE_ORDER)
        self.assertEqual(PALETTE_NAMES[DENSE_FOG_CHAR], "Густой туман")
        self.assertIn(DENSE_FOG_CHAR, [PALETTE_ORDER[i] for i in range(len(PALETTE_ORDER))])

        def cell_pos(x: int, y: int) -> QPoint:
            rect = editor.board.board_rect()
            cs = rect.width() / 32.0
            return QPoint(int(rect.x() + (x + 0.5) * cs),
                          int(rect.y() + (y + 0.5) * cs))

        # Select the dense-fog overlay brush in the palette.
        editor.palette.set_tile(DENSE_FOG_CHAR)
        editor._on_tile_changed(DENSE_FOG_CHAR)
        self.assertEqual(editor.board._tile, DENSE_FOG_CHAR)
        self.assertIn("Густой туман", editor.lbl_tile.text())

        # Paint it over an existing object: the object's tile stays intact.
        QTest.mouseClick(editor.board, Qt.MouseButton.LeftButton,
                         pos=cell_pos(13, 15))
        _pump(40)
        self.assertEqual(editor.board.rows()[15][13], "m")
        self.assertEqual(editor.current_level().settings.dense_fog, ((13, 15),))
        self.assertEqual(editor.board.dense_fog(), ((13, 15),))
        self.assertTrue(editor.dirty)
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertFalse(editor.board.grab().isNull())

        # RMB with the fog brush removes only the overlay, not the object.
        QTest.mouseClick(editor.board, Qt.MouseButton.RightButton,
                         pos=cell_pos(13, 15))
        _pump(40)
        self.assertEqual(editor.current_level().settings.dense_fog, ())
        self.assertEqual(editor.board.rows()[15][13], "m")
        self.assertEqual(editor.board.dense_fog(), ())
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings.dense_fog, ((13, 15),))
        self.assertEqual(editor.board.dense_fog(), ((13, 15),))
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings.dense_fog, ())
        self.assertEqual(editor.board.dense_fog(), ())

        # Dragging paints several cells in one undo step.
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        editor.dirty = False
        p1, p3 = cell_pos(11, 15), cell_pos(13, 15)
        QTest.mousePress(editor.board, Qt.MouseButton.LeftButton, pos=p1)
        _pump(15)
        QTest.mouseMove(editor.board, cell_pos(12, 15))
        _pump(15)
        QTest.mouseMove(editor.board, p3)
        _pump(15)
        QTest.mouseRelease(editor.board, Qt.MouseButton.LeftButton, pos=p3)
        _pump(30)
        self.assertEqual(editor.current_level().settings.dense_fog,
                         ((11, 15), (12, 15), (13, 15)))
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertEqual(editor.board.rows()[15][13], "m")

        # Editing the tile underneath (erase mask -> floor) keeps the overlay.
        editor.palette.set_tile(".")
        editor._on_tile_changed(".")
        QTest.mouseClick(editor.board, Qt.MouseButton.LeftButton,
                         pos=cell_pos(13, 15))
        _pump(700)
        self.assertEqual(editor.board.rows()[15][13], ".")
        self.assertEqual(editor.current_level().settings.dense_fog,
                         ((11, 15), (12, 15), (13, 15)))

        # Save/load keeps dense fog in the separate settings block and
        # restores the editor overlay.
        expected = editor.current_level().settings
        path = self._case_dir / "dense_fog.json"
        editor.save_pack(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["maps"][0]["settings"]["dense_fog"],
                         [[11, 15], [12, 15], [13, 15]])
        editor.set_pack([template_level("Other")], 0)
        self.assertEqual(editor.board.dense_fog(), ())
        loaded = editor.load_pack(path)
        self.assertEqual(loaded[0].settings, expected)
        self.assertEqual(editor.board.dense_fog(),
                         ((11, 15), (12, 15), (13, 15)))

        # Switching maps shows each map's own overlay; undo/redo restores it.
        fog_settings = LevelSettings(dense_fog=((5, 5), (6, 5)))
        editor.set_pack([
            Level(1, "No fog", rows),
            Level(2, "With fog", rows, fog_settings),
        ], 0)
        self.assertEqual(editor.board.dense_fog(), ())
        editor.list_maps.setCurrentRow(1)
        _pump(30)
        self.assertEqual(editor.board.dense_fog(), ((5, 5), (6, 5)))
        editor.list_maps.setCurrentRow(0)
        _pump(30)
        self.assertEqual(editor.board.dense_fog(), ())

    def test_new_objects_hidden_in_editor_until_all_base_completed(self):
        from xorclone import config
        from xorclone.editor import PALETTE_ORDER
        from xorclone.levelkit import DENSE_FOG_CHAR, NEW_OBJECT_CHARS

        with mock.patch.object(config, "SHOW_NEW_OBJECTS", False):
            editor = self.make_editor(unlocked=False)
            self._check_hidden_editor_objects(editor, PALETTE_ORDER,
                                              NEW_OBJECT_CHARS,
                                              DENSE_FOG_CHAR)

        # Development flag shows new objects immediately even without progress.
        with mock.patch.object(config, "SHOW_NEW_OBJECTS", True):
            editor_dev = self.make_editor(unlocked=False)
        self.assertEqual(editor_dev.palette.order(), tuple(PALETTE_ORDER))

    def _check_hidden_editor_objects(self, editor, PALETTE_ORDER,
                                     NEW_OBJECT_CHARS, DENSE_FOG_CHAR):
        from PySide6.QtWidgets import QTextBrowser
        hidden = ("X", DENSE_FOG_CHAR, "*", "r", "L", ">", "!")
        order = editor.palette.order()
        for ch in hidden:
            self.assertNotIn(ch, order)
            self.assertIn(ch, NEW_OBJECT_CHARS)
        self.assertTrue(set(order).isdisjoint(NEW_OBJECT_CHARS))
        self.assertEqual(editor.board._tile, "m")
        # Hidden brushes cannot be selected or become active.
        editor.palette.set_tile("X")
        self.assertEqual(editor.palette.tile, "m")
        editor._on_tile_changed(DENSE_FOG_CHAR)
        self.assertEqual(editor.board._tile, "m")
        self.assertFalse(editor.chk_hide_fog.isVisible())
        self.assertEqual(editor.board.toolTip(), "")
        self.assertIn("ЛКМ", editor.lbl_mouse_hint.text())
        from xorclone.objects import object_short_name
        self.assertNotIn(object_short_name("X"), editor.lbl_mouse_hint.text())
        self.assertFalse(hasattr(editor, "lbl_tip"))
        # All editor info lives in the separate [?] help dialog.
        editor.btn_help.click()
        _pump(40)
        from PySide6.QtWidgets import QTextBrowser
        dlg = editor._help_dialog
        self.assertIsNotNone(dlg)
        self.assertTrue(dlg.isVisible())
        browser = dlg.findChild(QTextBrowser)
        help_text = browser.toPlainText().lower()
        self.assertIn("перетащите объект", help_text)
        self.assertNotIn(object_short_name("X").lower(), help_text)
        self.assertNotIn("густой туман", help_text)
        self.assertNotIn("стриж", help_text)
        dlg.accept()
        _pump(30)

        # Completing all 15 base levels reveals the full palette at once.
        editor.save.completed = {
            n: {"moves": 1, "score": 1}
            for n in range(1, LEVEL_COUNT + 1)
        }
        editor.refresh_visibility()
        self.assertEqual(editor.palette.order(), tuple(PALETTE_ORDER))
        self.assertTrue(editor.chk_hide_fog.isVisible())
        self.assertIn(object_short_name("X"), editor.lbl_mouse_hint.text())
        for ch in hidden:
            self.assertIn(ch, editor.palette.order())
        editor.btn_help.click()
        _pump(40)
        dlg = editor._help_dialog
        help_text = dlg.findChild(QTextBrowser).toPlainText().lower()
        self.assertIn("густой туман", help_text)
        self.assertIn("стриж", help_text)
        self.assertIn(object_short_name("X").lower(), help_text)
        dlg.accept()
        _pump(30)
        # Header controls share one height.
        for btn in (editor.btn_back, editor.btn_open, editor.btn_save,
                    editor.btn_export, editor.btn_help):
            self.assertEqual(btn.minimumHeight(), 36)
            self.assertEqual(btn.maximumHeight(), 36)

    def test_hints_are_under_history_buttons_without_board_tooltip(self):
        from xorclone.objects import object_short_name

        editor = self.make_editor()
        self.assertEqual(editor.board.toolTip(), "")
        hint = editor.lbl_mouse_hint.text()
        self.assertIn("ЛКМ", hint)
        self.assertIn("ПКМ", hint)
        self.assertIn(object_short_name("X"), hint)
        self.assertEqual(editor.lbl_sub.text(), "32×32 · рамка заблокирована")
        self.assertTrue(editor.lbl_mouse_hint.isVisible())
        self.assertTrue(editor.lbl_sub.isVisible())
        undo_bottom = editor.btn_undo.mapTo(
            editor, QPoint(0, editor.btn_undo.height())).y()
        hint_top = editor.lbl_mouse_hint.mapTo(editor, QPoint(0, 0)).y()
        sub_top = editor.lbl_sub.mapTo(editor, QPoint(0, 0)).y()
        self.assertGreater(hint_top, undo_bottom)
        self.assertGreater(sub_top, hint_top)

    def test_bottom_coordinate_field_tracks_hovered_cell(self):
        editor = self.make_editor()
        label = editor.lbl_cell_coords
        self.assertTrue(label.isVisible())
        self.assertEqual(label.text(), "Клетка: —")
        holder = editor.palette.parentWidget()
        label_top = label.mapTo(holder, QPoint(0, 0)).y()
        sub_top = editor.lbl_sub.mapTo(holder, QPoint(0, 0)).y()
        self.assertGreater(label_top, sub_top)
        bottom = label_top + label.height()
        self.assertLessEqual(holder.height() - bottom, 12)

        rect = editor.board.board_rect()
        cs = rect.width() / 32.0

        def cell_pos(gx: int, gy: int) -> QPoint:
            return QPoint(int(rect.x() + (gx + 0.5) * cs),
                          int(rect.y() + (gy + 0.5) * cs))

        QTest.mouseMove(editor.board, cell_pos(5, 7))
        _pump(30)
        self.assertEqual(label.text(), "Клетка: (6, 8)")
        QTest.mouseMove(editor.board, cell_pos(31, 31))
        _pump(30)
        self.assertEqual(label.text(), "Клетка: (32, 32)")
        # Moving the pointer off the board clears the coordinate readout.
        QTest.mouseMove(editor.palette, QPoint(6, 6))
        _pump(30)
        self.assertEqual(label.text(), "Клетка: —")

    def test_setting_objects_show_red_corner_marker(self):
        editor = self.make_editor()
        base = [list(r) for r in template_level("Markers").rows]
        base[10][10] = "X"
        base[10][12] = "f"
        base[10][14] = "P"
        base[10][15] = "P"
        rows = tuple("".join(r) for r in base)
        editor.set_pack([Level(1, "Markers", rows)], 0)
        _pump(30)
        self.assertEqual(editor.board.setting_cells(), ())

        # Message, Surprise and teleport settings all mark their cells.
        self.assertTrue(editor.edit_object_settings(12, 10, message="Забор"))
        _pump(20)
        self.assertIn((12, 10), editor.board.setting_cells())
        self.assertTrue(editor.edit_object_settings(
            10, 10, min_masks=1, extra_moves=-2))
        _pump(20)
        self.assertIn((10, 10), editor.board.setting_cells())
        self.assertTrue(editor.edit_object_settings(14, 10, teleport_id=4))
        self.assertTrue(editor.edit_object_settings(15, 10, teleport_id=4))
        _pump(20)
        self.assertIn((14, 10), editor.board.setting_cells())
        self.assertIn((15, 10), editor.board.setting_cells())

        # The top-right corner of a configured cell is painted red.
        img = editor.board.grab().toImage()
        rect = editor.board.board_rect()
        cs = rect.width() / 32.0
        sx = img.width() / max(1, editor.board.width())
        sy = img.height() / max(1, editor.board.height())
        right = rect.x() + 13 * cs
        top = rect.y() + 10 * cs
        red = img.pixelColor(int((right - cs * 0.07) * sx),
                             int((top + cs * 0.07) * sy))
        self.assertGreater(red.red(), 200)
        self.assertLess(red.green(), 120)
        self.assertLess(red.blue(), 120)

        # Clearing a setting removes the marker; undo restores it.
        self.assertTrue(editor.edit_object_settings(12, 10, message=""))
        _pump(20)
        self.assertNotIn((12, 10), editor.board.setting_cells())
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertIn((12, 10), editor.board.setting_cells())

        # Overwriting the object drops its settings and marker; undo restores.
        editor.board.apply_cell(10, 10, ".")
        _pump(30)
        self.assertNotIn((10, 10), editor.board.setting_cells())
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertIn((10, 10), editor.board.setting_cells())

    def test_level_message_dialogs_undo_and_pack_roundtrip(self):
        editor = self.make_editor()
        self.assertEqual(editor.btn_start_msg.text(), "Стартовое сообщение…")
        self.assertEqual(editor.btn_final_msg.text(), "Финальное сообщение…")

        editor.btn_start_msg.click()
        _pump(30)
        dlg = editor._level_msg_dialog
        self.assertIsNotNone(dlg)
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.kind, "start")
        self.assertEqual(dlg.edit_message.toPlainText(), "")
        # The macro helper inserts the visible identifier+name token, while
        # the stored message contains only the identifier.
        combo = dlg.combo_macro
        idx = combo.findData("s")
        self.assertGreaterEqual(idx, 0)
        self.assertEqual(combo.itemText(idx), "s — Рыба")
        combo.setCurrentIndex(idx)
        dlg.btn_insert_macro.click()
        self.assertEqual(dlg.edit_message.toPlainText(), "[s: Рыба]")
        dlg.edit_message.setPlainText("Привет, [s: Рыба]!\nВперёд.")
        dlg.accept()
        _pump(30)
        settings = editor.current_level().settings
        self.assertEqual(settings.start_message, "Привет, [s]!\nВперёд.")
        self.assertEqual(editor.btn_start_msg.text(), "Стартовое сообщение  ✓")
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertTrue(editor.validation_of(0).ok)

        dlg2 = editor.open_level_message_dialog("final")
        self.assertIsNotNone(dlg2)
        self.assertEqual(dlg2.kind, "final")
        self.assertEqual(dlg2.edit_message.toPlainText(), "")
        dlg2.edit_message.setPlainText("Победа!\n[K: Кристалл]")
        dlg2.accept()
        _pump(30)
        settings = editor.current_level().settings
        self.assertEqual(settings.final_message, "Победа!\n[K]")
        self.assertEqual(editor.btn_final_msg.text(), "Финальное сообщение  ✓")

        # Both messages survive saving/loading a map pack.
        path = self._case_dir / "story.json"
        editor.save_pack(path)
        loaded = load_map_file(path)
        self.assertEqual(loaded[0].settings.start_message,
                         "Привет, [s]!\nВперёд.")
        self.assertEqual(loaded[0].settings.final_message,
                         "Победа!\n[K]")
        # Reopening shows identifier + current name again, and the JSON
        # configuration contains identifiers only.
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["maps"][0]["settings"]["start_message"],
                         "Привет, [s]!\nВперёд.")
        reopened = editor.open_level_message_dialog("start")
        self.assertIsNotNone(reopened)
        self.assertEqual(reopened.edit_message.toPlainText(),
                         "Привет, [s: Рыба]!\nВперёд.")
        reopened.reject()

        # Undo restores settings and the button indicators.
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings.final_message, "")
        self.assertEqual(editor.btn_final_msg.text(), "Финальное сообщение…")
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings.start_message, "")
        self.assertEqual(editor.btn_start_msg.text(), "Стартовое сообщение…")

        # Cell-level transformations never drop the level-wide messages.
        story = LevelSettings(start_message="S", final_message="F")
        self.assertEqual(
            editor._settings_without_rect(story, (1, 1, 2, 2)).start_message,
            "S")
        self.assertEqual(
            editor._settings_after_paste(story, [], {}).final_message, "F")
        self.assertEqual(
            editor._swap_cell_settings(story, (2, 2), (3, 3)).start_message,
            "S")

    def test_hide_fog_checkbox_forced_by_loaded_fog_map(self):
        from xorclone import config
        with mock.patch.object(config, "SHOW_NEW_OBJECTS", False):
            editor = self.make_editor(unlocked=False)
            rows = template_level("Fog map").rows
            editor.set_pack([
                Level(1, "No fog", rows),
                Level(2, "With fog", rows,
                      LevelSettings(dense_fog=((13, 15), (14, 15)))),
            ], 0)
            _pump(30)
            self.assertFalse(editor.chk_hide_fog.isVisible())
            self.assertNotIn("~", editor.palette.order())
            # Switching to a map that actually contains dense fog shows the
            # checkbox even though new objects are locked.
            editor.list_maps.setCurrentRow(1)
            _pump(30)
            self.assertTrue(editor.chk_hide_fog.isVisible())
            self.assertFalse(editor.chk_hide_fog.isChecked())
            editor.chk_hide_fog.click()
            _pump(30)
            self.assertTrue(editor.board.fog_hidden())
            # Switching back to a map without fog hides it again.
            editor.list_maps.setCurrentRow(0)
            _pump(30)
            self.assertFalse(editor.chk_hide_fog.isVisible())
            self.assertFalse(editor.chk_hide_fog.isChecked())
            self.assertFalse(editor.board.fog_hidden())

    def test_hide_fog_checkbox_only_hides_editor_overlay(self):
        from xorclone.levelkit import DENSE_FOG_CHAR

        editor = self.make_editor()
        rows = template_level("Hide fog").rows
        editor.set_pack([
            Level(1, "Hide fog", rows,
                  LevelSettings(dense_fog=((13, 15), (14, 15))))
        ], 0)
        board = editor.board
        editor.dirty = False
        self.assertFalse(editor.chk_hide_fog.isChecked())
        self.assertFalse(board.fog_hidden())
        _pump(20)

        def cell_color(gx: int, gy: int):
            rect = board.board_rect()
            cs = rect.width() / 32.0
            img = board.grab().toImage()
            scale = img.width() / float(max(1, board.width()))
            px = int(round((rect.x() + (gx + 0.5) * cs) * scale))
            py = int(round((rect.y() + (gy + 0.5) * cs) * scale))
            return img.pixelColor(px, py).getRgb()

        shown = cell_color(13, 15)
        editor.chk_hide_fog.click()
        _pump(30)
        self.assertTrue(editor.chk_hide_fog.isChecked())
        self.assertTrue(board.fog_hidden())
        hidden = cell_color(13, 15)
        self.assertNotEqual(shown, hidden)
        # The layer is only hidden visually: data, dirty flag and fog count
        # are unchanged.
        self.assertEqual(editor.current_level().settings.dense_fog,
                         ((13, 15), (14, 15)))
        self.assertEqual(board.dense_fog(), ((13, 15), (14, 15)))
        self.assertFalse(editor.dirty)

        editor.chk_hide_fog.click()
        _pump(30)
        self.assertFalse(editor.chk_hide_fog.isChecked())
        self.assertFalse(board.fog_hidden())
        self.assertEqual(cell_color(13, 15), shown)

        # Picking the dense-fog brush brings the overlay back for editing.
        editor.chk_hide_fog.click()
        _pump(20)
        self.assertTrue(board.fog_hidden())
        editor.palette.set_tile(DENSE_FOG_CHAR)
        editor._on_tile_changed(DENSE_FOG_CHAR)
        _pump(20)
        self.assertFalse(editor.chk_hide_fog.isChecked())
        self.assertFalse(board.fog_hidden())

    def test_double_click_opens_object_settings_and_undo_restores(self):
        from PySide6.QtCore import QPoint

        editor = self.make_editor()
        rows = [list(r) for r in template_level("Settings").rows]
        rows[10][10] = "X"     # Surprise
        rows[10][12] = "f"     # fence
        rows = tuple("".join(r) for r in rows)
        editor.set_pack([Level(1, "Settings", rows)], 0)
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        editor.dirty = False

        def cell_pos(x: int, y: int) -> QPoint:
            rect = editor.board.board_rect()
            cs = rect.width() / 32.0
            return QPoint(int(rect.x() + (x + 0.5) * cs),
                          int(rect.y() + (y + 0.5) * cs))

        # A different brush is active: double click must not overwrite the X.
        editor.palette.set_tile("m")
        editor._on_tile_changed("m")
        QTest.mouseDClick(editor.board, Qt.MouseButton.LeftButton,
                          pos=cell_pos(10, 10))
        _pump(60)
        self.assertEqual(editor.board.rows()[10][10], "X")
        self.assertEqual(len(editor._undo_stack), 0)
        dlg = editor._settings_dialog
        self.assertIsNotNone(dlg)
        self.assertTrue(dlg.isVisible())
        self.assertEqual(dlg.char, "X")
        self.assertIsNotNone(dlg.spin_min_masks)
        dlg.spin_min_masks.setValue(2)
        dlg.edit_message.setPlainText("Секрет!")
        dlg.accept()
        _pump(60)
        settings = editor.current_level().settings
        self.assertEqual(settings.messages, ((10, 10, "Секрет!"),))
        self.assertEqual(settings.min_masks, ((10, 10, 2),))
        self.assertTrue(editor.dirty)
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertTrue(editor.btn_play.isEnabled())
        self.assertIsNone(editor._settings_dialog)

        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings.messages, ())
        self.assertEqual(editor.current_level().settings.min_masks, ())
        self.assertFalse(editor.dirty)
        self.assertTrue(editor.redo())
        _pump(20)
        self.assertEqual(editor.current_level().settings.min_masks, ((10, 10, 2),))

        # Double click on a fence edits its message only (no counter field).
        QTest.mouseDClick(editor.board, Qt.MouseButton.LeftButton,
                          pos=cell_pos(12, 10))
        _pump(60)
        self.assertEqual(editor.board.rows()[10][12], "f")
        dlg = editor._settings_dialog
        self.assertIsNotNone(dlg)
        self.assertEqual(dlg.char, "f")
        self.assertIsNone(dlg.spin_min_masks)
        dlg.edit_message.setPlainText("Не трогать, ")
        cursor = dlg.edit_message.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        dlg.edit_message.setTextCursor(cursor)
        dlg.combo_macro.setCurrentIndex(dlg.combo_macro.findData("s"))
        dlg.btn_insert_macro.click()
        self.assertIn("[s: Рыба]", dlg.edit_message.toPlainText())
        dlg.edit_message.insertPlainText("!")
        dlg.accept()
        _pump(60)
        settings = editor.current_level().settings
        self.assertEqual(settings.message_at(12, 10), "Не трогать, [s]!")
        self.assertEqual(settings.min_masks, ((10, 10, 2),))

        # A single click that overwrites a configured object still paints it
        # after the double-click delay and drops its stale settings.
        editor.palette.set_tile(".")
        editor._on_tile_changed(".")
        QTest.mouseClick(editor.board, Qt.MouseButton.LeftButton,
                         pos=cell_pos(10, 10))
        _pump(30)
        self.assertEqual(editor.board.rows()[10][10], "X")  # still deferred
        self.assertEqual(editor.current_level().settings.min_masks, ((10, 10, 2),))
        _pump(700)
        self.assertEqual(editor.board.rows()[10][10], ".")
        self.assertEqual(editor.current_level().settings.min_masks, ())
        self.assertEqual(editor.current_level().settings.message_at(12, 10),
                         "Не трогать, [s]!")

    def test_surprise_extra_moves_dialog_validation_and_copy(self):
        editor = self.make_editor()
        base = [list(r) for r in template_level("Moves").rows]
        base[10][10] = "X"
        base[10][12] = "f"
        rows = tuple("".join(r) for r in base)
        editor.set_pack([Level(1, "Moves", rows)], 0)

        # Extra moves belong to the Surprise box only.
        self.assertFalse(editor.edit_object_settings(12, 10, extra_moves=3))
        self.assertTrue(editor.edit_object_settings(10, 10, extra_moves=4))
        settings = editor.current_level().settings
        self.assertEqual(settings.extra_moves, ((10, 10, 4),))
        self.assertEqual(settings.extra_moves_at(10, 10), 4)
        self.assertTrue(editor.edit_object_settings(10, 10, min_masks=2))
        self.assertEqual(editor.current_level().settings.min_masks,
                         ((10, 10, 2),))
        self.assertEqual(editor.current_level().settings.extra_moves,
                         ((10, 10, 4),))

        # The Surprise dialog shows and saves both fields.
        dlg = editor.open_object_settings(10, 10)
        self.assertIsNotNone(dlg)
        self.assertIsNotNone(dlg.spin_extra_moves)
        self.assertEqual(dlg.spin_min_masks.value(), 2)
        self.assertEqual(dlg.spin_extra_moves.value(), 4)
        dlg.spin_min_masks.setValue(1)
        dlg.spin_extra_moves.setValue(6)
        dlg.accept()
        _pump(40)
        settings = editor.current_level().settings
        self.assertEqual(settings.min_masks, ((10, 10, 1),))
        self.assertEqual(settings.extra_moves, ((10, 10, 6),))

        # Save/load keeps the extra-moves setting.
        path = self._case_dir / "moves.json"
        editor.save_pack(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["maps"][0]["settings"]["extra_moves"][0],
                         {"obj_coords": [10, 10], "moves": 6})
        editor.set_pack([template_level("Other")], 0)
        loaded = editor.load_pack(path)
        self.assertEqual(loaded[0].settings.extra_moves, ((10, 10, 6),))

        # Swapping cells moves extra moves together with the X tile.
        swapped = editor._swap_cell_settings(loaded[0].settings,
                                             (10, 10), (11, 10))
        self.assertEqual(swapped.extra_moves, ((11, 10, 6),))

        # Overwriting X prunes its extra-moves setting.
        editor.set_pack([
            Level(1, "Prune", rows, LevelSettings(extra_moves=((10, 10, 4),))),
        ], 0)
        self.assertTrue(editor.board.apply_cell(10, 10, "."))
        _pump(20)
        self.assertEqual(editor.current_level().settings.extra_moves, ())

        # Clipboard copies extra moves with the Surprise tile.
        editor.set_pack([
            Level(1, "Clip", rows, LevelSettings(extra_moves=((10, 10, 4),))),
        ], 0)
        editor.board.set_selection((10, 10, 10, 10))
        _pump(10)
        self.assertTrue(editor.copy_selection())
        self.assertEqual(editor.clipboard_settings["extra_moves"],
                         {(0, 0): 4})
        editor.board.clear_selection()
        self.assertTrue(editor.board.apply_cell(10, 10, "."))
        _pump(20)
        editor.board.set_selection((20, 20, 20, 20))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        _pump(20)
        self.assertEqual(editor.current_level().settings.extra_moves,
                         ((20, 20, 4),))

        # Undo/redo of the extra-moves edit.
        editor.set_pack([Level(1, "Undo", rows)], 0)
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        self.assertTrue(editor.edit_object_settings(10, 10, extra_moves=5))
        self.assertTrue(editor.undo())
        self.assertEqual(editor.current_level().settings.extra_moves, ())
        self.assertTrue(editor.redo())
        self.assertEqual(editor.current_level().settings.extra_moves,
                         ((10, 10, 5),))

    def test_surprise_negative_moves_dialog_and_roundtrip(self):
        editor = self.make_editor()
        base = [list(r) for r in template_level("Penalty").rows]
        base[10][10] = "X"
        base[10][12] = "f"
        rows = tuple("".join(r) for r in base)
        editor.set_pack([Level(1, "Penalty", rows)], 0)

        # Negative moves are accepted only on the Surprise box.
        self.assertFalse(editor.edit_object_settings(12, 10, extra_moves=-3))
        self.assertTrue(editor.edit_object_settings(10, 10, extra_moves=-4))
        self.assertEqual(editor.current_level().settings.extra_moves,
                         ((10, 10, -4),))
        self.assertEqual(editor.current_level().settings.extra_moves_at(10, 10),
                         -4)

        dlg = editor.open_object_settings(10, 10)
        self.assertIsNotNone(dlg)
        self.assertIsNotNone(dlg.spin_extra_moves)
        self.assertLessEqual(dlg.spin_extra_moves.minimum(), -999)
        self.assertEqual(dlg.spin_extra_moves.value(), -4)
        dlg.spin_extra_moves.setValue(-7)
        dlg.accept()
        _pump(40)
        self.assertEqual(editor.current_level().settings.extra_moves,
                         ((10, 10, -7),))

        path = self._case_dir / "penalty.json"
        editor.save_pack(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["maps"][0]["settings"]["extra_moves"][0],
                         {"obj_coords": [10, 10], "moves": -7})
        editor.set_pack([template_level("Other")], 0)
        loaded = editor.load_pack(path)
        self.assertEqual(loaded[0].settings.extra_moves, ((10, 10, -7),))
        self.assertEqual(loaded[0].settings.extra_moves_at(10, 10), -7)

    def test_only_one_surprise_can_be_placed_or_pasted(self):
        editor = self.make_editor()
        editor.set_pack([template_level("One X")], 0)
        self.assertTrue(editor.board.apply_cell(10, 10, "X"))
        self.assertEqual(editor.board.count_char("X"), 1)
        self.assertFalse(editor.board.apply_cell(11, 10, "X"))
        self.assertEqual(editor.board.count_char("X"), 1)
        # Pasting a block with two X's places only the first one.
        editor.set_pack([template_level("Paste X")], 0)
        rect = editor.board.apply_block(("XX",), 10, 10)
        self.assertIsNotNone(rect)
        self.assertEqual(editor.board.count_char("X"), 1)
        self.assertEqual(editor.board.rows()[10][10:12], "X.")
        # The validation error also blocks a loaded map with two X's.
        rows = [list(r) for r in template_level("Two X").rows]
        rows[10][10] = "X"
        rows[10][12] = "X"
        editor.set_pack([Level(1, "Two X", tuple("".join(r) for r in rows))], 0)
        self.assertFalse(editor.btn_play.isEnabled())
        from xorclone.objects import object_short_name
        self.assertTrue(any(object_short_name("X") in e
                            for e in editor.validation_of(0).errors))

    def test_object_settings_validation_rejections_and_pack_roundtrip(self):
        editor = self.make_editor()
        rows = [list(r) for r in template_level("Pack").rows]
        rows[10][10] = "X"
        rows[10][12] = "f"
        rows[10][5] = "s"
        rows = tuple("".join(r) for r in rows)
        editor.set_pack([Level(1, "Pack", rows)], 0)
        # Fish (movable) cannot carry a message; non-Surprise cannot store a counter.
        self.assertFalse(editor.edit_object_settings(5, 10, message="Нет"))
        self.assertFalse(editor.edit_object_settings(12, 10, min_masks=2))
        self.assertTrue(editor.edit_object_settings(10, 10, min_masks=1))
        self.assertTrue(editor.edit_object_settings(12, 10, message="Забор"))
        settings = editor.current_level().settings
        self.assertEqual(settings.min_masks, ((10, 10, 1),))
        self.assertEqual(settings.messages, ((12, 10, "Забор"),))
        # Clearing one property keeps the other ones intact.
        self.assertTrue(editor.edit_object_settings(12, 10, message=""))
        self.assertEqual(editor.current_level().settings.messages, ())
        self.assertEqual(editor.current_level().settings.min_masks, ((10, 10, 1),))
        self.assertTrue(editor.undo())
        self.assertEqual(editor.current_level().settings.message_at(12, 10), "Забор")
        editor.edit_object_settings(10, 10, message="Тут счётчик")
        self.assertTrue(editor.edit_object_settings(10, 10, min_masks=2))
        expected_settings = editor.current_level().settings

        # Duplicating a map keeps its settings attached to the copy.
        editor._on_duplicate()
        self.assertEqual(editor.levels[-1].settings.min_masks, ((10, 10, 2),))
        self.assertEqual(editor.levels[-1].settings.messages,
                         ((10, 10, "Тут счётчик"), (12, 10, "Забор")))
        editor._on_delete()

        # Saving/exporting keeps settings in a separate block and reloads them.
        path = self._case_dir / "settings.json"
        editor.save_pack(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["maps"][0]["settings"]["min_mask_count"][0],
                         {"obj_coords": [10, 10], "counter": 2})
        self.assertEqual(payload["maps"][0]["rows"], list(rows))
        editor.set_pack([template_level("Other")], 0)
        loaded = editor.load_pack(path)
        self.assertEqual(loaded[0].settings, expected_settings)
        self.assertEqual(editor.current_level().settings.min_masks, ((10, 10, 2),))
        self.assertIn("settings.json", editor.lbl_sub.text())

        # Reordering maps keeps each map's settings with it.
        editor.set_pack([
            Level(1, "B", rows, LevelSettings(min_masks=((10, 10, 1),))),
            Level(2, "A", template_level("A").rows,
                  LevelSettings(messages=((12, 10, "B-забор"),))),
        ], 0)
        self.assertTrue(editor.move_level(0, 1))
        self.assertEqual([lv.title for lv in editor.levels], ["A", "B"])
        self.assertEqual(editor.levels[0].settings.message_at(12, 10), "B-забор")
        self.assertEqual(editor.levels[1].settings.min_masks, ((10, 10, 1),))

        # Loaded invalid settings block Play and explain the problem.
        bad = Level(1, "Bad", rows,
                    LevelSettings(messages=((5, 10, "Рыба"),),
                                  min_masks=((10, 10, 99),)))
        editor.set_pack([bad], 0)
        self.assertFalse(editor.btn_play.isEnabled())
        self.assertFalse(editor.validation_of(0).ok)
        self.assertIn("неподвижн", editor.lbl_notes.text().lower()
                      + editor.validation_of(0).summary().lower()
                      + " ".join(editor.validation_of(0).errors))
        # Double click on a movable object only warns, no settings dialog.
        self.assertIsNone(editor.open_object_settings(5, 10))
        with mock.patch("xorclone.editor.dialogs.show_warning") as warn:
            editor._on_board_double_click(5, 10, "s")
            self.assertEqual(warn.call_count, 1)
        self.assertIsNone(editor._settings_dialog)
        # The Surprise dialog opens directly and can be dismissed with reject.
        dlg = editor.open_object_settings(10, 10)
        self.assertIsNotNone(dlg)
        dlg.reject()
        _pump(40)
        self.assertIsNone(editor._settings_dialog)

    def test_save_load_export_embeddable_formats(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        editor.edit_title.setText("Alpha Edited")
        editor._on_title_edited("Alpha Edited")
        editor.board.apply_cell(11, 11, "m")

        json_path = self._case_dir / "pack.json"
        returned = editor.save_pack(json_path)
        self.assertEqual(returned, json_path)
        self.assertFalse(editor.dirty)
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["format"], "xorclone-map-pack")
        self.assertEqual([m["title"] for m in payload["maps"]], ["Alpha Edited", "Beta"])
        loaded = load_map_file(json_path)
        self.assertEqual(loaded[0].rows[11][11], "m")

        py_path = self._case_dir / "pack.py"
        editor.export_set(py_path)
        self.assertIn("LEVEL_MAPS", py_path.read_text(encoding="utf-8"))
        editor.set_pack([template_level("Other")], 0)
        reopened = editor.load_pack(py_path)
        self.assertEqual([lv.title for lv in reopened], ["Alpha Edited", "Beta"])
        self.assertEqual(editor.current_level().rows[11][11], "m")
        self.assertIn("pack.py", editor.lbl_sub.text())

        txt_path = self._case_dir / "solo.txt"
        editor.set_pack([template_level("Solo")], 0)
        editor.save_pack(txt_path)
        self.assertEqual(len(editor.load_pack(txt_path)), 1)

    def test_open_file_bar_direct_save_and_close(self):
        editor = self.make_editor()
        self.assertIsNone(editor.file_path)
        self.assertTrue(editor.file_bar.isHidden())
        self.assertEqual(editor.btn_save.text(), "Сохранить…")
        editor.set_pack(_custom_pack(), 0)
        editor.board.apply_cell(11, 11, "m")
        _pump(20)
        path = self._case_dir / "bar_test.json"
        with mock.patch("xorclone.editor.QFileDialog.getSaveFileName",
                        return_value=(str(path),
                                      "Набор карт XOR (*.json *.xormap)")) as dlg:
            editor._on_save()
        self.assertEqual(dlg.call_count, 1)
        self.assertEqual(editor.file_path, path.resolve())
        self.assertTrue(editor.file_bar.isVisible())
        self.assertIn(path.name, editor.lbl_file_path.text())
        self.assertIn(str(path.resolve()), editor.lbl_file_path.text())
        self.assertIn(path.name, editor.lbl_sub.text())
        self.assertEqual(editor.btn_save.text(), "Сохранить")
        self.assertFalse(editor.dirty)

        # Subsequent saves write directly to the same file without a dialog.
        editor.board.apply_cell(12, 11, "m")
        _pump(20)
        self.assertTrue(editor.dirty)
        with mock.patch("xorclone.editor.QFileDialog.getSaveFileName") as dlg:
            editor._on_save()
        dlg.assert_not_called()
        self.assertFalse(editor.dirty)
        self.assertEqual(load_map_file(path)[0].rows[11][12], "m")

        # Closing a dirty file asks first; reject keeps the file open.
        editor.board.apply_cell(13, 11, "m")
        _pump(20)
        with mock.patch("xorclone.editor.dialogs.ask_confirm",
                        return_value=False) as ask:
            editor._on_close_file()
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(editor.file_path, path.resolve())
        self.assertTrue(editor.file_bar.isVisible())

        # Accept resets to a clean draft, hides the bar and clears history.
        with mock.patch("xorclone.editor.dialogs.ask_confirm",
                        return_value=True) as ask:
            editor._on_close_file()
        self.assertEqual(ask.call_count, 1)
        self.assertIsNone(editor.file_path)
        self.assertFalse(editor.file_bar.isVisible())
        self.assertEqual(editor.btn_save.text(), "Сохранить…")
        self.assertFalse(editor.dirty)
        self.assertEqual(len(editor.levels), 1)
        self.assertEqual(editor.levels[0].title, "Новая карта")
        self.assertEqual(editor.lbl_sub.text(), "32×32 · рамка заблокирована")
        self.assertFalse(editor.undo())

    def test_load_pack_error_keeps_existing_set(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        bad = self._case_dir / "broken.json"
        bad.write_text("{broken", encoding="utf-8")
        with self.assertRaises(MapFileError):
            editor.load_pack(bad)
        self.assertEqual([lv.title for lv in editor.levels], ["Alpha", "Beta"])

    def test_export_embedded_json_and_python(self):
        editor = self.make_editor()
        embedded = embedded_levels()
        json_path = self._case_dir / "embedded.json"
        editor.export_embedded(json_path)
        loaded = load_map_file(json_path)
        self.assertEqual(len(loaded), LEVEL_COUNT)
        self.assertEqual([lv.rows for lv in loaded], [lv.rows for lv in embedded])
        py_path = self._case_dir / "embedded.py"
        editor.export_embedded(py_path)
        loaded_py = load_map_file(py_path)
        self.assertEqual([lv.rows for lv in loaded_py], [lv.rows for lv in embedded])
        self.assertIn("встроенн", editor.lbl_sub.text().lower())

    def test_completed_builtin_levels_only_combo_and_export(self):
        editor = self.make_editor(unlocked=False)
        self.assertFalse(editor.combo_builtin.isEnabled())
        self.assertFalse(editor.act_export_builtin.isEnabled())
        self.assertIsNone(editor.load_builtin(1))
        with self.assertRaises(MapFileError):
            editor.export_embedded(self._case_dir / "none.json")

        editor.save.completed = {
            1: {"moves": 10, "score": 10},
            2: {"moves": 20, "score": 20},
        }
        editor.refresh_visibility()
        self.assertTrue(editor.combo_builtin.isEnabled())
        self.assertTrue(editor.act_export_builtin.isEnabled())
        data = [editor.combo_builtin.itemData(i)
                for i in range(1, editor.combo_builtin.count())]
        self.assertEqual(data, [1, 2])
        added = editor.load_builtin(2)
        self.assertIsNotNone(added)
        self.assertEqual(added.rows, embedded_levels()[1].rows)
        # Level 3 is open but not completed yet -> not available for export.
        self.assertIsNone(editor.load_builtin(3))
        # Adding level 2 made the working set dirty (with an undo step).
        self.assertTrue(editor.undo())

        path = self._case_dir / "completed_builtin.json"
        editor.export_embedded(path)
        loaded = load_map_file(path)
        self.assertEqual([lv.number for lv in loaded], [1, 2])
        self.assertEqual([lv.rows for lv in loaded],
                         [embedded_levels()[0].rows,
                          embedded_levels()[1].rows])

    def test_completed_hard_levels_are_available_in_builtin_picker(self):
        editor = self.make_editor(unlocked=False)
        editor.save.completed = {
            n: {"moves": n, "score": n} for n in range(1, LEVEL_COUNT + 1)
        }
        # Hard variants may be passed in any order, not only left to right.
        editor.save.hard_completed = {
            13: {"moves": 130, "score": 130},
            2: {"moves": 20, "score": 20},
        }
        editor.refresh_visibility()
        hard = hard_levels()
        labels = [editor.combo_builtin.itemText(i)
                  for i in range(1, editor.combo_builtin.count())]
        self.assertEqual(len(labels), LEVEL_COUNT + 2)
        self.assertTrue(any("02 ·" in x and "★ усложнённый" in x for x in labels))
        self.assertTrue(any("13 ·" in x and "★ усложнённый" in x for x in labels))
        # Only completed hard variants are offered; the rest remain hidden.
        self.assertFalse(any(x.startswith("06 ·") and "усложнённый" in x
                             for x in labels))
        added = editor.load_builtin(13, hard=True)
        self.assertIsNotNone(added)
        self.assertEqual(added.rows, hard[13].rows)
        self.assertEqual(added.settings, hard[13].settings)
        self.assertEqual(added.title, f"{hard[13].title} · копия")
        self.assertIsNone(editor.load_builtin(6, hard=True))

        editor.save.hard_completed = {}
        editor.refresh_visibility()
        labels = [editor.combo_builtin.itemText(i)
                  for i in range(1, editor.combo_builtin.count())]
        self.assertEqual(len(labels), LEVEL_COUNT)

    def test_show_all_levels_lists_all_builtin_and_hard_variants(self):
        with mock.patch.object(config, "SHOW_ALL_LEVELS", True):
            editor = self.make_editor(unlocked=False)
            hard = hard_levels()
            self.assertTrue(editor.combo_builtin.isEnabled())
            labels = [editor.combo_builtin.itemText(i)
                      for i in range(1, editor.combo_builtin.count())]
            self.assertEqual(len(labels), LEVEL_COUNT + len(hard))
            for lv in embedded_levels():
                self.assertIn(f"{lv.number:02d} · {lv.title}", labels)
            hard_items = {}
            for i in range(1, editor.combo_builtin.count()):
                label = editor.combo_builtin.itemText(i)
                if "усложнённый" in label:
                    hard_items[editor.combo_builtin.itemData(i)] = i
            self.assertEqual(sorted(hard_items), sorted(hard))
            for number, lv in hard.items():
                self.assertIn(lv.title,
                              editor.combo_builtin.itemText(hard_items[number]))

            # Selecting a hard variant from the combo appends a copy with settings.
            before = len(editor.levels)
            number = max(hard_items)
            editor._on_builtin_picked(hard_items[number])
            _pump(20)
            self.assertEqual(len(editor.levels), before + 1)
            added = editor.levels[-1]
            self.assertEqual(added.rows, hard[number].rows)
            self.assertEqual(added.settings, hard[number].settings)
            self.assertIn(hard[number].title, added.title)
            self.assertIn("копия", added.title)
            self.assertEqual(editor.combo_builtin.currentIndex(), 0)
            self.assertTrue(editor.undo())

            # Base levels that were not completed are available too.
            base_copy = editor.load_builtin(1)
            self.assertIsNotNone(base_copy)
            self.assertEqual(base_copy.rows, embedded_levels()[0].rows)
            hard_copy = editor.load_builtin(6, hard=True)
            self.assertIsNotNone(hard_copy)
            self.assertEqual(hard_copy.rows, hard[6].rows)
            self.assertEqual(hard_copy.settings, hard[6].settings)
            with mock.patch.object(config, "SHOW_ALL_LEVELS", False):
                self.assertIsNone(editor.load_builtin(6, hard=True))

    def test_play_signal_carries_validated_pack(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        editor.board.apply_cell(11, 11, "m")
        spy = QSignalSpy(editor.play_requested)
        editor._on_play()
        _pump(30)
        self.assertEqual(spy.count(), 1)
        levels_arg, index_arg = spy.at(0)
        self.assertEqual(int(index_arg), 0)
        self.assertEqual([lv.title for lv in levels_arg], ["Alpha", "Beta"])
        self.assertEqual(levels_arg[0].rows[11][11], "m")

        editor.set_pack(_custom_pack(), 1)
        editor._on_play()
        _pump(30)
        self.assertEqual(spy.count(), 2)
        _levels, index_arg = spy.at(1)
        self.assertEqual(int(index_arg), 1)

    def test_play_set_emits_first_card(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 1)
        spy = QSignalSpy(editor.play_requested)
        editor._on_play_set()
        _pump(30)
        self.assertEqual(spy.count(), 1)
        _levels, index_arg = spy.at(0)
        self.assertEqual(int(index_arg), 0)

    def test_screenshot_button_copies_board_image_to_clipboard(self):
        editor = self.make_editor()
        self.assertEqual(editor.btn_screenshot.text(), "Скриншот")
        self.assertTrue(editor.btn_screenshot.isVisible())
        self.assertIn("буфер", editor.btn_screenshot.toolTip().lower())
        self.assertTrue(editor.board.apply_cell(12, 12, "m"))
        _pump(20)
        clipboard = QApplication.clipboard()
        clipboard.clear()
        editor.btn_screenshot.click()
        _pump(30)
        image = clipboard.image()
        self.assertFalse(image.isNull())
        # 1024 px map + one-cell (32 px) frame on both sides + 64 px title bar.
        self.assertEqual((image.width(), image.height()), (1088, 1152))
        # The copied image is an opaque map picture, not an empty pixmap.
        self.assertEqual(image.pixelColor(0, 0).alpha(), 255)
        self.assertNotEqual(image.pixelColor(0, 0).rgb(),
                            image.pixelColor(544, 600).rgb())
        # The frame pixels outside the map use the frame band colour.
        self.assertEqual(image.pixelColor(5, 200).name(), "#0b1730")

    def test_rendering_smoke_at_small_size(self):
        editor = self.make_editor()
        editor.resize(1180, 840)
        _pump(60)
        self.assertEqual(editor.width(), 1180)
        self.assertEqual(editor.height(), 840)
        # the selection/clipboard controls stay inside the visible panel
        holder = editor.palette.parentWidget()
        for btn in (editor.btn_select, editor.btn_copy, editor.btn_cut,
                    editor.btn_paste, editor.btn_match, editor.lbl_selection):
            bottom = btn.mapTo(editor, QPoint(0, 0)).y() + btn.height()
            self.assertLessEqual(bottom, editor.height(), btn.text())
            self.assertLessEqual(btn.mapTo(holder, QPoint(0, 0)).x() + btn.width(), holder.width())
        shot = editor.grab()
        self.assertFalse(shot.isNull())
        self.assertGreater(shot.width(), 1000)

    def test_default_map_is_open_and_palette_offers_all_new_tiles(self):
        editor = self.make_editor()
        rows = editor.board.rows()
        # only the outer one-cell frame is made of walls; everything inside
        # is open floor with shields, masks and the exit
        self.assertEqual(rows[0], "#" * 32)
        self.assertEqual(rows[31], "#" * 32)
        for y in range(1, 31):
            self.assertEqual(rows[y][0], "#")
            self.assertEqual(rows[y][31], "#")
            self.assertNotIn("#", rows[y][1:31])
            self.assertNotIn("!", rows[y])
        self.assertTrue(editor.validation_of(0).ok)
        # the cracked wall and every extended object are offered as brushes
        editor.palette.set_tile("m")
        for ch in "*!ruhqfeilLoNn><^vzXKO":
            editor.palette.set_tile(ch)
            self.assertEqual(editor.palette.tile, ch)
        editor.palette.set_tile("m")
        self.assertEqual(editor.palette.tile, "m")
        self.assertFalse(hasattr(editor, "btn_cracked"))

    def test_extended_tiles_can_be_painted_and_stay_valid(self):
        editor = self.make_editor()
        placements = [
            ("i", 12, 12), ("f", 14, 12), ("l", 16, 12), ("z", 18, 12),
            ("L", 12, 14), ("o", 14, 14), ("n", 16, 14), ("N", 18, 14),
            (">", 12, 16), ("<", 14, 16), ("^", 16, 16), ("v", 18, 16),
            ("!", 12, 18), ("*", 20, 18),
        ]
        for ch, x, y in placements:
            with self.subTest(ch=ch):
                editor.palette.set_tile(ch)
                editor._on_tile_changed(ch)
                self.assertEqual(editor.palette.tile, ch)
                self.assertIn("Кисть", editor.lbl_tile.text())
                self.assertTrue(editor.board.apply_cell(x, y, ch))
                _pump(10)
                self.assertEqual(editor.current_level().rows[y][x], ch)
        _pump(20)
        validation = editor.validation_of(0)
        self.assertTrue(validation.ok, validation.errors)
        self.assertTrue(editor.btn_play.isEnabled())

    def test_editor_creates_and_keeps_locked_border(self):
        editor = self.make_editor()
        rows = editor.board.rows()
        for i in range(32):
            for x, y in ((i, 0), (31 - i, 31), (0, i), (31, 31 - i)):
                self.assertTrue(editor.board.is_locked(x, y))
                self.assertIn(rows[y][x], "#!")
                self.assertFalse(editor.board.apply_cell(x, y, "m"))
                self.assertFalse(editor.board.apply_cell(x, y, "."))
        self.assertEqual(editor.board.rows(), rows)

        # a level with a broken frame is repaired when loaded into the editor
        original = template_level().rows
        broken = list(original)
        broken[0] = "." * 32
        broken[31] = "G" * 32
        broken[16] = "." + original[16][1:31] + "A"
        editor.set_pack([Level(1, "Holes", tuple(broken))])
        fixed = editor.current_level().rows
        self.assertTrue(set(fixed[0]) <= {"#", "!"})
        self.assertTrue(set(fixed[31]) <= {"#", "!"})
        self.assertEqual(fixed[16][0], "#")
        self.assertEqual(fixed[16][31], "#")
        self.assertEqual(fixed[16][1:31], original[16][1:31])
        self.assertEqual(len(editor.current_level().rows[16]), 32)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertTrue(editor.btn_play.isEnabled())

        # editing and saving keep the closed frame
        self.assertTrue(editor.board.apply_cell(10, 10, "m"))
        path = self._case_dir / "bordered.json"
        editor.save_pack(path)
        saved = load_map_file(path)[0].rows
        self.assertTrue(set(saved[0]) <= {"#", "!"})
        self.assertTrue(set(saved[31]) <= {"#", "!"})
        self.assertTrue(all(r[0] in "#!" and r[31] in "#!" for r in saved))

    def test_clipboard_copy_cut_paste_and_survives_switches(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        board = editor.board
        self.assertIsNone(editor.clipboard)
        self.assertFalse(editor.btn_copy.isEnabled())
        self.assertFalse(editor.btn_cut.isEnabled())
        self.assertFalse(editor.btn_paste.isEnabled())
        self.assertFalse(editor.btn_match.isEnabled())
        # build a 2x2 patch and copy it
        source = {(10, 10): "m", (11, 10): "x", (10, 11): "g", (11, 11): "w"}
        for (x, y), ch in source.items():
            self.assertTrue(board.apply_cell(x, y, ch))
        _pump(20)
        board.set_selection((10, 10, 11, 11))
        _pump(20)
        self.assertTrue(editor.btn_copy.isEnabled())
        self.assertTrue(editor.btn_cut.isEnabled())
        self.assertTrue(editor.btn_match.isEnabled())
        self.assertTrue(editor.copy_selection())
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        self.assertTrue(editor.btn_paste.isEnabled())
        self.assertIn("2×2", editor.lbl_selection.text())
        self.assertIn("2×2", editor.lbl_selection.text().split("буфер")[-1])

        # paste at another interior spot
        board.set_selection((14, 14, 14, 14))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        self.assertEqual(board.rows()[14][14:16], "mx")
        self.assertEqual(board.rows()[15][14:16], "gw")
        self.assertEqual(board.selection(), (14, 14, 15, 15))

        # cut copies the block and erases the source to floor
        self.assertTrue(editor.cut_selection())
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        self.assertEqual(board.rows()[14][14:16], "..")
        self.assertEqual(board.rows()[15][14:16], "..")
        self.assertTrue(editor.dirty)

        # switching to another map clears the selection but keeps the clipboard
        editor.list_maps.setCurrentRow(1)
        _pump(20)
        self.assertEqual(editor.current, 1)
        self.assertEqual(editor.current_level().title, "Beta")
        self.assertIsNone(board.selection())
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        self.assertTrue(editor.btn_paste.isEnabled())
        self.assertFalse(editor.btn_copy.isEnabled())
        board.set_selection((12, 12, 12, 12))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        self.assertEqual(editor.current_level().rows[12][12:14], "mx")
        self.assertEqual(editor.current_level().rows[13][12:14], "gw")

        # loading a completely different pack keeps the clipboard
        editor.set_pack([template_level("Other")], 0)
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        self.assertTrue(editor.btn_paste.isEnabled())
        board.set_selection((16, 16, 16, 16))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        self.assertEqual(editor.current_level().rows[16][16:18], "mx")

        # new map, duplicate, builtin copy and loading from file keep it too
        editor._on_new()
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        editor._on_duplicate()
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        editor.load_builtin(1)
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        pack_path = self._case_dir / "other_pack.json"
        save_map_file(pack_path, [template_level("Saved")])
        editor.load_pack(pack_path)
        self.assertEqual(editor.clipboard, ("mx", "gw"))
        editor.set_pack(_custom_pack(), 1)
        self.assertEqual(editor.clipboard, ("mx", "gw"))

        # the clipboard content is independent from later edits of the source
        board.set_selection((15, 15, 15, 15))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        self.assertEqual(board.rows()[15][15:17], "mx")
        self.assertEqual(editor.clipboard, ("mx", "gw"))

    def test_drag_object_to_empty_cell_moves_tile_settings_and_fog(self):
        editor = self.make_editor()
        base = [list(r) for r in template_level("Drag").rows]
        base[10][10] = "P"
        rows = tuple("".join(r) for r in base)
        settings = LevelSettings(
            messages=((10, 10, "Портал"),),
            teleports=((10, 10, 2, True),),
            dense_fog=((10, 10),),
        )
        editor.set_pack([Level(1, "Drag", rows, settings)], 0)
        board = editor.board
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        editor.dirty = False

        def cell_pos(x: int, y: int) -> QPoint:
            rect = board.board_rect()
            cs = rect.width() / 32.0
            return QPoint(int(rect.x() + (x + 0.5) * cs),
                          int(rect.y() + (y + 0.5) * cs))

        QTest.mousePress(board, Qt.MouseButton.LeftButton,
                         pos=cell_pos(10, 10))
        _pump(10)
        QTest.mouseMove(board, cell_pos(12, 10))
        _pump(10)
        # Still dragging: the move is committed only on release, with preview.
        self.assertTrue(board._drag_active)
        self.assertEqual(board.rows()[10][10], "P")
        self.assertEqual(board.rows()[10][12], ".")
        self.assertFalse(board.grab().isNull())
        QTest.mouseMove(board, cell_pos(14, 10))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton,
                           pos=cell_pos(14, 10))
        _pump(30)
        self.assertEqual(board.rows()[10][10], ".")
        self.assertEqual(board.rows()[10][14], "P")
        moved = editor.current_level().settings
        self.assertEqual(moved.messages, ((14, 10, "Портал"),))
        self.assertEqual(moved.teleports, ((14, 10, 2, True),))
        self.assertEqual(moved.dense_fog, ((14, 10),))
        self.assertEqual(board.dense_fog(), ((14, 10),))
        self.assertTrue(editor.dirty)
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(board.rows()[10][10], "P")
        self.assertEqual(board.rows()[10][14], ".")
        self.assertEqual(editor.current_level().settings, settings)
        self.assertEqual(board.dense_fog(), ((10, 10),))
        self.assertTrue(editor.redo())
        _pump(20)
        self.assertEqual(editor.current_level().settings, moved)
        self.assertEqual(board.rows()[10][14], "P")

        # Dropping onto another object swaps both cells and their settings.
        base2 = [list(r) for r in template_level("Swap").rows]
        base2[10][10] = "X"
        base2[10][11] = "#"
        rows2 = tuple("".join(r) for r in base2)
        swap_settings = LevelSettings(
            messages=((10, 10, "Секрет"), (11, 10, "Стена")),
            min_masks=((10, 10, 2),),
            dense_fog=((10, 10),),
        )
        editor.set_pack([Level(1, "Swap", rows2, swap_settings)], 0)
        board.set_tile("m")
        QTest.mousePress(board, Qt.MouseButton.LeftButton,
                         pos=cell_pos(10, 10))
        _pump(10)
        QTest.mouseMove(board, cell_pos(11, 10))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton,
                           pos=cell_pos(11, 10))
        _pump(30)
        self.assertEqual(board.rows()[10][10], "#")
        self.assertEqual(board.rows()[10][11], "X")
        swapped = editor.current_level().settings
        self.assertEqual(swapped.messages,
                         ((10, 10, "Стена"), (11, 10, "Секрет")))
        self.assertEqual(swapped.min_masks, ((11, 10, 2),))
        self.assertEqual(swapped.dense_fog, ((11, 10),))
        self.assertEqual(board.dense_fog(), ((11, 10),))
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings, swap_settings)

        # Dropping on the locked border cancels the drag without changes.
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor.dirty = False
        board.set_tile(".")
        QTest.mousePress(board, Qt.MouseButton.LeftButton,
                         pos=cell_pos(10, 10))
        _pump(10)
        QTest.mouseMove(board, cell_pos(0, 10))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton,
                           pos=cell_pos(0, 10))
        _pump(20)
        self.assertFalse(board._drag_active)
        self.assertEqual(board.rows()[10][10], "X")
        self.assertTrue(all(row[0] in "#!" for row in board.rows()))
        self.assertEqual(len(editor._undo_stack), 0)
        self.assertFalse(editor.dirty)

    def test_clipboard_copies_object_settings_and_dense_fog(self):
        editor = self.make_editor()
        base = [list(r) for r in template_level("Clip").rows]
        base[15][10] = "#"
        base[15][11] = "T"
        base[16][10] = "m"
        base[14][14] = "m"
        base[14][15] = "T"
        rows = tuple("".join(r) for r in base)
        source_settings = LevelSettings(
            messages=((10, 15, "Стена"), (10, 16, "Маска")),
            teleports=((11, 15, 2, True),),
            dense_fog=((11, 16),),
        )
        dest_settings = LevelSettings(
            messages=((14, 14, "Старая"),),
            teleports=((15, 14, 1, False),),
            dense_fog=((14, 14), (13, 14)),
        )
        editor.set_pack([
            Level(1, "Source", rows, source_settings),
            Level(2, "Dest", rows, dest_settings),
        ], 0)
        board = editor.board
        board.set_selection((10, 15, 11, 16))
        _pump(10)
        self.assertTrue(editor.copy_selection())
        self.assertEqual(editor.clipboard, ("#T", "m."))
        clip = editor.clipboard_settings
        self.assertEqual(clip["messages"],
                         {(0, 0): "Стена", (0, 1): "Маска"})
        self.assertEqual(clip["teleports"], {(1, 0): (2, True)})
        self.assertEqual(clip["dense_fog"], {(1, 1)})

        # Paste on another map at (14, 14); all copied settings follow.
        editor.list_maps.setCurrentRow(1)
        _pump(20)
        self.assertEqual(editor.current_level().title, "Dest")
        board.set_selection((14, 14, 14, 14))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        _pump(20)
        self.assertEqual(board.rows()[14][14:16], "#T")
        self.assertEqual(board.rows()[15][14:16], "m.")
        self.assertEqual(board.dense_fog(), ((13, 14), (15, 15)))
        pasted = editor.current_level().settings
        self.assertEqual(pasted.messages,
                         ((14, 14, "Стена"), (14, 15, "Маска")))
        self.assertEqual(pasted.teleports, ((15, 14, 2, True),))
        self.assertEqual(pasted.dense_fog, ((13, 14), (15, 15)))

        # Undo/redo restores both tiles and settings/fog atomically.
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(board.rows()[14][14:16], "mT")
        self.assertEqual(editor.current_level().settings, dest_settings)
        self.assertEqual(board.dense_fog(), ((13, 14), (14, 14)))
        self.assertTrue(editor.redo())
        _pump(20)
        self.assertEqual(editor.current_level().settings, pasted)
        self.assertEqual(board.dense_fog(), ((13, 14), (15, 15)))

        # Cut on the source removes its settings/fog too and keeps them copied.
        editor.list_maps.setCurrentRow(0)
        _pump(20)
        board.set_selection((10, 15, 11, 16))
        _pump(10)
        self.assertTrue(editor.cut_selection())
        _pump(20)
        self.assertEqual(board.rows()[15][10:12], "..")
        self.assertEqual(board.rows()[16][10:12], "..")
        self.assertEqual(board.dense_fog(), ())
        self.assertEqual(editor.current_level().settings, LevelSettings())
        self.assertEqual(editor.clipboard_settings["dense_fog"], {(1, 1)})
        self.assertEqual(editor.clipboard_settings["teleports"],
                         {(1, 0): (2, True)})
        board.set_selection((20, 20, 20, 20))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        _pump(20)
        self.assertEqual(board.rows()[20][20:22], "#T")
        self.assertEqual(board.rows()[21][20:22], "m.")
        self.assertEqual(board.dense_fog(), ((21, 21),))
        moved = editor.current_level().settings
        self.assertEqual(moved.messages,
                         ((20, 20, "Стена"), (20, 21, "Маска")))
        self.assertEqual(moved.teleports, ((21, 20, 2, True),))
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings, LevelSettings())
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().settings, source_settings)
        self.assertEqual(board.dense_fog(), ((11, 16),))

    def test_clipboard_copies_surprise_counter_and_clip_settings(self):
        editor = self.make_editor()
        base = [list(r) for r in template_level("Counter").rows]
        base[15][10] = "X"
        rows = tuple("".join(r) for r in base)
        settings = LevelSettings(
            messages=((10, 15, "Секрет"),),
            min_masks=((10, 15, 2),),
            dense_fog=((10, 15),),
        )
        editor.set_pack([Level(1, "Counter", rows, settings)], 0)
        board = editor.board
        board.set_selection((10, 15, 10, 15))
        _pump(10)
        self.assertTrue(editor.cut_selection())
        _pump(20)
        self.assertEqual(editor.clipboard_settings["min_masks"], {(0, 0): 2})
        self.assertEqual(board.rows()[15][10], ".")
        self.assertEqual(editor.current_level().settings, LevelSettings())
        board.set_selection((20, 20, 20, 20))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        _pump(20)
        self.assertEqual(board.rows()[20][20], "X")
        self.assertEqual(board.dense_fog(), ((20, 20),))
        pasted = editor.current_level().settings
        self.assertEqual(pasted.min_masks, ((20, 20, 2),))
        self.assertEqual(pasted.messages, ((20, 20, "Секрет"),))
        self.assertEqual(pasted.dense_fog, ((20, 20),))

        # Near the border only the accepted 1x1 part receives settings.
        src_rows = [list(r) for r in template_level("Corner source").rows]
        for y in (28, 29):
            for x in (28, 29):
                src_rows[y][x] = "m"
        corner_settings = LevelSettings(
            messages=((28, 28, "Угол"), (28, 29, "Низ"),
                      (29, 28, "Право"), (29, 29, "Диагональ")),
            dense_fog=((28, 28), (28, 29), (29, 28), (29, 29)),
        )
        editor.set_pack([
            Level(1, "Corner source", tuple("".join(r) for r in src_rows),
                  corner_settings),
            Level(2, "Corner dest", template_level("Corner dest").rows),
        ], 0)
        board.set_selection((28, 28, 29, 29))
        _pump(10)
        self.assertTrue(editor.copy_selection())
        editor.list_maps.setCurrentRow(1)
        _pump(20)
        board.set_selection((30, 30, 30, 30))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        _pump(20)
        pasted = editor.current_level().settings
        self.assertEqual(pasted.messages, ((30, 30, "Угол"),))
        self.assertEqual(pasted.dense_fog, ((30, 30),))
        self.assertEqual(board.dense_fog(), ((30, 30),))
        self.assertEqual(board.rows()[31][30:32], "##")
        self.assertTrue(all(row[31] == "#" for row in board.rows()))

    def test_paste_and_selection_are_clipped_to_interior(self):
        editor = self.make_editor()
        board = editor.board
        for (x, y), ch in {(5, 5): "m", (6, 5): "x", (5, 6): "g", (6, 6): "w"}.items():
            board.apply_cell(x, y, ch)
        _pump(20)
        board.set_selection((5, 5, 6, 6))
        _pump(10)
        self.assertTrue(editor.copy_selection())

        # paste with the selection touching the bottom-right border: 1x1 only
        board.set_selection((30, 30, 30, 30))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        self.assertEqual(board.selection(), (30, 30, 30, 30))
        rows = board.rows()
        self.assertEqual(rows[30][30], "m")
        self.assertTrue(set(rows[31]) <= {"#", "!"})
        self.assertTrue(all(r[31] in "#!" for r in rows))
        self.assertTrue(all(r[0] in "#!" for r in rows))

        # paste with the selection at (1, 1): never touches the frame
        board.set_selection((1, 1, 1, 1))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        rows = board.rows()
        self.assertEqual(rows[1][1:3], "mx")
        self.assertEqual(rows[2][1:3], "gw")
        self.assertTrue(set(rows[0]) <= {"#", "!"})
        self.assertTrue(all(r[0] in "#!" for r in rows))

        # programmatic selection is clipped to the 30x30 interior
        board.set_selection((0, 0, 31, 31))
        self.assertEqual(board.selection(), (1, 1, 30, 30))
        editor.select_all_interior()
        self.assertEqual(board.selection(), (1, 1, 30, 30))

    def test_selection_shortcuts_and_toolbar_buttons(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        board = editor.board
        board.apply_cell(6, 6, "m")
        board.apply_cell(7, 6, "x")
        _pump(20)
        rect = board.board_rect()
        cs = rect.width() / 32.0

        def point(gx, gy):
            return QPoint(int(rect.x() + (gx + 0.5) * cs), int(rect.y() + (gy + 0.5) * cs))

        # selection-mode toggle makes plain LMB drag a marquee instead of painting
        before = board.rows()
        editor.btn_select.click()
        _pump(20)
        self.assertTrue(editor.btn_select.isChecked())
        self.assertTrue(board.selection_mode())
        QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=point(6, 6))
        QTest.mouseMove(board, point(6, 7))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=point(6, 7))
        _pump(20)
        self.assertEqual(board.selection(), (6, 6, 6, 7))
        self.assertEqual(board.rows(), before)
        self.assertEqual(board.selection_rows(), ("m", "."))

        # toolbar Copy, then keyboard Paste at a new selection
        editor.btn_copy.click()
        _pump(20)
        self.assertEqual(editor.clipboard, ("m", "."))
        board.set_selection((20, 20, 20, 20))
        _pump(10)
        QTest.keyClick(editor, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(board.rows()[20][20], "m")
        self.assertEqual(board.selection(), (20, 20, 20, 21))

        # keyboard Cut empties the source but refreshes the clipboard
        board.set_selection((6, 6, 6, 6))
        _pump(10)
        QTest.keyClick(editor, Qt.Key.Key_X, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(editor.clipboard, ("m",))
        self.assertEqual(board.rows()[6][6], ".")
        # Delete / Backspace erase the selection to floor
        board.set_selection((20, 20, 20, 20))
        _pump(10)
        QTest.keyClick(editor, Qt.Key.Key_Delete)
        _pump(20)
        self.assertEqual(board.rows()[20][20], ".")
        # Ctrl+A selects the whole editable interior (never the border)
        QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(board.selection(), (1, 1, 30, 30))
        self.assertTrue(editor.btn_copy.isEnabled())
        # Esc clears the selection and leaves selection mode
        QTest.keyClick(editor, Qt.Key.Key_Escape)
        _pump(20)
        self.assertIsNone(board.selection())
        self.assertFalse(board.selection_mode())
        self.assertFalse(editor.btn_select.isChecked())
        self.assertFalse(editor.btn_copy.isEnabled())
        self.assertTrue(editor.btn_paste.isEnabled())

        # toolbar Cut and "Снять" buttons work the same way
        self.assertTrue(board.apply_cell(6, 6, "m"))
        _pump(10)
        board.set_selection((6, 6, 7, 6))
        _pump(10)
        editor.btn_cut.click()
        _pump(20)
        self.assertEqual(board.rows()[6][6:8], "..")
        self.assertEqual(editor.clipboard, ("mx",))
        editor.btn_match.click()
        _pump(20)
        self.assertIsNone(board.selection())
        # paste button inserts at the top-left of a fresh selection
        board.set_selection((22, 22, 22, 22))
        _pump(10)
        editor.btn_paste.click()
        _pump(20)
        self.assertEqual(board.rows()[22][22:24], "mx")

    def test_title_field_keeps_native_clipboard_shortcuts(self):
        editor = self.make_editor()
        editor.set_pack(_custom_pack(), 0)
        board = editor.board
        board.apply_cell(5, 5, "m")
        _pump(20)
        board.set_selection((5, 5, 6, 6))
        _pump(10)
        editor.edit_title.setFocus()
        _pump(20)
        editor.edit_title.setText("Заголовок")
        editor.edit_title.selectAll()
        QTest.keyClick(editor.edit_title, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        # the map clipboard is untouched; the text went to the system clipboard
        self.assertIsNone(editor.clipboard)
        self.assertEqual(QApplication.clipboard().text(), "Заголовок")
        QTest.keyClick(editor.edit_title, Qt.Key.Key_X, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertIsNone(editor.clipboard)
        self.assertEqual(editor.edit_title.text(), "")
        # clicking the board (even on its locked border) returns focus to the
        # page, so the map shortcuts work again
        rect = board.board_rect()
        cs = rect.width() / 32.0
        QTest.mouseClick(board, Qt.MouseButton.LeftButton,
                         pos=QPoint(int(rect.x() + 0.5 * cs), int(rect.y() + 0.5 * cs)))
        _pump(20)
        self.assertIs(QApplication.focusWidget(), editor)
        QTest.keyClick(editor, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(editor.clipboard, ("mG", ".."))
        QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(board.selection(), (1, 1, 30, 30))

    def test_undo_redo_edits_and_whole_mouse_stroke(self):
        editor = self.make_editor()
        editor.set_pack([template_level("Alpha"), template_level("Beta")], 0)
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        self.assertFalse(editor.btn_undo.isEnabled())
        self.assertFalse(editor.btn_redo.isEnabled())
        board = editor.board
        # single programmatic edit
        self.assertTrue(board.apply_cell(10, 10, "m"))
        _pump(20)
        self.assertTrue(editor.btn_undo.isEnabled())
        self.assertEqual(board.rows()[10][10], "m")
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(board.rows()[10][10], ".")
        self.assertFalse(editor.btn_undo.isEnabled())
        self.assertTrue(editor.btn_redo.isEnabled())
        self.assertTrue(editor.redo())
        _pump(20)
        self.assertEqual(board.rows()[10][10], "m")
        self.assertTrue(editor.btn_undo.isEnabled())
        self.assertFalse(editor.btn_redo.isEnabled())
        # a new edit clears the redo stack
        self.assertTrue(editor.undo())
        self.assertTrue(editor.btn_redo.isEnabled())
        self.assertTrue(board.apply_cell(11, 11, "m"))
        _pump(20)
        self.assertFalse(editor.btn_redo.isEnabled())
        self.assertFalse(editor.redo())

        # a drag stroke over several cells is a single undo step
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        editor._on_tile_changed("x")
        rect = board.board_rect()
        cs = rect.width() / 32.0

        def point(gx, gy):
            return QPoint(int(rect.x() + (gx + 0.5) * cs), int(rect.y() + (gy + 0.5) * cs))

        QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=point(5, 5))
        QTest.mouseMove(board, point(6, 5))
        QTest.mouseMove(board, point(7, 5))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=point(7, 5))
        _pump(20)
        self.assertEqual(board.rows()[5][5:8], "xxx")
        self.assertEqual(len(editor._undo_stack), 1)
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(board.rows()[5][5:8], "...")
        self.assertTrue(editor.redo())
        _pump(20)
        self.assertEqual(board.rows()[5][5:8], "xxx")
        # right-button erase drag is also a single step
        QTest.mousePress(board, Qt.MouseButton.RightButton, pos=point(5, 5))
        QTest.mouseMove(board, point(6, 5))
        _pump(10)
        QTest.mouseRelease(board, Qt.MouseButton.RightButton, pos=point(6, 5))
        _pump(20)
        self.assertEqual(board.rows()[5][5:8], "..x")
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(board.rows()[5][5:8], "xxx")

    def test_undo_covers_paste_cut_delete_maps_and_title(self):
        editor = self.make_editor()
        editor.set_pack([template_level("Alpha"), template_level("Beta")], 0)
        board = editor.board
        board.apply_cell(6, 6, "x")
        board.apply_cell(7, 6, "w")
        board.apply_cell(6, 7, "m")
        board.apply_cell(7, 7, "g")
        _pump(20)
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        base_rows = board.rows()
        board.set_selection((6, 6, 7, 7))
        _pump(10)
        self.assertTrue(editor.copy_selection())
        board.set_selection((10, 10, 10, 10))
        _pump(10)
        self.assertTrue(editor.paste_clipboard())
        _pump(20)
        pasted_rows = board.rows()
        self.assertNotEqual(pasted_rows, base_rows)
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(board.rows(), base_rows)
        self.assertTrue(editor.redo())
        _pump(20)
        self.assertEqual(board.rows(), pasted_rows)
        # erase selection / cut can be undone too
        board.set_selection((10, 10, 11, 11))
        _pump(10)
        self.assertTrue(editor.cut_selection())
        _pump(20)
        self.assertNotEqual(board.rows(), pasted_rows)
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(board.rows(), pasted_rows)

        # new / duplicate / delete / builtin copy
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        count = len(editor.levels)
        titles = [lv.title for lv in editor.levels]
        editor._on_new()
        self.assertEqual(len(editor.levels), count + 1)
        self.assertTrue(editor.undo())
        self.assertEqual(len(editor.levels), count)
        self.assertEqual([lv.title for lv in editor.levels], titles)
        self.assertTrue(editor.redo())
        self.assertEqual(len(editor.levels), count + 1)
        self.assertTrue(editor.undo())
        editor._on_duplicate()
        self.assertEqual(len(editor.levels), count + 1)
        self.assertTrue(editor.undo())
        self.assertEqual(len(editor.levels), count)
        editor._on_delete()
        self.assertEqual(len(editor.levels), count - 1)
        self.assertTrue(editor.undo())
        self.assertEqual(len(editor.levels), count)
        editor.load_builtin(1)
        self.assertEqual(len(editor.levels), count + 1)
        self.assertTrue(editor.undo())
        self.assertEqual(len(editor.levels), count)

        # title typing burst is one undo step and restores the field text
        old_title = editor.current_level().title
        editor.edit_title.setText("Renamed")
        editor._on_title_edited("Renamed")
        editor.edit_title.setText("Renamed 2")
        editor._on_title_edited("Renamed 2")
        self.assertEqual(editor.current_level().title, "Renamed 2")
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual(editor.current_level().title, old_title)
        self.assertEqual(editor.edit_title.text(), old_title)
        self.assertTrue(editor.redo())
        _pump(20)
        self.assertEqual(editor.current_level().title, "Renamed 2")

        # loading another pack can be undone back to the previous working set
        titles_before = [lv.title for lv in editor.levels]
        editor.set_pack([template_level("Other pack")], 0)
        self.assertEqual([lv.title for lv in editor.levels], ["Other pack"])
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertEqual([lv.title for lv in editor.levels], titles_before)
        self.assertTrue(editor.btn_redo.isEnabled())

    def test_undo_redo_keyboard_shortcuts_and_title_focus(self):
        editor = self.make_editor()
        editor.set_pack([template_level("Alpha"), template_level("Beta")], 0)
        editor._undo_stack.clear()
        editor._redo_stack.clear()
        editor._update_history_ui()
        board = editor.board
        editor.setFocus()
        _pump(20)
        self.assertTrue(board.apply_cell(10, 10, "m"))
        _pump(20)
        QTest.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(board.rows()[10][10], ".")
        QTest.keyClick(editor, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(board.rows()[10][10], "m")
        QTest.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(board.rows()[10][10], ".")
        QTest.keyClick(editor, Qt.Key.Key_Z,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        _pump(20)
        self.assertEqual(board.rows()[10][10], "m")
        # toolbar buttons work as well
        editor.btn_undo.click()
        _pump(20)
        self.assertEqual(board.rows()[10][10], ".")
        editor.btn_redo.click()
        _pump(20)
        self.assertEqual(board.rows()[10][10], "m")
        # while the title field has focus, Ctrl+Z belongs to the text field
        undo_depth = len(editor._undo_stack)
        editor.edit_title.setFocus()
        _pump(20)
        editor.edit_title.setText("abc")
        QTest.keyClick(editor.edit_title, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        _pump(20)
        self.assertEqual(len(editor._undo_stack), undo_depth)
        self.assertEqual(board.rows()[10][10], "m")

    def test_dirty_back_asks_for_confirmation_before_leaving(self):
        from unittest import mock

        editor = self.make_editor()
        spy = QSignalSpy(editor.back_requested)
        # clean editor leaves without any dialog
        editor._on_back()
        self.assertEqual(spy.count(), 1)
        # dirty editor asks a styled confirmation with Russian captions
        self.assertTrue(editor.board.apply_cell(10, 10, "m"))
        _pump(20)
        self.assertTrue(editor.dirty)
        with mock.patch("xorclone.editor.dialogs.ask_confirm", return_value=False) as ask:
            editor._on_back()
            _pump(20)
            self.assertEqual(spy.count(), 1)
            ask.assert_called_once()
            args, kwargs = ask.call_args
            self.assertEqual(args[1], "Выйти из редактора?")
            self.assertEqual(kwargs.get("accept_text"), "Выйти без сохранения")
            self.assertEqual(kwargs.get("reject_text"), "Остаться")
        with mock.patch("xorclone.editor.dialogs.ask_confirm", return_value=True) as ask:
            editor._on_back()
            _pump(20)
            self.assertEqual(spy.count(), 2)
            ask.assert_called_once()

    def test_loaded_map_with_excess_teleports_or_pieces_is_rejected(self):
        editor = self.make_editor()
        rows = [list(r) for r in template_level("TooMany").rows]
        for x in (5, 6, 7):
            rows[5][x] = "P"
        for x in (5, 6, 7, 8, 9):
            rows[6][x] = "t"
        editor.set_pack([Level(1, "TooMany", tuple("".join(r) for r in rows))], 0)
        _pump(20)
        v = editor.validation_of(0)
        self.assertFalse(v.ok)
        self.assertTrue(any("без идентификатора" in e for e in v.errors), v.errors)
        self.assertTrue(any("Фрагментов карты не может быть больше 4" in e
                            for e in v.errors), v.errors)
        self.assertFalse(editor.btn_play.isEnabled())
        self.assertIn("без идентификатора", editor.lbl_notes.text())
        # deleting one excess teleport and one excess piece makes it valid
        board = editor.board
        self.assertTrue(board.apply_cell(7, 5, "."))
        self.assertTrue(board.apply_cell(9, 6, "."))
        _pump(20)
        self.assertTrue(editor.validation_of(0).ok, editor.validation_of(0).errors)
        self.assertTrue(editor.btn_play.isEnabled())

    def test_world_rule_in_editor_validation_and_highlights(self):
        editor = self.make_editor()
        board = editor.board
        self.assertTrue(editor.validation_of(0).ok)
        self.assertEqual(board._issue_cells, set())

        # floating fish: error, red highlight, play disabled
        self.assertTrue(board.apply_cell(10, 10, "s"))
        _pump(20)
        v = editor.validation_of(0)
        self.assertFalse(v.ok)
        self.assertTrue(any("Рыба" in e and "опора" in e for e in v.errors), v.errors)
        self.assertIn((10, 10), board._issue_cells)
        self.assertIn("ошибка", editor.lbl_status.text())
        self.assertIn("Рыба", editor.lbl_notes.text())
        self.assertFalse(editor.btn_play.isEnabled())

        # adding a wall below the fish fixes the map
        self.assertTrue(board.apply_cell(10, 11, "#"))
        _pump(20)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertEqual(board._issue_cells, set())
        self.assertTrue(editor.btn_play.isEnabled())

        # a V-field under a fish is not firm support
        self.assertTrue(board.apply_cell(10, 11, "w"))
        _pump(20)
        self.assertFalse(editor.validation_of(0).ok)
        self.assertIn("V-поле", editor.lbl_notes.text())
        self.assertTrue(board.apply_cell(10, 11, "#"))

        # chicken must lean on firm support on the left; an H-field is not firm
        self.assertTrue(board.apply_cell(12, 10, "c"))
        _pump(20)
        self.assertFalse(editor.validation_of(0).ok)
        self.assertIn("Курица", editor.lbl_notes.text())
        self.assertIn((12, 10), board._issue_cells)
        self.assertTrue(board.apply_cell(11, 10, "g"))
        _pump(20)
        self.assertFalse(editor.validation_of(0).ok)
        self.assertTrue(board.apply_cell(11, 10, "w"))
        _pump(20)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertEqual(board._issue_cells, set())
        # erasing the support breaks validation again; undo repairs it
        self.assertTrue(board.apply_cell(11, 10, "."))
        _pump(20)
        self.assertFalse(editor.validation_of(0).ok)
        self.assertTrue(editor.undo())
        _pump(20)
        self.assertTrue(editor.validation_of(0).ok)
        self.assertEqual(board.rows()[10][11], "w")


class TestGeneratorPage(QtCase):
    def test_generate_study_pack_and_save(self):
        gen = self.make_generator()
        self.assertFalse(gen.btn_play.isEnabled())
        self.assertEqual(gen.difficulty_key(), "mixed")

        result = gen.generate(count=3, difficulty="study", seed_text="42")
        self.assertEqual(len(result), 3)
        self.assertTrue(all(g.min_moves == 1 for g in result))
        self.assertEqual(gen.list_results.count(), 3)
        self.assertTrue(gen.btn_play.isEnabled())
        self.assertTrue(gen.btn_play_set.isEnabled())
        self.assertTrue(gen.btn_edit.isEnabled())
        self.assertTrue(gen.btn_save.isEnabled())
        self.assertIn("Готово: 3", gen.lbl_gen_status.text())
        self.assertIn("этюд", gen.lbl_gen_status.text().lower())
        self.assertIn("Этюд", gen.lbl_preview.text())
        self.assertEqual(gen.board.rows(), result[0].rows)
        self.assertIn("Оптимальное решение", gen.lbl_solution.text())
        self.assertIn("1", gen.lbl_solution.text())

        path = self._case_dir / "generated.json"
        gen.save_pack(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(payload["maps"]), 3)
        loaded = load_map_file(path)
        self.assertEqual([lv.rows for lv in loaded], [g.rows for g in result])
        self.assertEqual(gen.pack_levels()[0].number, 1)

    def test_generate_mixed_pack_lists_all_variants(self):
        gen = self.make_generator()
        result = gen.generate(count=4, difficulty="mixed", seed_text="0x2A")
        self.assertEqual(len(result), 4)
        self.assertEqual(result[0].min_moves, 1)
        self.assertTrue(any(g.min_moves > 1 for g in result))
        self.assertEqual(gen.list_results.count(), 4)
        multi = [g for g in result if g.family != "study"]
        self.assertTrue(multi)
        self.assertTrue(all(g.logical_actions >= 3 for g in multi))
        for i, g in enumerate(result):
            text = gen.list_results.item(i).text()
            self.assertIn(g.title, text)
            self.assertIn(g.motif_title, text)
            self.assertIn(f"действий: {g.logical_actions}", text)
            self.assertIn(f"типов: {g.object_kinds}", text)
            self.assertIn(f"развилок: {g.decisions}", text)
            self.assertIn(f"ложных веток: {g.traps}", text)
            self.assertIn(f"минимум {g.min_moves}", text)
        gen.list_results.setCurrentRow(2)
        _pump(20)
        self.assertEqual(gen.current, 2)
        self.assertIn("Карта 03", gen.lbl_preview.text())
        self.assertIn(result[2].motif_title, gen.lbl_preview.text())
        self.assertIn("BFS", gen.lbl_solution.text())
        self.assertIn("Логические действия", gen.lbl_solution.text())
        self.assertIn(f"действий: {result[2].logical_actions}", gen.lbl_preview.text())
        self.assertIn(f"типов: {result[2].object_kinds}", gen.lbl_preview.text())
        self.assertIn(f"развилок: {result[2].decisions}", gen.lbl_preview.text())
        self.assertIn(f"ложных веток: {result[2].traps}", gen.lbl_preview.text())
        self.assertIn(f"первых действий: {result[2].first_events}", gen.lbl_solution.text())
        self.assertIn(f"кукол {result[2].doll_pushes}", gen.lbl_solution.text())

    def test_generated_puzzles_are_built_from_interacting_objects(self):
        gen = self.make_generator()
        result = gen.generate(count=6, difficulty="mixed", seed_text="42")
        self.assertEqual(len(result), 6)
        # rows 0, 3 (and so on every third card) are one-move studies
        studies = [g for g in result if g.family == "study"]
        puzzles = [g for g in result if g.family != "study"]
        self.assertEqual(len(studies), 2)
        self.assertTrue(puzzles)
        self.assertEqual(len({g.motif for g in puzzles}), len(puzzles))
        for g in puzzles:
            text = "".join(g.rows)
            self.assertTrue(set(text) & set("dscpb"), g.title)
            self.assertGreaterEqual(g.logical_actions, 4)
            self.assertGreater(g.min_moves, g.logical_actions)
            self.assertIn("exit", g.action_trace)
            self.assertNotIn("!", text)
        # every card preview shows its title, family/action count and trace
        for i, g in enumerate(result):
            gen.list_results.setCurrentRow(i)
            _pump(20)
            self.assertEqual(gen.current, i)
            self.assertIn(g.title, gen.lbl_preview.text())
            self.assertIn(g.motif_title, gen.lbl_preview.text())
            self.assertIn(f"Карта {i + 1:02d}", gen.lbl_preview.text())
            self.assertIn(f"действий: {g.logical_actions}", gen.lbl_preview.text())
            self.assertIn(g.actions_text, gen.lbl_solution.text())
            item = gen.list_results.item(i).text()
            self.assertIn(g.title, item)
            self.assertIn(g.motif_title, item)
            self.assertIn(f"действий: {g.logical_actions}", item)
            self.assertIn(f"типов: {g.object_kinds}", item)
            self.assertIn(f"развилок: {g.decisions}", item)
            self.assertIn(f"ложных веток: {g.traps}", item)
            self.assertIn(f"толчков: {g.pushes}", item)
            self.assertIn(g.family_title, item)
            self.assertIn(f"первых действий: {g.first_events}", gen.lbl_solution.text())
            self.assertIn(f"макс. серия {g.max_object_pushes}", gen.lbl_solution.text())
            self.assertEqual(gen.board.rows(), g.rows)

    def test_invalid_seed_is_reported(self):
        gen = self.make_generator()
        with self.assertRaises(ValueError):
            gen.generate(count=1, difficulty="study", seed_text="not-a-number")
        gen.edit_seed.setText("oops")
        gen._on_generate_clicked()
        _pump(30)
        self.assertTrue(gen.lbl_gen_status.text().startswith("✕"))
        self.assertFalse(gen.btn_play.isEnabled())

    def test_generate_button_and_edit_play_signals(self):
        gen = self.make_generator()
        gen.spin_count.setValue(2)
        idx = gen.combo_difficulty.findData("study")
        gen.combo_difficulty.setCurrentIndex(idx)
        gen.edit_seed.setText("7")
        gen._on_generate_clicked()
        _pump(30)
        self.assertEqual(len(gen.generated), 2)
        self.assertTrue(gen.btn_play.isEnabled())

        play_spy = QSignalSpy(gen.play_levels_requested)
        edit_spy = QSignalSpy(gen.edit_levels_requested)
        gen.list_results.setCurrentRow(1)
        _pump(20)
        gen._on_play()
        _pump(20)
        self.assertEqual(play_spy.count(), 1)
        levels_arg, index_arg = play_spy.at(0)
        self.assertEqual(int(index_arg), 1)
        self.assertEqual(len(levels_arg), 2)
        gen._on_edit()
        _pump(20)
        self.assertEqual(edit_spy.count(), 1)
        levels_arg, index_arg = edit_spy.at(0)
        self.assertEqual(int(index_arg), 1)
        # play whole set starts from the first card
        gen._on_play_set()
        _pump(20)
        self.assertEqual(play_spy.count(), 2)
        _levels, index_arg = play_spy.at(1)
        self.assertEqual(int(index_arg), 0)

    def test_empty_generator_save_raises(self):
        from xorclone.generator import GenerationError

        gen = self.make_generator()
        with self.assertRaises(GenerationError):
            gen.save_pack(self._case_dir / "none.json")

    def test_rendering_smoke(self):
        gen = self.make_generator()
        gen.resize(1180, 840)
        gen.generate(count=2, difficulty="easy", seed_text="11")
        _pump(60)
        shot = gen.grab()
        self.assertFalse(shot.isNull())
        self.assertGreater(shot.width(), 1000)


class TestMainWindowCustomFlow(QtCase):
    def test_menu_has_editor_but_no_generator_entry(self):
        win = self.make_window(self._micro_builtin())
        self.assertEqual(win.menu.btn_editor.text().strip(), "✎  Редактор карт")
        self.assertFalse(hasattr(win.menu, "btn_generator"))
        self.assertFalse(hasattr(win.menu, "generator_requested"))
        self.assertFalse(hasattr(win, "generator"))
        self.assertFalse(win.findChildren(GeneratorPage))
        self.assertEqual(win.stack.count(), 5)
        win.resize(1180, 840)
        _pump(60)
        self.assertTrue(win.menu.btn_editor.isVisible())
        for btn in (win.menu.btn_editor, win.menu.btn_quit):
            tip = btn.mapTo(win.menu, QPoint(btn.width() // 2, btn.height() - 1))
            self.assertLessEqual(tip.y(), win.menu.height())

        win.menu.btn_editor.click()
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.editor)
        win.editor._on_back()
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.menu)

    def test_editor_border_and_clipboard_survive_menu_navigation(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        ed = win.editor
        ed.set_pack(_custom_pack(), 0)
        ed.board.set_selection((5, 5, 6, 5))
        _pump(10)
        ed.btn_copy.click()
        _pump(20)
        self.assertEqual(ed.clipboard, ("mG",))
        # a clean editor returns to the menu without a confirmation dialog
        ed._on_back()
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.menu)
        win.menu.btn_editor.click()
        _pump(40)
        self.assertIs(win.editor, ed)
        self.assertEqual(ed.clipboard, ("mG",))
        ed.board.set_selection((10, 10, 10, 10))
        _pump(10)
        self.assertTrue(ed.paste_clipboard())
        _pump(20)
        self.assertEqual(ed.board.rows()[10][10:12], "mG")
        self.assertTrue(set(ed.board.rows()[0]) <= {"#", "!"})
        self.assertTrue(set(ed.board.rows()[31]) <= {"#", "!"})

    def test_play_from_editor_custom_win_flow_and_builtin_return(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        win.editor.set_pack(_custom_pack(), 0)
        win.editor._on_play()
        _pump(80)
        g = win.game
        self.assertIs(win.stack.currentWidget(), g)
        self.assertTrue(win.custom_mode)
        self.assertTrue(g.custom)
        self.assertEqual(g.level.number, 1)
        self.assertEqual(g.level.title, "Alpha")
        self.assertIn("Карта 01", g.lbl_title.text())
        self.assertIn("Пользовательская карта", g.lbl_sub.text())

        # win the first custom map
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertEqual(self.save.completed, {})
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")
        self.assertIn("Карта пройдена", g.overlay.title.text())
        self.assertIn("Пользовательская карта", g.overlay.body.text())
        self.assertNotIn("Получена буква", g.overlay.body.text())
        btns = _buttons(g.overlay)
        next_btn = next(b for text, b in btns.items() if text.startswith("Следующая карта"))
        self.assertIn("02", next_btn.text())
        next_btn.click()
        _pump(80)
        self.assertEqual(g.level.number, 2)
        self.assertIn("Карта 02", g.lbl_title.text())
        self.assertFalse(g.overlay.isVisible())

        # win the last custom map: no next card, "К уровням" opens custom select
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertEqual(g.overlay.mode, "win")
        btns = _buttons(g.overlay)
        self.assertFalse(any(t.startswith("Следующая карта") for t in btns))
        self.assertEqual(self.save.completed, {})
        btns["К уровням"].click()
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.levels_page)
        self.assertTrue(win.levels_page.custom)
        self.assertEqual(len(win.levels_page.cards), 2)
        self.assertTrue(all(not c.locked and not c.completed and c.custom
                            for c in win.levels_page.cards))
        self.assertEqual(win.levels_page.lbl_progress.text(),
                         "Пользовательский набор · 2 карт")
        self.assertIn("Пользовательский набор", win.levels_page.lbl_sub.text())

        # pick a custom card and restart it through the card signal
        win.levels_page._on_card(1)
        _pump(80)
        self.assertIs(win.stack.currentWidget(), g)
        self.assertEqual(g.level.number, 1)

        # menu "Выбор уровня" always returns to the built-in 15-card grid
        win.game._go_menu()
        _pump(40)
        win.menu.btn_levels.click()
        _pump(60)
        self.assertFalse(win.levels_page.custom)
        self.assertEqual(len(win.levels_page.cards), 15)
        self.assertIn("15 карт", win.levels_page.lbl_sub.text())
        # future built-in levels stay locked; only level 1 is ready initially
        win.levels_page._on_card(4)
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.levels_page)
        win.levels_page._on_card(1)
        _pump(80)
        self.assertIs(win.stack.currentWidget(), g)
        self.assertFalse(win.custom_mode)
        self.assertFalse(g.custom)
        self.assertEqual(g.level.number, 1)
        self.assertIn("Уровень 01", g.lbl_title.text())
        self.assertIn("Не пройден", g.lbl_sub.text())

        # menu Play also switches back to built-in mode
        win.game._go_menu()
        _pump(40)
        win.menu.btn_play.click()
        _pump(80)
        self.assertFalse(win.custom_mode)
        self.assertFalse(g.custom)
        self.assertEqual(g.level.number, 1)

    def test_editor_play_adds_return_to_editor_button(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        win.editor.set_pack(_custom_pack(), 0)
        win.editor._on_play()
        _pump(80)
        g = win.game
        self.assertIs(win.stack.currentWidget(), g)
        self.assertTrue(g.from_editor)
        self.assertTrue(g.btn_editor.isVisible())
        self.assertEqual(g.btn_editor.text(), "Вернуться в редактор")

        # Pause overlay offers the same return path.
        g._show_pause()
        _pump(30)
        self.assertTrue(g.overlay.isVisible())
        btns = _buttons(g.overlay)
        self.assertIn("Вернуться в редактор", btns)
        btns["Вернуться в редактор"].click()
        _pump(50)
        self.assertIs(win.stack.currentWidget(), win.editor)
        self.assertEqual([lv.title for lv in win.editor.levels], ["Alpha", "Beta"])

        # Header button returns to the editor as well.
        win.editor._on_play()
        _pump(80)
        self.assertTrue(g.btn_editor.isVisible())
        g.btn_editor.click()
        _pump(50)
        self.assertIs(win.stack.currentWidget(), win.editor)

        # Win overlay has it too.
        win.editor._on_play()
        _pump(80)
        g = win.game
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertTrue(g.overlay.isVisible())
        btns = _buttons(g.overlay)
        self.assertIn("Вернуться в редактор", btns)
        btns["Вернуться в редактор"].click()
        _pump(50)
        self.assertIs(win.stack.currentWidget(), win.editor)

        # A pack loaded from the command line was not launched from the
        # editor, so it has no return-to-editor button.
        win2 = self.make_window(self._micro_builtin(), custom_levels=_custom_pack(),
                                custom_index=0)
        _pump(60)
        self.assertFalse(win2.game.from_editor)
        self.assertFalse(win2.game.btn_editor.isVisible())
        self.assertFalse(win2.game.btn_drag.isVisible())
        self.assertFalse(win2.game.btn_hide_fog.isVisible())
        self.assertFalse(win2.game.btn_reset_from_editor.isVisible())
        win2.game._show_pause()
        _pump(30)
        self.assertNotIn("Вернуться в редактор", _buttons(win2.game.overlay))
        win2.game._dismiss_overlay()

    @staticmethod
    def _game_cell_pos(board, gx: int, gy: int) -> QPoint:
        rect = board.board_rect()
        cs = board._cell_size(rect.width())
        cam_x, cam_y = board._camera_view()
        return QPoint(
            int(rect.x() + (gx - cam_x + 0.5) * cs),
            int(rect.y() + (gy - cam_y + 0.5) * cs),
        )

    def _drag_game_cell(self, board, sx: int, sy: int, tx: int, ty: int) -> None:
        src = self._game_cell_pos(board, sx, sy)
        dst = self._game_cell_pos(board, tx, ty)
        QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=src)
        QTest.mouseMove(board, dst)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=dst)
        _pump(30)

    def _editor_game_with_drag(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        win.editor.set_pack(_custom_pack(), 0)
        win.editor._on_play()
        _pump(80)
        g = win.game
        g.btn_drag.click()
        _pump(20)
        return win, g

    def test_game_drag_mode_blocks_gameplay_actions(self):
        from xorclone.engine import RIGHT

        win, g = self._editor_game_with_drag()
        # Leave drag mode, make one move and return to drag mode.
        g.btn_drag.click()
        _pump(20)
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.moves_used, 1)
        self.assertEqual(g.state.masks_collected, 1)
        self.assertTrue(g.btn_undo.isEnabled())
        before = (g.state.to_rows(), g.state.moves_used,
                  g.state.cur, g.state.masks_collected)

        g.btn_drag.click()
        _pump(20)
        self.assertTrue(g._drag_mode)
        for btn in (g.btn_up, g.btn_down, g.btn_left, g.btn_right,
                    g.btn_swap, g.btn_undo):
            self.assertFalse(btn.isEnabled())

        for key in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_Space,
                    Qt.Key.Key_Z, Qt.Key.Key_Backspace):
            _key(g, key)
        g.btn_right.click()
        g.btn_swap.click()
        g.btn_undo.click()
        _pump(20)
        self.assertFalse(g._try_move(RIGHT))
        after = (g.state.to_rows(), g.state.moves_used,
                 g.state.cur, g.state.masks_collected)
        self.assertEqual(after, before)

        # After closing the drag mode the game controls work again.
        g.btn_drag.click()
        _pump(20)
        self.assertTrue(g.btn_right.isEnabled())
        _key(g, Qt.Key.Key_Down)
        self.assertEqual(g.state.moves_used, 2)

    def test_game_editor_drag_checks_gravity_support_before_closing_mode(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "s", (5, 6): "#",
            (7, 5): "m", (8, 5): "G", (4, 7): "B",
        })
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        win.editor.set_pack([Level(1, "Gravity", rows)], 0)
        win.editor._on_play()
        _pump(80)
        g = win.game
        g.btn_drag.click()
        _pump(20)
        self.assertEqual(g.board.issue_cells(), ())

        # Move the fish off its support: the cell is highlighted and the
        # drag mode cannot be closed yet.
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        self.assertEqual(g.board.issue_cells(), ((6, 6),))
        g.btn_drag.click()
        _pump(30)
        self.assertTrue(g.btn_drag.isChecked())
        self.assertTrue(g._drag_mode)
        self.assertTrue(g.board.drag_mode())
        self.assertIn("опоры", g.btn_drag.toolTip().lower())

        # Fix the support by moving the wall under the fish; now the mode
        # can be closed.
        self._drag_game_cell(g.board, 5, 6, 6, 7)
        self.assertEqual(g.board.issue_cells(), ())
        g.btn_drag.click()
        _pump(30)
        self.assertFalse(g.btn_drag.isChecked())
        self.assertFalse(g._drag_mode)
        self.assertFalse(g.board.drag_mode())

        # The reset button also clears validation and restores a valid map.
        g.btn_reset_from_editor.click()
        _pump(60)
        self.assertEqual(g.board.issue_cells(), ())
        g.btn_drag.click()
        _pump(20)
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        self.assertEqual(g.board.issue_cells(), ((6, 6),))
        g.btn_reset_from_editor.click()
        _pump(60)
        self.assertEqual(g.board.issue_cells(), ())
        self.assertTrue(g.btn_drag.isChecked())

    def test_game_editor_reset_rolls_back_all_drag_changes(self):
        win, g = self._editor_game_with_drag()
        btn = g.btn_reset_from_editor
        self.assertTrue(btn.isVisible())
        self.assertEqual(btn.text(), "Сброс к изначальному состоянию")
        original_rows = g.level.rows

        self._drag_game_cell(g.board, 5, 5, 6, 6)
        g.btn_drag.click()
        _pump(20)
        _key(g, Qt.Key.Key_Right)
        g.btn_drag.click()
        _pump(20)
        self.assertIn(1, g._edited_level_numbers)
        self.assertEqual(g.state.to_rows()[6][6], "m")
        self.assertGreater(g.state.moves_used, 0)

        btn.click()
        _pump(60)
        self.assertEqual(g._edited_level_numbers, set())
        self.assertEqual(g.level.rows, original_rows)
        self.assertEqual(g.levels[0].rows, original_rows)
        self.assertEqual(tuple(g.state.to_rows()), original_rows)
        self.assertEqual(g.state.moves_used, 0)
        self.assertEqual(g.state.masks_collected, 0)

        # After a reset the editor is unchanged and no save prompt appears.
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        btn.click()
        _pump(60)
        with mock.patch("xorclone.game.dialogs.ask_choice") as ask:
            g.btn_editor.click()
            _pump(60)
        ask.assert_not_called()
        ed_rows = win.editor.board.rows()
        self.assertEqual(ed_rows[5][5], "m")
        self.assertEqual(ed_rows[6][6], ".")

        # Dragging again after a reset still tracks the new change normally.
        win.editor._on_play()
        _pump(80)
        g = win.game
        g.btn_drag.click()
        _pump(20)
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        self.assertIn(1, g._edited_level_numbers)
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="save") as ask:
            g.btn_editor.click()
            _pump(60)
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(win.editor.board.rows()[6][6], "m")

    def test_game_editor_hide_fog_button_only_hides_overlay(self):
        win, g = self._editor_game_with_drag()
        btn = g.btn_hide_fog
        self.assertTrue(btn.isVisible())
        self.assertTrue(btn.isCheckable())
        self.assertFalse(btn.isChecked())
        self.assertEqual(btn.text(), "Скрыть вуаль тьмы")
        self.assertIn(":checked", btn.styleSheet())
        self.assertFalse(g.board.fog_hidden())

        before = g.board.fog_bytes()
        with mock.patch.object(g.board, "_render_fog",
                               wraps=g.board._render_fog) as render_fog:
            g.board.grab()
        self.assertGreater(render_fog.call_count, 0)

        btn.click()
        _pump(30)
        self.assertTrue(btn.isChecked())
        self.assertTrue(g.board.fog_hidden())
        # Fog state itself is untouched: only the visual overlay is skipped.
        self.assertEqual(g.board.fog_bytes(), before)
        with mock.patch.object(g.board, "_render_fog",
                               wraps=g.board._render_fog) as render_fog:
            self.assertFalse(g.board.grab().isNull())
        self.assertEqual(render_fog.call_count, 0)

        # The choice persists across restart, but resets on a new editor launch.
        _key(g, Qt.Key.Key_R)
        self.assertTrue(btn.isChecked())
        self.assertTrue(g.board.fog_hidden())
        btn.click()
        _pump(30)
        self.assertFalse(btn.isChecked())
        self.assertFalse(g.board.fog_hidden())
        self.assertEqual(g.board.fog_bytes(), before)

        btn.click()
        _pump(20)
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="discard"):
            g.btn_editor.click()
            _pump(60)
        self.assertIs(win.stack.currentWidget(), win.editor)
        win.editor._on_play()
        _pump(80)
        self.assertFalse(g.btn_hide_fog.isChecked())
        self.assertFalse(g.board.fog_hidden())

    def test_game_drag_mode_toggles_and_cancel_prompt_keeps_game(self):
        win, g = self._editor_game_with_drag()
        self.assertTrue(g.btn_drag.isVisible())
        self.assertTrue(g.btn_drag.isCheckable())
        self.assertTrue(g.btn_drag.isChecked())
        self.assertIn(":checked", g.btn_drag.styleSheet())
        self.assertTrue(g.board.drag_mode())
        # Toggle off/on using the button.
        g.btn_drag.click()
        _pump(20)
        self.assertFalse(g.board.drag_mode())
        g.btn_drag.click()
        _pump(20)
        self.assertTrue(g.board.drag_mode())

        self._drag_game_cell(g.board, 5, 5, 6, 6)
        rows = g.state.to_rows()
        self.assertEqual(rows[5][5], ".")
        self.assertEqual(rows[6][6], "m")
        self.assertEqual(g.level.rows[6][6], "m")
        self.assertIn(1, g._edited_level_numbers)

        # Closing the question without a choice stays in the game.
        with mock.patch("xorclone.game.dialogs.ask_choice", return_value=None) as ask:
            g.btn_editor.click()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertIs(win.stack.currentWidget(), g)

    def test_drag_return_dialog_uses_radios_single_button_and_discard_default(self):
        from PySide6.QtWidgets import QRadioButton
        from xorclone import dialogs

        seen: dict = {}

        def inspect_and_choose_second():
            dlg = QApplication.activeModalWidget()
            if dlg is None:
                return
            radios = dlg.findChildren(QRadioButton)
            buttons = dlg.findChildren(QPushButton)
            seen["radios"] = [r.text() for r in radios]
            seen["checked"] = [r.text() for r in radios if r.isChecked()]
            seen["buttons"] = [b.text() for b in buttons]
            if len(radios) >= 2 and buttons:
                radios[1].setChecked(True)
                buttons[0].click()

        QTimer.singleShot(20, inspect_and_choose_second)
        result = dialogs.ask_choice(
            None, "Вернуться в редактор?",
            "В карте изменено расположение объектов.",
            [
                ("Вернуться без сохранения", "discard", "ghost"),
                ("Вернуть Щиты на место и сохранить новое расположение объектов",
                 "restore_shields", "primary"),
                ("Сохранить новое расположение объектов", "save", "secondary"),
            ],
            default_key="discard",
            accept_text="Вернуться в редактор",
        )
        self.assertEqual(result, "restore_shields")
        self.assertEqual(seen["radios"], [
            "Вернуться без сохранения",
            "Вернуть Щиты на место и сохранить новое расположение объектов",
            "Сохранить новое расположение объектов",
        ])
        self.assertEqual(seen["checked"], ["Вернуться без сохранения"])
        self.assertEqual(seen["buttons"], ["Вернуться в редактор"])

    def test_game_drag_editor_return_discard_restore_and_save(self):
        # 1. Return without saving keeps the editor map unchanged.
        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="discard") as ask:
            g.btn_editor.click()
            _pump(60)
        self.assertEqual(ask.call_count, 1)
        labels = [c[0] for c in ask.call_args.args[3]]
        self.assertIn("Вернуться без сохранения", labels)
        self.assertTrue(any("Вернуть Щиты на место" in x for x in labels))
        self.assertIn("Сохранить новое расположение объектов", labels)
        self.assertEqual(ask.call_args.kwargs.get("default_key"), "discard")
        self.assertIs(win.stack.currentWidget(), win.editor)
        ed_rows = win.editor.board.rows()
        self.assertEqual(ed_rows[5][5], "m")
        self.assertEqual(ed_rows[6][6], ".")

        # 2. Restore shields and save the moved objects.
        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        _key(g, Qt.Key.Key_Right)  # move shield A away from its start cell
        self.assertEqual(g.state.to_rows()[5][5], "A")
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="restore_shields"):
            g.btn_editor.click()
            _pump(60)
        self.assertIs(win.stack.currentWidget(), win.editor)
        ed_rows = win.editor.board.rows()
        self.assertEqual(ed_rows[6][6], "m")
        self.assertEqual(ed_rows[5][5], ".")
        self.assertEqual(ed_rows[5][4], "A")
        self.assertEqual(ed_rows[7][4], "B")

        # 3. Save the new object and shield arrangement as it is in the game.
        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        _key(g, Qt.Key.Key_Right)
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="save"):
            g.btn_editor.click()
            _pump(60)
        self.assertIs(win.stack.currentWidget(), win.editor)
        ed_rows = win.editor.board.rows()
        self.assertEqual(ed_rows[6][6], "m")
        self.assertEqual(ed_rows[5][5], "A")
        self.assertEqual(ed_rows[7][4], "B")
        self.assertTrue(win.editor.dirty)

    def test_game_drag_shield_choices_and_restart_keep_layout(self):
        # Drag a shield: option 2 returns it home, option 3 saves its new cell.
        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 4, 5, 6, 6)
        self.assertEqual(g.state.to_rows()[6][6], "A")
        self.assertEqual(g.level.rows[6][6], "A")
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="restore_shields"):
            g.btn_editor.click()
            _pump(60)
        ed_rows = win.editor.board.rows()
        self.assertEqual(ed_rows[5][4], "A")
        self.assertEqual(ed_rows[6][6], ".")

        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 4, 5, 6, 6)
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="save"):
            g.btn_editor.click()
            _pump(60)
        ed_rows = win.editor.board.rows()
        self.assertEqual(ed_rows[6][6], "A")
        self.assertEqual(ed_rows[5][4], ".")

        # Restarting the game keeps the quickly arranged object layout.
        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        _key(g, Qt.Key.Key_R)
        self.assertEqual(g.state.moves_used, 0)
        rows = g.state.to_rows()
        self.assertEqual(rows[5][5], ".")
        self.assertEqual(rows[6][6], "m")
        self.assertIn(1, g._edited_level_numbers)

    def test_level_version_is_preserved_by_editor_edits_undo_and_save(self):
        editor = self.make_editor()
        lv = Level(1, "Versioned", template_level().rows, version=3)
        editor.set_pack([lv], 0)
        self.assertEqual(editor.levels[0].version, 3)
        self.assertTrue(editor.board.apply_cell(12, 12, "m"))
        _pump(20)
        self.assertEqual(editor.current_level().version, 3)
        editor.undo()
        _pump(20)
        self.assertEqual(editor.levels[0].version, 3)
        editor._on_duplicate()
        _pump(20)
        self.assertEqual([x.version for x in editor.levels], [3, 3])
        path = self._case_dir / "versioned.json"
        editor.save_pack(path)
        loaded = load_map_file(path)
        self.assertEqual([x.version for x in loaded], [3, 3])

    def test_game_drag_preserves_level_version_on_return(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        win.editor.set_pack([Level(1, "Versioned", MICRO_ROWS, version=4)], 0)
        win.editor._on_play()
        _pump(80)
        g = win.game
        self.assertEqual(g.level.version, 4)
        g.btn_drag.click()
        _pump(20)
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        with mock.patch("xorclone.game.dialogs.ask_choice",
                        return_value="save"):
            g.btn_editor.click()
            _pump(60)
        self.assertEqual(win.editor.levels[0].version, 4)
        self.assertEqual(win.editor.board.rows()[6][6], "m")

    def test_close_editor_with_unsaved_changes_asks_before_quitting(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        ed = win.editor
        self.assertTrue(ed.board.apply_cell(12, 12, "i"))
        _pump(30)
        self.assertTrue(ed.dirty)

        # Cancelling the prompt keeps the editor and its changes open.
        with mock.patch("xorclone.dialogs.ask_confirm",
                        return_value=False) as ask:
            win.close()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertTrue(win.isVisible())
        self.assertIs(win.stack.currentWidget(), ed)
        self.assertTrue(ed.dirty)
        self.assertTrue(ed._undo_stack)

        # Confirming closes the application without saving.
        with mock.patch("xorclone.dialogs.ask_confirm",
                        return_value=True) as ask:
            win.close()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertFalse(win.isVisible())

    def test_close_clean_editor_does_not_ask(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        self.assertFalse(win.editor.dirty)
        with mock.patch("xorclone.dialogs.ask_confirm") as ask:
            win.close()
            _pump(40)
        ask.assert_not_called()
        self.assertFalse(win.isVisible())

    def test_close_game_from_editor_asks_for_drag_changes_and_dirty_editor(self):
        # Unsaved drag edits made while playing a map launched from the editor.
        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        self.assertTrue(g._edited_level_numbers)
        self.assertFalse(win.editor.dirty)
        with mock.patch("xorclone.dialogs.ask_confirm",
                        return_value=False) as ask:
            win.close()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertIn("приложение", ask.call_args.args[1].lower())
        self.assertTrue(win.isVisible())
        self.assertIs(win.stack.currentWidget(), g)
        self.assertIn(1, g._edited_level_numbers)

        with mock.patch("xorclone.dialogs.ask_confirm",
                        return_value=True) as ask:
            win.close()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertFalse(win.isVisible())

        # Editor dirty before launch, even without drag edits in the game.
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        ed = win.editor
        ed.set_pack(_custom_pack(), 0)
        _pump(20)
        self.assertTrue(ed.board.apply_cell(12, 12, "i"))
        _pump(20)
        self.assertTrue(ed.dirty)
        ed._on_play()
        _pump(80)
        g = win.game
        self.assertIs(win.stack.currentWidget(), g)
        self.assertTrue(g.from_editor)
        self.assertFalse(g._edited_level_numbers)
        with mock.patch("xorclone.dialogs.ask_confirm",
                        return_value=False) as ask:
            win.close()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertTrue(win.isVisible())

    def test_close_game_not_from_editor_and_help_from_game(self):
        # Built-in gameplay never asks about editor changes.
        win = self.make_window(self._micro_builtin())
        win.menu.btn_play.click()
        _pump(60)
        g = win.game
        self.assertFalse(g.from_editor)
        with mock.patch("xorclone.dialogs.ask_confirm") as ask:
            win.close()
            _pump(40)
        ask.assert_not_called()
        self.assertFalse(win.isVisible())

        # Help opened from a modified editor-launched game is still that session.
        win, g = self._editor_game_with_drag()
        self._drag_game_cell(g.board, 5, 5, 6, 6)
        g.help_requested.emit()
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.help_page)
        with mock.patch("xorclone.dialogs.ask_confirm",
                        return_value=False) as ask:
            win.close()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertTrue(win.isVisible())

    def test_menu_has_open_button_for_saved_user_maps(self):
        win = self.make_window(self._micro_builtin())
        win.resize(1180, 840)
        _pump(60)
        self.assertEqual(win.menu.btn_open.text(), "Открыть")
        self.assertTrue(win.menu.btn_open.isVisible())
        self.assertIn("пользовательских карт", win.menu.btn_open.toolTip())
        for btn in (win.menu.btn_editor, win.menu.btn_open, win.menu.btn_quit):
            tip = btn.mapTo(win.menu, QPoint(btn.width() // 2, btn.height() - 1))
            self.assertLessEqual(tip.y(), win.menu.height())

        spy = QSignalSpy(win.menu.open_requested)
        with mock.patch("xorclone.app.QFileDialog.getOpenFileName",
                        return_value=("", "")) as picker:
            win.menu.btn_open.click()
            _pump(40)
        self.assertEqual(spy.count(), 1)
        self.assertEqual(picker.call_count, 1)
        # Cancelling the file picker keeps the main menu untouched.
        self.assertIs(win.stack.currentWidget(), win.menu)
        self.assertFalse(win.custom_mode)

    def test_menu_open_plays_saved_maps_like_editor_without_header_return(self):
        win = self.make_window(self._micro_builtin())
        path = self._case_dir / "my_maps.json"
        save_map_file(path, _custom_pack(), title="Мой набор")
        with mock.patch("xorclone.app.QFileDialog.getOpenFileName",
                        return_value=(str(path), "")):
            win.menu.btn_open.click()
            _pump(80)
        g = win.game
        self.assertIs(win.stack.currentWidget(), g)
        self.assertTrue(win.custom_mode)
        self.assertTrue(g.custom)
        self.assertEqual(g.level.number, 1)
        self.assertEqual(g.level.title, "Alpha")
        self.assertIn("Карта 01", g.lbl_title.text())
        self.assertIn("Пользовательская карта", g.lbl_sub.text())
        # Opened from the main menu: no header return button, but the overlay
        # menus still offer "Вернуться в редактор".
        self.assertFalse(g.from_editor)
        self.assertFalse(g.btn_editor.isVisible())
        self.assertTrue(g.editor_return)
        self.assertEqual([lv.title for lv in win.editor.levels], ["Alpha", "Beta"])
        self.assertEqual(win._last_open_dir, str(path.parent))

        # Win flow: custom result, next custom map, built-in progress untouched.
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertEqual(self.save.completed, {})
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")
        self.assertIn("Карта пройдена", g.overlay.title.text())
        self.assertNotIn("Получена буква", g.overlay.body.text())
        btns = _buttons(g.overlay)
        self.assertIn("Вернуться в редактор", btns)
        next_btn = next(b for text, b in btns.items() if text.startswith("Следующая карта"))
        next_btn.click()
        _pump(80)
        self.assertEqual(g.level.number, 2)
        self.assertIn("Карта 02", g.lbl_title.text())
        self.assertFalse(g.btn_editor.isVisible())
        self.assertFalse(g.from_editor)

        # Quick save/load restores the menu-opened flags as well.
        g.quick_save()
        _pump(20)
        g.start_level(1)
        _pump(20)
        g.quick_load()
        _pump(30)
        self.assertEqual(g.level.number, 2)
        self.assertFalse(g.from_editor)
        self.assertFalse(g.btn_editor.isVisible())
        self.assertTrue(g.editor_return)

        # Pause overlay keeps the editor return button for menu-opened maps.
        g._show_pause()
        _pump(30)
        self.assertTrue(g.overlay.isVisible())
        btns = _buttons(g.overlay)
        self.assertIn("Вернуться в редактор", btns)
        btns["Вернуться в редактор"].click()
        _pump(50)
        self.assertIs(win.stack.currentWidget(), win.editor)
        self.assertEqual([lv.title for lv in win.editor.levels], ["Alpha", "Beta"])

    def test_menu_open_reads_json_python_and_plain_text_maps(self):
        json_path = self._case_dir / "pack.json"
        save_map_file(json_path, _custom_pack(), title="JSON pack")
        py_path = self._case_dir / "pack.py"
        save_map_file(py_path, _custom_pack(), title="Python pack")
        txt_path = self._case_dir / "single.txt"
        save_map_file(txt_path, [Level(1, "Plain", MICRO_ROWS)])
        cases = [
            (json_path, ["Alpha", "Beta"]),
            (py_path, ["Alpha", "Beta"]),
            (txt_path, ["single"]),
        ]
        for path, titles in cases:
            with self.subTest(path=path.name):
                win = self.make_window(self._micro_builtin())
                with mock.patch("xorclone.app.QFileDialog.getOpenFileName",
                                return_value=(str(path), "")):
                    win.menu.btn_open.click()
                    _pump(80)
                g = win.game
                self.assertIs(win.stack.currentWidget(), g)
                self.assertTrue(win.custom_mode)
                self.assertTrue(g.custom)
                self.assertEqual(g.level.number, 1)
                self.assertEqual(g.level.rows, MICRO_ROWS)
                self.assertEqual([lv.title for lv in g.levels], titles)
                self.assertEqual([lv.title for lv in win.editor.levels], titles)
                self.assertFalse(g.btn_editor.isVisible())
                self.assertTrue(g.editor_return)

    def test_menu_open_cancel_and_invalid_files_are_handled(self):
        win = self.make_window(self._micro_builtin())
        with mock.patch("xorclone.app.QFileDialog.getOpenFileName",
                        return_value=("", "")):
            win.menu.btn_open.click()
            _pump(30)
        self.assertIs(win.stack.currentWidget(), win.menu)
        self.assertFalse(win.custom_mode)
        self.assertEqual([lv.title for lv in win.editor.levels], ["Новая карта"])

        warnings = []

        def record_warning(parent, title, text):
            warnings.append((title, text))

        broken = self._case_dir / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        with mock.patch("xorclone.app.QFileDialog.getOpenFileName",
                        return_value=(str(broken), "")), \
             mock.patch("xorclone.dialogs.show_warning", side_effect=record_warning):
            win.menu.btn_open.click()
            _pump(30)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0][0], "Не удалось открыть карты")
        self.assertIs(win.stack.currentWidget(), win.menu)
        self.assertFalse(win.custom_mode)
        self.assertEqual([lv.title for lv in win.editor.levels], ["Новая карта"])

        # A syntactically valid pack with an unplayable map shows the map
        # validation warning and does not start the game or touch the editor.
        bad = self._case_dir / "unplayable.json"
        bad_map = Level(1, "NoExit", tuple(r.replace("G", ".") for r in MICRO_ROWS))
        save_map_file(bad, [bad_map])
        warnings.clear()
        with mock.patch("xorclone.app.QFileDialog.getOpenFileName",
                        return_value=(str(bad), "")), \
             mock.patch("xorclone.dialogs.show_warning", side_effect=record_warning):
            win.menu.btn_open.click()
            _pump(30)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0][0], "Карта не готова")
        self.assertIn("NoExit", warnings[0][1])
        self.assertIs(win.stack.currentWidget(), win.menu)
        self.assertFalse(win.custom_mode)
        self.assertFalse(win.game.custom)
        self.assertEqual([lv.title for lv in win.editor.levels], ["Новая карта"])

    def test_editor_undo_history_does_not_survive_app_close(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        ed = win.editor
        self.assertTrue(ed.board.apply_cell(12, 12, "i"))
        _pump(30)
        self.assertTrue(ed._undo_stack)
        self.assertTrue(ed.btn_undo.isEnabled())

        with mock.patch("xorclone.dialogs.ask_confirm",
                        return_value=True) as ask:
            win.close()
            _pump(40)
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(ed._undo_stack, [])
        self.assertEqual(ed._redo_stack, [])
        self.assertIsNone(ed._edit_snapshot)
        self.assertFalse(ed.btn_undo.isEnabled())
        self.assertFalse(ed.btn_redo.isEnabled())

        # A fresh application window starts without any old undo history.
        again = self.make_window(self._micro_builtin())
        again.menu.btn_editor.click()
        _pump(40)
        self.assertEqual(again.editor._undo_stack, [])
        self.assertEqual(again.editor._redo_stack, [])
        self.assertFalse(again.editor.btn_undo.isEnabled())

    def test_startup_with_custom_pack_skips_menu(self):
        win = self.make_window(self._micro_builtin(), custom_levels=_custom_pack(), custom_index=1)
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertTrue(win.custom_mode)
        self.assertTrue(win.game.custom)
        self.assertEqual(win.game.level.number, 2)
        self.assertEqual(win.game.level.title, "Beta")
        self.assertIn("Карта 02", win.game.lbl_title.text())

    def test_custom_level_select_card_click_launches_card(self):
        win = self.make_window(self._micro_builtin(), custom_levels=_custom_pack(), custom_index=0)
        win._show_levels(True)
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.levels_page)
        self.assertTrue(win.levels_page.custom)
        win.levels_page._on_card(2)
        _pump(60)
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertEqual(win.game.level.number, 2)
        self.assertIn("Карта 02", win.game.lbl_title.text())

    def test_generated_pack_still_plays_through_custom_loader(self):
        from xorclone.generator import generate_pack, levels_of

        win = self.make_window(self._micro_builtin())
        pack = levels_of(generate_pack(2, "study", seed=42))
        self.assertTrue(win._play_custom_levels(pack, 1))
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertTrue(win.custom_mode)
        self.assertEqual(win.game.level.number, 2)
        self.assertEqual(win.game.level.rows, pack[1].rows)
        self.assertEqual(win.game.state.status, "playing")

    def test_custom_quicksave_restores_level_and_state(self):
        win = self.make_window(self._micro_builtin(), custom_levels=_custom_pack(), custom_index=0)
        g = win.game
        g.focusWidget()
        g.setFocus()
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.masks_collected, 1)
        g.quick_save()
        _pump(20)
        self.assertIn("КАРТА 01", g.lbl_save.text())
        self.assertIn("СОХРАНЕНО", g.lbl_save.text())
        self.assertIn("ОСТАЛОСЬ ХОДОВ: 1999", g.lbl_save.text())
        self.assertIn("F9", g.lbl_save.text())
        self.assertNotIn("\n", g.lbl_save.text())
        self.assertEqual(g.lbl_save.height(), g.btn_sound.height())
        self.assertTrue(g.lbl_save.isVisible())

        g.start_level(2)
        _pump(30)
        self.assertEqual(g.level.number, 2)
        self.assertEqual(g.state.moves_used, 0)
        g.quick_load()
        _pump(30)
        self.assertEqual(g.level.number, 1)
        self.assertEqual(g.level.title, "Alpha")
        self.assertIn("Карта 01", g.lbl_title.text())
        self.assertEqual(g.state.masks_collected, 1)
        self.assertEqual(g.state.moves_used, 1)
        self.assertTrue(g.custom)

    def test_custom_map_validation_blocks_invalid_pack_in_editor(self):
        win = self.make_window(self._micro_builtin())
        win.menu.btn_editor.click()
        _pump(40)
        bad = Level(1, "Broken", tuple(r.replace("G", ".") for r in MICRO_ROWS))
        win.editor.set_pack([bad], 0)
        self.assertFalse(win.editor.btn_play.isEnabled())
        self.assertIn("ошибка", win.editor.lbl_status.text())
        self.assertIn("выход", win.editor.lbl_notes.text().lower())

    def test_extract_option_helper(self):
        args = ["prog", "--custom", "pack.json", "--map", "sheet.png", "rest"]
        self.assertEqual(_extract_option(args, "--custom"), "pack.json")
        self.assertEqual(_extract_option(args, "--map"), "sheet.png")
        self.assertEqual(args, ["prog", "rest"])
        self.assertIsNone(_extract_option(args, "--custom"))
        only = ["prog", "--custom"]
        self.assertIsNone(_extract_option(only, "--custom"))
        self.assertEqual(only, ["prog"])


if __name__ == "__main__":
    unittest.main()
