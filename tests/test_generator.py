"""Tests for the object-puzzle generator and its difficulty guarantees."""

from __future__ import annotations

import unittest

from tests.helpers import room
from xorclone.engine import STATUS_WON
from xorclone.generator import (
    DIFFICULTIES,
    DIFFICULTY_ORDER,
    FAMILY_TITLES,
    MULTI_KEYS,
    ActionAnalysis,
    GeneratedLevel,
    analyze_solution,
    describe_difficulty,
    generate_level,
    generate_pack,
    levels_of,
    normalize_difficulty,
)
from xorclone.levelkit import WALL_CHARS, validate_rows
from xorclone.maps import Level
from xorclone.solver import SWAP, apply_solution, solve


def _static_reach(rows, start: tuple[int, int]) -> set[tuple[int, int]]:
    """Flood-fill through non-wall cells, ignoring pushable objects."""
    h, w = len(rows), len(rows[0])
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if (0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen
                    and rows[ny][nx] not in WALL_CHARS):
                seen.add((nx, ny))
                stack.append((nx, ny))
    return seen


def _find(rows, ch: str) -> list[tuple[int, int]]:
    return [(x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == ch]


def _first_family(difficulty: str, family: str, limit: int = 40) -> GeneratedLevel:
    for seed in range(limit):
        gen = generate_level(difficulty, seed=seed)
        if gen.family == family:
            return gen
    raise AssertionError(f"no {family!r} map among {limit} {difficulty} seeds")


class TestGenerator(unittest.TestCase):
    def assert_verified(self, gen: GeneratedLevel, lo: int, hi: int) -> None:
        self.assertIsInstance(gen, GeneratedLevel)
        self.assertEqual(len(gen.rows), 32)
        v = validate_rows(gen.rows)
        self.assertTrue(v.ok, v.errors)
        # The immutable wall frame is always intact.
        for row in gen.rows:
            self.assertIn(row[0], WALL_CHARS)
            self.assertIn(row[-1], WALL_CHARS)
        self.assertTrue(set(gen.rows[0]) <= WALL_CHARS)
        self.assertTrue(set(gen.rows[-1]) <= WALL_CHARS)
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
        # The logical-action audit describes the solver's optimal solution.
        analysis = analyze_solution(gen.rows, gen.solution)
        self.assertIsInstance(analysis, ActionAnalysis)
        self.assertEqual(analysis.moves, gen.min_moves)
        self.assertEqual(analysis.logical_actions, len(analysis.actions))
        self.assertEqual(analysis.logical_actions, gen.logical_actions)
        self.assertEqual(analysis.actions, gen.action_trace)
        self.assertTrue(gen.solution_text)
        self.assertTrue(gen.actions_text)
        self.assertTrue(gen.title.startswith(gen.family_title))
        if gen.family != "study":
            # Multi-move puzzles must be more than a shield walking marathon:
            # walking steps dominate the move count while the substantive
            # logical actions stay few and include real object interaction.
            self.assertGreaterEqual(gen.logical_actions, 2)
            self.assertLess(gen.logical_actions, gen.min_moves)
            self.assertTrue(
                any(a.startswith("push:") or a == "blast" for a in gen.action_trace),
                gen.action_trace,
            )
            self.assertIn("exit", gen.action_trace)

    def test_study_is_verified_unique_one_move_puzzle(self):
        for seed in (1, 7, 100):
            with self.subTest(seed=seed):
                gen = generate_level("study", seed=seed)
                self.assertEqual(gen.family, "study")
                self.assertEqual(gen.min_moves, 1)
                self.assertEqual(gen.masks, 0)
                self.assertEqual(gen.instant_wins, gen.solution)
                self.assertEqual(len(gen.instant_wins), 1)
                self.assertEqual(gen.logical_actions, 1)
                self.assertEqual(gen.action_trace, ("exit",))
                self.assertTrue(gen.title.startswith("Этюд: один ход"))
                self.assert_verified(gen, 1, 1)

    def test_study_custom_title_is_kept(self):
        gen = generate_level("study", seed=5, title="My Study")
        self.assertEqual(gen.title, "My Study")

    def test_each_multi_difficulty_stays_inside_band(self):
        expected_families = {
            "easy": {"doll"},
            "medium": {"fish", "chicken"},
            "hard": {"duo", "cascade"},
            "expert": {"duo", "cascade"},
        }
        for key in MULTI_KEYS:
            diff = DIFFICULTIES[key]
            for seed in (10, 11, 12):
                with self.subTest(difficulty=key, seed=seed):
                    gen = generate_level(key, seed=seed)
                    self.assertEqual(gen.difficulty, key)
                    self.assertIn(gen.family, expected_families[key])
                    self.assertGreaterEqual(gen.masks, 1)
                    self.assert_verified(gen, diff.lo, diff.hi)
                    self.assertGreaterEqual(gen.logical_actions, diff.min_actions)
                    if diff.max_actions is not None:
                        self.assertLessEqual(gen.logical_actions, diff.max_actions)
                    self.assertGreaterEqual(gen.attempts, 1)

    def test_doll_stopper_needs_a_real_push(self):
        gen = _first_family("easy", "doll")
        text = "".join(gen.rows)
        self.assertIn("d", text)
        self.assertNotIn(SWAP, gen.solution)
        trace = gen.action_trace
        self.assertEqual(trace[0], "push:d")
        self.assertEqual(trace.count("push:d"), 1)
        self.assertIn("mask", trace)
        self.assertEqual(trace[-1], "exit")
        self.assertNotIn("blast", trace)
        # Statically the corridor is open, so the difficulty is the doll itself,
        # not missing geometry.
        b = _find(gen.rows, "B")[0]
        reach = _static_reach(gen.rows, b)
        self.assertTrue(all(m in reach for m in _find(gen.rows, "m")))
        self.assert_verified(gen, DIFFICULTIES["easy"].lo, DIFFICULTIES["easy"].hi)

    def test_fish_drops_onto_a_bomb_to_open_a_sealed_vault(self):
        gen = _first_family("medium", "fish")
        text = "".join(gen.rows)
        self.assertIn("s", text)
        self.assertIn("b", text)
        trace = gen.action_trace
        self.assertEqual(trace.count("push:s"), 1)  # several pushes merge into one action
        self.assertIn("blast", trace)
        self.assertLess(trace.index("push:s"), trace.index("blast"))
        self.assertLess(trace.index("blast"), trace.index("mask"))
        self.assertLess(trace.index("mask"), trace.index("exit"))
        self.assertEqual(trace[-1], "exit")
        # Masks and exit live in a vault that is sealed until the explosion.
        b = _find(gen.rows, "B")[0]
        reach = _static_reach(gen.rows, b)
        masks = _find(gen.rows, "m")
        exits = _find(gen.rows, "G")
        self.assertTrue(masks)
        self.assertTrue(all(m not in reach for m in masks))
        self.assertTrue(all(e not in reach for e in exits))
        self.assert_verified(gen, DIFFICULTIES["medium"].lo, DIFFICULTIES["medium"].hi)

    def test_chicken_runs_through_fields_into_a_v_bomb(self):
        gen = _first_family("medium", "chicken")
        text = "".join(gen.rows)
        self.assertIn("c", text)
        self.assertIn("p", text)
        trace = gen.action_trace
        self.assertEqual(trace.count("push:c"), 1)
        self.assertIn("blast", trace)
        self.assertLess(trace.index("push:c"), trace.index("blast"))
        self.assertLess(trace.index("blast"), trace.index("mask"))
        self.assertEqual(trace[-1], "exit")
        b = _find(gen.rows, "B")[0]
        reach = _static_reach(gen.rows, b)
        self.assertTrue(all(m not in reach for m in _find(gen.rows, "m")))
        self.assertTrue(all(e not in reach for e in _find(gen.rows, "G")))
        self.assert_verified(gen, DIFFICULTIES["medium"].lo, DIFFICULTIES["medium"].hi)

    def test_medium_family_mix_uses_both_fish_and_chicken(self):
        families = {generate_level("medium", seed=s).family for s in range(20)}
        self.assertEqual(families, {"fish", "chicken"})

    def test_duo_family_requires_a_swap_and_two_disjoint_areas(self):
        duo = _first_family("hard", "duo")
        self.assertIn(SWAP, duo.solution)
        self.assertEqual(duo.solution.count(SWAP), 1)
        trace = duo.action_trace
        self.assertIn("swap", trace)
        self.assertEqual(trace.count("swap"), 1)
        self.assertIn("mask", trace)
        self.assertLess(trace.index("blast"), trace.index("mask"))
        self.assertLess(trace.index("mask"), trace.index("swap"))
        self.assertLess(trace.index("swap"), trace.index("exit"))
        self.assertEqual(trace[-1], "exit")
        # Two shields live in disconnected parts: B can never stand next to G
        # without swapping, and A can never reach the masks.
        self.assertEqual(len(_find(duo.rows, "A")), 1)
        self.assertEqual(len(_find(duo.rows, "B")), 1)
        a = _find(duo.rows, "A")[0]
        b = _find(duo.rows, "B")[0]
        reach_a = _static_reach(duo.rows, a)
        reach_b = _static_reach(duo.rows, b)
        self.assertEqual(reach_a & reach_b, set())
        self.assertTrue(all(e in reach_a for e in _find(duo.rows, "G")))
        self.assertTrue(all(m not in reach_a for m in _find(duo.rows, "m")))
        self.assertNotIn("A", duo.rows[0])
        self.assert_verified(duo, DIFFICULTIES["hard"].lo, DIFFICULTIES["hard"].hi)

    def test_cascade_chains_doll_fish_and_bomb(self):
        gen = _first_family("hard", "cascade")
        text = "".join(gen.rows)
        for ch in ("d", "s", "b"):
            self.assertIn(ch, text)
        trace = gen.action_trace
        self.assertEqual(trace.count("push:d"), 1)
        self.assertEqual(trace.count("push:s"), 1)
        self.assertLess(trace.index("push:d"), trace.index("push:s"))
        self.assertLess(trace.index("push:s"), trace.index("blast"))
        self.assertLess(trace.index("blast"), trace.index("mask"))
        self.assertEqual(trace[-1], "exit")
        b = _find(gen.rows, "B")[0]
        reach = _static_reach(gen.rows, b)
        self.assertTrue(all(m not in reach for m in _find(gen.rows, "m")))
        self.assert_verified(gen, DIFFICULTIES["hard"].lo, DIFFICULTIES["hard"].hi)

    def test_hard_and_expert_use_both_duo_and_cascade(self):
        for key in ("hard", "expert"):
            families = {generate_level(key, seed=s).family for s in range(30)}
            self.assertEqual(families, {"duo", "cascade"}, key)

    def test_force_fields_are_actually_crossed_in_some_maps(self):
        with_field = 0
        for seed in range(30):
            gen = generate_level("expert", seed=seed)
            text = "".join(gen.rows)
            if "g" in text or "w" in text:
                with_field += 1
                self.assertIn("field", gen.action_trace)
                self.assertLess(gen.action_trace.index("field"), gen.action_trace.index("blast"))
        self.assertGreater(with_field, 0, "expected at least one generated map with a field")

    def test_mixed_pack_has_studies_and_interacting_puzzles(self):
        pack = generate_pack(8, "mixed", seed=42)
        self.assertEqual(len(pack), 8)
        moves = [g.min_moves for g in pack]
        self.assertEqual(moves.count(1), 3)
        for index in (0, 3, 6):
            self.assertEqual(pack[index].family, "study")
        families = {g.family for g in pack}
        self.assertIn("study", families)
        self.assertIn("doll", families)
        self.assertTrue(families & {"fish", "chicken"})
        self.assertTrue(families & {"duo", "cascade"})
        # Multi-move entries are object puzzles: several logical actions each,
        # never just a single step repeated for many moves.
        for gen in pack:
            if gen.family != "study":
                self.assertGreaterEqual(gen.logical_actions, 3)
                self.assertGreater(gen.min_moves, gen.logical_actions * 2)
                text = "".join(gen.rows)
                self.assertTrue(set(text) & set("dscpb"), gen.family)
            self.assert_verified(gen, 1, 120)
        levels = levels_of(pack)
        self.assertEqual([lv.number for lv in levels], list(range(1, 9)))
        self.assertTrue(all(isinstance(lv, Level) for lv in levels))
        self.assertEqual([lv.rows for lv in levels], [g.rows for g in pack])

    def test_single_mixed_seed_returns_a_verified_map(self):
        for seed in range(6):
            with self.subTest(seed=seed):
                gen = generate_level("mixed", seed=seed)
                self.assert_verified(gen, 1, 120)

    def test_same_seed_is_deterministic_and_seeds_differ(self):
        a = generate_level("medium", seed=1234)
        b = generate_level("medium", seed=1234)
        c = generate_level("medium", seed=4321)
        self.assertEqual(a.rows, b.rows)
        self.assertEqual(a.solution, b.solution)
        self.assertEqual(a.title, b.title)
        self.assertEqual(a.family, b.family)
        self.assertEqual(a.action_trace, b.action_trace)
        self.assertNotEqual(a.rows, c.rows)

        pa = generate_pack(4, "mixed", seed=77)
        pb = generate_pack(4, "mixed", seed=77)
        self.assertEqual([g.rows for g in pa], [g.rows for g in pb])
        self.assertEqual([g.title for g in pa], [g.title for g in pb])

    def test_analyze_solution_counts_actions_not_walking_steps(self):
        # B walks three empty cells, picks a mask and steps into the exit.
        rows = room((4, 4, 8, 8), {(4, 5): "B", (5, 5): "m", (8, 5): "G", (4, 8): "A"})
        res = solve(rows)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, 4)
        analysis = analyze_solution(rows, res.solution)
        self.assertEqual(analysis.moves, 4)
        self.assertEqual(analysis.logical_actions, 2)
        self.assertEqual(analysis.actions, ("mask", "exit"))
        self.assertLess(analysis.logical_actions, analysis.moves)
        self.assertIn("сбор маски", analysis.actions_text)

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
            self.assert_verified(gen, DIFFICULTIES["hard"].lo, DIFFICULTIES["hard"].hi)

    def test_descriptions_and_titles(self):
        for key in DIFFICULTY_ORDER:
            text = describe_difficulty(key)
            self.assertIn(DIFFICULTIES[key].title, text)
            self.assertIn(DIFFICULTIES[key].description, text)
        for family in {generate_level("mixed", seed=s).family for s in range(12)}:
            self.assertIn(family, FAMILY_TITLES)
        gen = generate_level("easy", seed=3, title="Fixed")
        self.assertEqual(gen.title, "Fixed")
        self.assertIn("Fixed", gen.summary())
        self.assertTrue(gen.solution_text)


if __name__ == "__main__":
    unittest.main()
