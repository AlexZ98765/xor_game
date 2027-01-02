"""Regression tests for BoardView resize/zoom cache consistency (offscreen Qt)."""

from __future__ import annotations

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.helpers import room  # noqa: E402
from xorclone import animations, config  # noqa: E402
from xorclone.board import BoardView  # noqa: E402
from xorclone.engine import DOWN, LEFT, RIGHT, UP, GameState  # noqa: E402
from xorclone.maps import LevelSettings  # noqa: E402
from xorclone.theme import apply_theme  # noqa: E402

MICRO_ROWS = room((4, 4, 8, 8), {(4, 5): "A", (5, 5): "m", (6, 5): "G", (4, 7): "B"})
# Shield sits in the top-left corner so the zoomed camera is exactly (0, 0).
CORNER_ROWS = room((2, 2, 8, 8), {(2, 2): "A", (3, 2): "m", (4, 2): "G", (5, 7): "B"})


class BoardResizeTestCase(unittest.TestCase):
    app: QApplication

    @classmethod
    def setUpClass(cls):
        app = QApplication.instance()
        if app is None:
            app = QApplication(["xor-board-tests"])
            apply_theme(app)
        cls.app = app

    def make_board(self, rows, width=520, height=520, settings=None) -> BoardView:
        board = BoardView()
        board.resize(width, height)
        board.set_state(GameState(rows, settings=settings), reset=True)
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

    def test_new_movers_emit_slide_effects(self):
        from xorclone.engine import BALLOON, RAM, RIGHT_BOMB, SWIFT, UP_BOMB

        board = self.make_board(room((1, 1, 15, 15), {(4, 5): "A", (4, 7): "B"}))
        board.clear_effects()
        slides = board.notify_events([
            ("move", SWIFT, 2, 2, 6, 2),
            ("move", BALLOON, 8, 2, 8, 5),
            ("move", UP_BOMB, 10, 2, 10, 5),
            ("move", RIGHT_BOMB, 2, 8, 6, 8),
            ("move", RAM, 8, 8, 11, 8),
        ])
        self.assertEqual({s["icon"] for s in slides},
                         {SWIFT, BALLOON, UP_BOMB, RIGHT_BOMB, RAM})
        slide_effects = [e for e in board._effects if e["kind"] == "slide"]
        self.assertEqual(len(slide_effects), 5)
        ram = next(s for s in slides if s["icon"] == RAM)
        self.assertEqual((ram["fx"], ram["fy"], ram["tx"], ram["ty"]),
                         (8, 8, 11, 8))
        self.assertFalse(board.grab().isNull())

    def test_extended_tiles_render_on_the_board(self):
        symbols = "*!ruhqfeilLoNn><^vzXK"
        placements = {(2, 2): "A", (29, 29): "B", (28, 28): "G"}
        for i, ch in enumerate(symbols):
            placements[(3 + i, 5)] = ch
        board = self.make_board(room((1, 1, 30, 30), placements))
        self.assertFalse(board.grab().isNull())
        self.assertIsNotNone(board._base)
        # a lever-on state with a lever-gate on the map also renders in its
        # open/active appearance without touching the grid
        board.state.lever_on = True
        board.refresh()
        self.assertFalse(board.grab().isNull())

    def test_little_sun_and_undo_remove_and_restore_fog(self):
        rows = room((1, 1, 30, 30), {
            (4, 5): "A", (5, 5): "*", (28, 28): "B", (27, 27): "G",
        })
        board = self.make_board(rows)
        board.grab()
        before = board._fog.revealed_bytes()
        self.assertFalse(all(before))
        self.assertNotEqual(board._render_fog(board.board_rect().width(),
                                             board.devicePixelRatioF()), (None, None))

        self.assertTrue(board.state.do_move(RIGHT))  # pick up the little sun
        board.notify_events(list(board.state.events))
        self.assertTrue(all(board._fog.revealed_bytes()))
        self.assertEqual(board._render_fog(board.board_rect().width(),
                                           board.devicePixelRatioF()), (None, None))
        self.assertTrue(any(e["kind"] == "burst" and e.get("label") == "LIGHT"
                            for e in board._effects))
        self.assertFalse(board.grab().isNull())

        # Undo returns both the sun tile and the veil of darkness (refresh
        # aligns the fog history with the engine undo stack automatically).
        self.assertTrue(board.state.undo())
        self.assertFalse(board.state.sun_found)
        board.clear_effects()
        board.refresh()
        self.assertEqual(board.state.to_rows()[5][5], "*")
        self.assertEqual(board._fog.revealed_bytes(), before)
        self.assertNotEqual(board._render_fog(board.board_rect().width(),
                                             board.devicePixelRatioF()), (None, None))
        self.assertFalse(board.grab().isNull())

    def test_idol_wall_effect_appears_only_after_impact(self):
        from xorclone.engine import RAM

        def check(wall_char: str, event_kind: str, hold_char: str):
            rows = room((1, 1, 15, 15), {
                (4, 5): "A", (5, 5): "i", (6, 5): ".", (7, 5): ".",
                (8, 5): wall_char, (2, 12): "B",
            })
            board = self.make_board(rows)
            board.grab()
            self.assertTrue(board.state.do_move(RIGHT))
            board.notify_events(list(board.state.events))
            # The idol rolls two cells (5->6->7) before hitting the wall at 8.
            delay = 2 * board.SLIDE_PER_CELL
            hold = next(e for e in board._effects if e["kind"] == "hold")
            self.assertEqual((hold["x"], hold["y"], hold["ch"]), (8, 5, hold_char))
            self.assertAlmostEqual(hold["dur"], delay, places=6)
            main_effect = next(
                e for e in board._effects
                if e["kind"] in ("ring", "burst") and e.get("x") == 8
                and e.get("y") == 5
            )
            # the impact effect starts exactly when the slide finishes
            self.assertAlmostEqual(main_effect["t0"] - hold["t0"], delay, places=6)
            ram_slide = next(e for e in board._effects
                             if e["kind"] == "slide" and e["icon"] == RAM)
            self.assertEqual(ram_slide["dist"], 2)
            self.assertFalse(board.grab().isNull())

        check("#", "wall_cracked", "#")
        check("!", "wall_broken", "!")

        # Directly adjacent wall: no slide, the impact effect is immediate.
        rows = room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "#", (2, 12): "B",
        })
        board = self.make_board(rows)
        board.grab()
        self.assertTrue(board.state.do_move(RIGHT))
        t_before = board._time
        board.notify_events(list(board.state.events))
        self.assertFalse(any(e["kind"] == "hold" for e in board._effects))
        ring = next(e for e in board._effects
                    if e["kind"] == "ring" and e.get("x") == 6 and e.get("y") == 5)
        self.assertAlmostEqual(ring["t0"], t_before, places=6)
        self.assertFalse(board.grab().isNull())

    def test_gate_state_change_forces_full_base_redraw(self):
        rows = room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "o", (7, 5): "N", (9, 5): "m", (2, 12): "B",
        })
        board = self.make_board(rows)
        board.grab()
        self.assertEqual(board._prev_gate_sig, (False, False))
        self.assertTrue(board.state.do_move(RIGHT))  # B steps onto the plate
        self.assertTrue(board.state.gate_open_at(7, 5))
        board.notify_events(list(board.state.events))

        calls: list[tuple] = []
        original = BoardView._update_dirty_cells

        def spy(bview, *args, **kwargs):
            calls.append(args)
            return original(bview, *args, **kwargs)

        with mock.patch.object(BoardView, "_update_dirty_cells", spy):
            board.grab()
        # Gate state changed, so the base must be fully redrawn instead of
        # patched only where the grid bytes differ.
        self.assertEqual(calls, [])
        self.assertEqual(board._prev_gate_sig, (False, True))
        self.assertFalse(board.grab().isNull())

    def test_refresh_and_state_reset_keep_rendering_consistent(self):
        board = self.make_board(MICRO_ROWS)
        board.grab()
        board.refresh()
        board.grab()
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))
        board.set_state(GameState(MICRO_ROWS), reset=True)
        board.grab()
        self.assertEqual((board._base.width(), board._base.height()), self.expected_px(board))

    def test_disabling_animations_keeps_always_on_effects_and_state(self):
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

        slide_always = animations.ANIMATIONS["board_slide"]["always_on"]
        effects_always = animations.ANIMATIONS["board_effects"]["always_on"]
        board.set_animations_enabled(False)
        self.assertEqual(any(e["kind"] == "slide" for e in board._effects),
                         slide_always)
        self.assertEqual(any(e["kind"] == "burst" for e in board._effects),
                         effects_always)
        self.assertEqual(ended, [] if slide_always else [True])
        self.assertEqual(board.state.to_rows(), before_rows)
        self.assertEqual(board.state.moves_used, before_moves)
        self.assertEqual(board._timer.isActive(),
                         board._ambient_clock_needed() or bool(board._effects))
        board.grab()

        # While disabled, events still report physical slides for sound logic,
        # but no disabled animation may create visual effects.
        slides = board.notify_events([
            ("move", FISH, 4, 5, 4, 7),
            ("collect", "mask", 5, 5),
        ])
        self.assertEqual(len(slides), 1)
        self.assertEqual(any(e["kind"] == "slide" for e in board._effects),
                         slide_always)
        self.assertEqual(board.state.to_rows(), before_rows)
        self.assertEqual(board.state.moves_used, before_moves)

        # Re-enabling restores the ambient clock and slide effects.
        board.set_animations_enabled(True)
        self.assertTrue(board._timer.isActive())
        board.clear_effects()
        board.notify_events([("move", FISH, 4, 5, 4, 7)])
        self.assertTrue(any(e["kind"] == "slide" for e in board._effects))

    def test_zoom_camera_pan_is_smooth(self):
        board = self.make_board(MICRO_ROWS)
        board.set_zoom_cells(8)
        self.app.processEvents()
        self.assertEqual((board._cam_x, board._cam_y), (0, 1))
        self.assertEqual((board._view_x, board._view_y), (0.0, 1.0))
        board.grab()
        self.assertIsNone(board._cam_anim)

        # One step right moves the 8x8 window to the next camera cell.
        self.assertTrue(board.state.do_move(RIGHT))
        with mock.patch("xorclone.board.time.monotonic", return_value=100.0):
            board.notify_events(list(board.state.events))
        self.assertEqual((board._cam_x, board._cam_y), (1, 1))
        self.assertIsNotNone(board._cam_anim)
        fx, fy, tx, ty, t0, dur = board._cam_anim
        self.assertEqual((fx, fy, tx, ty), (0.0, 1.0, 1.0, 1.0))
        self.assertEqual(t0, 100.0)
        self.assertGreater(dur, 0.0)

        # Midway the displayed camera is strictly between the two cells and
        # the board still renders (a 9th partially visible cell is included).
        with mock.patch("xorclone.board.time.monotonic",
                        return_value=100.0 + dur * 0.5):
            self.assertTrue(board._advance_camera())
            self.assertGreater(board._view_x, 0.0)
            self.assertLess(board._view_x, 1.0)
            self.assertEqual(board._view_y, 1.0)
            self.assertFalse(board.grab().isNull())
            mid_x = board._base_key[-2][0]
            self.assertGreater(mid_x, 0.0)
            self.assertLess(mid_x, 1.0)

        # At the end it lands exactly on the target cell.
        with mock.patch("xorclone.board.time.monotonic",
                        return_value=100.0 + dur + 0.01):
            self.assertFalse(board._advance_camera())
            self.assertEqual((board._view_x, board._view_y), (1.0, 1.0))
            self.assertIsNone(board._cam_anim)
            self.assertFalse(board.grab().isNull())

    def test_x_field_is_in_animated_layer_not_static_base(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (6, 5): "f", (7, 5): "m", (4, 8): "B",
        })
        board = self.make_board(rows)
        self.assertIn((6, 5, "f"), board._fields)
        self.app.processEvents()
        self.assertFalse(board.grab().isNull())

    def test_barrier_is_animated_and_follows_plate_open_state(self):
        rows = room((4, 4, 12, 12), {
            (4, 5): "A", (5, 5): "o", (7, 5): "N", (4, 8): "B",
        })
        board = self.make_board(rows)
        self.assertEqual(board._animated_gates, [(7, 5, False)])
        self.assertFalse(board.grab().isNull())
        self.assertTrue(board.state.do_move(RIGHT))
        board.refresh()
        self.assertEqual(board._animated_gates, [(7, 5, True)])
        self.assertFalse(board.grab().isNull())

    def test_new_teleport_pair_palette_and_disabled_exit_animation(self):
        rows = room((4, 4, 14, 14), {
            (4, 5): "A", (5, 5): "P", (10, 5): "P", (4, 8): "B",
        })
        settings = LevelSettings(teleports=((5, 5, 7, True), (10, 5, 7, False)))
        board = self.make_board(rows, settings=settings)
        entries = {(x, y): (ch, tid, animated)
                   for x, y, ch, tid, animated in board._teleports}
        self.assertEqual(entries[(5, 5)], ("P", 7, True))
        self.assertEqual(entries[(10, 5)], ("P", 7, False))
        self.assertFalse(board.grab().isNull())

        classic = self.make_board(room((4, 4, 14, 14), {
            (4, 5): "A", (5, 5): "T", (10, 5): "T", (4, 8): "B",
        }))
        self.assertTrue(all(animated for *_rest, animated
                            in classic._teleports))

    def test_glass_and_crystal_are_in_animated_layer_not_static_base(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (6, 5): "l", (7, 5): "K", (8, 5): "O",
            (4, 8): "B",
        })
        board = self.make_board(rows)
        self.assertIn((6, 5, "l"), board._fields)
        self.assertIn((7, 5, "K"), board._fields)
        self.assertIn((8, 5, "O"), board._fields)
        self.app.processEvents()
        self.assertFalse(board.grab().isNull())

    def test_glass_and_crystal_animate_over_time(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from xorclone import tiles

        def render(ch: str, t: float) -> QImage:
            img = QImage(96, 96, QImage.Format.Format_ARGB32)
            img.fill(QColor(0, 0, 0, 0))
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            tiles.draw_tile(p, 12, 12, 72, ch, t=t)
            p.end()
            return img

        for ch in ("l", "K", "O"):
            with self.subTest(ch=ch):
                a = render(ch, 0.0)
                b = render(ch, 0.9)
                changed = sum(
                    1 for y in range(a.height()) for x in range(a.width())
                    if a.pixel(x, y) != b.pixel(x, y)
                )
                self.assertGreater(changed, 20)

    def test_zoom_camera_pins_active_shield_on_screen(self):
        board = self.make_board(MICRO_ROWS)
        board.set_zoom_cells(8)
        self.app.processEvents()

        def active_screen() -> tuple[float, float]:
            vx, vy = board._camera_view()
            st = board.state
            vis = board._shield_visual_pos(st.cur, st.active_pos())
            return round(vis[0] - vx, 4), round(vis[1] - vy, 4)

        # Before the step: B at (4, 5), camera (0, 1) -> screen cell (4, 4).
        self.assertFalse(board._camera_pin_active())
        self.assertEqual(active_screen(), (4.0, 4.0))

        self.assertTrue(board.state.do_move(RIGHT))
        with mock.patch("xorclone.board.time.monotonic", return_value=100.0):
            board.notify_events(list(board.state.events))
        self.assertTrue(board._camera_pin_active())
        self.assertEqual(board.state.active_pos(), (5, 5))
        # The logical cell advanced, but on screen the shield stays at (4, 4).
        self.assertEqual(active_screen(), (4.0, 4.0))
        dur = board._cam_anim[5]

        with mock.patch("xorclone.board.time.monotonic",
                        return_value=100.0 + dur * 0.5):
            board._advance_camera()
            self.assertGreater(board._view_x, 0.0)
            self.assertLess(board._view_x, 1.0)
            self.assertEqual(active_screen(), (4.0, 4.0))
            # Its drawing position (in board cells) moves with the camera.
            vis = board._shield_visual_pos(0, board.state.active_pos())
            self.assertGreater(vis[0], 4.0)
            self.assertLess(vis[0], 5.0)
            self.assertFalse(board.grab().isNull())

        with mock.patch("xorclone.board.time.monotonic",
                        return_value=100.0 + dur + 0.01):
            board._advance_camera()
            self.assertFalse(board._camera_pin_active())
            self.assertEqual(active_screen(), (4.0, 4.0))
            self.assertFalse(board.grab().isNull())

        # At the map edge the camera target does not change, so there is no
        # pan/pin: the shield moves on screen normally.
        edge_board = self.make_board(
            room((0, 0, 12, 12), {(0, 1): "A", (2, 2): "B"}))
        edge_board.set_zoom_cells(8)
        self.app.processEvents()
        self.assertEqual((edge_board._cam_x, edge_board._cam_y), (0, 0))
        self.assertTrue(edge_board.state.do_move(DOWN))
        with mock.patch("xorclone.board.time.monotonic", return_value=100.0):
            edge_board.notify_events(list(edge_board.state.events))
        self.assertIsNone(edge_board._cam_anim)
        self.assertFalse(edge_board._camera_pin_active())

    def test_zoom_camera_leads_three_cells_towards_movement(self):
        rows = room((1, 1, 30, 30), {
            (15, 15): "A", (28, 28): "B", (2, 29): "G",
        })
        board = self.make_board(rows)
        board.set_zoom_cells(8)
        self.app.processEvents()
        st = board.state
        win = board.zoom_cells()
        # Default (no movement yet): centred at cell index 4 in both axes.
        self.assertEqual((board._cam_x, board._cam_y), (11, 11))
        self.assertEqual(st.active_pos()[0] - board._cam_x, 4)
        self.assertEqual(st.active_pos()[1] - board._cam_y, 4)

        # Moving left puts the shield 3 cells from the left edge; the camera
        # stays put for the first step, then leads the next one.
        self.assertTrue(st.do_move(LEFT))
        board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (14, 15))
        self.assertEqual(st.active_pos()[0] - board._cam_x, 3)
        self.assertTrue(st.do_move(LEFT))
        board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (13, 15))
        self.assertEqual((board._cam_x, board._cam_y), (10, 11))
        self.assertEqual(st.active_pos()[0] - board._cam_x, 3)

        # Moving right keeps 3 cells between the shield and the right edge.
        self.assertTrue(st.do_move(RIGHT))
        self.assertTrue(st.do_move(RIGHT))
        board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (15, 15))
        self.assertEqual((board._cam_x, board._cam_y), (11, 11))
        self.assertEqual(board._cam_x + win - 1
                         - st.active_pos()[0], 3)

        # Moving up: 3 cells from the top edge, then camera follows.
        self.assertTrue(st.do_move(UP))
        board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (15, 14))
        self.assertEqual(st.active_pos()[1] - board._cam_y, 3)
        self.assertTrue(st.do_move(UP))
        board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (15, 13))
        self.assertEqual((board._cam_x, board._cam_y), (11, 10))
        self.assertEqual(st.active_pos()[1] - board._cam_y, 3)

        # Moving down: 3 cells from the bottom edge.
        self.assertTrue(st.do_move(DOWN))
        self.assertTrue(st.do_move(DOWN))
        board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (15, 15))
        self.assertEqual((board._cam_x, board._cam_y), (11, 11))
        self.assertEqual(board._cam_y + win - 1
                         - st.active_pos()[1], 3)

    def test_zoom_16_camera_uses_same_rules_as_8(self):
        rows = room((1, 1, 30, 30), {
            (15, 15): "A", (28, 28): "B", (2, 29): "G",
        })
        board = self.make_board(rows)
        board.set_zoom_cells(16)
        self.app.processEvents()
        self.assertTrue(board.zoomed())
        self.assertEqual(board.zoom_cells(), 16)
        st = board.state
        side = board.board_rect().width()
        self.assertAlmostEqual(board._cell_size(side), side / 16.0)
        # Default lead (right/down): shield sits one cell right of centre.
        self.assertEqual((board._cam_x, board._cam_y), (7, 7))
        self.assertEqual((st.active_pos()[0] - board._cam_x,
                          st.active_pos()[1] - board._cam_y), (8, 8))

        # Moving left shifts the shield one cell left of centre, then the
        # camera follows one cell at a time, exactly like the 8x8 mode.
        self.assertTrue(st.do_move(LEFT))
        board.notify_events(list(st.events))
        self.assertEqual((board._cam_x, board._cam_y), (7, 7))
        self.assertEqual((st.active_pos()[0] - board._cam_x,
                          st.active_pos()[1] - board._cam_y), (7, 8))
        self.assertTrue(st.do_move(LEFT))
        with mock.patch("xorclone.board.time.monotonic", return_value=100.0):
            board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (13, 15))
        self.assertEqual((board._cam_x, board._cam_y), (6, 7))
        self.assertEqual(st.active_pos()[0] - board._cam_x, 7)
        self.assertIsNotNone(board._cam_anim)
        dur = board._cam_anim[5]

        # Mid-pan the active shield stays pinned on screen, then lands on the
        # target cell after the pan completes.
        with mock.patch("xorclone.board.time.monotonic",
                        return_value=100.0 + dur * 0.5):
            self.assertTrue(board._advance_camera())
            self.assertTrue(board._camera_pin_active())
            vis = board._shield_visual_pos(st.cur, st.active_pos())
            vx, vy = board._camera_view()
            self.assertAlmostEqual(vis[0] - vx, 7.0, places=3)
            self.assertAlmostEqual(vis[1] - vy, 8.0, places=3)
            self.assertFalse(board.grab().isNull())
        with mock.patch("xorclone.board.time.monotonic",
                        return_value=100.0 + dur + 0.01):
            self.assertFalse(board._advance_camera())
        self.assertEqual((board._view_x, board._view_y), (6.0, 7.0))
        self.assertIsNone(board._cam_anim)

        # Moving back right returns the shield one cell right of centre and
        # the camera tracks it with the same look-ahead.
        self.assertTrue(st.do_move(RIGHT))
        self.assertTrue(st.do_move(RIGHT))
        self.assertTrue(st.do_move(RIGHT))
        board.notify_events(list(st.events))
        self.assertEqual(st.active_pos(), (16, 15))
        self.assertEqual((board._cam_x, board._cam_y), (8, 7))
        self.assertEqual(st.active_pos()[0] - board._cam_x, 8)

        # Minimap navigation uses the half-window offset for 16x16 as well.
        self.assertTrue(board.pan_to_map_cell(20, 20))
        self.assertTrue(board.manual_camera())
        self.assertEqual(board._manual_cam_target, (12, 12))
        self.assertEqual((board._cam_x, board._cam_y), (12, 12))

    def test_cycle_zoom_modes_and_invalidate_caches(self):
        first, second = config.ZOOM_LEVELS
        board = self.make_board(CORNER_ROWS)
        board.grab()
        self.assertFalse(board.zoomed())
        self.assertEqual(board.zoom_cells(), 0)
        key_off = board._base_key

        self.assertEqual(board.cycle_zoom(), first)
        self.assertEqual(board.zoom_cells(), first)
        self.assertTrue(board.zoomed())
        self.assertIsNone(board._base)
        self.assertIsNone(board._fog_main_pixmap)
        self.assertEqual((board._cam_x, board._cam_y), (0, 0))
        board.grab()
        key_first = board._base_key
        self.assertNotEqual(key_first, key_off)
        self.assertTrue(board._base_surface[2])

        # Switching between zoom sizes at the very same camera position must
        # not reuse the previous base or fog pixmaps.
        self.assertEqual(board.cycle_zoom(), second)
        self.assertEqual(board.zoom_cells(), second)
        self.assertTrue(board.zoomed())
        self.assertIsNone(board._base)
        self.assertIsNone(board._fog_main_key)
        board.grab()
        key_second = board._base_key
        self.assertNotEqual(key_second, key_first)
        self.assertIn(second, key_second)
        self.assertEqual((board._cam_x, board._cam_y), (0, 0))
        self.assertEqual(board._base_surface[2], True)

        self.assertEqual(board.cycle_zoom(), 0)
        self.assertFalse(board.zoomed())
        self.assertEqual(board.zoom_cells(), 0)
        self.assertIsNone(board._base)
        self.assertEqual((board._cam_x, board._cam_y), (0, 0))
        board.grab()
        self.assertFalse(board._base_surface[2])

        # Boolean API selects the configured default zoom mode and is a
        # no-op once zoomed.
        board.set_zoomed(True)
        self.assertEqual(board.zoom_cells(), config.ZOOM_CELLS)
        other = second if config.ZOOM_CELLS == first else first
        board.set_zoom_cells(other)
        board.set_zoomed(True)
        self.assertEqual(board.zoom_cells(), other)
        board.set_zoomed(False)
        self.assertFalse(board.zoomed())
        self.assertEqual(board.zoom_cells(), 0)

    def test_zoom_waits_for_death_animation_before_focusing_second_shield(self):
        rows = room((1, 1, 30, 30), {
            (6, 5): "A", (7, 5): "z", (20, 20): "B", (2, 29): "G",
        })
        board = self.make_board(rows)
        board._time = 0.0
        board.set_zoom_cells(8)
        self.app.processEvents()
        st = board.state
        old_cam = (board._cam_x, board._cam_y)
        self.assertEqual(old_cam, (2, 1))
        self.assertTrue(st.do_move(RIGHT))  # B steps into the black hole
        self.assertEqual(st.alive, [False, True])
        self.assertEqual(st.cur, 1)
        self.assertEqual(st.active_pos(), (20, 20))
        board.notify_events(list(st.events))
        new_target = board._target_for_pos(20, 20)
        self.assertNotEqual(new_target, old_cam)
        # Camera stays on the destruction while the death animation plays.
        self.assertIsNotNone(board._death_cam_hold)
        self.assertEqual((board._cam_x, board._cam_y), old_cam)
        self.assertIsNone(board._cam_anim)
        board.grab()
        self.assertEqual((board._cam_x, board._cam_y), old_cam)

        # Once the death effect has finished, the camera moves to the survivor.
        self.assertIsNotNone(board._death_cam_hold)
        board._time = board._death_cam_hold[2] + 0.01
        with mock.patch("xorclone.board.time.monotonic", return_value=100.0):
            board._last_wall = 100.0
            board._tick()
        self.assertIsNone(board._death_cam_hold)
        self.assertEqual((board._cam_x, board._cam_y), new_target)
        self.assertFalse(board.grab().isNull())

    def test_pinned_active_shield_replaces_its_slide_effect(self):
        import xorclone.board as board_mod
        from xorclone.engine import FISH

        board = self.make_board(MICRO_ROWS)
        board.set_zoom_cells(8)
        self.app.processEvents()
        self.assertTrue(board.state.do_move(RIGHT))
        # Add a pushed-fish move so a shield slide effect exists as well.
        events = list(board.state.events) + [("move", FISH, 4, 6, 4, 8)]
        with mock.patch("xorclone.board.time.monotonic", return_value=100.0):
            board.notify_events(events)
        self.assertTrue(board._camera_pin_active())
        self.assertTrue(any(e["kind"] == "slide"
                            and e["icon"] in (14, 15)
                            for e in board._effects))

        calls: list[tuple[int, bool]] = []
        draw_shield = board_mod.tiles.draw_shield

        def spy(painter, idx, active=False, t=0.0):
            calls.append((idx, bool(active)))
            return draw_shield(painter, idx, active=active, t=t)

        board._shield_cache = board._shield_cache_key = None
        with mock.patch("xorclone.board.time.monotonic", return_value=100.02), \
                mock.patch.object(board_mod.tiles, "draw_shield", side_effect=spy):
            self.assertFalse(board.grab().isNull())
        # Active B is drawn once by the pinned shield layer, not by the slide.
        self.assertEqual(sum(1 for c in calls if c == (0, True)), 1)

    def test_fog_is_painted_above_slides_shields_and_effects(self):
        from xorclone.engine import FISH

        board = self.make_board(MICRO_ROWS)
        board.grab()
        order: list[str] = []
        original = {
            "anim": board._render_anim_cache,
            "shield": board._render_shield_cache,
            "effect": board._paint_effect,
            "fog": board._render_fog,
        }

        def recording(name):
            def call(*args, **kwargs):
                order.append(name)
                return original[name](*args, **kwargs)
            return call

        board.notify_events([("move", FISH, 4, 5, 4, 6),
                             ("collect", "mask", 5, 5)])
        board._invalidate()
        with mock.patch.object(board, "_render_anim_cache", side_effect=recording("anim")), \
                mock.patch.object(board, "_render_shield_cache", side_effect=recording("shield")), \
                mock.patch.object(board, "_paint_effect", side_effect=recording("effect")), \
                mock.patch.object(board, "_render_fog", side_effect=recording("fog")):
            self.assertFalse(board.grab().isNull())
        self.assertIn("effect", order)
        self.assertIn("shield", order)
        self.assertIn("fog", order)
        self.assertEqual(order[-1], "fog")
        self.assertLess(order.index("anim"), order.index("fog"))
        self.assertLess(order.index("effect"), order.index("fog"))

    def test_slide_finishes_horizontal_push_before_starting_fall(self):
        from xorclone.engine import FISH

        board = self.make_board(MICRO_ROWS)
        board.clear_effects()
        slides = board.notify_events([
            ("move", FISH, 5, 5, 6, 5),
            ("move", FISH, 6, 5, 6, 6),
            ("move", FISH, 6, 6, 6, 9),
        ])
        self.assertEqual(len(slides), 1)
        slide = slides[0]
        self.assertEqual(
            (slide["fx"], slide["fy"], slide["tx"], slide["ty"]),
            (5, 5, 6, 9),
        )
        self.assertEqual(slide["path"], [(5, 5), (6, 5), (6, 9)])
        effect = next(e for e in board._effects
                      if e["kind"] == "slide" and e["icon"] == FISH)

        # Horizontal push: only x changes, y stays on the support row.
        x_mid, y_mid = board._slide_position(effect, 0.1)
        self.assertEqual(y_mid, 5.0)
        self.assertGreater(x_mid, 5.0)
        self.assertLess(x_mid, 6.0)
        # The corner cell is reached before any downward movement starts.
        x_corner, y_corner = board._slide_position(effect, 0.2)
        self.assertAlmostEqual(x_corner, 6.0)
        self.assertAlmostEqual(y_corner, 5.0)
        x_fall, y_fall = board._slide_position(effect, 0.22)
        self.assertAlmostEqual(x_fall, 6.0)
        self.assertGreater(y_fall, 5.0)
        self.assertLess(y_fall, 6.0)
        self.assertEqual(board._slide_position(effect, 1.0), (6.0, 9.0))

    def test_long_fish_fall_does_not_hide_chickens(self):
        from xorclone.engine import CHICKEN, FISH, RIGHT, GameState

        rows = room((1, 1, 15, 15), {
            (2, 2): "B", (3, 2): "s", (15, 15): "A",
            (2, 3): "#", (3, 3): "g", (4, 3): "w",
            (5, 3): "c", (6, 3): "c", (7, 3): "c",
        })
        board = self.make_board(rows)
        board._time = 0.0
        st = board.state
        st.cur = 1
        self.assertTrue(st.do_move(RIGHT))
        board.notify_events(list(st.events))

        fish_slides = [e for e in board._effects
                       if e["kind"] == "slide" and e["icon"] == FISH]
        chicken_slides = [e for e in board._effects
                          if e["kind"] == "slide" and e["icon"] == CHICKEN]
        # A pushed fish is one continuous fall path even though chicken moves
        # are interleaved between its steps.
        self.assertEqual(len(fish_slides), 1)
        self.assertEqual(
            (fish_slides[0]["fx"], fish_slides[0]["fy"],
             fish_slides[0]["tx"], fish_slides[0]["ty"]),
            (3, 2, 4, 15),
        )
        # Three chickens run left as independent slides, all the way to their
        # final cells (not fragments split by the fish events).
        self.assertEqual(len(chicken_slides), 3)
        self.assertEqual(
            {(e["fx"], e["fy"], e["tx"], e["ty"]) for e in chicken_slides},
            {(5, 3, 3, 3), (6, 3, 4, 3), (7, 3, 5, 3)},
        )
        fish_dur = fish_slides[0]["dur"]
        self.assertLess(max(e["dur"] for e in chicken_slides), fish_dur)

        # Let the chickens finish while the fish is still falling.
        board._time = 0.12
        board._last_wall = 0.12
        with mock.patch("xorclone.board.time.monotonic", return_value=0.12):
            board._tick()
        self.assertTrue(any(e["kind"] == "slide" and e["icon"] == FISH
                            for e in board._effects))
        self.assertFalse(any(e["kind"] == "slide" and e["icon"] == CHICKEN
                             for e in board._effects))
        # The base was invalidated as soon as the short slides ended, so the
        # chickens are painted back before the fish reaches the bottom.
        self.assertIsNone(board._base)
        for cell in ((3, 3), (4, 3), (5, 3)):
            self.assertNotIn(cell, board._animating_cells)
        self.assertFalse(board.grab().isNull())

    def test_popup_is_painted_above_fog_and_expires(self):
        board = self.make_board(MICRO_ROWS)
        board.grab()
        order: list[str] = []
        orig_fog = board._render_fog
        orig_pop = board._paint_popups

        def fog_spy(side, dpr):
            order.append("fog")
            return orig_fog(side, dpr)

        def pop_spy(p, rect, cx, cy, cs):
            order.append("popups")
            return orig_pop(p, rect, cx, cy, cs)

        board.show_popup("Над туманом", "", 20, 20, kind="message")
        self.assertEqual(len(board.active_popups()), 1)
        with mock.patch.object(board, "_render_fog", side_effect=fog_spy), \
                mock.patch.object(board, "_paint_popups", side_effect=pop_spy):
            self.assertFalse(board.grab().isNull())
        # Popups are painted after the fog layer, so they stay readable even
        # over an unrevealed object.
        self.assertIn("fog", order)
        self.assertIn("popups", order)
        self.assertLess(order.index("fog"), order.index("popups"))

        # The popup removes itself when its lifetime runs out.
        board._time = 100.0
        board._popups[0]["t0"] = 100.0
        board._time = 100.0 + config.POPUP_DURATION_SEC + 0.01
        board._tick()
        self.assertEqual(board.active_popups(), [])

    def test_dense_fog_renders_as_regular_fog_even_over_revealed_cells(self):
        rows = room((1, 1, 20, 20), {
            (2, 2): "A", (18, 18): "B", (19, 19): "G",
        })
        settings = LevelSettings(dense_fog=((6, 6), (10, 10)))
        board = self.make_board(rows, settings=settings)
        board._fog.reveal_all()  # regular fog of war fully lifted
        self.assertFalse(board.grab().isNull())
        rect = board.board_rect()
        main, _stars = board._render_fog(rect.width(), board.devicePixelRatioF())
        self.assertIsNotNone(main)
        img = main.toImage()
        cs = img.width() / 32.0

        def alpha_at(gx: int, gy: int) -> int:
            # near the cell centre, away from stars/edges
            x = int((gx + 0.28) * cs)
            y = int((gy + 0.28) * cs)
            return img.pixelColor(x, y).alpha()

        self.assertGreater(alpha_at(6, 6), 40)
        self.assertGreater(alpha_at(10, 10), 40)
        self.assertEqual(alpha_at(15, 15), 0)
        # Once cleared from the engine state, with regular fog revealed there
        # is nothing left to draw: it behaves like the usual fog layer.
        board.state.dense_fog.clear()
        main2, stars2 = board._render_fog(rect.width(), board.devicePixelRatioF())
        self.assertIsNone(main2)
        self.assertIsNone(stars2)

    def test_popups_never_overlap_each_other(self):
        board = self.make_board(MICRO_ROWS)
        board.show_popup("Количество масок выросло!",
                         "Теперь нужно собрать: 3", 5, 5, kind="surprise")
        board.show_popup("Привет из Сюрприза", "", 5, 5, kind="message")
        board.show_popup("Ещё сообщение", "", 5, 5, kind="message")
        layouts = board.popup_layouts()
        self.assertEqual(len(layouts), 3)
        board_rect = board.board_rect()
        for i, (_popup, box) in enumerate(layouts):
            self.assertTrue(board_rect.contains(box))
            for _other, other_box in layouts[:i]:
                self.assertFalse(box.intersects(other_box),
                                 f"popup {i} overlaps {other_box}")
        self.assertFalse(board.grab().isNull())

    def test_zoom_popup_clamps_to_edge_for_offscreen_object(self):
        board = self.make_board(MICRO_ROWS)
        board.set_zoom_cells(8)  # 8x8 camera (0, 1): x 0..7, y 1..8
        self.app.processEvents()
        rect = board.board_rect()
        board.show_popup("Справа", "", 25, 20, kind="message")
        box = board.popup_layout(board.active_popups()[0])
        # Object is far to the bottom-right: the bubble sticks to that edge.
        self.assertAlmostEqual(rect.right() - box.right(), 8.0, delta=0.8)
        self.assertAlmostEqual(rect.bottom() - box.bottom(), 8.0, delta=0.8)
        self.assertGreaterEqual(box.left(), rect.left() + 7.0)
        self.assertGreaterEqual(box.top(), rect.top() + 7.0)
        self.assertFalse(board.grab().isNull())

        # Pan far away: an object in the top-left clamps to the top-left edge.
        board.pan_to_map_cell(20, 20)
        board._view_x, board._view_y = float(board._cam_x), float(board._cam_y)
        board._cam_anim = None
        self.app.processEvents()
        board.clear_popups()
        board.show_popup("Слева", "", 2, 2, kind="message")
        box2 = board.popup_layout(board.active_popups()[0])
        self.assertAlmostEqual(box2.left() - rect.left(), 8.0, delta=0.8)
        self.assertAlmostEqual(box2.top() - rect.top(), 8.0, delta=0.8)
        self.assertFalse(board.grab().isNull())

    def test_disabling_animations_finishes_zoom_pan_immediately(self):
        board = self.make_board(MICRO_ROWS)
        board.set_zoom_cells(8)
        self.app.processEvents()
        self.assertTrue(board.state.do_move(RIGHT))
        with mock.patch("xorclone.board.time.monotonic", return_value=100.0):
            board.notify_events(list(board.state.events))
        anim = board._cam_anim
        self.assertIsNotNone(anim)
        dur = anim[5]
        with mock.patch("xorclone.board.time.monotonic",
                        return_value=100.0 + dur * 0.4):
            board._advance_camera()
        self.assertGreater(board._view_x, 0.0)
        self.assertLess(board._view_x, 1.0)
        rows_before = board.state.to_rows()
        moves_before = board.state.moves_used

        if not animations.ANIMATIONS["board_camera"]["always_on"]:
            board.set_animations_enabled(False)
            self.assertEqual((board._view_x, board._view_y), (1.0, 1.0))
            self.assertIsNone(board._cam_anim)
            self.assertEqual(board.state.to_rows(), rows_before)
            self.assertEqual(board.state.moves_used, moves_before)
            self.assertFalse(board.grab().isNull())

            # Subsequent steps snap too, while keeping game state intact.
            self.assertTrue(board.state.do_move(DOWN))
            board.notify_events(list(board.state.events))
            self.assertEqual((board._cam_x, board._cam_y), (1, 2))
            self.assertEqual((board._view_x, board._view_y), (1.0, 2.0))
            self.assertIsNone(board._cam_anim)
            self.assertEqual(board.state.moves_used, moves_before + 1)


if __name__ == "__main__":
    unittest.main()
