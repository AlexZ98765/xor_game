"""Tests for the multi-stage contraption generator (level-9-style rooms)."""

from __future__ import annotations

import unittest
from functools import lru_cache

from tests.helpers import room
from xorclone.engine import LEFT, RIGHT, STATUS_WON
from xorclone.generator import (
    DIFFICULTIES,
    DIFFICULTY_ORDER,
    FAMILY_TITLES,
    MOTIFS,
    MOTIF_TITLES,
    MULTI_KEYS,
    ActionAnalysis,
    BranchAnalysis,
    GeneratedLevel,
    ObjectPushAnalysis,
    analyze_branches,
    analyze_first_events,
    analyze_object_pushes,
    analyze_solution,
    describe_difficulty,
    generate_level,
    generate_pack,
    levels_of,
    normalize_difficulty,
)
from xorclone.levelkit import (
    MAX_MAP_PIECES,
    MAX_TELEPORTS,
    gravity_support_errors,
    gravity_support_problems,
    validate_rows,
)
from xorclone.maps import Level
from xorclone.solver import SWAP, apply_solution, solve

# Characters a shield cannot simply walk through in a purely static walk:
# walls, gravity/pushable objects and force fields.
STATIC_BLOCKED = frozenset("#!scdpbgw")


@lru_cache(maxsize=None)
def _gen(key: str, seed: int) -> GeneratedLevel:
    return generate_level(key, seed=seed)


@lru_cache(maxsize=None)
def _pack(count: int, key: str, seed: int) -> tuple[GeneratedLevel, ...]:
    return tuple(generate_pack(count, key, seed=seed))


def _static_reach(rows, start: tuple[int, int]) -> set[tuple[int, int]]:
    """Flood-fill through open floor, masks and exits only."""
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


class TestGenerator(unittest.TestCase):
    def assert_verified(self, gen: GeneratedLevel) -> None:
        self.assertIsInstance(gen, GeneratedLevel)
        diff = DIFFICULTIES[gen.difficulty]
        self.assertEqual(len(gen.rows), 32)
        v = validate_rows(gen.rows, check_gravity=True)
        self.assertTrue(v.ok, v.errors)
        self.assertEqual(gravity_support_errors(gen.rows), [])
        self.assertEqual(gravity_support_problems(gen.rows), [])
        text = "".join(gen.rows)
        self.assertNotIn("!", text)
        self.assertLessEqual(text.count("T"), MAX_TELEPORTS)
        self.assertLessEqual(text.count("t"), MAX_MAP_PIECES)
        for row in gen.rows:
            self.assertTrue(row[0] == "#" and row[-1] == "#")
        self.assertEqual(set(gen.rows[0]), {"#"})
        self.assertEqual(set(gen.rows[-1]), {"#"})
        self.assertGreaterEqual(gen.min_moves, diff.lo)
        self.assertLessEqual(gen.min_moves, diff.hi)
        self.assertEqual(len(gen.solution), gen.min_moves)
        self.assertEqual(sum(row.count("m") for row in gen.rows), gen.masks)
        final = apply_solution(gen.rows, gen.solution)
        self.assertEqual(final.status, STATUS_WON)
        self.assertEqual(final.masks_left(), 0)
        self.assertIn(gen.title, gen.summary())
        self.assertIn(gen.motif_title, gen.summary())
        self.assertIn("развилок", gen.summary())
        self.assertIn("ложных веток", gen.summary())
        self.assertIn("масок", gen.summary())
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
        self.assertGreaterEqual(gen.attempts, 1)
        self.assertTrue(gen.solution_text)
        self.assertTrue(gen.actions_text)
        if gen.family == "study":
            self.assertEqual(gen.min_moves, 1)
            self.assertEqual(gen.masks, 0)
            self.assertEqual(gen.logical_actions, 1)
            self.assertEqual(gen.action_trace, ("exit",))
            self.assertEqual(gen.motif, "study")
            return
        self.assertEqual(gen.family, "arena")
        self.assertIn(gen.difficulty, MULTI_KEYS)
        self.assertIn(gen.motif, MOTIFS)
        self.assertIn(gen.motif_title, MOTIF_TITLES.values())
        self.assertEqual(gen.instant_wins, ())
        self.assertGreaterEqual(gen.masks, 3)
        self.assertEqual(gen.action_trace[-1], "exit")
        self.assertIn("mask", gen.action_trace)
        self.assertTrue("blast" in gen.action_trace or "field" in gen.action_trace)
        self.assertGreater(gen.min_moves, gen.logical_actions)
        pushes = analyze_object_pushes(gen.rows, gen.solution)
        self.assertIsInstance(pushes, ObjectPushAnalysis)
        self.assertEqual(gen.pushes, pushes.direct_pushes)
        self.assertEqual(gen.max_object_pushes, pushes.max_one_object)
        self.assertEqual(gen.doll_pushes, pushes.doll_pushes)
        obj_tags = [t for t in gen.action_trace if t.startswith(("push:", "fall:", "run:"))]
        kinds = {t.split(":")[1] for t in obj_tags}
        self.assertEqual(gen.object_kinds, len(kinds))
        self.assertLessEqual(pushes.distinct_kinds, gen.object_kinds)
        blasts = sum(1 for t in gen.action_trace if t == "blast")
        fields = sum(1 for t in gen.action_trace if t == "field")
        branch = analyze_branches(gen.rows, gen.solution)
        self.assertIsInstance(branch, BranchAnalysis)
        self.assertEqual(branch.decisions, gen.decisions)
        self.assertEqual(branch.trap_decisions, gen.trap_decisions)
        self.assertEqual(branch.trap_branches, gen.traps)
        self.assertEqual(branch.winnable_branches, gen.winnable_branches)
        events = analyze_first_events(gen.rows, check_win=False)
        self.assertIsNotNone(events)
        self.assertEqual(events["object_events"], gen.first_events)

        # Difficulty floors: every card is a real multi-stage contraption.
        features = int(gen.doll_pushes > 0) + int(blasts > 0) + int(fields > 0)
        if gen.difficulty == "easy":
            self.assertGreaterEqual(gen.logical_actions, 8)
            self.assertGreaterEqual(gen.masks, 3)
            self.assertGreaterEqual(gen.pushes, 2)
            self.assertGreaterEqual(gen.max_object_pushes, 2)
            self.assertGreaterEqual(gen.object_kinds, 2)
            self.assertGreaterEqual(gen.decisions, 8)
            self.assertGreaterEqual(gen.trap_decisions, 6)
            self.assertGreaterEqual(gen.traps, 12)
        elif gen.difficulty == "medium":
            self.assertGreaterEqual(gen.logical_actions, 9)
            self.assertGreaterEqual(gen.masks, 3)
            self.assertGreaterEqual(gen.pushes, 2)
            self.assertGreaterEqual(gen.max_object_pushes, 2)
            self.assertGreaterEqual(gen.object_kinds, 2)
            self.assertGreaterEqual(gen.decisions, 9)
            self.assertGreaterEqual(gen.trap_decisions, 7)
            self.assertGreaterEqual(gen.traps, 15)
        elif gen.difficulty == "hard":
            self.assertGreaterEqual(gen.logical_actions, 10)
            self.assertGreaterEqual(gen.masks, 3)
            self.assertGreaterEqual(gen.pushes, 3)
            self.assertGreaterEqual(gen.max_object_pushes, 2)
            self.assertGreaterEqual(gen.object_kinds, 2)
            self.assertGreaterEqual(features, 1)
            self.assertGreaterEqual(gen.decisions, 10)
            self.assertGreaterEqual(gen.trap_decisions, 8)
            self.assertGreaterEqual(gen.traps, 18)
        elif gen.difficulty == "expert":
            self.assertGreaterEqual(gen.logical_actions, 11)
            self.assertGreaterEqual(gen.masks, 3)
            self.assertGreaterEqual(gen.pushes, 3)
            self.assertGreaterEqual(gen.max_object_pushes, 2)
            self.assertGreaterEqual(gen.object_kinds, 2)
            self.assertGreaterEqual(features, 2)
            self.assertGreaterEqual(gen.decisions, 11)
            self.assertGreaterEqual(gen.trap_decisions, 7)
            self.assertGreaterEqual(gen.traps, 22)

        # Compact room/rooms inside the 32x32 field; exit is unreachable by
        # plain walking (a shot/field sequence must open the path).
        non_wall = [(x, y) for y, row in enumerate(gen.rows)
                    for x, ch in enumerate(row) if ch not in "#" and ch != "A"]
        xs = [x for x, _ in non_wall]
        ys = [y for _, y in non_wall]
        self.assertLessEqual(max(xs) - min(xs) + 1, 20)
        self.assertLessEqual(max(ys) - min(ys) + 1, 12)
        self.assertGreaterEqual(len(non_wall), 35)
        self.assertLessEqual(len(non_wall), 200)
        exits = _find(gen.rows, "G")
        self.assertEqual(len(exits), 1)
        g = exits[0]
        b = _find(gen.rows, "B")[0]
        self.assertNotIn(g, _static_reach(gen.rows, b))
        self.assertEqual(len(_find(gen.rows, "A")), 1)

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
                self.assert_verified(gen)

    def test_study_custom_title_is_kept(self):
        gen = generate_level("study", seed=5, title="My Study")
        self.assertEqual(gen.title, "My Study")

    # ------------------------------------------------------------- difficulties
    def test_each_difficulty_meets_its_search_thresholds(self):
        for key in MULTI_KEYS:
            for seed in (0, 1):
                with self.subTest(difficulty=key, seed=seed):
                    gen = _gen(key, seed)
                    self.assertEqual(gen.difficulty, key)
                    self.assertEqual(gen.family, "arena")
                    self.assert_verified(gen)

    def test_difficulty_floors_raise_with_level(self):
        easy = _gen("easy", 0)
        medium = _gen("medium", 0)
        hard = _gen("hard", 0)
        expert = _gen("expert", 0)
        self.assertLessEqual(DIFFICULTIES["easy"].min_actions,
                             DIFFICULTIES["expert"].min_actions)
        self.assertLessEqual(easy.traps, expert.traps)
        self.assertLessEqual(easy.decisions, expert.decisions)
        self.assertLessEqual(medium.traps, hard.traps + 1000)
        self.assertGreaterEqual(hard.masks, 3)
        self.assertGreaterEqual(expert.masks, 3)
        self.assertGreaterEqual(expert.decisions, 11)
        self.assertGreaterEqual(expert.traps, 22)

    # -------------------------------------------------------------- diversity
    def test_pack_cycles_all_five_room_families(self):
        pack = _pack(5, "easy", 11)
        self.assertEqual(len(pack), 5)
        motifs = [g.motif for g in pack]
        self.assertEqual(set(motifs), set(MOTIFS))
        self.assertEqual(len(set(motifs)), 5)
        self.assertEqual(len({g.rows for g in pack}), 5)
        self.assertGreaterEqual(len({g.logical_actions for g in pack}), 3)
        self.assertGreaterEqual(len({g.pushes for g in pack}), 3)
        for gen in pack:
            self.assert_verified(gen)

    def test_mixed_pack_has_distinct_arena_families(self):
        pack = _pack(8, "mixed", 42)
        arenas = [g for g in pack if g.family == "arena"]
        self.assertEqual(len(arenas), 5)
        self.assertEqual({g.motif for g in arenas}, set(MOTIFS))
        self.assertEqual([i for i, g in enumerate(pack) if g.family == "study"],
                         [0, 3, 6])
        self.assertEqual(pack[1].difficulty, "easy")
        self.assertEqual(pack[2].difficulty, "easy")
        self.assertEqual(pack[4].difficulty, "medium")
        self.assertEqual(pack[5].difficulty, "medium")
        self.assertEqual(pack[7].difficulty, "hard")
        for gen in pack:
            self.assert_verified(gen)
        levels = levels_of(pack)
        self.assertEqual([lv.number for lv in levels], list(range(1, 9)))
        self.assertTrue(all(isinstance(lv, Level) for lv in levels))
        self.assertEqual([lv.rows for lv in levels], [g.rows for g in pack])

    def test_mechanism_really_uses_multiple_objects_and_pushes(self):
        # The stack-gate family alone already needs fish, chickens, masks,
        # fields and repeated moves; the combo families add doll/blasts.
        pack = _pack(5, "easy", 11)
        any_doll = any(g.doll_pushes > 0 for g in pack)
        any_blast = any("blast" in g.action_trace for g in pack)
        any_fields = any("field" in g.action_trace for g in pack)
        self.assertTrue(any_doll)
        self.assertTrue(any_blast)
        self.assertTrue(any_fields)
        for gen in pack:
            self.assertGreaterEqual(gen.max_object_pushes, 2)
            self.assertGreaterEqual(gen.object_kinds, 2)
            self.assertGreaterEqual(gen.traps, 12)

    # ------------------------------------------------------------- pack / api
    def test_bfs_reproduces_the_reported_minimum(self):
        for key, seed in (("easy", 0), ("medium", 0), ("hard", 0), ("expert", 0)):
            gen = _gen(key, seed)
            again = solve(gen.rows, max_states=500000, max_depth=260)
            self.assertTrue(again.solved)
            self.assertEqual(again.min_moves, gen.min_moves)
            self.assertEqual(again.solution, gen.solution)
            self.assertEqual(again.instant_wins, ())

    def test_single_mixed_seed_returns_a_verified_map(self):
        for seed in range(2):
            with self.subTest(seed=seed):
                gen = _gen("mixed", seed)
                self.assert_verified(gen)

    def test_same_seed_is_deterministic_and_seeds_differ(self):
        a = _gen("medium", 0)
        b = _gen("medium", 0)
        c = _gen("medium", 1)
        self.assertEqual(a.rows, b.rows)
        self.assertEqual(a.solution, b.solution)
        self.assertEqual(a.title, b.title)
        self.assertEqual(a.family, b.family)
        self.assertEqual(a.motif, b.motif)
        self.assertEqual(a.action_trace, b.action_trace)
        self.assertEqual(a.logical_actions, b.logical_actions)
        self.assertEqual(a.decisions, b.decisions)
        self.assertEqual(a.traps, b.traps)
        self.assertEqual(a.pushes, b.pushes)
        self.assertEqual(a.max_object_pushes, b.max_object_pushes)
        self.assertEqual(a.doll_pushes, b.doll_pushes)
        self.assertEqual(a.object_kinds, b.object_kinds)
        self.assertEqual(a.first_events, b.first_events)
        self.assertNotEqual(a.rows, c.rows)

        pa = _pack(4, "mixed", 77)
        pb = _pack(4, "mixed", 77)
        self.assertEqual([g.rows for g in pa], [g.rows for g in pb])
        self.assertEqual([g.title for g in pa], [g.title for g in pb])
        self.assertEqual([g.motif for g in pa], [g.motif for g in pb])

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
        self.assertEqual(pack[0].family, "study")
        pack = _pack(2, 4, 9)          # index 4 == "hard"
        for gen in pack:
            self.assertEqual(gen.difficulty, "hard")
            self.assertEqual(gen.family, "arena")
            self.assert_verified(gen)

    def test_descriptions_and_titles(self):
        for key in DIFFICULTY_ORDER:
            text = describe_difficulty(key)
            self.assertIn(DIFFICULTIES[key].title, text)
            self.assertIn(DIFFICULTIES[key].description, text)
        for family, title in FAMILY_TITLES.items():
            self.assertTrue(title)
        for motif, title in MOTIF_TITLES.items():
            self.assertTrue(title)
        gen = generate_level("easy", seed=3, title="Fixed")
        self.assertEqual(gen.title, "Fixed")
        self.assertIn("Fixed", gen.summary())
        self.assertIn(gen.motif_title, gen.summary())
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

    def test_object_push_analysis_counts_same_object_repeatedly(self):
        # Same fish is pushed twice along the bottom border: one concrete
        # object, two presses, not two different objects.
        rows = room((4, 4, 14, 14), {(5, 14): "B", (6, 14): "s", (13, 4): "A"})
        info = analyze_object_pushes(rows, (RIGHT, RIGHT))
        self.assertEqual(info.direct_pushes, 2)
        self.assertEqual(info.max_one_object, 2)
        self.assertEqual(info.objects_pushed_multiple, 1)
        self.assertEqual(info.pushes_by_kind, (("s", 2),))
        self.assertEqual(info.distinct_kinds, 1)

    def test_generated_traces_use_known_action_tags(self):
        known_plain = {"blast", "field", "mask", "swap", "exit", "teleport", "switch", "death"}
        known_objects = {"s", "c", "b", "p", "d"}
        for key in ("medium", "hard", "expert"):
            gen = _gen(key, 0)
            for tag in gen.action_trace:
                if tag in known_plain:
                    continue
                verb, _, obj = tag.partition(":")
                self.assertIn(verb, {"push", "fall", "run"}, tag)
                self.assertIn(obj, known_objects, tag)
            self.assertNotIn("fall:d", gen.action_trace)


if __name__ == "__main__":
    unittest.main()
