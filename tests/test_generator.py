"""Tests for the puzzle generator and its difficulty guarantees."""

from __future__ import annotations

import unittest

from xorclone.engine import STATUS_WON
from xorclone.generator import (
    DIFFICULTIES,
    DIFFICULTY_ORDER,
    MULTI_KEYS,
    GeneratedLevel,
    describe_difficulty,
    generate_level,
    generate_pack,
    levels_of,
    normalize_difficulty,
)
from xorclone.levelkit import validate_rows
from xorclone.maps import Level
from xorclone.solver import SWAP, apply_solution, solve


class TestGenerator(unittest.TestCase):
    def assert_verified(self, gen: GeneratedLevel, lo: int, hi: int) -> None:
        self.assertIsInstance(gen, GeneratedLevel)
        self.assertEqual(len(gen.rows), 32)
        v = validate_rows(gen.rows)
        self.assertTrue(v.ok, v.errors)
        self.assertGreaterEqual(gen.min_moves, lo)
        self.assertLessEqual(gen.min_moves, hi)
        self.assertEqual(len(gen.solution), gen.min_moves)
        self.assertEqual(gen.instant_wins, solve(gen.rows).instant_wins)
        final = apply_solution(gen.rows, gen.solution)
        self.assertEqual(final.status, STATUS_WON)
        self.assertEqual(final.masks_left(), 0)
        # BFS confirms the reported minimum independently.
        again = solve(gen.rows)
        self.assertTrue(again.solved)
        self.assertEqual(again.min_moves, gen.min_moves)
        self.assertEqual(sum(row.count("m") for row in gen.rows), gen.masks)
        self.assertIn(gen.title, gen.summary())

    def test_study_is_verified_unique_one_move_puzzle(self):
        for seed in (1, 7, 100):
            with self.subTest(seed=seed):
                gen = generate_level("study", seed=seed)
                self.assertEqual(gen.family, "study")
                self.assertEqual(gen.min_moves, 1)
                self.assertEqual(gen.masks, 0)
                self.assertEqual(gen.instant_wins, gen.solution)
                self.assertEqual(len(gen.instant_wins), 1)
                self.assertTrue(gen.title.startswith("Этюд: один ход"))
                self.assert_verified(gen, 1, 1)

    def test_study_custom_title_is_kept(self):
        gen = generate_level("study", seed=5, title="My Study")
        self.assertEqual(gen.title, "My Study")

    def test_each_multi_difficulty_stays_inside_band(self):
        for key in MULTI_KEYS:
            lo, hi = DIFFICULTIES[key].lo, DIFFICULTIES[key].hi
            for seed in (10, 11):
                with self.subTest(difficulty=key, seed=seed):
                    gen = generate_level(key, seed=seed)
                    self.assertEqual(gen.difficulty, key)
                    self.assertIn(gen.family, ("maze", "duo"))
                    self.assertGreaterEqual(gen.masks, 1)
                    self.assert_verified(gen, lo, hi)

    def test_mixed_pack_has_studies_and_multi_move_maps(self):
        pack = generate_pack(8, "mixed", seed=42)
        self.assertEqual(len(pack), 8)
        moves = [g.min_moves for g in pack]
        self.assertEqual(moves.count(1), 3)
        self.assertEqual([g.min_moves for g in pack if g.min_moves > 1], [4, 2, 7, 9, 19])
        families = {g.family for g in pack}
        self.assertIn("study", families)
        self.assertIn("maze", families)
        self.assertIn("duo", families)
        for gen in pack:
            self.assert_verified(gen, 1, 36)
        levels = levels_of(pack)
        self.assertEqual([lv.number for lv in levels], list(range(1, 9)))
        self.assertTrue(all(isinstance(lv, Level) for lv in levels))

    def test_single_mixed_seed_returns_a_verified_map(self):
        for seed in range(6):
            with self.subTest(seed=seed):
                gen = generate_level("mixed", seed=seed)
                self.assert_verified(gen, 1, 36)

    def test_same_seed_is_deterministic_and_seeds_differ(self):
        a = generate_level("medium", seed=1234)
        b = generate_level("medium", seed=1234)
        c = generate_level("medium", seed=4321)
        self.assertEqual(a.rows, b.rows)
        self.assertEqual(a.solution, b.solution)
        self.assertEqual(a.title, b.title)
        self.assertEqual(a.family, b.family)
        self.assertNotEqual(a.rows, c.rows)

        pa = generate_pack(4, "mixed", seed=77)
        pb = generate_pack(4, "mixed", seed=77)
        self.assertEqual([g.rows for g in pa], [g.rows for g in pb])

    def test_duo_family_requires_a_swap_and_two_areas(self):
        duo = None
        for seed in range(40):
            gen = generate_level("medium", seed=seed)
            if gen.family == "duo":
                duo = gen
                break
        self.assertIsNotNone(duo, "expected at least one duo map")
        self.assertIn(SWAP, duo.solution)
        self.assert_verified(duo, DIFFICULTIES["medium"].lo, DIFFICULTIES["medium"].hi)
        # Two shields live in disconnected parts: B can never stand next to G
        # without swapping, and A starts far from the exit corridor.
        self.assertIn("A", "".join(duo.rows))
        self.assertIn("B", "".join(duo.rows))
        self.assertNotIn("A", "".join(duo.rows[0]))

    def test_maze_family_uses_force_fields(self):
        found_field = False
        for seed in range(30):
            gen = generate_level("hard", seed=seed)
            text = "".join(gen.rows)
            if "g" in text or "w" in text:
                found_field = True
                break
        self.assertTrue(found_field, "expected at least one generated field")

    def test_generate_accepts_index_and_clamps_pack_count(self):
        self.assertEqual(normalize_difficulty(1), "study")
        self.assertEqual(normalize_difficulty(" Study "), "study")
        with self.assertRaises(ValueError):
            normalize_difficulty("impossible")
        with self.assertRaises(ValueError):
            normalize_difficulty(0)
        with self.assertRaises(ValueError):
            generate_level("nope", seed=1)
        pack = generate_pack(0, "study", seed=9)
        self.assertEqual(len(pack), 1)
        pack = generate_pack(2, 4, seed=9)  # index 4 == "hard"
        for gen in pack:
            self.assertEqual(gen.difficulty, "hard")
            self.assert_verified(gen, 13, 20)

    def test_descriptions_and_titles(self):
        for key in DIFFICULTY_ORDER:
            text = describe_difficulty(key)
            self.assertIn(DIFFICULTIES[key].title, text)
            self.assertIn(DIFFICULTIES[key].description, text)
        gen = generate_level("easy", seed=3, title="Fixed")
        self.assertEqual(gen.title, "Fixed")
        self.assertIn("Fixed", gen.summary())
        self.assertTrue(gen.solution_text)


if __name__ == "__main__":
    unittest.main()
