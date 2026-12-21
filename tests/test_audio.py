"""Tests for the numpy-synthesised sound effects."""

from __future__ import annotations

import tempfile
import unittest
import wave
from pathlib import Path

from xorclone import audio
from xorclone.audio import CACHE_TAG, GENERATORS, SR, VOLUMES, SoundEngine, ensure_sounds


class TestSoundGeneration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name) / "sounds"
        cls.paths = ensure_sounds(cls.dir)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_every_effect_is_generated(self):
        self.assertEqual(set(self.paths), set(GENERATORS))
        self.assertEqual(set(GENERATORS), set(VOLUMES))
        for name, path in self.paths.items():
            with self.subTest(effect=name):
                self.assertTrue(path.is_file())
                self.assertEqual(path.name, f"{name}_{CACHE_TAG}.wav")
                self.assertGreater(path.stat().st_size, 44)

    def test_wav_format_and_content(self):
        for name, path in self.paths.items():
            with self.subTest(effect=name):
                with wave.open(str(path), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertEqual(wf.getsampwidth(), 2)
                    self.assertEqual(wf.getframerate(), SR)
                    frames = wf.getnframes()
                    self.assertGreater(frames, int(0.03 * SR))
                    self.assertLess(frames, SR * 3)
                    data = wf.readframes(min(frames, 4000))
                    # not digital silence
                    self.assertNotEqual(set(data), {0})

    def test_generation_is_cached(self):
        mtimes = {name: p.stat().st_mtime_ns for name, p in self.paths.items()}
        again = ensure_sounds(self.dir)
        self.assertEqual(set(again), set(self.paths))
        for name, p in again.items():
            self.assertEqual(p.stat().st_mtime_ns, mtimes[name], f"{name} was rebuilt")

    def test_corrupt_cache_entry_is_rebuilt(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            first = ensure_sounds(d)
            victim = first["win"]
            victim.write_bytes(b"")
            rebuilt = ensure_sounds(d)
            self.assertGreater(rebuilt["win"].stat().st_size, 44)

    def test_durations_in_reasonable_range(self):
        for name, path in self.paths.items():
            with wave.open(str(path), "rb") as wf:
                seconds = wf.getnframes() / wf.getframerate()
            with self.subTest(effect=name):
                # "move" is intentionally a very short tick (~45 ms).
                self.assertGreater(seconds, 0.04)
                self.assertLess(seconds, 1.6)


class TestSoundEngine(unittest.TestCase):
    def test_disabled_engine_is_inert(self):
        engine = SoundEngine(enabled=False)
        self.assertFalse(engine.enabled)
        engine.play("move")
        engine.play("does-not-exist")
        engine.set_enabled(True)
        self.assertTrue(engine.enabled)
        engine.set_enabled(False)

    def test_unknown_effect_without_audio_backend_does_not_raise(self):
        engine = SoundEngine(enabled=True)
        engine._failed = True  # simulate a machine with no multimedia backend
        engine.play("explode")
        engine.play("unknown-name")
        engine.set_enabled(False)

    def test_default_dir_uses_data_dir_override(self):
        from unittest import mock
        import os

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XORCLONE_DATA_DIR": tmp}):
                paths = ensure_sounds()
                for path in paths.values():
                    self.assertEqual(path.parent, Path(tmp) / "sounds")
                    self.assertTrue(path.is_file())


if __name__ == "__main__":
    unittest.main()
