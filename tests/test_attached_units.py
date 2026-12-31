"""Slice 159 - a number with its unit attached is read whole, or not at all."""

import contextlib
import io
import time
import unittest
from pathlib import Path

from analystos.l2 import analyze
from analystos.l2.analyze import analyze_document
from analystos.l4 import seal_verify
from analystos.l4.seal_verify import document_classes, number_classes, parse_numbers, supported_values, value_supported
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
             ("25bps", 25, 2), ("12pp", 12, 1), ("0.8g", 0.8, 0), ("3.5GHz", 3.5, 3), ("1,240kg", 1240, 124), ("90mins", 90, 9),
             ("240V", 240, 24), ("1.8L", 1.8, 1)]
    # "50mn", "$50mln", "5tn" and the like are read as sizes since Slice 160.
    UNKNOWN = ["2024E", "FY2026E", "1,842a", "1,240employees", "100cr", "10th", "90min", "45min the second half", "450EUR million", "450EUR millions", "450USD thousands", "450EUR Mio", "45USD billions"]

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
            ("7k", [7000]), ("(2.5) M", [-2.5e6]), ("4K", [4000]), ("12.5%", [12.5]), ("5 MB", [5]), ("5MB", [5]), ("10-K", [10]),
            ("3Q24", [24]), ("Revenue was 1,842.", [1842]), ("1.2.3", []), ("", []), ("9 b", [9e9]),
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
    """"mm" is million in a financial document. It is millimetres only where the document's own
    lines say so, never on the word of the citation a model wrote."""

    def reads(self, document, citation):
        classes = document_classes(document)
        return [v for v, _ in supported_values(citation, 1, classes)]

    def test_a_line_that_names_a_length_makes_mm_millimetres(self):
        for line, cite, values in [
            ("Width: 200 mm", "Width: 200 mm", [200]), ("Width: 200mm", "200mm", [200]), ("Width | 200 mm | 180 mm", "Width | 200 mm | 180 mm", [200, 180]),
            ("Dimensions: 200 x 100 x 50 mm", "Dimensions: 200 x 100 x 50 mm", [200, 100, 50]), ("Diameter (mm): 12.5 mm", "12.5 mm", [12.5]),
            ("Dimensions: 200mm (W) x 100mm (H)", "Dimensions: 200mm (W) x 100mm (H)", [200, 100]),
        ]:
            with self.subTest(line=line):
                self.assertEqual(self.reads(f"Label A\n{line}\nPrice: $20\n", cite), values)

    def test_money_and_counts_stay_millions(self):
        for line in ["Market depth: 5mm shares", "Market depth: 5mm", "Order book depth was 5mm shares", "Backlog length: 5mm", "Width: $5mm", "Width: 5mm EUR",
                     "Depth ($): 5mm", "Width: USD 5mm", "The height of 5mm users", "Class B tranche thickness: 5mm", "Revenue: 5mm", "WIDTH: 5MM",
                     "They are 5mm wide", "5mm long", "Depth: 5mm", "Length: 5mm", "Thickness: 5mm", "The width was 5mm."]:
            with self.subTest(line=line):
                self.assertEqual(self.reads(f"Update\n{line}\n", line), [5e6])

    def test_one_money_use_of_mm_anywhere_settles_it(self):
        for other in ["Revenue | 20mm", "Results ($mm)", "Metric ($) | 2023", "Results (in mm)", "US$ in mm", "Results (USD mm)", "Results (mm)", "Results (\u20b9 mm)", "Metric (\u20b9) | 2023"]:
            with self.subTest(other=other):
                self.assertEqual(self.reads(f"{other}\nHeight | 5mm\n", "Height | 5mm"), [5e6])

    def test_m_is_always_million(self):
        for line in ["Length: 5 m", "Market depth: 5m shares", "The app reached a height of 12m users", "Adjusted EBITDA: 45m\u00b2", "SEK 45m\u00b2", "Length of 5m pounds"]:
            with self.subTest(line=line):
                self.assertTrue(all(v >= 5e6 for v in self.reads(f"Update\n{line}\n", line)))

    def test_the_citation_cannot_supply_the_evidence(self):
        for line, cite in [("Market depth: $5mm", "Market depth: 5mm"), ("Width (in): 200", "Width (in): 200 mm"), ("Distance: 12 miles", "Distance: 12 mm")]:
            with self.subTest(line=line):
                self.assertTrue(all(v >= 5e6 for v in self.reads(f"Update\n{line}\n", cite)))

    def test_through_the_analyzer(self):
        doc = "Label A\nWidth: 200 mm\n"
        self.assertEqual([s["value"] for s in verified(doc, segment(exact_text="Width: 200 mm", value=200))], [200])
        self.assertEqual(verified(doc, segment(exact_text="Width: 200 mm", value=2e8)), [])
        self.assertEqual(verified("Trading\nMarket depth: 5m shares\n", segment(exact_text="Market depth: 5m shares", value=5)), [])

    def test_a_document_with_a_declared_scale_is_unchanged(self):
        doc = "In millions of U.S. dollars\nLength: 5 mm\n"
        self.assertFalse(value_supported(5, "Length: 5 mm", M, document_classes(doc)))


class ReviewCasesTest(unittest.TestCase):
    def test_a_currency_with_a_physical_unit_is_not_read(self):
        for text in ["$45min 2023", "$45min", "$5min 2023", "\u20ac120min", "\u00a345min", "$45ms", "\u20b950L in fees", "Rs 50L", "SEK 45min", "45min 2023"]:
            with self.subTest(text=text):
                self.assertEqual([n for n in parse_numbers(text) if n != 2023], [])
        self.assertEqual(parse_numbers("$50USD"), [50])

    def test_letters_of_any_alphabet_count(self):
        for text in ["50\u043c\u043b\u043d", "5\u4e07", "\u58f2\u4e0a1,842\u5104\u5186"]:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text), [])
        self.assertEqual(parse_numbers("40\u00b0C and 50\u20ac and 12\u00b5g"), [40, 50, 12])

    def test_a_full_stop_before_a_scale_word(self):
        self.assertEqual(parse_numbers("$5.million and $5.m"), [5e6, 5e6])

    def test_points_never_take_the_declared_scale(self):
        for text in ["25bp", "25 bp", "12pp", "12ppt"]:
            doc = f"In millions of U.S. dollars\nRevenue was $1,842. The spread widened {text}."
            n = float(text[:2])
            with self.subTest(text=text):
                self.assertTrue(value_supported(n, f"The spread widened {text}", M, number_classes(doc)))
                self.assertFalse(value_supported(n * M, f"The spread widened {text}", M, number_classes(doc)))

    def test_under_a_declared_scale_only_a_rate_may_touch_a_number(self):
        # a footnote letter or a glued "in" is not evidence of a unit: "1,842d" is 1,842 million
        for line in ["Revenue | 1,842d | 1,715", "Net sales were 1,842in 2023.", "Revenue | $ | 1,842.0d", "Revenue 1,842g 1,715", "Revenue was $1,842in 2023"]:
            doc = f"(in millions)\nItem | 2023 | 2022\n{line}\n"
            for cite in (line.rstrip("."), "1,842"):
                with self.subTest(line=line, cite=cite):
                    self.assertFalse(value_supported(1842, cite, M, document_classes(doc)))
        clean = document_classes("(in millions)\nItem | 2023 | 2022\nRevenue | 1,842 | 1,715\nRevenue was 1,842in 2023. Spreads widened 1,715bps.\n")
        for value in (1842, 1715):
            self.assertIn((value * M, True), supported_values(f"{value:,}", M, clean))

    def test_a_capital_letter_or_a_code_before_a_rate_is_not_money(self):
        for text, n in [("Series A 1.0x liquidation preference", 1), ("A 25bps increase", 25), ("Term Loan A 4.5x", 4.5), ("US 10yr yield", 10),
                        ("A 200g pack", 200), ("Net debt USD 2.0x", 2)]:
            with self.subTest(text=text):
                self.assertEqual(parse_numbers(text), [n])

    def test_a_rate_after_a_capital_letter_or_a_code_never_takes_the_declared_scale(self):
        for line, n in [("A 10x revenue multiple was applied", 10), ("A 50bps cost improvement", 50), ("A 50 bps cost improvement", 50),
                        ("A 15pct dividend increase", 15), ("Loan losses in the US 40bps above plan", 40), ("Total debt under Term Loan A 4.5x EBITDA", 4.5),
                        ("Net debt USD 2.0x", 2)]:
            classes = document_classes(f"(in millions)\nRevenue was $1,842.\n{line}.\n")
            with self.subTest(line=line):
                self.assertIn((n, True), supported_values(line, M, classes))
                self.assertFalse(value_supported(n * M, line, M, classes))

    def test_a_quote_that_drops_the_currency_is_judged_by_the_document(self):
        for doc, cite, n in [("Cost \u20b950L in 2023", "50L in 2023", 50), ("Receita R$50mi em 2023", "50mi em 2023", 50), ("Cost $45ma year", "45ma year", 45)]:
            with self.subTest(doc=doc):
                self.assertFalse(value_supported(n, cite, 1, document_classes(doc)))
        self.assertTrue(value_supported(50, "50L", 1, document_classes("Tank: 50L\nPrice: $20\n")))

    def test_yen_yuan_won_and_footnote_marks(self):
        for mark in ["\u5186", "\u5186\u3068\u306a\u3063\u305f", "\u5143\u4eba\u6c11\u5e01", "\uc6d0", "\u2460", "\u1d43", "\u1d9c"]:
            with self.subTest(mark=mark):
                self.assertEqual(parse_numbers(f"1,842{mark}"), [1842])

    def test_hostile_text_is_read_in_linear_time(self):
        for text in ["1," * 60_000 + "1z", "1" * 60_000 + "z", "1.1" * 40_000 + "z", "1,,," * 30_000 + "z", "Width: " + "1 mm x " * 20_000, "1 " + " " * 60_000 + "z", "Width: " + "1" * 300 + " mm z", "Width: " + "1 mm 1," * 50 + "z"]:
            with self.subTest(text=text[:8]):
                start = time.monotonic()
                parse_numbers(text)
                document_classes(text)
                self.assertLess(time.monotonic() - start, 3)

    def test_the_seal_doc_prints_the_list(self):
        doc = (Path(__file__).resolve().parents[1] / "docs" / "seal.md").read_text()
        listed = set(doc.split("<!-- attached units -->")[1].replace("`", " ").split())
        self.assertEqual(listed, set(seal_verify.ATTACHED_UNITS + seal_verify.ATTACHED_CODES))


class ShownUnitTest(unittest.TestCase):
    def shown(self, citation, value):
        return shown_unit({"type": "quote", "format": "number", "value": value, "citation": citation})

    def test_an_attached_unit_is_shown_as_printed(self):
        for citation, value, unit in [("Weight: 200g", 200, "g"), ("Battery life: 8h", 8, "h"), ("Storage: 128GB", 128, "GB"),
                                      ("Width: 200 mm", 200, "mm"), ("Volume: 1.8L", 1.8, "L")]:
            with self.subTest(citation=citation):
                self.assertEqual(self.shown(citation, value), unit)

    def test_a_decade_a_name_and_a_million_are_not_units(self):
        for citation, value in [("since the 1990s", 1990), ("Revenue: 5m", 5e6), ("Length: 5m", 5), ("12x leverage", 12), ("a 747s fleet", 747)]:
            with self.subTest(citation=citation):
                self.assertEqual(self.shown(citation, value), "")


if __name__ == "__main__":
    unittest.main()
