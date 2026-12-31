"""Slice 161 - a number is credited to the product, and the field, the document gives it for."""

import contextlib
import io
import random
import time
import unittest

from analystos.l2.analyze import analyze_document
from analystos.l2.narrate import _resolve_kpis, _validate_chart, _validate_paragraph
from analystos.l2.owners import Facts, Owners, _folded
from analystos.l4.seal_verify import match_key
from analystos.packs.replay import ReplayClient

LABELS = "Label A\nWeight: 200 g\nBattery life: 8 hours\nLabel B\nWeight: 180 g"
COLUMNS = "Table 1:\nSpec | Label A | Label B\nWeight | 200 g | 180 g\nBattery life | 8 hours | not stated"
ROWS = "Product | Weight | Battery life\nLabel A | 200 g | 8 hours\nLabel B | 180 g | not stated"


def quote(cite, value, sentence, label=""):
    return dict(type="quote", label=label, sentence=sentence, format="number", exact_text=cite, has_value=True, value=value)


def difference(a, b, result, sentence, label="", operation="difference"):
    return dict(type="computed", label=label, sentence=sentence, format="number", operation=operation, result=result,
                operands=[dict(exact_text=c, value=v) for c, v in (a, b)])


def accepted(document, segment):
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            return bool(analyze_document(document, "t", client=ReplayClient([{"segments": [segment]}] * 2)))
        except ValueError:
            return False


class QuoteTest(unittest.TestCase):
    def check(self, document, cite, value, right, wrong):
        for sentences, verdict in ((right, True), (wrong, False)):
            for s in sentences:
                with self.subTest(document=document[:40], cite=cite, sentence=s):
                    self.assertEqual(accepted(document, quote(cite, value, s)), verdict)

    def test_two_labels_in_one_document(self):
        self.check(LABELS, "Battery life: 8 hours", 8,
                   ["Label A's battery life is {value}.", "Label A lasts {value}, and Label B does not say.", "Battery life is {value}.",
                    "Unlike Label B, Label A lasts {value}.", "At {value}, Label A lasts longest.", "A lasts {value}."],
                   ["Label B's battery life is {value}.", "Label B lasts {value}, the same as Label A.", "B lasts {value}.", "B's battery life is {value}.",
                    "Unlike Label A, Label B lasts {value}.", "The label B battery lasts {value}.", "The battery life of Label B is {value}.",
                    "At {value}, Label B lasts longest.", "Compared with Label A, Label B lasts {value}."])
        self.check(LABELS, "Weight: 200 g", 200, ["Label A weighs {value}, more than Label B."], ["Label B weighs {value}.", "Label B weighs {value}, more than Label A."])
        self.check(LABELS, "8", 8, ["Label A lasts {value}."], ["Label B lasts {value}."])

    def test_the_label_is_judged_too(self):
        for label, verdict in [("Label A battery life", True), ("Label B battery life", False), ("Battery life (Label B)", False), ("Battery life", True)]:
            with self.subTest(label=label):
                self.assertEqual(accepted(LABELS, quote("Battery life: 8 hours", 8, "It is {value}.", label)), verdict)

    def test_the_field_is_checked(self):
        self.check(LABELS, "Battery life: 8 hours", 8, ["Label A's running time is {value}.", "Label A's battery lasts {value}."],
                   ["Label A's weight is {value}.", "The weight is {value}."])
        self.assertFalse(accepted(LABELS, quote("Battery life: 8 hours", 8, "It is {value}.", "Label A weight")))

    def test_tables_either_way_round(self):
        for doc in (COLUMNS, ROWS):
            self.check(doc, "8 hours", 8, ["Label A lasts {value}."], ["Label B lasts {value}.", "Label A's weight is {value}."])
            self.check(doc, "180 g", 180, ["Label B weighs {value}."], ["Label A weighs {value}."])
        self.check(COLUMNS, "Weight | 200 g | 180 g", 180, ["Label B weighs {value}."], ["Label A weighs {value}."])
        self.check(COLUMNS, "Weight | 200 g | 180 g", 200, ["Label A weighs {value}."], ["Label B weighs {value}."])
        self.check(" | Heron | Kestrel\nWeight | 200 g | 180 g\nBattery | 8 hours | 10 hours", "8 hours", 8, ["The Heron lasts {value}."], ["The Kestrel lasts {value}.", "The Kestrel lasts {value}, less than the Heron."])
        self.check("Product | Attribute | Value\nHeron | Weight | 200 g\nHeron | Battery life | 8 hours\nKestrel | Weight | 180 g", "8 hours", 8,
                   ["The Heron lasts {value}."], ["The Kestrel lasts {value}.", "The Heron's weight is {value}."])
        self.check("Product | 2026 | 2025\nHeron | 500 | 400\nKestrel | 300 | 200", "500", 500, ["Heron sold {value}."], ["Kestrel sold {value}.", "Kestrel sold {value}, more than Heron."])

    def test_short_row_names(self):
        doc = "F9 - calculated\nHours: 7\nF6 - calculated\nHours: 5\nF7 - calculated\nHours: 6\nRef | Hours\nF6 | 540\nF7 | 620"
        self.check(doc, "540", 540, ["The first one took {value}."], [])
        o = Owners(doc)
        self.assertIsNone(o.quote_problem("F6", "F6 was {value}.", "540", 540))
        self.assertIsNotNone(o.quote_problem("F7", "F7 was {value}.", "540", 540))

    def test_other_layouts(self):
        for doc in ("Label A: weight 200 g, battery life 8 hours\nLabel B: weight 180 g",
                    "Label A Weight: 200 g Battery life: 8 hours Label B Weight: 180 g",
                    "Label A weighs 200 g and lasts 8 hours. Label B weighs 180 g.",
                    "Label A lasts 8 hours, while Label B gives no battery life.",
                    "LABEL A\nWeight 200 g\nBattery life 8 hours\n\nLABEL B\nWeight 180 g",
                    "Label A\n- Weight: 200 g\n- Battery life: 8 hours\nLabel B\n- Weight: 180 g",
                    "Label A\nWeight:\n200 g\nBattery life:\n8 hours\nLabel B\nWeight:\n180 g",
                    "Label A\nSize\nWeight: 200 g\nBattery\nBattery life: 8 hours\nLabel B\nSize\nWeight: 180 g\nBattery\nNot stated"):
            self.check(doc, "8 hours", 8, ["Label A lasts {value}."], ["Label B lasts {value}."])

    def test_names_with_nothing_in_common(self):
        for doc in ("Heron X2\nWeight: 200 g\nBattery life: 8 hours\nKestrel\nWeight: 180 g", "The Heron X2 weighs 200 g. The Heron X2 lasts 8 hours. The Kestrel weighs 180 g."):
            self.check(doc, "8 hours", 8, ["The Heron X2 lasts {value}.", "Heron lasts {value}."], ["The Kestrel lasts {value}.", "The Kestrel lasts {value}, like the Heron."])

    def test_one_line_each(self):
        doc = "Heron: weight 200 g, battery life 8 hours\nKestrel: weight 180 g, battery life 10 hours"
        self.check(doc, "8 hours", 8, ["The Heron lasts {value}."], ["The Kestrel lasts {value}."])
        doc = "Weight: small 200 g, large 300 g\nPrice: small 5 USD, large 9 USD"
        self.check(doc, "300 g", 300, ["The large one weighs {value}.", "The large one's weight is {value}.", "The large size comes to {value}."], [])

    def test_part_numbers_that_start_alike(self):
        doc = "Pump P-101\nWeight: 200 kg\nPump P-103\nWeight: 300 kg"
        for name, wrong in (("Pump P-101", False), ("Pump P-103", True)):  # asked directly: a sentence with "103" in it is replaced before this check
            for sentence in (f"The {name} weighs {{value}}.", f"{name}'s weight is {{value}}."):
                self.assertEqual(bool(Owners(doc).quote_problem("", sentence, "200 kg", 200)), wrong, sentence)
            segment = quote("200 kg", 200, f"The {name} weighs {{value}}.")
            found = analyze_document(doc, "t", client=ReplayClient([{"segments": [segment]}] * 2))
            self.assertNotIn(name, found[0]["sentence"])

    def test_a_figure_printed_for_both_is_right_for_both(self):
        doc = "Label A\nWeight: 200 g\nBattery life: 8 hours\nLabel B\nWeight: 200 g"
        self.check(doc, "Weight: 200 g", 200, ["Label A weighs {value}.", "Label B weighs {value}.", "Label A and Label B weigh {value}."], [])
        self.check("Label A and Label B each weigh 200 g. Label A lasts 8 hours.", "200 g", 200, ["Label A weighs {value}.", "Label B weighs {value}."], [])

    def test_no_opinion_when_the_document_gives_none(self):
        for doc, cite, value, sentence in [
            ("Revenue was $5 million in 2026. Label B is new.", "$5 million", 5e6, "Label B made {value}."),
            (LABELS + "\nNotes\nTested over 30 days.", "30 days", 30, "Label A was tested for {value}."),
            (LABELS + "\nBoth labels were tested over 30 days.", "30 days", 30, "Label A was tested for {value}."),
        ]:
            with self.subTest(cite=cite):
                self.assertTrue(accepted(doc, quote(cite, value, sentence)))

    def test_a_sentence_that_names_nobody_is_not_support(self):
        for extra in ("Summary\nThe longest battery life is 8 hours.", "Notes\nBattery life: 8 hours", "Summary\nMeasure | Value\nBest battery life | 8 hours"):
            self.check(f"{LABELS}\n{extra}", "8 hours", 8, ["Label A lasts {value}.", "The longest battery life is {value}."], ["Label B lasts {value}."])
        self.check(LABELS + "\nUpdate\nNew tests give Label B a life of 8 hours.", "8 hours", 8, ["Label A lasts {value}.", "Label B lasts {value}."], [])

    def test_ordinary_financial_claims_are_kept(self):
        doc = ("Acme Corp\nThird quarter results\n | 2026 | 2025\nTotal revenue | 1,842 | 1,715\nCost of revenue | 700 | 650\nNet income | 210 | 180\n"
               "Income from operations | 300 | 260\nSegment | Revenue | Operating income\nNorth America | 900 | 200\nEurope | 942 | 100")
        for cite, value, sentence, label in [
            ("1,842", 1842, "Revenue was {value}, supporting net income.", "Revenue"), ("210", 210, "Profit reached {value}.", "Bottom line"),
            ("300", 300, "Operating income was {value}.", "Operating income"), ("700", 700, "Cost of revenue was {value}.", "Cost of revenue"),
            ("942", 942, "Europe brought in {value} of revenue, ahead of North America.", "Europe revenue"), ("210", 210, "With revenue up, profit reached {value}.", "Net profit on revenue"),
        ]:
            with self.subTest(sentence=sentence):
                self.assertTrue(accepted(doc, quote(cite, value, sentence, label)))
        for cite, value, sentence in [("942", 942, "North America brought in {value}."), ("210", 210, "Cost of revenue was {value}."), ("200", 200, "Europe's operating income was {value}.")]:
            with self.subTest(sentence=sentence):
                self.assertFalse(accepted(doc, quote(cite, value, sentence)))


class CalculationTest(unittest.TestCase):
    A, B = ("Weight: 200 g", 200), ("Weight: 180 g", 180)

    def test_a_comparison_names_only_what_it_compares(self):
        doc = LABELS + "\nLabel C\nWeight: 150 g"
        for sentence, verdict in [("Label B is {value} lighter than Label A.", True), ("Label A is {value} grams heavier than Label B.", True), ("B is {value} lighter.", True),
                                  ("The gap is {value}.", True), ("Label C is {value} lighter than Label A.", False), ("Label C is {value} lighter.", False),
                                  ("Label A is {value} lighter than Label B.", False), ("Label B is {value} grams heavier than Label A.", False), ("Compared with Label A, Label B is {value} lighter.", True)]:
            with self.subTest(sentence=sentence):
                self.assertEqual(accepted(doc, difference(self.A, self.B, 20, sentence)), verdict)

    def test_a_total_covers_only_what_it_names(self):
        for sentence, verdict in [("Label A and Label B weigh {value} together.", True), ("Together they weigh {value}.", True), ("Label B weighs {value} in total.", False)]:
            with self.subTest(sentence=sentence):
                self.assertEqual(accepted(LABELS, difference(self.A, self.B, 380, sentence, operation="sum")), verdict)


class ReportTest(unittest.TestCase):
    def setUp(self):
        with contextlib.redirect_stderr(io.StringIO()):
            found = analyze_document(LABELS, "t", client=ReplayClient([{"segments": [
                quote("Weight: 200 g", 200, "Label A weighs {value}.", "Label A weight"), quote("Weight: 180 g", 180, "Label B weighs {value}.", "Label B weight"),
                difference(CalculationTest.A, CalculationTest.B, 20, "The gap is {value}.", "Weight gap"), quote("Battery life: 8 hours", 8, "Label A lasts {value}.", "Label A battery life")]}]))
        self.facts = Facts(found, LABELS)

    def test_sentences(self):
        for text in ["Label B weighs {{1}}, {{2}} less than Label A's {{0}}, so it has the advantage on weight.", "Label A lists {{3}}, and the document gives no battery life for Label B.",
                     "The document settles the weight question in Label B's favor, with {{1}} against {{0}}.", "Label A and Label B weigh {{0}} and {{1}} respectively.",
                     "Label A weighs {{0}} and Label B weighs {{1}}. The gap is {{2}}, with Label B the lighter item.", "Label A's {{3}} of battery life has nothing from Label B to set against it.",
                     "One label weighs {{0}} and the other {{1}}.", "Label B's {{1}} is set against Label A's {{0}}."]:
            with self.subTest(text=text):
                self.assertIsNone(_validate_paragraph(text, self.facts))
        for text in ["Label B lasts {{3}}.", "Label B weighs {{1}} and lasts {{3}}.", "Label A weighs {{0}}. Label B's battery life is {{3}}.", "Of all the labels, B lasts {{3}}.",
                     "Label A weighs {{1}}.", "Label B weighs {{1}}, less than Label A, and runs for {{3}}."]:
            with self.subTest(text=text):
                self.assertIn("the document gives it for", _validate_paragraph(text, self.facts) or "")

    def test_labels_are_put_right(self):
        kpis = _resolve_kpis([{"label": "Label B battery life", "value_fact": 3, "delta_fact": -1}, {"label": "Label B weight", "value_fact": 1, "delta_fact": -1}], self.facts)
        self.assertEqual([k["label"] for k in kpis], ["Label A battery life", "Label B weight"])
        chart = _validate_chart({"type": "bar", "format": "number", "series": [{"label": "Label B", "fact_index": 0}, {"label": "Label A", "fact_index": 1}]}, self.facts)
        self.assertEqual([p["label"] for p in chart["series"]], ["Label A weight", "Label B weight"])


class ReviewCasesTest(unittest.TestCase):
    """Every case the first independent review ran: true sentences the rule refused, and false ones it kept."""

    def judge(self, document, cases):
        for cite, value, right, wrong in cases:
            for sentences, verdict in ((right, True), (wrong, False)):
                for s in sentences:
                    with self.subTest(cite=cite, sentence=s):
                        self.assertEqual(accepted(document, quote(cite, value, s)), verdict)

    def test_comparisons_in_ordinary_words(self):
        self.judge("Product A sold 500 units. Product B sold 300 units.\nProduct A costs $10. Product B costs $12.", [
            ("500 units", 500, ["Product A outsold Product B, with {value}.", "Product A outsold Product B with {value}.", "Product A sold more than Product B: {value}.", "It beat Product B with {value}.",
                                "Product A, the rival of Product B, sold {value}.", "Product A sold {value}, and Product B sold less."],
             ["Product B sold {value}.", "Product B, the cheaper one, sold {value}.", "Product B sold {value}, more than Product A."]),
            ("300 units", 300, ["Product B trailed Product A at {value}.", "Product B sold fewer than Product A, at {value}."], ["Product A sold {value}."]),
            ("$10", 10, ["Product A is cheaper than Product B at {value}.", "Product A undercuts Product B at {value}."], ["Product B costs {value}."])])

    def test_number_before_the_name(self):
        self.judge("In 2025 we sold 900 units of Product A and 600 units of Product B.", [
            ("600 units", 600, ["Product B sold {value}.", "We sold {value} of Product B."], ["Product A sold {value}.", "We sold {value} of Product A."]), ("900 units", 900, ["Product A sold {value}."], ["Product B sold {value}."])])
        self.judge("Cloud\nRevenue: $500 million\nDevices\nRevenue: $300 million\n\nIn short, we made $510 million in Cloud and $310 million in Devices.", [
            ("$310 million", 310e6, ["Devices made {value}."], ["Cloud made {value}."])])

    def test_text_after_the_last_block_is_nobodys(self):
        doc = "Cloud\nRevenue: $500 million\nDevices\nRevenue: $300 million\n{}Total revenue was $800 million.\nCash at the end of the quarter was $450 million."
        for gap in ("\n", ""):
            self.judge(doc.format(gap), [("$800 million", 800e6, ["Growth in Cloud took total revenue to {value}.", "Revenue was {value}."], []),
                                         ("$450 million", 450e6, ["The company has {value} to invest in Cloud."], []), ("$300 million", 300e6, ["Devices made {value}."], ["Cloud made {value}."])])
        self.judge("Cloud\nRevenue: $500 million\nDevices\nRevenue: $300 million\nTotal: $800 million", [("$800 million", 800e6, ["Cloud growth took revenue to {value}."], [])])

    def test_total_rows(self):
        self.judge("Region | Q3 sales\nAmericas | 169.7\nEurope | 111.0\nTotal | 280.7", [
            ("280.7", 280.7, ["The Americas and Europe together made {value}.", "Sales reached {value}, led by the Americas.", "The Americas helped take sales to {value}.", "Total sales were {value}."], ["Europe sold {value}."]),
            ("169.7", 169.7, ["The Americas outsold Europe with {value}."], ["Europe sold {value}."])])
        self.assertFalse(accepted("Region | Q3 sales\nAmericas | 169.7\nEurope | 111.0\nTotal | 280.7", quote("280.7", 280.7, "It was {value}.", "Europe sales")))

    def test_profit_beside_revenue(self):
        self.judge("Metric | 2025 | 2024\nRevenue | 1,842 | 1,715\nNet income | 480 | 436", [
            ("480", 480, ["Revenue grew and earnings reached {value}.", "Revenue rose and profit hit {value}.", "Revenue generated {value} of profit."], ["Revenue was {value}.", "Revenue in 2025 was {value}."])])

    def test_a_parent_and_its_parts(self):
        self.judge("Company | Loans\nAcme Holdings | 100\nAcme Bank | 300\nAcme Insurance | 50", [
            ("300", 300, ["The bank, owned by Acme Holdings, has {value}.", "Acme Holdings' banking arm holds {value}.", "Acme Bank has {value}."], ["Acme Insurance has {value}."])])

    def test_calculations_that_mention_a_third(self):
        doc = "Segment | Revenue | Last year\nHardware | 500 | 400\nSoftware | 300 | 250\nServices | 90 | 80"
        for op, a, b, result, sentence, verdict in [
            ("sum", ("500", 500), ("300", 300), 800, "Excluding Services, revenue was {value}.", True), ("sum", ("500", 500), ("300", 300), 800, "Hardware plus Software revenue was {value}.", True),
            ("sum", ("500", 500), ("300", 300), 800, "Services revenue was {value}.", False), ("difference", ("500", 500), ("400", 400), 100, "Hardware added {value}, more than Services.", True),
            ("difference", ("500", 500), ("400", 400), 100, "Services added {value}.", False), ("difference", ("500", 500), ("300", 300), 200, "Hardware made {value} more than Services.", False)]:
            with self.subTest(sentence=sentence):
                self.assertEqual(accepted(doc, difference(a, b, result, sentence, operation=op)), verdict)

    def test_written_sentences(self):
        doc = "Region | Q3 sales\nAmericas | 169.7\nEurope | 111.0\nTotal | 280.7"
        facts = Facts([dict(type="quote", label=n, sentence="{value}", citation=c, value=float(c)) for n, c in (("Americas", "169.7"), ("Europe", "111.0"), ("Total", "280.7"))], doc)
        for text in ["The Americas outsold Europe, {{0}} to {{1}}.", "Sales reached {{2}}, with the Americas contributing {{0}}.", "The Americas contributed {{0}} of total sales of {{2}}.",
                     "Of the {{2}} total, the Americas made {{0}} and Europe {{1}}.", "The Americas led with {{0}}, ahead of Europe at {{1}}."]:
            with self.subTest(text=text):
                self.assertIsNone(facts.owners.text_problem(text, facts))
        for text in ["Europe sold {{0}}.", "The Americas sold {{0}} and Europe sold {{2}}."]:
            with self.subTest(text=text):
                self.assertIsNotNone(facts.owners.text_problem(text, facts))


class SecondReviewCasesTest(unittest.TestCase):
    DOC = "Segment | Revenue\nCloud Services | 1,240\nDevices | 860\nAdvertising | 430"

    def facts(self, doc, *pairs):
        return Facts([dict(type="quote", label="", sentence="{value}", citation=c, value=v) for c, v in pairs], doc)

    def test_a_number_then_its_name(self):
        facts = self.facts(self.DOC, ("1,240", 1240), ("860", 860), ("430", 430))
        for text in ["Revenue was {{0}} in Cloud Services and {{1}} in Devices.", "Revenue ran from {{2}} at Advertising to {{0}} at Cloud Services.", "Revenue was {{0}} for the Cloud Services unit and {{1}} for the Devices unit.",
                     "Revenue is {{0}} on Cloud Services and {{1}} on Devices.", "The {{0}} earned by Cloud Services beat the {{1}} earned by Devices.", "Moving from Cloud Services to Devices would cut revenue from {{0}} to {{1}}.",
                     "Cloud Services ({{0}}) is ahead of Devices ({{1}}).", "Revenue was {{0}} (Cloud Services), {{1}} (Devices) and {{2}} (Advertising).", "Revenue was {{0}} at Cloud Services versus {{1}} at Devices."]:
            with self.subTest(text=text):
                self.assertIsNone(facts.owners.text_problem(text, facts))
        for text in ["Revenue was {{1}} in Cloud Services and {{0}} in Devices.", "Cloud Services ({{1}}) is ahead of Devices ({{0}}).", "Revenue was {{1}} (Cloud Services) and {{0}} (Devices)."]:
            with self.subTest(text=text):
                self.assertIsNotNone(facts.owners.text_problem(text, facts))

    def test_two_last_true_sentences(self):
        facts = self.facts("AeroBook 14\nBattery life: 17 hours\nAeroBook 16\nBattery life: 21 hours", ("17 hours", 17), ("21 hours", 21))
        for text, right in (("The AeroBook 14 trails the AeroBook 16 at {{0}}.", True), ("The AeroBook 14 lasts {{0}} instead of the {{1}} that AeroBook 16 offers.", True), ("The AeroBook 16 lasts {{0}}.", False)):
            with self.subTest(text=text):
                self.assertEqual(facts.owners.text_problem(text, facts) is None, right)

    def test_the_same_in_the_document(self):
        table = "Site | Staff\nAustin Plant | 11\nReno Plant | 12\n\n"
        for prose in ["There were 900 at Austin Plant and 600 at Reno Plant.", "Shipments ranged from 600 at Reno Plant to 900 at Austin Plant.", "Output grew 900 units at Austin Plant and 600 units at Reno Plant.",
                      "Austin Plant (900 units) is ahead of Reno Plant (600 units).", "Output was 900 (Austin Plant) and 600 (Reno Plant).", "Output was 900 at Austin Plant versus 600 at Reno Plant.",
                      "We moved 900 through Austin Plant and 600 through Reno Plant."]:
            for number, right, wrong in (("900", "Austin Plant", "Reno Plant"), ("600", "Reno Plant", "Austin Plant")):
                with self.subTest(prose=prose, number=number):
                    self.assertTrue(accepted(table + prose, quote(number, int(number), f"{right} had {{value}}.")))
                    self.assertFalse(accepted(table + prose, quote(number, int(number), f"{wrong} had {{value}}.")))

    def test_sums(self):
        for sentence, verdict in [("Outside Cloud Services, revenue was {value}.", True), ("Devices and Advertising together made {value}.", True), ("Cloud Services and Devices together made {value}.", False)]:
            with self.subTest(sentence=sentence):
                self.assertEqual(accepted(self.DOC, difference(("860", 860), ("430", 430), 1290, sentence, operation="sum")), verdict)
        doc = "Drone | Price\nFalcon | $2,199\nMerlin | $999\nOsprey | $3,500".replace("Drone", "Model")
        self.assertTrue(accepted(doc, difference(("$2,199", 2199), ("$999", 999), 3198, "A Falcon and a Merlin together cost {value}, less than one Osprey.", operation="sum")))

    def test_named_blocks_and_bare_lists(self):
        doc = "Product: Maple\nBattery life: 8 hours\n\nProduct: Cedar\nBattery life: 10 hours"
        self.assertTrue(accepted(doc, quote("8 hours", 8, "Maple lasts {value}.")))
        self.assertFalse(accepted(doc, quote("8 hours", 8, "Cedar lasts {value}.")))
        doc = "Net promoter score: 47\nChurn: 3%\nActive users: 900"
        self.assertTrue(accepted(doc, quote("Net promoter score: 47", 47, "Customer loyalty stood at {value}.")))
        self.assertFalse(accepted(doc, quote("Net promoter score: 47", 47, "Churn was {value}.")))


class ReadingTest(unittest.TestCase):
    def test_folding_matches_the_checkers_and_keeps_positions(self):
        rng = random.Random(161)
        for text in [LABELS, COLUMNS, "a 1,842,000 $5 | x\u2014y  \n z ", ""] + ["".join(rng.choices("a1,2 $|\n\u2013.9\u00a0B", k=60)) for _ in range(500)]:
            key, where = _folded(text)
            self.assertEqual(key, match_key(text))
            self.assertEqual(len(key), len(where))

    def test_large_and_hostile_documents_are_quick(self):
        for text in ["Label A | " * 20_000, ("Label A\nWeight: 200 g\n" * 5_000), "The A" * 40_000, "Weight" + " " * 60_000 + ":", "\n".join(f"Row {i} | {i} | {i}" for i in range(20_000)),
                     "\n".join(f"Name{i}\nWeight: {i} g" for i in range(5_000)), "a: " * 40_000, "Label A and " * 10_000 + "5 g", "Label A weighs 5 g and Label B weighs 6 g. " * 7_000, "Label A weighs 5 g and Label B weighs 6 g, " * 7_000, "5 g of Label A and Label B " * 10_000, "x " * 80_000 + "5 g"]:
            with self.subTest(text=text[:20]):
                start = time.monotonic()
                owners = Owners(text)
                owners.quote_problem("Label B weight", "Label B is {value}.", "5 g", 5)
                self.assertLess(time.monotonic() - start, 3)
        owners = Owners(LABELS)
        for text in ["Label B " * 75_000, "The Aa Bb " * 60_000, "Label A and " * 50_000]:
            with self.subTest(claim=text[:12]):
                start = time.monotonic()
                Owners(text)
                owners.quote_problem(text, text + "{value}", "8 hours", 8)
                owners.computed_problem(text, text + "{value}", ["200 g", "180 g"], [200, 180], "difference")
                owners.text_problem(text + "{{0}}", [dict(type="quote", citation="8 hours", value=8)])
                self.assertLess(time.monotonic() - start, 3)


if __name__ == "__main__":
    unittest.main()
