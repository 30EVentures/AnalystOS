"""Slice 160: every number and unit is read, and shown, as the document prints it."""
import unittest

from analystos.l2 import analyze, narrate
from analystos.l4 import deck, measure
from analystos.l4.export import display_value, format_shown
from analystos.l4.rich_export import _resolve_chart
from analystos.l4.seal_verify import detect_scale, document_classes, supported_values, value_supported
from analystos.packs.consulting import quote_number_is_whole
from analystos.packs.numbers import find_numbers

K, M, B, T = 1e3, 1e6, 1e9, 1e12
SIZES = {"thousand": K, "K": K, "k": K, "million": M, "Million": M, "M": M, "m": M, "mm": M, "MM": M, "mn": M, "mln": M, "mio": M,
         "billion": B, "B": B, "b": B, "bn": B, "Bn": B, "bln": B, "trillion": T, "tn": T, "trn": T}


def certain(citation, document=None):
    document = document or citation
    return [v for v, sure in supported_values(citation, detect_scale(document), document_classes(document)) if sure]


def verify(document, citation, value, claimed="usd", **extra):
    seg = {"type": "quote", "exact_text": citation, "has_value": True, "value": value, "sentence": "It was {value}.",
           "format": claimed, "label": "L", **extra}
    return analyze._verify_segment(seg, analyze._match_key(document), detect_scale(document), document_classes(document), measure.Source(document))


def shown(document, value, claimed="usd", citation=None):
    fact, reason = verify(document, citation or document, value, claimed)
    return display_value(fact) if fact else None


class SizeWordsTest(unittest.TestCase):
    def test_every_size_word_attached_spaced_and_hyphenated(self):
        for word, size in SIZES.items():
            for gap in ("", " ", "\u00a0") + (("-",) if len(word) > 4 else ()):
                for money in ("$", "US$", "€", "NOK ", ""):
                    for head in ("", "Results for the year (in millions, except per share data)\n") if money else ("",):
                        text = f"Revenue was {money}1,842.5{gap}{word} in the year."
                        with self.subTest(text=head + text):
                            self.assertEqual(certain(text, head + text), [1842.5 * size])

    def test_basis_points_are_never_billions(self):
        for text in ("25bps", "25 bps", "25bp", "25 bp", "25 basis points", "25-basis-point"):
            for head in ("", "(in billions)\n"):
                with self.subTest(text=text, head=head):
                    document = f"{head}The spread widened by {text} in the year."
                    self.assertEqual(certain(document.splitlines()[-1], document), [25.0])
            for claimed in ("usd", "percent", "number"):
                self.assertRegex(shown(f"The spread widened by {text}.", 25, claimed), r"^25 (?:bps?|basis[ -]points?)$")

    def test_a_word_that_starts_like_a_size_is_not_one(self):
        for word in ("brands", "billets", "bars", "members", "months", "tonnes", "kilometres", "megawatts", "minutes"):
            self.assertEqual(certain(f"The total was 25 {word}."), [25.0], word)

    def test_a_capital_t_is_trillion_only_after_a_currency(self):
        self.assertEqual(certain("A market of $5T today"), [5e12])
        self.assertEqual(certain("A load of 5T today"), [])

    def test_brackets_and_minus_signs(self):
        for text, value in (("(200) million", -2e8), ("$(1.5) billion", -1.5e9), ("-$200m", -2e8), ("\u2212$200m", -2e8), ("\u2212200", -200.0)):
            self.assertEqual(certain(f"The result was {text} for the year."), [value], text)

    def test_a_range_shares_its_size(self):
        for text, low, high in (("$200 to $250 million", 2e8, 2.5e8), ("$1.2-1.4 billion", 1.2e9, 1.4e9), ("between $5 and $6bn", 5e9, 6e9)):
            self.assertEqual(certain(f"Guidance is {text} for the year"), [low, high], text)
        self.assertEqual(certain("It went from $900 to $1.2 million"), [1.2e6])  # 900 of what is not said

    def test_digits_that_could_be_misread_are_not_read(self):
        for text in ("€12,5", "€1.234,56", "CHF 1'234", "NOK 1 234 million", "1\u202f234"):
            self.assertEqual(certain(f"The amount was {text} in total"), [], text)
        self.assertEqual(certain("₹1,23,45,678 was paid"), [12345678.0])


class HeadingTest(unittest.TestCase):
    def test_every_way_a_heading_declares_its_size(self):
        for heading, size in {
            "(in millions)": M, "(NOK million)": M, "NOK million": M, "(USD millions)": M, "($ millions)": M, "($m)": M, "(£m)": M,
            "(US$ million)": M, "($000s)": K, "($'000)": K, "(in $ billions)": B, "($bn)": B, "(in trillions)": T, "(in ¥ millions)": M,
            "(in million euros)": M, "(dollars in millions)": M, "(in thousands of U.S. dollars)": K, "(₹ in crore)": 1e7, "(in lakhs)": 1e5,
            "(000s)": K, "All amounts are in €m": M,
        }.items():
            document = f"Statement of income\n{heading}\nItem | 2026 | 2025\nRevenue | 1,842.0 | 1,700.5\nGross margin | 40.3% | 41.0%"
            with self.subTest(heading=heading):
                self.assertEqual(certain("Revenue | 1,842.0", document), [1842.0 * size])
                self.assertEqual(certain("40.3%", document), [40.3])

    def test_prose_does_not_declare_a_size(self):
        for text in ("Thousands of pounds of copper were sold for $5", "It cost several EUR million last year and 40 people left",
                     "We invested $5 million in 2025", "He ran in 5 of the 8 races"):
            self.assertEqual(detect_scale(text), 1, text)

    def test_a_row_with_its_own_size(self):
        document = "Item | 2026\nRevenue (£m) | 200\nEmployees | 7,840"
        self.assertEqual(certain("Revenue (£m) | 200", document), [2e8])
        self.assertEqual(certain("Employees | 7,840", document), [7840.0])

    def test_a_quote_cannot_stop_before_the_size_word(self):
        self.assertEqual(certain("Revenue: 50", "Revenue: 50 million for the year"), [5e7])
        self.assertEqual(certain("Revenue: 50", "Revenue: 50mn for the year"), [5e7])
        self.assertEqual(certain("50", "Revenue: 50 million. We run 50 clinics."), [])
        self.assertEqual(certain("50 clinics", "Revenue: 50 million. We run 50 clinics."), [50.0])

    def test_whatever_the_analyzer_accepts_the_seal_accepts(self):
        for document, citation in (("Revenue: 50 million", "Revenue: 50"), ("(£m)\nItem | 2026\nRevenue | 200", "Revenue | 200")):
            for value in certain(citation, document):
                self.assertTrue(value_supported(value, citation, detect_scale(document), document_classes(document)))


class ShownUnitTest(unittest.TestCase):
    def test_the_document_decides_whatever_the_model_claims(self):
        for text, value, expected in (
            ("Revenue was £5bn", 5e9, "£5.0B"), ("Revenue was €200 million", 2e8, "€200.0M"), ("Revenue was NOK 200 million", 2e8, "NOK 200.0M"),
            ("Revenue was C$40 million", 4e7, "C$40.0M"), ("Revenue was 200 million euros", 2e8, "€200.0M"), ("Revenue was $200 million", 2e8, "$200.0M"),
            ("Market value of $5 trillion", 5e12, "$5.0T"), ("Margin was 40.3%", 40.3, "40.3%"), ("The coupon is 5.125%", 5.125, "5.125%"),
            ("Margin rose 1.8 percentage points", 1.8, "1.8 percentage points"), ("Leverage was 2.5x", 2.5, "2.5x"), ("Cover was 2.5 times", 2.5, "2.5 times"),
            ("We employ 7,840 people", 7840, "7,840"), ("We hold 85.25 million shares", 85.25e6, "85,250,000"), ("EPS was $0.105 per share", 0.105, "$0.105"),
            ("The price was 85 cents", 85, "85 cents"), ("It weighs 180 g", 180, "180 g"),
        ):
            for claimed in ("usd", "percent", "number", "text"):
                with self.subTest(text=text, claimed=claimed):
                    self.assertEqual(shown(text, value, claimed), expected)

    def test_the_unit_is_found_when_the_quote_leaves_it_out(self):
        self.assertEqual(shown("Revenue was €200 million in 2026.", 2e8, citation="200 million"), "€200.0M")
        self.assertEqual(shown("Spread: 25 bps", 25, "percent", citation="Spread: 25"), "25 bps")
        self.assertEqual(shown("Margin guidance is 4-5% this year", 4, "number", citation="4"), "4.0%")

    def test_table_units_come_from_the_row_the_column_and_the_heading(self):
        document = ("Income statement (NOK million)\nItem | 2026 | 2025 | % change\nRevenue | 1,842 | 1,700 | 8.4\n"
                    "Employees | 7,840 | 7,090 | 10.6\nGross margin | 40.3% | 41.0% | ")
        self.assertEqual(shown(document, 1842e6, "usd", "Revenue | 1,842"), "NOK 1.842B")
        self.assertEqual(shown(document, 40.3, "usd", "Gross margin | 40.3%"), "40.3%")

    def test_money_without_a_known_currency_has_no_sign(self):
        self.assertEqual(shown("Item | 2026\nRevenue | 4,200,000", 4.2e6, "usd", "Revenue | 4,200,000"), "4.2M")
        self.assertEqual(shown("Item | 2026\nRevenue | 4,200,000\nPaid in € and in $", 4.2e6, "usd", "Revenue | 4,200,000"), "4.2M")

    def test_the_sentence_cannot_add_a_unit_or_a_number(self):
        fact, _ = verify("Revenue was £5bn", "Revenue was £5bn", 5e9, sentence="Revenue was ${value} billion.")
        self.assertEqual(fact["sentence"], "Revenue was {value}.")
        fact, _ = verify("Revenue was £5bn", "Revenue was £5bn", 5e9, sentence="Revenue rose 40% to {value}.", label="Revenue")
        self.assertEqual(fact["sentence"], "Revenue: {value}.")

    def test_the_narrative_cannot_add_a_unit(self):
        fact, _ = verify("Revenue was £5bn", "Revenue was £5bn", 5e9)
        for text in ("It was £{{0}}.", "It was {{0}} trillion.", "It was {{0}}%.", "It was {{0}} dollars."):
            self.assertTrue(narrate._validate_paragraph(text, [fact]), text)
        self.assertIsNone(narrate._validate_paragraph("It was {{0}}.", [fact]))


class CalculationTest(unittest.TestCase):
    def compute(self, document, operation, operands, result, claimed="usd"):
        seg = {"type": "computed", "operation": operation, "operands": [{"exact_text": t, "value": v} for t, v in operands],
               "result": result, "format": claimed, "sentence": "It was {value}.", "label": "L"}
        fact, _ = analyze._verify_segment(seg, analyze._match_key(document), detect_scale(document), document_classes(document), measure.Source(document))
        return display_value(fact) if fact else None

    def test_different_units_are_not_combined(self):
        text = "Revenue was $50 million, costs were €20 million, margin was 40.3%, up from 38.1%, with 120 people."
        self.assertIsNone(self.compute(text, "difference", [("$50 million", 5e7), ("€20 million", 2e7)], 3e7))
        self.assertIsNone(self.compute(text, "difference", [("$50 million", 5e7), ("40.3%", 40.3)], 49999959.7))
        self.assertEqual(self.compute(text, "difference", [("40.3%", 40.3), ("38.1%", 38.1)], 2.2, "percent"), "2.2 percentage points")

    def test_same_units_keep_theirs(self):
        text = "Sales were €50 million and €20 million; spreads were 25 bps and 40 bps; $50 million over $20 million."
        self.assertEqual(self.compute(text, "sum", [("€50 million", 5e7), ("€20 million", 2e7)], 7e7), "€70.0M")
        self.assertEqual(self.compute(text, "difference", [("40 bps", 40), ("25 bps", 25)], 15, "percent"), "15 bps")
        self.assertEqual(self.compute(text, "ratio", [("$50 million", 5e7), ("$20 million", 2e7)], 2.5, "percent"), "2.5x")
        self.assertEqual(self.compute(text, "growth_percent", [("€20 million", 2e7), ("€50 million", 5e7)], 150), "150.0%")

    def test_a_chart_does_not_mix_units(self):
        facts = [verify(t, t, v)[0] for t, v in (("Revenue was $50 million", 5e7), ("Revenue was €50 million", 5e7), ("Cost was $20 million", 2e7))]
        self.assertIsNone(_resolve_chart({"series": [{"fact_index": 0}, {"fact_index": 1}]}, facts))
        self.assertIsNotNone(_resolve_chart({"series": [{"fact_index": 0}, {"fact_index": 2}]}, facts))


class DeckMemoWorkbookTest(unittest.TestCase):
    def test_the_same_size_words(self):
        for word, size in SIZES.items():
            for gap in ("", " "):
                with self.subTest(text=f"$5{gap}{word}"):
                    self.assertEqual([t.value for t in find_numbers(f"We spent $5{gap}{word} there")], [5 * size])

    def test_a_foreign_currency_is_not_a_plain_number(self):
        for text in ("we spent NOK 200 million there", "we spent 200 million euros there"):
            self.assertFalse(quote_number_is_whole(text, text), text)

    def test_printed_units_and_decimals_are_shown(self):
        base = {"basis": "client", "unit": "other"}
        self.assertEqual(deck.format_value({**base, "value": 25, "quote": "the spread was 25 bps"}), "25 bps")
        self.assertEqual(deck.standing_value({**base, "value": 180, "quote": "it weighs 180 g"}), "180 g")
        self.assertEqual(deck.format_value({**base, "unit": "percent", "value": 5.125, "quote": "a 5.125% coupon"}), "5.125%")
        self.assertEqual(deck.format_value({**base, "unit": "count", "value": 12.5, "quote": "about 12.5 staff"}), "12.5")

    def test_format_shown_keeps_what_was_printed(self):
        for value, spec, text in ((5.125, "percent", "5.125%"), (2.55, "number", "2.55"), (12.345678901, "percent", "12.3%"), (1.5e12, "usd", "$1.5T")):
            self.assertEqual(format_shown(value, spec), text)


if __name__ == "__main__":
    unittest.main()
