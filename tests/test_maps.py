"""Tests for XOR.png map extraction and level metadata."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from PIL import Image

from xorclone import config, hard_level_data, level_data, maps
from xorclone.levelkit import template_level
from xorclone.maps import (
    DEFAULT_IMAGE,
    LEVEL_COUNT,
    LEVEL_TITLES,
    Level,
    LevelSettings,
    MapImageError,
    embedded_levels,
    extract_levels,
    hard_levels,
    is_unlocked,
    load_levels,
    new_objects_visible,
)
from xorclone.storage import SaveData

EXPECTED_MASKS = [47, 91, 99, 58, 52, 45, 45, 50, 56, 51, 73, 78, 43, 54, 2]
EXPECTED_TELEPORT_LEVELS = {10, 11, 12, 14, 15}


@unittest.skipUnless(DEFAULT_IMAGE.is_file(), "XOR.png map sheet is not present")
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
                self.assertEqual(c["B"], 1, "exactly one Magus shield")
                self.assertEqual(c["A"], 1, "exactly one Questor shield")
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
        self.assertEqual(lv.counts(), {"a": 1024})

    def test_extraction_is_deterministic(self):
        again = extract_levels()
        self.assertEqual([lv.rows for lv in again], [lv.rows for lv in self.levels])


class TestEmbeddedLevels(unittest.TestCase):
    """The default (packaged) path uses the dictionary, not XOR.png."""

    @classmethod
    def setUpClass(cls):
        cls.embedded = embedded_levels()
        cls.parsed = extract_levels(DEFAULT_IMAGE) if DEFAULT_IMAGE.is_file() else None

    def test_embedded_dictionary_shape(self):
        self.assertEqual(len(self.embedded), LEVEL_COUNT)
        self.assertEqual([lv.number for lv in self.embedded],
                         list(range(1, LEVEL_COUNT + 1)))
        self.assertEqual([lv.title for lv in self.embedded], LEVEL_TITLES)
        for lv in self.embedded:
            self.assertIsInstance(lv, Level)
            self.assertIsInstance(lv.rows, tuple)
            self.assertEqual(len(lv.rows), 32)
            self.assertTrue(all(len(row) == 32 for row in lv.rows))

    def test_embedded_dictionary_matches_parsed_sheet(self):
        if self.parsed is None:
            self.skipTest("XOR.png map sheet is not present")
        self.assertEqual([lv.rows for lv in self.embedded], [lv.rows for lv in self.parsed])

    def test_dictionary_layout(self):
        maps_list = level_data.LEVEL_PACK["maps"]
        self.assertEqual(len(maps_list), LEVEL_COUNT)
        for i, entry in enumerate(maps_list, start=1):
            rows = entry["rows"]
            self.assertEqual(len(rows), 32, f"map {i}")
            self.assertTrue(all(len(r) == 32 for r in rows), f"map {i}")

    def test_level_data_uses_saved_json_pack_shape(self):
        pack = level_data.LEVEL_PACK
        self.assertEqual(pack["format"], "xorclone-map-pack")
        self.assertEqual(pack["version"], 1)
        self.assertIsInstance(pack["title"], str)
        self.assertIsInstance(pack["maps"], list)
        self.assertEqual(len(pack["maps"]), LEVEL_COUNT)
        self.assertEqual([entry["title"] for entry in pack["maps"]], LEVEL_TITLES)
        # The embedded literal is exactly parseable saved JSON.
        self.assertEqual(json.loads(level_data.LEVEL_PACK_JSON), pack)

    def test_level_data_parses_as_a_saved_json_map_pack(self):
        from xorclone.levelkit import levels_from_json

        loaded = levels_from_json(level_data.LEVEL_PACK_JSON)
        self.assertEqual([lv.title for lv in loaded], LEVEL_TITLES)
        self.assertEqual([lv.rows for lv in loaded], [lv.rows for lv in self.embedded])
        self.assertEqual([lv.settings for lv in loaded],
                         [lv.settings for lv in self.embedded])

    def test_embedded_loader_reads_titles_settings_and_custom_count(self):
        pack = json.loads(json.dumps(level_data.LEVEL_PACK))
        pack["title"] = "My saved pack"
        pack["maps"] = pack["maps"][:2]
        pack["maps"][0]["title"] = "Custom One"
        pack["maps"][0]["settings"] = {
            "dense_fog": [[5, 5]],
            "message": [{"obj_coords": [13, 15], "message_text": "Hi"}],
            "start_message": "Перед стартом [Рыба]",
            "final_message": "Финал [Кристалл]",
        }
        with mock.patch.object(level_data, "LEVEL_PACK", pack):
            loaded = embedded_levels()
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0].title, "Custom One")
        self.assertEqual(loaded[0].settings.dense_fog, ((5, 5),))
        self.assertEqual(loaded[0].settings.messages, ((13, 15, "Hi"),))
        self.assertEqual(loaded[0].settings.start_message,
                         "Перед стартом [s]")
        self.assertEqual(loaded[0].settings.final_message,
                         "Финал [K]")
        self.assertTrue(loaded[1].settings.is_empty)

    def test_dictionary_is_in_sync_with_source_image(self):
        if not DEFAULT_IMAGE.is_file():
            self.skipTest("XOR.png map sheet is not present")
        digest = hashlib.sha256(DEFAULT_IMAGE.read_bytes()).hexdigest()
        self.assertEqual(level_data.SOURCE_SHA256, digest,
                         "XOR.png changed: run tools/export_levels.py")

    def test_load_levels_without_path_works_without_image_file(self):
        missing = Path("definitely-no-such-dir") / "XOR.png"
        with mock.patch.object(maps, "DEFAULT_IMAGE", missing):
            levels = load_levels()
        self.assertEqual([lv.rows for lv in levels], [lv.rows for lv in self.embedded])

    @unittest.skipUnless(DEFAULT_IMAGE.is_file(), "XOR.png map sheet is not present")
    def test_load_levels_with_path_parses_sheet(self):
        levels = load_levels(DEFAULT_IMAGE)
        self.assertEqual([lv.rows for lv in levels], [lv.rows for lv in self.parsed])

    def test_load_levels_with_bad_path_raises(self):
        with self.assertRaises(MapImageError):
            load_levels("no-such-file-XOR.png")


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


class TestLevelAvailabilityAndHardData(unittest.TestCase):
    def test_sequential_base_unlocking(self):
        # Development flag SHOW_ALL_LEVELS may be enabled in config.py; the
        # sequential progression rules are tested with it explicitly off.
        with mock.patch.object(config, "SHOW_ALL_LEVELS", False):
            # Fresh save: only the first level is open.
            self.assertTrue(is_unlocked(1, ()))
            for n in range(2, LEVEL_COUNT + 1):
                self.assertFalse(is_unlocked(n, ()))
            done = set()
            for n in range(1, LEVEL_COUNT + 1):
                self.assertTrue(is_unlocked(n, done))
                if n < LEVEL_COUNT:
                    self.assertFalse(is_unlocked(n + 1, done))
                done.add(n)
            for n in range(1, LEVEL_COUNT + 1):
                self.assertTrue(is_unlocked(n, done))
            self.assertFalse(is_unlocked(0, ()))
            self.assertFalse(is_unlocked(LEVEL_COUNT + 1, done))
        with mock.patch.object(config, "SHOW_ALL_LEVELS", True):
            for n in range(1, LEVEL_COUNT + 1):
                self.assertTrue(is_unlocked(n, ()))
            self.assertFalse(is_unlocked(0, ()))
            self.assertFalse(is_unlocked(LEVEL_COUNT + 1, ()))

    def test_hard_levels_template_has_builtin_variants(self):
        loaded = hard_levels()
        self.assertTrue(loaded)
        from xorclone.levelkit import validate_level

        for number, lv in loaded.items():
            self.assertEqual(lv.number, number)
            self.assertEqual(len(lv.rows), 32)
            self.assertTrue(all(len(row) == 32 for row in lv.rows))
            validation = validate_level(lv, check_gravity=True)
            self.assertTrue(validation.ok, (number, validation.errors))

    def test_hard_levels_loader_reads_non_null_entries(self):
        rows = list(template_level("Hard sample").rows)
        entry = {"title": "Hard Sample", "version": 2, "rows": rows,
                 "settings": {"dense_fog": [[5, 5]]}}
        payload = {"format": "xorclone-map-pack", "version": 1,
                   "title": "Hard", "maps": [None, entry, None]}
        with mock.patch.object(hard_level_data, "HARD_LEVELS_JSON",
                               json.dumps(payload, ensure_ascii=False)):
            loaded = hard_levels()
        self.assertEqual(list(loaded), [2])
        lv = loaded[2]
        self.assertEqual((lv.number, lv.title), (2, "Hard Sample"))
        self.assertEqual(lv.version, 2)
        self.assertEqual(lv.rows, tuple(rows))
        self.assertEqual(lv.settings.dense_fog, ((5, 5),))

    def test_builtin_and_hard_data_store_version_one(self):
        for entry in level_data.LEVEL_PACK["maps"]:
            self.assertEqual(entry["version"], 1)
        hard_pack = json.loads(hard_level_data.HARD_LEVELS_JSON)
        for entry in hard_pack["maps"]:
            if isinstance(entry, dict):
                self.assertEqual(entry["version"], 1)
        self.assertTrue(all(lv.version == 1 for lv in embedded_levels()))
        self.assertTrue(all(lv.version == 1 for lv in hard_levels().values()))

    def test_new_objects_visibility_toggle_and_progress(self):
        class Dummy:
            def __init__(self, done):
                self.all_base_completed = done

        with mock.patch.object(config, "SHOW_NEW_OBJECTS", False):
            self.assertFalse(new_objects_visible(None))
            self.assertFalse(new_objects_visible(Dummy(False)))
            self.assertTrue(new_objects_visible(Dummy(True)))
        with mock.patch.object(config, "SHOW_NEW_OBJECTS", True):
            self.assertTrue(new_objects_visible(Dummy(False)))

    def test_constants(self):
        self.assertEqual(maps.GRID, 32)
        self.assertEqual(maps.TILE, 24)
        self.assertEqual(len(maps.TILE_HASHES), 17)
        self.assertEqual(len(set(maps.TILE_HASHES.values())), 17)


if __name__ == "__main__":
    unittest.main()
