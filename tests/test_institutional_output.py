"""Slice 157 - the files a client receives read as issued documents: one house style, the
source's own precision, page furniture, and text that fits. See specs/slice-157/spec.md."""

import copy
import io
import re
import unittest
import zipfile

import pypdfium2
from openpyxl import load_workbook
from pptx import Presentation
from pptx.util import Emu

from analystos.l2 import analyze, narrate, proofread
from analystos.l4 import charts, deck, house, report_data
from analystos.l4.export import display_value, usd_decimals
from analystos.l4.memo import render_memo
from analystos.l4.rich_export import render_rich_report
from analystos.l4.rich_pdf import render_rich_pdf
from analystos.l4.workbook import render_workbook
from analystos.packs import consulting
from tests.test_formats import BUILT, CATALOG, memo_text



def pdf_pages(data):
    document = pypdfium2.PdfDocument(data)
    return [page.get_textpage().get_text_range() for page in document]


SRC = "a1b9f2c8" * 8


def usd(value, **extra):
    return dict({"type": "quote", "horizon": "reported", "value": value, "format": "usd", "citation": f"{value}"}, **extra)


class HouseTest(unittest.TestCase):
    FIGURES = {"F1": {"id": "F1", "basis": "client"}, "F2": {"id": "F2", "basis": "assumption"},
               "F3": {"id": "F3", "basis": "computed", "inputs": ["F1", "F2"]},
               "F4": {"id": "F4", "basis": "computed", "inputs": ["F3", "F1"]},
               "F5": {"id": "F5", "basis": "computed", "inputs": ["F1", "F1"]}}

    def test_a_figure_calculated_from_an_assumption_says_so_however_far_back(self):
        notes = {k: house.assumption_note(f, self.FIGURES) for k, f in self.FIGURES.items()}
        self.assertEqual(notes, {"F1": "", "F2": "assumption", "F3": "depends on an assumption",
                                 "F4": "depends on an assumption", "F5": ""})

    def test_the_issue_date_and_exhibit_numbers_are_the_right_ones(self):
        for name, (spec, record) in BUILT.items():
            with self.subTest(example=name):
                text = memo_text(render_memo(spec, record, CATALOG))
                self.assertIn("23 November 2026", text)  # the engagement was created on this date
                self.assertEqual(set(re.findall(r"\d{1,2} [A-Z][a-z]+ \d{4}", text)), {"23 November 2026"})
                captions = [int(n) for n in re.findall(r"^Exhibit (\d+)", text, re.M)]
                self.assertEqual(captions, list(range(1, len(captions) + 1)))

    def test_the_title_block_is_the_clients_own_words(self):
        spec, record = BUILT["churn-clinics"]
        for label, answer in house.context_lines(record):
            self.assertIn(answer, record["answers"].values(), label)


class PrecisionTest(unittest.TestCase):
    def test_an_amount_keeps_the_sources_precision(self):
        for value, shown in ((1_950_000_000, "$1.95B"), (2_000_000_000, "$2.0B"), (1_234_000_000, "$1.234B"), (498_000_000, "$498.0M"),
                             (64_250_000, "$64.25M"), (1_234_567_890, "$1.23B"), (1_234_567, "$1.2M"), (-1_950_000_000, "($1.95B)")):
            with self.subTest(value=value):
                self.assertEqual(display_value(usd(value)), shown)
        # As the verifier parses them, with the noise a float multiplication leaves.
        for quote, shown in (("$2.01 million", "$2.01M"), ("$4.03 million", "$4.03M"), ("$64.35 million", "$64.35M"), ("$1.007 billion", "$1.007B")):
            with self.subTest(quote=quote):
                number, scale = float(quote[1:].split()[0]), {"million": 1e6, "billion": 1e9}[quote.split()[1]]
                self.assertEqual(display_value(usd(number * scale)), shown)
        self.assertEqual(usd_decimals(float("nan")), 1)
        self.assertEqual(usd_decimals("n/a"), 1)


class ChartTest(unittest.TestCase):
    def test_a_loss_is_drawn_below_the_line(self):
        bars, (low, high) = charts.columns("bar", [10.0, -5.0], "usd")
        self.assertEqual((low, high), (-5.0, 10.0))
        self.assertEqual(bars[1][:2], (0.0, -5.0))
        svg = charts.bar_chart_svg("T", ["a", "b"], [10.0, -5.0], "usd")
        self.assertNotRegex(svg, r'height="-')

    def test_a_bridge_starts_each_step_where_the_last_ended(self):
        bars, _ = charts.columns("waterfall", [88.0, 34.0, -10.0, 112.0], "usd")
        self.assertEqual([b[:2] for b in bars], [(0.0, 88.0), (88.0, 122.0), (122.0, 112.0), (0.0, 112.0)])

    def test_a_scale_that_does_not_start_at_zero_is_declared(self):
        self.assertFalse(charts.line_range([410.0, 498.0])[2])
        self.assertTrue(charts.line_range([10.0, 498.0])[2])


class ReportTest(unittest.TestCase):
    SEGMENTS = [usd(410_000_000.0), usd(498_000_000.0), usd(1_950_000_000.0, horizon="guidance"), usd(-20_000_000.0)]

    def report(self, n=1, facts=(0, 1)):
        series = [{"label": f"Q{i + 1} FY26", "fact_index": f} for i, f in enumerate(facts)]
        return {"title": "Acme results", "kpis": [{"label": "Revenue", "value_fact": 1, "delta_fact": -1}],
                "executive_summary": [{"text": "Revenue was {{1}} and guidance is {{2}}."}],
                "sections": [{"heading": f"Section {'I' * (i + 1)}", "paragraphs": [{"text": "Revenue was {{1}}. " + "It rose. " * 60}],
                              "chart": {"title": "Revenue", "format": "usd", "series": series}} for i in range(n)]}

    def test_every_page_is_numbered_dated_and_headed(self):
        pages = pdf_pages(render_rich_pdf(self.report(6), self.SEGMENTS, SRC, issued="1 May 2026"))
        total = len(pages)
        self.assertGreater(total, 2)
        for i, text in enumerate(pages, start=1):
            self.assertIn(f"Page {i} of {total}", text)
            self.assertIn("1 May 2026", text)
            self.assertIn("Acme results", text)

    def test_the_source_hash_is_stated_once_in_full(self):
        pdf = "".join(pdf_pages(render_rich_pdf(self.report(), self.SEGMENTS, SRC)))
        page = render_rich_report(self.report(), self.SEGMENTS, SRC)
        for text in (pdf, page):
            self.assertEqual(text.count(SRC), 1)
            self.assertIn("Quoted: ", text)
            self.assertIn("$1.95B", text)

    def test_guidance_is_drawn_lighter_and_said(self):
        page = render_rich_report(self.report(facts=(1, 2)), self.SEGMENTS, SRC)
        self.assertIn(f'fill="#{house.ASSUMED}"', page)
        self.assertIn("Shown lighter.", page)

    def test_no_date_is_invented(self):
        self.assertNotRegex(render_rich_report(self.report(), self.SEGMENTS, SRC).split('class="meta">')[1].split("</header>")[0], r"\d")


class ReviewOfReportTest(unittest.TestCase):
    """Defects the fresh-context review reproduced."""

    def both(self, report, segments):
        page = render_rich_report(report, segments, SRC)
        return page, "".join(pdf_pages(render_rich_pdf(report, segments, SRC)))

    def simple(self, text="It was {{0}}.", **extra):
        return dict({"title": "T", "executive_summary": [{"text": text}], "sections": []}, **extra)

    def test_a_quote_over_a_line_break_does_not_stop_the_report(self):
        for kind in ("quote", "computed"):
            segment = usd(1e6, type=kind, citation=["Revenue\n1,000,000", "b"])
            page, _ = self.both(self.simple(), [segment])
            self.assertIn("“Revenue 1,000,000”", page)

    def test_a_note_or_panel_longer_than_a_page_continues(self):
        segment = usd(1e6, citation="long words here " * 900)
        self.assertGreater(len(pdf_pages(render_rich_pdf(self.simple(), [segment], SRC))), 1)
        self.assertGreater(len(pdf_pages(render_rich_pdf(self.simple(executive_insight="word " * 2500), [segment], SRC))), 1)

    def test_the_arithmetic_uses_the_numbers_the_prose_prints(self):
        ops = [1_810_000_000.0, 1_950_000_000.0]
        segments = [usd(1_880_000_000.0, type="computed", operation="average", operands=ops, citation=["a", "b"]),
                    usd(7.7348, type="computed", operation="growth_percent", operands=ops, format="percent", citation=["$1.81 billion", "$1.95 billion"]),
                    usd(950_000_000.0, type="computed", operation="difference", operands=[1_950_000_000.0, 1_000_000_000.0], citation=["a", "b"])]
        page, _ = self.both(self.simple("{{0}} {{1}} {{2}}"), segments)
        self.assertIn("mean of $1.81B, $1.95B = $1.88B", page)
        self.assertIn("($1.95B − $1.81B) / $1.81B = 7.7%", page)
        self.assertIn("= $950.0M", page)

    def test_a_figure_only_on_a_tile_or_in_a_chart_has_a_note(self):
        report = {"title": "T", "kpis": [{"label": "Revenue", "value_fact": 0, "delta_fact": -1}], "executive_summary": [{"text": "Fine."}],
                  "sections": [{"heading": "H", "paragraphs": [], "chart": {"title": "By unit", "format": "usd", "series": [
                      {"label": "A", "fact_index": 1}, {"label": "B", "fact_index": 2}]}}]}
        page, pdf = self.both(report, [usd(1e6, citation="one"), usd(2e6, citation="two"), usd(3e6, citation="three")])
        for text in (page, pdf):
            for words in ("one", "two", "three"):
                self.assertEqual(text.count(f"Quoted: “{words}”."), 1)
            self.assertIn(SRC, text)

    def test_long_labels_turn_the_bars_and_stay_distinct(self):
        labels = [f"Business segment number {n} international operations" for n in range(12)]
        svg = charts.bar_chart_svg("T", labels, list(range(1, 13)), "number")
        for n in range(12):
            self.assertRegex(svg.replace("</text>", " "), rf"\b{n}(?: international| <)")


class FullReportTest(unittest.TestCase):
    """The PDF and web report carry what the deck does, from verified facts (Slice 157)."""
    SEGMENTS = [usd(498e6, label="Revenue", citation="$498.0 million"), usd(455e6, label="Prior revenue", citation="$455.0 million"),
                {"type": "computed", "horizon": "reported", "operation": "growth_percent", "value": 9.4505, "format": "percent",
                 "label": "Revenue growth", "operands": [498e6, 455e6], "total": None, "citation": ["$498.0 million", "$455.0 million"]},
                {"type": "quote", "horizon": "reported", "value": 1200.0, "format": "number", "label": "Employees", "citation": "1,200 employees"},
                {"type": "quote", "horizon": "reported", "value": 1000.0, "format": "number", "label": "Employees before", "citation": "1,000 employees"},
                {"type": "computed", "horizon": "reported", "operation": "growth_percent", "value": 20.0, "format": "percent",
                 "label": "Headcount growth", "operands": [1000.0, 1200.0], "total": None, "citation": ["1,000 employees", "1,200 employees"]},
                {"type": "event", "horizon": "reported", "what": "sale of the depot", "date": "May 14, 2026", "status": "closed",
                 "next_step": "final accounts in July", "milestones": [], "citation": "sale of the depot"}]
    REPORT = {"title": "Acme", "kpis": [{"label": "Revenue", "value_fact": 0, "delta_fact": 2}],
              "executive_summary": [{"text": "Revenue was {{0}}."}, {"text": "It had been {{1}}."}],
              "sections": [{"heading": "People", "paragraphs": [{"text": "There were {{3}} people, from {{4}}."}], "chart": None,
                            "takeaway": "Hiring ran ahead of {{2}} growth."}],
              "what_to_watch": [{"item": "Headcount against {{3}}", "why": "It shows whether hiring stopped."}],
              "questions": [{"text": "Who approved the hiring?"}], "disclosure_gaps": [{"text": "No margin is given."}]}
    HEADINGS = ["Executive summary", "What changed", "People", "Timeline", "What to watch", "Questions for management",
                "What the source does not disclose", "How this was prepared", "Every verified figure", "Sources and calculations"]

    def both(self, report=None, segments=None):
        args = (report or self.REPORT, segments or self.SEGMENTS, SRC)
        return render_rich_report(*args), pdf_pages(render_rich_pdf(*args))

    def test_every_part_is_in_both(self):
        page, pages = self.both()
        web = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page.split("</head>")[1]))
        for text in (web, " ".join(" ".join(pages).split())):
            for words in (*self.HEADINGS, "Implication:", "Hiring ran ahead of", "It shows whether hiring stopped.", "Who approved the hiring?",
                          "sale of the depot: closed", "sale of the depot: final accounts in July", "Figures behind this section"):
                self.assertIn(words, text)

    def test_the_contents_name_the_page_each_part_is_on(self):
        _, pages = self.both()
        listed = re.findall(r"^(.+?)[ .]{6,}(\d+)\s*$", pages[0], re.M)
        self.assertEqual([name.strip() for name, _ in listed], self.HEADINGS)
        for name, number in listed:
            self.assertRegex(pages[int(number) - 1], rf"(?m)^{re.escape(name.strip())}\s*$")
        for n, text in enumerate(pages, start=1):
            self.assertIn(f"Page {n} of {len(pages)}", text)

    def test_a_change_runs_from_the_earlier_value_whichever_order_it_was_verified_in(self):
        page, pages = self.both()
        self.assertIn('<td>Revenue growth</td><td class=r>$455.0M</td><td class=r>$498.0M</td><td class=r>+9.5%</td>', page)
        self.assertIn("($498.0M − $455.0M) / $455.0M = 9.5%", page)
        self.assertRegex("".join(pages), r"Revenue growth\s+\$455\.0M\s+\$498\.0M\s+\+9\.5%")

    def test_a_count_is_never_printed_as_money(self):
        page, pages = self.both()
        for text in (page, "".join(pages)):
            self.assertNotRegex(text, r"\$1\.[02]K|\$1,[02]00")
        self.assertIn("(1,200 − 1,000) / 1,000 = 20.0%", page)

    def test_every_verified_figure_is_listed_with_its_note(self):
        page, _ = self.both()
        table = page.split("Every verified figure</h2>")[1].split("</table>")[0]
        numbers = re.findall(r'href="#fn(\d+)"', table)
        self.assertEqual(len(numbers), 6)
        for n in numbers:
            self.assertIn(f'<p id="fn{n}">', page)

    def test_a_report_without_the_new_parts_still_renders_and_leaves_them_out(self):
        page, pages = self.both({"title": "T", "executive_summary": [{"text": "Fine."}], "sections": []}, [usd(1e6)])
        for text in (page.split("</head>")[1], "".join(pages)):
            for absent in ("What changed", "Timeline", "What to watch", "Questions for management", "Implication:"):
                self.assertNotIn(absent, text)

    def test_source_text_is_escaped_in_every_new_part(self):
        bad = "<b onclick=x>&</i>"
        segments = [usd(1e6, label=bad, citation=bad), {**self.SEGMENTS[2], "label": bad}, {**self.SEGMENTS[6], "what": bad, "date": bad}]
        report = {"title": bad, "executive_summary": [{"text": bad}], "sections": [{"heading": bad, "paragraphs": [{"text": "{{0}} {{1}}"}],
                  "chart": None, "takeaway": bad}], "what_to_watch": [{"item": bad, "why": bad}], "questions": [{"text": bad}]}
        page, pages = self.both(report, segments)
        self.assertNotIn("<b onclick", page)
        self.assertIn(bad, "".join(pages))

    def test_a_very_long_report_still_builds(self):
        segments = [usd(i * 1e6, label=f"Line {i} " + "of a long measure name " * 6, citation=f"${i} million " + "words " * 60) for i in range(1, 160)]
        report = {"title": "A long title about a company " * 7, "executive_summary": [{"text": "Long. " * 200}],
                  "sections": [{"heading": "A long heading " * 9, "chart": None, "takeaway": "So. " * 900,
                                "paragraphs": [{"text": " ".join(f"{{{{{i}}}}}" for i in range(k, k + 25))}]} for k in range(0, 125, 25)],
                  "what_to_watch": [{"item": "Sign " * 400, "why": "Why " * 900}], "questions": [{"text": "Ask? " * 900}]}
        pages = pdf_pages(render_rich_pdf(report, segments, SRC))
        self.assertIn(f"Page {len(pages)} of {len(pages)}", pages[-1])


class SecondReviewTest(unittest.TestCase):
    """Defects a second fresh-context review reproduced in the added parts."""

    def growth(self, a, b, cites, **extra):
        return {**{"type": "computed", "horizon": "reported", "operation": "growth_percent", "value": (b - a) / a * 100, "format": "percent",
                   "label": "Change in it", "operands": [a, b], "total": None, "citation": cites}, **extra}

    def both(self, segments, **report):
        report = {"title": "T", "executive_summary": [{"text": "Fine."}], "sections": [], **report}
        return render_rich_report(report, segments, SRC), "\n".join(pdf_pages(render_rich_pdf(report, segments, SRC)))

    def test_a_unit_comes_from_the_number_itself(self):
        for value, words, unit in ((1200.0, "1,200 employees", "number"), (2000.0, "2,000 stores generating $3.0 million", "number"),
                                   (3e6, "2,000 stores generating $3.0 million", "usd"), (1500.0, "11.0% on 1,500 customers", "number"),
                                   (11.0, "11.0% on 1,500 customers", "percent"), (-5e6, "a loss of $(5.0) million", "usd"),
                                   (1.842e9, "$ 1,842.0", "usd"), (1.842e9, "1,842.0", "number")):
            with self.subTest(words=words, value=value):
                [segment] = report_data.prepared([self.growth(value, value * 2, [words, "unrelated"])])
                self.assertEqual(segment["operand_formats"][0], unit)

    def test_a_table_number_takes_the_unit_it_was_also_quoted_in(self):
        segments = [usd(1.842e9, citation="Revenue | 1,842.0"), self.growth(1.842e9, 2e9, ["1,842.0", "2,000.0"])]
        self.assertEqual(report_data.prepared(segments)[1]["operand_formats"], ["usd", "usd"])

    def test_a_percent_change_from_a_loss_is_not_reported(self):
        def op(text, value):
            return {"exact_text": text, "value": value}
        seg = {"type": "computed", "operation": "growth_percent", "sentence": "It moved {value}.", "format": "percent", "has_total": False,
               "operands": [op("-$10.0 million", -10e6), op("$5.0 million", 5e6)], "result": -150.0}
        source = "Net income was -$10.0 million and then $5.0 million."
        for operands in (seg["operands"], seg["operands"][::-1]):
            fact, reason = analyze._verify_computed({**seg, "operands": operands}, analyze._match_key(source), 1)
            self.assertIsNone(fact)
            self.assertIn("negative base", reason)
        loss = self.growth(-10e6, 5e6, ["$(10.0) million", "$5.0 million"])
        page, pdf = self.both([usd(5e6), loss], kpis=[{"label": "Net income", "value_fact": 0, "delta_fact": 1}])
        for text in (page.split("</head>")[1], pdf):
            self.assertNotIn("What changed", text)
            self.assertIn("Percent change not meaningful", " ".join(text.split()))
        self.assertNotIn('class="delta neg"', page)

    def test_a_bracketed_number_in_the_source_is_not_a_note(self):
        event = {"type": "event", "horizon": "reported", "what": "Series A [12] notes ⟦#1⟧", "date": "", "status": "", "next_step": "",
                 "milestones": [], "citation": "Series A [12] notes"}
        page, pdf = self.both([event], executive_summary=[{"text": "Clause [2] covers {{0}}."}])
        self.assertIn("Clause [2] covers Series A [12] notes [#1]", page)
        self.assertEqual(page.count('id="ref'), 1)
        self.assertIn("[12]", pdf)

    def test_a_number_with_a_text_format_still_prints(self):
        page, _ = self.both([usd(1200.0, format="text", label="Staff")], executive_summary=[{"text": "It was {{0}}."}])
        self.assertIn("It was 1,200", page)
        self.assertEqual(analyze._number_format({"format": "text"}), "number")

    def test_a_label_or_heading_cannot_state_an_unverified_number(self):
        fact = usd(4e6, label="Revenue doubled to $9.9 billion", citation="revenue of $4.0 million")
        self.assertEqual(report_data.label_of(fact), "revenue of $4.0 million")
        for label in ("Revenue, Q3 FY2026", "Revenue, September 30, 2026", "Revenue 3Q26", "Revenue of $4.0 million"):
            self.assertEqual(report_data.label_of({**fact, "label": label}), label)
        raw = {"kpis": [{"label": "Up 80%", "value_fact": 0, "delta_fact": -1}], "executive_summary": [{"text": "It was {{0}}."}],
               "sections": [{"heading": h, "paragraphs": [{"text": "It was {{0}}."}], "has_chart": False, "chart": {}}
                            for h in ("Margin fell 97% to $3", "Q3 2026 margin", "Up {{0}}")]}
        report, _ = narrate._assemble_report(raw, [fact], "T")
        self.assertEqual([s["heading"] for s in report["sections"]], ["Finding 1", "Q3 2026 margin", "Finding 3"])
        self.assertEqual(report["kpis"][0]["label"], "revenue of $4.0 million")

    def test_an_unlabelled_calculation_names_the_calculation(self):
        fact = self.growth(88e6, 142e6, ["revenue of $88.0 million", "costs of $142.0 million"], label="")
        self.assertEqual(report_data.label_of(fact), "Change: revenue of $88.0 million; costs of $142.0 million")

    def test_a_chart_too_tall_for_a_page_becomes_a_table(self):
        segments = [usd(i * 1e6, label=f"Unit {i}", citation=f"${i} million") for i in range(1, 61)]
        chart = {"title": "By unit", "format": "usd", "series": [{"label": f"Unit with a long name for region {i} in the group", "fact_index": i} for i in range(60)]}
        _, pdf = self.both(segments, sections=[{"heading": "Units", "paragraphs": [{"text": "See below."}], "chart": chart}])
        self.assertIn("Figures behind this section", pdf)

    def test_notes_are_numbered_in_reading_order_and_alike_in_both(self):
        segments = [usd(i * 1e6, label=f"L{i}", citation=f"words{i}") for i in range(1, 5)]
        page, pdf = self.both(segments, outlook=[{"text": "Then {{3}}."}], what_to_watch=[{"item": "W {{2}}", "why": "Y {{1}}"}],
                              questions=[{"text": "Q {{0}} {{3}}"}])
        order = [n for n in re.findall(r'id="ref(\d+)"', page)]
        self.assertEqual(order, ["1", "2", "3", "4"])
        self.assertEqual(re.findall(r"Quoted: “(words\d)”", page.split('<footer class="footnotes">')[1]), ["words4", "words3", "words2", "words1"])
        self.assertEqual(re.findall(r"Quoted: “(words\d)”", pdf), ["words4", "words3", "words2", "words1"])

    def test_every_calculation_shows_its_arithmetic(self):
        segments = [usd(-54e6, type="computed", operation="difference", operands=[88e6, 142e6], citation=["$88.0 million", "$142.0 million"]),
                    usd(20e6, type="computed", operation="remainder", operands=[54e6, 34e6], citation=["$54.0 million", "$34.0 million"])]
        page, _ = self.both(segments)
        self.assertIn("$88.0M − $142.0M = ($54.0M)", page)
        self.assertIn("$54.0M − $34.0M = $20.0M", page)

    def test_an_undated_or_guided_event_is_still_in_the_timeline(self):
        event = {"type": "event", "horizon": "guidance", "what": "plant sale", "date": "", "status": "pending", "next_step": "", "milestones": []}
        self.assertEqual(report_data.timeline([event]), [("Not dated", "plant sale: pending (guidance)")])


class NarrativePartsTest(unittest.TestCase):
    """The parts the model writes are checked like the rest, and a bad one costs only itself."""

    def assembled(self, **extra):
        raw = {"kpis": [], "executive_summary": [{"text": "Revenue was {{0}}."}], "executive_insight": {"text": ""},
               "sections": [{"heading": "H", "paragraphs": [{"text": "It was {{0}}."}], "has_chart": False, "chart": {},
                             "takeaway": extra.pop("takeaway", {"text": ""})}],
               "disclosure_gaps": [], "outlook": [], "outlook_interpretation": {"text": ""}, **extra}
        report, reason = narrate._assemble_report(raw, FullReportTest.SEGMENTS, "T")
        self.assertIsNone(reason)
        return report

    def test_good_parts_are_kept_and_reach_the_proofreader(self):
        report = self.assembled(takeaway={"text": "It matters."}, what_to_watch=[{"item": "Orders", "why": "They lead {{0}}."}],
                                questions=[{"text": "Why now?"}])
        self.assertEqual(report["sections"][0]["takeaway"], "It matters.")
        read = proofread._report_text(report)
        located = [get() for get, _ in narrate._report_text_locations(report)]
        for text in ("It matters.", "Orders", "They lead {{0}}.", "Why now?"):
            self.assertIn(text, read)
            self.assertIn(text, located)

    def test_an_unverified_number_drops_only_that_part(self):
        report = self.assembled(takeaway={"text": "Worth 12 points."}, questions=[{"text": "Why 40%?"}, {"text": "Why?"}],
                                what_to_watch=[{"item": "Orders", "why": "Up to {{99}}."}, {"item": "Price", "why": "It leads."}])
        self.assertNotIn("takeaway", report["sections"][0])
        self.assertEqual(report["questions"], [{"text": "Why?"}])
        self.assertEqual(report["what_to_watch"], [{"item": "Price", "why": "It leads."}])

    def test_malformed_parts_never_cost_the_report(self):
        for bad in (None, "text", 7, [None, 3, "x", {"text": None}, {"item": 1}, {"item": {"text": "x"}, "why": ["a"]}]):
            report = self.assembled(takeaway=bad, what_to_watch=bad, questions=bad)
            self.assertFalse({"what_to_watch", "questions"} & set(report))


class ReviewOfFilesTest(unittest.TestCase):
    def test_halves_round_up_as_a_spreadsheet_does(self):
        for value, unit, shown in ((12.5, "count", "13"), (2.25, "percent", "2.3%"), (100.5, "usd", "$101"), (0.125, "ratio", "0.13x"), (-1, "points", "-1 pt")):
            self.assertEqual(deck.format_value({"value": value, "unit": unit}), shown)

    def test_checks_cover_every_figure_and_compare_the_right_cells(self):
        for name, (spec, record) in BUILT.items():
            with self.subTest(example=name):
                wb = load_workbook(io.BytesIO(render_workbook(spec, record, CATALOG)))
                checks, inputs = wb["Checks"], wb["Inputs"]
                figures = {f["id"]: f for f in spec["content"]["figures"]}
                last = len(figures) + 1
                self.assertEqual([checks.cell(r, 1).value for r in range(2, last + 1)], list(figures))
                for r in range(2, last + 1):
                    fid = checks.cell(r, 1).value
                    source = int(re.fullmatch(r"=Inputs!C(\d+)", checks.cell(r, 3).value).group(1))
                    self.assertEqual(inputs.cell(source, 1).value, fid)
                    self.assertAlmostEqual(checks.cell(r, 4).value, figures[fid]["value"])
                    self.assertEqual(checks.cell(r, 5).value, f"=C{r}-D{r}")
                    self.assertIn(f"ABS(E{r})<=", checks.cell(r, 6).value)
                line = next(c.value for c in wb["Summary"]["A"] if str(c.value).startswith("=IF("))
                self.assertEqual(line.count(f"Checks!F2:F{last}"), 2)

    def test_a_recommendation_in_another_case_is_still_marked(self):
        spec, record = copy.deepcopy(BUILT["churn-clinics"][0]), BUILT["churn-clinics"][1]
        spec["content"]["recommendation"]["option"] = spec["content"]["recommendation"]["option"].upper()
        spec["slides"] = consulting.assemble_slides(spec["content"])
        self.assertIn("(recommended)", memo_text(render_memo(spec, record, CATALOG)))
        self.assertIn("Recommended. ", str([c.value for c in load_workbook(io.BytesIO(render_workbook(spec, record, CATALOG)))["Options"]["D"]]))

    def test_labels_the_bundled_font_lacks_are_a_table_not_boxes(self):
        spec, record = copy.deepcopy(BUILT["churn-clinics"][0]), BUILT["churn-clinics"][1]
        branch = next(b for b in spec["content"]["issue_tree"] if "chart" in b)
        branch["chart"]["labels"] = ["中国市场流失率", "한국어 매출"]
        spec["slides"] = consulting.assemble_slides(spec["content"])
        self.assertIn("中国市场流失率", memo_text(render_memo(spec, record, CATALOG)))
        self.assertGreater(house.measure(house.font(100), "中国"), 195)


class WorkbookTest(unittest.TestCase):
    def test_every_formula_stores_its_value_and_every_check_agrees(self):
        for name, (spec, record) in BUILT.items():
            with self.subTest(example=name):
                data = render_workbook(spec, record, CATALOG)
                live, stored = load_workbook(io.BytesIO(data)), load_workbook(io.BytesIO(data), data_only=True)
                for ws in live:
                    for row in ws.iter_rows():
                        for cell in row:
                            if cell.data_type == "f":
                                self.assertIsNotNone(stored[ws.title][cell.coordinate].value, f"{ws.title}!{cell.coordinate}")
                values = {f["id"]: f["value"] for f in spec["content"]["figures"]}
                for r in range(2, stored["Inputs"].max_row + 1):
                    self.assertAlmostEqual(stored["Inputs"].cell(r, 3).value, values[stored["Inputs"].cell(r, 1).value])
                self.assertNotIn("Changed", [c.value for c in stored["Checks"]["F"]])

    def test_every_sheet_prints_on_a_page_wide(self):
        spec, record = BUILT["churn-clinics"]
        for ws in load_workbook(io.BytesIO(render_workbook(spec, record, CATALOG))):
            with self.subTest(sheet=ws.title):
                self.assertTrue(ws.sheet_properties.pageSetUpPr.fitToPage)
                self.assertEqual((ws.page_setup.fitToWidth, ws.page_setup.fitToHeight), (1, 0))
                self.assertIn("&P", (ws.oddFooter.right.text or "") + (ws.oddFooter.center.text or ""))


class MemoTest(unittest.TestCase):
    def test_page_fields_alt_text_and_repeating_headers(self):
        with zipfile.ZipFile(io.BytesIO(render_memo(*BUILT["churn-clinics"], CATALOG))) as z:
            body = z.read("word/document.xml").decode()
            footers = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("word/footer"))
        self.assertIn("NUMPAGES", footers)
        self.assertRegex(body, r'descr="[^"]{10,}"')
        self.assertIn("w:tblHeader", body)


class DeckFitTest(unittest.TestCase):
    """Text fits its box at a readable size, in every example and at the longest text the
    checker allows."""

    def longest(self):
        spec, record = BUILT["churn-clinics"]
        spec = copy.deepcopy(spec)
        words = "The work at small clinics keeps moving in the direction the client described to the team. "
        starts = iter("Again Also Then Next Later Often Still Soon Here There Thus Hence Yet So Now Even Just Only".split() * 20)

        unused = [f["id"] for f in spec["content"]["figures"]]  # the checker wants every figure used

        def text(limit):
            tag = f" with [{unused.pop()}]," if unused else ""
            return (next(starts) + tag + " " + (words * 6).lower())[:limit - 1].rstrip() + "."

        def title():  # twenty words, the most a title may have
            return " ".join([next(starts), *(["measured", "retention"] * 10)[:19]]) + "."
        content = spec["content"]
        for branch in content["issue_tree"]:
            branch["points"] = [text(250) for _ in range(4)]
            branch["so_what"], branch["finding"] = title(), title()
            branch["hypotheses"] = [{"text": text(250), "verdict": "untested"} for _ in range(4)]
        content["recommendation"]["rationale"] = text(400)
        content["situation"], content["complication"] = text(400), text(400)
        for option in content["options"]:
            option["description"] = text(400)
        for step in content["roadmap"]:
            step["actions"] = [text(250) for _ in range(5)]
        content["risks"] = [{"risk": text(250), "mitigation": text(250)} for _ in range(6)]
        content["exec_summary"] = [text(250) for _ in range(5)]
        content["titles"] = {key: title() for key in content["titles"]}
        spec["slides"] = consulting.assemble_slides(content)
        return spec, record

    def check(self, name, spec, record):
        self.check_slides(name, Presentation(io.BytesIO(deck.render_deck(spec, record, CATALOG))))

    def check_slides(self, name, prs):
        for i, slide in enumerate(prs.slides, start=1):
            for shape in slide.shapes:
                with self.subTest(example=name, slide=i, shape=shape.name):
                    self.assertLessEqual(shape.left + shape.width, prs.slide_width)
                    self.assertLessEqual(shape.top + shape.height, prs.slide_height)
                    if shape.has_table:
                        self.assertLessEqual(shape.top + sum(r.height for r in shape.table.rows), deck.FOOTER_TOP)
                if not shape.has_text_frame or not shape.text_frame.text.strip():
                    continue
                frame = shape.text_frame
                runs = [r for p in frame.paragraphs for r in p.runs]
                if runs[0].font.name == "Courier New":
                    continue
                inner = Emu(shape.width - frame.margin_left - frame.margin_right).inches
                need = sum(house.text_height([p.text.strip()], max(r.font.size.pt for r in p.runs), inner)
                           for p in frame.paragraphs if p.runs)
                need += sum(p.space_after.inches for p in frame.paragraphs[:-1] if p.space_after)
                with self.subTest(example=name, slide=i, text=frame.text[:50]):
                    self.assertGreaterEqual(min(r.font.size.pt for r in runs), 9)
                    self.assertLessEqual(need, Emu(shape.height).inches + 0.05)

    def test_every_example_fits(self):
        for name, (spec, record) in BUILT.items():
            self.check(name, spec, record)

    def test_the_longest_work_products_continue_on_more_slides(self):
        base = BUILT["churn-clinics"][0]
        long = ("the work at small clinics keeps moving in the direction described " * 20).strip()

        def text(n):
            return long[:n].strip()
        items = [
            {"kind": "register", "title": "R", "rows": [{"item": text(300), "rating": "high", "owner": text(80), "status": "open", "action": text(300)}] * 15},
            {"kind": "plan", "title": "P", "steps": [{"when": text(60), "task": text(300), "owner": text(80), "done_when": text(300)}] * 12},
            {"kind": "draft", "title": "D", "for": "x", "body": [text(1200)] * 8},
            {"kind": "case_file", "subject": "C", "facts": [text(300)] * 10, "evidence": [text(300)] * 10, "open_questions": [text(300)] * 8,
             "for_decision": text(300)},
            {"kind": "reconciliation", "title": "X", "side_a": {"label": text(120), "figure_id": "F1"}, "side_b": {"label": text(120), "figure_id": "F2"},
             "items": [{"label": text(120), "figure_id": "F1", "effect": "add_to_a"}] * 12,
             "entries": [{"debit": text(120), "credit": text(120), "figure_id": "F1", "memo": text(300)}] * 12}]
        for item in items:
            with self.subTest(kind=item["kind"]):
                s = {"kind": "work", "title": "Work product", "figure_ids": ["F1"], "work": item}
                pages = deck.work_pages(base, s)
                self.assertGreater(len(pages), 1)
                for key in ("rows", "steps", "body", "facts", "evidence", "open_questions"):
                    if key in item:
                        self.assertEqual([x for p in pages for x in p["work"][key]], item[key])  # nothing lost
                prs = Presentation()
                prs.slide_width, prs.slide_height = deck.SLIDE_W, deck.SLIDE_H
                token = deck._FIGURES.set({f["id"]: f for f in base["content"]["figures"]})
                try:
                    for i, page in enumerate(pages, start=1):
                        deck.RENDERERS["work"](prs, base, page, i, len(pages))
                finally:
                    deck._FIGURES.reset(token)
                self.check_slides(item["kind"], prs)

    def test_the_longest_text_fits(self):
        self.check("longest", *self.longest())


if __name__ == "__main__":
    unittest.main()
