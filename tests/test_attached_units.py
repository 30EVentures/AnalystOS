"""Slice 159 - a number with its unit attached is read whole, or not at all."""

import contextlib
import io
import unittest

from analystos.l2 import analyze
from analystos.l2.analyze import analyze_document
from analystos.l4.seal_verify import number_classes, parse_numbers, value_supported
from analystos.l4.units import shown_unit
from analystos.packs.replay import ReplayClient

M = 1_000_000


def segment(**over):
    base = dict(type="quote", label="x", sentence="It is {value}.", format="number", exact_text="", has_value=True, value=0,
                text="", operation="none", operands=[], has_total=False, total_exact_text="", total_value=0, result=0, event="")
    return {**base, **over}


def verified(document, *segments):
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            return analyze_document(document, "t", client=ReplayClient([{"segments": list(segments)}] * 3))
        except ValueError:
            return []


class WholeNumberTest(unittest.TestCase):
    KNOWN = [("200g", 200, 20), ("1.5kg", 1.5, 1), ("128GB", 128, 12), ("5000mAh", 5000, 500), ("8h", 8, None), ("12.5x", 12.5, 12),
             ("25bps", 25, 2), ("12pp", 12, 1), ("0.8g", 0.8, 0), ("3.5GHz", 3.5, 3), ("1,240kg", 1240, 124), ("90min", 90, 9),
             ("240V", 240, 24), ("1.8L", 1.8, 1)]
    UNKNOWN = ["50mn", "$50mln", "5tn", "25trn", "2024E", "FY2026E", "1,842a", "1,240employees", "100cr", "10th", "50bln", "12mio"]

    def test_a_known_attached_unit_leaves_the_number_whole(self):
        for text, true, wrong in self.KNOWN:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text), [true])
                doc = f"Label A\nFigure: {text}\n"
                self.assertEqual([s["value"] for s in verified(doc, segment(exact_text=f"Figure: {text}", value=true))], [true])
                if wrong is not None:
                    self.assertEqual(verified(doc, segment(exact_text=f"Figure: {text}", value=wrong)), [])

    def test_unknown_attached_letters_mean_no_number(self):
        for text in self.UNKNOWN:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text), [])

    def test_the_rest_of_the_row_is_still_read(self):
        self.assertEqual(parse_numbers("2024E | 1,842 | 200g | $5.2bn"), [1842, 200, 5.2e9])
        self.assertEqual(parse_numbers("200x100x50cm"), [200, 100, 50])

    def test_what_was_read_right_is_read_the_same(self):
        for text, numbers in [
            ("200 g", [200]), ("$1.2 million and (3,400)", [1.2e6, -3400]), ("$5m", [5e6]), ("$200mm", [2e8]), ("USD50m", [5e7]),
            ("7k", [7000]), ("(2.5) M", [-2.5]), ("4K", [4000]), ("12.5%", [12.5]), ("5 MB", [5]), ("5MB", [5]), ("10-K", [10]),
            ("3Q24", [24]), ("Revenue was 1,842.", [1842]), ("1.2.3", [1.2, 0.3]), ("", []), ("9 b", [9e9]),
        ]:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text), numbers)

    def test_punctuation_that_touches_the_next_word_does_not_hide_a_number(self):
        for text, numbers in [("Revenue was 1,842.The next year", [1842]), ("1,842,and 1,788", [1842, 1788]), ("$22.4.Costs", [22.4]),
                              ("200g.The", [200]), ("1.json", [1]), ("5.", [5]), ("5,", [5]), ("1,842.0", [1842])]:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text), numbers)

    def test_a_calculation_uses_the_whole_numbers(self):
        doc = "Label A\nWeight: 200g\nBattery life: 8h\nLabel B\nWeight: 180g\n"
        ops = [{"exact_text": "Weight: 200g", "value": 200}, {"exact_text": "Weight: 180g", "value": 180}]
        good = segment(type="computed", operation="difference", operands=ops, result=20)
        self.assertEqual([s["value"] for s in verified(doc, good)], [20])
        cut = [{"exact_text": "Weight: 200g", "value": 20}, {"exact_text": "Weight: 180g", "value": 18}]
        self.assertEqual(verified(doc, segment(type="computed", operation="difference", operands=cut, result=2)), [])

    def test_a_declared_scale_never_reaches_a_multiple_or_a_basis_point_figure(self):
        doc = "In millions of U.S. dollars\nRevenue was $1,842. Net leverage was 3.5x. The spread widened 25bps."
        classes = number_classes(doc)
        for value, cite in ((3.5, "Net leverage was 3.5x"), (25, "The spread widened 25bps")):
            with self.subTest(cite=cite):
                self.assertTrue(value_supported(value, cite, M, classes))
                self.assertFalse(value_supported(value * M, cite, M, classes))
        self.assertTrue(value_supported(1842 * M, "Revenue was $1,842", M, classes))

    def test_there_is_one_reader(self):
        self.assertIs(analyze._parse_numbers, parse_numbers)


class LengthTest(unittest.TestCase):
    def test_beside_a_word_for_length_m_and_mm_are_lengths(self):
        for text, value in [("Width: 200 mm", 200), ("Width | 200mm", 200), ("The height is 5 m.", 5), ("Diameter of 12.5 mm", 12.5),
                            ("Cable length: 5m", 5), ("a board 5 m wide", 5), ("It is 200 mm deep, and black", 200), ("Floor area: 500 m\u00b2", 500),
                            ("Thickness 8 mm", 8)]:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text), [value])
        self.assertEqual(parse_numbers("Dimensions: 200 x 100 x 50 mm"), [200, 100, 50])

    def test_everywhere_else_they_are_millions(self):
        for text, value in [("Revenue: 5m", 5e6), ("5 m users", 5e6), ("Width: $5m", 5e6), ("Length: 5M", 5e6), ("WIDTH 200 MM", 2e8),
                            ("depth of market 5m", 5e6), ("a 5m long position", 5e6), ("They are net 5m long.", 5e6), ("Revenue: \u00a35m\u00b2", 5e6), ("5m long-term debt", 5e6), ("5m high yield notes", 5e6),
                            ("Width: USD 5m", 5e6), ("Width: \u20ac5m", 5e6), ("at length, revenue reached 5m", 5e6),
                            ("12 mm", 1.2e7), ("deal size 5 x 10m", None)]:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text)[-1], value or 1e7)

    def test_a_document_with_a_declared_scale_is_unchanged(self):
        self.assertFalse(value_supported(5, "Length: 5 m", M, number_classes("In millions of U.S. dollars\nLength: 5 m\n")))


class ShownUnitTest(unittest.TestCase):
    def shown(self, citation, value):
        return shown_unit({"type": "quote", "format": "number", "value": value, "citation": citation})

    def test_an_attached_unit_is_shown_as_printed(self):
        for citation, value, unit in [("Weight: 200g", 200, "g"), ("Battery life: 8h", 8, "h"), ("Storage: 128GB", 128, "GB"),
                                      ("Width: 200 mm", 200, "mm"), ("Length: 5m", 5, "m"), ("Volume: 1.8L", 1.8, "L")]:
            with self.subTest(citation=citation):
                self.assertEqual(self.shown(citation, value), unit)

    def test_a_decade_a_name_and_a_million_are_not_units(self):
        for citation, value in [("since the 1990s", 1990), ("Revenue: 5m", 5e6), ("12x leverage", 12), ("a 747s fleet", 747)]:
            with self.subTest(citation=citation):
                self.assertEqual(self.shown(citation, value), "")


if __name__ == "__main__":
    unittest.main()
