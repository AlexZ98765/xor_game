"""Tests for the reverse-planned object-puzzle generator and world rules."""

from __future__ import annotations

import unittest
from functools import lru_cache

from tests.helpers import room
from xorclone.engine import LEFT, RIGHT, STATUS_WON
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
from xorclone.levelkit import (
    gravity_support_errors,
    gravity_support_problems,
    validate_rows,
)
from xorclone.maps import Level
from xorclone.solver import SWAP, apply_solution, solve

# Characters a shield cannot walk through or over in a purely static walk:
# walls, all gravity/pushable objects and force fields.
STATIC_BLOCKED = frozenset("#!scdpbgw")


def _static_reach(rows, start: tuple[int, int]) -> set[tuple[int, int]]:
    """Flood-fill through open floor, masks and exits only (static analysis)."""
    h, w = len(rows), len(rows[0])
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if (0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen
                    and rows[ny][nx] not in STATIC_BLOCKED):
                seen.add((nx, ny))
                stack.append((nx, ny))
    return seen


def _find(rows, ch: str) -> list[tuple[int, int]]:
    return [(x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == ch]


@lru_cache(maxsize=None)
def _gen(key: str, seed: int) -> GeneratedLevel:
    return generate_level(key, seed=seed)


@lru_cache(maxsize=None)
def _pack(count: int, key: str, seed: int) -> tuple[GeneratedLevel, ...]:
    return tuple(generate_pack(count, key, seed=seed))


def _first(key: str, family: str, limit: int = 14) -> GeneratedLevel:
    for seed in range(limit):
        gen = _gen(key, seed)
        if gen.family == family:
            return gen
    raise AssertionError(f"no {family!r} map among {limit} {key} seeds")


class TestGenerator(unittest.TestCase):
    def assert_verified(self, gen: GeneratedLevel, lo: int | None = None,
                        hi: int | None = None) -> None:
        self.assertIsInstance(gen, GeneratedLevel)
        diff = DIFFICULTIES[gen.difficulty]
        lo = diff.lo if lo is None else lo
        hi = diff.hi if hi is None else hi
        self.assertEqual(len(gen.rows), 32)
        v = validate_rows(gen.rows, check_gravity=True)
        self.assertTrue(v.ok, v.errors)
        # World rule: every gravity object rests on a firm support.
        self.assertEqual(gravity_support_errors(gen.rows), [])
        self.assertEqual(gravity_support_problems(gen.rows), [])
        text = "".join(gen.rows)
        self.assertNotIn("!", text)
        for row in gen.rows:
            self.assertTrue(row[0] == "#" and row[-1] == "#")
        self.assertEqual(set(gen.rows[0]), {"#"})
        self.assertEqual(set(gen.rows[-1]), {"#"})
        self.assertGreaterEqual(gen.min_moves, lo)
        self.assertLessEqual(gen.min_moves, hi)
        self.assertEqual(len(gen.solution), gen.min_moves)
        if gen.family == "study":
            self.assertEqual(len(gen.instant_wins), 1)
        else:
            self.assertEqual(gen.instant_wins, ())
        final = apply_solution(gen.rows, gen.solution)
        self.assertEqual(final.status, STATUS_WON)
        self.assertEqual(final.masks_left(), 0)
        self.assertEqual(sum(row.count("m") for row in gen.rows), gen.masks)
        self.assertIn(gen.title, gen.summary())
        self.assertIn(gen.family, FAMILY_TITLES)
        self.assertEqual(gen.family_title, FAMILY_TITLES[gen.family])
        self.assertTrue(gen.title.startswith(gen.family_title))
        analysis = analyze_solution(gen.rows, gen.solution)
        self.assertIsInstance(analysis, ActionAnalysis)
        self.assertEqual(analysis.moves, gen.min_moves)
        self.assertEqual(analysis.logical_actions, len(analysis.actions))
        self.assertEqual(analysis.logical_actions, gen.logical_actions)
        self.assertEqual(analysis.actions, gen.action_trace)
        self.assertGreaterEqual(gen.logical_actions, diff.min_actions)
        if diff.max_actions is not None:
            self.assertLessEqual(gen.logical_actions, diff.max_actions)
        self.assertTrue(gen.solution_text)
        self.assertTrue(gen.actions_text)
        if gen.family != "study":
            self.assertGreaterEqual(gen.logical_actions, 4)
            self.assertGreater(gen.min_moves, gen.logical_actions)
            self.assertIn("exit", gen.action_trace)
            tags = [a.split(":")[0] for a in gen.action_trace]
            self.assertTrue(any(t in ("push", "fall", "run", "blast") for t in tags),
                            gen.action_trace)

    # ------------------------------------------------------------------ study
    def test_study_is_a_unique_one_move_puzzle(self):
        for seed in (1, 7, 100):
            with self.subTest(seed=seed):
                gen = _gen("study", seed)
                self.assertEqual(gen.family, "study")
                self.assertEqual(gen.min_moves, 1)
                self.assertEqual(gen.masks, 0)
                self.assertEqual(len(gen.instant_wins), 1)
                self.assertEqual(gen.solution, gen.instant_wins)
                self.assertEqual(gen.logical_actions, 1)
                self.assertEqual(gen.action_trace, ("exit",))
                self.assertTrue(gen.title.startswith("Этюд: один ход"))
                self.assert_verified(gen, 1, 1)

    def test_study_custom_title_is_kept(self):
        gen = generate_level("study", seed=5, title="My Study")
        self.assertEqual(gen.title, "My Study")

    # ------------------------------------------------------------- difficulties
    def test_each_difficulty_stays_inside_band(self):
        expected = {
            "easy": {"vault", "chicken"},
            "medium": {"vault", "chicken"},
            "hard": {"chain", "vault", "duo"},
            "expert": {"chain"},
        }
        for key in MULTI_KEYS:
            for seed in (0, 1):
                with self.subTest(difficulty=key, seed=seed):
                    gen = _gen(key, seed)
                    self.assertEqual(gen.difficulty, key)
                    self.assertIn(gen.family, expected[key])
                    self.assertGreaterEqual(gen.masks, 1)
                    self.assertGreaterEqual(gen.attempts, 1)
                    self.assert_verified(gen)

    def test_family_mix_per_difficulty(self):
        self.assertEqual(
            {_gen("easy", s).family for s in range(10)},
            {"vault", "chicken"},
        )
        self.assertEqual(
            {_gen("medium", s).family for s in range(10)},
            {"vault", "chicken"},
        )
        hard = {_gen("hard", s).family for s in range(10)}
        self.assertEqual(hard, {"chain", "vault", "duo"})
        expert = {_gen("expert", s).family for s in range(3)}
        self.assertEqual(expert, {"chain"})

    # --------------------------------------------------------------- families
    def test_easy_vault_uses_a_supported_fish_and_a_blast(self):
        gen = _first("easy", "vault", limit=4)
        text = "".join(gen.rows)
        self.assertIn("s", text)
        self.assertIn("b", text)
        trace = gen.action_trace
        self.assertTrue("fall:s" in trace or "push:s" in trace, trace)
        self.assertIn("blast", trace)
        self.assertIn("mask", trace)
        self.assertEqual(trace[-1], "exit")
        b = _find(gen.rows, "B")[0]
        reach = _static_reach(gen.rows, b)
        self.assertTrue(all(g not in reach for g in _find(gen.rows, "G")))
        # the vault masks (inside the sealed shell) are unreachable statically
        self.assertTrue(any(m not in reach for m in _find(gen.rows, "m")))
        floor = sum(row.count(".") for row in gen.rows)
        self.assertGreater(floor, 100)
        self.assert_verified(gen)

    def test_easy_chicken_is_launched_through_fields_into_the_bomb(self):
        gen = _first("easy", "chicken", limit=10)
        text = "".join(gen.rows)
        self.assertIn("c", text)
        self.assertIn("b", text)
        trace = gen.action_trace
        self.assertIn("push:c", trace)
        self.assertIn("field", trace)
        self.assertIn("blast", trace)
        self.assertLess(trace.index("push:c"), trace.index("blast"))
        last_mask = max(i for i, tag in enumerate(trace) if tag == "mask")
        self.assertLess(trace.index("blast"), last_mask)
        self.assertEqual(trace[-1], "exit")
        # the chicken leans against a firm support on its left
        cx, cy = _find(gen.rows, "c")[0]
        self.assertNotIn(gen.rows[cy][cx - 1], ".g")
        b = _find(gen.rows, "B")[0]
        reach = _static_reach(gen.rows, b)
        self.assertTrue(all(g not in reach for g in _find(gen.rows, "G")))
        self.assert_verified(gen)

    def test_ordered_vault_has_the_wrong_order_trap(self):
        gen = None
        for seed in range(10):
            candidate = _gen("medium", seed)
            if candidate.family == "vault":
                gen = candidate
                break
        self.assertIsNotNone(gen, "expected an ordered vault among medium seeds")
        trace = gen.action_trace
        self.assertTrue(any(t in trace for t in ("fall:b", "push:b")), trace)
        self.assertTrue(any(t in trace for t in ("fall:s", "push:s")), trace)
        self.assertIn("blast", trace)
        self.assertEqual(trace[-1], "exit")
        # Two bombs/fish are not present: only one fish and one bomb exist.
        self.assertEqual(len(_find(gen.rows, "s")), 1)
        self.assertEqual(len(_find(gen.rows, "b")), 1)
        self.assertGreaterEqual(gen.logical_actions, 6)
        self.assert_verified(gen)

    def test_chain_has_two_or_three_blasts_and_a_chicken_launch(self):
        two = _first("hard", "chain", limit=10)
        trace2 = two.action_trace
        self.assertEqual(trace2.count("blast"), 2)
        self.assertIn("push:c", trace2)
        self.assertIn("field", trace2)
        self.assertEqual(trace2[-1], "exit")
        self.assert_verified(two)

        three = _gen("expert", 0)
        self.assertEqual(three.family, "chain")
        trace3 = three.action_trace
        self.assertEqual(trace3.count("blast"), 3)
        self.assertIn("push:c", trace3)
        self.assertIn("field", trace3)
        self.assertEqual(trace3[-1], "exit")
        self.assertGreaterEqual(three.logical_actions, 12)
        self.assertGreaterEqual(three.min_moves, 55)
        self.assert_verified(three)

    def test_duo_requires_a_swap_between_two_areas(self):
        gen = _first("hard", "duo", limit=12)
        self.assertIn(SWAP, gen.solution)
        self.assertEqual(gen.solution.count(SWAP), 1)
        trace = gen.action_trace
        self.assertIn("swap", trace)
        self.assertEqual(trace.count("swap"), 1)
        self.assertIn("blast", trace)
        self.assertIn("mask", trace)
        self.assertLess(trace.index("mask"), trace.index("swap"))
        self.assertLess(trace.index("swap"), trace.index("exit"))
        self.assertEqual(trace[-1], "exit")
        a = _find(gen.rows, "A")[0]
        b = _find(gen.rows, "B")[0]
        reach_a = _static_reach(gen.rows, a)
        reach_b = _static_reach(gen.rows, b)
        self.assertEqual(reach_a & reach_b, set())
        self.assertTrue(all(g in reach_a for g in _find(gen.rows, "G")))
        self.assertTrue(all(m not in reach_a for m in _find(gen.rows, "m")))
        self.assertTrue(all(g not in reach_b for g in _find(gen.rows, "G")))
        self.assert_verified(gen)

    def test_doll_guarded_niche_requires_a_push(self):
        found = False
        for key in ("medium", "hard"):
            for seed in range(10):
                gen = _gen(key, seed)
                if "push:d" in gen.action_trace:
                    self.assertGreaterEqual(sum(row.count("d") for row in gen.rows), 1)
                    self.assert_verified(gen)
                    found = True
                    break
            if found:
                break
        self.assertTrue(found, "expected at least one map with a doll-guarded niche")

    # ------------------------------------------------------------- pack / api
    def test_mixed_pack_schedule_and_puzzles(self):
        pack = _pack(12, "mixed", 42)
        self.assertEqual(len(pack), 12)
        self.assertEqual([i for i, g in enumerate(pack) if g.family == "study"],
                         [0, 3, 6, 9])
        schedule = [g.difficulty for i, g in enumerate(pack) if i % 3 != 0]
        self.assertEqual(schedule, ["easy", "easy", "medium", "medium",
                                    "hard", "hard", "expert", "expert"])
        families = {g.family for g in pack}
        self.assertIn("study", families)
        self.assertTrue(families & {"vault", "chicken"})
        self.assertTrue(families & {"chain", "duo"})
        for gen in pack:
            if gen.family != "study":
                self.assertGreaterEqual(gen.logical_actions, 5)
                self.assertGreater(gen.min_moves, gen.logical_actions)
                text = "".join(gen.rows)
                self.assertTrue(set(text) & set("dscpb"), gen.family)
            self.assert_verified(gen)
        levels = levels_of(pack)
        self.assertEqual([lv.number for lv in levels], list(range(1, 13)))
        self.assertTrue(all(isinstance(lv, Level) for lv in levels))
        self.assertEqual([lv.rows for lv in levels], [g.rows for g in pack])

    def test_mixed_pack_short_trailing_schedule(self):
        pack = _pack(8, "mixed", 42)
        self.assertEqual(len(pack), 8)
        self.assertEqual([i for i, g in enumerate(pack) if g.family == "study"], [0, 3, 6])
        self.assertEqual(pack[1].difficulty, "easy")
        self.assertEqual(pack[2].difficulty, "easy")
        self.assertEqual(pack[4].difficulty, "medium")
        self.assertEqual(pack[5].difficulty, "medium")
        self.assertEqual(pack[7].difficulty, "hard")
        for gen in pack:
            self.assert_verified(gen)

    def test_bfs_reproduces_the_reported_minimum(self):
        for key, seed in (("easy", 0), ("medium", 0), ("hard", 0), ("expert", 0)):
            gen = _gen(key, seed)
            again = solve(gen.rows, max_states=250000, max_depth=280)
            self.assertTrue(again.solved)
            self.assertEqual(again.min_moves, gen.min_moves)
            self.assertEqual(again.solution, gen.solution)
            if gen.family != "study":
                self.assertEqual(again.instant_wins, ())

    def test_single_mixed_seed_returns_a_verified_map(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                gen = _gen("mixed", seed)
                self.assert_verified(gen, 1, DIFFICULTIES["mixed"].hi)

    def test_same_seed_is_deterministic_and_seeds_differ(self):
        a = _gen("medium", 1234)
        b = _gen("medium", 1234)
        c = _gen("medium", 4321)
        self.assertEqual(a.rows, b.rows)
        self.assertEqual(a.solution, b.solution)
        self.assertEqual(a.title, b.title)
        self.assertEqual(a.family, b.family)
        self.assertEqual(a.action_trace, b.action_trace)
        self.assertEqual(a.logical_actions, b.logical_actions)
        self.assertNotEqual(a.rows, c.rows)
        pa = _pack(4, "mixed", 77)
        pb = _pack(4, "mixed", 77)
        self.assertEqual([g.rows for g in pa], [g.rows for g in pb])
        self.assertEqual([g.title for g in pa], [g.title for g in pb])

    def test_generate_accepts_index_and_clamps_pack_count(self):
        self.assertEqual(normalize_difficulty(1), "study")
        self.assertEqual(normalize_difficulty(" Study "), "study")
        with self.assertRaises(ValueError):
            normalize_difficulty("impossible")
        with self.assertRaises(ValueError):
            normalize_difficulty(0)
        with self.assertRaises(ValueError):
            normalize_difficulty(7)
        with self.assertRaises(ValueError):
            generate_level("nope", seed=1)
        pack = generate_pack(0, "study", seed=9)
        self.assertEqual(len(pack), 1)
        pack = generate_pack(2, 4, seed=9)          # index 4 == "hard"
        for gen in pack:
            self.assertEqual(gen.difficulty, "hard")
            self.assertIn(gen.family, {"chain", "vault", "duo"})
            self.assert_verified(gen)

    def test_descriptions_and_titles(self):
        for key in DIFFICULTY_ORDER:
            text = describe_difficulty(key)
            self.assertIn(DIFFICULTIES[key].title, text)
            self.assertIn(DIFFICULTIES[key].description, text)
        for family, title in FAMILY_TITLES.items():
            self.assertTrue(title)
        gen = generate_level("easy", seed=3, title="Fixed")
        self.assertEqual(gen.title, "Fixed")
        self.assertIn("Fixed", gen.summary())
        self.assertTrue(gen.solution_text)
        self.assertTrue(gen.actions_text)

    # ---------------------------------------------------------- solution audit
    def test_analyze_solution_counts_actions_not_walking_steps(self):
        rows = room((4, 4, 8, 8), {(4, 5): "B", (5, 5): "m", (8, 5): "G", (2, 2): "A"})
        res = solve(rows)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, 4)
        analysis = analyze_solution(rows, res.solution)
        self.assertEqual(analysis.moves, 4)
        self.assertEqual(analysis.logical_actions, 2)
        self.assertEqual(analysis.actions, ("mask", "exit"))
        self.assertLess(analysis.logical_actions, analysis.moves)
        self.assertIn("сбор маски", analysis.actions_text)

    def test_analyze_solution_distinguishes_pushes_from_gravity(self):
        pushed = room((4, 4, 14, 14), {(5, 8): "B", (6, 8): "s", (2, 2): "A"})
        self.assertEqual(analyze_solution(pushed, (RIGHT,)).actions, ("push:s",))
        dropped = room((4, 4, 14, 14), {(6, 9): "B", (6, 8): "s", (2, 2): "A"})
        self.assertEqual(analyze_solution(dropped, (LEFT,)).actions, ("fall:s",))
        rows = room((4, 4, 8, 8), {(4, 5): "B", (5, 5): "m", (8, 5): "G", (2, 2): "A"})
        self.assertEqual(analyze_solution(rows, (RIGHT, RIGHT, RIGHT, RIGHT)).actions,
                         ("mask", "exit"))

    def test_generated_traces_use_known_action_tags(self):
        known_plain = {"blast", "field", "mask", "swap", "exit", "teleport", "switch", "death"}
        known_objects = {"s", "c", "b", "p", "d"}
        for key in ("medium", "hard", "expert"):
            for seed in range(2):
                gen = _gen(key, seed)
                for tag in gen.action_trace:
                    if tag in known_plain:
                        continue
                    verb, _, obj = tag.partition(":")
                    self.assertIn(verb, {"push", "fall", "run"}, tag)
                    self.assertIn(obj, known_objects, tag)
                self.assertNotIn("fall:d", gen.action_trace)


if __name__ == "__main__":
    unittest.main()
