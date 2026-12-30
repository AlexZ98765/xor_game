"""Tests for the central tuning module (xorclone.config)."""

from __future__ import annotations

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.helpers import room  # noqa: E402
from xorclone import animations, audio, config  # noqa: E402
from xorclone.board import BoardView  # noqa: E402
from xorclone.engine import GameState  # noqa: E402
from xorclone.theme import apply_theme  # noqa: E402


class TestConfig(unittest.TestCase):
    app: QApplication

    @classmethod
    def setUpClass(cls):
        app = QApplication.instance()
        if app is None:
            app = QApplication(["xor-config-tests"])
            apply_theme(app)
        cls.app = app

    def test_config_exposes_tunable_categories(self):
        for name in (
            "MAX_MOVES", "MOVE_MODE", "HOLD_DELAY_MS", "HOLD_REPEAT_MS",
            "SLIDE_PER_CELL", "SLIDE_MIN_DUR",
            "FOG_REVEAL_RADIUS", "FOG_DEFAULT_RADIUS",
            "ZOOM_LEVELS", "ZOOM_MARGIN", "ZOOM_EDGE_DISTANCE",
            "ZOOM_PAN_PER_CELL", "ZOOM_PAN_MAX",
            "SOUND_VOLUMES", "SOUND_MASTER_VOLUME",
            "ANIMATION_ALWAYS_ON",
            "POPUP_DURATION_SEC", "POPUP_FADE_SEC", "POPUP_BIG_NUMBER_PX",
            "MASK_COUNTER_ANIM_SEC",
            "SHOW_NEW_OBJECTS", "SHOW_ALL_LEVELS",
        ):
            self.assertTrue(hasattr(config, name), name)
        self.assertEqual(set(config.ANIMATION_ALWAYS_ON), set(animations.ANIMATIONS))
        self.assertEqual(set(config.SOUND_VOLUMES), set(audio.GENERATORS))
        self.assertGreater(config.FOG_REVEAL_RADIUS, 0)
        self.assertGreaterEqual(config.ZOOM_MARGIN, 0)
        self.assertEqual(set(config.ZOOM_LEVELS), {8, 16})
        self.assertIn(config.ZOOM_CELLS, config.ZOOM_LEVELS)

    def test_dev_entry_forces_development_flags(self):
        import importlib.util
        from pathlib import Path

        from xorclone import maps

        old_new = config.SHOW_NEW_OBJECTS
        old_all = config.SHOW_ALL_LEVELS
        path = Path(__file__).resolve().parent.parent / "main_dev.py"
        spec = importlib.util.spec_from_file_location("_xor_main_dev_test", path)
        module = importlib.util.module_from_spec(spec)
        try:
            config.SHOW_NEW_OBJECTS = False
            config.SHOW_ALL_LEVELS = False
            spec.loader.exec_module(module)
            self.assertTrue(config.SHOW_NEW_OBJECTS)
            self.assertTrue(config.SHOW_ALL_LEVELS)
            self.assertTrue(maps.new_objects_visible())
            self.assertTrue(maps.show_all_levels())
            self.assertTrue(callable(module.main))
        finally:
            config.SHOW_NEW_OBJECTS = old_new
            config.SHOW_ALL_LEVELS = old_all

    def test_modules_use_config_defaults(self):
        self.assertEqual(audio.SR, config.SOUND_SAMPLE_RATE)
        self.assertIs(audio.VOLUMES, config.SOUND_VOLUMES)
        self.assertAlmostEqual(audio._default_volume("win"),
                               config.SOUND_VOLUMES["win"] * config.SOUND_MASTER_VOLUME)
        self.assertEqual(GameState.MAX_MOVES, config.MAX_MOVES)
        self.assertEqual(BoardView.ZOOM_LEVELS, tuple(config.ZOOM_LEVELS))
        self.assertEqual(BoardView.ZOOM_CELLS, config.ZOOM_CELLS)
        self.assertEqual(BoardView.ZOOM_MARGIN, config.ZOOM_MARGIN)
        self.assertEqual(BoardView.ZOOM_EDGE_DISTANCE, config.ZOOM_EDGE_DISTANCE)
        for name, spec in animations.ANIMATIONS.items():
            self.assertEqual(spec["always_on"], config.ANIMATION_ALWAYS_ON[name], name)

    def test_fog_reveal_radius_is_read_from_config(self):
        rows = room((1, 1, 30, 30), {(15, 15): "A", (28, 28): "B", (29, 29): "G"})
        board = BoardView()
        board.resize(520, 520)
        self.addCleanup(board.close)
        self.addCleanup(board.deleteLater)

        def revealed_count(radius: int) -> int:
            board.set_state(GameState(rows), reset=True)
            board._fog.reset()
            with mock.patch.object(config, "FOG_REVEAL_RADIUS", radius):
                board._reveal_fog_around_players()
            return sum(board.fog_bytes())

        small = revealed_count(1)
        large = revealed_count(3)
        self.assertGreater(large, small)
        self.assertEqual(small, 18)   # 3x3 around each of the two shields
        self.assertEqual(large, 98)   # 7x7 around each of the two shields


if __name__ == "__main__":
    unittest.main()
