"""Slice 163 - a number the document gives to "one" of several names is marked, not refused and not passed as plain fact."""

import contextlib
import io
import random
import time
import unittest

import pdfplumber

from analystos.l2.analyze import analyze_document
from analystos.l2.narrate import _build_manifest, _validate_paragraph
from analystos.l2.owners import Facts
from analystos.l4.basis import basis_labels, unclear_note
from analystos.l4.rich_export import render_rich_report
from analystos.l4.rich_pdf import render_rich_pdf
from analystos.l4.seal import build_bundle
from analystos.l4.seal_verify import verify_bundle
from analystos.packs.replay import ReplayClient
from tests.test_whose_number import LABELS, difference, quote

PAIR = "We tested Moss and Fern. One lasted 8 hours and the other lasted 6."


def analysed(document, *segments, stats=None):
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            return analyze_document(document, "t", client=ReplayClient([{"segments": list(segments)}] * 2), stats=stats)
        except ValueError:
            return []


def result(document, segment):
    found = analysed(document, segment)
    return "refused" if not found else found[0].get("attribution") or "accepted"


class UnclearTest(unittest.TestCase):
    def check(self, document, *claims):
        for cite, value, sentence, want in claims:
            with self.subTest(document=document[:60], sentence=sentence, value=value):
                self.assertEqual(result(document, quote(cite, value, sentence)), want)

    def test_everywears_three_cases(self):
        for document, want in (("Fern lasts 8 hours and Moss lasts 6.", "refused"), ("Moss lasts 8 hours and Fern lasts 6.", "accepted"), (PAIR, "unresolved")):
            self.check(document, ("8 hours", 8, "Moss lasts {value} hours.", want))

    def test_who_it_could_be_is_kept(self):
        fact = analysed(PAIR, quote("One lasted 8 hours", 8, "Moss lasts {value} hours."))[0]
        self.assertEqual(fact["attribution_names"], ["Fern", "Moss"])

    def test_a_claim_that_names_nobody_or_everybody_is_plain(self):
        self.check(PAIR, ("One lasted 8 hours", 8, "One of the two lasted {value} hours.", "accepted"), ("One lasted 8 hours", 8, "Moss and Fern lasted up to {value} hours.", "accepted"),
                   ("the other lasted 6", 6, "Fern lasts {value} hours.", "unresolved"))

    def test_other_ways_to_say_it(self):
        m = "Moss lasts {value} hours."
        for document, cite, value in (
                ("Moss and Fern were tested. Battery life was 8 hours for one and 6 hours for the other.", "8 hours for one", 8),
                ("Moss was tested against Fern. One lasted 8 hours and the other lasted 6.", "8 hours", 8),
                ("We tested two phones: Moss and Fern.\n\nOne lasted 8 hours. The other lasted 6 hours.", "lasted 6 hours", 6),
                ("We tested Moss, Fern and Reed. One lasted 8 hours, another lasted 7 and the third failed.", "another lasted 7", 7),
                ("We tested Moss and Fern: one of them lasted 8 hours; the other, 6.", "the other, 6", 6),
                ("We tested Moss and Fern. Each ran until flat. One model lasted 8 hours.", "8 hours", 8)):
            self.check(document, (cite, value, m, "unresolved"))
        self.check("We compared Label A and Label B. One weighs 200 g and the other weighs 180 g.", ("180 g", 180, "Label B weighs {value} g.", "unresolved"))

    def test_what_a_blind_test_found_missed(self):
        for document, cite, value, sentence in (
                ("The trial compared Veltrin with Ormadine in adults. One drug cut attacks by 4.6 days; the other cut them by 2.1 days.", "attacks by 4.6 days", 4.6, "Veltrin cut attacks by {value} days."),
                ("Osmond Haulage and Brackley Freight are our two carriers. Late deliveries were counted at 212 for one carrier and 88 for the other.", "88 for the other", 88, "Osmond Haulage made {value} late deliveries."),
                ("Turbines at Skerry Point and Dunmore Ridge were inspected. At one site, 6 blades showed cracking. At the other, only 2 did.", "6 blades", 6, "Skerry Point had {value} cracked blades."),
                ("We own Kestrel Court and Pitt Lofts. Both are let. Surveyors found 7 cracked beams in one of them.", "7 cracked beams", 7, "Pitt Lofts had {value} cracked beams."),
                ("I bought the Tarn kettle and the Bexley kettle. The Tarn kettle holds 1.7 litres, the Bexley kettle 1.5 litres. The lid of one reached 71 degrees, that of the other stayed at 38 degrees.", "stayed at 38 degrees", 38, "The Tarn kettle's lid stayed at {value} degrees."),
                ("I bought the Tarn kettle and the Bexley kettle. One boiled in 190 seconds. The other one needed 245 seconds.", "needed 245 seconds", 245, "The Tarn kettle needed {value} seconds."),
                ("We hired Martin Osei and Nadia Quill. It was 3 weeks before one got a laptop, and 5 weeks before the other did.", "3 weeks", 3, "Nadia Quill waited {value} weeks."),
                ("Castell has three funds: Northgate, Larkspur and Hazel. Larkspur paid 5 percent, and Hazel paid 9 percent. One of the funds lost 37 clients.", "lost 37 clients", 37, "Northgate lost {value} clients."),
                ("Anders Holm and Tomas Reyes bowled. In the evening Holm batted well. Coach Nair said that one of the pair had trained on only 3 days.", "3 days", 3, "Holm trained on {value} days.")):
            self.check(document, (cite, value, sentence, "unresolved"))

    def test_one_of_something_else(self):
        for document, cite, value, sentence in (
                ("Moss and Fern were scored by two judges. One gave 8 points.", "8 points", 8, "Moss got {value} points."),
                ("We tested Moss and Fern. Moss has two motors. One draws 8 watts.", "8 watts", 8, "Moss draws {value} watts."),
                ("We tested Moss and Fern. Moss lasted 8 hours. The other lasted 6 hours.", "6 hours", 6, "Fern lasted {value} hours."),
                ("We tested Moss and Fern. Moss lasted, as one would expect, 8 hours.", "8 hours", 8, "Moss lasted {value} hours."),
                ("We tested Moss and Fern. One lasted 8 hours. That was Moss.", "8 hours", 8, "Moss lasted {value} hours."),
                ("Moss and Fern are lamps. One customer bought 8 units and the other bought 6.", "8 units", 8, "Moss sold {value} units."),
                ("We tested Moss and Fern. One day Moss ran for 8 hours.", "8 hours", 8, "Moss ran for {value} hours.")):
            self.check(document, (cite, value, sentence, "accepted"))

    def test_what_a_second_blind_test_found(self):
        for document, cite, value, sentence, want in (
                ("We tested two batteries, the Batterex and the Helio Nine. One stores 13 kilowatt hours. To be exact, the Batterex stores 10 kilowatt hours and the Helio Nine stores 13.", "One stores 13 kilowatt hours", 13, "The Helio Nine stores {value} kilowatt hours.", "accepted"),
                ("Mr Dray and Ms Pell sell insurance. Dray sold 52 policies in one month and 31 in another. Pell was on leave.", "31 in another", 31, "Dray sold {value} policies in another month.", "accepted"),
                ("Two trains, the Heron and the Swift, run to the coast. One train leaves every 20 minutes. That train, the Swift, is always full.", "every 20 minutes", 20, "The Swift leaves every {value} minutes.", "accepted"),
                ("We took two headlamps, the Corvane and the Tiltlight. On high beam one ran for 9 hours and the other gave out after 5.", "ran for 9 hours", 9, "The Corvane ran for {value} hours.", "unresolved"),
                ("We run Skerry and Dunmore. Last year one produced 88 gigawatt hours, the other 54.", "produced 88", 88, "Skerry produced {value} gigawatt hours.", "unresolved"),
                ("Two ferries cross to Inishbeg in summer, the Maeve and the Saint Colm. The office says that one of the boats carries 180 passengers.", "180 passengers", 180, "The Maeve carries {value} passengers.", "unresolved")):
            self.check(document, (cite, value, sentence, want))

    def test_a_name_after_a_sentence_that_ends_in_a_number(self):
        document = "Hollis and Pike started at guard. Hollis had 15. Pike passed well and had 11 assists. Hollis played 36 minutes and Pike played 29."
        self.check(document, ("Pike played 29", 29, "Hollis played {value} minutes.", "refused"), ("Pike played 29", 29, "Pike played {value} minutes.", "accepted"))  # "15. Pike" is not "15 Pike"

    def test_the_other_of_two_is_not_the_one_just_named(self):
        document = "Two growers supply us: Bracken Farm and Whitlow Orchards. Bracken Farm picked 84 tonnes and Whitlow Orchards picked 57 tonnes. Bracken Farm pays 14 pounds an hour, the other grower 11 pounds."
        self.check(document, ("11 pounds", 11, "Whitlow Orchards pays {value} pounds an hour.", "accepted"), ("11 pounds", 11, "Bracken Farm pays {value} pounds an hour.", "refused"),
                   ("14 pounds", 14, "Bracken Farm pays {value} pounds an hour.", "accepted"))

    def test_left_alone_when_the_document_says_or_it_is_about_something_else(self):
        m = "Moss lasts {value} hours."
        for document, cite, value, sentence in (
                ("We tested Moss and Fern. One lasted 8 hours and the other, Fern, lasted 6.", "8 hours", 8, m),
                (PAIR + " In short, Moss lasted 8 hours.", "8 hours", 8, m),
                ("We tested Moss. One lasted 8 hours and the other lasted 6.", "8 hours", 8, m),
                ("We tested Moss and Fern. One customer bought 8 units.", "8 units", 8, "Moss sold {value} units."),
                ("We tested Moss and Fern. One lasted 8 hours, and the test cost $500.", "$500", 500, "The Moss test cost {value}."),
                (LABELS, "8 hours", 8, "Label A lasts {value}.")):
            self.check(document, (cite, value, sentence, "accepted"))

    def test_a_calculation_with_an_unclear_input(self):
        document = PAIR.replace("6.", "6 hours.")
        inputs = ("One lasted 8 hours", 8), ("the other lasted 6 hours", 6), 2
        for sentence, want in (("Moss lasted {value} hours longer than Fern.", "unresolved"), ("Moss and Fern were {value} hours apart.", "accepted"), ("The gap was {value} hours.", "accepted")):
            with self.subTest(sentence=sentence):
                self.assertEqual(result(document, difference(*inputs, sentence)), want)

    def test_counted_apart(self):
        stats = {}
        analysed(PAIR, quote("One lasted 8 hours", 8, "Moss lasts {value} hours."), quote("the other lasted 6", 6, "The shorter was {value} hours."), stats=stats)
        self.assertEqual(stats, {"proposed": 2, "verified": 2, "dropped": 0, "unresolved": 1})

    def test_a_written_sentence_may_not_settle_it(self):
        plain = Facts(analysed(PAIR, quote("One lasted 8 hours", 8, "One of the two lasted {value} hours.")), PAIR)
        self.assertIsNone(_validate_paragraph("One of the two lasted {{0}}.", plain))
        self.assertIn("does not say", _validate_paragraph("Moss lasted {{0}}.", plain))
        marked = Facts(analysed(PAIR, quote("One lasted 8 hours", 8, "Moss lasts {value} hours.")), PAIR)
        self.assertIsNone(_validate_paragraph("Moss lasted {{0}}.", marked))  # shown with its tag
        self.assertIn("does not say whether this is Fern or Moss", _build_manifest(marked))

    def test_long_and_odd_text_is_quick(self):
        rng = random.Random(163)
        words = ["one", "the other", "Moss", "Fern", "and", ",", ".", "lasted", "8", "6 hours", "for", "of them", "\n", "One"]
        start = time.time()
        for _ in range(60):
            Facts([], " ".join(rng.choice(words) for _ in range(400)))
        Facts([], "We tested Moss and Fern. " + "one of them " * 5000)
        Facts([], "one, the other " * 5000)
        self.assertLess(time.time() - start, 20)


class ShownTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = PAIR + " The trial cost $500."
        cls.facts = Facts(analysed(cls.document, quote("One lasted 8 hours", 8, "Moss lasts {value} hours.", "Moss battery life"), quote("$500", 500, "It cost {value}.", "Trial cost")), cls.document)
        cls.report = {"title": "T", "kpis": [{"label": "Moss battery life", "value_fact": 0, "delta_fact": -1}], "executive_summary": [{"text": "Moss lasted {{0}} and the trial cost {{1}}."}],
                      "executive_insight": "", "sections": [{"heading": "Battery", "paragraphs": [{"text": "Moss lasted {{0}}."}]}]}
        cls.html = render_rich_report(cls.report, cls.facts, "c0" * 32, "actual")

    def test_tag_and_note_in_the_page(self):
        self.assertIn('<span class="horizon-tag">unclear which</span>', self.html)
        self.assertIn('<div class="basis">unclear which</div>', self.html)
        self.assertIn("The source does not say here whether this is Fern or Moss.", self.html)
        self.assertEqual(basis_labels(self.facts[1]), [])
        self.assertEqual(unclear_note(self.facts[1]), "")

    def test_tag_and_note_in_the_pdf(self):
        with pdfplumber.open(io.BytesIO(render_rich_pdf(self.report, self.facts, "c0" * 32, "actual"))) as pdf:
            text = " ".join(" ".join(p.extract_text() or "" for p in pdf.pages).split())
        self.assertIn("UNCLEAR WHICH", text)
        self.assertIn("whether this is Fern or Moss", text)

    def test_the_sealed_record_says_so_and_verifies(self):
        trace = {"tier": "written", "source_hash": "c0" * 32, "segments": self.facts, "report": self.report, "document_text": self.document, "analysis": {}}
        bundle = build_bundle(trace)
        record = bundle["facts"][0]["record"]
        self.assertEqual((record["attribution"], record["attribution_names"]), ("unresolved", ["Fern", "Moss"]))
        self.assertTrue(verify_bundle(bundle, source_text=self.document)["content_checked"])


if __name__ == "__main__":
    unittest.main()
