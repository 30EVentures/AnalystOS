"""Slice 141 - FlashyOS's term map, locked, and every page that says a mapped term
links its owner (Flashy plan C-GLO-4; owner's decision 2026-11-30: cite FlashyOS
for "agentic internet")."""

import json
import re
import unittest
from pathlib import Path

from tools import studio_chrome

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "canon.lock.json").read_text(encoding="utf-8"))
SERVED_PAGES = sorted(p for p in (ROOT / "site").glob("*.html") if p.name != "index.old.html")


def terms():
    entry = next(e for e in LOCK["entries"] if e["key"] == "vocabulary.terms")
    return entry["value"]


def visible_text(html):
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", html)


class LockTest(unittest.TestCase):
    def test_the_term_map_is_locked_from_its_authority(self):
        entry = next(e for e in LOCK["entries"] if e["key"] == "vocabulary.terms")
        self.assertEqual(entry["authority"], "flashyos.com")
        self.assertGreaterEqual(entry["rev"], 3)
        self.assertEqual(len(terms()), 9)
        for term in terms():
            self.assertTrue(term["canonical"].startswith("https://"), term["key"])

    def test_every_served_page_that_says_a_term_links_its_owner(self):
        self.assertTrue(SERVED_PAGES)
        checked = 0
        for term in terms():
            names = [term["term"], *term.get("aliases", [])]
            said = re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b", re.I)
            for page in SERVED_PAGES:
                html = page.read_text(encoding="utf-8")
                if said.search(visible_text(html)):
                    checked += 1
                    self.assertIn(f'href="{term["canonical"]}"', html, f"{page.name} says {term['term']!r} unlinked")
        self.assertGreater(checked, 0)  # the check is not vacuous: agentic internet is on every page

    def test_the_link_comes_from_the_lock_and_an_unknown_term_is_an_error(self):
        canonical = next(t["canonical"] for t in terms() if t["key"] == "agentic-internet")
        self.assertEqual(studio_chrome._cited("agentic-internet", "x"), f'<a href="{canonical}">x</a>')
        with self.assertRaises(KeyError):
            studio_chrome._cited("not-a-term", "x")


if __name__ == "__main__":
    unittest.main()
