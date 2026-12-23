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

    def test_always_on_true_is_not_disabled_by_setting(self):
        with mock.patch.dict(animations.ANIMATIONS["win_overlay_delay"],
                             {"always_on": True}):
            self.assertTrue(animations.enabled("win_overlay_delay", False))
        # Outside the patch the registry keeps its own value again.
        self.assertFalse(animations.enabled("win_overlay_delay", False))

    def test_unknown_animation_raises(self):
        with self.assertRaises(KeyError):
            animations.enabled("no_such_animation", True)


if __name__ == "__main__":
    unittest.main()
