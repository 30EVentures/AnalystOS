"""Slice 145 - the daily drills, checked offline: each drill passes on what the repo
serves and fails when the thing it guards breaks."""

import copy
import json
import re
import shutil
import unittest
from pathlib import Path
from unittest import mock

from tools import drills

ROOT = Path(__file__).resolve().parents[1]
WELL = ROOT / "site" / ".well-known"
RECORD = (WELL / "shiplog.json").read_bytes()
CHECKPOINT = (WELL / "checkpoint.json").read_bytes()
JWKS = json.loads((WELL / "jwks.json").read_text(encoding="utf-8"))
KEY_FILE = json.loads((WELL / "analystos-seal-key.json").read_text(encoding="utf-8"))
CORPUS = (ROOT / "conformance" / "flashyos-aao-0.1.json").read_bytes()
HAS_NODE = shutil.which("node") is not None


def documented(url):
    for u, status, location in drills.HOSTS:
        if u == url:
            return status, location
    return 404, None


@unittest.skipUnless(HAS_NODE, "node is needed for the vendored record verifiers")
class RecordDrillsTest(unittest.TestCase):
    def test_empty_directory_passes_on_the_served_record(self):
        d = drills.empty_directory(RECORD)
        self.assertTrue(d["ok"], d)
        self.assertGreater(d["observed"]["record_seals"], 0)

    def test_empty_directory_fails_on_an_empty_record(self):
        empty = json.loads(RECORD)
        empty["entries"] = []
        self.assertFalse(drills.empty_directory(json.dumps(empty).encode())["ok"])

    def test_tamper_passes_on_the_served_record_and_checkpoint(self):
        d = drills.tamper(RECORD, CHECKPOINT)
        self.assertTrue(d["ok"], d)
        self.assertTrue(d["observed"]["edited_title_caught"])
        self.assertNotEqual(d["observed"]["removed_entry_checkpoint_exit"], 0)

    def test_tamper_fails_when_the_checkpoint_does_not_describe_the_record(self):
        stale = json.loads(CHECKPOINT)
        stale["size"] = stale["size"] + 1
        self.assertFalse(drills.tamper(RECORD, json.dumps(stale).encode())["ok"])


class HostDrillsTest(unittest.TestCase):
    def test_wrong_host_passes_when_every_host_answers_as_documented(self):
        self.assertTrue(drills.wrong_host(documented)["ok"])

    def test_wrong_host_fails_when_a_redirect_lands_elsewhere_or_a_host_serves(self):
        def www_serves(url):
            return (200, None) if url.startswith("https://www.analystos.dev") else documented(url)

        def elsewhere(url):
            status, location = documented(url)
            return (308, "https://example.com/") if status == 308 else (status, location)

        self.assertFalse(drills.wrong_host(www_serves)["ok"])
        self.assertFalse(drills.wrong_host(elsewhere)["ok"])

    def test_outage_is_unread_and_a_missing_file_is_absent(self):
        def fake(url):
            return (None, "URLError: unreachable") if "invalid" in url else (404, None)

        self.assertTrue(drills.outage_is_not_absence(fake)["ok"])

    def test_outage_drill_fails_if_an_outage_reads_as_absent(self):
        self.assertFalse(drills.outage_is_not_absence(lambda url: (404, None))["ok"])

    def test_state_never_reads_an_error_as_absence(self):
        self.assertEqual(drills.state(200), "served")
        self.assertEqual(drills.state(404), "absent")
        for status in (None, 500, 503, 308, 403):
            self.assertEqual(drills.state(status), "unread", status)

    def test_only_https_is_fetched(self):
        with self.assertRaises(ValueError):
            drills.answer("http://analystos.dev/")


class KeyAndCorpusDrillsTest(unittest.TestCase):
    def test_rotate_passes_on_the_served_keys(self):
        self.assertTrue(drills.rotate(JWKS, KEY_FILE)["ok"])

    def test_rotate_fails_when_the_jwks_lacks_the_seal_key(self):
        self.assertFalse(drills.rotate({"keys": []}, KEY_FILE)["ok"])

    def test_rotate_is_not_vacuous_when_signatures_cannot_be_checked(self):
        with mock.patch("analystos.l4.seal_verify.verify_bundle", return_value={"ok": True, "authentic": False, "content_checked": False, "checks": []}):
            self.assertFalse(drills.rotate(JWKS, KEY_FILE)["ok"])

    def test_differential_publishes_counts_only(self):
        d = drills.differential(CORPUS)
        self.assertTrue(d["ok"], d)
        self.assertEqual(set(d["observed"]), {"corpus", "cases", "agree", "disagree"})

    def test_differential_fails_on_a_disagreement_and_on_nothing(self):
        corpus = json.loads(CORPUS)
        flipped = copy.deepcopy(corpus)
        case = next(c for s in flipped["sets"] if s.get("kind") == "validate" for c in s["cases"])
        case["expect"]["valid"] = not case["expect"].get("valid")
        self.assertFalse(drills.differential(json.dumps(flipped).encode())["ok"])
        self.assertFalse(drills.differential(json.dumps({"sets": []}).encode())["ok"])

    def test_an_unreachable_corpus_is_unread_not_failed(self):
        d = drills.differential(None)
        self.assertEqual(d["observed"], {"corpus": "unread"})


class PageTest(unittest.TestCase):
    def test_a_page_lists_what_cannot_run_yet_and_fails_if_any_drill_failed(self):
        good = drills.result("a", "x", {}, True)
        bad = drills.result("b", "x", {}, False)
        self.assertTrue(drills.page("2026-12-03", "t", [good])["ok"])
        self.assertFalse(drills.page("2026-12-03", "t", [good, bad])["ok"])
        self.assertEqual(set(drills.page("2026-12-03", "t", [good])["not_yet"]), {"forge", "replay", "restart"})

    def test_a_drill_that_crashes_is_a_failed_drill(self):
        with mock.patch.object(drills, "fetch", side_effect=lambda url, timeout=30: b"{}"), \
             mock.patch.object(drills, "wrong_host", side_effect=RuntimeError("boom")), \
             mock.patch.object(drills, "outage_is_not_absence", return_value=drills.result("o", "", {}, True)):
            out = {d["drill"]: d for d in drills.run_all()}
        self.assertFalse(out["wrong-host"]["ok"])
        self.assertIn("boom", out["wrong-host"]["observed"]["error"])


class WiringTest(unittest.TestCase):
    def test_the_daily_job_runs_the_drills_and_commits_their_pages(self):
        wf = (ROOT / ".github" / "workflows" / "practice.yml").read_text(encoding="utf-8")
        self.assertIn("python3 tools/drills.py", wf)
        self.assertRegex(wf, r"git add [^\n]*site/drills")
        self.assertIn("pip install", wf)  # signatures are checkable only with the pinned requirements

    def test_smoke_and_the_freeze_treat_drill_pages_like_practice_pages(self):
        smoke = (ROOT / "tools" / "smoke.py").read_text(encoding="utf-8")
        self.assertIn('"drills/"', smoke)
        from tools import flashy_freeze

        self.assertTrue(flashy_freeze.OBSERVATION_PAGE.match("site/drills/2026-12-03.json"))
        self.assertTrue(flashy_freeze.OBSERVATION_PAGE.match("site/drills/index.json"))
        self.assertFalse(flashy_freeze.OBSERVATION_PAGE.match("site/drills/notes.json"))


if __name__ == "__main__":
    unittest.main()
