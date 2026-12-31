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


class ReviewFindingsTest(unittest.TestCase):
    """What two independent reviews got past the first version."""

    def test_money_rows_that_sound_like_counts(self):
        for row in ("Share repurchases", "Treasury shares", "Personnel costs", "Stock-based compensation"):
            document = f"($ in millions)\nItem | 2026\n{row} | 450.5\nRevenue | 1,842.0"
            self.assertEqual(shown(document, 450.5e6, "usd", f"{row} | 450.5"), "$450.5M", row)
        document = "($ in millions, except share data)\nItem | 2026\nShares outstanding | 85,250,000"
        self.assertEqual(shown(document, 85_250_000, "usd", "Shares outstanding | 85,250,000"), "85,250,000")

    def test_a_rate_word_does_not_stick_to_the_next_number(self):
        self.assertEqual(shown("Margins fell 25 basis points and we signed 60 leases", 60, "percent", "60 leases"), "60")
        self.assertEqual(shown("The percentage of sites audited rose and 45 were closed", 45, "percent", "45 were closed"), "45")
        self.assertEqual(shown("Spread (bps): 25", 25, "percent"), "25 bps")

    def test_a_currency_not_on_a_list_is_never_dollars(self):
        for amount in ("kr 200 million", "THB 200 million", "RM 200 million", "R 200 million", "NT$200 million", "MX$200 million", "IDR 200 million",
                       "zł 200 million", "200 million New Zealand dollars", "200 million Fijian dollars"):
            text = f"Revenue was {amount} this year. A USD 5 million loan was repaid."
            self.assertFalse(shown(text, 2e8, "usd", f"Revenue was {amount}").startswith("$"), amount)
        self.assertEqual(shown("We raised $5 million CAD", 5e6), "C$5.0M")
        self.assertEqual(shown("We raised CAD $4 million", 4e6), "C$4.0M")
        self.assertEqual(shown("We raised $4 million USD", 4e6), "$4.0M")

    def test_a_neighbours_currency_is_not_borrowed(self):
        text = "Marketing spend was 20 million, of which €3 million was in Europe. Revenue was $90 million."
        self.assertEqual(shown(text, 2e7, "usd", "Marketing spend was 20 million"), "20.0M")

    def test_a_currency_that_is_only_talked_about_is_not_the_documents(self):
        self.assertEqual(shown("Revenue was 50 million and the euro fell against sterling", 5e7, "usd", "Revenue was 50 million"), "50.0M")
        self.assertEqual(shown("Amounts are in euros. Revenue was 50 million", 5e7, "usd", "Revenue was 50 million"), "\u20ac50.0M")

    def test_a_unit_column(self):
        self.assertEqual(shown("Metric | Unit | 2026\nUptime | % | 99.95", 99.95, "number", "Uptime | % | 99.95"), "99.95%")

    def test_printed_decimals_survive(self):
        for text, value, expected in (("The ratio was 1.08345", 1.08345, "1.08345"), ("A rate of 0.00125%", 0.00125, "0.00125%"), ("A rate of 4.12345%", 4.12345, "4.12345%"),
                                      ("It cost $0.00025 each", 0.00025, "$0.00025"), ("It cost $1,250.75", 1250.75, "$1,250.75"),
                                      ("Worth $1.23456 trillion", 1.23456e12, "$1.23456T")):
            self.assertEqual(shown(text, value), expected)

    def test_fractions_are_not_cut_short(self):
        for text in ("The 5\u215b% notes", "The 5 1/8% notes"):
            self.assertEqual(certain(text), [], text)

    def test_doubled_units_are_refused_or_removed(self):
        fact, _ = verify("Revenue was £5bn", "Revenue was £5bn", 5e9, sentence="Revenue was GBP {value} pounds.")
        self.assertEqual(fact["sentence"], "Revenue was {value}.")
        for text in ("USD {{0}} x", "NOK {{0}} x", "{{0}}M", "{{0}} tn", "**{{0}}** million", "{{0}} per cent", "{{0}} pounds"):
            self.assertTrue(narrate._validate_paragraph(text, [fact]), text)
        points, _ = verify("Margin rose 1.8 percentage points", "Margin rose 1.8 percentage points", 1.8)
        from analystos.l4.export import value_in
        self.assertEqual(value_in("** points wider", points), "1.8")

    def test_foreign_dollars_are_not_dollars_in_a_deck(self):
        for text in ("we spent C$40 million there", "we spent A$40 million there", "we spent $40 million CAD there", "we spent CAD $40 million there",
                     "we spent £40 million there", "we spent 40 million pounds there", "we spent kr 40 million there", "we spent THB 40 million there"):
            self.assertFalse(quote_number_is_whole(text, text), text)
        for text in ("we spent $40 million there", "we spent US$40 million there", "we spent USD 40 million there"):
            self.assertTrue(quote_number_is_whole(text, text), text)

    def test_sizes_joined_to_a_currency_or_said_in_two_words(self):
        for text, value in (("\u20b9450 Cr", 4.5e9), ("\u20b985 lacs", 8.5e6), ("\u20b950L in fees", 5e6), ("$5 mil", 5e6), ("$5 Bil", 5e9), ("MSEK 412", 4.12e8), ("12.5 MEUR", 1.25e7),
                            ("TEUR 450", 450e3), ("EURm 412", 4.12e8), ("$3 hundred million", 3e8), ("\u20b95 thousand crore", 5e10), ("\u20b91.2 lakh crore", 1.2e12),
                            ("\u20ac12.5 milliard", 1.25e10), ("negative $12 million", -1.2e7), ("25 b.p.", 25)):
            self.assertEqual(certain(text), [value], text)
        for text in ("5 x 10^8 cells", "4,500 Cr", "a load of 5T"):
            self.assertEqual(certain(text), [], text)

    def test_headings_in_any_common_shape(self):
        for heading, size in (("$ in MM", 1e6), ("($B)", 1e9), ("$ mil", 1e6), ("USDm", 1e6), ("(MEUR)", 1e6), ("TEUR", 1e3), ("in k\u20ac", 1e3), ("(in Mio. EUR)", 1e6),
                              ("(000s omitted)", 1e3), ("(NOK 1,000)", 1e3), ("\u20b9 Cr", 1e7), ("\u20b9 in Lacs", 1e5), ("Unit: million yen", 1e6), ("(100 million yen)", 1e8),
                              ("in hundreds of millions of yen", 1e8), ("tens of thousands of RMB", 1e4), ("(in units of 100 million yen)", 1e8), ("R million", 1e6)):
            self.assertEqual(detect_scale(f"{heading}\nItem | 2026\nRevenue | 412.4"), size, heading)

    def test_a_heading_that_cannot_be_read_leaves_its_amounts_out(self):
        document = "(figures in the usual millions)\nItem | 2026\nRevenue | 412.4\nMargin | 40.3%"
        self.assertIsNone(verify(document, "Revenue | 412.4", 412.4)[0])
        self.assertEqual(shown(document, 40.3, "percent", "Margin | 40.3%"), "40.3%")

    def test_the_nearest_number_in_a_row(self):
        row = "Revenue | 1,842.0 | 1,835.0"
        self.assertEqual(verify(f"(in millions)\nItem | 2026 | 2025\n{row}", row, 1.835e9)[0]["value"], 1.835e9)

    def test_empty_cells_do_not_move_the_headings(self):
        document = "($ in millions)\n | 2026 | 2025 | % Change\nGoodwill | 412.0 | 398.5 | 3.4\nLeases |  | 120.5 | 8.1"
        self.assertEqual(shown(document, 398.5e6, "usd", "398.5"), "$398.5M")
        self.assertEqual(shown(document, 3.4, "usd", "3.4"), "3.4%")
        self.assertEqual(shown(document, 8.1, "usd", "8.1"), "8.1%")

    def test_two_heading_rows(self):
        document = "Results (in millions)\n | 2026 | 2025\n | $ | % | $ | %\nProduct sales | 812.4 | 65.2 | 701.0 | 63.9"
        self.assertEqual(shown(document, 65.2, "usd", "65.2"), "65.2%")
        self.assertEqual(verify(document, "65.2", 65.2e6)[0], None)

    def test_a_currency_in_a_rows_name_is_not_its_currency(self):
        document = "($ in millions)\nItem | 2026\nEuro senior notes | 812.4\nTerm loan | 200.0"
        self.assertEqual(shown(document, 812.4e6, "usd", "Euro senior notes | 812.4"), "$812.4M")
        document = "Sales by currency (CHF million) | 2026\nEUR | 412.2\nUSD | 310.8\nTotal sales | 723.0"
        self.assertEqual(shown(document, 412.2e6, "usd", "EUR | 412.2"), "CHF 412.2M")

    def test_a_minus_left_out_of_the_quote(self):
        for document, quote, value in (("Item | 2026\nNet loss | (45.2)", "45.2", 45.2), ("Margin moved \u2212120 bps", "120 bps", 120), ("EBITDA was negative $12 million", "$12 million", 12e6)):
            self.assertIsNone(verify(document, quote, value)[0], document)
        self.assertIsNotNone(verify("Gross margin improved (45.2%)", "45.2%", 45.2)[0])

    def test_written_out_dollars_under_in_millions(self):
        document = "(in millions)\nItem | 2026\nRevenue | 4,210\nAudit fees | $4,118,250\nDirector fees | $95,000"
        self.assertIsNone(verify(document, "$4,118,250", 4118250e6)[0])
        self.assertIsNone(verify(document, "$95,000", 95e9)[0])

    def test_metres_are_not_millions(self):
        self.assertIsNone(verify("The hole was drilled to 350m depth", "350m", 350e6)[0])
        self.assertIsNotNone(verify("Monthly users reached 2.1m", "2.1m", 2.1e6)[0])

    def test_the_models_unit_needs_support(self):
        for document, quote, value, claimed, expected in (
                ("Subscribers (millions) | 48.2", "48.2", 48.2e6, "usd", "48,200,000"), ("Energy per bar | 210 kcal", "210 kcal", 210, "usd", "210"),
                ("Pack of 12", "Pack of 12", 12, "usd", "12"), ("EPS (pence) | 38.9", "38.9", 38.9, "usd", "38.9 pence"),
                ("Earnings per share | 4.15", "4.15", 4.15, "percent", "4.15")):
            self.assertEqual(shown(document, value, claimed, quote), expected, document)

    def test_calculations_across_units(self):
        self.assertEqual(measure.result_unit("difference", ["percent", measure.POINTS]), "percent")
        self.assertEqual(measure.result_unit("difference", ["percent", "percent"]), measure.POINTS)
        self.assertIsNone(measure.result_unit("ratio", ["usd", "number cents"]))
        self.assertIsNone(measure.result_unit("difference", ["number", "percent"]))

    def test_words_the_model_adds_round_a_figure(self):
        for text in ("-{value}", "negative {value}", "{value} bps", "{value}x", "{value} kg", "{value} hundred", "{value} Cr", "{value} (USD millions)"):
            self.assertEqual(measure.clean_template(text).strip(), "{value}", text)
        self.assertEqual(measure.clean_label("Revenue (EUR billions)"), "Revenue")
        self.assertEqual(measure.clean_label("Revenue (restated)"), "Revenue (restated)")

    def test_the_same_digits_in_two_units(self):
        document = "Prices rose 12%. The fee is $15 per seat.\nTeam | Staff\nSales | 12\nLegal | 15"
        self.assertEqual(shown(document, 12, "number", "12"), "12")
        self.assertEqual(shown(document, 15, "number", "15"), "15")

    def test_a_column_says_more_than_the_row(self):
        document = "(RMB in thousands)\nItem | 2024 RMB | 2025 RMB | 2025 US$\nRevenue | 25,110 | 27,700 | 3,390"
        self.assertEqual(shown(document, 3.39e6, "usd", "3,390"), "$3.39M")
        self.assertEqual(shown(document, 27.7e6, "usd", "27,700"), "RMB 27.7M")
        document = "Item | 2025 | 2024 | % change\nHeadline earnings per share (cents) | 512.4 | 468.0 | 9.5"
        self.assertEqual(shown(document, 9.5, "percent", "9.5"), "9.5%")
        self.assertEqual(shown(document, 512.4, "usd", "512.4"), "512.4 cents")

    def test_korean_points(self):
        self.assertEqual(shown("Margin rose 4.7%p", 4.7, "percent"), "4.7 percentage points")

    def test_thousands_written_with_a_full_stop(self):
        self.assertIsNone(verify("in TEUR\nPosten | 2025\nEBIT | 6.118", "6.118", 6118, "usd")[0])
        self.assertIsNone(verify("Umsatz 1.250.000 EUR\nKosten 640.000 EUR", "640.000 EUR", 640, "usd")[0])
        self.assertIsNotNone(verify("The rate was 1.085 against the dollar", "1.085", 1.085, "number")[0])

    def test_size_headings_in_other_languages_and_words(self):
        for heading, size in (("(NOK 1 000)", 1e3), ("tNOK", 1e3), ("KRW in hundred millions", 1e8), ("RMB in ten thousands", 1e4)):
            self.assertEqual(detect_scale(f"{heading}\nItem | 2026\nRevenue | 880"), size, heading)
        for heading in ("in Tsd. EUR", "en milliers d'euros", "em milhares de reais"):
            self.assertIsNone(verify(f"{heading}\nItem | 2026\nRevenue | 880", "880", 880)[0], heading)

    def test_dashes_and_brackets_that_are_not_minus_signs(self):
        for text, value in (("- 1,214 customers", 1214), ("$3.75 billion - $4.25 billion", 4.25e9), ("RMB 27.7 billion (US$3.8 billion)", 3.8e9), ("Margin (40.3% of revenue)", 40.3)):
            self.assertIn(value, certain(text), text)
            self.assertNotIn(-value, certain(text), text)
        for text, value in (("Net loss | (45.2)", -45.2), ("Loss was ($4.2 million)", -4.2e6), ("Loss | - 45", -45), ("EBITDA of ($3.1m)", -3.1e6), ("fell (4.2)%", -4.2)):
            self.assertEqual(certain(text), [value], text)

    def test_a_calculation_cannot_lose_a_minus_sign(self):
        document = "($ in millions)\nItem | 2026 | 2025\nNet income | (45.2) | 51.9"
        segment = {"type": "computed", "operation": "sum", "format": "usd", "sentence": "{value}", "label": "Total", "display": "inline", "result": 97.1e6,
                   "operands": [{"exact_text": "45.2", "value": 45.2e6}, {"exact_text": "51.9", "value": 51.9e6}]}
        args = (analyze._match_key(document), analyze._detect_scale(document), document_classes(document), measure.Source(document))
        self.assertIsNone(analyze._verify_segment(segment, *args)[0])

    def test_small_bare_numbers_in_a_sentence_are_not_dollars(self):
        text = "Total debt to EBITDA shall not exceed 3.00 to 1.00 under the 5-year loan. Fees are $2 million."
        self.assertEqual(shown(text, 3.0, "usd", "3.00 to 1.00"), "3")
        self.assertEqual(shown("Item | 2026\nRevenue passenger miles (millions) | 14,820\nPassenger revenue ($m) | 90", 14.82e9, "usd", "14,820"), "14,820,000,000")

    def test_a_percent_heading_over_a_whole_table(self):
        document = "Fund (USD)\nPerformance (%) | 1 year | 3 years\nFund (net) | 16.7 | 11.3"
        self.assertEqual(shown(document, 16.7, "usd", "16.7"), "16.7%")

    def test_a_note_column_does_not_spoil_its_table(self):
        document = "(\u00a3 million)\nItem | Note | 2025 | 2024\nRevenue | 4 | 1,842.0 | 1,700.5\nOperating profit | 5 | 212.4 | 198.1"
        self.assertEqual(shown(document, 1842e6, "usd", "Revenue | 4 | 1,842.0"), "\u00a31.842B")
        self.assertIsNone(verify(document, "4", 4e6)[0])

    def test_ratios_and_returns_are_neither_percent_nor_dollars(self):
        self.assertEqual(shown("Item | 2026\nCurrent ratio | 1.8", 1.8, "percent", "1.8"), "1.8")
        self.assertEqual(shown("Fund ($) | 2026\nAnnual returns | 1.8", 1.8, "usd", "1.8"), "1.8")

    def test_client_numbers_that_need_more_than_their_digits(self):
        for text, value in (("Net income: ($2.1 million)", -2.1e6), ("Margin was (3.2%)", -3.2), ("Growth was minus 3.2%", -3.2), ("Loss of $(40,000)", -40_000),
                            ("Capex is $3-4 million", None), ("between 5 and 7 million units", None), ("1.250.000 euros", None), ("12,5 million", None), ("a small fee ($5 million)", 5e6)):
            self.assertEqual(find_numbers(text)[0].value, value, text)
        self.assertEqual(find_numbers("Loss of $(40,000)")[0].kind, "usd")
        from analystos.packs.consulting import _scaled_elsewhere
        self.assertTrue(_scaled_elsewhere(find_numbers("Revenue 412")[0], "All figures in $ millions. Revenue 412"))
        self.assertFalse(_scaled_elsewhere(find_numbers("340 staff")[0], "Revenue was $4 million. We have 340 staff"))

    def test_a_small_result_is_not_printed_as_zero(self):
        self.assertEqual(display_value({"type": "computed", "format": "percent", "shown_as": "percent", "value": 0.0333}), "0.033%")

    def test_a_figure_printed_hundreds_of_times_is_read_quickly(self):
        import time
        start = time.monotonic()
        verify("Region had 1,204 " * 2000, "1,204", 1204, "number")
        self.assertLess(time.monotonic() - start, 3)

    def test_dollars_in_words_are_dollars_in_a_deck(self):
        for text in ("USD 40 million", "40 million dollars", "40 million US dollars", "40 million USD", "US$40 million"):
            self.assertEqual((find_numbers(text)[0].kind, find_numbers(text)[0].value), ("usd", 4e7), text)
        for text in ("40 million Canadian dollars", "40 million users"):
            self.assertNotEqual(find_numbers(text)[0].kind, "usd", text)
        self.assertFalse(quote_number_is_whole("sales were 40 million", "sales were 40 million dollars"))

    def test_a_deck_figure_keeps_its_decimals_and_whole_unit(self):
        from analystos.l4 import deck
        for quote, value, unit, text in (("debt is 2.125x profit", 2.125, "ratio", "2.125x"), ("debt is 12.5x profit", 12.5, "ratio", "12.50x"),
                                         ("fees are 85 cents each", 85, "other", "85 cents"), ("speed is 120.5 km/h there", 120.5, "other", "120.5 km/h"),
                                         ("rent is 9 times a year", 9, "other", "9")):
            shown = deck.standing_value({"basis": "client", "quote": quote, "value": value, "unit": unit})
            self.assertEqual(shown, text)

    def test_a_deck_quote_keeps_its_unit(self):
        self.assertFalse(quote_number_is_whole("the spread is 25", "the spread is 25 bps"))
        self.assertIsNone(find_numbers("a load of 5T")[0].value)
        from analystos.packs.consulting import _units_clash
        self.assertTrue(_units_clash("sum", ["g", "seconds"]))
        self.assertTrue(_units_clash("product", ["", "bps"]))
        self.assertFalse(_units_clash("sum", ["g", "grams", ""]))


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
        for value, spec, text in ((5.125, "percent", "5.125%"), (2.55, "number", "2.55"), (12.345678901, "percent", "12.3456789%"), (1.5e12, "usd", "$1.5T")):
            self.assertEqual(format_shown(value, spec), text)


if __name__ == "__main__":
    unittest.main()
