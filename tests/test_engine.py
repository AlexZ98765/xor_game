"""Rules engine tests: synthetic micro-levels plus real-level replays."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.helpers import make_rows, room
from xorclone.engine import (
    BALLOON,
    CHICKEN,
    CRACKED_WALL,
    CRYSTAL,
    DOLL,
    DOWN,
    FENCE,
    FIREWORK,
    FISH,
    GLASS,
    H_BOMB,
    H_FIELD,
    ICON_TO_CHAR,
    LEVER,
    LEVER_GATE,
    LEFT,
    MASK,
    OBSIDIAN,
    PLATE,
    PLATE_GATE,
    PLAYER0,
    PLAYER1,
    PETARDA,
    RIGHT,
    RIGHT_BOMB,
    RAM,
    SPACE,
    SPIKES,
    STATUS_DEAD,
    STATUS_OUT_OF_MOVES,
    STATUS_PLAYING,
    STATUS_WON,
    SUN,
    SURPRISE,
    SWIFT,
    TELEPORT,
    UP,
    UP_BOMB,
    V_BOMB,
    V_FIELD,
    WALL,
    GameState,
)
from xorclone.maps import LevelSettings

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
        st = GameState(room(placements={(6, 6): "A", (2, 2): "B"}))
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
        st = GameState(room(placements={(4, 5): "A", (2, 2): "B"}))
        st.do_move(LEFT)  # (3, 5) is the wall surrounding the room
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.events, [])
        self.assertFalse(st.can_undo)

    def test_undo_restores_position_and_move_counter(self):
        st = GameState(room(placements={(6, 6): "A", (2, 2): "B"}))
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
        st = GameState(room(placements={(6, 6): "A", (2, 2): "B"}), max_moves=1)
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_OUT_OF_MOVES)
        self.assertTrue(st.can_undo)
        self.assertTrue(st.undo())
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.active_pos(), (6, 6))

    def test_swap_costs_a_move_and_can_be_undone(self):
        st = GameState(room(placements={(5, 5): "A", (8, 8): "B"}))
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
            (10, 10): "A", (7, 10): "B", (11, 10): "c",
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
        st = GameState(room((4, 4, 8, 8), {(5, 5): "A", (6, 5): "G", (5, 6): "m", (2, 2): "B"}))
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
        self.assertEqual(char_at(st, 5, 6), "A")  # the shield took the mask's place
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
            (5, 5): "A", (6, 5): "m", (7, 5): "m", (8, 5): "G", (2, 2): "B",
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
            (5, 5): "A", (6, 5): "t", (7, 5): "t", (8, 5): "t", (9, 5): "t", (2, 2): "B",
        }))
        self.assertEqual(st.have_map, 0)
        seen = []
        for _ in range(4):
            st.do_move(RIGHT)
            self.assertEqual(st.mask_total, 0)  # map pieces are not masks
            seen.append(st.have_map)
        self.assertEqual(seen, [0b0001, 0b0011, 0b0111, 0b1111])

    def test_wall_switch_toggles_visibility_only(self):
        st = GameState(room(placements={(5, 5): "A", (6, 5): "x", (2, 2): "B"}))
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
        st = GameState(room(placements={(10, 10): "A", (10, 9): "s", (2, 2): "B"}))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (11, 10))
        self.assertEqual(char_at(st, 10, 14), "s")
        self.assertEqual(char_at(st, 10, 10), ".")
        self.assertEqual(st.moves_used, 1)

    def test_chicken_runs_left_and_kills_a_shield(self):
        st = GameState(room(placements={(10, 10): "A", (7, 10): "B", (11, 10): "c"}))
        st.do_move(UP)
        self.assertEqual(st.alive, [True, False])
        self.assertIsNone(st.player_pos(1))
        # the chicken keeps running left until it reaches the wall
        self.assertEqual(char_at(st, 4, 10), "c")
        deaths = [e for e in st.events if e[0] == "death"]
        self.assertEqual(deaths, [("death", 1, 7, 10)])
        self.assertEqual(st.status, STATUS_PLAYING)

    def test_doll_slides_until_blocked(self):
        st = GameState(room(placements={(6, 10): "A", (7, 10): "d", (2, 2): "B"}))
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
            (10, 10): "A", (10, 9): "b", (10, 12): "b", (11, 12): "m", (2, 2): "B",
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
        st = GameState(room(placements={(5, 5): "A", (6, 5): "g", (5, 6): "g", (2, 2): "B"}))
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 0)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertEqual(st.moves_used, 1)

        # cyan V-field: vertical pass, horizontal block
        st = GameState(room(placements={(5, 5): "A", (6, 5): "w", (5, 6): "w", (2, 2): "B"}))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 0)
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (5, 6))
        self.assertEqual(st.moves_used, 1)

    def test_teleport_pair_moves_shield_next_to_partner_pad(self):
        st = GameState(room(placements={
            (5, 6): "A", (6, 6): "T", (10, 6): "T", (2, 2): "B",
        }))
        st.do_move(RIGHT)  # steps onto the entry pad at (6, 6)
        self.assertEqual(st.active_pos(), (11, 6))
        self.assertEqual(char_at(st, 6, 6), "T")
        self.assertEqual(char_at(st, 10, 6), "T")
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.events[-1], ("teleport", PLAYER0, 5, 6, 11, 6))
        self.assertEqual(st.status, STATUS_PLAYING)


    def test_teleport_pairs_by_numeric_ids_and_keeps_default_pair(self):
        rows = room((1, 1, 25, 25), {
            (5, 6): "A", (6, 6): "T", (12, 6): "T",
            (6, 12): "P", (12, 12): "P", (2, 2): "B", (24, 24): "G",
        })
        settings = LevelSettings(teleports=((6, 12, 9, False), (12, 12, 9, False)))
        st = GameState(rows, settings=settings)
        st.do_move(RIGHT)  # classic T pair: (6, 6) -> (12, 6)
        self.assertEqual(st.active_pos(), (13, 6))
        self.assertIn(("teleport", PLAYER0, 5, 6, 13, 6), st.events)

        rows2 = room((1, 1, 25, 25), {
            (5, 12): "A", (6, 6): "T", (12, 6): "T",
            (6, 12): "P", (12, 12): "P", (2, 2): "B", (24, 24): "G",
        })
        st2 = GameState(rows2, settings=settings)
        st2.do_move(RIGHT)  # ID 9 new-teleport pair: (6, 12) -> (12, 12)
        self.assertEqual(st2.active_pos(), (13, 12))
        self.assertIn(("teleport", PLAYER0, 5, 12, 13, 12), st2.events)

        # A single new pad with a positive ID has no partner and does not move.
        rows3 = room((1, 1, 25, 25), {
            (5, 6): "A", (6, 6): "P", (12, 6): "P",
            (2, 2): "B", (24, 24): "G",
        })
        lonely = LevelSettings(teleports=((6, 6, 4, False),))
        st3 = GameState(rows3, settings=lonely)
        st3.do_move(RIGHT)
        self.assertEqual(st3.active_pos(), (5, 6))
        self.assertEqual(st3.moves_used, 0)

        # Classic T ignores coordinates settings: the pair is always fixed.
        classic_ignored = LevelSettings(teleports=((6, 6, 4, False),))
        classic_rows = room((1, 1, 25, 25), {
            (5, 6): "A", (6, 6): "T", (12, 6): "T",
            (2, 2): "B", (24, 24): "G",
        })
        st4 = GameState(classic_rows, settings=classic_ignored)
        st4.do_move(RIGHT)
        self.assertEqual(st4.active_pos(), (13, 6))

    def test_teleport_entry_only_allows_entering_but_blocks_arrival(self):
        rows = room((1, 1, 25, 25), {
            (5, 6): "A", (6, 6): "P", (12, 6): "P",
            (2, 2): "B", (24, 24): "G",
        })
        settings = LevelSettings(teleports=((6, 6, 3, True), (12, 6, 3, False)))
        # Stepping onto the entry-only pad lets the shield enter and exit
        # at the normal partner pad.
        st = GameState(rows, settings=settings)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (13, 6))
        self.assertIn(("teleport", PLAYER0, 5, 6, 13, 6), st.events)

        # Stepping onto the normal partner tries to arrive at the entry-only
        # pad, which is forbidden: the shield stays where it was.
        reverse = room((1, 1, 25, 25), {
            (11, 6): "A", (6, 6): "P", (12, 6): "P",
            (2, 2): "B", (24, 24): "G",
        })
        st2 = GameState(reverse, settings=settings)
        st2.do_move(RIGHT)
        self.assertEqual(st2.active_pos(), (11, 6))
        self.assertEqual(st2.moves_used, 0)
        self.assertIn(("teleport_fail", PLAYER0, 11, 6, RIGHT), st2.events)
        self.assertNotIn("teleport", [e[0] for e in st2.events])

        # The setting also works for the default pair without IDs.
        default_settings = LevelSettings(teleports=((6, 6, 0, True),))
        st3 = GameState(rows, settings=default_settings)
        st3.do_move(RIGHT)
        self.assertEqual(st3.active_pos(), (13, 6))
        st4 = GameState(reverse, settings=default_settings)
        st4.do_move(RIGHT)
        self.assertEqual(st4.active_pos(), (11, 6))
        self.assertIn(("teleport_fail", PLAYER0, 11, 6, RIGHT), st4.events)


class TestLimitsAndValidation(unittest.TestCase):
    def test_out_of_moves_and_undo(self):
        st = GameState(room(placements={(5, 5): "A", (2, 2): "B"}), max_moves=1)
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
            GameState(make_rows(placements={(5, 5): "A"}))
        good = make_rows(placements={(5, 5): "A", (6, 6): "B"})
        bad_row = list(good)
        bad_row[3] = "#" * 31 + "?"
        with self.assertRaises(ValueError):
            GameState(bad_row)

    def test_clone_is_independent(self):
        st = GameState(room(placements={(6, 6): "A", (3, 3): "B"}))
        st.do_move(RIGHT)
        copy = st.clone()
        self.assertEqual(copy.to_rows(), st.to_rows())
        self.assertEqual(copy.moves_used, st.moves_used)
        copy.do_move(DOWN)
        self.assertNotEqual(copy.active_pos(), st.active_pos())
        self.assertTrue(st.undo())
        self.assertEqual(copy.moves_used, 2)
        self.assertEqual(st.moves_used, 0)


class TestExtendedObjects(unittest.TestCase):
    """New objects: swift, balloon, reversed bombs, fences, idol, devices, spikes."""

    def test_hedgehog_flies_right_breaks_fence_and_glass_and_blocks_at_mask(self):
        # B picks the mask that supports the hedgehog from the right, then
        # steps back: vacating (6, 6) sends the hedgehog rolling to the right.
        st = GameState(room((1, 1, 15, 15), {
            (6, 5): "A", (6, 6): "m", (5, 6): "u",
            (8, 6): "f", (9, 6): "l", (10, 6): "m", (2, 12): "B",
        }))
        st.do_move(DOWN)
        self.assertEqual(st.masks_collected, 1)
        self.assertEqual(st.active_pos(), (6, 6))
        st.do_move(UP)
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertEqual(st.moves_used, 2)
        # 5->6->7->8 (fence broken) ->9 (glass broken) -> stopped by mask at 10
        self.assertEqual(st.icon_at(9, 6), BALLOON)
        self.assertEqual(st.icon_at(8, 6), SPACE)
        self.assertEqual(st.icon_at(10, 6), MASK)
        self.assertIn(("fence_destroyed", 8, 6), st.events)
        self.assertIn(("glass_destroyed", 9, 6), st.events)
        self.assertEqual(st.masks_collected, 1)
        self.assertEqual(st.status, STATUS_PLAYING)

    def test_hedgehog_flying_into_a_shield_kills_it(self):
        st = GameState(room((1, 1, 15, 15), {
            (6, 5): "A", (6, 6): "m", (5, 6): "u", (2, 12): "B",
        }))
        st.do_move(DOWN)   # onto the supporting mask
        st.do_move(RIGHT)  # stays in the flight path, leaving the mask cell free
        self.assertEqual(st.alive, [False, True])
        self.assertEqual(st.cur, 1)
        self.assertEqual(st.active_pos(), (2, 12))
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.icon_at(15, 6), BALLOON)
        self.assertIn(("death", 0, 7, 6), st.events)
        self.assertEqual(st.moves_used, 2)

    def test_hedgehog_and_chicken_mutually_support_each_other(self):
        st = GameState(room((1, 1, 15, 15), {
            (5, 6): "u", (6, 6): "c", (2, 12): "A", (4, 12): "B",
        }))
        # mutually stuck: neither can enter the cell occupied by the other
        st.do_move(RIGHT)
        self.assertEqual(st.icon_at(5, 6), BALLOON)
        self.assertEqual(st.icon_at(6, 6), CHICKEN)
        self.assertEqual([e[0] for e in st.events], ["move"])
        self.assertEqual(st.status, STATUS_PLAYING)

    def test_swift_rises_through_glass_and_stops_at_mask(self):
        st = GameState(room((1, 1, 15, 15), {
            (6, 6): "A", (5, 6): "m", (5, 7): "r",
            (5, 4): "l", (5, 3): "m", (2, 12): "B",
        }))
        st.do_move(LEFT)   # pick the mask above the swift
        self.assertEqual(st.masks_collected, 1)
        st.do_move(RIGHT)  # step away, vacating (5, 6)
        self.assertEqual(st.active_pos(), (6, 6))
        # 7->6->5->4 (glass broken) -> stopped by mask at 3
        self.assertEqual(st.icon_at(5, 4), SWIFT)
        self.assertEqual(st.icon_at(5, 3), MASK)
        self.assertNotIn("l", "".join(st.to_rows()))
        self.assertIn(("glass_destroyed", 5, 4), st.events)
        self.assertEqual(st.moves_used, 2)

    def test_swift_and_fish_mutually_support_each_other(self):
        st = GameState(room((1, 1, 15, 15), {
            (5, 5): "s", (5, 6): "r", (2, 12): "A", (4, 12): "B",
        }))
        # the fish presses down on the swift, the swift rises into the fish
        st.do_move(RIGHT)
        self.assertEqual(st.icon_at(5, 5), FISH)
        self.assertEqual(st.icon_at(5, 6), SWIFT)
        self.assertEqual([e[0] for e in st.events], ["move"])

    def test_up_bomb_rises_and_explodes_horizontally(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "h", (5, 4): "m",
            (6, 2): "b", (5, 2): "z", (7, 2): "n", (4, 2): "m",
            (2, 12): "B",
        }))
        self.assertEqual(st.device_at(7, 2), LEVER_GATE)
        st.do_move(RIGHT)  # pushes the up-bomb off its support; it rises into b
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.status, STATUS_PLAYING)
        # up-bomb and H-bomb are gone; the horizontal blast destroyed the spike
        # at (5, 2) and the lever-gate at (7, 2), but not the mask at (4, 2).
        self.assertNotIn("h", "".join(st.to_rows()))
        self.assertNotIn("b", "".join(st.to_rows()))
        self.assertNotIn("z", "".join(st.to_rows()))
        self.assertEqual(st.icon_at(5, 2), SPACE)
        self.assertEqual(st.icon_at(7, 2), SPACE)
        self.assertEqual(st.device_at(7, 2), SPACE)
        self.assertEqual(st.icon_at(4, 2), MASK)
        self.assertEqual(st.icon_at(5, 4), MASK)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], H_BOMB)
        self.assertEqual(explode[5], UP)

    def test_right_bomb_flies_right_and_explodes_vertically(self):
        st = GameState(room((1, 1, 15, 15), {
            (5, 6): "A", (5, 5): "q", (6, 5): "m",
            (8, 4): "p", (8, 5): "m", (8, 6): "m", (2, 12): "B",
        }))
        st.do_move(UP)  # pushes the right-bomb up off its support
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 1)
        self.assertNotIn("q", "".join(st.to_rows()))
        self.assertNotIn("p", "".join(st.to_rows()))
        # vertical blast at (8, 4): mask at (8, 5) is destroyed, (8, 6) survives
        self.assertEqual(st.icon_at(8, 5), SPACE)
        self.assertEqual(st.icon_at(8, 6), MASK)
        self.assertEqual(st.grid.count(MASK), 2)
        self.assertEqual(st.masks_destroyed, 1)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], V_BOMB)
        self.assertEqual(explode[5], RIGHT)
        self.assertEqual(st.status, STATUS_PLAYING)

    def test_fence_stops_doll_but_breaks_from_shield_and_gravity(self):
        # Doll slides one cell, then stops at the fence.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "d", (7, 5): "f", (10, 5): "m", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.icon_at(6, 5), DOLL)
        self.assertEqual(st.icon_at(7, 5), FENCE)
        self.assertEqual(st.icon_at(8, 5), SPACE)  # the doll did not reach 7
        self.assertEqual(st.moves_used, 1)

        # Pushing directly into a fence fails as well.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "d", (6, 5): "f", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
        self.assertEqual(st.icon_at(5, 5), DOLL)
        self.assertEqual(st.icon_at(6, 5), FENCE)

        # The shield breaks a fence by stepping into it.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "f", (6, 5): "m", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((5, 5), 1))
        self.assertIn(("fence_destroyed", 5, 5), st.events)
        self.assertNotIn("f", "".join(st.to_rows()))

        # A falling fish breaks the fence and continues to the floor.
        st = GameState(room((1, 1, 15, 15), {
            (6, 6): "A", (5, 6): "m", (5, 5): "s", (5, 7): "f", (2, 12): "B",
        }))
        st.do_move(LEFT)
        st.do_move(RIGHT)
        self.assertEqual(st.icon_at(5, 15), FISH)
        self.assertIn(("fence_destroyed", 5, 7), st.events)
        self.assertNotIn("f", "".join(st.to_rows()))

    def test_glass_blocks_shield_doll_and_pushed_fish(self):
        # Shield is blocked by glass.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "l", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
        self.assertEqual(st.icon_at(5, 5), GLASS)

        # Pushing a doll or a fish against glass fails.
        for obj in ("d", "s"):
            with self.subTest(obj=obj):
                st = GameState(room((1, 1, 15, 15), {
                    (4, 5): "A", (5, 5): obj, (6, 5): "l", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
                self.assertEqual(char_at(st, 5, 5), obj)
                self.assertEqual(st.icon_at(6, 5), GLASS)

        # A self-moving fish breaks through glass.
        st = GameState(room((1, 1, 15, 15), {
            (6, 6): "A", (5, 6): "m", (5, 5): "s", (5, 7): "l", (2, 12): "B",
        }))
        st.do_move(LEFT)
        st.do_move(RIGHT)
        self.assertEqual(st.icon_at(5, 15), FISH)
        self.assertIn(("glass_destroyed", 5, 7), st.events)
        self.assertNotIn("l", "".join(st.to_rows()))

    def test_stone_idol_cracks_and_breaks_walls(self):
        # Wall -> cracked wall; the idol vanishes and the shield takes its cell.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "#", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.icon_at(5, 5), PLAYER0)
        self.assertEqual(st.icon_at(6, 5), CRACKED_WALL)
        self.assertEqual(char_at(st, 6, 5), "!")
        self.assertIn(("wall_cracked", 6, 5), st.events)
        self.assertNotIn("i", "".join(st.to_rows()))
        self.assertEqual(st.moves_used, 1)
        # a cracked wall is still solid for the shield
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((5, 5), 1))

        # Cracked wall -> floor; the shield can step through afterwards.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "!", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.icon_at(6, 5), SPACE)
        self.assertIn(("wall_broken", 6, 5), st.events)
        self.assertEqual(st.active_pos(), (5, 5))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (6, 5))

    def test_stone_idol_breaking_support_drops_resting_bomb(self):
        # A bomb resting on a support tile smashed by the idol loses its
        # support and must immediately fall in the same action.
        for support, expected_event in (
            ("!", ("wall_broken", 6, 5)),
            ("f", ("fence_destroyed", 6, 5)),
            ("l", ("glass_destroyed", 6, 5)),
            ("K", ("crystal_destroyed", 6, 5)),
            ("O", ("obsidian_destroyed", 6, 5)),
        ):
            with self.subTest(support=support):
                st = GameState(room((1, 1, 15, 15), {
                    (4, 5): "A", (5, 5): "i", (6, 5): support,
                    (6, 4): "b", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertIn(expected_event, st.events)
                self.assertEqual(st.icon_at(6, 15), H_BOMB)
                self.assertNotIn("explode", [e[0] for e in st.events])
                self.assertTrue(st.undo())
                self.assertEqual(char_at(st, 6, 4), "b")
                self.assertEqual(char_at(st, 6, 5), support)

    def test_stone_idol_breaking_wall_releases_all_active_movers(self):
        movers = {"s": "D", "b": "D", "c": "L", "p": "L",
                  "u": "R", "q": "R", "r": "U", "h": "U"}
        delta = {"L": (-1, 0), "R": (1, 0), "U": (0, -1), "D": (0, 1)}
        move_const = {"L": LEFT, "R": RIGHT, "U": UP, "D": DOWN}
        opposite = {"L": "R", "R": "L", "U": "D", "D": "U"}
        for ch, md in movers.items():
            with self.subTest(mover=ch):
                dx, dy = delta[md]
                mx, my = 7, 7
                sx, sy = mx + dx, my + dy
                rx, ry = sx + dx, sy + dy
                bx, by = rx + dx, ry + dy
                st = GameState(room((1, 1, 15, 15), {
                    (mx, my): ch, (sx, sy): "!", (rx, ry): "i",
                    (bx, by): "A", (14, 14): "B",
                }))
                st.do_move(move_const[opposite[md]])
                self.assertIn(("wall_broken", sx, sy), st.events)
                self.assertNotEqual(char_at(st, mx, my), ch)
                self.assertEqual("".join(st.to_rows()).count(ch), 1)

    def test_stone_idol_cracking_wall_keeps_bomb_supported(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "#",
            (6, 4): "b", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.icon_at(6, 5), CRACKED_WALL)
        self.assertEqual(st.icon_at(6, 4), H_BOMB)
        self.assertNotIn("wall_broken", [e[0] for e in st.events])

    def test_stone_idol_triggers_bombs(self):
        # Direct hit on a horizontal bomb: blast removes the idol, the bomb
        # and the cell ahead; the shield advances into the idol's old cell.
        st = GameState(room((1, 1, 15, 15), {
            (3, 5): "A", (4, 5): "i", (5, 5): "b", (6, 5): "m",
            (2, 12): "B", (10, 10): "G",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.icon_at(4, 5), PLAYER0)
        self.assertEqual(st.grid.count(H_BOMB), 0)
        self.assertEqual(st.grid.count(RAM), 0)
        self.assertEqual(st.icon_at(5, 5), SPACE)
        self.assertEqual(st.icon_at(6, 5), SPACE)
        self.assertIn(("mask_destroyed", 6, 5), st.events)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual((explode[1], explode[2], explode[3], explode[5]),
                         (H_BOMB, 5, 5, RIGHT))
        cells = [(x, y) for x, y, _icon in explode[4]]
        self.assertEqual(len(cells), len(set(cells)))
        self.assertIn((4, 5), cells)
        self.assertEqual(st.moves_used, 1)
        self.assertTrue(st.undo())
        self.assertEqual(st.active_pos(), (3, 5))
        self.assertEqual(char_at(st, 4, 5), "i")
        self.assertEqual(char_at(st, 5, 5), "b")
        self.assertEqual(char_at(st, 6, 5), "m")

        # The idol may slide a few cells before hitting the bomb below it.
        st = GameState(room((1, 1, 15, 15), {
            (5, 3): "A", (5, 4): "i", (5, 5): ".", (5, 6): "p",
            (5, 7): "m", (2, 12): "B", (10, 10): "G",
        }))
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (5, 4))
        self.assertEqual(st.icon_at(5, 4), PLAYER0)
        self.assertEqual(st.grid.count(V_BOMB), 0)
        self.assertEqual(st.grid.count(RAM), 0)
        self.assertEqual(st.icon_at(5, 5), SPACE)
        self.assertEqual(st.icon_at(5, 6), SPACE)
        self.assertEqual(st.icon_at(5, 7), SPACE)
        self.assertIn(("mask_destroyed", 5, 7), st.events)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual((explode[1], explode[2], explode[3]),
                         (V_BOMB, 5, 6))

        # Resting movers above the explosion lose support and fall at once.
        st = GameState(room((1, 1, 15, 15), {
            (3, 5): "A", (4, 5): "i", (5, 5): "b", (5, 4): "s",
            (2, 12): "B", (10, 10): "G",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.icon_at(5, 15), FISH)
        self.assertEqual(st.grid.count(RAM), 0)
        self.assertEqual(st.grid.count(H_BOMB), 0)

    def test_stone_idol_border_destructibles_spikes_and_gates(self):
        # The map border never breaks: pushing the idol into it just fails.
        st = GameState(room((1, 1, 15, 15), {
            (2, 5): "A", (1, 5): "i", (2, 12): "B",
        }))
        st.do_move(LEFT)
        self.assertEqual((st.active_pos(), st.moves_used), ((2, 5), 0))
        self.assertEqual(st.icon_at(1, 5), RAM)
        self.assertEqual(char_at(st, 0, 5), "#")

        # Fields and glass are smashed by the idol, just like by the
        # self-moving gravity objects; it keeps sliding through them.
        for ch, icon, event in (
            ("g", H_FIELD, ("field_destroyed", 6, 5, H_FIELD)),
            ("w", V_FIELD, ("field_destroyed", 6, 5, V_FIELD)),
            ("l", GLASS, ("glass_destroyed", 6, 5)),
        ):
            with self.subTest(ch=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (4, 5): "A", (5, 5): "i", (6, 5): ch,
                    (8, 5): "m", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertEqual(st.active_pos(), (5, 5))
                self.assertEqual(st.icon_at(6, 5), SPACE)
                self.assertEqual(st.icon_at(7, 5), RAM)
                self.assertEqual(st.icon_at(8, 5), MASK)
                self.assertIn(event, st.events)
                self.assertEqual(st.moves_used, 1)

        # The idol breaks fields in the vertical direction as well (the old
        # rule "fields stop the idol" is gone).
        for ch, icon in (("g", H_FIELD), ("w", V_FIELD)):
            with self.subTest(direction="down", ch=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (5, 4): "A", (5, 5): "i", (5, 6): ch,
                    (5, 8): "m", (2, 12): "B",
                }))
                st.do_move(DOWN)
                self.assertEqual(st.active_pos(), (5, 5))
                self.assertEqual(st.icon_at(5, 6), SPACE)
                self.assertEqual(st.icon_at(5, 7), RAM)
                self.assertIn(("field_destroyed", 5, 6, icon), st.events)

        # Fence breaks and the idol keeps sliding until the next obstacle.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "f", (7, 5): ".", (8, 5): "m", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.icon_at(6, 5), SPACE)
        self.assertEqual(st.icon_at(7, 5), RAM)
        self.assertIn(("fence_destroyed", 6, 5), st.events)
        self.assertEqual(st.icon_at(8, 5), MASK)

        # Spikes destroy the idol while the shield takes its starting cell.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "z", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.icon_at(5, 5), PLAYER0)
        self.assertEqual(st.icon_at(6, 5), SPIKES)
        self.assertIn(("spikes_destroy", RAM, 5, 5, 6, 5), st.events)
        self.assertNotIn("i", "".join(st.to_rows()))

        # Closed gate blocks the idol; an open lever-gate lets it pass through.
        st = GameState(room((1, 1, 15, 15), {
            (3, 5): "A", (4, 5): "i", (5, 5): "n", (7, 5): "m", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((3, 5), 0))
        self.assertEqual(st.icon_at(4, 5), RAM)
        self.assertEqual(st.icon_at(5, 5), LEVER_GATE)

        st = GameState(room((1, 1, 15, 15), {
            (2, 5): "A", (3, 5): "L", (4, 5): "i", (5, 5): "n",
            (6, 5): ".", (7, 5): "m", (2, 12): "B",
        }))
        st.do_move(RIGHT)  # onto the lever, gate opens
        self.assertTrue(st.lever_on)
        self.assertEqual(st.active_pos(), (3, 5))
        st.do_move(RIGHT)  # push the idol through the open gate
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.icon_at(6, 5), RAM)  # slid through 5 to 6
        self.assertEqual(st.icon_at(5, 5), LEVER_GATE)
        self.assertTrue(st.gate_open_at(5, 5))
        self.assertEqual(st.moves_used, 2)

    def test_hedgehog_kills_shield_destroys_pushed_and_falling_objects(self):
        # Shield steps into the hedgehog and dies; the other shield takes over.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "z", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.alive, [False, True])
        self.assertEqual(st.cur, 1)
        self.assertEqual(st.active_pos(), (2, 12))
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.icon_at(5, 5), SPIKES)
        self.assertIn(("death", 0, 5, 5), st.events)
        # undo brings the shield and the move back
        self.assertTrue(st.undo())
        self.assertEqual(st.alive, [True, True])
        self.assertEqual(st.cur, 0)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.status, STATUS_PLAYING)

        # A pushed object disappears; the hedgehog stays.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "s", (6, 5): "z", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.icon_at(6, 5), SPIKES)
        self.assertNotIn("s", "".join(st.to_rows()))
        self.assertIn(("spikes_destroy", FISH, 5, 5, 6, 5), st.events)
        self.assertEqual(st.alive, [True, True])

        # A falling object disappears as well.
        st = GameState(room((1, 1, 15, 15), {
            (6, 6): "A", (5, 6): "m", (5, 5): "s", (5, 7): "z", (2, 12): "B",
        }))
        st.do_move(LEFT)
        st.do_move(RIGHT)
        self.assertEqual(st.icon_at(5, 7), SPIKES)
        self.assertNotIn("s", "".join(st.to_rows()))
        self.assertIn(("spikes_destroy", FISH, 5, 6, 5, 7), st.events)
        self.assertEqual(st.alive, [True, True])

    def test_opening_gate_releases_all_objects_resting_on_it(self):
        from xorclone.engine import CHAR_TO_ICON

        # Lever gate: an object resting on the closed gate from each of the
        # four sides starts moving through it as soon as the lever opens it.
        cases = [
            ("s", (8, 7), (8, 15)),   # fish falls down through the gate
            ("r", (8, 9), (8, 1)),    # swift rises up through it
            ("u", (7, 8), (15, 8)),   # hedgehog flies right through it
            ("c", (9, 8), (1, 8)),    # chicken runs left through it
        ]
        for mover, start, dest in cases:
            with self.subTest(mover=mover):
                rows = room((1, 1, 15, 15), {
                    (5, 7): "A", (6, 7): "L", (8, 8): "n",
                    start: mover, (2, 12): "B",
                })
                st = GameState(rows)
                # gate is closed at first: the object rests against it
                self.assertFalse(st.gate_open_at(8, 8))
                st.do_move(RIGHT)  # B steps onto the lever
                self.assertTrue(st.lever_on)
                self.assertTrue(st.gate_open_at(8, 8))
                self.assertEqual(st.icon_at(dest[0], dest[1]),
                                 CHAR_TO_ICON[mover])
                self.assertNotEqual(st.icon_at(*start),
                                    CHAR_TO_ICON[mover])
                self.assertEqual(st.active_pos(), (6, 7))
                self.assertEqual(st.moves_used, 1)
                # the whole chain happened in the same action
                self.assertIn(("lever", 6, 7, True), st.events)

        # Plate gate: pressing the plate opens it and a fish resting on the
        # gate falls through in the same move.
        rows = room((1, 1, 15, 15), {
            (5, 7): "A", (6, 7): "o", (8, 8): "N", (8, 7): "s",
            (2, 12): "B",
        })
        st = GameState(rows)
        self.assertFalse(st.gate_open_at(8, 8))
        st.do_move(RIGHT)
        self.assertTrue(st._any_plate_pressed())
        self.assertTrue(st.gate_open_at(8, 8))
        self.assertEqual(st.icon_at(8, 15), FISH)
        self.assertEqual(st.moves_used, 1)

        # Open gates pass pushed dolls as well; the gate floor device is
        # restored after the doll slides through.
        rows = room((1, 1, 15, 15), {
            (2, 5): "A", (3, 5): "L", (4, 5): "d", (6, 5): "n",
            (8, 5): "m", (2, 12): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)  # onto the lever
        st.do_move(RIGHT)  # push the doll through the open gate
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.icon_at(7, 5), DOLL)
        self.assertEqual(st.icon_at(6, 5), LEVER_GATE)
        self.assertTrue(st.gate_open_at(6, 5))

    def test_chain_of_objects_is_fully_destroyed_by_hedgehog(self):
        # Column of three fish falls onto a hedgehog: every fish must vanish,
        # none may stay hovering one step above the spikes.
        st = GameState(room((1, 1, 15, 15), {
            (6, 7): "A", (5, 7): "m",
            (5, 6): "s", (5, 5): "s", (5, 4): "s", (5, 8): "z",
            (2, 12): "B",
        }))
        st.do_move(LEFT)   # pick the mask supporting the column
        st.do_move(RIGHT)  # step away, the column falls into the hedgehog
        self.assertNotIn("s", "".join(st.to_rows()))
        self.assertEqual(st.icon_at(5, 8), SPIKES)
        destroys = [e for e in st.events if e[0] == "spikes_destroy"]
        self.assertEqual(len(destroys), 3)
        self.assertEqual(st.active_pos(), (6, 7))
        self.assertEqual(st.status, STATUS_PLAYING)
        # the bugs were "hovering" cells just above the spikes
        for y in range(1, 8):
            self.assertNotIn(st.icon_at(5, y), (FISH,))

        # The same works for a horizontal chain of hedgehogs flying right.
        st = GameState(room((1, 1, 15, 15), {
            (4, 4): "A", (4, 5): "m",
            (1, 5): "u", (2, 5): "u", (3, 5): "u", (5, 5): "z",
            (2, 12): "B",
        }))
        st.do_move(DOWN)  # onto the mask
        st.do_move(UP)    # off it: hedgehogs fly right into the black hole
        self.assertNotIn("u", "".join(st.to_rows()))
        self.assertEqual(st.icon_at(5, 5), SPIKES)
        destroys = [e for e in st.events if e[0] == "spikes_destroy"]
        self.assertEqual(len(destroys), 3)
        self.assertEqual(st.active_pos(), (4, 4))

    def test_little_sun_and_undo_lifts_and_restores_fog(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "*", (2, 12): "B",
        }))
        self.assertFalse(st.sun_found)
        self.assertEqual(st.icon_at(5, 5), SUN)
        st.do_move(RIGHT)
        self.assertTrue(st.sun_found)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.icon_at(5, 5), PLAYER0)
        self.assertNotIn("*", "".join(st.to_rows()))
        self.assertIn(("collect", "sun", 5, 5), st.events)
        self.assertEqual(st.moves_used, 1)

        # A clone keeps the sunlight, while undo returns the sun tile and
        # switches the sunlight off again (the board restores its fog too).
        cp = st.clone()
        self.assertTrue(cp.sun_found)
        self.assertTrue(st.undo())
        self.assertFalse(st.sun_found)
        self.assertEqual(char_at(st, 5, 5), "*")
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.moves_used, 0)

    def test_lever_toggles_lever_gate_and_restores_floor_device(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "L", (6, 5): ".", (7, 5): "n",
            (9, 5): "m", (2, 12): "B",
        }))
        self.assertFalse(st.lever_on)
        self.assertFalse(st.gate_open_at(7, 5))
        self.assertEqual(st.device_at(5, 5), LEVER)
        st.do_move(RIGHT)  # step onto the lever
        self.assertTrue(st.lever_on)
        self.assertTrue(st.gate_open_at(7, 5))
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.device_at(5, 5), LEVER)
        self.assertEqual(char_at(st, 7, 5), "n")  # grid glyph stays a closed gate
        self.assertIn(("lever", 5, 5, True), st.events)
        self.assertEqual(st.moves_used, 1)

        # A clone carries the lever state independently.
        cp = st.clone()
        self.assertTrue(cp.lever_on)
        self.assertTrue(cp.gate_open_at(7, 5))
        cp.do_move(RIGHT)  # leave lever -> floor device restored
        self.assertEqual(cp.active_pos(), (6, 5))
        self.assertEqual(char_at(cp, 5, 5), "L")
        self.assertTrue(cp.lever_on)
        cp.do_move(RIGHT)  # enter the open gate
        self.assertEqual(cp.active_pos(), (7, 5))
        cp.do_move(RIGHT)  # leave it -> gate glyph restored
        self.assertEqual(cp.active_pos(), (8, 5))
        self.assertEqual(char_at(cp, 7, 5), "n")
        self.assertTrue(cp.gate_open_at(7, 5))
        # original state is untouched
        self.assertEqual(st.active_pos(), (5, 5))

        # Undo restores the lever state as well.
        self.assertTrue(st.undo())
        self.assertFalse(st.lever_on)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.device_at(5, 5), LEVER)

        # A closed lever-gate blocks a shield.
        st = GameState(room((1, 1, 15, 15), {
            (6, 5): "A", (7, 5): "n", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((6, 5), 0))

    def test_pressure_plate_opens_plate_gate_only_while_occupied(self):
        rows = room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "o", (7, 5): "N", (9, 5): "m",
        })
        plain = list(rows)
        line = list(plain[5])
        line[6] = "B"  # second shield right next to the plate-gate
        plain[5] = "".join(line)
        st = GameState(plain)
        self.assertEqual(st.player_pos(1), (6, 5))
        self.assertEqual(st.device_at(5, 5), PLATE)
        self.assertEqual(st.device_at(7, 5), PLATE_GATE)
        self.assertFalse(st.gate_open_at(7, 5))

        st.do_move(RIGHT)  # B steps onto the plate
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertTrue(st.gate_open_at(7, 5))
        self.assertEqual(st.device_at(5, 5), PLATE)  # plate is under B

        self.assertTrue(st.swap())
        self.assertEqual(st.cur, 1)
        self.assertEqual(st.active_pos(), (6, 5))
        st.do_move(RIGHT)  # A enters the open gate
        self.assertEqual(st.active_pos(), (7, 5))
        self.assertTrue(st.gate_open_at(7, 5))
        st.do_move(RIGHT)  # A leaves the gate; the plate is still occupied by B
        self.assertEqual(st.active_pos(), (8, 5))
        self.assertEqual(char_at(st, 7, 5), "N")
        self.assertTrue(st.gate_open_at(7, 5))

        self.assertTrue(st.swap())
        self.assertEqual(st.cur, 0)
        st.do_move(LEFT)  # B leaves the plate -> gate closes
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.device_at(5, 5), PLATE)
        self.assertEqual(char_at(st, 5, 5), "o")
        self.assertFalse(st.gate_open_at(7, 5))
        self.assertEqual(st.moves_used, 6)

    def test_lever_and_gate_device_ids_form_independent_groups(self):
        rows = room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "L", (6, 5): "L",
            (7, 5): "n", (7, 6): "n", (7, 7): "n",
            (2, 12): "B",
        })
        settings = LevelSettings(device_ids=(
            (5, 5, 1), (6, 5, 1),
            (7, 6, 1), (7, 7, 2),
        ))
        st = GameState(rows, settings=settings)
        self.assertFalse(st.lever_on)
        for x, y in ((7, 5), (7, 6), (7, 7)):
            self.assertFalse(st.gate_open_at(x, y))

        # Colliding with ID 1 opens its gate but not ID 0 or ID 2.
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertFalse(st.lever_on)
        self.assertTrue(st.lever_state_at(5, 5))
        self.assertTrue(st.lever_state_at(6, 5))
        self.assertTrue(st.gate_open_at(7, 6))
        self.assertFalse(st.gate_open_at(7, 5))
        self.assertFalse(st.gate_open_at(7, 7))
        self.assertIn(("lever", 5, 5, True), st.events)

        cp = st.clone()
        self.assertTrue(cp.lever_state_at(5, 5))
        self.assertTrue(cp.gate_open_at(7, 6))
        self.assertFalse(cp.gate_open_at(7, 0))

        # Undo restores the ID 1 group independently.
        self.assertTrue(st.undo())
        self.assertFalse(st.lever_state_at(5, 5))
        self.assertFalse(st.gate_open_at(7, 6))

        # Two levers sharing ID 1 toggle the same group on and off.
        st.do_move(RIGHT)
        self.assertTrue(st.gate_open_at(7, 6))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertFalse(st.lever_state_at(5, 5))
        self.assertFalse(st.gate_open_at(7, 6))
        self.assertTrue(st.undo())
        self.assertTrue(st.gate_open_at(7, 6))

    def test_plate_and_barrier_device_ids_form_independent_groups(self):
        rows = room((1, 1, 15, 15), {
            (4, 5): "A", (4, 6): "B",
            (5, 5): "o", (5, 6): "o",
            (7, 5): "N", (7, 6): "N", (7, 7): "N",
        })
        settings = LevelSettings(device_ids=(
            (5, 5, 1), (5, 6, 1),
            (7, 5, 1), (7, 7, 2),
        ))
        st = GameState(rows, settings=settings)
        st.do_move(RIGHT)  # A steps onto the ID 1 plate
        self.assertTrue(st.gate_open_at(7, 5))
        self.assertFalse(st.gate_open_at(7, 6))
        self.assertFalse(st.gate_open_at(7, 7))
        self.assertTrue(st._any_plate_pressed())

        # B holds a second plate with the same ID open after A leaves.
        st.swap()
        st.do_move(RIGHT)
        self.assertTrue(st.gate_open_at(7, 5))
        st.swap()
        st.do_move(LEFT)
        self.assertTrue(st.gate_open_at(7, 5))
        self.assertTrue(st._plate_pressed(1))
        self.assertFalse(st._plate_pressed(0))

        # Undo keeps the multi-plate state consistent, then B leaves.
        st.swap()
        st.do_move(LEFT)
        self.assertFalse(st.gate_open_at(7, 5))
        self.assertFalse(st.gate_open_at(7, 7))
        self.assertFalse(st._any_plate_pressed())

    def test_turnstiles_pass_only_their_arrow_direction(self):
        room_rows = (1, 1, 15, 15)
        cases = [
            (">", (4, 5), RIGHT, (5, 5), (6, 5)),
            ("<", (6, 5), LEFT, (5, 5), (4, 5)),
            ("^", (5, 7), UP, (5, 6), (5, 5)),
            ("v", (5, 5), DOWN, (5, 6), (5, 7)),
        ]
        opposite = {RIGHT: LEFT, LEFT: RIGHT, UP: DOWN, DOWN: UP}
        sideways = {RIGHT: (UP, DOWN), LEFT: (UP, DOWN),
                    UP: (LEFT, RIGHT), DOWN: (LEFT, RIGHT)}
        for ch, start, direction, mid, after in cases:
            with self.subTest(ch=ch):
                # cannot enter from the opposite side
                st = GameState(room(room_rows, {
                    after: "A", mid: ch, (2, 12): "B",
                }))
                st.do_move(opposite[direction])
                self.assertEqual((st.active_pos(), st.moves_used), (after, 0))

                # enter, then only continuing along the arrow is allowed
                st = GameState(room(room_rows, {
                    start: "A", mid: ch, (2, 12): "B",
                }))
                st.do_move(direction)
                self.assertEqual((st.active_pos(), st.moves_used), (mid, 1))
                for wrong in (opposite[direction],) + sideways[direction]:
                    st.do_move(wrong)
                    self.assertEqual((st.active_pos(), st.moves_used), (mid, 1))
                st.do_move(direction)
                self.assertEqual((st.active_pos(), st.moves_used), (after, 2))
                self.assertEqual(char_at(st, *mid), ch)
                self.assertEqual(st.status, STATUS_PLAYING)

    def test_cracked_wall_is_solid_and_roundtrips(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "!", (2, 12): "B",
        }))
        self.assertEqual(st.icon_at(5, 5), CRACKED_WALL)
        self.assertEqual(char_at(st, 5, 5), "!")
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
        self.assertEqual(st.icon_at(5, 5), CRACKED_WALL)
        self.assertTrue(any("!" in row for row in st.to_rows()))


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


class TestSurpriseAndMessages(unittest.TestCase):
    def _surprise_rows(self):
        return room((1, 1, 15, 12), {
            (4, 6): "A", (5, 6): "m", (6, 6): "m", (7, 6): "G",
            (10, 10): "m", (4, 7): "X", (2, 10): "B",
        })

    def test_configured_surprise_lowers_exit_goal(self):
        rows = self._surprise_rows()
        st = GameState(rows, settings=LevelSettings(min_masks=((4, 7, 2),)))
        self.assertEqual((st.mask_total, st.mask_goal, st.mask_count), (3, 2, 2))
        self.assertEqual(st.masks_required, 2)
        st.do_move(RIGHT)  # mask 1
        st.do_move(RIGHT)  # mask 2 -> exit open before all masks
        self.assertEqual(st.masks_collected, 2)
        self.assertEqual(st.status, STATUS_PLAYING)
        st.do_move(RIGHT)  # enter the open exit
        self.assertEqual(st.status, STATUS_WON)
        self.assertEqual(st.masks_collected, 2)
        self.assertEqual(st.masks_left(), 1)

        # Without a configured box the same map needs all three masks.
        normal = GameState(rows)
        self.assertEqual((normal.mask_total, normal.mask_goal), (3, 3))
        normal.do_move(RIGHT)
        normal.do_move(RIGHT)
        normal.do_move(RIGHT)  # closed exit: remains playing
        self.assertEqual(normal.status, STATUS_PLAYING)
        self.assertEqual(normal.active_pos(), (6, 6))

    def test_unconfigured_surprise_behaves_like_a_plain_pickup(self):
        rows = self._surprise_rows()
        st = GameState(rows)
        self.assertEqual(st.mask_goal, 3)
        st.do_move(DOWN)  # step onto X from (4, 6) -> (4, 7)
        self.assertEqual(st.active_pos(), (4, 7))
        self.assertEqual(st.mask_goal, 3)
        self.assertNotIn("surprise", [e[0] for e in st.events])
        self.assertIn(("collect", "surprise", 4, 7), st.events)
        self.assertEqual(char_at(st, 4, 7), "A")

    def test_configured_surprise_activation_raises_goal_and_undo_restores(self):
        rows = self._surprise_rows()
        settings = LevelSettings(min_masks=((4, 7, 2),))
        st = GameState(rows, settings=settings)
        self.assertEqual(st.mask_goal, 2)
        st.do_move(DOWN)
        self.assertEqual(st.mask_goal, 3)
        self.assertEqual(st.mask_count, 3)
        self.assertIn(("surprise", 4, 7, 2), st.events)
        self.assertTrue(any(e[0] == "collect" and e[1] == "surprise"
                            for e in st.events))
        # Clones/quick-saves keep the raised goal and triggered state.
        clone = st.clone()
        self.assertEqual(clone.mask_goal, 3)
        self.assertEqual(st.icon_at(4, 7), PLAYER0)

        self.assertTrue(st.undo())
        self.assertEqual(st.mask_goal, 2)
        self.assertEqual(st.mask_count, 2)
        self.assertEqual(char_at(st, 4, 7), "X")
        self.assertEqual(st.active_pos(), (4, 6))
        # The surprise can be activated again after the undo.
        st.do_move(DOWN)
        self.assertIn(("surprise", 4, 7, 2), st.events)
        self.assertEqual(st.mask_goal, 3)

    def test_configured_surprise_extra_moves_are_added_and_undo_restores(self):
        rows = self._surprise_rows()
        settings = LevelSettings(extra_moves=((4, 7, 5),))
        st = GameState(rows, settings=settings)
        self.assertEqual(st.mask_goal, 3)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES)
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (4, 7))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES + 5)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES + 4)
        self.assertIn(("surprise", 4, 7, None, 5), st.events)
        self.assertEqual(st.mask_goal, 3)

        self.assertTrue(st.undo())
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES)
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(char_at(st, 4, 7), "X")
        st.do_move(DOWN)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES + 5)
        self.assertEqual(st.moves_used, 1)

    def test_configured_surprise_negative_moves_decrease_remaining_and_undo(self):
        rows = self._surprise_rows()
        settings = LevelSettings(extra_moves=((4, 7, -5),))
        st = GameState(rows, settings=settings)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES)
        st.do_move(DOWN)
        self.assertEqual(st.active_pos(), (4, 7))
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES - 6)
        self.assertEqual(st.moves_used, 6)
        self.assertEqual(st.mask_goal, 3)
        self.assertIn(("surprise", 4, 7, None, -5), st.events)

        self.assertTrue(st.undo())
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES)
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(char_at(st, 4, 7), "X")
        st.do_move(DOWN)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES - 6)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)

    def test_negative_surprise_moves_can_exhaust_remaining_moves(self):
        rows = self._surprise_rows()
        settings = LevelSettings(extra_moves=((4, 7, -500),))
        st = GameState(rows, settings=settings, max_moves=10)
        st.do_move(DOWN)
        self.assertEqual(st.moves_remaining, 0)
        self.assertEqual(st.max_moves, 10)
        self.assertEqual(st.status, STATUS_OUT_OF_MOVES)
        self.assertIn(("out_of_moves",), st.events)
        self.assertTrue(st.undo())
        self.assertEqual(st.moves_remaining, 10)
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertEqual(char_at(st, 4, 7), "X")

    def test_staged_negative_surprise_with_message_keeps_moves_consistent(self):
        rows = self._surprise_rows()
        settings = LevelSettings(messages=((4, 7, "Штраф"),),
                                 extra_moves=((4, 7, -5),))
        st = GameState(rows, settings=settings)
        staged = st.begin_active_move(DOWN)
        self.assertIsNotNone(staged)
        messages, post, _pre = staged
        self.assertEqual(messages, [("message", 4, 7, "Штраф")])
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES - 6)
        st.adopt_move_result(post)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES - 6)
        self.assertEqual(st.moves_used, 6)
        self.assertIn(("surprise", 4, 7, None, -5), st.events)

    def test_surprise_masks_and_extra_moves_apply_together(self):
        rows = self._surprise_rows()
        settings = LevelSettings(min_masks=((4, 7, 2),),
                                 extra_moves=((4, 7, 3),))
        st = GameState(rows, settings=settings)
        self.assertEqual(st.mask_goal, 2)
        st.do_move(DOWN)
        self.assertEqual(st.mask_goal, 3)
        self.assertEqual(st.mask_count, 3)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES + 3)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES + 2)
        self.assertEqual(st.moves_used, 1)
        self.assertIn(("surprise", 4, 7, 2, 3), st.events)
        self.assertTrue(st.undo())
        self.assertEqual(st.mask_goal, 2)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES)
        self.assertEqual(st.moves_used, 0)

    def test_explosion_surprise_extra_moves_and_undo(self):
        rows = room((1, 1, 15, 15), {
            (10, 10): "A", (10, 9): "b", (10, 12): "b", (11, 12): "X",
            (5, 14): "m", (6, 14): "m", (7, 14): "m", (2, 2): "B",
        })
        settings = LevelSettings(min_masks=((11, 12, 2),),
                                 extra_moves=((11, 12, 4),))
        st = GameState(rows, settings=settings)
        st.do_move(RIGHT)
        self.assertEqual(st.mask_goal, 3)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES + 4)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES + 3)
        self.assertEqual(st.moves_used, 1)
        self.assertIn(("surprise", 11, 12, 2, 4), st.events)
        self.assertTrue(st.undo())
        self.assertEqual(st.mask_goal, 2)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES)
        self.assertEqual(st.moves_used, 0)

    def test_explosion_surprise_negative_moves_and_undo(self):
        rows = room((1, 1, 15, 15), {
            (10, 10): "A", (10, 9): "b", (10, 12): "b", (11, 12): "X",
            (5, 14): "m", (6, 14): "m", (7, 14): "m", (2, 2): "B",
        })
        settings = LevelSettings(min_masks=((11, 12, 2),),
                                 extra_moves=((11, 12, -4),))
        st = GameState(rows, settings=settings)
        st.do_move(RIGHT)
        self.assertEqual(st.mask_goal, 3)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES - 5)
        self.assertEqual(st.moves_used, 5)
        self.assertIn(("surprise", 11, 12, 2, -4), st.events)
        self.assertTrue(st.undo())
        self.assertEqual(st.mask_goal, 2)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES)
        self.assertEqual(st.moves_used, 0)

    def test_staged_surprise_with_message_keeps_extra_moves_consistent(self):
        rows = self._surprise_rows()
        settings = LevelSettings(messages=((4, 7, "Секрет"),),
                                 extra_moves=((4, 7, 5),))
        st = GameState(rows, settings=settings)
        staged = st.begin_active_move(DOWN)
        self.assertIsNotNone(staged)
        messages, post, _pre = staged
        self.assertEqual(messages, [("message", 4, 7, "Секрет")])
        self.assertEqual(st.max_moves, GameState.MAX_MOVES + 5)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES + 4)
        self.assertEqual(st.moves_used, 1)
        st.adopt_move_result(post)
        self.assertEqual(st.max_moves, GameState.MAX_MOVES + 5)
        self.assertEqual(st.moves_remaining, GameState.MAX_MOVES + 4)
        self.assertEqual(st.moves_used, 1)

    def test_petarda_slides_like_doll_when_pushed_by_shield(self):
        rows = room((2, 2, 14, 14), {
            (3, 5): "A", (4, 5): "e", (8, 5): "#",
            (12, 12): "B", (13, 13): "G",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(char_at(st, 7, 5), "e")  # stopped by wall at (8, 5)
        self.assertEqual(char_at(st, 8, 5), "#")
        self.assertNotIn("explode", [e[0] for e in st.events])
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 4, 5), "e")
        self.assertEqual(st.active_pos(), (3, 5))

    def test_doll_does_not_activate_petarda(self):
        rows = room((2, 2, 14, 14), {
            (3, 5): "A", (4, 5): "d", (6, 5): "e",
            (12, 12): "B", (13, 13): "G",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(char_at(st, 5, 5), "d")  # doll stops before petarda
        self.assertEqual(char_at(st, 6, 5), "e")
        self.assertNotIn("explode", [e[0] for e in st.events])
        self.assertEqual(st.status, STATUS_PLAYING)

    def test_fish_hitting_petarda_destroys_only_itself_and_petarda(self):
        rows = room((1, 1, 15, 15), {
            (9, 5): "A", (9, 4): "s", (9, 6): "e",
            (8, 6): "m", (10, 6): "m", (2, 12): "B", (13, 13): "G",
        })
        st = GameState(rows)
        st.do_move(RIGHT)  # B vacates (9, 5): fish falls onto petarda
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], PETARDA)
        self.assertEqual((explode[2], explode[3]), (9, 6))
        self.assertEqual(explode[4], ((9, 6, PETARDA),))
        self.assertEqual(st.icon_at(9, 6), SPACE)
        self.assertEqual(st.icon_at(9, 5), SPACE)  # attacker consumed too
        self.assertEqual(st.grid.count(FISH), 0)
        self.assertEqual(st.grid.count(PETARDA), 0)
        # The adjacent masks are untouched: blast was only in its own cell.
        self.assertEqual(char_at(st, 8, 6), "m")
        self.assertEqual(char_at(st, 10, 6), "m")
        self.assertEqual(st.masks_destroyed, 0)
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 9, 4), "s")
        self.assertEqual(char_at(st, 9, 6), "e")

    def test_chicken_and_bomb_hitting_petarda_explode_only_themselves(self):
        # Chicken runs left into the petarda after the shield removes its
        # support on the right (wall at (9, 5) keeps the row closed).
        rows = room((1, 1, 15, 15), {
            (7, 5): "A", (8, 5): "c", (9, 5): "#", (5, 5): "e",
            (5, 4): "m", (5, 6): "m", (2, 12): "B", (13, 13): "G",
        })
        st = GameState(rows)
        st.do_move(UP)
        self.assertEqual(st.grid.count(CHICKEN), 0)
        self.assertEqual(st.grid.count(PETARDA), 0)
        self.assertEqual(char_at(st, 5, 4), "m")
        self.assertEqual(char_at(st, 5, 6), "m")
        self.assertEqual(st.masks_destroyed, 0)
        self.assertIn(("explode", PETARDA, 5, 5, ((5, 5, PETARDA),), LEFT),
                      st.events)

        # A falling Bomb (H-bomb) hits the petarda below: no horizontal
        # blast, both the bomb and the petarda are gone, neighbours survive.
        rows = room((1, 1, 15, 15), {
            (10, 10): "A", (10, 9): "b", (10, 12): "e",
            (9, 12): "m", (11, 12): "m", (2, 2): "B", (14, 14): "G",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.grid.count(H_BOMB), 0)
        self.assertEqual(st.grid.count(PETARDA), 0)
        self.assertEqual(char_at(st, 9, 12), "m")
        self.assertEqual(char_at(st, 11, 12), "m")
        self.assertEqual(st.masks_destroyed, 0)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], PETARDA)
        self.assertEqual(explode[4], ((10, 12, PETARDA),))

    def test_bomb_resting_on_petarda_falls_after_petarda_is_hit(self):
        st = GameState(room((1, 1, 15, 15), {
            (7, 5): "A", (8, 5): "c", (9, 5): "#",
            (5, 5): "e", (5, 4): "b",
            (2, 12): "B",
        }))
        st.do_move(UP)
        self.assertEqual(st.grid.count(PETARDA), 0)
        self.assertEqual(st.grid.count(CHICKEN), 0)
        self.assertEqual(st.icon_at(5, 15), H_BOMB)
        self.assertNotIn("b", "".join(st.to_rows()[:15]))
        explode_icons = [e[1] for e in st.events if e[0] == "explode"]
        self.assertEqual(explode_icons, [PETARDA])
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 5, 4), "b")
        self.assertEqual(char_at(st, 5, 5), "e")
        self.assertEqual(char_at(st, 8, 5), "c")

    def test_petarda_hit_releases_all_active_movers_resting_on_it(self):
        movers = {"s": "D", "b": "D", "c": "L", "p": "L",
                  "u": "R", "q": "R", "r": "U", "h": "U"}
        attackers = (("s", "D"), ("c", "L"), ("u", "R"), ("r", "U"))
        delta = {"L": (-1, 0), "R": (1, 0), "U": (0, -1), "D": (0, 1)}
        move_const = {"L": LEFT, "R": RIGHT, "U": UP, "D": DOWN}
        px, py = 8, 8

        def inside(x, y):
            return 1 <= x <= 15 and 1 <= y <= 15

        for ch, md in movers.items():
            with self.subTest(mover=ch):
                mdx, mdy = delta[md]
                mx, my = px - mdx, py - mdy
                done = False
                for ach, ad in attackers:
                    adx, ady = delta[ad]
                    bx, by = px - adx, py - ady
                    ax, ay = px - 2 * adx, py - 2 * ady
                    if not inside(ax, ay) or not inside(bx, by):
                        continue
                    occupied = {(px, py), (mx, my), (bx, by), (ax, ay)}
                    if len(occupied) != 4:
                        continue
                    perp = ("L", "R") if ad in ("U", "D") else ("U", "D")
                    for bm in perp:
                        bdx, bdy = delta[bm]
                        tx, ty = bx + bdx, by + bdy
                        if not inside(tx, ty) or (tx, ty) in occupied:
                            continue
                        st = GameState(room((1, 1, 15, 15), {
                            (px, py): "e", (mx, my): ch,
                            (bx, by): "A", (ax, ay): ach, (14, 14): "B",
                        }))
                        st.do_move(move_const[bm])
                        self.assertEqual(st.grid.count(PETARDA), 0)
                        self.assertNotEqual(char_at(st, mx, my), ch)
                        self.assertEqual("".join(st.to_rows()).count(ch), 1)
                        done = True
                        break
                    if done:
                        break
                self.assertTrue(done, f"no valid attacker setup for {ch}")

    def test_explosion_activates_configured_surprise_and_undo_rolls_back(self):
        rows = room((1, 1, 15, 15), {
            (10, 10): "A", (10, 9): "b", (10, 12): "b", (11, 12): "X",
            (5, 14): "m", (6, 14): "m", (7, 14): "m", (2, 2): "B",
        })
        settings = LevelSettings(min_masks=((11, 12, 2),))
        st = GameState(rows, settings=settings)
        self.assertEqual((st.mask_total, st.mask_goal), (3, 2))
        st.do_move(RIGHT)  # falling H-bomb explodes and clears (11, 12)
        self.assertIn(("surprise", 11, 12, 2), st.events)
        self.assertEqual(st.mask_goal, 3)
        self.assertEqual(st.icon_at(11, 12), SPACE)
        self.assertTrue(st.undo())
        self.assertEqual(st.mask_goal, 2)
        self.assertEqual(st.icon_at(11, 12), SURPRISE)

    def test_message_on_mask_fires_once_and_undo_restores_it(self):
        rows = room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "m", (6, 5): "m", (7, 5): "G", (2, 12): "B",
        })
        settings = LevelSettings(messages=((5, 5, "Первая маска"),))
        st = GameState(rows, settings=settings)
        st.do_move(RIGHT)
        self.assertEqual(st.masks_collected, 1)
        self.assertEqual([e for e in st.events if e[0] == "message"],
                         [("message", 5, 5, "Первая маска")])
        self.assertTrue(st.undo())
        st.do_move(RIGHT)
        self.assertEqual([e for e in st.events if e[0] == "message"],
                         [("message", 5, 5, "Первая маска")])
        # An unrelated second mask has no message and does not repeat it.
        st.do_move(RIGHT)
        self.assertEqual([e for e in st.events if e[0] == "message"], [])

    def test_message_on_wall_fires_once_on_bump(self):
        rows = room((4, 4, 8, 8), {
            (4, 4): "A", (5, 4): "G", (4, 7): "B",
        })
        st = GameState(rows, settings=LevelSettings(messages=((3, 4, "Стена!"),)))
        st.do_move(LEFT)
        self.assertEqual(st.active_pos(), (4, 4))
        self.assertEqual(st.moves_used, 0)
        self.assertEqual([e for e in st.events if e[0] == "message"],
                         [("message", 3, 4, "Стена!")])
        st.do_move(LEFT)
        self.assertEqual([e for e in st.events if e[0] == "message"], [])

    def test_message_on_broken_fence_restores_with_undo(self):
        rows = room((1, 1, 10, 10), {
            (4, 5): "A", (5, 5): "f", (6, 5): "G", (2, 8): "B",
        })
        st = GameState(rows, settings=LevelSettings(messages=((5, 5, "Хрусь"),)))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(char_at(st, 5, 5), "A")
        self.assertEqual([e for e in st.events if e[0] == "message"],
                         [("message", 5, 5, "Хрусь")])
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 5, 5), "f")
        st.do_move(RIGHT)
        self.assertEqual([e for e in st.events if e[0] == "message"],
                         [("message", 5, 5, "Хрусь")])

    def test_preview_move_reports_active_message_without_changing_state(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "T", (8, 5): "T", (4, 8): "B",
        })
        settings = LevelSettings(messages=((5, 5, "Вход в телепорт"),))
        st = GameState(rows, settings=settings)
        changed, messages = st.preview_move(RIGHT)
        self.assertTrue(changed)
        self.assertEqual(messages, [("message", 5, 5, "Вход в телепорт")])
        # The probe must not mutate the real state.
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.moves_used, 0)
        self.assertEqual(st.events, [])
        self.assertEqual(st.icon_at(5, 5), TELEPORT)
        # A blocked bump does not count as an object action.
        blocked_rows = room((4, 4, 8, 8), {(4, 5): "A", (4, 7): "B"})
        blocked = GameState(blocked_rows,
                            settings=LevelSettings(messages=((3, 5, "Стена"),)))
        self.assertEqual(blocked.preview_move(LEFT)[0], False)

    def test_begin_active_move_steps_onto_object_before_effect(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "G", (4, 8): "B",
        })
        settings = LevelSettings(messages=((5, 5, "Маска с секретом"),))
        st = GameState(rows, settings=settings)
        staged = st.begin_active_move(RIGHT)
        self.assertIsNotNone(staged)
        messages, post, pre = staged
        self.assertEqual(messages, [("message", 5, 5, "Маска с секретом")])
        # Intermediate state: shield is on the mask cell, pickup not applied.
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.masks_collected, 0)
        self.assertEqual(char_at(st, 5, 5), "A")
        self.assertEqual(pre.masks_collected, 0)
        self.assertEqual(pre.active_pos(), (4, 5))
        # Applying the precomputed result performs the mask pickup once.
        st.adopt_move_result(post)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.masks_collected, 1)
        self.assertEqual(char_at(st, 5, 5), "A")
        self.assertTrue(st.undo())
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.masks_collected, 0)
        self.assertEqual(char_at(st, 5, 5), "m")

    def test_exit_door_message_is_emitted_before_win_event(self):
        rows = room((4, 4, 10, 10), {
            (4, 5): "A", (5, 5): "m", (6, 5): "G", (4, 8): "B",
        })
        settings = LevelSettings(messages=((6, 5, "Дверь открыта"),))
        st = GameState(rows, settings=settings)
        st.do_move(RIGHT)
        self.assertEqual(st.masks_collected, 1)
        changed, messages = st.preview_move(RIGHT)
        self.assertTrue(changed)
        self.assertIn(("message", 6, 5, "Дверь открыта"), messages)
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_WON)
        kinds = [e[0] for e in st.events]
        self.assertIn("message", kinds)
        self.assertIn("won", kinds)
        self.assertLess(kinds.index("message"), kinds.index("won"))


class TestFirework(unittest.TestCase):
    def test_firework_slides_like_doll_and_stops_on_passive_objects(self):
        rows = room((1, 1, 15, 15), {
            (2, 15): "A", (3, 15): "F", (8, 15): "m", (14, 15): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (3, 15))
        self.assertEqual(char_at(st, 7, 15), "F")
        self.assertEqual(char_at(st, 8, 15), "m")
        self.assertNotIn("explode", [e[0] for e in st.events])
        self.assertEqual(st.moves_used, 1)
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 3, 15), "F")
        self.assertEqual(char_at(st, 2, 15), "A")

    def test_firework_hitting_bomb_explodes_cross_without_bomb_chain(self):
        rows = room((1, 1, 15, 17), {
            (2, 15): "A",
            (3, 15): "F",
            # Trigger bomb rests on a mask; the mask is diagonally outside
            # the firework cross and must survive.
            (8, 15): "b", (8, 16): "m",
            # Second bomb in the cross: destroyed, but must not explode
            # itself (its horizontal blast would hit the masks on its sides).
            (7, 16): "b", (7, 17): "#",
            (6, 16): "m", (9, 15): "m",
            # Cross cell destroyed by the firework (the left cell is the
            # vacated path the firework slid along).
            (7, 14): "m",
            # Diagonal/outer cells that must survive.
            (6, 14): "m", (8, 14): "m", (7, 13): "m",
            (14, 17): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (3, 15))
        self.assertEqual(st.moves_used, 1)
        explosions = [e for e in st.events if e[0] == "explode"]
        self.assertEqual(len(explosions), 1)
        explode = explosions[0]
        self.assertEqual(explode[1], FIREWORK)
        self.assertEqual((explode[2], explode[3]), (7, 15))
        self.assertEqual(explode[5], RIGHT)
        cells = {(x, y): icon for x, y, icon in explode[4]}
        self.assertEqual(cells, {
            (7, 15): FIREWORK,
            (7, 14): MASK,
            (7, 16): H_BOMB,
            (6, 15): SPACE,
            (8, 15): H_BOMB,
        })
        for x, y in ((7, 15), (7, 14), (7, 16), (6, 15), (8, 15)):
            self.assertEqual(char_at(st, x, y), ".")
        for x, y in ((6, 14), (8, 14), (7, 13), (6, 16), (8, 16), (9, 15)):
            self.assertEqual(char_at(st, x, y), "m")
        self.assertEqual(st.masks_destroyed, 1)
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 3, 15), "F")
        self.assertEqual(char_at(st, 8, 15), "b")
        self.assertEqual(char_at(st, 7, 16), "b")
        self.assertEqual(char_at(st, 7, 14), "m")
        self.assertEqual(char_at(st, 2, 15), "A")
        self.assertEqual(st.masks_destroyed, 0)

    def test_active_objects_hitting_firework_explode_it(self):
        # Fish falls onto the firework.
        st = GameState(room((1, 1, 15, 16), {
            (8, 12): "s", (8, 13): "A", (8, 15): "F",
            (7, 15): "m", (9, 15): "m", (8, 16): "m",
            (7, 14): "m", (9, 14): "m", (14, 16): "B",
        }))
        st.do_move(RIGHT)
        expl = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(expl[1], FIREWORK)
        self.assertEqual((expl[2], expl[3]), (8, 15))
        cells = {(x, y): icon for x, y, icon in expl[4]}
        self.assertEqual(cells[(8, 14)], FISH)
        self.assertEqual(st.grid.count(FISH), 0)
        self.assertEqual(st.grid.count(FIREWORK), 0)
        self.assertEqual(st.masks_destroyed, 3)
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 8, 12), "s")
        self.assertEqual(char_at(st, 8, 15), "F")

        # Chicken runs left into the firework.
        st = GameState(room((1, 1, 15, 15), {
            (7, 5): "A", (8, 5): "c", (6, 5): "F",
            (5, 5): "m", (6, 4): "m", (6, 6): "m",
            (5, 4): "m", (2, 12): "B",
        }))
        st.do_move(UP)
        expl = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(expl[1], FIREWORK)
        self.assertEqual((expl[2], expl[3]), (6, 5))
        cells = {(x, y): icon for x, y, icon in expl[4]}
        self.assertEqual(cells[(7, 5)], CHICKEN)
        self.assertEqual(st.grid.count(CHICKEN), 0)
        self.assertEqual(st.grid.count(FIREWORK), 0)
        self.assertEqual(st.masks_destroyed, 3)
        self.assertEqual(char_at(st, 5, 4), "m")

        # Hedgehog flies right into the firework.
        st = GameState(room((1, 1, 15, 15), {
            (6, 5): "A", (6, 6): "m", (5, 6): "u",
            (8, 6): "F", (2, 12): "B",
        }))
        st.do_move(DOWN)
        st.do_move(UP)
        expl = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(expl[1], FIREWORK)
        self.assertEqual((expl[2], expl[3]), (8, 6))
        cells = {(x, y): icon for x, y, icon in expl[4]}
        self.assertEqual(cells[(7, 6)], BALLOON)
        self.assertEqual(st.grid.count(BALLOON), 0)
        self.assertEqual(st.grid.count(FIREWORK), 0)

        # Swift rises into the firework from below.
        st = GameState(room((1, 1, 15, 15), {
            (6, 6): "A", (5, 6): "m", (5, 7): "r",
            (5, 4): "F", (2, 12): "B",
        }))
        st.do_move(LEFT)
        st.do_move(RIGHT)
        expl = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(expl[1], FIREWORK)
        self.assertEqual((expl[2], expl[3]), (5, 4))
        cells = {(x, y): icon for x, y, icon in expl[4]}
        self.assertEqual(cells[(5, 5)], SWIFT)
        self.assertEqual(st.grid.count(SWIFT), 0)
        self.assertEqual(st.grid.count(FIREWORK), 0)

    def test_pushing_fish_into_firework_explodes_it(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 15): "A", (5, 15): "s", (6, 15): "F", (14, 15): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (4, 15))
        self.assertEqual(st.moves_used, 1)
        self.assertEqual(st.grid.count(FIREWORK), 0)
        self.assertEqual(st.grid.count(FISH), 0)
        expl = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(expl[1], FIREWORK)
        self.assertEqual((expl[2], expl[3]), (6, 15))
        cells = {(x, y): icon for x, y, icon in expl[4]}
        self.assertEqual(cells[(5, 15)], FISH)
        self.assertEqual(cells[(6, 15)], FIREWORK)
        self.assertTrue(st.undo())
        self.assertEqual(char_at(st, 5, 15), "s")
        self.assertEqual(char_at(st, 6, 15), "F")

    def test_pushing_firework_into_adjacent_bomb_hits_the_pusher(self):
        rows = room((1, 1, 15, 16), {
            (2, 15): "A", (3, 15): "F",
            (4, 15): "b", (4, 16): "m",
            (14, 16): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertFalse(st.alive[0])
        self.assertTrue(st.alive[1])
        self.assertEqual(st.cur, 1)
        self.assertEqual(st.active_pos(), (14, 16))
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], FIREWORK)
        self.assertEqual((explode[2], explode[3]), (3, 15))
        cells = {(x, y): icon for x, y, icon in explode[4]}
        self.assertIn((2, 15), cells)
        self.assertIn((4, 15), cells)
        self.assertEqual(cells[(2, 15)], PLAYER0)
        self.assertEqual(cells[(4, 15)], H_BOMB)
        self.assertEqual(st.icon_at(2, 15), SPACE)
        self.assertEqual(st.icon_at(3, 15), SPACE)
        self.assertEqual(st.icon_at(4, 15), SPACE)
        self.assertEqual(char_at(st, 4, 16), "m")
        self.assertIn(("death", 0, 3, 15), st.events)
        self.assertTrue(st.undo())
        self.assertEqual(st.cur, 0)
        self.assertEqual(char_at(st, 2, 15), "A")
        self.assertEqual(char_at(st, 3, 15), "F")
        self.assertEqual(char_at(st, 4, 15), "b")

    def test_firework_sliding_into_second_shield_explodes_it(self):
        rows = room((1, 1, 15, 15), {
            (2, 15): "A", (3, 15): "F", (8, 15): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.status, STATUS_PLAYING)
        self.assertTrue(st.alive[0])
        self.assertFalse(st.alive[1])
        self.assertEqual(st.active_pos(), (3, 15))
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], FIREWORK)
        self.assertEqual((explode[2], explode[3]), (7, 15))
        cells = {(x, y): icon for x, y, icon in explode[4]}
        self.assertEqual(cells[(8, 15)], PLAYER1)
        self.assertEqual(st.grid.count(PLAYER1), 0)
        self.assertIn(("death", 1, 7, 15), st.events)

    def test_firework_and_petarda_trigger_each_other(self):
        # Firework slides into a petarda: firework explodes in place.
        rows = room((1, 1, 15, 15), {
            (2, 15): "A", (3, 15): "F", (8, 15): "e", (14, 15): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (3, 15))
        self.assertEqual(st.grid.count(FIREWORK), 0)
        self.assertEqual(st.grid.count(PETARDA), 0)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], FIREWORK)
        self.assertEqual((explode[2], explode[3]), (7, 15))

        # A pushed petarda slides into a stationary firework: the firework
        # explodes at its own cell and destroys the petarda.
        rows = room((1, 1, 15, 15), {
            (2, 15): "A", (3, 15): "e", (8, 15): "F", (14, 15): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (3, 15))
        self.assertEqual(st.grid.count(FIREWORK), 0)
        self.assertEqual(st.grid.count(PETARDA), 0)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertEqual(explode[1], FIREWORK)
        self.assertEqual((explode[2], explode[3]), (8, 15))

    def test_firework_blast_releases_all_active_movers_resting_on_petarda(self):
        movers = {"s": "D", "b": "D", "c": "L", "p": "L",
                  "u": "R", "q": "R", "r": "U", "h": "U"}
        delta = {"L": (-1, 0), "R": (1, 0), "U": (0, -1), "D": (0, 1)}
        move_const = {"L": LEFT, "R": RIGHT, "U": UP, "D": DOWN}
        opposite = {"L": "R", "R": "L", "U": "D", "D": "U"}
        px, py = 8, 8
        for ch, md in movers.items():
            with self.subTest(mover=ch):
                dx, dy = delta[md]
                mx, my = px - dx, py - dy
                fx, fy = px + dx, py + dy
                bx, by = px + 2 * dx, py + 2 * dy
                st = GameState(room((1, 1, 15, 15), {
                    (px, py): "e", (mx, my): ch, (fx, fy): "F",
                    (bx, by): "A", (14, 14): "B",
                }))
                # The shield pushes the firework into the petarda; the
                # explosion clears the petarda and must release the mover.
                st.do_move(move_const[opposite[md]])
                explode = next(e for e in st.events if e[0] == "explode")
                self.assertEqual(explode[1], FIREWORK)
                self.assertEqual(st.grid.count(PETARDA), 0)
                self.assertNotEqual(char_at(st, mx, my), ch)
                self.assertEqual("".join(st.to_rows()).count(ch), 1)

    def test_falling_bomb_touching_firework_explodes_it_without_chain(self):
        rows = room((1, 1, 15, 16), {
            (8, 12): "b", (8, 13): "A", (8, 15): "F",
            (7, 15): "m", (9, 15): "m", (8, 16): "m",
            (7, 14): "m", (9, 14): "m",
            (14, 16): "B",
        })
        st = GameState(rows)
        st.do_move(RIGHT)  # shield leaves (8,13); bomb falls onto firework
        self.assertEqual(st.active_pos(), (9, 13))
        explosions = [e for e in st.events if e[0] == "explode"]
        self.assertEqual(len(explosions), 1)
        explode = explosions[0]
        self.assertEqual(explode[1], FIREWORK)
        self.assertEqual((explode[2], explode[3]), (8, 15))
        cells = {(x, y): icon for x, y, icon in explode[4]}
        self.assertEqual(cells[(8, 14)], H_BOMB)
        for x, y in ((8, 15), (8, 14), (8, 16), (7, 15), (9, 15)):
            self.assertEqual(char_at(st, x, y), ".")
        for x, y in ((7, 14), (9, 14)):
            self.assertEqual(char_at(st, x, y), "m")
        self.assertEqual(st.masks_destroyed, 3)


class TestCrystal(unittest.TestCase):
    def test_crystal_holds_resting_and_pushed_active_elements(self):
        # A resting fish / bomb on top of the crystal does not break it.
        for ch, icon in (("s", FISH), ("b", H_BOMB)):
            with self.subTest(resting=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (5, 5): ch, (5, 6): "K",
                    (2, 12): "A", (4, 12): "B",
                }))
                self.assertEqual(st.icon_at(5, 5), icon)
                st.do_move(RIGHT)
                self.assertEqual(st.icon_at(5, 5), icon)
                self.assertEqual(st.icon_at(5, 6), CRYSTAL)
                self.assertNotIn("explode", [e[0] for e in st.events])

        # Pushing a fish/bomb horizontally onto the crystal as a support
        # holds it on top without shattering the crystal.
        for ch, icon in (("s", FISH), ("b", H_BOMB)):
            with self.subTest(pushed=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (4, 5): "A", (5, 5): ch, (5, 6): "m",
                    (6, 6): "K", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertEqual(st.active_pos(), (5, 5))
                self.assertEqual(st.icon_at(6, 5), icon)
                self.assertEqual(st.icon_at(6, 6), CRYSTAL)
                self.assertNotIn("crystal_destroyed",
                                 [e[0] for e in st.events])
                self.assertNotIn("explode", [e[0] for e in st.events])
                self.assertEqual(st.moves_used, 1)

        # Pushing an active element into the crystal's side is blocked and
        # does not break it either.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "s", (6, 5): "K", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
        self.assertEqual(st.icon_at(5, 5), FISH)
        self.assertEqual(st.icon_at(6, 5), CRYSTAL)
        self.assertNotIn("crystal_destroyed", [e[0] for e in st.events])

    def test_crystal_shatters_when_struck_by_moving_fish_or_bomb(self):
        # The mover falls one cell and then hits the crystal like a fence;
        # both fish and bomb pass through, and the bomb does not explode.
        for ch, icon in (("s", FISH), ("b", H_BOMB)):
            with self.subTest(mover=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (6, 6): "A", (5, 6): "m", (5, 5): ch,
                    (5, 7): "K", (2, 12): "B",
                }))
                st.do_move(LEFT)   # pick the supporting mask
                st.do_move(RIGHT)  # step away; mover falls onto the crystal
                self.assertEqual(st.active_pos(), (6, 6))
                self.assertEqual(st.grid.count(CRYSTAL), 0)
                self.assertIn(("crystal_destroyed", 5, 7), st.events)
                self.assertEqual(st.icon_at(5, 15), icon)
                self.assertNotIn("explode", [e[0] for e in st.events])
                self.assertEqual(st.masks_collected, 1)
                self.assertNotIn("K", "".join(st.to_rows()))

    def test_shield_cannot_break_crystal(self):
        # Walking into the crystal: blocked, crystal stays, move fails.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "K", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
        self.assertEqual(st.icon_at(5, 5), CRYSTAL)
        self.assertNotIn("crystal_destroyed", [e[0] for e in st.events])

    def test_crystal_stops_doll_petarda_and_firework(self):
        for obj in ("d", "e", "F"):
            with self.subTest(obj=obj):
                st = GameState(room((1, 1, 15, 15), {
                    (2, 5): "A", (3, 5): obj, (6, 5): "K", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertEqual(st.active_pos(), (3, 5))
                self.assertEqual(st.moves_used, 1)
                self.assertEqual(char_at(st, 5, 5), obj)
                self.assertEqual(st.icon_at(6, 5), CRYSTAL)
                self.assertNotIn("crystal_destroyed",
                                 [e[0] for e in st.events])
                self.assertNotIn("explode", [e[0] for e in st.events])

        # A directly adjacent crystal simply blocks the push.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "d", (6, 5): "K", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
        self.assertEqual(st.icon_at(5, 5), DOLL)
        self.assertEqual(st.icon_at(6, 5), CRYSTAL)

    def test_stone_idol_shatters_crystal_and_continues_sliding(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "K", (7, 5): "#", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.icon_at(5, 5), PLAYER0)
        self.assertEqual(st.grid.count(CRYSTAL), 0)
        self.assertEqual(st.grid.count(RAM), 0)
        self.assertIn(("crystal_destroyed", 6, 5), st.events)
        self.assertIn(("wall_cracked", 7, 5), st.events)
        self.assertEqual(st.icon_at(7, 5), CRACKED_WALL)
        self.assertEqual(st.moves_used, 1)

    def test_explosion_destroys_crystal(self):
        st = GameState(room((1, 1, 15, 15), {
            (10, 10): "A", (10, 9): "b", (10, 12): "b",
            (9, 12): "K", (2, 14): "B",
        }))
        st.do_move(RIGHT)  # falling bomb hits the lower bomb; blast clears (9,12)
        self.assertEqual(st.icon_at(9, 12), SPACE)
        self.assertEqual(st.grid.count(CRYSTAL), 0)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertIn((9, 12, CRYSTAL), explode[4])
        self.assertIn(("crystal_destroyed", 9, 12), st.events)
        self.assertTrue(st.undo())
        self.assertEqual(st.icon_at(9, 12), CRYSTAL)


class TestObsidian(unittest.TestCase):
    def test_obsidian_holds_resting_and_pushed_active_elements(self):
        # A resting fish / bomb on top of the obsidian does not break it.
        for ch, icon in (("s", FISH), ("b", H_BOMB)):
            with self.subTest(resting=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (5, 5): ch, (5, 6): "O",
                    (2, 12): "A", (4, 12): "B",
                }))
                self.assertEqual(st.icon_at(5, 5), icon)
                st.do_move(RIGHT)
                self.assertEqual(st.icon_at(5, 5), icon)
                self.assertEqual(st.icon_at(5, 6), OBSIDIAN)
                self.assertNotIn("explode", [e[0] for e in st.events])
                self.assertNotIn("obsidian_destroyed",
                                 [e[0] for e in st.events])

        # Pushing a fish/bomb horizontally onto the obsidian as a support
        # holds it on top without shattering the obsidian.
        for ch, icon in (("s", FISH), ("b", H_BOMB)):
            with self.subTest(pushed=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (4, 5): "A", (5, 5): ch, (5, 6): "m",
                    (6, 6): "O", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertEqual(st.active_pos(), (5, 5))
                self.assertEqual(st.icon_at(6, 5), icon)
                self.assertEqual(st.icon_at(6, 6), OBSIDIAN)
                self.assertNotIn("obsidian_destroyed",
                                 [e[0] for e in st.events])
                self.assertNotIn("explode", [e[0] for e in st.events])
                self.assertEqual(st.moves_used, 1)

    def test_fish_and_birds_cannot_break_obsidian(self):
        fixtures = (
            ("s", FISH, {
                (6, 6): "A", (5, 6): "m", (5, 5): "s",
                (5, 7): "O", (2, 12): "B",
            }, LEFT, RIGHT, (5, 6), (5, 7)),
            ("c", CHICKEN, {
                (4, 6): "A", (4, 5): "m", (5, 5): "c",
                (3, 5): "O", (2, 12): "B",
            }, UP, DOWN, (4, 5), (3, 5)),
            ("r", SWIFT, {
                (6, 4): "A", (5, 4): "m", (5, 5): "r",
                (5, 3): "O", (2, 12): "B",
            }, LEFT, RIGHT, (5, 4), (5, 3)),
            ("u", BALLOON, {
                (6, 6): "A", (6, 5): "m", (5, 5): "u",
                (7, 5): "O", (2, 12): "B",
            }, UP, DOWN, (6, 5), (7, 5)),
        )
        for ch, icon, placements, first, second, stop, crystal in fixtures:
            with self.subTest(mover=ch):
                st = GameState(room((1, 1, 15, 15), placements))
                st.do_move(first)
                st.do_move(second)
                self.assertEqual(st.icon_at(*stop), icon)
                self.assertEqual(st.icon_at(*crystal), OBSIDIAN)
                self.assertEqual(st.grid.count(OBSIDIAN), 1)
                self.assertNotIn("obsidian_destroyed",
                                 [e[0] for e in st.events])
                self.assertNotIn("explode", [e[0] for e in st.events])
                self.assertEqual(st.moves_used, 2)
                self.assertTrue(st.undo())
                self.assertEqual(st.icon_at(*crystal), OBSIDIAN)
                self.assertEqual(st.moves_used, 1)

    def test_moving_bombs_break_obsidian_without_exploding(self):
        fixtures = (
            ("b", H_BOMB, {
                (6, 6): "A", (5, 6): "m", (5, 5): "b",
                (5, 7): "O", (2, 12): "B",
            }, LEFT, RIGHT, (5, 7), (5, 15)),
            ("p", V_BOMB, {
                (4, 6): "A", (4, 5): "m", (5, 5): "p",
                (3, 5): "O", (2, 12): "B",
            }, UP, DOWN, (3, 5), (1, 5)),
            ("h", UP_BOMB, {
                (6, 4): "A", (5, 4): "m", (5, 5): "h",
                (5, 3): "O", (2, 12): "B",
            }, LEFT, RIGHT, (5, 3), (5, 1)),
            ("q", RIGHT_BOMB, {
                (6, 6): "A", (6, 5): "m", (5, 5): "q",
                (7, 5): "O", (2, 12): "B",
            }, UP, DOWN, (7, 5), (15, 5)),
        )
        for ch, icon, placements, first, second, crystal, finish in fixtures:
            with self.subTest(bomb=ch):
                st = GameState(room((1, 1, 15, 15), placements))
                st.do_move(first)
                st.do_move(second)
                self.assertEqual(st.grid.count(OBSIDIAN), 0)
                self.assertIn(("obsidian_destroyed", *crystal), st.events)
                self.assertNotIn("explode", [e[0] for e in st.events])
                self.assertEqual(st.icon_at(*finish), icon)
                self.assertEqual(st.grid.count(icon), 1)
                self.assertEqual(st.moves_used, 2)
                self.assertTrue(st.undo())
                self.assertEqual(st.icon_at(*crystal), OBSIDIAN)
                self.assertEqual(st.icon_at(5, 5), icon)
                self.assertEqual(st.grid.count(OBSIDIAN), 1)

    def test_shield_pushed_objects_and_sliders_cannot_break_obsidian(self):
        # Pushing a fish/bomb into the obsidian's side is blocked.
        for ch, icon in (("s", FISH), ("b", H_BOMB)):
            with self.subTest(pushed=ch):
                st = GameState(room((1, 1, 15, 15), {
                    (4, 5): "A", (5, 5): ch, (6, 5): "O", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertEqual((st.active_pos(), st.moves_used),
                                 ((4, 5), 0))
                self.assertEqual(st.icon_at(5, 5), icon)
                self.assertEqual(st.icon_at(6, 5), OBSIDIAN)
                self.assertNotIn("obsidian_destroyed",
                                 [e[0] for e in st.events])

        # Walking into the obsidian: blocked, obsidian stays, move fails.
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "O", (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual((st.active_pos(), st.moves_used), ((4, 5), 0))
        self.assertEqual(st.icon_at(5, 5), OBSIDIAN)
        self.assertNotIn("obsidian_destroyed", [e[0] for e in st.events])

        # Doll, petarda and firework stop in front of the obsidian.
        for obj in ("d", "e", "F"):
            with self.subTest(obj=obj):
                st = GameState(room((1, 1, 15, 15), {
                    (2, 5): "A", (3, 5): obj, (6, 5): "O", (2, 12): "B",
                }))
                st.do_move(RIGHT)
                self.assertEqual(st.active_pos(), (3, 5))
                self.assertEqual(st.moves_used, 1)
                self.assertEqual(char_at(st, 5, 5), obj)
                self.assertEqual(st.icon_at(6, 5), OBSIDIAN)
                self.assertNotIn("obsidian_destroyed",
                                 [e[0] for e in st.events])
                self.assertNotIn("explode", [e[0] for e in st.events])

    def test_stone_idol_shatters_obsidian_and_continues_sliding(self):
        st = GameState(room((1, 1, 15, 15), {
            (4, 5): "A", (5, 5): "i", (6, 5): "O", (7, 5): "#",
            (2, 12): "B",
        }))
        st.do_move(RIGHT)
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.icon_at(5, 5), PLAYER0)
        self.assertEqual(st.grid.count(OBSIDIAN), 0)
        self.assertEqual(st.grid.count(RAM), 0)
        self.assertIn(("obsidian_destroyed", 6, 5), st.events)
        self.assertIn(("wall_cracked", 7, 5), st.events)
        self.assertEqual(st.icon_at(7, 5), CRACKED_WALL)
        self.assertEqual(st.moves_used, 1)
        self.assertTrue(st.undo())
        self.assertEqual(st.active_pos(), (4, 5))
        self.assertEqual(st.icon_at(5, 5), RAM)
        self.assertEqual(st.icon_at(6, 5), OBSIDIAN)
        self.assertEqual(st.icon_at(7, 5), WALL)

    def test_explosion_destroys_obsidian(self):
        st = GameState(room((1, 1, 15, 15), {
            (10, 10): "A", (10, 9): "b", (10, 12): "b",
            (9, 12): "O", (2, 14): "B",
        }))
        st.do_move(RIGHT)  # falling bomb hits the lower bomb; blast clears (9,12)
        self.assertEqual(st.icon_at(9, 12), SPACE)
        self.assertEqual(st.grid.count(OBSIDIAN), 0)
        explode = next(e for e in st.events if e[0] == "explode")
        self.assertIn((9, 12, OBSIDIAN), explode[4])
        self.assertIn(("obsidian_destroyed", 9, 12), st.events)
        self.assertTrue(st.undo())
        self.assertEqual(st.icon_at(9, 12), OBSIDIAN)


class TestDenseFog(unittest.TestCase):
    def _rows(self):
        return room((1, 1, 25, 25), {
            (5, 5): "A", (20, 20): "B", (24, 24): "G",
        })

    def test_initial_fog_clears_only_around_shields(self):
        settings = LevelSettings(dense_fog=(
            (6, 5), (6, 6), (21, 20), (7, 7), (15, 15),
        ))
        st = GameState(self._rows(), settings=settings)
        # Orthogonal and diagonal neighbours of B and A are revealed at start.
        self.assertEqual(st.dense_fog, {(7, 7), (15, 15)})
        self.assertEqual(st.events, [])

    def test_adjacent_shield_clears_fog_and_undo_restores_it(self):
        settings = LevelSettings(dense_fog=((8, 5), (7, 6), (15, 15)))
        st = GameState(self._rows(), settings=settings)
        self.assertEqual(st.dense_fog, {(8, 5), (7, 6), (15, 15)})

        st.do_move(RIGHT)  # B (5,5) -> (6,5): diagonal (7,6) clears
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertEqual(st.dense_fog, {(8, 5), (15, 15)})
        self.assertIn(("dense_fog_cleared", 7, 6), st.events)

        st.do_move(RIGHT)  # B (6,5) -> (7,5): (8,5) is now adjacent
        self.assertEqual(st.active_pos(), (7, 5))
        self.assertEqual(st.dense_fog, {(15, 15)})
        self.assertIn(("dense_fog_cleared", 8, 5), st.events)

        self.assertTrue(st.undo())
        self.assertEqual(st.active_pos(), (6, 5))
        self.assertEqual(st.dense_fog, {(8, 5), (15, 15)})
        self.assertTrue(st.undo())
        self.assertEqual(st.active_pos(), (5, 5))
        self.assertEqual(st.dense_fog, {(8, 5), (7, 6), (15, 15)})
        # Repeating the action clears the fog again after the undo.
        st.do_move(RIGHT)
        self.assertEqual(st.dense_fog, {(8, 5), (15, 15)})

    def test_sun_clears_all_dense_fog_and_undo_brings_it_back(self):
        rows = room((1, 1, 20, 20), {
            (5, 5): "A", (6, 5): "*", (18, 18): "B", (19, 19): "G",
        })
        settings = LevelSettings(dense_fog=((10, 10), (11, 11)))
        st = GameState(rows, settings=settings)
        self.assertEqual(st.dense_fog, {(10, 10), (11, 11)})
        st.do_move(RIGHT)  # collect the little sun
        self.assertTrue(st.sun_found)
        self.assertEqual(st.dense_fog, set())
        self.assertIn(("dense_fog_cleared", 10, 10), st.events)
        self.assertIn(("dense_fog_cleared", 11, 11), st.events)
        self.assertTrue(st.undo())
        self.assertFalse(st.sun_found)
        self.assertEqual(st.dense_fog, {(10, 10), (11, 11)})
        self.assertEqual(char_at(st, 6, 5), "*")
        # The next move collects the returned sun once more.
        st.do_move(RIGHT)
        self.assertTrue(st.sun_found)
        self.assertEqual(st.dense_fog, set())

    def test_clone_and_quick_save_state_keep_dense_fog(self):
        settings = LevelSettings(dense_fog=((8, 5), (15, 15)))
        st = GameState(self._rows(), settings=settings)
        clone = st.clone()
        self.assertEqual(clone.dense_fog, st.dense_fog)
        self.assertIsNot(clone.dense_fog, st.dense_fog)
        clone.do_move(RIGHT)
        clone.do_move(RIGHT)
        self.assertNotIn((8, 5), clone.dense_fog)
        self.assertIn((8, 5), st.dense_fog)
        self.assertTrue(st.undo() is False)  # no moves recorded yet


if __name__ == "__main__":
    unittest.main()
