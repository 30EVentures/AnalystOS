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
                ("Cloud bill is 1.2m.", "Cloud bill is 1.2m", 1.2 * M), ("We owe the bank 4m.", "owe the bank 4m", 4 * M), ("We wrote off 4m.", "wrote off 4m", 4 * M),
                ("Costs are up. Did 1.2m last year, hoping for 2m.", "Did 1.2m last year", 1.2 * M), ("We sold the building for 1.9m.", "building for 1.9m", 1.9 * M),
                ("We've raised 11m so far and have 14 months of runway.", "raised 11m so far", 11 * M), ("We're a 12m business.", "a 12m business", 12 * M),
                ("Our revenue is flat. We need 15m to open two sites.", "need 15m to open", 15 * M), ("The gap to plan is 3m in revenue.", "plan is 3m in revenue", 3 * M),
                ("Our overdraft limit is 2m.", "overdraft limit is 2m", 2 * M), ("The regulator fined us 2.2m.", "fined us 2.2m", 2.2 * M),
                ("Memberships bring in 3.4m.", "Memberships bring in 3.4m", 3.4 * M), ("We carried 3m passengers.", "carried 3m passengers", 3 * M),
                ("We ship 2m parcels a year.", "ship 2m parcels", 2 * M)):
            with self.subTest(quote=quote):
                self.reads(client, quote, value)
                self.refused(client, quote, value / M)

    def test_what_the_text_leaves_open_is_refused_at_both_sizes(self):
        for client, quote, value in (
                ("Our revenue is falling. Trucks must be under 4.5m.", "must be under 4.5m", 4.5),
                ("Our revenue is falling. We cut 6 m poles.", "cut 6 m poles", 6), ("We have a 7m runway.", "a 7m runway", 7),
                ("Profit is flat. The new site has a bridge of 340m.", "bridge of 340m", 340),
                ("We store 64 b per record.", "store 64 b", 64), ("We have been on a 12m contract.", "a 12m contract", 12), ("Every contract is 12m long.", "contract is 12m long", 12),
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

    def test_a_length_is_not_added_to_money_or_counts(self):
        client = "Revenue was 12m. We have 40k customers. The pole is 6.8 m long and the mast is 3 m high."
        money, people = figure("Revenue was 12m", 12 * M), figure("40k customers", 40e3, "count", "F2")
        pole, mast = figure("pole is 6.8 m long", 6.8, fid="F3"), figure("mast is 3 m high", 3, fid="F4")
        for left, op, value, unit, right, ok in ((money, "sum", 12 * M + 6.8, "other", pole, False), (pole, "percent_of_total", 6.8 / 12e4, "percent", money, False),
                                                 (people, "sum", 40006.8, "count", {**pole, "unit": "count"}, False), (pole, "sum", 9.8, "other", mast, True),
                                                 (money, "ratio", 12 * M / 6.8, "other", pole, True)):
            total = {"id": "F9", "label": "total", "value": value, "unit": unit, "basis": "computed", "operation": op, "inputs": [left["id"], right["id"]]}
            problems, by_id = _figure_problems([left, right, total], client)
            with self.subTest(op=op, left=left["quote"]):
                self.assertEqual("F9" in by_id, ok, problems)

    def test_a_unit_said_once_covers_both_numbers(self):
        client = "We need 200 metres of pipe and have 150 in the yard."
        need, have = figure("need 200 metres of pipe", 200), figure("have 150 in the yard", 150, fid="F2")
        for op, value, unit in (("remainder", 50, "other"), ("difference", 50, "other"), ("sum", 350, "other"), ("percent_of_total", 200 / 150 * 100, "percent")):
            left = {"id": "F3", "label": "left", "value": value, "unit": unit, "basis": "computed", "operation": op, "inputs": ["F1", "F2"]}
            self.assertIn("F3", _figure_problems([need, have, left], client)[1], op)

    def test_an_address_is_not_billions(self):
        for client, quote, value in (("Our office is at 12B Station Road.", "at 12B Station Road", 12), ("Revenue is flat. Flat 3B is empty.", "Flat 3B is empty", 3),
                                     ("Gate 14B is ours.", "Gate 14B", 14), ("We are at 221B Baker Street.", "at 221B Baker Street", 221)):
            self.refused(client, quote, value * 1e9)
        for client, quote, value, unit in (("The market is worth 12B.", "worth 12B", 12e9, "other"), ("We have 2B users.", "have 2B users", 2e9, "count"), ("Our customers store 3b records.", "store 3b records", 3e9, "count"), ("The market is 3b.", "market is 3b", 3e9, "other")):
            self.reads(client, quote, value, unit)

    def test_a_long_text_is_read_quickly(self):
        import time
        client, start = "we turn over 12m a year " * 2000, time.time()
        self.reads(client, "turn over 12m", 12 * M)
        self.assertLess(time.time() - start, 8)

    def test_a_length_beside_words_of_trade_is_not_millions(self):
        for client, quote, value in (
                ("Revenue is flat. We sold 500m of ribbon.", "sold 500m of ribbon", 500), ("We paid for 50m of decking.", "paid for 50m of decking", 50),
                ("Sales of 3m poles are up.", "Sales of 3m poles", 3), ("The new sales counter is 4m.", "sales counter is 4m", 4),
                ("Our market stall is 3m.", "market stall is 3m", 3), ("The river bank is 4m.", "river bank is 4m", 4),
                ("Revenue is flat. Our drones go up to 120m.", "go up to 120m", 120), ("Nursery with revenue of 900k. Our bamboo grows 3m a year.", "grows 3m a year", 3),
                ("Sales are down. Customers want 3m.", "Customers want 3m", 3), ("Our profits come from 6m boats.", "come from 6m boats", 6),
                ("Site notes: north wall 8m, south wall 14m.", "north wall 8m", 8), ("Equipment: boom 30m, hose 50m.", "boom 30m", 30),
                ("We charge extra for 2m parcels.", "extra for 2m parcels", 2), ("Revenue is flat. We hit a 9m high in 2024.", "hit a 9m high", 9)):
            with self.subTest(quote=quote):
                self.refused(client, quote, value * M)
        for client, quote, value in (("Most popular is the couch to 5k.", "couch to 5k", 5), ("Customers want us to shoot in 4k now.", "shoot in 4k", 4)):
            self.refused(client, quote, value * 1e3)

    def test_a_quote_over_a_line_break(self):
        for client, quote in (("We turn over\n12m a year.", "turn over 12m"), ("We turn over\n12m a year.", "turn over\n12m"), ("We turn over 12m a\nyear.", "turn over 12m a year")):
            self.reads(client, quote, 12 * M)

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
