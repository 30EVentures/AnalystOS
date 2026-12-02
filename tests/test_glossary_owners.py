"""Slice 142 - one owner per term. The AnalystOS glossary renames the terms it shared with the studio
glossary and cites the studio's entries. See specs/slice-142/spec.md. No network: the studio anchors
are a pinned list, checked against the live page by hand (date in docs/decisions.md)."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
GLOSSARY = (SITE / "glossary.html").read_text(encoding="utf-8")
STUDIO = "https://www.30eventures.com/learn/#t-"

# Anchors the studio glossary served on 2026-12-02 (51 terms), limited to the ones this page cites.
STUDIO_ANCHORS = {"receipt", "verifier", "reconciliation", "spend-envelope", "fail-closed", "llms-txt"}

RENAMED = {  # new anchor: (new term, old anchor, old term)
    "engagement-receipt": ("Engagement receipt", "receipt", "Receipt"),
    "work-verifier": ("Work verifier", "verifier", "Verifier"),
    "reconciliation-work-product": ("Reconciliation (work product)", "reconciliation", "Reconciliation"),
    "recomputed-figure": ("Recomputed figure", "calculated-figure", "Calculated figure"),
}
CITES = {"engagement-receipt": "receipt", "work-verifier": "verifier",
         "reconciliation-work-product": "reconciliation", "budget": "spend-envelope"}
POINTERS = {"fail-closed": "Fail closed", "llms-txt": "llms.txt"}


def entry(anchor):
    match = re.search(rf'<div class="g-term" id="{re.escape(anchor)}"><dt>(.*?)</dt><dd>(.*?)</dd></div>', GLOSSARY)
    if not match:
        raise AssertionError(f"no glossary entry #{anchor}")
    return match.group(1), match.group(2)


def text(html):
    return " ".join(re.sub(r"<[^>]+>", "", html).split())


class RenamedTermsTest(unittest.TestCase):
    def test_each_renamed_term_has_its_new_name_and_anchor_and_the_old_ones_are_gone(self):
        terms = re.findall(r'<div class="g-term" id="[^"]+"><dt>(.*?)</dt>', GLOSSARY)
        for anchor, (term, old_anchor, old_term) in RENAMED.items():
            with self.subTest(anchor=anchor):
                self.assertEqual(entry(anchor)[0], term)
                self.assertNotIn(f'id="{old_anchor}"', GLOSSARY)
                self.assertNotIn(old_term, terms)
        self.assertNotIn("calculated figure", GLOSSARY.lower())

    def test_no_page_on_this_site_links_an_old_anchor(self):
        old = "|".join(re.escape(v[1]) for v in RENAMED.values())
        pattern = re.compile(rf'glossary\.html#(?:{old})\b')
        for path in [*SITE.rglob("*.html"), *SITE.rglob("*.md"), *SITE.rglob("*.txt"), *(ROOT / "docs").rglob("*.md"),
                     ROOT / "tools" / "studio_chrome.py"]:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual(pattern.findall(path.read_text(encoding="utf-8")), [])
        self.assertIsNone(re.search(rf'href="#(?:{old})"', GLOSSARY))

    def test_the_engagement_receipt_still_says_it_is_unsigned(self):
        definition = text(entry("engagement-receipt")[1])
        self.assertIn("not signed yet", definition)
        self.assertIn("not proof", definition)


class StudioCitationsTest(unittest.TestCase):
    def test_each_narrowed_term_cites_the_studio_entry_it_narrows(self):
        for anchor, studio in CITES.items():
            with self.subTest(anchor=anchor):
                self.assertIn(f'href="{STUDIO}{studio}"', entry(anchor)[1])

    def test_shared_terms_are_pointers_with_no_definition_of_their_own(self):
        for anchor, term in POINTERS.items():
            with self.subTest(anchor=anchor):
                name, body = entry(anchor)
                self.assertEqual(name, term)                     # the filter still finds it by name
                self.assertIn(f'href="{STUDIO}{anchor}"', body)
                self.assertTrue(text(body).lower().startswith(f"defined in the studio glossary: {term.lower()}."), text(body))
        self.assertEqual(text(entry("fail-closed")[1]), "Defined in the studio glossary: fail closed.")
        self.assertEqual(text(entry("llms-txt")[1]), "Defined in the studio glossary: llms.txt. This site's is at /llms.txt.")
        self.assertNotIn("the answer is no, not yes", GLOSSARY)
        self.assertNotIn("plain-text index of the site", GLOSSARY)

    def test_every_studio_anchor_cited_is_one_the_studio_serves(self):
        cited = set(re.findall(rf'href="{re.escape(STUDIO)}([a-z0-9-]+)"', GLOSSARY))
        self.assertEqual(cited, STUDIO_ANCHORS)

    def test_the_budget_still_holds_no_money(self):
        definition = text(entry("budget")[1])
        self.assertIn("There is no money in it: no price has been set.", definition)
        self.assertEqual(definition.count("no money"), 1)
        self.assertNotIn("Receipts are not signed", GLOSSARY)   # a bare "receipt" now means the studio's, which is signed
        self.assertIn("Engagement receipts are not signed yet", text(entry("unit-of-work")[1]))


class AnalystOSOwnedTermsTest(unittest.TestCase):
    """Terms the studio glossary cites from this page: they must exist here, under these anchors."""

    def test_the_terms_the_studio_cites_are_defined_here(self):
        for anchor, term in (("seal", "Seal"), ("recomputed-figure", "Recomputed figure"),
                             ("quality-gate", "Quality gate"), ("citation-backed-report", "Citation-backed report")):
            with self.subTest(anchor=anchor):
                name, body = entry(anchor)
                self.assertEqual(name, term)
                self.assertNotIn("30eventures.com", body)          # owned here: no citation back to the studio

    def test_the_recomputed_figure_names_the_label_files_still_use(self):
        # outputs label these figures "Calculated" (analystos/l4/memo.py BASIS), so a reader searching for it finds this
        from analystos.l4 import memo
        self.assertEqual(memo.BASIS["computed"], "Calculated")
        self.assertIn("Files label it Calculated", text(entry("recomputed-figure")[1]))

    def test_the_quality_gate_entry_is_exactly_what_the_pipeline_does(self):
        import inspect
        from analystos.l2.proofread import proofread_report
        self.assertEqual(list(inspect.signature(proofread_report).parameters), ["report", "client"])  # no facts
        self.assertEqual(text(entry("quality-gate")[1]),
                         "One of the two checks a draft report from the document-upload path must pass before anyone "
                         "sees it. The first checks correctness: every number maps to a verified fact. The second checks "
                         "the writing and never sees the facts. A report that still fails either one after repair is not "
                         "shown. A simpler report built from templates is shown instead or, when there are too few "
                         "figures, a plain list of the verified facts.")

    def test_the_citation_backed_report_entry_is_exactly_what_the_check_refuses(self):
        from analystos.l2.narrate import _validate_paragraph
        self.assertIsNone(_validate_paragraph("Revenue rose.", []))           # it is not refusing everything
        self.assertIn("digit", _validate_paragraph("Revenue reached 5 million.", []))
        self.assertIn("spelled-out amount", _validate_paragraph("Costs fell twenty percent.", []))
        self.assertEqual(text(entry("citation-backed-report")[1]),
                         "A report from the default document-upload path in which every figure is either a quote "
                         "matched word for word against the document's text or a number the software recomputes itself. "
                         "For a chart or image inside a PDF, that text is a model's reading of the image. The writing "
                         "step cites facts by number, and a check refuses any paragraph that has a number in digits, or "
                         "an amount, fraction or multiple in words.")

    def test_both_sit_with_how_numbers_are_traced(self):
        group = re.search(r'<section class="g-group" id="numbers">(.*?)</section>', GLOSSARY, re.S).group(1)
        for anchor in ("quality-gate", "citation-backed-report", "recomputed-figure"):
            self.assertIn(f'id="{anchor}"', group)


if __name__ == "__main__":
    unittest.main()
