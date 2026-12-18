"""Tests for XOR.png map extraction and level metadata."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from pathlib import Path

from PIL import Image

from xorclone import maps
from xorclone.maps import (
    DEFAULT_IMAGE,
    FINAL_WORD,
    LEVEL_COUNT,
    LEVEL_LETTERS,
    LEVEL_TITLES,
    UNLOCK_RULES,
    Level,
    MapImageError,
    extract_levels,
    is_unlocked,
)

EXPECTED_MASKS = [47, 91, 99, 58, 52, 45, 45, 50, 56, 51, 73, 78, 43, 54, 2]
EXPECTED_TELEPORT_LEVELS = {10, 11, 12, 14, 15}


class TestExtractLevels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.levels = extract_levels(DEFAULT_IMAGE)

    def test_default_sheet_exists(self):
        self.assertTrue(DEFAULT_IMAGE.is_file(), f"missing map sheet {DEFAULT_IMAGE}")

    def test_fifteen_levels_of_32_by_32(self):
        self.assertEqual(len(self.levels), LEVEL_COUNT)
        self.assertEqual([lv.number for lv in self.levels], list(range(1, 16)))
        for lv in self.levels:
            self.assertEqual(len(lv.rows), 32)
            for row in lv.rows:
                self.assertEqual(len(row), 32)
                self.assertNotIn("?", row)
            self.assertIsInstance(lv.rows, tuple)

    def test_titles_match_levels(self):
        self.assertEqual([lv.title for lv in self.levels], LEVEL_TITLES)
        self.assertEqual(len(set(LEVEL_TITLES)), 15)
        self.assertEqual(self.levels[0].title, "Dots and Waves")
        self.assertEqual(self.levels[14].title, "The Decoder")

    def test_every_level_has_required_objects(self):
        for lv in self.levels:
            with self.subTest(level=lv.number):
                c = Counter("".join(lv.rows))
                self.assertEqual(c["A"], 1, "exactly one Magus shield")
                self.assertEqual(c["B"], 1, "exactly one Questor shield")
                self.assertEqual(c["t"], 4, "four map pieces")
                self.assertGreaterEqual(c["G"], 1, "at least one exit")
                # only known legend characters are used
                self.assertTrue(set(c) <= set("#!.mscgwbpdxtGTAB"))
                self.assertGreater(c["m"], 0, "masks")

    def test_mask_counts(self):
        self.assertEqual([lv.counts().get("m", 0) for lv in self.levels], EXPECTED_MASKS)

    def test_teleport_layout(self):
        with_tp = {lv.number for lv in self.levels if lv.counts().get("T", 0) > 0}
        self.assertEqual(with_tp, EXPECTED_TELEPORT_LEVELS)
        for lv in self.levels:
            self.assertEqual(lv.counts().get("T", 0), 2 if lv.number in EXPECTED_TELEPORT_LEVELS else 0)

    def test_first_level_matches_known_layout(self):
        lv = self.levels[0]
        self.assertEqual(lv.counts().get("b", 0), 0)
        self.assertEqual(lv.counts().get("s", 0), 0)
        # borders of every map are solid walls
        for lv in self.levels:
            self.assertTrue(set(lv.rows[0]) <= {"#", "!"})
            self.assertTrue(set(lv.rows[-1]) <= {"#", "!"})
            self.assertTrue(all(row[0] in "#!" and row[-1] in "#!" for row in lv.rows))

    def test_level_text_and_counts_helpers(self):
        rows = ("a" * 32,) * 32
        lv = Level(number=1, title="T", rows=rows)
        self.assertEqual(lv.text.count("\n"), 31)
        self.assertEqual(lv.letter, LEVEL_LETTERS[0])
        self.assertEqual(lv.counts(), {"a": 1024})

    def test_extraction_is_deterministic(self):
        again = extract_levels()
        self.assertEqual([lv.rows for lv in again], [lv.rows for lv in self.levels])


class TestMapErrors(unittest.TestCase):
    def test_missing_file(self):
        with self.assertRaises(MapImageError):
            extract_levels("no-such-file-XOR.png")

    def test_too_small_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "small.png"
            Image.new("RGB", (100, 100), (0, 0, 0)).save(path)
            with self.assertRaises(MapImageError):
                extract_levels(path)

    def test_unrecognised_tiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blank.png"
            # pure black is the floor tile, so use an unrelated colour
            Image.new("RGB", (4500, 2468), (12, 34, 56)).save(path)
            with self.assertRaises(MapImageError) as ctx:
                extract_levels(path)
            self.assertIn("Unrecognised tile", str(ctx.exception))


class TestLettersAndUnlockRules(unittest.TestCase):
    def test_letters_anagram_to_secret_word(self):
        self.assertEqual(len(LEVEL_LETTERS), 15)
        revealed = [ch for ch in LEVEL_LETTERS if ch != "·"]
        self.assertEqual(len(revealed), 9)
        self.assertEqual(sorted(revealed), sorted(FINAL_WORD))
        self.assertEqual(FINAL_WORD, "DECEITFUL")

    def test_levels_one_to_ten_are_always_open(self):
        for n in range(1, 11):
            self.assertTrue(is_unlocked(n, ()))
            self.assertNotIn(n, UNLOCK_RULES)

    def test_gated_levels(self):
        self.assertEqual(UNLOCK_RULES, {11: 10, 13: 12, 15: 14})
        self.assertFalse(is_unlocked(11, range(1, 10)))
        self.assertTrue(is_unlocked(11, (10,)))
        self.assertFalse(is_unlocked(13, (10, 11)))
        self.assertTrue(is_unlocked(13, (12,)))
        self.assertFalse(is_unlocked(15, (12, 13)))
        self.assertTrue(is_unlocked(15, (14,)))

    def test_unlock_accepts_any_iterable(self):
        self.assertTrue(is_unlocked(11, iter([10])))
        self.assertFalse(is_unlocked(11, iter([])))

    def test_constants(self):
        self.assertEqual(maps.GRID, 32)
        self.assertEqual(maps.TILE, 24)
        self.assertEqual(len(maps.TILE_HASHES), 17)
        self.assertEqual(len(set(maps.TILE_HASHES.values())), 17)


if __name__ == "__main__":
    unittest.main()
