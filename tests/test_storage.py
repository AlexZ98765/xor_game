"""Tests for JSON progress storage."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from xorclone.storage import SaveData, default_data_dir, default_save_path


class SaveDataTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "nested" / "save.json"

    def tearDown(self):
        self._tmp.cleanup()

    def make(self) -> SaveData:
        return SaveData(self.path)


class TestDefaults(SaveDataTestCase):
    def test_fresh_save(self):
        s = self.make()
        self.assertEqual(s.completed, {})
        self.assertEqual(s.settings, {"sound": True, "volumes": {}, "animations": True})
        self.assertFalse(s.load_error)
        self.assertEqual(s.completed_count, 0)
        self.assertFalse(self.path.exists())
        self.assertFalse(s.is_completed(1))
        self.assertIsNone(s.best_moves(1))
        self.assertEqual(s.start_level(), 1)
        for n in range(1, 11):
            self.assertTrue(s.is_unlocked(n))
        for n in (11, 13, 15):
            self.assertFalse(s.is_unlocked(n))

    def test_env_override_for_data_dir(self):
        with mock.patch.dict(os.environ, {"XORCLONE_DATA_DIR": str(self.dir / "portable")}):
            self.assertEqual(default_data_dir(), self.dir / "portable")
            self.assertEqual(default_save_path(), self.dir / "portable" / "save.json")


class TestRecordCompletion(SaveDataTestCase):
    def test_record_saves_and_reloads(self):
        s = self.make()
        self.assertTrue(s.record_completion(1, 730))
        self.assertTrue(self.path.is_file())
        self.assertEqual(s.completed_count, 1)
        self.assertEqual(s.best_moves(1), 730)
        self.assertEqual(s.completed[1], {"moves": 730, "score": 730})

        again = self.make()
        self.assertEqual(again.completed, {1: {"moves": 730, "score": 730}})
        self.assertEqual(again.start_level(), 2)

    def test_only_new_best_is_recorded(self):
        s = self.make()
        self.assertTrue(s.record_completion(2, 900))
        self.assertFalse(s.record_completion(2, 950))  # slower: ignored
        self.assertEqual(s.best_moves(2), 900)
        self.assertFalse(s.record_completion(2, 900))  # equal: ignored
        self.assertTrue(s.record_completion(2, 850))   # faster: recorded
        self.assertEqual(s.best_moves(2), 850)
        self.assertEqual(self.make().best_moves(2), 850)

    def test_moves_are_clamped_to_at_least_one(self):
        s = self.make()
        s.record_completion(3, 0)
        self.assertEqual(s.best_moves(3), 1)

    def test_start_level_picks_first_unfinished_open_level(self):
        s = self.make()
        for n in (1, 2, 4):
            s.record_completion(n, 500 + n)
        self.assertEqual(s.start_level(), 3)
        s.record_completion(3, 600)
        self.assertEqual(s.start_level(), 5)

    def test_all_completed_falls_back_to_first_unlocked_level(self):
        s = self.make()
        for n in range(1, 16):
            s.record_completion(n, 500 + n)
        self.assertEqual(s.completed_count, 15)
        self.assertEqual(s.start_level(), 1)
        self.assertIsNone(s.next_level(15))

    def test_unlock_rules_from_progress(self):
        s = self.make()
        for n in range(1, 10):
            s.record_completion(n, 100 + n)
        self.assertFalse(s.is_unlocked(11))
        s.record_completion(10, 400)
        self.assertTrue(s.is_unlocked(11))
        self.assertEqual(s.next_level(10), 11)
        self.assertEqual(s.start_level(), 11)
        self.assertFalse(s.is_unlocked(13))
        self.assertFalse(s.is_unlocked(15))

        s.record_completion(11, 500)
        self.assertEqual(s.start_level(), 12)
        self.assertFalse(s.is_unlocked(13))
        s.record_completion(12, 520)
        self.assertTrue(s.is_unlocked(13))
        self.assertEqual(s.next_level(12), 13)
        self.assertFalse(s.is_unlocked(15))
        s.record_completion(13, 540)
        s.record_completion(14, 560)
        self.assertTrue(s.is_unlocked(15))
        self.assertEqual(s.next_level(14), 15)
        self.assertEqual(s.start_level(), 15)

    def test_next_level_gated(self):
        s = self.make()
        for n in range(1, 10):
            s.record_completion(n, 100 + n)
        self.assertIsNone(s.next_level(10))
        self.assertEqual(s.next_level(1), 2)
        s.record_completion(10, 400)
        self.assertEqual(s.next_level(10), 11)


class TestSettingsAndReset(SaveDataTestCase):
    def test_sound_setting_persists(self):
        s = self.make()
        s.set_sound(False)
        self.assertFalse(s.settings["sound"])
        self.assertFalse(self.make().settings["sound"])
        s.set_sound(False)  # no change, still consistent
        self.assertFalse(self.make().settings["sound"])
        s.set_sound(True)
        self.assertTrue(self.make().settings["sound"])

    def test_animations_setting_persists(self):
        s = self.make()
        self.assertTrue(s.animations_enabled())
        s.set_animations(False)
        self.assertFalse(s.settings["animations"])
        self.assertFalse(s.animations_enabled())
        self.assertFalse(self.make().animations_enabled())
        s.set_animations(False)  # no change, still consistent
        self.assertFalse(self.make().animations_enabled())
        s.set_animations(True)
        self.assertTrue(self.make().animations_enabled())

    def test_reset_progress_keeps_settings(self):
        s = self.make()
        s.record_completion(1, 300)
        s.set_sound(False)
        s.set_animations(False)
        s.reset_progress()
        self.assertEqual(s.completed, {})
        self.assertFalse(s.settings["sound"])
        self.assertFalse(s.settings["animations"])
        reloaded = self.make()
        self.assertEqual(reloaded.completed, {})
        self.assertFalse(reloaded.settings["sound"])
        self.assertFalse(reloaded.settings["animations"])


class TestCorruptSaves(SaveDataTestCase):
    def test_corrupt_json_falls_back_to_defaults(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{not json at all", encoding="utf-8")
        s = self.make()
        self.assertTrue(s.load_error)
        self.assertEqual(s.completed, {})
        self.assertEqual(s.settings, {"sound": True, "volumes": {}, "animations": True})
        self.assertEqual(s.start_level(), 1)
        # the next real write repairs the file
        s.record_completion(1, 400)
        fixed = self.make()
        self.assertFalse(fixed.load_error)
        self.assertEqual(fixed.best_moves(1), 400)

    def test_wrong_root_type(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("[1, 2, 3]", encoding="utf-8")
        s = self.make()
        self.assertTrue(s.load_error)
        self.assertEqual(s.completed, {})

    def test_invalid_entries_are_dropped(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "version": 1,
            "completed": {
                "0": {"moves": 10, "score": 10},
                "1": {"moves": 500, "score": 500},
                "2": {"moves": 0, "score": 0},
                "3": "garbage",
                "99": {"moves": 10, "score": 10},
                "4": {"moves": "600"},
            },
            "settings": {"sound": False},
        }), encoding="utf-8")
        s = self.make()
        self.assertFalse(s.load_error)
        self.assertEqual(set(s.completed), {1, 4})
        self.assertEqual(s.best_moves(1), 500)
        self.assertEqual(s.best_moves(4), 600)
        self.assertEqual(s.completed[4]["score"], 600)
        self.assertFalse(s.settings["sound"])
        self.assertTrue(s.settings["animations"])  # old saves default to animations on

    def test_save_is_atomic_and_leaves_no_temp_files(self):
        s = self.make()
        s.record_completion(1, 123)
        s.record_completion(2, 456)
        leftovers = [p.name for p in self.path.parent.iterdir() if p.name != self.path.name]
        self.assertEqual(leftovers, [])
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["completed"]["1"], {"moves": 123, "score": 123})
        self.assertEqual(payload["completed"]["2"], {"moves": 456, "score": 456})
        self.assertEqual(payload["settings"],
                         {"sound": True, "volumes": {}, "animations": True})

    def test_unwritable_location_reports_failure(self):
        # A regular file where a parent directory is needed makes saving fail.
        blocker = self.dir / "not_a_dir"
        blocker.write_text("x", encoding="utf-8")
        s = SaveData(blocker / "save.json")
        self.assertFalse(s.save())
        # in-memory progress still works even when disk writes fail
        self.assertTrue(s.record_completion(1, 100))
        self.assertEqual(s.best_moves(1), 100)
        self.assertFalse(s.save())


if __name__ == "__main__":
    unittest.main()
