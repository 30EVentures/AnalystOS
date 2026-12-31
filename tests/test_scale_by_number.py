"""Slice 157 follow-up - "in millions" applies to amounts, not to every number.
See specs/slice-157/spec.md, items 16 to 19."""

import time
import unittest

from analystos.l2 import analyze
from analystos.l4.seal import build_bundle
from analystos.l4.seal_verify import number_classes, supported_values, value_supported, verify_bundle

M = 1_000_000
TEXT = """Marrow Group reports results for the quarter ended September 30, 2026.
Total revenue of $362.2 million, compared with $303.7 million in the third quarter of 2025.
Gross margin of 40.3%, compared with 42.1% a year earlier.
Net income of $12.4 million, or $0.10 per diluted share, compared with $0.15 per diluted share.
The platform had 486,000 subscribers, compared with 322,000 a year earlier.
It operated 164 clinics, compared with 153 a year earlier, and employed 7,840 people.
Days sales outstanding were 52 days. The plan costs $9.99 per month.
(in millions of dollars, except per share amounts)
Item | Three months ended June | % change | Q3 2026
Revenue | 303.7 | 19.3 | 362.2
Operating loss | (4.5) | 7.1 | (6.2)
Diluted earnings per share | $0.15 | 3.3 | $0.12
Gross margin | 1,279 | 2.2 | 1,458
Clinics | 198.4 | 14.1 | 226.3
Employees | 7,090 | 10.6 | 7,841
Interest rate swap liabilities | 11.1 | 12.6 | 12.5
"""
CLASSES = number_classes(TEXT)
FOLDED = analyze._match_key(TEXT)

RIGHT = [
    ("$362.2 million", 362.2 * M), ("40.3%", 40.3), ("42.1%", 42.1), ("$0.10 per diluted share", 0.10),
    ("486,000 subscribers", 486_000), ("322,000", 322_000), ("164 clinics", 164), ("153", 153),
    ("7,840 people", 7_840), ("52 days", 52), ("303.7", 303.7 * M), ("362.2", 362.2 * M), ("(6.2)", -6.2 * M),
    ("$0.12", 0.12), ("7,841", 7_841), ("19.3", 19.3), ("$362.2", 362.2 * M),
]
OPEN = ["1,458", "$9.99", "12.5", "226.3"]  # the document does not say what these are


class EachNumberIsReadFromItsSurroundingsTest(unittest.TestCase):
    def accepts(self, citation, value):
        return analyze._value_matches_text(value, citation, M, CLASSES)

    def test_the_right_size_is_accepted_and_the_wrong_one_refused(self):
        for citation, value in RIGHT:
            with self.subTest(citation=citation):
                self.assertAlmostEqual(self.accepts(citation, value), value)
                self.assertIsNone(self.accepts(citation, value * M))
                self.assertIsNone(self.accepts(citation, value / M if abs(value) > M else -value))

    def test_a_number_the_document_leaves_open_is_left_out_at_either_size(self):
        for citation in OPEN:
            printed = float(citation.strip("$").replace(",", ""))
            for value in (printed, printed * M):
                with self.subTest(citation=citation, value=value):
                    self.assertIsNone(self.accepts(citation, value))

    def test_a_number_with_two_readings_is_left_out_unless_the_quote_settles_it(self):
        text = "(in millions)\nWe opened 52 clinics.\nItem | Q3 2026\nRevenue | 52\n"
        classes = number_classes(text)
        for value in (52, 52 * M):
            self.assertIsNone(analyze._value_matches_text(value, "52", M, classes))
        self.assertEqual(analyze._value_matches_text(52, "52 clinics", M, classes), 52)

    def test_wording_that_once_misled_the_rule(self):
        cases = {  # wording: {digits: the one certain size, or None}
            "EPS of $1.25, up from $1.10": {"1.25": 1, "1.10": 1},
            "revenue of 362.2 and earnings per share of 0.35": {"362.2": M, "0.35": 1},
            "Headcount was 7,840, compared with 7,090.": {"7840": 1, "7090": 1},
            "Revenue was 362.2, compared with 303.7": {"362.2": M, "303.7": M},
            "Total debt 412.5 338.0": {"412.5": M, "338.0": M},
            "repurchased 12 shares": {"12": None},
            "revenue per employee of $46,200": {"46200": None},
            "Personnel | 412": {"412": None},
            "Note 12: revenue 55.0": {"12": None, "55.0": M},
        }
        for wording, expected in cases.items():
            classes = number_classes(wording)
            for digits, size in expected.items():
                with self.subTest(wording=wording, digits=digits):
                    certain = [v for v, sure in supported_values(digits, M, classes) if sure]
                    self.assertEqual(certain, [] if size is None else [float(digits) * size])

    def certain(self, text, citation):
        return [v for v, sure in supported_values(citation, M, number_classes("(in millions)\n" + text)) if sure]

    def test_amounts_beside_a_percentage_a_rate_or_a_per_share_figure_stay_amounts(self):
        head = "Item | 2026 | 2025\nTotal debt | 900 | 800\n"
        for text, citation in (
            ("Revenue for 2026 was $512.", "$512"),  # once an endless loop
            ("Cash at September 30, 2026 was $95.0.", "$95.0"),
            ("Revenue rose 7% to 1,842.0 from 1,715.0.", "1,842.0"), ("Revenue rose 7% to 1,842.0 from 1,715.0.", "1,715.0"),
            ("We paid dividends of $0.24 per share totaling $105.2.", "$105.2"),
            ("We reported EPS of $2.31 and returned $412 to shareholders.", "$412"),
            (head + "5.25% senior notes due 2029 | 512 | 500", "512"),
            (head + "Capital expenditures for new stores | 512 | 500", "512"),
            ("Item | 2026 | % Change\nRevenue | $ | 1,842 | 7", "1,842"),
        ):
            with self.subTest(text=text, citation=citation):
                self.assertEqual(self.certain(text, citation), [float(citation.strip("$").replace(",", "")) * M])

    def test_rows_with_unknown_names_are_amounts_only_where_they_add_up_to_one(self):
        table = "Segment | 2026 | 2025\nClinics | 226.3 | 198.4\nDiagnostics | 96.8 | 81.2\nTotal revenue | 323.1 | {}"
        self.assertEqual(self.certain(table.format("279.6"), "226.3"), [226.3 * M])
        self.assertEqual(self.certain(table.replace("323.1", "400.0").format("279.6"), "226.3"), [])
        shares = "Channel | 2026\nOnline | 60.2\nStores | 39.8\nTotal revenue | 100.0"
        self.assertEqual(self.certain(shares, "60.2"), [])
        self.assertEqual(self.certain("Metric | 2026\nRevenue | 900\nLoad factor | 84.6", "84.6"), [])

    def test_shares_under_a_per_share_heading_are_not_per_share_figures(self):
        head = "Item | 2026 | 2025\nEarnings per share: |  | \n"
        self.assertEqual(self.certain(head + "Diluted shares outstanding | 183.6 | 187.0", "183.6"), [])
        for text, citation in (("Item | 2026\nPer share: | \nDiluted weighted average outstanding | 183.6", "183.6"),
                               ("Earnings per share:\nBasic materials 412.5 388.1", "412.5")):
            self.assertNotIn(float(citation), self.certain(text, citation))
        self.assertEqual(self.certain("Shares used in computing net income per share:\nBasic 181.7 184.6", "181.7"), [])

    def test_a_change_column_without_a_heading_or_a_sign_is_left_out(self):
        for row, change in (("Net sales $4,217 $3,967 6.3", "6.3"), ("Net sales 421.7 396.7 6.3", "6.3"),
                            ("Operating revenue: \nPassenger revenue | $2,981 | $2,807 | 6.2", "6.2"),
                            ("Net sales 4,217 3,967 6 8,310 7,802 7", "7")):
            with self.subTest(row=row):
                self.assertEqual(self.certain(row, change), [])
        self.assertEqual(self.certain("Interest expense 87 92 (5.4)%", "(5.4)%"), [-5.4])

    def test_only_the_documents_own_scale_reaches_a_bare_amount(self):
        rows = "Item | 2026\nTotal revenue | 212,419\nARR (in millions) | 912"
        classes = number_classes("(in thousands)\n" + rows)
        self.assertEqual([v for v, sure in supported_values("212,419", M, classes) if sure], [212_419_000.0])
        self.assertEqual([v for v, sure in supported_values("912", M, classes) if sure], [912e6])  # the row's own scale (Slice 160)
        both = number_classes("(in thousands)\n" + rows + "\n\nAll figures below are in millions.\nCosts | 5")
        self.assertEqual([v for v, sure in supported_values("212,419", M, both) if sure], [])
        shares = number_classes("(in millions, shares in thousands)\n" + rows.split("\nARR")[0])
        self.assertEqual([v for v, sure in supported_values("212,419", M, shares) if sure], [212_419 * 1e6])

    def test_what_is_not_clearly_an_amount_is_never_scaled(self):
        head = "Item | 2026 | 2025\nRevenue | 900 | 800\n"
        for text, citation in (
            (head + "Earnings per share: |  | \nDiluted | 2.31 | 1.98", "2.31"),
            (head + "As a percentage of revenue: |  | \nCost of revenue | 22 | 24", "22"),
            (head + "Number of stores: |  | \nOpened | 31 | 28", "31"),
            (head + "CET1 | 12.4 | 11.8", "12.4"), (head + "ARPU | 42.15 | 39.80", "42.15"),
            (head + "Oil ($/Bbl) | 71.20 | 78.40", "71.20"), (head + "Cash dividends declared | 0.24 | 0.22", "0.24"),
            (head + "Stores | 412 | 400", "412 million"), (head + "Gross margin | 40.3 | 41", "40.3 million"),
            (head + "Shares outstanding | 45,210,332 | 44,900,120", "45,210,332"),
            ("Item | 2026 | YoY\nRevenue | 1,842 | 7.4", "7.4"), ("Item | 2026 | \nComparable sales | 4.2 | %", "4.2"),
            ("The stock closed at $87.50.", "$87.50"), ("Customers with ARR above $100,000 grew.", "$100,000"),
            ("The market is worth $3.9 trillion.", "$3.9"), ("Lease operating costs fell to $9.85/Boe.", "$9.85"),
        ):
            with self.subTest(text=text, citation=citation):
                self.assertNotIn(float(citation.split()[0].strip("$").replace(",", "")) * M, self.certain(text, citation))

    def test_a_count_word_from_another_row_does_not_settle_an_amount(self):
        text = "Item | 2026\nRevenue | 1,842\nEmployees | 4,120"
        self.assertNotIn(1842.0, self.certain(text, "1,842 Employees"))

    def test_nothing_changes_without_a_declared_scale(self):
        for citation, printed in (("40.3%", 40.3), ("7,840 people", 7_840), ("1,458", 1_458), ("$1.9 billion", 1.9e9)):
            self.assertEqual(analyze._value_matches_text(printed, citation, 1, None), printed)

    def test_a_quote_and_a_calculation_go_through_the_same_rule(self):
        quote = {"type": "quote", "exact_text": "7,840 people", "has_value": True, "value": 7_840,
                 "sentence": "It employed {value} people.", "format": "number"}
        self.assertEqual(analyze._verify_quote(quote, FOLDED, M, CLASSES)[0]["value"], 7_840)
        self.assertIsNone(analyze._verify_quote({**quote, "value": 7_840 * M}, FOLDED, M, CLASSES)[0])
        growth = {"type": "computed", "operation": "growth_percent", "result": 7.19, "format": "percent",
                  "sentence": "Clinics grew {value}.", "has_total": False,
                  "operands": [{"exact_text": "153", "value": 153}, {"exact_text": "164 clinics", "value": 164}]}
        fact, reason = analyze._verify_computed(growth, FOLDED, M, CLASSES)
        self.assertIsNotNone(fact, reason)
        self.assertAlmostEqual(fact["value"], (164 - 153) / 153 * 100)


class TheSealAgreesTest(unittest.TestCase):
    def status(self, facts, text=TEXT):
        segments = [{"type": "quote", "label": "x", "value": v, "format": "usd", "citation": c} for c, v in facts]
        bundle = build_bundle({"tier": "plain", "segments": segments, "report": None, "document_text": text, "source_hash": "b" * 64})
        return {c["name"]: c["status"] for c in verify_bundle(bundle, source_text=text)["checks"]}["values_match_citations"]

    def test_a_seal_over_correctly_sized_figures_verifies(self):
        self.assertEqual(self.status(RIGHT), "pass")

    def test_a_seal_that_scales_a_count_a_percentage_or_a_per_share_figure_fails(self):
        for fact in (("7,840 people", 7_840 * M), ("40.3%", 40.3 * M), ("$0.10 per diluted share", 0.10 * M)):
            with self.subTest(fact=fact):
                self.assertEqual(self.status([fact]), "fail")

    def test_an_earlier_seal_still_verifies_where_the_document_is_unclear(self):
        self.assertEqual(self.status([("1,458", 1_458 * M), ("12.5", 12.5 * M), ("303.7", 303.7 * M)]), "pass")

    def test_whatever_the_analyzer_stores_the_verifier_accepts(self):
        stored = 0
        for digits in {key.rstrip("%") for key in CLASSES}:
            for citation in (digits, f"${digits}", f"({digits})", f"{digits}%", f"{digits} people", f"{digits} million"):
                for value in (float(digits), float(digits) * M, -float(digits), -float(digits) * M):
                    kept = analyze._value_matches_text(value, citation, M, CLASSES)
                    if kept is not None:
                        stored += 1
                        self.assertTrue(value_supported(kept, citation, M, CLASSES), (citation, value))
        self.assertGreater(stored, 100)


class LargeInputTest(unittest.TestCase):
    def test_the_largest_document_and_awkward_input_are_read_quickly(self):
        big = (TEXT * (analyze.MAX_DOCUMENT_CHARS // len(TEXT)))
        limit = analyze.MAX_DOCUMENT_CHARS
        for text in (big, "1 " * (limit // 2), "per " * (limit // 4) + "5", "(" * limit + "5", "new a " * (limit // 6) + "| 5",
                     "5 | " * (limit // 4), "1," * (limit // 2), " " * limit + "5", "a | 5\n" * (limit // 6), "5% " * (limit // 3), "$1" * (limit // 2), "in millions " * (limit // 12)):
            started = time.monotonic()
            number_classes(text)
            self.assertLess(time.monotonic() - started, 20, text[:20])


if __name__ == "__main__":
    unittest.main()
