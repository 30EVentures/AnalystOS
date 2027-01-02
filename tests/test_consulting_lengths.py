"""Slice 165: the consulting pack judges "m", "mm", "k" and "b" in the client's text, as the main checker does."""
import unittest

from analystos.l4.deck import standing_value
from analystos.l4.units import quoted_unit
from analystos.packs.consulting import _figure_problems

M = 1e6


def figure(quote, value, unit="other", fid="F1", **extra):
    return {"id": fid, "label": "the thing", "value": value, "unit": unit, "basis": "client", "quote": quote, **extra}


def judge(client, quote, value, unit="other"):
    return _figure_problems([figure(quote, value, unit)], client)


class ConsultingLengthsTest(unittest.TestCase):
    def reads(self, client, quote, value, unit="other"):
        problems, by_id = judge(client, quote, value, unit)
        self.assertEqual(problems, [], (client, quote))
        self.assertEqual(by_id["F1"]["value"], value)
        return by_id["F1"]

    def refused(self, client, quote, *values, unit="other", says=""):
        for value in values:
            problems, by_id = judge(client, quote, value, unit)
            self.assertEqual(by_id, {}, (client, quote, value))
            self.assertIn(says, problems[0])

    def test_a_length_is_worth_its_digits(self):
        tent = "The pole is 6.8 m long and the groundsheet has a hydrostatic head of 5,000 mm. We sell tents for $200."
        for client, quote, value, unit in (
                (tent, "pole is 6.8 m long", 6.8, "m"), (tent, "hydrostatic head of 5,000 mm", 5000, "mm"),
                ("We run warehouses. Each aisle is 3.2m wide.", "aisle is 3.2m wide", 3.2, "m"),
                ("Revenue was 12m. The racks are 12 m high.", "racks are 12 m high", 12, "m"),
                ("Our panels are 45 mm thick.", "panels are 45 mm thick", 45, "mm")):
            with self.subTest(quote=quote):
                self.assertEqual(quoted_unit(self.reads(client, quote, value)), unit)
                self.refused(client, quote, value * M, value * 1e9)

    def test_money_and_counts_are_still_millions(self):
        for client, quote, value, unit in (
                ("We did $5 mm in sales.", "$5 mm in sales", 5 * M, "usd"), ("Revenue was 6.8m last year.", "Revenue was 6.8m", 6.8 * M, "other"),
                ("We have 2.1m users.", "2.1m users", 2.1 * M, "count"), ("We have 12k customers.", "12k customers", 12e3, "count"),
                ("Revenue was 5 mm in 2026.", "Revenue was 5 mm", 5 * M, "other"), ("We raised 5m last spring.", "raised 5m", 5 * M, "other"),
                ("Revenue was 12m. The racks are 12 m high.", "Revenue was 12m", 12 * M, "other"),
                ("Our sales are 6.8 million.", "sales are 6.8 million", 6.8 * M, "other"), ("Turnover is 3bn.", "Turnover is 3bn", 3e9, "other")):
            with self.subTest(quote=quote):
                self.reads(client, quote, value, unit)
                self.refused(client, quote, float(quote.split("$")[-1].split("m")[0].split("k")[0].split("b")[0].split()[-1]), unit=unit)

    def test_amounts_as_clients_write_them(self):
        for client, quote, value in (
                ("We turn over 12m a year and want to reach 20m.", "turn over 12m", 12 * M),
                ("Our road freight business turns over 12m.", "turns over 12m", 12 * M),
                ("Payroll is 2.4m.", "Payroll is 2.4m", 2.4 * M), ("The market is 900m and growing.", "market is 900m", 900 * M),
                ("Our target is 15m by 2028.", "target is 15m", 15 * M), ("The offer on the table is 45m.", "table is 45m", 45 * M),
                ("Burn is high and we have 1.2m in the bank.", "have 1.2m in the bank", 1.2 * M),
                ("Our revenue is stuck. Can we get from 5m to 10m in two years?", "from 5m", 5 * M),
                ("Our revenue is stuck. Can we get from 5m to 10m in two years?", "to 10m", 10 * M),
                ("Profit is flat. We hit 10m last year.", "hit 10m last year", 10 * M),
                ("The board wants growth. We want to go from 10m to 25m.", "to 25m", 25 * M),
                ("We lose 1m a year on returns.", "lose 1m a year", M), ("We were quoted 1.5m for the new site.", "quoted 1.5m", 1.5 * M),
                ("We ship 2m parcels a year.", "ship 2m parcels", 2 * M)):
            with self.subTest(quote=quote):
                self.reads(client, quote, value)
                self.refused(client, quote, value / M)

    def test_what_the_text_leaves_open_is_refused_at_both_sizes(self):
        for client, quote, value in (
                ("Our revenue is falling. Trucks must be under 4.5m.", "must be under 4.5m", 4.5),
                ("Our revenue is falling. We cut 6 m poles.", "cut 6 m poles", 6), ("We have a 7m runway.", "a 7m runway", 7),
                ("Profit is flat. The new site has a bridge of 340m.", "bridge of 340m", 340),
                ("We store 64 b per record.", "store 64 b", 64), ("We have been on a 12m contract.", "a 12m contract", 12),
                ("The gap is 5 mm.", "gap is 5 mm", 5), ("Margins fell. The line is 340m.", "line is 340m", 340)):
            with self.subTest(quote=quote):
                self.refused(client, quote, value, value * M, value * 1e9, says="leave this figure out")

    def test_the_quote_cannot_settle_it(self):
        client = "Poles: 6.8 m long in spring. We also looked at 6.8 m in the yard."
        self.refused(client, "looked at 6.8 m", 6.8 * M)

    def test_a_length_is_never_months_and_does_not_mix(self):
        client = "The pole is 6.8 m long and the bag weighs 3 kg."
        self.refused(client, "pole is 6.8 m long", 6.8, unit="months", says="months")
        both = [figure("pole is 6.8 m long", 6.8), figure("bag weighs 3 kg", 3, fid="F2"),
                {"id": "F3", "label": "sum", "value": 9.8, "unit": "other", "basis": "computed", "operation": "sum", "inputs": ["F1", "F2"]}]
        problems, by_id = _figure_problems(both, client)
        self.assertIn("F1", by_id)
        self.assertNotIn("F3", by_id)
        self.assertIn("mixes the units", problems[0])

    def test_bullets_are_read_one_at_a_time(self):
        client = "- We turn over 12m\n- Our gate is 4m\n- Revenue: 9m"
        self.reads(client, "turn over 12m", 12 * M)
        self.reads(client, "Revenue: 9m", 9 * M)
        self.refused(client, "gate is 4m", 4 * M)

    def test_a_whole_deck_takes_the_length_and_refuses_the_millions(self):
        from tests import test_consulting_pack as pack
        record = pack.engagement(problem=pack.CLIENT["problem"] + " The new clinic sign is 6.8 m long.")
        client = pack.c.client_text_of(record)
        for value, ok in ((6.8, True), (6.8 * M, False)):
            doc = pack.content()
            doc["figures"].append(figure("clinic sign is 6.8 m long", value, fid="F90"))
            doc["situation"] += " Its new sign is [F90] metres long."
            problems = pack.c.verify_content(doc, client)
            self.assertEqual(problems == [], ok, problems)
            if ok:
                self.assertEqual(standing_value(doc["figures"][-1]), "6.8 m")


if __name__ == "__main__":
    unittest.main()
