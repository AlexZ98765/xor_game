"""Tests for level start/final message macros and rendering."""

from __future__ import annotations

import base64
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from xorclone.level_messages import (
    icon_data_uri,
    parse_message,
    render_message_html,
    resolve_macro_name,
)


class TestLevelMessages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["xor-message-tests"])

    def test_macros_resolve_by_editor_names_and_aliases(self):
        names = {
            "Рыба": "s",
            "рыба": "s",
            "  Курица  ": "c",
            "Бомба": "b",
            "Динамит": "p",
            "Баллон": "h",
            "Реактив": "q",
            "Петарда": "e",
            "Фейерверк": "F",
            "Кукла": "d",
            "Кристалл": "K",
            "Обсидиан": "O",
            "X-поле": "f",
            "Стеклянный забор": "l",
            "Каменный истукан": "i",
            "Солнышко": "*",
            "Солнышко (снимает всю тьму)": "*",
            "H-поле": "g",
            "H-поле (голубое)": "g",
            "V-поле": "w",
            "Сюрприз": "X",
            "Телепорт": "T",
            "Новый телепорт": "P",
            "Квестор": "A",
            "Магус": "B",
        }
        for name, expected in names.items():
            with self.subTest(name=name):
                self.assertEqual(resolve_macro_name(name), expected)
        self.assertIsNone(resolve_macro_name("Неизвестный объект"))
        self.assertIsNone(resolve_macro_name(""))

    def test_parse_message_splits_text_and_macros(self):
        tokens = parse_message("Привет, [Рыба]! Как [Кристалл] дела?\r\n[Нет]")
        self.assertEqual(tokens, [
            ("text", "Привет, "),
            ("icon", "s"),
            ("text", "! Как "),
            ("icon", "K"),
            ("text", " дела?\n[Нет]"),
        ])
        self.assertEqual(parse_message(""), [])
        self.assertEqual(parse_message(None), [])

    def test_render_keeps_macros_inline_and_only_breaks_on_newlines(self):
        html = render_message_html("Привет, [Рыба]!\n[Кристалл] Конец",
                                   icon_px=40)
        self.assertEqual(html.count("<img"), 2)
        self.assertIn('width="40" height="40"', html)
        self.assertRegex(
            html,
            r"^Привет, <img [^>]+>!<br><img [^>]+> Конец$",
        )
        # Unknown macros and HTML special chars stay literal/safe.
        escaped = render_message_html("<тег> & [Нет] [Рыба]")
        self.assertIn("&lt;тег&gt; &amp; [Нет]", escaped)
        self.assertEqual(escaped.count("<img"), 1)
        self.assertNotIn("<br>", escaped)
        # Manual newlines are kept; macros alone never add line breaks.
        start = render_message_html("[Рыба]Текст")
        self.assertTrue(start.startswith("<img "))
        self.assertTrue(start.endswith(">Текст"))
        self.assertNotIn("<br>", start)
        end = render_message_html("Текст[Рыба]")
        self.assertTrue(end.startswith("Текст<img "))
        self.assertTrue(end.endswith(">"))
        self.assertNotIn("<br>", end)
        self.assertEqual(render_message_html("[Рыба]\nТекст").count("<br>"), 1)

    def test_icon_data_uri_contains_png(self):
        uri = icon_data_uri("s", 48)
        self.assertTrue(uri.startswith("data:image/png;base64,"))
        raw = base64.b64decode(uri.split(",", 1)[1])
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        # Every tile, including the floor, can be rendered as a macro.
        for ch in ("s", "K", "O", "F", "f", "."):
            with self.subTest(ch=ch):
                self.assertTrue(icon_data_uri(ch, 32).startswith("data:image/"))


if __name__ == "__main__":
    unittest.main()
