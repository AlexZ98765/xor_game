"""Tests for JSON progress storage."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from xorclone import config
from xorclone.storage import (
    SAVE_MAGIC, SaveData, decrypt_save_bytes, default_data_dir,
    default_save_path, encrypt_save_bytes,
)


class SaveDataTestCase(unittest.TestCase):
    def setUp(self):
        # Development flag SHOW_ALL_LEVELS may be enabled in config.py;
        # these tests expect the normal sequential progression rules.
        patcher = mock.patch.object(config, "SHOW_ALL_LEVELS", False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "nested" / "save.bin"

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
        self.assertTrue(s.is_unlocked(1))
        for n in range(2, 16):
            self.assertFalse(s.is_unlocked(n))

    def test_env_override_for_data_dir(self):
        with mock.patch.dict(os.environ, {"XORCLONE_DATA_DIR": str(self.dir / "portable")}):
            self.assertEqual(default_data_dir(), self.dir / "portable")
            self.assertEqual(default_save_path(), self.dir / "portable" / "save.bin")

    def test_frozen_exe_keeps_save_next_to_executable(self):
        exe = self.dir / "game" / "xor.exe"
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", str(exe)):
            os.environ.pop("XORCLONE_DATA_DIR", None)
            self.assertEqual(default_data_dir(), self.dir / "game")
            self.assertEqual(default_save_path(), self.dir / "game" / "save.bin")
            self.assertEqual(SaveData().path, self.dir / "game" / "save.bin")

    def test_legacy_save_json_next_to_exe_is_migrated_to_bin(self):
        exe_dir = self.dir / "game"
        exe_dir.mkdir(parents=True)
        legacy = exe_dir / "save.json"
        legacy.write_text(json.dumps({
            "version": 1,
            "completed": {"1": {"moves": 210, "score": 210}},
            "settings": {"sound": False, "volumes": {}, "animations": True},
        }), encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", str(exe_dir / "xor.exe")):
            os.environ.pop("XORCLONE_DATA_DIR", None)
            s = SaveData()
            self.assertEqual(s.path, exe_dir / "save.bin")
            self.assertEqual(s.best_moves(1), 210)
            self.assertFalse(s.settings["sound"])
            # Migration happens immediately on load: new bin is written and
            # the old save.json is removed.
            self.assertTrue((exe_dir / "save.bin").is_file())
            self.assertTrue((exe_dir / "save.bin").read_bytes().startswith(SAVE_MAGIC))
            self.assertFalse(legacy.exists())
            s.set_sound(True)
            self.assertEqual(SaveData().best_moves(1), 210)
            self.assertTrue(SaveData().settings["sound"])


class TestRecordCompletion(SaveDataTestCase):
    def test_record_saves_and_reloads(self):
        s = self.make()
        self.assertTrue(s.record_completion(1, 730))
        self.assertTrue(self.path.is_file())
        self.assertEqual(s.completed_count, 1)
        self.assertEqual(s.best_moves(1), 730)
        self.assertEqual(s.completed[1],
                         {"moves": 730, "score": 730, "version": 1})

        again = self.make()
        self.assertEqual(again.completed,
                         {1: {"moves": 730, "score": 730, "version": 1}})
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

    def test_all_completed_falls_back_to_first_level(self):
        s = self.make()
        for n in range(1, 16):
            s.record_completion(n, 500 + n)
        self.assertEqual(s.completed_count, 15)
        self.assertTrue(s.all_base_completed)
        self.assertEqual(s.start_level(), 1)
        self.assertIsNone(s.next_level(15))

    def test_sequential_progress_and_hard_completion_tracking(self):
        s = self.make()
        self.assertFalse(s.all_base_completed)
        self.assertFalse(s.is_unlocked(2))
        self.assertIsNone(s.next_level(1))
        for n in range(1, 10):
            s.record_completion(n, 100 + n)
        self.assertEqual(s.start_level(), 10)
        self.assertTrue(s.is_unlocked(10))
        self.assertIsNone(s.next_level(10))
        self.assertFalse(s.is_unlocked(11))
        self.assertFalse(s.all_base_completed)
        for n in range(10, 16):
            s.record_completion(n, 100 + n)
            if n < 15:
                self.assertEqual(s.next_level(n), n + 1)
        self.assertTrue(s.all_base_completed)
        self.assertEqual(s.next_level(15), None)

        # Hard variants use a separate completion table and persist.
        self.assertFalse(s.is_hard_completed(3))
        self.assertIsNone(s.best_hard_moves(3))
        self.assertTrue(s.record_hard_completion(3, 777))
        self.assertFalse(s.record_hard_completion(3, 800))
        self.assertTrue(s.record_hard_completion(3, 700))
        self.assertEqual(s.hard_completed_count, 1)
        self.assertEqual(s.best_hard_moves(3), 700)
        again = self.make()
        self.assertEqual(again.best_hard_moves(3), 700)
        self.assertEqual(again.best_moves(3), 103)
        self.assertTrue(again.all_base_completed)


class TestLevelVersions(SaveDataTestCase):
    def test_old_save_without_version_loads_as_version_one_and_saves_it(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({
            "version": 1,
            "completed": {"1": {"moves": 100, "score": 100}},
            "hard_completed": {"1": {"moves": 80, "score": 80}},
        }), encoding="utf-8")
        s = self.make()
        self.assertEqual(s.completed[1]["version"], 1)
        self.assertEqual(s.hard_completed[1]["version"], 1)
        self.assertTrue(s.is_completed(1))
        self.assertTrue(s.is_hard_completed(1))
        self.assertTrue(s.save())
        payload = json.loads(decrypt_save_bytes(
            self.path.read_bytes()).decode("utf-8"))
        self.assertEqual(payload["completed"]["1"],
                         {"moves": 100, "score": 100, "version": 1})
        self.assertEqual(payload["hard_completed"]["1"],
                         {"moves": 80, "score": 80, "version": 1})

    def test_newer_map_version_invalidates_old_completion(self):
        s = self.make()
        self.assertTrue(s.record_completion(1, 100))
        self.assertTrue(s.record_hard_completion(1, 50))
        # Simulate the next program version raising both maps to version 2.
        reloaded = self.make()
        reloaded.set_level_versions({1: 2}, {1: 2})
        self.assertFalse(reloaded.is_completed(1))
        self.assertIsNone(reloaded.best_moves(1))
        self.assertFalse(reloaded.is_hard_completed(1))
        self.assertIsNone(reloaded.best_hard_moves(1))
        self.assertEqual(reloaded.completed_count, 0)
        self.assertEqual(reloaded.hard_completed_count, 0)
        self.assertNotIn(1, reloaded.completed)
        self.assertNotIn(1, reloaded.hard_completed)
        self.assertEqual(reloaded.start_level(), 1)

        # Re-completing stores the current revision and persists it.
        self.assertTrue(reloaded.record_completion(1, 200))
        self.assertEqual(reloaded.completed[1],
                         {"moves": 200, "score": 200, "version": 2})
        self.assertTrue(reloaded.record_hard_completion(1, 90))
        self.assertEqual(reloaded.hard_completed[1],
                         {"moves": 90, "score": 90, "version": 2})
        again = self.make()
        again.set_level_versions({1: 2}, {1: 2})
        self.assertTrue(again.is_completed(1))
        self.assertTrue(again.is_hard_completed(1))
        self.assertEqual(again.best_moves(1), 200)
        self.assertEqual(again.best_hard_moves(1), 90)

    def test_save_writes_current_versions_for_all_completed_levels(self):
        s = self.make()
        s.set_level_versions({1: 2, 2: 3}, {})
        self.assertTrue(s.record_completion(1, 100))
        self.assertTrue(s.record_completion(2, 150))
        # Current revision equal to the saved one keeps the completion.
        again = self.make()
        again.set_level_versions({1: 2, 2: 3}, {})
        self.assertTrue(again.is_completed(1))
        self.assertEqual(again.best_moves(2), 150)
        # Saving always writes the current programme versions.
        again.level_versions = {1: 2, 2: 4}
        self.assertTrue(again.save())
        self.assertFalse(again.is_completed(2))
        payload = json.loads(decrypt_save_bytes(
            self.path.read_bytes()).decode("utf-8"))
        self.assertEqual(payload["completed"]["1"]["version"], 2)
        self.assertNotIn("2", payload["completed"])

    def test_same_or_lower_current_version_keeps_completion(self):
        s = self.make()
        s.record_completion(1, 100)
        s.set_level_versions({1: 1}, {})
        self.assertTrue(s.is_completed(1))
        # An explicit revision is recorded when no programme map is configured.
        explicit = SaveData(self.dir / "explicit.bin")
        self.assertTrue(explicit.record_completion(1, 90, version=2))
        self.assertEqual(explicit.completed[1]["version"], 2)
        self.assertTrue(explicit.is_completed(1))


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
        s.record_hard_completion(1, 400)
        s.set_sound(False)
        s.set_animations(False)
        s.reset_progress()
        self.assertEqual(s.completed, {})
        self.assertEqual(s.hard_completed, {})
        self.assertFalse(s.settings["sound"])
        self.assertFalse(s.settings["animations"])
        reloaded = self.make()
        self.assertEqual(reloaded.completed, {})
        self.assertEqual(reloaded.hard_completed, {})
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

    def test_save_is_encrypted_atomic_and_leaves_no_temp_files(self):
        s = self.make()
        s.record_completion(1, 123)
        s.record_completion(2, 456)
        leftovers = [p.name for p in self.path.parent.iterdir() if p.name != self.path.name]
        self.assertEqual(leftovers, [])
        blob = self.path.read_bytes()
        # The file on disk is not readable plain JSON.
        self.assertTrue(blob.startswith(SAVE_MAGIC))
        self.assertNotIn(b'"completed"', blob)
        self.assertNotIn(b'"moves"', blob)
        self.assertNotIn(b'"settings"', blob)
        payload = json.loads(decrypt_save_bytes(blob).decode("utf-8"))
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["completed"]["1"],
                         {"moves": 123, "score": 123, "version": 1})
        self.assertEqual(payload["completed"]["2"],
                         {"moves": 456, "score": 456, "version": 1})
        self.assertEqual(payload["settings"],
                         {"sound": True, "volumes": {}, "animations": True})
        # Round-trips through another SaveData instance.
        self.assertEqual(self.make().completed[2],
                         {"moves": 456, "score": 456, "version": 1})

    def test_encryption_helper_and_tamper_detection(self):
        plain = b'{"hello": "world", "n": 1}'
        blob = encrypt_save_bytes(plain)
        self.assertTrue(blob.startswith(SAVE_MAGIC))
        self.assertNotIn(b"hello", blob)
        self.assertEqual(decrypt_save_bytes(blob), plain)
        # Different nonce every time.
        self.assertNotEqual(encrypt_save_bytes(plain), blob)

        s = self.make()
        s.record_completion(1, 250)
        blob = bytearray(self.path.read_bytes())
        blob[-1] ^= 0x01  # corrupt the MAC
        self.path.write_bytes(bytes(blob))
        broken = self.make()
        self.assertTrue(broken.load_error)
        self.assertEqual(broken.completed, {})

        # Truncated encrypted payload is rejected as well.
        self.path.write_bytes(SAVE_MAGIC + b"short")
        self.assertTrue(self.make().load_error)

    def test_legacy_plaintext_save_is_read_and_migrated(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        legacy = {
            "version": 1,
            "completed": {"1": {"moves": 321, "score": 321}},
            "settings": {"sound": False, "volumes": {}, "animations": True},
        }
        self.path.write_text(json.dumps(legacy), encoding="utf-8")
        s = self.make()
        self.assertFalse(s.load_error)
        self.assertEqual(s.best_moves(1), 321)
        self.assertFalse(s.settings["sound"])
        # The next write replaces it with encrypted data.
        s.set_sound(True)
        self.assertTrue(self.path.read_bytes().startswith(SAVE_MAGIC))
        self.assertNotIn(b'"completed"', self.path.read_bytes())
        self.assertEqual(self.make().best_moves(1), 321)

    def test_unwritable_location_reports_failure(self):
        # A regular file where a parent directory is needed makes saving fail.
        blocker = self.dir / "not_a_dir"
        blocker.write_text("x", encoding="utf-8")
        s = SaveData(blocker / "save.bin")
        self.assertFalse(s.save())
        # in-memory progress still works even when disk writes fail
        self.assertTrue(s.record_completion(1, 100))
        self.assertEqual(s.best_moves(1), 100)
        self.assertFalse(s.save())


if __name__ == "__main__":
    unittest.main()
