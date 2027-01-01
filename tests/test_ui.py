"""Headless UI wiring tests (run with the Qt ``offscreen`` platform)."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TMP_ROOT = Path(tempfile.mkdtemp(prefix="xorclone-ui-"))
atexit.register(shutil.rmtree, _TMP_ROOT, ignore_errors=True)
os.environ["XORCLONE_DATA_DIR"] = str(_TMP_ROOT)

from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QSignalSpy, QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from tests.helpers import room  # noqa: E402
from xorclone import animations, config  # noqa: E402
from xorclone.app import MainWindow  # noqa: E402
from xorclone.audio import SoundEngine  # noqa: E402
from xorclone.maps import LEVEL_COUNT, Level, LevelSettings, extract_levels  # noqa: E402
from xorclone.menu import LevelCard  # noqa: E402
from xorclone.storage import SaveData  # noqa: E402
from xorclone.theme import apply_theme  # noqa: E402

MICRO_ROWS = room((4, 4, 8, 8), {(4, 5): "A", (5, 5): "m", (6, 5): "G", (4, 7): "B"})

DEATH_ROWS = room((4, 4, 14, 14), {(10, 10): "A", (7, 10): "B", (11, 10): "c", (6, 6): "m", (8, 8): "G"})


def _pump(ms: int = 80) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _spy_values(spy: QSignalSpy) -> list:
    return [spy.at(i) for i in range(spy.count())]


def _key(widget, key) -> None:
    QTest.keyClick(widget, key)
    _pump(30)


def _buttons(overlay) -> dict[str, QPushButton]:
    out: dict[str, QPushButton] = {}
    for btn in overlay.card.findChildren(QPushButton):
        if btn.isVisible():
            out[btn.text()] = btn
    return out


def _micro_levels() -> list[Level]:
    return [Level(number=n, title=f"Micro {n}", rows=MICRO_ROWS) for n in range(1, LEVEL_COUNT + 1)]


def _death_levels() -> list[Level]:
    return [Level(number=n, title=f"Death {n}", rows=DEATH_ROWS) for n in range(1, LEVEL_COUNT + 1)]


class UITestCase(unittest.TestCase):
    app: QApplication

    @classmethod
    def setUpClass(cls):
        app = QApplication.instance()
        if app is None:
            app = QApplication(["xor-tests"])
            apply_theme(app)
        cls.app = app

    @classmethod
    def tearDownClass(cls):
        cls.app.processEvents()

    def setUp(self):
        # Development flag SHOW_ALL_LEVELS may be enabled in config.py;
        # progression tests assume sequential unlock unless they patch it.
        patcher = mock.patch.object(config, "SHOW_ALL_LEVELS", False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._case_dir = Path(tempfile.mkdtemp(prefix="case-", dir=_TMP_ROOT))
        self.save = SaveData(self._case_dir / "save.json")
        self.audio = SoundEngine(enabled=False)
        self.windows: list[MainWindow] = []

    def tearDown(self):
        for win in self.windows:
            win.close()
            win.deleteLater()
        _pump(30)
        shutil.rmtree(self._case_dir, ignore_errors=True)

    def make_window(self, levels=None, **kwargs) -> MainWindow:
        win = MainWindow(levels=levels, save=self.save, audio=self.audio,
                         **kwargs)
        win.move(-4000, -4000)
        win.show()
        _pump(60)
        self.windows.append(win)
        return win


class TestNavigation(UITestCase):
    def test_level_version_bump_invalidates_old_completion(self):
        self.assertTrue(self.save.record_completion(1, 100))
        self.assertTrue(self.save.record_hard_completion(1, 80))
        base = _micro_levels()
        base[0] = Level(1, "Micro 1", MICRO_ROWS, version=2)
        hard = {1: Level(1, "Hard Micro", MICRO_ROWS, version=2)}
        win = self.make_window(base, hard_levels=hard)
        self.assertFalse(self.save.is_completed(1))
        self.assertFalse(self.save.is_hard_completed(1))
        self.assertIsNone(self.save.best_moves(1))
        self.assertIsNone(self.save.best_hard_moves(1))
        win._show_levels()
        _pump(60)
        cards = {c.level.number: c for c in win.levels_page.cards}
        self.assertFalse(cards[1].completed)
        self.assertFalse(cards[1].hard_completed)
        self.assertEqual(win.levels_page.lbl_progress.text(), "Пройдено 0 / 15")

        # Completing the bumped map writes its current version to the save.
        win._start_level(1)
        _pump(60)
        g = win.game
        self.assertEqual(g.level.version, 2)
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertTrue(self.save.is_completed(1))
        self.assertEqual(self.save.completed[1]["version"], 2)
        reloaded = SaveData(self.save.path)
        reloaded.set_level_versions({1: 2}, {1: 2})
        self.assertTrue(reloaded.is_completed(1))
        self.assertEqual(reloaded.best_moves(1), 2)

    def test_real_levels_and_pages(self):
        win = self.make_window()
        self.assertEqual(len(win.levels), 15)
        self.assertIs(win.stack.currentWidget(), win.menu)
        self.assertEqual(win.menu.btn_play.text(), "▶  Играть")

        # menu -> level select: only the first level is open initially
        win.menu.btn_levels.click()
        _pump(60)
        self.assertIs(win.stack.currentWidget(), win.levels_page)
        self.assertEqual(len(win.levels_page.cards), 15)
        self.assertEqual(win.levels_page.lbl_progress.text(), "Пройдено 0 / 15")
        locked = [c.level.number for c in win.levels_page.cards if c.locked]
        self.assertEqual(locked, list(range(2, 16)))
        self.assertEqual(win.levels_page.cards[0].level.title, "Dots and Waves")
        # No advance hints/cells about future hard variants before unlock.
        self.assertFalse(any(c.hard_visible for c in win.levels_page.cards))
        self.assertNotIn("Усложн", win.levels_page.cards[0].toolTip())
        self.assertNotIn("Усложн", win.levels_page.cards[5].toolTip())

        # choosing a locked level does nothing
        spy = QSignalSpy(win.levels_page.level_chosen)
        win.levels_page._on_card(11)
        _pump(40)
        self.assertEqual(spy.count(), 0)
        self.assertIs(win.stack.currentWidget(), win.levels_page)

        # the first level opens immediately
        win.levels_page._on_card(1)
        _pump(80)
        self.assertEqual(spy.count(), 1)
        self.assertEqual([(int(v[0]), bool(v[1])) for v in _spy_values(spy)],
                         [(1, False)])
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertEqual(win.game.level.number, 1)
        self.assertEqual(win.game.state.status, "playing")
        self.assertIn("Dots and Waves", win.game.lbl_title.text())
        self.assertIn("Не пройден", win.game.lbl_sub.text())
        self.assertNotIn("Букв", win.game.lbl_sub.text())
        self.assertIs(win.game.board.state, win.game.state)

        # back to levels and back to menu
        win.game.btn_back.click()
        _pump(60)
        self.assertIs(win.stack.currentWidget(), win.levels_page)
        win.levels_page.btn_back.click()
        _pump(60)
        self.assertIs(win.stack.currentWidget(), win.menu)

    def test_play_button_continues_at_first_unfinished_level(self):
        for n in (1, 2, 3):
            self.save.record_completion(n, 500 + n)
        win = self.make_window()
        self.assertEqual(win.menu.btn_play.text(), "▶  Продолжить игру")
        win.menu.btn_play.click()
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertEqual(win.game.level.number, 4)

    def test_level_select_marks_completed_and_locks_future_levels(self):
        self.save.record_completion(1, 812)
        for n in range(2, 11):
            self.save.record_completion(n, 600 + n)
        self.save.record_completion(12, 700)
        win = self.make_window()
        win._show_levels()
        _pump(60)
        cards = {c.level.number: c for c in win.levels_page.cards}
        self.assertEqual(win.levels_page.lbl_progress.text(), "Пройдено 11 / 15")
        self.assertTrue(cards[1].completed)
        self.assertEqual(cards[1].best_moves, 812)
        self.assertFalse(cards[11].completed)
        self.assertFalse(cards[11].locked)   # next level ready to play
        self.assertFalse(cards[12].locked)   # already completed
        self.assertTrue(cards[13].locked)
        self.assertTrue(cards[14].locked)
        self.assertTrue(cards[15].locked)
        self.assertFalse(cards[13].completed)
        self.assertTrue(cards[12].completed)
        # No secret letters / words remain in the menu strip or header.
        self.assertNotIn("DECEITFUL", win.menu.lbl_progress.text())
        self.assertNotIn("секрет", win.menu.lbl_progress.text().lower())
        self.assertFalse(win.menu.grab().isNull())
        # No new-variant cells or hints before completing all 15.
        self.assertFalse(any(c.hard_visible for c in cards.values()))
        self.assertNotIn("Усложн", cards[13].toolTip())

        # A locked card does nothing; the next ready level starts.
        win.levels_page._on_card(15)
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.levels_page)
        win.levels_page._on_card(11)
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertEqual(win.game.level.number, 11)

    def test_help_roundtrip_from_menu_and_pause(self):
        win = self.make_window(_micro_levels())
        win.menu.btn_help.click()
        _pump(60)
        self.assertIs(win.stack.currentWidget(), win.help_page)
        self.assertIn("В меню", win.help_page.btn_back.text())
        win.help_page.btn_back.click()
        _pump(60)
        self.assertIs(win.stack.currentWidget(), win.menu)

        win._start_level(1)
        _pump(60)
        g = win.game
        _key(g, Qt.Key.Key_Escape)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "pause")
        help_btn = next(b for text, b in _buttons(g.overlay).items() if text == "Как играть")
        help_btn.click()
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.help_page)
        self.assertIn("К игре", win.help_page.btn_back.text())
        win.help_page.btn_back.click()
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "pause")
        _key(g, Qt.Key.Key_Escape)
        self.assertFalse(g.overlay.isVisible())


class TestGameplayScreen(UITestCase):
    def _game(self, levels=None):
        win = self.make_window(levels if levels is not None else _micro_levels())
        win._start_level(1)
        _pump(60)
        return win, win.game

    def test_movement_pickup_undo_swap_restart_walls(self):
        win, g = self._game()
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertTrue(g.shield_card.isVisible())

        # blocked by the wall on the left: no move spent
        _key(g, Qt.Key.Key_Left)
        self.assertEqual(g.state.moves_used, 0)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertFalse(g.btn_undo.isEnabled())

        # step right onto the mask
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.masks_collected, 1)
        self.assertEqual(g.state.moves_used, 1)
        self.assertEqual(g.state.active_pos(), (5, 5))
        self.assertTrue(g.btn_undo.isEnabled())
        self.assertGreater(len(g.board._effects), 0)

        # undo restores the mask and clears effects
        _key(g, Qt.Key.Key_Z)
        self.assertEqual(g.state.masks_collected, 0)
        self.assertEqual(g.state.moves_used, 0)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertEqual(len(g.board._effects), 0)
        self.assertFalse(g.btn_undo.isEnabled())

        # WASD alias: D moves right again
        _key(g, Qt.Key.Key_D)
        self.assertEqual(g.state.active_pos(), (5, 5))
        self.assertEqual(g.state.moves_used, 1)

        # swap shields with Space; the other shield is at (4, 7)
        _key(g, Qt.Key.Key_Space)
        self.assertEqual(g.state.cur, 1)
        self.assertEqual(g.state.moves_used, 2)
        self.assertEqual(g.state.active_pos(), (4, 7))
        _key(g, Qt.Key.Key_Tab)
        self.assertEqual(g.state.cur, 0)
        self.assertEqual(g.state.moves_used, 3)

        # on-screen D-pad and swap button
        g.btn_left.click()
        _pump(30)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertEqual(g.state.moves_used, 4)
        g.btn_swap.click()
        _pump(30)
        self.assertEqual(g.state.cur, 1)
        self.assertEqual(g.state.moves_used, 5)
        _key(g, Qt.Key.Key_Semicolon)  # unrelated key is ignored
        self.assertEqual(g.state.moves_used, 5)

        # wall visibility can still be toggled from code and the (hidden) button
        self.assertTrue(g.state.wall_vis)
        g.toggle_walls()
        _pump(30)
        self.assertFalse(g.state.wall_vis)
        self.assertEqual(g.btn_walls.text(), "Стены: призрак")
        g.btn_walls.click()
        _pump(30)
        self.assertTrue(g.state.wall_vis)
        self.assertEqual(g.btn_walls.text(), "Стены: твёрдые")

        # restart with R
        _key(g, Qt.Key.Key_R)
        self.assertEqual(g.state.moves_used, 0)
        self.assertEqual(g.state.masks_collected, 0)
        self.assertEqual(g.state.cur, 0)
        self.assertFalse(g.overlay.isVisible())

    def test_mask_effects_plus_minus_and_done(self):
        from xorclone import theme

        rows = room((4, 4, 10, 8), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (8, 5): "G", (4, 7): "B",
        })
        win, g = self._game([Level(1, "Two masks", rows)])

        def bursts():
            return [e for e in g.board._effects
                    if e.get("kind") == "burst"
                    and e.get("label") in ("+1", "-1", "DONE")]

        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.masks_collected, 1)
        self.assertEqual(len(bursts()), 1)
        self.assertEqual((bursts()[0]["label"], bursts()[0]["color"]),
                         ("+1", "#ffd166"))

        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.masks_collected, 2)
        self.assertEqual(len(bursts()), 2)
        last = bursts()[-1]
        self.assertEqual((last["label"], last["color"]),
                         ("DONE", theme.GREEN))

        g.board._effects.clear()
        g.board.notify_events([("mask_destroyed", 5, 5)])
        self.assertEqual(len(bursts()), 1)
        destroyed = bursts()[0]
        self.assertEqual((destroyed["label"], destroyed["color"]),
                         ("-1", theme.RED))
        self.assertGreater(destroyed.get("label_scale", 1.0), 1.0)
        self.assertTrue(destroyed.get("label_outline"))
        self.assertGreater(destroyed.get("dur", 0.0), 0.75)
        self.assertFalse(g.board.grab().isNull())

    def test_sound_toggle_persists(self):
        win, g = self._game()
        self.assertIn("вкл", g.btn_sound.text())
        g.btn_sound.click()
        _pump(30)
        self.assertIn("выкл", g.btn_sound.text())
        self.assertFalse(self.save.settings["sound"])
        self.assertFalse(self.audio.enabled)
        self.assertFalse(SaveData(self.save.path).settings["sound"])
        g.btn_sound.click()
        _pump(30)
        self.assertTrue(self.save.settings["sound"])
        self.assertIn("вкл", g.btn_sound.text())

    def test_animation_toggle_persists_and_updates_board(self):
        win, g = self._game()
        self.assertIn("вкл", g.btn_anim.text())
        g.btn_anim.click()
        _pump(30)
        self.assertIn("выкл", g.btn_anim.text())
        self.assertFalse(self.save.settings["animations"])
        self.assertFalse(g.board.animations_enabled())
        self.assertFalse(SaveData(self.save.path).animations_enabled())
        g.btn_anim.click()
        _pump(30)
        self.assertIn("вкл", g.btn_anim.text())
        self.assertTrue(self.save.settings["animations"])
        self.assertTrue(g.board.animations_enabled())
        self.assertTrue(SaveData(self.save.path).animations_enabled())

    def test_disable_animations_keeps_state_and_skips_disabled_ones(self):
        win, g = self._game()
        b = g.board
        self.assertTrue(b.animations_enabled())
        self.assertTrue(b._timer.isActive())
        self.save.set_animations(False)
        g._apply_animation_settings()
        self.assertFalse(b.animations_enabled())
        # The registry decides which animations survive the setting.
        self.assertFalse(b._animation_on("board_tiles"))
        self.assertEqual(b._animation_on("board_slide"),
                         animations.ANIMATIONS["board_slide"]["always_on"])
        self.assertEqual(b._animation_on("board_shield"),
                         animations.ANIMATIONS["board_shield"]["always_on"])
        self.assertEqual(b._animation_on("board_camera"),
                         animations.ANIMATIONS["board_camera"]["always_on"])
        self.assertEqual(b._timer.isActive(), b._ambient_clock_needed())

        # The move and mask pickup still happen exactly as usual.
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.masks_collected, 1)
        self.assertEqual(g.state.moves_used, 1)
        self.assertEqual(g.state.active_pos(), (5, 5))
        self.assertTrue(g.btn_undo.isEnabled())
        if not animations.ANIMATIONS["board_slide"]["always_on"]:
            self.assertFalse(any(e["kind"] == "slide" for e in b._effects))
        if animations.ANIMATIONS["board_effects"]["always_on"]:
            self.assertTrue(any(e["kind"] == "burst" for e in b._effects))
        else:
            self.assertFalse(any(e["kind"] == "burst" for e in b._effects))
        self.assertFalse(b.grab().isNull())

        # Undo history and the board state are untouched by the mode.
        _key(g, Qt.Key.Key_Z)
        self.assertEqual(g.state.masks_collected, 0)
        self.assertEqual(g.state.moves_used, 0)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertFalse(g.btn_undo.isEnabled())

        # Without slide animation long-slide sounds resolve immediately.
        if not animations.ANIMATIONS["board_slide"]["always_on"]:
            g._long_slides_pending = 0
            g._play_action_sounds([], [{"dist": 3}], True)
            self.assertEqual(g._long_slides_pending, 0)

        # Turning animations back on resumes all visual effects.
        self.save.set_animations(True)
        g._apply_animation_settings()
        self.assertTrue(b._timer.isActive())
        _key(g, Qt.Key.Key_Right)
        self.assertGreater(len(b._effects), 0)

    def test_header_controls_share_quick_save_height(self):
        win, g = self._game()
        for widget in (g.btn_back, g.btn_editor, g.btn_sound, g.btn_anim,
                       g.btn_settings, g.btn_help, g.lbl_save):
            self.assertEqual(widget.minimumHeight(), 36)
            self.assertEqual(widget.maximumHeight(), 36)
        self.assertFalse(win.menu.grab().isNull())

    def test_quicksave_badge_shows_level_and_remaining_moves(self):
        win, g = self._game()
        self.assertFalse(g.lbl_save.isVisible())

        _key(g, Qt.Key.Key_Right)  # 1 move
        _key(g, Qt.Key.Key_F5)
        self.assertTrue(g.lbl_save.isVisible())
        text = g.lbl_save.text()
        self.assertIn("УР. 01", text)
        self.assertIn("ОСТАЛОСЬ ХОДОВ: 1999", text)
        self.assertIn("F9", text)
        self.assertNotIn("\n", text)
        self.assertEqual(g.lbl_save.height(), g.btn_sound.height())
        self.assertIn("F9", g.lbl_save.toolTip())

        # The badge keeps the saved snapshot's moves even after new moves,
        # and a repeated F5 updates both the level and remaining moves.
        _key(g, Qt.Key.Key_Left)  # 2nd move
        self.assertEqual(g.state.moves_remaining, 1998)
        self.assertIn("ОСТАЛОСЬ ХОДОВ: 1999", g.lbl_save.text())
        _key(g, Qt.Key.Key_F5)
        self.assertIn("ОСТАЛОСЬ ХОДОВ: 1998", g.lbl_save.text())

        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_F9)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertEqual(g.state.moves_remaining, 1998)
        self.assertIn("УР. 01", g.lbl_save.text())
        self.assertIn("ОСТАЛОСЬ ХОДОВ: 1998", g.lbl_save.text())

    def test_level_start_and_final_messages_with_macros(self):
        from xorclone.maps import LevelSettings

        story = LevelSettings(
            start_message="Добро пожаловать!\n[Рыба] Вперёд!",
            final_message="Победа!\n[Кристалл] До встречи.",
        )
        levels = [Level(number=1, title="Story", rows=MICRO_ROWS,
                        settings=story)] + _micro_levels()[1:]
        win = self.make_window(levels)
        win._start_level(1)
        _pump(80)
        g = win.game
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "start")
        self.assertEqual(g.overlay.title.text(), "Перед стартом")
        start_body = g.overlay.body.text()
        self.assertIn("data:image/png;base64,", start_body)
        self.assertIn("<br>", start_body)
        self.assertIn("Добро пожаловать!", start_body)
        self.assertIn("Вперёд!", start_body)
        # No moves are accepted while the start message is open.
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.moves_used, 0)
        btns = _buttons(g.overlay)
        self.assertIn("OK", btns)
        btns["OK"].click()
        _pump(40)
        self.assertFalse(g.overlay.isVisible())

        _key(g, Qt.Key.Key_Right)  # mask
        _key(g, Qt.Key.Key_Right)  # exit -> win
        _pump(950)
        self.assertEqual(g.state.status, "won")
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "final")
        self.assertEqual(g.overlay.title.text(), "Финал уровня")
        final_body = g.overlay.body.text()
        self.assertIn("data:image/png;base64,", final_body)
        self.assertIn("Победа!", final_body)
        self.assertIn("До встречи.", final_body)
        final_btns = _buttons(g.overlay)
        self.assertIn("OK", final_btns)
        final_btns["OK"].click()
        _pump(40)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")
        self.assertIn("Ходов сделано: 2", g.overlay.body.text())

    def test_disable_animations_win_overlay_follows_policy(self):
        win, g = self._game()
        self.save.set_animations(False)
        g._apply_animation_settings()
        _key(g, Qt.Key.Key_Right)  # mask
        _key(g, Qt.Key.Key_Right)  # exit -> win
        self.assertEqual(g.state.status, "won")
        self.assertEqual(g.state.moves_used, 2)
        self.assertTrue(self.save.is_completed(1))
        if animations.ANIMATIONS["win_overlay_delay"]["always_on"]:
            self.assertFalse(g.overlay.isVisible())
            _pump(850)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")
        self.assertIn("Ходов сделано: 2", g.overlay.body.text())

    def test_zoom_camera_pan_follows_animation_policy(self):
        win, g = self._game()
        g.board.set_zoom_cells(8)  # 8x8: camera centres around B (4, 5)
        self.assertTrue(g.board.zoomed())
        self.assertEqual((g.board._cam_x, g.board._cam_y), (0, 1))
        _key(g, Qt.Key.Key_Right)  # move to (5, 5): target camera (1, 1)
        self.assertEqual((g.board._cam_x, g.board._cam_y), (1, 1))
        if animations.enabled("board_camera", True):
            self.assertIsNotNone(g.board._cam_anim)
        _pump(400)
        self.assertEqual((g.board._view_x, g.board._view_y), (1.0, 1.0))
        self.assertIsNone(g.board._cam_anim)

        # Disabling animations snaps the camera immediately on the next step.
        self.save.set_animations(False)
        g._apply_animation_settings()
        _key(g, Qt.Key.Key_Down)  # B (5, 5) -> (5, 6), target camera (1, 2)
        self.assertEqual(g.state.active_pos(), (5, 6))
        self.assertIsNone(g.board._cam_anim)
        self.assertEqual((g.board._cam_x, g.board._cam_y), (1, 2))
        self.assertEqual((g.board._view_x, g.board._view_y), (1.0, 2.0))

    def test_zoom_cycles_8_and_16_via_key_and_button(self):
        win, g = self._game()
        first, second = config.ZOOM_LEVELS
        # Micro map shield B at (4, 5): the 16x16 window starts at (0, 0),
        # while the 8x8 window starts at (0, 1).
        cams = {16: (0, 0), 8: (0, 1)}
        self.assertEqual(g.board.zoom_cells(), 0)
        self.assertEqual(g.btn_zoom.text(), "⛶  Зум: выкл")
        _key(g, Qt.Key.Key_X)
        self.assertTrue(g.board.zoomed())
        self.assertEqual(g.board.zoom_cells(), first)
        self.assertEqual(g.btn_zoom.text(), f"⛶  Зум {first}×{first}")
        self.assertIn(f"{second}×{second}", g.btn_zoom.toolTip())
        self.assertEqual((g.board._cam_x, g.board._cam_y), cams[first])

        _key(g, Qt.Key.Key_X)
        self.assertTrue(g.board.zoomed())
        self.assertEqual(g.board.zoom_cells(), second)
        self.assertEqual(g.btn_zoom.text(), f"⛶  Зум {second}×{second}")
        self.assertIn("полный вид", g.btn_zoom.toolTip())
        self.assertEqual((g.board._cam_x, g.board._cam_y), cams[second])
        self.assertFalse(g.board.grab().isNull())

        # The on-screen button follows the same off -> first -> second -> off cycle.
        g.btn_zoom.click()
        _pump(30)
        self.assertFalse(g.board.zoomed())
        self.assertEqual(g.board.zoom_cells(), 0)
        self.assertEqual(g.btn_zoom.text(), "⛶  Зум: выкл")
        self.assertEqual((g.board._cam_x, g.board._cam_y), (0, 0))
        g.btn_zoom.click()
        _pump(30)
        self.assertEqual(g.board.zoom_cells(), first)
        self.assertEqual(g.btn_zoom.text(), f"⛶  Зум {first}×{first}")
        g.btn_zoom.click()
        _pump(30)
        self.assertEqual(g.board.zoom_cells(), second)
        self.assertEqual(g.btn_zoom.text(), f"⛶  Зум {second}×{second}")

        # Starting the level again resets zoom to off.
        g.start_level(1)
        _pump(30)
        self.assertFalse(g.board.zoomed())
        self.assertEqual(g.board.zoom_cells(), 0)
        self.assertEqual(g.btn_zoom.text(), "⛶  Зум: выкл")

    def test_zoom_16_minimap_recenter_and_first_key_swallowed(self):
        from PySide6.QtCore import QPoint

        win, g = self._game()
        g.board.set_zoom_cells(16)
        board = g.board
        self.assertEqual(board.zoom_cells(), 16)

        def click_minimap_cell(gx: int, gy: int) -> None:
            rect = g.radar_card._mini_rect()
            x = int(rect.x() + rect.width() * (gx + 0.5) / 32.0)
            y = int(rect.y() + rect.height() * (gy + 0.5) / 32.0)
            QTest.mouseClick(g.radar_card, Qt.MouseButton.LeftButton,
                             pos=QPoint(x, y))
            _pump(30)

        click_minimap_cell(20, 20)
        self.assertTrue(board.manual_camera())
        self.assertEqual(board._manual_cam_target, (12, 12))
        self.assertEqual((board._cam_x, board._cam_y), (12, 12))
        before_pos = g.state.active_pos()
        before_moves = g.state.moves_used

        # X normally cycles 16x16 -> off, but while detached it only recentres.
        _key(g, Qt.Key.Key_X)
        self.assertFalse(board.manual_camera())
        self.assertTrue(board.zoomed())
        self.assertEqual(board.zoom_cells(), 16)
        self.assertEqual(g.state.active_pos(), before_pos)
        self.assertEqual(g.state.moves_used, before_moves)
        self.assertEqual((board._cam_x, board._cam_y), (0, 0))

        # Same swallowing rule for a movement key; the next press moves.
        click_minimap_cell(25, 5)
        self.assertTrue(board.manual_camera())
        self.assertEqual(board._manual_cam_target, (16, 0))
        _key(g, Qt.Key.Key_Right)
        self.assertFalse(board.manual_camera())
        self.assertEqual(g.state.active_pos(), before_pos)
        self.assertEqual(g.state.moves_used, before_moves)
        self.assertEqual((board._cam_x, board._cam_y), (0, 0))
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.active_pos(), (5, 5))
        self.assertEqual(g.state.moves_used, before_moves + 1)
        self.assertEqual(board.zoom_cells(), 16)

    def test_surprise_hud_counter_animation_popup_and_undo(self):
        import unittest.mock as mock
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (7, 5): "G",
            (4, 6): "X", (4, 8): "B", (9, 9): "m",
        })
        settings = LevelSettings(min_masks=((4, 6, 2),))
        levels = [Level(n, f"Surprise {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        self.assertEqual(g.state.mask_total, 3)
        self.assertEqual(g.state.mask_goal, 2)
        self.assertEqual(g.radar_card.displayed_counts(), (0, 2))

        with mock.patch.object(config, "POPUP_DURATION_SEC", 0.18), \
             mock.patch.object(config, "POPUP_FADE_SEC", 0.05), \
             mock.patch.object(config, "MASK_COUNTER_ANIM_SEC", 0.22):
            # Collected-mask counter rolls up smoothly on pickup.
            _key(g, Qt.Key.Key_Right)
            self.assertEqual(g.state.masks_collected, 1)
            self.assertTrue(g.radar_card._anim_timer.isActive())
            _pump(380)
            self.assertEqual(g.radar_card.displayed_counts(), (1, 2))
            _key(g, Qt.Key.Key_Z)
            self.assertEqual(g.state.masks_collected, 0)
            _pump(380)
            self.assertEqual(g.radar_card.displayed_counts(), (0, 2))

            # Stepping on the configured Surprise raises the goal to 3 and
            # shows the self-disappearing popup above the box.
            _key(g, Qt.Key.Key_Down)
            self.assertEqual(g.state.active_pos(), (4, 6))
            self.assertEqual(g.state.mask_goal, 3)
            popups = g.board.active_popups()
            self.assertEqual(len(popups), 1)
            self.assertEqual(popups[0]["text"], "Количество масок выросло!")
            self.assertEqual((popups[0]["gx"], popups[0]["gy"]), (4.0, 6.0))
            self.assertEqual(popups[0]["big_number"], "3")
            metrics = g.board._popup_metrics(popups[0], g.board.board_rect())
            self.assertIsNotNone(metrics["font_b"])
            self.assertGreater(metrics["font_b"].pixelSize(),
                               metrics["font_t"].pixelSize())
            self.assertGreaterEqual(metrics["bh"], metrics["th"])
            self.assertTrue(g.radar_card._anim_timer.isActive())
            _pump(380)
            self.assertEqual(g.radar_card.displayed_counts(), (0, 3))
            self.assertEqual(g.board.active_popups(), [])

            # Undo restores the counter, the X tile and the untriggered state.
            _key(g, Qt.Key.Key_Z)
            self.assertEqual(g.state.mask_goal, 2)
            self.assertEqual(g.state.to_rows()[6][4], "X")
            self.assertEqual(g.board.active_popups(), [])
            _pump(380)
            self.assertEqual(g.radar_card.displayed_counts(), (0, 2))

            # The popup appears again when the Surprise is activated again.
            _key(g, Qt.Key.Key_Down)
            self.assertEqual(g.state.mask_goal, 3)
            self.assertEqual(len(g.board.active_popups()), 1)
            self.assertEqual(g.board.active_popups()[0]["text"],
                             "Количество масок выросло!")

    def test_surprise_extra_moves_hud_popup_and_undo(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (7, 5): "G",
            (4, 6): "X", (4, 8): "B", (9, 9): "m",
        })
        settings = LevelSettings(extra_moves=((4, 6, 5),))
        levels = [Level(n, f"Moves {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        initial = g.state.max_moves
        self.assertEqual(g.state.moves_remaining, initial)
        self.assertIn(f"Лимит: {initial} ходов", g.lbl_sub.text())

        _key(g, Qt.Key.Key_Down)
        self.assertEqual(g.state.active_pos(), (4, 6))
        self.assertEqual(g.state.max_moves, initial + 5)
        self.assertEqual(g.state.moves_remaining, initial + 4)
        self.assertEqual(g.state.moves_used, 1)
        self.assertIn(f"Лимит: {initial + 5} ходов", g.lbl_sub.text())
        popups = g.board.active_popups()
        self.assertEqual([p["text"] for p in popups],
                         ["Дополнительные ходы!"])
        self.assertEqual(popups[0]["big_number"], "+5")
        self.assertEqual((popups[0]["gx"], popups[0]["gy"]), (4.0, 6.0))
        from xorclone import theme
        self.assertEqual(g.board._popup_number_color(popups[0], theme.AMBER),
                         theme.AMBER)

        _key(g, Qt.Key.Key_Z)
        self.assertEqual(g.state.max_moves, initial)
        self.assertEqual(g.state.moves_remaining, initial)
        self.assertEqual(g.state.moves_used, 0)
        self.assertIn(f"Лимит: {initial} ходов", g.lbl_sub.text())

    def test_surprise_negative_moves_hud_popup_and_undo(self):
        from xorclone.engine import STATUS_OUT_OF_MOVES

        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (7, 5): "G",
            (4, 6): "X", (4, 8): "B", (9, 9): "m",
        })
        settings = LevelSettings(extra_moves=((4, 6, -5),))
        levels = [Level(n, f"Penalty {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        initial = g.state.max_moves
        self.assertEqual(g.state.moves_remaining, initial)
        self.assertIn(f"Лимит: {initial} ходов", g.lbl_sub.text())

        _key(g, Qt.Key.Key_Down)
        self.assertEqual(g.state.active_pos(), (4, 6))
        self.assertEqual(g.state.max_moves, initial)
        self.assertEqual(g.state.moves_remaining, initial - 6)
        self.assertEqual(g.state.moves_used, 6)
        self.assertIn(f"Лимит: {initial} ходов", g.lbl_sub.text())
        popups = g.board.active_popups()
        self.assertEqual([p["text"] for p in popups], ["Потеря запаса ходов!"])
        self.assertEqual(popups[0]["big_number"], "-5")
        self.assertEqual((popups[0]["gx"], popups[0]["gy"]), (4.0, 6.0))
        from xorclone import theme
        self.assertEqual(g.board._popup_number_color(popups[0], theme.AMBER),
                         theme.RED)

        _key(g, Qt.Key.Key_Z)
        self.assertEqual(g.state.max_moves, initial)
        self.assertEqual(g.state.moves_remaining, initial)
        self.assertEqual(g.state.moves_used, 0)
        self.assertIn(f"Лимит: {initial} ходов", g.lbl_sub.text())

        # A large penalty empties the remaining moves and ends the level.
        heavy = LevelSettings(extra_moves=((4, 6, -9999),))
        levels = [Level(n, f"Heavy {n}", rows, heavy)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        _key(g, Qt.Key.Key_Down)
        self.assertEqual(g.state.moves_remaining, 0)
        self.assertEqual(g.state.status, STATUS_OUT_OF_MOVES)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "out")
        self.assertIn("Ходы закончились", g.overlay.title.text())
        _pump(60)

    def test_surprise_lowers_masks_needed_to_open_exit_in_ui(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (7, 5): "G",
            (4, 6): "X", (4, 8): "B", (9, 9): "m",
        })
        settings = LevelSettings(min_masks=((4, 6, 2),))
        levels = [Level(n, f"Surprise {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        _key(g, Qt.Key.Key_Right)  # mask 1
        _key(g, Qt.Key.Key_Right)  # mask 2 -> exit opens despite mask 3
        self.assertEqual(g.state.masks_collected, 2)
        self.assertEqual(g.state.mask_total, 3)
        self.assertEqual(g.state.status, "playing")
        g.board.grab()
        self.assertTrue(g.board._prev_exit_open)
        _key(g, Qt.Key.Key_Right)  # enter the open exit
        self.assertEqual(g.state.status, "won")
        self.assertEqual(g.state.masks_collected, 2)
        _pump(850)  # let the delayed win overlay fire before teardown

    def test_dense_fog_clears_next_to_shield_and_undo_restores(self):
        rows = room((4, 4, 12, 12), {
            (4, 5): "A", (6, 5): "m", (7, 5): "G", (4, 8): "B",
        })
        settings = LevelSettings(dense_fog=((6, 5), (10, 10)))
        levels = [Level(n, f"Dense fog {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        self.assertEqual(g.state.dense_fog, {(6, 5), (10, 10)})
        self.assertFalse(g.board.grab().isNull())

        # Quick save must preserve the dense fog layer.
        _key(g, Qt.Key.Key_F5)
        _key(g, Qt.Key.Key_Right)  # B (4,5) -> (5,5): adjacent to fog (6,5)
        self.assertEqual(g.state.active_pos(), (5, 5))
        self.assertEqual(g.state.dense_fog, {(10,10)})  # far fog stays
        self.assertEqual(g.state.masks_collected, 0)  # mask still under fog
        self.assertTrue(g.board._fog.is_revealed(6, 5))
        self.assertFalse(g.board.grab().isNull())

        # Full undo restores the dense fog cell (and the mask under it).
        _key(g, Qt.Key.Key_Z)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertEqual(g.state.dense_fog, {(6, 5), (10, 10)})
        self.assertEqual(g.state.to_rows()[5][6], "m")

        # Quick load after re-clearing also brings the dense fog back.
        _key(g, Qt.Key.Key_Right)
        self.assertNotIn((6, 5), g.state.dense_fog)
        _key(g, Qt.Key.Key_F9)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertEqual(g.state.dense_fog, {(6, 5), (10, 10)})
        self.assertFalse(g.board.grab().isNull())

    def test_dense_fog_is_cleared_by_sun_and_undo_restores_it(self):
        rows = room((4, 4, 12, 12), {
            (4, 5): "A", (5, 5): "*", (4, 8): "B", (9, 8): "G",
        })
        settings = LevelSettings(dense_fog=((10, 5), (10, 6)))
        levels = [Level(n, f"Dense sun {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        self.assertEqual(g.state.dense_fog, {(10, 5), (10, 6)})
        _key(g, Qt.Key.Key_Right)  # collect the little sun
        self.assertTrue(g.state.sun_found)
        self.assertEqual(g.state.dense_fog, set())
        _key(g, Qt.Key.Key_Z)
        self.assertFalse(g.state.sun_found)
        self.assertEqual(g.state.dense_fog, {(10, 5), (10, 6)})
        self.assertEqual(g.state.to_rows()[5][5], "*")
        self.assertFalse(g.board.grab().isNull())

    def test_surprise_counter_and_custom_message_popups_do_not_overlap(self):
        import unittest.mock as mock
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (7, 5): "G",
            (4, 6): "X", (4, 8): "B", (9, 9): "m",
        })
        settings = LevelSettings(
            messages=((4, 6, "Секрет Сюрприза"),),
            min_masks=((4, 6, 2),),
        )
        levels = [Level(n, f"Surprise msg {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        with mock.patch.object(config, "POPUP_DURATION_SEC", 0.18), \
             mock.patch.object(config, "POPUP_FADE_SEC", 0.05):
            _key(g, Qt.Key.Key_Down)
            # The shield has already stepped onto the Surprise cell, but the
            # configured message is shown first and Surprise is not yet active.
            self.assertEqual([p["text"] for p in g.board.active_popups()],
                             ["Секрет Сюрприза"])
            self.assertEqual(g.state.active_pos(), (4, 6))
            self.assertEqual(g.state.moves_used, 1)
            self.assertNotIn("Количество масок выросло!",
                             [p["text"] for p in g.board.active_popups()])
            self.assertFalse(g.board.grab().isNull())
            _pump(420)
            # After the message, Surprise logic runs and shows its own popup.
            self.assertEqual(g.state.active_pos(), (4, 6))
            self.assertEqual(g.state.moves_used, 1)
            popups = g.board.active_popups()
            self.assertEqual([p["text"] for p in popups],
                             ["Количество масок выросло!"])
            layouts = g.board.popup_layouts()
            self.assertEqual(len(layouts), 1)
            self.assertFalse(g.board.grab().isNull())

    def test_object_message_popup_once_and_undo_restores_it(self):
        import unittest.mock as mock
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (7, 5): "G", (4, 8): "B",
        })
        settings = LevelSettings(messages=((5, 5, "Первая [s] маска!"),))
        levels = [Level(n, f"Message {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        with mock.patch.object(config, "POPUP_DURATION_SEC", 0.18), \
             mock.patch.object(config, "POPUP_FADE_SEC", 0.05):
            _key(g, Qt.Key.Key_Right)
            # Shield is already on the mask cell, pickup waits for the message.
            self.assertEqual(g.state.active_pos(), (5, 5))
            self.assertEqual(g.state.moves_used, 1)
            self.assertEqual(g.state.masks_collected, 0)
            popups = g.board.active_popups()
            self.assertEqual(len(popups), 1)
            self.assertEqual(popups[0]["text"], "Первая [s] маска!")
            self.assertEqual((popups[0]["gx"], popups[0]["gy"]), (5.0, 5.0))
            # Object messages use the same inline macro renderer as story
            # messages: no forced line breaks around the icon.
            metrics = g.board._popup_metrics(
                popups[0], g.board.board_rect()
            )
            doc_html = metrics["doc"].toHtml()
            self.assertIn("data:image/png;base64,", doc_html)
            self.assertIn("Первая", doc_html)
            self.assertIn("маска!", doc_html)
            self.assertNotIn("<br", doc_html)
            self.assertFalse(g.board.grab().isNull())
            _pump(420)
            self.assertEqual(g.state.masks_collected, 1)
            self.assertEqual(g.state.active_pos(), (5, 5))
            self.assertEqual(g.state.moves_used, 1)
            self.assertEqual(g.board.active_popups(), [])
            _pump(120)
            _key(g, Qt.Key.Key_Right)  # second mask has no message
            self.assertEqual(g.state.masks_collected, 2)
            self.assertEqual(g.board.active_popups(), [])
            _key(g, Qt.Key.Key_Z)
            _key(g, Qt.Key.Key_Z)  # undo first pickup: message is restored
            self.assertEqual(g.state.masks_collected, 0)
            self.assertEqual(g.state.active_pos(), (4, 5))
            _key(g, Qt.Key.Key_Right)
            self.assertEqual([p["text"] for p in g.board.active_popups()],
                             ["Первая [s] маска!"])
            self.assertEqual(g.state.masks_collected, 0)
            self.assertEqual(g.state.active_pos(), (5, 5))
            _pump(420)
            self.assertEqual(g.state.masks_collected, 1)
            self.assertEqual(g.board.active_popups(), [])

    def test_active_object_messages_precede_teleport_and_win(self):
        import unittest.mock as mock
        # Teleport pad with a configured message: shield waits for the
        # popup before actually teleporting.
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "T", (8, 5): "T", (4, 8): "B",
        })
        settings = LevelSettings(messages=((5, 5, "Вход в телепорт"),))
        levels = [Level(n, f"Teleport msg {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        with mock.patch.object(config, "POPUP_DURATION_SEC", 0.18), \
             mock.patch.object(config, "POPUP_FADE_SEC", 0.05):
            _key(g, Qt.Key.Key_Right)
            # The shield is already standing on the teleport pad, but the
            # teleport logic has not fired yet.
            self.assertEqual(g.state.active_pos(), (5, 5))
            self.assertEqual(g.state.moves_used, 1)
            self.assertEqual([p["text"] for p in g.board.active_popups()],
                             ["Вход в телепорт"])
            self.assertFalse(g.board.grab().isNull())
            _pump(420)
            self.assertEqual(g.state.active_pos(), (9, 5))
            self.assertEqual(g.state.moves_used, 1)
            self.assertEqual(g.board.active_popups(), [])
            # Undo returns before the teleport; the message can show again.
            _key(g, Qt.Key.Key_Z)
            self.assertEqual(g.state.active_pos(), (4, 5))
            self.assertEqual(g.state.moves_used, 0)
            _key(g, Qt.Key.Key_Right)
            self.assertEqual(g.state.active_pos(), (5, 5))
            self.assertEqual([p["text"] for p in g.board.active_popups()],
                             ["Вход в телепорт"])

        # Exit door with a message: the message is shown while the level is
        # not won yet, then the winning move runs after the popup.
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "G", (4, 8): "B",
        })
        settings = LevelSettings(messages=((6, 5, "Дверь открыта"),))
        levels = [Level(n, f"Exit msg {n}", rows, settings)
                  for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        with mock.patch.object(config, "POPUP_DURATION_SEC", 0.18), \
             mock.patch.object(config, "POPUP_FADE_SEC", 0.05):
            _key(g, Qt.Key.Key_Right)  # collect the only mask
            self.assertEqual(g.state.masks_collected, 1)
            _key(g, Qt.Key.Key_Right)  # step into the door
            self.assertEqual(g.state.status, "playing")
            self.assertEqual(g.state.active_pos(), (6, 5))
            self.assertEqual(g.state.moves_used, 2)
            self.assertEqual([p["text"] for p in g.board.active_popups()],
                             ["Дверь открыта"])
            _pump(420)
            self.assertEqual(g.state.status, "won")
            self.assertEqual(g.state.active_pos(), (6, 5))
            _pump(900)
            self.assertTrue(g.overlay.isVisible())
            self.assertEqual(g.overlay.mode, "win")

    def test_minimap_click_navigates_zoom_and_any_key_recenters_only(self):
        from PySide6.QtCore import QPoint

        win, g = self._game()
        g.board.set_zoom_cells(8)  # 8x8 zoom on
        self.assertTrue(g.board.zoomed())
        board = g.board

        def click_minimap_cell(gx: int, gy: int) -> None:
            rect = g.radar_card._mini_rect()
            x = int(rect.x() + rect.width() * (gx + 0.5) / 32.0)
            y = int(rect.y() + rect.height() * (gy + 0.5) / 32.0)
            QTest.mouseClick(g.radar_card, Qt.MouseButton.LeftButton,
                             pos=QPoint(x, y))
            _pump(30)

        click_minimap_cell(20, 20)
        self.assertTrue(board.manual_camera())
        self.assertEqual(board._manual_cam_target, (16, 16))
        self.assertEqual((board._cam_x, board._cam_y), (16, 16))
        before_pos = g.state.active_pos()
        before_moves = g.state.moves_used

        # X would normally toggle zoom off; while detached it only recentres.
        _key(g, Qt.Key.Key_X)
        self.assertFalse(board.manual_camera())
        self.assertTrue(board.zoomed())
        self.assertEqual(g.state.active_pos(), before_pos)
        self.assertEqual(g.state.moves_used, before_moves)
        self.assertEqual((board._cam_x, board._cam_y), (0, 1))
        self.assertEqual((board._view_x, board._view_y), (0.0, 1.0))

        # Same for a movement key: first press only positions the zoom.
        click_minimap_cell(25, 5)
        self.assertTrue(board.manual_camera())
        _key(g, Qt.Key.Key_Right)
        self.assertFalse(board.manual_camera())
        self.assertEqual(g.state.active_pos(), before_pos)
        self.assertEqual(g.state.moves_used, before_moves)
        self.assertEqual((board._cam_x, board._cam_y), (0, 1))

        # The next key press acts normally again.
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.active_pos(), (5, 5))
        self.assertEqual(g.state.moves_used, before_moves + 1)

    def test_win_door_entry_plays_before_completion_overlay(self):
        win, g = self._game()
        _key(g, Qt.Key.Key_Right)  # mask
        _key(g, Qt.Key.Key_Right)  # enter the open exit door
        self.assertEqual(g.state.status, "won")
        self.assertFalse(g.overlay.isVisible())
        self.assertTrue(g.board._win_exit_active)
        entries = [e for e in g.board._effects if e["kind"] == "exit_entry"]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual((entry["fx"], entry["fy"], entry["tx"], entry["ty"]),
                         (5, 5, 6, 5))
        self.assertLess(entry["dur"], 0.7)
        self.assertFalse(g.board.grab().isNull())
        _pump(850)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")

    def test_sun_undo_returns_sun_tile_and_fog_veil(self):
        rows = room((1, 1, 30, 30), {
            (4, 5): "A", (5, 5): "*", (2, 2): "B", (28, 28): "G",
        })
        levels = [Level(n, f"Sun {n}", rows) for n in range(1, LEVEL_COUNT + 1)]
        win, g = self._game(levels)
        before_fog = g.board.fog_bytes()
        self.assertFalse(all(before_fog))
        _key(g, Qt.Key.Key_Right)  # pick up the little sun
        self.assertTrue(g.state.sun_found)
        self.assertTrue(all(g.board.fog_bytes()))
        _key(g, Qt.Key.Key_Z)  # undo
        self.assertFalse(g.state.sun_found)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertIn("*", g.state.to_rows()[5])
        self.assertEqual(g.board.fog_bytes(), before_fog)
        self.assertNotEqual(g.board._render_fog(g.board.board_rect().width(),
                                               g.board.devicePixelRatioF()),
                            (None, None))

    def test_win_flow_records_progress_and_advances(self):
        win, g = self._game()
        _key(g, Qt.Key.Key_Right)  # mask
        _key(g, Qt.Key.Key_Right)  # exit -> win
        self.assertEqual(g.state.status, "won")
        self.assertEqual(g.state.moves_used, 2)
        self.assertTrue(self.save.is_completed(1))
        self.assertEqual(self.save.best_moves(1), 2)
        self.assertIn("✓ Пройден", g.lbl_sub.text())
        self.assertNotIn("Букв", g.lbl_sub.text())
        self.assertFalse(g.overlay.isVisible())  # the overlay is delayed for the animation
        _pump(850)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")
        self.assertIn("Уровень пройден", g.overlay.title.text())
        self.assertIn("Ходов сделано: 2", g.overlay.body.text())
        self.assertNotIn("DECEITFUL", g.overlay.body.text())
        self.assertNotIn("Получена буква", g.overlay.body.text())

        # the completed card shows a green check; all levels stay available
        win._show_levels()
        _pump(60)
        cards = {c.level.number: c for c in win.levels_page.cards}
        self.assertTrue(cards[1].completed)
        self.assertEqual(cards[1].best_moves, 2)
        self.assertEqual(win.levels_page.lbl_progress.text(), "Пройдено 1 / 15")

        # back into the game and use the overlay's "next level" button
        win._start_level(1)
        _pump(60)
        g = win.game
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        btns = _buttons(g.overlay)
        next_btn = next(b for text, b in btns.items() if text.startswith("Следующий уровень"))
        self.assertIn("02", next_btn.text())
        next_btn.click()
        _pump(80)
        self.assertEqual(g.level.number, 2)
        self.assertEqual(g.state.status, "playing")
        self.assertFalse(g.overlay.isVisible())

    def test_win_overlay_enter_activates_primary_continue_button(self):
        from PySide6.QtWidgets import QApplication

        win, g = self._game()
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")
        focused = QApplication.focusWidget()
        self.assertIsInstance(focused, QPushButton)
        self.assertEqual(focused.property("kind"), "primary")
        self.assertIn("Следующий уровень", focused.text())
        QTest.keyClick(focused, Qt.Key.Key_Return)
        _pump(80)
        self.assertEqual(g.level.number, 2)
        self.assertEqual(g.state.status, "playing")
        self.assertFalse(g.overlay.isVisible())

    def test_show_all_levels_flag_unlocks_everything_including_hard(self):
        hard = {5: Level(5, "Hard Five", MICRO_ROWS)}
        with mock.patch.object(config, "SHOW_ALL_LEVELS", True):
            win = self.make_window(_micro_levels(), hard_levels=hard)
            win._show_levels()
            _pump(60)
            cards = {c.level.number: c for c in win.levels_page.cards}
            self.assertTrue(all(not c.locked for c in cards.values()))
            self.assertTrue(all(c.hard_visible for c in cards.values()))
            self.assertTrue(cards[5].hard_exists)
            # A level that is normally locked starts directly.
            win.levels_page._on_card(12)
            _pump(80)
            self.assertIs(win.stack.currentWidget(), win.game)
            self.assertEqual(win.game.level.number, 12)
            # A hard variant is available without completing all 15 levels.
            win._show_levels()
            _pump(60)
            card5 = next(c for c in win.levels_page.cards
                         if c.level.number == 5)
            hard_rect, _base_rect = card5._badge_rects()
            QTest.mouseClick(card5, Qt.MouseButton.LeftButton,
                             pos=hard_rect.center().toPoint())
            _pump(80)
            self.assertIs(win.stack.currentWidget(), win.game)
            self.assertTrue(win.game.hard)
            self.assertEqual(win.game.level.title, "Hard Five")

    def test_menu_shows_hard_progress_row_when_hard_set_is_open(self):
        hard = {
            1: Level(1, "Hard One", MICRO_ROWS),
            3: Level(3, "Hard Three", MICRO_ROWS),
        }
        win = self.make_window(_micro_levels(), hard_levels=hard)
        self.assertFalse(win.menu.hard_row_visible())
        win._show_menu()
        _pump(40)
        self.assertFalse(win.menu.grab().isNull())

        self.save.completed = {
            n: {"moves": 10 + n, "score": 10 + n}
            for n in range(1, LEVEL_COUNT + 1)
        }
        self.save.record_hard_completion(1, 42)
        win._show_menu()
        _pump(40)
        self.assertTrue(win.menu.hard_row_visible())
        self.assertFalse(win.menu.grab().isNull())

        # SHOW_ALL_LEVELS opens the advanced row without completing all 15.
        self.save.completed = {}
        with mock.patch.object(config, "SHOW_ALL_LEVELS", True):
            self.assertTrue(win.menu.hard_row_visible())
        # A window with no hard variants never paints an empty second row.
        for num, lv in list(win.menu.hard_levels.items()):
            win.menu.hard_levels.pop(num)
        self.assertFalse(win.menu.hard_row_visible())

    def test_completing_all_15_levels_shows_unlock_notice(self):
        hard = {1: Level(1, "Hard Micro", MICRO_ROWS)}
        win = self.make_window(_micro_levels(), hard_levels=hard)
        self.save.completed = {
            n: {"moves": 100 + n, "score": 100 + n}
            for n in range(1, 15)
        }
        win._start_level(15)
        _pump(60)
        g = win.game
        self.assertFalse(g._unlock_notice_shown)
        self.assertIsNone(g._unlock_notice)
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertTrue(self.save.all_base_completed)
        self.assertTrue(g.overlay.isVisible())
        self.assertIsNotNone(g._unlock_notice)
        self.assertTrue(g._unlock_notice.isVisible())
        self.assertIn("Открыты новые уровни", g._unlock_notice.windowTitle())
        notice_text = g._unlock_notice.text().lower()
        self.assertIn("усложнённые варианты", notice_text)
        self.assertIn("новые объекты", notice_text)
        g._unlock_notice.close()
        _pump(30)

        # After that, the hard-variant cells appear on the level cards.
        win._show_levels()
        _pump(60)
        cards = {c.level.number: c for c in win.levels_page.cards}
        self.assertTrue(all(c.hard_visible for c in cards.values()))
        self.assertTrue(cards[1].hard_exists)
        self.assertFalse(cards[1].hard_completed)
        self.assertFalse(cards[2].hard_exists)

    def test_win_overlay_escape_dismiss_and_reopen(self):
        win, g = self._game()
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertEqual(g.overlay.mode, "win")
        _key(g, Qt.Key.Key_Escape)  # dismiss (a next level exists)
        self.assertFalse(g.overlay.isVisible())
        # movement keys are ignored after winning
        _key(g, Qt.Key.Key_Left)
        self.assertEqual(g.state.status, "won")
        _key(g, Qt.Key.Key_Escape)  # reopen the win overlay
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "win")
        # "В меню" button returns to the main menu
        menu_btn = next(b for text, b in _buttons(g.overlay).items() if text == "В меню")
        menu_btn.click()
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.menu)
        self.assertEqual(win.menu.btn_play.text(), "▶  Продолжить игру")

    def test_out_of_moves_overlay_and_undo(self):
        win, g = self._game()
        g.state.moves_remaining = 1
        _key(g, Qt.Key.Key_Right)  # picks the mask, uses the last move
        self.assertEqual(g.state.status, "out_of_moves")
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "out")
        self.assertIn("Лимит 2000 ходов", g.overlay.subtitle.text())
        btns = _buttons(g.overlay)
        undo_btn = next(b for text, b in btns.items() if "Отменить ход" in text)
        undo_btn.click()
        _pump(60)
        self.assertFalse(g.overlay.isVisible())
        self.assertEqual(g.state.status, "playing")
        self.assertEqual(g.state.masks_collected, 0)
        self.assertEqual(g.state.moves_remaining, 1)
        self.assertEqual(g.state.moves_used, 1999)
        self.assertEqual(g.state.active_pos(), (4, 5))
        self.assertTrue(g.btn_left.isEnabled())

    def test_dead_overlay(self):
        win, g = self._game()
        _key(g, Qt.Key.Key_Right)
        g.state.status = "dead"
        g._after_action()
        _pump(40)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "dead")
        self.assertIn("Оба щита уничтожены", g.overlay.title.text())
        restart = next(b for text, b in _buttons(g.overlay).items() if "Начать заново" in text and b.isEnabled())
        restart.click()
        _pump(60)
        self.assertFalse(g.overlay.isVisible())
        self.assertEqual(g.state.status, "playing")
        self.assertEqual(g.state.moves_used, 0)

    def test_pause_overlay_blocks_movement(self):
        win, g = self._game()
        _key(g, Qt.Key.Key_Escape)
        self.assertTrue(g.overlay.isVisible())
        self.assertEqual(g.overlay.mode, "pause")
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.moves_used, 0)
        _key(g, Qt.Key.Key_Escape)
        self.assertFalse(g.overlay.isVisible())
        _key(g, Qt.Key.Key_Right)
        self.assertEqual(g.state.moves_used, 1)

    def test_second_shield_survives_first_shield_death(self):
        win = self.make_window(_death_levels())
        win._start_level(1)
        _pump(60)
        g = win.game
        g.setFocus()
        _key(g, Qt.Key.Key_Up)  # the chicken runs over Magus (A)
        self.assertEqual(g.state.alive, [True, False])
        self.assertEqual(g.state.status, "playing")
        self.assertEqual(g.state.cur, 0)
        self.assertIsNone(g.state.player_pos(1))
        # there is nobody to swap to
        _key(g, Qt.Key.Key_Space)
        self.assertEqual(g.state.cur, 0)
        self.assertFalse(g.overlay.isVisible())

    def test_help_page_legend_renders(self):
        win = self.make_window(_micro_levels())
        win._show_help("menu")
        _pump(80)
        shot = win.help_page.grab()
        self.assertFalse(shot.isNull())
        self.assertGreater(shot.width(), 100)


class TestAnimationSettingsAndMinimap(UITestCase):
    def test_menu_backdrop_follows_registry_policy(self):
        win = self.make_window(_micro_levels())
        _pump(60)
        self.assertTrue(win.menu._backdrop_anim_on)
        self.assertTrue(win.menu._timer.isActive())
        self.save.set_animations(False)
        win.menu.refresh()
        _pump(40)
        expected = animations.ANIMATIONS["menu_backdrop"]["always_on"]
        self.assertEqual(win.menu._backdrop_anim_on, expected)
        self.assertEqual(win.menu._timer.isActive(), expected)
        self.assertFalse(win.menu.grab().isNull())

        # The preference also applies when entering the game afterwards.
        win._start_level(1)
        _pump(60)
        self.assertFalse(win.game.board.animations_enabled())
        self.assertFalse(win.game.board._animation_on("board_tiles"))
        self.assertEqual(win.game.board._animation_on("board_camera"),
                         animations.ANIMATIONS["board_camera"]["always_on"])
        win._show_menu()
        _pump(40)
        self.assertEqual(win.menu._timer.isActive(), expected)

        self.save.set_animations(True)
        win.menu.refresh()
        _pump(40)
        self.assertTrue(win.menu._backdrop_anim_on)
        self.assertTrue(win.menu._timer.isActive())

    def test_sound_tab_has_disable_sound_checkbox_as_top_item(self):
        from xorclone.settings import SettingsDialog

        dlg = SettingsDialog(self.save, self.audio)
        self.addCleanup(dlg.deleteLater)
        dlg.show()
        _pump(40)
        self.assertEqual(dlg.tabs.tabText(0), "Звук")
        self.assertEqual(dlg.chk_disable_sound.text(), "Отключить звук")
        self.assertFalse(dlg.chk_disable_sound.isChecked())
        sound_layout = dlg.tabs.widget(0).layout()
        self.assertIs(sound_layout.itemAt(0).widget(), dlg.chk_disable_sound)
        self.assertTrue(dlg.chk_disable_sound.isVisible())

        dlg.chk_disable_sound.setChecked(True)
        _pump(20)
        self.assertFalse(self.save.settings["sound"])
        self.assertFalse(self.audio.enabled)
        self.assertFalse(SaveData(self.save.path).settings["sound"])

        dlg.chk_disable_sound.setChecked(False)
        _pump(20)
        self.assertTrue(self.save.settings["sound"])
        self.assertTrue(self.audio.enabled)
        self.assertTrue(SaveData(self.save.path).settings["sound"])

    def test_sound_tab_reflects_saved_disabled_sound(self):
        from xorclone.settings import SettingsDialog

        self.save.set_sound(False)
        dlg = SettingsDialog(self.save, self.audio)
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(dlg.chk_disable_sound.isChecked())

    def test_game_sound_button_stays_in_sync_after_settings(self):
        from xorclone import settings as settings_mod

        win = self.make_window(_micro_levels())
        win._start_level(1)
        _pump(60)
        g = win.game
        self.assertIn("вкл", g.btn_sound.text())

        class FakeDialog:
            def __init__(self, save, audio, parent=None):
                self.save = save
                self.audio = audio

            def exec(self):
                self.save.set_sound(False)
                return 1

        with mock.patch.object(settings_mod, "SettingsDialog", FakeDialog):
            g._show_settings()
        self.assertIn("выкл", g.btn_sound.text())
        self.assertFalse(g.audio.enabled)

        # Animation button also follows settings changed through the dialog.
        self.assertIn("вкл", g.btn_anim.text())
        self.save.set_animations(False)
        with mock.patch.object(settings_mod, "SettingsDialog", FakeDialog):
            g._show_settings()
        self.assertIn("выкл", g.btn_anim.text())
        self.assertFalse(g.board.animations_enabled())

        # The in-game button is kept and still toggles sound back on.
        g.btn_sound.click()
        _pump(20)
        self.assertIn("вкл", g.btn_sound.text())
        self.assertTrue(self.save.settings["sound"])
        self.assertTrue(g.audio.enabled)

    def test_system_tab_has_disable_animation_checkbox(self):
        from xorclone.settings import SettingsDialog

        dlg = SettingsDialog(self.save, self.audio)
        self.addCleanup(dlg.deleteLater)
        dlg.show()
        _pump(40)
        labels = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        self.assertEqual(labels, ["Звук", "Система"])
        self.assertEqual(dlg.chk_disable_animations.text(), "Отключить анимацию")
        self.assertFalse(dlg.chk_disable_animations.isChecked())
        self.assertFalse(dlg.grab().isNull())

        dlg.chk_disable_animations.setChecked(True)
        _pump(20)
        self.assertFalse(self.save.settings["animations"])
        self.assertFalse(self.save.animations_enabled())
        self.assertFalse(SaveData(self.save.path).animations_enabled())

        dlg.chk_disable_animations.setChecked(False)
        _pump(20)
        self.assertTrue(self.save.settings["animations"])
        self.assertTrue(SaveData(self.save.path).animations_enabled())

    def test_system_tab_reflects_saved_disabled_state(self):
        from xorclone.settings import SettingsDialog

        self.save.set_animations(False)
        dlg = SettingsDialog(self.save, self.audio)
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(dlg.chk_disable_animations.isChecked())

    def test_minimap_colors_and_active_shield(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage, QPainter
        from xorclone.engine import GameState
        from xorclone.game import (
            MINI_COLORS,
            MINI_SHIELD_ACTIVE,
            MINI_SHIELD_INACTIVE,
            _minimap_color,
            paint_minimap,
        )

        self.assertEqual(MINI_COLORS["g"], "#3ee6ff")   # H-field matches board
        self.assertEqual(MINI_COLORS["w"], "#7cff1a")   # V-field matches board
        self.assertEqual(MINI_COLORS["d"], "#ff7ad9")   # pink doll
        self.assertEqual(MINI_COLORS["T"], "#3b82f6")   # blue teleport

        rows = room((1, 1, 30, 30), {
            (2, 2): "A", (3, 2): "B",
            (4, 4): "d", (5, 4): "g", (6, 4): "w", (7, 4): "T",
        })
        state = GameState(rows)
        state.have_map = 0b1111
        self.assertEqual(_minimap_color("A", state), MINI_SHIELD_ACTIVE)
        self.assertEqual(_minimap_color("B", state), MINI_SHIELD_INACTIVE)
        state.cur = 1
        self.assertEqual(_minimap_color("A", state), MINI_SHIELD_INACTIVE)
        self.assertEqual(_minimap_color("B", state), MINI_SHIELD_ACTIVE)
        state.cur = 0

        img = QImage(128, 128, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 255))
        p = QPainter(img)
        paint_minimap(p, QRectF(0.0, 0.0, 128.0, 128.0), state)
        p.end()

        def rgb(hex_color: str) -> tuple[int, int, int]:
            c = QColor(hex_color)
            return c.red(), c.green(), c.blue()

        def center(gx: int, gy: int) -> tuple[int, int, int]:
            c = img.pixelColor(int(gx * 4 + 2), int(gy * 4 + 2))
            return c.red(), c.green(), c.blue()

        self.assertEqual(center(2, 2), (255, 255, 255))  # active B is white
        self.assertEqual(center(2, 2), rgb(MINI_SHIELD_ACTIVE))
        self.assertEqual(center(3, 2), rgb(MINI_SHIELD_INACTIVE))  # reserve A
        self.assertEqual(center(4, 4), rgb("#ff7ad9"))
        self.assertEqual(center(5, 4), rgb("#3ee6ff"))
        self.assertEqual(center(6, 4), rgb("#7cff1a"))
        self.assertEqual(center(7, 4), rgb("#3b82f6"))


class TestFieldTileVisuals(UITestCase):
    @staticmethod
    def _avg_rgb(ch: str) -> tuple[float, float, float]:
        from PySide6.QtGui import QColor, QImage, QPainter
        from xorclone import tiles

        img = QImage(96, 96, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 0))
        p = QPainter(img)
        try:
            tiles.draw_tile(p, 12, 12, 72, ch, t=0.0)
        finally:
            p.end()
        r = g = b = a = 0.0
        for y in range(img.height()):
            for x in range(img.width()):
                c = img.pixelColor(x, y)
                al = float(c.alpha())
                if al > 40:
                    r += c.red() * al
                    g += c.green() * al
                    b += c.blue() * al
                    a += al
        return r / a, g / a, b / a

    def test_minimap_colors_for_extended_objects_and_open_gates(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage, QPainter
        from xorclone.engine import GameState
        from xorclone.game import MINI_COLORS, MINI_GATE_OPEN, paint_minimap

        for ch in "*ruhqfeilLoNn><^vzXFK":
            self.assertIn(ch, MINI_COLORS)
        rows = room((1, 1, 30, 30), {
            (2, 2): "A", (29, 29): "B",
            (5, 5): "n", (6, 5): "L", (7, 5): "f", (8, 5): "l",
            (9, 5): "i", (10, 5): "z", (11, 5): ">",
        })
        state = GameState(rows)
        state.have_map = 0b1111

        def paint_pixel() -> tuple[int, int, int]:
            img = QImage(128, 128, QImage.Format.Format_ARGB32)
            img.fill(QColor(0, 0, 0, 255))
            p = QPainter(img)
            paint_minimap(p, QRectF(0.0, 0.0, 128.0, 128.0), state)
            p.end()
            c = img.pixelColor(5 * 4 + 2, 5 * 4 + 2)
            return c.red(), c.green(), c.blue()

        def rgb(hex_color: str) -> tuple[int, int, int]:
            c = QColor(hex_color)
            return c.red(), c.green(), c.blue()

        self.assertEqual(paint_pixel(), rgb(MINI_COLORS["n"]))
        state.lever_on = True
        self.assertEqual(paint_pixel(), rgb(MINI_GATE_OPEN))

        # The little sun reveals every minimap quadrant without map pieces.
        sun_rows = room((1, 1, 30, 30), {
            (2, 2): "A", (29, 29): "B", (20, 20): "m",
        })
        sun_state = GameState(sun_rows)
        sun_state.have_map = 0

        def far_pixel() -> tuple[int, int, int]:
            img = QImage(128, 128, QImage.Format.Format_ARGB32)
            img.fill(QColor(0, 0, 0, 255))
            p = QPainter(img)
            paint_minimap(p, QRectF(0.0, 0.0, 128.0, 128.0), sun_state)
            p.end()
            c = img.pixelColor(20 * 4 + 2, 20 * 4 + 2)
            return c.red(), c.green(), c.blue()

        self.assertNotEqual(far_pixel(), rgb(MINI_COLORS["m"]))
        sun_state.sun_found = True
        self.assertEqual(far_pixel(), rgb(MINI_COLORS["m"]))

    def test_new_teleport_palettes_and_static_exit_animation(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from xorclone import tiles

        palettes = [tiles.teleport_palette(i) for i in range(4)]
        self.assertEqual(len(set(palettes)), 4)
        self.assertEqual(tiles.teleport_palette(-5),
                         tiles.teleport_palette(0))

        def render(t: float, *, tid: int, animated: bool) -> QImage:
            img = QImage(96, 96, QImage.Format.Format_ARGB32)
            img.fill(QColor(0, 0, 0, 0))
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            tiles.draw_tile(p, 12, 12, 72, "P", t=t, teleport_id=tid,
                            teleport_animated=animated)
            p.end()
            return img

        def diff(a: QImage, b: QImage) -> int:
            return sum(
                1 for y in range(a.height()) for x in range(a.width())
                if a.pixel(x, y) != b.pixel(x, y)
            )

        self.assertGreater(diff(render(0.0, tid=1, animated=True),
                                render(0.7, tid=1, animated=True)), 20)
        self.assertEqual(diff(render(0.0, tid=1, animated=False),
                              render(1.3, tid=1, animated=False)), 0)
        self.assertGreater(diff(render(0.0, tid=1, animated=False),
                                render(0.0, tid=2, animated=False)), 20)

    def test_tiles_are_clipped_to_their_cell(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from xorclone import tiles
        from xorclone.levelkit import TILE_ORDER

        for ch in TILE_ORDER:
            with self.subTest(ch=ch):
                img = QImage(96, 96, QImage.Format.Format_ARGB32)
                img.fill(QColor(0, 0, 0, 0))
                p = QPainter(img)
                try:
                    tiles.draw_tile(p, 12, 12, 72, ch, t=0.0)
                finally:
                    p.end()
                # Glow/spark pixels must stay inside the 24x24 logical cell.
                outside = 0
                for y in range(96):
                    for x in range(96):
                        if 12 <= x < 84 and 12 <= y < 84:
                            continue
                        if img.pixelColor(x, y).alpha():
                            outside += 1
                self.assertEqual(outside, 0)

    def test_obsidian_is_a_dark_violet_crystal(self):
        kr, kg, kb = self._avg_rgb("K")
        orr, og, ob = self._avg_rgb("O")
        lum_k = 0.299 * kr + 0.587 * kg + 0.114 * kb
        lum_o = 0.299 * orr + 0.587 * og + 0.114 * ob
        self.assertLess(lum_o, lum_k * 0.72)
        self.assertGreater(ob, orr)

    def test_h_field_is_cyan_waves_v_field_green_diamonds(self):
        from xorclone import help as help_page
        from xorclone.levelkit import TILE_NAMES
        from xorclone.objects import object_name

        gr, gg, gb = self._avg_rgb("g")
        wr, wg, wb = self._avg_rgb("w")
        self.assertGreater(gb, gr + 80)   # H-field (g) draws cyan waves
        self.assertGreater(gb, gg + 5)
        self.assertGreater(wg, wb + 100)  # V-field (w) draws neon-lime diamond threads
        self.assertGreater(wg, wr + 50)
        self.assertEqual(TILE_NAMES["g"], object_name("g"))
        self.assertEqual(TILE_NAMES["w"], object_name("w"))
        legend = {char: name for char, name, *_ in help_page.LEGEND}
        self.assertEqual(legend["g"], object_name("g"))
        self.assertEqual(legend["w"], object_name("w"))

    def test_extended_tiles_render_and_legend_has_separate_new_block(self):
        from PySide6.QtGui import QColor, QImage, QPainter
        from PySide6.QtWidgets import QLabel
        from xorclone import help as help_page
        from xorclone.help import HelpPage, LEGEND, LEGEND_NEW, TileSwatch
        from xorclone import tiles

        from xorclone.levelkit import NEW_OBJECT_CHARS
        new_chars = [char for char, *_ in LEGEND_NEW]
        self.assertEqual(set(new_chars), set("*!ruhqfeilLoNn><^vzXFKOP~".replace(" ", "")))
        self.assertEqual(set(new_chars), set(NEW_OBJECT_CHARS))
        self.assertEqual(len(new_chars), len(set(new_chars)))
        old_chars = {char for char, *_ in LEGEND}
        self.assertFalse(old_chars & set(new_chars))

        # Every extended tile draws non-empty art, including the stateful
        # open-gate and switched-on lever variants.
        for ch in new_chars:
            for kwargs in ({}, {"open_": True, "lever_on": True}):
                img = QImage(72, 72, QImage.Format.Format_ARGB32)
                img.fill(QColor(0, 0, 0, 0))
                p = QPainter(img)
                try:
                    tiles.draw_tile(p, 8, 8, 56, ch, t=0.0, **kwargs)
                finally:
                    p.end()
                lit = sum(1 for y in range(72) for x in range(72)
                          if img.pixelColor(x, y).alpha() > 40)
                self.assertGreater(lit, 50, f"{ch} {kwargs}")

        # New objects are hidden until all 15 base levels are completed.
        with mock.patch.object(config, "SHOW_NEW_OBJECTS", False):
            locked_page = HelpPage(self.audio, save=self.save)
            self.addCleanup(locked_page.deleteLater)
            locked_page.resize(1000, 800)
            locked_page.show()
            _pump(40)
            self.assertFalse(locked_page.new_box.isVisible())
            self.assertFalse(locked_page.rules_extra.isVisible())
            self.assertEqual(
                sum(1 for sw in locked_page.findChildren(TileSwatch)
                    if sw.isVisible()), len(LEGEND))

            self.save.completed = {
                n: {"moves": 1, "score": 1}
                for n in range(1, LEVEL_COUNT + 1)
            }
            locked_page.refresh_visibility()
            _pump(40)
            self.assertTrue(locked_page.new_box.isVisible())
            self.assertTrue(locked_page.rules_extra.isVisible())
            labels = [lbl.text() for lbl in locked_page.findChildren(QLabel)]
            self.assertIn("Новые объекты", labels)
            swatches = locked_page.findChildren(TileSwatch)
            self.assertEqual(len(swatches), len(LEGEND) + len(LEGEND_NEW))
            self.assertFalse(locked_page.grab().isNull())

        # Development flag shows new objects even without progress.
        fresh = SaveData(self._case_dir / "help_fresh.json")
        with mock.patch.object(config, "SHOW_NEW_OBJECTS", True):
            dev_page = HelpPage(self.audio, save=fresh)
            self.addCleanup(dev_page.deleteLater)
            dev_page.resize(1000, 800)
            dev_page.show()
            _pump(40)
            self.assertTrue(dev_page.new_box.isVisible())
            self.assertTrue(dev_page.rules_extra.isVisible())


class TestLevelCard(UITestCase):
    def test_click_selects_base_or_hard_variant(self):
        save = SaveData(self._case_dir / "cards.json")
        self.save = save
        base = Level(1, "Dots and Waves", MICRO_ROWS)
        hard = Level(1, "Hard Dots", MICRO_ROWS)
        card = LevelCard(base)
        card.hard_level = hard
        card.resize(240, 190)
        card.refresh(save)
        self.assertFalse(card.locked)
        self.assertTrue(card.current)
        self.assertTrue(card.hard_exists)
        self.assertFalse(card.hard_unlocked)
        self.assertFalse(card.hard_visible)
        self.assertFalse(card.hard_completed)
        self.assertNotIn("Усложн", card.toolTip())
        hard_rect, _base_rect = card._badge_rects()
        self.assertEqual(card._zone_at(hard_rect.center()), "base")

        spy = QSignalSpy(card.clicked)
        # Before all 15 base levels are done there is no extra hard cell at
        # all; clicking the card starts the base variant.
        QTest.mouseClick(card, Qt.MouseButton.LeftButton,
                         pos=card.rect().center())
        _pump(20)
        self.assertEqual([(int(v[0]), bool(v[1]))
                          for v in _spy_values(spy)], [(1, False)])

        # All base levels completed: the hard cell appears and is selectable.
        save.completed = {
            n: {"moves": 1, "score": 1}
            for n in range(1, LEVEL_COUNT + 1)
        }
        card.refresh(save)
        self.assertTrue(card.hard_visible)
        self.assertTrue(card.hard_unlocked)
        QTest.mouseClick(card, Qt.MouseButton.LeftButton,
                         pos=hard_rect.center().toPoint())
        _pump(20)
        self.assertEqual([(int(v[0]), bool(v[1]))
                          for v in _spy_values(spy)],
                         [(1, False), (1, True)])
        save.record_hard_completion(1, 321)
        card.refresh(save)
        self.assertTrue(card.hard_completed)
        self.assertEqual(card.hard_best_moves, 321)

        # A level with no hard variant has a grey disabled slot (only after
        # unlocking, when the extra cell is shown).
        plain = LevelCard(Level(15, "The Decoder", MICRO_ROWS))
        plain.resize(240, 190)
        plain.refresh(save)
        self.assertFalse(plain.hard_exists)
        self.assertTrue(plain.hard_visible)
        plain_hard, _ = plain._badge_rects()
        plain_spy = QSignalSpy(plain.clicked)
        QTest.mouseClick(plain, Qt.MouseButton.LeftButton,
                         pos=plain_hard.center().toPoint())
        _pump(20)
        self.assertEqual(plain_spy.count(), 0)
        QTest.mouseClick(plain, Qt.MouseButton.LeftButton,
                         pos=plain.rect().center())
        _pump(20)
        self.assertEqual([(int(v[0]), bool(v[1]))
                          for v in _spy_values(plain_spy)], [(15, False)])

    def test_level_number_color_green_after_base_and_gold_after_hard(self):
        from xorclone import theme

        save = SaveData(self._case_dir / "number_color.json")
        card = LevelCard(Level(1, "Color", MICRO_ROWS))
        card.hard_level = Level(1, "Hard Color", MICRO_ROWS)
        card.refresh(save)
        self.assertEqual(card._number_color().name(), theme.CYAN)

        save.record_completion(1, 10)
        card.refresh(save)
        self.assertTrue(card.completed)
        self.assertFalse(card.hard_completed)
        self.assertEqual(card._number_color().name(), theme.GREEN)

        save.completed = {
            n: {"moves": 1, "score": 1} for n in range(1, LEVEL_COUNT + 1)
        }
        save.record_hard_completion(1, 20)
        card.refresh(save)
        self.assertTrue(card.completed)
        self.assertTrue(card.hard_completed)
        self.assertEqual(card._number_color().name(), theme.AMBER)

    def test_hard_variant_flow_unlock_play_and_gold_check(self):
        hard = {1: Level(1, "Hard Micro", MICRO_ROWS)}
        win = self.make_window(_micro_levels(), hard_levels=hard)
        win._show_levels()
        _pump(60)
        card = win.levels_page.cards[0]
        self.assertTrue(card.hard_exists)
        self.assertFalse(card.hard_unlocked)
        self.assertFalse(card.hard_visible)
        # There is no hard cell before all 15 base levels are completed.
        win.levels_page._on_card(1, True)
        _pump(40)
        self.assertIs(win.stack.currentWidget(), win.levels_page)

        # All 15 base levels completed -> hard variant cell appears/unlocks.
        self.save.completed = {
            n: {"moves": 1, "score": 1}
            for n in range(1, LEVEL_COUNT + 1)
        }
        win.levels_page.refresh()
        _pump(40)
        self.assertTrue(card.hard_visible)
        self.assertTrue(card.hard_unlocked)
        hard_rect, _base_rect = card._badge_rects()
        QTest.mouseClick(card, Qt.MouseButton.LeftButton,
                         pos=hard_rect.center().toPoint())
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.game)
        g = win.game
        self.assertTrue(g.hard)
        self.assertEqual(g.level.title, "Hard Micro")
        self.assertIn("Усложнённый", g.lbl_sub.text())
        self.assertIn("Не пройден", g.lbl_sub.text())

        # Solving the hard variant records only hard progress.
        before_base = dict(self.save.completed)
        _key(g, Qt.Key.Key_Right)
        _key(g, Qt.Key.Key_Right)
        _pump(850)
        self.assertEqual(g.state.status, "won")
        self.assertTrue(self.save.is_hard_completed(1))
        self.assertEqual(self.save.best_hard_moves(1), 2)
        self.assertEqual(self.save.completed, before_base)
        self.assertIn("Усложнённый уровень пройден", g.overlay.title.text())
        self.assertNotIn("DECEITFUL", g.overlay.body.text())

        win._show_levels()
        _pump(60)
        card = win.levels_page.cards[0]
        self.assertTrue(card.hard_completed)
        self.assertEqual(card.hard_best_moves, 2)
        # Original variant is still selectable again.
        QTest.mouseClick(card, Qt.MouseButton.LeftButton,
                         pos=card.rect().center())
        _pump(80)
        self.assertIs(win.stack.currentWidget(), win.game)
        self.assertFalse(win.game.hard)
        self.assertEqual(win.game.level.number, 1)


if __name__ == "__main__":
    unittest.main()
