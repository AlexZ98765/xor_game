"""Rules engine tests: synthetic micro-levels plus real-level replays."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.helpers import make_rows, room
from xorclone.engine import (
    DOWN,
    H_BOMB,
    ICON_TO_CHAR,
    LEFT,
    PLAYER0,
    RIGHT,
    SPACE,
    STATUS_DEAD,
    STATUS_OUT_OF_MOVES,
    STATUS_PLAYING,
    STATUS_WON,
    UP,
    GameState,
)

SOLUTIONS_PATH = Path(__file__).parent / "data" / "solutions.json"


def char_at(state: GameState, x: int, y: int) -> str:
    return ICON_TO_CHAR[state.icon_at(x, y)]


def replay(state: GameState, keys: str) -> None:
    dirs = {"U": UP, "D": DOWN, "L": LEFT, "R": RIGHT}
    for ch in keys:
        if ch == ".":
            break
        if ch == "x":
            state.swap()
        elif ch in dirs:
            state.do_move(dirs[ch])
        if state.status != STATUS_PLAYING:
            break


class TestStepAndUndo(unittest.TestCase):
    def test_plain_step_costs_one_move(self):
        st = GameState(room(placements={(6, 6): "B", (2, 2): "A"}))
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.cur, 0)
        self.assertEqual(st.moves_used, 0)
        self.assertFalse(st.can_undo)

        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (7, 6))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.icon_at(6, 6), SPACE)
        self.assertIn(("move", PLAYER0, 6, 6, 7, 6), st.events)
        self.assertTrue(st.can_undo)

    def test_blocked_move_is_free_and_records_nothing(self):
        st = GameState(room(placements={(4, 5): "B", (2, 2): "A"}))
        st.do_move(LEFT)  # (3, 5) is the wall surrounding the room
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.events, [])
        self.assertFalse(st.can_undo)

    def test_undo_restores_position_and_move_counter(self):
        st = GameState(room(placements={(6, 6): "B", (2, 2): "A"}))
        rows0 = st.to_rows()
        st.do_move(RIGHT)
        st.do_move(DOWN)
        self.assertEqual(st.moves_used, 2)
        self.assertTrue(st.undo())
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.active_pos(), (7, 6))
        self.assertEqual(st.events, [("undo",)])
        self.assertTrue(st.undo())
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.to_rows(), rows0)
        self.assertFalse(st.undo())

    def test_undo_after_fatal_state(self):
        st = GameState(room(placements={(6, 6): "B", (2, 2): "A"}), max_moves=1)
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_OUT_OF_MOVES)
        self.assertTrue(st.can_undo)
        self.assertTrue(st.undo())
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.active_pos(), (6, 6))

    def test_swap_costs_a_move_and_can_be_undone(self):
        st = GameState(room(placements={(5, 5): "B", (8, 8): "A"}))
        self.assertTrue(st.swap())
        self.assertEqual(st.cur, 1)
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.events, [("swap", 1)])
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (8, 9))
        self.assertEqual(st.moves_used, 2)
        self.assertTrue(st.undo())
        self.assertEqual(st.cur, 1)
        self.assertEqual(st.active_pos(), (8, 8))
        self.assertTrue(st.undo())
        self.assertEqual(st.cur, 0)
        self.assertEqual(st.moves_used, 0)

    def test_cannot_swap_to_dead_shield(self):
        st = GameState(make_rows(open_rects=((4, 4, 14, 14),), placements={
            (10, 10): "B", (7, 10): "A", (11, 10): "c",
        }))
        st.do_move(UP)  # moving up frees the row so the chicken runs left over A
        self.assertEqual(st.alive, [True, False])
        self.assertEqual(st.cur, 0)
        self.assertEqual(st.status, STATUS_PLAYING)
        used = st.moves_used
        self.assertFalse(st.swap())
        self.assertEqual(st.cur, 0)
        self.assertEqual(st.moves_used, used)


class TestPickupsAndExit(unittest.TestCase):
    def test_masks_and_locked_exit(self):
        st = GameState(room((4, 4, 8, 8), {(5, 5): "B", (6, 5): "G", (5, 6): "m", (2, 2): "A"}))
        self.assertEqual(st.mask_total, 1)
        self.assertEqual(st.masks_collected, 0)

        # The exit does not open while a mask is still on the board.
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.events, [])
        self.assertFalse(st.can_undo)

        st.do_move(DOWN)  # collect the mask
        self.assertEqual(st.masks_collected, 1)
        self.assertEqual(st.masks_left(), 0)
        self.assertEqual(char_at(st, 5, 6), "B")  # the shield took the mask's place
        self.assertIn(("collect", "mask", 5, 6), st.events)
        self.assertEqual(st.moves_used, 1)

        st.do_move(RIGHT)
        st.do_move(UP)  # step onto the now-open exit
        self.assertEqual(st.status, STATUS_WON)
        self.assertEqual(st.moves_used, 3)
        self.assertEqual(st.events[-1], ("won", 0, 6, 6, 6, 5, UP))
        self.assertFalse(st.can_undo)
        self.assertFalse(st.undo())
        self.assertEqual(st.status, STATUS_WON)

    def test_two_masks_then_exit(self):
        st = GameState(room(placements={
            (5, 5): "B", (6, 5): "m", (7, 5): "m", (8, 5): "G", (2, 2): "A",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.masks_collected, st.moves_used), (1, 1))
        st.do_move(RIGHT)
        self.assertEqual((st.masks_collected, st.moves_used), (2, 2))
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_WON)
        self.assertEqual(st.moves_used, 3)

    def test_map_pieces_set_bits_in_scan_order(self):
        st = GameState(room(placements={
            (5, 5): "B", (6, 5): "t", (7, 5): "t", (8, 5): "t", (9, 5): "t", (2, 2): "A",
        }))
        self.assertEqual(st.have_map, 0)
        seen = []
        for _ in range(4):
            st.do_move(RIGHT)
            self.assertEqual(st.mask_total, 0)  # map pieces are not masks
            seen.append(st.have_map)
        self.assertEqual(seen, [0b0001, 0b0011, 0b0111, 0b1111])

    def test_wall_switch_toggles_visibility_only(self):
        st = GameState(room(placements={(5, 5): "B", (6, 5): "x", (2, 2): "A"}))
        self.assertTrue(st.wall_vis)
        st.do_move(RIGHT)
        self.assertFalse(st.wall_vis)
        self.assertIn(("toggle", False, 6, 5), st.events)
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertEqual(st.mask_total, 0)
        # walls stay solid in ghost mode
        st.do_move(UP)   # (6, 4) is floor
        st.do_move(UP)   # (6, 3) is the wall above the room: blocked
        self.assertEqual(st.active_pos(), (6, 4))
        self.assertEqual(st.moves_used, 2)
        self.assertFalse(st.wall_vis)
        self.assertTrue(st.undo())
        self.assertTrue(st.undo())
        self.assertTrue(st.wall_vis)
        self.assertEqual(st.active_pos(), (5, 5))


class TestGravityAndObjects(unittest.TestCase):
    def test_fish_falls_to_the_floor_when_player_steps_away(self):
        st = GameState(room(placements={(10, 10): "B", (10, 9): "s", (2, 2): "A"}))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (11, 10))
        self.assertEqual(char_at(st, 10, 14), "s")
        self.assertEqual(char_at(st, 10, 10), ".")
        self.assertEqual(st.moves_used, 1)

    def test_chicken_runs_left_and_kills_a_shield(self):
        st = GameState(room(placements={(10, 10): "B", (7, 10): "A", (11, 10): "c"}))
        st.do_move(UP)
        self.assertEqual(st.alive, [True, False])
        self.assertIsNone(st.player_pos(1))
        # the chicken keeps running left until it reaches the wall
        self.assertEqual(char_at(st, 4, 10), "c")
        deaths = [e for e in st.events if e[0] == "death"]
        self.assertEqual(deaths, [("death", 1, 7, 10)])
        self.assertEqual(st.status, STATUS_PLAYING)

    def test_doll_slides_until_blocked(self):
        st = GameState(room(placements={(6, 10): "B", (7, 10): "d", (2, 2): "A"}))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (7, 10))
        self.assertEqual(char_at(st, 14, 10), "d")
        self.assertEqual(char_at(st, 8, 10), ".")
        self.assertEqual(st.moves_used, 1)
        # the doll cannot be pushed further than one cell in one go
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (8, 10))
        self.assertEqual(char_at(st, 14, 10), "d")
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 14, 10), "d")
        self.assertEqual(st.active_pos(), (7, 10))

    def test_h_bomb_falls_onto_bomb_and_explodes(self):
        st = GameState(room(placements={
            (10, 10): "B", (10, 9): "b", (10, 12): "b", (11, 12): "m", (2, 2): "A",
        }))
        st.do_move(RIGHT)
        names = [e[0] for e in st.events]
        self.assertIn("explode", names)
        self.assertIn("mask_destroyed", names)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual((explode[1], explode[2], explode[3]), (H_BOMB, 10, 12))
        destroyed = {(x, y): icon for x, y, icon in explode[4]}
        self.assertEqual(destroyed[(10, 12)], H_BOMB)
        self.assertEqual(st.icon_at(11, 12), SPACE)
        self.assertEqual(st.icon_at(10, 12), SPACE)
        self.assertEqual(st.icon_at(10, 11), SPACE)
        self.assertEqual((11, 10), st.active_pos())
        self.assertEqual(st.status, STATUS_PLAYING)
        # the only mask was vaporised: it can no longer be collected
        self.assertEqual(st.masks_left(), 1)
        self.assertNotIn("m", "".join(st.to_rows()))

    def test_fields_filter_by_direction(self):
        # green H-field: horizontal pass, vertical block
        st = GameState(room(placements={(5, 5): "B", (6, 5): "g", (5, 6): "g", (2, 2): "A"}))
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 0)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertEqual(st.moves_used, 1)

        # cyan V-field: vertical pass, horizontal block
        st = GameState(room(placements={(5, 5): "B", (6, 5): "w", (5, 6): "w", (2, 2): "A"}))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 0)
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (5, 6))
        self.assertEqual(st.moves_used, 1)

    def test_teleport_pair_moves_shield_next_to_partner_pad(self):
        st = GameState(room(placements={
            (5, 6): "B", (6, 6): "T", (10, 6): "T", (2, 2): "A",
        }))
        st.do_move(RIGHT)  # steps onto the entry pad at (6, 6)
        self.assertEqual(st.active_pos(), (11, 6))
        self.assertEqual(char_at(st, 6, 6), "T")
        self.assertEqual(char_at(st, 10, 6), "T")
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.events[-1], ("teleport", PLAYER0, 5, 6, 11, 6))
        self.assertEqual(st.status, STATUS_PLAYING)


class TestLimitsAndValidation(unittest.TestCase):
    def test_out_of_moves_and_undo(self):
        st = GameState(room(placements={(5, 5): "B", (2, 2): "A"}), max_moves=1)
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_OUT_OF_MOVES)
        self.assertEqual(st.moves_remaining, 0)
        self.assertEqual(st.moves_used, 1)
        self.assertIn(("out_of_moves",), st.events)

        # No further action is possible until undo.
        st.do_move(UP)
        self.assertEqual(st.status, STATUS_OUT_OF_MOVES)
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertFalse(st.swap())

        self.assertTrue(st.undo())
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.moves_remaining, 1)

    def test_constructor_validation(self):
        with self.assertRaises(ValueError):
            GameState(("###",))
        with self.assertRaises(ValueError):
            GameState(make_rows(placements={(5, 5): "B"}))
        good = make_rows(placements={(5, 5): "B", (6, 6): "A"})
        bad_row = list(good)
        bad_row[3] = "#" * 31 + "?"
        with self.assertRaises(ValueError):
            GameState(bad_row)

    def test_clone_is_independent(self):
        st = GameState(room(placements={(6, 6): "B", (3, 3): "A"}))
        st.do_move(RIGHT)
        copy = st.clone()
        self.assertEqual(copy.to_rows(), st.to_rows())
        self.assertEqual(copy.moves_used, st.moves_used)
        copy.do_move(DOWN)
        self.assertNotEqual(copy.active_pos(), st.active_pos())
        self.assertTrue(st.undo())
        self.assertEqual(copy.moves_used, 2)
        self.assertEqual(st.moves_used, 0)


SOLVABLE_LEVELS = (1, 2, 3, 5, 6, 7, 11, 13)


@unittest.skipUnless(SOLUTIONS_PATH.is_file(), "RZX solution data is not available")
class TestRealLevelReplays(unittest.TestCase):
    """Replay reference key sequences against the real maps from XOR.png."""

    @classmethod
    def setUpClass(cls):
        from xorclone.maps import embedded_levels, extract_levels

        try:
            cls.levels = extract_levels()
        except Exception:
            # The embedded dictionary is generated from XOR.png, so the replay
            # can run even when the sheet is not next to the project.
            cls.levels = embedded_levels()
        cls.solutions = json.loads(SOLUTIONS_PATH.read_text(encoding="utf-8"))

    def _replay(self, number: int) -> GameState:
        st = GameState(self.levels[number - 1].rows)
        replay(st, self.solutions[str(number)])
        return st

    def test_reference_runs_win_on_expected_levels(self):
        for number in SOLVABLE_LEVELS:
            with self.subTest(level=number):
                st = self._replay(number)
                self.assertEqual(st.status, STATUS_WON)
                self.assertEqual(st.masks_collected, st.mask_total)
                self.assertFalse(st.can_undo)
                self.assertLessEqual(st.moves_used, GameState.MAX_MOVES)

    def test_reference_run_on_level_1_keeps_all_masks(self):
        st = self._replay(1)
        self.assertEqual(st.masks_left(), 0)
        self.assertEqual(st.have_map != 0, True)

    def test_explosion_events_in_level_4_reference_run(self):
        st = GameState(self.levels[3].rows)
        self.assertEqual(st.mask_total, 58)
        first = None
        for ch in self.solutions["4"]:
            if ch == ".":
                break
            if ch == "x":
                st.swap()
            else:
                st.do_move({"U": UP, "D": DOWN, "L": LEFT, "R": RIGHT}[ch])
            if first is None:
                first = next((e for e in st.events if e[0] == "explode"), None)
        self.assertIsNotNone(first)
        self.assertEqual(first[1], H_BOMB)
        self.assertGreaterEqual(len(first[4]), 2)
        self.assertIn(st.status, (STATUS_PLAYING, STATUS_WON, STATUS_DEAD, STATUS_OUT_OF_MOVES))
        self.assertGreater(st.moves_used, 0)


if __name__ == "__main__":
    unittest.main()
