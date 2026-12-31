"""Slice 162 - names that appear only in ordinary sentences."""

import random
import time
import unittest

from analystos.l2.owners import Facts, Owners
from tests.test_whose_number import accepted, difference, quote

BIDS = ("Memo to the committee: competing offers for Pellworth Tools\n\n"
        "Granite Partners has offered $31.50 per share in cash, which values Pellworth at $1.26 billion. Ostrava Industrial has offered $33.00 "
        "per share, of which $20.00 is cash.\n\nGranite's offer carries a break fee of $40 million. The break fee proposed by Ostrava is $55 million. "
        "Granite expects to close in 90 days; Ostrava expects to need 210 days.\n\nPellworth had revenue of $880 million in the last twelve months.")
PORTS = ("Port of Velden handled 4.8 million TEU last year, up from 4.5 million TEU. Port of Aldersea handled 3.1 million TEU. Ships waited 14 hours "
         "for a berth at Velden, while at Aldersea the wait was 31 hours. Velden averages 33 moves per hour and Aldersea averages 24.\n\n"
         "The rail share is 41% at Velden and 18% at Aldersea.")
SITES = ("Northfield Health runs three hospitals. St. Brigid's treated 48,200 inpatients during the year and Lakeside General treated 31,700. "
         "Marrow Creek, the smallest site, treated 12,400.\n\nAverage length of stay was 4.6 days at St. Brigid's, 5.3 days at Lakeside General and "
         "3.9 days at Marrow Creek. Bed occupancy at Lakeside General reached 93%, against 86% at St. Brigid's. The group spent $38 million on agency staff.")
RETENTION = "Enterprise ARR was $25.1 million and mid-market ARR was $12.3 million. Net revenue retention was 114% in Enterprise and 97% in mid-market."


class SentenceTest(unittest.TestCase):
    def judge(self, document, *claims):
        for cite, value, sentence, verdict in claims:
            with self.subTest(document=document[:30], cite=cite, sentence=sentence):
                self.assertEqual(accepted(document, quote(cite, value, sentence)), verdict)

    def test_the_same_verb(self):
        self.judge(BIDS, ("$31.50 per share", 31.5, "Granite offered {value} a share.", True), ("$31.50 per share", 31.5, "Ostrava offered {value} a share.", False),
                   ("$33.00 per share", 33, "Granite Partners has offered {value}.", False), ("$33.00 per share", 33, "Ostrava Industrial bid {value}.", True),
                   ("$55 million", 55e6, "Granite's break fee is {value}.", False), ("$55 million", 55e6, "Ostrava proposed a break fee of {value}.", True),
                   ("210 days", 210, "Granite expects to need {value}.", False), ("90 days", 90, "Granite would close in {value}, sooner than Ostrava.", True))

    def test_the_name_after_the_number(self):
        self.judge(PORTS, ("41% at Velden", 41, "Aldersea's rail share is {value}.", False), ("41% at Velden", 41, "Rail carries {value} of traffic at Velden.", True),
                   ("18%", 18, "Velden's rail share is {value}.", False), ("14 hours", 14, "Ships waited {value} at Aldersea.", False),
                   ("14 hours", 14, "The wait at Velden was {value}.", True), ("31 hours", 31, "Velden's wait was {value}.", False),
                   ("Aldersea averages 24", 24, "Velden averages {value}.", False), ("4.5 million", 4.5e6, "Aldersea handled {value} the year before.", False))
        self.judge(SITES, ("5.3 days", 5.3, "Stays at St. Brigid's averaged {value}.", False), ("5.3 days", 5.3, "Stays at Lakeside averaged {value}.", True),
                   ("86%", 86, "Lakeside General's occupancy was {value}.", False), ("93%", 93, "Occupancy at Lakeside General was {value}, against St. Brigid's lower rate.", True))

    def test_a_hyphenated_name_beside_a_capitalised_one(self):
        self.judge(RETENTION, ("97%", 97, "Retention in Enterprise was {value}.", False), ("97%", 97, "Mid-market retention was {value}.", True),
                   ("$25.1 million", 25.1e6, "Mid-market ARR was {value}.", False), ("$25.1 million", 25.1e6, "Enterprise ARR was {value}.", True))

    def test_names_seen_only_at_the_start_of_sentences(self):
        doc = "Maple sold 500 units. Cedar sold 300 units."
        self.judge(doc, ("500 units", 500, "Cedar sold {value} units.", False), ("500 units", 500, "Maple sold {value} units.", True))

    def test_it_goes_on_about_the_last_name(self):
        doc = "The Heron flew 14 km. Its battery took 40 minutes to charge. The Kestrel flew 22 km. It took 65 minutes to charge."
        self.judge(doc, ("40 minutes", 40, "The Kestrel charges in {value}.", False), ("40 minutes", 40, "The Heron charges in {value}.", True),
                   ("65 minutes", 65, "The Heron charges in {value}.", False))

    def test_a_table_names_them_and_a_sentence_goes_on(self):
        doc = ("The Marlow 210 printed 34 pages per minute.\n\nModel | Price\nMarlow 210 | $389\nFinch Duo | $279\nCastell Pro | $619\n\n"
               "The Castell Pro was the fastest at 48 pages per minute. Its running cost was 1.4 cents per page. The Finch Duo is the cheapest to buy.")
        self.judge(doc, ("1.4 cents", 1.4, "The Finch Duo costs {value} cents a page to run.", False), ("1.4 cents", 1.4, "The Castell Pro costs {value} cents a page to run.", True))

    def test_an_abbreviation_does_not_end_a_sentence(self):
        self.assertIsNotNone(Owners(SITES).quote_problem("St. Brigid's inpatients", "It is {value}.", "31,700", 31700))
        self.assertIsNone(Owners(SITES).quote_problem("St. Brigid's inpatients", "It is {value}.", "48,200", 48200))

    def test_a_calculation(self):
        a, b, c = ("48,200", 48200), ("31,700", 31700), ("12,400", 12400)
        self.assertTrue(accepted(SITES, difference(a, b, 16500, "St. Brigid's treated {value} more inpatients than Lakeside General.")))
        self.assertFalse(accepted(SITES, difference(a, b, 16500, "St. Brigid's treated {value} more inpatients than Marrow Creek.")))
        self.assertFalse(accepted(SITES, difference(b, c, 19300, "St. Brigid's treated {value} more inpatients than Marrow Creek.")))
        self.assertTrue(accepted(SITES, difference(a, b, 79900, "Lakeside General and St. Brigid's together treated {value}.", operation="sum")))

    def test_the_written_report(self):
        facts = Facts([dict(type="quote", label="", sentence="{value}", citation=c, value=v) for c, v in (("$31.50", 31.5), ("$33.00", 33))], BIDS)
        self.assertIsNone(facts.owners.text_problem("Granite offers {{0}} per share and Ostrava offers {{1}}.", facts))
        self.assertIsNotNone(facts.owners.text_problem("Granite offers {{1}} per share and Ostrava offers {{0}}.", facts))
        self.assertIsNotNone(facts.owners.label_problem("Ostrava offer", facts[0]))


class NotComparedTest(unittest.TestCase):
    """Names that stand in different relations are never set against each other."""

    def right(self, document, *claims):
        for cite, value, sentence in claims:
            with self.subTest(document=document[:30], sentence=sentence):
                self.assertTrue(accepted(document, quote(cite, value, sentence)))

    def test_a_bidder_and_its_target(self):
        self.right(BIDS, ("$31.50 per share", 31.5, "Pellworth received an offer of {value} a share."), ("$1.26 billion", 1.26e9, "Pellworth is valued at {value}."),
                   ("$1.26 billion", 1.26e9, "Granite's offer is worth {value}."))

    def test_a_company_and_its_unit(self):
        doc = ("Acme third quarter results\n\nAcme revenue was $900 million. Cloud revenue was $400 million and Devices revenue was $500 million. "
               "Acme said its Cloud unit employs 1,200 people.")
        self.right(doc, ("$400 million", 400e6, "Acme earned {value} from its fastest growing unit."), ("1,200 people", 1200, "Acme employs {value} people in one unit."))
        self.assertFalse(accepted(doc, quote("$400 million", 400e6, "Devices revenue was {value}.")))

    def test_a_person_and_a_company(self):
        doc = "Jane Moreno said Acme sold 40 stores. Acme sold 12 stores last year. Moreno sold 900 shares."
        self.right(doc, ("sold 40 stores", 40, "Acme sold {value} stores."), ("900 shares", 900, "Jane Moreno sold {value} shares."))

    def test_two_names_and_one_number(self):
        doc = "Granite sold 40 trucks. Ostrava sold 60 trucks. Granite paid Ostrava $5 million for the depot. The depot that Ostrava sold to Granite covers 12 acres."
        self.right(doc, ("$5 million", 5e6, "Ostrava received {value} for the depot."), ("$5 million", 5e6, "Granite paid {value}."),
                   ("12 acres", 12, "Granite's new depot covers {value} acres."), ("12 acres", 12, "Ostrava sold a depot of {value} acres."))

    def test_a_later_number_of_the_first_name(self):
        doc = "Granite bid $31, topping Ostrava's $30, and later raised it to $33. Ostrava bid $29 at first."
        self.right(doc, ("$33", 33, "Granite raised its bid to {value}."), ("$31", 31, "Granite bid {value}."), ("$30", 30, "Ostrava bid {value}."))

    def test_the_owner_may_stand_behind_the_number(self):
        doc = "Velden shipped 40 units. Aldersea shipped 60 units."
        facts = Facts([dict(type="quote", label="", sentence="{value}", citation=c, value=v) for c, v in (("40 units", 40), ("60 units", 60))], doc)
        for text, right in (("Velden growth offset the decline to {{1}} units in Aldersea.", True), ("Velden's {{0}} units compare with {{1}} at Aldersea.", True),
                            ("Shipments were {{0}}, two thirds of those of Aldersea.", True), ("Velden's {{1}} units compare with {{0}} at Aldersea.", False),
                            ("Shipments were {{0}} units at Velden and {{1}} at Aldersea.", True), ("Shipments were {{1}} units at Velden and {{0}} at Aldersea.", False),
                            ("Velden sent {{0}} units to Aldersea.", True)):
            with self.subTest(text=text):
                self.assertEqual(facts.owners.text_problem(text, facts) is None, right)

    def test_everyone_together(self):
        doc = "Velden handled 4 ships. Aldersea handled 3 ships. Together Velden and Aldersea handled 90 ships in May, and each has 2 cranes."
        self.right(doc, ("90 ships", 90, "The ports handled {value} ships."), ("2 cranes", 2, "Velden has {value} cranes."), ("2 cranes", 2, "Aldersea has {value} cranes."))

    def test_ordinary_words_are_not_names(self):
        doc = "Revenue was $5 million. Profit was $2 million. In March sales reached 40 units. In April sales reached 60 units. Headcount was 90."
        self.right(doc, ("$2 million", 2e6, "Revenue left a profit of {value}."), ("60 units", 60, "After March, sales reached {value} units."))

    def test_a_table_name_that_is_only_a_stray_word_in_the_text(self):
        doc = "Segment | Sales\nAutomotive | $268\nIndustrial | $154\n\nAutomotive design wins reached $14, while Industrial distributors held 11 weeks of inventory."
        self.right(doc, ("$268", 268, "Automotive sales were {value}."), ("11 weeks", 11, "Industrial distributors held {value} weeks."))

    def test_scrambled_documents_do_not_crash(self):
        rng, words = random.Random(7), " ".join((BIDS, PORTS, SITES, RETENTION, "Segment | Sales\nVelden | $5\nIts It St. & ; ( \n\n- Dr. 210 A. of Jane")).split(" ")
        for _ in range(400):
            doc = "".join(w + rng.choice("     \n|.,;") for w in rng.choices(words, k=60))
            owners = Owners(doc)
            for number in ("41%", "$31.50", "24", "210"):
                owners.quote_problem("Velden", "Granite and St. Brigid's had {value} at Aldersea.", number, float(number.strip("$%")))
            owners.computed_problem("Granite", "Velden had {value} more than Aldersea.", ["41%", "24"], [41, 24], "difference")

    def test_a_long_document_is_quick(self):
        doc = " ".join(f"Firm{i} Alpha sold {i} units. Firm{i} Beta sold {i + 1} units." for i in range(6000))
        started = time.time()
        Owners(doc).quote_problem("", "Firm3 Alpha sold {value} units.", "sold 3 units", 3)
        self.assertLess(time.time() - started, 5)


if __name__ == "__main__":
    unittest.main()
