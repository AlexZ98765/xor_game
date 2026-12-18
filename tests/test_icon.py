"""Tests for the application icon and the generated Windows .ico file."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from xorclone.icon import ICON_SIZES, SIZE, make_app_icon, render_icon  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ICO_PATH = ROOT / "add" / "xor.ico"
PNG_PATH = ROOT / "add" / "xor.png"


class TestIcoFile(unittest.TestCase):
    def test_ico_exists_and_has_all_sizes(self):
        self.assertTrue(ICO_PATH.is_file(), f"missing icon {ICO_PATH}; run tools/make_icon.py")
        with Image.open(ICO_PATH) as im:
            self.assertEqual(im.format, "ICO")
            sizes = set(im.info.get("sizes", []))
        self.assertEqual(sizes, {(s, s) for s in ICON_SIZES})
        self.assertIn((256, 256), sizes)
        self.assertIn((16, 16), sizes)

    def test_ico_frames_are_rgba_and_not_blank(self):
        with Image.open(ICO_PATH) as im:
            for size in ICON_SIZES:
                with self.subTest(size=size):
                    im.size = (size, size)
                    im.load()
                    frame = im.convert("RGBA")
                    self.assertEqual(frame.size, (size, size))
                    alphas = frame.getchannel("A").tobytes()
                    self.assertGreater(max(alphas), 200)
                    self.assertEqual(min(alphas), 0, "corners should stay transparent")
                    self.assertGreater(len(set(alphas)), 8)

    def test_png_preview_exists(self):
        self.assertTrue(PNG_PATH.is_file(), "run tools/make_icon.py")
        with Image.open(PNG_PATH) as im:
            self.assertEqual(im.size, (SIZE, SIZE))
            self.assertEqual(im.mode, "RGBA")


class TestRuntimeIcon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app = QApplication.instance()
        if app is None:
            app = QApplication(["xor-icon-tests"])
        cls.app = app

    def test_render_icon_returns_non_empty_image(self):
        for size in (16, 64, 256):
            with self.subTest(size=size):
                img = render_icon(size)
                self.assertFalse(img.isNull())
                self.assertEqual((img.width(), img.height()), (size, size))
                self.assertTrue(img.hasAlphaChannel())
                # opaque pixels exist in the middle, corners stay transparent
                center = img.pixelColor(size // 2, size // 2)
                corner = img.pixelColor(0, 0)
                self.assertGreater(center.alpha(), 200)
                self.assertEqual(corner.alpha(), 0)

    def test_make_app_icon_has_multiple_sizes(self):
        icon = make_app_icon()
        self.assertIsInstance(icon, QIcon)
        self.assertFalse(icon.isNull())
        sizes = {s.width() for s in icon.availableSizes()}
        self.assertEqual(sizes, set(ICON_SIZES))
        self.assertFalse(icon.pixmap(64, 64).isNull())


if __name__ == "__main__":
    unittest.main()
