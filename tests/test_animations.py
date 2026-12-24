"""Tests for the animation registry and the ``always_on`` policy."""

from __future__ import annotations

import unittest
from unittest import mock

from xorclone import animations


class TestAnimationRegistry(unittest.TestCase):
    EXPECTED = {
        "menu_backdrop",
        "board_tiles",
        "board_shield",
        "board_slide",
        "board_camera",
        "board_explosion",
        "board_effects",
        "win_overlay_delay",
    }

    def test_every_animation_has_metadata_and_always_on_flag(self):
        self.assertEqual(set(animations.ANIMATIONS), self.EXPECTED)
        for name, spec in animations.ANIMATIONS.items():
            with self.subTest(name=name):
                self.assertTrue(spec.get("title"))
                self.assertTrue(spec.get("description"))
                self.assertIsInstance(spec.get("always_on"), bool)
                self.assertTrue(animations.enabled(name, True))
                self.assertEqual(animations.enabled(name, False),
                                 spec["always_on"])

    def test_always_on_flag_controls_the_disable_setting(self):
        for name in animations.ANIMATIONS:
            with self.subTest(name=name):
                with mock.patch.dict(animations.ANIMATIONS[name],
                                     {"always_on": True}):
                    self.assertTrue(animations.enabled(name, False))
                with mock.patch.dict(animations.ANIMATIONS[name],
                                     {"always_on": False}):
                    self.assertFalse(animations.enabled(name, False))
                # With animations enabled the always_on value is irrelevant.
                self.assertTrue(animations.enabled(name, True))
                # The live registry follows its own flag when disabled.
                self.assertEqual(animations.enabled(name, False),
                                 animations.ANIMATIONS[name]["always_on"])

    def test_unknown_animation_raises(self):
        with self.assertRaises(KeyError):
            animations.enabled("no_such_animation", True)


if __name__ == "__main__":
    unittest.main()
