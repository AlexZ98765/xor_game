"""Tests for map validation, templates and pack file formats."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from xorclone import levelkit
from xorclone.engine import GameState
from xorclone.levelkit import (
    MAP_FORMAT,
    MapFileError,
    TILE_NAMES,
    TILE_ORDER,
    export_embedded_maps,
    gravity_support_errors,
    gravity_support_problems,
    levels_from_data,
    levels_from_json,
    load_map_file,
    load_map_text,
    pack_to_json,
    render_python_module,
    renumber,
    save_map_file,
    template_level,
    validate_level,
    validate_rows,
)
from xorclone.maps import LEVEL_COUNT, Level, LevelSettings, embedded_levels


class TestValidate(unittest.TestCase):
    def test_template_and_embedded_maps_are_valid(self):
        self.assertTrue(validate_rows(template_level().rows).ok)
        for lv in embedded_levels():
            with self.subTest(level=lv.number):
                v = validate_rows(lv.rows)
                self.assertTrue(v.ok, v.errors)
                self.assertTrue(v.warnings is not None)

    def test_errors_for_rows_size_chars_and_objects(self):
        rows = list(template_level().rows)
        self.assertIn("32", " ".join(validate_rows(rows[:31]).errors))
        bad = list(rows)
        bad[5] = bad[5][:30] + "."
        self.assertTrue(any("длиной" in e for e in validate_rows(bad).errors))
        bad = list(rows)
        bad[5] = bad[5][:5] + "Z" + bad[5][6:]
        self.assertTrue(any("Неизвестный символ" in e for e in validate_rows(bad).errors))

        no_b = [r.replace("A", ".") for r in rows]
        self.assertTrue(any("Квестор" in e for e in validate_rows(no_b).errors))
        no_a = [r.replace("B", ".") for r in rows]
        self.assertTrue(any("Магус" in e for e in validate_rows(no_a).errors))
        no_g = [r.replace("G", ".") for r in rows]
        self.assertTrue(any("выход" in e for e in validate_rows(no_g).errors))

    def test_border_must_be_closed(self):
        rows = list(template_level().rows)
        rows[0] = "." + rows[0][1:]
        v = validate_rows(rows)
        self.assertFalse(v.ok)
        self.assertTrue(any("рамка" in e for e in v.errors))

    def test_enforce_border_walls_repairs_only_the_frame(self):
        self.assertTrue(levelkit.is_border_cell(0, 0))
        self.assertTrue(levelkit.is_border_cell(31, 15))
        self.assertTrue(levelkit.is_border_cell(15, 31))
        self.assertFalse(levelkit.is_border_cell(1, 1))
        self.assertFalse(levelkit.is_border_cell(30, 30))
        original = template_level().rows
        rows = [list(r) for r in original]
        rows[0] = ["m"] * 32
        rows[31] = ["."] * 32
        rows[10][0] = "A"
        rows[10][31] = "G"
        rows[5][31] = "!"  # an existing wall variant on the frame is kept
        fixed = levelkit.enforce_border_walls("".join(r) for r in rows)
        self.assertEqual(len(fixed), 32)
        self.assertTrue(set(fixed[0]) <= {"#", "!"})
        self.assertTrue(set(fixed[31]) <= {"#", "!"})
        self.assertEqual(fixed[5][31], "!")
        self.assertEqual(fixed[10][0], "#")
        self.assertEqual(fixed[10][31], "#")
        for y in range(1, 31):
            self.assertEqual(fixed[y][1:31], original[y][1:31])
        # short and malformed input is padded to a 32x32 walled grid
        short = levelkit.enforce_border_walls(["...", "A"])
        self.assertEqual(len(short), 32)
        self.assertTrue(all(len(r) == 32 for r in short))
        self.assertTrue(set(short[0]) <= {"#", "!"})
        self.assertTrue(set(short[1]) <= {"#", "!"})
        self.assertTrue(all(r == "#" * 32 for r in short[2:]))

    def test_warnings_for_teleports_and_map_pieces(self):
        rows = [list(r) for r in template_level().rows]
        rows[10][10] = "T"
        lv = Level(1, "One teleport", tuple("".join(r) for r in rows))
        v = validate_level(lv)
        self.assertTrue(v.ok)
        self.assertTrue(any("не имеет пары" in w for w in v.warnings), v.warnings)
        # two unassigned teleports form the default pair without warnings
        rows[10][12] = "T"
        lv = Level(2, "Default pair", tuple("".join(r) for r in rows))
        v2 = validate_level(lv)
        self.assertTrue(v2.ok)
        self.assertFalse(any("телепорт" in w.lower() for w in v2.warnings), v2.warnings)
        # one map piece warns
        rows[10][12] = "."
        rows[12][12] = "t"
        v3 = validate_rows(["".join(r) for r in rows])
        self.assertTrue(any("Фрагмент" in w for w in v3.warnings))

    def test_teleport_ids_pairs_and_entry_only_validation(self):
        rows = [list(r) for r in template_level().rows]
        # Classic pair T plus two configurable P pairs with explicit IDs.
        for x in (10, 11):
            rows[10][x] = "T"
        rows[12][10] = rows[12][11] = "P"
        rows[14][10] = rows[14][11] = "P"
        map_rows = tuple("".join(r) for r in rows)
        settings = LevelSettings(teleports=(
            (10, 12, 5, True), (11, 12, 5, False),
            (10, 14, 7, False), (11, 14, 7, False),
        ))
        lv = Level(1, "Pairs", map_rows, settings)
        v = validate_level(lv)
        self.assertTrue(v.ok, v.errors)
        self.assertFalse(any("телепорт" in w.lower() for w in v.warnings), v.warnings)

        # Same positive ID on a single P pad: warning, does not work.
        base = [list(r) for r in template_level().rows]
        for x in (10, 11):
            base[10][x] = "T"
        base[12][10] = "P"
        one_rows = tuple("".join(r) for r in base)
        one = Level(2, "One ID", one_rows, LevelSettings(teleports=(
            (10, 12, 5, False),
        )))
        v = validate_level(one)
        self.assertTrue(v.ok)
        self.assertTrue(any("не имеет пары" in w and "5" in w for w in v.warnings),
                        v.warnings)

        # Three P pads with the same positive ID: hard error.
        three = [list(r) for r in template_level().rows]
        three[10][10] = three[10][11] = "T"
        three[12][10] = three[12][11] = three[12][12] = "P"
        bad3 = Level(3, "Three", tuple("".join(r) for r in three),
                     LevelSettings(teleports=(
                         (10, 12, 5, False), (11, 12, 5, False),
                         (12, 12, 5, False),
                     )))
        v = validate_level(bad3)
        self.assertFalse(v.ok)
        self.assertTrue(any("идентификатор пары 5" in e and "3" in e
                            for e in v.errors), v.errors)

        # More than two P pads without IDs: error until IDs are assigned.
        raw = [list(r) for r in template_level().rows]
        for x in (10, 11):
            raw[10][x] = "T"
        for x in (10, 11, 12, 13):
            raw[12][x] = "P"
        bad_unassigned = Level(4, "No IDs", tuple("".join(r) for r in raw))
        v = validate_level(bad_unassigned)
        self.assertFalse(v.ok)
        self.assertTrue(any("без идентификатора" in e for e in v.errors), v.errors)

        # Both P pads of a pair cannot be entry-only at once.
        both_base = [list(r) for r in template_level().rows]
        both_base[10][10] = both_base[10][11] = "T"
        both_base[12][10] = both_base[12][11] = "P"
        both_rows = tuple("".join(r) for r in both_base)
        both_entry = Level(5, "Entry both", both_rows, LevelSettings(teleports=(
            (10, 12, 5, True), (11, 12, 5, True),
        )))
        v = validate_level(both_entry)
        self.assertFalse(v.ok)
        self.assertTrue(any("только вход" in e for e in v.errors), v.errors)

        # Classic T cannot be configured, and only a pair of T is allowed.
        wrong_cell = Level(6, "Wrong", map_rows, LevelSettings(teleports=(
            (10, 12, 5, False), (11, 12, 5, False),
            (10, 14, 7, False), (11, 14, 7, False),
            (10, 10, 9, False),
        )))
        v = validate_level(wrong_cell)
        self.assertFalse(v.ok)
        self.assertTrue(any("не к объекту Портал" in e for e in v.errors), v.errors)

        too_many_classic = [list(r) for r in template_level().rows]
        for x in (10, 11, 12):
            too_many_classic[10][x] = "T"
        v = validate_level(Level(7, "Three T",
                                 tuple("".join(r) for r in too_many_classic)))
        self.assertFalse(v.ok)
        self.assertTrue(any("Телепорт (T)" in e and "парой" in e
                            for e in v.errors), v.errors)

    def test_hard_limits_for_map_pieces_and_teleport_warnings(self):
        rows = [list(r) for r in template_level().rows]
        for x in (10, 11):
            rows[10][x] = "T"
        for x in (10, 11, 12, 13):
            rows[11][x] = "t"
        ok_rows = ["".join(r) for r in rows]
        v = validate_rows(ok_rows, check_gravity=True)
        self.assertTrue(v.ok, v.errors)
        self.assertFalse(any("телепорт" in w.lower() for w in v.warnings))
        self.assertFalse(any("Фрагмент" in w for w in v.warnings))
        # Many new teleports P are allowed when they are paired by IDs.
        extra = [list(r) for r in rows]
        for y in (13, 14, 15):
            extra[y][10] = "P"
            extra[y][11] = "P"
        pairs = []
        for i, y in enumerate((13, 14, 15), start=1):
            pairs.append((10, y, 20 + i, i == 1))
            pairs.append((11, y, 20 + i, False))
        v = validate_level(Level(1, "Many", tuple("".join(r) for r in extra),
                                 LevelSettings(teleports=tuple(pairs))))
        self.assertTrue(v.ok, v.errors)
        self.assertFalse(any("телепорт" in w.lower() for w in v.warnings), v.warnings)
        # a fifth map piece is a hard error
        rows[11][14] = "t"
        v = validate_rows(["".join(r) for r in rows])
        self.assertFalse(v.ok)
        self.assertTrue(any("Фрагментов карты не может быть больше 4" in e
                            for e in v.errors), v.errors)
        # fewer pieces still only warn, not error
        rows[11][14] = "."
        rows[11][13] = "."
        v = validate_rows(["".join(r) for r in rows])
        self.assertTrue(v.ok, v.errors)
        self.assertTrue(any("Фрагмент" in w for w in v.warnings))

    def test_validation_helpers(self):
        lv = template_level("X")
        self.assertEqual(lv.number, 1)
        self.assertTrue(levelkit.validate_level(lv).ok)
        v = levelkit.validate_rows([])
        self.assertFalse(v.ok)
        self.assertIn("Ошибки", v.summary())
        ok = levelkit.validate_level(lv)
        self.assertEqual(ok.shields, (1, 1))
        self.assertEqual(ok.summary(), "Карта корректна")
        self.assertTrue(GameState(lv.rows) is not None)

    def test_gravity_world_rules_are_enforced_on_request(self):
        from tests.helpers import make_rows

        def rows_with(**placements):
            base = {(4, 4): "A", (5, 4): "B", (8, 4): "G", (9, 4): "m"}
            base.update({tuple(map(int, k.split(","))): v for k, v in placements.items()})
            return make_rows(((4, 4, 20, 18),), base)

        # fish on floor: invalid only when the gravity rule is requested
        floating = rows_with(**{"6,8": "s"})
        self.assertTrue(validate_rows(floating).ok)
        v = validate_rows(floating, check_gravity=True)
        self.assertFalse(v.ok)
        self.assertTrue(any("Рыба" in e and "опора" in e for e in v.errors), v.errors)
        problems = gravity_support_problems(floating)
        self.assertEqual([(x, y) for x, y, _ in problems], [(6, 8)])
        # a wall, a mask or an H-field below makes it valid
        for support in ("#", "m", "g", "d", "K", "O"):
            with self.subTest(support=support):
                rows = rows_with(**{"6,8": "s", f"6,9": support})
                self.assertTrue(validate_rows(rows, check_gravity=True).ok,
                                validate_rows(rows, check_gravity=True).errors)
        # a V-field passes things downward, so it is not a support for s/b
        for obj in ("s", "b"):
            with self.subTest(obj=obj):
                rows = rows_with(**{"6,8": obj, "6,9": "w"})
                self.assertFalse(validate_rows(rows, check_gravity=True).ok)
        # H-bombs need support below as well; an H-field is firm
        self.assertFalse(validate_rows(rows_with(**{"10,8": "b"}),
                                       check_gravity=True).ok)
        self.assertTrue(validate_rows(rows_with(**{"10,8": "b", "10,9": "g"}),
                                      check_gravity=True).ok)

        # chicken / V-bomb must lean against firm support on their LEFT
        for obj in ("c", "p"):
            with self.subTest(obj=obj):
                bad = rows_with(**{"12,10": obj})
                self.assertFalse(validate_rows(bad, check_gravity=True).ok)
                self.assertTrue(any("опора слева" in e
                                    for e in gravity_support_errors(bad)))
                # H-field passes leftward runners: not a support
                self.assertFalse(validate_rows(rows_with(**{"12,10": obj, "11,10": "g"}),
                                               check_gravity=True).ok)
                for support in ("#", "w", "d", "m", "K", "O"):
                    rows = rows_with(**{"12,10": obj, f"11,10": support})
                    self.assertTrue(validate_rows(rows, check_gravity=True).ok,
                                    validate_rows(rows, check_gravity=True).errors)
                # the cell on the right is irrelevant for a left-sliding object
                rows = rows_with(**{"12,10": obj, "11,10": "#"})
                self.assertTrue(validate_rows(rows, check_gravity=True).ok)
                self.assertEqual(rows[10][13], ".")
        # embedded original maps remain valid without the strict flag
        for lv in embedded_levels():
            self.assertTrue(validate_rows(lv.rows).ok)

    def test_palette_covers_every_editor_character(self):
        # Every tile (including the cracked wall and all extended objects) is
        # available as an editor brush, in palette order.
        self.assertEqual(len(TILE_ORDER), 40)
        self.assertEqual(set(TILE_ORDER), set(TILE_NAMES))
        expected = set(".mscgwbpdxt*GTAB#!ruhqfeilLoNn><^vzXFKOT P".replace(" ", ""))
        self.assertEqual(set(TILE_ORDER), expected)
        self.assertIn("!", TILE_ORDER)
        self.assertIn("!", TILE_NAMES)
        self.assertEqual(levelkit.VALID_CHARS, expected)
        rows = [list(r) for r in template_level().rows]
        rows[15][12] = "!"
        self.assertTrue(validate_rows(["".join(r) for r in rows]).ok)

    def test_surprise_and_object_settings_validation(self):
        from xorclone.objects import object_short_name
        base = [list(r) for r in template_level().rows]
        base[15][15] = "X"
        base[15][14] = "f"
        base[15][13] = "#"
        base[15][12] = "s"
        rows = tuple("".join(r) for r in base)
        total = sum(r.count("m") for r in rows)
        self.assertGreaterEqual(total, 2)
        settings = LevelSettings(
            messages=((14, 15, "Забор!"), (13, 15, "Стена!")),
            min_masks=((15, 15, 2),),
        )
        lv = Level(1, "Settings", rows, settings)
        v = validate_level(lv)
        self.assertTrue(v.ok, v.errors)

        bad_msg = Level(1, "Bad", rows,
                        LevelSettings(messages=((12, 15, "Рыба"),)))
        v = validate_level(bad_msg)
        self.assertFalse(v.ok)
        self.assertTrue(any("неподвижн" in e or "перемещаем" in e for e in v.errors))

        floor_msg = Level(1, "Floor", rows,
                          LevelSettings(messages=((20, 15, "Пол"),)))
        v = validate_level(floor_msg)
        self.assertFalse(v.ok)
        self.assertTrue(any("пустая клетка" in e for e in v.errors))

        wrong_obj = Level(1, "Wrong", rows,
                          LevelSettings(min_masks=((14, 15, 1),)))
        v = validate_level(wrong_obj)
        self.assertFalse(v.ok)
        self.assertTrue(any(object_short_name("X") in e for e in v.errors))

        too_many = Level(1, "TooMany", rows,
                         LevelSettings(min_masks=((15, 15, total + 1),)))
        v = validate_level(too_many)
        self.assertFalse(v.ok)
        self.assertTrue(any("всего" in e for e in v.errors))

        good_moves = Level(1, "Moves", rows,
                           LevelSettings(extra_moves=((15, 15, 7),)))
        self.assertTrue(validate_level(good_moves).ok)
        good_penalty = Level(1, "Penalty", rows,
                             LevelSettings(extra_moves=((15, 15, -4),)))
        self.assertTrue(validate_level(good_penalty).ok)
        wrong_moves = Level(1, "WrongMoves", rows,
                            LevelSettings(extra_moves=((14, 15, 3),)))
        v = validate_level(wrong_moves)
        self.assertFalse(v.ok)
        x_name = object_short_name("X")
        self.assertTrue(any("Дополнительные ходы" in e and x_name in e
                            for e in v.errors))
        wrong_penalty = Level(1, "WrongPenalty", rows,
                              LevelSettings(extra_moves=((14, 15, -3),)))
        v = validate_level(wrong_penalty)
        self.assertFalse(v.ok)
        self.assertTrue(any("Дополнительные ходы" in e and x_name in e
                            for e in v.errors))

        # Only one Surprise tile is allowed on a map.
        with_extra_x = [list(r) for r in rows]
        with_extra_x[15][16] = "X"
        v = validate_rows(["".join(r) for r in with_extra_x])
        self.assertFalse(v.ok)
        self.assertTrue(any(object_short_name("X") in e and "больше 1" in e
                            for e in v.errors))

        # Data parser accepts the compact single-object shape from the docs
        # as well as lists for several cells.
        parsed = LevelSettings.from_data({
            "message": {"obj_coords": (4, 12), "message_text": "text!!!"},
            "min_mask_count": {"obj_coords": (7, 22), "counter": 10},
        })
        self.assertEqual(parsed.messages, ((4, 12, "text!!!"),))
        self.assertEqual(parsed.min_masks, ((7, 22, 10),))
        self.assertEqual(LevelSettings.from_data(parsed.to_dict()), parsed)
        multi = LevelSettings.from_data({
            "messages": [
                {"obj_coords": [3, 4], "text": "one"},
                {"obj_coords": [5, 6], "message_text": "two"},
            ],
            "min_masks": [{"obj_coords": [7, 8], "counter": 2},
                          {"obj_coords": [9, 10], "count": 0}],
        })
        self.assertEqual(multi.messages, ((3, 4, "one"), (5, 6, "two")))
        self.assertEqual(multi.min_masks, ((7, 8, 2),))
        with self.assertRaises(ValueError):
            LevelSettings.from_data({"message": {"obj_coords": [1], "text": "x"}})

        # Optional level start/final story messages round-trip through data.
        story = LevelSettings(
            start_message="  Привет, [Рыба]!\nВперёд.  ",
            final_message="Победа!\n[Кристалл]",
        )
        self.assertEqual(story.start_message, "Привет, [s]!\nВперёд.")
        self.assertEqual(story.final_message, "Победа!\n[K]")
        self.assertTrue(story)
        self.assertFalse(story.is_empty)
        data = story.to_dict()
        self.assertEqual(data["start_message"], "Привет, [s]!\nВперёд.")
        self.assertEqual(data["final_message"], "Победа!\n[K]")
        self.assertEqual(LevelSettings.from_data(data), story)
        empty_story = LevelSettings(start_message="  ", final_message=None)
        self.assertTrue(empty_story.is_empty)
        self.assertNotIn("start_message", empty_story.to_dict())
        self.assertNotIn("final_message", empty_story.to_dict())
        # Per-cell settings operations preserve the level-wide messages.
        base = LevelSettings(start_message="S", final_message="F",
                             extra_moves=((15, 15, 5),))
        self.assertEqual(base.with_message(4, 5, "x").start_message, "S")
        self.assertEqual(base.with_min_masks(7, 8, 2).final_message, "F")
        self.assertEqual(base.with_teleport(3, 3, 1, True).start_message, "S")
        self.assertEqual(base.with_dense_fog(5, 5).final_message, "F")
        self.assertEqual(base.with_start_message("S2").final_message, "F")
        self.assertEqual(base.with_final_message("").start_message, "S")
        self.assertEqual(base.with_message(4, 5, "x").extra_moves,
                         ((15, 15, 5),))
        self.assertEqual(base.with_min_masks(7, 8, 2).extra_moves,
                         ((15, 15, 5),))

        # Extra moves for Surprise are parsed, normalized and round-trip.
        extra = LevelSettings.from_data({
            "extra_moves": [
                {"obj_coords": [15, 15], "moves": 7},
                {"obj_coords": [14, 15], "moves": 0},
            ],
        })
        self.assertEqual(extra.extra_moves, ((15, 15, 7),))
        self.assertEqual(extra.extra_moves_at(15, 15), 7)
        self.assertIsNone(extra.extra_moves_at(14, 15))
        self.assertEqual(extra.extra_moves_map(), {(15, 15): 7})
        self.assertEqual(extra.to_dict()["extra_moves"],
                         [{"obj_coords": [15, 15], "moves": 7}])
        self.assertEqual(LevelSettings.from_data(extra.to_dict()), extra)
        self.assertEqual(extra.with_extra_moves(15, 15, 0).extra_moves, ())
        negative = LevelSettings.from_data({
            "extra_moves": [
                {"obj_coords": [15, 15], "moves": -4},
                {"obj_coords": [14, 15], "moves": 0},
            ],
        })
        self.assertEqual(negative.extra_moves, ((15, 15, -4),))
        self.assertEqual(negative.extra_moves_at(15, 15), -4)
        self.assertIsNone(negative.extra_moves_at(14, 15))
        self.assertEqual(negative.extra_moves_map(), {(15, 15): -4})
        self.assertTrue(negative)
        self.assertEqual(negative.to_dict()["extra_moves"],
                         [{"obj_coords": [15, 15], "moves": -4}])
        self.assertEqual(LevelSettings.from_data(negative.to_dict()), negative)
        self.assertEqual(
            negative.with_extra_moves(15, 15, -2).extra_moves,
            ((15, 15, -2),),
        )
        self.assertEqual(negative.with_extra_moves(15, 15, 0).extra_moves, ())

    def test_device_identifiers_roundtrip_and_validation(self):
        rows = [list(r) for r in template_level().rows]
        rows[10][10] = "L"
        rows[10][11] = "n"
        rows[10][12] = "o"
        rows[10][13] = "N"
        rows = tuple("".join(r) for r in rows)
        settings = LevelSettings(device_ids=(
            (10, 10, 2), (11, 10, 2), (12, 10, 5), (13, 10, 5),
        ))
        lv = Level(1, "Devices", rows, settings)
        self.assertTrue(validate_level(lv).ok, validate_level(lv).errors)
        self.assertEqual(settings.device_id_at(10, 10), 2)
        self.assertEqual(settings.object_id_at(12, 10), 5)
        self.assertEqual(settings.identifier_at(10, 99), 0)
        self.assertEqual(settings.device_id_map(),
                         {(10, 10): 2, (11, 10): 2,
                          (12, 10): 5, (13, 10): 5})
        self.assertTrue(settings)
        self.assertFalse(settings.is_empty)
        self.assertIn((10, 10), settings.configured_cells())

        data = settings.to_dict()
        self.assertEqual(data["device_ids"], [
            {"obj_coords": [10, 10], "id": 2},
            {"obj_coords": [11, 10], "id": 2},
            {"obj_coords": [12, 10], "id": 5},
            {"obj_coords": [13, 10], "id": 5},
        ])
        self.assertEqual(LevelSettings.from_data(data), settings)
        parsed = LevelSettings.from_data({
            "object_ids": [
                {"obj_coords": [10, 10], "identifier": 7},
                {"coords": [11, 10], "device_id": 0},
            ],
        })
        self.assertEqual(parsed.device_ids, ((10, 10, 7),))
        with self.assertRaises(ValueError):
            LevelSettings.from_data({
                "device_ids": [{"obj_coords": [10, 10], "id": -1}],
            })
        with self.assertRaises(ValueError):
            LevelSettings.from_data({"device_ids": [{"coords": [1]}]})

        updated = settings.with_device_id(10, 10, 0)
        self.assertEqual(updated.device_id_at(10, 10), 0)
        self.assertEqual(updated.device_id_at(11, 10), 2)
        self.assertEqual(updated.with_object_id(10, 10, 9).device_id_at(10, 10), 9)
        self.assertEqual(updated.with_identifier(10, 10, 9).device_id_at(10, 10), 9)
        swapped = settings.with_swapped_cells((10, 10), (12, 10))
        self.assertEqual(swapped.device_id_at(10, 10), 5)
        self.assertEqual(swapped.device_id_at(12, 10), 2)
        kept = settings.with_message(10, 10, "x")
        self.assertEqual(kept.device_ids, settings.device_ids)

        wrong_cell = Level(
            1, "WrongDevice", rows,
            LevelSettings(device_ids=((14, 10, 1),)),
        )
        v = validate_level(wrong_cell)
        self.assertFalse(v.ok)
        self.assertTrue(any("Идентификатор" in e for e in v.errors))
        outside = Level(
            1, "OutsideDevice", rows,
            LevelSettings(device_ids=((99, 99, 1),)),
        )
        self.assertFalse(validate_level(outside).ok)

    def test_extended_objects_validate_and_obey_support_rules(self):
        from tests.helpers import make_rows

        def rows_with(placements):
            base = {(2, 2): "A", (29, 29): "B", (28, 28): "G"}
            base.update(placements)
            return make_rows(((1, 1, 30, 30),), base)

        # Every new symbol is accepted by validation and the engine.
        symbols = "*!ruhqfeilLoNn><^vzXKO"
        placements = {}
        x = 3
        for ch in symbols:
            placements[(x, 8)] = ch
            x += 1
        rows = rows_with(placements)
        v = validate_rows(rows)
        self.assertTrue(v.ok, v.errors)
        st = GameState(rows)
        for ch in symbols:
            self.assertIn(ch, "".join(st.to_rows()))

        # Firm supports on the corresponding side are valid.
        valid = rows_with({
            (5, 5): "u", (6, 5): "#",
            (8, 5): "q", (9, 5): "#",
            (11, 5): "r", (11, 4): "#",
            (14, 5): "h", (14, 4): "#",
            # Crystal and obsidian are firm supports from every side.
            (17, 5): "u", (18, 5): "K",
            (20, 5): "q", (21, 5): "K",
            (11, 8): "r", (11, 7): "K",
            (14, 8): "h", (14, 7): "K",
            (17, 9): "u", (18, 9): "O",
            (20, 9): "q", (21, 9): "O",
            (11, 12): "r", (11, 11): "O",
            (14, 12): "h", (14, 11): "O",
        })
        v = validate_rows(valid, check_gravity=True)
        self.assertTrue(v.ok, v.errors)

        # Empty floor, fields that pass the mover and breakable floors do not
        # count as support for the four new directions.
        cases = [
            ("r", "r", "опора сверху"),
            ("h", "h", "опора сверху"),
            ("r", "f", "опора сверху"),
            ("r", "l", "опора сверху"),
            ("r", "w", "опора сверху"),
            ("u", "u", "опора справа"),
            ("q", "q", "опора справа"),
            ("u", "f", "опора справа"),
            ("u", "l", "опора справа"),
            ("u", "g", "опора справа"),
            ("q", ">", "опора справа"),
        ]
        names = {"r": "Стриж", "q": "Реактив",
                 "u": "Ёж", "h": "Баллон"}
        for ch, support, needle in cases:
            with self.subTest(ch=ch, support=support):
                if ch in ("r", "h"):
                    rows = rows_with({(5, 5): ch, (5, 4): support})
                else:
                    rows = rows_with({(5, 5): ch, (6, 5): support})
                problems = gravity_support_problems(rows)
                self.assertTrue(any(names[ch] in msg and needle in msg
                                    for _x, _y, msg in problems), problems)
                self.assertFalse(validate_rows(rows, check_gravity=True).ok)

    def test_template_has_only_the_outer_frame_as_walls(self):
        rows = template_level().rows
        self.assertEqual(len(rows), 32)
        self.assertEqual(rows[0], "#" * 32)
        self.assertEqual(rows[31], "#" * 32)
        for y, row in enumerate(rows[1:31], start=1):
            self.assertEqual(row[0], "#")
            self.assertEqual(row[31], "#")
            self.assertNotIn("#", row[1:31], f"extra wall in interior row {y}")
            self.assertNotIn("!", row)
        text = "".join(rows[1:31])
        floor = sum(ch == "." for ch in text)
        self.assertEqual(floor, 30 * 30 - 6)  # 2 shields, 3 masks and the exit


class TestFormats(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def pack(self) -> list[Level]:
        a = template_level("First")
        b = template_level("Second")
        return renumber([a, b])

    def test_template_has_expected_objects(self):
        lv = template_level()
        c = lv.counts()
        self.assertEqual((c["B"], c["A"]), (1, 1))
        self.assertEqual(c["G"], 1)
        self.assertGreaterEqual(c["m"], 1)

    def test_json_pack_roundtrip(self):
        pack = self.pack()
        text = pack_to_json(pack, title="My pack")
        payload = json.loads(text)
        self.assertEqual(payload["format"], MAP_FORMAT)
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["title"], "My pack")
        self.assertEqual([m["title"] for m in payload["maps"]], ["First", "Second"])
        self.assertEqual([m["version"] for m in payload["maps"]], [1, 1])
        again = levels_from_json(text)
        self.assertEqual([lv.title for lv in again], ["First", "Second"])
        self.assertEqual([lv.rows for lv in again], [lv.rows for lv in pack])
        self.assertEqual([lv.number for lv in again], [1, 2])

    def test_save_and_load_json_file(self):
        path = self.dir / "nested" / "pack.json"
        save_map_file(path, self.pack(), title="Pack")
        self.assertTrue(path.is_file())
        self.assertEqual([p.name for p in path.parent.iterdir()], ["pack.json"])
        loaded = load_map_file(path)
        self.assertEqual([lv.rows for lv in loaded], [lv.rows for lv in self.pack()])

    def test_single_map_object_and_list_are_accepted(self):
        lv = template_level("Solo")
        for data in (
            {"title": "Solo", "rows": list(lv.rows)},
            [{"title": "Solo", "rows": "".join(lv.rows)}],
            [{"title": "Solo", "map": list(lv.rows)}],
        ):
            levels = levels_from_data(data)
            self.assertEqual(len(levels), 1)
            self.assertEqual(levels[0].rows, lv.rows)

    def test_plain_text_map(self):
        lv = template_level("Plain")
        text = "\n".join(lv.rows) + "\n"
        loaded = load_map_text(text, ".txt", path=Path("my_level.txt"))
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0].title, "my_level")
        self.assertEqual(loaded[0].rows, lv.rows)
        # JSON parser falls back to 32-line text as well
        loaded2 = load_map_text(text, ".json")
        self.assertEqual(loaded2[0].rows, lv.rows)

    def test_text_file_only_for_single_map(self):
        lv = template_level("Solo")
        path = self.dir / "solo.txt"
        save_map_file(path, [lv])
        self.assertEqual(load_map_file(path)[0].rows, lv.rows)
        with self.assertRaises(MapFileError):
            save_map_file(self.dir / "two.txt", self.pack())

    def test_level_version_defaults_and_roundtrips_all_formats(self):
        self.assertEqual(Level(1, "Default", template_level().rows).version, 1)
        lv = Level(1, "V2", template_level().rows, version=2)
        payload = json.loads(pack_to_json([lv]))
        self.assertEqual(payload["maps"][0]["version"], 2)
        self.assertEqual(levels_from_json(pack_to_json([lv]))[0].version, 2)
        self.assertEqual(levels_from_data([{"title": "Old",
                                            "rows": list(lv.rows)}])[0].version, 1)
        self.assertEqual(levels_from_data([{"title": "V2", "version": 2,
                                            "rows": list(lv.rows)}])[0].version, 2)
        py_text = render_python_module([lv], "V")
        self.assertIn("LEVEL_VERSIONS", py_text)
        self.assertEqual(load_map_text(py_text, ".py")[0].version, 2)
        self.assertEqual(load_map_text("\n".join(lv.rows) + "\n", ".txt")[0].version, 1)
        self.assertEqual(renumber([lv])[0].version, 2)
        with self.assertRaises(MapFileError):
            levels_from_data([{"title": "Bad", "version": "x",
                               "rows": list(lv.rows)}])

    def test_python_module_roundtrip(self):
        pack = renumber([template_level("Alpha"), template_level("Beta")])
        text = render_python_module(pack, "Mod")
        self.assertIn("PACK_TITLE = 'Mod'", text)
        self.assertIn("LEVEL_MAPS", text)
        self.assertIn("LEVEL_TITLES", text)
        self.assertIn("LEVEL_SETTINGS = {}", text)
        again = load_map_text(text, ".py")
        self.assertEqual([lv.title for lv in again], ["Alpha", "Beta"])
        self.assertEqual([lv.rows for lv in again], [lv.rows for lv in pack])
        path = self.dir / "pack.py"
        save_map_file(path, pack, title="Mod")
        loaded = load_map_file(path)
        self.assertEqual([lv.rows for lv in loaded], [lv.rows for lv in pack])

    def test_python_module_with_dirty_text_is_rejected(self):
        bad = "LEVEL_MAPS = {1: ('###',)}\nraise RuntimeError('boom')\n"
        with self.assertRaises(MapFileError):
            load_map_text(bad, ".py")
        with self.assertRaises(MapFileError):
            load_map_text("x = 1\n", ".py")

    def test_bad_json_and_bad_files_raise_mapfileerror(self):
        with self.assertRaises(MapFileError):
            load_map_text("{oops", ".json")
        with self.assertRaises(MapFileError):
            levels_from_data({"nothing": 1})
        with self.assertRaises(MapFileError):
            levels_from_data([])
        with self.assertRaises(MapFileError):
            levels_from_data([{"title": "no rows"}])
        with self.assertRaises(MapFileError):
            load_map_file(self.dir / "missing.json")
        broken = self.dir / "broken.json"
        broken.write_text("[1,2,3]", encoding="utf-8")
        with self.assertRaises(MapFileError):
            load_map_file(broken)
        short = self.dir / "short.json"
        short.write_text("###\n###\n", encoding="utf-8")
        with self.assertRaises(MapFileError):
            load_map_file(short)

    def test_pack_to_json_keeps_coordinate_pairs_on_one_line(self):
        lv = template_level("Coords")
        settings = LevelSettings(
            messages=((4, 4, "hi"),),
            min_masks=((5, 5, 1),),
            extra_moves=((5, 5, 3),),
            teleports=((24, 27, 1, False),),
            dense_fog=((8, 8), (8, 9), (8, 10)),
        )
        pack = [Level(1, lv.title, lv.rows, settings)]
        text = pack_to_json(pack)
        self.assertEqual(json.loads(text)["maps"][0]["settings"], settings.to_dict())
        self.assertIn('            "obj_coords": [4,4],', text)
        self.assertIn('            "obj_coords": [5,5],', text)
        self.assertIn('            "obj_coords": [24,27],', text)
        self.assertIn(
            '        "dense_fog": [\n'
            '          [8,8],\n'
            '          [8,9],\n'
            '          [8,10]\n'
            '        ]',
            text,
        )
        self.assertNotIn('"obj_coords": [\n', text)
        self.assertEqual(levels_from_json(text)[0].settings, settings)

    def test_level_settings_roundtrip_json_and_python(self):
        rows = [list(r) for r in template_level("X").rows]
        rows[15][15] = "X"
        rows[15][14] = "f"
        rows = tuple("".join(r) for r in rows)
        settings = LevelSettings(
            messages=((14, 15, "Привет!"), (13, 15, "Стена")),
            min_masks=((15, 15, 2),),
            dense_fog=((13, 15), (14, 15)),
        )
        pack = [Level(1, "With settings", rows, settings)]
        text = pack_to_json(pack)
        payload = json.loads(text)
        entry = payload["maps"][0]
        self.assertEqual(entry["rows"], list(rows))
        self.assertEqual(entry["settings"]["dense_fog"], [[13, 15], [14, 15]])
        msgs = {tuple(m["obj_coords"]): m["message_text"]
                for m in entry["settings"]["message"]}
        self.assertEqual(msgs, {(13, 15): "Стена", (14, 15): "Привет!"})
        self.assertEqual(entry["settings"]["min_mask_count"][0],
                         {"obj_coords": [15, 15], "counter": 2})
        loaded = levels_from_json(text)
        self.assertEqual(loaded[0].settings, settings)
        self.assertEqual(loaded[0].rows, rows)
        # Empty settings leave the map JSON untouched.
        plain_payload = json.loads(pack_to_json([template_level("Plain")]))
        self.assertNotIn("settings", plain_payload["maps"][0])

        py_text = render_python_module(pack, "Mod")
        self.assertIn("LEVEL_MAPS", py_text)
        self.assertIn("LEVEL_SETTINGS", py_text)
        py_loaded = load_map_text(py_text, ".py")
        self.assertEqual(py_loaded[0].settings, settings)
        self.assertEqual(py_loaded[0].rows, rows)

        json_path = self.dir / "with_settings.json"
        save_map_file(json_path, pack)
        self.assertEqual(load_map_file(json_path)[0].settings, settings)
        py_path = self.dir / "with_settings.py"
        save_map_file(py_path, pack)
        self.assertEqual(load_map_file(py_path)[0].settings, settings)
        with self.assertRaises(MapFileError):
            save_map_file(self.dir / "with_settings.txt", pack)

        # The compact example shape (single dicts under level_settings) loads.
        compact = {
            "format": MAP_FORMAT, "version": 1, "title": "Compact",
            "maps": [{
                "title": "One", "rows": list(rows),
                "level_settings": {
                    "message": {"obj_coords": [14, 15], "message_text": "Hi"},
                    "min_mask_count": {"obj_coords": [15, 15], "counter": 2},
                    "dense_fog": [[13, 15], [14, 15]],
                },
            }],
        }
        loaded = levels_from_data(compact)
        self.assertEqual(loaded[0].settings.messages, ((14, 15, "Hi"),))
        self.assertEqual(loaded[0].settings.min_masks, ((15, 15, 2),))
        self.assertEqual(loaded[0].settings.dense_fog, ((13, 15), (14, 15)))
        # Other property edits keep the dense-fog overlay intact.
        edited = loaded[0].settings.with_message(13, 15, "New")
        self.assertEqual(edited.dense_fog, ((13, 15), (14, 15)))
        edited = edited.with_min_masks(15, 15, 1)
        self.assertEqual(edited.dense_fog, ((13, 15), (14, 15)))
        edited = edited.with_teleport(10, 10, 1, False)
        self.assertEqual(edited.dense_fog, ((13, 15), (14, 15)))
        # Dense fog out of bounds is rejected by validation.
        bad_fog = Level(1, "Bad fog", tuple(rows),
                        LevelSettings(dense_fog=((99, 99),)))
        v = validate_level(bad_fog)
        self.assertFalse(v.ok)
        self.assertTrue(any("Густой туман" in e for e in v.errors), v.errors)

        # renumber keeps each level's settings attached.
        moved = renumber([template_level("B"), Level(2, "A", rows, settings)])
        self.assertEqual(moved[0].settings, LevelSettings())
        self.assertEqual(moved[1].settings, settings)

    def test_export_embedded_maps_json_and_python(self):
        embedded = embedded_levels()
        json_path = self.dir / "embedded.json"
        export_embedded_maps(json_path)
        loaded = load_map_file(json_path)
        self.assertEqual(len(loaded), LEVEL_COUNT)
        self.assertEqual([lv.rows for lv in loaded], [lv.rows for lv in embedded])
        self.assertEqual([lv.title for lv in loaded], [lv.title for lv in embedded])
        py_path = self.dir / "embedded.py"
        export_embedded_maps(py_path)
        loaded_py = load_map_file(py_path)
        self.assertEqual([lv.rows for lv in loaded_py], [lv.rows for lv in embedded])
        self.assertEqual([lv.title for lv in loaded_py], [lv.title for lv in embedded])
        # exported embedded pack opens in the game engine
        for lv in loaded:
            self.assertTrue(validate_rows(lv.rows).ok)

    def test_export_custom_subset(self):
        subset = self.pack()
        path = self.dir / "subset.json"
        export_embedded_maps(path, levels=subset, title="Sub")
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["title"], "Sub")
        self.assertEqual(len(payload["maps"]), 2)

    def test_custom_level_and_helpers(self):
        lv = Level(number=42, title="Custom", rows=template_level().rows)
        self.assertEqual(levelkit.pack_title(self.pack(), custom=True),
                         "Пользовательский набор · 2 карт")
        self.assertEqual(renumber([lv])[0].number, 1)
        self.assertEqual(levelkit.pack_title(self.pack()), "2 карт из встроенного набора")


if __name__ == "__main__":
    unittest.main()
