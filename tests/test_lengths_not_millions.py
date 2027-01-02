"""Slice 164 - "5,000 mm" is a length, not five billion; a million needs evidence of its own."""

import re
import time
import unittest

from analystos.l4 import measure, seal_verify
from analystos.l4.export import display_value
from analystos.l4.seal_verify import detect_scale, document_classes, supported_values, value_supported
from tests.test_attached_units import segment, verified

M = 1e6
TENT = "The tent groundsheet is rated to a hydrostatic head of 5,000 mm. The pole is 6.8 m long."


def sure(document, citation=None):
    """The values the analyzer may accept for ``citation``."""
    scale = detect_scale(document)
    return [v for v, certain in supported_values(citation or document, scale, document_classes(document)) if certain]


def sealed(document, citation, value):
    return value_supported(value, citation, detect_scale(document), document_classes(document))


class TentTest(unittest.TestCase):
    """The document the fault was found on."""

    def accepts(self, citation, value, document=TENT):
        return [s["value"] for s in verified(document, segment(exact_text=citation, value=value))]

    def test_lengths_are_accepted_as_printed(self):
        for citation, value in [("5,000 mm", 5000), ("5,000", 5000), ("a hydrostatic head of 5,000 mm", 5000), (TENT.split(". ")[0], 5000),
                                ("6.8 m", 6.8), ("The pole is 6.8 m long", 6.8), ("6.8", 6.8)]:
            with self.subTest(citation=citation):
                self.assertEqual(self.accepts(citation, value), [value])
                self.assertTrue(sealed(TENT, citation, value))

    def test_and_never_a_million_times_larger(self):
        for citation, value in [("5,000 mm", 5e9), ("5,000", 5e9), ("6.8 m", 6.8e6), ("6.8", 6.8e6)]:
            with self.subTest(citation=citation):
                self.assertEqual(self.accepts(citation, value), [])
                self.assertFalse(sealed(TENT, citation, value))

    def test_the_length_is_shown_with_its_unit(self):
        for citation, value, shown in [("6.8 m", 6.8, "6.8 m"), ("5,000 mm", 5000, "5,000 mm"), ("The pole is 6.8 m long", 6.8, "6.8 m")]:
            facts = verified(TENT, segment(exact_text=citation, value=value))
            self.assertEqual([display_value(f) for f in facts], [shown])


class EvidenceTest(unittest.TestCase):
    def test_lengths_read_at_face_value(self):
        for line, value in [
            ("Width: 200 mm", 200), ("They are 5mm wide", 5), ("Length: 5 m", 5), ("LENGTH: 6.8 M", 6.8), ("WIDTH: 200 MM", 200),
            ("Packed length 1.5m", 1.5), ("The mast reaches a height of 12 m.", 12), ("A 12 m tall mast", 12), 
            ("Waterproof rating: 10,000 mm", 10000), ("Supplied with a 3 m cable", 3), ("Water resistant to 50 m", 50),
            ("The bridge is 120 m long and carries vehicles", 120), ("The peak is 4,810 m above sea level", 4810), ("Thickness: 9 mm", 9),
            ("Floor area: 120 m\u00b2", 120), ("Top speed: 5 m/s", 5), ("Equipment length: 5 m", 5), ("Price: $200 (pole length 2.5 m)", 2.5),
            ("Notes: the 5 m long pole folds flat", 5), ("Battery life: 10 hours, width 30 mm", 30),
        ]:
            with self.subTest(line=line):
                self.assertIn(value, sure(f"Label A\n{line}\n", line))
                self.assertFalse([v for v in sure(f"Label A\n{line}\n", line) if v >= 1e5])

    def test_ranges_and_dimensions(self):
        for line, values in [("Strap length: 20-30 mm", [20, 30]), ("Dimensions: 200 x 100 x 50 mm", [200, 100, 50]), ("Dimensions: 2 m x 3 m", [2, 3]),
                             ("The pole is between 1.2 and 2.4 m long", [1.2, 2.4]), ("It is 5 to 10 mm thick", [5, 10])]:
            with self.subTest(line=line):
                self.assertEqual(sure(f"Label A\n{line}\n", line), values)

    def test_tables_say_it_in_the_row_or_the_heading(self):
        table = "Product | Pole length | Waterproof rating | Price\nHeron | 6.8 m | 5,000 mm | $320\nKestrel | 5.2 m | 3,000 mm | $280\n"
        for citation, value in [("6.8 m", 6.8), ("5,000 mm", 5000), ("3,000 mm", 3000), ("$320", 320)]:
            self.assertEqual(sure(table, citation), [value])
        table = "Field | Heron | Kestrel\nHeight | 1.2 m | 1.1 m\nWidth | 900 mm | 850 mm\n"
        for citation, value in [("1.2 m", 1.2), ("850 mm", 850)]:
            self.assertEqual(sure(table, citation), [value])

    def test_a_thing_is_a_length_only_on_a_product_sheet(self):
        for line, value in [("Rope: 60 m", 60), ("Depth: 90 mm", 90), ("Cable: 1.5 m", 1.5)]:
            self.assertEqual(sure(f"Label A\n{line}\n", line), [])
            for other in ("Weight: 480 g", "Width: 200 mm"):
                self.assertEqual(sure(f"Label A\n{line}\n{other}\n", line), [value])

    def test_mm_on_a_product_sheet_needs_no_length_word(self):
        sheet = "Camera lens\nFilter thread: 82 mm\nFocal length: 50 mm\nWeight: 480 g\nHood: 67 mm\n"
        for citation, value in [("Filter thread: 82 mm", 82), ("Hood: 67 mm", 67), ("67", 67)]:
            self.assertEqual(sure(sheet, citation), [value])

    def test_millions_stay_millions(self):
        for line, value in [
            ("$5 mm", 5 * M), ("Revenue was $5 mm", 5 * M), ("revenue of 6.8m", 6.8 * M), ("Revenue: 5mm", 5 * M), ("EBITDA of 45mm", 45 * M),
            ("Monthly users reached 2.1m", 2.1 * M), ("5m shares were issued", 5 * M), ("Downloads: 5m", 5 * M), ("The fund raised 5mm", 5 * M),
            ("Synergies of 45mm", 45 * M), ("USD 50m", 50 * M), ("\u20ac5m", 5 * M), ("The app reached a height of 12m users", 12 * M), ("5mm EUR", 5 * M),
            ("Length of 5m pounds", 5 * M), ("Profit rose to 12 m", 12 * M), ("Revenue of 5b", 5e9), ("Market cap 45mm", 45 * M),
        ]:
            with self.subTest(line=line):
                self.assertEqual(sure(f"Update\n{line}\n", line), [value])

    def test_a_declared_scale_is_unchanged(self):
        for document, citation, value in [("$ in mm | 2026\nRevenue | 45.2\n", "45.2", 45.2 * M), ("(in millions)\nRevenue was 45mm in the year.\n", "45mm", 45 * M)]:
            self.assertEqual(sure(document, citation), [value])

    def test_a_length_under_a_declared_scale_is_left_out(self):
        for line in ["The tunnel is 350 m long.", "The plate is 5 mm thick.", "Plate width: 5 mm"]:
            self.assertEqual(sure(f"In millions of U.S. dollars\nRevenue was $1,842.\n{line}\n", line), [])

    def test_no_evidence_or_both_is_refused_at_either_size(self):
        for line in ["Reach: 5m", "Phase two: 45mm", "Run time: 45m", "Swim 50m a day", "Battery life: 10 hours, range unknown, mode two 30m", "Revenue width: 5 mm",
                     "Class B tranche thickness: 5mm", "Market depth: 5mm high", "Capacity: 64 b", "FIGURE TWO: 60 M", "Up 3m from the prior year", "The walkway is 3 m from the wall"]:
            with self.subTest(line=line):
                self.assertFalse([v for v in sure(f"Update\n{line}\n", line) if v not in (10,)])

    def test_a_finance_document_needs_more_than_a_thing_that_may_be_a_business(self):
        # "Cable" is a segment here, "depth" is an order book's
        for line in ["Cable: 45 m", "Depth: 5mm", "Hood: 67 mm", "Range: 30 m"]:
            self.assertEqual(sure(f"Results\nRevenue was $120m, EBITDA $30m.\n{line}\n", line), [])
        self.assertEqual(sure("Segment | 2026\nCable | 45m\nWireless | 60m\nTotal revenue | 105m\n", "Cable | 45m"), [])


class EachPlaceTest(unittest.TestCase):
    def test_lengths_and_millions_in_one_document(self):
        document = "Annual review\nRevenue was $6.8 mm.\nThe groundsheet resists a hydrostatic head of 5,000 mm.\nSales of poles were $12m.\nThe pole is 2.4 m long.\n"
        for citation, value in [("$6.8 mm", 6.8 * M), ("5,000 mm", 5000), ("$12m", 12 * M), ("2.4 m", 2.4)]:
            with self.subTest(citation=citation):
                self.assertEqual(sure(document, citation), [value])

    def test_the_same_digits_twice(self):
        document = "Revenue was $5 mm in 2026.\nThe plate is 5 mm thick.\n"
        self.assertEqual(sure(document, "Revenue was $5 mm"), [5 * M])
        self.assertEqual(sure(document, "The plate is 5 mm thick"), [5])
        for citation in ("5 mm", "$5 mm", "5"):  # could be either
            self.assertEqual(sure(document, citation), [])
        self.assertEqual(sure(document, "The plate is $5 mm thick"), [])

    def test_the_quote_cannot_supply_the_evidence(self):
        for document, citation in [(TENT, "$5,000 mm"), (TENT, "5,000 million"), (TENT, "$6.8 m"), (TENT, "a hydrostatic head of $5,000"), ("Width: 200 mm\n", "$200 mm"),
                                   ("Market depth: $5mm\n", "Market depth: 5mm"), ("Order book depth was 5mm shares\n", "5mm")]:
            with self.subTest(citation=citation):
                self.assertFalse([v for v in sure(document, citation) if v != 5 * M])
        for document, citation, value in [("Width: 5 mm\n", "Width: 5 m", 5), ("Length: 5 m\n", "Length: 5 mm", 5), (TENT, "5,000 million", 5e9), (TENT, "$5,000 mm", 5e9)]:
            self.assertFalse(sealed(document, citation, value), citation)


class NearIsNotEvidenceTest(unittest.TestCase):
    """What the first independent review read wrongly: a word near the number is not a word about it."""

    def never(self, cases, wrong):
        for document, citation in cases:
            with self.subTest(citation=citation):
                face = [float(t.replace(",", "")) for t in re.findall(r"\d[\d,]*(?:\.\d+)?(?=\s?[mM]{1,2}\b)", citation)]
                self.assertFalse(set(sure(document, citation)) & {wrong(f) for f in face})

    def test_lengths_near_money_are_never_millions(self):
        self.never([(d, d) for d in (
            "The diver is rated to 300m and the case is 42mm across.",
            "The vessel is 366 m long with a beam of 51 m and draught of 15.2m.", "Members swim 1,500 m twice a week.", "Water resistance: 50M", "Tape: 50M roll",
            "Hotels: the beach is 200m from the rooms.", "Each store is 25m from the road.", "Visitors climb 300 m to the summit.", "Options: 50 m, 60 m and 70 m.",
            "Orders ship on 50 m reels.", "Ethernet Cable 30M Black", "4.5M ladder, aluminium", "The ship draws 12m.", "Households must be within 500 m of a hydrant.")]
            + [(f"Budget $3m. {line}", line) for line in ("We purchased 600 m of cable.", "We purchased 600 m of fencing.", "Crews raised the kerb by 30 mm.", "The 9 mm bolt costs $2.")]
            + [(f"(in millions)\nRevenue was $1,842.\n{line}", line) for line in ("The pier is 320 m.", "Crews raised the kerb by 30 mm.")], lambda f: f * M)
        document = "The bridge spans 420 m and cost $86m to build."
        self.assertEqual(sure(document, document), [86 * M])
        self.assertEqual(sure("The tunnel was extended by 850 m at a cost of \u00a340m.", "at a cost of \u00a340m"), [40 * M])

    def test_money_near_a_length_word_is_never_a_length(self):
        self.never([(d, d) for d in (
            "Elevation Partners has 45m to deploy.", "Dimensions Group won 45m.", "Altitude Ventures closed 120 m.", "Radius Health: 30m", "Net position: 45m long", "Oil traders are 45 mm long.",
            "The gap in width between bids was 30m.", "We lost 45m across.", "Price range: 10 m to 20 m", "Annual output is 200 m screens.", "Cable homes passed: 12 m", "Screens: 30 m sold worldwide",
            "Costs of 45m high by historic standards", "We made 200m plates last year, each weighing 300 g.", "Output was 200 mm tiles. Each weighs 300 g.", "In length of service costs, 12m was booked.")]
            + [("Segment | FY25 | FY26\nCable | 45 m | 60 m\nWireless | 90 m | 95 m", "Cable | 45 m | 60 m"), ("Fund | Commitment\nElevation Partners | 45m", "Elevation Partners | 45m"),
               ("Term sheet\nCheque: 12 mm\nPre-money: 48 mm\nDeck weight: 2 kg", "Cheque: 12 mm"), ("Streams: 30 mm\nParcel: 2 kg", "Streams: 30 mm"),
               ("Proved reserves: 120 mm boe\nPipe diameter: 216 mm\nPipe weight: 40 kg", "Proved reserves: 120 mm boe"), ("Ask: 5 m\nRange: 4 m to 6 m", "Range: 4 m to 6 m")], lambda f: f)

    def test_a_price_with_the_same_digits_as_a_length(self):
        document = "Width: 20 mm\nPrice: $20\n"
        self.assertEqual(sure(document, "Price: $20"), [20])
        self.assertEqual(sure(document, "Width: 20 mm"), [20])
        self.assertEqual(sure("Width: 20 mm\n", "Width: $20"), [])


class AttachedNounTest(unittest.TestCase):
    """What the second independent review read wrongly: the noun after the number can belong to either reading."""

    CONTEXTS = ("Revenue was $64.2m in 2026.", "We were founded in 2014.", "The unit weighs 480 g and its width is 90 mm.")

    def never(self, lines, size):
        for line in lines:
            for context in self.CONTEXTS:
                face = [float(t.replace(",", "")) for t in re.findall(r"(?<![\d$])\d[\d,]*(?:\.\d+)?(?=\s?[mMK]{1,2}(?![a-z]))", line)]
                self.assertTrue(face, line)
                with self.subTest(line=line, context=context):
                    self.assertFalse(set(sure(f"Notes\n{line}\n{context}", line.split("\n")[-1])) & {size(f) for f in face})

    def test_millions_of_a_thing_are_never_a_length(self):
        self.never((
            "Our 26m panel of registered members spans 55 markets.", "The app opened 1.2m deep links in May.", "We serve 10m high resolution images a day.",
            "The airline flew 3m long haul passengers.", "Readers finished 4m long reads.", "More than 3m contact lens wearers rely on us.", "The tournament has a 2m prize pool.",
            "The council approved a 45m road scheme.", "The studio is finishing a 30m film.", "The bank has a 450m balance sheet.", "The bank handled 4m wire transfers.",
            "The plant fills 300m glass bottles a year.", "The platform tracks 12m supply chain events a day.", "Staff share a 45m bonus pool.", "Players finished 8m board games.",
            "The firm won 120m of new road contracts.", "It booked 45m of pipe orders.", "We were awarded 80m of tunnel and road work.",
            "Perimeter reached 12m last month.", "Wavelength was at 3m monthly actives.", "Altitude: 45m", "Our API handles 2m/s events at peak.", "Peak events: 3m/min",
            "Monthly active users: 12m\u00b2", "Monthly active users: 12m 2", "Downloads doubled to 12mm.", "Queries per day: 40mm", "Film: 12m", "Cable: 9m",
            "Company | Round | Amount\nAltitude | Seed | 12m", "Fund | Size\nElevation | 450m", "App | Monthly actives\nPerimeter | 12m", "Scheme | Value | Length\nHill Road | 45m | 900 metres",
            "Channel | Audience\nCable | 45m", "Material | Output\nGlass | 12m", "Region | 2025\nPipe | 3m", "A 12m wide ranging survey was sent.", "It sold 6m tall lattes.",
            "The site has 7m deep discount shoppers.", "We streamed 9m track plays.", "A 20m pipe business was sold."), lambda f: f)

    def test_a_length_of_a_thing_that_was_paid_for_is_never_millions(self):
        self.never((
            "The budget covers a 45m footbridge.", "The loan paid for a 28m yacht.", "The income fund bought a 120m quay.", "Funding paid for a borehole 60m down.",
            "Our new hall is 250 M from the station.", "Sales of our 20 mm fittings grew strongly.", "Sales of 20 mm outdoor pavers grew 31%.", "The 90 mm units sold best.",
            "Spend on 110 mm drainage fell.", "The share of 25 mm sales rose.", "Cash drawer depth: 415mm", "Credit card wallet: 8mm",
            "Product | Width | Depth\nCash drawer | 410mm | 415mm", "Item | Sales size | Price\nPaver | 20 mm | $4", "Debt paid for the 35m crane.", "Revenue from 15 mm copper elbows doubled.",
            "Cash box height: 90mm"), lambda f: f * M)

    def test_the_third_review(self):
        self.never((
            "We launched two 24m vessels in May.", "Roads must suit 16.5m trucks.", "Villagers relied on 8m wells dug by hand.", "Movement joints at 6 m centres.", "Studs at 600 mm centres.", "Fence posts at 3m centres.", "We delivered three 18 m vessels and a tug.", "The depot will house 12 m vehicles.",
            "Shops occupy 6 m units along the arcade.", "Teams drilled nine 60 m wells in the district.", "The group sold 18m yachts at a record pace.", "We made 12m pontoons for the marina.",
            "Each hull is 24m and sales reached a record.", "The budget allows for a viaduct of 340m.", "Delivery fee applies beyond 50m.", "The premium covers vessels of up to 24m.",
            "Costs rise above 10mm.", "Loss of tread below 1.6mm is illegal.", "Provision for a footway of 2m is required."), lambda f: f * M)
        self.never(("Base temperature reached 4.2 K after nine hours.", "The shield stabilised at 77 K.", "The Arc range launched in 3,000K and 4,000K versions.", "Ambient was 293 K.",
                    "The furnace reached 1,200 K.", "Available in 3,000K, 4,000K and 5,000K.", "Panel, 5,000K, 36 mm deep", "Item | Colour | Length | Sales\nTube | 4,000K | 1.2 m | $1.1M"), lambda f: f * 1000)

    def test_a_colour_temperature_without_the_word_lamp_is_never_millions(self):
        self.never(("Fixture, 4000K, dimmable", "The 2700K version is warmer.", "Headlamp, 6000K", "Downlighters come in 3000K and 4000K.", "The flash is balanced to 5500K.",
                    "The film stock is rated at 3200K.", "Sales of the 4000K strip doubled.", "The 4000K range sold $1.1M.", "Spot: 6500K"), lambda f: f * 1000)

    def test_plain_money_and_plain_lengths_are_still_read(self):
        for line, value in [("Revenue was 45m.", 45 * M), ("We raised a 45m round.", 45 * M), ("Revenue: 45 mm", 45 * M), ("The app has 12m users.", 12 * M), ("It sold 6.5m copies.", 6.5 * M),
                            ("Costs fell to 60m from 75m.", 60 * M), ("Payroll was 4,500K.", 4.5 * M), ("We have 5000K users.", 5 * M), ("The line carries 90m passengers a year.", 90 * M), ("Facility: 45mm term loan", 45 * M),
                            ("We had sales of 45m.", 45 * M), ("There was a total cost of 45mm.", 45 * M), ("Revenue was above 45m.", 45 * M), ("Salaries: 300 K", 300_000), ("The firm sold 4m tickets.", 4 * M), ("The tunnel is 45m long.", 45), ("A 45m long tunnel", 45),
                            ("Comes with a 2 m cable.", 2), ("Supplied with a 10m hose.", 10), ("Width: 12m", 12), ("The case is 42 mm wide.", 42)]:
            with self.subTest(line=line):
                self.assertIn(value, sure(f"{line}\nRevenue and payroll were as planned.\n" if value >= 1e5 else line, line))


class WholeRowTest(unittest.TestCase):
    """A quote of a whole table row: each length belongs to the product over it, not to the first one."""

    FIELDS = [("Weight", "g", 680, 520), ("Width", "mm", 680, 520), ("Pole length", "m", 6.8, 5.2), ("Width", "mm", 1680, 1520)]

    def accepted(self, head, row, product, field, value):
        document = f"{head}\n{row}\n"
        claim = segment(label=f"{product} {field.lower()}", sentence=f"{product} {field.lower()} is {{value}}.", exact_text=row, value=value)
        return [s["value"] for s in verified(document, claim)]

    def test_each_length_goes_to_its_own_product(self):
        for field, unit, first, second in self.FIELDS:
            row = f"{field} | {first:,} {unit} | {second:,} {unit}"
            for product, value, right in [("Heron", first, True), ("Kestrel", second, True), ("Heron", second, False), ("Kestrel", first, False)]:
                with self.subTest(row=row, product=product, value=value):
                    self.assertEqual(self.accepted("Field | Heron | Kestrel", row, product, field, value), [value] if right else [])

    def test_the_same_length_twice_is_true_of_both_and_only_of_them(self):
        for field, unit, first, second in self.FIELDS:
            row = f"{field} | {first:,} {unit} | {second:,} {unit} | {second:,} {unit}"
            for product, value, right in [("Kestrel", second, True), ("Osprey", second, True), ("Heron", second, False), ("Heron", first, True), ("Osprey", first, False)]:
                with self.subTest(row=row, product=product, value=value):
                    self.assertEqual(self.accepted("Field | Heron | Kestrel | Osprey", row, product, field, value), [value] if right else [])

    def test_millions_in_a_row_are_still_told_apart(self):
        row = "Revenue | $6.8m | $5.2m"
        for product, value, right in [("Heron", 6.8 * M, True), ("Kestrel", 5.2 * M, True), ("Heron", 5.2 * M, False), ("Kestrel", 6.8 * M, False)]:
            self.assertEqual(self.accepted("Field | Heron | Kestrel", row, product, "Revenue", value), [value] if right else [])

    def test_a_length_the_document_gives_to_one_of_two_is_marked_unclear(self):
        # the other caller of the same lookup (Slice 163), for a length as for a weight
        for unit, figure in [("g", "520 g"), ("mm", "520 mm wide"), ("m", "520 m long")]:
            document = f"The Heron and the Kestrel are tents. One is 680 {figure[4:]} and the other is {figure}.\n"
            facts = verified(document, segment(label="Kestrel size", sentence="The Kestrel is {value}.", exact_text=figure, value=520))
            with self.subTest(unit=unit):
                self.assertEqual([(f["value"], f.get("attribution")) for f in facts], [(520, "unresolved")])


class OtherShortUnitsTest(unittest.TestCase):
    def test_kelvin_and_karat(self):
        for line, value in [("Colour temperature: 3000K", 3000), ("Color temperature: 2,700 K", 2700)]:
            with self.subTest(line=line):
                self.assertEqual(sure(f"Label\n{line}\n", line), [value])
        for line, value in [("Revenue: 300K", 3e5), ("Salary: $18K", 18e3), ("340K users", 34e4), ("Resistor: 10k", 1e4), ("Gold sales of $18k", 18e3), ("It shipped 240K cameras", 24e4)]:
            self.assertEqual(sure(f"Label\n{line}\n", line), [value])
        # kelvin, karat or a name by every sign, but "10K gold coins" may be ten thousand of them
        for line in ["Lamp 3000K", "Downlight, 4000K", "18K gold case", "Band: 14k gold", "We gave away 10K gold coins", "Video format: 4K", "The charity 10K race",
                     "A 401K match", "Helium boils at 4.2 K", "Lamp output 4000K a year"]:
            self.assertFalse([v for v in sure(f"Label\n{line}\n", line) if v != 4.2], line)

    def test_bits_and_bytes_are_not_billions(self):
        for line in ["Capacity: 64 b", "Packet size: 12 B", "Payload: 256 b"]:
            self.assertEqual(sure(f"Label\n{line}\n", line), [])
        for line in ["Revenue: 12B", "Revenue: 12b", "$12 B", "12b users", "Deal value: 12B"]:
            self.assertEqual(sure(f"Label\n{line}\n", line), [12e9])


class SafetyTest(unittest.TestCase):
    def test_hostile_text_is_read_in_linear_time(self):
        for text in ["5 mm " * 20_000, "$5 mm 5 mm " * 10_000, "5 mm\n$5 mm\n" * 5_000, "width " * 20_000 + "5 mm", "5 mm x " * 20_000, "5 m | " * 20_000,
                     "a | 5 m\n" * 10_000, "5-" * 30_000 + "5 mm", "1 m " + " " * 60_000 + "long"]:
            with self.subTest(text=text[:12]):
                start = time.monotonic()
                supported_values("5 mm", 1, document_classes(text))
                self.assertLess(time.monotonic() - start, 3)

    def test_the_seal_doc_states_the_rule(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[1] / "docs" / "seal.md").read_text()
        listed = doc.split("<!-- length names -->")[1].replace("`", " ").split(",")
        self.assertEqual({" ".join(name.split()) for name in listed}, set(seal_verify.LENGTH_NAMES))
        self.assertTrue(measure)


if __name__ == "__main__":
    unittest.main()
