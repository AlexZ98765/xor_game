"""Tests for the exact breadth-first solver."""

from __future__ import annotations

import unittest

from tests.helpers import room
from xorclone.engine import LEFT, RIGHT, STATUS_PLAYING, STATUS_WON, GameState
from xorclone.solver import (
    SWAP,
    apply_solution,
    instant_wins,
    min_moves,
    parse_solution,
    solve,
)

MICRO_ROWS = room((4, 4, 8, 8), {(4, 5): "A", (5, 5): "m", (6, 5): "G", (4, 7): "B"})
STUDY_ROWS = room((4, 4, 8, 8), {(4, 5): "A", (5, 5): "G", (4, 7): "B"})
# Magus (A) must collect a mask and reach the exit; Questor (B) is elsewhere.
DUO_ROWS = room((4, 4, 14, 14), {
    (5, 5): "A", (6, 5): "m", (7, 5): "G",
    (10, 10): "B", (11, 10): "m", (9, 10): "G",
})
# The exit is sealed in a one-tile chamber: no reachable route exists.
UNSOLVABLE_ROWS = room((4, 4, 8, 8), {
    (4, 5): "A", (4, 7): "B", (6, 5): "G",
    (5, 5): "#", (7, 5): "#", (6, 4): "#", (6, 6): "#",
})


class TestSolver(unittest.TestCase):
    def test_shortest_solution_and_move_count(self):
        res = solve(MICRO_ROWS)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, 2)
        self.assertEqual(res.solution, (RIGHT, RIGHT))
        self.assertEqual(res.instant_wins, ())
        self.assertEqual(res.solution_text(), "→ →")
        self.assertEqual(res.solution_text(arrows=False), "R R")
        final = apply_solution(MICRO_ROWS, res.solution)
        self.assertEqual(final.status, STATUS_WON)
        self.assertEqual(min_moves(MICRO_ROWS), 2)

    def test_study_has_single_instant_win(self):
        res = solve(STUDY_ROWS)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, 1)
        self.assertEqual(res.solution, (RIGHT,))
        self.assertEqual(res.instant_wins, (RIGHT,))
        self.assertEqual(instant_wins(STUDY_ROWS), (RIGHT,))
        self.assertIsInstance(res.states, int)
        self.assertGreaterEqual(res.states, 1)

    def test_unsolvable_map_is_detected(self):
        res = solve(UNSOLVABLE_ROWS)
        self.assertFalse(res.solved)
        self.assertIsNone(res.min_moves)
        self.assertEqual(res.solution, ())
        self.assertIsNone(min_moves(UNSOLVABLE_ROWS))

    def test_solution_needs_and_uses_swap(self):
        res = solve(DUO_ROWS)
        self.assertTrue(res.solved)
        self.assertIn(SWAP, res.solution)
        self.assertEqual(len(res.solution), res.min_moves)
        final = apply_solution(DUO_ROWS, res.solution)
        self.assertEqual(final.status, STATUS_WON)
        self.assertEqual(final.masks_left(), 0)

    def test_parse_solution_letters(self):
        actions = parse_solution("R R S L U D")
        self.assertEqual(actions[:3], (RIGHT, RIGHT, SWAP))
        self.assertEqual(len(actions), 6)
        self.assertEqual(parse_solution(""), ())

    def test_solver_does_not_mutate_input_state(self):
        st = GameState(MICRO_ROWS)
        before = st.to_rows()
        res = solve(st)
        self.assertTrue(res.solved)
        self.assertEqual(st.to_rows(), before)
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.status, STATUS_PLAYING)

    def test_max_depth_limit_marks_exhausted(self):
        res = solve(MICRO_ROWS, max_depth=1)
        self.assertFalse(res.solved)
        self.assertTrue(res.exhausted)

    def test_solver_uses_lever_and_lever_gate(self):
        # A sits behind B in the one-cell corridor; B must toggle the lever and
        # pass through the gate to collect the mask and reach the exit.
        rows = room((2, 5, 8, 5), {
            (2, 5): "B", (3, 5): "A", (4, 5): "L", (6, 5): "n",
            (7, 5): "m", (8, 5): "G",
        })
        res = solve(rows)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, 5)
        final = apply_solution(rows, res.solution)
        self.assertEqual(final.status, STATUS_WON)
        self.assertTrue(final.lever_on)
        # The lever bit belongs to the BFS state key.
        from xorclone.solver import _state_key

        st = GameState(rows)
        before = _state_key(st)
        st.do_move(RIGHT)
        self.assertNotEqual(_state_key(st), before)

    def test_solver_uses_pressure_plate_and_both_shields(self):
        rows = room((4, 5, 8, 5), {
            (4, 5): "A", (5, 5): "o", (6, 5): "B", (7, 5): "N", (8, 5): "G",
        })
        res = solve(rows)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, 4)
        self.assertIn(SWAP, res.solution)
        final = apply_solution(rows, res.solution)
        self.assertEqual(final.status, STATUS_WON)
        # Without the plate the gate stays closed: the exit is unreachable.
        closed_rows = room((3, 5, 8, 5), {
            (3, 5): "A", (4, 5): "B", (7, 5): "N", (8, 5): "G",
        })
        self.assertFalse(solve(closed_rows).solved)


    def test_solver_uses_matching_device_id_groups(self):
        from xorclone.maps import LevelSettings
        from xorclone.solver import _state_key

        rows = room((2, 5, 8, 5), {
            (2, 5): "A", (3, 5): "L", (5, 5): "n",
            (6, 5): "m", (7, 5): "G", (8, 5): "B",
        })
        settings = LevelSettings(device_ids=((3, 5, 3), (5, 5, 3)))
        start = GameState(rows, settings=settings)
        res = solve(start)
        self.assertTrue(res.solved)
        self.assertEqual(res.min_moves, 5)
        final = start.clone()
        for action in res.solution:
            if action == SWAP:
                final.swap()
            else:
                final.do_move(action)
        self.assertEqual(final.status, STATUS_WON)
        self.assertFalse(final.lever_on)
        self.assertTrue(final.lever_state_at(3, 5))

        before = _state_key(start)
        start.do_move(RIGHT)
        self.assertNotEqual(_state_key(start), before)

        # A gate with default ID 0 stays shut for the ID 3 lever.
        mismatched = LevelSettings(device_ids=((3, 5, 3),))
        self.assertFalse(solve(GameState(rows, settings=mismatched)).solved)


if __name__ == "__main__":
    unittest.main()
