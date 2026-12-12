import copy
import json
import unittest

from quipu import (
    Cord,
    Knot,
    QuipuError,
    cut_cord,
    decode,
    encode_records,
    fade_colour,
    fade_label,
    from_dict,
    physical_size,
    slip_knot,
    to_dict,
)

RECORDS = [
    {"maize": 120, "potatoes": 45, "llamas": 7},
    {"maize": 0, "potatoes": 101, "llamas": 1},
    {"maize": 999999, "potatoes": 9, "llamas": 10},
]


class RoundTrip(unittest.TestCase):
    def test_edge_values(self):
        for value in (0, 1, 2, 9, 10, 11, 101, 100000, 999999):
            records = [{"n": value}]
            self.assertEqual(decode(encode_records(records)), records)

    def test_multi_record_multi_field(self):
        self.assertEqual(decode(encode_records(RECORDS)), RECORDS)

    def test_empty_records(self):
        quipu = encode_records([])
        self.assertEqual(quipu.cords, [])
        self.assertIsNotNone(quipu.summary)
        self.assertEqual(decode(quipu), [])

    def test_empty_dict_records(self):
        self.assertEqual(decode(encode_records([{}, {}])), [{}, {}])

    def test_knot_kinds(self):
        cord = encode_records([{"n": 101}]).cords[0]
        kinds = [(k.kind, k.place, k.turns) for k in cord.knots]
        self.assertEqual(
            kinds,
            [("single", 2, 1), ("figure8", 0, 1), ("checksum", -1, cord.knots[-1].turns)],
        )
        cord = encode_records([{"n": 25}]).cords[0]
        self.assertEqual(
            [(k.kind, k.place, k.turns) for k in cord.knots[:2]],
            [("single", 1, 2), ("long", 0, 5)],
        )
        # Zero digit = no knot at that place; value 0 = checksum knot only.
        cord = encode_records([{"n": 0}]).cords[0]
        self.assertEqual([k.kind for k in cord.knots], ["checksum"])

    def test_colour_assignment_deterministic(self):
        quipu = encode_records(RECORDS)
        self.assertEqual(
            [c.colour for c in quipu.cords[:3]], ["red", "blue", "green"]
        )
        self.assertEqual([c.label for c in quipu.cords[:3]],
                         ["maize", "potatoes", "llamas"])
        self.assertEqual(quipu.summary.colour, "summary")
        self.assertEqual(quipu.fields, ["maize", "potatoes", "llamas"])
        self.assertEqual(quipu.record_count, 3)

    def test_summary_is_grand_total(self):
        quipu = encode_records([{"a": 600000}, {"a": 600000}])
        # Total 1,200,000 exceeds the per-value cap; summary still encodes it.
        self.assertEqual(decode(quipu), [{"a": 600000}, {"a": 600000}])
        places = [k.place for k in quipu.summary.knots if k.kind != "checksum"]
        self.assertEqual(max(places), 6)

    def test_dict_round_trip_json(self):
        quipu = encode_records(RECORDS)
        data = json.loads(json.dumps(to_dict(quipu)))
        self.assertEqual(decode(from_dict(data)), RECORDS)
        self.assertEqual(to_dict(from_dict(data)), data)


class EncodeErrors(unittest.TestCase):
    def test_negative_rejected(self):
        with self.assertRaises(QuipuError):
            encode_records([{"n": -1}])

    def test_out_of_range_rejected(self):
        with self.assertRaises(QuipuError):
            encode_records([{"n": 1000000}])

    def test_non_int_and_bool_rejected(self):
        for bad in (1.5, "3", None, True, False):
            with self.assertRaises(QuipuError):
                encode_records([{"n": bad}])

    def test_mismatched_fields_rejected(self):
        with self.assertRaises(QuipuError):
            encode_records([{"a": 1}, {"a": 1, "b": 2}])
        with self.assertRaises(QuipuError):
            encode_records([{"a": 1}, {"b": 1}])

    def test_bad_shapes_rejected(self):
        for bad in (None, {"a": 1}, [1], [{"": 1}], [{1: 1}]):
            with self.assertRaises(QuipuError):
                encode_records(bad)


class Damage(unittest.TestCase):
    def setUp(self):
        self.quipu = encode_records(RECORDS)

    def test_checksum_catches_slip(self):
        # Cord 0 is maize=120; slip its hundreds knot 1 -> 2.
        damaged = slip_knot(self.quipu, 0, 0, +1)
        with self.assertRaises(QuipuError) as ctx:
            decode(damaged)
        self.assertIn("cord 0", str(ctx.exception))

    def test_slip_recovery_via_summary(self):
        damaged = slip_knot(self.quipu, 0, 0, +1)
        self.assertEqual(decode(damaged, recover=True), RECORDS)

    def test_slip_clamps_and_checksum_untouched(self):
        damaged = slip_knot(self.quipu, 2, 0, +99)  # llamas=7 long knot
        knot = damaged.cords[2].knots[0]
        self.assertEqual((knot.kind, knot.turns), ("long", 9))
        checksum_index = len(self.quipu.cords[0].knots) - 1
        untouched = slip_knot(self.quipu, 0, checksum_index, +3)
        self.assertEqual(decode(untouched), RECORDS)
        # Units knot slipping to 1 turn becomes a figure8.
        damaged = slip_knot(self.quipu, 2, 0, -6)
        self.assertEqual(
            (damaged.cords[2].knots[0].kind, damaged.cords[2].knots[0].turns),
            ("figure8", 1),
        )

    def test_cut_detected_and_recovered(self):
        damaged = cut_cord(self.quipu, 4)  # record 1, potatoes=101
        with self.assertRaises(QuipuError):
            decode(damaged)
        self.assertEqual(decode(damaged, recover=True), RECORDS)

    def test_cut_first_and_last_recovered(self):
        for index in (0, len(self.quipu.cords) - 1):
            self.assertEqual(
                decode(cut_cord(self.quipu, index), recover=True), RECORDS
            )

    def test_two_cuts_not_recoverable(self):
        damaged = cut_cord(cut_cord(self.quipu, 0), 0)
        with self.assertRaises(QuipuError):
            decode(damaged, recover=True)

    def test_cut_plus_slip_not_recoverable(self):
        damaged = slip_knot(cut_cord(self.quipu, 4), 0, 0, +1)
        with self.assertRaises(QuipuError):
            decode(damaged, recover=True)

    def test_ambiguous_cut_refused(self):
        # Single field: every cord looks alike, position unknowable.
        quipu = encode_records([{"a": 1}, {"a": 2}, {"a": 3}])
        with self.assertRaises(QuipuError):
            decode(cut_cord(quipu, 1), recover=True)

    def test_fade_colour_still_decodes(self):
        damaged = fade_colour(self.quipu, 1)
        self.assertEqual(damaged.cords[1].colour, "faded")
        self.assertEqual(decode(damaged), RECORDS)

    def test_fade_label_still_decodes(self):
        damaged = fade_label(self.quipu, 1)
        self.assertEqual(damaged.cords[1].label, "")
        self.assertEqual(decode(damaged), RECORDS)

    def test_fade_both_unknown_fails(self):
        damaged = fade_label(fade_colour(self.quipu, 1), 1)
        with self.assertRaises(QuipuError):
            decode(damaged)

    def test_summary_mismatch_detected(self):
        damaged = copy.deepcopy(self.quipu)
        # Re-tie summary to a wrong-but-checksummed total.
        wrong = encode_records([{"x": 1}]).summary
        damaged.summary = wrong
        with self.assertRaises(QuipuError):
            decode(damaged)

    def test_no_summary_still_decodes_but_cannot_recover(self):
        quipu = copy.deepcopy(self.quipu)
        quipu.summary = None
        self.assertEqual(decode(quipu), RECORDS)
        with self.assertRaises(QuipuError):
            decode(cut_cord(quipu, 4), recover=True)

    def test_helpers_are_pure(self):
        before = to_dict(self.quipu)
        cut_cord(self.quipu, 0)
        slip_knot(self.quipu, 0, 0, 1)
        fade_colour(self.quipu, 0)
        fade_label(self.quipu, 0)
        self.assertEqual(to_dict(self.quipu), before)

    def test_helper_index_errors(self):
        for fn in (
            lambda: cut_cord(self.quipu, 99),
            lambda: cut_cord(self.quipu, -1),
            lambda: slip_knot(self.quipu, 0, 99, 1),
            lambda: slip_knot(self.quipu, 0, 0, 1.5),
            lambda: fade_colour(self.quipu, True),
            lambda: fade_label(self.quipu, "0"),
        ):
            with self.assertRaises(QuipuError):
                fn()


class Malformed(unittest.TestCase):
    def setUp(self):
        self.data = to_dict(encode_records(RECORDS))

    def test_from_dict_rejects_garbage(self):
        for bad in (None, [], {}, {"fields": []}, "quipu", 42):
            with self.assertRaises(QuipuError):
                from_dict(bad)

    def test_from_dict_rejects_bad_knots(self):
        cases = []
        d = copy.deepcopy(self.data)
        d["cords"][0]["knots"][0]["kind"] = "granny"
        cases.append(d)
        d = copy.deepcopy(self.data)
        d["cords"][0]["knots"][0]["turns"] = 0
        cases.append(d)
        d = copy.deepcopy(self.data)
        d["cords"][0]["knots"][0]["place"] = "2"
        cases.append(d)
        d = copy.deepcopy(self.data)
        d["cords"][0]["knots"].append(dict(d["cords"][0]["knots"][0]))
        cases.append(d)  # duplicate place
        d = copy.deepcopy(self.data)
        del d["cords"][0]["label"]
        cases.append(d)
        d = copy.deepcopy(self.data)
        d["record_count"] = True
        cases.append(d)
        d = copy.deepcopy(self.data)
        d["summary"]["colour"] = "red"
        cases.append(d)
        for bad in cases:
            with self.assertRaises(QuipuError):
                from_dict(bad)

    def test_damaged_but_wellformed_round_trips(self):
        damaged = cut_cord(encode_records(RECORDS), 4)
        restored = from_dict(json.loads(json.dumps(to_dict(damaged))))
        self.assertEqual(decode(restored, recover=True), RECORDS)

    def test_decode_rejects_wrong_types(self):
        with self.assertRaises(QuipuError):
            decode({"cords": []})
        quipu = encode_records(RECORDS)
        quipu.cords[0] = Cord(colour="red", knots=[Knot("single", 0, 3, "red")],
                              label="maize")
        with self.assertRaises(QuipuError):
            decode(quipu)


class PhysicalSize(unittest.TestCase):
    def test_size_model(self):
        quipu = encode_records([{"a": 1}])
        size = physical_size(quipu)
        # 1 data cord (figure8 + checksum) + summary cord (same) = 2 cords, 4 knots.
        self.assertEqual(size["cords"], 2)
        self.assertEqual(size["knots"], 4)
        self.assertAlmostEqual(size["cord_metres"], 2 * 0.30 + 4 * 0.02)
        self.assertEqual(
            size["serialized_bytes"],
            len(json.dumps(to_dict(quipu), separators=(",", ":")).encode()),
        )

    def test_empty_size(self):
        size = physical_size(encode_records([]))
        self.assertEqual(size["cords"], 1)  # summary only
        self.assertEqual(size["knots"], 1)  # its checksum knot


if __name__ == "__main__":
    unittest.main()
