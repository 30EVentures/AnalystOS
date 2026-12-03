"""Slice 143 - the Flashy two-sided plan's 74 items for 30E Ventures, tracked in
ROADMAP.md, so an item cannot silently drop out of the roadmap."""

import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")

# The plan's own counts per family (25 Nov 2026): 74 items in all.
FAMILIES = {"ID": 10, "REC": 10, "PAR": 8, "RIT": 7, "GLO": 9, "MAG": 10, "MESH": 10, "FIN": 10}
# Ids the plan folds into another item ("Also covers ...") and never lists on their own.
FOLDED = {"C-PAR-1", "C-PAR-8", "C-RIT-1", "C-RIT-7", "C-RIT-10", "C-GLO-10"}
STATUSES = {"done", "in review", "ours", "you", "Flashy", "optional", "declined"}


def rows(text=ROADMAP):
    block = re.search(r"<!-- flashy-plan:start -->(.*?)<!-- flashy-plan:end -->", text, re.S)
    if not block:
        raise AssertionError("no flashy-plan table in ROADMAP.md")
    out = []
    for line in block.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0].startswith("C-"):
            out.append(cells)
    return out


class TrackerTest(unittest.TestCase):
    def test_every_item_is_tracked_once(self):
        ids = [r[0] for r in rows()]
        self.assertEqual(len(ids), 74)
        self.assertEqual(len(set(ids)), 74, [i for i, n in Counter(ids).items() if n > 1])
        per_family = Counter(re.match(r"C-([A-Z]+)-\d+$", i).group(1) for i in ids)
        self.assertEqual(dict(per_family), FAMILIES)
        self.assertFalse(FOLDED & set(ids), "a folded id is tracked under the item that covers it")

    def test_status_is_from_the_closed_set_and_wave_is_real(self):
        for item, wave, status, _ in rows():
            self.assertIn(status, STATUSES, item)
            self.assertIn(wave, {"0", "1", "2", "3", "4"}, item)

    def test_done_names_evidence_that_exists(self):
        done = [r for r in rows() if r[2] == "done"]
        self.assertTrue(done)
        for item, _, _, what in done:
            slices = re.findall(r"Slices? (\d+)(?:(?: and |-)(\d+))?", what)
            prs = re.findall(r"PR #\d+", what)
            dated = re.search(r"\d{4}-\d{2}-\d{2}|register|public/ask", what)
            self.assertTrue(slices or prs or dated, f"{item} is done with no evidence")
            for pair in slices:
                for n in filter(None, pair):
                    self.assertTrue((ROOT / "specs" / f"slice-{n}" / "spec.md").exists(), f"{item}: no Slice {n}")

    def test_declined_names_the_date_it_was_decided(self):
        for item, _, status, what in rows():
            if status == "declined":
                self.assertRegex(what, r"decided no.*\d{4}-\d{2}-\d{2}", item)

    def test_the_asks_without_an_id_are_listed(self):
        tail = ROADMAP.split("<!-- flashy-plan:end -->", 1)[1].split("\n## ", 1)[0]
        for ask in ("joint drills", "log head", "before a job runs", "decision 8", "Concierge"):
            self.assertIn(ask, tail)

    def test_a_dropped_row_or_a_misspelt_status_is_caught(self):
        dropped = ROADMAP.replace(next(l for l in ROADMAP.splitlines() if l.startswith("| C-GLO-9 ")) + "\n", "")
        self.assertEqual(len(rows(dropped)), 73)
        self.assertNotIn("Blocked", STATUSES)


if __name__ == "__main__":
    unittest.main()
