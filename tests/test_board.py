"""Regression tests for BoardView resize/zoom cache consistency (offscreen Qt)."""

from __future__ import annotations

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.helpers import room  # noqa: E402
from xorclone.board import BoardView  # noqa: E402
from xorclone.engine import DOWN, RIGHT, GameState  # noqa: E402
from xorclone.theme import apply_theme  # noqa: E402

MICRO_ROWS = room((4, 4, 8, 8), {(4, 5): "B", (5, 5): "m", (6, 5): "G", (4, 7): "A"})
# Shield sits in the top-left corner so the zoomed camera is exactly (0, 0).
CORNER_ROWS = room((2, 2, 8, 8), {(2, 2): "B", (3, 2): "m", (4, 2): "G", (5, 7): "A"})


class BoardResizeTestCase(unittest.TestCase):
    app: QApplication

    @classmethod
    def setUpClass(cls):
        app = QApplication.instance()
        if app is None:
            app = QApplication(["xor-board-tests"])
            apply_theme(app)
        cls.app = app

    def make_board(self, rows, width=520, height=520) -> BoardView:
        board = BoardView()
        board.resize(width, height)
        board.set_state(GameState(rows), reset=True)
        board.show()
        self.app.processEvents()
        self.addCleanup(board.close)
        self.addCleanup(board.deleteLater)
        return board

    def expected_px(self, board: BoardView) -> tuple[int, int]:
        side = board.board_rect().width()
        dpr = board.devicePixelRatioF()
        return max(1, int(round(side * dpr))), max(1, int(round(side * dpr)))

    def test_base_pixmap_follows_resize_without_grid_change(self):
        board = self.make_board(MICRO_ROWS)
        board.grab()
        old_w, old_h = self.expected_px(board)
        self.assertEqual((board._base.width(), board._base.height()), (old_w, old_h))

        board.resize(720, 640)
        self.app.processEvents()
        board.grab()
        new_w, new_h = self.expected_px(board)
        self.assertNotEqual(new_w, old_w)
        self.assertEqual((board._base.width(), board._base.height()), (new_w, new_h))
        self.assertEqual(board._base_surface, (round(board.board_rect().width(), 2),
                                               round(board.devicePixelRatioF(), 3), False))

    def test_dirty_rect_never_paints_into_stale_surface_after_resize(self):
        board = self.make_board(MICRO_ROWS)
        board.grab()
        old_px = self.expected_px(board)

        # Change the grid, then resize before the next paint.  The resize and
        # the grid change are observed together in a single paint event: the
        # dirty-rect shortcut must not patch the pixmap of the old size.
        self.assertTrue(board.state.do_move(DOWN))
        board.resize(760, 640)
        self.app.processEvents()
        calls: list[tuple] = []
        original = BoardView._update_dirty_cells

        def spy(bview, *args, **kwargs):
            calls.append(args)
            return original(bview, *args, **kwargs)

        with mock.patch.object(BoardView, "_update_dirty_cells", spy):
            board.grab()
        resized = self.expected_px(board)
        self.assertNotEqual(resized, old_px)
        self.assertEqual(calls, [])
        self.assertEqual((board._base.width(), board._base.height()), resized)
        self.assertEqual(board._base_surface, (round(board.board_rect().width(), 2),
                                               round(board.devicePixelRatioF(), 3), False))

        # Once the surface is settled, grid-only changes use the dirty path.
        self.assertTrue(board.state.do_move(RIGHT))
        calls.clear()
        with mock.patch.object(BoardView, "_update_dirty_cells", spy):
            board.grab()
        self.assertEqual(len(calls), 1)
        self.assertEqual((board._base.width(), board._base.height()), resized)

    def test_dirty_rect_still_used_on_same_surface(self):
        board = self.make_board(MICRO_ROWS)
        board.grab()
        first_key = board._base_key
        calls: list[tuple] = []
        original = BoardView._update_dirty_cells

        def spy(bview, *args, **kwargs):
            calls.append(args)
            return original(bview, *args, **kwargs)

        # A plain floor step keeps exit_open/wall_vis/camera unchanged, so the
        # dirty rect shortcut is eligible.
        self.assertTrue(board.state.do_move(DOWN))
        with mock.patch.object(BoardView, "_update_dirty_cells", spy):
            board.grab()
        # On an unchanged surface the paint path patches the cached pixmap in
        # place instead of rebuilding it from scratch.
        self.assertEqual(len(calls), 1)
        self.assertNotEqual(board._base_key, first_key)
        self.assertEqual(board._base_surface[2], False)
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))

    def test_zoom_toggle_invalidates_surface_even_at_zero_camera(self):
        board = self.make_board(CORNER_ROWS)
        board.grab()
        self.assertEqual((board._cam_x, board._cam_y), (0, 0))
        self.assertFalse(board._base_key[-1])
        side = board.board_rect().width()

        board.set_zoomed(True)
        self.app.processEvents()
        board.grab()
        self.assertEqual((board._cam_x, board._cam_y), (0, 0))
        self.assertTrue(board._base_key[-1])
        self.assertEqual(board._base_surface, (round(side, 2),
                                               round(board.devicePixelRatioF(), 3), True))
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))

        # A grid change while zoomed patches the zoomed surface, not the full one.
        board.state.do_move(RIGHT)
        board.grab()
        self.assertTrue(board._base_key[-1])
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))

        board.set_zoomed(False)
        self.app.processEvents()
        board.grab()
        self.assertFalse(board._base_key[-1])
        self.assertEqual(board._base_surface[2], False)
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))

    def test_resize_while_zoomed_rebuilds_base(self):
        board = self.make_board(CORNER_ROWS)
        board.set_zoomed(True)
        self.app.processEvents()
        board.grab()
        board.resize(680, 600)
        self.app.processEvents()
        board.grab()
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))
        self.assertEqual(board._base_surface, (round(board.board_rect().width(), 2),
                                               round(board.devicePixelRatioF(), 3), True))

    def test_refresh_and_state_reset_keep_rendering_consistent(self):
        board = self.make_board(MICRO_ROWS)
        board.grab()
        board.refresh()
        board.grab()
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))
        board.set_state(GameState(MICRO_ROWS), reset=True)
        board.grab()
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))

    def test_disabling_animations_clears_effects_without_touching_state(self):
        from xorclone.engine import FISH

        board = self.make_board(MICRO_ROWS)
        before_rows = board.state.to_rows()
        before_moves = board.state.moves_used
        self.assertTrue(board.animations_enabled())
        self.assertTrue(board._timer.isActive())

        board.notify_events([
            ("move", FISH, 4, 5, 4, 7),
            ("collect", "mask", 5, 5),
        ])
        self.assertTrue(any(e["kind"] == "slide" for e in board._effects))
        self.assertTrue(any(e["kind"] == "burst" for e in board._effects))
        ended: list[bool] = []
        board.slide_ended.connect(lambda: ended.append(True))

        board.set_animations_enabled(False)
        self.assertEqual(board._effects, [])
        self.assertEqual(ended, [True])  # pending long-slide audio resolves
        self.assertEqual(board.state.to_rows(), before_rows)
        self.assertEqual(board.state.moves_used, before_moves)
        self.assertFalse(board._timer.isActive())
        board.grab()

        # While disabled, events still report physical slides for sound logic
        # but create no visual effects and do not restart the clock.
        slides = board.notify_events([
            ("move", FISH, 4, 5, 4, 7),
            ("collect", "mask", 5, 5),
        ])
        self.assertEqual(len(slides), 1)
        self.assertEqual(board._effects, [])
        self.assertFalse(board._timer.isActive())

        # Re-enabling restores the ambient clock.
        board.set_animations_enabled(True)
        self.assertTrue(board._timer.isActive())


if __name__ == "__main__":
    unittest.main()
