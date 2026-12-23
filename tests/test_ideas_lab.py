"""Tests for the independent-mechanism ideas prototype."""

from __future__ import annotations

import unittest

from xorclone.ideas_lab import (
    MECHANISMS,
    _derived_search_seed,
    build_example,
    combine_parallel,
    export_pack,
    export_showcase,
    generate_verified_compositions,
    plan_combinations,
    verify_all,
    verify_combined,
    verify_example,
)
from xorclone.generator import analyze_solution
from xorclone.levelkit import gravity_support_errors, load_map_file, validate_rows
from xorclone.solver import apply_solution, solve
from xorclone.engine import STATUS_WON


class TestIdeasLab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = verify_all()

    def test_all_mechanisms_verified_and_distinct(self):
        self.assertGreaterEqual(len(MECHANISMS), 6)
        self.assertEqual(set(self.reports), set(MECHANISMS))
        for key, report in self.reports.items():
            with self.subTest(key=key):
                rows = build_example(key)
                v = validate_rows(rows, check_gravity=True)
                self.assertTrue(v.ok, v.errors)
                self.assertEqual(gravity_support_errors(rows), [])
                res = solve(rows, max_states=300000, max_depth=220)
                self.assertTrue(res.solved)
                self.assertEqual(res.min_moves, report.moves)
                self.assertEqual(apply_solution(rows, res.solution).status, STATUS_WON)
                self.assertGreaterEqual(report.masks, 1)
                self.assertTrue(report.trace)
                self.assertEqual(report.trace[-1], "exit")
                self.assertIsInstance(report.causal_edges, tuple)
                self.assertGreaterEqual(len(report.causal_edges), 3)
        # No two mechanisms share the same causal graph or exact action trace.
        self.assertEqual(len({r.causal_edges for r in self.reports.values()}),
                         len(self.reports))
        self.assertEqual(len({r.trace for r in self.reports.values()}),
                         len(self.reports))
        self.assertGreaterEqual(sum(1 for r in self.reports.values() if r.traps > 0), 5)

    def test_examples_are_not_same_room(self):
        rows_set = {build_example(key) for key in MECHANISMS}
        self.assertEqual(len(rows_set), len(MECHANISMS))
        # Every mechanism lands in a compact local area, not a fullboard map.
        for key in MECHANISMS:
            rows = build_example(key)
            nonwall = [(x, y) for y, row in enumerate(rows)
                       for x, ch in enumerate(row)
                       if ch not in "#" and (x, y) != (28, 28)]
            xs = [x for x, _ in nonwall]
            ys = [y for _, y in nonwall]
            self.assertLessEqual(max(xs) - min(xs) + 1, 22)
            self.assertLessEqual(max(ys) - min(ys) + 1, 16)
        # Only one mechanism is a dual-shield split.
        self.assertEqual([k for k, m in MECHANISMS.items() if m.dual_shield],
                         ["two_shields"])

    def test_causal_graph_plans_are_novel(self):
        p2 = plan_combinations(2, topology="parallel", seed=0, limit=100)
        p3 = plan_combinations(3, topology="parallel", seed=0, limit=100)
        chain2 = plan_combinations(2, topology="chain", seed=0, limit=100)
        self.assertEqual(len(p2), 21)
        self.assertEqual(len(p3), 35)
        self.assertEqual(len({p.signature for p in p2}), len(p2))
        self.assertEqual(len({p.signature for p in p3}), len(p3))
        # Parallel is unordered; chain distinguishes order.
        self.assertEqual({p.mechanisms for p in p2},
                         {tuple(sorted(p.mechanisms)) for p in p2})
        self.assertGreater(len({p.signature for p in chain2}), len(p2))
        with self.assertRaises(ValueError):
            plan_combinations(4)
        with self.assertRaises(ValueError):
            plan_combinations(2, topology="unknown")

    def test_actual_two_room_composition_is_solvable(self):
        rep = verify_combined("chicken_stage", "vfield_gate", max_states=150000)
        self.assertIsNotNone(rep)
        rows = combine_parallel("chicken_stage", "vfield_gate")
        self.assertTrue(validate_rows(rows, check_gravity=True).ok)
        self.assertEqual(gravity_support_errors(rows), [])
        self.assertEqual(rep["masks"], 3)
        self.assertGreaterEqual(rep["actions"], 8)
        res = solve(rows, max_states=150000, max_depth=260)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, rep["moves"])
        self.assertEqual(apply_solution(rows, res.solution).status, STATUS_WON)
        with self.assertRaises(ValueError):
            combine_parallel("two_shields", "teleport_unlock")

    def test_showcase_exports_strong_synthesized_rooms(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            out = export_showcase(Path(tmp) / "strong.json", seed=0,
                                  field_count=1, doll_count=1)
            loaded = load_map_file(out)
            self.assertEqual(len(loaded), 3)
            self.assertEqual([lv.number for lv in loaded], [1, 2, 3])
            self.assertTrue(loaded[0].title.startswith("Эстафета · Телепорт"))
            self.assertTrue(loaded[1].title.startswith("Полевая контрапция"))
            self.assertTrue(loaded[2].title.startswith("Кукольная контрапция"))
            self.assertEqual(len({lv.rows for lv in loaded}), 3)
        for lv in loaded:
            self.assertTrue(validate_rows(lv.rows, check_gravity=True).ok)
            self.assertEqual(gravity_support_errors(lv.rows), [])
            res = solve(lv.rows, max_states=100000, max_depth=240)
            self.assertTrue(res.solved, lv.title)
            self.assertEqual(apply_solution(lv.rows, res.solution).status,
                             STATUS_WON)
            an = analyze_solution(lv.rows, res.solution)
            self.assertGreaterEqual(an.logical_actions, 8, lv.title)
        self.assertEqual(
            len({tuple(analyze_solution(lv.rows, solve(
                lv.rows, max_states=100000, max_depth=240).solution).actions)
                for lv in loaded}), 3)

    def test_showcase_derived_streams_differ(self):
        seeds = {_derived_search_seed(s, 1, a)
                 for s in range(4) for a in range(3)}
        self.assertEqual(len(seeds), 12)

    def test_export_pack_is_loadable_and_playable(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            out = export_pack(Path(tmp) / "ideas.json", combo_limit=2, seed=1)
            loaded = load_map_file(out)
            self.assertEqual(len(loaded), len(MECHANISMS) + 2)
            self.assertEqual([lv.number for lv in loaded],
                             list(range(1, len(loaded) + 1)))
            for lv in loaded:
                self.assertTrue(validate_rows(lv.rows, check_gravity=True).ok)
                self.assertIn("Идея" if "[" in lv.title and "Связка" not in lv.title
                              else "Связка", lv.title)

    def test_verified_composition_generator_returns_distinct_plans(self):
        comps = generate_verified_compositions(limit=3, seed=1,
                                               max_states=150000)
        self.assertGreaterEqual(len(comps), 3)
        self.assertEqual(len({c["signature"] for c in comps}), len(comps))
        for comp in comps:
            rows = comp["rows"]
            self.assertTrue(validate_rows(rows, check_gravity=True).ok)
            self.assertEqual(apply_solution(rows, solve(
                rows, max_states=150000, max_depth=260).solution).status,
                STATUS_WON)


if __name__ == "__main__":
    unittest.main()
